/* Conditional comparisons on the validated PostgreSQL grid. No data requests. */
(() => {
  'use strict';
  const regions = ['华东', '华南', '华西', '华北'];
  const fields = ['订单号', '客户大区', '手机尾号', '履约状态', '售后进度', '服务名称', '控制列'];
  const states = {V: '可见', F: '0 行', D: '拒绝'};
  const target = 497, exception = 9; // One artificial south.phone visibility change.
  const all = Array.from({length: 28}, (_, i) => i);
  // One of 576 minimum plans with one target return and zero target phone returns.
  const sparse = [0, 9, 18, 26, 10, 6];
  const label = i => regions[Math.floor(i / 7)] + ' · ' + fields[i % 7];
  const mismatch = (row, i) => (row[i] === 'V') !== (i < 6);
  const weight = n => n.toString(2).replaceAll('0', '').length;
  const cases = {
    497: '华东六列', 369: '缺少售后进度', 499: '华南也能读', 547: '总数相同，范围不同',
    1009: '多开控制列', leak: '模拟例外 · 仅一格多开'
  };

  function plan(rows) {
    // The next probe depends only on target answers, never on the selected replay.
    let candidates = rows;
    const selected = [];
    const goal = rows[target];
    while (candidates.length > 1) {
      let best, keep = candidates;
      for (const i of [2, ...all]) {
        const matches = candidates.filter(row => row[i] === goal[i]);
        if (matches.length < keep.length) {
          best = i;
          keep = matches;
        }
      }
      if (best === undefined) throw Error('Grid cannot distinguish target');
      selected.push(best);
      candidates = keep;
    }
    return selected.concat(all.filter(i => !selected.includes(i)));
  }

  function compatible(rows, row, cells) {
    return rows.flatMap((candidate, id) => cells.every(i => candidate[i] === row[i]) ? [id] : []);
  }

  function compare(rows, orders, k) {
    const count = (order, binary) => {
      const probes = order.slice(0, k);
      return rows.filter(row => probes.every(i => binary ?
        (row[i] === 'V') === (rows[target][i] === 'V') : row[i] === rows[target][i])).length - 1;
    };
    const values = [count(orders.paired, false), count(orders.row, false), count(orders.paired, true)];
    const max = Math.max(...values, 1);
    return ['交叉抽查', '逐区顺查', '交叉 · 只看可见性'].map((name, j) =>
      `<div><span>${name}</span><i><b style="width:${100 * values[j] / max}%"></b></i><strong>${values[j]}</strong></div>`
    ).join('');
  }

  function decision(rows, row, probes, next) {
    const matches = compatible(rows, row, probes);
    const different = probes.find(i => row[i] !== rows[target][i]);
    const direct = probes.find(i => mismatch(row, i));
    if (!matches.length || different !== undefined) {
      const cell = direct ?? different;
      return {
        status: matches.length ? 'target_excluded' : 'outside_grid',
        title: matches.length ? '已排除目标配置' : '没有配置能解释这组读数',
        text: `${label(cell)}读到「${states[row[cell]]}」，目标为「${states[rows[target][cell]]}」。${
          direct !== undefined ? (cell < 6 ? '岗位所需字段缺失。' : '已直接观察到范围外可见。') :
          '该格本身没有多读。按本模型，同列在华东会缺失，请直接复查。'}`,
        detail: matches.length ? `仍有 ${matches.length} 种配置与已查结果相容。` : '停止按网格推断，逐格查明异常。'
      };
    }
    if (matches.length === 1) {
      return {
        status: 'target_only', title: '模型内只剩目标配置',
        text: `已排除另外 1,023 种配置。${probes.length < 28 ?
          '还剩 ' + (28 - probes.length) + ' 格没有查看，单格例外仍可能漏掉。' :
          '28 格范围均已核对，手机尾号是否正确仍需另验。'}`,
        detail: '可见性吻合无法证明脱敏值正确。'
      };
    }
    const candidates = matches.filter(id => rows[id][next] !== rows[target][next]);
    // A fixed baseline can spend a step on a cell every remaining setting agrees on.
    const witness = (candidates.length ? candidates : matches.filter(id => id !== target))
      .sort((a, b) => weight(a ^ target) - weight(b ^ target) || a - b)[0];
    const other = rows[witness], error = all.find(i => mismatch(other, i));
    return {
      status: 'ambiguous', title: `还有 ${matches.length - 1} 种反例`,
      text: probes.length ?
        `配置 #${witness} 的已查结果也相同，却${error < 6 ? '少了' : '多开了'}${label(error).replace(' · ', '的')}。` :
        `还没有读数。先看第一格能否区分目标和配置 #${witness}。`,
      detail: candidates.length ?
        `目标为「${states[rows[target][next]]}」，#${witness} 为「${states[other[next]]}」。若与目标一致，还剩 ${matches.length - 1 - candidates.length} 种反例。` :
        '这一步不会排除任何反例。可切换到交叉抽查。',
      witness
    };
  }

  function matrix() {
    return `<table class="au-grid" aria-label="抽查读数，选择任一格跳到该步">
      <thead><tr><th scope="col">字段</th>${regions.map(r => `<th scope="col">${r}</th>`).join('')}</tr></thead>
      <tbody>${fields.map((f, c) => `<tr><th scope="row">${f}</th>${regions.map((_, r) =>
        `<td><button type="button" data-probe="${r * 7 + c}" tabindex="-1"></button></td>`).join('')}</tr>`).join('')}</tbody>
    </table>`;
  }

  window.renderGrantAudit = (main, grid, token, sync, tabs) => {
    const rows = grid.cells.slice(), goal = rows[target];
    const route = /^audit~(0|[1-9][0-9]{0,3}|leak)~(0|[1-9][0-9]?)(~row|~sparse)?$/.exec(token);
    if (token !== 'audit' && (!route || (route[1] !== 'leak' && +route[1] >= rows.length) || +route[2] > 28)) {
      main.innerHTML = '<section class="g-panel ga-panel" role="alert"><h2>抽查链接无效</h2><a class="g-link" href="#acceptance/audit~497~3">回到三格示例 →</a></section>';
      return;
    }
    let id = route?.[1] ?? String(target), k = route ? +route[2] : 3;
    let mode = route?.[3]?.slice(1) || 'paired';
    const orders = {paired: plan(rows), row: all, sparse: sparse.concat(all.filter(i => !sparse.includes(i)))};
    const altered = goal.slice(0, exception) + 'V' + goal.slice(exception + 1);
    document.title = '抽查顺序 · 授权验收 · Access Risk';
    main.innerHTML = `<div class="g-page-top"><div><h1>预算有限，先查哪几格？</h1>
      <p>只批准华东订单六列。每次查一个区域的一个字段。</p></div>
      <select class="g-select" aria-label="回放配置" id="au-case"></select></div>
      ${tabs}
      <div class="au-shell">
        <section class="g-panel au-tools" aria-label="抽查设置">
          <div class="au-switch" role="group" aria-label="抽查顺序">
            <button type="button" data-order="paired">交叉抽查</button><button type="button" data-order="row">逐区顺查</button>
            <button type="button" data-order="sparse">少读值</button>
          </div>
          <div class="au-range"><label for="au-budget">已查 <b id="au-count"></b> / 28 格</label>
            <input id="au-budget" type="range" min="0" max="28" step="1" aria-label="已查格数">
          </div>
          <div class="au-steps"><button type="button" class="g-btn" id="au-prev">上一步</button>
            <button type="button" class="g-btn" id="au-next">再查一格 →</button></div>
        </section>
        <section class="g-panel ga-panel au-board">
          <div class="ga-split"><h2>逐格读数</h2><span id="au-source"></span></div>
          <div id="au-read"></div>
          <p class="ga-small" id="au-warning" hidden>少读值仍会查华南手机。若华南也获授权，这一格就可能返回尾号。</p>
          ${matrix()}
          <p class="ga-small">点格子可跳到该步，方向键移动。零行表示查询成功但没有返回记录，拒绝表示无查询权限。</p>
        </section>
        <div class="au-side">
          <section class="g-panel ga-panel au-verdict">
            <div id="au-live" aria-live="polite" aria-atomic="true"></div>
            <div id="au-links"></div>
          </section>
          <section class="g-panel ga-panel au-compare">
            <div class="ga-split"><h3>同样预算，还剩多少反例？</h3><span id="au-n"></span></div>
            <div id="au-bars"></div>
            <p class="ga-small">按目标读数比较。前两项区分零行和拒绝，第三项只记是否可见。少读值方案的前六步与交叉抽查排除的反例数相同。</p>
          </section>
        </div>
      </div>
      <details class="g-panel ga-method" id="au-method">
        <summary>为什么六格足够区分这批配置，却不能直接签字验收？</summary>
        <p>这批合成配置只有四个区域开关、六个可选列开关。客户大区始终可查。首四格各查不同区域和不同必需列，目标读数为可见或零行，一次就能确认两个开关。最后查剩余必需列和控制列。少查一列，单独改动它就不会被发现。</p>
        <p>在 1,024 种配置中，逐区顺查到第 22 格才能排除所有反例。合并零行和拒绝后，同样的交叉六格还剩 26 个反例，另选顺序至少要九格。未知和超时不提供证据。</p>
        <p>能排除全部反例的六格组合共有 960 种。交叉抽查会在目标配置下看到手机尾号和服务名称。少读值方案只会看到订单号，另查华南手机应返回零行。如果多开了华南，抽查仍可能读到手机尾号。数据只保留状态，未展示任何原值。</p>
        <p>给目标的 28 格分别造一个可见性翻转，前六格会漏掉其中 22 种。这是额外构造的压力测试。另一次实验中，即使 28 格状态相同，手机尾号也可能出错。</p>
        <div class="ga-method-links"><a class="g-link" href="#acceptance/audit~leak~6">试一次单格例外 →</a>
          <a class="g-link" href="#acceptance/bad_mask">查看尾号错误的原始实验 →</a></div>
        <code class="ga-code" id="au-command"></code>
        <p>PostgreSQL ${grid.postgres} · 固定时点的合成记录 · 页面只做离线比较，不连接数据库或修改权限。配置数量不能推算真实发生率。</p>
      </details>`;
    const find = selector => main.querySelector(selector);
    const select = find('#au-case'), budget = find('#au-budget');
    const buttons = all.map(i => find(`[data-probe="${i}"]`));
    const prev = find('#au-prev'), advance = find('#au-next');
    const modes = [...main.querySelectorAll('[data-order]')];
    for (const [key, name] of Object.entries(cases)) {
      select.add(new Option(key === 'leak' ? name : `#${key} · ${name}`, key));
    }
    if (!Object.hasOwn(cases, id)) select.add(new Option('配置 #' + id, id));
    select.value = id;
    const nav = (key, n = k) => `#acceptance/audit~${key}~${n}${mode === 'paired' ? '' : '~' + mode}`;
    function draw() {
      const leak = id === 'leak', row = leak ? altered : rows[id];
      const order = orders[mode], probes = order.slice(0, k), next = order[k];
      const verdict = decision(rows, row, probes, next);
      budget.value = k;
      find('#au-count').textContent = k;
      find('#au-n').textContent = k + ' 格';
      prev.disabled = k === 0;
      advance.disabled = k === 28;
      modes.forEach(b => b.setAttribute('aria-pressed', b.dataset.order === mode));
      find('#au-source').textContent = leak ? '模拟修改 · 非数据库读数' : 'PostgreSQL ' + grid.postgres + ' · #' + id;
      find('#au-warning').hidden = mode !== 'sparse';
      const presences = probes.filter(i => row[i] === 'V');
      find('#au-read').innerHTML = `<span>返回值 <b>${presences.length}</b> 格</span>
        <span>其中手机尾号 <b>${presences.filter(i => i % 7 === 2).length}</b> 格</span>`;
      buttons.forEach((button, i) => {
        const rank = order.indexOf(i) + 1, seen = rank <= k;
        const text = seen ? states[row[i]] : i === next ? '下一格' : '·';
        const differs = seen && row[i] !== goal[i];
        button.className = seen ? (differs ? 'au-diff' : 'au-seen') : i === next ? 'au-next' : '';
        button.innerHTML = (seen ? `<small>${rank}</small>` : '') + text;
        button.setAttribute('aria-label', `${label(i)}，第 ${rank} 格，${text === '·' ? '未查' : text}${differs ? '，与目标不同' : ''}`);
        button.title = `跳到第 ${rank} 格 · ${label(i)}`;
        button.tabIndex = i === (next ?? order[27]) ? 0 : -1;
      });
      const live = find('#au-live');
      live.dataset.status = verdict.status;
      live.innerHTML = `<span class="au-kicker">华东六列 · 目标 #497</span>
        <h2>${verdict.title}</h2><p>${verdict.text}</p>
        <div class="au-action"><b>${next === undefined ? '已查完 28 格' : '下一格　' + label(next)}</b>
          <p>${verdict.detail}</p></div>`;
      const links = [];
      if (verdict.witness !== undefined) links.push([nav(verdict.witness), '换成反例 #' + verdict.witness]);
      if (leak && !probes.includes(exception)) links.push([nav('leak', order.indexOf(exception) + 1), '查出单格例外']);
      else if (id === String(target) && k >= 6) links.push(['#acceptance/audit~leak~6', '试一次单格例外']);
      if (id === String(target) && k === 6 && mode === 'paired') links.push(['#acceptance/audit~497~6~sparse', '只读一个值']);
      if (id === String(target) && mode === 'sparse') links.push([nav(499, 2), '看华南也可读时']);
      if (id !== String(target)) links.push([nav(target), '切回目标']);
      else links.push(['#acceptance/audit~497~6', '看交叉六格']);
      find('#au-links').innerHTML = links.filter(([href]) => href !== nav(id)).map(([href, title]) =>
        `<a class="g-link" href="${href}">${title} →</a>`).join('');
      find('#au-bars').innerHTML = compare(rows, orders, k);
      find('#au-command').textContent = 'python3.12 -ISB research/grant_reconciliation/audit/run.py ' +
        (leak ? '--check' : `--case ${id} --budget ${k} --order ${mode}`);
      sync(nav(id));
    }
    function jump(value) {
      k = value;
      draw();
      if (k === 28 && advance.disabled) prev.focus({preventScroll: true});
      if (k === 0 && prev.disabled) advance.focus({preventScroll: true});
    }
    prev.onclick = () => jump(k - 1);
    advance.onclick = () => jump(k + 1);
    budget.oninput = () => { k = +budget.value; draw(); };
    select.onchange = () => { id = select.value; draw(); };
    modes.forEach(b => { b.onclick = () => { mode = b.dataset.order; draw(); }; });
    buttons.forEach((button, i) => {
      button.onclick = () => { k = orders[mode].indexOf(i) + 1; draw(); };
      button.onkeydown = event => {
        const r = Math.floor(i / 7), c = i % 7;
        const delta = {ArrowLeft: r > 0 && -7, ArrowRight: r < 3 && 7, ArrowUp: c > 0 && -1, ArrowDown: c < 6 && 1};
        if (!Object.hasOwn(delta, event.key)) return;
        event.preventDefault();
        if (delta[event.key]) buttons[i + delta[event.key]].focus();
      };
    });
    draw();
  };
})();
