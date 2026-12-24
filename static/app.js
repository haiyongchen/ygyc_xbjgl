const TYPES = ['同参议价','增参单个','增参清单','本地供应商增品'];
const LIST_STEPS = ['联系电商新增商品','中资确认及zzsku赋码','电商商品编码映射','中资价格区间校验','推送对应专区','回传各专区链接'];

const state = {
  page: 'demand',
  typeFilter: '全部',
  kw: '',
  detailId: null,
  statTab: '询价增品',
  mineOnly: false,
  pageNo: 1,
  pageSize: 20
};

let demands = [];
let abnormals = [];
let issues = [];
let detailDemand = null;
let counts = {demands: 0, abnormalOpen: 0, issueRepeat: 0};
let listPage = {total: 0, page: 1, pages: 1, size: 20, typeCounts: {}};
let currentUser = null;
let draftFiles = [];
let pendingDemandId = '';
let zones = [];

function $(id){return document.getElementById(id)}
function toast(msg){const t=$('toast'); t.textContent=msg; t.style.display='block'; clearTimeout(toast._tm); toast._tm=setTimeout(()=>t.style.display='none',1800)}
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function me(){ return currentUser ? currentUser.label : ''; }
function tagType(t){return `<span class="tag blue">${esc(t)}</span>`}
function tagStatus(s){
  const map={'报价中':'orange','已选定':'blue','已下单':'blue','已完成':'green','已登记':'','处理中':'orange','已闭环':'green','已升级':'red','整改中':'orange'};
  return `<span class="tag ${map[s]||''}">${esc(s)}</span>`;
}
function drop(before, after){
  const b=parseFloat(before), a=parseFloat(after);
  if(!b || !a || b<=0) return '—';
  return ((b-a)/b*100).toFixed(1)+'%';
}
function fileSize(n){
  if(n<1024) return n+'B';
  if(n<1024*1024) return (n/1024).toFixed(1)+'KB';
  return (n/1024/1024).toFixed(1)+'MB';
}
function nowLocal(){
  const d = new Date();
  const p = n => String(n).padStart(2,'0');
  return `${d.getFullYear()}-${p(d.getMonth()+1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
function todayLocal(){
  return nowLocal().slice(0,10);
}

const APP_BASE = window.APP_BASE || '';
function appUrl(path){
  return APP_BASE + path;
}
async function api(path, options={}){
  const opts = Object.assign({credentials:'same-origin', headers:{}}, options);
  if(opts.body && !(opts.body instanceof FormData) && typeof opts.body !== 'string'){
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(opts.body);
  }
  const res = await fetch(appUrl(path), opts);
  const ctype = res.headers.get('Content-Type') || '';
  if(ctype.includes('application/json')){
    const data = await res.json();
    if(!res.ok || data.ok === false){
      const err = new Error(data.error || '请求失败');
      err.status = res.status;
      throw err;
    }
    return data;
  }
  if(!res.ok) throw new Error('请求失败');
  return res;
}

async function loadAll(){
  const data = await api('/api/bootstrap');
  currentUser = data.user;
  counts = data.counts || counts;
  const zoneData = await api('/api/zones');
  zones = zoneData.zones || [];
}
async function loadCounts(){
  const data = await api('/api/bootstrap');
  currentUser = data.user || currentUser;
  counts = data.counts || counts;
}
function listQuery(){
  const params = new URLSearchParams({
    page: String(state.pageNo),
    size: String(state.pageSize),
    mine: state.mineOnly ? '1' : '0'
  });
  if(state.page==='demand'){
    if(state.typeFilter!=='全部') params.set('type', state.typeFilter);
    if(state.kw) params.set('kw', state.kw);
  }
  return params.toString();
}
async function loadList(){
  const path = state.page==='abnormal' ? '/api/abnormals' : state.page==='issue' ? '/api/issues' : '/api/demands';
  const data = await api(path + '?' + listQuery());
  listPage = data;
  state.pageNo = data.page;
  state.pageSize = data.size;
  if(state.page==='abnormal') abnormals = data.items || [];
  else if(state.page==='issue') issues = data.items || [];
  else demands = data.items || [];
}
async function refresh(){
  await loadAll();
  await render();
}
function pagerHtml(unit){
  return `<div class="pager">
    <span>共 <b>${listPage.total}</b> ${unit}</span>
    <label>每页
      <select id="pageSize">
        ${[20,50,100].map(n=>`<option value="${n}" ${state.pageSize===n?'selected':''}>${n}</option>`).join('')}
      </select>
    </label>
    <button class="btn" data-page="prev" ${state.pageNo<=1?'disabled':''}>上一页</button>
    <span>第 <b>${state.pageNo}</b> / ${listPage.pages} 页</span>
    <button class="btn" data-page="next" ${state.pageNo>=listPage.pages?'disabled':''}>下一页</button>
    <label class="jump">跳至 <input id="pageJump" inputmode="numeric" value="${state.pageNo}"> 页</label>
    <button class="btn" id="btnJump">跳转</button>
  </div>`;
}
function toLocalInput(value){
  const m = String(value||'').match(/^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})/);
  return m ? `${m[1]}T${m[2]}` : '';
}
function fromLocalInput(value){
  return String(value||'').replace('T',' ').slice(0,16);
}
function isNumberText(value){
  const text = String(value||'').trim();
  return !text || /^\d+(?:\.\d+)?$/.test(text);
}
function zoneField(id, value){
  return `<div class="zone-pick">
    <input id="${id}" value="${esc(value||'')}" placeholder="输入专区名称搜索" autocomplete="off">
    <div class="zone-menu hidden" data-zone-menu="${id}"></div>
  </div>`;
}
function amountField(id, value, label){
  return `<div><label>${label}（元）</label><div class="unit"><input id="${id}" inputmode="decimal" value="${esc(value||'')}"><span>元</span></div></div>`;
}
function dateField(id, value, label){
  const raw = String(value||'');
  const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(raw);
  return `<div><label>${label}</label><input id="${id}" type="datetime-local" value="${esc(toLocalInput(raw))}" data-original="${esc(raw)}">${dateOnly?`<span class="date-note">原记录只有日期 ${esc(raw)}，未补时间</span>`:''}</div>`;
}
function readDateField(id){
  const el = $(id);
  const picked = fromLocalInput(el.value);
  if(picked) return picked;
  const original = el.dataset.original || '';
  return /^\d{4}-\d{2}-\d{2}$/.test(original) ? original : '';
}
function fillZoneMenu(id, keyword){
  const menu = document.querySelector(`[data-zone-menu="${id}"]`);
  if(!menu) return;
  const q = String(keyword||'').trim();
  const hits = zones.filter(name => !q || name.includes(q));
  menu.innerHTML = hits.map(name=>`<button type="button" data-zone-option="${id}" data-zone-name="${esc(name)}">${esc(name)}</button>`).join('') || '<div class="muted small" style="padding:8px 10px">没有匹配的专区</div>';
  menu.classList.remove('hidden');
}

function mineMatch(owner){
  return !state.mineOnly || owner===me();
}
function mineBar(){
  return `<div class="mine">
    <button class="btn ${state.mineOnly?'':'primary'}" data-mine="all">全部记录</button>
    <button class="btn ${state.mineOnly?'primary':''}" data-mine="mine">只看我的</button>
  </div>`;
}
function logList(rec){
  const logs = rec.logs || [];
  if(!logs.length) return '<div class="muted small">暂无操作记录</div>';
  return `<ul class="log">${logs.map(x=>`<li>${esc(x.time)} · ${esc(x.user)} · ${esc(x.action)}</li>`).join('')}</ul>`;
}
function attachItems(saved, drafts, removable, demandId){
  const files = [...(saved||[]).map(f=>({...f, draft:false})), ...(drafts||[]).map((f,i)=>({...f, draft:true, draftIndex:i}))];
  if(!files.length) return '<div class="muted small">还没有上传附件</div>';
  return `<ul class="attach-list">${files.map(f=>`<li>
    <span class="name">${esc(f.name)}</span>
    <span class="muted">${fileSize(f.size||0)}</span>
    ${f.id?`<button class="btn link" data-dl-id="${f.id}" data-demand="${esc(demandId||'')}">下载</button>`:`<span class="muted small">保存后可下载</span>`}
    ${removable?(f.draft?`<button class="btn link" data-rm-draft="${f.draftIndex}">移除</button>`:`<button class="btn link" data-rm-saved="${f.id}">移除</button>`):''}
  </li>`).join('')}</ul>`;
}

function showApp(){
  $('loginPage').classList.add('hidden');
  $('app').classList.remove('hidden');
  $('sideWho').textContent = '当前登录：' + me();
  $('userBox').innerHTML = `<span>当前操作人：${esc(me())}</span><button class="btn" id="btnLogout">退出登录</button>`;
  state.page = 'demand';
  state.detailId = null;
  state.mineOnly = false;
  state.typeFilter = '全部';
  state.kw = '';
  state.pageNo = 1;
  state.pageSize = 20;
  render();
}
function showLogin(){
  currentUser = null;
  $('app').classList.add('hidden');
  $('loginPage').classList.remove('hidden');
  $('loginErr').textContent = '';
  $('loginPassword').value = '';
}
async function tryLogin(){
  try{
    const data = await api('/api/login', {method:'POST', body:{account:$('loginAccount').value.trim(), password:$('loginPassword').value}});
    currentUser = data.user;
    await loadAll();
    showApp();
  }catch(e){
    $('loginErr').textContent = e.message || '账号或密码不正确';
  }
}

const NAV = [
  ['demand','需求登记'],
  ['abnormal','异常订单'],
  ['issue','电商问题点'],
  ['stat','统计分析']
];
function renderNav(){
  $('nav').innerHTML = NAV.map(([k,n])=>{
    let c='';
    if(k==='demand') c=counts.demands;
    if(k==='abnormal') c=counts.abnormalOpen;
    if(k==='issue') c=counts.issueRepeat;
    return `<button class="${state.page===k || (k==='demand'&&state.page==='detail') ? 'on':''}" data-go="${k}">${n}${c!==''?`<span class="cnt">${c}</span>`:''}</button>`;
  }).join('');
}
function setTitle(t){$('pageTitle').textContent=t}

function fitListTable(){
  const panel = document.querySelector('.list-panel');
  if(!panel) return;
  const card = panel.querySelector('.card');
  const op = panel.querySelector('th.col-op');
  if(op) panel.style.setProperty('--op-width', Math.ceil(op.getBoundingClientRect().width) + 'px');
  const fits = !card || card.scrollWidth <= card.clientWidth + 1;
  panel.classList.toggle('table-fits', fits);
}
async function render(){
  if(!currentUser) return;
  if(state.page==='demand' || state.page==='abnormal' || state.page==='issue'){
    await loadCounts();
    await loadList();
  }
  renderNav();
  if(state.page==='demand') renderDemandList();
  else if(state.page==='detail'){
    try{
      const data = await api('/api/demands/'+encodeURIComponent(state.detailId));
      detailDemand = data.demand;
      renderDetail();
    }catch(e){
      toast(e.message || '需求单不存在');
      state.page = 'demand';
      state.detailId = null;
      await render();
    }
  }
  else if(state.page==='abnormal') renderAbnormal();
  else if(state.page==='issue') renderIssue();
  else if(state.page==='stat') await renderStat();
  fitListTable();
}

function renderDemandList(){
  setTitle('需求登记');
  const rows=demands;
  const typeCounts = listPage.typeCounts || {};
  $('view').innerHTML = `
    <div class="list-panel demand-list">
    <div class="filter-bar">
      <div class="filter-block"><span class="fl">业务类型</span>
        <div class="tabs">
          ${['全部',...TYPES].map(t=>`<button class="${state.typeFilter===t?'on':''}" data-type="${t}">${t}<span class="chip-n">${typeCounts[t]??0}</span></button>`).join('')}
        </div>
      </div>
      <div class="filter-block"><span class="fl">登记范围</span>${mineBar()}</div>
      <div class="filter-block"><span class="fl">关键词</span>
        <div style="display:flex;gap:8px">
          <input id="kw" placeholder="单号 / 商品 / 需求单位 / 获取人" value="${esc(state.kw)}" style="width:260px">
          <button class="btn" id="btnSearch">查询</button>
        </div>
      </div>
      <div class="list-actions"><button class="btn primary" id="btnNew">登记需求</button></div>
    </div>
    <div class="list-meta"><span>共 <b>${listPage.total}</b> 条需求</span><span>一条需求一张单，报价按供应商一行</span></div>
    <div class="card">
      <table>
        <thead><tr>
          <th>需求单号</th><th>登记时间</th><th>业务类型</th><th>专区</th><th>商品或清单</th><th>需求单位</th><th>获取人</th><th>登记人</th><th>报价家数</th><th class="col-status">进度</th><th class="col-op">操作</th>
        </tr></thead>
        <tbody>
          ${rows.map(d=>`<tr>
            <td>${esc(d.id)}</td>
            <td>${esc(d.time)}</td>
            <td>${tagType(d.type)}</td>
            <td>${esc(d.zone)}</td>
            <td>${esc(d.goods)}</td>
            <td>${esc(d.unit)}</td>
            <td>${esc(d.getter)}</td>
            <td>${esc(d.owner || d.getter)}</td>
            <td>${d.type==='本地供应商增品' ? '—' : d.quotes.length}</td>
            <td class="col-status">${tagStatus(d.status)}</td>
            <td class="col-op"><button class="btn link" data-open="${d.id}">打开</button> <button class="btn link" data-del="${d.id}">删除</button></td>
          </tr>`).join('') || `<tr><td colspan="11" class="empty">没有符合条件的需求</td></tr>`}
        </tbody>
      </table>
    </div>
    ${pagerHtml('条需求')}
    </div>
    <p class="muted small" style="margin-top:10px">一条需求一张单。多家供应商报价记在同一张单的报价明细里，一家一行。</p>
  `;
}

function quoteTable(d){
  if(d.type==='本地供应商增品'){
    const L=d.local||{};
    return `<div class="kv">
      <div><label>供应商</label>${esc(L.sup||'—')}</div>
      <div><label>企业类型</label>${esc(L.etype||'—')}</div>
      <div><label>品牌规格</label>${esc(L.brand||'—')}</div>
      <div><label>市场报价</label>${esc(L.market||'—')}</div>
      <div><label>销售定价</label>${esc(L.sale||'—')}</div>
      <div><label>核比价格</label>${esc(L.check||'—')}</div>
      <div><label>是否下单</label>${esc(L.ordered||'—')}</div>
    </div>
    <div style="margin-top:10px"><button class="btn" id="btnLocal">登记本地供应商信息</button></div>`;
  }
  const same = d.type==='同参议价';
  return `<table>
    <thead><tr>
      <th>供应商</th><th>是否有货</th><th>含税报价</th>
      ${same?'<th>调价前报价</th><th>调价后报价</th>':''}
      <th>报价有效期</th><th>交期</th><th>是否选定</th><th>是否推品</th><th>操作</th>
    </tr></thead>
    <tbody>
      ${d.quotes.map(q=>`<tr>
        <td>${esc(q.sup)}</td>
        <td>${q.stock==='无货'?'<span class="tag red">无货</span>':'<span class="tag green">有货</span>'}</td>
        <td>${esc(q.price||'—')}</td>
        ${same?`<td>${esc(q.before||'—')}</td><td>${esc(q.after||'—')}</td>`:''}
        <td>${esc(q.valid||'—')}</td>
        <td>${esc(q.lead||'—')}</td>
        <td>${q.chosen?'<span class="tag green">是</span>':'否'}</td>
        <td>${q.push?'是':'否'}</td>
        <td>${q.stock==='有货'?`<button class="btn link" data-choose="${q.id}">${q.chosen?'取消选定':'选定'}</button>`:''}</td>
      </tr>`).join('') || `<tr><td colspan="${same?10:8}" class="empty">还没有报价</td></tr>`}
    </tbody>
  </table>
  <div style="margin-top:10px"><button class="btn" id="btnAddQuote">登记一家报价</button></div>`;
}

function renderDetail(){
  const d=detailDemand;
  if(!d){state.page='demand'; render(); return;}
  setTitle('需求单 '+d.id);
  const same=d.type==='同参议价';
  $('view').innerHTML = `
    <div class="detail-head">
      <div>
        <button class="btn link" id="backList">返回需求登记</button>
        <h2 style="margin-top:8px">${esc(d.goods)} ${tagType(d.type)} ${tagStatus(d.status)}</h2>
        <div class="muted">${esc(d.id)} · 登记于 ${esc(d.time)} · 获取人 ${esc(d.getter)} · 登记人 ${esc(d.owner || d.getter)} · 最近处理人 ${esc(d.lastBy || d.owner || d.getter)}</div>
      </div>
      <div style="display:flex;gap:8px">
        <button class="btn" id="btnEdit">编辑主单</button>
        <button class="btn" id="btnDelete">删除</button>
        <button class="btn primary" id="btnOrder">登记下单结果</button>
      </div>
    </div>
    <div class="section"><h3>需求主单</h3><div class="bd"><div class="kv">
      <div><label>业务类型</label>${esc(d.type)}</div>
      <div><label>专区</label>${esc(d.zone)}</div>
      <div><label>品类</label>${esc(d.category||'—')}</div>
      <div><label>需求单位或地址</label>${esc(d.unit)}</div>
      <div><label>获取人</label>${esc(d.getter)}</div>
      <div><label>需求真实度</label>${esc(d.real)}</div>
      <div><label>客户预算</label>${esc(d.budget)}</div>
      <div><label>数量</label>${esc(d.qty)}</div>
      <div><label>交期</label>${esc(d.due)}</div>
      <div><label>紧急度</label>${esc(d.urgency)}</div>
      ${same?`<div><label>原供应商</label>${esc(d.origin||'—')}</div>
      <div><label>调价前报价</label>${esc(d.before||'—')}</div>
      <div><label>调价后报价</label>${esc(d.after||'—')}</div>
      <div><label>降幅</label>${drop(d.before,d.after)}</div>`:''}
    </div></div></div>
    ${d.type==='增参清单'?`<div class="section"><h3>清单附件</h3><div class="bd">
      <div class="attach-box">
        <input id="detailFilesInput" type="file" multiple hidden>
        <button class="btn" type="button" id="btnPickDetailFile">继续上传</button>
        <span class="muted small" style="margin-left:8px">登录后的运营人员均可下载，不限上传人和浏览器</span>
        <div id="detailFiles">${attachItems(d.attachments||[], [], true, d.id)}</div>
      </div>
    </div></div>`:''}
    <div class="section"><h3>${d.type==='本地供应商增品'?'本地供应商信息':'供应商报价（一家一行）'}</h3><div class="bd">${quoteTable(d)}</div></div>
    <div class="section"><h3>结果</h3><div class="bd"><div class="kv">
      <div style="grid-column:1/-1"><label>询品反馈单</label>${esc(d.feedback||'尚未填写')}</div>
      <div><label>选定供应商</label>${esc(d.selected||'—')}</div>
      <div><label>实际成交价</label>${esc(d.deal||'—')}</div>
      <div><label>下单时间</label>${esc(d.orderTime||'—')}</div>
    </div>
    <div style="margin-top:10px"><button class="btn" id="btnFeedback">填写询品反馈单</button></div>
    </div></div>
    <div class="section"><h3>增品上架</h3><div class="bd">
      <div class="steps">
        ${LIST_STEPS.map((s,i)=>`<div class="step ${d.list[i]?'done':''}"><div class="n">第${i+1}步</div><div class="t">${s}</div><div style="margin-top:6px"><button class="btn link" data-step="${i}">${d.list[i]?'已完成':'标记完成'}</button></div></div>`).join('')}
      </div>
      <div style="margin-top:12px">
        <label class="muted small">各专区链接</label>
        <div style="display:flex;gap:8px;margin-top:6px">
          <input id="linksInput" value="${esc(d.links||'')}" placeholder="回传各专区链接" style="flex:1">
          <button class="btn" id="btnLinks">保存链接</button>
        </div>
      </div>
    </div></div>
    <div class="section"><h3>操作记录</h3><div class="bd">${logList(d)}</div></div>
  `;
}

function renderAbnormal(){
  setTitle('异常订单闭环');
  const rows = abnormals;
  $('view').innerHTML = `
    <div class="list-panel abnormal-list">
    <div class="filter-bar">
      <div class="filter-block"><span class="fl">登记范围</span>${mineBar()}</div>
      <div class="list-actions"><button class="btn primary" id="btnNewAb">登记异常订单</button></div>
    </div>
    <div class="list-meta"><span>共 <b>${listPage.total}</b> 条异常订单</span><span>状态和处理入口在右侧</span></div>
    <div class="card"><table>
      <thead><tr><th>订单编号</th><th>下单日期</th><th>专区</th><th>采购单位</th><th>供应商</th><th>客诉分类</th><th>登记人</th><th>处理人</th><th class="col-status">处理状态</th><th>是否升级</th><th>完结日期</th><th class="col-op">操作</th></tr></thead>
      <tbody>
        ${rows.map(a=>`<tr>
          <td>${esc(a.id)}</td><td>${esc(a.date)}</td><td>${esc(a.zone)}</td><td>${esc(a.buyer)}</td><td>${esc(a.sup)}</td><td>${esc(a.cat)}</td>
          <td>${esc(a.owner||'—')}</td><td>${esc(a.lastBy||a.owner||'—')}</td>
          <td class="col-status">${tagStatus(a.status)}</td><td>${a.up==='是'?'<span class="tag red">是</span>':'否'}</td><td>${esc(a.done||'—')}</td>
          <td class="col-op"><button class="btn link" data-ab="${a.id}">处理</button></td>
        </tr>`).join('') || `<tr><td colspan="12" class="empty">没有符合条件的异常订单</td></tr>`}
      </tbody>
    </table></div>
    ${pagerHtml('条异常订单')}
    </div>`;
}

function renderIssue(){
  setTitle('电商问题点整改');
  const rows = issues;
  $('view').innerHTML = `
    <div class="list-panel issue-list">
    <div class="filter-bar">
      <div class="filter-block"><span class="fl">登记范围</span>${mineBar()}</div>
      <div class="list-actions"><button class="btn primary" id="btnNewIs">登记问题点</button></div>
    </div>
    <div class="list-meta"><span>共 <b>${listPage.total}</b> 条问题点</span><span>重复出现和状态分开标出</span></div>
    <div class="card"><table class="issue-table">
      <thead><tr><th>编号</th><th>供应商</th><th>关联订单</th><th>问题详情</th><th>处理方案</th><th>解决时效及承诺</th><th>登记人</th><th>处理人</th><th>是否重复出现</th><th class="col-status">状态</th><th class="col-op">操作</th></tr></thead>
      <tbody>
        ${rows.map(a=>`<tr>
          <td>${esc(a.id)}</td><td>${esc(a.sup)}</td><td>${esc(a.order||'—')}</td><td>${esc(a.detail)}</td><td>${esc(a.plan)}</td><td>${esc(a.sla)}</td>
          <td>${esc(a.owner||'—')}</td><td>${esc(a.lastBy||a.owner||'—')}</td>
          <td>${a.repeat==='是'?'<span class="tag red">重复出现</span>':'否'}</td><td class="col-status">${tagStatus(a.status)}</td>
          <td class="col-op"><button class="btn link" data-is="${a.id}">处理</button></td>
        </tr>`).join('') || `<tr><td colspan="11" class="empty">没有符合条件的问题点</td></tr>`}
      </tbody>
    </table></div>
    ${pagerHtml('条问题点')}
    </div>`;
}

function barBlock(title, pairs){
  const rows = [...pairs].sort((a,b)=>b[1]-a[1]);
  const max=Math.max(...rows.map(p=>p[1]),1);
  const total=rows.reduce((sum,p)=>sum+p[1],0);
  return `<div class="panel"><div class="panel-head"><h3>${title}</h3><span class="note">${rows.length} 项</span></div><div class="bars">
    ${rows.map(([n,v],i)=>`<div class="bar-row">
      <span class="bar-rank ${i<3?'lead':''}">${i+1}</span>
      <span class="bar-name" title="${esc(n)}">${esc(n)}</span>
      <span class="track"><i style="width:${Math.round(v/max*100)}%"></i></span>
      <span class="bar-value">${v}</span>
      <span class="bar-share">${total?Math.round(v/total*100):0}%</span>
    </div>`).join('') || '<div class="muted">暂无数据</div>'}
  </div></div>`;
}
function metricCard(label, value, hint, tone){
  return `<div class="metric ${tone}"><div class="k">${label}</div><div class="v">${value}</div><div class="s">${hint}</div></div>`;
}

async function renderStat(){
  setTitle('统计分析');
  const data = await api('/api/stats');
  const inquiry = data.inquiry;
  const after = data.after;
  const inquiryHtml = `
    <div class="metrics">
      ${metricCard('需求单', inquiry.demandCount, '一条需求一张单', 'blue')}
      ${metricCard('供应商报价', inquiry.quoteCount, '报价明细行数', 'teal')}
      ${metricCard('已选定 / 已下单', `${inquiry.selected} / ${inquiry.ordered}`, '选定和下单转化', 'gold')}
      ${metricCard('同参议价平均降幅', esc(inquiry.avgDrop), '按调价前、调价后计算', 'green')}
    </div>
    <div class="two">
      ${barBlock('按专区', inquiry.byZone)}
      ${barBlock('按获取人', inquiry.byGetter)}
    </div>
    ${barBlock('按供应商（报价次数）', inquiry.bySup)}
    <div class="panel"><div class="panel-head"><h3>响应时长</h3><span class="note">登记到首家报价</span></div>
      <div class="table-wrap"><table><thead><tr><th>需求单号</th><th>登记时间</th><th>首家报价</th><th>响应时长</th></tr></thead>
      <tbody>
        ${inquiry.response.map(r=>`<tr><td>${esc(r.id)}</td><td>${esc(r.time)}</td><td>${esc(r.first)}</td><td>${esc(r.duration)}</td></tr>`).join('') || '<tr><td colspan="4" class="empty">暂无需求</td></tr>'}
      </tbody></table></div>
    </div>`;
  const afterHtml = `
    <div class="metrics">
      ${metricCard('异常订单', after.abnormalCount, '已登记', 'blue')}
      ${metricCard('未闭环', after.openAb, '含处理中和已升级', 'gold')}
      ${metricCard('已升级', after.upAb, '难以解决', 'red')}
      ${metricCard('重复出现的问题点', after.repeat, `电商问题点 ${after.issueCount} 条`, 'teal')}
    </div>
    <div class="two">
      ${barBlock('客诉分类', after.cats)}
      ${barBlock('各电商问题点', after.issues)}
    </div>
    <div class="panel"><div class="panel-head"><h3>处理时长</h3><span class="note">下单到完结</span></div>
      <div class="table-wrap"><table><thead><tr><th>订单编号</th><th>下单日期</th><th>完结日期</th><th>处理时长</th><th>状态</th></tr></thead>
      <tbody>
        ${after.handle.map(a=>`<tr><td>${esc(a.id)}</td><td>${esc(a.date)}</td><td>${esc(a.done)}</td><td>${esc(a.duration)}</td><td>${tagStatus(a.status)}</td></tr>`).join('') || '<tr><td colspan="5" class="empty">暂无异常订单</td></tr>'}
      </tbody></table></div>
    </div>`;
  $('view').innerHTML = `
    <div class="stat-page">
    <div class="tabs">
      <button class="${state.statTab==='询价增品'?'on':''}" data-stat="询价增品">询价增品</button>
      <button class="${state.statTab==='售后'?'on':''}" data-stat="售后">异常订单与问题点</button>
    </div>
    ${state.statTab==='询价增品'?inquiryHtml:afterHtml}
    </div>
  `;
}

function openMask(html){$('dialog').classList.remove('narrow'); $('dialog').innerHTML=html; $('mask').classList.add('show')}
function closeMask(){$('mask').classList.remove('show'); $('dialog').classList.remove('narrow')}

function confirmDeleteDemand(id){
  openMask(`<h3>删除需求单</h3>
  <div class="bd"><p class="confirm-text">确定删除需求单 <b>${esc(id)}</b> 吗？该需求单的报价和清单附件也会一并删除。</p></div>
  <div class="ft"><button class="btn" data-close>取消</button><button class="btn danger" id="confirmDelete" data-id="${esc(id)}">删除</button></div>`);
  $('dialog').classList.add('narrow');
}

function demandForm(d){
  d=d||{type:'增参单个',zone:'',urgency:'普通',real:'真实需求'};
  const saved = d.id ? (d.attachments||[]) : [];
  return `<h3>${d.id?'编辑需求主单':'登记需求'}</h3>
  <div class="bd">
    <div class="form-sec"><h4>业务信息</h4><div class="form">
      <div><label>业务类型</label><select id="f_type">${TYPES.map(t=>`<option ${d.type===t?'selected':''}>${t}</option>`).join('')}</select></div>
      <div><label>专区</label>${zoneField('f_zone', d.zone||'')}</div>
      <div><label>品类</label><input id="f_cat" value="${esc(d.category||'')}"></div>
    </div></div>
    <div class="form-sec"><h4>需求内容</h4><div class="form">
      <div class="full"><label>商品或清单</label><input id="f_goods" value="${esc(d.goods||'')}"></div>
      <div><label>数量</label><input id="f_qty" inputmode="decimal" value="${esc(d.qty||'')}"></div>
      ${amountField('f_budget', d.budget, '客户预算')}
      ${dateField('f_due', d.due, '交期')}
      <div class="full"><label>需求单位或地址</label><input id="f_unit" value="${esc(d.unit||'')}"></div>
    </div></div>
    <div class="form-sec"><h4>登记信息</h4><div class="form">
      <div><label>获取人</label><input id="f_getter" value="${esc(d.getter || me())}" readonly></div>
      <div><label>需求真实度</label><select id="f_real"><option ${d.real==='真实需求'?'selected':''}>真实需求</option><option ${d.real==='一般需求'?'selected':''}>一般需求</option></select></div>
      <div><label>紧急度</label><select id="f_urg"><option ${d.urgency==='普通'?'selected':''}>普通</option><option ${d.urgency==='紧急'?'selected':''}>紧急</option></select></div>
    </div></div>
    <div class="form-sec"><h4>同参议价</h4><div class="form">
      <div><label>原供应商（同参议价）</label><input id="f_origin" value="${esc(d.origin||'')}"></div>
      ${amountField('f_before', d.before, '调价前报价')}
      ${amountField('f_after', d.after, '调价后报价')}
    </div></div>
    <div class="form-sec" id="attachField" style="${d.type==='增参清单'?'':'display:none'}"><h4>清单附件</h4>
      <div class="attach-box">
        <input id="f_files" type="file" multiple hidden>
        <button class="btn" type="button" id="btnPickFile">选择文件</button>
        <span class="muted small" style="margin-left:8px">可上传多个清单附件，保存后写入服务器</span>
        <div id="draftFiles">${attachItems(saved, draftFiles, true, d.id||'')}</div>
      </div>
    </div>
  </div>
  <div class="ft"><button class="btn" data-close>取消</button><button class="btn primary" id="saveDemand" data-id="${esc(d.id||'')}">保存</button></div>`;
}

function quoteForm(){
  return `<h3>登记一家报价</h3><div class="bd">
    <div class="form-sec"><h4>供应商与供货</h4><div class="form">
      <div><label>供应商</label><input id="q_sup"></div>
      <div><label>是否有货</label><select id="q_stock"><option>有货</option><option>无货</option></select></div>
      <div><label>是否推品</label><select id="q_push"><option>否</option><option>是</option></select></div>
    </div></div>
    <div class="form-sec"><h4>报价信息</h4><div class="form">
      ${amountField('q_price', '', '含税报价')}
      ${dateField('q_valid', '', '报价有效期')}
      <div><label>交期</label><input id="q_lead" placeholder="3天"></div>
    </div></div>
    <div class="form-sec"><h4>同参调价</h4><div class="form">
      ${amountField('q_before', '', '调价前报价（同参）')}
      ${amountField('q_after', '', '调价后报价（同参）')}
    </div></div>
  </div>
  <div class="ft"><button class="btn" data-close>取消</button><button class="btn primary" id="saveQuote">保存</button></div>`;
}

function localForm(d){
  const L = d.local || {};
  return `<h3>登记本地供应商信息</h3><div class="bd">
    <div class="form-sec"><h4>供应商与商品</h4><div class="form">
      <div><label>供应商</label><input id="l_sup" value="${esc(L.sup||'')}"></div>
      <div><label>企业类型</label><input id="l_etype" value="${esc(L.etype||'本地供应商')}"></div>
      <div><label>品牌规格</label><input id="l_brand" value="${esc(L.brand||'')}"></div>
    </div></div>
    <div class="form-sec"><h4>报价与下单</h4><div class="form">
      ${amountField('l_market', L.market, '市场报价')}
      ${amountField('l_sale', L.sale, '销售定价')}
      ${amountField('l_check', L.check, '核比价格')}
      <div><label>是否下单</label><select id="l_ordered"><option ${L.ordered!=='是'?'selected':''}>否</option><option ${L.ordered==='是'?'selected':''}>是</option></select></div>
    </div></div>
  </div>
  <div class="ft"><button class="btn" data-close>取消</button><button class="btn primary" id="saveLocal">保存</button></div>`;
}

function collectDemand(){
  return {
    type:$('f_type').value, zone:$('f_zone').value, category:$('f_cat').value, goods:$('f_goods').value,
    qty:$('f_qty').value, budget:$('f_budget').value, due:readDateField('f_due'), unit:$('f_unit').value,
    real:$('f_real').value, urgency:$('f_urg').value,
    origin:$('f_origin').value, before:$('f_before').value, after:$('f_after').value
  };
}

async function uploadFiles(demandId, files){
  if(!files.length) return;
  const fd = new FormData();
  files.forEach(f => fd.append('files', f.file || f, f.name));
  await api('/api/demands/'+encodeURIComponent(demandId)+'/attachments', {method:'POST', body: fd});
}

async function downloadAttach(demandId, attId, name){
  const res = await fetch(appUrl('/api/demands/'+encodeURIComponent(demandId)+'/attachments/'+attId), {credentials:'same-origin'});
  if(!res.ok){ toast('下载失败'); return; }
  const blob = await res.blob();
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name || '清单附件';
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(a.href);
}

function renderDraftFiles(){
  const box = $('draftFiles');
  if(!box) return;
  const d = pendingDemandId ? (detailDemand && detailDemand.id===pendingDemandId ? detailDemand : demands.find(x=>x.id===pendingDemandId)) : null;
  const saved = d ? (d.attachments||[]) : [];
  box.innerHTML = attachItems(saved, draftFiles, true, pendingDemandId);
}
function syncAttachBox(){
  const box = $('attachField');
  const type = $('f_type');
  if(!box || !type) return;
  box.style.display = type.value==='增参清单' ? '' : 'none';
}

document.addEventListener('click', async e=>{
  const t=e.target.closest('button');
  if(e.target.id==='mask'){closeMask();return}
  if(!t) return;
  try{
    if(t.dataset.zoneOption){
      const input = $(t.dataset.zoneOption);
      if(input) input.value = t.dataset.zoneName || '';
      const menu = document.querySelector(`[data-zone-menu="${t.dataset.zoneOption}"]`);
      if(menu) menu.classList.add('hidden');
      return;
    }
    if(t.id==='btnPickFile'){ $('f_files').click(); return }
    if(t.id==='btnPickDetailFile'){ $('detailFilesInput').click(); return }
    if(t.id==='btnLogin'){ await tryLogin(); return }
    if(t.id==='btnLogout'){ await api('/api/logout', {method:'POST', body:{}}); showLogin(); return }
    if(t.dataset.dlId){
      const demandId = t.dataset.demand || state.detailId;
      const d = (detailDemand && detailDemand.id===demandId) ? detailDemand : demands.find(x=>x.id===demandId);
      const file = d && (d.attachments||[]).find(x=>String(x.id)===String(t.dataset.dlId));
      if(file) await downloadAttach(demandId, file.id, file.name);
      return;
    }
    if(t.dataset.rmDraft!=null){
      draftFiles.splice(+t.dataset.rmDraft, 1);
      renderDraftFiles();
      return;
    }
    if(t.dataset.rmSaved){
      const demandId = pendingDemandId || state.detailId;
      await api('/api/demands/'+encodeURIComponent(demandId)+'/attachments/'+t.dataset.rmSaved, {method:'DELETE'});
      await refresh();
      renderDraftFiles();
      return;
    }
    if(!currentUser) return;
    if(t.dataset.go){state.page=t.dataset.go; state.detailId=null; state.pageNo=1; render(); return}
    if(t.dataset.type){state.typeFilter=t.dataset.type; state.pageNo=1; render(); return}
    if(t.dataset.mine){state.mineOnly = t.dataset.mine==='mine'; state.pageNo=1; render(); return}
    if(t.dataset.page==='prev' && state.pageNo>1){state.pageNo -= 1; render(); return}
    if(t.dataset.page==='next' && state.pageNo<listPage.pages){state.pageNo += 1; render(); return}
    if(t.id==='btnJump'){
      const n = Number(($('pageJump')||{}).value);
      if(!Number.isInteger(n) || n<1){ toast('请输入页码'); return; }
      state.pageNo = n;
      render();
      return;
    }
    if(t.id==='btnSearch'){state.kw=$('kw').value.trim(); state.pageNo=1; render(); return}
    if(t.id==='btnNew'){draftFiles=[]; pendingDemandId=''; openMask(demandForm()); syncAttachBox(); return}
    if(t.dataset.open){state.detailId=t.dataset.open; state.page='detail'; render(); return}
    if(t.dataset.del){confirmDeleteDemand(t.dataset.del); return}
    if(t.id==='btnDelete'){confirmDeleteDemand(state.detailId); return}
    if(t.id==='confirmDelete'){
      const id = t.dataset.id;
      const data = await api('/api/demands/'+encodeURIComponent(id), {method:'DELETE'});
      closeMask();
      state.page = 'demand';
      state.detailId = null;
      await refresh();
      toast(data.warning || '需求单已删除');
      return;
    }
    if(t.id==='backList'){state.page='demand'; render(); return}
    if(t.hasAttribute('data-close')){closeMask(); return}
    if(t.id==='saveDemand'){
      const id=t.dataset.id;
      const data=collectDemand();
      if(!isNumberText(data.qty) || !isNumberText(data.budget) || !isNumberText(data.before) || !isNumberText(data.after)){
        toast('数量和金额只能填写数字');
        return;
      }
      if(data.zone && !zones.includes(data.zone)){
        const current = id ? ((detailDemand && detailDemand.id===id ? detailDemand.zone : '') || '') : '';
        if(data.zone !== current){ toast('专区请从清单中选择'); return; }
      }
      if(id){
        await api('/api/demands/'+encodeURIComponent(id), {method:'PUT', body:data});
        if(data.type==='增参清单' && draftFiles.length){
          await uploadFiles(id, draftFiles);
        }
        toast('主单已保存');
      }else{
        const created = await api('/api/demands', {method:'POST', body:data});
        if(data.type==='增参清单' && draftFiles.length){
          await uploadFiles(created.demand.id, draftFiles);
        }
        toast('需求已登记，记在'+me()+'名下');
      }
      draftFiles = [];
      pendingDemandId = '';
      closeMask();
      await refresh();
      return;
    }
    if(t.id==='btnEdit'){
      const d=detailDemand;
      draftFiles=[]; pendingDemandId=d.id;
      openMask(demandForm(d)); syncAttachBox(); return;
    }
    if(t.id==='btnAddQuote'){openMask(quoteForm()); return}
    if(t.id==='saveQuote'){
      if(!isNumberText($('q_price').value) || !isNumberText($('q_before').value) || !isNumberText($('q_after').value)){
        toast('数量和金额只能填写数字');
        return;
      }
      await api('/api/demands/'+encodeURIComponent(state.detailId)+'/quotes', {method:'POST', body:{
        sup:$('q_sup').value, stock:$('q_stock').value, price:$('q_price').value, valid:readDateField('q_valid'),
        lead:$('q_lead').value, push:$('q_push').value, before:$('q_before').value, after:$('q_after').value
      }});
      closeMask(); toast('报价已登记'); await refresh(); return;
    }
    if(t.dataset.choose!=null){
      await api('/api/demands/'+encodeURIComponent(state.detailId)+'/choose', {method:'POST', body:{quoteId:Number(t.dataset.choose)}});
      await refresh(); return;
    }
    if(t.id==='btnFeedback'){
      const d=detailDemand;
      openMask(`<h3>询品反馈单</h3><div class="bd"><div class="form-sec"><h4>反馈内容</h4><textarea id="fb" rows="5" style="width:100%">${esc(d.feedback||'')}</textarea></div></div><div class="ft"><button class="btn" data-close>取消</button><button class="btn primary" id="saveFb">保存</button></div>`);
      return;
    }
    if(t.id==='saveFb'){
      await api('/api/demands/'+encodeURIComponent(state.detailId)+'/feedback', {method:'POST', body:{feedback:$('fb').value}});
      closeMask(); toast('反馈单已保存'); await refresh(); return;
    }
    if(t.id==='btnOrder'){
      const d=detailDemand;
      openMask(`<h3>登记下单结果</h3><div class="bd"><div class="form-sec"><h4>下单结果</h4><div class="form">
        <div><label>下单供应商</label><input id="o_sup" value="${esc(d.selected||'')}"></div>
        ${amountField('o_deal', d.deal, '实际成交价')}
        ${dateField('o_time', d.orderTime||nowLocal(), '下单时间')}
      </div></div></div><div class="ft"><button class="btn" data-close>取消</button><button class="btn primary" id="saveOrder">保存</button></div>`);
      return;
    }
    if(t.id==='saveOrder'){
      if(!isNumberText($('o_deal').value)){
        toast('数量和金额只能填写数字');
        return;
      }
      await api('/api/demands/'+encodeURIComponent(state.detailId)+'/order', {method:'POST', body:{
        selected:$('o_sup').value, deal:$('o_deal').value, orderTime:readDateField('o_time')
      }});
      closeMask(); toast('下单结果已登记'); await refresh(); return;
    }
    if(t.dataset.step!=null){
      await api('/api/demands/'+encodeURIComponent(state.detailId)+'/step', {method:'POST', body:{index:Number(t.dataset.step)}});
      await refresh(); return;
    }
    if(t.id==='btnLinks'){
      await api('/api/demands/'+encodeURIComponent(state.detailId)+'/links', {method:'POST', body:{links:$('linksInput').value}});
      toast('专区链接已保存'); await refresh(); return;
    }
    if(t.id==='btnLocal'){
      const d=detailDemand;
      openMask(localForm(d)); return;
    }
    if(t.id==='saveLocal'){
      if(!isNumberText($('l_market').value) || !isNumberText($('l_sale').value) || !isNumberText($('l_check').value)){
        toast('数量和金额只能填写数字');
        return;
      }
      await api('/api/demands/'+encodeURIComponent(state.detailId)+'/local', {method:'POST', body:{
        sup:$('l_sup').value, etype:$('l_etype').value, brand:$('l_brand').value,
        market:$('l_market').value, sale:$('l_sale').value, check:$('l_check').value, ordered:$('l_ordered').value
      }});
      closeMask(); toast('本地供应商信息已保存'); await refresh(); return;
    }
    if(t.dataset.stat){state.statTab=t.dataset.stat; render(); return}
    if(t.id==='btnNewAb'){
      openMask(`<h3>登记异常订单</h3><div class="bd">
        <div class="form-sec"><h4>订单信息</h4><div class="form">
        <div><label>订单编号</label><input id="a_id" placeholder="留空则自动编号"></div>
        ${dateField('a_date', nowLocal(), '下单日期')}
        <div><label>专区</label>${zoneField('a_zone', '')}</div>
        <div><label>采购单位</label><input id="a_buyer"></div>
        <div><label>供应商</label><input id="a_sup"></div>
        <div><label>联系人</label><input id="a_contact"></div>
        </div></div>
        <div class="form-sec"><h4>问题与处理</h4><div class="form">
        <div><label>客诉分类</label><input id="a_cat"></div>
        <div class="full"><label>问题详情</label><input id="a_detail"></div>
        <div class="full"><label>处理方案</label><input id="a_plan"></div>
        </div></div>
      </div><div class="ft"><button class="btn" data-close>取消</button><button class="btn primary" id="saveAb">保存</button></div>`);
      return;
    }
    if(t.id==='saveAb'){
      if($('a_zone').value && !zones.includes($('a_zone').value)){
        toast('专区请从清单中选择');
        return;
      }
      await api('/api/abnormals', {method:'POST', body:{
        id:$('a_id').value, date:readDateField('a_date'), zone:$('a_zone').value, buyer:$('a_buyer').value,
        sup:$('a_sup').value, cat:$('a_cat').value, detail:$('a_detail').value, contact:$('a_contact').value, plan:$('a_plan').value
      }});
      closeMask(); toast('异常订单已登记，记在'+me()+'名下'); await refresh(); return;
    }
    if(t.dataset.ab){
      const a=abnormals.find(x=>x.id===t.dataset.ab);
      openMask(`<h3>处理异常订单 ${esc(a.id)}</h3><div class="bd">
        <div class="kv" style="margin-bottom:12px">
          <div><label>采购单位</label>${esc(a.buyer)}</div>
          <div><label>供应商</label>${esc(a.sup)}</div>
          <div><label>客诉分类</label>${esc(a.cat)}</div>
          <div><label>联系人</label>${esc(a.contact)}</div>
          <div style="grid-column:1/-1"><label>问题详情</label>${esc(a.detail)}</div>
        </div>
        <div class="form-sec"><h4>处理结果</h4><div class="form">
          <div class="full"><label>处理方案</label><input id="ab_plan" value="${esc(a.plan)}"></div>
          <div><label>处理状态</label><select id="ab_status"><option ${a.status==='处理中'?'selected':''}>处理中</option><option ${a.status==='已升级'?'selected':''}>已升级</option><option ${a.status==='已闭环'?'selected':''}>已闭环</option></select></div>
          <div><label>是否升级</label><select id="ab_up"><option ${a.up==='否'?'selected':''}>否</option><option ${a.up==='是'?'selected':''}>是</option></select></div>
          ${dateField('ab_done', a.done, '完结日期')}
        </div></div>
        <div class="form-sec"><h4>操作记录</h4>${logList(a)}</div>
        </div>
        <div class="ft"><button class="btn" data-close>取消</button><button class="btn primary" id="saveAbEdit" data-id="${esc(a.id)}">保存</button></div>`);
      return;
    }
    if(t.id==='saveAbEdit'){
      await api('/api/abnormals/'+encodeURIComponent(t.dataset.id), {method:'PUT', body:{
        plan:$('ab_plan').value, status:$('ab_status').value, up:$('ab_up').value, done:readDateField('ab_done')
      }});
      closeMask(); toast('异常订单已更新，处理人 '+me()); await refresh(); return;
    }
    if(t.id==='btnNewIs'){
      openMask(`<h3>登记电商问题点</h3><div class="bd">
        <div class="form-sec"><h4>问题对象</h4><div class="form">
        <div><label>供应商</label><input id="i_sup"></div>
        <div><label>关联订单</label><input id="i_order"></div>
        <div><label>是否重复出现</label><select id="i_rep"><option>否</option><option>是</option></select></div>
        </div></div>
        <div class="form-sec"><h4>问题与整改</h4><div class="form">
        <div class="full"><label>问题详情</label><input id="i_detail"></div>
        <div class="full"><label>处理方案</label><input id="i_plan"></div>
        <div class="full"><label>解决时效及承诺</label><input id="i_sla"></div>
        </div></div>
      </div><div class="ft"><button class="btn" data-close>取消</button><button class="btn primary" id="saveIs">保存</button></div>`);
      return;
    }
    if(t.id==='saveIs'){
      await api('/api/issues', {method:'POST', body:{
        sup:$('i_sup').value, order:$('i_order').value, detail:$('i_detail').value,
        plan:$('i_plan').value, sla:$('i_sla').value, repeat:$('i_rep').value
      }});
      closeMask(); toast('问题点已登记，记在'+me()+'名下'); await refresh(); return;
    }
    if(t.dataset.is){
      const a=issues.find(x=>x.id===t.dataset.is);
      openMask(`<h3>处理问题点 ${esc(a.id)}</h3><div class="bd">
        <div class="form-sec"><h4>问题对象</h4><div class="form">
        <div><label>供应商</label><input value="${esc(a.sup)}" disabled></div>
        <div><label>是否重复出现</label><select id="is_rep"><option ${a.repeat==='否'?'selected':''}>否</option><option ${a.repeat==='是'?'selected':''}>是</option></select></div>
        <div><label>状态</label><select id="is_status"><option ${a.status==='整改中'?'selected':''}>整改中</option><option ${a.status==='已完成'?'selected':''}>已完成</option></select></div>
        </div></div>
        <div class="form-sec"><h4>问题与整改</h4><div class="form">
        <div class="full"><label>问题详情</label><input id="is_detail" value="${esc(a.detail)}"></div>
        <div class="full"><label>处理方案</label><input id="is_plan" value="${esc(a.plan)}"></div>
        <div class="full"><label>解决时效及承诺</label><input id="is_sla" value="${esc(a.sla)}"></div>
        </div></div>
        <div class="form-sec"><h4>操作记录</h4>${logList(a)}</div>
      </div><div class="ft"><button class="btn" data-close>取消</button><button class="btn primary" id="saveIsEdit" data-id="${esc(a.id)}">保存</button></div>`);
      return;
    }
    if(t.id==='saveIsEdit'){
      await api('/api/issues/'+encodeURIComponent(t.dataset.id), {method:'PUT', body:{
        repeat:$('is_rep').value, status:$('is_status').value, detail:$('is_detail').value, plan:$('is_plan').value, sla:$('is_sla').value
      }});
      closeMask(); toast('问题点已更新，处理人 '+me()); await refresh(); return;
    }
  }catch(err){
    if(err.status===401){ showLogin(); return; }
    toast(err.message || '操作失败');
  }
});

document.addEventListener('click', e=>{
  if(e.target.closest('.zone-pick')) return;
  document.querySelectorAll('.zone-menu').forEach(menu=>menu.classList.add('hidden'));
});
document.addEventListener('input', e=>{
  if(e.target && (e.target.id==='f_zone' || e.target.id==='a_zone')){
    fillZoneMenu(e.target.id, e.target.value);
  }
});
document.addEventListener('focusin', e=>{
  if(e.target && (e.target.id==='f_zone' || e.target.id==='a_zone')){
    fillZoneMenu(e.target.id, e.target.value);
  }
});

document.addEventListener('change', async e=>{
  if(e.target.id==='f_type'){ syncAttachBox(); return; }
  if(e.target.id==='f_files'){
    const files = [...e.target.files];
    e.target.value = '';
    files.forEach(file=>{
      if(file.size > 20*1024*1024){ toast(file.name+' 超过20MB，未加入'); return; }
      draftFiles.push({name:file.name, size:file.size, file});
    });
    renderDraftFiles();
  }
  if(e.target.id==='detailFilesInput'){
    const files = [...e.target.files];
    e.target.value = '';
    try{
      await uploadFiles(state.detailId, files.map(f=>({name:f.name, file:f})));
      toast('清单附件已上传');
      await refresh();
    }catch(err){ toast(err.message || '上传失败'); }
  }
});

document.addEventListener('change', e=>{
  if(e.target.id==='pageSize'){
    state.pageSize = Number(e.target.value) || 20;
    state.pageNo = 1;
    render();
  }
});

document.addEventListener('keydown', e=>{
  if(e.key==='Enter' && !$('loginPage').classList.contains('hidden')) tryLogin();
  if(e.key==='Enter' && e.target.id==='pageJump') $('btnJump').click();
  if(e.key==='Enter' && e.target.id==='kw') $('btnSearch').click();
});
window.addEventListener('resize', fitListTable);

(async function boot(){
  try{
    await loadAll();
    showApp();
  }catch(e){
    showLogin();
  }
})();
