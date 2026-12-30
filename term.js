(function termReview() {
  'use strict';
  const $ = selector => document.querySelector(selector);
  const $$ = selector => [...document.querySelectorAll(selector)];
  const esc = value => String(value).replace(/[&<>"']/g, c =>
    ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
  const icons = {
    back: 'm9 5-7 7 7 7M2 12h20',
    out: 'M6 18 18 6M7 6h11v11',
    lock: 'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3m-4 5v1',
    person: 'M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4 21v-2c0-7 16-7 16 0v2',
    download: 'M12 3v12M7 10l5 5 5-5M4 16v4h16v-4',
    upload: 'M12 15V3M7 8l5-5 5 5M4 16v4h16v-4',
    calendar: 'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2Zm2-3v6m10-6v6M3 11h18M8 15h2m4 0h2',
    down: 'm6 9 6 6 6-6',
    left: 'm15 6-6 6 6 6',
    right: 'm9 6 6 6-6 6',
    chart: 'M3 3v18h18M8 16v-5m5 5V5m5 11V8',
    fork: 'M12 21v-4c0-5-7-4-7-9V3m-3 3 3-3 3 3m4 11c0-5 7-4 7-9V3m-3 3 3-3 3 3',
    paper: 'M14 2H5v20h14V7l-5-5Zm0 0v6h5M9 12h6m-6 4h4',
    info: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 11v5m0-9v.2',
    check: 'm4 12 5 5L20 6',
    warn: 'M12 3 2 21h20zM12 10v4m0 3v.1'
  };
  const icon = key => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[key]}"/></svg>`;
  $$('[data-icon]').forEach(el => { el.innerHTML = icon(el.dataset.icon); });

  const regions = {A:'华东', B:'华南'};
  const labels = {self:'本人报价', pool:'待分配报价', peer:'同事报价', view:'查看看板', edit:'编辑看板'};
  const keys = Object.keys(regions).flatMap(region => Object.keys(labels).map(col => region + '.' + col));
  const name = key => regions[key[0]] + ' · ' + labels[key.slice(2)];
  const names = rights => rights.map(name).join('、') || '无';
  const statuses = {plan:'建议调整', match:'无需调整', blocked:'方案受阻', hold:'暂缓复核'};
  const guards = {stale:'旧方案失效', partial:'已执行部分步骤', ready:'原方案可复核', hold:'旧方案暂缓'};
  const minus = (a, b) => a.filter(k => !b.includes(k));
  const same = (a, b) => !minus(a, b).length && !minus(b, a).length;
  const unique = values => new Set(values).size === values.length;
  const activeOn = (ticket, date) => ticket.start <= date && date < ticket.end;
  const isBoard = key => ['view', 'edit'].includes(key.slice(2));
  const dateLabel = date => date.slice(5).replace('-', '/');
  const localPage = location.protocol === 'file:';
  const sample = window.TERM_REVIEW;
  let report, item, index, point, all = false;
  const privateMode = () => report !== sample;

  // Only the bounded, de-identified report format may enter the workbench.
  function fields(value, required, optional = []) {
    return value && typeof value === 'object' && !Array.isArray(value) &&
      required.every(key => Object.hasOwn(value, key)) &&
      Object.keys(value).every(key => required.includes(key) || optional.includes(key));
  }
  const text = (s, length = 80) => typeof s === 'string' && s.length && s.length <= length * 2 &&
    [...s].length <= length && s.trim() === s && s.normalize('NFC') === s && !/[\p{C}\p{Zl}\p{Zp}]/u.test(s);
  const code = id => typeof id === 'string' && /^[A-Za-z0-9_-]{1,32}$/.test(id);
  const array = (a, max, min = 0) => Array.isArray(a) && a.length >= min && a.length <= max;
  const rights = a => array(a, keys.length) && unique(a) && a.every(key => keys.includes(key));
  const date = d => typeof d === 'string' && /^(?!0000)\d{4}-\d{2}-\d{2}$/.test(d) &&
    Number.isFinite(Date.parse(d)) && new Date(d).toISOString().slice(0, 10) === d;
  const validTicket = t => fields(t, ['id','label','start','end','rights'], ['optional']) &&
    code(t.id) && text(t.label) && date(t.start) && date(t.end) && t.start < t.end &&
    rights(t.rights) && t.rights.length && (!Object.hasOwn(t, 'optional') ||
      (rights(t.optional) && t.optional.every(k => !t.rights.includes(k))));
  function validSnapshot(s, step) {
    const expected = ['state','config','rights','conflicts','verified'];
    if (step) expected.push('change', 'system');
    return fields(s, expected) && array(s.state, 4, 4) &&
      ['none','own','all'].includes(s.state[0]) && ['none','invoice','readonly'].includes(s.state[1]) &&
      ['A','AB'].includes(s.state[2]) && Number.isInteger(s.state[3]) && s.state[3] >= 0 && s.state[3] < 32 &&
      fields(s.config, ['odoo','grafana']) && text(s.config.odoo) && text(s.config.grafana) &&
      rights(s.rights) && array(s.conflicts, 2) && s.conflicts.every(s => text(s)) &&
      typeof s.verified === 'boolean' && (!step || (['Odoo','Grafana'].includes(s.system) && text(s.change)));
  }
  const agrees = (s, p) => s.listed === p.expected && s.get === (p.expected ? 200 : 403);
  function validProbe(p) {
    return fields(p, ['zone','expected','samples','outcome']) && ['A','B'].includes(p.zone) &&
      typeof p.expected === 'boolean' && ['confirmed','hold'].includes(p.outcome) &&
      array(p.samples, 100, 1) && p.samples.every((s, i) =>
        fields(s, ['ms','listed','get']) && Number.isFinite(s.ms) && s.ms >= 0 && s.ms < 1800000 &&
        (!i || s.ms > p.samples[i - 1].ms) && typeof s.listed === 'boolean' && [200,403,404].includes(s.get)) &&
      (p.outcome !== 'confirmed' || (p.samples.length >= 2 && p.samples.slice(-2).every(s => agrees(s, p))));
  }
  function validGuard(g) {
    return fields(g, ['status','reason','old_steps']) && typeof g.status === 'string' && Object.hasOwn(guards, g.status) &&
      text(g.reason, 240) && array(g.old_steps, 12) && g.old_steps.every(s => text(s));
  }
  function validPoint(p, tickets, local) {
    if (!fields(p, ['date','active','starting','expired','required','allowed','status','reason',
      'before','steps','guard','probe']) || !date(p.date) || typeof p.status !== 'string' || !Object.hasOwn(statuses, p.status) ||
      !text(p.reason, 240) || !rights(p.required) || !rights(p.allowed) ||
      !(p.status === 'hold' && p.before === null || validSnapshot(p.before, false)) ||
      !array(p.steps, 12) || (p.status === 'plan') !== !!p.steps.length ||
      !p.steps.every(s => validSnapshot(s, true)) ||
      (p.probe !== null && (local || !validProbe(p.probe))) ||
      (p.guard !== null && (local || !validGuard(p.guard)))) return false;
    const active = tickets.filter(t => activeOn(t, p.date));
    const refs = (ids, rows) => array(ids, tickets.length) && unique(ids) && same(ids, rows.map(t => t.id));
    if (!refs(p.active, active) || !refs(p.starting, tickets.filter(t => t.start === p.date)) ||
      !refs(p.expired, tickets.filter(t => t.end === p.date))) return false;
    const required = active.flatMap(t => t.rights);
    const ceiling = required.concat(active.flatMap(t => t.optional || []));
    if (!same(p.required, required) || !same(p.allowed, ceiling)) return false;
    if (p.status === 'hold') return true;
    if (!active.length) return false;
    if (p.status === 'blocked') return true;
    const end = p.steps.at(-1) || p.before;
    return !minus(required, end.rights).length && !minus(end.rights, ceiling).length && !end.conflicts.length;
  }
  function validReport(data, local) {
    if (!fields(data, ['schema','catalog','cases']) || data.schema !== 'accessrisk.term.v1' ||
      !fields(data.catalog, keys) || !keys.every(k => data.catalog[k] === name(k)) ||
      !array(data.cases, 100, 1)) return false;
    for (const row of data.cases) {
      if (!fields(row, ['id','title','department','job','erp','board','tickets','points']) ||
        ![row.id,row.erp,row.board].every(code) || ![row.title,row.department,row.job].every(s => text(s)) ||
        !array(row.tickets, 16) || !row.tickets.every(validTicket) || !array(row.points, 34, 1) ||
        !row.points.every((p, i) => validPoint(p, row.tickets, local) && (!i || p.date > row.points[i - 1].date))) {
        return false;
      }
    }
    const distinct = ids => unique(ids.map(id => id.toLowerCase()));
    return ['id','erp','board'].every(field => distinct(data.cases.map(row => row[field]))) &&
      distinct(data.cases.flatMap(row => row.tickets.map(t => t.id)));
  }

  function landing(row) {
    const urgent = row.points.findIndex(p => p.status === 'blocked' || p.status === 'hold' || p.guard);
    if (urgent !== -1) return urgent;
    const change = row.points.findIndex(p => p.expired.length || p.starting.length || p.steps.length);
    return Math.max(0, change);
  }
  function caption(p) {
    const note = p.guard ? guards[p.guard.status] : statuses[p.status];
    return `<small class="${p.guard ? 'hold' : p.status}">${dateLabel(p.date)} · ${note}</small>`;
  }
  // Private reports use buttons with numeric indices. Only bundled cases have public URLs.
  function choice(kind, position, id, n, body) {
    const attr = `data-${kind}="${position}"`;
    return privateMode() ? `<button type="button" ${attr}>${body}</button>` :
      `<a href="#${id}/${n}" ${attr}>${body}</a>`;
  }
  function setup(data) {
    report = data;
    item = null;
    all = false;
    const local = privateMode();
    $('#mode').textContent = local ? '本机报告 · 推演' : '合成案例 · 只读';
    $('#brief-mode').textContent = local ? '本机推演' : '合成案例';
    $('#local-banner').hidden = !local;
    $('#boundary').textContent = local ? '本机推演 · 仅供复核，不执行变更' : '合成数据 · 仅供复核，不执行变更';
    $('#evidence-note').textContent = local ? '本机报告仅展示推演。请由授权人员独立确认身份、审批和实际权限。' :
      '实测来自隔离测试环境中的合成账号。未实测的步骤仅作推演。看板标题仍能搜到，不代表本人还能打开。请分开核对搜索结果和账号读取结果。';
    $('#count').textContent = data.cases.length + ' 人';
    $('#case-picker').replaceChildren();
    $('#cases').innerHTML = data.cases.map((row, i) => {
      const n = landing(row);
      $('#case-picker').add(new Option(`${row.id}　${row.title}`, local ? String(i) : row.id));
      return choice('case', local ? i : row.id, row.id, n,
        `<code>${row.id}</code><span>${esc(row.title)}${caption(row.points[n])}</span>${icon('right')}`);
    }).join('');
    $('#local').open = false;
    $('#error').hidden = true;
    $('#error').textContent = '';
    $('#method').open = false;
    $('#notice').textContent = '';
    $('.layout').hidden = false;
    if (local) display(data.cases[0], 0);
    else fromHash();
  }
  function fromHash() {
    if (privateMode()) return;
    const parts = /^#([A-Za-z0-9_-]{1,32})\/(\d+)$/.exec(location.hash);
    const chosen = parts && sample.cases.find(row => row.id === parts[1]);
    const row = chosen || sample.cases[0];
    const n = chosen && Number(parts[2]) < row.points.length ? Number(parts[2]) : landing(row);
    const hash = `#${row.id}/${n}`;
    if (location.hash !== hash) history.replaceState(null, '', hash);
    display(row, n);
  }
  function go(row, n) {
    if (privateMode()) display(row, n);
    else location.hash = `${row.id}/${n}`;
  }
  function eventName(p, i) {
    if (p.starting.length && p.expired.length) return '交接';
    if (p.expired.length) return '到期';
    if (p.starting.length) return '生效';
    return i ? '复核' : '起点';
  }
  function chooseCase() {
    const queue = $('#queue-link');
    queue.href = privateMode() ? 'governance.html#request/wide' : 'queue.html#' + item.id;
    queue.lastElementChild.textContent = privateMode() ? '工作台' : '复核清单';
    const i = report.cases.indexOf(item);
    $('#case-picker').value = privateMode() ? String(i) : item.id;
    $$('[data-case]').forEach((link, j) => {
      if (link.getAttribute('aria-current') === 'page' && i !== j) {
        const row = report.cases[j];
        link.querySelector('small').outerHTML = caption(row.points[landing(row)]);
        if (!privateMode()) link.hash = `#${row.id}/${landing(row)}`;
      }
      link.setAttribute('aria-current', i === j ? 'page' : 'false');
    });
    $('#person').innerHTML = `${icon('person')}<code>${item.id}</code><span>${esc(item.department)}</span><span>${esc(item.job)}</span>`;
    $('#position').textContent = `岗位　${item.id} · ${item.department} · ${item.job}`;
    $('#date-picker').replaceChildren();
    const compact = item.points.length > 5;
    $('#date-control').hidden = !compact;
    $('#dates').hidden = compact;
    $('#dates').innerHTML = item.points.map((p, n) => {
      const event = eventName(p, n);
      $('#date-picker').add(new Option(`${p.date} · ${event}`, String(n)));
      return compact ? '' : choice('point', n, item.id, n,
        `<time datetime="${p.date}">${dateLabel(p.date)}</time> <span>${event}</span>`);
    }).join('');
  }
  const target = () => point.steps.at(-1) || point.before;
  const canDecide = () => point.status === 'plan' || point.status === 'match';
  function headline() {
    if (!point.active.length && point.status === 'hold') return '没有有效工单，先核实剩余职责';
    if (point.guard || point.status !== 'plan') return item.title;
    if (point.starting.length === 1 && !point.expired.length) {
      return item.tickets.find(t => t.id === point.starting[0]).label + '开始生效';
    }
    if (point.expired.length !== 1 || point.starting.length) return item.title;
    const ended = item.tickets.find(t => t.id === point.expired[0]);
    // Call out a continuing duty in the same region as the expiring one.
    const remaining = item.tickets.filter(t => point.active.includes(t.id) &&
      t.rights.some(k => ended.rights.some(old => old[0] === k[0]) && point.before.rights.includes(k)));
    if (remaining.length === 1 && remaining[0].rights.length === 1) {
      const [key] = remaining[0].rights;
      if (key.endsWith('.view')) return `${ended.label}到期，仍需查看${regions[key[0]]}看板`;
    }
    return ended.label + '到期';
  }
  function decision() {
    if (!canDecide()) return statuses[point.status];
    const before = point.before.rights;
    const after = target().rights;
    const lose = minus(before, after).length;
    const gain = minus(after, before).length;
    const keep = after.length - gain;
    const result = [];
    if (lose) result.push(`收回 ${lose} 项`);
    if (gain) result.push(`补齐 ${gain} 项`);
    if (!lose && !gain) result.push(point.steps.length ? '仅调整授权来源' : '无需调整');
    if (keep) result.push(`保留 ${keep} 项`);
    return (point.steps.length ? '建议' : '') + result.join('，');
  }
  function display(row, n) {
    const switched = item !== row;
    item = row;
    index = n;
    point = row.points[n];
    if (switched) chooseCase();
    const current = $('#cases [aria-current=page]');
    if (!privateMode()) current.hash = `#${row.id}/${n}`;
    current.querySelector('small').outerHTML = caption(point);
    const rail = $('.rail');
    if (switched && rail.clientHeight) {
      const bottom = current.offsetTop + current.offsetHeight;
      const visible = Math.min(rail.clientHeight, innerHeight - rail.getBoundingClientRect().top);
      if (current.offsetTop < rail.scrollTop || bottom > rail.scrollTop + visible) {
        rail.scrollTop = current.offsetTop - rail.clientHeight / 2;
      }
    }
    document.title = privateMode() ? '本机推演 · 临时授权到期' : `${row.id} · ${row.title} · 临时授权到期`;
    $('#title').textContent = headline();
    $('#verdict').innerHTML = `<time datetime="${point.date}">${point.date}</time>
      <span>${point.active.length} 单有效</span><strong class="${point.status}">${decision()}</strong>`;
    $$('[data-point]').forEach(link => link.setAttribute('aria-current', +link.dataset.point === n ? 'step' : 'false'));
    $('#date-picker').value = String(n);
    $('#previous').disabled = !n;
    $('#next').disabled = n === row.points.length - 1;
    drawTickets();
    drawRights();
    drawPlan();
  }

  function ticketStatus(t) {
    if (t.end === point.date) return ['ending', '当日到期'];
    if (t.start === point.date) return ['current', '当日生效'];
    if (t.end < point.date) return ['past', '已到期'];
    return activeOn(t, point.date) ? ['current', '有效'] : ['future', '未生效'];
  }
  function ticketScope(t) {
    return '必需　' + names(t.rights) + (t.optional?.length ? '　另允许　' + names(t.optional) : '');
  }
  function drawTickets() {
    // Columns are review events, not elapsed time. The start and end dates remain explicit.
    const dates = item.points.map(p => p.date);
    const column = date => {
      const position = dates.findIndex(d => d >= date);
      if (position === -1) return 100;
      if (!position && dates[0] > date) return 0;
      return (position + (dates[position] === date ? .5 : 0)) * 100 / dates.length;
    };
    const cursor = column(point.date);
    $('#tickets').innerHTML = item.tickets.map(t => {
      const [tone, status] = ticketStatus(t);
      const start = column(t.start);
      const end = column(t.end);
      return `<details class="ticket ${tone}">
        <summary><span class="task"><code>${t.id}</code>${esc(t.label)}</span>
          <span class="range"><time datetime="${t.start}">${dateLabel(t.start)}</time> → <time datetime="${t.end}">${dateLabel(t.end)}</time></span>
          <svg class="track" aria-hidden="true" viewBox="0 0 100 36" preserveAspectRatio="none">
            <rect y="14" width="100" height="8" rx=".7" ry="4" class="bed"/>
            <rect x="${start}" y="14" width="${end - start}" height="8" rx=".7" ry="4" class="bar-fill"/>
            <path d="M${cursor} 0v36" vector-effect="non-scaling-stroke" class="cursor"/>
          </svg>
          <span class="ticket-state">${status}${icon('down')}</span>
        </summary>
        <p>${t.start} 生效，${t.end} 到期。${ticketScope(t)}</p>
      </details>`;
    }).join('') || '<p class="empty">清单中暂无工单，请先核实职责。</p>';
  }

  const support = (ticket, key) => ticket.rights.includes(key) || ticket.optional?.includes(key);
  const reading = (snapshot, key) => !snapshot ? '未知' : !snapshot.rights.includes(key) ? '无' :
    key.endsWith('.edit') ? '可编辑' : key.endsWith('.view') ? '可查看' : '可读';
  function advice(key) {
    if (point.status === 'hold') return ['hold','待核'];
    const has = point.before.rights.includes(key);
    if (point.status === 'blocked') {
      const duties = [key[0] + '.peer', key[0] + '.edit'];
      if (duties.includes(key) && duties.every(k => point.required.includes(k))) return ['blocked','冲突'];
      if (has && !point.allowed.includes(key)) return ['blocked','越界'];
      if (!has && point.required.includes(key)) return ['blocked','缺少'];
      return ['hold','待核'];
    }
    if (!target().rights.includes(key)) return has ? ['remove','收回'] : ['quiet','不开通'];
    if (!has) return ['add','补齐'];
    return point.required.includes(key) ? ['match','保留'] : ['optional','附带'];
  }
  function evidence(key) {
    const allTickets = item.tickets.filter(t => support(t, key));
    const active = allTickets.filter(t => point.active.includes(t.id));
    const ended = allTickets.filter(t => t.end === point.date);
    const merged = [...active, ...ended];
    const order = merged.map(t => {
      if (ended.includes(t)) return `<span class="ended"><s>${t.id}</s> 到期</span>`;
      return `<span>${t.id}${t.rights.includes(key) ? '' : ' 可选'}</span>`;
    }).join('') || (point.status === 'hold' ? '待核' : '无');
    const detail = allTickets.map(t => {
      const purpose = t.rights.includes(key) ? '必需' : '可选';
      return `${t.id} ${t.label}（${purpose}）· ${t.start} 生效，${t.end} 到期`;
    });
    const policy = point.status === 'hold' ? '任务范围待核' :
      point.required.includes(key) ? '任务必需' : point.allowed.includes(key) ? '允许但非必需' : '超出本期授权范围';
    const sequence = [point.before, ...point.steps];
    const trace = sequence.map((s, i) =>
      (i ? `第 ${i} 步` : '起点') + reading(s, key)).join(' → ');
    const configs = sequence.map(s => s?.config[isBoard(key) ? 'grafana' : 'odoo'] || '待核');
    const path = configs.filter((v, i) => v !== configs[i - 1]).join(' → ');
    return {order, detail, policy, trace, path};
  }
  function drawRights() {
    const relevant = keys.filter(k => item.tickets.some(t => support(t, k)) ||
      point.before?.rights.includes(k) || point.steps.some(s => s.rights.includes(k)));
    const show = all || !relevant.length ? keys : relevant;
    const affected = new Set(show.filter(k => ['remove','add','blocked'].includes(advice(k)[0])).map(k => k[0]));
    $('#all').hidden = !relevant.length || relevant.length === keys.length;
    $('#all').setAttribute('aria-pressed', String(all));
    $('#all').textContent = all ? '只看相关项' : '全部 10 项';
    // Keep each region together and bring the one with a change to the top.
    $('#rights').innerHTML = [...show].sort((a, b) => affected.has(b[0]) - affected.has(a[0])).map(key => {
      const [tone, label] = advice(key);
      const {order, detail, policy, trace, path} = evidence(key);
      const id = 'source-' + key.replace('.', '-');
      const system = isBoard(key) ? 'Grafana' : 'Odoo';
      return `<tr data-key="${key}">
        <th scope="row"><button type="button" aria-expanded="false" aria-controls="${id}" aria-label="${system} ${name(key)}，查看权限依据">
          <span class="${system}">${icon(isBoard(key) ? 'chart' : 'paper')}</span>${name(key)}</button></th>
        <td><div class="orders">${order}</div></td>
        <td>${reading(point.before, key)}</td>
        <td><span class="advice ${tone}">${label}</span>${icon('down')}</td>
      </tr>
      <tr class="detail" id="${id}" hidden><td colspan="4">
        <b>${system}　${name(key)}　${key}</b> · ${policy}
        <p>${detail.length ? detail.map(esc).join('<br>') : '本次清单中没有对应工单。'}</p>
        <p>系统配置　${esc(path)}</p><p>${trace}</p>
      </td></tr>`;
    }).join('');
    $('#required').textContent = '有效任务必需　' + names(point.required);
    $('#allowed').textContent = '额外允许　' + names(minus(point.allowed, point.required));
    if (point.status === 'hold') $('#allowed').textContent += '。依据尚待确认，暂不据此调整。';
  }
  function changes(previous, next) {
    const removed = minus(previous.rights, next.rights);
    const added = minus(next.rights, previous.rights);
    const parts = [];
    if (removed.length) parts.push('收回 ' + names(removed));
    if (added.length) parts.push('增加 ' + names(added));
    return parts.join('。') || '授权来源改变，有效权限不变';
  }
  function measured(state) {
    if (!state) return '起点待核';
    return state.verified && !privateMode() ? '双系统实测' : '推演待核';
  }
  function evidenceLabel(state) {
    const checked = state?.verified && !privateMode();
    return `<span class="verified ${checked ? 'match' : 'quiet'}">${icon(checked ? 'check' : 'info')}${measured(state)}</span>`;
  }
  // Keep optional lab observations separate from the report and its import schema.
  function handoff() {
    const {guard, before, required, steps} = point;
    if (privateMode() || !guard || !['T05','T06','T07'].includes(item.id)) return;
    const h = window.TERM_HANDOFF?.[item.id];
    if (!h || !before || h.decision !== guard.status || h.blind_attempts !== guard.old_steps.length ||
        ![h.done, h.resumed, h.renewed].every(n => Number.isInteger(n) && n >= 0 && n <= 2) ||
        h.resumed + h.renewed !== steps.length) return;
    const observed = [h.revisit, h.guarded, h.blind, h.final];
    if (![h.initial, ...observed].every(s => s && array(s.odoo, 3, 3) && array(s.grafana, 2, 1) &&
        [1, 2].includes(s.revision) && [s.rights, s.required, s.missing, s.excess].every(rights) &&
        same(s.missing, minus(s.required, s.rights)) && same(s.excess, minus(s.rights, s.required))) ||
        !observed.every(s => same(s.required, required)) || !same(h.revisit.rights, before.rights) ||
        !same(h.final.rights, target().rights) || h.final.missing.length || h.final.excess.length) return;

    // Show the case narrative only when the associated difference was observed.
    const partial = h.decision === 'partial';
    let change, checked, blind;
    if (partial) {
      if (item.id !== 'T05' || h.lost !== 'hold' || h.done !== 1 || h.resumed !== 1 || h.renewed ||
          h.initial.odoo[2] !== 'AB' || h.revisit.odoo[2] !== 'A' ||
          ![h.guarded, h.blind].every(s => same(s.rights, h.final.rights))) return;
      change = 'Odoo 公司范围已缩至华东，第一步回执缺失。';
      checked = '先暂停。补齐回执后，只退出华南查看团队。';
      blind = '重复尝试调整已经收窄的 Odoo 公司范围。';
    } else {
      if (h.decision !== 'stale' || h.lost !== null || h.done || h.resumed ||
          !same(h.guarded.rights, h.revisit.rights)) return;
      const extra = h.guarded.excess.length;
      if (item.id === 'T06') {
        if (h.initial.revision >= h.revisit.revision || !same(h.blind.missing, ['B.view']) ||
            h.blind.excess.length || !point.active.includes('W63')) return;
        change = `清单从第 ${h.initial.revision} 版更新到第 ${h.revisit.revision} 版，续单 W63 仍需华南看板。`;
        checked = `暂停后保住看板，待批时多留 ${extra} 项华南报价权限。`;
        blind = '误撤华南看板查看权，无法按续单 W63 核数。';
      } else {
        if (item.id !== 'T07' || !h.initial.grafana.includes('south') || !h.revisit.grafana.includes('direct') ||
            !same(h.initial.rights, h.revisit.rights) || !same(h.blind.excess, ['B.view']) || h.blind.missing.length) return;
        change = '华南看板由团队授权改为个人直授，可见范围没变。';
        checked = `暂停待批时，华南报价和看板共多留 ${extra} 项权限。`;
        blind = '退组无法撤掉个人直授，华南看板仍能打开。';
      }
    }
    const paths = [
      ['执行前重查', `${partial ? '接续' : '旧方案'} ${h.resumed} 步`, checked],
      ['照旧执行', `尝试 ${h.blind_attempts} 步`, blind]
    ];
    const outcome = partial ? '两条路径最终权限相同' : `重查后另行模拟审批，执行 ${h.renewed} 步`;
    const actions = partial ? '' : steps.map(s => s.change).join('，') + '。';
    const end = `${actions}保留 ${h.final.rights.length} 项，所需权限齐全，无超额。`;
    return {change, paths, outcome, end};
  }
  function guardDetails(guard) {
    const plan = `<ol>${guard.old_steps.map(s => `<li>${esc(s)}</li>`).join('')}</ol>`;
    const lab = handoff();
    if (!lab) return `<details><summary>原步骤，仅供对照${icon('down')}</summary>${plan}</details>`;
    return `<details id="handoff">
      <summary>${icon('fork')}<span>交接实测 · 重查与照旧执行</span>${icon('down')}</summary>
      <div class="comparison">
        <div class="original"><b>旧方案</b>${plan}</div>
        <p class="changed">${esc(lab.change)}</p>
        <div class="paths">${lab.paths.map(([title, count, note]) =>
          `<section><h4>${title}<span>${count}</span></h4><p>${esc(note)}</p></section>`).join('')}</div>
        <div class="completed"><b>${icon('check')}${lab.outcome}</b>${esc(lab.end)}</div>
        <small>两组独立合成账号从同一状态出发，仅在隔离环境中操作。</small>
      </div></details>`;
  }
  function drawPlan() {
    $('#plan-title').textContent = {match:'复核结论', blocked:'受阻原因', hold:'待核事项', plan:'整改建议'}[point.status];
    $('#status').textContent = point.steps.length ? point.steps.length + ' 步' : statuses[point.status];
    $('#status').className = point.status;
    $('#reason').textContent = point.reason;
    $('#role-study').replaceChildren();
    if (!privateMode() && item.id === 'T12' && point.status === 'blocked') {
      const link = document.createElement('a');
      link.href = 'split.html#bulk/1';
      link.textContent = '在隔离环境比较角色拆分 →';
      $('#role-study').append(link);
    }
    const {guard, before, steps, probe} = point;
    $('#guard').hidden = !guard;
    $('#guard').innerHTML = guard ? `<h3>${icon('warn')}${guards[guard.status]}</h3><p>${esc(guard.reason)}</p>
      ${guardDetails(guard)}` : '';
    const account = (system, id) => `<div><dt>${system} <code>${id}</code></dt>
      <dd>${esc(before ? before.config[system.toLowerCase()] : '配置待核')}</dd></div>`;
    $('#baseline').innerHTML = `<header><h3>起点配置</h3>${evidenceLabel(before)}</header>
      <dl>${account('Odoo', item.erp)}${account('Grafana', item.board)}</dl>` +
      (before?.conflicts.length ? `<p class="blocked">${esc(before.conflicts.join('，'))}</p>` : '');
    $('#steps').hidden = !steps.length;
    $('#steps').innerHTML = steps.map((s, i) => {
      const prev = steps[i - 1] || before;
      return `<li><details>
        <summary><span class="number">${i + 1}</span><span><strong>${s.system} · ${esc(s.change)}</strong>
          <small>${changes(prev, s)}</small>${evidenceLabel(s)}</span>${icon('down')}</summary>
        <div class="configuration">
          <p>Odoo　${esc(s.config.odoo)}</p><p>Grafana　${esc(s.config.grafana)}</p>
          <p>此步权限　${names(s.rights)}</p><p>职责冲突　${esc(s.conflicts.join('、') || '无')}</p>
        </div>
      </details></li>`;
    }).join('');
    drawProbe(probe);
  }
  const probeTitle = p => `${regions[p.zone]}看板 · 预期${p.expected ? '可查看' : '不可查看'}`;
  const probeResult = p => p.outcome === 'confirmed' ? '回读已确认' : '暂缓验收';
  function probeNote(p) {
    const odd = p.samples.filter(s => !agrees(s, p)).length;
    const parts = [`${p.samples.length} 次采样中，${odd} 次未同时符合预期。`];
    if (p.samples.some(s => s.get === 404)) parts.push('404 无法证明拒绝访问。');
    if (p.samples.some(s => s.listed && s.get === 403)) parts.push('标题仍可搜到时，账号读取已被拒绝。');
    parts.push(p.outcome === 'confirmed' ? '最后两次搜索和账号读取均符合预期。' : '未连续两次符合预期，需再次核查。');
    parts.push('采样耗时仅代表这次隔离测试。');
    return parts.join('');
  }
  function drawProbe(p) {
    const visible = p && !privateMode();
    $('#probe').hidden = !visible;
    $('#probe').innerHTML = visible ? `<header><h3>Grafana 现场回读</h3>
      <span class="${p.outcome === 'confirmed' ? 'match' : 'hold'}">${probeResult(p)}</span></header>
      <p>${probeTitle(p)}</p>
      <table aria-label="看板变更后的账号读取与搜索回放">
        <thead><tr><th scope="col">经过时间</th><th scope="col">账号 GET</th><th scope="col">搜索</th></tr></thead>
        <tbody>${p.samples.map(s => `<tr class="${agrees(s, p) ? '' : 'hold'}">
          <td>${s.ms} ms</td><td>${s.get}</td><td>${s.listed ? '搜到' : '未搜到'}</td></tr>`).join('')}</tbody>
      </table><p>${probeNote(p)}</p><a href="settle.html">查看 36 个对照样本 ↗</a>` : '';
  }

  function summaryText() {
    const {before, guard, probe, steps} = point;
    const lines = [
      'Access Risk  |  临时授权到期复核建议单',
      privateMode() ? '本机脱敏报告，仅推演，未经现场核查。请妥善保管。' : '隔离环境合成案例，日期按假设的业务日历推进。',
      '仅供人工复核，不代表审批通过，不执行变更。', '',
      `${item.id}　${item.department} / ${item.job}　${item.title}`,
      `复核日期　${point.date}　${decision()}`, point.reason, '',
      `账号　Odoo ${item.erp} / Grafana ${item.board}`,
      '工单按自然日计算，含生效日，不含到期日。',
      ...item.tickets.map(t => `${t.id}　${t.label}　${t.start} → ${t.end}　${ticketStatus(t)[1]}　${ticketScope(t)}`),
      $('#required').textContent, $('#allowed').textContent, '',
      '逐项核对　权限 / 任务范围 / 有效工单 / 各步权限 / 建议'
    ];
    for (const key of keys) {
      const {policy,trace} = evidence(key);
      const sources = item.tickets.filter(t => point.active.includes(t.id) && support(t, key));
      lines.push(`${key} ${name(key)}　${policy}　${sources.map(t => t.id).join('、') || '无'}　${trace}　${advice(key)[1]}`);
    }
    if (guard) lines.push('', guards[guard.status], guard.reason,
      '以下为旧方案，仅供对照，请勿照单执行。', ...guard.old_steps.map(s => '旧步骤　' + s));
    const lab = handoff();
    if (lab) lines.push('', '交接实测 · 隔离环境中的两组独立合成账号', lab.change,
      ...lab.paths.map(parts => parts.join('　')), lab.outcome, lab.end);
    lines.push('', '本节点配置与建议');
    [before, ...steps].forEach((s, i) => {
      if (!s) { lines.push('起点配置未知，暂不调整。'); return; }
      lines.push((i ? `${i}. ${s.system} · ${s.change}` : '起点') + '　' + measured(s));
      if (i) lines.push(changes(steps[i - 2] || before, s));
      lines.push('Odoo　' + s.config.odoo, 'Grafana　' + s.config.grafana,
        '有效权限　' + names(s.rights), '职责冲突　' + (s.conflicts.join('、') || '无'));
    });
    if (probe) lines.push('', 'Grafana 现场回读　' + probeTitle(probe) + '　' + probeResult(probe),
      ...probe.samples.map(s => `${s.ms} ms　账号 GET ${s.get}　搜索${s.listed ? '有结果' : '无结果'}`), probeNote(probe));
    lines.push('', '操作前重新确认授权清单、身份和起点配置。每步完成后核对实际权限，证据不足时暂停。');
    return lines.join('\r\n');
  }
  function download() {
    const text = new Blob(['\uFEFF', summaryText()], {type:'text/plain;charset=utf-8'});
    const link = document.createElement('a');
    const url = URL.createObjectURL(text);
    link.href = url;
    link.download = privateMode() ? 'AccessRisk-local-review.txt' : `AccessRisk-${item.id}-${point.date}.txt`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    $('#notice').textContent = '已生成当前复核日期的建议单。';
  }

  function parseReport(raw) {
    // JSON.parse keeps just the final value of a repeated key. Compare the number
    // of member separators outside string literals to the surviving member count.
    let count = 0;
    const data = JSON.parse(raw, (key, value) => {
      if (value && typeof value === 'object' && !Array.isArray(value)) count += Object.keys(value).length;
      return value;
    });
    let quoted = false;
    for (let i = 0; i < raw.length; i++) {
      if (quoted && raw[i] === '\\') i++;
      else if (raw[i] === '"') quoted = !quoted;
      else if (!quoted && raw[i] === ':') count--;
    }
    if (count || !validReport(data, true)) throw new Error();
    return data;
  }
  function enableLocalReports() {
    if (!localPage) return;
    $('#local').hidden = false;
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.json,application/json';
    input.hidden = true;
    input.autocomplete = 'off';
    $('#local').append(input);
    let request = 0;
    const clear = () => {
      request++;
      input.value = '';
      $('#choose').disabled = false;
      if (privateMode()) setup(sample);
    };
    $('#clear').addEventListener('click', () => { clear(); window.scrollTo(0, 0); });
    window.addEventListener('pagehide', clear);
    $('#choose').addEventListener('click', () => input.click());
    input.addEventListener('change', async () => {
      const file = input.files[0];
      input.value = '';
      if (!file) return;
      const ticket = ++request;
      $('#error').hidden = true;
      $('#choose').disabled = true;
      try {
        if (!/\.json$/i.test(file.name) || file.size < 1 || file.size > 3 * 1024 * 1024) throw new Error();
        const bytes = await file.arrayBuffer();
        if (ticket !== request) return;
        const data = parseReport(new TextDecoder('utf-8', {fatal:true}).decode(bytes));
        // Imported assertions never count as live observations.
        for (const row of data.cases) {
          for (const p of row.points) {
            if (p.before) p.before.verified = false;
            for (const step of p.steps) step.verified = false;
          }
        }
        setup(data);
        window.scrollTo(0, 0);
        $('#clear').focus({preventScroll:true});
      } catch {
        if (ticket !== request) return;
        $('#error').textContent = '未载入文件。请检查是否为 3 MiB 以内的脱敏 JSON 报告，且账号、工单和日期完整一致。';
        $('#error').hidden = false;
      } finally {
        if (ticket === request) $('#choose').disabled = false;
      }
    });
  }

  if (!validReport(sample, false)) {
    $('#unavailable').hidden = false;
    return;
  }
  setup(sample);
  enableLocalReports();
  window.addEventListener('hashchange', () => {
    if (privateMode()) setup(sample);
    else fromHash();
  });
  $('#export').addEventListener('click', download);
  $('#case-picker').addEventListener('change', event => {
    const row = report.cases[event.target.selectedIndex];
    go(row, landing(row));
  });
  $('#date-picker').addEventListener('change', event => go(item, +event.target.value));
  $('#previous').addEventListener('click', () => go(item, index - 1));
  $('#next').addEventListener('click', () => go(item, index + 1));
  $('#cases').addEventListener('click', event => {
    const link = event.target.closest('[data-case]');
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (privateMode()) {
      const row = report.cases[+link.dataset.case];
      go(row, landing(row));
    }
    window.scrollTo(0, 0);
  });
  $('#dates').addEventListener('click', event => {
    const button = event.target.closest('button[data-point]');
    if (button) go(item, +button.dataset.point);
  });
  $('#dates').addEventListener('keydown', event => {
    const options = $$('[data-point]');
    const i = options.indexOf(event.target);
    const n = {ArrowLeft:i - 1, ArrowRight:i + 1, Home:0, End:options.length - 1}[event.key];
    if (i < 0 || !options[n]) return;
    event.preventDefault();
    options[n].focus();
    go(item, n);
  });
  $('#all').addEventListener('click', () => { all = !all; drawRights(); });
  $('#rights').addEventListener('click', event => {
    const row = event.target.closest('[data-key]');
    if (!row) return;
    const button = row.querySelector('button');
    const detail = row.nextElementSibling;
    detail.hidden = !detail.hidden;
    button.setAttribute('aria-expanded', String(!detail.hidden));
    row.classList.toggle('expanded', !detail.hidden);
  });
})();
