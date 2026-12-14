"""ProdIntel Analyst API.

A FastAPI service over a single SQLite knowledge base: ingest documents, ask
grounded questions, run a multi-stage research pipeline, and read the activity
and health of the system.
"""
from __future__ import annotations

import io
import json
import logging
import os
import platform
import re
import threading
import time
import uuid
import zipfile
import xml.etree.ElementTree as ET
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Optional

from app.sharing import (Report, Requester, ShareGrant, decide, grant_from_row, hash_token,
                         mint_token, parse_stamp, policy_from_settings)
from app.compare import compare_documents, compare_versions
from app.conflicts import find_conflicts
from app.extract import SYSTEM_PROMPT, build_prompt, parse_items
from app.coverage import coverage_report
from app.embedding import build_embedder, embedding_status
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from app import __version__, ingest_queue
from app.agents import run_research
from app.config import settings
from app.limits import RequestLimitsMiddleware, describe_limits, ingest_memory_guard
from app.evals import compare_strategies, run_evaluation
from app.llm import LLMError, llm
from app.retrieval import STRATEGIES, Retriever, context_block
from app.sample_data import SAMPLE_VERSION, sample_documents
from app.store import content_sha, utc_now

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("prodintel")

ALLOWED_EXTENSIONS = {"txt", "md", "json", "csv", "docx", "pdf"}
STARTED_AT = time.time()

# Models sometimes emit full-width brackets or non-breaking hyphens around
# document ids, which would break the citation chips in the UI.
_DASH_BETWEEN_WORDS = re.compile(r"(?<=[A-Za-z0-9])[\u2010\u2011\u2012\u2013](?=[A-Za-z0-9])")


_PADDED_BRACKET = re.compile(r"\[\s*([A-Za-z][\w.\-]*\d[\w.\-]*)\s*\]")


def normalize_citations(text: str) -> str:
    """Repair the citation shapes models actually produce: full-width brackets,
    non-breaking hyphens inside ids, and padding like ``[ SUP-1042 ]``."""
    if not text:
        return text
    text = re.sub(r"\u3010(.*?)\u3011", r"[\1]", text)
    text = _PADDED_BRACKET.sub(r"[\1]", text)
    return _DASH_BETWEEN_WORDS.sub("-", text)


# --------------------------------------------------------------------- models
class DocumentIn(BaseModel):
    id: Optional[str] = None
    source_type: str = Field(default="document", max_length=64)
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1)
    author: str = Field(default="", max_length=160)
    created_at: Optional[str] = None
    tags: list[str] = Field(default_factory=list)
    related_ids: list[str] = Field(default_factory=list)


class IngestRequest(BaseModel):
    mode: Literal["documents", "sample"] = "documents"
    documents: list[DocumentIn] = Field(default_factory=list)
    replace_sample: bool = False


class QueryRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    session_id: Optional[str] = Field(default=None, max_length=120)
    top_k: Optional[int] = Field(default=None, ge=1, le=12)
    uploaded_only: bool = False
    source_type: Optional[str] = Field(default=None, max_length=64)
    collection_ids: list[str] = Field(default_factory=list, max_length=20)
    since_days: Optional[int] = Field(default=None, ge=1, le=3650)
    author: Optional[str] = Field(default=None, max_length=200)
    tag: Optional[str] = Field(default=None, max_length=80)

    @field_validator("question")
    @classmethod
    def _strip(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Ask a question of at least 3 characters.")
        return cleaned


class ResearchRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    session_id: Optional[str] = Field(default=None, max_length=120)


class MemoryIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=120)
    type: str = Field(default="insight", max_length=40)
    content: Any


# ------------------------------------------------------------------ lifecycle
@asynccontextmanager
async def lifespan(app: FastAPI):
    # DATABASE_URL selects Postgres + pgvector; otherwise local SQLite. The
    # Postgres module is imported here so a SQLite-only deployment never needs
    # psycopg installed.
    from app.store_pg import build_store

    booted_at = utc_now()
    store = build_store(settings)
    app.state.store = store
    store.set_embedder(build_embedder(settings.embedding_backend))
    backend = getattr(store, "backend", "sqlite")
    logger.info("Storage backend: %s", backend)
    # Falling back to SQLite is legitimate locally and wrong on a deployed instance: the disk
    # there does not survive a restart, so the corpus would come back empty with no error
    # anywhere. Say it at boot, in the one line an operator reads first.
    if backend != "postgres":
        logger.warning(
            "Storage is NOT durable: no DATABASE_URL, so documents, vectors and history live on "
            "the local disk and will be lost on restart or redeploy. Set DATABASE_URL to a "
            "Postgres URL for a durable store."
        )
    # Jobs started before this process booted cannot still be running. Leaving them
    # as 'running' is what put six phantom uploads in the live activity list.
    try:
        closed = store.close_orphaned_ingest_jobs(booted_at)
        if closed:
            logger.info("Closed %s ingest job(s) orphaned by the previous process", closed)
    except Exception as exc:  # pragma: no cover - never block startup on housekeeping
        logger.warning("Could not close orphaned ingest jobs: %s", exc)
    app.state.retriever = Retriever(store, settings.retrieval_top_k)

    counts = store.counts()
    if settings.seed_on_startup and counts["documents"] == 0:
        started = time.perf_counter()
        job_id = store.create_ingest_job("sample-startup")
        seeded = 0
        chunks = 0
        errors: list[str] = []
        for document in sample_documents():
            try:
                result = store.upsert_document(document, dataset="sample")
                seeded += 1
                chunks += result["chunks"]
            except Exception as exc:  # pragma: no cover - defensive
                errors.append(f"{document.get('id')}: {exc}")
        store.finish_ingest_job(job_id, seeded, chunks, errors,
                                detail=f"Auto-seeded sample corpus {SAMPLE_VERSION} on startup")
        store.set_meta("sample_version", SAMPLE_VERSION)
        logger.info("Seeded %s sample documents (%s chunks) in %.2fs",
                    seeded, chunks, time.perf_counter() - started)
    else:
        logger.info("Knowledge base already holds %s documents; startup left it untouched",
                    counts["documents"])

    if llm.configured:
        try:
            model = llm.resolve_model()
            logger.info("Groq model resolved: %s", model)
        except LLMError as exc:
            logger.warning("Groq model resolution failed at startup: %s (%s)", exc.message, exc.code)
    else:
        logger.warning("GROQ_API_KEY is not set; answers will be reported as unavailable")

    yield


app = FastAPI(
    title="ProdIntel Analyst API",
    description=(
        "Grounded product-intelligence search over support tickets, GitHub issues, PRDs, "
        "release notes, meeting notes and customer research."
    ),
    version=__version__,
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

# Per-IP request windows plus an optional key in front of the model-calling
# endpoints. Both are configured from the environment; 0 turns a window off.
app.add_middleware(
    RequestLimitsMiddleware,
    general_limit=settings.rate_limit_per_minute,
    expensive_limit=settings.expensive_rate_limit_per_minute,
    api_key=settings.api_key,
    global_hourly_limit=settings.global_model_calls_per_hour,
)


def get_store():
    return app.state.store


def get_retriever() -> Retriever:
    return app.state.retriever


# ------------------------------------------------------------- error handling
@app.exception_handler(LLMError)
async def llm_error_handler(request: Request, exc: LLMError):
    return JSONResponse(status_code=exc.status_code, content={"error": exc.to_dict()})


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    first = exc.errors()[0] if exc.errors() else {}
    location = ".".join(str(part) for part in first.get("loc", [])[1:]) or "body"
    return JSONResponse(
        status_code=422,
        content={"error": {
            "code": "validation_error",
            "message": f"{location}: {first.get('msg', 'invalid input')}",
            "detail": exc.errors()[:5],
        }},
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):  # pragma: no cover
    logger.exception("Unhandled error on %s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={"error": {"code": "internal_error", "message": str(exc)}},
    )


# -------------------------------------------------------------------- health
@app.get("/health", tags=["Health"], summary="Liveness and readiness")
def health() -> dict:
    store = get_store()
    report = store.health()
    return {
        "status": "ok" if report.get("database") == "ok" else "degraded",
        "database": report.get("database"),
        "fts_index": report.get("fts_index"),
        "documents": store.counts()["documents"],
        "llm_configured": llm.configured,
        "version": __version__,
        "uptime_seconds": round(time.time() - STARTED_AT, 1),
    }


@app.get("/api/health", tags=["Health"], summary="Detailed system health")
def health_detailed(probe: bool = Query(default=False, description="Force a live Groq check")):
    store = get_store()
    storage = settings.storage_report()
    database = store.health()
    llm_report = llm.health(probe=probe)
    counts = store.counts()
    status = "ok"
    if database.get("database") != "ok" or llm_report.get("status") == "error":
        status = "degraded"
    if llm_report.get("status") == "not_configured":
        status = "degraded" if status == "ok" else status
    return {
        "status": status,
        "version": __version__,
        "uptime_seconds": round(time.time() - STARTED_AT, 1),
        "python": platform.python_version(),
        "database": database,
        "storage": storage,
        "llm": llm_report,
        "counts": counts,
        "sample_version": store.get_meta("sample_version"),
    }


@app.get("/api/system/info", tags=["Health"], summary="Build and configuration facts")
def system_info():
    return {
        "version": __version__,
        "python": platform.python_version(),
        "storage": settings.storage_report(),
        "backend": settings.backend,
        "retrieval": {
            "method": (
                "Postgres full-text (ts_rank_cd) fused with pgvector cosine term vectors"
                if settings.backend == "postgres"
                else "BM25 (SQLite FTS5) fused with hashed term vectors"
            ),
            "top_k": settings.retrieval_top_k,
            "chunk_size": settings.chunk_size,
            "chunk_overlap": settings.chunk_overlap,
        },
        "llm": {
            "provider": "Groq",
            "configured": llm.configured,
            "model_setting": settings.groq_model or None,
            "model_preference": settings.model_preference,
        },
        "limits": {
            "max_upload_mb": settings.max_upload_mb,
            "max_batch_documents": settings.max_batch_documents,
            "allowed_extensions": sorted(ALLOWED_EXTENSIONS),
            **describe_limits(
                settings.rate_limit_per_minute,
                settings.expensive_rate_limit_per_minute,
                bool(settings.api_key),
                settings.global_model_calls_per_hour,
            ),
        },
        "embedding": embedding_status(settings.embedding_backend),
        "sample_version": SAMPLE_VERSION,
    }


@app.get("/api/index/consistency", tags=["Health"], summary="Compare declared chunks with the chunk table")
def index_consistency():
    """A read-only integrity check: do the documents agree with the index?

    It compares what each document says it contributed with the rows actually in
    the chunk table, so a half-finished ingest or a partial delete shows up here
    instead of as a silently short answer.
    """
    store = get_store()
    counts = store.counts()
    listing = store.list_documents(limit=settings.max_batch_documents)
    items = listing.get("items", [])
    declared = sum(int(item.get("chunk_count") or 0) for item in items)
    indexed = int(counts.get("chunks") or 0)
    without_chunks = [item["id"] for item in items if not item.get("chunk_count")]
    return {
        "consistent": declared == indexed and not without_chunks,
        "documents": counts.get("documents"),
        "documents_inspected": len(items),
        "chunks_declared": declared,
        "chunks_indexed": indexed,
        "difference": indexed - declared,
        "documents_without_chunks": without_chunks,
        "checked_at": utc_now(),
    }


@app.get("/api/models", tags=["Health"], summary="Models the Groq key can use")
def models(refresh: bool = Query(default=False)):
    try:
        available = llm.list_models(force=refresh)
        resolved = llm.resolve_model(force=refresh)
        return {
            "resolved_model": resolved,
            "configured_model": settings.groq_model or None,
            "available": available,
            "chat_capable": [m for m in available if llm._is_chat_model(m)],
        }
    except LLMError as exc:
        raise exc


# --------------------------------------------------------------------- stats
@app.get("/api/stats", tags=["Analytics"], summary="Activity and knowledge-base analytics")
def stats(days: int = Query(default=14, ge=1, le=90)):
    return get_store().stats(days=days)


# ----------------------------------------------------------------- documents
@app.get("/api/documents", tags=["Documents"], summary="List documents")
def list_documents(
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    q: Optional[str] = Query(default=None, max_length=200),
    source_type: Optional[str] = Query(default=None, max_length=64),
    dataset: Optional[str] = Query(default=None, max_length=32),
    session_id: Optional[str] = Query(default=None, max_length=120),
    include_archived: bool = Query(default=False),
):
    return get_store().list_documents(
        limit=limit, offset=offset, search=q, source_type=source_type,
        dataset=dataset, session_id=session_id, include_archived=include_archived,
    )


@app.post("/api/documents/{doc_id}/archive", tags=["Documents"], summary="Archive or restore one document")
def archive_document(doc_id: str, archived: bool = Query(default=True)):
    """Move a document in or out of the archive.

    Archiving keeps the row and its chunks for audit but takes the document out of
    the default listing and out of retrieval, so it cannot be cited by accident.
    """
    store = get_store()
    existing = store.get_document(doc_id)
    if not existing:
        raise HTTPException(status_code=404, detail=f"No document with id {doc_id}.")
    target = "archived" if archived else "indexed"
    store.set_document_status(doc_id, target)
    refreshed = store.get_document(doc_id)
    return {"id": doc_id, "status": refreshed.get("status"), "version": refreshed.get("version")}


@app.post("/api/documents/{doc_id}/reindex", tags=["Documents"], summary="Re-chunk and re-index one document")
def reindex_document(doc_id: str):
    """Rebuild a document's chunks from its stored body.

    This is the recovery path for an index that drifted: it deletes the existing
    chunks and writes them again, bumps the document version, and reports what
    changed. It does not touch the body, so the evidence stays the same.
    """
    store = get_store()
    existing = store.get_document(doc_id)
    if not existing:
        raise HTTPException(status_code=404, detail=f"No document with id {doc_id}.")
    previous_version = int(existing.get("version") or 1)
    previous_chunks = int(existing.get("chunk_count") or 0)
    store.set_document_status(doc_id, "processing")
    try:
        result = store.upsert_document(existing, dataset=existing.get("dataset") or "upload",
                                       session_id=existing.get("session_id"))
    except Exception as exc:
        store.set_document_status(doc_id, "failed")
        raise HTTPException(status_code=500, detail=f"Re-index failed: {exc}") from exc
    refreshed = store.get_document(doc_id)
    return {
        "id": doc_id,
        "status": refreshed.get("status") if refreshed else "indexed",
        "version": int(refreshed.get("version") or previous_version + 1) if refreshed else previous_version + 1,
        "previous_version": previous_version,
        "chunks": result["chunks"],
        "previous_chunks": previous_chunks,
    }


@app.post("/api/documents/{doc_id}/share", tags=["Documents"],
          summary="Mint a share link for one document")
def share_document(doc_id: str, request: Request, payload: Optional[ShareRequest] = None):
    """A document link is the same mechanism as a report link: same table, same expiry,
    same revocation. Only the scope differs."""
    document = get_store().get_document(doc_id)
    if not document:
        raise HTTPException(status_code=404, detail=f"No such document: {doc_id}.")
    owner = document.get("session_id")
    if not owner:
        raise HTTPException(
            status_code=403,
            detail="This document was indexed without a session, so it has no owner to share it.",
        )
    if owner != _requester(request).session_id:
        logger.info("Share of document %s refused: not the owner", doc_id)
        raise HTTPException(status_code=403, detail=REPORT_REFUSAL["detail"])
    return _mint_link("document", doc_id, request, payload)


@app.get("/api/documents/{doc_id}/shares", tags=["Documents"],
         summary="List the live links for one document")
def list_document_shares(doc_id: str, request: Request):
    document = get_store().get_document(doc_id)
    if not document:
        raise HTTPException(status_code=404, detail=f"No such document: {doc_id}.")
    owner = document.get("session_id")
    if not owner or owner != _requester(request).session_id:
        raise HTTPException(status_code=403, detail=REPORT_REFUSAL["detail"])
    items = get_store().list_share_grants(scope="document", target_id=doc_id)
    now = datetime.now(timezone.utc)
    for item in items:
        expires = parse_stamp(item.get("expires_at"))
        item["active"] = bool(not item.get("revoked_at") and (expires is None or now < expires))
    return {"items": items, "count": len(items)}


@app.get("/api/shared/documents/{token}", tags=["Sharing"],
         summary="Read a document through its share link")
def read_shared_document(token: str):
    grant = get_store().find_share_grant_by_token_hash(hash_token(token))
    if not grant or grant.get("scope") != "document":
        raise HTTPException(status_code=404, detail=LINK_REFUSAL["detail"])
    link_grant = ShareGrant(
        mode="link",
        created_at=parse_stamp(grant.get("created_at")) or datetime.now(timezone.utc),
        expires_at=parse_stamp(grant.get("expires_at")),
        revoked_at=parse_stamp(grant.get("revoked_at")),
        token_hash=hash_token(token),
    )
    readable, reason = decide(Report(id=grant["target_id"], grants=(link_grant,)),
                              Requester(presented_token=token), policy_from_settings())
    if not readable:
        logger.info("Shared document %s refused: %s", grant["target_id"], reason)
        raise HTTPException(status_code=404, detail=LINK_REFUSAL["detail"])
    document = get_store().get_document(grant["target_id"], include_chunks=True)
    if not document:
        raise HTTPException(status_code=404, detail=LINK_REFUSAL["detail"])
    get_store().touch_share_grant(grant["id"])
    document.pop("session_id", None)
    document["shared"] = True
    return document


@app.delete("/api/shares/{grant_id}", tags=["Sharing"], summary="Revoke a share link")
def revoke_share(grant_id: str, request: Request):
    grant = get_store().get_share_grant(grant_id)
    if not grant:
        raise HTTPException(status_code=404, detail="No such share link.")
    if not grant.get("created_by_session") or grant["created_by_session"] != _requester(request).session_id:
        logger.info("Revocation of grant %s refused: not the owner", grant_id)
        raise HTTPException(status_code=403, detail=REPORT_REFUSAL["detail"])
    return {"revoked": get_store().revoke_share_grant(grant_id), "id": grant_id}


@app.get("/api/documents/{doc_id}", tags=["Documents"], summary="Read one document")
def get_document(doc_id: str):
    document = get_store().get_document(doc_id, include_chunks=True)
    if not document:
        raise HTTPException(status_code=404, detail=f"Document '{doc_id}' was not found.")
    document["related"] = get_store().related_documents(doc_id, limit=4)
    return document


@app.delete("/api/documents/{doc_id}", tags=["Documents"], summary="Delete a document")
def delete_document(doc_id: str):
    if not get_store().delete_document(doc_id):
        raise HTTPException(status_code=404, detail=f"Document '{doc_id}' was not found.")
    return {"deleted": doc_id}


def _extract_text(filename: str, content: bytes) -> tuple[str, str]:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported file type '.{ext or 'unknown'}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}.",
        )
    if ext in {"txt", "md"}:
        return content.decode("utf-8", errors="replace"), ext
    if ext == "csv":
        return content.decode("utf-8", errors="replace"), ext
    if ext == "json":
        try:
            data = json.loads(content.decode("utf-8", errors="replace"))
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=422, detail=f"That file is not valid JSON: {exc.msg}.") from exc
        if isinstance(data, list):
            parts = [json.dumps(item, ensure_ascii=False) for item in data]
            return "\n\n".join(parts), ext
        if isinstance(data, dict):
            for key in ("body", "text", "content", "description"):
                if isinstance(data.get(key), str):
                    return data[key], ext
            return json.dumps(data, indent=2, ensure_ascii=False), ext
        return str(data), ext
    if ext == "docx":
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                xml = archive.read("word/document.xml")
            root = ET.fromstring(xml)
            namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            paragraphs = []
            for paragraph in root.iter(f"{namespace}p"):
                text = "".join(node.text or "" for node in paragraph.iter(f"{namespace}t"))
                if text.strip():
                    paragraphs.append(text)
            return "\n".join(paragraphs), ext
        except (KeyError, zipfile.BadZipFile, ET.ParseError) as exc:
            raise HTTPException(status_code=422, detail=f"Could not read that .docx file: {exc}") from exc
    if ext == "pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:  # pragma: no cover
            raise HTTPException(status_code=503, detail="PDF support is not installed on the server.") from exc
        try:
            reader = PdfReader(io.BytesIO(content))
            pages = [(page.extract_text() or "") for page in reader.pages]
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Could not read that PDF: {exc}") from exc
        return "\n\n".join(page for page in pages if page.strip()), ext
    raise HTTPException(status_code=415, detail=f"Unsupported file type '.{ext}'.")


def _index_upload(store, doc_id: str, document: dict, session_id: Optional[str],
                  job_id: Optional[str] = None, filename: str = "") -> None:
    """Index a queued upload. Runs after the response has been sent."""
    store.set_document_status(doc_id, "processing")
    try:
        result = store.upsert_document(document, dataset="upload", session_id=session_id, bump_version=False)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("background indexing failed for %s: %s", doc_id, exc)
        store.set_document_status(doc_id, "failed")
        # A job that never closes leaves a "running" row in the activity list for ever,
        # which is what the first background-ingestion builds did.
        if job_id:
            store.finish_ingest_job(job_id, 0, 0, [str(exc)], detail=f"{filename} failed", status="failed")
        return
    if job_id:
        store.finish_ingest_job(job_id, 1, result.get("chunks", 0), [],
                                detail=f"{filename} ({len(document.get('body') or '')} characters)")


# ----------------------------------------------------------------- collections
class CollectionRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: Optional[str] = Field(default=None, max_length=400)
    document_ids: list[str] = Field(default_factory=list, max_length=500)


class SavedSearchRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    question: str = Field(min_length=3, max_length=1000)
    source_type: Optional[str] = Field(default=None, max_length=64)
    uploaded_only: bool = False
    collection_ids: list[str] = Field(default_factory=list, max_length=20)
    since_days: Optional[int] = Field(default=None, ge=1, le=3650)


@app.get("/api/saved-searches", tags=["Saved searches"], summary="List saved searches")
def list_saved_searches():
    return {"items": get_store().list_saved_searches()}


@app.post("/api/saved-searches", tags=["Saved searches"], summary="Save a search")
def create_saved_search(payload: SavedSearchRequest):
    return get_store().create_saved_search(
        payload.name.strip(), payload.question.strip(), payload.source_type,
        payload.uploaded_only, payload.collection_ids, payload.since_days,
    )


@app.delete("/api/saved-searches/{search_id}", tags=["Saved searches"], summary="Delete a saved search")
def delete_saved_search(search_id: str):
    if not get_store().delete_saved_search(search_id):
        raise HTTPException(status_code=404, detail="No such saved search.")
    return {"deleted": search_id}


class SavedEvidenceRequest(BaseModel):
    document_id: str = Field(min_length=1, max_length=120)
    quote: str = Field(min_length=1, max_length=2000)
    document_title: Optional[str] = Field(default=None, max_length=300)
    question: Optional[str] = Field(default=None, max_length=1000)


@app.get("/api/saved-evidence", tags=["Saved evidence"], summary="List saved evidence")
def list_saved_evidence():
    return {"items": get_store().list_saved_evidence()}


@app.post("/api/saved-evidence", tags=["Saved evidence"], summary="Pin a cited passage")
def create_saved_evidence(payload: SavedEvidenceRequest):
    store = get_store()
    # A pinned passage has to point at a document the corpus actually holds.
    if not store.get_document(payload.document_id):
        raise HTTPException(status_code=404, detail="No such document.")
    return store.create_saved_evidence(
        payload.document_id, payload.quote.strip(),
        (payload.document_title or "").strip() or None,
        (payload.question or "").strip() or None,
    )


@app.delete("/api/saved-evidence/{evidence_id}", tags=["Saved evidence"], summary="Forget saved evidence")
def delete_saved_evidence(evidence_id: str):
    if not get_store().delete_saved_evidence(evidence_id):
        raise HTTPException(status_code=404, detail="No such saved evidence.")
    return {"deleted": evidence_id}


# ------------------------------------------------------------------- reports
# A report is readable by the session that asked the question and by anyone holding a live
# share token for it. Both routes answer 403 for "no such report" and for "not yours" with
# the same body on purpose: a caller cannot use the difference to learn that a report exists.
REPORT_REFUSAL = {"detail": "This report is not available to this request."}
LINK_REFUSAL = {"detail": "This link is not valid. It may have expired or been revoked."}


class ShareRequest(BaseModel):
    """How long the link lives, and a note for the owner's own list. Nothing else."""

    ttl_hours: Optional[int] = Field(default=None, ge=1, le=720)
    label: Optional[str] = Field(default=None, max_length=120)


def _grants(scope: str, target_id: str) -> tuple:
    # The hash is needed here and only here: this is the reader that decides access.
    rows = get_store().list_share_grants(scope=scope, target_id=str(target_id), include_hash=True)
    return tuple(grant_from_row(row) for row in rows)


def _owner_session(report: Report, request: Request, what: str, target: str) -> str:
    """Only the session that created a thing may mint, list or revoke its links."""
    readable, reason = decide(report, _requester(request), policy_from_settings())
    if not readable or reason != "owner":
        logger.info("Share of %s %s refused: %s", what, target, reason)
        raise HTTPException(status_code=403, detail=REPORT_REFUSAL["detail"])
    return report.owner_session_id or ""


def _mint_link(scope: str, target_id: str, request: Request,
               payload: Optional[ShareRequest]) -> dict:
    policy = policy_from_settings()
    if policy.mode != "link":
        logger.info("Share of %s %s refused: sharing mode is %s", scope, target_id, policy.mode)
        raise HTTPException(
            status_code=403,
            detail="Sharing is not enabled on this deployment, so no link was created.",
        )
    ttl_hours = (payload.ttl_hours if payload and payload.ttl_hours else 0) or int(
        policy.default_ttl.total_seconds() // 3600
    )
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=ttl_hours)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    token = mint_token()
    grant = get_store().create_share_grant(
        scope=scope,
        target_id=str(target_id),
        token_hash=hash_token(token),
        expires_at=expires_at,
        label=(payload.label or "").strip() or None if payload else None,
        created_by_session=_requester(request).session_id,
    )
    logger.info("Minted a %s link for %s %s (grant %s)", scope, scope, target_id, grant["id"])
    return {
        "grant": grant,
        "token": token,
        "expires_at": expires_at,
        # The token appears once, here. The API never returns it again.
        "shared_path": f"/shared/{scope}/{token}",
        "api_path": f"/api/shared/{scope}s/{token}",
        "note": "Anyone with this link can read it until it expires or is revoked.",
    }


def _requester(request: Request) -> Requester:
    return Requester(
        session_id=request.headers.get("X-Session-Id") or request.query_params.get("session_id"),
        user_id=request.headers.get("X-User-Id"),
        presented_token=request.headers.get("X-Share-Token"),
    )


class ExtractRequest(BaseModel):
    document_id: str = Field(min_length=1, max_length=120)


@app.post("/api/extract", tags=["Documents"], summary="Action items, decisions and open questions")
def extract(payload: ExtractRequest):
    store = get_store()
    document = store.get_document(payload.document_id)
    if not document:
        raise HTTPException(status_code=404, detail=f"No such document: {payload.document_id}.")
    try:
        result = llm.complete(
            [{"role": "system", "content": SYSTEM_PROMPT},
             {"role": "user", "content": build_prompt(document)}],
            max_tokens=900,
            temperature=0.0,
        )
    except LLMError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return parse_items(result["text"], document)


@app.get("/api/conflicts", tags=["Documents"], summary="Documents that disagree on a figure")
def conflicts(min_shared: int = Query(default=3, ge=2, le=20),
              limit: int = Query(default=20, ge=1, le=100)):
    store = get_store()
    documents = store.list_documents(limit=200)["items"]
    full = [store.get_document(doc["id"]) for doc in documents]
    return find_conflicts([doc for doc in full if doc], min_shared=min_shared, limit=limit)


class CompareRequest(BaseModel):
    left_id: str = Field(min_length=1, max_length=120)
    right_id: str = Field(min_length=1, max_length=120)


@app.get("/api/documents/{doc_id}/versions", tags=["Documents"], summary="Version history")
def document_versions(doc_id: str):
    store = get_store()
    if not store.get_document(doc_id):
        raise HTTPException(status_code=404, detail=f"No such document: {doc_id}.")
    return {"document_id": doc_id, "items": store.list_document_versions(doc_id)}


@app.post("/api/documents/{doc_id}/versions/compare", tags=["Documents"],
          summary="Compare two versions of one document")
def compare_versions_route(doc_id: str, left: int = Query(ge=1), right: int = Query(ge=1)):
    store = get_store()
    older = store.get_document_version(doc_id, left)
    newer = store.get_document_version(doc_id, right)
    missing = [str(version) for version, doc in ((left, older), (right, newer)) if not doc]
    if missing:
        raise HTTPException(status_code=404,
                            detail=f"No stored version {', '.join(missing)} of {doc_id}.")
    return compare_versions(older, newer)


@app.post("/api/compare", tags=["Documents"], summary="Compare two documents")
def compare(payload: CompareRequest):
    if payload.left_id == payload.right_id:
        raise HTTPException(status_code=422, detail="Choose two different documents to compare.")
    store = get_store()
    left = store.get_document(payload.left_id)
    right = store.get_document(payload.right_id)
    missing = [doc_id for doc_id, doc in ((payload.left_id, left), (payload.right_id, right)) if not doc]
    if missing:
        raise HTTPException(status_code=404, detail=f"No such document: {', '.join(missing)}.")
    return compare_documents(left, right)


@app.get("/api/reports/{query_id}", tags=["Reports"], summary="Read one answer as a report")
def read_report(query_id: int, request: Request):
    row = get_store().get_query(query_id)
    if not row:
        logger.info("Report %s refused: no such report", query_id)
        raise HTTPException(status_code=403, detail=REPORT_REFUSAL["detail"])
    report = Report(id=str(query_id), owner_session_id=row.get("session_id"),
                    grants=_grants("report", str(query_id)))
    readable, reason = decide(report, _requester(request), policy_from_settings())
    if not readable:
        logger.info("Report %s refused: %s", query_id, reason)
        raise HTTPException(status_code=403, detail=REPORT_REFUSAL["detail"])
    return {
        "id": row["id"],
        "question": row["question"],
        "answer": row["answer"],
        "model": row["model"],
        "status": row["status"],
        "created_at": row["ts"],
        "citation_count": row["citation_count"],
        "shared": reason == "link",
    }


@app.post("/api/reports/{query_id}/share", tags=["Reports"],
          summary="Mint a share link for a report")
def share_report(query_id: int, request: Request, payload: Optional[ShareRequest] = None):
    row = get_store().get_query(query_id)
    if not row:
        logger.info("Share of report %s refused: no such report", query_id)
        raise HTTPException(status_code=403, detail=REPORT_REFUSAL["detail"])
    report = Report(id=str(query_id), owner_session_id=row.get("session_id"),
                    grants=_grants("report", str(query_id)))
    _owner_session(report, request, "report", str(query_id))
    return _mint_link("report", str(query_id), request, payload)


@app.get("/api/reports/{query_id}/shares", tags=["Reports"],
         summary="List the live links for a report")
def list_report_shares(query_id: int, request: Request):
    row = get_store().get_query(query_id)
    if not row:
        raise HTTPException(status_code=403, detail=REPORT_REFUSAL["detail"])
    report = Report(id=str(query_id), owner_session_id=row.get("session_id"),
                    grants=_grants("report", str(query_id)))
    _owner_session(report, request, "report", str(query_id))
    items = get_store().list_share_grants(scope="report", target_id=str(query_id))
    now = datetime.now(timezone.utc)
    for item in items:
        expires = parse_stamp(item.get("expires_at"))
        item["active"] = bool(
            not item.get("revoked_at") and (expires is None or now < expires)
        )
    return {"items": items, "count": len(items)}


# --------------------------------------------------------------- shared links
# A link is the credential, so a token that is wrong, expired or revoked answers 404: there
# is nothing to distinguish "no such link" from "not this link".
@app.get("/api/shared/reports/{token}", tags=["Sharing"],
         summary="Read a report through its share link")
def read_shared_report(token: str):
    grant = get_store().find_share_grant_by_token_hash(hash_token(token))
    if not grant or grant.get("scope") != "report":
        raise HTTPException(status_code=404, detail=LINK_REFUSAL["detail"])
    link_grant = ShareGrant(
        mode="link",
        created_at=parse_stamp(grant.get("created_at")) or datetime.now(timezone.utc),
        expires_at=parse_stamp(grant.get("expires_at")),
        revoked_at=parse_stamp(grant.get("revoked_at")),
        token_hash=hash_token(token),
    )
    report = Report(id=grant["target_id"], grants=(link_grant,))
    readable, reason = decide(report, Requester(presented_token=token), policy_from_settings())
    if not readable:
        logger.info("Shared report %s refused: %s", grant["target_id"], reason)
        raise HTTPException(status_code=404, detail=LINK_REFUSAL["detail"])
    row = get_store().get_query(int(grant["target_id"])) if grant["target_id"].isdigit() else None
    if not row:
        raise HTTPException(status_code=404, detail=LINK_REFUSAL["detail"])
    get_store().touch_share_grant(grant["id"])
    return {
        "id": row["id"],
        "question": row["question"],
        "answer": row["answer"],
        "model": row["model"],
        "status": row["status"],
        "created_at": row["ts"],
        "citation_count": row["citation_count"],
        "shared": True,
    }


@app.get("/api/collections", tags=["Collections"], summary="List document collections")
def list_collections():
    return {"items": get_store().list_collections()}


@app.post("/api/collections", tags=["Collections"], summary="Create a collection")
def create_collection(payload: CollectionRequest):
    store = get_store()
    collection = store.create_collection(payload.name.strip(), (payload.description or "").strip() or None)
    added = [doc_id for doc_id in payload.document_ids
             if store.add_document_to_collection(collection["id"], doc_id)]
    collection["document_count"] = len(added)
    return collection


@app.get("/api/collections/{collection_id}", tags=["Collections"], summary="Read one collection")
def read_collection(collection_id: str):
    collection = get_store().get_collection(collection_id)
    if not collection:
        raise HTTPException(status_code=404, detail="No such collection.")
    return collection


@app.delete("/api/collections/{collection_id}", tags=["Collections"], summary="Delete a collection")
def delete_collection(collection_id: str):
    if not get_store().delete_collection(collection_id):
        raise HTTPException(status_code=404, detail="No such collection.")
    return {"deleted": collection_id}


@app.post("/api/collections/{collection_id}/documents/{document_id}", tags=["Collections"],
          summary="Add a document to a collection")
def add_to_collection(collection_id: str, document_id: str):
    if not get_store().add_document_to_collection(collection_id, document_id):
        raise HTTPException(status_code=404, detail="No such collection or document.")
    return {"collection_id": collection_id, "document_id": document_id, "added": True}


@app.delete("/api/collections/{collection_id}/documents/{document_id}", tags=["Collections"],
            summary="Remove a document from a collection")
def remove_from_collection(collection_id: str, document_id: str):
    removed = get_store().remove_document_from_collection(collection_id, document_id)
    return {"collection_id": collection_id, "document_id": document_id, "removed": removed}


@app.post("/api/documents/upload", tags=["Documents"], summary="Upload and ingest one file")
async def upload_document(
    file: UploadFile = File(...),
    session_id: Optional[str] = Query(default=None, max_length=120),
    title: Optional[str] = Query(default=None, max_length=300),
):
    if not file.filename:
        raise HTTPException(status_code=422, detail="No file was sent.")
    started = time.perf_counter()
    limit = settings.max_upload_mb * 1024 * 1024
    # A large ingest while the embedding model is resident is how a 512 MB instance gets killed
    # mid-write. Refuse it with a reason instead.
    guarded = ingest_memory_guard(getattr(file, "size", None) or 0,
                                 settings.embedding_backend, settings.ingest_max_mb_with_model)
    if guarded:
        raise HTTPException(status_code=503, detail=guarded)
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(
            status_code=413,
            detail=f"'{file.filename}' is larger than the {settings.max_upload_mb} MB limit.",
        )
    if not content:
        raise HTTPException(status_code=422, detail="That file is empty.")

    text, ext = _extract_text(file.filename, content)
    text = text.strip()
    if len(text) < 20:
        raise HTTPException(
            status_code=422,
            detail="No usable text was found in that file. Scanned PDFs and empty documents cannot be indexed.",
        )

    store = get_store()
    sha = content_sha(text)
    duplicate = store.find_by_content_sha(sha)
    if duplicate:
        raise HTTPException(
            status_code=409,
            detail=f"This document is already in the knowledge base as '{duplicate['title']}' ({duplicate['id']}).",
        )

    doc_id = f"upload-{ext}-{uuid.uuid4().hex[:8]}"
    job_id = store.create_ingest_job(f"upload:{ext}", document_id=doc_id)
    document = {
        "id": doc_id,
        "source_type": f"upload_{ext}",
        "title": (title or file.filename).strip(),
        "body": text,
        "author": "uploaded",
        "created_at": utc_now(),
        "tags": ["uploaded", ext],
        "related_ids": [],
    }
    queued = len(content) >= settings.background_ingest_kb * 1024
    if queued and not ingest_queue.has_room():
        raise HTTPException(
            status_code=503,
            detail="The ingestion queue is full. Try again in a minute.",
            headers={"Retry-After": "60"},
        )
    if queued:
        # Create the row in the queued state so the document is visible with its
        # metadata while its chunks are still being written. The version stays 1:
        # it counts successful index completions, not row writes.
        store.upsert_document({**document, "body": ""}, dataset="upload",
                              session_id=session_id, bump_version=False)
        store.set_document_status(doc_id, "queued")
        # One dedicated worker, one document at a time: the upload returns as soon as
        # the row exists, and the request threads stay free while it indexes.
        ingest_queue.submit(
            lambda: _index_upload(store, doc_id, document, session_id, job_id, file.filename)
        )
        return {
            "id": doc_id,
            "title": document["title"],
            "source_type": document["source_type"],
            "characters": len(text),
            "chunks": 0,
            "bytes": len(content),
            "status": "queued",
            "version": 1,
            "duplicate_of": None,
            "elapsed_ms": round((time.perf_counter() - started) * 1000),
            "preview": text[:280],
        }

    store.set_document_status(doc_id, "processing")
    try:
        result = store.upsert_document(document, dataset="upload", session_id=session_id)
    except Exception as exc:
        store.set_document_status(doc_id, "failed")
        raise HTTPException(status_code=500, detail=f"Indexing failed: {exc}") from exc
    store.finish_ingest_job(job_id, 1, result["chunks"], [],
                            detail=f"{file.filename} ({len(content)} bytes)")
    return {
        "id": doc_id,
        "title": document["title"],
        "source_type": document["source_type"],
        "characters": result["chars"],
        "chunks": result["chunks"],
        "bytes": len(content),
        "status": "indexed",
        "version": 1,
        "duplicate_of": None,
        "elapsed_ms": round((time.perf_counter() - started) * 1000),
        "preview": text[:280],
    }


# --------------------------------------------------------------------- ingest
@app.post("/api/ingest", tags=["Ingestion"], summary="Ingest documents or the sample corpus")
def ingest(payload: IngestRequest, request: Request):
    # The session that ingests a document owns it, which is what lets it mint a link for it
    # later. Documents ingested before this existed have no owner and cannot be shared.
    ingesting_session = request.headers.get("X-Session-Id") or request.query_params.get("session_id")
    store = get_store()
    if payload.mode == "sample":
        job_id = store.create_ingest_job("sample")
        documents = 0
        chunks = 0
        errors: list[str] = []
        for document in sample_documents():
            try:
                result = store.upsert_document(document, dataset="sample")
                documents += 1
                chunks += result["chunks"]
            except Exception as exc:  # pragma: no cover - defensive
                errors.append(f"{document.get('id')}: {exc}")
        store.set_meta("sample_version", SAMPLE_VERSION)
        store.finish_ingest_job(job_id, documents, chunks, errors,
                                detail=f"Sample corpus {SAMPLE_VERSION} re-seeded")
        return {"job_id": job_id, "documents": documents, "chunks": chunks, "errors": errors,
                "mode": "sample", "sample_version": SAMPLE_VERSION}

    if not payload.documents:
        raise HTTPException(status_code=422, detail="Send at least one document, or use mode='sample'.")
    if len(payload.documents) > settings.max_batch_documents:
        raise HTTPException(
            status_code=413,
            detail=f"Batch too large: {len(payload.documents)} documents, limit {settings.max_batch_documents}.",
        )
    job_id = store.create_ingest_job("batch")
    documents = 0
    chunks = 0
    errors: list[str] = []
    for index, document in enumerate(payload.documents):
        data = document.model_dump()
        data["id"] = data.get("id") or f"doc-{uuid.uuid4().hex[:10]}"
        if not data.get("created_at"):
            data["created_at"] = utc_now()
        try:
            result = store.upsert_document(data, dataset="api", session_id=ingesting_session)
            documents += 1
            chunks += result["chunks"]
        except Exception as exc:
            errors.append(f"document {index} ({data['id']}): {exc}")
    store.finish_ingest_job(job_id, documents, chunks, errors)
    return {"job_id": job_id, "documents": documents, "chunks": chunks, "errors": errors, "mode": "documents"}


@app.get("/api/ingest/jobs", tags=["Ingestion"], summary="Recent ingestion runs")
def ingest_jobs(limit: int = Query(default=10, ge=1, le=50)):
    return {"items": get_store().list_ingest_jobs(limit=limit)}


# ---------------------------------------------------------------------- query
ANSWER_SYSTEM = (
    "You are a product intelligence analyst. Answer only from the evidence provided. Each passage "
    "starts with its document id in square brackets, for example [SUP-1055]. Cite that id, copied "
    "exactly, after each claim; never invent your own reference numbers. Use the figures the "
    "evidence gives. If the evidence does not answer the question, say what is missing instead of "
    "guessing."
)


@app.post("/api/query", tags=["Query"], summary="Ask a grounded question")
def query(request: QueryRequest):
    store = get_store()
    retriever = get_retriever()
    started = time.perf_counter()

    # A collection-scoped question may only ever see the documents in those collections.
    allowed_document_ids = None
    if request.collection_ids:
        allowed_document_ids = store.collection_document_ids(request.collection_ids)

    citations = retriever.search(
        request.question,
        top_k=request.top_k or settings.retrieval_top_k,
        uploaded_only=request.uploaded_only,
        source_type=request.source_type,
        session_id=request.session_id,
        allowed_document_ids=allowed_document_ids,
        since_days=request.since_days,
        author=request.author,
        tag=request.tag,
    )

    if not citations:
        latency = round((time.perf_counter() - started) * 1000)
        store.record_query(request.question, request.session_id, None, None, latency, [],
                           status="no_evidence",
                           error="No document matched this question.")
        return {
            "status": "no_evidence",
            "answer": None,
            "citations": [],
            "model": None,
            "latency_ms": latency,
            "usage": None,
            "coverage": coverage_report(request.question, [], None, store.counts()["documents"]),
            "message": (
                "No documents in the knowledge base match this question. Upload a document or "
                "re-seed the sample corpus, then try again."
            ),
        }

    memory_block = ""
    if request.session_id:
        memories = store.get_memory(request.session_id)
        if memories:
            lines = [f"- ({item['type']}) {json.dumps(item['content'])[:200]}" for item in memories[-6:]]
            memory_block = "\nSession notes to respect:\n" + "\n".join(lines)

    prompt = (
        f"Question: {request.question}\n{memory_block}\n\nEvidence:\n{context_block(citations)}"
    )
    try:
        result = llm.complete(
            [{"role": "system", "content": ANSWER_SYSTEM}, {"role": "user", "content": prompt}],
            max_tokens=settings.answer_max_tokens,
            temperature=0.0,
        )
    except LLMError as exc:
        latency = round((time.perf_counter() - started) * 1000)
        store.record_query(request.question, request.session_id, None, None, latency, citations,
                           status="llm_error", error=f"{exc.code}: {exc.message}")
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": exc.to_dict(),
                "status": "llm_error",
                "citations": citations,
                "coverage": coverage_report(request.question, citations, None, store.counts()["documents"]),
                "message": "Evidence was found, but the language model could not produce an answer.",
            },
        )

    latency = round((time.perf_counter() - started) * 1000)
    usage = result.get("usage") or {}
    store.record_query(
        request.question, request.session_id, result["text"], result["model"], latency, citations,
        tokens_in=usage.get("prompt_tokens"), tokens_out=usage.get("completion_tokens"),
    )
    answer_text = normalize_citations(result["text"])
    return {
        "status": "ok",
        "answer": answer_text,
        "citations": citations,
        "model": result["model"],
        "latency_ms": latency,
        "usage": usage,
        "message": None,
        # Measured retrieval, not a confidence claim: what came back, what the answer used,
        # and how much of the question's wording the passages contain.
        "coverage": coverage_report(request.question, citations, answer_text, store.counts()["documents"]),
    }


# -------------------------------------------------------------------- history
@app.get("/api/history", tags=["History"], summary="Search history")
def history(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session_id: Optional[str] = Query(default=None, max_length=120),
    q: Optional[str] = Query(default=None, max_length=200),
):
    return get_store().list_history(limit=limit, offset=offset, session_id=session_id, search=q)


@app.delete("/api/history", tags=["History"], summary="Clear search history")
def clear_history():
    removed = get_store().delete_history()
    return {"deleted": removed}


@app.delete("/api/history/{query_id}", tags=["History"], summary="Delete one history entry")
def delete_history_item(query_id: int):
    removed = get_store().delete_history(query_id)
    if not removed:
        raise HTTPException(status_code=404, detail=f"History entry {query_id} was not found.")
    return {"deleted": removed}


# ------------------------------------------------------------------- research
def _run_research_job(job_id: str, question: str, session_id: Optional[str]) -> None:
    store = get_store()
    retriever = get_retriever()
    started = time.perf_counter()

    def on_stage(stage: str, detail: str) -> None:
        store.update_research_job(job_id, stage=stage, stage_detail=detail)

    memory_block = ""
    if session_id:
        memories = store.get_memory(session_id)
        if memories:
            memory_block = "\n".join(f"- ({m['type']}) {json.dumps(m['content'])[:200]}" for m in memories[-6:])

    try:
        result = run_research(question, retriever, session_id, memory_block, on_stage)
        elapsed = round((time.perf_counter() - started) * 1000)
        if result["status"] == "no_evidence":
            store.update_research_job(
                job_id, status="no_evidence", stage="done", stage_detail=result["message"],
                finished_at=utc_now(), error=result["message"],
            )
            return
        store.update_research_job(
            job_id, status="completed", stage="done",
            stage_detail=f"Brief ready in {elapsed} ms",
            result_md=normalize_citations(result["report"]), citations=result["evidence"],
            model=llm._resolved, finished_at=utc_now(),
        )
    except LLMError as exc:
        store.update_research_job(
            job_id, status="failed", stage="error", stage_detail=exc.message,
            error=f"{exc.code}: {exc.message}", finished_at=utc_now(),
        )
    except Exception as exc:  # pragma: no cover - defensive
        logger.exception("Research job %s failed", job_id)
        store.update_research_job(
            job_id, status="failed", stage="error", stage_detail="Unexpected error",
            error=str(exc), finished_at=utc_now(),
        )


@app.post("/api/research", tags=["Research"], summary="Start a research brief")
def research(request: ResearchRequest, background_tasks: BackgroundTasks):
    store = get_store()
    job_id = store.create_research_job(request.question, request.session_id)
    background_tasks.add_task(_run_research_job, job_id, request.question, request.session_id)
    return {"job_id": job_id, "status": "running", "stage": "planning"}


@app.get("/api/research/{job_id}", tags=["Research"], summary="Poll a research brief")
def research_status(job_id: str):
    job = get_store().get_research_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Research job {job_id} was not found.")
    return job


@app.get("/api/research", tags=["Research"], summary="Recent research briefs")
def research_list(limit: int = Query(default=10, ge=1, le=50)):
    return {"items": get_store().list_research_jobs(limit=limit)}


# --------------------------------------------------------------------- memory
@app.post("/api/memory", tags=["Memory"], summary="Save a session note")
def save_memory(payload: MemoryIn):
    return get_store().save_memory(payload.session_id, payload.type, payload.content)


@app.get("/api/memory/{session_id}", tags=["Memory"], summary="Read session notes")
def read_memory(session_id: str):
    return {"items": get_store().get_memory(session_id)}


# ---------------------------------------------------------------------- evals
@app.post("/api/evals/run", tags=["Evaluation"], summary="Run the retrieval evaluation")
def evals_run(k: int = Query(default=4, ge=1, le=10),
              compare: bool = Query(default=False),
              strategy: str = Query(default="hybrid")):
    retriever = get_retriever()
    if compare:
        return compare_strategies(retriever, k=k)
    if strategy not in STRATEGIES:
        raise HTTPException(status_code=422, detail=f"Unknown strategy: {strategy}")
    return run_evaluation(retriever, k=k, strategy=strategy)
