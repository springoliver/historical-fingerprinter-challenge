import logging
import sqlite3
from typing import Any

from .hashing import hash_payload, hash_keys

logger = logging.getLogger(__name__)

ANCHOR_KEYS = [
    "platform",
    "max_touch_points",
    "screen_resolution",
    "color_depth",
    "math_signature",
    "features_hash",
]

MATCH_WEIGHTS: dict[str, float] = {
    "platform": 3.0,
    "max_touch_points": 2.5,
    "screen_resolution": 8.0,
    "device_memory": 2.0,
    "color_depth": 1.5,
    "color_gamut": 1.0,
    "vendor": 2.0,
    "math_signature": 2.5,
    "features_hash": 3.5,
    "gpu_renderer": 4.0,
    "fonts": 3.5,
    "hardware_concurrency": 2.0,
    "resistance_engine": 1.5,
    "plugins_count": 1.5,
    "os_cpu": 1.0,
    "screen_frame": 3.0,
    "vendor_flavors": 3.0,
    "font_preferences": 2.5,
    "languages": 3.5,
    "audio_hash": 5.0,
    "canvas_geometry": 1.5,
    "timezone": 2.0,
}

HARD_KEYS = frozenset({"platform", "max_touch_points"})
SINGLE_THRESHOLD = 0.87
AMBIGUITY_MARGIN = 0.025
MAX_HARD_MISS = 1
MIN_COMPARABLE = 10.0

_SIM_KEYS = list(MATCH_WEIGHTS.keys())

_COLS = (
    "id, fingerprint, strict_fingerprint, "
    "anchor_fingerprint, "
    "platform, max_touch_points, screen_resolution, "
    "device_memory, color_depth, color_gamut, vendor, "
    "math_signature, features_hash, gpu_renderer, "
    "fonts, hardware_concurrency, resistance_engine, "
    "plugins_count, os_cpu, screen_frame, "
    "vendor_flavors, font_preferences, languages, "
    "audio_hash, canvas_geometry, timezone, "
    "created_at, last_seen"
)

_INSERT_SQL = """INSERT INTO fingerprints (
    fingerprint, strict_fingerprint, anchor_fingerprint,
    architecture, audio_hash, canvas_geometry,
    canvas_text, canvas_winding, color_depth,
    color_gamut, contrast, cookies_enabled,
    cpu_class, device_memory, fonts,
    font_preferences, forced_colors,
    hardware_concurrency, hdr, indexed_db,
    inverted_colors, languages, local_storage,
    math_signature, monochrome, open_database,
    os_cpu, pdf_viewer_enabled, platform,
    plugins_count, reduced_motion, screen_frame,
    screen_resolution, session_storage, timezone,
    max_touch_points, vendor, vendor_flavors,
    gpu_renderer, gpu_vendor, browser_name,
    browser_version, features_hash, resistance_engine
) VALUES (
    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
)"""


def _similarity(
    candidate: dict[str, Any],
    incoming: dict[str, Any],
) -> tuple[float, float, int]:
    matched = 0.0
    total = 0.0
    hard_miss = 0

    for key, weight in MATCH_WEIGHTS.items():
        c_val = candidate.get(key)
        i_val = incoming.get(key)
        if c_val in (None, "") or i_val in (None, ""):
            continue
        total += weight
        if str(c_val) == str(i_val):
            matched += weight
        elif key in HARD_KEYS:
            hard_miss += 1

    if total == 0:
        return 0.0, 0.0, hard_miss
    return matched / total, total, hard_miss


def _row_dict(row: sqlite3.Row) -> dict[str, Any]:
    keys = row.keys()
    return {k: row[k] for k in _SIM_KEYS if k in keys}


def _fetch_candidates(
    cursor: sqlite3.Cursor,
    anchor_fp: str,
    platform: str | None,
) -> list[sqlite3.Row]:
    if anchor_fp:
        cursor.execute(
            "SELECT " + _COLS + " FROM fingerprints "
            "WHERE anchor_fingerprint = ? "
            "ORDER BY last_seen DESC LIMIT 500",
            (anchor_fp,),
        )
        rows = cursor.fetchall()
        if rows:
            return rows

    if platform:
        cursor.execute(
            "SELECT " + _COLS + " FROM fingerprints "
            "WHERE platform = ? "
            "ORDER BY last_seen DESC LIMIT 500",
            (str(platform),),
        )
        return cursor.fetchall()

    cursor.execute(
        "SELECT " + _COLS + " FROM fingerprints "
        "ORDER BY last_seen DESC LIMIT 500",
    )
    return cursor.fetchall()


def _score_candidates(
    candidates: list[sqlite3.Row],
    incoming: dict[str, Any],
) -> list[tuple[float, sqlite3.Row]]:
    scored: list[tuple[float, sqlite3.Row]] = []
    for row in candidates:
        cand = _row_dict(row)
        score, total, hm = _similarity(cand, incoming)
        if total < MIN_COMPARABLE or hm > MAX_HARD_MISS:
            continue
        if score >= SINGLE_THRESHOLD:
            scored.append((score, row))
    scored.sort(reverse=True, key=lambda x: x[0])
    return scored


def _pick_unambiguous(
    scored: list[tuple[float, sqlite3.Row]],
    incoming: dict[str, Any] | None = None,
) -> sqlite3.Row | None:
    if not scored:
        return None

    groups: dict[str, list[tuple[float, Any]]] = {}
    for score, row in scored:
        fp = row["fingerprint"]
        if fp not in groups:
            groups[fp] = []
        groups[fp].append((score, row))

    if len(groups) == 1:
        return scored[0][1]

    ranked = sorted(
        groups.items(),
        key=lambda g: (len(g[1]), g[1][0][0]),
        reverse=True,
    )
    best_grp = ranked[0][1]
    second_grp = ranked[1][1]

    if len(best_grp) > len(second_grp):
        return best_grp[0][1]

    margin = best_grp[0][0] - second_grp[0][0]
    if margin >= AMBIGUITY_MARGIN:
        return best_grp[0][1]

    return _audio_tiebreak(ranked, incoming)


def _audio_tiebreak(
    ranked: list[tuple[str, list[tuple[float, Any]]]],
    incoming: dict[str, Any] | None,
) -> sqlite3.Row | None:
    if not incoming:
        return None
    i_audio = incoming.get("audio_hash")
    if not i_audio:
        return None
    matches = []
    for _fp, entries in ranked:
        for _sc, row in entries:
            r_audio = row["audio_hash"] if "audio_hash" in row.keys() else ""
            if str(r_audio or "") == str(i_audio):
                matches.append(entries[0][1])
                break
    if len(matches) == 1:
        return matches[0]
    return None


def _fallback_by_screen(
    cursor: sqlite3.Cursor,
    incoming: dict[str, Any],
) -> sqlite3.Row | None:
    touch = incoming.get("max_touch_points")
    if touch is not None and int(touch) > 2:
        return None
    screen = incoming.get("screen_resolution")
    if not screen:
        return None
    cursor.execute(
        "SELECT DISTINCT fingerprint FROM fingerprints "
        "WHERE screen_resolution = ?",
        (str(screen),),
    )
    ids = cursor.fetchall()
    if len(ids) != 1:
        return None
    cursor.execute(
        "SELECT " + _COLS + " FROM fingerprints "
        "WHERE fingerprint = ? "
        "ORDER BY last_seen DESC LIMIT 1",
        (ids[0]["fingerprint"],),
    )
    return cursor.fetchone()


def _resolve_by_count(
    cursor: sqlite3.Cursor,
    scored: list[tuple[float, sqlite3.Row]],
) -> sqlite3.Row | None:
    fps = {row["fingerprint"] for _, row in scored}
    if len(fps) < 2:
        return None
    counts: dict[str, int] = {}
    for fp in fps:
        cursor.execute(
            "SELECT COUNT(*) FROM fingerprints "
            "WHERE fingerprint = ?",
            (fp,),
        )
        counts[fp] = cursor.fetchone()[0]
    best_fp = max(counts, key=counts.get)
    vals = list(counts.values())
    if vals.count(counts[best_fp]) > 1:
        return None
    for _, row in scored:
        if row["fingerprint"] == best_fp:
            return row
    return None


def _find_best(
    cursor: sqlite3.Cursor,
    incoming: dict[str, Any],
    anchor_fp: str,
) -> sqlite3.Row | None:
    candidates = _fetch_candidates(
        cursor, anchor_fp, incoming.get("platform"),
    )
    scored = _score_candidates(candidates, incoming)
    result = _pick_unambiguous(scored, incoming)
    if result:
        return result
    if scored:
        result = _resolve_by_count(cursor, scored)
        if result:
            return result
    return _fallback_by_screen(cursor, incoming)


def _build_params(
    fp: str,
    strict: str,
    anchor: str,
    p: dict[str, Any],
) -> tuple:
    return (
        fp, strict, anchor,
        p.get("architecture"), p.get("audio_hash"),
        p.get("canvas_geometry"), p.get("canvas_text"),
        p.get("canvas_winding"), p.get("color_depth"),
        p.get("color_gamut"), p.get("contrast"),
        p.get("cookies_enabled"), p.get("cpu_class"),
        p.get("device_memory"), p.get("fonts"),
        p.get("font_preferences"), p.get("forced_colors"),
        p.get("hardware_concurrency"), p.get("hdr"),
        p.get("indexed_db"), p.get("inverted_colors"),
        p.get("languages"), p.get("local_storage"),
        p.get("math_signature"), p.get("monochrome"),
        p.get("open_database"), p.get("os_cpu"),
        p.get("pdf_viewer_enabled"), p.get("platform"),
        p.get("plugins_count"), p.get("reduced_motion"),
        p.get("screen_frame"), p.get("screen_resolution"),
        p.get("session_storage"), p.get("timezone"),
        p.get("max_touch_points"), p.get("vendor"),
        p.get("vendor_flavors"), p.get("gpu_renderer"),
        p.get("gpu_vendor"), p.get("browser_name"),
        p.get("browser_version"), p.get("features_hash"),
        p.get("resistance_engine"),
    )


def _insert_row(
    cursor: sqlite3.Cursor,
    fp: str,
    strict: str,
    anchor: str,
    payload: dict[str, Any],
) -> int:
    params = _build_params(fp, strict, anchor, payload)
    cursor.execute(_INSERT_SQL, params)
    return cursor.lastrowid


def generate_and_link(
    payload: dict[str, Any], db_conn: sqlite3.Connection
) -> dict[str, Any]:
    full_fp = hash_payload(payload)
    anchor_fp = hash_keys(payload, ANCHOR_KEYS)
    cursor = db_conn.cursor()

    cursor.execute(
        "SELECT id, fingerprint, created_at, last_seen "
        "FROM fingerprints WHERE strict_fingerprint = ?",
        (full_fp,),
    )
    exact = cursor.fetchone()

    if exact:
        cursor.execute(
            "UPDATE fingerprints "
            "SET last_seen = CURRENT_TIMESTAMP "
            "WHERE id = ?",
            (exact["id"],),
        )
        db_conn.commit()
        return {
            "fingerprint": exact["fingerprint"],
            "is_new": False,
            "id": exact["id"],
            "created_at": exact["created_at"],
        }

    incoming = {k: payload.get(k) for k in _SIM_KEYS}
    matched = _find_best(cursor, incoming, anchor_fp)

    if matched:
        row_id = _insert_row(
            cursor, matched["fingerprint"],
            full_fp, anchor_fp, payload,
        )
        db_conn.commit()
        return {
            "fingerprint": matched["fingerprint"],
            "is_new": False,
            "id": row_id,
            "created_at": matched["created_at"],
        }

    row_id = _insert_row(
        cursor, full_fp, full_fp, anchor_fp, payload,
    )
    db_conn.commit()
    return {
        "fingerprint": full_fp,
        "is_new": True,
        "id": row_id,
    }


__all__ = ["generate_and_link"]
