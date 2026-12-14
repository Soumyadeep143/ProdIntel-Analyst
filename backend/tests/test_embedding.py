"""The embedder is a setting, and the state has to be visible rather than inferred."""

import pytest

from app.embedding import BgeEmbedder, HashedEmbedder, build_embedder, embedding_status


def test_the_shipped_embedder_is_dependency_free_and_fixed_dimension():
    embedder = HashedEmbedder()
    vector = embedder.embed("invoice totals disagree with the usage page")
    assert embedder.dim == 256
    assert len(vector) == 256
    assert any(vector)


def test_an_unknown_backend_is_refused_rather_than_silently_defaulted():
    with pytest.raises(ValueError):
        build_embedder("magic")
    assert isinstance(build_embedder("hashed"), HashedEmbedder)
    assert isinstance(build_embedder("bge"), BgeEmbedder)


def test_status_reports_what_is_used_and_whether_the_alternative_is_installed(client):
    body = client.get("/api/system/info").json()
    embedding = body["embedding"]
    assert embedding["backend"] == "hashed-tokens"
    assert embedding["dim"] == 256
    assert embedding["bge"]["model"] == "BAAI/bge-small-en-v1.5"
    assert embedding["bge"]["dim"] == 384
    assert isinstance(embedding["bge"]["installed"], bool)
    assert embedding["bge"]["measured"]["vector_only_recall_k4"] == 0.93
    assert "not a production figure" in embedding["bge"]["measured"]["note"]


def test_asking_for_bge_without_the_dependency_fails_loudly():
    embedder = BgeEmbedder()
    if BgeEmbedder.available():
        pytest.skip("fastembed is installed here; the failure path cannot be exercised")
    with pytest.raises(Exception):
        embedder.embed("anything")
