import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'src'))
import common
import refresh
import check


class SandboxTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name).resolve()
        self.root = self.home / '.config/pi-safe'
        self.root.mkdir(parents=True)
        self.config = json.loads((REPO / 'config/config.example.json').read_text())
        self.aws = dict(self.config['aws'], enabled=True, account_id='123456789012', role_name='Viewer', sso_profile='source', agent_profile='agent', region='us-east-1')

    def test_clean_environment(self):
        with patch.dict(os.environ, AWS_PROFILE='admin', AWS_ACCESS_KEY_ID='bad', SSH_AUTH_SOCK='/socket'):
            env = common.environment(self.config, self.root)
        self.assertNotIn('AWS_PROFILE', env)
        self.assertNotIn('AWS_ACCESS_KEY_ID', env)
        self.assertNotIn('SSH_AUTH_SOCK', env)
        self.assertEqual(env['AWS_SHARED_CREDENTIALS_FILE'], '/dev/null')
        self.assertEqual(env['KUBECONFIG'], '/dev/null')
        self.config['aws'] = self.aws
        self.assertEqual(common.environment(self.config, self.root)['AWS_SHARED_CREDENTIALS_FILE'], str(self.root / 'credentials'))

    def test_workspace_inheritance(self):
        s = self.config['sandbox']
        s.pop('inherit_codex_workspace', None)
        default = common.profile(self.config)
        self.assertIn('extends=":workspace"', default)
        s['inherit_codex_workspace'] = True
        self.assertEqual(common.profile(self.config), default)
        for invalid in (None, 0, 'false'):
            s['inherit_codex_workspace'] = invalid
            with self.assertRaisesRegex(ValueError, 'inherit_codex_workspace'):
                common.profile(self.config)

    def test_custom_workspace(self):
        s = self.config['sandbox']
        s.update(inherit_codex_workspace=False, network_access=False,
                 extra_writable=['~/repos'])
        result = common.profile(self.config)
        self.assertNotIn('extends=', result)
        for rule in ('":root"="read"', f'"{Path.cwd()}"="write"', '"~/repos"="write"',
                     '"~/.aws"="deny"', '"~/.netrc"="deny"', '"~/.config/pi-safe"="read"',
                     'network={enabled=false}'):
            self.assertIn(rule, result)
        s['extra_read_only'] = [str(Path.cwd().parent)]
        with self.assertRaises(ValueError):
            common.profile(self.config)

    def test_custom_workspace_uses_authorized_parent(self):
        parent = self.home / 'trees'
        cwd = parent / 'topic'
        self.config['sandbox'].update(inherit_codex_workspace=False, extra_writable=[str(parent)])
        with patch.object(Path, 'cwd', return_value=cwd):
            result = common.profile(self.config)
        self.assertIn(f'"{parent}"="write"', result)
        self.assertNotIn(f'"{cwd}"="write"', result)

    def test_workspace(self):
        common.workspace(self.home / 'project', self.home)
        for path in [self.home, self.root, self.home / '.pi/agent']:
            with self.assertRaises(ValueError):
                common.workspace(path, self.home)

    def test_configured_protections(self):
        s = self.config['sandbox']
        for template in (REPO / 'config').glob('*.json'):
            self.assertEqual(json.loads(template.read_text())['sandbox'], s)
        self.assertIn('~/.ssh', s['deny_read'])
        self.assertIn('~/.pi/agent/bin', s['extra_read_only'])
        s.update(deny_read=[], extra_read_only=[])
        policy = common.profile(self.config)
        for path in ('~/.aws', '~/.ssh', '~/.kube', '~/.local/bin', '~/.pi/agent/bin'):
            self.assertNotIn(path, policy)
        self.assertIn('"~/.config/pi-safe"="read"', policy)
        self.assertIn('"~/.pi/agent"="write"', policy)

    def test_protected_launch_directory(self):
        for key in ('deny_read', 'extra_read_only'):
            s = self.config['sandbox']
            with patch.dict(s, {key: [str(self.home / 'private')]}), \
                    patch.object(Path, 'cwd', return_value=self.home / 'private/project'):
                with self.assertRaises(ValueError):
                    common.profile(self.config)

    def test_deny_cannot_be_overridden(self):
        self.config['sandbox']['extra_writable'] = ['~/.aws']
        with self.assertRaises(ValueError):
            common.profile(self.config)

    def test_identity(self):
        arn = 'arn:aws:sts::123456789012:assumed-role/Viewer/pi'
        refresh.verify(self.aws, {'Account': '123456789012', 'Arn': arn})
        for account, role in [('000000000000', arn), ('123456789012', arn.replace('Viewer', 'ViewerAdmin'))]:
            with self.assertRaises(ValueError):
                refresh.verify(self.aws, {'Account': account, 'Arn': role})

    def test_private_file(self):
        dest = self.root / 'credentials'
        creds = {'AccessKeyId': 'demo', 'SecretAccessKey': 'test', 'SessionToken': 'temp'}
        refresh.publish(dest, {'default': creds})
        self.assertEqual(dest.stat().st_mode & 0o777, 0o600)
        self.assertTrue(dest.read_text().startswith('[default]\naws_access_key_id = demo\n'))
        refresh.publish(dest, {'dev': creds, 'prod': dict(creds, SessionToken='other')})
        text = dest.read_text()
        self.assertIn('[dev]\n', text)
        self.assertIn('[prod]\naws_access_key_id = demo\naws_secret_access_key = test\naws_session_token = other', text)
        self.assertNotIn('[default]', text)

    def test_failed_login_cleans_stale_file(self):
        path = self.root / 'credentials'
        path.write_text('stale')
        with patch('refresh.subprocess.run', side_effect=subprocess.CalledProcessError(1, 'aws')):
            with self.assertRaises(subprocess.CalledProcessError):
                refresh.run(self.root, self.aws, '/fake/aws')
        self.assertFalse(path.exists())

    def test_lock_contention_preserves_credentials(self):
        import fcntl
        dest = self.root / 'credentials'
        dest.write_text('active')
        with (self.root / 'refresh.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                refresh.run(self.root, self.aws, '/fake/aws')
        self.assertEqual(dest.read_text(), 'active')

    def test_expiry_cleans_up(self):
        dest = self.root / 'credentials'
        creds = dict(AccessKeyId='dummy', SecretAccessKey='demo', SessionToken='temp', Expiration='2099-01-01T00:00:00Z')
        def wait(seconds):
            self.assertEqual(seconds, 480)
            self.assertTrue(dest.exists())
            raise KeyboardInterrupt
        with patch('refresh.subprocess.run'), patch('refresh.fetch', return_value=creds), \
                patch('refresh.time.time', return_value=100), patch('refresh.time.sleep', side_effect=wait):
            with self.assertRaises(KeyboardInterrupt):
                refresh.run(self.root, self.aws, '/fake/aws')
        self.assertFalse(dest.exists())

    def test_authorization(self):
        for code, text, expected in [(0, 'yes', 'ALLOW'), (1, 'no', 'DENY'), (1, '', 'UNKNOWN'), (2, 'no', 'UNKNOWN')]:
            self.assertEqual(check.decision(code, text), expected)

    def multi(self):
        account = dict(sso_profile='source', agent_profile='agent', account_id='123456789012',
                       role_name='Viewer', region='us-east-1')
        return dict(self.config['aws'], enabled=True, accounts=[
            dict(account, name='dev'), dict(account, name='prod', agent_profile='agent-prod',
                                             account_id='210987654321', region='ap-southeast-1')])

    def test_multi_environment(self):
        self.config['aws'] = self.multi()
        env = common.environment(self.config, self.root)
        self.assertEqual(env['AWS_CONFIG_FILE'], str(self.root / 'aws-config'))
        self.assertEqual(env['AWS_SHARED_CREDENTIALS_FILE'], str(self.root / 'credentials'))
        self.assertNotIn('AWS_REGION', env)
        self.assertNotIn('AWS_DEFAULT_REGION', env)
        self.assertEqual(common.aws_config(self.config['aws']),
                         '[profile dev]\nregion = us-east-1\n[profile prod]\nregion = ap-southeast-1\n')
        self.config['aws'] = self.aws
        legacy = common.environment(self.config, self.root)
        self.assertEqual((legacy['AWS_CONFIG_FILE'], legacy['AWS_REGION']), ('/dev/null', 'us-east-1'))

    def load(self, cfg, kubeconfig=True):
        (self.root / 'config.json').write_text(json.dumps(cfg))
        (self.root / 'tools.json').write_text(json.dumps({'aws': '/bin/aws', 'kubectl': '/bin/kubectl'}))
        with patch.object(common, 'ROOT', self.root):
            return common.load(kubeconfig)

    def test_multi_validation(self):
        cfg = dict(self.config, aws=self.multi(), kubernetes={'enabled': True, 'clusters': [
            {'context': 'Dev-EKS', 'account': 'dev', 'namespace': 'apps'}]})
        self.assertEqual(self.load(cfg, kubeconfig=False)[0], cfg)
        with self.assertRaises(SystemExit):
            self.load(cfg)  # sandbox-kubeconfig missing
        for broken in [lambda c: c['aws']['accounts'][1].update(name='dev'),
                       lambda c: c['aws']['accounts'][1].update(name='default'),
                       lambda c: c['aws']['accounts'][1].update(name='bad name'),
                       lambda c: c['aws']['accounts'][1].pop('role_name'),
                       lambda c: c['kubernetes']['clusters'][0].update(account='missing'),
                       lambda c: c['kubernetes']['clusters'].append(dict(c['kubernetes']['clusters'][0]))]:
            bad = json.loads(json.dumps(cfg))
            broken(bad)
            with self.assertRaises(SystemExit):
                self.load(bad, kubeconfig=False)

    def test_multi_refresh_skips_failed_account(self):
        aws = self.multi()
        good = dict(AccessKeyId='key', SecretAccessKey='secret', SessionToken='token', Expiration='2099-01-01T00:00:00Z')
        def fetch(cli, account, env):
            if account['name'] == 'prod':
                raise subprocess.CalledProcessError(255, 'aws', stderr='\nAn error occurred (InvalidClientTokenId)\n')
            return good
        dest = self.root / 'credentials'
        def wait(seconds):
            self.assertIn('[dev]', dest.read_text())
            self.assertNotIn('[prod]', dest.read_text())
            raise KeyboardInterrupt
        with patch('refresh.subprocess.run'), patch('refresh.fetch', side_effect=fetch), \
                patch('refresh.time.sleep', side_effect=wait), patch('sys.stdout', new_callable=io.StringIO) as out:
            with self.assertRaises(KeyboardInterrupt):
                refresh.run(self.root, aws, '/fake/aws')
        self.assertIn('Skipped prod: An error occurred (InvalidClientTokenId)', out.getvalue())
        self.assertFalse(dest.exists())
        with patch('refresh.subprocess.run'), patch('refresh.fetch', side_effect=subprocess.CalledProcessError(1, 'aws')), \
                patch('sys.stdout'):
            with self.assertRaises(ValueError):
                refresh.run(self.root, aws, '/fake/aws')

    def test_login_once_per_sso_session(self):
        calls = []
        def run(args, **kwargs):
            calls.append(args)
            if args[1] == 'configure':
                return subprocess.CompletedProcess(args, 0, 'Company\n', '')
            if args[1] == 'sts':
                return subprocess.CompletedProcess(args, 255, '', 'Token has expired')
            return subprocess.CompletedProcess(args, 0)
        with patch('refresh.subprocess.run', side_effect=run):
            refresh.login('/aws', common.accounts(self.multi()), {})
        self.assertEqual([c for c in calls if c[1] == 'sso'], [['/aws', 'sso', 'login', '--sso-session', 'Company']])

    def test_valid_sso_session_skips_browser_login(self):
        calls = []
        def run(args, **kwargs):
            calls.append(args)
            return subprocess.CompletedProcess(args, 0, 'Company\n' if args[1] == 'configure' else '{}', '')
        with patch('refresh.subprocess.run', side_effect=run), patch('sys.stdout'):
            refresh.login('/aws', common.accounts(self.multi()), {})
        self.assertFalse([c for c in calls if c[1] == 'sso'])

    def test_kubeconfig_rewrites_identity(self):
        import contexts as kubeconfig
        args = ['--region', 'us-east-1', 'eks', 'get-token', '--cluster-name', 'demo', '--output', 'json',
                '--profile', 'Admin']
        self.assertEqual(kubeconfig.token_args(args), args[:-2])
        self.assertEqual(kubeconfig.token_args(['eks', 'get-token', '--profile=Admin']), ['eks', 'get-token'])
        for bad in [['eks', 'get-token', '--role-arn', 'arn'], ['sts', 'get-caller-identity']]:
            with self.assertRaises(ValueError):
                kubeconfig.token_args(bad)
        host = {'clusters': [{'name': 'arn', 'cluster': {'server': 'https://x', 'certificate-authority-data': 'CA',
                                                          'extensions': []}}],
                'users': [{'name': 'arn', 'user': {'exec': {
                    'apiVersion': 'client.authentication.k8s.io/v1beta1', 'command': 'aws', 'args': args,
                    'env': [{'name': 'AWS_PROFILE', 'value': 'Admin'}]}}}]}
        done = subprocess.CompletedProcess([], 0, json.dumps(host), '')
        with patch('contexts.subprocess.run', return_value=done):
            c, u, x = kubeconfig.entry('/bin/kubectl', '/opt/aws', {'context': 'Dev-EKS', 'account': 'dev',
                                                                    'namespace': 'apps'})
        self.assertEqual(c, {'name': 'Dev-EKS', 'cluster': {'server': 'https://x', 'certificate-authority-data': 'CA'}})
        exec_ = u['user']['exec']
        self.assertEqual((exec_['command'], exec_['env']), ('/opt/aws', [{'name': 'AWS_PROFILE', 'value': 'dev'}]))
        self.assertNotIn('Admin', json.dumps(u))
        self.assertEqual(x['context'], {'cluster': 'Dev-EKS', 'user': 'Dev-EKS', 'namespace': 'apps'})

    def test_kubeconfig_current_context_only_for_single_account(self):
        import contexts
        entry = ({'name': 'agent', 'cluster': {}}, {'name': 'agent', 'user': {}},
                 {'name': 'agent', 'context': {'cluster': 'agent', 'user': 'agent', 'namespace': 'default'}})
        single = {'kubernetes': {'enabled': True, 'context': 'agent', 'namespace': 'default'}}
        multi = {'kubernetes': {'enabled': True, 'clusters': [{'context': 'agent', 'account': 'dev', 'namespace': 'default'}]}}
        tools = {'kubectl': '/bin/kubectl', 'aws': '/bin/aws'}
        with patch('contexts.entry', return_value=entry), patch('sys.stdout'):
            self.assertEqual(contexts.build(single, tools)[0]['current-context'], 'agent')
            self.assertNotIn('current-context', contexts.build(multi, tools)[0])

    def test_override_roundtrip(self):
        self.root.rmdir()
        rc = self.home / '.zshrc'
        rc.write_text('# keep me\n')
        env = dict(os.environ, HOME=str(self.home), ZDOTDIR=str(self.home))
        args = [REPO / 'install.sh', '--override']
        def shell(command):
            return subprocess.check_output(['/bin/zsh', '-fc', 'source ~/.zshrc; ' + command],
                                           env=env, text=True).strip()
        original = shell('whence -p pi')
        subprocess.run(args, env=env, check=True, capture_output=True)
        self.assertEqual(shell('whence -p pi'), str(self.root / 'bin/pi'))
        self.assertEqual(Path(shell('whence -p pi-native')).resolve(), Path(original).resolve())
        env['PATH'] = shell('print -r -- $PATH')
        subprocess.run(args, env=env, check=True, capture_output=True)
        self.assertEqual(json.loads((self.root / 'tools.json').read_text())['pi'], original)
        self.assertEqual(rc.read_text().count('pi-safe/bin'), 1)
        subprocess.run([REPO / 'uninstall.sh'], env=env, check=True, capture_output=True)
        self.assertEqual(rc.read_text(), '# keep me\n')
        self.assertEqual(shell('whence -p pi'), original)

    def test_migrate_legacy_paths_once(self):
        (self.root / '.pi-sandbox').touch()
        cfg = self.root / 'config.json'
        s = self.config['sandbox']
        s.update(deny_read=['~/.aws', '~/custom'], extra_read_only=['~/tools'])
        cfg.write_text(json.dumps(self.config))
        def install():
            subprocess.run([REPO / 'install.sh'], env=dict(os.environ, HOME=str(self.home)),
                           check=True, capture_output=True)
            return json.loads(cfg.read_text())['sandbox']
        migrated = install()
        self.assertCountEqual(migrated['deny_read'], ['~/.aws', '~/.kube', '~/.ssh', '~/custom'])
        self.assertIn('~/tools', migrated['extra_read_only'])
        self.assertIn('~/.pi/agent/bin', migrated['extra_read_only'])
        self.assertEqual(json.loads(cfg.read_text())['aws'], self.config['aws'])
        migrated['deny_read'].remove('~/.ssh')
        migrated['extra_read_only'].remove('~/.pi/agent/bin')
        self.config['sandbox'] = migrated
        cfg.write_text(json.dumps(self.config))
        self.assertEqual(install(), migrated)

    def test_install_roundtrip(self):
        env = dict(os.environ, HOME=str(self.home))
        def run(name):
            return subprocess.run([REPO / name], cwd=self.home, env=env, capture_output=True, text=True)
        self.assertNotEqual(run('install.sh').returncode, 0)
        self.root.rmdir()
        result = run('install.sh')
        self.assertEqual(result.returncode, 0, result.stderr)
        cfg = self.root / 'config.json'
        cfg.write_text(cfg.read_text() + '\n')
        before = cfg.read_bytes()
        self.assertEqual(run('install.sh').returncode, 0)
        self.assertEqual(cfg.read_bytes(), before)
        self.assertTrue((self.home / '.local/bin/pi-safe').is_symlink())
        self.assertEqual(run('uninstall.sh').returncode, 0)
        self.assertFalse((self.home / '.local/bin/pi-safe').is_symlink())
        self.assertTrue(cfg.exists())
        self.assertFalse((self.root / 'refresh.py').exists())
