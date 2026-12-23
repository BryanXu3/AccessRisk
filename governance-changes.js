(() => {
  'use strict';
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const names = {mask_plain:'尾号变原文',mask_failed:'掩码核验失败',wildcard:'通配查询',explicit:'显式选列',unrelated:'无关列变动',repair:'修复查询'};
  const levels={masked:'末四位',plain:'原值',unknown:'待核验',absent:'列不存在'};
  const display={protection:'保护',transform:'变换',level:'分级',type:'类型',upstream:'上游',unverified:'样本核验'};
  const state={masked:'末四位',plain:'原值',copy:'复制',mask_last4:'仅留末四位',verified:'已核实',unknown:'待核验'};
  const title = {
    mask_plain:'字段没增加，手机号却完整返回了',
    mask_failed:'尾号规则失效，先核对实际输出',
    wildcard:'权限没变，通配查询多带出一列',
    explicit:'视图加了原文列，显式查询仍只取六列',
    unrelated:'上游增加一列，没有进入订单查询',
    repair:'改成显式选列，哪些人仍能看原文'
  };
  const guide={
    mask_plain:'列名、角色和区域均相同。比较这列怎么计算，才能发现保护条件变化。',
    mask_failed:'输出既未通过末四位检查，也没有与原文完全匹配。不能据此认定已返回完整号码，也不能确认脱敏有效。',
    wildcard:'任务允许的字段仍是旧清单。新列被自动带出后，给同一角色也会超出上限。',
    explicit:'在同一个新视图上明确列出允许的六列。底层有原文列，但此功能的返回值不包含它。',
    unrelated:'这里使用整个目录的版本作校验。即使没有影响到这个功能，原审核也须重算，体现保守处理的复核成本。',
    repair:'核对改动后是否仍覆盖任务，另查导出和原文回拨等路径。关闭一个入口未必消除全部原文权限。'
  };
  const linkPair={mask_plain:'mask_failed',mask_failed:'mask_plain',explicit:'wildcard',wildcard:'explicit',unrelated:'explicit',repair:'wildcard'};
  const changeNames={weakened:'保护减弱',unverified:'保护待核实',added:'新增字段',removed:'移出查询'};
  const icon=`<svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12h16M14 6l6 6-6 6"/></svg>`;
  const term=(txt,v)=>`<div><dt>${txt}</dt><dd>${v}</dd></div>`;
  const unit=(n,t)=>`<span><b>${n}</b>${t}</span>`;
  const first = h=>!h.had_plain && h.has_plain;
  const still = h=>h.has_plain;
  const preserved = h=>h.had_plain && !h.has_plain;
  const working = h=>h.status!=='left';
  const affected = v=>v.holders.filter(working);

  function validate(study,data){
    if(study?.schema!=='catalog-changes/1'||!study.synthetic||study.cases?.length!==Object.keys(names).length) throw new Error('Invalid experiment');
    const people=data.company.people;
    if(study.summary.people!==Object.keys(people).length ||
       study.cases.find(c=>c.id==='mask_plain').before.revision!==data.company.catalog_sha256) throw new Error('Directory changed');
    if(!Object.keys(names).every(k=>study.cases.some(v=>v.id===k)))throw new Error('Missing condition');
    for(const c of study.cases){
      if(c.history.post_change!==null || c.history.changed!==0 || c.request.subject!=='E101' ||
          !c.request.evidence_changed || !['stale','blocked'].includes(c.request.old_review) ||
          c.before.revision===c.after.revision) throw new Error('Invalid timeline');
      const live=affected(c);
      if(new Set(live.map(h=>h.subject)).size!==c.impact.people || live.length!==c.impact.areas ||
         new Set(live.flatMap(h=>h.grants)).size!==c.impact.sources ||
         new Set(c.holders.filter(h=>!working(h)).map(h=>h.subject)).size!==c.impact.left_people) throw new Error('Impact mismatch');
      for(const h of c.holders){
        const p=people[h.subject];
        if(!p || p.status!==h.status || !data.company.regions[h.region] || !h.grants.length ||
           !h.grants.every(id=>p.grants.some(g=>g.active && g.id===id && g.areas.includes(h.region))))throw new Error('Unknown source');
      }
    }
  }

  function scan(c,after){
    const s=after?c.after:c.before;
    const flagged=after&&c.request.after.code!=='ready';
    const text = s.projected?(s.protection==='plain'?'返回原文':s.protection==='masked'?'只见尾号':'输出待核验'):'未进入查询';
    const observed = s.valid_rows ? `${s.mask_match} 条符合尾号 · ${s.plain_match} 条匹配原文`
      : s.field_present?'非手机号字段':'当前版本无此列';
    return `<section class="gc-scan ${flagged?'gc-caution':''}">
        <div class="gc-kicker"><span>${after?'变更后':'变更前'}</span><code>${esc(s.revision.slice(0,10))}</code></div>
        <h3>${text}</h3>
        <dl>
          ${term('订单视图',s.view_columns+' 列')}
          ${term('功能取列',(s.projection==='wildcard'?'通配':'显式')+' · '+s.action_columns+' 列')}
          ${term('变更字段',esc(levels[s.protection])+(s.level?' · L'+s.level:''))}
        </dl>
        <small>${observed}</small>
    </section>`;
  }
  function scanner(c){
    const partner=linkPair[c.id];
    return `<section class="g-panel gc-card gc-review">
      <div class="gc-kicker"><h2>订单查询实际带出了什么</h2><a class="g-link" href="#changes/${partner}">对照${names[partner]} ↗</a></div>
      <p>${esc(c.detail)}</p>
      <div class="gc-field"><code>${esc(c.field)}</code><span>${esc(c.after.owner)}</span></div>
      <div class="gc-pair">${scan(c,false)}<i>${icon}</i>${scan(c,true)}</div>
      <p class="gc-note">${guide[c.id]}</p>
    </section>`;
  }
  function request(c,data){
    const r=c.request,d=r.after,clear=d.code==='ready';
    const old=r.old_review==='stale'?'旧凭据已失效，按新目录复核。':'原申请未通过，无法沿用。';
    const meaning={raw:'不符合尾号要求',uncertain:'证据不足',extra:'多出原文字段',met:'符合本次要求'};
    return `<section class="g-panel gc-card gc-approval">
      <div class="gc-kicker"><h2>同一张开通申请</h2><a class="g-link" href="#person/${r.subject}">${r.subject} ↗</a></div>
      <p>${esc(data.company.people[r.subject].name)} · 订单客服 · 本区域 · ${r.days} 天</p>
      <div class="gc-decision ${clear?'gc-ok':''}"><span>原判断　${esc(r.before.title)}</span><strong id="gc-result">${esc(d.title)}</strong></div>
      <dl>${term('超出字段与区域上限',d.outside+' 项')}${term('未覆盖的必需权限',d.missing+' 项')}${term('处理方式与用途',meaning[r.contract])}</dl>
      ${d.protection_breaches.length?`<ul class="gc-alert-list">${d.protection_breaches.map(item=>`<li>${esc(display[item.cause]||item.cause)}　${esc(state[item.expected]||item.expected)} → ${esc(state[item.actual]||item.actual)}</li>`).join('')}</ul>`:''}
      <p class="gc-note">${old}模拟复核未开通任何权限。</p>
    </section>`;
  }

  function headline(c){
    const m=c.impact, resolution=c.id==='repair';
    const left=m.left_people?`另有 ${m.left_people} 名离职人员仍留有授权，单独核查。`:'';
    let message='已登记的在职授权没有受到影响。';
    if(m.unverified)message=`${m.unverified} 项原有权限失去保护证据，需核对返回值。`;
    if(m.new_plain_areas)message=`其中 ${m.first_plain_areas} 个人员与区域组合首次出现已核实的原文路径，${m.first_plain_people} 人此前在所有区域均无此路径。`;
    if(resolution)message=`有 ${m.closed_plain_areas} 个人员与区域组合不再有已核实的原文路径，必需权限缺失 ${m.required_lost} 项。`;
    return `<section class="gc-hero">
      <div><span>固定组织 · 仅改目录和查询</span><h2 id="gc-title">${title[c.id]}</h2>
        <p>${message}${left}</p></div>
      <div class="gc-metrics">${unit(m.people,'在职受影响') }${unit(m.areas,'人员 × 区域')}${unit(m.sources,'有效来源')}</div>
    </section>`;
  }

  function holder(h,company){
    const p=company.people[h.subject];
    const grants=h.grants.map(id=>p.grants.find(g=>g.id===id));
    const readable=list=>list.map(k=>k==='order_lookup'?'订单查询':esc(company.actions[k].title)).join('、');
    const before=readable(h.previous_plain_actions)||'未见已核实路径';
    const after=readable(h.current_plain_actions)||'未见已核实路径';
    const unverified=h.change==='unverified';
    const card=unverified?'本次输出待核实':first(h)?'本区首次明文':preserved(h)?'本区明文路径已关闭':still(h)?'仍有明文路径':'未见已核实路径';
    return `<details class="gc-member">
      <summary><span><b>${esc(p.name)}</b> <code>${h.subject}</code></span>
        <span>${esc(company.regions[h.region])} · ${working(h)?esc(p.job):'已离职'}</span>
        <span>${grants.length} 条授权来源</span>
        <span class="gc-pill ${unverified||first(h)?'flag':''}">${card}</span></summary>
      <div class="gc-evidence"><div><h3>${changeNames[h.change]} · ${esc(h.field)}</h3>
         <p>变更前已核实的原文路径　${before}</p>
         <p>变更后已核实的原文路径　${after}</p>
         ${unverified?'<p>新查询的保护状态未知，不能据此判断已经安全。</p>':''}
         <a class="g-link" href="#person/${h.subject}">查看原始员工档案 ↗</a>
      </div><div>${grants.map(g=>`<p><b>${esc(g.path)} · ${esc(company.roles[g.role].title)}</b><br><code>${esc(g.id)}</code>　至 ${esc(g.until)} 前</p>`).join('')}</div></div>
    </details>`;
  }
  function list(c){
    const filters=[['current','在职范围',working],['first','本区首次明文',h=>working(h)&&first(h)],
      ['other','仍有明文路径',h=>working(h)&&still(h)&&!first(h)],
      ['closed','本区明文已关闭',h=>working(h)&&preserved(h)],
      ['left','离职残留',h=>!working(h)]];
    const tabs=filters.map(([key,text,choose])=>({key,text,rows:c.holders.filter(choose)})).filter(x=>x.rows.length);
    return tabs;
  }
  function members(c,tabs){
    return `<section class="g-panel gc-card gc-members">
      <div class="gc-kicker"><h2>逐人追到授权来源</h2><span>${c.holders.length?'一行对应一人、一个区域':'对照场景'}</span></div>
      ${tabs.length?`<div class="gc-tabs" role="group" aria-label="按影响筛选">${tabs.map(t=>`<button type="button" data-filter="${t.key}">${t.text} ${t.rows.length}</button>`).join('')}</div>
      <div id="gc-members"></div>`:`<div class="gc-empty">已登记功能未带出新增字段，未发现人员权限变化。<a href="#changes/wildcard" class="g-link">对照通配查询 ↗</a></div>`}
    </section>`;
  }
  function evidence(c){
    const h=c.history;
    return `<section class="g-panel gc-card gc-history">
      <div class="gc-kicker"><h2>区分可触达和已发生</h2><span>受控 SQLite 视图</span></div>
      <p>共保留 ${h.events} 条历史事件，变更前订单查询有 ${h.lookup_success} 次成功，其中 ${h.field_success} 次涉及这列。改写的旧记录为 ${h.changed} 条。没有采集变更后的实际操作，无法判断谁已经看到过原文。</p>
      <details><summary>查看版本与复算方法</summary>
        <p>固定人事、角色和授权，在本地合成数据库变更前后分别扫描视图，核对列、读取依赖和样本值。上方的尾号与原文条数只统计该列具备有效源号码的样本，不能当作访问次数或全部数据的保证。</p>
        <p>目录整体版本包含查询取列方式、登记表与视图定义摘要。它能提示变更，无法证明所有 SQL 的语义或真实数据库里的逐行策略。</p>
        <dl>${term('目录版本',esc(c.before.revision.slice(0,12))+' → '+esc(c.after.revision.slice(0,12)))}
          ${term(esc(c.after.asset)+' 定义',esc(c.before.definition_sha256?.slice(0,12))+' → '+esc(c.after.definition_sha256?.slice(0,12)))}</dl>
        <div class="g-command"><code>.venv/bin/python scripts/study_catalog_changes.py --check</code></div>
      </details>
    </section>`;
  }

  window.renderChanges=(main,study,data,id)=>{
    validate(study,data);
    const c=study.cases.find(row=>row.id===id)||study.cases[0];
    const tabs=list(c);
    document.title=names[c.id]+' · 目录变更影响';
    main.innerHTML=`<div class="gc-root">
      <div class="g-page-top"><div><h1>目录变更影响</h1><p>同一套角色与员工，分别核对发布前后的查询和授权。</p></div>
      <a class="g-btn" href="#map/customer.phone">回到手机号血缘图</a></div>
      <nav class="gc-scenarios" aria-label="切换受控变更">${study.cases.map((v,i)=>`<a href="#changes/${v.id}" ${v.id===c.id?'aria-current="page"':''}><span>0${i+1}</span>${names[v.id]}</a>`).join('')}</nav>
      ${headline(c)}
      <div class="gc-main">${scanner(c)}${request(c,data)}</div>
      ${members(c,tabs)}${evidence(c)}
    </div>`;
    const root=main.firstElementChild;
    const choose=key=>{
      const tab=tabs.find(t=>t.key===key);
      root.querySelectorAll('[data-filter]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.filter===tab.key)));
      root.querySelector('#gc-members').innerHTML=tab.rows.map(row=>holder(row,data.company)).join('');
    };
    if(tabs.length)choose(tabs[0].key);
    root.addEventListener('click',event=>{
      const filter=event.target.closest('[data-filter]');
      if(filter)choose(filter.dataset.filter);
    });
  };
})();
