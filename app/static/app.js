const POS_KEY = "ai-bubble-tape-positions";
const SEL_KEY = "ai-bubble-tape-symbol";

const COLUMNS = [
  { key: "symbol", label: "Name", align: "name" },
  { key: "price", label: "Last", format: "px", title: "Latest split-adjusted close" },
  { key: "changePct", label: "Day", format: "pct", title: "Change from the prior close" },
  { key: "return20d", label: "20d", format: "pct", title: "20-session return" },
  { key: "excessReturn20VsQqq", label: "Vs QQQ", format: "pct", title: "20-session return minus QQQ, in percentage points" },
  { key: "drawdown63d", label: "Off high", format: "pct", title: "Percent below the highest close of the last 63 sessions" },
  { key: "rsi14", label: "RSI", format: "rsi", title: "Wilder RSI, 14 sessions" },
  { key: "distSma50Pct", label: "Vs 50d", format: "pct", title: "Percent from the 50-session average" },
  { key: "atrPct", label: "ATR%", format: "plain", title: "14-session average true range as a percent of price" },
  { key: "realizedVol20", label: "RV20", format: "plain", title: "20-session realized volatility, annualized" },
  { key: "options.atmIv", label: "IV", format: "plain", title: "At-the-money implied volatility, annualized, on the expiry nearest 30 days" },
  { key: "options.ivRv", label: "IV/RV", format: "ratio", title: "Implied vol divided by 20-session realized vol. Rich is 1.25 or higher. Light is 0.80 or lower." },
  { key: "options.straddlePct", label: "Straddle", format: "straddle", title: "At-the-money call mid plus put mid, as a percent of price. Approximate move priced through that expiry." },
  { key: "options.putCallOi", label: "P/C OI", format: "ratio", title: "Put open interest divided by call open interest on the chosen expiry" },
];

const state = {
  data: null,
  selected: localStorage.getItem(SEL_KEY) || "IREN",
  sort: { key: null, dir: -1 },
};

const $ = (id) => document.getElementById(id);

function el(tag, attrs, children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value == null) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else node.setAttribute(key, value);
  }
  for (const child of children || []) {
    if (child == null || child === false) continue;
    node.append(child.nodeType ? child : document.createTextNode(String(child)));
  }
  return node;
}

function readPositions() {
  try {
    return JSON.parse(localStorage.getItem(POS_KEY)) || {};
  } catch {
    return {};
  }
}

function writePosition(symbol, field, value) {
  const all = readPositions();
  all[symbol] = all[symbol] || {};
  all[symbol][field] = value;
  localStorage.setItem(POS_KEY, JSON.stringify(all));
}

function sharesOf(symbol) {
  const raw = (readPositions()[symbol] || {}).shares;
  if (raw == null || String(raw).trim() === "") return null;
  const number = Number(raw);
  return Number.isFinite(number) ? number : null;
}

function costOf(symbol) {
  const raw = (readPositions()[symbol] || {}).cost;
  if (raw == null || String(raw).trim() === "") return null;
  const number = Number(raw);
  return Number.isFinite(number) && number > 0 ? number : null;
}

function lookup(row, path) {
  return path.split(".").reduce((value, key) => (value == null ? null : value[key]), row);
}

function fmtPx(value) {
  if (value == null || Number.isNaN(value)) return "—";
  const abs = Math.abs(value);
  const digits = abs >= 1 ? 2 : 4;
  return value.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function fmtPlainPct(value, digits = 1) {
  if (value == null || Number.isNaN(value)) return "—";
  return `${value.toFixed(digits)}%`;
}

function fmtPct(value, digits = 1) {
  if (value == null || Number.isNaN(value)) return "—";
  const rounded = Number(value.toFixed(digits));
  if (rounded === 0) return `${(0).toFixed(digits)}%`;
  const sign = rounded > 0 ? "+" : "";
  return `${sign}${rounded.toFixed(digits)}%`;
}

function fmtNum(value, digits = 2) {
  if (value == null || Number.isNaN(value)) return "—";
  return value.toFixed(digits);
}

function fmtDollars(value) {
  if (value == null || Number.isNaN(value)) return "—";
  const sign = value < 0 ? "-" : "";
  return `${sign}$${Math.abs(value).toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`;
}

function tone(value) {
  if (value == null || value === 0) return "";
  return value > 0 ? "up" : "down";
}

function ago(iso) {
  if (!iso) return "";
  const hours = (Date.now() - new Date(iso).getTime()) / 36e5;
  if (!Number.isFinite(hours)) return "";
  if (hours < 1) return "under 1h";
  if (hours < 36) return `${Math.round(hours)}h ago`;
  return `${Math.round(hours / 24)}d ago`;
}

function sparkline(points) {
  const values = (points || []).map((point) => point.views).filter((value) => value != null);
  if (values.length < 2) return null;
  const width = 280;
  const height = 36;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const coords = values.map((value, index) => {
    const x = (index / (values.length - 1)) * (width - 2) + 1;
    const y = height - 2 - ((value - min) / span) * (height - 4);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(" ");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "spark");
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "Wikipedia pageviews, last 90 days");
  const line = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
  line.setAttribute("points", coords);
  svg.append(line);
  return svg;
}

function priceChart(history) {
  const rows = (history || []).filter((point) => point.close != null);
  if (rows.length < 2) {
    return el("p", { class: "muted", text: "Not enough history to chart." });
  }
  const width = 760;
  const height = 240;
  const pad = { l: 52, r: 12, t: 14, b: 26 };
  const smaValues = rows.map((row) => row.sma50).filter((value) => value != null);
  const min = Math.min(...rows.map((row) => row.close), ...smaValues);
  const max = Math.max(...rows.map((row) => row.close), ...smaValues);
  const span = max - min || 1;
  const innerW = width - pad.l - pad.r;
  const innerH = height - pad.t - pad.b;
  const xAt = (index) => pad.l + (index / (rows.length - 1)) * innerW;
  const yAt = (value) => pad.t + (1 - (value - min) / span) * innerH;
  const pathOf = (pick) => rows
    .map((row, index) => (pick(row) == null ? null : `${xAt(index).toFixed(1)},${yAt(pick(row)).toFixed(1)}`))
    .filter(Boolean)
    .join(" ");

  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "chart");
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "Daily close and 50-session average");

  function add(name, attrs) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", name);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    svg.append(node);
    return node;
  }

  add("line", { class: "grid", x1: pad.l, x2: width - pad.r, y1: pad.t, y2: pad.t });
  add("line", { class: "grid", x1: pad.l, x2: width - pad.r, y1: pad.t + innerH, y2: pad.t + innerH });
  const sma = pathOf((row) => row.sma50);
  if (sma) add("polyline", { class: "sma", points: sma });
  add("polyline", { class: "close", points: pathOf((row) => row.close) });
  add("text", { x: 4, y: pad.t + 8 }).textContent = fmtPx(max);
  add("text", { x: 4, y: pad.t + innerH }).textContent = fmtPx(min);
  add("text", { x: pad.l, y: height - 6 }).textContent = rows[0].date;
  const end = add("text", { x: width - pad.r, y: height - 6, "text-anchor": "end" });
  end.textContent = rows[rows.length - 1].date;
  return svg;
}

function renderBanner() {
  const banner = $("banner");
  const data = state.data;
  if (!data) {
    banner.hidden = true;
    return;
  }
  const parts = [];
  if (data.stale) parts.push(`Showing the last saved snapshot. Live pull failed${data.error ? `: ${data.error}` : "."}`);
  if (data.marketError) parts.push(`Prices failed: ${data.marketError}`);
  if (data.sentimentError) parts.push(`Attention failed: ${data.sentimentError}`);
  banner.hidden = parts.length === 0;
  banner.textContent = parts.join(" ");
}

function card(kicker, figure, figureClass, lines) {
  return el("article", { class: "card" }, [
    el("p", { class: "kicker", text: kicker }),
    el("p", { class: `figure ${figureClass || ""}`.trim(), text: figure }),
    ...lines.filter(Boolean).map((line) => el("p", { class: "sub", text: line })),
  ]);
}

function renderCards() {
  const root = $("cards");
  root.replaceChildren();
  const regime = state.data && state.data.regime;
  if (!regime) return;
  const qqq = regime.qqq || {};
  const neo = regime.neocloud || {};
  const premium = regime.premium || {};
  const attention = regime.attention || {};
  const tsla = regime.tsla || {};
  const qqqLines = [
    qqq.distSma50Pct != null ? `${fmtPct(qqq.distSma50Pct)} vs 50-day` : "50-day average unavailable",
    qqq.rsi14 != null ? `RSI ${fmtNum(qqq.rsi14, 1)}` : null,
  ];
  root.append(
    card("QQQ", qqq.price != null ? fmtPx(qqq.price) : "—", "", [
      qqq.changePct != null ? `${fmtPct(qqq.changePct)} on the day` : "Day change unavailable",
      qqqLines.filter(Boolean).join(" · "),
    ]),
    card(
      "Chips vs Nasdaq",
      fmtPct(regime.chipsExcess20d),
      tone(regime.chipsExcess20d),
      ["SMH 20-session return minus QQQ", regime.smhChangePct != null ? `SMH ${fmtPct(regime.smhChangePct)} today` : null],
    ),
    card(
      "Neocloud, equal weight",
      fmtPct(neo.avgReturn20d),
      tone(neo.avgReturn20d),
      [
        neo.excessVsSmh20d != null ? `${fmtPct(neo.excessVsSmh20d)} versus SMH` : null,
        neo.avgDrawdown63d != null ? `${Math.abs(neo.avgDrawdown63d).toFixed(1)}% below the 63-session high` : "Drawdown unavailable",
        neo.avgAtrPct != null ? `Average ATR ${fmtPlainPct(neo.avgAtrPct)}` : null,
      ],
    ),
    card(
      "Neocloud premium",
      premium.avgStraddlePct != null ? `±${fmtPlainPct(premium.avgStraddlePct)}` : "—",
      "",
      [
        premium.count ? `Average straddle on ${premium.count} of ${(neo.members || []).length || premium.count} names` : "No usable straddles",
        premium.avgAtmIv != null ? `Average IV ${fmtPlainPct(premium.avgAtmIv, 0)}` : null,
        premium.avgIvRv != null ? `Average IV/RV ${fmtNum(premium.avgIvRv, 2)}` : null,
      ],
    ),
    card(
      "TSLA",
      tsla.price != null ? fmtPx(tsla.price) : "—",
      "",
      [
        tsla.changePct != null ? `${fmtPct(tsla.changePct)} on the day` : "Day change unavailable",
        tsla.return20d != null ? `${fmtPct(tsla.return20d)} over 20 sessions` : null,
        tsla.excessReturn20VsSmh != null ? `${fmtPct(tsla.excessReturn20VsSmh)} versus SMH` : null,
        tsla.straddlePct != null ? `Straddle ±${fmtPlainPct(tsla.straddlePct)}` : "Straddle unavailable",
      ],
    ),
    card("Skeptic headlines, 7 days", String((attention.zitron || 0) + (attention.burry || 0)), "", [
      `Zitron ${attention.zitron ?? "—"} · Burry ${attention.burry ?? "—"}`,
      `“AI bubble” ${attention.bubble ?? "—"}`,
      `Chanos ${attention.chanos ?? "—"} · Schiff ${attention.schiff ?? "—"}`,
      `“Crypto treasury” ${attention.treasury ?? "—"}`,
    ]),
  );
}

function topicCard(topic) {
  const newsDelta = topic.news7d != null && topic.newsPrior7d != null
    ? `${topic.news7d - topic.newsPrior7d >= 0 ? "+" : ""}${topic.news7d - topic.newsPrior7d} vs the prior 7 days (${topic.newsPrior7d})`
    : "Prior week unavailable";
  const wikiLine = topic.wiki7d != null
    ? `${topic.wiki7d.toLocaleString()} views / 7d${topic.wikiChangePct != null ? ` (${fmtPct(topic.wikiChangePct)})` : ""}`
    : "No pageview series";
  const cardNode = el("article", { class: "topic" }, [
    el("p", { class: "kicker", text: "Coverage" }),
    el("h3", { text: topic.name }),
    el("p", { class: "why", text: topic.why }),
    el("div", { class: "metrics" }, [
      el("div", { class: "stat" }, [el("div", { class: "label", text: "News 7d" }), el("div", { class: "value", text: topic.news7d == null ? "—" : String(topic.news7d) })]),
      el("div", { class: "stat" }, [el("div", { class: "label", text: "Wiki 7d" }), el("div", { class: "value", text: topic.wiki7d == null ? "—" : topic.wiki7d.toLocaleString() })]),
      el("div", { class: "stat" }, [el("div", { class: "label", text: "HN 30d" }), el("div", { class: "value", text: topic.hn30d == null ? "—" : String(topic.hn30d) })]),
    ]),
    el("p", { class: "muted", text: `${newsDelta}. ${wikiLine}.` }),
  ]);
  const spark = sparkline(topic.wikiDaily);
  if (spark) cardNode.append(spark);
  if (topic.wikiNote) cardNode.append(el("p", { class: "warn", text: topic.wikiNote }));
  const list = el("ul", { class: "links" });
  for (const item of topic.headlines || []) {
    const link = el("a", { href: item.url, target: "_blank", rel: "noopener noreferrer", text: item.title || "Untitled" });
    list.append(el("li", {}, [
      link,
      el("span", { class: "meta", text: [item.source, ago(item.published)].filter(Boolean).join(" · ") }),
    ]));
  }
  if ((topic.hnStories || []).length) {
    list.append(el("li", {}, [el("span", { class: "meta", text: "Hacker News, latest stories" })]));
    for (const story of topic.hnStories) {
      list.append(el("li", {}, [
        el("a", { href: story.url, target: "_blank", rel: "noopener noreferrer", text: story.title || "Untitled" }),
        el("span", { class: "meta", text: `${story.points || 0} points · ${ago(story.created)}` }),
      ]));
    }
  }
  cardNode.append(list);
  if ((topic.sourceErrors || []).length) {
    cardNode.append(el("p", { class: "warn", text: topic.sourceErrors.join(" ") }));
  }
  return cardNode;
}

function renderTopics() {
  const root = $("topics");
  const topics = (state.data && state.data.sentiment) || [];
  root.replaceChildren();
  if (!topics.length) {
    root.append(el("p", { class: "muted", text: "Attention data has not arrived." }));
    return;
  }
  const groups = [
    { id: "ai", label: "AI bubble" },
    { id: "dat", label: "Crypto treasuries" },
  ];
  for (const group of groups) {
    const rows = topics.filter((topic) => (topic.section || "ai") === group.id);
    if (!rows.length) continue;
    root.append(el("section", { class: "topic-group" }, [
      el("h3", { class: "group-label", text: group.label }),
      el("div", { class: "topics" }, rows.map(topicCard)),
    ]));
  }
}

function cellValue(row, column) {
  const value = lookup(row, column.key);
  if (column.format === "px") return { text: fmtPx(value), className: "num" };
  if (column.format === "pct") return { text: fmtPct(value), className: `num ${tone(value)}` };
  if (column.format === "plain") return { text: fmtPlainPct(value, column.key.endsWith("atmIv") || column.key.endsWith("realizedVol20") ? 0 : 1), className: "num" };
  if (column.format === "rsi") {
    const klass = value == null ? "" : value >= 70 ? "hot" : value <= 30 ? "cold" : "";
    return { text: fmtNum(value, 1), className: `num ${klass}` };
  }
  if (column.format === "ratio") {
    const tag = column.key === "options.ivRv" ? row.options && row.options.premiumTag : null;
    return { text: fmtNum(value, 2), className: "num", tag };
  }
  if (column.format === "straddle") {
    const dte = row.options && row.options.dte;
    const text = value == null ? "—" : `±${fmtPlainPct(value)}`;
    return { text: dte != null && value != null ? `${text} · ${dte}d` : text, className: "num" };
  }
  return { text: value == null ? "—" : String(value), className: "num" };
}

function sortedTickers() {
  const rows = [...((state.data && state.data.tickers) || [])];
  const { key, dir } = state.sort;
  if (!key) return rows;
  return rows.sort((a, b) => {
    const av = lookup(a, key);
    const bv = lookup(b, key);
    if (av == null && bv == null) return 0;
    if (av == null) return 1;
    if (bv == null) return -1;
    if (typeof av === "string") return av.localeCompare(bv) * dir;
    return (av - bv) * dir;
  });
}

function renderTable() {
  const head = $("tape-head");
  const body = $("tape-body");
  head.replaceChildren(el("tr", {}, COLUMNS.map((column) => {
    const sorted = state.sort.key === column.key;
    const mark = sorted ? (state.sort.dir < 0 ? " ↓" : " ↑") : "";
    const node = el("th", {
      class: column.align === "name" ? "name" : "",
      title: column.title || "",
      scope: "col",
    }, [column.label, mark ? el("span", { class: "mark", text: mark }) : null]);
    node.dataset.sort = column.key;
    return node;
  })));
  const rows = sortedTickers();
  body.replaceChildren(...rows.map((row) => {
    const held = sharesOf(row.symbol);
    const tr = el("tr", { class: row.symbol === state.selected ? "selected" : "" });
    tr.dataset.symbol = row.symbol;
    const name = el("td", { class: "name" }, [
      el("span", { class: "sym", text: row.symbol }),
      held ? el("span", { class: "held", text: "HELD" }) : null,
      el("span", { class: "role", text: row.error ? row.error : row.role }),
    ]);
    tr.append(name);
    for (const column of COLUMNS.slice(1)) {
      const rendered = cellValue(row, column);
      const td = el("td", { class: rendered.className, text: rendered.text });
      if (rendered.tag) td.append(el("span", { class: `tag ${rendered.tag}`, text: rendered.tag }));
      tr.append(td);
    }
    return tr;
  }));
  if (!rows.length) {
    const tr = el("tr");
    tr.append(el("td", { colspan: String(COLUMNS.length), text: "No prices yet." }));
    body.append(tr);
  }
}

function positionReadout(ticker) {
  const shares = sharesOf(ticker.symbol);
  const cost = costOf(ticker.symbol);
  const box = el("div", { class: "side" });
  if (shares == null || shares === 0 || ticker.price == null) {
    box.textContent = "Enter a share count to turn per-share risk into dollars. A negative count is a short. Nothing here is sent anywhere.";
    return box;
  }
  const gross = Math.abs(shares) * ticker.price;
  const side = shares > 0 ? "Long" : "Short";
  const lines = [
    `${side} ${Math.abs(shares).toLocaleString()} shares · gross value ${fmtDollars(gross)}`,
  ];
  if (ticker.atr != null) {
    lines.push(`A 1-ATR move is ${fmtDollars(Math.abs(shares) * ticker.atr)} on this share count.`);
  }
  const straddle = ticker.options && ticker.options.straddleMid;
  if (straddle != null) {
    lines.push(`The listed straddle is ${fmtDollars(Math.abs(shares) * straddle)} on this share count.`);
  }
  if (cost != null) {
    const pnl = shares * (ticker.price - cost);
    const pnlPct = (pnl / (Math.abs(shares) * cost)) * 100;
    lines.push(`Open P/L versus ${fmtPx(cost)} average cost: ${fmtDollars(pnl)} (${fmtPct(pnlPct)}).`);
  }
  box.replaceChildren(...lines.map((line) => el("div", { text: line })));
  return box;
}

function riskParagraphs(ticker) {
  const lines = [];
  if (ticker.atr != null) {
    lines.push(`A 14-session average true range is ${fmtPx(ticker.atr)} per share, ${fmtPlainPct(ticker.atrPct)} of the last price.`);
  }
  const options = ticker.options;
  if (options && options.straddlePct != null) {
    lines.push(`The at-the-money straddle expiring ${options.expiry} (${options.dte} days, strike ${fmtPx(options.atmStrike)}) costs ${fmtPx(options.straddleMid)} per share. That is about ±${fmtPlainPct(options.straddlePct)} through expiration. Call mid ${fmtPx(options.callMid)}, put mid ${fmtPx(options.putMid)}.`);
  } else if (options && options.error) {
    lines.push(`Options chain: ${options.error}`);
  }
  if (options && options.atmIv != null && ticker.realizedVol20 != null) {
    const posture = options.premiumTag === "rich"
      ? "Listed premium is rich relative to the last 20 sessions."
      : options.premiumTag === "light"
        ? "Listed premium is light relative to the last 20 sessions."
        : "Listed premium is close to the last 20 sessions’ realized vol.";
    lines.push(`At-the-money implied vol is ${fmtPlainPct(options.atmIv, 0)} annualized. Twenty-session realized vol is ${fmtPlainPct(ticker.realizedVol20, 0)} annualized. IV/RV is ${fmtNum(options.ivRv, 2)}. ${posture}`);
  }
  if (options && options.skewPts != null) {
    lines.push(`Skew is ${fmtNum(options.skewPts, 1)} volatility points (put near ${fmtPx(options.skewPutStrike)} minus call near ${fmtPx(options.skewCallStrike)}).`);
  }
  if (options && (options.putCallOi != null || options.putCallVolume != null)) {
    lines.push(`Put/call open interest is ${fmtNum(options.putCallOi, 2)}. Put/call volume is ${fmtNum(options.putCallVolume, 2)}.`);
  }
  if (ticker.symbol === "QQQ") {
    lines.push("QQQ is the benchmark, so its beta to itself is 1.");
  } else if (ticker.beta60 != null) {
    lines.push(`Beta to QQQ over ${ticker.betaSessions} sessions is ${fmtNum(ticker.beta60, 2)}. Over that window, a 1% QQQ move lined up with about ${fmtNum(ticker.beta60, 2)}% in this name.`);
  }
  return lines.map((line) => el("p", { text: line }));
}

function whereGrid(ticker) {
  const items = [
    ["Last", fmtPx(ticker.price)],
    ["Day", fmtPct(ticker.changePct)],
    ["Session range", ticker.low != null ? `${fmtPx(ticker.low)} – ${fmtPx(ticker.high)}` : "—"],
    ["Volume vs 20d", ticker.volumeRatio != null ? `${fmtNum(ticker.volumeRatio, 2)}×` : "—"],
    ["20-session", fmtPct(ticker.return20d)],
    ["60-session", fmtPct(ticker.return60d)],
    ["Vs QQQ, 20d", fmtPct(ticker.excessReturn20VsQqq)],
    ["Vs SMH, 20d", fmtPct(ticker.excessReturn20VsSmh)],
    ["Vs 50-day", ticker.distSma50Pct != null ? `${fmtPct(ticker.distSma50Pct)} (${fmtPx(ticker.sma50)})` : "—"],
    ["Vs 200-day", ticker.distSma200Pct != null ? `${fmtPct(ticker.distSma200Pct)} (${fmtPx(ticker.sma200)})` : "Not enough history"],
    ["Off high", ticker.drawdown63d != null ? `${fmtPct(ticker.drawdown63d)} over ${ticker.drawdownSessions} sessions` : "—"],
    ["RSI(14)", fmtNum(ticker.rsi14, 1)],
    ["Beta to QQQ", ticker.beta60 != null ? fmtNum(ticker.beta60, 2) : "—"],
  ];
  return el("div", { class: "stat-grid" }, items.map(([label, value]) => (
    el("div", { class: "stat" }, [
      el("div", { class: "label", text: label }),
      el("div", { class: "value", text: value }),
    ])
  )));
}

function renderDetail() {
  const root = $("detail");
  const ticker = ((state.data && state.data.tickers) || []).find((row) => row.symbol === state.selected)
    || ((state.data && state.data.tickers) || [])[0];
  if (!ticker) {
    root.replaceChildren();
    return;
  }
  state.selected = ticker.symbol;
  const saved = readPositions()[ticker.symbol] || {};
  const shares = el("input", { id: "shares", inputmode: "decimal", value: saved.shares || "", autocomplete: "off" });
  const cost = el("input", { id: "cost", inputmode: "decimal", value: saved.cost || "", autocomplete: "off" });
  let currentReadout = positionReadout(ticker);
  function readoutUpdate(next) {
    currentReadout.replaceWith(next);
    currentReadout = next;
  }
  shares.addEventListener("input", () => {
    writePosition(ticker.symbol, "shares", shares.value);
    readoutUpdate(positionReadout(ticker));
    renderTable();
  });
  cost.addEventListener("input", () => {
    writePosition(ticker.symbol, "cost", cost.value);
    readoutUpdate(positionReadout(ticker));
  });

  const clear = el("button", { class: "clear", type: "button", text: "Clear this name" });
  clear.addEventListener("click", () => {
    writePosition(ticker.symbol, "shares", "");
    writePosition(ticker.symbol, "cost", "");
    renderDetail();
    renderTable();
  });

  const notepad = el("div", { class: "detail-card notepad" }, [
    el("h3", { text: "Position notepad" }),
    el("p", { class: "muted", text: "Stored only in this browser. Dollars update from the last close on this page." }),
    el("label", { for: "shares", text: "Shares (negative for a short)" }),
    shares,
    el("label", { for: "cost", text: "Average cost" }),
    cost,
    currentReadout,
    clear,
  ]);

  const risk = el("div", { class: "detail-card" }, [
    el("h3", { text: "Position risk" }),
    ...riskParagraphs(ticker),
  ]);
  const chartCard = el("div", { class: "detail-card" }, [
    el("p", { class: "legend" }, [
      el("span", {}, [el("span", { class: "swatch close" }), "Close"]),
      el("span", {}, [el("span", { class: "swatch sma" }), "50-session average"]),
    ]),
    el("div", { class: "chart-wrap" }, [priceChart(ticker.history)]),
    el("h3", { text: "Where it sits" }),
    whereGrid(ticker),
  ]);

  root.replaceChildren(
    el("h2", {}, [ticker.symbol, " ", el("span", { text: `${ticker.name} · ${ticker.role}` })]),
    el("div", { class: "detail-grid" }, [notepad, risk]),
    chartCard,
  );
}

function sessionColor(t) {
  const older = [92, 97, 86];
  const newer = [214, 178, 94];
  const mix = older.map((channel, index) => Math.round(channel + (newer[index] - channel) * t));
  return `rgb(${mix[0]}, ${mix[1]}, ${mix[2]})`;
}

function scatterPlot(points, arrows, label) {
  const width = 640;
  const height = 420;
  const pad = { l: 72, r: 48, t: 36, b: 36 };
  const extra = arrows || [];
  const xs = points.map((point) => point.x).concat(extra.map((arrow) => arrow.x), [0]);
  const ys = points.map((point) => point.y).concat(extra.map((arrow) => arrow.y), [0]);
  let minX = Math.min(...xs);
  let maxX = Math.max(...xs);
  let minY = Math.min(...ys);
  let maxY = Math.max(...ys);
  const spanX = (maxX - minX) || 1;
  const spanY = (maxY - minY) || 1;
  minX -= spanX * 0.12;
  maxX += spanX * 0.12;
  minY -= spanY * 0.14;
  maxY += spanY * 0.14;
  const xAt = (value) => pad.l + ((value - minX) / (maxX - minX)) * (width - pad.l - pad.r);
  const yAt = (value) => pad.t + (1 - (value - minY) / (maxY - minY)) * (height - pad.t - pad.b);

  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "chart embed");
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", label);

  function add(name, attrs) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", name);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    svg.append(node);
    return node;
  }

  if (minX < 0 && maxX > 0) add("line", { class: "grid", x1: xAt(0), x2: xAt(0), y1: pad.t, y2: height - pad.b });
  if (minY < 0 && maxY > 0) add("line", { class: "grid", x1: pad.l, x2: width - pad.r, y1: yAt(0), y2: yAt(0) });

  for (const point of points) {
    const dot = add("circle", {
      cx: xAt(point.x).toFixed(1),
      cy: yAt(point.y).toFixed(1),
      r: point.t > 0.92 ? 4 : 2.4,
      fill: sessionColor(point.t),
    });
    const title = document.createElementNS("http://www.w3.org/2000/svg", "title");
    title.textContent = point.date;
    dot.append(title);
  }

  const originX = xAt(0);
  const originY = yAt(0);
  const oriented = extra.map((arrow) => {
    const tipX = xAt(arrow.x);
    const tipY = yAt(arrow.y);
    const dx = tipX - originX;
    const dy = tipY - originY;
    const length = Math.hypot(dx, dy) || 1;
    return {
      arrow,
      tipX,
      tipY,
      ux: dx / length,
      uy: dy / length,
      angle: Math.atan2(dy, dx),
    };
  }).sort((a, b) => a.angle - b.angle);

  let cluster = [];
  function placeCluster(group) {
    const mid = (group.length - 1) / 2;
    group.forEach((item, index) => {
      const shift = (index - mid) * 16;
      const px = -item.uy;
      const py = item.ux;
      item.labelX = item.tipX + item.ux * 16 + px * shift;
      item.labelY = item.tipY + item.uy * 16 + py * shift;
    });
  }
  for (const item of oriented) {
    const previous = cluster[cluster.length - 1];
    const gap = previous ? Math.abs(item.angle - previous.angle) : Infinity;
    if (previous && gap < 0.35) cluster.push(item);
    else {
      if (cluster.length) placeCluster(cluster);
      cluster = [item];
    }
  }
  if (cluster.length) placeCluster(cluster);

  for (const item of oriented) {
    const { tipX, tipY, ux, uy, arrow } = item;
    add("line", { class: "arrow", x1: originX, y1: originY, x2: tipX, y2: tipY });
    const head = 8;
    const px = -uy;
    const py = ux;
    add("polygon", {
      class: "head",
      points: [
        `${tipX.toFixed(1)},${tipY.toFixed(1)}`,
        `${(tipX - ux * head + px * 3.5).toFixed(1)},${(tipY - uy * head + py * 3.5).toFixed(1)}`,
        `${(tipX - ux * head - px * 3.5).toFixed(1)},${(tipY - uy * head - py * 3.5).toFixed(1)}`,
      ].join(" "),
    });
    const text = add("text", {
      x: item.labelX.toFixed(1),
      y: item.labelY.toFixed(1),
      "text-anchor": ux >= 0 ? "start" : "end",
      "dominant-baseline": "middle",
    });
    text.textContent = arrow.symbol;
  }
  return svg;
}

function renderStructure() {
  const root = $("structure-charts");
  const note = $("structure-note");
  const structure = state.data && state.data.structure;
  if (!root || !note) return;
  if (!structure) {
    note.textContent = "The joint view has not arrived.";
    root.replaceChildren();
    return;
  }
  if (structure.error || !structure.pca) {
    note.textContent = structure.error || "The joint view could not be built.";
    root.replaceChildren();
    return;
  }
  note.textContent = structure.reading;
  const loadings = el("ul", { class: "loadings" }, (structure.arrows || []).map((arrow) => (
    el("li", {}, [
      el("span", { class: "sym", text: arrow.symbol }),
      `PC1 ${fmtNum(arrow.pc1, 2)}`,
      `  PC2 ${fmtNum(arrow.pc2, 2)}`,
    ])
  )));
  root.replaceChildren(
    el("article", { class: "detail-card embed-card" }, [
      el("h3", { text: "PCA biplot" }),
      el("p", { class: "legend" }, [
        el("span", {}, [el("span", { class: "swatch close" }), "Older sessions"]),
        el("span", {}, [el("span", { class: "swatch sma" }), "Newer sessions and the names"]),
      ]),
      el("div", { class: "chart-wrap" }, [scatterPlot(structure.pca, structure.arrows, "PCA biplot of daily returns")]),
      loadings,
    ]),
    el("article", { class: "detail-card embed-card" }, [
      el("h3", { text: "t-SNE" }),
      el("p", { class: "muted", text: `Perplexity ${structure.perplexity}. Sessions with a similar pattern across these names sit near each other. Distances are not in return units.` }),
      el("div", { class: "chart-wrap" }, [scatterPlot(structure.tsne, null, "t-SNE of daily return patterns")]),
    ]),
  );
}

function renderMeta() {
  const data = state.data;
  if (!data) return;
  const summary = $("summary");
  const notes = data.regime && data.regime.notes;
  if (notes && notes.length) {
    summary.replaceChildren(...notes.map((note) => el("p", { class: "note" }, [
      el("span", { class: "note-label", text: note.label }),
      el("span", { class: "note-text", text: note.text }),
    ])));
  } else {
    summary.textContent = data.regime && data.regime.summary
      ? data.regime.summary
      : "The tape came back without a summary.";
  }
  const when = data.generatedAt ? new Date(data.generatedAt).toLocaleString() : "unknown time";
  $("asof").textContent = `${data.stale ? "Saved snapshot · " : ""}${when}`;
}

function renderAll() {
  renderBanner();
  renderMeta();
  renderCards();
  renderTopics();
  renderTable();
  renderStructure();
  renderDetail();
}

async function load(refresh) {
  const button = $("refresh");
  button.disabled = true;
  const started = Date.now();
  $("asof").textContent = refresh ? "Refreshing the tape…" : "Pulling the tape…";
  const timer = setInterval(() => {
    const seconds = Math.round((Date.now() - started) / 1000);
    $("asof").textContent = `${refresh ? "Refreshing" : "Pulling"} prices and option chains… ${seconds}s`;
  }, 1000);
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 180000);
  try {
    const response = await fetch(refresh ? "/api/dashboard?refresh=true" : "/api/dashboard", { signal: controller.signal });
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.detail || `Request failed (${response.status})`);
    }
    state.data = payload;
    if (!(payload.tickers || []).some((row) => row.symbol === state.selected)) {
      state.selected = (payload.tickers && payload.tickers[0] && payload.tickers[0].symbol) || state.selected;
    }
    renderAll();
  } catch (error) {
    $("banner").hidden = false;
    $("banner").textContent = error.name === "AbortError"
      ? "The pull took longer than 3 minutes and was stopped. Try Refresh."
      : `Could not load the tape. ${error.message}`;
    $("summary").textContent = "The desk is up, and this pull did not finish.";
  } finally {
    clearInterval(timer);
    clearTimeout(timeout);
    button.disabled = false;
  }
}

function onHeadClick(event) {
  const header = event.target.closest("th");
  if (!header || !header.dataset.sort) return;
  const key = header.dataset.sort;
  if (state.sort.key === key) state.sort.dir *= -1;
  else state.sort = { key, dir: key === "symbol" ? 1 : -1 };
  renderTable();
}

function onRowClick(event) {
  const row = event.target.closest("tr");
  if (!row || !row.dataset.symbol) return;
  state.selected = row.dataset.symbol;
  localStorage.setItem(SEL_KEY, state.selected);
  renderTable();
  renderDetail();
}

$("tape-head").addEventListener("click", onHeadClick);
$("tape-body").addEventListener("click", onRowClick);
$("refresh").addEventListener("click", () => load(true));
load(false);
