"""Optional, read-only Binance balances. No credentials in the report or logs."""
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
EARN = '/sapi/v1/simple-earn/flexible/position'
WALLETS = '/sapi/v1/asset/wallet/balance'
FUNDING = '/sapi/v1/asset/get-funding-asset'
TOKENS = '/sapi/v1/equity/market/tokenized-assets'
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


def request(endpoint, auth=None, *, page=1):
    if endpoint not in (PERMISSIONS, ACCOUNT, PRICES, EARN, WALLETS, FUNDING, TOKENS):
        raise ValueError('unsupported endpoint')
    headers = {'User-Agent': 'Private-Spot-Review/1.0'}
    if endpoint == PRICES:
        query = 'symbolStatus=TRADING'
    elif endpoint == TOKENS:
        headers['X-MBX-APIKEY'] = auth[0]
        query = ''
    else:
        key, secret = auth
        params = {'omitZeroBalances': 'true'} if endpoint == ACCOUNT else {}
        if endpoint == EARN:
            params.update(current=page, size=100)
        elif endpoint == WALLETS:
            params.update(quoteAsset='BTC', needBalanceDetail='true')
        elif endpoint == FUNDING:
            params.update(needBtcValuation='true')
        params.update(recvWindow=5000, timestamp=int(time.time()*1000))
        query = urllib.parse.urlencode(params)
        signature = hmac.new(secret.encode(), query.encode(), hashlib.sha256).hexdigest()
        query += '&signature=' + signature
        headers['X-MBX-APIKEY'] = key
    # Binance exposes the read-only Funding Wallet lookup only via POST.
    if endpoint == FUNDING:
        req = urllib.request.Request(BASE + endpoint, data=query.encode(), headers=headers, method='POST')
    else:
        req = urllib.request.Request(BASE + endpoint + ('?' + query if query else ''), headers=headers, method='GET')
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


def asset_code(name):
    if not re.fullmatch(r'[\w.-]{1,40}', name):
        raise ValueError
    return name


def flexible(auth):
    positions = {}
    expected = None
    for page in range(1, 51):
        result = request(EARN, auth, page=page)
        if expected is None:
            expected = int(result['total'])
        if int(result['total']) != expected or not isinstance(result['rows'], list):
            raise ValueError
        for row in result['rows']:
            asset = asset_code(row['asset'])
            if asset in positions:
                raise ValueError
            positions[asset] = number(row['totalAmount'])
        if len(positions) == expected:
            return positions
        if not result['rows'] or len(positions) > expected:
            break
    raise ValueError


def stock_balances(auth, tokens):
    # Use only equity assets. Never add a wallet aggregate to its components.
    # Prefer each wallet's detail once, even when a fallback also returns it.
    sources = {}
    try:
        wallets = request(WALLETS, auth)
        for wallet in wallets:
            name = wallet['walletName'].strip().lower()
            if wallet.get('assetBalances') is not None:
                sources[name] = wallet['assetBalances']
    except Exception:
        sources = {}
    funding = sources.get('funding') or sources.get('funding wallet')
    if not funding:
        funding = request(FUNDING, auth)
    groups = [sources.get('spot', []), funding]
    groups.extend(rows for name, rows in sources.items() if 'stock' in name or 'equity' in name)
    result = {}
    for index, group in enumerate(groups):
        seen = set()
        for row in group:
            asset = row['asset']
            if not asset.startswith('EQ_') and asset not in tokens:
                continue
            asset_code(asset)
            if asset in seen:
                raise ValueError
            seen.add(asset)
            qty = sum(number(row.get(k, 0)) for k in ('free','locked','freeze','withdrawing'))
            if qty:
                old_qty, old_btc, in_spot = result.get(asset, (0, 0, False))
                btc = number(row.get('btcValuation') or 0)
                result[asset] = (qty + old_qty, btc + old_btc if btc and old_btc is not None else None,
                                 in_spot or index == 0)
    return result


def holdings(balances, tickers, earn=None, stocks=None, tokens=None):
    earn, stocks, tokens = earn or {}, stocks or {}, tokens or {}
    prices = {r['symbol']:number(r['price']) for r in tickers}
    def rate(a, b):
        if a == b:
            return Decimal(1)
        if prices.get(a+b):
            return prices[a+b]
        if prices.get(b+a):
            return 1/prices[b+a]
        return None

    def usdt(asset):
        price = rate(asset,'USDT')
        if not price:
            for bridge in ('BTC','USDC','BNB','ETH'):
                first, last = rate(asset,bridge), rate(bridge,'USDT')
                if first and last:
                    return first*last
        return price

    spot = {}
    for balance in balances:
        asset = asset_code(balance['asset'])
        if asset in spot:
            raise ValueError
        spot[asset] = (number(balance['free']), number(balance['locked']))
    rows = []
    for asset in sorted(spot.keys() | earn.keys() | stocks.keys()):
        free, locked = spot.get(asset, (0,0))
        saved = earn.get(asset, 0)
        price = usdt(asset)
        # LD receipts mirror Flexible positions. Never strip LD from a real ticker.
        if asset.startswith('LD') and asset[2:] in earn and not price and not saved:
            continue
        qty, btc, in_spot = stocks.get(asset, (0, None, False))
        if not in_spot and free+locked:
            if btc:
                price = price or (btc * prices['BTCUSDT'] / qty if prices.get('BTCUSDT') else None)
            qty += free+locked
            btc = None
        if not qty+saved:
            continue
        kind = '股票代币' if asset in tokens else '股票' if asset.startswith('EQ_') else ''
        if btc and prices.get('BTCUSDT') and not price:
            price = btc * prices['BTCUSDT'] / qty
        value = (qty+saved)*price if price else None
        rows.append(dict(asset=asset, kind=kind, amount=format(qty,'f'), earn=format(saved,'f'),
                         locked=format(locked,'f') if not kind else '0', value=value))
    return sorted(rows, key=lambda r:r['value'] or 0, reverse=True)


def snapshot(auth):
    check_permissions(request(PERMISSIONS, auth))
    account = request(ACCOUNT, auth)
    if account.get('accountType') != 'SPOT':
        raise Unavailable('币安没有返回现货账户')
    warnings = []
    try:
        earn = flexible(auth)
    except Exception:
        earn = {}
        warnings.append('活期理财未同步')
    try:
        tokens = {asset_code(t['assetCode']):asset_code(t['underlyingEquitySymbol'])
                  for t in request(TOKENS, auth)}
    except Exception:
        tokens = {}
        warnings.append('股票代币清单未同步')
    try:
        stocks = stock_balances(auth, tokens)
    except Exception:
        stocks = {}
        warnings.append('股票钱包未同步')
    rows = holdings(account['balances'], request(PRICES), earn, stocks, tokens)
    total = sum(r['value'] or 0 for r in rows)
    visible = [dict(r,value=float(r['value']) if r['value'] is not None else None)
               for r in rows if r['value'] is None or r['value'] >= 5]
    return dict(at=int(time.time()), rows=visible, total=float(total), warnings=warnings,
                hasStocks=any(r['kind'] for r in rows), hasEarn=any(earn.values()))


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
            self.current = {'error':'币安暂时无法同步，请检查网络和配置'}
        return before != self.current
