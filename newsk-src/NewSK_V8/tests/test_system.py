import json
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
import cv2
import numpy as np
from newsk.storage import Checkpoint, DeviceLock, save_settings, load_settings
from newsk.transport import Adb, TransportUnavailable
from newsk.journal import Journal
from newsk.types import Observation
from newsk.advisor import Advisor, Advice, parse_advice

ANSWER=dict(kind='connection_notice',reason='연결 실패 안내',confidence=.99,single_button=True,costs_resources=False,button_label='재시도',x=640,y=500)
def response(obj=ANSWER,provider='openai'):
    key,kind,texttype=('steps','model_output','text') if provider=='gemini' else ('output','message','output_text')
    return {'status':'completed',key:[{'type':kind,'content':[{'type':texttype,'text':json.dumps(obj)}]}]}

class AdvisorTests(unittest.TestCase):
    def test_both_provider_formats_parse(self):
        for p in ('openai','gemini'):self.assertEqual(parse_advice(response(provider=p),p).x,640)
    def test_invalid_or_refused_advice_rejected(self):
        bad=[dict(ANSWER,x=1280),dict(ANSWER,x=True),dict(ANSWER,confidence=float('nan')),
             dict(ANSWER,single_button='true'),dict(ANSWER,kind='sell'),dict(ANSWER,shell='evil')]
        for obj in bad:
            with self.subTest(obj=obj),self.assertRaises(ValueError):parse_advice(response(obj))
        with self.assertRaises(ValueError):parse_advice({'status':'incomplete','output':[]})
        with self.assertRaises(ValueError):parse_advice({'status':'completed','output':[]})
    def test_retry_is_opt_in_and_strict(self):
        a=Advisor(auto_retry=False)
        self.assertFalse(a.allow_retry(Advice(**ANSWER)))
        a.auto_retry=True;self.assertTrue(a.allow_retry(Advice(**ANSWER)))
        for change in [dict(kind='resource_shortage'),dict(costs_resources=True),dict(single_button=False),
                       dict(button_label='구매'),dict(confidence=.9),dict(x=30),dict(y=10)]:
            self.assertFalse(a.allow_retry(Advice(**dict(ANSWER,**change))))
    def test_payloads_are_stateless_and_no_secret_in_body(self):
        obs=Observation('unknown',image=np.zeros((720,1280,3),np.uint8))
        for p in ('openai','gemini'):
            a=Advisor(key='FAKE_TEST_SECRET',provider=p)
            payload=a.payload(obs,'hero','summon',False)
            self.assertFalse(payload['store']);self.assertNotIn(a.key,json.dumps(payload))
            self.assertNotIn('tools',payload)
            if p=='gemini':self.assertEqual(payload['input'][1]['mime_type'],'image/jpeg')
            else:self.assertTrue(payload['text']['format']['strict'])
    def test_http_routes_key_to_only_selected_provider(self):
        obs=Observation('unknown',image=np.zeros((20,30,3),np.uint8))
        class Reply:
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def read(self,n):return b'{}'
        for p,host,header in [('gemini','generativelanguage.googleapis.com','X-goog-api-key'),
                              ('openai','api.openai.com','Authorization')]:
            a=Advisor(key='test-only',provider=p)
            with patch('urllib.request.build_opener') as opener:
                opener.return_value.open.return_value=Reply();a._http(a.payload(obs,'hero','',False))
                req=opener.return_value.open.call_args.args[0]
                self.assertEqual(req.host,host);self.assertIn('test-only',req.get_header(header))
                self.assertNotIn('test-only',req.full_url)
                self.assertIsNone(req.get_header('Authorization' if p=='gemini' else 'X-goog-api-key'))
    def test_api_failure_does_not_block_or_leak_key(self):
        finished=threading.Event();logs=[]
        def sender(_):finished.set();raise RuntimeError('FAKE_SECRET')
        a=Advisor(key='FAKE_SECRET',enabled=True,sender=sender,log=logs.append)
        o=Observation('unknown',fingerprint='a',image=np.zeros((20,30,3),np.uint8))
        self.assertTrue(a.request(o,'hero','',False));self.assertTrue(finished.wait(2))
        # Join the actual worker through the log callback completion, without arbitrary sleep.
        for thread in threading.enumerate():
            if thread.name.startswith('Thread-') and thread is not threading.current_thread():thread.join(2)
        self.assertIsNone(a.poll());self.assertNotIn('FAKE_SECRET',' '.join(logs))
    def test_call_cap_cooldown_and_unchanged_screen(self):
        clock=[100.];a=Advisor(key='test',enabled=True,max_per_hour=2,clock=lambda:clock[0],sender=lambda _:response())
        def request(fp):
            o=Observation('unknown',fingerprint=fp,image=np.zeros((20,30,3),np.uint8))
            with patch('threading.Thread') as thread:
                result=a.request(o,'hero','',False)
                if result:thread.call_args.kwargs['target']()
            return result
        self.assertTrue(request('a'));self.assertFalse(request('b'))
        clock[0]+=61;self.assertFalse(request('a'));self.assertTrue(request('b'))
        clock[0]+=61;self.assertFalse(request('c'))
        clock[0]+=3601;self.assertTrue(request('c'))
    def test_no_key_no_calls(self):
        a=Advisor(enabled=True);self.assertFalse(a.request(Observation('unknown'),'hero','',False))

class StorageTransportTests(unittest.TestCase):
    def test_device_lock_refuses_duplicate_and_releases(self):
        with DeviceLock('newsk-test-target'):
            with self.assertRaises(RuntimeError):
                with DeviceLock('newsk-test-target'):pass
            with DeviceLock('newsk-other-target'):pass
        with DeviceLock('newsk-test-target'):pass
    def test_same_device_address_alias_cannot_bypass_lock(self):
        with DeviceLock('localhost:21503'):
            with self.assertRaises(RuntimeError):
                with DeviceLock('127.0.0.1:21503'):pass
    def test_address_alias_uses_same_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=Checkpoint(tmp,'localhost:21503','hero');b=Checkpoint(tmp,'127.0.0.1:21503','hero')
            self.assertEqual(a.path,b.path);a.save({'phase':'summon'},None)
            self.assertEqual(b.load()['context']['phase'],'summon')
    def test_address_alias_does_not_look_like_two_emulators(self):
        a=Adb(threading.Event())
        with patch.object(a,'discover'),patch.object(a,'devices',return_value=['localhost:21503','127.0.0.1:21503']),patch.object(a,'reconnect'):
            self.assertEqual(a.connect(),'127.0.0.1:21503')
    def test_settings_never_write_secret(self):
        with tempfile.TemporaryDirectory() as tmp:
            save_settings(tmp,{'api_key':'private','key':'private','ai_provider':'gemini'})
            text=(Path(tmp)/'settings.json').read_text();self.assertNotIn('private',text)
            self.assertEqual(load_settings(tmp)['gear_limit'],6)
    def test_corrupt_checkpoint_refuses_to_guess(self):
        with tempfile.TemporaryDirectory() as tmp:
            cp=Checkpoint(tmp,'device','hero');cp.save({'phase':'summon'},None)
            cp.path.write_text('{broken')
            with self.assertRaises(ValueError):cp.load()
    def test_checkpoint_identity_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            cp=Checkpoint(tmp,'device','hero');cp.save({},None)
            value=json.loads(cp.path.read_text());value['device']='other';cp.path.write_text(json.dumps(value))
            with self.assertRaises(ValueError):cp.load()
    def test_transport_tap_timeout_is_one_command(self):
        a=Adb(threading.Event(),path='adb',device='127.0.0.1:21513');a.size=(1920,1080)
        with patch.object(a,'command',side_effect=TransportUnavailable('timeout')) as cmd:
            with self.assertRaises(TransportUnavailable):a.tap(760,621)
            cmd.assert_called_once_with('-s',a.device,'shell','input','tap','1140','932',timeout=5)
    def test_reconnect_never_switches_device_or_kills_server(self):
        a=Adb(threading.Event(),path='adb',device='127.0.0.1:21513')
        with patch.object(a,'command',return_value=b'') as cmd,patch.object(a,'devices',return_value=['127.0.0.1:21503']):
            with self.assertRaises(TransportUnavailable):a.reconnect()
            cmd.assert_called_once_with('connect','127.0.0.1:21513',timeout=3)
            self.assertEqual(a.device,'127.0.0.1:21513')
    def test_multi_device_needs_explicit_target(self):
        a=Adb(threading.Event())
        with patch.object(a,'discover'),patch.object(a,'devices',return_value=['127.0.0.1:21503','127.0.0.1:21513']):
            with self.assertRaises(TransportUnavailable):a.connect()
    def test_stop_interrupts_read_and_tap(self):
        event=threading.Event();event.set();a=Adb(event,path='adb')
        with self.assertRaises(InterruptedError):a.capture()
        with self.assertRaises(InterruptedError):a.tap(1,1)
    def test_capture_png_and_resolution_scaling(self):
        event=threading.Event();a=Adb(event,path='adb',device='test')
        _,buf=cv2.imencode('.png',np.zeros((1080,1920,3),np.uint8))
        with patch.object(a,'command',return_value=buf.tobytes()):
            self.assertEqual(a.capture().shape,(720,1280,3));self.assertEqual(a.size,(1920,1080))
    def test_corrupt_capture_retries_reads_but_never_touches(self):
        event=threading.Event();a=Adb(event,path='adb',device='test')
        _,buf=cv2.imencode('.png',np.zeros((720,1280,3),np.uint8))
        with patch.object(event,'wait',return_value=False),patch.object(a,'reconnect') as rc, \
             patch.object(a,'command',side_effect=[b'',b'bad',buf.tobytes()]) as cmd,patch.object(a,'tap') as tap:
            a.capture();self.assertEqual(rc.call_count,2);self.assertEqual(cmd.call_count,3);tap.assert_not_called()
    def test_non_16_by_9_capture_refused(self):
        a=Adb(threading.Event(),path='adb',device='test');_,buf=cv2.imencode('.png',np.zeros((100,100,3),np.uint8))
        with patch.object(a.stop,'wait',return_value=False),patch.object(a,'reconnect'),patch.object(a,'command',return_value=buf.tobytes()):
            with self.assertRaises(TransportUnavailable):a.capture()
    def test_journal_is_bounded_and_redacts_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            j=Journal(tmp,'hero',secrets=('AIza-FAKE-SECRET',))
            for i in range(300):j.event('tap','key AIza-FAKE-SECRET',xy=[1,1])
            self.assertEqual(len(j.events),240);self.assertEqual(len(j.actions),60)
            with patch('newsk.journal.time.monotonic',side_effect=range(100,108)):
                for i in range(8):j.remember(Observation('unknown',image=np.full((20,30,3),i,np.uint8)))
            self.assertEqual(len(j.frames),5)
            path=j.snapshot('test');self.assertIsNotNone(path);self.assertIsNone(j.snapshot('repeat'))
            with zipfile.ZipFile(path) as z:
                self.assertIsNone(z.testzip());text=z.read('report.json').decode()
                self.assertNotIn('AIza-FAKE-SECRET',text);self.assertIn('REDACTED',text)
                self.assertEqual(len(z.namelist()),6)
            j.close()
