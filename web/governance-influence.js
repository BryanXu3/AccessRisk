/* One cell changes per trial. A declared value path and an observed result change are separate evidence. */
(() => {
  'use strict';
  const base='baseline';
  const extra={
    relink:['orders.customer_id',12,'同区换客户','把订单改挂到同一区域另一位有效客户，订单金额、客户资料都不动。'],
    phone_prefix:['customer.phone',9,'手机号只改首位','只改 9 个格式有效的手机号的首位，保留末四位。无效值和空值不参与本组。'],
    bank_prefix:['payment.bank_account',12,'账号只改首位','逐笔替换收款账号的首位，保留末四位。']
  };
  const examples=[
    ['payment.order_id','cash_reconcile','断开的对账'],
    ['relink','order_lookup','笔数相同，内容不同'],
    ['phone_prefix','order_lookup','相同的尾号'],
    ['orders.order_id','order_summary','看板计数没变']
  ];
  const esc = s => String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const byId=list=>new Map(list.map(v=>[v.id,v]));
  const has=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
  const require=ok=>{if(!ok)throw new Error('Inconsistent field comparison')};
  const keys=(o,s)=>o && typeof o==='object' && !Array.isArray(o) && Object.keys(o).sort().join(',')===s;
  const change=r=>r.count+r.same;
  const key=(group,action)=>group+'~'+action;
  const groupId=r=>r.mode===base?r.source:r.mode;
  const route=r=>'#influence/'+key(groupId(r),r.action);
  const status=r=>r.path?(change(r)?'both':'path'):(change(r)?'effect':'neither');
  const classes={effect:'无路径，有变化',both:'有路径，有变化',path:'有路径，未变',neither:'无路径，未变'};
  function check(report,catalog) {
    require(keys(report,'rows,schema,synthetic') && report.schema===1 && report.synthetic===true &&
      Array.isArray(report.rows) && report.rows.length===275 && catalog?.synthetic===true);
    const fields=byId(catalog.fields), assets=byId(catalog.assets), actions=byId(catalog.actions);
    const tables=catalog.assets.filter(a=>a.kind==='table');
    const sources=new Set(tables.flatMap(a=>a.fields));
    require(sources.size===22 && actions.size===11 && tables.length===5 && fields.size===63);
    const paths=new Map(),groups=new Map(),rows=new Map();
    for(const source of sources){
      require(/^[a-z_]+\.[a-z_]+$/.test(source));
      const reach=new Set([source]);
      for(const id of reach)fields.get(id).downstream.forEach(k=>reach.add(k));
      paths.set(source,reach);
      groups.set(source,[]);
    }
    Object.keys(extra).forEach(k=>groups.set(k,[]));
    for(const row of report.rows){
      require(keys(row,'action,count,mode,path,same,source,trials'));
      const {mode,source,action,path,trials,count,same}=row;
      require(typeof mode==='string' && sources.has(source) && actions.has(action) && /^[a-z_]+$/.test(action));
      if(mode===base)require(trials===(fields.get(source).asset==='audit_event'?1:12));
      else require(has(extra,mode) && extra[mode][0]===source && extra[mode][1]===trials);
      require([count,same].every(v=>Number.isSafeInteger(v)&&v>=0) && count+same<=trials);
      const id=key(groupId(row),action);
      require(!rows.has(id) && path===actions.get(action).fields.some(f=>paths.get(source).has(f)));
      rows.set(id,row);groups.get(groupId(row)).push(row);
    }
    for(const [id,items] of groups){
      require(items.length===11);
      groups.set(id,catalog.actions.map(a=>rows.get(key(id,a.id))));
    }
    const primary=report.rows.filter(r=>r.mode===base);
    const sum=(items,k)=>items.reduce((n,r)=>n+r[k],0);
    require(primary.length===242 && sum(primary,'trials')===2420 && sum(primary,'count')===144 &&
      sum(primary,'same')===436 && primary.filter(r=>status(r)==='effect').length===12 &&
      primary.filter(r=>status(r)==='path').length===1);
    for(const [mode,n] of Object.entries({relink:36,phone_prefix:36,bank_prefix:24})){
      const items=groups.get(mode);
      require(sum(items,'count')===0 && sum(items,'same')===n);
    }
    return {groups,rows,tables,fields,assets,actions,paths,primary};
  }
  function detail(r){
    if(r.mode==='relink'){
      if(r.action==='order_summary')return '客户编号换了，订单仍落在原大区。每区的订单量、交易额都相同，汇总看不出订单归属的变化。';
      if(['order_lookup','order_export','legacy_export'].includes(r.action))
        return '客户编号决定订单与哪份客户资料配对。另一位客户也在同一区域，订单仍能匹配，显示的手机号信息却跟着变了。核对订单与客户的绑定关系才能发现这种差别。';
      if(r.action==='cash_reconcile')return '这张对账表从客户侧只带出大区。同区重挂没有改变对账字段，不能据此证明关联正确。';
      return '只改订单里的客户编号，没有直接修改客户、付款或审计表。可以对比脱敏订单和经营汇总的结果。';
    }
    if(r.mode!=='baseline' && r.path){
      if(!change(r))return '这项功能只显示末四位，改变首位没有影响本批输出。回到完整替换实验，末四位也会变。';
      if(r.action==='legacy_export')return '历史报表额外保留了前三位。即使末四位不变，手机号首位的变化仍会出现在结果里，需回到字段地图核对保护约定。';
      return '这项功能的查询投影保留了完整值，因此首位变化可见。请分别核对取值权限和实际操作记录。';
    }
    if(r.count){
      if(r.source==='payment.order_id')return '对账表展示的订单号取自订单事实表。付款表的订单号只用于关联。改成不存在的编号后，原订单匹配不到付款，一行对账记录就消失了。';
      if(['orders.order_id','service_ticket.order_id'].includes(r.source)&&r.action==='order_lookup')
        return '订单号把订单与售后工单连起来。只改一边的编号就匹配不到另一边，这张订单从查询结果中消失。';
      if(r.action==='cash_reconcile'&&r.source==='orders.order_id')return '订单号来自订单事实表，也用于匹配付款。只改订单号、不改付款指令里的关联键，对应行就无法配对。';
      return '把一侧的关联键换成未登记编号后，两张表无法配对。结果行数变化说明该输入参与了查询，不能推断员工能直接看到它。';
    }
    if(r.action==='order_summary'){
      if(r.source==='orders.order_id')return '看板按区统计非空订单号的个数。把一个非空编号换成另一个非空编号，计数、所属区域、交易金额都没变。';
      if(r.source==='customer.region')return '这张订单会进入另一个大区的分组。组数仍是四个，各区的笔数和金额却会重新分配。';
      if(change(r)&&!r.path)return '修改关联键使一张订单离开统计范围。四个大区仍在，相关大区的订单数与金额变了。只核对总行数会漏掉这次变化。';
    }
    if(!change(r))return '本组输入没有改变这项功能的查询输出。换一批数据、换一种改法或改变查询条件，结果都可能不同。';
    if(r.action==='legacy_export')return '历史报表含有保护方式待核验的字段。看到输出变化只能说明样本对这个输入敏感，不能据此认可当前保护方式。';
    return '逐列核对查询带出的直接值、掩码或计算结果。相同的行数不能说明每行内容相同，也不能证明有人实际读取过这些数据。';
  }
  function instruction(r,fields){
    if(r.mode!==base)return extra[r.mode][3];
    if(r.source==='customer.region')return '把一位客户改到下一个大区，比较各项查询后还原，再换下一位。';
    if(r.source==='payment.bank_account'||r.source==='customer.phone')
      return '依次把每个值换成格式有效、尾号不同的合成值，每次只动一格，重查后还原。';
    return fields.get(r.source).type==='INTEGER'?
      '逐个把数值加 10,000，每次只动一格，重查后还原。对编号这样改可能让表与表失去关联。':
      '依次给文本添加固定后缀，每次只动一格，重查后还原。';
  }
  function finding(r){
    if(!r.path && change(r))return '没有取值路径，查询结果却变了';
    if(!change(r))return r.path?'目录有取值路径，这次没变':'这次没有观察到变化';
    return r.count?'查询返回的行数变了':'行数没变，内容变了';
  }
  function tokenSteps(r){
    const steps=[];
    for(let i=0;i<r.trials;i++)steps.push(i<r.count?'amount':i<change(r)?'values':'none');
    return steps.map(s=>`<i class="inf-${s}"></i>`).join('');
  }
  window.renderInfluence=(container,report,catalog,id)=>{
    const {groups,rows,tables,fields,assets,actions,paths,primary}=check(report,catalog);
    const get=(group,action)=>rows.get(key(group,action));
    const def=examples[0];
    const fallback=source=>groups.get(source)?.find(r=>!r.path&&change(r)) ||
      groups.get(source)?.find(r=>r.path) || groups.get(source)?.[0] || get(def[0],def[1]);
    let active=rows.get(id)||fallback(id);
    const node=document.createElement('section');
    node.id='influence';
    const find=s=>node.querySelector(s);
    const option=(value,label)=>`<option value="${esc(value)}">${esc(label)}</option>`;
    const groupLabel=r=>r.mode===base?assets.get(fields.get(r.source).asset).title+' · '+fields.get(r.source).title:extra[r.mode][2];
    const classesRows=Object.entries(classes).map(([k,title])=>[k,title,primary.filter(r=>status(r)===k)]);
    node.innerHTML=`<header class="inf-head"><div><h1>字段影响实验</h1>
      <p>只改一个值，重查 11 项功能。对照字段地图，找出只参与关联的输入。</p></div>
      <a class="g-btn" data-back>返回源字段 →</a></header>
      <section class="g-panel inf-controls" aria-label="选择实验">
        <label>修改的字段<select id="inf-source">${tables.map(t=>`<optgroup label="${esc(t.title)}">${
          t.fields.map(k=>option(k,t.title+' · '+fields.get(k).title)).join('')}</optgroup>`).join('')}
          <optgroup label="附加实验">${Object.entries(extra).map(([k,v])=>option(k,v[2])).join('')}</optgroup></select></label>
        <label class="inf-mobile">核对的功能<select id="inf-action">${[...actions.values()].map(a=>option(a.id,a.title)).join('')}</select></label>
        <div class="inf-examples" role="group" aria-label="典型场景">${examples.map(([source,action,title])=>
         `<button type="button" data-example="${key(source,action)}">${title}</button>`).join('')}</div>
      </section>
      <div class="inf-grid">
        <div class="g-panel inf-board">
          <header><h2>哪些功能受影响</h2><span data-total></span></header>
          <p data-method></p>
          <div class="inf-labels" aria-hidden="true"><span>查询投影</span><span>取值路径</span><span>样本结果</span><span>有变化</span></div>
          <div class="inf-list" role="group" aria-label="逐项核对功能"></div>
          <div class="inf-legend"><span><i class="inf-amount"></i>行数变了</span><span><i class="inf-values"></i>仅内容变了</span><span><i class="inf-none"></i>未见变化</span></div>
        </div>
        <div class="inf-case">
          <section class="g-panel inf-receipt" aria-live="polite" aria-atomic="true"></section>
          <section class="g-panel inf-why"></section>
        </div>
      </div>
      <section class="g-panel inf-study">
        <h2>目录和实测，有哪些不同</h2>
        <p>主实验用 22 个源字段分别对照 11 项功能，共 242 组。只要一次改动改变了查询结果，这组就计为有变化。选择任一组查看实例。</p>
        <div class="inf-counts">${classesRows.map(([k,title,list])=>`<button type="button" data-bucket="${k}"><span>${title}</span><b>${list.length} <small>组</small></b></button>`).join('')}</div>
        <div class="inf-sample" hidden><label>选择一组查看<select id="inf-pick"></select></label><button class="g-btn" type="button" data-pick>查看对照 ↑</button></div>
        <details><summary>从 220 个单元格到 2,420 次比较</summary>
          <p>5 张内存表中，18 个字段各有 12 格，4 个审计字段各有 1 格。每次只替换一格，重查 11 项投影，然后还原。记录相同但顺序不同算相同，重复行和空值都保留。色块按结果分类排列，每格代表一次改动。</p>
          <p>主实验的输入替换可能切断关联，目的是检查边界。另设 12 次同区换客户、9 次手机号改首位和 12 次收款账号改首位，单独计数。取值路径包含字段自身和目录声明的下游，含保护方式待核验的路径。</p>
          <p>只在合成样本上查询，未执行付款、审批、发送或下载。观察到差异不能证明员工读过数据。没有观察到差异也无法排除其他输入或条件下的依赖。</p>
        </details>
      </section>`;
    const source=find('#inf-source');
    const list=find('.inf-list');
    const sample=find('.inf-sample');
    const picker=find('#inf-pick');
    const origin=history.state?.fromField;
    const prior=typeof origin==='string' && origin.startsWith('#map/') && fields.get(origin.slice(5).split('?')[0]);
    const restore=document.createElement('a');
    if(prior){
      restore.className='g-link inf-restore';
      restore.dataset.mapOrigin='';
      restore.href=origin;
      restore.textContent='返回原地图 · '+assets.get(prior.asset).title+' / '+prior.title+' →';
      find('.inf-head>div').append(restore);
    }
    function refresh(){
      const r=active,group=groupId(r),items=groups.get(group);
      const action=actions.get(r.action),asset=assets.get(fields.get(r.source).asset);
      find('[data-back]').href='#map/'+r.source;
      restore.hidden=origin==='#map/'+r.source;
      source.value=group;
      find('#inf-action').value=action.id;
      node.querySelectorAll('[data-example]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.example===key(group,r.action))));
      find('[data-total]').textContent=items.filter(x=>change(x)).length+' / 11 项有变化';
      find('[data-method]').textContent=instruction(r,fields);
      if(list.dataset.group!==group){
        list.dataset.group=group;
        list.innerHTML=items.map(x=>`<button type="button" data-action="${x.action}"
          aria-label="${esc(actions.get(x.action).title)}，${x.path?'有':'无'}取值路径，${x.trials} 次中行数变化 ${x.count} 次，仅内容变化 ${x.same} 次">
          <span>${esc(actions.get(x.action).title)}</span><span class="inf-path">${x.path?'有':'无'}</span>
          <span class="inf-strip" aria-hidden="true">${tokenSteps(x)}</span><b>${change(x)} / ${x.trials}</b></button>`).join('');
      }
      list.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.action===r.action)));
      const affected=action.fields.filter(f=>paths.get(r.source).has(f));
      find('.inf-receipt').innerHTML=`<header><span>${r.mode===base?'主实验':'附加实验'}　·　${esc(action.title)}</span><span>SQLite</span></header>
        <h2>${finding(r)}</h2>
        <div class="inf-route"><div><small>${esc(asset.title)}</small><strong>${esc(fields.get(r.source).title)}</strong><code>${r.source.replace('.','.<wbr>')}</code></div>
          <span aria-hidden="true" class="${r.path?'':'broken'}">${r.path?'→':'⋯'}</span>
          <div><small>${esc(assets.get(action.asset).title)}</small><strong>${esc(action.title)}</strong><code>${r.action}</code></div></div>
        <div class="inf-stats">${[['行数变化',r.count],['仅内容变化',r.same],['未见变化',r.trials-change(r)]].map(([k,n])=>`<div><strong>${n}</strong><small>次</small><span>${k}</span></div>`).join('')}</div>`;
      find('.inf-why').innerHTML=`<h2>怎样解释</h2><p>${detail(r)}</p>
        <h3>查询输出的 ${action.fields.length} 列</h3>
        <div class="inf-cols">${action.fields.map(f=>`<a href="#map/${esc(f)}" class="${affected.includes(f)?'on':''}" title="${esc(f)}">${esc(fields.get(f).title)}${affected.includes(f)?' ✓':''}</a>`).join('')}</div>
        <p>${affected.length?'带 ✓ 的列与源字段有取值路径。':'这些列都没有从源字段取值的路径。'}点击列名核对血缘和使用记录。</p>
        ${!action.complete?'<p class="inf-caution">此功能的目录证据不完整，需另行核验。</p>':''}`;
      node.querySelectorAll('[data-bucket]').forEach(b=>b.classList.toggle('related',r.mode===base&&status(r)===b.dataset.bucket));
      document.title=groupLabel(r)+' · '+action.title+' · 字段影响实验';
    }
    function select(r,move=false){
      if(!r)return;
      active=r;
      if(location.hash!==route(r))history.pushState(prior?{fromField:origin}:null,'',route(r));
      refresh();
      if(move){
        const target=find('.inf-receipt');
        target.tabIndex=-1;
        target.focus({preventScroll:true});
        target.scrollIntoView({block:'nearest'});
      }
    }
    source.addEventListener('change',()=>select(fallback(source.value)));
    find('#inf-action').addEventListener('change',event=>select(get(groupId(active),event.target.value)));
    node.addEventListener('click',event=>{
      const button=event.target.closest('button');
      if(!button)return;
      const {action,example,bucket,pick}=button.dataset;
      if(action)select(get(groupId(active),action),event.detail>0 && matchMedia('(max-width:1110px)').matches);
      if(example)select(rows.get(example));
      if(bucket){
        const values=classesRows.find(v=>v[0]===bucket)[2];
        picker.innerHTML=values.map(r=>option(key(groupId(r),r.action),groupLabel(r)+' → '+actions.get(r.action).title)).join('');
        sample.hidden=false;
        node.querySelectorAll('[data-bucket]').forEach(b=>b.setAttribute('aria-pressed',String(b===button)));
        picker.focus();
      }
      if(pick!==undefined)select(rows.get(picker.value),true);
    });
    if(location.hash!==route(active))history.replaceState(prior?{fromField:origin}:null,'',route(active));
    refresh();
    container.replaceChildren(node);
  };
})();
