# SupportOps Agent

为虚构 SaaS CloudDesk 提供可追溯的技术支持。它用版本匹配的文档和工作区数据解释故障，用户可以打开答案引用，并决定是否批准创建工单。

[两分钟 Demo](reports/day-47-deployment.webm) · [快速启动](#快速启动) · [架构说明](docs/architecture.md) · [English overview](#english-overview)

![本地演示中打开产品 2.0 的配额引用](reports/day-51-citation.gif)

<a id="用-compose-运行本机演示day-27"></a>

## 快速启动

需要 Docker Desktop，或 Docker Engine 与 Compose。请在仓库根目录运行以下命令。

```powershell
docker compose up --build --wait --wait-timeout 120
```

打开 [本机演示](http://127.0.0.1:5173/)，选择 `user-alpha`，输入合成演示口令 `local-alpha-demo`。如果端口已占用，启动前设置 `SUPPORTOPS_DEMO_PORT` 并在浏览器使用该端口。三条演示使用默认的种子账号模式。曾启用访客模式时，将 `SUPPORTOPS_PUBLIC_DEMO` 设为 `0` 后启动。

1. **打开引用**。开启「使用文档引用演示」，选择 2.0，输入「starter配额是多少？」，打开引用原文并刷新页面。
2. **批准建单**。新建排查，开启「生成待审核工单草稿」，输入 `ws-alpha 429`，批准后打开工单详情。
3. **拒绝草稿**。另外提交一份草稿后拒绝。刷新页面确认状态为「已拒绝」，且工单入口未出现。

用 `docker compose down` 停止服务并保留数据库卷。主机接入、访客模式和备份步骤分别见部署与恢复文档。[部署候选](docs/deployment-candidate.md) · [演示隔离与恢复](docs/demo-recovery.md)

## 技术架构

- **请求与恢复**。React 通过 Nginx 同源代理访问 FastAPI。PostgreSQL 保存运行、队列和检查点，独立 worker 领取任务，SSE 用已保存的事件序号续读。
- **检索与引用**。文档按租户范围和产品版本过滤，当前默认使用 BM25，答案引用只允许指向本次查到的摘录。标准 Starter 配额问题走确定性检索路径。
- **审批与写入**。工单执行重新验证审批主体、范围和参数摘要。同库事务保存工单和幂等回执。[架构与代码入口](docs/architecture.md) · [审批与恢复 ADR](docs/adr/0001-actions-and-recovery.md)

## 数据与评测

项目自写的合成资料包括两组租户、八篇公共规则文档、工作区快照、错误样例和历史工单。Day 29 将评测按场景簇冻结成 60 条开发集与 60 条最终集。[数据说明](data/demo/README.md) · [评测数据卡](evals/day29/DATASET.md)

| 验证 | 已记录结果 |
| --- | --- |
| 候选演示 | 干净 Compose 下 4 项浏览器检查通过，覆盖引用、批准、拒绝和 SSE 重连。[Day 49 验收](reports/day-49-release-candidate.json) |
| 冻结最终集 | 混合验收通过 20/60。原始知识问答通过 2/20，另有 18 条由边界夹具覆盖并通过。22 条缺少对应验证路径。[Day 50 报告](reports/day-50-frozen-baseline.json) |

本机演示使用确定性 mock 与合成数据，Day 50 真实模型请求为 0。公网 HTTPS、真实模型质量和生产负载仍待验证。访客模式适用于单进程低流量演示。

## 路线图与文档

- 当前候选发布为 `v1.0.0-rc.1`，冻结首轮结果已归档。[GitHub 预发行版](https://github.com/JoeyXXia/support-ops-agent/releases/tag/v1.0.0-rc.1) · [冻结评测日志](docs/devlog/2026-12-10-day-50.md)
- 计划中的交付包括完整演示素材、项目复盘与正式版本验收。公网验收需要目标主机和域名。[56 天计划](doc/planning/SupportOps-Agent-56天每日计划.md)
<a id="day-40-用量成本与缓存"></a>

- 各里程碑的实现、命令和故障记录可按开发日定位。[实施记录索引](docs/implementation-notes.md) · [开发日志](docs/devlog) · [Day 40 用量、成本与缓存](docs/implementation-notes.md#day-40-用量成本与缓存)

## English overview

SupportOps Agent is a local technical-support demo for the fictional CloudDesk SaaS. It answers from versioned evidence, streams durable run progress, and creates tickets after human approval. Docker Compose starts React, FastAPI, a separate worker, and PostgreSQL. The demo uses synthetic data and deterministic mock models. Run the quick-start command above for the reference setup. [Architecture](docs/architecture.md) · [Candidate release](https://github.com/JoeyXXia/support-ops-agent/releases/tag/v1.0.0-rc.1)
