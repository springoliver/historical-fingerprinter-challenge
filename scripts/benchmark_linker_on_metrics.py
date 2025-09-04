import csv
import json
import sys
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / "src" / "hfp_challenge" / "challenge" / "fingerprinter" / "src"))

from submissions.initializer import initialize_db  # noqa: E402
from submissions.metrics_collector import preprocess_metrics  # noqa: E402
from submissions.linker import generate_and_link  # noqa: E402


def main() -> None:
    csv.field_size_limit(10**9)
    db = initialize_db(":memory:")
    metrics_csv = (
        ROOT
        / "volumes"
        / "storage"
        / "historical_fingerprinter"
        / "data"
        / "metrics.csv"
    )

    rows = []
    with open(metrics_csv, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            parts = row["social_id"].lower().split("_")
            if len(parts) != 4:
                continue
            testcase, sender, device, browser = parts
            payload = preprocess_metrics(json.loads(row["user_metrics"]))
            linked = generate_and_link(payload, db)
            rows.append(
                {
                    "testcase": testcase,
                    "sender": sender,
                    "device": device,
                    "browser": browser,
                    "fingerprint": linked["fingerprint"],
                }
            )

    collision_tracker = defaultdict(lambda: defaultdict(int))
    collided = []
    collided_count = 0
    for row in rows:
        key = f"{row['sender']}_{row['device']}_{row['browser']}"
        collision_tracker[key][row["fingerprint"]] += 1
    for collisions in collision_tracker.values():
        ranked = sorted(collisions.items(), key=lambda item: item[1], reverse=True)
        if len(ranked) > 1:
            for idx, (fingerprint, count) in enumerate(ranked):
                if idx >= 1:
                    collided_count += count
                    if fingerprint not in collided:
                        collided.append(fingerprint)
    collision_pct = collided_count / len(rows)

    frag_tracker = defaultdict(lambda: defaultdict(int))
    fragmented_count = 0
    for row in rows:
        key = f"{row['sender']}_{row['device']}_{row['browser']}"
        frag_tracker[row["fingerprint"]][key] += 1
    for fingerprint, collisions in frag_tracker.items():
        ranked = sorted(collisions.items(), key=lambda item: item[1], reverse=True)
        if len(ranked) > 1:
            for idx, (_, count) in enumerate(ranked):
                if idx >= 1:
                    fragmented_count += count
                    if fingerprint not in collided:
                        collided.append(fingerprint)
    fragmentation_pct = fragmented_count / len(rows)

    print(f"rows={len(rows)}")
    print(f"unique_fingerprints={len(set(r['fingerprint'] for r in rows))}")
    print(f"collision_percentile={collision_pct:.4f}")
    print(f"fragmentation_percentile={fragmentation_pct:.4f}")


if __name__ == "__main__":
    main()
