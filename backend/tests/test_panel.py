from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import database
from backend.app.main import create_app


class PanelApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "project"
        self.pilot_dir = self.root / "output" / "videos" / "pilotos"
        self.audio_dir = self.root / "output" / "audio"
        self.run_dir = self.root / "output" / "roteiros_aprovados" / "fixture_run"
        self.pilot_dir.mkdir(parents=True)
        self.audio_dir.mkdir(parents=True)
        self.run_dir.mkdir(parents=True)
        self.video_path = self.pilot_dir / "tech-chips-panel-fixture.mp4"
        self.srt_path = self.pilot_dir / "tech-chips-panel-fixture.srt"
        self.audio_path = self.audio_dir / "tech-chips-panel-fixture.mp3"
        self.description_path = self.pilot_dir / "tech-chips-panel-fixture_descricao.txt"
        self.script_path = self.run_dir / "approved_script.json"
        self.video_path.write_bytes(b"test mp4 payload")
        self.srt_path.write_text("1\n00:00:00,000 --> 00:00:01,000\nTeste.\n", encoding="utf-8")
        self.audio_path.write_bytes(b"test mp3 payload")
        self.description_path.write_text(
            "Como os dados chegam ao processador\n\nResumo do teste local.", encoding="utf-8",
        )
        self.script_path.write_text(json.dumps({
            "channel": "Tech & Chips",
            "aspect_ratio": "9:16",
            "project_title": "Como os dados chegam ao processador",
            "fontes": [{"titulo": "Documentação técnica", "url": "https://example.org/docs"}],
            "scenes": [],
        }), encoding="utf-8")
        (self.run_dir / "media.json").write_text(json.dumps({
            "video_path": str(self.video_path),
            "srt_path": str(self.srt_path),
            "audio_path": str(self.audio_path),
            "description_path": str(self.description_path),
            "script_path": str(self.script_path),
            "duration_sec": 1.0,
            "aspect_ratio": "9:16",
        }), encoding="utf-8")
        self.db_path = Path(self.temp.name) / "panel.sqlite3"
        with patch("backend.app.main.ROOT", self.root):
            app = create_app(self.db_path, video_executor=lambda *_: None, media_executor=lambda *_: None)
        self.client = TestClient(app, base_url="http://127.0.0.1")
        self.client.__enter__()

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        self.temp.cleanup()

    def test_home_page_and_legacy_library_expose_player_metadata(self) -> None:
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("MotionStudio-YT", home.text)
        self.assertIn("Copiar descrição + fontes", home.text)
        self.assertIn("Tentar novamente", home.text)
        self.assertIn("if(changed)renderItems()", home.text)
        self.assertIn('option value="gravado"', home.text)
        self.assertIn('id="recording-controls"', home.text)
        self.assertIn('id="recording-preview"', home.text)
        self.assertIn('id="record-cancel"', home.text)
        self.assertIn('id="voice-authorized"', home.text)
        self.assertIn("/api/videos/recorded", home.text)

        listing = self.client.get("/api/library")
        self.assertEqual(listing.status_code, 200, listing.text)
        self.assertEqual(len(listing.json()), 1)
        item = listing.json()[0]
        self.assertTrue(item["is_legacy"])
        self.assertEqual(item["title"], "Como os dados chegam ao processador")
        self.assertTrue(item["files"]["mp4"])

        detail = self.client.get(f"/api/library/{item['id']}")
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(detail.json()["sources"][0]["url"], "https://example.org/docs")
        self.assertIn("Resumo do teste local", detail.json()["description"])
        self.assertIn("/media/", detail.json()["files"]["mp4"])

    def test_media_route_serves_inline_video_and_attachment_downloads(self) -> None:
        item = self.client.get("/api/library").json()[0]
        inline = self.client.get(f"/media/{item['id']}/mp4")
        self.assertEqual(inline.status_code, 200)
        self.assertEqual(inline.headers["content-type"], "video/mp4")
        self.assertTrue(inline.headers["content-disposition"].startswith("inline;"))
        self.assertEqual(inline.content, self.video_path.read_bytes())

        download = self.client.get(f"/media/{item['id']}/srt?download=true")
        self.assertEqual(download.status_code, 200)
        self.assertTrue(download.headers["content-disposition"].startswith("attachment;"))
        self.assertIn("00:00:00,000", download.text)

    def test_custom_channel_is_explained_and_not_enqueued(self) -> None:
        response = self.client.post("/api/videos", json={
            "channel": "Ciência em Minutos", "topic": "Tema de teste", "aspect_ratio": "9:16",
        })
        self.assertEqual(response.status_code, 422)
        self.assertIn("dossiê editorial", response.json()["detail"])
        self.assertEqual(self.client.get("/api/videos").json(), [])

    def test_delete_removes_only_completed_database_record(self) -> None:
        record = database.create_video(
            "completed-panel-record", channel_name="Tech & Chips", topic="Fixture",
            aspect_ratio="9:16", voice_mode="edge", db_path=self.db_path,
        )
        database.complete_video(
            record["id"], mp4_path=str(self.video_path), srt_path=str(self.srt_path),
            audio_path=str(self.audio_path), description_path=str(self.description_path),
            script_path=str(self.script_path), sources=[], duration_sec=1.0, db_path=self.db_path,
        )
        deleted = self.client.delete(f"/api/videos/{record['id']}")
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertFalse(deleted.json()["files_deleted"])
        self.assertIsNone(database.get_video(record["id"], self.db_path))
        self.assertTrue(self.video_path.is_file())
        self.assertEqual(self.client.delete("missing-record").status_code, 404)

        active = database.create_video(
            "active-panel-record", channel_name="Tech & Chips", topic="Em execução",
            aspect_ratio="9:16", voice_mode="edge", db_path=self.db_path,
        )
        blocked = self.client.delete(f"/api/videos/{active['id']}")
        self.assertEqual(blocked.status_code, 409)

    def test_create_video_route_accepts_supported_channel_and_persists_job(self) -> None:
        created = self.client.post("/api/videos", json={
            "channel": "  Tech  &  Chips ", "topic": "Teste do painel", "aspect_ratio": "16:9",
        })
        self.assertEqual(created.status_code, 202, created.text)
        self.assertEqual(created.json()["channel_name"], "Tech & Chips")
        self.assertEqual(created.json()["aspect_ratio"], "16:9")
        self.assertEqual(self.client.get("/api/library").status_code, 200)

    def test_invalid_local_media_id_does_not_serve_arbitrary_files(self) -> None:
        response = self.client.get("/media/local-00000000000000000000/mp4")
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
