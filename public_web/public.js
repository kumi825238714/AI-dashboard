"use strict";

const platforms = {
  douyin: {name: "抖音", mark: "抖"},
  xiaohongshu: {name: "小红书", mark: "红"},
  bilibili: {name: "哔哩哔哩", mark: "B"},
};
const states = {
  success: "成功", partial: "部分可用", blocked: "受限", failed: "失败", idle: "尚未运行", stale: "历史数据",
};
const pages = {home: "情报总览", content: "平台情报", news: "行业资讯", hotspots:"教培热点", keywords: "关键词中心"};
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

function hotspots(){
  const labels={A:"直接教培",B:"模型与工具",C:"技术与行业",D:"可核验的教学关联"};
  const rows=dataset.hotspots.map(c=>{
    const a=el("a",c.title);
    if(typeof c.url==="string" && /^https:\/\//i.test(c.url)){a.href=c.url;a.target="_blank";a.rel="noreferrer"}
    return [a, c.source, c.category+" · "+labels[c.category], fmt(c.score), publication(c), date(c.last_seen), date(c.classified_at)];
  });
  view.append(panel("教培热点 · " + fmt(rows.length),table(["原文","来源","类别","相关度","发布时间","观测时间","分类时间"],rows,"暂无已导出的热点卡")));
}
function news() {
  const titles = {official_news: "官方新闻", official_release: "官方版本发布", government_news: "政府资讯", social_content: "平台内容"};
  const rows = dataset.news.map(item => {
    let title = item.title;
    if (typeof item.url === "string" && item.url.startsWith("https://")) {
      const link = el("a", item.title);
      link.href = item.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      title = link;
    }
    const categories = item.categories.map(c => [c.category, c.subcategory].filter(Boolean).join(" / "));
    return [title, item.source, titles[item.source_type] || "官方资讯", publication(item), date(item.last_seen),
      categories.join("、") || "—", item.matched_terms.join("、") || "—"];
  });
  view.append(panel("行业资讯 · " + fmt(rows.length),
    table(["原文", "来源", "类型", "发布时间", "观测时间", "行业分类", "命中关键词"], rows, "暂无已公开的 AI 行业资讯")));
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
  ({home, content, news, hotspots, keywords})[page]();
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
