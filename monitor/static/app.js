const API = "";
let pnlChart = null;
let equityChart = null;
let edgeDecayChart = null;
let ws = null;

function edgeClass(pct) {
  if (pct >= 6) return "edge-high";
  if (pct >= 3) return "edge-mid";
  return "edge-low";
}

function fmtPnl(v) {
  const n = Number(v);
  const sign = n >= 0 ? "+" : "";
  return `${sign}£${n.toFixed(2)}`;
}

async function fetchJson(path) {
  const r = await fetch(API + path);
  return r.json();
}

function renderOverview(state, summary) {
  const pnl = state.daily_pnl ?? summary?.today?.net_pnl ?? 0;
  const winRate = state.win_rate ?? summary?.today?.win_rate ?? 0;
  const trades = summary?.today?.total_trades ?? 0;
  const exposure = state.total_exposure ?? 0;

  const pnlEl = document.getElementById("pnl-value");
  pnlEl.textContent = fmtPnl(pnl);
  pnlEl.className = "value " + (pnl >= 0 ? "positive" : "negative");

  document.getElementById("winrate-value").textContent =
    (winRate * 100).toFixed(1) + "%";
  document.getElementById("trades-value").textContent = trades;
  document.getElementById("exposure-value").textContent = "£" + exposure.toFixed(2);

  const mode = state.mode || "unknown";
  const modeBadge = document.getElementById("mode-badge");
  modeBadge.textContent = mode.toUpperCase();
  modeBadge.className = "badge " + (mode === "live" ? "live" : "paper");

  const health = state.health || {};
  const streamBadge = document.getElementById("stream-badge");
  const connected = health.stream_connected;
  streamBadge.textContent = "Stream: " + (connected ? "OK" : "DOWN");
  streamBadge.className = "badge " + (connected ? "ok" : "err");

  const gsBadge = document.getElementById("gs-badge");
  const gsSec = health.goalserve_seconds_since_success;
  if (gsSec != null) {
    gsBadge.textContent = "GS: " + gsSec.toFixed(0) + "s ago";
    gsBadge.className = "badge " + (gsSec < 10 ? "ok" : gsSec < 60 ? "warn" : "err");
  } else {
    gsBadge.textContent = "GS: —";
  }
}

function renderPositions(positions) {
  const el = document.getElementById("positions-list");
  if (!positions || positions.length === 0) {
    el.innerHTML = '<p class="empty">No open positions</p>';
    return;
  }
  el.innerHTML = positions.map(p => `
    <div class="match-card">
      <div class="match-title">${p.event_name || p.market_id}</div>
      <div class="match-meta">
        ${p.side} @ ${p.entry_odds?.toFixed(2)} → ${p.current_odds?.toFixed(2) || "—"}
        | Stake £${p.stake?.toFixed(2)} | ${p.hold_seconds}s
        | Unrealized ${fmtPnl(p.unrealized_pnl || 0)}
      </div>
    </div>
  `).join("");
}

function renderMatches(matches) {
  const el = document.getElementById("matches-list");
  if (!matches || matches.length === 0) {
    el.innerHTML = '<p class="empty">No live matches</p>';
    return;
  }
  el.innerHTML = matches.slice(0, 12).map(m => {
    const score = `${m.set_score?.join("-") || "?"} ${m.game_score?.join("-") || ""}`;
    const edge = m.edge_pct || 0;
    const rej = m.rejection ? ` | <span class="edge-low">blocked: ${m.rejection}</span>` : "";
    return `
      <div class="match-card">
        <div class="match-title">${m.tournament || "Match"} — ${m.p1} v ${m.p2}</div>
        <div class="match-meta">
          ${score} |
          Model ${m.model_odds?.toFixed(2) || "—"} |
          Book ${m.market_odds?.toFixed(2) || m.p1_book_odds?.toFixed(2) || "—"} |
          <span class="${edgeClass(edge)}">${edge.toFixed(1)}% edge</span>${rej}
        </div>
      </div>
    `;
  }).join("");
}

function renderTrades(trades) {
  const el = document.getElementById("trades-table");
  if (!trades || trades.length === 0) {
    el.innerHTML = '<p class="empty">No trades yet</p>';
    return;
  }
  const rows = trades.slice(0, 20).map(t => {
    const net = Number(t.net_profit);
    const cls = net >= 0 ? "positive" : "negative";
    return `<tr>
      <td>${(t.event_name || "").slice(0, 28)}</td>
      <td>${t.side}</td>
      <td>${Number(t.entry_odds).toFixed(2)} → ${Number(t.exit_odds).toFixed(2)}</td>
      <td class="${cls}">${fmtPnl(net)}</td>
      <td>${t.exit_reason}</td>
    </tr>`;
  }).join("");
  el.innerHTML = `<table><thead><tr>
    <th>Event</th><th>Side</th><th>Odds</th><th>Net</th><th>Exit</th>
  </tr></thead><tbody>${rows}</tbody></table>`;
}

function renderValidation(goLive) {
  const el = document.getElementById("validation-list");
  const criteria = goLive?.criteria || [];
  if (criteria.length === 0) {
    el.innerHTML = '<p class="empty">No validation data</p>';
    return;
  }
  el.innerHTML = criteria.map(c => `
    <div class="criteria-item ${c.passed ? "pass" : "fail"}">
      <span>${c.name}: ${c.current} / ${c.target}</span>
      <span class="status">${c.passed ? "PASS" : "FAIL"}</span>
    </div>
  `).join("");
}

function renderRejections(rejections) {
  const el = document.getElementById("rejections-list");
  const mf = rejections?.market_filter || {};
  const risk = rejections?.risk || {};
  const all = { ...mf };
  for (const [k, v] of Object.entries(risk)) {
    all["risk:" + k] = v;
  }
  const entries = Object.entries(all).sort((a, b) => b[1] - a[1]);
  if (entries.length === 0) {
    el.innerHTML = '<p class="empty">No rejection data — start bot for live stats</p>';
    return;
  }
  el.innerHTML = entries.map(([k, v]) => `
    <div class="rejection-bar"><span>${k}</span><span>${v}</span></div>
  `).join("");
}

function renderPnlChart(series) {
  const ctx = document.getElementById("pnl-chart");
  if (!series || series.length === 0) return;

  const labels = series.map(s => s.day);
  const data = series.map(s => s.net_pnl);

  if (pnlChart) pnlChart.destroy();
  pnlChart = new Chart(ctx, {
    type: "bar",
    data: {
      labels,
      datasets: [{
        label: "Daily Net P&L (£)",
        data,
        backgroundColor: data.map(v => v >= 0 ? "#3d9a5f" : "#c45c5c"),
      }],
    },
    options: {
      responsive: true,
      plugins: { legend: { display: false } },
      scales: {
        x: { ticks: { color: "#8b919a" }, grid: { color: "#2a2f38" } },
        y: { ticks: { color: "#8b919a" }, grid: { color: "#2a2f38" } },
      },
    },
  });
}

function renderEquityChart(equity) {
  const ctx = document.getElementById("equity-chart");
  if (!equity || equity.length === 0) return;

  const labels = equity.map((e, i) => e.timestamp?.slice(11, 16) || `#${i + 1}`);
  const data = equity.map(e => e.cumulative_pnl);

  if (equityChart) equityChart.destroy();
  equityChart = new Chart(ctx, {
    type: "line",
    data: {
      labels,
      datasets: [{
        label: "Cumulative P&L (£)",
        data,
        borderColor: "#4a9fd4",
        backgroundColor: "rgba(74, 159, 212, 0.1)",
        fill: true,
        tension: 0.2,
      }],
    },
    options: {
      responsive: true,
      plugins: { legend: { display: false } },
      scales: {
        x: { ticks: { color: "#8b919a", maxTicksLimit: 12 }, grid: { color: "#2a2f38" } },
        y: { ticks: { color: "#8b919a" }, grid: { color: "#2a2f38" } },
      },
    },
  });
}

function renderEdgeDecay(data) {
  const ctx = document.getElementById("edge-decay-chart");
  const caption = document.getElementById("edge-decay-caption");
  if (!data || !data.decay || data.decay.length === 0) return;

  const labels = data.decay.map(d => `${d.horizon_seconds}s`);
  const values = data.decay.map(d => d.pct_still_above_2);

  if (edgeDecayChart) edgeDecayChart.destroy();
  edgeDecayChart = new Chart(ctx, {
    type: "line",
    data: {
      labels,
      datasets: [{
        label: "% still above 2% edge",
        data: values,
        borderColor: "#d4a04a",
        backgroundColor: "rgba(212, 160, 74, 0.1)",
        fill: true,
        tension: 0.2,
      }],
    },
    options: {
      responsive: true,
      plugins: { legend: { display: false } },
      scales: {
        x: { ticks: { color: "#8b919a" }, grid: { color: "#2a2f38" } },
        y: {
          ticks: { color: "#8b919a", callback: v => v + "%" },
          grid: { color: "#2a2f38" },
          min: 0,
          max: 100,
        },
      },
    },
  });

  caption.textContent = `${data.edge_events || 0} edge events across ${data.matches || 0} matches`;
}

function renderAlerts(alerts) {
  const el = document.getElementById("alerts-list");
  if (!alerts || alerts.length === 0) {
    el.innerHTML = '<p class="empty">No alerts</p>';
    return;
  }
  el.innerHTML = alerts.slice().reverse().map(a => {
    const level = a.level || "info";
    const ts = (a.timestamp || "").slice(11, 19);
    return `
      <div class="alert-item alert-${level}">
        <span class="alert-time">${ts}</span>
        <span class="alert-source">${a.source || "bot"}</span>
        <span class="alert-msg">${a.message}</span>
      </div>
    `;
  }).join("");
}

function renderSlippage(data) {
  const el = document.getElementById("slippage-stats");
  const stats = data?.stats || {};
  if (!stats.total_trades) {
    el.innerHTML = '<p class="empty">No slippage data</p>';
    return;
  }
  const recent = (data.recent || []).map(t => `
    <div class="match-card">
      <div class="match-title">${(t.event_name || "").slice(0, 32)}</div>
      <div class="match-meta">
        ${t.side} signal ${Number(t.signal_price || 0).toFixed(2)} → fill ${Number(t.fill_price || 0).toFixed(2)}
        | ${t.slippage_ticks || 0} ticks
      </div>
    </div>
  `).join("");

  el.innerHTML = `
    <div class="stats-row">
      <div class="stat"><div class="label">Avg Slippage</div><div class="value">${stats.avg_slippage_ticks} ticks</div></div>
      <div class="stat"><div class="label">Max Slippage</div><div class="value">${stats.max_slippage_ticks} ticks</div></div>
      <div class="stat"><div class="label">With Slippage</div><div class="value">${stats.trades_with_slippage}/${stats.total_trades}</div></div>
    </div>
    ${recent || '<p class="empty">No recent slippage events</p>'}
  `;
}

async function refreshStatic() {
  const [summary, trades, validation, pnlChartData, edgeDecay, alerts, slippage] = await Promise.all([
    fetchJson("/api/summary/daily"),
    fetchJson("/api/trades?limit=20"),
    fetchJson("/api/validation"),
    fetchJson("/api/pnl/chart?days=30"),
    fetchJson("/api/edge-decay"),
    fetchJson("/api/alerts?limit=15"),
    fetchJson("/api/slippage"),
  ]);

  renderTrades(trades.trades);
  renderValidation(validation.go_live);
  renderPnlChart(pnlChartData.series);
  renderEquityChart(pnlChartData.equity);
  renderEdgeDecay(edgeDecay);
  renderAlerts(alerts.alerts);
  renderSlippage(slippage);
  return { summary, validation };
}

function applyBotState(state, summary) {
  if (!state || !state.timestamp) return;
  renderOverview(state, summary);
  renderPositions(state.open_positions);
  renderMatches(state.active_matches);
  renderRejections(state.rejections);
  if (state.recent_alerts) {
    renderAlerts(state.recent_alerts);
  }
}

function connectWebSocket() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  ws = new WebSocket(`${proto}//${location.host}/ws`);
  let summary = null;

  refreshStatic().then(s => { summary = s.summary; });

  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === "snapshot" && msg.bot_state) {
      applyBotState(msg.bot_state, summary);
    }
  };

  ws.onclose = () => setTimeout(connectWebSocket, 3000);
}

connectWebSocket();
setInterval(refreshStatic, 10000);
