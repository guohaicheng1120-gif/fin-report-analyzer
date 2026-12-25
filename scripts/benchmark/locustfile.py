"""Locust 高并发压力测试脚本（毕业论文第 5 章系统性能与吞吐测试）。

安装与运行方式：
  pip install locust
  # 1) Web UI 压测模式（访问 http://localhost:8089 设置并发数与加压速率）：
  locust -f scripts/benchmark/locustfile.py --host http://47.99.243.3

  # 2) 无头自动压测并导出 CSV（例如模拟 50 并发、持续 60 秒）：
  locust -f scripts/benchmark/locustfile.py --host http://47.99.243.3 \
         --headless -u 50 -r 10 -t 60s --csv docs/locust_50u
"""
import os
import random
import uuid

from locust import HttpUser, between, task


class FinReportUser(HttpUser):
    wait_time = between(0.5, 2.0)

    def on_start(self):
        """每个虚拟用户启动时登录或自动注册一个测试账号，并缓存已有报告 ID。"""
        self.token = ""
        self.headers = {}
        self.report_ids = []
        self.stock_codes = []

        username = os.getenv("LOCUST_USER") or f"load_{uuid.uuid4().hex[:8]}"
        password = os.getenv("LOCUST_PASS") or "LoadTest123456"

        r = self.client.post("/api/auth/login", json={"username": username, "password": password}, name="/api/auth/login")
        if r.status_code != 200:
            r = self.client.post(
                "/api/auth/register", json={"username": username, "password": password}, name="/api/auth/register"
            )
        if r.status_code == 200:
            self.token = r.json().get("access_token", "")
            self.headers = {"Authorization": f"Bearer {self.token}"}
            reps = self.client.get("/api/reports?status=done", headers=self.headers, name="/api/reports")
            if reps.status_code == 200:
                items = reps.json()
                self.report_ids = [x["id"] for x in items]
                self.stock_codes = list({x["stock_code"] for x in items if x.get("stock_code")})

    @task(5)
    def health_and_info(self):
        self.client.get("/api/health", name="/api/health")
        self.client.get("/api/system/info", name="/api/system/info")

    @task(4)
    def list_reports_and_stats(self):
        if not self.headers:
            return
        self.client.get("/api/reports", headers=self.headers, name="/api/reports")
        self.client.get("/api/reports/stats", headers=self.headers, name="/api/reports/stats")

    @task(3)
    def dashboard_and_health_detail(self):
        if not self.headers:
            return
        self.client.get("/api/companies/dashboard", headers=self.headers, name="/api/companies/dashboard")
        self.client.get("/api/system/health-detail", headers=self.headers, name="/api/system/health-detail")

    @task(2)
    def report_detail(self):
        if not self.headers or not self.report_ids:
            return
        rid = random.choice(self.report_ids)
        self.client.get(f"/api/reports/{rid}", headers=self.headers, name="/api/reports/{id}")

    @task(1)
    def valuation_and_trend(self):
        if not self.headers or not self.stock_codes:
            return
        code = random.choice(self.stock_codes)
        self.client.get(f"/api/companies/{code}/trend", headers=self.headers, name="/api/companies/{code}/trend")
        self.client.get(
            f"/api/companies/{code}/valuation?offline=true&price=100&total_shares_yi=10",
            headers=self.headers,
            name="/api/companies/{code}/valuation",
        )
