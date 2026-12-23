(() => {
  "use strict";

  const $ = id => document.getElementById(id);
  const states = {open: "待复核", follow_up: "待跟进", reviewed: "已复核"};
  const classes = {
    coverage_gap: "证据覆盖缺口", unexplained_access: "访问缺少授权路径", novel_authorized: "已授权的新访问",
    expected: "符合历史行为", insufficient_history: "行为历史不足", blocked: "访问已拒绝", out_of_scope: "超出评估范围",
  };
  const sources = {membership: "组成员关系", assigned: "角色分配", permits: "资源许可"};
  const coverageStates = {covered: "已覆盖", missing: "缺失", conflict: "冲突"};
  const authz = {allowed: "找到授权路径", no_path: "覆盖范围内未找到授权路径", unknown: "授权未知"};
  const behavior = {familiar: "有同类访问", novel: "未观察到同类访问", insufficient_history: "历史不足"};
  const roles = {reviewer: "复核员", viewer: "观察员"};
  const tones = {
    covered: "positive", reviewed: "positive", missing: "warning", follow_up: "warning",
    coverage_gap: "warning", conflict: "critical", unexplained_access: "critical",
  };
  const number = new Intl.NumberFormat("zh-Hans");
  let tenants = [];
  let tenant = null;
  let selected = null;
  let offset = 0;
  let viewVersion = 0;
  let detailVersion = 0;
  let sessionVersion = 0;
  let saving = false;
  let queueData = null;

  function node(tag, text, className) {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (className) el.className = className;
    return el;
  }

  function button(text, className) {
    const result = node("button", text, className);
    result.type = "button";
    return result;
  }

  function display(value) {
    return value == null || value === "" ? "—" : String(value);
  }

  function label(labels, value) {
    return Object.hasOwn(labels, value) ? labels[value] : display(value);
  }

  function count(value) {
    return Number.isSafeInteger(value) && value >= 0 ? number.format(value) : "—";
  }

  function utc(ms) {
    if (!Number.isFinite(ms) || Math.abs(ms) > 8640000000000000) return "—";
    return new Date(ms).toISOString().replace("T", " ").replace(/\.000Z$/, " UTC").replace("Z", " UTC");
  }

  function badge(value, labels) {
    const chip = node("span", label(labels, value), "badge");
    chip.dataset.tone = label(tones, value);
    return chip;
  }

  function notice(text) {
    $("workspace-message").textContent = text;
    $("workspace-message").hidden = !text;
  }

  function clearWorkspace() {
    viewVersion++;
    detailVersion++;
    tenant = null;
    selected = null;
    offset = 0;
    saving = false;
    queueData = null;
    $("workspace").hidden = true;
    $("account").hidden = true;
    for (const id of ["queue", "detail", "summary", "coverage", "tenant", "user", "context", "checkpoint", "page", "queue-range"]) {
      $(id).replaceChildren();
    }
    $("pager").hidden = true;
    notice("");
  }

  function gate(message, canSignIn, canRetry) {
    clearWorkspace();
    $("gate").hidden = false;
    $("gate-message").textContent = message;
    $("sign-in").hidden = !canSignIn;
    $("session-retry").hidden = !canRetry;
  }

  function expire() {
    sessionVersion++;
    tenants = [];
    gate("会话已结束，请重新登录。", true, true);
    $("sign-in").focus();
  }

  async function request(path, data, download = false) {
    const options = {cache: "no-store", signal: AbortSignal.timeout(12000), headers: {Accept: "application/json"}};
    if (data !== undefined) {
      options.method = "POST";
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(data);
    }
    const response = await fetch(path, options);
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw Object.assign(new Error(typeof body.error === "string" ? body.error : ""), {status: response.status});
    }
    return download ? response.blob() : response.json();
  }

  function errorText(error, fallback) {
    if (error.status === 403) return "当前会话无权执行此操作。";
    return error.message && error.status ? error.message : fallback;
  }

  function routeId(value) {
    return encodeURIComponent(value).replace(/%3A/g, ":");
  }

  function tenantPath() {
    return "/api/tenants/" + routeId(tenant.tenant);
  }

  function options(select, values) {
    select.replaceChildren();
    for (const [value, text] of values) {
      const option = node("option", text);
      option.value = value;
      select.append(option);
    }
  }

  function updateControls() {
    for (const id of ["tenant", "refresh", "state-filter", "class-filter"]) $(id).disabled = saving;
    if (queueData) {
      const {size, total, rows} = queueData;
      $("previous").disabled = saving || offset === 0;
      $("next").disabled = saving || (total === null ? rows.length < size : offset + size >= total);
    }
    for (const el of $("queue").querySelectorAll("button")) el.disabled = saving;
  }

  function renderCoverage(status) {
    $("checkpoint").textContent = status.available ? "证据可见截至 " + utc(status.known_ms) : "证据暂不可用";
    const grid = node("div", null, "coverage-grid");
    for (const [key, name] of Object.entries(sources)) {
      const source = status.coverage?.[key] ?? {};
      const card = node("article");
      const header = node("header");
      header.append(node("h3", name), badge(source.status, coverageStates));
      const through = node("p", "覆盖截至 ");
      through.append(node("time", utc(source.through_ms)));
      const seen = node("p", "回执可见时间 ");
      seen.append(node("time", utc(source.seen_ms)));
      card.append(header, through, seen);
      grid.append(card);
    }
    $("coverage").replaceChildren(grid);
    if (status.available) {
      const volume = node("p", "已接收 " + count(status.batches) + " 批 · " + count(status.records) + " 条记录", "ingest");
      $("coverage").append(volume);
    }
    if (status.native_iam) {
      const source = status.native_iam;
      const failed = source.failed_at_ms != null;
      const health = node("p", failed
        ? "Keycloak 待补窗口 " + utc(source.failed_from_ms) + " 至 " + utc(source.failed_until_ms)
        : "Keycloak 已核对至 " + utc(source.through_ms)
        , failed ? "notice" : "ingest");
      if (source.failure_count) health.append(" · 采集失败记录 " + count(source.failure_count) + " 次");
      $("coverage").append(health);
    }
  }

  function renderSummary(counts) {
    const list = node("dl", null, "metrics");
    for (const [key, name] of Object.entries(states)) {
      const row = node("div");
      row.append(node("dt", name), node("dd", count(counts?.[key])));
      list.append(row);
    }
    $("summary").replaceChildren(list);
  }

  function renderQueue() {
    if (!queueData) return;
    const {rows, size, total, available} = queueData;
    $("queue-range").textContent = total === null ? "本页 " + count(rows.length) + " 件" : "共 " + count(total) + " 件";
    const list = node("ul", null, "case-list");
    for (const row of rows) {
      const item = node("li");
      const pick = button("");
      pick.dataset.case = row.id;
      pick.setAttribute("aria-pressed", String(row.id === selected));
      const line = node("span", null, "case-line");
      line.append(node("span", display(row.subject) + " → " + display(row.asset), "case-title"), badge(row.state, states));
      pick.append(line, node("span", label(classes, row.classification) + " · 优先级 " + display(row.priority), "case-meta"),
        node("span", utc(row.event_ms), "case-meta"));
      pick.addEventListener("click", () => void selectCase(row.id));
      item.append(pick);
      list.append(item);
    }
    const empty = available ? "当前筛选条件下没有案件。" : "案件数据暂不可用。";
    $("queue").replaceChildren(rows.length ? list : node("p", empty, "empty"));
    $("pager").hidden = offset === 0 && (total === null ? rows.length < size : total <= size);
    $("page").textContent = "第 " + count(1 + Math.floor(offset / size)) + " 页";
    updateControls();
  }

  async function loadQueue(version) {
    const query = new URLSearchParams({offset: String(offset)});
    if ($("state-filter").value) query.set("state", $("state-filter").value);
    if ($("class-filter").value) query.set("classification", $("class-filter").value);
    $("queue").setAttribute("aria-busy", "true");
    try {
      const data = await request(tenantPath() + "/cases?" + query);
      if (version !== viewVersion) return;
      if (!Array.isArray(data?.cases) || !data.counts) throw new Error("Invalid queue response");
      const counts = Object.keys(states).map(key => data.counts[key]);
      const inferredTotal = !query.has("state") && !query.has("classification")
        && counts.every(value => Number.isSafeInteger(value) && value >= 0)
        ? counts.reduce((sum, value) => sum + value, 0) : null;
      queueData = {
        rows: data.cases,
        size: Number.isInteger(data.page_size) && data.page_size > 0 ? data.page_size : 40,
        total: Number.isInteger(data.total) ? data.total : inferredTotal,
        available: data.available !== false,
      };
      renderSummary(data.counts);
      renderQueue();
    } finally {
      if (version === viewVersion) $("queue").removeAttribute("aria-busy");
    }
  }

  async function loadWorkspace({clear = true, retain = false} = {}) {
    if (!tenant) return;
    if (clear) {
      queueData = null;
      if (!retain) {
        detailVersion++;
        selected = null;
        $("detail").replaceChildren(node("p", "选择案件以查看证据和复核记录。", "empty"));
      }
      $("queue").replaceChildren(node("p", "正在读取案件…", "empty"));
      $("pager").hidden = true;
      $("queue-range").textContent = "";
    }
    notice("");
    const version = ++viewVersion;
    const paths = [
      ["证据覆盖", request(tenantPath() + "/status").then(data => {
        if (version === viewVersion) renderCoverage(data);
      })],
      ["案件队列", loadQueue(version)],
    ];
    const results = await Promise.allSettled(paths.map(([, work]) => work));
    if (version !== viewVersion) return;
    const failures = results.flatMap((result, index) => result.status === "rejected" ? [[index, result.reason]] : []);
    if (failures.some(([, error]) => error.status === 401)) {
      expire();
      return;
    }
    for (const [index] of failures) {
      if (index === 0) {
        $("checkpoint").textContent = "";
        $("coverage").replaceChildren(node("p", "无法读取证据覆盖。", "empty"));
      } else if (!queueData) {
        $("queue").replaceChildren(node("p", "无法读取案件队列。", "empty"));
        $("summary").replaceChildren(node("p", "无法读取复核统计。", "empty"));
      }
    }
    if (failures.length) notice(failures.map(([index, error]) =>
      paths[index][0] + " · " + errorText(error, "读取失败，请刷新重试。")).join(" / "));
  }

  function switchTenant(name) {
    tenant = tenants.find(item => item.tenant === name);
    if (!tenant) return;
    offset = 0;
    $("context").textContent = tenant.tenant + " · " + label(roles, tenant.role);
    $("state-filter").value = "";
    $("class-filter").value = "";
    $("checkpoint").textContent = "";
    $("coverage").replaceChildren(node("p", "正在读取证据覆盖…", "empty"));
    $("summary").replaceChildren(node("p", "正在读取复核统计…", "empty"));
    void loadWorkspace();
  }

  async function session() {
    const version = ++sessionVersion;
    gate("正在验证会话…", false, false);
    try {
      const data = await request("/api/session");
      if (version !== sessionVersion) return;
      if (!data?.authenticated) {
        const failed = new URLSearchParams(location.search).get("login") === "failed";
        gate(failed ? "登录未完成，请重新登录。" : "请使用已授权的企业账号登录。", true, false);
        return;
      }
      tenants = (Array.isArray(data.tenants) ? data.tenants : [])
        .filter(item => typeof item?.tenant === "string" && Object.hasOwn(roles, item.role));
      if (!tenants.length) {
        gate("已登录的账号没有可访问的租户。", false, true);
        $("account").hidden = false;
        $("tenant").parentElement.hidden = true;
        $("user").textContent = display(data.user);
        return;
      }
      options($("tenant"), tenants.map(item => [item.tenant, item.tenant]));
      $("tenant").parentElement.hidden = false;
      $("user").textContent = display(data.user);
      $("gate").hidden = true;
      $("workspace").hidden = false;
      $("account").hidden = false;
      switchTenant(tenants[0].tenant);
    } catch (error) {
      if (version === sessionVersion) {
        gate(error.status === 401 ? "请使用已授权的企业账号登录。" : "暂时无法验证会话。", true, true);
      }
    }
  }

  function facts(entries) {
    const list = node("dl", null, "facts");
    for (const [key, value] of entries) {
      const row = node("div");
      row.append(node("dt", key), node("dd", display(value)));
      list.append(row);
    }
    return list;
  }

  function section(title) {
    const result = node("section", null, "detail-section");
    result.append(node("h3", title));
    return result;
  }

  function table(columns, rows, labelText) {
    const frame = node("div", null, "table-frame");
    const grid = node("table");
    grid.setAttribute("aria-label", labelText);
    const head = grid.createTHead().insertRow();
    for (const title of columns) {
      const th = node("th", title);
      th.scope = "col";
      head.append(th);
    }
    const body = grid.createTBody();
    for (const row of rows) {
      const line = body.insertRow();
      for (const value of row) line.insertCell().textContent = display(value);
    }
    frame.append(grid);
    return frame;
  }

  function references(title, columns, rows) {
    const item = node("details", null, "refs");
    item.append(node("summary", title + "（" + rows.length + "）"),
      rows.length ? table(columns, rows, title) : node("p", "本修订没有对应记录。", "muted"));
    return item;
  }

  function edges(title, rows = []) {
    return references(title, ["引用 ID", "来源", "起点", "终点", "发生时间", "可见时间"],
      rows.map(row => [row.id, label(sources, row.source), row.src, row.dst, utc(row.event_ms), utc(row.seen_ms)]));
  }

  function coverageRows(evidence) {
    return Object.values(evidence.coverage_refs ?? {}).flat();
  }

  function ids(values = []) {
    return values.join("、") || "无";
  }

  function evidenceIds(evidence) {
    return new Set([evidence.id, ...(evidence.path ?? []).map(row => row.id),
      ...(evidence.withdrawn_edges ?? []).map(row => row.id), ...coverageRows(evidence).map(row => row.id),
      ...(evidence.baseline_refs ?? []), ...(evidence.conflict_refs ?? [])].filter(Boolean));
  }

  function conclusions(evidence) {
    return [
      ["评估结论", label(classes, evidence.classification)], ["授权重建", label(authz, evidence.authorization)],
      ["行为判断", label(behavior, evidence.behavior)], ["优先级", evidence.priority],
      ["缺失来源", ids(evidence.missing_sources?.map(source => label(sources, source)))],
    ];
  }

  function revision(entry, current, nativeRefs) {
    const evidence = entry.evidence;
    const item = node("details", null, "revision");
    item.open = current;
    const body = node("div", null, "revision-body");
    body.append(facts([
      ...conclusions(evidence), ["证据可见截至", utc(evidence.known_ms)], ["访问事件 ID", evidence.id],
      ["访问发生时间", utc(evidence.event_ms)], ["行为基线引用 ID", ids(evidence.baseline_refs)],
      ["冲突引用 ID", ids(evidence.conflict_refs)], ["快照 SHA-256", entry.sha256],
    ]), edges("授权路径证据", evidence.path), edges("已撤销关系证据", evidence.withdrawn_edges),
    references("来源覆盖回执", ["引用 ID", "来源", "覆盖截至时间", "可见时间"],
      coverageRows(evidence).map(row => [row.id, label(sources, row.source), utc(row.through_ms), utc(row.seen_ms)])));
    const citations = evidenceIds(evidence);
    const sourceEvents = nativeRefs.filter(row => citations.has(row.edge_id));
    if (sourceEvents.length) {
      body.append(references("Keycloak 原生事件", ["原生事件 ID", "类型", "操作", "发生时间", "关系引用"],
        sourceEvents.map(row => [row.native_event_id, row.resource_type, row.operation, utc(row.event_ms), row.edge_id])));
    }
    item.append(node("summary", "修订 " + entry.revision + (current ? " · 当前" : "")), body);
    return item;
  }

  function comparison(current, earlier) {
    const result = node("div");
    const oldIds = evidenceIds(earlier.evidence);
    const newIds = evidenceIds(current.evidence);
    const before = [...conclusions(earlier.evidence), ["证据可见截至", utc(earlier.evidence.known_ms)]];
    const after = [...conclusions(current.evidence), ["证据可见截至", utc(current.evidence.known_ms)]];
    result.append(table(["字段", "修订 " + earlier.revision, "修订 " + current.revision],
      before.map(([name, value], index) => [name, value, after[index][1]]), "修订对比"),
    facts([["新增引用", ids([...newIds].filter(id => !oldIds.has(id)))],
      ["移出引用", ids([...oldIds].filter(id => !newIds.has(id)))]]));
    return result;
  }

  function checkCase(record, id) {
    if (record?.id !== id || !Array.isArray(record.revisions) || !Array.isArray(record.reviews)) {
      throw new Error("Invalid case response");
    }
  }

  function showCase(record, path, version, {message = "", draft = ""} = {}) {
    const info = section("案件信息");
    info.append(facts([
      ["主体", record.subject], ["资源", record.asset], ["访问时间", utc(record.event_ms)],
      ["评估结论", label(classes, record.classification)], ["复核状态", label(states, record.state)],
      ["当前修订", record.revision], ["复核版本", record.review_version], ["案件 ID", record.id],
    ]));
    const revisions = [...record.revisions].sort((left, right) => right.revision - left.revision);
    const current = revisions.find(item => item.revision === record.revision);
    const history = section("复核历史");
    if (record.reviews.length) {
      const list = node("ol", null, "history");
      for (const row of [...record.reviews].reverse()) {
        const item = node("li");
        const metadata = [label(states, row.state), "修订 " + row.revision, "复核版本 " + row.review_version,
          row.actor, row.created_at].filter(Boolean);
        item.append(node("span", metadata.join(" · "), "muted"), node("p", display(row.note)));
        list.append(item);
      }
      history.append(list);
    } else {
      history.append(node("p", "暂无复核记录。", "muted"));
    }
    const evidence = section("证据修订");
    for (const item of revisions) evidence.append(revision(item, item === current, record.native_refs ?? []));
    if (!revisions.length) evidence.append(node("p", "暂无证据修订。", "muted"));
    const panels = [info, evidence, history];

    if (current && revisions.length > 1) {
      const other = revisions.filter(item => item !== current);
      const field = node("label", "选择历史修订", "compare-field");
      const select = node("select");
      options(select, other.map(item => [item.revision, "修订 " + item.revision]));
      field.append(select);
      const compare = section("修订对比");
      const content = node("div");
      content.replaceChildren(...comparison(current, other[0]).children);
      compare.append(field, content);
      select.addEventListener("change", () => {
        const earlier = other.find(item => String(item.revision) === select.value);
        content.replaceChildren(...comparison(current, earlier).children);
      });
      panels.splice(1, 0, compare);
    }

    if (tenant.role === "reviewer") {
      const actions = node("div", null, "actions");
      const download = button("导出证据包");
      const downloadStatus = node("span", "", "feedback");
      downloadStatus.setAttribute("role", "status");
      download.addEventListener("click", async () => {
        download.disabled = true;
        try {
          const result = await request(path + "/export", undefined, true);
          if (version !== detailVersion) return;
          const url = URL.createObjectURL(result);
          const link = node("a");
          link.href = url;
          link.download = "access-case-" + record.id.replace(/[^A-Za-z0-9_.-]/g, "_") + ".json";
          link.click();
          setTimeout(() => URL.revokeObjectURL(url), 1000);
          downloadStatus.textContent = "";
        } catch (error) {
          if (version !== detailVersion) return;
          if (error.status === 401) expire();
          else downloadStatus.textContent = errorText(error, "暂时无法导出证据包。");
        } finally {
          download.disabled = false;
        }
      });
      actions.append(download, downloadStatus);
      info.append(actions);

      const review = section("记录复核");
      const form = node("form", null, "review-form");
      const field = node("label", "复核备注（1–400 字符）");
      const note = node("textarea");
      note.rows = 3;
      note.required = true;
      note.maxLength = 400;
      note.value = draft;
      field.append(note);
      const controls = node("div", null, "actions");
      const follow = button("标为待跟进");
      const done = button("标为已复核", "primary");
      const canReview = current && ["allowed", "no_path"].includes(current.evidence.authorization)
        && record.classification !== "coverage_gap";
      done.disabled = !canReview;
      follow.disabled = !current;
      const feedback = node("p", message || (canReview ? "" : "需要完整的授权证据才能标为已复核。"), "feedback");
      feedback.setAttribute("role", "status");
      controls.append(follow, done);
      form.append(field, controls, feedback);
      form.addEventListener("submit", event => event.preventDefault());
      review.append(form);
      panels.splice(panels.length - 1, 0, review);

      async function save(state) {
        if (!current || saving || (state === "reviewed" && !canReview)) return;
        const value = note.value.trim();
        if (!value || value.includes("\0")) {
          feedback.textContent = "请输入有效的复核备注。";
          note.focus();
          return;
        }
        saving = true;
        note.disabled = follow.disabled = done.disabled = true;
        feedback.textContent = "正在保存复核…";
        updateControls();
        try {
          const updated = await request(path + "/review", {
            revision: record.revision, review_version: record.review_version, state, note: value,
          });
          if (version !== detailVersion) return;
          checkCase(updated, record.id);
          await loadWorkspace({retain: true});
          if (version !== detailVersion) return;
          saving = false;
          showCase(updated, path, version, {message: "复核记录已保存。"});
        } catch (error) {
          if (version !== detailVersion) return;
          if (error.status === 401) expire();
          else if ([409, 422].includes(error.status)) {
            saving = false;
            const message = error.status === 409
              ? "案件版本已变化。请核对最新证据后再保存。"
              : errorText(error, "请核对最新证据与备注后再保存。");
            await selectCase(record.id, {message, draft: note.value});
            if (tenant) await loadWorkspace({retain: true});
          } else {
            feedback.textContent = errorText(error, "暂时无法保存复核，请重试。");
          }
        } finally {
          if (version === detailVersion) {
            saving = false;
            note.disabled = follow.disabled = false;
            done.disabled = !canReview;
          }
          updateControls();
        }
      }

      follow.addEventListener("click", () => void save("follow_up"));
      done.addEventListener("click", () => void save("reviewed"));
    }
    $("detail").replaceChildren(...panels);
  }

  async function selectCase(id, state) {
    if (!tenant || saving) return;
    const version = ++detailVersion;
    selected = id;
    for (const item of $("queue").querySelectorAll("button")) {
      item.setAttribute("aria-pressed", String(item.dataset.case === selected));
    }
    $("detail").replaceChildren(node("p", "正在读取案件详情…", "empty"));
    const path = tenantPath() + "/cases/" + routeId(id);
    try {
      const result = await request(path);
      if (version !== detailVersion) return;
      checkCase(result, id);
      showCase(result, path, version, state);
    } catch (error) {
      if (version !== detailVersion) return;
      if (error.status === 401) expire();
      else {
        const feedback = node("p", errorText(error, "无法读取案件详情。"), "empty");
        const retry = button("重新读取");
        const group = node("div", null, "detail-section");
        retry.addEventListener("click", () => void selectCase(id, state));
        group.append(retry);
        $("detail").replaceChildren(feedback, group);
      }
    }
  }

  async function logout() {
    const version = ++sessionVersion;
    $("logout").disabled = true;
    try {
      await request("/auth/logout", {});
      if (version === sessionVersion) {
        tenants = [];
        gate("已退出登录。", true, false);
        $("sign-in").focus();
      }
    } catch (error) {
      if (version !== sessionVersion) return;
      if (error.status === 401) expire();
      else if (!$("workspace").hidden) notice(errorText(error, "暂时无法退出登录，请重试。"));
      else $("gate-message").textContent = errorText(error, "暂时无法退出登录，请重试。");
    } finally {
      $("logout").disabled = false;
    }
  }

  options($("state-filter"), [["", "全部状态"], ...Object.entries(states)]);
  options($("class-filter"), [["", "全部结论"], ...Object.entries(classes)]);
  for (const id of ["state-filter", "class-filter"]) {
    $(id).addEventListener("change", () => {
      offset = 0;
      void loadWorkspace();
    });
  }
  $("tenant").addEventListener("change", event => switchTenant(event.target.value));
  $("refresh").addEventListener("click", () => {
    void loadWorkspace({retain: true});
    if (selected) void selectCase(selected);
  });
  $("previous").addEventListener("click", () => {
    if (!queueData) return;
    offset = Math.max(0, offset - queueData.size);
    void loadWorkspace();
  });
  $("next").addEventListener("click", () => {
    if (!queueData) return;
    offset += queueData.size;
    void loadWorkspace();
  });
  $("logout").addEventListener("click", () => void logout());
  $("session-retry").addEventListener("click", () => void session());
  window.addEventListener("pageshow", event => {
    if (event.persisted) void session();
  });
  void session();
})();
