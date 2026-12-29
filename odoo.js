(() => {
  'use strict';

  const $ = selector => document.querySelector(selector);
  const scenarios = {
    C01: ['仅跟进本人报价', '只跟进自己的报价，能看到待分配单吗？', '岗位只需要华东本人的报价。'],
    C02: ['接手待分配报价', '华东销售能接手待分配的报价吗？', '岗位需要华东的本人和待分配报价。'],
    C03: ['华东全部单据', '开通全部单据后，能看到同事的报价吗？', '岗位只需要华东的本人和待分配报价。'],
    C04: ['跨公司全部单据', '两家公司都开通全部单据，会多看到什么？', '岗位只需要华东的本人和待分配报价。'],
    C05: ['从华南调往华东', '调到华东后，华南的报价单还能读吗？', '调岗后只需要华东的本人和待分配报价。'],
    C06: ['跨公司接单', '同时负责两家公司，能接到两边的报价吗？', '岗位需要两家公司的本人和待分配报价。'],
    C07: ['未开通销售角色', '没有销售角色，能处理华东的报价吗？', '岗位需要华东的本人和待分配报价。'],
    C08: ['缺少华南授权', '只获准访问华东，能兼顾华南的报价吗？', '岗位需要两家公司的本人和待分配报价。']
  };
  const companies = {A: '华东', B: '华南'};
  const owners = {self: '本人', pool: '待分配', peer: '同事'};
  const roles = {own: '仅本人单据', all: '全部单据', none: '无销售角色'};
  const methods = {
    nominal: ['角色推断', '按角色名称和获准公司推断可见范围。'],
    primary: ['只查华东', '只勾选华东，按返回的单据 ID 判断。'],
    observed: ['查全部获准公司', '勾选全部获准公司，按查询返回的单据 ID 判断。'],
    confirmed: ['逐张复核', '在全部获准公司下，逐张尝试读取报价单状态。']
  };
  const keys = Object.keys(companies).flatMap(c => Object.keys(owners).map(o => c + '.' + o));
  const methodIds = Object.keys(methods);
  const data = window.ODOO_AUDIT;
  const validSet = values => Array.isArray(values) && new Set(values).size === values.length &&
    values.every(k => keys.includes(k));
  const validCase = item => item && Object.hasOwn(scenarios, item.id) &&
    Object.hasOwn(roles, item.role) && Array.isArray(item.companies) &&
    item.companies.includes('A') && item.companies.every(c => Object.hasOwn(companies, c)) &&
    ['required', ...methodIds].every(key => validSet(item[key]));
  if (!Array.isArray(data?.cases) || !data.cases.every(validCase) ||
      new Set(data.cases.map(c => c.id)).size !== Object.keys(scenarios).length ||
      !['batches', 'calls', 'verify_calls', 'median_ms', 'p95_ms'].every(key =>
        Number.isFinite(data.cost?.[key]) && data.cost[key] >= 0)) {
    $('.unavailable').hidden = false;
    return;
  }

  const cases = new Map(data.cases.map(item => [item.id, item]));
  const changes = new Map((data.changes || []).filter(c => Array.isArray(c.steps) &&
    c.steps.length && validSet(c.required || cases.get(c.id)?.required) && c.steps.every(step =>
      validSet(step.observed) && validSet(step.confirmed))).map(c => [c.id, c]));
  const billing = changes.get('C09');
  const escape = value => String(value).replace(/[&<>"']/g, ch =>
    ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[ch]));
  const icons = {
    archive: '<path d="M4 10v10h16V10M3 4h18v5H3zM9 14h6"/>',
    back: '<path d="m9 5-7 7 7 7M2 12h20"/>',
    down: '<path d="m6 9 6 6 6-6"/>',
    up: '<path d="m6 15 6-6 6 6"/>',
    chart: '<path d="M3 3v18h18M8 16v-5m5 5V5m5 11V8"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.2"/>',
    check: '<path d="m4 12 5 5L20 6"/>',
    lock: '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v1"/>',
    plus: '<path d="M5 12h14M12 5v14"/>',
    minus: '<path d="M5 12h14"/>',
    skip: '<path d="M4 12h4m4 0h1m4 0h3"/>',
    cursor: '<path d="m4 3 16 8-7 2-2 7zM14 14l6 6"/>',
    file: '<path d="M14 2H5v20h14V7l-5-5Zm0 0v6h5M9 12h6m-6 4h4"/>',
    warning: '<path d="M12 3 2 21h20zM12 10v4m0 3v.1"/>'
  };
  const icon = name => `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${icons[name]}</svg>`;
  document.querySelectorAll('[data-icon]').forEach(el => { el.innerHTML = icon(el.dataset.icon); });

  // Each exception compares the same required set to one method's visible set.
  function inspect(item, method) {
    const visible = item[method];
    const excess = visible.filter(k => !item.required.includes(k));
    const missing = item.required.filter(k => !visible.includes(k));
    const issues = [...excess, ...missing];
    return {excess, missing, issues, flagged: issues.length > 0};
  }

  function difference(item, method) {
    const prediction = inspect(item, method);
    const reference = inspect(item, 'confirmed');
    return {
      missed: reference.issues.filter(k => !prediction.issues.includes(k)),
      falseAlarms: prediction.issues.filter(k => !reference.issues.includes(k)),
      caseMissed: reference.flagged && !prediction.flagged,
      caseFalseAlarm: !reference.flagged && prediction.flagged
    };
  }

  function focusKey(item, method) {
    const diff = difference(item, method);
    return diff.missed[0] || diff.falseAlarms[0] || inspect(item, method).issues[0] || item.required[0] || keys[0];
  }

  function selection() {
    const [id, type, key] = location.hash.slice(1).split('/');
    if (id === 'C09' && billing) {
      const index = billing.steps.findIndex(s => s.role === type);
      const step = index < 0 ? 1 : index;
      const item = {...billing.steps[step], id, required: billing.required};
      return {item, method: 'confirmed', quote: keys.includes(key) ? key : 'A.peer', step};
    }
    const item = cases.get(id) || cases.get('C05');
    const method = methodIds.includes(type) ? type : 'observed';
    const quote = keys.includes(key) ? key : item.id === 'C05' ? 'B.pool' : focusKey(item, method);
    return {item, method, quote};
  }

  const route = (item, method, key) => '#' + [item.id, method, key].join('/');
  const caseRoute = (item, method) => route(item, method, item.id === 'C05' ? 'B.pool' : focusKey(item, method));
  function verdict(result) {
    const spans = [];
    if (result.excess.length) spans.push(`<b class="excess">多出 ${result.excess.length} 张</b>`);
    if (result.missing.length) spans.push(`<b class="missing">缺少 ${result.missing.length} 张</b>`);
    return spans.join(' · ') || '<b class="match">符合岗位要求</b>';
  }

  function setup() {
    $('#case-count').textContent = cases.size;
    for (const item of cases.values()) {
      const title = scenarios[item.id][0];
      $('#case-list').insertAdjacentHTML('beforeend', `<a data-case="${item.id}"><code>${item.id}</code>
        <span>${title}<small>${verdict(inspect(item, 'confirmed'))}</small></span></a>`);
      $('#case-picker').add(new Option(item.id + '　' + title, item.id));
    }
    if (billing) {
      $('#additional').hidden = false;
      $('#additional').innerHTML = `<a href="#C09"><code>C09</code><span>撤掉销售组后
        <small>可读 ${billing.steps.map(s => s.confirmed.length).join(' → ')} 张</small></span></a>`;
      $('#case-picker').add(new Option('C09　撤掉销售组后', 'C09'));
      $('#steps').innerHTML = billing.steps.map((s, i) =>
        `<a data-step="${i}"><span>${i + 1}</span>${escape(s.label)}<b>${s.confirmed.length} 张可读</b></a>`).join('');
    }
    $('#case-picker').addEventListener('change', e => {
      const {method, step} = selection();
      location.hash = e.target.value === 'C09' ? '#C09' :
        caseRoute(cases.get(e.target.value), step == null ? method : 'observed');
    });
    $('#methods').innerHTML = methodIds.map(method =>
      `<a data-method="${method}">${methods[method][0]}</a>`).join('');
    $('#quotes').innerHTML = Object.entries(companies).map(([c, company]) =>
      `<tr><th scope="row"><span>${c}</span>${company}<span class="suffix">公司</span></th>${Object.keys(owners).map(owner =>
        `<td><a data-quote="${c}.${owner}"></a></td>`).join('')}</tr>`).join('');
    document.querySelectorAll('[data-go]').forEach(button => button.addEventListener('click', () => {
      const target = document.getElementById(button.dataset.go);
      if (target.tagName === 'DETAILS') target.open = true;
      target.scrollIntoView({block: 'start'});
      (target.querySelector('summary') || target).focus({preventScroll: true});
    }));
    $('.layout').hidden = false;
  }

  function showFinding(item, method, diff) {
    const count = item[method].length;
    const prefix = {nominal:'推断可见', primary:'查到', observed:'查到', confirmed:'可读'}[method];
    let notice = methods[method][1];
    if (method !== 'confirmed') {
      const mistakes = [];
      if (diff.missed.length) mistakes.push(`漏报 ${diff.missed.length} 张`);
      if (diff.falseAlarms.length) mistakes.push(`误报 ${diff.falseAlarms.length} 张`);
      let note = mistakes.join('，');
      if (diff.caseMissed) note += '，逐张复核发现权限异常';
      if (diff.caseFalseAlarm) note += '，逐张复核符合岗位要求';
      if (!note && method === 'observed' && item.id === 'C05' && difference(item, 'primary').caseMissed) {
        notice = `只查华东会误判通过。勾选华南后，能查到原公司的 ${item[method].filter(k => k.startsWith('B.')).length} 张报价单。`;
      }
      if (note) notice = `<strong>${icon('warning')}${note}。</strong>` + notice;
    }
    const denied = (method === 'primary' && item.primary_status === 'model_denied') ||
      (method === 'observed' && item.search_status === 'model_denied');
    if (denied) {
      notice = '销售订单模型拒绝了查询。逐张复核也未能读取所需的报价单。';
    }
    if (item.id === 'C09') {
      notice = `按当前配置查到 ${item.observed.length} 张单据的 ID。` +
        (item.confirmed.includes('A.peer') ? '华东同事的报价单状态也能读到。' : '未能读取华东同事的报价单状态。');
    }
    const heading = diff.caseMissed ? '<b class="excess">误判通过</b>' :
      diff.caseFalseAlarm ? '<b class="missing">误判异常</b>' : verdict(inspect(item, method));
    const summary = denied ? '模型拒绝查询' : prefix + ' ' + count + ' 张';
    $('#finding').innerHTML = `<div>${heading}<span>岗位需要 ${item.required.length} 张 · ${summary}</span></div><p>${notice}</p>`;
  }

  function quoteState(item, method, key) {
    const needed = item.required.includes(key);
    const visible = item[method].includes(key);
    if (visible && needed) return ['match', 'check', '符合要求'];
    if (visible) return ['excess', 'plus', '超出范围'];
    if (method === 'primary' && key.startsWith('B.')) return [needed ? 'missing' : 'outside', 'skip', '未核查'];
    if (needed) return ['missing', 'minus', '缺少权限'];
    return ['outside', 'lock', method === 'confirmed' ? '不可读' : '不可见'];
  }

  function showQuotes(item, method, quote, diff) {
    document.querySelectorAll('[data-quote]').forEach(cell => {
      const key = cell.dataset.quote;
      const [c, owner] = key.split('.');
      const [tone, symbol, label] = quoteState(item, method, key);
      const mismatch = diff.missed.includes(key) ? '漏报' : diff.falseAlarms.includes(key) ? '误报' : '';
      cell.className = tone;
      cell.href = route(item, item.id === 'C09' ? item.role : method, key);
      cell.setAttribute('aria-label', [companies[c], owners[owner], label, mismatch].filter(Boolean).join('，'));
      cell.setAttribute('aria-current', key === quote ? 'true' : 'false');
      cell.innerHTML = `${icon(symbol)}<span>${label}</span>${mismatch ? `<small>${mismatch}</small>` : ''}`;
    });
  }

  function showEvidence(item, method, key) {
    const [company, owner] = key.split('.');
    const needed = item.required.includes(key);
    const readable = item.confirmed.includes(key);
    const [tone] = quoteState(item, 'confirmed', key);
    const conclusion = readable
      ? (needed ? '岗位需要这张单，复核确认可以读取状态。' : '岗位不需要这张单，复核却能读取状态，超出所需范围。')
      : (needed ? '岗位需要这张单，复核却未能读到状态，存在权限缺口。' : '岗位不需要这张单，复核也未能读到状态。');
    const evidence = (label, value, current) =>
      `<div class="${current ? 'highlight' : ''}"><dt>${escape(label)}</dt><dd>${value}</dd></div>`;
    const results = item.id === 'C09' ? null : {
      nominal: item.nominal.includes(key) ? '推断可见' : '推断不可见',
      primary: company === 'B' ? '未查华南' : item.primary_status === 'model_denied' ? '模型拒绝查询' : item.primary.includes(key) ? '返回 ID' : '未返回 ID',
      observed: item.search_status === 'model_denied' ? '模型拒绝查询' : item.observed.includes(key) ? '返回 ID' : '未返回 ID',
      confirmed: readable ? '状态可读' : '状态不可读'
    };
    const rows = results
      ? methodIds.map(m => evidence(methods[m][0], results[m], method === m))
      : billing.steps.map(s => evidence(s.label, s.confirmed.includes(key) ? '状态可读' : '状态不可读', s.role === item.role));
    if (!results) rows.unshift(evidence('当前查询', item.observed.includes(key) ? '返回 ID' : '未返回 ID'));
    $('#evidence').innerHTML = `<h2>${icon('file')}单据证据<code>${key}</code></h2>
      <h3>${companies[company]}公司 · ${owners[owner]}报价单</h3>
      <dl><div><dt>岗位要求</dt><dd>${needed ? '需要读取' : '不应读取'}</dd></div>
      ${rows.join('')}</dl>
      <p class="${tone}">${conclusion}</p>`;
  }

  function showChanges(item) {
    const panel = $('#change-review');
    const change = changes.get(item.id);
    panel.hidden = !change;
    if (!change) return;
    if (item.id === 'C09') {
      const sweep = data.sweep;
      panel.innerHTML = `<h2>为什么少了一个组，反而看得更多？</h2>
        <p>开票组本身就允许读取销售订单。撤掉个人销售组后，该组对单据归属的限制也随之消失，华东同事的报价单便可读了。全局公司规则仍然有效，华南的报价单依旧不可读。</p>
        <p>这里的冲突来自测试岗位和实际授权不匹配，不能据此认定 Odoo 存在漏洞。只有岗位不再需要开票时，才考虑撤掉开票组。</p>
        ${sweep && Number.isInteger(sweep.total) && Number.isInteger(sweep.expanded)
          ? `<div class="order"><h3>离岗时，两个组先撤哪个？</h3>
            <p>以下两条路径由 ${sweep.total} 组单步实测结果拼接推演，未连续执行整条路径。数字为每一步可读的报价单数。</p>
            <dl><div><dt>先撤开票，再撤个人销售</dt><dd>2 → 2 → 0</dd></div>
            <div><dt>先撤个人销售，再撤开票</dt><dd>2 → <b class="excess">3</b> → 0</dd></div></dl></div>
            <p class="fine">${sweep.total} 组单步实测中，${sweep.expanded} 组的可读范围扩大。它们都在移除个人销售组时保留了开票组或会计只读组，分别覆盖单公司和双公司配置。</p>` : ''}`;
      return;
    }
    const notes = {
      C01: '取消销售组后，连本人的报价单也读不到了。这两种配置都无法精确匹配岗位需要。',
      C04: '仅收窄销售角色，仍能读取华南的报价单。公司范围也收窄后，才能匹配岗位需要。',
      C05: '只在查询时取消勾选华南，账号仍可选回华南。收回华南的公司授权后，再查才只剩华东所需的两张。'
    };
    panel.innerHTML = `<div class="section-head"><h2>变更后再核查</h2>
      ${billing ? '<a href="#C09" class="example">对照 C09 · 撤组后反而多读 ↗</a>' : ''}</div>
      <p>${notes[item.id] || ''}</p>
      <ol class="sequence">${change.steps.map((s, i) => {
        const result = inspect({...s, required: change.required || item.required}, 'confirmed');
        const search = s.search_status === 'model_denied' ? '模型拒绝查询' : `查到 ${s.observed.length} 张`;
        return `<li><div><span>${i + 1}</span>${escape(s.label)}</div>
          <p>${search} · 复核可读 ${s.confirmed.length} 张</p>${verdict(result)}</li>`;
      }).join('')}</ol>`;
  }

  function showComparison() {
    const total = cases.size * keys.length;
    const flagged = data.cases.filter(c => inspect(c, 'confirmed').flagged).length;
    $('#basis').textContent = `仅统计 C01 至 C08。逐张复核发现 ${cases.size} 人中有 ${flagged} 人权限异常。多出或缺少任意一张，都算该账号异常。`;
    const rows = methodIds.slice(0, -1).map(method => {
      const diffs = data.cases.map(c => difference(c, method));
      const count = field => diffs.reduce((sum, d) => sum + d[field].length, 0);
      const missed = count('missed'), falseAlarms = count('falseAlarms');
      const same = total - missed - falseAlarms;
      const errors = field => {
        const examples = data.cases.filter((_, i) => diffs[i][field]);
        return examples.length ? examples.map(c =>
          `<a class="example" href="${caseRoute(c, method)}" aria-label="${methods[method][0]}，查看 ${c.id}">${c.id}</a>`).join(' ') : '0';
      };
      return `<tr><th scope="row">${methods[method][0]}</th>
        <td>${errors('caseMissed')}</td><td>${errors('caseFalseAlarm')}</td>
        <td>${missed}</td><td>${falseAlarms}</td>
        <td><div class="accuracy"><meter value="${same}" min="0" max="${total}" aria-label="与复核一致的单据数量"></meter>${same} / ${total}</div></td></tr>`;
    });
    $('#results').innerHTML = `<table aria-label="异常漏报与误报对照">
      <thead><tr><th scope="col">观察方法</th><th scope="col">漏报<wbr>案例</th><th scope="col">误报<wbr>案例</th>
      <th scope="col">漏报<wbr>单据</th><th scope="col">误报<wbr>单据</th><th scope="col">与复核<wbr>一致</th></tr></thead>
      <tbody>${rows.join('')}</tbody></table>
      <p>点击案例编号查看误判。单据按「账号 × 报价单」计数，同一账号可能同时漏报和误报不同单据。</p>`;
    const {calls, verify_calls, batches, median_ms, p95_ms, verify_median_ms, verify_p95_ms, install_ms} = data.cost;
    const duration = ms => Number.isFinite(ms) ? ms.toFixed(2) + ' ms' : '未计时';
    const install = Number.isFinite(install_ms) ? `本地安装销售模块用时 ${(install_ms / 1000).toFixed(2)} 秒，另计。` : '';
    const measurements = [['查全部获准公司', calls, median_ms, p95_ms], ['逐张复核', verify_calls, verify_median_ms, verify_p95_ms]];
    $('#cost').innerHTML = `<h3>每轮 ${cases.size} 人的调用与耗时</h3>
      <table><thead><tr><th scope="col">观察方法</th><th scope="col">调用次数</th>
        <th scope="col">中位数</th><th scope="col">P95</th></tr></thead>
      <tbody>${measurements.map(([label, n, median, p95]) =>
        `<tr><th scope="row">${label}</th><td><span><meter min="0" max="${Math.max(calls, verify_calls, 1)}" value="${n}" aria-label="${label}调用次数"></meter>${n} 次</span></td>
         <td>${duration(median)}</td><td>${duration(p95)}</td></tr>`).join('')}</tbody></table>
      <small>本机共测 ${batches} 轮，查询和逐张复核分别计时，均不含登录、建库。${install}</small>`;
  }

  function render() {
    const {item, method, quote, step} = selection();
    const isBilling = item.id === 'C09';
    const hash = route(item, isBilling ? item.role : method, quote);
    if (location.hash !== hash) history.replaceState(null, '', hash);
    $('#case-picker').value = item.id;
    document.querySelectorAll('[data-case]').forEach(link => {
      const target = cases.get(link.dataset.case);
      link.href = caseRoute(target, isBilling ? 'observed' : method);
      link.setAttribute('aria-current', item === target ? 'page' : 'false');
    });
    document.querySelectorAll('[data-method]').forEach(link => {
      const target = link.dataset.method;
      link.href = route(item, target, quote);
      link.setAttribute('aria-current', method === target ? 'true' : 'false');
    });
    $('#methods').hidden = isBilling;
    $('#steps').hidden = !isBilling;
    $('#additional a')?.setAttribute('aria-current', isBilling ? 'page' : 'false');
    if (isBilling) {
      document.querySelectorAll('[data-step]').forEach(link => {
        const i = Number(link.dataset.step);
        link.href = route(item, billing.steps[i].role, quote);
        link.setAttribute('aria-current', i === step ? 'true' : 'false');
      });
      $('#case-title').textContent = '撤掉销售组，为何反而多读一张？';
      $('#context-line').textContent = '独立变更实验。华东接单岗只需要本人和待分配报价，没有开票任务。切换组配置，查看逐张复核的结果。';
      $('#hint').textContent = '选择报价单，对照三种组配置下的结果';
    } else {
      const [, title, context] = scenarios[item.id];
      $('#case-title').textContent = title;
      const role = item.role === 'none' ? '未开通销售角色' : '角色为「' + roles[item.role] + '」';
      $('#context-line').textContent = context + role + '，获准访问' +
        item.companies.map(c => companies[c]).join('和') + '公司。';
      $('#hint').textContent = '选择一张报价单，查看四种方法的结果';
    }
    document.title = item.id + ' · ' + (isBilling ? '撤掉销售组后' : scenarios[item.id][0]) + ' · Odoo 报价单审计';
    const diff = difference(item, method);
    showFinding(item, method, diff);
    showQuotes(item, method, quote, diff);
    showEvidence(item, method, quote);
    showChanges(item);
  }

  setup();
  showComparison();
  render();
  window.addEventListener('hashchange', render);
  document.addEventListener('click', e => {
    if (e.target.closest('.example, .rail a') && !e.metaKey && !e.ctrlKey && !e.shiftKey) {
      $('#case-title').focus({preventScroll: true});
      window.scrollTo(0, 0);
    }
  });
})();
