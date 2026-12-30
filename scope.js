(() => {
  "use strict";
  const data = window.QUOTE_SCOPE;
  const duties = window.QUOTE_CONTACTS;
  const $ = (s) => document.querySelector(s);
  const h = (x) => String(x).replace(/[&<>"']/g, (ch) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]);
  const arms = {
    fixed: ["原公司", "严格最小"],
    expanded: ["获批扩区", "严格最小"],
    keep: ["获批扩区", "保留可选"],
  };
  const regions = { A: "华东", B: "华南" };
  const rights = { self: "本人报价", pool: "待分配报价", peer: "同事报价", view: "查看看板", edit: "编辑看板" };
  const sourceNames = {
    east: "华东查看团队", south: "华南查看团队", east_edit: "华东编辑团队",
    south_edit: "华南编辑团队", direct: "华南个人直授",
  };
  const owners = { workflow: "撤销销售组及编辑能力", dashboards: "调整看板授权来源", company: "增加华南公司资格" };
  const levels = ["不读报价", "仅本人", "本人及待分配", "全区报价"];
  const icon = (name) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${{
    download: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
    print: "M6 8V3h12v5M6 17H3V8h18v9h-3M6 13h12v8H6zM17 11h1",
    hold: "M22 12A10 10 0 1 1 2 12a10 10 0 1 1 20 0ZM9.5 9v6m5-6v6",
    done: "M22 12A10 10 0 1 1 2 12a10 10 0 1 1 20 0ZM7.5 12l3 3 6-6",
    arrow: "M4 12h16m-6-6 6 6-6 6",
    lock: "M5 10h14v11H5zM8 10V7a4 4 0 1 1 8 0v3m4 4v3",
  }[name]}"/></svg>`;
  const permission = (v) => {
    const zone = regions[v[0]];
    if (v.endsWith(".view")) return "查看" + zone + "看板";
    if (v.endsWith(".edit")) return "编辑" + zone + "看板";
    return zone + rights[v.slice(2)];
  };
  const labels = (values) => values.map(permission).join("、") || "无";
  const boardNames = (s) => s.sources.map((x) => sourceNames[x]).join("、") || "无看板授权";
  const firms = (s) => s.companies === "A" ? "华东" : "华东、华南";
  const profile = (s) => ({ own: "个人销售组", all: "全部报价组" }[s.sales] || `只读 ${s.sales}`);
  const read = (s) => [...s.orders.read, ...s.dashboards];
  const minus = (a, b) => a.filter((x) => !b.includes(x));
  const optional = (row) => minus(row.plan.allowed, row.plan.required);
  const issue = (r, s) => ({
    extra: minus(read(s), r.plan.allowed),
    gap: minus(r.plan.required, read(s)),
    conflict: ["A", "B"].filter((z) => read(s).includes(z + ".peer") && read(s).includes(z + ".edit")),
  });
  const targets = (row) => row.arm === "keep"
    ? row.plan.allowed.filter((k) => row.plan.required.includes(k) || read(row.steps[0]).includes(k))
    : row.plan.required;
  const idFirst = ["HB6XF", "LY38P", "RCQ7", "HXY3F"];
  const byKey = new Map();
  let ids, current, selected, level = "12", context = "AB";
  const lookup = (id, arm) => byKey.get(id + "/" + arm);
  const route = (r, step) => `#${r.id}/${r.arm}${step === undefined ? "" : "/" + step}`;
  const oldLink = (r) => `blind.html#${r.id}/limit/sales`;
  const armTitle = (key) => arms[key].join(" · ");

  function action(r, i) {
    if (!i) return "原始权限";
    const s = r.steps[i], prev = r.steps[i - 1];
    if (s.system === "Odoo") return (s.companies === prev.companies ? "替换销售组" : "扩区并替换销售组");
    const added = minus(s.sources, prev.sources)[0], dropped = minus(prev.sources, s.sources)[0];
    const name = sourceNames[added || dropped];
    return (added ? "加入" : dropped === "direct" ? "撤销" : "退出") + name;
  }

  function describe(r, i) {
    const s = r.steps[i], prev = r.steps[i - 1];
    if (!i) return `${profile(s)}覆盖${firms(s)}。${s.sales === "own"
      ? "个人销售组还会读到待分配报价。" : "同一区内，本人、待分配和同事报价都可读。"}`;
    if (s.system === "Odoo") {
      const replacing = `撤下${profile(prev)}，改用只读 ${s.sales}（华东${levels[s.sales[0]]}，华南${levels[s.sales[1]]}）。`;
      return replacing + (s.companies !== prev.companies ? "同一事务增加华南公司资格，主公司仍为华东。" : "公司范围不变。");
    }
    const unchanged = !minus(read(prev), read(s)).length && !minus(read(s), read(prev)).length;
    const fixed = issue(r, prev).conflict.length > issue(r, s).conflict.length;
    return action(r, i) + "。" + (unchanged ? "其他来源仍然生效，可用权限没有变化。"
      : fixed ? "不再同时具备同区同事报价读取与看板编辑权限。" : "看板权限已由账号重新核对。");
  }

  function business(r) {
    return ["A", "B"].flatMap((z) => {
      const needed = r.plan.required.filter((x) => x[0] === z);
      const n = needed.filter((x) => !x.endsWith("view")).length;
      const words = [n && ["", "本人报价", "本人及待分配报价", "三类报价"][n],
        needed.includes(z + ".view") && "查看看板"].filter(Boolean);
      return words.length ? [regions[z] + " · " + words.join("、")] : [];
    }).join("　");
  }

  function summary(r) {
    const a = data.summary.arms[r.arm];
    $("#introText").textContent = `${r.plan.as_of}　合成业务 · 只读复核`;
    $("#arms").innerHTML = Object.entries(arms).map(([arm, parts]) =>
      `<a href="#${r.id}/${arm}" data-arm="${arm}" ${r.arm === arm ? 'aria-current="true"' : ""}>
        ${parts[0]}<span>${parts[1]}</span></a>`).join("");
    const metric = (label, before, after) =>
      `<div><span>${label}</span><b>${before === null ? "" : `<small>${before}</small>${icon("arrow")}`}${after}</b></div>`;
    $("#numbers").innerHTML = `<div class="resolved"><span>整组达标</span><b>${a.resolved}<small> / ${ids.length} 人</small></b>
      <div class="track" aria-hidden="true">${ids.map((_, i) => `<i class="${i < a.resolved ? "on" : ""}"></i>`).join("")}</div></div>
      ${metric("越界权限", a.excess_before, a.excess)}${metric("必需缺口", a.gap_before, a.gap)}
      ${metric("职责冲突", a.conflicts_before, a.conflicts)}${metric("必需中断", null, a.interruptions)}
      ${metric("可选保留", null, a.optional)}`;
    $("#assumption").innerHTML = `${icon("lock")}<span>模拟审批 · 假设业务方确认无需原销售组的编辑等功能，看板变更另批。${
      r.arm === "fixed" ? "公司范围不变。" : "仅 HB6XF 另获华南扩区批准。"}${
      r.arm === "keep" ? "只保留原已持有的可选权限。" : ""} <a href="#${r.id}/${r.arm}/contacts">单查兼岗</a> <a id="compareOrder" href="${combinedLink(r.id,r.id === delayedId ? "late" : "safe")}">${r.id === delayedId?"对比扩区顺序":"同账号验收"} →</a></span>`;
    $("#comparison").innerHTML = `<table><thead><tr><th>整组终态</th><th>达标</th><th>越界</th><th>缺口</th>
        <th>保留可选</th><th>变更数</th></tr></thead><tbody>
      ${Object.keys(arms).map((arm) => [arm, data.summary.arms[arm]]).map(([arm, v]) => `<tr class="${arm === r.arm ? "chosen" : ""}">
        <th><a href="#${r.id}/${arm}">${armTitle(arm)}</a></th><td>${v.resolved}/12</td><td>${v.excess}</td>
        <td>${v.gap}</td><td>${v.optional}</td><td>${v.actions}</td></tr>`).join("")}</tbody></table>
      <p>三种条件使用同一批 12 人，每人每种条件有独立账号。变更数按 Odoo 事务和单次看板来源调整计。
      <a href="#HB6XF/fixed">HB6XF</a> 需要另批公司范围。${ids.filter((id) => optional(lookup(id, r.arm)).length)
        .map((id) => `<a href="#${id}/keep">${id}</a>`).join("、")} 已获准选择保留华南待分配报价。</p>`;
  }

  function badge(r) {
    if (r.pending.length) return '<em class="wait">待扩区</em>';
    if (r.plan.owners.includes("company")) return '<em class="ok">已扩区</em>';
    if (optional(r).length) return '<em class="opt">可选</em>';
    if (issue(r, r.steps[0]).conflict.length) return '<em class="wait">原有冲突</em>';
    return "";
  }

  function directory() {
    const q = $("#search").value.trim().toLowerCase();
    const rows = ids.map((id) => lookup(id, current.arm));
    const filtered = rows.filter((r) => [r.id, r.department, r.job, ...r.plan.tickets]
      .some((text) => text.toLowerCase().includes(q)));
    $("#reset").hidden = !q;
    $("#count").textContent = q ? `${filtered.length} / ${ids.length}` : ids.length;
    $("#people").innerHTML = filtered.map((r) =>
      `<a href="${personLink(r)}" data-id="${r.id}" ${current.id === r.id ? 'aria-current="true"' : ""}>
        <code>${r.id}</code><span>${h(r.job)}</span>${badge(r)}</a>`).join("")
      || "<p>没有匹配的员工</p>";
    $("#selectPerson").innerHTML = rows.map((r, i) =>
      `<option value="${r.id}">${i + 1} / ${ids.length}　${r.id} · ${h(r.job)}</option>`).join("");
    $("#selectPerson").value = current.id;
    $("#previous").disabled = current.id === ids[0];
    $("#next").disabled = current.id === ids.at(-1);
  }

  function status(r, s, key) {
    const held = read(s).includes(key), before = read(r.steps[0]).includes(key);
    const must = r.plan.required.includes(key), may = optional(r).includes(key);
    if (!held && must) return ["missing", "缺少", "○"];
    if (held && !must && !may) return ["extra", "越界", "!"];
    if (may && held) return ["optional", "可选", "◇"];
    if (may && before) return ["released", "已撤回", "−"];
    if (!held && before) return ["removed", "移除", "−"];
    if (!held) return ["none", "—", ""];
    return before ? ["retained", "保留", "✓"] : ["added", "补齐", "+"];
  }

  function matrix(r, s) {
    const problems = issue(r, s);
    const caption = `越界 ${problems.extra.length}　缺口 ${problems.gap.length}　冲突 ${problems.conflict.length}`;
    const cell = (key) => {
      const [type, text, symbol] = status(r, s, key);
      return `<td><button type="button" class="cell ${type}" data-key="${key}" aria-pressed="false"
        aria-label="${permission(key)}，${text === "—" ? "未授予" : text}">
        <i aria-hidden="true">${symbol}</i>${text}</button></td>`;
    };
    return `<section class="scope"><div class="bar"><h3>有效权限 <small>相对初态</small></h3>
        <span id="issues">${caption}</span></div>
      <table id="matrix" aria-label="两区当前权限和初态的对照">
        <thead><tr><th scope="col" rowspan="2">区域</th><th colspan="3" scope="colgroup">Odoo <span>· 报价</span></th>
          <th colspan="2" scope="colgroup">Grafana <span>· 看板</span></th></tr>
        <tr>${["本人", "待分配", "同事", "查看", "编辑"].map((x) => `<th scope="col">${x}</th>`).join("")}</tr></thead>
        <tbody>${["A", "B"].map((z) => `<tr><th scope="row">${regions[z]} <small>${z}</small></th>
          ${Object.keys(rights).map((k) => cell(z + "." + k)).join("")}</tr>`).join("")}</tbody></table>
      <p id="cellInfo" aria-live="polite"></p></section>`;
  }

  function explain(key) {
    const r = current, s = r.steps[selected];
    document.querySelectorAll(".cell").forEach((b) => b.setAttribute("aria-pressed", String(key === b.dataset.key)));
    const req = r.plan.required.includes(key) ? "必需" : optional(r).includes(key) ? "已获准可选" : "任务范围外";
    const got = (x) => read(x).includes(key) ? "已授予" : "未授予";
    const goal = targets(r).includes(key)
      ? (read(r.steps[0]).includes(key) ? "保留" : "补齐")
      : (read(r.steps[0]).includes(key) ? "撤回" : "不授予");
    $("#cellInfo").innerHTML = `<strong>${permission(key)}</strong> · ${req}　初态${got(r.steps[0])}
      <span aria-hidden="true">→</span> 当前${got(s)}　<span>目标${goal}</span>`;
  }

  function trace(r, i) {
    if (r.pending.length) {
      return `<div class="hold">${icon("hold")}<div><strong>整单暂停，等待华南公司审批</strong>
        <p>工单只证明工作需要。Odoo 与 Grafana 均未变更，当前仅有初态记录。</p></div>
        <a href="#${r.id}/expanded">对比获批后 ${icon("arrow")}</a></div>`;
    }
    return `<nav id="steps" aria-label="选择实测步骤">${r.steps.map((s, n) =>
      `<a href="${route(r, n)}" data-step="${n}" ${i === n ? 'aria-current="step"' : ""}>
        <b>${n}</b><span>${n ? s.system : "初态"}<small>${action(r, n)}</small></span></a>`).join("")}</nav>
      <p id="operation"><b>第 ${i} 步</b>${describe(r, i)}</p>`;
  }

  function samples(p, order) {
    if (!p) return "";
    return `<div class="sample"><h4>${order} · ${regions[p.zone]}看板${p.expected ? "开放" : "收回"}</h4>
      <table><thead><tr><th>经过时间</th><th>列表可见</th><th>GET</th></tr></thead><tbody>
      ${p.samples.map((x) => `<tr><td>${(x.ms / 1000).toFixed(2)} 秒</td><td>${x.listed ? "是" : "否"}</td>
        <td>${x.get}</td></tr>`).join("")}</tbody></table></div>`;
  }

  function evidence(r, s) {
    const verdict = s.denied_updates.length === 2 ? "各尝试修改一条，均被拒绝" : "旧销售组未做修改测试";
    const scope = /^\d{2}$/.test(s.sales)
      ? `（华东${levels[s.sales[0]]}，华南${levels[s.sales[1]]}）` : "";
    return `<section class="evidence"><div class="bar"><h3>账号实测 <small>第 ${s.step} 步</small></h3>
        <span class="matched">${icon("done")}正逆两轮权限一致</span></div>
      <dl>
        <dt>Odoo</dt><dd><b>${profile(s)}</b>${scope} · 公司范围为${firms(s)}<br>
          报价与明细各可读 ${s.orders.read.length} / 6 条，列表与逐条读取一致。${verdict}。</dd>
        <dt>Grafana</dt><dd><b>${boardNames(s)}</b><br>${s.dashboards.length ? labels(s.dashboards) : "两区看板均不可见"}。${
          s.probe ? `正序采样至 ${(s.probe.samples.at(-1).ms / 1000).toFixed(2)} 秒，连续两次符合目标。` : ""}</dd>
      </dl>
      <details id="raw"><summary>查看读回证据${s.probe ? "与看板采样" : ""}</summary>
        <div class="body">
        ${s.probe ? `<p>列表和单项 GET 可能短暂不同步。两者连续两次都符合目标后才确认。时间为本次样本，不能据此承诺生效时限。</p>
          <div class="pair">${samples(s.probe, "正序")}${samples(s.reverse_probe, "逆序")}</div>` : ""}
        <p>以下为本步记录。报价对象为草稿及其明细，修改测试各取一条可见记录。</p>
        <pre tabindex="0">${h(JSON.stringify(s, null, 2))}</pre></div>
      </details>
      <details id="basis"><summary>工单与模拟审批 <small>${r.plan.tickets.join(" · ")}</small></summary>
        <div class="body">
        <p class="memo">“${h(r.memo)}”</p>
        <p>以上为业务背景，实际范围以生效工单及签署回执为准。<a href="${oldLink(r)}">核对原始复核记录 ↗</a></p>
        <p>必需权限　${labels(r.plan.required)}<br>可选权限　${labels(optional(r))}</p>
        <ul class="owners">${r.plan.owners.map((o) => `<li>${owners[o]}
          <b class="${r.pending.includes(o) ? "wait" : "ok"}">${r.pending.includes(o) ? "缺少独立审批" : "模拟通过"}</b></li>`).join("")}</ul>
        <p>假设每份审批均由独立负责人作出，且只适用于这份方案和当天。撤销销售组会一并影响编辑及其他功能，未确认无需这些能力时应暂停。</p>
        <p>方案摘要 <code>${r.plan.proposal_sha256}</code></p></div>
      </details>
      </section>`;
  }

  const contactArms = {reset: "整组重置", patch: "保留联系人组", bounded: "另限联系人"};
  const regional = (keys) => keys.map(z => regions[z]).join("、") || "无";
  function contactLines(id) {
    const c = duties.people[id];
    return Object.entries(contactArms).map(([key, name]) => {
      const {read, edit} = c.arms[key];
      const extra = [...new Set([...minus(read, c.was), ...minus(edit, c.was)])];
      const missing = minus(c.was, edit);
      const issue = [missing.length && "丢失" + regional(missing) + "编辑",
        extra.length && "多开" + regional(extra) + (edit.includes("B") ? "读写" : "读取")].filter(Boolean);
      return {name, key, read: regional(read), edit: regional(edit), issue: issue.join("、") || "符合原范围",
        exact: !issue.length, passed: duties.summary.arms[key].both_exact};
    });
  }
  function contactReview(r) {
    const c = duties.people[r.id], limit = c.arms.bounded.ceiling;
    return `<details id="contactReview">
      <summary>兼岗实验 · 整改会影响维护联系人吗？ <small>单独检查</small></summary>
      <div class="body">
        <h3>${r.id} 还要维护${regional(c.was)}的联系人</h3>
        <p>额外假设每人兼管原公司通讯录，模拟批准扩区后的严格报价方案。另起空库，每区放一位测试联系人，分别核对查阅和实际修改。下表独立于上方工单与步骤。</p>
        <table class="duties">
          <thead><tr><th>处理方法</th><th>可读取</th><th>可修改</th><th>${r.id} 兼岗结果</th><th>全组达标</th></tr></thead>
          <tbody>${contactLines(r.id).map(x=>`<tr data-check="${x.key}"><th scope="row">${x.name}</th>
            <td>${x.read}</td><td>${x.edit}</td>
            <td class="${x.exact ? "within" : "miss"}">${x.issue}</td><td>${x.passed} / 12</td></tr>`).join("")}</tbody>
        </table>
        <p>${limit ? "新任务需要读华南报价。只保留通讯录管理组会同时开放华南联系人的读取和修改。另经确认把通讯录限定在华东后，报价仍能正常读取。"
          : "这个账号没有扩大公司范围，定向替换销售组已足够。联系人区域上限只加在 HB6XF 上。"} 三种做法都让 12 人读到各自需要的报价，但整组重置会丢掉 21 项原有的联系人编辑能力。</p>
        <p class="cases">两轮均按普通账号重读，并在数据库独立确认写入。仅覆盖指定的公司联系人及编号字段。
          <a href="https://github.com/BryanXu3/AccessRisk/tree/main/research/quote_scope/contacts" target="_blank" rel="noreferrer">查阅兼岗实验 ↗</a></p>
      </div>
    </details>`;
  }

  // A separate paired capture. Never borrow an account or a read from the desk study.
  const together = window.QUOTE_COMBINED;
  const delayedId = "HB6XF";
  const groupUri = "https://github.com/BryanXu3/AccessRisk/tree/main/research/quote_scope/combined";
  const combinedLink = (id, path = "safe", step) => `#${id}/expanded/combined/${path}${step === undefined ? "" : "/" + step}`;
  let activePair;
  const personLink = r => activePair ? combinedLink(r.id) : route(r);

  function pairState(id, routePath, index) {
    const late = routePath === "late" && id === delayedId;
    const entry = late ? together.control : together.people[id];
    const first = id === delayedId ? 1 : entry.steps.length - 1;
    const i = /^(0|[1-9]\d*)$/.test(index) && Number(index) < entry.steps.length ? Number(index) : first;
    return {entry, late, i, s: entry.steps[i], path: late ? "late" : "safe"};
  }

  function changeTitle(entry, n) {
    if (n === 0) return "初始账号";
    const s = entry.steps[n], before = entry.steps[n-1];
    if (s.system === "Odoo") {
      if (s.companies !== before.companies) return s.ceiling ? "扩区并限目录" : "扩区未限目录";
      return s.ceiling && !before.ceiling ? "补上目录限制" : "替换销售组";
    }
    const add = minus(s.sources, before.sources)[0];
    const from = add || minus(before.sources, s.sources)[0];
    return (add ? "加入" : "移除") + sourceNames[from];
  }

  const differs = s => s.missing_read.length || s.missing_edit.length || s.excess_read.length || s.excess_edit.length;
  function combinedVerdict(p) {
    const {entry,late,i,s} = p;
    const prior = entry.steps.slice(0,i).some(differs);
    if (entry.held) return ["hold","本案暂缓","审批不齐，维持已有配置。"];
    if (differs(s)) {
      return ["bad","联系人范围超出原职责",
        `公司范围已加入华南，目录限制还未生效。普通账号可读华南联系人，也成功修改了编号。另一条连接确认修改已落库。`];
    }
    if (prior) {
      return ["warn",i === entry.steps.length - 1 ? "终态符合，过程未通过" : "目录已收窄，早先的变化仍须记录",
        "现在只能维护华东联系人。第 1 步已多读、多改一次。收回权限后编号仍保留，应单独复核该次修改。"];
    }
    if (i === 0) return ["start","先确定必须保住的工作","以原联系人区域为基线。报价、明细和两张看板按原账号实测，下一步再对照新任务。"];
    if (i === entry.steps.length-1) return [
      entry.path_exact ? "ok" : "warn",entry.path_exact ? "终态与已测过程均符合" : "全程仍需复核",
      "检查每次提交后是否丢失已满足的必需权限、新增越界或影响联系人。未测两次检查之间的瞬时状态。"];
    if (!late && entry.id === delayedId && i === 1) return ["ok","南区报价已开放，目录仍限华东",
      "在一次 Odoo 提交里改公司、换销售组并限制联系人。南区联系人读取和修改均未通过。看板还需分步调整。"];
    return ["start","继续核对下一项变更","本步完成后，联系人仍在原有范围。下表列出距离严格报价和看板目标还差什么。"];
  }

  function combinedRows(p) {
    const {entry,s} = p, wanted = entry.required;
    const quotes = wanted.filter(k=>!/\.(view|edit)$/.test(k));
    const boards = wanted.filter(k=>!quotes.includes(k));
    const rows = [
      ["报价头",quotes,s.orders,labels],
      ["报价明细",quotes,s.lines,labels],
      ["看板",boards,s.dashboards,labels],
      ["读联系人",entry.directory,s.read,regional],
      ["改联系人编号",entry.directory,s.edit,regional],
    ];
    return rows.map(([name,goal,got,print],n) => {
      const rest=minus(got,goal).length, gap=minus(goal,got).length;
      const note=[rest && "多 "+rest, gap && "缺 "+gap].filter(Boolean).join(" · ");
      return {name, goal:print(goal), got:print(got), note:note || "一致",
        state: note ? n>2 ? "bad" : "diff" : "match"};
    });
  }

  function pairTrace(p) {
    const {entry,late,i,s,path} = p;

    const modes = [false,true].map(otherLate => {
      const tag = otherLate ? "late" : "safe";
      // Compare equivalent business changes after the extra ERP step in the control.
      const next = otherLate === late || i < 2 ? i : otherLate ? i+1 : i-1;
      return `<a href="${combinedLink(entry.id,tag,next)}" data-path-choice="${tag}"
        ${late === otherLate ? 'aria-current="true"' : ""}>${otherLate?"晚一步限制":"同时限制"}</a>`;
    }).join("");
    const tabs=entry.steps.map((step,j) => `<a href="${combinedLink(entry.id,path,j)}"
      data-observation="${j}" ${j===i?'aria-current="step"':""} ${differs(step)?'class="attention"':""}>
      <b>${j}</b><span>${changeTitle(entry,j)}</span></a>`).join("");
    const switcher=entry.id===delayedId?`<nav id="pathSwitch" aria-label="目录限制生效顺序">${modes}</nav>`:
      `<a href="${combinedLink(delayedId,"late",1)}">看扩区先后对照 →</a>`;
    const [tone,title,explain]=combinedVerdict(p);
    return `<div class="bar paired-title"><h3>同一账号逐步验收</h3>${switcher}</div>
      <nav id="pairSteps" aria-label="选择联合验收步骤">${tabs}</nav>
      <div id="combinedDecision" role="status" data-tone="${tone}"><strong>${title}</strong><p>${explain}</p></div>
      <div class="paired-state"><b>第 ${i} 步 · ${s.system === "start"?"初态":s.system}</b>
        <span>${profile(s)} · ${firms(s)}</span><span>${boardNames(s)}</span></div>`;
  }

  function pairBody(p,r) {
    const {entry,late,i,s,path} = p, totals=together.summary;
    const rows = combinedRows(p).map(x=>`<tr data-state="${x.state}">
      <th scope="row">${x.name}</th><td>${x.goal}</td><td>${x.got}</td><td><span>${x.note}</span></td></tr>`).join("");
    const bar=`<div class="identity"><div><h2><code id="person">${r.id}</code><span>${h(r.job)}</span>
        <em class="${late?"wait":"opt"}">${late?"延后对照":"联合验收"}</em></h2>
        <p>${h(r.department)}　<a href="${route(r)}">返回报价整改 ↗</a></p></div>
        <div class="tools">
          <button id="exportPair" type="button" title="导出验收记录" aria-label="导出验收记录">${icon("download")}<span>导出验收</span></button>
          <button id="print" type="button" title="打印" aria-label="打印当前验收记录">${icon("print")}</button>
        </div></div>`;
    return `<section id="combined" data-path="${path}" data-step="${i}">${bar}
      <p class="need"><b>工作需要</b>${business(r)}，保留${regional(entry.directory)}联系人读写。</p>
      ${pairTrace(p)}
      ${entry.id === delayedId ? `<div class="reference" id="southRef">
        <span>华南联系人 · 实存编号</span>
        <code>${h(entry.steps[0].refs.B)}</code><span aria-hidden="true">→</span><code>${h(s.refs.B)}</code>
        <strong>${s.refs.B === entry.steps[0].refs.B ? "未改变" : s.edit.includes("B") ? "已被修改" : "仍留有修改"}</strong>
        </div>`:""}
      <table id="permissionRows">
        <caption>${entry.id} 第 ${i} 步 · 各系统的普通账号回读</caption>
        <thead><tr><th>核对项目</th><th>最终目标</th><th>此步实测</th><th>差异</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
      <p class="paired-note">差异对比最终目标。改动尚未做完时的原有偏差，和变更中新放开的权限分开判断。
        ${s.confirmed === true ? "看板列表与单项打开结果连续两次符合预期。" : ""}</p>
      <div class="pairTotals"><div><span>全程符合</span><b>${totals.path_exact} / ${totals.employees} 人</b></div>
        <div><span>兼岗区域保留</span><b>${totals.retained_regions} / ${totals.start_regions} 项</b></div>
        <div><span>正例检查点</span><b>${totals.bounded_checkpoints} 个</b></div></div>
      <p class="paired-note">以上汇总只计同时保护目录的 12 人。独立对照另用 HB6XF 的一对账号，不并入人数。正反两轮分别从新库开始。</p>
      <details id="pairedProof"><summary>查看账号、证据和判定方式</summary>
        <div class="body"><p>Odoo <code>${h(entry.erp)}</code> · Grafana <code>${h(entry.board)}</code>。在本条路径中始终使用这一对普通账号。
          每次检查均逐条读取两区报价、明细和看板。对两区测试联系人尝试修改编号，另从数据库确认实值。</p>
          <p>全程要求既有必需项不中断，不增加范围外能力或职责冲突，联系人始终保持原范围，最后达到严格目标。
          仅覆盖已提交的检查点与本次合成记录。${late?"故意延后目录限制只用于对照，不得按此顺序执行。":""}</p>
          <p><a href="${groupUri}" target="_blank" rel="noreferrer">核对实测代码与原始记录 ↗</a></p>
          <pre>${h(JSON.stringify(s,null,2))}</pre></div>
      </details>
      <a class="renewal" href="${route(r)}/contacts">另查三种角色替换对兼岗的影响<span>单独实验 →</span></a>
      <div class="printNote"><b>合成账号联合验收 · ${late?"延后目录限制的独立对照":"扩区获批后的严格方案"}</b>
        <p>本页不构成变更审批。普通账号仅在临时实例中回读，两系统分开提交。</p></div>
    </section>`;
  }

  function exportCombined() {
    const p=activePair, {entry,late,i}=p;
    const lines=[`# ${entry.id} 联合验收记录`,"","合成账号，只读记录，不具备审批或执行效力。",
      late ? "独立负对照，故意延后目录限制，不得作为变更方案。" : "严格方案，工作流与目录范围等决定已模拟批准。",
      `- Odoo　${entry.erp}　Grafana　${entry.board}`,`- 许可的目录范围　${regional(entry.directory)}`,
      `- 终态符合　${entry.terminal_exact ? "是" : "否"}　全程符合　${entry.path_exact ? "是" : "否"}`,
      `- 当前查看第 ${i} 步　${combinedVerdict(p)[1]}`,"",
      ...entry.steps.flatMap((s,j) => [
        `## 第 ${j} 步　${changeTitle(entry,j)}`,"",
        `- ${profile(s)} · ${firms(s)} · ${boardNames(s)}`,
        `- 测试联系人实存编号　华东 ${s.refs.A}　华南 ${s.refs.B}`,
        ...combinedRows({entry,s}).map(row=>`- ${row.name}　目标 ${row.goal}　实测 ${row.got}　${row.note}`),"",
      ]),"仅统计提交后的检查点与指定业务对象。",groupUri,""];
    downloadNote(lines,`AccessRisk-${entry.id}-combined-${p.path}-${i}.md`);
  }


  function record(r, i) {
    const s = r.steps[i], held = r.pending.length > 0;
    const state = held ? "待审批" : i === r.steps.length - 1 ? "终态达标" : i ? "调整中" : "初态";
    const open = [...document.querySelectorAll("#review details[open]")].map((x) => x.id);
    $("#review").innerHTML = `<div class="identity">
      <div><h2><code id="person">${r.id}</code><span>${h(r.job)}</span>
        <em class="${held ? "wait" : i === r.steps.length - 1 ? "ok" : ""}">${state}</em></h2>
        <p>${h(r.department)}　<a href="${oldLink(r)}">原单与部分整改 ↗</a></p></div>
      <div class="tools">
        <button id="export" type="button" aria-label="导出建议" title="导出建议">${icon("download")}<span>导出建议</span></button>
        <button id="print" aria-label="打印当前复核记录" title="打印" type="button">${icon("print")}</button>
      </div></div>
      <p class="need"><b>工作需要</b>${business(r)}${optional(r).length ? `<span>另可选${labels(optional(r))}</span>` : ""}</p>
      ${trace(r, i)}${matrix(r, s)}${evidence(r, s)}
      <a id="pairAccess" href="${combinedLink(r.id)}">
        <div><b>同一个账号，调岗过程中还能维护哪些联系人？</b>
          <small>另用模拟获批的严格方案，逐步核对报价、看板和通讯录。</small></div>
        <span>同账号验收 →</span>
      </a>
      ${contactReview(r)}
      ${r.id === "HB6XF" ? '<a class="renewal" href="shift-end.html#closed">华南代理到期后要不要恢复旧角色？<span>查看到期复核 →</span></a>' : ""}
      <div class="printNote"><h3>复核边界</h3><p>${armTitle(r.arm)} · 生效工单 ${r.plan.tickets.join("、")}。
        假设审批仅用于本次合成实验。未核实销售编辑需求前应暂停，本文不授予任何权限。</p></div>`;
    for (const id of open) if ($("#" + id)) $("#" + id).open = true;
    const issueNow = issue(r, s);
    const focusKey = issueNow.gap[0] || issueNow.extra[0] || optional(r)[0]
      || minus(read(r.steps[0]), read(s))[0] || r.plan.required[0];
    explain(focusKey);
  }

  function exportNote() {
    const r = current, s = r.steps[selected], x = issue(r, s);
    const lines = [
      `# ${r.id} 报价权限复核建议`, "",
      "合成数据，仅供核对。这份建议没有授权效力，不能用于执行生产变更。", "",
      `- 复核日　${r.plan.as_of}`, `- 条件　${armTitle(r.arm)}`,
      `- 岗位　${r.department} · ${r.job}`, `- 工单　${r.plan.tickets.join("、")}`,
      `- 必需　${labels(r.plan.required)}`, `- 可选　${labels(optional(r))}`,
      `- 本条件的工作目标　${labels(targets(r))}`, "", "## 审批前提", "",
      "撤销销售组可能影响报价编辑和其他功能。业务方未确认只读足够时应暂停。",
      ...r.plan.owners.map((o) => `- ${owners[o]}　${r.pending.includes(o) ? "尚未获批" : "仅假设通过"}`), "",
      r.pending.length ? "整单暂停。没有华南公司审批，不改变销售组或看板来源。" :
        "在隔离实验中，销售组与公司范围在同一事务内替换。看板来源分步更改并核对。", "",
      `## 已选第 ${selected} 步，共 ${r.steps.length - 1} 次变更`, "",
      `- 实际读到　${labels(read(s))}`, `- 仍越界　${labels(x.extra)}`, `- 仍缺少　${labels(x.gap)}`,
      `- 冲突区域　${x.conflict.map((z) => regions[z]).join("、") || "无"}`,
      "", "## 实验完整路径", "",
      ...r.steps.flatMap((stage, j) => [
        `### 第 ${j} 步　${action(r, j)}`, "", describe(r, j),
        `- Odoo　${profile(stage)} · ${firms(stage)}`, `- 看板来源　${boardNames(stage)}`,
        `- 有效权限　${labels(read(stage))}`,
        `- 修改拒绝记录　${stage.denied_updates.join("、") || "本步未测试"}`, "",
      ]),
      "本次整改只核对草稿报价、明细和两区看板。没有开展新一轮盲评。", "",
      "## 兼岗检查（独立合成实验）", "",
      `另设联系人维护任务。审批扩区、严格报价范围下，原需读写${regional(duties.people[r.id].was)}联系人。`,
      ...contactLines(r.id).map(x=>`- ${x.name}　读取${x.read}，修改${x.edit}。${x.issue}。`), "",
      "未涵盖其他公司可见资源。此实验不改变上方审批结论。","",
      `方案摘要　${r.plan.proposal_sha256}`, "",
    ];
    downloadNote(lines,`AccessRisk-${r.id}-${r.arm}-${selected}.md`);
  }

  function downloadNote(lines, filename) {
    const url = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/markdown;charset=utf-8" }));
    const a = document.createElement("a");
    a.download = filename;
    a.href = url;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 20000);
    $("#announce").textContent = "已生成只读复核建议，不具备授权效力。";
  }

  function study() {
    const s = data.summary, c = data.controls;
    const plans = data.templates.conditional_plans;
    const fixed = plans.company_membership_unchanged.strict;
    const approved = plans.if_missing_company_approved;
    const minima = (m) => m.separate_minima_for_covered_only;
    $("#studyBody").innerHTML = `<div class="pair"><section>
      <h3>区域档位实测</h3>
      <p>第一位是华东，第二位是华南。0 不可读，1 仅本人，2 增加待分配，3 再增加同事报价。选择组合切换实测结果。</p>
      <div id="grid">${Object.keys(c.grid).sort().map((k) =>
        `<button type="button" data-level="${k}">${k}</button>`).join("")}</div>
      <label class="context">当前启用公司
        <select id="context"><option value="AB">华东、华南</option><option value="A">仅华东</option>
          <option value="B">仅华南</option></select></label>
      <p id="gridResult" aria-live="polite"></p></section>
      <section><h3>哪些模板可以复用？</h3>
      <p>在这 12 人中，严格最小需要 ${minima(fixed).area_level_templates} 个单区模板。
        华东用 1，华南用 1、2、3。未选的区域均不读。公司不扩区时，最多只用 3 个模板能覆盖
        ${fixed.max_covered_by_template_budget_0_to_6[3]} 人，用 4 个能覆盖 ${fixed.covered} 人。</p>
      <p>扩区获批后，严格最小需要 ${minima(approved.strict).level_pairs} 种跨区组合。
        保留原有可选权限需要 ${minima(approved.retain).level_pairs} 种，
        代价是 3 人继续读取华南待分配报价。是否保留要看后备工作需要。</p>
      <p>以上是对可选配置的穷举。实际回放按人选取来源，优先减少看板授权来源数，再减少改动。</p></section></div>
      <div class="pair"><section><h3>叠加与回滚对照</h3>
        <p>原组能看${labels(c.old.orders.read)}。直接叠加窄组后仍能看${labels(c.add.orders.read)}。
          替换后仅能看${labels(c.replaced.orders.read)}。</p>
        <p>只读约束下重新加入宽销售组，仍只看到${labels(c.late_sales.orders.read)}，两项修改均被拒绝。
          同一区误配两档，可读报价数为 ${c.duplicate.orders.read.length}。
          测试事务回滚后恢复至${labels(c.rolled_back.orders.read)}。</p>
        <p>这些对照独立于 12 人。事务回滚仅限 Odoo，跨系统没有整体回滚保证。</p></section>
        <section><h3>证据范围与代价</h3>
        <p>正逆两轮分别在独立数据库中回放。每轮每系统 ${s.review_accounts_per_system} 个业务账号，
          共 ${s.checkpoints} 个检查点。报价和明细各逐条读取 ${s.header_reads} 次，修改被拒 ${s.denied_updates} 次，
          看板单项读取 ${s.dashboard_gets} 次。</p>
        <p>每轮可见性变化 ${s.visible_changes} 次，首次采样未达目标的次数分别为
          ${data.timings.map((x) => x.first_disagreements).join("、")}。两轮最晚一次确认发生在
          ${(Math.max(...data.timings.map((x) => x.slowest_confirmation_ms)) / 1000).toFixed(2)} 秒。每轮 20 次回收的首次列表仍列出看板，单项读取已被拒绝。两次新增则都还未读到。确认等待时间不能换算成可访问时间。</p>
        <p>两次早期试跑因回滚校验不符而作废。结果只覆盖测试草稿、明细及两块看板，不能证明其他业务功能可用。</p>
      </section></div>`;
    showLevel();
  }

  function showLevel() {
    const x = data.controls.grid[level][context];
    document.querySelectorAll("[data-level]").forEach((b) => b.setAttribute("aria-pressed", String(level === b.dataset.level)));
    $("#gridResult").innerHTML = `<b>${level} · 报价及明细均可读 ${x.orders.read.length} 类</b><br>${labels(x.orders.read)}`;
  }

  function render() {
    const [id, arm, part, path, position] = location.hash.slice(1).split("/");
    const r = lookup(ids.includes(id) ? id : ids[0], Object.hasOwn(arms, arm) ? arm : "fixed");
    const i = /^\d+$/.test(part) && Number(part) < r.steps.length ? Number(part) : r.steps.length - 1;
    const active = document.activeElement;
    const restore = ["step", "arm", "id"].find((key) => active?.dataset[key] !== undefined);
    const paired = part === "combined" && arm === "expanded" && ids.includes(id);
    const switched = current?.id !== r.id || !!activePair !== paired;
    activePair = paired ? pairState(id, path, position) : null;
    current = r;
    selected = i;
    if (switched) {
      $("#search").value = "";
      document.querySelectorAll("#review details").forEach((x) => { x.open = false; });
    }
    summary(r);
    directory();
    if (activePair) {
      const p = activePair;
      const focus = ["observation","pathChoice","id"].find(k=>active?.dataset[k]!==undefined);
      $("#review").innerHTML = pairBody(p,r);
      $("#numbers .resolved span").textContent = "报价与看板达标";
      $("#assumption").innerHTML = `${icon("lock")}<span>上栏是原 12 人报价与看板的终态。下方为另建的联合验收，目录范围已另行模拟审批。
        <a href="${route(r)}">返回报价整改 →</a></span>`;
      $("#origin").href = oldLink(r);
      $("#home").href = route(r);
      document.title = `${r.id} · 同账号验收 · AccessRisk`;
      $("#announce").textContent = `${r.id} 联合验收，第 ${p.i} 步，${combinedVerdict(p)[1]}`;
      const target = focus === "id" ? "#people [aria-current]" :
        focus === "observation" ? "#pairSteps [aria-current]" :
        focus === "pathChoice" ? "#pathSwitch [aria-current]" : null;
      if (target) $(target)?.focus({preventScroll:true});
      if (switched && active && active.closest("#review, #pairAccess, #contactReview, #compareOrder")) {
        $("#review").focus({preventScroll:true});
        $("#review").scrollIntoView({block:"start"});
      }
      return;
    }
    record(r, i);
    if (part === "contacts") {
      const panel = $("#contactReview");
      panel.open = true;
      requestAnimationFrame(() => {
        if (!panel.isConnected || !panel.open) return;
        panel.querySelector("summary").focus({preventScroll:true});
        panel.scrollIntoView({block:"center"});
      });
    }
    $("#origin").href = oldLink(r);
    $("#home").href = route(r);
    document.title = `${r.id} · 报价权限整改 · AccessRisk`;
    $("#announce").textContent = `${r.id}，${armTitle(r.arm)}，第 ${i} 步，${$("#issues").textContent}`;
    if (restore) $(`[data-${restore}][aria-current]`)?.focus({ preventScroll: true });
  }

  function init() {
    for (const row of data.rows) {
      if (!/^[A-Z0-9]+$/.test(row.id) || !Object.hasOwn(arms, row.arm)) throw Error("Invalid case");
      byKey.set(row.id + "/" + row.arm, row);
    }
    ids = [...new Set([...idFirst, ...data.rows.map((r) => r.id)])];
    if (ids.length !== 12 || byKey.size !== 36) throw Error("Incomplete cohort");
    if (!together?.synthetic_owner_decisions || together.control?.id !== delayedId ||
        ids.some(id=>together.people[id]?.id !== id || together.people[id].steps?.[0]?.step !== 0)) {
      throw Error("Missing paired account controls");
    }
    if (!duties?.synthetic_duties || ids.some(id=>!duties.people[id]?.arms?.bounded)) throw Error("Missing directory controls");
    study();
    render();
    $("#fallback").hidden = true;
    $("main").hidden = false;
    window.addEventListener("hashchange", render);
    $(".skip").addEventListener("click", (e) => { e.preventDefault(); $("#review").focus(); });
    $("#search").addEventListener("input", directory);
    $("#search").addEventListener("keydown", (e) => {
      if (e.key === "Enter") $("#people a")?.click();
      if (e.key === "Escape") $("#reset").click();
    });
    $("#reset").onclick = () => { $("#search").value = ""; directory(); $("#search").focus(); };
    $("#selectPerson").onchange = (e) => { location.hash = personLink(lookup(e.target.value, current.arm)); };
    for (const [id, offset] of [["#previous", -1], ["#next", 1]]) {
      $(id).onclick = () => { location.hash = personLink(lookup(ids[ids.indexOf(current.id) + offset], current.arm)); };
    }
    $("#compare").onclick = () => {
      const node = $("#comparison");
      node.hidden = !node.hidden;
      $("#compare").setAttribute("aria-expanded", String(!node.hidden));
    };
    $("#review").addEventListener("toggle", e=>{
      if (e.target.id === "contactReview" && !e.target.open && e.target.isConnected &&
          location.hash.endsWith("/contacts")) history.replaceState(null,"",route(current));
    }, true);
    $("#context").onchange = (e) => { context = e.target.value; showLevel(); };
    document.addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      if (b.dataset.key) explain(b.dataset.key);
      if (b.dataset.level) { level = b.dataset.level; showLevel(); }
      if (b.id === "export") exportNote();
      if (b.id === "exportPair" && activePair) exportCombined();
      if (b.id === "print") window.print();
    });
    document.addEventListener("keydown", (e) => {
      if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
      const nav = e.target.closest("#steps, #arms, #people, #pairSteps, #pathSwitch");
      if (!nav) return;
      const buttons = [...nav.querySelectorAll("a")];
      const index = buttons.indexOf(e.target);
      const delta = nav.id === "people" ? { ArrowUp: -1, ArrowDown: 1 } : { ArrowLeft: -1, ArrowRight: 1 };
      if (!(e.key in delta) || index < 0) return;
      e.preventDefault();
      const target = buttons[index + delta[e.key]];
      if (target) { target.focus(); target.click(); }
    });
  }

  try {
    init();
  } catch (err) {
    $("#fallback").textContent = "无法核对完整的离线记录，请核对报价、兼岗、联合验收三份数据与页面版本。";
    console.error(err);
  }
})();
