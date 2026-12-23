# 第一阶段：构建静态资源
FROM node:20-alpine AS builder
WORKDIR /app

ARG NPM_REGISTRY=https://registry.npmmirror.com
COPY package.json ./
RUN npm config set registry ${NPM_REGISTRY} && npm install

COPY . .
RUN npm run build

# 第二阶段：Nginx 托管前端并反向代理后端 API
FROM nginx:1.27-alpine
COPY --from=builder /app/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
