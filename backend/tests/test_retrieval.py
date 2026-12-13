from app.store import chunk_text, tokenize


def test_retrieval_finds_the_linked_documents(client):
    retriever = client.app.state.retriever
    hits = retriever.search("search timeout on large workspaces query planner", top_k=4)
    ids = [hit["id"] for hit in hits]
    assert "SUP-1042" in ids or "GH-318" in ids
    assert hits[0]["snippet"]


def test_retrieval_respects_source_type_filter(client):
    retriever = client.app.state.retriever
    hits = retriever.search("billing invoice usage page", top_k=4, source_type="prd")
    assert hits
    assert all(hit["source_type"] == "prd" for hit in hits)


def test_retrieval_uploaded_only_filter(client, fake_llm):
    import io
    client.post("/api/documents/upload",
                files={"file": ("only.txt", io.BytesIO(b"Unique marker zanzibarium appears only in this upload."), "text/plain")},
                params={"session_id": "sess-only"})
    retriever = client.app.state.retriever
    hits = retriever.search("zanzibarium", top_k=4, uploaded_only=True)
    assert hits and hits[0]["dataset"] == "upload"


def test_chunking_overlaps_and_respects_bounds():
    text = "Sentence one about exports. " * 120
    chunks = chunk_text(text, size=300, overlap=60)
    assert len(chunks) > 1
    assert all(len(piece) <= 340 for piece, _, _ in chunks)
    assert chunks[1][1] < chunks[0][2]


def test_tokenizer_drops_stopwords():
    assert tokenize("What are the top complaints?") == ["top", "complaints"]
