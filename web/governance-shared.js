/* Model one shared role and only its East China assignments. */
(() => {
  'use strict';
  const features = [
    [1, '脱敏查单', 'order_lookup', 6, '继承'],
    [2, '经营看板', 'order_summary', 3, '继承'],
    [4, '导出订单', 'order_export', 4, '直接'],
    [8, '查手机号原文', 'phone_plain', 2, '直接']
  ];
  const cases = {
    base: {
      name: '现有 8 人', note: '调岗、离职各 1 人',
      context: '6 名客服只需脱敏查单，允许看经营看板。调岗和离职的两人都不再需要华东权限。',
      quiz: '只删导出和手机号查询，谁还越界？',
      choices: ['无人', '调岗和离职两人', '6 名客服'], correct: 1, show: '3-raw',
      why: '两人仍能查华东订单和看板，还要撤掉他们的华东入口。'
    },
    duty: {
      name: '新增 1 人', note: '复核员还要导出',
      context: '新增复核员 E901 需要查单和导出。只有共享角色能提供导出，但 6 名客服都不能导出。',
      quiz: '沿用 8 人的只读方案，谁会缺权限？',
      choices: ['没人受影响', '6 名客服', '新复核员'], correct: 2, show: 'reused',
      why: '共享角色只剩查单，E901 从第 1 天就缺导出。'
    },
    split: {
      name: '可单独授权', note: '另有「仅导出订单」',
      context: '仍是这 9 人。现在可以单独给 E901 加「仅导出订单」，不用让 6 名客服也能导出。',
      quiz: '想去掉所有可选权限，至少几名客服要换掉共享角色？',
      choices: ['0 人', '1 人', '6 人'], correct: 0, show: 'least',
      why: '大家共用查单，额外的导出只给 E901。6 名客服都不用换角色。'
    },
    expiry: {
      name: '临时授权到期', note: '额外的导出只保 3 天',
      context: 'E901 需要连续 30 天查单和导出。独立的导出授权只在前 3 天有效，无法续期。',
      quiz: '沿用 8 人的只读方案，E901 从哪天开始缺导出？',
      choices: ['第 1 天', '第 4 天', '一直能导出'], correct: 1, show: 'reused',
      why: '头 3 天临时授权补上了导出。到期后还差 27 天。'
    }
  };
  const names = {
    original: '维持现状', off: '全员撤下', local: '只调个人', cheap: '改动最少',
    least: '可选最少', reused: '沿用旧方案'
  };
  const modes = {raw: '不调个人', cheap: '优先少改动', least: '优先少留可选'};
  const metrics = {outside: '越界', missing: '缺口', optional: '可选'};
  const ids = ['E103','E105','E106','E107','E108','E109','E110','E111'];
  const esc = s => String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const fmt = n => n.toLocaleString('zh-CN');
  const active = mask => features.filter(([bit]) => mask & bit);
  const describe = mask => active(mask).map(([,name]) => name).join('、') || '无';
  const count = mask => active(mask).reduce((n,f) => n + f[3], 0);
  const sum = (rows,fn) => rows.reduce((total,row) => total + fn(row), 0);
  const equal = (a,b) => a === b || (!!a && !!b && typeof a === 'object' && typeof b === 'object' &&
    Array.isArray(a) === Array.isArray(b) && Object.keys(a).length === Object.keys(b).length &&
    Object.keys(a).every(k => Object.hasOwn(b,k) && equal(a[k],b[k])));
  const ensure = ok => { if (!ok) throw new Error('Invalid shared role snapshot'); };
  const tally = (person,actual) => ({
    outside: count(actual & ~person.allowed), missing: count(person.required & ~actual),
    optional: count(actual & person.allowed & ~person.required)
  });
  const edits = plan => [
    4 - active(plan.mask).length, sum(plan.rows,r => Number(!r.keep)), sum(plan.rows,r => active(r.add).length)
  ];

  // Validate every day's coverage from the bindings, including the temporary export path.
  function checkPlan(sample,plan,mask,mustPass = false) {
    ensure(plan.mask === mask && Array.isArray(plan.rows) && plan.rows.length === sample.people.length);
    const totals = {outside: 0, missing: 0, optional: 0};
    let first = null;
    plan.rows.forEach((r,i) => {
      const p = sample.people[i];
      ensure(r.id === p.id && typeof r.keep === 'boolean' &&
        Number.isInteger(r.add) && r.add >= 0 && r.add <= (sample.key === 'split' ? 7 : 3));
      const end = (r.keep ? mask : 0) | r.add;
      const start = end | (p.backup ? 4 : 0);
      const early = tally(p,start), late = tally(p,end);
      ensure(r.start === start && r.end === end &&
        r.first === (early.missing ? 1 : late.missing ? p.backup + 1 : null));
      if (r.first && (!first || r.first < first)) first = r.first;
      for (const k in totals) {
        ensure(r[k] === early[k] * p.backup + late[k] * (30 - p.backup));
        totals[k] += r[k];
      }
    });
    ensure(plan.first === first && plan.edits === edits(plan).reduce((a,b) => a + b) &&
      Object.keys(totals).every(k => plan[k] === totals[k]));
    if (mustPass) ensure(!plan.outside && !plan.missing);
  }

  function check(study,gov) {
    ensure(study?.schema === 'shared-role/1' && study.synthetic === true && gov?.synthetic === true &&
      study.as_of === '2026-12-13' && study.as_of === gov.company.as_of && study.horizon === 30 &&
      Array.isArray(study.cases) && study.cases.length === 4);
    const {people,roles,actions,duties} = gov.company;
    const projections = {
      order_lookup: 'order_masked order_id region phone state case_status service',
      order_summary: 'order_summary_board region order_count gross_minor',
      order_export: 'order_export_file order_id region phone amount_minor',
      phone_plain: 'customer customer_id phone'
    };
    for (const [,,key,n] of features) {
      const [asset,...fields] = projections[key].split(' ');
      const a = actions[key];
      ensure(a.id === key && a.asset === asset && a.complete && !a.issues.length && a.fields.length === n &&
        equal([...a.fields].sort(),fields.map(k => asset + '.' + k).sort()));
    }
    for (const [id,direct,parents] of [
      ['order_admin',['order_export','phone_plain'],['orders','board']],
      ['orders',['order_lookup'],[]], ['board',['order_summary'],[]]
    ]) {
      const role = roles[id];
      const effective = id === 'order_admin' ? Object.keys(projections).sort() : direct;
      ensure(role.complete && equal(role.actions,direct) && equal(role.includes,parents) &&
        equal([...role.effective].sort(),effective));
    }
    ensure(Object.values(roles).every(role => !role.includes.includes('order_admin')) &&
      equal(duties.track.needs,['order_lookup']) && equal(duties.track.optional,['order_summary']) &&
      !duties.ended.needs.length && !duties.ended.optional.length && !people.E901);
    const sources = {};
    for (const [id,person] of Object.entries(people)) {
      const grants = person.grants.filter(g => g.end > 0 && g.start < 30);
      const east = grants.filter(g => g.role === 'order_admin');
      if (!east.length) continue;
      const moved = id === 'E108', left = id === 'E109';
      ensure(ids.includes(id) && person.id === id && person.name && east.length === 1 &&
        person.region === (moved ? 'south' : 'east') && person.status === (moved ? 'moved' : left ? 'left' : 'active') &&
        person.duty === (left ? 'ended' : 'track') && equal(east[0].areas,['east']) &&
        grants.every(g => g.active === true && g.start <= 0 && g.end >= 30 && g.path && g.id) &&
        grants.length === (moved ? 2 : 1));
      if (moved) ensure(grants.some(g => g.role === 'orders' && equal(g.areas,['south']) && g.id !== east[0].id));
      sources[id] = {name:person.name, path:east[0].path, id:east[0].id};
    }
    ensure(equal(Object.keys(sources).sort(),ids));
    study.cases.forEach((sample,i) => {
      const {key,people:members,plans,templates} = sample;
      ensure(key === Object.keys(cases)[i] && /^[a-f0-9]{64}$/.test(sample.fingerprint) &&
        Array.isArray(members) && members.length === (i ? 9 : 8) && Array.isArray(templates) && templates.length === 15);
      members.forEach((p,j) => {
        const id = ids[j] || 'E901';
        const kind = {E108:'moved',E109:'left',E901:'dispatcher'}[id] || 'service';
        const required = kind === 'dispatcher' ? 5 : kind === 'service' ? 1 : 0;
        ensure(equal(p,{id,kind,required,allowed: required ? required | 2 : 0,
          backup: key === 'expiry' && id === 'E901' ? 3 : 0}));
      });
      templates.forEach((t,j) => {
        const mask = j + 1;
        ensure(t.mask === mask);
        checkPlan(sample,t.raw,mask);
        ensure(t.raw.rows.every(r => r.keep && !r.add));
        // Without an independent export role, the dispatcher must retain export without plain lookup.
        const feasible = key === 'base' || key === 'split' || (mask & 12) === 4;
        for (const m of ['cheap','least']) {
          if (feasible) checkPlan(sample,t[m],mask,true);
          else ensure(t[m] === null);
        }
      });
      ensure(equal(plans.original,templates[14].raw) && equal(plans.local,templates[14].cheap));
      for (const m of ['cheap','least']) {
        const [a,b] = m === 'cheap' ? ['edits','optional'] : ['optional','edits'];
        const best = templates.map(t => t[m]).filter(Boolean).sort((x,y) =>
          x[a] - y[a] || x[b] - y[b] || x.mask - y.mask)[0];
        ensure(equal(plans[m],best));
      }
      checkPlan(sample,plans.off,15);
      ensure(plans.off.rows.every(r => !r.keep && !r.add));
      const old = study.cases[0].plans.least;
      checkPlan(sample,plans.reused,old.mask);
      ensure(plans.reused.rows.every((r,j) => j < ids.length ? equal(r,old.rows[j]) : r.keep && !r.add));
    });
    return sources;
  }

  function selection(sample,value) {
    if (Object.hasOwn(names,value)) return {
      key:value, title:names[value], mask:sample.plans[value]?.mask ?? 15, plan:sample.plans[value]
    };
    const match = /^([1-9]|1[0-5])-(raw|cheap|least)$/.exec(value);
    if (!match) return null;
    const mask = Number(match[1]), mode = match[2];
    return {key:value, title:'自选 · ' + modes[mode], mask, mode, plan:sample.templates[mask-1][mode]};
  }

  function verdict(sample,choice) {
    if (sample.key !== 'base' && choice.key === 'reused') return 'stale';
    const p = choice.plan;
    return p.outside ? (p.missing ? 'both' : 'outside') : p.missing ? 'missing' : 'verified';
  }
  const verdicts = {verified:'30 天均满足',outside:'有越界',missing:'有缺口',both:'越界且有缺口',stale:'旧方案已失效'};

  function explanation(sample,choice) {
    const {key,mask,plan:p,mode} = choice;
    const {plans} = sample;
    if (!p) return ['只调个人无法满足要求', mask & 8
      ? 'E901 不能查手机号原文。保留共享入口会越界，撤掉就没有持续 30 天的导出来源。试试删掉手机号查询，保留导出。'
      : 'E901 要连续 30 天导出。这里不能单独补发导出角色，必须把导出留在共享定义里。'];
    if (key === 'original') return [sample.people.length + ' 人都能导出订单',
      '6 名客服只需查单。调岗和离职的两人还持有全部 15 项华东权限，所有人都能查手机号原文。'];
    if (key === 'off') return [p.rows.filter(r => r.missing).length + ' 人从第 1 天起缺权限',
      '整批撤掉入口会同时切断脱敏查单。调岗员工 E108 的华南订单只读由另一条来源提供，不受影响。'];
    if (key === 'local') return ['所有人都得换掉原入口',
      '共享定义不动，保留入口就能查手机号原文。撤掉全部入口后，给 6 名客服补发订单只读。' +
      (sample.key === 'split' ? 'E901 另加只读和导出。' : '')];
    if (key === 'reused' && sample.key !== 'base') return [
      '第 ' + p.first + ' 天起，复核员无法导出',
      sample.key === 'expiry'
        ? '前 3 天有临时授权。第 4 天起只剩查单。缺 4 项 × 27 天，共 ' + p.missing + ' 项天。'
        : '旧方案只给共享角色留了查单，漏掉 E901 的导出需求。' + (sample.key === 'split'
          ? '这里可以给 E901 单独补一条「仅导出订单」。' : '没有独立的导出角色，必须调整共享定义和人员分配。')
    ];
    if (mode) {
      const outside = p.rows.filter(r => r.outside).length, missing = p.rows.filter(r => r.missing).length;
      if (outside || missing) return [[outside && outside + ' 人越界',missing && missing + ' 人缺权限'].filter(Boolean).join('，'),
        '只改共享定义，所有原入口都在。' + (missing ? '首个缺口在第 ' + p.first + ' 天。' : '') +
        '试试调整个人分配，检查能否补齐必需并消除越界。'];
      return ['这个组合全期可行', '固定这组功能后，' + (p.edits === plans.cheap.edits
        ? '改动数已与全局最少相同。' : '比所有组合中的最少改动多 ' + (p.edits - plans.cheap.edits) + ' 处。') +
        (p.optional ? '还留有 ' + fmt(p.optional) + ' 项天的可选权限。' : '没有多留可选权限。')];
    }
    if (key === 'cheap') {
      const n = p.rows.filter(r => r.optional).length;
      return ['少改 ' + (plans.least.edits-p.edits) + ' 处，保留了经营看板',
        '与「可选最少」相比，' + n + ' 人多留了看板。' + n + ' 人 × 3 列 × 30 天，共 ' + fmt(p.optional) +
        ' 项天。看板已获准，任务用不到。'];
    }
    if (sample.key === 'base') return ['6 名客服继续共用查单',
      '去掉导出、手机号查询和看板，撤掉调岗与离职两人的入口。比只调个人少改 ' +
      (plans.local.edits-p.edits) + ' 处。再加一位必须导出的复核员会怎样？'];
    if (sample.key === 'split') return ['只给复核员单独加导出',
      '6 名客服和 E901 共用脱敏查单。只给 E901 增加「仅导出订单」，再撤掉调岗和离职两人的华东入口。'];
    return ['6 名客服改用订单只读', 'E901 必须靠共享角色持续导出。6 名客服不能导出，只能换成只读。' +
      (sample.key === 'expiry' ? '临时权限只能覆盖头 3 天。' : '若有独立的导出角色，试试「可单独授权」。')];
  }

  function comparison(sample,choice) {
    const list = Object.keys(names).filter(k => k !== 'reused' || sample.key !== 'base' || choice.key === k)
      .map(k => selection(sample,k));
    if (choice.mode) list.push(choice);
    const max = Math.max(...list.map(x => x.plan?.edits || 0));
    return `<div class="gs-cap"><h2>30 天方案对照</h2><span>选一行看原因</span></div>
      <div class="gs-grid gs-labels" aria-hidden="true">
        <span>方案</span><span>改动</span><span>越界</span><span>缺口</span><span>可选</span></div>
      <div role="group" aria-label="选择方案">${list.map(({key,title,mode,plan:p}) => {
        const label = p ? title + '，改动 ' + p.edits + ' 处，' +
          Object.entries(metrics).map(([k,t]) => t + ' ' + p[k] + ' 项天').join('，') : title + '，不可行';
        return `<button type="button" class="gs-grid gs-row" data-plan="${key}" aria-label="${label}" aria-pressed="${key === choice.key}">
          <span>${mode ? '自选组合' : title}</span>
          ${p ? `<span class="gs-cost"><i aria-hidden="true" style="--length:${100*p.edits/max}%"></i>${p.edits}</span>
            ${Object.keys(metrics).map(k => `<span class="${!p[k] ? 'gs-zero' : 'gs-' + k}">${fmt(p[k])}</span>`).join('')}`
          : '<span class="gs-none">不可行 · 导出无法单独补齐</span>'}</button>`;
      }).join('')}</div>
      <p class="gs-hint">后三列按项天计。1 人持有 1 项权限 1 天，计 1 项天。可选指已获准、但工作不必需的权限。</p>`;
  }

  function dayStats(sample,plan,day) {
    const totals = {outside:0,missing:0,optional:0};
    plan.rows.forEach((row,i) => {
      const p = sample.people[i];
      const dayResult = tally(p,day <= p.backup ? row.start : row.end);
      for (const k in totals) totals[k] += dayResult[k];
    });
    return totals;
  }

  function timeline(sample,plan) {
    const day = plan.first || 1;
    return `<div class="gs-window">
      <div class="gs-cap"><label for="gs-day">逐日核对</label><span>${sample.key === 'expiry' ? '第 4 天临时导出失效' : '拖动查看任一天'}</span></div>
      <div class="gs-track">
        <div aria-hidden="true">${Array.from({length:30},(_,i) => {
          const t = dayStats(sample,plan,i+1);
          return `<i class="${t.missing || t.outside ? 'gs-bad' : 'gs-good'}"></i>`;
        }).join('')}</div>
        <input type="range" min="1" max="30" step="1" value="${day}" id="gs-day">
      </div>
      <output for="gs-day" id="gs-day-result"></output>
    </div>`;
  }

  const localServer = ['http:','https:'].includes(location.protocol) &&
    ['127.0.0.1','localhost','[::1]'].includes(location.hostname);

  function result(sample,choice) {
    const p = choice.plan;
    const [heading,reason] = explanation(sample,choice);
    const status = p && verdict(sample,choice);
    const [cut,remove,add] = p ? edits(p) : [];
    const distribution = p && [
      [p.rows.length - remove, '保留入口'], [p.rows.filter(r => !r.keep && r.add).length, '仅用独立角色'],
      [p.rows.filter(r => !r.end).length, '无华东权限']
    ].filter(([n]) => n).map(([n,label]) => n + ' 人' + label).join(' · ');
    return `<div class="gs-cap"><span>${choice.title}</span><span class="g-tag ${status === 'verified' ? 'ok' : 'stop'}">${verdicts[status] || '不可行'}</span></div>
      <h2>${heading}</h2><p>${reason}</p>
      ${p ? `<dl class="gs-summary">
        <div><dt>角色保留</dt><dd>${describe(p.mask)}</dd></div>
        <div><dt>共改 ${p.edits} 处</dt><dd>删 ${cut} 个功能 · 撤 ${remove} 人 · 加 ${add} 条授权</dd></div>
        <div><dt>第 30 天</dt><dd>${distribution}</dd></div>
      </dl>
      ${timeline(sample,p)}
      <div class="gs-cap gs-actions">
        <button type="button" class="g-link" data-people>核对 ${p.rows.length} 人明细 ↓</button>
        ${localServer ? '<button type="button" class="g-btn" data-verify>本机只读复核</button>' : '<span>离线演练 · 仅本页试算</span>'}
      </div><p id="gs-verified" role="status"></p>` :
      `<div class="gs-blocked"><h3>为什么没有可选分配？</h3>
        <p>本情形只能单独加「订单只读」或「经营看板」。${sample.key === 'expiry' ? '临时导出会在第 4 天失效。' : ''}</p>
        <button type="button" class="g-btn" data-solve>看全期可行的方案 →</button></div>`}
      `;
  }

  function editor(choice) {
    return `<div class="gs-cap"><h2>自己试改共享角色</h2>
      <button type="button" data-reset class="g-link">恢复原始配置</button></div>
      <div class="gs-editor">
        <div role="group" aria-label="选择要保留的功能">${features.map(([bit,name,,cols,source]) =>
          `<label><input type="checkbox" value="${bit}" ${bit & choice.mask ? 'checked' : ''}>
            <span>${name}<small>${source} · ${cols} 列</small></span></label>`).join('')}</div>
        <label>个人分配<select id="gs-mode"><option value="" disabled ${!choice.mode ? 'selected' : ''}>选择试改方式</option>${Object.entries(modes).map(([v,t]) =>
          `<option value="${v}" ${v === choice.mode ? 'selected' : ''}>${t}</option>`).join('')}</select></label>
      </div>
      <div class="gs-cap gs-editor-note"><span role="status">${choice.mode ?
        (choice.plan ? `自选结果　改动 ${choice.plan.edits} 处，越界 ${fmt(choice.plan.outside)}、缺口 ${fmt(choice.plan.missing)}、可选 ${fmt(choice.plan.optional)} 项天。`
         : '这组功能无法满足所有人 30 天的需求。') :
        '勾选要保留的功能，至少留一项。试改默认保留所有入口。导出订单也会带出手机号原文。'}</span>
        <button type="button" class="g-link" data-result>看结果 ↑</button></div>`;
  }

  function detail(sample,choice,sources) {
    const rows = choice.plan.rows.map((row,i) => [row,sample.people[i]]);
    if (sample.key !== 'base') rows.unshift(rows.pop());
    return `<summary>逐人核对 · ${rows.length} 人<span>${choice.title}　/　华东</span></summary>
      <div class="gs-list">
        <p>调整前，每人的「订单管理」都覆盖 15 项。下表按调整后的华东权限去重。E108 的华南订单只读 6 项始终保留，未计入本表。</p>
        <div class="gs-person gs-labels" aria-hidden="true"><span>人员与原来源</span><span>调整华东入口</span>
          <span>必需功能</span><span>第 1 天</span><span>第 30 天</span><span>30 天累计</span></div>
        ${rows.map(([r,p]) => {
          const grant = sources[r.id];
          const name = grant ? `<a class="g-link" href="#person/${p.id}">${esc(grant.name)} · ${p.id}</a>` : '<b>发运复核 · E901</b>';
          const path = grant ? esc(grant.path) + ' · ' + esc(grant.id) : '模拟新增' + (p.backup ? ' · 前 3 天另有临时导出' : '');
          const state = {moved:'已调岗',left:'已离职'}[p.kind];
          const note = Object.entries(metrics).filter(([k]) => r[k]).map(([k,t]) =>
            `<span class="gs-${k}">${t} ${fmt(r[k])} 项天</span>`).join('') || (r.end ? '<span>仅留必需</span>' : '<span>无华东权限</span>');
          return `<div class="gs-person" data-member="${r.id}">
            <div>${name}${state ? ' · ' + state : ''}<small>${path}</small></div>
            <div data-label="调整入口">${r.keep ? '保留' : '撤下'}${r.add ? '，加' + describe(r.add) : ''}</div>
            <div data-label="必需功能">${describe(p.required)}</div>
            <div data-label="第 1 天">${describe(r.start)}</div>
            <div data-label="第 30 天">${describe(r.end)}</div>
            <div data-label="30 天累计"><div>${note}${r.first ? '<small>第 ' + r.first + ' 天起缺权限</small>' : ''}</div></div>
          </div>`;
        }).join('')}
      </div>`;
  }

  function method(sample) {
    return `<summary>怎么比较方案</summary><div class="gs-notes">
      <p>从 2026 年 12 月 13 日算起，假定所有改动在开始时同时生效。每天按人合并各来源，同一操作、字段和区域只计一项。30 天内每天都不能越过批准上限，也不能缺必需项。</p>
      <p>只改华东的「订单管理」及其人员分配。删除一个直接功能、断开一条继承、撤一个入口或新增一条授权各计一处。断开继承不会改动被继承的角色。可单独加订单只读、经营看板${sample.key === 'split' ? '和仅导出订单' : ''}。</p>
      <p>对照 15 种非空定义。「改动最少」在改动同样少时选可选项天更少的方案，「可选最少」则先比较可选项天，再比较改动。旧方案取原 8 人的「可选最少」，新增人员保持原入口。</p>
      <p>项天只表示权限覆盖量，不能衡量实际损失。导出订单仍包含手机号原文，撤掉单独查询也不代表无法获得原文。合成演练不验证真实登录、切换顺序或执行结果。</p>
      </div>`;
  }

  async function verify(root,sample,choice) {
    const button = root.querySelector('[data-verify]');
    const message = root.querySelector('#gs-verified');
    button.disabled = true;
    message.textContent = '本机正在按当前配置复算…';
    const query = {case:sample.key,selection:choice.key,fingerprint:sample.fingerprint};
    const status = verdict(sample,choice);
    const expected = {schema:'shared-check/1',synthetic:true,dry_run:true,...query,plan:choice.plan,verdict:status,effects:[]};
    try {
      const response = await fetch('api/governance/shared',{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(query),
        mode:'same-origin',redirect:'error',cache:'no-store',signal:AbortSignal.timeout(10000)
      });
      if (response.status === 409) {
        message.textContent = '快照已变化，请刷新页面后重新核对。';
      } else if (!response.ok) {
        message.textContent = '本机暂时无法复核。已保留当前试算结果，可稍后重试。';
      } else if (!equal(await response.json(),expected)) {
        message.textContent = '本机结果与页面不一致，请刷新后重新核对。';
      } else {
        message.textContent = '本机复算一致 · ' + verdicts[status] + '。仅限当前模拟范围，未变更权限。';
      }
    } catch {
      message.textContent = '未取得有效复核结果。已保留当前试算结果，可稍后重试。';
    } finally {
      button.disabled = false;
    }
  }

  window.renderSharedReview = (main,id) => {
    const study = window.SHARED_REVIEW;
    const sources = check(study,window.GOVERNANCE);
    const root = document.createElement('section');
    root.id = 'shared-review';
    const find = selector => root.querySelector(selector);
    const getCase = k => study.cases.find(c => c.key === k);
    const [caseKey,planKey,...rest] = (id || '').split('~');
    let sample = getCase(caseKey) || getCase('base');
    let choice = selection(sample,rest.length ? '' : planKey) || selection(sample,'least');
    let guess = null;
    let warning = id && (!getCase(caseKey) || rest.length || (planKey && !selection(sample,planKey)));
    const hash = () => '#shared/' + sample.key + '~' + choice.key;
    const jump = el => {
      el.focus({preventScroll:true});
      el.scrollIntoView({block:'start'});
    };
    function dayReading() {
      const slider = find('#gs-day');
      if (!slider) return;
      const day = Number(slider.value);
      const d = dayStats(sample,choice.plan,day);
      const reading = '第 ' + day + ' 天　越界 ' + d.outside + ' 项 · 缺口 ' + d.missing + ' 项 · 可选 ' + d.optional + ' 项';
      find('#gs-day-result').textContent = reading;
      slider.setAttribute('aria-valuetext',reading);
    }

    function draw(focus) {
      const c = cases[sample.key];
      const expanded = find('#gs-people')?.open;
      const policy = find('#gs-method')?.open;
      const database = find('#gs-pg')?.open;
      document.title = c.name + ' · ' + choice.title + ' · 共享角色调整';
      root.innerHTML = `<header class="g-page-top"><div><h1>共享角色调整</h1>
          <p>华东「订单管理」 · 改一次会影响谁？</p></div>
          <div class="gs-links"><button type="button" class="g-link" data-edit>自己试改 ↓</button>
            <a class="g-btn" href="#directory?role=order_admin">查原始 8 人来源 →</a></div></header>
        ${warning ? '<p role="alert" class="gs-warning">未识别完整链接，已显示当前情形和方案，请重新选择。</p>' : ''}
        <div class="g-panel gs-cases">
          <div role="group" aria-label="切换演练情形">${Object.entries(cases).map(([key,v],i) =>
            `<button type="button" data-case="${key}" aria-pressed="${sample.key === key}">
              <b aria-hidden="true">0${i+1}</b><span>${v.name}<small>${v.note}</small></span></button>`).join('')}</div>
          <p class="gs-context">${c.context}</p>
          <div class="gs-quiz" role="group" aria-label="先猜再看结果"><p><b>猜一猜</b>${c.quiz}</p>
            <div>${c.choices.map((label,i) =>
              `<button type="button" data-guess="${i}" aria-pressed="${guess === i}">${label}</button>`).join('')}</div>
          </div>
          ${guess === null ? '' : `<p class="gs-answer" role="status"><b>${guess === c.correct ? '猜对了。' : '再看一下分配。'}</b>${c.why}</p>`}
        </div>
        <div class="gs-panels"><section class="g-panel gs-compare">${comparison(sample,choice)}</section>
          <section class="g-panel gs-answer-panel ${choice.plan && verdict(sample,choice) === 'verified' ? 'gs-safe' : 'gs-risk'}" tabindex="-1" aria-label="所选方案" aria-live="polite">
            ${result(sample,choice)}</section></div>
        <section id="gs-lab" class="g-panel" tabindex="-1">${editor(choice)}</section>
        ${choice.plan ? `<details id="gs-people" class="g-panel" ${expanded ? 'open' : ''}>${detail(sample,choice,sources)}</details>` : ''}
        <details id="gs-method" class="g-panel" ${policy ? 'open' : ''}>${method(sample)}</details>
        <details id="gs-pg" class="g-panel" ${database ? 'open' : ''}>
          <summary>PostgreSQL 核验<span>22 个预置方案 · 4 个检查日</span></summary>
          <div class="gs-notes">
            <p>本机 PostgreSQL 17.12 用合成账号逐列试读 17,052 次，其中 924 次为对照。仅实测 22 个有具体配置的预置方案，未实测自选组合。</p>
            <p>临时授权情形沿用旧方案时，第 1、3、4、30 天，E901 可读的导出字段分别为 4、4、0、0 列。第 4 天由脚本撤销临时角色。其余日期按两段配置不变推算。</p>
          </div>
        </details>
        <footer class="gs-links"><span>合成演练 · 只读</span>
          <a class="g-link" href="#inventory/transfer">复核调岗员工 →</a>
          <a class="g-link" href="#map/customer.phone">追踪手机号原文 →</a></footer>`;
      dayReading();
      if (focus) find(focus)?.focus({preventScroll:true});
    }

    function select(value,focus,answer = null) {
      choice = selection(sample,value);
      guess = answer;
      warning = false;
      if (location.hash !== hash()) history.pushState(null,'',hash());
      draw(focus);
    }

    root.addEventListener('click',event => {
      const el = event.target.closest('button');
      if (!el) return;
      const d = el.dataset;
      if (d.case) {
        sample = getCase(d.case);
        select(choice.key,`[data-case="${d.case}"]`);
      } else if (d.guess) {
        select(cases[sample.key].show,`[data-guess="${d.guess}"]`,Number(d.guess));
      } else if (d.plan) {
        select(d.plan,`[data-plan="${d.plan}"]`);
        if (event.detail && matchMedia('(max-width:860px)').matches) jump(find('.gs-answer-panel'));
      } else if ('solve' in d) {
        select('least','.gs-answer-panel');
      } else if ('people' in d) {
        find('#gs-people').open = true;
        jump(find('#gs-people summary'));
      } else if ('edit' in d) {
        jump(find('#gs-lab'));
      } else if ('reset' in d) {
        select('original','[data-reset]');
      } else if ('result' in d) {
        jump(find('.gs-answer-panel'));
      } else if ('verify' in d && localServer && choice.plan) {
        verify(root,sample,choice);
      }
    });
    root.addEventListener('input',event => {if (event.target.id === 'gs-day') dayReading();});
    root.addEventListener('change',event => {
      const el = event.target;
      if (!el.closest('.gs-editor')) return;
      const mask = [...root.querySelectorAll('.gs-editor input:checked')].reduce((m,item) => m | Number(item.value),0);
      if (!mask) {
        el.checked = true;
        find('.gs-editor-note span').textContent = '至少保留一个功能。想撤下所有人的入口，请试「全员撤下」。';
        return;
      }
      select(mask + '-' + (find('#gs-mode').value || 'raw'),el.id ? '#gs-mode' : `.gs-editor input[value="${el.value}"]`);
    });
    if (location.hash !== hash()) history.replaceState(null,'',hash());
    draw();
    main.replaceChildren(root);
  };
})();
