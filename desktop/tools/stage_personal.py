"""Stage ONLY a separate Voruvi Next preview, reusing the verified pinned engine runtime.

Run with the existing bundled build Python containing openpyxl3.1.5/et_xmlfile2.0.0.
No installation, provider, default-profile edit or original stage mutation.
"""
import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
from pathlib import Path
import shutil


def sha(file): return hashlib.sha256(file.read_bytes()).hexdigest()


def stage(repository, base_engine, output):
    repository = repository.resolve(); base_engine = base_engine.resolve(); output = output.resolve()
    if output.exists() or output.is_relative_to(repository) or output == base_engine or output.is_relative_to(base_engine):
        raise ValueError('Use a new dedicated output outside the checkout and base runtime')
    manifest = json.loads((base_engine/'manifest.json').read_text(encoding='utf-8'))
    if manifest['python_archive_sha256'] != '97dae5274cc54867065e8d5a3226e48c35017ed332a0fdb0e27d5b5821961297':
        raise ValueError('Unexpected pinned Python runtime provenance')
    for record in manifest['sources']:
        if sha(base_engine/'backend'/record['path']) != record['sha256'] or sha(repository/record['path']) != record['sha256']:
            raise ValueError('Existing backend source drift: '+record['path'])
    libraries=[]
    for name, version in [('openpyxl','3.1.5'),('et_xmlfile','2.0.0')]:
        dist = importlib.metadata.distribution(name)
        if dist.version != version: raise ValueError('Pinned import library version mismatch')
        package = Path(importlib.util.find_spec(name).origin).parent
        libraries.append((name, version, package, Path(dist._path)))
    shutil.copytree(base_engine, output)
    for file in sorted((repository/'personal_tools').glob('*.py')):
        destination=output/'backend/personal_tools'/file.name; destination.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(file,destination)
        manifest['sources'].append({'path':'personal_tools/'+file.name,'sha256':sha(file)})
    manifest['third_party'] = []
    for name, version, package, metadata in libraries:
        for source in [package,metadata]:
            dest=output/'python'/source.name
            if not dest.exists(): shutil.copytree(source,dest,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        files=[f for folder in [output/'python'/package.name,output/'python'/metadata.name] for f in folder.rglob('*') if f.is_file()]
        manifest['third_party'].append({'name':name,'version':version,'license':'MIT','files':[{'path':str(f.relative_to(output)).replace('\\','/'),'sha256':sha(f)}for f in sorted(files)]})
    manifest['scope']='PERSONAL_SOFTWARE_PREVIEW_ONLY'
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    (output/'PERSONAL_NOTICES.txt').write_text('Voruvi Next experimental runtime. Python PSF license is included in python/LICENSE.txt. openpyxl3.1.5 and et_xmlfile2.0.0 use MIT; full license texts are retained in their dist-info directories. No code generator or AI Provider is enabled.\n',encoding='utf-8')
    print(json.dumps({'backend_files':len(manifest['sources']),'third_party':[{'name':n,'version':v}for n,v,_,_ in libraries]}))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--repository',type=Path,required=True);p.add_argument('--base-engine',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();stage(args.repository,args.base_engine,args.output)
