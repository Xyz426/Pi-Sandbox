import configparser
import errno
import json
import sys
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'src'))
import check
import common
import refresh


class MultiEnvTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cfg = json.loads((REPO / 'config/config.multi-env.example.json').read_text())
        self.aws = self.cfg['aws']
        self.profiles = self.aws['profiles']
        self.dest = self.root / 'credentials'
        self.tools = {'aws': 'aws', 'kubectl': 'kubectl'}

    def test_profile_regions(self):
        env = common.environment(self.cfg, self.root)
        self.assertEqual(env['AWS_PROFILE'], 'dev')
        for key in ('AWS_REGION', 'AWS_DEFAULT_REGION'):
            self.assertNotIn(key, env)
        self.assertEqual(Path(env['AWS_CONFIG_FILE']), self.root / 'aws-config')

    def test_invalid_mappings(self):
        kube = self.cfg['kubernetes']
        for target, key, value in [(self.aws, 'default_profile', 'bad'), (kube, 'default_context', 'bad'),
                                   (kube['contexts']['qa-agent'], 'aws_profile', 'unknown'),
                                   (self.profiles['dev'], 'region', 'us-east-1\n[default]')]:
            with patch.dict(target, {key: value}), self.assertRaises(ValueError):
                common.validate_cloud(self.aws, kube)

    def test_kubeconfig_binding(self):
        kube = self.cfg['kubernetes']
        data = {'current-context': 'qa-agent', 'contexts': [], 'users': []}
        for name, ctx in kube['contexts'].items():
            data['contexts'].append({'name': name, 'context': {'user': name}})
            env = [{'name': 'AWS_PROFILE', 'value': ctx['aws_profile']}]
            data['users'].append({'name': name, 'user': {'exec': {'env': env}}})
        common.validate_contexts(kube, data)
        with patch.dict(data, {'current-context': 'prod-agent'}), self.assertRaises(ValueError):
            common.validate_contexts(kube, data)
        data['users'][0]['user']['exec']['env'][0]['value'] = 'prod'
        with self.assertRaises(ValueError):
            common.validate_contexts(kube, data)

    @patch('refresh.time.time', return_value=100)
    @patch('refresh.subprocess.run')
    def test_rotate_batch(self, login, clock):
        seen = []
        def fetch(cli, profile, env):
            return dict(AccessKeyId=profile['agent_profile'], SecretAccessKey='test', SessionToken=str(len(seen)),
                        Expiration='1970-01-01T00:10:00Z' if profile == self.profiles['staging'] else '2099-01-01T00:00:00Z')
        def wait(seconds):
            self.assertEqual(seconds, 200)
            ini = configparser.ConfigParser()
            ini.read(self.dest)
            self.assertEqual(set(ini.sections()), set(self.profiles))
            self.assertEqual(ini['dev']['aws_session_token'], str(len(seen)))
            seen.append(ini)
            if len(seen) == 2:
                raise KeyboardInterrupt
        with patch('refresh.fetch', side_effect=fetch), patch('refresh.time.sleep', side_effect=wait), self.assertRaises(KeyboardInterrupt):
            refresh.run(self.root, self.aws, 'aws')
        login.assert_called_once()
        self.assertEqual(login.call_args.args[0][-2:], ['--sso-session', 'company'])
        self.assertFalse(self.dest.exists())
        ini = configparser.ConfigParser()
        ini.read(self.root / 'aws-config')
        for name, p in self.profiles.items():
            self.assertEqual(dict(ini['profile ' + name]), {'region': p['region']})

    def test_bad_second_identity_never_publishes(self):
        self.dest.write_text('stale')
        def aws(args, env, **kwargs):
            if args[1] == 'sso':
                return
            if args[1] == 'configure':
                result = dict(AccessKeyId='fake', SecretAccessKey='fake', SessionToken='test',
                              Expiration='2099-01-01T00:00:00Z')
            else:
                self.assertEqual(env['AWS_SHARED_CREDENTIALS_FILE'], '/dev/null')
                self.assertEqual(env['AWS_CONFIG_FILE'], '/dev/null')
                # Returning dev twice must fail verification for staging.
                result = dict(Account='111111111111', Arn='arn:aws:sts::111111111111:assumed-role/AI-Agent-ReadOnly/pi')
            return SimpleNamespace(stdout=json.dumps(result))
        with patch('refresh.subprocess.run', side_effect=aws) as cli, patch('refresh.publish') as publish, \
                self.assertRaisesRegex(ValueError, 'identity'):
            refresh.run(self.root, self.aws, 'aws')
        self.assertEqual(cli.call_count, 5)
        publish.assert_not_called()
        self.assertFalse(self.dest.exists())

    def test_refresh_failure_removes_previous_batch(self):
        valid = dict(AccessKeyId='fake', SecretAccessKey='fake', SessionToken='test',
                     Expiration='2099-01-01T00:00:00Z')
        responses = [valid] * len(self.profiles) + [valid, ValueError('identity')]
        with patch('refresh.subprocess.run'), patch('refresh.fetch', side_effect=responses), \
                patch('refresh.time.sleep', side_effect=lambda _: self.assertTrue(self.dest.exists())), \
                self.assertRaisesRegex(ValueError, 'identity'):
            refresh.run(self.root, self.aws, 'aws')
        self.assertFalse(self.dest.exists())

    def test_all_contexts_and_identities(self):
        contexts = self.cfg['kubernetes']['contexts']
        checked = set()
        def query(cli, *args):
            if cli == 'aws':
                p = self.profiles[args[args.index('--profile') + 1]]
                return 0, json.dumps({'Account': p['account_id'], 'Arn': arn(p)})
            if args[0] == 'config':
                return 0, 'qa-agent'
            name = args[args.index('--context') + 1]
            if 'whoami' in args:
                return 0, arn(self.profiles[contexts[name]['aws_profile']]) if not mismatch else 'admin'
            checked.add(name)
            self.assertIn(contexts[name]['namespace'], args)
            if dangerous and name == 'prod-agent' and 'delete' in args:
                return 0, 'yes'
            return (0, 'yes') if 'get' in args and 'pods' in args else (1, 'no')
        def arn(p):
            return f"arn:aws:sts::{p['account_id']}:assumed-role/{p['role_name']}/pi"
        with patch('check.query', side_effect=query), patch('builtins.print'), \
                patch('os.scandir', side_effect=PermissionError(errno.EPERM, 'blocked')):
            for mismatch, dangerous in [(False, False), (True, False), (False, True)]:
                self.assertEqual(check.check(self.cfg, self.tools), not (mismatch or dangerous))
        self.assertEqual(checked, set(contexts))
