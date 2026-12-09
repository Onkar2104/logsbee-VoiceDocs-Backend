from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.core.performance import PerformanceMiddleware


def make_app():
    app = FastAPI()
    app.add_middleware(PerformanceMiddleware)

    @app.get("/probe")
    def probe():
        return {"ok": True}

    return app


def test_timing_enabled(monkeypatch):
    monkeypatch.setenv("PERFORMANCE_TIMING_ENABLED", "true")
    with TestClient(make_app()) as client:
        response = client.get("/probe")
        assert response.json() == {"ok": True}
        timing = response.headers["Server-Timing"]
        assert timing.startswith("app;dur=")
        assert float(timing.split("=")[1]) >= 0
        assert client.get("/missing").status_code == 404
        assert "Server-Timing" in client.get("/missing").headers


def test_timing_disabled_by_default(monkeypatch):
    monkeypatch.delenv("PERFORMANCE_TIMING_ENABLED", raising=False)
    with TestClient(make_app()) as client:
        assert "Server-Timing" not in client.get("/probe").headers
