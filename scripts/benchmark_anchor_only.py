import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / "src" / "hfp_challenge" / "challenge" / "fingerprinter" / "src"))

from submissions.metrics_collector import preprocess_metrics  # noqa: E402
from submissions.linker import generate_fingerprint  # noqa: E402


ANCHOR_KEYS = (
    "languages",
    "platform",
    "timezone",
    "hardware_concurrency",
    "max_touch_points",
    "plugins_count",
)


def main() -> None:
    csv.field_size_limit(10**9)
    path = ROOT / "volumes" / "storage" / "historical_fingerprinter" / "data" / "metrics.csv"

    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            parts = row["social_id"].lower().split("_")
            if len(parts) != 4:
                continue
            _, sender, device, browser = parts
            payload = preprocess_metrics(json.loads(row["user_metrics"]))
            anchor_payload = {k: payload.get(k) for k in ANCHOR_KEYS}
            fp = generate_fingerprint(anchor_payload)
            rows.append((sender, device, browser, fp))

    collision = defaultdict(lambda: defaultdict(int))
    for sender, device, browser, fp in rows:
        collision[f"{sender}_{device}_{browser}"][fp] += 1
    collided = 0
    for vals in collision.values():
        ranked = sorted(vals.items(), key=lambda x: x[1], reverse=True)
        if len(ranked) > 1:
            for i, (_, c) in enumerate(ranked):
                if i >= 1:
                    collided += c
    collision_pct = collided / len(rows)

    fragmentation = defaultdict(lambda: defaultdict(int))
    for sender, device, browser, fp in rows:
        fragmentation[fp][f"{sender}_{device}_{browser}"] += 1
    fragmented = 0
    for vals in fragmentation.values():
        ranked = sorted(vals.items(), key=lambda x: x[1], reverse=True)
        if len(ranked) > 1:
            for i, (_, c) in enumerate(ranked):
                if i >= 1:
                    fragmented += c
    frag_pct = fragmented / len(rows)

    print(f"rows={len(rows)}")
    print(f"unique={len(set(r[3] for r in rows))}")
    print(f"collision={collision_pct:.4f}")
    print(f"fragmentation={frag_pct:.4f}")


if __name__ == "__main__":
    main()
