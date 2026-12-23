/* Held-out approval records inform the review queue only. No employee rows enter this view. */
(() => {
  'use strict';
  const splits={
    row:['按申请留出','相同主管或资源可能同时出现在训练和测试中。'],
    manager:['新主管','同一主管的全部申请只进一折，测试时见不到这位主管的历史。'],
    resource:['新资源','同一资源的全部申请只进一折，测试时见不到该资源的申请记录。']
  };
  const methods={
    random:['随机复核','所有申请并列，按每一折的未获批比例计算随机抽取的期望。'],
    peer:['同部门同岗','看相同部门和岗位代码的历史申请，不区分申请的资源。'],
    manager:['同一主管','按直属主管分组。一名主管名下的不同岗位和资源合并统计。'],
    resource:['同一资源','相同资源下的申请合并统计，不区分岗位和主管。'],
    peer_resource:['同岗同资源','同时匹配部门、岗位和资源。条件越具体，越可能找不到历史记录。'],
    joint:['联合模型','用主管、资源、两级组织分类、部门、岗位族描述、岗位族和岗位代码训练逻辑回归。']
  };
  const keys=Object.keys(methods),groups=Object.keys(splits),budgets=['5','10','20'];
  const lookups=['peer','manager','resource','peer_resource'];
  const central=['row','10','joint'];
  const fmt=n=>n.toLocaleString('zh-CN');
  const expected=n=>n.toLocaleString('zh-CN',{minimumFractionDigits:1,maximumFractionDigits:1});
  const percent=(x,n)=>(100*x/n).toFixed(1)+'%';
  const fields=(obj,list)=>obj&&typeof obj==='object'&&!Array.isArray(obj)&&
    Object.keys(obj).length===list.length&&list.every(k=>Object.hasOwn(obj,k));
  const count=(n,max)=>Number.isSafeInteger(n)&&n>=0&&n<=max;
  const mismatch=()=>{throw new Error('Invalid approval queue summary')};
  function validate(d){
    if(!fields(d,['schema','rows','approved','denied','folds','seeds','splits'])||
      d.schema!=='approval-queue/v1'||d.rows!==32769||d.approved!==30872||d.denied!==1897||d.folds!==5||
      JSON.stringify(d.seeds)!=='[1213,1214,1215,1216,1217]'||!fields(d.splits,groups))mismatch();
    for(const split of groups){
      const g=d.splits[split];
      if(!fields(g,['seen','budgets'])||!fields(g.seen,lookups)||!fields(g.budgets,budgets)||
          lookups.some(k=>!count(g.seen[k],d.rows))||g.seen.peer_resource>Math.min(g.seen.peer,g.seen.resource)||
          (split!=='row' && g.seen[split]!==0))mismatch();
      let prior=null;
      for(const budget of budgets){
        const b=g.budgets[budget];
        if(!fields(b,['slots','methods'])||b.slots!==Math.floor(d.rows*Number(budget)/100)||
            !fields(b.methods,keys))mismatch();
        const max=Math.min(b.slots,d.denied);
        for(const method of keys){
          const m=b.methods[method];
          if(!fields(m,['hits','low','high','series'])||!count(m.low,max)||!count(m.high,max)||
            !Array.isArray(m.series)||m.series.length!==d.seeds.length||m.series[0]!==m.hits||
            m.hits<m.low||m.hits>m.high||m.series.some(v=>!Number.isFinite(v)||v<0||v>max))mismatch();
          if(prior && m.series.some((v,i)=>v<prior[method].series[i]))mismatch();
          if(split==='manager'&&method==='manager'||split==='resource'&&['resource','peer_resource'].includes(method)){
            const r=b.methods.random;
            if(m.low!==r.low||m.high!==r.high||m.series.some((v,i)=>v!==r.series[i]))mismatch();
          }
        }
        if(b.methods.random.hits<=0)mismatch();
        prior=b.methods;
      }
    }
  }

  const svg=(d)=>`<svg class="gov-svg" aria-hidden="true" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" fill="none"><path d="${d}"/></svg>`;
  const arrow=svg('M5 12h14m-6-6 6 6-6 6');
  const book=svg('M6 4h12v16H6zM9 9h6m-6 4h6m-6 4h3');
  const target=svg('M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M12 2v3m10 7h-3m-7 10v-3M2 12h3 M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0');
  const option=(group,value,label)=>`<button type="button" data-q-${group}="${value}" aria-pressed="false">${label}</button>`;
  function methodRow(key){
    return `<button type="button" class="aq-choice" data-q-method="${key}" aria-pressed="false">
      <span><i></i>${methods[key][0]}</span>
      <svg viewBox="0 0 1000 14" preserveAspectRatio="none" aria-hidden="true">
        <rect x="0" y="2" width="1000" height="10" rx="5" fill="#e6edf1"/>
        <rect class="aq-amount" x="0" y="2" height="10" rx="5"/>
      </svg>
      <b></b>
    </button>`;
  }
  function layout(d){
    return `<div class="g-page-top"><div><h1>申请复核队列</h1>
      <p>人手有限，怎样排队能让复核员看到更多历史未获批申请？</p></div>
      <a class="g-btn" href="#research/public">回看同岗模板 ${arrow}</a></div>
      <section class="aq-settings g-panel" aria-label="试验条件">
        <div class="aq-filter"><div role="group" aria-label="划分训练集与测试集">
          ${groups.map(k=>option('split',k,splits[k][0])).join('')}</div>
          <div class="aq-cap"><span>可复核比例</span><div role="group" aria-label="可复核比例">
            ${budgets.map(k=>option('budget',k,k+'%')).join('')}</div></div></div>
        <p id="q-guide"></p>
      </section>
      <div class="aq-stage">
        <section class="aq-figure g-panel">
          <div class="aq-title"><h2>同样的复核名额</h2><span>${fmt(d.rows)} 条历史申请</span></div>
          <p>已知 ${fmt(d.denied)} 条未获批。选择一种方法，查看预计有多少条进入队列。</p>
          <div class="aq-chart" role="group" aria-label="六种排序方法">
            <div class="aq-columns"><span>复核顺序</span><span>覆盖的未获批申请</span><span>预计条数</span></div>
            ${keys.map(methodRow).join('')}
          </div>
          <div class="aq-rule" id="q-rule"></div>
        </section>
        <section class="aq-ticket g-panel" aria-label="当前选择" aria-live="polite">
          <header><span>${target} <b id="q-name"></b></span><small>复核 <b id="q-slots"></b> 条</small></header>
          <div class="aq-result"><p>预计入队的历史未获批申请</p>
            <div><strong id="q-hits"></strong> <span> / ${fmt(d.denied)} 条</span></div>
            <p>随机约 <b id="q-random"></b> 条<span id="q-gap"></span></p>
          </div>
          <div class="aq-metrics">
            <div><b id="q-coverage"></b><span>未获批覆盖率</span></div>
            <div><b id="q-precision"></b><span>队列内未获批占比</span></div>
          </div>
          <p class="aq-left">另有约 <b id="q-left"></b> 条历史未获批申请排在队列之外。</p>
        </section>
      </div>
      <section class="aq-variation g-panel">
        <div class="aq-title"><h2>为什么结果会变</h2><span>主划分与四次复算</span></div>
        <div class="aq-insights">
          <div><h3>同分时，哪些申请排在前面？</h3>
            <div class="aq-range"><b id="q-low"></b> 至 <b id="q-high"></b> 条</div>
            <p id="q-ties"></p>
          </div>
          <div><h3>换一组训练和测试数据呢？</h3>
            <div class="aq-range"><b id="q-min"></b> 至 <b id="q-max"></b> 条</div>
            <p>五轮划分各算一次期望。这里列最小和最大值，不能解读成置信区间。</p>
            <details class="aq-rounds"><summary>展开五轮结果</summary><ol id="q-rounds"></ol></details>
          </div>
        </div>
      </section>
      <section class="aq-about g-panel">
        <div class="aq-caution">${book}<div><h2>全部猜获批，准确率也有 ${percent(d.approved,d.rows)}</h2>
          <p>历史上有 ${fmt(d.approved)} 条获批。全部猜获批，一条未获批的申请也找不到。队列用于安排人工复核，不能据此认定某人越权或自动决定开通。</p></div></div>
        <details><summary>看实验方法、数据来源与复算命令</summary>
          <div class="aq-method">
            <div><h3>同一批申请，三种划分</h3><p>按申请行、主管或资源的哈希值分成五折。每折轮流留出，只从另外四折学习。主管、资源留出时，相应标识不会跨训练与测试集。</p></div>
            <div><h3>公平分配名额</h3><p>按每折记录数分配固定名额，优先补给小数余数更大的折。只在折内排序。截点同分时按随机抽签的期望计数，因此结果有小数。</p></div>
            <div><h3>四种频数和一个模型</h3><p>频数方法以 20 条等效申请平滑到训练集的整体未获批比例。联合模型只在当折训练集拟合独热编码和逻辑回归。遇到新编码时，对应特征块取零。</p></div>
            <div><h3>哪些问题不能回答</h3><p>数据没有时间戳、员工唯一标识、业务目的、行列范围及拒绝原因。不能按时间或员工验证泛化，也不能从历史标签推断最小权限。前面的同岗模板实验用的是另一份数据。</p></div>
          </div>
          <p>来源 <a href="https://www.openml.org/api/v1/json/data/4135" target="_blank" rel="noopener noreferrer">OpenML 4135 v1 · Amazon Employee Access ↗</a> 的记录来自 2010–2011 年。页面只展示汇总统计。</p>
          <code>.venv/bin/python scripts/study_approval_queue.py --check</code>
          <code>.venv/bin/python scripts/verify_approval_oracle.py</code>
        </details>
      </section>
      <nav class="aq-links"><a class="g-link" href="#request/wide">回到林澄的权限申请 ${arrow}</a><a class="g-link" href="#research">方法与实验 ${arrow}</a></nav>`;
  }

  function rule(key,split,g,d) {
    const common=`<h3>${methods[key][0]}如何排序</h3><p>${methods[key][1]}</p>`;
    if(key==='random')return common+'<p>这里不用部门、岗位或资源信息，给其他五种方法提供相同名额下的参照。</p>';
    if(key==='joint') {
      const field=split==='row'?'manager':split;
      const label=field==='manager'?'主管':'资源';
      const note=g.seen[field]?`${fmt(g.seen[field])} 条申请的${label}在训练中出现过。换成“新${label}”查看变化。`:
        `本组测试申请的${label}在各自训练集中都没出现过。该列不能提供已知${label}的信号。`;
      return common+`<p>${note}</p>`;
    }
    if(!g.seen[key])return common+'<p><strong>未匹配到历史记录。</strong> 全部申请只能用本折总体比例，同分抽取与随机复核相同。</p>';
    return common+`<p>训练中见过对应组合的有 <b>${fmt(g.seen[key])}</b> 条。余下 ${fmt(d.rows-g.seen[key])} 条回到本折总体未获批比例。</p>`;
  }

  window.renderApprovalQueue=(container,d,route)=>{
    validate(d);
    const parts=String(route||'').split('-');
    const valid=parts.length===3&&groups.includes(parts[0])&&budgets.includes(parts[1])&&keys.includes(parts[2]);
    let [split,budget,method]=valid?parts:central;
    const hash=()=>'#queue/'+[split,budget,method].join('-');
    if(location.hash!==hash())history.replaceState(null,'',hash());
    const host=document.createElement('div');
    host.id='queue-lab';
    host.innerHTML=layout(d);
    const find=sel=>host.querySelector(sel);
    const put=(id,text)=>{find('#q-'+id).textContent=text};
    const buttons=[...host.querySelectorAll('button')];
    function update(){
      const g=d.splits[split],b=g.budgets[budget],m=b.methods[method],r=b.methods.random;
      buttons.forEach(button=>{
        const {qBudget,qMethod,qSplit}=button.dataset;
        const active=qBudget===budget||qMethod===method||qSplit===split;
        button.setAttribute('aria-pressed',String(active));
        if(qMethod){
          const hits=b.methods[qMethod].hits;
          button.querySelector('.aq-amount').setAttribute('width',1000*hits/d.denied);
          button.querySelector('b').textContent=expected(hits);
          button.setAttribute('aria-label',methods[qMethod][0]+'，预计 '+expected(hits)+' 条，覆盖 '+percent(hits,d.denied));
        }
      });
      put('guide',splits[split][1]);
      put('name',methods[method][0]);
      put('slots',fmt(b.slots));
      put('hits',expected(m.hits));
      put('random',expected(r.hits));
      const delta=m.hits-r.hits;
      put('gap',Math.abs(delta)<.05?'与随机相同':(delta>0?'多 ':'少 ')+expected(Math.abs(delta))+' 条');
      put('coverage',percent(m.hits,d.denied));
      put('precision',percent(m.hits,b.slots));
      put('left',expected(d.denied-m.hits));
      put('low',fmt(m.low));put('high',fmt(m.high));
      put('min',expected(Math.min(...m.series)));put('max',expected(Math.max(...m.series)));
      put('ties',m.high===m.low?'固定主划分，换一种同分顺序也不会改变入队的未获批条数。':
        '固定主划分，只换截止位置的同分顺序。上下限是理论极端值，实际排序不能提前知道审批结果。');
      find('#q-rule').innerHTML=rule(method,split,g,d);
      find('#q-rounds').innerHTML=m.series.map((v,i)=>`<li><span>种子 ${d.seeds[i]}${i===0?' · 主':''}</span><b>${expected(v)} 条</b></li>`).join('');
      document.title=splits[split][0]+' · 复核 '+budget+'% · '+methods[method][0]+' · Access Risk';
    }
    host.addEventListener('click',event=>{
      const button=event.target.closest('button');
      if(!button)return;
      const {qSplit,qBudget,qMethod}=button.dataset;
      if(groups.includes(qSplit))split=qSplit;
      if(budgets.includes(qBudget))budget=qBudget;
      if(keys.includes(qMethod))method=qMethod;
      if(location.hash===hash())return;
      history.pushState(null,'',hash());
      update();
    });
    container.replaceChildren(host);
    update();
  };
})();
