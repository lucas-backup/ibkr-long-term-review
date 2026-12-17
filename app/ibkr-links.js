const recordMap=new Map(D.records.map(r=>[r.i,r]));
const pairs=D.pairs.map(([i,j,qty])=>({a:recordMap.get(i),b:recordMap.get(j),qty}));
let activePair=null;
const linksByFill=new Map();
for(const pair of pairs)for(const row of [pair.a,pair.b]){
 if(!linksByFill.has(row))linksByFill.set(row,[]);
 linksByFill.get(row).push(pair)
}
function linked(r){return linksByFill.get(r)||[]}
function realized(r){
 if(Number.isFinite(r.realized))return {value:r.realized};
 const close=r.prev*r.qty<0?Math.min(Math.abs(r.prev),Math.abs(r.qty)):0;
 if(!close)return {value:0};
 const exits=linked(r).filter(p=>p.b===r);
 if(r.prior||Math.abs(close-exits.reduce((n,p)=>n+p.qty,0))>1e-7||
    exits.some(p=>p.a.side==='E'||!p.a.price)||r.side==='E'&&!r.code?.includes('Ep'))return {value:null};
 const value=exits.reduce((n,p)=>n+(r.price-p.a.price)*Math.sign(p.a.qty)*p.qty*(r.k==='O'?100:1),0);
 return {value,estimated:true}
}
function pnlText({value,estimated}){
 if(value==null)return '<b class="dim">待核对</b>';
 const amount=Math.abs(value)<.005?0:value;
 return '<b class="'+(tone(amount)||'white')+'">'+(estimated?'≈ ':'')+signed(amount)+'</b>'
}
function drawTimeline(){
 const fx=ev[0].k==='F',results=fx?[]:ev.map(realized);
 $('totals').hidden=fx;
 if(!fx){
   const total=contract?D.contractPnl?.[contract]:D.pnl[sym];
   const open=Object.entries(D.unrealized||{}).filter(([name])=>contract?name===contract:base(name)===sym);
   const unreal=D.unrealized?open.reduce((v,[,n])=>v+n,0):null;
   const realizedSum=results.some(p=>p.value==null)?null:results.reduce((v,p)=>v+p.value,0);
   const estimated=results.some(p=>p.estimated);
   $('totals').innerHTML='<div class="between mainPnl"><span>期间总盈亏 · USD</span>'+pnlText({value:total})+'</div>'+
     '<div class="breakdown"><span>累计已实现'+pnlText({value:realizedSum,estimated})+'</span><span>期末未实现'+pnlText({value:unreal})+'</span></div>'+
     '<details><summary>全账期 · '+(estimated?'≈ 为税费前估算':'盈亏口径')+'</summary>总盈亏取 IBKR 按市值计算的期间损益，包含期初浮盈浮亏的变动和费用，不一定等于已实现与期末未实现之和。已实现优先使用 IBKR 成交记录。≈ 按同合约先进先出估算，资料不足标为待核对。框选只改变图表视野。</details>'
 }
 $('timeline').innerHTML=ev.map((x,j)=>'<button class="'+x.side+'" data-j="'+j+'"><div class="between"><small>'+x.t+'</small><b class="action">'+(x.k==='O'||x.side==='E'?'':x.side==='B'?'买 · ':'卖 · ')+x.act+'</b></div><div class="white">'+x.name+'　'+fmt(Math.abs(x.qty))+' '+unit(x)+' '+cost(x)+'</div>'+
  (fx?'':'<div class="result"><span>持仓 '+fmt(x.prev)+' → '+fmt(x.post)+'</span><span>已实现 '+pnlText(results[j])+'</span></div>')+'</button>').join('')
}
function opposite(p,r){return p.a===r?p.b:p.a}
function linkInfo(r){
 if(!r||r.k==='F')return '';
 const links=linked(r);
 const jumps=links.map(p=>{
   const mate=opposite(p,r);
   const days=(Date.parse(p.b.day)-Date.parse(p.a.day))/86400000;
   return '<button data-mate="'+mate.i+'" title="'+mate.t+' '+desc(mate)+'">'+(p.a===r?'→ ':'← ')+dayText(mate.day)+' '+mate.t.slice(11,16)+' <b class="'+mate.side+'">'+mate.act+'</b> '+fmt(p.qty)+unit(r)+' '+cost(mate)+' · '+(days?days+' 天':'日内')+'</button>'
 });
 if(r.prior)jumps.push('<small>期初仓位 '+fmt(r.prior)+unit(r)+' · 无开仓记录</small>');
 if(r.unclosed)jumps.push('<small>期末未平 '+fmt(r.unclosed)+unit(r)+'</small>');
 return jumps.length?'<div class="pairLinks"><span>开平配对</span>'+jumps.join('')+'</div>':''
}
$('info').addEventListener('click',e=>{
 const b=e.target.closest('[data-mate]');if(!b)return;
 const j=ev.findIndex(r=>r.i===+b.dataset.mate);
 if(j>=0)choose(j,instant)
});
// Replay only: opening inventory, transfers, exercises and FX have no comparable fill pair.
function pairResult(r){
 if(r.k==='F'||r.side==='E')return '';
 const matched=linked(r).filter(p=>p.a.side!=='E'&&p.b.side!=='E'&&p.a.price>0&&p.b.price>0);
 const qty=matched.reduce((n,p)=>n+p.qty,0);
 const pnl=matched.reduce((n,p)=>n+(p.b.price-p.a.price)*Math.sign(p.a.qty)*p.qty*(r.k==='O'?100:1),0);
 const result=qty?'配对 '+fmt(qty)+unit(r)+' · 税费前 <b class="'+tone(pnl)+'">'+signed(pnl)+'</b>':'';
 const notes=[result,r.prior?'期初仓位无开仓价':'',r.unclosed?'尚未平仓':''].filter(Boolean);
 return notes.length?'<div class="dim">'+notes.join(' · ')+'</div>':''
}
