"""ArcFace detection + recognition, ported from the EMS codebase's app/services/face_arcface.py (unchanged logic; only
the HTTPException style follows this codebase's plain-integer-status convention).

Loads insightface's buffalo_l pack (detection + recognition only, not the landmark/age/gender models matching never
uses) lazily, once per process -- the first call after a deploy downloads ~280MB and takes a couple of seconds, so
app/main.py warms it up in a background thread at startup when FACE_ENABLED is on."""
import base64
import logging
import os
import threading
import time

import cv2
import numpy as np
from fastapi import HTTPException
from insightface.app import FaceAnalysis

from app.core.config import settings

log = logging.getLogger("pos.face")

_app: FaceAnalysis | None = None
_lock = threading.Lock()


def _cpu_count() -> int:
    try:
        return len(os.sched_getaffinity(0))
    except AttributeError:  # macOS
        return os.cpu_count() or 1


# At most this many face checks run at once; the rest wait their turn.
_slots = threading.BoundedSemaphore(settings.face_parallel_checks or _cpu_count())


def session_options():
    """Each check on its own thread(s): ONNX Runtime's default (every core for every run) turns a crowd of simultaneous
    check-ins into one long fight over the CPU."""
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = settings.face_threads_per_check
    opts.inter_op_num_threads = 1
    return opts


def _own_session(model) -> None:
    import onnxruntime as ort

    model.session = ort.InferenceSession(model.model_file, sess_options=session_options(), providers=["CPUExecutionProvider"])


def _get_app() -> FaceAnalysis:
    global _app
    if _app is None:
        with _lock:
            if _app is None:
                started = time.perf_counter()
                app = FaceAnalysis(name="buffalo_l", providers=["CPUExecutionProvider"], allowed_modules=["detection", "recognition"])
                app.prepare(ctx_id=-1, det_size=(settings.face_detection_size, settings.face_detection_size))
                for model in app.models.values():
                    _own_session(model)
                _app = app
                log.info("ArcFace models loaded in %.0f ms", (time.perf_counter() - started) * 1000)
    return _app


def is_loaded() -> bool:
    return _app is not None


def warm_up() -> None:
    """Loads the models and runs one detection on a blank frame, so the ONNX sessions are initialised before anyone
    checks in. Safe to call from a background thread; a failure is logged and the first real request loads them."""
    started = time.perf_counter()
    try:
        app = _get_app()
        app.get(np.zeros((480, 640, 3), dtype=np.uint8))
        _get_pose_model()
        from app.services.face_antispoof import warm_up as antispoof_warm_up

        antispoof_warm_up()
        log.info("ArcFace warm-up done in %.0f ms", (time.perf_counter() - started) * 1000)
    except Exception:  # noqa: BLE001 -- warm-up is an optimisation only
        log.exception("ArcFace warm-up failed; models will load on the first face request")


def _decode_photo(photo_base64: str) -> np.ndarray:
    if "," in photo_base64:
        photo_base64 = photo_base64.split(",", 1)[1]
    try:
        raw = base64.b64decode(photo_base64)
    except (ValueError, TypeError):
        raw = b""
    array = np.frombuffer(raw, dtype=np.uint8)
    img = cv2.imdecode(array, cv2.IMREAD_COLOR) if array.size else None
    if img is None:
        raise HTTPException(400, "Could not read the captured photo")
    return img


def extract_embedding(photo_base64: str, timings: dict | None = None) -> list[float]:
    """Runs ArcFace detection + recognition on a captured frame and returns a 512-d, L2-normed embedding for the
    largest face found. Raises a 400 if no face is detected."""
    t0 = time.perf_counter()
    img = _decode_photo(photo_base64)
    t1 = time.perf_counter()
    app = _get_app()
    with _slots:
        t2 = time.perf_counter()
        faces = app.get(img)
        t3 = time.perf_counter()
    if timings is not None:
        timings.update(decode_ms=(t1 - t0) * 1000, load_ms=(t2 - t1) * 1000, detect_ms=(t3 - t2) * 1000, width=img.shape[1], height=img.shape[0])
    log.debug("arcface decode=%.0fms load=%.0fms detect=%.0fms size=%dx%d faces=%d", (t1 - t0) * 1000, (t2 - t1) * 1000, (t3 - t2) * 1000, img.shape[1], img.shape[0], len(faces))
    if not faces:
        raise HTTPException(400, "No face detected in the photo. Please try again with better lighting.")
    largest = max(faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))
    return largest.normed_embedding.tolist()


# ── Head pose, for the server-side liveness check ───────────────────────────────────────────────────────────────────
#
# buffalo_l ships a 3D landmark model (1k3d68) that estimates head pose -- pitch, yaw, roll in degrees. It is loaded on
# its own and run only on liveness frames. Yaw sign is in image terms: negative is the face turned toward the left edge
# of the (un-mirrored) frame, positive toward the right -- so a person turning to their own left reads positive.

_pose_model = None


def _get_pose_model():
    global _pose_model
    if _pose_model is None:
        from insightface.model_zoo import get_model

        path = os.path.join(os.path.expanduser("~/.insightface/models"), "buffalo_l", "1k3d68.onnx")
        if not os.path.exists(path):
            _get_app()  # downloads buffalo_l, which includes the pose model (outside _lock)
        with _lock:
            if _pose_model is None:
                model = get_model(path, providers=["CPUExecutionProvider"])
                model.prepare(ctx_id=-1)
                _own_session(model)
                _pose_model = model
    return _pose_model


class FaceSample:
    """One analysed frame: the largest face's embedding and head yaw (degrees)."""

    def __init__(self, embedding: list[float], yaw: float, faces: int, real: float | None = None):
        self.embedding = embedding
        self.yaw = yaw
        self.faces = faces
        self.real = real  # passive liveness (app/services/face_antispoof.py): 0-1, None when not measured


def analyze_face(photo_base64: str) -> FaceSample:
    """Embedding + head pose for the largest face in a frame; 400 when there is none."""
    from app.services.face_antispoof import real_score

    img = _decode_photo(photo_base64)
    app, pose_model = _get_app(), _get_pose_model()
    with _slots:
        faces = app.get(img)
        if not faces:
            raise HTTPException(400, "No face detected in the photo. Please try again with better lighting.")
        largest = max(faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))
        pose_model.get(img, largest)
        real = real_score(img, largest.bbox)
    return FaceSample(largest.normed_embedding.tolist(), float(largest.pose[1]), len(faces), real)
