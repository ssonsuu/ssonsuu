"""Tk integration; background network operations never call Tk."""
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import ttk, messagebox
import webbrowser

from app_version import VERSION, DEFAULT_REPOSITORY
from update_core import (repository, read_json, write_json, check_latest, download_release,
                         clean_environment, UPDATER, APP)

def attach_updates(root, base, data_dir, before_exit):
    base=Path(base); data_dir=Path(data_dir)
    config_path=data_dir/'update_settings.json'
    try:
        raw=read_json(config_path,{})
        config={'repository':repository(raw.get('repository',DEFAULT_REPOSITORY)),
                'auto_check':bool(raw.get('auto_check',True))}
    except (ValueError, OSError, AttributeError, TypeError):
        config={'repository':DEFAULT_REPOSITORY,'auto_check':True}
    frozen=bool(getattr(sys,'frozen',False) and os.name=='nt')
    events=queue.Queue()
    busy=False
    last_release=None
    dialog=None
    progress_var=tk.StringVar(value='')
    def save_config(repo, auto):
        config.update(repository=repository(repo),auto_check=bool(auto))
        write_json(config_path,config)
    def worker(job, fn):
        nonlocal busy
        if busy: return
        busy=True
        def go():
            try: events.put((job,fn(),None))
            except Exception as e: events.put((job,None,str(e)))
        threading.Thread(target=go,daemon=True).start()
    def check(auto=False):
        nonlocal last_release
        if busy: return
        last_release=None
        progress_var.set('正在檢查更新…')
        repo=config['repository']
        worker('auto' if auto else 'check',lambda:check_latest(repo))
    def download(release):
        if busy: return
        if not frozen:
            if messagebox.askyesno('原始碼模式','請在 GitHub 下載新版或使用 git pull。開啟 Release？',parent=root):
                webbrowser.open(release.page)
            return
        if not (base/UPDATER).is_file():
            messagebox.showerror('缺少更新器','請先下載含 Updater.exe 的完整發行包。',parent=root); return
        if not messagebox.askyesno('確認更新',f'下載並安裝 {release.version}？\n更新完成後會重新啟動。請先輸出或儲存目前題目。',parent=root):
            return
        progress_var.set('正在下載…')
        def task():
            folder=Path(tempfile.mkdtemp(prefix='MathGenerator-update-'))
            try:
                archive=folder/'release.zip'
                digest=download_release(release,archive,lambda n,t:events.put(('progress',f'正在下載 {n*100//t}%',None)))
                updater=folder/UPDATER
                shutil.copy2(base/UPDATER,updater)
                return folder,archive,updater,digest,release.version
            except BaseException:
                shutil.rmtree(folder,ignore_errors=True); raise
        worker('download',task)
    def show_release(release):
        nonlocal last_release
        last_release=release
        progress_var.set('有新版 '+release.version)
        text=release.notes or '此版本未提供更新紀錄。'
        if messagebox.askyesno('發現新版',f'目前：{VERSION}\n最新：{release.version}\n\n{text[:1800]}\n\n'+('是否下載更新？' if frozen else '是否查看新版？'),parent=root):
            download(release)
    def poll():
        nonlocal busy
        while True:
            try: job,result,error=events.get_nowait()
            except queue.Empty: break
            if job=='progress':
                progress_var.set(result); continue
            busy=False
            if error:
                progress_var.set('更新操作失敗：'+error)
                if job!='auto': messagebox.showerror('更新失敗',error,parent=root)
            elif job in ('auto','check'):
                if result: show_release(result)
                else:
                    progress_var.set('已是最新版本')
                    if job=='check': messagebox.showinfo('檢查更新',f'目前版本 {VERSION} 已是最新正式版。',parent=root)
            elif job=='download':
                folder,archive,updater,digest,version=result
                if not before_exit():
                    shutil.rmtree(folder,ignore_errors=True)
                    progress_var.set('已取消更新'); continue
                try:
                    subprocess.Popen([str(updater),'--install',str(base),'--archive',str(archive),
                        '--sha256',digest,'--version',version,'--current',VERSION],cwd=folder,env=clean_environment())
                except OSError as e:
                    shutil.rmtree(folder,ignore_errors=True)
                    messagebox.showerror('無法啟動更新器',str(e),parent=root)
                    continue
                root.destroy()
                return
        root.after(100,poll)
    def settings():
        nonlocal dialog
        if dialog is not None and dialog.winfo_exists():
            dialog.lift(); return
        dialog=tk.Toplevel(root); dialog.title('更新設定'); dialog.transient(root)
        frame=ttk.Frame(dialog,padding=16); frame.pack(fill='both',expand=True)
        ttk.Label(frame,text=f'目前版本：{VERSION}').pack(anchor='w')
        ttk.Label(frame,text='GitHub 更新來源（公開專案）').pack(anchor='w',pady=(12,0))
        repo=tk.StringVar(value=config['repository'])
        ttk.Entry(frame,textvariable=repo,width=55).pack(fill='x',pady=4)
        auto=tk.BooleanVar(value=config['auto_check'])
        ttk.Checkbutton(frame,text='啟動時自動檢查更新（安裝前仍會確認）',variable=auto).pack(anchor='w')
        def save():
            try: save_config(repo.get(),auto.get())
            except (ValueError,OSError) as exc:
                messagebox.showerror('設定錯誤',str(exc),parent=dialog); return False
            progress_var.set('更新設定已儲存'); return True
        row=ttk.Frame(frame); row.pack(fill='x',pady=10)
        ttk.Button(row,text='儲存設定',command=save).pack(side='left')
        ttk.Button(row,text='儲存並檢查',command=lambda:save() and check()).pack(side='left',padx=5)
        ttk.Button(row,text='開啟 Releases',command=lambda:save() and webbrowser.open('https://github.com/'+config['repository']+'/releases')).pack(side='left')
        ttk.Label(frame,textvariable=progress_var,wraplength=430).pack(anchor='w')
        ttk.Label(frame,text='EXE 版本支援自動安裝；PyCharm 原始碼模式僅檢查。',wraplength=430).pack(anchor='w',pady=5)
    menubar=tk.Menu(root); menu=tk.Menu(menubar,tearoff=False)
    menu.add_command(label=f'目前版本 {VERSION}',state='disabled')
    menu.add_separator()
    menu.add_command(label='檢查更新',command=check)
    menu.add_command(label='更新設定',command=settings)
    menu.add_command(label='GitHub Releases',command=lambda:webbrowser.open('https://github.com/'+config['repository']+'/releases'))
    menubar.add_cascade(label='更新',menu=menu)
    root.configure(menu=menubar)
    root.after(100,poll)
    if config['auto_check']:
        root.after(1400,lambda:check(True))
    return progress_var
