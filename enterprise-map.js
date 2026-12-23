(() => {
  'use strict';

  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => (
    {'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]
  ));
  const distinct = items => [...new Set(items)];
  const index = rows => Object.fromEntries(rows.map(row => [row.id, row]));
  const level = ['未定级', '公开', '内部', '敏感', '严格受限'];
  const labels = {plain:'原文', masked:'已掩码', aggregate:'汇总', unknown:'待核验'};
  const paths = {
    table:'M20 6c0 4-16 4-16 0s16-4 16 0Zm0 0v12c0 4-16 4-16 0V6m16 6c0 4-16 4-16 0',
    view:'M2 7l10-5 10 5-10 5L2 7Zm1 5 9 5 9-5M3 17l9 5 9-5',
    download:'M12 3v12m-5-5 5 5 5-5M4 14v6h16v-6',
    report:'M3 3v18h18M8 16v-4m5 4V6m5 10V9',
    arrow:'M5 12h14m-6-6 6 6-6 6',
    reveal:'m6 9 6 6 6-6',
    shield:'M12 2 4 5v6q0 7 8 11 8-4 8-11V5Zm-4 9 3 3 5-5',
    warning:'M12 3 2 21h20ZM12 9v5m0 3h.01',
    graph:'M4 8h5v7H4zm11-5h6v6h-6zm0 12h6v6h-6zM9 11.5h3V6h3m-3 5v7h3',
    people:'M12 7a4 4 0 1 0-8 0 4 4 0 1 0 8 0ZM2 21v-2a6 6 0 0 1 12 0v2m2-17a4 4 0 0 1 0 7m1 3a6 6 0 0 1 5 6',
    search:'M17 10a7 7 0 1 0-14 0 7 7 0 1 0 14 0Zm-2 5 6 6',
    event:'M4 12a8 8 0 1 1 2 6m-2-6V7m0 5h5m3-5v5l3 2'
  };
  const icon = name => `<svg aria-hidden="true" viewBox="0 0 24 24" class="emap-icon"><path d="${paths[name]}"/></svg>`;
  const badge = kind => `<span class="emap-badge emap-${kind}">${labels[kind]}</span>`;
  const fieldURL = id => '#map/' + encodeURIComponent(id);
  const sortedFlags = ids => ['plain','masked','aggregate','unknown'].filter(kind => ids.includes(kind));
  const tabs = [
    ['holders','people','潜在可见','人'],['roles','view','关联角色','个'],['events','event','成功操作','条']
  ];
  const options = [
    ['all','全部人员'],['plain','原文路径'],['download','下载路径'],
    ['left','离职残留'],['unknown','待核验路径']
  ];
  const defaults = {mode:'all',area:'',action:'',filter:'all',tab:'holders'};

  function parseSelection(query, modes, company) {
    if (typeof query !== 'string' || query.length > 512) return null;
    if (query && query.split('&').some(pair=>!/^[^?&=]+=[^?&=]+$/.test(pair))) return null;
    const choices = {
      mode:modes.map(([id])=>id), area:Object.keys(company.regions), action:Object.keys(company.actions),
      filter:options.map(([id])=>id), tab:tabs.map(([id])=>id)
    };
    const selected = {};
    for (const [key,value] of new URLSearchParams(query)) {
      if (!Object.hasOwn(choices,key) || Object.hasOwn(selected,key) || !choices[key].includes(value)) return null;
      selected[key] = value;
    }
    return {...defaults,...selected};
  }

  function selectionURL(fieldId, state) {
    const params = new URLSearchParams();
    for (const key of Object.keys(defaults)) {
      if (state[key] !== defaults[key]) params.set(key,state[key]);
    }
    return fieldURL(fieldId) + (params.size ? '?' + params : '');
  }

  function attachSearch(root, {fields, assets, systems, field, state}) {
    const box = root.querySelector('.emap-search');
    const input = box.querySelector('input');
    const popup = box.querySelector('.emap-popup');
    const close = () => {
      popup.hidden = true;
      input.setAttribute('aria-expanded','false');
    };
    const results = () => {
      const words = input.value.trim().toLowerCase().split(/\s+/);
      let count = 0;
      const links = Object.values(assets).map(asset => {
        const system = systems[asset.system];
        const rows = asset.fields.map(id => fields[id]).filter(f => {
          const text = [f.id, f.title, asset.title, asset.system, system.title, system.domain,
            asset.owner, labels[f.protection], level[f.level], 'L'+f.level].join(' ').toLowerCase();
          return words.every(word => text.includes(word));
        });
        count += rows.length;
        if (!rows.length) return '';
        return `<section><h3>${esc(system.title)} ／ ${esc(asset.title)}</h3>
          ${rows.map(f => `<a href="${f.id===field.id?esc(selectionURL(f.id,state)):fieldURL(f.id)}" data-em-result="${esc(f.id)}">
            <span>${esc(f.title)}<code>${esc(f.id)}</code></span>${badge(f.protection)}</a>`).join('')}</section>`;
      }).join('');
      popup.innerHTML = `<div class="emap-hit" role="status">${count ? `${count} 个匹配字段` : '未找到字段，请尝试系统名或资产名。'}</div>${links}`;
      popup.scrollTop = 0;
      popup.hidden = false;
      input.setAttribute('aria-expanded','true');
    };
    input.addEventListener('input', results);
    input.addEventListener('focus', results);
    input.addEventListener('click', () => { if (popup.hidden) results(); });
    box.addEventListener('focusout', e => { if (!box.contains(e.relatedTarget)) close(); });
    box.addEventListener('keydown', e => {
      if (e.isComposing) return;
      if (e.key === 'Escape') {
        e.preventDefault();
        input.focus();
        close();
      } else if (e.key === 'Enter' && e.target === input) {
        e.preventDefault();
        if (popup.hidden) results();
        else popup.querySelector('a')?.click();
      } else if (['ArrowDown','ArrowUp'].includes(e.key)) {
        e.preventDefault();
        if (popup.hidden) results();
        const links = [input, ...popup.querySelectorAll('a')];
        const i = links.indexOf(e.target) + (e.key === 'ArrowDown' ? 1 : -1);
        links[(i+links.length) % links.length].focus();
      }
    });
    popup.addEventListener('click', e => { if (e.target.closest('a')) close(); });
  }

  function layout(ids, edges) {
    const incoming = id => edges.filter(edge => edge.dst === id);
    const depth = new Map();
    function rank(id, stack = []) {
      if (depth.has(id)) return depth.get(id);
      if (stack.includes(id)) return 0;
      const result = Math.max(0, ...incoming(id).map(e => 1 + rank(e.src, [...stack,id])));
      depth.set(id,result);
      return result;
    }
    // Align short input paths to the next layer, keeping edges clear of other nodes.
    ids.forEach(id => rank(id));
    for (const id of [...ids].sort((a,b) => rank(b)-rank(a))) {
      const targets = edges.filter(edge => edge.src === id).map(edge => rank(edge.dst));
      if (targets.length) depth.set(id, Math.min(...targets)-1);
    }
    const columns = [];
    for (const id of ids) (columns[rank(id)] ??= []).push(id);
    // Put continuing branches near the middle; terminal siblings stay on either side.
    const rows = Math.max(...columns.map(column => column.length));
    const centers = new Map();
    for (const column of columns) {
      if (column.length >= 3) {
        const center = column.findIndex(id => edges.some(edge => edge.src === id));
        if (center >= 0) column.splice(Math.floor(column.length/2), 0, ...column.splice(center,1));
      }
      const parentY = id => centers.get(incoming(id)[0]?.src)?.y || 0;
      column.sort((a,b) => parentY(a) - parentY(b));
      column.forEach((id, i) => centers.set(id, {
        x:rank(id)*240+120, y:(i+(rows-column.length)/2)*92+48
      }));
    }
    return {width:columns.length*240, height:rows*92+4, centers};
  }

  function nodeLink(field, point, width, selected, context) {
    const {assets,systems,fields} = context;
    const asset = assets[field.asset];
    const sourceNames = field.upstream.map(id => assets[fields[id]?.asset]?.title).filter(Boolean);
    const cls = `emap-node emap-node-${field.protection}${selected ? ' emap-current' : ''}`;
    const desc = [systems[asset.system].title,asset.title,field.title,level[field.level],
      labels[field.protection],asset.owner];
    if (sourceNames.length) desc.push('来自'+sourceNames.join('、'));
    return `<a class="${cls}" href="${fieldURL(field.id)}" data-em-node="${esc(field.id)}"
      aria-label="${esc(desc.join(' · '))}" ${selected?'aria-current="true"':''}
      style="--emap-x:${point.x/width*100}%;--emap-y:${point.y}px;--emap-w:${198/width*100}%">
      <span class="emap-node-from">${sourceNames.length ? icon('arrow')+' 来自 '+esc(sourceNames.join('、')) : field.complete?'源字段':'来源待确认'}</span>
      <span class="emap-node-asset">${icon(asset.kind)}${esc(asset.title)}</span>
      <span class="emap-node-main"><strong>${esc(field.title)}</strong>${badge(field.protection)}</span>
    </a>`;
  }

  function drawDiagram(root, context, mode) {
    const {field, trace, data, fields, assets, systems} = context;
    const catalog = data.catalog;
    const visible = new Set([...trace.upstream,field.id,...trace.downstream]);
    if (mode !== 'all') {
      const kept = new Set([field.id]);
      for (const id of [field.id,...trace.downstream]) {
        const f = fields[id];
        if (mode === 'download' ? assets[f.asset].kind === 'download' : !f.complete) {
          kept.add(id);
          data.fields[id].upstream.forEach(src => kept.add(src));
        }
      }
      for (const id of visible) if (!kept.has(id)) visible.delete(id);
    }
    const edges = catalog.lineage.filter(e => visible.has(e.src) && visible.has(e.dst));
    const {width,height,centers} = layout([...visible],edges);
    const lines = edges.map(e => {
      const a = centers.get(e.src), b = centers.get(e.dst);
      const l = a.x+99, r = b.x-99, mid = (l+r)/2;
      return `<g data-em-src="${esc(e.src)}" data-em-dst="${esc(e.dst)}" class="emap-edge${e.verified?'':' emap-unchecked'}">
        <path d="M${l} ${a.y} C${mid+3} ${a.y} ${mid-3} ${b.y} ${r-4} ${b.y}"/>
        <path class="emap-tip" d="M${r-7} ${b.y-4} l7 4 -7 4Z"/></g>`;
    }).join('');
    const above = trace.upstream.filter(id=>visible.has(id)).length;
    const below = trace.downstream.filter(id=>visible.has(id)).length;
    root.querySelector('.emap-heading span').textContent = `${above} 个上游 · ${below} 个下游`;
    const chart = root.querySelector('.emap-stage');
    const readout = root.querySelector('.emap-readout');
    chart.innerHTML = `<div class="emap-canvas" style="--emap-max:${width*1.28}px;--emap-h:${height}px">
      <svg aria-hidden="true" class="emap-lines" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none">${lines}</svg>
      ${[...centers].map(([id,pt])=>nodeLink(fields[id],pt,width,id===field.id,context)).join('')}
      </div>`;
    const show = id => {
      const f = fields[id], asset = assets[f.asset];
      const incoming = catalog.lineage.find(e => e.dst === id);
      const path = data.fields[id];
      const group = new Set([id,...path.downstream,...path.upstream]);
      chart.querySelectorAll('[data-em-node]').forEach(n => {
        n.classList.toggle('emap-muted', !group.has(n.dataset.emNode));
      });
      chart.querySelectorAll('.emap-edge').forEach(g => {
        g.classList.toggle('emap-muted', !group.has(g.dataset.emSrc) || !group.has(g.dataset.emDst));
      });
      let note = incoming?.rule || asset.purpose;
      if (!f.complete) {
        note = f.issues.map(i => catalog.issue_labels[i]).join(' · ');
        if (f.transform==='mask_last4') note = '末四位掩码未通过核验，' + note;
      }
      readout.innerHTML = `<div>${icon(f.complete?'shield':'warning')}<b>${esc(systems[asset.system].title)} · ${esc(asset.owner)}</b></div>
        <span>${esc(note)}</span><code>${esc(id)}</code>`;
      readout.classList.toggle('emap-alert',!f.complete);
    };
    chart.querySelectorAll('.emap-node').forEach(node => {
      const focus = () => show(node.dataset.emNode);
      node.addEventListener('mouseenter', focus);
      node.addEventListener('focus', focus);
      node.addEventListener('mouseleave', () => show(field.id));
      node.addEventListener('blur', () => show(field.id));
    });
    show(field.id);
  }

  function staffLink(person) {
    return `<a class="emap-person" href="#person/${encodeURIComponent(person.id)}">
      ${esc(person.name)}${icon('arrow')}</a>`;
  }

  function actionFields(cap, context) {
    const {fields,company} = context;
    const action = company.actions[cap.action];
    const gap = action.complete ? '' : '<span class="emap-badge emap-unknown">功能待核验</span>';
    return `<span class="emap-action-name">${esc(action.title)}${action.external?icon('download'):''}${gap}</span>
      <span class="emap-field-links">${cap.fields.map(id => `<a href="${id===context.field.id?esc(selectionURL(id,context.state)):fieldURL(id)}">
        ${esc(fields[id].title)} ${badge(fields[id].protection)}</a>`).join('')}</span>`;
  }

  function activityStat(kind, label, events, reason='') {
    // Field events are successful operations, ordered by most recent date.
    const latest = events[0]?.date;
    const detail = latest ? `最近 <time datetime="${esc(latest)}">${esc(latest)}</time>` : esc(reason);
    return `<span class="emap-stat" data-em-stat="${kind}">${esc(label)}
      ${detail ? `<small>${detail}</small>` : ''}</span>`;
  }

  function staffActivity(holder, context) {
    const {company,trace,fieldTrace,fields} = context;
    const person = company.people[holder.subject];
    const isExport = row => company.actions[row.action].external;
    const selected = trace.events.filter(e => e.subject === holder.subject);
    const exported = selected.filter(isExport);
    const exportOnly = trace.actions.every(id => company.actions[id].external);
    const sources = holder.capabilities.filter(isExport).map(c =>
      person.effective.find(v => v.action === c.action && v.region === c.region));
    let reason = '';
    if (sources.some(s => s?.denied)) reason = '有拒绝记录';
    if (sources.some(s => s?.usage === 'incomplete')) reason += reason ? ' · 日志不足' : '日志覆盖不足';
    const stats = [];
    if (!exportOnly) {
      stats.push(activityStat('current', selected.length ? `操作成功 ${selected.length} 次` : '未见操作成功', selected));
    }
    if (sources.length || exported.length) {
      const label = exported.length ? `${exportOnly ? '导出成功' : '其中导出'} ${exported.length} 次` : '未见导出成功';
      stats.push(activityStat('export',label,exported,reason));
    }
    const current = `<span class="emap-usage">${stats.join('')}</span>`;
    const records = selected.length ? `<div class="emap-staff-events"><strong>当前范围成功操作</strong>
      ${selected.map(e => `<span>${esc(e.date)} · ${esc(company.actions[e.action].title)} · ${esc(company.regions[e.region])} <code>${esc(e.id)}</code></span>`).join('')}</div>` : '';
    // Preserve the wider context separately so a masked lookup never counts as a raw read.
    const full = fieldTrace.events.filter(e => e.subject === holder.subject);
    const downloads = full.filter(isExport);
    const other = fieldTrace.holders.find(h => h.subject === holder.subject).capabilities
      .filter(cap => !holder.capabilities.some(row => row.action===cap.action && row.region===cap.region));
    const omitted = full.filter(e => !selected.some(row => row.id===e.id));
    const pathName = row => [company.regions[row.region],company.actions[row.action].title,
      ...distinct(row.fields.map(id=>labels[fields[id].protection]))].map(esc).join(' · ');
    const baseline = !other.length && !omitted.length ? '' : `<div class="emap-baseline">
      <strong>该员工 · 本字段全部链路</strong>
      ${activityStat('all',`操作成功 ${full.length} 次`,full)}
      ${fieldTrace.external.length ? activityStat('all-export',downloads.length ? `其中导出 ${downloads.length} 次` : '未见导出成功',downloads) : ''}
      ${other.length?`<p>筛选外的授权路径　${other.map(pathName).join('，')}</p>`:''}
      ${omitted.map(e=>`<p>筛选外的成功操作　${esc(e.date)} · ${pathName(e)} <code>${esc(e.id)}</code></p>`).join('')}
    </div>`;
    return {current,records,baseline};
  }

  function staffRow(holder, context) {
    const {fields, company} = context;
    const person = company.people[holder.subject];
    const capabilities = holder.capabilities;
    const grantIds = new Set(capabilities.flatMap(cap => cap.grants));
    const grants = person.grants.filter(g => grantIds.has(g.id) && g.active);
    const routes = distinct(grants.map(g=>g.role)).map(key=>{
      const ids = grants.filter(g=>g.role===key).map(g=>g.id);
      const areas = distinct(capabilities.filter(cap=>cap.grants.some(id=>ids.includes(id))).map(cap=>company.regions[cap.region]));
      return `<span>${esc(company.roles[key].title)} <span>· ${esc(areas.join('、'))}</span></span>`;
    });
    const kinds = sortedFlags(capabilities.flatMap(cap => cap.fields.map(id => fields[id].protection)));
    const {current,records,baseline} = staffActivity(holder,context);
    const download = downloadState(holder,company);
    const downloadLabel = {left:'下载权限残留',verified:'下载功能已核验',pending:'下载待核验'}[download];
    const status = holder.status === 'left' ? '<span class="emap-flag">离职残留</span>'
      : holder.status === 'moved' ? '<span class="emap-flag emap-move">已调岗</span>' : '';
    const details = capabilities.map(cap => {
      const source = person.effective.find(row => row.action === cap.action && row.region === cap.region);
      const paths = (source?.sources || []).filter(s => cap.grants.includes(s.grant));
      const evidence = source?.last_success ? '最近成功 '+source.last_success : '未见成功记录';
      return `<div class="emap-grant"><div>${actionFields(cap,context)}</div>
        <div>${paths.map(s => `<div>${esc(s.path)} → ${esc(s.via.map(id => company.roles[id].title).join(' → '))}</div>`).join('')}
          <small>${esc(company.regions[cap.region])} · ${esc(evidence)}${source?.usage==='incomplete'?' · 日志有缺口':''}${source?.denied?' · 含拒绝记录':''}</small>
        </div></div>`;
    }).join('');
    return `<details class="emap-staff" data-em-holder="${esc(person.id)}">
      <summary>
        <span class="emap-identity"><b>${esc(person.name)}</b>${status}<small>${esc(person.department)}<span> · </span><br>${esc(person.job)}</small></span>
        <span class="emap-reach">${routes.join('')}<small>${grants.length} 条授权来源</small></span>
        <span class="emap-types">${kinds.map(badge).join('')}${download?`<span class="emap-export emap-export-${download}">${icon('download')}${downloadLabel}</span>`:''}</span>
        ${current}
        ${icon('reveal')}
      </summary>
      <div class="emap-expanded"><div class="emap-exp-head">
        <strong>${esc(person.name)} · ${esc(person.id)}</strong><a href="#person/${encodeURIComponent(person.id)}">查看员工与授权来源 ${icon('arrow')}</a></div>
        ${holder.status==='left'?'<p class="emap-residual">离职后仍有未到期的授权来源。需要核对系统回收情况，不能据此认定离职后仍能登录。</p>':''}
        ${details}
        ${records}${baseline}
      </div>
    </details>`;
  }

  function downloadState(holder, company) {
    const downloads = holder.capabilities.filter(c => company.actions[c.action].external);
    if (!downloads.length) return '';
    if (holder.status==='left') return 'left';
    return downloads.some(c=>company.actions[c.action].complete) ? 'verified' : 'pending';
  }

  function roleMembers(key, holders, company) {
    const members = [];
    for (const holder of holders) {
      const person = company.people[holder.subject];
      const entry = new Set(), inherited = new Set();
      for (const cap of holder.capabilities) {
        const row = person.effective.find(r=>r.action===cap.action && r.region===cap.region);
        for (const path of row.sources) {
          if (!cap.grants.includes(path.grant) || !path.via.includes(key)) continue;
          (path.via[0]===key ? entry : inherited).add(cap.region);
        }
      }
      if (entry.size || inherited.size) members.push({person,entry,inherited});
    }
    return members;
  }

  function roleRow({key, role, members}, context) {
    const {trace, company, related} = context;
    const scopes = role.effective.filter(action => trace.actions.includes(action));
    const countLink = entry => {
      const n = entry ? members.filter(m=>m.entry.size).length : members.length;
      const text = `${entry?'入口授权':'含继承'} <b>${n}</b> 人`;
      // Keep status-specific and partial multi-operation counts in this filtered roster.
      if (!n || context.filter==='left' || (scopes.length>1 && scopes.length!==role.effective.length)) {
        return `<span>${text}</span>`;
      }
      const params = new URLSearchParams({role:key});
      if (entry) params.set('mode','entry');
      if (context.region) params.set('area',context.region);
      if (scopes.length===1) {
        const outputs = company.actions[scopes[0]].fields.filter(id=>related.has(id));
        params.set('action',scopes[0]);
        if (outputs.length===1) params.set('field',outputs[0]);
      }
      return `<a href="#directory?${esc(params)}" title="在员工与角色中核对这 ${n} 人">${text}${icon('arrow')}</a>`;
    };
    const areaNames = areas => [...areas].map(r=>esc(company.regions[r])).join('、');
    const names = members.map(({person,entry,inherited})=>{
      const status = person.status==='left' ? '<span class="emap-flag">离职残留</span>' :
        person.status==='moved' ? '<span class="emap-flag emap-move">已调岗</span>' : '';
      return `<li data-em-member="${esc(person.id)}">
        <span>${staffLink(person)} ${status}</span>
        ${entry.size?`<span>入口 · ${areaNames(entry)}</span>`:''}
        ${inherited.size?`<span>继承 · ${areaNames(inherited)}</span>`:''}
      </li>`;
    }).join('');
    return `<article class="emap-role" data-em-role="${esc(key)}">
      <div><strong>${esc(role.title)}</strong> <code>${esc(key)}</code>
      <p class="emap-role-numbers">${countLink(true)}${countLink(false)}</p>
      ${members.length?`<details class="emap-role-staff"><summary>查看人员与数据区域</summary><ul>${names}</ul></details>`:''}</div>
      <div>${scopes.map(id => {
        const cap = {action:id, fields:company.actions[id].fields.filter(f => related.has(f))};
        const routes = role.paths.filter(p=>p.action===id).map(path =>
          path.via.length > 1 ? path.via.map(v=>company.roles[v].title).join(' → ') : '直接包含');
        return `<div class="emap-role-path">${actionFields(cap,context)}<small>${esc(routes.join('、'))}</small></div>`;
      }).join('')}</div></article>`;
  }

  function auditRow(event, context) {
    const {company} = context;
    const person = company.people[event.subject];
    return `<article class="emap-event" data-em-event="${esc(event.id)}">
      <div><time>${esc(event.date)}</time><code>${esc(event.id)}</code></div>
      <div>${staffLink(person)}<small>${esc(company.regions[event.region])} · ${esc(person.department)}</small></div>
      <div>${actionFields(event,context)}</div><span class="emap-success">${icon('shield')}成功</span>
      </article>`;
  }

  function scoped(context, mode, actionId='', region='', filter='all') {
    const {trace,company,fields,assets} = context;
    const related = new Set([...context.related].filter(id => {
      const field = fields[id];
      if (mode === 'unknown' && field.complete) return false;
      if (mode === 'download' && assets[field.asset].kind !== 'download') return false;
      return filter !== 'plain' || field.protection === 'plain';
    }));
    const actions = trace.actions.filter(id => {
      const action = company.actions[id];
      if (actionId && id!==actionId) return false;
      if (filter==='download' && !action.external) return false;
      if (filter==='unknown' && action.complete) return false;
      return action.fields.some(column => related.has(column));
    });
    const selected = id => filter!=='left' || company.people[id].status==='left';
    const matching = rows => rows
      .filter(row => actions.includes(row.action) && (!region || row.region===region))
      .map(row => ({...row, fields:row.fields.filter(id => related.has(id))}))
      .filter(row => row.fields.length);
    const holders = trace.holders.filter(h=>selected(h.subject))
      .map(h=>({...h,capabilities:matching(h.capabilities)})).filter(h=>h.capabilities.length);
    const events = matching(trace.events.filter(e=>selected(e.subject)));
    const roles = Object.entries(company.roles)
      .filter(([,role])=>role.effective.some(id=>actions.includes(id)))
      .map(([key,role])=>({key,role,members:roleMembers(key,holders,company)}))
      .filter(row=>row.members.length || (!region && filter!=='left'));
    return {...context,related,region,filter,trace:{...trace,actions,holders,events,roles}};
  }

  function holderNote(holders,events,company) {
    const states = holders.map(h=>downloadState(h,company)).filter(Boolean);
    if (!states.length) return '按员工去重。展开核对数据区域、授权来源和成功记录。';
    const count = key => states.filter(state=>state===key).length;
    const subjects = new Set(holders.map(h=>h.subject));
    const downloads = events.filter(e=>subjects.has(e.subject) && company.actions[e.action].external);
    const users = distinct(downloads.map(e=>e.subject)).length;
    const observed = users ? `${users} 人有导出成功记录（共 ${downloads.length} 次）` : '未见导出成功记录';
    return `<span class="emap-downloads"><b>${states.length} 人有下载路径</b>
      <span>在职且功能已核验 ${count('verified')} 人</span><span>在职待核验 ${count('pending')} 人</span>
      <span>离职残留 ${count('left')} 人</span></span>
      <span>${observed}。功能核验限于字段目录与样本，文件是否送达需另查回执。</span>`;
  }

  function influenceLinks({field,fieldTrace,fields,assets,company,state,trace}) {
    const source = id => assets[fields[id].asset].kind === 'table';
    const inputs = [field.id,...fieldTrace.upstream].filter(source);
    if (!inputs.length) return '未找到源字段，暂不能核对字段影响。';
    if ((fieldTrace.actions.length || state.action) && !trace.actions.length) return '当前路径没有可对照的功能。';
    // A base column can affect a join even without contributing a value to the projection.
    const overview = source(field.id) && !state.action && state.mode==='all' && state.filter==='all';
    const actions = overview || !trace.actions.length ? [''] : trace.actions;
    const multiple = inputs.length * actions.length > 1;
    const links = inputs.flatMap(id => actions.map(code => {
      const target = id + (code ? '~'+code : '');
      const origin = assets[fields[id].asset].title+' · '+fields[id].title;
      const name = code ? company.actions[code].title : '';
      const detail = [origin,name].filter(Boolean).join(' → ');
      const label = !multiple ? '查看字段影响实验' : inputs.length===1 ? name :
        actions.length===1 ? fields[id].title : detail;
      return `<a class="emap-influence" href="#influence/${esc(target)}" title="${esc(detail)}"
        aria-label="查看字段影响实验 · ${esc(detail)}">${esc(label)} →</a>`;
    }));
    const prompt = multiple ? '字段影响实验 · 选择'+(inputs.length>1?'来源':'功能') :
      !source(field.id) && !field.complete ? '按声明来源核对。' :
      !source(field.id) && !trace.actions.length ? '仅核对源字段。' : '';
    return prompt + links.join('');
  }

  function attachEvidence(root, context) {
    const {company,state,field} = context;
    const panel = root.querySelector('.emap-evidence');
    let graphMode;
    function render() {
      const {mode,action,area:region,filter:preference,tab} = state;
      const url = selectionURL(field.id,state);
      if (location.hash !== url) history.replaceState(history.state,'',url);
      if (graphMode!==mode) {
        graphMode = mode;
        root.querySelectorAll('[data-em-mode]').forEach(button=>{
          button.setAttribute('aria-pressed',String(button.dataset.emMode===mode));
        });
        drawDiagram(root,context,mode);
      }
      root.querySelector('.emap-current').setAttribute('href',url);
      const available = scoped(context,mode).trace.actions;
      const outside = !!action && !available.includes(action);
      const choices = outside ? [action,...available] : available;
      const select = panel.querySelector('[data-em-action]');
      select.innerHTML = `<option value="">全部功能 · ${available.length}</option>${choices.map(id=>
        `<option value="${esc(id)}">${esc(company.actions[id].title)}</option>`).join('')}`;
      select.value = action;
      panel.querySelector('[data-em-region]').value = region;
      const views = Object.fromEntries(options.map(([key])=>[key,scoped(context,mode,action,region,key)]));
      const active = views[preference];
      const {trace} = active;
      root.querySelector('.emap-experiments').innerHTML = influenceLinks(active);
      const warning = panel.querySelector('.emap-conflict');
      warning.hidden = !!trace.actions.length || (!action && !context.trace.actions.length);
      warning.textContent = warning.hidden ? '' : outside ?
        `当前血缘不含“${company.actions[action].title}”。已保留所选功能，交集为空。请切换血缘或清除筛选。` :
        '所选路径与当前筛选条件没有交集。请调整条件或清除筛选。';
      panel.querySelector('[data-em-reset]').hidden = mode==='all' && !action && !region && preference==='all';
      const results = trace[tab];
      const unit = tabs.find(t=>t[0]===tab)[3];
      if (tab==='holders') results.sort((a,b)=>Number(b.status==='left')-Number(a.status==='left') ||
        Number(b.status==='moved')-Number(a.status==='moved'));
      const item = {holders:staffRow,roles:roleRow,events:auditRow}[tab];
      const nothing = {holders:'当前范围内未发现匹配的有效授权。',roles:'没有匹配的角色入口。',events:'当前样本未见匹配的成功操作，不能据此断定从未使用。'}[tab];
      panel.querySelector('.emap-rows').innerHTML = results.map(r=>item(r,active)).join('') || `<p class="emap-empty">${nothing}</p>`;
      panel.querySelector('.emap-count').textContent = `${results.length} ${unit}`;
      const notes = {
        holders:holderNote(trace.holders,trace.events,company),
        roles:'入口授权包括直接授予和组授权。含继承人数合并入口和上级角色路径，按人去重。'+
          (region || preference==='left' ? '仅展示筛选后有人持有的角色。' : ''),
        events:`${distinct(trace.events.map(e=>e.subject)).length} 人有成功记录。功能调用无法证明逐行阅读或文件送达。`
      };
      const status = preference==='left' ? '按当前离职状态筛选，记录可能发生在离职前。' : '';
      panel.querySelector('.emap-caption').innerHTML = notes[tab] + (status?`<span>${status}</span>`:'');
      panel.querySelectorAll('[data-em-tab]').forEach(btn=>{
        const key = btn.dataset.emTab;
        btn.setAttribute('aria-pressed',String(key===tab));
        btn.querySelector('span').textContent = trace[key].length;
      });
      panel.querySelectorAll('[data-em-filter]').forEach((btn,i)=>{
        const [key,label] = options[i];
        const view = views[key].trace;
        btn.hidden = key!=='all' && key!==preference && !view.holders.length && !view.events.length && !view[tab].length;
        btn.firstChild.textContent = key==='all' ? {holders:'全部人员',roles:'全部角色',events:'全部记录'}[tab] :
          key==='left' && tab==='events' ? '已离职人员' : label;
        btn.querySelector('b').textContent = view[tab].length+' '+unit;
        btn.setAttribute('aria-pressed',String(key===preference));
      });
    }
    panel.innerHTML = `<div class="emap-toolbar">
      <div class="emap-tabs" role="group" aria-label="证据类型">${tabs.map(([key,glyph,title]) =>
        `<button type="button" data-em-tab="${key}">${icon(glyph)}${title}<span></span></button>`).join('')}</div>
      <div class="emap-scope">
        <label class="emap-select"><select data-em-action aria-label="筛选相关功能"></select>${icon('reveal')}</label>
        <label class="emap-region"><select data-em-region aria-label="筛选数据区域">
          <option value="">全部数据区域</option>${Object.entries(company.regions).map(([id,name])=>
            `<option value="${esc(id)}">${esc(name)}数据</option>`).join('')}</select>${icon('reveal')}</label>
      </div>
      </div><div class="emap-filters" role="group" aria-label="筛选授权路径与成功操作">
        ${options.map(([key,label])=>`<button type="button" data-em-filter="${key}">${label}<b></b></button>`).join('')}
        <button type="button" data-em-reset hidden>清除筛选</button></div>
      <p class="emap-conflict" role="status" hidden></p>
      <div class="emap-hint"><div class="emap-caption"></div><strong class="emap-count" role="status"></strong></div>
      <div class="emap-rows"></div>`;
    root.addEventListener('click', e => {
      const btn = e.target.closest('button');
      if (!btn) return;
      const {emMode,emFilter,emTab} = btn.dataset;
      if (btn.hasAttribute('data-em-reset')) Object.assign(state,defaults);
      else if (emMode && emMode!==state.mode) state.mode = emMode;
      else if (emTab && emTab!==state.tab) state.tab = emTab;
      else if (emFilter && emFilter!==state.filter) state.filter = emFilter;
      else return;
      render();
    });
    panel.addEventListener('change', e => {
      if (e.target.matches('[data-em-action]')) state.action = e.target.value;
      else if (e.target.matches('[data-em-region]')) state.area = e.target.value;
      else return;
      render();
    });
    render();
  }

  window.renderEnterpriseMap = (container, fieldId='customer.phone', query='') => {
    const data = window.GOVERNANCE;
    if (!data?.catalog || !data.fields || !Object.hasOwn(data.fields,fieldId)) {
      container.textContent = '未找到字段，请检查本地目录快照。';
      return;
    }
    const {company,catalog} = data;
    const assets = index(catalog.assets), fields = index(catalog.fields), systems = index(catalog.systems);
    const field = fields[fieldId], trace = data.fields[fieldId], asset = assets[field.asset];
    const related = new Set([field.id,...trace.downstream]);
    const root = document.createElement('div');
    root.className = 'emap';
    const modes = [['all','全部血缘',true],['download','下载链路',trace.external.length],['unknown','待核验',trace.incomplete.length]]
      .filter(([, ,n])=>n);
    const state = parseSelection(query,modes,company);
    if (!state) {
      root.innerHTML = `<section class="emap-panel emap-invalid" role="alert">
        <h2>无法应用地图筛选条件</h2>
        <p>请检查血缘、区域、功能、路径和证据类型。每个条件只能出现一次。</p>
        <a data-em-reset href="${fieldURL(field.id)}">清除筛选，查看${esc(asset.title)}的${esc(field.title)} →</a></section>`;
      container.replaceChildren(root);
      return;
    }
    const context = {data, field, trace, fieldTrace:trace, assets, fields, systems, company, related, state};
    const shortcuts = [['customer.phone','手机号'],['payment.bank_account','收款账号'],['reconciliation.delta_minor','对账差额']];
    root.innerHTML = `<div class="emap-head">
      <div class="emap-title">
        <div class="emap-h1"><h1>${esc(field.title)}</h1>
          <span class="emap-level emap-l${field.level}">${field.level?'L'+field.level+' ':''}${level[field.level]}</span>
          ${badge(field.protection)}
          ${field.id.startsWith('reconciliation.')||field.id==='payment.bank_account'?'<a class="emap-change" href="#fields/daily-east-normal-63">字段必要性实验 →</a>':''}
          ${['customer.phone','order_masked.phone','customer_masked.phone'].includes(field.id)?'<a class="emap-change" href="#pairing/stale">尾号联查 →</a>':''}
          <a class="emap-change" href="#changes/mask_plain" title="模拟六种目录变更，复核对人员和申请的影响">变更影响实验 →</a></div>
        <p>${esc(systems[asset.system].title)} <i>/</i> ${esc(asset.title)} <code>${esc(field.id)}</code></p>
      </div>
      <div class="emap-discovery"><div class="emap-search">${icon('search')}
        <input type="search" placeholder="搜索资产、字段或负责人" aria-label="搜索资产、字段或负责人" autocomplete="off"
          aria-expanded="false" aria-controls="emap-results" role="combobox" aria-autocomplete="list" aria-haspopup="dialog">
        <div id="emap-results" class="emap-popup" role="dialog" aria-label="字段搜索结果" hidden></div></div>
        <nav aria-label="常用字段">${catalog.assets.length} 项资产 · ${catalog.fields.length} 列
        ${shortcuts.filter(([id])=>id!==field.id).map(([id,name])=>`<a href="${fieldURL(id)}">${name}</a>`).join('')}</nav>
      </div></div>
      <section class="emap-panel emap-graph" aria-label="字段血缘">
        <div class="emap-bar"><div class="emap-heading">${icon('graph')}<h2>字段血缘</h2>
          <span>${trace.upstream.length} 个上游 <i>·</i> ${trace.downstream.length} 个下游</span></div>
          <div class="emap-modes" role="group" aria-label="筛选图中路径">${modes.map(([key,name,n])=>
            `<button type="button" data-em-mode="${key}">${name}${n===true?'':' '+n}</button>`).join('')}</div></div>
        <div class="emap-stage"></div>
        <div class="emap-readout"></div>
      </section>
      <div class="emap-disclaimer"><span><b></b> 样本核验</span><span><b></b> 待核验</span><span>${icon('download')} 下载入口</span>
        <p>图中只展示取值路径。</p><div class="emap-experiments"></div></div>
      <section class="emap-panel emap-evidence" aria-label="权限及使用证据"></section>`;
    container.replaceChildren(root);
    attachSearch(root,context);
    attachEvidence(root,context);
  };
})();
