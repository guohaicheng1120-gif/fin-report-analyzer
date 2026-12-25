# Kubernetes (K8s) 云原生部署与弹性扩缩容指南

本目录提供「智能财报分析系统」的完整生产级 Kubernetes 声明式编排清单（支持阿里云 ACK / k3s / kind 本地集群），对应毕业设计云原生架构设计章节。

## 架构特点

- **无状态计算与有状态存储分离**：`backend`、`worker`、`frontend` 采用无状态 `Deployment` + `RollingUpdate` 零停机发布；`mysql` 采用 `StatefulSet` + `PersistentVolumeClaim` 保障数据持久化；文件存储通过 `STORAGE_BACKEND=s3` 对接阿里云 OSS / MinIO，使多副本 `worker` 共享 PDF 原件无需本地共享盘。
- **财报季弹性扩缩容（HPA）**：通过 [`hpa.yaml`](./hpa.yaml) 为 API 服务与 Celery Worker 配置基于 CPU 利用率的 `HorizontalPodAutoscaler`（Worker 最高自动扩容至 8 副本 × 4 并发 = 32 并发解析）。
- **可观测性集成**：`backend` Pod 标注 `prometheus.io/scrape: "true"`，支持 Prometheus 自动发现抓取 `/metrics` 业务与 HTTP 指标。

## 快速部署步骤

```bash
# 1. 创建命名空间并准备 Secret
kubectl apply -f k8s/namespace.yaml
cp k8s/secret.example.yaml k8s/secret.yaml
# 编辑 k8s/secret.yaml 填入真实数据库密码、JWT_SECRET、LLM_API_KEY 与 OSS 凭据
kubectl apply -f k8s/secret.yaml

# 2. 通过 Kustomize 一键应用全部资源
kubectl apply -k k8s/

# 3. 查看 Pod、Service 与 HPA 状态
kubectl get pods,svc,hpa -n finreport
```
