const state = {
  connId: null,
  connections: [],
  activeTab: "overview",
  selectedTraceId: null,
  overview: null,
  traces: [],
  stats: [],
  recommendations: [],
  benchmarks: [],
};

async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.error || `HTTP ${res.status}`);
  }
  return data;
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 3800);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function severityPill(sev) {
  const map = {
    CRITICAL: "pill-red",
    HIGH: "pill-amber",
    MEDIUM: "pill-blue",
    LOW: "pill-green",
  };
  return `<span class="pill ${map[sev] || "pill-blue"}">${escapeHtml(sev)}</span>`;
}

async function init() {
  bindNavigation();
  bindActions();
  await loadConnections();
  await refreshAll();
}

function bindNavigation() {
  const titles = {
    overview: ["Обзор производительности", "Ключевые метрики, топ запросов и состояние таблиц"],
    traces: ["Трассировка планов (auto_explain)", "Дерево выполнения запросов, узкие места и буферы I/O"],
    stats: ["Агрегированный профиль (pg_stat_statements)", "Сводная статистика вызовов, длительности и Cache Hit Ratio"],
    recommendations: ["Автоматические рекомендации", "Диагностика антипаттернов и верификация ускорения"],
    benchmarks: ["Бенчмарки оптимизации (До / После)", "Замеры времени выполнения и стоимости Cost после применения индексов"],
    connections: ["Управление подключениями", "Целевые инстансы PostgreSQL (пароли шифруются AES/Fernet)"],
  };

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tab = btn.dataset.tab;
      state.activeTab = tab;
      document.querySelectorAll(".nav-item").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      document.getElementById(`tab-${tab}`).classList.add("active");
      document.getElementById("pageTitle").textContent = titles[tab][0];
      document.getElementById("pageSubtitle").textContent = titles[tab][1];
    });
  });
}

function bindActions() {
  document.getElementById("connSelect").addEventListener("change", async (e) => {
    state.connId = e.target.value;
    state.selectedTraceId = null;
    await refreshAll();
  });

  document.getElementById("btnSync").addEventListener("click", async () => {
    if (!state.connId) return;
    setStatus("Сбор метрик и логов...");
    try {
      const res = await api(`/api/v1/connections/${state.connId}/sync`, { method: "POST" });
      showToast(
        `Синхронизация: ${res.collected_stat_queries} шаблонов, ${res.new_traces_parsed} новых трассировок`
      );
      await refreshAll();
      setStatus("Синхронизировано");
    } catch (e) {
      setStatus("Ошибка");
      showToast(e.message);
    }
  });

  document.getElementById("btnDemoWorkload").addEventListener("click", async () => {
    if (!state.connId) return;
    setStatus("Выполнение тестовой нагрузки...");
    try {
      const res = await api(`/api/v1/connections/${state.connId}/demo-workload`, {
        method: "POST",
      });
      showToast(
        `Выполнено сценариев: ${res.executed_scenarios.length}. Новых трассировок: ${res.sync.new_traces_parsed}`
      );
      await refreshAll();
      setStatus("Нагрузка завершена");
    } catch (e) {
      setStatus("Ошибка");
      showToast(e.message);
    }
  });

  const modal = document.getElementById("connModal");
  document.getElementById("closeModalBtn").addEventListener("click", () => modal.classList.add("hidden"));
  document.getElementById("cancelModalBtn").addEventListener("click", () => modal.classList.add("hidden"));
  document.getElementById("newConnForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const payload = Object.fromEntries(fd.entries());
    payload.port = Number(payload.port || 5432);
    try {
      await api("/api/v1/connections", { method: "POST", body: JSON.stringify(payload) });
      modal.classList.add("hidden");
      e.target.reset();
      await loadConnections();
      state.connId = payload.conn_id;
      document.getElementById("connSelect").value = state.connId;
      await refreshAll();
      showToast("Подключение добавлено");
    } catch (err) {
      showToast(err.message);
    }
  });
}

function setStatus(txt) {
  document.getElementById("syncStatus").textContent = txt;
}

async function loadConnections() {
  const data = await api("/api/v1/connections");
  state.connections = data.items || [];
  const select = document.getElementById("connSelect");
  select.innerHTML = state.connections
    .map((c) => `<option value="${escapeHtml(c.conn_id)}">${escapeHtml(c.name)}</option>`)
    .join("");
  if (!state.connId && state.connections.length > 0) {
    state.connId = state.connections[0].conn_id;
  }
  if (state.connId) select.value = state.connId;
  renderConnections();
}

async function refreshAll() {
  if (!state.connId) return;
  const [ov, tr, st, rec, bm] = await Promise.all([
    api(`/api/v1/connections/${state.connId}/overview`),
    api(`/api/v1/connections/${state.connId}/traces`),
    api(`/api/v1/connections/${state.connId}/stats`),
    api(`/api/v1/connections/${state.connId}/recommendations`),
    api(`/api/v1/connections/${state.connId}/benchmarks`),
  ]);

  state.overview = ov;
  state.traces = tr.items || [];
  state.stats = st.items || [];
  state.recommendations = rec.items || [];
  state.benchmarks = bm.items || [];

  document.getElementById("navTraceCount").textContent = state.traces.length;
  const activeRecs = state.recommendations.filter((r) => r.status === "NEW").length;
  document.getElementById("navRecCount").textContent = activeRecs;

  renderOverview();
  await renderTraces();
  renderStats();
  renderRecommendations();
  renderBenchmarks();
  renderConnections();
}

function renderOverview() {
  const el = document.getElementById("tab-overview");
  const ov = state.overview;
  if (!ov) return;
  const k = ov.kpis;
  const activeRecs = state.recommendations.filter((r) => r.status === "NEW").length;

  const topRows = (ov.top_queries || [])
    .map(
      (q) => `
      <tr>
        <td><div class="sql-inline" title="${escapeHtml(q.normalized_query)}">${escapeHtml(q.normalized_query)}</div></td>
        <td><code>${q.calls}</code></td>
        <td><code>${Number(q.mean_exec_time_ms).toFixed(2)} ms</code></td>
        <td><code>${Number(q.total_exec_time_ms).toFixed(1)} ms</code></td>
      </tr>`
    )
    .join("");

  const tblRows = (ov.tables || [])
    .map((t) => {
      const mb = (Number(t.table_bytes) / (1024 * 1024)).toFixed(2);
      return `
      <tr>
        <td><code>${escapeHtml(t.table_name)}</code></td>
        <td>${Number(t.live_tuples).toLocaleString()}</td>
        <td>${t.seq_scan}</td>
        <td>${t.idx_scan}</td>
        <td>${mb} MB</td>
      </tr>`;
    })
    .join("");

  el.innerHTML = `
    <div class="kpi-grid">
      <div class="card">
        <div class="kpi-label">Трассировки auto_explain</div>
        <div class="kpi-value">${k.trace_count}</div>
        <div class="kpi-sub">Макс. время: ${k.max_duration_ms} мс</div>
      </div>
      <div class="card">
        <div class="kpi-label">Среднее время медл. запроса</div>
        <div class="kpi-value">${k.avg_duration_ms} ms</div>
        <div class="kpi-sub">Шаблонов в pg_stat_statements: ${k.tracked_templates}</div>
      </div>
      <div class="card">
        <div class="kpi-label">Активные рекомендации</div>
        <div class="kpi-value" style="color: #fbbf24">${activeRecs}</div>
        <div class="kpi-sub">Всего найдено: ${state.recommendations.length}</div>
      </div>
      <div class="card">
        <div class="kpi-label">Buffer Cache Hit Ratio</div>
        <div class="kpi-value" style="color: #34d399">${k.cache_hit_ratio_pct}%</div>
        <div class="kpi-sub">БД: ${escapeHtml(ov.connection.database_name)}</div>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-title">Топ ресурсоёмких запросов (pg_stat_statements)</div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>SQL-шаблон</th><th>Вызовы</th><th>Среднее</th><th>Суммарно</th></tr>
            </thead>
            <tbody>${topRows || '<tr><td colspan="4">Нет данных — запустите нагрузку</td></tr>'}</tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <div class="card-title">Статистика сканирования таблиц</div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>Таблица</th><th>Строк</th><th>Seq Scan</th><th>Idx Scan</th><th>Размер</th></tr>
            </thead>
            <tbody>${tblRows}</tbody>
          </table>
        </div>
      </div>
    </div>
  `;
}

async function renderTraces() {
  const el = document.getElementById("tab-traces");
  if (state.traces.length === 0) {
    el.innerHTML = `<div class="card">Трассировки auto_explain пока не найдены. Нажмите <b>«Запустить нагрузку»</b> в левой панели.</div>`;
    return;
  }

  if (!state.selectedTraceId || !state.traces.some((t) => t.id === state.selectedTraceId)) {
    state.selectedTraceId = state.traces[0].id;
  }

  const listHtml = state.traces
    .map(
      (t) => `
      <div class="trace-item ${t.id === state.selectedTraceId ? "active" : ""}" data-trace-id="${t.id}">
        <div class="trace-item-top">
          <span class="pill ${t.duration_ms >= 100 ? "pill-red" : "pill-amber"}">${Number(t.duration_ms).toFixed(2)} ms</span>
          <span class="subtitle">${escapeHtml(t.root_node_type)} · ${t.node_count} узлов</span>
        </div>
        <div class="sql-inline">${escapeHtml(t.query_text)}</div>
      </div>`
    )
    .join("");

  const detail = await api(`/api/v1/traces/${state.selectedTraceId}`);
  const tr = detail.trace;
  const nodes = detail.nodes || [];

  const treeHtml = buildPlanTreeHtml(nodes);

  el.innerHTML = `
    <div class="trace-layout">
      <div class="trace-list">${listHtml}</div>
      <div style="display:flex; flex-direction:column; gap:14px;">
        <div class="card">
          <div class="card-title">
            <span>Трассировка #${tr.id} — ${Number(tr.duration_ms).toFixed(2)} ms (Cost: ${Number(tr.total_cost).toFixed(1)})</span>
            <span class="subtitle">Hit: ${tr.shared_hit_blocks} | Read: ${tr.shared_read_blocks} | TempW: ${tr.temp_written_blocks}</span>
          </div>
          <div class="sql-code">${escapeHtml(tr.query_text)}</div>
        </div>
        <div class="plan-canvas">
          <div class="card-title" style="margin-bottom:14px;">Визуальное дерево плана выполнения (EXPLAIN ANALYZE)</div>
          <div class="plan-tree">${treeHtml}</div>
        </div>
      </div>
    </div>
  `;

  el.querySelectorAll(".trace-item").forEach((card) => {
    card.addEventListener("click", async () => {
      state.selectedTraceId = Number(card.dataset.traceId);
      await renderTraces();
    });
  });
}

function buildPlanTreeHtml(nodes) {
  const childrenMap = {};
  nodes.forEach((n) => {
    const p = n.parent_node_index ?? "root";
    if (!childrenMap[p]) childrenMap[p] = [];
    childrenMap[p].push(n);
  });

  function renderSubtree(node) {
    const share = Number(node.time_share_pct || 0);
    const heat = share >= 45 ? "hot" : share >= 20 ? "warm" : "cool";
    const rel = node.relation_name ? ` on <b>${escapeHtml(node.relation_name)}</b>` : "";
    const idx = node.index_name ? ` using <code>${escapeHtml(node.index_name)}</code>` : "";
    const filt = node.filter_expr
      ? `<div class="subtitle" style="margin-top:4px;">Filter: <code>${escapeHtml(node.filter_expr)}</code> (отброшено: ${node.rows_removed_by_filter})</div>`
      : "";
    const sortInfo = node.sort_method
      ? `<div class="subtitle" style="margin-top:4px;">Sort: <code>${escapeHtml(node.sort_method)}</code> (${escapeHtml(node.sort_space_type || "Memory")})</div>`
      : "";

    const kids = (childrenMap[node.node_index] || []).map(renderSubtree).join("");
    return `
      <div>
        <div class="plan-node-card ${heat === "cool" ? "" : heat}">
          <div class="plan-node-head">
            <div class="plan-node-title">${escapeHtml(node.node_type)}${rel}${idx}</div>
            <span class="pill ${heat === "hot" ? "pill-red" : heat === "warm" ? "pill-amber" : "pill-green"}">
              ${Number(node.exclusive_time_ms).toFixed(2)} ms (${share}%)
            </span>
          </div>
          <div class="plan-node-meta">
            <span>Total: ${Number(node.actual_total_ms).toFixed(2)} ms</span>
            <span>Rows: ${node.actual_rows} (est: ${node.plan_rows})</span>
            <span>Cost: ${Number(node.total_cost).toFixed(1)}</span>
          </div>
          ${filt}
          ${sortInfo}
          <div class="bar-track"><div class="bar-fill ${heat}" style="width:${Math.max(3, share)}%"></div></div>
        </div>
        ${kids ? `<div class="plan-indent" style="margin-top:8px; display:flex; flex-direction:column; gap:8px;">${kids}</div>` : ""}
      </div>
    `;
  }

  return (childrenMap["root"] || []).map(renderSubtree).join("");
}

function renderStats() {
  const el = document.getElementById("tab-stats");
  const rows = state.stats
    .map((r) => {
      const hit = Number(r.shared_blks_hit || 0);
      const read = Number(r.shared_blks_read || 0);
      const ratio = hit + read > 0 ? ((hit / (hit + read)) * 100).toFixed(1) : "100.0";
      return `
      <tr>
        <td><div class="sql-inline" title="${escapeHtml(r.normalized_query)}">${escapeHtml(r.normalized_query)}</div></td>
        <td><code>${r.calls}</code></td>
        <td><code>${Number(r.total_exec_time_ms).toFixed(2)} ms</code></td>
        <td><code>${Number(r.mean_exec_time_ms).toFixed(2)} ms</code></td>
        <td><code>${Number(r.max_exec_time_ms).toFixed(2)} ms</code></td>
        <td><code>${r.rows_total}</code></td>
        <td><span class="pill ${Number(ratio) < 85 ? "pill-amber" : "pill-green"}">${ratio}%</span></td>
      </tr>`;
    })
    .join("");

  el.innerHTML = `
    <div class="card">
      <div class="card-title">Собранные шаблоны запросов из pg_stat_statements</div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>Запрос</th><th>Calls</th><th>Total Time</th><th>Mean Time</th><th>Max Time</th><th>Rows</th><th>Cache Hit</th></tr>
          </thead>
          <tbody>${rows || '<tr><td colspan="7">Нет снимков</td></tr>'}</tbody>
        </table>
      </div>
    </div>
  `;
}

function renderRecommendations() {
  const el = document.getElementById("tab-recommendations");
  if (state.recommendations.length === 0) {
    el.innerHTML = `<div class="card">Рекомендации пока не сгенерированы. Нажмите <b>«Запустить нагрузку»</b>.</div>`;
    return;
  }

  el.innerHTML = `<div class="rec-list">` +
    state.recommendations
      .map((r) => {
        const canVerify = /^(CREATE INDEX|DROP INDEX|ANALYZE)/i.test(r.suggested_sql || "");
        const ver = r.verification_json && r.verification_json.speedup_factor
          ? `<div class="verify-box">Проверено: ${r.verification_json.before_ms} мс -> ${r.verification_json.after_ms} мс (ускорение x${r.verification_json.speedup_factor}), Cost: ${r.verification_json.before_cost} -> ${r.verification_json.after_cost}</div>`
          : "";
        return `
        <div class="rec-card">
          <div class="rec-head">
            ${severityPill(r.severity)}
            <span class="pill pill-blue">${escapeHtml(r.rule_code)}</span>
            <span class="rec-title">${escapeHtml(r.title)}</span>
            <span class="pill ${r.status === "APPLIED" ? "pill-green" : "pill-amber"}" style="margin-left:auto;">${escapeHtml(r.status)}</span>
          </div>
          <p class="subtitle" style="margin-bottom:10px;">${escapeHtml(r.description)}</p>
          <div class="sql-code">${escapeHtml(r.suggested_sql)}</div>
          ${ver}
          <div class="rec-actions">
            ${canVerify && r.status !== "APPLIED" ? `<button class="btn btn-success btn-sm" data-verify="${r.id}">Применить и замерить (До/После)</button>` : ""}
            ${r.status === "NEW" ? `<button class="btn btn-secondary btn-sm" data-dismiss="${r.id}">Скрыть</button>` : ""}
            <span class="subtitle" style="margin-left:auto;">Оценка ускорения: ~${r.estimated_gain_pct}%</span>
          </div>
        </div>`;
      })
      .join("") + `</div>`;

  el.querySelectorAll("[data-verify]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.dataset.verify;
      btn.disabled = true;
      btn.textContent = "Применение и замер...";
      try {
        const res = await api(`/api/v1/recommendations/${id}/verify`, { method: "POST", body: "{}" });
        showToast(`Ускорение x${res.speedup_factor}: ${res.before_ms} мс -> ${res.after_ms} мс`);
        await refreshAll();
      } catch (e) {
        showToast(e.message);
        btn.disabled = false;
        btn.textContent = "Применить и замерить (До/После)";
      }
    });
  });

  el.querySelectorAll("[data-dismiss]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await api(`/api/v1/recommendations/${btn.dataset.dismiss}/dismiss`, { method: "POST" });
      await refreshAll();
    });
  });
}

function renderBenchmarks() {
  const el = document.getElementById("tab-benchmarks");
  const rows = state.benchmarks
    .map(
      (b) => `
      <tr>
        <td>${escapeHtml(b.scenario_name)}</td>
        <td><span class="pill pill-red">${b.before_ms} ms</span></td>
        <td><span class="pill pill-green">${b.after_ms} ms</span></td>
        <td><code>${b.before_cost} -> ${b.after_cost}</code></td>
        <td><span class="pill pill-blue">x${b.speedup_factor}</span></td>
        <td><div class="sql-inline" title="${escapeHtml(b.applied_sql)}">${escapeHtml(b.applied_sql)}</div></td>
      </tr>`
    )
    .join("");

  el.innerHTML = `
    <div class="card">
      <div class="card-title">История верификации рекомендаций (До / После)</div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>Сценарий</th><th>До (мс)</th><th>После (мс)</th><th>Cost (До -> После)</th><th>Ускорение</th><th>Применённый DDL</th></tr>
          </thead>
          <tbody>${rows || '<tr><td colspan="6">Пока нет замеров — примените любую индексную рекомендацию во вкладке «Авто-рекомендации»</td></tr>'}</tbody>
        </table>
      </div>
    </div>
  `;
}

function renderConnections() {
  const el = document.getElementById("tab-connections");
  const rows = state.connections
    .map(
      (c) => `
      <tr>
        <td><code>${escapeHtml(c.conn_id)}</code></td>
        <td>${escapeHtml(c.name)}</td>
        <td><code>${escapeHtml(c.host)}:${c.port}/${escapeHtml(c.database_name)}</code></td>
        <td><code>${escapeHtml(c.username)}</code></td>
        <td><div class="sql-inline">${escapeHtml(c.log_path || "—")}</div></td>
        <td>
          <button class="btn btn-secondary btn-sm" data-test-conn="${escapeHtml(c.conn_id)}">Тест</button>
        </td>
      </tr>`
    )
    .join("");

  el.innerHTML = `
    <div class="card">
      <div class="card-title">
        <span>Подключённые серверы PostgreSQL</span>
        <button class="btn btn-primary btn-sm" id="openNewConnBtn">+ Добавить сервер</button>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>ID</th><th>Название</th><th>Адрес / БД</th><th>Пользователь</th><th>Путь лога auto_explain</th><th>Действия</th></tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    </div>
  `;

  document.getElementById("openNewConnBtn").addEventListener("click", () => {
    document.getElementById("connModal").classList.remove("hidden");
  });

  el.querySelectorAll("[data-test-conn]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const res = await api(`/api/v1/connections/${btn.dataset.testConn}/test`, { method: "POST" });
        showToast(`OK: ${res.server_info.database_name} (port ${res.server_info.port})`);
      } catch (e) {
        showToast(`Ошибка: ${e.message}`);
      }
    });
  });
}

init().catch((err) => showToast(err.message));
