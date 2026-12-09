"""Opt-in request timing without logging request data."""
import os
from time import perf_counter

from starlette.datastructures import MutableHeaders


class PerformanceMiddleware:
    def __init__(self, app):
        self.app = app
        self.enabled = os.getenv("PERFORMANCE_TIMING_ENABLED", "false").lower() == "true"

    async def __call__(self, scope, receive, send):
        if not self.enabled or scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = perf_counter()

        async def timed_send(message):
            if message["type"] == "http.response.start":
                elapsed = (perf_counter() - started) * 1000
                headers = MutableHeaders(scope=message)
                headers.append("Server-Timing", f"app;dur={elapsed:.2f}")
            await send(message)

        await self.app(scope, receive, timed_send)
