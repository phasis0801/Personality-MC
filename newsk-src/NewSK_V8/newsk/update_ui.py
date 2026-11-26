"""Separate update window; no GitHub credentials in argv, settings or logs."""
from pathlib import Path
from queue import Queue,Empty
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import ttk,messagebox
from . import __version__
from .credentials import KeyStore
from .updater import REPOSITORY,UpdateError,InstallLock,latest,download,stage_archive,install,recover

ROOT=Path(__file__).resolve().parents[1]

class UpdateWindow:
    def __init__(self,root):
        self.root=root;self.busy=False;self.release=None;self.queue=Queue();self.store=KeyStore()
        root.title('NewSK 업데이트');root.geometry('650x370');root.resizable(False,False)
        frame=ttk.Frame(root,padding=20);frame.pack(fill='both',expand=True)
        ttk.Label(frame,text='NewSK 업데이트',font=('맑은 고딕',18,'bold')).pack(anchor='w')
        ttk.Label(frame,text=f'설치 버전 {__version__} · {REPOSITORY}').pack(anchor='w',pady=8)
        ttk.Label(frame,text='GitHub 읽기 전용 키 (Gemini/OpenAI 키와 다릅니다)').pack(anchor='w')
        self.key=tk.StringVar()
        try:self.key.set(self.store.load('github'))
        except Exception:pass
        self.entry=ttk.Entry(frame,textvariable=self.key,show='●');self.entry.pack(fill='x',pady=8)
        row=ttk.Frame(frame);row.pack(fill='x')
        self.save_btn=ttk.Button(row,text='키 저장 · 업데이트 확인',command=self.save_check);self.save_btn.pack(side='left')
        self.delete_btn=ttk.Button(row,text='저장 키 삭제',command=self.delete_key);self.delete_btn.pack(side='left',padx=6)
        ttk.Label(frame,text='키는 이 Windows 계정에 암호화 저장됩니다. 채팅에 보낼 필요 없습니다.').pack(anchor='w',pady=10)
        self.status=tk.StringVar(value='키를 저장하면 비공개 배포에 연결합니다.')
        ttk.Label(frame,textvariable=self.status,wraplength=600).pack(anchor='w',pady=8)
        bottom=ttk.Frame(frame);bottom.pack(side='bottom',fill='x')
        self.install_btn=ttk.Button(bottom,text='업데이트 설치',command=self.apply,state='disabled');self.install_btn.pack(side='left')
        self.open_btn=ttk.Button(bottom,text='매크로 열기',command=self.open_app);self.open_btn.pack(side='right')
        root.protocol('WM_DELETE_WINDOW',self.close);root.after(100,self.poll)
        if self.key.get():root.after(250,self.check)
    def set_busy(self,busy):
        self.busy=busy
        for w in (self.save_btn,self.delete_btn,self.open_btn,self.entry):w.configure(state='disabled' if busy else 'normal')
        self.install_btn.configure(state='normal' if not busy and self.release else 'disabled')
    def work(self,fn):
        self.set_busy(True)
        def run():
            try:self.queue.put(('ok',fn()))
            except UpdateError as e:self.queue.put(('error',str(e)))
            except Exception:self.queue.put(('error','업데이트 처리에 실패했습니다. 연결/파일 권한을 확인하고 다시 시도하세요.'))
        threading.Thread(target=run,daemon=True).start()
    def save_check(self):
        if self.busy:return
        try:
            if not self.key.get().strip():raise ValueError()
            self.store.save('github',self.key.get())
        except Exception:self.status.set('키를 암호화 저장하지 못했습니다. 키 입력과 Windows 계정을 확인하세요.');return
        self.check()
    def delete_key(self):
        if self.busy:return
        try:self.store.delete('github')
        except Exception:self.status.set('키 삭제 실패');return
        self.key.set('');self.release=None;self.set_busy(False);self.status.set('저장 키를 삭제했습니다.')
    def check(self):
        if self.busy:return
        token=self.key.get().strip();self.release=None;self.status.set('GitHub 배포 확인 중…')
        def fetch():
            # Repair interrupted installs before reporting available versions.
            with InstallLock(ROOT,exclusive=True):recover(ROOT)
            return ('checked',latest(token,__version__))
        self.work(fetch)
    def apply(self):
        if self.busy or not self.release:return
        token=self.key.get().strip();release=dict(self.release)
        self.status.set('다운로드 및 파일 검증 중…')
        def task():
            base=ROOT/'.updates';base.mkdir(exist_ok=True)
            temp=Path(tempfile.mkdtemp(prefix='stage-',dir=base))
            try:
                archive=temp/'release.zip';download(release,token,archive)
                stage=temp/'files';names=stage_archive(archive,stage,release['version'])
                with InstallLock(ROOT,exclusive=True):
                    recover(ROOT)
                    backup=install(ROOT,stage,names)
                return ('installed',str(backup))
            finally:shutil.rmtree(temp,ignore_errors=True)
        self.work(task)
    def poll(self):
        try:
            kind,value=self.queue.get_nowait();self.set_busy(False)
            if kind=='error':self.status.set(value)
            elif value[0]=='checked':
                self.release=value[1];self.set_busy(False)
                self.status.set('새 버전 '+self.release['version']+' 사용 가능. 설치 버튼을 누르세요.' if self.release else '연결 성공 · 설치된 버전보다 새로운 배포가 없습니다.')
            elif value[0]=='installed':
                self.status.set('설치 완료 · 매크로를 다시 엽니다.');self.release=None;self.open_app()
                return
        except Empty:pass
        self.root.after(100,self.poll)
    def open_app(self):
        if self.busy:return
        try:
            subprocess.Popen([sys.executable,str(ROOT/'bootstrap.py')],cwd=str(ROOT))
        except OSError:self.status.set('실행 실패. Run.bat으로 실행하세요.');return
        self.root.destroy()
    def close(self):
        if self.busy:
            messagebox.showinfo('업데이트','현재 처리가 끝난 뒤 닫아 주세요.');return
        self.root.destroy()

def main():
    root=tk.Tk();UpdateWindow(root);root.mainloop()
