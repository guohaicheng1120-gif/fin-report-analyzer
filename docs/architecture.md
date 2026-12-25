# 智能财报分析系统 · 架构设计与云原生技术文档

> 本文件面向上海大学本科毕业设计论文第 3~5 章与答辩演示，涵盖系统总体架构、云原生容器编排拓扑、异步财报解析时序、数据库 E-R 模型及 Hybrid RAG 混合检索与原文溯源机制。

---

## 1. 系统总体技术架构图

```mermaid
flowchart TB
    subgraph Client["客户端（PC 桌面端 / 移动端自适应 / 全屏数据大屏）"]
        UI["Vue 3 + Vite + ECharts 5 + Marked"]
        Drawer["PDF 原件影像溯源抽屉"]
        SSE["SSE 流式渲染器（智能报告 / RAG 问答）"]
    end

    subgraph Gateway["边缘网关层"]
        Nginx["Nginx 反向代理 / 静态资源托管 / 鉴权限流 / SSE 透传"]
    end

    subgraph App["应用服务层（FastAPI + Celery 无状态微服务）"]
        API["FastAPI REST & SSE API（JWT 认证 / Request-ID 追踪）"]
        Parser["PDF 文本与三表提取引擎（pdfplumber + pypdfium2）"]
        Analyzer["30 项财务指标 / 杜邦 / Altman Z'' / 估值 / 可持续性引擎"]
        RAG["Hybrid RAG 检索引擎（BM25 + 语义向量 Embedding + RRF）"]
        Verifier["确定性防幻觉页码与数值核验器"]
        Worker["Celery Worker 异步集群（并发 PDF 解析 + 并发 LLM 推理）"]
    end

    subgraph Data["存储与中间件层"]
        MySQL["MySQL 8.0（关系数据 / 指标 JSON / 分块 / 问答历史 / 日志）"]
        Redis["Redis 7（Celery 消息代理 / 任务队列）"]
        Storage["对象存储抽象层（Local / Aliyun OSS / MinIO S3）"]
    end

    subgraph External["外部数据源与 AI 模型"]
        CNInfo["巨潮资讯网（A 股 6,000+ 全量模糊检索与年报下载）"]
        SEC["美国证监会 SEC EDGAR（10-K/20-F XBRL + FilingSummary）"]
        EastMoney["东方财富 / 腾讯金融（A 股与美股行情、5 年分位与同业估值）"]
        LLM["大语言模型 API（通义千问 qwen-plus / text-embedding-v3）"]
    end

    subgraph Obs["云原生可观测性层"]
        Prom["Prometheus（HTTP + 自定义业务指标抓取）"]
        Grafana["Grafana 预置监控大盘（QPS / P95 / 解析耗时 / 覆盖率）"]
    end

    UI --> Nginx --> API
    Drawer --> Nginx
    SSE --> Nginx
    API --> MySQL
    API --> Redis
    API --> Storage
    API --> RAG
    API --> Verifier
    API --> EastMoney
    API --> CNInfo
    Redis --> Worker
    Worker --> Parser --> Analyzer
    Worker --> Storage
    Worker --> MySQL
    Worker --> LLM
    RAG --> LLM
    API --> Prom --> Grafana
```

---

## 2. 云原生部署与 Kubernetes HPA 弹性伸缩拓扑

```mermaid
flowchart LR
    User["公网用户（HTTP / HTTPS）"] --> Ingress["Ingress Nginx / 阿里云 SLB"]
    Ingress -->|"/"| FE["Frontend Deployment (2 Replicas)"]
    Ingress -->|"/api"| BE["Backend Deployment (2~6 Pods)"]
    HPA1["backend-hpa (CPU > 70%)"] -.->|"弹性扩缩容"| BE
    BE -->|"投递异步任务"| Redis["Redis Deployment"]
    Redis -->|"消费队列"| WK["Celery Worker Deployment (2~8 Pods × 4 并发)"]
    HPA2["worker-hpa (CPU > 65%)"] -.->|"财报季自动扩容"| WK
    BE --> MySQL["MySQL 8.0 StatefulSet + 20Gi PVC"]
    WK --> MySQL
    BE --> OSS["阿里云 OSS / S3 共享对象存储"]
    WK --> OSS
    Prom["Prometheus"] -.->|"抓取 /metrics"| BE
    Prom --> Grafana["Grafana 可观测性大盘"]
```

---

## 3. 异步财报解析与并发大模型推理时序图

```mermaid
sequenceDiagram
    actor User as 用户端
    participant API as FastAPI 后端
    participant OSS as 存储层 (OSS/Local)
    participant MQ as Redis / Celery
    participant Worker as Celery Worker
    participant LLM as 大语言模型 (qwen-plus)
    participant DB as MySQL 8.0

    User->>API: 上传 PDF 或从巨潮资讯网一键抓取
    API->>OSS: 保存原始 PDF 文件
    API->>DB: 写入 Report (status=pending) 与 TaskLog
    API->>MQ: 投递 process_report 异步任务
    API-->>User: 立即返回报告 ID（非阻塞）

    MQ->>Worker: 拉取解析任务
    Worker->>OSS: 读取原始 PDF
    Worker->>Worker: 解析目录/元信息 + 提取三大报表 + 30 项指标/杜邦/Z'' 评分
    Worker->>DB: 写入 financials/indicators/risks/TextChunks 及 parse_seconds

    par 并发双路大模型推理（ThreadPoolExecutor）
        Worker->>LLM: 提取主营业务、产品构成与关联交易方画像
    and
        Worker->>LLM: 生成带页码引用的结构化智能分析报告
    end
    LLM-->>Worker: 返回业务画像 JSON 与分析报告 Markdown

    Worker->>DB: 写入最终结果、total_seconds (status=done) 与任务日志
    User->>API: 轮询状态完成，进入详情页（实时执行防幻觉页码核验）
```

---

## 4. 数据库核心 E-R 实体关系图

```mermaid
erDiagram
    USERS ||--o{ REPORTS : owns
    USERS ||--o{ TASK_LOGS : generates
    USERS ||--o{ CHAT_MESSAGES : sends
    REPORTS ||--o{ TEXT_CHUNKS : splits_into
    REPORTS ||--o{ CHAT_MESSAGES : has_history

    USERS {
        int id PK
        string username UK
        string password_hash
        string avatar_key
        datetime created_at
    }

    REPORTS {
        int id PK
        int user_id FK
        string filename
        string storage_key
        string company_name
        string stock_code
        int year
        int page_count
        string status
        json financials
        json indicators
        json risks
        json business_profile
        longtext analysis
        float parse_seconds
        float total_seconds
    }

    TEXT_CHUNKS {
        int id PK
        int report_id FK
        int page
        longtext content
    }

    CHAT_MESSAGES {
        int id PK
        int report_id FK
        int user_id FK
        string role
        longtext content
        json sources
        string retrieval_mode
        datetime created_at
    }

    TASK_LOGS {
        int id PK
        int user_id FK
        int report_id
        string action
        string target
        string status
        float duration_seconds
        string detail
        datetime created_at
    }
```

---

## 5. Hybrid RAG 混合检索与原文点击溯源流程

```mermaid
flowchart LR
    Q["用户提问（单财报 / 多财报对比）"] --> Tok["jieba 分词 + 金融领域同义词扩展"]
    Tok --> BM25["第一阶段：BM25 粗召回 Top-25"]
    BM25 --> Emb["第二阶段：text-embedding-v3 语义向量计算（带 LRU 缓存）"]
    BM25 --> RRF["RRF 倒数排名融合：1/(60+r_bm25) + 1/(60+r_vec)"]
    Emb --> RRF
    RRF --> TopK["筛选 Top-K 证据片段（附带公司/年份/页码）"]
    TopK --> Gen["LLM SSE 流式生成带页码引用的回答"]
    Gen --> UI["前端渲染可点击页码按钮"]
    UI -->|"点击 第X页"| Render["pypdfium2 高清渲染 + pdfplumber 荧光高亮抽屉"]
```
