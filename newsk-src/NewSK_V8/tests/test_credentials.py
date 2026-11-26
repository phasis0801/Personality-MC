import base64
import os
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch
from newsk.credentials import KeyStore,dpapi
from newsk.app import App

# Reversible test codec; only the Windows-only test uses real DPAPI.
def codec(raw,decrypt=False):
    return base64.b64decode(raw[5:])[::-1] if decrypt else b'TEST:'+base64.b64encode(raw[::-1])

class KeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=KeyStore(self.tmp.name,codec)
    def test_two_providers_survive_new_instance(self):
        self.store.save('gemini','google-key-test');self.store.save('openai','openai-key-test')
        other=KeyStore(self.tmp.name,codec)
        self.assertEqual(other.load('gemini'),'google-key-test');self.assertEqual(other.load('openai'),'openai-key-test')
        for p in Path(self.tmp.name).iterdir():
            self.assertNotIn(b'google-key-test',p.read_bytes());self.assertNotIn(b'openai-key-test',p.read_bytes())
    def test_delete_one_provider_preserves_the_other(self):
        self.store.save('gemini','g');self.store.save('openai','o');self.store.delete('gemini')
        self.assertEqual(self.store.load('gemini'),'');self.assertEqual(self.store.load('openai'),'o')
    def test_empty_input_deletes(self):
        self.store.save('gemini','g');self.store.save('gemini','  ')
        self.assertFalse(self.store.path('gemini').exists())
    def test_failed_encryption_does_not_replace_saved_key(self):
        self.store.save('gemini','old')
        with patch.object(self.store,'codec',side_effect=OSError('encryption failed')):
            with self.assertRaises(OSError):self.store.save('gemini','new')
        self.assertEqual(self.store.load('gemini'),'old')
    def test_atomic_replace_failure_preserves_previous_key(self):
        self.store.save('gemini','old')
        with patch('newsk.credentials.os.replace',side_effect=OSError('disk error')):
            with self.assertRaises(OSError):self.store.save('gemini','new')
        self.assertEqual(self.store.load('gemini'),'old')
        self.assertEqual(len(list(Path(self.tmp.name).glob('*.tmp'))),0)
    def test_provider_binding_rejects_swapped_files(self):
        self.store.save('gemini','g');self.store.path('openai').write_bytes(self.store.path('gemini').read_bytes())
        with self.assertRaises(ValueError):self.store.load('openai')
    def test_bad_file_never_returns_unprotected_bytes(self):
        self.store.path('gemini').write_bytes(b'plain-key')
        with self.assertRaises(Exception):self.store.load('gemini')
        with self.assertRaises(ValueError):self.store.save('../escape','value')
    def test_default_location_independent_of_working_directory(self):
        with patch.dict(os.environ,{'LOCALAPPDATA':self.tmp.name}):
            self.assertEqual(KeyStore().root,Path(self.tmp.name)/'NewSK'/'api_keys')
    def test_key_edits_switch_and_immediate_close_flush_correct_provider(self):
        # Tcl variables exercise the actual GUI callbacks without a display or live key.
        root=tk.Tcl();app=App.__new__(App);app.root=root;app.key_store=self.store
        app.settings={}
        location=patch('newsk.app.ROOT',Path(self.tmp.name));location.start();self.addCleanup(location.stop)
        app.key_save_job=None;app.key_dirty=set();app.switching_key=False
        app.provider_keys={'gemini':'','openai':''};app.previous_provider='gemini'
        app.provider=tk.StringVar(root,value='gemini');app.model=tk.StringVar(root)
        app.key=tk.StringVar(root);app.key.trace_add('write',app.key_edited)
        messages=[];app.post=lambda *a:messages.append(a)
        app.key.set('g-secret-test')
        app.provider.set('openai');app.change_provider()
        app.key.set('o-secret-test');app.flush_keys()  # start/close uses the same flush.
        self.assertEqual(self.store.load('gemini'),'g-secret-test')
        self.assertEqual(self.store.load('openai'),'o-secret-test')
        app.provider.set('gemini');app.change_provider();self.assertEqual(app.key.get(),'g-secret-test')
        self.assertFalse(app.key_dirty)
        app.delete_current_key();self.assertEqual(self.store.load('gemini'),'')
        self.assertEqual(self.store.load('openai'),'o-secret-test')
        self.assertNotIn('secret-test',repr(messages))
    def test_read_error_does_not_leak_key_through_ui(self):
        root=tk.Tcl();app=App.__new__(App);app.root=root;app.key_store=self.store
        app.key_save_job=None;app.key_dirty={'gemini'};app.provider_keys={'gemini':'secret-test'}
        messages=[];app.post=lambda *a:messages.append(a)
        with patch.object(self.store,'save',side_effect=OSError('secret-test')):
            self.assertFalse(app.flush_keys())
        self.assertIn('gemini',app.key_dirty);self.assertNotIn('secret-test',repr(messages))
    @unittest.skipUnless(os.name=='nt','Windows DPAPI runtime unavailable in Linux')
    def test_windows_native_dpapi_roundtrip(self):
        store=KeyStore(self.tmp.name)
        store.save('gemini','synthetic-native-test')
        self.assertEqual(store.load('gemini'),'synthetic-native-test')
        self.assertNotIn(b'synthetic-native-test',store.path('gemini').read_bytes())

if __name__=='__main__':unittest.main()
