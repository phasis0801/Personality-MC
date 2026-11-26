import copy
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.request
import zipfile
from newsk import updater as u
from newsk.credentials import KeyStore
from test_credentials import codec

class Updates(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def release(self,v='8.1.10',tag=None):
        return dict(tag_name=tag or 'v'+v,assets=[dict(name='NewSK_V'+v+'.zip',state='uploaded',id=1,size=100,digest='sha256:'+'a'*64)])
    def files(self,v):
        return {'NewSK.py':b'print(1)','Update.py':b'print(2)','newsk/__init__.py':('__version__ = "'+v+'"\n').encode(),
                'newsk/updater.py':b'# updater','requirements.txt':b'same','bootstrap.py':b'# boot'}
    def write_install(self,path,files):
        path.mkdir(parents=True,exist_ok=True)
        for n,b in files.items():
            p=path/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
        (path/'SHA256SUMS.txt').write_text(''.join(hashlib.sha256(b).hexdigest()+'  '+n+'\n' for n,b in files.items()))
    def archive(self,files,extra=None):
        p=self.root/'test.zip'
        with zipfile.ZipFile(p,'w') as z:
            for n,b in files.items():z.writestr('NewSK_V8/'+n,b)
            z.writestr('NewSK_V8/SHA256SUMS.txt',''.join(hashlib.sha256(b).hexdigest()+'  '+n+'\n' for n,b in files.items()))
            for n,b in (extra or {}).items():z.writestr(n,b)
        return p
    def test_numeric_versions_and_legacy_macro(self):
        self.assertEqual(u.select_release(self.release(), '8.1.9')['version'],'8.1.10')
        self.assertIsNone(u.select_release(self.release('8.1.8','macro'),'8.1.9'))
        self.assertIsNone(u.select_release(self.release('8.1.9'),'8.1.9'))
        with self.assertRaises(u.UpdateError):u.select_release(self.release(tag='v9.0.0'),'8.1.9')
    def test_missing_digest_and_duplicate_asset_rejected(self):
        data=self.release();data['assets'][0]['digest']=None
        with self.assertRaises(u.UpdateError):u.select_release(data,'8.1.9')
        data=self.release();data['assets']*=2
        with self.assertRaises(u.UpdateError):u.select_release(data,'8.1.9')
    def test_stage_valid_archive_and_internal_version(self):
        p=self.archive(self.files('8.1.10'))
        names=u.stage_archive(p,self.root/'staged','8.1.10');self.assertIn('NewSK.py',names)
        with self.assertRaises(u.UpdateError):u.stage_archive(p,self.root/'bad-version','8.1.11')
    def test_traversal_settings_and_case_collisions_rejected(self):
        for i,name in enumerate(['NewSK_V8/../escape.py','NewSK_V8/settings.json','NewSK_V8/newsk/CON.py','NewSK_V8/newsk/../x.py','NewSK_V8/Newsk.py']):
            with self.subTest(name=name):
                p=self.archive(self.files('8.1.10'),{name:b'bad'})
                with self.assertRaises(u.UpdateError):u.stage_archive(p,self.root/f'bad{i}','8.1.10')
    def test_corrupt_file_hash_rejected(self):
        p=self.archive(self.files('8.1.10'))
        with zipfile.ZipFile(p) as z:data={n:z.read(n) for n in z.namelist()}
        data['NewSK_V8/NewSK.py']=b'changed'
        with zipfile.ZipFile(p,'w') as z:
            for n,b in data.items():z.writestr(n,b)
        with self.assertRaises(u.UpdateError):u.stage_archive(p,self.root/'bad-hash','8.1.10')
    def test_install_preserves_user_data_and_removes_obsolete_code(self):
        app=self.root/'app';old=self.files('8.1.9');old['newsk/obsolete.py']=b'old';self.write_install(app,old)
        (app/'settings.json').write_text('user settings');(app/'sessions').mkdir();(app/'sessions/progress.json').write_text('progress')
        files=self.files('8.1.10');files['newsk/feature.py']=b'new'
        stage=self.root/'stage';names=u.stage_archive(self.archive(files),stage,'8.1.10')
        with u.InstallLock(app,True):backup=u.install(app,stage,names)
        self.assertEqual((app/'settings.json').read_text(),'user settings');self.assertEqual((app/'sessions/progress.json').read_text(),'progress')
        self.assertFalse((app/'newsk/obsolete.py').exists());self.assertTrue((backup/'newsk/obsolete.py').exists())
        self.assertEqual((app/'newsk/__init__.py').read_bytes(),files['newsk/__init__.py'])
    def test_install_failure_rolls_back(self):
        app=self.root/'app';old=self.files('8.1.9');self.write_install(app,old)
        new=self.files('8.1.10');new['newsk/aaa.py']=b'new'
        stage=self.root/'stage';names=u.stage_archive(self.archive(new),stage,'8.1.10');calls=[]
        def fail(src,dst):
            calls.append(src)
            if len(calls)==5:raise OSError('disk failure')
            u.replace_file(src,dst)
        with self.assertRaises(u.UpdateError):u.install(app,stage,names,replace=fail)
        for n,b in old.items():self.assertEqual((app/n).read_bytes(),b)
        self.assertFalse((app/'newsk/aaa.py').exists());self.assertFalse((app/'.updates/transaction.json').exists())
    def test_interrupted_install_recovered_next_time(self):
        app=self.root/'app';old=self.files('8.1.9');self.write_install(app,old)
        stage=self.root/'stage';names=u.stage_archive(self.archive(self.files('8.1.10')),stage,'8.1.10')
        count=[0]
        def interrupt(src,dst):
            u.replace_file(src,dst);count[0]+=1
            if count[0]==4:raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):u.install(app,stage,names,replace=interrupt)
        self.assertTrue((app/'.updates/transaction.json').exists())
        with u.InstallLock(app,True):self.assertTrue(u.recover(app))
        for n,b in old.items():self.assertEqual((app/n).read_bytes(),b)
    def test_changed_dependencies_refuse_before_mutation(self):
        app=self.root/'app';self.write_install(app,self.files('8.1.9'))
        files=self.files('8.1.10');files['requirements.txt']=b'changed'
        stage=self.root/'stage';names=u.stage_archive(self.archive(files),stage,'8.1.10')
        with self.assertRaises(u.UpdateError):u.install(app,stage,names)
        self.assertFalse((app/'.updates').exists())
    def test_shared_apps_block_installer_and_installer_blocks_apps(self):
        with u.InstallLock(self.root):
            with u.InstallLock(self.root):pass
            with self.assertRaises(u.UpdateError):
                with u.InstallLock(self.root,True):pass
        with u.InstallLock(self.root,True):
            with self.assertRaises(u.UpdateError):
                with u.InstallLock(self.root):pass
    def test_redirect_strips_credentials_and_blocks_unknown_hosts(self):
        req=urllib.request.Request(u.API+'/releases/assets/1',headers={'Authorization':'Bearer synthetic-secret'})
        new=u.SafeRedirect().redirect_request(req,None,302,'',{},'https://release-assets.githubusercontent.com/test?sig=test')
        self.assertFalse(new.has_header('Authorization'))
        for url in ('http://github.com/file','https://evil.example/file','https://user:pass@github.com/file'):
            with self.assertRaises(u.UpdateError):u.SafeRedirect().redirect_request(req,None,302,'',{},url)
    def test_corrupt_download_deleted(self):
        p=self.root/'bad.zip';release={'id':1,'size':3,'sha256':'a'*64}
        with patch.object(u,'request',return_value=io.BytesIO(b'bad')):
            with self.assertRaises(u.UpdateError):u.download(release,'synthetic-secret',p)
        self.assertFalse(p.exists())
    def test_github_credential_is_separate_and_encrypted(self):
        store=KeyStore(self.root,codec);store.save('github','github-synthetic');store.save('gemini','gemini-synthetic')
        self.assertEqual(store.load('github'),'github-synthetic')
        self.assertNotIn(b'github-synthetic',store.path('github').read_bytes())
        store.delete('github');self.assertEqual(store.load('gemini'),'gemini-synthetic')
