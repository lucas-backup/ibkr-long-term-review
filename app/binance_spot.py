"""Optional, read-only Binance Spot account. No credentials in the report or logs."""
import hashlib
import hmac
import json
import os
import re
import stat
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal
from flex import NoRedirect

PERMISSIONS = '/sapi/v1/account/apiRestrictions'
ACCOUNT = '/api/v3/account'
PRICES = '/api/v3/ticker/price'
BASE = 'https://api.binance.com'
REFRESH = 900


class Unavailable(Exception):
    """Fixed user-facing errors only, never include a request or server-supplied text."""


def credentials(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
                raise Unavailable('请将币安私有文件权限设为 600')
            cfg = json.loads(f.read(4097))
            key, secret = cfg['api_key'], cfg['api_secret']
            if info.st_size > 4096 or not all(re.fullmatch('[a-zA-Z0-9]{32,128}', v) for v in (key, secret)):
                raise ValueError
            return key, secret
    except FileNotFoundError:
        return None
    except (ValueError, TypeError, KeyError, OSError):
        raise Unavailable('请检查币安私有文件格式和读取权限') from None


def request(endpoint, auth=None):
    if endpoint not in (PERMISSIONS, ACCOUNT, PRICES):
        raise ValueError('unsupported endpoint')
    headers = {'User-Agent': 'Private-Spot-Review/1.0'}
    if endpoint == PRICES:
        query = 'symbolStatus=TRADING'
    else:
        key, secret = auth
        params = {'omitZeroBalances': 'true'} if endpoint == ACCOUNT else {}
        params.update(recvWindow=5000, timestamp=int(time.time()*1000))
        query = urllib.parse.urlencode(params)
        signature = hmac.new(secret.encode(), query.encode(), hashlib.sha256).hexdigest()
        query += '&signature=' + signature
        headers['X-MBX-APIKEY'] = key
    req = urllib.request.Request(BASE + endpoint + '?' + query, headers=headers, method='GET')
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=12) as response:
            raw = response.read(4_000_001)
            if len(raw) > 4_000_000:
                raise ValueError
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        try:
            code = json.loads(exc.read(4096)).get('code')
        except Exception:
            code = None
        message = {-2015:'请检查币安读取权限、Key 和 IP 白名单', -2014:'币安 Key 格式无效',
                   -1022:'币安签名校验失败', -1021:'请检查服务器时间与币安的时差'}.get(code)
        raise Unavailable(message or '币安请求失败，请检查网络和访问权限') from None


def check_permissions(flags):
    # Reject trading, withdrawals, transfers and newly introduced write scopes.
    if (flags.get('enableReading') is not True or
        flags.get('enableWithdrawals') is not False or flags.get('enableSpotAndMarginTrading') is not False or
        any(v is not False for name, v in flags.items()
            if name.startswith(('enable', 'permits')) and name not in ('enableReading','enableFixReadOnly'))):
        raise Unavailable('请使用仅启用读取权限的币安 API Key')


def number(value):
    v = Decimal(str(value))
    if not v.is_finite() or v < 0 or v > Decimal('1e35'):
        raise ValueError
    return v


def holdings(balances, tickers):
    # Never assume a stablecoin peg. Use active markets only.
    prices = {r['symbol']:number(r['price']) for r in tickers}
    def rate(a, b):
        if a == b:
            return Decimal(1)
        if prices.get(a+b):
            return prices[a+b]
        if prices.get(b+a):
            return 1/prices[b+a]
        return None

    rows, seen = [], set()
    for balance in balances:
        asset = balance['asset']
        if not re.fullmatch(r'[\w.-]{1,40}', asset) or asset in seen:
            raise ValueError
        seen.add(asset)
        free, locked = number(balance['free']), number(balance['locked'])
        if not free+locked:
            continue
        price = rate(asset,'USDT')
        if not price:
            for bridge in ('BTC','USDC','BNB','ETH'):
                first, last = rate(asset,bridge), rate(bridge,'USDT')
                if first and last:
                    price = first*last
                    break
        value = (free+locked)*price if price else None
        rows.append(dict(asset=asset, free=format(free,'f'), locked=format(locked,'f'),
                         value=float(value) if value is not None else None))
    return sorted(rows, key=lambda r: r['value'] or 0, reverse=True)


def snapshot(auth):
    check_permissions(request(PERMISSIONS, auth))
    account = request(ACCOUNT, auth)
    if account.get('accountType') != 'SPOT':
        raise Unavailable('币安没有返回现货账户')
    rows = holdings(account['balances'], request(PRICES))
    return {'at':int(time.time()), 'rows':rows}


class Monitor:
    """Re-read the private file without restarting the IBKR worker."""
    def __init__(self, path):
        self.path = path
        self.current = None
        self.fingerprint = None
        self.due = 0

    def poll(self):
        before = self.current
        auth = None
        try:
            auth = credentials(self.path)
            if not auth:
                self.current = self.fingerprint = None
                return before is not None
            fingerprint = hashlib.sha256(repr(auth).encode()).digest()
            if fingerprint == self.fingerprint and time.monotonic() < self.due:
                return False
            self.fingerprint = fingerprint
            self.due = time.monotonic() + REFRESH
            self.current = snapshot(auth)
        except Unavailable as exc:
            if not auth:
                self.fingerprint = None
            self.current = {'error':str(exc)}
        except Exception:
            self.current = {'error':'币安现货暂时无法同步，请检查网络和配置'}
        return before != self.current
