# SupportOps Agent 求职证据映射

2026-12-27 抽样 10 份雇主或招聘方发布的 JD。以仓库已展示的能力筛选 Applied AI、Agent 后端、评测工程三类技术要求。地域、工作许可、年资和个人贡献待本人核对，岗位开放状态以招聘页为准。以下是技术对照样本，资深和专家岗位主要用于定位缺口。

**已证明**表示仓库有可复现的本地或合成证据。**理解但无实证**表示项目有相应设计或小规模对照，目标环境或规模缺少数据。**待补**表示尚无能支撑该项要求的项目结果。每行选取与本项目关联的要求。

| 来源与岗位 | 已证明 | 理解但无实证 | 待补 |
| --- | --- | --- | --- |
| [Talkdesk · Applied AI Engineer](https://job-boards.greenhouse.io/talkdesk2/jobs/8400416) | 技术支持 Agent 原型、自动测试与演示材料。 [演示](product-demo.md) | 设计上线前验收路径。 [发布预检](devlog/2026-12-18-day-55.md) | 合作伙伴集成与部署反馈。 |
| [Rescale · Software Engineer, Agentic AI Systems](https://jobs.ashbyhq.com/rescale/7000359c-888c-4686-a17f-513a75d883a0/) | Python API、关系库、队列与流式进度。 [架构](architecture.md) | 分析队列、数据库和模型配额在负载增长时的瓶颈。 [设计演练](system-design-exercise.md) | 公有云运行，以及生产 Agent、RAG 和评测经历。 |
| [Glean · AI Engineer, Data and Evals](https://job-boards.greenhouse.io/gleanwork/jobs/4746908005) | 合成数据集、冻结基线、失败分类和 SQL 诊断。 [评测报告](../reports/day-50-frozen-baseline.json) · [SQL](day-54-diagnostics.sql) | 确定性回归接到工作流后如何扩大评测规模。 [CI 定义](../.github/workflows/ci.yml) | 规模化评测服务和生产 OpenTelemetry 运行证据。 |
| [DistantJob · Applied AI Engineer](https://job-boards.greenhouse.io/distantjob/jobs/8941192002) | 带版本过滤的检索与引用、工具调用和人工审批。 [架构](architecture.md) | 用不同配置比较检索质量、延迟和调用数。 [检索消融](../reports/day-43-ablation.json) | 用人工评分校准 LLM 裁判，以及代表性实际用户场景的质量与成本。 |
| [Teak · Senior AI Engineer](https://jobs.ashbyhq.com/teak/1470cedd-41cf-4fa4-99fb-74ff246aa453) | 用版本化资料支撑可回查引用，有人确认的写操作。 [演示](product-demo.md) | 第二角色的效果和代价，已有小型 mock 对照。 [核验对照](../reports/day-46-verifier.json) | 生产多模型编排和受合规约束的退款流程证据。 |
| [GitLab · Intermediate Backend Engineer, AI Platform Evaluations](https://job-boards.greenhouse.io/gitlab/jobs/8973357002) | Python 工具、端到端流程检查和冻结评测报告。 [评分与基线](../reports/day-50-frozen-baseline.json) | 同一数据切片上比较本地策略并解释指标。 [消融报告](../reports/day-43-ablation.json) | 多供应商真实模型基准与真实开发数据集。 |
| [Beyondsoft · AI Engineer](https://jobs.ashbyhq.com/beyondsoft/a487cc9b-d60a-4421-8770-e49d58e9202a) | FastAPI、Agent 安全写入与含 pgvector 的检索实验。 [架构](architecture.md) | 按延迟和覆盖证据比较数据或检索路径。 [消融报告](../reports/day-43-ablation.json) | 企业系统集成与面向客户的扩展性数据。 |
| [CodeRoad · Agentic AI Engineer](https://job-boards.greenhouse.io/coderoad/jobs/4406476009) | LangGraph 持久状态、受控 MCP 只读传输、权限反例。 [架构](architecture.md) | 本地写入保护和故障恢复如何延伸至接入外部工具的系统。 [恢复复盘](day-42-reliability.md) | 生产级跨组织集成、真实模型安全评测和运行维护。 |
| [Pivot Point Solutions · Expert AI Engineer, LLMOps and Evaluation](https://job-boards.greenhouse.io/pivotpointsolutions/jobs/4560971009) | Agent 工具与权限回归、冻结集逐例报告。 [权限反例](../reports/day-32-validation.json) · [冻结报告](../reports/day-50-frozen-baseline.json) | 从可重复首跑迈向持续评估和发布门禁。 [CI 定义](../.github/workflows/ci.yml) | 企业级 LLMOps、人工校准及生产可观测性。 |
| [Fervo Energy · Agentic AI Engineer](https://job-boards.greenhouse.io/fervoenergy/jobs/4528771009) | Python FastAPI、LangGraph、pgvector、MCP 与 Compose 技术样例。 [架构](architecture.md) | 结构化追踪、成本预算及云生产接入的验证路径。 [发布草案](release-v1.0.0-draft.md) | Azure 生产部署、企业身份系统与事故处理证据。 |

用于投递时，把最相近的项目证据和你的实际贡献放在简历第一条。GitLab 与 Glean 样本适合练评测叙述，Talkdesk 与 CodeRoad 样本适合练支持场景和工具边界，Rescale 与 Beyondsoft 样本适合练后端恢复叙述。 [简历条目备忘](project-interview.md)

## 未来两周补强

| 时间 | 工作与完成证据 |
| --- | --- |
| 第 1 周 · 工作日 1–2 | 给冻结报告中 22 条覆盖缺口逐条标记运行入口、所需数据和预期断言。为无法验证的案例写出具体依赖。 |
| 第 1 周 · 工作日 3–4 | 选三个不同类别的缺口做最小可复跑夹具。保存命令、逐例结果、覆盖口径及未通过原因。 |
| 第 1 周 · 工作日 5 | 独立复现 TTL 等待锁边界，写回归与修复，复核正常命中、精确到期与淘汰。提交证据可单独审查。 |
| 第 2 周 · 工作日 6–7 | 在独立数据库运行诊断 SQL，并保存领取查询的执行计划和受理、完成延迟口径。在相同样例下对比结果。 |
| 第 2 周 · 工作日 8 | 编写真实模型小样本对照协议，事先写明题目、评分、费用上限与停止条件。只有取得独立授权和预算后才执行。 |
| 第 2 周 · 工作日 9–10 | 用 90 秒讲解和三条简历描述做一次录音复盘，完成一轮 30 分钟追问。记录答错点、证据位置和待补项。 |

## 30 分钟模拟面试

每题由本人先讲，评审再追问代码入口、数据分母和结论范围。以下为题单及计时，现场作答与评分待进行。

| 时间 | 主问题与追问 |
| --- | --- |
| 0–4 分钟 | 用 90 秒说明项目，再演示从产品 2.0 引用到工单详情。哪条业务断言可以用测试证明？ |
| 4–10 分钟 | 为什么选择 BM25 默认？17/17 的分母是什么？为什么冻结集原始问答只有 2/20？ |
| 10–16 分钟 | 提交后丢失响应该怎么重试？用审批绑定、事务和回执说明。谁负责冲突判定？ |
| 16–22 分钟 | worker 退出与浏览器断线各怎么恢复？100 倍流量下先看哪三项数据？解释 TTL 等待锁的边界。 |
| 22–28 分钟 | 冻结集首跑怎样定位失败？哪些用例依赖共享夹具？下一次对照怎样记录真实模型成本和人工判定？ |
| 28–30 分钟 | 重做会删掉哪项复杂度？保留哪项设计？报出支撑结论的一处仓库证据。 |

复盘时给每题记录证据、遗漏和下一次改进。现场答案以个人的真实分工和可展示结果为准。 [项目复盘](project-retrospective.md) · [演示与讲解](product-demo.md)
