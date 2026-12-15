# SupportOps Agent 简历与面试备忘

基线为 `d6bd965`。项目用虚构 SaaS CloudDesk 的合成数据演示技术支持流程。下列条目描述仓库可复核的成果。投递前请按实际分工改写主语，认领自己能解释和复现的部分。

## 三条简历项目经历

1. 实现按租户与产品版本过滤的 BM25 检索和引用核验。用本地合成开发集对照向量、混合与重排方案，两次运行中 BM25 和混合加重排均在 17 个有预期来源的样例上命中 top 5，据此选用更简洁的默认检索路径。[Day 43 消融报告](../reports/day-43-ablation.json)
2. 在 FastAPI、LangGraph 与 PostgreSQL 建立人工审批建单链路，绑定审批人与动作参数，在同一事务保存工单和幂等回执。真实本地数据库的 8 路并发重试、10 次顺序重试和模拟响应丢失分别只产生一张工单。[Day 19 幂等验收](../reports/day-19-validation.json)
3. 将运行交给带租约的独立 worker，使用 PostgreSQL 检查点与持久 SSE 快照支持任务恢复和浏览器续读。在本地 mock 故障演练中，替代 worker 接管被终止进程的原运行，浏览器断线恢复后保留同一运行与工单。[进程接管](day-42-reliability.md) · [Day 38 重连报告](../reports/day-38-validation.json)

## 三个可以沿代码讲清的故事

### RAG 与证据

- **问题**：旧版规则可能仍能搜到，同名套餐也可能有不同配额。单凭相关性排序，容易把可见范围外或版本不适用的段落送入回答。
- **选择**：检索增强生成先做可信的候选过滤，再用 BM25 按词项相关性排序。将有限摘录交给回答路径，核验引用标识确实来自本次证据集合。标准配额 FAQ 另有确定性入口。
- **证据**：Day 43 首轮的检索 p50 为 BM25 3.73 ms、混合加重排 9.25 ms。两者的 Hit@5 都是 17/17。这里的分母是有预期来源的检索样例，命中要求前五条至少出现一个预期来源。Day 52 视频可打开实际运行保存的产品 2.0 引用原文。[消融报告](../reports/day-43-ablation.json) · [演示](product-demo.md)
- **限制**：向量对照使用确定性 fixture embedding，测试语料规模小。复述结果时说清数据、分母和测量环境。引用归属核验也无法单独证明每条生成陈述都正确。
- **追问路径**：从 `search_docs` 追到 `_latest_revisions` 和 `bm25`，再看 `grounded_answer` 如何处理未知或冲突引用。[工具](../packages/tools/knowledge.py) · [候选过滤](../packages/knowledge/retrieval.py) · [排序](../packages/knowledge/keyword.py) · [引用核验](../packages/agent/grounding.py) · [FAQ](../packages/agent/faq.py)

### 人工审批与幂等

- **问题**：模型只应提出建单草稿。用户重复点击，或者写入成功后网络丢掉响应，重发审批动作可能生成重复工单。
- **选择**：流程在待批准处暂停。后端使用可信会话，校验审批人、运行、租户、有效期和参数摘要。工单动作 key 由审批 ID 派生并受唯一约束保护。事务提交工单、审批执行状态与成功回执；同审批同负载重试走已保存回执。
- **证据**：真实本地 PostgreSQL 分别验证顺序重试、并发竞争和提交后响应丢失。丢失响应由 ASGI 测试传输注入，跨进程重试仍读到一张工单和一条执行回执。另有在审批更新或回执插入时触发事务失败的断言。[验收报告](../reports/day-19-validation.json) · [集成测试](../tests/integration/test_idempotency.py)
- **限制**：幂等范围是同一已审批动作。重复调用 `POST /runs` 仍会建立新的运行。也没有验证外部工单系统的事务一致性。
- **追问路径**：从 `decide_approval` 进入存储层 `decide`，再看 `payload_digest`、`ticket_action_key` 和 `create_ticket`。解释为什么摘要不一致要冲突，以及已成功的回执与工单当前状态有何区别。[API](../apps/api/main.py) · [存储](../packages/storage/tickets.py) · [ADR](adr/0001-actions-and-recovery.md)

### Worker 恢复与实时事件

- **问题**：执行进程终止和浏览器断线是两类故障。前者可能留下未完成任务，后者会丢失进度，但后台仍可能在运行。
- **选择**：worker 通过有期限的租约领取并续期，替代进程可在租约过期后从检查点接手。SSE 使用持久事件序号，浏览器重连发送最后收到的游标；历史清理后可读取当前状态。前端按序号去重并保护终态。
- **证据**：接管测试实际终止 worker 子进程并验证同一运行 ID 完成。浏览器回归验证请求携带 `Last-Event-ID`，刷新后保留同一运行与工单。Day 52 演示另外注入一次 SSE 503，并人工重新查询同一运行。[接管测试](../tests/integration/test_run_worker.py) · [重连报告](../reports/day-38-validation.json) · [Day 52 录制证据](../reports/day-52-media.json)
- **限制**：接管要求数据库可用、替代 worker 存活且还有领取次数。检查点之前的调用可能重做。快照保留 24 小时。单机故障演练没有测量数据库故障转移或生产恢复时间。
- **追问路径**：定位 `claim` 与 `process` 的租约边界，再从 `run_events` 追到 `replay_run` 和前端 `runReducer`。说明重读已有运行与重发问题的差别。[队列](../packages/agent/run_queue.py) · [Worker](../apps/api/worker.py) · [检查点](../packages/agent/persistence.py) · [事件](../apps/api/events.py) · [前端状态](../apps/web/src/runEvents.ts)

## 最值得讲的失败

冻结最终集首跑时，原始知识问答只通过 2/20。报告将其中 16 条失败归类为 mock 行为问题，2 条归类为检索未命中。最终集总数 60，混合验收通过 20/60，其中 18 条通过共享边界夹具；另有 22 条缺少对应验证路径。真正需要纠正的是对验证范围的判断。开发集的来源命中表现不能外推为最终集答案质量。保留首跑结果，按覆盖、mock 行为和检索问题分别定位，后续才有可比较的复评基线。[冻结结果及逐例记录](../reports/day-50-frozen-baseline.json)

如果面试官追问真实 API，Day 3 的两次请求均收到 HTTP 429，第二次识别出额度耗尽。修复的是错误分类，并用注入响应验证；当时没有真实成功答案。这段历史不能证明当前账户额度。[真实调用记录](../docs/devlog/2026-11-01-day-03.md) · [适配器](../packages/agent/providers.py)

## 我做了什么、AI 做了什么、怎么验

回答时各说一件可指到证据的事。先讲自己选择或复核的方案及理由，再说明 AI 实际参与的工作，例如起草对照方案、生成实现或整理日志。最后打开对应提交、失败样例、断言或原始报告，说明自己亲自做过的验证。仓库能证明实现及已记录的测试结果，个人口述与贡献分工由本人确认。
