"""Install a reviewed copy outside the checkout as an OpenSSH forced command.

Arguments are set in authorized_keys, never by the client. Host-side operations
are fixed. Only the deployed app and its offline tests run project code in Docker.
"""
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

os.environ.update(PATH='/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin',
                  GIT_TERMINAL_PROMPT='0', DOCKER_HOST='unix://' + str(Path.home()/'.docker/run/docker.sock'))
os.umask(0o077)


def run(*args, timeout=90):
    return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, check=True, timeout=timeout).stdout.decode().strip()


def check(condition, message):
    if not condition:
        raise ValueError(message)


def parse(command):
    if command == 'status':
        return None
    match = re.fullmatch(r'deploy ([0-9a-f]{40})', command)
    check(match, 'Only status and deploy <full commit> are supported.')
    return match[1]


def inspect(name):
    info = json.loads(run('docker', 'inspect', '--type', 'container', name))[0]
    mounts = {m['Destination']: m for m in info['Mounts']}
    check(info['Config']['Labels'].get('com.docker.compose.service') == 'updater',
          'Expected the updater service.')
    for dest, src in [('/app', 'app'), ('/reports', REPORTS)]:
        check(Path(mounts[dest]['Source']).resolve() == Path(src).resolve(), 'Unexpected mount.')
    check(not mounts['/app']['RW'], 'App mount must be read-only.')
    return info


def status(name):
    info = inspect(name)
    state = info['State']
    print('revision', run('git', 'rev-parse', 'HEAD'))
    print('updater', state['Status'], state.get('Health', {}).get('Status', 'unknown'),
          'started', state['StartedAt'])
    # Return dates and counts only. Never forward raw logs, env or account details.
    data = json.loads((REPORTS/'private/state.json').read_text())['data']
    dates = list(data['daily'])
    covered = [max(data['bars'][s]) for s in data['cases'] if data['bars'].get(s)]
    print('statement', dates[-1], 'days', len(dates), 'quotes', len(covered), '/', len(data['cases']),
          'latest', max(covered, default='-'))
    return state


def test_app(rev, image):
    with tempfile.TemporaryDirectory(dir=REPORTS.parent) as tmp:
        archive = Path(tmp)/'app.tar'
        run('git', 'archive', '--format=tar', '--output='+str(archive), rev, 'app')
        run('tar', '-xf', str(archive), '-C', tmp)
        run('docker', 'run', '--rm', '--network', 'none', '--read-only',
            '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges:true',
            '--tmpfs', '/tmp:rw,noexec,nosuid,size=32m,mode=1777',
            '--user', f'{os.getuid()}:{os.getgid()}', '-v', f'{tmp}/app:/app:ro',
            '-w', '/app', image, 'sh', '-ec', 'python -B test_sync.py && python -B test_daily.py')
    print('offline tests passed', flush=True)


def deploy(name, rev):
    info = inspect(name)
    check(info['State']['Running'], 'Updater is not running.')
    check(not run('git', 'branch', '--show-current'), 'Expected a detached release checkout.')
    check(not run('git', 'status', '--porcelain'), 'Checkout has local changes.')
    run('git', 'fetch', '--no-tags', 'origin', 'refs/heads/main')
    check(run('git', 'rev-parse', 'FETCH_HEAD') == rev, 'Requested revision is not origin/main.')
    old = run('git', 'rev-parse', 'HEAD')
    run('git', 'merge-base', '--is-ancestor', old, rev)
    check(not run('git', 'diff', '--name-only', old, rev, '--', 'compose*.yaml',
                  'Caddyfile.template', 'app/loopback.py'), 'Infrastructure update requires separate review.')
    test_app(rev, info['Image'])
    # The updater replaces state.json atomically. Keep the last pre-deploy snapshot private.
    data = (REPORTS/'private')
    shutil.copyfile(data/'state.json', data/'pre-deploy.tmp')
    (data/'pre-deploy.tmp').replace(data/'pre-deploy.json')
    site = (REPORTS/'site/current')
    previous = site.resolve()
    run('git', 'checkout', '--detach', rev)
    run('docker', 'restart', name)
    print('restarted', rev, flush=True)
    for _ in range(120):
        current = site.resolve()
        if current != previous and (current/'index.html').is_file() and (current/'charts.html').is_file():
            state = status(name)
            check(state['Running'], 'Updater stopped.')
            run('docker', 'exec', name, 'python', '-B', '-c', 'import service; service.health()')
            print('published; health check passed')
            return
        time.sleep(2)
    raise ValueError('Update started but no new page was published within four minutes.')


def main():
    rev = parse(os.environ.get('SSH_ORIGINAL_COMMAND', ''))
    global REPORTS
    root, directory, name = sys.argv[1:]
    REPORTS = Path(directory).resolve()
    os.chdir(root)
    if rev is None:
        status(name)
        return
    with (REPORTS/'private/deploy.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deploy(name, rev)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Suppress command output, repository URLs, and host paths.
        error = str(exc) if type(exc) is ValueError else type(exc).__name__
        if isinstance(exc, subprocess.CalledProcessError):
            error = f'{exc.cmd[0]} {exc.cmd[1]} exited {exc.returncode}'
        print('Deployment check failed:', error, file=sys.stderr)
        sys.exit(1)
