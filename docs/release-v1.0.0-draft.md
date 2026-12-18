# SupportOps Agent v1.0.0 发布说明草案

候选行为以 `76839c8edf98109505dffe3cc16a38cb75ef237c` 为验证基线。当前公开版本为 `v1.0.0-rc.1`。正式版本待发布审阅完成。[候选发布](https://github.com/JoeyXXia/support-ops-agent/releases/tag/v1.0.0-rc.1)

## 版本内容

- 从版本匹配的文档得出可打开原文的支持回答。网页显示引用、运行轨迹，以及需要人工确认的工单草稿。
- 批准动作采用同库事务保存工单和幂等回执。独立 worker 领取持久运行，浏览器可以恢复读取同一运行。
- 本地 Compose 部署使用 PostgreSQL、FastAPI、worker 和 Nginx。默认种子账号用于走完审批演示，访客模式提供受限的合成文档查询和固定回放。[快速启动](../README.md#快速启动) · [演示与视频](product-demo.md) · [架构](architecture.md)

## 验证范围

Day 55 在干净 Git 导出和空数据库卷完成快速启动，健康检查返回 HTTP 200，引用、批准建单、拒绝草稿和 SSE 重连均通过。回切到 `v1.0.0-rc.1` 后重新登录，可打开同一运行和同一工单。此次回切复用隔离数据库卷，切换前创建了数据库备份。[发布验收](devlog/2026-12-18-day-55.md)

冻结最终集首跑的混合验收为 20/60，原始知识问答为 2/20，另有 22 条缺少对应验证路径。该轮评测使用合成语料、本机 mock 和既有边界夹具，真实模型请求为 0。[冻结评测](../reports/day-50-frozen-baseline.json)

## 正式发布前的待办

- 由仓库所有者确认项目许可证或分发条款。当前仓库缺少顶层许可证文件。
- 提供已授权的 Docker 主机与实际 HTTPS 域名。部署前备份，部署后从外部网络验证 HTTPS、Secure 会话、演示入口以及回切路径。[部署说明](deployment-candidate.md) · [回滚步骤](demo-recovery.md)
- 取得目标发布提交的 GitHub Actions 记录。完成发布验收后，在同一提交创建 `v1.0.0` 标签和 GitHub Release，附上经验证的公网入口、视频和报告。
