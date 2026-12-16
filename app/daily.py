"""Explicit single-date Activity queries, independent of the portal's default period."""
import datetime as dt
import hashlib
import flex, market, report
from flex import require, Check


def baseline(stmt, expected=None):
    account = stmt.get('accountId', '').strip()
    require(account, 'missing account ID')
    digest = hashlib.sha256(account.encode()).hexdigest()
    require(not expected or digest == expected, 'wrong main account or account alias')
    item = flex.parse(stmt)
    day = item['day'].isoformat()
    # Close, not opening: the first day's fills are already in these quantities.
    held = [[n, *map(float, row[1:])] for n, row in item['held'].items() if row[1]]
    initial = {r[0]: str(item['held'][r[0]][1]) for r in held}
    contracts = {n: [n, q, q, 0] for n, q in initial.items()}
    parts = {n.split()[0]: [0, 0] for n in initial}
    snapshot = dict(cash=float(item['cash']), nav=float(item['nav']), pnl=0,
                    ret=0, dd=0, flow=0, session=market.session(item['day']),
                    flex=True, funding=item['funding'],
                    rows=[[r[0], r[1], r[3], r[4], 'IBKR'] for r in held])
    data = dict(records=[], gifts=[], initial=initial, bars={}, cases={}, pairs=[],
                hold={r[0]: r[4] for r in held}, marks={r[0]: r[3] for r in held},
                daily={day: snapshot}, pnlParts=parts, pnl={s: 0 for s in parts})
    return dict(account=digest, hold=held, data=data, contracts=contracts,
                flows=0, allowed=[], close_baseline=day)


def check_history(state):
    """Check saved and newly imported sessions, including resumes with no new rows."""
    if not state.get('close_baseline'):
        return  # Legacy seeds have no per-day Flex evidence.
    cursor = dt.date.fromisoformat(state['close_baseline'])
    for day, row in state['data']['daily'].items():
        require(day == cursor.isoformat(), 'non-contiguous daily history')
        opened = market.session(cursor)
        require(not opened or row.get('flex') is True, 'missing trading day statement')
        # Older imports marked every statement as an exchange session, even on holidays.
        row['session'] = opened
        cursor += market.DAY


def sync(state, cfg, due, request, pause, save, expected=None):
    days = int(cfg['history_days'])
    require(1 <= days <= 365, 'invalid history_days')
    if state and expected:
        require(state['account'] == expected, 'configured account changed')
    if state:
        check_history(state)
    cursor = (dt.date.fromisoformat(report.last(state)) + market.DAY
              if state else due - (days - 1) * market.DAY)
    require(cursor <= due + market.DAY, 'future statement')
    first = True
    while cursor <= due:
        if cursor.weekday() >= 5 or (state is None and not market.session(cursor)):
            cursor += market.DAY
            continue
        if not first:
            pause(7)
        first = False
        try:
            stmt = request(cfg['token'], cfg['query'], cursor)
        except Check as exc:
            if str(exc) != 'IBKR Flex 1003':
                raise
            if not market.session(cursor):
                cursor += market.DAY
                continue
            if cursor == due and state:
                break
            raise
        actual = flex.date(stmt.attrib['toDate'])
        if actual < cursor and not market.session(cursor):
            cursor += market.DAY
            continue
        require(actual == cursor, 'date override ignored')
        if state is None:
            state = baseline(stmt, expected)
        else:
            require(report.advance(state, stmt), 'unexpected duplicate day')
        save(state)
        print('Validated', report.last(state), flush=True)
        cursor += market.DAY
    require(state is not None, 'waiting for first daily statement')
    check_history(state)
    return state
