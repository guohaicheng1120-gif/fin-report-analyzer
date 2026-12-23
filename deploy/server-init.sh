#!/usr/bin/env bash
set -euo pipefail

cd /opt/fin-report-analyzer

# 1. 配置国内 Docker 镜像加速（避免拉取官方镜像超时）
if [ ! -f /etc/docker/daemon.json ]; then
  mkdir -p /etc/docker
  cat >/etc/docker/daemon.json <<'EOF'
{
  "registry-mirrors": [
    "https://docker.m.daocloud.io",
    "https://docker.1ms.run",
    "https://hub.rat.dev"
  ]
}
EOF
  systemctl daemon-reload || true
  systemctl restart docker || true
fi

# 2. 确认 Docker 与 Compose 可用
if ! command -v docker >/dev/null 2>&1; then
  echo "正在安装 Docker..."
  curl -fsSL https://get.docker.com | sh -s -- --mirror Aliyun
  systemctl enable --now docker
fi

docker --version
docker compose version

# 3. 准备 .env（首次部署生成随机数据库密码）
if [ ! -f .env ]; then
  cp .env.example .env
  RAND_ROOT=$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 16 || echo "FinRoot2026Pass")
  RAND_USER=$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 16 || echo "FinUser2026Pass")
  sed -i "s/MYSQL_ROOT_PASSWORD=.*/MYSQL_ROOT_PASSWORD=${RAND_ROOT}/" .env
  sed -i "s/MYSQL_PASSWORD=.*/MYSQL_PASSWORD=${RAND_USER}/" .env
  echo "已自动生成 .env（如需配置大模型 API Key，请编辑 /opt/fin-report-analyzer/.env）"
fi

# 4. 构建并启动全部容器
docker compose up -d --build
docker compose ps
echo ""
echo "部署完成！请浏览器访问：http://$(curl -s ifconfig.me || echo 你的公网IP)"
