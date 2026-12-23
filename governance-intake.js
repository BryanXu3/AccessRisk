/* Replay a local synthetic report against the bundled policy and catalog. */
(() => {
  "use strict";

  const MAX_BYTES = 1024 * 1024;
  const messages = {
    size: "请选择一个非空且小于 1 MiB 的 JSON 文件。",
    parse: "无法读取报告。请检查 UTF-8 编码、JSON 格式、重复键和数值写法。",
    version: "报告版本、日期、字段目录或审批规则与本页不一致。请用本页同版脚本从四张表重新生成 access-review/4 报告。",
    shape: "字段、代码或数据类型不符合模拟报告格式。请导入脚本生成的完整 JSON。",
    totals: "报告总数、分项或人员记录不一致。请从原始四张表重新生成。",
    evidence: "来源、操作记录或观察期不一致。请核对授权时段和日志覆盖。",
    review: "权限明细、决定或建议方案与本页规则不符。请核对原表并重新生成。",
    wording: "报告里的决定说明与本页版本不一致。请用与页面同一版本的脚本从四张表重新生成，再导入。"
  };
  class Invalid extends Error {}
  function check(ok, type = "shape") {
    if (!ok) throw new Invalid(type);
  }
  const record = value => value !== null && typeof value === "object" && !Array.isArray(value);
  const same = (a, b) => {
    if (a === b) return true;
    if (Array.isArray(a)) return Array.isArray(b) && a.length === b.length && a.every((v,i) => same(v,b[i]));
    return record(a) && record(b) && Object.keys(a).length === Object.keys(b).length &&
      Object.keys(a).every(k => Object.hasOwn(b,k) && same(a[k],b[k]));
  };
  const shape = (obj, keys) => check(record(obj) && same(Object.keys(obj).sort(),keys.split(" ").sort()));
  const known = (dict,k) => typeof k === "string" && Object.hasOwn(dict,k);
  const integer = (n,lo,hi) => Number.isSafeInteger(n) && !Object.is(n,-0) && n >= lo && n <= hi;
  const list = (a,n) => Array.isArray(a) && a.length <= n;
  const unique = (a,fn = x => x) => a.every((v,i) => !i || fn(a[i-1]) < fn(v));
  const pick = (o,keys) => Object.fromEntries(keys.split(" ").map(k => [k,o[k]]));
  const count = (a,fn) => a.filter(fn).length;
  const date = (stamp,days) => new Date(Date.parse(stamp) + days * 86400000).toISOString().slice(0,10);

  // JSON.parse silently keeps the last duplicate key. Scan string boundaries first,
  // also rejecting escaped aliases, excessive nesting and non-integer number tokens.
  function parse(bytes) {
    check(bytes.byteLength > 0 && bytes.byteLength < MAX_BYTES, "size");
    try {
      const raw = new TextDecoder("utf-8", {fatal:true}).decode(bytes);
      const stack = [];
      for (let i = 0; i < raw.length; i++) {
        const ch = raw[i];
        if (ch === "{" || ch === "[") {
          check(stack.length < 16, "parse");
          stack.push(ch === "{" ? new Set() : null);
        } else if (ch === "}" || ch === "]") {
          stack.pop();
        } else if (ch === '"') {
          const start = i;
          while (++i < raw.length && raw[i] !== '"') if (raw[i] === "\\") i++;
          let next = i + 1;
          while (next < raw.length && /\s/.test(raw[next])) next++;
          if (raw[next] === ":") {
            const key = JSON.parse(raw.slice(start,i+1));
            const seen = stack.at(-1);
            check(seen && !seen.has(key), "parse");
            seen.add(key);
          }
        } else if (ch === "-" || /\d/.test(ch)) {
          const start = i;
          while (i+1 < raw.length && /[.0-9Ee+-]/.test(raw[i+1])) i++;
          check(/^(0|-?[1-9]\d*)$/.test(raw.slice(start,i+1)), "parse");
        }
      }
      return JSON.parse(raw);
    } catch {
      throw new Invalid("parse");
    }
  }

  // Trusted catalog vocabulary. Do not substitute the actual output fields of an action
  // for the duty owner's approved field list.
  const APPROVED = {
    order_lookup: "order_masked:order_id region phone state case_status service",
    phone_plain: "customer:customer_id phone",
    order_export: "order_export_file:order_id region phone amount_minor",
    order_summary: "order_summary_board:region order_count gross_minor",
    cash_reconcile: "reconciliation:order_id region due_minor paid_minor delta_minor account_tail",
    pay_submit: "payment:order_id bank_account paid_minor",
    pay_approve: "payment:payment_id bank_account paid_minor stage",
    contact_masked: "customer_masked:customer_id region phone tier",
    contact_export: "customer_export_file:customer_id region phone email",
    audit_view: "audit_event:actor_key action_code time_bucket outcome",
  };
  const DECISIONS = {
    stage: ["建议分期开通", "warn", "现有来源能覆盖部分区域或时段。按各自的缺口分开申请，到生效时重新核对岗位与授权。"],
    handover: ["交接时不可兼任", "stop", "先加后撤会让同一人短暂兼任互斥职责。安排独立人员接手，核实旧权限失效后再补新角色。"],
    prior_gap: ["原有任务缺口", "warn", "撤后没有新增或提前的必需权限缺口。请单独补齐原有任务缺口，再核实选中来源的必要性。"],
    mixed_gap: ["保留必要路径并补查原缺口", "warn", "原有授权未覆盖完整任务，试撤还会缩短部分必需权限的可用期。先保留必要来源，核对先前缺口与替代方案。"],
    substitute: ["换角色后再审", "warn", "保留申请再补足必需权限会让同一人兼任付款发起与复核。退回原单，按任务改选角色，不能在原申请上叠加。"],
    check_term: ["核对任务结束后的授权", "warn", "任务期内已有路径覆盖，部分相同权限会延续到任务结束后。先核对其他工单、例外和独立批准期限，再决定保留哪条来源。"],
    departed: ["核查离职残留", "stop", "停止新授权。由人事确认离职生效时间，逐系统核销残留，复查组与会话。"],
    unknown: ["补齐数据证据", "stop", "有字段尚未定级或保护措施未通过核验。由数据负责人确认实际投影后重算。"],
    protection: ["字段保护条件已变化", "stop", "功能或字段的来源、处理方式或保护等级偏离了已确认的要求。先核实实际输出并修复或重审政策，再复算授权。"],
    sod: ["职责冲突", "stop", "同一地区的付款发起与复核不能由一人兼任。先安排独立复核人，再评估任务。"],
    existing: ["先处理存量超配", "stop", "现有授权已超出当前职责。先核对旧组和原岗位，再审新增部分。"],
    no_fit: ["需要拆分角色", "stop", "当前目录没有合规组合能完成任务。请系统负责人拆分功能或提供受控的单次操作。"],
    narrow: ["建议缩小申请", "warn", "可用更小的授权满足工作。退回原申请，按下方范围与到期日重新提交。"],
    realign: ["申请范围与任务不符", "warn", "申请范围越界或期限过长，且部分必需权限缺失或会提前到期。请退回原申请，按任务重选角色、区域和期限，不要直接叠加权限。"],
    missing: ["申请未覆盖任务", "warn", "部分必需的操作、字段、区域或有效期有缺口。补足后重审。"],
    covered: ["现有权限已足够", "ok", "现有路径覆盖整个任务期。记录已有来源，暂不增加其他权限。"],
    excess: ["拒绝扩大权限", "stop", "现有授权已能完成整个任务。拒绝附带的越界权限或超期申请，保留必要的原有路径。"],
    sensitive: ["需独立加审", "warn", "范围符合当前任务，但涉及高敏原文或下载。主管与数据负责人须分别确认用途和期限。"],
    ready: ["可提交复核", "ok", "在已登记的角色中未发现更小的可行授权。仍需按审批链独立复核。"],
    renew: ["建议到期衔接", "warn", "当前可用，任务结束前将出现空档。按建议生效日衔接，避免重复开放。"],
    redundant: ["可合并重复路径", "ok", "移除所选来源后，其他路径仍覆盖任务。确认路径有效期与组影响后再处理。"],
    move: ["核对旧岗权限", "stop", "调岗后仍有权限超出新职责。先确认人事变更单，逐项复查部门、岗位和区域并保留新岗必需项。"],
    partial: ["仍有超配路径", "stop", "仅处理选中来源不能消除越界能力。检查剩余的组、角色和区域。"],
    investigate: ["先核对操作时的职责", "stop", "近期操作超出当前职责范围。请按当时的岗位、工单与例外批准核对，保留审计记录。"],
    logs: ["需要补采日志", "warn", "观察窗缺失，不能按闲置判定。可以独立审查超配，补齐证据后再决定。"],
    replace: ["先替换再收窄", "warn", "当前角色同时带有必需和多余权限。先验证更小的替代方案，再复核旧路径。"],
    remove: ["可提请移除超配", "warn", "模拟移除后仍满足工作。核对其他依赖和审批记录，再执行变更并复查。"],
    seasonal: ["保留周期性复核", "ok", "排班与业务周期支持低频使用。核实下次值守时间和替补人，到期前再复查。"],
    dormant: ["提请闲置复核", "warn", "观察窗内未见成功使用，但岗位仍需要。主管应确认改为临时申请还是继续保留。"],
    optional: ["可精简非必需权限", "ok", "选定来源含政策允许但本次任务不要求的权限，移除后没有缺口。请主管确认是否另有用途。"],
    keep: ["保留必要能力", "ok", "直接撤掉当前来源会影响业务。先确认任务或替代路径，不能只看上次登录日期。"],
    limit: ["转人工分析", "warn", "输入超过精确求解范围，不输出最优结论。"],
  };
  const union = (...sets) => new Set(sets.flatMap(s => [...s]));
  const minus = (a,b) => new Set([...a].filter(k => !b.has(k)));
  const common = (a,b) => new Set([...a].filter(k => b.has(k)));
  const subset = (a,b) => [...a].every(k => b.has(k));
  const areas = (person,scope) => scope === "all" ? ["east","south","west","north"] :
    [scope === "home" ? person.region : scope];
  function selectedAreas(c) {
    if(c.mode==="request")return areas(c,c.scope);
    const selected=new Set(c.grants.filter(g=>g.active&&c.remove.includes(g.id)).flatMap(g=>areas(c,g.scope)));
    return areas(c,"all").filter(k=>selected.has(k));
  }

  // Each permission is an action, a qualified field, and an area. Delimiter sorts
  // before identifiers so the order matches Python tuple order even for prefixes.
  function permissions(company, codes, regions, approved = false) {
    const result = new Set();
    for (const code of codes) {
      let fields = company.actions[code].fields;
      if (approved) {
        const [asset,names] = APPROVED[code].split(":");
        fields = names.split(" ").map(name => asset + "." + name);
      }
      for (const field of fields) for (const region of regions) result.add([code,field,region].join("\x1f"));
    }
    return result;
  }
  function groupFields(set) {
    const grouped = new Map();
    for (const atom of [...set].sort()) {
      const [action,field,region] = atom.split("\x1f");
      const key = action + "/" + region;
      if (!grouped.has(key)) grouped.set(key,{action,region,fields:[]});
      grouped.get(key).fields.push(field);
    }
    return [...grouped.values()];
  }
  function conflicts(rights) {
    const list = new Set(groupFields(rights).map(r => r.region + "/" + r.action));
    return ["east","north","south","west"]
      .filter(k => list.has(k+"/pay_submit") && list.has(k+"/pay_approve"))
      .map(k => ["pay_submit","pay_approve",k]);
  }

  // The fixed catalog is small. Enumerate only roles that add a required
  // permission and keep every role essential to the proposed combination.
  function plans(ctx) {
    const {company,c,duty,remaining,grants,required,allowed,carry,retained,blocked} = ctx;
    if (blocked) return {status:"blocked", plans:[]};
    if (!subset(retained,allowed)) return {status:"existing_violation",plans:[]};
    const need = minus(required,carry);
    const gaps = new Set([...need].map(atom => atom.split("\x1f")[2]));
    const scope = duty.nationwide ? (gaps.size === 1 ? [...gaps][0] : "all") : "home";
    const zones = areas(c,scope);
    const options = new Map();
    for (const k of Object.keys(company.roles).sort()) {
      const role = company.roles[k];
      if (!role.complete || role.effective.some(a => company.protection[a].length)) continue;
      const atoms = permissions(company,role.effective,zones);
      if (subset(atoms,allowed) && common(atoms,need).size) options.set(k,atoms);
    }
    const keys = [...options.keys()];
    check(keys.length <= 18, "version");
    const answers = [];
    const merged = names => union(...names.map(name => options.get(name)));
    function explore(start, selected, added) {
      if (conflicts(union(retained,added)).length) return;
      if (subset(need,added)) {
        if (selected.some(k => subset(need,merged(selected.filter(r => r !== k))))) return;
        const starts = selected.map(k => Math.min(...[...common(need,options.get(k))].map(atom =>
          Math.max(0,...remaining.filter(g => grants.get(g.id).has(atom)).map(g => g.end)))));
        const offset = starts.length ? Math.min(...starts) : 0;
        answers.push({
          roles:selected, extra:minus(union(carry,added),required).size, scope, areas:zones,
          days:duty.days - offset, start:date(company.as_of,offset), until:date(company.as_of,duty.days),
          starts:Object.fromEntries(selected.map((r,i) => [r,date(company.as_of,starts[i])]))
        });
        return;
      }
      for (let i = start; i < keys.length; i++) {
        const k = keys[i], next = options.get(k);
        if (subset(common(next,need),added)) continue;
        explore(i+1,[...selected,k],union(added,next));
      }
    }
    explore(0,[],new Set());
    const order = (a,b) => a.extra - b.extra || a.roles.length - b.roles.length ||
      (a.roles.join("/") < b.roles.join("/") ? -1 : 1);
    return {status:answers.length ? "optimal" : "infeasible", plans:answers.sort(order).slice(0,3)};
  }

  // Independently replay each day. A source ending today cannot cover today.
  // Compare the retained paths with the separate case where a withdrawal was delayed.
  function schedule(plan,company,horizon,required,allowed,current,remaining,grants) {
    if (!plan?.roles.length) return null;
    const lines = [], periods = [], overlap = new Map(), starts = new Set();
    const offers = plan.roles.flatMap(role => plan.areas.map(region => ({
      role, region, rights:permissions(company,company.roles[role].effective,[region])
    })));
    const immediate = offers.reduce((n,o) => n + o.rights.size * horizon,0);
    const heldBy = (sources,t) => union(...sources.filter(g => t < g.end).map(g => grants.get(g.id)));
    const added = new Set();
    for (let t = 0; t < horizon; t++) {
      const old = heldBy(remaining,t);
      const gap = minus(required,old);
      for (const offer of offers) {
        if (offer.offset !== undefined || !common(offer.rights,gap).size) continue;
        offer.offset = t;
        for (const atom of offer.rights) added.add(atom);
      }
      const after = union(old,added);
      check(subset(required,after) && subset(after,allowed) && !conflicts(after).length,"review");
      if (current.length > remaining.length) {
        for (const pair of conflicts(union(heldBy(current,t),added))) overlap.set(pair.join("/"),pair);
      }
      const stats = {held:common(required,old).size, supplement:common(gap,added).size,
        optional:minus(after,required).size, duplicate:common(old,added).size};
      const prior = periods.at(-1);
      if (prior && Object.keys(stats).every(k => prior[k] === stats[k])) prior.end++;
      else periods.push({start:t,end:t+1,...stats});
    }
    for (const {role,region,rights,offset} of offers) {
      if (offset === undefined) continue;
      starts.add(offset);
      lines.push({role,region,offset,days:horizon-offset,count:rights.size});
    }
    const staged = lines.reduce((n,line) => n + line.count * line.days,0);
    const split = starts.size > 1 || lines.length < offers.length;
    return {horizon,lines,immediate,staged,split,periods,
      overlap:[...overlap.keys()].sort().map(key => overlap.get(key))};
  }

  function removalFacts(c,horizon,required,grants) {
    if (c.mode === "request") return null;
    const grouped = new Map();
    let prior_missing = 0, shortened = 0;
    for (const right of required) {
      const covering = c.grants.filter(g => g.active && grants.get(g.id).has(right));
      const days = sources => Math.min(horizon,Math.max(0,...sources.map(g => g.end)));
      const before = days(covering);
      const after = days(covering.filter(g => !c.remove.includes(g.id)));
      if (before < horizon) prior_missing++;
      if (after >= before) continue;
      shortened++;
      const [action,field,region] = right.split("\x1f");
      const key = [action,region,before,after].join("/");
      if (!grouped.has(key)) grouped.set(key,{action,region,before,after,fields:[]});
      grouped.get(key).fields.push(field);
    }
    const cmp = (a,b) => a < b ? -1 : a > b ? 1 : 0;
    const intervals = [...grouped.values()].sort((a,b) => cmp(a.action,b.action) ||
      cmp(a.region,b.region) || a.before-b.before || a.after-b.after);
    for (const interval of intervals) interval.fields.sort();
    const all_idle = shortened > 0 && intervals.every(i => c.activity.some(a =>
      a.action === i.action && a.region === i.region && a.usage === "dormant"));
    return {prior_missing,shortened,all_idle,intervals};
  }

  // Every current path starts by today. After the task, overlapping paths for
  // the same action, field and area cover one interval ending at the latest expiry.
  function termSummary(sources,grants,selected,horizon) {
    const paths = [], longest = new Map();
    for (const g of sources) {
      const extra_days = g.end - horizon;
      if (extra_days <= 0) continue;
      const rights = common(grants.get(g.id),selected);
      if (!rights.size) continue;
      paths.push({grant:g.id,items:rights.size,extra_days});
      for (const right of rights) longest.set(right,Math.max(longest.get(right) || 0,extra_days));
    }
    const days = [...longest.values()];
    return {items:days.length,item_days:days.reduce((n,d) => n+d,0),extra_days:Math.max(0,...days),paths};
  }

  function expectedCode(c, f, n, plan, redundant, protectedField, duty) {
    if (c.status === "left") return "departed";
    if (f.unknown.length) return "unknown";
    if (protectedField) return "protection";
    if (f.conflicts.length || f.goal_conflict.length) return "sod";
    if (c.mode === "request") {
      if (n.outside_before) return "existing";
      if (!plan) return "no_fit";
      if (!plan.roles.length) {
        if (n.outside_after || f.too_long) return "excess";
        return f.term.retained.items ? "check_term" : "covered";
      }
      if (n.outside_after || f.too_long) return n.missing ? "realign" : "narrow";
      if (n.missing) return f.fill_conflict.length ? "substitute" : "missing";
      if (f.dominated || redundant) return "narrow";
      if (f.schedule?.split) return "stage";
      if (plan.days < duty.days && !n.added) return "renew";
      return f.sensitive ? "sensitive" : "ready";
    }
    if (c.status === "moved" && n.outside_before) return "move";
    if (n.outside_after) return "partial";
    if (f.recent_extra) return "investigate";
    if (f.schedule?.overlap.length) return "handover";
    if (n.missing && !f.removal.shortened) return "prior_gap";
    if (f.removal.prior_missing && f.removal.shortened && !n.outside_before) return "mixed_gap";
    if (f.incomplete) return "logs";
    if (n.outside_before) return !n.missing ? "remove" : plan ? "replace" : "no_fit";
    if (!n.missing) {
      if (n.lost) return "optional";
      return f.term.retained.items ? "check_term" : "redundant";
    }
    if (duty.exception) return "seasonal";
    return f.removal.all_idle ? "dormant" : "keep";
  }

  function checkReview(c,company) {
    const {actions,roles} = company;
    const duty = company.duties[c.duty];
    const zones = areas(c,duty.nationwide ? "all" : "home");
    const required = permissions(company,duty.needs,zones,true);
    const allowed = union(required,permissions(company,duty.optional,zones,true));
    const current = c.grants.filter(g => g.active);
    const remaining = current.filter(g => !c.remove.includes(g.id));
    const grants = new Map(current.map(g => [g.id,permissions(company,roles[g.role].effective,areas(c,g.scope))]));
    const merged = list => union(...list.map(g => grants.get(g.id)));
    const candidate = ids => permissions(company,ids.flatMap(k => roles[k].effective),areas(c,c.scope));
    const before = merged(current), retained = merged(remaining);
    const carry = merged(remaining.filter(g => g.end >= duty.days));
    const requested = candidate(c.roles);
    const selected = c.mode === "request" ? requested : union(...c.remove.map(k => grants.get(k)));
    const after = union(retained,requested), added = minus(requested,before);
    const through = c.days < duty.days ? carry : union(carry,requested);
    const groups = {
      required, allowed, before, after, requested, selected, added,
      outside_before:minus(before,allowed), outside_after:minus(after,allowed),
      outside_added:minus(added,allowed), lost:minus(before,after), residual:common(selected,retained),
      missing:minus(required,through), missing_now:minus(required,after),
      expiring:minus(common(required,after),through), optional:common(after,minus(allowed,required))
    };
    const counts = Object.fromEntries(Object.entries(groups).map(([k,set]) => [k,set.size]));
    check(same(counts,c.counts), "totals");
    check(same(Object.fromEntries(Object.entries(groups).map(([k,set]) => [k,groupFields(set)])),c.sets), "review");

    const affected = new Set([...current.map(g => g.role),...c.roles].flatMap(k => roles[k].effective));
    const protectedField = [...affected].some(k => company.protection[k].length);
    const relevant = c.activity.filter(a => c.sets.selected.some(s => s.action === a.action && s.region === a.region));
    const initial = conflicts(union(before,requested)), goal = conflicts(union(retained,required));
    const knownPairs = new Set([...initial,...goal].map(pair => pair.join("/")));
    const facts = {
      removal:removalFacts(c,duty.days,required,grants),
      conflicts:initial, goal_conflict:goal,
      fill_conflict:c.mode === "request" ? conflicts(union(before,requested,required))
        .filter(pair => !knownPairs.has(pair.join("/"))) : [],
      term:{before:termSummary(current,grants,selected,duty.days),
        retained:termSummary(remaining,grants,selected,duty.days)},
      unknown:[...affected].filter(k => !actions[k].complete || !actions[k].fields.length).sort(),
      incomplete:relevant.some(a => a.usage === "incomplete"),
      dormant:relevant.some(a => a.usage === "dormant"),
      recent_extra:relevant.some(a => a.usage === "used" && c.sets.outside_before.some(s =>
        s.action === a.action && s.region === a.region)),
      too_long:c.days > duty.days,
      sensitive:c.sets.selected.some(s => actions[s.action].level >= 4 || actions[s.action].external)
    };
    const blocked = c.status === "left" || protectedField || facts.unknown.length ||
      facts.conflicts.length || facts.goal_conflict.length;
    const solution = plans({company,c,duty,remaining,grants,required,allowed,carry,retained,blocked});
    const plan = solution.plans[0], extra = minus(through,required).size;
    const planned = plan ? permissions(company,plan.roles.flatMap(k => roles[k].effective),plan.areas) : null;
    facts.dominated = Boolean(c.mode === "request" && plan && !counts.missing &&
      (extra > plan.extra || (extra === plan.extra && (c.roles.length > plan.roles.length ||
       (c.roles.length === plan.roles.length && requested.size > planned.size)))));
    facts.schedule = schedule(plan,company,duty.days,required,allowed,current,remaining,grants);
    check(same(c.facts,{...facts,solution}), "review");
    const redundant = c.roles.some(k => subset(candidate([k]),union(carry,candidate(c.roles.filter(r => r!==k)))));
    const code = expectedCode(c,facts,counts,plan,redundant,protectedField,duty);
    const [title,tone,detail] = DECISIONS[code];
    check(c.decision?.code===code && c.decision?.tone===tone, "review");
    check(same(c.decision,{code,title,tone,detail}), "wording");
  }

  const code = (value,letter,width=3) => typeof value === "string" && value[0] === letter &&
    value.length === width+1 && /^\d+$/.test(value.slice(1)) && Number(value.slice(1)) > 0;
  const scopeOK = (x,company) => x === "home" || x === "all" || known(company.regions,x);
  const identity = "subject department job region duty status grants activity unlinked";

  function checkSelection(c,company) {
    shape(c,"id mode roles scope days remove decision counts sets facts selected_areas " + identity);
    check(code(c.id,"R") && code(c.subject,"P") && code(c.department,"D",2) && code(c.job,"J",2));
    check(["active","moved","left"].includes(c.status) && known(company.duties,c.duty) &&
      (c.duty === "ended") === (c.status === "left") && known(company.regions,c.region));
    check(list(c.grants,16) && integer(c.unlinked,0,2048));
    for (const g of c.grants) {
      shape(g,"id via role scope start end active");
      check(code(g.id,"G") && ["direct","group"].includes(g.via) && known(company.roles,g.role) &&
        scopeOK(g.scope,company) && integer(g.start,-3650,0) && integer(g.end,g.start+1,365) &&
        g.active === (g.end > 0), "evidence");
    }
    check(unique(c.grants,g => g.id) && scopeOK(c.scope,company));
    check(list(c.roles,4) && c.roles.every(k => known(company.roles,k)) && unique(c.roles));
    check(list(c.remove,4) && c.remove.every(id => c.grants.some(g => g.active && g.id === id)) && unique(c.remove));
    check(c.mode === "request" ? c.roles.length && !c.remove.length && integer(c.days,1,365) :
      c.mode === "inventory" && !c.roles.length && c.remove.length && c.days === 0 && c.scope === "home");
    check(same(c.selected_areas,selectedAreas(c)), "review");
  }

  function checkEvidence(c,company,seen) {
    const history = new Map(), bySystem = new Map();
    seen.grants += c.grants.length;
    seen.active += count(c.grants,g => g.active);
    seen.unlinked += c.unlinked;
    for (const g of c.grants) {
      for (const a of company.roles[g.role].effective) for (const zone of areas(c,g.scope)) {
        const k = a + "/" + zone;
        if (!history.has(k)) history.set(k,[]);
        history.get(k).push(g);
      }
    }
    const keys = [...history.keys()].filter(k => history.get(k).some(g => g.active)).sort();
    check(Array.isArray(c.activity) && c.activity.length === keys.length, "evidence");
    c.activity.forEach((r,i) => {
      shape(r,"action region usage last_success_days last_login_days coverage_days threshold denied sources");
      const [action,region] = keys[i].split("/");
      check(action === r.action && region === r.region,"evidence");
      const grants = history.get(keys[i]);
      check(same(r.sources,grants.filter(g => g.active).map(g => g.id)), "evidence");
      // Join adjacent intervals backwards; a gap excludes older activity.
      let start = 0;
      for (const g of grants.sort((a,b) => b.end - a.end)) {
        if (g.end < start) break;
        start = Math.min(start,g.start);
      }
      const {last_success_days:last, last_login_days:login, coverage_days:covered, threshold} = r;
      const available = Math.min(covered,1-start);
      const annual = c.duty === "close" && region === c.region &&
        (action === "cash_reconcile" || action === "pay_approve");
      check(integer(covered,0,400) && threshold === (annual ? company.duties[c.duty].cycle : 90) &&
        (login === null || integer(login,0,399)) && (last === null || integer(last,0,available-1)) &&
        integer(r.denied,0,available), "evidence");
      const usage = last !== null && last < threshold ? "used" : covered < threshold ? "incomplete" :
        -start < threshold ? "new" : "dormant";
      check(usage === r.usage,"evidence");
      const system = company.actions[action].system;
      if (bySystem.has(system)) check(same(bySystem.get(system),[covered,login]), "evidence");
      else {
        bySystem.set(system,[covered,login]);
        seen.coverage += Number(covered > 0);
        seen.login += Number(login !== null);
        seen.noLogin += Number(login === null);
      }
      seen.denied += r.denied;
      if (last !== null) {
        seen.success++;
        seen.maxSuccess += available - last;
      }
    });
  }

  function validate(report,gov) {
    const company = gov.company;
    check(record(report) && report.schema === "access-review/4","version");
    shape(report,"schema synthetic read_only as_of input_sha256 catalog_sha256 policy_revision totals decisions cases");
    check(report.synthetic === true && report.read_only === true &&
      report.as_of === company.as_of && report.catalog_sha256 === company.catalog_sha256 &&
      report.policy_revision === company.policy_revision,"version");
    check(typeof report.input_sha256 === "string" && /^[a-f0-9]{64}$/.test(report.input_sha256));
    const {totals:t,cases} = report;
    shape(t,"people grants active_grants coverage login success denied unlinked cases request inventory");
    check(list(cases,32) && cases.length && t.cases === cases.length && integer(t.people,1,64) &&
      Object.values(t).every(n => integer(n,0,2048)), "totals");
    const people = new Map(), decisions = new Map();
    const seen = {grants:0,active:0,coverage:0,login:0,noLogin:0,denied:0,success:0,maxSuccess:0,unlinked:0};
    for (const c of cases) {
      checkSelection(c,company);
      const person = pick(c,identity);
      if (people.has(c.subject)) check(same(people.get(c.subject),person), "totals");
      else {
        people.set(c.subject,person);
        checkEvidence(c,company,seen);
      }
      checkReview(c,company);
      decisions.set(c.decision.code,(decisions.get(c.decision.code)||0)+1);
    }
    check(unique(cases,c => c.id) && same(report.decisions,Object.fromEntries(decisions)) &&
      t.request === count(cases,c => c.mode === "request") && t.inventory === cases.length-t.request, "totals");
    // People without a case are absent from the detail. Totals include them.
    const missing = t.people - people.size, capacity = t.people * gov.catalog.systems.length;
    check(missing >= 0 && integer(t.grants,seen.grants,Math.min(512,seen.grants+16*missing)) &&
      integer(t.active_grants,seen.active,seen.active+t.grants-seen.grants), "totals");
    const records = t.success+t.denied;
    check(t.login <= capacity-seen.noLogin && t.login >= seen.login && t.coverage <= capacity &&
      t.coverage >= seen.coverage && t.coverage+t.login+records <= 2048 &&
      (!records || t.coverage > 0) && (!t.success || t.grants > 0), "totals");
    check(t.success >= seen.success && t.denied >= seen.denied && t.unlinked >= seen.unlinked &&
      t.unlinked + seen.success + seen.denied <= records, "totals");
    if (!missing) {
      const linkedSuccess = records - t.unlinked - seen.denied;
      check(t.unlinked === seen.unlinked && integer(linkedSuccess,seen.success,seen.maxSuccess) &&
        linkedSuccess <= t.success,"totals");
    }
    return report;
  }

  const status = {active:"在职",moved:"已调岗",left:"已离职"};
  const usage = {used:"近期成功",dormant:"达到闲置阈值",new:"授权期短",incomplete:"缺少日志"};
  const fields = {
    outside_added:"新增中超出上限", outside_before:"变更前超出上限", outside_after:"变更后超出上限",
    added:"净新增", lost:"失去权限", residual:"与保留路径重叠", missing:"任务期内缺口",
    missing_now:"当前缺口", expiring:"中途到期", selected:"本次选中", requested:"原申请",
    before:"变更前全部", after:"变更后全部", required:"任务必需", allowed:"任务上限", optional:"允许但非必需"
  };
  const node = (name,cls,text) => {
    const el = document.createElement(name);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    return el;
  };
  const box = (cls,...children) => {
    const el = node("div",cls);
    el.append(...children);
    return el;
  };
  function button(key,text,cls="g-btn") {
    const el = node("button",cls,text);
    el.type = "button";
    el.dataset.gi = key;
    return el;
  }
  function select(id,label) {
    const el = node("select");
    el.id = id;
    el.setAttribute("aria-label",label);
    return el;
  }
  function details(label,cls) {
    const el = node("details",cls);
    el.append(node("summary","",label));
    return el;
  }
  function guide(folder) {
    const handover = folder === "handover", boundary = folder === "boundary";
    const el = details(boundary ? "试把组授权改为 1 天" :
      handover ? "试改一次订单到期日" : "如何从四张表生成报告","gi-guide");
    const command = ".venv/bin/python scripts/rehearse_access.py --input my-review --output my-review-01.json";
    const steps = [
      ["01","复制模板","将 examples/access-review/"+folder+" 复制为项目根目录下的 my-review。只用虚构代码，保留四张表和原表头。"],
      boundary ? ["02","让两条路径同时到期","在 grants.csv 把 P003 的 G002 结束日由 365 改为 1。再比较 R005 和 R006，哪条路径会延续到任务结束后？"] :
      handover ? ["02","把到期日延后 3 天","在 grants.csv 把 P101 的 G001 结束日从 7 改为 10。其他条件不变，先算 R101 的订单只读还要补多少天。"] :
      ["02","改一张申请","试把 requests.csv 的 R001 改为本区只读。员工、来源、操作记录分别在 people.csv、grants.csv、activity.csv。"],
      ["03","生成后导入","在项目根目录运行下方命令，选择新生成的 JSON。每次改用新文件名，脚本不会覆盖原文件。"]
    ];
    const grid = box("gi-steps");
    for (const [n,title,desc] of steps) {
      grid.append(box("",node("b","",n+"　"+title),node("p","",desc)));
    }
    const line = box("gi-command",node("code","",boundary ? "P003,G002,group,callback,home,0,1" : handover ?
      "P101,G001,group,orders,east,-90,10" : "R001,request,P001,orders,home,30,"));
    grid.children[1].append(line);
    el.append(grid,box("gi-command",node("code","",command)),
      node("p","gi-fine","浏览器只读取小于 1 MiB 的 UTF-8 报告，不接收 CSV、姓名或业务明细。演练不会写入系统、调整权限或批准申请。"));
    return el;
  }

  window.renderIntake = function renderIntake(main,gov,id) {
    const handover = id === "handover", boundary = id === "boundary";
    const folder = boundary || handover ? id : "csv";
    const sample = validate(boundary ? window.ACCESS_BOUNDARIES :
      handover ? window.ACCESS_HANDOVERS : window.ACCESS_REHEARSAL,gov);
    const {company,catalog} = gov;
    const {roles,actions,duties,regions} = company;
    const system = Object.fromEntries(catalog.systems.map(s => [s.id,s.title]));
    const columns = Object.fromEntries(catalog.fields.map(f => [f.id,f.title]));
    const scopeName = (person,key) => key === "all" ? "四区" : regions[key === "home" ? person.region : key];
    const roleNames = items => items.map(k => roles[k].title).join("、");
    const chosen = c => c.mode === "request" ? c.roles :
      c.grants.filter(g => c.remove.includes(g.id)).map(g => g.role);
    const root = node("section","gi-root");
    const file = node("input");
    file.type = "file";
    file.id = "gi-file";
    file.hidden = true;
    file.accept = ".json,application/json";
    const load = button("load","导入本机报告","g-btn primary");
    const reset = button("reset",boundary ? "返回边界样本" : handover ? "返回交接样本" : "返回预置样本");
    const samples = node("nav","gi-samples");
    samples.setAttribute("aria-label","预置演练");
    for (const [key,label] of [["csv","基础练习"],["handover","分期与交接"],["boundary","角色与期限"]]) {
      const link = node("a","",label);
      link.href = key === "csv" ? "#intake" : "#intake/"+key;
      if (key === folder) link.setAttribute("aria-current","page");
      samples.append(link);
    }
    const tools = box("gi-tools",samples,box("gi-files",reset,load,file));
    const source = node("strong","gi-origin");
    const volume = node("span","gi-volume");
    const statusBar = box("gi-notice",source,volume);
    statusBar.setAttribute("role","status");
    const warning = node("p","gi-error");
    warning.setAttribute("role","alert");
    warning.hidden = true;
    const panel = box("gi-body"), summary = node("div","gi-bottom");
    const intro = box("",node("h1","","自定义演练"),node("p","",boundary ?
      "对照同一人的不同方案，核对角色、任务缺口与授权期限。" : handover ?
      "按区域核对授权生效日，检查旧角色退出前能否接手新职责。" : "对照职责、授权来源和成功操作，复核模拟申请。"));
    root.append(box("g-page-top",intro,tools),warning,
      box("gi-ribbon g-panel",statusBar,guide(folder)),panel,summary);
    main.replaceChildren(root);

    let current, row, visible, query, kind, picker, listBox, indexCount, detail, section, key;
    let ticket = 0, reader;
    const summaryTag = (text,tone="") => node("span","gi-tag "+tone,text);
    const mode = c => c.mode === "request" ? "开通" : "盘点";
    const groupName = g => g.via === "group" ? "组授权" : "直接授权";
    const describe = c => mode(c)+" · "+roleNames(chosen(c));
    function searchText(c) {
      const roleSet = new Set([...c.roles,...c.grants.map(g => g.role)]);
      const codes = new Set([...roleSet].flatMap(k => roles[k].effective));
      return [c.id,c.subject,c.job,c.department,c.region,regions[c.region],duties[c.duty].title,
        c.decision.title,c.decision.code,status[c.status],mode(c),...selectedAreas(c).map(k=>regions[k]),
        ...(c.facts.schedule?.lines || []).flatMap(l => [roles[l.role].title,regions[l.region]]),
        ...c.grants.flatMap(g => [g.id,groupName(g),scopeName(c,g.scope)]),
        ...[...roleSet].flatMap(k => [k,roles[k].title]),
        ...[...codes].flatMap(k => [k,actions[k].title,system[actions[k].system]]),
        ...c.activity.map(a => usage[a.usage])].join(" ").toLowerCase();
    }
    function renderList(activate) {
      const term = query.value.trim().toLowerCase();
      visible = current.cases.filter(c => (!kind.value || kind.value === c.mode || kind.value === c.decision.tone) &&
        (!term || searchText(c).includes(term)));
      indexCount.textContent = visible.length + " / " + current.cases.length;
      picker.replaceChildren();
      listBox.replaceChildren();
      for (const c of visible) {
        const item = button("case","","gi-item");
        item.dataset.id = c.id;
        item.append(box("gi-item-top",node("b","",c.id+" · "+c.subject),summaryTag(mode(c))),
          node("span","gi-role",roleNames(chosen(c))),
          node("span","gi-code "+c.decision.tone,c.decision.title));
        listBox.append(item);
        picker.add(new Option(c.id+" · "+c.subject+" · "+c.decision.title,c.id));
      }
      picker.hidden = !visible.length;
      listBox.hidden = !visible.length;
      if (!visible.length) {
        detail.replaceChildren(box("g-panel gi-empty",node("h2","","没有匹配的复核单"),
          node("p","","可用单号、人员代码、角色、功能或授权来源检索。"),button("clear","清除筛选")));
        return;
      }
      const first = boundary && current === sample ? visible.find(c => c.id === "R005") : null;
      choose(activate && visible.includes(row) ? row : first || visible[0]);
    }
    function showReport(report,local) {
      current = report;
      const t = report.totals;
      reset.hidden = !local;
      source.textContent = local ? "本机导入 · 未签名模拟报告" :
        boundary ? "角色与期限 · 预置样本" :
        handover ? "分期与交接 · 预置样本" : "预置样本 · 只读模拟";
      source.classList.toggle("local",local);
      volume.textContent = t.people+" 人　"+t.request+" 张开通单　"+t.inventory+" 张盘点单";
      const notice = local ? "仅在此页显示，切换页面即清除。未验证来源，不能作为审批凭证。" :
        boundary ? "对比 R005、R006 撤哪条回拨授权，再看 R001 换角色和 R004 备岗缺口。" :
        handover ? "先看 R101 两个角色的开通日，再看 R105 先加后撤的风险。仅做本机模拟。" :
        "同一人可提交多张单。导入仅在此页读取，不上传、不保存。";
      statusBar.replaceChildren(source,volume,node("span","gi-subnote",notice));
      const rail = node("aside","gi-rail g-panel");
      indexCount = node("span","gi-index");
      indexCount.setAttribute("role","status");
      query = node("input");
      query.type = "search";
      query.id = "gi-find";
      query.maxLength = 60;
      query.autocomplete = "off";
      query.setAttribute("spellcheck","false");
      query.placeholder = "单号、人员、功能";
      query.setAttribute("aria-label","搜索申请、来源和操作");
      kind = select("gi-mode","筛选复核单");
      for (const [v,name] of [["","全部"],["request","开通审核"],["inventory","存量盘点"],
        ["stop","需先处理"],["warn","需要核查"],["ok","常规复核"]]) {
        const n = count(report.cases,c => !v || c.mode === v || c.decision.tone === v);
        if (n) kind.add(new Option(name+" · "+n,v));
      }
      picker = select("gi-picker","选择复核单");
      listBox = box("gi-list");
      rail.append(box("gi-line",node("h2","","复核清单"),indexCount),box("gi-filters",query,kind),picker,listBox);
      detail = node("article","gi-detail");
      panel.replaceChildren(rail,detail);
      const meta = details("核对输入口径与目录版本","gi-meta g-panel");
      meta.append(
        node("p","","整份模拟清单包含 "+t.people+" 人、"+t.grants+" 条授权来源（当前有效 "+t.active_grants+" 条）。"+
          "操作覆盖声明 "+t.coverage+" 行、最近登录 "+t.login+" 行、成功 "+t.success+" 行、拒绝 "+t.denied+" 行，"+
          "其中 "+t.unlinked+" 次操作不属于当前连续授权期。"),
        node("p","","上面按原始表计数。同一人可能没有申请或有多张申请，不能逐单相加。每项权限按动作、字段、区域组合去重。"),
        node("p","","页面检查报告结构、版本、授权明细和建议的一致性。未读取源表，不能核实输入摘要、无申请人员或全部历史事件。"));
      for (const [name,value] of [["输入摘要",report.input_sha256],["目录摘要",report.catalog_sha256],["策略版本",report.policy_revision]]) {
        meta.append(box("gi-hash",node("span","",name),node("code","",value)));
      }
      const demo = node("a","g-link","查看开通前审核示例 ↗");
      demo.href = "#request/wide";
      summary.replaceChildren(meta,box("gi-footer",demo,node("span","","仅供演示，示例使用独立的人员清单。")));
      query.addEventListener("input",() => renderList(true));
      kind.addEventListener("change",() => renderList(true));
      picker.addEventListener("change",() => choose(visible.find(c => c.id === picker.value)));
      renderList(false);
    }

    // Compare two single-source withdrawals only when both preserve the same
    // complete task. Case numbers and the order of the grants carry no meaning.
    function pairedWithdrawal(c) {
      const comparable = x => x.subject === c.subject && x.mode === "inventory" && x.remove.length === 1 &&
        ["check_term","redundant"].includes(x.decision.code) && same(x.sets.selected,c.sets.required);
      if (!comparable(c) || count(c.grants,g => g.active) !== 2) return null;
      const other = visible.find(x => comparable(x) && x.remove[0] !== c.remove[0]);
      return other ? [c,other].sort((a,b) => a.id < b.id ? -1 : 1) : null;
    }

    function termPanel(c,duty,pair) {
      const {before,retained} = c.facts.term;
      const inventory = c.mode === "inventory";
      const grant = id => c.grants.find(g => g.id === id);
      const cutoff = date(company.as_of,duty.days);
      const sum = x => x.items+" 项 · 最长 "+x.extra_days+" 天 · "+x.item_days+" 项天";
      const panel = box("gi-term");
      if (pair) {
        const choices = box("gi-choices");
        panel.append(node("h3","","两种撤法都能覆盖 "+duty.days+" 天任务的 "+c.counts.required+" 项必需权限"),choices);
        for (const item of pair) {
          const kept = c.grants.find(g => g.active && !item.remove.includes(g.id));
          const days = item.facts.term.retained.extra_days;
          const option = button("compare","","gi-option");
          option.dataset.id = item.id;
          option.setAttribute("aria-pressed",String(item === c));
          option.append(node("b","",item.id+" · 试撤 "+item.remove[0]),
            node("span","","留"+groupName(kept)+" "+kept.id),
            box("gi-days"+(days ? " longer" : ""),"任务后 ",node("strong","",days+" 天")));
          choices.append(option);
        }
        const [short,long] = pair.map(x => grant(x.remove[0])).sort((a,b) => a.end-b.end);
        const note = short.end === long.end ? "两条路径同时到期。请核对其他用途和组影响，再决定保留哪一条。" :
          "若 "+long.id+" 没有其他批准依据，优先考虑撤销这条长期授权，保留 "+short.id+" 即可完成任务。执行前须复核组影响。";
        panel.append(node("p","gi-guidance",note));
      } else {
        panel.append(box("gi-line",node("h3","",inventory ? "试撤后，所选权限在任务结束后还剩多久" : "任务结束后，与申请重叠的原有授权"),
          node("b","gi-term-sum",sum(retained))));
        const note = inventory ? "撤前 "+sum(before)+"。" :
          "仅统计当前已有的授权。新申请的 "+c.days+" 天单独核对。";
        panel.append(node("p","gi-fine",note+(retained.items ? "延续期间是否另有批准，需核对其他工单或例外。" : "")));
      }
      if (!before.items) return panel;
      const proof = details(pair ? "核对来源与日期 · 试撤后 "+sum(retained) : "核对来源与日期","gi-proof");
      proof.append(node("p","gi-fine",duty.days ? "任务从 "+company.as_of+" 开始，"+cutoff+" 起计入任务结束后的天数。" :
        "工作关系已结束，从 "+cutoff+" 起核对仍有效的授权。"));
      for (const path of before.paths) {
        const g = grant(path.grant);
        const removed = c.remove.includes(g.id);
        proof.append(box("gi-term-path",box("gi-line",
          node("b","",g.id+" · "+groupName(g)+" · "+roles[g.role].title+" · "+scopeName(c,g.scope)),
          summaryTag(removed ? "拟移除" : "仍有效",removed ? "" : "warn")),
          node("p","","与本单重叠 "+path.items+" 项，"+cutoff+" 至 "+date(company.as_of,g.end)+" 前，共 "+path.extra_days+" 天。")));
      }
      if (pair) proof.append(node("p","gi-fine","撤前 "+sum(before)+"。"));
      proof.append(node("p","gi-fine","按动作、字段和区域去重。同一项经多条路径延续，只取最长天数，再逐项相加。成功操作不能代替批准记录。"));
      panel.append(proof);
      return panel;
    }

    function overview(c) {
      const duty = duties[c.duty], inv = c.mode === "inventory", n = c.counts;
      const heading = box("gi-line gi-title",
        box("",node("small","",c.id+"　/　"+(inv ? "存量盘点" : "开通前审核")),
          node("h2","",c.subject+" · "+duty.title),node("p","",regions[c.region]+" · 部门 "+c.department+
            " · 岗位 "+c.job+" · "+status[c.status])));
      const siblings = visible.filter(other => other.subject === c.subject);
      if (siblings.length > 1) {
        const next = siblings[(siblings.indexOf(c) + 1) % siblings.length];
        const jump = button("related","同人对照 "+next.id+" ↗","gi-jump");
        jump.dataset.id = next.id;
        heading.append(jump);
      }
      const subject = inv ? "试移除 "+c.remove.join("、")+" · "+roleNames(chosen(c))+" · "+
        selectedAreas(c).map(k=>regions[k]).join("、") :
        "申请 "+roleNames(c.roles)+" · "+scopeName(c,c.scope)+" · "+c.days+" 天";
      const target = duty.days ? scopeName(c,duty.nationwide ? "all" : "home")+" · "+
        duty.days+" 天 · "+duty.needs.map(k => actions[k].title).join("、") : "工作关系已结束";
      const scope = box("gi-proposal",node("b","",subject),node("p","","任务要求　"+target));
      const verdict = box("gi-verdict "+c.decision.tone,node("h3","",c.decision.title),node("p","",c.decision.detail));
      const facts = c.facts;
      const conflictAreas = new Set([...facts.conflicts,...facts.goal_conflict].map(pair => regions[pair[2]]));
      if (conflictAreas.size) verdict.append(node("p","","冲突区域　"+[...conflictAreas].join("、")+" · 发起付款与复核付款"));
      for (const [a,b,region] of facts.fill_conflict) {
        verdict.append(node("p","gi-fill","保留原申请再补齐时，"+regions[region]+"的"+actions[a].title+"与"+actions[b].title+"会冲突。"));
      }
      if (c.decision.code === "substitute") {
        verdict.append(node("b","gi-swap","改选方案　"+roleNames(c.roles)+" → "+roleNames(facts.solution.plans[0].roles)));
      }
      if (facts.unknown.length) verdict.append(node("p","","缺少证据　"+facts.unknown.map(k => actions[k].title).join("、")));
      if (n.expiring) verdict.append(node("p","","当前可用的 "+n.expiring+" 项必需权限将在任务结束前失效。"));
      const timeline = facts.schedule;
      if (timeline && (handover || timeline.split || timeline.overlap.length || timeline.immediate > timeline.staged)) {
        let text = "查看首选方案的生效日";
        if (timeline.overlap.length) text = "核对交接顺序与冲突地区";
        else if (timeline.immediate > timeline.staged) {
          text = (timeline.split ? "首选方案分期" : "到期衔接")+" · "+timeline.immediate+" → "+timeline.staged+" 项天";
        }
        verdict.append(button("calendar",text+" ↓","gi-goto"));
      }
      const metric = (name,value) => box("gi-number",node("small","",name),node("b","",value));
      const metrics = box("gi-metrics",metric("原有",n.before),metric(inv?"所选权限":"申请",n.selected),
        metric(inv?"当天失去":"净新增",inv?n.lost:n.added),metric(inv?"当天剩余":"变更后",n.after));
      const lens = inv ? "before" : "after";
      const outside = inv ? n.outside_before : n.outside_after;
      const total = n[lens];
      const keys = new Set(c.sets.required.map(s => s.action+"/"+s.region));
      const needed = c.sets[lens].filter(s => keys.has(s.action+"/"+s.region)).reduce((a,s)=>a+s.fields.length,0);
      const graphic = box("gi-data");
      const bars = box("gi-chart");
      const legend = box("gi-legend");
      const parts = [["need","任务必需",needed],["optional","允许附带",total-outside-needed],["out","超出上限",outside]];
      for (const [cls,name,num] of parts) {
        const part = node("span",cls);
        part.style.flex = String(num);
        if (num) bars.append(part);
        legend.append(node("span",cls,name+" "+num));
      }
      graphic.append(box("gi-line",node("h3","",(inv?"移除前":"试算后")+" · "+total+" 项权限"),
        node("span","gi-fine","动作 × 字段 × 区域")),bars,legend);
      const missing = n.missing ? "任务期内缺 "+n.missing+" 项必需权限。" : "任务期内未见必需项缺口。";
      const reason = inv ? "当天仍有其他路径覆盖选中权限中的 "+n.residual+" 项。"+missing :
        (n.residual ? "申请中有 "+n.residual+" 项与原有权限重叠。" : "")+
        (n.outside_added ? "净新增中 "+n.outside_added+" 项超出上限。" : "净新增均在上限内。")+missing;
      graphic.append(node("p","gi-fine",reason));
      const output = box("g-panel gi-overview",heading,scope,verdict);
      const pair = pairedWithdrawal(c);
      if (facts.term.before.items || pair) output.append(termPanel(c,duty,pair));
      output.append(metrics,graphic);
      if (inv && duty.days) {
        const change = facts.removal;
        const gap = box("gi-gap",node("h3","","必需权限能连续使用多久"),
          node("p","","撤前已有 "+change.prior_missing+" 项覆盖不足 "+duty.days+
            " 天。此次移除会缩短 "+change.shortened+" 项的可用时间。"));
        if (change.prior_missing && change.shortened) {
          const covered = union(...c.grants.filter(g => g.active && g.end >= duty.days)
            .map(g => permissions(company,roles[g.role].effective,areas(c,g.scope))));
          const required = permissions(company,duty.needs,areas(c,duty.nationwide ? "all" : "home"),true);
          const prior = groupFields(minus(required,covered)).map(s =>
            regions[s.region]+" · "+actions[s.action].title+" "+s.fields.length+" 项");
          gap.append(node("p","gi-prior","原有缺口　"+prior.join("、")),
            node("p","gi-fine","原有缺口也可能提前发生，两个数字不能直接相加。"));
        }
        for (const interval of change.intervals) {
          const label = regions[interval.region]+" · "+actions[interval.action].title;
          const days = interval.before+" 天 → "+interval.after+" 天";
          const line = details(label+" · "+interval.fields.length+" 项","gi-interval");
          line.firstChild.append(node("b","",days));
          line.append(node("p","gi-fine",interval.fields.map(k => columns[k] || k).join("、")));
          gap.append(line);
        }
        if (change.shortened) {
          const note = change.all_idle ? "这些受影响的必需操作都达到闲置阈值，仍需业务复核。" :
            (facts.dormant ? "部分操作已达到闲置阈值，" : "")+"受影响的必需操作未全部达到闲置阈值。";
          gap.append(node("p","gi-fine",note));
        }
        if (c.decision.code === "mixed_gap") verdict.after(gap);
        else output.append(gap);
      }
      return output;
    }

    function calendar(c,plan) {
      const {lines,immediate,staged,horizon,split,periods,overlap} = c.facts.schedule;
      const when = offset => date(company.as_of,offset);
      const out = details("首选方案 · 核对生效日与覆盖","gi-calendar");
      out.open = handover || split || overlap.length > 0 || immediate > staged;
      if (overlap.length) {
        const alert = box("gi-overlap",node("b","","先加后撤会产生职责冲突"));
        for (const [a,b,region] of overlap) {
          alert.append(node("p","",regions[region]+" · "+actions[a].title+" 与 "+actions[b].title));
        }
        alert.append(node("p","","以下按选中来源已撤销试算。若旧权限仍生效，暂停补入，由独立人员接手。"));
        out.append(alert);
      }
      const timeline = box("gi-timeline");
      const span = days => 100 * days / horizon + "%";
      for (const line of [...lines].sort((a,b) => a.offset-b.offset)) {
        const bar = node("span");
        bar.style.marginLeft = span(line.offset);
        const rail = box("gi-track",bar);
        rail.setAttribute("aria-hidden","true");
        timeline.append(box("gi-window",
          box("gi-line",node("b","",regions[line.region]+" · "+roles[line.role].title),
            node("span","",line.count+" 项 × "+line.days+" 天")),
          rail,node("p","",when(line.offset)+" 起，至 "+plan.until+" 前")));
      }
      const covered = plan.areas.filter(area => !lines.some(line => line.region === area));
      out.append(node("p","gi-fine","任务共 "+horizon+" 天，从 "+when(0)+" 开始。绿色为建议开通期，灰色为已有来源覆盖期。"),timeline);
      if (covered.length) out.append(node("p","gi-fine",covered.map(a => regions[a]).join("、")+"已有全期覆盖，不补开。"));
      const metric = (name,n) => box("",node("small","",name),node("b","",n));
      out.append(box("gi-cost",metric("首日全开",immediate),metric("按需衔接",staged),metric("减少项天",immediate-staged)),
        node("p","gi-fine","按首选角色和推荐区域比较。每个角色持有一项权限一天计 1 项天，角色间重复也计入。这里只比较这两种开通时间。"));
      const proof = details("逐段核对必需权限 · "+periods.length+" 段","gi-periods");
      proof.append(node("p","gi-fine","每段按权限去重。原有必需与新补必需合计应为 "+c.counts.required+" 项。附带项和新旧重叠单独列出。"));
      for (const p of periods) {
        proof.append(box("gi-period",node("b","",when(p.start)+" 至 "+when(p.end)+" 前"),
          node("p","","原有必需 "+p.held+" 项　新补必需 "+p.supplement+" 项"),
          node("p","gi-fine","允许附带 "+p.optional+" 项　新旧重叠 "+p.duplicate+" 项")));
      }
      out.append(proof);
      return out;
    }

    function recommendation(c) {
      const result = c.facts.solution;
      const panel = box("g-panel gi-recommendation");
      const heading = c.decision.code === "substitute" ? "替换原申请后重新提交" :
        c.mode === "request" ? "任务可行方案" : "移除后如何衔接";
      panel.append(box("gi-line",node("h2","",heading),node("span","gi-fine","模拟建议 · 未执行")));
      if (!result.plans.length) {
        const reason = {
          blocked:"前置条件未满足，暂停推荐。先处理上面的复核意见。",
          infeasible:"现有角色无法在上限内覆盖全部任务，需要调整角色或任务。",
          existing_violation:"保留的路径仍超出职责上限，先核对现有来源。"
        };
        panel.append(node("p","gi-context",reason[result.status]));
        return panel;
      }
      for (const [i,plan] of result.plans.entries()) {
        const label = plan.roles.length ? roleNames(plan.roles) : "保留路径已足够，无需新增";
        const schedule = i === 0 ? c.facts.schedule : null;
        const timing = schedule?.split ? "分批衔接 · 生效日见下方" :
          plan.days+" 天 · "+plan.start+" 至 "+plan.until+" 前";
        const line = box("gi-plan",box("",node("b","",label),
          node("p","",scopeName(c,plan.scope)+" · "+timing)),
          summaryTag("必需外 "+plan.extra+" 项",i ? "" : "ok"));
        const staggered = Object.entries(plan.starts).filter(([,v]) => v!==plan.start);
        if (staggered.length && !schedule) line.firstChild.append(node("p","","可分开衔接　"+
          staggered.map(([k,v]) => roles[k].title+" "+v+" 起").join("、")));
        if (schedule && c.mode === "request" && plan.scope !== "all" &&
            c.scope === "all" && duties[c.duty].nationwide) {
          const rights = permissions(company,plan.roles.flatMap(role => roles[role].effective),plan.areas);
          line.firstChild.append(node("p","","原申请 "+c.counts.requested+" 项。其余地区已有全期覆盖，只需向"+
            scopeName(c,plan.scope)+"补开 "+rights.size+" 项。"));
        }
        panel.append(line);
        if (schedule) panel.append(calendar(c,plan));
      }
      if (result.plans.length > 1) {
        panel.append(node("p","gi-fine","合并同一权限后，优先减少任务必需外的权限，再比较角色数量。"));
      }
      return panel;
    }

    function scopePanel(c) {
      const panel = box("gi-scope");
      const choice = select("gi-set","查看权限范围");
      for (const [k,name] of Object.entries(fields)) choice.add(new Option(name+" · "+c.counts[k]+" 项",k));
      choice.value = key;
      const body = box("gi-perms");
      function update() {
        key = choice.value;
        const rows = c.sets[key];
        body.replaceChildren();
        if (!rows.length) body.append(node("p","gi-muted","该组没有权限。"));
        for (const atom of rows) {
          const action = actions[atom.action];
          const group = details(regions[atom.region]+" · "+action.title,"gi-permission");
          group.firstChild.append(node("span","",atom.fields.length+" 项"));
          group.append(node("p","gi-fine",system[action.system]+" · "+action.purpose));
          const list = node("ul","gi-columns");
          for (const field of atom.fields) {
            const li = node("li");
            li.append(node("span","",columns[field] || "字段未登记"),node("code","",field));
            list.append(li);
          }
          group.append(list);
          body.append(group);
        }
      }
      choice.addEventListener("change",update);
      panel.append(box("gi-line",choice,node("span","gi-fine","展开核对字段")),body);
      update();
      return panel;
    }

    function sourcesPanel(c) {
      const panel = box("gi-records");
      if (!c.grants.length) panel.append(node("p","gi-muted","清单未列出此人的原有授权来源。"));
      for (const g of c.grants) {
        const state = c.remove.includes(g.id) ? "拟移除" : g.active ? "当前有效" : "已失效";
        const grant = box("gi-grant",box("gi-line",node("h3","",g.id+" · "+roles[g.role].title),
          summaryTag(state,state === "拟移除" ? "warn" : g.active ? "ok" : "")),
          node("p","",groupName(g)+" · "+scopeName(c,g.scope)+" · "+date(company.as_of,g.start)+" 至 "+date(company.as_of,g.end)+" 前"));
        const paths = node("ul","gi-paths");
        for (const path of roles[g.role].paths) {
          paths.append(node("li","",[...path.via.map(r => roles[r].title),actions[path.action].title].join(" → ")));
        }
        grant.append(paths);
        panel.append(grant);
      }
      return panel;
    }

    function usagePanel(c) {
      const panel = box("gi-records");
      const age = n => n === null ? "未见记录" : n === 0 ? "今天" : n+" 天前";
      panel.append(node("p","gi-explain","登录按系统记录。仅本次连续授权期内、同一动作和区域的成功操作算使用；拒绝单列。"));
      if (!c.activity.length) panel.append(node("p","gi-muted","没有当前有效的动作可核对。"));
      for (const a of c.activity) {
        const action = actions[a.action];
        const activity = box("gi-activity",box("gi-line",node("h3","",regions[a.region]+" · "+action.title),
          summaryTag(usage[a.usage],a.usage === "used" ? "ok" : a.usage === "incomplete" ? "warn" : "")));
        const point = (label,value) => box("",node("small","",label),node("b","",value));
        activity.append(node("p","gi-fine",system[action.system]+" · "+a.sources.join("、")),
          box("gi-probes",point("系统登录",age(a.last_login_days)),point("操作成功",age(a.last_success_days)),
            point("操作拒绝",a.denied+" 次"),point("覆盖 / 阈值",a.coverage_days+" / "+a.threshold+" 天")));
        panel.append(activity);
      }
      if (c.unlinked) panel.append(node("p","gi-fine","另有 "+c.unlinked+" 次操作无法关联到当前连续授权期，未计入本次使用。"));
      return panel;
    }

    function switchLens(name,focus = false) {
      section = name;
      const active = detail.querySelector('[data-view="'+section+'"]');
      detail.querySelectorAll("[data-view]").forEach(el => el.setAttribute("aria-pressed",String(el === active)));
      const create = {scope:scopePanel, sources:sourcesPanel, usage:usagePanel};
      detail.querySelector(".gi-lens").replaceChildren(create[section](row));
      if (focus) active.focus({preventScroll:true});
    }

    function choose(c,focus = false) {
      if (!c) return;
      row = c;
      picker.value = c.id;
      for (const item of listBox.children) {
        if (item.dataset.id !== c.id) {
          item.removeAttribute("aria-current");
          continue;
        }
        item.setAttribute("aria-current","true");
        if (focus) item.focus({preventScroll:true});
        const y = item.offsetTop, end = y + item.offsetHeight;
        if (y < listBox.scrollTop) listBox.scrollTop = y;
        if (end > listBox.scrollTop + listBox.clientHeight) listBox.scrollTop = end-listBox.clientHeight;
      }
      const tabs = box("gi-tabs");
      for (const [id,label] of [["scope","权限范围"],["sources","授权来源"],["usage","登录与使用"]]) {
        const tab = button("show",label,"gi-tab");
        tab.dataset.view = id;
        tabs.append(tab);
      }
      const evidence = box("g-panel gi-evidence",tabs,box("gi-lens"));
      const inventory = c.mode === "inventory";
      key = inventory ? (c.counts.outside_before ? "outside_before" : "selected") :
        c.counts.outside_added ? "outside_added" : "requested";
      detail.replaceChildren(overview(c),recommendation(c),evidence);
      switchLens(c.decision.code === "check_term" || c.decision.code === "redundant" ? "sources" :
        inventory ? "usage" : "scope");
    }

    function stop() {
      ticket++;
      if (reader) reader.abort();
      reader = null;
      warning.hidden = true;
      panel.removeAttribute("aria-busy");
      summary.hidden = false;
      load.textContent = "导入本机报告";
    }
    function rejected(type) {
      stop();
      showReport(sample,false);
      warning.textContent = "未导入。"+messages[type]+" 下方为预置样本。";
      warning.hidden = false;
    }
    function openFile(selected) {
      if (!selected) return;
      stop();
      if (selected.size <= 0 || selected.size >= MAX_BYTES) return rejected("size");
      const mine = ticket;
      const active = () => mine === ticket && root.isConnected && main.firstElementChild === root;
      load.textContent = "重新选择";
      reset.hidden = false;
      panel.setAttribute("aria-busy","true");
      statusBar.replaceChildren(node("strong","","正在本机校验报告…"));
      panel.replaceChildren();
      summary.hidden = true;
      reader = new FileReader();
      reader.onerror = () => { if (active()) rejected("parse"); };
      reader.onload = () => {
        if (!active()) return;
        try {
          const report = validate(parse(reader.result),gov);
          stop();
          showReport(report,true);
        } catch (error) {
          rejected(error instanceof Invalid ? error.message : "shape");
        }
      };
      try { reader.readAsArrayBuffer(selected); }
      catch { rejected("parse"); }
    }
    file.addEventListener("change",() => {
      const selected = file.files[0];
      file.value = "";
      openFile(selected);
    });
    root.addEventListener("click",event => {
      const control = event.target.closest("button[data-gi]");
      if (!control) return;
      const {gi,id,view} = control.dataset;
      if (gi === "load") file.click();
      if (gi === "reset") { stop(); showReport(sample,false); load.focus(); }
      if (gi === "clear") { query.value = ""; kind.value = ""; renderList(false); query.focus(); }
      if (gi === "case" || gi === "related") {
        choose(visible.find(c => c.id === id));
        if (gi === "related") detail.querySelector(".gi-jump")?.focus({preventScroll:true});
      }
      if (gi === "compare") {
        choose(visible.find(c => c.id === id));
        detail.querySelector('.gi-option[aria-pressed="true"]').focus({preventScroll:true});
      }
      if (gi === "calendar") {
        const plan = detail.querySelector(".gi-calendar");
        plan.open = true;
        plan.firstChild.focus({preventScroll:true});
        plan.scrollIntoView({block:"start"});
      }
      if (gi === "show") switchLens(view);
    });
    root.addEventListener("keydown",event => {
      const control = event.target.closest("button[data-gi]");
      if (!control) return;
      const tabs = control.dataset.gi === "show";
      if (!tabs && control.dataset.gi !== "case") return;
      const items = [...control.parentElement.children];
      const i = items.indexOf(control);
      const next = {Home:0, End:items.length-1, [tabs?"ArrowLeft":"ArrowUp"]:i-1, [tabs?"ArrowRight":"ArrowDown"]:i+1};
      if (!known(next,event.key)) return;
      event.preventDefault();
      const pos = Math.max(0,Math.min(items.length-1,next[event.key]));
      if (tabs) switchLens(items[pos].dataset.view,true);
      else choose(visible[pos],true);
    });
    showReport(sample,false);
  };
})();
