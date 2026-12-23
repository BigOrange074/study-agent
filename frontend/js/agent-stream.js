// 共享的"调用 NDJSON 流式接口 + 渲染工具调用动画卡片"逻辑。
//
// onboarding.html（学习规划）和 index.html（学习工作台）都会调用后端的 */stream 接口
// （api/streaming.py 的 make_stream_endpoint），对话里需要一样的"正在调用哪个工具"动画，
// 这里抽成一份，两个页面都 `<script type="module">` 引入，不用各自维护一份。

export const escHtml = s =>
  String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

export const safeUrl = u => (/^https?:\/\//i.test(u || "") ? u : "#");

export const fmtMs = ms => (ms >= 1000 ? (ms / 1000).toFixed(1) + "s" : ms + "ms");

// 每个页面可以在调用处用 {...TOOL_META, 自己的工具: {...}} 追加/覆盖，未命中的工具用通用图标兜底。
export const TOOL_META = {
  clarifier: { icon: "🧠", name: "ClarifierAgent", hint: "DeepSeek 判断信息是否足够" },
  plan_search: { icon: "🧭", name: "检索规划", hint: "DeepSeek 规划检索关键词" },
  user_context: { icon: "👤", name: "用户画像", hint: "读取用户背景（模拟数据）" },
  youtube_search: { icon: "▶️", name: "YouTube 搜索", hint: "YouTube Data API" },
  xiaohongshu_search: { icon: "📕", name: "小红书搜索", hint: "Apify 爬虫" },
  local_xhs_search: { icon: "📕", name: "小红书搜索", hint: "本机 Chrome 抓取 / 本地缓存" },
  mock_search: { icon: "🗂️", name: "模拟检索", hint: "离线模拟数据" },
  annotate: { icon: "✍️", name: "资源点评", hint: "DeepSeek 结合用户情况点评" },
  goal_planner: { icon: "🗺️", name: "GoalPlannerAgent", hint: "DeepSeek 制定学习步骤" },
  tutor: { icon: "🎓", name: "TutorAgent", hint: "DeepSeek 结合当前计划回答" },
};

/** POST 一个 NDJSON 流式接口：每行一个事件，"tool" 事件实时回调，最终返回 "result" 事件的 data。 */
export async function streamNdjson(path, body, onToolEvent) {
  const res = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok || !res.body) {
    const data = await res.json().catch(() => ({}));
    const detail = Array.isArray(data.detail) ? data.detail.map(d => d.msg).join("；") : data.detail;
    throw new Error(detail || `请求失败（HTTP ${res.status}）`);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "", result = null;
  for (;;) {
    const { value, done } = await reader.read();
    if (value) buf += decoder.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, i).trim();
      buf = buf.slice(i + 1);
      if (!line) continue;
      const ev = JSON.parse(line);
      if (ev.event === "tool") onToolEvent(ev);
      else if (ev.event === "result") result = ev.data;
      else if (ev.event === "error") throw new Error(ev.detail || "服务出错");
    }
    if (done) break;
  }
  if (!result) throw new Error("连接中断，没有收到结果");
  return result;
}

/**
 * 渲染一张"工具调用动画"卡片（转圈 → 逐个工具完成/失败 → 整体折叠），插入 containerEl。
 * scrollDown 在每次更新后调用，让调用方决定怎么滚动。toolMeta 默认用上面的 TOOL_META，
 * 页面可以传 {...TOOL_META, 自己的键: {...}} 来扩展。
 * 返回 { onEvent, finish(ok, summary) }：onEvent 喂给 streamNdjson 的 onToolEvent，
 * finish 在流结束后调用一次，标记整张卡片成功/失败。
 */
export function createToolsCard(containerEl, title, scrollDown, toolMeta = TOOL_META) {
  const card = document.createElement("div");
  card.className = "tools";
  card.innerHTML = `
    <button class="tools-head" type="button">
      <span class="spark"><span></span></span>
      <span class="tools-title"></span>
      <span class="tools-meta">0.0s</span>
      <span class="tools-caret">▾</span>
    </button>
    <div class="tools-list"><div class="tool run" data-placeholder>
      <div class="tool-ico">⏳</div>
      <div class="tool-main"><div class="tool-top"><span class="tool-label shimmer">正在连接后端…</span></div></div>
    </div></div>`;
  card.querySelector(".tools-title").textContent = title;
  containerEl.appendChild(card);
  scrollDown();

  const list = card.querySelector(".tools-list");
  const meta = card.querySelector(".tools-meta");
  const started = performance.now();
  const timer = setInterval(() => { meta.textContent = ((performance.now() - started) / 1000).toFixed(1) + "s"; }, 100);
  const nodes = {};
  let count = 0;

  card.querySelector(".tools-head").addEventListener("click", () => {
    if (card.classList.contains("done") || card.classList.contains("failed")) card.classList.toggle("collapsed");
  });

  function onEvent(ev) {
    list.querySelector("[data-placeholder]")?.remove();
    const m = toolMeta[ev.tool] || { icon: "🔧", name: ev.tool, hint: "" };
    let node = nodes[ev.id];
    if (!node) {
      count += 1;
      node = document.createElement("div");
      node.innerHTML = `<div class="tool-ico">${m.icon}</div>
        <div class="tool-main">
          <div class="tool-top"><span class="tool-label"></span><span class="tool-state"></span></div>
          <div class="tool-detail"></div>
          <div class="tool-result"></div>
        </div>`;
      node.querySelector(".tool-label").textContent = ev.label || m.name;
      const det = node.querySelector(".tool-detail");
      det.innerHTML = (m.hint ? escHtml(m.hint) : "") + (ev.detail ? ` · <code>${escHtml(ev.detail)}</code>` : "");
      det.title = ev.detail || "";
      list.appendChild(node);
      nodes[ev.id] = node;
    }
    const state = node.querySelector(".tool-state");
    const result = node.querySelector(".tool-result");
    if (ev.status === "start") {
      node.className = "tool run";
      state.textContent = "调用中…";
      result.innerHTML = `<span class="shimmer">等待返回</span>`;
    } else if (ev.status === "done") {
      node.className = "tool ok";
      state.textContent = "✓ " + fmtMs(ev.elapsed_ms || 0);
      result.textContent = ev.result || "完成";
    } else {
      node.className = "tool err";
      state.textContent = "✗ " + fmtMs(ev.elapsed_ms || 0);
      result.textContent = ev.result || "失败";
    }
    scrollDown();
  }

  function finish(ok, summary) {
    clearInterval(timer);
    list.querySelector("[data-placeholder]")?.remove();
    const secs = ((performance.now() - started) / 1000).toFixed(1);
    card.classList.add(ok ? "done" : "failed");
    card.querySelector(".tools-title").textContent = summary || (ok ? `已调用 ${count} 个工具` : "调用失败");
    meta.textContent = `${count} 个工具 · ${secs}s`;
    if (ok) card.classList.add("collapsed");
  }
  return { onEvent, finish };
}
