"""Offline evaluation of labelled 1:1 cosine-distance trials. No images or embeddings."""
import argparse
import csv
import json
import math
import statistics
from bisect import bisect_right
from pathlib import Path


def summarize(rows, threshold):
    if not 0 <= threshold <= 2:
        raise ValueError("threshold must be in [0, 2]")
    groups = {}
    identities = {}
    seen = set()
    for line, row in enumerate(rows, 2):
        try:
            split, ref, probe, session, trial = (row[k].strip() for k in
                ("split", "reference_id", "probe_id", "session", "trial_id"))
            if split not in ("calibration", "evaluation") or not all((ref, probe, session, trial)):
                raise ValueError("invalid split or missing identifier")
            if trial in seen:
                raise ValueError("duplicate trial_id")
            seen.add(trial)
            for identity in (ref, probe):
                if identities.setdefault(identity, split) != split:
                    raise ValueError("identity shared across splits")
            if ref == probe and session == row["reference_session"].strip():
                raise ValueError("same session used for genuine comparison")
            if not row["reference_session"].strip():
                raise ValueError("missing reference session")
            latency = float(row["latency_ms"])
            if not math.isfinite(latency) or latency < 0:
                raise ValueError("invalid latency")
            status = row["status"].strip()
            if status == "scored":
                distance = float(row["cosine_distance"])
                if not 0 <= distance <= 2:
                    raise ValueError("invalid cosine distance")
                accepted = distance <= threshold
            elif status in ("anh_mo", "anh_loi", "no_face") and not row["cosine_distance"].strip():
                accepted = False
            else:
                raise ValueError("invalid status or unexpected score")
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"CSV line {line}: {exc}") from exc
        bucket = groups.setdefault(split, {"genuine": 0, "impostor": 0, "false_accept": 0,
                                          "false_reject": 0, "unscored": {}, "latency": []})
        bucket["latency"].append(latency)
        if status != "scored":
            counts = bucket["unscored"]
            counts[status] = counts.get(status, 0) + 1
        if ref == probe:
            bucket["genuine"] += 1
            bucket["false_reject"] += int(not accepted)
        else:
            bucket["impostor"] += 1
            bucket["false_accept"] += int(accepted)
    if not groups:
        raise ValueError("no trials")
    for bucket in groups.values():
        times = sorted(bucket.pop("latency"))
        bucket["trials"] = len(times)
        bucket["latency_median_ms"] = statistics.median(times)
        bucket["latency_p95_ms"] = times[math.ceil(.95 * len(times)) - 1]
        bucket["FAR"] = bucket["false_accept"] / bucket["impostor"] if bucket["impostor"] else None
        bucket["FRR"] = bucket["false_reject"] / bucket["genuine"] if bucket["genuine"] else None
    return {"cosine_threshold": threshold, "splits": groups}


def calibrate(rows, targets, baseline=0.4):
    """Fit on calibration only. Evaluate only a single predeclared operating point."""
    rows = list(rows)
    baseline_report = summarize(rows, baseline)
    targets = list(dict.fromkeys(targets))
    if not targets or any(not 0 <= target <= 1 for target in targets):
        raise ValueError("target FAR must be in [0, 1]")
    counts = baseline_report["splits"].get("calibration")
    genuine, impostor = [], []
    for row in rows:
        if row["split"].strip() != "calibration" or row["status"].strip() != "scored":
            continue
        same = row["reference_id"].strip() == row["probe_id"].strip()
        (genuine if same else impostor).append(float(row["cosine_distance"]))
    if not genuine or not impostor:
        raise ValueError("calibration needs scored genuine and impostor trials")
    impostor.sort()
    genuine.sort()
    # With <=, tied distances must enter together. For equal FRR prefer the
    # smallest threshold (fewest false accepts, then most conservative cutoff).
    points = []
    for threshold in sorted(set(genuine)):
        fa = bisect_right(impostor, threshold)
        fr = counts["genuine"] - bisect_right(genuine, threshold)
        points.append(dict(threshold=threshold, false_accept=fa, false_reject=fr,
                           FAR=fa/counts["impostor"], FRR=fr/counts["genuine"]))
    result = {"baseline_threshold": baseline, "baseline_calibration": counts,
              "far_step": 1/counts["impostor"], "candidates": []}
    for target in targets:
        feasible = [p for p in points if p["FAR"] <= target]
        result["candidates"].append({
            "target_far": target,
            "below_one_error_step": target < result["far_step"],
            "calibration": feasible[-1] if feasible else None,
        })
    if len(targets) == 1 and "evaluation" in baseline_report["splits"]:
        selected = result["candidates"][0]["calibration"]
        if selected:
            evaluation = baseline_report["splits"]["evaluation"]
            if not evaluation["genuine"] or not evaluation["impostor"]:
                raise ValueError("evaluation needs genuine and impostor trials")
            result["baseline_evaluation"] = evaluation
            measured = summarize(rows, selected["threshold"])["splits"]["evaluation"]
            result["evaluation"] = measured
            result["evaluation_far_within_target"] = measured["FAR"] <= targets[0]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--threshold", type=float)
    mode.add_argument("--target-far", type=float, nargs="+",
                      help="One target for evaluation, multiple for calibration-only comparison")
    parser.add_argument("--model", required=True)
    parser.add_argument("--device", required=True)
    parser.add_argument("--conditions", required=True, help="Lighting, distance and quality settings")
    args = parser.parse_args()
    try:
        with args.csv_file.open(encoding="utf-8-sig", newline="") as stream:
            rows = csv.DictReader(stream)
            report = (calibrate(rows, args.target_far) if args.target_far
                      else summarize(rows, args.threshold))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    report.update(model=args.model, device=args.device, conditions=args.conditions)
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
