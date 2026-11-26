"""Standard-library launcher; the macro never relies on the default Python tag."""
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

SUPPORTED = tuple((3, minor) for minor in range(14, 9, -1))
PROBE = (
    'import sys,json,sysconfig; '
    'print(json.dumps({"version":list(sys.version_info[:2]),'
    '"bits":64 if sys.maxsize>2**32 else 32,"executable":sys.executable,'
    '"prefix":sys.prefix,"implementation":sys.implementation.name,'
    '"free_threaded":bool(sysconfig.get_config_var("Py_GIL_DISABLED"))}))'
)


def child_environment():
    env = os.environ.copy()
    # Selection must inspect installed runtimes, not start an automatic install.
    env['PYTHON_MANAGER_AUTOMATIC_INSTALL'] = 'false'
    for name in ('PYLAUNCHER_ALLOW_INSTALL', 'PYLAUNCHER_DRYRUN', 'PYTHONHOME', 'PYTHONPATH', 'VIRTUAL_ENV'):
        env.pop(name, None)
    return env


def probe(command, run=None):
    run = run or subprocess.run
    try:
        result = run([*command, '-I', '-c', PROBE], capture_output=True, text=True,
                     encoding='utf-8', errors='replace', timeout=10, env=child_environment())
        if result.returncode:
            return None
        value = json.loads(result.stdout.strip())
        if (tuple(value['version']) not in SUPPORTED or value['bits'] != 64
                or value.get('implementation') != 'cpython' or value.get('free_threaded') is not False
                or not isinstance(value.get('executable'), str) or not value['executable']
                or not isinstance(value.get('prefix'), str) or not value['prefix']):
            return None
        return value
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None


def choose_python(run=None, current=None):
    for major, minor in SUPPORTED:
        info = probe(['py', f'-{major}.{minor}'], run)
        if info and tuple(info['version']) == (major, minor):
            return info
    for command in ([current or sys.executable], ['python']):
        info = probe(command, run)
        if info:
            return info
    raise RuntimeError('설치된 Python 3.10~3.14 64비트를 찾지 못했습니다. py -0p 결과를 확인해 주세요.')


def environment_python(folder):
    return folder / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')


def prepare_environment(root, info, run=None, emit=print):
    run = run or subprocess.run
    major, minor = info['version']
    folder = root / f'.venv-py{major}{minor}'
    executable = environment_python(folder)

    def valid_environment():
        actual = probe([str(executable)], run) if executable.is_file() else None
        return (actual and actual['version'] == info['version']
                and Path(actual['prefix']).resolve() == folder.resolve())

    if valid_environment():
        return executable
    if folder.exists():
        # Keep an invalid environment for inspection instead of deleting it.
        backup = folder.with_name(folder.name + '.backup-' + uuid.uuid4().hex[:8])
        folder.rename(backup)
        emit('기존 실행 환경이 맞지 않아 보관하고 다시 준비합니다.')
    emit(f'Python {major}.{minor} 전용 실행 환경 준비 중...')
    result = run([info['executable'], '-I', '-m', 'venv', str(folder)],
                 cwd=str(root), env=child_environment(), timeout=180)
    if result.returncode or not valid_environment():
        raise RuntimeError('실행 환경 생성에 실패했습니다. 위 오류를 확인해 주세요.')
    return executable


def dependencies_ready(executable, root, run=None, emit=None):
    run = run or subprocess.run
    result = run([str(executable), '-I', '-c', 'import cv2,numpy,keyboard,tkinter'],
                 cwd=str(root), env=child_environment(), capture_output=True, timeout=30)
    if result.returncode and emit:
        for raw in (result.stdout, result.stderr):
            if raw:
                emit(raw.decode('utf-8', 'replace') if isinstance(raw, bytes) else raw)
    return result.returncode == 0


def launch(root, mode='', run=None, emit=print):
    run = run or subprocess.run
    if mode not in ('', 'test', '--check', 'update'):
        raise ValueError('지원하는 실행 옵션: test, --check')
    info = choose_python(run)
    major, minor = info['version']
    emit(f'[NewSK] 선택한 Python: {major}.{minor} 64-bit')
    emit('[NewSK] 실행 파일: ' + info['executable'])
    if mode == '--check':
        return 0
    executable = prepare_environment(root, info, run, emit)
    if not dependencies_ready(executable, root, run):
        emit('필요한 모듈을 설치합니다. 첫 설치에는 인터넷 연결이 필요합니다.')
        result = run([str(executable), '-I', '-m', 'pip', 'install', '--disable-pip-version-check',
                      '-r', str(root / 'requirements.txt')], cwd=str(root),
                     env=child_environment(), timeout=900)
        if result.returncode:
            raise RuntimeError('모듈 설치에 실패했습니다. 위 pip 오류를 확인해 주세요.')
        if not dependencies_ready(executable, root, run, emit):
            raise RuntimeError('설치 후 모듈 검사에 실패했습니다. 위 상세 오류를 확인해 주세요.')
    command = (['-m', 'unittest', 'discover', '-s', 'tests', '-v'] if mode == 'test'
               else [str(root / ('Update.py' if mode == 'update' else 'NewSK.py'))])
    return run([str(executable), *command], cwd=str(root), env=child_environment()).returncode


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if len(argv) > 1:
            raise ValueError('실행 옵션이 너무 많습니다.')
        return launch(Path(__file__).resolve().parent, argv[0] if argv else '')
    except KeyboardInterrupt:
        print('\n실행 준비를 중단했습니다.')
        return 130
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as exc:
        print('\n[NewSK 실행 준비 오류] ' + str(exc))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
