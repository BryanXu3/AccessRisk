/* Join permissions on one grant path before grouping by employee. All data stays in this tab. */
"use strict";
(() => {
  const names={role:"g-role",mode:"g-path-mode",office:"g-office",area:"g-area",action:"g-action",
    field:"g-column",status:"g-employee-status"};
  const route="#directory";
  const unique=xs=>[...new Set(xs)];
  const modes={entry:"仅入口授权",inherited:"仅继承路径"};
  function parse(hash,choices){
    if(hash===route)return {};
    if(!hash.startsWith(route+"?")||hash.length>430)return null;
    const params=new URLSearchParams(hash.slice(route.length+1)), spec={};
    for(const [k,v] of params){
      if(!Object.hasOwn(names,k)||Object.hasOwn(spec,k)||!Object.hasOwn(choices[k],v))return null;
      spec[k]=v;
    }
    return spec.mode&&!spec.role?null:spec;
  }
  function address(spec){
    const params=new URLSearchParams();
    for(const key of Object.keys(names))if(spec[key])params.set(key,spec[key]);
    return route+(params.size?"?"+params:"");
  }
  function paths(person,query){
    const rows=[];
    for(const cap of person.effective){
      if((query.area&&query.area!==cap.region)||
         (query.action&&query.action!==cap.action)||
         (query.field&&!cap.fields.includes(query.field)))continue;
      const matching=cap.sources.filter(s=>{
        if(!query.role)return true;
        if(query.mode==="entry")return s.via[0]===query.role;
        if(query.mode==="inherited")return s.via.slice(1).includes(query.role);
        return s.via.includes(query.role);
      });
      if(matching.length)rows.push({cap,matching});
    }
    return rows;
  }
  function auditFor(person,cap,field){
    // A successful operation is associated with a capability, never with one of several grants.
    const events=person.audit.filter(e=>e.action===cap.action&&e.region===cap.region&&e.date>=cap.continuous_since);
    const success=events.filter(e=>e.result==="success"&&(!field||e.fields.includes(field)))
      .sort((a,b)=>b.date.localeCompare(a.date));
    return {last:success[0],denied:events.filter(e=>e.result==="denied").length};
  }

  window.createGrantDirectory=({company,fields,assets,systems,cases,esc,svg,personTitle,tag,toMap,protection,state,usage})=>{
    const {people,roles,regions,actions}=company;
    const roster=Object.values(people);
    const outputs=unique(Object.values(actions).flatMap(a=>a.fields));
    const columnLabels=Object.fromEntries(outputs.map(id=>[id,fields[id].title]));
    const choices={role:roles,mode:modes,area:regions,office:regions,action:actions,field:columnLabels,status:state};
    const stats=(xs,fn)=>xs.reduce((n,x)=>n+Number(fn(x)),0);
    const option=(value,title)=>`<option value="${esc(value)}">${esc(title)}</option>`;
    const options=dict=>Object.entries(dict).map(([k,v])=>option(k,v.title||v)).join("");
    const fieldOptions=Object.entries(assets).map(([id,asset])=>{
      const ids=outputs.filter(key=>fields[key].asset===id);
      return ids.length?`<optgroup label="${esc(asset.title)}">${ids.map(key=>option(key,fields[key].title+" · "+asset.title)).join("")}</optgroup>`:"";
    }).join("");
    const actionOptions=Object.entries(actions).map(([id,a])=>option(id,systems[a.system].title+" · "+a.title)).join("");
    function select(key,title,all,values=options(choices[key])){
      return `<label class="gd-filter"><span>${title}</span><select id="${names[key]}" data-dir-key="${key}">${option("",all)}${values}</select></label>`;
    }
    const examples=[
      ["调岗后仍能跨区导出",{office:"south",area:"east",action:"order_export",status:"moved"}],
      ["哪些人继承了订单只读",{role:"orders",mode:"inherited"}],
      ["能下载的收件手机号",{field:"order_export_file.phone",action:"order_export"}]
    ];
    let previous={hash:route,q:""};
    const clear=()=>{ previous={hash:route,q:""} };
    function applyHistory(hash,q){
      // Free text may contain a person's name. Keep it out of URLs and Web Storage.
      previous={hash,q};
      if(location.hash!==hash)history.replaceState(history.state,"",hash);
    }
    function summaryPath(rows){
      const reached=new Map();
      for(const {cap,matching} of rows){
        for(const s of matching){
          const key=s.via[0];
          if(!reached.has(key))reached.set(key,new Set());
          reached.get(key).add(cap.region);
        }
      }
      return [...reached].map(([role,zones])=>`<span class="gd-bound"><b>${esc(roles[role].title)}</b>${
        zones.size===4?"四区":[...zones].map(id=>regions[id]).join("、")}</span>`).join("");
    }
    function detail(person,row,field){
      const {cap,matching,evidence}=row;
      const action=actions[cap.action];
      const dates=evidence.last?`<time datetime="${esc(evidence.last.date)}">${esc(evidence.last.date)}</time> · <code>${esc(evidence.last.id)}</code>`:
        (cap.usage==="incomplete"?"观察期不足":"本期未见成功");
      const grants=matching.map(s=>`<div data-dir-grant="${esc(s.grant)}" data-dir-action="${esc(cap.action)}" data-dir-region="${esc(cap.region)}">
          <span>${esc(s.path)} <code>${esc(s.grant)}</code></span>
          <b>${s.via.map(k=>esc(roles[k].title)).join(" → ")}</b>
        </div>`).join("");
      const coverage=cap.sources.length>1?" · 多条来源并存，无法判定实际走了哪条":"";
      return `<section class="gd-proof">
        <div class="gd-proof-head"><b>${esc(action.title)}　${regions[cap.region]}</b>
          <span>${esc(systems[action.system].title)} · ${esc(usage[cap.usage])}${action.complete?"":" · 功能待核验"}</span></div>
        <div class="gd-tracks">${grants}</div>
        <div class="gd-proof-audit">${evidence.last?"最近成功　":""}${dates}${evidence.denied?" · 拒绝 "+evidence.denied+" 次":""}
          <span>当前连续持有期自 ${esc(cap.continuous_since)} 起 · 审计覆盖 ${cap.coverage_days} 天${coverage}</span></div>
        <div class="gd-columns">${cap.fields.map(id=>`<span${id===field?' class="gd-mark"':""}>${toMap(id,fields[id].title+" · "+protection[fields[id].protection])}</span>`).join("")}</div>
        </section>`;
    }
    function card(result,spec,only){
      const {person:p,rows,grants,last,denied}=result;
      const badge=tag(state[p.status],p.status==="active"?"gray":"warn");
      const key=Object.entries(cases).find(([,x])=>{
        const input=x.report.input;
        return input.subject===p.id && input.mode==="inventory" && input.remove.length===grants.length &&
          input.remove.every(k=>grants.includes(k));
      });
      const evidence=last?`最近成功　${esc(last.date)}`:denied?"有拒绝记录 · 未见成功":"本期未见成功";
      const showProof=!!rows.length;
      return `<article class="g-directory-row" data-employee="${esc(p.id)}">
          <div class="gd-person">${personTitle(p)}${badge}</div>
          <div class="gd-matches">${showProof?summaryPath(rows):"暂无有效角色"}</div>
          <div class="gd-counts">${showProof?`<b>${grants.length} 条来源 · ${rows.length} 组功能与区域</b>
            <small>${evidence}${denied&&last?" · 有拒绝记录":""}</small>`:"可按岗位任务试算申请"}</div>
          <div class="gd-more"><a class="g-link" href="#person/${esc(p.id)}">个人详情 ${svg("next")}</a>
            ${key?`<a class="g-link" href="#inventory/${key[0]}">试撤整条来源 ${svg("arrow")}</a>`:""}</div>
          ${showProof?`<details data-dir-evidence${only?" open":""}><summary>核对来源、字段与操作记录</summary>
            <div class="gd-evidence">${rows.map(row=>detail(p,row,spec.field)).join("")}</div>
            <p class="gd-note">展开显示匹配功能的全部输出列。点字段看上下游。成功记录按功能和数据区域核对，不能证明读过具体值或已交付文件。</p>
          </details>`:""}
        </article>`;
    }
    function mount(host,hash,fromPerson){
      const query=parse(hash,choices);
      if(!query){
        host.innerHTML=`<div class="g-panel g-study" role="alert"><h2>无法核对目录筛选条件</h2><p>请检查区域、角色、功能和字段。每个条件只能选一次，继承方式需要指定角色。</p><a class="g-link" id="g-clear" href="#directory">清除筛选，返回完整名册 →</a></div>`;
        clear();
        return;
      }
      host.innerHTML=`<section class="gd-search g-panel" aria-label="查找员工与授权">
        <div class="gd-filters">
          <label class="gd-filter gd-find"><span>员工档案</span><span>${svg("search")}<input type="search" id="g-find" maxlength="80" placeholder="姓名、编号、岗位或部门" aria-label="查找员工"></span></label>
          ${select("office","人事常驻地","全部常驻地")}
          ${select("status","任职状态","全部状态")}
          ${select("area","可访问的数据区域","全部数据区域")}
          ${select("action","业务功能","全部功能",actionOptions)}
          ${select("role","角色","全部角色")}
          ${select("mode","角色来源","入口与继承")}
          ${select("field","功能输出字段","全部输出字段",fieldOptions)}
        </div>
        <div class="gd-presets"><span>试一试</span>${examples.map(([title,spec])=>`<a href="${esc(address(spec))}">${esc(title)}</a>`).join("")}
          <button id="g-clear" class="g-link" type="button">清除筛选</button></div>
      </section>
      <div id="g-found" role="status" aria-live="polite"></div>
      <section class="g-panel gd-roster" aria-label="匹配的员工与授权">
        <div class="gd-explain">先在同一条授权路径上核对角色、区域、功能与字段，再按员工去重。离职残留单列提示，最近成功只统计当前连续持有期。</div>
        <div id="g-directory-list"></div>
      </section>`;
      const q=host.querySelector("#g-find");
      const menu=Object.fromEntries(Object.entries(names).map(([k,id])=>[k,host.querySelector("#"+id)]));
      for(const key of Object.keys(menu))menu[key].value=query[key]||"";
      if(fromPerson&&hash===previous.hash)q.value=previous.q;
      function refresh(){
        if(!menu.role.value)menu.mode.value="";
        menu.mode.disabled=!menu.role.value;
        const spec=Object.fromEntries(Object.entries(menu).map(([k,el])=>{
          el.closest(".gd-filter").classList.toggle("gd-applied",!!el.value);
          return [k,el.value];
        }));
        const term=q.value.trim().toLowerCase();
        const selected=!!(spec.role||spec.area||spec.action||spec.field);
        const shown=[];
        for(const person of roster){
          if(spec.status&&person.status!==spec.status || spec.office&&person.region!==spec.office)continue;
          const staff=[person.id,person.name,person.department,person.job,state[person.status]].join(" ").toLowerCase();
          if(term&&!staff.includes(term))continue;
          const rows=paths(person,spec);
          if(selected&&!rows.length)continue;
          for(const row of rows)row.evidence=auditFor(person,row.cap,spec.field);
          const grants=unique(rows.flatMap(row=>row.matching.map(source=>source.grant)));
          const last=rows.map(row=>row.evidence.last).filter(Boolean).sort((a,b)=>b.date.localeCompare(a.date))[0];
          shown.push({person,rows,grants,last,denied:rows.some(row=>row.evidence.denied)});
        }
        applyHistory(address(spec),q.value);
        for(const link of host.querySelectorAll(".gd-presets a")){
          if(!term&&link.hash===previous.hash)link.setAttribute("aria-current","true");
          else link.removeAttribute("aria-current");
        }
        const n=shown.length, left=stats(shown,r=>r.person.status==="left");
        const pathsCount=stats(shown,r=>r.grants.length),used=stats(shown,r=>!!r.last);
        host.querySelector("#g-found").innerHTML=`<strong>${n} <small>/ ${roster.length} 人</small></strong>
          <span>${pathsCount} 条授权来源</span><span>${used} 人有成功操作</span>
          ${left?`<span class="gd-left">${left} 人已离职</span>`:""}
          ${spec.field?toMap(spec.field,"查看字段血缘"):""}`;
        const headline=host.closest(".gov-directory")?.querySelector(".g-page-top .g-tools");
        if(headline){
          const jump=headline.querySelector(".gd-skip")||document.createElement("button");
          if(!jump.isConnected){
            jump.className="g-btn gd-skip";jump.type="button";headline.append(jump);
            jump.addEventListener("click",()=>{
              const results=host.querySelector("#g-found");
              results.tabIndex=-1;results.focus({preventScroll:true});results.scrollIntoView({block:"start"});
            });
          }
          jump.textContent=n?"看结果 · "+n+" 人 ↓":"暂无结果 ↓";
        }
        host.querySelector("#g-directory-list").innerHTML=n?shown.map(r=>card(r,spec,n===1)).join(""):
          `<div class="g-empty"><b>没有符合全部条件的员工</b><p>常驻地与可访问的数据区域可不同。一人持有的多条授权不能拼成一条。</p><button type="button" class="g-link" data-dir-reset>重新筛选</button></div>`;
      }
      function reset(){
        q.value="";
        for(const el of Object.values(menu))el.value="";
        refresh();
        q.focus();
      }
      host.querySelector("#g-clear").addEventListener("click",reset);
      host.addEventListener("click",e=>{if(e.target.closest("[data-dir-reset]"))reset()});
      q.addEventListener("input",refresh);
      for(const el of Object.values(menu))el.addEventListener("change",refresh);
      refresh();
    }
    return {mount,clear,previous:()=>previous.hash};
  };
})();
