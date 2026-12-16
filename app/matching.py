"""Regenerate the same contract-level replay and FIFO links as the offline report."""
import datetime as dt, json
from decimal import Decimal as D
from collections import defaultdict, deque

def clean(x):
    return format(x.normalize(),'f')

def replay(data):
    records,gifts=data['records'],data['gifts']
    initial={n:D(str(v)) for n,v in data['initial'].items()}
    position=defaultdict(D,initial)
    by_symbol=defaultdict(list)
    for x in sorted(records+gifts,key=lambda x:x['t']):
        name=x['name']
        qty=D(str(x['qty']))
        if x.get('k')!='F':
            prev=position[name]
            post=position[name]=prev+qty
            x.update(prev=float(prev),post=float(post))
        if 'i' not in x:continue
        x.pop('unclosed',None); x.pop('prior',None)
        k=x['k']
        act='买入' if qty>0 else '卖出'
        if k=='O':
            # The contract suffix identifies the option. IBKR's trade codes describe the fill.
            option={'P':'Put','C':'Call'}[name.split()[-1]]
            x['option']=option
            if 'Ep' in x['code']:act=option+' 到期'
            elif 'A' in x['code']:act=option+' 被指派'
            elif 'Ex' in x['code']:act=option+' 行权'
            elif prev*post<0:act=act+' '+option+' 平仓并反向开仓'
            else:
                if not prev:change='开仓'
                elif not post:change='平仓'
                elif abs(post)>abs(prev):change='加仓'
                else:change='减仓'
                act+=' '+option+' '+change
        elif 'Ep' in x['code']:act='到期'
        elif 'Ex' in x['code']:act='行权交割'
        elif 'A' in x['code']:act='指派交割'
        elif 'R' in x['code']:act='再投资'
        elif k!='F':
            if not prev:act='开多' if qty>0 else '开空'
            elif not post:act='平空' if qty>0 else '平多'
            elif prev*post<0:act='反手'
            elif abs(post)>abs(prev):act='加多' if post>0 else '加空'
            else:act='减多' if prev>0 else '减空'
        x['act']=act
        label=x['t']+'  '+name+'  '+act+' '+clean(abs(qty))
        if x['price']:label+=' @ '+clean(D(str(x['price'])))
        if k!='F':label+='  ['+clean(prev)+' → '+clean(post)+']'
        if name=='CNH.USD':label+='  (反向报价)'
        day=int(dt.datetime.fromisoformat(x['day']).replace(tzinfo=dt.timezone.utc).timestamp()*1000)
        by_symbol[x['sym']].append('|'.join(map(str,[x['ms'],day,x['side'],k,x['plot'],label])))
    final=position
    def match_positions():
        # FIFO for chart display. Opening balances and awards have no execution point.
        lots=defaultdict(deque)
        for name,qty in initial.items():
            if qty:lots[name].append([None,qty])
        pairs=[]
        for e in sorted(records+gifts,key=lambda x:x['t']):
            if e.get('k')=='F':continue
            book=lots[e['name']]
            remaining=D(str(e['qty']))
            while remaining and book and book[0][1]*remaining<0:
                entry,available=book[0]
                used=min(abs(remaining),abs(available))
                amount=used if available>0 else -used
                if entry is not None and 'i' in e:
                    pairs.append([entry,e['i'],float(used)])
                elif 'i' in e:
                    e['prior']=float(D(str(e.get('prior',0)))+used)
                remaining+=amount
                book[0][1]-=amount
                if not book[0][1]:book.popleft()
            if remaining:book.append([e.get('i'),remaining])
            assert sum(q for _,q in book)==D(str(e['post']))
        by_id={e['i']:e for e in records}
        for name,book in lots.items():
            assert sum(q for _,q in book)==final[name]
            for entry,qty in book:
                if entry is not None:by_id[entry]['unclosed']=float(abs(qty))
        return pairs
    pairs=match_positions()
    data['pairs']=pairs
    data['cases']={s:'    "'+s+'" => '+json.dumps(';'.join(items),ensure_ascii=False) for s,items in sorted(by_symbol.items())}
    return {n:v for n,v in position.items() if v}
