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
async def popup(message):
    if os.name!='nt':return False
    env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','USERPROFILE','LOCALAPPDATA','APPDATA')}
    proc=await asyncio.create_subprocess_exec(sys.executable,'-I','-B','-c',DIALOG,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=env,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        out,_=await proc.communicate(message.encode('utf8'))
        return proc.returncode==0 and out==b'once'
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
DIALOG=r"""
import tkinter as tk,sys
from tkinter import ttk
msg=sys.stdin.buffer.read().decode('utf8')
w=tk.Tk()
w.title('PaperLink 5.0  ·  单次确认')
w.attributes('-topmost',True)
frame=ttk.Frame(w,padding=20);frame.pack(fill='both',expand=True)
ttk.Label(frame,text='请核对这一项操作',font=('Microsoft YaHei',14,'bold')).pack(anchor='w')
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
def spawn(exe,args,folder):
    env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','SYSTEMDRIVE','WINDIR','PATH','TEMP','TMP','USERPROFILE','LOCALAPPDATA','APPDATA','PROGRAMDATA','PUBLIC','HOMEDRIVE','HOMEPATH','PROGRAMFILES','PROGRAMFILES(X86)','COMMONPROGRAMFILES','PROGRAMW6432','USERNAME','COMPUTERNAME','USERDOMAIN','LANG','OS','PROCESSOR_ARCHITECTURE','NUMBER_OF_PROCESSORS'}}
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
    def locate():
        if kind in ('工作区','桌面'):
            ops.require(target=='','目标留空')
            return paper.checked(('桌面/' if kind=='桌面' else '')+'location.txt',True).parent,None
        ops.require(kind in ('文档','所在文件夹'),'未知请求')
        p=paper.checked(target)
        if kind=='文档':return p,ops.fingerprint(p)
        return p.parent,None
    before=locate()
    def run():
        ops.require(locate()==before,'对象或授权已变化')
        os.startfile(str(before[0]))
        return '已提交打开请求。'
    return ops.visible(str(before[0]))+('\n请仅打开可信文档。' if kind=='文档' else ''),run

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
    ttk.Button(line,text='添加或重新登记软件',command=add).pack(side='left')
    ttk.Button(line,text='取消选中授权',command=remove).pack(side='left',padx=8)
    ttk.Label(page,text='先勾选需要加入的组合，再添加软件。夏彦选择 pet.exe。软件升级后如校验变化，请重新登记。',wraplength=490).pack(anchor='w',pady=10)
    show()
