const API = "";
let pnlChart = null;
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

async function refreshStatic() {
  const [summary, trades, validation, pnlChartData] = await Promise.all([
    fetchJson("/api/summary/daily"),
    fetchJson("/api/trades?limit=20"),
    fetchJson("/api/validation"),
    fetchJson("/api/pnl/chart?days=30"),
  ]);

  renderTrades(trades.trades);
  renderValidation(validation.go_live);
  renderPnlChart(pnlChartData.series);
  return { summary, validation };
}

function applyBotState(state, summary) {
  if (!state || !state.timestamp) return;
  renderOverview(state, summary);
  renderPositions(state.open_positions);
  renderMatches(state.active_matches);
  renderRejections(state.rejections);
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
