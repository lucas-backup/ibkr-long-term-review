"""Offline integration tests with a fabricated report, never send credentials."""
import datetime as dt, hashlib, json, pathlib, tempfile
import xml.etree.ElementTree as ET
from unittest.mock import patch
import service, report, flex, market

def fixture():
    # Keep deployment tests independent of the private account and seed files.
    row=['DEMO',1,100,100,100,0]
    day='2026-12-14'
    snapshot=dict(cash=1000,nav=1100,pnl=0,ret=0,dd=0,flow=0,session=True,
                  funding=None,rows=[['DEMO',1,100,100,'IBKR']])
    bars={'TEST':{'2026-12-15':[100,104,99,102]},'QQQ':{'2025-12-31':[100,101,99,100]}}
    data=dict(records=[],gifts=[],initial={'DEMO':1},bars=bars,hold={'DEMO':100},marks={'DEMO':100},
              cases={},pairs=[],daily={day:snapshot},pnlParts={'DEMO':[0,0]},pnl={'DEMO':0})
    return dict(account=hashlib.sha256(b'dummy').hexdigest(),hold=[row],data=data,
                contracts={'DEMO':['DEMO','1','1',0]},flows=0,allowed=[])

def mock_report(state,day,trade=False):
    end=day.replace('-','')
    x=ET.Element('FlexStatement',accountId='dummy',fromDate=end,toDate=end)
    h=state['data']['daily'][report.last(state)]
    change=2 if trade else 0
    cash=h['cash']-100 if trade else h['cash']
    nav=h['nav']+change
    ET.SubElement(x,'ChangeInNAV',startingValue=str(h['nav']),endingValue=str(nav))
    eq=ET.SubElement(ET.SubElement(x,'EquitySummaryInBase'),'EquitySummaryByReportDateInBase',reportDate=end,total=str(nav),cash=str(cash))
    pos=ET.SubElement(x,'OpenPositions')
    mtm=ET.SubElement(x,'MTMPerformanceSummaryInBase')
    trades=ET.SubElement(x,'Trades')
    amounts={'stock':0,'options':0}
    rows=list(state['hold'])
    if trade:
        rows.append(['TEST',1,100,102,102,2])
        ET.SubElement(trades,'Trade',symbol='TEST',assetCategory='STK',tradePrice='100',quantity='1',dateTime=end+';132000',buySell='BUY',openCloseIndicator='O')
    for n,q,c,p,v,u in rows:
        key='stock' if ' ' not in n else 'options'
        amounts[key]+=float(v)
        a=dict(symbol=n,assetCategory='STK')
        if key=='options':
            s,e,k,cp=n.split()
            a.update(assetCategory='OPT',underlyingSymbol=s,putCall=cp,strike=k,expiry=dt.datetime.strptime(e,'%d%b%y').strftime('%Y%m%d'))
        ET.SubElement(pos,'OpenPosition',**a,reportDate=end,position=str(q),costBasisPrice=str(c),markPrice=str(p),positionValue=str(v),fifoPnlUnrealized=str(u))
        ET.SubElement(mtm,'MTMPerformanceSummaryUnderlying',**a,total=str(change if n=='TEST' else 0))
    for k,v in amounts.items():eq.set(k,str(v))
    return x

def check(browser=False):
    for day, expected in [('2026-07-06','04:15'),('2026-12-16','05:15'),('2026-12-24','02:15')]:
        d=dt.date.fromisoformat(day)
        when=market.check_at(d).astimezone(service.ZONE)
        assert when.strftime('%H:%M')==expected
        assert market.target(when)==d and market.target(when-dt.timedelta(seconds=1))<d
        assert market.next_check(when-dt.timedelta(minutes=1))==when
        assert market.next_check(when)==when+dt.timedelta(minutes=15)
    half=dt.date(2026,12,24)
    assert market.next_check(market.check_at(half),half).date()==dt.date(2026,12,28)
    assert market.target(market.check_at(dt.date(2026,7,3)))==dt.date(2026,7,2)
    base=fixture()
    sample=mock_report(base,'2026-12-15',True)
    assert flex.parse(sample)['funding'] is None
    equity=sample.find('.//EquitySummaryByReportDateInBase')
    equity.set('cashLong','1000')
    equity.set('cashShort','0')
    assert flex.parse(sample)['funding'] is None
    equity.set('cashShort','-100')
    wrapper=ET.Element('FlexQueryResponse')
    ET.SubElement(wrapper,'FlexStatements').append(sample)
    with patch.object(flex,'get',side_effect=[b'<FlexStatementResponse><ReferenceCode>1234</ReferenceCode></FlexStatementResponse>',b'<FlexStatementResponse><ErrorCode>1019</ErrorCode></FlexStatementResponse>',ET.tostring(wrapper)]) as calls,patch.object(flex.time,'sleep'):
        flex.request('TEST-SECRET','42',dt.date(2026,12,15))
        assert calls.call_args_list[0].args[1]['fd']=='20261215' and calls.call_args_list[-1].args[1]['q']=='1234'
    assert flex.ident(dict(assetCategory='OPT',symbol='MOCK  280121C00300000'))[1]=='MOCK 21JAN28 300 C'
    with tempfile.TemporaryDirectory() as tmp:
        service.ROOT=pathlib.Path(tmp)
        service.save(base)
        config={'token':'TEST-SECRET','query':'42'}
        def serve(state,msg):
            for k,v in report.render(state,msg).items():
                assert 'TEST-SECRET' not in v and 'dummy' not in v
                (service.ROOT/k).write_text(v,encoding='utf8')
        with patch.object(service,'publish',serve),patch.object(service,'dt',wraps=dt) as clock:
            clock.datetime.now.return_value=dt.datetime(2026,12,15,16,15,tzinfo=flex.NY)
            clock.date=dt.date
            clock.timedelta=dt.timedelta
            old=mock_report(base,'2026-12-14')
            preview=ET.Element('FlexStatement',accountId='dummy',fromDate='20261215',toDate='20261215')
            ET.SubElement(ET.SubElement(preview,'TradeConfirms'),'TradeConfirm',
                          tradeDate='20261215',tradeTime='132000',symbol='TEST<&',buySell='BUY',quantity='1',price='100')
            def pending(t,q,d=None):
                if q=='42':return old
                assert d==dt.date(2026,12,15)
                return preview
            for _ in range(2):
                assert service.update(dict(config,confirm='43'),pending,lambda s:None)==dt.date(2026,12,14)
            assert not (service.ROOT/'private'/'success').exists()
            assert not service.load()['data']['records']
            for page in ['index.html','charts.html']:
                html=(service.ROOT/page).read_text('utf8')
                assert '等待 2026-12-15 正式账单' in html and html.count('TEST&lt;&amp;')==1
            clock.datetime.now.return_value=dt.datetime(2026,12,16,tzinfo=flex.NY)
            for _ in range(2):
                service.update(config,lambda *args:sample)
            after=service.load()
            assert 'preview' not in after and '成交预览' not in (service.ROOT/'index.html').read_text('utf8')
            assert (service.ROOT/'private'/'success').read_text()=='2026-12-15'
            assert report.last(after)=='2026-12-15' and len(after['data']['records'])==1
            assert after['data']['pnl']['TEST']==2
            assert after['data']['daily']['2026-12-15']['funding']['negative']==-100
            interrupted=mock_report(after,'2026-12-16')
            interrupted.find('.//OpenPosition').set('position','42')
            try:service.update(config,lambda *args:interrupted)
            except flex.Check:pass
            else:raise AssertionError('bad quantity accepted')
            try:service.update(config,lambda *args:(_ for _ in ()).throw(TimeoutError()))
            except TimeoutError:pass
            else:raise AssertionError('expected outage')
            assert service.load()==after
            clock.datetime.now.return_value=dt.datetime(2027,1,6,tzinfo=flex.NY)
            def missing(t,q,d=None):
                if d:raise flex.Check('IBKR Flex 1003')
                return mock_report(after,'2027-01-05')
            try:service.update(config,missing,lambda s:None)
            except flex.Check:pass
            else:raise AssertionError('missing weekday skipped')
            service.update(config,lambda t,q,d=None:mock_report(after,d.isoformat() if d else '2027-01-05'),lambda s:None)
            assert report.last(service.load())=='2027-01-05'
        if browser:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                b=pw.chromium.launch()
                tab=b.new_page()
                errors=[]
                tab.on('pageerror',lambda e:errors.append(str(e)))
                tab.goto((service.ROOT/'index.html').as_uri())
                tab.set_default_timeout(2500)
                assert tab.locator('#ibkrView h1').inner_text()=='买卖与持仓回放'
                assert (service.ROOT/'index.html').read_bytes()==(service.ROOT/'charts.html').read_bytes()
                tab.evaluate("setSymbol('TEST')")
                assert tab.evaluate("lastDay==='2027-01-05' && ev.length===1 && D.daily[lastDay].nav===1102")
                assert tab.evaluate("D.daily[lastDay].funding===null && !!document.querySelector('[data-cash=net]')")
                tab.locator('#allocPrev').click()
                tab.locator('#allocLatest').click()
                assert tab.locator('#allocDate').input_value()=='2027-01-05'
                assert '102.00' in tab.locator('#allocTable [data-s=TEST]').inner_text()
                assert '开多' in tab.locator('#timeline').inner_text()
                assert not errors,errors
                b.close()
    print('Offline tests passed')

if __name__=='__main__':
    import sys
    check('--browser' in sys.argv)
