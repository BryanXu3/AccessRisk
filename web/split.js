(function roleSplit() {
  'use strict';
  const data = window.ACCESSRISK_SPLIT;
  const $ = id => document.getElementById(id);
  const links = [...$('paths').querySelectorAll('a')];
  const groups = { sales: '个人销售', narrow: '本人只读' };
  const ops = { read: '读取', write: '修改', create: '新建', unlink: '删除' };
  const own = 'A.self', pool = 'A.pool';
  const labels = { [own]: '本人', [pool]: '待分配' };

  // A path picks recorded checkpoints. Switching views never simulates or applies a change.
  const paths = {
    bulk: ['base', 'bulk', 'restored'],
    add: ['restored', 'add', 'finish_add'],
    drop: ['reset', 'drop', 'finish_drop'],
    replace: ['reset_again', 'replace'],
    rollback: ['reset_again', 'rolled_back']
  };
  const initial = ['原配置', 'T12 能读到工单范围外的待分配报价',
    '三人都在个人销售组。T13 接单需要这项权限，T14 获准查看，只有 T12 超额。'];
  const stages = {
    base: initial, reset: initial, reset_again: initial, restored: initial,
    bulk: ['三人换组', 'T12 不再超额，T13 却少了接单必需的权限',
      '这次申请只涉及 T12。整组换掉后，T13 无法读取接单所需的待分配报价，T14 也失去了一项可选权限。'],
    add: ['加入新组', 'T12 同时在两个组，仍能读到待分配报价',
      '在这个实验里，加入限制更严的组并不会抵消个人销售组的授权。还要退出原组，才能消除超额。'],
    finish_add: ['退出原组', '退出个人销售组后，T12 才只读本人报价',
      '另外两人的读取范围不变。两次提交之间，T12 仍能读取待分配报价。'],
    drop: ['退出原组', 'T12 连本人的报价也读不到了',
      '此时 T12 不属于这两个组中的任何一个，系统拒绝查询。加入新组后才能再读本人报价。'],
    finish_drop: ['加入新组', 'T12 恢复了对本人报价的读取',
      '另外两人的读取范围不变。最终结果符合工单，但两次提交之间曾缺少必需权限。'],
    replace: ['一次替换', 'T12 不再超额，另外两人的读取范围不变',
      '只给 T12 换组。退组和进组一次提交，提交后仍能读本人的报价。'],
    rolled_back: ['替换后回滚', '回滚保留了原组，也保留了超额权限',
      '这次替换没有提交。三个账号的读取范围都与原先相同，T12 的问题仍待处理。']
  };
  const restore = ['恢复原组', '三人恢复原组，T12 再次超额',
    '为了开始下一轮实验，三人都换回个人销售组。T12 又能读到待分配报价，原问题仍在。'];
  const compare = {
    bulk: ['replace/1', '对比只换 T12'],
    add: ['drop/1', '对比先退后加'],
    drop: ['replace/1', '对比一次替换'],
    replace: ['rollback/1', '查看回滚结果'],
    rollback: ['replace/1', '对比提交结果']
  };

  function node(tag, text, cls) {
    const el = document.createElement(tag);
    if (text) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  }
  const equal = (a, b) => Array.isArray(a) && a.length === b.length && b.every((x, i) => a[i] === x);
  const minus = (a, b) => a.filter(x => !b.includes(x));
  const examples = (id, key) => data.inventory
    .filter(q => q.company === 'A' && q.owner === (key === own ? id : 'pool'))
    .map(q => q.row);

  // Do not show the case commentary against a different experiment or partial observations.
  function valid() {
    if (data?.schema !== 'accessrisk.split.v1' || data.day !== '2026-12-30' ||
        data.inventory?.length !== 18 || data.inventory.some((q, n) => q.row !== n + 1) ||
        !equal(data.people?.map(p => p.id), ['T12', 'T13', 'T14'])) return false;
    for (const [path, keys] of Object.entries(paths)) {
      if (!equal(data.paths?.[path], keys)) return false;
    }
    for (const [key, description] of Object.entries(stages)) {
      const rows = data.stages?.[key];
      if (rows?.length !== 3) return false;
      for (const [i, p] of data.people.entries()) {
        const s = rows[i];
        if (s?.id !== p.id || !p.job || !p.erp || !p.tickets.length ||
            !equal(p.required, i === 1 ? [own, pool] : [own]) ||
            !equal(p.allowed, i === 0 ? [own] : [own, pool])) return false;
        const original = description === initial || key === 'rolled_back' || (i > 0 && key !== 'bulk');
        const roles = original ? ['sales'] :
          key === 'add' ? ['sales', 'narrow'] : key === 'drop' ? [] : ['narrow'];
        const rights = roles.includes('sales') ? [own, pool] : roles.length ? [own] : [];
        const ids = rights.flatMap(k => examples(p.id, k)).sort((a, b) => a - b);
        if (!equal(s.search_ids, ids) || !equal(s.read_ids, ids) ||
            !equal(s.groups, roles) || !equal(s.read, rights) || !equal(s.search, rights) ||
            s.search_status !== (rights.length ? 'ok' : 'model_denied') ||
            !equal(s.operations, roles.includes('sales') ? ['read', 'write', 'create'] :
              roles.length ? ['read'] : []) ||
            !equal(s.extra, minus(rights, p.allowed)) || !equal(s.missing, minus(p.required, rights)) ||
            !equal(s.dropped, minus([own, pool], rights)) || !equal(s.added, []) ||
            !equal(s.optional_dropped, minus(minus(p.allowed, p.required), rights)) ||
            s.outside_scope_change !== (i > 0 && key === 'bulk')) return false;
      }
    }
    return true;
  }

  function scope(p) {
    return p.required.includes(pool) ? '接单必需' : p.allowed.includes(pool) ? '允许但非必需' : '范围外';
  }
  function effect(s, base) {
    if (s.missing.length) return ['缺少必需权限', 'bad'];
    if (s.extra.length) return ['仍有超额', 'bad'];
    if (s.optional_dropped.length) return ['收回可选权限', 'optional'];
    if (base.extra.length) return ['消除超额', 'good'];
    return ['读取不变', 'same'];
  }
  function reading(s, cls) {
    const box = node('div', '', 'reading ' + cls);
    const pair = node('div', '', 'pair');
    for (const key of [own, pool]) {
      const ids = examples(s.id, key);
      const count = ids.filter(id => s.read_ids.includes(id)).length;
      const tile = node('span', labels[key] + ' ' + count, count ? 'on' : 'off');
      tile.append(node('span', ' 张可读', 'sr-only'));
      const marks = node('span', '', 'marks');
      marks.setAttribute('aria-hidden', 'true');
      for (const id of ids) {
        const mark = node('i');
        mark.dataset.row = id;
        mark.title = '报价 ' + id + (s.read_ids.includes(id) ? ' 可读' : ' 不可读');
        marks.append(mark);
      }
      tile.append(marks);
      pair.append(tile);
    }
    box.append(node('span', cls === 'before' ? '原配置' : '当前步骤', 'sr-only'), pair,
      node('small', s.groups.map(g => groups[g]).join(' + ') || '未加入这两个组'));
    return box;
  }
  function person(p, base, s) {
    const li = node('li', '', 'row');
    li.dataset.person = p.id;
    const identity = node('div', '', 'identity');
    const tickets = p.tickets.filter(id => id !== 'W142'); // W142 covers dashboards only.
    identity.append(node('code', p.id), node('strong', p.job), node('small', tickets.join('、')));
    const need = node('span', scope(p), 'need');
    need.prepend(node('span', '待分配报价', 'context'));
    const [label, tone] = effect(s, base);
    const arrow = node('span', '', 'arrow');
    arrow.setAttribute('aria-hidden', 'true');
    li.append(identity, need, reading(base, 'before'), arrow, reading(s, 'after'),
      node('span', label, 'effect ' + tone));
    return li;
  }
  function record(p, s) {
    const li = node('li', '', 'log');
    li.dataset.person = p.id;
    const values = keys => keys.map(k => '华东' + labels[k]).join('、') || '无';
    const results = s.search_status === 'model_denied' ? '模型拒绝查询' : values(s.search);
    const cells = [
      ['员工与账号', p.id + ' · ' + p.erp, 'account'],
      ['搜索结果', results, 'search', s.search_ids],
      ['逐张读取', values(s.read), 'read', s.read_ids],
      ['模型级权限', s.operations.map(op => ops[op]).join('、') || '无', 'acl']
    ];
    for (const [name, value, cls, ids] of cells) {
      const cell = node('span', value, cls);
      cell.prepend(node('small', name, 'context'));
      if (ids?.length) cell.append(node('code', ids.map(id => '#' + id).join(' '), 'ids'));
      li.append(cell);
    }
    return li;
  }

  function render() {
    const match = /^#(bulk|add|drop|replace|rollback)\/([0-2])$/.exec(location.hash);
    const validStep = match && data.paths[match[1]][match[2]];
    const path = validStep ? match[1] : 'bulk';
    const index = validStep ? Number(match[2]) : 1;
    if (!validStep) history.replaceState(null, '', '#bulk/1');
    const steps = data.paths[path];
    const key = steps[index];
    const info = steps.map((k, i) => i && k === 'restored' ? restore : stages[k]);
    for (const link of links) {
      const active = link.dataset.path === path;
      link.setAttribute('aria-current', active ? 'page' : 'false');
      link.href = active ? location.hash : '#' + link.dataset.path + '/1';
    }
    $('title').textContent = path === 'bulk' ? '三人一起换组' : '只调整 T12';
    if ($('steps').dataset.path !== path) {
      $('steps').dataset.path = path;
      $('steps').replaceChildren(...info.map(([title], i) => {
        const link = node('a', title);
        link.href = '#' + path + '/' + i;
        return link;
      }));
    }
    for (const [n, link] of [...$('steps').children].entries()) {
      link.setAttribute('aria-current', n === index ? 'step' : 'false');
    }
    const rows = data.stages[key];
    $('people').replaceChildren(...data.people.map((p, i) => person(p, data.stages.base[i], rows[i])));
    $('records').replaceChildren(...data.people.map((p, i) => record(p, rows[i])));
    $('headline').textContent = info[index][1];
    $('reason').textContent = info[index][2];
    const [href, label] = compare[path];
    $('compare').href = '#' + href;
    $('compare').textContent = label;
    document.title = info[index][1] + ' · 角色拆分 · Access Risk';
  }

  function navigate(event) {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const choices = [...event.currentTarget.querySelectorAll('a')];
    const i = choices.indexOf(event.target);
    if (i < 0) return;
    const target = { ArrowLeft: i - 1, ArrowUp: i - 1, ArrowRight: i + 1,
      ArrowDown: i + 1, Home: 0, End: choices.length - 1 }[event.key];
    if (target === undefined) return;
    event.preventDefault();
    const link = choices[(target + choices.length) % choices.length];
    link.focus();
    link.click();
  }

  try {
    if (!valid()) throw new Error('Incomplete role split data');
    $('day').dateTime = $('day').textContent = data.day;
    render();
    $('paths').addEventListener('keydown', navigate);
    $('steps').addEventListener('keydown', navigate);
    window.addEventListener('hashchange', render);
    document.querySelector('main').hidden = false;
  } catch {
    $('unavailable').hidden = false;
  }
}());
