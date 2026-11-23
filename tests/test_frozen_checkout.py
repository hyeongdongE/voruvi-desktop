"""Frozen benchmark bytes remain identical on LF-default Git checkouts."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]

class FrozenCheckoutTests(unittest.TestCase):
    def test_original_hashes_survive_lf_default_checkout_without_refreezing(self):
        source=ROOT/'docs/evaluation/beta471'
        manifest=json.loads((source/'freeze.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory(prefix='voruvi-frozen-checkout-') as folder:
            root=Path(folder)
            def git(*args):
                return subprocess.run(['git','-c','core.autocrlf=false','-c','core.safecrlf=false','-C',str(root),*args],check=True,capture_output=True)
            git('init','-q')
            (root/'.gitattributes').write_bytes((ROOT/'.gitattributes').read_bytes())
            paths=['.gitattributes']
            for name in manifest['files']:
                dest=root/'docs/evaluation/beta471'/name
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes((source/name).read_bytes())
                paths.append(dest.relative_to(root).as_posix())
            git('add','--',*paths)
            git('-c','user.name=TEST','-c','user.email=test@example.invalid','commit','-qm','synthetic frozen input')
            for relative in paths[1:]:
                (root/relative).unlink()
            git('checkout','--',*paths[1:])
            for name,digest in manifest['files'].items():
                with self.subTest(file=name):
                    self.assertEqual(hashlib.sha256((root/'docs/evaluation/beta471'/name).read_bytes()).hexdigest(),digest)
