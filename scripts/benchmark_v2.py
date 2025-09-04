"""Benchmark the linker against the v2 metrics.csv dataset."""
import csv
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

csv.field_size_limit(10**9)

ROOT = Path(__file__).resolve().parent.parent
FINGERPRINTER_SRC = ROOT / "src" / "hfp_challenge" / "challenge" / "fingerprinter" / "src"
sys.path.insert(0, str(FINGERPRINTER_SRC))

from submissions import initialize_db, preprocess_metrics, generate_and_link  # noqa: E402

CSV_PATH = ROOT / "volumes" / "storage" / "historical_fingerprinter" / "data" / "metrics.csv"

TESTCASE_WEIGHTS = {
    "anti_fingerprint_browser": 10.0,
    "timezone_change": 8.0,
    "language_change": 8.0,
    "vpn_proxy_enabled": 5.0,
    "incognito_with_vpn": 7.0,
    "incognito_mode": 3.0,
    "normal": 1.0,
}


def score_collision(fingerprints):
    tracker = defaultdict(lambda: defaultdict(int))
    for fp in fingerprints:
        tracker[fp["unique_device"]][fp["fingerprint"]] += 1
    collided_fps = []
    collided_count = 0
    for _dev, fps in tracker.items():
        sorted_fps = sorted(fps.items(), key=lambda x: x[1], reverse=True)
        for i, (fp_val, count) in enumerate(sorted_fps):
            if i >= 1:
                collided_count += count
                if fp_val not in collided_fps:
                    collided_fps.append(fp_val)
    percentile = collided_count / len(fingerprints) if fingerprints else 0
    if percentile > 0.1:
        return 0.0, collided_fps, percentile
    return round(1 - percentile / 0.1, 3), collided_fps, percentile


def score_fragmentation(fingerprints, collided_fps):
    tracker = defaultdict(lambda: defaultdict(int))
    for fp in fingerprints:
        tracker[fp["fingerprint"]][fp["unique_device"]] += 1
    frag_fps = list(collided_fps)
    frag_count = 0
    for _fp_val, devs in tracker.items():
        sorted_devs = sorted(devs.items(), key=lambda x: x[1], reverse=True)
        for i, (dev, count) in enumerate(sorted_devs):
            if i >= 1:
                frag_count += count
                if dev not in frag_fps:
                    frag_fps.append(dev)
    percentile = frag_count / len(fingerprints) if fingerprints else 0
    if percentile > 0.1:
        return 0.0, frag_fps, percentile
    return round(1 - percentile / 0.1, 3), frag_fps, percentile


def score_weighted(fingerprints, invalid_fps):
    total_w = 0.0
    valid_w = 0.0
    for fp in fingerprints:
        w = TESTCASE_WEIGHTS.get(fp["testcase"], 1.0)
        total_w += w
        if fp["fingerprint"] not in invalid_fps:
            valid_w += w
    if total_w == 0:
        return 0.0
    return valid_w / total_w


def main():
    conn = initialize_db(":memory:")
    fingerprints = []

    with open(CSV_PATH, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            user_metrics = json.loads(row["user_metrics"])
            payload = preprocess_metrics(user_metrics)
            result = generate_and_link(payload, conn)

            fingerprints.append({
                "social_id": row["social_id"],
                "unique_device": row["unique_device"].strip().lower(),
                "testcase": row["test_case"].strip().lower(),
                "browser": row["browser"].strip().lower(),
                "fingerprint": result["fingerprint"],
            })

    col_score, collided, col_pct = score_collision(fingerprints)
    frag_score, frag_fps, frag_pct = score_fragmentation(fingerprints, collided)
    weighted = score_weighted(fingerprints, frag_fps)

    if col_score == 0.0 or frag_score == 0.0:
        final = 0.0
    else:
        final = round(0.4 * col_score + 0.4 * frag_score + 0.2 * weighted, 3)

    print(f"\n{'='*50}")
    print(f"  Total rows:              {len(fingerprints)}")
    print(f"  Collision percentile:    {col_pct:.4f} (threshold: 0.1)")
    print(f"  Collision score:         {col_score}")
    print(f"  Fragmentation percentile:{frag_pct:.4f} (threshold: 0.1)")
    print(f"  Fragmentation score:     {frag_score}")
    print(f"  Weighted score:          {weighted:.3f}")
    print(f"  FINAL SCORE:             {final}")
    print(f"  Min required:            0.85")
    print(f"  Status:                  {'PASS' if final >= 0.85 else 'FAIL'}")
    print(f"{'='*50}")

    # Show device->fingerprint mapping
    dev_fps = defaultdict(set)
    fp_devs = defaultdict(set)
    for fp in fingerprints:
        dev_fps[fp["unique_device"]].add(fp["fingerprint"])
        fp_devs[fp["fingerprint"]].add(fp["unique_device"])

    split_devices = {d: fps for d, fps in dev_fps.items() if len(fps) > 1}
    merged_fps = {f: devs for f, devs in fp_devs.items() if len(devs) > 1}

    if split_devices:
        print(f"\nSplit devices (collision source, {len(split_devices)} devices):")
        for dev, fps in sorted(split_devices.items()):
            print(f"  {dev}: {len(fps)} fingerprints")

    if merged_fps:
        print(f"\nMerged fingerprints (fragmentation source, {len(merged_fps)} FPs):")
        for fp, devs in sorted(merged_fps.items(), key=lambda x: x[0][:16]):
            print(f"  {fp[:16]}...: {sorted(devs)}")


if __name__ == "__main__":
    main()
