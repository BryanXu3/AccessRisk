(() => {
  'use strict';

  const h = value => String(value).replace(/[&<>"']/g, c => ({
    '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
  })[c]);
  const fmt = n => Number(n).toLocaleString('zh-CN');
  const count = n => Number.isSafeInteger(n) && n >= 0;
  const pct = (n,d) => d ? (100*n/d).toFixed(1)+'%' : '—';
  const prios = ['P0','P1','P2','none'];
  const flags = ['left','sod','observed','outside','unknown','missing','expiring','overhang','gap','idle','duplicate'];
  const examples = {
    majority:'同岗多数',frequent:'登录频繁',seasonal:'年结备岗',multi:'跨岗代班',
    moved:'调岗遗留',left:'离职残留',group:'重复来源',mixed:'残余与损失并存',
    duration:'撤后延迟缺口',goal:'补齐前查互斥'
  };
  const kinds = {primary:'主岗',previous:'原岗位',relief:'临时代班'};
  const stateNames = {active:'在职',moved:'已调岗',left:'已离职'};
  const viaNames = {group:'组授权',direct:'直接授权'};
  const age = n => n===null?'未见记录':n===0?'今天':fmt(n)+' 天前';
  const pageSize = 8;
  const icons = {
    chart:'<path d="M3 20V4m0 16h18M8 15v-5m5 5V5m5 10v-3"/>',
    search:'<circle cx="10" cy="10" r="6.5"/><path d="m15 15 6 6"/>',
    next:'<path d="m9 6 6 6-6 6"/>',
    prev:'<path d="m15 6-6 6 6 6"/>',
    tune:'<path d="M4 7h5m4 0h7M4 17h9m4 0h3"/><circle cx="11" cy="7" r="2"/><circle cx="15" cy="17" r="2"/>',
    group:'<circle cx="9" cy="8" r="3.4"/><path d="M2.8 20v-1.9a5 5 0 0 1 5-5h2.4a5 5 0 0 1 5 5V20M16 5a3.4 3.4 0 0 1 0 6.3m2 2.5a5 5 0 0 1 3 4.6V20"/>',
    file:'<path d="M6 3h8l4 4v14H6zm8 0v5h4M9 12h6m-6 4h4"/>',
    back:'<path d="M20 12H4m6-6-6 6 6 6"/>',
    open:'<path d="M9 5H5v14h14v-4M11 13l9-9m-7 0h7v7"/>'
  };
  const icon = k => `<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${icons[k]}</svg>`;
  const options = obj => Object.entries(obj).map(([k,v])=>`<option value="${h(k)}">${h(v)}</option>`).join('');
  const tally = (label,text) => `<div><span>${label}</span><b>${text}</b></div>`;

  function requireData(d, source) {
    if (d?.schema !== 'governance-batch/1' || !Array.isArray(d.people) || !d.people.length ||
        d.people.length !== d.totals?.people || d.as_of !== source?.company?.as_of ||
        !d.evaluation?.methods?.system_login || !d.evaluation?.methods?.action_idle ||
        !d.evaluation?.unresolved || !d.evaluation?.primary_only || !d.removal?.term || !d.labels?.jobs || !d.labels.departments ||
        !count(d.evaluation?.preflight?.goal_sod) || !count(d.evaluation?.preflight?.task_sod) ||
        !Array.isArray(d.policy_atoms) || !d.policy_atoms.length ||
        !prios.every(k=>count(d.priorities?.[k]) && d.labels.priorities?.[k]) ||
        !flags.every(k=>count(d.flags?.[k]) && d.labels.flags?.[k])) {
      throw new Error('Incomplete batch snapshot');
    }
    const matrix=d.evaluation;
    const methods=['login','system_login','action_idle','peer','boundary'];
    if (!matrix.reasons || !methods.every(k=>{
      const r=matrix.methods[k];
      return r && [r.tp,r.fn,r.fp,r.tn].every(count) &&
        r.tp+r.fn===matrix.positive && r.fp+r.tn===matrix.negative;
    }) || matrix.positive+matrix.negative!==matrix.n ||
        d.removal.n+d.removal.unknown!==d.totals.active_grants ||
        d.removal.term.lost!==d.removal.lost+d.removal.term.delayed_only ||
        d.removal.term.lost>d.removal.term.with_task || d.removal.term.with_task>d.removal.n ||
        prios.reduce((total,k)=>total+d.priorities[k],0)!==d.people.length) {
      throw new Error('Incomplete comparison');
    }
    const ids = new Set();
    const validWindow=x=>Number.isSafeInteger(x.start)&&Number.isSafeInteger(x.end)&&x.start<x.end;
    const isAge=n=>n===null || count(n);
    const validLogin=x=>['stale','gap','recent','new'].includes(x.state) &&
        count(x.coverage) && count(x.days) && isAge(x.age);
    const {company: {roles,duties,regions}} = source;
    if (!d.policy_atoms.every(cell=>Array.isArray(cell) && cell.length===3 &&
        source.company.actions[cell[0]] && typeof cell[1]==='string' && regions[cell[2]]) ||
        new Set(d.policy_atoms.map(a=>JSON.stringify(a))).size!==d.policy_atoms.length) {
      throw new Error('Unknown policy item');
    }
    const validSpan=(s,g)=>Number.isSafeInteger(s.start) && Number.isSafeInteger(s.end) &&
      s.start>=0 && s.end>s.start && s.end<=g.end && Array.isArray(s.items) && s.items.length &&
      s.items.every(i=>count(i) && i<d.policy_atoms.length);
    for (const r of d.people) {
      if (!/^S\d+$/.test(r.id) || ids.has(r.id) || !prios.includes(r.priority) ||
          !d.labels.jobs[r.job] || !d.labels.departments[r.dept] || !regions[r.region] ||
          !Object.hasOwn(stateNames,r.status) || !Array.isArray(r.flags) || !r.flags.every(k=>flags.includes(k)) ||
          !Array.isArray(r.login_systems) || !r.login_systems.every(validLogin) ||
          !count(r.login_30d) || !isAge(r.login_days) || !isAge(r.success_days) ||
          !Array.isArray(r.posts) || !r.posts.every(p=>validWindow(p) && Object.hasOwn(duties,p.duty) && Object.hasOwn(kinds,p.kind)) ||
          !['goal_sod','task_sod'].every(k=>!r[k] || (Array.isArray(r[k]) && r[k].every(x=>regions[x]))) ||
          !Array.isArray(r.grants) || !r.grants.every(g=>validWindow(g) && count(g.source) &&
            Object.hasOwn(roles,g.role) && Object.hasOwn(viaNames,g.via) &&
            (r.flags.includes('unknown')?g.impact===null:Array.isArray(g.impact) && g.impact.every(s=>validSpan(s,g))) &&
            (g.scope==='all'||Object.hasOwn(regions,g.scope)))) {
        throw new Error('Unknown row reference');
      }
      ids.add(r.id);
    }
    return d;
  }

  function mount(root,d,source) {
    const {roles,duties,actions,regions} = source.company;
    const {departments,jobs,priorities,flags: names} = d.labels;
    const fields = new Map(source.catalog.fields.map(f=>[f.id,f.title]));
    const systems = new Map(source.catalog.systems.map(s=>[s.id,s.title]));
    const policyKeys=d.policy_atoms.map(cell=>JSON.stringify(cell));
    const delayed=g=>g.lost===0 && g.impact?.length>0;
    const action = id => h(actions[id]?.title||id);
    const role = id => h(roles[id]?.title||id);
    const region = id => id==='all'?'全公司四区':h(regions[id]);
    const num = n => count(n)?fmt(n):'待核';
    const onDuty = p => p.start<=0 && (p.end===null || p.end>0);
    const date = n => n===null?'未设置':new Date(Date.parse(d.as_of+'T00:00:00Z')+n*86400000).toISOString().slice(0,10);
    const period = a => `${date(a.start)} 生效 · ${a.end===null?'未设结束日':date(a.end)+' 起失效'}`;
    const priority = k => `<span class="gb-level" data-level="${k}">${k==='none'?'—':k}</span>`;
    const states={recent:'最近有登录',stale:'满 90 天未登录',gap:'登录日志不足',new:'授权不足 90 天'};
    const idleStates={used:'近期使用',idle:'存在闲置',unknown:'尚无法判定',none:'没有有效授权'};
    const periods=Object.fromEntries([30,60,90,180,365].map(n=>[n,`满 ${n} 天未登录`]));
    const activeFilters=()=>Object.fromEntries(all('[data-filter]').map(el=>[el.dataset.filter,el.value.trim()]));
    const matchesSystem=(l,f)=>(!f.system || f.system===l.system) &&
      (!f.days || (l.days>=Number(f.days) && l.coverage>=Number(f.days) && (l.age===null || l.age>=Number(f.days)))) &&
      (!f.loginState || f.loginState===l.state);
    const inspectLogin=f=>!!(f.system||f.days||f.loginState||f.actionState);
    const byId = new Map(d.people.map(r=>[r.id,r]));
    const sampleIds={...d.examples, mixed:d.people.find(r=>!r.flags.includes('unknown') &&
      r.grants.some(g=>g.remaining && g.lost))?.id};
    const people = d.people.slice().sort((a,b)=>prios.indexOf(a.priority)-prios.indexOf(b.priority) || a.id.localeCompare(b.id));
    const text = new Map(people.map(r => [r.id, [
      r.id, r.status, stateNames[r.status], departments[r.dept],jobs[r.job],regions[r.region],
      ...r.posts.flatMap(p=>[departments[p.dept],jobs[p.job],duties[p.duty].title]),
      ...r.grants.flatMap(g=>[roles[g.role].title,...roles[g.role].effective.map(id=>actions[id].title)])
    ].join(' ').toLowerCase()]));
    const find = q=>root.querySelector(q);
    const all = q=>Array.from(root.querySelectorAll(q));
    const scroll = element=>{
      element.focus({preventScroll:true});
      element.scrollIntoView({block:'start'});
    };
    const filter = (name,label,optionsMap) => `<select aria-label="${label}" data-filter="${name}"><option value="">${label}</option>${options(optionsMap)}</select>`;
    const flagsMenu = Object.fromEntries(flags.map(k=>[k,`${names[k]} · ${fmt(d.flags[k])}`]));
    const incoming=location.hash.match(/^#batch\/([^/]+)$/)?.[1];
    let activePriority='', page=1, selection=null, filtered=[], lens='evidence', grantIndex=0;
    root.innerHTML=`
      <div class="g-page-top">
        <div><h1>批量盘点</h1><p>${fmt(d.totals.people)} 人独立合成样本 · ${fmt(d.totals.active_grants)} 条有效授权来源 · 只读模拟</p></div>
        <button type="button" class="g-btn" data-gb="study">${icon('chart')}筛查对照与方法</button>
      </div>
      <div class="gb-stats" role="group" aria-label="按最高复核优先级筛选">
        ${['',...prios].map(k=>{
          const n=k?d.priorities[k]:d.people.length;
          return `<button type="button" data-priority="${k}" aria-pressed="${!k}">
            <span>${k?priority(k):icon('group')}${k?h(priorities[k]):'全部人员'}</span>
            <b>${fmt(n)}</b><small>${k?pct(n,d.people.length):'人'}</small>
            <em aria-hidden="true"><i style="width:${100*n/d.people.length}%"></i></em>
          </button>`;
        }).join('')}
      </div>
      <div class="gb-shortcuts" role="group" aria-label="查看典型人员">
        <b>典型案例</b>${Object.entries(examples).filter(([k])=>byId.has(sampleIds[k])).map(([k,t])=>
          `<button type="button" data-example="${k}" aria-pressed="false">${t}</button>`).join('')}
      </div>
      <p class="gb-invalid" role="status" hidden>未找到该合成编号，已显示全部人员。</p>
      <div class="gb-desk">
        <section class="gb-card gb-list" aria-labelledby="gb-queue-title">
          <div class="gb-list-head"><h2 id="gb-queue-title" tabindex="-1">复核名单</h2>
            <span role="status" class="gb-result"></span>
            <button type="button" data-gb="clear">清空筛选</button>
          </div>
          <div class="gb-filters">
            <label class="gb-search">${icon('search')}<input type="search" data-filter="q" maxlength="70" autocomplete="off" spellcheck="false" aria-label="搜索模拟编号、岗位、角色或操作" placeholder="编号、岗位、角色或操作"></label>
            ${filter('dept','全部主部门',departments)}
            ${filter('flag','全部线索',flagsMenu)}
            <button type="button" data-gb="more" aria-expanded="false" aria-controls="gb-more">${icon('tune')}<span>更多</span></button>
          </div>
          <div class="gb-system-filter">
            <span>系统登录</span>
            ${filter('system','所有已授权系统',Object.fromEntries(systems))}
            ${filter('days','未登录天数不限',periods)}
          </div>
          <p class="gb-system-hint" hidden></p>
          <div id="gb-more" hidden>
            ${filter('job','全部主岗位',jobs)}
            ${filter('region','主岗区域',regions)}
            ${filter('status','人员状态',stateNames)}
            ${filter('source','授权来源',{...viaNames,both:'直授和组并存',none:'无有效来源'})}
            ${filter('loginState','系统登录状态',states)}
            ${filter('actionState','人员操作状态',idleStates)}
            ${filter('post','有效岗位数',{multi:'多个在岗任务',one:'单一在岗任务',zero:'无在岗任务'})}
            ${filter('plan','任务期试算',{duration:'撤后延迟缺口',goal:'补齐将冲突',task:'排班本身互斥'})}
          </div>
          <div class="gb-headrow" aria-hidden="true"><span>人员 / 主岗</span><span>复核线索</span><span>来源</span><span></span></div>
          <div class="gb-persons" role="group" aria-label="选择模拟人员"></div>
          <div class="gb-pager"></div>
        </section>
        <section class="gb-card gb-right" aria-label="当前人员的复核详情"></section>
      </div>
      <section class="gb-card gb-study" aria-labelledby="gb-methods" hidden></section>
      <p class="gb-footnote">${h(d.as_of)} 快照 · 每人只按最高优先级计一次，线索可重叠。编号仅在本批样本中有效。筛选和试算在本页完成，不写入授权系统。</p>`;


    const note = (title,body)=>`<div class="gb-note"><b>${title}</b><p>${body}</p></div>`;
    function flagText(row, key) {
      const a=row.idle;
      switch (key) {
        case 'left': return '岗位已结束，仍保留 '+fmt(row.grants.length)+' 条有效来源。先核离职时间，逐一检查直授、组和活跃会话。';
        case 'sod': return '在'+(row.sod||[]).map(region).join('、')+'同时持有付款经办与复核。请业务负责人拆分职责，并独立复测。';
        case 'observed': return '近期存在超出批准范围的成功操作。调取相应工单、例外授权与交付记录，不据此认定违规。';
        case 'outside': return '按今日有效岗位合并后，仍有 '+num(row.outside)+' 项不在批准范围。先查临时代班和审批，再试算收窄方案。';
        case 'unknown': return '有来源的字段或保护方式尚未核实。先让数据负责人补齐目录，暂停自动化结论。';
        case 'missing': return '当前缺少 '+num(row.missing)+' 项必需权限。先确认任务和负责人，避免直接复制别人的角色。';
        case 'expiring': return '有 '+num(row.expiring)+' 项权限可能早于任务结束而失效。逐项核实业务期限与替代来源。';
        case 'overhang': return '代班结束后仍可能有 '+num(row.overhang)+' 项超出主岗范围。安排到期复核，保留主岗所需。';
        case 'gap': return '以下系统的操作记录覆盖不足，不能据此判闲置。先补齐'+(row.gaps||[]).map(k=>h(systems.get(k)||k)).join('、')+'日志。';
        case 'idle': return a?`${region(a.region)} · ${action(a.action)}，连续授权期内最近成功操作 · ${age(a.age)}。已达 ${fmt(a.threshold)} 天阈值，先查业务周期和排班。`:'按具体操作核实授权时长与使用情况，先查低频业务和排班。';
        case 'duplicate': return '存在重叠来源。先试算去掉一条后哪些能力仍能使用，再核另一条的期限与组内影响。';
        default: return '先核实相应授权来源和当日岗位。';
      }
    }
    function activity(row) {
      const f=activeFilters();
      const rows=row.login_systems.map(l=>{
        const match=(f.system||f.days||f.loginState)&&matchesSystem(l,f);
        return `<div class="gb-account ${match?'gb-checked':''}">
          <div><b>${h(systems.get(l.system)||l.system)}</b><span data-state="${l.state}">${h(states[l.state])}</span></div>
          <p>最近登录　<b>${age(l.age)}</b></p>
          <small>有效授权连续 ${fmt(l.days)} 天 · 日志覆盖 ${fmt(l.coverage)} 天</small>
        </div>`;
      }).join('');
      const annual=row.posts.some(p=>onDuty(p)&&duties[p.duty].cycle===365);
      return `<p>最近登录　<b>${age(row.login_days)}</b>。近 30 天中有 <b>${row.login_30d} 天</b>登录过系统。</p>
        <h3>按系统核对 · 固定 90 天</h3>
        ${rows||'<p>当天没有已授权系统。</p>'}
        <p class="gb-lit">把同一系统各条连续的授权期合并。连续授权和登录日志都满 90 天，且未见近 90 天登录，才标记“满 90 天未登录”。名单上的自选天数不改变这里的固定口径。</p>
        <h3>再看操作 · ${h(idleStates[row.action_idle])}</h3>
        <p>${annual?'本区年结备岗所需操作按 365 天复核。低频登录可能符合排班。':'一般按动作和区域分别核对近 90 天的成功记录。登录不能证明操作成功。'}</p>
        ${row.idle?note('闲置示例',flagText(row,'idle')):''}
        ${row.gaps?note('操作日志缺口',flagText(row,'gap')):''}
        <p class="gb-lit">未见记录可能受采集范围限制。连续授权时间不足或日志缺失时，先补证再复核。</p>`;
    }
    function detailBody(row) {
      if (lens==='remove') return removal(row);
      if (lens==='path') return pathView(row);
      if (lens==='activity') return activity(row);
      return evidence(row);
    }
    function preflight(row) {
      const caution=(title,text)=>`<div class="gb-preflight"><b>${title}</b><p>${text}</p></div>`;
      if (row.task_sod) return caution('排班要求互斥',
        row.task_sod.map(region).join('、')+'的在岗任务同时要求付款发起和复核。先拆分排班，再核对授权。');
      if (row.goal_sod) {
        const lines=row.goal_sod.map(r=>{
          const maker=row.grants.some(g=>(g.scope==='all'||g.scope===r) && roles[g.role].effective.includes('pay_submit'));
          return `${region(r)}已有${maker?'付款发起':'付款复核'}权限，若补上${maker?'复核':'发起'}权限，将同时具备两项能力。`;
        });
        return caution('直接补齐会产生职责冲突',lines.join('')+'请先分配给不同人员。这项预检不计入当日冲突。');
      }
      return '';
    }
    function evidence(row) {
      const e=row.evidence;
      const focus=e?`<div class="gb-fact">
        <div><strong>超出上限的一项</strong><small>${e.age===null?'未见符合条件的成功操作':'最近成功 · '+age(e.age)}</small></div>
        <b>${action(e.action)}<i>×</i>${h(fields.get(e.field)||e.field)}<i>×</i>${region(e.region)}</b>
        <code>${h(e.field)}</code>
        <p>取连续授权期内、最近岗位变动以来且不足 90 天的同区域操作记录。字段来自能力目录，不能证明具体字段已对外交付。</p>
      </div>`:'';
      const peers=row.peer_role&&row.peer_n?
        `同一主部门、主岗位的其他 ${fmt(row.peer_n)} 人中，${fmt(row.peer_votes)} 人持有「${role(row.peer_role)}」，为最常见角色。频率只能提供背景。`:
        '同岗样本不足或没有可比较的角色，不据此判断。';
      const order=flags.filter(k=>row.flags.includes(k));
      return `${preflight(row)}${focus}
        <div class="gb-usage">
          ${tally('最近登录',age(row.login_days))}
          ${tally('最近成功操作',age(row.success_days))}
          ${tally('拒绝记录',num(row.denied)+' 次')}
        </div>
        ${count(row.login_30d)?`<p class="gb-lit">近 30 天中有 ${row.login_30d} 天登录过系统。登录不能说明每项操作都在使用。</p>`:''}
        <h3>复核建议</h3>
        ${order.length?order.map(k=>note(h(names[k]),flagText(row,k))).join(''):note('未触发本轮筛查','保持周期复核。当前样本没有触发条件，不能据此证明所有访问都合规。')}
        <div class="gb-context">${icon('group')}<p>${peers}</p></div>`;
    }
    function pathView(row) {
      const posts=row.posts.map(p=>{
        const duty=duties[p.duty];
        const label=onDuty(p)?kinds[p.kind]:kinds[p.kind]+' · 已结束';
        return `<div class="gb-post ${onDuty(p)?'':'gb-closed'}">
          <span>${h(label)}</span><b>${h(departments[p.dept])} · ${h(jobs[p.job])}</b>
          <p>${h(duty.title)} · ${region(duty.nationwide?'all':p.region)}</p>
          <small>${period(p)}</small>
          ${onDuty(p)?`<p>必需　${duty.needs.map(action).join('、')||'无'}</p>
            ${duty.optional.length?`<p>可选　${duty.optional.map(action).join('、')}</p>`:''}
            <small>使用观察阈值 ${fmt(duty.cycle)} 天</small>`:'<small>不再提供今日批准范围</small>'}
        </div>`;
      }).join('');
      const grants=row.grants.map((g,i)=>{
        const r=roles[g.role];
        return `<details class="gb-source" ${i===0?'open':''}>
          <summary>G${g.source}　${role(g.role)} · ${region(g.scope)} <small>${viaNames[g.via]}</small></summary>
          <p>${period(g)}</p>
          ${r.paths.map(path=>`<div>${path.via.map(role).join(' → ')} → <b>${action(path.action)}</b></div>`).join('')}
          <button type="button" data-remove="${i}">试算移除此来源 ${icon('next')}</button>
        </details>`;
      }).join('');
      return `${preflight(row)}<h3>岗位有效期</h3>${posts}
        <h3>当前来源 · ${row.grants.length} 条</h3>${grants||'<p>没有当前生效的授权来源。</p>'}`;
    }

    // Build one entry per action, field and region. Keep path multiplicity out of the unit.
    function effects(row,index) {
      const current=new Map(), other=new Map(), needs=new Map();
      row.grants.forEach((g,i)=>{
        for (const id of roles[g.role].effective) for (const field of actions[id].fields) {
          for (const zone of (g.scope==='all'?Object.keys(regions):[g.scope])) {
            const key=JSON.stringify([id,field,zone]);
            if (i===index) current.set(key,{id,field,zone});
            else other.set(key,Math.max(other.get(key)||0,g.end));
          }
        }
      });
      // Required fields come from the independently approved policy, not the live projection.
      for (const p of row.posts.filter(onDuty)) {
        const duty=duties[p.duty];
        d.policy_atoms.forEach(([a,,r],i)=>{
          if (duty.needs.includes(a) && (duty.nationwide||p.region===r)) {
            needs.set(policyKeys[i],Math.max(needs.get(policyKeys[i])||0,p.end));
          }
        });
      }
      const grant=row.grants[index], pending=new Map();
      for (const s of grant.impact||[]) for (const i of s.items) {
        if (pending.has(policyKeys[i])) return null;
        pending.set(policyKeys[i],s);
      }
      const result={remaining:[],lost:[],other:[]};
      for (const [key,entry] of current) {
        const bucket=other.has(key)?'remaining':needs.has(key)?'lost':'other';
        result[bucket].push(entry);
        const start=other.get(key)||0,end=Math.min(grant.end,needs.get(key)||0);
        if (grant.impact && start<end) {
          const s=pending.get(key);
          if (s?.start!==start || s?.end!==end) return null;
          pending.delete(key);
        }
      }
      return pending.size?null:result;
    }
    function taskImpact(row,grant) {
      const horizon=Math.max(0,...row.posts.filter(onDuty).map(p=>p.end));
      if (!horizon) return note('当前没有在岗任务','不向离职后推算任务需求。仍需核实残留授权和活跃会话。');
      const windows=grant.impact;
      const old=row.missing || row.expiring ?
        `原计划已缺 ${row.missing} 项，另有 ${row.expiring} 项将提前到期。这里只算移除新增的影响。`:
        '对比同一天撤前与撤后的必需项，不重复计算原有缺口。';
      if (!windows.length) return note('本次移除未新增任务缺口',
        `按已登记岗位核对至 ${date(horizon)} 前。${old}`);
      const first=Math.min(...windows.map(w=>w.start));
      const days=new Set(), segment=w=>`<i style="left:${pct(w.start,horizon)};width:${pct(w.end-w.start,horizon)}"></i>`;
      const blocks=windows.map(w=>{
        for(let i=w.start;i<w.end;i++) days.add(i);
        const grouped=new Map(), ending=new Set();
        for(const item of w.items) {
          const [a,f,r]=d.policy_atoms[item];
          const label=region(r)+' · '+action(a);
          if(!grouped.has(label)) grouped.set(label,[]);
          grouped.get(label).push(h(fields.get(f)||f));
          if(w.start>0) {
            for (const g of row.grants) if (g.end===w.start && (g.scope==='all'||g.scope===r) &&
                roles[g.role].effective.includes(a)) ending.add('G'+g.source+' '+viaNames[g.via]);
          }
        }
        return `<div class="gb-span">
          <b>${date(w.start)} 至 ${date(w.end)} 前 <span>· ${w.end-w.start} 天</span></b>
          ${ending.size?`<p>${[...ending].join('、')}在该段首日失效。</p>`:''}
          ${Array.from(grouped,([label,items])=>`<p>${label} · ${items.length} 项<br>${items.join('、')}</p>`).join('')}
        </div>`;
      });
      const lost=windows.reduce((n,s)=>n+s.items.length,0);
      return `<section class="gb-impact">
        <h3>${first?'当日无新增损失，后续有缺口':'当日即出现新缺口'}</h3>
        <p>首次新增缺口 <b>${date(first)}</b> · 涉及 ${lost} 项必需权限，共影响 ${days.size} 天。</p>
        <div class="gb-timeline" aria-hidden="true">${windows.map(segment).join('')}</div>
        <div class="gb-dates"><span>${date(0)}</span><span>${date(horizon)} 前</span></div>
        ${blocks.join('')}
        <p class="gb-lit">${old}${windows.length>1?'重叠日期只计一天。':''}</p>
      </section>`;
    }
    function removal(row) {
      if (!row.grants.length) return note('没有有效来源','当前没有可选授权。缺少必需权限时请先向业务负责人核实。');
      const g=row.grants[grantIndex];
      const options=row.grants.map((item,i)=>`<option value="${i}" ${i===grantIndex?'selected':''}>G${item.source} · ${role(item.role)} · ${viaNames[item.via]} · ${region(item.scope)}</option>`).join('');
      const label=`<label class="gb-select-source">假设只移除这一条来源<select data-grant>${options}</select></label>
        <p class="gb-lit">${period(g)}。保留此人的其他全部有效来源。</p>`;
      const results=effects(row,grantIndex);
      if (!results || results.remaining.length!==g.remaining || results.lost.length!==g.lost) {
        return label+note('目录与试算快照不一致','暂不显示移除影响。请确认人员快照和角色目录来自同一次构建。');
      }
      const amount=Object.fromEntries(Object.entries(results).map(([k,v])=>[k,v.length]));
      const incomplete=row.flags.includes('unknown');
      const total=amount.remaining+amount.lost+amount.other;
      const labels={remaining:'其他路径仍可达',lost:'当日失去的必需项',other:'当日失去的其他项'};
      const names=Object.keys(labels);
      const details=names.filter(k=>amount[k]).map(k=>{
        const groups=new Map();
        for (const e of results[k]) {
          const title=region(e.zone)+' · '+action(e.id);
          if (!groups.has(title)) groups.set(title,[]);
          groups.get(title).push(h(fields.get(e.field)||e.field));
        }
        return `<details class="gb-source"><summary>${labels[k]} · ${amount[k]} 项</summary>
          ${Array.from(groups,([title,list])=>`<p><b>${title}</b><br>${list.join('、')}</p>`).join('')}</details>`;
      }).join('');
      const next=incomplete?'只能核对已登记字段，存在未核实的来源。本次不作移除判断，也未计入移除对照。':
        delayed(g)?'其他来源的期限更短。请先确认替代路径覆盖整个任务期，再考虑移除。':
        amount.lost && amount.remaining?'只撤此来源既留有其他路径，又会失去必需项。先核对下方两份清单，补齐业务所需，再逐条复测。':
        amount.lost?'先补齐会丢失的必需能力，并核对新来源的有效期，再考虑收窄。':
        amount.remaining?'移除一条仍有其他路径。若目标是彻底收回，需要继续核对剩余来源。':
        '按今日岗位未发现必需项丢失。仍须确认未来排班、例外审批与同组影响。';
      return label+`<div class="gb-sim">
        <h3>当日 ${total} 项 · 超上限 ${num(g.outside)} 项</h3>
        <div class="gb-bar" aria-hidden="true">${names.map(k=>`<i data-part="${k}" style="flex:${amount[k]}"></i>`).join('')}</div>
        ${names.map(k=>`<div class="gb-key"><i data-part="${k}"></i>${labels[k]}<b>${amount[k]} 项</b></div>`).join('')}
      </div>
      ${incomplete?'':taskImpact(row,g)}
      ${note(incomplete?'目录不完整':'模拟结果 · 未执行回收',next)}
      <p class="gb-lit">超上限与移除影响是两个维度，可能重叠。以下只展开所选来源中的项目。</p>
      ${details}`;
    }

    function showDetail() {
      const box=find('.gb-right'),r=selection;
      // A previously linked person must not survive in the address after selection changes.
      if (incoming && location.hash==='#batch/'+incoming && r?.id!==incoming && byId.has(incoming)) {
        try { history.replaceState(history.state,'','#batch'); } catch { /* Offline history can be read-only. */ }
      }
      if (!r) {
        box.innerHTML=`<div class="gb-placeholder">${icon('file')}<h3>尚未选择人员</h3><p>调整筛选条件后查看岗位、授权和操作证据。</p></div>`;
        return;
      }
      const pageTabs={evidence:'复核依据',activity:'登录与操作',path:'岗位与授权',remove:'回收试算'};
      box.innerHTML=`<div class="gb-profile">
        <div class="gb-name"><h2 tabindex="-1">${h(r.id)}</h2>${priority(r.priority)}
           <span>${h(stateNames[r.status])}</span>
           <a href="#batch/${h(r.id)}" aria-label="定位模拟员工 ${h(r.id)}" title="打开此人专属链接">${icon('open')}</a>
           <button type="button" data-gb="return">${icon('back')}返回名单</button>
        </div>
        <p>${h(departments[r.dept])}　·　${h(jobs[r.job])}　·　${region(r.region)}</p>
        <a href="#joint/${h(r.id)}" class="gb-joint">组合试撤 · 查看整个任务期 ${icon('next')}</a>
        <div class="gb-summary">
          ${tally('有效来源',fmt(r.grants.length)+' 条')}
          ${tally('上限外',num(r.outside)+' 项')}
          ${tally('任务缺口',num(r.missing)+' 项')}
        </div>
        ${r.flags.includes('unknown')?`<p class="gb-alert">仅按已登记字段统计，目录不全，先补证。</p>`:''}
      </div>
      <div class="gb-lenses" role="group" aria-label="切换人员详情">${Object.entries(pageTabs).map(([k,t])=>
        `<button type="button" data-lens="${k}" aria-pressed="${lens===k}">${t}</button>`).join('')}</div>
      <div class="gb-reading">${detailBody(r)}</div>`;
    }

    function paint() {
      const offset=(page-1)*pageSize;
      const visible=filtered.slice(offset,offset+pageSize);
      const total=Math.ceil(filtered.length/pageSize);
      const area=find('.gb-persons');
      find('.gb-result').textContent=fmt(filtered.length)+' 人';
      area.innerHTML=visible.length?visible.map(r=>{
        const main=r.flags[0];
        const additional=r.flags.length-1;
        return `<button type="button" class="gb-item" data-person="${h(r.id)}" aria-pressed="${selection===r}">
          <span class="gb-user"><span>${priority(r.priority)}<b>${h(r.id)}</b></span><small>${h(jobs[r.job])} · ${region(r.region)}</small></span>
          <span class="gb-signal">
            <span>${main?h(names[main]):'未触发'}${additional>0?`<em>另 ${additional} 项</em>`:''}</span>
            <small>${h(departments[r.dept])} · ${stateNames[r.status]}</small>
          </span>
          <span class="gb-num">${r.grants.length}<small> 条来源</small></span>
          ${icon('next')}</button>`;
      }).join(''):`<div class="gb-placeholder">${icon('search')}<h3>没有匹配的人员</h3>
        <p>可换个岗位关键词，或清空当前筛选。</p><button type="button" class="g-btn" data-gb="clear">恢复全部人员</button></div>`;
      find('.gb-pager').innerHTML=visible.length?`<span>第 ${fmt(offset+1)}–${fmt(offset+visible.length)} 人</span>
          <button type="button" data-page-step="-1" aria-label="上一页" ${page===1?'disabled':''}>${icon('prev')}</button>
          <label><input aria-label="页码，回车跳转" inputmode="numeric" type="number" min="1" max="${total}" value="${page}"> / ${fmt(total)} 页</label>
          <button type="button" data-page-step="1" aria-label="下一页" ${page===total?'disabled':''}>${icon('next')}</button>`:'';
      all('[data-priority]').forEach(b=>b.setAttribute('aria-pressed',String(activePriority===b.dataset.priority)));
      all('[data-example]').forEach(b=>b.setAttribute('aria-pressed',String(sampleIds[b.dataset.example]===selection?.id)));
      showDetail();
    }

    function refresh(id) {
      const valid=id&&byId.get(id);
      const f=activeFilters();
      const terms=f.q.toLowerCase().split(/\s+/).filter(Boolean);
      filtered=people.filter(r=>
        (!activePriority || r.priority===activePriority) &&
        (!f.dept || r.dept===f.dept) && (!f.job || r.job===f.job) && (!f.status || r.status===f.status) &&
        (!f.region || r.region===f.region) && (!f.flag || r.flags.includes(f.flag)) &&
        (!f.source || (f.source==='none'?!r.grants.length:f.source==='both'?
          ['group','direct'].every(v=>r.grants.some(g=>g.via===v)):r.grants.some(g=>g.via===f.source))) &&
        (!f.actionState || f.actionState===r.action_idle) &&
        (!(f.system||f.days||f.loginState) || r.login_systems.some(l=>matchesSystem(l,f))) &&
        (!f.post || f.post===['zero','one','multi'][Math.min(2,r.posts.filter(onDuty).length)]) &&
        (!f.plan || (f.plan==='duration'?r.grants.some(delayed):f.plan==='goal'?r.goal_sod:r.task_sod)) &&
        terms.every(term=>text.get(r.id).includes(term))
      );
      page=valid?Math.floor(filtered.indexOf(valid)/pageSize)+1:1;
      selection=valid || filtered[0];
      const example=Object.keys(examples).find(k=>sampleIds[k]===id);
      if (selection) chooseLens(selection,example);
      const hint=find('.gb-system-hint');
      hint.hidden=!(f.system||f.days||f.loginState);
      hint.textContent=f.days?'同一系统须连续持有权限且登录日志收齐至少 '+f.days+' 天，期间未见登录才列入。这里只筛名单，不改变 90 天对照。':'只查当前持有授权的系统。按系统的状态分类固定使用 90 天观察窗。';
      const n=all('#gb-more [data-filter]').filter(el=>el.value).length;
      find('[data-gb="more"] span').textContent=n?'更多 '+n:'更多';
      find('.gb-invalid').hidden=!(id&&!valid);
      paint();
    }
    function clear(id) {
      all('[data-filter]').forEach(el=>el.value='');
      activePriority='';
      refresh(id);
    }
    function compact() {return root.clientWidth<960;}
    function jumpToDetail() {
      if (compact()) scroll(find('.gb-name h2'));
      else if (find('.gb-right').getBoundingClientRect().top < -20) {
        find('.gb-right').scrollIntoView({block:'start'});
      }
    }
    function turnTo(n) {
      if (!Number.isInteger(n) || n<1 || n>Math.ceil(filtered.length/pageSize)) {
        find('.gb-pager input').value=page;
        return;
      }
      if (page===n) return;
      page=n;
      selection=filtered[(n-1)*pageSize];
      chooseLens(selection);
      paint();
      scroll(find('.gb-list h2'));
    }
    function chooseLens(row,example) {
      const f=activeFilters();
      grantIndex=0;
      lens=inspectLogin(f) || ['seasonal','frequent'].includes(example)?'activity':
        ['multi','moved'].includes(example)?'path':'evidence';
      if (f.plan==='duration' || example==='duration') {
        lens='remove';grantIndex=row.grants.findIndex(delayed);
      } else if (['mixed','group'].includes(example)) {
        lens='remove';
        grantIndex=row.grants.findIndex(g=>g.remaining && (example==='mixed'?g.lost:g.via==='group'));
      }
    }
    function switchLens(value) {
      lens=value;
      const body=find('.gb-reading');
      body.innerHTML=detailBody(selection);
      all('[data-lens]').forEach(el=>el.setAttribute('aria-pressed',String(el.dataset.lens===lens)));
    }

    function study() {
      const {evaluation:e,removal:m,totals:t}=d;
      const methods={
        login:['按登录筛查','所有系统均无登录记录，或最近一次距今至少 90 天。低频岗位可能被列入，常登录的超配人员可能漏掉。'],
        system_login:['按系统登录筛查','任一当前有权系统，登录日志和连续授权都满 90 天，且近 90 天没有登录，即列入。'],
        action_idle:['按操作闲置筛查','任一操作在对应区域满足完整观察期且无近期成功记录，即列入。年结备岗本区必需操作用 365 天，其他用 90 天。'],
        peer:['按同岗筛查','排除本人后，同一主部门、主岗位按人给角色计票。任一来源与众数角色不同即列入。忽略区域、短期代班与角色叠加。'],
        boundary:['按批准范围筛查','合并当日有效职责与授权，发现上限外项目或同区职责冲突即列入。它和独立核对依据同一套合成规则。']
      };
      const rows=Object.entries(methods).map(([key,[name,detail]])=>{
        const r=e.methods[key],pending=e.unresolved[key];
        return `<div class="gb-method"><h3>${name}</h3>
          <div class="gb-method-bar" aria-hidden="true"><i style="width:${pct(r.tp,e.positive)}"></i></div>
          <b>发现 ${fmt(r.tp)} / ${fmt(e.positive)} 人</b>　${pct(r.tp,e.positive)}
          <div class="gb-summary">${tally('误列',fmt(r.fp))}${tally('漏列',fmt(r.fn))}${tally('正确排除',fmt(r.tn))}</div>
          <p>${detail}</p>
          ${pending?`<small>未标记中，${fmt(pending.n)} 人因日志或授权时长不足无法确定，其中 ${fmt(pending.positive)} 人符合对照目标。</small>`:''}</div>`;
      }).join('');
      const parts=[
        ['仍可达且损失必需项',m.both],
        ['仅有可达残余',m.remaining-m.both],
        ['仅有必需项损失',m.lost-m.both],
        ['两种情况都没有',m.n-m.remaining-m.lost+m.both]
      ];
      return `<div class="gb-list-head"><h2 id="gb-methods" tabindex="-1">筛查对照与方法</h2>
        <button type="button" data-gb="close-study">${icon('back')}返回名单</button></div>
        <div class="gb-method-body">
          <h3>按人比较 · 谁超出当日批准范围，或存在同区职责冲突？</h3>
          <p>从 ${fmt(t.people)} 人中排除离职 ${fmt(e.reasons.left)} 人、无有效来源 ${fmt(e.reasons.no_grant)} 人、目录不全 ${fmt(e.reasons.unknown)} 人。五种方法都用余下的 ${fmt(e.n)} 人比较，与名单筛选无关。未触发且证据不足的人员仍计入分母，按未标记处理。</p>
          <p>独立核对发现 ${fmt(e.positive)} 人满足目标，另有 ${fmt(e.negative)} 人不满足。柱长表示发现人数占目标总数的比例。误列指不满足目标却被选中，漏列指满足目标却没被选中。</p>
          <div class="gb-method-grid">${rows}
            <div class="gb-method gb-alt"><h3>若只看主岗呢？</h3>
              <p>对照范围内，${fmt(e.primary_only.multi)} 人有当前代班任务。忽略代班职责，会把 ${fmt(e.primary_only.false_positives)} 名本来符合范围的人员额外列入。</p>
              <p>按岗位开始和结束日期核实当日职责。交接期间要复核旧岗权限，也要保留仍有效的代班能力。</p></div>
          </div>
          ${note('这与待复核人数有什么不同？',`全量名单中有 ${fmt(t.queued)} 人触发一条或多条线索，包括日志缺口、缺少必需权限、长期未使用等。这里只核对上述两类目标。各方法筛选目的不同，规则在合成数据上与独立实现一致，无法推断真实企业准确率。`)}
          <h3>补齐之前 · 会引入新的职责冲突吗？</h3>
          <p>同一批 ${fmt(e.n)} 人中，${fmt(e.preflight.goal_sod)} 人若保留原授权并补齐所有必需项，会新增同区付款发起与复核冲突。另按任务本身检查，有 ${fmt(e.preflight.task_sod)} 人的排班同时要求这两项能力。两项预检均不改变当日互斥人数。</p>
          <h3>当日试算 · 每次只撤掉一条来源</h3>
          <p>从 ${fmt(t.active_grants)} 条有效来源中排除目录不全人员的 ${fmt(m.unknown)} 条，对余下 ${fmt(m.n)} 条逐一模拟。${fmt(m.remaining)} 次仍能通过其他路径取得至少一项，${fmt(m.lost)} 次会失去至少一项当日必需权限。两组重合 ${fmt(m.both)} 次。</p>
          <div class="gb-outcomes">${parts.map(([label,n])=>tally(label,fmt(n)+' 次')).join('')}</div>
          <p>一次撤销也可能既不彻底又影响业务。按动作、字段、区域重新展开并与独立实现核对，单来源结果差异 ${fmt(m.mismatches)} 次。多次移除会改变剩余路径，不能把单次结果相加。</p>
          <h3>完整任务期 · 其他来源能撑到任务结束吗？</h3>
          <p>在相同的 ${fmt(m.n)} 次试算中，${fmt(m.term.with_task)} 次对应在岗任务，其余为离职残留。按每一天对比撤前与撤后，${fmt(m.term.lost)} 次会失去原本可用的必需权限，含 ${fmt(m.term.delayed_only)} 次当日无损、随后才出现缺口。</p>
          <p>当天已有损失的试算中，${fmt(m.term.mixed)} 次还会在后续失去其他必需项。逐日、逐字段独立核对，差异 ${fmt(m.term.mismatches)} 次。只按当前已登记的任务和授权截止日推算，不假设续期。</p>
          <p class="gb-lit">合成种子 ${h(d.seed)} · ${fmt(t.posts)} 条岗位记录 · ${fmt(t.grants)} 条授权记录 · ${fmt(t.events)} 条操作记录 · ${fmt(t.logins)} 条登录记录。人员与单人演示独立，仅复用业务目录。</p>
          <button type="button" class="g-btn" data-gb="close-study">${icon('back')}继续复核</button>
        </div>`;
    }

    const setStudy=open=>{
      const box=find('.gb-study');
      if (open && !box.childElementCount) box.innerHTML=study();
      box.hidden=!open;
      for (const selector of ['.gb-desk','.gb-shortcuts','.gb-stats','.gb-invalid']) {
        if (selector!=='.gb-invalid'||open) find(selector).hidden=open;
      }
      find('[data-gb="study"]').hidden=open;
      if (open) scroll(find('#gb-methods'));
      else scroll(find('[data-gb="study"]'));
    };
    root.addEventListener('input',e=>{
      if (e.target.matches('[data-filter="q"]')) refresh();
    });
    root.addEventListener('change',e=>{
      if (e.target.matches('select[data-filter]')) refresh();
      if (e.target.matches('[data-grant]')) {
        grantIndex=Number(e.target.value);
        switchLens('remove');
        find('[data-grant]').focus({preventScroll:true});
      }
      if (e.target.matches('.gb-pager input')) turnTo(Number(e.target.value));
    });
    root.addEventListener('keydown',e=>{
      if (e.key==='Enter' && e.target.matches('.gb-pager input')) {
        e.preventDefault();
        turnTo(Number(e.target.value));
      }
    });
    root.addEventListener('click',e=>{
      const b=e.target.closest('button');
      if (!b) return;
      const a=b.dataset;
      if (a.priority!==undefined) {
        activePriority=a.priority;
        refresh();
      } else if (a.example) {
        clear(sampleIds[a.example]);
        jumpToDetail();
      } else if (a.person) {
        selection=byId.get(a.person);
        chooseLens(selection);
        all('[data-person]').forEach(el=>el.setAttribute('aria-pressed',String(el===b)));
        all('[data-example]').forEach(el=>el.setAttribute('aria-pressed',String(sampleIds[el.dataset.example]===a.person)));
        showDetail();
        jumpToDetail();
      } else if (a.lens) {
        switchLens(a.lens);
      } else if (a.remove!==undefined) {
        grantIndex=Number(a.remove);
        switchLens('remove');
        scroll(find('[data-lens="remove"]'));
      } else if (a.pageStep) {
        turnTo(page+Number(a.pageStep));
      } else if (a.gb==='more') {
        const box=find('#gb-more');box.hidden=!box.hidden;
        b.setAttribute('aria-expanded',String(!box.hidden));
      } else if (a.gb==='clear') {
        clear();find('[data-filter="q"]').focus({preventScroll:true});
      } else if (a.gb==='return') {
        scroll(find('[data-person][aria-pressed="true"]'));
      } else if (a.gb==='study'||a.gb==='close-study') {
        setStudy(a.gb==='study');
      }
    });
    refresh(incoming);
    if (incoming && selection?.id===incoming && compact()) jumpToDetail();
  }

  window.renderGovernanceBatch = function (container) {
    const root=document.createElement('div');
    root.className='gb';
    container.replaceChildren(root);
    try {
      mount(root,requireData(window.GOVERNANCE_BATCH,window.GOVERNANCE),window.GOVERNANCE);
    } catch {
      root.innerHTML='<div class="gb-card gb-placeholder" role="alert"><h2>批量盘点快照不匹配</h2><p>请核对人员数据、角色目录及页面版本。没有执行任何变更。</p><a class="g-link" href="#inventory/unused">返回单人示例 →</a></div>';
    }
  };
})();
