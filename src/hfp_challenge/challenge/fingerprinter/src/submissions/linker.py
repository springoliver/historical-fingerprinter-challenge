import json
import logging
import sqlite3
from typing import Any

from .hashing import hash_keys

logger = logging.getLogger(__name__)

# Hardware anchors used for identity (volatile session fields excluded).
_IDENTITY_KEYS = [
    "audio_sig",
    "gpu_sig",
    "math_sig",
    "feature_sig",
    "fonts_sig",
    "screen_frame_sig",
    "vendor_flavors_sig",
    "platform",
    "screen_res",
    "color_depth",
    "vendor",
    "max_touch_points",
    "device_memory",
    "hardware_concurrency",
]

_HARDWARE_KEYS = ("audio_sig", "gpu_sig", "math_sig", "feature_sig")
_BUCKET_KEYS = ["audio_sig", "gpu_sig", "math_sig"]
_BUCKET_LEN = 18
_CORE_LEN = 64
_CLUSTER_LEN = 56

# Per-field weights for tiered similarity (weave-style strand matching).
_FIELD_WEIGHTS: dict[str, float] = {
    "audio_sig": 5.0,
    "gpu_sig": 4.5,
    "math_sig": 3.5,
    "feature_sig": 3.0,
    "screen_frame_sig": 2.5,
    "fonts_sig": 2.0,
    "vendor_flavors_sig": 1.8,
    "platform": 1.2,
    "screen_res": 1.0,
    "color_depth": 0.8,
    "vendor": 0.8,
    "max_touch_points": 0.7,
    "device_memory": 0.6,
    "hardware_concurrency": 0.6,
}

_LINK_SCORE_MIN = 0.58
_HARDWARE_SCORE_MIN = 0.35
_MARGIN_MIN = 0.03

_MAX_BUCKET_ROWS = 500
_MAX_AUDIO_ROWS = 300

_SELECT_DEVICE_ROWS = """
SELECT
    rec_id, cluster_id, exact_sig, bucket_tag, token_blob,
    platform, screen_res, color_depth, audio_sig, gpu_sig,
    math_sig, feature_sig, vendor, max_touch_points, seen_at, first_at
FROM device_signatures
"""

_INSERT_DEVICE_ROW = """
INSERT INTO device_signatures (
    cluster_id, exact_sig, bucket_tag, token_blob,
    platform, screen_res, color_depth, audio_sig, gpu_sig,
    math_sig, feature_sig, vendor, max_touch_points,
    vendor_flavors_sig, fonts_sig, screen_frame_sig,
    languages, timezone, device_memory, hardware_concurrency,
    plugins_count, color_gamut, canvas_geometry, os_cpu,
    font_preferences
) VALUES (
    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
    ?, ?, ?, ?, ?, ?, ?, ?, ?
)
"""


def _norm(value: Any) -> str | None:
    if value is None or value == "":
        return None
    text = str(value).strip().lower()
    return text or None


def _core_metrics(metrics: dict[str, Any]) -> dict[str, Any]:
    return {k: metrics[k] for k in _IDENTITY_KEYS if metrics.get(k) is not None}


def _strand_tokens(metrics: dict[str, Any]) -> set[str]:
    tokens: set[str] = set()
    for field, weight in _FIELD_WEIGHTS.items():
        norm = _norm(metrics.get(field))
        if norm:
            tokens.add(f"W{int(weight * 10)}:{field}={norm}")
    return tokens


def _weighted_score(metrics: dict[str, Any], row: sqlite3.Row) -> float:
    total = 0.0
    matched = 0.0
    for field, weight in _FIELD_WEIGHTS.items():
        left = _norm(metrics.get(field))
        try:
            right = _norm(row[field])
        except IndexError:
            right = None
        if left is None and right is None:
            continue
        total += weight
        if left is not None and left == right:
            matched += weight
    return matched / total if total else 0.0


def _hardware_score(metrics: dict[str, Any], row: sqlite3.Row) -> float:
    total = 0.0
    matched = 0.0
    for field in _HARDWARE_KEYS:
        weight = _FIELD_WEIGHTS[field]
        left = _norm(metrics.get(field))
        try:
            right = _norm(row[field])
        except IndexError:
            right = None
        if left is None and right is None:
            continue
        total += weight
        if left is not None and left == right:
            matched += weight
    return matched / total if total else 0.0


def _passes_link_gate(metrics: dict[str, Any], row: sqlite3.Row) -> bool:
    total = _weighted_score(metrics, row)
    hw = _hardware_score(metrics, row)
    if total >= _LINK_SCORE_MIN and hw >= _HARDWARE_SCORE_MIN:
        return True
    audio = _norm(metrics.get("audio_sig"))
    if audio:
        try:
            stored = _norm(row["audio_sig"])
        except IndexError:
            stored = None
        if stored == audio and hw >= _HARDWARE_SCORE_MIN - 0.1:
            return True
    return False


def _insert_tuple(
    metrics: dict[str, Any],
    cluster: str,
    exact: str,
    bucket: str,
    blob: str,
) -> tuple:
    return (
        cluster,
        exact,
        bucket,
        blob,
        metrics.get("platform"),
        metrics.get("screen_res"),
        metrics.get("color_depth"),
        metrics.get("audio_sig"),
        metrics.get("gpu_sig"),
        metrics.get("math_sig"),
        metrics.get("feature_sig"),
        metrics.get("vendor"),
        metrics.get("max_touch_points"),
        metrics.get("vendor_flavors_sig"),
        metrics.get("fonts_sig"),
        metrics.get("screen_frame_sig"),
        metrics.get("languages"),
        metrics.get("timezone"),
        metrics.get("device_memory"),
        metrics.get("hardware_concurrency"),
        metrics.get("plugins_count"),
        metrics.get("color_gamut"),
        metrics.get("canvas_geometry"),
        metrics.get("os_cpu"),
        metrics.get("font_preferences"),
    )


def _fetch_candidates(
    cursor: sqlite3.Cursor, metrics: dict[str, Any], bucket: str
) -> list[sqlite3.Row]:
    audio = metrics.get("audio_sig")
    if audio:
        cursor.execute(
            _SELECT_DEVICE_ROWS + " WHERE audio_sig = ? ORDER BY seen_at DESC LIMIT ?",
            (str(audio), _MAX_AUDIO_ROWS),
        )
        rows = cursor.fetchall()
        if rows:
            return rows

    cursor.execute(
        _SELECT_DEVICE_ROWS + " WHERE bucket_tag = ? ORDER BY seen_at DESC LIMIT ?",
        (bucket, _MAX_BUCKET_ROWS),
    )
    rows = cursor.fetchall()
    if rows:
        return rows

    gpu, plat = metrics.get("gpu_sig"), metrics.get("platform")
    if gpu and plat:
        cursor.execute(
            _SELECT_DEVICE_ROWS
            + " WHERE gpu_sig = ? AND platform = ? ORDER BY seen_at DESC LIMIT ?",
            (str(gpu), str(plat), _MAX_BUCKET_ROWS),
        )
        return cursor.fetchall()
    return []


def _best_clusters(
    metrics: dict[str, Any],
    candidates: list[sqlite3.Row],
) -> dict[str, tuple[float, float, sqlite3.Row]]:
    best: dict[str, tuple[float, float, sqlite3.Row]] = {}
    for row in candidates:
        if not _passes_link_gate(metrics, row):
            continue
        total = _weighted_score(metrics, row)
        hw = _hardware_score(metrics, row)
        cid = row["cluster_id"]
        prev = best.get(cid)
        if prev is None or total > prev[0]:
            best[cid] = (total, hw, row)
    return best


def _resolve_cluster_winner(
    metrics: dict[str, Any],
    ordered: list[tuple[str, tuple[float, float, sqlite3.Row]]],
) -> str | None:
    winner, (top_score, _, _) = ordered[0]
    if len(ordered) == 1:
        return winner
    if top_score - ordered[1][1][0] >= _MARGIN_MIN:
        return winner
    audio = _norm(metrics.get("audio_sig"))
    if not audio:
        return None
    for cid, (_, _, row) in ordered:
        try:
            stored = _norm(row["audio_sig"])
        except IndexError:
            stored = None
        if stored == audio:
            return cid
    return None


def _pick_cluster(cursor: sqlite3.Cursor, metrics: dict[str, Any], bucket: str) -> str | None:
    candidates = _fetch_candidates(cursor, metrics, bucket)
    best = _best_clusters(metrics, candidates)
    if best:
        ordered = sorted(best.items(), key=lambda item: item[1][0], reverse=True)
        return _resolve_cluster_winner(metrics, ordered)

    # Broaden search if initial candidate set failed.
    cursor.execute(
        _SELECT_DEVICE_ROWS + " WHERE bucket_tag = ? ORDER BY seen_at DESC LIMIT ?",
        (bucket, _MAX_BUCKET_ROWS),
    )
    candidates = cursor.fetchall()
    best = _best_clusters(metrics, candidates)
    if best:
        ordered = sorted(best.items(), key=lambda item: item[1][0], reverse=True)
        return _resolve_cluster_winner(metrics, ordered)

    gpu, plat = metrics.get("gpu_sig"), metrics.get("platform")
    if gpu and plat:
        cursor.execute(
            _SELECT_DEVICE_ROWS
            + " WHERE gpu_sig = ? AND platform = ? ORDER BY seen_at DESC LIMIT ?",
            (str(gpu), str(plat), _MAX_BUCKET_ROWS),
        )
        candidates = cursor.fetchall()
        best = _best_clusters(metrics, candidates)
        if best:
            ordered = sorted(best.items(), key=lambda item: item[1][0], reverse=True)
            return _resolve_cluster_winner(metrics, ordered)

    return None


class FingerprintMatcher:
    """Tiered hardware-first linker: stable core hash, then weighted strand match."""

    def __init__(self, db: sqlite3.Connection, metrics: dict[str, Any]) -> None:
        self.db = db
        self.cur = db.cursor()
        self.metrics = metrics
        core = _core_metrics(metrics)
        self.core = core
        self.exact_sig = hash_keys(core, _IDENTITY_KEYS, _CORE_LEN)
        self.bucket_tag = hash_keys(core, _BUCKET_KEYS, _BUCKET_LEN)
        self.strand_json = json.dumps(sorted(_strand_tokens(core)), separators=(",", ":"))

    def run(self) -> dict[str, Any]:
        hit = self._find_exact_row()
        if hit is not None:
            self._refresh_seen(hit["rec_id"])
            return {
                "fingerprint": hit["cluster_id"],
                "is_new": False,
                "id": hit["rec_id"],
                "created_at": hit["first_at"],
            }

        linked = _pick_cluster(self.cur, self.core, self.bucket_tag)
        if linked is not None:
            row_id = self._store_row(linked)
            return {"fingerprint": linked, "is_new": False, "id": row_id}

        fresh = hash_keys(self.core, _IDENTITY_KEYS, _CLUSTER_LEN)
        row_id = self._store_row(fresh)
        return {"fingerprint": fresh, "is_new": True, "id": row_id}

    def _find_exact_row(self) -> sqlite3.Row | None:
        self.cur.execute(
            _SELECT_DEVICE_ROWS + " WHERE exact_sig = ? ORDER BY seen_at DESC LIMIT 1",
            (self.exact_sig,),
        )
        return self.cur.fetchone()

    def _refresh_seen(self, rec_id: int) -> None:
        self.cur.execute(
            "UPDATE device_signatures SET seen_at = CURRENT_TIMESTAMP WHERE rec_id = ?",
            (rec_id,),
        )
        self.db.commit()

    def _store_row(self, cluster: str) -> int:
        self.cur.execute(
            _INSERT_DEVICE_ROW,
            _insert_tuple(
                self.metrics,
                cluster,
                self.exact_sig,
                self.bucket_tag,
                self.strand_json,
            ),
        )
        self.db.commit()
        return self.cur.lastrowid


def generate_and_link(
    payload: dict[str, Any],
    db_conn: sqlite3.Connection,
) -> dict[str, Any]:
    return FingerprintMatcher(db_conn, payload).run()


__all__ = ["generate_and_link", "FingerprintMatcher"]
