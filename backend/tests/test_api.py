import os

from fastapi.testclient import TestClient

from app.main import app


def test_health_and_info():
    with TestClient(app) as client:
        assert client.get("/api/health").json() == {"status": "ok"}
        info = client.get("/api/system/info").json()
        assert info["llm_configured"] is False


def test_reject_non_pdf():
    with TestClient(app) as client:
        r = client.post("/api/reports", files={"file": ("a.txt", b"hello", "text/plain")})
        assert r.status_code == 400
        r = client.post("/api/reports", files={"file": ("fake.pdf", b"not a pdf", "application/pdf")})
        assert r.status_code == 400


def test_report_not_found():
    with TestClient(app) as client:
        assert client.get("/api/reports/999999").status_code == 404


def test_e2e_real_reports():
    samples = [
        os.path.join(os.path.dirname(__file__), "..", "samples", "600519_2024.pdf"),
        os.path.join(os.path.dirname(__file__), "..", "samples", "600519_2025.pdf"),
    ]
    if not all(os.path.exists(p) for p in samples):
        return
    with TestClient(app) as client:
        ids = []
        for path in samples:
            with open(path, "rb") as f:
                r = client.post("/api/reports", files={"file": (os.path.basename(path), f, "application/pdf")})
            assert r.status_code == 200
            rid = r.json()["id"]
            ids.append(rid)
            detail = client.get(f"/api/reports/{rid}").json()
            assert detail["status"] == "done"
            assert detail["stock_code"] == "600519"
            assert len(detail["indicators"]["items"]) >= 15
            assert detail["analysis"]

        chat = client.post(f"/api/reports/{ids[-1]}/chat", json={"question": "茅台主营业务和营业收入情况"}).json()
        assert chat["sources"]
        assert chat["answer"]

        trend = client.get("/api/companies/600519/trend").json()
        assert len(trend["years"]) >= 3
        assert trend["company_name"] == "贵州茅台"

        for rid in ids:
            assert client.delete(f"/api/reports/{rid}").status_code == 200
