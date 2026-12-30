(() => {
  "use strict";
  const $ = (selector) => document.querySelector(selector);
  const h = (value) => String(value).replace(/[&<>"']/g, (ch) =>
    ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})[ch]);
  const region = {A: "华东", B: "华南"};
  const subject = {self: "本人报价", pool: "待分配报价", peer: "同事报价"};
  const source = {east: "华东查看团队", south: "华南查看团队", direct: "华南个人直授",
    east_edit: "华东编辑团队", south_edit: "华南编辑团队"};
  const name = (item) => {
    const [r, scope] = item.split(".");
    return subject[scope] ? region[r] + subject[scope]
      : (scope === "edit" ? "编辑" : "查看") + region[r] + "看板";
  };
  const names = (items) => items.map(name).join("、") || "无";
  const except = (a, b) => a.filter((x) => !b.includes(x));
  const regions = (ids) => Array.from(ids, (id) => region[id]).join("、");
  const priorities = {duties: "补缺优先", coverage: "人数优先"};
  const signs = {fixed: "扩区待批", expanded: "已另批扩区"};
  const check = (ok) => { if (!ok) throw new Error("inconsistent review inputs"); };
  const equal = (a,b) => a.length === b.length && a.every((v) => b.includes(v));
  const identity = (code) => ({own: "个人销售组", all: "全部报价组"}[code] || "只读 " + code);

  function readJobs() {
    const joint = window.QUOTE_COMBINED, quote = window.QUOTE_SCOPE;
    check(joint.synthetic_owner_decisions && joint.schema === "accessrisk.combined-results.v1");
    const ids = Object.keys(joint.people).sort();
    check(ids.length === 12 && quote.rows.length === 36);
    return ids.map((id, index) => {
      const current = joint.people[id];
      const expanded = quote.rows.find((x) => x.arm === "expanded" && x.id === id);
      const fixed = quote.rows.find((x) => x.arm === "fixed" && x.id === id);
      const {steps, directory, required} = current, before = steps[0], after = steps.at(-1);
      check(/^[A-Z0-9]{4,6}$/.test(id) && current.id === id && current.path_exact && current.terminal_exact);
      check(!expanded.pending.length && fixed.pending.every((s) => s === "company"));
      check(equal(required, expanded.plan.required) && equal(required,[...after.orders, ...after.dashboards]));
      check(steps.every((s) => equal(s.read, directory) && equal(s.edit, directory)));
      const start = [...before.orders, ...before.dashboards];
      const extra = before.excess, add = before.gaps;
      check(equal(extra, except(start, expanded.plan.allowed)) && equal(add, except(required, start)));
      const optional = except(start, required).filter((x) => !extra.includes(x));
      const actions = steps.slice(1).map((s,i) => {
        const prev = steps[i];
        if (s.system === "Odoo") {
          const limit = s.companies !== prev.companies;
          return (limit ? "同笔增加华南公司，" : "") + identity(prev.sales) + "改为" + identity(s.sales)
            + "，联系人" + (limit ? "限" : "保留") + regions(directory) + "读写";
        }
        const joins = except(s.sources,prev.sources), leaves = except(prev.sources,s.sources);
        check(s.system === "Grafana" && joins.length + leaves.length === 1);
        if (joins.length) return "加入" + source[joins[0]];
        return leaves[0] === "direct" ? "撤销" + source.direct : "退出" + source[leaves[0]];
      });
      const erp = steps.filter((s) => s.system === "Odoo").length;
      check(erp === 1 && expanded.plan.actions.length === actions.length);
      return {id, index, bit: 1 << index, erp, boards: actions.length - erp, steps, actions,
        department: expanded.department, job: expanded.job, tickets: expanded.plan.tickets, start,
        before, after, required, extra, optional, add, directory, held: fixed.pending.length > 0,
        conflicts: before.conflicts, excess: extra.length, gaps: add.length};
    });
  }

  // Enumerating all 4,096 subsets here is independent of the offline dynamic program.
  let jobs, batches;
  function enumerate() {
    const pool = [{mask:0, held:false, people:0, boards:0, conflicts:0, gaps:0, excess:0, key:""}];
    for (const j of jobs) {
      const n = pool.length;
      for (let i=0;i<n;i++) {
        const a = pool[i];
        pool.push({mask:a.mask | j.bit, held:a.held || j.held, people:a.people+1, boards:a.boards+j.boards,
          conflicts:a.conflicts+j.conflicts, gaps:a.gaps+j.gaps, excess:a.excess+j.excess, key:a.key+j.id+" "});
      }
    }
    const top = pool.at(-1);
    check(top.boards === 12 && top.excess === 35 && top.gaps === 3 && top.conflicts === 1);
    return pool;
  }
  const ids = (mask) => jobs.filter((j) => mask & j.bit).map((j) => j.id);
  function better(a, b, priority) {
    if (a.conflicts !== b.conflicts) return a.conflicts - b.conflicts;
    if (priority === "coverage" && a.people !== b.people) return a.people - b.people;
    return a.gaps - b.gaps || a.excess - b.excess || a.people - b.people;
  }
  function solve({arm,priority,erp,boards}, force=0) {
    let best=null, required=0, possible=0, count=0;
    for (const a of batches) {
      if (a.people>erp || a.boards>boards || (a.held && arm==="fixed") || (a.mask & force)!==force) continue;
      const delta = best ? better(a,best,priority) : 1;
      if (delta<0) continue;
      if (delta>0) {
        best=a;
        required=possible=a.mask;
        count=1;
      } else {
        if (a.key < best.key) best=a;
        required &= a.mask;
        possible |= a.mask;
        count++;
      }
    }
    return best && {arm, priority, erp, boards, used_erp:best.people, used_boards:best.boards,
      conflicts:best.conflicts, people:best.people, gaps:best.gaps, excess:best.excess,
      count, example:ids(best.mask), required:ids(required), possible:ids(possible)};
  }

  const route = (s) => `#${s.arm}/${s.priority}/${s.erp}/${s.boards}`;
  const initial = {arm:"expanded", priority:"duties", erp:6, boards:3};
  const parse = () => {
    const m=/^#(expanded|fixed)\/(duties|coverage)\/(1[0-2]|[0-9])\/(1[0-2]|[0-9])$/.exec(location.hash);
    return m ? {arm:m[1], priority:m[2], erp:Number(m[3]), boards:Number(m[4])} : initial;
  };
  let plan, focusId="HB6XF", filter="all";
  const chosen = (j) => plan.example.includes(j.id);
  const blocked = (j) => j.held && plan.arm==="fixed";
  const status = (j) => blocked(j) ? "待审批" : plan.required.includes(j.id) ? "本批必选"
    : chosen(j) ? "本批可换" : plan.possible.includes(j.id) ? "同分备选" : "下批再排";
  const fmt = (p) => `${p.people} 人，补 ${p.gaps} 项，撤 ${p.excess} 项超额`;
  const metrics = (p) => `<span class="tag">${priorities[p.priority]}<i aria-hidden="true"></i></span>
    <strong>${p.people} <small>人</small></strong>
    <span class="score"><span>补缺 <b>${p.gaps}</b></span><span>撤超额 <b>${p.excess}</b></span></span>
    <span class="cost">Odoo ${p.used_erp} 次 · 看板 ${p.used_boards} 次</span>`;

  function explanation(a, b) {
    const first = plan.conflicts ? "RCQ7 的同区职责冲突可消除。" : "RCQ7 仍有冲突，需要 1 次 Odoo 和 1 次看板调整。";
    if (a.gaps!==b.gaps) {
      return `<b>这批是否纳入 HB6XF？</b> 先补缺可恢复 3 项华南必需权限。人数优先可多办 ${b.people-a.people} 人，多撤 ${b.excess-a.excess} 项超额，代班仍缺权限。`;
    }
    if (a.excess!==b.excess || a.people!==b.people) return `${first} 先补缺可多撤 ${a.excess-b.excess} 项超额。人数优先多办 ${b.people-a.people} 人。`;
    if (!plan.people) return first + " 本批无法完整排入一人。";
    if (plan.arm==="fixed") return first+" 缺少扩区批准，HB6XF 整单暂缓。增加名额也不能补齐华南权限。";
    if (!plan.gaps) return first+" HB6XF 仍缺 3 项。排入代理调岗需要 1 次 Odoo 和 2 次看板调整。";
    if (plan.people===12) return "<b>12 份整单均可排入。</b> 撤回 35 项超额和 3 项可选，补齐 3 项缺口，最终保留 27 项必需权限。";
    return first+" 两种排法的最优指标相同。缩小看板名额，观察补缺和覆盖人数何时发生冲突。";
  }

  function assigned(j) {
    if (blocked(j)) return "未获华南公司范围批准，暂缓整个方案。不得先调看板或仅扩大公司。";
    const alternate = solve(plan,j.bit);
    if (!alternate) return `完整处理这份工单需 1 次 Odoo 和 ${j.boards} 次看板调整，超出当前上限。`;
    if (chosen(j)) {
      if (plan.count===1) return j.gaps ? "华东原任务已取消。转到华南代理，仍只维护华东联系人。调整报价时要同时限制联系人范围。" : "当前只有一组最优解。每次调整后用普通账号复核，再进行下一步。";
      return plan.required.includes(j.id) ? `当前 ${plan.count} 种同分排法都包含这份工单。` :
        "该员工在当前示例中入选。还存在同分排法，可把这份工单留待下一批。";
    }
    const out = except(plan.example,alternate.example).join("、");
    const into = except(alternate.example,plan.example).join("、");
    const text = plan.possible.includes(j.id) ? "同分换组" : "优先办此单";
    const conflict = alternate.conflicts < plan.conflicts ? " 会留下原职责冲突。" : "";
    return `${text}可改为 ${fmt(alternate)}。换出 ${out || "无"}，换入 ${into}。${conflict}`;
  }

  function showDetail(j) {
    focusId=j.id;
    const lines = [["目标",names(j.required)],["撤超额",names(j.extra)],["退可选",names(j.optional)],["补缺",names(j.add)]];
    const info = lines.filter(([k,v])=>v!=="无" || k==="目标").map(([k,v])=>`<dt>${k}</dt><dd>${h(v)}</dd>`).join("");
    const label = blocked(j) ? "获批后顺序" : chosen(j) ? "变更顺序" : "候选顺序";
    const target = `scope.html#${j.id}/${plan.arm}`;
    const detail=$("#detail");
    detail.innerHTML=`<div class="heading"><h2 id="person">${j.id} <small>${h(j.job)}</small></h2><span class="badge">${status(j)}</span></div>
      <p class="sub">${h(j.department)} · ${h(j.tickets.join(" · "))}</p>
      <p class="what">${j.conflicts ? "<b>同区职责冲突</b>　该账号能读取同事报价，也能编辑本区看板。<br>" : ""}${h(assigned(j))}</p>
      <div class="heading steps"><h3>${label}</h3><small>${j.steps.length} 个检查点</small></div>
      <ol>${j.actions.map((a,i)=>`<li><b>${j.steps[i+1].system}</b>${h(a)}</li>`).join("")}</ol>
      <dl>${info}</dl>
      <div class="more"><a id="record" href="${target}">逐项审单 →</a>
        <a id="path" href="scope.html#${j.id}/expanded/combined/safe/1">获批后回读 →</a>
        <button type="button" id="back">返回名单 ↑</button></div>`;
    $("#scope").href=target;
    $("#back").onclick=()=>$('#list [aria-current="true"]').focus();
    document.querySelectorAll("#list button").forEach((el)=>el.setAttribute("aria-current",String(el.dataset.id===j.id)));
  }

  const compare = (a,b) => Number(chosen(b))-Number(chosen(a)) || b.gaps-a.gaps ||
    b.conflicts-a.conflicts || b.excess-a.excess || a.index-b.index;
  const pace = (j) => `<span class="pace" aria-label="看板变更 ${j.boards} 次">${j.boards}
    <span aria-hidden="true"><i></i><i></i></span></span>`;
  function roster() {
    const table = $("#list");
    const all = [...jobs].sort(compare);
    const subset = all.filter((j) => filter==="all" || (filter==="chosen")===chosen(j));
    document.querySelectorAll("[data-filter]").forEach((e,i)=>{
      e.setAttribute("aria-pressed",String(e.dataset.filter===filter));
      e.textContent=["全部 ","本批 ","未排入 "][i]+[12,plan.people,12-plan.people][i];
    });
    table.innerHTML=all.map((j)=>`<button type="button" data-id="${j.id}" data-chosen="${chosen(j)}"
      data-slots="${j.boards}" aria-controls="detail" ${subset.includes(j)?"":"hidden"}>
      <span class="emp"><b>${j.id}</b><small>${h(j.job)}${j.conflicts ? '<em>冲突</em>' : ""}</small></span>
      <span>${j.excess}</span><span class="${j.gaps?"gap":""}">${j.gaps}</span>${pace(j)}
      <span class="status">${status(j)}</span><span aria-hidden="true">›</span></button>`).join("");
    $("#detail").hidden=!subset.length;
    if (!subset.length) {
      table.innerHTML+='<p class="empty">没有符合该条件的工单。</p>';
    } else {
      showDetail(subset.find((j)=>j.id===focusId) || subset[0]);
    }
    $("#usage").innerHTML=`<span>同分方案 <b>${plan.count}</b> 种 · 必选 <b>${plan.required.length}</b> 人</span>
      <span>还剩 <b>${35-plan.excess}</b> 项超额 · <b>${3-plan.gaps}</b> 项缺口 · <b>${1-plan.conflicts}</b> 项冲突</span>`;
  }
  function render(state=parse()) {
    const a=solve({...state,priority:"duties"}), b=solve({...state,priority:"coverage"});
    plan=state.priority==="duties"?a:b;

    $("#erp").value=plan.erp;
    $("#boards").value=plan.boards;
    $("#erpCount").textContent=plan.erp+" 次";
    $("#boardCount").textContent=plan.boards+" 次";
    $("#all").href=route({...plan,erp:12,boards:12});
    for (const arm of Object.keys(signs)) {
      const link=$("#"+arm);
      link.href=route({...plan,arm});
      link.setAttribute("aria-current",String(arm===plan.arm));
    }
    for (const candidate of [a,b]) {
      const link=$("#"+candidate.priority);
      link.href=route(candidate);
      link.setAttribute("aria-current",String(candidate===plan));
      link.innerHTML=metrics(candidate);
    }
    $("#insight").innerHTML=explanation(a,b);
    $("#signoff").textContent="模拟审批 · 退出旧销售组、调整看板及保留原联系人范围均已确认。"+
      (plan.arm==="expanded"?"HB6XF 另获华南公司资格。":"HB6XF 的华南公司资格待批。");
    roster();
    document.title=`${plan.erp} + ${plan.boards} · ${priorities[plan.priority]} · 整改排期 · AccessRisk`;
    $("#announce").textContent=priorities[plan.priority]+"，"+fmt(plan);
  }

  function exportRows() {
    const rows=[["用途","公司范围","目标","Odoo 上限","看板上限","同分方案数","代号","部门","岗位","工单",
      "本批","排期","Odoo 次数","看板次数","原公司","候选公司","原销售组","目标角色","联系人读写地区",
      "现有项数","严格目标项数","原有能力","撤超额","退可选","补缺","严格目标","职责冲突数","候选调整顺序","本批判断"]];
    for (const j of [...jobs].sort(compare)) {
      rows.push(["合成推演，仅供复核",signs[plan.arm],priorities[plan.priority],plan.erp,plan.boards,plan.count,
        j.id,j.department,j.job,j.tickets.join("、"),chosen(j)?"是":"否",status(j),j.erp,j.boards,
        regions(j.before.companies),regions(j.after.companies),identity(j.before.sales),identity(j.after.sales),
        regions(j.directory),j.start.length,j.required.length,names(j.start),names(j.extra),names(j.optional),
        names(j.add),names(j.required),j.conflicts,j.actions.map((a,i)=>`${i+1}. ${j.steps[i+1].system} ${a}`).join(" → "),
        assigned(j)]);
    }
    const cell=(v)=>'"'+String(v).replace(/^[\t\r =@+\-]/,"'$&").replace(/"/g,'""')+'"';
    const content="\ufeff"+rows.map((r)=>r.map(cell).join(",")).join("\r\n")+"\r\n";
    const anchor=document.createElement("a");
    const url=URL.createObjectURL(new Blob([content],{type:"text/csv;charset=utf-8"}));
    anchor.href=url;
    anchor.download="accessrisk-"+route(plan).slice(1).replaceAll("/","-")+".csv";
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
    $("#announce").textContent="已导出完整 12 人清单，含未排入工单和候选调整顺序。";
  }
  function init() {
    jobs=readJobs();
    batches=enumerate();
    for (const link of document.querySelectorAll("#reset,#all,.choices a,.switches a")) {
      link.addEventListener("click",(event)=>{
        if (event.button!==0 || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
        event.preventDefault();
        if (location.hash!==link.hash) history.pushState(null,"",link.hash);
        if (link.id==="reset") focusId="HB6XF";
        filter="all";
        render();
      });
    }
    $("#filters").onclick=(e)=>{
      const target=e.target.closest("[data-filter]");
      if (!target) return;
      filter=target.dataset.filter;
      roster();
    };
    $("#list").addEventListener("click",(e)=>{
      const button=e.target.closest("[data-id]");
      if (!button) return;
      showDetail(jobs.find((j)=>j.id===button.dataset.id));
      if (window.matchMedia("(max-width: 900px)").matches) {
        $("#detail").focus({preventScroll:true});
        $("#detail").scrollIntoView({block:"start"});
      }
    });
    for (const input of document.querySelectorAll('input[type="range"]')) {
      input.addEventListener("input",()=>{
        filter="all";
        render({...plan,[input.id]:input.valueAsNumber});
      });
      // A pointer drag can emit hundreds of input events. Persist its final value only.
      input.addEventListener("change",()=>{
        if (location.hash!==route(plan)) history.replaceState(null,"",route(plan));
      });
    }
    $("#why").onclick=(e)=>{
      e.preventDefault();
      $("#method").open=true;
      $("#method summary").focus();
      $("#method").scrollIntoView();
    };
    $("#print").onclick=()=>window.print();
    $("#csv").onclick=exportRows;
    function navigate() {
      filter="all";
      const state=parse();
      if (location.hash!==route(state)) history.replaceState(null,"",route(state));
      render(state);
    }
    window.addEventListener("hashchange",navigate);
    navigate();
    $("main").hidden=false;
    $("#fallback").hidden=true;
  }
  try { init(); }
  catch (_) { $("#fallback").textContent="无法核对 12 份同账号记录。请使用同一版本的演示文件，暂不展示排期。"; }
})();
