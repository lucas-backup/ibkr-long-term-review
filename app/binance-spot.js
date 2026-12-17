// Pure rendering. All requests and credentials stay in the updater.
function showSpot(){
 const content=$('spotContent'),when=$('spotWhen');
 if(!SPOT||SPOT.error){
   when.textContent=SPOT?'同步未完成':'尚未连接';
   content.textContent=SPOT?.error||'等待服务器配置只读 API Key。无需在网页输入密钥。';
   return
 }
 const at=new Date(SPOT.at*1000);
 when.textContent=at.toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})+' 北京时间 · 每 15 分钟同步';
 if(Date.now()-at.getTime()>30*60000)when.textContent+=' · 数据可能已过期';
 const {rows,total,warnings,hasStocks,hasEarn}=SPOT;
 const missing=rows.filter(r=>r.value==null);
 const quantity=v=>v.includes('.')?v.replace(/0+$/,'').replace(/\.$/,''):v;
 const title=missing.length||warnings.length?'已估值部分':'持仓净值';
 const arcs=[],lines=[],unknown=[];
 let offset=0;
 for(const [i,r] of rows.entries()){
   const w=total&&r.value!=null?r.value/total*100:0;
   const color=r.value==null?'#627080':r.asset==='USDT'?'#f0c16d':palette[i%palette.length];
   const gap=w===100?0:Math.min(w*.1,.45);
   if(w)arcs.push('<circle cx="110" cy="110" r="91" pathLength="100" fill="none" stroke="'+color+'" stroke-width="24" stroke-dasharray="'+(w-gap)+' 100" stroke-dashoffset="-'+(offset+gap/2)+'"/>');
   offset+=w;
   const asset=r.kind==='股票'?r.asset.replace(/^EQ_/,''):r.asset;
   const label=r.kind?'<em>'+r.kind+'</em>':'';
   const frozen=+r.locked?'<em>含冻结 '+quantity(r.locked)+'</em>':'';
   const line='<div class="spotRow"><b><i style="background:'+color+'"></i>'+asset+label+'</b>'+
     '<span><small>持有 </small>'+(+r.amount?quantity(r.amount):'—')+frozen+'</span>'+
     '<span><small>活期 </small>'+(+r.earn?quantity(r.earn):'—')+'</span>'+
     '<b>'+(r.value==null?'暂无报价':money(r.value))+'</b><span>'+(r.value==null?'—':pct(w))+'</span></div>';
   (r.value==null?unknown:lines).push(line)
 }
 const ring='<div id="spotRing"><svg viewBox="0 0 220 220" role="img" aria-label="币安资产占比"><circle cx="110" cy="110" r="91" fill="none" stroke="#22303c" stroke-width="24"/>'+arcs.join('')+'</svg>'+
   '<div><small>'+title+'</small><b>'+money(total)+'</b><small>USDT</small></div></div>';
 const head='<div class="spotRow"><span>资产</span><span>现货 / 股票</span><span>活期理财</span><span>估值 · USDT</span><span>占比</span></div>';
 const notices=warnings.slice();
 if(!hasStocks&&!warnings.some(s=>s.includes('股票')))notices.push('钱包未返回股票或股票代币');
 if(!hasEarn&&!warnings.some(s=>s.includes('活期')))notices.push('未查到活期持仓');
 content.innerHTML='<div id="spotGrid">'+ring+'<div id="spotTable">'+(lines.length?head+lines.join(''):'暂无估值达到 5 USDT 的持仓')+'</div></div>'+
   (notices.length?'<p class="spotWarning">'+notices.join(' · ')+'</p>':'')+
   '<p>同一资产合并估值，低于 5 USDT 的持仓仅计入净值。按币安行情或钱包估值折算。</p>'+
   (unknown.length?'<details><summary>'+unknown.length+' 种资产暂无报价，未计入估值和占比</summary><div>'+head+unknown.join('')+'</div></details>':'')
}
function switchAccount(spot){
 $('ibkrView').hidden=spot;$('spotView').hidden=!spot;$('period').hidden=spot;
 $('ibkrTab').setAttribute('aria-pressed',String(!spot));$('spotTab').setAttribute('aria-pressed',String(spot));
 if(spot)showSpot();
 history.replaceState(null,'',location.pathname+location.search+(spot?'#binance':''));
 window.scrollTo(0,0)
}
$('spotTab').onclick=()=>switchAccount(true);
$('ibkrTab').onclick=()=>switchAccount(false);
if(initialHash==='binance')switchAccount(true);
