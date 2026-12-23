(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  if (!window.reviewSnapshot) {
    document.querySelector("main").textContent = "回放数据缺失，请运行 scripts/build_review_view.py。";
    return;
  }
  const { cases, budgets } = window.reviewSnapshot;
  const classes = {
    permission_drift: "权限偏差",
    alignment_unknown: "证据不足",
    aligned_access: "授权一致",
    blocked_access: "访问被拒",
  };
  const values = {
    unknown: "未知",
    no_path: "未找到有效路径",
    allowed: "允许",
    denied: "拒绝",
    read: "读取成功",
  };
  const kinds = {
    withdrawal: "撤权记录",
    coverage: "覆盖水位",
    authorization_path: "候选授权",
    privilege_probe: "权限探针",
    audit: "数据库审计",
    request_receipt: "应用回执",
  };
  const origins = { catalog: "目录", iam: "IAM", postgres: "PostgreSQL", request: "应用" };
  const titles = {
    "finance-drift": "退组后读取",
    "finance-denied": "数据库拒绝",
    "finance-unbound": "缺少应用回执",
    "finance-aligned": "重新授权后读取",
  };
  const fmt = (n) => n.toLocaleString("zh-CN");
  const pct = (n) => (100 * n).toFixed(2) + "%";
  const fact = (k, v) => `<div class="fact"><span class="muted">${k}</span><strong>${v}</strong></div>`;
  const stats = (items) =>
    items
      .map(([name, n, color]) => `<div><span>${name}</span><b class="${color || ""}">${n}</b></div>`)
      .join("");
  function toggle(ids, active) {
    for (const id of ids) $(id).setAttribute("aria-pressed", id === active);
  }
  const views = ["v3", "shared", "lanl", "routing"];
  function show(view) {
    $("session").hidden = view !== "shared";
    $("cases").hidden = view !== "v3";
    $("queues").hidden = view !== "lanl";
    $("routing-view").hidden = view !== "routing";
    toggle(views, view);
  }
  const defaultCase = "finance-drift";
  let chosen = defaultCase, version = 1;
  const number = (item) => String(item.report_index + 1).padStart(2, "0");
  function caseRoute() {
    const selected = cases.find((item) => item.id === chosen);
    return (version ? "v3" : "v3-first") + (chosen === defaultCase ? "" : "/" + number(selected));
  }
  function saveSelection() {
    history.replaceState(null, "", "#" + caseRoute());
  }
  for (const id of views)
    $(id).onclick = () => {
      show(id);
      location.hash = id === "v3" ? caseRoute() : id;
    };
  window.onhashchange = () => {
    const route = location.hash.slice(1);
    const match = /^v3(-first)?(?:\/(\d{2}))?$/.exec(route);
    const view = views.includes(route) ? route : "v3";
    show(view);
    if (view === "v3") {
      version = match?.[1] ? 0 : 1;
      const target = cases.find((item) => number(item) === match?.[2])?.id || defaultCase;
      if (target !== chosen) $("filter").value = "all";
      chosen = target;
      renderCases();
    }
  };
  function renderVersionCompare(item) {
    const panel = $("version-compare");
    const content = $("version-diff");
    $("drift-lab-link").hidden = !version || item.id !== defaultCase;
    panel.hidden = !version;
    if (!version) {
      panel.open = false;
      content.replaceChildren();
      return;
    }
    const [first, recovered] = item.versions;
    const metrics = [
      ["classification", "研判结论", classes],
      ["iam_authorization", "IAM 授权", values],
      ["db_outcome", "数据库访问结果", values],
      ["db_permission", "数据库角色权限", values],
    ];
    const offset = (revision) => "+" + (revision.known_ms - item.occurred) + " ms";
    content.innerHTML =
      '<table class="diff-table">' +
      "<caption>以查询发生为 0 ms，列标题显示各版证据截止时点。</caption>" +
      '<thead><tr><th scope="col">证据项</th>' +
      '<th scope="col">首次取证<small>' +
      offset(first) +
      "</small></th>" +
      '<th scope="col">补齐后<small>' +
      offset(recovered) +
      "</small></th></tr></thead>" +
      "<tbody>" +
      metrics
        .map(([key, label, labels]) => {
          const after = labels[recovered[key]];
          const changed = item.changes.changed.includes(key);
          return (
            '<tr><th scope="row">' +
            label +
            "</th><td>" +
            labels[first[key]] +
            "</td>" +
            (changed
              ? '<td class="diff-changed">' + after + "<small>有变化</small></td>"
              : "<td>" + after + "</td>") +
            "</tr>"
          );
        })
        .join("") +
      "</tbody></table>";
  }
  const relations = { membership: "成员关系", assigned: "角色分配", permits: "目录许可" };
  const reading = {
    withdrawal: "业务授权发生了撤销。还要查有没有其他授权路径，以及相关来源是否收齐。",
    coverage: "水位标记已确认收齐的最后时点。整体覆盖以成员关系、角色分配和目录许可中的最早水位为准。",
    authorization_path: "这条记录参与还原访问时的业务授权关系。完整资格需要沿着有效路径一起核对。",
    privilege_probe: "探针检查数据库角色在目标表上的许可。单看探针无法确认员工读到了数据。",
    audit: "数据库记录了本次语句。以这个时刻为零点，再查应用回执和角色权限。",
    request_receipt: "应用回执记录请求的实际结果。与审计、角色和请求身份对齐后，才能归到具体业务操作。",
  };

  // Only the selected revision supplies evidence. A fixed zero marker remains
  // visible even if a source has no evidence on one side of the read.
  function showRuler(box, events, occurred, relative) {
    const rows = Array.from(events, ([key, labels]) => {
      const [time, kind, source, seen] = JSON.parse(key);
      return { time, kind, source, seen, labels };
    }).sort((a, b) => a.time - b.time);
    if (!rows.length) return;
    const offsets = rows.map((row) => row.time - occurred);
    const start = Math.min(0, ...offsets);
    const end = Math.max(0, ...offsets);
    const x = (offset) => (start === end ? 50 : 4 + (92 * (offset - start)) / (end - start));
    const zero = x(0);
    const ruler = document.createElement("div");
    ruler.className = "ruler";
    ruler.setAttribute("role", "group");
    ruler.setAttribute("aria-label", "按毫秒绘制，选择证据了解作用");
    ruler.style.setProperty("--zero", zero + "%");
    const header = document.createElement("div");
    header.className = "ruler-label";
    header.innerHTML = "<span>来源与证据</span><span>查询时刻为 0</span><span>相对时间</span>";
    ruler.append(header);
    const legend = document.createElement("p");
    legend.className = "reading";
    legend.setAttribute("aria-live", "polite");
    const controls = rows.map((event) => {
      const { time, kind, source, labels } = event;
      const count = labels.length;
      const row = document.createElement("button");
      row.className = "moment";
      row.type = "button";
      row.dataset.kind = kind;
      const mark = x(time - occurred);
      row.style.setProperty("--left", Math.min(zero, mark) + "%");
      row.style.setProperty("--width", Math.abs(mark - zero) + "%");
      row.style.setProperty("--mark", mark + "%");
      row.innerHTML =
        '<span class="moment-name"><small></small><span></span></span>' +
        '<span class="lane" aria-hidden="true"><i></i></span><code></code>';
      row.querySelector("small").textContent = origins[source] || source;
      row.querySelector(".moment-name span").textContent =
        (kinds[kind] || kind) + (count > 1 ? " × " + count : "");
      row.querySelector("code").textContent = relative(time);
      row.onclick = () => select(row, event);
      ruler.append(row);
      return row;
    });
    function select(button, { kind, seen, labels }) {
      for (const control of controls) {
        control.classList.toggle("focus-event", control === button);
        control.setAttribute("aria-pressed", String(control === button));
      }
      const caption = document.createElement("strong");
      caption.textContent = (labels[0] ? labels.join("、") : "本次查询记录") +
        " · " + relative(seen) + " 可见";
      legend.replaceChildren(caption, reading[kind] || "核对来源与本次访问的时间关系。");
    }
    const audit = Math.max(
      0,
      rows.findIndex((row) => row.kind === "audit"),
    );
    select(controls[audit], rows[audit]);
    box.append(ruler, legend);
  }

  function renderCases() {
    const counts = (key) => cases.filter((c) => c.versions[version].classification === key).length;
    $("summary").innerHTML = stats([
      ["权限偏差", counts("permission_drift"), "bad"],
      ["授权一致", counts("aligned_access"), "good"],
      ["访问被拒", counts("blocked_access")],
      ["证据不足", counts("alignment_unknown")],
    ]);
    for (const cell of $("summary").children) {
      const value = Number(cell.querySelector("b").textContent);
      const ticks = document.createElement("span");
      ticks.className = "signal";
      ticks.setAttribute("aria-hidden", "true");
      cell.title =
        "当前版本共 " +
        cases.length +
        " 条，其中 " +
        value +
        " 条" +
        cell.firstElementChild.textContent;
      for (let i = 0; i < cases.length; i++) {
        const tick = document.createElement("i");
        if (i < value) tick.className = "on";
        ticks.append(tick);
      }
      cell.append(ticks);
    }
    $("filter").disabled = !version;
    if (!version) $("filter").value = "all";
    const list = cases
      .filter((item) => {
        if (!version) return true;
        if ($("filter").value === "changed") return item.changes.changed.includes("classification");
        return $("filter").value !== "unknown" || item.versions[1].classification === "alignment_unknown";
      })
      .sort((a, b) => Number(a.id.startsWith("baseline")) - Number(b.id.startsWith("baseline")));
    if (!list.some((c) => c.id === chosen)) chosen = list[0].id;
    $("list").replaceChildren();
    for (const item of list) {
      const button = document.createElement("button");
      button.className = "entry";
      button.setAttribute("aria-pressed", item.id === chosen);
      const name = document.createElement("span");
      const alias = "访问 " + number(item);
      name.textContent = version ? titles[item.id] || "基线读取 " + item.id.split("-")[1] : alias;
      const code = document.createElement("small");
      code.textContent = version ? item.id : "首次取证";
      name.append(code);
      const state = document.createElement("span");
      const key = item.versions[version].classification;
      state.textContent = classes[key];
      state.dataset.verdict = key;
      if (key === "permission_drift") state.className = "bad";
      button.append(name, state);
      button.onclick = () => {
        chosen = item.id;
        saveSelection();
        renderCases();
        $("list").querySelector("[aria-pressed=true]").focus({ preventScroll: true });
      };
      $("list").append(button);
    }
    const item = list.find((c) => c.id === chosen);
    const selected = $("list").querySelector("[aria-pressed=true]");
    if (updateSwipeHint()) {
      $("list").scrollLeft = selected.offsetLeft - $("list").firstElementChild.offsetLeft;
    }
    const v = item.versions[version];
    toggle(["first", "last"], version ? "last" : "first");
    $("caseTitle").textContent = version ? item.id : "访问 " + number(item);
    $("digest").textContent = v.sha256;
    $("audit-digest").textContent = item.audit_sha256;
    $("location").textContent =
      `postgres-native.json#/cases/${item.postgres_index}\n` +
      `alignment.json#/cases/${item.report_index}/revisions/${version}`;
    const relative = (ms) => (ms > item.occurred ? "+" : "") + (ms - item.occurred) + " ms";
    $("cutoff").textContent = "取证截止 " + relative(v.known_ms);
    const box = $("decision");
    box.innerHTML =
      `<div class="note"><strong>${classes[v.classification]}</strong><p></p></div>` +
      '<div class="case-facts">' +
      fact("IAM 授权", values[v.iam_authorization]) +
      fact("角色表权限", values[v.db_permission]) +
      fact("访问结果", values[v.db_outcome]) + "</div>";
    box.querySelector(".note").dataset.verdict = v.classification;
    box.querySelector("p").textContent = v.reason;
    if (version) {
      const prior = document.createElement("small");
      prior.textContent = item.changes.changed.includes("classification")
        ? "首次取证 · " + classes[item.versions[0].classification]
        : "与首次取证一致";
      box.querySelector(".note strong").append(prior);
    }
    renderBasis(box, item, v, relative);
    box.insertAdjacentHTML("beforeend", "<h3>证据时间轴<small>点选一行查看依据</small></h3>");
    const events = new Map();
    for (const [time, kind, source, seen, relation] of v.events) {
      const key = JSON.stringify([time, kind, source, seen]);
      if (!events.has(key)) events.set(key, []);
      events.get(key).push(relations[relation]);
    }
    showRuler(box, events, item.occurred, relative);
    renderVersionCompare(item);
  }

  function renderBasis(box, item, v, relative) {
    const title = document.createElement("h3");
    title.textContent = version ? "复核依据" : "首次取证依据";
    const zero = document.createElement("small");
    zero.textContent = "查询发生于 0 ms";
    title.append(zero);
    const list = document.createElement("dl");
    list.className = "basis";
    const row = (name, text, tone) => {
      const label = document.createElement("dt");
      label.textContent = name;
      const value = document.createElement("dd");
      value.textContent = text;
      if (tone) value.className = tone;
      list.append(label, value);
    };
    const end = (revision) => Math.min(...Object.values(revision.coverage));
    const reached = end(v) >= item.occurred;
    const old = item.versions[0];
    const coverage = version
      ? relative(end(old)) + " → " + relative(end(v))
      : (reached ? "已至 " : "仅至 ") + relative(end(v));
    row("覆盖范围", coverage + (reached ? "，已覆盖查询时点。" : "，尚未覆盖查询时点。"),
        reached ? "covered" : "gap");
    if (version) {
      const { membership, unchanged } = item.changes;
      for (const event of membership) {
        const action = event.operation === "remove" ? "退组" : "入组";
        row("新增依据", `${relative(event.event_ms)} ${action}，记录在 ${relative(event.seen_ms)} 才可见。`);
      }
      if (!membership.length) row("新增依据", "覆盖水位推进，查询时的授权路径未变。");
      row("未变事实", unchanged.map((kind) => kinds[kind]).join("、") + "均沿用首次取证记录。");
      if (v.later_membership.length) {
        const later = v.later_membership.map(([time, op]) =>
          relative(time) + (op === "add" ? " 入组" : " 退组")).join("、");
        row("查询之后", later + "，不改变查询时的授权。");
      }
    } else if (!reached) {
      row("待补证据", "需补齐成员关系、角色分配和目录许可，才能核实查询时的授权。");
    } else {
      row("已知依据", "三类关系已覆盖查询时点，可核对当时的授权路径。");
    }
    if (v.missing.length) {
      row("仍缺证据", "缺少" + v.missing.map((kind) => kinds[kind]).join("、") +
        "，无法确认请求结果。", "gap");
    }
    box.append(title, list);
  }

  function updateSwipeHint() {
    const list = $("list");
    const scrollable = list.scrollWidth > list.clientWidth;
    document.querySelector(".swipe-hint").hidden = !scrollable;
    return scrollable;
  }
  new ResizeObserver(updateSwipeHint).observe($("list"));
  $("filter").onchange = () => {
    renderCases();
    saveSelection();
  };
  for (const [index, id] of ["first", "last"].entries()) {
    $(id).onclick = () => {
      version = index;
      saveSelection();
      renderCases();
    };
  }
  const partitions = ["reference", "holdout"];
  const budgetButtons = $("budget-options").querySelectorAll("button");
  let budget = 100;
  let partition = "holdout";
  let selectedDay = budgets[budget].partitions[partition].start_day;

  function renderDays() {
    toggle(partitions, partition);
    for (const button of budgetButtons)
      button.setAttribute("aria-pressed", Number(button.value) === budget);
    const { daily, partitions: summaries } = budgets[budget];
    const part = summaries[partition];
    const days = daily.filter((d) => d.partition === partition);
    $("totals").innerHTML = stats([
      ["认证事件", fmt(part.events)],
      part.fixed_selected === part.rolling_selected
        ? ["每种基线入选", fmt(part.fixed_selected)]
        : ["固定 / 滚动入选", `${fmt(part.fixed_selected)} / ${fmt(part.rolling_selected)}`],
      ["共同入选", fmt(part.shared_selected), "good"],
      ["合并 Jaccard", pct(part.pooled_jaccard)],
    ]);
    $("days").replaceChildren();
    for (const d of days) {
      const button = document.createElement("button");
      button.className = "day";
      button.setAttribute("aria-pressed", d.day === selectedDay);
      button.setAttribute("aria-label", `第 ${d.day} 天共同入选 ${d.shared_selected} 个`);
      button.innerHTML = `<span>第 ${d.day} 天</span><progress aria-hidden="true" value="${d.shared_selected}" max="${budget}"></progress><b>${d.shared_selected}</b>`;
      button.onclick = () => {
        selectedDay = d.day;
        renderDays();
        $("days").querySelector("[aria-pressed=true]").focus({ preventScroll: true });
      };
      $("days").append(button);
    }
    const d = days.find((day) => day.day === selectedDay);
    const union = d.fixed_selected + d.rolling_selected - d.shared_selected;
    const actualSelected = (count) =>
      count === budget ? count : `${count}（空余 ${budget - count} 个）`;
    $("day").innerHTML =
      `<h2>第 ${selectedDay} 天 · 名单构成</h2>` +
      fact("当天认证事件", fmt(d.events)) +
      fact("固定窗口候选 · 第 1–7 天", fmt(d.fixed_eligible)) +
      fact(`滚动窗口候选 · 第 ${d.day - 7}–${d.day - 1} 天`, fmt(d.rolling_eligible)) +
      `<h3>每日预算各 ${budget} 个</h3>` +
      fact("固定基线实际入选", actualSelected(d.fixed_selected)) +
      fact("滚动基线实际入选", actualSelected(d.rolling_selected)) +
      `<div id="fixed-only">${fact("仅固定基线入选", d.fixed_only_selected)}
        <div class="queue-reasons">
          ${fact("不在滚动候选池", d.fixed_only_ineligible)}
          ${fact("在滚动候选池，排名超出预算", d.fixed_only_below_cut)}
        </div>
      </div>` +
      fact("两份名单共同入选", d.shared_selected) +
      `<div id="rolling-only">${fact("仅滚动基线入选", d.rolling_only_selected)}
        <div class="queue-reasons">
          ${fact("不在固定候选池", d.rolling_only_ineligible)}
          ${fact("在固定候选池，排名超出预算", d.rolling_only_below_cut)}
        </div>
      </div>` +
      `<div class="note"><b>${pct(d.jaccard)}</b><br>当日 Jaccard = ${d.shared_selected} 个共同项 ÷ ${union} 个不同项。</div><p>只有成功认证记录，无法用重合程度判断哪套名单更准。</p>`;
  }

  for (const key of partitions)
    $(key).onclick = () => {
      partition = key;
      selectedDay = budgets[budget].partitions[key].start_day;
      renderDays();
    };
  for (const button of budgetButtons)
    button.onclick = () => {
      budget = Number(button.value);
      renderDays();
    };

  renderDays();
  const session = window.reviewSnapshot.session;
  const verified = session.observations.filter((r) => r.outcome === "read").length;
  $("session-stats").innerHTML = stats([
    ["业务身份", session.subjects],
    ["成功读取", session.actual_successful_reads],
    ["可确认归属", verified, "good"],
    ["归属未知", session.actual_successful_reads - verified, "bad"],
  ]);
  const states = {
    verified_locator: ["归属已确认", "请求标记唯一，原生审计行与预定顺序、会话、PID 和应用回执相符。"],
    duplicate_audit: [
      "标记重复",
      "第 3 次与第 4 次读取使用了相同标记。即使会话和 PID 一致，单靠这个标记也无法唯一定位第 3 次请求。",
    ],
    missing_audit: [
      "标记缺失",
      "第 4 次读取沿用了上一次的标记。数据库确实执行了查询，但找不到与本次请求标记匹配的审计行。",
    ],
  };
  function selectSlot(slot) {
    for (const button of $("slots").children)
      button.setAttribute("aria-pressed", Number(button.value) === slot);
    const r = session.observations.find((row) => row.slot === slot);
    const [label, reason] = states[r.status];
    const box = $("attribution");
    box.innerHTML =
      `<h2>第 ${slot} 次读取 · 身份 ${r.subject}</h2><div class="note"><strong>${label}</strong><p>${reason}</p></div>` +
      fact("应用回执", "执行成功") +
      fact("后端判定", r.outcome === "read" ? "已确认读取" : "未知") +
      fact("关联状态", `<code>${r.status}</code>`) +
      "<h3>同批审计的对照检查</h3>" +
      fact(
        "换成相邻的审计行",
        session.rechecked_controls.neighbor_locator === "binding_mismatch" ? "拒绝归属" : "需复核",
      ) +
      fact(
        "撤下应用回执",
        session.rechecked_controls.no_receipt === "missing_receipt" ? "保留未知" : "需复核",
      ) +
      fact("重投新增记录", session.replay_added);
    const versions = document.createElement("p");
    versions.textContent =
      "PostgreSQL " +
      session.postgres.split(" ")[0] +
      " · pgAudit " +
      session.pgaudit +
      " · CSV 与 JSON 结论一致";
    box.append(versions);
  }
  for (const r of session.observations) {
    const button = document.createElement("button");
    button.className = "entry";
    button.value = r.slot;
    button.innerHTML = `<span>第 ${r.slot} 次读取<small>业务身份 ${r.subject}</small></span><span class="${r.outcome === "read" ? "good" : "bad"}">${states[r.status][0]}</span>`;
    button.onclick = () => selectSlot(r.slot);
    $("slots").append(button);
  }
  selectSlot(3);

  function initRouting(snapshot) {
    $("routing-content").hidden = !snapshot;
    $("routing-empty").hidden = Boolean(snapshot);
    if (!snapshot) return;

    const strategies = {
      keyword: "规则 · 自由选源",
      agent: "模型 · 自由选源",
      keyword_first: "规则 · 数据库优先",
      agent_first: "模型 · 数据库优先",
    };
    const sources = {
      database: "数据库审计",
      authorization: "授权证据",
      identity: "身份映射",
      catalog: "资产目录",
    };
    const decisions = { drift: "权限偏差", allowed: "允许", denied: "拒绝", unknown: "未知" };
    const statuses = {
      observed: "已取得",
      unavailable: "来源不可用",
      invalid: "记录无效",
      source_request_failed: "来源请求失败",
      error: "选源失败",
    };
    const findings = {
      database: { allowed: "数据库允许访问", denied: "数据库拒绝访问" },
      authorization: { permit: "审批允许", deny: "审批拒绝" },
      identity: { matched: "映射符合当时岗位", obsolete: "仍使用旧映射" },
      catalog: { aligned: "分级有效", stale: "分级已过期" },
    };
    const routeErrors = {
      invalid_tool_call_count: "模型返回的调用次数无效",
      invalid_tool_call_shape: "模型返回的调用格式无效",
      invalid_tool_name_or_arguments: "模型返回的来源名称或参数无效",
    };
    const scopes = {
      native:
        "11 月原生退组案例，12 月按两个证据截止时点重放。首次 IAM 覆盖不足，数据库事实采用 V3 已核对的请求结果。",
      original: "历史构造题，12 月重新运行。",
      supplemental:
        "12 月新增的中英文构造题各半。规则仅匹配英文关键词，命中数相同时按固定来源顺序选择。",
    };
    const nativeTitles = {
      "finance-drift-r1": "首次取证 · 授权证据尚缺",
      "finance-drift-r2": "补齐后 · 已取得授权证据",
    };
    const setButtons = [...$("routing-sets").querySelectorAll("button")];
    const select = $("routing-case");
    const add = (parent, tag, content, className) => {
      const node = document.createElement(tag);
      if (className) node.className = className;
      node.textContent = content;
      parent.append(node);
      return node;
    };
    const card = (parent, key, title) => {
      const node = add(parent, "article", "", "card routing-card");
      node.dataset.strategy = key;
      add(node, "h3", title);
      return node;
    };
    const sourceName = (key) => sources[key] || key;
    let set = "native",
      reverse = false;
    const changes = snapshot.changes;
    const changeAt = (i) => changes.find((row) => row.group === set && row.index === i);
    const trialRows = () =>
      snapshot.sets[set].map((item, i) => {
        const alt = reverse && changeAt(i);
        return alt ? { ...item, results: alt.results } : item;
      });
    let diffIndex = 0;
    $("trial-diff").hidden = !changes.length;
    $("routing-model").textContent = snapshot.model;

    function renderQuestion() {
      const index = Number(select.value);
      const item = trialRows()[index];
      $("routing-question").textContent = item.question;
      const context = $("routing-context");
      context.replaceChildren();
      add(context, "span", "参考答案 · " + decisions[item.expected]);
      add(context, "span", "必需来源 · " + item.required.map(sourceName).join("、"));
      if (item.missing) {
        const label = set === "native" ? "本截止缺源" : "指定缺源";
        add(context, "span", `${label} · ${sourceName(item.missing)}`, "bad");
      }

      if (changeAt(index)) {
        const before = snapshot.sets[set][index].results;
        const after = changeAt(index).results;
        for (const [key, label] of Object.entries(strategies)) {
          if (before[key].grounded === after[key].grounded) continue;
          const badge = (r) => (r.grounded ? "有据" : "证据不足");
          add(
            context,
            "span",
            label + "　首轮" + badge(before[key]) + " → 复测" + badge(after[key]),
            "bad",
          );
        }
      }
      const traces = $("routing-traces");
      traces.replaceChildren();
      for (const [key, title] of Object.entries(strategies)) {
        const result = item.results[key];
        const panel = card(traces, key, title);
        add(panel, "strong", decisions[result.decision], "routing-decision");
        const flags = add(panel, "div", "", "routing-flags");
        add(flags, "span", result.exact ? "答案一致" : "答案不一致", result.exact ? "good" : "bad");
        add(flags, "span", result.grounded ? "有据" : "证据不足", result.grounded ? "good" : "bad");
        add(
          panel,
          "p",
          `查源 ${result.source_calls} 次 · 模型调用 ${result.model_calls} 次`,
          "routing-counts",
        );

        const steps = add(panel, "ol", "", "routing-steps");
        for (const step of result.trace) {
          const entry = add(steps, "li", "");
          const status = statuses[step.status] || step.status;
          add(entry, "strong", step.source ? `${sourceName(step.source)} · ${status}` : status);
          if (step.fact) {
            let description = findings[step.source]?.[step.fact] || step.fact;
            if (set === "native") {
              if (step.source === "authorization" && step.fact === "deny")
                description = "访问时未找到有效授权路径";
              if (step.source === "database" && step.fact === "allowed")
                description = "已核对请求读取成功";
            }
            const evidence = add(entry, "p", description);
            evidence.dataset.fact = step.fact;
          }
          if (step.error) add(entry, "p", routeErrors[step.error] || step.error);
        }
        if (!result.trace.length) add(steps, "li", "无查源记录");

        if (!result.grounded) {
          const omissions = [];
          for (const source of item.required) {
            const attempts = result.trace.filter((step) => step.source === source);
            const name = sourceName(source);
            if (!attempts.length) {
              omissions.push("未查" + name);
            } else if (source === item.missing) {
              if (!attempts.some((step) => step.status === "unavailable"))
                omissions.push("未确认" + name + "缺失");
            } else if (!attempts.some((step) => step.status === "observed")) {
              omissions.push("未取得" + name + "的证据");
            }
          }
          add(panel, "p", omissions.join("；") || "查源记录未满足取证判定。", "routing-omission bad");
        }
      }
    }

    function renderSet(index = 0) {
      toggle(["trial-main", "trial-reverse"], reverse ? "trial-reverse" : "trial-main");
      const items = trialRows();
      for (const button of setButtons) button.setAttribute("aria-pressed", button.value === set);
      $("routing-scope").textContent = `${items.length} 题 · ${scopes[set]}`;
      const summary = $("routing-summary");
      summary.replaceChildren();
      for (const [key, title] of Object.entries(strategies)) {
        const results = items.map((item) => item.results[key]);
        const panel = card(summary, key, title);
        for (const [field, label] of [
          ["exact", "答案一致"],
          ["grounded", "有据"],
        ]) {
          const row = add(panel, "div", label, "routing-metric");
          add(row, "b", `${results.filter((result) => result[field]).length}/${items.length}`, field);
        }
      }
      select.replaceChildren();
      items.forEach((item, index) => {
        const title = nativeTitles[item.id] || `${item.id} · ${item.question}`;
        const option = add(select, "option", title);
        option.value = index;
      });
      select.value = String(index);
      renderQuestion();
    }

    $("trial-diff").onclick = () => {
      const row = changes[diffIndex++ % changes.length];
      set = row.group;
      renderSet(row.index);
    };
    for (const id of ["trial-main", "trial-reverse"]) {
      $(id).onclick = () => {
        reverse = id === "trial-reverse";
        renderSet(Number(select.value));
      };
    }
    select.onchange = renderQuestion;
    for (const button of setButtons)
      button.onclick = () => {
        set = button.value;
        renderSet();
      };
    renderSet();
  }
  initRouting(window.reviewSnapshot.routing);
  window.onhashchange();
})();
