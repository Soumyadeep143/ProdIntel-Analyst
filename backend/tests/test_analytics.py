def test_stats_shape(client, fake_llm):
    client.post("/api/query", json={"question": "What do customers say about billing clarity?"})
    stats = client.get("/api/stats").json()
    for key in ("documents", "chunks", "queries", "queries_per_day", "source_types",
                "average_latency_ms", "top_cited_documents", "recent_queries"):
        assert key in stats
    assert stats["documents"] >= 20
    assert isinstance(stats["queries_per_day"], list)


def test_eval_harness_meets_retrieval_baseline(client):
    result = client.post("/api/evals/run").json()
    assert result["cases"] == 5
    assert result["mean_recall"] >= 0.5
    assert result["mrr"] >= 0.5


def test_memory_roundtrip(client):
    client.post("/api/memory", json={"session_id": "sess-mem", "type": "insight", "content": {"note": "renewal risk"}})
    memories = client.get("/api/memory/sess-mem").json()["items"]
    assert memories and memories[0]["content"]["note"] == "renewal risk"
