"""Per-provider API keys protected by Windows current-user DPAPI.

Reference: https://learn.microsoft.com/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata
No machine-wide flag, plaintext fallback, API key logging, or extra dependency.
"""
import ctypes
import json
import os
from pathlib import Path
import tempfile

PROVIDERS = ('gemini', 'openai', 'github', 'sub_gemini', 'sub_openai', 'game_login')


def dpapi(data, decrypt=False):
    if os.name != 'nt':
        raise OSError('API 키 암호화 저장은 Windows에서 지원합니다.')
    class Blob(ctypes.Structure):
        _fields_ = [('cbData', ctypes.c_uint32), ('pbData', ctypes.POINTER(ctypes.c_ubyte))]
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    blobptr = ctypes.POINTER(Blob)
    crypt.CryptProtectData.argtypes = [blobptr, ctypes.c_wchar_p, blobptr, ctypes.c_void_p,
                                      ctypes.c_void_p, ctypes.c_uint32, blobptr]
    crypt.CryptProtectData.restype = ctypes.c_int
    crypt.CryptUnprotectData.argtypes = [blobptr, ctypes.c_void_p, blobptr, ctypes.c_void_p,
                                        ctypes.c_void_p, ctypes.c_uint32, blobptr]
    crypt.CryptUnprotectData.restype = ctypes.c_int
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buf = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
    output = Blob()
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    # CRYPTPROTECT_UI_FORBIDDEN = 1; deliberately not LOCAL_MACHINE.
    try:
        if not fn(ctypes.byref(source), None if decrypt else 'NewSK API key',
                  None, None, None, 1, ctypes.byref(output)):
            raise OSError('Windows 키 암호화/복호화 실패 (코드 %d)' % ctypes.get_last_error())
        return ctypes.string_at(output.pbData, output.cbData)
    finally:
        if output.pbData:
            ctypes.memset(output.pbData, 0, output.cbData)
            kernel.LocalFree(ctypes.cast(output.pbData, ctypes.c_void_p))
        ctypes.memset(buf, 0, len(data))


class KeyStore:
    def __init__(self, root=None, codec=dpapi):
        # Stable user storage survives extracting a new release into another folder.
        base = Path(os.environ.get('LOCALAPPDATA') or (Path.home()/'AppData'/'Local'))
        self.root = Path(root) if root is not None else base/'NewSK'/'api_keys'
        self.codec = codec

    def path(self, provider):
        if provider not in PROVIDERS:
            raise ValueError('지원하지 않는 API 제공자')
        return self.root/(provider+'.dpapi')

    def load(self, provider):
        path = self.path(provider)
        if not path.exists():return ''
        with path.open('rb') as f:encrypted = f.read(65537)
        if len(encrypted)>65536:raise ValueError('저장된 키 파일이 잘못되었습니다.')
        obj = json.loads(self.codec(encrypted, decrypt=True).decode('utf8'))
        if (not isinstance(obj,dict) or obj.get('schema')!=1 or obj.get('provider')!=provider
                or not isinstance(obj.get('key'),str) or len(obj['key'])>8192):
            raise ValueError('저장된 키 형식이 맞지 않습니다.')
        return obj['key']

    def save(self, provider, key):
        path = self.path(provider)
        key = key.strip()
        if not key:
            self.delete(provider)
            return
        if len(key)>8192:raise ValueError('API 키 길이를 확인하세요.')
        raw = json.dumps({'schema':1,'provider':provider,'key':key},ensure_ascii=False).encode('utf8')
        encrypted = self.codec(raw)
        if not encrypted:raise OSError('키 암호화 결과가 비어 있습니다.')
        self.root.mkdir(parents=True,exist_ok=True)
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.root,prefix=provider+'.',suffix='.tmp',delete=False) as f:
                temp = Path(f.name)
                f.write(encrypted);f.flush();os.fsync(f.fileno())
            os.replace(temp,path)
        finally:
            if temp is not None:temp.unlink(missing_ok=True)

    def delete(self, provider):
        self.path(provider).unlink(missing_ok=True)
