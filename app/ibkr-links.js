const recordMap=new Map(D.records.map(r=>[r.i,r]));
const pairs=D.pairs.map(([i,j,qty])=>({a:recordMap.get(i),b:recordMap.get(j),qty}));
let markersBySide=[],activePair=null;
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
// A fill stays on its real price. Badges sit outside the wick and share a hit target per side.
function tradeMarkers(H){
 const current=instant===selected?selected:null;
 const point=new Map(dots.map(d=>[d.r,d]));
 const groups=new Map();
 for(const {r,y} of dots){
   const key=r.day+r.side,buy=r.side==='B',bar=bars[r.day];
   if(!groups.has(key))groups.set(key,{x:px(r.day),y,side:r.side,day:r.day,rows:[]});
   const g=groups.get(key);
   g.rows.push(r);
   const wick=bar?py(bar[buy?2:1]):y;
   g.y=buy?Math.max(g.y,y,wick):Math.min(g.y,y,wick);
 }
 const mate=current&&activePair?opposite(activePair,current):null;
 let pins='';
 for(const r of [current,mate]){
   const dot=point.get(r);
   if(dot&&r.k!=='O')pins+='<circle cx="'+dot.x+'" cy="'+dot.y+'" r="5" fill="'+C[r.side]+'" stroke="#0a1119" stroke-width="2"/>';
 }
 markersBySide=[...groups.values()];
 for(const g of markersBySide){
   g.selected=g.rows.includes(current);
   g.active=g.selected||g.rows.includes(mate);
 }
 const placed=[];
 markersBySide.sort((a,b)=>Number(b.active)-Number(a.active)||Number(b.selected)-Number(a.selected));
 for(const g of markersBySide){
   const dir=g.side==='B'?1:-1,anchor=g.y,fill=C[g.side];
   g.y=Math.max(12,Math.min(H-4,g.y+dir*19));
   for(let i=0;i<5&&placed.some(o=>Math.abs(o.x-g.x)<19&&Math.abs(o.y-g.y)<20);i++){
     const next=g.y+dir*21;
     if(next<11||next>H-4)break;
     g.y=next;
   }
   placed.push(g);
   const compact=!g.active&&placed.slice(0,-1).some(o=>Math.abs(o.x-g.x)<18&&Math.abs(o.y-g.y)<19);
   const letter=g.side==='E'?'◆':g.side;
   pins+='<g class="tradeMarker" data-day="'+g.day+'" data-side="'+g.side+'" transform="translate('+g.x+' '+g.y+')" opacity="'+(g.active?1:mate ? .67 : .94)+'">';
   if(compact)pins+='<circle r="3" fill="'+fill+'"/>';
   else{
     pins+='<path d="M0 '+(-dir*8)+' V'+(anchor-g.y+dir*3)+'" stroke="'+fill+'" opacity=".7"/>';
     pins+='<rect x="-8" y="-8" width="16" height="16" rx="5" stroke="'+(g.active?'#edf6ff':fill)+'" stroke-width="'+(g.active?1.6:1)+'" fill="'+(g.active?fill:'#101b25')+'"/>';
     pins+='<text y="3.8" font-size="11" text-anchor="middle" font-weight="700" fill="'+(g.active?'#07141b':fill)+'">'+letter+'</text>';
   }
   pins+='</g>';
 }
 for(const b of $('timeline').children)b.classList.toggle('paired',ev[+b.dataset.j]===mate);
 for(const b of $('info').querySelectorAll('[data-mate]'))b.classList.toggle('paired',+b.dataset.mate===mate?.i);
 return pins
}
