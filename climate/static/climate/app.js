/* UK Climate Explorer frontend.
   Everything on the page comes from this project's own REST API. */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const els = {
    region: $("region"), parameter: $("parameter"), period: $("period"), compare: $("compare"),
    status: $("status"), title: $("series-title"), stripes: $("stripes"),
    stripesStart: $("stripes-start"), stripesEnd: $("stripes-end"), legend: $("stripes-legend"),
    stripeNote: $("stripe-note"), stats: $("stats"), chart: $("chart"), download: $("download"),
    year: $("year"), yearTable: document.querySelector("#year-table tbody"),
    chatLog: $("chat-log"), chatForm: $("chat-form"), chatInput: $("chat-input"),
    chatMode: $("chat-mode"), suggestions: $("suggestions"), freshness: $("freshness"),
  };

  // Colour ramps for the stripes, from "low" to "high".
  const RAMPS = {
    temperature: ["#08306b", "#2171b5", "#6baed6", "#c6dbef", "#fee0d2", "#fc9272", "#de2d26", "#67000d"],
    rain: ["#8c510a", "#bf812d", "#dfc27d", "#f6e8c3", "#c7eae5", "#80cdc1", "#35978f", "#01665e"],
    sun: ["#3f4a54", "#66717a", "#97a0a6", "#c9ced1", "#f3e3a3", "#f1c94b", "#e0a21b", "#b86f00"],
  };
  const RAMP_FOR = {
    Tmax: { ramp: "temperature", low: "Cooler", high: "Warmer" },
    Tmin: { ramp: "temperature", low: "Cooler", high: "Warmer" },
    Tmean: { ramp: "temperature", low: "Cooler", high: "Warmer" },
    Rainfall: { ramp: "rain", low: "Drier", high: "Wetter" },
    Raindays1mm: { ramp: "rain", low: "Fewer rain days", high: "More rain days" },
    Sunshine: { ramp: "sun", low: "Duller", high: "Sunnier" },
    AirFrost: { ramp: "temperature", low: "More frost", high: "Less frost", reverse: true },
  };
  const PERIOD_ORDER = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec",
                        "win", "spr", "sum", "aut", "ann"];

  const state = { parameters: {}, regions: {}, series: null, chart: null, chatMode: "basic" };

  // ------------------------------------------------------------ helpers
  async function api(path, options) {
    const response = await fetch(path, options);
    if (!response.ok) {
      let detail = "";
      try { detail = JSON.stringify(await response.json()); } catch (_) { /* not JSON */ }
      throw new Error(`Request to ${path} failed (${response.status}) ${detail}`);
    }
    return response.json();
  }

  function cssVar(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  function format(value, unit, decimals) {
    if (value === null || value === undefined) return "–";
    const d = decimals ?? (Math.abs(value) >= 100 ? 0 : 1);
    const number = value.toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d });
    return unit === "°C" ? `${number}°C` : `${number} ${unit}`;
  }

  function signed(value, unit, decimals) {
    if (value === null || value === undefined) return "–";
    const sign = value > 0 ? "+" : value < 0 ? "−" : "±";
    return sign + format(Math.abs(value), unit, decimals);
  }

  function hexToRgb(hex) {
    const n = parseInt(hex.slice(1), 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }

  function rampColour(colours, t) {
    // t in [0, 1]
    const x = Math.min(Math.max(t, 0), 1) * (colours.length - 1);
    const i = Math.min(Math.floor(x), colours.length - 2);
    const f = x - i;
    const a = hexToRgb(colours[i]), b = hexToRgb(colours[i + 1]);
    const mix = a.map((v, k) => Math.round(v + (b[k] - v) * f));
    return `rgb(${mix.join(",")})`;
  }

  function rollingMean(points, window) {
    return points.map((p, i) => {
      const slice = points.slice(Math.max(0, i - window + 1), i + 1).filter((q) => q.value !== null);
      if (slice.length < Math.ceil(window * 0.7)) return null;
      return slice.reduce((s, q) => s + q.value, 0) / slice.length;
    });
  }

  function setStatus(message) {
    els.status.hidden = !message;
    els.status.textContent = message || "";
  }

  function regionLabel(slug) { return state.regions[slug] || slug; }

  // ---------------------------------------------------------- URL state
  function readUrl() {
    const q = new URLSearchParams(location.search);
    for (const key of ["region", "parameter", "period", "compare"]) {
      const v = q.get(key);
      if (v && [...els[key].options].some((o) => o.value === v)) els[key].value = v;
    }
  }

  function writeUrl() {
    const q = new URLSearchParams();
    for (const key of ["region", "parameter", "period", "compare"]) if (els[key].value) q.set(key, els[key].value);
    history.replaceState(null, "", `?${q}`);
  }

  // ------------------------------------------------------------ stripes
  function drawStripes(points, parameterCode, unit) {
    const svg = els.stripes;
    svg.innerHTML = "";
    const valid = points.filter((p) => p.value !== null);
    if (!valid.length) return;

    const config = RAMP_FOR[parameterCode] || RAMP_FOR.Tmean;
    let colours = RAMPS[config.ramp];
    if (config.reverse) colours = [...colours].reverse();

    const mean = valid.reduce((s, p) => s + p.value, 0) / valid.length;
    const spread = Math.max(...valid.map((p) => Math.abs(p.value - mean))) || 1;

    svg.setAttribute("viewBox", `0 0 ${valid.length} 1`);
    const ns = "http://www.w3.org/2000/svg";
    valid.forEach((p, i) => {
      const rect = document.createElementNS(ns, "rect");
      rect.setAttribute("x", i);
      rect.setAttribute("y", 0);
      rect.setAttribute("width", 1.02); // tiny overlap hides hairline gaps
      rect.setAttribute("height", 1);
      const t = 0.5 + (p.value - mean) / (2 * spread);
      rect.setAttribute("fill", rampColour(colours, t));
      rect.dataset.year = p.year;
      rect.dataset.value = p.value;
      const title = document.createElementNS(ns, "title");
      title.textContent = `${p.year}: ${format(p.value, unit, 2)}`;
      rect.appendChild(title);
      svg.appendChild(rect);
    });

    els.stripesStart.textContent = valid[0].year;
    els.stripesEnd.textContent = valid[valid.length - 1].year;
    const gradient = colours.map((c, i) => `${c} ${(i / (colours.length - 1)) * 100}%`).join(", ");
    els.legend.innerHTML = "";
    const low = document.createElement("span"); low.textContent = config.low;
    const ramp = document.createElement("span"); ramp.className = "ramp";
    ramp.style.background = `linear-gradient(to right, ${gradient})`;
    const high = document.createElement("span"); high.textContent = config.high;
    els.legend.append(low, ramp, high);

    const show = (target) => {
      if (!(target instanceof SVGRectElement)) return;
      svg.querySelectorAll("rect.active").forEach((r) => r.classList.remove("active"));
      target.classList.add("active");
      const value = Number(target.dataset.value);
      els.stripeNote.textContent =
        `${target.dataset.year}: ${format(value, unit, 2)} (${signed(value - mean, unit, 2)} compared with the ${valid[0].year}–${valid[valid.length - 1].year} average)`;
    };
    svg.onmousemove = (e) => show(e.target);
    svg.onclick = (e) => {
      show(e.target);
      if (e.target.dataset && e.target.dataset.year) {
        els.year.value = e.target.dataset.year;
        loadYear();
      }
    };
  }

  // -------------------------------------------------------------- stats
  function drawStats(stats, unit) {
    els.stats.innerHTML = "";
    if (!stats || !stats.count) {
      els.stats.innerHTML = "<div><dt>No data</dt><dd>–</dd></div>";
      return;
    }
    const items = [
      ["Long-term average", format(stats.mean, unit), `${stats.first_year}–${stats.last_year}`],
      ["Highest", format(stats.highest.value, unit), `in ${stats.highest.year}`],
      ["Lowest", format(stats.lowest.value, unit), `in ${stats.lowest.year}`],
      ["Trend per decade", signed(stats.trend_per_decade, unit, 2), "straight-line fit"],
    ];
    if (stats.recent_vs_baseline !== undefined) {
      items.push(["Last 10 years vs 1961–1990", signed(stats.recent_vs_baseline, unit, 2),
                  `${format(stats.recent_10yr_mean, unit)} vs ${format(stats.baseline_1961_1990_mean, unit)}`]);
    }
    for (const [label, value, detail] of items) {
      const wrap = document.createElement("div");
      const dt = document.createElement("dt"); dt.textContent = label;
      const dd = document.createElement("dd"); dd.textContent = value;
      const small = document.createElement("small"); small.textContent = detail;
      dd.appendChild(small);
      wrap.append(dt, dd);
      els.stats.appendChild(wrap);
    }
  }

  // -------------------------------------------------------------- chart
  function drawChart(seriesResponse) {
    const unit = seriesResponse.parameter.unit;
    const years = [...new Set(seriesResponse.series.flatMap((s) => s.points.map((p) => p.year)))].sort((a, b) => a - b);
    const palette = [cssVar("--accent"), cssVar("--compare")];
    const datasets = [];
    seriesResponse.series.forEach((s, i) => {
      const byYear = new Map(s.points.map((p) => [p.year, p.value]));
      const aligned = years.map((y) => ({ year: y, value: byYear.has(y) ? byYear.get(y) : null }));
      const colour = palette[i % palette.length];
      datasets.push({
        label: `${s.region.name}: each year`, data: aligned.map((p) => p.value),
        borderColor: colour, backgroundColor: colour, borderWidth: 1, pointRadius: 0,
        pointHoverRadius: 3, spanGaps: false, tension: 0,
      });
      datasets.push({
        label: `${s.region.name}: 10-year average`, data: rollingMean(aligned, 10),
        borderColor: colour, borderWidth: 3, pointRadius: 0, pointHoverRadius: 0,
        borderDash: i === 0 ? [] : [6, 4], tension: 0.25,
      });
    });

    const ink = cssVar("--muted"), grid = cssVar("--rule");
    const config = {
      type: "line",
      data: { labels: years, datasets },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        interaction: { mode: "index", intersect: false },
        scales: {
          x: { ticks: { color: ink, maxTicksLimit: 12 }, grid: { display: false } },
          y: { ticks: { color: ink, callback: (v) => format(v, unit) }, grid: { color: grid } },
        },
        plugins: {
          legend: { labels: { color: ink, boxWidth: 18 } },
          tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${format(c.parsed.y, unit, 2)}` } },
        },
      },
    };
    if (state.chart) state.chart.destroy();
    state.chart = new Chart(els.chart, config);
  }

  // ---------------------------------------------------------- year table
  function fillYearOptions(points) {
    const years = points.map((p) => p.year).reverse();
    const previous = els.year.value;
    els.year.innerHTML = years.map((y) => `<option value="${y}">${y}</option>`).join("");
    els.year.value = years.includes(Number(previous)) ? previous : years[0];
  }

  async function loadYear() {
    const region = els.region.value, parameter = els.parameter.value, year = els.year.value;
    if (!year) return;
    const data = await api(`/api/records/?region=${region}&parameter=${parameter}&year=${year}&page_size=50`);
    const unit = state.parameters[parameter].unit;
    const rows = [...data.results].sort((a, b) => PERIOD_ORDER.indexOf(a.period) - PERIOD_ORDER.indexOf(b.period));
    const monthly = rows.filter((r) => PERIOD_ORDER.indexOf(r.period) < 12 && r.value !== null);
    const max = Math.max(...monthly.map((r) => Math.abs(r.value)), 1);
    const labels = Object.fromEntries([...els.period.options].map((o) => [o.value, o.textContent]));

    els.yearTable.innerHTML = "";
    rows.forEach((r) => {
      const tr = document.createElement("tr");
      if (r.period === "win") tr.className = "group-start";
      const name = document.createElement("td"); name.textContent = labels[r.period] || r.period;
      const value = document.createElement("td"); value.className = "num";
      value.textContent = r.value === null ? "not yet published" : format(r.value, unit, 1);
      if (r.value === null) value.classList.add("missing");
      const barCell = document.createElement("td"); barCell.className = "bar-cell";
      if (PERIOD_ORDER.indexOf(r.period) < 12 && r.value !== null) {
        const bar = document.createElement("div"); bar.className = "bar";
        bar.style.width = `${(Math.abs(r.value) / max) * 100}%`;
        barCell.appendChild(bar);
      }
      tr.append(name, value, barCell);
      els.yearTable.appendChild(tr);
    });
  }

  // ------------------------------------------------------------- main view
  async function refresh() {
    writeUrl();
    const region = els.region.value, parameter = els.parameter.value, period = els.period.value;
    const compare = els.compare.value && els.compare.value !== region ? els.compare.value : "";
    const regionsParam = compare ? `${region},${compare}` : region;
    const param = state.parameters[parameter];
    const periodLabel = els.period.options[els.period.selectedIndex].textContent.split(" (")[0];
    const where = region === "UK" || region === "Midlands" ? `the ${regionLabel(region)}` : regionLabel(region);
    els.title.textContent = `${periodLabel} ${param.name.toLowerCase()} in ${where} (${param.unit})`;

    try {
      const [series, stats] = await Promise.all([
        api(`/api/series/?region=${regionsParam}&parameter=${parameter}&period=${period}`),
        api(`/api/stats/?region=${region}&parameter=${parameter}&period=${period}`),
      ]);
      state.series = series;
      const main = series.series[0];
      drawStripes(main.points, parameter, param.unit);
      drawStats(stats.stats, param.unit);
      drawChart(series);
      fillYearOptions(main.points.filter((p) => p.value !== null).length ? main.points : []);
      await loadYear();
    } catch (error) {
      setStatus(`Could not load the data: ${error.message}`);
    }
  }

  function downloadCsv() {
    if (!state.series) return;
    const unit = state.series.parameter.unit;
    const lines = [["region", "parameter", "period", "year", `value_${unit}`].join(",")];
    for (const s of state.series.series) {
      for (const p of s.points) {
        lines.push([s.region.slug, state.series.parameter.code, state.series.period.code, p.year,
                    p.value ?? ""].join(","));
      }
    }
    const blob = new Blob([lines.join("\n")], { type: "text/csv" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `${els.region.value}_${els.parameter.value}_${els.period.value}.csv`;
    link.click();
    URL.revokeObjectURL(link.href);
  }

  // ------------------------------------------------------------------ chat
  function addMessage(text, who, pending) {
    const div = document.createElement("div");
    div.className = `msg ${who}${pending ? " pending" : ""}`;
    div.textContent = text;
    els.chatLog.appendChild(div);
    els.chatLog.scrollTop = els.chatLog.scrollHeight;
    return div;
  }

  async function ask(question) {
    if (!question.trim()) return;
    addMessage(question, "user");
    const pending = addMessage("Looking that up…", "bot", true);
    els.chatInput.value = "";
    try {
      const token = document.querySelector('meta[name="csrf-token"]').content;
      const data = await api("/api/chat/", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": token },
        body: JSON.stringify({ question }),
      });
      pending.textContent = data.answer;
      pending.classList.remove("pending");
    } catch (error) {
      pending.textContent = error.message.includes("429")
        ? "Too many questions in a short time. Wait a minute and ask again."
        : "The question could not be answered right now. Check your connection and try again.";
      pending.classList.remove("pending");
    }
  }

  // ------------------------------------------------------------------ start
  async function waitForData() {
    const health = await api("/api/health/");
    state.chatMode = health.chat_mode;
    els.chatMode.textContent = health.chat_mode === "llm"
      ? "Answers are written by an AI model using only the figures in this database."
      : "Answers are built directly from the figures in this database.";
    if (health.source_last_updated) {
      els.freshness.textContent = `Met Office files last updated ${health.source_last_updated}.`;
    }
    if (!health.data_loaded) {
      setStatus("The climate data is still being downloaded from the Met Office. This page will update by itself in a moment.");
      await new Promise((resolve) => setTimeout(resolve, 8000));
      return waitForData();
    }
    setStatus("");
  }

  async function init() {
    try {
      const [regions, parameters] = await Promise.all([api("/api/regions/"), api("/api/parameters/")]);
      regions.forEach((r) => { state.regions[r.slug] = r.name; });
      parameters.forEach((p) => { state.parameters[p.code] = p; });
      els.region.innerHTML = regions.map((r) => `<option value="${r.slug}">${r.name}</option>`).join("");
      els.compare.innerHTML += regions.map((r) => `<option value="${r.slug}">${r.name}</option>`).join("");
      els.parameter.innerHTML = parameters.map((p) => `<option value="${p.code}">${p.name} (${p.unit})</option>`).join("");
      els.parameter.value = "Tmean";
      readUrl();
      await waitForData();
      await refresh();
    } catch (error) {
      setStatus(`Could not start the app: ${error.message}`);
    }

    for (const key of ["region", "parameter", "period", "compare"]) els[key].addEventListener("change", refresh);
    els.year.addEventListener("change", loadYear);
    els.download.addEventListener("click", downloadCsv);
    els.chatForm.addEventListener("submit", (e) => { e.preventDefault(); ask(els.chatInput.value); });
    els.suggestions.addEventListener("click", (e) => {
      if (e.target.tagName === "BUTTON") ask(e.target.textContent);
    });
    document.getElementById("controls").addEventListener("submit", (e) => e.preventDefault());
  }

  init();
})();
