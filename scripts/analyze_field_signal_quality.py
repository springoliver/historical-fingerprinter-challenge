import csv
import json
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = (
    ROOT
    / "volumes"
    / "storage"
    / "historical_fingerprinter"
    / "data"
    / "metrics.csv"
)


def main() -> None:
    csv.field_size_limit(10**9)
    by_key = defaultdict(list)
    field_set = set()

    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            parts = row["social_id"].lower().split("_")
            if len(parts) != 4:
                continue
            _, sender, device, browser = parts
            key = f"{sender}_{device}_{browser}"
            m = json.loads(row["user_metrics"])
            nav = m.get("navigator", {}) if isinstance(m.get("navigator"), dict) else {}
            css = (
                (m.get("cssMedia", {}) or {}).get("matchMediaCSS", {})
                if isinstance(m.get("cssMedia"), dict)
                else {}
            )
            fields = {
                "languages": nav.get("languages") or nav.get("language"),
                "platform": nav.get("platform"),
                "vendor": nav.get("vendor"),
                "plugins_count": len(nav.get("plugins"))
                if isinstance(nav.get("plugins"), list)
                else None,
                "timezone": (m.get("timezone", {}) or {}).get("zone")
                or (m.get("timezone", {}) or {}).get("location"),
                "color_gamut": css.get("color-gamut") if isinstance(css, dict) else None,
                "forced_colors": css.get("forced-colors") if isinstance(css, dict) else None,
                "reduced_motion": css.get("prefers-reduced-motion")
                if isinstance(css, dict)
                else None,
                "hardware_concurrency": nav.get("hardwareConcurrency"),
                "max_touch_points": nav.get("maxTouchPoints"),
                "device_memory": nav.get("deviceMemory"),
                "os_cpu": nav.get("oscpu"),
                "inverted_colors": css.get("inverted-colors") if isinstance(css, dict) else None,
                "features_hash": (m.get("features", {}) or {}).get("$hash")
                if isinstance(m.get("features"), dict)
                else None,
                "resistance_privacy": (m.get("resistance", {}) or {}).get("privacy")
                if isinstance(m.get("resistance"), dict)
                else None,
                "nav_hash": nav.get("$hash"),
                "worker_hash": (m.get("workerScope", {}) or {}).get("$hash")
                if isinstance(m.get("workerScope"), dict)
                else None,
                "screen_hash": (m.get("screen", {}) or {}).get("$hash")
                if isinstance(m.get("screen"), dict)
                else None,
                "maths_hash": (m.get("maths", {}) or {}).get("$hash")
                if isinstance(m.get("maths"), dict)
                else None,
                "audio_hash": (m.get("offlineAudioContext", {}) or {}).get("$hash")
                if isinstance(m.get("offlineAudioContext"), dict)
                else None,
                "fonts_hash": (m.get("fonts", {}) or {}).get("$hash")
                if isinstance(m.get("fonts"), dict)
                else None,
                "canvas2d_hash": (m.get("canvas2d", {}) or {}).get("$hash")
                if isinstance(m.get("canvas2d"), dict)
                else None,
                "webgl_hash": (m.get("canvasWebgl", {}) or {}).get("$hash")
                if isinstance(m.get("canvasWebgl"), dict)
                else None,
            }
            field_set.update(fields.keys())
            by_key[key].append(fields)

    keys = sorted(by_key.keys())
    print(f"total_keys={len(keys)}")
    print("")
    print("field, stable_within_key_ratio, avg_distinct_per_key, distinct_across_keys")
    for field in sorted(field_set):
        stable_count = 0
        total = 0
        distinct_sum = 0
        across_keys = set()
        for key in keys:
            values = [
                str(row[field]).lower().strip()
                for row in by_key[key]
                if row[field] not in (None, "")
            ]
            if not values:
                continue
            total += 1
            distinct_vals = set(values)
            distinct_sum += len(distinct_vals)
            across_keys.update(distinct_vals)
            if len(distinct_vals) == 1:
                stable_count += 1
        if total == 0:
            continue
        stable_ratio = stable_count / total
        avg_distinct = distinct_sum / total
        print(
            f"{field},{stable_ratio:.3f},{avg_distinct:.3f},{len(across_keys)}"
        )


if __name__ == "__main__":
    main()
