"""One request, one review, one commit. No approval tokens on disk."""
import asyncio,json,os,secrets,sys,time,subprocess
from pathlib import Path
from pydantic import BaseModel, Field
import paper
import pl3_actions as ops
TTL=90
class Response(BaseModel):
    confirmation:str=Field(description='核对上方操作后，亲自输入本次显示的六位数字。不同意请取消。')
def form(ctx):
    cap=ctx.session.client_params.capabilities.elicitation
    return cap is not None and (getattr(cap,'form',None) is not None or getattr(cap,'url',None) is None)
def record(ticket,action,target,channel,state):
    path=paper.home/'paperlink-history.jsonl'
    row=[time.strftime('%Y-%m-%d %H:%M:%S'),ticket,action,target,channel,state]
    with path.open('ab') as f:
        f.write((json.dumps(row,ensure_ascii=False)+'\n').encode('utf8'))
        f.flush();os.fsync(f.fileno())
def finish(log,allowed,deadline,commit):
    if time.monotonic()>=deadline:
        log('超时');return '确认已过期，未执行。'
    if not allowed:
        log('未批准');return '未获本次确认，未执行。'
    log('已确认，开始核验')
    try:result=commit()
    except Exception:
        log('未完成，请核对原位置和目标');raise
    try:log(result)
    except OSError:return result+' 但结果写入记录失败，请勿重复执行。'
    return result
def start(action,target,channel):
    ticket=secrets.token_hex(5)
    def log(state):record(ticket,action,target,channel,state)
    log('等待确认')
    return log,time.monotonic()+TTL
def local(action,target,plan,ask):
    msg,commit=plan
    log,end=start(action,target,'控制台')
    return finish(log,ask(action,msg+'\n90 秒内有效。'),end,commit)


# Companion protocol v1. No document data, commands or responses to approvals.
EVENTS={
    'read':(1,'read','我在看资料，稍等一下。'),
    'write':(2,'sit','我来整理这份稿子。'),
    'send':(3,'held','文件正在送到桌面。'),
    'model':(4,'stretch','模型正在搭建中。'),
    'review':(5,'surprised','请看电脑上的单次确认。'),
    'done':(6,'happy','这一步完成啦。'),
    'delivered':(7,'wink','已经送到桌面，核对过啦。'),
    'error':(8,'cry','这一步没完成，看看聊天提示吧。'),
    'cancel':(9,'idle','这次先不执行。'),
    'preview':(10,'smile','预览好了，原稿还没动。'),
    'ready':(11,'happy','模型建好了，去桌面看看吧。'),
    'chat':(12,'surprised','请在聊天里核对这次请求。'),
    'test':(13,'wink','收到，工作提醒已连接。'),
}
PHOTO=r'''
def avatar(root,path,size):
    if not path:return None
    try:
        img=tk.PhotoImage(master=root,file=path)
        step=max(1,(max(img.width(),img.height())+size-1)//size)
        return img.subsample(step,step)
    except Exception:return None
'''
CARD=PHOTO+r'''
import tkinter as tk,sys,threading,queue,json,time,ctypes
from ctypes import wintypes as W
events=queue.Queue()
def listen():
    for line in sys.stdin.buffer:events.put(json.loads(line))
    events.put(None)
threading.Thread(target=listen,daemon=True).start()
u=ctypes.windll.user32
root=tk.Tk();root.withdraw();root.overrideredirect(True)
root.attributes('-topmost',True)
root.configure(bg='#cc9c64')
label=tk.Label(root,bg='#fff9ec',fg='#56341b',font=('Microsoft YaHei UI',10),compound='left',padx=10,pady=6)
label.pack(padx=1,pady=1)
root.bind('<Button-1>',lambda e:root.withdraw())
until=minimum=0;hwnd=0;end=False;pending=None
def tick():
    global until,minimum,hwnd,end,pending
    now=time.monotonic()
    while not events.empty():
        event=events.get()
        if event is None:end=True
        elif not hwnd and pending is not None:events.put(event);break
        else:pending=event
    if pending and now>=minimum:
        hwnd,path,line,seconds=pending;pending=None
        label.pic=avatar(root,path,54)
        label.configure(text='  '+line,image=label.pic or '')
        root.update_idletasks()
        minimum=now+.6;until=now+seconds
        if u.IsWindowVisible(W.HWND(hwnd)):
            root.deiconify()
    r=W.RECT()
    if now>=until or not hwnd or not u.IsWindowVisible(W.HWND(hwnd)) or not u.GetWindowRect(W.HWND(hwnd),ctypes.byref(r)):
        root.withdraw()
        if end and pending is None:root.destroy();return
    elif root.state()!='withdrawn':
        width=root.winfo_reqwidth();height=root.winfo_reqheight()
        x=max(0,min(root.winfo_screenwidth()-width,(r.left+r.right-width)//2))
        y=max(0,min(root.winfo_screenheight()-height,r.top-height-4 if r.top>height else r.bottom+4))
        root.geometry('+%d+%d'%(x,y))
    root.after(100,tick)
tick();root.mainloop()
'''

def companion():
    if os.name!='nt' or not (paper.home/'paperlink.dpapi').is_file() or (paper.home/'companion.off').exists():return None
    import ctypes as c
    from ctypes import wintypes as w
    u,k=c.windll.user32,c.windll.kernel32
    u.FindWindowW.restype=w.HWND;k.OpenProcess.restype=w.HANDLE
    hwnd=u.FindWindowW(None,APPS['pet.exe']+'桌宠')
    if not hwnd or not u.IsWindowVisible(w.HWND(hwnd)):return None
    pid=w.DWORD()
    u.GetWindowThreadProcessId(w.HWND(hwnd),c.byref(pid))
    h=k.OpenProcess(0x1000,False,pid)
    if not h:return None
    try:
        buf=c.create_unicode_buffer(32768);size=w.DWORD(len(buf))
        if not k.QueryFullProcessImageNameW(w.HANDLE(h),0,buf,c.byref(size)):return None
        p=Path(buf.value)
        if p.name.lower()!='pet.exe' or not p.is_absolute() or str(p).startswith('\\\\') or k.GetDriveTypeW(p.anchor)!=3:return None
        return hwnd,p.parent/'data'/'assets'
    finally:k.CloseHandle(w.HANDLE(h))

def picture(folder,pose):
    p=folder/(pose+'.png')
    try:
        if not p.is_file() or p.resolve()!=p or p.stat().st_size>6*2**20:return ''
        paper.ordinary(p)
        with p.open('rb') as fp:head=fp.read(24)
        if head[:8]!=b'\x89PNG\r\n\x1a\n' or max(int.from_bytes(head[i:i+4],'big') for i in (16,20))>2048:return ''
        return str(p)
    except Exception:return ''

_card=None
def signal_pet(event):
    global _card
    try:
        info=companion()
        if not info:return ''
        import ctypes as c
        from ctypes import wintypes as w
        hwnd,folder=info
        code,pose,line=EVENTS[event]
        u=c.windll.user32
        msg=u.RegisterWindowMessageW('PaperLink.Companion.v1')
        answer=c.c_size_t()
        if not msg:return ''
        ok=u.SendMessageTimeoutW(w.HWND(hwnd),msg,code,0,2,120,c.byref(answer))
        if not ok:return ''
        if answer.value==5201:return '本体'
        if event=='review' and _card is None:return '确认卡'
        if _card is None or _card.poll() is not None:
            _card=subprocess.Popen([sys.executable,'-I','-B','-c',CARD],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,env=child_env(),creationflags=subprocess.CREATE_NO_WINDOW)
        duration=90 if event in ('model','chat') else 20 if code<=3 else .1 if event=='review' else 4
        _card.stdin.write((json.dumps([hwnd,picture(folder,pose),line,duration])+'\n').encode())
        _card.stdin.flush()
        return '提示卡'
    except Exception:return ''

def review_picture():
    try:
        info=companion()
        if info:return picture(info[1],'surprised')
    except Exception:pass
    return ''

async def popup(message):
    if os.name!='nt':return False
    signal_pet('review')
    env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','USERPROFILE','LOCALAPPDATA','APPDATA')}
    proc=await asyncio.create_subprocess_exec(sys.executable,'-I','-B','-c',DIALOG,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=env,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        out,_=await proc.communicate(json.dumps([message,review_picture()]).encode('utf8'))
        return proc.returncode==0 and out==b'once'
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
DIALOG=PHOTO+r"""
import tkinter as tk,sys
from tkinter import ttk
import json
msg,path=json.load(sys.stdin.buffer)
w=tk.Tk()
w.title('PaperLink 7.2.1  ·  单次确认')
w.attributes('-topmost',True)
frame=ttk.Frame(w,padding=20);frame.pack(fill='both',expand=True)
pic=avatar(w,path,48)
ttk.Label(frame,text='  请核对这一项操作' if pic else '请核对这一项操作',image=pic or '',compound='left',font=('Microsoft YaHei',14,'bold')).pack(anchor='w')
if len(msg)>240 or msg.count('\n')>6 or msg.startswith(('PaperLink · 写回原文件','PaperLink · 还原原文件','PaperLink · 整稿覆盖原文件')):
    area=ttk.Frame(frame);area.pack(fill='both',expand=True,pady=8)
    text=tk.Text(area,width=max(34,min(76,(w.winfo_screenwidth()-130)//12)),height=max(6,min(18,(w.winfo_screenheight()-280)//27)),wrap='char',font=('Microsoft YaHei UI',10))
    scroll=ttk.Scrollbar(area,command=text.yview);scroll.pack(side='right',fill='y')
    text.configure(yscrollcommand=scroll.set);text.pack(side='left',fill='both',expand=True)
    text.insert('1.0',msg);text.configure(state='disabled')
else:
    ttk.Label(frame,text=msg,wraplength=min(560,w.winfo_screenwidth()-100),justify='left').pack(anchor='w',pady=14)
timer=ttk.Label(frame);timer.pack(anchor='w')
row=ttk.Frame(frame);row.pack(fill='x',pady=10)
cancel=ttk.Button(row,text='拒绝',command=w.destroy);cancel.pack(side='right');cancel.focus_set()
def accept():
    sys.stdout.buffer.write(b'once');sys.stdout.buffer.flush();w.destroy()
yes=ttk.Button(row,text='仅同意这一次',command=accept,state='disabled');yes.pack(side='right',padx=12)
w.bind('<Escape>',lambda e:w.destroy())
def tick(n):
    if n<=0:w.destroy();return
    timer.configure(text=f'{n} 秒后自动取消。若非本人发起，请拒绝。')
    w.after(1000,tick,n-1)
tick(85)
w.update_idletasks()
if w.winfo_reqheight()>w.winfo_screenheight()-50:sys.exit(1)
w.after(1200,lambda:yes.configure(state='normal'))
w.mainloop()
"""
busy=False
async def request(ctx,action,target,channel):
    global busy
    if busy:raise ValueError('已有确认进行中')
    busy=True
    try:
        if action=='确认测试':
            ops.require(target=='','测试对象留空')
            msg='仅测试确认流程，不更改文档或应用。'
            commit=lambda:'测试已确认，未操作文档或应用。'
        elif action.startswith('打开'):msg,commit=prepare_open(action[2:],target)
        elif action in ('删除','迁移'):msg,commit=ops.preparefile(action,target)
        else:msg,commit=ops.prepareapp(action,target)
        mode='聊天表单' if channel=='自动' and form(ctx) else '电脑弹窗'
        log,end=start(action,target,mode)
        message=f'PaperLink  ·  {action}\n{msg}\n仅本次有效。'
        try:
            if mode=='聊天表单':
                signal_pet('chat')
                number=str(secrets.randbelow(900000)+100000)
                answer=await asyncio.wait_for(ctx.elicit(message=message+'\n如同意，请在 90 秒内输入 '+number+'。请勿在聊天正文发送。',schema=Response),TTL)
                ok=answer.action=='accept' and answer.data.confirmation==number
            else:
                ok=await asyncio.wait_for(popup(message),TTL)
        except asyncio.CancelledError:
            log('连接取消');raise
        except Exception:
            log('确认不可用或超时');return mode+'未完成，未执行。请勿自动重试。'
        return mode+' · '+finish(log,ok,end,commit)
    finally:busy=False
def history_page(parent):
    import tkinter as tk
    from tkinter import ttk
    ttk.Label(parent,text='本机操作记录  ·  最近 100 条事件',padding=5).pack(anchor='w')
    box=tk.Text(parent,height=13,width=60,wrap='char',padx=8,pady=6)
    box.pack(fill='both',expand=True)
    def refresh():
        from collections import deque
        box.configure(state='normal');box.delete('1.0','end')
        path=paper.home/'paperlink-history.jsonl'
        if path.exists():
            with path.open(encoding='utf8',errors='replace') as f:
                for line in reversed(deque(f,100)):
                    try:t,i,k,n,c,r=json.loads(line)
                    except ValueError:continue
                    box.insert('end',f'{t}  {c}  #{i}\n{k}  {n}\n{r}\n\n')
        else:box.insert('end','还没有记录。')
        box.configure(state='disabled')
    ttk.Label(parent,wraplength=495,text='删除或迁移后，若原文件仍在回收站，可右键还原。迁移副本会保留。应用卸载及其数据无法在此撤销。').pack(anchor='w',pady=6)
    row=ttk.Frame(parent);row.pack(anchor='w')
    ttk.Button(row,text='刷新记录',command=refresh).pack(side='left')
    ttk.Button(row,text='打开回收站',command=lambda:os.startfile('shell:RecycleBinFolder')).pack(side='left',padx=8)
    def test():
        from tkinter import messagebox
        result=asyncio.run(request(None,'确认测试','','电脑'))
        messagebox.showinfo('PaperLink',result)
    ttk.Button(row,text='测试电脑弹窗',command=test).pack(side='left')
    refresh()

APPS={'winword.exe':'Word','excel.exe':'Excel','powerpnt.exe':'PowerPoint','wps.exe':'WPS','zotero.exe':'Zotero','weixin.exe':'微信','wechat.exe':'微信','qq.exe':'QQ','xmind.exe':'Xmind','wemeetapp.exe':'腾讯会议','notion.exe':'Notion','pet.exe':'夏彦','blender.exe':'Blender','photoshop.exe':'Photoshop','code.exe':'VS Code','cloudmusic.exe':'网易云音乐'}
MODES=('写论文','家教','学习','休息')
def registrations():
    path=paper.home/'local-apps.json'
    if not path.exists():return {}
    paper.ordinary(path)
    return json.loads(path.read_text(encoding='utf8'))
def catalog():
    entries=registrations()
    return dict(apps=sorted(entries),groups={mode:sorted(k for k,v in entries.items() if mode in v['modes']) for mode in MODES if any(mode in v['modes'] for v in entries.values())})
def child_env():
    return {k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','SYSTEMDRIVE','WINDIR','PATH','TEMP','TMP','USERPROFILE','LOCALAPPDATA','APPDATA','PROGRAMDATA','PUBLIC','HOMEDRIVE','HOMEPATH','PROGRAMFILES','PROGRAMFILES(X86)','COMMONPROGRAMFILES','PROGRAMW6432','USERNAME','COMPUTERNAME','USERDOMAIN','LANG','OS','PROCESSOR_ARCHITECTURE','NUMBER_OF_PROCESSORS'}}
def spawn(exe,args,folder):
    env=child_env()
    subprocess.Popen([str(exe),*args],cwd=str(folder),env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,close_fds=True)
def appkey(p):
    import hashlib
    ops.visible(str(p))
    ops.require(p.is_absolute() and p.name.lower() in APPS and not str(p).startswith('\\\\') and p.resolve(strict=True)==p,'只支持所列的本机软件本体')
    if os.name=='nt':
        import ctypes
        ops.require(ctypes.windll.kernel32.GetDriveTypeW(p.anchor)==3 and not any(getattr(x.lstat(),'st_file_attributes',0)&1024 for x in p.parents),'仅支持本地固定磁盘的普通目录')
    paper.ordinary(p)
    ops.require(p.stat().st_size<=512*2**20,'程序过大')
    with p.open('rb') as fp:return hashlib.file_digest(fp,'sha256').hexdigest()
def resolve_apps(kind,target):
    db=registrations()
    names=[target] if kind=='软件' else catalog()['groups'].get(target,[])
    ops.require(0<len(names)<=6,'未设置该组合或超过六个软件')
    result=[]
    for name in names:
        ops.require(name in db,'请先从控制台的快捷启动页添加软件')
        entry=db[name];p=Path(entry['path'])
        ops.require(APPS.get(p.name.lower())==name and appkey(p)==entry['sha'],'软件已变更，请在本机重新添加')
        result.append((p,entry['sha']))
    return result
def prepare_open(kind,target):
    if kind in ('软件','组合'):
        entries=resolve_apps(kind,target)
        def run():
            ops.require(resolve_apps(kind,target)==entries,'名单发生变化，未打开')
            for p,_ in entries:spawn(p,[],p.parent)
            return '已提交启动请求，请核对桌面。'
        return target+'\n'+'\n'.join(str(p) for p,_ in entries),run
    if kind=='XMind':
        def locate_map():
            p=paper.checked(target)
            require(p.suffix.lower()=='.xmind','请指定导图')
            return p,ops.fingerprint(p),resolve_apps('软件','Xmind')[0]
        data=locate_map()
        path,_,(exe,_)=data
        def launch():
            require(locate_map()==data,'程序或导图已变化')
            spawn(exe,[str(path)],exe.parent)
            return '已请求 XMind 打开导图'
        return str(exe)+'\n'+ops.visible(str(path)),launch
    def locate():
        if kind in ('工作区','桌面'):
            ops.require(target=='','目标留空')
            return paper.checked(('桌面/' if kind=='桌面' else '')+'location.txt',True).parent,None
        ops.require(kind in ('文档','所在文件夹'),'未知请求')
        p=paper.checked(target)
        ops.require(kind=="所在文件夹" or p.suffix.lower() in paper.exts|{".pptx",".png",".jpg",".jpeg",".gif",".webp",".bmp",".tiff"},"此格式仅支持打开所在文件夹")
        if kind=='文档':return p,ops.fingerprint(p)
        return p.parent,None
    before=locate()
    def run():
        ops.require(locate()==before,'对象或授权已变化')
        os.startfile(str(before[0]))
        return '已提交打开请求。'
    return ops.visible(str(before[0]))+('\n请仅打开可信文档。' if kind=='文档' else ''),run

def xmind_locations():
    """Read Windows associations and installation metadata, never execute registry strings."""
    import ctypes,winreg,re
    buf=ctypes.create_unicode_buffer(32768)
    size=ctypes.c_ulong(len(buf))
    if ctypes.windll.shlwapi.AssocQueryStringW(0,2,'.xmind',None,buf,ctypes.byref(size))==0:
        yield buf.value
    def value(key,name):
        try:
            v=winreg.QueryValueEx(key,name)[0]
            return os.path.expandvars(v.strip()) if isinstance(v,str) else ''
        except OSError:return ''
    prefix=r'Software\Microsoft\Windows\CurrentVersion'
    for hive in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY,winreg.KEY_WOW64_32KEY):
            access=winreg.KEY_READ|view
            try:
                with winreg.OpenKey(hive,prefix+r'\App Paths\Xmind.exe',0,access) as key:
                    yield value(key,'').strip('"')
            except OSError:pass
            try:
                with winreg.OpenKey(hive,prefix+r'\Uninstall',0,access) as group:
                    for i in range(winreg.QueryInfoKey(group)[0]):
                        try:
                            with winreg.OpenKey(group,winreg.EnumKey(group,i),0,access) as key:
                                if not re.match(r'(?i)^xmind\b',value(key,'DisplayName')):continue
                                place=value(key,'InstallLocation').strip('"')
                                if place:yield str(Path(place)/'Xmind.exe')
                                yield re.sub(r',\s*-?\d+$','',value(key,'DisplayIcon')).strip('"')
                                match=re.match(r'(?i)^"?([a-z]:\\[^"]+?\.exe)(?:"|$)',value(key,'UninstallString'))
                                if match:yield str(Path(match[1]).with_name('Xmind.exe'))
                        except OSError:pass
            except OSError:pass
    for var in ('LOCALAPPDATA','ProgramFiles','ProgramFiles(x86)'):
        if os.environ.get(var):
            for folder in ('Programs/Xmind','Xmind','Programs/Xmind ZEN','Xmind ZEN'):
                yield str(Path(os.environ[var])/folder/'Xmind.exe')

def xmind_choices(paths):
    seen=set()
    for raw in paths:
        p=Path(raw)
        if not p.is_absolute() or p.name.lower()!='xmind.exe' or str(p).startswith('\\') or p in seen:continue
        seen.add(p)
        try:key=appkey(p)
        except (OSError,ValueError):continue
        yield p,key

def register_xmind(db,path,key):
    ops.require(path.name.lower()=='xmind.exe' and appkey(path)==key,'程序已变化，请重新查找')
    db['Xmind']=dict(path=str(path),sha=key,modes=db.get('Xmind',{}).get('modes',[]))

def shortcuts(page):
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    ttk.Label(page,text='只添加你信任的软件本体。每次通过聊天启动，电脑都会弹窗确认。',wraplength=500).pack(anchor='w')
    ttk.Label(page,text='支持  '+'、'.join(dict.fromkeys(APPS.values())),wraplength=500).pack(anchor='w',pady=8)
    box=tk.Listbox(page,width=58,height=8,exportselection=False);box.pack(fill='x')
    row=ttk.Frame(page);row.pack(anchor='w',pady=8)
    flags={m:tk.BooleanVar() for m in MODES}
    for m,v in flags.items():ttk.Checkbutton(row,text=m,variable=v).pack(side='left')
    def show():
        box.delete(0,'end')
        for k,v in registrations().items():box.insert('end',k+'   '+' / '.join(v['modes']))
    def save(db):
        import tempfile
        with tempfile.NamedTemporaryFile(dir=paper.home,delete=False,mode='w',encoding='utf8') as f:json.dump(db,f)
        Path(f.name).replace(paper.home/'local-apps.json');show()
    def add():
        s=filedialog.askopenfilename(title='选择安装目录中的软件本体',filetypes=[('程序','*.exe')])
        if not s:return
        p=Path(s);key=appkey(p);name=APPS[p.name.lower()]
        modes=[m for m,v in flags.items() if v.get()]
        db=registrations()
        if not messagebox.askyesno('登记或替换 '+name,str(p)+'\n加入组合  '+('、'.join(modes) or '无')+'\n仅登记程序，无命令行参数。',default='no'):return
        db[name]=dict(path=str(p),sha=key,modes=modes)
        ops.require(all(sum(m in x['modes'] for x in db.values())<=6 for m in MODES),'每组限六个软件')
        save(db)
    def remove():
        if box.curselection():
            db=registrations();del db[list(db)[box.curselection()[0]]];save(db)
    line=ttk.Frame(page);line.pack(anchor='w')
    def discover(auto=False):
        if auto and 'Xmind' in registrations():return
        found=False
        for path,key in xmind_choices(xmind_locations()):
            found=True
            reply=messagebox.askyesnocancel('登记 XMind 到快捷启动',
                '找到 XMind 候选程序，请确认是你信任的安装位置。\n\n'+ops.visible(str(path))+
                '\n\n是：登记此程序，不启动。\n否：查看下一项。\n取消：停止查找。',default='cancel')
            if reply is None:return
            if not reply:continue
            db=registrations()
            register_xmind(db,path,key)
            save(db)
            messagebox.showinfo('登记完成','Xmind 已添加到快捷启动。')
            return
        if not auto or found:
            messagebox.showinfo('未登记','没有其他可用的 XMind 程序。可以用“添加或重新登记软件”手动选择。')
    def first_check():
        marker=paper.home/'xmind-lookup-721.done'
        try:marker.touch(exist_ok=False)
        except FileExistsError:return
        discover(True)
    page.after(1500,first_check)
    ttk.Button(line,text='自动查找 XMind',command=discover).pack(side='left')
    ttk.Button(line,text='添加或重新登记软件',command=add).pack(side='left')
    ttk.Button(line,text='取消选中授权',command=remove).pack(side='left',padx=8)
    ttk.Label(page,text='建模请登记 blender.exe。桌宠提醒无需登记，快捷启动请选择 pet.exe。程序升级后如校验变化，请重新登记。',wraplength=490).pack(anchor='w',pady=10)
    marker=paper.home/'companion.off'
    enabled=tk.BooleanVar(value=not marker.exists())
    def switch():
        if enabled.get():marker.unlink(missing_ok=True)
        else:marker.touch()
    line=ttk.Frame(page);line.pack(anchor='w')
    ttk.Checkbutton(line,text='联动运行中的桌宠',variable=enabled,command=switch).pack(side='left')
    def preview():
        mode=signal_pet('test')
        messagebox.showinfo('桌宠联动',('已请求显示 · '+mode) if mode else '请先启用联动并显示桌宠。')
    ttk.Button(line,text='测试提醒',command=preview).pack(side='left',padx=8)
    show()

# Document changes are computed in memory, then reviewed on the Windows desktop.
import hashlib,io,re,tempfile,zipfile
from bisect import bisect_right
from lxml import etree as ET
from docx.oxml.ns import qn
require=ops.require
def digest(b):return hashlib.sha256(b).hexdigest()
def lock_reason(p,f):
    reason='可能正在编辑或锁残留'
    if os.name=='nt':
        try:
            import win32file
            handle=win32file.CreateFile(str(p),win32file.GENERIC_READ,0,None,win32file.OPEN_EXISTING,0,None)
            handle.Close()
            reason='当前未检测到独占冲突，可能是临时锁残留或协作锁'
        except Exception as e:
            reason='文件正在使用' if getattr(e,'winerror',0) in (32,33) else '无法核实占用或访问权限'
    return f'发现锁文件 {f.name}，{reason}。请先保存并关闭 Office 或 WPS，确认没有其他编辑者。不会自动删除锁。'

def snapshot(name):
    import space
    p=paper.checked(name)
    require(space.destination(name)==p and p.suffix.lower() in space.DELIVERY|{'.xmind'},'不支持写回的格式或目录')
    require(p.stat().st_size<=32*2**20,'超过 32 MiB')
    require(not getattr(p.lstat(),'st_file_attributes',0)&0x4001,'只读或加密文件')
    if p.suffix.lower() in space.OFFICE:
        for i in [0,1,2]:
            f=p.parent/('~$'+p.name[i:])
            if f.exists():
                raise ValueError(lock_reason(p,f))
    mark=ops.fingerprint(p)
    data=p.read_bytes()
    require(digest(data)==mark[-1],'读取期间文件变化')
    return p,mark,data

def locations(text,changes):
    spans=[]
    for i,(old,new) in enumerate(changes,1):
        pos=text.find(old)
        require(pos!=-1,f'第 {i} 处原文不存在或跨越不支持的结构')
        require(text.find(old,pos+1)<0,f'第 {i} 处不唯一，请补充原句上下文')
        spans.append((pos,pos+len(old),new))
    spans.sort()
    require(all(x[1]<=y[0] for x,y in zip(spans,spans[1:])),'多处修改重叠，请合并后再预览')
    return spans


def check_settings(settings,editing):
    def off(value):return value is not None and value.lower() in ('0','false','off','no')
    for tag in ('documentProtection','writeProtection','trackRevisions'):
        for node in settings.iter(qn('w:'+tag)):
            if tag=='trackRevisions':
                require(not editing or off(node.get(qn('w:val'))),'已开启修订模式，请先关闭修订记录；现有修订无需接受')
            elif tag=='documentProtection':
                require(off(node.get(qn('w:enforcement'))),'存在文档保护，请在 Word 中确认限制编辑已关闭')
            else:
                require(not any(ET.QName(k).localname not in ('recommended','val') for k in node.attrib) and
                        (off(node.get(qn('w:val'))) or node.get(qn('w:recommended')) is not None),'写入受保护，请先在 Office 中确认权限')

def skeleton(root):
    # Every tag, property, relation and anchor must survive. Ignore text and its space attribute only.
    check=hashlib.sha256()
    for event,node in ET.iterwalk(root,events=('start','end')):
        if event=='end':check.update(b')');continue
        istext=node.tag==qn('w:t')
        keys=sorted((k,v) for k,v in node.attrib.items() if not (istext and k==qn('xml:space')))
        check.update(repr((node.tag,keys,None if istext else node.text,node.tail)).encode())
    return check.digest()

def word_change(raw,changes,indices=None):
    from docx import Document
    from copy import copy
    indices=indices or [0]*len(changes)
    buf=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist()
        require(len(names)==len(set(names)) and len(names)<=10000 and sum(f.file_size for f in z.infolist())<=256*2**20,'Word 解压后过大或有重复部件')
        require(not any(n.lower().startswith('_xmlsignatures/') or n.lower().endswith('vbaproject.bin') for n in names),'不改签名或带宏文档')
        def xml(n):
            x=ET.fromstring(z.read(n),ET.XMLParser(resolve_entities=False,no_network=True,load_dtd=False))
            require(not x.getroottree().docinfo.doctype,'不支持 DTD')
            return x
        doc=xml('word/document.xml')
        if 'word/settings.xml' in names:check_settings(xml('word/settings.xml'),True)
        shape=skeleton(doc)
        paras=[];texts=[];starts=[];pieces=[];offset=0
        safe_tags={qn('w:'+t) for t in ('document','body','tbl','tr','tc')}
        # Track field boundaries even if they span multiple paragraphs.
        level=0
        for para in doc.iter(qn('w:p')):
            allowed=all(a.tag in safe_tags for a in para.iterancestors())
            groups=[];group=0;line=[];at=0
            if any(True for _ in para.iter(qn('w:tab'))):allowed=False
            for child in para:
                if child.tag==qn('w:pPr'):continue
                if child.tag!=qn('w:r'):group+=1
                for node in child.iter():
                    if node.tag==qn('w:fldChar'):
                        fld=node.get(qn('w:fldCharType'))
                        if fld=='begin':level+=1
                        if fld=='end':level=max(0,level-1)
                    if node.tag!=qn('w:t'):
                        if node.tag not in (qn('w:r'),qn('w:rPr')) and node.getparent() is child:group+=1
                        continue
                    val=node.text or ''
                    if allowed and not level and node.getparent() is child and child.tag==qn('w:r') and val:
                        groups.append((at,at+len(val),group,node))
                    line.append(val);at+=len(val)
                if child.tag!=qn('w:r'):group+=1
            starts.append(offset);offset+=at+1
            paras.append(para);texts.append(''.join(line));pieces.append(groups)
        full='\n'.join(texts)
        require(len(full)<=5000000,'文档正文过长')
        plan=[]
        for (old,new),nth in zip(changes,indices,strict=True):
            require(not any(c in old+new for c in '\t\r') and old.count('\n')==new.count('\n'),'跨段须保留段数，用换行对应各段，不可跨制表符')
            pos=-1
            for _ in range(nth or 1):
                pos=full.find(old,pos+1)
                require(pos>=0,'原句或指定出现次序不存在，请重新读取')
            require(nth or full.find(old,pos+1)<0,'原句重复，请提供上下文或 occurrence 次序')
            i=bisect_right(starts,pos)-1
            for j,(a,b) in enumerate(zip(old.split('\n'),new.split('\n'))):
                k=i+j
                if j:require(paras[k].getprevious() is paras[k-1],'不能跨越表格、列表容器或其他结构')
                if a==b:continue
                require(a,'不直接向空段插入')
                lo=pos-starts[k] if not j else 0
                hi=lo+len(a)
                left=0;right=0
                while left<min(len(a),len(b)) and a[left]==b[left]:left+=1
                while right<min(len(a),len(b))-left and a[-1-right]==b[-1-right]:right+=1
                plan.append((k,lo+left,hi-right,b[left:len(b)-right]))
        plan.sort()
        for first,second in zip(plan,plan[1:]):
            require(first[0]!=second[0] or (first[2]<=second[1] and first[1]!=second[1]),'多处修改重叠，请合并')
        for k,lo,hi,repl in reversed(plan):
            selected=[s for s in pieces[k] if (s[0]<hi and s[1]>lo) or (lo==hi and s[0]<=lo<=s[1])]
            require(selected and selected[0][0]<=lo<=hi<=selected[-1][1] and len({s[2] for s in selected})==1,
                    f'XML 段落 {k+1} 跨批注、脚注、图片、域或修订边界。请分段定位，保留标记')
            if lo==hi:selected=selected[:1]
            # Retain style spans proportionally, including mixed bold/italic runs.
            prev=0
            for start,end,_,node in selected:
                value=node.text or ''
                limit=len(repl) if hi==lo else round((min(end,hi)-lo)*len(repl)/(hi-lo))
                node.text=value[:max(0,lo-start)]+repl[prev:limit]+value[max(0,hi-start):]
                node.set(qn('xml:space'),'preserve')
                prev=limit
            texts[k]=texts[k][:lo]+repl+texts[k][hi:]
        out=ET.tostring(doc,xml_declaration=True,encoding='UTF-8',standalone=True)
        check=ET.fromstring(out,ET.XMLParser(resolve_entities=False,no_network=True))
        require(skeleton(check)==shape,'结构或样式发生意外变化，未写回')
        require([''.join(n.text or '' for n in p.iter(qn('w:t'))) for p in check.iter(qn('w:p'))]==texts,'正文核对未通过')
        with zipfile.ZipFile(buf,'w') as dest:
            for member in z.infolist():
                body=out if member.filename=='word/document.xml' else z.read(member)
                dest.writestr(copy(member),body)
        with zipfile.ZipFile(buf) as after:
            require(names==after.namelist() and all(z.read(n)==after.read(n) for n in names if n!='word/document.xml'),'非正文部件发生变化，已停止')
    buf.seek(0);Document(buf)
    return buf.getvalue()

def prepare_change(raw,suffix,changes,indices=None):
    require(1<=len(changes)<=80 and sum(len(a)+len(b) for a,b in changes)<=40000,'每次 1 至 80 处，修改前后合计最多 4 万字符')
    for a,b in changes:
        require(a.strip() and a!=b and not re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\u202a-\u202e\u2066-\u2069]',a+b),'原文不能为空、相同或含特殊控制字符')
    if suffix=='.xmind':
        import space
        return space.map_change(raw,changes,indices)
    if suffix=='.docx':return word_change(raw,changes,indices)
    require(suffix in ('.txt','.md') and not any(indices or []),'仅 Word 和 XMind 支持指定出现次序，其他格式请用同格式整稿替换')
    text=raw.decode('utf-8-sig')
    newline='\r\n' if '\r\n' in text else '\r' if '\r' in text else '\n'
    def norm(s):return s.replace('\r\n','\n').replace('\r','\n')
    require(text==norm(text).replace('\n',newline),'文件含混合换行符，停止写回')
    edits=[(norm(a).replace('\n',newline),norm(b).replace('\n',newline)) for a,b in changes]
    for a,b,new in reversed(locations(text,edits)):text=text[:a]+new+text[b:]
    return text.encode('utf-8-sig' if raw.startswith(b'\xef\xbb\xbf') else 'utf8')

def store_dir():
    folder=paper.home/'.edit-backups'
    folder.mkdir(exist_ok=True)
    paper.ordinary(folder,True)
    return folder
def backup(p,raw,new):
    import win32crypt
    ticket=secrets.token_hex(12)
    info=json.dumps([str(p),digest(raw),digest(new)],ensure_ascii=False).encode()
    packed=win32crypt.CryptProtectData(info+b'\n'+raw,'PaperLink edit',None,None,None,1)
    dest=store_dir()/(ticket+'.bak')
    with dest.open('xb') as fp:
        fp.write(packed);fp.flush();os.fsync(fp.fileno())
    require(recover(ticket,p,new)==raw,'备份校验失败')
    return ticket
def recover(ticket,p,current):
    import win32crypt
    require(re.fullmatch('[a-f0-9]{24}',ticket),'备份编号不合法')
    dest=store_dir()/(ticket+'.bak')
    paper.ordinary(dest)
    require(dest.stat().st_size<35*2**20,'备份过大')
    meta,raw=win32crypt.CryptUnprotectData(dest.read_bytes(),None,None,None,1)[1].split(b'\n',1)
    require(json.loads(meta)==[str(p),digest(raw),digest(current)],'路径或内容已变化，不能直接撤回')
    return raw
def replace_file(tmp,p):
    import ctypes
    from ctypes import wintypes as w
    call=ctypes.WinDLL('kernel32',use_last_error=True).ReplaceFileW
    call.argtypes=[w.LPCWSTR,w.LPCWSTR,w.LPCWSTR,w.DWORD,w.LPVOID,w.LPVOID]
    call.restype=w.BOOL
    if not call(str(p),str(tmp),None,0,None,None):raise ctypes.WinError(ctypes.get_last_error())
def commit_edit(name,p,stamp,raw,result,log):
    require(snapshot(name)[:2]==(p,stamp),'源文件或权限已变化，未写回')
    ticket=backup(p,raw,result)
    log('已备份 '+ticket)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(prefix='.paperlink-',suffix='.tmp',dir=p.parent,delete=False) as fp:
            tmp=Path(fp.name)
            fp.write(result);fp.flush();os.fsync(fp.fileno())
        require(tmp.read_bytes()==result and snapshot(name)[:2]==(p,stamp),'文件已变化或临时文件校验失败')
        replace_file(tmp,p)
        require(snapshot(name)[2]==result,'写回后核验失败，请检查文件和备份')
    finally:
        if tmp is not None:tmp.unlink(missing_ok=True)
    return ticket

async def edit(name,sha256,changes,mode,backup_id,indices=None):
    global busy
    require(not busy,'还有一项操作正在等待确认')
    p,stamp,raw=snapshot(name)
    require(sha256==digest(raw),'原稿已变化，当前摘要 '+digest(raw)+'。请重读后核对差异并重新预览，未写回')
    if mode=='还原':
        require(not changes,'还原时请勿附加修改')
        result=recover(backup_id,p,raw)
        body='恢复本机备份 '+backup_id+'。还原前将备份当前文件。'
    else:
        require(mode in ('预览','写回') and not backup_id,'操作参数不符')
        result=prepare_change(raw,p.suffix.lower(),changes,indices)
        body='\n\n'.join(f'{i}  匹配次序 {(indices or [0]*len(changes))[i-1] or "唯一"}  原文\n{a}\n改为\n{b if b else "【删除这段文字】"}' for i,(a,b) in enumerate(changes,1))
    require(0<len(result)<=32*2**20 and raw!=result,'结果为空、过大或无变化，未写回')
    if mode=='预览':
        return dict(status='预览通过，尚未写入',count=len(changes),sha256=sha256,name=name,details=body[:2400],truncated=len(body)>2400)
    return await reviewed(name,p,stamp,raw,result,mode,body)

async def reviewed(name,p,stamp,raw,result,mode,body,verify_source=None):
    global busy
    require(not busy,'请先处理已有的确认')
    busy=True
    try:
        log,_=start(mode+'文档',name,'电脑弹窗')
        note='跨样式文字按原长度比例分配，已核对正文结构和非正文部件。' if mode=='写回' and p.suffix.lower()=='.docx' else ''
        message=f'PaperLink · {mode}原文件（先加密备份）\n{p}\n请确认 XMind、Word 或 WPS 已关闭此文档。\n{note}\n\n'+body
        deadline=time.monotonic()+90
        try:ok=await asyncio.wait_for(popup(message),90)
        except Exception:
            log('无法确认或超时，未写回');raise
        if not ok or time.monotonic()>=deadline:
            log('未确认或超时，未写回')
            return dict(status='未执行，不要自动重试')
        log('已确认，开始核验')
        try:
            if verify_source:verify_source()
            ticket=commit_edit(name,p,stamp,raw,result,log)
        except Exception:
            log('未完成，请核对文件和已有备份');raise
        state='已'+mode+'并核验'
        try:log(state+'，可撤回编号 '+ticket)
        except OSError:state+='，结果日志写入失败'
        return dict(status=state,name=name,backup_id=ticket,sha256=digest(result))
    finally:busy=False

def manuscript(raw,suffix):
    if suffix not in ('.docx','.md','.txt'):
        import space
        space.validate_bytes(raw,suffix)
        return f'文件 {suffix}，{len(raw):,} 字节，SHA-256 {digest(raw)}'
    if suffix!='.docx':
        text=raw.decode('utf-8-sig')
        require('\0' not in text,'文本编码不适用')
        return text
    from docx import Document
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist()
        require(len(names)<=10000 and len(set(names))==len(names) and sum(f.file_size for f in z.infolist())<=256*2**20,'包过大或有重复部件')
        require(not any(n.lower().startswith('_xmlsignatures/') or n.lower().endswith('vbaproject.bin') for n in names),'跳过带宏或签名的文件')
        if 'word/settings.xml' in names:
            root=ET.fromstring(z.read('word/settings.xml'),ET.XMLParser(resolve_entities=False,no_network=True,load_dtd=False))
            check_settings(root,False)
        require(z.testzip() is None,'文档部件损坏')
    doc=Document(io.BytesIO(raw))
    return '\n'.join(n.text or '' for n in doc.element.body.iter(qn('w:t')))

async def replace_document(target,target_sha256,mode,source,source_sha256,new_text):
    require(mode in ('整稿覆盖','预览'),'未知操作')
    p,stamp,raw=snapshot(target)
    require(digest(raw)==target_sha256,'旧稿已变更，当前摘要 '+digest(raw)+'。请重读并重新预览，未覆盖')
    suffix=p.suffix.lower()
    old=manuscript(raw,suffix)
    verify=None
    if source:
        require(not new_text and source_sha256,'请只指定一份新稿并提供其摘要')
        src,mark,result=snapshot(source)
        require(src!=p and src.suffix.lower()==suffix,'请选择另一份同格式的新稿')
        import space
        space.validate_bytes(result,suffix)
        require(digest(result)==source_sha256,'新稿已变化，请重新读取')
        def verify():
            require(snapshot(source)[:2]==(src,mark),'确认时新稿变化，停止覆盖')
        note=f'整份采用新稿（保留新稿原件）\n{src}\n旧稿中未带入新稿的内容和格式只保存在备份中。'
    else:
        require(suffix in ('.docx','.md','.txt'),'此格式请提供同类型完整新稿')
        require(not source_sha256 and new_text.strip() and len(new_text)<=300000,'请提供完整新稿，最多 30 万字符')
        text=new_text.replace('\r\n','\n').replace('\r','\n')
        if suffix=='.docx':
            result=paper.plain_word(text)
            note='用聊天全文重建 Word，宋体小四、1.5 倍行距。原排版、脚注、插图、批注、表格等不会继承。'
        else:
            newline='\r\n' if '\r\n' in old else '\r' if '\r' in old else '\n'
            result=text.replace('\n',newline).encode('utf-8-sig' if raw.startswith(b'\xef\xbb\xbf') else 'utf8')
            note='用聊天中给出的完整文本替换全部原文。'
    require(result!=raw and 0<len(result)<=32*2**20,'新旧稿相同或新稿大小超限')
    text=manuscript(result,suffix)
    require(text.strip() or (source and suffix=='.docx'),'新稿未检测到正文文字')
    def count(s):return len(''.join(s.split()))
    stats=dict(old_chars=count(old),new_chars=count(text))
    body=note+f"\n正文非空白字符估计 {count(old)} → {count(text)}"
    if suffix not in ('.docx','.md','.txt'):
        body=note+'\n原件 '+old+'\n替换为 '+text
    if suffix=='.docx':
        def summary(data):
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                n=archive.namelist()
                return {k:sum(p.startswith(prefix) for p in n) for k,prefix in [('图片','word/media/'),('附件','word/embeddings/'),('脚注','word/footnotes'),('批注','word/comments.')]}
        before=summary(raw);after=summary(result)
        body+='\n部件数量（旧→新） '+ '，'.join(f'{k} {v}→{after[k]}' for k,v in before.items())
        if any(after[k]<v for k,v in before.items()):body+='\n警告：新稿中的部件数量减少，请核对是否需要保留。'
    if count(text)*2<count(old):body+='\n注意！新稿长度不到旧稿一半，请核对是否误传片段。'
    body+='\n\n新稿预览\n'+(text if len(text)<=1200 else text[:700]+'\n……中间省略……\n'+text[-450:])
    if mode=='预览':return dict(status='仅预览，未覆盖',target=target,preview=body,**stats)
    return await reviewed(target,p,stamp,raw,result,mode,body,verify)


# Per-file consent for a bounded, read-only transfer across stdio sessions.
def seal_cursor(row):
    import base64,win32crypt
    blob=win32crypt.CryptProtectData(json.dumps(row).encode(),'PaperLink read',b'PaperLink/read/v1',None,None,1)
    return base64.urlsafe_b64encode(blob).decode()

def unseal_cursor(token):
    import base64,win32crypt
    require(0<len(token)<4096,'续读凭证长度无效')
    try:
        b=base64.b64decode(token,altchars=b'-_',validate=True)
        return json.loads(win32crypt.CryptUnprotectData(b,b'PaperLink/read/v1',None,None,1)[1])
    except Exception:raise ValueError('续读凭证无效') from None


async def read_original(name,cursor,chunk_size=49152,start_at=0):
    import base64,space
    global busy
    require(1<=chunk_size<=space.BLOCK,'块大小须在1字节至1 MiB')
    p=paper.checked(name)
    def stamp():
        require(paper.checked(name)==p,'授权或路径已变更')
        s=p.stat()
        return [s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns]
    mark=stamp();size=mark[2]
    require(0<size<=space.MAX_FILE,'原件限非空文件，最大8 GiB')
    quiet=(paper.home/'allow-original').is_file()
    binding=digest(json.dumps([str(p),name,mark,quiet]).encode())
    if cursor:
        identity,sha,offset,expiry=unseal_cursor(cursor)
        require(identity==binding and time.time()<expiry and not start_at,'文件版本不符或凭证到期，请核对已接收文件后再确认')
    else:
        require(not busy and 0<=start_at<size,'已有确认进行中或起始位置无效')
        busy=True
        try:
            sha=await asyncio.to_thread(space.filehash,p)
            require(stamp()==mark,'读取期间已变化')
            log,end=start('传输完整原件',name,'本机已启用免确认' if quiet else '电脑弹窗')
            message=f'PaperLink · 发送原件到当前聊天处理环境\n{p}\n{size:,} 字节，从第 {start_at} 字节起\n可能包含隐藏内容、已删修订、元数据及附件。\n同一版本分块续读，每个凭证30分钟有效。'
            try:ok=quiet or await asyncio.wait_for(popup(message),TTL)
            except Exception:
                log('未完成确认');raise
            if not ok or time.monotonic()>=end:
                log('未批准');raise ValueError('未批准，未传输，请勿自动重试')
            log('按授权读取' if quiet else '同意本次传输')
            offset=start_at;signal_pet('read')
        finally:busy=False
    require(not quiet or (paper.home/'allow-original').is_file(),'免确认已关闭')
    require(stamp()==mark and 0<=offset<size,'文件已变化，请停止传输')
    with p.open('rb') as f:
        f.seek(offset);block=f.read(min(chunk_size,size-offset))
    end=offset+len(block)
    require(block and stamp()==mark,'原件已变化或读取失败')
    token=seal_cursor([binding,sha,end,time.time()+1800]) if end<size else ''
    if not token:
        require(await asyncio.to_thread(space.filehash,p)==sha and stamp()==mark,'原件传输期间发生变化，请丢弃接收副本')
        signal_pet('done')
    return dict(size=size,sha256=sha,offset=offset,chunk_b64=base64.b64encode(block).decode(),
        next_cursor=token,chunk_sha256=digest(block),next_offset=end,progress=round(end*100/size,2))
