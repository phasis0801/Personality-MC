import os
import json
from pathlib import Path
from queue import Queue, Empty, Full
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from .advisor import Advisor, PROVIDERS
from .credentials import KeyStore
from .engine import Engine
from .journal import Journal, debug_folder
from . import __version__
from .planner import Planner
from .storage import Checkpoint, DeviceLock, load_settings, save_settings
from .transport import Adb
from .types import MODES
from .vision import Detector
from .watchdog import Lease, RESUME
from .runtime_policy import speed_config, next_mode, report, return_to_home

ROOT = Path(__file__).resolve().parents[1]


class App:
    def __init__(self, root):
        self.root = root
        self.settings = load_settings(ROOT)
        self.stop = threading.Event()
        self.events = Queue(maxsize=1000)
        self.worker = None
        self.engine = None
        self.journal = None
        self.keyboard = None
        self.closed = False
        self.busy = False
        self.lease=Lease()
        self.chain_seen=set()
        root.title(f'NewSK Ver.{__version__} — 상태 확인 · 자동 복구')
        root.geometry(f'800x{min(900,root.winfo_screenheight()-70)}')
        root.minsize(760, min(720,root.winfo_screenheight()-70))
        family = '맑은 고딕' if os.name == 'nt' else 'Noto Sans CJK KR'
        root.option_add('*Font', (family, 10))
        style = ttk.Style()
        if 'clam' in style.theme_names():
            style.theme_use('clam')
        style.configure('.', font=(family, 10))
        style.configure('Title.TLabel', font=(family, 20, 'bold'))
        style.configure('Status.TLabel', font=(family, 11, 'bold'))
        wrap = ttk.Frame(root, padding=16)
        wrap.pack(fill='both', expand=True)
        ttk.Label(wrap, text=f'NewSK Ver.{__version__}', style='Title.TLabel').pack(anchor='w')
        ttk.Label(wrap, text='화면을 확인하고, 멈춘 단계에서 이어갑니다.').pack(anchor='w', pady=(3, 12))
        tabs = ttk.Notebook(wrap)
        tabs.pack(fill='x')
        task = ttk.Frame(tabs, padding=12)
        config = ttk.Frame(tabs, padding=12)
        tabs.add(task, text='작업')
        tabs.add(config, text='연결 · AI')
        runtime_tab=ttk.Frame(tabs,padding=12)
        tabs.add(runtime_tab,text='복구 · 속도 · 전환')
        self.mode = tk.StringVar(value=self.settings['mode'])
        self.radios = []
        for i, (key, title) in enumerate(MODES.items()):
            widget = ttk.Radiobutton(task, text=title, variable=self.mode, value=key)
            widget.grid(row=i // 2, column=i % 2, sticky='w', padx=(0, 22), pady=7)
            self.radios.append(widget)
        options = ttk.Frame(task)
        options.grid(row=6, column=0, columnspan=2, sticky='w', pady=(12, 0))
        self.gear = tk.IntVar(value=self.settings['gear_limit'])
        self.gem = tk.IntVar(value=self.settings['gem_limit'])
        ttk.Label(options, text='장비 판매').pack(side='left')
        self.gear_box = ttk.Combobox(options, textvariable=self.gear, values=(5, 6), width=3, state='readonly')
        self.gear_box.pack(side='left', padx=5)
        ttk.Label(options, text='성 이하    보석 판매').pack(side='left')
        self.gem_box = ttk.Combobox(options, textvariable=self.gem, values=(5, 6), width=3, state='readonly')
        self.gem_box.pack(side='left', padx=5)
        ttk.Label(options, text='성 이하').pack(side='left')
        self.summon_price = tk.StringVar(value=str(self.settings.get('summon_price',200)))
        ttk.Label(options,text='   소환 1회 루비').pack(side='left')
        self.summon_price_box=ttk.Entry(options,textvariable=self.summon_price,width=7)
        self.summon_price_box.pack(side='left',padx=4)
        ttk.Label(task, text='선택한 기능의 판매·강화·합성·등록은 항상 허용됩니다.').grid(row=8, column=0, columnspan=2, sticky='w', pady=(10, 0))
        ttk.Label(task, wraplength=610, text='판매 화면에서 시작하면 이미 선택된 같은 종류의 장비를 그대로 판매합니다.').grid(row=9, column=0, columnspan=2, sticky='w', pady=(5, 0))
        self.adb_path = tk.StringVar(value=self.settings['adb_path'])
        self.device = tk.StringVar(value=self.settings['device'])
        self.ai_enabled = tk.BooleanVar(value=self.settings['ai_enabled'])
        self.fast_summon = tk.BooleanVar(value=False)
        ttk.Label(task,text='버튼 대기: 소환·SKIP 0.05초 후 결과 확인 / 일반 0.5초 / 기타 서버 0.7초').grid(row=7,column=0,columnspan=2,sticky='w',pady=6)
        self.ai_recovery = tk.BooleanVar(value=self.settings['ai_recovery'])
        self.ai_retry = tk.BooleanVar(value=self.settings['ai_auto_retry_notice'])
        self.model = tk.StringVar(value=self.settings['ai_model'])
        self.provider = tk.StringVar(value=self.settings['ai_provider'])
        self.key_store = KeyStore()
        self.key_save_job = None
        self.key_dirty = set()
        self.switching_key = False
        self.provider_keys = {}
        for provider, env in (('gemini','GEMINI_API_KEY'), ('openai','OPENAI_API_KEY')):
            try:
                self.provider_keys[provider] = self.key_store.load(provider) or os.environ.get(env,'')
            except Exception:
                self.provider_keys[provider] = os.environ.get(env,'')
                self.post('log', provider + ' 저장 키를 읽지 못했습니다. 키를 다시 입력하면 갱신됩니다.')
        if not self.provider_keys.get(self.provider.get()):
            available = [p for p,k in self.provider_keys.items() if k]
            if len(available)==1:
                self.provider.set(available[0])
                self.model.set(PROVIDERS[available[0]])
        self.previous_provider = self.provider.get()
        self.key = tk.StringVar(value=self.provider_keys.get(self.previous_provider, ''))
        self.key.trace_add('write', self.key_edited)
        for provider in PROVIDERS:
            slot='sub_'+provider
            try:self.provider_keys[slot]=self.key_store.load(slot)
            except Exception:
                self.provider_keys[slot]=''
                self.post('log',slot+' 저장 키 읽기 실패 · 다시 입력하세요.')
        sub=self.settings.get('ai_sub_provider','')
        self.sub_provider=tk.StringVar(value=sub if sub in PROVIDERS else '')
        self.previous_sub=self.sub_provider.get()
        self.sub_model=tk.StringVar(value=self.settings.get('ai_sub_model','') or PROVIDERS.get(self.previous_sub,''))
        self.sub_key=tk.StringVar(value=self.provider_keys.get('sub_'+self.previous_sub,''))
        self.switching_sub=False
        self.sub_key.trace_add('write',self.sub_key_edited)
        self.ai_limit = tk.IntVar(value=self.settings['ai_max_per_hour'])
        config.columnconfigure(1, weight=1)
        ttk.Label(config, text='미뮤 ADB').grid(row=0, column=0, sticky='w', pady=4)
        ttk.Entry(config, textvariable=self.adb_path).grid(row=0, column=1, sticky='ew', padx=7)
        ttk.Button(config, text='찾기', command=self.browse_adb).grid(row=0, column=2)
        ttk.Label(config, text='미뮤 주소').grid(row=1, column=0, sticky='w', pady=4)
        ttk.Entry(config, textvariable=self.device).grid(row=1, column=1, sticky='ew', padx=7)
        ttk.Button(config, text='연결 확인', command=self.probe).grid(row=1, column=2)
        ttk.Label(config, text='빈칸이면 자동 검색 · 예: 127.0.0.1:21513').grid(row=2, column=1, columnspan=2, sticky='w')
        ttk.Separator(config).grid(row=3, column=0, columnspan=3, sticky='ew', pady=9)
        ttk.Checkbutton(config, text='막힘이 지속될 때 AI 화면 판단 사용', variable=self.ai_enabled).grid(row=4, column=0, columnspan=3, sticky='w')
        ttk.Label(config, text='메인 플랫폼').grid(row=5, column=0, sticky='w', pady=4)
        self.provider_box = ttk.Combobox(config, textvariable=self.provider, values=tuple(PROVIDERS), state='readonly', width=12)
        self.provider_box.grid(row=5, column=1, sticky='w', padx=7)
        self.provider_box.bind('<<ComboboxSelected>>', self.change_provider)
        ttk.Label(config, text='메인 API 키').grid(row=6, column=0, sticky='w', pady=4)
        key_row = ttk.Frame(config)
        key_row.grid(row=6, column=1, columnspan=2, sticky='ew', padx=7)
        ttk.Entry(key_row, textvariable=self.key, show='●').pack(side='left',fill='x',expand=True)
        ttk.Button(key_row,text='저장',command=self.save_current_key).pack(side='left',padx=(5,0))
        ttk.Button(key_row,text='삭제',command=self.delete_current_key).pack(side='left',padx=(5,0))
        ttk.Label(config, text='키 자동 암호화 저장 · 다음 실행 때 복원 · 설정/로그에는 키를 넣지 않습니다.').grid(row=7, column=0, columnspan=3, sticky='w')
        ttk.Label(config, text='메인 모델').grid(row=8, column=0, sticky='w', pady=4)
        ttk.Entry(config, textvariable=self.model).grid(row=8, column=1, sticky='ew', padx=7)
        ttk.Spinbox(config, from_=1, to=60, textvariable=self.ai_limit, width=5).grid(row=8, column=2)
        ttk.Label(config,wraplength=620,text='오른쪽 숫자: 메인·서브 합산 시간당 호출 한도 · 최소 60초 간격').grid(row=9,column=0,columnspan=3,sticky='w')
        ttk.Label(config,text='서브 플랫폼').grid(row=10,column=0,sticky='w',pady=3)
        self.sub_provider_box=ttk.Combobox(config,textvariable=self.sub_provider,values=('',*PROVIDERS),state='readonly',width=12)
        self.sub_provider_box.grid(row=10,column=1,sticky='w',padx=7)
        self.sub_provider_box.bind('<<ComboboxSelected>>',self.change_sub_provider)
        ttk.Label(config,text='빈칸: 사용 안 함').grid(row=10,column=2,sticky='w')
        ttk.Label(config,text='서브 API 키').grid(row=11,column=0,sticky='w',pady=3)
        sub_row=ttk.Frame(config);sub_row.grid(row=11,column=1,columnspan=2,sticky='ew',padx=7)
        self.sub_key_box=ttk.Entry(sub_row,textvariable=self.sub_key,show='●')
        self.sub_key_box.pack(side='left',fill='x',expand=True)
        self.sub_save=ttk.Button(sub_row,text='저장',command=self.save_sub_settings)
        self.sub_save.pack(side='left',padx=(5,0))
        self.sub_delete=ttk.Button(sub_row,text='삭제',command=self.delete_sub_key)
        self.sub_delete.pack(side='left',padx=(5,0))
        ttk.Label(config,text='서브 모델').grid(row=12,column=0,sticky='w',pady=3)
        self.sub_model_box=ttk.Entry(config,textvariable=self.sub_model)
        self.sub_model_box.grid(row=12,column=1,columnspan=2,sticky='ew',padx=7)
        ttk.Checkbutton(config,text='단일 재시도 버튼이 있는 연결 오류 알림은 AI 확인 후 재시도',variable=self.ai_retry).grid(row=13,column=0,columnspan=3,sticky='w')
        ttk.Checkbutton(config,text='AI가 복구 행동 선택·실행 (뒤로 / 홈 / 알림 닫기 / 단계 재판단)',variable=self.ai_recovery).grid(row=14,column=0,columnspan=3,sticky='w')
        ttk.Label(config,wraplength=690,text='게임 화면을 메인 API로 전송합니다. 메인 실패 시 설정한 서브에도 전송할 수 있습니다.').grid(row=15,column=0,columnspan=3,sticky='w')
        tests=ttk.Frame(config)
        tests.grid(row=16,column=0,columnspan=3,sticky='w',pady=5)
        self.api_main_test=ttk.Button(tests,text='메인 API 테스트',command=lambda:self.test_api(False))
        self.api_main_test.pack(side='left')
        self.api_sub_test=ttk.Button(tests,text='서브 API 테스트',command=lambda:self.test_api(True))
        self.api_sub_test.pack(side='left',padx=6)
        self.runtime_controls=[]
        self.watchdog_enabled=tk.BooleanVar(value=self.settings['watchdog_enabled'])
        self.freeze_seconds=tk.StringVar(value=str(self.settings['freeze_seconds']))
        self.memory_limit_mb=tk.StringVar(value=str(self.settings['memory_limit_mb']))
        self.memu_index=tk.StringVar(value=str(self.settings['memu_index']))
        self.ai_recent_context=tk.BooleanVar(value=self.settings['ai_recent_context'])
        runtime_tab.columnconfigure(1,weight=1)
        def entry(label,var,row,hint):
            ttk.Label(runtime_tab,text=label).grid(row=row,column=0,sticky='w',pady=3)
            widget=ttk.Entry(runtime_tab,textvariable=var,width=10)
            widget.grid(row=row,column=1,sticky='w',padx=5)
            self.runtime_controls.append(widget)
            ttk.Label(runtime_tab,text=hint,wraplength=350).grid(row=row,column=2,sticky='w')
        def check(label,var,row):
            widget=ttk.Checkbutton(runtime_tab,text=label,variable=var)
            widget.grid(row=row,column=0,columnspan=3,sticky='w',pady=3)
            self.runtime_controls.append(widget)
        check('독립 워치독: 실행 중 매크로 정지/종료 자동 복구 (최대 2회)',self.watchdog_enabled,0)
        entry('12번 게임 정체 시간(초)',self.freeze_seconds,1,'0=해제, 최소 60초 · 기본 180초')
        entry('12번 게임 PSS 한도(MB)',self.memory_limit_mb,2,'0=기록만 · 3회 초과 후 안전 시점 재실행')
        entry('미뮤 인스턴스 번호',self.memu_index,3,'-1=해제 · 멀티 미뮤 번호와 ADB 주소를 직접 확인')
        check('AI 진단에 최근 명령 및 게임 화면 최대 2장 추가',self.ai_recent_context,4)
        ttk.Separator(runtime_tab).grid(row=5,column=0,columnspan=3,sticky='ew',pady=5)
        self.speed_mode=tk.StringVar(value=self.mode.get())
        self.speed_general=tk.StringVar()
        self.speed_server=tk.StringVar()
        self.speed_drag=tk.StringVar()
        self.speed_adaptive=tk.BooleanVar()
        self.chain_next=tk.StringVar()
        ttk.Label(runtime_tab,text='설정 대상 기능').grid(row=6,column=0,sticky='w')
        self.speed_mode_box=ttk.Combobox(runtime_tab,textvariable=self.speed_mode,values=tuple(MODES),state='readonly',width=18)
        self.speed_mode_box.grid(row=6,column=1,sticky='w')
        self.speed_mode_box.bind('<<ComboboxSelected>>',lambda _:self.load_mode_options())
        entry('일반 입력(초)',self.speed_general,7,'0.05~5초')
        entry('서버 입력(초)',self.speed_server,8,'0.05~10초')
        entry('드래그(ms)',self.speed_drag,9,'100~1000ms')
        check('명확한 화면 전환은 0.05초부터 검사 (적응형)',self.speed_adaptive,10)
        ttk.Label(runtime_tab,text='완료/확인된 공간 부족 후').grid(row=11,column=0,sticky='w')
        self.chain_box=ttk.Combobox(runtime_tab,textvariable=self.chain_next,values=('',*MODES),state='readonly',width=18)
        self.chain_box.grid(row=11,column=1,sticky='w')
        ttk.Label(runtime_tab,text='빈칸: 종료 · 2/8번은 직접 화면 진입 필요',wraplength=300).grid(row=11,column=2,sticky='w')
        self.mode_options_save=ttk.Button(runtime_tab,text='기능별 설정 저장',command=self.save_mode_options)
        self.mode_options_save.grid(row=12,column=0,columnspan=2,sticky='w',pady=4)
        self.runtime_controls.append(self.mode_options_save)
        self.load_mode_options()
        self.login_id=tk.StringVar()
        self.login_password=tk.StringVar()
        try:
            login=json.loads(self.key_store.load('game_login') or '{}')
            self.login_id.set(login.get('id',''));self.login_password.set(login.get('password',''))
        except Exception:self.post('log','게임 로그인 정보 읽기 실패')
        ttk.Separator(runtime_tab).grid(row=13,column=0,columnspan=3,sticky='ew',pady=5)
        ttk.Label(runtime_tab,text='게임 로그인 정보 (암호화 저장만 · 화면 미확인)').grid(row=14,column=0,columnspan=3,sticky='w')
        entry('아이디',self.login_id,15,'자동 입력은 아직 미지원')
        ttk.Label(runtime_tab,text='비밀번호').grid(row=16,column=0,sticky='w')
        pw=ttk.Entry(runtime_tab,textvariable=self.login_password,show='●')
        pw.grid(row=16,column=1,sticky='w')
        self.runtime_controls.append(pw)
        save_login=ttk.Button(runtime_tab,text='저장/빈칸으로 삭제',command=self.save_login)
        save_login.grid(row=16,column=2,sticky='w')
        self.runtime_controls.append(save_login)
        controls = ttk.Frame(wrap)
        controls.pack(fill='x', pady=12)
        self.start_button = ttk.Button(controls, text='시작 / 재개 F6', command=self.start)
        self.start_button.pack(side='left', fill='x', expand=True, padx=(0, 5))
        ttk.Button(controls, text='정지 F7', command=self.stop_work).pack(side='left', fill='x', expand=True, padx=5)
        self.reset_button = ttk.Button(controls, text='진행 초기화', command=self.reset_progress)
        self.reset_button.pack(side='left', padx=(5, 0))
        self.status = ttk.Label(wrap, text='준비 · 미뮤 게임 화면을 켜고 기능을 선택하세요.', style='Status.TLabel', wraplength=660)
        self.status.pack(anchor='w', fill='x', pady=(0, 8))
        self.detail = ttk.Label(wrap, text='키 없이도 12개 기능 사용 가능', wraplength=660)
        self.detail.pack(anchor='w')
        self.summon_detail=ttk.Label(wrap,text='소환 통계 · 실행 시 집계',wraplength=700)
        self.summon_detail.pack(anchor='w',fill='x',pady=(3,0))
        logs = ttk.Frame(wrap)
        logs.pack(fill='both', expand=True, pady=8)
        self.logbox = tk.Text(logs, height=12, wrap='word', font=(family, 9), state='disabled')
        scroll = ttk.Scrollbar(logs, command=self.logbox.yview)
        self.logbox.configure(yscrollcommand=scroll.set)
        self.logbox.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        footer = ttk.Frame(wrap)
        footer.pack(before=logs, side='bottom', fill='x')
        ttk.Button(footer, text='현재 진단 ZIP 저장', command=self.export_debug).pack(side='left')
        ttk.Button(footer, text='진단 폴더 열기', command=self.open_debug).pack(side='left', padx=6)
        self.update_button = ttk.Button(footer, text='업데이트 · GitHub 키', command=self.open_updater)
        self.update_button.pack(side='left',padx=6)
        ttk.Label(footer, text='F12 종료').pack(side='right')
        root.protocol('WM_DELETE_WINDOW', self.quit)
        root.bind('<F6>', lambda _: self.start())
        root.bind('<F7>', lambda _: self.stop_work())
        root.bind('<F12>', lambda _: self.quit())
        try:
            import keyboard
            keyboard.add_hotkey('f6', lambda: self.post('start', None))
            keyboard.add_hotkey('f7', self.stop_work)
            keyboard.add_hotkey('f12', lambda: self.post('quit', None))
            self.keyboard = keyboard
        except Exception:
            self.post('log', '전역 단축키를 사용할 수 없어 프로그램 창의 단축키/버튼으로 조작합니다.')
        self.post('log', '기존 V7 매크로는 종료하고 실행하세요. Ver.8끼리는 같은 기기 중복 실행을 막습니다.')
        root.after(100, self.tick)
        root.after(1500, self.check_update)
        if os.environ.get(RESUME)=='1':
            self.post('log','독립 워치독 복구 · 기존 작업 자동 재개')
            root.after(1200,self.start)

    def check_update(self):
        def check():
            try:
                from .updater import latest
                from . import __version__
                key = self.key_store.load('github')
                if not key:return
                release = latest(key,__version__)
                if release:self.post('update_available',release['version'])
            except Exception:
                self.post('log','자동 업데이트 확인 실패 · 매크로는 계속 사용할 수 있습니다. 업데이트 창에서 연결을 확인하세요.')
        threading.Thread(target=check,daemon=True).start()

    def open_updater(self):
        if self.busy or (self.worker and self.worker.is_alive()):
            messagebox.showinfo('업데이트','F7로 매크로를 정지한 뒤 업데이트를 열어 주세요.')
            return
        try:
            import subprocess,sys
            self.options()
            subprocess.Popen([sys.executable,str(ROOT/'Update.py')],cwd=str(ROOT))
        except Exception:
            self.post('log','업데이트 창을 열지 못했습니다. 매크로 종료 후 Update.bat을 실행하세요.')
            return
        self.quit()

    def post(self, kind, data):
        try:
            self.events.put_nowait((kind, data))
        except Full:
            try:
                self.events.get_nowait()
            except Empty:
                pass
            try:
                self.events.put_nowait((kind, data))
            except Full:
                pass

    def stop_work(self):
        self.stop.set()
        try:self.lease.disarm()
        except OSError:pass

    def load_mode_options(self):
        mode=self.speed_mode.get()
        values=speed_config(self.settings.get('mode_speeds'),mode)
        self.speed_general.set(str(values['general']))
        self.speed_server.set(str(values['server']))
        self.speed_drag.set(str(values['drag']))
        self.speed_adaptive.set(values['adaptive'])
        self.chain_next.set(next_mode(self.settings,mode))

    def save_mode_options(self):
        try:
            mode=self.speed_mode.get()
            speed=speed_config({mode:dict(general=self.speed_general.get(),server=self.speed_server.get(),
                                         drag=self.speed_drag.get(),adaptive=self.speed_adaptive.get())},mode)
            speeds=dict(self.settings.get('mode_speeds',{}));speeds[mode]=speed
            nxt=self.chain_next.get()
            if nxt in ('soul','sweep') or nxt==mode:
                raise ValueError('같은 기능 또는 2/8번은 자동 전환 대상이 될 수 없습니다.')
            chain=dict(self.settings.get('next_modes',{}));chain[mode]=nxt
            self.settings.update(mode_speeds=speeds,next_modes=chain)
            save_settings(ROOT,self.settings)
            self.post('log',MODES[mode]+' 속도/전환 설정 저장')
        except Exception as exc:self.post('status',str(exc))

    def save_login(self):
        try:
            user=self.login_id.get().strip();pw=self.login_password.get()
            if not user and not pw:self.key_store.delete('game_login')
            elif not user or not pw:raise ValueError('아이디와 비밀번호를 모두 입력하세요.')
            else:self.key_store.save('game_login',json.dumps({'id':user,'password':pw},ensure_ascii=False))
            self.post('log','게임 로그인 정보 암호화 저장/삭제 완료 · 자동 입력은 화면 검증 후 지원')
        except Exception:self.post('status','로그인 정보 저장 실패 · 두 입력란과 Windows 저장 환경 확인')

    def test_api(self,sub):
        if self.busy:return
        provider=(self.sub_provider if sub else self.provider).get()
        key=(self.sub_key if sub else self.key).get().strip()
        model=(self.sub_model if sub else self.model).get().strip()
        if provider not in PROVIDERS or not key:
            self.post('status','API 플랫폼/키를 입력하세요.');return
        self.busy=True
        label='서브' if sub else '메인'
        def work():
            try:
                advisor=Advisor(key=key,model=model,provider=provider)
                advisor.test_connection()
                self.post('status',label+' API 연결 및 이미지/JSON 응답 정상')
            except Exception as err:
                code=getattr(err,'code',None)
                self.post('status',label+' API 테스트 실패: '+('HTTP '+str(code) if code else type(err).__name__))
            finally:self.post('idle',None)
        self.worker=threading.Thread(target=work,daemon=True);self.worker.start()

    def options(self):
        self.flush_keys()
        values = dict(self.settings, mode=self.mode.get(), adb_path=self.adb_path.get().strip('" '),
                      device=self.device.get().strip(), gear_limit=self.gear.get(), gem_limit=self.gem.get(),
                      ai_enabled=self.ai_enabled.get(), ai_auto_retry_notice=self.ai_retry.get(),
                      ai_recovery=self.ai_recovery.get(), fast_summon=self.fast_summon.get(),
                      ai_provider=self.provider.get(), ai_model=self.model.get().strip(), ai_max_per_hour=self.ai_limit.get(),
                      ai_sub_provider=self.sub_provider.get(),ai_sub_model=self.sub_model.get().strip())
        try:
            values['summon_price']=int(self.summon_price.get())
        except ValueError:
            raise ValueError('소환 1회 루비는 0 이상의 정수로 입력하세요.')
        if not 0<=values['summon_price']<=1000000000:
            raise ValueError('소환 1회 루비는 0~10억 사이로 입력하세요.')
        if values['gear_limit'] not in (5, 6) or values['gem_limit'] not in (5, 6):
            raise ValueError('판매 등급을 5 또는 6으로 선택하세요.')
        if not 1 <= values['ai_max_per_hour'] <= 60:
            raise ValueError('AI 호출 한도는 1~60 사이여야 합니다.')
        values.update(watchdog_enabled=self.watchdog_enabled.get(),freeze_seconds=int(self.freeze_seconds.get()),
                      memory_limit_mb=int(self.memory_limit_mb.get()),memu_index=int(self.memu_index.get()),
                      ai_recent_context=self.ai_recent_context.get())
        if values['freeze_seconds']!=0 and not 60<=values['freeze_seconds']<=3600:
            raise ValueError('정체 시간은 0 또는 60~3600초')
        if not 0<=values['memory_limit_mb']<=32768 or not -1<=values['memu_index']<=999:
            raise ValueError('메모리 한도 또는 미뮤 인스턴스 번호 범위 확인')
        if values['memu_index']>=0 and not values['device']:
            raise ValueError('미뮤 자동 시작 사용 시 ADB 주소를 직접 지정하세요.')
        save_settings(ROOT, values)
        self.settings = values
        return values

    def sub_key_edited(self,*_):
        if self.switching_sub or not self.previous_sub:return
        slot='sub_'+self.previous_sub
        self.provider_keys[slot]=self.sub_key.get().strip()
        self.key_dirty.add(slot)
        if self.key_save_job is not None:self.root.after_cancel(self.key_save_job)
        self.key_save_job=self.root.after(800,self.flush_keys)

    def save_sub_settings(self):
        self.flush_keys()
        self.settings.update(ai_sub_provider=self.sub_provider.get(),ai_sub_model=self.sub_model.get().strip())
        try:save_settings(ROOT,self.settings)
        except OSError:self.post('log','서브 플랫폼 설정 저장 실패')

    def delete_sub_key(self):
        self.sub_key.set('')
        self.flush_keys()

    def change_sub_provider(self,_=None):
        self.flush_keys()
        selected=self.sub_provider.get()
        self.switching_sub=True
        try:
            self.previous_sub=selected
            self.sub_key.set(self.provider_keys.get('sub_'+selected,''))
        finally:self.switching_sub=False
        self.sub_model.set(PROVIDERS.get(selected,''))
        self.save_sub_settings()

    def key_edited(self, *_):
        if self.switching_key:return
        self.provider_keys[self.previous_provider] = self.key.get().strip()
        self.key_dirty.add(self.previous_provider)
        if self.key_save_job is not None:self.root.after_cancel(self.key_save_job)
        self.key_save_job = self.root.after(800,self.flush_keys)

    def flush_keys(self):
        if self.key_save_job is not None:
            self.root.after_cancel(self.key_save_job)
            self.key_save_job = None
        ok = True
        for provider in tuple(self.key_dirty):
            try:
                self.key_store.save(provider,self.provider_keys.get(provider,''))
                self.key_dirty.discard(provider)
                self.post('log',provider + (' API 키 저장 완료' if self.provider_keys.get(provider) else ' 저장 키 삭제 완료'))
            except Exception:
                ok = False
                self.post('log',provider + ' 키 저장 실패. 이번 실행에서는 사용할 수 있습니다. 저장 버튼으로 재시도하세요.')
        return ok

    def save_current_key(self):
        self.provider_keys[self.previous_provider] = self.key.get().strip()
        self.key_dirty.add(self.previous_provider)
        self.flush_keys()

    def delete_current_key(self):
        self.key.set('')
        self.flush_keys()

    def change_provider(self, _=None):
        self.flush_keys()
        selected = self.provider.get()
        self.switching_key = True
        try:
            self.previous_provider = selected
            self.key.set(self.provider_keys.get(selected, ''))
        finally:
            self.switching_key = False
        self.model.set(PROVIDERS[selected])
        self.settings.update(ai_provider=selected, ai_model=self.model.get())
        try:
            save_settings(ROOT,self.settings)
        except OSError:
            self.post('log','제공자 설정 저장 실패. 저장된 API 키는 유지됩니다.')

    def browse_adb(self):
        if not self.busy:
            path = filedialog.askopenfilename(title='미뮤 adb.exe 선택', filetypes=[('ADB', '*.exe'), ('All files', '*')])
            if path:
                self.adb_path.set(path)

    def probe(self):
        if self.busy:
            return
        try:
            cfg = self.options()
        except Exception as e:
            self.post('log', str(e))
            return
        self.busy = True
        self.stop.clear()

        def work():
            try:
                adb = Adb(self.stop, lambda text: self.post('log', text), cfg['adb_path'], cfg['device'])
                serial = adb.connect()
                obs = Detector().observe(adb.capture(), cfg['mode'])
                self.post('connected', (adb.path, serial))
                self.post('status', '연결 성공 · 화면: ' + obs.state)
                self.post('log', '화면 검사만 완료했습니다. 게임 터치는 전송하지 않았습니다.')
            except Exception as e:
                self.post('status', '연결 확인: ' + str(e))
            finally:
                self.post('idle', None)
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def start(self,chain=False):
        if self.busy:
            return
        try:
            cfg = self.options()
        except Exception as e:
            self.post('status', str(e))
            return
        key = self.key.get().strip()
        sub_key=self.sub_key.get().strip() if cfg['ai_sub_provider'] else ''
        secrets=(key,sub_key,*self.provider_keys.values())
        if not chain:self.chain_seen=set()
        self.chain_seen.add(cfg['mode'])
        self.busy = True
        self.stop.clear()
        self.engine = None
        try:self.lease.arm(cfg['watchdog_enabled'])
        except OSError:
            self.post('log','워치독 기록 실패 · 일반 실행')

        def work():
            journal = None
            try:
                journal = Journal(ROOT, cfg['mode'], lambda text: self.post('log', text), secrets)
                self.journal = journal
                adb = Adb(self.stop, lambda text: journal.event('connection', text), cfg['adb_path'], cfg['device'])
                try:serial = adb.connect()
                except Exception:
                    if self.stop.is_set() or cfg['memu_index']<0 or not adb.recover_memu(cfg['memu_index']):raise
                    journal.event('recovery','미뮤 종료 상태 확인 · 지정 인스턴스 시작')
                    deadline=time.monotonic()+120
                    while True:
                        self.lease.beat()
                        if self.stop.wait(3):raise InterruptedError('사용자 정지')
                        try:serial=adb.connect();break
                        except Exception:
                            if time.monotonic()>=deadline:raise
                self.post('connected', (adb.path, serial))
                with DeviceLock(serial):
                    planner = Planner(cfg['mode'], cfg['gear_limit'], cfg['gem_limit'], fast=cfg['fast_summon'])
                    checkpoint = Checkpoint(ROOT, serial, cfg['mode'])
                    advisor = Advisor(key, cfg['ai_model'], cfg['ai_enabled'], cfg['ai_max_per_hour'],
                                      cfg['ai_auto_retry_notice'], lambda text: journal.event('ai', text),
                                      provider=cfg['ai_provider'], recovery=cfg['ai_recovery'],
                                      sub_provider=cfg['ai_sub_provider'],sub_model=cfg['ai_sub_model'],sub_key=sub_key)
                    engine = Engine(planner, adb, Detector(), checkpoint, journal, self.stop,
                                    lambda text: self.post('status', text), advisor,
                                    summon_price=cfg['summon_price'],runtime=cfg,heartbeat=self.lease.beat)
                    engine.restore()
                    self.engine = engine
                    journal.event('ai', f'AI 화면 판단 {"ON" if cfg["ai_enabled"] else "OFF"} · 자동 복구 {"ON" if cfg["ai_recovery"] else "OFF"} · API 키 {"설정됨" if key else "없음"}')
                    journal.event('ai','서브 API: '+(cfg['ai_sub_provider'] or '사용 안 함')+(' · 전환 가능' if advisor.sub_ready else ' · 비활성/키 없음/동일 설정'))
                    if cfg['ai_enabled'] and not key and not advisor.sub_ready:
                        journal.event('ai', 'API 키가 없어 로컬 복구만 사용합니다.')
                    engine.run()
                    try:
                        path,data=report(engine,ROOT)
                        journal.event('report',f"작업 보고서: {path} · 가동 {data['seconds']:.0f}초 · 소환 {data['summons']}회 · 오류 {data['errors']}회")
                    except OSError:journal.event('report','작업 보고서 저장 실패')
                    nxt=next_mode(cfg,engine.planner.mode)
                    if (nxt and nxt not in self.chain_seen and nxt not in ('soul','sweep') and
                        engine.finished and engine.transition_reason and not self.stop.is_set() and engine.pending is None):
                        if return_to_home(engine):
                            self.post('chain',nxt)
                        else:journal.event('recovery','자동 전환 보류 · 메인 화면 또는 결과 확인 필요')
            except InterruptedError:
                self.post('status', '정지')
            except Exception as e:
                self.post('status', '시작 확인 필요: ' + str(e))
            finally:
                try:self.lease.disarm()
                except OSError:pass
                if journal:
                    journal.close()
                self.post('idle', None)
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def reset_progress(self):
        if self.busy:
            return
        serial = self.device.get().strip()
        if not serial:
            self.post('log', '먼저 연결 확인으로 초기화할 미뮤 주소를 확인하세요.')
            return
        path = Checkpoint(ROOT, serial, self.mode.get()).path
        if path.exists():
            backup = path.with_suffix('.paused_' + time.strftime('%Y%m%d_%H%M%S') + '.json')
            path.replace(backup)
            for old in sorted(path.parent.glob(path.stem + '.paused_*.json'))[:-5]:
                old.unlink(missing_ok=True)
        self.post('log', '이전 진행 상태를 보관하고 초기화했습니다. 현재 게임 화면을 기준으로 새 작업을 시작합니다.')

    def export_debug(self):
        engine = self.engine
        if engine is None or engine.last_obs is None:
            self.post('log', '실행 후 화면 자료가 있어야 진단 ZIP을 만들 수 있습니다.')
            return
        # Only the worker writes the journal while running.
        if self.busy:
            self.post('log', '정지 F7 후 저장하세요. 복구가 막힌 경우에는 진단 ZIP이 자동 저장됩니다.')
            return
        try:
            journal = Journal(ROOT, engine.planner.mode, lambda text: self.post('log', text),
                              (self.key.get(),self.sub_key.get(),*self.provider_keys.values()))
            try:
                journal.events.extend(engine.journal.events)
                journal.actions.extend(engine.journal.actions)
                journal.frames.extend(engine.journal.frames)
                path = journal.snapshot('사용자 요청', engine.last_obs, engine.planner.ctx, engine.pending, manual=True)
                if path is not None:
                    self.post('log', '수동 진단 저장 확인: ' + str(path))
            finally:
                journal.close()
        except Exception as e:
            self.post('log', '진단 저장 실패: ' + str(e))

    def open_debug(self):
        path = debug_folder(ROOT)
        try:
            path.mkdir(parents=True, exist_ok=True)
            self.post('log', '실제 진단 폴더: ' + str(path))
            if os.name == 'nt':
                os.startfile(str(path))
        except OSError as exc:
            self.post('log', '진단 폴더 열기 실패: ' + str(path) + ' · ' + str(exc))

    def tick(self):
        if self.closed:
            return
        messages = []
        for _ in range(200):
            try:
                kind, value = self.events.get_nowait()
            except Empty:
                break
            if kind == 'log':
                messages.append(value)
            elif kind == 'update_available':
                self.update_button.configure(text='새 버전 '+value+' · 업데이트')
                messages.append('새 버전 '+value+' 사용 가능 · 작업 정지 후 업데이트 버튼을 누르세요.')
            elif kind == 'status':
                self.status.configure(text=value)
            elif kind == 'connected':
                self.adb_path.set(value[0])
                self.device.set(value[1])
                self.settings.update(adb_path=value[0], device=value[1])
                save_settings(ROOT, self.settings)
            elif kind == 'chain':
                self.chain_pending=value
            elif kind == 'idle':
                self.busy = False
                nxt=getattr(self,'chain_pending','')
                self.chain_pending=''
                if nxt and not self.stop.is_set():
                    self.mode.set(nxt)
                    self.root.after(200,lambda:self.start(chain=True) if not self.stop.is_set() else None)
            elif kind == 'start':
                self.start()
            elif kind == 'quit':
                self.quit()
                return
        state = 'disabled' if self.busy else 'normal'
        self.start_button.configure(state=state)
        self.reset_button.configure(state=state)
        for radio in self.radios:
            radio.configure(state=state)
        for box in (self.gear_box, self.gem_box, self.provider_box,self.sub_provider_box):
            box.configure(state='disabled' if self.busy else 'readonly')
        sub_state='disabled' if self.busy or not self.sub_provider.get() else 'normal'
        for widget in (self.sub_key_box,self.sub_model_box,self.sub_save,self.sub_delete):
            widget.configure(state=sub_state)
        self.summon_price_box.configure(state=state)
        for widget in self.runtime_controls+[self.api_main_test,self.api_sub_test]:
            widget.configure(state=state)
        for widget in (self.speed_mode_box,self.chain_box):
            widget.configure(state='disabled' if self.busy else 'readonly')
        if self.engine and self.engine.planner.mode in ('hero','soul','exclusive','accessory','gear','gem','soul_auto'):
            stats=self.engine.summon_stats.snapshot()
            rate='측정 중' if stats['rate'] is None else f"{stats['rate']:.1f}회/분"
            hourly='측정 중' if stats['hourly'] is None else f"{stats['hourly']:,} 루비/시간"
            suffix=(f" · 복구 전 미확인 {self.engine.planner.ctx.get('soul_unverified',0)}회"
                    if self.engine.planner.mode=='soul_auto' else '')
            self.summon_detail.configure(text=f"소환 {stats['total']:,}회 · {rate} · 예상 {hourly} · 누적 추정 {stats['spent']:,} 루비"+suffix)
        else:
            self.summon_detail.configure(text='소환 통계 · 소환 작업 실행 시 집계')
        if self.engine:
            c = self.engine.planner.ctx
            self.detail.configure(text=f"기기 {self.device.get()} · 입력 {c.get('inputs', 0)} · 등록 {c.get('registered', 0)} · 소탕 {c.get('sweeps', 0)} · 복구 {self.engine.recoveries} · 미확인 보석 {sum(len(v) for v in c.get('gem_unverified',{}).values())} / 소탕 {c.get('sweeps_unverified', 0)}")
        if messages:
            self.logbox.configure(state='normal')
            self.logbox.insert('end', '\n'.join(messages) + '\n')
            lines = int(self.logbox.index('end-1c').split('.')[0])
            if lines > 1500:
                self.logbox.delete('1.0', f'{lines-1200}.0')
            self.logbox.see('end')
            self.logbox.configure(state='disabled')
        self.root.after(100, self.tick)

    def quit(self):
        self.save_sub_settings()
        self.closed = True
        self.stop_work()
        if self.keyboard:
            try:
                self.keyboard.unhook_all_hotkeys()
            except Exception:
                pass
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()
