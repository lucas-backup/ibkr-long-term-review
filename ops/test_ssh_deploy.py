"""Offline checks for the fixed SSH interface. Does not connect to any host."""
import unittest
from unittest.mock import patch

import ssh_deploy as deploy


class Commands(unittest.TestCase):
    def test_allow_list(self):
        rev = 'b' * 40
        self.assertEqual(deploy.parse('deploy ' + rev), rev)
        self.assertIsNone(deploy.parse('status'))
        for command in ['', 'sh', 'status;id', 'status ', 'deploy main',
                        'deploy ' + rev + '\n', 'deploy ' + rev + '; exit', 'deploy ' + rev[:-1]]:
            with self.subTest(command=command), self.assertRaises(ValueError):
                deploy.parse(command)

    def test_stale_revision_does_not_start_deploy(self):
        with patch.object(deploy, 'inspect', return_value={'State': {'Running': True}}), \
             patch.object(deploy, 'run', side_effect=['', '', '', 'a'*40]), \
             patch.object(deploy, 'test_app') as test:
            with self.assertRaisesRegex(ValueError, 'origin/main'):
                deploy.deploy('updater', 'b'*40)
            test.assert_not_called()


if __name__ == '__main__':
    unittest.main()
