"""Regression selection and honest subprocess result reporting."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


class WindowsRegressionProfileTests(unittest.TestCase):
    def test_original_reference_has399_unique_ids_and_three_process_groups(self):
        result=subprocess.run([sys.executable,'-m','development.windows_regression',
                               '--profile','baseline','--list'],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        data=json.loads(result.stdout)
        self.assertEqual([g['collected'] for g in data['groups']],[96,162,141])
        self.assertEqual(data['unique_test_ids'],399)
        self.assertEqual(data['full_T4'],'NOT_RUN')
        for profile,counts,total in [('expanded',[713],713),('boundary',[14,1],15)]:
            with self.subTest(profile=profile):
                result=subprocess.run([sys.executable,'-m','development.windows_regression',
                                       '--profile',profile,'--list'],capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stderr)
                data=json.loads(result.stdout)
                self.assertEqual([g['collected'] for g in data['groups']],counts)
                self.assertEqual(data['unique_test_ids'],total)
                self.assertTrue(all('unittest.loader._FailedTest' not in tid
                    for group in data['groups'] for tid in group['test_ids']))

    def test_nonzero_child_exit_never_reports_success(self):
        from development.windows_regression import run_group
        child=subprocess.CompletedProcess([],1,'','Ran 2 tests in 0.1s\nFAILED (errors=1)\n')
        with tempfile.TemporaryDirectory() as folder,patch('subprocess.run',return_value=child):
            result=run_group('synthetic',['synthetic.test'],2,Path(folder))
        self.assertFalse(result['successful'])
        self.assertEqual(result['exit_code'],1)

    def test_missing_counts_or_wrong_test_count_is_not_a_pass(self):
        from development.windows_regression import run_group
        for output in ('OK','Ran 1 test in 0.1s\nOK\n', 'Ran 2 tests in 0.1s\nOK (skipped=1)\n'):
            with self.subTest(output=output),tempfile.TemporaryDirectory() as folder:
                child=subprocess.CompletedProcess([],0,output,'')
                with patch('subprocess.run',return_value=child):
                    result=run_group('synthetic',['synthetic.test'],2,Path(folder))
                self.assertFalse(result['successful'])

        child=subprocess.CompletedProcess([],0,'','Ran 2 tests in 0.1s\nOK\n')
        with tempfile.TemporaryDirectory() as folder,patch('subprocess.run',return_value=child):
            result=run_group('synthetic',['synthetic.test'],2,Path(folder))
        self.assertTrue(result['successful'])
