/* Static explorer for the usage bridge and the agent eval. Data: data.json (scripts/export_site_data.py). */
(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const NS = "http://www.w3.org/2000/svg";
  const state = { org: null, month: "2026-10", def: "project", sort: { key: "delta", dir: -1 } };
  let D = null;
  const byOrg = {};

  // ---------- formatting ----------
  const nf0 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
  const nf1 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1, minimumFractionDigits: 1 });
  const nf2 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2, minimumFractionDigits: 2 });
  function gb(x) {
    if (x == null) return "–";
    const a = Math.abs(x);
    return a >= 100 ? nf0.format(x) : a >= 10 ? nf1.format(x) : nf2.format(x);
  }
  const sgb = (x) => (x == null ? "–" : Math.abs(x) < 0.005 ? "0" : (x > 0 ? "+" : "−") + gb(Math.abs(x)));
  const usd = (x) => (x == null ? "–" : "$" + (Math.abs(x) >= 1000 ? nf0.format(x) : nf2.format(x)));
  const pct = (x) => (x == null || !isFinite(x) ? "–" : (x > 0 ? "+" : x < 0 ? "−" : "") + nf0.format(Math.abs(x * 100)) + "%");
  const monthName = (m) => {
    const [y, mo] = m.split("-").map(Number);
    return new Date(Date.UTC(y, mo - 1, 1)).toLocaleString("en-US", { month: "short", year: "numeric", timeZone: "UTC" });
  };
  const prevMonth = (m) => {
    const i = D.months.indexOf(m);
    return i > 0 ? D.months[i - 1] : null;
  };
  const el = (tag, attrs = {}, text) => {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text != null) n.textContent = text;
    return n;
  };
  const sv = (tag, attrs = {}, text) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text != null) n.textContent = text;
    return n;
  };
  const cssVar = (name) => getComputedStyle($(".viz-root")).getPropertyValue(name).trim();

  // ---------- tooltip ----------
  const tip = $("#tooltip");
  function showTip(evt, title, rows) {
    tip.replaceChildren();
    tip.appendChild(el("div", { class: "tt-title" }, title));
    for (const r of rows) {
      const row = el("div", { class: "tt-row" });
      if (r.color) {
        const k = el("span", { class: "tt-key" });
        k.style.background = r.color;
        row.appendChild(k);
      }
      row.appendChild(el("b", {}, r.value));
      row.appendChild(el("span", { class: "tt-name" }, r.name));
      tip.appendChild(row);
    }
    tip.hidden = false;
    let x, y;
    if (evt.clientX != null && evt.type !== "focus") { x = evt.clientX; y = evt.clientY; }
    else { const b = evt.target.getBoundingClientRect(); x = b.left + b.width / 2; y = b.top; }
    const w = tip.offsetWidth, h = tip.offsetHeight;
    tip.style.left = Math.min(window.innerWidth - w - 8, Math.max(8, x + 12)) + "px";
    tip.style.top = Math.max(8, y - h - 12) + "px";
  }
  const hideTip = () => { tip.hidden = true; };
  function hover(node, title, rows) {
    node.setAttribute("tabindex", "0");
    node.addEventListener("pointermove", (e) => showTip(e, title, rows()));
    node.addEventListener("focus", (e) => showTip(e, title, rows()));
    node.addEventListener("pointerleave", hideTip);
    node.addEventListener("blur", hideTip);
  }

  // ---------- shapes ----------
  // bar from y0 (baseline side, square) to y1 (data end, 4px rounded)
  function barPath(x, w, yBase, yEnd) {
    const h = Math.abs(yEnd - yBase);
    const r = Math.min(4, h / 2, w / 2);
    if (h < 0.5) return `M${x},${yBase}h${w}`;
    if (yEnd < yBase) {
      return `M${x},${yBase}V${yEnd + r}Q${x},${yEnd} ${x + r},${yEnd}H${x + w - r}Q${x + w},${yEnd} ${x + w},${yEnd + r}V${yBase}Z`;
    }
    return `M${x},${yBase}V${yEnd - r}Q${x},${yEnd} ${x + r},${yEnd}H${x + w - r}Q${x + w},${yEnd} ${x + w},${yEnd - r}V${yBase}Z`;
  }
  function hbarPath(xBase, xEnd, y, h) {
    const w = Math.abs(xEnd - xBase);
    const r = Math.min(4, w / 2, h / 2);
    if (w < 0.5) return `M${xBase},${y}v${h}`;
    if (xEnd > xBase) {
      return `M${xBase},${y}H${xEnd - r}Q${xEnd},${y} ${xEnd},${y + r}V${y + h - r}Q${xEnd},${y + h} ${xEnd - r},${y + h}H${xBase}Z`;
    }
    return `M${xBase},${y}H${xEnd + r}Q${xEnd},${y} ${xEnd},${y + r}V${y + h - r}Q${xEnd},${y + h} ${xEnd + r},${y + h}H${xBase}Z`;
  }
  function niceTicks(min, max, n = 4) {
    if (max === min) max = min + 1;
    const span = max - min, step0 = span / n, mag = Math.pow(10, Math.floor(Math.log10(step0)));
    const step = [1, 2, 2.5, 5, 10].map((f) => f * mag).find((s) => span / s <= n) || 10 * mag;
    const t = [];
    let v = Math.floor(min / step + 1e-9) * step;
    t.push(+v.toFixed(10));
    while (v < max - step * 1e-9) { v += step; t.push(+v.toFixed(10)); }
    return t;
  }
  const tickFmt = (v) => (Math.abs(v) >= 10000 ? nf0.format(v / 1000) + "K" : Math.abs(v) >= 10 || v === 0 ? nf0.format(v) : String(+v.toFixed(2)));

  // ---------- charts ----------
  function bridgeChart(host, b, pm, m) {
    host.replaceChildren();
    const W = 480, H = 280, L = 46, R = 8, T = 22, B = 46;
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Usage bridge" });
    host.appendChild(svg);
    if (!b) {
      svg.appendChild(sv("text", { x: W / 2, y: H / 2, "text-anchor": "middle", class: "empty" }, "No usage in this month or the month before."));
      return;
    }
    const steps = [
      { name: `${monthName(pm)}`, kind: "total", v: b.start_gb },
      { name: "New teams", kind: "delta", v: b.new_gb },
      { name: "Returning", kind: "delta", v: b.reactivated_gb },
      { name: "Teams grew", kind: "delta", v: b.expansion_gb },
      { name: "Teams shrank", kind: "delta", v: b.contraction_gb },
      { name: "Teams stopped", kind: "delta", v: b.churned_gb },
      { name: `${monthName(m)}`, kind: "total", v: b.end_gb },
    ];
    let run = 0;
    for (const s of steps) {
      if (s.kind === "total") { s.y0 = 0; s.y1 = s.v; run = s.v; }
      else { s.y0 = run; s.y1 = run + s.v; run = s.y1; }
    }
    const lo = Math.min(0, ...steps.map((s) => Math.min(s.y0, s.y1)));
    const hi = Math.max(...steps.map((s) => Math.max(s.y0, s.y1)), 1e-6);
    const ticks = niceTicks(lo, hi);
    const ymin = ticks[0], ymax = ticks[ticks.length - 1];
    const y = (v) => T + (H - T - B) * (1 - (v - ymin) / (ymax - ymin));
    const band = (W - L - R) / steps.length, bw = Math.min(24, band * 0.5);
    const g = sv("g", { class: "grid" });
    for (const t of ticks) {
      g.appendChild(sv("line", { x1: L, x2: W - R, y1: y(t), y2: y(t) }));
      svg.appendChild(sv("text", { x: L - 8, y: y(t) + 4, "text-anchor": "end" }, tickFmt(t)));
    }
    svg.insertBefore(g, svg.firstChild);
    steps.forEach((s, i) => {
      const cx = L + band * i + band / 2, x = cx - bw / 2;
      const col = sv("g", { class: "col" });
      const color = s.kind === "total" ? cssVar("--total") : s.v >= 0 ? cssVar("--up") : cssVar("--down");
      const yb = s.kind === "total" ? y(0) : y(s.y0), ye = y(s.y1);
      col.appendChild(sv("path", { d: barPath(x, bw, yb, ye), fill: color, class: "mark" }));
      if (i < steps.length - 1) {
        const nx = L + band * (i + 1) + band / 2 - bw / 2;
        svg.appendChild(sv("line", { x1: x + bw, x2: nx, y1: y(s.y1), y2: y(s.y1), stroke: cssVar("--hairline"), "stroke-width": 1 }));
      }
      if (Math.abs(s.v) > 1e-9) {
        const above = s.kind === "total" || s.v >= 0;
        const ty = above ? Math.min(yb, ye) - 6 : Math.max(yb, ye) + 14;
        col.appendChild(sv("text", { x: cx, y: ty, "text-anchor": "middle", class: "val" }, s.kind === "total" ? gb(s.v) : sgb(s.v)));
      }
      const words = s.name.split(" ");
      const lab = sv("text", { x: cx, y: H - B + 18, "text-anchor": "middle", class: "cat" });
      if (words.length > 1 && s.kind !== "total") {
        lab.appendChild(sv("tspan", { x: cx, dy: 0 }, words[0]));
        lab.appendChild(sv("tspan", { x: cx, dy: 14 }, words.slice(1).join(" ")));
      } else lab.textContent = s.name;
      col.appendChild(lab);
      col.appendChild(sv("rect", { x: cx - band / 2, y: T, width: band, height: H - T - B, class: "hit" }));
      hover(col, s.name, () => [{ value: (s.kind === "total" ? gb(s.v) : sgb(s.v)) + " GB", name: s.kind === "total" ? "total" : "change", color }]);
      svg.appendChild(col);
    });
    svg.appendChild(sv("line", { x1: L, x2: W - R, y1: y(0), y2: y(0), class: "zero" }));
  }

  function effectsChart(host, b) {
    host.replaceChildren();
    const rows = b ? [
      { name: "More or fewer people", v: b.user_effect_gb },
      { name: "Runs per person", v: b.frequency_effect_gb },
      { name: "Data per run", v: b.volume_effect_gb },
      { name: "Automation (CI, API keys)", v: b.automation_effect_gb },
    ] : [];
    const W = 480, rowH = 52, T = 10, H = T + rowH * 4 + 10, labelW = 160, R = 60;
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Change of continuing teams by cause" });
    host.appendChild(svg);
    const total = rows.reduce((a, r) => a + Math.abs(r.v || 0), 0);
    if (!b || total < 1e-9) {
      svg.appendChild(sv("text", { x: W / 2, y: H / 2, "text-anchor": "middle", class: "empty" }, "No team was active in both months."));
      return;
    }
    const mx = Math.max(...rows.map((r) => Math.abs(r.v)));
    const hasNeg = rows.some((r) => r.v < -1e-9), hasPos = rows.some((r) => r.v > 1e-9);
    const plotL = labelW + (hasNeg ? R : 10), plotR = W - (hasPos ? R : 10);
    const zero = hasNeg && hasPos ? (plotL + plotR) / 2 : hasNeg ? plotR : plotL;
    const scale = (hasNeg && hasPos ? (plotR - plotL) / 2 : plotR - plotL) / mx;
    rows.forEach((r, i) => {
      const yc = T + rowH * i + rowH / 2, bh = 20;
      const g = sv("g", { class: "col" });
      g.appendChild(sv("text", { x: 0, y: yc + 4, class: "cat" }, r.name));
      const color = r.v >= 0 ? cssVar("--up") : cssVar("--down");
      const xe = zero + r.v * scale;
      g.appendChild(sv("path", { d: hbarPath(zero, xe, yc - bh / 2, bh), fill: color, class: "mark" }));
      g.appendChild(sv("text", { x: r.v >= 0 ? xe + 6 : xe - 6, y: yc + 4, "text-anchor": r.v >= 0 ? "start" : "end", class: "val" }, sgb(r.v)));
      g.appendChild(sv("rect", { x: 0, y: yc - rowH / 2, width: W, height: rowH, class: "hit" }));
      hover(g, r.name, () => [{ value: sgb(r.v) + " GB", name: "change", color }]);
      svg.appendChild(g);
    });
    svg.appendChild(sv("line", { x1: zero, x2: zero, y1: T, y2: H - 10, class: "zero" }));
  }

  function usageChart(host, series, sel) {
    host.replaceChildren();
    const W = 1060, H = 250, L = 52, R = 10, T = 14, B = 30;
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Monthly usage, human and automated" });
    host.appendChild(svg);
    const byM = Object.fromEntries(series.map((s) => [s.m, s]));
    const months = D.months;
    const hi = Math.max(1e-6, ...series.map((s) => s.gb));
    const ticks = niceTicks(0, hi);
    const ymax = ticks[ticks.length - 1];
    const y = (v) => T + (H - T - B) * (1 - v / ymax);
    const band = (W - L - R) / months.length, bw = Math.min(24, band * 0.6);
    const g = sv("g", { class: "grid" });
    for (const t of ticks) {
      g.appendChild(sv("line", { x1: L, x2: W - R, y1: y(t), y2: y(t) }));
      svg.appendChild(sv("text", { x: L - 8, y: y(t) + 4, "text-anchor": "end" }, tickFmt(t)));
    }
    svg.appendChild(g);
    const c1 = cssVar("--series-1"), c2 = cssVar("--series-2");
    months.forEach((m, i) => {
      const s = byM[m] || { gb: 0, human_gb: 0, auto_gb: 0, users: 0 };
      const cx = L + band * i + band / 2, x = cx - bw / 2;
      const col = sv("g", { class: "col" });
      const dim = m !== sel && m !== prevMonth(sel) ? " dim" : "";
      const yh = y(s.human_gb), ya = y(s.human_gb + s.auto_gb);
      if (s.human_gb > 0) col.appendChild(sv("path", { d: s.auto_gb > 0 ? `M${x},${y(0)}V${yh}H${x + bw}V${y(0)}Z` : barPath(x, bw, y(0), yh), fill: c1, class: "mark" + dim }));
      if (s.auto_gb > 0) {
        const top = Math.min(ya, yh - 2);
        col.appendChild(sv("path", { d: barPath(x, bw, s.human_gb > 0 ? yh - 2 : y(0), top), fill: c2, class: "mark" + dim }));
      }
      const show = i % 2 === months.length % 2 || m === sel;
      if (show) col.appendChild(sv("text", { x: cx, y: H - B + 18, "text-anchor": "middle", class: m === sel ? "cat" : "" }, monthName(m).replace(" 20", " '")));
      col.appendChild(sv("rect", { x: cx - band / 2, y: T, width: band, height: H - T - B, class: "hit" }));
      hover(col, monthName(m), () => [
        { value: gb(s.gb) + " GB", name: "total" },
        { value: gb(s.human_gb) + " GB", name: "human", color: c1 },
        { value: gb(s.auto_gb) + " GB", name: "automated", color: c2 },
        { value: String(s.users), name: "active people" },
      ]);
      if (i > 0) {
        col.addEventListener("click", () => { state.month = m; $("#f-month").value = m; render(); });
        col.addEventListener("keydown", (e) => { if (e.key === "Enter") { state.month = m; $("#f-month").value = m; render(); } });
      }
      svg.appendChild(col);
    });
    svg.appendChild(sv("line", { x1: L, x2: W - R, y1: y(0), y2: y(0), class: "zero" }));
  }

  // ---------- panels ----------
  function tile(label, value, delta, isText) {
    const t = el("div", { class: "tile" });
    t.appendChild(el("div", { class: "label" }, label));
    t.appendChild(el("div", { class: "value" + (isText ? " text" : "") }, value));
    if (delta) t.appendChild(el("div", { class: "delta" }, delta));
    return t;
  }

  function teamTable(rows) {
    const t = $("#team-table");
    t.replaceChildren();
    const head = el("thead"), hr = el("tr");
    [["Team", ""], ["Status", ""], ["People", "num"], ["Usage GB", "num"], ["Change GB", "num"]].forEach(([h, c]) => hr.appendChild(el("th", { class: c }, h)));
    head.appendChild(hr);
    t.appendChild(head);
    const body = el("tbody");
    if (!rows || !rows.length) {
      const tr = el("tr"); const td = el("td", { colspan: 5 }, "No active teams this month."); tr.appendChild(td); body.appendChild(tr);
    }
    const label = { new: "new", reactivated: "returning", expansion: "expansion", contraction: "contraction", flat: "flat", churned: "stopped" };
    for (const r of rows || []) {
      const tr = el("tr");
      tr.appendChild(el("td", {}, r.team));
      const st = el("td"); st.appendChild(el("span", { class: "chip" }, label[r.status] || r.status)); tr.appendChild(st);
      tr.appendChild(el("td", { class: "num" }, String(r.users)));
      tr.appendChild(el("td", { class: "num" }, gb(r.gb)));
      tr.appendChild(el("td", { class: "num" }, sgb(r.delta_gb)));
      body.appendChild(tr);
    }
    t.appendChild(body);
  }

  function revenuePanel(r, rp) {
    const host = $("#revenue");
    host.replaceChildren();
    if (!r) { host.appendChild(el("p", { class: "note" }, "No subscription in force this month.")); return; }
    const grid = el("div", { class: "rev" });
    const add = (label, value) => { const d = el("div"); d.appendChild(el("div", { class: "label" }, label)); d.appendChild(el("div", { class: "value" }, value)); grid.appendChild(d); };
    add("Plan", r.plan);
    add("Invoiced this month", usd(r.invoiced) + (rp ? `  (${rp.invoiced === r.invoiced ? "no change" : (r.invoiced > rp.invoiced ? "+" : "−") + usd(Math.abs(r.invoiced - rp.invoiced)).slice(0)})` : ""));
    if (r.plan === "enterprise") {
      add("Usage value at contract rate", usd(r.consumption));
      add("Projected overage, contract year", usd(r.projected_overage));
    } else {
      add("Usage this month", gb(r.usage_gb) + " GB");
      add("Overage billed", usd(r.overage));
    }
    host.appendChild(grid);
    if (r.plan === "enterprise" && r.commit) {
      const share = r.commit_used || 0;
      const m = el("div", { class: "meter" });
      m.appendChild(el("div", { class: "label note" }, "Annual commit used, contract year to date"));
      const track = el("div", { class: "track", role: "meter", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(Math.round(share * 100)) });
      const fill = el("div", { class: "fill" + (share > 1 ? " over" : "") });
      fill.style.width = Math.min(100, share * 100) + "%";
      track.appendChild(fill);
      m.appendChild(track);
      const cap = el("div", { class: "cap" });
      cap.appendChild(el("span", {}, nf0.format(share * 100) + "% used" + (share > 1 ? " (in overage)" : "")));
      cap.appendChild(el("span", {}, usd(r.commit) + " commit"));
      m.appendChild(cap);
      host.appendChild(m);
      host.appendChild(el("p", { class: "rev-explain" },
        `The invoice is the commit installment (${usd(r.commit / 12)} a month) until consumption in the contract year passes the ${usd(r.commit)} commit; then overage is billed. Usage can grow a lot before revenue moves.`));
    } else if (r.plan === "pro") {
      host.appendChild(el("p", { class: "rev-explain" }, "Pro (illustrative terms): $249 a month includes 10 GB; each GB beyond that is $3."));
    } else {
      host.appendChild(el("p", { class: "rev-explain" }, "Free plan: no revenue at any usage level."));
    }
  }

  // ---------- accounts table ----------
  function accountRows() {
    const m = state.month, pm = prevMonth(m);
    return D.accounts.map((a) => {
      const u = (D.usage[a.org_id] || []).find((x) => x.m === m);
      const up = (D.usage[a.org_id] || []).find((x) => x.m === pm);
      const b = ((D.bridge[a.org_id] || {})[state.def] || []).find((x) => x.m === m);
      const r = (D.revenue[a.org_id] || []).find((x) => x.m === m);
      const now = u ? u.gb : 0, before = up ? up.gb : 0;
      return {
        org_id: a.org_id, name: a.org_name, star: !!a.story, plan: r ? r.plan : a.plan,
        gb: now, delta: now - before, pct: before > 0 ? (now - before) / before : null,
        driver: b ? b.driver : "–", new_teams: b ? b.new_teams : 0, stopped: b ? b.churned_teams : 0,
        invoiced: r ? r.invoiced : 0, active: now > 0 || before > 0,
      };
    }).filter((r) => r.active);
  }

  function accountsTable() {
    $("#acc-month").textContent = monthName(state.month);
    const t = $("#acc-table");
    t.replaceChildren();
    const cols = [
      ["name", "Account", ""], ["plan", "Plan", ""], ["gb", "Usage GB", "num"], ["delta", "Change GB", "num"],
      ["pct", "Change", "num"], ["driver", "Main driver", ""], ["new_teams", "New teams", "num"],
      ["stopped", "Teams stopped", "num"], ["invoiced", "Invoiced", "num"],
    ];
    const rows = accountRows();
    const { key, dir } = state.sort;
    rows.sort((a, b) => {
      const x = a[key], y = b[key];
      if (typeof x === "string") return dir * x.localeCompare(y);
      return dir * ((x ?? -Infinity) - (y ?? -Infinity));
    });
    const head = el("thead"), hr = el("tr");
    for (const [k, label, c] of cols) {
      const th = el("th", { class: c, scope: "col", tabindex: "0" }, label);
      if (k === key) th.setAttribute("aria-sort", dir < 0 ? "descending" : "ascending");
      const go = () => { state.sort = { key: k, dir: k === key ? -dir : (typeof rows[0]?.[k] === "string" ? 1 : -1) }; accountsTable(); };
      th.addEventListener("click", go);
      th.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
      hr.appendChild(th);
    }
    head.appendChild(hr);
    t.appendChild(head);
    const body = el("tbody");
    for (const r of rows) {
      const tr = el("tr", { class: "click" + (r.org_id === state.org ? " selected" : ""), tabindex: "0" });
      const nm = el("td");
      nm.appendChild(document.createTextNode(r.name));
      if (r.star) nm.appendChild(el("span", { class: "star", title: "planted story" }, " ★"));
      tr.appendChild(nm);
      tr.appendChild(el("td", {}, r.plan));
      tr.appendChild(el("td", { class: "num" }, gb(r.gb)));
      tr.appendChild(el("td", { class: "num" }, sgb(r.delta)));
      tr.appendChild(el("td", { class: "num" }, pct(r.pct)));
      tr.appendChild(el("td", {}, r.driver));
      tr.appendChild(el("td", { class: "num" }, String(r.new_teams)));
      tr.appendChild(el("td", { class: "num" }, String(r.stopped)));
      tr.appendChild(el("td", { class: "num" }, usd(r.invoiced)));
      const open = () => { state.org = r.org_id; $("#f-account").value = r.org_id; render(); $("#explorer").scrollIntoView({ behavior: "smooth" }); };
      tr.addEventListener("click", open);
      tr.addEventListener("keydown", (e) => { if (e.key === "Enter") open(); });
      body.appendChild(tr);
    }
    t.appendChild(body);
  }

  // ---------- evals ----------
  const COND = { raw: "Raw tables only", semantic: "Semantic layer", semantic_docs: "Semantic layer + definitions" };
  const CATS = ["usage", "bridge", "driver", "revenue", "clarify"];
  const CAT_LABEL = { usage: "Usage", bridge: "Bridge", driver: "Growth driver", revenue: "Revenue", clarify: "Needs clarifying" };

  function evalSummary() {
    const s = D.evals.summary, t = $("#eval-summary");
    const head = el("thead"), hr = el("tr");
    hr.appendChild(el("th", {}, "Setup"));
    for (const c of CATS) hr.appendChild(el("th", { class: "num" }, CAT_LABEL[c]));
    ["Overall", "Avg tool calls", "Avg seconds", "Cost"].forEach((h) => hr.appendChild(el("th", { class: "num" }, h)));
    head.appendChild(hr);
    t.appendChild(head);
    const body = el("tbody");
    for (const [k, label] of Object.entries(COND)) {
      const r = s[k], tr = el("tr");
      tr.appendChild(el("td", {}, label));
      for (const c of CATS) { const x = r.by_category[c]; tr.appendChild(el("td", { class: "num" }, x ? `${x.correct}/${x.total}` : "–")); }
      const o = r.by_category.overall;
      const td = el("td", { class: "num" }); td.appendChild(el("strong", {}, `${o.correct}/${o.total}`)); tr.appendChild(td);
      tr.appendChild(el("td", { class: "num" }, String(r.avg_tool_calls)));
      tr.appendChild(el("td", { class: "num" }, String(r.avg_seconds)));
      tr.appendChild(el("td", { class: "num" }, usd(r.cost_usd)));
      body.appendChild(tr);
    }
    t.appendChild(body);
    $("#eval-note").textContent =
      `Model ${D.evals.model}, run ${D.evals.run}. The raw-table misses are definition choices, not arithmetic: for example ` +
      `counting a team as new when its project was created rather than when it was first used. Both semantic setups scored ` +
      `31/31, so this question set cannot show what the written definitions add; harder questions would be needed.`;
  }

  function expectedText(e) {
    if (e.clarify) return "a clarifying question";
    const parts = [];
    if (e.label != null) parts.push(String(e.label));
    if (e.value != null) parts.push(String(+e.value.toFixed(4)));
    return parts.join(" · ");
  }

  function questionsList() {
    const cat = $("#q-cat").value, miss = $("#q-miss").checked;
    const host = $("#questions");
    host.replaceChildren();
    for (const q of D.evals.questions) {
      if (cat && q.category !== cat) continue;
      if (miss && Object.values(q.results).every((r) => r.correct)) continue;
      const d = el("details", { class: "q" });
      const s = el("summary");
      s.appendChild(el("span", { class: "qid" }, q.id));
      s.appendChild(el("span", { class: "qtext" }, q.question));
      const marks = el("span", { class: "marks" });
      for (const [k, label] of [["raw", "Raw"], ["semantic", "Semantic"], ["semantic_docs", "+ Defs"]]) {
        const ok = q.results[k]?.correct;
        marks.appendChild(el("span", { class: "res-badge " + (ok ? "ok" : "bad") }, `${label} ${ok ? "✓" : "✗"}`));
      }
      s.appendChild(marks);
      d.appendChild(s);
      const body = el("div", { class: "body" });
      const meta = el("p", { class: "meta" });
      meta.appendChild(document.createTextNode(`${CAT_LABEL[q.category]} · expected: ${expectedText(q.expected)}`));
      if (q.trap) meta.appendChild(document.createTextNode(` · trap: ${q.trap}`));
      body.appendChild(meta);
      const grid = el("div", { class: "answers" });
      for (const [k, label] of Object.entries(COND)) {
        const r = q.results[k] || {};
        const a = el("div", { class: "ans" });
        const h = el("h4");
        h.appendChild(document.createTextNode(label));
        h.appendChild(el("span", { class: "res-badge " + (r.correct ? "ok" : "bad") }, r.correct ? "correct ✓" : "missed ✗"));
        a.appendChild(h);
        if (r.error) a.appendChild(el("p", {}, "Error: " + r.error));
        if (r.clarify) a.appendChild(el("p", {}, "Asked: " + (r.clarifying_question || "")));
        else if (r.text) a.appendChild(el("p", {}, r.text));
        const facts = el("p", { class: "k" });
        facts.textContent = `${r.tool_calls ?? "–"} tool calls · ${r.seconds ?? "–"}s` + (r.metrics?.length ? ` · metrics: ${r.metrics.join(", ")}` : "");
        a.appendChild(facts);
        if (r.sql) a.appendChild(el("pre", {}, r.sql));
        grid.appendChild(a);
      }
      body.appendChild(grid);
      d.appendChild(body);
      host.appendChild(d);
    }
    if (!host.children.length) host.appendChild(el("p", { class: "note" }, "No questions match."));
  }

  // ---------- render ----------
  function render() {
    const org = state.org, m = state.month, pm = prevMonth(m), def = state.def;
    const acct = byOrg[org];
    const story = $("#story");
    if (acct.story) { story.hidden = false; story.textContent = "★ Planted story: " + acct.story; } else story.hidden = true;

    const usage = D.usage[org] || [];
    const u = usage.find((x) => x.m === m), up = usage.find((x) => x.m === pm);
    const b = ((D.bridge[org] || {})[def] || []).find((x) => x.m === m);
    const revs = D.revenue[org] || [];
    const r = revs.find((x) => x.m === m), rp = revs.find((x) => x.m === pm);

    const tiles = $("#tiles");
    tiles.replaceChildren();
    const now = u ? u.gb : 0, before = up ? up.gb : 0;
    tiles.appendChild(tile(`Usage, ${monthName(m)}`, gb(now) + " GB", `${sgb(now - before)} GB (${pct(before ? (now - before) / before : null)}) vs ${monthName(pm)}`));
    tiles.appendChild(tile("Active people", String(u ? u.users : 0), `${up ? up.users : 0} in ${monthName(pm)}`));
    tiles.appendChild(tile("Invoiced", usd(r ? r.invoiced : 0), rp ? `${usd(rp.invoiced)} in ${monthName(pm)}` : ""));
    tiles.appendChild(tile("Main driver", b ? b.driver : "–", b && b.driver !== "no clear change" ? `${sgb(b.driver_gb)} GB` : "", true));

    $("#bridge-sub").textContent = `Last month's usage, plus or minus each kind of team change, equals this month's. Team = ${def === "project" ? "each project" : "project lineage"}.`;
    bridgeChart($("#chart-bridge"), b, pm, m);
    effectsChart($("#chart-effects"), b);
    usageChart($("#chart-usage"), usage, m);
    teamTable((((D.teams[org] || {})[def] || {})[m]) || []);
    revenuePanel(r, rp);
    accountsTable();
  }

  function init(data) {
    D = data;
    for (const a of D.accounts) byOrg[a.org_id] = a;
    const sel = $("#f-account");
    const planted = D.accounts.filter((a) => a.story), others = D.accounts.filter((a) => !a.story);
    for (const [label, list] of [["Planted stories ★", planted], ["Other accounts", others]]) {
      const og = el("optgroup", { label });
      for (const a of list) og.appendChild(el("option", { value: a.org_id }, a.org_name + (a.story ? " ★" : "")));
      sel.appendChild(og);
    }
    state.org = (planted.find((a) => a.org_name === "Northwind Labs") || D.accounts[0]).org_id;
    sel.value = state.org;
    sel.addEventListener("change", () => { state.org = sel.value; render(); });

    const ms = $("#f-month");
    for (const m of D.months.slice(1).reverse()) ms.appendChild(el("option", { value: m }, monthName(m)));
    ms.value = state.month;
    ms.addEventListener("change", () => { state.month = ms.value; render(); });

    document.querySelectorAll(".seg button").forEach((btn) => btn.addEventListener("click", () => {
      state.def = btn.dataset.def;
      document.querySelectorAll(".seg button").forEach((x) => x.setAttribute("aria-checked", String(x === btn)));
      render();
    }));

    const lg = $("#legend-usage");
    for (const [name, v] of [["Human", "--series-1"], ["Automated (CI, API keys)", "--series-2"]]) {
      const s = el("span"); const i = el("i"); i.style.background = `var(${v})`; s.appendChild(i); s.appendChild(document.createTextNode(name)); lg.appendChild(s);
    }

    const qc = $("#q-cat");
    qc.appendChild(el("option", { value: "" }, "All"));
    for (const c of CATS) qc.appendChild(el("option", { value: c }, CAT_LABEL[c]));
    qc.addEventListener("change", questionsList);
    $("#q-miss").addEventListener("change", questionsList);

    evalSummary();
    questionsList();
    render();
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", render);
  }

  fetch("data.json").then((r) => r.json()).then(init).catch((e) => {
    document.querySelector("main").prepend(el("p", { class: "story" }, "Could not load data.json: " + e.message));
  });
})();
