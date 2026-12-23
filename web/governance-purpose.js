(() => {
  'use strict';
  const blank = '------';
  const presets = [
    [blank,'从头核实'], ['1----1','允许与必需'], ['1u---1','证据暂缺'],
    ['1---1-','导出订单'], ['10000-','提前停问'], ['000000','只看汇总'], ['111111','证据冲突']
  ];
  const answers = [['-','待核实'],['1','是'],['0','否'],['u','暂缺']];
  const labels = ['脱敏查单','查看脱敏客户','查手机号原文','导出订单','导出客户'];
  const sources = ['任务单','验收单','渠道清单','回拨派单','文件交接单','数据负责人'];
  const taskInputs = [
    ['board',0,0,'000000'], ['order',1,1,'100000'], ['assist',1,3,'100001'],
    ['identity',3,3,'110001'], ['profile',2,2,'010001'], ['call',6,6,'011101'],
    ['send',18,18,'011011'], ['ship',9,9,'101010']
  ];
  const available = ['http:','https:'].includes(location.protocol) &&
    ['127.0.0.1','localhost','[::1]'].includes(location.hostname);
  const esc = text => String(text).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const same = (a,b) => a === b || (!!a && !!b && typeof a === 'object' && typeof b === 'object' &&
    Array.isArray(a) === Array.isArray(b) && Object.keys(a).length === Object.keys(b).length &&
    Object.keys(a).every(k => Object.hasOwn(b,k) && same(a[k],b[k])));
  const check = value => { if (!value) throw new Error('Inconsistent purpose review snapshot'); };
  const bitCount = v => v.toString(2).split('1').length - 1;
  const items = (rows,mask) => rows.filter((v,i) => mask & (1<<i));
  const update = (code,i,v) => code.slice(0,i) + v + code.slice(i+1);
  const size = (s,mask) => items(s.actions,mask).reduce((n,a)=>n+a.w,0);
  const functions = mask => items(labels,mask).join('、') || '无';
  const roleNames = (s,plan) => items(s.roles,plan).map(r=>esc(r.title)).join(' ＋ ') || '不新增角色';
  const net = (s,plan) => items(s.roles,plan).reduce((mask,r)=>mask | r.rights,0);
  const cost = (s,plan) => size(s,net(s,plan));

  // The employee's existing access and audit stay fixed across the eight tickets.
  function checkInputs(s,g) {
    check(s.schema === 'purpose-review/1' && s.synthetic === true && g.synthetic === true &&
      s.as_of === '2026-12-13' && s.as_of === g.company.as_of && s.person === 'E101' &&
      s.kept === 3 && typeof s.fingerprint === 'string' && /^[a-f0-9]{64}$/.test(s.fingerprint));
    const {people,actions,roles} = g.company;
    const p = people.E101, grant = p.grants[0], log = p.audit[0], held = p.effective[0];
    check(p.id === s.person && p.name === '林澄' && p.job === '订单客服' && p.region === 'east' &&
      p.status === 'active' && p.grants.length === 1 && grant.id === 'E101-G1' &&
      grant.role === 'board' && grant.path === '华东看板组' && grant.active === true &&
      same(grant.areas,['east']) && grant.start <= 0 && grant.end >= 1 &&
      p.audit.length === 1 && log.id === 'E101-A1' && log.result === 'success' &&
      log.action === 'order_summary' && log.region === 'east' && log.date === '2026-12-12' &&
      p.effective.length === 1 && held.action === log.action && held.region === 'east' &&
      held.sources.length === 1 && held.sources[0].grant === grant.id &&
      same(held.fields,actions.order_summary.fields) && same(log.fields,held.fields));
    const fields = {
      order_lookup:'order_masked order_id region phone state case_status service',
      contact_masked:'customer_masked customer_id region phone tier',
      phone_plain:'customer customer_id phone',
      order_export:'order_export_file order_id region phone amount_minor',
      contact_export:'customer_export_file customer_id region phone email',
      order_summary:'order_summary_board region order_count gross_minor'
    };
    const ids = Object.keys(fields);
    const catalogFields = new Map(g.catalog.fields.map(f=>[f.id,f]));
    const projections = {};
    check(s.actions.length === 5 && s.roles.length === 7 && s.questions.length === 6 && s.tasks.length === 8);
    ids.forEach((key,i)=>{
      const [asset,...names] = fields[key].split(' '), action = actions[key];
      const exported = key.endsWith('_export');
      check(action.id === key && action.complete === true && !action.issues.length && action.asset === asset &&
        action.operation === (exported ? 'export' : 'view') && action.external === exported &&
        action.exposure === ['masked','masked','plain','plain','plain','aggregate'][i] &&
        !g.company.protection[key].length &&
        same([...action.fields].sort(),names.map(name=>asset+'.'+name).sort()));
      projections[key] = action.fields.map(id=>{
        const field = catalogFields.get(id);
        check(field.complete === true && field.asset===asset && field.actions.includes(key) &&
          typeof field.title==='string' && field.title.length && !field.issues.length);
        return esc(field.title);
      });
      if (i<5) check(same(s.actions[i],{bit:1<<i,id:key,w:names.length,title:action.title}));
    });
    check(roles.board.complete === true && same(roles.board.effective,['order_summary']));
    const catalog = ['orders','contacts','service','callback','customer_ops','order_admin','export_only'];
    catalog.forEach((id,i)=>{
      const rights = [1,2,3,6,18,13,8][i];
      if (i<6) check(roles[id].complete === true &&
        same([...roles[id].effective].sort(),items(ids,rights | ([2,5].includes(i)?32:0)).sort()));
      check(same(s.roles[i],{id,bit:1<<i,rights,title:i<6?roles[id].title:'订单单独导出'}));
    });
    sources.forEach((source,i)=>{
      const q = s.questions[i];
      check(q.id === i && q.source === source && typeof q.title === 'string' && q.title.endsWith('？'));
    });
    taskInputs.forEach(([id,required,allowed,signs],i)=>{
      const t = s.tasks[i];
      check(t.id === id && t.required === required && t.allowed === allowed && t.signs === signs &&
        typeof t.title === 'string' && t.title.length);
    });
    return projections;
  }

  // Check even unselected groups. A broken alternative would change the next question.
  function checkGroups(s,groups,masks,n) {
    const plans = Array.from({length:n},(_,id)=>{
      const rights = net(s,id);
      const fits = s.tasks.reduce((mask,t,i) =>
        t.required & ~rights || rights & ~t.allowed ? mask : mask | (1<<i),0);
      return {id,fits,weight:size(s,rights),roles:bitCount(id)};
    }).sort((a,b)=>a.weight-b.weight || a.roles-b.roles || a.id-b.id);
    const best = s.tasks.map((_,i)=>plans.find(p=>p.fits & (1<<i)));
    const blocked = best.reduce((v,p,i)=>p ? v : v | (1<<i),0);
    check(Object.keys(groups).length === masks.size);
    for (const mask of masks) {
      const tasks = items(s.tasks,mask);
      const lower = tasks.reduce((v,t)=>v | t.required,0);
      const upper = tasks.reduce((v,t)=>v & t.allowed,mask ? 31 : 0);
      const plan = mask ? plans.find(p=>(mask & p.fits)===mask) : null;
      const safe = plan?.id ?? null;
      const least = plan && items(best,mask).every(p=>p.weight===plan.weight && p.roles===plan.roles) ? safe : null;
      const kind = !mask ? 'conflict' : (blocked & mask) === mask ? 'redesign' : least === null ? 'ask' : 'ready';
      check(same(groups[mask],{lower,upper,blocked:blocked & mask,safe,least,kind}));
    }
  }

  function checkStudy(s,g) {
    const projections = checkInputs(s,g);
    const yes = sources.map((_,q)=>s.tasks.reduce((m,t,i)=>t.signs[q]==='1' ? m | (1<<i) : m,0));
    const codes = Object.keys(s.states), masks = new Set();
    check(codes.length === 4096);
    for (const code of codes) {
      check(/^[-u01]{6}$/.test(code));
      const mask = [...code].reduce((m,v,i)=>v==='1' ? m & yes[i] : v==='0' ? m & ~yes[i] : m,255);
      check(s.states[code][0] === mask);
      masks.add(mask);
    }
    const groups = s.modes.current.groups;
    checkGroups(s,groups,masks,64);
    checkGroups(s,s.modes.split.groups,masks,128);

    // A fixed questionnaire works if every reachable answer group can stop.
    const subsets = Array.from({length:64},(_,i)=>i).sort((a,b)=>bitCount(a)-bitCount(b));
    const memo = new Map();
    function resolves(mask,subset) {
      if (groups[mask].kind !== 'ask') return true;
      if (!subset) return false;
      const key = mask*64+subset;
      if (!memo.has(key)) {
        const first = subset & -subset, split = yes[Math.log2(first)];
        memo.set(key,resolves(mask & split,subset ^ first) && resolves(mask & ~split,subset ^ first));
      }
      return memo.get(key);
    }
    function fixedSet(mask,code) {
      const open = [...code].reduce((m,v,i)=>v==='-' ? m | (1<<i) : m,0);
      return subsets.find(k=>!(k & ~open) && resolves(mask,k));
    }
    for (const code of codes) {
      const [mask] = s.states[code];
      const ask = groups[mask].kind === 'ask';
      let depth = ask || !mask ? null : 0, next = null;
      if (ask) for (let i=0;i<6;i++) {
        if (code[i]!=='-' || !(mask & yes[i]) || !(mask & ~yes[i])) continue;
        const a = s.states[update(code,i,'1')][1], b = s.states[update(code,i,'0')][1];
        if (a === null || b === null) continue;
        const d = 1+Math.max(a,b);
        if (depth===null || depth>d) { depth=d; next=i; }
      }
      const fixed = mask ? fixedSet(mask,code) : undefined;
      check(same(s.states[code],[mask,depth,next,fixed===undefined ? null : bitCount(fixed)]));
    }
    return {fixedSet,projections};
  }

  // Find a short, concrete explanation for an inconsistent or incomplete record.
  function evidenceSubset(s,code,conflict) {
    const possible = [...code].reduce((m,v,i)=>
      (conflict ? v==='1' || v==='0' : v==='u') ? m | (1<<i) : m,0);
    for (let n=1;n<=6;n++) for (let set=1;set<64;set++) {
      if (set & ~possible || bitCount(set)!==n) continue;
      const sample = [...code].map((v,i)=>
        Boolean(set & (1<<i)) === conflict ? v : '-').join('');
      const [mask,depth] = s.states[sample];
      if (conflict ? !mask : depth!==null) return items(s.questions,set);
    }
    return [];
  }

  const icons = {
    reset:'<path d="M3 5v6h6M4 10a8 8 0 1 1 1 7"/>',
    file:'<path d="M13 3H5v18h14V9zM13 3v6h6M9 13h6m-6 4h4"/>',
    ok:'<path d="m4 12 5 5 11-11"/>', no:'<path d="m6 6 12 12M6 18 18 6"/>',
    hold:'<path d="M9 9a3 3 0 1 1 4 3c-1 .5-1 .5-1 2m0 3v.1"/><circle cx="12" cy="12" r="9"/>',
    stop:'<path d="M3 8l5-5h8l5 5v8l-5 5H8l-5-5zM12 8v5m0 3v.1"/>',
    up:'<path d="m5 11 7-7 7 7M12 4v16"/>'
  };
  const icon = id => `<svg aria-hidden="true" class="gov-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${icons[id]}</svg>`;
  const prompt = (type,source) => `<div class="pr-source">${icon(type)}${source}</div>`;
  const jump = (action,label) => `<button type="button" class="pr-jump" ${action}>${label} <span aria-hidden="true">→</span></button>`;
  const extraFour = '「客服综合岗」能覆盖两种任务，共加 10 项。若只需查单，6 项就够，多出的 4 项都用于查看脱敏客户档案。';
  const guide = {
    '------':['跟练 1','假设任务单要求逐笔查单，试选“是”。'],
    '1-----':['跟练 2','假设验收不要求逐人核实客户，试选“否”。'],
    '10----':['跟练 3','假设不用回拨或下载，试选“否”。'],
    '1----1':['已核实','要逐笔查单，负责人也允许查看脱敏客户档案。']
  };

  function reason({s,mask,group,code}) {
    if (code===blank) return '只看汇总可以不增权，逐笔查单至少要加 6 项。岗位和昨天的操作记录无法回答今天要做哪一种。';
    if (group.safe!==null) return extraFour;
    const candidates = items(s.tasks,mask);
    const feature = items(s.actions,group.lower & ~group.upper)[0];
    const needs = candidates.find(t=>t.required & feature.bit);
    const excludes = candidates.find(t=>!(t.allowed & feature.bit));
    return `「${esc(needs.title)}」需要${esc(feature.title)}，「${esc(excludes.title)}」却不允许。现在还没有两边都可用的方案。`;
  }

  function ask(ctx) {
    const {s,code,mask,group,next,depth,fixed} = ctx;
    if (next===null) {
      const missing = evidenceSubset(s,code,false);
      return `${prompt('hold','暂缓送审 · 证据暂缺')}<h2>先补${missing.map(q=>q.source).join('、')}</h2>
        <p>${group.safe!==null ? extraFour : '只问其余待核实的问题，无法保证找出共同最小方案或确认目录无解。'}</p>
        <p>暂缺不能当作“否”。拿到依据后，再把对应的记录改为“是”或“否”。</p>
        ${jump('data-edit="'+missing[0].id+'"','去补'+missing[0].source)}`;
    }
    const question = s.questions[next], step = guide[code];
    return `${prompt('file',(code===blank ? '先核实' : '下一份证据')+' · '+question.source)}
      <h2>${esc(question.title)}</h2><p>${reason(ctx)}</p>
      ${step ? `<div class="pr-step"><b>${step[0]}</b><span>${step[1]}</span></div>` : ''}
      <div class="pr-answer" role="group" aria-label="${question.source}的核实结果">
        ${[['1','ok','是'],['0','no','否'],['u','hold','暂缺']].map(([v,id,name])=>{
          const n = bitCount(s.states[update(code,next,v)][0]);
          return `<button type="button" data-answer="${v}"><b>${icon(id)}${name}</b>
            <small>${v==='u' ? '保留' : '剩'} ${n} 种任务</small></button>`;
        }).join('')}
      </div>
      <div class="pr-depth"><span>若后续都能核实</span>
        <span>逐步追问最多 <b>${depth}</b> 题</span><span>一次列齐至少 <b>${fixed}</b> 题</span>
      </div>`;
  }

  function decision(ctx) {
    const {s,mask,code,group} = ctx;
    if (group.kind==='ask') return ask(ctx);
    if (group.kind==='conflict') {
      const subset = evidenceSubset(s,code,true);
      const facts = subset.map(q=>q.source+'为“'+(code[q.id]==='1'?'是':'否')+'”').join('、');
      return `${prompt('stop','证据冲突 · 停止判断')}<h2>没有任务符合这些答案</h2>
        <p>在预设的 8 种任务里，没有一种同时满足${facts}。</p>
        <p>先核对这几份记录。若实际工作跨了多种任务，或超出预设范围，请转人工复核。</p>
        ${jump('data-edit="'+subset[0].id+'"','核对冲突记录')}`;
    }
    if (group.kind==='redesign') return `${prompt('stop','现有目录无解 · 暂缓送审')}
      <h2>导出订单会多带 2 项权限</h2>
      <p>交付订单明细需要脱敏查单 6 项、导出订单 4 项。唯一能导出的「订单管理」还会开通查手机号原文，超出许可范围。</p>
      <p>试试另一份角色目录，看看能否保留导出，去掉独立查询入口。</p>
      ${jump('data-alternate','试用有独立导出的目录')}`;
    const plan = group.least;
    const why = !plan ? '林澄只看汇总，已有经营看板 3 项已够用。原授权照常保留。' :
      mask===6 ? '即使还分不清两种任务，只加脱敏查单对两者都最小。是否允许辅查客户不影响结果，可以停问。' :
      mask===128 ? '脱敏查单 6 项，导出订单 4 项。文件仍含手机号，但不再额外开通查手机号原文的独立入口。' :
      `「${esc(items(s.tasks,mask)[0].title)}」只需${functions(net(s,plan))}。${mask===4 ? '允许辅查客户，不代表必须提供这 4 项权限。' : ''}`;
    return `${prompt('ok','可以停问 · 候选方案待人工审核')}
      <h2>${roleNames(s,plan)}</h2>
      <div class="pr-total">净新增 <b>${cost(s,plan)}</b> 项</div>
      <p>${why}</p>
      ${mask===8 ? '<p>订单只读加客户核对也能做到。客服综合岗覆盖相同的 10 项，只需新增一个角色。</p>' : ''}
      <p>${code==='100---' ? '跟练完成。' : ''}此演练不会开通权限。</p>
      ${mask===128 ? jump('data-alternate','对照现有目录') : jump('data-proof','查看推算依据')}`;
  }

  function matrix({s,mode,code,mask}) {
    const groups = s.modes[mode].groups;
    return `<div class="pr-bar"><h2>还可能做什么？<span>${bitCount(mask)} / 8</span></h2>
        <div class="pr-switch" role="group" aria-label="切换角色目录">
          <button type="button" data-directory="current" aria-pressed="${mode==='current'}">现有目录</button>
          <button type="button" data-directory="split" aria-pressed="${mode==='split'}">有独立导出</button>
        </div></div>
      <div class="pr-grid pr-title" aria-hidden="true"><span>展开看依据</span>
        <span><i></i>必需<i></i>可选</span><span>最少新增</span></div>
      ${s.tasks.map((t,i)=>{
        const key = 1<<i, live = !!(mask & key), plan = groups[key].least;
        const n = size(s,t.required), max = size(s,t.allowed);
        const q = s.questions.find(({id})=>['1','0'].includes(code[id]) && code[id]!==t.signs[id]);
        const note = live ? '' : `已排除。这项任务在${q.source}上应答“${t.signs[q.id]==='1'?'是':'否'}”，与记录不符。`;
        const path = plan===null ? '「订单管理」会多带查手机号原文 2 项，目录无解。' :
          `按此任务单独算，${roleNames(s,plan)}，净新增 ${cost(s,plan)} 项。`;
        return `<details name="pr-task" data-task="${t.id}" data-possible="${live}">
          <summary class="pr-grid"><span>${esc(t.title)}</span>
            <span class="pr-units" aria-hidden="true">${Array.from({length:10},(_,j)=>
              `<i class="${j<n?'pr-required':j<max?'pr-optional':''}"></i>`).join('')}</span>
            <span class="${live && plan===null ? 'pr-alert' : ''}">${!live ? '已排除' : plan===null ? '无解' : cost(s,plan)+' 项'}</span>
          </summary><div>${note ? `<p>${note}</p>` : ''}<p>必需 · ${functions(t.required)}${n ? '，共 '+n+' 项' : ''}。
            ${max>n ? '可选 · '+functions(t.allowed & ~t.required)+' '+(max-n)+' 项。' : ''}${path}</p>
          <p>本任务的预设答案按下方证据顺序为 ${[...t.signs].map(v=>v==='1'?'是':'否').join('、')}。</p></div>
        </details>`;
      }).join('')}
      <p class="pr-caption">每格 1 项，按华东的一种操作与一个字段计。</p>`;
  }

  function worksheet({s,code,next}) {
    const complete = [...code].filter(v=>v==='0' || v==='1').length;
    return `<div class="pr-bar"><h2>核实记录<span>已核 ${complete} / 6</span></h2>
      <button type="button" class="g-link" data-result>看当前判断 ${icon('up')}</button></div>
      <p>每一项都可以改。只有核实过的“是”和“否”会排除任务。选“暂缺”会保留可能性，先跳过这道题。</p>
      <div class="pr-records">${s.questions.map(({id,source,title})=>
        `<label data-value="${code[id]}"><span><b>${source}</b>${id===next ? '<em>建议下一步</em>' : ''}
          <span>${esc(title)}</span></span>
          <select data-question="${id}" aria-label="${source} · ${esc(title)}">${answers.map(([v,label])=>
            `<option value="${v}"${code[id]===v?' selected':''}>${label}</option>`).join('')}</select></label>`
      ).join('')}</div>`;
  }

  function proof({s,mode,mask,code,depth,fixed,group,fixedSet}) {
    const choices = mode==='split' ? s.roles : s.roles.slice(0,6);
    const fixedSources = fixed ? items(sources,fixedSet(mask,code)).join('、') : '';
    const common = group.safe===null ? '无' : roleNames(s,group.safe)+' · '+cost(s,group.safe)+' 项';
    return `<summary>为什么得出这个判断？<span>${choices.length} 个角色 · ${1<<choices.length} 种组合</span></summary>
      <div class="pr-body">
        <h3>把剩余任务放在一起看</h3>
        ${!mask ? '<p>所有任务都被排除，先核实证据。此时无法计算共同权限。</p>' : `
          <dl><div><dt>合起来必须覆盖</dt><dd>${functions(group.lower)}</dd></div>
            <div><dt>每种任务都允许</dt><dd>${functions(group.upper)}</dd></div>
            <div><dt>共同可行</dt><dd>${common}</dd></div>
            <div><dt>共同最小</dt><dd>${group.least===null ? '无' : common}</dd></div>
          </dl>
          <p>共同可行要求每一种任务都做得成，又都不越界。共同最小还要求这套方案对每种任务都最省。0 项表示不用加权限，“无”表示找不到这样的组合。</p>
          ${group.blocked ? '<p>现有目录无法单独满足「交付订单明细」，即使把其他角色叠上去，也去不掉多带的手机号原文查询。</p>' : ''}`}
        ${depth ? `<h3>逐题追问与一次列齐</h3>
          <p>假设接下来每题都能核实。按答案选下一题，最坏还要问 ${depth} 题。若现在就列好清单，至少要问 ${fixed} 题，例如${fixedSources}。</p>
          <p>逐题追问时，分别计算“是”和“否”之后还需几题，比较两边较大的数。优先选择能把这个数降到最低的问题，同分取核实记录中靠前的一项。能确定共同最小方案，或每种任务单独都无解时就停问。</p>` : ''}
        <h3>按角色算净新增</h3>
        <div class="pr-roles">${choices.map(r=>`<div><b>${esc(r.title)}</b><span>${functions(r.rights)}</span>
          <strong>${size(s,r.rights)} 项</strong></div>`).join('')}</div>
        <p>列出所有角色组合，包含一个都不加。合并直接和继承的功能，扣除已持看板。先选新增项数最少的，再选新增角色数最少的，仍相同则按预设角色编号组合取较小值。</p>
        <p>只比较本次预设范围内可用且资料齐全的角色。“有独立导出”是假设目录中已有「订单单独导出」，只增添导出订单 4 项。</p>
      </div>`;
  }

  function scenario(s,projections) {
    return `<summary>哪些是已有记录，哪些是演练假设？</summary><div class="pr-body">
      <h3>合成组织快照 · ${s.as_of}</h3>
      <p>人事档案 E101 显示林澄是客户服务部的华东订单客服。授权记录 E101-G1 来自华东看板组，今天全天有效。操作记录 E101-A1 显示林澄昨天成功查看了华东经营看板。</p>
      <p>经营看板包含${projections.order_summary.join('、')}。这 3 项今天另有批准，固定保留。</p>
      <h3>华东范围内的新增功能与字段</h3>
      <div class="pr-roles">${s.actions.map(a=>`<div><b>${esc(a.title)}</b>
        <span>${projections[a.id].join('、')}</span><strong>${a.w} 项</strong></div>`).join('')}</div>
      <p>查询和导出即使涉及同名字段，也按不同操作分别计算。两种导出文件都含手机号原文，独立查询手机号原文仍需另一项功能。<a class="g-link" href="#map/customer.phone">追踪手机号 →</a></p>
      <h3>新工单的假设</h3>
      <p>8 个样本沿用同一份人事、授权和操作记录。研究预设 8 种互斥的任务，每次只做其中一种。每种任务的必需功能、许可上限和 6 个答案也由研究预设。已有岗位、职责和历史访问都不代填答案。</p>
      <p>问题要分别向对应来源核实。任务数量不代表概率。遇到额外任务、同时承担多项任务或证据冲突，应交人工复核。此页只做合成演练，不签发角色、不改变权限。</p>
      <a class="g-link" href="#person/E101">核对林澄的原有记录 →</a>
    </div>`;
  }

  async function verify(root,{s,mode,code,state,group}) {
    const button = root.querySelector('[data-verify]'), output = root.querySelector('#pr-verified');
    function report(status,text) {
      output.dataset.status = status;
      output.textContent = text;
    }
    button.disabled = true;
    const query = {mode,answers:code,fingerprint:s.fingerprint};
    const expected = {schema:'purpose-check/1',synthetic:true,dry_run:true,...query,state,group,effects:[]};
    report('pending','正在本机核对答案、候选任务与角色组合…');
    try {
      const response = await fetch('/api/governance/purpose',{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(query),
        mode:'same-origin',redirect:'error',cache:'no-store',signal:AbortSignal.timeout(10000)
      });
      if (response.status===409) report('stale','快照已变化，请刷新后重新核对。');
      else if (response.status!==200) report('error','本机暂时无法复算。已保留当前试算结果，请稍后重试。');
      else if (!same(await response.json(),expected)) report('error','本机结果与页面不一致，请刷新后重新核对。');
      else report('ok','本机复算一致。仅核对本次模拟，未变更权限。');
    } catch {
      report('error','未取得有效复算结果。已保留当前试算结果，请稍后重试。');
    } finally {
      button.disabled = false;
    }
  }

  window.renderPurposeReview = (main,id) => {
    const s = structuredClone(window.PURPOSE_REVIEW);
    const {fixedSet,projections} = checkStudy(s,window.GOVERNANCE);
    const root = document.createElement('section');
    root.id = 'purpose-review';
    const find = selector=>root.querySelector(selector);
    let warned = !!id && !/^(current|split)~[-u01]{6}$/.test(id);
    let [mode,code] = !id || warned ? ['current',blank] : id.split('~');
    let ctx;
    const route = ()=>'#clarify/'+mode+'~'+code;
    function focus(selector,bring=false) {
      const el = find(selector);
      el.focus({preventScroll:true});
      const box = el.getBoundingClientRect();
      if (bring) el.scrollIntoView({block:el.matches('select') ? 'center' : 'start'});
      else if (box.top<0 || box.bottom>innerHeight) el.scrollIntoView({block:'nearest'});
    }
    function draw() {
      const state = s.states[code], [mask,depth,next,fixed] = state;
      const group = s.modes[mode].groups[mask];
      ctx = {s,mode,code,state,mask,depth,next,fixed,group,fixedSet};
      Object.assign(root.dataset,{mode,answers:code,mask,depth,next,fixed,...group});
      const proofOpen = find('#pr-proof')?.open, infoOpen = find('#pr-info')?.open;
      document.title = '核实任务依据 · 林澄的售后工单 · Access Risk';
      root.innerHTML = `<header class="g-page-top">
          <div><h1>工单只写了“支援售后”，<span>该加什么权限？</span></h1>
            <p><a class="g-link" href="#person/E101">林澄 · E101</a>　华东订单客服。昨天用过经营看板，今天保留这 3 项，只算新增。</p></div>
          <button type="button" class="g-btn" data-reset>${icon('reset')}重新开始</button></header>
        ${warned ? '<p class="pr-invalid" role="alert">未识别完整的练习链接，已恢复为现有目录，所有问题待核实。</p>' : ''}
        <div class="pr-samples" role="group" aria-label="直接切换练习">
          ${presets.map(([v,title])=>`<button type="button" data-case="${v}" aria-pressed="${code===v}">${title}</button>`).join('')}</div>
        <div class="pr-columns">
          <section id="pr-decision" tabindex="-1" aria-label="当前判断" aria-live="polite">
            ${decision(ctx)}
          </section>
          <section class="g-panel pr-matrix">${matrix(ctx)}</section>
        </div>
        <section class="g-panel pr-evidence">${worksheet(ctx)}</section>
        <div class="pr-check">
          <span>合成练习 · 华东当日 · 8 种任务只取其一 · 不自动授权</span>
          ${available ? '<button type="button" class="g-btn" data-verify>本机只读复算</button>' : '<span>离线演练 · 仅本页试算</span>'}
          <p id="pr-verified" role="status" data-status="idle"></p>
        </div>
        <details id="pr-proof" class="g-panel" ${proofOpen?'open':''}>${proof(ctx)}</details>
        <details id="pr-info" class="g-panel" ${infoOpen?'open':''}>${scenario(s,projections)}</details>
        <footer><a class="g-link" href="#request/wide">← 回到开通前审核</a>
          <a class="g-link" href="#research">方法与实验 →</a></footer>`;
    }
    function choose(directory,value,selector='#pr-decision') {
      mode=directory; code=value; warned=false;
      if (location.hash!==route()) history.pushState(null,'',route());
      draw();
      focus(selector);
    }
    root.addEventListener('change',event=>{
      const select = event.target.closest('select[data-question]');
      if (!select) return;
      const i = Number(select.dataset.question);
      choose(mode,update(code,i,select.value),`[data-question="${i}"]`);
    });
    root.addEventListener('click',event=>{
      const btn = event.target.closest('button');
      if (!btn) return;
      const d = btn.dataset;
      if ('answer' in d) choose(mode,update(code,ctx.next,d.answer));
      else if ('edit' in d) focus(`[data-question="${d.edit}"]`,true);
      else if ('result' in d) focus('#pr-decision',true);
      else if ('reset' in d) choose('current',blank);
      else if ('alternate' in d) choose(mode==='current'?'split':'current',code);
      else if ('case' in d) choose(mode,d.case,`[data-case="${d.case}"]`);
      else if ('directory' in d) choose(d.directory,code,`[data-directory="${d.directory}"]`);
      else if ('proof' in d) {
        find('#pr-proof').open=true;
        focus('#pr-proof summary',true);
      }
      else if ('verify' in d && available) verify(root,ctx);
    });
    if (location.hash!==route()) history.replaceState(null,'',route());
    draw();
    main.replaceChildren(root);
  };
})();
