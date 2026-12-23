"use strict";

const lab = window.DRIFT_LAB;
const native = lab.scenarios.find((item) => item.id === "native");
const byId = (id) => document.getElementById(id);
const classifications = {
  alignment_unknown: "证据不足",
  permission_drift: "权限漂移",
  aligned_access: "授权一致",
};
const states = { unknown: "未知", no_path: "未发现有效路径", allowed: "允许", read: "已证实读取" };
const evidenceNames = {
  authorization_path: "候选授权边",
  withdrawal: "撤权记录",
  coverage: "覆盖水位",
  audit: "数据库审计",
  request_receipt: "应用回执",
  privilege_probe: "权限探针",
};
const stages = ["初看", "补证后"];

function node(tag, label, className) {
  const element = document.createElement(tag);
  if (label !== undefined) element.textContent = label;
  if (className) element.className = className;
  return element;
}

const scenarioLinks = new Map(lab.scenarios.map((scenario) => {
  const link = node("a", scenario.title);
  link.href = "#" + scenario.id;
  byId("scenarios").append(link);
  return [scenario.id, link];
}));

function milliseconds(ms) {
  if (ms === null) return "无记录";
  return (ms > 0 ? "+" : "") + ms + " ms";
}

function timeline(scenario, compare) {
  const data = scenario.timeline;
  const landmarks = [
    ["withdrawal", "撤权", data.withdrawal_ms],
    ["read", "读取", data.read_ms],
    ["restore", "恢复授权", data.restore_ms],
  ].sort((a, b) => a[2] - b[2]);
  const values = landmarks.map((landmark) => landmark[2]);
  const padding = 80;
  const tolerance = data.clock_uncertainty_ms;
  const originalWithdrawal = native.timeline.withdrawal_ms;
  const showOriginalWithdrawal = compare && originalWithdrawal !== data.withdrawal_ms;
  if (showOriginalWithdrawal) values.push(originalWithdrawal);
  const start = Math.min(...values, -tolerance) - padding;
  const end = Math.max(...values, tolerance) + padding;
  const position = (value) => (value - start) * 100 / (end - start);
  const plot = node("div", undefined, "plot");
  plot.setAttribute("aria-hidden", "true");
  const band = node("span", undefined, "band");
  band.style.left = position(-tolerance) + "%";
  band.style.width = position(tolerance) - position(-tolerance) + "%";
  plot.append(band, node("span", undefined, "axis"));
  const chips = node("div", undefined, "plot-chips");
  for (const [kind, label, offset] of landmarks) {
    const marker = node("span", undefined, "marker " + kind);
    marker.style.left = position(offset) + "%";
    plot.append(marker);
    chips.append(node("span", label + " " + milliseconds(offset), kind));
  }
  if (showOriginalWithdrawal) {
    const original = node("span", undefined, "marker withdrawal native");
    original.style.left = position(originalWithdrawal) + "%";
    plot.append(original);
    chips.append(node("span", "原始撤权 " + milliseconds(originalWithdrawal), "withdrawal"));
  }
  chips.append(node("span", "时钟容差 ±" + tolerance + " ms"));
  byId("timeline").replaceChildren(plot, chips);
}

function revisionCard(revision, original) {
  const card = node("article", undefined, "panel");
  const result = node("div", classifications[revision.classification], "result " + revision.classification);
  result.append(node("code", revision.classification));
  const facts = node("dl", undefined, "facts");
  for (const [label, value] of [
    ["IAM 授权", states[revision.iam_authorization]],
    ["数据库结果", states[revision.db_outcome]],
    ["数据库权限", states[revision.db_permission]],
    ["成员审计覆盖至", milliseconds(revision.membership_through_ms)],
    ["本次证据截止", milliseconds(revision.known_ms)],
  ]) {
    facts.append(node("dt", label), node("dd", value));
  }
  const evidence = node("ul", undefined, "evidence");
  for (const [id, label] of Object.entries(evidenceNames)) {
    const count = revision.evidence[id] ?? 0;
    evidence.append(node("li", label + " " + count, count ? undefined : "missing"));
  }
  card.append(
    node("h4", stages[revision.revision - 1], "phase"),
    result,
    node("p", revision.reason, "reason"),
    facts,
    evidence,
  );
  if (original) {
    card.append(node("p",
      "原始记录 · " + classifications[original.classification] +
      " · 成员审计覆盖 " + milliseconds(original.membership_through_ms) +
      " · 应用回执 " + (original.evidence.request_receipt ?? 0),
      "baseline",
    ));
  }
  return card;
}

let activeScenario = native;

function render() {
  const id = window.location.hash.slice(1);
  if (id !== "scope-study") {
    activeScenario = lab.scenarios.find((item) => item.id === id) ?? native;
  }
  const scenario = activeScenario;
  for (const [linkId, link] of scenarioLinks) {
    if (linkId === scenario.id) link.setAttribute("aria-current", "true");
    else link.removeAttribute("aria-current");
  }
  byId("origin").textContent = scenario.origin;
  byId("scenario-title").textContent = scenario.title;
  byId("scenario-change").textContent = scenario.change;
  byId("compare-control").hidden = scenario === native;
  const compare = scenario !== native && byId("compare").checked;
  timeline(scenario, compare);
  byId("revisions").replaceChildren(...scenario.revisions.map(
    (revision, index) => revisionCard(revision, compare ? native.revisions[index] : null),
  ));
}

window.addEventListener("hashchange", render);
byId("compare").addEventListener("change", render);
render();

function renderGrid() {
  const withReceipt = byId("receipt-toggle").checked;
  const data = lab.sensitivity.filter(row => row.receipt === withReceipt);
  const offsets = [...new Set(data.map(row => row.offset_ms))];
  const bands = [...new Set(data.map(row => row.band_ms))];
  const labels = { alignment_unknown: "未知", aligned_access: "一致", permission_drift: "漂移" };
  const table = byId("clock-grid");
  table.replaceChildren();
  const head = table.createTHead().insertRow();
  for (const title of ["Δ / ε", ...bands]) {
    const cell = node("th", title);
    cell.scope = "col";
    head.append(cell);
  }
  const body = table.createTBody();
  const summary = Object.entries(labels).map(([key, label]) =>
    label + " " + data.filter(row => row.final === key).length
  ).join("　·　");
  byId("grid-counts").textContent = "补证后　" + summary;
  const select = (row, button) => {
    table.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b === button)));
    table.dataset.held = row.offset_ms + "/" + row.band_ms;
    const delta = Math.abs(row.offset_ms);
    const relation = delta === row.band_ms ? "=" : delta < row.band_ms ? "<" : ">";
    byId("grid-output").replaceChildren(
      node("strong", "相距 " + delta + " ms " + relation + " 容差 " + row.band_ms + " ms"),
      node("p", "IAM · " + states[row.iam] + "　/　数据库 · " + states[row.outcome] +
        "　/　" + classifications[row.first] + " → " + classifications[row.final]),
      node("p", row.reason),
    );
  };
  let picked;
  for (const offset of offsets) {
    const tr = body.insertRow();
    const heading = node("th", (offset > 0 ? "+" : "") + offset);
    heading.scope = "row";
    tr.append(heading);
    for (const row of data.filter(item => item.offset_ms === offset)) {
      const button = node("button", labels[row.final], row.final);
      button.type = "button";
      button.setAttribute("aria-label", "撤权偏移 " + offset + "，容差 " + row.band_ms + "，" + labels[row.final]);
      button.addEventListener("click", () => select(row, button));
      tr.insertCell().append(button);
      if ((table.dataset.held || "-507/506") === offset + "/" + row.band_ms) picked = button;
    }
  }
  picked.click();
}
byId("receipt-toggle").addEventListener("change", renderGrid);
renderGrid();

function renderScopeStudy() {
  const conditions = lab.scope_study ?? [];
  const selector = byId("scope-condition");
  if (!conditions.length) {
    selector.disabled = true;
    byId("scope-change").textContent = "当前离线快照缺少对照结果，请重新生成实验数据。";
    byId("scope-lesson").hidden = true;
    return;
  }

  for (const [index, condition] of conditions.entries()) {
    const label = node("label");
    const input = node("input");
    input.type = "radio";
    input.name = "scope-condition";
    input.value = condition.id;
    input.checked = index === 0;
    input.addEventListener("change", () => renderCondition(condition));
    label.append(input, node("span", condition.title));
    byId("scope-options").append(label);
  }

  function renderCondition(condition) {
    byId("scope-change").textContent = condition.change;
    byId("scope-lesson").textContent = condition.lesson;
    const cards = ["early", "late"].map((stage, index) => {
      const result = condition[stage];
      const card = node("article", undefined, "scope-stage");
      const methods = node("dl");
      for (const [key, title, count, label] of [
        ["tenant", "原 V3 · 租户级", result.nearby, "临近变更"],
        ["path", "实验 · 候选路径级", result.relevant, "路径相关变更"],
      ]) {
        const row = node("div", undefined, "scope-method");
        row.dataset.method = key;
        const name = node("dt", title);
        name.append(node("span", label + " " + count + " 条", "scope-count"));
        const verdict = node("dd");
        const classification = result[key];
        verdict.append(node("span", classifications[classification], "result " + classification));
        row.append(name, verdict);
        methods.append(row);
      }
      card.dataset.stage = stage;
      const coverage = result.covered ? "水位已覆盖容差上界" : "水位未覆盖容差上界";
      card.append(node("h3", stages[index]), node("p", coverage, "scope-coverage"), methods);
      return card;
    });
    byId("scope-stages").replaceChildren(...cards);
  }

  renderCondition(conditions[0]);
}

renderScopeStudy();
