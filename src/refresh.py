#!/usr/bin/python3 -I
import fcntl
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, accounts, atomic_write, load


def matches_role(aws, arn):
    prefix = f"arn:aws:sts::{aws['account_id']}:assumed-role/{aws['role_name']}/"
    return isinstance(arn, str) and arn.startswith(prefix) and len(arn) > len(prefix)


def verify(aws, identity):
    if identity['Account'] != aws['account_id'] or not matches_role(aws, identity['Arn']):
        raise ValueError('Unexpected AWS identity')


def publish(dest, sections):
    lines = []
    for name, creds in sections.items():
        lines.append(f'[{name}]')
        for key, field in [('access_key_id', 'AccessKeyId'), ('secret_access_key', 'SecretAccessKey'),
                           ('session_token', 'SessionToken')]:
            lines.append(f'aws_{key} = {creds[field]}')
    atomic_write(dest, '\n'.join(lines) + '\n')


def login(cli, accts, env):
    # Profiles sharing one sso-session need a single browser login.
    done = set()
    for account in accts:
        found = subprocess.run([cli, 'configure', 'get', 'sso_session', '--profile', account['sso_profile']],
                               env=env, capture_output=True, text=True)
        session = found.stdout.strip() if found.returncode == 0 else ''
        target = ('--sso-session', session) if session else ('--profile', account['sso_profile'])
        if target in done:
            continue
        done.add(target)
        # A valid SSO token (the CLI renews it with its refresh token) needs no browser.
        cached = subprocess.run([cli, 'sts', 'get-caller-identity', '--profile', account['sso_profile']],
                                env=env, capture_output=True, text=True)
        if cached.returncode == 0:
            print(f"SSO session still valid for {account['sso_profile']}; skipping browser login.")
        else:
            subprocess.run([cli, 'sso', 'login', *target], env=env, check=True)


def renew(cli, accts, env):
    sections, expiries = {}, []
    for account in accts:
        try:
            creds = fetch(cli, account, env)
            expiry = datetime.fromisoformat(creds['Expiration'].replace('Z', '+00:00'))
            if not expiry.tzinfo or expiry.timestamp() - time.time() <= 300:
                raise ValueError('Credentials expire too soon')
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
            # AWS CLI errors name the cause (expired cache, unknown profile, AccessDenied) and carry no secrets.
            detail = (getattr(error, 'stderr', None) or str(error)).strip().splitlines()
            print(f"Skipped {account['name']}: {detail[-1] if detail else type(error).__name__}")
            continue
        sections[account['name']] = creds
        expiries.append(expiry.timestamp())
        print(f"Verified {account['name']}: {account['role_name']}; credentials expire {expiry}.")
    if not sections:
        raise ValueError('No account verified')
    return sections, min(expiries)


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
            accts = accounts(aws)
            login(cli, accts, env)
            end = time.time() + duration
            while time.time() < end:
                sections, expiry = renew(cli, accts, env)
                if time.time() >= end:
                    break
                publish(dest, sections)
                print('Credentials published. Ctrl+C to stop.')
                wake = min(end, expiry - 300, time.time() + interval)
                time.sleep(max(0, wake - time.time()))
            print(f"Session limit reached ({aws['session_hours']} h); credentials removed. Run pi-aws-login again.")
        finally:
            dest.unlink(missing_ok=True)


def stop(*_):
    raise KeyboardInterrupt


if __name__ == '__main__':
    # Credentials do not depend on the kubeconfig; pi-kubeconfig may run before or after.
    cfg, tools = load(kubeconfig=False)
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
