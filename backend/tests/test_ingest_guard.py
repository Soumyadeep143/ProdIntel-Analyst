"""While the embedding model is resident, a large ingest is refused with a reason."""

from app.limits import ingest_memory_guard


def test_no_guard_when_the_model_is_not_resident():
    assert ingest_memory_guard(50 * 1024 * 1024, embedding_backend="hashed", limit_mb=2) is None


def test_a_large_ingest_is_refused_with_a_reason_while_the_model_is_loaded():
    message = ingest_memory_guard(5 * 1024 * 1024, embedding_backend="bge", limit_mb=2)
    assert message is not None
    assert "embedding model" in message
    assert "503" in message


def test_a_small_ingest_is_still_allowed_while_the_model_is_loaded():
    assert ingest_memory_guard(1024 * 1024, embedding_backend="bge", limit_mb=2) is None


def test_a_zero_limit_disables_the_guard():
    assert ingest_memory_guard(99 * 1024 * 1024, embedding_backend="bge", limit_mb=0) is None
