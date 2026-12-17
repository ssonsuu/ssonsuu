"""Prepare version metadata and reproducible release filenames for build.ps1."""
import argparse
from pathlib import Path
import zipfile
from app_version import VERSION
from update_core import FILES, write_json, sha256_file, extract_release
from tempfile import TemporaryDirectory

def make_release(dist, release):
    dist,release=Path(dist),Path(release)
    release.mkdir(parents=True,exist_ok=True)
    name=f'MathGenerator-{VERSION}-windows.zip'
    target=release/name
    pending=release/(name+'.tmp')
    try:
        write_json(dist/'version.json',{'version':VERSION})
        with zipfile.ZipFile(pending,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for file in FILES:
                z.write(dist/file,file)
        with TemporaryDirectory() as tmp:
            extract_release(pending,Path(tmp)/'checked',VERSION)
        digest=sha256_file(pending)
        pending.replace(target)
        (release/(name+'.sha256')).write_text(f'{digest}  {name}\n',encoding='ascii')
        return target
    finally:
        pending.unlink(missing_ok=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('dist')
    p.add_argument('release')
    args=p.parse_args()
    print(make_release(args.dist,args.release))
