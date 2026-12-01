"""Passive liveness, ported verbatim (logic unchanged) from the EMS codebase's app/services/face_antispoof.py.

Is the face in this one frame a real person in front of the camera, or a photo -- printed, or shown on a phone or
laptop screen? Two small MiniFASNet models (app/ml/antispoof), each looking at the face cropped at its own scale,
averaged: the probability that the face is real. A few milliseconds per frame on CPU.

It lets an ordinary check-in be one look at the camera (app/services/face_liveness.py). It is not proof on its own -- a
good enough screen can fool it sometimes -- so a doubtful score never passes: it asks for the head-turn check instead,
and a clear spoof is refused. If the models can't load, `real_score` returns None and every check asks for the head turn.
"""
import logging
import os
import threading

import cv2
import numpy as np

log = logging.getLogger("pos.face")

_DIR = os.path.join(os.path.dirname(__file__), "..", "ml", "antispoof")
_MODELS = ((2.7, "minifasnet_v2_2.7.onnx"), (4.0, "minifasnet_v1se_4.0.onnx"))
REAL = 1  # index of "real" in the models' output

_sessions: list | None = None
_failed = False
_lock = threading.Lock()


def _load() -> list | None:
    global _sessions, _failed
    if _sessions is None and not _failed:
        with _lock:
            if _sessions is None and not _failed:
                try:
                    import onnxruntime as ort

                    from app.services.face_arcface import session_options

                    _sessions = [
                        (scale, ort.InferenceSession(os.path.join(_DIR, name), sess_options=session_options(), providers=["CPUExecutionProvider"]))
                        for scale, name in _MODELS
                    ]
                except Exception:  # noqa: BLE001 -- without it every check asks for the head turn
                    log.exception("Anti-spoofing models failed to load; quick face checks are off")
                    _failed = True
    return _sessions


def _crop(img: np.ndarray, bbox, scale: float) -> np.ndarray:
    """The face box widened `scale` times around its centre, kept inside the frame, as 80x80."""
    h, w = img.shape[:2]
    x1, y1, x2, y2 = (float(v) for v in bbox)
    bw, bh = max(x2 - x1, 1.0), max(y2 - y1, 1.0)
    scale = min((h - 1) / bh, (w - 1) / bw, scale)
    nw, nh = bw * scale, bh * scale
    cx, cy = x1 + bw / 2, y1 + bh / 2
    left, top, right, bottom = cx - nw / 2, cy - nh / 2, cx + nw / 2, cy + nh / 2
    if left < 0:
        right, left = right - left, 0
    if top < 0:
        bottom, top = bottom - top, 0
    if right > w - 1:
        left, right = left - (right - w + 1), w - 1
    if bottom > h - 1:
        top, bottom = top - (bottom - h + 1), h - 1
    patch = img[int(top) : int(bottom) + 1, int(left) : int(right) + 1]
    return cv2.resize(patch, (80, 80))


def real_score(img: np.ndarray, bbox) -> float | None:
    """0-1, how sure the models are that this face is live. None when they aren't available."""
    sessions = _load()
    if not sessions:
        return None
    try:
        total = 0.0
        for scale, sess in sessions:
            x = _crop(img, bbox, scale).transpose(2, 0, 1)[None].astype(np.float32)
            total += float(sess.run(None, {"input": x})[0][0][REAL])
        return total / len(sessions)
    except Exception:  # noqa: BLE001
        log.exception("Anti-spoofing check failed on a frame")
        return None


def warm_up() -> None:
    real_score(np.zeros((480, 640, 3), dtype=np.uint8), (200, 120, 440, 360))
