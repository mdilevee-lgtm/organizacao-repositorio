from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.environ.get("MOTIONSTUDIO_DB_PATH", str(ROOT / "data" / "motionstudio.sqlite3")))
if not DB_PATH.is_absolute():
    DB_PATH = (ROOT / DB_PATH).resolve()
SCHEMA_VERSION = 3
VIDEO_STATUSES = {
    "queued", "researching", "writing_script", "auditing", "waiting_recording",
    "generating_audio", "rendering", "completed", "failed",
}
RUN_STATUSES = {"queued", "running", "completed", "failed"}

CHANNEL_SEEDS = (
    ("tech-chips", "Tech & Chips", "9:16"),
    ("financas-explicadas", "Finanças Explicadas", "9:16"),
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = Path(db_path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


@contextmanager
def connection(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = connect(db_path)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {str(row["name"]) for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def init_db(db_path: Path | None = None) -> None:
    path = Path(db_path or DB_PATH)
    with connection(path) as conn:
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        if version > SCHEMA_VERSION:
            raise RuntimeError(f"Banco SQLite versão {version} é mais novo que esta aplicação.")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS channels (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                default_aspect_ratio TEXT NOT NULL CHECK (default_aspect_ratio IN ('9:16', '16:9')),
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS scripts (
                id TEXT PRIMARY KEY,
                channel_id TEXT NOT NULL REFERENCES channels(id),
                channel_name TEXT NOT NULL,
                aspect_ratio TEXT NOT NULL CHECK (aspect_ratio IN ('9:16', '16:9')),
                project_title TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('draft', 'approved')),
                approval_method TEXT,
                script_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                approved_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_scripts_channel_created
                ON scripts(channel_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_scripts_status_created
                ON scripts(status, created_at DESC);

            CREATE TABLE IF NOT EXISTS runs (
                id TEXT PRIMARY KEY,
                script_id TEXT NOT NULL REFERENCES scripts(id),
                mode TEXT NOT NULL CHECK (mode = 'media_dry_run'),
                status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'completed', 'failed')),
                created_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT,
                exit_code INTEGER,
                error TEXT,
                artifacts_json TEXT NOT NULL DEFAULT '{}'
            );
            CREATE INDEX IF NOT EXISTS idx_runs_script_created
                ON runs(script_id, created_at DESC);

            CREATE TABLE IF NOT EXISTS videos (
                id TEXT PRIMARY KEY,
                channel_name TEXT NOT NULL,
                topic TEXT NOT NULL,
                aspect_ratio TEXT NOT NULL CHECK (aspect_ratio IN ('9:16', '16:9')),
                voice_mode TEXT NOT NULL CHECK (voice_mode IN ('edge', 'gravado', 'clonado')),
                recording_input_path TEXT,
                status TEXT NOT NULL CHECK (status IN (
                    'queued', 'researching', 'writing_script', 'auditing', 'waiting_recording',
                    'generating_audio', 'rendering', 'completed', 'failed'
                )),
                progress_percent INTEGER NOT NULL DEFAULT 0 CHECK (progress_percent BETWEEN 0 AND 100),
                current_stage TEXT NOT NULL DEFAULT 'queued',
                stage_message TEXT NOT NULL DEFAULT '',
                error TEXT,
                mp4_path TEXT,
                srt_path TEXT,
                audio_path TEXT,
                description_path TEXT,
                script_path TEXT,
                sources_json TEXT NOT NULL DEFAULT '[]',
                duration_sec REAL,
                created_at TEXT NOT NULL,
                started_at TEXT,
                updated_at TEXT NOT NULL,
                completed_at TEXT,
                attempt INTEGER NOT NULL DEFAULT 1
            );
            CREATE INDEX IF NOT EXISTS idx_videos_status_created ON videos(status, created_at);

            CREATE TABLE IF NOT EXISTS job_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entity_type TEXT NOT NULL CHECK (entity_type IN ('video', 'run')),
                entity_id TEXT NOT NULL,
                status TEXT NOT NULL,
                progress_percent INTEGER NOT NULL CHECK (progress_percent BETWEEN 0 AND 100),
                current_stage TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_job_events_entity
                ON job_events(entity_type, entity_id, id);
            """
        )

        # In-place migration for v1 installations; existing run rows are retained.
        run_columns = _columns(conn, "runs")
        if "progress_percent" not in run_columns:
            conn.execute("ALTER TABLE runs ADD COLUMN progress_percent INTEGER NOT NULL DEFAULT 0")
        if "current_stage" not in run_columns:
            conn.execute("ALTER TABLE runs ADD COLUMN current_stage TEXT NOT NULL DEFAULT 'queued'")
        if "stage_message" not in run_columns:
            conn.execute("ALTER TABLE runs ADD COLUMN stage_message TEXT NOT NULL DEFAULT ''")

        video_columns = _columns(conn, "videos")
        if "recording_input_path" not in video_columns:
            conn.execute("ALTER TABLE videos ADD COLUMN recording_input_path TEXT")

        if version < 2:
            # Backfill only during v1→v2; v2→v3 must preserve current run progress.
            conn.execute("""
                UPDATE runs SET
                    progress_percent=CASE WHEN status='completed' THEN 100 ELSE progress_percent END,
                    current_stage=CASE
                        WHEN status IN ('completed', 'failed', 'running') THEN status
                        ELSE 'queued'
                    END,
                    stage_message=CASE
                        WHEN status='completed' THEN 'Execução concluída antes da migração de progresso.'
                        WHEN status='failed' THEN COALESCE(NULLIF(error, ''), 'Execução falhou antes da migração de progresso.')
                        WHEN status='running' THEN 'Execução estava em andamento durante a migração de progresso.'
                        ELSE COALESCE(NULLIF(stage_message, ''), 'Aguardando worker.')
                    END
            """)
            conn.execute("""
                INSERT INTO job_events(entity_type, entity_id, status, progress_percent, current_stage, message, created_at)
                SELECT 'run', r.id, r.status, r.progress_percent, r.current_stage, r.stage_message,
                       COALESCE(r.finished_at, r.started_at, r.created_at)
                FROM runs AS r
                WHERE NOT EXISTS (
                    SELECT 1 FROM job_events AS e
                    WHERE e.entity_type='run' AND e.entity_id=r.id
                )
            """)

        now = utc_now()
        conn.executemany(
            "INSERT OR IGNORE INTO channels(id, name, default_aspect_ratio, created_at) VALUES (?, ?, ?, ?)",
            [(channel_id, name, aspect, now) for channel_id, name, aspect in CHANNEL_SEEDS],
        )
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def _event(conn: sqlite3.Connection, entity_type: str, entity_id: str, status: str,
           progress_percent: int, current_stage: str, message: str) -> None:
    conn.execute(
        "INSERT INTO job_events(entity_type, entity_id, status, progress_percent, current_stage, message, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (entity_type, entity_id, status, progress_percent, current_stage, message[:500], utc_now()),
    )


def list_job_events(entity_type: str, entity_id: str, db_path: Path | None = None) -> list[dict[str, Any]]:
    if entity_type not in {"video", "run"}:
        raise ValueError("Tipo de entidade inválido.")
    with connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, status, progress_percent, current_stage, message, created_at "
            "FROM job_events WHERE entity_type=? AND entity_id=? ORDER BY id",
            (entity_type, entity_id),
        ).fetchall()
    return [dict(row) for row in rows]


def mark_interrupted_jobs(db_path: Path | None = None) -> tuple[int, int]:
    now = utc_now()
    run_count = video_count = 0
    with connection(db_path) as conn:
        rows = conn.execute("SELECT id, progress_percent, current_stage FROM runs WHERE status='running'").fetchall()
        for row in rows:
            conn.execute(
                "UPDATE runs SET status='failed', finished_at=?, error=?, stage_message=? WHERE id=?",
                (now, "API reiniciada antes da conclusão da tarefa.", "Execução interrompida durante reinicialização.", row["id"]),
            )
            _event(conn, "run", row["id"], "failed", int(row["progress_percent"]),
                   str(row["current_stage"]), "Execução interrompida durante reinicialização.")
        run_count = len(rows)

        rows = conn.execute(
            "SELECT id, status, progress_percent, current_stage FROM videos "
            "WHERE status NOT IN ('queued', 'completed', 'failed')"
        ).fetchall()
        for row in rows:
            message = "Execução interrompida durante reinicialização; use retry para retomá-la."
            conn.execute(
                "UPDATE videos SET status='failed', error=?, stage_message=?, updated_at=?, completed_at=? WHERE id=?",
                (message, message, now, now, row["id"]),
            )
            _event(conn, "video", row["id"], "failed", int(row["progress_percent"]),
                   str(row["current_stage"]), message)
        video_count = len(rows)
    return run_count, video_count


def list_queued_jobs(db_path: Path | None = None) -> list[dict[str, str]]:
    with connection(db_path) as conn:
        videos = conn.execute("SELECT id, created_at FROM videos WHERE status='queued'").fetchall()
        runs = conn.execute("SELECT id, created_at FROM runs WHERE status='queued'").fetchall()
    items = ([{"kind": "video", "id": str(row["id"]), "created_at": str(row["created_at"])} for row in videos]
             + [{"kind": "run", "id": str(row["id"]), "created_at": str(row["created_at"])} for row in runs])
    return sorted(items, key=lambda item: (item["created_at"], item["kind"], item["id"]))


def list_channels(db_path: Path | None = None) -> list[dict[str, Any]]:
    with connection(db_path) as conn:
        rows = conn.execute("SELECT id, name, default_aspect_ratio, created_at FROM channels ORDER BY name").fetchall()
        return [dict(row) for row in rows]


def get_channel_by_name(name: str, db_path: Path | None = None) -> dict[str, Any] | None:
    with connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, name, default_aspect_ratio, created_at FROM channels WHERE name = ?", (name,)
        ).fetchone()
        return dict(row) if row else None


def create_script(
    script_id: str, channel_id: str, channel_name: str, aspect_ratio: str,
    project_title: str, script_json: dict[str, Any], db_path: Path | None = None,
) -> dict[str, Any]:
    now = utc_now()
    with connection(db_path) as conn:
        conn.execute(
            """INSERT INTO scripts
               (id, channel_id, channel_name, aspect_ratio, project_title, status,
                approval_method, script_json, created_at, updated_at, approved_at)
               VALUES (?, ?, ?, ?, ?, 'draft', NULL, ?, ?, ?, NULL)""",
            (script_id, channel_id, channel_name, aspect_ratio, project_title,
             json.dumps(script_json, ensure_ascii=False, separators=(",", ":")), now, now),
        )
    result = get_script(script_id, db_path)
    assert result is not None
    return result


def get_script(script_id: str, db_path: Path | None = None) -> dict[str, Any] | None:
    with connection(db_path) as conn:
        row = conn.execute("SELECT * FROM scripts WHERE id = ?", (script_id,)).fetchone()
    if not row:
        return None
    result = dict(row)
    result["script"] = json.loads(result.pop("script_json"))
    return result


def list_scripts(
    channel_name: str | None = None, status: str | None = None,
    limit: int = 100, offset: int = 0, db_path: Path | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    values: list[Any] = []
    if channel_name is not None:
        clauses.append("channel_name = ?")
        values.append(channel_name)
    if status is not None:
        clauses.append("status = ?")
        values.append(status)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    values.extend((limit, offset))
    with connection(db_path) as conn:
        rows = conn.execute(
            f"SELECT * FROM scripts {where} ORDER BY created_at DESC LIMIT ? OFFSET ?", values
        ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["script"] = json.loads(item.pop("script_json"))
        result.append(item)
    return result


def approve_script(script_id: str, db_path: Path | None = None) -> dict[str, Any] | None:
    now = utc_now()
    with connection(db_path) as conn:
        conn.execute(
            "UPDATE scripts SET status='approved', approval_method='manual_api', approved_at=?, updated_at=? "
            "WHERE id=? AND status='draft'",
            (now, now, script_id),
        )
    return get_script(script_id, db_path)


def create_run(run_id: str, script_id: str, db_path: Path | None = None) -> dict[str, Any]:
    now = utc_now()
    with connection(db_path) as conn:
        conn.execute(
            "INSERT INTO runs(id, script_id, mode, status, created_at, artifacts_json, progress_percent, current_stage, stage_message) "
            "VALUES (?, ?, 'media_dry_run', 'queued', ?, '{}', 0, 'queued', 'Aguardando worker.')",
            (run_id, script_id, now),
        )
        _event(conn, "run", run_id, "queued", 0, "queued", "Aguardando worker.")
    result = get_run(run_id, db_path)
    assert result is not None
    return result


def get_run(run_id: str, db_path: Path | None = None) -> dict[str, Any] | None:
    with connection(db_path) as conn:
        row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if not row:
        return None
    result = dict(row)
    result["artifacts"] = json.loads(result.pop("artifacts_json"))
    return result


def list_runs(
    script_id: str | None = None, limit: int = 100, offset: int = 0,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    clause = "WHERE script_id = ?" if script_id else ""
    values: list[Any] = [script_id] if script_id else []
    values.extend((limit, offset))
    with connection(db_path) as conn:
        rows = conn.execute(
            f"SELECT * FROM runs {clause} ORDER BY created_at DESC LIMIT ? OFFSET ?", values
        ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["artifacts"] = json.loads(item.pop("artifacts_json"))
        result.append(item)
    return result


def set_run_state(
    run_id: str, status: str, db_path: Path | None = None, *,
    exit_code: int | None = None, error: str | None = None,
    artifacts: dict[str, str] | None = None, progress_percent: int | None = None,
    current_stage: str | None = None, message: str | None = None,
) -> dict[str, Any] | None:
    if status not in RUN_STATUSES:
        raise ValueError("Estado de execução inválido.")
    now = utc_now()
    with connection(db_path) as conn:
        row = conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if not row:
            return None
        progress = int(row["progress_percent"] if progress_percent is None else progress_percent)
        if status == "completed":
            progress = 100
        progress = max(0, min(100, progress))
        stage = current_stage or ("completed" if status == "completed" else "failed" if status == "failed" else str(row["current_stage"]))
        text = (message if message is not None else error if error is not None else str(row["stage_message"]))[:500]
        started = now if status == "running" else row["started_at"]
        finished = now if status in {"completed", "failed"} else row["finished_at"]
        serialized_artifacts = (json.dumps(artifacts, ensure_ascii=False, separators=(",", ":"))
                                if artifacts is not None else str(row["artifacts_json"]))
        conn.execute(
            "UPDATE runs SET status=?, started_at=?, finished_at=?, exit_code=?, error=?, artifacts_json=?, "
            "progress_percent=?, current_stage=?, stage_message=? WHERE id=?",
            (status, started, finished, exit_code if exit_code is not None else row["exit_code"],
             error, serialized_artifacts, progress, stage, text, run_id),
        )
        _event(conn, "run", run_id, status, progress, stage, text)
    return get_run(run_id, db_path)


def update_run_progress(run_id: str, stage: str, progress_percent: int, message: str,
                         db_path: Path | None = None) -> dict[str, Any] | None:
    with connection(db_path) as conn:
        row = conn.execute("SELECT status, progress_percent FROM runs WHERE id=?", (run_id,)).fetchone()
        if not row:
            return None
        percent = max(int(row["progress_percent"]), max(0, min(99, int(progress_percent))))
        conn.execute(
            "UPDATE runs SET status='running', started_at=COALESCE(started_at, ?), progress_percent=?, current_stage=?, stage_message=? WHERE id=?",
            (utc_now(), percent, stage, message[:500], run_id),
        )
        _event(conn, "run", run_id, "running", percent, stage, message)
    return get_run(run_id, db_path)


def create_video(video_id: str, *, channel_name: str, topic: str, aspect_ratio: str,
                 voice_mode: str, recording_input_path: str | None = None,
                 db_path: Path | None = None) -> dict[str, Any]:
    now = utc_now()
    with connection(db_path) as conn:
        conn.execute(
            "INSERT INTO videos(id, channel_name, topic, aspect_ratio, voice_mode, recording_input_path, status, progress_percent, "
            "current_stage, stage_message, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'queued', 0, 'queued', ?, ?, ?)",
            (video_id, channel_name, topic, aspect_ratio, voice_mode, recording_input_path,
             "Aguardando worker sequencial.", now, now),
        )
        _event(conn, "video", video_id, "queued", 0, "queued", "Aguardando worker sequencial.")
    result = get_video(video_id, db_path)
    assert result is not None
    return result


def get_video(video_id: str, db_path: Path | None = None) -> dict[str, Any] | None:
    with connection(db_path) as conn:
        row = conn.execute("SELECT * FROM videos WHERE id=?", (video_id,)).fetchone()
    if not row:
        return None
    result = dict(row)
    result["sources"] = json.loads(result.pop("sources_json"))
    return result


def list_videos(limit: int = 100, offset: int = 0, db_path: Path | None = None) -> list[dict[str, Any]]:
    with connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM videos ORDER BY created_at DESC LIMIT ? OFFSET ?", (limit, offset)
        ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["sources"] = json.loads(item.pop("sources_json"))
        result.append(item)
    return result


def update_video_progress(video_id: str, stage: str, progress_percent: int, message: str,
                          db_path: Path | None = None) -> dict[str, Any] | None:
    if stage not in VIDEO_STATUSES:
        raise ValueError("Etapa de vídeo inválida.")
    now = utc_now()
    with connection(db_path) as conn:
        row = conn.execute("SELECT * FROM videos WHERE id=?", (video_id,)).fetchone()
        if not row:
            return None
        percent = max(int(row["progress_percent"]), max(0, min(99, int(progress_percent))))
        status = stage
        started = row["started_at"] or now
        conn.execute(
            "UPDATE videos SET status=?, progress_percent=?, current_stage=?, stage_message=?, error=NULL, "
            "started_at=?, updated_at=? WHERE id=?",
            (status, percent, stage, message[:500], started, now, video_id),
        )
        _event(conn, "video", video_id, status, percent, stage, message)
    return get_video(video_id, db_path)


def complete_video(video_id: str, *, mp4_path: str, srt_path: str, audio_path: str,
                   description_path: str, script_path: str, sources: list[dict[str, str]],
                   duration_sec: float, db_path: Path | None = None) -> dict[str, Any] | None:
    now = utc_now()
    message = "Pipeline completo; vídeo, áudio, legenda e descrição foram gerados."
    with connection(db_path) as conn:
        row = conn.execute("SELECT progress_percent FROM videos WHERE id=?", (video_id,)).fetchone()
        if not row:
            return None
        conn.execute(
            "UPDATE videos SET status='completed', progress_percent=100, current_stage='completed', stage_message=?, "
            "error=NULL, mp4_path=?, srt_path=?, audio_path=?, description_path=?, script_path=?, sources_json=?, "
            "duration_sec=?, updated_at=?, completed_at=? WHERE id=?",
            (message, mp4_path, srt_path, audio_path, description_path, script_path,
             json.dumps(sources, ensure_ascii=False, separators=(",", ":")), float(duration_sec), now, now, video_id),
        )
        _event(conn, "video", video_id, "completed", 100, "completed", message)
    return get_video(video_id, db_path)


def fail_video(video_id: str, *, error: str, db_path: Path | None = None) -> dict[str, Any] | None:
    now = utc_now()
    with connection(db_path) as conn:
        row = conn.execute("SELECT progress_percent, current_stage FROM videos WHERE id=?", (video_id,)).fetchone()
        if not row:
            return None
        message = error[:500]
        conn.execute(
            "UPDATE videos SET status='failed', error=?, stage_message=?, updated_at=?, completed_at=? WHERE id=?",
            (message, message, now, now, video_id),
        )
        _event(conn, "video", video_id, "failed", int(row["progress_percent"]),
               str(row["current_stage"]), message)
    return get_video(video_id, db_path)


def delete_video_record(video_id: str, db_path: Path | None = None) -> bool:
    """Delete only a video's SQLite record and event history; never touch media files."""
    with connection(db_path) as conn:
        conn.execute("DELETE FROM job_events WHERE entity_type='video' AND entity_id=?", (video_id,))
        cursor = conn.execute("DELETE FROM videos WHERE id=?", (video_id,))
        return cursor.rowcount > 0


def retry_video(video_id: str, db_path: Path | None = None) -> dict[str, Any] | None:
    now = utc_now()
    with connection(db_path) as conn:
        row = conn.execute("SELECT status, attempt FROM videos WHERE id=?", (video_id,)).fetchone()
        if not row:
            return None
        if row["status"] != "failed":
            raise ValueError("Somente vídeos com falha podem ser reenfileirados.")
        message = "Reenfileirado pelo usuário; aguardando worker sequencial."
        conn.execute(
            "UPDATE videos SET status='queued', progress_percent=0, current_stage='queued', stage_message=?, "
            "error=NULL, started_at=NULL, completed_at=NULL, updated_at=?, attempt=? WHERE id=?",
            (message, now, int(row["attempt"]) + 1, video_id),
        )
        _event(conn, "video", video_id, "queued", 0, "queued", message)
    return get_video(video_id, db_path)
