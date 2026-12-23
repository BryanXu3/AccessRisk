(() => {
  "use strict";
  const byId = id => document.getElementById(id);
  const report = window.AUTHORIZATION_BOUNDS;
  const publicData = window.IAM_REPLAY;
  const offline = location.protocol !== "http:" || !["127.0.0.1", "localhost"].includes(location.hostname);
  const fmt = n => Number(n).toLocaleString("en-US");
  const signed = n => n == null ? "缺失" : `${n > 0 ? "+" : n < 0 ? "−" : ""}${fmt(Math.abs(n))}`;
  const ms = n => `${signed(n)} ms`;
  const text = (id, value) => { byId(id).textContent = value; };
  const verdicts = {
    aligned_access: "授权一致", permission_drift: "权限漂移",
    alignment_unknown: "证据不足", blocked_access: "数据库拒绝",
  };
  const iam = {allowed: "存在授权路径", no_path: "没有授权路径", unknown: "仍无法确定"};
  const titles = {tenant: "租户范围", path: "候选路径", bounds: "授权上下界", exact: "共同时钟复核"};
  const levels = {must: "必然有效", may: "可能有效", absent: "已失效"};
  const sources = {membership: "成员关系", assigned: "角色分配", permits: "目录许可"};
  const intro = {
    case: "查询发生时，哪些授权路径一定有效？",
    research: "逐一检查可能的事件顺序，区分错误确定与合理的证据不足。",
    public: "用公开的身份变更记录检验算法，读取、许可目录与水位均为实验假设。",
  };
  function el(tag, content, className) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (content != null) node.textContent = content;
    return node;
  }
  function link(label, url) {
    const a = el("a", label);
    a.href = url;
    return a;
  }
  if (!report?.scenarios?.length) {
    byId("case-view").hidden = true;
    byId("load-error").hidden = false;
    text("load-error", "本地授权快照未载入。请检查 bounds-data.js。");
    return;
  }
  const cases = new Map(report.scenarios.map(row => [row.id, row]));
  const defaultBand = report.band_ms;
  let current = cases.get("alternate");
  let stage = "late";
  let mode = "case";
  let request;
  let pending;
  let sequence = 0;

  function radio(name, value, title) {
    const label = el("label");
    const input = el("input");
    input.type = "radio";
    input.value = String(value);
    input.name = name;
    label.append(input, el("span", title));
    return label;
  }
  function setupCases() {
    text("case-count", `${cases.size} 组`);
    const groups = new Map([
      ["native", "原始与对照"], ["dormant", "授权路径"], ["boundary", "先后顺序"], ["catalog", "证据条件"],
    ]);
    const group = el("fieldset");
    group.append(el("legend", "选择实验条件", "sr-only"));
    let options;
    for (const row of cases.values()) {
      if (groups.has(row.id)) {
        group.append(el("p", groups.get(row.id), "group-title"));
        options = el("optgroup");
        options.label = groups.get(row.id);
        byId("case-select").append(options);
      }
      group.append(radio("case", row.id, row.title));
      const option = el("option", row.title);
      option.value = row.id;
      options.append(option);
    }
    byId("cases").append(group);
    const choose = event => {
      const id = event.target.value;
      if (!cases.has(id)) return;
      location.hash = caseHash(id, stage, defaultBand);
    };
    group.addEventListener("change", choose);
    byId("case-select").addEventListener("change", choose);
    byId("stages").addEventListener("change", event => {
      stage = event.target.value;
      showProof();
      syncHash(caseHash(current.id, stage, current.band_ms));
    });
    byId("band").disabled = offline;
    byId("reset").disabled = offline;
    byId("band").addEventListener("input", event => setBand(event.target.valueAsNumber, 120));
    byId("reset").addEventListener("click", () => setBand(defaultBand, 0));
  }

  // Drawing follows the projected nodes and relationships in each sealed intervention.
  function svg(tag, attrs = {}, label) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
    if (label != null) node.textContent = label;
    return node;
  }
  const glyph = {
    user: "M-5 -5a5 5 0 1 0 10 0a5 5 0 1 0 -10 0 M-10 10v-1a10 7 0 0 1 20 0v1",
    group: "M-4 -3a4 4 0 1 0 8 0a4 4 0 1 0 -8 0 M-7 10v-1a7 6 0 0 1 14 0v1 M-7 -8a3.5 3.5 0 0 0 0 7 M7 -8a3.5 3.5 0 0 1 0 7 M-9 2q-4 1 -4 6 M9 2q4 1 4 6",
    role: "M0 -11 Q4 -8 10 -7 V-1 Q10 6 0 12 Q-10 6 -10 -1 V-7 Q-4 -8 0 -11 Z M-4 0l3 3 6 -6",
    asset: "M-10 -7a10 4 0 1 0 20 0a10 4 0 1 0 -20 0 M-10 -7V7a10 4 0 0 0 20 0V-7 M-10 0a10 4 0 0 0 20 0",
  };
  function graphNode(point, radius, small) {
    const {x, y, kind, name} = point;
    const node = svg("g", {
      transform: `translate(${x} ${y})`,
      class: kind === "user" || kind === "asset" ? "end" : "",
    });
    node.append(
      svg("circle", {r: radius + 4, fill: "#e7efef"}),
      svg("circle", {r: radius, class: "shape"}),
      svg("path", {
        d: glyph[kind], class: "icon", fill: "none", stroke: "currentColor",
        "stroke-linecap": "round", "stroke-linejoin": "round", "stroke-width": 1.9,
        transform: `scale(${radius / 23})`,
      }),
      svg("text", {y: radius + 20, "text-anchor": "middle", "font-size": small ? 12 : 14, fill: "#183246"}, name),
    );
    return node;
  }
  function graphEdge(edge, points, r, small) {
    const a = points.get(edge.src), b = points.get(edge.dst);
    const x = b.x - a.x, y = b.y - a.y;
    const length = Math.hypot(x, y), ux = x / length, uy = y / length;
    const start = [a.x + ux * (r + 6), a.y + uy * (r + 6)];
    const end = [b.x - ux * (r + 8), b.y - uy * (r + 8)];
    const group = svg("g", {class: `edge ${edge.state}`});
    const label = edge.source === "assigned" && edge.src === "员工" ? "直授角色" : sources[edge.source];
    group.append(
      svg("title", {}, `${a.name} → ${b.name}，${label}，${levels[edge.state]}`),
      svg("path", {
        d: `M${start.join(" ")} L${end.join(" ")}`, fill: "none",
        stroke: "currentColor", "stroke-width": edge.state === "must" ? 2.5 : 2,
      }),
      svg("polygon", {
        points: "0,-4 8,0 0,4", fill: "currentColor",
        transform: `translate(${end[0]-ux*5} ${end[1]-uy*5}) rotate(${Math.atan2(y,x)*180/Math.PI})`,
      }),
    );
    const width = length - 2*r;
    const symbol = edge.state === "absent" ? "×" : edge.state === "may" ? "?" : "✓";
    const full = !small && width > 116;
    const marker = full ? `${symbol}  ${label}` : symbol;
    if (width >= 44 || edge.state !== "must") {
      const cx = (a.x+b.x)/2, cy = (a.y+b.y)/2;
      const w = full ? 80 : 16;
      group.append(
        svg("rect", {x: cx-w/2, y: cy-10, width: w, height: 20, rx: 5}),
        svg("text", {x:cx, y:cy+4.6, fill: "currentColor", "text-anchor":"middle", "font-size":full ? 12.5 : 15}, marker),
      );
    }
    return group;
  }
  function drawGraph() {
    if (mode !== "case") return;
    const data = current[stage], edges = data.frontier, box = byId("graph");
    const w = Math.max(260, Math.round(box.clientWidth));
    const small = w < 530;
    const r = small ? (w < 335 ? 15 : 18) : 25;
    const gap = Math.max(r + 14, Math.round(w * .09));
    const nested = edges.some(e => e.src.startsWith("组") && e.dst.startsWith("组"));
    const other = edges.some(e => e.src === "员工 2");
    const direct = edges.some(e => e.src === "员工" && e.source === "assigned");
    const height = nested ? 237 : small ? 169 : 192;
    const image = svg("svg", {viewBox: `0 0 ${w} ${height}`, role: "img"});
    if (!data.covered) {
      const description = `水位要求至少到 ${ms(current.band_ms)}。${data.explanation}`;
      image.setAttribute("aria-label", description);
      image.append(svg("text", {x: w/2, y:28, "text-anchor":"middle", fill:"#794411", "font-size":small?12:14}, `须覆盖到 ${ms(current.band_ms)}，暂不建图`));
      const left = small ? 77 : w * .25, right = small ? w - 85 : w * .75;
      for (const [i, [name, title]] of Object.entries(sources).entries()) {
        const offset = data.through_ms[name], y = 61 + i * 39;
        const color = offset == null || offset < current.band_ms ? "#a55e0b" : "#136d62";
        const progress = Math.max(0, Math.min(1, (offset + 3000)/(current.band_ms + 3000)));
        const end = left + (right - left)*progress;
        image.append(
          svg("text", {x:left-11,y:y+4,"text-anchor":"end","font-size":12.5,fill:"#354e60"}, title),
          svg("path", {d:`M${left} ${y}H${right}`, stroke:"#dde6e7", "stroke-width":5}),
          svg("path", {d:`M${left} ${y}H${end}`, stroke:color, "stroke-width":5}),
          svg("circle", {cx:end,cy:y,r:4.5,fill:color}),
          svg("text", {x:right+10,y:y+4,"font-size":12,fill:color}, ms(offset)),
        );
      }
      box.replaceChildren(image);
      return;
    }
    const top = small ? 29 : 39, main = direct ? (small ? 112 : 127) : nested ? 104 : height/2-10;
    const points = new Map();
    const put = (id, kind, t, y, name = id) => points.set(id, {x:gap + (w-2*gap)*t, y, name, kind});
    put("员工", "user", 0, other ? top : main);
    put("角色 1", "role", nested ? .76 : .7, main, "角色");
    put("资产", "asset", 1, main);
    if (other) put("员工 2","user",0,small ? 111 : 129,"旁人");
    if (nested) {
      const groupEdge = edges.find(e => e.src.startsWith("组") && e.dst.startsWith("组"));
      put(groupEdge.src, "group", .245, top);
      put(groupEdge.dst, "group", .51, top);
      const old = edges.find(e => e.src === "员工" && e.dst !== groupEdge.src);
      put(old.dst, "group", .37, small ? 179 : 171);
    } else {
      put("组 1", "group", .35, direct ? top : main, "财务组");
    }
    image.setAttribute("aria-label", edges.map(e => `${points.get(e.src).name}到${points.get(e.dst).name}${levels[e.state]}`).join("，"));
    for (const edge of edges) image.append(graphEdge(edge, points, r, small));
    for (const node of points.values()) image.append(graphNode(node, r, small));
    box.replaceChildren(image);
  }

  function labelPath(path) {
    return path.map(node => node === "角色 1" ? "角色" : node === "组 1" && current.id !== "nested" ? "财务组" : node).join(" → ");
  }
  function showProof() {
    const row = current[stage];
    const known = `取证截止 ${ms(row.known_ms)}`;
    text("known", known);
    text("origin", current.origin);
    text("case-title", current.title);
    text("change", stage === "early" ? "仅展示首次取证时已经收到的证据。补证才到达的变更不参与本次判断。" : current.change);
    text("graph-stamp", `±${fmt(current.band_ms)} ms · ${stage === "late" ? "补证后" : "首次取证"}`);
    byId("legend").hidden = !row.covered;
    drawGraph();
    text("verdict", verdicts[row.bounds]);
    byId("verdict").className = `verdict ${row.bounds}`;
    text("reason", row.explanation);
    text("witness", !row.covered ? known :
      row.must_path.length ? `稳定路径　${labelPath(row.must_path)}` :
      row.may_path.length ? `上界图　${labelPath(row.may_path)}，各段未必同时成立。` :
      `上界图含 ${row.may_edges} 条边，员工到资产不连通。`);
    const missingDB = row.reason === "database_gap";
    const methods = {
      tenant: row.nearby ? `同租户有 ${row.nearby} 条临近变更，无法排除影响。` :
        row.tenant === "alignment_unknown" ? "未发现临近变更，仍缺少完整且一致的时点证据。" : "同租户没有临近变更，按名义读取时刻还原。",
      path: row.relevant ? `候选路径经过 ${row.relevant} 条临近变更，历史连接也计入。` :
        row.path === "alignment_unknown" ? "没有相关的临近变更，仍缺少足够证据。" :
        row.nearby ? "临近变更无法连到目标资产，窗口已完整覆盖。" : "没有临近变更，按读取时刻的授权图判断。",
      bounds: row.covered ? `必然边 ${row.must_edges} 条，连同可能边共 ${row.may_edges} 条。${iam[row.iam]}。` : row.explanation,
      exact: !row.covered ? "水位不足，无法复核窗口内的时间顺序。" :
        row.slices[0]?.offset_ms == null ? `窗口内无 IAM 变更，${iam[row.exact_iam]}。` :
        `假定变更共用时钟，逐个检查 ${row.slices.length} 个变更时刻，${iam[row.exact_iam]}。`,
    };
    byId("methods").replaceChildren(...Object.keys(titles).map(key => {
      const line = el("div", null, "method");
      line.dataset.method = key;
      line.append(el("h3", titles[key]), el("span", verdicts[row[key]], `verdict ${row[key]}`),
        el("p", missingDB ? "缺少应用回执，不能据此确认数据库读取。" : methods[key]));
      return line;
    }));
    text("lesson", stage === "early" ? "首次取证时只能使用已经到达的证据。切换到补证后，查看同一次读取的修订结果。" : current.lesson);
    byId("cuts").hidden = !row.slices.length;
    const slices = row.slices.map(slice => {
      const at = slice.offset_ms == null ? "全窗" : ms(slice.offset_ms);
      const witness = slice.must_path.length ? `，${labelPath(slice.must_path)}` : "";
      return el("p", `${at}　${iam[slice.iam]}${witness}。`);
    });
    slices.push(el("p", "在每个变更时刻，读取可以发生在同刻变更的任意两步之间，也可以在它们之前或之后。若来源时钟各自偏移，请以授权上下界为准。"));
    byId("slices").replaceChildren(...slices);
    const data = Object.entries(sources).map(([key, title]) => {
      const item = el("div");
      item.append(el("dt", title), el("dd", ms(row.through_ms[key]), row.missing_sources.includes(key) ? "warn" : ""));
      return item;
    });
    const db = el("div");
    db.append(el("dt", "数据库读取"), el("dd", row.db_outcome === "read" ? "审计与回执相符" : "回执不完整", missingDB ? "warn" : ""));
    byId("evidence").replaceChildren(...data, db);
    text("coverage-note", `三类水位都须覆盖 ${ms(current.band_ms)}。目录按数据库时间取值。${row.db_permission === "allowed" ? "权限探针确认角色可读。" : "数据库权限未获确认。"}`);
    text("announcement", `${current.title}，${known}，授权上下界判为${verdicts[row.bounds]}。`);
  }
  function syncHash(hash) {
    if (location.hash !== hash) history.replaceState(null, "", hash);
  }
  function caseHash(id, selected, tolerance) {
    const args = new URLSearchParams();
    if (selected !== "late") args.set("stage", selected);
    if (tolerance !== defaultBand) args.set("ms", tolerance);
    return "#" + id + (args.size ? "?" + args : "");
  }
  function cancelBand() {
    sequence++;
    clearTimeout(pending);
    request?.abort();
  }
  function bandStatus(message = "") {
    byId("band").value = current.band_ms;
    text("band-value", `±${fmt(current.band_ms)} ms`);
    byId("band-tip").classList.toggle("error", Boolean(message));
    text("band-tip", message || (offline ?
      "离线快照固定为 ±150 ms。启动本地回放服务后可调节容差。" :
      "调整后由本地服务复算。时钟窗口含两端，取证截止与原始记录保持不变。"));
  }
  function commit(row, message = "") {
    current = row;
    bandStatus(message);
    syncHash(caseHash(current.id, stage, current.band_ms));
    showProof();
  }
  function setBand(tolerance, delay) {
    cancelBand();
    const ticket = sequence;
    const id = current.id;
    const previous = current;
    if (offline || tolerance === defaultBand) return commit(cases.get(id));
    if (tolerance === current.band_ms) return commit(current);
    byId("band").value = tolerance;
    byId("band-tip").classList.remove("error");
    text("band-tip", `正在复算 ±${fmt(tolerance)} ms，当前结果仍为 ±${fmt(current.band_ms)} ms。`);
    pending = setTimeout(async () => {
      const controller = new AbortController();
      request = controller;
      const timeout = setTimeout(() => controller.abort(), 8000);
      try {
        const response = await fetch("api/bounds", {
          method: "POST", headers: {"Content-Type": "application/json"},
          body: JSON.stringify({id, uncertainty_ms: tolerance}), signal: controller.signal,
        });
        if (!response.ok) throw Error("Replay unavailable");
        const row = await response.json();
        if (ticket !== sequence) return;
        if (row.id !== id || row.band_ms !== tolerance || !["early","late"].every(phase =>
          Array.isArray(row[phase]?.frontier) && Array.isArray(row[phase]?.slices) &&
          Array.isArray(row[phase].must_path) && Array.isArray(row[phase].may_path) &&
          Array.isArray(row[phase].missing_sources) && row[phase].through_ms &&
          Object.keys(titles).every(key => Object.hasOwn(verdicts, row[phase][key]))
        )) throw Error("Unmatched replay");
        commit(row);
      } catch {
        if (ticket === sequence) commit(previous, `复算未完成，保留已核实的 ±${fmt(previous.band_ms)} ms。请检查本地回放服务。`);
      } finally {
        clearTimeout(timeout);
      }
    }, delay);
  }

  function table(target, title, columns, rows, references = 0) {
    const element = el("table");
    element.append(el("caption", title, "sr-only"));
    const head = element.createTHead().insertRow();
    columns.forEach(title => {
      const th = el("th", title);
      th.scope = "col";
      head.append(th);
    });
    const body = element.createTBody();
    rows.forEach((values, i) => {
      const line = body.insertRow();
      if (i >= rows.length - references) line.className = "reference";
      values.forEach((value, j) => {
        const cell = el(j ? "td" : "th", typeof value === "number" ? fmt(value) : value);
        if (!j) cell.scope = "row";
        line.append(cell);
      });
    });
    byId(target).replaceChildren(element);
  }
  function renderSweep() {
    const id = byId("coverage-controls").querySelector("input:checked").value;
    const rows = report.coverage_study.rows.filter(row => row.id === id);
    table("coverage-table", "三种来源中取得确定结论的次数",
      ["最新水位", "租户", "候选路径", "上下界", "共同时钟"],
      rows.map(row => [
        row.level === "conflict" ? "同刻冲突" : ms(row.level),
        ...Object.keys(titles).map(key => `${row[key]} / 3`),
      ]));
    text("sweep-note", id === "native" ?
      "没有临近变更时，两种 V3 方法只要求水位到读取时刻。上下界和共同时钟复核还要覆盖窗口末端。" :
      "出现无关变更后，候选路径也要求覆盖窗口末端。租户范围方法仍会因变更临近而暂缓。");
  }
  function renderResearch() {
    const o = report.oracle, split = o.split_clock;
    text("oracle-head", `${fmt(o.queries)} 个查询中，${fmt(o.determinate)} 个可以确定`);
    text("oracle-lead", `穷举得到 ${fmt(o.allowed)} 个始终有路径、${fmt(o.no_path)} 个始终无路径。其余 ${fmt(o.ambiguous)} 个存在相反的可行结果。四种方法用同样的变更和完整水位。`);
    const key = el("div", null, "bar-key");
    key.append(el("span", "已确定"), el("span", "额外未知"), el("span", "本就有歧义"));
    const bars = o.rows.map(row => {
      const bar = el("div", null, "bar-row");
      const track = el("div", null, "track");
      const decided = el("i"), lost = el("em");
      decided.style.width = `${100*row.decided/o.queries}%`;
      lost.style.width = `${100*row.avoidable_unknown/o.queries}%`;
      track.append(decided, lost);
      bar.append(el("span", row.title), track, el("b", fmt(row.decided)));
      return bar;
    });
    byId("oracle-viz").replaceChildren(key, ...bars);
    table("oracle-table", "按查询统计，共同时间轴下的确定与弃答",
      ["方法", "已确定", "错误确定", "未知合计", "额外未知"],
      o.rows.map(row => [row.title, row.decided, row.wrong, row.unknown, row.avoidable_unknown]));
    const gain = o.rows.find(row=>row.id === "bounds").avoidable_unknown;
    text("split-intro", `共用时钟时，逐个变更时刻复核可多确定 ${gain} 个查询。让成员关系与角色分配分别偏移，同一批查询中仅 ${fmt(split.determinate)} 个仍可确定。原先的先后关系可能反转，不能直接沿用复核结果。`);
    const cards = [[split.wrong_bounds, "上下界错误确定"], [split.wrong_if_shared, "误用共同时钟时的错误确定"]].map(([count, label]) => {
      const card = el("div");
      card.append(el("strong", fmt(count)), el("span", label));
      return card;
    });
    byId("split-summary").replaceChildren(...cards);
    text("oracle-protocol", `员工到组、组到角色、员工直授三条关系各取 10 种历史，角色到资产有 3 种目录状态。独立程序枚举同刻排列及允许插入读取的位置，共 ${fmt(o.worlds)} 个组合。每个查询只计一次，排列数不代表样本量或发生概率。结果仅适用于这组构造图。`);
    renderSweep();
  }

  function publicFilters() {
    for (const [id, values] of [
      ["paths", [[1, "单路"],[2, "双路"]]],
      ["deltas", [0,1,30,300].map(n => [n, `±${n} s`])],
      ["offsets", [["all","全部"],[-1,"−1 s"],[0,"0 s"],[1,"+1 s"]]],
    ]) {
      byId(id).replaceChildren(...values.map(([value, title]) => radio(id, value, title)));
    }
    byId("filters").addEventListener("change", comparePublic);
    byId("filters").addEventListener("submit", e=>e.preventDefault());
    const {source, population, totals, resolved, gaps} = publicData;
    const sum = fn => totals.reduce((total, row) => total + fn(row), 0);
    text("population-head", `${fmt(population.in_scope)} 条角色或组关系中，仅 ${fmt(population.repeated)} 条有重复记录`);
    text("population-intro", `从 ${fmt(source.rows)} 行公开记录中，找到 ${population.repeat_subjects} 个有重复关系的主体。取首次记录所在秒之后的 ${population.anchors} 次变更作为锚点，模拟读取。数据没有对应的真实读取结果或攻击标签。`);
    const cards = [
      [sum(r => r.candidates), "构造的回放条件"],
      [sum(r => r.left), "因初始状态不足排除"],
      [sum(r => r.eligible), "可比较条件"],
      [resolved.queries, "共同时钟额外确定"],
    ].map(([count, label]) => {
      const metric = el("div");
      metric.append(el("strong",fmt(count)),el("span",label));
      return metric;
    });
    byId("population").replaceChildren(...cards);
    text("concentration", `新增的 ${resolved.queries} 次确定全部来自 ${resolved.subjects} 个主体、同 ${resolved.pairs} 对关系的 ${resolved.anchors} 个锚点。重复使用变更使条件高度相关，日志也无法证明各来源共用时钟。`);
    text("public-overall", `在 ${fmt(sum(r=>r.eligible))} 个可比较条件下，以共同时钟穷举为参照，末次记录有 ${fmt(sum(r=>r.point.unsafe))} 次过度确定，其中 ${sum(r=>r.point.opposite)} 次方向相反。窗口检查法额外保留 ${fmt(sum(r=>r.guard.abstained))} 次未知。按独立时钟穷举检查，授权上下界与参照有 ${sum(r=>r.independent_mismatches)} 处差异。`);
    const gapsFound = [gaps.no_initial_state, gaps.no_permits_watermark, gaps.untrusted_catalog, gaps.short_by_1ms];
    const allUnknown = gapsFound.every(n => n === gaps.eligible);
    text("gap-controls", `再分别移除可信初态、目录水位、目录信任，或将水位缩短 1 ms。${allUnknown ? "四组对照中，每组全部 " + fmt(gaps.eligible) + " 个条件都保留未知。" : "四组未知次数依次为 " + gapsFound.map(fmt).join("、") + "。"}`);
    byId("source").replaceChildren(
      link(source.dataset, source.url), " · ", source.authors, " · ", link(source.license, source.license_url),
      "。本页从原记录中提取关系变化，另行构造查询、许可和覆盖条件，展示脱敏汇总。",
    );
  }
  function comparePublic() {
    const form = byId("filters").elements;
    const fixed = byId("fixed").checked;
    if (fixed) form.offsets.value = "all";
    for (const control of form.offsets) control.disabled = fixed;
    const paths = Number(form.paths.value), delta = Number(form.deltas.value);
    const offset = form.offsets.value;
    const pool = fixed ? publicData.common_support : offset === "all" ? publicData.totals : publicData.cells;
    const row = pool.find(r => r.paths === paths && r.delta_s === delta && (offset === "all" || r.offset_s === Number(offset)));
    text("fixed-note", fixed ?
      "固定为 ±300 s 仍可比较的同一批条件，合并三个读取位置。该分母按最大窗口事后选定。" :
      "各档容差独立检查初始状态。放大窗口会排除更多条件，跨档比较时可固定样本。");
    byId("cohort").replaceChildren(
      el("b", `${fmt(row.eligible)} / ${fmt(row.candidates)} 个条件可比较`),
      el("p", `初态不足 ${fmt(row.left)} · 右端缺失 ${fmt(row.right)} · 涉及 ${row.subjects} 个主体、${row.anchors} 个锚点、${row.unique_queries} 个不同查询 · 单一主体最多贡献 ${row.max_per_subject} 次`, "note"),
    );
    const names = {point: "末次记录", guard: "窗口检查法", bounds: "授权上下界", exact: "共时钟复核", shared: "共时钟参考", independent: "独立参考"};
    table("public-table", "筛选条件下的 IAM 可达性与穷举参考",
      ["方法", "有路径", "无路径", "未知", "过度确定", "额外未知"],
      Object.entries(names).map(([key, name])=>{
        const v = row[key];
        return [name,v.allowed,v.no_path,v.unknown,v.unsafe ?? "—",v.abstained ?? "—"];
      }), 2);
    text("cell-lesson", row.resolved.queries ?
      `本组复核比上下界多确定 ${row.resolved.queries} 次，集中于 ${row.resolved.subjects} 个主体、${row.resolved.anchors} 个锚点。这个差异依赖共同时间轴的假设。` :
      "此条件下，共同时钟复核没有比授权上下界多确定查询。");
    const args = new URLSearchParams();
    if (paths !== 2) args.set("paths", paths);
    if (delta !== 30) args.set("delta", delta);
    if (fixed) args.set("fixed", "1");
    if (offset !== "all") args.set("offset", offset);
    syncHash("#public" + (args.size ? "?" + args : ""));
  }
  function showPublic(args) {
    const form = byId("filters").elements;
    form.paths.value = args.get("paths") === "1" ? "1" : "2";
    form.deltas.value = ["0","1","30","300"].includes(args.get("delta")) ? args.get("delta") : "30";
    form.offsets.value = ["-1","0","1"].includes(args.get("offset")) ? args.get("offset") : "all";
    byId("fixed").checked = args.get("fixed") === "1";
    comparePublic();
  }
  function navigate() {
    cancelBand();
    const [name, tokens] = location.hash.slice(1).split("?");

    const args = new URLSearchParams(tokens);
    const previous = mode;
    mode = ["research","public"].includes(name) ? name : "case";
    text("intro", intro[mode]);
    byId("load-error").hidden = true;
    for (const anchor of document.querySelectorAll("[data-view]")) {
      const active = anchor.dataset.view === mode;
      if (active) anchor.setAttribute("aria-current","page");
      else anchor.removeAttribute("aria-current");
      byId(anchor.dataset.view + "-view").hidden = !active;
    }
    if (mode === "public") {
      if (publicData) showPublic(args);
      else {
        byId("public-view").hidden = true;
        byId("load-error").hidden = false;
        text("load-error", "公开数据汇总尚未载入，请检查 iam-replay-data.js。");
      }
    } else if (mode === "research") {
      renderResearch();
    } else {
      const id = cases.has(name) ? name : "alternate";
      current = cases.get(id);
      stage = args.get("stage") === "early" ? "early" : "late";
      byId("cases").querySelector(`input[value="${id}"]`).checked = true;
      byId("case-select").value = id;
      byId("stages").querySelector(`input[value="${stage}"]`).checked = true;
      const requested = args.get("ms");
      const tolerance = requested && /^(?:[0-9]{1,3}|1000)$/.test(requested) ? Number(requested) : defaultBand;
      byId("cuts").open = false;
      bandStatus();
      showProof();
      if (!offline && tolerance !== defaultBand) setBand(tolerance, 0);
      else syncHash(caseHash(id, stage, defaultBand));
    }
    if (previous !== mode) window.scrollTo(0,0);
  }
  for (const node of document.querySelectorAll("[data-doc]")) {
    const path = "project-docs/" + node.dataset.doc + ".md";
    node.append(offline ? link("查看复算说明", "../" + path) : el("code", path));
  }
  document.querySelector(".skip").addEventListener("click", event => {
    event.preventDefault();
    byId("content").focus();
  });
  setupCases();
  if (publicData) publicFilters();
  byId("coverage-controls").addEventListener("change", renderSweep);
  window.addEventListener("hashchange", navigate);
  new ResizeObserver(drawGraph).observe(byId("graph"));
  navigate();
})();
