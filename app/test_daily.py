"""Regression tests for a private, seedless daily deployment. No broker access."""
import datetime as dt
import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest
import flex, market, service, report, preflight, binance_spot, json
from test_sync import fixture, mock_report

DUE = dt.date(2026,12,15)
CFG = dict(query='42', token='NOT-A-TOKEN', history_days=365)

class DailyTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        for key,value in [('ROOT',self.root), ('SEED',self.root/'absent')]:
            ctx=patch.object(service,key,value)
            ctx.start()
            self.addCleanup(ctx.stop)
        self.calls=[]
        self.base=fixture()

    def fetch(self,t,q,day):
        self.calls.append(day)
        return mock_report(self.base,day.isoformat(),day==DUE)

    def run_sync(self,days=365,fetch=None):
        with patch.object(market,'target',return_value=DUE):
            return service.update(dict(CFG,history_days=days),fetch or self.fetch,lambda _:None)

    def test_full_year_resume(self):
        with patch('builtins.print'):
            self.assertEqual(self.run_sync(),DUE)
        first=dt.date(2025,12,16)
        self.assertEqual(self.calls,[first+i*market.DAY for i in range(365)
                                     if (first+i*market.DAY).weekday()<5])
        state=service.load()
        self.assertEqual(len(state['data']['daily']),365)
        holiday=state['data']['daily']['2026-07-03']
        self.assertTrue(holiday['flex'])
        self.assertFalse(holiday['session'])
        self.assertFalse(state['data']['daily']['2026-07-04']['flex'])
        self.assertTrue(state['data']['daily']['2026-07-06']['session'])
        holiday['session']=True
        service.save(state)
        holiday['session']=False
        self.assertEqual(state['data']['daily'][str(DUE)]['pnl'],2)
        self.assertEqual(state['data']['pnl']['TEST'],2)
        self.calls.clear()
        self.run_sync()
        self.assertEqual(self.calls,[])
        self.assertEqual(service.load(),state)
        for page in (self.root/'site/current').iterdir():
            s=page.read_text()
            self.assertNotIn('NOT-A-TOKEN',s)
            self.assertNotIn('dummy',s)
            self.assertNotIn(state['account'],s)

    def test_reject_gap_or_carried_session_on_resume(self):
        self.run_sync(5)
        state=service.load()
        rows=state['data']['daily']
        rows['2026-12-14']['flex']=False
        service.save(state)
        with self.assertRaisesRegex(flex.Check,'missing trading day'):
            self.run_sync(5)
        rows['2026-12-14']['flex']=True
        del rows['2026-12-13']
        service.save(state)
        with self.assertRaisesRegex(flex.Check,'non-contiguous'):
            self.run_sync(5)

    def test_reject_bad_first(self):
        for mode in ['period','account','mtm','missing_total','nav']:
            stmt=mock_report(self.base,str(DUE),True)
            if mode=='period':stmt.set('fromDate','20251216')
            if mode=='account':stmt.set('accountId','')
            if mode=='mtm':stmt.remove(stmt.find('MTMPerformanceSummaryInBase'))
            if mode=='missing_total':stmt.find('.//MTMPerformanceSummaryUnderlying').attrib.pop('total')
            if mode=='nav':stmt.find('ChangeInNAV').set('endingValue','0')
            with self.assertRaises(flex.Check):self.run_sync(1,lambda *args:stmt)
            self.assertIsNone(service.load(optional=True))

    def test_mtm_grand_total_is_reconciled_not_a_security(self):
        import xml.etree.ElementTree as ET
        stmt = mock_report(self.base, str(DUE), True)
        mtm = stmt.find('MTMPerformanceSummaryInBase')
        total = ET.SubElement(mtm, 'MTMPerformanceSummaryUnderlying',
                              assetCategory='', symbol='', conid='', total='2')
        self.assertEqual(flex.parse(stmt)['pnl']['TEST'], 2)
        total.set('total', '3')
        with self.assertRaisesRegex(flex.Check, 'MTM grand total'):
            flex.parse(stmt)

    def test_mtm_other_fees_are_included_in_grand_total(self):
        import xml.etree.ElementTree as ET
        stmt = mock_report(self.base, str(DUE), True)
        mtm = stmt.find('MTMPerformanceSummaryInBase')
        assert mtm is not None
        ET.SubElement(mtm, 'MTMPerformanceSummaryUnderlying', assetCategory='',
                      description='Other Fees', total='-1')
        ET.SubElement(mtm, 'MTMPerformanceSummaryUnderlying', assetCategory='',
                      description='Broker Interest', total='-3')
        total = ET.SubElement(mtm, 'MTMPerformanceSummaryUnderlying', assetCategory='',
                              description='Total P/L', total='-2')
        self.assertEqual(flex.parse(stmt)['pnl'], {'DEMO': 0, 'TEST': 2})
        total.set('total', '2')
        with self.assertRaisesRegex(flex.Check, 'MTM grand total'):
            flex.parse(stmt)

    def test_stock_award_repairs_positions_without_trade_or_gain(self):
        import xml.etree.ElementTree as ET
        stmt = mock_report(self.base, str(DUE))
        nav = stmt.find('ChangeInNAV')
        eq = stmt.find('.//EquitySummaryByReportDateInBase')
        pos = stmt.find('.//OpenPosition')
        mtm = stmt.find('.//MTMPerformanceSummaryUnderlying')
        assert nav is not None and eq is not None and pos is not None and mtm is not None
        nav.attrib.update(endingValue='1150', grantActivity='50')
        eq.attrib.update(total='1150', stock='150')
        pos.attrib.update(conid='123', position='1.5', positionValue='150')
        mtm.attrib.update(conid='123', prevCloseQuantity='1', closeQuantity='1.5')
        cash = ET.SubElement(stmt, 'CashReport')
        ET.SubElement(cash, 'CashReportCurrency', currency='BASE_SUMMARY',
                      fromDate='20261215', toDate='20261215', startingCash='1000', endingCash='1000')
        grants = ET.SubElement(stmt, 'StockGrantActivities')
        row = ET.SubElement(grants, 'StockGrantActivity', accountId='dummy', conid='123', symbol='DEMO',
                            currency='USD', assetCategory='STK', activityDescription='Stock Award Grant',
                            reportDate='20261215', awardDate='20261215', quantity='.5', price='100',
                            value='50', fxRateToBase='1')
        import copy
        state = copy.deepcopy(self.base)
        self.assertTrue(report.advance(state, stmt))
        self.assertEqual(state['hold'][0][1], 1.5)
        self.assertEqual(state['data']['records'], [])
        self.assertEqual(len(state['data']['gifts']), 1)
        self.assertEqual(state['data']['daily'][str(DUE)]['pnl'], 0)
        self.assertEqual(state['data']['daily'][str(DUE)]['ret'], 0)
        for field, val, error in [('value','49','grant value'),('accountId','other','grant account'),('activityDescription','Other','unsupported stock grant')]:
            with self.subTest(field=field):
                old=row.get(field)
                row.set(field,val)
                with self.assertRaisesRegex(flex.Check,error):
                    report.advance(copy.deepcopy(self.base),stmt)
                row.set(field,old)
        eq.set('cash','999')
        with self.assertRaisesRegex(flex.Check,'cash summary'):
            report.advance(copy.deepcopy(self.base),stmt)

    def test_existing_award_vesting_does_not_add_shares_again(self):
        import copy
        import xml.etree.ElementTree as ET
        stmt = mock_report(self.base, str(DUE))
        nav, eq, pos, mtm = (stmt.find(k) for k in ('ChangeInNAV','.//EquitySummaryByReportDateInBase','.//OpenPosition','.//MTMPerformanceSummaryUnderlying'))
        assert nav is not None and eq is not None and pos is not None and mtm is not None
        nav.attrib.update(endingValue='1075', grantActivity='-25')
        eq.attrib.update(total='1075', stock='75')
        pos.attrib.update(conid='123', position='.75', positionValue='75')
        mtm.attrib.update(conid='123', prevCloseQuantity='1', closeQuantity='.75')
        ET.SubElement(ET.SubElement(stmt,'CashReport'), 'CashReportCurrency', currency='BASE_SUMMARY',
                      fromDate='20261215', toDate='20261215', startingCash='1000', endingCash='1000')
        section=ET.SubElement(stmt,'StockGrantActivities')
        identity=dict(accountId='dummy',conid='123',symbol='DEMO',currency='USD',assetCategory='STK',
                      reportDate='20261215',awardDate='20261001',vestingDate='20261215',price='100',fxRateToBase='1')
        ET.SubElement(section,'StockGrantActivity',**identity,activityDescription='Stock Award Vesting',quantity='.5',value='50')
        withholding=ET.SubElement(section,'StockGrantActivity',**identity,activityDescription='Stock Award Withholding',quantity='-.25',value='-25')
        state=copy.deepcopy(self.base)
        self.assertTrue(report.advance(state,stmt))
        self.assertEqual(state['hold'][0][1], .75)
        self.assertFalse(state['data']['records'])
        self.assertEqual(state['data']['gifts'][0]['act'],'股票授予代扣（非成交）')
        self.assertEqual(state['data']['daily'][str(DUE)]['pnl'],0)
        self.assertEqual(state['data']['daily'][str(DUE)]['ret'],0)
        withholding.set('awardDate','20261002')
        with self.assertRaisesRegex(flex.Check,'unmatched stock award'):
            report.advance(copy.deepcopy(self.base),stmt)

    def test_prior_session_fx_requires_matching_funds_ledger(self):
        import copy
        import xml.etree.ElementTree as ET
        stmt=mock_report(self.base,str(DUE))
        trades=stmt.find('Trades')
        assert trades is not None
        x=ET.SubElement(trades,'Trade',accountId='dummy',assetCategory='CASH',symbol='EUR.USD',conid='123',
                        dateTime='20261214;234501',tradeDate='20261215',reportDate='20261215',tradeID='21',
                        transactionID='43',quantity='10',tradePrice='1.1',buySell='BUY',levelOfDetail='EXECUTION')
        ledger=ET.SubElement(ET.SubElement(stmt,'StmtFunds'),'StatementOfFundsLine',accountId='dummy',
                             assetCategory='CASH',symbol='EUR.USD',conid='123',activityCode='FOREX',
                             date='20261215',reportDate='20261215',tradeID='21',transactionID='43',
                             tradeQuantity='10',tradePrice='1.1',buySell='BUY')
        cash=ET.SubElement(ET.SubElement(stmt,'CashReport'),'CashReportCurrency',currency='BASE_SUMMARY',
                          toDate='20261215',startingCash='1000',endingCash='1000')
        state=copy.deepcopy(self.base)
        self.assertTrue(report.advance(state,stmt))
        trade=state['data']['records'][0]
        self.assertEqual((trade['t'],trade['day']),('2026-12-14 23:45:01','2026-12-15'))
        self.assertTrue(trade['late_fx'])
        self.assertNotIn('tradeID',trade)
        prior=copy.deepcopy(self.base)
        prior['data']['records'].append(dict(trade, day='2026-12-14'))
        with self.assertRaisesRegex(flex.Check,'duplicate historical FX'):
            report.advance(prior,stmt)
        monday=copy.deepcopy(stmt)
        for node in monday.iter():
            for key,value in node.items():
                if value=='20261215':node.set(key,'20261214')
        monday.find('.//Trade').set('dateTime','20261211;234501')
        self.assertEqual(flex.parse(monday)['trades'][0]['day'],'2026-12-14')
        monday.find('.//Trade').set('dateTime','20261210;234501')
        with self.assertRaisesRegex(flex.Check,'historical correction'):
            flex.parse(monday)
        for node, field, bad in [(ledger,'tradeID','5'),(ledger,'tradePrice','2'),(x,'origTradeID','99'),(x,'assetCategory','STK')]:
            previous=node.get(field)
            node.set(field,bad)
            with self.assertRaisesRegex(flex.Check,'historical correction'):
                report.advance(copy.deepcopy(self.base),stmt)
            if previous is None:node.attrib.pop(field)
            else:node.set(field,previous)
        cash.set('startingCash','999')
        with self.assertRaisesRegex(flex.Check,'opening cash'):
            report.advance(copy.deepcopy(self.base),stmt)

    def test_sunday_evening_fx_posts_to_monday_holiday(self):
        import copy
        import xml.etree.ElementTree as ET
        seed=copy.deepcopy(self.base)
        seed['data']['daily']['2026-09-04']=seed['data']['daily'].pop('2026-12-14')
        stmt=mock_report(seed,'2026-09-07')
        trades=stmt.find('Trades')
        assert trades is not None
        row=ET.SubElement(trades,'Trade',accountId='dummy',assetCategory='CASH',symbol='EUR.USD',conid='123',
                         dateTime='20260906;173000',tradeDate='20260907',reportDate='20260907',tradeID='21',
                         transactionID='43',quantity='10',tradePrice='1.1',buySell='BUY',levelOfDetail='EXECUTION')
        ET.SubElement(ET.SubElement(stmt,'StmtFunds'),'StatementOfFundsLine',accountId='dummy',
                      assetCategory='CASH',symbol='EUR.USD',conid='123',activityCode='FOREX',
                      date='20260907',reportDate='20260907',tradeID='21',transactionID='43',
                      tradeQuantity='10',tradePrice='1.1',buySell='BUY')
        ET.SubElement(ET.SubElement(stmt,'CashReport'),'CashReportCurrency',currency='BASE_SUMMARY',
                      toDate='20260907',startingCash='1000',endingCash='1000')
        state=copy.deepcopy(seed)
        self.assertTrue(report.advance(state,stmt))
        self.assertEqual(state['data']['records'][0]['day'],'2026-09-07')
        self.assertEqual(state['data']['records'][0]['t'],'2026-09-06 17:30:00')
        self.assertFalse(state['data']['daily']['2026-09-07']['session'])
        self.assertTrue(state['data']['daily']['2026-09-07']['flex'])
        self.assertFalse(state['data']['daily']['2026-09-06']['flex'])
        row.set('dateTime','20260906;165959')
        with self.assertRaisesRegex(flex.Check,'historical correction'):
            report.advance(copy.deepcopy(seed),stmt)

    def test_real_path_with_mock_transport(self):
        first=mock_report(self.base,str(DUE))
        with patch.object(market,'target',return_value=DUE),patch.object(flex,'request',return_value=first):
            preflight.validate(CFG)
        self.assertIsNone(service.load(optional=True))
        first.set('accountId','different')
        with self.assertRaises(flex.Check):
            self.run_sync(1,lambda *args:first)
        self.assertIsNone(service.load(optional=True))
        self.run_sync(1)

    def test_resume_and_account_guard(self):
        def fail(t,q,day):
            stmt=self.fetch(t,q,day)
            if day==DUE:stmt.set('accountId','wrong')
            return stmt
        with self.assertRaises(flex.Check):self.run_sync(2,fail)
        self.assertEqual(report.last(service.load()),'2026-12-14')
        self.assertFalse((self.root/'private/success').exists())
        self.calls.clear()
        self.run_sync(2)
        self.assertEqual(self.calls,[DUE])
        self.assertEqual(len(service.load()['data']['records']),1)

    def test_cnh_ohlc_order(self):
        with patch.object(report,'get',return_value=b'var data=("2026-12-14,7,6,8,7.1,|2026-12-15,6,7,8,7.1");'):
            self.assertEqual(report.cnh_bars('2026-12-14','2026-12-15'),{'2026-12-14':[7,8,6,7.1]})

    def test_quote_opt_in_and_late_statement(self):
        self.run_sync(2)
        state=service.load()
        self.assertEqual(state['allowed'],[])
        due=DUE+market.DAY
        stamp=lambda d,h:int(dt.datetime.combine(d,dt.time(h),market.NY).timestamp())
        def fetch(url,params,*,timeout):
            import json
            self.assertEqual(params,dict(interval='1d',range='2y'))
            sym=url.rsplit('/',1)[1]
            self.assertIn(sym,['TEST','QQQ'])
            q={'open':[100,10,103],'high':[102,9,108],'low':[99,5,100],'close':[101,8,None]}
            meta=dict(symbol=sym,exchangeTimezoneName='America/New_York',
                      regularMarketTime=stamp(due,16 if sym=='TEST' else 12),
                      regularMarketPrice=106)
            result=dict(meta=meta,timestamp=[stamp(d,10) for d in (DUE-market.DAY,DUE,due)],
                        indicators=dict(quote=[q]))
            return json.dumps(dict(chart=dict(result=[result])))
        with patch.object(report,'get',side_effect=fetch) as get,patch.object(market,'target',return_value=due):
            service.refresh_quotes(state,CFG,'')
            service.refresh_quotes(state,dict(CFG,quotes=True),'')
            get.assert_not_called()
            service.publish_failure(dict(CFG,quotes='replay'),flex.Check('IBKR Flex timeout'))
            self.assertEqual(get.call_count,2)
        saved=service.load()
        self.assertEqual(report.last(saved),str(DUE))
        self.assertEqual(saved['data']['bars']['TEST'][str(due)],[103,108,100,106])
        self.assertNotIn(str(due),saved['data']['bars']['QQQ'])
        self.assertNotIn(str(DUE),saved['data']['bars']['TEST'])
        self.assertIn('15 分钟后重试',(self.root/'site/current/index.html').read_text())
        with patch.object(report,'get',side_effect=TimeoutError()):
            self.assertEqual(report.quotes(saved,replay_symbols=True,through='2026-12-17'),2)
        self.assertEqual(saved,service.load())

    @unittest.skipUnless(__import__('os').getenv('BROWSER_TEST'),'browser opt-in')
    def test_replay_home_and_links(self):
        from playwright.sync_api import sync_playwright
        self.run_sync(2)
        state=service.load()
        data=state['data']
        trade=data['records'][0]
        trade['day']='2026-12-14'
        trade['t']='2026-12-14 11:00:00'
        data['records'].append(dict(trade,i=1,qty=-1,price=104,plot=104,
                                    t='2026-12-15 12:00:00',day=str(DUE),side='S'))
        report.replay(data)
        data['bars']={'TEST':{'2026-12-14':[100,103,99,101],str(DUE):[101,105,100,104],
                              '2026-12-16':[103,109,102,106]}}
        service.publish(state,'末日待同步')
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            tab=browser.new_page()
            errors=[]
            tab.on('pageerror',lambda e:errors.append(str(e)))
            tab.set_default_timeout(2500)
            tab.goto((self.root/'site/current/index.html').as_uri())
            self.assertEqual(tab.locator('#ibkrView h1').inner_text(),'买卖与持仓回放')
            self.assertEqual(tab.locator('section').first.get_attribute('id'),'allocation')
            self.assertEqual(tab.locator('#navValue').text_content(),'$1,102.00')
            tab.locator('#plot').scroll_into_view_if_needed()
            tab.wait_for_function("replayChart.markers.length===2")
            self.assertGreater(tab.locator('#tvChart canvas').count(),0)
            self.assertEqual(tab.evaluate("replayChart.candles.data().map(b=>b.close)"),[101,104,106])
            self.assertEqual(tab.evaluate("replayChart.holding.data().map(b=>b.value)"),[1,0])
            self.assertEqual(tab.evaluate("replayChart.holding.data().at(-1).time"),str(DUE))
            self.assertEqual(tab.evaluate("replayChart.chart.panes().length"),2)
            self.assertTrue(tab.evaluate("pinned===lastDay && !instant"))
            x,y=tab.evaluate('''()=>{
              const rect=$('tvChart').getBoundingClientRect();
              const buy=replayChart.markers.find(g=>g.side==='B');
              return [rect.x+buy.x,rect.y+buy.y]
            }''')
            tab.mouse.move(x,y)
            tab.locator('#tip').wait_for(state='visible')
            self.assertIn('+$4.00',tab.locator('#tip').text_content())
            tab.mouse.click(x,y)
            self.assertEqual(tab.locator('#timeline .active').get_attribute('data-j'),'0')
            self.assertEqual(tab.locator('.tradeLink,#lines').count(),0)
            self.assertIn('1 天',tab.locator('[data-mate]').text_content())
            self.assertEqual(tab.locator('#allocDate').input_value(),str(DUE))
            self.assertIn('$900.00',tab.locator('#allocCenter').inner_text())
            self.assertIn('81.67%',tab.locator('#allocCenter').inner_text())
            self.assertEqual(tab.locator('#allocSlices [data-key]').count(),3)
            tab.locator('[data-mate]').first.click()
            self.assertEqual(tab.locator('#timeline .active').get_attribute('data-j'),'1')
            tab.locator('#allocPrev').click()
            self.assertIn('$1,000.00',tab.locator('#allocCenter').inner_text())
            self.assertEqual(tab.locator('#navValue').text_content(),'$1,100.00')
            tab.locator('#allocLatest').click()
            tab.evaluate("setSymbol('TEST')")
            self.assertEqual(tab.locator('#allocDate').input_value(),str(DUE))
            self.assertEqual(tab.locator('#date').input_value(),str(DUE))
            self.assertNotIn('期权',tab.locator('#allocTable .aRow').first.inner_text())
            self.assertEqual(tab.locator('#allocTable .aOption').count(),0)
            tab.evaluate('''()=>{
              const group=aggregate([['TEST',1,100,100],['TEST 18DEC26 95 C',1,2,200]]);
              const old=D.daily[lastDay].group;
              D.daily[lastDay].group=group;renderAllocation(lastDay);D.daily[lastDay].group=old
            }''')
            self.assertEqual(tab.locator('.aOption').inner_text(),'（含期权 $200.00）')
            self.assertEqual(tab.locator('[data-s=TEST] .aTotal b').inner_text(),'$300.00')
            legs=tab.locator('#allocTable .aLeg')
            self.assertEqual(legs.count(),1)
            for part in ('Call 看涨','$95','2026-12-18 到期','多头 1 张'):
                self.assertIn(part,legs.inner_text())
            tab.evaluate("""()=>{
              const day=D.daily[lastDay],saved=day.group;
              day.group=aggregate([['TEST 15JAN27 95.5 C',2,2,400],['TEST 19FEB27 90 P',-2,1,-200]]);
              renderAllocation(lastDay);day.group=saved
            }""")
            self.assertEqual(legs.count(),2)
            self.assertIn('$95.5',legs.first.inner_text())
            self.assertIn('2027-01-15 到期',legs.first.inner_text())
            for part in ('Put 看跌','$90','2027-02-19 到期','空头 2 张'):
                self.assertIn(part,legs.last.inner_text())
            self.assertEqual(tab.locator('#allocTable .aOption').inner_text(),'（期权 $600.00）')
            self.assertEqual(tab.locator('#allocTable [data-s=TEST]').count(),1)
            tab.set_viewport_size(dict(width=390,height=844))
            self.assertFalse(tab.evaluate("document.documentElement.scrollWidth>innerWidth"))
            tab.locator('#allocPrev').click()
            self.assertEqual(legs.count(),0)
            tab.locator('#allocLatest').click()
            tab.evaluate("D.daily[lastDay].cash=-50;renderAllocation(lastDay)")
            self.assertIn('现金负债',tab.locator('#allocCenter').inner_text())
            self.assertEqual(tab.locator('#navValue').text_content(),'$1,102.00')
            self.assertEqual(tab.locator('#allocSlices [data-key]').count(),2)
            tab.evaluate("Object.assign(D.daily[lastDay],{group:[],gross:0,cash:100});renderAllocation(lastDay)")
            self.assertIn('100.00%',tab.locator('#allocCenter').inner_text())
            tab.set_viewport_size(dict(width=390,height=844))
            tab.locator('#annual').click()
            self.assertFalse(tab.evaluate("document.documentElement.scrollWidth>innerWidth"))
            tab.wait_for_function("replayChart.chart.paneSize().width<390")
            self.assertEqual(tab.evaluate("replayChart.markers.length"),2)
            self.assertTrue(tab.evaluate("replayChart.markers.every(g=>isFinite(g.x)&&isFinite(g.y))"))
            tab.evaluate("D.bars.TEST={};setSymbol('TEST')")
            tab.wait_for_function("replayChart.markers.length===2")
            self.assertIn('暂无日线',tab.locator('#source').text_content())
            self.assertEqual(tab.evaluate("replayChart.candles.data()"),[])
            # Rapid taps on a grouped badge must advance to the second execution.
            tab.evaluate('''()=>{
              D.records.splice(1,0,{...D.records[0],i:2,t:'2026-12-14 11:01:00'});
              setSymbol('TEST');
            }''')
            tab.locator('#plot').scroll_into_view_if_needed()
            tab.wait_for_function("replayChart.markers.some(g=>g.rows.length===2)")
            x,y=tab.evaluate('''()=>{
              const rect=$('tvChart').getBoundingClientRect();
              const buy=replayChart.markers.find(g=>g.side==='B');
              return [rect.x+buy.x,rect.y+buy.y]
            }''')
            tab.mouse.dblclick(x,y)
            self.assertEqual(tab.evaluate("instant.i"),2)
            self.assertEqual(tab.locator('#allocDate').input_value(),str(DUE))
            self.assertEqual(errors,[])
            browser.close()

    def test_order_history_preserves_fills(self):
        self.run_sync(2)
        state=service.load()
        row=state['data']['records'][0]
        row.pop('orderKey')
        row['realized']=4.5
        service.save(state)
        stmt=mock_report(self.base,str(DUE),True)
        stmt.find('.//Trade').set('ibOrderID','1234567890123456789')
        def history(t,q,start,through):
            self.assertEqual((start,through),(DUE,DUE))
            return stmt
        with patch.object(market,'target',return_value=DUE):
            service.update(dict(CFG,history_days=2),self.fetch,lambda _:None,history_request=history)
        updated=service.load()
        enriched=updated['data']['records'][0]
        self.assertEqual(enriched['orderKey'],flex.order_key(stmt.find('.//Trade').attrib))
        self.assertTrue(enriched['orderKey'])
        self.assertIsNone(flex.order_key({'ibOrderID':'0'}))
        self.assertNotIn('1234567890123456789',(self.root/'site/current/index.html').read_text())
        self.assertEqual(enriched['realized'],4.5)
        self.assertEqual(updated['data']['daily'],state['data']['daily'])
        report.fill_realized(updated,lambda a,b:self.fail('repeated enrichment'))

    def test_realized_history_reconciles_before_enrichment(self):
        from copy import deepcopy
        self.run_sync(2)
        state=service.load()
        old=state['data']['records'][0]
        old.pop('realized')
        sample=mock_report(self.base,str(DUE),True)
        trade=sample.find('.//Trade')
        trade.set('fifoPnlRealized','3.25')
        self.assertEqual(flex.parse(sample)['trades'][0]['realized'],3.25)
        before=deepcopy(state)
        sample.set('accountId','other')
        with self.assertRaises(flex.Check):
            report.fill_realized(state,lambda a,b:sample)
        sample.set('accountId','dummy')
        trade.set('tradePrice','101')
        with self.assertRaises(flex.Check):
            report.fill_realized(state,lambda a,b:sample)
        self.assertEqual(state,before)
        trade.set('tradePrice','100')
        report.fill_realized(state,lambda a,b:sample)
        self.assertEqual(old.pop('realized'),3.25)
        self.assertEqual(state,before)
        state['data']['records'].append(dict(old,i=1))
        other=deepcopy(trade)
        other.set('fifoPnlRealized','4')
        sample.find('Trades').append(other)
        report.fill_realized(state,lambda a,b:sample)
        self.assertEqual([r['realized'] for r in state['data']['records']],[None,None])
        report.fill_realized(state,lambda a,b:self.fail('repeated enrichment'))

    @unittest.skipUnless(__import__('os').getenv('BROWSER_TEST'),'browser opt-in')
    def test_activity_by_execution(self):
        from playwright.sync_api import sync_playwright
        self.run_sync(2)
        state=service.load()
        data=state['data']
        stock=data['records'][0]
        # Separate fills at the same second must remain individually replayable.
        data['records']=[dict(stock,i=i,t=str(DUE)+f' 09:{2*i:02d}:00') for i in range(7)]
        data['records'].extend([
            dict(stock,i=7,t=str(DUE)+' 10:00:00',qty=2,price=101,realized=2),
            dict(stock,i=10,t=str(DUE)+' 10:00:00',qty=1,price=100,realized=-1),
            dict(stock,i=11,t=str(DUE)+' 10:01:00',qty=1,price=102,realized=3)])
        data['records'].extend([
            dict(stock,i=8,sym='DEMO',name='DEMO',qty=-1,side='S',realized=2.25),
            dict(stock,i=9,name='TEST 18DEC26 95 P',k='O',t=str(DUE)+' 11:00:00')])
        report.replay(data)
        state['preview']=dict(day='2026-12-16',rows=[
            ['10:00:01','TEST','买入','2','11','USD'],['10:00:03','TEST','买入','1','14','USD']])
        service.publish(state,'test')
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            tab=browser.new_page()
            errors=[]
            tab.on('pageerror',lambda e:errors.append(str(e)))
            tab.set_default_timeout(3000)
            tab.goto((self.root/'site/current/index.html').as_uri())
            self.assertEqual(tab.locator('#previewTrades tbody tr').count(),1)
            self.assertIn('均价 12',tab.locator('#previewTrades tbody').inner_text())
            tab.locator('#previewSplit').click()
            self.assertEqual(tab.locator('#previewTrades tbody tr').count(),2)
            tab.locator('#previewSplit').click()
            for w in (1380,390):
                tab.set_viewport_size(dict(width=w,height=850))
                self.assertEqual(tab.locator('#allocation,#account,#activity,#instrument').evaluate_all(
                    'els=>els.map(el=>el.id)'),['allocation','account','activity','instrument'])
                self.assertTrue(tab.locator('#instrument h2').is_visible())
                self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))
                rows=tab.locator('#activityRows > button')
                ids=lambda:rows.evaluate_all('els=>els.map(b=>b.hasAttribute("aria-expanded")?null:+b.dataset.fill)')
                self.assertEqual(ids(),[8,9,None,6,5,4,3,2])
                group=rows.nth(2)
                for expected in ('3 笔成交','4 股 · 均价 101','7 → 11','+$4.00'):
                    self.assertIn(expected,group.inner_text())
                group.click()
                details=tab.locator('#activityRows .fills button')
                self.assertEqual(details.evaluate_all('els=>els.map(b=>+b.dataset.fill)'),[11,10,7])
                details.last.click()
                self.assertEqual(tab.evaluate("intraday(instant).rows.find(r=>r[0]==='TEST')[1]"),9)
                self.assertEqual(tab.locator('#timeline button').count(),9)
                self.assertIn('7 → 11',tab.locator('#timeline .active').inner_text())
                tab.locator('#next').click()
                self.assertEqual(tab.evaluate('instant.i'),9)
                tab.locator('#prev').click()
                self.assertEqual(tab.evaluate('instant.i'),11)
                tab.locator('#splitFills').click()
                self.assertEqual(tab.locator('#timeline button').count(),11)
                tab.locator('#prev').click()
                self.assertEqual(tab.evaluate('instant.i'),10)
                tab.locator('#splitFills').click()
                group.click()
                self.assertFalse(details.first.is_visible())
                self.assertIn('+$2.25',rows.first.inner_text())
                self.assertIn('TEST 18DEC26 95 P',rows.nth(1).inner_text())
                rows.first.click()
                self.assertEqual(tab.evaluate('[sym,instant.i]'),['DEMO',8])
                tab.locator('#olderTrades').click()
                self.assertEqual(ids(),[1,0])
                self.assertTrue(tab.locator('#olderTrades').is_disabled())
                rows.last.click()
                self.assertEqual(tab.evaluate('[sym,instant.i]'),['TEST',0])
                self.assertEqual(tab.evaluate("intraday(instant).rows.find(r=>r[0]==='TEST')[1]"),1)
                tab.locator('#newerTrades').click()
                self.assertTrue(tab.locator('#newerTrades').is_disabled())
            self.assertEqual(tab.evaluate('''()=>{
                const row=(i,t,extra={})=>({i,t:'2026-12-15 '+t,name:'ABC',k:'S',qty:1,side:'B',...extra});
                return fillGroups([row(0,'10:00:00'),row(1,'10:00:55'),row(2,'10:01:01'),
                    row(3,'10:01:02',{side:'S',qty:-1}),row(4,'10:01:03'),row(5,'10:01:04',{side:'E'}),
                    row(6,'10:01:05',{orderKey:'A'}),row(7,'10:13:30',{orderKey:'A'}),
                    row(8,'10:13:30',{name:'ABC 18DEC26 95 P',k:'O'})]).map(g=>g.map(r=>r.i))
            }'''),[[0,1],[2],[3],[4],[5],[6,7],[8]])
            self.assertEqual(errors,[])
            browser.close()

    @unittest.skipUnless(__import__('os').getenv('BROWSER_TEST'),'browser opt-in')
    def test_mt5_range_and_pnl(self):
        from playwright.sync_api import sync_playwright
        self.run_sync(2)
        state=service.load()
        data=state['data']
        base=data['records'][0]
        data['records']=[]
        days=[(DUE-dt.timedelta(days=i)).isoformat() for i in range(45,-1,-1)]
        data['daily']={day:dict(data['daily'][str(DUE)]) for day in days}
        data['bars']={'TEST':{day:[100,107,99,104] for day in days}}
        for j in range(16):
            opt=j>=14
            d=days[2*j+3]
            buy=j%2==0
            price=(2 if buy else 3) if opt else (100 if buy else 104)
            data['records'].append(dict(base,i=j,t=d+' 11:00:00',day=d,
                name='TEST 18DEC26 95 C' if opt else 'TEST',k='O' if opt else 'S',
                qty=1 if buy else -1,price=price,plot=price,side='B' if buy else 'S',
                realized=3.25 if j==1 else None))
        report.replay(data)
        service.publish(state,'test')
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            tab=browser.new_page(viewport={'width':1440,'height':900},has_touch=True)
            errors=[]
            tab.on('pageerror',lambda e:errors.append(str(e)))
            tab.set_default_timeout(3000)
            tab.goto((self.root/'site/current/index.html').as_uri())
            tab.locator('#plot').scroll_into_view_if_needed()
            tab.wait_for_function('replayChart.markers.length===16')
            self.assertIn('$0.00',tab.locator('#timeline .result').first.inner_text())
            self.assertIn('+$3.25',tab.locator('#timeline .result').nth(1).inner_text())
            self.assertIn('≈ +$100.00',tab.locator('#timeline .result').last.inner_text())
            self.assertIn('+$127.25',tab.locator('#totals').inner_text())
            self.assertTrue(tab.evaluate("replayChart.markers.filter(g=>g.opt).every(g=>g.y>replayChart.chart.paneSize().height-54)"))
            tab.locator('#connections').select_option('all')
            tab.wait_for_function('replayChart.linkCount===8')
            tab.locator('#connections').select_option('off')
            tab.wait_for_function('replayChart.linkCount===0')
            tab.locator('#timeline button').nth(1).click()
            tab.locator('#connections').select_option('auto')
            tab.wait_for_function('replayChart.linkCount===1')
            width='()=>{const r=replayChart.chart.timeScale().getVisibleLogicalRange();return r.to-r.from}'
            for method in ('button','shift','touch'):
                if method=='touch':
                    tab.set_viewport_size({'width':390,'height':844})
                    tab.wait_for_function('replayChart.chart.paneSize().width<390')
                tab.locator('#annual').click()
                tab.wait_for_function('replayChart.chart.timeScale().getVisibleLogicalRange().from<0')
                original=tab.evaluate(width)
                if method!='shift':tab.locator('#brush').click()
                tab.locator('#plot').scroll_into_view_if_needed()
                rect=tab.locator('#plot').bounding_box()
                start,finish=[rect['x']+rect['width']*u for u in (.55,.2)]
                y=rect['y']+80
                if method=='touch':
                    client=tab.context.new_cdp_session(tab)
                    for event,x in [('touchStart',start),('touchMove',finish),('touchEnd',finish)]:
                        client.send('Input.dispatchTouchEvent',dict(type=event,touchPoints=[] if event=='touchEnd' else [dict(x=x,y=y)]))
                else:
                    if method=='shift':tab.keyboard.down('Shift')
                    tab.mouse.move(start,y)
                    tab.mouse.down()
                    tab.mouse.move(finish,y+10,steps=5)
                    self.assertTrue(tab.locator('#rangeBand').is_visible())
                    tab.mouse.up()
                    if method=='shift':tab.keyboard.up('Shift')
                tab.wait_for_function('replayChart.chart.timeScale().getVisibleLogicalRange().from>0')
                self.assertLess(tab.evaluate(width),original*.7)
                self.assertEqual(tab.evaluate('instant.i'),1)
                tab.locator('#undoRange').click()
                tab.wait_for_function('replayChart.chart.timeScale().getVisibleLogicalRange().from<0')
                self.assertAlmostEqual(tab.evaluate(width),original,places=2)
            self.assertFalse(tab.evaluate('document.documentElement.scrollWidth>innerWidth'))
            self.assertEqual(errors,[])
            browser.close()

    def test_spot_read_only_and_hot_reload(self):
        self.run_sync(2)
        path=self.root/'private'/'binance.json'
        monitor=binance_spot.Monitor(path)
        self.assertFalse(monitor.poll())
        key,secret='A'*64,'B'*64
        path.write_text(json.dumps(dict(api_key=key,api_secret=secret)))
        path.chmod(0o644)
        with patch.object(binance_spot,'request') as api:
            self.assertTrue(monitor.poll())
            self.assertIn('600',monitor.current['error'])
            api.assert_not_called()
        path.chmod(0o600)
        with patch.object(binance_spot,'request',return_value={'enableReading':True,'enableWithdrawals':True}) as api:
            self.assertTrue(monitor.poll())
            self.assertIn('读取',monitor.current['error'])
            self.assertEqual(api.call_count,1)
        monitor.due=0
        ledger=(path.parent/'state.json').read_bytes()
        with patch.object(binance_spot,'request',side_effect=[
            dict(enableReading=True,enableSpotAndMarginTrading=False,enableWithdrawals=False),
            dict(accountType='SPOT',balances=[
                dict(asset='BTC',free='.1',locked='.2'),dict(asset='USDT',free='25',locked='0'),
                dict(asset='XYZ',free='4',locked='0'),dict(asset='NOPRICE',free='5',locked='0')]),
            dict(total=1,rows=[dict(asset='XYZ',totalAmount='1')]),
            [dict(assetCode='TESTB',underlyingEquitySymbol='TEST')],
            [dict(walletName='Funding',assetBalances=[
                dict(asset='TESTB',free='1',locked='0',btcValuation='0.02'),
                dict(asset='USDT',free='9000',locked='0')])],
            [dict(symbol='BTCUSDT',price='1000'),dict(symbol='XYZBTC',price='0.001')]
        ]) as api,patch.object(service,'spot',monitor):
            self.assertTrue(monitor.poll())
            self.assertEqual([r['value'] for r in monitor.current['rows']],[300,25,20,5,None])
            self.assertFalse(monitor.poll())
            self.assertEqual(api.call_count,6)
            api.assert_called_with(binance_spot.PRICES)
            service.write_pages(service.published)
            html=(self.root/'site/current/index.html').read_text()
            self.assertIn('NOPRICE',html)
            self.assertNotIn(key,html)
            self.assertNotIn(secret,html)
            self.assertEqual(ledger,(path.parent/'state.json').read_bytes())
            path.unlink()
            self.assertTrue(monitor.poll())
            service.write_pages(service.published)
            self.assertNotIn('NOPRICE',(self.root/'site/current/index.html').read_text())

    def test_flexible_pagination_and_duplicate(self):
        page=lambda asset:dict(total=2,rows=[dict(asset=asset,totalAmount='1')])
        with patch.object(binance_spot,'request',side_effect=[page('XYZ'),page('USDT')]) as api:
            self.assertEqual(binance_spot.flexible(None),{'XYZ':1,'USDT':1})
            api.assert_called_with(binance_spot.EARN,None,page=2)
        with patch.object(binance_spot,'request',side_effect=[page('XYZ'),page('XYZ')]):
            with self.assertRaises(ValueError):
                binance_spot.flexible(None)

    def test_flexible_and_stocks(self):
        def balance(asset,amount,btc='0'):
            return dict(asset=asset,free=amount,locked='0',btcValuation=btc)
        with patch.object(binance_spot,'request',side_effect=[
            dict(enableReading=True,enableSpotAndMarginTrading=False,enableWithdrawals=False),
            dict(accountType='SPOT',balances=[balance('LDUSDT','2'),balance('USDT','3'),
                 balance('LDO','2'),balance('TESTB','1'),balance('DUST','4.999')]),
            dict(total=1,rows=[dict(asset='USDT',totalAmount='2')]),
            [dict(assetCode='TESTB',underlyingEquitySymbol='TEST')],
            [dict(walletName='Spot',assetBalances=[balance('TESTB','1','0.01')]),
             dict(walletName='Funding',assetBalances=[balance('TESTB','2','0.02'),balance('EQ_ABC','1','0.02')])],
            [dict(symbol='BTCUSDT',price='1000'),dict(symbol='DUSTUSDT',price='1'),dict(symbol='LDOUSDT',price='3')]
        ]):
            result=binance_spot.snapshot(None)
            self.assertEqual(result['warnings'],[])
            self.assertEqual(result['total'],65.999)
            self.assertEqual([(r['asset'],r['value']) for r in result['rows']],
                             [('TESTB',30),('EQ_ABC',20),('LDO',6),('USDT',5)])

    def test_spot_network_and_permissions(self):
        for flag in ('enableSpotAndMarginTrading','enableFutures','permitsUniversalTransfer','enableInternalTransfer'):
            with self.assertRaises(binance_spot.Unavailable):
                binance_spot.check_permissions({'enableReading':True,'enableWithdrawals':False,
                                                'enableSpotAndMarginTrading':False,flag:True})
        with self.assertRaises(ValueError):
            binance_spot.holdings([dict(asset='<script>',free='1',locked='0')],[])
        with patch.object(binance_spot,'credentials',return_value=('test','private')), \
             patch.object(binance_spot,'request',side_effect=RuntimeError('private')):
            monitor=binance_spot.Monitor(None)
            monitor.poll()
            self.assertNotIn('private',monitor.current['error'])
        with patch.object(binance_spot.urllib.request,'build_opener') as build:
            opener=build.return_value
            opener.open.return_value.__enter__.return_value.read.return_value=b'{}'
            binance_spot.request(binance_spot.ACCOUNT,('example','private'))
            req=opener.open.call_args.args[0]
            self.assertEqual(req.get_method(),'GET')
            self.assertEqual(req.host,'api.binance.com')
            self.assertIn('signature=',req.full_url)
            self.assertNotIn('private',req.full_url)
            self.assertNotIn('example',req.full_url)
            binance_spot.request(binance_spot.FUNDING,('example','private'))
            lookup=opener.open.call_args.args[0]
            self.assertEqual(lookup.get_method(),'POST')
            self.assertIn(b'needBtcValuation=true',lookup.data)
            self.assertIn(b'signature=',lookup.data)
            binance_spot.request(binance_spot.PRICES)
            self.assertNotIn('X-mbx-apikey',opener.open.call_args.args[0].headers)
            with self.assertRaises(ValueError):
                binance_spot.request('/api/v3/order')

    @unittest.skipUnless(__import__('os').getenv('BROWSER_TEST'),'browser opt-in')
    def test_spot_navigation(self):
        from playwright.sync_api import sync_playwright
        self.run_sync(2)
        monitor=binance_spot.Monitor(None)
        monitor.current=dict(at=1797489917,rows=[
            dict(asset='BTC',amount='0.04',locked='0.01',earn='0.002',kind='',value=2000),
            dict(asset='EQ_TEST',amount='1',locked='0',earn='0',kind='股票',value=10)],
            total=2010,warnings=[],hasStocks=True,hasEarn=True)
        with patch.object(service,'spot',monitor):
            service.write_pages(service.published)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            tab=browser.new_page()
            errors=[]
            tab.on('pageerror',lambda e:errors.append(str(e)))
            tab.set_default_timeout(2500)
            tab.goto((self.root/'site/current/index.html').as_uri()+'#binance')
            banner=tab.locator('#riskBanner')
            self.assertEqual(banner.text_content().strip(),'控制风险，控制情绪！')
            for w in (1380,390):
                tab.set_viewport_size(dict(width=w,height=850))
                tab.locator('#spotTab').click()
                self.assertTrue(banner.is_visible())
                self.assertTrue(banner.evaluate('el=>el.scrollWidth<=el.clientWidth'))
                self.assertIn('2,010.00',tab.locator('#spotRing').inner_text())
                self.assertIn('0.01',tab.locator('#spotTable').inner_text())
                self.assertIn('股票',tab.locator('#spotTable').inner_text())
                self.assertIn('0.002',tab.locator('#spotTable').inner_text())
                self.assertFalse(tab.locator('#allocation').is_visible())
                self.assertFalse(tab.evaluate("document.documentElement.scrollWidth>innerWidth"))
                tab.locator('#ibkrTab').click()
                self.assertTrue(banner.is_visible())
                self.assertEqual(tab.locator('#navValue').inner_text(),'$1,102.00')
                self.assertEqual(tab.locator('#allocDate').input_value(),str(DUE))
                self.assertFalse(tab.evaluate("document.documentElement.scrollWidth>innerWidth"))
                self.assertFalse(tab.locator('#spotTable').is_visible())
            self.assertEqual(errors,[])
            browser.close()

    def test_pending(self):
        def pending(t,q,day):
            if day==DUE:raise flex.Check('IBKR Flex 1003')
            return self.fetch(t,q,day)
        self.assertEqual(self.run_sync(2,pending),DUE-market.DAY)
        self.assertIn('等待', (self.root/'site/current/index.html').read_text())
        self.assertFalse((self.root/'private/success').exists())

    def test_baseline_no_double_count(self):
        self.run_sync(1)
        s=service.load()
        self.assertEqual(s['data']['records'],[])
        self.assertEqual(s['data']['initial']['TEST'],'1')
        self.assertEqual(s['data']['daily'][str(DUE)]['pnl'],0)
        self.assertTrue(report.advance(s,mock_report(s,'2026-12-16')))
        self.assertEqual(len(s['hold']),2)

    @unittest.skipUnless(__import__('os').getenv('BROWSER_TEST'),'browser opt-in')
    def test_no_trades_browser(self):
        from playwright.sync_api import sync_playwright
        self.run_sync(1)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            tab=browser.new_page()
            errors=[]
            tab.on('pageerror', lambda e:errors.append(str(e)))
            tab.goto((self.root/'site/current/index.html').as_uri())
            tab.locator('header a[href="#account"]').click()
            tab.set_default_timeout(3000)
            self.assertTrue(tab.locator('#allocLatest').is_disabled())
            self.assertEqual(tab.locator('#allocDate').input_value(),str(DUE))
            self.assertIn('TEST',tab.locator('#allocTable').inner_text())
            self.assertIn('暂无成交',tab.locator('#activityRows').inner_text())
            self.assertFalse(tab.locator('#activityNav').is_visible())
            self.assertNotIn('NaN',tab.locator('body').inner_text())
            self.assertEqual(errors,[])
            browser.close()

if __name__=='__main__':unittest.main()
