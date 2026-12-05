"""The native package includes only the existing local import closure."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
class DesktopBundleTests(unittest.TestCase):
    def test_playground_stage_copies_exact_verified_runtime_and_rejects_changed_bytes(self):
        spec=importlib.util.spec_from_file_location('desktop_stage',ROOT/'desktop/tools/stage_windows.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as temporary:
            target=Path(temporary)/'bundle'
            module.stage_playground(ROOT,target)
            expected={'SOURCE.json','NOTICES.txt','pdf-lib.cjs','pdf-tools.cjs','text-tools.cjs'}
            self.assertEqual({p.name for p in (target/'playground').iterdir()},expected)
            for name in expected:self.assertEqual((target/'playground'/name).read_bytes(),(ROOT/'desktop/playground'/name).read_bytes())
            fake=Path(temporary)/'fake';folder=fake/'desktop/playground'
            import shutil
            shutil.copytree(ROOT/'desktop/playground',folder)
            (folder/'pdf-lib.cjs').write_text('changed')
            with self.assertRaises(ValueError):module.stage_playground(fake,Path(temporary)/'bad')
            self.assertFalse((Path(temporary)/'bad/playground').exists())

    def test_native_allowlist_excludes_execution_cli_and_provider_launchers(self):
        files=json.loads((ROOT/'desktop/tools/backend-files.json').read_text())['files']
        self.assertEqual(len(files),58)
        self.assertIn('desktop_engine/personal_workspace.py', files)
        self.assertIn('desktop_engine/artifacts.py', files)
        self.assertEqual({name for name in files if name.startswith('personal_tools/')},
            {'personal_tools/__init__.py','personal_tools/model.py','personal_tools/importing.py',
             'personal_tools/factory.py','personal_tools/factory_verify.py','personal_tools/problem.py',
             'personal_tools/problem_ai.py','personal_tools/provider_ledger.py'})
        self.assertIn('knowledge/desktop_wiki.py',files)
        self.assertIn('knowledge/desktop_brain.py',files)
        for name in ['knowledge/__main__.py','knowledge/cli.py','knowledge/mcp.py',
                     'knowledge/review.py','knowledge/semantic_extraction.py','knowledge/harvest.py']:
            self.assertNotIn(name,files)
        self.assertFalse(any(name.startswith(('harness/','company/')) for name in files))
        self.assertEqual({name for name in files if name.startswith('supervisor/')},
            {'supervisor/__init__.py','supervisor/capability.py','supervisor/team.py','supervisor/permission.py','supervisor/selection.py','supervisor/local_composition.py','supervisor/local_verification.py','supervisor/artifacts.py'})
        self.assertFalse(any(name.startswith(('supervisor/adapters/','registry/probes','registry/verify','registry/cli')) for name in files))
        for name in files:self.assertTrue((ROOT/name).is_file(),name)

    def test_stage_refuses_an_unverified_archive_before_creating_bundle(self):
        spec=importlib.util.spec_from_file_location('desktop_stage',ROOT/'desktop/tools/stage_windows.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as temporary:
            folder=Path(temporary);archive=folder/'invalid.zip';archive.write_bytes(b'TEST invalid archive')
            with self.assertRaises(ValueError):module.stage(ROOT,folder/'output',archive)
            self.assertFalse((folder/'output').exists())
