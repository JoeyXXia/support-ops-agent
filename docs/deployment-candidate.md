# 部署候选版

## 本地启动与停止

交付 Compose 只向宿主回环地址发布 Web。网页构建使用锁定的 npm 依赖，运行镜像只托管静态文件和同源 API 代理。首次启动由 init 等待数据库健康，再执行 Alembic 迁移和合成数据 seed。init 成功退出后才启动 API。worker 和 Web 等待 API 健康。容器日志可通过 `docker compose logs init api worker web` 查看。

```sh
docker compose up --build --wait --wait-timeout 120
docker compose ps -a
```

访问 `http://127.0.0.1:5173/`。本机合成演示账号见 README。DB 使用命名卷 `db-data`。普通停止用 `docker compose down`，下次按原命令启动。保留同一 Compose 项目名。API 重建后需重新登录，工单和运行状态保存在数据库。

## 主机与 HTTPS 接入

准备一台可用 Docker 主机和已验证证书的域名，在同一项目目录配置服务端变量。新建项目时为 PostgreSQL 选择 URL 安全随机口令。若已有卷，变更变量前须通过数据库流程轮换账号口令。单纯修改变量不会重置已有数据库角色。

| 服务端变量 | 用途 |
| --- | --- |
| `SUPPORTOPS_DB_PASSWORD` | PostgreSQL 初始化及服务 DSN。宿主机部署时使用单独随机值。 |
| `SUPPORTOPS_DEMO_PASSWORDS` | 四个合成账号的独立口令 JSON，值须各异且至少 12 字符。 |
| `SUPPORTOPS_COOKIE_SECURE=1` | HTTPS 部署时为会话启用 Secure 属性。 |
| `SUPPORTOPS_DEMO_PORT` | 宿主回环端口，默认 5173。 |

服务端变量可保存在宿主的受限环境文件中。口令不作为 Docker 构建参数或 `VITE_*` 变量。数据库和 API 端口留在 Compose 网络内。部署证书与私钥由宿主管理。

宿主 Nginx 可以用以下配置终止 TLS。域名与证书路径由实际环境提供。转发 Host 要保留原端口，SSE 代理需要关闭响应缓冲。

```nginx
server {
    listen 443 ssl;
    server_name demo.example.com;
    ssl_certificate /etc/ssl/supportops/fullchain.pem;
    ssl_certificate_key /etc/ssl/supportops/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:5173;
        proxy_http_version 1.1;
        proxy_set_header Host $http_host;
        proxy_set_header Connection "";
        proxy_buffering off;
        proxy_read_timeout 210s;
    }
}
```

由外部网络访问域名后，核对证书链、Secure 会话、引用、建单和 SSE 重连。主机侧需要持久卷备份。本地验证录像和日志见 [Day 47 开发日志](devlog/2026-12-08-day-47.md)。[Nginx 反向代理文档](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)
