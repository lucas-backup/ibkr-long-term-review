"""Regression tests for a private, seedless daily deployment. No broker access."""
import datetime as dt
import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest
import flex, market, service, report, preflight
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
            tab.locator('header a').first.click()
            tab.set_default_timeout(3000)
            self.assertTrue(tab.locator('#allocLatest').is_disabled())
            self.assertEqual(tab.locator('#allocDate').input_value(),str(DUE))
            self.assertIn('TEST',tab.locator('#allocTable').inner_text())
            self.assertIn('暂无成交',tab.locator('body').inner_text())
            self.assertNotIn('NaN',tab.locator('body').inner_text())
            self.assertEqual(errors,[])
            browser.close()

if __name__=='__main__':unittest.main()
