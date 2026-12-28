// Fixed schedule replays. All combinatorial counts stay in decimal strings or BigInt.
(() => {
  'use strict';
  const designs=[
    ['重复看板','32 份授权完全相同，留哪一份？','同一个华东看板由 32 个组提供。保留任何一份都能覆盖 10 天，展示时按撤回编号排序。'],
    ['跨区代班','两次华东值班，中间还要去华北','能同时覆盖前后两次华东排期的来源更合适。华北最后两天的缺口原本就有，保留原授权也补不上。'],
    ['经办与复核','复核人还需要经办权限吗？','华北有 32 份复核授权和 32 份经办授权。经办是可选能力，却造成四天职责冲突。切换策略，比较两种取舍。'],
    ['独立日期','能撤掉的看板，都该撤吗？','订单查询贯穿 63 天，另有每天一份的可选看板。每撤一份都会丢失当天的能力，却没有减少任何越界权限。'],
    ['交接窗口','两份授权，能否接上 33 天？','32 份授权从第一天开始，另 32 份持续到最后一天。选择一前一后两份，检查中间有没有断档。'],
    ['轮换备份','备用班次错开一天，会影响撤权吗？','两轮各 32 天。每个来源负责两班，第二轮的备用来源挪后一格。如果同一天的两个来源一起撤掉，就会留下缺口。'],
    ['同段上限','只有 16 份授权，为什么算不完？','16 份不同授权覆盖同一段时间。最后一份处理完之前，这一整段都不能结算。两种顺序都超过了实验上限。'],
    ['轮岗复核','两轮代班后，还要保留哪些经办权限？','每轮前五天在华东，后两天在华北代班。复核与订单跟踪同时进行，最后一天开始前，复核权限就到期了。']
  ];
  const caps=[1,4,8,32,8192];
  const levels=[2,4,8,16,32,64,128,512];
  const sizes=[32,48,64,64,64,64,16,54];
  const format=digits=>BigInt(digits).toLocaleString('en-US');
  const natural=n=>Number.isSafeInteger(n)&&n>=0;
  const sequence=n=>Array.from({length:n},(_,i)=>i+1);
  function expected(i,keep,first) {
    const choices=2n**32n, half=2n**12n-1n;
    if(i===0)return [choices-1n,32n];
    if(i===1)return [half*(half*2n**24n+half**2n),144n];
    if(i===2)return [(choices-1n)*(choices-BigInt(keep)),!keep&&first?32n:1024n];
    if(i===3)return [keep?1n:2n**63n,1n];
    if(i===4){
      let feasible=0n;
      for(let k=1n;k<=32n;k++) feasible+=2n**(k-1n)*(choices-2n**(32n-k));
      return [feasible,32n*33n/2n];
    }
    if(i===5){
      let a=2n,b=1n;
      for(let k=0;k<64;k++)[a,b]=[b,a+b];
      return [a,2n];
    }
    if(i===7)return [keep?5n**10n*2n**4n:2n**13n*6n**10n*3n**4n,1n];
    return null;
  }
  function validate(study) {
    const known=s=>s.status==='limit'?s.reason==='states'&&s.observed===8193&&s.limit===8192:
      s.status==='exact'&&natural(s.peak_states)&&s.peak_states>0&&s.peak_states<=8192&&
      natural(s.transitions)&&natural(s.interval_evaluations);
    const decision=(i,r,p,j)=>{
      const c=p.choice,keep=j>1,first=!!(j%2);
      if(p.conflicts_first!==first||p.preserve_optional!==keep||!known(p.source)||!known(p.min_open))return false;
      if(i===6)return c===null&&p.source.status==='limit'&&p.min_open.status==='limit';
      if(p.min_open.status!=='exact'||!natural(p.min_open.order_checks)||!natural(p.min_open.peak_open))return false;
      const [count,ties]=expected(i,keep,first);
      const metrics=[r.prior_item_days,c.outside_removed_item_days,c.optional_lost_item_days,c.remaining_conflict_region_days];
      if(c.feasible_count!==String(count)||c.optimal_count!==String(ties)||!metrics.every(natural)||
          c.remove_count!==c.remove.length||!c.remove.every((id,k)=>natural(id)&&id>(c.remove[k-1]||0)&&id<=r.sources)||
          (keep&&c.optional_lost_item_days))return false;
      if(i===4&&c.remove.join()!==sequence(64).filter(n=>n!==32&&n!==64).join())return false;
      if(i===7)return p.last_maker_loss===6&&p.days.length===14&&p.days.every(d=>d.length===4&&d.every(natural))&&
        metrics.every((m,k)=>m===p.days.reduce((s,d)=>s+d[k],0));
      return true;
    };
    return study.examples.length===8&&study.examples.every((r,i)=>r.id==='D0'+(i+1)&&r.sources===sizes[i]&&
      r.subsets===String(2n**BigInt(r.sources))&&natural(r.horizon)&&r.plans.length===4&&
      r.plans.every((p,j)=>decision(i,r,p,j))) && study.panels.length===2&&study.panels.every(p=>{
        const t=p.totals;
        return p.records===520&&t.decisions===8*p.records&&[t.lower,t.same,t.higher].every(natural)&&
          t.lower+t.same+t.higher===t.decisions&&p.budgets.length===levels.length&&
          p.budgets.every((b,i)=>b.cap===levels[i]&&[b.both,b.source_only,b.ordered_only,b.neither].every(natural)&&
            b.both+b.source_only+b.ordered_only+b.neither===t.decisions);
      });
  }
  function ranges(ids) {
    const groups=[];
    for(const id of ids) {
      const last=groups.at(-1);
      if(last&&last[1]===id-1)last[1]=id;
      else groups.push([id,id]);
    }
    return groups.map(([a,b])=>'G'+a+(a===b?'':'–G'+b)).join('、')||'无';
  }
  const pill=(value,name,active)=>`<button type="button" data-scale="${value}" aria-pressed="${active}">${name}</button>`;
  const metric=(name,value,unit='')=>`<div><dt>${name}</dt><dd>${value}<small>${unit}</small></dd></div>`;
  const budget=(cap,items,name)=>`<div class="ws-picker" role="group" aria-label="${name}">${items.map(n=>pill(n,format(n),cap===n)).join('')}</div>`;
  function render({work,raw,study,bad,route,num,short,flag}) {
    const [id='D08',bits='00',level='8192',edges='32.32']=raw;
    if(raw.length>4||!/^D0[1-8]$/.test(id)||!/^[01]{2}$/.test(bits)||!caps.map(String).includes(level)||
       (raw.length===4&&id!=='D05')||!/^(?:[1-9]|[12]\d|3[0-2])\.(?:[1-9]|[12]\d|3[0-2])$/.test(edges))return bad();
    const index=Number(id.slice(1))-1;
    const r=study.examples[index],[,title,context]=designs[index];
    let keep=bits[0]==='1',first=bits[1]==='1',cap=Number(level),paused=8,day=13;
    let [end,start]=edges.split('.').map(Number);
    const current=()=>r.plans[Number(keep)*2+Number(first)];
    const fits=m=>m.status==='exact'&&m.peak_states<=cap;
    const path=()=> '#joint/calendar~scale~'+id+'~'+Number(keep)+Number(first)+'~'+cap+(index===4?'~'+end+'.'+start:'');
    work.innerHTML=`<section class="jr-panel ws-study">
      <div class="ws-top"><div><small class="ws-id">${id}　/　${r.sources} 个来源 · ${r.horizon} 天</small>
      <h2>${title}</h2></div>
      <label class="ws-switch">切换排期<select data-design aria-label="选择多来源排期">
        ${[7,4,5,6,2,3,1,0].map(i=>`<option value="D0${i+1}" ${i===index?'selected':''}>D0${i+1}　${designs[i][0]}</option>`).join('')}
      </select></label></div><p>${context}</p>
      <div class="ws-settings">
        <div class="ws-switches">
          <label><input type="checkbox" data-keep ${keep?'checked':''}>保住可选权限</label>
          <label><input type="checkbox" data-first ${first?'checked':''}>优先消除职责冲突</label>
        </div>
        <div class="ws-cap"><span>每层状态上限</span>${budget(cap,caps,'每层状态上限')}</div>
      </div>
      <div class="ws-live" aria-live="polite"></div>
    </section>
    <div class="ws-evidence"></div>
    <details class="jr-panel ws-panel"><summary>调整计算顺序，总能节约空间吗？</summary><div class="ws-paired"></div></details>
    <div class="jr-foot"><p>固定合成排班。每份授权独立选择保留或移除，其他员工不受影响。这里只核对持有的权限，无法证明任务本身合理。页面回放 Python 实测结果，不会提交撤权。</p></div>`;
    const get=sel=>work.querySelector(sel);
    function cost(data,label){
      const exact=fits(data);
      return `<div class="ws-method">
        <h3>${label}</h3>
        <div>${exact?`<b>${num(data.peak_states)}</b> 个峰值状态`:`<b class="ws-limit">超过 ${num(cap)}</b> 个状态`}</div>
        <p>${exact?`尝试 ${num(data.transitions)} 个分支，结算 ${num(data.interval_evaluations)} 段次`:
          `尝试保留第 ${num(cap+1)} 个状态时停止，不给建议`}</p>
        ${exact&&data.order_checks?`<p>额外比较 ${num(data.order_checks)} 次候选顺序</p>`:''}
      </div>`;
    }
    function explain(c) {
      if(index===7)return keep?'可选权限受保护。华北代班仍要保留看板，复核和经办继续重叠。':
        first?'为分开两项职责，前 13 天撤回经办。最后一天还要靠它完成对账。':'每天撤掉订单管理，保留查询。华北代班会失去部分看板能力，前 13 天仍有经办与复核重叠。';
      if(index===5)return '两组交替的保留方式都能覆盖全部班次。先按编号撤回前 32 份，保留后 32 份，原始编号不变。';
      if(index===4)return '前一份结束时，后一份必须已经开始。对每个结束位置，可选的起点依次有 1 至 32 个，共 528 种。';
      if(index===3)return keep?'每天都要保住看板能力，只有保留全部这一种可行选择。':'没有越界收益时先减少可选损失。即使大量组合都可行，按当前策略也应全部保留。';
      if(index===2)return c.remaining_conflict_region_days?'保留一份经办和一份复核。切换到优先消除职责冲突且允许失去可选权限，可以撤掉所有经办。':'撤掉全部经办，保留一份复核。原来四天的职责冲突消失，同时损失 12 项天可选能力。';
      return index===1?'一份覆盖两次华东值班，一份负责华北代班。原有的 6 项天缺口仍要另行解决。':'各来源提供相同权限。展示的一组按撤回编号升序最先出现，其余并列方案等价。';
    }
    function command(p){
      return `<details class="wc-command"><summary>在本机复算两种顺序</summary>
        <p>两条命令使用相同的来源、目标和上限。超过上限时返回 2，仅报告停止原因。</p>
        ${['source','min_open'].map(order=>`<code>python3.12 -ISB research/withdrawal_calendar/compact/order/run.py --example ${r.id} --order ${order} --max-states ${cap}${p.preserve_optional?' --preserve-optional':''}${p.conflicts_first?' --conflicts-first':''}</code>`).join('')}
      </details>`;
    }
    function result(c) {
      const kept=sequence(r.sources).filter(i=>!c.remove.includes(i));
      return `<section class="ws-result">
        <div class="jr-row"><h3>${c.remove_count===0?'建议全部保留':`建议撤回 ${c.remove_count} 份，保留 ${kept.length} 份`}</h3>${flag('ok','无新增必需缺口')}</div>
        <p>${explain(c)}</p>
        <dl class="ws-stats">
          ${metric('减少越界',c.outside_removed_item_days,'项天')}
          ${metric('损失可选',c.optional_lost_item_days,'项天')}
          ${metric('剩余职责冲突',c.remaining_conflict_region_days,'区天')}
          ${metric('原有缺口',r.prior_item_days,'项天')}
        </dl>
        <dl class="ws-paths">${metric('建议撤回',ranges(c.remove))}${metric('保留来源',ranges(kept))}</dl>
      </section>`;
    }

    function rotation(p) {
      return `<div class="ws-rotation"><div class="jr-row"><h3>按天核对轮岗</h3><small>选择日期，查看哪一项发生变化</small></div>
        <div class="ws-days" role="group" aria-label="轮岗日期">${p.days.map((d,i)=>
          `<button data-daycheck="${i}" aria-pressed="${day===i}" aria-label="${short(i)} ${i%7<5?'华东':'华北'}，职责冲突 ${d[3]}，原有缺口 ${d[0]}">
            <span>${short(i)}</span><b>${i%7<5?'华东':'华北'}</b>
            <i class="${d[0]?'prior':d[3]?'conflict':'clear'}">${d[0]?'缺口':d[3]?'冲突':'分离'}</i></button>`).join('')}
        </div><div class="ws-specific"></div>
        <a class="ws-compare" href="schedule.html#P008-G16">G16 能用另一份授权替代吗？<span>查看保护可选权限时的复核单 →</span></a>
      </div>`;
    }
    function dayDetail(){
      const p=current(),[prior,excess,loss,conflicts]=p.days[day];
      get('.ws-specific').innerHTML=`<b>${short(day)}　${day%7<5?'华东':'华北代班'}</b>
        <p>当天减少 ${excess} 项越界权限，失去 ${loss} 项可选能力。${conflicts?'同一地区仍可经办与复核。':'经办与复核没有重叠。'}
        ${prior?`复核提前结束，原有 ${prior} 项缺口。若再撤 G16，还会新增 ${p.last_maker_loss} 项对账缺口。`:'没有新增必需缺口。'}</p>`;
    }
    function handoff(){
      const options=(head,value)=>sequence(32).map(i=>`<option value="${i}" ${value===i?'selected':''}>G${head?i:i+32} · ${short(head?i-1:i)}</option>`).join('');
      return `<div class="ws-handoff"><div class="jr-row"><h3>只保留两份，自己试一次</h3>
        <button data-example class="jr-link">${start>end?'对齐交接日':'试试断档'}</button></div>
        <div class="ws-edges"><label>前一份最后有效日<select data-edge="end">${options(true,end)}</select></label>
        <label>后一份首个有效日<select data-edge="start">${options(false,start)}</select></label></div>
        <div class="ws-bars"></div><div class="ws-specific"></div></div>`;
    }
    function handoffDetail(){
      const strip=(name,left,right,kind)=>`<div><b>${name}</b><div class="ws-track"><i class="${kind}" style="grid-column:${left+1} / ${right+1}"></i></div></div>`;
      const gap=start-end;
      get('.ws-bars').innerHTML=`<div><b>日期</b><div class="ws-axis">${[0,8,16,24,32].map(i=>`<span>${short(i)}</span>`).join('')}</div></div>
        ${strip('G'+end,0,end,'prefix')}${strip('G'+(32+start),start,33,'suffix')}
        ${gap>0?strip('断档',end,start,'gap'):gap<0?strip('重叠',start,end,'overlap'):''}`;
      const desc=gap>0?`${short(end)} 至 ${short(start-1)} 没有看板权限`:gap===0?'前一天结束，次日接手':`两份授权重叠 ${-gap} 天`;
      get('.ws-specific').innerHTML=`<b>${gap>0?`缺少 ${gap} 天覆盖`:'连续覆盖 33 天'}</b>
        <p>${desc}。${gap>0?'这组不能采用，试着提前后一份的开始日期。':'这是一组并列最优方案。'} 下方始终展示按原编号选择的推荐方案。</p>`;
    }
    function showDecision(){
      const p=current(),available=fits(p.source)||fits(p.min_open);
      const c=available?p.choice:null;
      get('.ws-live').innerHTML=available?
        `${index===4?handoff():''}${result(c)}${index===7?rotation(p):''}`:
        `<div class="ws-refuse" role="status"><h3>两种顺序都超出上限，无法给出建议</h3>
          <p>本次没有完整比较所有可行方案，不能据此断定无解。${index===6?'需要独立核查任务与范围。':'调高每层状态上限可重新查看。'}</p></div>`;
      if(available&&index===4)handoffDetail();
      if(available&&index===7)dayDetail();
      get('.ws-evidence').innerHTML=`<section class="jr-panel ws-methods">
          <div class="jr-row"><h2>同一份排期，两种处理顺序</h2>${flag('blue','上限 '+num(cap)+' 个状态')}</div>
          <p>把能带来相同权限的来源合并处理。每段排期的最后一个来源确定后，立即核算这一段。第二种顺序优先处理不可替代的来源，再尽量少留下待结算的区间。</p>
          <div class="ws-costs">${cost(p.source,'按来源编号处理')}${cost(p.min_open,'尽量先结算完整区间')}</div>
          <dl class="ws-totals">${metric('全部组合',format(r.subsets))}${metric('可行组合',c?format(c.feasible_count):'未知')}${metric('并列最优',c?format(c.optimal_count):'未知')}</dl>
          <p>上限针对每一层同时保留的不同状态。可行组合必须保住已经具备的必需能力。${keep?'本次还必须保住可选权限。':''}
          ${first?'先比较剩余职责冲突，再':'依次'}比较减少的越界权限、损失的可选能力和撤回份数。并列时按撤回编号排序。</p>
          <p>一种操作、字段、区域的组合持续一天记作一项天。同一区域在同一天存在职责冲突记作一区天。分支和区间按实际处理次数累计，不能据此推算响应时间。</p>
          ${command(p)}</section>`;
    }
    function paired(){
      const sum=(field,part)=>study.panels.reduce((s,p)=>s+part(p)[field],0);
      const total=k=>sum(k,p=>p.totals),count=k=>sum(k,p=>p.budgets.find(r=>r.cap===paused));
      const entries=[['双方算完','both'],['仅按编号','source_only'],['仅先结算','ordered_only'],['双方都超限','neither']];
      get('.ws-paired').innerHTML=`<p>两批各 520 份合成排期，每份查看两个候选范围和四种策略。${num(total('decisions'))} 次比较均与穷举结果一致。
        相比按编号处理，先结算的峰值状态数在 ${num(total('lower'))} 次里更少，${num(total('higher'))} 次里更多，${num(total('same'))} 次里相同。</p>
        <div class="ws-mixed-cap"><b>对照上限</b>${budget(paused,levels,'对照上限')}</div>
        <dl class="ws-stats">${entries.map(([name,k])=>metric(name,num(count(k)),'次')).join('')}</dl>
        <p>这一组按实测峰值回算预算，独立于上方的排期选择。每份排期含 3 至 9 个来源，同一排期的比较有重叠。统计反映计算空间，不能换算为企业命中率。</p>
        <code>python3.12 -ISB research/withdrawal_calendar/compact/order/mixed.py --check</code>`;
    }
    function refresh(){
      showDecision();
      route(path());
    }
    work.addEventListener('change',event=>{
      const target=event.target;
      if(target.matches('[data-design]')){
        location.hash='#joint/calendar~scale~'+target.value+'~00';
      } else if(target.matches('[data-edge]')){
        if(target.dataset.edge==='end')end=Number(target.value);
        else start=Number(target.value);
        handoffDetail();
        get('[data-example]').textContent=start>end?'对齐交接日':'试试断档';
        route(path());
      } else if(target.matches('[data-keep],[data-first]')){
        keep=get('[data-keep]').checked;
        first=get('[data-first]').checked;
        refresh();
      }
    });
    work.addEventListener('click',event=>{
      const b=event.target.closest('button');
      if(!b)return;
      if(b.matches('[data-scale]')){
        const n=Number(b.dataset.scale);
        if(b.closest('.ws-paired')){
          paused=n;paired();
          get('.ws-paired [aria-pressed="true"]').focus({preventScroll:true});
        } else {
          cap=n;
          get('.ws-cap').querySelectorAll('button').forEach(t=>t.setAttribute('aria-pressed',String(t===b)));
          refresh();
        }
      } else if(b.matches('[data-daycheck]')){
        day=Number(b.dataset.daycheck);
        get('.ws-days').querySelectorAll('button').forEach(t=>t.setAttribute('aria-pressed',String(t===b)));
        dayDetail();
      } else if(b.matches('[data-example]')){
        if(start>end)start=end;
        else {end=11;start=19;}
        refresh();
        get('[data-example]').focus({preventScroll:true});
      }
    });
    showDecision();
    paired();
  }
  window.WithdrawalScale=Object.freeze({render,validate});
})();
