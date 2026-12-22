import sys,os,json,time,subprocess,re,threading,queue,msvcrt,shutil
from pathlib import Path
import win32crypt,win32com.client
from win32com.shell import shell,shellcon
from tkinter import Tk,ttk,filedialog,messagebox,StringVar,BooleanVar
import space
base=Path(__file__).resolve().parent
os.chdir(base)
secret=base/'paperlink.dpapi'
flag=base/'paperlink.stop'
status=base/'paperlink.status'
lock=base/'paperlink.lock'
exe=base/'tunnel-client.exe'
pythonw=base/'.venv/Scripts/pythonw.exe'
def atomic(p,data):
    tmp=p.with_suffix(p.suffix+'.new')
    tmp.write_bytes(data)
    tmp.replace(p)
def acquire():
    f=lock.open('a+b')
    try: msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
    except OSError: f.close(); return None
    return f
def alive():
    f=acquire()
    if f is None:return True
    f.close();return False
def write(s): atomic(status,s.encode())
def worker():
    held=acquire()
    if not held:return
    flag.unlink(missing_ok=True)
    proc=None
    try:
        import socket
        tid,key=json.loads(win32crypt.CryptUnprotectData(secret.read_bytes(),None,None,None,1)[1])
        env=dict(os.environ,HTTPS_PROXY='http://127.0.0.1:10808',HTTP_PROXY='http://127.0.0.1:10808',NO_PROXY='localhost,127.0.0.1,::1',CONTROL_PLANE_API_KEY=key,PYTHONUTF8='1')
        while not flag.exists():
            try:
                with socket.create_connection(('127.0.0.1',10808),timeout=2):pass
                break
            except OSError: write('等待 v2rayN 的 10808 端口'); time.sleep(2)
        if flag.exists():return
        profile='paperlink-'+tid[-10:]
        cfg=Path(os.environ['APPDATA'])/'tunnel-client'/(profile+'.yaml')
        for path,label in [(cfg,'原隧道配置'),(exe,'tunnel-client.exe'),(base/'paper.py','paper.py'),(base/'.venv/Scripts/python.exe','工作区 Python')]:
            if not path.is_file():
                write('检查失败，缺少'+label)
                return
        if not key.strip() or not key.isascii() or any(c.isspace() for c in key):
            write('密钥格式检查失败，请在控制台重新保存')
            return
        for stage in ('doctor','run'):
            if flag.exists():write('已停止');return
            args=[str(exe),stage,'--profile',profile]
            if stage=='doctor':args.append('--explain')
            write('正在检查本机配置' if stage=='doctor' else '客户端已启动，连接请在聊天中验证')
            proc=subprocess.Popen(args,env=env,cwd=str(base))
            while proc.poll() is None:
                if flag.exists():
                    proc.terminate();proc.wait();write('已停止');return
                time.sleep(.35)
            if stage=='run' or proc.returncode:
                write(stage+' 退出码 '+str(proc.returncode)+'。可点下方“显示诊断窗口”')
                if '--show-check' in sys.argv:
                    held.close()
                    input('Press Enter to close...')
                return
    except Exception as e: write('启动失败 '+type(e).__name__+'，请检查本机配置或重新保存密钥')
    finally:
        if proc and proc.poll() is None:proc.terminate()
        held.close()
if '--background' in sys.argv:
    if '--console-worker' not in sys.argv:
        si=subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow=1 if '--show-check' in sys.argv else 0
        settings=dict(os.environ,PYTHONUTF8='1',HTTPS_PROXY='http://127.0.0.1:10808',HTTP_PROXY='http://127.0.0.1:10808',NO_PROXY='localhost,127.0.0.1,::1')
        try:
            subprocess.Popen([str(base/'.venv/Scripts/python.exe'),str(base/'panel.py'),'--console-worker',*sys.argv[1:]],cwd=str(base),startupinfo=si,creationflags=subprocess.CREATE_NEW_CONSOLE,env=settings,close_fds=True)
        except OSError as err:write('启动失败 Windows '+str(err.winerror))
        sys.exit()
    worker();sys.exit()
import paper
import ctypes,uuid
def known(fid):
    guid=ctypes.create_string_buffer(uuid.UUID(fid).bytes_le)
    mem=ctypes.c_wchar_p()
    if ctypes.windll.shell32.SHGetKnownFolderPath(guid,0,None,ctypes.byref(mem))!=0: raise OSError('Windows known folder')
    try:return Path(mem.value)
    finally:ctypes.windll.ole32.CoTaskMemFree(mem)
desktop=known('B4BFCC3A-DB2C-424C-B029-7FE99A87C641')
docs=known('FDD39AD0-238F-46AF-ADB4-6C85480369C7')
downloads=known('374DE290-123F-4565-9164-39C4925E467B')
startup=Path(shell.SHGetFolderPath(0,shellcon.CSIDL_STARTUP,None,0))/'PaperLink-local.lnk'
def login(enabled):
    if not enabled: startup.unlink(missing_ok=True);return
    shortcut=win32com.client.Dispatch('WScript.Shell').CreateShortcut(str(startup))
    shortcut.TargetPath=str(pythonw)
    shortcut.Arguments='"'+str(base/'panel.py')+'" --background'
    shortcut.WorkingDirectory=str(base)
    shortcut.Save()
root=Tk(); root.title('PaperLink 7.3.1   ·   本地控制台')
root.option_add('*Font',('Microsoft YaHei UI',10))
def error(t,v,b): messagebox.showerror('未完成',str(v) if isinstance(v,ValueError) else f'{t.__name__}，请确认程序目录和权限后重试')
root.report_callback_exception=error
frame=ttk.Frame(root,padding=15);frame.pack(fill='both',expand=True)
note=StringVar()
ttk.Label(frame,textvariable=note,foreground='#00635e').pack(anchor='w')
tabs=ttk.Notebook(frame);tabs.pack(fill='both',expand=True,pady=10)
def page(s):
    p=ttk.Frame(tabs,padding=14);tabs.add(p,text=s);return p
def label(p,s):ttk.Label(p,text=s,wraplength=510).pack(anchor='w',pady=4)
def btn(p,s,fn):ttk.Button(p,text=s,command=fn).pack(anchor='w',pady=4)
def row(p):
    r=ttk.Frame(p);r.pack(fill='x')
    return r
def button(r,s,fn):ttk.Button(r,text=s,command=fn).pack(side='left',padx=3,pady=4)
def check(p,s,var):ttk.Checkbutton(p,text=s,variable=var).pack(anchor='w',pady=4)
def refresh():
    running=alive()
    try: msg=status.read_text(encoding='utf8')
    except OSError:msg=''
    note.set(('后台运行中  ·  '+msg) if running else '后台未运行  '+(msg if '失败' in msg or '退出' in msg else ''))
    root.after(1800,refresh)
def start(show=False):
    if alive():
        messagebox.showinfo('运行中','请先停止后台，再启动另一种模式。');return
    if not secret.exists():raise ValueError('请先在本机填写并保存连接')
    subprocess.Popen([str(pythonw),str(base/'panel.py'),'--background']+(['--show-check'] if show else []),creationflags=subprocess.CREATE_NO_WINDOW)
def stop():
    if alive():flag.touch()
def forget():
    if not messagebox.askyesno('关闭后台','停止新版后台、取消自动启动并移除本机保存的密钥？平台上的密钥仍有效。'):return
    stop();login(False);auto.set(False);secret.unlink(missing_ok=True)
def save():
    if alive(): raise ValueError('请先点停止后台，等待状态变为未运行')
    tid=tidbox.get().strip();key=keybox.get().strip()
    if tid or key:
        if not re.fullmatch('tunnel_[0-9a-zA-Z_-]+',tid) or not key: raise ValueError('请同时填写隧道 ID 和运行密钥')
        if not (Path(os.environ['APPDATA'])/'tunnel-client'/('paperlink-'+tid[-10:]+'.yaml')).is_file():raise ValueError('未找到对应的旧隧道配置，请核对 ID')
        data=win32crypt.CryptProtectData(json.dumps([tid,key]).encode(),'PaperLink',None,None,None,1)
        atomic(secret,data);keybox.delete(0,'end');tidbox.delete(0,'end')
    if not secret.exists():raise ValueError('首次使用需填写隧道 ID 和密钥')
    login(auto.get());start()
p=page('  连接  ')
label(p,'先关闭之前运行隧道的黑色窗口。首次填写两项，以后留空即可复用。')
label(p,'Tunnel ID')
tidbox=ttk.Entry(p,width=52);tidbox.pack(anchor='w')
label(p,'隧道运行密钥（只在本机输入）')
keybox=ttk.Entry(p,show='●',width=52);keybox.pack(anchor='w')
label(p,'保存后用当前 Windows 账户加密。请保管好账户，同一账户中的其他程序也可能解密。')
auto=BooleanVar(value=startup.exists())
check(p,'登录 Windows 后后台启动，等待本机 v2rayN 端口 10808',auto)
btn(p,'加密保存设置并启动',save)
r=row(p);button(r,'启动已保存的连接',start);button(r,'停止后台',stop);button(r,'取消自启并忘记密钥',forget)
btn(p,'显示诊断窗口（使用已保存的连接）',lambda:start(True))
label(p,'关闭控制台不会停止后台。无需同时运行旧启动器。')
p=page('  授权目录  ')
workspace=paper.validroot(next(paper.roots())[1])
label(p,'工作区（读、另存新稿）  '+str(workspace))
label(p,'桌面顶层可新建文件，修改、删除和整理须逐项确认。其他额外目录只读。授权范围内文件名及所请求的内容可发送至聊天。')
import tkinter as tk
listing=tk.Listbox(p,width=56,height=6)
listing.pack(fill='x')
def render():
    listing.delete(0,'end')
    for a,path,d in list(paper.roots())[1:]:listing.insert('end',a+('  含子目录  ' if d else '  当前层  ')+str(path))
def change(add=None):
    items=list(paper.roots())[1:]
    items=[[a,str(path),d] for a,path,d in items]
    if add:
        folder=paper.validroot(Path(add))
        if any(Path(path)==folder for a,path,d in items):raise ValueError('已授权。更改层级请先移除再添加。')
        alias='桌面' if folder==desktop else folder.name
        paper.component(alias)
        while any(a==alias for a,path,d in items):alias+='2'
        if not messagebox.askyesno('新增授权',('允许在桌面最外层新建文档。' if folder==desktop else '只读。')+f'{folder}\n范围：'+('最多向下 8 层' if deep.get() else '仅当前层')+'。可列出文档、图片、音视频及压缩包等文件名，读取内容。完整原件传输另行确认。继续吗？'):return
        items.append([alias,str(folder),deep.get()])
    else:
        if not listing.curselection():return
        if items[listing.curselection()[0]][0]=='桌面':
            subdelivery.set(False);toggle_subdelivery()
        items.pop(listing.curselection()[0])
    atomic(base/'readers.json',json.dumps(items).encode());render()
def select():
    x=filedialog.askdirectory(mustexist=True)
    if x:change(x)
deep=BooleanVar()
check(p,'新添加的目录包含子目录（最多 8 层）',deep)
r=row(p);button(r,'添加我的桌面',lambda:change(desktop));button(r,'选择其他文件夹',select);button(r,'移除选中授权',change)
original_marker=base/'allow-original'
quiet=BooleanVar(value=original_marker.is_file())
def toggle_original():
    try:
        if quiet.get():original_marker.touch()
        else:original_marker.unlink(missing_ok=True)
    finally:quiet.set(original_marker.is_file())
ttk.Checkbutton(p,text='免确认读取完整原件（工作区和所有授权目录，含隐藏修订、元数据和附件）',
                variable=quiet,command=toggle_original).pack(anchor='w',pady=3)
submarker=base/'allow-subdelivery'
subdelivery=BooleanVar(value=submarker.is_file())
def toggle_subdelivery():
    try:
        if subdelivery.get():submarker.touch()
        else:submarker.unlink(missing_ok=True)
    finally:subdelivery.set(submarker.is_file())
ttk.Checkbutton(p,text='允许向已授权的桌面子目录直接交付新文件（不覆盖）',variable=subdelivery,command=toggle_subdelivery).pack(anchor='w',pady=4)
label(p,'目录更改立即保存。移除不会删除文件，也无法撤回此前已返回的内容。')
render()
import pl3_actions
pl3_actions.build(page('  逐项确认  '),workspace)
import approval
approval.history_page(page('  记录与恢复  '))
approval.shortcuts(page(' 快捷启动 '))
p=page('  C 盘空间  ')
label(p,'下方扫描仅统计常见目录。刷新 ChatGPT 工具后可请求深度扫描、缓存清理和 E 盘迁移。执行前核对本机确认框，清理不经过回收站。')
q=queue.Queue()
result=StringVar()
def calculate():
    try:q.put(space.report(desktop,docs,downloads))
    except Exception as e:q.put(e)
def finish():
    if q.empty():root.after(300,finish);return
    scanbtn.state(['!disabled']);data=q.get()
    if isinstance(data,Exception):result.set('统计失败，请查看系统存储设置');return
    name=time.strftime('C盘空间报告-%Y%m%d-%H%M%S.txt')
    with paper.checked(name,True).open('x',encoding='utf8') as f:f.write(data)
    result.set(name+'\n'+data.splitlines()[1]+'\n可以在聊天中让我分析这份报告。')
def begin():
    scanbtn.state(['disabled']);result.set('正在统计，请暂时保留控制台…')
    threading.Thread(target=calculate,daemon=True).start();root.after(300,finish)
scanbtn=ttk.Button(p,text='扫描并生成报告',command=begin);scanbtn.pack(anchor='w',pady=8)
ttk.Label(p,textvariable=result).pack(anchor='w')
btn(p,'打开工作区查看报告',lambda:os.startfile(workspace))
btn(p,'打开 Windows 存储设置',lambda:os.startfile('ms-settings:storagesense'))
label(p,'在系统的“临时文件”页面核对勾选项目后再清理。注意下载和回收站。')
import updater
updater.build(page('  更新  '),root,acquire)
def bring_forward():
    root.deiconify()
    root.lift()
    root.attributes('-topmost',True)
    root.after(1200,lambda:root.attributes('-topmost',False))
    root.focus_force()
root.after(150,bring_forward)
refresh();root.mainloop()
