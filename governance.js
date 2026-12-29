(() => {
  'use strict';
  const data = window.GOVERNANCE;
  const main = document.querySelector('#work');
  const modal = document.querySelector('#gov-modal');
  const onWeb = location.protocol === 'http:' && ['127.0.0.1', 'localhost'].includes(location.hostname);
  let current;
  let epoch = 0;
  let noticeTimer;
  const paths = {
    transfer:'<path d="M3 7h17m-5-5 5 5-5 5M21 17H4m5 5-5-5 5-5"/>',
    lineage: '<path d="M6 12h3a4 4 0 0 0 4-4V6h5M9 12a4 4 0 0 1 4 4v2h5"/><circle cx="4" cy="12" r="2"/><circle cx="20" cy="6" r="2"/><circle cx="20" cy="18" r="2"/>',
    eye: '<path d="M2 12C7 2 17 2 22 12 17 22 7 22 2 12Z"/><circle cx="12" cy="12" r="3"/>',
    audit: '<path d="M12 2 3 6v6c0 5 5 8 9 10 4-2 9-5 9-10V6Z"/><path d="m8 12 2.6 2.6 5.4-5.4"/>',
    brief: '<rect x="2" y="7" width="20" height="14" rx="2.5"/><path d="M8 7V4h8v3M2 12q10 3 20 0m-10 0v3"/>',
    grid: '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M3 9h18M3 15h18M9 3v18M15 3v18"/>',
    sidebar: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M9 4v16"/>',
    plus: '<circle cx="12" cy="12" r="9"/><path d="M8 12h8m-4-4v8"/>',
    out: '<path d="M6 18 18 6M7 6h11v11"/>',
    scope: '<path d="M9 3H5a2 2 0 0 0-2 2v4m12-6h4a2 2 0 0 1 2 2v4M3 15v4a2 2 0 0 0 2 2h4m12-6v4a2 2 0 0 1-2 2h-4"/><circle cx="12" cy="12" r="4"/>',
    minus: '<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/>',
    queue: '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M7 8h1m3 0h6M7 12h1m3 0h6M7 16h1m3 0h4"/>',
    review: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6m-12 7 2.5 2.5L16 12"/>',
    history: '<path d="M3 12a9 9 0 1 1 2 5M3 5v7h6m3-5v5l3 2"/>',
    map: '<path d="M2 5l7-3 6 3 7-3v17l-7 3-6-3-7 3zM9 2v17m6-14v17"/>',
    staff: '<circle cx="9" cy="7" r="3.5"/><path d="M2 21v-2a6 6 0 0 1 6-6h2a6 6 0 0 1 6 6v2M16 4a3.5 3.5 0 0 1 0 7m2 3a6 6 0 0 1 4 6"/>',
    research: '<path d="M8 3h8M10 3v6l-7 10a1.5 1.5 0 0 0 1 2h16a1.5 1.5 0 0 0 1-2L14 9V3M7 14h10"/>',
    time: '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
    layers: '<path d="m12 2 10 5-10 5L2 7zM2 12l10 5 10-5M2 17l10 5 10-5"/>',
    screen: '<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M7 21h10m-5-4v4M6 11h3l2-4 3 6 2-3h2"/>',
    help: '<circle cx="12" cy="12" r="9"/><path d="M9 9a3 3 0 1 1 4 2.9c-1.1.4-1 1.1-1 1.9M12 17h.01"/>',
    arrow: '<path d="M4 12h16m-7-7 7 7-7 7"/>',
    close: '<path d="M6 6l12 12M6 18 18 6"/>',
    down: '<path d="m6 9 6 6 6-6"/>',
    tune: '<path d="M4 7h4m4 0h8m-16 10h8m4 0h4"/><circle cx="10" cy="7" r="2.3"/><circle cx="14" cy="17" r="2.3"/>',
    save: '<path d="M12 3v12M7 10l5 5 5-5M4 16v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"/>',
    next: '<path d="m9 6 6 6-6 6"/>',
    check: '<path d="M4 13l5 5 11-12"/>',
    alert: '<path d="M12 3 2 21h20zM12 9v4m0 4v.02"/>',
    search: '<circle cx="10.5" cy="10.5" r="7.5"/><path d="m16 16 5 5"/>',
    lock: '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 4v3"/>',
    play: '<path d="M6 4v16l14-8z"/>',
    reload: '<path d="M21 11a9 9 0 1 0-2 7M21 4v7h-7"/>'
  };
  const svg = key => `<svg aria-hidden="true" class="gov-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${paths[key]}</svg>`;
  const esc = text => String(text ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  document.querySelectorAll('[data-icon]').forEach(el => {el.innerHTML = svg(el.dataset.icon)});
  // On small screens keep direct links in a scrollable strip, expandable into a full menu.
  const shell=document.querySelector('.gov-shell');
  const sidebarToggle=document.querySelector('#gov-toggle');
  const mobile=matchMedia('(max-width:1030px)');
  let desktopOpen=true, mobileOpen=false;
  function showNavigation(open) {
    if(mobile.matches) mobileOpen=open;
    else desktopOpen=open;
    shell.dataset.expanded=String(open);
    sidebarToggle.setAttribute('aria-expanded',String(open));
    const label=mobile.matches?(open?'收起模块列表':'展开全部模块'):(open?'收起侧栏':'展开侧栏');
    sidebarToggle.setAttribute('aria-label',label);
    sidebarToggle.title=label;
  }
  sidebarToggle.addEventListener('click',event=>{
    showNavigation(mobile.matches?!mobileOpen:!desktopOpen);
    if(mobile.matches && mobileOpen && !event.detail)
      document.querySelector('.gov-nav [aria-current]')?.focus({preventScroll:true});
  });
  mobile.addEventListener('change',()=>showNavigation(mobile.matches?mobileOpen:desktopOpen));
  const navStrip=document.querySelector('.gov-nav');
  function scrollHints() {
    const left=navStrip.scrollLeft>2;
    const right=navStrip.scrollWidth-navStrip.clientWidth-navStrip.scrollLeft>2;
    navStrip.dataset.fade=left&&right?'both':left?'left':right?'right':'none';
  }
  navStrip.addEventListener('scroll',scrollHints,{passive:true});
  if(typeof ResizeObserver==='function') new ResizeObserver(scrollHints).observe(navStrip);
  scrollHints();
  document.querySelector('.gov-nav').addEventListener('click',event=>{
    if(mobile.matches && event.target.closest('a')) showNavigation(false);
  });
  shell.addEventListener('keydown',event=>{
    if(event.key==='Escape' && mobile.matches && shell.dataset.expanded==='true') {
      showNavigation(false);
      sidebarToggle.focus();
    }
  });
  showNavigation(!mobile.matches);
  if (!data || data.schema !== 'governance-lab/2') {
    main.innerHTML = '<h1>缺少审核快照</h1><p>请核对 governance-data.js 是否与此页面放在同一目录。</p>';
    return;
  }
  const {company, catalog, cases} = data;
  const {people, duties, actions, roles, regions} = company;
  const indexed = list => Object.fromEntries(list.map(v => [v.id, v]));
  const systems = indexed(catalog.systems);
  const fields = indexed(catalog.fields);
  const assets = indexed(catalog.assets);
  const labels = {transition:'调岗与兼岗',request:'开通前审核',inventory:'存量复核',batch:'批量盘点',joint:'组合试撤',map:'企业数据地图',changes:'目录变更影响',directory:'员工与角色',shared:'共享角色调整',clarify:'核实任务依据',research:'方法与实验',intake:'自定义演练',acceptance:'授权验收',fields:'字段必要性',pairing:'脱敏工单联查',queue:'申请复核队列',influence:'字段影响实验'};
  const isKey = (d,k) => Object.prototype.hasOwnProperty.call(d,k);
  const online = document.querySelector('#gov-connection');
  const notice = text => {
    const n = document.querySelector('#gov-notice');
    n.textContent = text; n.hidden = false;
    clearTimeout(noticeTimer); noticeTimer = setTimeout(()=> {n.hidden = true}, 4000);
  };
  document.querySelector('#gov-date').textContent=company.as_of;
  if (onWeb) {
    fetch('api/governance/status',{cache:'no-store'}).then(r=>r.ok?r.json():null).then(json=>{
      if (json?.schema === data.schema && json?.catalog === company.catalog_sha256 && json.directory_revision===data.directory_revision) {
        online.textContent='本机复算可用';
        online.dataset.live='true';
      } else if (json) {
        online.textContent='快照有更新，请刷新';
        online.dataset.live='stale';
      }
    }).catch(()=>{});
  }
  const waiting = new Map();
  function asset(path) {
    if (!waiting.has(path)) {
      const pending = new Promise((resolve,reject)=>{
        const style = path.endsWith('.css');
        const tag = document.createElement(style?'link':'script');
        if(style){tag.rel='stylesheet';tag.href=path}
        else tag.src=path;
        tag.onload=resolve;
        tag.onerror=()=>{tag.remove();waiting.delete(path);reject(new Error('asset unavailable'))};
        document.head.append(tag);
      });
      waiting.set(path,pending);
    }
    return waiting.get(path);
  }
  const modules={
    transition:{
      label:'调岗复核数据',assets:['governance-transition.css','transition-data.js','transition-activity.js','transition-readback.js','governance-transition.js'],
      back:'#inventory/transfer',backLabel:'回到单人复核',
      show:id=>window.renderTransition(main,window.TRANSITION_DATA,id,syncSelection,window.TRANSITION_ACTIVITY,window.TRANSITION_READBACK)
    },
    clarify:{
      label:'任务依据',assets:['governance-purpose.css','purpose-review-data.js','governance-purpose.js'],
      back:'#request/wide',backLabel:'回到开通前审核',show:id=>window.renderPurposeReview(main,id)
    },
    shared:{
      label:'共享角色方案',assets:['governance-shared.css','shared-review-data.js','governance-shared.js'],
      back:'#directory?role=order_admin',backLabel:'返回员工与角色',show:id=>window.renderSharedReview(main,id)
    },
    influence:{
      label:'字段影响实验',assets:['governance-influence.css','influence-data.js','governance-influence.js'],
      back:'#map/payment.order_id',backLabel:'返回数据地图',show:id=>window.renderInfluence(main,window.ACCESS_INFLUENCE,catalog,id)
    },
    queue:{
      label:'公开申请排序结果',assets:['governance-queue.css','approval-queue-data.js','governance-queue.js'],
      back:'#research/public',backLabel:'查看同岗模板实验',show:id=>window.renderApprovalQueue(main,window.APPROVAL_QUEUE,id)
    },
    pairing:{
      label:'工单联查实验',assets:['governance-pairing.css','case-pairing-data.js','governance-pairing.js'],
      back:'#request/bundle',backLabel:'回到联查申请',show:id=>window.renderCasePairing(main,window.CASE_PAIRING,id)
    },
    fields:{
      label:'字段和行范围实测',assets:['governance-fields.css','field-trials-data.js','row-trials-data.js','governance-fields.js'],
      back:'#map/reconciliation.delta_minor',backLabel:'回到对账差额',show:id=>window.renderFieldTrials(main,window.FIELD_TRIALS,window.ROW_TRIALS,id)
    },
    acceptance:{
      label:'数据库验收记录',assets:['governance-acceptance.css','grant-acceptance-data.js','grant-comparison-data.js','governance-team.css','governance-team.js','governance-audit.css','governance-audit.js','governance-acceptance.js'],
      back:'#request/wide',backLabel:'回到开通前审核',show:id=>window.renderAcceptance(main,window.GRANT_ACCEPTANCE,data,id,syncSelection)
    },
    intake:{
      label:'自定义演练报告',assets:['governance-intake.css','governance-intake-data.js','governance-intake.js'],
      back:'#request/wide',backLabel:'返回开通前审核',show:id=>window.renderIntake(main,data,id)
    },
    joint:{
      label:'组合试撤数据',assets:['governance-joint.css','governance-batch-data.js','joint-data.js','joint-model.js','joint-commit-data.js','joint-transfer-data.js','joint-calendar-data.js','governance-calendar.css','governance-scale.css','governance-scale.js','governance-calendar.js','governance-joint.js'],
      back:'#batch',backLabel:'返回批量盘点',show:id=>window.renderJointReview(main,id,syncSelection)
    },
    batch:{
      label:'独立盘点快照',assets:['governance-batch.css','governance-batch-data.js','governance-batch.js'],
      back:'#inventory/unused',backLabel:'回到单人示例',show:()=>window.renderGovernanceBatch(main)
    },
    public:{
      label:'公开样本汇总',assets:['governance-public.css','public-groups-data.js','governance-public.js'],
      back:'#research',backLabel:'返回方法与实验',show:()=>window.renderPublicGroups(main,window.PUBLIC_GROUPS)
    },
    changes:{
      label:'目录变更记录',assets:['governance-changes.css','catalog-changes-data.js','governance-changes.js'],
      back:'#map/customer.phone',backLabel:'返回数据地图',show:id=>window.renderChanges(main,window.CATALOG_CHANGES,data,id)
    }
  };
  async function openStudy(name,id){
    const turn=epoch;
    const {label,assets,back,backLabel,show}=modules[name];
    main.innerHTML=`<p class="g-empty" role="status">正在读取${label}…</p>`;
    try {
      await Promise.all(assets.map(asset));
      if(turn!==epoch)return;
      main.replaceChildren();
      show(id);
    } catch {
      if(turn!==epoch)return;
      // A completed but inconsistent data file must be fetched again after repair.
      for(const item of assets.slice(1,-1))waiting.delete(item);
      main.innerHTML=`<section class="g-panel g-study" ${name==='pairing'?'id="pairing"':name==='queue'?'id="queue-lab"':''}><div role="alert"><h2>未能读取${label}</h2></div>
        <p>请检查页面、组件和配套的 ${assets[1]} 是否完整。单人演示仍可使用。</p>
        <div class="g-bio-links"><button type="button" class="g-btn" data-op="retry-${name}">重试加载</button>
        <a class="g-link" href="${back}">${backLabel}</a></div></section>`;
    }
  }
  const trials = new Map();
  // A rapid series of edits can exhaust the browser's history update budget.
  // Replacing just the fragment also dispatches hashchange. Keep the current
  // controls, focus and preview when the event reflects our own edit.
  const editedLinks=[];
  function syncSelection(hash){
    if(location.hash===hash)return;
    try { history.replaceState(history.state,'',hash); } catch { /* Same-document fallback below. */ }
    if(location.hash===hash)return;
    const oldURL=location.href;
    try { location.replace(hash); } catch { /* Some local viewers disable navigation. */ }
    if(location.hash===hash) editedLinks.push([oldURL,location.href]);
    else notice('浏览器没有更新地址栏。复制链接前请重新选择。');
  }
  function ownEdit(event){
    if(!event)return false;
    const i=editedLinks.findIndex(([a,b])=>event.oldURL===a && event.newURL===b);
    if(i<0)return false;
    editedLinks.splice(0,i+1);
    return true;
  }
  function navigate(event) {
    if(ownEdit(event))return;
    if (location.hash === '#work') { main.focus(); return; }
    epoch++;
    if (modal.open) modal.close();
    current = null;
    let [section,id,...tail] = location.hash.slice(1).split('/');
    if(section==='influence' && event?.oldURL && !history.state?.fromField){
      const oldHash=new URL(event.oldURL).hash;
      const followed=[...main.querySelectorAll('.emap-influence')].some(a=>a.hash===location.hash);
      if(followed && oldHash.startsWith('#map/') && isKey(fields,oldHash.slice(5).split('?')[0]))
        history.replaceState({fromField:oldHash},'',location.href);
    }
    if(['shared','clarify','joint','acceptance','transition'].includes(section) && tail.length)id='invalid';
    if(section.startsWith('directory?'))section='directory';
    let prior=null;
    if(section==='trial') {
      prior=trials.get(id);
      if(prior) { section=prior.r.input.mode; id=prior.key; }
      else notice('临时试算只在本页保留。当前展示预设案例。');
    }
    if (section === 'requests') section='request';
    if (!isKey(labels, section) && section !== 'person') section='request';
    const tab = section==='person'?'directory':section;
    const sample=document.querySelector('#gov-sample');
    const publicData=section==='research' && id==='public';
    online.hidden=section==='research'||isKey(modules,section);
    sample.hidden=!online.hidden;
    sample.textContent=section==='transition'?(id?.startsWith('activity')?'IAM-UEBA · 公开汇总':'合成调岗演练'):section==='queue'?'OpenML · 公开申请汇总':publicData?'UCI · 公开样本汇总':['batch','joint'].includes(section)?'独立合成快照':section==='intake'?'只读 · 本地报告':'本地实验汇总';
    document.querySelector('#gov-date').hidden=publicData||section==='queue'||(section==='transition'&&!!id?.startsWith('activity'));
    document.title = labels[tab]+' · Access Risk';
    document.querySelector('#gov-section').textContent=labels[tab];
    document.querySelector('#gov-group').textContent=['acceptance','research','queue','fields','intake'].includes(tab)?'证据与验证':'访问治理';
    document.querySelectorAll('[data-page]').forEach(a=>{
      if (a.dataset.page===(tab==='clarify'?'request':['changes','pairing','influence'].includes(tab)?'map':['fields','queue'].includes(tab)?'research':tab)) {
        a.setAttribute('aria-current','page');
        const nav=a.parentElement;
        if(nav.scrollWidth>nav.clientWidth){
          const item=a.getBoundingClientRect(),bounds=nav.getBoundingClientRect();
          if(item.right>bounds.right-8||item.left<bounds.left+8)
            nav.scrollLeft+=item.left-bounds.left-(nav.clientWidth-item.width)/2;
        }
      }
      else a.removeAttribute('aria-current');
    });
    if(!['person','directory'].includes(section))directory?.clear();
    const fromPerson=main.classList.contains('gov-person');
    main.className='gov-'+section;
    main.replaceChildren();
    if (prior) {
      display(prior.r,prior.key,prior.live,true);
    } else if (isKey(modules,section)) {
      openStudy(section,id);
    } else if (section==='map') {
      const mapPath=location.hash.slice('#map/'.length);
      const [field,...query]=mapPath.split('?');
      if (window.renderEnterpriseMap) window.renderEnterpriseMap(main, field || 'customer.phone',query.join('?'));
      else main.textContent='地图组件未加载，请检查本地文件。';
    } else if (section==='directory' || section==='person') {
      renderDirectory(section==='person' && isKey(people,id)?id:null,fromPerson);
    } else if (section==='research' && id==='public') {
      document.title='同岗模板实验 · Access Risk';
      openStudy('public');
    } else if (section==='research') {
      renderResearch();
    } else {
      if (!isKey(cases,id) || cases[id].report.input.mode!==section) id=section==='request'?'wide':'unused';
      display(cases[id].report, id, false);
    }
    window.scrollTo({top:0,behavior:'instant'});
  }

  const tag = (text,tone='gray') => `<span class="g-tag ${tone}">${esc(text)}</span>`;
  const btn = (op,title,icon='',tone='') => `<button type="button" class="g-btn ${tone}" data-op="${op}">${icon?svg(icon):''}${esc(title)}</button>`;
  const roleNames = list => list.map(v=>roles[v].title).join('、') || '无需新增角色';
  const areaNames = list => list.length===4?'全公司 · 四区':list.map(v=>regions[v]).join('、');
  const state = {active:'在职',left:'已离职',moved:'已调岗'};
  const operation = {view:'查看',approve:'复核',submit:'录入',export:'下载'};
  const usage = {used:'近期使用',incomplete:'观察不足',dormant:'达到闲置阈值',new:'授权期短'};
  const protection = {plain:'原值',aggregate:'聚合',masked:'掩码',unknown:'待核验'};
  const fmt = n => n.toLocaleString('zh-CN');
  const byId = (person,id) => person.grants.find(g=>g.id===id);
  const inOffice = p => p.status!=='left';
  const actName = id => actions[id].title;
  const face = p => `<span class="g-face f${Number(p.id.slice(-1))%4}">${esc(p.name.slice(0,1))}</span>`;
  const personTitle = (p,status=false) => `<a class="g-person" href="#person/${p.id}" aria-label="查看${p.name}的角色与岗位">
    ${face(p)}<span><b>${p.name}</b><code>${p.id}</code>${status?tag(state[p.status],p.status==='active'?'ok':'warn'):''}<small>${p.department} · ${p.job} · 常驻${regions[p.region]}</small></span></a>`;
  const toMap = (key,text) => `<a class="g-to-map" href="#map/${key}">${svg('lineage')}${esc(text)}</a>`;
  const agenda = {request:['开通前审核','确认任务需要哪些数据，再检查新增权限与期限。'],
                  inventory:['存量复核','试算撤掉授权路径后，员工还能做什么。'],
                  directory:['员工与角色','从人事档案查到业务系统，核对每条角色授权能访问哪些数据。'],
                  research:['方法与实验','核对筛查规则、独立对照与模拟审计的证据。']};
  const pageTitle = (key,buttons='') => `<div class="g-page-top"><div><h1>${agenda[key][0]}</h1><p>${agenda[key][1]}</p></div>${buttons}</div>`;
  function chooseCase(mode, key) {
    const group = Object.entries(cases).filter(([,v])=>v.report.input.mode===mode);
    const options = group.map(([id,v],i)=> `<option value="${id}" ${id===key?'selected':''}>${String(i+1).padStart(2,'0')}　${v.title}</option>`).join('');
    return `<div class="g-tools">
        <label class="g-select"><select id="gov-case" aria-label="切换${group.length}个预设场景">
          ${key?'':'<option value="" selected disabled>自选模拟</option>'}${options}</select>${svg('down')}</label>
        ${btn('custom',mode==='request'?'调整申请':'调整来源','tune')}
      </div>`;
  }
  function scopeConsistent(r) {
    const input=r?.input, p=people[input?.subject];
    if(!p || !Array.isArray(r.scope) || !Array.isArray(r.sets?.selected))return false;
    let areas;
    if(input.mode==='inventory'){
      if(!Array.isArray(input.remove)||!input.remove.length)return false;
      const grants=input.remove.map(id=>byId(p,id));
      if(!grants.every(g=>g?.active && Array.isArray(g.areas)))return false;
      areas=new Set(grants.flatMap(g=>g.areas));
    }else{
      areas=new Set(input.scope==='all'?Object.keys(regions):[input.scope==='home'?p.region:input.scope]);
    }
    return areas.size>0 && r.scope.length===areas.size && new Set(r.scope).size===areas.size &&
      r.scope.every(zone=>isKey(regions,zone)&&areas.has(zone)) &&
      r.sets.selected.every(s=>areas.has(s?.region));
  }
  // Keep view-only filters separate from the source report and its exported sets.
  function permissionGrid(r) {
    const inventory=r.input.mode==='inventory', c=r.counts;
    const keys=rows=>new Set(rows.flatMap(row=>row.fields.map(field=>[row.action,row.region,field].join('/'))));
    const added=keys(r.sets.added), over=keys(r.sets.outside_added);
    const required=keys(r.sets.required), lost=keys(r.sets.lost);
    const categories=inventory?
      [['lost','不再持有','lost'],['residual','其他来源保留','held']]:
      [['outside_added','新增超配','excess'],['needed',r.counts.required&&[...required].every(k=>added.has(k))?'任务必需':'新增必需','needed'],
       ['extra','新增非必需','extra'],['held','已持有','held']];
    const classify=(row,field)=>{
      const id=[row.action,row.region,field].join('/');
      if(inventory)return lost.has(id)?'lost':'residual';
      if(!added.has(id))return 'held';
      return over.has(id)?'outside_added':required.has(id)?'needed':'extra';
    };
    const views=current.views;
    const chart=new Map(), selected=r.sets.selected;
    const areas=[...r.scope].sort();
    for(const row of selected) {
      if(!chart.has(row.action))chart.set(row.action,new Map());
      chart.get(row.action).set(row.region,row);
    }
    const link=(id,label,content,cls='')=>`<button type="button" class="${cls}" data-op="compare" data-set="${id}"
      aria-label="查看${esc(label)}" title="${esc(label)}" aria-controls="gov-breakdown">${content}</button>`;
    const filter=(id,label,rows)=>{
      const count=rows.reduce((n,row)=>n+row.fields.length,0);
      views.set(id,{label,rows,count});
      return count;
    };
    const legend=categories.map(([id,label,color])=>{
      const metric=Object.hasOwn(c,id);
      const rows=selected.map(row=>({...row,fields:row.fields.filter(field=>classify(row,field)===id)})).filter(row=>row.fields.length);
      if(!metric&&!rows.length)return '';
      const n=metric?c[id]:filter(id,label,rows);
      return link(id,label+' '+n+' 项',`<i class="g-unit ${color}"></i>${label} <strong>${n}</strong>`,
        `g-key ${metric?'g-metric':''} ${n&&id==='outside_added'?'attention':''}`);
    }).join('');
    const areaLabel=inventory?'试撤范围':'申请范围';
    const cells=Array.from(chart,([action,group])=>{
      const a=actions[action];
      const icon=a.external?'save':a.operation==='view'?'eye':'review';
      return `<tr><th scope="row">${svg(icon)}${esc(a.title)}</th>${areas.map(region=>{
        const row=group.get(region);
        if(!row)return '<td>—</td>';
        const id='cell-'+views.size, title=a.title+' · '+regions[region];
        filter(id,title,[row]);
        const symbols=row.fields.map(field=>categories.find(([k])=>k===classify(row,field)));
        const note=categories.map(([k,name])=>{
          const n=symbols.filter(([key])=>key===k).length;
          return n?name+' '+n+' 项':'';
        }).filter(Boolean).join('，');
        const marks=symbols.map(([,,color])=>`<i class="g-unit ${color}"></i>`).join('');
        return `<td>${link(id,title+' · '+note,marks,'g-cell')}</td>`;
      }).join('')}</tr>`;
    }).join('');
    const net=inventory?['after','撤后剩余']:['added','净新增'];
    return `<section class="g-permissions" aria-label="权限构成">
      <div class="g-range-title g-verdict-top">
        <div>${link('selected',areaLabel+' '+c.selected+' 项',`${areaLabel} <b><strong>${fmt(c.selected)}</strong></b> 项${svg('next')}`,'g-metric g-range')}
          ${link(net[0],net[1]+' '+c[net[0]]+' 项',`${net[1]} <strong>${c[net[0]]}</strong> 项${svg('next')}`,inventory?'g-net':'g-net g-metric')}</div>
        <button type="button" class="g-quiet" data-op="units" aria-label="操作 × 字段 × 区域，如何计数">${svg('help')}<span>计数规则</span></button>
      </div>
      <table class="g-matrix" aria-label="按操作和区域查看字段，每一格代表一项权限">
        <thead><tr><th scope="col">操作 / 区域</th>${areas.map(region=>`<th scope="col">${regions[region]}</th>`).join('')}</tr></thead>
        <tbody>${cells}</tbody>
      </table>
      <div class="g-legend" role="group" aria-label="按授权类别筛选">${legend}</div>
      <div class="g-coverage">
        <span>${svg('grid')} 每格 1 项，选择色块查看字段</span>
        ${link('missing','任务期缺口 '+c.missing+' 项，任务必需 '+c.required+' 项',`${svg(c.missing?'alert':'check')}任务期缺口 <strong>${c.missing}</strong> 项${svg('next')}`,'g-metric '+(c.missing?'attention':''))}
      </div>
    </section>`;
  }

  function compareTerms(r,p,plan) {
    const a=r.input, inventory=a.mode==='inventory';
    const sources=inventory?a.remove.map(id=>byId(p,id)):[];
    const roles=inventory?[...new Set(sources.map(g=>g.role))]:a.roles;
    const proposed=plan?.roles.length&&!inventory;
    const items=[
      [inventory?'试撤角色':'申请角色',roleNames(roles),proposed&&roleNames(plan.roles)],
      ['数据范围',areaNames(r.scope),proposed&&areaNames(plan.areas)],
      inventory?['选定来源',sources.map(g=>g.path).join('、')]:
        ['申请期限',a.days+' 天',proposed&&plan.days+' 天']
    ];
    if(proposed && !r.facts.schedule?.split && !plan.delayed && plan.total!==r.counts.after)
      items.push(['变更后合计',r.counts.after+' 项',plan.total+' 项']);
    return `<div class="g-specs g-terms ${proposed?'proposed':''}">
      ${proposed?'<div class="g-terms-head"><span></span><span>原申请</span><span></span><span>建议组合</span></div>':''}
      ${items.map(([name,value,target],index)=>`<div>
        <small>${name}</small><strong>${esc(value)}</strong>
        ${proposed?`${svg('arrow')}${index===0?`<span class="g-plan"><strong>${esc(target)}</strong></span>`:`<span class="g-target">${esc(target)}</span>`}`:''}</div>`).join('')}
    </div>`;
  }
  function recommend(r,p,d) {
    const {decision:q,counts:c,facts:f,input:a} = r;
    const plan=f.solution.plans[0];
    const request=a.mode==='request';
    const blocked=['sod','departed','unknown','protection','existing','no_fit','limit','partial','investigate','logs'].includes(q.code);
    const sequence=f.schedule && (f.schedule.split||plan?.delayed||f.schedule.overlap.length);
    const canApply=['narrow','missing','realign','substitute'].includes(q.code) && request && plan?.roles.length && !sequence;
    const {before,retained}=f.term;
    const boundary=q.code==='check_term'?`<div class="g-term">
      <strong>任务结束后仍有 ${retained.items} 项，最长 ${retained.extra_days} 天</strong>
      <p>${request?'已有 '+retained.paths.length+' 条来源':'试撤后来源从 '+before.paths.length+' 条变为 '+retained.paths.length+' 条'}，按相同权限逐日去重，合计 ${retained.item_days} 项天。</p>
      <small>${retained.paths.map(path=>esc(path.grant)+' · '+path.items+' 项 × '+path.extra_days+' 天').join('　')}</small>
      <a class="g-link" href="#intake/boundary">试试交换撤销顺序 →</a></div>`:
      q.code==='mixed_gap'?`<div class="g-term">原有缺口 ${f.removal.prior_missing} 项，本次缩短 ${f.removal.shortened} 项。两者可能重合，不能相加。</div>`:'';
    const canTest=request && ['sensitive','ready'].includes(q.code);
    const contrast=q.code==='realign'?`<div class="g-gaps" role="group" aria-label="需要同时处理的两类问题">
      ${c.outside_added?`<button type="button" data-op="compare" data-set="outside_added">超出上限 <b>${c.outside_added} 项</b> ${svg('next')}</button>`:
        `<span>超期 <b>${a.days-d.days} 天</b></span>`}
      <button type="button" data-op="compare" data-set="missing">任务期缺口 <b>${c.missing} 项</b> ${svg('next')}</button>
    </div>`:'';
    const proposal=blocked || q.code==='check_term' ? null : plan;
    const summary=!proposal?'':!plan.roles.length?
      '<div class="g-plan"><strong>无需新增角色</strong><p>已有路径可覆盖岗位任务。</p></div>':
      !request?`<div class="g-plan"><span>${q.code==='handover'?'仅在旧职责移除后复核':q.code==='prior_gap'?'原有缺口补齐方案':'保留任务所需'}</span><strong>${roleNames(plan.roles)}</strong>
        <p>${f.schedule?.split?'按区域或角色分期 · 详见衔接日历':areaNames(plan.areas)+'　·　'+plan.days+' 天'+(plan.delayed?'　·　'+plan.start+' 起':'')}</p></div>`:
      sequence?`<p class="g-timing">${f.schedule?.split?'按区域或角色分期 · 详见衔接日历':plan.start+' 起'}</p>`:'';
    return `<aside class="g-verdict v-${q.tone}"><div class="g-decision-label">
        <span>${svg(q.tone==='stop'?'lock':'audit')}审核建议</span>
        ${btn('save','导出','save','subtle')}</div>
        <h2>${q.title}</h2><p>${q.detail}</p>${contrast}${boundary}
        ${compareTerms(r,p,proposal)}${summary}
        <div class="g-verdict-actions">
          ${canApply?btn('narrow',q.code==='substitute'?'替换原角色并试算':'试算建议方案','reload','primary'):canTest?btn('flow','模拟审批','play','primary'):sequence&&!blocked?btn('schedule','核对衔接日历','time','primary'):btn('rationale','查看判断依据','review')}
          ${canApply?btn('rationale','判断依据','review','subtle'):''}
        </div></aside>`;
  }
  function analysisNotes(r,p,d) {
    const {counts:c,facts:f,input:a}=r;
    const request=a.mode==='request';
    const list=[];
    if(f.left) list.push('人事已标记离职，账面尚有 '+c.before+' 项。没有观察到账号是否已经禁用。');
    if(f.moved) list.push('调岗后岗位范围以'+regions[p.region]+'为准，旧岗不自动继承。');
    if(f.fill_conflict.length) list.push('在原申请上直接补齐任务所需权限会引入同区职责冲突。先退回原单，重新选角色。');
    if(f.conflicts.length||f.goal_conflict.length) {
      const pair = f.conflicts[0] || f.goal_conflict[0];
      list.push(regions[pair[2]]+'的'+actName(pair[0])+'和'+actName(pair[1])+'必须由不同人员承担。');
    }
    if(f.unknown.length) list.push(f.unknown.map(actName).join('、')+'有尚未确认的列，不能把保护状态当成已生效。');
    if(f.protection_breaches?.length){
      const targets=new Set(f.protection_breaches.map(v=>actName(v.action)+'的 '+v.at));
      list.push([...targets].join('、')+' 与独立维护的保护要求不符。即使列名不变，也要核实来源、计算方式和实际返回值。');
    }
    if(c.outside_before) list.push('原有授权中有 '+c.outside_before+' 项超出当前政策上限。');
    if(request && c.outside_added) list.push('净新增的 '+c.added+' 项中，'+c.outside_added+' 项超出职责允许的操作、字段或区域。');
    if(!request && c.residual) list.push('移除选定来源后，其中 '+c.residual+' 项仍由其他授权路径保留。');
    if(!request && c.outside_after) list.push('撤后仍有 '+c.outside_after+' 项超出权限边界。');
    if(c.missing_now) list.push('变更后立即缺少 '+c.missing_now+' 项必需权限。');
    if(c.expiring) list.push('已具备的必需权限中有 '+c.expiring+' 项会在任务截止日之前失效。');
    if(f.removal?.prior_missing) list.push('不移除时，任务期内原本也有 '+f.removal.prior_missing+' 项缺口。');
    if(f.removal?.shortened) list.push('本次移除会让 '+f.removal.shortened+' 项必需权限的可用期变短。');
    if(f.term.before.items){
      const t=f.term.retained;
      list.push('仅看本单所选操作、字段与区域。任务结束后，已有来源'+(request?'覆盖 '+t.item_days+' 项天':'覆盖从 '+f.term.before.item_days+' 项天变为 '+t.item_days+' 项天')+'。相同权限按最长剩余期限计一次，另有工单时须核实其依据。');
      for(const path of t.paths)list.push(esc(path.grant)+' 仍有 '+path.items+' 项延续 '+path.extra_days+' 天。');
    }
    if(f.too_long && d.days>0) list.push('申请 '+a.days+' 天，超过任务期限 '+d.days+' 天，需缩短 '+(a.days-d.days)+' 天。');
    if(request && f.dominated) list.push('有更小的可行方案。先比非必需权限和角色数，两者相同再检查申请的区域是否重复覆盖。');
    if(f.schedule?.overlap.length) list.push('旧路径和拟补角色同时生效会引入互斥职责。不能先补再撤。');
    if(f.schedule?.split) list.push('部分角色或区域已有短期覆盖，应分开核对每个起始日。');
    if(f.redundant_grants.length) list.push(roleNames(f.redundant_grants)+'的权限被其他来源覆盖。');
    if(f.incomplete) {
      const windows = new Set(p.effective.filter(e=>e.usage==='incomplete' &&
        r.sets.selected.some(s=>s.action===e.action && s.region===e.region)).map(e=>e.threshold));
      const span = [...windows].sort((x,y)=>x-y).join(' 或 ');
      list.push('部分日志未覆盖完整的'+(span?' '+span+' 天':'')+'观察窗，不能认定这些功能闲置。');
    }
    if(f.recent_extra) list.push('近期成功操作涉及当前职责外的字段。须核对操作时点的岗位、工单和授权例外，不能从今天的职责倒推当时越权。');
    if(f.dormant) list.push('观察期内未见部分功能成功使用。登录记录和失败尝试均不抵消闲置。');
    if(f.exception) list.push(d.cycle===365 ?
      '年结备岗仅本区对账、付款复核按 365 天观察，其余区域或操作按 90 天观察。请同时核对排班。':
      '已登记'+f.exception+'，请核对各功能的观察期与值班表。');
    if(!list.length) list.push('任务、期限与现有授权之间未发现硬性冲突。建议仍需人工核实。');
    return list;
  }
  function peerComparison(r,p) {
    const peer=r.peers, rows=peer?.coverage, home=p.region;
    if(!Array.isArray(rows) || !Number.isSafeInteger(peer.size) || peer.size<0)
      return '<section class="g-panel g-peer"><h2>同岗对照</h2><p>缺少按本单区域核对的数据，请刷新快照。</p></section>';
    const head=`<div class="g-heading"><h2>同岗对照</h2>${tag(peer.size+' 位同事')}</div>
      <p>同部门、同岗位且常驻${regions[home]}，排除本人和离职人员。只统计演练日有效权限。</p>`;
    if(!peer.size || !rows.length)return `<section class="g-panel g-peer">${head}
      <p class="g-hint">${peer.size?'没有可比较的已选操作。':'没有其他在职同岗人员，无法比较。'}仍按任务要求审核。</p></section>`;
    const label=rs=>rs.length===4?'四区':rs.map(k=>regions[k]).join('、');
    const diff=rows.some(row=>row.regions.length!==1 || row.regions[0]!==home);
    const common=rows.every(row=>label(row.regions)===label(rows[0].regions));
    const multi=rows.filter(row=>row.regions.length>1);
    const target=common?label(rows[0].regions):'所选区域';
    const homeCount=action=>peer.actions.find(a=>a.action===action)?.holders||0;
    const table=`<table class="g-peer-scope">
      <thead><tr><th scope="col">操作</th><th scope="col">本区 · ${regions[home]}</th>
      ${diff?`<th scope="col">${target}</th>`:''}</tr></thead>
      <tbody>${rows.map(row=>`<tr data-cohort="${esc(row.action)}"><th scope="row">${actName(row.action)}
        ${common?'':`<small>${label(row.regions)}</small>`}</th>
        <td>${homeCount(row.action)} / ${peer.size}</td>
        ${diff?`<td>${row.holders} / ${peer.size}</td>`:''}</tr>`).join('')}</tbody></table>`;
    const details=multi.length?`<details class="g-peer-breakdown"><summary>逐区查看持有人数</summary>
      ${multi.map(row=>`<div><b>${actName(row.action)}</b><dl>${row.regions.map(region=>
        `<div><dt>${regions[region]}</dt><dd>${row.by_region[region]} 人</dd></div>`).join('')}</dl></div>`).join('')}
      </details>`:'';
    const definition=multi.length?'多区按同一人同时覆盖所有所选区域计数，不能把各区人数相加。':'';
    return `<section class="g-panel g-peer">${head}${table}${details}
      <p class="g-hint">${definition}${peer.small?'样本不足 5 人，不作群体判断。':'历史超配也会变成多数。'}同岗比例不参与放行判断。</p>
      <a class="g-link" href="#research/public">用公开样本检验同岗模板 ${svg('arrow')}</a></section>`;
  }
  function rightSide(r,p,d) {
    const list=analysisNotes(r,p,d);
    return `<aside class="g-evidence">
      <section class="g-panel g-rule"><div class="g-heading"><h2>${svg('brief')}岗位依据</h2>${tag('任务 '+d.days+' 天')}</div>
        <h3>${d.title}</h3>
        <p>${d.purpose}</p>
        <div class="g-rule-list">${list.slice(0,3).map(item=>`<div>${item}</div>`).join('')}</div>
        <button type="button" class="g-link" data-op="rationale">全部依据与方案 ${svg('arrow')}</button>
        ${p.id==='E101'?'<p><a class="g-link" href="#clarify/current~------">工单只写了“支援售后”，先核实什么？ →</a></p>':''}
        ${p.duty==='identity'?'<p><a class="g-link" href="#pairing/stale">两个脱敏视图会认错人吗？ →</a></p>':''}
        ${r.sets.selected.some(s=>s.action==='cash_reconcile')?'<p><a class="g-link" href="#fields/daily-east-normal-63">核对六列是否都要返回 →</a></p>':''}</section>
      ${peerComparison(r,p)}
    </aside>`;
  }

  function fieldLinks(row) {
    return `<div class="g-field-chips">${row.fields.map(key=>{
      const f=fields[key];
      if (!f) return tag(key+' · 目录缺失','stop');
      return `<a href="#map/${key}" title="${esc(key)} · 查看血缘" data-field="${key}" class="g-field ${!f.complete?'alert':f.level===4?'critical':''}"><b>${f.level?'L'+f.level:'待定'}</b>${f.title}${f.protection==='masked'?' · 掩码':''} ↗</a>`;
    }).join('')}</div>`;
  }
  function groupedRights(r,key) {
    const rows = current.views.get(key)?.rows || r.sets[key];
    if(!rows?.length) return '<p class="g-empty">此范围内没有权限组合。</p>';
    const groups=new Map();
    const project = item=>item.action+'|'+item.fields.join(';');
    for(const row of rows){
      const id=project(row);
      if(!groups.has(id))groups.set(id,{...row,areas:[]});
      groups.get(id).areas.push(row.region);
    }
    return Array.from(groups.values()).map(row=>{
      const a=actions[row.action];
      const count=row.areas.length*row.fields.length;
      const found = type=>r.sets[type].filter(x=>x.action===row.action && row.areas.includes(x.region))
        .reduce((n,x)=>n+x.fields.filter(f=>row.fields.includes(f)).length,0);
      const over = r.input.mode==='inventory'?found('outside_before'):found('outside_after');
      const needed = found('required');
      const flag=!a.complete?tag('未核实','stop'):over?tag(over+' 项超出','stop'):needed===count?tag('必需','ok'):tag('非必需');
      const highlight = row.fields.find(id=>fields[id]?.column==='phone') || row.fields.find(id=>fields[id]?.level===4);
      const owner=assets[a.asset].owner;
      return `<div class="g-capability">
        <div class="g-cap-top"><span class="g-act-icon ${a.external?'external':''}">${svg(a.external?'save':a.operation==='view'?'screen':'review')}</span>
          <div class="g-act-name"><b>${a.title}</b><small>${systems[a.system].title} · ${areaNames(row.areas)} · ${count} 项</small></div>
          ${flag}</div>
        <div class="g-cap-bottom"><span>${row.fields.length} 个字段　×　${row.areas.map(x=>regions[x]).join(' / ')}</span>
          ${highlight?toMap(highlight,fields[highlight].title+'血缘'):''}</div>
        <details class="g-more"${current.views.has(key)?' open':''}><summary>字段与负责人 ${svg('down')}</summary>
          <div><p>${owner} · ${a.purpose}</p>${fieldLinks(row)}</div>
        </details>
      </div>`;
    }).join('');
  }
  function sources(p,r) {
    const selected=new Set(r?.input.remove);
    if(!p.grants.length) return '<p class="g-empty">当前没有登记授权。可从开通前审核试算申请。</p>';
    return p.grants.map(g=>{
      const role=roles[g.role];
      return `<div class="g-source-item"><div class="g-heading"><b>${g.path}</b>${tag(!g.active?'已到期':selected.has(g.id)?'本次试撤':'有效',!g.active?'gray':selected.has(g.id)?'warn':'ok')}</div>
        <small>${g.id}　·　${areaNames(g.areas)}　·　${g.since} 至 ${g.until} 前</small>
        <div class="g-paths">${role.paths.map(path=>`<p>${path.via.map(key=>`<span>${roles[key].title}</span>`).join(svg('next'))}${svg('next')}<b>${actName(path.action)}</b></p>`).join('')}</div></div>`;
    }).join('');
  }
  function audit(p) {
    const gap = p.gap ? `<div class="g-caution">${systems[p.gap].title}只覆盖最近 20 天，无法据此确认更长时间内未使用。</div>`:'';
    const summary = p.effective.map(row=>{
      const when = days=>days===null?'无记录':days===0?'当日':days+' 天前';
      const tone={used:'ok',dormant:'warn',incomplete:'stop',new:'gray'}[row.usage];
      return `<div class="g-use-item">
        <div class="g-heading"><b>${actName(row.action)} · ${regions[row.region]}</b>${tag(usage[row.usage],tone)}</div>
        <div class="g-specs"><div><small>系统登录</small><b>${when(row.last_login_days)}</b></div>
        <div><small>操作成功</small><b>${when(row.last_success_days)}</b></div>
        <div><small>观察 / 阈值</small><b>${row.coverage_days} / ${row.threshold} 天</b></div></div>
        <small>${row.sources.length} 条授权路径 · ${row.denied} 次失败记录
        ${row.sources.length>1?' · 无法据此断定走了哪条授权':''}</small>
      </div>`;
    }).join('');
    const events=p.audit.slice().sort((a,b)=>a.age-b.age).map(e=>`<details class="g-event">
      <summary><time>${e.date}</time> <b>${actName(e.action)} · ${regions[e.region]}</b>
      ${tag(e.result==='success'?'成功':'拒绝',e.result==='success'?'ok':'stop')}${svg('down')}</summary>
      <div><p>${e.id} · ${e.result==='success'?'审计登记了以下投影字段，无法证明操作人逐列阅读。':'失败尝试没有返回投影。'}</p>${fieldLinks(e)}</div>
    </details>`).join('');
    return gap+(summary||'<p class="g-empty">当前无有效权限可供核算。</p>')+
      `<div class="g-subhead">窗口内操作明细</div>${events||'<p class="g-empty">没有可展示的成功或失败事件。</p>'}`;
  }
  const setNames={
    selected:'所选范围',required:'任务必需',allowed:'允许上限',before:'原有权限',
    after:'变更后',added:'净新增',outside_after:'变更后超配',outside_before:'存量超配',
    outside_added:'新增超配',lost:'不再持有',residual:'其他来源保留',missing:'任务期缺口',
    expiring:'中途到期',optional:'允许但非必需'
  };
  function removalTimeline(r,p) {
    const impact=r.facts.removal, days=duties[p.duty].days;
    if(!impact||!days)return '';
    const {prior_missing:prior,shortened,intervals}=impact;
    const warning=prior||shortened;
    const title=shortened?'试撤会缩短 '+shortened+' 项必需权限的可用期':
      prior?'原有缺口未扩大':'试撤后仍覆盖全部必需权限';
    const note=prior?`不撤也有 ${prior} 项无法覆盖整个任务期。${shortened?'同一项可能既有缺口又提前断档。':'此次没有提前断档。'}`:
      shortened?'原有权限覆盖整个任务期。':'按现有到期日计算，未假设续期。';
    const lines=intervals.map(row=>{
      const loss=row.before-row.after;
      const left=100*row.after/days, dropped=100*loss/days;
      return `<li><div class="g-duration-label"><span>${actName(row.action)} · ${regions[row.region]} · ${row.fields.length} 项</span>
        <strong>${row.before} 天 → ${row.after} 天</strong></div>
        <div class="g-duration-track" aria-hidden="true"><i style="width:${left}%"></i><i style="width:${dropped}%"></i></div>
        <details><summary>${row.after?'第 '+(row.after+1)+' 天起':'立即'}少覆盖 ${loss} 天，查看字段</summary>
        ${fieldLinks(row)}</details></li>`;
    }).join('');
    return `<section class="g-duration ${warning?'attention':''}" aria-label="试撤影响">
      <div class="g-duration-head"><span>${svg('time')} 试撤影响</span><span>任务期 ${days} 天</span></div>
      <h3>${title}</h3><p>${note}</p>
      ${lines?`<ul>${lines}</ul><div class="g-duration-key"><span>撤后覆盖</span><span>本次缩短</span><span>原有缺口</span></div>`:''}
    </section>`;
  }
  function tabBody(tab='difference',key='selected') {
    const {r,p}=current, a=r.input;
    const inventory=a.mode==='inventory';
    const tray=document.querySelector('#gov-breakdown');
    const list=inventory?
      ['selected','outside_before','lost','residual','after','missing','required','outside_after','expiring']:
      ['selected','added','outside_added','required','before','after','missing','allowed','optional','outside_before'];
    const view=current.views.get(key);
    main.querySelectorAll('.g-permissions [data-set]').forEach(button=>{
      button.setAttribute('aria-pressed',String(tab==='difference'&&button.dataset.set===key));
    });
    const tabs=[['difference','权限明细'],['sources','授权来源'],['audit','使用记录']];
    tray.innerHTML=`${inventory?removalTimeline(r,p):''}<div class="g-tabs" role="group" aria-label="证据类型">${tabs.map(([id,title])=>`<button type="button" aria-pressed="${tab===id}" data-tab="${id}">${title}</button>`).join('')}</div>
      <div class="g-body">
        ${tab==='difference'?`<div class="g-lenses"><label>查看范围<select id="gov-set" aria-label="权限对比范围">${view?`<option value="${key}" selected>${esc(view.label)} · ${view.count} 项</option>`:''}${list.map(id=>`<option value="${id}" ${id===key?'selected':''}>${setNames[id]} · ${r.counts[id]} 项</option>`).join('')}</select></label>
        <span>选字段查看血缘</span></div>${groupedRights(r,key)}`:tab==='sources'?sources(p,r):audit(p)}
      </div>`;
  }
  function display(r,key,live,revision=false) {
    if(!scopeConsistent(r)){
      current=null;
      main.innerHTML='<section class="g-panel g-study" role="alert"><h2>报告区域与授权来源不一致</h2><p>请刷新页面，使用同一版本的人员目录和审核报告重新试算。暂不提供该报告的下载或复核。</p><a class="g-link" href="#directory">查看员工与授权来源 →</a></section>';
      return;
    }
    const p=people[r.input.subject],d=duties[p.duty],mode=r.input.mode;
    current={r,p,d,key,live,revision,views:new Map()};
    main.className='gov-'+mode;
    main.innerHTML=`<section class="g-source">
      <div class="g-profile">
        <h1><span class="g-screenreader">${agenda[mode][0]} · </span>${personTitle(p,true)}</h1>
        ${chooseCase(mode,revision ? '' : key)}
      </div>`+
      (revision?`<div class="g-update">${svg('check')} ${live?'本机已按所选条件重新计算':'已载入随页面保存的对照结果'} <button type="button" class="g-link" data-op="reset">返回原场景</button></div>`:'')+
      `<div class="g-panel g-hero">${permissionGrid(r)}${recommend(r,p,d)}</div></section>
        <div class="g-columns"><section class="g-panel g-detail" id="gov-breakdown" aria-label="证据明细"></section>${rightSide(r,p,d)}</div>
        <footer class="g-foot"><span>${live?'本机重算':'合成快照'}　·　证据摘要 <code>${r.evidence.slice(0,12)}</code></span>
        <span>有效期含起始日，不含截止日。${btn('rerun','重新计算','reload','subtle')}</span></footer>`;
    tabBody(mode==='request'?'difference':'audit');
  }
  function openModal(title,html,cls='') {
    modal.className='g-dialog '+cls;
    modal.innerHTML=`<div class="g-dialog-head"><h2 id="gov-title">${esc(title)}</h2>
      <button type="button" aria-label="关闭" data-op="close">${svg('close')}</button></div>
      <div class="g-dialog-body">${html}</div>`;
    if(!modal.open) modal.showModal();
    modal.scrollTop=0;
  }
  function scheduleDay(offset){
    const origin=Date.parse(company.as_of+'T00:00:00Z');
    return new Date(origin+offset*86400000).toISOString().slice(0,10);
  }
  function scheduleView(){
    const {r,p}=current, ledger=r.facts.schedule;
    if(!ledger)return;
    const removed=r.input.mode==='inventory';
    const plan=r.facts.solution.plans[0];
    const warning=ledger.overlap.map(([a,b,z])=>`<p class="g-sequence-warning"><b>不能先加后撤</b>　${regions[z]}的${actName(a)}和${actName(b)}会同时生效。先安排独立人员接手并核实旧权失效，再重审新职责。</p>`).join('');
    const lines=ledger.lines.map(line=>`<li><div><b>${roles[line.role].title} · ${regions[line.region]}</b>
       <span>${line.count} 项 × ${line.days} 天</span></div>
       <div class="g-calendar-track" aria-hidden="true">
         <i style="width:${100*line.offset/ledger.horizon}%"></i>
       </div>
       <p>${scheduleDay(line.offset)} 起，至 ${plan.until} 前</p></li>`).join('');
    openModal('核对衔接日历',`<div class="g-explain g-calendar">
      ${personTitle(p)}
      ${warning}
      <p>${removed?'以下按已移除试撤来源计算。':'申请表从今天起算。'}日期含起始日，不含截止日。这里仅验证建议时间，未创建预约或开通权限。</p>
      <h3>哪些权限从哪一天开始补</h3>
      <ol>${lines}</ol>
      <div class="g-period-summary"><span>首选范围从今天全开 <b>${ledger.immediate}</b> 项天</span><span>按需衔接 <b>${ledger.staged}</b> 项天</span></div>
      <p>每个角色下，一项操作、字段和区域开放一天计一项天。相同权限经两个角色提供时分别计入。只比较首选方案的开通安排，其他现有来源不计入这两个数。</p>
      <h3>检查整个任务期</h3>
      <label class="g-date-picker">${scheduleDay(0)} <input id="g-day" aria-label="查看任务的第几天" type="range" min="1" max="${ledger.horizon}" value="1"> ${scheduleDay(ledger.horizon-1)}</label>
      <div id="g-day-reading" aria-live="polite" aria-atomic="true"></div>
      <div class="g-day-picks">${ledger.periods.map(span=>`<button type="button" data-day="${span.start+1}">${span.end===span.start+1?'第 '+span.end+' 天':'第 '+(span.start+1)+'–'+span.end+' 天'}</button>`).join('')}</div>
      <p>仅检查已有路径的已知截止日和上面列出的衔接安排。到期前需核实变更已同步，再按最新岗位、任务和实际授权复核。</p>
      <div class="g-journey"><button type="button" class="g-link" data-op="rationale">查看审核依据</button>
      <a class="g-link" href="#intake/handover">练习分期与交接 →</a></div>
    </div>`);
    const input=modal.querySelector('#g-day');
    const buttons=[...modal.querySelectorAll('[data-day]')];
    function read(){
      const t=input.valueAsNumber-1;
      const segment=ledger.periods.find(v=>v.start<=t&&t<v.end);
      const date=scheduleDay(t);
      input.setAttribute('aria-valuetext',date+'，任务第 '+(t+1)+' 天');
      modal.querySelector('#g-day-reading').innerHTML=`<b>${date}　·　第 ${t+1} 天</b><p>必需 ${r.counts.required} 项 = 原有路径 ${segment.held} 项 + 建议补足 ${segment.supplement} 项</p><p>另有 ${segment.optional} 项非必需权限，建议与保留路径重复 ${segment.duplicate} 项。</p>`;
      for(const b of buttons)b.setAttribute('aria-pressed',String(Number(b.dataset.day)===segment.start+1));
    }
    input.addEventListener('input',read);
    for(const b of buttons)b.addEventListener('click',()=>{input.value=b.dataset.day;read()});
    read();
  }
  function rationale() {
    const {r,p,d}=current, s=r.facts.solution;
    const cases = s.plans.map((plan,i)=>`<div class="g-evaluation"><b>${i+1}　${roleNames(plan.roles)}</b>
          <p>${plan.extra} 项超出必需但仍在上限内　·　新增 ${plan.role_count} 个角色</p>
          ${plan.role_count?`<p>${areaNames(plan.areas)} · ${plan.start} 至 ${plan.until} 前</p>`:''}</div>`);
    const evidence=analysisNotes(r,p,d);
    openModal('判断依据与最小权限方案',`
      <div class="g-explain">
      ${personTitle(p)}
      <h3>第一步　独立确定业务边界</h3>
      <p>${d.purpose} 本次范围为${d.nationwide?'全公司四区':regions[p.region]}，有效至 ${r.deadline} 前。</p>
      <p>必须具备　${d.needs.map(actName).join('、')||'无'}。</p>
      <p>另可允许　${d.optional.map(actName).join('、')||'无'}。附加项仍须满足同一区域的职责分离规则。</p>
      <h3>第二步　合并所有路径，检查实际结果</h3>
      <p>原有 ${r.counts.before} 项，变更后 ${r.counts.after} 项。任务需 ${r.counts.required} 项，允许上限为 ${r.counts.allowed} 项。这里按操作、字段和区域去重。</p>
      <ul>${evidence.map(s=>`<li>${esc(s)}</li>`).join('')}</ul>
      <h3>第三步　比较可行组合</h3>
      <p>先确保任务全期都有必需权限、没有越界或互斥职责。按非必需的有效权限数、再按新增角色数选方案。全国任务只缺一个区时，优先补该区。若多个区域的缺口日期不同，建议分期开通。</p>
      ${cases.join('')||`<p>${r.decision.detail}</p>`}
      ${s.candidate_count!==undefined?`<p>候选角色 ${s.candidate_count} 个，预筛后可补齐缺口的候选 ${s.eligible_count} 个。仅展示最多三组无冗余组合。</p>`:''}
      <p>${r.input.mode==='inventory'?'方案以模拟移除指定来源后的存量为起点。变更前还要核对交接与组内其他人员。':'方案按任务有效期核算，临时重合的旧授权也需通过范围检查。'}</p>
      <div class="g-journey">${r.facts.schedule?btn('schedule','核对衔接日历','time'):''}
      <a class="g-link" href="#research">查看对照实验 ${svg('arrow')}</a></div>
      </div>`);
  }

  const directory=window.createGrantDirectory?.({
    company,fields,assets,systems,cases,esc,svg,personTitle,tag,toMap,protection,state,usage
  });
  function renderDirectory(id,fromPerson) {
    if(!id) {
      main.innerHTML=pageTitle('directory','<div class="g-tools"><a class="g-btn" href="#shared/base~least">试算共享角色 '+svg('arrow')+'</a>'+btn('custom','试算开通','tune','primary')+'</div>')+
        '<div class="g-directory"></div>';
      const host=main.querySelector('.g-directory');
      if(!directory)host.innerHTML='<p role="alert">无法载入员工目录，请检查页面配套的 governance-directory.js。</p>';
      else directory.mount(host,location.hash.startsWith('#directory')?location.hash:'#directory',fromPerson);
      return;
    }
    const p=people[id],d=duties[p.duty];
    const matches=Object.entries(cases).filter(([,item])=>item.report.input.subject===id);
    const links=matches.map(([key,v])=>`<a class="g-link" href="#${v.report.input.mode}/${key}">${v.title} ${svg('arrow')}</a>`).join('');
    const back=directory?.previous()||'#directory';
    main.innerHTML=`<a class="g-link g-back" href="${esc(back)}">←　${back==='#directory'?'全部员工':'返回筛选结果'}</a>
      <div class="g-page-top">${personTitle(p)}<div class="g-tools">
        ${p.effective.length?btn('person-inventory','试撤来源','history'):''}${btn('person-request','试算开通','tune','primary')}
      </div></div>
      <section class="g-panel g-bio"><div class="g-heading"><h2>${d.title}</h2>${tag(state[p.status])}</div>
        <p>${p.context} ${d.purpose}</p><div class="g-bio-links">${links}</div></section>
      <div class="g-split"><section class="g-panel"><h2>授权来源</h2>${sources(p)}</section>
      <section class="g-panel"><h2>当前权限与操作记录</h2>${audit(p)}</section></div>`;
  }
  function renderResearch(){
    const pg=window.POOLED_STUDY, test=window.LEAST_PRIVILEGE?.oracle;
    main.innerHTML=pageTitle('research','<div class="g-tools"><a class="g-btn" href="#fields/daily-east-normal-63">字段必要性实验 '+svg('arrow')+'</a><a class="g-btn primary" href="#research/public">公开样本 · 同岗模板实验 '+svg('arrow')+'</a></div>')+
      `<section class="g-panel g-study"><div class="g-heading"><h2>01　多少个角色才算最小</h2>${tag('独立穷举核对','ok')}</div>
      <p>先从岗位任务清单确定必需项和上限，把角色继承展开到操作、字段、区域，合并所有现有来源。过滤越界、互斥和不完整的角色后，在剩余候选中按额外权限数、角色数、角色标识依次排序。</p>
      <a class="g-link" href="#request/bundle">用一个综合角色和两个窄角色试算 ${svg('arrow')}</a>
      ${test?`<div class="g-statline"><span><b>${fmt(test.trials)}</b>合成问题</span><span><b>${fmt(test.subsets)}</b>对照枚举子集</span><span><b>${test.mismatches}</b>与穷举差异</span></div>
      <div class="g-table-wrap"><table><thead><tr><th>用例组</th><th>需增配且可行</th><th>角色数优先多开权限</th><th>与穷举差异</th></tr></thead>
      <tbody>${Object.entries(test.groups).map(([key,g])=>`<tr><th>${({alternatives:'宽窄对照 · 压力组',ceiling:'政策上限',coverage:'覆盖任务',mixed:'混合条件',separation:'职责互斥'})[key]}</th><td>${fmt(g.nonempty)}</td><td>${g.role_first_worse}</td><td>${g.mismatches}</td></tr>`).join('')}</tbody></table></div>
      <p>每组 1,000 题。宽窄对照刻意保留“一宽两窄”，不能用其频率推估企业改善率。最多处理 18 个候选、4,096 个不同权限组合。只在已知候选和给定约束内讨论最优。</p>`:'<p>暂缺本机实验结果。</p>'}
      <div class="g-command"><code>.venv/bin/python scripts/study_least_privilege.py --check</code></div></section>
      <section class="g-panel g-study"><div class="g-heading"><h2>02　数据库记录可以证明谁查过吗</h2>${tag('本机数据库 · 合成身份')}</div>
      ${pg?`<p>PostgreSQL ${pg.postgres} 与 pgAudit ${pg.pgaudit}。${pg.sessions} 条连接轮换 ${pg.subjects} 位员工，${pg.rounds} 轮并发，真实执行 ${pg.actual_read} 次允许读取与 ${pg.actual_denied} 次拒绝。先派单，再发请求；独立记录会话位置和应归属的员工。</p>
      <div class="g-table-wrap"><table><thead><tr><th>归属依据</th><th>确认读取</th><th>确认拒绝</th><th>暂缓</th><th>确认中错归</th></tr></thead><tbody>
      ${pg.rows.map(row=>`<tr><th>${row.title}</th><td>${row.read}</td><td>${row.denied}</td><td>${row.unknown}</td><td>${row.wrong_attribution}</td></tr>`).join('')}</tbody></table></div>
      <p>错归属于已确认结果。标记与回执能一起记错，补入独立派单账本后，未能确认的记录增多，错误归属减少。CSV 和 JSON 是同一批操作的两种格式，不能将样本量翻倍。</p>
      <details><summary>逐类核对异常条件</summary><div class="g-table-wrap"><table><thead><tr><th>条件</th><th>次数</th><th>首轮错归</th><th>账本暂缓</th></tr></thead><tbody>${pg.conditions.map(row=>`<tr><th>${esc(row.title)}</th><td>${row.count}</td><td>${row.marker.wrong_attribution}</td><td>${row.ledger.unknown}</td></tr>`).join('')}</tbody></table></div></details>`:'<p>暂缺本机实验结果。</p>'}
      <a class="g-link" href="bounds.html#public">查看公开 IAM 重放的证据限制 ${svg('arrow')}</a></section>
      <section class="g-panel g-study"><div class="g-heading"><h2>03　哪些证据仍需人工核实</h2>${tag('范围说明')}</div>
      <p>本页人员、组织和任务均为合成样例。数据地图扫描内存 SQLite 视图，样本核验只能说明本次投影。岗位上限由独立清单定义，行范围来自授权元数据，本实验没有向企业系统执行行级策略。系统登录、实际调用、可触达字段与逐列阅读是不同证据。</p>
      <p>单人复核移除的是员工与该组的单一路径。要改共享角色，先检查所有持有者未来 30 天的任务需求。工作流只模拟分工和证据复核，角色没有真实账号认证。</p>
      <div class="g-command"><code>.venv/bin/python scripts/study_governance.py --check</code></div>
      <a class="g-link" href="#map/customer.phone">沿手机号查看完整血缘 ${svg('arrow')}</a></section>
      <section class="g-panel g-study"><div class="g-heading"><h2>04　批准了六列，实际能查几列</h2>${tag('PostgreSQL · 独立验收')}</div>
      <p>把华东订单查询的六列要求带入临时数据库。按区域和字段检查实际返回，单独核对掩码值，再逐条撤除授权路径。员工与订单均为合成数据。</p>
      <a class="g-link" href="#acceptance/inherited">逐格核对继承组的影响 ${svg('arrow')}</a></section>
      <section class="g-panel g-study"><div class="g-heading"><h2>05　两张表都脱敏，能按尾号联查吗</h2>${tag('SQLite · 合成工单')}</div>
      <p>两张视图刚好覆盖十项岗位权限。换号后仍能找到唯一候选，却可能取到另一名客户的等级。比较两种方案的正确、错人、漏办与暂缓数量。</p>
      <a class="g-link" href="#pairing/stale">复核工单与客户的关联 ${svg('arrow')}</a></section>
      <section class="g-panel g-study"><div class="g-heading"><h2>06　只能复核一成申请，谁先排到</h2>${tag('OpenML · 历史申请')}</div>
      <p>同一批历史申请按行、主管和资源分别留出。给每种方法相同的复核名额，核对多少历史未获批申请能进入队列。排名只用于比较复核顺序。</p>
      <a class="g-link" href="#queue/row-10-joint">比较六种排序方法 ${svg('arrow')}</a></section>
      <section class="g-panel g-study"><div class="g-heading"><h2>07　字段没出现在结果里，影响就为零吗</h2>${tag('SQLite · 对照实验')}</div>
      <p>一次只改一个源表单元格，重查 11 个功能的字段投影。付款表的订单号没有直接复制到对账结果里，改掉它却会让一行对账记录消失。</p>
      <a class="g-link" href="#influence/payment.order_id~cash_reconcile">对比目录路径与查询结果 ${svg('arrow')}</a></section>
      <section class="g-panel g-study"><div class="g-heading"><h2>08　共享角色收窄后，谁的工作会受影响</h2>${tag('30 天 · 合成演练')}</div>
      <p>8 人共用同一个订单角色。先比较少改一处和少留一项权限有何差别，再加入有导出职责的复核员，检查第 4 天的缺口。</p>
      <a class="g-link" href="#shared/expiry~reused">查找临时授权到期后的缺口 ${svg('arrow')}</a></section>
      <section class="g-panel g-study"><div class="g-heading"><h2>09　岗位和日志相同，开通方案能一样吗</h2>${tag('8 种任务 · 合成演练')}</div>
      <p>同一位客服收到了“支援华东售后”的工单。逐项查看任务单和验收单，在几种可能的职责下寻找共同的最小方案。试试拿不到验收单时会发生什么。</p>
      <a class="g-link" href="#clarify/current~------">给一张模糊工单补证据 ${svg('arrow')}</a></section>`;
  }
  function custom(mode, subject) {
    const base=current?.r.input;
    const inventory=mode==='inventory';
    const choices=Object.values(people).filter(p=>!inventory||p.effective.length);
    const id=subject||base?.subject||choices[0].id;
    const options=choices.map(p=>`<option value="${p.id}" ${p.id===id?'selected':''}>${p.name}　·　${p.job}　·　${regions[p.region]} ${p.status==='active'?'':state[p.status]}</option>`).join('');
    openModal(inventory?'试撤一条或多条授权来源':'试算新的权限申请',`<form id="g-adjust" data-mode="${mode}">
      <label class="g-control">模拟员工<select id="g-subject" name="subject">${options}</select></label>
      <div id="g-options"></div>
      <p class="g-message" role="status">${onWeb?'使用服务器登记的任务，不能自行扩大审批上限。':'自选试算需要启动本机回放服务。离线可切换预设，查看配套方案。'}</p>
      <div class="g-dialog-foot">${btn('close','取消')}<button type="submit" class="g-btn primary" ${onWeb?'':'disabled'}>${svg('play')}按此条件试算</button></div>
      </form>`);
    renderOptions(id,mode,base);
  }
  function renderOptions(id,mode,base) {
    const p=people[id],d=duties[p.duty],inv=mode==='inventory';
    const same=base&&base.subject===id&&mode===base.mode;
    let options='';
    if (inv) {
      options=p.grants.filter(g=>g.active).map((g,i)=>`<label class="g-tick"><input type="checkbox" name="remove" value="${g.id}" ${(same?base.remove.includes(g.id):i===0)?'checked':''}><span>${roles[g.role].title}<small>${g.path} · ${areaNames(g.areas)} · ${g.id}</small></span></label>`).join('');
    } else {
      options=Object.entries(roles).map(([key,role])=>`<label class="g-tick"><input type="checkbox" name="roles" value="${key}" ${same&&base.roles.includes(key)?'checked':''}><span>${role.title}<small>${role.effective.map(actName).join('、')}</small></span></label>`).join('');
    }
    const scope = same ? base.scope : d.nationwide?'all':'home';
    document.querySelector('#g-options').innerHTML=`<div class="g-constraint"><b>${d.title}</b><p>${d.purpose}　任务期限 ${d.days} 天</p></div>
      ${inv?'':`<div class="g-pair"><label class="g-control">数据范围<select name="scope">${Object.entries({home:'本区 · '+regions[p.region],all:'全公司 · 四区',...regions}).map(([k,v])=>`<option value="${k}" ${scope===k?'selected':''}>${v}</option>`).join('')}</select></label>
      <label class="g-control">申请天数<input type="number" name="days" value="${same?base.days:d.days||1}" min="1" max="365" step="1" required></label></div>`}
      <fieldset class="g-selection"><legend>${inv?'选择试撤来源':'选择一个或多个角色'} · 最多 4 项</legend>
      <div>${options}</div></fieldset>`;
  }

  async function post(path, body) {
    const resp = await fetch('api/governance'+path, {
      method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify(body),signal:AbortSignal.timeout(12000),cache:'no-store'
    });
    if(!resp.ok) throw new Error('simulation '+resp.status);
    return resp.json();
  }
  async function recalculate(params, alt=null) {
    const turn=++epoch;
    const updating = modal.open ? modal.querySelector('#g-adjust') : null;
    const key=current?.key||'';
    const tip=updating?.querySelector('.g-message');
    if(tip)tip.textContent='正在核对岗位、角色和字段目录…';
    if(updating)updating.querySelector('[type=submit]').disabled=true;
    let r,live=false;
    try {
      if(!onWeb)throw new Error('offline');
      r=await post('',params);
      if(turn!==epoch)return;
      if (r.directory_revision!==data.directory_revision) {
        online.textContent='快照有更新，请刷新';
        online.dataset.live='stale';
        throw new Error('revision');
      }
      if(r.schema!==data.schema||!r.evidence||r.input?.subject!==params.subject||r.input?.mode!==params.mode||
        r.input.days!==params.days||r.input.scope!==params.scope||
        ['roles','remove'].some(k=>JSON.stringify(r.input[k])!==JSON.stringify([...params[k]].sort()))) throw new Error('mismatch');
      if(!scopeConsistent(r))throw new Error('areas');
      if(!Array.isArray(r.peers?.coverage) || !Array.isArray(r.facts?.fill_conflict) ||
        !['before','retained'].every(k=>Array.isArray(r.facts?.term?.[k]?.paths)) ||
        (r.decision?.code==='narrow' && r.counts?.missing && (r.counts.outside_after || r.facts?.too_long)))
        throw new Error('incompatible');
      live=true;
    } catch(error) {
      if (turn!==epoch)return;
      if(alt && !onWeb)r=alt;
      else {
        const message=error.message==='areas'?'复算区域与选定来源不一致，请刷新目录。原结果已保留。':
          onWeb?'本机复算未完成，请检查服务或核对所选条件。原结果已保留。':'离线模式下可查看预设对照，自选复算需要本机回放服务。';
        if(tip)tip.textContent=message;
        else notice(message);
        if(updating)updating.querySelector('[type=submit]').disabled=false;
        return;
      }
    }
    if(turn!==epoch)return;
    if(modal.open)modal.close();
    const id=r.evidence.slice(0,24);
    trials.set(id,{r,key,live});
    if(trials.size>40) trials.delete(trials.keys().next().value);
    if(location.hash!=='#trial/'+id) history.pushState(null,'','#trial/'+id);
    navigate();
  }
  function workflow() {
    const {r}=current;
    openModal('模拟分级审批',`<div class="g-explain"><p>选择一次演练。主管与数据负责人分别给出模拟意见，执行前重新核对申请与证据摘要。角色由样例指定，没有真实登录或开通操作。</p>
      <label class="g-control">流程条件<select id="gov-scenario">${Object.entries(data.scenarios).map(([k,t])=>`<option value="${k}">${t}</option>`).join('')}</select></label>
      <div id="gov-flow-result" role="status"></div><code>证据 ${r.evidence.slice(0,18)}</code></div>`);
    runFlow('normal');
  }
  async function runFlow(scenario){
    const {r}=current;
    const turn=++epoch;
    const el=document.querySelector('#gov-flow-result');
    el.textContent='正在核验…';
    let result, live=false;
    try {
      if(!onWeb)throw new Error('offline');
      result=await post('/flow',{selection:r.input,evidence:r.evidence,scenario});
      if(result.evidence!==r.evidence || result.scenario!==scenario || result.dry_run!==true)throw new Error('mismatch');
      live=true;
    } catch {
      result=data.flows[r.evidence]?.[scenario];
    }
    if(turn!==epoch)return;
    if(!result){el.textContent='此结果需要本机服务按原条件复核。请重新试算。';return}
    el.innerHTML=`<ol class="g-flow-list">${result.events.map((e,i)=>`<li><b>${i+1}</b><div><strong>${esc(e.stage)} · ${esc(e.actor)}</strong><p>${esc(e.detail)}</p></div></li>`).join('')}</ol>
      <div class="g-flow-note">${tag(result.receipts+' 条模拟回执',result.receipts?'ok':'warn')}　${live?'本机独立重放':'离线示例'} · 零真实变更</div>
      ${result.receipts&&r.input.subject==='E101'&&r.input.roles.join()==='orders'?'<p><a class="g-link" href="#acceptance/matched">另看数据库验收实验，核对华东六列 →</a></p>':''}`;
  }
  function saveEvidence(){
    if(!current||!scopeConsistent(current.r)){notice('无法核实区域与来源，请刷新后重算。');return}
    const {r,p,d,live}=current;
    const bundle={synthetic:true,notice:'仅供学习的模拟建议，未变更权限。',source:live?'本机复算':'离线快照',
      as_of:company.as_of,subject:p,duty:d,report:r,field_catalog:company.catalog_sha256};
    const obj=URL.createObjectURL(new Blob([JSON.stringify(bundle,null,2)],{type:'application/json'}));
    const a=document.createElement('a');
    a.href=obj;a.download='access-review-'+p.id+'-'+r.evidence.slice(0,8)+'.json';
    document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(obj),10000);
  }
  function help(){
    openModal('从一张申请开始',`<div class="g-explain">
      <p>模拟组织包含 ${Object.keys(people).length} 位员工、${Object.keys(roles).length} 种角色和 ${catalog.systems.length} 个系统。选一个问题开始，数据都留在本机。</p>
      <h3><a href="#request/wide">01　新员工能不能照搬师傅的权限？ ↗</a></h3>
      <p>先找工作所需的最小范围。点“试算建议方案”，比较范围，再模拟自批、调岗或正常审批。</p>
      <h3><a href="#inventory/unused">02　昨天登录过，还需要整个角色吗？ ↗</a></h3>
      <p>对照系统登录和每项功能的成功记录，再切换到“撤掉一条路径还有权限吗”，观察组权限。</p>
      <h3><a href="#map/customer.phone">03　谁能下载客户手机号？ ↗</a></h3>
      <p>沿字段依赖查找下载入口，区分持有记录与成功操作。点员工查看具体角色和来源。</p>
      <h3><a href="#acceptance/inherited">04　批准六列后，数据库为什么能读十四项？ ↗</a></h3>
      <p>选华南的订单号看返回行，再切换到撤掉直接角色。检查仅有组角色时还能查什么。</p>
      <h3><a href="#fields/daily-east-normal-63">05　对账功能返回六列，每一列都要给吗？ ↗</a></h3>
      <p>切到“仅取差额”，再切换月末任务。观察多出来的尾号需求，然后关闭区域过滤看实际越区行数。</p>
      <h3>本机运行</h3><p>进入项目目录，启动回放服务后打开 127.0.0.1:18860/governance.html。</p>
      <div class="g-command"><code>.venv/bin/python -m accessrisk.replay_server --port 18860</code></div>
    </div>`);
  }
  document.addEventListener('keydown',event=>{
    const cell=event.target.closest('.g-cell');
    if(!cell || !event.key.startsWith('Arrow'))return;
    const td=cell.closest('td'), tr=td.parentElement;
    const next={ArrowRight:td.nextElementSibling,ArrowLeft:td.previousElementSibling,
      ArrowUp:tr.previousElementSibling?.cells[td.cellIndex],ArrowDown:tr.nextElementSibling?.cells[td.cellIndex]}[event.key];
    event.preventDefault();
    next?.querySelector('.g-cell')?.focus();
  });
  document.addEventListener('click',async e=>{
    const el=e.target.closest('button[data-op],button[data-tab]');
    if(!el) {
      const a=e.target.closest('a[href^="#"]');
      if(a && a.getAttribute('href')===location.hash && location.hash!=='#work'){
        e.preventDefault(); navigate();
      }
      return;
    }
    const {op,tab}=el.dataset;
    if(op?.startsWith('retry-') && isKey(modules,op.slice(6))){navigate();return}
    if(tab){tabBody(tab);document.querySelector(`[data-tab="${tab}"]`).focus({preventScroll:true});return}
    if(op==='close'){epoch++;modal.close();return}
    if(op==='compare' && current && (current.views.has(el.dataset.set) || ['selected','added','after','outside_added','lost','residual','missing'].includes(el.dataset.set))){
      tabBody('difference',el.dataset.set);
      document.querySelector('#gov-set').focus({preventScroll:true});
      document.querySelector('.g-lenses').scrollIntoView({block:'start'});
      return;
    }
    if(op==='help'){help();return}
    if(op==='custom'){
      const results=main.querySelectorAll('.g-directory-row[data-employee]');
      custom(current?.r.input.mode||'request',results.length===1?results[0].dataset.employee:undefined);
      return;
    }
    if(op==='person-inventory'||op==='person-request'){
      custom(op==='person-inventory'?'inventory':'request',location.hash.split('/')[1]);return
    }
    if(!current)return;
    const {r,p,d}=current;
    if(op==='save'){saveEvidence();return}
    if(op==='rationale'){rationale();return}
    if(op==='schedule'){scheduleView();return}
    if(op==='units'){
      openModal('“一项权限”怎么计算',`<div class="g-explain"><h3>操作 × 字段 × 区域</h3>
        <p>例如“查看脱敏订单”涉及 6 个字段。本区开放得到 6 项，四个区域都开放就有 24 项。查询和导出是不同操作，同一字段也分开计算。同一权限来自两条路径时，按一项计算。</p>
        <p>${r.input.mode==='inventory'?'橙色表示试撤后失去的权限，蓝色表示其他路径仍保留的权限。':'红色表示新增加且超过岗位上限的权限，蓝色表示申请与原有权限重合的部分。'}原值、掩码和汇总是不同投影。组合数量不等于暴露人数，也不代表风险大小，敏感级别与职责冲突另行检查。</p>
        <p>本次必需 ${r.counts.required} 项，允许 ${r.counts.allowed} 项，变更后 ${r.counts.after} 项。${p.name}的任务上限为 ${d.days} 天。</p>
        <a class="g-link" href="#research">查看方法与假设 ${svg('arrow')}</a>
      </div>`);return
    }
    if(op==='flow'){workflow();return}
    if(op==='reset'){
      location.hash=current.key?'#'+r.input.mode+'/'+current.key:'#person/'+p.id;
      return
    }
    if(op==='rerun')await recalculate(r.input);
    if(op==='narrow'){
      const plan=r.facts.solution.plans[0];
      await recalculate({...r.input,roles:plan.roles,scope:plan.scope,days:d.days}, data.alternatives[r.evidence]);
    }
  });
  modal.addEventListener('cancel',()=>epoch++);
  document.addEventListener('change',e=>{
    const el=e.target;
    if(el.id==='gov-case') {
      const next='#'+cases[el.value].report.input.mode+'/'+el.value;
      if(location.hash===next)navigate();else location.hash=next;
    }
    if(el.id==='gov-set'){
      tabBody('difference',el.value);document.querySelector('#gov-set').focus({preventScroll:true});
    }
    if(el.id==='g-subject')renderOptions(el.value,el.form.dataset.mode,current?.r.input);
    if(el.id==='gov-scenario')runFlow(el.value);
  });
  modal.addEventListener('submit',e=>{
    e.preventDefault();
    if(e.target.id!=='g-adjust')return;
    const f=new FormData(e.target);
    const mode=e.target.dataset.mode;
    const values={subject:f.get('subject'),mode,roles:f.getAll('roles'),scope:f.get('scope')||'home',
      days:Number(f.get('days')||0),remove:f.getAll('remove')};
    const count=values.roles.length+values.remove.length;
    if(count<1 || count>4){e.target.querySelector('.g-message').textContent='请选择 1 至 4 项。';return}
    recalculate(values);
  });
  document.querySelector('.gov-skip').addEventListener('click',event=>{
    event.preventDefault();
    main.focus();
  });
  window.addEventListener('hashchange',navigate);
  navigate();
})();
