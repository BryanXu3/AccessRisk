/* Two people keep their duties as one shared role changes. Local evidence only. */
(() => {
  'use strict';
  const people=['A','B'],employee={A:'甲',B:'乙'};
  const fields=['订单号','客户大区','手机尾号','订单状态','工单状态','服务名称','控制列'];
  const names=['华东','华南','华西','华北'];
  const wants={A:[0,3],B:[1]};
  const statuses={V:'可读',D:'拒绝',F:'0 行'};
  const labels={
    'G.rows=none':'清空共享组区域','G.rows=east':'共享组改到华东',
    'G.rows=east+north':'共享组改到华东、华北','B.in_G=no':'乙退出共享组',
    'A.in_G=no':'甲退出共享组','A.rows=east+north':'甲直授华东、华北','A.cols=six':'甲直授六列'
  };
  const routeNames=[
    ['clear-first','清空组范围，再改甲'],['scope-first','先改甲，再清空组范围'],
    ['group-first','先改共享组，再让乙退出'],['leave-first','乙先退出，再改共享组'],
    ['both-first','组扩至两区，再让乙退出'],['leave-both','乙先退出，组再扩至两区'],
    ['a-scf','甲 · 区域、列、退组'],['a-sfc','甲 · 区域、退组、列'],
    ['a-csf','甲 · 列、区域、退组'],['a-cfs','甲 · 列、退组、区域'],
    ['a-fsc','甲 · 退组、区域、列'],['a-fcs','甲 · 退组、列、区域'],
    ['commit-group','提交 · 先改组'],['commit-leave','提交 · 乙先退组'],
    ['rollback-group','回滚 · 先改组'],['rollback-leave','回滚 · 乙先退组']
  ];
  const initial={'G.rows':'south','G.cols':'six','A.rows':'north','A.cols':'pair',
    'B.rows':'south','B.cols':'six','A.in_G':'yes','B.in_G':'yes'};
  const assert=condition=>{if(!condition)throw Error('Inconsistent multi-reader evidence')};
  const same=(a,b)=>Array.isArray(a)&&a.length===b.length&&a.every((v,i)=>v===b[i]);
  const template=key=>[key==='six',true,true,...Array(3).fill(key==='six'),false];
  const required=(person,i)=>i%7!==6&&wants[person].includes(Math.floor(i/7));
  function verify(bundle){
    const d=bundle.team,g=bundle.grid;
    assert(d.schema==='two-reader-replay/1'&&d.synthetic===true&&d.postgres===g.postgres);
    assert(same(d.columns,g.columns)&&same(d.regions,g.regions));
    assert(d.separate.length===12&&d.transactions.length===4&&d.samples.length===15);
    const used=new Set();
    let checks=0,masks=0,locks=0,filtered=0;
    function inspect(index,changes){
      assert(Number.isInteger(index)&&index>=0&&index<d.samples.length);
      checks++;used.add(index);
      const sample=d.samples[index],values={...initial,...Object.fromEntries(changes.map(item=>item.split('=')))};
      for(const role of ['A','B','G']){
        const [scope,cols]=sample.roles[role];
        assert(scope===values[role+'.rows']&&same(cols,template(values[role+'.cols'])));
      }
      for(const p of people){
        const r=sample.readers[p],inGroup=values[p+'.in_G']==='yes';
        const rows=values[p+'.rows'].split('+').concat(inGroup?values['G.rows'].split('+'):[]);
        const flags=template(inGroup?'six':values[p+'.cols']);
        const rowCode=d.regions.reduce((n,area,i)=>n+(rows.includes(area)?1<<i:0),0);
        const code=rowCode+(flags[0]?496:32);
        assert(r.member===inGroup&&same(r.columns,flags)&&r.cells===g.cells[code]);
        assert(same(r.mask_verified,d.regions.filter((_,i)=>r.cells[i*7+2]==='V')));
        masks+=r.mask_verified.length;
      }
    }
    const order=['cs','sc','gb','bg','wb','bw','slf','sfl','lsf','lfs','fsl','fls','gb','bg','gb','bg'];
    const edits={c:'G.rows=none',s:'A.rows=east+north',g:'G.rows=east',b:'B.in_G=no',
      w:'G.rows=east+north',l:'A.cols=six',f:'A.in_G=no'};
    const routes=d.separate.concat(d.transactions);
    const losses=[0,0],gains=[0,0];
    routes.forEach((route,i)=>{
      assert(same(route.actions,Array.from(order[i],key=>edits[key])));
      if(i<12){
        const mode=Number(i>=6);
        assert(route.mode===(mode?'personal_A_only':'joint')&&route.states.length===route.actions.length+1);
        let expansion=false,loss=false;
        route.states.forEach((index,j)=>{
          inspect(index,route.actions.slice(0,j));
          const now=d.samples[index],prev=d.samples[route.states[j?j-1:0]];
          const {extra,missing,gained,lost}=compare(now,prev);
          if(j===route.actions.length)assert(extra+missing===0);
          expansion ||= gained>0;
          loss ||= lost>0;
        });
        gains[mode]+=Number(expansion);
        losses[mode]+=Number(loss);
      }else{
        const end=i<14?'commit':'rollback';
        assert(route.outcome===end&&route.pending.length===2);
        inspect(route.before,[]);
        inspect(route.after,end==='commit'?route.actions:[]);
        route.pending.forEach((state,j)=>{
          const locked=route.actions.slice(0,j+1).includes('G.rows=east');
          assert(same(state.writer_table_locks,locked?['AccessExclusiveLock']:[]));
          for(const p of people){
            const r=state.readers[p];
            assert(r.member===true&&r['east.service']===(locked?'55P03':'F'));
            if(locked)locks++;else filtered++;
          }
        });
      }
    });
    const t=d.summary;
    assert(used.size===d.samples.length&&checks===50&&masks===153&&same(losses,[0,3])&&same(gains,[2,0]));
    assert(t.full_checkpoints===checks&&t.cell_probes===56*checks&&t.verified_masks===masks&&t.separate_orders===12);
    assert(t.orders_with_loss===3&&t.orders_with_expansion===2&&t.safe_joint===4&&t.safe_personal_A_only===3);
    assert(t.atomic_commit===2&&t.atomic_rollback===2&&t.pending_east_service['55P03']===locks&&t.pending_east_service.F===filtered);
    return routes;
  }

  function compare(now,prev){
    const result={extra:0,missing:0,gained:0,lost:0};
    for(const p of people){
      const here=now.readers[p].cells,old=prev.readers[p].cells;
      for(let i=0;i<28;i++){
        if(required(p,i)&&here[i]!=='V'){
          result.missing++;
          if(old[i]==='V')result.lost++;
        }else if(!required(p,i)&&here[i]==='V'){
          result.extra++;
          if(old[i]!=='V')result.gained++;
        }
      }
    }
    return result;
  }

  function checkpoint(data,route,step){
    const tx=!!route.outcome;
    if(tx&&(step===1||step===2)){
      const pending=route.pending[step-1];
      return {type:pending.writer_table_locks.length?'lock':'filtered',pending};
    }
    const now=data.samples[tx?(step?route.after:route.before):route.states[step]];
    const prev=data.samples[tx?route.before:route.states[Math.max(0,step-1)]];
    const diff=compare(now,prev);
    const oldLoss=compare(now,data.samples[tx?route.before:route.states[0]]).lost;
    const type=diff.gained?'expand':(diff.lost||oldLoss)?'loss':diff.missing+diff.extra?'hold':'ok';
    return {type,now,prev,oldLoss,...diff};
  }

  function message(s,step,route){
    if(s.type==='lock')return ['等待超时','两名员工都在等写事务释放表锁','只探测华东的服务名称。两次查询均超时，无法判断完整可读范围。'];
    if(s.type==='filtered')return ['查询完成','两人查询华东服务均为 0 行','退组尚未提交，两名读者仍看到原成员关系。这里仅探测一个字段。'];
    if(!step)return ['初始偏差','甲能读 12 项，仍有 6 项开错区域','华北六列符合需要。甲缺华东六列，却从共享组多拿到华南六列。乙的华南权限完整。'];
    if(s.type==='expand')return ['临时多开','乙临时多了 '+s.gained+' 项读取权限','甲的权限已经符合岗位。乙仍在组内，除华南外又能读取'+(s.gained===12?'华东和华北':'华东')+'。只验收甲会漏掉这次扩权。'];
    if(s.type==='loss'&&!s.lost)return ['影响持续','甲仍失去原有的 '+s.oldLoss+' 项必要读取','甲能查到新区域的两列，但退组后缺少的原有权限还没有补齐。'];
    if(s.type==='loss')return ['工作受阻','甲在这一步失去 '+s.lost+' 项必要读取','退组后，甲的直接授权仅含客户大区和手机尾号。原来随组可读的其余列需要补开。'];
    if(s.type==='ok')return ['两人均匹配',route.outcome?'提交后，两人的权限都已到位':'两人的可读范围都符合岗位','甲可读华东、华北各六列。乙只读华南六列。结束时核对一致，仍需回看执行中间的状态。'];
    if(route.outcome==='rollback')return ['已回滚','两人恢复原来的授权','回滚撤销了本次改动。甲原有的华南多开和华东缺口都还在。'];
    if(route.actions[step-1]==='B.in_G=no')return ['乙未受影响','乙离组后仍保留华南六列','乙的直接授权足以覆盖工作。现在修改共享组，不会把甲需要的区域一并给乙。'];
    return ['仍需调整',s.missing?'甲还缺 '+s.missing+' 项必要读取':'甲仍可额外读取华南六列','这一步没有新增越权，也没有丢失原有的必要读取。按顺序继续核对剩余差异。'];
  }

  const pair=['group-first','leave-first'].map(key=>routeNames.findIndex(([slug])=>slug===key));
  const readable=(sample,p,area)=>sample.readers[p].cells.slice(area*7,area*7+7).split('V').length-1;
  // Only compare committed samples. A pending transaction has no complete grid.
  function pairedEvidence(d){
    const [first,other]=pair.map(i=>d.separate[i].states);
    assert(first[0]===other[0]&&first[2]===other[2]);
    const temporary=d.columns.filter((_,c)=>{
      const visible=index=>d.samples[index].readers.B.cells[c]==='V';
      return !required('B',c)&&visible(first[1])&&!other.some(visible);
    });
    assert(same(temporary,d.columns.slice(0,6)));
    return temporary;
  }
  function sideBySide(d,choices,column,active,step){
    const c=d.columns.indexOf(column);
    const stages=['调整前','第 1 步','第 2 步'];
    function result(i,n){
      const sample=d.samples[d.separate[i].states[n]],code=sample.readers.B.cells[c];
      const areas=people.map(p=>names.filter((_,k)=>readable(sample,p,k)>0).join('、'));
      const label=`${routeNames[i][1]}，${stages[n]}，甲可读${areas[0]}，乙可读${areas[1]}，乙的华东${fields[c]}${statuses[code]}，查看这次查询`;
      return `<td><button type="button" data-team-check="${routeNames[i][0]}~${n}" data-code="${code}"
        aria-pressed="${i===active&&n===step}" aria-controls="gt-probes" aria-label="${label}">
        ${people.map((p,k)=>`<span><b>${employee[p]}</b>${areas[k]}</span>`).join('')}
        <strong>${statuses[code]} <span aria-hidden="true">↘</span></strong>
      </button></td>`;
    }
    return `<div class="ga-split"><div>
      <h2 id="gt-pair-title">先改组，乙可临时读取华东 ${choices.length} 个字段</h2>
      <p>甲应读华东、华北，乙只需华南，每区六列。</p>
      </div><label>核对乙在华东的<select id="gt-field" class="g-select">
        ${choices.map(key=>`<option value="${key}"${key===column?' selected':''}>${fields[d.columns.indexOf(key)]}</option>`).join('')}
      </select></label></div>
      <table aria-label="两次逐步提交后，甲乙的可读区域和乙的华东${fields[c]}查询结果">
        <thead><tr><th scope="col">逐步提交</th><th scope="col">先改组 → 乙退组</th><th scope="col">乙退组 → 再改组</th></tr></thead>
        <tbody>${stages.map((stage,n)=>`<tr><th scope="row">${stage}</th>${pair.map(i=>result(i,n)).join('')}</tr>`).join('')}</tbody>
      </table>
      <div class="ga-split"><p>两条路径的终点相同。乙先退组也能凭直接授权读华南，甲到第二步才补齐华东。</p>
        <span>选择任一格，核对已记录的查询结果</span></div>`;
  }

  function details(d,now,column){
    return `<details id="gt-probes"><summary>核对全部 56 次查询</summary>
      <p>每人各查四个区域、七个字段。0 行表示查询成功但没有返回记录。“拒绝”表示查询权限不足。</p>
      <div class="gt-tables">${people.map(p=>{
        const r=now.readers[p],checked=r.mask_verified.map(area=>names[d.regions.indexOf(area)]);
        return `<table>
          <caption>${employee[p]} · ${r.member?'仍在共享组':'已退组'}</caption>
          <thead><tr><th scope="col">订单字段</th>${names.map(n=>`<th scope="col">${n}</th>`).join('')}</tr></thead>
          <tbody>${d.columns.map((name,c)=>`<tr><th scope="row">${fields[c]}</th>
            ${d.regions.map((area,k)=>{
              const i=k*7+c,state=r.cells[i],want=required(p,i);
              const mark=want!==(state==='V')?'flagged':state==='V'?'within':'';
              const picked=p==='B'&&area==='east'&&name===column;
              const focus=picked?`tabindex="-1" aria-label="乙，华东，${fields[c]}，${statuses[state]}"`:'';
              return `<td class="${mark}${picked?' gt-picked':''}" data-team-cell="${p}-${area}-${name}" data-code="${state}" ${focus}>${statuses[state]}</td>`;
            }).join('')}</tr>`).join('')}</tbody>
          <tfoot><tr><td colspan="5">手机尾号已核实　${checked.join('、')}</td></tr></tfoot></table>`;
      }).join('')}</div>
      ${column?`<div class="ga-split gt-selected"><span>乙 · <code>east.${column}</code></span>
        <button type="button" class="gt-back">回到对照 ↑</button></div>`:''}</details>`;
  }

  function matrix(d,s,column){
    return `<div class="gt-grid" aria-label="两人实际读取与岗位要求">
      <div class="gt-row gt-head"><span>实际可读</span>${names.map(n=>`<span>${n}</span>`).join('')}</div>
      ${people.map(p=>`<div class="gt-row">
        <div class="gt-who"><b>员工${employee[p]}</b><small>${s.now.readers[p].member?'组内':'已退组'}</small></div>
        ${d.regions.map((region,i)=>{
          const n=readable(s.now,p,i),change=n-readable(s.prev,p,i),target=wants[p].includes(i)?6:0;
          const mode=n>target?'extra':n<target?'missing':n?'match':'clear';
          const word=n>target?'多开 '+n:n<target?'缺 '+(target-n):n?'符合':'无需';
          const label=employee[p]+'，'+names[i]+'，应读 '+target+' 项，实读 '+n+' 项，与上次相比变化 '+change+' 项';
          return `<div class="gt-area ${mode}" data-team-area="${p}-${region}" data-count="${n}" aria-label="${label}" role="img">
              <b>${n}</b><span>${word}</span>
            </div>`;
        }).join('')}</div>`).join('')}
    </div>
    <div class="gt-note">每项代表一个区域中的一个字段。甲需要华东、华北各六列，乙只需要华南六列。控制列均不在岗位范围内。</div>
    ${details(d,s.now,column)}`;
  }
  function observation(s){
    const lock=s.type==='lock';
    return `<div class="gt-wait">
      <div class="ga-split"><h3>事务内观察</h3><code>east.service</code></div>
      <div>${people.map(p=>{
        const k=s.pending.readers[p]['east.service'];
        return `<section data-team-pending="${p}" data-code="${k}"><span>员工${employee[p]}</span>
          <b>${k==='F'?'0 行':'等待超时'}</b><small>${k==='F'?'查询已完成':'SQLSTATE 55P03'}</small></section>`;
      }).join('')}</div>
      <p>${lock?'此刻写方持有 <code>AccessExclusiveLock</code>。读取端的等锁上限为 100 毫秒。等待超时没有返回权限判定。':'此刻写方没有持有观测表的排他锁。两位读者都能执行这次查询，均未取得华东记录。'}</p>
      <p>事务结束后再完整复查 56 个字段与区域组合。</p></div>`;
  }
  function proof(d){
    const t=d.summary;
    return `<details class="g-panel ga-method gt-method">
      <summary>实验设计与复现命令</summary>
      <p>所有路径分别从同一个初始配置出发。甲直接拥有华北两列，乙直接拥有华南六列。两人都属于开放华南六列的共享组。行策略与列权限可以分别合并，甲一开始也能读华北六列。</p>
      <p>在这个合成环境中，逐步提交的 ${t.separate_orders} 条顺序包括 6 条联合调整和 6 条仅改甲的调整。联合调整有 ${t.orders_with_expansion} 条给乙临时扩权，仅改甲有 ${t.orders_with_loss} 条让甲丢失工作所需权限。每步与上一步比较，已存在的偏差另计。</p>
      <p>另取两条顺序各做一次整体提交和回滚。共 ${t.full_checkpoints} 个完整检查点，实测 ${t.cell_probes.toLocaleString('en-US')} 次字段查询、${t.verified_masks} 次尾号校验。事务内单独查华东服务名称 16 次，其中 ${t.pending_east_service['55P03']} 次超时、${t.pending_east_service.F} 次零行。可读取表示当时探针成功，不代表员工访问过数据。</p>
      <code>python3.12 -ISB research/grant_reconciliation/shared/verify_live.py</code>
      <h3>能自动选择顺序吗？</h3>
      <p>把记录整理成 15 个配置、22 条有向变更。若指定共享组改到华东且乙退组，两种顺序都能到达同一终点。逐步检查时，规划器选择让乙先退出，避免临时多开六项。</p>
      <p>离线工具只在明确提供的变更图内搜索。缺证、超出预算和无可行路径分开报告，工具不会执行变更。</p>
      <code>python3.12 -ISB research/grant_reconciliation/shared/planner/run.py --case one_goal</code>
      <a class="g-link" href="https://github.com/BryanXu3/AccessRisk/tree/main/research/grant_reconciliation/shared" target="_blank" rel="noopener noreferrer">查看实验、数据与 PostgreSQL 复现步骤 ↗</a>
    </details>`;
  }

  window.renderGrantTeam=(main,bundle,token,sync,tabs)=>{
    const routes=verify(bundle),d=bundle.team;
    const match=/^team~([a-z-]+)~([0-3])(?:\?cell=east\.([a-z_]+))?$/.exec(token);
    assert(match);
    let i=routeNames.findIndex(t=>t[0]===match[1]),step=Number(match[2]);
    assert(i>=0&&step<(routes[i].states?.length||4));
    const choices=pairedEvidence(d);
    let column=match[3]||'service';
    assert(!match[3]||pair.includes(i)&&choices.includes(column));
    const groups=[['联合调整',0,6],['仅修改甲',6,12],['合并到同一事务',12,16]];
    const swaps=[1,0,3,2,5,4,11,9,10,7,8,6,13,12,15,14];
    document.title='共享组调整 · 授权验收 · Access Risk';
    main.innerHTML=`<div class="g-page-top"><div><h1>调整共享组，谁会受影响？</h1>
      <p>PostgreSQL ${d.postgres} · 两个独立读者 · 合成订单</p></div>
      <select aria-label="选择调整顺序" class="g-select" id="gt-route">
        ${groups.map(([title,a,b])=>`<optgroup label="${title}">${routeNames.slice(a,b).map(([key,text])=>
          `<option value="${key}">${text}</option>`).join('')}</optgroup>`).join('')}
      </select></div>${tabs}
      <section class="g-panel" id="gt-pair" aria-labelledby="gt-pair-title" hidden></section>
      <div class="gt-layout">
        <section class="g-panel gt-steps" aria-label="选择检查点"></section>
        <section class="g-panel gt-pane" id="gt-state" aria-live="polite" aria-atomic="true"></section>
      </div><div id="gt-contrast" class="g-panel"></div>${proof(d)}`;
    const picker=main.querySelector('#gt-route'),rail=main.querySelector('.gt-steps');
    const state=main.querySelector('#gt-state'),compareBox=main.querySelector('#gt-contrast');
    const paired=main.querySelector('#gt-pair');
    let expanded=false;
    const labelsByType={expand:'临时多开',loss:'必要权限受损',hold:'尚有偏差',ok:'岗位匹配',lock:'等锁超时',filtered:'查到 0 行'};
    function paint(focus){
      const row=routes[i],title=routeNames[i][0],tx=row.outcome;
      const stages=['调整之前',...row.actions.map(a=>labels[a])];
      if(tx)stages.push(tx==='commit'?'提交事务':'回滚事务');
      const part=checkpoint(d,row,step),[tag,heading,info]=message(part,step,row);
      const opened=state.querySelector('#gt-probes');
      if(opened)expanded=opened.open;
      picker.value=title;
      paired.hidden=!pair.includes(i);
      paired.innerHTML=paired.hidden?'':sideBySide(d,choices,column,i,step);
      rail.innerHTML=`<div class="ga-split"><h2>执行顺序</h2><span>${tx?'同一事务':'逐步提交'}</span></div>
        <div class="gt-line">${stages.map((text,n)=>{
          const {type}=checkpoint(d,row,n);
          return `<button type="button" data-team-step="${n}" aria-pressed="${step===n}" aria-controls="gt-state">
            <span>${n===0?'始':n}</span><span>${text}<small class="gt-${type}">${labelsByType[type]}</small></span></button>`;
        }).join('')}</div>
        <button type="button" class="g-btn" data-team-swap>⇅　交换操作顺序</button>`;
      state.dataset.teamResult=part.type;
      state.innerHTML=`<div class="ga-overline"><span class="ga-badge ${['expand','loss'].includes(part.type)?'fail':''}">${tag}</span>
        <span>${step===0?'共同起点':(tx&&step!==3?'尚未提交':stages[step])}</span></div>
        <h2>${heading}</h2><p>${info}</p>${part.pending?observation(part):matrix(d,part,paired.hidden?null:column)}`;
      if(expanded&&state.querySelector('#gt-probes'))state.querySelector('#gt-probes').open=true;
      const switchTo=i<6?[[2,'先改共享组'],[3,'乙先退组'],[12,'合并提交'],[14,'整体回滚']]:
        i<12?[[6,'区域优先'],[7,'先改区域再退组'],[10,'先退组'],[2,'联合调整']]:
        [[2,'逐步提交'],[12,'改组再提交'],[13,'退组再提交'],[14,'整体回滚']];
      compareBox.innerHTML=`<h3>对照另一条路径</h3><div>${switchTo.map(([j,name])=>
        `<button type="button" data-team-path="${routeNames[j][0]}" aria-pressed="${i===j}">${name}</button>`).join('')}</div>`;
      const query=!paired.hidden&&column!=='service'?'?cell=east.'+column:'';
      sync('#acceptance/team~'+title+'~'+step+query);
      if(focus)main.querySelector(focus)?.focus({preventScroll:true});
    }
    paired.addEventListener('change',event=>{
      if(!choices.includes(event.target.value))return;
      column=event.target.value;
      paint('#gt-field');
    });
    paired.addEventListener('click',event=>{
      const button=event.target.closest('[data-team-check]');
      if(!button)return;
      const [slug,n]=button.dataset.teamCheck.split('~');
      i=routeNames.findIndex(t=>t[0]===slug);
      step=Number(n);
      state.querySelector('#gt-probes').open=true;
      paint('.gt-picked');
      state.querySelector('.gt-picked').scrollIntoView({block:'center'});
    });
    state.addEventListener('click',event=>{
      if(!event.target.closest('.gt-back'))return;
      paired.querySelector('[aria-pressed=true]').focus({preventScroll:true});
      paired.scrollIntoView({block:'start'});
    });
    picker.addEventListener('change',()=>{
      i=routeNames.findIndex(t=>t[0]===picker.value);
      step=1;
      paint('#gt-route');
    });
    rail.addEventListener('click',event=>{
      const b=event.target.closest('button');
      if(!b)return;
      if(b.hasAttribute('data-team-swap')){
        i=swaps[i];paint('[data-team-swap]');
      }else{
        step=Number(b.dataset.teamStep);
        paint(`[data-team-step="${step}"]`);
      }
    });
    compareBox.addEventListener('click',event=>{
      const b=event.target.closest('button');
      if(!b)return;
      const slug=b.dataset.teamPath;
      i=routeNames.findIndex(t=>t[0]===slug);step=1;
      paint(compareBox.querySelector(`[data-team-path="${slug}"]`)?`[data-team-path="${slug}"]`:'#gt-route');
      if(state.getBoundingClientRect().top<0)main.querySelector('.gt-layout').scrollIntoView({block:'start'});
    });
    paint();
  };
})();
