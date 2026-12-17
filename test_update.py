"""Offline update integration tests with mock GitHub releases and EXE fixtures."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from app_version import VERSION, DEFAULT_REPOSITORY
import update_core as u
from make_release import make_release

NEXT = '.'.join(map(str, (*u.version_tuple(VERSION)[:2], u.version_tuple(VERSION)[2]+1)))
OTHER = '.'.join(map(str, (*u.version_tuple(VERSION)[:2], u.version_tuple(VERSION)[2]+2)))

def release_data(version=NEXT,repo=DEFAULT_REPOSITORY):
    name=f'MathGenerator-{version}-windows.zip'
    return {'tag_name':'v'+version,'body':'Release notes','assets':[
        {'name':n,'size':500,'browser_download_url':f'https://github.com/{repo}/releases/download/v{version}/{n}'}
        for n in (name,name+'.sha256')]}

def fixtures(path,version):
    path.mkdir()
    for name in u.FILES:
        (path/name).write_bytes(b'MZ'+version.encode() if name.endswith('.exe') else version.encode())
    u.write_json(path/'version.json',{'version':version})

def pack(source,archive,extra=None):
    with zipfile.ZipFile(archive,'w') as z:
        for name in u.FILES: z.write(source/name,name)
        if extra: z.writestr(extra,b'bad')

class UpdateTests(unittest.TestCase):
    def test_version_release(self):
        self.assertEqual('.'.join(map(str,u.version_tuple(VERSION))),VERSION)
        self.assertEqual(u.repository('https://github.com/ssonsuu/ssonsuu.git'),DEFAULT_REPOSITORY)
        self.assertEqual(u.version_tuple('0.10.0'),(0,10,0))
        self.assertIsNone(u.parse_release(release_data(VERSION),DEFAULT_REPOSITORY))
        self.assertIsNone(u.parse_release(release_data('0.0.0'),DEFAULT_REPOSITORY))
        self.assertEqual(u.parse_release(release_data(),DEFAULT_REPOSITORY).version,NEXT)
        for tag in ('0.1.1-beta','01.2.3'):
            with self.assertRaises(ValueError): u.version_tuple(tag)
        d=release_data(); d['assets'][0]['browser_download_url']='https://example.com/a'
        with self.assertRaises(ValueError): u.parse_release(d,DEFAULT_REPOSITORY)
        d=release_data(); d['assets'].pop()
        with self.assertRaises(ValueError): u.parse_release(d,DEFAULT_REPOSITORY)
        d=release_data(); d['prerelease']=True
        with self.assertRaises(ValueError): u.parse_release(d,DEFAULT_REPOSITORY)

    def test_download(self):
        import io
        from dataclasses import replace
        payload=b'abc'*100
        digest=hashlib.sha256(payload).hexdigest()
        release=replace(u.parse_release(release_data(),DEFAULT_REPOSITORY),size=len(payload))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'release.zip'
            with patch.object(u,'fetch',return_value=digest.encode()),patch.object(u,'open_url',return_value=io.BytesIO(payload)):
                self.assertEqual(u.download_release(release,path),digest)
                self.assertEqual(path.read_bytes(),payload)
            path.unlink()
            with patch.object(u,'fetch',return_value=b'0'*64),patch.object(u,'open_url',return_value=io.BytesIO(payload)):
                with self.assertRaises(ValueError): u.download_release(release,path)
            self.assertFalse(path.exists())

    def test_install_restore_and_presets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); old=root/'old'; new=root/'new'
            fixtures(old,VERSION); fixtures(new,NEXT)
            for name in u.DATA_NAMES: (old/name).write_text('personal')
            (old/'custom.pdf').write_bytes(b'pdf')
            archive=root/'release.zip'; pack(new,archive)
            stage=root/'stage'; u.extract_release(archive,stage,NEXT)
            def fail(): raise RuntimeError('probe failure')
            with self.assertRaisesRegex(RuntimeError,'已還原'):
                u.install_release(stage,old,root/'backup',fail)
            for name in u.FILES:
                self.assertEqual((old/name).read_bytes(),(root/'backup'/name).read_bytes())
            stage=root/'stage2'; u.extract_release(archive,stage,NEXT)
            u.install_release(stage,old,root/'backup2')
            self.assertEqual(u.read_json(old/'version.json'),{'version':NEXT})
            for name in u.DATA_NAMES: self.assertEqual((old/name).read_text(),'personal')
            self.assertEqual((old/'custom.pdf').read_bytes(),b'pdf')
            # failure mid-replace, not just after probe
            stage=root/'stage3'; u.extract_release(archive,stage,NEXT)
            def replace_fail(src,dst):
                if dst.name=='README-release.md': raise PermissionError('locked')
                src.replace(dst)
            with self.assertRaisesRegex(RuntimeError,'已還原'):
                u.install_release(stage,old,root/'backup3',replace=replace_fail)
            for name in u.FILES:
                self.assertEqual((old/name).read_bytes(),(root/'backup3'/name).read_bytes())

    def test_bad_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); source=root/'source'; fixtures(source,NEXT)
            archive=root/'release.zip'; pack(source,archive,'../evil.exe')
            with self.assertRaises(ValueError): u.extract_release(archive,root/'out',NEXT)
            self.assertFalse((root/'evil.exe').exists())
            pack(source,archive,'question_generator_presets.json')
            with self.assertRaises(ValueError): u.extract_release(archive,root/'out2',NEXT)
            pack(source,archive)
            with self.assertRaises(ValueError): u.extract_release(archive,root/'out3',OTHER)

    def test_package_and_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); source=root/'dist'; fixtures(source,VERSION)
            (source/u.DATA_NAMES[0]).write_text('old')
            with patch.dict('os.environ',{'APPDATA':str(root/'appdata')}):
                dest=u.user_data_dir(source,True)
                self.assertEqual((dest/u.DATA_NAMES[0]).read_text(),'old')
                (dest/u.DATA_NAMES[0]).write_text('new')
                u.user_data_dir(source,True)
                self.assertEqual((dest/u.DATA_NAMES[0]).read_text(),'new')
            out=make_release(source,root/'release')
            self.assertEqual(out.name,f'MathGenerator-{VERSION}-windows.zip')
            self.assertEqual((out.parent/(out.name+'.sha256')).read_text().split()[0],u.sha256_file(out))
            with zipfile.ZipFile(out) as z: self.assertEqual(set(z.namelist()),set(u.FILES))

if __name__=='__main__':
    unittest.main(verbosity=2)
