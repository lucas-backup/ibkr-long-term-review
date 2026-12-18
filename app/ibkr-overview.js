const days=Object.keys(D.daily),lastDay=days.at(-1),firstDay=days[0],base=n=>n.split(' ')[0],gross=r=>r.reduce((a,v)=>a+Math.abs(v[3]),0);
const totals={},colors={},palette=['#6ab9dc','#70cfac','#a190de','#d4a362','#cc7887','#78a5e7','#56b7b4','#ce8cba','#9fb868','#b88365','#939fc3','#c4be8b'];
function aggregate(rows){
 const map={};for(const [n,q,m,v] of rows){
 const k=base(n),r=map[k]??={k,abs:0,net:0,shares:0,opt:0,stockValue:0,optionValue:0,long:false,short:false};r.abs+=Math.abs(v);r.net+=v;if(q<0)r.short=true;else if(q>0)r.long=true;
 if(n===k){r.shares+=q;r.stockValue+=Math.abs(v)}else{r.opt+=q;r.optionValue+=Math.abs(v);r.hasOption=true;if(q)(r.legs??=[]).push({name:n,qty:q})}
 }return Object.values(map).sort((a,b)=>b.abs-a.abs)
}
for(const [d,h] of Object.entries(D.daily)){h.group=aggregate(h.rows);h.gross=gross(h.rows);for(const r of h.group)totals[r.k]=(totals[r.k]||0)+r.abs}
const ranked=Object.keys(totals).sort((a,b)=>totals[b]-totals[a]);
ranked.forEach((s,i)=>colors[s]=palette[i]||'hsl('+Math.round(i*137.508)%360+' 42% '+(49+i%4*5)+'%)');
let gran='day',scaleDays=[],pinned=lastDay,instant=null,baseline=null,navBasis=false,cursorDay=null,preview=false,viewMode='pnl';
const pct=n=>n.toFixed(2)+'%',delta=n=>(n>=0?'+':'')+n.toFixed(2)+' pp',dayText=d=>(firstDay.slice(0,4)===lastDay.slice(0,4)?d.slice(5):d.slice(2)).replaceAll('-','/'),dollar=v=>(v<0?'−$':'$')+money(Math.abs(v));
function intraday(x){
 const day=x.t.slice(0,10),start=D.daily[days[days.indexOf(day)-1]]||D.daily[firstDay];
 const rows=Object.fromEntries(start.rows.map(([n,q,m,v])=>[n,[n,q,m,v,'前日估值']]));
 for(const r of allEvents){
 if(r.t>x.t)break;
 if(!r.t.startsWith(day))continue;
 if(r.k==='F'){if(r===x)break;continue}
 if(!r.post)delete rows[r.name];else{
 const m=r.price||rows[r.name]?.[2];rows[r.name]=[r.name,r.post,m,m*r.post*(r.k==='O'?100:1),'最近成交']
 }
 if(r===x)break
 }
 const a=Object.values(rows);return {rows:a,group:aggregate(a),gross:gross(a)}
}
function weight(h,r,net){return net?r.net/h.nav*100:r.abs/(h.gross||1)*100}
// Keep this snapshot independent of the replay cursor. Only dated statements carry cash.
let allocDay=lastDay,shownAllocation;
function allocationFocus(key){
 const a=shownAllocation;
 const row=a.rows.find(r=>r.k===key);
 for(const arc of $('allocSlices').querySelectorAll('[data-key]')){
   arc.style.opacity=(!row||arc.dataset.key===key)?1:.32;
   arc.setAttribute('stroke-width',arc.dataset.key===key?30:24)
 }
 for(const b of $('allocTable').querySelectorAll('[data-key]'))b.classList.toggle('active',b.dataset.key===key);
 const target=row||a.cash;
 $('allocCenter').innerHTML='<small>'+target.label+'</small><b>'+dollar(target.value)+'</b><small>'+
   (target.value<0?'负余额，不计入扇区':a.total?'占比 '+pct(target.pct):'暂无资产')+'</small>'
}
// Each option remains a separate position, even if a spread nets to zero contracts.
const expiryMonths='JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split(' ');
function allocationLeg({name,qty}){
 const [,expiry,strike,side]=name.split(' ');
 const month=expiryMonths.indexOf(expiry.slice(2,5).toUpperCase())+1;
 const date=month&&/^\d{2}[A-Za-z]{3}\d{2}$/.test(expiry)
   ?'20'+expiry.slice(5)+'-'+String(month).padStart(2,'0')+'-'+expiry.slice(0,2):expiry;
 const type=side==='C'?'<b class="call">Call 看涨</b>':side==='P'?'<b class="put">Put 看跌</b>':'';
 const details=type?type+'<span>$'+strike+'</span><span>'+date+' 到期</span>':'<span>'+name+'</span>';
 return '<span class="aLeg">'+details+'<span class="aSide">'+(qty<0?'空头':'多头')+' '+fmt(Math.abs(qty))+' 张</span></span>'
}
function renderAllocation(d){
 const h=D.daily[d];
 if(!h){$('allocDate').value=allocDay;return}
 allocDay=d;
 $('allocDate').value=d;
 $('allocPrev').disabled=d===firstDay;
 $('allocNext').disabled=$('allocLatest').disabled=d===lastDay;
 $('allocWhen').textContent=d+' 日终'+(d===lastDay?' · 最新账单':h.flex===false?' · 沿用上次账单':'');
 $('navValue').textContent=dollar(h.nav);
 const estimated=h.flex==null&&d!==firstDay&&d!=='__SEED_END__'&&d!==lastDay;
 $('navLabel').textContent=(estimated?'估算净值':'账户净值')+' · USD';
 const total=h.gross+Math.max(0,h.cash);
 const cash={k:'$cash',label:h.cash<0?'现金负债':'净现金',value:h.cash,color:h.cash<0?C.S:'#f0c16d'};
 const rows=[cash,...h.group.map(r=>({...r,label:r.k,value:r.abs,color:colors[r.k]}))];
 shownAllocation={total,cash,rows};
 const arcs=[],lines=[];
 let offset=0;
 for(const r of rows){
   const direction=r.short?'<small class="aDir">'+(r.long?'多空':'空')+'</small>':'';
   const w=r.pct=total?Math.max(0,r.value)/total*100:0;
   const gap=w<100?Math.min(.45,w*.12):0;
   const attr='data-key="'+r.k+'"'+(r===cash?'':' data-s="'+r.k+'"');
   if(w>0)arcs.push('<circle '+attr+' cx="110" cy="110" r="91" pathLength="100" fill="none" stroke="'+r.color+'" stroke-width="24" stroke-dasharray="'+(w-gap)+' 100" stroke-dashoffset="-'+(offset+gap/2)+'"/>');
   offset+=w;
   const tag=r===cash?'div':'button';
   const option=r.hasOption?'<small class="aOption">（'+(r.shares?'含期权 ':'期权 ')+dollar(r.optionValue)+'）</small>':'';
   const legs=r.legs?.length?'<span class="aLegs">'+r.legs.map(allocationLeg).join('')+'</span>':'';
   lines.push('<'+tag+' class="aRow" '+attr+' style="--asset:'+r.color+'"><span><i></i>'+r.label+direction+'</span>'+
     '<span class="aTotal"><b>'+dollar(r.value)+'</b>'+option+'</span><span class="aPct"><em><span style="width:'+w+'%"></span></em><b>'+(r.value<0||!total?'—':pct(w))+'</b></span>'+legs+'</'+tag+'>')
 }
 $('allocSlices').innerHTML='<circle cx="110" cy="110" r="91" fill="none" stroke="#22303c" stroke-width="24"/>'+arcs.join('');
 $('concentration').hidden=Math.abs(h.nav-total)<.005;
 $('concentration').innerHTML='饼图合计 <b>'+dollar(total)+'</b>';
 $('allocTable').innerHTML='<div class="aRow"><span>资产</span><span>金额</span><span>占比</span></div>'+lines.join('');
 $('allocTable').scrollTop=0;
 $('allocNote').textContent='净值按日终净资产显示。饼图按证券市值绝对值与正现金之和计算占比。'+(h.cash<0?'负现金单列为负债，不计入饼图。':'')+'点击标的查看 K 线。';
 allocationFocus(null)
}
$('allocDate').min=firstDay;$('allocDate').max=lastDay;
$('allocPrev').onclick=()=>renderAllocation(days[days.indexOf(allocDay)-1]);
$('allocNext').onclick=()=>renderAllocation(days[days.indexOf(allocDay)+1]);
$('allocDate').onchange=()=>renderAllocation($('allocDate').value);
$('allocLatest').onclick=()=>renderAllocation(lastDay);
for(const el of [$('allocTable'),$('allocSlices')]){
 el.onpointerover=el.onfocusin=e=>allocationFocus(e.target.closest('[data-key]')?.dataset.key);
 el.onpointerleave=el.onfocusout=()=>allocationFocus(null)
}
renderAllocation(lastDay);
function snapshot(t,x){
 const d=t.slice(0,10);if(!D.daily[d])return;
 pinned=d;instant=x||null;cursorDay=d;preview=false;show(d,instant);$('chartDate').textContent=x?x.t+' 成交后':d+' 日终'
}
function show(d,x=null){
 const h=D.daily[d],a=x?intraday(x):h,net=navBasis&&!x,den=net?a.nav:a.gross,ref=D.daily[baseline],atEnd=d===firstDay||d==='__SEED_END__'||h.flex;
 const isEstimate=h.rows.some(r=>r[4]==='期权估算'||(r[4]==='沿用前值'&&r[0].includes(' ')));

 $('date').value=d;$('asof').textContent=x?x.t+' 成交后':d+' 日终';$('miniDate').textContent=x?dayText(d)+' '+x.t.slice(11):dayText(d)+' 日终';
 $('basis').disabled=!!x;$('basis').value=net?'nav':'gross';
 $('history').setAttribute('aria-valuetext',d);$('history').setAttribute('aria-valuenow',days.indexOf(d));$('history').setAttribute('aria-valuemax',days.length-1);
 $('backDay').disabled=d===firstDay;$('fwdDay').disabled=d===lastDay;
 const metric=(s,v,c='')=>'<div><small>'+s+'</small><b class="'+c+'">'+v+'</b></div>';
 $('summaryDaily').innerHTML=metric('累计损益'+(atEnd?'':' · 估算'),signed(h.pnl),tone(h.pnl))+metric('日终净资产'+(atEnd?'':' · 估算'),dollar(h.nav))+metric(x?'成交后证券总额 · 参考':'证券市值绝对值'+(isEstimate?' · 估算':''),dollar(a.gross))+metric('日终现金净额',dollar(h.cash),h.cash<0?'S':'')+metric('资金流调整后回撤 · 估算',pct(h.dd),h.dd<0?'S':'');
 const share=(r,h=a)=>weight(h,r,net),group=a.group.slice().sort((l,r)=>Math.abs(share(r))-Math.abs(share(l)));
 const line=(r)=>{
 const prev=ref?.group.find(j=>j.k===r.k),w=share(r);
 const more=ref?'<small>'+delta(w-(prev?share(prev,ref):0))+'</small>':'';
 return '<button data-s="'+r.k+'" title="查看 '+r.k+' 日线"><i style="background:'+colors[r.k]+'"></i><span><strong>'+r.k+'</strong><small>'+[r.shares?fmt(r.shares)+' 股':'',r.opt?fmt(r.opt)+' 张':''].filter(Boolean).join(' · ')+'</small></span><b>'+pct(w)+more+'</b><em><span style="width:'+Math.min(Math.abs(w),100)+'%;background:'+colors[r.k]+'"></span></em></button>'
 };
 $('miniList').innerHTML=group.map(line).join('')+(net?'<div class="between"><small>现金与应计净额</small><span>'+pct((h.nav-group.reduce((s,r)=>s+r.net,0))/h.nav*100)+'</span></div>':'')||'<small>空仓</small>';
 $('count').textContent=group.length+' 个标的 · '+a.rows.length+' 项持仓';
 $('note').textContent=(x?'成交后数量按报表还原，占比按前日估值与当日最近成交价估算。上图和净资产按日终显示。':(preview?'预览 '+d+'，点击锁定。':'拖动竖线或用方向键切换日期。')+(isEstimate?' 本日含估算期权。':''))+(ref?' 对比 '+baseline+'，pp 表示百分点。':'')+($('account').classList.contains('expanded')?' 按 Esc 退出放大。':' 点击持仓查看对应 K 线。');
 $('weightHeader').textContent=net?'净资产占比':'证券占比';$('deltaHeader').textContent=ref?'较 '+dayText(baseline)+' 变化':'';
 const old=Object.fromEntries((ref?.rows||[]).map(r=>[r[0],r[3]]));
 const merged=a.rows.concat(Object.keys(old).filter(n=>!a.rows.some(r=>r[0]===n)).map(n=>[n,0,null,0,'已清仓'])).sort((l,r)=>Math.abs(r[3])-Math.abs(l[3]));
 $('holdings').innerHTML=merged.map(([n,q,m,v,src])=>{
 const w=net?v/den*100:Math.abs(v)/(den||1)*100,prev=ref?(net?(old[n]||0)/ref.nav:Math.abs(old[n]||0)/(ref.gross||1))*100:0;
 return '<tr data-s="'+base(n)+'"><td><i style="background:'+colors[base(n)]+'"></i>'+n+'</td><td class="'+(q<0?'S':'')+'">'+fmt(q)+'</td><td>'+fmt(m)+'</td><td class="'+(src.includes('估算')?'E':'dim')+'">'+src+'</td><td>'+money(v)+'</td><td>'+pct(w)+'</td><td>'+(ref?delta(w-prev):'<div class="bar"><div style="width:'+Math.min(100,Math.abs(w))+'%;background:'+colors[base(n)]+'"></div></div>')+'</td></tr>'
 }).join('')||'<tr><td colspan="7">空仓</td></tr>';
 $('valuation').textContent=(net?'市值除以账户日终净资产，保留正负号，融资时多头合计可超过 100%。':'按各证券市值绝对值占比计算，不含现金。')+(x?' 盘中价格仅供参考。':'')+' 期权按每张 100 股换算。';
 updateCursor(d)
}
function calcScale(){
 const map=new Map();for(const d of days){
 const i=new Date(d).getUTCDay(),start=Date.parse(d)-(i+6)%7*86400000;
 map.set(gran==='day'?d:gran==='week'?start:d.slice(0,7),d)}
 scaleDays=[...map.values()]
}
function neighbor(d,step){return step<0?scaleDays.filter(t=>t<d).at(-1)||firstDay:scaleDays.find(t=>t>d)||lastDay}
let histX,navY,histWidth,axisLeft=12;
let lowerMode='cash',cashY;
const signed=v=>(v>0?'+':'')+dollar(v),tone=v=>v>0?'B':v<0?'S':'';
function cashChart(series,l,r,start,bottom,step,grid){
 const values=days.flatMap(d=>{const h=D.daily[d];return h.funding?[h.funding.positive,h.funding.negative]:[h.cash]});
 const hi=Math.max(0,...values),lo=Math.min(0,...values);
 const raw=Math.max(1,(hi-lo)/4),power=10**Math.floor(Math.log10(raw));
 const tick=power*[1,2,2.5,5,10].find(v=>v*power>=raw);
 const ceiling=Math.max(tick,Math.ceil(hi/tick)*tick),floor=Math.min(-tick,Math.floor(lo/tick)*tick);
 cashY=v=>bottom-(bottom-start)*(v-floor)/(ceiling-floor);
 const zero=cashY(0);
 let svg='';
 for(let v=floor;v<=ceiling;v+=tick)svg+=grid(cashY(v),Math.abs(v)>=1000?+(v/1000).toFixed(2)+'k':String(v));
 // Keep both signs visible on the same date. A missing split is a gap, never a zero.
 for(const [key,color] of [['positive',C.B],['negative',C.S],['net','#a5c6ff']]){
   let area='',edge='',active=false;
   for(let i=0;i<=series.length;i++){
     const h=series[i],v=key==='net'?(h?.funding?null:h?.cash):h?.funding?.[key];
     if(!Number.isFinite(v)||!v){
       if(active)area+='V'+zero+'Z';
       active=false;continue
     }
     const x=l+i*step,y=cashY(v),next=x+step;
     area+=(active?'V'+y:'M'+x+' '+zero+'V'+y)+'H'+next;
     edge+=(active?'V'+y:'M'+x+' '+y)+'H'+next;
     active=true
   }
   if(area)svg+='<path d="'+area+'" fill="'+color+'" opacity=".32"/><path data-cash="'+key+'" d="'+edge+'" fill="none" stroke="'+color+'" stroke-width="1.45"/>';
 }
 return svg+'<path d="M'+l+' '+zero+'H'+r+'" stroke="#99b3c4" stroke-width="1.15"/>'
}
function showFunding(d,h){
 const cash=lowerMode==='cash',f=h.funding;
 $('funding').hidden=!cash;
 if(!cash){$('lowerRead').innerHTML='<span>按标的合并正股与期权</span>';return}
 const source=h.flex===false?'沿用前值':f?.source==='estimate'||(!f&&!h.flex)?'估算':'账单';
 const line=(title,v,c='')=>'<div class="'+c+'"><span>'+title+'</span><b class="'+tone(v)+'">'+(v==null?'—':dollar(v))+'</b></div>';
 const label=f?'现金负余额':'净现金';
 const value=f?f.negative:h.cash;
 const ratio=h.nav>0?pct(Math.abs(value)/h.nav*100):'—';
 $('lowerRead').innerHTML=label+'<span>绝对值</span> / 净资产<b class="'+tone(value)+'">'+ratio+'</b>';
 $('funding').innerHTML='<div><h2>日终资金</h2><span class="source">'+dayText(d)+' · '+source+'</span></div>'+
    line('现金正余额',f?.positive)+line('现金负余额',f?.negative)+line('净现金',h.cash,'balance')+
    (f?.settled!=null?line('已结算净现金',f.settled):'')+
    '<p>'+(f?'按账户分区及币种折算为美元。负余额不等于实际计息借款。':'当日仅有净额，未提供正负余额拆分。')+'</p>';
 const legend=(color,title,v)=>'<span><i style="background:'+color+'"></i>'+title+' <b style="color:'+color+'">'+dollar(v)+'</b></span>';
 $('legend2').innerHTML=(f?legend(C.B,'现金正余额',f.positive)+legend(C.S,'现金负余额',f.negative):legend('#a5c6ff','仅净额',h.cash))+
   '<span class="cashNote">日终 · USD · '+source+(f?'　净现金 '+dollar(h.cash):'')+'</span>'+
   (days.some(t=>!D.daily[t].funding)&&f?'<span>蓝色为仅有净额的日期</span>':'');
 for(const id of ['positive','negative','net']){
   const v=id==='net'?(f?null:h.cash):f?.[id],dot=$('cash-'+id);
   dot.setAttribute('visibility',Number.isFinite(v)&&v!==0?'visible':'hidden');
   dot.setAttribute('cy',cashY(v||0))
 }
}
$('lowerTools').onclick=e=>{
 const mode=e.target.dataset.layer;if(!mode)return;
 lowerMode=mode;
 for(const btn of $('lowerTools').querySelectorAll('button')){
   btn.classList.toggle('on',btn.dataset.layer===mode);btn.setAttribute('aria-pressed',String(btn.dataset.layer===mode))
 }
 drawHistory()
};
function drawHistory(){
 calcScale();
 const el=$('history'),w=el.clientWidth,h=el.clientHeight,l=axisLeft,r=w-51,n=scaleDays.length,step=(r-l)/n,bottom=h-27,start=h*.58,top=37,end=start-54;
 histWidth=r-l;
 const X=i=>l+(i+.5)*step;histX=d=>X(Math.max(0,scaleDays.findIndex(t=>t>=d)));
 const S=scaleDays.map(d=>D.daily[d]),compare=viewMode==='ret',dd=viewMode==='dd',pnl=viewMode==='pnl';
 const qqq=d=>qqqDaily[d];
 const metric=d=>D.daily[d][viewMode];
 const stepY=compare||dd?10:10000;
 const domain=days.map(metric).concat(compare&&baseQ?days.map(qqq):[]);
 const min=Math.floor(Math.min(...domain)/stepY)*stepY,max=Math.max(min+stepY,Math.ceil(Math.max(...domain)/stepY)*stepY);
 navY=v=>end-(v-min)/(max-min)*(end-top);
 const text=(x,y,t,c='#93a9bb',a='start')=>'<text x="'+x+'" y="'+y+'" fill="'+c+'" font-size="'+(w<500?11.5:13)+'" text-anchor="'+a+'">'+t+'</text>';
 const grid=(y,t)=>'<path d="M'+l+' '+y+'H'+r+'" stroke="#30404d" stroke-dasharray="2 3"/>'+text(r+6,y+4,t);
 let g='<defs><linearGradient id="fillNav" x1="0" x2="0" y1="0" y2="1"><stop stop-color="#5db2ef" stop-opacity=".24"/><stop offset="1" stop-color="#5db2ef" stop-opacity=".01"/></linearGradient></defs>'+text(l,17,'日终净资产 · USD （估算）','#b2c8de');
 if(compare||dd||pnl)g=g.replace('日终净资产 · USD （估算）',pnl?'累计损益 · USD':dd?'回撤 · 估算':baseQ?'收益率 · 估算 / QQQ 股价':'收益率 · 估算');
 for(let v=min;v<=max;v+=stepY)g+=grid(navY(v),compare||dd?v+'%':v===0?'0':v/1000+'k');
 const path=scaleDays.map((d,i)=>(i?'L':'M')+X(i)+' '+navY(metric(d))).join('');
 if(pnl){
   const zero=navY(0);
   g+='<path d="M'+l+' '+zero+'H'+r+'" stroke="#829bab" stroke-dasharray="5 4"/>';
   for(const [id,y,height,color] of [['gain',0,zero,C.B],['loss',zero,end-zero+3,C.S]]){
     g+='<defs><clipPath id="'+id+'"><rect width="'+w+'" y="'+y+'" height="'+height+'"/></clipPath></defs>'+
       '<g clip-path="url(#'+id+')"><path d="'+path+'V'+zero+'H'+X(0)+'Z" fill="'+color+'" opacity=".115"/>'+
       '<path d="'+path+'" fill="none" stroke="'+color+'" stroke-width="2.4" stroke-linejoin="round"/></g>';
   }
 }else g+='<path d="'+path+'V'+(dd?top:end)+'H'+X(0)+'Z" fill="'+(dd?'#50313f':'url(#fillNav)')+'"/><path d="'+path+'" stroke="'+(dd?'#f693a2':'#83bcf5')+'" stroke-width="2" fill="none"/>';
 if(compare&&baseQ)g+='<path d="'+scaleDays.map((d,i)=>(i?'L':'M')+X(i)+' '+navY(qqq(d))).join('')+'" fill="none" stroke="#f4bf75" stroke-width="1.6"/>';
 let prev=-100,month='';
 S.forEach((s,i)=>{
  let y=bottom;
  if(lowerMode==='stocks')for(const k of ranked){const a=s.group.find(t=>t.k===k);if(!a||!s.gross)continue;
   const bh=a.abs/s.gross*(bottom-start);y-=bh;
   g+='<rect x="'+(l+i*step)+'" y="'+y+'" width="'+step+'" height="'+bh+'" shape-rendering="crispEdges" fill="'+colors[k]+'" opacity=".9"/>'
  }
  let m=scaleDays[i].slice(5,7);
  if(m!==month&&X(i)-prev>38){g+=text(X(i),h-6,m==='01'?scaleDays[i].slice(0,4):Number(m)+'月','#98acbc',i?'middle':'start');prev=X(i)}month=m
 });
 if(lowerMode==='cash')g+=cashChart(S,l,r,start,bottom,step,grid);
 else for(const i of [0,.5,1])g+=grid(bottom-(bottom-start)*i,100*i+'%');
 const cursorPath='M0 23V'+end+'M0 '+start+'V'+bottom;
 if(baseline)g+='<path transform="translate('+histX(baseline)+' 0)" d="'+cursorPath+'" stroke="#ffd88f" stroke-width="2" stroke-dasharray="4 3"/>';
 g+='<g id="needle"><path d="'+cursorPath+'" stroke="#ffffff" stroke-width="1.4"/><circle id="bubble" r="4" fill="#fff" stroke="#367bb1" stroke-width="2"/><g id="badge"><rect width="80" height="20" rx="4" fill="#d5e9f9"/><text id="badgeText" x="40" y="14" text-anchor="middle" fill="#121e2a" font-size="12"/></g></g>';
 $('historyChart').innerHTML=g;
 if(lowerMode==='cash')$('needle').insertAdjacentHTML('beforeend',[['positive',C.B],['negative',C.S],['net','#a5c6ff']].map(([id,c])=>'<circle id="cash-'+id+'" r="4" fill="'+c+'" stroke="#10171e" stroke-width="1.4"/>').join(''));
 $('legend2').innerHTML=ranked.slice(0,w<580?5:10).map(k=>'<span><i style="background:'+colors[k]+'"></i>'+k+'</span>').join('')+'<span>其余见快照</span>';
 updateCursor(preview?cursorDay:pinned)
}
function updateCursor(d){
 if(!$('needle'))return;
 const x=histX(d);$('needle').setAttribute('transform','translate('+x+' 0)');$('bubble').setAttribute('cy',navY(D.daily[d][viewMode]));$('badgeText').textContent=d;
 const h=D.daily[d];
 if(viewMode==='pnl'){
   const previous=scaleDays.filter(t=>t<d).at(-1)||firstDay;
   const change=Math.round((h.pnl-D.daily[baseline||previous].pnl)*100)/100;
   const label=baseline?'较 '+dayText(baseline):({day:'当日损益',week:'本周损益',month:'本月损益'})[gran];
   $('curveRead').innerHTML=label+' · 估算<b class="'+tone(change)+'">'+signed(change)+'</b>';
   $('bubble').setAttribute('stroke',C[tone(h.pnl)]||'#91b0c5');
 }else $('curveRead').innerHTML=viewMode==='ret'?'<span style="color:#83bcf5">账户 '+pct(h.ret)+'</span>　<span style="color:#f4bf75">QQQ '+(baseQ?pct(qqqDaily[d]):'—')+'</span>':'';
 showFunding(d,h);
 if(lowerMode==='stocks'&&$('account').classList.contains('expanded')){
   $('legend2').innerHTML=h.group.map(a=>'<span><i style="background:'+colors[a.k]+'"></i>'+a.k+' '+pct(weight(h,a,false))+'</span>').join('')||'空仓'
 }
 $('badge').setAttribute('transform','translate('+Math.max(-x,Math.min(-40,histWidth+axisLeft-x-80))+' 1)')
}
const hist=$('history'),qqqDaily={},benchmark=D.bars.QQQ||{};
const baseQ=benchmark[Object.keys(benchmark).filter(d=>d<=firstDay).sort().at(-1)]?.[3];let lastQ=baseQ;
if(baseQ)for(const d of days){lastQ=benchmark[d]?.[3]??lastQ;qqqDaily[d]=(lastQ/baseQ-1)*100}
$('curves').onclick=e=>{if(!e.target.dataset.v)return;viewMode=e.target.dataset.v;for(const b of $('curves').children)b.classList.toggle('on',b.dataset.v===viewMode);drawHistory()};
function enlarge(on){
 $('account').classList.toggle('expanded',on);document.body.classList.toggle('expanded',on);
 $('enlarge').setAttribute('aria-pressed',String(on));$('enlarge').textContent=on?'退出放大':'⛶ 放大';
 $('account').scrollTop=0;preview=false;cursorDay=pinned;drawHistory();show(pinned,instant);
 if(on)hist.focus({preventScroll:true});else $('enlarge').focus({preventScroll:true})
}
$('enlarge').onclick=()=>enlarge(!$('account').classList.contains('expanded'));
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&$('account').classList.contains('expanded'))enlarge(false)});
function atPointer(e){return scaleDays[Math.max(0,Math.min(scaleDays.length-1,Math.floor((e.clientX-hist.getBoundingClientRect().left-axisLeft)/histWidth*scaleDays.length)))]}
hist.onpointermove=e=>{const d=atPointer(e);if(e.buttons===1){pinDate(d);return}if(d!==cursorDay||!preview){preview=true;cursorDay=d;show(d)}};
hist.onpointerleave=()=>{if(preview){preview=false;cursorDay=pinned;show(pinned,instant)}};
hist.onpointerdown=e=>{hist.focus({preventScroll:true});pinDate(atPointer(e))};
function pinDate(d){
 if(!D.daily[d])return;
 snapshot(d+' 23:59:59');followDay(d)
}
function followDay(d){
 if(!dates.length)return;
 if(instant?.sym!==sym){
   for(const b of $('timeline').children)b.classList.remove('active');
   const dayTrades=ev.filter(r=>r.t.startsWith(d)),amount=D.daily[d].group.find(r=>r.k===sym);
   $('info').innerHTML='<div class="between"><b>'+d+'　'+sym+'</b><small>'+dayTrades.length+' 条记录</small></div><p>'+(amount?'日终持仓　'+fmt(amount.shares)+' 股　'+fmt(amount.opt)+' 张期权　·　市值 '+dollar(amount.net):ev[0].k==='F'?'换汇记录按报表时间排列':'日终未持仓')+'</p>';
   const ix=ev.findLastIndex(r=>r.day<=d);selected=ev[Math.max(ix,0)];
   $('prev').disabled=ix<0;$('next').disabled=ix===ev.length-1;
   const b=$('timeline').children[Math.max(ix,0)],tl=$('timeline');
   if(b)tl.scrollTop=b.getBoundingClientRect().top-tl.getBoundingClientRect().top+tl.scrollTop-tl.clientHeight/2+b.offsetHeight/2;
 }
 replayChart.follow(d)
}
$('gran').onclick=e=>{if(!e.target.dataset.g)return;gran=e.target.dataset.g;for(let b of $('gran').children)b.classList.toggle('on',b.dataset.g===gran);drawHistory();pinDate(scaleDays.find(d=>d>=pinned)||lastDay)};
$('backDay').onclick=()=>pinDate(neighbor(pinned,-1));$('fwdDay').onclick=()=>pinDate(neighbor(pinned,1));
$('date').onchange=()=>pinDate($('date').value);$('end').onclick=()=>pinDate(lastDay);
$('basis').onchange=()=>{navBasis=$('basis').value==='nav';show(pinned,instant)};
$('compare').onclick=()=>{baseline=baseline?null:pinned;$('compare').textContent=baseline?'取消对比':'设为对比日';$('compare').classList.toggle('on',!!baseline);drawHistory();show(pinned,instant);if(baseline)expand(true)};
function expand(v){$('positions').hidden=!v;$('detailsBtn').textContent=v?'收起明细 ↑':'展开明细 ↓'}
$('detailsBtn').onclick=()=>expand($('positions').hidden);$('hideDetail').onclick=()=>expand(false);
$('showAccount').onclick=()=>{expand(true);$('account').scrollIntoView()};
$('allocTable').onclick=$('allocSlices').onclick=$('miniList').onclick=$('holdings').onclick=e=>{const b=e.target.closest('[data-s]');if(!b)return;
 if(!names.includes(b.dataset.s)){notify('该标的在报表中没有成交记录');return}
 const allocation=!!b.closest('#allocation');
 const d=allocation?allocDay:pinned,at=allocation?null:instant,s=b.dataset.s;const r=D.records.filter(x=>x.sym===s&&x.t.slice(0,10)<=d).at(-1);
 $('filter').value='';$('scope').value='all';setSymbol(s,r?.i);snapshot(at?.t||d+' 23:59:59',at);followDay(d);$('instrument').scrollIntoView()
};
new ResizeObserver(drawHistory).observe(hist);
drawHistory()
