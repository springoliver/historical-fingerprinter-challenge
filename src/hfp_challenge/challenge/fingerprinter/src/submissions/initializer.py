import sqlite3
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

DB_PATH = Path(__file__).parent.parent / "database.db"


def initialize_db(db_path: str | None = None) -> sqlite3.Connection:
    if db_path is None:
        db_path = str(DB_PATH)

    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row

    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS fingerprints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fingerprint TEXT NOT NULL,
            strict_fingerprint TEXT,
            anchor_fingerprint TEXT,
            visitor_id TEXT,
            user_agent TEXT,
            ip_address TEXT,
            architecture TEXT,
            canvas_geometry TEXT,
            canvas_text TEXT,
            canvas_winding INTEGER,
            audio_hash TEXT,
            color_depth INTEGER,
            color_gamut TEXT,
            contrast INTEGER,
            cookies_enabled INTEGER,
            cpu_class TEXT,
            device_memory INTEGER,
            fonts TEXT,
            font_preferences TEXT,
            forced_colors INTEGER,
            hardware_concurrency INTEGER,
            hdr INTEGER,
            indexed_db INTEGER,
            inverted_colors INTEGER,
            languages TEXT,
            local_storage INTEGER,
            math_signature TEXT,
            monochrome INTEGER,
            open_database INTEGER,
            os_cpu TEXT,
            os TEXT,
            pdf_viewer_enabled INTEGER,
            platform TEXT,
            plugins_count INTEGER,
            reduced_motion INTEGER,
            screen_frame TEXT,
            screen_resolution TEXT,
            session_storage INTEGER,
            timezone TEXT,
            max_touch_points INTEGER,
            vendor TEXT,
            vendor_flavors TEXT,
            gpu_renderer TEXT,
            gpu_vendor TEXT,
            browser_name TEXT,
            browser_version TEXT,
            features_hash TEXT,
            resistance_engine TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_fp "
        "ON fingerprints (fingerprint)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_anchor "
        "ON fingerprints (anchor_fingerprint)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_strict "
        "ON fingerprints (strict_fingerprint)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_platform "
        "ON fingerprints (platform)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_screen "
        "ON fingerprints (screen_resolution)"
    )

    _migrate_columns(cursor)

    conn.commit()
    logger.info(f"Database initialized at {db_path}")

    return conn


def _migrate_columns(cursor: sqlite3.Cursor) -> None:
    cursor.execute("PRAGMA table_info(fingerprints)")
    existing = {row["name"] for row in cursor.fetchall()}
    additions = {
        "strict_fingerprint": "TEXT",
        "anchor_fingerprint": "TEXT",
        "features_hash": "TEXT",
        "resistance_engine": "TEXT",
    }
    for col, col_type in additions.items():
        if col not in existing:
            cursor.execute(
                f"ALTER TABLE fingerprints "
                f"ADD COLUMN {col} {col_type}"
            )


__all__ = ["initialize_db"]
