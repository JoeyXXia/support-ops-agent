# SupportOps Agent 架构

## 从请求到持久结果

```mermaid
flowchart LR
    Browser["React 浏览器"] --> Web["Nginx 同源代理"]
    Web --> API["FastAPI / 会话与授权"]
    API --> DB[("PostgreSQL / 队列、检查点、业务表")]
    Worker["独立 Worker"] --> DB
    Worker --> Graph["LangGraph / 步骤与预算"]
    Graph --> Tool["工具执行器 / BM25 或工作区查询"]
    Tool --> DB
    Graph --> Action["审批校验 / 工单与回执"]
    Action --> DB
    DB --> API
    API -->|SSE 事件序号| Browser
```

1. API 从服务端会话取得身份，校验输入并创建持久运行，返回 202 和运行 ID。容量由队列和单用户上限控制。浏览器读取同一运行，SSE 断线后附上最后事件序号。
2. Worker 领取带租约的任务并恢复检查点；过期租约的写入会被拒绝。超时和取消在下一操作边界生效。持久快照保留 24 小时，过期后可查询当前状态。
3. 文档检索先按可见范围和产品版本过滤，再生成证据。答案只能引用本次保存的摘录。工作区用量和错误由获权工具查询。可选 MCP 子进程承载只读工作区工具。
4. 建单须经过应用审批。审批锁定动作参数，执行时再次核验。工单和幂等回执在同一数据库事务提交。

## 关键决策与验证

| 决策 | 依据与边界 |
| --- | --- |
| 独立 worker 和 PostgreSQL 队列 | 进程终止后可重新领取同一运行。固定的检查点和租约减少并发覆盖，检查点前的外部调用在恢复时可能重做。[可靠性复盘](day-42-reliability.md) |
| 同库审批和回执事务 | 批准与执行均由可信数据约束。响应丢失后，同审批同参数可以返回已有回执。[ADR 0001](adr/0001-actions-and-recovery.md) |
| BM25 与引用核验 | 开发集两轮中，BM25 和混合加重排均命中 17/17，BM25 的本机检索更快。正式语义质量待真实模型验证。[RAG 消融](../reports/day-43-ablation.json) |
| 单 Agent 配合窄范围 FAQ | FAQ 对固定配额问法省去 mock 模型调用。双角色核验在同一开发集上增加查询，行为通过率仍为 9/21。[分流](../reports/day-44-routing.json) · [双角色对照](../reports/day-46-verifier.json) |

## 代码入口

- 请求、会话与事件流。[main.py](../apps/api/main.py) · [sessions.py](../apps/api/sessions.py) · [events.py](../apps/api/events.py)
- 排队、领取和恢复。[worker.py](../apps/api/worker.py) · [run_queue.py](../packages/agent/run_queue.py) · [persistence.py](../packages/agent/persistence.py)
- 图、FAQ、检索与引用。[graph.py](../packages/agent/graph.py) · [faq.py](../packages/agent/faq.py) · [knowledge.py](../packages/tools/knowledge.py) · [grounding.py](../packages/agent/grounding.py)
- 工单、审批与回执。[tickets.py](../packages/storage/tickets.py)
- 初始化、端口和持久卷。[Compose](../compose.yaml) · [部署说明](deployment-candidate.md)

现有 ADR 0001 保留了 Day 21 的决策语境。当时以显式恢复为主，后来补上 worker 租约接管与持久事件续读。旧版的内存运行和开发代理命令见历史说明。[ADR 0001](adr/0001-actions-and-recovery.md) · [历史实现记录](implementation-notes.md)
