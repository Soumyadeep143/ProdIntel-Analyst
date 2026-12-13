"""Multi-stage research pipeline.

Five stages, each a real model call, with the job's stage written to storage as
it advances so the UI polls actual progress instead of animating a timer.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Optional

from app.llm import LLMError, llm
from app.retrieval import Retriever, context_block

MAX_EVIDENCE = 6


def _extract_json_array(text: str) -> Optional[list[str]]:
    text = (text or "").strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    match = re.search(r"\[(?:[^\[\]]|\n)*\]", text, re.DOTALL)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if isinstance(parsed, list):
        return [str(item).strip() for item in parsed if str(item).strip()][:4]
    return None


def plan_queries(question: str, memory_block: str = "") -> list[str]:
    prompt = (
        "You break a product-intelligence question into 2-3 short search queries.\n"
        "Answer with a raw JSON array of strings only, no prose.\n\n"
        f"Question: {question}\n{memory_block}"
    )
    try:
        result = llm.complete([{"role": "user", "content": prompt}], max_tokens=300, temperature=0.0)
    except LLMError:
        return [question]
    return _extract_json_array(result["text"]) or [question]


def retrieve(question: str, retriever: Retriever, session_id: Optional[str]) -> list[dict]:
    queries = plan_queries(question)
    collected: dict[str, dict] = {}
    for query in queries:
        for citation in retriever.search(query, top_k=3, session_id=session_id):
            collected.setdefault(citation["id"], citation)
    if not collected:
        for citation in retriever.search(question, top_k=MAX_EVIDENCE, session_id=session_id):
            collected.setdefault(citation["id"], citation)
    evidence = list(collected.values())[:MAX_EVIDENCE]
    if len(evidence) < 3:
        evidence = retriever.expand_with_links(evidence, limit=MAX_EVIDENCE - len(evidence))
    return evidence


def analyse(question: str, evidence: list[dict], memory_block: str) -> str:
    prompt = (
        "You are the analysis stage of a product intelligence system. Using only the evidence "
        "below, identify recurring themes, quantify them where the evidence gives numbers, and "
        "name the affected customers or areas. Cite document ids in square brackets.\n\n"
        f"Question: {question}\n{memory_block}\n\nEvidence:\n{context_block(evidence)}"
    )
    return llm.complete([{"role": "user", "content": prompt}], max_tokens=900, temperature=0.0)["text"]


def validate(question: str, draft: str, evidence: list[dict]) -> str:
    prompt = (
        "Check the draft against the evidence. Remove any claim the evidence does not support, "
        "correct wrong numbers, and keep the citations that survive. Return the corrected draft "
        "only.\n\n"
        f"Question: {question}\n\nDraft:\n{draft}\n\nEvidence:\n{context_block(evidence)}"
    )
    return llm.complete([{"role": "user", "content": prompt}], max_tokens=900, temperature=0.0)["text"]


def write_report(question: str, validated: str, evidence: list[dict]) -> str:
    sources = "\n".join(f"- [{item['id']}] {item['title']} ({item['source_type']})" for item in evidence)
    prompt = (
        "Write a product-intelligence brief in markdown with these sections exactly:\n"
        "# Executive summary\n# Evidence\n# Risks and opportunities\n# Recommended actions\n# Sources\n"
        "Keep every claim tied to a document id in square brackets. No invented figures.\n\n"
        f"Question: {question}\n\nValidated findings:\n{validated}\n\nAvailable sources:\n{sources}"
    )
    return llm.complete([{"role": "user", "content": prompt}], max_tokens=1600, temperature=0.2)["text"]


def run_research(
    question: str,
    retriever: Retriever,
    session_id: Optional[str],
    memory_block: str,
    on_stage: Callable[[str, str], None],
) -> dict:
    on_stage("planning", "Breaking the question into search queries")
    evidence = retrieve(question, retriever, session_id)
    if not evidence:
        return {"status": "no_evidence", "report": None, "evidence": [],
                "message": "No documents in the knowledge base match this question."}

    on_stage("analysis", f"Analysing {len(evidence)} documents")
    draft = analyse(question, evidence, memory_block)

    on_stage("validation", "Checking every claim against the evidence")
    validated = validate(question, draft, evidence)

    on_stage("writing", "Composing the brief")
    report = write_report(question, validated, evidence)

    return {"status": "ok", "report": report, "evidence": evidence, "message": None}
