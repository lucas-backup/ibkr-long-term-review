const recordMap=new Map(D.records.map(r=>[r.i,r]));
const pairs=D.pairs.map(([i,j,qty])=>({a:recordMap.get(i),b:recordMap.get(j),qty}));
let activePair=null;
function linked(r){return pairs.filter(p=>p.a===r||p.b===r)}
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
