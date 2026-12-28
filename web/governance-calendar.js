// Six scheduled withdrawals plus a controlled five-day exercise. Synthetic IDs only.
(() => {
  'use strict';
  const ids=['renewal_gap','handoff','future_cover','scope_change','optional_trade','conflict_trade'];
  const titles=['续期断档','无缝交接','未来代班','跨区调岗','保留可选权限','职责冲突'];
  const questions=[
    '撤掉 G1 和 G2 后，G3 的每次续期都能接上吗？',
    '如果下一段从上一段结束当天生效，交接日会不会少算？',
    '未来岗位还没开始。现在撤回看板，会影响代班的哪几天？',
    '跨区调岗时，同一地区的两段任务需要中间那段权限吗？',
    '收回订单管理能减少越界，但也会收回可选能力。哪些组合还能让业务继续？',
    '复核人同时拥有经办权限。要拆开这两项职责，必须放弃多少可选能力？'
  ];
  const label={all:'全部排期',prefix_only:'都从首日连续覆盖',delayed:'单段，有延后开始',split:'至少一项分段'};
  const equal=(x,y)=>x.length===y.length && x.every((v,i)=>v===y[i]);
  const sum=items=>items.reduce((a,b)=>a+b,0);
  const asc=(a,b)=>a-b;
  const keys=a=>[...new Set(a)].sort(asc);
  const check=ok=>{if(!ok) throw Error('Calendar evidence mismatch');};
  const active=(row,d,collapse)=> (collapse||row.start<=d) && d<row.end;
  function spans(windows,n) {
    const dates=Array.from({length:n},()=>[]);
    for(const part of windows) {
      check(Number.isInteger(part.start) && part.start>=0 && Number.isInteger(part.end) &&
        part.start<part.end && part.end<=n && part.items.length);
      for(let i=part.start;i<part.end;i++) dates[i].push(...part.items);
    }
    return dates.map(d=>d.sort(asc));
  }

  // Independent, literal day-by-day expansion of the policy matrix. The Python
  // planner operates on intervals. Never project an unobserved renewal.
  function walk(sample,remove,policy,rules,collapse=false) {
    function find(actions,scope) {
      const out=policy.flatMap(([a,,r],i)=>actions.includes(a)&&(scope==='all'||scope===r)?[i]:[]);
      check(out.length||!actions.length);
      return out;
    }
    const jobs=sample.posts.map(p=>{
      const duty=rules.duties[p.duty];
      const area=duty.nationwide?'all':p.region;
      return {...p,required:find(duty.needs,area),optional:find(duty.optional,area)};
    });
    const grants=sample.grants.map(g=>({...g,items:find(rules.roles[g.role],g.scope)}));
    function conflicts(items) {
      const regions=new Map();
      for(const i of items){
        const [a,,r]=policy[i];
        if(!regions.has(r)) regions.set(r,new Set());
        regions.get(r).add(a);
      }
      return [...regions.values()].filter(group=>rules.conflicts.some(pair=>pair.every(a=>group.has(a)))).length;
    }
    return Array.from({length:sample.horizon},(_,d)=>{
      const posts=jobs.filter(p=>active(p,d,collapse)), live=grants.filter(p=>active(p,d,collapse));
      const required=keys(posts.flatMap(p=>p.required)), allowed=keys(posts.flatMap(p=>p.optional));
      const before=keys(live.flatMap(g=>g.items));
      const kept=keys(live.filter(g=>!remove.includes(g.source)).flatMap(g=>g.items));
      const outside=before.filter(i=>!required.includes(i)&&!allowed.includes(i));
      const optional=before.filter(i=>!required.includes(i)&&allowed.includes(i));
      const prior=required.filter(i=>!before.includes(i));
      const lost=required.filter(i=>before.includes(i)&&!kept.includes(i));
      return {d,required,before,kept,prior,lost,outside,optional,defects:conflicts(kept),
        initial:conflicts(before),reduced:outside.filter(i=>!kept.includes(i)),
        forgone:optional.filter(i=>!kept.includes(i)),live:keys(live.map(g=>g.source)),
        posts:posts.map(p=>[p.duty,rules.duties[p.duty].nationwide?'all':p.region])};
    });
  }
  function validateRow(ex,policy,rules) {
    const all=keys(ex.grants.map(g=>g.source));
    check(all.length>0 && all.length<=5 && ex.trials.length===2**all.length &&
      Number.isInteger(ex.horizon)&&ex.horizon>0&&ex.horizon<=31 &&
      ex.horizon===Math.max(...ex.posts.map(p=>p.end)));
    const table=new Map();
    for(const t of ex.trials) {
      const key=t.remove.join('.');
      check(!table.has(key) && equal(t.remove,keys(t.remove)) && t.remove.every(i=>all.includes(i)));
      const days=walk(ex,t.remove,policy,rules);
      const proxy=walk(ex,t.remove,policy,rules,true);
      for(const [metric,windows,total] of [['prior',ex.prior,ex.prior_item_days],
        ['lost',t.impact,t.lost_item_days],['reduced',t.outside_removed,t.outside_removed_item_days],
        ['forgone',t.optional_lost,t.optional_lost_item_days]]) {
        const flat=spans(windows,ex.horizon);
        check(days.every((r,i)=>equal(r[metric],flat[i])) && sum(days.map(d=>d[metric].length))===total);
      }
      check(days[0].lost.length===t.today_lost_items &&
        sum(days.map(d=>d.outside.length))===ex.outside_item_days &&
        sum(days.map(d=>d.optional.length))===ex.optional_item_days &&
        sum(days.map(d=>d.initial))===ex.conflict_region_days &&
        sum(days.map(d=>d.defects))===t.remaining_conflict_region_days &&
        sum(proxy.map(d=>d.lost.length))===t.last_end_lost_item_days);
      table.set(key,{t,days,proxy});
    }
    check(table.has(ex.focus.join('.')));
    return {all,table};
  }

  // Recompute the decision from independently checked trials. Only a source
  // in the submitted pool can be dropped. Every retained source gets one
  // counterfactual against a feasible plan, or a reason it cannot be dropped.
  function optionsFor(report,candidates,preserve=false,conflictsFirst=false) {
    const {all,table}=report;
    check(equal(candidates,keys(candidates)) && candidates.every(i=>all.includes(i)) &&
      typeof preserve==='boolean' && typeof conflictsFirst==='boolean');
    function rank(t) {
      return [conflictsFirst?t.remaining_conflict_region_days:0,-t.outside_removed_item_days,
        t.optional_lost_item_days,-t.remove.length];
    }
    function byList(a,b){
      for(let i=0;i<a.length;i++) if(a[i]!==b[i]) return a[i]-b[i];
      return 0;
    }
    function firstLoss(audit,base){
      // Find the first new interval for each atom, then group equal intervals.
      for(const [kind,metric] of [['required','lost'],['optional','forgone']]){
        const sets=audit.days.map((d,i)=>d[metric].filter(f=>!base.days[i][metric].includes(f)));
        const start=sets.findIndex(items=>items.length);
        if(start<0)continue;
        const ends=sets[start].map(f=>{
          let i=start+1;
          while(i<sets.length && sets[i].includes(f))i++;
          return i;
        });
        const end=Math.min(...ends);
        return {kind,start,end,items:sets[start].filter((_,i)=>ends[i]===end)};
      }
      return null;
    }
    const blocked=t=>t.lost_item_days?'required':preserve&&t.optional_lost_item_days?'protected_optional':null;
    const feasible=[...table.values()].filter(({t})=>!blocked(t)&&t.remove.every(s=>candidates.includes(s)));
    feasible.sort(({t:a},{t:b})=>byList(rank(a),rank(b))||byList(a.remove,b.remove));
    const best=feasible[0],score=rank(best.t);
    const retained=candidates.filter(i=>!best.t.remove.includes(i)).map(source=>{
      const single=table.get(String(source));
      const reason=blocked(single.t);
      const base=reason?table.get(''):best;
      const against=reason?[source]:keys([...best.t.remove,source]);
      const evidence=firstLoss(table.get(against.join('.')),base);
      const forced=feasible.find(({t})=>t.remove.includes(source));
      check(evidence && (!!reason===!forced));
      let alternative=null;
      if(forced){
        const diff=rank(forced.t).findIndex((v,i)=>v!==score[i]);
        const {remove,outside_removed_item_days,optional_lost_item_days,remaining_conflict_region_days}=forced.t;
        alternative={remove,outside_removed_item_days,optional_lost_item_days,remaining_conflict_region_days,
          difference:['conflicts','outside','optional','count'][diff]||'tie'};
      }
      return {source,reason:reason||'ranking',against,evidence,alternative};
    });
    return {recommended:best.t.remove,feasible_count:feasible.length,
      optimal_count:feasible.filter(({t})=>equal(rank(t),score)).length,retained};
  }

  // The exercise varies only a three-field dashboard. Its independent support
  // task keeps the five-day horizon fixed. One character represents one day.
  const words=Array.from({length:32},(_,n)=>n.toString(2).padStart(5,'0'));
  const continuous=s=>s.lastIndexOf('1')+1;
  function five(task,selected,backup) {
    const rows=[task,selected,backup];
    check(rows.every(s=>/^[01]{5}$/.test(s)) && task.includes('1') && selected[0]==='1');
    const shape=rows.some(s=>/10+1/.test(s))?'split':
      rows.some(s=>s.includes('01'))?'delayed':'prefix_only';
    const supplied=rows.map(continuous);
    const changes=Array.from(task,(v,i)=>v==='1'&&selected[i]==='1'&&backup[i]==='0');
    const approx=Array.from(task,(_,i)=>i<supplied[0]&&i<supplied[1]&&i>=supplied[2]);
    const prior=Array.from(task,(v,i)=>v==='1'&&selected[i]==='0'&&backup[i]==='0');
    return {shape,changes,approx,prior,loss:changes.filter(Boolean).length*3,
      guess:approx.filter(Boolean).length*3,today:changes[0]?3:0};
  }
  function verifyGrid(control) {
    check(control.days===5 && control.dimensions.task===31 && control.dimensions.selected===16 &&
      control.dimensions.backup===32);
    const fresh=()=>({schedules:0,with_new_gaps:0,today:{false_alarms:0,missed:0,missed_case_item_days:0},
      last_end:{false_alarms:0,missed:0,missed_case_item_days:0,wrong_windows:0}});
    const rows=Object.fromEntries(Object.keys(label).map(k=>[k,fresh()]));
    for(const task of words.slice(1)) for(const target of words.slice(16)) for(const backup of words) {
      const f=five(task,target,backup);
      for(const row of [rows.all,rows[f.shape]]){
        row.schedules++;
        if(f.loss) row.with_new_gaps++;
        if(!equal(f.changes,f.approx)) row.last_end.wrong_windows++;
        for(const [stats,n] of [[row.today,f.today],[row.last_end,f.guess]]){
          if(n&&!f.loss) stats.false_alarms++;
          if(!n&&f.loss){stats.missed++;stats.missed_case_item_days+=f.loss;}
        }
      }
    }
    for(const [name,stats] of Object.entries(rows)){
      const target=control[name];
      check(target.schedules===stats.schedules && target.with_new_gaps===stats.with_new_gaps);
      for(const rule of ['today','last_end']) for(const key of Object.keys(stats[rule])){
        check(stats[rule][key]===target[rule][key]);
      }
    }
    return rows;
  }

  function render({body,raw,batch,data,company,fieldMap,regions,engine,route,text,num,flag,icon,date,short,matches}) {
    const snapshot=window.WITHDRAWAL_CALENDAR;
    const evidence=snapshot.data;
    engine.inspect(batch,data,'S02375'); // existing field catalog, rule and roster consistency checks
    check(matches(evidence,snapshot.stamp) && evidence.input_sha256===batch.input_sha256 &&
      evidence.schema==='withdrawal-calendar/3' && evidence.as_of===batch.as_of && evidence.seed===batch.seed &&
      evidence.synthetic===true && evidence.overlap.people===data.study.cohort.people &&
      evidence.overlap.eligible===data.study.cohort.eligible &&
      evidence.overlap.eligible===data.study.oracle.people &&
      evidence.overlap.subsets===data.study.oracle.subsets &&
      evidence.overlap.subset_days===data.study.oracle.subset_days &&
      equal(Object.keys(evidence.overlap.excluded).sort(),Object.keys(data.study.cohort.excluded).sort()) &&
      Object.entries(evidence.overlap.excluded).every(([k,n])=>data.study.cohort.excluded[k]===n) &&
      equal(evidence.examples.map(e=>e.kind),ids));
    const reports=evidence.examples.map(e=>validateRow(e,batch.policy_atoms,data.rules));
    const totals=verifyGrid(evidence.control);
    const routeParts=raw.split('~'), item=routeParts[1]??ids[0];
    const index=ids.indexOf(item);
    const prefix='#joint/calendar~';
    const rootLink=prefix+item;
    const bad=()=>{
      body.innerHTML=`<section class="jr-panel jr-empty"><h2>排期链接无效</h2>
        <p>未载入任何试撤方案。请从固定案例重新选择。</p>
        <a class="g-btn" href="#joint/calendar">打开续期断档</a></section>`;
    };
    if(index<0 && !['custom','scale'].includes(item)) return bad();
    const menu=ids.concat('custom','scale').map((name,i)=>`<a href="${prefix+name}" ${item===name?'aria-current="true"':''}>
      ${titles[i]||(name==='scale'?'多来源排期':'自定五天')}</a>`).join('');
    body.innerHTML=`<div class="jr-cases wc-nav" aria-label="切换排期">${menu}</div>
      <div class="wc-work"></div>
      <section class="jr-panel wc-data">
        <div class="jr-row"><h2>这两种简化方法，会在哪些排期上看错？</h2>${flag('blue','五天 · 全部组合')}</div>
        <p>只改变看板任务、待撤来源和备用来源的有效日期。选一行查看同类排期中的一例。</p>
        <div class="jr-scroll" tabindex="0" role="region" aria-label="排期分组与误判数量">
          <table><thead><tr><th>排期</th><th>总数</th><th>确有新增缺口</th><th>仅看当天漏报</th>
            <th>末日法漏报</th><th>末日法误报</th><th>末日法日期错误</th></tr></thead>
          <tbody>${Object.entries(totals).map(([key,r])=>`<tr data-group="${key}">
            <th><a class="jr-link" href="${prefix}custom~${({all:'11111.11111.10101',prefix_only:'11111.11111.11000',
          delayed:'00111.11111.00011',split:'11011.10110.00110'})[key]}">${label[key]} ${icon('arrow')}</a></th>
            ${[r.schedules,r.with_new_gaps,r.today.missed,r.last_end.missed,r.last_end.false_alarms,r.last_end.wrong_windows]
          .map(n=>`<td>${num(n)}</td>`).join('')}</tr>`).join('')}</tbody></table>
        </div>
        <p>任务至少一天（31 种），待撤来源首日生效（16 种），备用来源可为空（32 种）。每种排期各算一次。
        只看当天不会把未来缺口提前报出。末日法把每项权限从首日一直算到最后到期日。日期错误包含漏报、误报和有缺口但日期算错的情况。</p>
        <p class="wc-limit">固定合成排期，未按实际出现频率加权。原批次中 ${num(evidence.overlap.eligible)} 人符合两种模型的共同前提，
        ${num(evidence.overlap.subsets)} 组试撤结果一致。这里额外允许把任务与授权分成多段。</p>
      </section>
      <div class="jr-foot">${icon('calendar')}<p>日期按日显示，最后一格是最后有效日。一项权限由操作、字段和区域确定，持续一天记作一项天。
        只核对已排定的窗口，不推测自动续期，也不会改变实际权限。</p></div>`;
    const work=body.querySelector('.wc-work');
    const initialStamp=snapshot.stamp;
    // Never render a recombination of a changed input and the original cached answers.
    const guard=event=>{
      try {
        check(window.WITHDRAWAL_CALENDAR===snapshot && snapshot.data===evidence &&
          snapshot.stamp===initialStamp && matches(evidence,initialStamp));
        engine.inspect(batch,data,'S02375');
      } catch {
        event.stopImmediatePropagation();
        event.preventDefault();
        body.innerHTML='<section class="jr-panel jr-empty" role="alert"><h2>记录与试算快照不一致</h2><p>已停止展示，请重新加载配套数据。</p></section>';
      }
    };
    work.addEventListener('change',guard,true);
    work.addEventListener('click',guard,true);
    const evidenceTable=body.querySelector('.wc-data');
    if(item==='scale'){
      check(window.WithdrawalScale.validate(evidence.scale));
      evidenceTable.remove();
      work.addEventListener('input',guard,true);
      return window.WithdrawalScale.render({work,raw:routeParts.slice(2),study:evidence.scale,
        bad,route,num,short,flag});
    }
    const detail=(title,fields)=>`<div class="wc-detail"><small>${title}</small><div>${fields||'无'}</div></div>`;
    const focus=selector=>{if(selector) work.querySelector(selector)?.focus({preventScroll:true});};
    const card=(label,count,unit,copy,kind='')=>`<div class="wc-score ${kind}">
      <small>${label}</small><div><strong>${num(count)}</strong> ${unit}</div><p>${copy}</p></div>`;
    const reproduce=options=>`<details class="wc-command"><summary>在本机复算这组选择</summary>
      <p>在项目根目录运行。输出含操作、字段及区域。结束日期是失效首日，比本页的最后有效日晚一天。</p>
      <code>python3.12 -ISB research/withdrawal_calendar/${index>=4?'options/':''}run.py ${options}</code></details>`;
    function metrics(today,guess,truth,wrong) {
      const brief=truth&&!guess?'漏掉新增缺口':!truth&&guess?'误报新增缺口':wrong?'缺口日期不符':'本例与逐日一致';
      return `<div class="wc-compare" aria-label="当前选择的三种算法">
       ${card('只核对首日',today,'项',truth&&!today?'首日正常，后续漏报':today?'首日已经受影响':'首日无新增缺口')}
       ${card('只看最后到期日',guess,'项天',brief,wrong?'warn':'')}
       ${card('按每段排期核对',truth,'项天',truth?'新增必需权限缺口':'无新增必需缺口',truth?'risk':'ok')}
      </div>`;
    }
    function listFields(indices) {
      const groups=new Map();
      for(const idx of indices){
        const [action,field,region]=batch.policy_atoms[idx];
        const name=text(regions[region])+' · '+text(company.actions[action].title);
        if(!groups.has(name)) groups.set(name,[]);
        groups.get(name).push(text(fieldMap.get(field)||field));
      }
      return [...groups].map(([name,fields])=>`<div>${name}<br><span>${fields.join('、')}</span></div>`).join('');
    }
    if(item==='custom') {
      const input=routeParts[2]??'11111.11111.10101';
      if(routeParts.length>3||!/^(?!00000)[01]{5}\.1[01]{4}\.[01]{5}$/.test(input))return bad();
      return custom(input.split('.'));
    }
    const ex=evidence.examples[index];
    const {all,table}=reports[index];
    let selected=routeParts[2]===undefined?ex.focus.join('.'):routeParts[2]==='none'?'':routeParts[2];
    const pick=routeParts[3],flags=routeParts[4]??'00';
    if(routeParts.length>5 || !/^[01]{2}$/.test(flags) ||
      (flags[0]==='1'&&!ex.optional_item_days)||(flags[1]==='1'&&!ex.conflict_region_days) || routeParts[2]==='' || !table.has(selected) ||
      (pick!==undefined&&(!/^(0|[1-9]\d?)$/.test(pick)||+pick>=ex.horizon))) return bad();
    let day=pick===undefined?null:+pick;
    let preserve=flags[0]==='1',priority=flags[1]==='1';
    let previous=null;
    const alias=i=>'G'+i;
    const times=(g)=>short(Math.max(0,g.start))+'–'+short(Math.min(g.end,ex.horizon)-1);
    function firstInteresting(days) {
      return days.find(d=>d.lost.length)?.d??days.find(d=>d.prior.length)?.d??0;
    }
    function highlight(rows,sel) {
      return rows.map((s,i)=>`<span class="wc-cell ${s.type}" ${i===sel?'data-now':''}
        aria-label="${short(i)} ${s.name}" title="${short(i)} · ${s.name}">${s.title||''}</span>`).join('');
    }
    function decisionPanel(trial){
      const decision=optionsFor(reports[index],trial.remove,preserve,priority);
      const best=table.get(decision.recommended.join('.')).t;
      const names=ids=>ids.map(alias).join('、');
      const describe=ids=>ids.length?'撤回 '+names(ids):'保留全部来源';
      const checked=ok=>ok?'checked':'';
      const apply=(ids,label,start)=>`<button class="jr-link" data-combination="${ids.join('.')}" ${start===undefined?'':`data-inspect-day="${start}"`}>${label} ${icon('next')}</button>`;
      const canChoose=ex.optional_item_days||ex.conflict_region_days;
      const counts=decision.optimal_count>1?`${decision.optimal_count} 个同等最优方案，按来源编号展示其一。`:'';
      const switches=(ex.optional_item_days?`<label><input type="checkbox" data-policy="preserve" ${checked(preserve)}>保留全部可选权限</label>`:'')+
        (ex.conflict_region_days?`<label><input type="checkbox" data-policy="priority" ${checked(priority)}>优先减少职责冲突</label>`:'');
      const terms=`${preserve?'先确保可选权限也不减少。':''}${priority?'先减少职责冲突，再收窄越界范围。':'优先收窄越界范围。'}${ex.optional_item_days&&!preserve?'收益相同时保留更多可选权限。':''}条件相同才多撤来源。`;
      const measure=(k,title,unit)=>`<div><span>${title}</span><b>${num(best[k])}</b><small> ${unit}</small></div>`;
      const cli=`python3.12 -ISB research/withdrawal_calendar/options/run.py --example ${ex.id} --candidates${trial.remove.length?' '+trial.remove.join(' '):''}${preserve?' --preserve-optional':''}${priority?' --conflicts-first':''}`;
      function alternative(a){
        const why={
          tie:'效果相同，两种方案都可选。',
          outside:`相对建议方案，少消除 ${num(best.outside_removed_item_days-a.outside_removed_item_days)} 个越界项天。`,
          optional:`相对建议方案，多失去 ${num(a.optional_lost_item_days-best.optional_lost_item_days)} 个可选项天。`,
          conflicts:`相对建议方案，多留下 ${num(a.remaining_conflict_region_days-best.remaining_conflict_region_days)} 个冲突区域天。`,
          count:`对权限和冲突的影响相同，少撤 ${best.remove.length-a.remove.length} 条来源。`
        };
        return `<div class="wo-alt"><span>改为${describe(a.remove)}。${why[a.difference]}</span>
          ${apply(a.remove,'查看替代方案')}</div>`;
      }
      function reason({source,reason,against,evidence:e,alternative:a}){
        const hard=reason!=='ranking';
        const tag=reason==='required'?'必需权限':reason==='protected_optional'?'保护可选权限':
          a.difference==='tie'?'可以互换':'方案取舍';
        const condition=hard?'单独撤掉这条来源':best.remove.length?`按建议撤掉 ${names(best.remove)} 后，再撤掉 ${alias(source)}`:`撤掉 ${alias(source)}`;
        const span=e.start+1===e.end?short(e.start):`${short(e.start)}–${short(e.end-1)}`;
        return `<article data-keep="${source}">
          <div class="jr-row"><h3>保留 ${alias(source)} ${flag(hard?'amber':'blue',tag)}</h3>${apply(against,'查看影响日',e.start)}</div>
          <p>${condition}，${span} 会少 ${e.items.length} 项${e.kind==='required'?'必需':'可选'}权限。以下为最早受影响的一组字段。</p>
          <div class="wo-fields">${listFields(e.items)}</div>
          ${a?alternative(a):'<p>当前约束下，候选中没有可以撤掉它的可行组合。</p>'}
        </article>`;
      }
      return `<section class="jr-panel wo-panel" aria-label="排期撤权建议">
        <div class="jr-row"><h2 tabindex="-1">哪些来源值得保留？</h2>${canChoose?`<div class="jr-options">${switches}</div>`:flag('blue','只在已勾选的来源中比较')}</div>
        <div class="wo-grid">
          <div class="wo-summary">
            <div class="jr-row"><strong data-plan="${best.remove.join('.')}" role="status">${describe(best.remove)}</strong>
            ${equal(best.remove,trial.remove)?flag('ok','当前选择一致'):apply(best.remove,'按建议试算')}</div>
            <p>${trial.remove.length?`在 ${2**trial.remove.length} 种组合中有 ${decision.feasible_count} 种满足约束，含保留全部。${counts}`:'没有勾选候选来源。勾选上方任一来源后，可比较撤权方案。'}</p>
            <div class="wo-stats">
              ${measure('outside_removed_item_days','减少越界','项天')}
              ${measure('optional_lost_item_days','失去可选','项天')}
              ${measure('remaining_conflict_region_days','剩余冲突','区域天')}
            </div>
            <p>只比较不增加必需缺口的组合。${terms}</p>
            <details class="wo-command"><summary>复算建议和保留理由</summary><code>${cli}</code></details>
          </div>
          <div class="wo-reasons">${decision.retained.length?decision.retained.map(reason).join(''):
            `<article><h3>${trial.remove.length?'勾选的来源都能撤回':'尚未选择撤回来源'}</h3>
            <p>${trial.remove.length?'原本满足的必需权限在试撤后仍有来源覆盖。':'本轮没有改变有效范围。'}${ex.prior_item_days?'原有缺口仍须另行处理。':''}未勾选的来源不参与筛选。</p>
            ${!equal(all,trial.remove)?apply(all,'将所有来源纳入试算'):''}</article>`}
          </div>
        </div>
      </section>`;
    }
    function panel(selector) {
      const open=work.querySelector('.wc-command[open]');
      const planOpen=work.querySelector('.wo-command[open]');
      const {t,days,proxy}=table.get(selected);
      if(day===null) day=firstInteresting(days);
      const r=days[day];
      const dates=days.filter(d=>d.lost.length).map(d=>d.d);
      const wrong=days.some((d,i)=>!equal(d.lost,proxy[i].lost));
      const status=dates.length?`有 ${dates.length} 天缺少必需权限，最早 ${short(dates[0])}`:
        ex.prior_item_days?'本次没有新增，已有缺口仍需补齐':'整个任务期都没有新增缺口';
      const boundary=days.filter(d=>d.d>0 && (!equal(d.lost,days[d.d-1].lost)||!equal(d.prior,days[d.d-1].prior)));
      const title=t.remove.length?'试撤 '+t.remove.map(alias).join('、'):'原排期';
      const line=(id,cells)=>`<div class="wc-line"><b>${id}</b>${highlight(cells,day)}</div>`;
      const trend=arr=>arr.map(d=>d.lost.length?{type:'gap',name:'新增 '+d.lost.length+' 项',title:d.lost.length}:
        d.prior.length?{type:'prior',name:'已有缺口 '+d.prior.length+' 项',title:d.prior.length}:
        d.required.length?{type:'kept',name:'覆盖完整'}:{type:'off',name:'当天无任务'});
      work.innerHTML=`<div class="wc-split">
        <section class="jr-panel wc-selection">
          <div class="jr-row"><h2>${ex.id} · ${titles[index]}</h2><button class="jr-link" data-restart>还原方案</button></div>
          <p>${questions[index]}</p>
          <div class="wc-duties">${ex.posts.map(p=>`<div><span>${text(regions[data.rules.duties[p.duty].nationwide?'all':p.region])} · ${text(company.duties[p.duty].title)}</span>
              <small>${times(p)}</small></div>`).join('')}</div>
          <h3>选择候选来源</h3>
          <div class="wc-sources">${all.map(s=>{
            const grants=ex.grants.filter(g=>g.source===s),g=grants[0],on=t.remove.includes(s);
            return `<label class="wc-choice ${on?'chosen':''}"><input type="checkbox" data-source="${s}" ${on?'checked':''}>
              <span><b>G${s} · ${text(company.roles[g.role].title)}</b><small>${text(regions[g.scope])} · ${g.via==='group'?'组成员':'直接授予'} · ${grants.length} 段</small>
              <span class="wc-ranges">${grants.map(p=>`<i>${times(p)}</i>`).join('')}</span></span></label>`;
          }).join('')}</div>
          <p>上方勾选的来源会一起试撤，涵盖任务期内的所有时段。下方建议会再比较这些来源的不同组合。</p>
        </section>
        <section class="jr-panel wc-result" aria-label="逐日复核">
          <div class="jr-row">${flag(dates.length?'amber':'ok',title)}<small>${date(0)} 至 ${date(ex.horizon-1)}</small></div>
          <h2 role="status" tabindex="-1">${status}</h2>
          ${previous?'<button class="jr-link wo-back" data-back>返回刚才的候选组合</button>':''}
          ${metrics(t.today_lost_items,t.last_end_lost_item_days,t.lost_item_days,wrong)}
          <div class="wc-key"><span><i class="live"></i>保留来源</span><span><i class="cut"></i>试撤</span>
            <span><i class="kept"></i>覆盖完整</span><span><i class="gap"></i>新增缺口</span><span><i class="prior"></i>已有缺口</span></div>
          <div class="wc-axis" style="--days:${ex.horizon}" aria-label="按天查看覆盖情况">
            <div class="wc-line wc-dates"><b>${Number(date(0).slice(5,7))} 月</b>${days.map(d=>`<button data-day="${d.d}" aria-label="查看 ${date(d.d)}" aria-pressed="${d.d===day}">${Number(date(d.d).slice(-2))}</button>`).join('')}</div>
            ${all.map(s=>line(alias(s),days.map(d=>!d.live.includes(s)?{type:'off',name:'不在授权期'}:
              t.remove.includes(s)?{type:'cut',name:'计划移除'}:{type:'live',name:'授权保留'}))).join('')}
            ${line('末日法',trend(proxy))}
            ${line('逐日',trend(days))}
          </div>
          <div class="wc-controls"><small>选择上方日期查看字段。格内数字为缺失项数。</small>${boundary.length?
            `<button class="jr-link" data-nextgap>下一处变化 ${icon('next')}</button>`:''}</div>
          <div class="wc-inspect" aria-live="polite">
            <div class="jr-row"><h3>${short(day)} · ${r.posts.length?r.posts.map(([d,a])=>text(regions[a])+' '+text(company.duties[d].title)).join('、'):'当天无任务'}</h3>
            <small>有效来源 · ${r.live.filter(s=>!t.remove.includes(s)).map(alias).join('、')||'无'}</small></div>
            ${detail('新增缺口',listFields(r.lost))}${detail('已有缺口',listFields(r.prior))}
            ${!r.lost.length&&!r.prior.length&&r.required.length?detail('必需项',listFields(r.required)):''}
            ${r.reduced.length?detail('收窄越界',listFields(r.reduced)):''}${r.forgone.length?detail('失去可选',listFields(r.forgone)):''}
          </div>
          <p class="wc-totals">${ex.horizon} 天合计 · 原有缺口 ${ex.prior_item_days} · 收窄越界 ${t.outside_removed_item_days} · 失去可选 ${t.optional_lost_item_days}（项天）</p>
          ${reproduce(('--example '+ex.id+' --remove '+t.remove.join(' ')).trim())}
        </section></div>${decisionPanel(t)}`;
      if(open)work.querySelector('.wc-command').open=true;
      if(planOpen)work.querySelector('.wo-command').open=true;
      focus(selector);
      work.onclick=event=>{
        const btn=event.target.closest('button');
        if(!btn) return;
        let next;
        if(btn.hasAttribute('data-back')){
          ({selected,day,preserve,priority}=previous);
          previous=null;
          update();
          const title=work.querySelector('.wo-panel h2');
          title.scrollIntoView({block:'center'});
          title.focus({preventScroll:true});
          return;
        }
        if(btn.hasAttribute('data-restart')){
          previous=null;
          selected=ex.focus.join('.');day=null;preserve=false;priority=false;next='[data-restart]';
        }else if(btn.hasAttribute('data-combination')){
          previous={selected,day,preserve,priority};
          selected=btn.dataset.combination;
          day=btn.dataset.inspectDay===undefined?null:+btn.dataset.inspectDay;
          update();
          const result=work.querySelector('.wc-result');
          result.scrollIntoView({block:'start'});
          result.querySelector('h2').focus({preventScroll:true});
          return;
        }
        else if(btn.hasAttribute('data-nextgap')){day=boundary.find(x=>x.d>day)?.d??boundary[0].d;next='[data-nextgap]';}
        else if(btn.dataset.day!==undefined){day=+btn.dataset.day;next='[data-day="'+day+'"]';}
        else return;
        update(next);
      };
    }
    function update(next){
      panel(next);
      const suffix=preserve||priority?'~'+Number(preserve)+Number(priority):'';
      route(rootLink+'~'+(selected||'none')+'~'+day+suffix);
    }
    work.onchange=event=>{
      const option=event.target.dataset.policy;
      if(option==='preserve'||option==='priority'){
        if(option==='preserve')preserve=event.target.checked;else priority=event.target.checked;
        update('[data-policy="'+option+'"]');
        return;
      }
      if(event.target.dataset.source===undefined) return;
      previous=null;
      selected=[...work.querySelectorAll('[data-source]:checked')].map(i=>i.dataset.source).join('.');
      day=null;update('[data-source="'+event.target.dataset.source+'"]');
    };
    panel();


    function custom(rows) {
      const heading=['看板任务','G1 · 待撤','G2 · 备用'];
      const presets={'11111.11111.10101':'续期有空档','11111.11111.11000':'备用提前到期',
        '00111.11000.00000':'检查误报','11111.11111.11111':'完整覆盖'};
      function paint(selector) {
        const open=work.querySelector('.wc-command[open]');
      const planOpen=work.querySelector('.wo-command[open]');
        const f=five(...rows);
        const report=totals[f.shape];
        const working=rows.join('.');
        const format=vec=>vec.map((v,i)=>v?short(i):'').filter(Boolean).join('、')||'无';
        const fixed=(i,d)=>i===1&&d===0;
        const finalDay=(i,d)=>i===0&&rows[0][d]==='1'&&!rows[0].replace('1','').includes('1');
        const cells=(arr,fn)=>arr.map((value,d)=>`<span class="wc-bit ${fn(value)}" title="${short(d)}">${value?'3 项':'—'}</span>`).join('');
        work.innerHTML=`<section class="jr-panel wc-custom">
          <div class="jr-row"><h2>撤回 G1 后，哪天需要补授权？</h2>${flag('blue',label[f.shape])}</div>
          <p>华北经营看板共 3 个必需字段。点选每一天调整排期。G1 在首日有效，任务至少保留一天。另一个不受影响的任务覆盖五天。</p>
          <div class="wc-presets">${Object.entries(presets).map(([k,v])=>
            `<button data-preset="${k}" aria-pressed="${k===working}">${v}</button>`).join('')}</div>
          <div class="wc-try">
            <div class="wc-play">
              <div><b>有效日期</b>${Array.from(rows[0],(_,d)=>`<small>${short(d)}</small>`).join('')}</div>
              ${rows.map((s,i)=>`<div class="wc-cells"><b>${heading[i]}</b>${Array.from(s,(v,d)=>{
                const lock=fixed(i,d)||finalDay(i,d);
                const hint=lock?(i?'，首日固定':'，至少保留一个任务日'):'';
                return `<button data-pos="${i}-${d}" aria-pressed="${v==='1'}" aria-label="${heading[i]} ${short(d)}${hint}"
                  ${lock?'disabled':''} title="${short(d)} · ${v==='1'?'生效':'空白'}${hint}">${v==='1'?icon('check'):'+'}</button>`;
              }).join('')}</div>`).join('')}
              <div class="wc-divider"><b>已有缺口</b>${cells(f.prior,v=>v?'prior':'off')}</div>
              <div><b>新增缺口</b>${cells(f.changes,v=>v?'gap':'off')}</div>
              <div><b>末日法推算</b>${cells(f.approx,v=>v?'estimate':'off')}</div>
            </div>
            <div class="wc-judgment" role="status">
              <h3>${f.loss?`新增 ${f.loss} 项天`:'没有新增缺口'}</h3>
              ${detail('新增缺口',format(f.changes))}
              ${detail('已有缺口',format(f.prior))}
              ${detail('末日法',format(f.approx))}
              <p>${!f.loss&&f.guess?'任务与待撤权限没有在这些天同时依赖 G1。推算多报了缺口。':
                f.loss&&!f.guess?'假定授权一直延续到最后一天，漏掉了真实的空档。':
                !equal(f.changes,f.approx)?'两种算法得出的受影响日期不同。':'当前选择中，末日法与逐日核对的新增缺口一致。'}</p>
              <p>这类排期共 ${num(report.schedules)} 种。末日法有 ${num(report.last_end.wrong_windows)} 种日期算错。</p>
            </div>
          </div>
          ${metrics(f.today,f.guess,f.loss,!equal(f.changes,f.approx))}
          ${reproduce('--schedule '+rows.join(' '))}
        </section>`;
        for(const row of evidenceTable.querySelectorAll('[data-group]')) {
          row.classList.toggle('jr-current',row.dataset.group===f.shape);
        }
        if(open)work.querySelector('.wc-command').open=true;
        focus(selector);
      }
      work.onclick=event=>{
        const btn=event.target.closest('button');
        if(!btn||btn.disabled)return;
        let selector;
        if(btn.dataset.pos){
          const [i,d]=btn.dataset.pos.split('-').map(Number);
          rows[i]=rows[i].slice(0,d)+(rows[i][d]==='0'?'1':'0')+rows[i].slice(d+1);
          selector='[data-pos="'+btn.dataset.pos+'"]';
        }else if(btn.dataset.preset){
          rows=btn.dataset.preset.split('.');
          selector='[data-preset="'+btn.dataset.preset+'"]';
        }else return;
        paint(selector);
        route(rootLink+'~'+rows.join('.'));
      };
      paint();
    }
  }
  window.WithdrawalCalendar=Object.freeze({render,five,optionsFor,validateRow});
})();
