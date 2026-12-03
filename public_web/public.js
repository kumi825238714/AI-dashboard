"use strict";

const platforms = {
  douyin: {name: "抖音", mark: "抖"},
  xiaohongshu: {name: "小红书", mark: "红"},
  bilibili: {name: "哔哩哔哩", mark: "B"},
};
const states = {
  success: "成功", partial: "部分可用", blocked: "受限", failed: "失败", idle: "尚未运行", stale: "历史数据",
};
const pages = {home: "情报总览", content: "平台情报", news: "行业资讯", hotspots: "教培热点",
  scores: "热点价值评分", competitors: "同行监控", keywords: "关键词中心"};
const labels = {views: "播放", likes: "点赞", comments: "评论", favorites: "收藏", shares: "分享", coins: "投币", danmaku: "弹幕", followers: "粉丝"};
const rateLabels = {
  likes_per_view: "点赞率", comments_per_view: "评论率", favorites_per_view: "收藏率", shares_per_view: "分享率",
  interactions_per_view: "播放互动率", interactions_per_follower: "粉丝互动率",
};
const dateFormat = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
});
const numberFormat = new Intl.NumberFormat("zh-CN");
const percentage = new Intl.NumberFormat("zh-CN", {style: "percent", maximumFractionDigits: 2});
const view = document.querySelector("#view");
const dialog = document.querySelector("#detail");
let dataset = null;
let page = "home";
let platform = "";
let search = "";
let category = "";
let loading = false;

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = String(text);
  if (className) node.className = className;
  return node;
}

function button(text, handler, className) {
  const node = el("button", text, className);
  node.type = "button";
  node.addEventListener("click", handler);
  return node;
}

function fmt(value) {
  return Number.isFinite(value) ? numberFormat.format(value) : "—";
}

function date(value) {
  return Number.isFinite(value) && Number.isFinite(new Date(value * 1000).getTime())
    ? dateFormat.format(value * 1000) : "—";
}

function table(headers, rows, empty) {
  if (!rows.length) return el("p", empty, "empty");
  const wrap = el("div", null, "tablewrap");
  const grid = el("table");
  const heading = grid.createTHead().insertRow();
  for (const name of headers) {
    const cell = el("th", name);
    cell.scope = "col";
    heading.append(cell);
  }
  const body = grid.createTBody();
  for (const cells of rows) {
    const row = body.insertRow();
    for (const value of cells) row.insertCell().append(value ?? "—");
  }
  wrap.append(grid);
  return wrap;
}

function panel(title, child, action) {
  const section = el("section", null, "panel");
  const header = el("div", null, "sectionhead");
  header.append(el("h2", title));
  if (action) header.append(action);
  section.append(header, child);
  return section;
}

function brand(id) {
  const target = platforms[id];
  const group = el("span");
  if (!target) return el("span", "其他平台");
  const icon = el("span", target.mark, "brand " + id);
  icon.setAttribute("aria-hidden", "true");
  group.append(icon, target.name);
  return group;
}

function openDetail(item) {
  document.querySelector("#detail-title").textContent = item.title || "内容详情";
  const body = document.querySelector("#modalBody");
  const source = el("div", null, "actions");
  source.append(brand(item.platform));
  if (item.author) source.append(el("span", item.author));
  if (typeof item.url === "string") {
    try {
      const url = new URL(item.url);
      if (url.protocol === "https:" || url.protocol === "http:") {
        const link = el("a", "查看原始内容");
        link.href = url.href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        source.append(link);
      }
    } catch { /* Missing or invalid original link. */ }
  }
  const rows = item.snapshots;
  const metrics = Object.keys(labels).filter(key => rows.some(s => Number.isFinite(s.metrics?.[key])));
  const rates = Object.keys(rateLabels).filter(key => rows.some(s => Number.isFinite(s.rates?.[key])));
  const headers = ["观测时间", ...metrics.map(key => labels[key]), ...rates.map(key => rateLabels[key])];
  const values = rows.map(s => [
    date(s.at), ...metrics.map(key => fmt(s.metrics?.[key])),
    ...rates.map(key => Number.isFinite(s.rates?.[key]) ? percentage.format(s.rates[key]) : "—"),
  ]);
  body.replaceChildren(source, el("p", "首次观测 " + date(item.first_seen), "minor"),
    panel("历史快照", table(headers, values, "尚无快照")));
  if (!dialog.open) dialog.showModal();
}

function contentTable(items) {
  return table(["平台", "内容", "作者", "播放", "收藏", "观测时间"], items.map(item => {
    const metrics = item.snapshots[0]?.metrics;
    return [brand(item.platform), button(item.title || "内容详情", () => openDetail(item), "link"),
      item.author || "—", fmt(metrics?.views), fmt(metrics?.favorites), date(item.last_seen)];
  }), "当前筛选下暂无内容");
}

function navigate(next) {
  if (location.hash !== "#" + next) location.hash = next;
  else render();
}

function home() {
  const stats = [
    ["监控平台", Object.keys(platforms).length], ["内容记录", dataset.items.length],
    ["历史快照", dataset.items.reduce((n, item) => n + item.snapshots.length, 0)], ["监控关键词", dataset.keywords.length],
  ];
  const kpis = el("div", null, "kpis");
  for (const [name, value] of stats) {
    const box = el("div", null, "kpi");
    box.append(el("span", name), el("b", fmt(value)));
    kpis.append(box);
  }
  const feeds = el("div", null, "feeds");
  for (const [id, {name}] of Object.entries(platforms)) {
    const source = dataset.sources.find(row => row.platform === id);
    const status = Object.hasOwn(states, source?.status) ? source.status : "idle";
    const card = el("div", null, "feed");
    const title = el("h3");
    title.append(brand(id));
    card.append(title, el("span", states[status], "badge " + status),
      el("p", source?.quality_status ? "导出时质量 "+({fresh:"新鲜",stale:"已过期",failed:"失败",partial:"部分可用"}[source.quality_status]||"未知")+" · 上次成功 "+date(source.last_success_at) : ""),
      el("p", fmt(source?.content_count ?? 0) + " 条内容 · " + date(source?.at)),
      button("浏览" + name + "情报", () => { platform = id; search = ""; navigate("content"); }, "link"));
    feeds.append(card);
  }
  view.append(kpis, panel("平台采集状态", feeds), panel("最近采集", contentTable(dataset.items.slice(0, 7)),
    button("全部情报", () => { platform = ""; search = ""; navigate("content"); }, "link")));
}

function content() {
  const tools = el("div", null, "tools");
  const filters = el("div", null, "filters");
  const results = el("section", null, "panel");
  const header = el("div", null, "sectionhead");
  const title = el("h2");
  header.append(title);
  function draw() {
    const term = search.trim().toLocaleLowerCase();
    const items = dataset.items.filter(row =>
      (!platform || row.platform === platform) && (row.title || "").toLocaleLowerCase().includes(term));
    title.textContent = "内容与历史快照 · " + fmt(items.length);
    results.replaceChildren(header, contentTable(items));
    for (const filter of filters.children) filter.setAttribute("aria-current", String(filter.dataset.id === platform));
  }
  for (const id of ["", ...Object.keys(platforms)]) {
    const filter = button(id ? platforms[id].name : "全部平台", () => { platform = id; draw(); });
    filter.dataset.id = id;
    filters.append(filter);
  }
  const input = el("input");
  input.type = "search";
  input.value = search;
  input.placeholder = "筛选标题";
  input.setAttribute("aria-label", "筛选已采集标题");
  input.addEventListener("input", () => { search = input.value; draw(); });
  tools.append(filters, input);
  view.append(tools, results);
  draw();
}

function publication(item) {
  return Number.isFinite(item.published_at) ? date(item.published_at) : item.published_date || "—";
}

const listState = {
  news: {type: "", topic: "", page: 1},
  hotspots: {type: "", page: 1},
  scores: {type: "", page: 1},
  competitors: {page: 1, account: null, works: {page: 1}},
};
const pageSize = 25;
const newsTypes = {model: "模型官方动态", government_news: "政府资讯", social_content: "平台内容"};
const hotspotTypes = {A: "A · 直接教培", B: "B · 模型与工具", C: "C · 技术与行业", D: "D · 可核验的教学关联"};

function newsType(item) {
  return ["official_news", "official_release"].includes(item.source_type) ? "model" : item.source_type;
}

function articleLink(item) {
  if (typeof item.url !== "string" || !item.url.startsWith("https://")) return item.title;
  const link = el("a", item.title);
  link.href = item.url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

function pagedTable(title, state, columns, cells, empty, focus) {
  const results = el("div");
  const pager = el("nav", null, "listing-pager");
  pager.setAttribute("aria-label", title + "分页");
  const summary = el("span", null, "minor");
  summary.setAttribute("role", "status");
  let items = [];
  function turn(delta) {
    state.page += delta;
    draw(items);
    focus.focus();
  }
  const previous = button("上一页", () => turn(-1));
  const next = button("下一页", () => turn(1));
  pager.append(previous, summary, next);
  function draw(matches) {
    items = matches;
    const totalPages = Math.max(1, Math.ceil(items.length / pageSize));
    state.page = Math.min(Math.max(state.page, 1), totalPages);
    const start = (state.page - 1) * pageSize;
    results.replaceChildren(table(columns, items.slice(start, start + pageSize).map(cells), empty));
    previous.disabled = state.page === 1;
    next.disabled = state.page === totalPages;
    pager.hidden = items.length === 0;
    summary.textContent = "第 " + fmt(state.page) + " / " + fmt(totalPages) + " 页";
  }
  return {results, pager, draw};
}

function articleList(key, items, types, typeOf, columns, cells, topics) {
  const state = listState[key];
  const title = el("h2");
  title.tabIndex = -1;
  const heading = el("div", null, "sectionhead");
  heading.append(title);
  const section = el("section", null, "panel");
  const controls = el("div", null, "listing-controls");
  const typeFilters = el("div", null, "filters");
  typeFilters.setAttribute("role", "group");
  typeFilters.setAttribute("aria-label", "内容类型");
  for (const [value, label] of Object.entries({"": "全部类型", ...types})) {
    const control = button(label, () => {
      state.type = value;
      state.page = 1;
      draw();
    });
    control.dataset.type = value;
    typeFilters.append(control);
  }
  controls.append(typeFilters);
  if (topics) {
    const label = el("label", "行业分类", "listing-topic");
    const select = el("select");
    for (const name of ["", ...topics]) {
      const option = el("option", name || "全部行业分类");
      option.value = name;
      select.append(option);
    }
    if (!topics.includes(state.topic)) state.topic = "";
    select.value = state.topic;
    select.addEventListener("change", () => {
      state.topic = select.value;
      state.page = 1;
      draw();
    });
    label.append(select);
    controls.append(label);
  }
  const list = pagedTable(pages[key], state, columns, cells, "当前分类暂无记录", title);
  section.append(heading, controls, list.results, list.pager);
  view.append(section);

  function draw() {
    const matches = items.filter(item =>
      (!state.type || typeOf(item) === state.type) &&
      (!state.topic || item.categories.some(c => c.category === state.topic)));
    title.textContent = pages[key] + " · " + fmt(matches.length);
    for (const control of typeFilters.children) {
      control.setAttribute("aria-pressed", String(control.dataset.type === state.type));
    }
    list.draw(matches);
  }
  draw();
}

const valueLabels = {relevance:"AI 教培相关度",growth:"热度增长速度",conversion:"短视频转化价值",
  demand:"用户学习需求",acquisition:"商业获客潜力",freshness:"热点新鲜度"};
const confidenceLabels = {high: "高", medium: "中", low: "低"};
const poolLabels = {priority: "优先选题", observe: "观察", low: "降低优先级", unscored: "未评分"};
const indicatorLabels = {platform_heat: "平台热度", education_relevance: "教培相关度", spread_potential: "传播潜力",
  knowledge_value: "知识科普价值", acquisition_value: "课程获客价值", competition: "内容竞争程度",
  video_feasibility: "视频生成可行性", data_credibility: "数据可信度"};
const statusLabels = {complete: "完整", partial: "部分数据", unscorable: "无法评分"};
function valueCell(item) {
  const value = item.value_score;
  if (!value) return "尚无评分";
  return button(Number.isFinite(value.total_score) ? fmt(value.total_score) + " 分" : "无法评分", () => {
    document.querySelector("#detail-title").textContent = item.title;
    const body = document.querySelector("#modalBody");
    const when = el("p", "计算于 " + date(value.computed_at), "minor");
    const missing = (value.missing || []).map(key => valueLabels[key] || key);
    const level = confidenceLabels[value.confidence_level] || "未知";
    const total = Number.isFinite(value.total_score) ? fmt(value.total_score) + " 分" : "无法评分";
    const overview = el("p", [total, statusLabels[value.status], poolLabels[value.pool]].filter(Boolean).join(" · "));
    const confidence = Number.isFinite(value.confidence) ? "（" + fmt(value.confidence) + "）" : "";
    const note = el("p", "数据置信度 " + level + confidence + (missing.length ? "。缺少" + missing.join("、") : ""));
    const rows = Object.entries(value.factors || {}).map(([key, factor]) =>
      [valueLabels[key] || key, fmt(factor.value), fmt(factor.weight) + "%",
        factor.effective_weight == null ? "—" : fmt(factor.effective_weight) + "%", factor.reason || "—"]);
    const links = el("div", null, "actions");
    for (const url of value.sources || []) links.append(articleLink({title:"查看原始来源",url}));
    body.replaceChildren(overview, note);
    if (value.gate_reasons?.length) body.append(el("p", "门禁依据　" + value.gate_reasons.join("。")));
    body.append(when, el("h3", "综合分计算"), table(["分项","分数","配置权重","实际权重","评分依据"],rows,"暂无分项"));
    if (value.indicators) {
      const indicators = Object.entries(indicatorLabels).map(([key, label]) =>
        [label, fmt(value.indicators[key]?.value), value.indicators[key]?.reason || "—"]);
      body.append(el("h3", "独立指标"), table(["指标", "分数", "指标依据"], indicators, ""));
    }
    body.append(links, el("p", "评分用于安排选题及生产优先级。", "minor"));
    dialog.showModal();
  }, "link");
}

function scores() {
  // A recorded calculation without a total still has reasons that visitors can inspect.
  const rank = item => Number.isFinite(item.value_score?.total_score) ? item.value_score.total_score : item.value_score ? -1 : -2;
  const items = [...dataset.hotspots].sort((a, b) => rank(b) - rank(a));
  articleList("scores", items, hotspotTypes, item => item.category,
    ["热点原文", "综合分与明细", "教培分类", "置信度", "选题池", "计算时间"], item =>
      [articleLink(item), valueCell(item), hotspotTypes[item.category],
        confidenceLabels[item.value_score?.confidence_level], poolLabels[item.value_score?.pool], date(item.value_score?.computed_at)]);
}

function hotspots() {
  articleList("hotspots", dataset.hotspots, hotspotTypes, item => item.category,
    ["原文", "来源", "类别", "综合分", "相关度", "发布时间", "观测时间", "分类时间"], item =>
      [articleLink(item), item.source, hotspotTypes[item.category], valueCell(item), fmt(item.score), publication(item),
        date(item.last_seen), date(item.classified_at)]);
}

function news() {
  const topics = [...new Set(dataset.news.flatMap(item => item.categories.map(c => c.category)).filter(Boolean))]
    .sort((left, right) => left.localeCompare(right, "zh-CN"));
  articleList("news", dataset.news, newsTypes, newsType,
    ["原文", "来源", "类型", "发布时间", "观测时间", "行业分类", "命中关键词"], item => {
      const categories = item.categories.map(c => [c.category, c.subcategory].filter(Boolean).join(" / "));
      return [articleLink(item), item.source, newsTypes[newsType(item)] || "其他", publication(item),
        date(item.last_seen), categories.join("、") || "—", item.matched_terms.join("、") || "—"];
    }, topics);
}

function pagedPanel(title, items, state, columns, cells, empty, action) {
  const body = el("div");
  const section = panel(title + " · " + fmt(items.length), body, action);
  const heading = section.querySelector("h2");
  heading.tabIndex = -1;
  const list = pagedTable(title, state, columns, cells, empty, heading);
  body.append(list.results, list.pager);
  list.draw(items);
  return section;
}

function peerWork(item) {
  document.querySelector("#detail-title").textContent = item.title || item.external_id;
  const source = el("div", null, "actions");
  if (item.url) source.append(articleLink({title: "作品原文", url: item.url}));
  source.append(el("span", "发布时间 " + publication(item), "minor"));
  const history = [...(item.history || [])].sort((a, b) => (b.at ?? -1) - (a.at ?? -1));
  const metrics = {...labels, reposts: "转发"};
  const keys = Object.keys(metrics).filter(key => history.some(row => Object.hasOwn(row.metrics || {}, key)));
  const table = pagedPanel("历次观测", history, {page: 1}, ["观测时间", ...keys.map(key => metrics[key])],
    row => [date(row.at), ...keys.map(key => fmt(row.metrics?.[key]))], "暂无已核验的观测记录");
  document.querySelector("#modalBody").replaceChildren(source, table);
  if (!dialog.open) dialog.showModal();
}

function competitors() {
  const state = listState.competitors;
  const accounts = dataset.competitors;
  const account = accounts.find(row => row.platform === state.account?.platform && row.external_id === state.account?.id);
  if (!account) {
    state.account = null;
    view.append(pagedPanel("同行账号", accounts, state, ["平台", "账号与作品", "作品数", "平台主页"],
      row => [row.platform === "weibo" ? "微博" : brand(row.platform),
        button(row.name || row.external_id, () => {
          state.account = {platform: row.platform, id: row.external_id};
          state.works.page = 1;
          render();
        }, "link"), fmt(row.items.length), row.profile_url && articleLink({title: "账号主页", url: row.profile_url})],
      "暂无可公开展示的同行账号"));
    return;
  }
  const back = button("返回账号列表", () => { state.account = null; render(); });
  view.append(pagedPanel((account.name || account.external_id) + "的作品", account.items, state.works,
    ["作品与历史", "发布时间", "观测次数", "最近观测"], item =>
      [button(item.title || item.external_id, () => peerWork(item), "link"), publication(item),
        fmt(item.history.length), date(item.history.reduce((latest, row) =>
          Number.isFinite(row.at) && (latest === null || row.at > latest) ? row.at : latest, null))],
    "该账号暂无可公开展示的作品", back));
}

function keywords() {
  const categories = [...new Set(dataset.keywords.map(row => row.category).filter(Boolean))];
  const label = el("label", "一级分类");
  const select = el("select");
  for (const name of ["", ...categories]) {
    const opt = el("option", name || "全部分类");
    opt.value = name;
    select.append(opt);
  }
  if (!categories.includes(category)) category = "";
  select.value = category;
  label.append(select);
  const tools = el("div", null, "tools");
  tools.append(label);
  const list = el("div");
  function draw() {
    const terms = dataset.keywords.filter(row => !category || row.category === category);
    list.replaceChildren(panel("行业监控词库 · " + fmt(terms.length),
      table(["关键词", "一级分类", "二级分类"], terms.map(row => [row.term, row.category, row.subcategory]), "当前分类暂无关键词")));
  }
  select.addEventListener("change", () => { category = select.value; draw(); });
  view.append(tools, list);
  draw();
}

function render() {
  const target = location.hash.slice(1);
  page = Object.hasOwn(pages, target) ? target : "home";
  document.querySelector("#page-title").textContent = pages[page];
  for (const nav of document.querySelectorAll("[data-page]")) nav.setAttribute("aria-current", String(nav.dataset.page === page));
  if (!dataset) return;
  document.querySelector("#updated").textContent = "数据发布于 " + date(dataset.generated_at);
  view.replaceChildren();
  ({home, content, news, hotspots, scores, competitors, keywords})[page]();
}

async function refresh() {
  if (loading) return;
  loading = true;
  const notice = document.querySelector("#notice");
  const control = document.querySelector("#refresh");
  control.disabled = true;
  try {
    const response = await fetch("./dashboard.json", {cache: "no-cache", credentials: "omit"});
    if (!response.ok) throw new Error("request");
    const data = await response.json();
    if (!Array.isArray(data.items) || !Array.isArray(data.sources) || !Array.isArray(data.keywords) ||
        !Number.isFinite(data.generated_at)) throw new Error("format");
    if (!dataset || data.generated_at !== dataset.generated_at) {
      data.items.sort((a, b) => b.last_seen - a.last_seen);
      for (const item of data.items) item.snapshots = (item.snapshots || []).sort((a, b) => b.at - a.at);
      data.hotspots = Array.isArray(data.hotspots) ? data.hotspots : [];
      data.news = Array.isArray(data.news) ? data.news : [];
      data.competitors = Array.isArray(data.competitors) ? data.competitors : [];
      dataset = data;
      render();
    }
    notice.hidden = true;
  } catch {
    notice.hidden = false;
    notice.textContent = dataset ? "本次更新未成功，当前显示上次取得的数据。" : "公开数据暂时无法读取，请稍后刷新。";
  } finally {
    loading = false;
    control.disabled = false;
  }
}

for (const nav of document.querySelectorAll("[data-page]")) nav.addEventListener("click", () => navigate(nav.dataset.page));
document.querySelector("#refresh").addEventListener("click", refresh);
document.querySelector("#close").addEventListener("click", () => dialog.close());
window.addEventListener("hashchange", render);
setInterval(() => {
  if (!document.hidden && !dialog.open && !["INPUT", "SELECT"].includes(document.activeElement.tagName)) refresh();
}, 60000);
render();
refresh();
