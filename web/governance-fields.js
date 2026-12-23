/* Explore one precomputed SQLite projection at a time. No grants or data leave this view. */
(() => {
  'use strict';
  const names = ['订单号','区域','应付','实付','差额','账号尾号'];
  const columns = ['order_id','region','due_minor','paid_minor','delta_minor','account_tail'];
  const regions = {east:'华东',south:'华南',west:'西区',north:'华北'};
  const tasks = {daily:'日常核对',month:'月末追查'};
  const modes = {normal:'正常投影',no_scope:'未限制区域',mask_fault:'账号未遮蔽',delta_fault:'差额计算错误'};
  const fixedRows = [0,1,2,32,3,33,34,35];
  const fixedCols = [0,16,4,8,12,20,24,28];
  const rowNames = ['无','单','区','尾','单区','单尾','区尾','单区尾'];
  const colNames = ['无','差','应','实','应实','应差','实差','应实差'];
  const rowModes={...modes,swap:'两笔差额互换'};
  const paths=['after','before','source'];
  const base = {task:'daily',region:'east',mode:'normal',mask:63,rowMode:'normal',rows:false};
  const flags = columns.map((_,i)=>1<<i);
  const picked = mask => names.filter((_,i)=>mask & flags[i]);
  const fieldList = mask => picked(mask).join('、') || '不返回字段';
  const key = r => [r.task,r.region,r.mode].join('-');
  const exact = (a,b) => Array.isArray(a) && a.length===b.length && b.every((v,i)=>a[i]===v);
  const check = condition => {if(!condition)throw new Error('inconsistent field trial data')};
  const only = (obj,keys) => check(obj && typeof obj==='object' && !Array.isArray(obj) &&
    Object.keys(obj).length===keys.length && keys.every(k=>Object.hasOwn(obj,k)));

  // Check shape and internal consistency against the v1 fixture before rendering any result.
  function indexReport(snapshot) {
    only(snapshot,['schema','synthetic','fields','regions','tasks','modes','cases','summary']);
    check(snapshot.schema==='field-trials/1' && snapshot.synthetic===true &&
      exact(snapshot.fields,columns) && exact(snapshot.regions,Object.keys(regions)) &&
      exact(snapshot.tasks,Object.keys(tasks)) && exact(snapshot.modes,Object.keys(modes)) &&
      Array.isArray(snapshot.cases) && snapshot.cases.length===32);
    const index = new Map();
    let total = 0, accepted = 0;
    for(const record of snapshot.cases) {
      only(record,['task','mode','region','ceiling','expected','available','passed','safe','minima','admissible','trials']);
      const {task,region,mode,ceiling,expected,available,trials} = record;
      check(snapshot.tasks.includes(task) && snapshot.regions.includes(region) &&
        snapshot.modes.includes(mode) && !index.has(key(record)));
      check(ceiling===(task==='daily'?17:49) && expected===(task==='daily'?4:3) &&
        available===(mode==='no_scope'?16:4) && Array.isArray(trials) && trials.length===64);
      const passed=[],approved=[];
      trials.forEach((trial,i)=>{
        only(trial,['mask','status','leaked','raw','extra','ok','admit']);
        const {status,ok,admit,raw,extra,leaked} = trial;
        check(trial.mask===i && extra===picked(i & ~ceiling).length &&
          leaked===available-4 && raw===(mode==='mask_fault' && (i&32)?4:0));
        const complete = (i&1) && (task==='daily' || (i&32)) && ((i&16) || (i&12)===12);
        const reason = leaked?'scope':!complete?'missing':mode==='delta_fault' && (i&16)?'difference':
          task==='month' && raw?'mask':'match';
        check(status===reason && ok===(status==='match') && admit===(ok && !leaked && !raw && !extra));
        if(ok)passed.push(i);
        if(admit)approved.push(i);
      });
      const minimal = passed.filter(mask=>!passed.some(lower=>lower!==mask && (lower & mask)===lower));
      check(record.passed===passed.length && record.safe===approved.length &&
        exact(record.minima,minimal) && exact(record.admissible,approved));
      total+=passed.length;
      accepted+=approved.length;
      index.set(key(record),record);
    }
    const s=snapshot.summary;
    only(s,['cases','trials','passed','safe']);
    check(s.cases===32 && s.trials===2048 && s.passed===total && s.safe===accepted);
    return index;
  }

  function parse(id) {
    const parts=(id||'').split('-');
    const [task,region,mode,mask,scope,rowMode]=parts;
    const rows=parts.length===6 && scope==='rows' && Object.hasOwn(rowModes,rowMode);
    if((parts.length===4 || rows) && Object.hasOwn(tasks,task) && Object.hasOwn(regions,region) &&
      Object.hasOwn(modes,mode) && /^(0|[1-9]\d?)$/.test(mask) && +mask<64) {
      return {task,region,mode,mask:+mask,rows,rowMode:rows?rowMode:mode};
    }
    return {...base};
  }
  const choices = dict => Object.entries(dict).map(([id,name])=>`<option value="${id}">${name}</option>`).join('');
  const checkIcon = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="m3 8 3.3 3.2L13 4.6"/></svg>';
  const inputs = columns.map((name,i)=>`<label class="ft-field">
    <input type="checkbox" value="${flags[i]}" aria-label="${names[i]}">
    <span class="ft-tick" aria-hidden="true">${checkIcon}</span>
    <span class="ft-label"><b>${names[i]}</b><code>${name}</code></span></label>`).join('');
  const presets = [[63,'全部六列'],[17,'仅取差额'],[13,'用两笔金额算'],[49,'差额与尾号'],[0,'清空']];
  const statusLabel = t => t.admit?'符合本组条件':t.ok?'完成但越界':'未通过业务核对';

  function matrix() {
    return `<table class="ft-matrix" role="grid" aria-label="全部字段组合。方向键可切换组合" aria-describedby="ft-guide">
      <thead><tr><th scope="col">字段</th>${colNames.map((name,i)=>`<th scope="col" title="${fieldList(fixedCols[i])}">${name}</th>`).join('')}</tr></thead>
      <tbody>${fixedRows.map((m,i)=>`<tr><th scope="row" title="${fieldList(m)}">${rowNames[i]}</th>
        ${fixedCols.map(n=>`<td><button type="button" tabindex="-1" data-cell="${m|n}"></button></td>`).join('')}</tr>`).join('')}
      </tbody></table>`;
  }

  function frame() {
    return `<div class="g-page-top">
      <div><h1>对账需要哪几列？</h1><p>给同一组订单换一份字段清单，核对能否完成任务、是否给多了。</p></div>
      <div class="ft-task" role="group" aria-label="选择业务任务">${Object.entries(tasks).map(([id,label])=>
        `<button type="button" data-task="${id}">${label}</button>`).join('')}</div>
    </div>
    <div class="ft-grid">
      <section class="g-panel ft-settings" aria-labelledby="ft-pick">
        <div class="ft-line"><h2 id="ft-pick">对账接口返回的字段</h2><strong id="ft-count"></strong></div>
        <p id="ft-objective"></p>
        <div id="ft-mini" aria-hidden="true"></div>
        <div class="ft-tools">
          <label>负责区域<select id="ft-region">${choices(regions)}</select></label>
          <label>实验条件<select id="ft-mode">${choices(modes)}</select></label>
        </div>
        <div class="ft-fields" role="group" aria-label="切换业务接口返回的列">${inputs}</div>
        <div class="ft-picks" role="group" aria-label="试用字段组合">${presets.map(([mask,label])=>
          `<button type="button" data-preset="${mask}">${label}</button>`).join('')}</div>
      </section>
      <aside class="ft-report g-panel" aria-labelledby="ft-heading">
        <div class="ft-result" role="status" aria-atomic="true">
          <div class="ft-line"><span id="ft-source"></span><span id="ft-type"></span></div>
          <h2 id="ft-heading"></h2><p id="ft-why"></p>
        </div>
        <dl class="ft-checks"></dl>
        <div class="ft-foot"><span id="ft-limit"></span><button type="button" class="g-link" id="ft-try"></button>
          <button type="button" class="g-link" id="ft-rows-link">月末只要 3 笔，为什么取回 4 笔？ ↓</button>
        </div>
      </aside>
    </div>
    <div class="ft-grid ft-secondary">
      <section class="g-panel ft-combinations">
        <div class="ft-line"><h2>64 种字段组合</h2><span id="ft-total"></span></div>
        <p id="ft-guide">纵向选订单号、区域和尾号，横向选差额、应付和实付。点格子或按方向键看结果。</p>
        <div class="ft-legend"></div>
        ${matrix()}
        <div id="ft-cursor"></div>
      </section>
      <section class="g-panel ft-options">
        <h2>还能再少一列吗？</h2>
        <p>下面列出能交付结果、又不能再少给一列的组合。还要单独核对行范围与授权上限。</p>
        <div id="ft-alternatives"></div>
        <div class="ft-next"></div>
        <div class="ft-links"><a class="g-link" href="#map/reconciliation.delta_minor">查看差额血缘 →</a>
          <a class="g-link" href="#map/reconciliation.account_tail">核对账号保护 →</a></div>
      </section>
    </div>
    <section class="g-panel ft-boundary" tabindex="-1" aria-labelledby="ft-boundary-title">
      <div class="ft-line">
        <div><span class="ft-kicker" id="ft-boundary-region"></span>
          <h2 id="ft-boundary-title">月末只查 3 笔，为什么取回了 4 笔？</h2></div>
        <label>行范围实验<select id="ft-row-mode">${choices(rowModes)}</select></label>
      </div>
      <p>单独固定订单号、差额、账号尾号三列。只有本区差额非零的 3 笔应进入业务程序。比较三种筛选方式，看看结清订单何时被移除。</p>
      <div id="ft-runways"></div>
      <div class="ft-row-info" role="status" aria-atomic="true"></div>
      <div class="ft-line ft-row-footer">
        <span>按订单号核对。多取含本区已结清和其他区域的订单，漏取按应到订单计算。</span>
        <button type="button" class="g-link" id="ft-swap"></button>
      </div>
    </section>
    <details class="g-panel ft-method">
      <summary>如何得到这些结果？</summary>
      <div>
        <p>这是一次业务验证练习。现有“查看资金对账”功能仍会返回六列。只看角色和操作审计，无法判断这六列是否都必要。练习给出两份待复核的任务标准，日常要逐单交付差额，月末只追查差额非零的订单，另外带遮蔽后的账号尾号。模拟负责人分别将这两份输出清单定为上限。</p>
        <p>每个大区有 4 笔合成记录，包括少付、多付和结清。SQLite 按指定投影实际查询，对照独立计算的业务结果，并核对越区行、未遮蔽账号和超出清单的列。没有选择任何列的对照仅返回常量来检查行数。服务端用于筛选大区的条件与员工能否看见区域列分开计算。</p>
        <p>优先采用接口提供的差额。缺少差额时，可用应付减实付。如果接口算错了差额，补回两列并不会自动覆盖错误值。选择“用两笔金额算”可验证这种差异。完整结果来自 4 大区 × 2 任务 × 4 环境 × 64 种组合，共 2,048 次查询。不同环境重复使用同一批合成订单，不能据此估计企业发生率。</p>
        <p>前一组只检查大区边界，月末仍在取得本区全部输入后才筛行。第二组增加“结清订单不得交给业务程序”的要求。在 4 个大区、5 种条件下分别运行 3 种方案，另计 60 次。按原金额筛选时，两笔金额只在数据库内比较，并不出现在三列输出里。它仍然使用原接口提供的差额值，无法修正错误的列值。</p>
        <p>实验只核对交付给业务代码的输入和业务输出，不推断数据库内部读取过哪些页面，也不推断员工实际查看了哪些值。上线前须分别核准业务分支、受众、期限和角色配置。本页读取离线结果，切换选项不会执行 SQL 或更改角色。</p>
        <code>.venv/bin/python scripts/study_field_trials.py --check</code>
        <code>.venv/bin/python scripts/study_row_trials.py --check</code>
        <a class="g-link" href="#research">更多方法与实验 →</a>
      </div>
    </details>`;
  }

  function describe(group,t) {
    const {mask,status,extra,leaked,raw} = t;
    if(status==='scope')return ['越区返回 '+leaked+' 行','接口取回了四个大区的记录。删掉区域列也不能减少行数，应先限制查询范围。'];
    const needed=[];
    if(!(mask&1))needed.push('订单号');
    if(!(mask&16) && (mask&12)!==12)needed.push('差额或完整的应付、实付');
    if(group.task==='month' && !(mask&32))needed.push('账号尾号');
    if(status==='missing')return ['资料不足，无法交付','缺少'+needed.join('，还缺')+'。'+(raw?'已返回未遮蔽的账号，应先阻止流转。':'')];
    if(status==='mask')return ['账号保护失效','月末要交付尾号，实测拿到了完整账号。即使列名没有变化，也应先修正服务端的遮蔽。'];
    if(status==='difference')return ['差额与底账不符','业务优先读取现成差额。只要选择了错误的差额列，补充两列金额也无法纠正结果。'];
    if(raw)return ['能对账，但返回了完整账号','日常对账没有用到账号。接口已返回 '+raw+' 行未遮蔽账号，结果正确也要暂停。'];
    if(extra)return ['能对账，多返回 '+extra+' 列','超出模拟上限的字段有'+fieldList(mask & ~group.ceiling)+'。'+
      (!(mask&16)?'可让服务端计算差额，避免同时交付两笔金额。':'这些字段不在本次交付清单里。')];
    return [group.task==='month'?'字段合适，仍多取 1 笔':'符合本次模拟条件',group.task==='month'?
      '业务输出是 3 笔，接口却给了 4 笔。已结清订单的尾号也进入业务程序，还需要收窄行范围。':
      '订单号与差额足以完成这组日常核对。若换成月末追查，还需要遮蔽后的账号尾号。'];
  }
  function nextQuestion(state) {
    if(state.mode==='no_scope')return ['区分行和列','拿掉“区域”列后，越区行数会变吗？先还原范围限制，再检查列。',{mode:'normal'},'恢复区域过滤'];
    if(state.mode==='delta_fault')return ['业务通过，仍要暂停','用两笔金额回算可以对上账，但需要返回超出上限的两列。先修正差额服务。',{mode:'normal',mask:state.task==='daily'?17:49},'改用正常差额'];
    if(state.mode==='mask_fault')return ['检查保护是否生效','日常任务不取尾号可以避开错误输出，不能据此判定月末任务也安全。',{mode:'normal',mask:49,task:'month'},'对照正常月末'];
    if(state.task==='month')return ['换成日常核对','同一份月末清单用在日常任务，哪一列超出了交付范围？',{task:'daily',mask:49},'原样交给日常任务'];
    return ['把同一份权限用到月末','先给每日所需的订单号和差额。若月末要逐笔追查，结果还够吗？',{task:'month',mask:17},'试试月末追查'];
  }
  function details(group,t) {
    const absent = !(t.mask&32);
    const summary = [
      ['业务结果',t.ok?group.expected+' 笔逐项相符':({missing:'缺少输入',mask:'尾号不符',scope:'范围不符',difference:'差额不符'})[t.status],t.ok],
      ['行范围',t.leaked?'越区 '+t.leaked+' / '+group.available+' 行':'限'+regions[group.region]+' · '+group.available+' 行',!t.leaked],
      ['账号保护',t.raw?'原值 '+t.raw+' 行':absent?'未返回账号':'仅尾四位',!t.raw],
      ['字段上限',t.extra?'超出 '+t.extra+' 列':'未超出',!t.extra]
    ];
    return summary.map(([name,value,ok])=>`<div><dt>${name}</dt><dd class="${ok?'ft-ok':'ft-warn'}">${value}</dd></div>`).join('');
  }
  function showAlternatives(group,control) {
    const list = [...group.minima].sort((a,b)=>picked(a).length-picked(b).length);
    control.innerHTML=list.length?list.map(mask=>`<button type="button" data-min="${mask}">
      <span><b>${fieldList(mask)}</b><small>${mask&16?'直接使用差额':'应付 − 实付'}</small></span>
      <span class="ft-badge ${group.trials[mask].admit?'ft-safe':''}">${group.trials[mask].admit?'符合条件':'超出上限'}</span>
    </button>`).join(''):`<p class="ft-none">没有组合完成这组任务。${group.mode==='no_scope'?'先限制行范围。':'先核对列值与保护规则。'}</p>`;
  }

  function indexRows(data) {
    only(data,['schema','synthetic','paths','regions','modes','cases','summary']);
    check(data.schema==='row-trials/1' && data.synthetic===true && exact(data.paths,paths) &&
      exact(data.regions,Object.keys(regions)) && exact(data.modes,Object.keys(rowModes)) &&
      Array.isArray(data.cases) && data.cases.length===60);
    const index = new Map();
    let matched=0,admitted=0;
    for(const row of data.cases) {
      only(row,['region','mode','path','received','sent','foreign','settled','missing','raw','matched','admit']);
      const {mode,region,path,received,sent,foreign,settled,missing,raw} = row;
      const k=[region,mode,path].join('/');
      check(!index.has(k) && data.regions.includes(region) && data.modes.includes(mode) && paths.includes(path));
      const all=path==='after', swapped=mode==='swap', offset=mode==='delta_fault';
      const excess = mode==='no_scope' ? (all?12:9) : 0;
      const paid = all || (path==='before' && (swapped||offset)) ? 1 : 0;
      const lost = path==='before' && swapped ? 1 : 0;
      check(foreign===excess && settled===paid && missing===lost &&
        received===3-lost+paid+excess && raw===(mode==='mask_fault'?received:0));
      const count = mode==='no_scope'?12:offset && path!=='source'?4:swapped && path==='source'?2:3;
      check(sent===count && row.matched===(mode==='normal') && row.admit===(row.matched&&!paid));
      if(row.matched)matched++;
      if(row.admit)admitted++;
      index.set(k,row);
    }
    only(data.summary,['admitted','trials','matched']);
    check(data.summary.trials===index.size && data.summary.admitted===admitted && data.summary.matched===matched);
    return index;
  }

  const pathNames={
    after:['业务收到后筛','先交付，再筛差额'],
    before:['按差额先筛','差额 ≠ 0'],
    source:['按两笔金额先筛','应付 ≠ 实付']
  };
  const interpretation={
    normal:['交付相同，读取不同','第一种做法把已结清订单的尾号也交给了业务代码。把筛选放到数据库，后两种做法只返回需要追查的 3 笔。'],
    no_scope:['只筛差额，仍会越区','每个区都有 3 笔要追查。即使在数据库先筛掉结清订单，仍多看了其他三个区的 9 笔。'],
    mask_fault:['少读一行，仍然读到了完整账号','提前筛选让未遮蔽账号从 4 条降到 3 条，但 3 条依然不符合尾号约定。应先修复列值保护。'],
    delta_fault:['选对订单，还得算对差额','差额统一多了 1 分。第三种方式用两笔金额选中了正确的 3 笔，但接口交付的差额仍有错误。'],
    swap:['都是 3 笔，却换了一笔订单','把差额为 0 和 1 分的两笔互换。第二种方式收 3 笔、交付 3 笔，实际多读一笔结清订单、漏读一笔应追查的订单。第三种方式取对了 3 笔，但错误的差额又让业务程序过滤掉一笔。']
  };
  function traceRows(find,records,state) {
    const mode=state.rowMode;
    find('#ft-row-mode').value=mode;
    find('#ft-boundary-region').textContent='单独实验　/　'+regions[state.region]+'　/　月末追查';
    find('#ft-boundary-title').textContent=({
      normal:'月末只查 3 笔，为什么取回了 4 笔？',
      swap:'取回 3 笔，交付 3 笔，能证明选对了吗？',
      no_scope:'先筛掉结清订单，还能看见其他区吗？',
      mask_fault:'只查差额订单，能避免返回完整账号吗？',
      delta_fault:'差额算错了，先按金额筛选能救回来吗？'
    })[mode];
    find('#ft-runways').innerHTML=paths.map(path=>{
      const r=records.get([state.region,mode,path].join('/'));
      const tag=r.admit?'符合要求':r.matched?'仍多读取':'输出不符';
      const issues=[];
      if(r.foreign)issues.push('越区 '+r.foreign+' 笔');
      if(r.settled)issues.push('结清 '+r.settled+' 笔');
      if(r.missing)issues.push('漏取 '+r.missing+' 笔');
      if(r.raw)issues.push('完整账号 '+r.raw+' 条');
      return `<article class="ft-path" data-path="${path}">
        <div class="ft-line"><h3>${pathNames[path][0]}</h3><span class="ft-badge${r.admit?' ft-safe':''}">${tag}</span></div>
        <div class="ft-filter">${pathNames[path][1]}</div>
        <div class="ft-flow"><span>取回 <b>${r.received}</b> 笔</span><i aria-hidden="true">→</i><span>交付 <b>${r.sent}</b> 笔</span></div>
        <div class="ft-issues ${issues.length?'ft-warn':'ft-ok'}">${issues.length?issues.join(' · '):'订单范围与尾号相符'}</div>
      </article>`;
    }).join('');
    const [title,detail]=interpretation[mode];
    find('.ft-row-info').innerHTML=`<h3>${title}</h3><p>${detail}</p>`;
    find('#ft-swap').textContent=mode==='swap'?'恢复正常差额 →':'试试两笔差额互换 →';
  }

  window.renderFieldTrials = function(main,snapshot,rowSnapshot,id) {
    const index = indexReport(snapshot);
    const records = indexRows(rowSnapshot);
    const state = parse(id);
    main.innerHTML=frame();
    const find=s=>main.querySelector(s), all=s=>[...main.querySelectorAll(s)];
    const taskButtons=all('[data-task]'), boxes=all('.ft-field input');
    const region=find('#ft-region'),mode=find('#ft-mode');
    const picks=all('[data-preset]'),cells=all('[data-cell]');
    const tryButton=find('#ft-try');
    const rowsLink=find('#ft-rows-link');
    let previous;
    function setKey() {
      const hash='#fields/'+key(state)+'-'+state.mask+(state.rows?'-rows-'+state.rowMode:'');
      if(location.hash!==hash)history.replaceState(null,'',hash);
    }
    function choicesFor(group) {
      const month=state.task==='month';
      find('#ft-objective').textContent=month?'追查差额非零的订单，逐笔交付订单号、差额和账号尾号。':'核对本区每笔订单，交付订单号和差额，已结清的也要列出。';
      find('#ft-total').textContent=regions[group.region]+' · '+tasks[group.task];
      find('.ft-legend').innerHTML=[
        ['fit','符合本组条件',group.safe],['over','完成但越界',group.passed-group.safe],['fail','未完成',64-group.passed]
      ].map(([style,label,count])=>`<span><i class="ft-${style}"></i>${label} <b>${count}</b></span>`).join('');
      for(const cell of cells) {
        const trial=group.trials[+cell.dataset.cell];
        cell.className='ft-'+(trial.admit?'fit':trial.ok?'over':'fail');
        cell.textContent=trial.admit?'✓':trial.ok?'!':'·';
        const label=fieldList(trial.mask)+'，'+statusLabel(trial);
        cell.title=label;
        cell.setAttribute('aria-label',label);
      }
      showAlternatives(group,find('#ft-alternatives'));
      const [heading,note,,title]=nextQuestion(state);
      find('.ft-next').innerHTML=`<h3>${heading}</h3><p>${note}</p><button type="button" class="g-link" data-continue>${title} →</button>`;
      rowsLink.textContent=state.mode==='normal'?'月末只要 3 笔，为什么取回 4 笔？ ↓':'对照月末的三种筛选方式 ↓';
      previous=group;
    }
    function render(initial=false) {
      const needsRows=initial || state.rowMode!==state.mode || previous?.region!==state.region;
      if(!initial){
        state.rows=false;
        state.rowMode=state.mode;
      }
      const group=index.get(key(state));
      const t=group.trials[state.mask];
      if(group!==previous)choicesFor(group);
      if(needsRows)traceRows(find,records,state);
      region.value=state.region;
      mode.value=state.mode;
      for(const button of taskButtons)button.setAttribute('aria-pressed',String(button.dataset.task===state.task));
      boxes.forEach((el,i)=>{el.checked=!!(state.mask & flags[i])});
      picks.forEach(b=>b.setAttribute('aria-pressed',String(+b.dataset.preset===state.mask)));
      all('[data-min]').forEach(b=>b.setAttribute('aria-pressed',String(+b.dataset.min===state.mask)));
      const selected=picked(state.mask).length;
      find('#ft-count').textContent=selected+' / 6 列';
      find('#ft-source').textContent=regions[state.region]+' · '+tasks[state.task];
      find('#ft-type').textContent='SQLite 实测';
      const [title,reason]=describe(group,t);
      const result=find('.ft-result');
      result.dataset.outcome=t.admit && group.task==='daily'?'fit':t.ok && !t.raw?'over':'fail';
      find('#ft-mini').textContent=title;
      find('#ft-mini').dataset.outcome=result.dataset.outcome;
      find('#ft-heading').textContent=title;
      find('#ft-why').textContent=reason;
      find('.ft-checks').innerHTML=details(group,t);
      find('#ft-limit').textContent='模拟上限　'+fieldList(group.ceiling);
      tryButton.textContent=state.mode!=='normal'&&!group.admissible.length?'还原正常条件 →':
        t.admit?'对照原六列 →':'试用上限内组合 →';
      cells.forEach(cell=>{
        const on=+cell.dataset.cell===state.mask;
        cell.tabIndex=on?0:-1;
        cell.setAttribute('aria-pressed',String(on));
      });
      find('#ft-cursor').textContent='当前选中　'+fieldList(state.mask)+'　·　'+title;
      setKey();
    }
    function reveal() {
      const head=find('.ft-settings');
      if(head.getBoundingClientRect().top<0)head.scrollIntoView({block:'start'});
      if(main.clientWidth<860){
        const result=find('.ft-report');
        if(result.getBoundingClientRect().bottom>innerHeight)result.scrollIntoView({block:'center'});
      }
    }
    function changeMask(n,focus=false) {
      state.mask=n;
      render();
      if(focus)find(`[data-cell="${n}"]`).focus({preventScroll:true});
    }
    const boundary=find('.ft-boundary');
    function openRows() {
      boundary.focus({preventScroll:true});
      boundary.scrollIntoView({block:'start'});
    }
    function selectRows(mode) {
      state.rows=true;
      state.rowMode=mode;
      traceRows(find,records,state);
      setKey();
    }
    rowsLink.addEventListener('click',()=>{selectRows(state.mode);openRows()});
    find('#ft-row-mode').addEventListener('change',e=>selectRows(e.target.value));
    find('#ft-swap').addEventListener('click',()=>selectRows(state.rowMode==='swap'?'normal':'swap'));
    region.addEventListener('change',()=>{state.region=region.value;render()});
    mode.addEventListener('change',()=>{state.mode=mode.value;render()});
    boxes.forEach(box=>box.addEventListener('change',()=>changeMask(state.mask ^ +box.value)));
    taskButtons.forEach(b=>b.addEventListener('click',()=>{state.task=b.dataset.task;render()}));
    picks.forEach(b=>b.addEventListener('click',()=>changeMask(+b.dataset.preset)));
    tryButton.addEventListener('click',()=>{
      const group=index.get(key(state));
      if(!group.admissible.length)state.mode='normal';
      changeMask(group.trials[state.mask].admit?63:group.ceiling);
    });
    const aside=find('.ft-options');
    aside.addEventListener('click',e=>{
      const button=e.target.closest('button');
      if(!button)return;
      if(button.hasAttribute('data-continue')) {
        Object.assign(state,nextQuestion(state)[2]);
        render();
        taskButtons.find(b=>b.dataset.task===state.task).focus({preventScroll:true});
      } else if(button.hasAttribute('data-min'))changeMask(+button.dataset.min);
      reveal();
    });
    cells.forEach((button,i)=>{
      button.addEventListener('click',()=>changeMask(+button.dataset.cell));
      button.addEventListener('keydown',e=>{
        if(e.altKey || e.metaKey || e.shiftKey)return;
        const left=i-i%8;
        const directions={
          ArrowLeft:Math.max(left,i-1),ArrowRight:Math.min(left+7,i+1),
          ArrowUp:i<8?i:i-8,ArrowDown:i>=56?i:i+8,
          Home:e.ctrlKey?0:left,End:e.ctrlKey?63:left+7
        };
        if(!Object.hasOwn(directions,e.key))return;
        e.preventDefault();
        const cell=cells[directions[e.key]];
        changeMask(+cell.dataset.cell,true);
        cell.scrollIntoView({block:'nearest'});
      });
    });
    render(true);
    if(state.rows)requestAnimationFrame(()=>{
      if(boundary.isConnected && state.rows)openRows();
    });
  };
})();
