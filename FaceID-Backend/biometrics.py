"""No plaintext gallery cache. Use the exact enrollment codec on both servers."""
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "FaceID-Administration"))
from biometric_keys import KeyRing


def nearest(probes, gallery, version):
    if not probes or not gallery:
        return {}
    keys = KeyRing()
    if any(row[3] != version for row in gallery):
        raise ValueError("Incompatible template")
    vectors = np.stack([keys.open(row[2]) for row in gallery]).astype(float)
    probes = np.stack([keys.validate(p) for p in probes]).astype(float)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    probes /= np.linalg.norm(probes, axis=1, keepdims=True)
    distances = np.clip(1 - probes @ vectors.T, 0, 2)
    matches = {}
    for i, row in enumerate(distances, 1):
        j = int(row.argmin())
        # Never break a numerical tie by database order.
        tied = np.count_nonzero(np.isclose(row, row[j], rtol=0, atol=1e-12)) > 1
        identity = (None, None) if tied else gallery[j][:2]
        matches[i] = (*identity, float(row[j]))
    return matches
