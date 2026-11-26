"""GitHub release updater. Standard library only; never imports downloaded code."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = 'phasis0801/Personality-MC'
API = 'https://api.github.com/repos/' + REPOSITORY
MAX_ARCHIVE = 150 * 1024 * 1024
MAX_EXPANDED = 350 * 1024 * 1024

class UpdateError(Exception):
    pass

class InstallLock:
    """Shared for running apps, exclusive during file replacement."""
    def __init__(self, root, exclusive=False):
        self.path=Path(root)/'.newsk-install.lock';self.exclusive=exclusive;self.file=None
    def __enter__(self):
        self.file=self.path.open('a+b')
        try:
            if os.name=='nt':
                import ctypes, msvcrt
                from ctypes import wintypes
                class Overlapped(ctypes.Structure):
                    _fields_=[('Internal',ctypes.c_size_t),('InternalHigh',ctypes.c_size_t),
                              ('Offset',wintypes.DWORD),('OffsetHigh',wintypes.DWORD),('hEvent',wintypes.HANDLE)]
                self.overlap=Overlapped();self.api=ctypes.WinDLL('kernel32',use_last_error=True)
                self.api.LockFileEx.argtypes=[wintypes.HANDLE,wintypes.DWORD,wintypes.DWORD,wintypes.DWORD,wintypes.DWORD,ctypes.POINTER(Overlapped)]
                self.api.LockFileEx.restype=wintypes.BOOL
                handle=msvcrt.get_osfhandle(self.file.fileno())
                if not self.api.LockFileEx(handle,1|(2 if self.exclusive else 0),0,1,0,ctypes.byref(self.overlap)):
                    raise OSError('locked')
            else:
                import fcntl
                fcntl.flock(self.file, (fcntl.LOCK_EX if self.exclusive else fcntl.LOCK_SH)|fcntl.LOCK_NB)
        except OSError:
            self.file.close();self.file=None
            raise UpdateError('같은 폴더의 매크로 또는 업데이트가 실행 중입니다. 모두 닫고 다시 시도하세요.') from None
        return self
    def __exit__(self,*_):
        if self.file:self.file.close();self.file=None

class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        p=urllib.parse.urlsplit(newurl)
        if p.scheme!='https' or p.hostname not in {'api.github.com','github.com','release-assets.githubusercontent.com','objects.githubusercontent.com'} or p.username or p.password or p.port not in (None,443):
            raise UpdateError('허용되지 않은 다운로드 주소입니다.')
        redirected=super().redirect_request(req,fp,code,msg,headers,newurl)
        if redirected:
            # Signed asset URLs need no GitHub credential.
            redirected.remove_header('Authorization')
        return redirected

def request(path,token,binary=False):
    headers={'User-Agent':'NewSK-Updater','Accept':'application/octet-stream' if binary else 'application/vnd.github+json',
             'X-GitHub-Api-Version':'2026-03-10'}
    if token:headers['Authorization']='Bearer '+token
    req=urllib.request.Request(API+path,headers=headers)
    try:return urllib.request.build_opener(SafeRedirect()).open(req,timeout=20)
    except urllib.error.HTTPError as e:
        messages={401:'GitHub 키가 유효하지 않습니다. 새 키를 저장하세요.',403:'접근 권한 또는 GitHub 요청 한도를 확인하세요.',404:'배포를 찾지 못했습니다. 저장소 선택과 Contents 읽기 권한을 확인하세요.'}
        raise UpdateError(messages.get(e.code,'GitHub 응답 오류입니다. 잠시 후 다시 시도하세요.')) from None
    except (OSError,ValueError):raise UpdateError('GitHub 연결 실패. 인터넷 연결을 확인하세요.') from None

def version(text):
    if not re.fullmatch(r'v?\d{1,5}\.\d{1,5}\.\d{1,5}',text):raise UpdateError('버전 번호 형식이 올바르지 않습니다.')
    return tuple(map(int,text.lstrip('v').split('.')))

def select_release(data,current):
    if data.get('draft') or data.get('prerelease'):raise UpdateError('정식 배포가 아닙니다.')
    assets=[]
    for a in data.get('assets',[]):
        match=re.fullmatch(r'NewSK_[vV](\d+\.\d+\.\d+)\.zip',a.get('name',''))
        if match and a.get('state')=='uploaded':assets.append((match.group(1),a))
    if len(assets)!=1:raise UpdateError('배포 ZIP이 없거나 여러 개입니다. NewSK_V버전.zip 한 개를 첨부하세요.')
    v,a=assets[0];tag=data.get('tag_name','')
    if tag!='macro' and version(tag)!=version(v):raise UpdateError('태그와 ZIP 버전이 서로 다릅니다.')
    if version(v)<=version(current):return None
    digest=a.get('digest') or ''
    if not re.fullmatch(r'sha256:[0-9a-f]{64}',digest):raise UpdateError('GitHub 파일 검증값이 없습니다. ZIP을 새 릴리스에 다시 업로드하세요.')
    if not isinstance(a.get('id'),int) or a['id']<=0 or not 0<a.get('size',0)<=MAX_ARCHIVE:raise UpdateError('배포 파일 정보가 올바르지 않습니다.')
    return {'version':v,'id':a['id'],'size':a['size'],'sha256':digest[7:]}

def latest(token,current):
    with request('/releases/latest',token) as f:raw=f.read(2*1024*1024+1)
    if len(raw)>2*1024*1024:raise UpdateError('배포 정보가 너무 큽니다.')
    try:return select_release(json.loads(raw),current)
    except (ValueError,TypeError,KeyError,AttributeError):raise UpdateError('배포 정보를 읽지 못했습니다.') from None

def download(release,token,destination):
    digest=hashlib.sha256();size=0;start=time.monotonic()
    try:
        with request('/releases/assets/'+str(release['id']),token,True) as src,Path(destination).open('wb') as dst:
            while True:
                chunk=src.read(256*1024)
                if not chunk:break
                size+=len(chunk)
                if size>MAX_ARCHIVE or time.monotonic()-start>180:raise UpdateError('다운로드 크기 또는 시간 제한을 초과했습니다.')
                digest.update(chunk);dst.write(chunk)
        if size!=release['size'] or digest.hexdigest()!=release['sha256']:raise UpdateError('다운로드 파일 검증 실패. 기존 설치는 변경하지 않았습니다.')
    except Exception:
        Path(destination).unlink(missing_ok=True);raise

TOP_FILES={'NewSK.py','Update.py','Run.bat','Update.bat','Run_Tests.bat','bootstrap.py','requirements.txt','vision_config.json','advanced_templates.json','SHA256SUMS.txt'}
TOP_DIRS={'newsk','templates','advanced_templates','tests'}

def safe_name(name):
    p=PurePosixPath(name)
    if not name or '\\' in name or str(p)!=name or p.is_absolute() or any(x in ('','..','.') for x in p.parts):raise UpdateError('잘못된 ZIP 경로입니다.')
    for part in p.parts:
        if re.search(r'[<>:"|?*\x00-\x1f]',part) or part.endswith((' ','.')) or part.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*[f'COM{i}' for i in range(1,10)],*[f'LPT{i}' for i in range(1,10)]}:raise UpdateError('지원하지 않는 파일명입니다.')
    if (p.parts[0] not in TOP_DIRS and name not in TOP_FILES and not (len(p.parts)==1 and p.suffix in ('.txt','.md'))):raise UpdateError('프로그램 이외의 파일이 배포에 포함되어 있습니다.')
    if '__pycache__' in p.parts or p.suffix in ('.pyc','.dpapi') or p.name.lower() in ('settings.json','.env'):raise UpdateError('설정 또는 개인 파일이 배포에 포함되어 있습니다.')
    return name

def manifest(text):
    out={};fold=set()
    for line in text.splitlines():
        h,sep,n=line.partition('  ')
        if not sep or not re.fullmatch('[0-9a-f]{64}',h):raise UpdateError('파일 목록 검증 실패')
        safe_name(n)
        if n.casefold() in fold or n=='SHA256SUMS.txt':raise UpdateError('중복된 파일 목록입니다.')
        out[n]=h;fold.add(n.casefold())
    return out

def stage_archive(archive,stage,expected_version):
    stage=Path(stage);stage.mkdir(parents=True,exist_ok=False)
    with zipfile.ZipFile(archive) as z:
        entries={};total=0;fold=set()
        for info in z.infolist():
            if info.is_dir():continue
            if not info.filename.startswith('NewSK_V8/'):raise UpdateError('NewSK_V8 폴더가 없는 ZIP입니다.')
            name=safe_name(info.filename[len('NewSK_V8/'):])
            if name.casefold() in fold or stat.S_ISLNK(info.external_attr>>16):raise UpdateError('중복 파일 또는 링크는 설치하지 않습니다.')
            fold.add(name.casefold());entries[name]=info;total+=info.file_size
            if total>MAX_EXPANDED or len(entries)>5000:raise UpdateError('압축 해제 크기 제한을 초과했습니다.')
        if 'SHA256SUMS.txt' not in entries:raise UpdateError('파일 검증 목록이 없습니다.')
        hashes=manifest(z.read(entries['SHA256SUMS.txt']).decode('utf8'))
        if set(entries)!=(set(hashes)|{'SHA256SUMS.txt'}):raise UpdateError('검증 목록과 ZIP 내용이 다릅니다.')
        for name,info in entries.items():
            data=z.read(info)
            if name in hashes and hashlib.sha256(data).hexdigest()!=hashes[name]:raise UpdateError('배포 내부 파일 검증 실패')
            dest=stage/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
    for required in ('NewSK.py','newsk/__init__.py','newsk/updater.py','Update.py','requirements.txt','bootstrap.py'):
        if not (stage/required).is_file():raise UpdateError('필수 프로그램 파일이 없습니다.')
    declared=re.fullmatch(r'\s*__version__\s*=\s*[\'\"](\d+\.\d+\.\d+)[\'\"]\s*', (stage/'newsk/__init__.py').read_text())
    if not declared or version(declared.group(1))!=version(expected_version):raise UpdateError('프로그램 버전과 배포 버전이 다릅니다.')
    return sorted(entries)

def atomic_json(path,data):
    path=Path(path);tmp=path.with_suffix('.tmp')
    with tmp.open('w',encoding='utf8') as f:json.dump(data,f);f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)

def check_target(root,name):
    safe_name(name);target=Path(root)/name
    for p in [target,*target.parents]:
        if p==root:break
        if p.is_symlink() or (hasattr(p,'is_junction') and p.is_junction()):raise UpdateError('설치 경로의 링크는 지원하지 않습니다.')
    if target.exists() and not target.is_file():raise UpdateError('파일 위치에 폴더가 있습니다.')
    return target

def replace_file(source,target):
    target.parent.mkdir(parents=True,exist_ok=True)
    temp=target.with_name(target.name+'.newsk-tmp')
    try:shutil.copy2(source,temp);os.replace(temp,target)
    finally:temp.unlink(missing_ok=True)

def recover(root):
    root=Path(root).resolve();record=root/'.updates/transaction.json'
    if not record.exists():return False
    data=json.loads(record.read_text());backup=root/'.updates'/data['backup']
    if backup.parent!=root/'.updates' or not backup.name.startswith('backup-'):raise UpdateError('복구 기록 확인이 필요합니다.')
    for name,existed in data['files'].items():
        target=check_target(root,name)
        if existed:replace_file(backup/name,target)
        else:target.unlink(missing_ok=True)
    record.unlink();return True

def install(root,stage,names,replace=replace_file):
    # Caller must hold exclusive InstallLock. Keep the complete prior files.
    root=Path(root).resolve();stage=Path(stage)
    if (root/'requirements.txt').read_bytes()!=(stage/'requirements.txt').read_bytes():
        raise UpdateError('필요 모듈이 변경된 버전입니다. 이번 버전은 수동 설치가 필요합니다.')
    old=manifest((root/'SHA256SUMS.txt').read_text())
    old_names=set(old)|{'SHA256SUMS.txt'};new_names=set(names)
    all_names=sorted(old_names|new_names)
    for name in all_names:
        target=check_target(root,name)
        if name not in old_names and target.exists():raise UpdateError('새 파일 위치에 기존 사용자 파일이 있습니다.')
    base=root/'.updates';base.mkdir(exist_ok=True)
    backup=Path(tempfile.mkdtemp(prefix='backup-',dir=base))
    prior={name:(root/name).exists() for name in all_names}
    for name,exists in prior.items():
        if exists:
            dest=backup/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,dest)
    atomic_json(base/'transaction.json',{'backup':backup.name,'files':prior})
    try:
        for name in all_names:
            if name in new_names:replace(stage/name,root/name)
            else:(root/name).unlink(missing_ok=True)
        for cache in (root/'newsk').rglob('__pycache__'):shutil.rmtree(cache)
        (base/'transaction.json').unlink()
    except Exception:
        recover(root)
        raise UpdateError('설치에 실패하여 이전 파일로 복구했습니다.') from None
    return backup
