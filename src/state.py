import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

import json
import time
import logging
from datetime import datetime
from typing import Optional, List, Dict, Any
import threading

from config import config

# Cliente Turso (libSQL) - compatible con SQLite API
try:
     import libsql_client
     TURSO_AVAILABLE = True
except ImportError:
     TURSO_AVAILABLE = False
     import sqlite3

_lock = threading.Lock()


def _normalize_turso_url(url: str) -> str:
    """Normaliza URL de Turso para libsql_client. Convierte wss:// o https:// a libsql://"""
    if not url: return url
    if url.startswith("wss://"): return "libsql://" + url[6:]
    if url.startswith("https://"): return "libsql://" + url[8:]
    if url.startswith("http://"): return "libsql://" + url[7:]
    if url.startswith("libsql://"): return url
    return url


def get_turso_client():
    """Crea cliente HTTP para Turso (libSQL over HTTP)"""
    if not config.TURSO_ENABLED:
        raise RuntimeError("Turso no configurado: faltan TURSO_DATABASE_URL y TURSO_AUTH_TOKEN")
    return libsql_client.create_client_sync(
        url=_normalize_turso_url(config.TURSO_DATABASE_URL),
        auth_token=config.TURSO_AUTH_TOKEN
    )


def get_turso_client_with_retry(max_retries: int = 3, base_delay: float = 1.0):
    """Crea cliente Turso con reintentos exponenciales"""
    last_error = None
    for attempt in range(max_retries):
        try:
            client = get_turso_client()
            client.execute("SELECT 1")
            return client
        except Exception as e:
            last_error = e
            delay = base_delay * (2 ** attempt)
            logging.getLogger(__name__).warning(f"Intento {attempt + 1}/{max_retries} fallido conectando a Turso: {e}. Reintentando en {delay}s...")
            time.sleep(delay)
    raise RuntimeError(f"No se pudo conectar a Turso tras {max_retries} intentos: {last_error}")


def execute_sql(sql, params=()):
    """Ejecuta SQL en Turso y retorna lista de dicts"""
    client = get_turso_client_with_retry()
    result = client.execute(sql, params)
    columns = result.columns if hasattr(result, "columns") else []
    rows = []
    for row in result.rows:
        if columns:
            rows.append(dict(zip(columns, row)))
        else:
            rows.append(row)
    client.close()
    return rows


def execute_sql_single(sql, params=()):
    """Ejecuta SQL y retorna un solo dict o None"""
    rows = execute_sql(sql, params)
    return rows[0] if rows else None


def execute_sql_write(sql, params=()):
    """Ejecuta INSERT/UPDATE/DELETE en Turso"""
    client = get_turso_client_with_retry()
    result = client.execute(sql, params)
    client.close()
    return 0


def execute_sql_write_with_retry(sql, params=(), max_retries: int = 3):
    """Ejecuta escritura con reintentos"""
    last_error = None
    for attempt in range(max_retries):
        try:
            return execute_sql_write(sql, params)
        except Exception as e:
            last_error = e
            delay = 1.0 * (2 ** attempt)
            logging.getLogger(__name__).warning(f"Escritura fallida (intento {attempt + 1}/{max_retries}): {e}. Reintentando en {delay}s...")
            time.sleep(delay)
    raise RuntimeError(f"Escritura fallida tras {max_retries} intentos: {last_error}")


# Fallback a SQLite local (para desarrollo local)
_local_db_path = config.STATE_DB

from contextlib import contextmanager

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
        execute_sql_write_with_retry(stmt)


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


def init_db():
    """Inicializa la base de datos (Turso o SQLite)"""
    if config.TURSO_ENABLED:
        try:
            _init_turso()
            logging.getLogger(__name__).info('Base de datos inicializada en Turso')
        except Exception as e:
            logging.getLogger(__name__).error(f"Fallo al inicializar Turso: {e}. Usando SQLite local como fallback.")
            with get_local_db() as conn:
                _init_sqlite(conn)
            logging.getLogger(__name__).info(f'Base de datos inicializada en SQLite local (fallback): {config.STATE_DB}')
            config.TURSO_ENABLED = False
    else:
        with get_local_db() as conn:
            _init_sqlite(conn)
        logging.getLogger(__name__).info('Base de datos inicializada en SQLite local: {}'.format(config.STATE_DB))


def save_video(video_id: str, title: str, duration_sec: int, full_video_path: str):
    """Guarda o actualiza info del video"""
    now = datetime.now().isoformat()
    if config.TURSO_ENABLED:
        execute_sql_write_with_retry(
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
            execute_sql_write_with_retry(
                """INSERT INTO clips (video_id, clip_number, clip_name, start_sec, end_sec, file_path, file_size_mb, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)""",
                (video_id, clip['clip_number'], clip['clip_name'], clip['start_sec'], clip['end_sec'],
                 clip['file_path'], clip.get('file_size_mb', 0), now)
            )
    else:
        with get_local_db() as conn:
            for clip in clips:
                conn.execute(
                    """INSERT INTO clips (video_id, clip_number, clip_name, start_sec, end_sec, file_path, file_size_mb, status, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)""",
                    (video_id, clip['clip_number'], clip['clip_name'], clip['start_sec'], clip['end_sec'],
                     clip['file_path'], clip.get('file_size_mb', 0), now)
                )


def get_pending_clips(video_id: str, limit: int = 2) -> List[Dict]:
    """Obtiene clips pendientes de publicar (por numero ascendente)"""
    if config.TURSO_ENABLED:
        rows = execute_sql(
            """SELECT * FROM clips WHERE video_id = ? AND status = 'pending'
               ORDER BY clip_number ASC LIMIT ?""",
            (video_id, limit)
        )
        return rows
    else:
        with get_local_db() as conn:
            rows = conn.execute(
                """SELECT * FROM clips WHERE video_id = ? AND status = 'pending'
                   ORDER BY clip_number ASC LIMIT ?""",
                (video_id, limit)
            ).fetchall()
            return [dict(r) for r in rows]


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
            execute_sql_write_with_retry(
                """UPDATE clips SET status = ?, instagram_media_id = ?, instagram_permalink = ?,
                   posted_at = ?, error_message = ? WHERE id = ?""",
                (status, instagram_media_id, instagram_permalink, now, error_message, clip_id)
            )
        elif status == 'failed':
            execute_sql_write_with_retry(
                """UPDATE clips SET status = ?, error_message = ? WHERE id = ?""",
                (status, error_message, clip_id)
            )
        else:
            execute_sql_write_with_retry(
                """UPDATE clips SET status = ?, error_message = ? WHERE id = ?""",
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
            elif status == 'failed':
                conn.execute(
                    """UPDATE clips SET status = ?, error_message = ? WHERE id = ?""",
                    (status, error_message, clip_id)
                )
            else:
                conn.execute(
                    """UPDATE clips SET status = ?, error_message = ? WHERE id = ?""",
                    (status, error_message, clip_id)
                )


def increment_clip_attempt(clip_id: int):
    """Incrementa contador de intentos de publicacion"""
    if config.TURSO_ENABLED:
        execute_sql_write_with_retry("UPDATE clips SET attempt_count = attempt_count + 1 WHERE id = ?", (clip_id,))
    else:
        with get_local_db() as conn:
            conn.execute("UPDATE clips SET attempt_count = attempt_count + 1 WHERE id = ?", (clip_id,))


def log_run_start(run_type: str) -> int:
    """Registra inicio de chequeo y retorna run_id"""
    now = datetime.now().isoformat()
    if config.TURSO_ENABLED:
        execute_sql_write_with_retry(
            "INSERT INTO runs (run_type, started_at) VALUES (?, ?)",
            (run_type, now)
        )
        row = execute_sql_single("SELECT last_insert_rowid() as id")
        return row['id'] if row else 0
    else:
        with get_local_db() as conn:
            cursor = conn.execute(
                "INSERT INTO runs (run_type, started_at) VALUES (?, ?)",
                (run_type, now)
            )
            return cursor.lastrowid


def log_run_finish(run_id: int, clips_attempted: int, clips_posted: int, clips_failed: int,
                    error_message: str = None):
    """Registra fin de chequeo"""
    now = datetime.now().isoformat()
    if config.TURSO_ENABLED:
        execute_sql_write_with_retry(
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