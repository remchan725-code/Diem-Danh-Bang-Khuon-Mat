"""Experimental, single-worker active head movement check for online scans."""
import math
import os
import secrets
from time import monotonic
from threading import Lock


def pad_threshold():
    value = float(os.getenv("FACE_PAD_THRESHOLD", "0.5"))
    if not 0 < value < 1:
        raise ValueError("FACE_PAD_THRESHOLD must be between 0 and 1")
    return value


def passes_pad(score, threshold):
    if type(score) not in (int, float) or not 0 <= score <= 1:
        raise RuntimeError("AI Core không trả về điểm chống giả mạo hợp lệ.")
    return score >= threshold


class HeadChallenge:
    def __init__(self):
        self.pending = {}
        self.lock = Lock()

    def reset(self, key):
        with self.lock:
            self.pending.pop(key, None)

    def check(self, key, student, offset, frame_id):
        """Return a prompt until all steps pass. Consume the challenge on success."""
        with self.lock:
            now = monotonic()
            for k in list(self.pending):
                if now - self.pending[k][1] > 20:
                    del self.pending[k]
            if type(offset) not in (float, int) or not math.isfinite(offset) or abs(offset) > 1:
                self.pending.pop(key, None)
                return "Chưa đo được hướng mặt. Đứng gần hơn và nhìn thẳng."
            state = self.pending.get(key)
            if not state or state[0] != student:
                self.pending.pop(key, None)
                if abs(offset) > 0.10:
                    return "Nhìn thẳng vào camera để bắt đầu."
                side = secrets.choice((-1, 1))
                steps = [side, -side, 0]
                self.pending[key] = (student, now, now, steps, {frame_id})
            else:
                _, start, last, steps, seen = state
                target = steps[0]
                reached = target * offset >= 0.20 if target else abs(offset) <= 0.10
                if reached and now - last >= 0.4 and frame_id not in seen:
                    seen.add(frame_id)
                    steps.pop(0)
                    if not steps:
                        del self.pending[key]
                        return None
                    self.pending[key] = (student, start, now, steps, seen)
            return {-1: "Quay nhẹ về bên trái khung hình và giữ yên.",
                    1: "Quay nhẹ về bên phải khung hình và giữ yên.",
                    0: "Nhìn thẳng lại vào camera và giữ yên."}[steps[0]]
