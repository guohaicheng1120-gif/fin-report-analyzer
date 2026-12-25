import os
import uuid

from fastapi.testclient import TestClient

from app.main import app


def _register(client: TestClient, prefix: str = "user") -> dict:
    username = f"{prefix}_{uuid.uuid4().hex[:8]}"
    r = client.post("/api/auth/register", json={"username": username, "password": "password123"})
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}", "username": username}


def _headers(auth: dict) -> dict:
    return {"Authorization": auth["Authorization"]}


def test_health_and_info():
    with TestClient(app) as client:
        h = client.get("/api/health")
        assert h.json() == {"status": "ok"}
        assert "x-request-id" in h.headers
        assert "x-process-time-ms" in h.headers
        info = client.get("/api/system/info").json()
        assert info["llm_configured"] is False
        assert "rag_mode" in info

        # 认证后可查看云原生组件健康与可观测性详情
        auth_h = _headers(_register(client, "obs"))
        detail = client.get("/api/system/health-detail", headers=auth_h)
        assert detail.status_code == 200
        dj = detail.json()
        assert dj["status"] == "healthy"
        assert dj["database"]["ok"] is True
        assert "tasks_24h" in dj


def test_requires_auth():
    with TestClient(app) as client:
        assert client.get("/api/reports").status_code == 401
        assert client.get("/api/companies").status_code == 401
        assert client.get("/api/auth/me").status_code == 401


def test_auth_register_login_and_me():
    with TestClient(app) as client:
        auth = _register(client, "alice")
        # 重复注册应被拒绝
        dup = client.post("/api/auth/register", json={"username": auth["username"], "password": "password123"})
        assert dup.status_code == 409
        # 错误密码
        bad = client.post("/api/auth/login", json={"username": auth["username"], "password": "wrongpassword"})
        assert bad.status_code == 401
        # 正常登录与 /me
        ok = client.post("/api/auth/login", json={"username": auth["username"], "password": "password123"})
        assert ok.status_code == 200
        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {ok.json()['access_token']}"})
        assert me.status_code == 200
        assert me.json()["username"] == auth["username"]
        uid = me.json()["id"]
        assert isinstance(uid, int)

        # 上传头像（校验非图片拒绝 + 合法 PNG 上传与读取）
        hdr = {"Authorization": f"Bearer {ok.json()['access_token']}"}
        bad_img = client.post("/api/auth/avatar", headers=hdr, files={"file": ("a.txt", b"not image", "text/plain")})
        assert bad_img.status_code == 400
        png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
        up = client.post("/api/auth/avatar", headers=hdr, files={"file": ("avatar.png", png_bytes, "image/png")})
        assert up.status_code == 200
        avatar_url = up.json()["avatar_url"]
        assert avatar_url and f"/api/auth/avatar/{uid}" in avatar_url
        img = client.get(avatar_url)
        assert img.status_code == 200 and img.headers["content-type"] == "image/png"

        # 修改密码验证
        bad_pwd = client.post("/api/auth/password", headers=hdr, json={"old_password": "wrong", "new_password": "newpassword123"})
        assert bad_pwd.status_code == 400
        ok_pwd = client.post("/api/auth/password", headers=hdr, json={"old_password": "password123", "new_password": "newpassword123"})
        assert ok_pwd.status_code == 200
        assert client.post("/api/auth/login", json={"username": auth["username"], "password": "password123"}).status_code == 401
        assert client.post("/api/auth/login", json={"username": auth["username"], "password": "newpassword123"}).status_code == 200


def test_reject_non_pdf():
    with TestClient(app) as client:
        h = _headers(_register(client))
        r = client.post("/api/reports", headers=h, files={"file": ("a.txt", b"hello", "text/plain")})
        assert r.status_code == 400
        r = client.post("/api/reports", headers=h, files={"file": ("fake.pdf", b"not a pdf", "application/pdf")})
        assert r.status_code == 400


def test_report_not_found():
    with TestClient(app) as client:
        h = _headers(_register(client))
        assert client.get("/api/reports/999999", headers=h).status_code == 404


def test_e2e_real_reports_and_user_isolation():
    samples = [
        os.path.join(os.path.dirname(__file__), "..", "samples", "600519_2024.pdf"),
        os.path.join(os.path.dirname(__file__), "..", "samples", "600519_2025.pdf"),
    ]
    if not all(os.path.exists(p) for p in samples):
        return
    with TestClient(app) as client:
        alice = _headers(_register(client, "alice"))
        bob = _headers(_register(client, "bob"))

        ids = []
        for path in samples:
            with open(path, "rb") as f:
                r = client.post("/api/reports", headers=alice, files={"file": (os.path.basename(path), f, "application/pdf")})
            assert r.status_code == 200
            rid = r.json()["id"]
            ids.append(rid)
            detail = client.get(f"/api/reports/{rid}", headers=alice).json()
            assert detail["status"] == "done"
            assert detail["stock_code"] == "600519"
            assert len(detail["indicators"]["items"]) >= 15
            assert detail["analysis"]

        # 用户数据隔离验证：Bob 看不到、也无法访问或删除 Alice 的财报与公司趋势
        assert client.get("/api/reports", headers=bob).json() == []
        assert client.get("/api/companies", headers=bob).json() == []
        assert client.get(f"/api/reports/{ids[0]}", headers=bob).status_code == 404
        assert client.delete(f"/api/reports/{ids[0]}", headers=bob).status_code == 404
        assert client.post(f"/api/reports/{ids[0]}/chat", headers=bob, json={"question": "营收"}).status_code == 404

        chat = client.post(
            f"/api/reports/{ids[-1]}/chat", headers=alice, json={"question": "茅台主营业务和营业收入情况"}
        ).json()
        assert chat["sources"]
        assert chat["answer"]

        trend = client.get("/api/companies/600519/trend", headers=alice).json()
        assert len(trend["years"]) >= 3
        assert trend["company_name"] == "贵州茅台"

        # 统计、导出、流式问答与横向对比
        stats = client.get("/api/reports/stats", headers=alice).json()
        assert stats["done_reports"] >= 2
        assert stats["company_count"] >= 1

        md = client.get(f"/api/reports/{ids[-1]}/export/markdown", headers=alice)
        assert md.status_code == 200 and len(md.content) > 50

        csv_resp = client.get(f"/api/reports/{ids[-1]}/export/csv", headers=alice)
        assert csv_resp.status_code == 200 and "营业收入" in csv_resp.content.decode("utf-8-sig")

        # 新增：多 Sheet Excel (.xlsx) 与单页研究简报 (.html) 导出验证
        xlsx_resp = client.get(f"/api/reports/{ids[-1]}/export/xlsx", headers=alice)
        assert xlsx_resp.status_code == 200
        assert xlsx_resp.content[:2] == b"PK"  # ZIP/XLSX magic header

        html_resp = client.get(f"/api/reports/{ids[-1]}/export/html", headers=alice)
        assert html_resp.status_code == 200
        html_txt = html_resp.content.decode("utf-8")
        assert "<!DOCTYPE html>" in html_txt and "贵州茅台" in html_txt and "杜邦分解" in html_txt
        assert client.get(f"/api/reports/{ids[-1]}/export/html", headers=bob).status_code == 404

        # 新增：PDF 原文页码渲染 + 关键词高亮溯源验证（含用户隔离）
        page_resp = client.get(f"/api/reports/{ids[-1]}/page/1?q=贵州茅台", headers=alice)
        assert page_resp.status_code == 200
        pj = page_resp.json()
        assert pj["page"] == 1 and pj["page_count"] >= 1
        assert pj["image_data_url"].startswith("data:image/png;base64,")
        assert client.get(f"/api/reports/{ids[-1]}/page/1", headers=bob).status_code == 404

        pdf_resp = client.get(f"/api/reports/{ids[-1]}/pdf", headers=alice)
        assert pdf_resp.status_code == 200 and pdf_resp.content.startswith(b"%PDF")

        # 新增：流式重新生成智能分析报告（多视角 + 防幻觉核验）
        re_stream = client.post(
            f"/api/reports/{ids[-1]}/reanalyze/stream", headers=alice, json={"perspective": "credit"}
        )
        assert re_stream.status_code == 200
        assert "event: meta" in re_stream.text and "event: delta" in re_stream.text and "event: done" in re_stream.text

        stream_resp = client.post(
            f"/api/reports/{ids[-1]}/chat/stream", headers=alice, json={"question": "茅台营业收入"}
        )
        assert stream_resp.status_code == 200
        assert "event: sources" in stream_resp.text and "event: delta" in stream_resp.text and "event: done" in stream_resp.text

        # 新增：问答历史持久化与清空验证
        hist = client.get(f"/api/reports/{ids[-1]}/chat/history", headers=alice)
        assert hist.status_code == 200 and len(hist.json()) >= 2
        assert client.delete(f"/api/reports/{ids[-1]}/chat/history", headers=alice).status_code == 200
        assert client.get(f"/api/reports/{ids[-1]}/chat/history", headers=alice).json() == []

        peer = client.get(f"/api/companies/compare?report_ids={ids[0]},{ids[1]}", headers=alice)
        assert peer.status_code == 200 and len(peer.json()["items"]) == 2
        assert client.get(f"/api/companies/compare?report_ids={ids[0]},{ids[1]}", headers=bob).status_code == 404

        # 新增：财报全文关键词极速检索 + 用户隔离验证
        srch = client.get(f"/api/reports/{ids[-1]}/search?q=贵州茅台", headers=alice)
        assert srch.status_code == 200
        sj = srch.json()
        assert sj["total"] >= 1 and sj["hits"][0]["page"] >= 1
        assert client.get(f"/api/reports/{ids[-1]}/search?q=贵州茅台", headers=bob).status_code == 404

        # 新增：多公司横向对比 Excel 导出 + 用户隔离验证
        cmp_xlsx = client.get(f"/api/companies/compare/export/xlsx?report_ids={ids[0]},{ids[1]}", headers=alice)
        assert cmp_xlsx.status_code == 200 and cmp_xlsx.content[:2] == b"PK"
        assert client.get(f"/api/companies/compare/export/xlsx?report_ids={ids[0]},{ids[1]}", headers=bob).status_code == 404

        # 新增：多财报联合 RAG 问答（流式）
        cmp_chat = client.post(
            "/api/companies/compare/chat/stream",
            headers=alice,
            json={"report_ids": [ids[0], ids[1]], "question": "对比两年茅台的营业收入与分红情况"},
        )
        assert cmp_chat.status_code == 200
        assert "event: sources" in cmp_chat.text and "event: done" in cmp_chat.text

        # 业务与关联方画像提取接口
        bp = client.post(f"/api/reports/{ids[-1]}/business-profile", headers=alice)
        assert bp.status_code == 200
        bpj = bp.json()
        assert bpj["summary"] and isinstance(bpj["products"], list) and isinstance(bpj["related_parties"], list)
        assert client.post(f"/api/reports/{ids[-1]}/business-profile", headers=bob).status_code == 404

        # 盈利可持续性 + 离线估值测算接口
        sus = client.get("/api/companies/600519/sustainability", headers=alice)
        assert sus.status_code == 200
        assert sus.json()["enough_years"] is True
        assert sus.json()["score"] >= 50

        val = client.get(
            "/api/companies/600519/valuation?offline=true&price=1500&total_shares_yi=12.5&dividend=50",
            headers=alice,
        )
        assert val.status_code == 200
        vj = val.json()
        assert vj["quote"]["market_cap_yi"] == 18750.0
        assert vj["metrics"]["pe_ttm"] is not None
        assert vj["metrics"]["dividend_yield"] == round(50 / 1500 * 100, 2)

        # 仪表盘聚合与任务日志接口（含用户隔离）
        dash = client.get("/api/companies/dashboard", headers=alice)
        assert dash.status_code == 200
        assert dash.json()["summary"]["company_count"] >= 1
        assert len(dash.json()["roe_ranking"]) >= 1
        logs_alice = client.get("/api/reports/logs", headers=alice).json()
        assert len(logs_alice) >= 2
        assert client.get("/api/reports/logs", headers=bob).json() == []

        # 批量删除隔离测试：Bob 尝试批量删 Alice 的报告应删除 0 条，Alice 批量删全部成功
        bob_del = client.post("/api/reports/batch-delete", headers=bob, json={"ids": ids})
        assert bob_del.status_code == 200 and bob_del.json()["deleted"] == 0
        alice_del = client.post("/api/reports/batch-delete", headers=alice, json={"ids": ids})
        assert alice_del.status_code == 200 and alice_del.json()["deleted"] == len(ids)
