"""Run locally on the report server. Accept both fields only through a hidden TTY."""
import getpass
import json
import os
from pathlib import Path
import re
import sys
import warnings


def main():
    if not sys.stdin.isatty():
        raise SystemExit('请在 Mac mini 的本地终端运行。')
    warnings.simplefilter('error', getpass.GetPassWarning)
    root = Path(sys.argv[1]).expanduser().resolve() if len(sys.argv)==2 else Path('runtime/daily/private').resolve()
    if not (root/'state.json').is_file():
        raise SystemExit('未找到运行中的报表私有目录。请指定包含 state.json 的目录。')
    path = root/'binance.json'
    if path.exists():
        raise SystemExit('已有配置，未覆盖。')
    print('请使用币安只读 HMAC Key。输入内容不会显示。')
    key = getpass.getpass('API Key: ').strip()
    secret = getpass.getpass('Secret: ').strip()
    if not all(re.fullmatch('[a-zA-Z0-9]{32,128}', v) for v in (key,secret)):
        raise SystemExit('格式不符，未保存。')
    os.umask(0o077)
    with path.open('x', encoding='utf8') as f:
        json.dump({'api_key':key,'api_secret':secret}, f)
    print('已保存。请稍后刷新报表，查看币安现货同步结果。')


if __name__=='__main__':
    main()
