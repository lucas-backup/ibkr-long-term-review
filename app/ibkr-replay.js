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
   handleScroll:{vertTouchDrag:false}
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
 let leg,fx,focus,mate,groups=[],targets=[],byDay=new Map(),positions=new Map(),redraw;
 const renderer={draw:target=>target.useMediaCoordinateSpace(({context,mediaSize})=>paint(context,mediaSize))};
 const views=[{zOrder:()=>'top',renderer:()=>renderer}];
 main.attachPrimitive({attached:api=>{redraw=api.requestUpdate},paneViews:()=>views});

 function load(){
   leg=null;fx=ev[0].k==='F';targets=[];byDay=new Map();
   const map=new Map();
   for(const r of ev){
     if(!byDay.has(r.day))byDay.set(r.day,[]);
     byDay.get(r.day).push(r);
     const key=r.day+r.side;
     if(!map.has(key))map.set(key,{day:r.day,side:r.side,rows:[]});
     map.get(key).rows.push(r)
   }
   groups=[...map.values()];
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
   for(const b of $('timeline').children)b.classList.toggle('paired',ev[+b.dataset.j]===mate);
   for(const b of $('info').querySelectorAll('[data-mate]'))b.classList.toggle('paired',+b.dataset.mate===mate?.i);
   updateHolding();
   const view=time.getVisibleLogicalRange();
   if(view&&n>=0&&(n<view.from||n>view.to))center(n,view.to-view.from);
   tip.style.display='none';read(focus||dates.at(-1));redraw()
 }
 function center(index,width){
   width=Math.max(4,Math.min(dates.length+1,width));
   const from=Math.max(-1,Math.min(index-width/2,dates.length-width));
   time.setVisibleLogicalRange({from,to:from+width})
 }
 function zoom(inward){
   const {from,to}=time.getVisibleLogicalRange();
   center((from+to)/2,(to-from)*(inward ? .68 : 1.48));markRange('')
 }
 function markRange(mode){
   $('tradeRange').classList.toggle('on',mode==='trade');
   $('annual').classList.toggle('on',mode==='year')
 }
 function range(mode){
   const trade=mode==='trade';
   const left=trade?Math.max(0,dates.indexOf(ev[0].day)-12):0;
   const right=trade&&!ev.some(r=>r.unclosed)?Math.min(dates.length-1,dates.indexOf(ev.at(-1).day)+12):dates.length-1;
   time.setVisibleLogicalRange({from:left-1,to:Math.max(left+3,right+1)});
   candles.priceScale().applyOptions({autoScale:true});
   markRange(mode)
 }
 plot.addEventListener('wheel',()=>markRange(''),{passive:true});
 plot.addEventListener('pointermove',e=>{if(e.buttons)markRange('')});

 // Render badges in the chart's own coordinate space so hit targets and labels
 // stay together during wheel zoom, touch gestures and price-axis scaling.
 function paint(ctx,{width,height}){
   targets=[];
   $('positionRead').style.top=height+4+'px';
   const current=instant===selected?selected:null;
   const priceY=v=>candles.priceToCoordinate(v)??bounds[0].priceToCoordinate(v);
   ctx.save();
   const pinnedX=focus&&time.timeToCoordinate(focus);
   if(pinnedX!=null){
     ctx.strokeStyle='#9ab6cc85';ctx.setLineDash([3,5]);
     ctx.beginPath();ctx.moveTo(pinnedX,0);ctx.lineTo(pinnedX,height);ctx.stroke();ctx.setLineDash([])
   }
   const badges=[];
   for(const g of groups){
     const x=time.timeToCoordinate(g.day);
     if(x==null||x<0||x>width)continue;
     const dir=g.side==='B'?1:-1,bar=bars[g.day];
     const prices=g.rows.filter(r=>r.k!=='O').map(r=>r.plot);
     if(bar)prices.push(bar[dir>0?2:1]);
     const anchor=prices.length?priceY(dir>0?Math.min(...prices):Math.max(...prices)):height/2;
     if(anchor==null||anchor<0||anchor>height)continue;
     const active=g.rows.includes(current)||g.rows.includes(mate);
     badges.push({...g,x,dir,active,anchor});
     for(const r of g.rows){
       if(r.k==='O'||(bar&&r!==current&&r!==mate))continue;
       const y=priceY(r.plot);
       if(y==null)continue;
       ctx.beginPath();ctx.arc(x,y,4.5,0,2*Math.PI);ctx.fillStyle=C[r.side];ctx.fill();
       ctx.lineWidth=1.5;ctx.strokeStyle='#10171f';ctx.stroke()
     }
   }
   ctx.textAlign='center';ctx.textBaseline='middle';ctx.font='bold 11px Verdana,sans-serif';
   for(const g of badges.sort((a,b)=>Number(b.active)-Number(a.active))){
     const {dir,side,active,anchor}=g,fill=C[side];
     const x=g.x=Math.max(10,Math.min(width-10,g.x));
     let y=Math.max(11,Math.min(height-11,anchor+dir*18));
     const crowded=()=>targets.some(p=>Math.abs(p.x-x)<19&&Math.abs(p.y-y)<19);
     for(let i=0;i<3&&crowded()&&y+dir*20>10&&y+dir*20<height-10;i++)y+=dir*20;
     const compact=!active&&crowded();
     g.y=y;targets.push(g);
     ctx.fillStyle=fill;
     if(compact){ctx.beginPath();ctx.arc(x,y,3,0,2*Math.PI);ctx.fill();continue}
     ctx.beginPath();ctx.roundRect(x-8.5,y-8.5,17,17,5);
     ctx.fillStyle=active?fill:'#101d27';ctx.fill();
     ctx.strokeStyle=active?'#fff':fill;ctx.lineWidth=active?1.6:1;ctx.stroke();
     ctx.fillStyle=active?'#101820':fill;ctx.fillText(side==='E'?'◆':side,x,y+.6)
   }
   ctx.restore()
 }
 function hit(e){
   if(!e.point)return {};
   const {x,y}=e.point;
   let badge,nearest=11;
   if(e.paneIndex===0)for(const g of targets){
     const distance=Math.hypot(g.x-x,g.y-y);
     if(distance<nearest){badge=g;nearest=distance}
   }
   const day=badge?.day||e.time;
   return {day,rows:badge?.rows||byDay.get(day)||[]}
 }
 chart.subscribeCrosshairMove(e=>{
   const {day,rows}=hit(e);
   tip.style.display='none';
   read(day||focus||dates.at(-1));
   if(!rows?.length||e.paneIndex!==0)return;
   const next=(rows.indexOf(instant)+1)%rows.length;
   const list=rows.length>(plot.clientWidth<500?2:4)?[rows[next]]:rows;
   tip.innerHTML='<b>'+day+'</b>'+list.map(r=>'<div class="'+r.side+'">'+(r===rows[next]?'› ':'')+r.t.slice(11)+'　'+desc(r)+(r.k==='O'?'<br>'+r.name:'')+'</div>'+pairResult(r)).join('')+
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
 return {load,range,zoom,follow,chart,candles,holding,get markers(){return targets}}
}
