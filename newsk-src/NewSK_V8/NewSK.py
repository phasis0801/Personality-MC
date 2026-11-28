from pathlib import Path
import os
from newsk.watchdog import ENV, supervise
from newsk.updater import InstallLock,UpdateError

def main():
    root=Path(__file__).resolve().parent
    if not os.environ.get(ENV):
        return supervise(root)
    try:
        with InstallLock(root):
            if (root/'.updates/transaction.json').exists():
                raise UpdateError('완료되지 않은 업데이트가 있습니다. Update.bat을 실행하여 복구하세요.')
            from newsk.app import main as run
            run()
    except UpdateError as error:
        import tkinter as tk
        from tkinter import messagebox
        window=tk.Tk();window.withdraw();messagebox.showerror('NewSK 업데이트',str(error));window.destroy()

if __name__ == '__main__':
    raise SystemExit(main())
