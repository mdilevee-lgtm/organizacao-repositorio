from __future__ import annotations

import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from . import database

ROOT = Path(__file__).resolve().parents[2]
LOGGER = logging.getLogger("motionstudio.backend.worker")
ProgressCallback = Callable[[dict[str, Any]], None]


class ProgressFileTail:
    """Read complete JSONL progress records appended by pipeline_runner.py."""

    def __init__(self, path: Path, callback: ProgressCallback) -> None:
        self.path = path
        self.callback = callback
        self.offset = 0

    def drain(self) -> None:
        if not self.path.is_file():
            return
        with self.path.open("r", encoding="utf-8") as stream:
            stream.seek(self.offset)
            while True:
                start = stream.tell()
                line = stream.readline()
                if not line:
                    break
                if not line.endswith("\n"):
                    stream.seek(start)
                    break
                self.offset = stream.tell()
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(event, dict):
                    try:
                        self.callback(event)
                    except Exception:
                        LOGGER.exception("progress_event_callback_failed")


def _run_pipeline_command(
    command: list[str], *, cwd: Path, log_path: Path, progress_path: Path,
    callback: ProgressCallback, timeout_seconds: int = 3600,
) -> int:
    progress_path.parent.mkdir(parents=True, exist_ok=True)
    progress_path.write_text("", encoding="utf-8")
    tail = ProgressFileTail(progress_path, callback)
    started = time.monotonic()
    with log_path.open("w", encoding="utf-8", errors="replace") as log_file:
        try:
            child_env = os.environ.copy()
            child_env["PYTHONIOENCODING"] = "utf-8"
            child_env["PYTHONUTF8"] = "1"
            process = subprocess.Popen(
                command,
                cwd=cwd,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                text=True,
                env=child_env,
            )
        except OSError as exc:
            raise RuntimeError("Não foi possível iniciar o pipeline local.") from exc
        while process.poll() is None:
            tail.drain()
            if time.monotonic() - started > timeout_seconds:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                tail.drain()
                raise TimeoutError("Pipeline excedeu o limite de 60 minutos.")
            time.sleep(0.2)
        return_code = int(process.returncode or 0)
    tail.drain()
    return return_code


def _run_progress_callback(db_path: Path, run_id: str) -> ProgressCallback:
    def update(event: dict[str, Any]) -> None:
        stage = str(event.get("stage", "running"))
        if stage == "completed":
            database.set_run_state(
                run_id, "completed", db_path, exit_code=0, progress_percent=100,
                current_stage="completed", message=str(event.get("message", "Dry-run concluído.")),
            )
            return
        if stage == "failed":
            database.set_run_state(
                run_id, "failed", db_path, exit_code=1,
                current_stage="failed", message=str(event.get("message", "Dry-run falhou.")),
                error=str(event.get("message", "Dry-run falhou.")),
            )
            return
        database.update_run_progress(
            run_id, stage, int(event.get("progress_percent", 1)),
            str(event.get("message", "Executando pipeline de mídia.")), db_path,
        )
    return update


def execute_media_dry_run(run_id: str, reference_path: str, database_path: str) -> None:
    """Process an approved script through the media-only CLI mode; no model/research calls."""
    db_path = Path(database_path)
    run = database.get_run(run_id, db_path)
    if not run:
        return
    script_record = database.get_script(run["script_id"], db_path)
    if not script_record:
        database.set_run_state(run_id, "failed", db_path, error="Roteiro associado não encontrado.")
        return
    run_directory = ROOT / "output" / "backend_runs" / run_id
    run_directory.mkdir(parents=True, exist_ok=True)
    progress_path = run_directory / "progress.jsonl"
    log_path = run_directory / "pipeline.log"
    script = script_record["script"]
    command = [
        sys.executable, str(ROOT / "agents" / "pipeline_runner.py"),
        "--canal", script["channel"],
        "--formato", "vertical" if script["aspect_ratio"] == "9:16" else "horizontal",
        "--aspect-ratio", script["aspect_ratio"],
        "--reference-script", reference_path,
        "--progress-file", str(progress_path),
        "--dry-run",
    ]
    callback = _run_progress_callback(db_path, run_id)
    database.set_run_state(run_id, "running", db_path, current_stage="starting", message="Iniciando dry-run de mídia.")
    try:
        code = _run_pipeline_command(
            command, cwd=ROOT, log_path=log_path, progress_path=progress_path, callback=callback,
        )
        artifacts: dict[str, str] = {}
        if log_path.is_file():
            for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
                label, separator, value = line.partition(": ")
                if separator and label in {"MP3", "SRT", "MP4"} and value.strip():
                    artifacts[label.lower()] = value.strip().split(" (", 1)[0]
        if code == 0:
            database.set_run_state(
                run_id, "completed", db_path, exit_code=0, progress_percent=100,
                current_stage="completed", message="Dry-run de mídia concluído e validado.", artifacts=artifacts,
            )
            LOGGER.info("media_dry_run_completed run_id=%s", run_id)
        else:
            database.set_run_state(
                run_id, "failed", db_path, exit_code=code,
                error="Dry-run falhou; consulte o log local do backend.",
                current_stage="failed", message="Dry-run de mídia falhou.", artifacts=artifacts,
            )
            LOGGER.warning("media_dry_run_failed run_id=%s exit_code=%s", run_id, code)
    except TimeoutError:
        database.set_run_state(
            run_id, "failed", db_path, error="Dry-run excedeu o limite de 60 minutos.",
            current_stage="failed", message="Dry-run excedeu o limite de 60 minutos.",
        )
        LOGGER.warning("media_dry_run_timeout run_id=%s", run_id)
    except Exception:
        database.set_run_state(
            run_id, "failed", db_path, error="Erro no worker; consulte o log local do backend.",
            current_stage="failed", message="Erro no worker de dry-run.",
        )
        LOGGER.exception("media_dry_run_unexpected_error run_id=%s", run_id)


def execute_video_job(video_id: str, database_path: str) -> None:
    """Run one real Research -> Writer -> Supervisor -> media pipeline job."""
    db_path = Path(database_path)
    video = database.get_video(video_id, db_path)
    if not video:
        return
    job_directory = ROOT / "output" / "backend_jobs" / video_id
    script_output = job_directory / "scripts"
    job_directory.mkdir(parents=True, exist_ok=True)
    progress_path = job_directory / "progress.jsonl"
    log_path = job_directory / "pipeline.log"

    def update(event: dict[str, Any]) -> None:
        stage = str(event.get("stage", "researching"))
        message = str(event.get("message", "Pipeline em execução."))
        if stage == "failed":
            database.fail_video(video_id, error=message, db_path=db_path)
            return
        if stage == "completed":
            return
        try:
            percent = int(event.get("progress_percent", 1))
        except (TypeError, ValueError):
            percent = 1
        try:
            database.update_video_progress(video_id, stage, percent, message, db_path)
        except ValueError:
            LOGGER.warning("ignored_invalid_progress_stage video_id=%s stage=%s", video_id, stage)

    command = [
        sys.executable, str(ROOT / "agents" / "pipeline_runner.py"),
        "--channel", video["channel_name"],
        "--topic", video["topic"],
        "--aspect-ratio", video["aspect_ratio"],
        "--scene-count", "3" if video["aspect_ratio"] == "9:16" else "6",
        "--modo-voz", video["voice_mode"],
        "--output-dir", str(script_output),
        "--progress-file", str(progress_path),
    ]
    if video["voice_mode"] == "gravado":
        source_value = video.get("recording_input_path")
        recording_root = (ROOT / "output" / "audio" / "recordings").resolve()
        try:
            if not isinstance(source_value, str) or not source_value:
                raise ValueError("missing recording")
            source_path = Path(source_value).resolve(strict=True)
            source_path.relative_to(recording_root)
            if not source_path.is_file():
                raise ValueError("recording is not a file")
        except (OSError, RuntimeError, ValueError):
            database.fail_video(
                video_id,
                error="Gravação de entrada ausente ou inválida; envie novamente o áudio antes de tentar.",
                db_path=db_path,
            )
            LOGGER.warning("recorded_audio_missing_or_invalid video_id=%s", video_id)
            return
        command.extend(["--audio-path", str(source_path)])
    database.update_video_progress(video_id, "researching", 1, "Iniciando produção completa.", db_path)
    try:
        code = _run_pipeline_command(
            command, cwd=ROOT, log_path=log_path, progress_path=progress_path, callback=update,
        )
        if code != 0:
            current = database.get_video(video_id, db_path) or video
            if current["status"] != "failed":
                database.fail_video(
                    video_id,
                    error=f"Pipeline encerrou com código {code}; consulte output/backend_jobs/{video_id}/pipeline.log.",
                    db_path=db_path,
                )
            return

        run_directories = sorted(
            (path for path in script_output.iterdir() if path.is_dir()),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        ) if script_output.is_dir() else []
        if not run_directories:
            raise RuntimeError("Pipeline terminou sem criar a pasta de execução esperada.")
        run_directory = run_directories[0]
        script_path = run_directory / "approved_script.json"
        media_path = run_directory / "media.json"
        if not script_path.is_file() or not media_path.is_file():
            raise RuntimeError("Pipeline terminou sem roteiro aprovado e metadados de mídia.")
        script = json.loads(script_path.read_text(encoding="utf-8"))
        media = json.loads(media_path.read_text(encoding="utf-8"))
        required_paths = {
            "mp4": Path(str(media.get("video_path", ""))),
            "srt": Path(str(media.get("srt_path", ""))),
            "audio": Path(str(media.get("audio_path", ""))),
            "description": Path(str(media.get("description_path", ""))),
        }
        missing = [name for name, path in required_paths.items() if not path.is_file()]
        if missing:
            raise RuntimeError("Artefatos finais ausentes: " + ", ".join(missing))
        database.complete_video(
            video_id,
            mp4_path=str(required_paths["mp4"].resolve()),
            srt_path=str(required_paths["srt"].resolve()),
            audio_path=str(required_paths["audio"].resolve()),
            description_path=str(required_paths["description"].resolve()),
            script_path=str(script_path.resolve()),
            sources=script.get("fontes", []),
            duration_sec=float(media["duration_sec"]),
            db_path=db_path,
        )
        LOGGER.info("video_job_completed video_id=%s", video_id)
    except Exception:
        current = database.get_video(video_id, db_path) or video
        if current["status"] != "failed":
            database.fail_video(
                video_id,
                error=f"Falha na etapa {current['current_stage']}; consulte output/backend_jobs/{video_id}/pipeline.log.",
                db_path=db_path,
            )
        LOGGER.exception("video_job_failed video_id=%s", video_id)


class SequentialJobWorker:
    """One in-process worker thread; SQLite is the durable source of queued work."""

    def __init__(self, db_path: Path, *, video_executor=execute_video_job,
                 media_executor=execute_media_dry_run) -> None:
        self.db_path = Path(db_path)
        self.video_executor = video_executor
        self.media_executor = media_executor
        self._queue: queue.Queue[tuple[str, str] | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._stopping = threading.Event()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stopping.clear()
        self._queue = queue.Queue()
        queued_jobs = database.list_queued_jobs(self.db_path)
        for item in queued_jobs:
            self._queue.put((item["kind"], item["id"]))
        self._thread = threading.Thread(target=self._run, name="motionstudio-job-worker", daemon=True)
        self._thread.start()

    def enqueue(self, kind: str, job_id: str) -> None:
        if kind not in {"video", "run"}:
            raise ValueError("Tipo de job inválido.")
        if self._stopping.is_set():
            raise RuntimeError("Worker está encerrando e não aceita novos jobs.")
        self._queue.put((kind, job_id))

    def stop(self, timeout: float = 5.0) -> None:
        self._stopping.set()
        self._queue.put(None)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)

    def _run(self) -> None:
        while True:
            try:
                item = self._queue.get(timeout=0.25)
            except queue.Empty:
                if self._stopping.is_set():
                    return
                continue
            try:
                if item is None:
                    return
                if self._stopping.is_set():
                    continue
                kind, job_id = item
                if kind == "video":
                    self.video_executor(job_id, str(self.db_path))
                else:
                    run = database.get_run(job_id, self.db_path)
                    if not run:
                        continue
                    reference_path = ROOT / "output" / "backend_runs" / job_id / "approved_script.json"
                    self.media_executor(job_id, str(reference_path), str(self.db_path))
            except Exception:
                LOGGER.exception("worker_dispatch_failed")
            finally:
                self._queue.task_done()
