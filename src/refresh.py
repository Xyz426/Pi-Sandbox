#!/usr/bin/python3 -I
import fcntl
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, load


def verify(aws, identity):
    prefix = f"arn:aws:sts::{aws['account_id']}:assumed-role/{aws['role_name']}/"
    if identity['Account'] != aws['account_id'] or not identity['Arn'].startswith(prefix):
        raise ValueError('Unexpected AWS identity')


def publish(dest, creds):
    out = tempfile.NamedTemporaryFile(dir=dest.parent, mode='w', delete=False)
    path = Path(out.name)
    try:
        with out:
            out.write('[default]\n')
            for key, field in [('access_key_id', 'AccessKeyId'), ('secret_access_key', 'SecretAccessKey'),
                               ('session_token', 'SessionToken')]:
                out.write(f'aws_{key} = {creds[field]}\n')
        os.replace(path, dest)
    finally:
        path.unlink(missing_ok=True)


def fetch(cli, aws, env):
    def query(args, context):
        result = subprocess.run([cli, *args], env=context, capture_output=True,
                                check=True, timeout=60, text=True)
        return json.loads(result.stdout)

    creds = query(['configure', 'export-credentials', '--profile', aws['agent_profile'],
                   '--format', 'process'], env)
    for field in ('AccessKeyId', 'SecretAccessKey', 'SessionToken'):
        if not creds[field] or any(c.isspace() for c in creds[field]):
            raise ValueError('Invalid temporary credentials')
    isolated = dict(env, AWS_CONFIG_FILE=os.devnull, AWS_SHARED_CREDENTIALS_FILE=os.devnull,
                    AWS_REGION=aws['region'], AWS_ACCESS_KEY_ID=creds['AccessKeyId'],
                    AWS_SECRET_ACCESS_KEY=creds['SecretAccessKey'], AWS_SESSION_TOKEN=creds['SessionToken'])
    verify(aws, query(['sts', 'get-caller-identity', '--output', 'json'], isolated))
    return creds


def run(root, aws, cli):
    duration, interval = aws['session_hours'] * 3600, aws['refresh_minutes'] * 60
    if not (0 < duration <= 86400 and 0 < interval <= 3600):
        raise ValueError('Invalid refresh schedule')
    env = dict(HOME=str(Path.home()), PATH='/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin',
               AWS_EC2_METADATA_DISABLED='true', AWS_IGNORE_CONFIGURED_ENDPOINT_URLS='true', AWS_PAGER='')
    dest = root / 'credentials'
    with (root / 'refresh.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # Only the lock owner may remove shared credentials.
        try:
            dest.unlink(missing_ok=True)
            subprocess.run([cli, 'sso', 'login', '--profile', aws['sso_profile']], env=env, check=True)
            end = time.time() + duration
            while time.time() < end:
                creds = fetch(cli, aws, env)
                expiry = datetime.fromisoformat(creds['Expiration'].replace('Z', '+00:00'))
                if not expiry.tzinfo or expiry.timestamp() - time.time() <= 300:
                    raise ValueError('Credentials expire too soon')
                if time.time() >= end:
                    break
                publish(dest, creds)
                print(f"Verified {aws['role_name']}; credentials expire {expiry}. Ctrl+C to stop.")
                wake = min(end, expiry.timestamp() - 300, time.time() + interval)
                time.sleep(max(0, wake - time.time()))
        finally:
            dest.unlink(missing_ok=True)


def stop(*_):
    raise KeyboardInterrupt


if __name__ == '__main__':
    cfg, tools = load()
    if not cfg['aws']['enabled'] or os.getenv('PI_SAFE_ACTIVE'):
        sys.exit('Enable AWS and run pi-aws-login outside Pi.')
    for sig in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, stop)
    try:
        run(ROOT, cfg['aws'], tools['aws'])
    except BlockingIOError:
        sys.exit('Another refresh session is active.')
    except KeyboardInterrupt:
        print('Stopped.')
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        sys.exit(f'Refresh stopped ({type(error).__name__}). Check SSO, profile and role.')
