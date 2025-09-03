import logging
import os
import sqlite3
from pathlib import Path

logger = logging.getLogger(__name__)

DB_FILE = Path(__file__).resolve().parent.parent / "database.db"

SCHEMA_DDL = """
CREATE TABLE IF NOT EXISTS device_signatures (
    rec_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    cluster_id        TEXT NOT NULL,
    exact_sig         TEXT,
    bucket_tag        TEXT,
    token_blob        TEXT,
    platform          TEXT,
    screen_res        TEXT,
    color_depth       INTEGER,
    audio_sig         TEXT,
    gpu_sig           TEXT,
    math_sig          TEXT,
    feature_sig       TEXT,
    vendor            TEXT,
    max_touch_points  INTEGER,
    vendor_flavors_sig TEXT,
    fonts_sig         TEXT,
    screen_frame_sig  TEXT,
    languages         TEXT,
    timezone          TEXT,
    device_memory     INTEGER,
    hardware_concurrency INTEGER,
    plugins_count     INTEGER,
    color_gamut       TEXT,
    canvas_geometry   TEXT,
    os_cpu            TEXT,
    font_preferences  TEXT,
    seen_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    first_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
"""

INDEX_DDL: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS ix_ds_cluster ON device_signatures(cluster_id)",
    "CREATE INDEX IF NOT EXISTS ix_ds_exact ON device_signatures(exact_sig)",
    "CREATE INDEX IF NOT EXISTS ix_ds_bucket ON device_signatures(bucket_tag)",
    "CREATE INDEX IF NOT EXISTS ix_ds_audio ON device_signatures(audio_sig)",
    "CREATE INDEX IF NOT EXISTS ix_ds_gpu_platform ON device_signatures(gpu_sig, platform)",
    "CREATE INDEX IF NOT EXISTS ix_ds_math_platform ON device_signatures(math_sig, platform)",
    "CREATE INDEX IF NOT EXISTS ix_ds_seen ON device_signatures(seen_at)",
)

OPTIONAL_COLUMNS: dict[str, str] = {
    "exact_sig": "TEXT",
    "bucket_tag": "TEXT",
    "token_blob": "TEXT",
    "audio_sig": "TEXT",
    "gpu_sig": "TEXT",
    "math_sig": "TEXT",
    "feature_sig": "TEXT",
    "vendor_flavors_sig": "TEXT",
    "fonts_sig": "TEXT",
    "screen_frame_sig": "TEXT",
}

SQLITE_TUNING: tuple[str, ...] = (
    "PRAGMA journal_mode = WAL",
    "PRAGMA synchronous = NORMAL",
    "PRAGMA temp_store = MEMORY",
)


def _mkdir_for_db(path: str) -> None:
    parent = os.path.dirname(path)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)


def _run_pragmas(connection: sqlite3.Connection) -> None:
    cur = connection.cursor()
    for pragma in SQLITE_TUNING:
        try:
            cur.execute(pragma)
        except sqlite3.DatabaseError:
            logger.debug("skipped pragma: %s", pragma)


def _ensure_indexes(cur: sqlite3.Cursor) -> None:
    for ddl in INDEX_DDL:
        cur.execute(ddl)


def _add_missing_columns(cur: sqlite3.Cursor) -> None:
    cur.execute("PRAGMA table_info(device_signatures)")
    present = {row["name"] for row in cur.fetchall()}
    for name, col_type in OPTIONAL_COLUMNS.items():
        if name in present:
            continue
        cur.execute(f"ALTER TABLE device_signatures ADD COLUMN {name} {col_type}")


def initialize_db(db_path: str | None = None) -> sqlite3.Connection:
    target = db_path if db_path else str(DB_FILE)
    _mkdir_for_db(target)

    connection = sqlite3.connect(target, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    _run_pragmas(connection)

    cur = connection.cursor()
    cur.execute(SCHEMA_DDL)
    _add_missing_columns(cur)
    _ensure_indexes(cur)
    connection.commit()
    logger.info("SQLite ready at %s", target)

    return connection


__all__ = ["initialize_db"]
