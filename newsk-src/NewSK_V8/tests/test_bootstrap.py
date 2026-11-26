import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
import bootstrap as b


def info(version=(3,14), executable=r'C:\Users\test user\Python314\python.exe', prefix=None, **extra):
    return dict(version=list(version), bits=64, executable=executable,
                prefix=prefix or r'C:\Users\test user\Python314', implementation='cpython', free_threaded=False, **extra)


def answer(value=None, code=0):
    return subprocess.CompletedProcess([], code, json.dumps(value) if value is not None else '', '')


class BootstrapTests(unittest.TestCase):
    def test_default_315_with_314_installed_selects_explicit_314(self):
        commands=[]
        def run(cmd,**kwargs):
            commands.append(cmd)
            if cmd[:2]==['py','-3.14']:return answer(info())
            return answer(info((3,15),executable='default315.exe'))
        selected=b.choose_python(run,current='default315.exe')
        self.assertEqual(selected['version'],[3,14])
        self.assertEqual(len(commands),1)
        self.assertNotIn(['py','-3'],[c[:2] for c in commands])

    def test_313_only_does_not_stop_after_missing_314(self):
        def run(cmd,**kw):return answer(info((3,13))) if cmd[:2]==['py','-3.13'] else answer(code=103)
        self.assertEqual(b.choose_python(run)['version'],[3,13])

    def test_32_bit_and_free_threaded_runtime_are_not_used(self):
        for field,value in [('bits',32),('free_threaded',True)]:
            def run(cmd,**kw):
                if cmd[:2]==['py','-3.14']:
                    data=info();data[field]=value;return answer(data)
                if cmd[:2]==['py','-3.13']:return answer(info((3,13)))
                return answer(code=1)
            self.assertEqual(b.choose_python(run)['version'],[3,13])

    def test_ignored_selector_does_not_accept_default_315(self):
        with self.assertRaises(RuntimeError):b.choose_python(lambda *a,**k:answer(info((3,15))))

    def test_missing_launcher_falls_back_to_supported_current_executable(self):
        def run(cmd,**kw):
            if cmd[0]=='py':raise FileNotFoundError()
            return answer(info((3,12),executable=cmd[0]))
        self.assertEqual(b.choose_python(run,current='/supported/python')['executable'],'/supported/python')

    def test_probe_timeout_or_invalid_output_does_not_abort_search(self):
        def run(cmd,**kw):
            if cmd[:2]==['py','-3.14']:raise subprocess.TimeoutExpired(cmd,10)
            if cmd[:2]==['py','-3.13']:return subprocess.CompletedProcess(cmd,0,'not json','')
            if cmd[:2]==['py','-3.12']:return answer(info((3,12)))
            return answer(code=1)
        self.assertEqual(b.choose_python(run)['version'],[3,12])

    def test_probe_disables_runtime_install_without_dropping_api_setting(self):
        with patch.dict(os.environ,{'PYLAUNCHER_ALLOW_INSTALL':'1','PYTHONHOME':'bad',
                                    'PYTHONPATH':'wrong','OPENAI_API_KEY':'fake-test-only'}):
            env=b.child_environment()
            self.assertEqual(env['PYTHON_MANAGER_AUTOMATIC_INSTALL'],'false')
            self.assertNotIn('PYLAUNCHER_ALLOW_INSTALL',env)
            self.assertNotIn('PYTHONHOME',env);self.assertNotIn('PYTHONPATH',env)
            self.assertEqual(env['OPENAI_API_KEY'],'fake-test-only')

    def test_old_venv_is_untouched_and_new_env_uses_selected_path(self):
        with tempfile.TemporaryDirectory(prefix='newsk 한글 ') as tmp:
            root=Path(tmp);old=root/'.venv';old.mkdir();(old/'keep.txt').write_text('keep')
            selected=info();commands=[]
            def run(cmd,**kw):
                commands.append(cmd)
                if '-m' in cmd and 'venv' in cmd:
                    env=Path(cmd[-1]);exe=b.environment_python(env);exe.parent.mkdir(parents=True);exe.touch()
                    return answer()
                env=root/'.venv-py314';return answer(info(executable=str(cmd[0]),prefix=str(env)))
            result=b.prepare_environment(root,selected,run,lambda _:None)
            self.assertEqual(result,b.environment_python(root/'.venv-py314'))
            self.assertEqual(commands[0][0],selected['executable'])
            self.assertEqual(commands[0][-1],str(root/'.venv-py314'))
            self.assertEqual((old/'keep.txt').read_text(),'keep')

    def test_valid_versioned_environment_is_reused_without_venv_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);env=root/'.venv-py314';exe=b.environment_python(env)
            exe.parent.mkdir(parents=True);exe.touch()
            run=Mock(return_value=answer(info(executable=str(exe),prefix=str(env))))
            self.assertEqual(b.prepare_environment(root,info(),run),exe)
            self.assertEqual(run.call_count,1)
            self.assertNotIn('venv',run.call_args.args[0])

    def test_invalid_environment_is_backed_up_and_rebuilt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);env=root/'.venv-py314';exe=b.environment_python(env)
            exe.parent.mkdir(parents=True);exe.touch();(env/'keep.txt').write_text('old')
            built=False
            def run(cmd,**kw):
                nonlocal built
                if 'venv' in cmd:
                    built=True;exe.parent.mkdir(parents=True);exe.touch();return answer()
                return answer(info((3,14) if built else (3,15),executable=str(exe),prefix=str(env)))
            b.prepare_environment(root,info(),run,lambda _:None)
            self.assertTrue(built);self.assertEqual(len(list(root.glob('.venv-py314.backup-*'))),1)
            self.assertEqual(next(root.glob('.venv-py314.backup-*/keep.txt')).read_text(),'old')

    def test_failed_venv_build_does_not_install_or_start_app(self):
        with tempfile.TemporaryDirectory() as tmp:
            run=Mock(return_value=answer(code=1))
            with self.assertRaises(RuntimeError):b.prepare_environment(Path(tmp),info(),run,lambda _:None)
            self.assertEqual(run.call_count,1)

    def test_macro_and_tests_use_selected_environment_executable(self):
        root=Path('/project');exe=root/'.venv-py314/Scripts/python.exe'
        for mode in ('','test'):
            with patch.object(b,'choose_python',return_value=info()),patch.object(b,'prepare_environment',return_value=exe), \
                 patch.object(b,'dependencies_ready',return_value=True):
                run=Mock(return_value=answer())
                self.assertEqual(b.launch(root,mode,run,lambda _:None),0)
                cmd=run.call_args.args[0];self.assertEqual(cmd[0],str(exe))
                self.assertEqual(run.call_count,1)
                self.assertIn('unittest' if mode=='test' else str(root/'NewSK.py'),cmd)

    def test_failed_pip_never_starts_macro(self):
        with patch.object(b,'choose_python',return_value=info()),patch.object(b,'prepare_environment',return_value=Path('/env/python')), \
             patch.object(b,'dependencies_ready',return_value=False):
            run=Mock(return_value=answer(code=1))
            with self.assertRaises(RuntimeError):b.launch(Path('/project'),run=run,emit=lambda _:None)
            self.assertEqual(run.call_count,1);self.assertIn('pip',run.call_args.args[0])

    def test_import_failure_details_are_visible(self):
        logs=[];run=Mock(return_value=subprocess.CompletedProcess([],1,b'',b'No module named tkinter'))
        self.assertFalse(b.dependencies_ready(Path('/env/python'),Path('/project'),run,logs.append))
        self.assertIn('No module named tkinter',''.join(logs))

    def test_check_mode_never_installs_or_launches(self):
        with patch.object(b,'choose_python',return_value=info()),patch.object(b,'prepare_environment') as prepare:
            self.assertEqual(b.launch(Path('/project'),'--check',emit=lambda _:None),0)
            prepare.assert_not_called()
