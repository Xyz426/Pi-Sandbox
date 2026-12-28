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

    def test_workspace(self):
        common.workspace(self.home / 'project', self.home)
        for path in [self.home, self.root, self.home / '.ssh/sub', self.home / '.pi/agent']:
            with self.assertRaises(ValueError):
                common.workspace(path, self.home)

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
        refresh.publish(dest, {'default': {'AccessKeyId': 'demo', 'SecretAccessKey': 'test', 'SessionToken': 'temp'}})
        self.assertTrue(dest.read_text().startswith('[default]\n'))
        self.assertEqual(dest.stat().st_mode & 0o777, 0o600)
        self.assertIn('aws_session_token = temp', dest.read_text())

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
