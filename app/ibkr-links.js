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
   return '<button data-mate="'+mate.i+'" title="'+mate.t+' '+desc(mate)+'">'+(p.a===r?'→ ':'← ')+dayText(mate.day)+' '+mate.t.slice(11,16)+' <b class="'+mate.side+'">'+mate.act+'</b> '+fmt(p.qty)+unit(r)+' '+cost(mate)+'</button>'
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
function tradeMarkers(H){
 const current=instant===selected?selected:null,mode=$('lines').value;
 const point=new Map(dots.map(d=>[d.r,d]));
 const groups=new Map();
 for(const {r,y} of dots){
   const key=r.day+r.side;
   if(!groups.has(key))groups.set(key,{x:px(r.day),y,side:r.side,day:r.day,rows:[]});
   const g=groups.get(key);
   g.rows.push(r);
   g.y=r.side==='B'?Math.max(g.y,y):Math.min(g.y,y);
 }
 const mate=current&&activePair&&mode!=='off'?opposite(activePair,current):null;
 const visiblePairs=mode==='all'?pairs:mate?[activePair]:[];
 const edges=visiblePairs.filter(p=>point.has(p.a)&&point.has(p.b));
 const focused=edges.includes(activePair)&&!!mate;
 let paths='',pins='';
 for(const p of edges.sort((a,b)=>Number(a===activePair)-Number(b===activePair))){
   const a=point.get(p.a),b=point.get(p.b),active=focused&&p===activePair;
   const color=active?'#ffdc91':p.a.k==='O'?'#c6a5ff':'#96caff';
   paths+='<line class="tradeLink'+(active?' highlighted':'')+'" data-open="'+p.a.i+'" data-close="'+p.b.i+'" x1="'+a.x+'" y1="'+a.y+'" x2="'+b.x+'" y2="'+b.y+'" stroke="'+color+'" stroke-width="'+(active?1.9:1.15)+'" opacity="'+(active?1:.58)+'" '+(p.a.k==='O'?'stroke-dasharray="4 3"':'')+'/>';
 }
 // One marker per side per day. Keep the exact fills on the ends of the line.
 markersBySide=[...groups.values()];
 for(const g of markersBySide){
   const buy=g.side==='B',event=g.side==='E',bar=bars[g.day],dir=buy?1:-1;
   if(bar)g.y=buy?Math.max(g.y,py(bar[2])):Math.min(g.y,py(bar[1]));
   g.y=Math.max(8,Math.min(H+23,g.y+dir*13));
   g.selected=g.rows.includes(current);
   g.active=g.selected||g.rows.includes(mate);
 }
 const placed=[];
 markersBySide.sort((a,b)=>Number(b.active)-Number(a.active)||Number(b.selected)-Number(a.selected));
 for(const g of markersBySide){
   const dir=g.side==='B'?1:-1;
   for(let i=0;i<4&&placed.some(o=>Math.abs(o.x-g.x)<13&&Math.abs(o.y-g.y)<14);i++){
     const next=g.y+dir*15;
     if(next<7||next>H+24)break;
     g.y=next;
   }
   placed.push(g);
   const shape=g.side==='E'?'M0 -5 L5 0 L0 5 L-5 0 Z':g.side==='B'?'M0 -6 L6 5 L-6 5 Z':'M0 6 L6 -5 L-6 -5 Z';
   pins+='<g class="tradeMarker" data-day="'+g.day+'" data-side="'+g.side+'" transform="translate('+g.x+' '+g.y+')" opacity="'+(g.active?1:.83)+'"><circle r="7" fill="transparent"/><path d="'+shape+'" fill="'+C[g.side]+'" stroke="#0b141b" stroke-width="1.1" transform="scale('+(g.active?1.2:1)+')"/></g>';
 }
 for(const r of [current,mate]){
   const dot=point.get(r);
   if(dot)pins+='<circle cx="'+dot.x+'" cy="'+dot.y+'" r="3.7" fill="#111a22" stroke="#ffdc91" stroke-width="1.9"/>';
 }
 for(const b of $('timeline').children)b.classList.toggle('paired',ev[+b.dataset.j]===mate);
 for(const b of $('info').querySelectorAll('[data-mate]'))b.classList.toggle('paired',+b.dataset.mate===mate?.i);
 return paths+pins
}
$('lines').onchange=()=>draw();
