import errno
import io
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
        self.cfg = {'aws': {'enabled': True, 'account_id': '123', 'role_name': 'Viewer'},
                    'kubernetes': {'enabled': True, 'context': 'demo', 'namespace': 'test'}}
        self.tools = {'aws': 'aws', 'kubectl': 'kubectl'}
        self.sts = (0, '{"Account":"123","Arn":"arn:aws:sts::123:assumed-role/Viewer/demo"}')
        self.delete = (1, 'no')

    def query(self, *args):
        if args[0] == 'aws':
            return self.sts
        if args[1] == 'config':
            return 0, 'demo'
        self.assertEqual(args[1:5], ('auth', 'can-i', '-n', 'test'))
        if args[5:7] == ('delete', 'pods'):
            return self.delete
        return (0, 'yes') if args[5:7] == ('get', 'pods') else (1, 'no')

    def allowed(self, mode='enforce'):
        with patch.object(check, 'ROOT', self.root), patch.object(check, 'query', side_effect=self.query), \
                patch('os.scandir', side_effect=PermissionError(errno.EPERM, 'blocked')), \
                patch('sys.stderr', new_callable=io.StringIO):
            return check.preflight(self.cfg, self.tools, mode)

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

    def test_only_missing_credentials_skip_cloud(self):
        self.sts = (1, '')
        self.assertFalse(self.allowed())
        self.file.unlink()
        self.assertTrue(self.allowed())
