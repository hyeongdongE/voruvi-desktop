"""Stage the same pinned CPython runtime as desktop/tools/stage_windows.py."""
from pathlib import Path
import hashlib
import shutil
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SHA256 = '97dae5274cc54867065e8d5a3226e48c35017ed332a0fdb0e27d5b5821961297'


def stage(dest):
    archive = ROOT / 'build/python-3.13.16-embed-amd64.zip'
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise ValueError('Unexpected embeddable Python archive')
    python = dest / 'python'
    python.mkdir(parents=True)
    with zipfile.ZipFile(archive) as bundle:
        if any('/' in name or '\\' in name or ':' in name or name in ('.','..')
               for name in bundle.namelist()):
            raise ValueError('Unexpected archive member')
        bundle.extractall(python)
    (python / 'python313._pth').write_text('python313.zip\n.\n../backend\n', encoding='ascii')
    modules = dest / 'backend/automation_engine'
    modules.mkdir(parents=True)
    for name in ('__init__.py', 'preflight.py', 'workspace.py'):
        shutil.copyfile(ROOT / 'automation_engine' / name, modules / name)
    legacy = dest / 'backend/desktop_engine'
    legacy.mkdir()
    for name in ('__init__.py', 'personal_workspace.py'):
        shutil.copyfile(ROOT / 'desktop_engine' / name, legacy / name)


if __name__ == '__main__':
    stage(Path(sys.argv[1]))
