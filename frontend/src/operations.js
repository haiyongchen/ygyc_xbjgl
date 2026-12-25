import { reactive } from 'vue'
export const ui = reactive({editor:null,user:'',error:'',title:'',counts:{},list:null,stats:null,html:''})
export const TYPES = ['同参议价','增参单个','增参清单','本地供应商增品'];
const LIST_STEPS = ['联系电商新增商品','中资确认及zzsku赋码','电商商品编码映射','中资价格区间校验','推送对应专区','回传各专区链接'];

export const state = reactive({
  page: 'demand',
  typeFilter: '全部',
  kw: '',
  detailId: null,
  statTab: '询价增品',
  mineOnly: false,
  pageNo: 1,
  pageSize: 20
});

let demands = [];
let abnormals = [];
let issues = [];
let detailDemand = null;
let counts = {demands: 0, abnormalOpen: 0, issueRepeat: 0};
let listPage = {total: 0, page: 1, pages: 1, size: 20, typeCounts: {}};
let currentUser = null;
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
export async function api(path, options={}){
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
let renderVersion = 0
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
async function loadList(version){
  const path = state.page==='abnormal' ? '/api/abnormals' : state.page==='issue' ? '/api/issues' : '/api/demands';
  const [summary, data] = await Promise.all([
    api('/api/bootstrap'),
    api(path + '?' + listQuery())
  ])
  if(version !== renderVersion) return
  currentUser = summary.user || currentUser
  counts = summary.counts || counts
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
  return `<div><label for="${id}">${esc(label)}</label><div data-date-input="${id}" data-label="${esc(label)}" data-value="${esc(value)}"></div></div>`
}
function readDateField(id){
  if(ui.legacyDate?.id !== id) throw Error('日期控件加载中')
  return ui.legacyDate.value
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
    ${f.id?`<button class="btn link" data-preview-id="${f.id}">预览</button><button class="btn link" data-dl-id="${f.id}" data-demand="${esc(demandId||'')}">下载</button>`:`<span class="muted small">保存后可下载</span>`}
    ${removable?(f.draft?`<button class="btn link" data-rm-draft="${f.draftIndex}">移除</button>`:`<button class="btn link" data-rm-saved="${f.id}">移除</button>`):''}
  </li>`).join('')}</ul>`;
}

function showApp(){
  ui.user = me()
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
  renderVersion++
  ui.editor=null
  currentUser = null
  ui.user = ''
  ui.error = ''
  closeMask()
}
export async function login(account,password){
  try {
    await api('/api/login', {method:'POST', body:{account:account.trim(),password}})
    await loadAll()
    showApp()
  } catch(e) { ui.error = e.message }
}

export const NAV = [
  ['demand','需求登记'],
  ['abnormal','异常订单'],
  ['issue','电商问题点'],
  ['stat','统计分析']
];
function setTitle(t){ ui.title=t }

async function render(){
  const version = ++renderVersion
  if(!currentUser) return;
  if(state.page==='demand' || state.page==='abnormal' || state.page==='issue'){
    await loadList(version);
    if(version !== renderVersion) return
  }
  ui.counts = counts;
  if(state.page==='demand') renderDemandList();
  else if(state.page==='detail'){
    try{
      const data = await api('/api/demands/'+encodeURIComponent(state.detailId));
      if(version !== renderVersion) return
      detailDemand = data.demand;
      renderDetail();
    }catch(e){
      if(version !== renderVersion) return
      toast(e.message || '需求单不存在');
      state.page = 'demand';
      state.detailId = null;
      await render();
    }
  }
  else if(state.page==='abnormal') renderAbnormal();
  else if(state.page==='issue') renderIssue();
  else if(state.page==='stat') await renderStat(version);

}

function showList(kind,title,rows){
  setTitle(title)
  ui.html = ''
  ui.stats = null
  ui.list = {kind,rows,page:listPage}
}
function renderDemandList(){ showList('demand','需求登记',demands) }
function renderAbnormal(){ showList('abnormal','异常订单闭环',abnormals) }
function renderIssue(){ showList('issue','电商问题点整改',issues) }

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
  ui.list = null;
  ui.stats = null
  ui.html = `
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

async function renderStat(version){
  const data = await api('/api/stats')
  if(version !== renderVersion || state.page !== 'stat') return
  setTitle('统计分析')
  ui.stats = data
  ui.list = null
  ui.html = ''
}

export function attachmentUrl(kind,id,fileId){
 return appUrl('/api/'+kind+'/'+encodeURIComponent(id)+'/attachments/'+fileId)
}
export function previewFile(file,kind,id){ ui.preview={file,kind,id} }
async function saveAbnormal(button,fields){
 const id=button.dataset.id
 const box=ui.abFiles
 const body=new FormData()
 body.append('record',JSON.stringify(fields))
 for(const file of box.drafts)body.append('files',file,file.name)
 button.disabled=true
 try{
   await api('/api/abnormals'+(id?'/'+encodeURIComponent(id):''),{method:id?'PUT':'POST',body})
   closeMask()
   toast(id?'异常订单已更新':'异常订单已登记')
   await refresh()
 }finally{button.disabled=false}
}
function openMask(html,order){$('dialog').classList.remove('narrow'); $('dialog').innerHTML=html;
  const target=$('dialog').querySelector('[data-date-input]')
  ui.legacyDate=target?{target,id:target.dataset.dateInput,label:target.dataset.label,value:target.dataset.value}:null;
  const files=$('dialog').querySelector('[data-ab-files]')
  ui.abFiles=files?{target:files,id:order?.id,saved:order?.attachments||[],drafts:[]}:null
   $('mask').classList.add('show')}
function closeMask(){ui.preview=null;ui.abFiles=null;ui.legacyDate=null;$('mask').classList.remove('show'); $('dialog').classList.remove('narrow')}

function confirmDeleteDemand(id){
  openMask(`<h3>删除需求单</h3>
  <div class="bd"><p class="confirm-text">确定删除需求单 <b>${esc(id)}</b> 吗？该需求单的报价和清单附件也会一并删除。</p></div>
  <div class="ft"><button class="btn" data-close>取消</button><button class="btn danger" id="confirmDelete" data-id="${esc(id)}">删除</button></div>`);
  $('dialog').classList.add('narrow');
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

export async function uploadFiles(demandId, files){
  if(!files.length) return;
  const fd = new FormData();
  files.forEach(f => fd.append('files', f.file || f, f.name));
  return api('/api/demands/'+encodeURIComponent(demandId)+'/attachments', {method:'POST', body: fd});
}

export async function downloadAttach(demandId, attId, name){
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

function editRecord(record = {}, quote = false) {
  ui.editor = { record, quote, zones, demandId:state.detailId }
}

export async function finishRecord(message){
  ui.editor = null
  try { await refresh(); toast(message) } catch (err) { toast('已保存，刷新失败：'+err.message) }
}

export function mount(){
const controller = new AbortController()
function listen(target,type,fn){target.addEventListener(type,fn,{signal:controller.signal})}
listen(document,'click', async e=>{
  const t=e.target.closest('button');
  if(e.target.id==='mask'){
    if(ui.abFiles)return
    closeMask()
    return
  }
  if(!t) return;
  try{
    if(t.dataset.zoneOption){
      const input = $(t.dataset.zoneOption);
      if(input) input.value = t.dataset.zoneName || '';
      const menu = document.querySelector(`[data-zone-menu="${t.dataset.zoneOption}"]`);
      if(menu) menu.classList.add('hidden');
      return;
    }
    if(t.id==='btnPickDetailFile'){ $('detailFilesInput').click(); return }

    if(t.id==='btnLogout'){ await api('/api/logout', {method:'POST', body:{}}); showLogin(); return }
    if(t.dataset.previewId){
      const file=detailDemand?.attachments.find(a=>String(a.id)===t.dataset.previewId)
      if(file)previewFile(file,'demands',detailDemand.id)
      return
    }
    if(t.dataset.dlId){
      const demandId = t.dataset.demand || state.detailId;
      const d = (detailDemand && detailDemand.id===demandId) ? detailDemand : demands.find(x=>x.id===demandId);
      const file = d && (d.attachments||[]).find(x=>String(x.id)===String(t.dataset.dlId));
      if(file) await downloadAttach(demandId, file.id, file.name);
      return;
    }
    if(t.dataset.rmSaved){
      const demandId = state.detailId;
      await api('/api/demands/'+encodeURIComponent(demandId)+'/attachments/'+t.dataset.rmSaved, {method:'DELETE'});
      await refresh();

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
    if(t.id==='btnNew'){editRecord();return}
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
    if(t.id==='btnEdit'){editRecord(detailDemand);return}
    if(t.id==='btnAddQuote'){editRecord({},true);return}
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
      <div data-ab-files></div></div><div class="ft"><button class="btn" data-close>取消</button><button class="btn primary" id="saveAb">保存</button></div>`);
      return;
    }
    if(t.id==='saveAb'){
      if($('a_zone').value && !zones.includes($('a_zone').value)){
        toast('专区请从清单中选择');
        return;
      }
      await saveAbnormal(t,{
        id:$('a_id').value, date:readDateField('a_date'), zone:$('a_zone').value, buyer:$('a_buyer').value,
        sup:$('a_sup').value, cat:$('a_cat').value, detail:$('a_detail').value, contact:$('a_contact').value, plan:$('a_plan').value
      });return;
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
        <div data-ab-files></div><div class="form-sec"><h4>操作记录</h4>${logList(a)}</div>
        </div>
        <div class="ft"><button class="btn" data-close>取消</button><button class="btn primary" id="saveAbEdit" data-id="${esc(a.id)}">保存</button></div>`,a);
      return;
    }
    if(t.id==='saveAbEdit'){
      await saveAbnormal(t,{
        plan:$('ab_plan').value, status:$('ab_status').value, up:$('ab_up').value, done:readDateField('ab_done')
      });return;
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

listen(document,'click', e=>{
  if(e.target.closest('.zone-pick')) return;
  document.querySelectorAll('.zone-menu').forEach(menu=>menu.classList.add('hidden'));
});
listen(document,'input', e=>{
  if(e.target && (e.target.id==='a_zone')){
    fillZoneMenu(e.target.id, e.target.value);
  }
});
listen(document,'focusin', e=>{
  if(e.target && (e.target.id==='a_zone')){
    fillZoneMenu(e.target.id, e.target.value);
  }
});

listen(document,'change', async e=>{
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

listen(document,'change', e=>{
  if(e.target.id==='pageSize'){
    state.pageSize = Number(e.target.value) || 20;
    state.pageNo = 1;
    render();
  }
});

listen(document,'keydown', e=>{

  if(e.key==='Enter' && e.target.id==='pageJump') $('btnJump').click();
  if(e.key==='Enter' && e.target.id==='kw') $('btnSearch').click();
});


;(async function boot(){
  try{
    await loadAll();
    showApp();
  }catch(e){
    showLogin();
  }
})();

return () => {controller.abort(); clearTimeout(toast._tm)}
}
