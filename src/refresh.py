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
from common import ROOT, load, profiles


def matches_role(aws, arn):
    prefix = f"arn:aws:sts::{aws['account_id']}:assumed-role/{aws['role_name']}/"
    return isinstance(arn, str) and arn.startswith(prefix) and len(arn) > len(prefix)


def verify(aws, identity):
    if identity['Account'] != aws['account_id'] or not matches_role(aws, identity['Arn']):
        raise ValueError('Unexpected AWS identity')


def atomic_write(dest, text):
    out = tempfile.NamedTemporaryFile(dir=dest.parent, mode='w', delete=False)
    path = Path(out.name)
    try:
        with out:
            out.write(text)
        os.replace(path, dest)
    finally:
        path.unlink(missing_ok=True)


def publish(dest, batch):
    atomic_write(dest, ''.join(
        f"[{name}]\naws_access_key_id = {c['AccessKeyId']}\n"
        f"aws_secret_access_key = {c['SecretAccessKey']}\naws_session_token = {c['SessionToken']}\n"
        for name, c in batch.items()))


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
            items = profiles(aws)
            if 'profiles' in aws:
                login = ['--sso-session', aws['sso_session']]
                regions = ''.join(f"[profile {name}]\nregion = {p['region']}\n" for name, p in items.items())
                atomic_write(root / 'aws-config', regions)
            else:
                login = ['--profile', aws['sso_profile']]
            subprocess.run([cli, 'sso', 'login', *login], env=env, check=True)
            end = time.time() + duration
            while time.time() < end:
                batch = {name: fetch(cli, p, env) for name, p in items.items()}
                expiry = min(datetime.fromisoformat(c['Expiration'].replace('Z', '+00:00'))
                             for c in batch.values())
                if not expiry.tzinfo or expiry.timestamp() - time.time() <= 300:
                    raise ValueError('Credentials expire too soon')
                if time.time() >= end:
                    break
                publish(dest, batch)
                print(f"Verified {', '.join(items)}; earliest expiry {expiry}. Ctrl+C to stop.")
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
