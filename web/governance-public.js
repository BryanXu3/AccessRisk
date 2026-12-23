(() => {
  'use strict';
  const fmt = n => n.toLocaleString('zh-CN');
  const pct = (a, b) => b ? (100 * a / b).toFixed(1) + '%' : '无样本';
  const esc = text => String(text).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const pick = (obj,key,alt) => Object.hasOwn(obj,key) ? key : alt;
  const base = {group:'both',minimum:5,rule:'majority'};
  const measures = ['eligible','nonempty','exact_nonempty','exact','held','matched','added','omitted','extra_people','miss_people'];

  function check(data){
    if (data?.schema !== 'public-groups/1' || !/^[a-f0-9]{64}$/.test(data.archive) ||
        !data.facts?.rows || !data.facts.families?.PERMGROUP || !data.controls?.length) throw new Error('Missing summary');
    const options = Object.keys(data.groups).flatMap(g=>data.minimums.flatMap(n=>Object.keys(data.rules).map(r=>[g,n,r].join('.'))));
    const keys = new Set(data.grid.map(row=>[row.group,row.minimum,row.rule].join('.')));
    if (options.length!==data.grid.length || !options.every(key=>keys.has(key))) throw new Error('Missing comparison');
    for(const v of [...data.grid,...data.controls]) {
      if(!measures.every(k=>Number.isSafeInteger(v[k]) && v[k]>=0) ||
         v.matched+v.omitted!==v.held || v.eligible>data.facts.rows || v.nonempty>v.eligible ||
         v.exact_nonempty>v.nonempty || v.exact_nonempty>v.exact ||
         v.exact>v.eligible || v.extra_people>v.eligible || v.miss_people>v.eligible ||
         v.exact-v.exact_nonempty>v.eligible-v.nonempty) throw new Error('Invalid comparison');
    }
  }
  const labels = {any:'一人持有',majority:'过半持有',all:'全员持有'};
  const ruling = {
    any:'只需一名同事持有就推荐。罕见的临时权限也可能扩散给整组人。',
    majority:'严格超过一半才推荐。若有 6 名同事，至少 4 名持有时才算通过。',
    all:'所有可比同事都持有才推荐。个别同事缺少某项权限，整组模板就可能少一项。'
  };
  const statement = row => `在 ${fmt(row.nonempty)} 名原来至少有一组权限的可比人员中，${fmt(row.exact_nonempty)} 人的权限组完全一致。`;
  const rowRate = row => pct(row.exact_nonempty,row.nonempty);

  function bars(v){
    const recommended = v.matched+v.added;
    const line=(title,total,rest,label,tone)=>`<div class="gp-side">
      <div class="gp-axis"><strong>${title}</strong><span>${fmt(total)} 对</span></div>
      <div class="gp-bar" aria-hidden="true"><i style="width:${total?100*v.matched/total:0}%"></i><i class="${tone}" style="width:${total?100*rest/total:0}%"></i></div>
      <div class="gp-axis gp-key"><span>重合 <b>${fmt(v.matched)}</b>　${pct(v.matched,total)}</span><span class="${tone}">${label} <b>${fmt(rest)}</b></span></div>
    </div>`;
    return `<section class="g-panel gp-panel gp-bars"><div class="gp-title"><h2>两份清单差在哪</h2><span>人 × 权限组</span></div>
      ${line('历史持有',v.held,v.omitted,'漏掉','gp-minus')}
      ${line('模板建议',recommended,v.added,'多出','gp-plus')}
      <p>每行各为 100%，同一个人可对应多组。共 ${fmt(v.miss_people)} 人至少漏一组，${fmt(v.extra_people)} 人至少多一组，两类人会重叠。</p></section>`;
  }
  function result(v, fact) {
    return `<section class="g-panel gp-panel gp-result">
        <div class="gp-title"><h2>权限组完全一致</h2><span>按人</span></div>
        <div class="gp-ratio"><b id="gp-rate">${rowRate(v)}</b><span><strong id="gp-exact">${fmt(v.exact_nonempty)}</strong> / ${fmt(v.nonempty)} 人</span></div>
        <p>仅比较历史上有权限组的人员。漏掉一组或多出一组，都不算一致。</p>
        <dl><div><dt>满足同事人数要求</dt><dd id="gp-eligible">${fmt(v.eligible)} / ${fmt(fact.rows)}</dd></div>
          <div><dt>其中历史记录为空</dt><dd>${fmt(v.eligible-v.nonempty)} 人</dd></div>
          <div><dt>把两边都为空也算一致</dt><dd>${fmt(v.exact)} 人 · ${pct(v.exact,v.eligible)}</dd></div></dl>
      </section>`;
  }
  function experiments(data,choice){
    const rows=data.grid.filter(r=>r.group===choice.group && r.minimum===choice.minimum);
    const v=rows.find(r=>r.rule===choice.rule);
    const isControl=Object.keys(base).every(k=>choice[k]===base[k]);
    return `<div class="gp-explanation"><p id="gp-summary" role="status">${ruling[v.rule]}<span class="gp-reader">${statement(v)}</span></p></div>
      <div class="gp-two">${result(v,data.facts)}${bars(v)}</div>
      <section class="g-panel gp-panel gp-compare">
        <div class="gp-title"><h2>同一批人，换一种投票规则</h2><span>${esc(data.groups[v.group])} · 至少 ${v.minimum} 位同事</span></div>
        <div class="gp-grid gp-col" aria-hidden="true"><span>规则</span><span>非空完全一致率</span><span>重合 / 对</span><span>漏掉 / 对</span><span>多出 / 对</span></div>
        ${rows.map(row=>`<button type="button" class="gp-grid gp-variant" data-variant="${row.rule}" aria-pressed="${v.rule===row.rule}">
          <strong>${esc(data.rules[row.rule])}</strong>
          <span class="gp-meter"><span class="gp-reader">非空完全一致率</span><b>${rowRate(row)}</b>
            <i aria-hidden="true"><u style="width:${row.nonempty?100*row.exact_nonempty/row.nonempty:0}%"></u></i></span>
          <span><small>重合</small>${fmt(row.matched)}</span><span><small>漏掉</small>${fmt(row.omitted)}</span><span><small>多出</small>${fmt(row.added)}</span>
        </button>`).join('')}
        <p>一致率衡量对历史清单的复原程度。多出的组可能有业务理由，漏掉的组也可能早就该收回。仅凭快照无法判断。</p>
      </section>
      ${isControl?permutation(data,v):`<div class="gp-reset"><span>部门内随机打乱的对照只复算了默认配置。</span><button type="button" class="g-link" data-original>还原主实验并查看对照 ↗</button></div>`}`;
  }
  function permutation(data,v){
    const ratios=data.controls.map(row=>row.exact_nonempty/row.nonempty).sort((a,b)=>a-b);
    const comparison=`${pct(ratios[0],1)} 至 ${pct(ratios.at(-1),1)}`;
    return `<section class="g-panel gp-panel gp-control">
      <div class="gp-title"><h2>职称有没有提供额外信息</h2><span>部门内置换 · ${ratios.length} 次</span></div>
      <p>保留部门与职称，把每人的整套权限组在同部门内随机交换，再做同样的比较。非空完全一致率从 <b>${rowRate(v)}</b> 变为 <b>${comparison}</b>。两者存在差异，但分组依据、历史分配和人员结构可能相互关联，这不能证明因果关系。</p>
      <details><summary>核对每次置换的分母</summary><div class="gp-runs">
        ${data.controls.map(r=>`<span>种子 ${r.seed}<b>${rowRate(r)}</b>${fmt(r.exact_nonempty)} / ${fmt(r.nonempty)} 人</span>`).join('')}</div>
        <p>同事数量和可比人群不变。调换后，有权限组的人可能落在同事不足的群体，因此各次非空人数不同。这里只展示实际范围，未进行显著性检验。</p>
      </details>
    </section>`;
  }

  function footer(data){
    const f=data.facts;
    return `<section class="g-panel gp-panel gp-source">
      <div class="gp-title"><h2>把问题带回审批桌</h2><a class="g-link" href="#request/wide">查看订单客服的申请 →</a></div>
      <p>同事持有某项权限时，向业务负责人核对任务、范围、期限与例外依据。再展开所有授权路径，将候选方案与经过确认的必需项和上限比较。公开样本没有这些审批约束，另用合成组织验证。</p>
      <p><a class="g-link" href="#queue/row-10-joint">如果有历史审批结果，怎样给人工复核排序？ →</a></p>
      <details><summary>逐人排除、数据范围与复算命令</summary>
        <p>一次只把一人当作待审对象。若要判断小周，先拿掉小周本人的整套权限组，用其余同事对每个组投票，再对照小周的历史清单。分组字段缺失或可比同事不足就跳过。变更门槛后，可比人员与分母也会变化。</p>
        <p>本地从快照读入 ${fmt(f.rows)} 行、${fmt(f.columns)} 列，取 ${fmt(f.families.PERMGROUP)} 个 PERMGROUP 列，共 ${fmt(f.assigned.PERMGROUP)} 对。地点代码只有一种取值。另有 ${fmt(f.history.rows)} 行权限变更，目标标识与快照列名没有直接匹配，未强行关联。变更事件不代表使用记录。</p>
        <div class="g-command"><code>.venv/bin/python scripts/study_public_entitlements.py --check</code></div>
        <p>原始归档 SHA-256　<code>${esc(data.archive)}</code></p>
      </details>
      <footer>来源　<a href="https://archive.ics.uci.edu/dataset/216/amazon+access+samples" target="_blank" rel="noopener noreferrer">Ken Montanez · Amazon Access Samples（2011）↗</a>　UCI Machine Learning Repository　<a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer">CC BY 4.0 ↗</a>　已转换为本地统计汇总。</footer>
    </section>`;
  }
  window.renderPublicGroups=function(main,data){
    check(data);
    const [, , group, cardinality, rule] = location.hash.slice(1).split('/');
    const choice = {group:pick(data.groups,group,base.group),rule:pick(data.rules,rule,base.rule),
      minimum:data.minimums.includes(Number(cardinality))?Number(cardinality):base.minimum};
    main.innerHTML=`<div class="gp-wrap">
      <div class="g-page-top"><div><h1>同岗能照抄权限吗</h1><p>用 ${fmt(data.facts.rows)} 条公开匿名记录，检验同事的权限能否复原个人历史清单。</p></div>
        <a class="g-btn" href="#research">返回方法与实验</a></div>
      <section class="g-panel gp-settings" aria-label="实验设置">
        <label>怎么选同事<select id="gp-group">${Object.entries(data.groups).map(([key,t])=>`<option value="${key}">${esc(t)}</option>`).join('')}</select></label>
        <label>排除本人后<select id="gp-size">${data.minimums.map(n=>`<option value="${n}">至少 ${n} 人</option>`).join('')}</select></label>
        <fieldset><legend>什么情况下纳入模板</legend>
          <div class="gp-toggles">${Object.keys(data.rules).map(k=>`<button type="button" data-choice="${k}" title="${esc(data.rules[k])}">${labels[k]}</button>`).join('')}</div>
        </fieldset>
        <button type="button" class="g-link" data-original>重置</button>
      </section>
      <div id="gp-out"></div>${footer(data)}
    </div>`;
    const app=main.firstElementChild;
    const cohort=app.querySelector('#gp-group'), size=app.querySelector('#gp-size');
    const out=app.querySelector('#gp-out');
    function update(push=false){
      cohort.value=choice.group;
      size.value=String(choice.minimum);
      for(const btn of app.querySelectorAll('[data-choice]'))btn.setAttribute('aria-pressed',btn.dataset.choice===choice.rule);
      out.innerHTML=experiments(data,choice);
      if(push) {
        const suffix=Object.keys(base).every(k=>choice[k]===base[k])?'':`/${choice.group}/${choice.minimum}/${choice.rule}`;
        history.replaceState(history.state,'','#research/public'+suffix);
      }
    }
    app.addEventListener('change',()=>{
      choice.group=cohort.value;choice.minimum=Number(size.value);
      update(true);
    });
    app.addEventListener('click',event=>{
      const btn=event.target.closest('button');
      if(!btn)return;
      const {variant,choice:rule,original}=btn.dataset;
      if(original!=null)Object.assign(choice,base);
      else if(variant||rule)choice.rule=variant||rule;
      else return;
      const reposition=out.contains(btn);
      update(true);
      if(variant)out.querySelector(`[data-variant="${variant}"]`).focus({preventScroll:true});
      else if(reposition)out.querySelector('.gp-control h2')?.scrollIntoView({block:'center'});
    });
    update();
  };
})();
