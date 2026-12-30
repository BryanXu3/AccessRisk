(function reviewQueue() {
  'use strict';
  const $ = id => document.getElementById(id);
  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  // The list groups decisions, keeping the original order within each group.
  const labels = {
    renew: '待重审', resume: '可接续', submit: '待申请', manual: '人工处理',
    hold: '待补证', match: '无需变更', closed: '已完结'
  };
  const titles = {
    renew: '旧审批已失效，需重新送审',
    resume: '可接续原审批，只复核下一步',
    submit: '有新的调整建议，需申请审批',
    manual: '现有授权无法满足要求，转人工处理',
    hold: '先补齐证据，暂缓变更',
    match: '符合当前工单，无需变更',
    closed: '已核对最终权限，无需重复处理'
  };
  const limits = {
    renew: '重审通过后再调整', resume: '仅核对下一步', submit: '待审批',
    manual: '需人工判断', hold: '待补证', match: '', closed: ''
  };
  const order = Object.keys(labels);
  const actionable = row => !['match', 'closed'].includes(row.status);
  const difference = (left, right) => left.filter(key => !right.includes(key));
  const unique = items => [...new Set(items)];
  const same = (items, expected) => items.length === expected.length &&
    items.every(key => expected.includes(key));

  function check(data) {
    if (data.schema !== 'accessrisk.queue.v1' || typeof data.demo !== 'boolean' ||
        !Array.isArray(data.rows) || !data.rows.length || data.rows.length > 100 ||
        unique(data.rows.map(r => r.id)).length !== data.rows.length) return false;
    const validRights = items => Array.isArray(items) && unique(items).length === items.length &&
      items.every(key => Object.hasOwn(data.catalog, key));
    return data.rows.every(r => {
      if (!order.includes(r.status) || !/^[A-Za-z0-9_-]{1,32}$/.test(r.id) ||
          ![r.id, r.department, r.job, r.erp, r.board, r.advice, r.reason].every(
            value => typeof value === 'string' && value.length
          ) || !Array.isArray(r.acknowledged) || !Array.isArray(r.steps) ||
          r.steps.some(s => !validRights(s.rights) || !['Odoo', 'Grafana'].includes(s.system)) ||
          (r.status === 'resume' && (!r.next || r.steps[0]?.change !== r.next))) return false;
      const fields = [r.current, r.required, r.allowed, r.extra, r.missing];
      if (r.status === 'hold') return [...fields, r.active, r.config].every(v => v === null);
      return fields.every(validRights) && Array.isArray(r.active) && r.config &&
        same(r.extra, difference(r.current, r.allowed)) &&
        same(r.missing, difference(r.required, r.current));
    });
  }

  let data;
  try {
    data = JSON.parse($('source').textContent);
    if (!check(data)) throw new Error('Invalid review data');
  } catch {
    $('error').hidden = false;
    return;
  }
  const demo = data.demo === true;
  const rows = data.rows.slice().sort((a, b) => order.indexOf(a.status) - order.indexOf(b.status));
  const compact = matchMedia('(max-width: 800px)');
  let view = [], current = null;

  function options(select, entries) {
    select.replaceChildren(...entries.map(([value, label]) => {
      const option = element('option', label);
      option.value = value;
      return option;
    }));
  }

  function jobs() {
    const department = $('department').value;
    const matching = rows.filter(r => !department || department === r.department);
    options($('job'), [['', '全部岗位'], ...unique(matching.map(r => r.job)).map(job => [job, job])]);
  }

  // A held review has no trustworthy denominator. Never turn an unknown set into an empty one.
  function overview() {
    const known = view.filter(r => r.status !== 'hold');
    const waiting = view.filter(r => r.status === 'renew');
    const total = (group, field) => group.reduce((n, r) => n + r[field].length, 0);
    const pending = view.filter(actionable).length;
    const unknown = view.length - known.length;
    $('workload').textContent = view.length ? pending + ' 人需处理' : '没有匹配人员';
    $('size').textContent = (filtered() ? '筛选后 ' : '共 ') + view.length + ' 人';
    const scope = '已核 ' + known.length + ' 人' + (unknown ? '，' + unknown + ' 人待补证' : '');
    const delta = '超额 ' + total(known, 'extra') + ' 项，缺失 ' + total(known, 'missing') + ' 项';
    $('coverage').textContent = known.length ? scope + ' · ' + delta :
      unknown ? unknown + ' 人待补证，超额和缺失均待核' : '请核对编号或放宽筛选条件。';
    $('waiting').hidden = !waiting.length;
    $('waiting').textContent = waiting.length ?
      waiting.length + ' 人待重审，等待期间超额 ' + total(waiting, 'extra') + ' 项' : '';
    $('reset').disabled = !filtered();
  }

  function entry(row) {
    const item = element(demo ? 'a' : 'button', null, 'person');
    if (demo) item.href = '#' + row.id;
    else item.type = 'button';
    const details = element('span');
    if (demo && row.cue) {
      const profile = element('small');
      profile.append(element('span', row.department + ' · ', 'unit'), row.job);
      details.append(element('span', row.cue), profile);
    } else details.append(element('span', row.department), element('small', row.job));
    const status = element('span', null, 'state');
    status.append(element('span', labels[row.status], row.status));
    if (row.status === 'hold') status.append(element('small', '权限待核'));
    else {
      const delta = [];
      if (row.extra.length) delta.push('超额 ' + row.extra.length + ' 项');
      if (row.missing.length) delta.push('缺失 ' + row.missing.length + ' 项');
      if (delta.length) status.append(element('small', delta.join(' · ')));
    }
    item.append(element('code', row.id), details, status);
    item.addEventListener('click', event => {
      if (demo && (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)) return;
      event.preventDefault();
      select(row, 'push');
      if (compact.matches) {
        fold(true);
        $('headline').focus();
      }
    });
    return item;
  }

  function permissions(row, steps) {
    const unknown = row.status === 'hold';
    $('scope-title').textContent = row.status === 'renew' ? '等待重审期间' : '当前权限';
    for (const [field, label] of [['extra', '超额'], ['missing', '缺失']]) {
      const target = $(field);
      target.textContent = label + (unknown ? '待核' : ' ' + row[field].length + ' 项');
      target.classList.toggle('alert', !unknown && row[field].length > 0);
    }
    $('unknown').hidden = !unknown;
    document.querySelector('table').hidden = unknown;
    $('rights').replaceChildren();
    if (unknown) return;
    $('outcome').hidden = !steps.length;
    $('outcome').textContent = row.status === 'resume' ? '下一步后' : '建议';
    const final = steps.at(-1)?.rights;
    // Put exceptions before unchanged requirements and explicitly allowed optional rights.
    for (const key of unique([...row.extra, ...row.missing, ...row.required, ...row.allowed])) {
      const present = row.current.includes(key);
      const extra = row.extra.includes(key), missing = row.missing.includes(key);
      const scope = row.required.includes(key) ? '必需' : row.allowed.includes(key) ? '可附带' : '范围外';
      const actual = extra ? '超额' : missing ? '缺失' : present ? '已有' : '未持有';
      const tr = element('tr');
      const name = element('th', data.catalog[key]);
      name.scope = 'row';
      tr.append(name, element('td', scope), element('td', actual, extra || missing ? 'alert' : ''));
      if (final) {
        const keep = final.includes(key);
        const unresolved = (extra && keep) || (missing && !keep);
        const effect = unresolved ? (extra ? '仍超额' : '仍缺失') :
          present ? (keep ? '保留' : '收回') : (keep ? '补齐' : '不授予');
        tr.append(element('td', effect, unresolved ? 'alert' : keep !== present ? 'change' : ''));
      }
      $('rights').append(tr);
    }
  }

  function proposal(row, steps) {
    $('limit').textContent = limits[row.status];
    $('advice').textContent = row.advice;
    $('steps').replaceChildren();
    $('steps').hidden = !steps.length;
    let before = row.current;
    for (const step of steps) {
      const item = element('li');
      const target = step.system === 'Odoo' ? row.erp : row.board;
      const after = step.rights;
      const delta = [];
      for (const [label, keys] of [['收回', difference(before, after)], ['补齐', difference(after, before)]]) {
        if (keys.length) delta.push(label + ' ' + keys.length + ' 项（' + keys.map(k => data.catalog[k]).join('、') + '）');
      }
      item.append(element('small', step.system + ' · ' + target), element('strong', step.change),
        element('p', delta.length ? '预计' + delta.join('，') : '预计可用权限不变。'));
      $('steps').append(item);
      before = after;
    }
    $('receipts').hidden = !row.acknowledged.length;
    $('done').replaceChildren(...row.acknowledged.map(text => element('li', text)));
  }

  function detail(row) {
    const hold = row.status === 'hold';
    const steps = row.status === 'resume' ? row.steps.slice(0, 1) :
      ['submit', 'renew'].includes(row.status) ? row.steps : [];
    $('identity').textContent = row.id;
    $('office').textContent = row.department;
    $('position').textContent = row.job;
    $('headline').textContent = titles[row.status];
    $('reason').textContent = row.reason;
    permissions(row, steps);
    proposal(row, steps);
    $('tickets').textContent = hold ? '待核' : row.active.join('、') || '无';
    $('boundary').textContent = hold ? '待核' : row.next_date || '至 ' + data.through + ' 无变化';
    $('revision').textContent = '第 ' + row.revision + ' 版';
    for (const key of ['erp', 'board']) $(key).textContent = row[key];
    for (const key of ['odoo', 'grafana']) $(key).textContent = hold ? '待核' : row.config[key];
    if (demo) {
      $('more').firstChild.href = 'term.html#' + row.id + '/0';
      $('role-study').replaceChildren();
      if (row.id === 'T12' && row.status === 'manual') {
        const link = element('a', '对比三人的角色拆分 →');
        link.href = 'split.html#bulk/1';
        $('role-study').append(link);
      }
    }
  }

  function select(row, historyMode) {
    current = row;
    $('empty').hidden = !!row;
    $('detail').hidden = !row;
    $('notice-change').textContent = $('size').textContent + (row ? '，' + row.id + '，' +
      titles[row.status] : '，没有匹配人员');
    if (!row) return;
    const index = view.indexOf(row);
    const items = $('people').children;
    for (const item of items) {
      item.tabIndex = -1;
      item.removeAttribute('aria-current');
    }
    const selected = items[index];
    selected.tabIndex = 0;
    selected.setAttribute('aria-current', 'true');
    $('prev').disabled = index === 0;
    $('next').disabled = index === view.length - 1;
    detail(row);
    const box = selected.getBoundingClientRect(), list = $('people').getBoundingClientRect();
    if (box.top < list.top) $('people').scrollTop += box.top - list.top;
    else if (box.bottom > list.bottom) $('people').scrollTop += box.bottom - list.bottom;
    if (demo && location.hash !== '#' + row.id) {
      if (historyMode === 'push') location.hash = row.id;
      else history.replaceState(null, '', '#' + row.id);
    }
  }

  function filtered() {
    return ['department', 'job', 'status', 'query'].some(id => $(id).value);
  }

  function filter(preferred = current) {
    const status = $('status').value, department = $('department').value, job = $('job').value;
    const query = $('query').value.trim().toLowerCase();
    view = rows.filter(row =>
      (!department || department === row.department) && (!job || row.job === job) &&
      (!status || (status === 'pending' ? actionable(row) : status === row.status)) &&
      (!query || [row.id, row.erp, row.board, ...(row.active || [])].some(
        id => id.toLowerCase().includes(query)
      ))
    );
    overview();
    $('people').replaceChildren(...view.map(entry));
    select(view.includes(preferred) ? preferred : view[0]);
  }

  function reset(preferred = current) {
    for (const id of ['department', 'status', 'query']) $(id).value = '';
    jobs();
    filter(preferred);
  }

  function fold(closed) {
    $('toggle').setAttribute('aria-expanded', String(!closed));
    $('picker').hidden = compact.matches && closed;
    if (!$('picker').hidden && current) select(current);
  }

  $('department').addEventListener('change', () => { jobs(); filter(); });
  for (const id of ['job', 'status']) $(id).addEventListener('change', () => filter());
  $('query').addEventListener('input', () => filter());
  for (const id of ['reset', 'clear']) $(id).addEventListener('click', () => {
    reset();
    if ($('picker').hidden) $('toggle').focus();
    else $('query').focus();
  });
  $('people').addEventListener('keydown', event => {
    const index = view.indexOf(current);
    const targets = { ArrowUp: index - 1, ArrowDown: index + 1, Home: 0, End: view.length - 1 };
    if (!Object.hasOwn(targets, event.key) || event.altKey || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    const target = targets[event.key];
    if (view[target]) {
      select(view[target]);
      $('people').children[target].focus();
    }
  });
  $('toggle').addEventListener('click', () => fold(!$('picker').hidden));
  $('picker').addEventListener('keydown', event => {
    if (compact.matches && event.key === 'Escape' && !$('query').value) {
      fold(true);
      $('toggle').focus();
    }
  });
  compact.addEventListener('change', () => fold(true));
  for (const [id, offset] of [['prev', -1], ['next', 1]]) {
    $(id).addEventListener('click', () => select(view[view.indexOf(current) + offset], 'push'));
  }

  $('mode').textContent = demo ? '合成案例 · 只读' : '本机报告 · 只读';
  $('day').textContent = data.as_of;
  $('notice').textContent = demo ? '合成案例 · 仅供复核，不执行变更。' :
    '本机推演，未经现场核查。请勿外传，页面不执行变更。';
  options($('department'), [['', '全部部门'], ...unique(rows.map(r => r.department)).map(d => [d, d])]);
  options($('status'), [['', '全部状态'], ['pending', '需处理'], ...Object.entries(labels)]);
  document.querySelector('main').hidden = false;
  fold(true);
  if (demo) {
    $('more').append(element('a', '查看工单明细 ↗'));
    const landing = () => rows.find(row => '#' + row.id === location.hash.replace(/\/0$/, '')) ||
      rows.find(row => row.id === 'T06') || rows[0];
    window.addEventListener('hashchange', () => {
      const row = landing();
      if (row === current) return;
      if (!view.includes(row)) reset(row);
      else select(row);
    });
    reset(landing());
  } else reset(rows[0]);
})();
