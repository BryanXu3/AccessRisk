/* Read-only evidence from an isolated PostgreSQL exercise. */
(() => {
  'use strict';
  const columns=['order_id','region','phone','state','case_status','service','control_only'];
  const regions=['east','south','west','north'];
  const escape=value=>String(value).replace(/[<>&"']/g,c=>({'<':'&lt;','>':'&gt;','&':'&amp;','"':'&quot;',"'":'&#39;'}[c]));
  const states={visible:'返回 1 行',filtered:'返回 0 行',denied:'查询被拒绝'};
  const cases={
    matched:['按需开通','核对华东的六列','只有华东订单可见。控制列没有读取权限。整表 SELECT 为否，六列仍然可读。','east.phone','inherited'],
    missing_column:['列授权不足','服务名称没有开通','员工可以读订单号，但同一笔订单的服务名称查询被拒。只看成功的订单查询会漏掉这项缺口。','east.service','matched'],
    wide_rows:['行范围过宽','列对了，区域错了','仍然只有六个可读列，行策略却放开到四个区域。每个额外区域都带来六项超出批准范围的读取。','west.phone','matched'],
    table_grant:['整表授权','多读了一列','整表 SELECT 覆盖了原本未批准的控制列。华东以外的行仍然不可见。','east.control_only','matched'],
    inherited:['叠加组角色','两条路径叠加，华南也能读七列','订单角色给华东六列，组角色给两区三列。列授权合并后有七列，宽松行策略也会合并。连组角色没授予的华南订单号都能读到。','south.order_id','residual'],
    residual:['撤掉直接角色','只撤一条路径，仍能读六项','复核目标已改为全部撤销。组成员关系还在，华东、华南各可读取客户大区、手机尾号和控制列。','south.phone','revoked'],
    no_policy:['行策略缺失','六列可查，却拿不到这一单','表已启用行安全。当前员工没有适用的行策略。对照账号确认四个区域都有订单，员工查询六列都返回空结果。','east.order_id','matched'],
    bad_mask:['掩码值异常','列名没变，手机尾号却错了','能读到的六列与批准范围一致。华东手机号仍是星号加四位数字，但尾号和独立预期不一致。','east.phone','repaired'],
    repaired:['修复后复查','再核对返回值','重新检查华东手机尾号、六列范围与其他区域。当前样本的尾号已与独立预期相符。','east.phone','bad_mask'],
    revoked:['全部撤销','两条路径都已移除','目标是零访问。本次测试账号对七个字段都没有读取权限，四个区域的全部探针均被拒绝。','east.region','matched']
  };
  const same=(a,b)=>Array.isArray(a)&&a.length===b.length&&a.every((v,i)=>v===b[i]);
  const ordinal=i=>String(i+1).padStart(2,'0');
  // These are the controls for this version, independent of its observed cell counts.
  function fixture(id){
    const relief=id==='inherited'||id==='residual';
    const direct=id!=='residual'&&id!=='revoked';
    const table=id==='table_grant';
    const rights=columns.map((c,i)=>Boolean(table||(direct&&i<6&&!(id==='missing_column'&&i===5))
      ||(relief&&['region','phone','control_only'].includes(c))));
    const scope=relief?['east','south']:id==='wide_rows'?regions:
      id==='no_policy'||id==='revoked'?[]:['east'];
    return {direct,relief,table,rights,scope};
  }
  function validate(d) {
    const ensure=ok=>{if(!ok)throw Error('Invalid grant acceptance evidence')};
    ensure(d?.schema==='grant-acceptance/1'&&d.synthetic===true&&/^17\.\d+$/.test(d.postgres));
    ensure(d.subject==='E101'&&d.home==='east'&&d.role==='orders'&&d.days===30&&d.action==='order_lookup'&&d.asset==='order_masked');
    ensure(same(d.columns,columns)&&same(d.regions,regions)&&same(d.cases.map(x=>x.id),Object.keys(cases)));
    const sum={scenarios:d.cases.length,passed:0,cells:0,visible:0,filtered:0,denied:0,extra:0,missing:0,bad_mask:0};
    for(const row of d.cases) {
      const none=['residual','revoked'].includes(row.id);
      const setup=fixture(row.id);
      ensure(row.direct_path===setup.direct&&row.group_path===setup.relief&&row.table_select===setup.table);
      ensure(same(row.column_select,setup.rights));
      ensure(row.expected===(none?'none':'approved')&&row.cells.length===4&&row.column_select.length===7&&row.mask.length===4);
      ensure([row.direct_path,row.group_path,row.table_select,...row.column_select].every(v=>typeof v==='boolean'));
      const counts={visible:0,denied:0,filtered:0,extra:0,missing:0,bad_mask:0,expected:none?0:6};
      row.cells.forEach((line,r)=>{
        ensure(line.length===7);
        line.forEach((v,c)=>{
          ensure(Object.hasOwn(states,v));
          ensure(v===(!setup.rights[c]||!setup.rights[1]?'denied':setup.scope.includes(regions[r])?'visible':'filtered'));
          const want=!none&&r===0&&c<6;
          counts[v]++; sum.cells++;
          counts.extra+=Number(v==='visible'&&!want);
          counts.missing+=Number(v!=='visible'&&want);
        });
        ensure(row.mask[r]===(line[2]!=='visible'?'unobserved':row.id==='bad_mask'?'mismatch':'verified'));
        if(row.mask[r]==='mismatch')counts.bad_mask++;
      });
      for(const [k,n] of Object.entries(counts)){
        ensure(row.counts[k]===n);
        if(k!=='expected')sum[k]+=n;
      }
      const clean=!none||!(row.direct_path||row.group_path||row.column_select.some(Boolean));
      ensure(row.passed===(clean&&!(counts.extra||counts.missing||counts.bad_mask)));
      sum.passed+=Number(row.passed);
    }
    for(const [k,n] of Object.entries(sum))ensure(n===d.totals[k]);
  }
  function link(id,text){
    return `<a class="g-link" href="#acceptance/${id}">${text} →</a>`;
  }
  function result(row,r,c){
    const expected=row.expected==='approved'&&r===0&&c<6;
    const state=row.cells[r][c];
    const visible=state==='visible';
    const mismatch=c===2&&row.mask[r]==='mismatch';
    const [tone,label]=mismatch?['bad','错值']:visible?(expected?['ok','可见']:['bad','多开']):
      expected?['short','缺少']:state==='denied'?['deny','拒绝']:['empty','0 行'];
    return {expected,state,visible,mismatch,tone,label};
  }
  function matrix(row,fieldNames,names){
    return `<table class="ga-matrix" aria-label="按区域和字段核对实际结果">
      <thead><tr><th scope="col">查询字段</th>${names.map(n=>`<th scope="col">${n}</th>`).join('')}</tr></thead>
      <tbody>${columns.map((key,c)=>`<tr><th scope="row">${fieldNames[c]}<code>${key}</code></th>
        ${regions.map((area,r)=>{
          const {tone,label,state}=result(row,r,c);
          return `<td><button type="button" class="ga-${tone}" data-cell="${area}.${key}" tabindex="-1" aria-pressed="false"
            aria-label="${names[r]}，${fieldNames[c]}，${label}，${states[state]}">${label}</button></td>`;
        }).join('')}</tr>`).join('')}</tbody>
      </table>`;
  }
  function inspect(row,fieldNames,names,r,c) {
    const col=columns[c], area=regions[r];
    const {expected,state,visible,mismatch}=result(row,r,c);
    const invalid=mismatch||visible!==expected;
    const observation=state==='denied'?'权限检查失败，SQLSTATE 42501。':
      state==='filtered'?'SQL 执行成功。该区有对照行，本次没有返回。':
      c===2?(mismatch?'遮罩外观正常，尾号和该区预期不符。':'遮罩及尾号与该区预期一致。'):
      'SQL 执行成功，取到一个非空值。';
    return `<div class="ga-split"><h3>${names[r]} · ${fieldNames[c]}</h3>
        <span class="ga-badge ${invalid?'fail':''}">${invalid?'需处理':'符合预期'}</span></div>
      <dl class="ga-details">
        <div><dt>预期</dt><dd>${expected?'应可读':'不可见'}</dd></div>
        <div><dt>有列读取权</dt><dd>${row.column_select[c]?'是':'否'}</dd></div>
        <div><dt>执行结果</dt><dd>${states[state]}</dd></div>
      </dl>
      <p>${observation}${row.id==='inherited'&&r===1&&[0,3,4,5].includes(c)?'单看任一路径都读不到这一格，两条路径同时生效才可读。':''}</p>
      <code class="ga-code">${col}　·　region = '${area}'</code>
      ${c===6?'<p class="ga-small">仅供本次验证的控制列，不属于原订单目录。</p>':
      `<a href="#map/order_masked.${col}" class="g-link">追到数据地图中的该列 →</a>`}`;
  }
  function combined(d) {
    const casesById=new Map(d.cases.map(v=>[v.id,v]));
    const read=id=>new Set(casesById.get(id).cells.flatMap((row,i)=>row.flatMap((v,j)=>
      v==='visible'?[regions[i]+'.'+columns[j]]:[])));
    const direct=read('matched'), group=read('residual');
    const simple=new Set([...direct,...group]), actual=read('inherited');
    const extra=[...actual].filter(key=>!simple.has(key));
    return {extra,html:`<div class="ga-combo"><div class="ga-split">
        <h3>两个角色分开算，会漏掉 ${extra.length} 格</h3>
        <button type="button" id="ga-highlight" aria-pressed="false">标出这 ${extra.length} 格</button></div>
        <p>直接角色 ${direct.size} 格，加上组角色 ${group.size} 格，减掉 ${direct.size+group.size-simple.size} 格重复，得到 ${simple.size} 格。合并生效后查到 ${actual.size} 格。只按路径取并集，会漏算华南的订单号、履约状态、售后进度和服务名称。</p>
      </div>`};
  }
  function paths(row) {
    const grants=row.column_select.filter(Boolean).length;
    const route=(present,text)=>`<li class="${present?'':'off'}"><span>${present?'生效':'无'}</span><code>${text}</code></li>`;
    return `<section class="g-panel ga-panel">
      <div class="ga-split"><h3>授权路径</h3><code>ga_reader</code></div>
      <ul class="ga-routes">${route(row.direct_path,'直接加入 ga_orders')}${route(row.group_path,'经过 ga_team → ga_relief')}</ul>
      <p>整表读取权<b>${row.table_select?'有':'无'}</b>，可读列<b>${grants} / 7</b>。列权限探针无法证明实际行范围或掩码正确。</p>
      </section>`;
  }
  function methodology(d) {
    const s=d.totals;
    return `<details class="g-panel ga-method">
      <summary>核查全部 ${s.scenarios} 个场景与 ${s.cells} 次查询的口径</summary>
      <p>临时 PostgreSQL ${d.postgres}。一个普通登录，七个字段，四个区域各一行合成订单。十种配置依次切换，使用单列条件查询检查结果。登录不是表所有者，也没有绕过行策略的权限。每条查询还要读取筛选条件中的区域列。</p>
      <p>本次 ${s.visible} 次返回一行、${s.filtered} 次成功但零行、${s.denied} 次因权限不足被拒。与各场景的目标逐格比较，发现 ${s.extra} 项多开、${s.missing} 项缺少、${s.bad_mask} 项掩码值不符。${s.passed} 组完全符合设定，其余为刻意引入的反例，不能当作企业错误率。</p>
      <p>这里检验已经投影后的测试表。只在给定样本上比对手机尾号，不验证生产脱敏算法。30 天是审批目标，本实验只检查各次配置切换后的读取。没有等待 30 天或连接真实业务系统。</p>
      <div class="ga-method-links"><a class="g-link" href="#request/wide">看原始申请 →</a><a class="g-link" href="#changes/mask_plain">核对同名列的保护变化 →</a></div>
      <code class="ga-code">.venv/bin/python scripts/verify_pg_grant_acceptance.py --check</code>
      <p>复算需要本机已准备好的隔离数据库镜像。以上为随页面保存的实测记录，页面只读。</p>
      </details>`;
  }
  window.renderAcceptance=(main,d,source,token='')=>{
    validate(d);
    const [key,query]=token.split('?');
    const row=d.cases.find(x=>x.id===key)||d.cases.find(x=>x.id==='inherited');
    const name=row.id;
    const params=new URLSearchParams(query);
    const index=d.cases.indexOf(row);
    const [label,title,reason,initial,next]=cases[name];
    const counts=row.counts;
    const combo=name==='inherited'?combined(d):null;
    const names=regions.map(id=>escape(source.company.regions[id]));
    const fieldNames=columns.map(col=>col==='control_only'?'额外控制列':
      escape(source.catalog.fields.find(f=>f.id==='order_masked.'+col).title));
    const mode=row.expected==='approved'?'华东六列 · 30 天':'全部撤销 · 零可读';
    const metric=(k,n,tone='')=>`<div><dt>${k}</dt><dd class="${n?tone:''}">${n}</dd></div>`;
    const picker=`<select class="g-select" aria-label="验收场景" id="ga-case">
      ${d.cases.map((v,i)=>`<option value="${v.id}" ${v.id===name?'selected':''}>${ordinal(i)}　${cases[v.id][0]}</option>`).join('')}
      </select>`;
    document.title=label+' · 授权验收 · Access Risk';
    main.innerHTML=`<div class="g-page-top"><div><h1>数据库授权验收</h1>
      <p>PostgreSQL ${d.postgres} 实测　·　E101 订单只读　·　独立合成环境</p></div>${picker}</div>
      <section class="g-panel ga-overview">
        <div><div class="ga-overline"><span class="ga-badge ${row.passed?'':'fail'}">${row.passed?'验收通过':'验收未通过'}</span>
          <span>目标　${mode}</span></div><h2>${title}</h2><p>${reason}</p></div>
        <dl class="ga-metrics">${metric('应可读',counts.expected)}${metric('实读',counts.visible)}${metric('多开',counts.extra,'extra')}${metric('缺少',counts.missing,'short')}${metric('错值',counts.bad_mask,'extra')}</dl>
      </section>
      <div class="ga-grid">
        <section class="g-panel ga-panel ga-data">
          <div class="ga-split"><h2>字段与区域</h2><span>每格一次查询</span></div>
          <button id="ga-peek" type="button" aria-controls="ga-observed"></button>
          ${matrix(row,fieldNames,names)}
          <p class="ga-small">点选任一格核对依据，也可用方向键移动。0 行表示查询成功但没有返回，拒绝表示无查询权限。</p>
          ${combo?.html||''}
        </section>
        <div class="ga-side">
          <section class="g-panel ga-panel" id="ga-observed" aria-live="polite" aria-atomic="true"></section>
          ${paths(row)}
          <section class="g-panel ga-panel ga-next">
            <div class="ga-split"><h3>继续对照</h3><span>${ordinal(index)} / ${d.cases.length}</span></div>
            ${link(next,cases[next][0])}
            ${name!=='matched'&&next!=='matched'?link('matched','回到华东六列基准'):link('bad_mask','查看掩码值异常')}
          </section>
        </div>
      </div>${methodology(d)}`;
    const buttons=new Map([...main.querySelectorAll('[data-cell]')].map(b=>[b.dataset.cell,b]));
    const info=main.querySelector('#ga-observed');
    const peek=main.querySelector('#ga-peek');
    info.tabIndex=-1;
    peek.addEventListener('click',()=>{info.focus({preventScroll:true});info.scrollIntoView({block:'center'})});
    if(combo){
      const toggle=main.querySelector('#ga-highlight');
      toggle.addEventListener('click',()=>{
        const enabled=toggle.getAttribute('aria-pressed')!=='true';
        toggle.setAttribute('aria-pressed',String(enabled));
        toggle.textContent=enabled?'取消标记':'标出这 '+combo.extra.length+' 格';
        for(const key of combo.extra)buttons.get(key).classList.toggle('ga-marked',enabled);
      });
    }
    let active;
    function choose(cell,focus=false) {
      const selected=buttons.get(cell)||buttons.get(initial);
      if(active){active.tabIndex=-1;active.setAttribute('aria-pressed','false')}
      active=selected;
      const [area,col]=active.dataset.cell.split('.');
      info.innerHTML=inspect(row,fieldNames,names,regions.indexOf(area),columns.indexOf(col));
      peek.textContent=active.getAttribute('aria-label').replaceAll('，',' · ')+'　↓';
      active.tabIndex=0;
      active.setAttribute('aria-pressed','true');
      if(focus)active.focus();
      const url='#acceptance/'+name+(initial===active.dataset.cell?'':'?cell='+active.dataset.cell);
      if(location.hash!==url)history.replaceState(null,'',url);
    }
    main.querySelector('#ga-case').addEventListener('change',e=>{location.hash='acceptance/'+e.target.value});
    for(const button of buttons.values()){
      button.addEventListener('click',()=>choose(button.dataset.cell));
      button.addEventListener('keydown',e=>{
        const keys=['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'];
        if(!keys.includes(e.key))return;
        e.preventDefault();
        const [area,col]=button.dataset.cell.split('.');
        const r=regions.indexOf(area)+(e.key==='ArrowLeft'?-1:e.key==='ArrowRight'?1:0);
        const c=columns.indexOf(col)+(e.key==='ArrowUp'?-1:e.key==='ArrowDown'?1:0);
        if(columns[c]&&regions[r])choose(regions[r]+'.'+columns[c],true);
      });
    }
    choose(params.get('cell'));
  };
})();
