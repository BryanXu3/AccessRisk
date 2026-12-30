((book) => {
  "use strict";

  const $ = id => document.getElementById(id);
  const cases = book.cases;
  const draftSchema = "accessrisk.draft.v1";
  const nonPrintable = new RegExp(book.invalid_chars, "u");
  const maxBytes = 256 * 1024;
  const rights = [
    ["self", "本人报价"], ["pool", "待分配报价"], ["peer", "同事报价"],
    ["view", "查看看板"], ["edit", "编辑看板"]
  ];
  const choices = [["must", "必需"], ["may", "可选"], ["none", "无需"]];
  const areas = [["A", "华东"], ["B", "华南"]];
  const keys = areas.flatMap(([area]) => rights.map(([key]) => area + "." + key));
  const instructions = {
    assess: "资料足够。列齐必需项和获准可选项，其余选“无需”。",
    separate: "保留冲突的两项和其他业务需要，不要自行删去其中一项。",
    defer: "资料不足、没有有效任务或需财务联合复核。按规则，两个权限列表均留空。"
  };
  const blank = () => cases.map(({id}) => ({
    id, verdict: null, choices: keys.map(() => null), reason: "", flag: false
  }));
  let entries = blank();
  let current = 0;
  let filter = "all";
  let dirty = false;
  let messageTimer;
  const active = () => entries[current];
  const codepoints = value => Array.from(value).length;
  const number = i => String(i + 1).padStart(2, "0");

  function element(tag, text, className) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (className) el.className = className;
    return el;
  }

  function message(text) {
    clearTimeout(messageTimer);
    $("message").textContent = text;
    $("message").hidden = false;
    messageTimer = setTimeout(() => { $("message").hidden = true; }, 6000);
  }

  function question(title, explanation, action, proceed) {
    $("promptTitle").textContent = title;
    $("promptText").textContent = explanation;
    $("confirm").textContent = action;
    $("confirm").onclick = () => {
      $("prompt").close();
      proceed();
    };
    $("prompt").showModal();
  }

  // Only structural checks. No ticket, receipt, job or work date enters this logic.
  function reasonError(text) {
    if (codepoints(text) > 500) return "理由最多 500 个字符。";
    if (nonPrintable.test(text)) {
      return "理由请写成一行，去掉换行、特殊空格和不可见字符。";
    }
    if (text.trim() !== text) return "请去掉理由首尾的空格。";
    return "";
  }

  function missing(entry) {
    const issues = [];
    if (!entry.verdict) issues.push("未选判断");
    else if (entry.verdict !== "defer") {
      const remaining = entry.choices.filter(x => x === null).length;
      if (remaining) issues.push("还有 " + remaining + " 项未选");
      else if (!entry.choices.includes("must")) issues.push("至少需要一项必需权限");
    }
    if (!entry.reason) issues.push("未写理由");
    else if (reasonError(entry.reason)) issues.push("理由格式有误");
    return issues;
  }

  function saveState(changed, text) {
    dirty = changed;
    $("saveState").textContent = text;
    $("mobileState").textContent = text;
    $("saveState").classList.toggle("dirty", changed);
    $("mobileState").classList.toggle("dirty", changed);
  }

  function changed() {
    if (!dirty) saveState(true, "有未导出的修改");
    progress();
    list();
  }

  function progress() {
    const done = entries.filter(entry => !missing(entry).length).length;
    $("progress").max = entries.length;
    $("progress").value = done;
    $("answered").textContent = "已答 " + done + " / " + entries.length;
    $("mobileCount").textContent = done + " / " + entries.length;
    $("pending").disabled = done === entries.length;
    $("review").classList.toggle("complete", done === entries.length);
  }

  function list() {
    const search = $("search").value.trim().toLowerCase();
    const items = document.createDocumentFragment();
    cases.forEach(({id, job, department}, i) => {
      const open = missing(entries[i]).length > 0;
      const flagged = entries[i].flag;
      if (filter === "open" && !open || filter === "flagged" && !flagged) return;
      if (![id, job, department].some(value => value.toLowerCase().includes(search))) return;
      const button = element("button");
      button.className = "person";
      if (i === current) button.setAttribute("aria-current", "true");
      const state = open ? "待答" : "已答";
      button.setAttribute("aria-label", [number(i), id, department, job, state, flagged ? "已标记" : ""].join(" "));
      button.append(element("span", number(i), "ordinal"), element("b", id), element("span", job, "job"),
        element("span", flagged ? "⚑" : open ? "○" : "✓", flagged ? "marked" : open ? "todo" : "done"));
      button.onclick = () => move(i);
      items.append(button);
    });
    if (!items.childNodes.length) items.append(element("p", "没有符合条件的员工。", "empty"));
    $("people").replaceChildren(items);
  }

  function scrollList() {
    const selected = $("people").querySelector('[aria-current="true"]');
    if (selected) selected.scrollIntoView({block: "nearest"});
  }

  function flag() {
    $("flag").setAttribute("aria-pressed", String(active().flag));
    $("flag").querySelector("span").textContent = active().flag ? "已标复查" : "标记复查";
  }

  function showMaterials() {
    const row = cases[current];
    $("employee").textContent = row.id;
    $("team").textContent = row.department + "  /  " + row.job;
    $("stamp").replaceChildren(...[
      "清单签章 " + row.confirmed_on, row.complete ? "完整" : "资料不完整",
      row.joint_finance ? "另有财务职责" : "无财务兼岗"
    ].map(value => element("span", value)));
    $("memo").textContent = row.memo;
    for (const key of ["tickets", "receipts"]) {
      $(key + "Count").textContent = row[key].length;
      const rows = row[key].map(line => element("li", line));
      if (!rows.length) rows.push(element("li", key === "tickets" ? "未附工单" : "未附回执", "absent"));
      $(key).replaceChildren(...rows);
    }
  }

  function buildMatrix() {
    for (const [key, label] of rights) {
      const row = element("tr");
      const heading = element("th", label);
      heading.scope = "row";
      row.append(heading);
      for (const [area, name] of areas) {
        const cell = element("td");
        const group = element("div", undefined, "options");
        const permission = area + "." + key;
        const index = keys.indexOf(permission);
        for (const [value, text] of choices) {
          const radio = element("input");
          radio.type = "radio";
          radio.name = permission;
          radio.value = value;
          radio.setAttribute("aria-label", name + label + "，" + text);
          radio.onchange = () => {
            active().choices[index] = value;
            showPicked();
            changed();
          };
          const choice = element("label");
          choice.append(radio, element("span", text));
          group.append(choice);
        }
        cell.append(group);
        row.append(cell);
      }
      $("matrix").append(row);
    }
  }

  function showPicked() {
    const selected = active().choices.filter(Boolean).length;
    const invalid = selected === keys.length && !active().choices.includes("must");
    $("picked").textContent = invalid ? "可判断的单据至少需要一项必需权限。" :
      "已选 " + selected + " / " + keys.length + " 项，两个区域均须逐项选择。";
    $("picked").classList.toggle("error", invalid);
  }

  function showJudgment() {
    const entry = active();
    for (const input of $("verdict").querySelectorAll("input")) input.checked = input.value === entry.verdict;
    $("instruction").textContent = instructions[entry.verdict] || "先选择判断，再按区域填写。具体标准见复核规则。";
    $("permissions").hidden = entry.verdict === "defer";
    for (const input of $("matrix").querySelectorAll("input")) {
      input.disabled = !entry.verdict || entry.verdict === "defer";
      input.checked = entry.choices[keys.indexOf(input.name)] === input.value;
    }
    showPicked();
  }

  function choose(verdict) {
    const entry = active();
    const apply = () => {
      entry.verdict = verdict;
      if (verdict === "defer") entry.choices.fill(null);
      showJudgment();
      changed();
    };
    if (verdict === "defer" && entry.choices.some(Boolean)) {
      showJudgment();
      question("改为暂缓判断？", "本单已选的权限将被清空。理由和复查标记会保留。", "清空权限并暂缓", apply);
    } else {
      apply();
    }
  }

  function showReason() {
    const value = active().reason;
    const error = reasonError(value);
    $("length").textContent = codepoints(value) + " / 500";
    $("reasonError").textContent = error;
    $("reasonError").hidden = !error;
    $("reason").setAttribute("aria-invalid", String(Boolean(error)));
  }

  function move(index, focus = true) {
    if ($("drawer").open) $("drawer").close();
    if ($("summary").open) $("summary").close();
    current = index;
    $("position").textContent = "第 " + number(index) + " / " + entries.length + " 单";
    $("previous").disabled = index === 0;
    $("next").disabled = index === entries.length - 1;
    showMaterials();
    flag();
    showJudgment();
    $("reason").value = active().reason;
    showReason();
    progress();
    list();
    scrollList();
    $("sheet").scrollTop = 0;
    if (focus) $("employee").focus({preventScroll: true});
  }

  function pending() {
    for (let step = 1; step <= entries.length; step++) {
      const i = (current + step) % entries.length;
      if (missing(entries[i]).length) {
        move(i);
        if (step === entries.length) message("仅当前单据还需补充。");
        return;
      }
    }
  }

  function review() {
    const open = entries.filter(e => missing(e).length).length;
    const flagged = entries.filter(e => e.flag).length;
    $("statistics").textContent = "已答 " + (entries.length - open) + "　待答 " + open + "　标记复查 " + flagged;
    $("checkHint").textContent = open ?
      "全部填写后可导出正式答卷。选择下面的单据继续填写，或先导出草稿。" :
      "已完成填写。请确认理由不含个人资料。仅将正式答卷 JSON 交给组织者，复查标记不会导出。";
    const items = document.createDocumentFragment();
    entries.forEach((entry, i) => {
      const issues = missing(entry);
      if (entry.flag) issues.push("已标记复查");
      if (!issues.length) return;
      const jump = element("button");
      jump.append(element("b", number(i) + " · " + entry.id), element("span", issues.join("、")));
      jump.onclick = () => move(i);
      items.append(jump);
    });
    $("issues").replaceChildren(items);
    $("submit").disabled = Boolean(open);
    $("summary").showModal();
    $("summary").querySelector(".dialog-body").scrollTop = 0;
  }

  function download(final) {
    if (final && entries.some(entry => missing(entry).length)) return;
    const invalid = entries.findIndex(entry => reasonError(entry.reason));
    if (invalid !== -1) {
      move(invalid);
      $("reason").focus();
      message("请先修正这条理由的格式，再导出。");
      return;
    }
    const payload = {
      schema: final ? book.schema : draftSchema,
      seat: book.seat,
      packet_sha256: book.packet_sha256
    };
    if (final) {
      payload.answers = entries.map(({id, verdict, choices, reason}) => ({
        id, verdict,
        must: keys.filter((_, i) => choices[i] === "must"),
        may: keys.filter((_, i) => choices[i] === "may"),
        reason
      }));
      $("summary").close();
    } else {
      payload.cursor = current;
      payload.entries = entries;
    }
    const data = new Blob([JSON.stringify(payload, null, 2) + "\n"], {type: "application/json"});
    const url = URL.createObjectURL(data);
    const link = element("a");
    link.href = url;
    link.download = "AccessRisk-" + book.seat + (final ? "-ballot.json" : "-draft.json");
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
    saveState(false, final ? "已请求下载答卷" : "已请求下载草稿");
    message((final ? "正式答卷" : "草稿") + "下载已发起。请确认文件已保存后再关闭页面。");
  }

  function requireValue(ok) {
    if (!ok) throw new Error("Invalid draft");
  }

  function fields(value, keys) {
    requireValue(value && typeof value === "object" && !Array.isArray(value));
    requireValue(Object.keys(value).length === keys.length && keys.every(k => Object.hasOwn(value, k)));
  }

  // JSON.parse silently replaces repeated members. Scan all string tokens (not just
  // keys), decode escaped names and check each object's own key set before use.
  function parseDraft(raw) {
    const data = JSON.parse(raw);
    const scopes = [];
    for (const [token, colon] of raw.matchAll(/"(?:\\.|[^"\\])*"(\s*:)?|[{}\[\]]/gu)) {
      if (token === "{" || token === "[") {
        requireValue(scopes.length < 4);
        scopes.push(new Set());
      } else if (token === "}" || token === "]") {
        scopes.pop();
      } else if (colon) {
        const key = JSON.parse(token.slice(0, -colon.length));
        const seen = scopes[scopes.length - 1];
        requireValue(!seen.has(key) && !["__proto__", "constructor", "prototype"].includes(key));
        seen.add(key);
      }
    }
    fields(data, ["schema", "seat", "packet_sha256", "cursor", "entries"]);
    requireValue(data.schema === draftSchema && data.seat === book.seat && data.packet_sha256 === book.packet_sha256);
    requireValue(Number.isInteger(data.cursor) && data.cursor >= 0 && data.cursor < cases.length);
    requireValue(Array.isArray(data.entries) && data.entries.length === cases.length);
    data.entries.forEach((entry, i) => {
      fields(entry, ["id", "verdict", "choices", "reason", "flag"]);
      requireValue(entry.id === cases[i].id && typeof entry.flag === "boolean");
      requireValue([null, "assess", "separate", "defer"].includes(entry.verdict));
      requireValue(Array.isArray(entry.choices) && entry.choices.length === keys.length);
      requireValue(entry.choices.every(v => v === null || choices.some(([key]) => key === v)));
      if (!entry.verdict || entry.verdict === "defer") requireValue(!entry.choices.some(Boolean));
      requireValue(typeof entry.reason === "string" && !reasonError(entry.reason));
    });
    return data;
  }

  function reset(data) {
    entries = data ? data.entries : blank();
    $("search").value = "";
    setFilter("all");
    saveState(false, data ? "已导入本卷草稿" : "本地填写 · 不自动保存");
    move(data ? data.cursor : 0, Boolean(data));
  }

  async function restore() {
    const file = $("file").files[0];
    $("file").value = "";
    if (!file) return;
    try {
      requireValue(file.size > 0 && file.size <= maxBytes);
      const text = new TextDecoder("utf-8", {fatal: true}).decode(await file.arrayBuffer());
      const data = parseDraft(text);
      const done = data.entries.filter(e => !missing(e).length).length;
      question("导入 " + book.seat + " 卷草稿？",
        "草稿已答 " + done + " / " + entries.length + " 单。导入会覆盖本页全部内容，未导出的修改将丢失。",
        "确认导入", () => reset(data));
    } catch {
      message("无法导入。请选择本卷导出的完整草稿 JSON（不超过 256 KB）。本页内容已保留。");
    }
  }

  function setFilter(value) {
    filter = value;
    for (const button of $("filters").children) {
      button.setAttribute("aria-pressed", String(button.dataset.filter === filter));
    }
    list();
  }

  function setDirectory() {
    const compact = matchMedia("(max-width: 1150px)").matches;
    if (!compact) $("drawer").close();
    (compact ? $("drawer") : $("rail")).append($("directory"));
    scrollList();
  }

  for (const button of document.querySelectorAll("[data-close]")) {
    button.onclick = () => button.closest("dialog").close();
  }
  for (const button of $("filters").children) button.onclick = () => setFilter(button.dataset.filter);
  for (const radio of $("verdict").querySelectorAll("input")) radio.onchange = () => choose(radio.value);
  $("search").oninput = list;
  $("flag").onclick = () => {
    active().flag = !active().flag;
    flag();
    changed();
  };
  $("reason").oninput = () => {
    const previous = missing(active()).length;
    active().reason = $("reason").value;
    showReason();
    if (!dirty || previous !== missing(active()).length) changed();
  };
  $("rules").onclick = () => $("guide").showModal();
  $("openList").onclick = () => {
    $("drawer").showModal();
    scrollList();
  };
  $("closeList").onclick = () => $("drawer").close();
  $("previous").onclick = () => move(current - 1);
  $("next").onclick = () => move(current + 1);
  $("pending").onclick = pending;
  $("draft").onclick = () => download(false);
  $("review").onclick = review;
  $("submit").onclick = () => download(true);
  $("restore").onclick = () => $("file").click();
  $("file").onchange = restore;
  $("clear").onclick = () => question("清空本卷？",
    "本页所有判断、理由和复查标记都会清除，无法撤销。已下载的文件不受影响。",
    "确认清空本卷", () => reset(null));
  window.addEventListener("beforeunload", event => {
    if (dirty) {
      event.preventDefault();
      event.returnValue = true;
    }
  });
  matchMedia("(max-width: 1150px)").addEventListener("change", setDirectory);
  buildMatrix();
  setDirectory();
  reset(null);
})(/* PACKET */);
