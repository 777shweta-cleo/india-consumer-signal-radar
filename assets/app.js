(() => {
  "use strict";

  const params = new URLSearchParams(location.search);
  const DEMO = params.get("demo") === "1";
  const DATA_URL = DEMO ? "tests/fixture_summary.json" : "data/summary.json";

  const state = { summary: null, category: "all", agree: 0, search: "", openTerm: null };
  const charts = [];
  const $ = (id) => document.getElementById(id);

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => (typeof u === "string" && /^https?:\/\//i.test(u) ? u : null);
  const pct = (g) => (g === null || g === undefined ? "" : `${g >= 0 ? "+" : ""}${Math.round(g * 100)}%`);
  const fmtDate = (s) => {
    if (!s) return "–";
    const d = new Date(s + "T00:00:00");
    return isNaN(d) ? s : d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
  };

  const STATUS_TEXT = {
    rising: (g) => `▲ Rising ${pct(g)}`,
    new: () => "▲ New activity",
    falling: (g) => `▼ Falling ${pct(g)}`,
    steady: (g) => `Steady ${pct(g)}`,
    saturated: () => "High volume (capped)",
    building: () => "Building history",
    "low volume": () => "Too little data",
    quiet: () => "No activity",
    "no data": () => "No data",
  };
  const statusText = (src) => (src ? (STATUS_TEXT[src.status] || (() => src.status))(src.growth) : "—");
  const statusClass = (src) => (src ? src.status.replace(/\s+/g, "-") : "none");
  const pill = (src) => `<span class="pill ${statusClass(src)}">${esc(statusText(src))}</span>`;

  const SOURCE_NAMES = { google_trends: "Google search", reddit: "Reddit", youtube: "YouTube" };
  const sourceName = (key, src) => SOURCE_NAMES[key] || src?.label || key;
  const isImport = (key) => key.startsWith("qcomm:") || key.startsWith("social:");

  function sourceLabel(key, src) {
    const labels = state.summary.source_labels || {};
    if (isImport(key)) return { label: src.label || key, unit: src.unit || "imported CSV" };
    return labels[key] || { label: key, unit: "" };
  }

  function sparkline(series, w = 84, h = 26) {
    const pts = (series || []).filter((p) => p[1] !== null && p[1] !== undefined);
    if (pts.length < 2) return "";
    const vals = pts.map((p) => p[1]);
    const min = Math.min(...vals), max = Math.max(...vals);
    const span = max - min || 1;
    const step = w / (pts.length - 1);
    const d = pts.map((p, i) => `${i ? "L" : "M"}${(i * step).toFixed(1)},${(h - 2 - ((p[1] - min) / span) * (h - 4)).toFixed(1)}`).join(" ");
    return `<svg class="spark" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true"><path d="${d}" fill="none" stroke="#0f1f4b" stroke-width="1.5" stroke-linejoin="round"/></svg>`;
  }

  function bestImport(term) {
    const keys = Object.keys(term.sources).filter(isImport);
    if (!keys.length) return null;
    const rank = { rising: 5, new: 5, steady: 3, saturated: 3, falling: 2, building: 1 };
    keys.sort((a, b) => (rank[term.sources[b].status] || 0) - (rank[term.sources[a].status] || 0));
    return { key: keys[0], src: term.sources[keys[0]], count: keys.length };
  }

  // ---------- Render ----------
  function renderHeader(s) {
    $("latestDate").textContent = fmtDate(s.latest_snapshot);
    $("historyNote").textContent = s.snapshots
      ? `${s.snapshots} day${s.snapshots === 1 ? "" : "s"} of history`
      : "Waiting for the first daily run";
  }

  function renderHealth(s) {
    const cards = Object.entries(s.source_health).map(([key, h]) => {
      const cls = (h.status || "never").split(" ")[0];
      const last = h.last_success ? `Last success ${fmtDate(h.last_success)} · ${h.days_collected} day${h.days_collected === 1 ? "" : "s"} collected` : "No successful run yet";
      return `<div class="health-card"><h3><span class="dot ${esc(cls)}"></span>${esc(h.label)}</h3><p>${esc(h.message)}</p><p class="meta">${esc(last)}</p></div>`;
    });
    const imp = s.imports || {};
    [["qcomm", "Quick commerce (imported)"], ["social", "TikTok / Instagram (imported)"]].forEach(([k, label]) => {
      const i = imp[k] || { files: 0, rows: 0, problems: [] };
      const cls = i.problems && i.problems.length ? "partial" : i.rows ? "ok" : "skipped";
      const msg = i.rows
        ? `${i.rows} rows from ${i.files} file${i.files === 1 ? "" : "s"}. Latest ${fmtDate(i.latest_date)}.`
        : `No data yet. Add a CSV to data/imports/${k}/.`;
      const probs = i.problems && i.problems.length ? `<p class="meta">Problems: ${esc(i.problems.join("; "))}</p>` : "";
      cards.push(`<div class="health-card"><h3><span class="dot ${cls}"></span>${esc(label)}</h3><p>${esc(msg)}</p>${probs}</div>`);
    });
    $("health").innerHTML = cards.join("");
  }

  function filteredTerms() {
    const q = state.search.trim().toLowerCase();
    return state.summary.terms.filter((t) =>
      (state.category === "all" || t.category === state.category) &&
      t.rising_sources.length >= state.agree &&
      (!q || t.term.toLowerCase().includes(q)));
  }

  function newsCell(t) {
    const n = t.industry_news;
    if (!n || !n.articles_30d) return `<span class="pill none">—</span>`;
    const ahead = n.ahead_of_india_search ? ` <span class="pill ahead" title="Covered by industry news while Indian search interest is not rising">Ahead of India</span>` : "";
    return `<span class="news-count">${n.articles_30d}</span> <small>article${n.articles_30d === 1 ? "" : "s"}</small>${ahead}`;
  }

  const CHECKLIST = [
    "Open every link and confirm the number matches the source.",
    "Google Trends is relative interest (0-100), not search volume. Say \"interest\", not \"searches\".",
    "Note the date range and region of every figure (India, global, a single platform).",
    "For any survey or study: who ran it, who paid for it, sample size, country, year.",
    "Industry news is global coverage, often based on supplier interviews. It shows what the industry is promoting, not Indian demand.",
    "Reddit and YouTube skew urban and English-speaking. Don't generalise to all Indian consumers.",
    "Imported quick commerce figures: confirm they are aggregated, anonymised and cleared for publication.",
    "Attention is not sales. Don't write \"consumers are buying\" from these signals alone.",
  ];

  function renderRows() {
    const noData = !state.summary.terms.some((t) => Object.keys(t.sources).length || (t.industry_news && t.industry_news.articles_30d));
    const rows = noData ? [] : filteredTerms();
    document.querySelector(".table-wrap").hidden = noData;
    const cell = (src) => `<div class="cell">${pill(src)}${src ? sparkline(src.series) : ""}</div>`;
    $("signalRows").innerHTML = rows.map((t) => {
      const imp = bestImport(t);
      const impCell = imp ? `<div class="cell">${pill(imp.src)}${imp.count > 1 ? `<small>+${imp.count - 1}</small>` : ""}</div>` : `<span class="pill none">—</span>`;
      return `<tr tabindex="0" data-term="${esc(t.term)}">
        <td><span class="term-name">${esc(t.term)}</span><span class="term-cat">${esc(t.category)}</span></td>
        <td>${cell(t.sources.google_trends)}</td>
        <td>${cell(t.sources.reddit)}</td>
        <td>${cell(t.sources.youtube)}</td>
        <td>${impCell}</td>
        <td>${newsCell(t)}</td>
        <td class="num"><span class="agree">${t.rising_sources.length}</span> <small>of ${t.judged_sources}</small></td>
      </tr>`;
    }).join("");
    const empty = $("signalsEmpty");
    if (noData) {
      empty.hidden = false;
      empty.textContent = `No data collected yet. The first daily run fills this table with your ${state.summary.terms.length} watchlist terms. Until a source has about two weeks of history, its column shows 'Building history' rather than a guess.`;
    } else if (!rows.length) {
      empty.hidden = false;
      empty.textContent = "No terms match these filters.";
    } else {
      empty.hidden = true;
    }
  }

  function renderDiscovery(s) {
    const g = s.discovered.google || [];
    $("googleDisc").innerHTML = g.length ? g.slice(0, 15).map((e) => {
      const url = safeUrl(e.url);
      const name = url ? `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(e.term)}</a>` : esc(e.term);
      const strength = e.breakout ? "Breakout" : `+${e.max_value}%`;
      return `<li><span class="disc-term">${name}</span> <span class="pill rising">${esc(strength)}</span>
        <span class="disc-meta">${esc(e.category)} · from "${esc(e.seeds.join('", "'))}" · seen on ${e.days_seen} day${e.days_seen === 1 ? "" : "s"} · last ${esc(fmtDate(e.last_seen))}</span></li>`;
    }).join("") : `<li class="muted">Nothing yet. Google rising searches appear after a successful Google Trends run.</li>`;

    const r = s.discovered.reddit || [];
    $("redditDisc").innerHTML = r.length ? r.slice(0, 15).map((e) => {
      const ev = e.evidence.map((x) => safeUrl(x.url) ? `<li><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title)}</a></li>` : "").join("");
      return `<li><span class="disc-term">${esc(e.term)}</span> <span class="pill rising">${e.lift}× lift</span>
        <span class="disc-meta">${e.recent_posts} posts this week vs ${e.prior_posts} in the 3 weeks before · ${esc(e.subreddits.map((x) => "r/" + x).join(", "))}</span>
        <ul class="disc-ev">${ev}</ul></li>`;
    }).join("") : `<li class="muted">${esc(s.discovered.reddit_note || "No spikes this week.")}</li>`;
  }

  function renderMethod(s) {
    const t = s.thresholds, w = t.windows;
    const items = [
      ["Rising, steady, falling", `A source shows "Rising" when the recent average is at least ${Math.round(t.rising * 100)}% above the earlier average, and "Falling" when it is ${Math.abs(Math.round(t.falling * 100))}% or more below.`],
      ["Time windows", `Google: last ${w.google_trends.recent_days} days vs the ${w.google_trends.prior_days} before. Reddit and YouTube: last ${w.reddit.recent_days} days vs the ${w.reddit.prior_days} before. Imports: last ${w.import.recent_days} days vs the ${w.import.prior_days} before.`],
      ["Too little data", `Google reports zero interest on many days for small terms, so a jump from almost nothing looks like a huge percentage. Terms with zero interest on more than ${Math.round((t.sparse_zero_share || 0.4) * 100)}% of days, or very few Reddit or YouTube mentions, are marked "Too little data" and never counted as rising.`],
      ["Building history", "Reddit and YouTube are collected daily from the day the radar starts, so they need 1–2 weeks before they can be judged. Google Trends returns 3 months at once, so it can be judged from day one."],
      ["What each source measures", "Google: search interest in India (0–100, relative to each term's own peak). Reddit: posts in the watched subreddits mentioning the term. YouTube: short videos (under 4 min) published in the last 7 days in India-relevant results, capped at 50."],
      ["Agreement matters most", "One source rising can be noise, a single viral video or a news story. The same term rising on two or more independent sources is a much stronger signal worth writing about."],
      ["Industry news", "Headlines from NutraIngredients, FoodNavigator and Cosmetics Business that mention a watchlist term. Global and often supplier-led, so it is shown as context and never counted as a rising source. 'Ahead of India' marks terms with 2+ headlines in 30 days while Indian search interest is not rising."],
      ["Limits", "These are attention signals, not sales. Reddit skews urban and English-speaking. Google Trends is relative, not absolute volume. Always open the evidence before quoting a number."],
    ];
    $("methodology").innerHTML = items.map(([h, p]) => `<div><h3>${esc(h)}</h3><p>${esc(p)}</p></div>`).join("");
  }

  // ---------- Drawer ----------
  function openDrawer(termName) {
    const t = state.summary.terms.find((x) => x.term === termName);
    if (!t) return;
    state.openTerm = t;
    $("drawerCat").textContent = t.category;
    $("drawerTitle").textContent = t.term;
    $("drawerSummary").textContent = t.judged_sources
      ? `Rising on ${t.rising_sources.length} of ${t.judged_sources} source${t.judged_sources === 1 ? "" : "s"} with enough history.`
      : "No source has enough history to judge this term yet.";
    charts.splice(0).forEach((c) => c.destroy());

    const keys = Object.keys(t.sources);
    const body = keys.length ? keys.map((key, i) => {
      const src = t.sources[key];
      const lab = sourceLabel(key, src);
      const ev = (src.evidence || []).map((e) => {
        const url = safeUrl(e.url);
        const title = url ? `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(e.title)}</a>` : esc(e.title);
        return `<li>${title}${e.detail ? `<span class="detail">${esc(e.detail)}</span>` : ""}</li>`;
      }).join("");
      return `<div class="src-block">
        <div class="src-head"><h3>${esc(sourceName(key, src))}</h3>${pill(src)}</div>
        <p class="src-unit">${esc(lab.label)} · ${esc(lab.unit)}</p>
        <div class="chart-box"><canvas id="chart${i}" aria-label="${esc(lab.label)} over time" role="img"></canvas></div>
        ${ev ? `<ul class="evidence">${ev}</ul>` : ""}
      </div>`;
    }).join("") : `<p class="empty">No data for this term yet.</p>`;
    const news = t.industry_news;
    const newsBlock = news ? `<div class="src-block context">
        <div class="src-head"><h3>Industry news (global)</h3><span class="pill none">Context only</span></div>
        <p class="src-unit">Headlines from industry news sites in the last ${esc(state.summary.industry_news_window_days || 30)} days. Not counted in the score.</p>
        ${news.articles_30d ? `<ul class="evidence">${news.evidence.map((e) => {
          const url = safeUrl(e.url);
          return `<li>${url ? `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(e.title)}</a>` : esc(e.title)}<span class="detail">${esc(e.detail)}</span></li>`;
        }).join("")}</ul>` : `<p class="src-unit">No headlines mention this term in the last 30 days.</p>`}
        ${news.ahead_of_india_search ? `<p class="ahead-note">The industry is writing about this while Indian search interest is not rising. Worth watching, and a possible post angle: is India behind, or is this supplier hype?</p>` : ""}
      </div>` : "";
    const checklist = `<div class="src-block checklist"><h3>Before you quote any number</h3><ul>${CHECKLIST.map((c) => `<li>${esc(c)}</li>`).join("")}</ul></div>`;
    $("drawerBody").innerHTML = body + newsBlock + checklist;
    $("copyStatus").textContent = "";
    $("drawer").hidden = false;
    document.body.style.overflow = "hidden";
    $("drawer").querySelector(".icon-btn").focus();

    if (window.Chart) {
      keys.forEach((key, i) => {
        const src = t.sources[key];
        const canvas = document.getElementById(`chart${i}`);
        if (!canvas || !src.series || !src.series.length) return;
        charts.push(new Chart(canvas, {
          type: key === "reddit" ? "bar" : "line",
          data: {
            labels: src.series.map((p) => p[0]),
            datasets: [{ data: src.series.map((p) => p[1]), borderColor: "#0f1f4b", backgroundColor: key === "reddit" ? "#8da2d6" : "rgba(15,31,75,0.08)", fill: key !== "reddit", tension: 0.25, pointRadius: 0, borderWidth: 2, spanGaps: false }],
          },
          options: {
            responsive: true, maintainAspectRatio: false, animation: false,
            plugins: { legend: { display: false }, tooltip: { intersect: false, mode: "index" } },
            scales: { x: { ticks: { maxTicksLimit: 6, font: { size: 11 } }, grid: { display: false } }, y: { beginAtZero: true, ticks: { font: { size: 11 } } } },
          },
        }));
      });
    }
  }

  function closeDrawer() {
    $("drawer").hidden = true;
    document.body.style.overflow = "";
    charts.splice(0).forEach((c) => c.destroy());
    const row = state.openTerm && document.querySelector(`tr[data-term="${CSS.escape(state.openTerm.term)}"]`);
    if (row) row.focus();
  }

  function postNotes(t) {
    const s = state.summary;
    const lines = [`## ${t.term} (${t.category})`, "",
      `Data as of ${fmtDate(s.latest_snapshot)}. Rising on ${t.rising_sources.length} of ${t.judged_sources} sources with enough history.`, ""];
    Object.entries(t.sources).forEach(([key, src]) => {
      const lab = sourceLabel(key, src);
      lines.push(`- **${sourceName(key, src)}**: ${statusText(src)} (${lab.label}; ${lab.unit})`);
    });
    const ev = Object.entries(t.sources).flatMap(([key, src]) => (src.evidence || []).filter((e) => safeUrl(e.url)).map((e) => `- ${e.title}: ${e.url}`));
    if (ev.length) lines.push("", "Evidence to check before quoting:", ...ev);
    const news = t.industry_news;
    if (news && news.articles_30d) {
      lines.push("", `Industry news, global (context only, ${news.articles_30d} headline${news.articles_30d === 1 ? "" : "s"} in 30 days):`,
        ...news.evidence.filter((e) => safeUrl(e.url)).map((e) => `- ${e.title}: ${e.url}`));
      if (news.ahead_of_india_search) lines.push("Note: industry coverage is running ahead of Indian search interest.");
    }
    lines.push("", "Fact-check before publishing:", ...CHECKLIST.map((c) => `- [ ] ${c}`));
    if (DEMO) lines.unshift("[SYNTHETIC TEST DATA - DO NOT USE]", "");
    return lines.join("\n");
  }

  // ---------- Wire up ----------
  function bind() {
    $("categoryFilter").addEventListener("change", (e) => { state.category = e.target.value; renderRows(); });
    $("agreeFilter").addEventListener("change", (e) => { state.agree = Number(e.target.value); renderRows(); });
    $("searchBox").addEventListener("input", (e) => { state.search = e.target.value; renderRows(); });
    $("signalRows").addEventListener("click", (e) => { const tr = e.target.closest("tr[data-term]"); if (tr) openDrawer(tr.dataset.term); });
    $("signalRows").addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      const tr = e.target.closest("tr[data-term]");
      if (tr) { e.preventDefault(); openDrawer(tr.dataset.term); }
    });
    $("drawer").addEventListener("click", (e) => { if (e.target.closest("[data-close]")) closeDrawer(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("drawer").hidden) closeDrawer(); });
    $("copyNotes").addEventListener("click", async () => {
      if (!state.openTerm) return;
      const text = postNotes(state.openTerm);
      try {
        await navigator.clipboard.writeText(text);
        $("copyStatus").textContent = "Copied. Paste into your draft.";
      } catch {
        const ta = document.createElement("textarea");
        ta.value = text; document.body.appendChild(ta); ta.select();
        try { document.execCommand("copy"); $("copyStatus").textContent = "Copied."; } catch { $("copyStatus").textContent = "Copy failed. Select the text manually."; }
        ta.remove();
      }
    });
  }

  async function init() {
    if (DEMO) $("demoBanner").hidden = false;
    bind();
    try {
      const res = await fetch(DATA_URL, { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      state.summary = await res.json();
    } catch (err) {
      $("health").innerHTML = `<div class="health-card"><h3><span class="dot error"></span>Could not load data</h3><p>${esc(DATA_URL)}: ${esc(err.message)}</p></div>`;
      return;
    }
    const s = state.summary;
    const cats = [...new Set(s.terms.map((t) => t.category))];
    $("categoryFilter").insertAdjacentHTML("beforeend", cats.map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join(""));
    renderHeader(s);
    renderHealth(s);
    renderRows();
    renderDiscovery(s);
    renderMethod(s);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
