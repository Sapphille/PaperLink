"""Local-only review UI. No MCP endpoints. No command text accepted in plans."""
from pathlib import Path
import os,sys,hashlib,json,re,time,subprocess,unicodedata
from tkinter import ttk,messagebox,filedialog
import paper
def require(ok,msg):
    if not ok:raise ValueError(msg)
def visible(s):
    require(type(s)==str and 0<len(s)<=500 and all(unicodedata.category(c) not in ('Cc','Cf','Cs','Zl','Zp') for c in s),'名称包含不可见字符或过长')
    return s
def fingerprint(p):
    paper.ordinary(p)
    s=p.lstat()
    require(s.st_ino and s.st_size<=512*1024**2,'文件无编号或超过 512 MiB')
    with p.open('rb') as f:
        digest=hashlib.file_digest(f,'sha256').hexdigest()
    return s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,digest
def recycle(p):
    from win32com.shell import shell
    import pythoncom
    op=pythoncom.CoCreateInstance(shell.CLSID_FileOperation,None,pythoncom.CLSCTX_INPROC_SERVER,shell.IID_IFileOperation)
    item=shell.SHCreateItemFromParsingName(str(p),None,shell.IID_IShellItem)
    op.SetOperationFlags(0x00080000 | 0x40)
    op.DeleteItem(item,None)
    op.PerformOperations()
    require(not op.GetAnyOperationsAborted() and not p.exists(),'系统未完成移除，请检查原位置')
def consent(title,body):
    return messagebox.askyesno('PaperLink  ·  '+title,body+'\n\n只同意本次操作吗？',default='no',icon='warning')
def source(name):
    visible(name)
    p=paper.checked(name)
    require(p.suffix.lower() in paper.exts,'新增格式仅限读取')
    require('/' not in name or (name.startswith('桌面/') and p.is_relative_to(paper.desktop_path())),'仅允许工作区或已授权桌面文件')
    visible(str(p))
    return p
def preparefile(kind,name):
    require(kind in ('删除','迁移'),'未知操作')
    p=source(name);before=fingerprint(p)
    if kind=='删除':
        msg=f'将此文件送入 Windows 回收站\n{p}\n{before[2]:,} 字节\n若系统另行提示永久删除，请取消。'
    else:
        require(name.startswith('桌面/'),'只可从桌面迁往工作区')
        dest=paper.checked(p.name,True)
        visible(str(dest))
        require(not dest.exists() and not dest.is_symlink() and dest!=p,'目标已存在或与原位置相同，未移动')
        msg=f'从\n{p}\n移动到\n{dest}\n{before[2]:,} 字节\n复制并核对内容后，将原件放入回收站。'
    msg+=f"\n内容校验 {before[-1][:12]}"
    def commit():
        require(source(name)==p and fingerprint(p)==before,'原件或授权已变化，请重新核对')
        if kind=='迁移':
            import win32file
            require(paper.checked(p.name,True)==dest,'目标已变化')
            win32file.CopyFile(str(p),str(dest),True)
            require(fingerprint(dest)[-1]==before[-1] and source(name)==p and fingerprint(p)==before,'核验失败，保留原件，请检查副本')
        recycle(p)
        return '已移入回收站。' if kind=='删除' else '迁移完成，已核对副本。'
    return msg,commit
def dofile(kind,name):
    import approval
    return approval.local(kind,name,preparefile(kind,name),consent)
# Fixed PowerShell logic, only exact package identity from a fresh Windows inventory.
QUERY=r"""
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$ErrorActionPreference='Stop'
$apps=@(Get-AppxPackage -PackageTypeFilter Main | Where-Object {
 $_.SignatureKind -eq 'Store' -and !$_.NonRemovable -and !$_.IsFramework -and !$_.IsResourcePackage -and
 $_.InstallLocation -like 'C:\Program Files\WindowsApps\*' -and $_.Name -notmatch '^(Microsoft|Windows)\.'
})
"""
ACTION=r"""
$a=@($apps | Where-Object {$_.PackageFullName -ceq $env:PAPERLINK_PACKAGE})
if ($a.Count -ne 1) {throw 'Package changed'}
$pkg=$a[0].PackageFullName
"""
SCRIPTS={'列表':QUERY+"ConvertTo-Json -InputObject @($apps | ForEach-Object {$_.PackageFullName}) -Compress",
'卸载应用':QUERY+ACTION+"Remove-AppxPackage -Package $pkg -ErrorAction Stop",
'迁移应用':QUERY+ACTION+r"""
$v=Get-AppxVolume -Path 'E:\' -ErrorAction Stop
if (!$v -or $v.IsOffline) {throw 'Destination unsupported'}
Move-AppxPackage -Package $pkg -Volume $v -ErrorAction Stop
"""}
INFO=r"""
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$ErrorActionPreference='Stop'
"""
SCRIPTS['系统状态']=INFO+r"""
$os=Get-CimInstance Win32_OperatingSystem
$cpu=(Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average
$b=Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue | Select-Object -First 1 EstimatedChargeRemaining,BatteryStatus
$p=@(Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 8 ProcessName,@{Name='MiB';Expression={[math]::Round($_.WorkingSet64/1MB)}})
[pscustomobject]@{cpuPercent=$cpu;memoryTotalMiB=[math]::Round($os.TotalVisibleMemorySize/1024);memoryFreeMiB=[math]::Round($os.FreePhysicalMemory/1024);uptimeHours=[math]::Round(((Get-Date)-$os.LastBootUpTime).TotalHours,1);battery=$b;topMemory=$p} | ConvertTo-Json -Depth 4 -Compress
"""
SCRIPTS['安装信息']=INFO+r"""
$paths=@('HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*','HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*','HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*')
$items=@(Get-ItemProperty -Path $paths -ErrorAction SilentlyContinue | Where-Object {$_.DisplayName -and $_.EstimatedSize -gt 0 -and !$_.SystemComponent} | Sort-Object EstimatedSize -Descending | Select-Object -First 40 @{Name='name';Expression={([string]$_.DisplayName).Substring(0,[Math]::Min(100,([string]$_.DisplayName).Length))}},@{Name='MiB';Expression={[Math]::Round($_.EstimatedSize/1024,1)}},@{Name='drive';Expression={if($_.InstallLocation -match '^[A-Za-z]:'){ $_.InstallLocation.Substring(0,2) }else{'?'}}})
ConvertTo-Json -InputObject $items -Depth 3 -Compress
"""
SCRIPTS['目标卷']=INFO+r"""
try {
 $v=Get-AppxVolume -Path 'E:\' -ErrorAction Stop
 if ($v -and !$v.IsOffline) { 'ready' } else { 'unavailable' }
} catch { 'unknown' }
"""
def powershell(action,pkg=''):
    ps=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    result=subprocess.run([str(ps),'-NoProfile','-NonInteractive','-Command',SCRIPTS[action]],
        env=dict(os.environ,PAPERLINK_PACKAGE=pkg),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW)
    require(result.returncode==0,'Windows 拒绝或无法完成操作，请在“安装的应用”核对。未尝试绕过系统限制。')
    return result.stdout.decode('utf-8-sig',errors='replace').strip()
def inventory():
    data=json.loads(powershell('列表') or '[]')
    require(isinstance(data,list),'应用清单异常')
    return sorted(visible(n) for n in data if isinstance(n,str) and re.fullmatch(r'[a-zA-Z0-9._-]{5,250}',n))
def prepareapp(kind,pkg):
    require(kind in ('卸载应用','迁移应用'),'操作无效')
    require(visible(pkg) in inventory(),'当前用户的可选应用列表中没有该包，请核对版本')
    text='卸载当前账户下的此应用，可能同时移除其本地数据，请先备份。' if kind=='卸载应用' else '交由 Windows 尝试将此应用及其应用数据从 C 盘移至 E 盘，请先关闭应用并备份。'
    def commit():
        powershell(kind,pkg)
        return '系统命令完成，请核对 Windows 的安装列表和应用功能。'
    return text+'\n\n'+pkg,commit
def doapp(kind,pkg):
    import approval
    return approval.local(kind,pkg,prepareapp(kind,pkg),consent)
def review(path):
    require(re.fullmatch(r'待确认-[0-9A-Za-z_-]{1,48}\.txt',path.name) and paper.checked(path.name)==path,'只可选择工作区内的待确认文件')
    require(path.stat().st_size<=2048,'提议文件过长')
    data=json.loads(path.read_text(encoding='utf-8-sig'))
    require(type(data)==list and len(data)==2 and all(type(x)==str for x in data),'仅支持一项操作')
    kind,target=data
    if kind in ('删除','迁移'):return dofile(kind,target)
    return doapp(kind,target)
def build(parent,workspace):
    import tkinter as tk
    def show(t):ttk.Label(parent,text=t,wraplength=510).pack(anchor='w',pady=4)
    def line():
        r=ttk.Frame(parent);r.pack(anchor='w',pady=3);return r
    def button(r,label,cb):ttk.Button(r,text=label,command=cb).pack(side='left',padx=3)
    def run(fn):
        try:
            result=fn()
            if result:messagebox.showinfo('PaperLink',result)
        except Exception as e:
            messagebox.showerror('未完成',str(e)[:380]+'\n请检查文件或应用的当前状态。')
    show('每次只处理一个对象。请逐项核对弹窗中的完整路径或应用包名。关闭或拒绝不会批准操作。')
    def chooseplan():
        p=filedialog.askopenfilename(initialdir=workspace,title='选择待确认清单',filetypes=[('单项提议','待确认-*.txt')])
        if p:run(lambda:review(Path(p)))
    button(line(),'选择工作区里的单项提议',chooseplan)
    def choosefile(kind):
        p=filedialog.askopenfilename(initialdir=paper.desktop_path(),title='选择一个已授权的文档')
        if not p:return
        f=Path(p)
        if f.parent==workspace:name=f.name
        elif f.is_relative_to(paper.desktop_path()):name='桌面/'+f.relative_to(paper.desktop_path()).as_posix()
        else:messagebox.showerror('未处理','仅可选择已授权桌面或工作区的文档');return
        run(lambda:dofile(kind,name))
    r=line()
    button(r,'选择文档移入回收站',lambda:choosefile('删除'))
    button(r,'选择桌面文档迁到工作区',lambda:choosefile('迁移'))
    show('商店应用  ·  当前用户 C 盘的部分第三方包。系统可能拒绝迁移，列表不保证可操作。')
    box=tk.Listbox(parent,width=58,height=5,exportselection=False);box.pack(fill='x')
    def fill():
        box.delete(0,'end')
        for n in inventory():box.insert('end',n)
        if not box.size():return '没有符合条件的商店应用。普通软件请使用系统设置。'
    def export_list():
        if not consent('导出应用包名','把可选应用的包全名另存到 ChatGPT 工作区，供聊天中分析。'):return
        names=inventory()
        if not names:return '没有可选的第三方商店应用。'
        return paper.save_new_draft(time.strftime('商店应用-%Y%m%d-%H%M%S.txt'),'\n'.join(names))
    def execute(k):
        if not box.curselection():return '请先刷新并选择一项。'
        result=doapp(k,box.get(box.curselection()[0]));box.delete(0,'end');return result
    r=line()
    button(r,'刷新列表',lambda:run(fill))
    button(r,'迁到 E 盘…',lambda:run(lambda:execute('迁移应用')))
    button(r,'卸载…',lambda:run(lambda:execute('卸载应用')))
    button(r,'导出包名',lambda:run(export_list))
    button(line(),'普通软件  ·  打开系统安装列表',lambda:os.startfile('ms-settings:appsfeatures'))


# Fixed scene builder. All chat data goes into a JSON file, never into code.
SCENE=r'''
import bpy,sys,json,math
from mathutils import Vector
src,dst=sys.argv[sys.argv.index('--')+1:]
with open(src,encoding='utf8') as fp:parts=json.load(fp)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
scene.unit_settings.system='METRIC'
scene.world=bpy.data.worlds.new('Studio')
scene.world.color=(.27,.30,.36)
points=[]
materials={}
for spec in parts:
    kind=spec['kind']
    if kind=='box':bpy.ops.mesh.primitive_cube_add()
    elif kind=='sphere':bpy.ops.mesh.primitive_uv_sphere_add(segments=48,ring_count=24)
    elif kind=='cylinder':bpy.ops.mesh.primitive_cylinder_add(vertices=48)
    elif kind=='cone':bpy.ops.mesh.primitive_cone_add(vertices=48)
    elif kind=='torus':bpy.ops.mesh.primitive_torus_add(major_radius=1,minor_radius=.16,major_segments=64,minor_segments=16)
    elif kind=='mesh':
        mesh=bpy.data.meshes.new(spec['label'])
        mesh.from_pydata(spec['vertices'],[],spec['faces'])
        if mesh.validate():raise ValueError('Invalid mesh')
        mesh.update()
        obj=bpy.data.objects.new(spec['label'],mesh)
        scene.collection.objects.link(obj)
        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        bpy.context.view_layer.objects.active=obj
    else:raise ValueError(kind)
    obj=bpy.context.object
    obj.name=spec['label']
    obj.location=spec['center']
    if kind!='mesh':
        obj.dimensions=spec['size']
        bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    obj.rotation_euler=[math.radians(a) for a in spec['rotation']]
    if kind in ('sphere','torus'):
        for poly in obj.data.polygons:poly.use_smooth=True
    if spec['bevel']:
        mod=obj.modifiers.new('Soft edges','BEVEL')
        mod.width=spec['bevel'];mod.segments=3;mod.use_clamp_overlap=True
    hexcode=spec['color']
    if hexcode not in materials:
        mat=bpy.data.materials.new(hexcode)
        mat.diffuse_color=[(int(hexcode[i:i+2],16)/255)**2.2 for i in (1,3,5)]+[1]
        mat.roughness=.47
        materials[hexcode]=mat
    obj.data.materials.append(materials[hexcode])
    bpy.context.view_layer.update()
    points.extend(obj.matrix_world@Vector(p) for p in obj.bound_box)
lo=Vector([min(p[i] for p in points) for i in range(3)])
hi=Vector([max(p[i] for p in points) for i in range(3)])
center=(lo+hi)*.5
span=max(.1,(hi-lo).length)
def aim(o):o.rotation_euler=(center-o.location).to_track_quat('-Z','Y').to_euler()
bpy.ops.object.camera_add(location=center+Vector((1.6,-2.1,1.35))*span)
cam=bpy.context.object;aim(cam)
cam.data.type='ORTHO';cam.data.ortho_scale=span*1.12
cam.data.clip_start=span*.001;cam.data.clip_end=span*10
scene.camera=cam
scene.render.resolution_x=scene.render.resolution_y=1024
for direction,energy in [((-1,-1,2),145),((1,.8,1.4),85)]:
    bpy.ops.object.light_add(type='AREA',location=center+Vector(direction)*span)
    light=bpy.context.object;aim(light)
    light.data.energy=energy*span*span;light.data.size=span*1.25
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type=='VIEW_3D':
            sp=area.spaces.active
            sp.shading.color_type='MATERIAL'
            sp.region_3d.view_location=center
            sp.region_3d.view_distance=span*1.3
            sp.clip_end=max(1000,span*10)
            sp.overlay.show_extras=False
bpy.ops.object.select_all(action='DESELECT')
if 'FINISHED' not in bpy.ops.wm.save_as_mainfile(filepath=dst,compress=False):
    raise RuntimeError('Save failed')
'''

def scene_spec(items):
    import math
    require(1<=len(items)<=160,'需要 1 至 160 个物体')
    parts=[];budget=0
    for item in items:
        p=item.model_dump()
        visible(p['label'])
        require(len(p['label'].encode())<=60 and re.fullmatch('#[0-9a-fA-F]{6}',p['color']),'请检查名称或颜色')
        for vec in (p['center'],p['rotation'],p['size'],*p['vertices']):
            require(all(math.isfinite(x) and abs(x)<=10000 for x in vec),'数值越界')
        require(min(p['size'])>=.001 and 0<=p['bevel']<=min(p['size'])*.49,'尺寸或倒角无效')
        n=len(p['vertices'])
        budget+=n+sum(map(len,p['faces']))
        require(budget<=30000,'网格过大')
        if p['kind']=='mesh':
            require(n>=3 and p['faces'] and p['size']==(1,1,1),'自定义网格直接使用局部坐标，不填尺寸')
            for face in p['faces']:
                require(3<=len(face)<=32 and len(set(face))==len(face) and min(face)>=0 and max(face)<n,'网格面索引无效')
        else:require(not n and not p['faces'],'仅 mesh 可传顶点和面')
        parts.append(p)
    return json.dumps(parts,ensure_ascii=False,allow_nan=False)

def build_blend(exe,spec):
    import tempfile
    import approval
    with tempfile.TemporaryDirectory(dir=paper.home) as temp:
        root=Path(temp)
        script=root/'scene.py';source=root/'parts.json';file=root/'result.blend'
        script.write_text(SCENE,encoding='utf8')
        source.write_text(spec,encoding='utf8')
        r=subprocess.run([str(exe),'--background','--factory-startup','--disable-autoexec',
            '--python-exit-code','1','--python',str(script),'--',str(source),str(file)],
            cwd=root,env=approval.child_env(),timeout=110,stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        require(r.returncode==0 and file.exists(),'Blender 建模失败，检查版本和模型数据')
        paper.ordinary(file)
        require(64<file.stat().st_size<=128*2**20,'模型输出大小异常')
        data=file.read_bytes()
        require(data.startswith(b'BLENDER'),'模型输出无效')
        return data

async def model(name,items,open_after):
    import approval,asyncio,space
    spec=scene_spec(items)
    dst=space.desktop_file(name,{'.blend'})
    require(not approval.busy,'请先处理已有的确认')
    approval.busy=True
    try:
        exe,key=approval.resolve_apps('软件','Blender')[0]
        log,deadline=approval.start('Blender 建模',name,'电脑弹窗')
        msg=f'PaperLink · Blender 建模\n{exe}\n新建 {len(items)} 个物体，另存到 {dst}（同名自动编号）。\n不读写当前工程。'+('完成后另开窗口显示。' if open_after else '仅生成文件。')
        try:ok=await asyncio.wait_for(approval.popup(msg),approval.TTL)
        except Exception:
            log('确认未完成');raise
        if not ok or time.monotonic()>=deadline:
            log('未批准');return dict(status='未执行，不要自动重试')
        log('已确认，开始核验')
        try:
            require(approval.resolve_apps('软件','Blender')[0]==(exe,key),'授权已变化')
            approval.signal_pet('model')
            raw=await asyncio.to_thread(build_blend,exe,spec)
            require(space.desktop_file(name,{'.blend'})==dst,'桌面已变更')
            result=space.publish_bytes(name,raw,{'.blend'})
        except BaseException:
            log('建模未完成，请检查桌面');raise
        result.update(objects=len(items),opened=False)
        if open_after:
            try:
                out=space.desktop_file(result['name'].split('/',1)[1],{'.blend'})
                paper.ordinary(out)
                require(approval.resolve_apps('软件','Blender')[0]==(exe,key) and space.filehash(out)==result['sha256'],'启动前校验失败')
                approval.spawn(exe,['--factory-startup','--disable-autoexec',str(out)],exe.parent)
                result['opened']=True
            except Exception:result['warning']='已保存，未能请求打开'
        try:log(result['name']+' 已校验')
        except OSError:result['warning_log']='结果写入记录失败'
        return result
    finally:approval.busy=False
