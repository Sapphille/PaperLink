"""PaperLink local updater. No MCP endpoint. Only explicit interactive requests."""
import hashlib,json,os,re,sys,subprocess,shutil,time,tempfile,threading,queue
from pathlib import Path
from tkinter import messagebox,ttk,filedialog
BASE=Path(__file__).resolve().parent
VERSION="7.1.0"
LIVE=('paper.py','panel.py','space.py','approval.py','pl3_actions.py','updater.py')
TEST=('check3.py','probe.py')
LIMIT=1500000
SOURCE='https://raw.githubusercontent.com/Sapphille/PaperLink/main/'
def require(value,why):
    if not value:raise ValueError(why)
def version(v):
    require(isinstance(v,str) and re.fullmatch(r'(?:0|[1-9][0-9]{0,3})(?:\.(?:0|[1-9][0-9]{0,3})){2}',v),'无效版本号')
    return tuple(map(int,v.split('.')))
def download(name,limit):
    import urllib.request as net
    class Direct(net.HTTPRedirectHandler):
        def redirect_request(self,*a,**kw):raise ValueError('更新地址重定向，已停止')
    require(SOURCE and re.fullmatch(r'latest\.json|[0-9a-f]{64}\.plupdate',name),'更新来源未启用')
    uri=SOURCE+name
    for proxies in ({'https':'http://127.1.0.1:10808'},{}):
        try:
            with net.build_opener(net.ProxyHandler(proxies),Direct()).open(uri,timeout=15) as response:
                require(response.geturl()==uri and response.status==200,'更新来源不匹配')
                data=response.read(limit+1)
                require(0<len(data)<=limit,'更新文件过大或为空')
                return data
        except OSError:
            if not proxies:raise
def manifest(raw):
    data=json.loads(raw.decode('utf-8-sig'))
    require(data['product']=='PaperLink','非 PaperLink 更新')
    if version(data['version'])<=version(VERSION):return None
    require(re.fullmatch('[a-f0-9]{64}',data['sha256']),'缺少校验值')
    return data['version'],data['sha256']
def unpack(data,tag,digest):
    require(0<len(data)<=LIMIT and hashlib.sha256(data).hexdigest()==digest,'下载不完整或校验失败')
    obj=json.loads(data.decode('utf8'))
    require(obj['product']=='PaperLink' and obj['version']==tag and version(tag)>version(VERSION),'版本不匹配')
    files=obj['files']
    require(type(files)==dict and set(files)==set(LIVE+TEST),'程序文件清单不符')
    for n,src in files.items():
        require(isinstance(src,str),'无效文件')
        compile(src,n,'exec')
    require(('VERSION="'+tag+'"') in files['updater.py'].splitlines(),'更新器版本不匹配')
    return files
def install(stage,base):
    backup=Path(tempfile.mkdtemp(prefix=time.strftime('Backup-%Y%m%d-%H%M%S-'),dir=base))
    for n in LIVE:
        old=base/n
        require(old.is_file() and not old.is_symlink() and not getattr(old.lstat(),'st_file_attributes',0)&1024,'安装目录异常')
        shutil.copy2(old,backup/n)
    changed=[]
    try:
        for n in LIVE:
            (stage/n).replace(base/n);changed.append(n)
    except Exception:
        for n in reversed(changed):shutil.copy2(backup/n,base/n)
        raise
    return backup
def stage_files(files,t):
    py=BASE/'.venv/Scripts/python.exe'
    for n in LIVE+TEST:(t/n).write_text(files[n],encoding='utf8')
    for n in TEST:
        r=subprocess.run([str(py),'-B','-s',str(t/n)],cwd=t,env=dict(os.environ,PYTHONUTF8='1',PAPERLINK_CHECK_DIR=str(t)),capture_output=True,timeout=120,creationflags=subprocess.CREATE_NO_WINDOW)
        require(r.returncode==0,'新版本自检未通过，保留原程序。')
    for n in LIVE:require((t/n).read_text(encoding='utf8')==files[n],'自检后程序发生变化')
def launch(bg=False):
    subprocess.Popen([str(BASE/'.venv/Scripts/pythonw.exe'),str(BASE/'panel.py')]+(['--background'] if bg else []),cwd=BASE,env=dict(os.environ,PYTHONUTF8='1'))
def switch(t,acquire):
    held=acquire()
    running=held is None
    if running:
        (BASE/'paperlink.stop').touch()
        for _ in range(150):
            time.sleep(.1);held=acquire()
            if held:break
    require(held,'后台未及时停止，未更改程序。请检查后台状态。')
    try:
        with held:
            backup=install(t,BASE)
    finally:
        if running:launch(True)
    return backup
def build(parent,root,acquire):
    ttk.Label(parent,text='PaperLink  '+VERSION+'    ·    一键更新',font=('Microsoft YaHei UI',13,'bold')).pack(anchor='w',pady=8)
    status=ttk.Label(parent,wraplength=480,text='只有你点击同意，本次升级才会开始。连接、目录授权与工作区保持原样。')
    status.pack(anchor='w',pady=10)
    buttons=[]
    def enabled(on):
        for b in buttons:b.configure(state='normal' if on else 'disabled')
        root.protocol('WM_DELETE_WINDOW',root.destroy if on else lambda:None)
    def task(fn,done,msg):
        enabled(False);status.configure(text=msg)
        q=queue.Queue()
        def worker():
            try:q.put((True,fn()))
            except Exception as e:q.put((False,str(e)[:300]))
        def poll():
            if q.empty():root.after(150,poll);return
            good,result=q.get();enabled(True)
            if good:done(result)
            else:status.configure(text='更新未完成，请核对版本及后台状态。\n'+result)
        threading.Thread(target=worker,daemon=True).start();poll()
    def complete(backup):
        status.configure(text='升级已完成。')
        messagebox.showinfo('升级完成','备份位置 '+str(backup)+'\n即将重新打开控制台，请核对连接。')
        launch();root.destroy()
    def offer(info,local=None):
        if info is None:status.configure(text='没有更新的版本。');return
        tag,digest=info
        source='固定 GitHub 地址 '+SOURCE if local is None else '本地文件，请仅使用可信来源的安装包。\n'+str(local[0])
        if not messagebox.askyesno('仅确认本次升级',f'{VERSION} → {tag}\n{source}\nSHA-256\n{digest}\n\n升级包包含可执行的程序代码。将自检、备份、替换程序并恢复原后台运行状态。确定升级吗？',default='no'):
            status.configure(text='已取消。');return
        def run():
            raw=download(digest+'.plupdate',LIMIT) if local is None else local[1]
            files=unpack(raw,tag,digest)
            with tempfile.TemporaryDirectory(dir=BASE) as temp:
                path=Path(temp);stage_files(files,path)
                return switch(path,acquire)
        task(run,complete,'正在校验、自检并备份，请勿关闭电脑…')
    def local():
        f=filedialog.askopenfilename(title='选择可信的 PaperLink 更新包',filetypes=[('PaperLink','*.plupdate')])
        if not f:return
        with open(f,'rb') as fp:raw=fp.read(LIMIT+1)
        require(len(raw)<=LIMIT,'文件过大')
        tag=json.loads(raw.decode('utf8'))['version']
        digest=hashlib.sha256(raw).hexdigest()
        unpack(raw,tag,digest)
        offer((tag,digest),(f,raw))
    def button(title,fn):
        b=ttk.Button(parent,text=title,command=fn);b.pack(anchor='w',pady=5);buttons.append(b)
    if SOURCE:
        def check():task(lambda:manifest(download('latest.json',4096)),offer,'正在检查版本…')
        button('重新检查更新',check)
        checked=False
        def opened(event):
            nonlocal checked
            if not checked and parent.master.select()==str(parent):
                checked=True
                check()
        parent.master.bind('<<NotebookTabChanged>>',opened,add='+')
        ttk.Label(parent,text='更新来源  '+SOURCE,wraplength=460).pack(anchor='w')
    button('选择本地更新包…',local)
    ttk.Label(parent,text='安装前自动备份程序文件。替换中途失败时尝试恢复旧文件。不会自动安装任何更新。',wraplength=460).pack(anchor='w',pady=10)
