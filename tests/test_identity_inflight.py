from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi import HTTPException
from pydantic import BaseModel

from app.integrations.logsbee.inflight import InFlightIdentityReads


class Context(BaseModel):
    token: str


def test_completed_results_never_cached():
    reads = InFlightIdentityReads()
    assert reads.read("a", ContextForToken).token == "a"
    def revoked(token):
        raise HTTPException(401)
    with pytest.raises(HTTPException) as exc:
        reads.read("a", revoked)
    assert exc.value.status_code == 401
    assert reads.read("a", ContextForToken).token == "a"


def ContextForToken(token):
    return Context(token=token)


def test_distinct_tokens_do_not_share_pending_result():
    reads = InFlightIdentityReads()
    started, release = Event(), Event()
    def load(token):
        started.set()
        assert release.wait(5)
        return Context(token=token)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(reads.read, "a", load)
        try:
            assert started.wait(5)
            assert reads.read("b", ContextForToken).token == "b"
        finally:
            release.set()
        assert first.result(timeout=5).token == "a"


def test_overlapping_reads_share_only_pending_result(monkeypatch):
    import app.integrations.logsbee.inflight as module
    from concurrent.futures import Future
    joined, release, started = Event(), Event(), Event()
    class ObservedFuture(Future):
        def result(self, *args, **kwargs):
            joined.set()
            return super().result(*args, **kwargs)
    monkeypatch.setattr(module, "Future", ObservedFuture)
    reads = InFlightIdentityReads()
    calls = []
    def load(token):
        calls.append(token)
        started.set()
        assert release.wait(5)
        return Context(token=token)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(reads.read, "a", load)
        try:
            assert started.wait(5)
            second = pool.submit(reads.read, "a", load)
            assert joined.wait(5)
        finally:
            release.set()
        a, b = first.result(timeout=5), second.result(timeout=5)
    assert calls == ["a"]
    assert a == b and a is not b
    assert reads.read("a", ContextForToken).token == "a"
