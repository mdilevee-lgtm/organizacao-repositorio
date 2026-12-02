from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from . import database

LOGGER = logging.getLogger("motionstudio.backend.panel")
STATIC_PAGE = Path(__file__).resolve().parent / "static" / "index.html"
ARTIFACT_FIELDS = {
    "mp4": "mp4_path",
    "srt": "srt_path",
    "audio": "audio_path",
    "description": "description_path",
    "script": "script_path",
}
ARTIFACT_MIME = {
    "mp4": "video/mp4",
    "srt": "application/x-subrip; charset=utf-8",
    "audio": "audio/mpeg",
    "description": "text/plain; charset=utf-8",
    "script": "application/json; charset=utf-8",
}
_ASPECT_CACHE: dict[tuple[str, int], str] = {}


def _within_root(path_value: Any, root: Path) -> Path | None:
    if not isinstance(path_value, (str, Path)) or not str(path_value).strip():
        return None
    try:
        path = Path(path_value).resolve(strict=True)
        path.relative_to(root.resolve())
        return path if path.is_file() else None
    except (OSError, ValueError, RuntimeError):
        return None


def _safe_sources(sources: Any) -> list[dict[str, str]]:
    if not isinstance(sources, list):
        return []
    result: list[dict[str, str]] = []
    for source in sources:
        if not isinstance(source, dict):
            continue
        title = str(source.get("titulo", source.get("title", ""))).strip()[:300]
        url = str(source.get("url", "")).strip()[:2048]
        parsed = urlsplit(url)
        if title and parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username and not parsed.password:
            result.append({"titulo": title, "url": url})
    return result


def _safe_error(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)[:1000]
    text = re.sub(r"(?i)(?:OPENAI|OLLAMA|API)[_ -]?KEY\s*[:=]\s*\S+", "credencial=[redigida]", text)
    text = re.sub(r"(?i)\bBearer\s+\S+", "Bearer [redigido]", text)
    text = re.sub(r"\bsk-[A-Za-z0-9_-]{12,}\b", "[credencial redigida]", text)
    return text


def _aspect_from_media(path: Path, metadata: dict[str, Any] | None = None) -> str:
    meta = metadata or {}
    ratio = meta.get("aspect_ratio")
    if ratio in {"9:16", "16:9"}:
        return str(ratio)
    key = (str(path), path.stat().st_mtime_ns)
    if key in _ASPECT_CACHE:
        return _ASPECT_CACHE[key]
    aspect = "9:16"
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        links = Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Links" / "ffprobe.exe"
        if links.is_file():
            ffprobe = str(links)
    if ffprobe:
        try:
            completed = subprocess.run(
                [ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                 "stream=width,height", "-of", "csv=s=x:p=0", str(path)],
                capture_output=True, text=True, timeout=5, check=False,
            )
            width, separator, height = completed.stdout.strip().partition("x")
            if completed.returncode == 0 and separator and int(width) > 0 and int(height) > 0:
                aspect = "9:16" if int(height) >= int(width) else "16:9"
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    _ASPECT_CACHE[key] = aspect
    return aspect


def _legacy_catalog(root: Path) -> list[dict[str, Any]]:
    pilot_dir = root / "output" / "videos" / "pilotos"
    approved_dir = root / "output" / "roteiros_aprovados"
    audio_dir = root / "output" / "audio"
    if not pilot_dir.is_dir():
        return []

    metadata_by_video: dict[str, tuple[dict[str, Any], Path]] = {}
    if approved_dir.is_dir():
        for metadata_path in approved_dir.glob("*/media.json"):
            try:
                metadata = json.loads(metadata_path.read_text(encoding="utf-8-sig"))
                video_path = _within_root(metadata.get("video_path"), root)
                if video_path:
                    metadata_by_video[str(video_path).casefold()] = (metadata, metadata_path.parent)
            except (OSError, UnicodeError, json.JSONDecodeError):
                LOGGER.debug("legacy_media_metadata_unavailable path=%s", metadata_path.name)

    items: list[dict[str, Any]] = []
    try:
        video_paths = sorted(pilot_dir.glob("*.mp4"), key=lambda item: item.stat().st_mtime, reverse=True)
    except OSError:
        return []
    for video_path in video_paths:
        safe_video = _within_root(video_path, root)
        if not safe_video:
            continue
        stem = safe_video.stem
        metadata, run_dir = metadata_by_video.get(str(safe_video).casefold(), ({}, None))
        script_path: Path | None = _within_root(metadata.get("script_path"), root) if metadata else None
        description_path: Path | None = _within_root(metadata.get("description_path"), root) if metadata else None
        if run_dir:
            script_path = script_path or _within_root(run_dir / "approved_script.json", root)
        srt_path = _within_root(metadata.get("srt_path"), root) if metadata else None
        srt_path = srt_path or _within_root(safe_video.with_suffix(".srt"), root)
        audio_path = _within_root(metadata.get("audio_path"), root) if metadata else None
        audio_path = audio_path or _within_root(audio_dir / f"{stem}.mp3", root)
        description_path = description_path or _within_root(safe_video.with_name(f"{stem}_descricao.txt"), root)

        script: dict[str, Any] | None = None
        if script_path:
            try:
                loaded = json.loads(script_path.read_text(encoding="utf-8-sig"))
                script = loaded if isinstance(loaded, dict) else None
            except (OSError, UnicodeError, json.JSONDecodeError):
                script = None
        lower_stem = stem.casefold()
        channel = str((script or {}).get("channel") or "")
        if not channel:
            channel = "Finanças Explicadas" if any(token in lower_stem for token in ("finan", "juros", "crédito")) else (
                "Tech & Chips" if any(token in lower_stem for token in ("tech", "hbm", "chip")) else "Arquivo local"
            )
        title = str((script or {}).get("project_title") or stem.replace("_", " ").replace("-", " ")).strip()
        stat = safe_video.stat()
        item_id = "local-" + hashlib.sha256(str(safe_video).casefold().encode("utf-8")).hexdigest()[:20]
        files = {
            "mp4": True,
            "srt": bool(srt_path),
            "audio": bool(audio_path),
            "description": bool(description_path),
            "script": bool(script_path),
        }
        items.append({
            "id": item_id,
            "is_legacy": True,
            "channel_name": channel,
            "topic": title,
            "title": title,
            "aspect_ratio": _aspect_from_media(safe_video, metadata),
            "voice_mode": "edge",
            "status": "completed",
            "progress_percent": 100,
            "current_stage": "completed",
            "stage_message": "Arquivo local encontrado em output/videos/pilotos.",
            "error": None,
            "duration_sec": metadata.get("duration_sec") if metadata else None,
            "created_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(timespec="seconds"),
            "files": files,
            "sources": _safe_sources((script or {}).get("fontes", [])),
        })
    return items


def _record_item(record: dict[str, Any], root: Path) -> dict[str, Any]:
    paths = {name: _within_root(record.get(field), root) for name, field in ARTIFACT_FIELDS.items()}
    title = record.get("project_title") or record.get("topic") or record.get("channel_name") or "Vídeo"
    return {
        "id": str(record["id"]),
        "is_legacy": False,
        "channel_name": str(record.get("channel_name", "")),
        "topic": str(record.get("topic", "")),
        "title": str(title),
        "aspect_ratio": record.get("aspect_ratio", "9:16"),
        "voice_mode": record.get("voice_mode", "edge"),
        "status": record.get("status", "queued"),
        "progress_percent": int(record.get("progress_percent", 0)),
        "current_stage": str(record.get("current_stage", "queued")),
        "stage_message": str(record.get("stage_message", ""))[:500],
        "error": _safe_error(record.get("error")),
        "duration_sec": record.get("duration_sec"),
        "created_at": record.get("created_at"),
        "files": {name: bool(path) for name, path in paths.items()},
        "sources": _safe_sources(record.get("sources", [])),
    }


def create_panel_router(db_path: Path, root: Path) -> APIRouter:
    database_path = Path(db_path)
    project_root = Path(root).resolve()
    router = APIRouter()

    @router.get("/", include_in_schema=False)
    def panel_home() -> FileResponse:
        return FileResponse(STATIC_PAGE, media_type="text/html; charset=utf-8")

    @router.get("/api/library", tags=["panel"])
    def get_library(
        limit: int = Query(default=100, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> list[dict[str, Any]]:
        records = database.list_videos(limit=200, offset=0, db_path=database_path)
        items = [_record_item(record, project_root) for record in records]
        registered_paths = {
            str(path.resolve()).casefold()
            for record in records
            for path in [_within_root(record.get("mp4_path"), project_root)]
            if path
        }
        items.extend(
            item for item in _legacy_catalog(project_root)
            if str(_legacy_path_for_id(item["id"], project_root) or "").casefold() not in registered_paths
        )
        items.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
        return items[offset:offset + limit]

    def _legacy_lookup(item_id: str) -> tuple[dict[str, Any], dict[str, Path | None]] | None:
        if not item_id.startswith("local-"):
            return None
        for item in _legacy_catalog(project_root):
            if item["id"] == item_id:
                video_path = _legacy_path_for_id(item_id, project_root)
                if not video_path:
                    return None
                artifacts = _legacy_artifacts(video_path, project_root)
                return item, artifacts
        return None

    @router.get("/api/library/{item_id}", tags=["panel"])
    def get_library_item(item_id: str) -> dict[str, Any]:
        if item_id.startswith("local-"):
            found = _legacy_lookup(item_id)
            if not found:
                raise HTTPException(status_code=404, detail="Arquivo local não encontrado.")
            item, artifacts = found
            script = _read_json(artifacts.get("script"))
            description = _read_text(artifacts.get("description"))
            return {
                **item,
                "script": script,
                "description": description,
                "sources": _safe_sources((script or {}).get("fontes", item.get("sources", []))),
                "files": {name: f"/media/{quote(item_id, safe='')}/{name}" if artifacts.get(name) else None
                          for name in ARTIFACT_FIELDS},
            }
        record = database.get_video(item_id, database_path)
        if not record:
            raise HTTPException(status_code=404, detail="Vídeo não encontrado.")
        result = _record_item(record, project_root)
        script_path = _within_root(record.get("script_path"), project_root)
        description_path = _within_root(record.get("description_path"), project_root)
        result["script"] = _read_json(script_path)
        result["description"] = _read_text(description_path)
        result["progress_events"] = database.list_job_events("video", item_id, database_path)
        result["files"] = {
            name: f"/media/{quote(item_id, safe='')}/{name}" if _within_root(record.get(field), project_root) else None
            for name, field in ARTIFACT_FIELDS.items()
        }
        return result

    @router.get("/media/{item_id}/{artifact}", tags=["panel"])
    def media_file(item_id: str, artifact: str, download: bool = False) -> FileResponse:
        if artifact not in ARTIFACT_FIELDS:
            raise HTTPException(status_code=404, detail="Tipo de arquivo desconhecido.")
        path: Path | None = None
        if item_id.startswith("local-"):
            found = _legacy_lookup(item_id)
            if found:
                path = found[1].get(artifact)
        else:
            record = database.get_video(item_id, database_path)
            if record:
                path = _within_root(record.get(ARTIFACT_FIELDS[artifact]), project_root)
        if not path:
            raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
        response = FileResponse(path, media_type=ARTIFACT_MIME[artifact], filename=path.name)
        disposition = "attachment" if download or artifact != "mp4" else "inline"
        response.headers["content-disposition"] = f"{disposition}; filename*=UTF-8''{quote(path.name)}"
        response.headers["x-content-type-options"] = "nosniff"
        return response

    @router.delete("/api/videos/{video_id}", tags=["videos"])
    def delete_video_record(video_id: str) -> dict[str, Any]:
        record = database.get_video(video_id, database_path)
        if not record:
            raise HTTPException(status_code=404, detail="Vídeo não encontrado.")
        if record["status"] not in {"completed", "failed"}:
            raise HTTPException(status_code=409, detail="Só registros concluídos ou com falha podem ser removidos.")
        if not database.delete_video_record(video_id, database_path):
            raise HTTPException(status_code=404, detail="Vídeo não encontrado.")
        return {"id": video_id, "deleted": True, "files_deleted": False}

    return router


def _legacy_path_for_id(item_id: str, root: Path) -> Path | None:
    pilot_dir = root / "output" / "videos" / "pilotos"
    if not pilot_dir.is_dir():
        return None
    for candidate in pilot_dir.glob("*.mp4"):
        safe = _within_root(candidate, root)
        if safe and "local-" + hashlib.sha256(str(safe).casefold().encode("utf-8")).hexdigest()[:20] == item_id:
            return safe
    return None


def _legacy_artifacts(video_path: Path, root: Path) -> dict[str, Path | None]:
    result: dict[str, Path | None] = {
        "mp4": _within_root(video_path, root),
        "srt": _within_root(video_path.with_suffix(".srt"), root),
        "audio": _within_root(root / "output" / "audio" / f"{video_path.stem}.mp3", root),
        "description": _within_root(video_path.with_name(f"{video_path.stem}_descricao.txt"), root),
        "script": None,
    }
    approved_dir = root / "output" / "roteiros_aprovados"
    if approved_dir.is_dir():
        for metadata_path in approved_dir.glob("*/media.json"):
            try:
                metadata = json.loads(metadata_path.read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeError, json.JSONDecodeError):
                continue
            matched_video = _within_root(metadata.get("video_path"), root)
            if matched_video and matched_video == video_path:
                for key in ("srt", "audio", "description", "script"):
                    field = {"srt": "srt_path", "audio": "audio_path", "description": "description_path",
                             "script": "script_path"}[key]
                    candidate = _within_root(metadata.get(field), root)
                    if candidate:
                        result[key] = candidate
                if not result["script"]:
                    result["script"] = _within_root(metadata_path.parent / "approved_script.json", root)
                break
    return result


def _read_json(path: Path | None) -> dict[str, Any] | None:
    if not path:
        return None
    try:
        if path.stat().st_size > 2_000_000:
            return None
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        return value if isinstance(value, dict) else None
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None


def _read_text(path: Path | None, max_bytes: int = 250_000) -> str | None:
    if not path:
        return None
    try:
        if path.stat().st_size > max_bytes:
            return None
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        return None
