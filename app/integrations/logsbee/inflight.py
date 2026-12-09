from concurrent.futures import Future
from threading import Lock
from hashlib import sha256

from fastapi import HTTPException


class InFlightIdentityReads:
    """Share overlapping reads only; never retain completed authorization."""
    def __init__(self, max_pending=128):
        self._lock = Lock()
        self._pending = {}
        self._max_pending = max_pending

    def read(self, token, load):
        key = sha256(token.encode("utf-8")).digest()
        with self._lock:
            flight = self._pending.get(key)
            leader = flight is None
            if leader and len(self._pending) < self._max_pending:
                flight = Future()
                self._pending[key] = flight
        if flight is None:
            return load(token)
        if leader:
            try:
                result = load(token)
            except BaseException as exc:
                with self._lock:
                    self._pending.pop(key, None)
                    flight.set_exception(exc)
                raise
            else:
                with self._lock:
                    self._pending.pop(key, None)
                    flight.set_result(result)
        try:
            return flight.result().model_copy(deep=True)
        except HTTPException as exc:
            raise HTTPException(exc.status_code, exc.detail, exc.headers) from None
