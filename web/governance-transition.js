/* Matched windows for the fictional cases or a standalone, offline review. */
(() => {
  'use strict';
  const by = (rows, key) => rows.find(row => row.id === key);
  const esc = text => String(text ?? '').replace(/[&<>"']/g, c => ({
    '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
  }[c]));
  const list = values => values.map(esc).join('、');
  const qty = v => v.toLocaleString('en-US');
  const percent = (v,n) => n ? (100 * v / n).toFixed(2) + '%' : '—';
  const commands = {add:'开通',remove:'移除',expired:'自然到期',activated:'按期生效'};
  const methods = {plan:'全期方案',stack:'叠加新岗',replace:'直接换岗',unchanged:'维持原状',greedy:'逐段优化'};
  const status = {optimal:'可拟方案',unknown:'待补证',infeasible:'需协调',limit:'超出预算'};
  const rationale = {
    stack:'保留尚未到期的旧权，叠加新岗位模板。',
    replace:'立即退出可调整的旧授权，只加新岗位模板。固定组仍然生效。',
    unchanged:'不主动增撤授权，保留已知的生效与到期安排。',
    plan:'先覆盖所有必需项并排除越界与冲突，再尽量减少可选权限的暴露天数、手工变更和来源占用。',
    greedy:'每段先看当期最小暴露，再看变更成本。旧授权撤掉后不能自行恢复。'
  };
  const reasons = {
    incompatible_candidates:'候选来源各自满足要求，合并后违反互斥约束。请调整分工或申请拆分角色。',
    truncated_duties:'已有确认任务延伸到复核期之后。请扩大复核范围后再规划，避免过早撤掉后续任务无法恢复的权限。',
    mandatory_conflict:'同一区域的互斥操作不能由同一人同时承担。请协调排班或固定授权。',
    fixed_outside:'不可调整的授权超出职责范围。先联系授权组负责人，复核成员关系。',
    task_gap:'该时段缺少已核准任务。请先向岗位负责人补齐排班，不能直接推断应停用所有权限。',
    approval_window:'任务时长超过单次审批上限。请重新确认任务期限和审批依据。',
    unverified_evidence:'关键快照缺失或不同步。先核对人员、任务、授权及可申请目录的取数日期。',
    unknown_mapping:'角色与字段的对应关系还不完整。请业务系统负责人补齐映射。',
    missing_coverage:'现有来源和可申请角色都不能覆盖全部必需字段。请核准一个更小的专用角色。',
    unsafe_bundle:'能覆盖必需项的角色还会引入越界项或互斥动作。请重新设计角色组合。',
    held_would_reopen:'后续任务需要已经撤回的来源。需要另行确认可重新申请的角色。'
  };
  const glyphs = {
    calendar:'<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18M8 15h3"/>',
    swap:'<path d="M4 7h16m-5-5 5 5-5 5M20 17H4m5 5-5-5 5-5"/>',
    person:'<circle cx="12" cy="8" r="4"/><path d="M4 21a8 7 0 0 1 16 0"/>',
    up:'<path d="m7 17 11-11M7 6h11v11"/>',
    copy:'<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M15 5v-1a1 1 0 0 0-1-1H4a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h1"/>',
    ok:'<path d="m4 12 5 5L20 6"/>',
    flag:'<path d="M12 9v4m0 4v.1M10 4 2 18a2 2 0 0 0 2 3h16a2 2 0 0 0 2-3L14 4a2.3 2.3 0 0 0-4 0Z"/>'
  };
  const icon = key => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">`+glyphs[key]+'</svg>';
  const tag = (text,tone='') => `<span class="tr-tag ${tone}">${esc(text)}</span>`;
  const own = (item,key) => Object.prototype.hasOwnProperty.call(item,key);
  const tone = v => v==='optimal'?'yes':v==='infeasible'?'no':'maybe';
  const num = n => `<b class="${n?'tr-risk':''}">${qty(n)}</b>`;
  function dates(origin) {
    const base=Date.parse(origin+'T00:00:00Z');
    const stamp = d => new Date(base+d*86400000).toISOString().slice(0,10);
    const day = d => stamp(d).slice(5).replace('-','/');
    const span = p => p.end===p.start+1 ? day(p.start) : day(p.start)+' – '+day(p.end-1);
    return {day,span,stamp};
  }
  function verify(bundle) {
    if (bundle?.schema!=='role-transition/1'||!bundle.cases?.length||!bundle.catalog?.roles||
        !Number.isFinite(Date.parse(bundle.as_of+'T00:00:00Z'))) throw Error('Bad review');
    const ids=new Set();
    for (const entry of bundle.cases) {
      const check = entry.schema===bundle.schema && entry.read_only===true && !ids.has(entry.id) &&
        /^[A-Za-z][A-Za-z0-9_-]{0,31}$/.test(entry.id) && own(status,entry.status) &&
        (entry.status==='optimal')===!!entry.methods.plan && Array.isArray(entry.periods);
      if (!check) throw Error('Invalid case');
      ids.add(entry.id);
      const routes=entry.request.sources,asSet=items=>new Set(items);
      const choose=(rows,test)=>asSet(rows.filter(test).map(r=>r.id));
      const initial=choose(routes,r=>r.end>=0 && (r.mode==='held'||r.mode==='fixed'&&r.start<0));
      const same=(list,set)=>list.length===set.size && new Set(list).size===set.size && list.every(x=>set.has(x));
      if(Object.keys(entry.methods).length){
        const {posts,verified,horizon}=entry.request, cat=bundle.catalog;
        const edges=new Set(entry.periods.map(p=>p.start));
        if(!verified||posts.some(p=>p.end>horizon)||
           [...posts,...routes].some(r=>[r.start,r.end].some(d=>d>0&&d<horizon&&!edges.has(d))))throw Error('Unverified timeline');
        const indices=new Map(entry.atoms.map((tuple,i)=>[JSON.stringify(tuple),i]));
        const expand=(rules,areas)=>rules.flatMap(r=>r.fields.flatMap(f=>areas.map(z=>indices.get(JSON.stringify([r.action,f,z])))));
        for(const row of routes){
          const role=cat.roles[row.role];
          const wants=expand(role.effective.map(action=>({action,fields:cat.actions[action].fields})),row.scope==='all'?Object.keys(cat.regions):[row.scope]);
          if(!same(entry.source_atoms[row.id],asSet(wants)))throw Error('Bad role mapping');
        }
        for(const period of entry.periods){
          const active=posts.filter(p=>p.start<=period.start&&p.end>period.start);
          const forKind=kind=>active.flatMap(p=>{
            const duty=cat.duties[p.duty];
            return expand(duty[kind],duty.nationwide?Object.keys(cat.regions):[p.region]);
          });
          const required=forKind('needs');
          if(!active.length||!same(period.posts,asSet(active.map(p=>p.id)))||
            !same(period.required,asSet(required))||!same(period.allowed,asSet([...required,...forKind('optional')])))throw Error('Bad task mapping');
        }
      }
      const fields=names=>asSet([...names].flatMap(s=>entry.source_atoms[s]));
      const conflicts=atoms=>{
        const present=new Set([...atoms].map(i=>entry.atoms[i][0]+'@'+entry.atoms[i][2]));
        const found=new Set();
        for(const [a,b] of bundle.catalog.conflicts){
          for(const z of Object.keys(bundle.catalog.regions)){
            if(present.has(a+'@'+z)&&present.has(b+'@'+z))found.add(JSON.stringify([a,b,z]));
          }
        }
        return found;
      };
      for(const [key,m] of Object.entries(entry.methods)){
        if(!own(methods,key)||!entry.periods.length||m.periods.length!==entry.periods.length) throw Error('Inconsistent comparison');
        const sums = {outside:0,missing:0,conflicts:0,duplicates:0,optional:0};
        let changes=0,sourceDays=0,prior=initial;
        for(const [i,step] of m.periods.entries()){
          const p=entry.periods[i],duration=p.end-p.start;
          const active=routes.filter(r=>r.start<=p.start&&p.start<r.end);
          const fixed=choose(active,r=>r.mode==='fixed'), selected=asSet(step.selected);
          const available=asSet(active.map(r=>r.id));
          if(p.start!==(i?entry.periods[i-1].end:0)||duration<=0||
             !same(p.available,available)||!same(p.fixed,fixed)||step.selected.length!==selected.size||
             step.selected.some(s=>!available.has(s))||p.fixed.some(s=>!selected.has(s))||
             active.some(r=>r.mode==='held'&&selected.has(r.id)&&!prior.has(r.id)))throw Error('Bad source selection');
          if(!same(step.add,asSet(step.selected.filter(s=>!prior.has(s)&&!fixed.has(s))))||
             !same(step.remove,asSet([...prior].filter(s=>!selected.has(s)&&available.has(s))))||
             !same(step.expired,asSet([...prior].filter(s=>!available.has(s))))||
             !same(step.activated,asSet([...fixed].filter(s=>!prior.has(s)))))throw Error('Bad change list');
          const have=new Set(),duplicate=new Set();
          for(const s of selected)for(const k of entry.source_atoms[s]){
            if(have.has(k))duplicate.add(k);
            have.add(k);
          }
          const before=fields([...prior].filter(s=>available.has(s))), earlier=fields(prior);
          const steady=fields(step.selected.filter(s=>prior.has(s)||fixed.has(s)));
          const previousNeed=i?entry.periods[i-1].required:p.required;
          const interruption=p.required.filter(k=>previousNeed.includes(k)&&earlier.has(k)&&have.has(k)&&!steady.has(k));
          const pre=conflicts(before),post=conflicts(have),both=conflicts([...before,...have]);
          const overlap=asSet([...both].filter(k=>!pre.has(k)&&!post.has(k)));
          if(!same(step.effective,have)||!same(step.duplicates,duplicate)||
             !same(step.missing,asSet(p.required.filter(v=>!have.has(v))))||
             !same(step.outside,asSet(step.effective.filter(v=>!p.allowed.includes(v))))||
             !same(step.optional,asSet(step.effective.filter(v=>p.allowed.includes(v)&&!p.required.includes(v))))||
             !same(step.conflicts.map(c=>JSON.stringify(c)),post)||
             !same(step.overlap_conflicts.map(c=>JSON.stringify(c)),overlap)||
             !same(step.remove_first_missing,asSet(interruption)))throw Error('Field difference');
          for (const k of Object.keys(sums)) sums[k]+=step[k].length*duration;
          changes+=step.add.length+step.remove.length;
          sourceDays+=selected.size*duration;
          prior=selected;
        }
        if(entry.periods.at(-1).end!==entry.request.horizon || sourceDays!==m.totals.source_days ||
            !same(m.review_after,choose(routes,r=>prior.has(r.id)&&r.end>entry.request.horizon)) ||
            changes!==m.totals.changes || Object.keys(sums).some(k=>sums[k]!==m.totals[k]) ||
            (key==='plan'&&(sums.missing||sums.outside||sums.conflicts))) throw Error('Invalid totals');
      }
    }
  }

  function timeline(entry, method, index, when) {
    const {request,periods}=entry;
    if (!periods.length) return '';
    const row = entry.methods[method];
    const slice=periods.map((p,i)=>{
      const m=row?.periods[i];
      let state = '未核实', risk='quiet';
      if (m) {
        state=m.conflicts.length?'职责冲突':m.missing.length?`缺 ${m.missing.length} 项`:
          m.outside.length?`越界 ${m.outside.length} 项`:(m.overlap_conflicts.length||m.remove_first_missing.length)?'切换有风险':'符合职责';
        risk=m.conflicts.length||m.missing.length||m.outside.length?'no':(m.overlap_conflicts.length||m.remove_first_missing.length)?'maybe':'yes';
      }
      return `<button type="button" class="tr-interval ${risk}" data-period="${i}" aria-pressed="${index===i}">
        <span>${when.span(p)}</span><strong>${state}</strong></button>`;
    }).join('');
    return `<div class="tr-time"><div class="tr-space"><h3>${icon('calendar')}任务日历</h3><small>共 ${request.horizon} 天 · 选择时段看明细</small></div>
      <div class="tr-dates" role="group" aria-label="切换工作时段" style="--segments:${Math.min(4,periods.length)}">${slice}</div></div>`;
  }
  function controls(entry,method) {
    const options=Object.entries(methods).filter(([key])=>own(entry.methods,key));
    if(!options.length)return '';
    return `<div class="tr-control" role="group" aria-label="比较授权方案">${options.map(([k,v])=>
      `<button type="button" data-method="${k}" aria-pressed="${k===method}">${v}</button>`).join('')}</div>`;
  }
  function summary(entry,key) {
    const data=entry.methods[key];
    if(!data)return '';
    const metrics=[['outside','越出边界','项天'],['missing','缺少必需','项天'],['conflicts','职责冲突','对天'],['changes','手动增撤','次']];
    const alt=entry.methods[key==='plan'?'stack':'plan'];
    return `<div class="tr-metrics">${metrics.map(([k,title,unit])=>{
      const val=data.totals[k], before=alt?.totals[k];
      return `<div><span>${title}</span><div><b class="${val&&k!=='changes'?'tr-risk':''}">${qty(val)}</b> ${unit}</div>
        <small>${alt?(key==='plan'?'叠加新岗':'全期方案')+' '+qty(before):'全期汇总'}</small></div>`;
    }).join('')}</div><div class="tr-explain"><b>${methods[key]}</b> · ${rationale[key]} 每项按操作、字段、区域分别计数，持续一天计一项天。</div>`;
  }
  function usage(v) {
    if(!v)return '没有登录观察记录';
    if(!v.complete_through_cut)return '登录日志未覆盖到复核日';
    return v.days_since_login===null?`观察的 ${v.covered_days} 天内未见登录`:`上次登录距今 ${v.days_since_login} 天`;
  }
  function assignments(entry,period,step,catalog,when,method,index) {
    const active = period?.posts || [];
    const {posts,sources}=entry.request;
    const rows=posts.map(job=>{
      const d=catalog.duties[job.duty];
      const area=d.nationwide?'跨区':catalog.regions[job.region];
      return `<li class="${active.includes(job.id)?'tr-current':''}"><span>${esc(area)}</span><div><b>${esc(d.title)}</b>
        <small>${esc(d.purpose)}</small></div><time>${when.span(job)}</time></li>`;
    }).join('');
    const lines=step?Object.entries(commands).flatMap(([action,label])=>
      step[action].map(k=>{
        const grant=by(sources,k);
        let last=index;
        if(action==='add'||action==='activated'){
          while(method.periods[last+1]?.selected.includes(k)) last++;
        }
        const ends=action==='add'||action==='activated'?' · 覆盖至 '+when.stamp(entry.periods[last].end-1)+'（含）':'';
        const title=grant.via==='group'?({remove:'退组',add:'申请入组'}[action]||label):label;
        return `<li>${tag(title,action==='remove'?'maybe':action==='add'?'yes':'')}
          <div><b>${esc(catalog.roles[grant.role].title)}</b><small>${esc(grant.scope==='all'?'全区':catalog.regions[grant.scope])} · ${grant.via==='direct'?'直接授权':'组成员关系'} · ${esc(k)}${ends}</small></div></li>`;
      })): [];
    let change=lines.join('');
    if(step&&!change)change='<li>本段无需手动增撤，请核实已有路径仍然有效。</li>';
    const caution=step?.overlap_conflicts.length || step?.remove_first_missing.length;
    const handoff=[];
    if(step?.overlap_conflicts.length)handoff.push('先开后撤会造成职责冲突');
    if(step?.remove_first_missing.length)handoff.push(`先撤后开将中断 ${step.remove_first_missing.length} 项持续任务权限`);
    return `<div class="tr-two">
      <section><h3>任务依据 <small>${period?'本段 '+active.length+' 项':'待复核'}</small></h3>
        <ul class="tr-jobs">${rows||'<li>没有已确认排班。</li>'}</ul></section>
      <section><h3>${step?'时段起点 · '+when.stamp(period.start):'补证后再规划'}</h3>
        ${step?`<ul class="tr-edits">${change}</ul>`:'<p>当前没有可执行草案。先补齐缺失信息，勿按空权限处理。</p>'}
        ${caution?`<p class="tr-warning">${handoff.join('，')}。请安排原子切换，或经负责人确认的暂停与交接。上面的项目没有执行顺序。</p>`:''}</section></div>`;
  }
  function fieldTable(entry,period,step,catalog) {
    if(!step)return '';
    const all=new Set([...period.required,...step.effective]);
    const names={outside:'越界',missing:'缺少',optional:'可选',required:'必需'};
    const groups=['outside','missing','optional','required'];
    const reason=k=>groups.find(v=>step[v]?.includes(k))||'required';
    const lines=[...all].sort((a,b)=>groups.indexOf(reason(a))-groups.indexOf(reason(b))||a-b);
    const rows=lines.map(k=>{
      const [action,field,area]=entry.atoms[k],info=catalog.actions[action];
      const sources=step.selected.filter(id=>entry.source_atoms[id].includes(k));
      const trace=sources.map(id=>{
        const grant=by(entry.request.sources,id),role=catalog.roles[grant.role];
        const via=role.paths.filter(p=>p.action===action).map(p=>p.via.map(id=>esc(catalog.roles[id].title)).join(' → '));
        return `<span>${esc(id)} · ${via.join(' / ')}</span>`;
      }).join('');
      const tasks=entry.request.posts.filter(t=>{
        const d=catalog.duties[t.duty];
        return period.posts.includes(t.id)&&(d.nationwide||t.region===area)&&
          [...d.needs,...d.optional].some(x=>x.action===action&&x.fields.includes(field));
      }).map(t=>catalog.duties[t.duty].title);
      const key=reason(k);
      return `<tr data-type="${key}" data-dup="${sources.length>1}"><td>${tag(names[key],key==='outside'||key==='missing'?'no':key==='required'?'yes':'')}
        ${sources.length>1?tag('多路径'):''}</td><td>${esc(info.title)}<small>${esc(catalog.systems[info.system])} · ${esc(catalog.regions[area])}</small></td>
        <td>${esc(catalog.fields[field])}<small>${esc(field)}</small></td><td>${list(tasks)||'没有职责依据'}</td>
        <td>${trace||'无有效来源'}</td></tr>`;
    }).join('');
    return `<section class="tr-panel tr-evidence"><div class="tr-space"><h3>字段与授权路径 <small>本段 ${all.size} 项</small></h3>
      <label>筛选 <select aria-label="筛选字段依据" id="tr-filter"><option value="all">全部字段</option>
      ${groups.map(k=>`<option value="${k}">${names[k]} · ${lines.filter(x=>reason(x)===k).length}</option>`).join('')}
      <option value="dup">多路径 · ${step.duplicates.length}</option></select></label></div>
      <div class="tr-scroll"><table><thead><tr><th>判断</th><th>操作与地区</th><th>数据字段</th><th>对应职责</th><th>有效来源与继承</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p id="tr-empty" hidden>当前时段没有符合筛选的项目。</p></section>`;
  }
  function diagnosis(entry,method,period,step,when,catalog) {
    let text='', title='', kind='yes';
    if(!entry.methods.plan){
      const issue=entry.issues[0];
      title=entry.status==='unknown'?'先补齐依据，暂不建议开通或撤回':entry.status==='limit'?'已停止搜索，无法给出最优方案':'当前条件下没有可行方案';
      const affected=entry.periods[issue?.index];
      const days=affected?when.span(affected)+' · ':'';
      const detail=(issue?.conflicts||[]).map(([a,b,z])=>[catalog.regions[z],catalog.actions[a].title,catalog.actions[b].title].join(' / '));
      text=days+(reasons[entry.reason]||'请收窄已确认的候选目录，保留全部任务和固定来源，再复算。')+
        (entry.stale?.length?' 待补 '+entry.stale.map(k=>({hr_on:'人事快照',tasks_on:'任务快照',grants_on:'在用授权',offers_on:'候选授权'})[k]).join('、')+'。':'')+
        (detail.length?' '+detail.join('；'):'')+(issue?.sources?.length?' 相关来源 '+issue.sources.join('、'):'');
      if (step) text+=' 下方只展示对照，不是可采用的工单。';
      kind=tone(entry.status);
    } else if (step.conflicts.length || step.missing.length || step.outside.length) {
      title='本段不符合岗位要求';
      text=`共缺 ${step.missing.length} 项，${step.outside.length} 项超出职责，${step.conflicts.length} 对操作冲突。请在下方按字段核实。`;
      kind='no';
    } else if (step.overlap_conflicts.length||step.remove_first_missing.length){
      title='本段权限符合，切换顺序需要协调';
      text='请确认系统能否同步变更，及交接时是否需要先暂停业务。';
      kind='maybe';
    } else {
      title=`覆盖 ${period.required.length} 项必需权限，没有越界或冲突`;
      text=step.duplicates.length?step.duplicates.length+' 项有多条授权路径。撤掉一个来源后，仍需检查其他路径。':
        step.optional.length?`另有 ${step.optional.length} 项在允许范围内，但并非必需。`:'请以实际读权复验本段结果，尤其要核对数据范围和到期时间。';
      if(method!=='plan'&&(entry.methods[method].totals.outside||entry.methods[method].totals.missing||entry.methods[method].totals.conflicts)){
        kind='maybe';text='其他时段仍有缺口、越界或冲突，不能对整个周期放行。';
      }
    }
    return `<div class="tr-notice ${kind}" role="status">${icon(kind==='yes'?'ok':'flag')}<div><b>${esc(title)}</b><p>${esc(text)}</p></div></div>`;
  }
  function caseBody(c,key,index,catalog,when) {
    const m=c.methods[key], period=c.periods[index], step=m?.periods[index];
    const selected=step?.selected||[];
    const permissions = selected.map(id=>{
      const a=by(c.request.sources,id);
      return `<span class="tr-token">${esc(id)} · ${esc(catalog.roles[a.role].title)} · ${esc(a.scope==='all'?'全区':catalog.regions[a.scope])}${a.mode==='fixed'?' · 固定':''}</span>`;
    }).join('');
    return `<section class="tr-panel tr-case">
      <div class="tr-space"><div><span class="tr-person">${icon('person')} ${esc(c.subject)} · ${esc(c.department)}</span>
      <h2>${esc(c.from_job)} ${icon('swap')} ${esc(c.to_job)}</h2></div>${tag(status[c.status],tone(c.status))}</div>
      <p class="tr-story">${esc(c.story)}</p>
      ${own(c,'usage')?`<p class="tr-usage">${esc(usage(c.usage))} · 登录频率不参与授权求解。</p>`:''}
      ${controls(c,key)}${summary(c,key)}${timeline(c,key,index,when)}
      ${diagnosis(c,key,period,step,when,catalog)}
      ${assignments(c,period,step,catalog,when,m,index)}
      ${step?`<div class="tr-chosen"><strong>本段有效来源</strong>${permissions||'无'}</div>`:''}
      ${m?.review_after.length?`<p class="tr-trace">${when.stamp(c.request.horizon)} 起重新核实 ${list(m.review_after)}。本次不决定观察期以后的授权。</p>`:''}
      </section>${fieldTable(c,period,step,catalog)}`;
  }
  function compare(data) {
    const {summary:s}=data;
    const rows=Object.entries(methods).filter(([key])=>s.methods[key]).map(([key,name])=>{
      const m=s.methods[key];
      return `<tr class="${key==='plan'?'tr-accent':''}"><th>${name}</th><td>${m.subjects}</td><td>${num(m.outside)}</td><td>${num(m.missing)}</td><td>${num(m.conflicts)}</td><td>${m.changes}</td><td>${m.source_days}</td></tr>`;
    }).join('');
    return `<details class="tr-panel tr-details"><summary>同一批任务，换一种审批方法会怎样？</summary>
      <p>共有 ${s.cases} 人，仅汇总有全期方案的 ${s.optimal} 人、${s.subject_days} 人天。逐段优化无法走完整个周期的人不计入该行，请核对分母。</p>
      <div class="tr-scroll"><table><thead><tr><th>方案</th><th>人数</th><th>越界项天</th><th>缺少项天</th><th>冲突对天</th><th>手动次数</th><th>来源天</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p>同一操作、字段、地区通过两个角色获得，权限只算一项，来源分开算。手动增撤各计一次，到期失效不计。全期方案按优先级优化，减少一次变更有时要多保留几天来源。比较结果不等同于生产节省。</p></details>`;
  }
  function queue(data,route){
    const s=data.summary;
    return `<section class="tr-panel">
      <div class="tr-space"><h2>待复核人员</h2><small>${s.cases} 人 · ${s.optimal} 人有条件拟出草案</small></div>
      <div class="tr-tools"><input id="tr-query" type="search" aria-label="按人员、岗位或部门查找" placeholder="查找人员、部门或岗位" maxlength="96">
      <select id="tr-state" aria-label="选择复核状态"><option value="">全部状态</option>${Object.entries(status).map(([k,v])=>`<option value="${k}">${v} · ${s[k]}</option>`).join('')}</select></div>
      <div class="tr-scroll"><table class="tr-list"><thead><tr><th>员工与部门</th><th>职责变动</th><th>复核期</th><th>状态</th><th>下一步</th></tr></thead><tbody>
      ${data.cases.map(row=>`<tr data-status="${row.status}"><td><b>${esc(row.subject)}</b><small>${esc(row.department)}</small></td><td>${esc(row.from_job)} → ${esc(row.to_job)}</td>
        <td>${row.request.horizon} 天</td><td>${tag(status[row.status],tone(row.status))}</td>
        <td><a href="#transition/${route(row)}">${row.status==='optimal'?'核对草案':'查看原因'} ${icon('up')}</a></td></tr>`).join('')}</tbody></table></div>
        <p id="tr-no-rows" role="status" hidden>没有匹配记录。请调整复核状态或搜索条件。</p></section>`+compare(data);
  }
  function receipt(record,key,local,catalog,link) {
    const statusText={
      drift:['实际权限与方案不一致','先处理已确认偏差，同时补查未知项。检查系统实际结果和授权路径。','no'],
      incomplete:['证据不足，暂缓验收','没有发现明确偏差。但返回空集、超时、缺行都不能证明访问已被拒绝。','maybe'],
      matched:['当日列入核验的项目全部一致','结论只针对这份目录、这个人和这一天。下一次排班、继承或到期变化后仍要复验。','yes']
    };
    if(record.schema!=='staff-readback/1' || !own(statusText,record.verdict) ||
      record.drift.length!==record.drift_count || record.unresolved.length!==record.unresolved_count ||
      record.verdict!==(record.drift_count?'drift':record.unresolved_count?'incomplete':'matched'))throw Error('Invalid result');
    const [title,text,kind]=statusText[record.verdict];
    const examples={extra:'明文仍可见',mask:'脱敏不符',lost:'新职责缺权',empty:'只有空结果',aligned:'全部一致'};
    const hints={
      extra:'六条授权路径都与计划相符，华东明文手机号仍能读到。先核对实际读到的是哪个视图，再排查旧会话和其他授权。',
      mask:'订单查询功能正常，但探针发现脱敏手机号返回了明文。只检查字段是否可见，无法验出脱敏规则失效。',
      lost:'华南客户核对的直接授权 G6 未生效，同一来源关联的四个字段也被拒绝。五处差异可能只有一个原因。',
      empty:'华东明文手机号的查询只返回了空集。用范围内已知存在、结果可核实的测试记录，分别验证允许与拒绝。',
      aligned:'来源清单、六条授权路径和四个区域共 160 项字段结果都已核对。'
    };
    const labels={wrong_mask:'脱敏错误',wrong_scope:'行范围错误',complete:'已核全',unexpected:'有额外来源',visible:'可访问',denied:'拒绝',absent:'无此授权',present:'授权存在',empty:'空结果',unknown:'未知'};
    const selected=local?'':`<nav class="tr-receipts" aria-label="对照五种回读结果">${Object.entries(examples).map(([v,label])=>
      `<a href="#transition/receipt~${v}" ${v===key?'aria-current="page"':''}>${label}</a>`).join('')}</nav>`;
    const details=[...record.drift,...record.unresolved].map(({target,observed,goal})=>{
      const [type,a,b,c,d]=target;
      const area=c==='all'?'全区':own(catalog.regions,c)?catalog.regions[c]:c;
      const line=type==='inventory'?['来源清单','是否完整']:
        type==='source'?[a+' · '+(own(catalog.roles,b)?catalog.roles[b].title:b),area+(d==='group'?' · 组成员关系':' · 直接授权')]:
        [catalog.fields[b]+' · '+area,catalog.actions[a].title+' · '+b];
      return `<li><div><b>${esc(line[0])}</b><small>${esc(line[1])}</small></div>
        <div><small>方案要求</small>${esc(labels[goal])}</div><div><small>实际观察</small>${tag(labels[observed],['empty','unknown'].includes(observed)?'maybe':'no')}</div></li>`;
    }).join('');
    const matches=Object.values(record.matched).reduce((a,b)=>a+b,0);
    return `<section class="tr-panel tr-proof" data-verdict="${record.verdict}">
      <div class="tr-space"><div><span class="tr-person">${icon('person')} ${esc(record.subject)} · ${esc(record.on)}</span>
      <h2>变更完成，实际能读到什么？</h2></div><a href="#transition/${link}">查看当日方案 →</a></div>
      ${selected}
      <div class="tr-metrics">${[['检查项',matches+record.drift_count+record.unresolved_count],['一致',matches],['明确偏差',record.drift_count],['待核实',record.unresolved_count]].map(([label,v],i)=>
        `<div><span>${label}</span><div><b class="${i>1&&v?'tr-risk':''}">${qty(v)}</b></div></div>`).join('')}</div>
      <div class="tr-notice ${kind}" role="status">${icon(kind==='yes'?'ok':'flag')}<div><b>${title}</b><p>${local?text:hints[key]}</p></div></div>
      ${details?`<h3>逐项核实</h3><ul class="tr-results">${details}</ul>`:''}
      <p>已核对一致的项目中，来源清单 ${record.matched.inventory} 项，授权路径 ${record.matched.source} 项，字段结果 ${record.matched.cell} 项。</p>
      </section><section class="tr-panel"><h3>如何验收一张调岗工单</h3>
      <p>先查目录中有哪些直接授权和组成员关系，再用独立的业务系统观察确认字段、操作和区域。请用脱敏与行范围探针核实内容。只拿到字段名时，记为未知。</p>
      <p>${local?'本单按人员、日期和原名单的报告编号绑定。输入清单与回读记录由复核方提供，工具不校验来源真实性。':'此处为合成回读，按已核全的十项操作计算，未纳入字段映射不完整的旧报表。接入时先确认实际系统范围。'}</p>
      </section>`;
  }
  function activity(a,days,w) {
    if(a?.schema!=='activity-review/1'||!own(a.pooled,days)||a.series[days].length!==12)throw Error('Invalid cohorts');
    const total=a.pooled[days],idata=a.series[days];
    const elevated=total.idle;
    const max=Math.max(...idata.map(x=>x.idle[1]/x.idle[0]));
    const cohortText={idle:`有历史，近 ${days} 天未登录`,no_history:'未观察到历史登录',seen_recently:`近 ${days} 天登录过`};
    const bars=idata.map(({idle:[n,v]},i)=>{
      const ratio=percent(v,n);
      return `<button type="button" data-window="${i+1}" aria-pressed="${i+1===w}" aria-label="第 ${i+1} 个窗口，${n} 个账号中 ${v} 个再次登录，${ratio}">
        <span><i style="height:${Math.max(2,100*v/n/max)}%"></i></span><b>${i+1}</b></button>`;
    }).join('');
    const current=idata[w-1].idle;
    const sum=(d,i)=>a.pooled[d].idle[i];
    const band = [sum('60','observations')-sum('90','observations'),sum('60','returns')-sum('90','returns')];
    const delta=(period,i)=>a.series['60'][period].idle[i]-a.series['90'][period].idle[i];
    const ranges=[[30,60],[60,90],[90,180],[180,null]];
    const table=ranges.map(([lo,hi])=>{
      const value=(k,i)=>a.series[lo][k].idle[i]-(hi?a.series[hi][k].idle[i]:0);
      const past=i=>Array.from({length:11},(_,k)=>value(k,i)).reduce((x,y)=>x+y,0);
      const cell=(x,y)=>`<td>${percent(y,x)}<small>${qty(y)} / ${qty(x)}</small></td>`;
      return `<tr class="${lo===days?'tr-accent':''}"><th>${hi?(lo+1)+'–'+hi:'超过 180'} 天</th>
        ${cell(past(0),past(1))}${cell(value(11,0),value(11,1))}</tr>`;
    }).join('');
    return `<section class="tr-panel tr-activity"><div class="tr-space"><h2>多久没登录，值得发起复核？</h2>${tag('IAM-UEBA · 公开日志')}</div>
      <p>过去登录过，但回看期内没有登录。观察这些账号接下来 30 天会不会再次登录身份平台。</p>
      <div class="tr-control" role="group" aria-label="切换回看期">${[30,60,90,180].map(d=>`<button type="button" data-days="${d}" aria-pressed="${d===days}">${d} 天</button>`).join('')}</div>
      <div class="tr-study"><div><div class="tr-kpi">${percent(elevated.returns,elevated.observations)}</div>
      <b>后续 30 天重新登录</b>
      <p>${qty(elevated.returns)} / ${qty(elevated.observations)} 次账号观察</p>
      <p>按账号去重，${qty(elevated.accounts)} 个账号中有 ${qty(elevated.returning_accounts)} 个至少回来过一次。</p></div>
      <div><div class="tr-space"><h3>每期重新登录比例</h3><small>12 期 · 自早至晚</small></div>
      <div class="tr-bars" role="group" aria-label="查看某个窗口的分子和分母">${bars}</div>
      <div role="status" class="tr-window">第 ${w} 期 · ${qty(current[1])} / ${qty(current[0])} 个账号 <b>${percent(current[1],current[0])}</b></div></div></div>
      <div class="tr-notice maybe">${icon('flag')}<div><b>登录了身份平台，不一定用过某项权限</b><p>缺少登录也不能证明没有业务职责。低频备岗应核对排班和替代人，本页不触发撤权。</p>
      <a href="#transition/backup~plan~1">查看年结备岗案例 →</a></div></div></section>
      <section class="tr-panel"><h3>先把没有历史的账号分开</h3>
      <div class="tr-scroll"><table><thead><tr><th>观察组</th><th>账号观察次数</th><th>后续有登录</th><th>比例</th></tr></thead><tbody>
      ${Object.entries(cohortText).map(([k,l])=>`<tr><th>${l}</th><td>${qty(total[k].observations)}</td><td>${qty(total[k].returns)}</td><td>${percent(total[k].returns,total[k].observations)}</td></tr>`).join('')}
      </tbody></table></div>
      <h3>只看前十一期，能判断下一期吗？</h3>
      <p>按上次登录距观察点的天数分组。每次观察只落入一个区间。分子为随后 30 天有登录的账号观察次数，分母为该组账号观察次数。</p>
      <div class="tr-scroll tr-bands"><table><thead><tr><th>距上次登录</th><th>前 11 期汇总</th><th>第 12 期</th></tr></thead><tbody>${table}</tbody></table></div>
      <p>61–90 天这组，全部 12 期合计 ${qty(band[1])} / ${qty(band[0])}（${percent(band[1],band[0])}）。仅看最后一期则是 ${delta(11,1)} / ${delta(11,0)}。各期差异很大，不能用总平均替代近期情况。</p>
      <p>最后两期全平台各有 ${a.traffic[10][1]} 天、${a.traffic[11][1]} 天记录到登录，总量从 ${qty(a.traffic[10][0])} 次降至 ${qty(a.traffic[11][0])} 次。每天有记录不能保证日志完整，也不足以推断变化原因。</p>
      <details class="tr-details"><summary>查看入组条件和数据来源</summary><p>从最后一条事件所在日的零点向前取 12 个互不重叠的 30 天结果窗口。每个窗口开始前，账号需有唯一创建记录和至少一次角色分配，两者均已过去至少 180 天，且此前未见删除。回看期包含起始日，不包括观察点。窗口之间可能重复同一账号。</p>
      <p>来源为 Mayor Gallego 等发布的 <a href="https://doi.org/10.5281/zenodo.22871318" target="_blank" rel="noreferrer">IAM-UEBA v1 ↗</a>，<a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noreferrer">CC BY 4.0</a>。从 2,184,272 条匿名事件重新分组，仅发布统计结果。记录不含任务、字段使用真值和撤权后果。</p></details></section>`;
  }
  window.renderTransition=(main,data,locationKey,sync,cohorts,examples)=>{
    verify(data);
    const local=!!data.review_id;
    const when=dates(data.as_of);
    const identify=c=>local?'s-'+(data.cases.indexOf(c)+1):c.id;
    const getChoice=c=>c.methods.plan?'plan':c.methods.stack?'stack':'hold';
    const initial=c=>c.issues[0]?.index||0;
    const route=c=>[identify(c),getChoice(c),initial(c)].join('~');
    const find=sel=>main.querySelector(sel);
    const all=sel=>[...main.querySelectorAll(sel)];
    const focus=sel=>{if(sel)find(sel)?.focus({preventScroll:true});};
    const raw=locationKey|| (local?(data.readback?'receipt':'queue'):route(data.cases[0]));
    const [name,variant,slot,...tail]=raw.split('~');
    let entry=data.cases.find(row=>identify(row)===name);
    const overview=name==='queue'&&variant===undefined;
    const study=!local&&name==='activity';
    const numeric=slot!==undefined&&/^(0|[1-9]\d{0,2})$/.test(slot);
    const proof=name==='receipt' && variant!=='' && slot===undefined && (local?!!data.readback&&variant===undefined:own(examples||{},variant||'extra'));
    const valid=!tail.length && (proof || overview || (study?(variant===undefined||
      (['30','60','90','180'].includes(variant)&&numeric&&+slot>0&&+slot<=12)):
      !!entry&&(variant===undefined || (own(entry.methods,variant)||variant==='hold'&&!Object.keys(entry.methods).length)&&numeric&&+slot<Math.max(1,entry.periods.length))));
    if(!valid) {
      main.innerHTML=`<div class="tr-root"><section class="tr-panel" role="alert"><h2>找不到这份复核记录</h2>
        <p>记录、方案或所选时段不匹配，未显示其他人的数据。</p>
        <a href="#transition/queue">返回复核名单 →</a></section></div>`;
      return;
    }
    entry=entry||data.cases[0];
    const nav=[['复核名单','queue',overview],['人员方案',route(entry),!overview&&!study&&!proof]];
    if(!local || data.readback) nav.push(['变更验收',local?'receipt':'receipt~extra',proof]);
    if(!local) nav.push(['闲置复核','activity~90~12',study]);
    const incomplete=local && Object.values(data.catalog.actions).some(a=>!a.complete);
    const guide=local?`<details class="tr-details tr-panel"><summary>报告范围与复验</summary>
      <p>只读建议，不会向业务系统写入。先核对人事变动日、批准任务和固定权限，再将工单交由相应负责人确认。需要协同的变更不能逐条直接执行。独立采集各系统的实际授权及字段结果，用 check 命令复核。空行和超时均按未知处理。</p>
      <p>输入基准日 ${esc(data.as_of)} · 目录 ${esc(data.catalog.revision)} · 报告编号 <code>${esc(data.review_id)}</code>。报告包含本地输入，妥善保存。</p></details>`:
      `<details class="tr-details tr-panel"><summary>如何复核自己的授权表？</summary><p>在 AccessRisk 仓库根目录，先用合成样例生成一份本机报告。将独立核准的岗位任务、授权路径和可申请角色按样例映射。起始日生效，结束日不再有效。这里只做离线审阅，不在公开页面上传员工表。</p>
      <pre>mkdir -p private
python3.12 -ISB research/transition_review/run.py example --out private/sample
python3.12 -ISB research/transition_review/run.py review private/sample --out private/audit</pre>
      <p>打开 private/audit/review.html，按人员核对。登录记录不能替代岗位任务。仅用脱敏编号，勿将输入和报告提交到代码仓库。</p>
      <a href="https://github.com/BryanXu3/AccessRisk/tree/main/research/transition_review" target="_blank" rel="noreferrer">查看表格约定和独立复验方法 ${icon('up')}</a></details>`;
    main.innerHTML=`<div class="tr-root"><div class="tr-head"><h1>${study?'闲置访问复核':'调岗与兼岗复核'}</h1>
      <nav aria-label="调岗复核视图">${nav.map(([label,key,active])=>`<a href="#transition/${key}"${active?' aria-current="page"':''}>${label}</a>`).join('')}</nav></div>
      ${incomplete?'<p class="tr-warning">目录中存在映射不完整的操作。本报告仅可初审，无法生成全量验收单。请先由系统负责人补全字段。</p>':''}
      <div id="tr-display"></div>${guide}<footer>${local?'本机快照 · '+esc(data.as_of):study?'公开样本 · 仅含汇总':'合成组织 · '+data.cases.length+' 个案例'} <span>只读复核，不会修改授权</span></footer></div>`;
    const display=find('#tr-display');
    if(proof){
      const selected=variant||'extra';
      const record=local?data.readback:examples[selected];
      const obj=data.cases.find(c=>c.subject===record.subject);
      if(!obj || local && data.review_id!==record.review_id) throw Error('Unknown readback');
      const domain={inventory:1,source:obj.request.sources.length,
        cell:Object.values(data.catalog.actions).filter(a=>a.complete).reduce((n,a)=>n+a.fields.length,0)*Object.keys(data.catalog.regions).length};
      for(const {target} of [...record.drift,...record.unresolved]){
        const [type,name,role,scope,via]=target;
        if(type==='source'&&!obj.request.sources.some(v=>v.id===name&&v.role===role&&v.scope===scope&&v.via===via))continue;
        if(!own(domain,type))throw Error('Bad readback key');
        domain[type]--;
      }
      if(Object.keys(record.matched).length!==3||Object.entries(domain).some(([k,v])=>v<0||v!==record.matched[k]))throw Error('Readback count');
      const offset=(Date.parse(record.on)-Date.parse(data.as_of))/86400000;
      const i=obj.periods.findIndex(p=>p.start<=offset && offset<p.end);
      if(i<0||!obj.methods.plan) throw Error('No active plan');
      display.innerHTML=receipt(record,selected,local,data.catalog,identify(obj)+'~plan~'+i);
      return;
    }
    if(overview){
      display.innerHTML=queue(data,route);
      const filter=()=>{
        const state=find('#tr-state').value,term=find('#tr-query').value.trim().toLowerCase();
        const rows=all('.tr-list tr[data-status]');
        rows.forEach(t=>{t.hidden=!!(state&&t.dataset.status!==state||!t.textContent.toLowerCase().includes(term))});
        find('#tr-no-rows').hidden=rows.some(t=>!t.hidden);
      };
      find('#tr-state').onchange=filter;find('#tr-query').oninput=filter;
      return;
    }
    if(study){
      const draw=(days,w,restore)=>{
        display.innerHTML=activity(cohorts,days,w);
        sync(`#transition/activity~${days}~${w}`);
        all('[data-days]').forEach(b=>b.onclick=()=>draw(+b.dataset.days,w,`[data-days="${b.dataset.days}"]`));
        all('[data-window]').forEach(b=>b.onclick=()=>draw(days,+b.dataset.window,`[data-window="${b.dataset.window}"]`));
        focus(restore);
      };
      draw(+variant||90,+slot||12);
      return;
    }
    const draw=(key,index,restore)=>{
      const method=entry.methods[key];
      const selector=`<div class="tr-choice"><label for="tr-staff">复核对象</label>
        <select id="tr-staff">${data.cases.map(row=>`<option value="${esc(identify(row))}"${row===entry?' selected':''}>${esc(row.subject+' · '+row.title)}</option>`).join('')}</select>
        <button type="button" class="tr-note" id="tr-save">${icon('copy')} 保存复核单</button></div>`;
      const onlyPlan=method&&key==='plan';
      display.innerHTML=selector+caseBody(entry,key,index,data.catalog,when)+compare(data);
      const save=find('#tr-save');
      if(!onlyPlan) save.textContent='保存对照记录';
      save.onclick=()=>{
        const payload={schema:"transition-note/1",read_only:true,as_of:data.as_of,review_id:data.review_id||null,
          subject:entry.subject,catalog_sha256:entry.catalog_sha256,method:key,
          intended_as:onlyPlan?'proposal':'comparison_only',can_auto_apply:false,case:entry};
        const href=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)+'\n'],{type:'application/json'}));
        const a=document.createElement('a');a.download='access-review-'+identify(entry)+'.json';a.href=href;
        a.click();setTimeout(()=>URL.revokeObjectURL(href),2500);
      };
      const hash=`#transition/${identify(entry)}~${key}~${index}`;
      sync(hash);
      find('.tr-head [aria-current]').href=hash;
      find('#tr-staff').onchange=event=>{
        entry=data.cases.find(c=>identify(c)===event.target.value);
        draw(getChoice(entry),initial(entry),'#tr-staff');
      };
      all('[data-period]').forEach(b=>b.onclick=()=>draw(key,+b.dataset.period,`[data-period="${b.dataset.period}"]`));
      all('[data-method]').forEach(b=>b.onclick=()=>draw(b.dataset.method,index,`[data-method="${b.dataset.method}"]`));
      const select=find('#tr-filter');
      if(select){
        select.onchange=()=>{
          const rows=all('.tr-evidence tr[data-type]');
          rows.forEach(r=>{r.hidden=select.value==='dup'?r.dataset.dup!=='true':!['all',r.dataset.type].includes(select.value);});
          find('#tr-empty').hidden=rows.some(r=>!r.hidden);
        };
        select.onchange();
      }
      focus(restore);
    };
    draw(variant||getChoice(entry),numeric?+slot:initial(entry));
  };
})();
