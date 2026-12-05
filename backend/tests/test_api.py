from __future__ import annotations

import tempfile
import base64
import json
import sqlite3
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app import database
from backend.app.main import create_app
from backend.app.schemas import RecordedVideoJobCreate, VideoJobCreate, VideoScript
from backend.app.worker import ProgressFileTail, _run_pipeline_command, execute_video_job
from agents.pipeline_runner import ResearchTools, _public_http_url


class FakeResponse:
    def __init__(self, *, content: bytes = b"", headers: dict | None = None, status_code: int = 200):
        self.content = content
        self.headers = headers or {}
        self.status_code = status_code
        self.is_redirect = False
        self.is_permanent_redirect = False

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def iter_content(self, chunk_size: int):
        yield self.content

    def close(self) -> None:
        pass


class FakeRequests:
    def __init__(self, response=None, error: Exception | None = None):
        self.response = response
        self.error = error

    def get(self, *args, **kwargs):
        if self.error:
            raise self.error
        return self.response


def sample_script() -> dict:
    return {
        "channel": "Tech & Chips",
        "aspect_ratio": "9:16",
        "project_title": "Como os dados chegam ao processador",
        "fontes": [],
        "scenes": [
            {
                "scene_id": "scene_01",
                "role": "hook",
                "top_title": "O CAMINHO DOS DADOS",
                "bg_theme": "paper_dark_amber_alert",
                "character_preset": "blocker_cutout_character",
                "analogy_visual": "data_flow_to_processor",
                "narration": "Os dados seguem pelo caminho até o processador.",
                "caption_highlights": ["caminho até o processador"],
                "duration_sec": 8.0,
            },
            {
                "scene_id": "scene_02",
                "role": "payoff",
                "top_title": "MENOS ESPERA",
                "bg_theme": "paper_slate_cyan_flow",
                "character_preset": "inspector_cutout_character",
                "analogy_visual": "shorter_data_path",
                "narration": "Um caminho mais curto pode reduzir a espera do chip.",
                "caption_highlights": ["reduzir a espera"],
                "duration_sec": 8.0,
            },
        ],
    }


def wait_for(client: TestClient, path: str, predicate, timeout: float = 3.0) -> dict:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        response = client.get(path)
        if response.status_code == 200:
            last = response.json()
            if predicate(last):
                return last
        time.sleep(0.01)
    raise AssertionError(f"Timed out waiting for {path}; last state={last!r}")


class BackendApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db_path = self.root / "test.sqlite3"
        self.app = create_app(self.db_path, video_executor=lambda *_: None, media_executor=lambda *_: None)
        self.client = TestClient(self.app, base_url="http://127.0.0.1")
        self.client.__enter__()

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        self.temp.cleanup()

    def test_health_and_seeded_channels_and_schema_version(self) -> None:
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["database"], "ok")
        self.assertEqual(response.json()["worker"], "sequential")
        channels = self.client.get("/api/v1/channels").json()
        self.assertEqual({item["name"] for item in channels}, {"Tech & Chips", "Finanças Explicadas"})
        with database.connection(self.db_path) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 3)
            self.assertIn("progress_percent", {row["name"] for row in conn.execute("PRAGMA table_info(runs)")})

    def test_worker_recovers_persisted_queued_video_on_startup(self) -> None:
        recovery_db = self.root / "restart.sqlite3"
        database.init_db(recovery_db)
        database.create_video(
            "recovered-video", channel_name="Tech & Chips", topic="Memória HBM",
            aspect_ratio="9:16", voice_mode="edge", db_path=recovery_db,
        )

        def fake_video_worker(video_id: str, database_path: str) -> None:
            database.complete_video(
                video_id, mp4_path="recovered.mp4", srt_path="recovered.srt",
                audio_path="recovered.mp3", description_path="recovered.txt",
                script_path="recovered.json", sources=[], duration_sec=6.0,
                db_path=Path(database_path),
            )

        recovery_app = create_app(
            recovery_db, video_executor=fake_video_worker, media_executor=lambda *_: None,
        )
        with TestClient(recovery_app, base_url="http://127.0.0.1") as recovery_client:
            recovered = wait_for(
                recovery_client, "/api/videos/recovered-video",
                lambda item: item["status"] == "completed",
            )
        self.assertEqual(recovered["mp4_path"], "recovered.mp4")

    def test_v1_database_migrates_idempotently_and_preserves_existing_run(self) -> None:
        legacy_path = self.root / "legacy-v1.sqlite3"
        conn = sqlite3.connect(legacy_path)
        conn.executescript("""
            CREATE TABLE channels (
                id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE,
                default_aspect_ratio TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE scripts (
                id TEXT PRIMARY KEY, channel_id TEXT NOT NULL REFERENCES channels(id),
                channel_name TEXT NOT NULL, aspect_ratio TEXT NOT NULL, project_title TEXT NOT NULL,
                status TEXT NOT NULL, approval_method TEXT, script_json TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL, approved_at TEXT
            );
            CREATE TABLE runs (
                id TEXT PRIMARY KEY, script_id TEXT NOT NULL REFERENCES scripts(id),
                mode TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
                started_at TEXT, finished_at TEXT, exit_code INTEGER, error TEXT,
                artifacts_json TEXT NOT NULL DEFAULT '{}'
            );
            INSERT INTO channels VALUES ('tech-chips', 'Tech & Chips', '9:16', '2026-01-01T00:00:00+00:00');
            INSERT INTO scripts VALUES (
                'legacy-script', 'tech-chips', 'Tech & Chips', '9:16', 'Roteiro preservado',
                'approved', 'manual_api', '{}', '2026-01-01T00:00:00+00:00',
                '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00'
            );
            INSERT INTO runs VALUES (
                'legacy-run', 'legacy-script', 'media_dry_run', 'completed',
                '2026-01-01T00:00:00+00:00', '2026-01-01T00:01:00+00:00',
                '2026-01-01T00:02:00+00:00', 0, NULL, '{}'
            );
            PRAGMA user_version = 1;
        """)
        conn.close()

        database.init_db(legacy_path)
        database.init_db(legacy_path)
        with database.connection(legacy_path) as migrated:
            self.assertEqual(migrated.execute("PRAGMA user_version").fetchone()[0], 3)
            columns = {row["name"] for row in migrated.execute("PRAGMA table_info(runs)")}
            self.assertTrue({"progress_percent", "current_stage", "stage_message"}.issubset(columns))
            legacy_run = migrated.execute(
                "SELECT status, progress_percent, current_stage FROM runs WHERE id='legacy-run'"
            ).fetchone()
            self.assertEqual((legacy_run["status"], legacy_run["progress_percent"], legacy_run["current_stage"]),
                             ("completed", 100, "completed"))
            legacy_event = migrated.execute(
                "SELECT status, progress_percent, current_stage FROM job_events "
                "WHERE entity_type='run' AND entity_id='legacy-run'"
            ).fetchall()
            self.assertEqual(len(legacy_event), 1)
            self.assertEqual((legacy_event[0]["status"], legacy_event[0]["progress_percent"],
                              legacy_event[0]["current_stage"]), ("completed", 100, "completed"))

    def test_v2_database_migrates_recording_path_column_idempotently(self) -> None:
        legacy_path = self.root / "legacy-v2.sqlite3"
        database.init_db(legacy_path)
        database.create_video(
            "legacy-video", channel_name="Tech & Chips", topic="HBM para IA",
            aspect_ratio="9:16", voice_mode="edge", db_path=legacy_path,
        )
        channel = database.get_channel_by_name("Tech & Chips", legacy_path)
        assert channel is not None
        database.create_script(
            "legacy-script", channel["id"], "Tech & Chips", "9:16", "Roteiro legado", {}, legacy_path,
        )
        database.create_run("legacy-run", "legacy-script", legacy_path)
        database.update_run_progress("legacy-run", "auditing", 42, "Progresso v2 preservado.", legacy_path)
        with database.connection(legacy_path) as conn:
            conn.execute("ALTER TABLE videos DROP COLUMN recording_input_path")
            conn.execute("PRAGMA user_version = 2")

        database.init_db(legacy_path)
        database.init_db(legacy_path)
        with database.connection(legacy_path) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 3)
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(videos)")}
            self.assertIn("recording_input_path", columns)
            video = conn.execute("SELECT id, topic, status FROM videos WHERE id='legacy-video'").fetchone()
            self.assertEqual((video["id"], video["topic"], video["status"]),
                             ("legacy-video", "HBM para IA", "queued"))
            run = conn.execute(
                "SELECT status, progress_percent, current_stage, stage_message FROM runs WHERE id='legacy-run'",
            ).fetchone()
            self.assertEqual((run["status"], run["progress_percent"], run["current_stage"], run["stage_message"]),
                             ("running", 42, "auditing", "Progresso v2 preservado."))
            event_count = conn.execute(
                "SELECT COUNT(*) FROM job_events WHERE entity_type='run' AND entity_id='legacy-run'",
            ).fetchone()[0]
            self.assertEqual(event_count, 2)

    def test_progress_file_tail_waits_for_complete_jsonl_records(self) -> None:
        progress_path = self.root / "progress.jsonl"
        event = {"stage": "rendering", "progress_percent": 88, "message": "Renderizando."}
        progress_path.write_text(json.dumps(event) + "\n" + '{"stage":"auditing"', encoding="utf-8")
        received: list[dict] = []
        tail = ProgressFileTail(progress_path, received.append)

        tail.drain()
        self.assertEqual(received, [event])
        with progress_path.open("a", encoding="utf-8") as stream:
            stream.write(',"progress_percent":55,"message":"Auditoria."}\n')
        tail.drain()
        self.assertEqual([item["stage"] for item in received], ["rendering", "auditing"])

    def test_progress_callback_failure_does_not_discard_later_records(self) -> None:
        progress_path = self.root / "callback-error.jsonl"
        progress_path.write_text(
            '{"stage":"broken"}\n{"stage":"still-running"}\n', encoding="utf-8",
        )
        received: list[str] = []

        def callback(event: dict) -> None:
            received.append(event["stage"])
            if event["stage"] == "broken":
                raise RuntimeError("simulated callback failure")

        with self.assertLogs("motionstudio.backend.worker", level="ERROR"):
            ProgressFileTail(progress_path, callback).drain()
        self.assertEqual(received, ["broken", "still-running"])

    def test_nonlocal_host_and_cross_origin_are_rejected(self) -> None:
        self.assertEqual(self.client.get("/health", headers={"host": "attacker.example"}).status_code, 403)
        self.assertEqual(
            self.client.post("/api/v1/scripts/any/approve", headers={"origin": "https://attacker.example"}).status_code,
            403,
        )

    def test_script_approval_and_media_dry_run_uses_sequential_worker(self) -> None:
        created = self.client.post("/api/v1/scripts", json=sample_script())
        self.assertEqual(created.status_code, 201, created.text)
        script_id = created.json()["id"]
        self.assertEqual(created.json()["status"], "draft")
        self.assertEqual(self.client.post(f"/api/v1/scripts/{script_id}/media-dry-runs").status_code, 409)
        approved = self.client.post(f"/api/v1/scripts/{script_id}/approve")
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.json()["approval_method"], "manual_api")

        def fake_worker(run_id: str, reference_path: str, database_path: str) -> None:
            reference = Path(reference_path)
            self.assertTrue(reference.is_file())
            db = Path(database_path)
            self.assertIsNotNone(database.get_run(run_id, db))
            database.update_run_progress(run_id, "rendering", 85, "Render de teste.", db)
            database.set_run_state(
                run_id, "completed", db, exit_code=0, progress_percent=100,
                current_stage="completed", message="Teste concluído.",
                artifacts={"mp4": "test-only.mp4"},
            )

        self.app.state.job_worker.media_executor = fake_worker
        with patch("backend.app.main.ROOT", self.root), patch("backend.app.worker.ROOT", self.root):
            queued = self.client.post(f"/api/v1/scripts/{script_id}/media-dry-runs")
            self.assertEqual(queued.status_code, 202, queued.text)
            run_id = queued.json()["id"]
            status = wait_for(self.client, f"/api/v1/runs/{run_id}", lambda item: item["status"] == "completed")
        self.assertEqual(status["progress_percent"], 100)
        self.assertEqual(status["artifacts"]["mp4"], "test-only.mp4")
        self.assertIn("rendering", [event["current_stage"] for event in status["progress_events"]])

    def _enqueue_video(self, topic: str = "Memória HBM em aceleradores") -> dict:
        response = self.client.post("/api/videos", json={
            "channel": "Tech & Chips", "topic": topic, "aspect_ratio": "9:16", "voice_mode": "edge",
        })
        self.assertEqual(response.status_code, 202, response.text)
        return response.json()

    def test_recorded_audio_upload_requires_consent_and_hides_internal_path(self) -> None:
        metadata = {
            "channel": "Finanças Explicadas", "topic": "Juros compostos no parcelamento",
            "aspect_ratio": "9:16", "voice_authorized": True,
        }
        encoded = base64.b64encode(json.dumps(metadata, ensure_ascii=False).encode("utf-8")).decode("ascii")
        self.app.state.job_worker.enqueue = lambda *_: None
        webm_audio = b"\x1a\x45\xdf\xa3" + b"motionstudio-test-audio"
        with patch("backend.app.main.ROOT", self.root):
            response = self.client.post(
                "/api/videos/recorded", content=webm_audio,
                headers={"Content-Type": "audio/webm;codecs=opus", "X-MotionStudio-Video-Job-Base64": encoded},
            )
            self.assertEqual(response.status_code, 202, response.text)
            created = response.json()
            self.assertEqual(created["voice_mode"], "gravado")
            self.assertNotIn("recording_input_path", created)
            stored = database.get_video(created["id"], self.db_path)
            self.assertIsNotNone(stored)
            source_path = Path(stored["recording_input_path"])
            self.assertEqual(source_path.read_bytes(), webm_audio)
            expected_recordings_dir = self.root / "output" / "audio" / "recordings"
            self.assertTrue(
                source_path.parent.samefile(expected_recordings_dir),
                f"{source_path.parent} and {expected_recordings_dir} must identify the same directory",
            )
            self.assertNotIn("recording_input_path", self.client.get("/api/videos").json()[0])
            self.assertNotIn("recording_input_path", self.client.get(f"/api/videos/{created['id']}").json())
            unauthorized = dict(metadata, voice_authorized=False)
            unauthorized_header = base64.b64encode(
                json.dumps(unauthorized, ensure_ascii=False).encode("utf-8"),
            ).decode("ascii")
            rejected = self.client.post(
                "/api/videos/recorded", content=webm_audio,
                headers={"Content-Type": "audio/webm", "X-MotionStudio-Video-Job-Base64": unauthorized_header},
            )
            self.assertEqual(rejected.status_code, 422)

            mismatch = self.client.post(
                "/api/videos/recorded", content=b"not an audio container",
                headers={"Content-Type": "audio/webm", "X-MotionStudio-Video-Job-Base64": encoded},
            )
            self.assertEqual(mismatch.status_code, 415)
            with patch("backend.app.main.MAX_RECORDED_AUDIO_BYTES", 8):
                oversized = self.client.post(
                    "/api/videos/recorded", content=webm_audio,
                    headers={"Content-Type": "audio/webm", "X-MotionStudio-Video-Job-Base64": encoded},
                )
            self.assertEqual(oversized.status_code, 413)
            self.assertEqual(list(source_path.parent.iterdir()), [source_path])

    def test_video_worker_passes_audio_path_only_for_recorded_jobs(self) -> None:
        recordings = self.root / "output" / "audio" / "recordings"
        recordings.mkdir(parents=True)
        audio_path = recordings / "voice.webm"
        audio_path.write_bytes(b"\x1a\x45\xdf\xa3" + b"fixture")
        database.create_video(
            "recorded-worker", channel_name="Tech & Chips", topic="Narração gravada",
            aspect_ratio="9:16", voice_mode="gravado", recording_input_path=str(audio_path),
            db_path=self.db_path,
        )
        database.create_video(
            "edge-worker", channel_name="Tech & Chips", topic="Narração Edge",
            aspect_ratio="9:16", voice_mode="edge", db_path=self.db_path,
        )
        database.create_video(
            "cloned-worker", channel_name="Tech & Chips", topic="Narração clonada",
            aspect_ratio="9:16", voice_mode="clonado", db_path=self.db_path,
        )
        captured: list[list[str]] = []

        def fake_pipeline(command, **kwargs):
            captured.append(command)
            return 1

        with patch("backend.app.worker.ROOT", self.root), patch(
            "backend.app.worker._run_pipeline_command", side_effect=fake_pipeline,
        ):
            execute_video_job("recorded-worker", str(self.db_path))
            execute_video_job("edge-worker", str(self.db_path))
            execute_video_job("cloned-worker", str(self.db_path))

        recorded_command, edge_command, cloned_command = captured
        audio_index = recorded_command.index("--audio-path")
        self.assertEqual(Path(recorded_command[audio_index + 1]), audio_path.resolve())
        self.assertNotIn("--audio-path", edge_command)
        clone_mode_index = cloned_command.index("--modo-voz")
        self.assertEqual(cloned_command[clone_mode_index + 1], "clonado")
        self.assertNotIn("--audio-path", cloned_command)
        self.assertEqual(database.get_video("recorded-worker", self.db_path)["status"], "failed")
        self.assertEqual(database.get_video("edge-worker", self.db_path)["status"], "failed")

    def test_research_diagnostic_reaches_panel_api_through_worker(self) -> None:
        created = self._enqueue_video("Teste isolado do diagnóstico do scraper")
        message = (
            "Falha na pesquisa: falhas de leitura: texto extraído abaixo do mínimo (6); "
            "RSS=8 resultado(s), tentativas=6, páginas lidas=0."
        )

        def fake_pipeline(command, *, cwd, log_path, progress_path, callback, timeout_seconds=3600):
            callback({"stage": "failed", "progress_percent": 5, "message": message})
            return 1

        with patch("backend.app.worker.ROOT", self.root), patch(
            "backend.app.worker._run_pipeline_command", side_effect=fake_pipeline,
        ):
            execute_video_job(created["id"], str(self.db_path))

        response = self.client.get(f"/api/videos/{created['id']}")
        self.assertEqual(response.status_code, 200, response.text)
        record = response.json()
        self.assertEqual(record["status"], "failed")
        self.assertEqual(record["error"], message)
        self.assertEqual(record["stage_message"], message)
        self.assertEqual(record["progress_events"][-1]["message"], message)
        self.assertIn("item.error || item.stage_message", self.client.get("/").text)

    def test_video_jobs_run_one_at_a_time_and_store_stage_history(self) -> None:
        lock = threading.Lock()
        active = 0
        max_active = 0
        order: list[str] = []

        def fake_video_worker(video_id: str, database_path: str) -> None:
            nonlocal active, max_active
            db = Path(database_path)
            with lock:
                active += 1
                max_active = max(max_active, active)
                order.append(video_id)
            database.update_video_progress(video_id, "researching", 8, "Pesquisando fontes.", db)
            time.sleep(0.04)
            database.update_video_progress(video_id, "writing_script", 32, "Escrevendo roteiro.", db)
            database.update_video_progress(video_id, "auditing", 58, "Auditando roteiro.", db)
            database.update_video_progress(video_id, "generating_audio", 72, "Gerando narração.", db)
            database.update_video_progress(video_id, "rendering", 94, "Renderizando e validando.", db)
            database.complete_video(
                video_id, mp4_path="test.mp4", srt_path="test.srt", audio_path="test.mp3",
                description_path="test.txt", script_path="test.json", sources=[], duration_sec=12.5,
                db_path=db,
            )
            with lock:
                active -= 1

        self.app.state.job_worker.video_executor = fake_video_worker
        first = self._enqueue_video("Memória HBM em aceleradores de IA")
        second = self._enqueue_video("Interconexões em chips")
        first_done = wait_for(self.client, f"/api/videos/{first['id']}", lambda item: item["status"] == "completed")
        second_done = wait_for(self.client, f"/api/videos/{second['id']}", lambda item: item["status"] == "completed")

        self.assertEqual(max_active, 1)
        self.assertEqual(order, [first["id"], second["id"]])
        self.assertEqual(first_done["progress_percent"], 100)
        self.assertEqual(first_done["duration_sec"], 12.5)
        stages = [event["current_stage"] for event in first_done["progress_events"]]
        self.assertEqual(stages, ["queued", "researching", "writing_script", "auditing", "generating_audio", "rendering", "completed"])
        percents = [event["progress_percent"] for event in first_done["progress_events"]]
        self.assertEqual(percents, sorted(percents))
        self.assertEqual(second_done["status"], "completed")

    def test_failed_video_can_be_retried_and_attempt_is_persisted(self) -> None:
        attempts: dict[str, int] = {}

        def fake_video_worker(video_id: str, database_path: str) -> None:
            db = Path(database_path)
            attempts[video_id] = attempts.get(video_id, 0) + 1
            if attempts[video_id] == 1:
                database.update_video_progress(video_id, "researching", 10, "Pesquisa iniciada.", db)
                database.fail_video(video_id, error="Falha de teste sanitizada.", db_path=db)
                return
            database.update_video_progress(video_id, "researching", 10, "Retry iniciado.", db)
            database.complete_video(
                video_id, mp4_path="test.mp4", srt_path="test.srt", audio_path="test.mp3",
                description_path="test.txt", script_path="test.json", sources=[], duration_sec=8.0,
                db_path=db,
            )

        self.app.state.job_worker.video_executor = fake_video_worker
        queued = self._enqueue_video()
        failed = wait_for(self.client, f"/api/videos/{queued['id']}", lambda item: item["status"] == "failed")
        self.assertIn("Falha de teste", failed["error"])
        retried_response = self.client.post(f"/api/videos/{queued['id']}/retry")
        self.assertEqual(retried_response.status_code, 202, retried_response.text)
        complete = wait_for(self.client, f"/api/videos/{queued['id']}", lambda item: item["status"] == "completed")
        self.assertEqual(complete["attempt"], 2)
        self.assertEqual(attempts[queued["id"]], 2)
        self.assertEqual(self.client.post(f"/api/videos/{queued['id']}/retry").status_code, 409)

    def test_video_list_detail_and_invalid_job_input(self) -> None:
        created = self._enqueue_video()
        listed = self.client.get("/api/videos").json()
        self.assertEqual(listed[0]["id"], created["id"])
        self.assertEqual(self.client.get("/api/videos/missing").status_code, 404)
        self.assertEqual(self.client.post("/api/videos", json={
            "channel": "Canal inventado", "topic": "tema válido",
        }).status_code, 422)
        self.assertEqual(self.client.post("/api/videos", json={
            "channel": "Tech & Chips", "topic": "tema válido", "voice_mode": "clonado",
        }).status_code, 422)
        self.app.state.job_worker.enqueue = lambda *_: None
        cloud_job = self.client.post("/api/videos", json={
            "channel": "Tech & Chips", "topic": "voz própria via ElevenLabs",
            "voice_mode": "clonado", "voice_authorized": True,
        })
        self.assertEqual(cloud_job.status_code, 202, cloud_job.text)
        self.assertEqual(cloud_job.json()["voice_mode"], "clonado")
        self.assertEqual(self.client.post("/api/videos", json={
            "channel": "Tech & Chips", "topic": " " ,
        }).status_code, 422)

    def test_invalid_placeholder_and_mid_video_cta_are_rejected(self) -> None:
        invalid = sample_script()
        invalid["scenes"][0]["narration"] = "A memória está N/D neste exemplo."
        invalid["scenes"][0]["caption_highlights"] = ["memória está N/D"]
        self.assertEqual(self.client.post("/api/v1/scripts", json=invalid).status_code, 422)
        invalid = sample_script()
        invalid["scenes"][0]["narration"] = "Inscreva-se agora e veja como os dados chegam ao chip."
        invalid["scenes"][0]["caption_highlights"] = ["dados chegam ao chip"]
        self.assertEqual(self.client.post("/api/v1/scripts", json=invalid).status_code, 422)

    def test_extra_fields_are_rejected(self) -> None:
        invalid = sample_script()
        invalid["api_key"] = "must-not-be-accepted"
        self.assertEqual(self.client.post("/api/v1/scripts", json=invalid).status_code, 422)


class ScraperDiagnosticsTests(unittest.TestCase):
    def test_short_page_records_reason_host_and_length_without_url(self) -> None:
        url = "https://publisher.example/story"
        response = FakeResponse(
            content=b"<html><body>texto curto</body></html>",
            headers={"Content-Type": "text/html; charset=utf-8"},
        )
        tools = ResearchTools()
        tools.allowed_urls.add(url)
        with patch.object(ResearchTools, "_get_requests", return_value=FakeRequests(response)), \
                patch("agents.pipeline_runner._public_http_url", side_effect=lambda value: value):
            result = tools.fetch(url)
        summary = tools.diagnostic_summary()
        self.assertIn("texto extraído muito curto", result["error"])
        self.assertEqual(summary["fetch_attempts"], 1)
        self.assertEqual(summary["pages_read"], 0)
        self.assertEqual(summary["failure_categories"], {"texto extraído abaixo do mínimo": 1})
        self.assertEqual(summary["failed_hosts"], ["publisher.example"])
        self.assertNotIn("url", summary)
        serialized_summary = json.dumps(summary, ensure_ascii=False)
        self.assertNotIn(url, serialized_summary)
        self.assertNotIn("texto curto", serialized_summary)

    def test_empty_rss_is_distinguished_from_failed_request(self) -> None:
        empty_response = FakeResponse(content=b"<rss><channel></channel></rss>")
        empty_tools = ResearchTools()
        with patch.object(ResearchTools, "_get_requests", return_value=FakeRequests(empty_response)):
            result = empty_tools.search("tema de teste")
        self.assertEqual(result["results"], [])
        self.assertEqual(empty_tools.diagnostic_summary()["rss_empty_searches"], 1)
        self.assertEqual(empty_tools.diagnostic_summary()["failure_summary"], "RSS sem resultados")

        unavailable_tools = ResearchTools()
        with patch.object(
            ResearchTools, "_get_requests", return_value=FakeRequests(error=TimeoutError("simulated")),
        ):
            failed = unavailable_tools.search("tema de teste")
        summary = unavailable_tools.diagnostic_summary()
        self.assertIn("tempo esgotado", failed["error"])
        self.assertEqual(summary["rss_errors"], ["TimeoutError (tempo esgotado)"])
        self.assertIn("RSS indisponível", summary["failure_summary"])

    def test_localhost_guard_remains_enabled(self) -> None:
        with self.assertRaisesRegex(ValueError, "host local ou não público bloqueado"):
            _public_http_url("http://127.0.0.1/private")


class WorkerEncodingTests(unittest.TestCase):
    def test_subprocess_forces_utf8_environment(self) -> None:
        captured: dict = {}

        class FinishedProcess:
            returncode = 0

            def poll(self):
                return 0

        def fake_popen(*args, **kwargs):
            captured.update(kwargs)
            return FinishedProcess()

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch("backend.app.worker.subprocess.Popen", side_effect=fake_popen):
                code = _run_pipeline_command(
                    ["python", "-c", "pass"], cwd=root, log_path=root / "pipeline.log",
                    progress_path=root / "progress.jsonl", callback=lambda _: None,
                )
        self.assertEqual(code, 0)
        self.assertEqual(captured["env"]["PYTHONIOENCODING"], "utf-8")
        self.assertEqual(captured["env"]["PYTHONUTF8"], "1")


class ScriptSchemaTests(unittest.TestCase):
    def test_valid_script_serializes_to_pipeline_shape(self) -> None:
        model = VideoScript.model_validate(sample_script())
        self.assertEqual(set(model.model_dump(mode="json")),
                         {"channel", "aspect_ratio", "project_title", "fontes", "scenes"})

    def test_non_public_source_scheme_is_rejected(self) -> None:
        invalid = sample_script()
        invalid["fontes"] = [{"titulo": "bad", "url": "file:///secret"}]
        with self.assertRaises(ValidationError):
            VideoScript.model_validate(invalid)

    def test_video_job_strips_topic_and_defaults_to_vertical_edge_voice(self) -> None:
        model = VideoJobCreate.model_validate({"channel": "Tech & Chips", "topic": "  HBM   para IA  "})
        self.assertEqual(model.topic, "HBM para IA")
        self.assertEqual(model.aspect_ratio, "9:16")
        self.assertEqual(model.voice_mode, "edge")
        with self.assertRaises(ValidationError):
            VideoJobCreate.model_validate({
                "channel": "Tech & Chips", "topic": "Voz clonada", "voice_mode": "clonado",
            })
        consented = VideoJobCreate.model_validate({
            "channel": "Tech & Chips", "topic": "Voz clonada",
            "voice_mode": "clonado", "voice_authorized": True,
        })
        self.assertEqual(consented.voice_mode, "clonado")

    def test_recorded_video_job_requires_explicit_voice_authorization(self) -> None:
        payload = {
            "channel": "Finanças Explicadas", "topic": "Juros no parcelamento",
            "voice_authorized": True,
        }
        self.assertTrue(RecordedVideoJobCreate.model_validate(payload).voice_authorized)
        with self.assertRaises(ValidationError):
            RecordedVideoJobCreate.model_validate({key: value for key, value in payload.items()
                                                   if key != "voice_authorized"})


if __name__ == "__main__":
    unittest.main()
