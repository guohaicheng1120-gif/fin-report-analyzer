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
| 自动获取巨潮资讯网等年报 + 三表抽取（准确率 ≥ 90%） | 网页端支持 **A 股巨潮资讯（6,000+ 全量模糊/俗称/错别字检索）+ 美国证监会 SEC EDGAR 10-K/20-F（US-GAAP/IFRS 双层 XBRL+FilingSummary 解析）**；A 股 9 大行业核心科目实测平均提取率 **100.0%**，美股/中概/欧亚 ADR 18 家实测 **97.5%**；支持 **全文关键词检索** 与 **可点击页码的 PDF/文本荧光高亮溯源抽屉** |
| 5 类 ≥ 25 项财务指标 + 杜邦分解 + 风险模型 | 5 大类共 **30 项**指标（中英文金融企业自动豁免、3 年 CAGR、利息保障倍数、PwC 括号负号口径自动规范）+ **ECharts 杜邦分解树状图** + **利润结构瀑布图** + **Altman Z″-Score 财务安全预警** + 少数股东损益/资本开支/利息覆盖等多维风控扫描 |
| 估值分析 + 近 5 年分位 + 行业对比 + 低估/合理/高估 | **A 股（申万二级行业）+ 美股（实时行情与行业篮子）统一估值引擎**：自动计算总市值、PE(TTM)、PB、PS、股息率、PEG；对照近 5 年历史分位与同业均值/中位数，输出「低估 / 合理 / 高估」分档、**格雷厄姆相对估值合理价格区间（安全边际）** 与 **交互式两阶段自由现金流折现（DCF）模型** |
| 近 3+ 年盈利可持续性判定 + 同业横向对比 | 近 3～5 年营收/净利润/经营现金流匹配度四维量化评分（带可点击年度溯源与首页决策红绿灯速览卡）+ 2～5 家公司横向雷达/多币种指标对比 + **横向对比表 `.xlsx` 导出** + **多财报联合双语 RAG 问答** + **全屏科技感数据大屏** |
| 云原生部署 + 大模型流式解读与 Hybrid RAG | Docker Compose & **Kubernetes + HPA 弹性伸缩清单** + **Prometheus 业务埋点 + Grafana 开箱即用大盘** + Request-ID 全链路追踪 + **中英双语同义词扩展 Hybrid RAG (BM25 + 向量 RRF)** + **多视角流式 AI 报告与多币种防幻觉核验** + 5-Sheet 格式化 `.xlsx`/`.md`/PDF 导出 + Vite 分包懒加载 |

## 目录结构

```text
fin-report-analyzer/
├── backend/                  # FastAPI + Celery + PDF 解析/渲染 + 指标计算 + Hybrid RAG
│   ├── app/
│   │   ├── api/              # REST & SSE 接口（auth, cninfo, sec, reports, companies）
│   │   ├── parser/           # 中英文 PDF 读取、三大报表科目提取、正负号规范与恒等式校验
│   │   ├── analysis/         # 30 项财务指标、杜邦、Altman Z″、A/美股估值与 DCF、可持续性、业务画像
│   │   ├── llm/              # 双语 BM25 + 向量 RRF 混合检索、多视角流式报告、多币种防幻觉核验
│   │   ├── services/         # 异步流水线、巨潮与 SEC EDGAR 采集、PDF 渲染高亮、5-Sheet Excel 导出
│   │   ├── metrics.py        # Prometheus 自定义业务指标埋点
│   │   └── tasks.py          # Celery 异步任务
│   └── tests/                # pytest 单元测试与真实年报 E2E 测试（33 项）
├── frontend/                 # Vue 3 + Vite + ECharts 5 前端（桌面/移动自适应 + 全屏大屏）
├── deploy/
│   ├── nginx/default.conf    # Nginx 反向代理、限流、SSE 透传配置
│   ├── prometheus/           # Prometheus 抓取配置
│   └── grafana/              # Grafana 自动 Provisioning 数据源与预置监控大盘
├── k8s/                      # Kubernetes 全套部署清单（StatefulSet/Deployment/Ingress/HPA）
├── scripts/benchmark/        # A 股跨行业解析准确率批量评测 & Locust 并发压测套件
├── docs/architecture.md      # 论文配套架构图、云原生拓扑、时序图与 E-R 图文档
├── .github/workflows/        # GitHub Actions CI/CD 流水线
└── docker-compose.yml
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
