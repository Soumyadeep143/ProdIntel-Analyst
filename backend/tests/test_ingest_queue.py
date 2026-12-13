"""The background ingestion queue runs one job at a time and stays bounded."""
import threading
import time

from app import ingest_queue


def _drain():
    return ingest_queue.wait_idle(30)


def test_jobs_run_one_at_a_time():
    _drain()
    active = []
    overlap = []
    lock = threading.Lock()

    def job():
        with lock:
            active.append(1)
            if len(active) > 1:
                overlap.append(len(active))
        time.sleep(0.05)
        with lock:
            active.pop()

    for _ in range(3):
        assert ingest_queue.submit(job)
    assert _drain(), "the queue did not finish"
    assert overlap == [], "two ingestion jobs ran at the same time"


def test_a_full_queue_is_refused_rather_than_grown():
    _drain()
    release = threading.Event()
    started = threading.Event()

    def blocker():
        started.set()
        release.wait(10)

    assert ingest_queue.submit(blocker)
    assert started.wait(5)
    accepted = 0
    while ingest_queue.has_room():
        assert ingest_queue.submit(blocker)
        accepted += 1
        assert accepted <= ingest_queue.MAX_PENDING + 1
    # One job is running on the worker, so the rest of MAX_PENDING may wait behind it.
    assert accepted == ingest_queue.MAX_PENDING - 1, (
        "the queue should hold exactly MAX_PENDING jobs, running or waiting"
    )
    assert ingest_queue.submit(blocker) is False, "a full queue must refuse the job, not grow"

    release.set()
    assert _drain(), "the queue did not drain"
    assert ingest_queue.pending() == 0
    assert ingest_queue.has_room()
