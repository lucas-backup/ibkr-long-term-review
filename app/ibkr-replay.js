// The chart owns scrolling, scaling, crosshairs and both panes. All dates are
// exchange session labels, never browser-local conversions of execution times.
function createReplayChart(){
 const TV=LightweightCharts,plot=$('plot'),tip=$('tip');
 const chart=TV.createChart($('tvChart'),{
   autoSize:true,
   layout:{background:{color:'#11181f'},textColor:'#97abbc',fontSize:11,
           panes:{separatorColor:'#2b3945',enableResize:false}},
   grid:{vertLines:{color:'#1a242e'},horzLines:{color:'#1e2a34'}},
   crosshair:{mode:TV.CrosshairMode.Normal,vertLine:{color:'#869bad'},horzLine:{color:'#869bad'}},
   rightPriceScale:{borderColor:'#293743',scaleMargins:{top:.14,bottom:.15}},
   timeScale:{borderColor:'#293743',minBarSpacing:.4,lockVisibleTimeRangeOnResize:true},
   localization:{locale:'zh-CN',dateFormat:'yyyy-MM-dd'},
   handleScroll:{vertTouchDrag:false},handleScale:{mouseWheel:true,pinch:true}
 });
 const time=chart.timeScale();
 const candles=chart.addSeries(TV.CandlestickSeries,{
   upColor:'#35b59e',downColor:'#ef6c7e',borderVisible:false,
   wickUpColor:'#58c7ae',wickDownColor:'#ef8190',priceLineVisible:false
 });
 // Include off-session executions in autoscaling, without inventing candles
 // for days without market data or plotting option premiums as stock prices.
 const bounds=Array.from({length:2},()=>chart.addSeries(TV.LineSeries,{
   lineVisible:false,pointMarkersVisible:false,crosshairMarkerVisible:false,
   lastValueVisible:false,priceLineVisible:false
 }));
 const holding=chart.addSeries(TV.AreaSeries,{
   lineType:TV.LineType.WithSteps,lineWidth:2,lineColor:'#80b6e9',
   topColor:'#538fca55',bottomColor:'#538fca08',priceLineVisible:false,
   lastValueVisible:false,priceFormat:{type:'custom',minMove:.0001,formatter:v=>fmt(v)},
   autoscaleInfoProvider:original=>{
     const info=original();
     if(info?.priceRange){
       info.priceRange.minValue=Math.min(0,info.priceRange.minValue);
       info.priceRange.maxValue=Math.max(0,info.priceRange.maxValue);
       if(!info.priceRange.minValue&&!info.priceRange.maxValue)info.priceRange.maxValue=1;
     }
     return info
   }
 },1);
 const [main,lower]=chart.panes();
 main.setStretchFactor(3.6);
 holding.priceScale().applyOptions({scaleMargins:{top:.34,bottom:.15}});
 let leg,fx,focus,mate,options,visiblePairs=[],groups=[],targets=[],byDay=new Map(),positions=new Map(),redraw;
 const renderer={draw:target=>target.useMediaCoordinateSpace(({context,mediaSize})=>paint(context,mediaSize))};
 const views=[{zOrder:()=>'top',renderer:()=>renderer}];
 main.attachPrimitive({attached:api=>{redraw=api.requestUpdate},paneViews:()=>views});

 function load(){
   arm(false);historyViews.length=0;undo.hidden=true;
   options=ev.some(r=>r.k==='O');
   const rows=new Set(ev);
   visiblePairs=pairs.filter(p=>rows.has(p.a)&&rows.has(p.b));
   leg=null;fx=ev[0].k==='F';targets=[];byDay=new Map();
   const map=new Map();
   for(const r of ev){
     if(!byDay.has(r.day))byDay.set(r.day,[]);
     byDay.get(r.day).push(r);
     const opt=r.k==='O',key=r.day+r.side+opt;
     if(!map.has(key))map.set(key,{day:r.day,side:r.side,opt,rows:[]});
     map.get(key).rows.push(r)
   }
   groups=[...map.values()].sort((a,b)=>a.day.localeCompare(b.day));
   for(const g of groups)g.price=g.rows.reduce((v,r)=>v+r.plot*Math.abs(r.qty),0)/g.rows.reduce((v,r)=>v+Math.abs(r.qty),0);
   candles.priceScale().applyOptions({scaleMargins:{top:.14,bottom:options ? .32 : .15}});
   const precision=fx?5:2;
   const priceFormat={type:'price',precision,minMove:10**-precision};
   candles.applyOptions({priceFormat});
   candles.setData(dates.map(time=>{
     if(!bars[time])return {time};
     const [open,high,low,close]=bars[time];return {time,open,high,low,close}
   }));
   bounds.forEach((series,i)=>{
     series.applyOptions({priceFormat});
     series.setData(dates.map(time=>{
       const prices=(byDay.get(time)||[]).filter(r=>r.k!=='O').map(r=>r.plot);
       return prices.length?{time,value:i?Math.max(...prices):Math.min(...prices)}:{time}
     }))
   });
   lower.setVisible(!fx);
   $('positionRead').hidden=fx;
   candles.priceScale().applyOptions({autoScale:true});
 }
 function updateHolding(){
   const name=contract||(selected.k==='O'?selected.name:sym);
   if(name===leg)return;
   leg=name;positions=new Map();
   const moves=allEvents.filter(r=>r.name===leg);
   let qty=Number(D.initial[leg]||0),j=0;
   holding.setData(fx?[]:dates.map(time=>{
     if(time>lastDay)return {time};
     while(j<moves.length&&moves[j].t.slice(0,10)<=time)qty=moves[j++].post;
     positions.set(time,qty);
     return {time,value:qty}
   }));
   holding.priceScale().applyOptions({autoScale:true})
 }
 function read(day){
   const b=bars[day],color=b&&b[3]>=b[0]?'B':'S';
   $('quoteRead').innerHTML='<span>'+day+(day>lastDay?' · 仅行情':'')+'</span>'+
     (b?b.map((v,i)=>'<span>'+'开高低收'[i]+' <b class="'+color+'">'+fmt(v,fx?5:4)+'</b></span>').join(''):'<span>暂无日线</span>');
   $('positionRead').textContent=leg+' · 日终持仓  '+(positions.has(day)?fmt(positions.get(day))+(leg===sym?' 股':' 张'):'待出账')
 }
 function follow(day){
   const n=dates.findLastIndex(t=>t<=day);
   focus=dates[n];
   const current=instant===selected?selected:null;
   mate=current&&activePair?opposite(activePair,current):null;
   for(const b of $('timeline').children)b.classList.toggle('paired',timelineButtons.get(mate)===b);
   for(const b of $('info').querySelectorAll('[data-mate]'))b.classList.toggle('paired',+b.dataset.mate===mate?.i);
   updateHolding();
   const view=time.getVisibleLogicalRange();
   if(view&&n>=0&&(n<view.from||n>view.to))center(n,view.to-view.from);
   tip.style.display='none';read(focus||dates.at(-1));redraw()
 }
 function center(index,width){
   width=Math.max(1,Math.min(dates.length+1,width));
   const margin=width>dates.length ? 1 : .5;
   const from=Math.max(-margin,Math.min(index-width/2,dates.length-1+margin-width));
   time.setVisibleLogicalRange({from,to:from+width})
 }
 function zoom(inward){
   arm(false);
   const {from,to}=time.getVisibleLogicalRange();
   center((from+to)/2,(to-from)*(inward ? .68 : 1.48));markRange('')
 }
 function markRange(mode){
   $('tradeRange').classList.toggle('on',mode==='trade');
   $('annual').classList.toggle('on',mode==='year')
 }
 function range(mode){
   arm(false);historyViews.length=0;undo.hidden=true;
   const trade=mode==='trade';
   const left=trade?Math.max(0,dates.indexOf(ev[0].day)-12):0;
   const right=trade&&!ev.some(r=>r.unclosed)?Math.min(dates.length-1,dates.indexOf(ev.at(-1).day)+12):dates.length-1;
   time.setVisibleLogicalRange({from:left-1,to:Math.max(left+3,right+1)});
   candles.priceScale().applyOptions({autoScale:true});
   markRange(mode);showDates(time.getVisibleLogicalRange())
 }
 plot.addEventListener('wheel',()=>markRange(''),{passive:true});
 plot.addEventListener('pointermove',e=>{if(e.buttons)markRange('')});

 // Capture only explicit horizontal range gestures. The chart keeps native pan and pinch.
 const layer=$('rangeLayer'),band=$('rangeBand'),brush=$('brush'),undo=$('undoRange');
 const historyViews=[];
 let drag=null,armed=false;
 function sizeLayer(){
   layer.style.width=chart.paneSize().width+'px';
   layer.style.height=main.getHeight()+lower.getHeight()+'px'
 }
 function arm(on){
   drag=null;armed=on;layer.hidden=!on;band.hidden=true;
   brush.setAttribute('aria-pressed',String(on));
   if(on){
     sizeLayer();tip.style.display='none';$('rangeLabel').textContent='横向拖选日期，松开放大'
   }
 }
 function extent(from,to){
   return [Math.max(0,Math.ceil(from)),Math.min(dates.length-1,Math.floor(to))]
 }
 function showDates(v){
   if(!v||!dates.length)return;
   const [a,b]=extent(v.from,v.to);
   $('visibleDates').textContent=b<a?'当前视野无数据':dates[a]+' — '+dates[b]+'　·　'+(b-a+1)+' 个交易日'
 }
 time.subscribeVisibleLogicalRangeChange(showDates);
 brush.onclick=()=>arm(!armed);
 document.addEventListener('keydown',e=>{if(e.key==='Escape')arm(false)});
 undo.onclick=()=>{
   arm(false);
   if(historyViews.length)time.setVisibleLogicalRange(historyViews.pop());
   undo.hidden=!historyViews.length;markRange('')
 };
 function inPlot(e){
   const r=plot.getBoundingClientRect();
   return {x:Math.min(chart.paneSize().width,Math.max(0,e.clientX-r.left)),y:e.clientY-r.top}
 }
 function dragExtent(x){
   const lo=time.coordinateToLogical(Math.min(drag.x,x)),hi=time.coordinateToLogical(Math.max(drag.x,x));
   if(lo==null||hi==null)return [0,-1];
   return extent(lo-.5,hi+.5)
 }
 plot.addEventListener('pointerdown',e=>{
   if(!armed&&!e.shiftKey)return;
   if(!e.isPrimary||e.button!==0||!dates.length)return;
   const {x,y}=inPlot(e);
   if(x<=0||x>=chart.paneSize().width||y<0||y>main.getHeight()+lower.getHeight())return;
   e.preventDefault();e.stopImmediatePropagation();press=null;
   arm(true);drag={x,id:e.pointerId};plot.setPointerCapture(e.pointerId)
 },true);
 plot.addEventListener('pointermove',e=>{
   if(!drag||drag.id!==e.pointerId)return;
   e.stopImmediatePropagation();
   const {x}=inPlot(e),[a,b]=dragExtent(x);
   band.hidden=false;band.style.left=Math.min(x,drag.x)+'px';band.style.width=Math.abs(x-drag.x)+'px';
   $('rangeLabel').textContent=b<a?'请选择图中日期':dates[a]+' — '+dates[b]+' · '+(b-a+1)+' 日'
 },true);
 plot.addEventListener('pointerup',e=>{
   if(!drag||drag.id!==e.pointerId)return;
   e.preventDefault();e.stopImmediatePropagation();
   const {x}=inPlot(e),[a,b]=dragExtent(x),distance=Math.abs(x-drag.x);
   arm(false);
   if(distance<6||b<a)return;
   historyViews.push(time.getVisibleLogicalRange());
   if(historyViews.length>20)historyViews.shift();
   undo.hidden=false;
   time.setVisibleLogicalRange({from:a-.5,to:b+.5});
   candles.priceScale().applyOptions({autoScale:true});markRange('')
 },true);
 for(const event of ['pointercancel','lostpointercapture'])plot.addEventListener(event,e=>{
   if(e.pointerId===drag?.id)arm(false)
 });
 $('connections').onchange=()=>redraw();

 // Point coordinates use pane CSS pixels. Keep option premiums off the stock axis.
 const colors={B:'#68baff',S:'#ff7d91',E:'#c8afff'};
 let drawnLinks=0;
 function paint(ctx,{width,height}){
   targets=[];drawnLinks=0;
   $('positionRead').style.top=height+4+'px';
   if(armed)sizeLayer();
   const current=instant===selected?selected:null;
   const priceY=v=>candles.priceToCoordinate(v)??bounds[0].priceToCoordinate(v)??bounds[1].priceToCoordinate(v);
   const railY=height-54;
   const pointFor=new Map(),badges=[];
   ctx.save();
   ctx.lineCap='round';ctx.lineJoin='round';
   ctx.textAlign='center';ctx.textBaseline='middle';ctx.font='bold 10px Verdana,sans-serif';
   function line(x,y,u,v,c,weight=1,dash=[]){
     ctx.strokeStyle=c;ctx.lineWidth=weight;ctx.setLineDash(dash);
     ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(u,v);ctx.stroke();ctx.setLineDash([])
   }
   function dot(x,y,r,fill){
     ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fillStyle=fill;ctx.fill();
     ctx.lineWidth=1.35;ctx.strokeStyle='#0b1620';ctx.stroke()
   }
   if(options){
     ctx.fillStyle='#152230';ctx.fillRect(0,railY,width,54);
     line(0,railY,width,railY,'#324559');
     ctx.fillStyle='#90a8bd';ctx.fillText('期权',19,railY+27)
   }
   const pinnedX=focus&&time.timeToCoordinate(focus);
   if(pinnedX!=null)line(pinnedX,0,pinnedX,height,'#9ab6cc85',1,[3,5]);
   // Collapse only close, same-direction hits when zoomed out. Each fill stays selectable.
   for(const g of groups){
     const x=time.timeToCoordinate(g.day);
     if(x==null)continue;
     const dir=g.side==='B'?1:g.side==='S'?-1:0;
     const selectedFill=g.rows.find(r=>r===current||r===mate);
     const anchor=g.opt?railY+27+dir*3:priceY(selectedFill?.plot??g.price);
     if(anchor==null||!Number.isFinite(anchor))continue;
     for(const r of g.rows){
       const y=g.opt?anchor:priceY(r.plot);
       if(y!=null)pointFor.set(r,{x,y})
     }
     if(x<0||x>width||anchor<0||anchor>height)continue;
     const y=Math.max(10,Math.min(height-10,anchor+dir*9));
     const last=badges.findLast(t=>t.side===g.side&&t.opt===g.opt&&Math.abs(t.x-x)<19&&Math.abs(t.y-y)<18);
     if(last){
       last.rows.push(...g.rows);
       if(g.rows.includes(current)||g.rows.includes(mate)&&!last.rows.includes(current)){
         last.origin=x;last.x=Math.min(width-10,Math.max(10,x));last.anchor=anchor;last.y=y
       }
       continue
     }
     badges.push({...g,rows:[...g.rows],x:Math.min(width-10,Math.max(10,x)),y,anchor,dir,origin:x})
   }
   // Short paired strokes may coincide (one order split into many fills).
   const mode=$('connections').value,paths=new Map();
   if(mode!=='off')for(const p of visiblePairs){
     const a=pointFor.get(p.a),b=pointFor.get(p.b);
     if(!a||!b||a.x<0&&b.x<0||a.x>width&&b.x>width)continue;
     const key=[a.x,a.y,b.x,b.y].map(Math.round).join('/');
     const active=current===p.a||current===p.b;
     const primary=!!current&&p===activePair;
     const old=paths.get(key);
     if(!old||primary||active&&!old.active)paths.set(key,{a,b,active,primary})
   }
   const dense=paths.size>Math.max(2,Math.floor(width/103))||badges.length>width/26;
   const light=mode==='focus'||mode==='auto'&&dense;
   const links=[...paths.values()].filter(p=>!light||p.active);
   if(!current&&mode==='auto'&&dense){
     // Keep separated trades in view while suppressing crossing paths.
     const candidates=[...paths.values()].reverse().filter(p=>p.a.x>=0&&p.b.x<=width);
     for(const p of candidates){
       if(links.length>=Math.max(2,Math.floor(width/115)))break;
       if(links.some(q=>p.a.x<q.b.x+10&&q.a.x<p.b.x+10&&
          Math.min(p.a.y,p.b.y)<Math.max(q.a.y,q.b.y)+14&&
          Math.min(q.a.y,q.b.y)<Math.max(p.a.y,p.b.y)+14))continue;
       links.push(p)
     }
   }
   links.sort((a,b)=>(a.primary?2:a.active?1:0)-(b.primary?2:b.active?1:0));
   for(const {a,b,active,primary} of links){
     if(light&&links.length>5&&!primary)continue;
     const weight=primary?3.25:active?2.8:2.35;
     const color=primary?'#ffdb78':active?'#ffda89eb':'#b3d9fff0';
     line(a.x,a.y,b.x,b.y,'#071220e6',weight+2.5);
     line(a.x,a.y,b.x,b.y,color,weight,Math.hypot(b.x-a.x,b.y-a.y)<36?[]:[7,6]);drawnLinks++
   }
   // Preserve the actual execution point when a label needs an offset.
   for(const g of badges){
     const {origin,anchor,dir}=g;
     g.active=g.rows.includes(current)||g.rows.includes(mate);
     const base=g.y;
     const hit=(x,y)=>targets.some(t=>Math.abs(t.x-x)<18&&Math.abs(t.y-y)<18);
     if(hit(g.x,g.y)){
       const sign=dir||1;
       for(const [dx,dy] of [[0,20*sign],[19,0],[-19,0],[0,-20*sign],[19,20*sign],[-19,20*sign]]){
         const x=g.x+dx,y=base+dy;
         if(x<10||x>width-10||y<11||y>height-11||g.opt&&y<railY+10||hit(x,y))continue;
         g.x=x;g.y=y;break
       }
     }
     if(g.x!==origin||g.y!==base)line(origin,anchor,g.x,g.y,colors[g.side]+'a0',1);
     targets.push(g)
   }
   for(const g of [...targets].sort((a,b)=>Number(a.active)-Number(b.active))){
     const {x,y,dir,side,active,rows}=g,fill=colors[side];
     if(active){
       ctx.beginPath();ctx.arc(x,y,8.3,0,2*Math.PI);ctx.fillStyle='#101923e8';ctx.fill();
       ctx.strokeStyle=rows.includes(current)?'#edf7ff':'#ffda89';ctx.lineWidth=1.25;ctx.stroke()
     }
     if(!g.opt){
       const p=pointFor.get(rows.find(r=>r===current||r===mate));
       dot(p?.x??g.origin,p?.y??g.anchor,active?3.1:2.1,fill)
     }
     ctx.save();ctx.translate(x,y);ctx.scale(.68,.68*(dir||1));
     ctx.beginPath();ctx.moveTo(0,-9);
     for(const [u,v] of dir?[[8,0],[3.6,0],[3.6,8],[-3.6,8],[-3.6,0],[-8,0]]:[[7,0],[0,8],[-7,0]])ctx.lineTo(u,v);
     ctx.closePath();ctx.lineWidth=2.8;ctx.strokeStyle='#09141f';ctx.stroke();ctx.fillStyle=fill;ctx.fill();ctx.restore();
     if(rows.length>1){
       const text=String(rows.length),w=ctx.measureText(text).width+7;
       const bx=[x+9+w/2,x-9-w/2].find(v=>v>=w/2&&v<width-w/2&&
         !targets.some(t=>t!==g&&Math.abs(t.x-v)<w/2+11&&Math.abs(t.y-y)<20));
       if(bx!=null){
         g.countX=bx;g.countWidth=w;
         ctx.beginPath();ctx.roundRect(bx-w/2,y-7,w,14,4);ctx.fillStyle='#091622ed';ctx.fill();
         ctx.fillStyle=fill;ctx.fillText(text,bx,y+.4)
       }
     }
   }
   ctx.restore()
 }
 function hit(e){
   if(!e.point)return {};
   const {x,y}=e.point;
   let badge,nearest=11;
   if(e.paneIndex===0)for(const g of targets){
     const onCount=g.countX!=null&&Math.abs(g.countX-x)<=g.countWidth/2&&Math.abs(g.y-y)<=8;
     const distance=onCount?0:Math.hypot(g.x-x,g.y-y);
     if(distance<nearest){badge=g;nearest=distance}
   }
   const day=badge?badge.rows[(badge.rows.indexOf(instant)+1)%badge.rows.length].day:e.time;
   return {day,rows:badge?.rows||byDay.get(day)||[]}
 }
 chart.subscribeCrosshairMove(e=>{
   if(armed)return;
   const {day,rows}=hit(e);
   tip.style.display='none';
   read(day||focus||dates.at(-1));
   if(!rows?.length||e.paneIndex!==0)return;
   const next=(rows.indexOf(instant)+1)%rows.length;
   const list=rows.length>(plot.clientWidth<500?2:4)||rows.some(r=>r.day!==day)?[rows[next]]:rows;
   tip.innerHTML='<b>'+day+'</b>'+list.map(r=>'<div class="'+(r.side==='B'?'buy':r.side)+'">'+(r===rows[next]?'› ':'')+r.t.slice(11)+'　'+desc(r)+(r.k==='O'?'<br>'+r.name:'')+'</div>'+pairResult(r)).join('')+
     (rows.length>list.length?'<small>共 '+rows.length+' 条 · 点击逐笔切换</small>':'');
   tip.style.display='block';
   const {x,y}=e.point;
   tip.style.left=Math.max(0,x+tip.offsetWidth+18>plot.clientWidth?x-tip.offsetWidth-14:x+14)+'px';
   tip.style.top=Math.max(0,Math.min(y,plot.clientHeight-tip.offsetHeight))+'px'
 });
 function selectPoint(e){
   const {day,rows}=hit(e);
   if(!day)return;
   if(rows.length){choose(ev.indexOf(rows[(rows.indexOf(instant)+1)%rows.length]));return}
   if(day>lastDay){notify('该日仅有行情，IBKR 账单尚未同步');return}
   pinDate(day)
 }
 // The library coalesces clicks within 500 ms, even on different candles.
 // Track short single-pointer taps separately. Leave drags, pinches, axis
 // gestures and the attribution link to the chart.
 let press=null;
 plot.addEventListener('pointerdown',e=>{
   press=e.isPrimary&&e.button===0&&e.target.tagName==='CANVAS'?e:null
 });
 plot.addEventListener('pointercancel',()=>{press=null});
 plot.addEventListener('pointermove',e=>{
   if(press&&Math.hypot(e.clientX-press.clientX,e.clientY-press.clientY)>5)press=null
 });
 plot.addEventListener('pointerup',e=>{
   const start=press;press=null;
   if(!start||start.pointerId!==e.pointerId||Math.hypot(e.clientX-start.clientX,e.clientY-start.clientY)>5)return;
   const rect=$('tvChart').getBoundingClientRect(),x=e.clientX-rect.left,y=e.clientY-rect.top;
   const {width,height}=chart.paneSize();
   if(x<0||x>=width||y<0||y>=height+lower.getHeight())return;
   selectPoint({time:time.coordinateToTime(x),point:{x,y},paneIndex:y<height?0:1})
 });
 return {load,range,zoom,follow,chart,candles,holding,get markers(){return targets},get linkCount(){return drawnLinks}}
}
