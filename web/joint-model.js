// Synchronous, local trials on one employee's assignments. No DOM or network.
(() => {
  'use strict';

  const snapshot = [2819854400, 3686709483]; // Updated with joint-data.js by verify_web.py
  const batches = new WeakMap();
  const messages = {
    left: '该员工已离职，请单独核实离职残留和组成员关系。',
    no_grant: '该员工没有当前有效的授权来源。',
    unknown: '目录缺失或权限映射不完整，无法核实组合试撤。',
    not_found: '本批次没有这个合成员工编号。',
    snapshot_mismatch: '人员快照、字段目录或试算规则不一致，已停止试算。',
    invalid_selection: '请选择这名员工的有效来源，编号不能重复。'
  };
  function fail(code = 'snapshot_mismatch') {
    throw Object.assign(new Error(messages[code]), {code});
  }

  // FNV-1a detects accidental asset drift. This is not a trust or signature check.
  function fingerprint(value) {
    const text = JSON.stringify(value);
    let hash = 2166136261;
    for (let i = 0; i < text.length; i++) {
      hash = Math.imul(hash ^ text.charCodeAt(i), 16777619);
    }
    return hash >>> 0;
  }

  function lookup(batch, data, id) {
    if (batch?.schema !== 'governance-batch/1' || data?.schema !== 'joint-model/1' ||
        fingerprint(data) !== snapshot[1] || batch.input_sha256 !== data.study.input_sha256 ||
        batch.as_of !== data.study.as_of || batch.seed !== data.study.seed ||
        !Array.isArray(batch.people) || batch.people.length !== data.study.cohort.people) fail();

    const {people, ...header} = batch;
    let index = batches.get(batch);
    if (!index) {
      if (fingerprint(batch) !== snapshot[0]) fail();
      const rows = new Map(people.map((row, i) => [row.id, {i, stamp: fingerprint(row)}]));
      if (rows.size !== people.length) fail();
      index = {header: fingerprint(header), rows};
      batches.set(batch, index);
    }
    // Recheck mutable inputs on every call, even if their parent reference is unchanged.
    if (index.header !== fingerprint(header)) fail();
    const ref = index.rows.get(id);
    if (!ref) fail('not_found');
    const row = people[ref.i];
    if (row?.id !== id || ref.stamp !== fingerprint(row)) fail();
    if (row.status === 'left') fail('left');
    if (!row.grants.length) fail('no_grant');
    if (!row.evaluated || row.grants.some(g => !data.rules.roles[g.role])) fail('unknown');
    return row;
  }

  const asc = (a, b) => a - b;
  function compare(a, b) {
    for (let i = 0; i < Math.min(a.length, b.length); i++) {
      if (a[i] !== b[i]) return a[i] - b[i];
    }
    return a.length - b.length;
  }

  // Each interval is constant between adjacent task or grant expiries.
  function calendar(row, policy, rules) {
    function indices(codes, scope) {
      return policy.flatMap(([action, , region], i) =>
        codes.includes(action) && (scope === 'all' || region === scope) ? [i] : []);
    }
    const tasks = row.posts.filter(p => p.end > 0).map(post => {
      const duty = rules.duties[post.duty];
      const scope = duty.nationwide ? 'all' : post.region;
      return {
        end: post.end,
        needs: indices(duty.needs, scope),
        permitted: indices([...duty.needs, ...duty.optional], scope)
      };
    });
    const paths = row.grants.map(g => ({
      source: g.source, end: g.end, items: indices(rules.roles[g.role], g.scope)
    })).sort((a, b) => a.source - b.source);
    if (!tasks.length || paths.length > 12 || paths.some(p => !p.items.length) ||
        [...row.posts, ...row.grants].some(p => p.start > 0 || p.start >= p.end)) fail();

    const horizon = Math.max(...tasks.map(p => p.end));
    const dates = [...new Set([0, ...tasks.map(p => p.end),
      ...paths.map(g => g.end).filter(end => end < horizon)])].sort(asc);
    const spans = dates.slice(1).map((end, i) => {
      const start = dates[i];
      const duty = tasks.filter(p => p.end > start);
      const live = paths.filter(g => g.end > start);
      return {
        start, end, live,
        required: new Set(duty.flatMap(p => p.needs)),
        permitted: new Set(duty.flatMap(p => p.permitted)),
        held: new Set(live.flatMap(g => g.items))
      };
    });
    return {spans, horizon, sources: paths.map(({source, items}) => ({source, items}))};
  }

  function extend(windows, key, {start, end}) {
    const prior = windows.get(key);
    if (!prior) windows.set(key, {start, end});
    else if (prior.end === start) prior.end = end;
    else fail(); // Multiple disjoint intervals require a different input model.
  }
  function group(windows) {
    const groups = new Map();
    for (const [item, {start, end}] of windows) {
      const key = start + '/' + end;
      if (!groups.has(key)) groups.set(key, {start, end, items: []});
      groups.get(key).items.push(item);
    }
    const result = [...groups.values()].sort((a, b) => a.start - b.start || a.end - b.end);
    for (const span of result) span.items.sort(asc);
    return result;
  }
  const volume = windows => windows.reduce((n, w) => n + (w.end - w.start) * w.items.length, 0);

  function conflicts(windows, span, held, policy, pairs) {
    const actions = new Map();
    for (const i of held) {
      const [action, , region] = policy[i];
      if (!actions.has(region)) actions.set(region, new Set());
      actions.get(region).add(action);
    }
    for (const [region, codes] of actions) {
      if (pairs.some(pair => pair.every(action => codes.has(action)))) extend(windows, region, span);
    }
  }

  function trial(spans, policy, pairs, remove) {
    const lost = new Map(), outside = new Map(), optional = new Map(), remaining = new Map();
    for (const span of spans) {
      const kept = new Set(span.live.filter(g => !remove.includes(g.source)).flatMap(g => g.items));
      for (const i of span.held) {
        if (kept.has(i)) continue;
        const changes = span.required.has(i) ? lost : span.permitted.has(i) ? optional : outside;
        extend(changes, i, span);
      }
      conflicts(remaining, span, kept, policy, pairs);
    }
    const impact = group(lost), outside_removed = group(outside), optional_lost = group(optional);
    const remaining_conflicts = [...remaining.keys()].sort().map(region => ({
      region, ...remaining.get(region)
    }));
    return {
      remove, impact, outside_removed, optional_lost, remaining_conflicts,
      lost_item_days: volume(impact),
      outside_removed_item_days: volume(outside_removed),
      optional_lost_item_days: volume(optional_lost),
      remaining_conflict_region_days: remaining_conflicts.reduce((n, w) => n + w.end - w.start, 0)
    };
  }

  // All subsets considered here have zero additional required loss.
  function rank(t, conflictsFirst = false, tie = 0) {
    return [conflictsFirst ? t.remaining_conflict_region_days : 0, -t.outside_removed_item_days,
      t.optional_lost_item_days, -t.remove.length, -tie, ...t.remove];
  }
  function choose(report, selectedIds, options = {}) {
    if (!options || typeof options !== 'object' || Array.isArray(options) ||
        Object.keys(options).some(key => !['preserveOptional', 'conflictsFirst'].includes(key))) {
      fail('invalid_selection');
    }
    const {preserveOptional = false, conflictsFirst = false} = options;
    if (!Array.isArray(selectedIds) || new Set(selectedIds).size !== selectedIds.length ||
        typeof preserveOptional !== 'boolean' || typeof conflictsFirst !== 'boolean' ||
        !selectedIds.every(id => report.sources.some(g => g.source === id))) fail('invalid_selection');
    let best;
    for (const t of report.trials) {
      if (t.impact.length || (preserveOptional && t.optional_lost_item_days) ||
          !t.remove.every(id => selectedIds.includes(id))) continue;
      if (!best || compare(rank(t, conflictsFirst), rank(best, conflictsFirst)) < 0) best = t;
    }
    return best || fail();
  }

  function greedy(trials, weights) {
    let current = trials[0];
    while (true) {
      const options = trials.filter(t => !t.impact.length &&
        t.remove.length === current.remove.length + 1 &&
        current.remove.every(id => t.remove.includes(id)));
      const score = t => rank(t, false, weights?.get(t.remove.find(id => !current.remove.includes(id))));
      options.sort((a, b) => compare(score(a), score(b)));
      if (!options.length || compare(rank(options[0]), rank(current)) >= 0) return current.remove;
      current = options[0];
    }
  }

  function calculate(row, policy, {rules, study}) {
    const {spans, horizon, sources} = calendar(row, policy, rules);
    const prior = new Map();
    for (const span of spans) {
      for (const i of span.required) if (!span.held.has(i)) extend(prior, i, span);
    }
    const ids = sources.map(g => g.source);
    const subsets = ids.reduce((sets, id) => [...sets, ...sets.map(s => [...s, id])], [[]]);
    subsets.sort((a, b) => a.length - b.length || compare(a, b));
    const trials = subsets.map(remove => trial(spans, policy, rules.conflicts, remove));
    const keep = trials[0], all = trials.at(-1);
    const candidates = [];
    let ordered = [];
    for (const id of ids) {
      const single = trials.find(t => t.remove.length === 1 && t.remove[0] === id);
      const original = row.grants.find(g => g.source === id);
      if (single.impact.length !== original.impact.length ||
          single.impact.some(({start, end, items}, i) => {
            const expected = original.impact[i];
            return start !== expected.start || end !== expected.end || compare(items, expected.items);
          })) fail();
      if (single.impact.length) continue;
      candidates.push(id);
      const proposal = [...ordered, id];
      if (!trials.find(t => compare(t.remove, proposal) === 0).impact.length) ordered = proposal;
    }

    const weights = new Map(row.grants.map(g => [g.source, g.outside]));
    const report = {
      id: row.id, kind: study.examples.find(item => item.id === row.id)?.kind || 'custom',
      horizon, sources, prior: group(prior), conflicts: keep.remaining_conflicts,
      outside_item_days: all.outside_removed_item_days, optional_item_days: all.optional_lost_item_days,
      conflict_region_days: keep.remaining_conflict_region_days, trials, candidates,
      greedy: ordered, value_greedy: greedy(trials), exposure_tie: greedy(trials, weights)
    };
    report.prior_item_days = volume(report.prior);
    report.recommended = choose(report, ids).remove;
    report.preserve_optional = choose(report, ids, {preserveOptional: true}).remove;
    report.conflicts_first = choose(report, ids, {conflictsFirst: true}).remove;
    return report;
  }

  function inspect(batch, data, employeeId) {
    try {
      return calculate(lookup(batch, data, employeeId), batch.policy_atoms, data);
    } catch (error) {
      if (Object.hasOwn(messages, error?.code)) throw error;
      fail();
    }
  }

  globalThis.JointReview = Object.freeze({inspect, choose});
})();
