import errno
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import check


class PreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / 'credentials'
        self.file.touch()
        self.cfg = {'sandbox': {'deny_read': ['~/.ssh']},
                    'aws': {'enabled': True, 'account_id': '123', 'role_name': 'Viewer'},
                    'kubernetes': {'enabled': True, 'context': 'demo', 'namespace': 'test'}}
        self.tools = {'aws': 'aws', 'kubectl': 'kubectl'}
        self.sts = (0, '{"Account":"123","Arn":"arn:aws:sts::123:assumed-role/Viewer/demo"}')
        self.delete = (1, 'no')
        self.whoami = (0, 'arn:aws:sts::123:assumed-role/Viewer/demo')

    def query(self, *args):
        if args[0] == 'aws':
            return self.sts
        if args[1] == 'config':
            return 1, ''
        if args[3:5] == ('auth', 'whoami'):
            return self.whoami
        self.assertEqual(args[1:7], ('--context', 'demo', 'auth', 'can-i', '-n', 'test'))
        if args[7:9] == ('delete', 'pods'):
            return self.delete
        return (0, 'yes') if args[7:9] == ('get', 'pods') else (1, 'no')

    def allowed(self, mode='enforce'):
        with patch.object(check, 'ROOT', self.root), patch.object(check, 'query', side_effect=self.query), \
                patch('os.scandir', side_effect=PermissionError(errno.EPERM, 'blocked')), \
                patch('sys.stderr', new_callable=io.StringIO):
            return check.preflight(self.cfg, self.tools, mode)

    def test_configured_file_and_directory_checks(self):
        self.cfg['aws']['enabled'] = False
        paths = self.cfg['sandbox']['deny_read']
        with patch('sys.stderr', new_callable=io.StringIO) as output:
            paths[:] = [str(self.root / 'absent')]
            self.assertTrue(check.preflight(self.cfg, self.tools, 'enforce'))
            self.assertIn('SKIPPED', output.getvalue())
            for path in (self.file, self.root):
                paths[:] = [str(path)]
                self.assertFalse(check.preflight(self.cfg, self.tools, 'enforce'))
                self.assertIn(f'{path}: ALLOW', output.getvalue())
            with patch('os.scandir', side_effect=OSError(errno.EIO, 'error')):
                self.assertFalse(check.preflight(self.cfg, self.tools, 'enforce'))
                self.assertIn('UNKNOWN', output.getvalue())

    def test_expected_permissions(self):
        self.assertTrue(self.allowed())

    def test_warn_and_enforce(self):
        self.delete = (0, 'yes')
        self.assertTrue(self.allowed('warn'))
        self.assertFalse(self.allowed())

    def test_connection_error_is_not_denial(self):
        self.delete = (1, '')
        self.assertFalse(self.allowed())

    def test_mismatched_identity(self):
        self.sts = (0, '{"Account":"456","Arn":"admin"}')
        self.assertFalse(self.allowed())
        self.assertTrue(self.allowed('warn'))

    def test_cluster_identity_must_be_agent_role(self):
        self.whoami = (0, 'arn:aws:sts::123:assumed-role/Admin/demo')
        self.assertFalse(self.allowed())
        self.whoami = (1, '')
        self.assertFalse(self.allowed())

    def test_only_missing_credentials_skip_cloud(self):
        self.sts = (1, '')
        self.assertFalse(self.allowed())
        self.file.unlink()
        self.assertTrue(self.allowed())


class MultiAccountTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / 'credentials'
        self.file.write_text('[dev]\naws_access_key_id = a\n[prod]\naws_access_key_id = b\n')
        accounts = [{'name': n, 'account_id': i, 'role_name': 'Viewer'}
                    for n, i in [('dev', '111'), ('prod', '222'), ('stg', '333')]]
        clusters = [{'context': c, 'account': a, 'namespace': 'ns'}
                    for c, a in [('dev-eks', 'dev'), ('prod-eks', 'prod'), ('stg-eks', 'stg'), ('new-eks', 'dev')]]
        self.cfg = {'sandbox': {'deny_read': ['~/.ssh']},
                    'aws': {'enabled': True, 'accounts': accounts},
                    'kubernetes': {'enabled': True, 'clusters': clusters}}
        self.tools = {'aws': 'aws', 'kubectl': 'kubectl'}
        self.ids = {'dev': '111', 'prod': '222', 'stg': '333'}
        self.calls = []
        self.owner = {c['context']: c['account'] for c in clusters}

    def query(self, *args):
        self.calls.append(args)
        if args[0] == 'kubectl' and args[1] == 'config':
            plugin = {'command': 'aws', 'args': [args[6]], 'env': []}
            return 0, json.dumps({'users': [{'user': {'exec': plugin}}]})
        if args[0] == 'kubectl':
            self.assertEqual(args[-2:], ('--token', 'token-' + args[2]))
            args = args[:-2]
        if args[0] == 'aws':
            self.assertEqual(args[-2], '--profile')
            account = self.ids[args[-1]]
            return 0, '{"Account":"%s","Arn":"arn:aws:sts::%s:assumed-role/Viewer/pi"}' % (account, account)
        if args[2] == 'new-eks':
            return 1, check.UNAUTHORIZED
        if args[3:5] == ('auth', 'whoami'):
            account = self.ids[self.owner[args[2]]]
            return 0, 'arn:aws:sts::%s:assumed-role/Viewer/pi' % account
        return (0, 'yes') if args[7:9] == ('get', 'pods') else (1, 'no')

    def plugin(self, args, **kwargs):
        return subprocess.CompletedProcess(args, 0, json.dumps({'status': {'token': 'token-' + args[1]}}), '')

    def run_check(self, mode='enforce'):
        with patch.object(check, 'ROOT', self.root), patch.object(check, 'query', side_effect=self.query), \
                patch('check.subprocess.run', side_effect=self.plugin), \
                patch('os.scandir', side_effect=PermissionError(errno.EPERM, 'blocked')), \
                patch('sys.stderr', new_callable=io.StringIO) as err:
            result = check.preflight(self.cfg, self.tools, mode)
        return result, err.getvalue()

    def test_each_account_uses_its_profile(self):
        ok, out = self.run_check()
        self.assertTrue(ok, out)
        profiles = {c[-1] for c in self.calls if c[0] == 'aws'}
        self.assertEqual(profiles, {'dev', 'prod'})
        self.assertIn('AWS stg: SKIPPED', out)
        self.assertIn('Context stg-eks: SKIPPED', out)
        self.assertIn('Context new-eks: SKIPPED (Unauthorized', out)
        self.assertNotIn(('kubectl', '--context', 'stg-eks'), {c[:3] for c in self.calls})

    def test_mismatch_in_one_account_blocks_enforce(self):
        self.ids['prod'] = '999'
        ok, out = self.run_check()
        self.assertFalse(ok)
        self.assertIn('AWS prod: identity mismatch', out)
        self.assertIn('Context prod-eks: SKIPPED', out)
        self.assertTrue(self.run_check('warn')[0])

    def test_context_using_another_account_blocks(self):
        self.owner['prod-eks'] = 'dev'  # kubeconfig sends prod-eks with dev credentials
        ok, out = self.run_check()
        self.assertFalse(ok)
        self.assertIn('Context prod-eks: identity arn:aws:sts::111:assumed-role/Viewer/pi (expected Viewer in 222)', out)

    def test_unexpected_permission_blocks(self):
        original = self.query
        def query(*args):
            if args[:3] == ('kubectl', '--context', 'prod-eks') and args[7:9] == ('delete', 'pods'):
                return 0, 'yes'
            return original(*args)
        self.query = query
        ok, out = self.run_check()
        self.assertFalse(ok)
        self.assertIn('delete pods: ALLOW (expected DENY)', out)

    def test_one_token_per_cluster(self):
        self.run_check()
        plugins = [c for c in self.calls if c[:2] == ('kubectl', 'config')]
        self.assertEqual(sorted(c[6] for c in plugins), ['dev-eks', 'new-eks', 'prod-eks'])
        probes = [c for c in self.calls if c[0] == 'kubectl' and c[1] == '--context' and c[2] == 'dev-eks']
        self.assertEqual(len(probes), 6)

    def test_query_marks_unauthorized(self):
        done = subprocess.CompletedProcess([], 1, '', 'error: You must be logged in to the server (Unauthorized)')
        with patch('check.subprocess.run', return_value=done):
            self.assertEqual(check.query('kubectl'), (1, check.UNAUTHORIZED))
