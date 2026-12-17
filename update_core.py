"""Public GitHub Releases protocol and safe full-package installation."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass

from app_version import VERSION

APP = 'MathGenerator.exe'
UPDATER = 'Updater.exe'
FILES = ('Updater.exe', 'version.json', 'README-release.md', 'install_miktex.cmd',
         'install_miktex.ps1', 'setup_common.ps1', APP)
MAX_ZIP = 512 * 1024 * 1024
MAX_UNPACKED = 1024 * 1024 * 1024
MAX_META = 2 * 1024 * 1024
DATA_NAMES = ('question_generator_settings.json', 'question_generator_presets.json',
              'question_generator_question_presets.json', 'expansion_generator_settings.json')

def version_tuple(value):
    match = re.fullmatch(r'v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)', str(value))
    if not match:
        raise ValueError('只支援正式版本 x.y.z（不含 beta / rc）')
    return tuple(map(int, match.groups()))

def repository(value):
    value = value.strip().rstrip('/')
    if value.startswith('https://github.com/'):
        value = value[len('https://github.com/'):]
    if value.endswith('.git'):
        value = value[:-4]
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+', value) or value.split('/')[1] in ('.','..'):
        raise ValueError('請輸入 GitHub owner/repo 或 https://github.com/owner/repo')
    return value

def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        return default

def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)

def user_data_dir(base, frozen):
    base = Path(base)
    if not frozen:
        return base
    root = Path(os.environ.get('APPDATA') or Path.home() / 'AppData' / 'Roaming') / 'MathGenerator'
    root.mkdir(parents=True, exist_ok=True)
    # Only copy missing files; originals are never removed or overwritten.
    for name in DATA_NAMES:
        old, new = base / name, root / name
        if old.is_file() and not new.exists():
            fd, temporary = tempfile.mkstemp(dir=root, prefix='.migrate-')
            os.close(fd)
            try:
                shutil.copyfile(old, temporary)
                try:
                    os.link(temporary, new)
                except FileExistsError:
                    pass
            finally:
                Path(temporary).unlink(missing_ok=True)
    return root

@dataclass(frozen=True)
class Release:
    version: str
    repository: str
    notes: str
    page: str
    zip_url: str
    hash_url: str
    size: int

def trusted_url(url):
    p = urllib.parse.urlsplit(url)
    allowed = {'api.github.com','github.com','release-assets.githubusercontent.com',
               'objects.githubusercontent.com','github-releases.githubusercontent.com'}
    if p.scheme != 'https' or p.hostname not in allowed or p.username or p.password or p.port not in (None,443):
        raise ValueError('更新來源不在允許的 GitHub HTTPS 網域')
    return url

class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        trusted_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def open_url(url):
    req = urllib.request.Request(trusted_url(url), headers={'User-Agent': 'MathGenerator/'+VERSION,
                    'Accept': 'application/vnd.github+json' if url.startswith('https://api.github.com/') else '*/*'})
    return urllib.request.build_opener(SafeRedirect()).open(req, timeout=20)

def fetch(url, limit):
    with open_url(url) as response:
        result = response.read(limit+1)
    if len(result) > limit:
        raise ValueError('下載資料超出大小限制')
    return result

def parse_release(data, repo, current=VERSION):
    repo = repository(repo)
    if data.get('draft') or data.get('prerelease'):
        raise ValueError('這不是正式公開版本')
    tag = data['tag_name']
    version = '.'.join(map(str,version_tuple(tag)))
    if version_tuple(version) <= version_tuple(current):
        return None
    name = f'MathGenerator-{version}-windows.zip'
    assets = {a['name']:a for a in data.get('assets', [])}
    if name not in assets or name+'.sha256' not in assets:
        raise ValueError('新版缺少安裝 ZIP 或 SHA-256 驗證檔')
    def asset_url(asset, filename):
        url=asset['browser_download_url']
        p=urllib.parse.urlsplit(trusted_url(url))
        expected=f'/{repo}/releases/download/{tag}/{filename}'
        if p.hostname!='github.com' or urllib.parse.unquote(p.path).lower()!=expected.lower() or p.query or p.fragment:
            raise ValueError('Release 下載連結不符合指定專案')
        return url
    size = int(assets[name]['size'])
    if not 0 < size <= MAX_ZIP:
        raise ValueError('安裝 ZIP 大小不符合限制')
    return Release(version,repo,str(data.get('body') or '')[:12000],
                   f'https://github.com/{repo}/releases/tag/{tag}',
                   asset_url(assets[name],name),
                   asset_url(assets[name+'.sha256'],name+'.sha256'),size)

def check_latest(repo, current=VERSION):
    repo=repository(repo)
    try:
        data=json.loads(fetch(f'https://api.github.com/repos/{repo}/releases/latest',MAX_META))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ValueError('找不到公開專案或尚未發布正式 Release') from exc
        if exc.code in (403,429):
            raise ValueError('GitHub API 存取受限，請稍後再試') from exc
        raise
    return parse_release(data,repo,current)

def sha256_file(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):
            h.update(chunk)
    return h.hexdigest()

def download_release(release, target, progress=lambda n,total:None):
    target=Path(target)
    raw=fetch(release.hash_url,4096).decode('ascii').strip()
    expected_name=f'MathGenerator-{release.version}-windows.zip'
    match=re.fullmatch(r'([a-fA-F0-9]{64})(?:[ \t]+\*?([^\r\n]+))?',raw)
    if not match or (match[2] and match[2]!=expected_name):
        raise ValueError('SHA-256 驗證檔格式錯誤')
    try:
        total=0
        with open_url(release.zip_url) as response, target.open('xb') as f:
            while True:
                chunk=response.read(1024*256)
                if not chunk: break
                total+=len(chunk)
                if total>release.size or total>MAX_ZIP:
                    raise ValueError('下載大小超出公布值')
                f.write(chunk)
                progress(total,release.size)
        if total!=release.size or sha256_file(target)!=match[1].lower():
            raise ValueError('下載檔案大小或 SHA-256 不符')
        return match[1].lower()
    except BaseException:
        target.unlink(missing_ok=True)
        raise

def extract_release(archive, target, version):
    target=Path(target)
    target.mkdir(parents=True,exist_ok=False)
    with zipfile.ZipFile(archive) as z:
        entries=z.infolist()
        names=[item.filename for item in entries]
        if len(names)!=len(set(names)) or set(names)!=set(FILES):
            raise ValueError('發行 ZIP 內容不符合允許清單')
        if sum(i.file_size for i in entries)>MAX_UNPACKED:
            raise ValueError('解壓大小超出限制')
        for i in entries:
            # Flattened allowlist disallows traversal, alternate streams, and links.
            if i.is_dir() or (i.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError('不允許目錄或符號連結')
            with z.open(i) as src,(target/i.filename).open('xb') as dst:
                shutil.copyfileobj(src,dst)
    if read_json(target/'version.json') != {'version':version}:
        raise ValueError('發行包內版本與 GitHub 標籤不符')
    for name in (APP,UPDATER):
        with (target/name).open('rb') as f:
            if f.read(2)!=b'MZ':
                raise ValueError('不是 Windows EXE: '+name)

def install_release(stage, install, backup, probe=lambda:None, replace=os.replace):
    """Prepare all backups before changing any file; rollback on ordinary failures."""
    stage,install,backup=map(Path,(stage,install,backup))
    backup.mkdir(parents=True,exist_ok=False)
    existing=[]
    for name in FILES:
        p=install/name
        if p.is_symlink() or (p.exists() and not p.is_file()):
            raise ValueError('無法安全取代: '+str(p))
        if p.exists():
            shutil.copy2(p,backup/name)
            existing.append(name)
    write_json(backup/'manifest.json',{'existing':existing,'files':list(FILES)})
    changed=[]
    try:
        for name in FILES:
            # stage is under the installation directory (same volume).
            replace(stage/name,install/name)
            changed.append(name)
        probe()
    except BaseException as exc:
        errors=[]
        for name in reversed(changed):
            try:
                if name in existing:
                    temporary=stage/(name+'.rollback')
                    shutil.copy2(backup/name,temporary)
                    os.replace(temporary,install/name)
                else:
                    (install/name).unlink(missing_ok=True)
            except OSError as error:
                errors.append(f'{name}: {error}')
        if errors:
            raise RollbackError(f'更新失敗且部分還原失敗；備份：{backup}\n'+ '\n'.join(errors)) from exc
        raise RuntimeError(f'更新失敗，已還原原版本：{exc}') from exc
    return backup

def clean_environment():
    # New PyInstaller one-file process must not reuse parent's extraction dir.
    env = os.environ.copy()
    env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    return env

class RollbackError(RuntimeError):
    pass

class InstallLock:
    """Windows file lock, held by GUI or updater; released on process exit."""
    def __init__(self, directory):
        self.path=Path(directory)/'.mathgenerator.lock'
        self.file=None
    def acquire(self):
        import msvcrt
        self.file=self.path.open('a+b')
        try:
            self.file.seek(0,2)
            if not self.file.tell():
                self.file.write(b'0'); self.file.flush()
            self.file.seek(0)
            msvcrt.locking(self.file.fileno(),msvcrt.LK_NBLCK,1)
        except BaseException:
            self.file.close(); self.file=None
            raise
        return self
    def close(self):
        if self.file:
            self.file.close()
            self.file=None
