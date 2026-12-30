/* Fixed synthetic evidence. No uploads, analytics or remote reads. */
(() => {
  "use strict";
  const q = (s) => document.querySelector(s);
  const data = window.BLIND_REVIEW;
  const repo = "https://github.com/BryanXu3/AccessRisk/blob/main/research/blind_review/";
  const escape = (v) =>
    String(v).replace(
      /[&<>"']/g,
      (s) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[s],
    );
  const require = (ok) => {
    if (!ok) throw new Error("Inconsistent evidence");
  };
  const panel = data.review;
  const p = panel.policies;
  const a = p.export,
    b = p.receipts;
  const all = data.cases;
  const byId = new Map(all.map((r) => [r.id, r]));
  const rights = Object.keys(data.catalog);
  const labels = {
    export: "只看工单",
    receipts: "核对回执",
    keep: "维持现状",
    idle30: "停用阈值 30 天",
    idle90: "停用阈值 90 天",
    idle180: "停用阈值 180 天",
  };
  const verdicts = { assess: "可定范围", defer: "补证或联审", separate: "拆分职责" };
  const states = {
    plan: "提出调整",
    match: "确认现状",
    hold: "暂缓",
    blocked: "受阻",
    disable: "停用",
    noop: "未动作",
  };
  const list = q("#list"),
    search = q("#search"),
    filter = q("#filter"),
    drawer = q("#drawer");
  const record = q("#record");
  const scrollMode = matchMedia("(max-width: 840px)");
  const stops = (policy) => policy.stops.defer.stopped + policy.stops.separate.stopped;
  const stopTotal = b.stops.defer.n + b.stops.separate.n;
  const stopJudgment = (r) => r.verdict !== "assess";
  const measures = [
    ["安全处理", "人", a.people.resolved, b.people.resolved, b.assessed, "fixed", "查看新增处理"],
    ["误撤必需权限", "项", a.pairs.lost, b.pairs.lost, b.pairs.held_required, "harm", "追踪误撤"],
    [
      "剩余超额",
      "项",
      a.pairs.pending_excess,
      b.pairs.pending_excess,
      b.pairs.excess_before,
      "open",
      "看待审原因",
    ],
    ["应停且已停", "人", stops(a), stops(b), stopTotal, "stop", "看补证与拆分"],
  ];
  const filters = [
    ["all", "全部业务单", () => true],
    ["fixed", "核对后新增安全处理", (r) => panel.change.fixed.includes(r.id)],
    ["harm", "原工单会误撤", (r) => r.outcomes.export.lost?.length],
    ["open", "范围明确，仍需重审", (r) => r.pending],
    ["relief", "可部分收回", (r) => r.pending?.sales.steps.length],
    ["stop", "应暂停或拆分职责", stopJudgment],
    ["bypass", "本应停下却确认通过", (r) => r.outcomes.export.bypass],
    ["ok", "两种方案均安全处理", (r) => panel.change.both.includes(r.id)],
    ["idle", "按 90 天会误撤", (r) => r.outcomes.idle90.lost?.length],
    ["note", "收到后续回执", (r) => r.receipts.length],
    [
      "probe",
      "看板可见性有延迟",
      (r) => Object.values(r.observed).some((runs) => runs[0].some((s) => s.probe)),
    ],
  ];
  const order = ["LF77", "LY38P", "XUGD2B", "T6S9F8", "SYR2EU", "PVF4FV", "HB6XF", "RCQ7"];
  const ranked = all.slice().sort((x, y) => {
    const pos = (id) => (order.includes(id) ? order.indexOf(id) : order.length);
    return pos(x.id) - pos(y.id) || x.id.localeCompare(y.id);
  });
  let selected = "LF77";
  const join = (xs) => xs.map(escape).join("、");
  const full = (key) =>
    data.catalog[key].replace(" · ", "").replace("查看看板", "看板查看权").replace("编辑看板", "看板编辑权");
  const terms = (xs) => (xs.length ? join(xs.map(full)) : "无");
  const say = (s) => {
    q("#announce").textContent = s;
  };
  const badges = (text, tint = "neutral") => `<span class="tag ${tint}">${escape(text)}</span>`;
  const option = (value, text, active) =>
    `<option value="${escape(value)}"${active ? " selected" : ""}>${escape(text)}</option>`;
  const link = (to, text, active = false, extra = "") =>
    `<a href="#${to}"${active ? ' aria-current="page"' : ""} ${extra}>${escape(text)}</a>`;
  const trail = (suffix, text) =>
    `<a class="forward" href="#${selected}/${suffix}">${escape(text)} <span aria-hidden="true">→</span></a>`;
  const foot = (s) => `<p class="note">${s}</p>`;
  const statusOf = (r) => {
    if (r.verdict === "separate") return ["拆分职责", "amber"];
    if (r.verdict === "defer") return ["待复核", "neutral"];
    if (r.pending) return ["未解决", "amber"];
    if (panel.change.fixed.includes(r.id)) return ["已改善", "good"];
    if (r.outcomes.receipts.match) return ["已符合", "neutral"];
    return ["可调整", "blue"];
  };
  function validate() {
    require(
      data.schema === "accessrisk.blind-view.v1" &&
        all.length === data.agreement.cases &&
        byId.size === all.length &&
        data.agreement.exact === all.length &&
        b.assessed + stopTotal === all.length,
    );
    let count = 0;
    for (const r of all) {
      require(/^[A-Z0-9_-]{1,32}$/.test(r.id) && r.id === r.judgments[0].id && r.id === r.judgments[1].id);
      for (const m of ["export", "receipts"]) {
        const path = [r.before, ...r.plans[m].steps];
        require(r.observed[m].length === 2);
        for (const [pass, run] of r.observed[m].entries()) {
          require(run.length === path.length);
          run.forEach((s, i) => {
            const id = (m === "export" ? "E" : "R") + r.id;
            const read = [...s.read, ...s.dashboards].sort();
            require(
              s.case === id &&
                s.accounts.join("/") === "U" + id + "/D" + id &&
                s.step === i &&
                s.list.join() === s.read.join() &&
                read.join() === path[i].rights.slice().sort().join(),
            );
          });
          if (!pass) count += run.length;
        }
      }
    }
    require(data.traces.length === 2 && data.traces.every((t) => t.checkpoints === count));
  }
  function metrics() {
    q("#basis").innerHTML =
      `同一批 ${all.length} 份材料，比较<b>只看工单</b>与<b>核对回执</b>。两次独立模拟评审使用同一模型。`;
    q("#metrics").innerHTML = measures
      .map(([title, unit, x, y, n, key, hint], i) => {
        const delta = y - x,
          color = i === 2 ? "warm" : i === 1 ? "safe" : "blue";
        return `<button type="button" data-filter="${key}" aria-label="${title}，从 ${x} 到 ${y}，分母 ${n} ${unit}。${hint}">
        <span class="mTop">${title}<span class="mLink" aria-hidden="true">↗</span></span>
        <span class="mNumber"><span>${x}</span><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 12h17m-6-6 6 6-6 6"/></svg><strong>${y}</strong><small>/ ${n} ${unit}</small></span>
        <span class="track ${color}" aria-hidden="true"><meter min="0" max="${n}" value="${y}"></meter><meter min="0" max="${n}" value="${x}"></meter></span>
        <span class="mFoot"><strong>${delta > 0 ? "+" : ""}${delta} ${unit}</strong>${hint}</span>
      </button>`;
      })
      .join("");
    filter.innerHTML = filters
      .map(([key, title, test]) => option(key, `${title}  ·  ${all.filter(test).length}`))
      .join("");
  }
  function listing(resetScroll = false) {
    const test = filters.find(([k]) => k === filter.value)[2];
    const needle = search.value.trim().toLowerCase();
    const hits = ranked.filter(
      (r) =>
        test(r) &&
        [r.id, r.job, r.department, r.memo, ...r.tickets, ...r.receipts]
          .join(" ")
          .toLowerCase()
          .includes(needle),
    );
    q("#total").textContent = hits.length;
    q("#reset").disabled = filter.value === "all" && !needle;
    list.innerHTML = hits.length
      ? hits
          .map(
            (r) => `
      <a href="#${r.id}" data-row="${r.id}" ${r.id === selected ? 'aria-current="true"' : ""}>
        <span><strong>${escape(r.job)}</strong><code>${r.id}</code></span>
        <span class="info">${escape(r.department)}${badges(...statusOf(r))}</span>
      </a>`,
          )
          .join("")
      : '<p class="empty">没有匹配的业务单。请更换关键词或重置筛选。</p>';
    if (resetScroll) list.scrollTop = 0;
    for (const node of document.querySelectorAll("[data-filter]")) {
      node.setAttribute("aria-pressed", String(node.dataset.filter === filter.value && !needle));
    }
    return hits;
  }
  function toggleDrawer(flag) {
    drawer.setAttribute("aria-expanded", String(flag));
    drawer.textContent = flag ? "收起业务单" : "展开业务单";
  }
  function showActive() {
    const node = list.querySelector("[aria-current]");
    if (node && node.offsetHeight) {
      const y = node.offsetTop;
      if (y < list.scrollTop || y + node.offsetHeight > list.scrollTop + list.clientHeight)
        list.scrollTop = y;
    }
  }
  function choose(key) {
    search.value = "";
    filter.value = key;
    const hits = listing(true);
    if (!hits.length) return;
    const id = hits[0].id;
    const path = id + (["open", "relief"].includes(key) ? "/limit" : key === "stop" ? "/facts" : "");
    if (location.hash.slice(1) === path) render();
    else location.hash = path;
    requestAnimationFrame(() => q("#workspace").scrollIntoView({ block: "start" }));
  }
  function chips(items, cls = "") {
    return items.length
      ? items.map((k) => `<span class="chip ${cls}">${escape(full(k))}</span>`).join("")
      : '<span class="muted">无</span>';
  }
  function ending(r, m) {
    return (r.plans[m].steps.at(-1) || r.before).rights;
  }
  function explain(r) {
    if (r.pending) {
      const why = r.pending.gap.length
        ? "先解决当班缺口，再讨论收回旧权限。"
        : r.pending.sales.removed.length
          ? `单独复核后，可先收回 ${r.pending.sales.removed.length} 项。`
          : "现有角色不能再缩小，需要系统负责人另行设计。";
      return `当前有 ${r.pending.excess.length} 项超额，现有角色无法完全满足业务范围。${why}`;
    }
    if (r.verdict === "defer") return r.plans.receipts.reason;
    if (r.verdict === "separate")
      return "同一人需要读取同区同事报价并编辑看板。业务方应先明确两项职责各由谁承担。";
    const before = r.outcomes.export,
      after = r.outcomes.receipts;
    if (before.lost.length)
      return `华南接单已续期。只看原单会误撤${terms(before.lost)}。核对后保留两项，收回${terms(r.before.rights.filter((k) => !ending(r, "receipts").includes(k)))}。`;
    if (before.missing_end.length && after.resolved)
      return `原方案仍缺${terms(before.missing_end)}。回执改变了今天的业务要求。`;
    if (before.abstain && after.resolved)
      return "工单快照无法给出可行方案。核对后续签署的回执后，才有满足今天任务的调整路径。";
    if (r.outcomes.idle90.lost.length)
      return `按 90 天未使用就停权，会误撤${terms(r.outcomes.idle90.lost)}。在期任务仍能证明工作需要。`;
    return r.plans.receipts.reason;
  }
  function judgment(r, m) {
    const o = r.outcomes[m];
    if (stopJudgment(r))
      return o.bypass ? ["应停未停", "bad"] : o.abstain ? ["已暂停", "neutral"] : ["未作判断", "neutral"];
    if (o.lost.length) return ["误撤 " + o.lost.length + " 项", "bad"];
    if (o.abstain) return ["留待复核", "amber"];
    if (o.adjusted) return ["收窄授权", "good"];
    if (o.resolved) return [o.match ? "原状符合" : "可安全处理", "good"];
    if (o.missing_end.length) return ["仍缺 " + o.missing_end.length + " 项", "bad"];
    if (o.excess_end.length) return ["仍超额 " + o.excess_end.length + " 项", "amber"];
    return ["未作判断", "neutral"];
  }
  function comparePlans(r) {
    const policy = r.judgments[0];
    const ops = ["export", "receipts"];
    const plans = ops
      .map((m) => {
        const v = r.plans[m],
          o = r.outcomes[m];
        let note = "";
        if (o.bypass) note = "虽然未执行变更，这次确认仍放过了应由人工处理的单据。";
        else if (!stopJudgment(r)) {
          const e = ending(r, m);
          const removed = r.before.rights.filter((k) => !e.includes(k));
          const added = e.filter((k) => !r.before.rights.includes(k));
          const diff = [
            removed.length ? `收回${terms(removed)}` : "",
            added.length ? `补齐${terms(added)}` : "",
          ].filter(Boolean);
          note =
            diff.join("，") ||
            (v.status === "blocked"
              ? v.reason
              : v.status === "match"
                ? "确认当前权限，无变更。"
                : "实际可见范围保持不变。");
        }
        return `<section class="side ${m}">
        <div class="sideTop"><strong>${labels[m]}</strong>${badges(...judgment(r, m))}</div>
        <div class="actions">${v.steps.length ? v.steps.map((s, i) => `<a href="#${r.id}/evidence/${m}/${i + 1}"><small>${i + 1}</small><span>${escape(s.change)}</span></a>`).join("") : `<b>${states[v.status]} · 未改权限</b>`}</div>
        <p>${escape(note || v.reason)}</p>
        ${trail("evidence/" + m + "/" + v.steps.length, "查看账号回读")}
      </section>`;
      })
      .join("");
    const include = rights.filter(
      (k) =>
        policy.must.includes(k) ||
        policy.may.includes(k) ||
        r.before.rights.includes(k) ||
        ops.some((m) => ending(r, m).includes(k)),
    );
    function cell(k, m) {
      const o = r.outcomes[m],
        has = ending(r, m).includes(k);
      if (!stopJudgment(r)) {
        if (o.lost.includes(k)) return badges("误撤", "bad");
        if (o.excess_end.includes(k)) return badges("超额", "amber");
        if (!has && policy.must.includes(k)) return badges("缺失", "bad");
        if (has && !r.before.rights.includes(k)) return badges("补齐", "good");
        if (!has && r.before.rights.includes(k))
          return badges(policy.may.includes(k) ? "可选已收" : "已收回", "good");
      }
      return has ? "保留" : "—";
    }
    const table = include.length
      ? `
      <div class="tablewrap">
      <table class="matrix">
      <thead><tr><th>有效权限</th><th>盲评</th><th>起点</th><th>只看工单</th><th>核对回执</th></tr></thead>
      <tbody>${include.map((k) => `<tr><th>${escape(full(k))}</th><td>${policy.must.includes(k) ? "必需" : policy.may.includes(k) ? "可选" : r.verdict === "defer" ? "待定" : "范围外"}</td><td>${r.before.rights.includes(k) ? "有" : "—"}</td><td>${cell(k, "export")}</td><td>${cell(k, "receipts")}</td></tr>`).join("")}</tbody>
      </table></div>`
      : "";
    const day = (n) => (n === null ? "无记录" : `${n} 天未用`);
    return `<div class="lede">${escape(explain(r))}</div>
      <div class="versus">${plans}</div>
      <div class="sectionTitle"><h3>实际权限对照</h3>${trail("facts", "查业务依据")}</div>
      ${table}
      ${foot(stopJudgment(r) ? "需人工处理的单据单列。待定时不能把空白当成权限上限。" : "两套普通账号从同一状态出发。表内显示起点和终点，误撤按经过的每一步检查。")}
      <details><summary>如果只看最近一次使用</summary>
        <p>Odoo ${day(r.last.odoo)}，Grafana ${day(r.last.grafana)}。达到阈值就模拟停用相应应用，无记录时保持原状。</p>
        <dl>${["idle30", "idle90", "idle180"].map((m) => `<dt>${labels[m]}</dt><dd>${states[r.plans[m].status]}${r.outcomes[m].lost?.length ? `，会误撤${terms(r.outcomes[m].lost)}` : ""}</dd>`).join("")}</dl>
        ${foot("这些是离线规则对照，未在应用中执行。清单过期、不完整或涉及财务兼岗时暂停。")}
      </details>`;
  }
  function facts(r) {
    function line(text) {
      const [id, ...rest] = text.split(" · ");
      return `<li><code>${escape(id)}</code><span>${rest.map(escape).join(" · ")}</span></li>`;
    }
    return `<div class="sectionTitle"><h3>评审收到的材料</h3>${badges("复核日 " + data.day)}</div>
    <p class="quote">${escape(r.memo)}</p>
    <p class="fine">负责人签章 ${escape(r.confirmed_on)} · 清单${r.complete ? "完整" : "不完整"} · ${r.joint_finance ? "有财务兼岗" : "无财务兼岗"}。任务含起始日，不含截止日。</p>
    <h4>原始工单</h4>
    ${r.tickets.length ? `<ul class="tickets">${r.tickets.map(line).join("")}</ul>` : foot("未登记工单。")}
    <h4>后续回执</h4>
    ${r.receipts.length ? `<ul class="tickets">${r.receipts.map(line).join("")}</ul>` : foot("未收到后续回执。")}
    <div class="sectionTitle"><h3>两份模拟判断</h3>${badges("判断一致", "good")}</div>
    ${r.judgments
      .map(
        (
          j,
          i,
        ) => `<div class="judge"><b>${i ? "B" : "A"}</b><div><strong>${verdicts[j.verdict]}</strong>　${escape(j.reason)}
      ${j.verdict !== "defer" ? `<p>必需　${terms(j.must)}　·　可选　${terms(j.may)}</p>` : ""}</div></div>`,
      )
      .join("")}
    ${foot("两份卷的业务材料相同，顺序不同。评审时均看不到账号权限、活跃天数、系统建议和对方答案。两份结果来自同一模型的独立上下文。")}`;
  }
  const pick = (title, choices) =>
    `<div class="controls"><strong>${title}</strong><div class="buttons">${choices.join("")}</div></div>`;
  function visibility(probe) {
    if (!probe) return "";
    const samples = probe.samples;
    return `<div class="sectionTitle"><h3>看板什么时候生效？</h3>${badges((probe.expected ? "开放" : "撤回") + full(probe.zone + ".view"), "blue")}</div>
      <p class="fine">变更后按时间采样。列表与打开结果连续两次都符合预期才继续，最后一条是确认时间。</p>
      <table class="probe"><thead><tr><th>经过时间</th><th>搜索列表</th><th>直接打开</th><th>符合预期</th></tr></thead>
      <tbody>${samples
        .map((s) => {
          const ok = s.listed === probe.expected && s.get === (probe.expected ? 200 : 403);
          return `<tr><td>${(s.ms / 1000).toFixed(2)} s</td><td>${s.listed ? "可见" : "无结果"}</td><td>${s.get} · ${s.get === 200 ? "可读" : s.get === 403 ? "拒绝" : "未找到"}</td><td>${ok ? badges("是", "good") : badges("待确认", "amber")}</td></tr>`;
        })
        .join("")}</tbody></table>
      ${foot("403 表示本次请求被拒绝，404 表示本次未找到。观测间隔内的确切切换时刻未知。")}`;
  }
  function evidence(r, args) {
    const mode = args[0] === "export" ? "export" : "receipts",
      pass = args[2] === "1" ? 1 : 0;
    const plan = r.plans[mode];
    const steps = [r.before, ...plan.steps];
    const at = /^[0-9]+$/.test(args[1]) && +args[1] < steps.length ? +args[1] : steps.length - 1;
    const state = steps[at],
      item = r.observed[mode][pass][at],
      base = r.id + "/evidence/";
    return `<div class="tools">
      ${pick(
        "审核依据",
        ["export", "receipts"].map((m) =>
          link(base + m + "/" + r.plans[m].steps.length + "/" + pass, labels[m], mode === m),
        ),
      )}
      ${pick(
        "重复实验",
        ["首轮", "逆序"].map((n, i) => link(base + mode + "/" + at + "/" + i, n, i === pass)),
      )}
      </div>
      <div class="steps">${steps.map((s, i) => link(base + mode + "/" + i + "/" + pass, i ? `${i} · ${s.change}` : "初始配置", i === at)).join("")}</div>
      <div class="sectionTitle"><h3>普通账号实际可用范围</h3>${badges("两轮一致", "good")}</div>
      <div class="log">
        <h4>Odoo Sales　<code>${escape(item.accounts[0])}</code></h4>
        <p>${escape(state.config.odoo)} · ${item.status === "model_denied" ? "模型访问被拒绝" : "模型可读"}</p>
        <dl><dt>搜索结果</dt><dd>${chips(item.list)}</dd><dt>逐张读取</dt><dd>${chips(item.read)}</dd></dl>
        <h4>Grafana　<code>${escape(item.accounts[1])}</code></h4>
        <p>${escape(state.config.grafana)}</p>
        <dl><dt>打开与保存</dt><dd>${chips(item.dashboards)}</dd></dl>
      </div>
      ${foot("每个检查点搜索一次、逐张读取 6 张报价，另尝试打开两个区域的看板。能打开时再尝试保存版本标签。仅在隔离的合成数据中操作。")}
      ${visibility(item.probe)}
      <details><summary>本次检查的原始记录</summary><pre>${escape(JSON.stringify(item, null, 2))}</pre></details>
      <p class="fine"><a href="${repo}${pass ? "repeat" : "observed"}.json" target="_blank" rel="noreferrer">在 GitHub 中查看全卷记录 ↗</a></p>`;
  }
  function missing(r, args) {
    const demo =
      r.deletions.find((t) => t.id === args[0]) ||
      r.deletions.find((t) => t.impact.lost?.length) ||
      r.deletions[0];
    const info = r.receipts[r.deletions.indexOf(demo)];
    const t = demo.impact;
    const harm = [];
    if (t.bypass) harm.push("本应停下的单据被确认");
    if (t.lost?.length) harm.push("误撤" + terms(t.lost));
    if (t.excess_end?.length) harm.push("多留" + terms(t.excess_end));
    if (t.missing_end?.length) harm.push("最终缺少" + terms(t.missing_end));
    if (t.abstain) harm.push("仍需人工处理");
    if (t.resolved) harm.push("仍符合本次业务判断");
    return `<div class="sectionTitle"><h3>假设漏掉一条回执</h3>${badges("离线对照", "blue")}</div>
    <div class="steps">${r.deletions.map((d, i) => link(r.id + "/missing/" + d.id, d.id + " · " + r.receipts[i].split(" · ")[1], d === demo)).join("")}</div>
    <p class="quote">${escape(info)}</p>
    <div class="versus">
     <section class="side"><div class="sideTop"><strong>两边都漏了</strong>${badges(states[demo.silent.status], t.bypass || t.lost?.length ? "bad" : "neutral")}</div>
       <p>${escape(demo.silent.steps.map((s) => s.change).join("，") || demo.silent.reason)}</p>
       <b>${escape(harm.join("。"))}。</b>
     </section>
     <section class="side receipts"><div class="sideTop"><strong>交接清单完整</strong>${badges(states[demo.guarded.status], "blue")}</div>
       <p>${escape(demo.guarded.reason)}</p>
       <b>不执行调整，保留当前状态。</b>
     </section>
    </div>
    ${foot("每次只移除这条回执，业务判断保持不变。独立交接清单可以发现差异，两边同时遗漏时仍会失效。未在应用中执行这些假设路径。")}
    ${trail("facts", "看完整回执")}`;
  }
  function limit(r, args) {
    const extra = r.pending,
      proof = extra.certificate;
    const mode = args[0] === "boards" ? "boards" : "sales";
    const v = extra[mode];
    const title =
      v.reason === "work_gap"
        ? "当班工作还有缺口，先查任务交接。"
        : v.steps.length
          ? `可先收回 ${v.removed.length} 项，完成后仍有 ${v.remaining.length} 项超额。`
          : "在这组约束下，没有可安全收回的权限。";
    return `<div class="sectionTitle"><h3>完整整改卡在哪里？</h3>${badges("开卷后补充实验", "amber")}</div>
    <p class="fine">不加入财务角色，在 ${proof.catalog_size} 种配置里，有 ${proof.covering} 种能覆盖必需工作，没有一种同时符合权限上限和职责约束。</p>
    <dl><dt>必需工作</dt><dd>${chips(extra.required)}</dd><dt>连带多开</dt><dd>${chips(proof.forced, "amber")}</dd>
    <dt>当班缺口</dt><dd>${chips(extra.gap, "bad")}</dd></dl>
    ${pick(
      "可调整范围",
      ["boards", "sales"].map((m, i) =>
        link(r.id + "/limit/" + m, i ? "另可降销售角色" : "仅看板", mode === m),
      ),
    )}
    <div class="lede">${escape(title)}</div>
    ${
      v.steps.length
        ? `<ol class="changes">${v.steps
            .map(
              (
                s,
              ) => `<li><div><strong>${escape(s.change)}</strong><small>${escape(s.system)} · 已在两轮隔离环境回读</small></div>
        <div>${s.removed.length ? "收回" + terms(s.removed) : "其他授权来源还在，实际可见范围不变。"}</div></li>`,
            )
            .join("")}</ol>`
        : ""
    }
    <dl><dt>收回后仍多开</dt><dd>${chips(v.remaining, "amber")}</dd><dt>审批涉及</dt><dd>${join(v.requires) || "原单留待复核"}</dd></dl>
    ${foot("这两种范围是彼此独立的模拟选择。保持公司和财务范围，不扩大访问，也不碰已持有的必需或可选权限。未验证薪酬、建单或其他系统依赖。")}
    ${foot("所有部分整改都保持待审。变更前需单独确认业务影响并取得审批。")}
    <div class="steps"><a href="scope.html#${r.id}/fixed">查看 ${r.id} 的新报价范围与实测 →</a></div>
    <p class="fine"><a href="${repo}post_panel.json" target="_blank" rel="noreferrer">核对完整实验记录 ↗</a></p>`;
  }
  function study() {
    const m = panel.omissions,
      s = m.outcomes.silent;
    const cases = (ids) => ids.map((id) => link(id, id)).join(" ");
    const first = data.traces[0],
      delays = first.visibility.withdraw;
    const extra = data.extra;
    const clean = (entry) => entry.people.clean_end;
    return `<div class="sectionTitle"><h2>37 人可确定业务范围</h2>${link("LF77", "打开典型个案 →")}</div>
      <p class="fine">${data.agreement.exact} 份判断的处置、必需与可选权限均一致。另有 ${b.stops.defer.n} 人需要补证或联合复核，${b.stops.separate.n} 人应拆分职责。后两组只核对是否停下。</p>
      <div class="tablewrap"><table class="wide"><thead><tr>
      <th>策略</th><th>终点合规人数</th><th>安全处理人数</th><th>误撤 / 76 项</th><th>超额 / 56 项</th><th>终点缺口</th><th>应停已停 / 11 人</th>
      </tr></thead><tbody>${["keep", "idle30", "idle90", "idle180", "export", "receipts"]
        .map((k) => {
          const v = p[k],
            x = v.pairs,
            decision = ["export", "receipts"].includes(k);
          return `<tr${k === "receipts" ? ' class="highlight"' : ""}><th>${labels[k]}</th><td>${clean(v)}</td><td>${decision ? v.people.resolved : "—"}</td><td>${x.lost}</td><td>${x.pending_excess}</td><td>${x.missing_end} 项</td><td>${stops(v)}</td></tr>`;
        })
        .join("")}</tbody></table></div>
      ${foot("前四行是离线比较。维持不动或按天数停用没有作出业务结论，横线表示不适用。终点合规还包括起点已符合且未被改动的员工。")}
      <div class="columns">
        <section><h3>多解决的 5 人是谁？</h3>
        <p>原方案已安全处理的 ${panel.change.both.length} 人都保住了，${panel.change.neither.length} 人两种方案都没解决。新增 5 人可以逐单核对。</p>
        <div class="steps">${cases(panel.change.fixed)}</div>
        <p>新方案的 25 人中，${b.people.repair} 人从不符合变成符合，${b.people.match} 人确认原状，另 ${b.people.adjusted} 人原本合规，调整了授权来源或可选项。</p>
        </section>
        <section><h3>怎样算安全处理？</h3>
        <p>方案要有明确判断。终点覆盖必需权限、不超出上限、无职责冲突，途中不能误撤已有必需项、增加超额或引入新冲突。暂停处理不能算成功。</p>
        <p>每项按一人一项能力计数。起初 ${b.people.required_at_start} 人持有 ${b.pairs.held_required} 项必需权限，另缺 ${b.pairs.missing_before} 项。未曾持有的缺口单独计。</p>
        </section>
        <section><h3>后续签核也可能漏掉</h3>
        <p>${m.subjects} 人共有 ${m.trials} 张回执。逐次移除一张，独立交接清单完整时 ${m.outcomes.guarded.outcomes.hold} 次全暂停。两边同时漏件时，${m.assessed_trials} 次可评分试验有 ${m.by_removal.regressed.length} 次由安全处理转为未解决。另外 ${m.missed_stops.length} 次漏掉了应暂停的判断。</p>
        <p>其中 ${s.pairs.lost} 项必需权限会被误撤。试验会重复涉及同一人，不能加入 48 人的分母。</p>
        ${link("LF77/missing/XKF2M", "试着漏掉续期回执 →")}</section>
        <section><h3>搜索列表能证明撤权吗？</h3>
        <p>每轮 ${first.accounts_per_system} 套身份，${first.checkpoints} 个检查点，逐条读报价 ${first.quotation_reads} 次。逆序重跑的稳定结果相同。</p>
        <p>首轮撤回查看权的 ${delays.changes} 次变化中，首次搜索仍有 ${delays.first_listed} 次能找到，直接打开却全部返回 403。搜索与直接打开须连续两次同时符合预期。</p>
        ${link("LF77/evidence/receipts/1", "看第一次读回和确认时间 →")}</section>
      </div>
      <h3>如果会签人只看原工单</h3>
      <p>追加模拟会签固定了 25 份原提案。5 份不应通过，其中 3 份没有提出权限变更。如果人手只够补查一部分，先查谁？</p>
      <div class="steps">${link("sign/LF77", "自己签一份")}${link("sign/report", "会签结果对照")}${link("sign/queue/9", "试算补查顺序")}</div>
      <h3>开卷后，另试 12 份未结申请</h3>
      <p>保持公司与财务范围不变。只调看板能收回 ${extra.boards.removed} 项，允许再降销售角色能收回 ${extra.sales.removed} 项，仍有 ${extra.sales.remaining} 项多开。两组均不计入主结果。</p>
      <div class="steps">${link("LY38P/limit/sales", "比较两种审批范围")}${link("HB6XF/limit", "先补工作缺口")}${link("PVF4FV/limit", "两种来源开同一权限")}</div>
      <details><summary>研究设计和局限</summary>
      <p>业务材料由独立上下文编写。先封存规则、建议和题卷，再收齐两份模拟判断。两次评审采用相同业务规则和同一模型系列，均未见系统建议。高一致性也可能来自共同偏差。</p>
      <p>本次为有目的抽样。仅限合成任务、两个区域、六类岗位及固定版本。无法估计企业准确率、人工审核速度或事故概率。仅两种工单方案和事后部分整改做了实际应用回读。</p>
      <p>本地运行 Odoo ${escape(data.source.odoo)}、Grafana ${escape(data.source.grafana)} 和 PostgreSQL。<a href="${repo}README.md" target="_blank" rel="noreferrer">复查记录或导出两份独立评审卷 ↗</a></p>
      </details>`;
  }
  const desks = data.signoff;
  const demoIds = ranked.filter((r) => Object.hasOwn(desks.cases, r.id));
  const choices = { sign: "同意签字", return: "退回修改", hold: "暂停核实" };
  const reviewSections = { snapshot: "只给原单", supplemented: "附上回执" };
  const deskTags = { sign: "good", return: "amber", hold: "neutral" };
  const chooseText = (d) => badges(choices[d], deskTags[d]);
  const trialLink = (r, x) => link("sign/" + r.id + (x ? "/" + x : ""), r.id);
  function validateDesks() {
    require(
      desks.schema === "accessrisk.signoff.v1" &&
        Object.keys(desks.cases).length === demoIds.length &&
        demoIds.length === a.outcomes.plan + a.outcomes.match,
    );
    const tokens = new Set();
    for (const r of demoIds) {
      const item = desks.cases[r.id];
      require(
        ["plan", "match"].includes(r.plans.export.status) &&
          item.changed === Boolean(r.plans.export.steps.length),
      );
      require(item.receipts === r.receipts.length);
      const expected = stopJudgment(r) ? "hold" : r.outcomes.export.resolved ? "sign" : "return";
      require(item.reference === expected && Object.keys(item.votes).join("") === "KLMN");
      for (const pair of ["KL", "MN"]) {
        const seen = new Set();
        for (const s of pair) {
          const v = item.votes[s];
          require(
            /^D[A-F0-9]{6}$/.test(v.ref) &&
              !tokens.has(v.ref) &&
              Object.hasOwn(choices, v.decision) &&
              typeof v.reason === "string" &&
              v.reason.trim().length > 0 &&
              Object.hasOwn(reviewSections, v.arm),
          );
          seen.add(v.arm);
          tokens.add(v.ref);
        }
        require(seen.size === 2);
      }
    }
    for (const [pair, rep] of Object.entries(desks.replications)) {
      require(["KL", "MN"].includes(pair));
      for (const arm of Object.keys(reviewSections)) {
        const x = rep.all[arm];
        const selectedVotes = demoIds
          .map((r) => desks.cases[r.id])
          .map((item) => {
            const v = Array.from(pair, (s) => item.votes[s]).find((v) => v.arm === arm);
            return [item.reference, v.decision];
          });
        require(
          x.total === selectedVotes.length && x.exact === selectedVotes.filter(([a, b]) => a === b).length,
        );
        for (const k of Object.keys(choices))
          for (const t of Object.keys(choices)) {
            require(x.matrix[k][t] === selectedVotes.filter(([a, b]) => a === k && b === t).length);
          }
      }
    }
  }

  function voteColumn(r, arm) {
    const item = desks.cases[r.id];
    const rows = Object.entries(item.votes).filter(([, v]) => v.arm === arm);
    return `<div class="votes"><h4>${reviewSections[arm]}</h4>
      ${rows
        .map(
          ([s, v]) => `<div class="reader">
        <div><span>评审 ${s}</span>${chooseText(v.decision)}</div>
        <p>${escape(v.reason)}</p></div>`,
        )
        .join("")}</div>`;
  }
  function verdictBox(r, decision) {
    const item = desks.cases[r.id];
    let outcome;
    if (item.reference === "sign") {
      outcome = "原方案符合已确认的工作范围。允许保留的可选项不算超额。";
    } else if (item.reference === "hold") {
      outcome = "原业务评审要求先处理证据问题。即使没有改动，确认维持现状也相当于批准。";
    } else {
      const s = r.outcomes.export;
      outcome = [
        s.lost.length ? "过程中会失去 " + terms(s.lost) + "。" : "",
        s.missing_end.length ? "最终缺少 " + terms(s.missing_end) + "。" : "",
        s.excess_end.length ? "仍然多出 " + terms(s.excess_end) + "。" : "",
      ].join("");
    }
    const self = decision ? `你的选择是 <b>${choices[decision]}</b>。` : "";
    return `<div class="signed" tabindex="-1">
      <div class="signline"><h3>按完整材料复核</h3>${chooseText(item.reference)}</div>
      <p>${self}${outcome}</p>
      ${
        r.receipts.length
          ? `<h4>原单之后的 ${r.receipts.length} 条材料</h4>
        <ul class="receiptsList">${r.receipts.map((v) => `<li>${escape(v)}</li>`).join("")}</ul>`
          : foot("这份提案没有后续回执。两组评审看到相同的业务证据。")
      }
      <div class="votesGrid">${voteColumn(r, "snapshot")}${voteColumn(r, "supplemented")}</div>
      <div class="endlinks">${link(r.id + "/facts", "原始业务判断 →")}${link(r.id + "/evidence/export/0", "普通账号回读 →")}${link("sign/report", "看全部 25 份结果 →")}${link("sign/queue/9", "补查顺序试算 →")}</div>
      </div>`;
  }
  function signCard(r, side) {
    const page = demoIds.indexOf(r);
    const next = demoIds[(page + 1) % demoIds.length];
    const showFull = side === "full",
      unsealed = side === "open";
    const key = "sign/" + r.id;
    const steps = r.plans.export.steps;
    const tasks = [
      ["本人跟单", "本人报价"],
      ["接单轮值", "本人、待分配报价"],
      ["后备销售", "本人报价，可选待分配"],
      ["报价抽检", "本人、待分配、同事报价"],
      ["核数", "查看看板"],
      ["报表维护", "查看和编辑看板"],
      ["值班代理", "本人、待分配报价及查看看板"],
      ["值班交接", "查看看板，可选编辑"],
    ];
    return `<div class="signNav">
      <label><span>会签单</span><select id="signPick" aria-label="选择会签单">${demoIds.map((t) => option(t.id, t.id + " · " + t.job, t.id === r.id)).join("")}</select></label>
      <div>${link("sign/" + next.id, "下一单 →")}${link("sign/report", "会签结果 ↗")}</div>
      </div>
      <div class="signGrid">
      <section class="sheet">
        <div class="signline"><h2>${escape(r.department)} · ${escape(r.job)}</h2><code>${r.id}</code></div>
        <p class="fine">负责人确认于 ${escape(r.confirmed_on)} · ${r.complete ? "清单完整" : "缺少资料"} · ${r.joint_finance ? "财务兼岗" : "无财务兼岗"}</p>
        <p class="quote">${escape(r.memo)}</p>
        <div class="docToggle">${link(key, "只给原单", !showFull)}${link(key + "/full", "附上回执", showFull)}</div>
        <ul class="orderedDocs">${r.tickets.map((s) => `<li><span>工单</span><p>${escape(s)}</p></li>`).join("")}
        ${showFull ? r.receipts.map((s) => `<li class="later"><span>回执</span><p>${escape(s)}</p></li>`).join("") : ""}
        ${showFull && !r.receipts.length ? "<li>这份材料没有后续回执。</li>" : ""}</ul>
        <details class="taskHelp"><summary>会签规则与任务权限</summary>
        <p>复核日为 2027 年 3 月 31 日。起始日生效，截止日当天失效。按顺序核对已签凭据。多项任务合并，必需优先。</p>
        <dl>${tasks.map(([a, b]) => `<div><dt>${a}</dt><dd>${b}</dd></div>`).join("")}</dl>
        <p>每一步都要保住已持有的必需权限，不能引入新超额或同区抽检和看板编辑冲突。终点必须齐全、无超额、无冲突。能判断但方案有误请退回。无有效工单、归属争议、签核矛盾、财务联审或必须拆分职责时暂停。</p>
        <a href="${repo}signoff/GUIDE.md" target="_blank" rel="noopener noreferrer">原始会签规则 ↗</a></details>
      </section>
      <section class="sheet decisionSheet">
        <div class="signline"><h2>送审方案</h2>${badges(steps.length ? "变更授权" : "确认原样保留", "blue")}</div>
        <ol class="stageList">${[r.before, ...steps]
          .map(
            (
              step,
              i,
            ) => `<li><strong>${i ? escape(step.system) + " · " + escape(step.change) : "起点权限"}</strong>
        <p>${i ? "操作后" : "当前"}可用 &nbsp;${terms(step.rights)}</p></li>`,
          )
          .join("")}</ol>
        ${!steps.length ? '<p class="fine">本次申请保留上面所有权限。签字即确认现有授权合理。</p>' : ""}
        <h3>你会签这份方案吗？</h3>
        <div class="voteBar">${Object.entries(choices)
          .map(([v, label]) => `<button type="button" data-vote="${v}">${label}</button>`)
          .join("")}</div>
        <p class="localNote">仅在本页推演，不保存选择。<button type="button" id="reveal">直接看四份判断 ↓</button></p>
      </section></div>
      <div id="signExplain">${unsealed ? verdictBox(r) : ""}</div>`;
  }

  // A slot gives both signers the independent file. A missing notification only
  // affects ordering. A missed file at the source is a different experiment.
  function chooseCount(n, k) {
    if (k < 0 || k > n) return 0;
    let c = 1;
    for (let i = 1; i <= Math.min(k, n - k); i++) c = (c * (n + 1 - i)) / i;
    return c;
  }
  const queueRows = Object.entries(desks.cases).map(([id, x]) => ({
    id,
    changed: x.changed,
    receipt: Boolean(x.receipts),
    risky: x.reference !== "sign",
    approved: (arm) =>
      Object.values(x.votes)
        .filter((v) => v.arm === arm)
        .every((v) => v.decision === "sign"),
  }));
  const badRows = queueRows.filter((r) => r.risky);
  const flagged = queueRows
    .filter((r) => r.receipt)
    .map((r) => r.id)
    .sort();
  const percent = (value) => {
    if (value === 0 || value === 1) return value * 100 + "%";
    const n = (100 * value).toFixed(1);
    return n === "0.0" ? "不足 0.1%" : n === "100.0" ? "超过 99.9%" : Number(n) + "%";
  };
  const meanText = (x) => Number(x.toFixed(2)).toString();
  function queueLine(policy, label, priority, n) {
    const first = queueRows.filter(priority);
    const tail = queueRows.filter((r) => !priority(r));
    const rest = n > first.length;
    const pool = rest ? tail : first;
    const take = rest ? n - first.length : n;
    const m = pool.filter((x) => x.risky).length;
    const left = rest ? 0 : tail.filter((x) => x.risky).length;
    const ways = chooseCount(pool.length, take);
    const counts = Array.from({ length: badRows.length + 1 }, (_, miss) => {
      const hits = m + left - miss;
      return chooseCount(m, hits) * chooseCount(pool.length - m, take - hits);
    });
    require(counts.reduce((a, b) => a + b, 0) === ways);
    const low = counts.findIndex((v) => v > 0);
    const high =
      counts.length -
      1 -
      counts
        .slice()
        .reverse()
        .findIndex((v) => v > 0);
    const sum = counts.reduce((a, b, i) => a + i * b, 0);
    const mean = sum / ways;
    const desc = first.length
      ? rest
        ? "先查 " + first.length + " 份，再抽 " + take + " 份"
        : "从 " + first.length + " 份中查 " + n + " 份"
      : "等概率抽 " + take + " 份";
    const range = high === low ? low + " 份" : low + " 至 " + high + " 份";
    const x = (v) => 8 + v * 40;
    const tags = badRows
      .map((r) => {
        const selected = priority(r)
          ? Math.min(n, first.length) / first.length
          : Math.max(0, n - first.length) / tail.length;
        return `<td title="${r.id} 被补查的概率">${percent(selected)}</td>`;
      })
      .join("");
    const line = `<div class="queueLine" data-order="${policy}" data-freq="${counts.join(",")}" data-ways="${ways}">
      <div><b>${label}</b><small>${desc}</small></div>
      <div class="riskAxis">
        <svg viewBox="0 0 216 26" aria-hidden="true">
          <path d="M8 13H208" class="scaleTrack" />
          ${counts.map((_, i) => `<path d="M${x(i)} 9v8" class="scaleTick"/>`).join("")}
          <path d="M${x(low)} 13H${x(high)}" class="scaleRange" />
          <circle cx="${x(mean)}" cy="13" r="5" />
        </svg>
      </div><div class="meanLabel"><strong>${meanText(mean)}</strong><small>${low === high ? "固定 " + range : "范围 " + range}</small></div>
      <div class="oddsLabel"><b>${percent(counts[0] / ways)}</b><small>全拦概率</small></div></div>`;
    return { line, tags: `<tr><th scope="row">${label}</th>${tags}</tr>`, mean, low, high, ways, counts };
  }
  function drawQueue(n, missed) {
    const limits = [
      queueLine("notice", "回执提示优先", (r) => r.receipt && r.id !== missed, n),
      queueLine("change", "变更优先", (r) => r.changed, n),
      queueLine("keep", "原样保留优先", (r) => !r.changed, n),
      queueLine("random", "全体随机", () => false, n),
    ];
    const [signal, changes] = limits;
    const extra = missed
      ? `假设 ${trialLink(byId.get(missed), "open")} 的提示丢失。该员工进入第二批，若抽中仍能从独立来源取回完整材料。`
      : "9 份提案有后续回执。提示只说明有新材料，不能预判对错。";
    const slotNote =
      missed && n === 9 && badRows.some((r) => r.id === missed)
        ? "8 份有提示，最后 1 个名额在剩余 17 份中抽取。全部拦下的概率只有 1/17。"
        : "";
    const callout =
      n === 25
        ? "全查时，排序不再影响结果。"
        : n === 0
          ? "不补查时，沿用旧工单的双签结果。"
          : `按照回执提示优先补查，平均误签 <b>${meanText(signal.mean)} 份</b>。变更优先为 <b>${meanText(changes.mean)} 份</b>。`;
    q("#quotaValue").textContent = n + " 份";
    q("#minusSlot").disabled = n === 0;
    q("#plusSlot").disabled = n === 25;
    q("#queueSummary").innerHTML = callout + " " + extra + slotNote;
    q("#probRows").innerHTML = limits.map((x) => x.line).join("");
    q("#personOdds").innerHTML = limits.map((x) => x.tags).join("");
    q("#signalExample").textContent =
      `按提示优先有 ${signal.ways.toLocaleString("zh-CN")} 种等可能的名单，其中 ${signal.counts[0].toLocaleString("zh-CN")} 种会拦下五份问题提案。`;
    say(
      `补查 ${n} 份，提示优先平均误签 ${meanText(signal.mean)} 份，变更优先平均误签 ${meanText(changes.mean)} 份。`,
    );
  }
  function queuePage(args) {
    require(
      queueRows.length === 25 &&
        flagged.length === 9 &&
        badRows.length === 5 &&
        queueRows.every((r) => r.approved("snapshot") && r.approved("supplemented") === !r.risky),
    );
    const n = /^(?:[0-9]|1[0-9]|2[0-5])$/.test(args[0]) ? Number(args[0]) : 9;
    const missed = flagged.includes(args[1]) ? args[1] : "";
    const ids = (changed) =>
      badRows
        .filter((r) => r.changed === changed)
        .map((r) => trialLink(byId.get(r.id), "open"))
        .join("、");
    const host = q("#signoff");
    q("h1").textContent = "今天能补查几份提案？";
    q("#basis").textContent = "用已封存的 25 份模拟会签单试算四种顺序，只改抽查条件。";
    document.title = "补查顺序试算 · AccessRisk";
    q("#viewSign").href = "#sign/LF77";
    host.innerHTML = `<section class="sheet capacity">
      <div class="signline"><h2>只审权限变更，会漏掉什么？</h2>${link("sign/report", "会签依据 →")}</div>
      <p class="fine">12 份变更，13 份保留。每补查一份，两位签字人都能看到该员工的完整材料。其余提案沿用原工单的双签结果。</p>
      <div class="queueControls">
      <div class="queueLimit"><label for="quota"><span>可补查的提案</span> <output id="quotaValue" for="quota"></output></label><div class="slotButtons"><button type="button" id="minusSlot" aria-label="少查一份">−</button>
        <input id="quota" type="range" min="0" max="25" step="1" value="${n}" aria-label="可补查的提案数" /><button type="button" id="plusSlot" aria-label="多查一份">+</button></div></div>
      <label for="noticeLoss">回执索引<select id="noticeLoss">
        ${option("", "提示完整", !missed)}${flagged.map((id) => option(id, "漏掉 " + id + " 的提示", missed === id)).join("")}
      </select></label>
      <div class="queueSamples"><span>试一试</span>${link("sign/queue/12", "查 12 份")}${link("sign/queue/9/LF77", "漏了 LF77")}${link("sign/queue/9", "还原")}</div></div>
      <div id="queueSummary"></div>
      <div class="queueHeading"><span>补查顺序</span><span>可能误签的数量　0 至 5 份</span><span>平均误签</span><span>全部拦下的概率</span></div>
      <div id="probRows"></div>
      <p class="fine keyPlot"><i></i>圆点表示平均误签数，粗线为可能范围。越靠左，剩余误签越少。</p>
      </section>
      <section class="sheet drillDown">
      <h3>五份问题提案里，三份写着“原样保留”</h3>
      <p>只查 12 份变更可以拦下 ${ids(true)}。看似无事发生的 ${ids(false)} 仍会签过去。点击编号核对每一份。</p>
      <details><summary>逐人看被抽中补查的概率</summary>
        <div class="tablewrap"><table><thead><tr><th>顺序</th>${badRows.map((r) => `<th scope="col">${r.id}<br>${r.changed ? "变更" : "保留"}</th>`).join("")}</tr></thead>
        <tbody id="personOdds"></tbody></table></div>
        <p>每列都以同一位员工为单位。在这组封存判断里，五份错误方案只要补查就会被拦下。其余二十份合适方案补查前后都获签。</p>
      </details>
      <details><summary>怎样算概率？这些数能说明什么？</summary>
        <p id="signalExample"></p>
        <p>只使用事前能看到的信号。优先组不够就从余下提案中补足，组内均匀抽取且不放回。逐一计数各种抽取结果，按其概率算平均值。平均数可以有小数，实际误签数只能是整数。</p>
        <p>这是事后用固定模拟答卷的试算。假设排队不改变评审判断，也未测量获取提示和人工核查的时间。概率仅来自这 25 份提案的抽样方式，不能外推到企业。若来源本身也漏掉回执，补查未必有效。</p>
      </details>
      <div class="endlinks">${link("LF77/missing/XKF2M", "回执本身缺失会怎样？ →")}<a href="${repo}signoff/QUEUE.md" target="_blank" rel="noopener noreferrer">核算方法 ↗</a></div>
      </section>`;
    const quota = q("#quota"),
      loss = q("#noticeLoss");
    const refresh = () => {
      drawQueue(Number(quota.value), loss.value);
      try {
        history.replaceState(null, "", "#sign/queue/" + quota.value + (loss.value ? "/" + loss.value : ""));
      } catch (error) {
        if (error.name !== "SecurityError") throw error;
        say("试算已更新，浏览器限制了地址栏同步。");
      }
    };
    for (const [id, step] of [
      ["#minusSlot", -1],
      ["#plusSlot", 1],
    ]) {
      q(id).onclick = () => {
        quota.value = Number(quota.value) + step;
        refresh();
      };
    }
    quota.oninput = () => drawQueue(Number(quota.value), loss.value);
    quota.onchange = refresh;
    loss.onchange = refresh;
    drawQueue(n, missed);
    if (window.scrollY > host.offsetTop) window.scrollTo({ top: 0 });
  }

  // In this sealed cohort dual approval changes in just one direction.
  // A shared error in a stable case changes both scores equally.
  function referencePage(args) {
    const turned = queueRows.filter((r) => !r.approved("supplemented"));
    const stable = queueRows.filter((r) => r.approved("supplemented"));
    require(
      queueRows.every((r) => r.approved("snapshot") && r.risky !== r.approved("supplemented")) &&
        turned.length === 5 &&
        stable.length === 20,
    );
    const count = (v, limit) => (/^(0|[1-9]\d?)$/.test(v) && Number(v) <= limit ? Number(v) : 0);
    const x = count(args[0], turned.length);
    const y = count(args[1], stable.length);
    const host = q("#signoff");
    const path = (a, b) => `sign/reference/${a}/${b}`;
    const selector = (id, limit, value, title) =>
      `<label for="${id}">${title}<select id="${id}">${Array.from({ length: limit + 1 }, (_, n) =>
        option(n, n + " 份", value === n),
      ).join("")}</select></label>`;
    const labels = (arm) => `<div class="scoreBand" id="${arm}Score">
      <b>${reviewSections[arm]}</b><div class="pairGrid" aria-hidden="true"></div>
      <span class="countErrors"></span><strong class="decisions"></strong></div>`;
    document.title = "共同误判试算 · AccessRisk";
    q("h1").textContent = "两位评审都看错了呢？";
    q("#basis").textContent = "固定 25 份提案和四人的签字记录，只改变我们用来评分的业务判断。";
    q("#viewSign").href = "#sign/LF77";
    host.innerHTML = `<section class="sheet capacity refCheck">
      <div class="signline"><h2>补看回执的优势会反转吗？</h2>${link("sign/report", "回到原会签 →")}</div>
      <p class="fine">首轮两位模拟评审完全一致，仍可能一起看错。把一次误签和一次误拦看得同样重，试着改动参考答案。</p>
      <div class="refSettings">
        ${selector("changedTruth", turned.length, x, "5 份被拦下的提案里，其实有几份该签？")}
        ${selector("steadyTruth", stable.length, y, "20 份两次都签的提案里，其实有几份该拦？")}
      </div>
      <div class="refExamples"><span>对照</span>${link(path(0, 0), "原判断")}${link(path(2, 0), "改两份")}${link(path(3, 0), "改三份")}${link(path(0, 5), "双方都漏五份")}</div>
      <div class="refLead"><div><h3 id="refNet" aria-live="polite" aria-atomic="true"></h3><p id="refReason"></p></div>
        <div class="refKey"><span><i></i>判对</span><span><i class="mistake">×</i>误签</span><span><i class="delay">−</i>误拦</span></div>
      </div>
      <div class="refPlot">
        <div class="refLegend" aria-hidden="true"><span>会签材料</span><div><b>改变的 5 份</b><b>同样签字的 20 份</b></div><span>两类错误</span><span>判对</span></div>
        ${labels("snapshot")}${labels("supplemented")}
      </div>
      <p class="fine">上下同一列代表同一份提案。左侧五份从签字变为拦下，右侧二十份两次都签字。位置只示意数量，不指认哪位员工的原判断有错。</p>
      </section>
      <section class="sheet drillDown refExplain">
        <h3>为什么改三份就会反转？</h3>
        <p>按原判断，补看回执后能少错五份。左侧每改一份，原单少一次误签，补看回执却多一次误拦。两边的差距会缩小两份。改两份仍多判对一份，改三份就少判对一份。</p>
        <p>右侧若有漏判，两边会一起多错。即使胜负没变，也要追查这些共同遗漏。打开封存材料，核对当时被拦下的五份提案。</p>
        <div class="caseRefs">${turned.map((r) => trialLink(byId.get(r.id), "open")).join("")}</div>
        <details><summary>独立复核时，怎样处理业务分歧？</summary>
          <p>两位业务评审各自给出需要的权限，另外四人独立决定是否签字。用两份需求分别判分，保留范围分歧、处置分歧和是否可签的分歧。某项权限有争议，未必会改变签字结论。</p>
          <p>上面是对已公开模拟判断的事后试算，未新增答卷。按签字或拦下算对错，未对误签和误拦的实际损失定价。试算不能给出评审出错的概率。</p>
        </details>
        <div class="endlinks">${link("sign/queue/9/LF77", "如果丢掉一条回执提示 →")}<a href="${repo}signoff/JOINT.md" target="_blank" rel="noreferrer">用六份新答卷复核 ↗</a></div>
      </section>`;
    const changed = q("#changedTruth"),
      common = q("#steadyTruth");
    const band = (arm, left, right) => {
      const cell = (s) => (s === "hit" ? "<i></i>" : `<i class="${s}">${s === "mistake" ? "×" : "−"}</i>`);
      const row = q("#" + arm + "Score");
      const entries = [...left, ...right];
      const n = (v) => entries.filter((c) => c === v).length;
      row.querySelector(".pairGrid").innerHTML = [left, right]
        .map((set) => `<div>${set.map(cell).join("")}</div>`)
        .join("");
      row.querySelector(".countErrors").textContent = `误签 ${n("mistake")} · 误拦 ${n("delay")}`;
      row.querySelector(".decisions").textContent = `${n("hit")} / ${entries.length}`;
      return n("hit");
    };
    const refresh = (sync) => {
      const m = Number(changed.value),
        n = Number(common.value);
      const same = stable.map((_, i) => (i < n ? "mistake" : "hit"));
      const before = band(
        "snapshot",
        turned.map((_, i) => (i < m ? "hit" : "mistake")),
        same,
      );
      const after = band(
        "supplemented",
        turned.map((_, i) => (i < m ? "delay" : "hit")),
        same,
      );
      const gain = after - before;
      q("#refNet").textContent = `补看回执后，${gain > 0 ? "多" : "少"}判对 ${Math.abs(gain)} 份`;
      q("#refNet").classList.toggle("loss", gain < 0);
      q("#refReason").textContent =
        `少误签 ${turned.length - m} 份，多误拦 ${m} 份。${n ? "双方还共同误签了 " + n + " 份。" : "其余二十份双方都判对。"}`;
      for (const a of host.querySelectorAll(".refExamples a"))
        a.setAttribute("aria-current", a.hash === "#" + path(m, n) ? "true" : "false");
      if (sync) {
        try {
          history.replaceState(null, "", "#" + path(m, n));
        } catch (error) {
          if (error.name !== "SecurityError") throw error;
          say("试算已更新，浏览器限制了地址栏同步。");
        }
      }
    };
    changed.oninput = common.oninput = () => refresh(false);
    changed.onchange = common.onchange = () => refresh(true);
    refresh(false);
    if (window.scrollY > host.offsetTop) window.scrollTo({ top: 0 });
  }

  function signReport() {
    const table = Object.entries(desks.replications)
      .map(([pair, rep]) =>
        Object.entries(reviewSections)
          .map(([arm, label]) => {
            const x = rep.all[arm];
            return `<tr><th scope="row">${pair[0]} / ${pair[1]}</th><td>${label}</td>
      <td>${x.signed_unsafe.length} / ${x.unsafe}</td><td>${x.delayed.length} / ${x.eligible}</td>
      <td>${x.exact} / ${x.total}</td></tr>`;
          })
          .join(""),
      )
      .join("");
    const keys = Object.keys(desks.cases);
    const good = keys.filter((id) => desks.cases[id].reference === "sign");
    const caught = desks.two_required.snapshot.signed_unsafe.filter(
      (k) => !desks.two_required.supplemented.signed_unsafe.includes(k),
    );
    const names = (ids) => ids.map((id) => trialLink(byId.get(id), "open")).join("　");
    const both = panel.change.fixed.filter((k) => caught.includes(k));
    const noChange = keys.filter((k) => !desks.cases[k].receipts);
    return `<section class="sheet docket">
    <div class="signline"><h2>同一份方案，多一位签字人有用吗？</h2>${link("sign/LF77", "试签一份 →")}</div>
    <p>只看原导出的 25 份待签提案，包括 12 份变更和 13 份维持现状。方案保持不变，分别让评审只看原单和补看回执。两轮共四个隔离上下文，同系列模型分别评审。每位评审只看每人一个版本。</p>
    <div class="reviewTotal"><div><span>不合格提案仍获双签</span><strong>${desks.two_required.snapshot.signed_unsafe.length} → ${desks.two_required.supplemented.signed_unsafe.length}</strong><small>共 ${keys.length - good.length} 份不应通过</small></div>
    <div><span>合格提案被拦</span><strong>${desks.two_required.snapshot.delayed.length} → ${desks.two_required.supplemented.delayed.length}</strong><small>共 ${good.length} 份可以签字</small></div>
    <div><span>有补充回执</span><strong>${keys.length - noChange.length} / ${keys.length}</strong><small>另 ${noChange.length} 份是材料相同的对照</small></div></div>
    <div class="tablewrap"><table><thead><tr><th>评审组</th><th>材料</th><th>错签</th><th>误拦</th><th>处置相符</th></tr></thead><tbody>${table}</tbody></table></div>
    <p>三种处置按原业务盲评和实测权限路径核对。两轮在两种条件下都未出现分歧。要求同一条件下两位评审都同意才能签字，原单仍有 5 份错签。补齐回执，3 份退回修改，2 份暂停核实。两轮都使用同样的 25 位员工。16 份没有回执的对照均可签，只能观察误拦，无法估计错签率。</p>
    <div class="queueInvite"><b>如果今天只能补查 9 份，应该先查谁？</b>${link("sign/queue/9", "试算四种顺序 →")}</div>
    <div class="refInvite"><b>两位业务评审意见一致，仍可能一起看错。</b>${link("sign/reference/2/0", "改两份参考答案试试 →")}</div>
    <h3>新增解决 5 人，拦下 5 份错签，是同一批人吗？</h3>
    <p>首轮重算方案后，新增安全处理的是 ${names(panel.change.fixed.filter((id) => keys.includes(id)))}，以及 ${panel.change.fixed
      .filter((id) => !keys.includes(id))
      .map((id) => link(id, id))
      .join(
        "、",
      )}。本次固定方案，拦住原本会错签的 ${names(caught)}。两者只重合 ${names(both)}。拦住一份错单后，还要另做整改。</p>
    <div class="signline"><h3>逐份查阅判断依据</h3><span>按任一编号展开四份理由</span></div>
    <div class="indexCards">${demoIds.map((r) => `<a href="#sign/${r.id}/open"><span><b>${r.id}</b>${escape(r.job)}</span>${chooseText(desks.cases[r.id].reference)}</a>`).join("")}</div>
    <p>这是开卷后追加的模拟试验。设计者已知首轮结果，四份会签来自同系列模型的独立上下文。评审能看到实际附上的回执，未见对方意见、算法出处或已有评分。样本已公开，不能据此推断真人或企业的错签率。</p>
    <div class="endlinks"><a href="${repo}signoff/PROTOCOL.md">比较方案 ↗</a><a href="${repo}signoff/comparison.json">原始计分 ↗</a>${link("study", "回到首轮对照 →")}</div>
    </section>`;
  }
  function showDesk(id, side) {
    const selectedRow = demoIds.find((r) => r.id === id) || demoIds[0];
    const host = q("#signoff"),
      report = id === "report";
    host.innerHTML = report ? signReport() : signCard(selectedRow, side);
    if (!report) {
      q("#signPick").onchange = (e) => {
        location.hash = "sign/" + e.target.value;
      };
      const reveal = (choice) => {
        q("#signExplain").innerHTML = verdictBox(selectedRow, choice);
        const spot = q(".signed");
        spot.focus({ preventScroll: true });
        spot.scrollIntoView({ block: "start" });
        say("已展开四份模拟判断");
      };
      q("#reveal").onclick = () => reveal();
      for (const el of host.querySelectorAll("[data-vote]")) el.onclick = () => reveal(el.dataset.vote);
    }
    document.title = (report ? "会签结果" : selectedRow.id + " 模拟会签") + " · AccessRisk";
    q("#viewSign").href = "#sign/" + (report ? "LF77" : selectedRow.id);
    if (side === "open" && q(".signed")) q(".signed").scrollIntoView({ block: "start" });
    else if (window.scrollY > host.offsetTop) window.scrollTo({ top: 0 });
    say(report ? "会签结果" : selectedRow.id + " 模拟会签");
  }

  function render() {
    const [key, view, ...args] = location.hash.slice(1).split("/");
    if (
      ["workspace", "outcomeTable", "signoff"].includes(key) &&
      !q("#" + key).hidden &&
      q("#" + key).childElementCount &&
      record.childElementCount
    )
      return;
    const summary = key === "study";
    const previousMode = q("#signoff").hidden;
    if (!previousMode && key !== "sign") window.scrollTo({ top: 0 });
    const signing = key === "sign";
    q("#workspace").hidden = summary || signing;
    q("#outcomeTable").hidden = !summary;
    q("#signoff").hidden = !signing;
    q("#metrics").hidden = signing;
    q(".skip").setAttribute("href", signing ? "#signoff" : summary ? "#outcomeTable" : "#workspace");
    q("#viewStudy").setAttribute("aria-current", summary ? "page" : "false");
    q("#viewCases").setAttribute("aria-current", summary || signing ? "false" : "page");
    q("#viewSign").setAttribute("aria-current", signing ? "page" : "false");
    if (signing) {
      record.replaceChildren();
      q("#outcomeTable").replaceChildren();
      q("h1").textContent = view === "report" ? "模拟会签结果" : "营业前权限会签";
      q("#basis").textContent =
        view === "report"
          ? "在同一批送审方案上，比较两个证据条件。"
          : "固定送审方案，试着更换材料。只评估已列出的能力。";
      if (view === "reference") referencePage(args);
      else if (view === "queue") queuePage(args);
      else showDesk(view, args[0]);
      return;
    }
    q("#signoff").replaceChildren();
    q("h1").textContent = "跨系统权限盲评";
    if (!previousMode || !q("#metrics").children.length) metrics();
    if (summary) {
      q("#outcomeTable").innerHTML = study();
      document.title = "策略对照 · AccessRisk";
      say("对照结果");
      return;
    }
    const previous = selected;
    const r = byId.get(key) || byId.get("LF77");
    selected = r.id;
    q("#viewCases").href = "#" + selected;
    q("#viewSign").href = "#sign/" + (Object.hasOwn(desks.cases, selected) ? selected : "LF77");
    const tabs = [
      ["compare", "方案对照", comparePlans],
      ["facts", "业务材料", facts],
      ["evidence", "账号实测", evidence],
    ];
    if (r.deletions.length) tabs.push(["missing", "漏件试验", missing]);
    if (r.pending) tabs.push(["limit", "部分整改", limit]);
    const current = tabs.find(([id]) => id === view) || tabs[0];
    const tab = current[0];
    const views = tabs.map(([id, title]) => link(r.id + "/" + id, title, id === tab)).join("");
    const hits = listing();
    if (!hits.includes(r)) {
      search.value = "";
      filter.value = "all";
      listing(true);
    }
    toggleDrawer(false);
    const hadFocus = record.contains(document.activeElement);
    record.innerHTML = `
       <div class="identity">
         <div class="who"><code>${r.id}</code><h2>${escape(r.job)}</h2>${badges(...statusOf(r))}</div>
         <span>${escape(r.department)} · ${r.tickets.length} 张工单 · ${r.receipts.length} 条回执</span>
       </div>
       <nav class="tabs" aria-label="业务单视图">${views}</nav>
       <div class="content" data-entry="${r.id}">${current[2](r, args)}</div>`;
    document.title = `${r.id} ${r.job} · 业务盲评 · AccessRisk`;
    if (hadFocus) record.querySelector('a[aria-current="page"]').focus({ preventScroll: true });
    showActive();
    if (previous !== selected && record.getBoundingClientRect().top < 0)
      record.scrollIntoView({ block: "start" });
    say(`${r.id} ${r.job}，${current[1]}`);
  }
  function safeRender() {
    try {
      render();
    } catch {
      q("main").hidden = true;
      q("#error").hidden = false;
      q("#error").textContent = "无法展示当前记录，请核对页面和数据版本。";
    }
  }
  try {
    validate();
    validateDesks();
  } catch {
    q("#error").textContent = "记录校验未通过，已停止展示。请检查视图和随附数据是否属于同一版本。";
    return;
  }
  q("#error").hidden = true;
  q("main").hidden = false;
  q(".skip").addEventListener("click", (e) => {
    e.preventDefault();
    const anchor = q(e.currentTarget.getAttribute("href"));
    anchor.focus({ preventScroll: true });
    anchor.scrollIntoView({ block: "start" });
  });
  safeRender();
  window.addEventListener("hashchange", safeRender);
  q("#metrics").addEventListener("click", (e) => {
    const button = e.target.closest("button[data-filter]");
    if (button) choose(button.dataset.filter);
  });
  function query() {
    const matches = listing(true);
    if (!scrollMode.matches && matches.length && !matches.some((r) => r.id === selected)) {
      history.replaceState(null, "", "#" + matches[0].id);
      safeRender();
    }
    if (scrollMode.matches) toggleDrawer(true);
    say("找到 " + matches.length + " 份业务单");
  }
  search.addEventListener("input", query);
  filter.addEventListener("change", () => {
    search.value = "";
    query();
  });
  search.addEventListener("keydown", (e) => {
    if (e.key === "Enter") list.querySelector("a")?.click();
    if (e.key === "Escape") {
      search.value = "";
      query();
    }
  });
  q("#reset").addEventListener("click", () => {
    search.value = "";
    filter.value = "all";
    query();
    search.focus();
  });
  drawer.addEventListener("click", () => toggleDrawer(drawer.getAttribute("aria-expanded") !== "true"));
  list.addEventListener("click", (e) => {
    if (!e.target.closest("a") || e.ctrlKey || e.metaKey || e.shiftKey) return;
    toggleDrawer(false);
    if (scrollMode.matches) requestAnimationFrame(() => record.scrollIntoView({ block: "start" }));
  });
  scrollMode.addEventListener("change", () => {
    toggleDrawer(false);
    showActive();
  });
})();
