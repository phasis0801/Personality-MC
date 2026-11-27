import json
import tempfile
import unittest
import urllib.error
from unittest.mock import patch
from pathlib import Path
import numpy as np
from newsk.advisor import Advisor
from newsk.types import Observation
from newsk.credentials import KeyStore
from newsk.storage import load_settings,save_settings
from test_system import response
from test_credentials import codec

def error(code):
    return urllib.error.HTTPError('https://example.invalid',code,'test',None,None)

class DualAPITests(unittest.TestCase):
    def request(self,a,fp='a'):
        o=Observation('unknown',fingerprint=fp,image=np.zeros((20,30,3),np.uint8))
        with patch('threading.Thread') as t:
            ok=a.request(o,'hero','',True)
            if ok:t.call_args.kwargs['target']()
        return ok

    def test_main_success_no_sub(self):
        sent=[]
        a=Advisor(key='main',enabled=True,sender=lambda p:response(),
                  sub_provider='gemini',sub_key='secondary',sub_sender=lambda p:sent.append(p))
        self.assertTrue(self.request(a));self.assertIsNotNone(a.poll())
        self.assertEqual(sent,[]);self.assertEqual(len(a.calls),1)

    def test_main_errors_switch_formats_and_return_to_main(self):
        for failure in (error(429),error(503),error(401),TimeoutError(),ValueError()):
            with self.subTest(failure=type(failure).__name__):
                sent=[];clock=[100.]
                def main(p):
                    sent.append(('main',p))
                    if len(sent)==1:raise failure
                    return response()
                def sub(p):
                    sent.append(('sub',p));return response(provider='gemini')
                a=Advisor(key='main',enabled=True,sender=main,clock=lambda:clock[0],
                          sub_provider='gemini',sub_key='secondary',sub_model='custom-gemini',sub_sender=sub)
                self.assertTrue(self.request(a));self.assertIsNotNone(a.poll())
                self.assertEqual([x[0] for x in sent],['main','sub'])
                self.assertIn('instructions',sent[0][1])
                self.assertIn('system_instruction',sent[1][1])
                self.assertEqual(sent[1][1]['model'],'custom-gemini')
                self.assertNotIn('secondary',json.dumps(sent))
                self.assertEqual(len(a.calls),2)
                clock[0]+=61
                self.request(a,'b')
                self.assertEqual(sent[-1][0],'main')

    def test_sub_failure_once_and_shared_budget(self):
        sent=[];clock=[100.]
        def main(p):sent.append('main');raise error(503)
        def sub(p):sent.append('sub');raise error(503)
        a=Advisor(key='main',enabled=True,sender=main,clock=lambda:clock[0],
                  sub_provider='gemini',sub_key='secondary',sub_sender=sub,max_per_hour=3)
        self.request(a);self.assertIsNone(a.poll())
        clock[0]+=2;self.request(a);self.assertEqual(sent,['main','sub','main'])
        clock[0]+=100;self.assertFalse(self.request(a,'b'))

    def test_one_call_budget_no_failover(self):
        sent=[]
        def main(p):raise error(503)
        a=Advisor(key='main',enabled=True,sender=main,max_per_hour=1,
                  sub_provider='gemini',sub_key='secondary',sub_sender=lambda p:sent.append(p))
        self.request(a);self.assertEqual(sent,[]);self.assertEqual(len(a.calls),1)

    def test_missing_main_key_uses_configured_sub(self):
        a=Advisor(enabled=True,sub_provider='gemini',sub_key='secondary',
                  sub_sender=lambda p:response(provider='gemini'))
        self.request(a);self.assertIsNotNone(a.poll());self.assertEqual(len(a.calls),1)

    def test_http_route_sub_credentials(self):
        class Reply:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,n):return b'{}'
        for primary,secondary,host,header,forbidden in (
            ('openai','gemini','generativelanguage.googleapis.com','X-goog-api-key','Authorization'),
            ('gemini','openai','api.openai.com','Authorization','X-goog-api-key')):
            a=Advisor(provider=primary,key='main-token',sub_provider=secondary,sub_key='sub-token')
            with patch('urllib.request.build_opener') as opener:
                opener.return_value.open.return_value=Reply()
                a.sub_sender({})
                req=opener.return_value.open.call_args.args[0]
                self.assertEqual(req.host,host)
                self.assertIn('sub-token',req.get_header(header))
                self.assertIsNone(req.get_header(forbidden))
                self.assertNotIn('main-token',repr(req.headers))

    def test_separate_encrypted_keys_and_nonsecret_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=KeyStore(tmp,codec)
            store.save('openai','main-key');store.save('sub_openai','secondary-key')
            self.assertEqual(store.load('openai'),'main-key')
            self.assertEqual(store.load('sub_openai'),'secondary-key')
            store.delete('sub_openai');self.assertEqual(store.load('openai'),'main-key')
            save_settings(tmp,dict(ai_sub_provider='openai',ai_sub_model='test-model',sub_key='secondary-key'))
            self.assertEqual(load_settings(tmp)['ai_sub_provider'],'openai')
            self.assertNotIn('secondary-key',(Path(tmp)/'settings.json').read_text())
