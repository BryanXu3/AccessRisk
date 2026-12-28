// Called by verify_web.py in a local Node process. Emit one JSON record per employee.
'use strict';

const assert = require('node:assert/strict');
globalThis.window = globalThis; // The existing governance snapshot assigns to window.
require('../../web/governance-batch-data.js');
require('../../web/joint-data.js');
require('../../web/joint-model.js');

const {GOVERNANCE_BATCH: batch, JOINT_REVIEW: data, JointReview: model} = globalThis;
const inspect = id => model.inspect(batch, data, id);
const policies = [{}, {preserveOptional: true}, {conflictsFirst: true},
  {preserveOptional: true, conflictsFirst: true}];
const original = JSON.stringify([batch, data]);

for (const person of batch.people) {
  let report;
  try {
    report = inspect(person.id);
  } catch (error) {
    assert.ok(!person.evaluated && error.message && ['left', 'no_grant', 'unknown'].includes(error.code));
    console.log(JSON.stringify({id: person.id, reason: error.code}));
    continue;
  }
  assert.equal(report.id, person.id);
  const restricted = report.trials.map(t =>
    policies.map(options => model.choose(report, [...t.remove].reverse(), options).remove));
  console.log(JSON.stringify({report, restricted}));
}
assert.equal(JSON.stringify([batch, data]), original, 'Inspection mutated its inputs');

const faults = [];
function reject(name, operation, code = 'snapshot_mismatch') {
  assert.throws(operation, e => e.code === code && e.message.length > 0, name);
  faults.push(name);
}
function mismatch(name, target, key, wrong) {
  const previous = target[key];
  target[key] = wrong;
  try {
    reject(name, () => inspect('S00116'));
  } finally {
    target[key] = previous;
  }
}

const row = batch.people.find(person => person.id === 'S00116');
const trial = inspect('S00116');
mismatch('input digest', batch, 'input_sha256', '0'.repeat(64));
mismatch('snapshot date', batch, 'as_of', '2026-12-14');
mismatch('policy atom', batch.policy_atoms[0], 1, 'wrong.column');
mismatch('eligibility', row, 'evaluated', false);
mismatch('changed term', row.posts[0], 'end', 59);
mismatch('future start', row.grants[0], 'start', 1);
mismatch('duplicate ID', row.grants[1], 'source', row.grants[0].source);
mismatch('delayed claim', row.grants[0].impact[0], 'start', 44);
mismatch('role mapping', data.rules.roles, 'board', ['order_lookup']);
mismatch('study totals', data.study.methods.exact, 'lost_item_days', 1);
mismatch('example result', data.study.examples[0].trials[0], 'lost_item_days', 1);
const swapped = {...batch, people: [...batch.people]};
swapped.people[1] = swapped.people[0];
reject('wrong roster before first inspection', () => model.inspect(swapped, data, 'S00116'));
reject('unknown employee', () => inspect('S99999'), 'not_found');
reject('empty data', () => model.inspect(batch, null, 'S00116'));
reject('duplicate selection', () => model.choose(trial, [1, 1]), 'invalid_selection');
reject('foreign selection', () => model.choose(trial, [98]), 'invalid_selection');
reject('string selection', () => model.choose(trial, ['1']), 'invalid_selection');
reject('non-boolean option', () => model.choose(trial, [1], {preserveOptional: 1}), 'invalid_selection');
reject('misspelled option', () => model.choose(trial, [1], {conflictsFist: true}), 'invalid_selection');
assert.deepEqual(inspect('S00116'), trial, 'Inspection did not recover after restoring input');
assert.equal(JSON.stringify([batch, data]), original);
console.log(JSON.stringify({faults}));
