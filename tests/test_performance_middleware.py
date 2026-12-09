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
        assert float(timing.split(",")[0].split("=")[1]) >= 0
        assert client.get("/missing").status_code == 404
        assert "Server-Timing" in client.get("/missing").headers


def test_timing_disabled_by_default(monkeypatch):
    monkeypatch.delenv("PERFORMANCE_TIMING_ENABLED", raising=False)
    with TestClient(make_app()) as client:
        assert "Server-Timing" not in client.get("/probe").headers


def test_database_timing(monkeypatch):
    from sqlalchemy import create_engine, text
    from app.core.performance import install_db_timing
    monkeypatch.setenv("PERFORMANCE_TIMING_ENABLED", "true")
    engine = create_engine("sqlite://")
    install_db_timing(engine)
    app = make_app()

    @app.get("/sql")
    def sql():
        with engine.connect() as conn:
            conn.execute(text("select 1"))
            conn.execute(text("select 2"))
        return {"ok": True}

    try:
        with TestClient(app) as client:
            timing = client.get("/sql").headers["Server-Timing"]
            assert 'db_queries;desc="2"' in timing
            assert "db;dur=" in timing
            assert 'db_queries;desc="0"' in client.get("/probe").headers["Server-Timing"]
    finally:
        engine.dispose()
