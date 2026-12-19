import json, datetime as dt, re, hashlib, math
from collections import defaultdict
from pathlib import Path
from decimal import Decimal as D
from matching import replay
from flex import require, parse, Check, NY, get, execution, date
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

def fill_realized(state, fetch):
    """Enrich old executions only. Never replay an aggregate statement into the ledger."""
    records=[r for r in state['data']['records'] if r['k']!='F']
    missing=[r['day'] for r in records if 'realized' not in r or 'orderKey' not in r]
    if not missing or not state.get('close_baseline'):
        return
    start=dt.date.fromisoformat(min(missing))
    end=min(dt.date.fromisoformat(max(missing)),start+dt.timedelta(days=364))
    stmt=fetch(start,end)
    require(hashlib.sha256(stmt.get('accountId','').encode()).hexdigest()==state['account'],'wrong main account')
    require(date(stmt.get('fromDate'))==start and date(stmt.get('toDate'))==end,'unexpected history window')
    def key(r):
        return tuple(r[k] for k in ('name','t','qty','price','side'))
    existing=defaultdict(list)
    values=defaultdict(list)
    for r in records:
        if start.isoformat()<=r['day']<=end.isoformat():
            existing[key(r)].append(r)
    for x in stmt.iter('Trade'):
        if x.get('assetCategory')=='CASH':continue
        row,_=execution(x.attrib)
        values[key(row)].append(row)
    require(existing.keys()==values.keys() and all(len(rows)==len(values[k]) for k,rows in existing.items()),
            'history executions do not reconcile')
    for k,rows in existing.items():
        # Same-second identical fills cannot be assigned differing lot results safely.
        for field in ('realized','orderKey'):
            unique={r[field] for r in values[k]}
            value=unique.pop() if len(unique)==1 else None
            for row in rows:
                row.setdefault(field,value)

def cnh_bars(first,end):
    # This endpoint wraps a string in JSONP. Only decode the quoted data, never execute it.
    raw=get('https://vip.stock.finance.sina.com.cn/forex/api/jsonp.php/var%20data=/NewForexService.getDayKLine',
            dict(symbol='fx_susdcnh'),timeout=10)
    payload=json.JSONDecoder().raw_decode(raw.decode('ascii').split('var data=(',1)[1])[0]
    updates={}
    for row in payload.split('|'):
        day,o,lo,hi,c=row.rstrip(',').split(',')
        if not first<=day<=end:continue
        dt.date.fromisoformat(day)
        values=list(map(float,[o,hi,lo,c]))
        if all(math.isfinite(v) and v>0 for v in values) and max(values)==values[1] and min(values)==values[2]:
            updates[day]=values
    return updates

def quotes(state, *, replay_symbols=False, through=None):
    """Legacy opt-in uses the seed list only. Replay mode requests public symbols."""
    from concurrent.futures import ThreadPoolExecutor
    data=state['data']
    symbols=set(state['allowed'])
    if replay_symbols:
        symbols=set(data['cases']) | {'QQQ'}
    fx={r['sym'] for r in data['records'] if r['k']=='F'}
    first,end=next(iter(data['daily'])),through or last(state)
    def fetch(s):
        if max(data['bars'].get(s,{}),default='')==end:
            return False
        if replay_symbols and s=='USDCNH' and s in fx:
            try:
                updates=cnh_bars(first,end)
                if updates:
                    data['bars'][s]=updates
                    data.setdefault('barSources',{})[s]='sina'
                    return False
            except Exception:
                pass
            if data.get('barSources',{}).get(s)=='sina':return True
        if s in fx:
            sym={'USDJPY':'JPY=X','USDHKD':'HKD=X'}.get(s,s+'=X')
        else:
            sym=s.replace('.','-')
        if not re.fullmatch(r'[A-Z0-9][A-Z0-9.-]{0,17}(?:=X)?',sym):
            return True
        for host in ('query1','query2'):
            try:
                raw=get(f'https://{host}.finance.yahoo.com/v8/finance/chart/'+sym,
                        dict(range='2y',interval='1d'),timeout=10)
                result=json.loads(raw)['chart']['result'][0]
                require(result['meta']['symbol']==sym,'symbol')
                tz=__import__('zoneinfo').ZoneInfo(result['meta']['exchangeTimezoneName'])
                q=result['indicators']['quote'][0]
                meta=result['meta']
                stamp=dt.datetime.fromtimestamp(meta.get('regularMarketTime') or 0,tz)
                updates={}
                for i,t in enumerate(result['timestamp']):
                    day=dt.datetime.fromtimestamp(t,tz).date().isoformat()
                    if not first<=day<=end:continue
                    vs=[q[k][i] for k in ('open','high','low','close')]
                    # The last daily close can be null for hours after the closing print.
                    if (vs[3] is None and s not in fx and tz.key=='America/New_York'
                        and stamp.date().isoformat()==day and market.session(stamp.date())
                        and stamp>=market.check_at(stamp.date())-dt.timedelta(minutes=15)):
                        vs[3]=meta.get('regularMarketPrice')
                    if all(v and math.isfinite(v) and v>0 for v in vs) and max(vs)==vs[1] and min(vs)==vs[2]:
                        updates[day]=[round(v,6) for v in vs]
                if updates:
                    data['bars'].setdefault(s,{}).update(updates)
                    return False
            except Exception:
                continue  # Keep last good candles. Never log request URLs.
        return True
    with ThreadPoolExecutor(3) as pool:return sum(pool.map(fetch,sorted(symbols)))

def render(state,status):
    data=state['data']
    end=last(state)
    daily=data['daily']
    counts=f"{len(data['cases'])} 个标的　·　{len(data['records'])} 条记录"
    chart=template('ibkr-charts.html')
    if state.get('close_baseline'):
        chart=re.sub(r'<footer>.*?</footer>', '<footer>基准为 __START__ 日终。此后按 IBKR 日报记录成交和持仓，损益按现金与证券市值变化扣除外部资金流计算。基准日及此前的成交未计入。收益率为估算，休市日沿用上次数据。</footer>',chart)
    data['pine']=template('ibkr-overlay.pine')
    if data['bars'].get('QQQ') and max(data['bars'].get('QQQ',{}),default='')<end:
        status+=' · QQQ 基准日线截至 '+max(data['bars'].get('QQQ',{}),default='—')
    vendor='vendor/lightweight-charts/'
    chart=chart.replace('__LIGHTWEIGHT_CHARTS__',template(vendor+'lightweight-charts.standalone.production.js'))
    chart=chart.replace('__TV_NOTICE__',template(vendor+'NOTICE').strip())
    chart=chart.replace('__TV_LICENSE__',template(vendor+'LICENSE'))
    chart=chart.replace('__SPOT_JS__',template('binance-spot.js'))
    chart=chart.replace('__REPLAY_CHART__',template('ibkr-replay.js'))
    for k,v in dict(OVERVIEW=template('ibkr-overview.html'),OVERVIEW_JS=template('ibkr-overview.js'),TRADE_LINKS=template('ibkr-links.js'),END=end,COUNTS=counts+'　·　'+status,PAYLOAD=dump(dict(data,
            contractPnl={n:float(row[3]) for n,row in state['contracts'].items()},
            unrealized={row[0]:row[5] for row in state['hold']}))).items():
        chart=chart.replace('__'+k+'__',v)
    first=next(iter(daily))
    seed_end=state.get('seed_end') or next((day for day in reversed(daily) if 'flex' not in daily[day]),first)
    page=chart.replace('__START__',first).replace('__SEED_END__',seed_end)
    block=''
    preview=state.get('preview')
    if preview and preview['day']>end:
        from html import escape
        title=f"{escape(preview['day'])} 成交预览 · {len(preview['rows'])} 笔"
        body=''.join('<tr>'+''.join('<td style="padding:5px 12px">'+escape(x)+'</td>' for x in r)+'</tr>' for r in sorted(preview['rows'],key=lambda r:r[0],reverse=True))
        block=f'''<details open style="margin:16px 0;padding:16px;background:#141f28;border:1px solid #324758;border-radius:12px">
        <summary style="cursor:pointer;color:#ffcf82">{title}　<small>待正式账单确认，未计入持仓和损益</small></summary>
        <button id="previewSplit" aria-pressed="false" hidden>逐笔</button>
        <div style="max-height:240px;overflow:auto"><table id="previewTrades" data-day="{escape(preview['day'])}" style="width:100%;margin-top:12px;text-align:left">
        <thead><tr><th>美东时间</th><th>合约</th><th>方向</th><th>数量</th><th>价格</th><th>币种</th></tr></thead>
        <tbody>{body}</tbody></table></div></details>'''
    page=page.replace('__ACTIVITY_PREVIEW__',block,1)
    return dict.fromkeys(('index.html','charts.html'),page)
