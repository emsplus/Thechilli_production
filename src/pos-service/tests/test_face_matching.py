"""Face embedding math (app/services/face_matching.py), ported from EMS, and its encryption-at-rest. No ArcFace model
needed -- pure vector math and the secretbox round-trip."""
import os

os.environ.setdefault("ENV", "development")

import math

from app.services.face_matching import (
    average_embeddings,
    cosine_similarity,
    deserialize_embedding,
    is_match,
    serialize_embedding,
)


def _unit(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v]


def test_cosine_similarity_identical_vectors_is_one():
    v = _unit([0.3, 0.4, 0.5, 0.1])
    assert abs(cosine_similarity(v, v) - 1.0) < 1e-9


def test_cosine_similarity_orthogonal_vectors_is_zero():
    assert abs(cosine_similarity([1.0, 0.0], [0.0, 1.0])) < 1e-9


def test_cosine_similarity_opposite_vectors_is_minus_one():
    v = _unit([1.0, 2.0, 3.0])
    assert abs(cosine_similarity(v, [-x for x in v]) + 1.0) < 1e-9


def test_cosine_similarity_zero_vector_is_zero_not_a_crash():
    assert cosine_similarity([0.0, 0.0], [1.0, 1.0]) == 0.0


def test_average_embeddings_collapses_several_angles_to_a_unit_vector():
    front, left, right = _unit([1, 0.1, 0.2]), _unit([0.9, 0.3, 0.1]), _unit([0.95, -0.2, 0.15])
    avg = average_embeddings([front, left, right])
    norm = math.sqrt(sum(x * x for x in avg))
    assert abs(norm - 1.0) < 1e-9
    # closer to all three inputs than to an unrelated vector
    unrelated = _unit([-1, 0.5, -0.3])
    assert cosine_similarity(avg, front) > cosine_similarity(avg, unrelated)


def test_is_match_uses_the_configured_threshold(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "face_match_similarity_threshold", 0.5)
    same = _unit([1, 0, 0])
    ok, sim = is_match(same, same)
    assert ok and sim > 0.99
    ok2, sim2 = is_match(same, [0, 1, 0])
    assert not ok2 and sim2 < 0.5


def test_embedding_round_trips_through_encryption_and_is_not_the_plain_json():
    embedding = _unit([0.12, -0.34, 0.56, 0.78, -0.9])
    token = serialize_embedding(embedding)
    assert "0.12" not in token and "-0.34" not in token  # encrypted, not plain JSON
    back = deserialize_embedding(token)
    assert all(abs(a - b) < 1e-12 for a, b in zip(embedding, back))
