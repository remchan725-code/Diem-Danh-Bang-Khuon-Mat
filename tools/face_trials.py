"""Generate pseudonymous 1:1 trials using local, consented face images only."""
import argparse
import csv
import hashlib
import sys
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("trial_id", "split", "reference_id", "probe_id", "reference_session",
          "session", "status", "cosine_distance", "latency_ms")


def load_manifest(path):
    result = []
    identities, seen = {}, set()
    base = path.resolve().parent
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for n, row in enumerate(csv.DictReader(stream), 2):
            try:
                split, person, session, role, image = (
                    row[k].strip() for k in ("split", "subject", "session", "role", "image"))
            except (KeyError, AttributeError) as exc:
                raise ValueError(f"line {n}: missing column") from exc
            if (split not in {"calibration", "evaluation"} or role not in {"reference", "probe"}
                    or not person or not session or not image):
                raise ValueError(f"line {n}: invalid manifest row")
            if identities.setdefault(person, split) != split:
                raise ValueError(f"line {n}: identity shared across splits")
            file = (base / image).resolve()
            if not file.is_relative_to(base) or not file.is_file():
                raise ValueError(f"line {n}: image must exist under manifest directory")
            digest = hashlib.sha256(file.read_bytes()).digest()
            if row.get("sha256") and digest.hex() != row["sha256"]:
                raise ValueError(f"line {n}: image changed after capture")
            if digest in seen:
                raise ValueError(f"line {n}: duplicate image")
            seen.add(digest)
            result.append((split, person, session, role, file))
    if not result:
        raise ValueError("empty manifest")
    return result


def unit(vector):
    norm = np.linalg.norm(vector)
    if not np.isfinite(norm) or not norm:
        raise ValueError("invalid embedding")
    return vector / norm


def extract(path, model, quality, reference):
    img = cv2.imdecode(np.frombuffer(path.read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("invalid image")
    faces = model.get(img)
    if not faces:
        return "no_face", None
    if len(faces) != 1:
        raise ValueError("expected only one subject in each image")
    face = faces[0]
    error = quality(img, face.bbox)
    if error:
        return error[0], None
    if reference and face.det_score < .9:
        raise ValueError("reference detection confidence below 0.9")
    return "scored", np.asarray(face.embedding, dtype=np.float32)


def generate(records, model, quality):
    trials = []
    for split in ("calibration", "evaluation"):
        samples = [r[1:] for r in records if r[0] == split]
        if not samples:
            continue
        subjects = sorted({r[0] for r in samples})
        if len(subjects) < 2:
            raise ValueError(f"{split}: at least two subjects required")
        templates = {}
        for subject in subjects:
            refs = [(s, p) for who, s, role, p in samples if who == subject and role == "reference"]
            probes = {s for who, s, role, p in samples if who == subject and role == "probe"}
            sessions = {s for s, p in refs}
            if not 1 <= len(refs) <= 5 or len(sessions) != 1 or not probes or sessions & probes:
                raise ValueError("need 1-5 references from one session and probes from other sessions")
            vectors = []
            for _, path in refs:
                status, vector = extract(path, model, quality, True)
                if vector is None:
                    raise ValueError(f"reference rejected: {status}")
                vectors.append(vector)
            templates[subject] = (refs[0][0], unit(np.mean(vectors, axis=0)))
        for who, session, role, path in samples:
            if role != "probe":
                continue
            start = perf_counter()
            status, vector = extract(path, model, quality, False)
            if vector is not None:
                vector = unit(vector)
            extraction_ms = (perf_counter() - start) * 1000
            for ref, (ref_session, template) in templates.items():
                start = perf_counter()
                distance = "" if vector is None else float(np.clip(1.0 - float(vector @ template), 0, 2))
                latency = extraction_ms + (perf_counter() - start) * 1000
                trials.append((len(trials)+1, split, ref, who, ref_session, session, status, distance, latency))
    return trials


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--consent-confirmed", action="store_true", required=True)
    args = parser.parse_args()
    try:
        records = load_manifest(args.manifest)
        sys.path.insert(0, str(ROOT / "FaceID-Backend"))
        from ai_service import insightface_run as core
        core.load_ai_model()
        trials = generate(records, core.app_ai, core.quality_error)
        with args.output.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(FIELDS)
            writer.writerows(trials)
    except (OSError, ValueError, cv2.error) as exc:
        parser.error(str(exc))
    print(f"Exported {len(trials)} comparisons")


if __name__ == "__main__":
    main()
