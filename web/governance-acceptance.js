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
    const expected=expectedHere(row,r,c);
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

  function bindCells(main,row,fieldNames,names,initial,slug,chosen,sync,onSelect){
    const buttons=new Map([...main.querySelectorAll('[data-cell]')].map(b=>[b.dataset.cell,b]));
    const info=main.querySelector('#ga-observed');
    const peek=main.querySelector('#ga-peek');
    info.tabIndex=-1;
    peek.addEventListener('click',()=>{info.focus({preventScroll:true});info.scrollIntoView({block:'center'})});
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
      if(onSelect)onSelect(active.dataset.cell);
      const url='#acceptance/'+slug+(initial===active.dataset.cell?'':'?cell='+active.dataset.cell);
      sync(url);
    }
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
    choose(chosen);
    return buttons;
  }

  // A grid index names one observed policy. The job mask only changes the comparison.
  const choices=[0,2,3,4,5,6];
  const bit=(mask,i)=>!!(mask&(1<<i));
  const include=(mask,c)=>c===1||bit(mask,choices.indexOf(c)+4);
  const expectedHere=(row,r,c)=>c<6&&(row.requiredAreas===undefined?
    row.expected==='approved'&&r===0:bit(row.requiredAreas,r));
  function readGrid(grid,code,job) {
    const encoded=grid.cells[code],states={V:'visible',D:'denied',F:'filtered'};
    const cells=regions.map((_,i)=>columns.map((_,j)=>states[encoded[i*7+j]]));
    return {id:'grid',cells,requiredAreas:job,column_select:columns.map((_,j)=>include(code,j)),
      mask:cells.map(row=>row[2]==='visible'?'verified':'unobserved')};
  }
  function compare(row) {
    const counts={required:0,visible:0,missing:0,extra:0,bad_mask:0,denied:0,filtered:0,missing_denied:0,missing_filtered:0};
    const differences={missing:[],extra:[],bad_mask:[]};
    row.cells.forEach((line,r)=>line.forEach((state,c)=>{
      const {expected,visible,mismatch}=result(row,r,c);
      const identity=[regions[r],columns[c]];
      counts[state]++;
      if(expected)counts.required++;
      if(expected&&!visible){differences.missing.push(identity);counts['missing_'+state]++;}
      if(!expected&&visible)differences.extra.push(identity);
      if(mismatch)differences.bad_mask.push(identity);
    }));
    for(const [k,d] of Object.entries(differences))counts[k]=d.length;
    const status=Object.values(differences).some(x=>x.length)?'mismatch':'match';
    return {counts,status,...differences};
  }
  function evidence(d) {
    const bundle=window.GRANT_COMPARISON, g=bundle?.grid;
    const ensure=ok=>{if(!ok)throw Error('Unexpected duty or grid evidence')};
    ensure(bundle?.schema==='grant-comparison/2'&&bundle.continuing.length===10&&
      g.schema==='accessrisk/pg-grid-1'&&g.postgres===d.postgres&&g.synthetic===true&&
      same(g.regions,regions)&&same(g.columns,columns)&&same(g.statements,['direct','prepared'])&&
      same(g.selection_bits,[...regions,...choices.map(c=>columns[c])])&&g.cells.length===1024);
    d.cases.forEach((sample,i)=>{
      const item=bundle.continuing[i], other=compare({...sample,requiredAreas:1});
      ensure(item.id===sample.id&&other.status===item.status);
      for(const k of ['missing','extra','bad_mask'])ensure(JSON.stringify(other[k])===JSON.stringify(item[k]));
      for(const [k,n] of Object.entries(other.counts))ensure(item.counts[k]===n);
    });
    const t=g.totals;
    ensure(t.probes===1024&&t.statements_per_reader===28672&&t.comparisons===15360&&t.duty_sets===15&&
      t.same_count===1440&&t.same_count_mismatch===1425&&t.match===15);
    for(let mask=0;mask<1024;mask++){
      const text=g.cells[mask];
      ensure(typeof text==='string'&&text.length===28);
      for(let i=0;i<28;i++)ensure(text[i]===(!include(mask,i%7)?'D':bit(mask,Math.floor(i/7))?'V':'F'));
    }
    return bundle;
  }
  function tabs(active,name) {
    const sample=name==='grid'?'residual':name;
    return `<div class="ga-nav"><nav class="ga-tabs" aria-label="核对目标">${[
      ['original',sample,'变更验收'],['working','working~'+sample,'在岗复核'],['grid','grid~547~1','权限试配'],
      ['team','team~group-first~1','共享组调整']
    ].map(([id,slug,title])=>`<a href="#acceptance/${slug}" ${id===active?'aria-current="page"':''}>${title}</a>`).join('')}</nav>
      <a class="ga-audit-link" href="#acceptance/audit~497~3" ${active==='audit'?'aria-current="page"':''}>抽查顺序</a></div>`;
  }
  function picker(d,name) {
    return `<select class="g-select" aria-label="验收场景" id="ga-case">
      ${d.cases.map((v,i)=>`<option value="${v.id}" ${v.id===name?'selected':''}>${ordinal(i)}　${cases[v.id][0]}</option>`).join('')}
    </select>`;
  }
  function settings(code,job,fieldNames,names) {
    const switcher=(key,enabled,title,lock=false)=>`<button type="button" data-scope="${key}" aria-pressed="${enabled}" ${lock?'disabled':''}>${title}</button>`;
    const area=(mask,prefix)=>names.map((name,i)=>switcher(prefix+i,bit(mask,i),name,
        prefix==='d'&&(1<<i)===mask)).join('');
    const selected=columns.map((_,i)=>switcher('c'+i,include(code,i),fieldNames[i],i===1)).join('');
    return `<section class="g-panel ga-editor" aria-label="权限与岗位对照">
      <fieldset><legend>岗位需要</legend><div>${area(job,'d')}</div></fieldset>
      <fieldset><legend>行策略允许</legend><div>${area(code,'r')}</div></fieldset>
      <fieldset><legend>组授权可读</legend><div>${selected}</div></fieldset>
      <div class="ga-actions">
        <span>每个工作区域需要六列。客户大区是查询条件，始终可读。</span>
        <div><button type="button" data-scope="reset">恢复示例</button>
          <button type="button" data-scope="align" ${code===(496|job)?'disabled':''}>按岗位试配</button></div>
      </div></section>`;
  }
  function decision(counts,working,name) {
    const {missing,extra,visible,required,bad_mask:bad}=counts;
    if(bad)return ['六格范围相符，手机尾号有误','受保护字段还要核对实际值。当前数据符合掩码格式，尾号与该区独立存根不一致。'];
    if(!missing&&!extra)return ['所需的 '+required+' 格全部匹配',
      '所选工作区域的六列都有数据，区域外和控制列均不可读。结论只覆盖当前配置与样例行。'];
    if(working&&name==='revoked')return ['已经全部撤销，在岗工作会中断',
      '撤权的验收目标已经达成。若员工还负责华东订单查询，六项必需权限全部缺失。先确认是否已完成工作交接。'];
    if(working&&name==='residual')return ['能读六格，仍缺华东四格',
      '华东订单号、履约状态、售后进度和服务名称无法读取。留下的权限还允许读取华南三格，以及华东的控制列。'];
    if(required===visible)return [`数量相同，仍有 ${missing} 格错位`,
      '仅比较总数会通过。查看表格中的“缺少”和“多开”，核对具体的区域与字段。'];
    const aspects=[missing?'缺少 '+missing+' 格':'',extra?'多开 '+extra+' 格':''].filter(Boolean);
    return [aspects.join('，'),missing?
      `缺口中有 ${counts.missing_denied} 格缺列权限，${counts.missing_filtered} 格有查询权限却没有返回行。先查清缺口，再评估能否收回多余范围。`:
      '当前岗位的工作可以完成，但仍有超出岗位需要的读取。可选中任意一格检查查询结果。'];
  }
  function comparison(main,d,source,token,sync) {
    const bundle=evidence(d);
    const [id,params,...rest]=token.split('?');
    const match=/^grid~(0|[1-9]\d{0,3})~([1-9]|1[0-5])$/.exec(id);
    const suffix=/^working~([a-z_]+)$/.exec(id);
    const working=!!suffix;
    const index=working?d.cases.findIndex(r=>r.id===suffix[1]):-1;
    if(rest.length||(params!==undefined&&!/^cell=(east|south|north|west)\.(order_id|region|phone|state|case_status|service|control_only)$/.test(params))||(!working&&!match)||(working&&index<0)||(match&&Number(match[1])>1023))
      throw Error('Unknown setting');
    let code=working?null:Number(match[1]), job=working?1:Number(match[2]);
    const active=working?'working':'grid';
    const name=working?d.cases[index].id:'grid';
    const names=regions.map(id=>escape(source.company.regions[id]));
    const fieldNames=columns.map(col=>col==='control_only'?'额外控制列':
      escape(source.catalog.fields.find(f=>f.id==='order_masked.'+col).title));
    const label=working?'在岗权限复核':'按岗位试配权限';
    const desc=working?'E101 继续负责华东订单查询。沿用同一组 PostgreSQL 实测，按在岗需要重新核对。':
      '独立合成账户 · 从 1,024 组 PostgreSQL 实测中选取一组，调整工作区域查看差异。';
    document.title=label+' · 授权验收 · Access Risk';
    let chosen=new URLSearchParams(params).get('cell');
    const byName=(r,c)=>regions[r]+'.'+columns[c];
    function draw(focus){
      const row=working?{...d.cases[index],requiredAreas:1}:readGrid(bundle.grid,code,job);
      const report=working?bundle.continuing[index]:compare(row);
      const {counts}=report, ok=report.status==='match';
      const [title,text]=decision(counts,working,name);
      const metric=(k,n,tone='')=>`<div><dt>${k}</dt><dd class="${n?tone:''}">${n}</dd></div>`;
      const original=working?(row.expected==='approved'?'批准华东六列':'全部撤销'):'';
      const note=working?`<section class="g-panel ga-panel ga-next ga-again">
        <h3>同一份结果，两种问法</h3>
        <a href="#acceptance/${name}"><span>${original}</span><b>${row.passed?'验收通过':'验收未通过'} ↗</b></a>
        <div><span>继续负责华东订单</span><b>${ok?'匹配':'需处理'}</b></div>
        <p>${row.expected==='none'?'已交接的工作可按全部撤销来验收。员工若继续在岗，仍需查询华东六列。':'这次变更目标与在岗工作都要求华东六列。可切换到撤掉直接角色或全部撤销，比较不同目标下的判断。'}</p>
        <a class="g-link" href="#acceptance/working~${name==='residual'?'revoked':'residual'}">${name==='residual'?'看完全撤销后的结果':'看撤掉直授后剩下什么'} →</a></section>`:
        `<section class="g-panel ga-panel ga-next ga-presets"><h3>试一组同数量的权限</h3>
          <a href="#acceptance/grid~498~1">六列齐全，区域不对 →</a>
          <a href="#acceptance/grid~993~1">同一区域，缺一列又多一列 →</a>
          <a href="#acceptance/grid~547~1">两区三列，共有六格 →</a>
          ${job===1?`<a href="#acceptance/audit~${code}~3">抽查当前配置的前三格 →</a>`:''}
        </section>`;
      const instructions=working?`python3.12 -ISB research/grant_reconciliation/run.py --case ${name}`:
        `python3.12 -ISB research/grant_reconciliation/database/run.py --case ${code} ${regions.filter((_,i)=>bit(job,i)).join(',')}`;
      const wasOpen=main.querySelector('#ga-replay')?.open;
      main.innerHTML=`<div class="g-page-top"><div><h1>${label}</h1><p>${desc}</p></div>
          ${working?picker(d,name):'<span class="ga-setting">配置 '+String(code).padStart(4,'0')+'</span>'}</div>
        ${tabs(active,name)}
        ${working?'':settings(code,job,fieldNames,names)}
        <section class="g-panel ga-overview" aria-live="polite" data-summary="${report.status}">
          <div><div class="ga-overline"><span class="ga-badge ${ok?'':'fail'}">${ok?'岗位匹配':'需处理'}</span>
            <span>${working?'变更目标 · '+original:'工作区域 · '+names.filter((_,i)=>bit(job,i)).join('、')}</span></div>
            <h2>${title}</h2><p>${text}</p></div>
          <dl class="ga-metrics">${metric('岗位需要',counts.required)}${metric('实读',counts.visible)}${metric('多开',counts.extra,'extra')}${metric('缺少',counts.missing,'short')}${metric('错值',counts.bad_mask,'extra')}</dl>
        </section>
        <div class="ga-grid">
          <section class="g-panel ga-panel ga-data">
            <div class="ga-split"><h2>逐格对账</h2><span>${working?'原始读数 · '+cases[name][0]:'普通查询与预编译查询一致'}</span></div>
            <button id="ga-peek" type="button" aria-controls="ga-observed"></button>
            ${matrix(row,fieldNames,names)}
            <p class="ga-small">每格表示一个区域的一个字段。方向键可以移动。拒绝表示查询未获授权，0 行表示查询成功但没有可见记录。</p>
          </section>
          <div class="ga-side">
            <section class="g-panel ga-panel" id="ga-observed" aria-live="polite" aria-atomic="true"></section>${note}
          </div>
        </div>
        <details class="g-panel ga-method" id="ga-replay" ${wasOpen?'open':''}>
          <summary>如何复核与重跑</summary>
          <p>${working?'原始验收检查每次权限变更的目标。在岗复核把华东订单查询作为固定任务，重新检查相同的 10 组观测。仅有按需开通和修复后复查两组满足任务范围和值要求。':
          '每次只变更一个区域或一列。两个独立读连接各核对 28,672 格。1,024 组配置分别与 15 种工作范围对照，得到 15,360 组比较。1,440 组的总数相同，其中 15 组逐格匹配。每份读数被多次使用，这些比例不能代表企业发生率。'}</p>
          <code class="ga-code">${instructions}</code>
          <p>PostgreSQL ${d.postgres} · 本地合成数据 · 该命令离线核对快照。页面不会连接数据库，也不会修改授权。</p>
        </details>`;
      const slug=working?id:'grid~'+code+'~'+job;
      const first=[...report.bad_mask,...report.missing,...report.extra][0]?.join('.')||
        byName(regions.findIndex((_,i)=>bit(job,i)),0);
      bindCells(main,row,fieldNames,names,first,slug,chosen,sync,cell=>{chosen=cell;});
      if(working){
        main.querySelector('#ga-case').addEventListener('change',e=>{location.hash='acceptance/working~'+e.target.value});
        return;
      }
      for(const button of main.querySelectorAll('[data-scope]')){
        button.addEventListener('click',()=>{
          try{validate(d);evidence(d);}
          catch{
            main.innerHTML='<div class="g-panel ga-panel" role="alert"><h2>无法确认这组读数</h2><p>快照与当前页面不一致。请重新载入同一版本。</p></div>';
            return;
          }
          const k=button.dataset.scope, idx=Number(k[1]);
          if(k==='reset'){code=547;job=1;}
          else if(k==='align')code=496|job;
          else if(k[0]==='d')job^=1<<idx;
          else if(k[0]==='r')code^=1<<idx;
          else code^=1<<(4+choices.indexOf(idx));
          chosen=null;
          draw(k);
        });
      }
      if(focus){
        const target=main.querySelector(`[data-scope="${focus}"]`);
        (target?.disabled?main.querySelector('[data-scope="reset"]'):target)?.focus({preventScroll:true});
      }
    }
    draw();
  }

  window.renderAcceptance=(main,d,source,token='',sync)=>{
    validate(d);
    if(/^audit(~|$)/.test(token)){
      return window.renderGrantAudit(main,evidence(d).grid,token,sync,tabs('audit','inherited'));
    }
    if(/^team(~|$)/.test(token)){
      const bundle=evidence(d);
      return window.renderGrantTeam(main,bundle,token,sync,tabs('team','inherited'));
    }
    if(/^(grid|working)(~|$)/.test(token))return comparison(main,d,source,token,sync);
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
    document.title=label+' · 授权验收 · Access Risk';
    main.innerHTML=`<div class="g-page-top"><div><h1>数据库授权验收</h1>
      <p>PostgreSQL ${d.postgres} 实测　·　E101 订单只读　·　独立合成环境</p></div>${picker(d,name)}</div>
      ${tabs("original",name)}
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
    const buttons=bindCells(main,row,fieldNames,names,initial,name,params.get('cell'),sync);
    if(combo){
      const toggle=main.querySelector('#ga-highlight');
      toggle.addEventListener('click',()=>{
        const enabled=toggle.getAttribute('aria-pressed')!=='true';
        toggle.setAttribute('aria-pressed',String(enabled));
        toggle.textContent=enabled?'取消标记':'标出这 '+combo.extra.length+' 格';
        for(const key of combo.extra)buttons.get(key).classList.toggle('ga-marked',enabled);
      });
    }
    main.querySelector('#ga-case').addEventListener('change',e=>{location.hash='acceptance/'+e.target.value});
  };
})();
