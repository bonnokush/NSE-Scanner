from fastapi.testclient import TestClient

from app.main import app


def test_api_health_snapshot_and_mock_matches():
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["ok"] is True

        snap = client.get("/api/snapshot")
        assert snap.status_code == 200
        data = snap.json()
        assert data["status"]["provider"] == "mock"
        assert data["status"]["connected"] is True
        assert data["status"]["universe_subscribed"] == 2248
        assert len(data["matches"]) >= 1
        for m in data["matches"]:
            assert len(m["candles"]) == 3
            assert m["market_cap_cr"] >= 10_000.0
            assert m["lower_circuit_pct"] >= 9.75
            assert m["upper_circuit_pct"] >= 9.75
            for c in m["candles"]:
                assert c["close"] < c["open"]
                assert c["volume"] < 100_000

        # Refresh endpoint should re-scan and return snapshot
        ref = client.post("/api/refresh")
        assert ref.status_code == 200
        assert ref.json()["status"]["provider"] == "mock"

        # Built frontend index.html should be served at /
        root = client.get("/")
        assert root.status_code == 200
        assert "NSE Scanner" in root.text


def test_api_provider_validation_errors():
    with TestClient(app) as client:
        resp = client.post("/api/connect", json={"provider": "angel_one"})
        assert resp.status_code == 400
        resp2 = client.post("/api/connect", json={"provider": "shoonya"})
        assert resp2.status_code == 400
        resp3 = client.post("/api/connect", json={"provider": "upstox"})
        assert resp3.status_code == 400
