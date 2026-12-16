import json, datetime as dt, re, hashlib, math
from pathlib import Path
from decimal import Decimal as D
from matching import replay
from flex import require, parse, Check, NY, get
import market

APP=Path(__file__).resolve().parent
def template(name):return (APP/name).read_text(encoding='utf-8')
def dump(value):return json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':')).replace('</','<\\/')
def section(page,mark):return json.JSONDecoder().raw_decode(page.split(mark,1)[1])[0]

def baseline(seed):
    page=(seed/'index.html').read_text(encoding='utf8')
    data=section((seed/'charts.html').read_text(encoding='utf8'),'const D=')
    contracts={v[0]:v for row in section(page,'const data=') for v in row[5]}
    return dict(data=data,contracts=contracts,hold=section(page,',hold='),flows=section(page,',nav=')['存款和取款'],
                seed_end=next(reversed(data['daily'])),allowed=list(data['cases']),account=(seed/'account.sha256').read_text().strip())

def last(state):return next(reversed(state['data']['daily']))
def plus(x):return (dt.date.fromisoformat(x)+dt.timedelta(days=1)).isoformat()
def advance(state,stmt):
    account=stmt.attrib.get('accountId','')
    require(hashlib.sha256(account.encode()).hexdigest()==state['account'],'wrong main account or account alias')
    item=parse(stmt)
    day=item['day'].isoformat()
    old=last(state)
    if day<=old:
        if day==old:
            require(abs(float(item['nav'])-state['data']['daily'][old]['nav'])<.03,'revised statement NAV, review before importing')
            require({n:float(row[1]) for n,row in item['held'].items()}=={r[0]:float(r[1]) for r in state['hold']},'revised statement positions')
        return False
    data=state['data']
    daily=data['daily']
    prev=daily[old]
    require(abs(D(str(prev['nav']))-item['opening'])<D('.03'),'starting NAV differs from prior close')
    require(not item['trades'] or item['trades'][0]['day']>old,'overlapping execution dates')
    if item['opening_cash'] is not None:
        require(abs(D(str(prev['cash']))-item['opening_cash'])<D('.03'),'opening cash differs from prior close')
    key=lambda trade:tuple(trade[k] for k in ('t','name','qty','price'))
    fx_seen={key(t) for t in data['records'] if t['k']=='F'}
    for trade in item['trades']:
        if trade.get('late_fx'):
            fingerprint=key(trade)
            require(fingerprint not in fx_seen,'duplicate historical FX execution')
            fx_seen.add(fingerprint)
    if item['grants']:
        quantities={row[0]:D(str(row[1])) for row in state['hold']}
        for event in item['grants']:
            require(quantities.get(event['name'],D(0))==D(event['mtm_prior']),'stock grant opening MTM differs from prior position')
        data['gifts'].extend(item['grants'])
    for r in item['trades']:
        r['i']=len(data['records'])
        data['records'].append(r)
    actual=replay(data)
    held=item['held']
    require(actual=={n:t[1] for n,t in held.items() if t[1]},'unreconciled quantities, check missing executions or corporate actions')
    state['hold']=[[n,float(q),float(cost),float(px),float(v),float(u)] for n,q,cost,px,v,u in held.values()]
    data['hold']={r[0]:r[4] for r in state['hold']}
    data['marks']={r[0]:r[3] for r in state['hold']}
    for n,v in item['pnl'].items():
        row=state['contracts'].setdefault(n,[n,'0','0',0])
        row[3]=float(D(str(row[3]))+v)
    parts={}
    for name,row in state['contracts'].items():
        row[2]=str(actual.get(name,0))
        pair=parts.setdefault(name.split()[0],[0,0])
        pair[int(' ' in name)]+=row[3]
    data['pnlParts']=parts
    data['pnl']={s:round(sum(x),2) for s,x in parts.items()}
    cursor=plus(old)
    while cursor<day:
        daily[cursor]={**prev,'flow':0,'session':False,'flex':False,'funding':None}
        cursor=plus(cursor)
    rows=[[r[0],r[1],r[3],r[4],'IBKR'] for r in state['hold']]
    flow=float(item['flow'])
    state['flows']+=flow
    nav=float(item['nav'])
    cash=float(item['cash'])
    settled=cash+sum(r[3] for r in rows)
    old_settled=prev['cash']+sum(r[3] for r in prev['rows'])
    total=prev['pnl']+settled-old_settled-flow
    if prev['nav'] == 0:
        require(abs(prev['cash']) < .01 and not prev['rows'], 'zero NAV with open exposure')
        ret=1+prev['ret']/100
    else:
        ret=(1+prev['ret']/100)*(nav-flow)/prev['nav']
    high=max(1,ret,1+max(h['ret'] for h in daily.values())/100)
    daily[day]=dict(rows=rows,flow=flow,nav=nav,cash=cash,funding=item['funding'],ret=(ret-1)*100,dd=(ret/high-1)*100,session=market.session(item['day']),flex=True,pnl=total)
    return True

def quotes(state):
    # Fixed original universe. No order dates, quantities or new trade symbols leave the server.
    from concurrent.futures import ThreadPoolExecutor
    data=state['data']
    def fetch(s):
        sym={'USDCNH':'USDCNH=X','USDJPY':'JPY=X','USDHKD':'HKD=X'}.get(s,s)
        try:
            require(re.fullmatch('[A-Z0-9.=-]+',sym),'symbol')
            result=json.loads(get('https://query1.finance.yahoo.com/v8/finance/chart/'+sym,dict(range='1y',interval='1d')))['chart']['result'][0]
            require(result['meta']['symbol']==sym,'symbol')
            tz=__import__('zoneinfo').ZoneInfo(result['meta']['exchangeTimezoneName'])
            q=result['indicators']['quote'][0]
            updates={}
            for i,t in enumerate(result['timestamp']):
                day=dt.datetime.fromtimestamp(t,tz).date().isoformat()
                if day>last(state):continue
                vs=[q[k][i] for k in ['open','high','low','close']]
                if all(v and math.isfinite(v) and v>0 for v in vs) and max(vs)==vs[1] and min(vs)==vs[2]:
                    updates[day]=[round(v,6) for v in vs]
            if updates:data['bars'].setdefault(s,{}).update(updates)
            return not updates
        except Exception:return True
    with ThreadPoolExecutor(3) as pool:return sum(pool.map(fetch,state['allowed']))

def render(state,status):
    data=state['data']
    end=last(state)
    h=data['daily'][end]
    daily=data['daily']
    by={}
    for e in data['records']:
        if e['k']!='F':
            by.setdefault(e['sym'],[]).append([e['t'],e['name'],e['qty'],e['price'],';'.join(e['code'])])
    rows=[[s,*data['pnlParts'][s],v,by.get(s,[]),[r for n,r in state['contracts'].items() if n.split()[0]==s]] for s,v in data['pnl'].items()]
    rows.sort(key=lambda r:r[3])
    count=len(data['records'])
    fx=len({e['sym'] for e in data['records'] if e['k']=='F'})
    counts=f"{len(rows)} 个证券标的　·　{fx} 个汇率　·　{count} 条记录"
    cash=h['cash']
    nav=h['nav']
    value=sum(r[3] for r in h['rows'])
    start=next(iter(daily.values()))['nav']
    adjust=nav-start-state['flows']-h['pnl']
    changes={'期初净资产':start,'外部资金及转入净额':state['flows'],'累计损益':h['pnl'],'应计及其他净值调整':adjust,'期末净资产':nav}
    def metric(label,v,suffix=''):
        color='' if label=='期末净资产' else 'neg' if v<0 else 'pos'
        return f'<div><small>{label}</small><strong class="{color}">{v:,.2f}{suffix}</strong></div>'
    metrics=metric('资金流调整后收益率 · 估算',h['ret'],'%')+metric('累计损益',h['pnl'])+metric('净流入及资产转入',state['flows'])+metric('期末净资产',nav)
    leaders=rows[:2]+list(reversed(rows[2:][-2:]))
    description='　 /　 '.join(r[0]+f' {r[3]:+,.2f}' for r in leaders)
    stats=f'证券市值 {value:,.2f} 美元，现金净额 {cash:,.2f} 美元，应计及其他净额 {nav-cash-value:,.2f} 美元。'
    idx=template('ibkr-ytd-template.html')
    if state.get('close_baseline'):
        idx=re.sub(r'<footer>.*?</footer>', '<footer>首份 Flex 日报以 __START__ 日终为基准。之后按日累计损益和成交，收益率为扣除资金流后的估算。__COUNTS__</footer>',idx)
    for k,v in dict(END=end,STATUS=status,METRICS=metrics,CONTRIBUTIONS=description,N=len(rows),BALANCE=stats,COUNTS=counts,DATA=dump(rows),HOLD=dump(state['hold']),NAV=dump(changes),SCALE=max(1,max((abs(r[3]) for r in rows),default=0))).items():
        idx=idx.replace('__'+k+'__',str(v))
    chart=template('ibkr-charts.html')
    if state.get('close_baseline'):
        chart=re.sub(r'<footer>.*?</footer>', '<footer>基准为 __START__ 日终。此后按 IBKR 日报记录成交和持仓，损益按现金与证券市值变化扣除外部资金流计算。基准日及此前的成交未计入。收益率为估算，休市日沿用上次数据。</footer>',chart)
    data['pine']=template('ibkr-overlay.pine')
    if data['bars'] and max(data['bars'].get('QQQ',{}),default='')<end:
        status+=' · QQQ 基准日线截至 '+max(data['bars'].get('QQQ',{}),default='—')
    for k,v in dict(OVERVIEW=template('ibkr-overview.html'),OVERVIEW_JS=template('ibkr-overview.js'),TRADE_LINKS=template('ibkr-links.js'),END=end,COUNTS=counts+'　·　'+status,PAYLOAD=dump(data)).items():
        chart=chart.replace('__'+k+'__',v)
    first=next(iter(daily))
    seed_end=state.get('seed_end') or next((day for day in reversed(daily) if 'flex' not in daily[day]),first)
    pages={name:page.replace('__START__',first).replace('__SEED_END__',seed_end)
           for name,page in [('index.html',idx),('charts.html',chart)]}
    preview=state.get('preview')
    if preview and preview['day']>end:
        from html import escape
        title=f"{escape(preview['day'])} 成交预览 · {len(preview['rows'])} 笔"
        body=''.join('<tr>'+''.join('<td style="padding:5px 12px">'+escape(x)+'</td>' for x in r)+'</tr>' for r in preview['rows'])
        block=f'''<details open style="margin:16px 0;padding:16px;background:#141f28;border:1px solid #324758;border-radius:12px">
        <summary style="cursor:pointer;color:#ffcf82">{title}　<small>待正式账单确认，未计入持仓和损益</small></summary>
        <div style="max-height:240px;overflow:auto"><table style="width:100%;margin-top:12px;text-align:left">
        <thead><tr><th>美东时间</th><th>合约</th><th>方向</th><th>数量</th><th>价格</th><th>币种</th></tr></thead>
        <tbody>{body}</tbody></table></div></details>'''
        pages={k:v.replace('</header>','</header>'+block,1) for k,v in pages.items()}
    return pages
