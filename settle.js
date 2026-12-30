function estimateWeek(tickets, duties) {
  const union = (arrays) => new Set(arrays.flat());
  const without = (a, b) => [...a].filter((x) => !b.has(x));

  let drop = new Set(),
    retain = new Set();
  return [1, 2, 3, 4, 5, 6, 7].map((d) => {
    const pick = (test) => tickets.filter(([a, b]) => test(a, b)).map((t) => duties[t[2]]);
    const entries = pick((a) => a === d - 1);
    const exits = union(pick((a, b) => b === d - 1));
    const needed = union(pick((a, b) => a <= d - 1 && d - 1 < b));
    drop = union([without(drop, exits), ...entries]);
    retain = needed.size ? union([[...retain], ...entries]) : new Set();
    return [drop, retain, needed].map((rights) => ({
      actual: [...rights],
      required: [...needed],
      missing: without(needed, rights),
      extra: without(rights, needed),
    }));
  });
}

(() => {
  "use strict";
  const data = window.TERM_CONTROLS;
  const $ = (id) => document.getElementById(id);
  const names = {
    remove_team: "退出查看团队",
    remove_direct: "移除个人直授",
    add_team: "加入查看团队",
    add_direct: "新增个人直授",
    keep_team: "撤直授，留团队",
    unchanged: "授权不变",
  };
  const types = { both: "接单和核数", sales: "接单", view: "核数" };
  const rightName = { "B.self": "本人报价", "B.pool": "待分配报价", "B.view": "查看看板" };
  const policies = {
    remove_on_expiry: "到期即撤",
    wait_for_last: "等到最后",
    review_active: "按在期工单复核",
  };
  const offsets = [...data.offsets, "末次"];
  const count = (list, test) => list.filter(test).length;
  const inRange = (x, size) => Number.isInteger(x) && x >= 0 && x < size;
  const agreement = (sample, want) => sample[1] === want && sample[2] === (want ? 200 : 403);
  const seen = (sample) => (sample[1] ? "搜得到" : "搜不到");
  const readable = (sample) => ({ 200: "能打开", 403: "拒绝访问", 404: "结果不确定" })[sample[2]];
  const seconds = (sample) => (sample[0] / 1000).toFixed(3) + " 秒";
  const int = (value) => value.toLocaleString("zh-CN");
  function node(tag, text, cls) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    return el;
  }
  function link(label, href, cls) {
    const a = node("a", label, cls);
    a.href = href;
    return a;
  }
  function label(el, key, value) {
    const item = node("div");
    item.append(node("small", key), node("strong", value));
    el.append(item);
  }
  function opt(value, text) {
    const item = node("option", text);
    item.value = value;
    return item;
  }
  function tab(isDays) {
    $("to-days").setAttribute("aria-current", isDays ? "page" : "false");
    $("to-probe").setAttribute("aria-current", isDays ? "false" : "page");
    $("days-view").hidden = !isDays;
    $("probe-view").hidden = isDays;
  }
  function matrix(arm, n, index) {
    const area = $("matrix");
    if (!area.childElementCount) {
      area.append(node("b", "授权变更", "label"));
      offsets.forEach((v) => area.append(node("b", v === "末次" ? v : v + "s", "offset")));
      for (const [key, title] of Object.entries(names)) {
        const group = data.arms[key];
        area.append(node("b", title, "label"));
        offsets.forEach((d, i) => {
          const ok = count(group.rows, (r) => agreement(r.series[i], group.wanted));
          const unknown = count(group.rows, (r) => r.series[i][2] === 404);
          const state = ok === group.rows.length ? "ok" : unknown ? "unknown" : "mix";
          const info = [
            title,
            d === "末次" ? d : d + " 秒",
            ok + " 人符合预期",
            unknown + " 人无法确认",
          ].join("，");
          const cell = link(ok, "#probe/" + key + "/0/" + i, "cell c-" + state);
          cell.setAttribute("aria-label", info);
          cell.title = info;
          cell.dataset.arm = key;
          cell.dataset.offset = i;
          area.append(cell);
        });
      }
    }
    area.querySelectorAll("a").forEach((a) => {
      const key = a.dataset.arm,
        i = Number(a.dataset.offset);
      a.href = "#probe/" + key + "/" + n + "/" + i;
      a.setAttribute("aria-current", key === arm && index === i ? "true" : "false");
    });
  }
  function timeline(code, n, i) {
    const group = data.arms[code];
    const row = group.rows[n];
    const s = row.series[i];
    const want = group.wanted;
    const first = row.series.findIndex(
      (v, j) => j > 0 && agreement(v, want) && agreement(row.series[j - 1], want),
    );
    const here = agreement(s, want);
    const twice = here && i > 0 && agreement(row.series[i - 1], want);
    matrix(code, n, i);
    const status = twice
      ? "连续两次符合预期"
      : s[2] === 404
        ? "无法确认，继续观察"
        : here
          ? "本次一致，再读一次"
          : "两种观察尚未一致";
    $("picked").textContent = names[code] + " · " + seconds(s);
    $("sample").replaceChildren(...group.rows.map((r, j) => opt(j, "第 " + r.round + " 轮 · " + r.subject)));
    $("sample").value = n;
    const out = $("readout");
    out.replaceChildren();
    label(out, "变更前", seen(row.before) + " · " + row.before[2]);
    label(out, "变更后预期", want ? "可查看" : "不可查看");
    label(out, "搜索列表", seen(s));
    label(out, "读取看板", s[2] + " · " + readable(s));
    label(out, "判断", status);
    out.lastChild.className = twice ? "positive" : "pending";
    const go = (j) => {
      location.hash = "probe/" + code + "/" + n + "/" + j;
    };
    $("sample").onchange = (event) => {
      location.hash = "probe/" + code + "/" + event.target.value + "/" + i;
    };
    $("prev").disabled = i === 0;
    $("next").disabled = i === offsets.length - 1;
    $("follow").disabled = first < 0 || first === i;
    $("prev").onclick = () => go(i - 1);
    $("next").onclick = () => go(i + 1);
    $("follow").onclick = () => go(first);
    $("to-probe").href = "#probe/" + code + "/" + n + "/" + i;
    const failures = count(group.rows, (r) => !agreement(r.series[0], want));
    let detail =
      "在这一组 " + group.rows.length + " 个样本中，第一次回读有 " + failures + " 个未同时符合预期。";
    detail +=
      first < 0
        ? "选中样本未确认。"
        : "选中样本首次连续两次符合预期的时间为 " +
          seconds(row.series[first - 1]) +
          " 和 " +
          seconds(row.series[first]) +
          "。";
    $("observations").textContent = detail;
    document.title = names[code] + " · " + seconds(s) + " · Access Risk";
  }
  function choice(value, caption, entries) {
    const lbl = node("label", caption);
    const select = node("select");
    select.append(...entries);
    select.value = value;
    lbl.append(select);
    return lbl;
  }
  const days = [1, 2, 3, 4, 5, 6, 7];
  function planInput(tickets) {
    const form = $("planning");
    if (!form.childElementCount) {
      for (let k = 0; k < 2; k++) {
        const row = node("div");
        row.append(
          node("b", k ? "工单乙" : "工单甲"),
          choice(
            "both",
            "职责",
            Object.entries(types).map(([v, t]) => opt(v, t)),
          ),
          choice(
            0,
            "开始",
            days.map((d) => opt(d - 1, "1 月 " + d + " 日")),
          ),
          choice(
            1,
            "到期",
            days.map((d) => opt(d, "1 月 " + (d + 1) + " 日")),
          ),
        );
        form.append(row);
      }
      form.onchange = (event) => {
        const inputs = [...form.children].map((row) => {
          const [kind, start, end] = row.querySelectorAll("select");
          if (Number(start.value) >= Number(end.value)) {
            if (event.target === start) end.value = Number(start.value) + 1;
            else start.value = Number(end.value) - 1;
          }
          return [start.value, end.value, kind.value];
        });
        location.hash = "days/" + inputs.flat().join("/");
      };
    }
    tickets.forEach(([a, b, kind], i) => {
      const [role, start, end] = form.children[i].querySelectorAll("select");
      role.value = kind;
      start.value = a;
      end.value = b;
    });
  }
  const description = (keys) =>
    keys.length
      ? Object.keys(rightName)
          .filter((k) => keys.includes(k))
          .map((k) => rightName[k])
          .join("、")
      : "无华南权限";
  function selectDay(col, day, item) {
    $("week")
      .querySelectorAll("button")
      .forEach((el, i) => el.setAttribute("aria-pressed", String(i === 7 * col + day)));
    const out = $("day-info");
    out.replaceChildren();
    const verdict = item.extra.length
      ? "多留了" + description(item.extra)
      : item.missing.length
        ? "误撤了" + description(item.missing)
        : "权限与任务相符";
    label(out, "1 月 " + (day + 1) + " 日 · " + Object.values(policies)[col], verdict);
    label(out, "任务需要", description(item.required));
    label(out, "当天可用", description(item.actual));
  }
  function calendar(tickets, selected) {
    planInput(tickets);
    const query = "days/" + tickets.flat().join("/");
    $("to-days").href = "#" + query;
    const grid = $("week");
    const rows = estimateWeek(tickets, data.duties);
    grid.replaceChildren(node("b", "工单与规则", "label"), ...days.map((i) => node("b", "1/" + i, "offset")));
    tickets.forEach(([start, end, kind], i) => {
      grid.append(node("b", (i ? "乙" : "甲") + " · " + types[kind], "label"));
      days.forEach((d) =>
        grid.append(
          node(
            "span",
            d > start && d <= end ? "在期" : "–",
            d > start && d <= end ? "active duty" + i : "empty",
          ),
        ),
      );
    });
    let focus = selected;
    Object.values(policies).forEach((title, j) => {
      grid.append(node("b", title, "label"));
      rows.forEach((day, i) => {
        const item = day[j];
        const issue = item.missing.length || item.extra.length;
        const text = issue ? (item.missing.length ? "少 " : "多 ") + issue : "相符";
        const el = node(
          "button",
          text,
          "cell " + (issue ? (item.extra.length ? "c-unknown" : "c-mix") : "c-ok"),
        );
        el.setAttribute("aria-label", title + " 1 月 " + (i + 1) + " 日 " + text);
        el.onclick = () => {
          location.hash = query + "/" + j + "/" + i;
        };
        if (!focus && issue) focus = [j, i];
        grid.append(el);
      });
    });
    const [arm, d] = focus || [2, 0];
    selectDay(arm, d, rows[d][arm]);
    document.title = "比较工单到期规则 · Access Risk";
  }
  const examples = { split: "0/3/both/1/6/view", renew: "0/3/both/3/7/both", cross: "0/4/sales/1/6/view" };
  function render() {
    const [kind, a, b, c, d, e, f, g, h] = location.hash.slice(1).split("/");
    const dayView = kind === "days";
    tab(dayView);
    if (!dayView) {
      timeline(
        Object.hasOwn(names, a) ? a : "remove_team",
        inRange(+b, 6) ? +b : 0,
        inRange(+c, offsets.length) ? +c : 0,
      );
      return;
    }
    const tickets = [
      [+a, +b, c],
      [+d, +e, f],
    ];
    const valid = tickets.every(
      ([start, end, type]) =>
        inRange(start, 7) && inRange(end - 1, 7) && end > start && Object.hasOwn(types, type),
    );
    const selected = valid && inRange(+g, 3) && inRange(+h, 7) ? [+g, +h] : null;
    calendar(
      valid
        ? tickets
        : [
            [0, 3, "both"],
            [1, 6, "view"],
          ],
      selected,
    );
  }
  $("version").textContent = data.version;
  Object.entries(policies).forEach(([code, name]) => {
    const row = node("p");
    const values = data.calendar.policies[code];
    row.append(
      node("span", name),
      node(
        "b",
        int(values.schedules_with_gaps) + " 组误撤 · " + int(values.schedules_with_excess) + " 组多留",
      ),
    );
    $("totals").append(row);
  });
  $("totals").prepend(
    node("p", int(data.calendar.schedules) + " 种排期，逐日核对 " + int(data.calendar.days) + " 次。"),
  );
  document.querySelectorAll("[data-case]").forEach(
    (b) =>
      (b.onclick = () => {
        location.hash = "days/" + examples[b.dataset.case];
      }),
  );
  window.addEventListener("hashchange", render);
  render();
})();
