"""Read only. Verify a recent single-day report before starting the backfill."""
import json
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
import daily, flex, market, report, service

def validate(cfg, path=None):
    if path:
        raw = Path(path).read_bytes()
        flex.require(len(raw)<=16_000_000 and b'<!DOCTYPE' not in raw.upper() and b'\x00' not in raw, 'invalid XML')
        docs = ET.fromstring(raw).findall('./FlexStatements/FlexStatement')
        flex.require(len(docs)==1, 'select exactly one account')
        stmt=docs[0]
    else:
        day=market.target(service.now())
        for i in range(2):
            try:
                stmt=flex.request(cfg['token'],cfg['query'],day)
                break
            except flex.Check as exc:
                if str(exc)!='IBKR Flex 1003' or i:raise
                day-=market.DAY
                while not market.session(day):day-=market.DAY
                time.sleep(7)
        flex.require(flex.date(stmt.get('toDate'))==day, 'date override ignored')
    state=daily.baseline(stmt,cfg.get('account_sha256'))
    pages=report.render(state,'首份账单校验')
    flex.require(all(pages.get(k) for k in ('index.html','charts.html')), 'render failed')
    if not path:
        pin=service.ROOT/'private'/'account.sha256'
        pin.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        if pin.exists():
            flex.require(pin.read_text().strip()==state['account'], 'wrong preflight account')
        else:
            with pin.open('x') as f:f.write(state['account'])
    print('DAILY_OK', report.last(state), 'NAV, positions, MTM, render')
    return state

if __name__=='__main__':
    try:
        if len(sys.argv)==2:validate({},sys.argv[1])
        else:validate(json.loads(service.CONF.read_text()))
    except Exception as exc:
        print('DAILY_FAILED',str(exc) if isinstance(exc,flex.Check) else type(exc).__name__)
        sys.exit(1)
