"""Opt-in request timing without logging request data."""
import os
from functools import wraps
from contextvars import ContextVar
from sqlalchemy import event
from time import perf_counter

from starlette.datastructures import MutableHeaders


_metrics = ContextVar("performance_metrics", default=None)


EXTRA_METRICS = ("drive_download", "drive_upload", "content_resolve", "content_hydrate", "repository_content")


def measure(name):
    if name not in ("auth", "identity", *EXTRA_METRICS):
        raise ValueError("Unknown performance metric")

    def decorate(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            metrics = _metrics.get()
            if metrics is None:
                return fn(*args, **kwargs)
            started = perf_counter()
            try:
                return fn(*args, **kwargs)
            finally:
                metrics[name] += (perf_counter() - started) * 1000
                metrics[name + "_calls"] += 1
        return wrapped
    return decorate


def install_db_timing(engine):
    @event.listens_for(engine, "before_cursor_execute")
    def before(conn, cursor, statement, parameters, context, executemany):
        metrics = _metrics.get()
        if metrics is not None:
            context._performance_start = perf_counter()
            metrics["queries"] += 1

    def finish(context):
        metrics = _metrics.get()
        started = getattr(context, "_performance_start", None)
        if metrics is not None and started is not None:
            metrics["db"] += (perf_counter() - started) * 1000
            context._performance_start = None

    @event.listens_for(engine, "after_cursor_execute")
    def after(conn, cursor, statement, parameters, context, executemany):
        finish(context)

    @event.listens_for(engine, "handle_error")
    def failed(exception_context):
        if exception_context.execution_context is not None:
            finish(exception_context.execution_context)


class PerformanceMiddleware:
    def __init__(self, app):
        self.app = app
        self.enabled = os.getenv("PERFORMANCE_TIMING_ENABLED", "false").lower() == "true"

    async def __call__(self, scope, receive, send):
        if not self.enabled or scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = perf_counter()
        metrics = {"db": 0.0, "queries": 0, "auth": 0.0, "auth_calls": 0, "identity": 0.0, "identity_calls": 0}
        for name in EXTRA_METRICS:
            metrics[name] = 0.0
            metrics[name + "_calls"] = 0
        token = _metrics.set(metrics)

        async def timed_send(message):
            if message["type"] == "http.response.start":
                elapsed = (perf_counter() - started) * 1000
                headers = MutableHeaders(scope=message)
                headers.append("Server-Timing", f'app;dur={elapsed:.2f}, db;dur={metrics["db"]:.2f}, db_queries;desc="{metrics["queries"]}", auth;dur={metrics["auth"]:.2f}, auth_calls;desc="{metrics["auth_calls"]}", identity;dur={metrics["identity"]:.2f}, identity_calls;desc="{metrics["identity_calls"]}"')
                for name in EXTRA_METRICS:
                    headers.append("Server-Timing", f'{name};dur={metrics[name]:.2f}, {name}_calls;desc="{metrics[name + "_calls"]}"')
            await send(message)

        try:
            await self.app(scope, receive, timed_send)
        finally:
            _metrics.reset(token)
