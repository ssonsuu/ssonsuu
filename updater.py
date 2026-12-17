"""Independent Windows update worker, executed from a temporary copied EXE."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import traceback
import threading
import queue
from tkinter import ttk
from datetime import datetime
import tkinter as tk
from tkinter import messagebox

from update_core import (APP, VERSION, extract_release, install_release, sha256_file,
                         version_tuple, InstallLock, clean_environment, read_json, RollbackError)

def replace_retry(src,dst):
    limit=time.monotonic()+20
    while True:
        try:
            os.replace(src,dst)
            return
        except PermissionError:
            if time.monotonic()>=limit: raise
            time.sleep(.25)

def run_update(install, archive, checksum, version, current):
    install=Path(install).resolve()
    archive=Path(archive).resolve()
    if version_tuple(version)<=version_tuple(current):
        raise ValueError('禁止降級或重複更新')
    if not (install/APP).is_file():
        raise ValueError('找不到主程式')
    if sha256_file(archive)!=checksum:
        raise ValueError('下載檔驗證失敗')
    lock=InstallLock(install)
    deadline=time.monotonic()+45
    while True:
        try:
            lock.acquire(); break
        except OSError:
            if time.monotonic()>=deadline:
                raise RuntimeError('主程式仍在執行，請關閉後重試')
            time.sleep(.25)
    try:
        marker=read_json(install/'version.json')
        if marker != {'version':current}:
            raise ValueError('安裝版本已變動，請重新檢查更新')
        with tempfile.TemporaryDirectory(prefix='.update-stage-',dir=install) as temp:
            stage=Path(temp)/'payload'
            extract_release(archive,stage,version)
            backup=install/'_update_backups'/(datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+str(os.getpid()))
            def probe():
                result=subprocess.run([str(install/APP),'--update-probe',version],cwd=install,
                                      env=clean_environment(),timeout=90,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                if result.returncode:
                    raise RuntimeError('新版啟動自我檢查失敗')
            install_release(stage,install,backup,probe,replace_retry)
        return backup
    finally:
        lock.close()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--install',required=True)
    parser.add_argument('--archive',required=True)
    parser.add_argument('--sha256',required=True)
    parser.add_argument('--version',required=True)
    parser.add_argument('--current',required=True)
    args=parser.parse_args()
    install=Path(args.install).resolve()
    root=tk.Tk()
    root.title('MathGenerator 更新器')
    root.resizable(False,False)
    ttk.Label(root,text=f'正在更新至 {args.version}，請勿關閉程式。',padding=18).pack()
    bar=ttk.Progressbar(root,mode='indeterminate',length=320)
    bar.pack(padx=20,pady=(0,20)); bar.start(12)
    root.protocol('WM_DELETE_WINDOW',lambda:None)
    events=queue.Queue()
    def worker():
        try:
            events.put((run_update(install,args.archive,args.sha256,args.version,args.current),None))
        except Exception as exc:
            try:
                with (install/'update-error.log').open('a',encoding='utf-8') as f:
                    f.write(datetime.now().isoformat()+'\n'+traceback.format_exc()+'\n')
            except OSError:
                pass
            events.put((None,exc))
    result=[False]
    def poll():
        try: backup,error=events.get_nowait()
        except queue.Empty:
            root.after(100,poll); return
        bar.stop()
        result[0]=error is None
        if error is None:
            messagebox.showinfo('更新完成',f'已升級至 {args.version}。\n原版本備份：\n{backup}',parent=root)
        else:
            messagebox.showerror('更新失敗',str(error),parent=root)
        try: Path(args.archive).unlink(missing_ok=True)
        except OSError: pass
        # Never restart a partially restored installation.
        if not isinstance(error,RollbackError):
            try:
                if result[0] or read_json(install/'version.json')=={'version':args.current}:
                    subprocess.Popen([str(install/APP)],cwd=install,env=clean_environment())
            except (OSError,ValueError):
                pass
        root.destroy()
    threading.Thread(target=worker,daemon=True).start()
    root.after(100,poll)
    root.mainloop()
    success=result[0]
    return 0 if success else 1

if __name__=='__main__':
    sys.exit(main())
