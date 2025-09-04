import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / "src" / "hfp_challenge" / "challenge" / "fingerprinter" / "src"))

from submissions.initializer import initialize_db  # noqa: E402
from submissions.metrics_collector import preprocess_metrics  # noqa: E402
import submissions.linker as linker  # noqa: E402


def run_once(
    match_threshold: float,
    max_bucket_variants: int,
    anchor_penalty: float,
    bucket_penalty: float,
) -> tuple[int, float, float]:
    linker.MATCH_THRESHOLD = match_threshold
    linker.MAX_BUCKET_VARIANTS_PER_ID = max_bucket_variants
    linker.ANCHOR_FANOUT_PENALTY = anchor_penalty
    linker.BUCKET_FANOUT_PENALTY = bucket_penalty
    db = initialize_db(":memory:")
    rows = []
    csv.field_size_limit(10**9)
    path = ROOT / "volumes" / "storage" / "historical_fingerprinter" / "data" / "metrics.csv"
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            parts = row["social_id"].lower().split("_")
            if len(parts) != 4:
                continue
            _, sender, device, browser = parts
            payload = preprocess_metrics(json.loads(row["user_metrics"]))
            linked = linker.generate_and_link(payload, db)
            rows.append((sender, device, browser, linked["fingerprint"]))

    collision = defaultdict(lambda: defaultdict(int))
    for sender, device, browser, fp in rows:
        collision[f"{sender}_{device}_{browser}"][fp] += 1
    collided = 0
    for values in collision.values():
        ranked = sorted(values.items(), key=lambda i: i[1], reverse=True)
        if len(ranked) > 1:
            for idx, (_, count) in enumerate(ranked):
                if idx >= 1:
                    collided += count
    collision_pct = collided / len(rows)

    frag = defaultdict(lambda: defaultdict(int))
    for sender, device, browser, fp in rows:
        frag[fp][f"{sender}_{device}_{browser}"] += 1
    fragmented = 0
    for values in frag.values():
        ranked = sorted(values.items(), key=lambda i: i[1], reverse=True)
        if len(ranked) > 1:
            for idx, (_, count) in enumerate(ranked):
                if idx >= 1:
                    fragmented += count
    frag_pct = fragmented / len(rows)
    return len(set(r[3] for r in rows)), collision_pct, frag_pct


def main() -> None:
    for max_bucket_variants in [1, 2, 3]:
        for threshold in [0.88, 0.9, 0.92]:
            for anchor_penalty in [0.0, 0.01, 0.02, 0.03]:
                for bucket_penalty in [0.0, 0.01, 0.015, 0.02]:
                    uniq, coll, frag = run_once(
                        threshold,
                        max_bucket_variants,
                        anchor_penalty,
                        bucket_penalty,
                    )
                    print(
                        f"max_bucket_variants={max_bucket_variants} threshold={threshold:.2f} "
                        f"anchor_penalty={anchor_penalty:.3f} bucket_penalty={bucket_penalty:.3f} "
                        f"unique={uniq} collision={coll:.4f} fragmentation={frag:.4f}"
                    )


if __name__ == "__main__":
    main()
