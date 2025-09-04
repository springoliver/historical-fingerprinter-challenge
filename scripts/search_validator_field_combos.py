import csv
import hashlib
import itertools
import json
from collections import defaultdict
from pathlib import Path


DATASET = (
    Path(__file__).resolve().parent.parent
    / "volumes"
    / "storage"
    / "historical_fingerprinter"
    / "data"
    / "metrics.csv"
)

TESTCASE_WEIGHTS = {
    "vpnstealth": 10.0,
    "audiohardwareshift": 8.0,
    "deepmobilespoof": 7.0,
    "incognito": 6.0,
    "webgpuliar": 6.0,
    "canvasspoofer": 5.0,
    "fontsshielded": 5.0,
    "dirtydom": 5.0,
    "mediagranted": 5.0,
    "crossbrowser": 3.0,
}
DEFAULT_BROWSER_WEIGHTS = {
    "tor": 4.0,
    "firefox": 3.0,
    "yandex": 3.0,
    "brave": 2.0,
    "safari": 2.0,
    "chrome": 1.0,
}


def normalize(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, (int, float)):
        return str(v)
    return str(v).lower().strip()


def fp(payload):
    return hashlib.sha256(
        json.dumps({k: normalize(v) for k, v in payload.items()}, sort_keys=True).encode()
    ).hexdigest()


def validator_score(rows, fields, keep_missing=False):
    packed = []
    for row in rows:
        payload = {}
        for field in fields:
            value = row["fields"].get(field)
            if keep_missing and value in (None, ""):
                payload[field] = "__na__"
            elif value not in (None, ""):
                payload[field] = value
        packed.append({**row, "fingerprint": fp(payload)})

    collision_tracker = defaultdict(lambda: defaultdict(int))
    collided = []
    for row in packed:
        key = f"{row['sender']}_{row['device']}_{row['browser']}"
        collision_tracker[key][row["fingerprint"]] += 1
    collided_count = 0
    for collision_map in collision_tracker.values():
        ranked = sorted(collision_map.items(), key=lambda x: x[1], reverse=True)
        if len(ranked) > 1:
            for i, (fingerprint, count) in enumerate(ranked):
                if i >= 1:
                    collided_count += count
                    if fingerprint not in collided:
                        collided.append(fingerprint)
    collision_pct = collided_count / len(packed)
    collision_score = 0.0 if collision_pct > 0.1 else round(1 - (collision_pct / 0.1), 3)

    frag_tracker = defaultdict(lambda: defaultdict(int))
    for row in packed:
        key = f"{row['sender']}_{row['device']}_{row['browser']}"
        frag_tracker[row["fingerprint"]][key] += 1
    frag_count = 0
    for fingerprint, frag_map in frag_tracker.items():
        ranked = sorted(frag_map.items(), key=lambda x: x[1], reverse=True)
        if len(ranked) > 1:
            for i, (_, count) in enumerate(ranked):
                if i >= 1:
                    frag_count += count
                    if fingerprint not in collided:
                        collided.append(fingerprint)
    frag_pct = frag_count / len(packed)
    frag_score = 0.0 if frag_pct > 0.1 else round(1 - (frag_pct / 0.1), 3)

    total_weight = 0.0
    valid_weight = 0.0
    for row in packed:
        w = TESTCASE_WEIGHTS.get(row["testcase"], 1.0) + DEFAULT_BROWSER_WEIGHTS.get(
            row["browser"], 1.0
        )
        total_weight += w
        if row["fingerprint"] not in collided:
            valid_weight += w
    weighted = 0.0 if total_weight == 0 else valid_weight / total_weight

    final = 0.0 if collision_score == 0.0 or frag_score == 0.0 else round(collision_score * 0.4 + frag_score * 0.4 + weighted * 0.2, 3)
    return final, collision_pct, frag_pct, weighted, len(set(r["fingerprint"] for r in packed))


def main():
    csv.field_size_limit(10**9)
    rows = []
    with open(DATASET, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            parts = row["social_id"].lower().split("_")
            if len(parts) != 4:
                continue
            testcase, sender, device, browser = parts
            m = json.loads(row["user_metrics"])
            nav = m.get("navigator", {}) if isinstance(m.get("navigator"), dict) else {}
            css = (m.get("cssMedia", {}) or {}).get("matchMediaCSS", {})
            fields = {
                "languages": nav.get("languages") or nav.get("language"),
                "platform": nav.get("platform"),
                "vendor": nav.get("vendor"),
                "plugins_count": len(nav.get("plugins")) if isinstance(nav.get("plugins"), list) else None,
                "timezone": (m.get("timezone", {}) or {}).get("zone") or (m.get("timezone", {}) or {}).get("location"),
                "color_gamut": css.get("color-gamut") if isinstance(css, dict) else None,
                "forced_colors": int(str(css.get("forced-colors")).lower() == "active") if isinstance(css, dict) and css.get("forced-colors") is not None else None,
                "reduced_motion": int(str(css.get("prefers-reduced-motion")).lower() == "reduce") if isinstance(css, dict) and css.get("prefers-reduced-motion") is not None else None,
                "hardware_concurrency": nav.get("hardwareConcurrency"),
                "max_touch_points": nav.get("maxTouchPoints"),
                "device_memory": nav.get("deviceMemory"),
                "os_cpu": nav.get("oscpu"),
                "inverted_colors": int(str(css.get("inverted-colors")).lower() == "inverted") if isinstance(css, dict) and css.get("inverted-colors") is not None else None,
                "nav_hash": nav.get("$hash"),
                "worker_hash": (m.get("workerScope", {}) or {}).get("$hash") if isinstance(m.get("workerScope"), dict) else None,
                "features_hash": (m.get("features", {}) or {}).get("$hash") if isinstance(m.get("features"), dict) else None,
                "resistance_hash": (m.get("resistance", {}) or {}).get("$hash") if isinstance(m.get("resistance"), dict) else None,
                "screen_hash": (m.get("screen", {}) or {}).get("$hash") if isinstance(m.get("screen"), dict) else None,
                "maths_hash": (m.get("maths", {}) or {}).get("$hash") if isinstance(m.get("maths"), dict) else None,
                "audio_hash": (m.get("offlineAudioContext", {}) or {}).get("$hash") if isinstance(m.get("offlineAudioContext"), dict) else None,
                "canvas2d_hash": (m.get("canvas2d", {}) or {}).get("$hash") if isinstance(m.get("canvas2d"), dict) else None,
                "webgl_hash": (m.get("canvasWebgl", {}) or {}).get("$hash") if isinstance(m.get("canvasWebgl"), dict) else None,
                "fonts_hash": (m.get("fonts", {}) or {}).get("$hash") if isinstance(m.get("fonts"), dict) else None,
            }
            rows.append({"testcase": testcase, "sender": sender, "device": device, "browser": browser, "fields": fields})

    base = [
        "languages", "platform", "vendor", "plugins_count", "timezone", "color_gamut",
        "forced_colors", "reduced_motion", "hardware_concurrency", "max_touch_points",
        "device_memory", "os_cpu", "inverted_colors",
    ]
    extra = [
        "nav_hash", "worker_hash", "features_hash", "resistance_hash", "screen_hash",
        "maths_hash", "audio_hash", "canvas2d_hash", "webgl_hash", "fonts_hash",
    ]

    results = []
    for n in range(0, 4):
        for combo in itertools.combinations(extra, n):
            fields = base + list(combo)
            final, c_pct, f_pct, weighted, uniq = validator_score(rows, fields, False)
            results.append(("drop-missing", final, c_pct, f_pct, weighted, uniq, combo))
            final, c_pct, f_pct, weighted, uniq = validator_score(rows, fields, True)
            results.append(("keep-missing", final, c_pct, f_pct, weighted, uniq, combo))
    results.sort(key=lambda x: (x[1], -x[2], -x[3], x[5]), reverse=True)
    for i, (mode, final, c_pct, f_pct, weighted, uniq, combo) in enumerate(results[:20], start=1):
        print(i, mode, final, round(c_pct, 4), round(f_pct, 4), round(weighted, 3), uniq, list(combo))


if __name__ == "__main__":
    main()
