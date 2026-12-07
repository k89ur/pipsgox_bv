const pages = ['index', 'stock', 'vcp', 'insights'];
const titles = { index: 'Index RS', stock: 'Stock RS + Technical', vcp: 'VCP Scan', insights: 'Company Insights' };
const esc = (v) => String(v ?? '—').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const val = (id) => document.getElementById(id).value;
const checked = (id) => document.getElementById(id).checked;
const pair = (id, fallback=[80,100]) => { const a=val(id).split(',').map(Number); return a.length===2&&a.every(Number.isFinite)?a:fallback; };
let activeJob = null;

function route() {
  const wanted = (location.hash.slice(1) || 'index').split('/')[0];
  const page = pages.includes(wanted) ? wanted : 'index';
  document.querySelectorAll('.page').forEach(el => el.classList.toggle('hidden', el.id !== `page-${page}`));
  document.querySelectorAll('#nav a').forEach(el => el.classList.toggle('active', el.dataset.page === page));
  document.getElementById('mobile-nav').value = page;
  document.title = `${titles[page]} · PipsGoX`;
}
window.addEventListener('hashchange', route);
document.getElementById('mobile-nav').addEventListener('change', e => location.hash = e.target.value);
route();

function stockSettings() {
  const [min_rs,max_rs] = pair('stock-rs');
  return {min_rs,max_rs,use_min_rs:checked('stock-use-rs'),near_high_pct:Number(val('stock-high')),use_near_high:checked('stock-use-high'),min_price:Number(val('stock-price')),use_min_price:checked('stock-use-price'),use_minervini:checked('stock-minervini'),use_ma_rising:checked('stock-ma-rising'),rising_days:Number(val('stock-rising-days'))};
}
function vcpSettings() {
  const [min_rs,max_rs] = pair('vcp-rs'); const [low_44sma_min_pct,low_44sma_max_pct] = pair('vcp-low44',[-.2,.2]);
  return {trend_filter:checked('vcp-trend'),use_52w_high:checked('vcp-high-enabled'),near_high_pct:Number(val('vcp-high')),use_52w_low:checked('vcp-low-enabled'),prior_low_pct:Number(val('vcp-low')),dma_position_filter:checked('vcp-dma-enabled'),dma_position_pct:Number(val('vcp-dma')),sma44_position_filter:checked('vcp-sma-enabled'),sma44_position_pct:Number(val('vcp-sma')),low_44sma_filter:checked('vcp-low44-enabled'),low_44sma_min_pct,low_44sma_max_pct,bullish_candle_filter:checked('vcp-candle'),close_above_44_50_sma_filter:checked('vcp-close-ma'),use_min_rs:checked('vcp-use-rs'),min_rs,max_rs};
}

async function post(path, body) {
  const r = await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const data = await r.json();
  if (!r.ok) throw new Error(data.detail || data.error || 'Request failed');
  return data;
}
function statusBox(root, text, error=false) {
  let node=root.querySelector('.status');
  if(!node){node=document.createElement('div');node.className='status';root.prepend(node)}
  node.className=`status${error?' error':''}`;node.textContent=text;
}
async function startJob(path, body, root, done) {
  if(activeJob) return;
  root.classList.remove('empty'); root.innerHTML=''; statusBox(root,'Preparing scan…');
  try {
    const job=await post(path,body); activeJob=job.id;
    while(activeJob===job.id) {
      await new Promise(resolve=>setTimeout(resolve,1800));
      const r=await fetch(`/api/jobs/${job.id}`); const state=await r.json();
      if(!r.ok) throw new Error(state.detail || 'Job status unavailable');
      const label=state.status==='queued'?'Queued · waiting for the current scan':state.status==='running'?'Scan is running · this may take a few minutes':state.status;
      statusBox(root,label,state.status==='failed');
      if(state.status==='complete'){activeJob=null;done(state.result);return}
      if(state.status==='failed'){activeJob=null;throw new Error(state.error || 'Job failed')}
    }
  } catch(e) { activeJob=null; statusBox(root,e.message,true); }
}

function format(v) {
  if(v===null||v===undefined||v==='')return '—';
  if(typeof v==='boolean')return v?'Yes':'No';
  if(typeof v==='number')return Number.isInteger(v)?v.toLocaleString('en-IN'):v.toLocaleString('en-IN',{maximumFractionDigits:2});
  if(typeof v==='object') return Array.isArray(v)?v.join(', '):JSON.stringify(v);
  return String(v);
}
function csvDownload(rows,name) {
  if(!rows?.length)return;
  const cols=Object.keys(rows[0]);
  const csv=[cols,...rows.map(row=>cols.map(c=>row[c]))].map(line=>line.map(v=>`"${String(v??'').replaceAll('"','""')}"`).join(',')).join('\r\n');
  const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv'}));a.download=name;a.click();URL.revokeObjectURL(a.href);
}
function table(rows, id) {
  if(!Array.isArray(rows)||!rows.length)return '<div class="empty-note">No records available.</div>';
  const columns=Object.keys(rows[0]);
  const header=columns.map(c=>`<th>${esc(c)}</th>`).join('');
  const body=rows.map(row=>`<tr>${columns.map(c=>{const v=row[c];if(typeof v==='string'&&/^https?:\/\//.test(v))return `<td><a href="${esc(v)}" target="_blank" rel="noopener">Open ↗</a></td>`;return `<td>${esc(format(v))}</td>`}).join('')}</tr>`).join('');
  return `<div class="table-wrap"><table id="${esc(id)}"><thead><tr>${header}</tr></thead><tbody>${body}</tbody></table></div>`;
}
function tableResult(root, rows, stats, filename, title) {
  root.classList.remove('empty');
  const statEntries=Object.entries(stats||{}).filter(([k,v])=>!['fno_results','performance_timings','stale_symbols','stale_data_symbols','date_distribution','audit_points'].includes(k)&&typeof v!=='object');
  const cards=statEntries.slice(0,8).map(([k,v])=>`<div class="stat"><span>${esc(k.replaceAll('_',' '))}</span><b>${esc(format(v))}</b></div>`).join('');
  root.innerHTML=`<div class="status">Scan complete · ${rows.length.toLocaleString()} rows</div><div class="stats">${cards}</div><div class="table-head"><h2>${esc(title)}</h2><input class="table-search" placeholder="Filter rows…"><button class="download">↓ CSV</button></div>${table(rows,'result-table')}`;
  root.querySelector('.download').onclick=()=>csvDownload(rows,filename);
  root.querySelector('.table-search').addEventListener('input',e=>{const q=e.target.value.toLowerCase();root.querySelectorAll('tbody tr').forEach(tr=>tr.hidden=!tr.textContent.toLowerCase().includes(q))});
  if(stats?.fno_results?.length) {
    const section=document.createElement('section');section.className='section';section.innerHTML=`<div class="table-head"><h2>F&amp;O Results · ${stats.fno_results.length}</h2><button class="download">↓ CSV</button></div>${table(stats.fno_results,'fno-table')}`;
    section.querySelector('button').onclick=()=>csvDownload(stats.fno_results,'fno_stock_rs.csv');root.append(section);
  }
}
document.querySelectorAll('[data-scan]').forEach(button=>button.addEventListener('click',()=>{
  const scanner=button.dataset.scan,mode=button.dataset.mode||'eod';
  const settings=scanner==='stock'?stockSettings():scanner==='vcp'?vcpSettings():{};
  const root=document.getElementById(`${scanner}-results`);
  document.querySelectorAll('[data-scan]').forEach(b=>b.disabled=true);
  startJob('/api/scan',{scanner,mode,settings},root,result=>tableResult(root,result.rows,result.stats,`${scanner}_results.csv`,`${titles[scanner]} Results`)).finally(()=>document.querySelectorAll('[data-scan]').forEach(b=>b.disabled=false));
}));
document.querySelectorAll('[data-reset]').forEach(button=>button.addEventListener('click',async()=>{
  if(!confirm('Clear downloaded market data and scan cache for this running service?'))return;
  try{const r=await post('/api/reset',{scanner:button.dataset.reset});alert(r.message)}catch(e){alert(e.message)}
}));

const searchForm=document.getElementById('insights-search');
searchForm.addEventListener('submit',async e=>{
  e.preventDefault(); const query=val('insights-query').trim();const box=document.getElementById('search-results');box.textContent='Searching…';
  try{const data=await post('/api/insights/search',{query});box.innerHTML='';if(!data.results?.length){box.textContent='No matching company found.';return}
    data.results.slice(0,8).forEach(item=>{const url=String(item.url||'');const symbol=(url.split('/company/')[1]||'').split('/')[0].toUpperCase();const b=document.createElement('button');b.textContent=`${item.name||symbol||query}${symbol?` · ${symbol}`:''}`;b.onclick=()=>loadCompany(symbol||query);box.append(b)});
  }catch(err){box.textContent=err.message}
});
function section(title, value) {
  if(Array.isArray(value))return `<section class="section"><h2>${esc(title)}</h2>${table(value,title.toLowerCase().replaceAll(' ','-'))}</section>`;
  if(value&&typeof value==='object') {
    if(!Object.keys(value).length)return '';
    const keys=Object.keys(value);const rows=keys.map(k=>({Field:k,Value:format(value[k])}));
    return `<section class="section"><h2>${esc(title)}</h2>${table(rows,title.toLowerCase().replaceAll(' ','-'))}</section>`;
  }
  return '';
}
function companyResult(root,data) {
  root.classList.remove('empty');
  const screener=data, nse=data.nse||{};const deals=data.deals||{};
  const cap=nse.market_cap??screener.market_cap;
  const metrics=[['P/E',format(screener.pe)],['Market Cap',cap==null?'—':`₹${format(cap)} Cr`],['LTP',nse.ltp==null?'—':`₹${format(nse.ltp)}`]];
  let html=`<div class="status">Company profile loaded · ${esc(screener.symbol)}</div><h2 class="company-title">${esc(screener.company_name||screener.symbol)} <span class="muted">· ${esc(nse.sector||screener.sector||'—')} · ${esc(nse.industry||screener.industry||'—')}</span></h2><div class="company-grid">${metrics.map(([k,v])=>`<div class="company-metric"><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join('')}</div>`;
  html+=section('NSE market position',{...nse,indices:(nse.indices||[]).map(x=>x.name||x)});
  html+=section('Valuation · P/E history',screener.pe_history||[]);
  html+=section('Quarterly growth and margins',screener.growth||[]);
  html+=section('Shareholders',screener.shareholders||[]);
  html+=section('Peer comparison',screener.peers||[]);
  html+=section('Corporate actions',data.corporate_actions||[]);
  html+=section('Bulk deals',deals.bulk||[]);html+=section('Block deals',deals.block||[]);html+=section('Short selling',deals.short_selling||[]);
  html+=section('Other company data',{Website:screener.website||'—',Sector:screener.sector||'—',Industry:screener.industry||'—',MarketShare:screener.market_share||'—',Sources:screener.source||'—'});
  root.innerHTML=html;
}
async function loadCompany(symbol) {
  const root=document.getElementById('insights-results');document.getElementById('search-results').innerHTML='';
  startJob('/api/insights',{symbol},root,data=>companyResult(root,data));
}

