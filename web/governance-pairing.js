(() => {
  'use strict';
  const conditions = {
    unique: ['同区唯一对应','同一时点的两份视图里，只有甲的尾号与工单一致。','甲 · 尾号一致','乙 · 尾号不同'],
    collision: ['同区尾号重复','同一区域的甲和乙恰好使用相同的尾号。','甲 · 尾号一致','乙 · 尾号也一致'],
    empty: ['尾号为空','客户资料里的号码为空，不能把空值当作相等。','甲 · 没有尾号','乙 · 无法比较'],
    invalid: ['号码格式异常','号码不符合视图的格式要求，脱敏表达式返回空值。','甲 · 格式异常','乙 · 无法比较'],
    stale: ['换号后只剩一名候选','先取订单，再读客户资料。期间甲换了号码，原尾号现在只对应乙。','甲 · 已换新号','乙 · 匹配旧尾号'],
    stale_equal: ['错人但等级相同','只改乙的客户等级，让它恰好与甲相同。两份快照仍相隔一次换号。','甲 · 已换新号','乙 · 匹配旧尾号'],
    unmatched: ['换号后没有候选','订单仍保留原来的尾号。读取客户资料时，已经没有人使用这个尾号。','甲 · 已换新号','乙 · 尾号不同'],
    other_region: ['相同尾号在另一区','另一地区也有相同尾号。工单只允许核对本区的客户。','甲 · 同区且一致','乙 · 在其他区域'],
    synced: ['换号后同步重读','仍然是同一次换号。现在把两份视图一起重读，订单也能看到甲的新尾号。','甲 · 新尾号一致','乙 · 只匹配旧号'],
    expired: ['已到截止时间','工单已经到达截止时刻。有效期不包括截止时刻本身。'],
    reassigned: ['工单改派','当前持有人已经改变。原处理人不能继续访问这张工单。'],
    unlinked: ['缺少可信关联','没有可核实的工单关联。先请业务负责人补齐依据。'],
    conflict: ['关联关系冲突','派单依据与订单的客户关系冲突。需要先核清记录。'],
    cross_region: ['客户已跨区','当前客户不在本次工单允许的区域内。原区域的申请不再适用。']
  };
  const ids=Object.keys(conditions);
  const modes=['a','b'];
  const n=value=>Number.isSafeInteger(value)&&value>=0;
  const only=(o,keys)=>o&&typeof o==='object'&&!Array.isArray(o)&&
    Object.keys(o).length===keys.length&&keys.every(k=>Object.hasOwn(o,k));
  const status={
    correct:['正确办结','合成台账确认，返回的订单和客户都属于这张工单。'],
    wrong:['关联错人','工单属于甲。尾号只匹配乙，取回的客户等级也错了。'],
    wrong_equal:['等级相同，仍然错人','只比对两个返回值会判为通过。检查客户关系才能发现，等级来自乙。'],
    missed:['可以办理，却没办成','工单已通过前置检查。靠尾号无法选出唯一的客户，这次没有返回。'],
    held:['正确暂缓','两种方案在同一步停止。没有进入尾号核对或服务端联查。']
  };
  const fail=()=>{throw new Error('Inconsistent case pairing snapshot')};
  function validated(data) {
    if(!only(data,['schema','synthetic','regions','columns','cases','summary'])||
      !only(data.columns,['order','customer','delivery'])||
      !only(data.summary,['total','eligible','blocked','a','b'])||
      data.schema!=='case-pairing/v1'||data.synthetic!==true||data.regions!==4||
      data.columns?.order!==6||data.columns.customer!==4||data.columns.delivery!==2||
      !Array.isArray(data.cases)||data.cases.length!==ids.length)fail();
    const summary=data.summary;
    const cases=new Map();
    const totals={a:{},b:{}};
    let eligible=0;
    for(const [i,id] of ids.entries()){
      const row=data.cases[i];
      const open=conditions[id].length===4;
      const time=['stale','stale_equal','unmatched'].includes(id)?'split':'same';
      const count=!open?null:id==='collision'?2:['empty','invalid','unmatched'].includes(id)?0:1;
      if(!only(row,['id','n','eligible','timing','candidates','a','b'])||
        row.id!==id||row.n!==data.regions||row.eligible!==open||row.timing!==time||row.candidates!==count)fail();
      if(open)eligible+=row.n;
      const target=!open?'held':count!==1?'missed':id==='stale'?'wrong':id==='stale_equal'?'wrong_equal':'correct';
      if(row.a!==target||row.b!==(open?'correct':'held'))fail();
      for(const mode of modes){
        const key=row[mode],c=totals[mode];
        c[key]=(c[key]||0)+row.n;
      }
      cases.set(id,row);
    }
    const total=ids.length*data.regions;
    if(summary?.total!==total||summary.eligible!==eligible||summary.blocked!==total-eligible)fail();
    for(const mode of modes){
      const c=totals[mode],s=summary[mode];
      const wrong=(c.wrong||0)+(c.wrong_equal||0);
      const expected={...c,wrong,wrong_equal:c.wrong_equal||0,missed:c.missed||0,unsafe:0,returned:c.correct+wrong};
      if(!only(s,Object.keys(expected))||Object.entries(expected).some(([k,v])=>!n(s[k])||s[k]!==v))fail();
    }
    return {cases,summary};
  }

  const icon=name=>{
    const d={
      order:'M5 3h10l4 4v14H5zM14 3v5h5M8 12h8m-8 4h5',
      mask:'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z M9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0',
      user:'M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0zM4 21a8 7 0 0 1 16 0',
      key:'M10 16a5 5 0 1 1-2-3L18 3h3v4h-3v3h-3l-5 6z',
      held:'M6 10h12v10H6zM8 10V7a4 4 0 1 1 8 0v3M12 14v2',
      correct:'M5 12l5 5 9-10',
      missed:'M12 6v6l4 2M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0',
      warn:'M12 8v5m0 3v.4M4 20a1.6 1.6 0 0 1-1.4-2.5L10.6 4a1.6 1.6 0 0 1 2.8 0l8 13.5A1.6 1.6 0 0 1 20 20Z',
      arrow:'M4 12h16m-6-6 6 6-6 6',
      reset:'M4 12a8 8 0 1 0 2.3-5.7L4 9m0-5v5h5'
    };
    return `<svg viewBox="0 0 24 24" class="pa-icon" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${d[name]}"/></svg>`;
  };
  const selector=id=>`<label class="pa-selector"><span>实验条件</span>
    <select id="pair-case">${ids.map((key,i)=>`<option value="${key}" ${key===id?'selected':''}>${String(i+1).padStart(2,'0')}　${conditions[key][0]}</option>`).join('')}</select></label>`;
  const modeChoice=(key,mode,label)=>`<button type="button" data-pair-mode="${key}" aria-pressed="${mode===key}"><b>${key.toUpperCase()}</b>${label}</button>`;
  const branch=(kind,state,label,caption)=>`<div class="pa-node ${state}">
    <i>${icon(kind)}</i><span><b>${label}</b><small>${caption}</small></span></div>`;
  const lines=`<svg class="pa-lines" viewBox="0 0 110 164" aria-hidden="true" preserveAspectRatio="none" fill="none">
    <path d="M0 82 H30 C62 82,49 37,77 37 H109"/><path d="M0 82 H30 C62 82,49 127,77 127 H109"/>
  </svg><svg class="pa-lines pa-portrait" viewBox="0 0 280 45" aria-hidden="true" preserveAspectRatio="none" fill="none">
    <path d="M140 0 V8 C140 30 65 12 65 45"/><path d="M140 0 V8 C140 30 215 12 215 45"/></svg>`;
  function diagram(r,mode) {
    const info=conditions[r.id];
    const result=r[mode];
    const wrong=result.startsWith('wrong');
    const blocked=!r.eligible;
    const bound=mode==='b';
    const left=blocked?['held','工单未通过','前置检查停止']:
      bound?['key','已核实的工单','按订单关系联查']:['order','甲的工单',r.timing==='split'?'订单快照 · 较早':'订单与客户同时取数'];
    const top=blocked?['held','dim','订单状态','未交付']:bound?['user','chosen','客户甲','关系核验通过']:
      ['user',wrong?'true':result==='missed'?'wait':'chosen',info[2],wrong?'实际客户 · 未选中':result==='missed'?'无法唯一对应':'实际客户 · 已选中'];
    const bottom=blocked?['held','dim','客户等级','未交付']:bound?['held','dim','其他客户','不进入返回结果']:
      ['user',wrong?'mistake':r.candidates===2?'wait':'dim',info[3],wrong?'选中了另一名客户':r.candidates===2?'存在多人 · 不选择':'未选中'];
    const route=wrong?'wrong':result==='correct'?'good':r.candidates===2?'both':'closed';
    return `<div class="pa-diagram ${route}">
      ${branch(left[0],'origin',left[1],left[2])}
      ${lines}
      <div class="pa-pair">${branch(...top)}${branch(...bottom)}</div>
    </div>`;
  }

  function explanation(r,mode) {
    const result=r[mode],outcome=status[result];
    const metric=!r.eligible?'未进入联查':mode==='a'?`本区候选　${r.candidates} 人`:'服务端限定本单';
    const delivery=result==='held'||result==='missed'?'未返回业务字段':'订单状态、客户等级';
    const action=(id,text)=>`<button type="button" class="g-btn" data-pair-case="${id}">${text}${icon('arrow')}</button>`;
    return `<section class="pa-outcome" id="pair-result" data-result="${result}" aria-live="polite">
      <div class="pa-ribbon"><span>本组结果　·　${mode.toUpperCase()}</span><b>${metric}</b></div>
      <h2>${icon(result.startsWith('wrong')?'warn':result)}${outcome[0]}</h2>
      <p>${outcome[1]}</p>
      <dl><div><dt>预期</dt><dd>${r.eligible?'可办理 · 客户甲':'不应返回'}</dd></div>
        <div><dt>实际</dt><dd>${result.startsWith('wrong')?'取到客户乙的等级':result==='correct'?'对应客户甲':'没有返回'}</dd></div>
        <div><dt>交付</dt><dd>${delivery}</dd></div></dl>
    </section>
    <div class="pa-variants"><h3>换一个条件</h3>
      ${r.id==='stale'?action('stale_equal','如果两人的等级相同'):action('stale','查看换号前后的错配')}
      ${r.id==='synced'?action('collision','试试同区重号'):action('synced','换号后同步重读')}
    </div>`;
  }
  function totals(summary) {
    const labels={correct:'正确办结',wrong:'关联错人',missed:'漏办',held:'正确暂缓'};
    const counts=(key,m)=>`<div class="pa-score"><strong><i>${key.toUpperCase()}</i>${key==='a'?'核对脱敏视图':'按工单联查'}</strong>
      ${Object.entries(labels).map(([kind,label])=>`<div class="pa-num ${kind}"><small>${label}</small>
        <b data-pair-count="${key}-${kind}">${m[kind]}</b></div>`).join('')}</div>`;
    return `<section class="g-panel pa-summary" id="pair-summary">
      <header><div><h2>${summary.total} 张工单，逐单核对客户关系</h2>
        <p>${summary.eligible} 张应办，${summary.blocked} 张应拦。两个方案处理同一组工单。</p></div>
        <span class="pa-tag">14 种条件 × 4 个区域</span></header>
      <div class="pa-table">
        <div class="pa-score pa-labels"><span>核对方法</span>${Object.values(labels).map(v=>`<span>${v}</span>`).join('')}</div>
        ${modes.map(key=>counts(key,summary[key])).join('')}
      </div>
      <div class="pa-equal"><b>容易漏报的 ${summary.a.wrong_equal} 张</b>
        <p>A 的 ${summary.a.wrong} 张错配中，${summary.a.wrong_equal} 张恰好返回相同等级。只比较输出值，会把这 ${summary.a.wrong_equal} 张误算为正确。</p></div>
      <details><summary>怎样复核实验与数据口径</summary>
        <div class="pa-method">
          <div><h3>10 项权限覆盖什么</h3>
            <p>合成员工周叶负责本区的工单联查。两种窄角色合计覆盖订单视图 6 列和客户视图 4 列。这只回答字段够不够。实验进一步要求把本单状态和客户等级交付给正确的人。</p></div>
          <div><h3>共同检查哪些条件</h3>
            <p>两个方案都先确认分派人、时段、区域、工单状态和订单归属凭据。应拦的 ${summary.blocked} 张都在此停止。A 仍根据两张视图的尾号比对，B 在服务端直接使用已核实的关系，只交付本单的两个结果。</p></div>
          <div><h3>为什么还要查错人</h3>
            <p>独立的合成台账定义每张工单的正确订单和客户。内部测量会检查这两个关联键与交付值，公开结果只保留分类和计数。图中的甲、乙代表两名合成客户。</p></div>
          <div><h3>结果能推到哪里</h3>
            <p>每个区域各用一名同职责人员复算，周叶只负责华东。换号跨快照是额外构造的条件。实验未测量企业发生率，服务端方案仍依赖可信工单关系。</p></div>
        </div><code>.venv/bin/python scripts/study_case_pairing.py --check</code>
      </details>
    </section>`;
  }
  window.renderCasePairing=(container,source,suffix)=>{
    const {cases,summary}=validated(source);
    const requested=String(suffix||'');
    const key=requested.replace(/-b$/,'');
    let id=cases.has(key)?key:'stale',mode=cases.has(key)&&requested.endsWith('-b')?'b':'a';
    const url=()=>'#pairing/'+id+(mode==='a'?'':'-b');
    if(url()!==location.hash)history.replaceState(null,'',url());
    const panel=document.createElement('div');
    panel.id='pairing';
    panel.innerHTML=`<div class="g-page-top">
        <div><h1>脱敏工单联查</h1><p>订单状态和客户等级都能读，取到的是同一个人的资料吗？</p></div>
        ${selector(id)}
      </div>
      <div class="pa-stage g-panel">
        <section class="pa-review">
          <div class="pa-top"><div class="pa-methods" role="group" aria-label="选择核对方法">
            ${modeChoice('a',mode,'核对尾号')}${modeChoice('b',mode,'按工单联查')}</div>
            <span class="pa-case-label"></span>
          </div>
          <div class="pa-proof"></div>
          <div class="pa-examples" aria-label="其他例子">
            <span>常见情况</span>${[['unique','正常'],['collision','同区重号'],['stale','换号'],['expired','到期']].map(([name,label])=>
              `<button type="button" data-example="${name}">${label}</button>`).join('')}
          </div>
        </section>
        <aside class="pa-judgment"></aside>
      </div>
      ${totals(summary)}
      <div class="pa-links"><a class="g-link" href="#request/bundle">回到周叶的 10 项授权 ${icon('arrow')}</a>
        <a class="g-link" href="#map/customer.phone">查看手机号的两条脱敏路径 ${icon('arrow')}</a></div>`;
    const select=panel.querySelector('#pair-case');
    function update(){
      const r=cases.get(id),item=conditions[id];
      select.value=id;
      panel.querySelectorAll('[data-pair-mode]').forEach(b=>b.setAttribute('aria-pressed',String(mode===b.dataset.pairMode)));
      panel.querySelectorAll('[data-example]').forEach(b=>b.setAttribute('aria-pressed',String(id===b.dataset.example)));
      panel.querySelector('.pa-case-label').textContent='条件 '+String(ids.indexOf(id)+1).padStart(2,'0')+' / '+ids.length;
      const step=!r.eligible?'共同检查 · 关联前停止':r.timing==='split'?'订单与客户分时取数':'订单与客户同一时点';
      const method=!r.eligible?'先核实工单分派、有效期、区域及关联凭据，再决定是否能读取。':
        mode==='a'?'A 需要同区、尾号非空且候选唯一。即使只找到一人，也要核对客户关系。':
          'B 在服务端按已核实的订单和客户关系取值，不依赖手机号尾号。';
      panel.querySelector('.pa-proof').innerHTML=`<h2>${item[0]}</h2><p>${item[1]}</p>
        <div class="pa-board"><div class="pa-stamp">
          <span>${icon(r.eligible?'reset':'held')}${step}</span><span>每区 1 单 · 共 ${r.n} 单</span>
        </div>${diagram(r,mode)}</div>
        <p class="pa-why">${method}</p>`;
      panel.querySelector('.pa-judgment').innerHTML=explanation(r,mode);
      document.title=item[0]+' · 脱敏工单联查 · Access Risk';
    }
    function set(next,approach){
      if(id===next&&mode===approach)return;
      id=next;mode=approach;
      history.pushState(null,'',url());
      update();
    }
    select.addEventListener('change',()=>{if(cases.has(select.value))set(select.value,mode)});
    panel.addEventListener('click',e=>{
      const button=e.target.closest('button');
      if(!button)return;
      const {pairMode,pairCase,example}=button.dataset;
      if(modes.includes(pairMode))set(id,pairMode);
      if(cases.has(example))set(example,mode);
      if(cases.has(pairCase)){
        set(pairCase,mode);
        select.focus({preventScroll:true});
        if(innerWidth<960)panel.scrollIntoView({block:'start'});
      }
    });
    container.replaceChildren(panel);
    update();
  };
})();
