"""Show per-visit detail for collided visits."""
import csv
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

csv.field_size_limit(10**9)

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "hfp_challenge" / "challenge" / "fingerprinter" / "src"
sys.path.insert(0, str(SRC))

from submissions import initialize_db, preprocess_metrics, generate_and_link
from submissions.linker import (
    MATCH_WEIGHTS, _similarity, SINGLE_THRESHOLD,
    ANCHOR_KEYS,
)
from submissions.hashing import hash_keys

CSV = ROOT / "volumes" / "storage" / "historical_fingerprinter" / "data" / "metrics.csv"

_SIM_KEYS = list(MATCH_WEIGHTS.keys())


def main():
    conn = initialize_db(":memory:")
    results = []

    with open(CSV, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader):
            raw = json.loads(row["user_metrics"])
            payload = preprocess_metrics(raw)
            result = generate_and_link(payload, conn)
            results.append({
                "row": i,
                "device": row["unique_device"].strip().lower(),
                "testcase": row["test_case"].strip().lower(),
                "browser": row["browser"].strip().lower(),
                "fp": result["fingerprint"],
                "is_new": result.get("is_new", False),
                "payload": payload,
            })

    dev_fps = defaultdict(lambda: defaultdict(list))
    for r in results:
        dev_fps[r["device"]][r["fp"]].append(r)

    split_devs = {d: fps for d, fps in dev_fps.items() if len(fps) > 1}

    for dev, fps in sorted(split_devs.items()):
        print(f"\n{'='*70}")
        print(f"DEVICE: {dev} ({sum(len(v) for v in fps.values())} visits, {len(fps)} FPs)")
        sorted_fps = sorted(fps.items(), key=lambda x: -len(x[1]))
        primary_fp = sorted_fps[0][0]

        for fp, visits in sorted_fps:
            tag = "PRIMARY" if fp == primary_fp else "COLLIDED"
            print(f"\n  [{tag}] FP={fp[:16]}... ({len(visits)} visits)")
            for v in visits:
                print(f"    row={v['row']}, tc={v['testcase']}, "
                      f"br={v['browser']}, new={v['is_new']}")

        print(f"\n  Signal diffs (primary vs collided):")
        primary_visits = sorted_fps[0][1]
        p0 = primary_visits[0]["payload"]

        for fp, visits in sorted_fps[1:]:
            for v in visits:
                vp = v["payload"]
                diffs = []
                for k in _SIM_KEYS:
                    pv = str(p0.get(k, ""))
                    vv = str(vp.get(k, ""))
                    if pv != vv and (pv or vv):
                        w = MATCH_WEIGHTS[k]
                        diffs.append(f"{k}({w})")
                sim = {k: vp.get(k) for k in _SIM_KEYS}
                ref = {k: p0.get(k) for k in _SIM_KEYS}
                sc, tot, hm = _similarity(ref, sim)
                print(f"    row={v['row']}: score={sc:.4f} "
                      f"total={tot:.1f} hard={hm} "
                      f"diffs=[{', '.join(diffs)}]")


if __name__ == "__main__":
    main()
