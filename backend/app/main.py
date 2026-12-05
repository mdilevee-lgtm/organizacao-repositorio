from __future__ import annotations

import json
import logging
import base64
import binascii
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, Header, HTTPException, Query, Request
from pydantic import ValidationError
from starlette.responses import JSONResponse

from . import database
from .schemas import RecordedVideoJobCreate, VideoJobCreate, VideoScript
from .worker import SequentialJobWorker, execute_media_dry_run, execute_video_job
from .panel import create_panel_router

ROOT = Path(__file__).resolve().parents[2]
LOGGER = logging.getLogger("motionstudio.backend")
MAX_RECORDED_AUDIO_BYTES = 100 * 1024 * 1024
RECORDED_AUDIO_SUFFIXES = {
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/mp4": ".m4a",
    "audio/wav": ".wav",
    "audio/wave": ".wav",
    "audio/x-wav": ".wav",
    "audio/mpeg": ".mp3",
    "audio/aac": ".aac",
}


def _recording_signature_matches(content_type: str, prefix: bytes) -> bool:
    if content_type == "audio/webm":
        return prefix.startswith(b"\x1a\x45\xdf\xa3")
    if content_type == "audio/ogg":
        return prefix.startswith(b"OggS")
    if content_type in {"audio/wav", "audio/wave", "audio/x-wav"}:
        return prefix.startswith(b"RIFF") and prefix[8:12] == b"WAVE"
    if content_type == "audio/mp4":
        return len(prefix) >= 8 and prefix[4:8] == b"ftyp"
    if content_type == "audio/mpeg":
        return prefix.startswith(b"ID3") or (
            len(prefix) >= 2 and prefix[0] == 0xFF and prefix[1] & 0xE0 == 0xE0
        )
    if content_type == "audio/aac":
        return len(prefix) >= 2 and prefix[0] == 0xFF and prefix[1] & 0xF6 == 0xF0
    return False


def _script_record(record: dict[str, Any]) -> dict[str, Any]:
    return record


def _run_record(record: dict[str, Any], db_path: Path) -> dict[str, Any]:
    result = dict(record)
    result["progress_events"] = database.list_job_events("run", record["id"], db_path)
    return result


def _safe_artifact_text(value: str | None, *, max_bytes: int = 1_000_000) -> str | None:
    if not value:
        return None
    try:
        path = Path(value).resolve(strict=True)
        path.relative_to(ROOT.resolve())
        if not path.is_file() or path.stat().st_size > max_bytes:
            return None
        return path.read_text(encoding="utf-8-sig")
    except (OSError, ValueError, UnicodeError):
        return None


def _video_detail(record: dict[str, Any], db_path: Path) -> dict[str, Any]:
    result = _public_video_record(record)
    result["progress_events"] = database.list_job_events("video", record["id"], db_path)
    script_text = _safe_artifact_text(record.get("script_path"))
    if script_text:
        try:
            result["script"] = json.loads(script_text)
        except json.JSONDecodeError:
            result["script"] = None
    else:
        result["script"] = None
    result["description"] = _safe_artifact_text(record.get("description_path"), max_bytes=250_000)
    return result


def _public_video_record(record: dict[str, Any]) -> dict[str, Any]:
    result = dict(record)
    result.pop("recording_input_path", None)
    return result


def create_app(
    database_path: Path | None = None,
    *,
    video_executor=execute_video_job,
    media_executor=execute_media_dry_run,
) -> FastAPI:
    db_path = Path(database_path or database.DB_PATH)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        database.init_db(db_path)
        interrupted_runs, interrupted_videos = database.mark_interrupted_jobs(db_path)
        if interrupted_runs or interrupted_videos:
            LOGGER.warning("marked_interrupted_jobs runs=%s videos=%s", interrupted_runs, interrupted_videos)
        worker = SequentialJobWorker(
            db_path, video_executor=video_executor, media_executor=media_executor,
        )
        app.state.job_worker = worker
        worker.start()
        try:
            yield
        finally:
            worker.stop()

    app = FastAPI(
        title="MotionStudio-YT API",
        version="0.2.0",
        description=(
            "Backend local com fila sequencial, progresso persistido e execução do pipeline. "
            "Jobs de vídeo completos usam pesquisa, roteiro, auditoria e mídia; jobs de script existentes continuam dry-run de mídia."
        ),
        lifespan=lifespan,
    )

    app.include_router(create_panel_router(db_path, ROOT))

    @app.middleware("http")
    async def local_host_guard(request: Request, call_next):
        authority = request.headers.get("host", "")
        host = urlsplit(f"//{authority}").hostname
        if host not in {"127.0.0.1", "localhost", "::1"}:
            return JSONResponse(status_code=403, content={"detail": "A API aceita somente hosts locais."})
        origin = request.headers.get("origin")
        if origin and (
            urlsplit(origin).scheme != "http"
            or urlsplit(origin).netloc.casefold() != authority.casefold()
        ):
            return JSONResponse(status_code=403, content={"detail": "Origem cross-origin não permitida."})
        return await call_next(request)

    @app.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        try:
            with database.connection(db_path) as conn:
                conn.execute("SELECT 1").fetchone()
        except Exception as exc:
            LOGGER.exception("health_check_failed")
            raise HTTPException(status_code=503, detail="Banco SQLite indisponível.") from exc
        return {"status": "ok", "service": "motionstudio-api", "database": "ok", "worker": "sequential"}

    @app.get("/api/v1/channels", tags=["channels"])
    def get_channels() -> list[dict[str, Any]]:
        return database.list_channels(db_path)

    @app.post("/api/v1/scripts", status_code=201, tags=["scripts"])
    def create_script(payload: VideoScript) -> dict[str, Any]:
        channel = database.get_channel_by_name(payload.channel, db_path)
        if not channel:
            raise HTTPException(status_code=422, detail="Canal não cadastrado.")
        script_id = str(uuid.uuid4())
        try:
            record = database.create_script(
                script_id=script_id,
                channel_id=channel["id"],
                channel_name=payload.channel,
                aspect_ratio=payload.aspect_ratio,
                project_title=payload.project_title,
                script_json=payload.model_dump(mode="json"),
                db_path=db_path,
            )
        except Exception as exc:
            LOGGER.exception("script_create_failed script_id=%s", script_id)
            raise HTTPException(status_code=500, detail="Não foi possível armazenar o roteiro.") from exc
        return _script_record(record)

    @app.get("/api/v1/scripts", tags=["scripts"])
    def get_scripts(
        channel: str | None = Query(default=None),
        status: Literal["draft", "approved"] | None = Query(default=None),
        limit: int = Query(default=100, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> list[dict[str, Any]]:
        if channel is not None and channel not in {"Tech & Chips", "Finanças Explicadas"}:
            raise HTTPException(status_code=422, detail="Canal não reconhecido.")
        return database.list_scripts(channel, status, limit, offset, db_path)

    @app.get("/api/v1/scripts/{script_id}", tags=["scripts"])
    def get_script(script_id: str) -> dict[str, Any]:
        record = database.get_script(script_id, db_path)
        if not record:
            raise HTTPException(status_code=404, detail="Roteiro não encontrado.")
        return _script_record(record)

    @app.post("/api/v1/scripts/{script_id}/approve", tags=["scripts"])
    def approve_script(script_id: str) -> dict[str, Any]:
        record = database.get_script(script_id, db_path)
        if not record:
            raise HTTPException(status_code=404, detail="Roteiro não encontrado.")
        if record["status"] == "draft":
            record = database.approve_script(script_id, db_path)
        assert record is not None
        return _script_record(record)

    @app.post("/api/v1/scripts/{script_id}/media-dry-runs", status_code=202, tags=["runs"])
    def start_media_dry_run(script_id: str, request: Request) -> dict[str, Any]:
        record = database.get_script(script_id, db_path)
        if not record:
            raise HTTPException(status_code=404, detail="Roteiro não encontrado.")
        if record["status"] != "approved":
            raise HTTPException(status_code=409, detail="Aprove o roteiro antes de solicitar o dry-run.")

        run_id = str(uuid.uuid4())
        run_directory = ROOT / "output" / "backend_runs" / run_id
        run_directory.mkdir(parents=True, exist_ok=False)
        reference_path = run_directory / "approved_script.json"
        reference_path.write_text(
            json.dumps(record["script"], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        run = database.create_run(run_id, script_id, db_path)
        request.app.state.job_worker.enqueue("run", run_id)
        return _run_record(run, db_path)

    @app.get("/api/v1/runs", tags=["runs"])
    def get_runs(
        script_id: str | None = Query(default=None),
        limit: int = Query(default=100, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> list[dict[str, Any]]:
        return database.list_runs(script_id, limit, offset, db_path)

    @app.get("/api/v1/runs/{run_id}", tags=["runs"])
    def get_run(run_id: str) -> dict[str, Any]:
        record = database.get_run(run_id, db_path)
        if not record:
            raise HTTPException(status_code=404, detail="Execução não encontrada.")
        return _run_record(record, db_path)

    @app.post("/api/videos", status_code=202, tags=["videos"])
    def create_video(payload: VideoJobCreate, request: Request) -> dict[str, Any]:
        if not database.get_channel_by_name(payload.channel, db_path):
            raise HTTPException(
                status_code=422,
                detail="Canal ainda não configurado. Adicione o dossiê editorial e o suporte no pipeline antes de produzir.",
            )
        video_id = str(uuid.uuid4())
        try:
            record = database.create_video(
                video_id,
                channel_name=payload.channel,
                topic=payload.topic,
                aspect_ratio=payload.aspect_ratio,
                voice_mode=payload.voice_mode,
                db_path=db_path,
            )
            request.app.state.job_worker.enqueue("video", video_id)
        except Exception as exc:
            LOGGER.exception("video_job_enqueue_failed video_id=%s", video_id)
            raise HTTPException(status_code=500, detail="Não foi possível enfileirar o vídeo.") from exc
        return _public_video_record(record)

    @app.post("/api/videos/recorded", status_code=202, tags=["videos"])
    async def create_recorded_video(
        request: Request,
        metadata_base64: str = Header(alias="X-MotionStudio-Video-Job-Base64"),
    ) -> dict[str, Any]:
        if len(metadata_base64) > 8192:
            raise HTTPException(status_code=413, detail="Metadados do job excedem o limite permitido.")
        try:
            metadata_json = base64.b64decode(metadata_base64, validate=True).decode("utf-8")
            metadata = RecordedVideoJobCreate.model_validate(json.loads(metadata_json))
        except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError, ValidationError) as exc:
            raise HTTPException(status_code=422, detail="Metadados do job de gravação são inválidos.") from exc
        if not database.get_channel_by_name(metadata.channel, db_path):
            raise HTTPException(status_code=422, detail="Canal não cadastrado.")

        content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().casefold()
        suffix = RECORDED_AUDIO_SUFFIXES.get(content_type)
        if not suffix:
            raise HTTPException(status_code=415, detail="Formato de áudio não aceito para gravação local.")
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                declared_size = int(content_length)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="Content-Length inválido.") from exc
            if declared_size > MAX_RECORDED_AUDIO_BYTES:
                raise HTTPException(status_code=413, detail="Gravação excede o limite de 100 MB.")

        video_id = str(uuid.uuid4())
        recording_dir = ROOT / "output" / "audio" / "recordings"
        temporary_path = recording_dir / f".{video_id}{suffix}.part"
        recording_path = recording_dir / f"{video_id}{suffix}"
        total_bytes = 0
        prefix = bytearray()
        created_record = False
        try:
            recording_dir.mkdir(parents=True, exist_ok=True)
            with temporary_path.open("xb") as stream:
                async for chunk in request.stream():
                    if not chunk:
                        continue
                    total_bytes += len(chunk)
                    if total_bytes > MAX_RECORDED_AUDIO_BYTES:
                        raise HTTPException(status_code=413, detail="Gravação excede o limite de 100 MB.")
                    if len(prefix) < 16:
                        prefix.extend(chunk[:16 - len(prefix)])
                    stream.write(chunk)
            if total_bytes == 0:
                raise HTTPException(status_code=400, detail="A gravação enviada está vazia.")
            if not _recording_signature_matches(content_type, bytes(prefix)):
                raise HTTPException(status_code=415, detail="O conteúdo enviado não corresponde ao tipo de áudio declarado.")
            temporary_path.replace(recording_path)
            record = database.create_video(
                video_id,
                channel_name=metadata.channel,
                topic=metadata.topic,
                aspect_ratio=metadata.aspect_ratio,
                voice_mode="gravado",
                recording_input_path=str(recording_path.resolve()),
                db_path=db_path,
            )
            created_record = True
            request.app.state.job_worker.enqueue("video", video_id)
            return _public_video_record(record)
        except HTTPException:
            temporary_path.unlink(missing_ok=True)
            recording_path.unlink(missing_ok=True)
            raise
        except Exception as exc:
            temporary_path.unlink(missing_ok=True)
            recording_path.unlink(missing_ok=True)
            if created_record:
                database.delete_video_record(video_id, db_path)
            LOGGER.exception("recorded_video_enqueue_failed video_id=%s", video_id)
            raise HTTPException(status_code=500, detail="Não foi possível armazenar ou enfileirar a gravação.") from exc

    @app.get("/api/videos", tags=["videos"])
    def get_videos(
        limit: int = Query(default=100, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> list[dict[str, Any]]:
        return [_public_video_record(record) for record in database.list_videos(limit, offset, db_path)]

    @app.get("/api/videos/{video_id}", tags=["videos"])
    def get_video(video_id: str) -> dict[str, Any]:
        record = database.get_video(video_id, db_path)
        if not record:
            raise HTTPException(status_code=404, detail="Vídeo não encontrado.")
        return _video_detail(record, db_path)

    @app.post("/api/videos/{video_id}/retry", status_code=202, tags=["videos"])
    def retry_video(video_id: str, request: Request) -> dict[str, Any]:
        try:
            record = database.retry_video(video_id, db_path)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if not record:
            raise HTTPException(status_code=404, detail="Vídeo não encontrado.")
        request.app.state.job_worker.enqueue("video", video_id)
        return _public_video_record(record)

    return app


app = create_app()
