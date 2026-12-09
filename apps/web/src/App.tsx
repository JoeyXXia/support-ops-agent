import { api } from "./api";
import { parseRoute, runHash, ticketHash, creationLabel } from "./navigation";
import type { Route } from "./navigation";
import {
  CitationPanel,
  HistoryPage,
  Navigation,
  TicketPage,
} from "./detailPanels";
import { initialView, runReducer, decodeEvent, streamTypes } from "./runEvents";
import type { Run } from "./runEvents";
import { useEffect, useReducer, useState } from "react";
import type { FormEvent } from "react";

function Workspace({
  route,
  visitor = false,
}: {
  route: Route;
  visitor?: boolean;
}) {
  const [question, setQuestion] = useState(
    visitor
      ? "starter配额是多少？"
      : "CloudDesk ws-alpha升级后一直返回429，帮我排查原因。",
  );
  const [ticketDraft, setTicketDraft] = useState(false);
  const [knowledge, setKnowledge] = useState(visitor);
  const [version, setVersion] = useState(visitor ? "2.0" : "");
  const [view, dispatch] = useReducer(runReducer, initialView);
  const { run, error } = view;
  const setRun = (value: Run | null) =>
    dispatch({ type: "loaded", run: value });
  const setError = (message: string) => dispatch({ type: "error", message });
  const [busy, setBusy] = useState(false);

  const [retry, setRetry] = useState(0);
  useEffect(() => {
    if (route.kind !== "run" && route.kind !== "citation") return;
    let active = true;
    setBusy(true);
    api<Run>(`/runs/${route.id}`)
      .then((value) => {
        if (active) setRun(value);
      })
      .catch((e) => {
        if (active) setError(e instanceof Error ? e.message : "读取运行失败。");
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!run || !["queued", "running"].includes(run.status)) return;
    let active = true;
    let ended = false;
    const id = run.id;
    dispatch({ type: "connect" });
    const source = new EventSource(`/api/runs/${id}/events`);
    const watchdog = setTimeout(() => {
      if (!active || ended) return;
      ended = true;
      clearTimeout(watchdog);
      source.close();
      setError(
        "实时反馈等待已达3分钟；后台任务可能继续，请显式重新查询当前运行。",
      );
    }, 180000);

    source.onopen = () => {
      if (active) dispatch({ type: "open" });
    };
    for (const type of streamTypes) {
      source.addEventListener(type, (message) => {
        if (!active || ended) return;
        try {
          const event = decodeEvent((message as MessageEvent).data, type, id);
          dispatch({ type: "event", event });
          if (
            ["run.finished", "approval.required", "stream.error"].includes(type)
          ) {
            ended = true;
            clearTimeout(watchdog);
            source.close();
          }
          if (type === "stream.error" && event.data.code === "unauthorized")
            window.dispatchEvent(new Event("supportops-unauthorized"));
        } catch {
          ended = true;
          clearTimeout(watchdog);
          source.close();
          setError("实时事件格式错误，请重新查询当前运行。");
        }
      });
    }
    source.onerror = () => {
      if (!active || ended) return;
      if (source.readyState !== EventSource.CLOSED) {
        dispatch({ type: "reconnect" });
        return;
      }
      ended = true;
      clearTimeout(watchdog);
      setError("实时连接已中断，请重新查询当前运行。");
      void api("/session").catch(() => {});
    };
    return () => {
      active = false;
      ended = true;
      clearTimeout(watchdog);
      source.close();
    };
  }, [run?.id, retry]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || !question.trim()) return;
    setBusy(true);
    setError("");
    setRun(null);
    try {
      const created = await api<Run>("/runs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question,
          knowledge,
          ticket_draft: ticketDraft,
          product_version: knowledge ? version || null : null,
        }),
      });
      setRun(created);
      window.location.hash = runHash(created.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "提交失败。");
    } finally {
      setBusy(false);
    }
  }
  async function decide(approve: boolean) {
    if (!run?.proposed_action?.payload_digest || busy) return;
    setBusy(true);
    setError("");
    try {
      const current = await api<Run>(
        `/approvals/${run.proposed_action.approval_id}/${approve ? "approve" : "reject"}`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            run_id: run.id,
            payload_digest: run.proposed_action.payload_digest,
          }),
        },
      );
      setRun(current);
      setRetry((value) => value + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : "审批请求失败。");
    } finally {
      setBusy(false);
    }
  }

  async function reloadCurrent() {
    if (!run || busy) return;
    setBusy(true);
    setError("");
    try {
      setRun(await api<Run>(`/runs/${run.id}`));
      setRetry((v) => v + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : "读取运行失败。");
    } finally {
      setBusy(false);
    }
  }

  const running =
    !!run &&
    ["queued", "running"].includes(run.status) &&
    view.transport !== "error";
  const labels: Record<string, string> = {
    queued: "等待执行",
    running: "运行中",
    completed: "完成",
    awaiting_approval: "等待审批",
    interrupted: "需要显式恢复",
    failed: "失败",
    stopped: "已停止",
    cancelled: "已取消",
  };
  if (route.kind === "history") return <HistoryPage />;
  if (route.kind === "ticket" && !visitor) return <TicketPage id={route.id} />;
  if (route.kind === "invalid")
    return (
      <main>
        <Navigation />
        <p role="alert">链接无效，请从历史运行选择详情。</p>
      </main>
    );
  return (
    <main>
      <header>
        <span className="brand">SupportOps Agent</span>
        <span className="badge">
          {visitor ? "实跑 · Mock 模型" : "本地 mock"}
        </span>
      </header>
      <Navigation />
      {route.kind === "compose" && (
        <>
          <section className="intro">
            <p className="eyebrow">CLOUDDESK / 技术支持</p>
            <h1>
              让每一次排障，
              <br />
              都有据可查。
            </h1>
            <p className="summary">输入问题，查看只读工具步骤和排障结果。</p>
          </section>
          <section className="card">
            <h2>{knowledge ? "文档引用演示" : "429 排障演示"}</h2>
            <p className="muted">
              {knowledge
                ? "可查询配额、升级、401、分钟限流或月额度的固定示例。"
                : "当前为固定 ws-alpha 场景的确定性 mock。"}
            </p>
            <form onSubmit={submit}>
              {!visitor && (
                <>
                  <label>
                    <input
                      type="checkbox"
                      checked={knowledge}
                      onChange={(event) => {
                        setKnowledge(event.target.checked);
                        setTicketDraft(false);
                      }}
                    />
                    使用文档引用演示
                  </label>
                  <label>
                    <input
                      type="checkbox"
                      checked={ticketDraft}
                      onChange={(event) => {
                        setTicketDraft(event.target.checked);
                        setKnowledge(false);
                      }}
                    />
                    生成待审核工单草稿（需启用持久化模式）
                  </label>
                </>
              )}
              {knowledge && (
                <label>
                  产品版本
                  <select
                    value={version}
                    onChange={(event) => setVersion(event.target.value)}
                  >
                    <option value="">请选择版本</option>
                    <option value="1.0">1.0</option>
                    <option value="2.0">2.0</option>
                  </select>
                </label>
              )}
              <label htmlFor="question">你的问题</label>
              <textarea
                id="question"
                value={question}
                maxLength={2000}
                rows={3}
                onChange={(e) => setQuestion(e.target.value)}
                required
              />
              <button disabled={busy || running || !question.trim()}>
                {busy ? "提交中…" : running ? "排查中…" : "开始排查"}
              </button>
            </form>
          </section>
        </>
      )}
      {busy && !run && <p role="status">正在读取运行…</p>}
      {error && (
        <section className="card" role="alert">
          <p className="error">{error}</p>
          {run && (
            <button disabled={busy} onClick={reloadCurrent}>
              重新查询当前运行
            </button>
          )}
        </section>
      )}
      {run && (
        <div className="run-layout">
          <section className="card" aria-live="polite">
            <h2>运行：{labels[run.status] || run.status}</h2>
            {run.request_id && (
              <p className="muted">请求 ID：{run.request_id}</p>
            )}
            <p className="muted">
              ID：{run.id} · {run.mode} · 实时连接：
              {
                {
                  idle: "未连接",
                  connecting: "连接中",
                  open: "已连接",
                  closed: "已结束",
                  error: "已中断",
                }[view.transport]
              }
            </p>
            <p className="muted">{creationLabel(run.created_at)}</p>
            <ol>
              {run.events.map((e, i) => (
                <li key={i}>
                  步骤 {e.step} · {describeEvent(e)}
                </li>
              ))}
            </ol>
            {run.answer && <p className="answer">{run.answer}</p>}
            {run.proposed_action && (
              <section className="action-draft" aria-label="待审核工单草稿">
                <h3>待审核工单草稿</h3>
                <dl>
                  <dt>目标租户</dt>
                  <dd>{run.proposed_action.tenant_id}</dd>
                  <dt>工作区</dt>
                  <dd>{run.proposed_action.params.workspace_id}</dd>
                  <dt>动作</dt>
                  <dd>创建工单</dd>
                  <dt>标题</dt>
                  <dd>{run.proposed_action.params.title}</dd>
                  <dt>内容</dt>
                  <dd style={{ whiteSpace: "pre-wrap" }}>
                    {run.proposed_action.params.description}
                  </dd>
                  <dt>状态</dt>
                  <dd>
                    {{
                      pending: "待批准",
                      approved: "已批准",
                      rejected: "已拒绝",
                      executed: "已执行",
                    }[run.proposed_action.status] || run.proposed_action.status}
                  </dd>
                  {run.proposed_action.expires_at && (
                    <>
                      <dt>审批有效期至（北京时间）</dt>
                      <dd>
                        {new Date(
                          run.proposed_action.expires_at,
                        ).toLocaleString("zh-CN", {
                          timeZone: "Asia/Shanghai",
                        })}
                      </dd>
                    </>
                  )}
                </dl>
                {run.status === "awaiting_approval" &&
                  run.proposed_action.payload_digest && (
                    <>
                      <p>
                        确认后将在以上工作区创建一张工单；拒绝不会创建工单。
                      </p>
                      <button disabled={busy} onClick={() => decide(true)}>
                        {busy ? "正在提交审批…" : "批准并创建工单"}
                      </button>{" "}
                      <button disabled={busy} onClick={() => decide(false)}>
                        拒绝草稿
                      </button>
                    </>
                  )}
              </section>
            )}
            {run.ticket && (
              <p>
                工单 ID：{run.ticket.ticket_id} · {run.ticket.title}{" "}
                <a href={ticketHash(run.ticket.ticket_id)}>查看工单当前详情</a>
              </p>
            )}
            {["failed", "stopped"].includes(run.status) && (
              <p className="error">
                执行已结束：{run.reason}。请核对问题或联系开发者。
              </p>
            )}
          </section>
          <CitationPanel
            run={run}
            citationId={
              route.kind === "citation" ? route.citationId : undefined
            }
          />
        </div>
      )}
      <footer>
        CloudDesk为合成演示。身份来自已登录的种子账号。当前服务仅用于本机开发。
      </footer>
    </main>
  );
}

function describeEvent(event: Run["events"][number]): string {
  const label = eventLabel(event);
  return typeof event.duration_ms === "number"
    ? `${label} · ${event.duration_ms.toFixed(1)} ms`
    : label;
}

function eventLabel(event: Run["events"][number]): string {
  if (event.kind === "run.stopped")
    return `停止：${event.reason}，模型 ${event.model_calls} 次、工具 ${event.tool_calls} 次、写入 ${event.write_calls} 次`;
  if (event.kind === "step.started") return "正在处理当前步骤";
  if (event.kind === "tool.started") return `正在调用工具 ${event.tool}`;
  if (event.kind === "retry.scheduled")
    return `${event.tool || event.operation} 第 ${event.attempt} 次失败，${event.delay_seconds} 秒后重试`;
  if (event.kind.endsWith(".error"))
    return `${event.tool || event.kind.split(".")[0]} 失败：${event.code}（尝试 ${event.attempt || 1}）`;
  if (event.kind === "tool.finished" && event.tool === "search_docs")
    return "文档检索完成";
  if (event.kind === "tool.finished")
    return `工具 ${event.tool} ${event.result?.ok === false ? "失败" : "完成"}（${event.call_id}）`;
  return event.kind === "model.finished" ? "模型步骤完成" : event.kind;
}

type Principal = { user_id: string; tenant_id: string; role: string };

export function App() {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const changed = () => setHash(window.location.hash);
    window.addEventListener("hashchange", changed);
    return () => window.removeEventListener("hashchange", changed);
  }, []);

  const [principal, setPrincipal] = useState<Principal | null>(null);
  const [publicDemo, setPublicDemo] = useState<boolean | null>(null);
  const [replay, setReplay] = useState(false);
  const [loading, setLoading] = useState(true);
  const [username, setUsername] = useState("user-alpha");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  useEffect(() => {
    const clear = () => setPrincipal(null);
    window.addEventListener("supportops-unauthorized", clear);
    return () => window.removeEventListener("supportops-unauthorized", clear);
  }, []);
  useEffect(() => {
    let active = true;
    Promise.all([
      api<{ public_demo: boolean }>("/demo"),
      api<Principal>("/session").catch(() => null),
    ])
      .then(([config, principal]) => {
        if (active) {
          setPublicDemo(config.public_demo);
          setPrincipal(principal);
        }
      })
      .catch(() => {})
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);
  async function login(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError("");
    try {
      setPrincipal(
        await api<Principal>("/session", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ username, password }),
        }),
      );
      setPassword("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "登录失败。");
    } finally {
      setPending(false);
    }
  }
  async function joinDemo() {
    setPending(true);
    setError("");
    try {
      setPrincipal(await api<Principal>("/demo/session", { method: "POST" }));
      window.location.hash = "";
    } catch (e) {
      setError(e instanceof Error ? e.message : "访客会话创建失败。");
    } finally {
      setPending(false);
    }
  }
  async function logout() {
    setPending(true);
    setError("");
    try {
      await api("/session", { method: "DELETE" });
      setPrincipal(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "退出失败。");
    } finally {
      setPending(false);
    }
  }
  if (loading)
    return (
      <main>
        <p>读取会话…</p>
      </main>
    );
  if (publicDemo === null)
    return (
      <main>
        <p role="alert">无法读取演示设置，请刷新后重试。</p>
      </main>
    );
  if (publicDemo && replay)
    return (
      <main>
        <h1>回放 · 固定样例</h1>
        <p>问题：Starter 套餐的 API 配额是多少？</p>
        <p>合成公共文档给出的额度是每分钟 60 次、每月 10,000 次。</p>
        <p>来源：套餐与额度，产品 2.0。回放使用预先记录的内容。</p>
        <button onClick={() => setReplay(false)}>返回实跑</button>
      </main>
    );
  if (publicDemo && !principal)
    return (
      <main>
        <h1>SupportOps Agent 访客演示</h1>
        <p>
          实跑使用 Mock 模型查询公共文档。每个访客空间有效 20 分钟，可发起 3
          次运行。
        </p>
        <button onClick={joinDemo} disabled={pending}>
          开始访客会话
        </button>
        <button onClick={() => setReplay(true)}>查看回放</button>
        {error && <p role="alert">{error}</p>}
      </main>
    );
  if (!principal)
    return (
      <main>
        <h1>SupportOps Agent 登录</h1>
        <p>本机种子账号使用管理员配置的独立口令。</p>
        <form onSubmit={login}>
          <label>
            账号
            <select
              value={username}
              onChange={(e) => setUsername(e.target.value)}
            >
              {["user-alpha", "support-alpha", "user-beta", "support-beta"].map(
                (u) => (
                  <option key={u}>{u}</option>
                ),
              )}
            </select>
          </label>
          <label>
            口令
            <input
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          <button disabled={pending}>登录</button>
        </form>
        {error && <p role="alert">{error}</p>}
      </main>
    );
  return (
    <>
      <div style={{ padding: "1rem" }}>
        <span>
          {principal.user_id} / {principal.tenant_id} / {principal.role}
        </span>
        <button onClick={logout} disabled={pending}>
          退出登录
        </button>
        {error && <p role="alert">{error}</p>}
      </div>
      {publicDemo && <button onClick={() => setReplay(true)}>查看回放</button>}
      <Workspace
        key={principal.user_id + hash}
        route={parseRoute(hash)}
        visitor={principal.role === "visitor"}
      />
    </>
  );
}
