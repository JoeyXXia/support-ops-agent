# 演示隔离与恢复

## 访客模式

在私有的 Compose 环境配置中设 `SUPPORTOPS_PUBLIC_DEMO=1`，再按 README 启动。网页提供访客会话与固定回放，种子账号登录在该模式关闭。实跑使用合成公共文档和 Mock 模型，回放显示固定样例。访问公网前仍需核验 Day 47 的 HTTPS 接入。在宿主 HTTPS 上启用 `SUPPORTOPS_COOKIE_SECURE=1`。

访客进入时获得独立身份和数据空间，20 分钟内可发起 3 次运行，每分钟最多 60 次已认证请求。单进程每分钟最多创建 12 个访客会话。额度、频率和会话保存在 API 进程中。运行记录保存在数据库，API 重启或会话过期后需要新访客空间，旧 ID 不能由新会话接管。访客仅能查公共文档、读取自己的运行和引用。工单与管理操作需使用私有种子账号环境。

## 数据备份和恢复

从 Compose 项目目录备份。示例使用默认数据库名和合成演示环境。将备份写到受限位置。验证备份时在同一 PostgreSQL 服务里恢复到新的独立数据库，由此可先比对数据和恢复权限。

```powershell
docker compose exec -T db pg_dump -U supportops -d supportops -Fc -f /tmp/supportops.dump
docker compose cp db:/tmp/supportops.dump ./supportops.dump
docker compose cp ./supportops.dump db:/tmp/supportops-restore.dump
docker compose exec -T db createdb -U supportops supportops_restore_test
docker compose exec -T db pg_restore -U supportops -d supportops_restore_test --exit-on-error /tmp/supportops-restore.dump
```

通过 `psql` 比对关键表中的运行、工单及审批，并在恢复副本做业务验证。切换现有环境前先暂停写入并确认切换窗口。数据库口令和备份文件应按环境约定保管。演示回滚的操作使用保留数据的 `docker compose down`。

## 回到上一版本

1. 停止接受新的请求，等待执行队列排空。记录目标提交、当前数据库迁移号和 Compose 项目名，备份数据库。
2. 将上一版本导出到独立目录。Day 48 的回滚演练使用 `3292e98` 和原 Compose 项目名，复用原卷与环境配置。
3. 停止当前 Compose 项目，在上一版目录用相同项目名执行 `docker compose -p <项目名> up --build --wait --wait-timeout 120`。Day 48 与前一版使用相同数据库迁移。如遇迁移不兼容，先验证备份恢复和应用连接再切换。
4. 重新登录，按原 ID 核对一条终态运行、工单内容和健康状态。API 进程的会话会随重建更新。

[Day 48 演练记录](devlog/2026-12-09-day-48.md)
