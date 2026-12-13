"""Serial, bounded queue for background ingestion.

The API runs as one process on one small instance, so ingestion has to share the
machine with request serving. It runs here on a single dedicated worker: one
document at a time, with a bounded number waiting, so a big upload cannot start a
second indexing run and cannot pile up an unbounded queue in memory. The event
loop and the request threads stay free to answer everything else.
"""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

logger = logging.getLogger(__name__)

MAX_PENDING = 4

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ingest")
_state = threading.Condition()
_pending = 0


def _run(job: Callable[[], None]) -> None:
    global _pending
    try:
        job()
    except Exception:  # pragma: no cover - the job records its own failure
        logger.exception("background ingestion job failed")
    finally:
        with _state:
            _pending -= 1
            _state.notify_all()


def has_room() -> bool:
    """True when another job would be accepted."""
    with _state:
        return _pending < MAX_PENDING


def submit(job: Callable[[], None]) -> bool:
    """Queue one ingestion job. False when the queue is already full."""
    global _pending
    with _state:
        if _pending >= MAX_PENDING:
            return False
        _pending += 1
    _executor.submit(_run, job)
    return True


def pending() -> int:
    with _state:
        return _pending


def wait_idle(timeout: float = 60.0) -> bool:
    """Block until every queued job has finished. Used by tests and shutdown."""
    with _state:
        return _state.wait_for(lambda: _pending == 0, timeout=timeout)
