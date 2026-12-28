// Read-only previews. Only synthetic employee and source identifiers go in the fragment.
(() => {
  'use strict';
  const text = value => String(value).replace(/[&<>"']/g, c =>
    ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const num = n => n.toLocaleString('zh-CN');
  const signs = {
    arrow: 'M5 12h14m-6-6 6 6-6 6',
    next: 'm9 6 6 6-6 6',
    back: 'M19 12H5m6 6-6-6 6-6',
    search: 'M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0ZM15.5 15.5 21 21',
    calendar:'M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2Zm2-3v6m10-6v6M3 10h18m-14 5h3',
    alert:'M12 8v5m0 3v.2M12 2.8a9.2 9.2 0 1 0 0 18.4 9.2 9.2 0 0 0 0-18.4Z',
    check:'m7.5 12 3 3 6-6M12 2.8a9.2 9.2 0 1 0 0 18.4 9.2 9.2 0 0 0 0-18.4Z',
    graph:'M5 19v-5m7 5V5m7 14v-9',
    reset:'M3 11a9 9 0 1 1 2.5 7M3 4v7h7',
    layers:'m3 8 9-5 9 5-9 5-9-5Zm0 4 9 5 9-5M3 16l9 5 9-5',
    download:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5'
  };
  const icon = key => `<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${signs[key]}"/></svg>`;
  const samples = {S02375:'备用授权到期',S00022:'重复授权',S02000:'撤销顺序',S00411:'保留可选项',S00014:'原有缺口',S00059:'职责冲突'};
  const fixtures = {delayed:'备用授权到期',duplicate:'重复授权',prior:'原有缺口',optional:'订单查询',retained:'保留看板',separate:'不同员工'};
  const methods = {
    preview:['先预审，后写入','两人都在事务外读到旧名单。只有写入使用可串行化事务。'],
    rc:['读已提交','各自先读取，再更新不同来源。第二人没有在写入前重新核对覆盖。'],
    rr:['可重复读','同一事务保留读到的快照。两人更新不同来源，写入仍可能都成功。'],
    serial:['可串行化','复核与写入处于同一事务。遇到 40001 时重做整个决定，发现新增必需缺口就暂缓。'],
    revision_today:['校验版本，只看当天','员工版本已变就重新检查，但只看快照日的权限，未覆盖后续任务期。'],
    revision_term:['校验版本，检查全期','员工版本已变就从新名单重算整个任务期。只有不增加必需缺口才继续。']
  };
  const strategies = {
    merge:'直接合并单撤结果', greedy:'按来源编号逐条复查', value_greedy:'优先撤净收益最高的一条',
    exposure_tie:'收益打平再看单条越界量', exact:'枚举组合，优先收窄', preserve_optional:'保留全部可选权限',
    conflicts_first:'先减少同区职责冲突'
  };
  const names = ids => ids.length ? ids.map(i => 'G'+i).join('、') : '不撤';
  const eq = (a,b) => a.length===b.length && a.every((v,i) => b[i]===v);
  const nav = (key,active,fragment,label) => `<a href="#joint/${fragment}" ${key===active?'aria-current="page"':''}>${label}</a>`;
  const cases = (active) => `<div class="jr-cases" aria-label="切换合成案例">${Object.entries(samples).map(([id,title]) =>
    `<a href="#joint/${id}" ${active===id?'aria-current="true"':''}>${title}</a>`).join('')}</div>`;
  const flag = (kind, label) => `<span class="jr-flag ${kind}">${label}</span>`;
  const route = hash => {
    if (location.hash !== hash) {
      try { history.replaceState(history.state,'',hash); } catch { /* file: remains usable */ }
    }
  };

  // verify_joint_web.py checks these FNV-1a stamps for accidental asset drift only.
  const commitStamp = 1122107375, transferStamp = 2612647271;
  function matches(value, expected) {
    const raw=JSON.stringify(value);
    let hash=2166136261;
    for (let i=0;i<raw.length;i++) hash=Math.imul(hash^raw.charCodeAt(i),16777619);
    return (hash>>>0)===expected;
  }

  // Recalculate both single previews and the joint loss on the affected employees only.
  function effects(pair, actors, reports) {
    let prior=0, lost=0, first=null, today=0, outside=0, optional=0;
    for (const sid of new Set(pair.map(p=>p[0]))) {
      const report=reports.get(sid);
      const remove=pair.filter(([id],i)=>id===sid && actors.includes('AB'[i]))
        .map(p=>p[1]).sort((a,b)=>a-b);
      const trial=report.trials.find(t=>eq(t.remove,remove));
      prior+=report.prior_item_days;
      lost+=trial.lost_item_days;
      for (const w of trial.impact) {
        first=Math.min(first??Infinity,w.start);
        if (w.start===0) today+=w.items.length;
      }
      outside+=report.outside_item_days-trial.outside_removed_item_days;
      optional+=trial.optional_lost_item_days;
    }
    return {prior,lost,first,today,outside,optional};
  }

  function checkSchedules(commit, inspect) {
    const reports=new Map(), schedules=new Map();
    const require=ok=>{ if (!ok) throw new Error('Schedule disagrees with roster'); };
    const totals=Object.fromEntries(Object.keys(methods).map(m=>
      [m,{schedules:0,gaps:0,lost:0,commits:0,restarts:0,holds:0}]));
    for (const key of Object.keys(fixtures)) {
      const pair=commit.pairs[key];
      for (const [sid] of pair) if (!reports.has(sid)) reports.set(sid,inspect(sid));
      const a=effects(pair,'A',reports), b=effects(pair,'B',reports), both=effects(pair,'AB',reports);
      const final={A:a,B:b,AB:both,BA:both};
      require(!a.lost && !b.lost);
      for (const [method,s] of Object.entries(totals)) for (const order of ['AB','BA']) {
        const t=commit.trials.find(row=>row.case===key && row.method===method && row.order===order);
        const today=method==='revision_today';
        require(t && eq(t.preview,today?[a.today,b.today]:[a.lost,b.lost]));
        if (method.startsWith('revision_')) {
          require(t.restart===(pair[0][0]===pair[1][0]?'stale':null));
        } else if (method==='serial') {
          // PostgreSQL can also restart a harmless pair. Replay the observed decision.
          require(t.restart==='40001' || (!both.lost && t.restart===null));
        } else require(t.restart===null);
        const check=t.restart ? (today?both.today:both.lost) : null;
        require(t.recheck===check && t.committed===(check?order[0]:order));
        const result=final[t.committed];
        require(t.lost===result.lost && t.prior===result.prior && t.first===result.first);
        schedules.set([key,method,order].join('/'),{...t,outside:result.outside,optional:result.optional});
        s.schedules++;
        s.gaps+=Number(result.lost>0);
        s.lost+=result.lost;
        s.commits+=t.committed.length;
        s.restarts+=Number(t.restart!==null);
        s.holds+=Number(!!check);
      }
    }
    require(schedules.size===commit.trials.length);
    for (const [method,s] of Object.entries(totals)) {
      require(Object.entries(s).every(([k,value])=>commit.summary[method][k]===value));
    }
    require(matches(commit,commitStamp));
    return schedules;
  }

  window.renderJointReview = (main, fragment) => {
    const batch = window.GOVERNANCE_BATCH, data = window.JOINT_REVIEW, commit = window.JOINT_COMMIT;
    const engine = window.JointReview, {company,catalog} = window.GOVERNANCE;
    const study = data.study;
    if (!engine || study.input_sha256!==batch.input_sha256 || commit.input_sha256!==batch.input_sha256 ||
        commit.schema!=='review-commit/1' || commit.trials.length!==72 || company.as_of!==study.as_of ||
        !matches(commit,commitStamp)) throw new Error('Snapshot mismatch');
    const raw = fragment || 'S02375';
    const view = raw==='study' ? 'study' : ['race','calendar'].includes(raw.split('~')[0]) ? raw.split('~')[0] : 'review';
    const root = document.createElement('div');
    root.className = 'jr';
    main.append(root);
    const $ = selector => root.querySelector(selector);
    const all = selector => [...root.querySelectorAll(selector)];
    const input = raw.split('~')[0];
    const goodId = /^S\d{5}$/.test(input) && batch.people.some(r=>r.id===input);
    const race = raw.split('~');
    const initialCase = view==='race' && Object.hasOwn(fixtures,race[1]) ? race[1] : 'delayed';
    const routeId = goodId ? input : view==='race' ? commit.pairs[initialCase][0][0] : 'S02375';
    const fixture = Object.keys(fixtures).find(k=>commit.pairs[k][0][0]===routeId) || 'delayed';
    root.innerHTML = `<header class="g-page-top">
      <div><h1>组合试撤</h1><p>先选要移除的授权来源，再核对每个任务到期前还能做什么。</p></div>
      <nav class="jr-tabs" aria-label="组合试撤视图">
        ${nav('review',view,routeId,'单人试算')}${nav('calendar',view,'calendar','分段排期')}${nav('race',view,'race~'+fixture,'双人提交')}${nav('study',view,'study','全员对照')}
      </nav></header><div class="jr-body"></div>`;
    const body = $('.jr-body');
    const stopReplay = () => {
      body.innerHTML='<section class="jr-panel jr-empty" role="alert"><h2>记录与试算快照不一致</h2><p>已停止展示，请重新加载配套数据。</p></section>';
    };
    const origin = Date.parse(batch.as_of+'T00:00:00Z');
    const date = d => new Date(origin + d*86400000).toISOString().slice(0,10);
    const short = d => date(d).slice(5).replace('-', '/');
    const spanText = w => `${date(w.start)} 至 ${date(w.end-1)}（${w.end-w.start} 天）`;
    const roles = company.roles, regions = {...company.regions,all:'全国'};
    const fieldMap = new Map(catalog.fields.map(f=>[f.id,f.title]));
    const explain = `<div class="jr-foot">${icon('layers')}<p>一项权限由操作、字段和区域共同确定，持续一天记作一项天。试算只移除本人的直授或组成员关系，不修改共享角色。原有缺口单列。<br>这些记录来自固定合成快照，页面只在本机计算，不会向任何系统提交撤权。</p></div>`;
    const badge = (name,n,unit='项天') => `<div><span>${name}</span><strong>${num(n)}</strong> <small>${unit}</small></div>`;
    if (view==='calendar') {
      try {
        window.WithdrawalCalendar.render({body,raw,batch,data,company,fieldMap,regions,engine,route,text,
          num,flag,icon,date,short,matches});
      } catch { stopReplay(); }
      return;
    }
    if (view==='race') { showRace(); return; }
    // Even a summary must agree with the data and calculation module loaded alongside it.
    if (view==='study') { engine.inspect(batch,data,'S02375'); showStudy(); return; }
    body.innerHTML = `<div class="jr-tools">
        <form class="jr-search" role="search" autocomplete="off">
          <label>${icon('search')}<input maxlength="6" name="employee" aria-label="合成员工编号" placeholder="输入员工编号" value="${goodId?input:''}" spellcheck="false"></label>
          <button type="submit">查找</button>
        </form>${cases(input)}</div><p class="jr-error" role="alert" hidden></p><div class="jr-trial"></div>`;
    $('.jr-search').onsubmit = event => {
      event.preventDefault();
      const value = $('.jr-search input').value.trim().toUpperCase().replace(/^S/,'');
      const id = 'S'+value.padStart(5,'0');
      const message = $('.jr-error');
      if (!/^\d{1,5}$/.test(value) || !batch.people.some(row=>row.id===id)) {
        message.hidden=false;
        message.textContent='没有找到该员工。请输入 S00001 至 S05000 的合成编号。';
        return;
      }
      message.hidden=true;
      if (location.hash==='#joint/'+id) {
        $('.jr-search input').value=id;
        $('.jr-trial h2')?.focus();
      } else location.hash='#joint/'+id;
    };
    let report;
    try { report = engine.inspect(batch,data,input); }
    catch (err) {
      if (!['left','no_grant','unknown','not_found'].includes(err.code)) throw err;
      $('.jr-trial').innerHTML=`<section class="jr-panel jr-empty"><h2 tabindex="-1">${goodId?input+' · 暂停试算':'员工编号无效'}</h2>
        <p>${text(err.message)}</p>${goodId?`<a class="g-btn" href="#batch/${input}">查看盘点证据 ${icon('next')}</a>`:''}
        <a class="g-btn" href="#joint/S02375">打开备用授权案例</a></section>`;
      return;
    }
    const row = batch.people.find(p=>p.id===report.id);
    const {sources,horizon,candidates,trials} = report;
    const grants = [...row.grants].sort((a,b)=>a.source-b.source);
    const permittedIds = sources.map(s=>s.source);
    const [id,encoded,bits] = raw.split('~');
    let selected = candidates.slice(), preserve=false, conflict=false;
    if (raw.includes('~')) {
      const ids = encoded==='none' ? [] : encoded.split('.').map(Number);
      if (raw.split('~').length!==3 || !/^[01]{2}$/.test(bits) ||
          !/^(?:none|[1-9]\d?(?:\.[1-9]\d?)*)$/.test(encoded) ||
          !eq(ids,permittedIds.filter(n=>ids.includes(n)))) {
        $('.jr-trial').innerHTML=`<section class="jr-panel jr-empty"><h2 tabindex="-1">试算链接无效</h2>
          <p>所选来源或筛选条件不属于这名员工。未应用任何选择。</p><a class="g-btn" href="#joint/${id}">重新试算 ${id}</a></section>`;
        return;
      }
      selected=ids;
      preserve=bits[0]==='1';
      conflict=bits[1]==='1';
    }
    const trialFor = ids => trials.find(t=>eq(t.remove,ids));
    const scale = n => 100 * Math.min(n,horizon)/horizon;
    const role = g => text(roles[g.role].title);
    const region = k => text(regions[k]||k);
    const routeName = g => g.via==='group'?'组成员':'直授';
    const job = text(batch.labels.jobs[row.job]);
    const tasks = row.posts.filter(p=>p.end>0);
    function sourceCard(g) {
      const n = g.source;
      const solo = trialFor([n]);
      return `<label class="jr-source">
        <input type="checkbox" name="remove" value="${n}" aria-label="试撤 G${n} ${role(g)}">
        <span class="jr-source-info"><span><b>G${n}</b> ${role(g)}</span>
        <small>${routeName(g)} · ${region(g.scope)} · ${g.end} 天后到期</small></span>
        <span class="jr-single${solo.lost_item_days?' is-loss':''}">${solo.lost_item_days?'单撤有缺口':'单撤无新增'}</span></label>`;
    }
    $('.jr-trial').innerHTML = `<div class="jr-layout">
      <section class="jr-panel jr-person">
        <div class="jr-person-name"><div><h2 tabindex="-1">${id} <span>${job}</span></h2><p>${text(batch.labels.departments[row.dept])} · ${region(row.region)}</p></div>
          <a class="jr-link" href="#batch/${id}">盘点详情 ${icon('next')}</a></div>
        <div class="jr-jobs">${tasks.map(p=>{
          const area=region(data.rules.duties[p.duty].nationwide?'all':p.region);
          return `<div><span>${p.kind==='primary'?'主岗':'临时代班'} · ${area} · ${text(company.duties[p.duty].title)}</span><span>${p.end} 天</span></div>`;
        }).join('')}</div>
        <div class="jr-choice-title"><h3>勾选要试撤的来源</h3><button type="button" class="jr-link" data-action="clear">清空</button></div>
        <div class="jr-choices">${grants.map(sourceCard).join('')}</div>
        <div class="jr-actions"><button type="button" class="g-btn" data-action="candidates">${icon('reset')} 仅选单撤无新增项</button>
          <button type="button" class="g-btn" data-action="all">全选</button></div>
        <p class="jr-note">单撤指只移除这一条来源，其余保持原样。</p>
      </section>
      <section class="jr-panel jr-result" aria-labelledby="jr-impact-title">
        <div class="jr-verdict" role="status"></div>
        <div class="jr-chart"></div>
        <div class="jr-metrics"></div>
      </section>
    </div>
    <section class="jr-panel jr-plan">
      <div class="jr-row"><div><h2>从所选来源中找出可撤组合</h2><p>先排除会增加必需缺口的组合。可用下方两个条件调整取舍。</p></div>
        <div class="jr-options"><label><input type="checkbox" name="preserve" ${preserve?'checked':''}>保留可选权限</label>
          <label><input type="checkbox" name="conflict" ${conflict?'checked':''}>优先减少职责冲突</label></div></div>
      <div class="jr-proposal"></div>
    </section>
    <section class="jr-panel jr-detail"><h2>核对字段与来源</h2><p>按生效区间列出所选组合的实际变化，结束日计入天数。</p>
      <div class="jr-windows"></div>
    </section>
    <div class="jr-more"><button type="button" class="jr-link" data-action="download">${icon('download')} 导出本次试算 JSON</button>
      ${commit.pairs[fixture][0][0]===id?`<a class="jr-link" href="#joint/race~${fixture}">查看双人同时提交 ${icon('arrow')}</a>`:''}
    </div>
    <details class="jr-check"><summary>怎样在本机复核下载的文件？</summary>
      <p>在 AccessRisk 项目根目录运行下方命令，将末尾的文件名换成下载路径。脚本只用 Python 标准库重算固定合成数据。</p>
      <code>python3.12 -ISB scripts/verify_joint_preview.py joint-preview-${id}.json</code>
      <p>一致只说明当前条件下可以复算出相同结果。文件未签名，不能证明提交人的身份、原始意图或实际权限变更。</p>
    </details>${explain}`;

    function chart(t) {
      const left = v => Math.max(0,Math.min(100,scale(v)));
      const cut = t.impact[0]?.start;
      const middle = cut>0 && left(cut)>16 && left(cut)<84;
      const bars = grants.map(g=>{
        const removed = t.remove.includes(g.source);
        return `<div class="jr-lane">
          <span>G${g.source} <em>${role(g)}</em></span>
          <div class="jr-track" aria-hidden="true">
            <i class="${removed?'jr-off':'jr-kept'}" style="width:${left(g.end)}%"></i>
            ${middle?`<b style="left:${left(cut)}%"></b>`:''}
          </div><small>${removed?'拟撤':g.end<horizon?'至 '+short(g.end-1):'全期'}</small></div>`;
      }).join('');
      const boundaries = [...new Set([0,horizon,...t.impact.flatMap(w=>[w.start,w.end])])].sort((a,b)=>a-b);
      const loss = boundaries.slice(1).map((end,i)=>{
        const start=boundaries[i];
        const n=t.impact.filter(w=>w.start<=start && w.end>start).reduce((a,w)=>a+w.items.length,0);
        return `<i class="${n?'jr-gap':'jr-covered'}" style="left:${left(start)}%;width:${left(end)-left(start)}%"
          title="${spanText({start,end})} · 新增缺口 ${n} 项">${n && left(end)-left(start)>14?n+' 项':''}</i>`;
      }).join('');
      return `<div class="jr-timing"><strong>${icon('calendar')} 任务窗口</strong>
        <span>${date(0)} 至 ${date(horizon-1)} · ${horizon} 天</span></div>
        <div class="jr-plot" aria-label="授权存续区间与新增缺口">
          ${bars}
          <div class="jr-lane jr-net"><span>新增缺口</span><div class="jr-track">${loss}</div><small>${num(t.lost_item_days)} 项天</small></div>
          <div class="jr-lane jr-ticks"><span></span><div><span>${short(0)}</span>
          ${middle?`<span style="left:${left(cut)}%">${short(cut)}</span>`:''}<span>${short(horizon-1)}</span></div></div>
        </div>`;
    }
    function describe(t) {
      const first=t.impact[0];
      if (!first) {
        if (!selected.length) return candidates.length?'当前保留全部授权。勾选来源，查看合撤后的差异。':'每条来源单独移除都会增加必需缺口。可勾选查看具体影响。';
        if (report.prior_item_days) return '本次选择没有新增必需缺口，原有缺口依然存在。请单独核对原有缺口。';
        if (t.optional_lost_item_days) return '必需任务仍能完成。部分已批准的可选能力会消失，请向岗位负责人确认。';
        if (t.remaining_conflict_region_days) return '必需任务仍能完成。同区录入与复核权限仍有重叠，需要另行处理。';
        return `${horizon} 天任务期内，现有必需权限仍有其他来源覆盖。实际回收前需核准业务依据。`;
      }
      const [action,,zone] = batch.policy_atoms[first.items[0]];
      const name = `${region(zone)}的“${text(company.actions[action].title)}”`;
      const missing = new Set(t.impact.filter(w=>w.start===first.start).flatMap(w=>w.items)).size;
      const fallback = grants.filter(g=>!selected.includes(g.source) && g.end===first.start &&
        sources.find(s=>s.source===g.source).items.includes(first.items[0])).map(g=>g.source);
      const detail = t.impact.length===1 ? `${missing} 项 × ${first.end-first.start} 天` : '首日涉及 '+missing+' 项';
      if (first.start>0 && fallback.length) return `${names(fallback)} 到期后，${name}失去覆盖。${date(first.start)} 起，${detail}。`;
      return `${name}等必需权限将从 ${date(first.start)} 起失去覆盖，${detail}。`;
    }
    function groups(items) {
      const rows = new Map();
      for (const i of items) {
        const [action,field,zone]=batch.policy_atoms[i];
        const key=action+'/'+zone;
        if (!rows.has(key)) rows.set(key,{action,zone,fields:[]});
        rows.get(key).fields.push(field);
      }
      return [...rows.values()].map(({action,zone,fields})=>{
        const labels=fields.map(f=>`<a href="#map/${encodeURIComponent(f)}" title="${text(f)}">${text(fieldMap.get(f)||f)}</a>`);
        return `<div class="jr-fields"><span>${text(company.actions[action].title)} · ${region(zone)}</span><p>${labels.join('、')}</p></div>`;
      }).join('');
    }
    function windows(t) {
      const block = (name,spans,days,open=false)=> !spans.length ? '' :
        `<details ${open?'open':''}><summary>${name} <span>${num(days)} 项天</span></summary>
          ${spans.map(s=>`<div class="jr-period"><h3>${spanText(s)} <span>${s.items.length} 项</span></h3>${groups(s.items)}</div>`).join('')}</details>`;
      return block('本次新增的必需缺口',t.impact,t.lost_item_days,true)+
        block('原有必需缺口',report.prior,report.prior_item_days,!t.impact.length)+
        block('本次减少的越界权限',t.outside_removed,t.outside_removed_item_days)+
        block('同步失去的可选权限',t.optional_lost,t.optional_lost_item_days)+
        (t.remaining_conflicts.length?`<details><summary>剩余职责冲突 <span>${t.remaining_conflict_region_days} 区域天</span></summary>
          ${t.remaining_conflicts.map(x=>`<div class="jr-period">${region(x.region)} · 同时具备付款录入和复核 · ${spanText(x)}</div>`).join('')}</details>`:'')+
        `<details><summary>追溯原授权来源 <span>${sources.length} 条</span></summary>
          ${sources.map(s=>{
            const g=grants.find(r=>r.source===s.source);
            return `<div class="jr-period"><h3>G${s.source} · ${role(g)} · ${routeName(g)} · ${date(g.end)} 到期</h3>
              ${groups(s.items)}</div>`;
          }).join('')}</details>`;
    }
    function summarize(t) {
      const available=selected.filter(n=>!t.remove.includes(n));
      const keep=available.length?'另保留 '+names(available):'';
      let title = t.remove.length?'建议试撤 '+names(t.remove):'建议保留所选来源';
      if (!selected.length) title='尚未选择来源';
      return `<div class="jr-suggestion">
        <div><strong>${title}</strong> <span>${keep}</span>
          <p>减少 ${num(t.outside_removed_item_days)} 越界项天，失去 ${num(t.optional_lost_item_days)} 可选项天，剩余冲突 ${num(t.remaining_conflict_region_days)} 区域天。</p></div>
          <button type="button" data-action="proposal" class="g-btn primary" ${eq(t.remove,selected)?'disabled':''}>
            ${!selected.length?'等待选择':eq(t.remove,selected)?'与当前选择一致':'按建议试算'} ${icon('arrow')}</button>
        </div><p class="jr-note">${preserve?'先排除会减少可选权限的组合。':''}${conflict?'优先减少冲突，再收窄越界权限。':'优先收窄越界权限。'}${preserve?'':'收益相同时优先保留可选权限。'}仍相同时优先移除更多来源，最后按编号决定。结果仅供人工复核。</p>`;
    }
    let trial, plan;
    function draw(change = false) {
      trial = trialFor(selected);
      plan = engine.choose(report,selected,{preserveOptional:preserve,conflictsFirst:conflict});
      const first=trial.impact[0]?.start;
      const loss=trial.lost_item_days;
      all('input[name="remove"]').forEach(el=>{el.checked=selected.includes(+el.value);});
      $('[data-action="clear"]').disabled=!selected.length;
      $('[data-action="all"]').disabled=selected.length===grants.length;
      $('[data-action="candidates"]').disabled=eq(selected,candidates);
      $('.jr-verdict').dataset.risk=loss?'gap':!selected.length?'none':'clear';
      const status=loss?(first?'今天仍可使用':'当天就有缺口'):!selected.length?'原始名单':'全期复核完成';
      const headline=loss?(first?`${first} 天后出现必需权限缺口`:'试撤当天失去必需权限'):
        !selected.length?'保留全部授权':'没有新增必需权限缺口';
      $('.jr-verdict').innerHTML=`<div class="jr-kicker">${icon(loss?'alert':'check')} ${status} <span>${selected.length?'试撤 '+names(selected):'未移除来源'}</span></div>
        <h2 id="jr-impact-title">${headline}</h2><p>${describe(trial)}</p>`;
      $('.jr-chart').innerHTML=chart(trial);
      $('.jr-metrics').innerHTML=badge('原有缺口',report.prior_item_days)+badge('新增缺口',loss)+
        badge('减少越界',trial.outside_removed_item_days)+badge('失去可选',trial.optional_lost_item_days);
      $('.jr-proposal').innerHTML=summarize(plan);
      const wasOpen=all('.jr-windows details[open] summary').map(n=>n.firstChild.textContent.trim());
      $('.jr-windows').innerHTML=windows(trial);
      for(const el of all('.jr-windows details')) if(wasOpen.includes(el.querySelector('summary').firstChild.textContent.trim())) el.open=true;
      if (change) route('#joint/'+id+(eq(selected,candidates) && !preserve && !conflict ?
        '':'~'+(selected.join('.')||'none')+'~'+Number(preserve)+Number(conflict)));
    }
    const form = $('.jr-trial');
    form.addEventListener('change', e=>{
      const name=e.target.name;
      if (name==='remove') selected=all('input[name="remove"]:checked').map(el=>Number(el.value));
      else if (name==='preserve') preserve=e.target.checked;
      else if (name==='conflict') conflict=e.target.checked;
      else return;
      draw(true);
    });
    form.addEventListener('click', e=>{
      const button=e.target.closest('[data-action]');
      if(!button) return;
      const action=button.dataset.action;
      if (action==='download') {
        const payload={
          schema:'accessrisk/joint-preview/1',synthetic:true,as_of:batch.as_of,input_sha256:batch.input_sha256,
          employee:id,days:horizon,prior:report.prior,prior_item_days:report.prior_item_days,
          source_items:sources,policy_atoms:batch.policy_atoms,
          requested:trial,preserve_optional:preserve,conflicts_first:conflict,recommended:plan
        };
        const url=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)+'\n'],{type:'application/json'}));
        const link=document.createElement('a');
        link.href=url; link.download='joint-preview-'+id+'.json';
        link.click();
        setTimeout(()=>URL.revokeObjectURL(url),3000);
        return;
      }
      if(action==='clear') selected=[];
      if(action==='all') selected=permittedIds.slice();
      if(action==='candidates') selected=candidates.slice();
      if(action==='proposal') selected=plan.remove.slice();
      draw(true);
      if(action==='proposal') {
        const target=$('.jr-result');
        target.setAttribute('tabindex','-1');
        target.focus({preventScroll:true});
        target.scrollIntoView({block:'nearest'});
      } else if (button.disabled) $('.jr-source input').focus({preventScroll:true});
    });
    draw();

    function showRace() {
      let key=initialCase;
      let order=race[2]==='BA'?'BA':'AB';
      let policy=Object.hasOwn(methods,race[3])?race[3]:'revision_today';
      if (race.length>4 || (race[1] && !Object.hasOwn(fixtures,race[1])) ||
          (race[2] && !['AB','BA'].includes(race[2])) || (race[3] && !Object.hasOwn(methods,race[3]))) {
        body.innerHTML=`<section class="jr-panel jr-empty"><h2>没有这组提交记录</h2>
          <p>未找到与链接相符的场景、顺序或策略。</p><a class="g-btn" href="#joint/race">返回双人提交</a></section>`;
        return;
      }
      const replay = () => checkSchedules(commit,sid=>engine.inspect(batch,data,sid));
      let schedules;
      try { schedules=replay(); } catch { return stopReplay(); }
      const options = (dict,current)=>Object.entries(dict).map(([k,title])=>
        `<option value="${k}" ${k===current?'selected':''}>${Array.isArray(title)?title[0]:title}</option>`).join('');
      const version = Math.floor(commit.server/10000)+'.'+(commit.server%10000);
      body.innerHTML = `<div class="jr-race-inputs">
          <label>授权场景<select name="fixture">${options(fixtures,key)}</select></label>
          <label>提交顺序<select name="order">${options({AB:'A 先提交',BA:'B 先提交'},order)}</select></label>
          <label>复核策略<select name="method">${options(methods,policy)}</select></label>
        </div>
        <section class="jr-panel jr-replay">
          <div class="jr-row"><h2>各自试撤都通过，最终会怎样？</h2>
            ${flag('blue','PostgreSQL '+version+' · 实测回放')}</div>
          <p class="jr-which"></p><div class="jr-record" aria-live="polite"></div>
        </section>
        <section class="jr-panel jr-benchmark">
          <div class="jr-row"><h2>同样的 12 组提交顺序</h2>${flag('neutral','每种策略各 24 笔申请')}</div>
          <p>6 种场景各交换一次先后顺序。点选任一策略，查看上方相同场景的结果。</p>
          <div class="jr-scroll" role="region" aria-label="六种复核策略结果" tabindex="0">
            <table><thead><tr><th>策略</th><th>有新增缺口</th><th>损失项天</th><th>重试</th><th>暂缓</th><th>提交</th></tr></thead><tbody>
            ${Object.entries(methods).map(([m,[name]])=>{
              const s=commit.summary[m];
              return `<tr><th scope="row"><button type="button" class="jr-link" data-policy="${m}">${name}</button></th>
                <td><div class="jr-proportion"><meter min="0" max="${s.schedules}" value="${s.gaps}"></meter>${s.gaps} / ${s.schedules}</div></td>
                <td>${num(s.lost)}</td><td>${s.restarts}</td><td>${s.holds}</td><td>${s.commits}</td></tr>`;
            }).join('')}</tbody></table>
          </div>
          <p class="jr-note">两种版本策略各重查了 ${commit.summary.revision_term.restarts} 次。S02375 的两种提交顺序中，只看当天都会漏掉 45 天后的缺口，检查全期都会暂缓第二笔。所有相关变动都要同步更新员工版本。</p>
        </section>
        <div class="jr-foot">${icon('layers')}<p>回放 72 条合成场景的数据库实测记录。两个独立会话都在首次写入前读取授权，再按指定顺序提交。每次仅有两笔申请，第二笔最多重试一次。复核只检查原已覆盖的必需权限，次数不代表现实发生率。</p></div>`;
      function render(update) {
        if (update) {
          try { schedules=replay(); } catch { return stopReplay(); }
        }
        const [first,second]=order;
        const t=schedules.get([key,policy,order].join('/'));
        const other=schedules.get([key,policy,second+first].join('/'));
        const differs=t.outside!==other.outside || t.optional!==other.optional;
        const costs=r=>`<p>${r.order[0]} 先提交 · 剩余越界 ${num(r.outside)} · 失去可选 ${num(r.optional)}</p>`;
        const pair=commit.pairs[key], actor={A:pair[0],B:pair[1]};
        const scope=policy==='revision_today'?'当天':'全期';
        const subject=actor.A[0]===actor.B[0]?'同一名单':'不同员工';
        const who=a=>`<a href="#joint/${actor[a][0]}~${actor[a][1]}~00" class="jr-link">${actor[a][0]} · G${actor[a][1]}</a>`;
        const rescan=t.restart==='40001'?'可串行化冲突 40001，重跑事务':t.restart==='stale'?'版本不符，重新复核':'沿用预审结果';
        const hold=!t.committed.includes(second);
        const outcome=t.lost?(t.first===0?'当日出现缺口':`${t.first} 天后出现缺口`):
          hold?'暂缓第二笔，没有新增缺口':'两笔均提交，没有新增缺口';
        const secondText=t.restart?`重查${scope}发现 ${t.recheck} 项天新增缺口。${hold?'暂缓第二笔。':'允许提交。'}`:
          '两笔写入不同的来源，第二笔也已提交。';
        const step=(a,label,description,status)=>`<div class="jr-event"><span class="jr-initial">${a}</span>
          <div><strong>${label}</strong><p>${description}</p></div>${status}</div>`;
        $('.jr-which').textContent=methods[policy][1];
        $('.jr-record').innerHTML=`<div class="jr-events">
          ${step('1','两人分别预审',`A 试撤 ${who('A')}，B 试撤 ${who('B')}。两人检查${scope}都未发现新增必需缺口。`,flag('blue',subject))}
          ${step('2',first+' 先提交',`移除 ${who(first)}。这一步未新增必需缺口。`,flag('ok','已提交'))}
          ${step('3',second+' · '+rescan,secondText,flag(hold?'amber':'ok',hold?'已暂缓':'已提交'))}
        </div><div class="jr-final" data-loss="${!!t.lost}"><p>PostgreSQL 实测 · 第三个会话核实</p><h3>${outcome}</h3>
          <strong>${num(t.lost)} <small>新增必需缺口项天</small></strong>
          <p>${t.first===null?'整个任务期内无新增缺口。':date(t.first)+' 首次受影响。'}${t.prior?'另有原始缺口 '+t.prior+' 项天，已剔除。':''}</p>
          <div class="jr-derived"><small>本地模型按实测最终名单另算 · 项天</small>${costs(t)}${differs?costs(other):''}</div>
          ${key==='separate'?'':`<a class="jr-link" href="#joint/${pair[0][0]}~${pair.map(a=>a[1]).join('.')}~00">查看两笔合撤的影响 ${icon('arrow')}</a>`}</div>`;
        $('.jr-tabs a').href='#joint/'+pair[0][0];
        for (const el of all('[data-policy]')) {
          el.closest('tr').classList.toggle('jr-current',el.dataset.policy===policy);
          el.setAttribute('aria-pressed',String(el.dataset.policy===policy));
        }
        if (update) route('#joint/race~'+key+'~'+order+'~'+policy);
      }
      $('.jr-race-inputs').onchange=()=>{
        key=$('[name="fixture"]').value;
        order=$('[name="order"]').value;
        policy=$('[name="method"]').value;
        render(true);
      };
      for (const button of all('[data-policy]')) button.onclick=()=>{
        policy=button.dataset.policy;
        $('[name="method"]').value=policy;
        render(true);
        $('.jr-race-inputs')?.scrollIntoView({block:'start'});
      };
      render(false);
    }

    function showStudy() {
      const {cohort,methods:stats,baseline,oracle}=study;
      const transfer=window.JOINT_TRANSFER;
      if (transfer?.schema!=='withdrawal-transfer/1' || transfer.synthetic!==true ||
          !matches(transfer,transferStamp)) return stopReplay();
      const {grid,controls}=transfer;
      const sample=grid.largest_gap, panel=grid.all;
      const eligible=controls.reduce((sum,c)=>sum+c.cases,0);
      const identical=controls.reduce((sum,c)=>sum+c.first_difference.same,0);
      const merged=stats.merge, exam=stats.exact, safe=stats.preserve_optional, conflict=stats.conflicts_first;
      const alt=study.differences_from_exact;
      const blocks=[
        [cohort.people,'合成员工','固定快照'],
        [cohort.eligible,'可复核','有效来源 '+num(cohort.active_sources)+' 条'],
        [cohort.people_with_multiple_candidates,'多条来源可单撤','单撤未新增必需缺口'],
        [merged.people_with_new_gaps,'合并后新增缺口',merged.immediate+' 人当天，'+merged.delayed_only+' 人延后']
      ];
      body.innerHTML=`<section class="jr-panel jr-population">
          <div class="jr-row"><h2>单独试撤通过，合在一起却有风险</h2>
            <a href="#joint/S02375" class="jr-link">打开延迟案例 ${icon('arrow')}</a></div>
          <div class="jr-steps">${blocks.map(([v,label,info])=>`<div><p>${label}</p><strong>${num(v)}</strong><span>${info}</span></div>`).join('')}</div>
          <p>排除 ${cohort.excluded.left} 名离职员工、${cohort.excluded.no_grant} 名无有效来源员工和 ${cohort.excluded.unknown} 名目录或字段映射不完整的员工。可复核人群中已有 ${num(baseline.people_with_prior_gaps)} 人存在原始缺口。</p>
        </section>
        <section class="jr-panel jr-benchmark"><h2>同一批员工，换一种复核顺序</h2>
          <p>独立逐日核对了 ${num(oracle.subsets)} 种组合。越界权限减少越多越好，但要同时看必需缺口、可选权限和职责冲突。</p>
          <div class="jr-scroll" role="region" aria-label="七种复核策略对比" tabindex="0">
            <table><thead><tr><th>策略</th><th>移除来源</th><th>新增缺口人数</th><th>减少越界项天</th><th>失去可选项天</th><th>剩余冲突人数</th></tr></thead>
            <tbody>${Object.entries(strategies).map(([k,name])=>{
              const m=stats[k];
              return `<tr ${k==='exact'?'class="jr-current"':''}><th scope="row">${name}</th><td>${num(m.removed_sources)}</td>
                <td>${m.people_with_new_gaps?flag('amber',num(m.people_with_new_gaps)):0}</td>
                <td>${num(m.outside_removed_item_days)}</td><td>${num(m.optional_lost_item_days)}</td><td>${num(m.people_with_residual_conflicts)}</td></tr>`;
            }).join('')}</tbody></table>
          </div>
          <div class="jr-findings">
            <a href="#joint/S02000"><strong>撤销顺序的影响 ${icon('next')}</strong><p>按编号逐条复查有 ${alt.greedy.less_outside_removed_people} 人少消除了越界权限。按净收益排序后只剩 ${alt.value_greedy.less_outside_removed_people} 人。事后加入打平规则，选择与枚举完全一致。</p></a>
            <a href="#joint/S00411"><strong>保留可选权限 ${icon('next')}</strong><p>将可选权限也视为不可损失，减少的越界权限少了 ${num(exam.outside_removed_item_days-safe.outside_removed_item_days)} 项天。两种方案均无新增必需缺口。</p></a>
            <a href="#joint/S00059"><strong>先消除职责冲突 ${icon('next')}</strong><p>仍有冲突的员工从 ${exam.people_with_residual_conflicts} 人减到 ${conflict.people_with_residual_conflicts} 人，同时多失去了 ${num(conflict.optional_lost_item_days-exam.optional_lost_item_days)} 可选项天。</p></a>
          </div>
        </section>
        <section class="jr-panel jr-transfer">
          <div class="jr-row"><h2>换一组授权，贪心还会选对吗？</h2>${flag('neutral','独立结构对照')}</div>
          <p>固定刚才的打平规则，沿用原人员模板重新生成三批名单。${num(eligible)} 名可复核员工中，${num(identical)} 人的选集相同。
          再换成 9 个岗位、2 至 4 条来源和不同到期日的组合，筛出 ${num(panel.structures)} 种结构。其中 ${panel.worse_every_order} 种无论怎样调整来源编号，贪心都会少收窄越界权限。</p>
          <div class="jr-grid-sample">
            <div><h3>差距最大的样例 · ${text(sample.id)}</h3>
              <p>华东分析岗需要连续 ${sample.posts[0].end} 天查看看板。试试保留不同来源。</p>
              <div class="jr-choices">${sample.grants.map(g=>`<label class="jr-source">
                <input type="checkbox" name="panel-source" value="${g.source}" ${sample.exposure_tie.remove.includes(g.source)?'checked':''}>
                <span class="jr-source-info"><span>试撤 G${g.source} · ${text(company.roles[g.role].title)}</span></span>
                <span>${g.end} 天</span></label>`).join('')}</div>
            </div>
            <div><div class="jr-panel-controls">
              <button class="g-btn" type="button" data-variant="exposure_tie">贪心选择</button>
              <button class="g-btn" type="button" data-variant="exact">枚举选择</button></div>
              <div class="jr-panel-result" role="status"></div>
              <p>同时移除两条订单管理授权，才能消除它们重复授予的越界字段。只保留时限较短的 G1 会使任务后半段失去看板权限。</p>
            </div>
          </div>
          <p class="jr-note">去掉原名单和已知反例中出现的结构，仍有 ${grid.unseen.worse_every_order} / ${num(grid.unseen.structures)} 种存在这一差距。计数描述测试设计，不代表企业风险发生率。</p>
        </section>${explain}`;
      const boxes=all('[name="panel-source"]');
      function paintPanel(variant) {
        if (!matches(transfer,transferStamp)) return stopReplay();
        if (variant) boxes.forEach(x=>{x.checked=sample[variant].remove.includes(+x.value);});
        const choices=boxes.filter(box=>box.checked).map(box=>+box.value);
        const proposal=sample.trials.find(t=>eq(t.remove,choices));
        const status=proposal.lost_item_days?'新增必需缺口':'没有新增必需缺口';
        const kept=boxes.filter(box=>!box.checked).map(box=>'G'+box.value);
        $('.jr-panel-result').innerHTML=`<p>${kept.length?'保留 '+kept.join('、'):'不保留任何来源'} · ${status}</p>
          <div class="jr-metrics">${badge('减少越界',proposal.outside_removed_item_days)}${badge('新增缺口',proposal.lost_item_days)}</div>`;
        all('[data-variant]').forEach(b=>b.setAttribute('aria-pressed',String(eq(choices,sample[b.dataset.variant].remove))));
      }
      for(const b of boxes) b.onchange=()=>paintPanel();
      for(const b of all('[data-variant]')) b.onclick=()=>paintPanel(b.dataset.variant);
      paintPanel();
    }
  };
})();
