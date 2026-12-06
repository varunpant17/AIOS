/* AIOS Research Assistant — dependency-free SPA.
 *
 * Talks to the FastAPI backend at /api/v1. No build step, no framework.
 * All server values are rendered via textContent or an escaping helper, so
 * untrusted report text can never execute as HTML.
 */
(() => {
  "use strict";

  const API = "/api/v1";
  const TOKEN_KEY = "aios_token";
  const PIPELINE_STAGES = [
    ["understand", "Understand"],
    ["plan", "Plan"],
    ["gather", "Gather"],
    ["retrieve", "Retrieve"],
    ["extract", "Extract"],
    ["analyze", "Analyze"],
    ["review", "Review"],
    ["synthesize", "Synthesize"],
    ["assess", "Assess"],
  ];

  const $ = (id) => document.getElementById(id);
  const state = {
    token: null, sessionId: null, poll: null, sessions: [], format: "markdown", reportContent: "",
  };

  /* ---------------- utilities ---------------- */

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  let toastTimer = null;
  function toast(message, isError = false) {
    const el = $("toast");
    el.textContent = message;
    el.className = "toast show" + (isError ? " err" : "");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => (el.className = "toast"), 3200);
  }

  async function api(path, options = {}) {
    const headers = Object.assign({}, options.headers);
    if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    if (state.token) headers["Authorization"] = `Bearer ${state.token}`;

    const response = await fetch(API + path, Object.assign({}, options, { headers }));
    if (response.status === 401) {
      logout();
      throw new Error("Session expired. Please sign in again.");
    }
    const text = await response.text();
    const data = text ? safeJson(text) : null;
    if (!response.ok) {
      throw new Error(detailOf(data) || `Request failed (${response.status})`);
    }
    return data;
  }

  function safeJson(text) {
    try { return JSON.parse(text); } catch { return text; }
  }

  function detailOf(data) {
    if (!data) return null;
    if (typeof data === "string") return data;
    const d = data.detail;
    if (!d) return null;
    if (typeof d === "string") return d;
    if (Array.isArray(d)) return d.map((e) => e.msg || JSON.stringify(e)).join("; ");
    return JSON.stringify(d);
  }

  /* ---------------- minimal markdown ---------------- */

  function renderMarkdown(src) {
    const lines = String(src || "").split("\n");
    let html = "";
    let list = null; // "ul" | "ol" | null
    let inCode = false;
    let table = null; // array of row-cell arrays

    const closeList = () => { if (list) { html += `</${list}>`; list = null; } };
    const isTableRow = (line) => line.startsWith("|") && line.endsWith("|") && line.length > 1;
    const cells = (line) => line.slice(1, -1).split("|").map((cell) => cell.trim());
    const isDivider = (row) => row.every((cell) => /^:?-{3,}:?$/.test(cell));
    const flushTable = () => {
      if (!table) return;
      const [head, ...rest] = table;
      const body = rest.length && isDivider(rest[0]) ? rest.slice(1) : rest;
      html += '<div class="table-wrap"><table><thead><tr>' +
        head.map((c) => `<th>${inline(c)}</th>`).join("") + "</tr></thead><tbody>" +
        body.map((row) => "<tr>" + row.map((c) => `<td>${inline(c)}</td>`).join("") + "</tr>").join("") +
        "</tbody></table></div>";
      table = null;
    };
    const openList = (kind) => {
      if (list !== kind) { closeList(); html += `<${kind}>`; list = kind; }
    };

    for (const raw of lines) {
      if (raw.trim().startsWith("```")) {
        closeList(); flushTable();
        html += inCode ? "</code></pre>" : "<pre><code>";
        inCode = !inCode;
        continue;
      }
      if (inCode) { html += escapeHtml(raw) + "\n"; continue; }

      const line = raw.trim();
      if (isTableRow(line)) {
        closeList();
        (table = table || []).push(cells(line));
        continue;
      }
      flushTable();
      if (!line) { closeList(); continue; }

      if (/^(-{3,}|\*{3,}|_{3,})$/.test(line)) { closeList(); html += "<hr>"; continue; }
      const heading = line.match(/^(#{1,6})\s+(.*)$/);
      if (heading) {
        closeList();
        const level = heading[1].length;
        html += `<h${level}>${inline(heading[2])}</h${level}>`;
        continue;
      }
      if (/^[-*+]\s+/.test(line)) {
        openList("ul");
        html += `<li>${inline(line.replace(/^[-*+]\s+/, ""))}</li>`;
        continue;
      }
      if (/^\d+[.)]\s+/.test(line)) {
        openList("ol");
        html += `<li>${inline(line.replace(/^\d+[.)]\s+/, ""))}</li>`;
        continue;
      }
      closeList();
      html += `<p>${inline(line)}</p>`;
    }
    closeList();
    flushTable();
    if (inCode) html += "</code></pre>";
    return html;
  }

  // Escape first, then apply a tiny whitelist of inline formatting.
  function inline(text) {
    return escapeHtml(text)
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*([^*]+)\*/g, "<em>$1</em>");
  }

  /* ---------------- auth ---------------- */

  function showAuth() {
    $("auth-view").classList.remove("hidden");
    $("app-view").classList.add("hidden");
  }

  async function showApp() {
    $("auth-view").classList.add("hidden");
    $("app-view").classList.remove("hidden");
    try {
      const me = await api("/users/me");
      $("user-badge").textContent = me.email + (me.is_admin ? " • admin" : "");
    } catch { /* badge is cosmetic */ }
    await loadSessions();
    const fromUrl = sessionIdFromUrl();
    if (fromUrl) openSession(fromUrl);
  }

  /* The open session lives in the URL (#session/<id>) so a refresh reopens it. */
  function sessionIdFromUrl() {
    const match = location.hash.match(/^#session\/([\w-]+)$/);
    return match ? match[1] : null;
  }

  function setUrlSession(sessionId) {
    const hash = sessionId ? `#session/${sessionId}` : "";
    if (location.hash !== hash) {
      history.replaceState(null, "", location.pathname + location.search + hash);
    }
  }

  function logout() {
    localStorage.removeItem(TOKEN_KEY);
    state.token = null;
    state.sessions = [];
    state.sessionId = null;
    setUrlSession(null);
    stopPolling();
    showAuth();
  }

  async function login(email, password) {
    const body = new URLSearchParams({ username: email, password });
    const response = await fetch(`${API}/users/login`, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body,
    });
    const data = safeJson(await response.text());
    if (!response.ok) throw new Error(detailOf(data) || "Invalid email or password");
    state.token = data.access_token;
    localStorage.setItem(TOKEN_KEY, state.token);
    await showApp();
  }

  /* ---------------- documents ---------------- */

  function addDocument(title = "", content = "", meta = "") {
    const card = document.createElement("div");
    card.className = "doc-card";
    card.innerHTML = `
      <div class="doc-top">
        <input class="doc-title" type="text" placeholder="Document title">
        <button class="remove-doc" type="button" title="Remove" aria-label="Remove document">&times;</button>
      </div>
      <textarea class="doc-content" rows="4" placeholder="Paste the document text here…"></textarea>
      <div class="doc-meta hidden"></div>`;
    card.querySelector(".doc-title").value = title;
    card.querySelector(".doc-content").value = content;
    if (meta) {
      const metaEl = card.querySelector(".doc-meta");
      metaEl.textContent = meta;
      metaEl.classList.remove("hidden");
    }
    card.querySelector(".remove-doc").addEventListener("click", () => card.remove());
    $("documents").appendChild(card);
  }

  /** Fill the first blank card if there is one, otherwise add a new card. */
  function placeDocument(title, content, meta) {
    const blank = Array.from(document.querySelectorAll(".doc-card")).find(
      (card) => !card.querySelector(".doc-title").value.trim() &&
                !card.querySelector(".doc-content").value.trim()
    );
    if (blank) blank.remove();
    addDocument(title, content, meta);
  }

  async function uploadFiles(fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    const button = $("upload-btn");
    button.disabled = true;
    let added = 0;
    for (const [index, file] of files.entries()) {
      button.textContent = `Reading ${index + 1}/${files.length}…`;
      const form = new FormData();
      form.append("file", file);
      try {
        const doc = await api("/research/extract", { method: "POST", body: form });
        const parts = [doc.file_type.toUpperCase()];
        if (doc.pages) parts.push(`${doc.pages} page${doc.pages === 1 ? "" : "s"}`);
        parts.push(`${doc.characters.toLocaleString()} characters`);
        if (doc.truncated) parts.push("truncated to fit");
        placeDocument(doc.title, doc.content, `${file.name} · ${parts.join(" · ")}`);
        added += 1;
      } catch (error) {
        toast(`${file.name}: ${error.message}`, true);
      }
    }
    button.disabled = false;
    button.innerHTML = "&#8679; Upload files";
    if (added) toast(`Added ${added} document${added === 1 ? "" : "s"}.`);
  }

  function collectDocuments() {
    return Array.from(document.querySelectorAll(".doc-card"))
      .map((card) => ({
        title: card.querySelector(".doc-title").value.trim() || "Untitled document",
        content: card.querySelector(".doc-content").value.trim(),
      }))
      .filter((doc) => doc.content.length > 0);
  }

  /* ---------------- research ---------------- */

  async function submitResearch() {
    const query = $("query").value.trim();
    if (!query) { toast("Enter a research question first.", true); return; }

    const documents = collectDocuments();
    if (!documents.length &&
        !confirm("No documents supplied. Web search may not be configured, so the report could have no evidence. Continue?")) {
      return;
    }

    const button = $("submit-btn");
    button.disabled = true;
    button.textContent = "Starting…";
    try {
      const session = await api("/research", {
        method: "POST",
        body: JSON.stringify({
          query,
          mode: $("mode").value,
          output_format: $("format").value,
          max_sources: Number($("max-sources").value) || 10,
          documents,
        }),
      });
      $("query").value = "";
      $("documents").innerHTML = "";
      addDocument();
      trackSession(session);
      openSession(session.session_id);
      toast("Research started.");
    } catch (error) {
      toast(error.message, true);
    } finally {
      button.disabled = false;
      button.textContent = "Start research";
    }
  }

  async function loadSessions() {
    try {
      const summaries = await api("/research");
      state.sessions = summaries.map((s) => ({
        id: s.session_id, title: s.question, status: s.status,
      }));
    } catch (error) {
      toast(`Could not load history: ${error.message}`, true);
    }
    refreshSessions();
  }

  function refreshSessions() {
    const list = $("session-list");
    list.innerHTML = "";
    if (!state.sessions.length) {
      list.innerHTML = '<li class="muted">No sessions yet</li>';
      return;
    }
    for (const item of state.sessions) {
      const li = document.createElement("li");
      if (item.id === state.sessionId) li.classList.add("active");
      const row = document.createElement("div");
      row.className = "row";
      const dot = document.createElement("span");
      dot.className = "dot";
      dot.style.cssText =
        "width:7px;height:7px;border-radius:50%;flex:none;background:" + statusColor(item.status);
      const label = document.createElement("span");
      label.className = "t";
      label.textContent = item.title;
      row.append(dot, label);
      li.appendChild(row);
      li.addEventListener("click", () => openSession(item.id));
      list.appendChild(li);
    }
  }

  function statusColor(status) {
    if (status === "completed") return "var(--ok)";
    if (status === "failed") return "var(--err)";
    if (status === "cancelled") return "var(--warn)";
    return "var(--accent)";
  }

  function trackSession(session) {
    const title = session.brief?.question || session.brief?.topic || "Research";
    const existing = state.sessions.find((s) => s.id === session.session_id);
    if (existing) {
      existing.status = session.status;
      existing.title = title;
    } else {
      state.sessions.unshift({ id: session.session_id, title, status: session.status });
    }
  }

  async function openSession(sessionId) {
    state.sessionId = sessionId;
    setUrlSession(sessionId);
    $("compose-panel").classList.add("hidden");
    $("session-panel").classList.remove("hidden");
    stopPolling();
    await loadSession();
    state.poll = setInterval(loadSession, 2000);
  }

  function stopPolling() {
    if (state.poll) { clearInterval(state.poll); state.poll = null; }
  }

  function showCompose() {
    stopPolling();
    state.sessionId = null;
    setUrlSession(null);
    $("session-panel").classList.add("hidden");
    $("compose-panel").classList.remove("hidden");
    refreshSessions();
  }

  async function loadSession() {
    if (!state.sessionId) return;
    let session;
    try {
      session = await api(`/research/${state.sessionId}`);
    } catch (error) {
      stopPolling();
      toast(error.message, true);
      if (/not found/i.test(error.message)) {
        state.sessions = state.sessions.filter((s) => s.id !== state.sessionId);
        showCompose();
      }
      return;
    }
    trackSession(session);
    refreshSessions();
    renderSession(session);

    const terminal = ["completed", "failed", "cancelled"].includes(session.status);
    if (terminal) stopPolling();
    $("cancel-btn").classList.toggle("hidden", terminal);
  }

  /* ---------------- rendering ---------------- */

  function renderSession(session) {
    state.format = session.brief?.output_format || "markdown";
    $("session-title").textContent = session.brief?.topic || "Research";
    $("session-question").textContent = session.brief?.question || "";

    const status = $("session-status");
    status.textContent = session.status;
    status.className = "status " + (
      ["completed", "failed", "cancelled"].includes(session.status) ? session.status : "running"
    );

    renderPipeline(session);
    renderReport(session);
    renderSources(session);
    renderQuality(session);
    renderTrace(session);
  }

  function renderPipeline(session) {
    const progress = session.progress || [];
    const statusOf = (stage) => {
      const events = progress.filter((e) => e.stage === stage);
      if (!events.length) return "";
      if (events.some((e) => e.status === "completed")) return "done";
      if (events.some((e) => e.status === "failed")) return "failed";
      return "active";
    };
    const container = $("pipeline");
    container.innerHTML = "";
    for (const [key, label] of PIPELINE_STAGES) {
      const el = document.createElement("div");
      el.className = "stage " + statusOf(key);
      const dot = document.createElement("span");
      dot.className = "dot";
      const text = document.createElement("span");
      text.textContent = label;
      el.append(dot, text);
      container.appendChild(el);
    }
  }

  function renderReport(session) {
    const body = $("report-body");
    const toolbar = $("report-toolbar");
    const report = session.report;
    state.reportContent = report ? report.content : "";

    if (!report) {
      toolbar.classList.add("hidden");
      body.innerHTML = session.error
        ? `<div class="empty">${escapeHtml(session.error)}</div>`
        : '<div class="empty">Working… the report appears when synthesis completes.</div>';
      return;
    }
    toolbar.classList.remove("hidden");
    const format = report.output_format;
    if (format === "markdown") {
      body.innerHTML = renderMarkdown(report.content);
    } else {
      // HTML/JSON are shown as source text, never injected as live markup.
      const pre = document.createElement("pre");
      const code = document.createElement("code");
      code.textContent = report.content;
      pre.appendChild(code);
      body.innerHTML = "";
      body.appendChild(pre);
    }
  }

  function renderSources(session) {
    const panel = $("tab-sources");
    const sources = session.sources || [];
    if (!sources.length) {
      panel.innerHTML = '<div class="empty">No sources recorded.</div>';
      return;
    }
    panel.innerHTML = "";
    sources.forEach((source, index) => {
      const card = document.createElement("div");
      card.className = "card";
      const h = document.createElement("h4");
      h.textContent = `[${index + 1}] ${source.title}`;
      const meta = document.createElement("div");
      meta.className = "meta";
      const bits = [source.source_type];
      if (source.reliability != null) {
        bits.push(`reliability ${(source.reliability * 100).toFixed(0)}%`);
      }
      if (source.author) bits.push(source.author);
      bits.forEach((b) => {
        const s = document.createElement("span");
        s.textContent = b;
        meta.appendChild(s);
      });
      card.append(h, meta);
      if (source.url) {
        const a = document.createElement("a");
        a.href = /^https?:\/\//i.test(source.url) ? source.url : "#";
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = source.url;
        a.style.cssText = "font-size:12.5px;color:var(--accent);display:block;margin-top:6px";
        card.appendChild(a);
      }
      if (source.content_excerpt) {
        const p = document.createElement("p");
        p.className = "excerpt";
        p.textContent = source.content_excerpt;
        card.appendChild(p);
      }
      panel.appendChild(card);
    });
  }

  function renderQuality(session) {
    const panel = $("tab-quality");
    const quality = session.quality;
    panel.innerHTML = "";
    if (!quality) {
      panel.innerHTML = '<div class="empty">Quality is scored after synthesis.</div>';
      return;
    }
    const metrics = [
      ["Overall", quality.overall],
      ["Citation accuracy", quality.citation_accuracy],
      ["Coverage", quality.coverage],
      ["Supported claims", quality.supported_claim_ratio],
    ];
    const grid = document.createElement("div");
    grid.className = "metrics";
    for (const [label, value] of metrics) {
      const cell = document.createElement("div");
      cell.className = "metric";
      const v = document.createElement("div");
      v.className = "v";
      v.textContent = `${Math.round((value || 0) * 100)}%`;
      const k = document.createElement("div");
      k.className = "k";
      k.textContent = label;
      const bar = document.createElement("div");
      bar.className = "bar";
      const fill = document.createElement("i");
      fill.style.width = `${Math.round((value || 0) * 100)}%`;
      bar.appendChild(fill);
      cell.append(v, k, bar);
      grid.appendChild(cell);
    }
    panel.appendChild(grid);

    const counts = document.createElement("p");
    counts.className = "muted";
    counts.style.marginTop = "14px";
    counts.textContent =
      `${quality.source_count} sources · ${quality.evidence_count} evidence spans · ` +
      `${quality.claim_count} claims · ${quality.conflict_count} conflicts`;
    panel.appendChild(counts);

    if (session.reflection) {
      const card = document.createElement("div");
      card.className = "card";
      const h = document.createElement("h4");
      h.textContent = "Reflection";
      const p = document.createElement("p");
      p.className = "excerpt";
      p.textContent = session.reflection;
      card.append(h, p);
      panel.appendChild(card);
    }

    (session.conflicts || []).forEach((conflict) => {
      const card = document.createElement("div");
      card.className = "card conflict";
      const h = document.createElement("h4");
      h.textContent = `Conflicting evidence (${conflict.kind})`;
      const p = document.createElement("p");
      p.className = "excerpt";
      p.textContent = conflict.detail || "";
      card.append(h, p);
      panel.appendChild(card);
    });
  }

  function renderTrace(session) {
    const panel = $("tab-trace");
    const progress = session.progress || [];
    if (!progress.length) {
      panel.innerHTML = '<div class="empty">No trace events yet.</div>';
      return;
    }
    const card = document.createElement("div");
    card.className = "card";
    for (const event of progress) {
      const row = document.createElement("div");
      row.className = "trace-row";
      const stage = document.createElement("span");
      stage.className = "stage-name";
      stage.textContent = event.stage;
      const detail = document.createElement("span");
      detail.textContent = event.detail ? `${event.status} — ${event.detail}` : event.status;
      const ts = document.createElement("span");
      ts.className = "ts";
      ts.textContent = new Date(event.timestamp).toLocaleTimeString();
      row.append(stage, detail, ts);
      card.appendChild(row);
    }
    panel.innerHTML = "";
    panel.appendChild(card);
  }

  /* ---------------- events ---------------- */

  function bind() {
    document.querySelectorAll("[data-auth-tab]").forEach((tab) => {
      tab.addEventListener("click", () => {
        document.querySelectorAll("[data-auth-tab]").forEach((t) => {
          t.classList.toggle("active", t === tab);
          t.setAttribute("aria-selected", String(t === tab));
        });
        const isLogin = tab.dataset.authTab === "login";
        $("login-form").classList.toggle("hidden", !isLogin);
        $("register-form").classList.toggle("hidden", isLogin);
        $("auth-error").textContent = "";
      });
    });

    $("login-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      $("auth-error").textContent = "";
      try {
        await login($("login-email").value.trim(), $("login-password").value);
      } catch (error) {
        $("auth-error").textContent = error.message;
      }
    });

    $("register-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      $("auth-error").textContent = "";
      const email = $("reg-email").value.trim();
      const password = $("reg-password").value;
      try {
        await api("/users", {
          method: "POST",
          body: JSON.stringify({
            email,
            password,
            full_name: $("reg-name").value.trim(),
          }),
        });
        await login(email, password);
        toast("Account created.");
      } catch (error) {
        $("auth-error").textContent = error.message;
      }
    });

    $("logout-btn").addEventListener("click", logout);
    $("add-doc-btn").addEventListener("click", () => addDocument());
    $("upload-btn").addEventListener("click", () => $("file-input").click());
    $("file-input").addEventListener("change", async (event) => {
      await uploadFiles(event.target.files);
      event.target.value = "";
    });
    const dropZone = $("compose-panel");
    dropZone.addEventListener("dragover", (event) => {
      event.preventDefault();
      $("documents").classList.add("dragging");
    });
    dropZone.addEventListener("dragleave", (event) => {
      if (!dropZone.contains(event.relatedTarget)) $("documents").classList.remove("dragging");
    });
    dropZone.addEventListener("drop", (event) => {
      event.preventDefault();
      $("documents").classList.remove("dragging");
      uploadFiles(event.dataTransfer.files);
    });

    $("delete-btn").addEventListener("click", async () => {
      const sessionId = state.sessionId;
      if (!sessionId || !confirm("Delete this research session? This cannot be undone.")) return;
      try {
        await api(`/research/${sessionId}`, { method: "DELETE" });
        state.sessions = state.sessions.filter((s) => s.id !== sessionId);
        showCompose();
        toast("Research deleted.");
      } catch (error) {
        toast(error.message, true);
      }
    });
    window.addEventListener("hashchange", () => {
      if (!state.token) return;
      const fromUrl = sessionIdFromUrl();
      if (fromUrl && fromUrl !== state.sessionId) openSession(fromUrl);
      else if (!fromUrl && state.sessionId) showCompose();
    });
    $("submit-btn").addEventListener("click", submitResearch);
    $("new-research-btn").addEventListener("click", showCompose);

    $("cancel-btn").addEventListener("click", async () => {
      try {
        await api(`/research/${state.sessionId}/cancel`, { method: "POST" });
        toast("Research cancelled.");
        loadSession();
      } catch (error) {
        toast(error.message, true);
      }
    });

    $("copy-btn").addEventListener("click", async () => {
      // The original report (Markdown/HTML/JSON source), not the rendered page text.
      const text = state.reportContent || $("report-body").innerText;
      try {
        await navigator.clipboard.writeText(text);
        toast("Report copied.");
      } catch {
        toast("Copy failed — select and copy manually.", true);
      }
    });

    $("download-btn").addEventListener("click", () => {
      const format = state.format;
      const extension = format === "html" ? "html" : format === "json" ? "json" : "md";
      const mime = { html: "text/html", json: "application/json" }[format] || "text/markdown";
      const blob = new Blob([state.reportContent], { type: `${mime};charset=utf-8` });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `research-${state.sessionId || "report"}.${extension}`;
      link.click();
      URL.revokeObjectURL(url);
    });

    document.querySelectorAll("[data-tab]").forEach((tab) => {
      tab.addEventListener("click", () => {
        document.querySelectorAll("[data-tab]").forEach((t) =>
          t.classList.toggle("active", t === tab)
        );
        ["report", "sources", "quality", "trace"].forEach((name) =>
          $(`tab-${name}`).classList.toggle("hidden", name !== tab.dataset.tab)
        );
      });
    });
  }

  /* ---------------- boot ---------------- */

  bind();
  addDocument();
  state.token = localStorage.getItem(TOKEN_KEY);
  if (state.token) { showApp(); } else { showAuth(); }
})();
