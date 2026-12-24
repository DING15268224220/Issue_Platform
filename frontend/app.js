const $ = (s) => document.querySelector(s),
  root = $("#root"),
  modal = $("#modal");
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const icon = (name, size = 18) =>
  `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round">${icons[name] || icons.CircleDot}</svg>`;
const brand = `<div class="brand"><img width="34" src="/assets/logo.svg" alt="">TraceKit</div>`;
const pages = {
  ai: ["AI 项目助手", "Sparkles"],
  release: ["发布检查", "Radar"],
  submitted: ["我提交的", "Send"],
  team: ["成员负载", "Gauge"],
  home: ["项目概览", "LayoutDashboard"],
  list: ["Issue 列表", "CircleDot"],
  mine: ["我的任务", "ListChecks"],
  stats: ["缺陷分析", "ChartNoAxesCombined"],
  cases: ["解决方案库", "BookMarked"],
  events: ["操作日志", "ScrollText"],
  cluster: ["分布式监控", "Activity"],
  versions: ["项目版本", "GitBranch"],
};
const colors = [
  "#6858ed",
  "#349ffc",
  "#ffac45",
  "#24ba95",
  "#ef778b",
  "#98a1b6",
];
const kindIcons = [
  "Bug",
  "Sparkles",
  "Zap",
  "FileText",
  "CircleHelp",
  "CircleDashed",
];
const opts = (arr, val, placeholder = "") =>
  (placeholder ? `<option value="">${placeholder}</option>` : "") +
  arr
    .map((x) => {
      const k = x.id ?? x;
      return `<option value="${esc(k)}" ${String(k) === String(val) ? "selected" : ""}>${esc(x.name ?? x)}</option>`;
    })
    .join("");
const fmt = (t, full = false) => {
  const d = new Date(t * 1000),
    p = (n) => ("0" + n).slice(-2);
  return (
    (full ? d.getFullYear() + "/" : "") +
    `${p(d.getMonth() + 1)}/${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
  );
};
const age = (t) => {
  let m = Math.floor((Date.now() / 1000 - t) / 60);
  return m < 1
    ? "刚刚"
    : m < 60
      ? m + " 分钟前"
      : m < 1440
        ? Math.floor(m / 60) + " 小时前"
        : Math.floor(m / 1440) + " 天前";
};
const count = (rows, fn) => rows.filter(fn).length;
const openRow = (r) => r.state != "已关闭";
const urgent = (r) => r.priority < "P2";
const pending = (r) => r.state == "待分诊";
const lead = () => me?.role == "平台管理者";
const mine = (r) =>
  lead()
    ? pending(r) || r.state == "待验证"
    : r.owner == me.id && ["待处理", "处理中"].includes(r.state);
const pageTitle = (k) =>
  (lead()
    ? { home: "管理总览", mine: "待我审核" }
    : {
        home: "个人工作台",
        list: "相关工单",
        mine: "我的任务",
        cases: "我的解决方案",
      })[k] || pages[k][0];
const username = (id) => info.users.find((u) => u.id == id)?.name || "未分派";
const avatar = (id) =>
  id
    ? `<span class="avatar a${id % 5}">${esc(username(id).slice(0, 1))}</span>`
    : icon("UserRound", 15);
const person = (id) =>
  `<span class="person">${avatar(id)}${esc(username(id))}</span>`;
const kind = (k) =>
  `<span class="kind k${info.types.indexOf(k)}">${icon(kindIcons[info.types.indexOf(k)], 15)}${esc(k)}</span>`;
const statusTag = (s) =>
  `<span class="status s${info.states.indexOf(s)}"><i></i>${esc(s)}</span>`;
const pri = (p) => `<b class="priority ${esc(p)}"><em>▂▄▆</em>${esc(p)}</b>`;
let info,
  me,
  project,
  rows = [],
  logs = [],
  clusterData,
  page = "home",
  filter = {},
  index = 0,
  period = 14,
  current,
  timer,
  revision = 0;
const url = (end) => `/api/projects/${project}/${end}`;
const notice = $("#toast");
function toast(s) {
  (modal.open ? modal : document.body).append(notice);
  notice.textContent = s;
  notice.classList.add("on");
  clearTimeout(timer);
  timer = setTimeout(() => notice.classList.remove("on"), 3400);
}
let booting = null;
async function api(path, data) {
  const multipart = data instanceof FormData;
  const res = await fetch(
    path,
    data
      ? {
          method: "POST",
          headers: multipart ? { "X-TraceKit": "1" } : { "Content-Type": "application/json", "X-TraceKit": "1" },
          body: multipart ? data : JSON.stringify(data),
        }
      : {},
  );
  const text = await res.text();
  let v = null;
  try {
    v = text ? JSON.parse(text) : {};
  } catch {
    v = { error: `服务返回了非 JSON 响应（HTTP ${res.status}），请稍后重试` };
  }
  if (!res.ok) {
    if (res.status === 401 && me) {
      modal.close();
      me = null;
      if (!booting) {
        booting = boot().finally(() => {
          booting = null;
        });
      }
      await booting;
    }
    throw Error(v.error || "请求失败");
  }
  return v;
}
window.addEventListener("unhandledrejection", (e) =>
  toast(e.reason?.message || "请求失败，请稍后重试"),
);
function login(role = "普通用户") {
  root.innerHTML = `<main class="login"><section>${brand}<div class="logincopy"><small>ISSUE INTELLIGENCE</small><h1>Issue 自动分类、缺陷分析<br>与开发辅助系统</h1><p>从问题报告到修复验证，每一步都有据可查。</p></div>
 <div class="art"><span></span><span></span><span>${icon("GitBranch", 72)}</span><b>${icon("Bug", 24)}</b><b>${icon("Check", 26)}</b></div>
 </section><article><div>${brand}<h1>登录工作台</h1>
 <div class="identity" aria-label="登录身份">${["普通用户", "平台管理者"].map((r, i) => `<button data-role="${r}" aria-pressed="${role == r}">${icon(i ? "ShieldCheck" : "UserRound", 17)}${r}</button>`).join("")}</div>
 <p class="hint">${role == "普通用户" ? "提交问题、跟踪反馈，处理分派给你的任务。" : "分派工单、验收方案，查看团队负载和发布风险。"}</p>
 <form id="login"><input type="hidden" name="role" value="${role}"><label>账号<input name="login" placeholder="输入账号" autocomplete="username" required></label><label>密码<input name="password" type="password" placeholder="输入密码" autocomplete="current-password" required></label>
 <button class="primary wide">登录 ${icon("ArrowRight")}</button></form>
 ${
   info.demo.length
     ? `<div class="sep">演示账号 · 点击直接进入</div>
 <div class="demoAccounts">${info.demo.map(([u, n, r], i) => `<button data-demo="${esc(u)}" class="${i ? "" : "administrator"}" title="${esc(r)} · ${esc(u)}"><span class="avatar a${i + 1}">${esc(n[0])}</span><span>${esc(n)}<small>${esc(r)}</small></span>${i ? "" : icon("ShieldCheck")}</button>`).join("")}</div>`
     : ""
 }
 </div></article></main>`;
}
async function boot(id) {
  resetStudio();
  revision++;
  rows = [];
  logs = [];
  current = null;
  modal.close();
  modal.replaceChildren();
  info = await api("/api/session");
  me = info.user;
  if (!me) return login();
  project =
    id ||
    info.projects.find((p) => p.id == localStorage.project)?.id ||
    info.projects[0].id;
  localStorage.project = project;
  await go("home");
}
async function load() {
  let rev = ++revision;
  if (page === "cluster") {
    const state = await api("/api/cluster");
    if (rev !== revision) return false;
    clusterData = state;
    return true;
  }
  const data = await api(url("issues"));
  const sources = page === "versions" ? await api(url("versions")) : null;
  const events = page == "events" ? await api(url("events")) : [];
  const snapshot = page == "release" ? await api(url("release")) : null;
  if (rev != revision) return false;
  if (sources) versionState = sources;
  release = snapshot;
  rows = data;
  logs = events;
  return true;
}
async function go(k, params = {}) {
  modal.close();
  page =
    !lead() && ["events", "release", "stats", "team", "cluster"].includes(k) ? "home" : k;
  filter = params;
  index = 0;
  if (await load()) render();
}
function render() {
  const nav = (k) =>
    `<button class="nav ${page == k ? "active" : ""}" data-page="${k}">${icon(pages[k][1], 19)}${pageTitle(k)}${k == "mine" ? `<small>${count(rows, mine)}</small>` : ""}</button>`;
  const title = pageTitle(page);
  root.innerHTML = `<div id="mask" data-action="menu"></div><aside class="${lead() ? "adminSpace" : "memberSpace"}">${brand}
 <div class="project">${icon("Boxes", 20)}<select id="project" aria-label="切换项目">${opts(info.projects, project)}${lead() ? '<option value="new">＋ 新建项目</option>' : ""}</select>${icon("ChevronDown", 15)}</div>
 <small>${lead() ? "项目管理" : "个人空间"}</small>${nav("home")}${nav("mine")}${lead() ? "" : nav("submitted")}${nav("list")}${nav("versions")}${nav("ai")}
 <small>${lead() ? "分析与审计" : "经验积累"}</small>${lead() ? nav("team") + nav("stats") + nav("release") : ""}${nav("cases")}${lead() ? nav("events") : ""}${lead() && info.cluster ? nav("cluster") : ""}
 <div class="spacer"></div>
 ${lead() ? `<button class="nav" data-action="import">${icon("Download")}导入 GitHub Issues</button>` : ""}
 <div class="account">${avatar(me.id)}<div>${esc(me.name)}<small>${me.role}${info.demo ? " · 演示" : ""}</small></div><button title="退出登录" data-action="logout">${icon("LogOut", 17)}</button></div>
 </aside><div class="main"><header><button data-action="menu" class="mobile" aria-label="菜单">${icon("Menu")}</button><span class="crumb">${esc(info.projects.find((p) => p.id == project).name)} ${icon("ChevronRight", 14)} <strong>${title}</strong></span><div class="spacer"></div>
 <button class="search" data-action="search">${icon("Search", 16)} 搜索 Issue <kbd>Ctrl K</kbd></button><button title="刷新" data-action="refresh">${icon("RefreshCw", 17)}</button>
 <button class="primary" data-action="new">${icon("Plus")}新建 Issue</button></header>
 <main class="content view-${page}"><div class="heading"><h1>${title}</h1>${
   page == "home" || page == "stats"
     ? `<div class="period">${icon("CalendarDays", 16)}<select id="period" aria-label="趋势周期">${opts(
         [7, 14, 30].map((id) => ({ id, name: "近 " + id + " 天" })),
         period,
       )}</select></div>`
     : page === "versions" ? versionActions() : page === "cluster" ? '<span class="cluster-time">全部项目 · 每 5 秒更新</span>' : studioAction()
 }</div>
 ${page === "versions" ? versionsView() : page === "cluster" ? clusterView(clusterData) : page == "team" ? teamView() : page == "ai" ? chatPanel() : page == "release" ? releaseView() : page == "home" ? home() : page == "stats" ? stats() : page == "events" ? events() : listing()}</main></div>`;
  if (page == "ai") positionChat();
  if ($("#results")) results();
}
let checkingCluster = false;
setInterval(async () => {
  if (checkingCluster || page !== "cluster" || !lead() || document.hidden || !$("#cluster")) return;
  checkingCluster = true;
  const rev = revision;
  try {
    const state = await api("/api/cluster");
    if (revision === rev && $("#cluster")) {
      clusterData = state;
      $("#cluster").outerHTML = clusterView(state);
    }
  } catch {
    if ($("#cluster-time")) $("#cluster-time").textContent = "更新失败，当前显示上一次结果";
  } finally {
    checkingCluster = false;
  }
}, 5000);

function clusterView(state) {
  const {web, workers, queue, redis, storage, current, checked} = state;
  const online = (list) => list.filter(n => n.online).length;
  const badge = (ok) => `<span class="node-state ${ok ? "" : "down"}">${ok ? "在线" : "离线"}</span>`;
  const metric = (label, value, ic) => `<div class="card cluster-metric">
    <span>${icon(ic, 19)}${label}</span><strong>${value}</strong></div>`;
  const node = (name, ok, detail) => `<div class="cluster-row">
    <b>${esc(name)}</b><span>${esc(detail)}</span>${badge(ok)}</div>`;
  const reads = redis.hits + redis.misses;
  const ratio = reads ? Math.round(redis.hits * 100 / reads) + "%" : "—";
  return `<div id="cluster">
    <section class="cluster-grid">
      ${metric("Web 在线", online(web) + " / " + web.length, "Laptop")}
      ${metric("Worker 在线", online(workers) + " / " + workers.length, "Layers3")}
      ${metric("缓存命中率", ratio, "Gauge")}
      ${metric("已归档事件", queue.sent, "CheckCheck")}
    </section>
    <section class="cluster-grid pair">
      <article class="card"><h2>Web 节点</h2>
      ${web.map(n => node(n.name, n.online, n.name === current ? "本次请求" : "健康检查")).join("")}
      <p>Nginx 轮询分发，两个节点共享登录状态。</p></article>
      <article class="card"><h2>后台任务</h2>
      ${workers.map(n => node(n.name, n.online, "已归档 " + n.delivered + " 条")).join("")}
      <p>Worker 超过 10 秒未上报心跳时显示离线。</p></article>
      <article class="card"><h2>数据服务</h2>
      ${node("PostgreSQL", true, "工单与操作日志")}
      ${node("Redis", redis.online, redis.online ? redis.hits + " 次命中 / " + reads + " 次读取" : "直接查库")}
      ${node("RustFS", storage, "事件归档")}</article>
      <article class="card"><h2>事件投递</h2>
      ${[["等待投递",queue.pending],["投递成功",queue.sent],["死信",queue.dead]].map(([label,v]) =>
        `<div class="cluster-row"><span>${label}</span><b>${v}</b></div>`).join("")}</article>
    </section>
    <p id="cluster-time">上次更新　${new Date(checked * 1000).toLocaleTimeString("zh-CN")}</p>
  </div>`;
}
const empty = (msg) => `<div class="empty">${icon("Inbox", 30)}${msg}</div>`;
function dates(n) {
  return Array.from({ length: n }, (_, i) => {
    const d = new Date();
    d.setDate(d.getDate() - n + i + 1);
    d.setHours(0, 0, 0, 0);
    return d.getTime() / 1000;
  });
}
function series(data, key, n = period) {
  return dates(n).map((day) =>
    count(data, (r) => r[key] >= day && r[key] < day + 86400),
  );
}
function line(vals, w, h, max, x0 = 0, y0 = 0) {
  const dx = w / (vals.length - 1);
  return vals
    .map((v, i) => {
      const x = x0 + i * dx,
        y = y0 + h - (v * h) / max;
      return i
        ? `C${x - dx * 0.55} ${y0 + h - (vals[i - 1] * h) / max} ${x - dx * 0.45} ${y} ${x} ${y}`
        : `M${x} ${y}`;
    })
    .join(" ");
}
function curve(vals, w, h, max, id, color, base = 0, pad = 0) {
  const d = line(vals, w, h, max, pad, base);
  return `<defs><linearGradient id="c${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${color}" stop-opacity=".22"/><stop offset="100%" stop-color="${color}" stop-opacity=".015"/></linearGradient></defs><path d="${d} L${w + pad} ${h + base} H${pad}Z" fill="url(#c${id})"/><path d="${d}" fill="none" stroke="${color}" stroke-width="2.3" vector-effect="non-scaling-stroke"/>`;
}
function metrics() {
  return `<div class="metrics">${[
    ["Issue 总数", "Layers3", () => true, {}, 0],
    ["待分诊", "Inbox", pending, { state: "待分诊" }, 2],
    [
      "高优先级未关闭",
      "TriangleAlert",
      (r) => urgent(r) && openRow(r),
      { risk: 1 },
      4,
    ],
    ["已关闭", "CircleCheckBig", (r) => !openRow(r), { state: "已关闭" }, 3],
  ]
    .map(([label, ic, fn, f, c], i) => {
      const subset = rows.filter(fn),
        vals = series(subset, i == 3 ? "closed" : "created", period);
      return `<button class="card metric" data-filter='${esc(JSON.stringify(f))}' title="近 ${period} 天按${i === 3 ? "关闭" : "创建"}日期统计当前集合"><span><i style="--c:${colors[c]}">${icon(ic, 17)}</i>${label}</span><strong>${subset.length}</strong><svg class="spark" viewBox="0 0 100 38" preserveAspectRatio="none">${curve(vals, 100, 32, Math.max(1, ...vals), i, colors[c], 3)}</svg></button>`;
    })
    .join("")}</div>`;
}
const dot = (c) => `<i class="dot" style="background:${c}"></i>`;
function trend(data) {
  const a = series(data, "created"),
    b = series(data, "closed"),
    max = Math.ceil(Math.max(1, ...a, ...b) / 4) * 4;
  return `<section class="card trend"><div class="bar"><h2>${page == "stats" ? "缺陷" : "Issue"} 趋势</h2><span>${dot(colors[0])}新增　${dot(colors[3])}关闭</span></div>
 <div class="graph">${[0, 1, 2, 3, 4].map((i) => `<div class="axis" style="bottom:${25 * i}%"><span>${(i * max) / 4}</span></div>`).join("")}
 <svg viewBox="0 0 600 180" preserveAspectRatio="none">${curve(a, 600, 180, max, "a", colors[0])}${curve(b, 600, 180, max, "b", colors[3])}</svg>
 ${dates(period)
   .map(
     (day, i) =>
       `<div class="point" style="left:${(i * 100) / (period - 1)}%;width:${90 / period}%"><b>${fmt(day).slice(0, 5)}　新增 ${a[i]} · 关闭 ${b[i]}</b>${i % Math.ceil(period / 7) == 0 ? `<span>${fmt(day).slice(0, 5)}</span>` : ""}</div>`,
   )
   .join("")}</div></section>`;
}
function donut() {
  let offset = 0;
  const nums = info.types.map((k) => count(rows, (r) => r.kind == k));
  return `<section class="card dist"><h2>类型分布</h2><div class="ringbox"><div class="ring"><svg viewBox="0 0 120 120"><circle cx="60" cy="60" r="50" stroke="#eff1f7"/>${nums
    .map((n, i) => {
      const size = (n * 100) / (rows.length || 1),
        start = offset;
      offset += size;
      return n
        ? `<circle cx="60" cy="60" r="50" stroke="${colors[i]}" pathLength="100" stroke-dasharray="${size == 100 ? 100 : size * 0.98} 100" stroke-dashoffset="-${start}"/>`
        : "";
    })
    .join("")}</svg><div><strong>${rows.length}</strong>全部 Issue</div></div>
 <div class="legend">${nums.map((n, i) => (i == 5 && !n ? "" : `<button data-kind="${info.types[i]}">${dot(colors[i])}${info.types[i]}<b>${n}</b><small>${Math.round((n * 100) / (rows.length || 1))}%</small></button>`)).join("")}</div></div></section>`;
}
const riskSort = (a, b) => a.priority.localeCompare(b.priority) || b.id - a.id;
function home() {
  if (!lead()) return memberView();
  const queue = rows.filter(pending).sort(riskSort);
  return (
    pulse() +
    metrics() +
    `<div class="charts">${trend(rows)}${donut()}</div><section class="card"><div class="bar"><h2>待分诊队列 <small>${queue.length}</small></h2><button class="link" data-filter='{"state":"待分诊"}'>查看全部 ${icon("ArrowRight", 15)}</button></div>${table(queue.slice(0, 6), true)}</section>`
  );
}
function stats() {
  const reviewed = rows.filter((r) => !pending(r)),
    changes = reviewed.filter((r) => r.initial != r.kind);
  const bugs = rows.filter((r) => r.kind == "缺陷");
  const active = bugs.filter(openRow);
  const hours = (r) => Math.floor((Date.now() / 1000 - r.created) / 3600);
  const old = active
    .filter((r) => hours(r) >= 72)
    .sort((a, b) => a.created - b.created);
  const closed = bugs.filter((r) => r.closed);
  const avg = closed.length
    ? (
        closed.reduce((sum, r) => sum + r.closed - r.created, 0) /
        closed.length /
        3600
      ).toFixed(1)
    : "—";
  return `<div class="metrics">${[
    ["全部缺陷", bugs.length],
    ["未关闭缺陷", active.length],
    ["积压 ≥ 72 小时", old.length],
    ["平均关闭耗时 / 小时", avg],
  ]
    .map(
      ([l, n]) =>
        `<div class="card metric"><span>${l}</span><strong>${n}</strong></div>`,
    )
    .join("")}</div>
 <div class="charts">${trend(bugs)}<section class="card"><div class="bar"><h2>模块风险排行</h2><span>未关闭缺陷 / 总缺陷</span></div><div class="bars">${
   info.modules
     .map((m) => {
       const all = bugs.filter((r) => r.module == m);
       return {
         m,
         n: all.length,
         a: count(all, openRow),
         risk: count(all, (r) => openRow(r) && urgent(r)),
       };
     })
     .filter((x) => x.n)
     .sort((x, y) => y.risk - x.risk || y.a - x.a || y.n - x.n)
     .map(
       (x) =>
         `<button data-module="${x.m}" title="其中 ${x.risk} 项高优先级未关闭">${x.m}<span><i style="width:${(x.a * 100) / x.n}%"></i></span>${x.a} / ${x.n}</button>`,
     )
     .join("") || empty("暂无缺陷")
 }</div></section></div>
 <section class="card"><div class="bar"><h2>超 72 小时未关闭的缺陷</h2></div>${table(old)}</section>
 <section class="card review"><div class="bar"><h2>人工改判复盘</h2><span>已分诊 ${reviewed.length} · 改判 ${changes.length}</span></div>
 <p>比较创建时的建议与当前类型，包含从“待判断”补全的记录。点击查看分诊说明。</p>
 ${changes.map((r) => `<button data-id="${r.id}"><span>#${r.id}　${esc(r.title)}</span>${kind(r.initial)} ${icon("ArrowRight", 15)} ${kind(r.kind)}</button>`).join("") || empty("暂无类型调整")}</section>`;
}
function table(data, queue = false) {
  if (!data.length)
    return empty(queue ? "已经完成全部分诊" : "暂无符合条件的 Issue");
  return `<div class="scroll"><table><thead><tr>${["编号", "标题", "类型", "优先级", "模块", queue ? "提交人" : "状态", queue ? "创建时间" : "处理人", ""].map((t) => `<th>${t}</th>`).join("")}</tr></thead>
 <tbody>${data.map((r) => `<tr data-id="${r.id}"><td>#${r.id}</td><td><button class="rowtitle" data-id="${r.id}">${esc(r.title)}</button></td><td>${kind(r.kind)}</td><td>${pri(r.priority)}</td><td>${esc(r.module)}</td><td>${queue ? person(r.author) : statusTag(r.state)}</td><td title="${fmt(r.created, true)}">${queue ? age(r.created) : person(r.owner)}</td><td>${icon("ChevronRight", 15)}</td></tr>`).join("")}</tbody></table></div>`;
}

function listing() {
  return `<section class="card"><div class="filters"><label class="q">${icon("Search", 16)}<input id="q" value="${esc(filter.q)}" placeholder="搜索标题或 #编号"></label>
 ${[
   ["kind", "全部类型", info.types],
   ["state", "全部状态", info.states],
   ["priority", "优先级", info.priorities],
   ["module", "全部模块", info.modules],
   ["owner", "处理人", info.users.filter((u) => u.role == "普通用户")],
 ]
   .map(([k, t, a]) =>
     page == "cases" && k == "state"
       ? ""
       : `<select aria-label="${t}" data-select="${k}">${opts(a, filter[k], t)}</select>`,
   )
   .join("")}
 ${filter.risk ? "高优先级未关闭" : ""}<button class="link" data-page="${page}">重置</button></div><div id="results"></div></section>`;
}
function filtered() {
  return rows.filter(
    (r) =>
      (page != "submitted" || r.author == me.id) &&
      (page != "mine" || mine(r)) &&
      (page != "cases" || r.closed) &&
      (!filter.risk || (urgent(r) && openRow(r))) &&
      ["kind", "state", "priority", "module", "owner"].every(
        (k) => !filter[k] || filter[k] == r[k],
      ) &&
      (r.title + " #" + r.id)
        .toLowerCase()
        .includes((filter.q || "").trim().toLowerCase()),
  );
}
function results() {
  const data = filtered(),
    limit = 12;
  if (board && ["list", "mine", "submitted"].includes(page)) {
    $("#results").innerHTML = kanban(data);
    return;
  }
  index = Math.max(0, Math.min(index, Math.ceil(data.length / limit) - 1));
  $("#results").innerHTML =
    table(data.slice(index * limit, index * limit + limit)) +
    `<div class="pager">共 ${data.length} 条　<button aria-label="上一页" data-step="-1" ${index ? "" : "disabled"}>${icon("ChevronLeft")}</button> ${index + 1} / ${Math.ceil(data.length / limit) || 1} <button aria-label="下一页" data-step="1" ${(index + 1) * limit >= data.length ? "disabled" : ""}>${icon("ChevronRight")}</button></div>`;
}
function feed(items, all = false) {
  return items
    .map(
      (e) =>
        `<div class="event">${avatar(e.actor)}<div><strong>${esc(username(e.actor))}</strong>　${esc(e.action)} <small>${fmt(e.created, true)}</small>${all ? `<button class="link" data-id="${e.issue}">#${e.issue} ${esc(e.title)}</button>` : ""}<p>${esc(e.note)}</p></div></div>`,
    )
    .join("");
}
function events() {
  return `<section class="card pad"><h2>最近 200 条操作</h2>${feed(logs, true) || empty("暂无记录")}</section>`;
}
function show(title, html, big = false) {
  clearTimeout(previewTimer);
  seq++;
  document.body.append(notice);
  modal.className = big ? "drawer" : "";
  modal.innerHTML = `<div class="modalbar"><h2>${title}</h2><button title="关闭" data-action="close">${icon("X")}</button></div><div class="inside">${html}</div>`;
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
}
function related(p, links) {
  return p.related?.length
    ? `<h3>相似案例</h3>${p.related.map((r) => `<div class="match">${links ? `<button data-id="${r.id}" class="link">#${r.id} ${esc(r.title)}</button>` : `#${r.id} ${esc(r.title)}`}<p>相似度 ${r.score}% · ${r.state} · 共同词片「${esc(r.shared.join("、"))}」</p>${r.solution ? `<div>${esc(r.solution)}</div>` : ""}</div>`).join("")}`
    : "";
}
function evidence(p) {
  return `<div class="analysis"><div class="flex">${icon("Sparkles")} <b>自动分类</b> <small>证据强度 · ${esc(p.strength)}</small></div>
 <div class="flex">${kind(p.kind)} ${pri(p.priority)} ${p.module}</div>
 <p>${esc(p.evidence.join("　") || "未命中分类规则，请人工确认。")}</p>
 <p>优先级依据 · ${esc(p.risk.join("、") || "类型默认值")}</p>
 <details><summary>查看分类得分</summary>${Object.entries(p.scores)
   .map(([k, v]) => esc(k + " " + v))
   .join("　")}<p>标题每词 3 分，特定意图前缀加 1 分，正文新词每词 1 分（每类最多 3 分），已分诊相似案例可加 2 分。并列最高时交由人工判断。</p></details>
 ${["缺陷", "性能", "待判断"].includes(p.kind) ? `<p>复现信息 ${4 - p.missing.length}/4　${p.missing.length ? "建议补充：" + p.missing.join("、") : "已填写完整"}</p>` : ""}</div>`;
}
function create() {
  show(
    "新建 Issue",
    `<form id="create"><label>标题<input name="title" required maxlength="160" placeholder="简要描述问题或建议" autofocus></label><label>详细描述<textarea rows="7" name="body" maxlength="10000" placeholder="描述问题、影响范围和相关信息，请勿粘贴密钥或隐私数据"></textarea></label><div class="flex"><button type="button" class="link" data-action="template">${icon("FileText", 15)}插入复现模板</button><div class="spacer"></div><button class="primary">提交 Issue</button></div><div id="preview" aria-live="polite"><p>输入标题后将自动分析类型和相似案例。</p></div></form>`,
    true,
  );
}
let previewTimer,
  seq = 0;
function preview() {
  clearTimeout(previewTimer);
  const data = Object.fromEntries(new FormData($("#create"))),
    s = ++seq;
  if (!data.title.trim()) {
    $("#preview").innerHTML = "";
    return;
  }
  previewTimer = setTimeout(async () => {
    const p = await api(url("preview"), data);
    if (s == seq && $("#preview"))
      $("#preview").innerHTML = evidence(p) + related(p, false);
  }, 300);
}
function triage(r) {
  const m = r.recommend;
  return `<h3>人工分诊</h3>${m ? `<p>建议分派给 ${esc(m.name)} · 在手 ${m.load} 项，同模块已关闭 ${m.experience} 项</p>` : "<p>请先在团队库创建普通用户账号。</p>"}
 <form id="triage"><div class="grid2">${[
   ["kind", "类型", info.types.slice(0, -1)],
   ["priority", "优先级", info.priorities],
   ["module", "模块", info.modules],
   ["owner", "处理人", info.users.filter((u) => u.role == "普通用户")],
 ]
   .map(
     ([k, l, a]) =>
       `<label>${l}<select name="${k}" required>${opts(a, r[k] ?? m?.id, "请选择")}</select></label>`,
   )
   .join(
     "",
   )}</div><input name="note" maxlength="2000" placeholder="分诊说明（选填）"><button class="primary">确认分派</button></form>`;
}
function controls(r) {
  const canDev = r.owner == me.id,
    qa = lead();
  let actions = [];
  if (r.state == "待处理" && canDev)
    return '<button class="primary" data-action="start">开始处理</button>';
  if (r.state == "处理中" && canDev) actions = ["提交验证"];
  if (r.state == "待验证" && qa) actions = ["验证通过", "退回"];
  if (r.state == "已关闭" && qa) actions = ["重新打开"];
  return actions.length
    ? `<form id="progress">${canDev ? candidateInput(r) : ""}<textarea rows="3" name="note" required maxlength="2000" placeholder="${canDev ? "填写解决方案及测试结果" : "填写验证结论或原因"}"></textarea><div class="flex">${actions.map((a, i) => `<button class="${i ? "outline" : "primary"}" value="${a}">${a}</button>`).join("")}</div></form>`
    : "";
}
function detail(r, keep = false) {
  const y = keep ? modal.scrollTop : 0;
  const selectedVersion = keep ? $("#progress select")?.value : "";
  const draft = keep ? $("#progress textarea")?.value : "";
  const comment = keep ? $("#comment input")?.value : "";
  current = r;
  const safeSource = /^https?:\/\//i.test(r.source || "") ? r.source : "";
  show(
    `Issue #${r.id}　${statusTag(r.state)}`,
    `<h1>${esc(r.title)}</h1><div class="flex meta">${person(r.author)} ${fmt(r.created, true)} ${safeSource ? `<a href="${esc(safeSource)}" target="_blank" rel="noreferrer">GitHub ↗</a>` : ""}<div class="spacer"></div><button class="link" data-ask="#${r.id} 请分析原因和排查建议">${icon("Sparkles", 15)}问 AI</button><button class="outline" data-action="packet">${icon("Download", 15)}开发单 .md</button></div>
 <div class="body">${esc(r.body) || "未填写描述"}</div>
 <div class="flex">${kind(r.kind)}${pri(r.priority)} ${esc(r.module)}<div class="spacer"></div>${person(r.owner)}</div>
 ${r.solution ? `<div class="solution"><b>解决方案</b><div>${esc(r.solution)}</div></div>` : ""}
 ${evidence(r.prediction)}
 ${lead() && info.states.indexOf(r.state) < 2 ? triage(r) : ""}
 <h3>开发与回归清单　<small>${r.checked.length}/${r.tasks.length}</small></h3>
 <div class="tasks">${r.tasks.map((t, i) => `<label><input type="checkbox" value="${i}" ${r.checked.includes(i) ? "checked" : ""} ${r.owner == me.id && r.state == "处理中" ? "" : "disabled"}>${t}</label>`).join("")}</div>
 ${snapshotLinks(r)}
 ${controls(r)}
 ${related(r, true)}
 <h3>活动记录</h3><form id="comment" class="flex"><input name="note" placeholder="补充信息或发表评论…" required maxlength="2000"><button class="primary">发送</button></form>
 ${feed(r.events)}`,
    true,
  );
  if (selectedVersion && $("#progress select")) $("#progress select").value = selectedVersion;
  if (draft && $("#progress textarea")) $("#progress textarea").value = draft;
  if (comment) $("#comment input").value = comment;
  modal.scrollTop = y;
}
async function openIssue(id) {
  detail(await api("/api/issues/" + id));
}
async function update(action, data = {}) {
  const r = await api("/api/issues/" + current.id, {
    action,
    version: current.version,
    ...data,
  });
  if (action == "评论") $("#comment").reset();
  detail(r, action == "更新清单" || action == "评论");
  if (await load()) render();
  if (action != "更新清单") toast(action + "成功");
}
function download(name, content) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([content], { type: "text/plain;charset=utf-8" }),
  );
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}
function packet(r) {
  const literal = (s) =>
    s
      .split("\n")
      .map((l) => "    " + l)
      .join("\n");
  download(
    "issue-" + r.id + ".md",
    `# Issue #${r.id}

${literal(r.title)}

${r.kind} · ${r.priority} · ${r.module} · ${r.state}

${literal("处理人：" + username(r.owner))}

## 描述

${literal(r.body)}

## 分析线索

${literal(r.prediction.evidence.join("，") || "需人工确认")}

## 建议分支

${r.kind == "缺陷" ? "fix" : "task"}/issue-${r.id}

## 检查清单

${r.tasks.map((t, i) => "- [" + (r.checked.includes(i) ? "x" : " ") + "] " + t).join("\n")}

## 相关案例

${r.related.map((x) => literal("#" + x.id + " " + x.title + " " + x.solution)).join("\n")}

## 解决方案

${literal(r.solution)}`,
  );
}
function csv() {
  const data =
    page == "events"
      ? [
          ["时间", "账号姓名", "操作", "编号", "备注"],
          ...logs.map((e) => [
            fmt(e.created, true),
            username(e.actor),
            e.action,
            e.issue,
            e.note,
          ]),
        ]
      : [
          [
            "编号",
            "标题",
            "类型",
            "优先级",
            "状态",
            "模块",
            "处理人",
            "创建日期",
          ],
          ...filtered().map((r) => [
            r.id,
            r.title,
            r.kind,
            r.priority,
            r.state,
            r.module,
            username(r.owner),
            fmt(r.created, true),
          ]),
        ];
  download(
    page + ".csv",
    "\ufeff" +
      data
        .map((row) =>
          row
            .map(
              (v) =>
                '"' +
                (/^\s*[=+@\-\t\r]/.test(v) ? "'" : "") +
                String(v).replaceAll('"', '""') +
                '"',
            )
            .join(","),
        )
        .join("\r\n"),
  );
}
const actions = {
  weekly,
  board: () => {
    board = !board;
    render();
  },
  clearChat: () => {
    thread = [];
    assistantEpoch++;
    render();
  },
  menu: () => document.body.classList.toggle("menu"),
  close: () => modal.close(),
  logout: async () => {
    await api("/api/logout", {});
    await boot();
  },
  new: create,
  refresh: async () => {
    if (await load()) {
      render();
      toast("已刷新");
    }
  },
  search: async () => {
    await go("list");
    $("#q").focus();
  },
  template: () => {
    let t = $("#create textarea");
    t.value +=
      (t.value ? "\n" : "") + "环境：\n复现步骤：\n预期结果：\n实际结果：";
    preview();
    t.focus();
  },
  start: () => update("开始处理"),
  export: csv,
  packet: () => packet(current),
  import: () =>
    show(
      "从 GitHub 导入",
      `<form id="import"><p>读取公开仓库最近创建的 30 条开放记录，排除 PR。仅新增，不同步后续变动。</p><label>仓库<input name="repo" placeholder="owner/repository" required></label><label>或选择离线文件（仍需填写仓库名）<input name="file" type="file" accept=".json"></label><small>GitHub Issues JSON 数组，最多 30 条、100 KB。选择后仅处理文件内容。</small><button class="primary">导入至当前项目</button></form>`,
    ),
};
async function sign(data) {
  try {
    await api("/api/login", data);
  } catch (error) {
    toast(error.message);
    return;
  }
  notice.classList.remove("on");
  await boot();
}
document.addEventListener("click", async (e) => {
  const el = e.target.closest("button,[data-id],[data-action]");
  if (!el || el.disabled) return;
  const d = el.dataset;
  if (d.action != "menu") document.body.classList.remove("menu");
  if (d.ask) return ask(d.ask);
  if (d.copy) {
    const r = thread[+d.copy].res;
    await navigator.clipboard.writeText(
      [r.answer, r.suggestion].filter(Boolean).join("\n\n"),
    );
    toast("已复制");
    return;
  }
  if (d.page) return go(d.page);
  if (d.step) {
    index += Number(d.step);
    return results();
  }
  if (d.id) return openIssue(d.id);
  if (d.role) {
    if (d.role != $("#login [name=role]").value) login(d.role);
    return;
  }
  if (d.demo)
    return sign({
      login: d.demo,
      password: "trace123",
      role: info.demo.find((x) => x[0] == d.demo)[2],
    });
  if (d.filter) return go("list", JSON.parse(d.filter));
  if (d.kind) return go("list", { kind: d.kind });
  if (d.module) return go("list", { kind: "缺陷", module: d.module });
  if (d.action) return actions[d.action]();
});
document.addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target,
    d = Object.fromEntries(new FormData(f)),
    btn = e.submitter;
  if (btn) btn.disabled = true;
  try {
    switch (f.id) {
      case "ask":
        return await ask(d.question);
      case "login":
        return await sign(d);
      case "projectForm":
        return await boot((await api("/api/projects", d)).id).then(() =>
          modal.close(),
        );
      case "create": {
        const r = await api(url("issues"), d);
        if (await load()) render();
        await openIssue(r.id);
        toast("已创建 Issue #" + r.id);
        break;
      }
      case "triage":
        return await update("分诊", { ...d, owner: +d.owner });
      case "progress":
        if (d.snapshot) d.snapshot = Number(d.snapshot);
        return await update(btn.value, d);
      case "comment":
        return await update("评论", d);
      case "import": {
        btn.textContent = "导入中…";
        if (d.file.name) {
          if (d.file.size > 100000) throw Error("文件超过 100 KB");
          try {
            d.items = JSON.parse(await d.file.text());
          } catch {
            throw Error("请检查 JSON 文件格式");
          }
        }
        delete d.file;
        const r = await api(url("import"), d);
        await go("list");
        toast(`新增 ${r.count} 条，跳过 ${r.skipped} 条重复记录`);
        break;
      }
    }
  } finally {
    if (btn) {
      btn.disabled = false;
      if (f.id == "import") btn.textContent = "导入至当前项目";
    }
  }
});
document.addEventListener("input", (e) => {
  if (e.target.id == "q") {
    filter.q = e.target.value;
    index = 0;
    results();
  }
  if (e.target.form?.id == "create") preview();
});
document.addEventListener("change", async (e) => {
  const t = e.target;
  if (t.id == "project") {
    if (t.value == "new") {
      t.value = project;
      show(
        "新建项目",
        '<form id="projectForm"><label>项目名称<input name="name" required maxlength="48"></label><button class="primary">创建项目</button></form>',
      );
    } else await boot(+t.value);
  }
  if (t.id == "period") {
    period = +t.value;
    render();
  }
  if (t.dataset.select) {
    filter[t.dataset.select] = t.value;
    index = 0;
    results();
  }
  if (t.matches(".tasks input")) {
    const boxes = Array.from(document.querySelectorAll(".tasks input"));
    boxes.forEach((b) => (b.disabled = true));
    try {
      await update("更新清单", {
        checked: boxes.filter((b) => b.checked).map((b) => +b.value),
      });
    } catch (err) {
      t.checked = !t.checked;
      boxes.forEach((b) => (b.disabled = false));
      throw err;
    }
  }
});
document.addEventListener("keydown", (e) => {
  if (
    me &&
    !modal.open &&
    (e.metaKey || e.ctrlKey) &&
    e.key.toLowerCase() == "k"
  ) {
    e.preventDefault();
    actions.search();
  }
});
modal.addEventListener("click", (e) => {
  if (e.target == modal && e.clientX < modal.getBoundingClientRect().left)
    modal.close();
});
boot();
