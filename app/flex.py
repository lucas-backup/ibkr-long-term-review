"""Private IBKR Activity Flex v3 client. No request URLs or raw statements in logs."""
import datetime as dt
import hashlib, json, re, time, urllib.parse, urllib.request, xml.etree.ElementTree as ET
from decimal import Decimal as Dec
from market import NY, session

class Check(Exception): pass
def require(ok,msg):
    if not ok:raise Check(msg)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):return None

def get(url,params,*,timeout=45):
    request=urllib.request.Request(url+'?'+urllib.parse.urlencode(params),headers={'User-Agent':'IBKR-Private-Report/1.0'})
    with urllib.request.build_opener(NoRedirect).open(request,timeout=timeout) as response:
        content=response.read(16_000_001)
    require(len(content)<=16_000_000,'report too large')
    return content

def request(token,query,day=None,*,through=None):
    base='https://ndcdyn.interactivebrokers.com/AccountManagement/FlexWebService/'
    params={'v':'3','t':token,'q':query}
    if day:params.update(fd=day.strftime('%Y%m%d'),td=(through or day).strftime('%Y%m%d'))
    action='SendRequest'
    for attempt in range(12):
        if attempt:time.sleep(7)
        body=get(base+action,params)
        require(b'<!' + b'DOCTYPE' not in body.upper() and b'\x00' not in body,'invalid XML')
        root=ET.fromstring(body)
        if root.tag=='FlexQueryResponse':
            docs=root.findall('./FlexStatements/FlexStatement')
            require(len(docs)==1,'select exactly one main account')
            return docs[0]
        code=root.findtext('ErrorCode','')
        if code=='1019':continue
        if code:
            raise Check('IBKR Flex '+(code if code.isdigit() else 'error'))
        ref=root.findtext('ReferenceCode')
        require(action=='SendRequest' and ref and ref.isdigit(),'check Activity Flex XML template')
        action='GetStatement'
        params={'v':'3','t':token,'q':ref}
    raise Check('IBKR Flex timeout')

def date(s):
    # Python before 3.11 only accepts hyphenated ISO dates.
    if re.fullmatch(r'[0-9]{8}',s):
        return dt.date(int(s[:4]),int(s[4:6]),int(s[6:]))
    return dt.date.fromisoformat(s.replace('/','-'))
def num(a,k,default=None):
    val=a.get(k)
    if val in (None,''):val=default
    require(val is not None,'missing field '+k)
    v=Dec(val)
    require(v.is_finite() and abs(v)<10**15,'invalid '+k)
    return v
def ident(a):
    k={'STK':'S','OPT':'O','CASH':'F'}.get(a['assetCategory'])
    require(k,'unsupported asset category')
    s=a['symbol'].strip().upper()
    if k=='O':
        osi=re.fullmatch(r'([A-Z0-9.-]+)\s*(\d{6})([PC])(\d{8})',s)
        s=(a.get('underlyingSymbol') or (osi[1] if osi else s.split()[0])).strip().upper()
        when=a.get('expiry') or ('20'+osi[2] if osi else '')
        require(when,'missing option expiry')
        exp=date(when).strftime('%d%b%y').upper()
        cp=a.get('putCall') or (osi[3] if osi else '')
        strike=num(a,'strike',Dec(osi[4])/1000 if osi else None)
        require(cp in ('P','C') and num(a,'multiplier','100')==100,'unsupported option')
        name=f"{s} {exp} {strike.normalize():f} {cp}"
    else:name=s
    require(re.fullmatch(r'[A-Z0-9][A-Z0-9.-]{0,17}',s),'unsupported symbol')
    if k=='F':
        require(re.fullmatch(r'[A-Z]{3}\.[A-Z]{3}',s),'invalid FX')
        s='USDCNH' if name=='CNH.USD' else name.replace('.','')
    else:require(a.get('currency','USD') in ('USD','BASE_SUMMARY'),'non-USD security')
    return k,name,s

def confirmations(stmt,day,account):
    """Separate indicative executions, never feed these into the official ledger."""
    import hashlib
    require(hashlib.sha256(stmt.get('accountId','').encode()).hexdigest()==account,'wrong confirmation account')
    require(date(stmt.get('fromDate'))==day==date(stmt.get('toDate')),'wrong confirmation day')
    section=stmt.find('TradeConfirms')
    require(section is not None,'include Trade Confirmations')
    rows=[]
    for node in section:
        a=node.attrib
        require(node.tag=='TradeConfirm' and a.get('levelOfDetail','EXECUTION')=='EXECUTION','use execution confirmations')
        raw=a.get('dateTime') or a['tradeDate']+';'+a['tradeTime']
        stamp=dt.datetime.strptime(re.sub('[^0-9]','',raw)[:14],'%Y%m%d%H%M%S')
        require(stamp.date()==day and a['buySell'] in ('BUY','SELL'),'invalid confirmation')
        price=num(a,'tradePrice',a.get('price'))
        qty=abs(num(a,'quantity'))
        rows.append([stamp.strftime('%H:%M:%S'),a['symbol'],'买入' if a['buySell']=='BUY' else '卖出',f'{qty:f}',f'{price:f}',a.get('currency','')])
    return dict(day=day.isoformat(),rows=sorted(rows))

def prior_session_fx(stmt,a,executed,start,end):
    prior=start-dt.timedelta(days=1)
    while not session(prior):prior-=dt.timedelta(days=1)
    # FX can execute on Sunday evening even when the Monday posting date is a NYSE holiday.
    sunday_reopen=(executed.weekday()==6 and executed.hour>=17 and start==end
                   and executed.date()+dt.timedelta(days=1)==end)
    stable=('tradeID','transactionID')
    corrections=('origTradeID','origTransactionID','origTradeDate','origOrderID','relatedTradeID','relatedTransactionID')
    try:
        if (a.get('assetCategory')!='CASH' or (executed.date()!=prior and not sunday_reopen) or date(a['tradeDate'])!=end or date(a['reportDate'])!=end
            or any(a.get(k) not in ('','0',None) for k in corrections) or a.get('notes','').strip()
            or not all(a.get(k,'').isdigit() and int(a[k])>0 for k in stable)):
            return False
        rows=[x.attrib for x in stmt.findall('./StmtFunds/StatementOfFundsLine')
              if all(x.get(k)==a[k] for k in stable)]
        if len(rows)!=1:return False
        row=rows[0]
        return (row.get('activityCode')=='FOREX' and a.get('accountId')==row.get('accountId')==stmt.attrib.get('accountId')
                and all(row.get(k)==a.get(k) for k in ('assetCategory','conid','symbol','buySell'))
                and date(row['date'])==end==date(row['reportDate'])
                and num(row,'tradeQuantity')==num(a,'quantity') and num(row,'tradePrice')==num(a,'tradePrice'))
    except (KeyError,ValueError,Check):return False

def order_key(a):
    # Keep raw broker identifiers out of both the ledger and the rendered report.
    for key in ('ibOrderID','orderID','brokerageOrderID'):
        value=a.get(key,'').strip()
        if value and value not in ('0','-1','N/A','--'):
            return hashlib.sha256((key+':'+value).encode()).hexdigest()
    return None

def execution(a):
    require(a.get('levelOfDetail','EXECUTION')=='EXECUTION','use Trades / Executions only')
    k,n,s=ident(a)
    stamp=a.get('dateTime') or a['tradeDate']+';'+a['tradeTime']
    digits=re.sub('[^0-9]','',stamp)
    require(len(digits)>=14,'use YYYYMMDD and HHmmss')
    t=dt.datetime.strptime(digits[:14],'%Y%m%d%H%M%S').replace(tzinfo=NY)
    qty=abs(num(a,'quantity'))
    price=num(a,'tradePrice')
    require(a['buySell'] in ('BUY','SELL') and qty>0,'invalid trade')
    if a['buySell']=='SELL':qty=-qty
    codes=[v for v in re.split('[;, ]',a.get('notes','')) if re.fullmatch('[A-Za-z0-9]+',v)]
    if a.get('openCloseIndicator') in ('O','C'):codes.append(a['openCloseIndicator'])
    inverse=n=='CNH.USD'
    side='E' if set(codes)&{'Ex','Ep','A'} else 'B' if (qty>0)!=inverse else 'S'
    row=dict(orderKey=order_key(a),t=t.strftime('%Y-%m-%d %H:%M:%S'),day=t.date().isoformat(),ms=int(t.timestamp()*1000),sym=s,name=n,k=k,qty=float(qty),price=float(price),plot=float(1/price if inverse else price),side=side,code=codes,close=float(a['closePrice']) if a.get('closePrice') else None)
    if k!='F':
        row['realized']=float(num(a,'fifoPnlRealized')) if a.get('fifoPnlRealized') else None
    return row,t

def parse(stmt):
    end=date(stmt.attrib['toDate'])
    start=date(stmt.attrib['fromDate'])
    require(start<=end and (end-start).days<=5 and all(not session(start+dt.timedelta(days=i)) for i in range((end-start).days)),'choose Last Business Day')
    nav=stmt.find('ChangeInNAV')
    equity=[x.attrib for x in stmt.iter('EquitySummaryByReportDateInBase') if date(x.attrib['reportDate'])==end]
    require(nav is not None and len(equity)==1,'include Change in NAV and NAV Summary in Base')
    nav=nav.attrib
    eq=equity[0]
    require(eq.get('currency','USD') in ('USD','BASE_SUMMARY') and nav.get('currency','USD') in ('USD','BASE_SUMMARY'),'expected USD base')
    require(abs(num(nav,'endingValue')-num(eq,'total'))<Dec('.03'),'NAV sections disagree')
    require(stmt.find('OpenPositions') is not None or (not num(eq,'stock','0') and not num(eq,'options','0')),'missing Open Positions')
    held={}
    position_ids={}
    for x in stmt.iter('OpenPosition'):
        a=x.attrib
        if a.get('levelOfDetail','SUMMARY')!='SUMMARY':continue
        k,n,s=ident(a)
        require(n not in held and date(a['reportDate'])==end,'duplicate or stale position')
        held[n]=[n,num(a,'position'),num(a,'costBasisPrice'),num(a,'markPrice'),num(a,'positionValue'),num(a,'fifoPnlUnrealized')]
        position_ids[n]=a.get('conid')
    for cat,field in [('S','stock'),('O','options')]:
        v=sum(row[4] for n,row in held.items() if (' ' in n)==(cat=='O'))
        require(abs(v-num(eq,field,'0'))<Dec('.10'),'positions vs NAV mismatch')
    pnl={}
    require(stmt.find('MTMPerformanceSummaryInBase') is not None,'include MTM Performance Summary in Base')
    grand_total=None
    detail_total=Dec(0)
    adjustments=set()
    for x in stmt.iter('MTMPerformanceSummaryUnderlying'):
        a=x.attrib
        total=num(a,'total')
        if a.get('assetCategory')=='' and not any(a.get(k) for k in ('symbol','underlyingSymbol','conid','securityID','underlyingConid')):
            label=a.get('description','').strip().casefold()
            if label in ('other fees','broker interest'):
                require(label not in adjustments,'duplicate MTM account adjustment')
                adjustments.add(label)
                detail_total+=total
                continue
            require(label in ('','total p/l'),'unknown MTM summary row')
            require(grand_total is None,'duplicate MTM grand total')
            grand_total=total
            continue
        detail_total+=total
        if a['assetCategory']=='CASH':continue
        _,n,_=ident(a)
        pnl[n]=pnl.get(n,Dec(0))+total
    if grand_total is not None:
        require(abs(grand_total-detail_total)<Dec('.10'),'MTM grand total differs from detail')
    trades=[]
    for x in stmt.iter('Trade'):
        a=x.attrib
        row,t=execution(a)
        late_fx=not (start<=t.date()<=end)
        if late_fx:
            require(row['k']=='F' and prior_session_fx(stmt,a,t,start,end),'historical correction needs review')
            row.update(day=end.isoformat(),late_fx=True)
        trades.append(row)
    require(not list(stmt.iter('Order')) or trades,'use Trades / Executions')
    if not trades:
        require(not num(nav,'commissions','0') and not num(nav,'forexCommissions','0'),'commission without executions, check Trades section')
    require(not (set(held)|{t['name'] for t in trades if t['k']!='F'})-set(pnl),'missing MTM contract totals')
    flow=sum(num(nav,key,'0') for key in ['depositsWithdrawals','internalCashTransfers','assetTransfers','grantActivity'])
    cash=num(eq,'cash')
    grants=[]
    grant_rows=list(stmt.findall('./StockGrantActivities/StockGrantActivity'))
    grant_value=num(nav,'grantActivity','0')
    opening_cash=None
    if grant_rows or grant_value or any(t.get('late_fx') for t in trades):
        cash_rows=[x.attrib for x in stmt.findall('./CashReport/CashReportCurrency')
                   if x.get('currency')=='BASE_SUMMARY' and date(x.attrib['toDate'])==end]
        require(len(cash_rows)==1 and abs(num(cash_rows[0],'endingCash')-cash)<Dec('.03'),'cash summary mismatch for documented non-standard activity')
        opening_cash=num(cash_rows[0],'startingCash')
    if grant_rows or grant_value:
        require(grant_rows,'include Stock Grant Activity detail')
        net=Dec(0)
        awards={}
        for node in grant_rows:
            a=node.attrib
            require(a.get('accountId')==stmt.attrib.get('accountId') and a.get('accountId'),'wrong stock grant account')
            activity=re.match(r'^Stock Award (Grant|Vesting|Withholding)(?:\s|$)',a.get('activityDescription',''),re.I)
            require(activity,'unsupported stock grant activity')
            kind=activity[1].lower()
            award=date(a['awardDate'])
            vest=date(a['vestingDate']) if a.get('vestingDate') else None
            require(date(a['reportDate'])==end and (award==end if kind=='grant' else vest==end and award<end),'stock grant date mismatch')
            k,n,s=ident(a)
            conid=a.get('conid','')
            require(k=='S' and conid.isdigit() and position_ids.get(n)==conid,'stock grant position identity mismatch')
            qty,price,value,fx=(num(a,key) for key in ('quantity','price','value','fxRateToBase'))
            require((qty<0 if kind=='withholding' else qty>0) and price>0 and fx>0 and abs(qty*price-value)<Dec('.03'),'stock grant value mismatch')
            rows=awards.setdefault((conid,award,vest),{})
            require(kind not in rows,'duplicate or ambiguous stock grant detail')
            rows[kind]=(k,n,s,qty,price,value,fx)
        seen=set()
        for (conid,_,_), rows in awards.items():
            require(conid not in seen,'multiple stock awards for one position are ambiguous')
            seen.add(conid)
            supported=set(rows)=={'grant'} or set(rows)=={'vesting','withholding'}
            require(supported,'unmatched stock award vesting or withholding')
            withholding='withholding' in rows
            k,n,s,qty,price,value,fx=rows['withholding' if withholding else 'grant']
            net+=value*fx
            mtm_rows=[x.attrib for x in stmt.iter('MTMPerformanceSummaryUnderlying') if x.get('conid')==conid]
            require(len(mtm_rows)==1 and num(mtm_rows[0],'closeQuantity')==held[n][1],'stock grant MTM quantity mismatch')
            prior=num(mtm_rows[0],'prevCloseQuantity')
            if withholding:
                vk,vn,vs,vested,*_=rows['vesting']
                require((vk,vn,vs)==(k,n,s) and -qty<=vested<=prior,'stock award not previously held or withholding exceeds vesting')
            t=dt.datetime.combine(end,dt.time(23,59,59),tzinfo=NY)
            grants.append(dict(t=t.strftime('%Y-%m-%d %H:%M:%S'),day=end.isoformat(),ms=int(t.timestamp()*1000),
                               sym=s,name=n,k=k,qty=str(qty),price=0,plot=float(price),side='E',
                               act='股票授予代扣（非成交）' if withholding else '股票授予（非成交）',mtm_prior=str(prior)))
        require(abs(net-grant_value)<Dec('.03'),'stock grant value differs from NAV')
    funding=None
    if eq.get('cashLong') and eq.get('cashShort'):
        pos,neg=num(eq,'cashLong'),num(eq,'cashShort')
        if pos>=0>=neg and abs(pos+neg-cash)<Dec('.02'):
            funding=dict(positive=float(pos),negative=float(neg),source='statement')
    return dict(day=end,opening=num(nav,'startingValue'),nav=num(nav,'endingValue'),cash=cash,funding=funding,held=held,pnl=pnl,flow=flow,trades=sorted(trades,key=lambda t:t['t']),grants=grants,opening_cash=opening_cash)
