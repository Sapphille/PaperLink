from pathlib import Path
import os,time,shutil,stat

def scan(p,deadline):
    stack=[p]; size=large=old=miss=0; cutoff=time.time()-30*86400
    while stack:
        if time.monotonic()>deadline: return size,large,old,miss,True
        folder=stack.pop()
        try:
            if getattr(folder.lstat(),'st_file_attributes',0)&1024 or folder.is_symlink():
                miss+=1; continue
            with os.scandir(folder) as entries:
                for item in entries:
                    if time.monotonic()>deadline: return size,large,old,miss,True
                    try:
                        s=os.stat(item.path,follow_symlinks=False)
                        if getattr(s,'st_file_attributes',0)&0x401400 or item.is_symlink(): miss+=1; continue
                        if stat.S_ISDIR(s.st_mode): stack.append(Path(item.path))
                        elif stat.S_ISREG(s.st_mode) and s.st_nlink==1:
                            size+=s.st_size
                            if s.st_size>=100*1024**2: large+=1
                            if s.st_mtime<cutoff: old+=s.st_size
                    except OSError: miss+=1
        except OSError: miss+=1
    return size,large,old,miss,False

def report(desktop,docs,downloads):
    local=Path(os.environ['LOCALAPPDATA'])
    drive='C:/'
    total,used,free=shutil.disk_usage(drive)
    lines=[time.strftime('%Y-%m-%d %H:%M'),'C 盘容量 %.1f GiB，可用 %.1f GiB'%(total/2**30,free/2**30),
        '仅抽查当前用户的常见目录。逻辑大小可能重复或与实际占用不同，不能直接相加。','未读取正文，未删除。旧文件和大文件也可能重要。']
    for n,p in [('用户临时目录',local/'Temp'),('pip 缓存',local/'pip/Cache'),('崩溃转储',local/'CrashDumps'),
                ('下载',downloads),('桌面',desktop),('文档',docs),('图片',Path.home()/'Pictures'),('视频',Path.home()/'Videos')]:
        if not p.exists() or p.drive.upper()!='C:' or p.resolve().drive.upper()!='C:' or p.parent==p:
            lines.append(n+'  不在 C 盘或不可用');continue
        size,large,old,miss,partial=scan(p,time.monotonic()+5)
        lines.append(f'{n}  {size/2**20:.1f} MiB，至少100 MiB的文件 {large} 个，30天未修改 {old/2**20:.1f} MiB，跳过 {miss} 项'+('（限时，部分统计）' if partial else ''))
    lines+=['先在 Windows 存储设置查看临时文件分类。下载、回收站、以前的 Windows 安装请单独核对，避免丢失资料或回退能力。']
    return '\n'.join(lines)

def drives():
    import ctypes
    data={}
    for drive in ('C:/','D:/','E:/'):
        try:
            if ctypes.windll.kernel32.GetDriveTypeW(drive)!=3:continue
            total,used,free=shutil.disk_usage(drive)
            data[drive[0]]=dict(total_GiB=round(total/2**30,2),free_GiB=round(free/2**30,2),free_bytes=free)
        except OSError:continue
    return data

def scan_c():
    local=Path(os.environ['LOCALAPPDATA'])
    roam=Path(os.environ['APPDATA'])
    dirs=[('用户临时文件',local/'Temp'),('pip缓存',local/'pip/Cache'),('崩溃报告',local/'CrashDumps')]
    dirs.extend(('Local/'+n,local/n) for n in ['Doubao','NetEase','Google/Chrome','Microsoft/Edge','JianyingPro','Programs','OpenAI','Packages','QuarkCloudDrive','Steam'])
    dirs.extend(('Roaming/'+n,roam/n) for n in ['kingsoft','Tencent','Xmind','Notion','KuGou8','baidunetdisk','bilibili'])
    dirs.extend((n,Path('C:/Program Files')/n) for n in ['Adobe','Microsoft Office','Blender Foundation'])
    end=time.monotonic()+18
    stats=[];skip=[]
    for name,p in dirs:
        try:
            if time.monotonic()>=end or p.drive.upper()!='C:' or p.resolve(strict=True)!=p or any(getattr(d.lstat(),'st_file_attributes',0)&1024 for d in (p,*p.parents)):
                skip.append(name);continue
            size,large,old,miss,partial=scan(p,min(end,time.monotonic()+1.2))
            stats.append(dict(category=name,MiB=round(size/2**20,1),over100MiB=large,skipped=miss,partial=partial))
        except (OSError,RuntimeError):skip.append(name)
    return dict(drives=drives(),categories=sorted(stats,key=lambda x:-x['MiB']),unavailable=skip,note='仅抽样统计固定目录，逻辑大小不等于能释放的空间。不要整目录搬迁应用数据。')

def diagnostics(section):
    import pl3_actions as ops,json
    if section=='磁盘':return {'drives':drives()}
    if section=='C盘扫描':return scan_c()
    if section=='迁移候选':
        return dict(packages=ops.inventory(),drives=drives(),E_appx_volume=ops.powershell('目标卷'),note='仅当前用户 C 盘的部分第三方商店包。Windows 最终决定是否可迁至 E 盘，不能保证成功。')
    if section not in ('系统状态','安装信息'):raise ValueError('未知查询')
    return {'data':json.loads(ops.powershell(section))}

