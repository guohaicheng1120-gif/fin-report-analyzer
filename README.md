# 智能财报分析系统（Smart Financial Report Analyzer）

通信工程专业毕业设计项目：面向 A 股上市公司年度报告的云原生智能财报分析系统。

## 系统架构

```text
浏览器 (Vue 3 + ECharts)
   │ HTTP/HTTPS
   ▼
Nginx (静态托管 + /api 反向代理)
   │
   ▼
FastAPI 后端 ──► MySQL 8.0（财报数据 / 指标 / 原文分块）
   │         ──► 云对象存储 S3 / 阿里云 OSS / 腾讯云 COS（PDF 原文件）
   │         ──► 大语言模型 API（DeepSeek / 通义千问等 OpenAI 兼容接口）
   │ 异步投递任务
   ▼
Redis 消息队列 ──► Celery Worker（PDF 解析 / 指标计算 / 报告生成，可水平扩展）
```

## 核心功能与任务书指标对照

| 任务书指标 | 本项目实现 |
|---|---|
| 前后端分离 B/S 架构，Python 后端，消息队列异步处理 | FastAPI + Vue 3，生产环境启用 Celery + Redis 异步解析 |
| Docker 容器化部署、对象存储、CI/CD | `docker-compose.yml` + S3/OSS 存储层 + GitHub Actions 自动构建部署 |
| 解析 A 股年报 PDF，关键科目提取准确率 ≥ 90% | `pypdfium2` + `pdfplumber` 行/表联合解析 + LLM 兜底补全；实测茅台/伊利/宁德时代 4 份年报核心科目覆盖率 100%，会计恒等式校验全部通过 |
| 五类共不少于 15 项财务指标 | 偿债、盈利、营运、成长、现金流量 5 大类共 **23 项**财务指标 + 规则风险引擎 |
| 多年度对比与可视化 | ECharts 折线图、柱状图、五维能力雷达图，自动拼接同一公司多年度趋势 |
| 大模型分析报告与自然语言问答 | OpenAI 兼容接口 + BM25（jieba 分词）检索增强问答（RAG），附带原文页码引用；未配置 API Key 时自动降级为规则模板报告 |
| 单份年报解析 ≤ 2 分钟 | 实测 143~259 页年报解析耗时约 **3~5 秒** |

## 目录结构

```text
fin-report-analyzer/
├── backend/                  # FastAPI + Celery + PDF 解析 + 指标计算 + RAG
│   ├── app/
│   │   ├── api/              # REST 接口（reports, companies）
│   │   ├── parser/           # PDF 读取、三大报表科目提取与校验
│   │   ├── analysis/         # 23 项财务指标、五维评分、规则风险识别
│   │   ├── llm/              # BM25 检索与大模型报告/问答服务
│   │   ├── services/         # 财报处理流水线
│   │   └── tasks.py          # Celery 异步任务
│   ├── scripts/              # 年报下载与准确率评估脚本
│   ├── tests/                # pytest 单元测试与端到端测试
│   └── Dockerfile
├── frontend/                 # Vue 3 + Vite + ECharts 前端
│   ├── src/views/            # 财报管理、详情分析、多年度对比
│   └── Dockerfile
├── deploy/
│   ├── nginx/default.conf    # Nginx 反向代理配置
│   └── prometheus/           # 可选监控配置
├── .github/workflows/        # GitHub Actions CI/CD 流水线
├── docker-compose.yml
└── .env.example
```

## 快速启动

### 1. 本地开发（无需 Docker / Redis / MySQL）

**启动后端：**

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt -i https://mirrors.aliyun.com/pypi/simple/

# 可选：配置大模型 API Key（不配置也能运行，自动使用规则报告模式）
# $env:LLM_API_KEY="你的Key"

uvicorn app.main:app --reload --port 8000
```

后端接口文档：`http://127.0.0.1:8000/api/docs`

**启动前端（需安装 Node.js 18+）：**

```bash
cd frontend
npm install --registry=https://registry.npmmirror.com
npm run dev
```

浏览器访问：`http://127.0.0.1:5173`

**运行测试与准确率评估：**

```bash
cd backend
pytest -v
python scripts/download_reports.py
python scripts/evaluate.py samples/*.pdf
```

### 2. 云服务器一键容器化部署（推荐 2 核 4G Linux ECS/CVM）

```bash
# 1. 服务器安装 Docker & Docker Compose 后，拉取代码
git clone <你的仓库地址> /opt/fin-report-analyzer
cd /opt/fin-report-analyzer

# 2. 复制并修改环境变量（填入数据库密码、LLM_API_KEY、OSS 配置等）
cp .env.example .env
vim .env

# 3. 构建并启动全部服务（Nginx + FastAPI + Celery Worker + MySQL + Redis）
docker compose up -d --build

# 可选：同时启动 Prometheus + Grafana 监控（访问 3000 端口）
docker compose --profile monitoring up -d
```

启动后直接通过服务器公网 IP 访问 `http://<公网IP>` 即可。

### 3. 配置 GitHub Actions CI/CD

在 GitHub 仓库的 `Settings -> Secrets and variables -> Actions` 中添加：
- Secrets：`ECS_HOST`（服务器公网 IP）、`ECS_USER`（如 `root`）、`ECS_SSH_KEY`（SSH 私钥）
- Variables：`ENABLE_DEPLOY=true`

之后每次推送代码到 `main` 分支，会自动执行后端测试 → 前端构建 → 构建推送 Docker 镜像 → SSH 登录云服务器拉取新镜像并重启服务。
