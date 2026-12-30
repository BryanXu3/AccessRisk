(() => {
  "use strict";
  const data = window.SHIFT_RESULTS;
  const $ = id => document.getElementById(id);
  const cases = {
    closed: ["按期结束","只收回华南代理的三项权限","三个负责人已确认结束，核数单仍待批。先移除华南的报价范围和临时公司成员资格，再退出华南查看团队。","原华东接单已撤销。照搬旧配置会重新放开本人报价、待分配报价和没有在期工单的看板。","restore"],
    restore: ["恢复旧角色","旧快照重开了三项没有在期依据的权限","对照组恢复了调岗前的个人销售组和华东看板。华东接单 US48 撤销后，两类报价失去依据。华东看板也没有在期工单。","这是隔离环境中的对照。恢复数据库旧值和恢复当日合规状态是两件事。","closed"],
    before: ["最后工作日","今天仍须接单，三项权限都保留","工单的截止日不计入有效期。4 月 2 日仍在代理期内，提前一天收权会中断工作。","最后一天也要看本人报价、待分配报价和华南看板。换到次日再比较。","closed"],
    renewed: ["已签署续期","续期已生效，保持华南代理范围","负责人把截止日延至 4 月 6 日。按旧日期运行的收权任务需要重新核对。","本轮核对的是 4 月 3 日。延长的是华南代理，华东的旧任务仍然无效。","closed"],
    report: ["核数单获批","两项报价收回，核数看板继续可见","KN9Y 已获批，要求查看华南看板。代理和核数曾经依赖同一份查看权限，撤去代理后仍有一张有效工单。","Grafana 的查看团队有独立依据。即使 Odoo 已退出华南公司，核数看板仍应可用。","refresh"],
    other: ["另有公司职责","保留华南公司资格，收回销售读取","另有部门确认还需要华南公司的成员资格。本次只关闭华南报价与代理看板，其他工作需另查。","公司成员资格决定哪些公司可以被选中。区域报价档位进一步决定在这些公司里能读哪些报价。","closed"],
    incomplete: ["缺少负责人确认","暂缓操作，写明尚未收回的权限","公司范围负责人未确认能否移出华南。当前无法执行完整变更，两个系统都维持第一步前的状态。","三项华南权限仍可用。应尽快交给负责人核对退出依据，暂缓本身没有减少暴露。","closed"],
    resume: ["原条件下恢复","复核已提交的一步，继续处理看板","Odoo 已提交，执行在看板变更前暂停。重读后发现配置和审批都与预期一致，可以继续退出华南查看团队。","恢复时读取了已生效的账号状态，跳过已经完成的 Odoo 改动。没有重新开回旧角色。","refresh"],
    refresh: ["中途收到新审批","旧操作作废，保留核数所需的看板","在 Odoo 提交后、退出看板团队前，核数单获批。重新核对第 2 版业务材料后，剩余的退出操作失去依据。","直接重试会影响核数。已完成的报价整改依然有效，重新核对后无需再改。","resume"],
    drift: ["新增个人直授","多出一条授权路径，暂停原来的操作","中断期间新增了一条个人直授。系统重读到团队和直授两个来源，原先确认的授权清单已变化。","只退出查看团队也不能关闭看板。两条来源都要向业务负责人复核，不能顺手删掉新授权。","resume"]
  };
  const sourceNames = {south:"华南查看团队",east:"华东查看团队",direct:"华南个人直授"};
  const profiles = {"02":"仅华南本人及待分配报价","00":"两区均无报价","own":"旧个人销售组"};
  const kinds = {self:"本人",pool:"待分配",peer:"同事",view:"看板"};
  const statuses = {done:"已核对",control:"旧快照对照",hold:"待人工确认"};
  const mapStep = (key,p) => {
    if (p.system==="start") return "代理期间";
    if (p.system==="Odoo") return key==="restore"?"恢复旧销售组":"调整报价范围";
    if (p.system==="outside") return "新增直授";
    return p.config.mask?"加入华东团队":"退出华南团队";
  };
  function tag(name,text) {
    const node=document.createElement(name);
    if(text!==undefined) node.textContent=text;
    return node;
  }
  function link(text,hash) {
    const a=tag("a",text);
    a.href="#"+hash;
    return a;
  }
  function describe(codes) {
    return codes.map(c=>(c[0]==="A"?"华东":"华南")+kinds[c.split(".")[1]]).join("、")||"无可见记录";
  }
  function evidence(state,detail,entry) {
    const list=tag("dl");
    const add=(k,v)=>list.append(tag("dt",k),tag("dd",v));
    add("公司范围",state.config.companies==="AB"?"华东、华南":"华东");
    add("销售范围",profiles[state.config.sales]);
    add("报价列表",describe(state.orders.list));
    add("逐条读取报价",describe(state.orders.read));
    add("明细列表",describe(state.lines.list));
    add("逐条读取明细",describe(state.lines.read));
    add("看板来源",state.sources.map(k=>sourceNames[k]).join("、")||"无");
    add("实际打开",describe(state.dashboards));
    if(entry.retry && detail) add("恢复前重读",entry.retry.authorized?"业务材料和配置一致，可继续处理看板。":"审批或来源已变化，旧的退出操作不能继续。");
    add("复核方法","用普通账号核对两区各三张测试报价和对应明细，分别尝试打开两区看板，仅对可见的看板尝试保存。列表和看板读取在可见性变化后需要连续两次吻合。");
    $("raw").replaceChildren(list);
  }
  function cell(right,shown,start,hold) {
    const node=tag("td");
    const present=shown.includes(right), prior=start.includes(right);
    if(!present && !prior) {
      node.textContent="—";
      node.setAttribute("aria-label","初始和当前均不可见");
    } else {
      const [kind,text]=!present?["closed","已收回"]:!prior?["stale","重开"]:hold?["pending","待核"]:["read","可见"];
      node.className=kind;
      node.append(tag("span",text));
      if(kind==="pending") node.setAttribute("aria-label","仍可见，待核");
    }
    return node;
  }
  const people=Object.keys(cases);
  function render() {
    const m=location.hash.slice(1).split("/");
    if(m[0]==="story") { $("story").focus();return; }
    const key=people.includes(m[0])?m[0]:"closed";
    const [label,title,why,point,pair]=cases[key];
    const entry=data.paths[key], track=entry.track;
    const index=/^[0-3]$/.test(m[1]) && +m[1]<track.length?+m[1]:track.length-1;
    const last=index===track.length-1;
    const state=track[index], facts=data.scenarios[key].sheets.at(-1);
    const [,cover,report]=facts.tickets;
    const displayDay=facts.as_of.slice(5).replace("-"," / ");
    document.title=label+" · 代理到期 · AccessRisk";
    for(const a of document.querySelectorAll("aside a")) {
      if(a.hash==="#"+key) a.setAttribute("aria-current","true");
      else a.removeAttribute("aria-current");
    }
    $("when").textContent="复核日 "+displayDay+"　·　"+label;
    $("flag").textContent=statuses[entry.decision];$("flag").dataset.status=entry.decision;
    $("result").textContent=title;
    $("explain").textContent=why;
    $("cover").textContent=key==="renewed"?"续至 4 月 5 日":facts.as_of<cover.end?"有效":"已到期";
    $("other").textContent=report.state==="pending"?"待审批":key==="refresh"?(last?"中途获批":"待审批"):"已获批";
    $("progress").textContent=track.length===1?"仅核对，未修改":last?"最终读回":index===0?"处理前":"处理中";
    $("legend").textContent= entry.decision==="control"?"—　初始和当前均不可见　 ·　 重开代表旧配置带回的华东权限":entry.decision==="hold"?"—　初始和当前均不可见　 ·　 待核代表仍可访问，需另行复核":"—　始终不可见　 ·　 已收回代表原本可读";
    const keepFocus=$("steps").contains(document.activeElement);
    const steps=track.map((p,i)=>{
      const a=link(mapStep(key,p),key+"/"+i);
      a.prepend(tag("i",String(i+1).padStart(2,"0")));
      if(i===index) a.setAttribute("aria-current","step");
      return a;
    });
    $("steps").replaceChildren(...steps);
    if (keepFocus) steps[index].focus({preventScroll:true});
    const shown=[...state.orders.read,...state.dashboards];
    const start=[...track[0].orders.read,...track[0].dashboards];
    $("cells").replaceChildren(...["A","B"].map(z=>{
      const row=tag("tr"),th=tag("th",z==="A"?"华东":"华南");
      th.scope="row";
      row.append(th,...Object.keys(kinds).map(k=>cell(z+"."+k,shown,start,last && entry.decision==="hold")));
      return row;
    }));
    const scope=state.config.companies==="AB"?"华东、华南":"华东";
    $("observation").replaceChildren(tag("b","当前配置"),tag("span","公司范围为"+scope+"　·　"+profiles[state.config.sales]+"　·　"+(state.sources.map(s=>sourceNames[s]).join("、")||"无看板来源")));
    $("decision-note").textContent=last?point: index===0?"代理期间的账号有三项华南权限。选择后续步骤，核对报价与看板是否同时变化。":state.system==="Odoo"?"Odoo 已提交，Grafana 尚未改动。屏幕上显示此时普通账号实际能看到的内容。":"报价和看板分开提交，此时尚未进入最终状态。";
    $("contrast").href="#"+pair;
    $("contrast").textContent="对照「"+cases[pair][0]+"」 →";
    evidence(state,last,entry);
    if (matchMedia("(max-width:840px)").matches && !last && document.activeElement===document.body) $("steps").scrollIntoView({block:"nearest"});
  }
  if(!data||!data.paths||people.some(k=>!data.paths[k])) return;
  people.forEach((k,i)=>{
    const a=link(cases[k][0],k);
    a.prepend(tag("code",String(i+1).padStart(2,"0")));
    $(i<7?"work":"resume-group").append(a);
  });
  document.querySelector(".skip").addEventListener("click",e=>{
    e.preventDefault();
    $("story").focus();
    $("story").scrollIntoView({block:"start"});
  });
  let wasOpen;
  $("print").addEventListener("click",()=>window.print());
  window.addEventListener("beforeprint",()=>{wasOpen=$("evidence").open;$("evidence").open=true;});
  window.addEventListener("afterprint",()=>{$("evidence").open=wasOpen;});
  $("fallback").hidden=true;
  $("app").hidden=false;
  window.addEventListener("hashchange",render);
  if(location.hash==="#story")history.replaceState(null,"","#closed");
  render();
})();
