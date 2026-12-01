"""Pure embedding math, ported from the EMS codebase's app/services/face_matching.py unchanged except for the
encryption: this uses app.core.secretbox (the same Fernet key as TOTP secrets, MFA_ENCRYPTION_KEY) instead of a
dedicated face key, so there is one less secret to configure."""
import json
import math

from app.core import secretbox
from app.core.config import settings


def average_embeddings(embeddings: list[list[float]]) -> list[float]:
    """Averages several unit-normed ArcFace embeddings and re-normalizes the result, so multiple angles of the same
    enrolment collapse to a single unit vector for cosine comparison."""
    dims = len(embeddings[0])
    sums = [0.0] * dims
    for emb in embeddings:
        for i, val in enumerate(emb):
            sums[i] += val
    mean = [s / len(embeddings) for s in sums]
    norm = math.sqrt(sum(x * x for x in mean))
    if norm == 0:
        return mean
    return [x / norm for x in mean]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def is_match(a: list[float], b: list[float]) -> tuple[bool, float]:
    similarity = cosine_similarity(a, b)
    return similarity >= settings.face_match_similarity_threshold, similarity


def serialize_embedding(embedding: list[float]) -> str:
    """Encrypted at rest: the embedding is biometric data, and a database dump or backup should not hand it over in
    the clear."""
    return secretbox.encrypt(json.dumps(embedding))


def deserialize_embedding(raw: str) -> list[float]:
    return json.loads(secretbox.decrypt(raw))
