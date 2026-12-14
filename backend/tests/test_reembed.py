"""The re-embed writes to a second column, and reads only move when it is complete."""

from array import array
import hashlib

from app.embedding import HashedEmbedder


class FakeEmbedder:
    """Deterministic 384-dimension stand-in, so the migration can be tested without a model."""

    name = "fake-384"
    dim = 384

    def embed(self, text: str) -> array:
        digest = hashlib.blake2b((text or "").encode("utf-8"), digest_size=64).digest()
        values = [((byte / 255.0) - 0.5) for byte in digest] * 6
        values = values[:384]
        norm = sum(value * value for value in values) ** 0.5 or 1.0
        return array("f", [value / norm for value in values])


def test_a_dry_run_reports_the_counts_and_writes_nothing(client):
    store = client.app.state.store
    before = store.embedding_state()
    result = store.reembed_chunks(FakeEmbedder(), dry_run=True)
    assert result["dry_run"] is True
    assert result["would_embed"] == before["chunks"]
    assert result["dim"] == 384
    after = store.embedding_state()
    assert after["migrated"] == before["migrated"]
    assert after["complete"] is False


def test_a_write_migrates_every_chunk_and_reads_move_to_the_new_column(client):
    store = client.app.state.store
    store.set_embedder(HashedEmbedder())
    assert store.vector_search("invoice usage", limit=3)

    result = store.reembed_chunks(FakeEmbedder(), dry_run=False)
    assert result["embedded"] == result["chunks"]
    state = store.embedding_state()
    assert state["complete"] is True
    assert state["migrated"] == state["chunks"]
    assert state["backend"] == "fake-384"

    store.set_embedder(FakeEmbedder())
    hits = store.vector_search("invoice usage", limit=3)
    assert hits
    assert all(-1.0 - 1e-6 <= hit["score"] <= 1.0 + 1e-6 for hit in hits)


def test_a_half_migrated_store_falls_back_rather_than_mixing_vectors(client):
    store = client.app.state.store
    store.reembed_chunks(FakeEmbedder(), dry_run=False)
    with store.conn() as c:
        row = c.execute("SELECT id FROM chunks LIMIT 1").fetchone()
        c.execute("UPDATE chunks SET vec_v2 = NULL WHERE id = ?", (row["id"],))
    state = store.embedding_state()
    assert state["complete"] is False
    assert state["migrated"] == state["chunks"] - 1

    store.set_embedder(HashedEmbedder())
    assert store.vector_search("invoice usage", limit=3)
