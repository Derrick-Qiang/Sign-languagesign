"""Manage only recorded, command-line-verified project service processes."""
import argparse
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RUNTIME_DIR = PROJECT_ROOT / 'artifacts/linux-runtime'


def owned(pid, command):
    if not isinstance(pid, int) or not command:
        return False
    try:
        actual = (Path('/proc') / str(pid) / 'cmdline').read_bytes().rstrip(b'\0').split(b'\0')
        return actual == [os.fsencode(arg) for arg in command]
    except OSError:
        return False


def main(argv=None, runtime_dir=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('start', 'status', 'stop', 'restart'))
    parser.add_argument('--service', choices=('recognition', 'product'))
    args = parser.parse_args(argv)
    if not sys.platform.startswith('linux'):
        raise SystemExit('SignBridge process management requires Linux /proc.')

    runtime_dir = DEFAULT_RUNTIME_DIR if runtime_dir is None else Path(runtime_dir).resolve()
    state_path = runtime_dir / 'runtime-state.json'
    profile = json.loads((runtime_dir / 'profile.json').read_text())
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    commands = state.setdefault('commands', {})
    services = {name: spec for name, spec in profile['services'].items()
                if args.service is None or name == args.service}
    if args.action in ('stop', 'restart'):
        targets = []
        for name, spec in services.items():
            pid = state.get(name + '_pid')
            command = commands.get(name, spec['command'])
            if pid and (Path('/proc') / str(pid)).exists():
                if not owned(pid, command):
                    raise SystemExit(f'{name}: PID identity changed; left untouched')
                targets.append((name, pid, command))
        for name, pid, command in reversed(targets):
            if owned(pid, command):
                os.kill(pid, signal.SIGTERM)
                print(f'{name}: shutdown requested for PID {pid}', flush=True)
        deadline = time.monotonic() + 20
        while any(owned(pid, command) for _, pid, command in targets):
            if time.monotonic() > deadline:
                raise SystemExit('Shutdown timed out; no replacement process started')
            time.sleep(.1)
        if args.action == 'stop':
            return
    if args.action in ('start', 'restart'):
        prefix = Path(profile['conda_prefix'])
        if not (prefix / 'conda-meta/history').is_file():
            raise SystemExit('Configured Conda environment is incomplete')
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', HF_HUB_OFFLINE='1',
                   TRANSFORMERS_OFFLINE='1', CONDA_PREFIX=str(prefix),
                   CONDA_DEFAULT_ENV=profile['conda_name'],
                   PATH=str(prefix / 'bin') + os.pathsep + os.environ.get('PATH', ''))
        env.pop('VIRTUAL_ENV', None)
        for name, spec in services.items():
            if owned(state.get(name + '_pid'), commands.get(name, spec['command'])):
                if commands.get(name, spec['command']) != spec['command']:
                    raise SystemExit(f'{name}: configuration changed; use restart')
                continue
            with socket.socket() as sock:
                if sock.connect_ex(('127.0.0.1', spec['port'])) == 0:
                    raise SystemExit(f'Port {spec["port"]} is occupied; left untouched')
            with (runtime_dir / (name + '.log')).open('ab') as log:
                proc = subprocess.Popen(spec['command'], cwd=PROJECT_ROOT, env=env,
                                        stdin=subprocess.DEVNULL, stdout=log,
                                        stderr=subprocess.STDOUT, start_new_session=True)
            state[name + '_pid'] = proc.pid
            commands[name] = spec['command']
            state_path.write_text(json.dumps(state, indent=2) + '\n')
    for name, spec in services.items():
        pid = state.get(name + '_pid')
        print(f'{name}: PID {pid}, owned={owned(pid, commands.get(name, spec["command"]))}, '
              f'matches_config={owned(pid, spec["command"])}, port={spec["port"]}')
    print(profile['url'])


if __name__ == '__main__':
    main()
