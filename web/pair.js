(function pairApp() {
  'use strict';
  const $ = selector => document.querySelector(selector);
  const $$ = selector => [...document.querySelectorAll(selector)];
  const esc = value => String(value ?? '').replace(/[&<>"']/g, key =>
    ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[key]));
  const icons = {
    back: 'm9 5-7 7 7 7M2 12h20',
    out: 'M6 18 18 6M7 6h11v11',
    download: 'M12 3v12M7 10l5 5 5-5M4 16v4h16v-4',
    info: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 11v5m0-9v.2',
    person: 'M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4 21v-2c0-7 16-7 16 0v2',
    lock: 'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3m-4 5v1',
    down: 'm6 9 6 6 6-6',
    left: 'm15 6-6 6 6 6',
    right: 'm9 6 6 6-6 6',
    plus: 'M5 12h14M12 5v14',
    minus: 'M5 12h14',
    check: 'm4 12 5 5L20 6',
    dot: 'M5 12h1m5 0h1m5 0h1',
    chart: 'M3 3v18h18M8 16v-5m5 5V5m5 11V8',
    paper: 'M14 2H5v20h14V7l-5-5Zm0 0v6h5M9 12h6m-6 4h4',
    warn: 'M12 3 2 21h20zM12 10v4m0 3v.1',
    proof: 'M19 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0ZM17 16l5 5M8 10l2 2 4-4'
  };
  const icon = name => `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="${icons[name]}"/></svg>`;
  $$('[data-icon]').forEach(el => { el.innerHTML = icon(el.dataset.icon); });

  const data = window.PAIR_AUDIT;
  const regions = {A: '华东', B: '华南'};
  const actions = ['self', 'pool', 'peer', 'view', 'edit'];
  const keys = Object.keys(regions).flatMap(region => actions.map(action => `${region}.${action}`));
  const status = {plan: '有整改建议', match: '符合要求', blocked: '方案受阻', hold: '身份待核'};
  const isText = value => typeof value === 'string' && value.trim().length > 0;
  const strings = items => Array.isArray(items) && items.every(isText);
  const validSet = items => strings(items) && items.every(key => keys.includes(key)) && new Set(items).size === items.length;
  const validImmediate = sample => !sample || (validSet(sample.listed) && sample.listed.every(k => k.endsWith('.view')) &&
    Object.keys(regions).every(c => [200, 403, 404].includes(sample.get?.[c])));
  const validPoint = point => validSet(point?.rights) && strings(point.conflicts) &&
    isText(point.config?.odoo) && isText(point.config?.grafana) && typeof point.verified === 'boolean' &&
    validImmediate(point.immediate);
  const validCase = item => /^E\d+$/.test(item?.id) && Object.hasOwn(status, item.status) &&
    [item.job, item.department, item.title, item.reason].every(isText) && strings(item.tasks) &&
    validSet(item.required) && validSet(item.allowed) && item.required.every(k => item.allowed.includes(k)) &&
    (item.status === 'hold' ? item.before === null : validPoint(item.before) && isText(item.erp) && isText(item.board)) &&
    Array.isArray(item.steps) && (item.steps.length > 0) === (item.status === 'plan') &&
    (!item.comparison || (item.comparison.total_steps === item.steps.length &&
      Number.isInteger(item.comparison.conflict_steps) && item.comparison.conflict_steps >= 0 &&
      item.comparison.conflict_steps <= item.comparison.total_steps)) &&
    item.steps.every(step => validPoint(step) && isText(step.change) && ['Odoo', 'Grafana'].includes(step.system));
  if (!Array.isArray(data?.cases) || !data.cases.length || !data.cases.every(validCase) ||
      new Set(data.cases.map(c => c.id)).size !== data.cases.length ||
      !keys.every(key => isText(data.catalog?.[key])) || !isText(data.as_of) ||
      !['odoo_states', 'grafana_states', 'checked', 'elapsed_ms'].every(key =>
        Number.isFinite(data.stats?.[key]) && data.stats[key] >= 0)) {
    $('#unavailable').hidden = false;
    return;
  }

  const cases = new Map(data.cases.map(item => [item.id, item]));
  const {catalog, stats} = data;
  const method = `候选范围限于已测试的 ${stats.odoo_states} 种 Odoo 配置和 ${stats.grafana_states} 种 Grafana 配置。每一步都保留已有的必需权限，且不新增越界权限和职责冲突。可行方案优先减少非必需权限，其次减少授权来源，再减少调整步数。`;
  const separation = '同一人不得同时读取同区同事的报价并编辑该区销售看板。';
  const coverage = 'Odoo 在全部获准公司下逐张读取六张测试报价单的状态。只切换当前公司不会收回公司授权。Grafana 在两块测试看板上核查查看权限，并通过受控保存和版本复核验证编辑权限。结果不涵盖其他单据、字段、数据源或操作。';
  const measurements = `全部案例共复核 ${stats.checked} 个双系统检查点（含起点），本地复核合计 ${Number(stats.elapsed_ms.toFixed(2)).toLocaleString('zh-CN')} 毫秒。未实测的步骤仅供推演。耗时不能代表生产环境延迟。`;
  const limits = '合成案例，仅供人工复核。本建议单不代表审批通过，页面不会连接业务系统或变更权限。';
  const points = item => [item.before, ...item.steps];
  const route = (item, index) => `#${item.id}/${index}`;
  const list = values => values.map(key => catalog[key]).join('、') || '无';
  const subtract = (a, b) => a.filter(key => !b.includes(key));
  const verified = point => !point ? '身份待核' : point.verified ? '双系统实测' : '推演待核';
  const required = (item, key) => !item.before ? '岗位要求待核' : item.required.includes(key) ? '岗位必需' :
    item.allowed.includes(key) ? '允许但非必需' : '超出岗位范围';
  const stepName = (item, index) => index ? `第 ${index} 步` : item.steps.length ? '整改前' : '当前权限';
  function evaluate(item, point) {
    return {
      extra: subtract(point.rights, item.allowed),
      missing: subtract(item.required, point.rights),
      optional: subtract(point.rights, item.required).filter(key => item.allowed.includes(key)),
      conflicts: point.conflicts
    };
  }
  function difference(prev, point) {
    return {added: subtract(point.rights, prev.rights), removed: subtract(prev.rights, point.rights)};
  }
  function delta(prev, point) {
    const {added, removed} = difference(prev, point);
    const parts = [];
    if (added.length) parts.push('增加 ' + list(added));
    if (removed.length) parts.push('减少 ' + list(removed));
    return parts.join('，') || '授权来源变化，权限范围不变';
  }

  // An immediate listing and an account-level GET are separate observations.
  // A 404 cannot establish that the account has no access.
  function timing(point) {
    if (!point?.immediate) return null;
    const {listed, get} = point.immediate;
    const views = point.rights.filter(key => key.endsWith('.view'));
    const regionsOf = values => values.map(key => regions[key[0]]).join('、');
    const codes = Object.keys(regions).map(c => regions[c] + ' ' + get[c]).join(' · ');
    const rows = [
      ['变更后立即搜索', regionsOf(listed) || '未搜到看板'],
      ['即时账号 GET', codes],
      ['隔离实例重启后复核', point.verified ? (views.length ? '可查看' + regionsOf(views) : '两块均不可查看') : '待核实']
    ];
    const warning = [];
    if (point.verified && (subtract(listed, views).length || subtract(views, listed).length)) {
      warning.push('即时搜索与复核结果不同');
    }
    if (Object.values(get).includes(404)) warning.push('404 不能证明访问被拒绝');
    return {rows, note: warning.length ? warning.join('，') + '。先暂缓，按账号复核。' : ''};
  }

  function comparison(item) {
    if (!item.comparison) return '';
    const {conflict_steps, total_steps} = item.comparison;
    return `对照实测中，相同的调整若先改 Odoo，${total_steps} 步里有 ${conflict_steps} 步职责重叠。`;
  }

  function headline(item) {
    const {title, before, steps} = item;
    if (!before) return title + '，暂缓跨系统复核';
    const {extra, missing, conflicts} = evaluate(item, before);
    if (conflicts.length) return '同事报价可读，为什么会和看板编辑冲突？';
    if (item.status === 'blocked') return title + '，现有配置无法满足';
    if (item.status === 'match') return title + '，无需调整';
    if (!item.required.length) return title + '，先撤哪个组？';
    if (steps.length && !extra.length && !missing.length) return title + '，权限范围会改变吗？';
    const board = extra.find(key => key.endsWith('.view'));
    if (board) return `${title}后，为什么还能看${regions[board[0]]}销售看板？`;
    if (missing.some(key => key.endsWith('.peer') && before.rights.includes(key[0] + '.edit'))) {
      return title + '，为什么先调整看板？';
    }
    return missing.length ? `${title}，需要补齐哪 ${missing.length} 项权限？` : title;
  }
  function findings(item, point) {
    const {extra, missing, conflicts, optional} = evaluate(item, point);
    const parts = [];
    if (extra.length) parts.push(['extra', `多出 ${extra.length} 项`]);
    if (missing.length) parts.push(['missing', `缺少 ${missing.length} 项`]);
    if (conflicts.length) parts.push(['extra', `${conflicts.length} 处职责冲突`]);
    if (!parts.length) parts.push(['good', '符合岗位要求']);
    if (optional.length) parts.push(['optional', `另有 ${optional.length} 项非必需授权`]);
    return parts;
  }

  function setup() {
    $('#snapshot-date').textContent = data.as_of;
    $('#case-count').textContent = `${cases.size} 人`;
    $('#method').textContent = method;
    $('#coverage').textContent = coverage;
    $('#measurements').textContent = measurements;
    $('#separation').textContent = separation;
    for (const item of cases.values()) {
      const short = item.status === 'plan' ? `${item.steps.length} 步建议` : status[item.status];
      $('#people').insertAdjacentHTML('beforeend', `<a href="${route(item, 0)}" data-case="${item.id}">
        <code>${item.id}</code><span>${esc(item.title)}<small class="${item.status}">${short}</small></span>${icon('right')}</a>`);
      $('#case-picker').add(new Option(`${item.id}　${item.job} · ${short}`, item.id));
    }
    $('#rights').innerHTML = Object.entries(regions).map(([region, name]) => `<tr>
      <th scope="row">${name}</th>${actions.map(action => `<td><button type="button" data-key="${region}.${action}"></button></td>`).join('')}
    </tr>`).join('');
    $('.layout').hidden = false;
  }

  function describe(item) {
    document.title = `${item.id} · ${item.title} · 跨系统权限复核`;
    $('#case-picker').value = item.id;
    $$('[data-case]').forEach(link => link.setAttribute('aria-current', link.dataset.case === item.id ? 'page' : 'false'));
    $('#person').innerHTML = `${icon('person')}<code>${item.id}</code><span>${esc(item.department)}</span><span>${esc(item.job)}</span>`;
    $('#title').textContent = headline(item);
    $('#tasks').innerHTML = `<span class="mobile-dept">${esc(item.department)} · </span>岗位任务　${esc(item.tasks.join('、') || '待核实')}`;
    $('#reason').textContent = item.reason;
    $('#comparison').hidden = !item.comparison;
    $('#comparison').textContent = comparison(item);
    $('#proposal-title').textContent = {plan:'整改建议', hold:'暂缓复核', blocked:'阻断原因', match:'复核结论'}[item.status];
    $('#status').textContent = item.steps.length ? `${item.steps.length} 步` : status[item.status];
    $('#status').className = item.status;
    $('#policy').open = !item.steps.length;
    $('#needed').textContent = '任务必需　' + (item.before ? list(item.required) : '待核实');
    $('#ceiling').textContent = '额外允许　' + (item.before ? list(subtract(item.allowed, item.required)) : '待核实');
    $('#steps').hidden = !item.steps.length;
    $('.mobile-steps').hidden = !item.steps.length;
    $('#step-picker').replaceChildren();
    $('#steps').replaceChildren();
    if (item.steps.length) {
      const sequence = points(item);
      sequence.forEach((point, index) => {
        const name = index ? point.change : '整改前';
        const detail = index ? delta(sequence[index - 1], point) :
          findings(item, point).map(([, label]) => label).join(' · ');
        const caution = timing(point)?.note ? '<span class="caution">需复核</span>' : '';
        $('#steps').insertAdjacentHTML('beforeend', `<a href="${route(item, index)}" data-step="${index}">
          <span class="number">${index}</span><span>${esc(name)}${caution}<small>${esc(detail)}</small></span></a>`);
        $('#step-picker').add(new Option(index ? `${index}. ${name}` : name, String(index)));
      });
    }
    const target = item.steps.at(-1);
    const result = target?.verified ? '建议配置实测' : '建议配置预计';
    const pending = item.steps.flatMap((step, index) => timing(step)?.note ? [index + 1] : []);
    $('#outcome').textContent = target ?
      `${result}${findings(item, target).map(([, label]) => label).join('，')}。` +
        (pending.length ? `第 ${pending.join('、')} 步的即时结果仍需按账号复核。` : '') :
      {match:'当前配置无需调整。', hold:'需先核对两套系统的账号归属，再复核实际权限。',
        blocked:'现有候选配置中没有可行方案。需由岗位负责人和系统管理员共同复核。'}[item.status];
  }

  // The matrix compares effective access against two bounds. A missing identity has no observation.
  function state(item, point, key) {
    if (!point) return ['unknown', 'dot', '待核'];
    const has = point.rights.includes(key);
    if (item.required.includes(key)) return has ? ['good', 'check', '符合'] : ['missing', 'minus', '缺少'];
    if (has) return item.allowed.includes(key) ? ['optional', 'check', '可选'] : ['extra', 'plus', '多出'];
    return ['none', 'lock', '无权'];
  }

  function relevant(item, index) {
    const sequence = points(item);
    const point = sequence[index];
    if (!point) return item.required[0] || keys[0];
    const {extra, missing} = evaluate(item, point);
    if (point.conflicts.length) {
      const peer = point.rights.find(key => key.endsWith('.peer') && point.rights.includes(key[0] + '.edit'));
      if (peer) return peer;
    }
    if (index) {
      const {added, removed} = difference(sequence[index - 1], point);
      if (added.length || removed.length) return removed[0] || added[0];
    }
    const board = extra.find(key => key.endsWith('.view')) ||
      (item.before.config.grafana.includes('华南个人直授') && point.rights.includes('B.view') ? 'B.view' : null);
    return board || extra[0] || missing[0] || item.required[0] || keys[0];
  }

  function reading(point, key) {
    if (!point) return '待核实';
    const can = point.rights.includes(key);
    if (key.endsWith('.edit')) return can ? '可保存' : '不可保存';
    if (key.endsWith('.view')) return can ? '可查看' : '不可查看';
    return can ? '状态可读' : '状态不可读';
  }

  function proof(item, index, key) {
    const sequence = points(item);
    const point = sequence[index];
    const history = sequence.map(p => (p && !p.verified ? '预计' : '') + reading(p, key));
    const details = [required(item, key)];
    if (index) details.push(`上一步${history[index - 1]}`);
    details.push(`${index ? '本步' : item.steps.length ? '整改前' : '当前'}${history[index]}`);
    if (index < item.steps.length) details.push(`建议调整后${history.at(-1)}`);
    const [tone] = state(item, point, key);
    $('#resource').innerHTML = `${icon('proof')}${esc(catalog[key])}<code>${key}</code><small>选择格子追踪权限</small>`;
    $('#reading').innerHTML = details.map((text, i) =>
      `<span class="${i === (index ? 2 : 1) ? tone : ''}">${text}</span>`).join('');
    $$('[data-key]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.key === key)));
  }
  function inspect(item, index) {
    const sequence = points(item);
    const point = sequence[index];
    $('#stage').textContent = stepName(item, index) + (index ? ' · ' + point.system : '');
    $('#verified').innerHTML = `${icon(point?.verified ? 'check' : 'info')}${verified(point)}`;
    $('#verified').className = point?.verified ? 'good' : 'missing';
    const audit = timing(point);
    $('#summary').innerHTML = point
      ? findings(item, point).map(([tone, text]) => `<strong class="${tone}">${text}</strong>`).join('') +
        `<span>具备 ${point.rights.length} 项权限</span>` +
        (audit?.note ? '<strong class="missing">暂缓验收</strong>' : '')
      : '<strong class="missing">身份未确认</strong><span>无法判定实际权限</span>';
    $('#conflicts').hidden = !point?.conflicts.length;
    $('#conflicts').innerHTML = point?.conflicts.length ? `${icon('warn')}${esc(point.conflicts.join('，'))}` : '';
    $$('[data-key]').forEach(button => {
      const key = button.dataset.key;
      const [tone, symbol, label] = state(item, point, key);
      button.className = tone;
      button.innerHTML = `${icon(symbol)}${label}`;
      button.setAttribute('aria-label', [catalog[key], required(item, key), reading(point, key), label].join('，'));
    });
    proof(item, index, selected || relevant(item, index));
    const account = (system, id) => {
      const field = system.toLowerCase();
      const config = point?.config[field];
      const prev = sequence[index - 1]?.config[field];
      const change = prev && prev !== config ? `<span class="previous">${esc(prev)} → </span>` : '';
      return `<div><dt>${system}<code>${esc(id || '待核')}</code></dt>
        <dd>${change}${esc(config || '账号归属待核，配置未知')}</dd></div>`;
    };
    $('#accounts').innerHTML = account('Odoo', item.erp) + account('Grafana', item.board);
    $('#immediate').hidden = !audit;
    $('#immediate').innerHTML = audit ? `<dl>${audit.rows.map(([label, value]) =>
      `<div><dt>${label}</dt><dd>${esc(value)}</dd></div>`).join('')}</dl>` +
      (audit.note ? `<p>${icon('warn')}${esc(audit.note)}</p>` : '') : '';
    $$('[data-step]').forEach(link => link.setAttribute('aria-current', +link.dataset.step === index ? 'step' : 'false'));
    $('#step-picker').value = String(index);
    $('#previous').disabled = !index;
    $('#next').disabled = index === item.steps.length;
  }
  function report(item) {
    const lines = ['Access Risk  |  跨系统权限复核 · 只读整改建议单', limits, '',
      `${item.id}  ${item.department} / ${item.job}    快照 ${data.as_of}`,
      `${item.title}  ·  ${status[item.status]}`, item.reason, '',
      `账号    Odoo ${item.erp || '待核'} / Grafana ${item.board || '待核'}`,
      '任务    ' + (item.tasks.join('、') || '待核实'), '必需    ' + (item.before ? list(item.required) : '待核实'),
      '允许    ' + (item.before ? list(item.allowed) : '待核实'), separation, ''];
    if (item.comparison) lines.push(comparison(item), '');
    points(item).forEach((point, index, sequence) => {
      if (!point) {
        lines.push('身份未确认，权限与配置未知。须先核对账号归属，暂不生成调整步骤。', '');
        return;
      }
      const checks = evaluate(item, point);
      lines.push(`${stepName(item, index)}${index ? ` · ${point.system} · ${point.change}` : ''}  [${verified(point)}]`,
        'Odoo    ' + point.config.odoo, 'Grafana ' + point.config.grafana);
      if (index) lines.push('变化    ' + delta(sequence[index - 1], point));
      lines.push('具备    ' + list(point.rights), '多出    ' + list(checks.extra), '缺少    ' + list(checks.missing),
        '非必需且允许    ' + list(checks.optional), '职责冲突    ' + (point.conflicts.join('、') || '无'));
      const audit = timing(point);
      if (audit) {
        for (const [label, value] of audit.rows) lines.push(label + '    ' + value);
        if (audit.note) lines.push(audit.note);
      }
      lines.push('');
    });
    return [...lines, '核查范围与方案依据', method, coverage, measurements, limits].join('\r\n');
  }
  function download(item) {
    const file = new Blob(['\uFEFF', report(item)], {type:'text/plain;charset=utf-8'});
    const url = URL.createObjectURL(file);
    const link = document.createElement('a');
    link.href = url;
    link.download = `AccessRisk-${item.id}-${data.as_of}.txt`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
    $('#notice').textContent = `已生成 ${item.id} 的只读建议单。`;
  }

  let current, index, selected;
  function render() {
    const [id, n] = location.hash.slice(1).split('/');
    const item = cases.get(id) || data.cases[0];
    index = item.id === id && /^\d+$/.test(n) && Number(n) <= item.steps.length ? Number(n) : 0;
    const hash = route(item, index);
    if (location.hash !== hash) history.replaceState(null, '', hash);
    if (current !== item) {
      selected = null;
      describe(item);
    }
    current = item;
    inspect(item, index);
  }

  setup();
  render();
  window.addEventListener('hashchange', render);
  $('#case-picker').addEventListener('change', event => { location.hash = route(cases.get(event.target.value), 0); });
  $('#step-picker').addEventListener('change', event => { location.hash = route(current, event.target.value); });
  $('#previous').addEventListener('click', () => { location.hash = route(current, index - 1); });
  $('#next').addEventListener('click', () => { location.hash = route(current, index + 1); });
  $('#export').addEventListener('click', () => download(current));
  $('#rights').addEventListener('click', event => {
    const button = event.target.closest('[data-key]');
    if (button) {
      selected = button.dataset.key;
      proof(current, index, selected);
    }
  });
  $('#people').addEventListener('click', event => {
    if (event.target.closest('a') && !event.metaKey && !event.ctrlKey && !event.shiftKey) {
      window.scrollTo(0, 0);
    }
  });
  $('#steps').addEventListener('click', event => {
    if (!event.target.closest('a') || event.metaKey || event.ctrlKey || event.shiftKey) return;
    if (window.matchMedia('(max-width: 810px)').matches) {
      $('.inspect').scrollIntoView({block:'start'});
      $('#step-picker').focus({preventScroll:true});
    }
  });
  $('#steps').addEventListener('keydown', event => {
    const links = $$('[data-step]');
    const position = links.indexOf(event.target);
    const next = {ArrowUp:position - 1, ArrowDown:position + 1, Home:0, End:links.length - 1}[event.key];
    if (position < 0 || !links[next]) return;
    event.preventDefault();
    links[next].focus();
    location.hash = links[next].hash;
  });
  $('#rights').addEventListener('keydown', event => {
    const button = event.target.closest('[data-key]');
    if (!button) return;
    const position = keys.indexOf(button.dataset.key);
    const offset = {ArrowLeft:-1, ArrowRight:1, ArrowDown:actions.length, ArrowUp:-actions.length}[event.key];
    if (!offset) return;
    event.preventDefault();
    const target = $$('[data-key]')[position + offset];
    if (target) {
      target.focus();
      selected = target.dataset.key;
      proof(current, index, selected);
    }
  });
})();
