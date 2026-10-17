"""The native package includes only the existing local import closure."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
class DesktopBundleTests(unittest.TestCase):
    def test_native_allowlist_excludes_execution_cli_and_provider_launchers(self):
        files=json.loads((ROOT/'desktop/tools/backend-files.json').read_text())['files']
        self.assertEqual(len(files),15)
        for name in ['knowledge/__main__.py','knowledge/cli.py','knowledge/mcp.py',
                     'knowledge/review.py','knowledge/semantic_extraction.py','knowledge/harvest.py']:
            self.assertNotIn(name,files)
        self.assertFalse(any(name.startswith(('harness/','supervisor/','company/')) for name in files))
        for name in files:self.assertTrue((ROOT/name).is_file(),name)

    def test_stage_refuses_an_unverified_archive_before_creating_bundle(self):
        spec=importlib.util.spec_from_file_location('desktop_stage',ROOT/'desktop/tools/stage_windows.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as temporary:
            folder=Path(temporary);archive=folder/'invalid.zip';archive.write_bytes(b'TEST invalid archive')
            with self.assertRaises(ValueError):module.stage(ROOT,folder/'output',archive)
            self.assertFalse((folder/'output').exists())
