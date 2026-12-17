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
 const {rows}=SPOT,total=rows.reduce((n,r)=>n+(r.value??0),0),missing=rows.filter(r=>r.value==null);
 const quantity=v=>v.includes('.')?v.replace(/0+$/,'').replace(/\.$/,''):v;
 const title=missing.length?'已估值部分':'现货净值';
 const arcs=[],lines=[];
 let offset=0;
 for(const [i,r] of rows.entries()){
   const w=total&&r.value!=null?r.value/total*100:0;
   const color=r.value==null?'#627080':r.asset==='USDT'?'#f0c16d':palette[i%palette.length];
   const gap=w===100?0:Math.min(w*.1,.45);
   if(w)arcs.push('<circle cx="110" cy="110" r="91" pathLength="100" fill="none" stroke="'+color+'" stroke-width="24" stroke-dasharray="'+(w-gap)+' 100" stroke-dashoffset="-'+(offset+gap/2)+'"/>');
   offset+=w;
   const value=r.value==null?'暂无报价':r.value<.01?'&lt;0.01':money(r.value);
   lines.push('<div class="spotRow"><b><i style="background:'+color+'"></i>'+r.asset+'</b>'+
     '<span><small>可用 </small>'+quantity(r.free)+'</span><span><small>冻结 </small>'+quantity(r.locked)+'</span>'+
     '<b>'+value+'</b><span>'+(r.value==null?'—':pct(w))+'</span></div>')
 }
 const ring='<div id="spotRing"><svg viewBox="0 0 220 220" role="img" aria-label="现货资产占比"><circle cx="110" cy="110" r="91" fill="none" stroke="#22303c" stroke-width="24"/>'+arcs.join('')+'</svg>'+
   '<div><small>'+title+'</small><b>'+money(total)+'</b><small>USDT</small></div></div>';
 const head='<div class="spotRow"><span>资产</span><span>可用</span><span>冻结</span><span>估值 · USDT</span><span>占比</span></div>';
 content.innerHTML='<div id="spotGrid">'+ring+'<div id="spotTable">'+(lines.length?head+lines.join(''):'现货钱包暂无余额')+'</div></div>'+
   '<p>'+(missing.length?missing.length+' 种资产暂无报价，未计入估值和占比。':'')+'仅含现货钱包，按币安最新成交价折算为 USDT。与 IBKR 的美元净值分开显示。</p>'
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
