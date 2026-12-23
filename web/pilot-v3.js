(() => {
  "use strict";

  const $ = id => document.getElementById(id);
  const classes = {
    permission_drift: "权限偏差",
    aligned_access: "授权一致",
    blocked_access: "访问已拒绝",
    alignment_unknown: "一致性未知",
  };
  const coverageStates = {
    covered: "已覆盖", available: "已覆盖", healthy: "正常",
    degraded: "覆盖受限", incomplete: "覆盖不全", partial: "部分覆盖",
    missing: "缺失", conflict: "冲突", stale: "已过期", outage: "数据源中断",
    recovering: "恢复中", recovered: "已恢复", unknown: "未知",
  };
  const sourceLabels = {iam: "IAM", postgres: "PostgreSQL", request: "访问请求", catalog: "资源与角色目录"};
  const evidenceKinds = {
    authorization_path: "授权路径", withdrawal: "撤权事件", coverage: "覆盖水位",
    audit: "数据库审计", request_receipt: "请求回执", privilege_probe: "权限探针",
  };
  const assessmentStates = {
    allowed: "允许", denied: "拒绝", grant: "已授权", granted: "已授权",
    revoked: "已撤权", absent: "未授予", no_path: "覆盖范围内未找到授权路径",
    read: "已读取", success: "成功", failure: "失败", unknown: "未知",
  };
  const metrics = {cases: "案件", drift: "偏差", allowed: "一致", denied: "拒绝", unknown: "未知"};
  const comparisonColumns = {
    method: "方法", alerts: "告警", true_positives: "TP", false_positives: "FP", false_negatives: "FN", unknown: "未知",
  };
  const number = new Intl.NumberFormat("zh-Hans");
  let sessionVersion = 0;
  let workspaceVersion = 0;
  let detailVersion = 0;
  let cases = [];
  let selected = null;

  function node(tag, text, className) {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (className) el.className = className;
    return el;
  }

  function display(value, fallback = "未知") {
    return (typeof value === "string" && value !== "") || typeof value === "number" ? String(value) : fallback;
  }

  function label(labels, value) {
    return Object.hasOwn(labels, value) ? labels[value] : display(value);
  }

  function count(value) {
    return Number.isSafeInteger(value) && value >= 0 ? number.format(value) : "—";
  }

  function badge(value) {
    return node("span", label(classes, value), "badge " + (Object.hasOwn(classes, value) ? value : "alignment_unknown"));
  }

  function time(ms, exact = false) {
    if (!Number.isSafeInteger(ms) || Math.abs(ms) > 8640000000000000) return node("span", "时间未知", "muted");
    const iso = new Date(ms).toISOString();
    const text = iso.replace("T", " ").replace("Z", " UTC");
    const element = node("time", exact ? text + " · " + ms + " ms" : text);
    element.dateTime = iso;
    return element;
  }

  function fact(parent, name, value, className = "fact-line") {
    const line = node("div", null, className);
    const nameNode = node("dt", name);
    const valueNode = node("dd");
    valueNode.append(value);
    line.append(nameNode, valueNode);
    parent.append(line);
  }

  function status(id, text) {
    $(id).textContent = text;
    $(id).hidden = !text;
  }

  function resetDetail(message = "选择案件查看证据。") {
    detailVersion++;
    $("detail-content").replaceChildren();
    $("detail-content").hidden = true;
    $("detail").setAttribute("aria-busy", "false");
    status("detail-status", message);
  }

  function resetWorkspace() {
    workspaceVersion++;
    cases = [];
    selected = null;
    $("content").hidden = true;
    for (const id of ["cases", "case-count", "coverage", "summary", "comparison", "investigation"]) $(id).replaceChildren();
    $("investigation-panel").hidden = true;
    resetDetail();
  }

  function showGate(message, canSignIn, canRetry) {
    resetWorkspace();
    $("workspace").hidden = true;
    $("account").hidden = true;
    $("tenant").replaceChildren();
    $("user").textContent = "";
    $("gate").hidden = false;
    $("gate-status").textContent = message;
    $("login").hidden = !canSignIn;
    $("retry").hidden = !canRetry;
  }

  function expire() {
    sessionVersion++;
    showGate("会话已结束，请重新登录。", true, true);
    $("login").focus();
  }

  async function request(path, post = false) {
    const options = {cache: "no-store", signal: AbortSignal.timeout(12000), headers: {Accept: "application/json"}};
    if (post) {
      options.method = "POST";
      options.headers["Content-Type"] = "application/json";
      options.body = "{}";
    }
    const response = await fetch(path, options);
    if (!response.ok) throw Object.assign(new Error("HTTP " + response.status), {status: response.status});
    return response.json();
  }

  function tenantPath() {
    return "/api/v3/tenants/" + encodeURIComponent($("tenant").value).replace(/%3A/g, ":");
  }

  function renderCoverage(coverage) {
    const parent = $("coverage");
    for (const source of ["iam", "postgres", "request"]) {
      const state = coverage?.[source];
      const chip = node("span", label(coverageStates, state), "badge");
      if (["available", "covered", "healthy", "recovered"].includes(state)) chip.dataset.health = "good";
      if (["conflict", "degraded", "incomplete", "missing", "outage", "partial", "stale", "recovering"].includes(state)) {
        chip.dataset.health = "problem";
      }
      fact(parent, sourceLabels[source], chip);
    }
  }

  function renderComparison(comparison) {
    const parent = $("comparison");
    if (!Array.isArray(comparison?.rows) || !comparison.rows.length) {
      parent.append(node("p", "目前没有对照结果。", "muted"));
      return;
    }
    const table = node("table", null, "comparison-table");
    const caption = node("caption", display(comparison.scope, "比较范围未知"));
    const head = node("thead");
    const header = node("tr");
    for (const title of Object.values(comparisonColumns)) {
      const th = node("th", title);
      th.scope = "col";
      header.append(th);
    }
    head.append(header);
    const body = node("tbody");
    for (const row of comparison.rows) {
      const tr = node("tr");
      for (const key of Object.keys(comparisonColumns)) {
        const cell = key === "method" ? node("th", display(row.method)) : node("td", count(row[key]));
        if (key === "method") cell.scope = "row";
        tr.append(cell);
      }
      body.append(tr);
    }
    table.append(caption, head, body);
    parent.append(table, node("p", "TP 真阳性 · FP 假阳性 · FN 假阴性", "muted"));
  }

  function renderInvestigation(comparison) {
    if (!Array.isArray(comparison?.rows) || !comparison.rows.length) return;
    const table = node("table", null, "comparison-table");
    const head = table.createTHead().insertRow();
    for (const title of ["策略", "有证据的结论", "找回必需引用", "证据齐全但未下结论", "查询 / 模型调用", "总用时"]) {
      const cell = node("th", title);
      cell.scope = "col";
      head.append(cell);
    }
    const body = table.createTBody();
    for (const policy of comparison.rows) {
      const row = body.insertRow();
      const method = node("th", display(policy.method));
      method.scope = "row";
      row.append(method);
      for (const value of [
        count(policy.grounded_decisions) + "/" + count(policy.cases),
        count(policy.evidence_refs_found) + "/" + count(policy.evidence_refs_available),
        count(policy.abstentions_complete_evidence),
        count(policy.source_calls) + " / " + count(policy.model_calls),
        Number.isFinite(policy.elapsed_ms) ? policy.elapsed_ms.toFixed(2) + " ms" : "—",
      ]) row.insertCell().textContent = value;
    }
    $("investigation").append(node("p", comparison.scope, "muted"), table);
    $("investigation-panel").hidden = false;
  }

  function renderSelection() {
    for (const button of $("cases").querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(button.dataset.caseId === selected));
    }
  }

  function renderCases() {
    const filter = $("classification").value;
    const visible = cases.filter(item => !filter || item.classification === filter);
    if (!visible.some(item => item.id === selected)) {
      selected = null;
      resetDetail();
    }
    $("cases").replaceChildren();
    for (const item of visible) {
      const li = node("li");
      const button = node("button", null, "case-button");
      button.type = "button";
      button.dataset.caseId = item.id;
      button.append(
        node("span", display(item.subject) + " → " + display(item.asset), "case-title"),
        badge(item.classification), time(item.occurred_ms),
      );
      button.addEventListener("click", () => void openCase(item.id));
      li.append(button);
      $("cases").append(li);
    }
    $("case-count").textContent = count(visible.length) + " / " + count(cases.length);
    $("empty").hidden = visible.length > 0;
    renderSelection();
  }

  async function loadWorkspace() {
    resetWorkspace();
    const version = workspaceVersion;
    status("status", "正在加载租户数据…");
    $("refresh").disabled = true;
    try {
      const data = await request(tenantPath());
      if (version !== workspaceVersion) return;
      if (!data.available) {
        status("status", "此租户暂无 V3 分析数据。");
        return;
      }
      cases = Array.isArray(data.cases) ? data.cases : [];
      renderCoverage(data.coverage);
      for (const [key, name] of Object.entries(metrics)) fact($("summary"), name, count(data.summary?.[key]), "metric");
      renderComparison(data.comparison);
      renderInvestigation(data.investigation);
      renderCases();
      status("status", "");
      $("content").hidden = false;
    } catch (error) {
      if (version !== workspaceVersion) return;
      if (error.status === 401) return expire();
      status("status", error.status === 403 ? "当前会话无权查看此租户。" : "暂时无法加载租户数据，请刷新重试。");
    } finally {
      if (version === workspaceVersion) $("refresh").disabled = false;
    }
  }

  function evidenceName(ref) {
    return label(sourceLabels, ref.source) + " · " + label(evidenceKinds, ref.kind);
  }

  function eventTimes(revisions) {
    const events = new Map();
    for (const revision of revisions) {
      for (const ref of Array.isArray(revision.refs) ? revision.refs : []) {
        if (ref.id != null) events.set(ref.source + ":" + ref.id, ref);
      }
    }
    const refs = [...events.values()];
    refs.sort((left, right) => (left.event_ms ?? Infinity) - (right.event_ms ?? Infinity));
    const items = refs.map(ref => {
      const li = node("li");
      li.append(time(ref.event_ms), node("p", evidenceName(ref), "event-title"));
      if (ref.detail) li.append(node("p", referenceDetail(ref.detail), "event-detail"));
      li.append(node("p", display(ref.id), "ref-id muted"));
      return li;
    });
    return lane("事件时间", items, "暂无有来源标记的事件。");
  }

  function referenceDetail(detail) {
    return typeof detail === "object" && detail !== null ? JSON.stringify(detail) : display(detail);
  }

  function lane(title, items, empty) {
    const section = node("section", null, "lane");
    const heading = node("h4", title, "lane-heading");
    const list = node("ol", null, "timeline");
    list.append(...items);
    section.append(heading, items.length ? list : node("p", empty, "muted"));
    return section;
  }

  function knowledgeTimes(revisions) {
    const items = revisions.map((revision, index) => {
      const li = node("li", null, "revision");
      const disclosure = node("details");
      disclosure.open = index === revisions.length - 1;
      const summary = node("summary");
      summary.append("修订 " + display(revision.revision), badge(revision.classification));
      const body = node("div", null, "revision-body");
      const facts = node("dl");
      fact(facts, "IAM 授权（预期）", label(assessmentStates, revision.iam_authorization));
      fact(facts, "PostgreSQL 共享角色权限（实际）", label(assessmentStates, revision.db_permission));
      fact(facts, "访问结果", label(assessmentStates, revision.db_outcome));
      fact(facts, "判定依据", display(revision.reason));
      fact(facts, "SHA-256", node("code", display(revision.sha256), "hash"));
      const refs = node("ul", null, "refs");
      for (const ref of Array.isArray(revision.refs) ? revision.refs : []) {
        const item = node("li");
        item.append(evidenceName(ref), " ", node("code", display(ref.id), "ref-id"));
        refs.append(item);
      }
      body.append(facts, refs);
      disclosure.append(summary, body);
      li.append(time(revision.known_ms), disclosure);
      return li;
    });
    return lane("系统获知时间", items, "暂无证据修订。");
  }

  function renderDetail(data) {
    const content = node("div", null, "detail-content");
    const title = node("div", null, "detail-title");
    title.append(node("h3", display(data.subject) + " → " + display(data.asset)), badge(data.classification));
    const meta = node("div", null, "case-meta");
    meta.append(
      node("p", "PostgreSQL 共享角色 " + display(data.db_role), "muted"),
      time(data.occurred_ms, true),
    );
    const timelines = node("div", null, "timelines");
    const revisions = Array.isArray(data.revisions) ? [...data.revisions] : [];
    revisions.sort((left, right) => (left.known_ms ?? Infinity) - (right.known_ms ?? Infinity) || left.revision - right.revision);
    timelines.append(eventTimes(revisions), knowledgeTimes(revisions));
    content.append(title, meta, timelines);
    $("detail-content").replaceChildren(content);
    $("detail-content").hidden = false;
    status("detail-status", "");
  }

  async function openCase(id) {
    selected = id;
    renderSelection();
    resetDetail("正在加载案件证据…");
    const version = detailVersion;
    $("detail").setAttribute("aria-busy", "true");
    try {
      const path = tenantPath() + "/cases/" + encodeURIComponent(id).replace(/%3A/g, ":");
      const data = await request(path);
      if (version === detailVersion) renderDetail(data);
    } catch (error) {
      if (version !== detailVersion) return;
      if (error.status === 401) return expire();
      status("detail-status", error.status === 403 ? "当前会话无权查看此案件。" : "暂时无法加载案件证据，请重新选择案件。");
    } finally {
      if (version === detailVersion) $("detail").setAttribute("aria-busy", "false");
    }
  }

  async function session() {
    const version = ++sessionVersion;
    showGate("正在验证会话…", false, false);
    try {
      const data = await request("/api/session");
      if (version !== sessionVersion) return;
      if (!data?.authenticated) {
        const failed = new URLSearchParams(location.search).get("login") === "failed";
        showGate(failed ? "登录未完成，请重新登录。" : "请使用已授权的企业账号登录。", true, false);
        return;
      }
      const tenants = (Array.isArray(data.tenants) ? data.tenants : [])
        .filter(item => typeof item?.tenant === "string" && ["viewer", "reviewer"].includes(item.role));
      $("user").textContent = display(data.user, "");
      $("tenant-control").hidden = !tenants.length;
      $("account").hidden = false;
      if (!tenants.length) {
        $("gate-status").textContent = "已登录的账号没有可访问的租户。";
        return;
      }
      for (const item of tenants) $("tenant").append(node("option", item.tenant));
      $("gate").hidden = true;
      $("workspace").hidden = false;
      await loadWorkspace();
    } catch (error) {
      if (version !== sessionVersion) return;
      if (error.status === 401) return expire();
      showGate("暂时无法验证会话。", true, true);
    }
  }

  async function logout() {
    const version = ++sessionVersion;
    $("logout").disabled = true;
    showGate("正在退出登录…", false, false);
    try {
      await request("/auth/logout", true);
      if (version === sessionVersion) expire();
    } catch {
      if (version === sessionVersion) showGate("无法确认退出结果，请重新验证会话。", false, true);
    } finally {
      $("logout").disabled = false;
    }
  }

  for (const [key, name] of Object.entries(classes)) {
    const option = node("option", name);
    option.value = key;
    $("classification").append(option);
  }
  $("tenant").addEventListener("change", () => {
    $("classification").value = "";
    void loadWorkspace();
  });
  $("classification").addEventListener("change", renderCases);
  $("refresh").addEventListener("click", () => void loadWorkspace());
  $("retry").addEventListener("click", () => void session());
  $("logout").addEventListener("click", () => void logout());
  window.addEventListener("pageshow", event => {
    if (event.persisted) void session();
  });
  void session();
})();
