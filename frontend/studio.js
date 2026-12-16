// Project assistant, release checks and alternate workflow view.
let thread = [],
  assistantEpoch = 0,
  release,
  board = false,
  deep = true;
function resetStudio() {
  assistantEpoch++;
  thread = [];
  release = null;
  board = false;
  deep = true;
}
function ribbon() {
  const mesh = Array.from(
    { length: 38 },
    (_, i) =>
      `<path d="M0 ${120 + i * 2} C 145 ${230 - i * 3} 232 ${-66 + i * 3} 390 ${73 + i * 2} S 600 ${150 - i * 5} 780 ${25 + i * 3}" />`,
  ).join("");
  return `<svg class="ribbon" aria-hidden="true" viewBox="0 0 740 180" preserveAspectRatio="none"><defs><linearGradient id="silk"><stop stop-color="white" stop-opacity="0"/><stop offset=".45" stop-color="#bdb5ff" stop-opacity=".55"/><stop offset=".83" stop-color="#cfffff" stop-opacity=".97"/><stop offset="1" stop-color="white" stop-opacity=".16"/></linearGradient></defs><g stroke="url(#silk)" fill="none" stroke-width=".95">${mesh}</g></svg>`;
}
const gem = () =>
  `<span class="gem" aria-hidden="true"><svg viewBox="0 0 64 64"><path fill="white" d="M32 3C36 23 41 28 61 32C41 36 36 41 32 61C28 41 23 36 3 32C23 28 28 23 32 3Z"/><circle cx="51" cy="12" r="4" fill="#e8ffff"/></svg></span>`;
function pulse() {
  const n = count(rows, (r) => openRow(r) && urgent(r));
  return `<section class="pulse">${ribbon()}<div class="summary"><div class="overline">${icon("Sparkles", 16)} TRACEKIT　/　项目速览</div>
 <h2>${esc(me.name)}，${n ? `有 ${n} 项高优先级问题待跟进` : "暂无未关闭的高优先级问题"}</h2>
 <p>${count(rows, pending)} 项待分诊　·　${count(rows, (r) => r.state == "待验证")} 项待验证　·　${count(rows, mine)} 项我的任务</p></div>
 <button class="consult" data-page="ai">${icon("Sparkles", 17)}问问项目助手 ${icon("ArrowRight", 16)}</button></section>`;
}
function starters() {
  const example = rows.filter(openRow).sort(riskSort)[0] || rows[0];
  const list = [
    ["TriangleAlert", "排查风险", "哪些问题最紧急？"],
    ["ListChecks", "我的工作", "我的任务有哪些？"],
    ["BookOpen", "操作指引", "如何导入 GitHub 上的 Issue？"],
    [
      "Bug",
      "工单分析",
      example ? `#${example.id} 为什么是这个优先级？` : "平台如何自动分类？",
    ],
  ];
  return `<div class="starter">${list.map(([ic, label, q]) => `<button data-ask="${q}">${icon(ic, 21)}<span><b>${label}</b>${q}</span>${icon("ArrowUpRight", 15)}</button>`).join("")}</div>`;
}
function conversation() {
  if (!thread.length)
    return `<div class="welcome">${gem()}<h1>想了解项目的哪一部分？</h1><p>可查询当前项目的工单、风险和解决方案，也能询问平台操作。</p>${starters()}</div>`;
  return thread
    .map(
      (
        { q, res, error },
        i,
      ) => `<div class="turn"><p class="question">${esc(q)}</p>
 <div class="response">${gem()}<div>${
   res
     ? `<div class="origin">${esc(res.source)}</div><div class="answer">${esc(res.answer)}</div>
 ${res.refs.map((r) => `<button class="ref" data-id="${r.id}">${pri(r.priority)}<b>#${r.id}</b><span>${esc(r.title)}</span><small>${r.state} · ${esc(r.owner)}</small>${icon("ChevronRight", 15)}</button>`).join("")}
 ${res.suggestion ? `<div class="advice"><strong>${icon("Sparkles", 15)} 千问 · 参考建议</strong><div class="answer">${esc(res.suggestion)}</div></div>` : ""}
 ${res.warning ? `<p>${esc(res.warning)}</p>` : ""}
 <div class="follow"><button data-copy="${i}">${icon("Copy", 14)}复制</button>${res.focus ? `<button data-ask="#${res.focus} 怎么排查，有类似案例吗？">排查 #${res.focus}</button>` : ""}<button data-page="release">发布检查 ${icon("ArrowRight", 13)}</button></div>`
     : error
       ? `<p>${esc(error)}</p><button data-ask="${esc(q)}">重试</button>`
       : `<span class="thinking">${deep && info.ai ? "正在核对项目记录并在本机生成建议…" : "正在查找项目记录…"}</span>`
 }</div></div></div>`,
    )
    .join("");
}
function chatPanel() {
  const busy = thread.some((x) => !x.res && !x.error);
  return `<section class="chat card"><div id="history" aria-live="polite">${conversation()}</div>
 <div class="chatbottom"><form id="ask"><textarea maxlength="500" rows="2" name="question" required aria-label="向项目助手提问" placeholder="输入项目问题，或用 #编号 指定工单…"></textarea><div class="flex">
 ${info.ai ? `<label class="deep"><input type="checkbox" id="deep" ${deep ? "checked" : ""}>千问 1.5B · 本机推理</label>` : `<small>离线检索 · 可运行「安装本地AI.bat」启用千问</small>`}
 <div class="spacer"></div><button class="primary" ${busy ? "disabled" : ""}>${icon("Send", 16)}发送</button></div></form>
 <small>仅查询当前项目 · 对话保留在当前页面 · 生成建议请核实</small></div></section>`;
}
function positionChat() {
  const box = $("#history");
  if (!box) return;
  box.scrollTop = box.scrollHeight;
  if (!matchMedia("(max-width:760px)").matches)
    $("#ask textarea").focus({ preventScroll: true });
}
async function ask(q) {
  modal.close();
  if (page != "ai") await go("ai");
  if (!q.trim() || page != "ai" || thread.some((x) => !x.res && !x.error))
    return;
  const epoch = assistantEpoch,
    prev = thread.at(-1),
    next = { q };
  thread.push(next);
  if (thread.length > 24) thread.shift();
  render();
  try {
    next.res = await api(url("ask"), {
      question: q.trim(),
      previous: prev?.q || "",
      focus: prev?.res?.focus ?? null,
      deep: info.ai && deep,
    });
  } catch (e) {
    next.error = e.message;
  }
  if (epoch == assistantEpoch && page == "ai") {
    const draft = $("#ask textarea")?.value;
    render();
    if (draft) $("#ask textarea").value = draft;
  }
}
function releaseView() {
  const r = release;
  const cards = r.groups
    .map((g, i) => {
      const rowsForGroup = rows
        .filter((x) => g.ids.includes(x.id))
        .sort(riskSort);
      return `<section class="card checkpoint"><div class="bar"><h2><span class="signal sig${i}"></span>${g.label} <small>${g.ids.length}</small></h2></div>
 <p>${["逐项确认影响面和恢复方案，再评估是否发布。", "确认处理人与回归安排，跟踪剩余风险。", "逐项核对阻塞原因，补全缺失的复现信息。", "检查开发方案并安排测试，避免遗漏验证。"][i]}</p>
 <div class="checklist">${rowsForGroup.map((x) => `<button class="ref" data-id="${x.id}">${pri(x.priority)}<b>#${x.id}</b><span>${esc(x.title)}</span><small>${esc(username(x.owner))}</small>${icon("ChevronRight", 14)}</button>`).join("") || `<div class="clear">${icon("CircleCheckBig")} 暂无此类工单</div>`}</div></section>`;
    })
    .join("");
  return `<section class="pulse">${ribbon()}<div class="summary"><div class="overline">${icon("Radar")} RELEASE CHECK　/　${fmt(r.asof)}</div><h2>${r.label}</h2><p>近 7 天新增 ${r.added} 条，关闭 ${r.done} 条，当前未关闭 ${r.active} 条。</p></div><button class="consult" data-ask="帮我总结本周的发布风险">${icon("Sparkles")}解读风险</button></section>
 <div class="checkgrid">${cards}</div><p class="muted">同一工单可能触发多项检查。检查结果仅供参考，不会执行发布操作。</p>`;
}
function weekly() {
  const r = release,
    name = info.projects.find((x) => x.id == project).name;
  const safe = (t) =>
    t
      .replaceAll("\n", " ")
      .replaceAll("\r", " ")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll("[", "&#91;");
  const lines = (list) =>
    list
      .map(
        (x) =>
          `- #${x.id} · ${x.priority} · ${x.state} · ${safe(username(x.owner))} · ${safe(x.title)}`,
      )
      .join("\n") || "无";
  download(
    "tracekit-weekly.md",
    `# ${safe(name)} · 近七天简报

生成于 ${fmt(r.asof, true)}

近七天新增 ${r.added} 条，当前有效关闭 ${r.done} 条。全项目 ${r.total} 条，仍有 ${r.active} 条未关闭。

## 发布检查

${r.label}。同一工单可能触发多项检查。

${r.groups.map((g) => `### ${g.label}（${g.ids.length}）\n\n${lines(rows.filter((x) => g.ids.includes(x.id)))}`).join("\n\n")}

## 近七天已关闭

${lines(rows.filter((x) => x.closed >= r.asof - 604800))}`,
  );
}
function kanban(data) {
  return `<div class="kanban">${info.states
    .map((s) => {
      const subset = data.filter((x) => x.state == s).sort(riskSort);
      return `<div class="lane"><div>${statusTag(s)}<small>${subset.length}</small></div>${subset.map((x) => `<button data-id="${x.id}"><div>${pri(x.priority)} <small>#${x.id}</small></div><b>${esc(x.title)}</b><div>${kind(x.kind)}${avatar(x.owner)}</div></button>`).join("") || "<p>暂无工单</p>"}</div>`;
    })
    .join("")}</div>`;
}
function studioAction() {
  if (page == "ai")
    return `<button class="outline" data-action="clearChat">${icon("Plus", 15)}新对话</button>`;
  if (page == "release")
    return `<button class="outline" data-action="weekly">${icon("Download", 15)}下载周报</button>`;
  return `<div class="viewtools">${["list", "mine"].includes(page) ? `<button data-action="board" class="outline">${icon(board ? "ListChecks" : "PanelsTopLeft", 16)}${board ? "列表" : "看板"}</button>` : ""}<button class="outline" data-action="export">${icon("Download", 16)}导出 CSV</button></div>`;
}
document.addEventListener("keydown", (e) => {
  if (
    e.target.matches("#ask textarea") &&
    e.key == "Enter" &&
    !e.shiftKey &&
    !e.isComposing
  ) {
    e.preventDefault();
    if (!$("#ask button").disabled) $("#ask").requestSubmit();
  }
});
document.addEventListener("change", (e) => {
  if (e.target.id == "deep") deep = e.target.checked;
});
