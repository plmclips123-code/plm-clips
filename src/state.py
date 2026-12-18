import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

import base64
import logging
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Dict, List, Optional

import requests

from config import config

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_local_db_path = config.STATE_DB

MAX_CLIP_ATTEMPTS = 3


# ============================================================
# TURSO (API HTTP oficial /v2/pipeline)
# ============================================================

def _turso_pipeline_url() -> str:
    """Convierte la URL de Turso (libsql://, wss://, https://) al endpoint HTTP /v2/pipeline"""
    url = (config.TURSO_DATABASE_URL or "").strip().rstrip("/")
    for prefix in ("libsql://", "https://", "http://", "wss://", "ws://"):
        if url.startswith(prefix):
            url = url[len(prefix):]
            break
    if url.endswith("/v2/pipeline"):
        return "https://" + url
    return "https://" + url + "/v2/pipeline"


def _to_arg(value: Any) -> Dict:
    """Convierte un valor Python al formato de argumento de Turso"""
    if value is None:
        return {"type": "null"}
    if isinstance(value, bool):
        return {"type": "integer", "value": "1" if value else "0"}
    if isinstance(value, int):
        return {"type": "integer", "value": str(value)}
    if isinstance(value, float):
        return {"type": "float", "value": value}
    if isinstance(value, (bytes, bytearray)):
        return {"type": "blob", "base64": base64.b64encode(bytes(value)).decode("ascii")}
    return {"type": "text", "value": str(value)}


def _from_value(cell: Dict) -> Any:
    """Convierte un valor de respuesta de Turso a un valor Python"""
    cell_type = cell.get("type")
    if cell_type == "null":
        return None
    if cell_type == "integer":
        return int(cell.get("value"))
    if cell_type == "float":
        return float(cell.get("value"))
    if cell_type == "blob":
        return base64.b64decode(cell.get("base64", ""))
    return cell.get("value")


def _turso_request(requests_payload: List[Dict], max_retries: int = 3,
                   base_delay: float = 1.0, retry: bool = True) -> List[Dict]:
    """Envia un pipeline de requests a Turso y devuelve las respuestas 'ok'"""
    if not config.TURSO_ENABLED:
        raise RuntimeError("Turso no configurado: faltan TURSO_DATABASE_URL y TURSO_AUTH_TOKEN")

    url = _turso_pipeline_url()
    headers = {
        "Authorization": "Bearer " + config.TURSO_AUTH_TOKEN,
        "Content-Type": "application/json",
    }
    attempts = max_retries if retry else 1
    last_error = None
    for attempt in range(attempts):
        try:
            resp = requests.post(url, headers=headers, json={"requests": requests_payload}, timeout=30)
            if resp.status_code >= 400:
                raise RuntimeError("Turso HTTP {}: {}".format(resp.status_code, resp.text[:300]))
            data = resp.json()
            results = []
            for item in data.get("results", []):
                if item.get("type") != "ok":
                    err = item.get("error", {})
                    raise RuntimeError("Turso error: {}".format(err.get("message", item)))
                results.append(item.get("response", {}))
            return results
        except Exception as e:
            last_error = e
            if attempt < attempts - 1:
                delay = base_delay * (2 ** attempt)
                logger.warning("Turso fallo (intento %d/%d): %s. Reintentando en %ss...",
                               attempt + 1, attempts, e, delay)
                time.sleep(delay)
    raise RuntimeError("Turso no disponible tras {} intentos: {}".format(attempts, last_error))


def execute_sql(sql: str, params=()) -> List[Dict]:
    """Ejecuta SQL en Turso y retorna lista de dicts"""
    stmt: Dict = {"sql": sql}
    if params:
        stmt["args"] = [_to_arg(p) for p in params]
    results = _turso_request([
        {"type": "execute", "stmt": stmt},
        {"type": "close"},
    ])
    result = results[0].get("result", {}) if results else {}
    columns = [c.get("name") for c in result.get("cols", [])]
    rows = []
    for row in result.get("rows", []):
        values = [_from_value(cell) for cell in row]
        if columns:
            rows.append(dict(zip(columns, values)))
        else:
            rows.append(values)
    return rows


def execute_sql_single(sql: str, params=()) -> Optional[Dict]:
    """Ejecuta SQL en Turso y retorna un solo dict o None"""
    rows = execute_sql(sql, params)
    return rows[0] if rows else None


def execute_sql_write(sql: str, params=(), retry: bool = True) -> Optional[int]:
    """Ejecuta INSERT/UPDATE/DELETE en Turso y retorna last_insert_rowid (o None)"""
    stmt: Dict = {"sql": sql}
    if params:
        stmt["args"] = [_to_arg(p) for p in params]
    results = _turso_request([
        {"type": "execute", "stmt": stmt},
        {"type": "close"},
    ], retry=retry)
    result = results[0].get("result", {}) if results else {}
    last_id = result.get("last_insert_rowid")
    try:
        return int(last_id) if last_id is not None else None
    except (TypeError, ValueError):
        return None


# ============================================================
# SQLITE LOCAL (fallback para desarrollo local)
# ============================================================

@contextmanager
def get_local_db():
    _local_db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(_local_db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


# ============================================================
# FUNCIONES DE ALTO NIVEL - COMPATIBLES CON TURSO Y SQLITE
# ============================================================

def _init_turso():
    """Inicializa tablas en Turso"""
    statements = [
        """CREATE TABLE IF NOT EXISTS videos (
            video_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            duration_sec INTEGER NOT NULL,
            full_video_path TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )""",
        """CREATE TABLE IF NOT EXISTS clips (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            video_id TEXT NOT NULL,
            clip_number INTEGER NOT NULL,
            clip_name TEXT NOT NULL,
            start_sec REAL NOT NULL,
            end_sec REAL NOT NULL,
            file_path TEXT NOT NULL,
            file_size_mb REAL,
            r2_url TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            attempt_count INTEGER NOT NULL DEFAULT 0,
            instagram_media_id TEXT,
            instagram_permalink TEXT,
            error_message TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            posted_at TEXT,
            FOREIGN KEY (video_id) REFERENCES videos(video_id)
        )""",
        """CREATE INDEX IF NOT EXISTS idx_clips_video_status ON clips(video_id, status)""",
        """CREATE TABLE IF NOT EXISTS runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_type TEXT NOT NULL,
            video_id TEXT,
            clips_attempted INTEGER NOT NULL DEFAULT 0,
            clips_posted INTEGER NOT NULL DEFAULT 0,
            clips_failed INTEGER NOT NULL DEFAULT 0,
            error_message TEXT,
            started_at TEXT NOT NULL DEFAULT (datetime('now')),
            finished_at TEXT
        )""",
    ]
    for stmt in statements:
        execute_sql_write(stmt)
    # Migracion para bases ya creadas sin la columna r2_url
    try:
        execute_sql_write("ALTER TABLE clips ADD COLUMN r2_url TEXT", retry=False)
    except Exception:
        pass


def _init_sqlite(conn):
    """Inicializa tablas en SQLite local"""
    cursor = conn.cursor()
    cursor.executescript("""
        CREATE TABLE IF NOT EXISTS videos (
            video_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            duration_sec INTEGER NOT NULL,
            full_video_path TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS clips (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            video_id TEXT NOT NULL,
            clip_number INTEGER NOT NULL,
            clip_name TEXT NOT NULL,
            start_sec REAL NOT NULL,
            end_sec REAL NOT NULL,
            file_path TEXT NOT NULL,
            file_size_mb REAL,
            r2_url TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            attempt_count INTEGER NOT NULL DEFAULT 0,
            instagram_media_id TEXT,
            instagram_permalink TEXT,
            error_message TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            posted_at TEXT,
            FOREIGN KEY (video_id) REFERENCES videos(video_id)
        );
        CREATE INDEX IF NOT EXISTS idx_clips_video_status ON clips(video_id, status);
        CREATE TABLE IF NOT EXISTS runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_type TEXT NOT NULL,
            video_id TEXT,
            clips_attempted INTEGER NOT NULL DEFAULT 0,
            clips_posted INTEGER NOT NULL DEFAULT 0,
            clips_failed INTEGER NOT NULL DEFAULT 0,
            error_message TEXT,
            started_at TEXT NOT NULL DEFAULT (datetime('now')),
            finished_at TEXT
        );
    """)
    # Migracion para bases ya creadas sin la columna r2_url
    columns = [r[1] for r in cursor.execute("PRAGMA table_info(clips)").fetchall()]
    if "r2_url" not in columns:
        cursor.execute("ALTER TABLE clips ADD COLUMN r2_url TEXT")


def init_db():
    """Inicializa la base de datos (Turso o SQLite)"""
    if config.TURSO_ENABLED:
        try:
            _init_turso()
            logger.info('Base de datos inicializada en Turso')
        except Exception as e:
            if config.GITHUB_ACTIONS:
                # En GitHub Actions no se puede usar SQLite local: el runner es efimero
                # y se volverian a publicar los mismos clips en cada corrida.
                raise RuntimeError('No se pudo conectar a Turso: {}'.format(e))
            logger.error("Fallo al inicializar Turso: %s. Usando SQLite local como fallback.", e)
            with get_local_db() as conn:
                _init_sqlite(conn)
            logger.info('Base de datos inicializada en SQLite local (fallback): {}'.format(config.STATE_DB))
            config.TURSO_ENABLED = False
    else:
        with get_local_db() as conn:
            _init_sqlite(conn)
        logger.info('Base de datos inicializada en SQLite local: {}'.format(config.STATE_DB))


def save_video(video_id: str, title: str, duration_sec: int, full_video_path: str):
    """Guarda o actualiza info del video"""
    now = datetime.now().isoformat()
    if config.TURSO_ENABLED:
        execute_sql_write(
            """INSERT OR REPLACE INTO videos (video_id, title, duration_sec, full_video_path, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (video_id, title, duration_sec, full_video_path, now)
        )
    else:
        with get_local_db() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO videos (video_id, title, duration_sec, full_video_path, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (video_id, title, duration_sec, full_video_path, now)
            )


def get_video(video_id: str) -> Optional[Dict]:
    """Obtiene info de un video por ID"""
    if config.TURSO_ENABLED:
        return execute_sql_single("SELECT * FROM videos WHERE video_id = ?", (video_id,))
    else:
        with get_local_db() as conn:
            row = conn.execute("SELECT * FROM videos WHERE video_id = ?", (video_id,)).fetchone()
            return dict(row) if row else None


def get_latest_video() -> Optional[Dict]:
    """Obtiene el video mas reciente guardado"""
    if config.TURSO_ENABLED:
        return execute_sql_single("SELECT * FROM videos ORDER BY created_at DESC LIMIT 1")
    else:
        with get_local_db() as conn:
            row = conn.execute("SELECT * FROM videos ORDER BY created_at DESC LIMIT 1").fetchone()
            return dict(row) if row else None


def save_clips(video_id: str, clips: List[Dict]):
    """Guarda los clips generados para un video"""
    now = datetime.now().isoformat()
    if config.TURSO_ENABLED:
        for clip in clips:
            execute_sql_write(
                """INSERT INTO clips (video_id, clip_number, clip_name, start_sec, end_sec, file_path, file_size_mb, r2_url, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)""",
                (video_id, clip['clip_number'], clip['clip_name'], clip['start_sec'], clip['end_sec'],
                 clip['file_path'], clip.get('file_size_mb', 0), clip.get('r2_url'), now)
            )
    else:
        with get_local_db() as conn:
            for clip in clips:
                conn.execute(
                    """INSERT INTO clips (video_id, clip_number, clip_name, start_sec, end_sec, file_path, file_size_mb, r2_url, status, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)""",
                    (video_id, clip['clip_number'], clip['clip_name'], clip['start_sec'], clip['end_sec'],
                     clip['file_path'], clip.get('file_size_mb', 0), clip.get('r2_url'), now)
                )


def get_pending_clips(video_id: str, limit: int = 2) -> List[Dict]:
    """Obtiene clips a publicar: pendientes o fallidos con intentos disponibles (por numero ascendente)"""
    if config.TURSO_ENABLED:
        return execute_sql(
            """SELECT * FROM clips
               WHERE video_id = ? AND status IN ('pending', 'failed') AND attempt_count < ?
               ORDER BY clip_number ASC LIMIT ?""",
            (video_id, MAX_CLIP_ATTEMPTS, limit)
        )
    else:
        with get_local_db() as conn:
            rows = conn.execute(
                """SELECT * FROM clips
                   WHERE video_id = ? AND status IN ('pending', 'failed') AND attempt_count < ?
                   ORDER BY clip_number ASC LIMIT ?""",
                (video_id, MAX_CLIP_ATTEMPTS, limit)
            ).fetchall()
            return [dict(r) for r in rows]


def update_clip_r2_url(clip_id: int, r2_url: str):
    """Guarda la URL publica del clip en R2"""
    if config.TURSO_ENABLED:
        execute_sql_write("UPDATE clips SET r2_url = ? WHERE id = ?", (r2_url, clip_id))
    else:
        with get_local_db() as conn:
            conn.execute("UPDATE clips SET r2_url = ? WHERE id = ?", (r2_url, clip_id))


def get_posted_clips_count(video_id: str) -> int:
    """Cuenta clips ya publicados para un video"""
    if config.TURSO_ENABLED:
        row = execute_sql_single(
            "SELECT COUNT(*) as cnt FROM clips WHERE video_id = ? AND status = 'posted'",
            (video_id,)
        )
        return row['cnt'] if row else 0
    else:
        with get_local_db() as conn:
            row = conn.execute(
                "SELECT COUNT(*) as cnt FROM clips WHERE video_id = ? AND status = 'posted'",
                (video_id,)
            ).fetchone()
            return row['cnt'] if row else 0


def get_all_clips_for_video(video_id: str) -> List[Dict]:
    """Obtiene todos los clips de un video"""
    if config.TURSO_ENABLED:
        return execute_sql(
            "SELECT * FROM clips WHERE video_id = ? ORDER BY clip_number ASC",
            (video_id,)
        )
    else:
        with get_local_db() as conn:
            rows = conn.execute(
                "SELECT * FROM clips WHERE video_id = ? ORDER BY clip_number ASC",
                (video_id,)
            ).fetchall()
            return [dict(r) for r in rows]


def update_clip_status(clip_id: int, status: str, instagram_media_id: str = None,
                       instagram_permalink: str = None, error_message: str = None):
    """Actualiza el estado de un clip"""
    now = datetime.now().isoformat()
    if config.TURSO_ENABLED:
        if status == 'posted':
            execute_sql_write(
                """UPDATE clips SET status = ?, instagram_media_id = ?, instagram_permalink = ?,
                   posted_at = ?, error_message = ? WHERE id = ?""",
                (status, instagram_media_id, instagram_permalink, now, error_message, clip_id)
            )
        else:
            execute_sql_write(
                "UPDATE clips SET status = ?, error_message = ? WHERE id = ?",
                (status, error_message, clip_id)
            )
    else:
        with get_local_db() as conn:
            if status == 'posted':
                conn.execute(
                    """UPDATE clips SET status = ?, instagram_media_id = ?, instagram_permalink = ?,
                       posted_at = ?, error_message = ? WHERE id = ?""",
                    (status, instagram_media_id, instagram_permalink, now, error_message, clip_id)
                )
            else:
                conn.execute(
                    "UPDATE clips SET status = ?, error_message = ? WHERE id = ?",
                    (status, error_message, clip_id)
                )


def increment_clip_attempt(clip_id: int):
    """Incrementa contador de intentos de publicacion"""
    if config.TURSO_ENABLED:
        execute_sql_write("UPDATE clips SET attempt_count = attempt_count + 1 WHERE id = ?", (clip_id,))
    else:
        with get_local_db() as conn:
            conn.execute("UPDATE clips SET attempt_count = attempt_count + 1 WHERE id = ?", (clip_id,))


def log_run_start(run_type: str, video_id: str = None) -> int:
    """Registra inicio de chequeo y retorna run_id"""
    now = datetime.now().isoformat()
    if config.TURSO_ENABLED:
        last_id = execute_sql_write(
            "INSERT INTO runs (run_type, video_id, started_at) VALUES (?, ?, ?)",
            (run_type, video_id, now)
        )
        return last_id if last_id is not None else 0
    else:
        with get_local_db() as conn:
            cursor = conn.execute(
                "INSERT INTO runs (run_type, video_id, started_at) VALUES (?, ?, ?)",
                (run_type, video_id, now)
            )
            return cursor.lastrowid


def log_run_finish(run_id: int, clips_attempted: int, clips_posted: int, clips_failed: int,
                   error_message: str = None):
    """Registra fin de chequeo"""
    now = datetime.now().isoformat()
    if config.TURSO_ENABLED:
        execute_sql_write(
            """UPDATE runs SET clips_attempted = ?, clips_posted = ?, clips_failed = ?,
               error_message = ?, finished_at = ? WHERE id = ?""",
            (clips_attempted, clips_posted, clips_failed, error_message, now, run_id)
        )
    else:
        with get_local_db() as conn:
            conn.execute(
                """UPDATE runs SET clips_attempted = ?, clips_posted = ?, clips_failed = ?,
                   error_message = ?, finished_at = ? WHERE id = ?""",
                (clips_attempted, clips_posted, clips_failed, error_message, now, run_id)
            )


def get_last_run(run_type: str = None) -> Optional[Dict]:
    """Obtiene el ultimo chequeo ejecutado"""
    if config.TURSO_ENABLED:
        if run_type:
            return execute_sql_single(
                "SELECT * FROM runs WHERE run_type = ? ORDER BY started_at DESC LIMIT 1",
                (run_type,)
            )
        return execute_sql_single("SELECT * FROM runs ORDER BY started_at DESC LIMIT 1")
    else:
        with get_local_db() as conn:
            if run_type:
                row = conn.execute(
                    "SELECT * FROM runs WHERE run_type = ? ORDER BY started_at DESC LIMIT 1",
                    (run_type,)
                ).fetchone()
            else:
                row = conn.execute("SELECT * FROM runs ORDER BY started_at DESC LIMIT 1").fetchone()
            return dict(row) if row else None


def get_recent_runs(limit: int = 10) -> List[Dict]:
    """Obtiene los ultimos chequeos"""
    if config.TURSO_ENABLED:
        return execute_sql("SELECT * FROM runs ORDER BY started_at DESC LIMIT ?", (limit,))
    else:
        with get_local_db() as conn:
            rows = conn.execute("SELECT * FROM runs ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]
