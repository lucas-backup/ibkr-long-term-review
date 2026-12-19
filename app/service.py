import datetime as dt
import json, os, sys, time, uuid, shutil, hashlib
from pathlib import Path
from zoneinfo import ZoneInfo
import flex, report, market, daily, binance_spot
from flex import Check, require

ZONE=ZoneInfo('Asia/Shanghai')
ROOT=Path(os.environ.get('REPORT_HOME','/reports'))
SEED=Path(os.environ.get('REPORT_SEED','/seed'))
CONF=Path(os.environ.get('REPORT_CONFIG','/private/flex.json'))
def now():return dt.datetime.now(ZONE)

def load(optional=False):
    state=ROOT/'private'/'state.json'
    if state.exists():return json.loads(state.read_text('utf8'))
    if optional and not (SEED/'index.html').exists():
        require(not (ROOT/'private'/'success').exists() and not (ROOT/'site'/'current').exists(),
                'missing state for existing reports')
        return None
    return report.baseline(SEED)

def save(state):
    p=ROOT/'private'/'state.json'
    p.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    temp=p.with_suffix('.tmp')
    temp.write_text(report.dump(state),encoding='utf8')
    temp.replace(p)

# Only keep rendered IBKR pages in memory. Binance refreshes neither call
# Flex nor mutate its ledger, success marker, retry schedule or status text.
spot = None
published = None

def publish(state,status):
    global published
    pages=report.render(state,status)
    write_pages(pages)
    published=pages

def write_pages(pages):
    root=ROOT/'site'
    root.mkdir(parents=True,exist_ok=True)
    dest=root/('v-'+uuid.uuid4().hex)
    dest.mkdir()
    for name,page in pages.items():
        if spot and spot.current:
            page=page.replace('const SPOT=null;', 'const SPOT='+report.dump(spot.current)+';', 1)
        (dest/name).write_text(page,encoding='utf8')
    # Both files in a generation move together. No raw data or credentials under site.
    link=root/'current'
    pending=root/('next-'+uuid.uuid4().hex)
    pending.symlink_to(dest.name,target_is_directory=True)
    pending.replace(link)
    for path in sorted(root.glob('v-*'),key=lambda p:p.stat().st_mtime,reverse=True)[3:]:
        if path!=dest and not path.is_symlink():shutil.rmtree(path)

def update(cfg,request=flex.request,pause=time.sleep,*,history_request=None):
    state=load(optional=bool(cfg.get("history_days")))
    token=cfg['token']
    query=cfg['query']
    require(token and query.isdigit(),'missing Flex configuration')
    current=dt.datetime.now(flex.NY)
    due=market.target(current)
    if cfg.get('history_days'):
        start=dt.date.fromisoformat(report.last(state)) if state else dt.date.min
        pin=ROOT/'private'/'account.sha256'
        if not pin.exists():pin=SEED/'account.sha256'
        state=daily.sync(state,cfg,due,request,pause,save,
                         pin.read_text().strip() if pin.is_file() else cfg.get('account_sha256'))
        end=dt.date.fromisoformat(report.last(state))
    else:
        start=dt.date.fromisoformat(report.last(state))
        try:
            latest=request(token,query)
        except Check as exc:
            if str(exc)!='IBKR Flex 1003' or start>=due:raise
            latest=None
        end=start
        if latest is not None:
            require(hashlib.sha256(latest.attrib.get('accountId','').encode()).hexdigest()==state['account'],'wrong main account or account alias')
            end=flex.date(latest.attrib['toDate'])
            require(end<=current.date(),'future statement')
            require(end>=start,'stale Flex query')
            if start==end:report.advance(state,latest)
        cursor=start+dt.timedelta(days=1)
        while cursor<=end:
            if cursor.weekday()>=5 and cursor<end:
                cursor+=dt.timedelta(days=1)
                continue
            if cursor==end:stmt=latest
            else:
                pause(7)
                try:stmt=request(token,query,cursor)
                except Check as exc:
                    if str(exc)!='IBKR Flex 1003' or market.session(cursor):raise
                    # A non-reporting holiday is safe to bridge only if balances reconcile.
                    cursor+=dt.timedelta(days=1)
                    continue
                actual=flex.date(stmt.attrib['toDate'])
                require(actual==cursor or (actual<cursor and not market.session(cursor)),'date override ignored')
            if report.advance(state,stmt):
                save(state)
                print('Validated',report.last(state),flush=True)
            cursor+=dt.timedelta(days=1)
        require(report.last(state)==end.isoformat(),'missing final day')
    msg=f'已对账至 {end} · '+now().strftime('%m-%d %H:%M')+' 北京时间检查'
    if state.get('preview',{}).get('day')!=due.isoformat() or end>=due or not cfg.get('confirm'):
        state.pop('preview',None)
    if end<due:
        msg+=f' · 等待 {due} 正式账单 · 15 分钟后重试'
        if cfg.get('confirm'):
            try:
                pause(7)
                stmt=request(token,cfg['confirm'],due)
                state['preview']=flex.confirmations(stmt,due,state['account'])
            except Exception:
                msg+=' · 成交预览暂未刷新'
    if history_request:
        def fetch_history(a,b):
            if start!=end or end<due:pause(7)
            return history_request(token,query,a,through=b)
        try:
            report.fill_realized(state,fetch_history)
        except Exception:
            # Optional history enrichment cannot hold up the daily statement.
            print('Execution details unavailable, keeping the saved ledger',flush=True)
    msg=refresh_quotes(state,cfg,msg)
    save(state)
    publish(state,msg)
    if end>=due:(ROOT/'private'/'success').write_text(end.isoformat(),encoding='ascii')
    print('Published',end,msg,flush=True)
    return end

def refresh_quotes(state,cfg,msg):
    mode=cfg.get('quotes',False)
    if mode is True or mode=='replay':
        failed=report.quotes(state,replay_symbols=mode=='replay',through=market.target(now()).isoformat())
        if failed:msg+=' · '+str(failed)+' 个行情请求未成功'
    else:msg+=' · 行情自动更新未启用'
    return msg

def publish_failure(cfg,exc):
    previous=load(optional=True)
    if not previous:return
    reason='账单核对未通过' if isinstance(exc,Check) else '同步暂时失败'
    if isinstance(exc,Check) and str(exc).startswith('IBKR Flex '):
        reason='IBKR 暂未返回有效日报'
    msg=f"{reason} · 已对账至 {report.last(previous)} · {now():%m-%d %H:%M} 北京时间检查 · 15 分钟后重试"
    msg=refresh_quotes(previous,cfg,msg)
    if cfg.get('quotes'):save(previous)
    publish(previous,msg)

def health():
    # Allow 24 hours for the broker to publish. Closed days do not count.
    through=dt.date.fromisoformat((ROOT/'private'/'success').read_text('ascii'))
    require(through>=market.target(now()-market.DAY),'overdue statement')

def run():
    global spot
    import fcntl
    ROOT.mkdir(parents=True,exist_ok=True)
    lock=(ROOT/'run.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    cfg=json.loads(CONF.read_text(encoding='utf8'))
    if os.environ.get('IBKR_HISTORY_DAYS'):
        cfg['history_days']=int(os.environ['IBKR_HISTORY_DAYS'])
    if not (ROOT/'site'/'current'/'index.html').exists():
        previous=load(optional=bool(cfg.get('history_days')))
        if previous:publish(previous,'已保存的账单 · 等待同步')
    oneshot='--once' in sys.argv
    if not oneshot:
        spot=binance_spot.Monitor(ROOT/'private'/'binance.json')
    while True:
        try:
            through=update(cfg,history_request=flex.request)
            if oneshot:sys.exit(0 if through>=market.target(now()) else 2)
        except Exception as exc:
            # urllib exceptions can include the full URL with a token.
            reason=str(exc) if isinstance(exc,Check) else type(exc).__name__
            print('Sync failed:',reason,flush=True)
            try:publish_failure(cfg,exc)
            except Exception as problem:print('Refresh failed:',type(problem).__name__,flush=True)
            if oneshot:sys.exit(1)
            through=None
        target=market.next_check(now(),through)
        print('Next check',target.isoformat(timespec='minutes'),flush=True)
        retry_publish=False
        while now()<target:
            if (spot.poll() or retry_publish) and published:
                try:
                    write_pages(published)
                    retry_publish=False
                except Exception:
                    retry_publish=True
                    print('Spot page publish failed',flush=True)
            time.sleep(max(.5,min(60,(target-now()).total_seconds())))

if __name__=='__main__':
    run()
