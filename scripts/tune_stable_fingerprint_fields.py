import csv
import hashlib
import itertools
import json
from collections import defaultdict
from pathlib import Path
from typing import Any


DATASET_PATH = (
    Path(__file__).resolve().parent.parent
    / "volumes"
    / "storage"
    / "historical_fingerprinter"
    / "data"
    / "metrics.csv"
)

# Browser suffixes trimmed from social_id to define "same user/device scenario" groups.
BROWSER_SUFFIXES = {"brave", "chrome", "firefox", "edge", "safari", "opera"}

# Fields currently considered stable in the code.
BASE_FIELDS = {
    "languages",
    "platform",
    "vendor",
    "plugins_count",
    "timezone",
    "color_gamut",
    "forced_colors",
    "reduced_motion",
    "hardware_concurrency",
    "max_touch_points",
    "device_memory",
    "os_cpu",
    "inverted_colors",
}

# Candidate fields to optionally add to the stable fingerprint.
CANDIDATE_FIELDS = {
    "screen_resolution",
    "color_depth",
    "worker_hash",
    "features_hash",
    "resistance_privacy",
}

# Mirrors challenge/api/core/configs/_challenge.py defaults.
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
MAX_COLLISION_THRESHOLD = 0.1
MAX_FRAGMENTATION_THRESHOLD = 0.1
CHALLENGE_MIN_SCORE = 0.4


def normalize_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return str(value)
    return str(value).lower().strip()


def fingerprint(payload: dict[str, Any]) -> str:
    normalized = {key: normalize_value(value) for key, value in payload.items()}
    stable_json = json.dumps(normalized, sort_keys=True)
    return hashlib.sha256(stable_json.encode()).hexdigest()


def group_from_social_id(social_id: str) -> str:
    parts = social_id.split("_")
    if parts and parts[-1] in BROWSER_SUFFIXES:
        return "_".join(parts[:-1])
    return social_id


def extract_field_map(raw_metrics: dict[str, Any]) -> dict[str, Any]:
    navigator = (
        raw_metrics.get("navigator", {}) if isinstance(raw_metrics.get("navigator"), dict) else {}
    )
    timezone = (
        raw_metrics.get("timezone", {}) if isinstance(raw_metrics.get("timezone"), dict) else {}
    )
    screen = raw_metrics.get("screen", {}) if isinstance(raw_metrics.get("screen"), dict) else {}
    css_media = (
        raw_metrics.get("cssMedia", {}).get("matchMediaCSS", {})
        if isinstance(raw_metrics.get("cssMedia"), dict)
        else {}
    )
    worker_scope = (
        raw_metrics.get("workerScope", {})
        if isinstance(raw_metrics.get("workerScope"), dict)
        else {}
    )
    features = raw_metrics.get("features", {}) if isinstance(raw_metrics.get("features"), dict) else {}
    resistance = (
        raw_metrics.get("resistance", {})
        if isinstance(raw_metrics.get("resistance"), dict)
        else {}
    )

    fields: dict[str, Any] = {
        "languages": navigator.get("languages") or navigator.get("language"),
        "platform": navigator.get("platform"),
        "vendor": navigator.get("vendor"),
        "plugins_count": len(navigator.get("plugins", []))
        if isinstance(navigator.get("plugins"), list)
        else None,
        "timezone": timezone.get("zone") or timezone.get("location"),
        "color_gamut": css_media.get("color-gamut"),
        "forced_colors": int(str(css_media.get("forced-colors")).lower() == "active")
        if css_media.get("forced-colors") is not None
        else None,
        "reduced_motion": int(
            str(css_media.get("prefers-reduced-motion")).lower() == "reduce"
        )
        if css_media.get("prefers-reduced-motion") is not None
        else None,
        "hardware_concurrency": navigator.get("hardwareConcurrency"),
        "max_touch_points": navigator.get("maxTouchPoints"),
        "device_memory": navigator.get("deviceMemory"),
        "os_cpu": navigator.get("oscpu"),
        "inverted_colors": int(
            str(css_media.get("inverted-colors")).lower() == "inverted"
        )
        if css_media.get("inverted-colors") is not None
        else None,
        "screen_resolution": (
            f"{screen.get('width')}x{screen.get('height')}"
            if screen.get("width") is not None and screen.get("height") is not None
            else None
        ),
        "color_depth": screen.get("colorDepth"),
        "worker_hash": worker_scope.get("$hash"),
        "features_hash": features.get("$hash"),
        "resistance_privacy": resistance.get("privacy"),
    }

    return {key: value for key, value in fields.items() if value not in (None, "")}


def _score_collision(fingerprints: list[dict[str, str]]) -> tuple[float, list[str], float]:
    tracker: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    collided: list[str] = []
    for row in fingerprints:
        key = f"{row['sendername']}_{row['device']}_{row['browser']}"
        tracker[key][row["fingerprint"]] += 1
    collided_count = 0
    for collisions in tracker.values():
        ranked = sorted(collisions.items(), key=lambda item: item[1], reverse=True)
        if len(ranked) > 1:
            for idx, (fp, count) in enumerate(ranked):
                if idx >= 1:
                    collided_count += count
                    if fp not in collided:
                        collided.append(fp)
    pct = collided_count / len(fingerprints) if fingerprints else 1.0
    if pct > MAX_COLLISION_THRESHOLD:
        return 0.0, collided, pct
    return round(1 - (pct / MAX_COLLISION_THRESHOLD), 3), collided, pct


def _score_fragmentation(
    fingerprints: list[dict[str, str]], invalid: list[str]
) -> tuple[float, list[str], float]:
    tracker: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for row in fingerprints:
        key = f"{row['sendername']}_{row['device']}_{row['browser']}"
        tracker[row["fingerprint"]][key] += 1
    fragmented_count = 0
    for fp_key, collisions in tracker.items():
        ranked = sorted(collisions.items(), key=lambda item: item[1], reverse=True)
        if len(ranked) > 1:
            for idx, (_, count) in enumerate(ranked):
                if idx >= 1:
                    fragmented_count += count
                    if fp_key not in invalid:
                        invalid.append(fp_key)
    pct = fragmented_count / len(fingerprints) if fingerprints else 1.0
    if pct > MAX_FRAGMENTATION_THRESHOLD:
        return 0.0, invalid, pct
    return round(1 - (pct / MAX_FRAGMENTATION_THRESHOLD), 3), invalid, pct


def _score_testcase_browser(fingerprints: list[dict[str, str]], invalid: list[str]) -> float:
    total_weight = 0.0
    valid_weight = 0.0
    for row in fingerprints:
        testcase = row["testcase"]
        browser = row["browser"]
        weight = TESTCASE_WEIGHTS.get(testcase, 1.0) + DEFAULT_BROWSER_WEIGHTS.get(
            browser, 1.0
        )
        total_weight += weight
        if row["fingerprint"] not in invalid:
            valid_weight += weight
    return 0.0 if total_weight == 0 else valid_weight / total_weight


def evaluate(
    field_maps: list[tuple[str, str, str, str, str, dict[str, Any]]], selected: set[str]
) -> dict[str, Any]:
    by_group: dict[str, set[str]] = defaultdict(set)
    fp_to_groups: dict[str, set[str]] = defaultdict(set)
    scored_rows: list[dict[str, str]] = []

    for social_id, group, testcase, sendername, browser, field_map in field_maps:
        payload = {k: v for k, v in field_map.items() if k in selected}
        fp = fingerprint(payload)
        scored_rows.append(
            {
                "social_id": social_id,
                "testcase": testcase,
                "sendername": sendername,
                "device": group.split("_")[-1],
                "browser": browser,
                "fingerprint": fp,
            }
        )
        by_group[group].add(fp)
        fp_to_groups[fp].add(group)

    groups_with_multiple = sum(1 for vals in by_group.values() if len(vals) > 1)
    max_fps_per_group = max(len(vals) for vals in by_group.values())
    unique_fps = len(fp_to_groups)
    fps_spanning_multiple_groups = sum(1 for vals in fp_to_groups.values() if len(vals) > 1)

    collision_score, invalid, collision_pct = _score_collision(scored_rows)
    fragmentation_score, invalid, fragmentation_pct = _score_fragmentation(
        scored_rows, invalid
    )
    weighted_score = _score_testcase_browser(scored_rows, invalid)
    if collision_score == 0.0 or fragmentation_score == 0.0:
        final_score = 0.0
    else:
        final_score = round(
            (collision_score * 0.4)
            + (fragmentation_score * 0.4)
            + (weighted_score * 0.2),
            3,
        )

    return {
        "fields": sorted(selected),
        "validator_final_score": final_score,
        "validator_collision_score": collision_score,
        "validator_fragmentation_score": fragmentation_score,
        "validator_weighted_score": round(weighted_score, 3),
        "validator_collision_percentile": round(collision_pct, 4),
        "validator_fragmentation_percentile": round(fragmentation_pct, 4),
        "passes_min_score": final_score >= CHALLENGE_MIN_SCORE,
        "groups": len(by_group),
        "groups_with_multiple_fps": groups_with_multiple,
        "max_fps_per_group": max_fps_per_group,
        "unique_fps": unique_fps,
        "fps_spanning_multiple_groups": fps_spanning_multiple_groups,
    }


def main() -> None:
    csv.field_size_limit(10**9)

    if not DATASET_PATH.exists():
        raise FileNotFoundError(f"Dataset not found: {DATASET_PATH}")

    rows: list[tuple[str, str, str, str, str, dict[str, Any]]] = []
    with open(DATASET_PATH, newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        for row in reader:
            social_id = row["social_id"]
            parts = social_id.lower().split("_")
            if len(parts) != 4:
                continue
            testcase, sendername, _, browser = parts
            group = group_from_social_id(social_id)
            metrics = json.loads(row["user_metrics"])
            rows.append(
                (
                    social_id,
                    group,
                    testcase,
                    sendername,
                    browser,
                    extract_field_map(metrics),
                )
            )

    results: list[dict[str, Any]] = []
    candidate_list = sorted(CANDIDATE_FIELDS)
    for size in range(len(candidate_list) + 1):
        for combo in itertools.combinations(candidate_list, size):
            selected = set(BASE_FIELDS).union(combo)
            results.append(evaluate(rows, selected))

    results.sort(
        key=lambda item: (
            int(not item["passes_min_score"]),
            -item["validator_final_score"],
            item["groups_with_multiple_fps"],
            item["fps_spanning_multiple_groups"],
        )
    )

    print(f"Dataset: {DATASET_PATH}")
    print(f"Rows: {len(rows)}")
    print(f"Base fields: {sorted(BASE_FIELDS)}")
    print("")
    print("Top configurations (validator-aligned ranking):")
    for idx, result in enumerate(results[:10], start=1):
        print(
            f"[{idx}] validator_final_score={result['validator_final_score']}, "
            f"pass_min_score={result['passes_min_score']}, "
            f"collision={result['validator_collision_score']} ({result['validator_collision_percentile']}), "
            f"fragmentation={result['validator_fragmentation_score']} ({result['validator_fragmentation_percentile']}), "
            f"weighted={result['validator_weighted_score']}, groups_with_multiple_fps={result['groups_with_multiple_fps']}, "
            f"max_fps_per_group={result['max_fps_per_group']}, unique_fps={result['unique_fps']}, "
            f"fps_spanning_multiple_groups={result['fps_spanning_multiple_groups']}"
        )
        print(f"    fields={result['fields']}")


if __name__ == "__main__":
    main()
