"""Stage an auditable native bundle. Build-time Python only, never user setup.

Usage: python stage_windows.py --repository REPO --output WINDOWS_BUILD_FOLDER
       --python-archive python-3.13.16-embed-amd64.zip
Download archive from the pinned official URL; do not install Python globally.
Output must be a dedicated native build directory, outside source checkout.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

VERSION='3.13.16'
URL='https://www.python.org/ftp/python/3.13.16/python-3.13.16-embed-amd64.zip'
SHA256='97dae5274cc54867065e8d5a3226e48c35017ed332a0fdb0e27d5b5821961297'

def stage_playground(repository, output):
    source=repository/'desktop/playground'
    expected={'SOURCE.json','NOTICES.txt','pdf-lib.cjs','pdf-tools.cjs','text-tools.cjs'}
    if {p.name for p in source.iterdir()}!=expected:
        raise ValueError('Unexpected Playground runtime inventory')
    content={}
    for name in expected:
        item=source/name
        if item.is_symlink() or item.is_junction() or not item.is_file() or item.stat().st_nlink!=1 or item.resolve()!=item.absolute():
            raise ValueError('Linked Playground runtime forbidden')
        content[name]=item.read_bytes()
    receipt=json.loads(content['SOURCE.json'])
    if {r['output'] for r in receipt['files']}!={'pdf-lib.cjs','pdf-tools.cjs','text-tools.cjs'}:
        raise ValueError('Invalid Playground source receipt')
    for record in receipt['files']:
        if hashlib.sha256(content[record['output']]).hexdigest()!=record['sha256']:
            raise ValueError('Playground runtime digest mismatch')
    target=output/'playground'
    target.mkdir(parents=True)
    for name,data in content.items():(target/name).write_bytes(data)

def stage(repository,output,archive):
    repository=repository.resolve();output=output.resolve()
    if output==repository or output.is_relative_to(repository):
        raise ValueError('Use a dedicated Windows build directory outside checkout')
    if hashlib.sha256(archive.read_bytes()).hexdigest()!=SHA256:
        raise ValueError('Official Python archive SHA-256 mismatch')
    allowed=json.loads((repository/'desktop/tools/backend-files.json').read_text(encoding='utf-8'))['files']
    if len(set(allowed))!=len(allowed):raise ValueError('Duplicate backend path')
    for relative in allowed:
        p=Path(relative)
        if p.is_absolute() or '..' in p.parts or (p.suffix!='.py' and not (p.suffix=='.json' and p.parent==Path('registry/seed'))) or '\\' in relative:
            raise ValueError('Invalid backend allowlist')
        source=repository/p
        if source.is_symlink() or not source.is_file():raise ValueError('Missing or linked backend module')
    engine=output/'resources/engine'
    if engine.exists():raise ValueError('Stage resources into a new clean build directory')
    runtime=engine/'python';backend=engine/'backend';runtime.mkdir(parents=True);backend.mkdir()
    manifest=[]
    with zipfile.ZipFile(archive) as bundle:
        for member in bundle.infolist():
            if (any(c in member.filename for c in ('/','\\',':')) or
                member.filename in ('.','..') or member.file_size>30_000_000):
                raise ValueError('Unexpected Python archive member')
        bundle.extractall(runtime)
    (runtime/'python313._pth').write_text('python313.zip\n.\n../backend\n',encoding='utf-8')
    for relative in allowed:
        content=(repository/relative).read_bytes();target=backend/relative
        target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(content)
        manifest.append(dict(path=relative,sha256=hashlib.sha256(content).hexdigest()))
    if sorted(str(p.relative_to(backend)).replace('\\','/') for p in backend.rglob('*') if p.is_file())!=sorted(allowed):
        raise ValueError('Unexpected bundled backend module')
    (engine/'manifest.json').write_text(json.dumps(dict(python_version=VERSION,python_official_source=URL,python_archive_sha256=SHA256,sources=manifest),indent=2)+'\n',encoding='utf-8')
    for name in ('package.json','package-lock.json'):
        shutil.copyfile(repository/'desktop'/name,output/name)
    (output/'tools').mkdir()
    for name in ('verify-engine-bundle.cjs','windows-release.cjs','backend-files.json'):
        shutil.copyfile(repository/'desktop/tools'/name,output/'tools'/name)
    for source in (repository/'desktop').glob('*.cjs'):shutil.copyfile(source,output/source.name)
    stage_playground(repository,output)
    shutil.copytree(repository/'desktop/renderer',output/'renderer')
    shutil.copytree(repository/'desktop/tests',output/'tests')
    print(json.dumps({'staged_backend_files':len(manifest),'python_sha256':SHA256}))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--python-archive',type=Path,required=True)
    args=parser.parse_args();stage(args.repository,args.output,args.python_archive)
