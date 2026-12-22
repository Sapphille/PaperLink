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



# Byte delivery. Transfer storage is independent of MCP connection lifetimes.
import hashlib,base64,io,zipfile,re,tempfile
from contextlib import contextmanager
MiB=1<<20
OFFICE={'.docx':'word/document.xml','.xlsx':'xl/workbook.xml','.pptx':'ppt/presentation.xml'}
DELIVERY=set(OFFICE)|{'.xmind','.pdf','.png','.jpg','.jpeg','.txt','.md'}

def desktop_file(name,formats):
    import paper
    paper.component(name)
    if len(name)>145 or Path(name).suffix.lower() not in formats:
        raise ValueError('不支持此文件名或格式')
    for label,folder,_ in paper.roots():
        if label=='桌面' and folder==paper.desktop_path():
            return paper.validroot(folder)/name
    raise ValueError('请在授权目录添加我的桌面')


import posixpath,codecs
from urllib.parse import unquote
from lxml import etree as ET
MEDIA=set('.gif .bmp .webp .tif .tiff .mp3 .wav .m4a .aac .flac .ogg .mp4 .mov .webm .mkv .avi'.split())
TEXT={'.txt','.md','.csv','.tsv','.srt','.vtt','.bib'}
DELIVERY |= MEDIA|TEXT|{'.zip','.epub','.odt','.ods','.odp'}
MAX_FILE=8*1024*MiB
BLOCK=MiB
MAX_OFFICE=256*MiB
MAX_ZIP=2048*MiB
def require(cond,why):
    if not cond:raise ValueError(why)

def archive_entries(z,limit=MAX_ZIP):
    import paper
    seen=set();total=0
    require(0<len(z.infolist())<=10000,'压缩包为空或超过一万项')
    for e in z.infolist():
        name=e.filename.rstrip('/')
        require('\\' not in e.orig_filename and e.orig_filename==e.filename and name and '\\' not in name and len(name.split('/'))<=12,'压缩包路径异常')
        for part in name.split('/'):
            if part!='.rels' or limit!=MAX_OFFICE:paper.component(part)
        require(not e.flag_bits&1 and stat.S_IFMT(e.external_attr>>16) in (0,stat.S_IFREG,stat.S_IFDIR),'不接受加密、链接或设备文件')
        require(name.casefold() not in seen,'压缩包内重名')
        seen.add(name.casefold())
        total+=e.file_size
        require(total<=limit,'解压后的合计容量超过限制')
        if not e.is_dir():yield e

def xml_root(b):
    root=ET.fromstring(b,ET.XMLParser(resolve_entities=False,no_network=True,load_dtd=False))
    require(not root.getroottree().docinfo.doctype,'拒绝含 DTD 的 XML')
    return root

def office(source,ext,depth=0,budget=None):
    """Accept only internal typed OOXML packages or plain PDF. Never activate an object."""
    require(depth<=3,'内嵌附件超过三层')
    if budget is None:budget=[MAX_OFFICE]
    with zipfile.ZipFile(source) as z:
        names=set(z.namelist())
        require({OFFICE[ext],'[Content_Types].xml'}<=names,'Office 格式与扩展名不一致')
        links={};objects=[];embedded=set()
        for e in archive_entries(z,MAX_OFFICE):
            budget[0]-=e.file_size
            require(budget[0]>=0,'Office 含附件解压后超过256 MiB')
            name=e.filename;n=unquote(name).lower()
            require(not any(x in n for x in ('vbaproject','activex/','macrosheets/','_xmlsignatures/')),'含宏、控件或数字签名')
            if '/embeddings/' in n:
                child=Path(n).suffix
                require(child in OFFICE or child=='.pdf','仅支持独立的 Office 或 PDF 附件，不接收不透明 OLE 二进制包')
                embedded.add(name)
                payload=z.read(e)
                if child=='.pdf':
                    validate_bytes(payload,child)
                    require(not re.search(rb'/(?:JS|JavaScript|Launch|OpenAction|EmbeddedFile)\b',payload,re.I),'附件 PDF 含动作或嵌套内容')
                else:office(io.BytesIO(payload),child,depth+1,budget)
                continue
            if re.fullmatch(r'(word|xl|ppt)/printersettings/printersettings\d+\.bin',n):continue
            require(not n.endswith(('.exe','.dll','.cmd','.bat','.vbs','.lnk','.ps1','.msi','.hta','.js','.bin')),'含无法核对的二进制部件')
            if not n.endswith(('.xml','.rels','.vml')):continue
            require(e.file_size<=64*MiB,'XML 单部件超过64 MiB')
            b=z.read(e);low=b.replace(b'\0',b'').lower()
            require(b'<!doctype' not in low,'不接受 DTD')
            if n.endswith('.rels') or n=='[content_types].xml':
                require(not any(x in low for x in (b'macroenabled',b'vbaproject',b'activex',b'macrosheet',b'attachedtemplate')),'检测到宏、控件或外部模板')
            if b'ddeauto' in low or b'ddelink' in low:
                require(not re.search(rb'<(?:[a-z0-9]+:)?ddelink\b|(?:instrtext|instr=)[^<]*ddeauto',low),'检测到自动更新域')
            if n.endswith('.rels'):
                base=posixpath.dirname(posixpath.dirname(name))
                owner=posixpath.join(base,posixpath.basename(name)[:-5])
                for rel in xml_root(b):
                    typ=rel.get('Type','').lower().split('/')[-1]
                    if typ not in ('package','oleobject'):continue
                    target=unquote(rel.get('Target',''))
                    path=posixpath.normpath(posixpath.join(base,target)).lstrip('/')
                    key=(owner,rel.get('Id'))
                    require(rel.get('TargetMode','Internal')=='Internal' and path in names and '/embeddings/' in path.lower() and key not in links,'附件关系缺失、重复或链接到外部')
                    links[key]=path
            elif b'oleobject' in low:
                for node in xml_root(b).iter():
                    if not isinstance(node.tag,str) or ET.QName(node).localname.lower()!='oleobject':continue
                    a={ET.QName(k).localname.lower():v for k,v in node.attrib.items()}
                    require(a.get('type','embed').lower()=='embed' and 'link' not in a and a.get('autoupdate','0').lower() in ('0','false'),'不允许链接或自动更新对象')
                    objects.append(((name,a.get('id')),a.get('progid','').lower()))
        require(embedded==set(links.values()),'附件缺少有效引用')
        allowed={'.xlsx':('excel.sheet.12',),'.docx':('word.document.12',),'.pptx':('powerpoint.show.12',),'.pdf':('acroexch.document','acroexch.document.dc','acroexch.document.11')}
        for key,prog in objects:
            require(prog in allowed.get(Path(links.get(key,'')).suffix.lower(),()),'内嵌对象类型与附件不符')
        require(z.testzip() is None,'Office 压缩部件损坏')

def validate_stream(f,ext,size):
    require(0<size<=MAX_FILE and ext in DELIVERY,'格式不支持或超过8 GiB')
    f.seek(0);head=f.read(64);f.seek(max(0,size-1024));tail=f.read();f.seek(0)
    if ext in OFFICE:
        require(head.startswith(b'PK\x03\x04'),'不是标准 Office 压缩文档，检查加密状态')
        office(f,ext)
    elif ext in TEXT:
        decoder=codecs.getincrementaldecoder('utf8')()
        for b in iter(lambda:f.read(MiB),b''):
            require(b'\0' not in b,'文字文件含空字节');decoder.decode(b)
        decoder.decode(b'',final=True)
    elif ext=='.xmind':
        require(size<=32*MiB and head.startswith(b'PK\x03\x04'),'导图限32 MiB 标准 ZIP')
        with zipfile.ZipFile(f) as z:check_map(z)
    elif ext=='.zip':
        with zipfile.ZipFile(f) as z:
            for e in archive_entries(z):
                suffix=Path(e.filename).suffix.lower()
                require(suffix in DELIVERY-{'.zip'},'ZIP 内存在不支持的文件或嵌套 ZIP')
                with z.open(e) as child:validate_stream(child,suffix,e.file_size)
            require(z.testzip() is None,'ZIP 校验失败')
    elif ext in ('.odt','.ods','.odp','.epub'):
        with zipfile.ZipFile(f) as z:
            entries=list(archive_entries(z,MAX_OFFICE))
            mime={'.odt':'text','.ods':'spreadsheet','.odp':'presentation'}
            expected='application/epub+zip' if ext=='.epub' else 'application/vnd.oasis.opendocument.'+mime[ext]
            require(z.read('mimetype').decode().strip()==expected,'文件类型不符')
            for e in entries:
                require(not e.filename.lower().startswith(('basic/','scripts/')) and not e.filename.lower().endswith(('.js','.exe','.dll','.vbs','.cmd','.bat')),'拒绝含脚本的电子书或办公包')
            require(z.testzip() is None,'压缩部件损坏')
    else:
        signatures={'.png':head.startswith(b'\x89PNG\r\n\x1a\n') and tail.endswith(b'IEND\xaeB\x60\x82'),
            '.pdf':head.startswith(b'%PDF-') and b'%%EOF' in tail,
            '.gif':head.startswith((b'GIF87a',b'GIF89a')),'.bmp':head.startswith(b'BM'),
            '.flac':head.startswith(b'fLaC'),'.ogg':head.startswith(b'OggS'),
            '.mp3':head.startswith(b'ID3') or head[:2] in (b'\xff\xfb',b'\xff\xf3',b'\xff\xf2'),
            '.aac':head.startswith((b'\xff\xf1',b'\xff\xf9'))}
        for k in ['.jpg','.jpeg']:signatures[k]=head.startswith(b'\xff\xd8\xff') and tail.endswith(b'\xff\xd9')
        for k in ['.tiff','.tif']:signatures[k]=head.startswith((b'II*\0',b'MM\0*'))
        for k,magic in [('.webp',b'WEBP'),('.wav',b'WAVE'),('.avi',b'AVI ')]:signatures[k]=head[:4]==b'RIFF' and head[8:12]==magic
        for k in ['.mp4','.m4a','.mov']:signatures[k]=head[4:8]==b'ftyp'
        for k in ['.webm','.mkv']:signatures[k]=head.startswith(b'\x1aE\xdf\xa3')
        require(signatures.get(ext),'文件头或结尾不符合 '+ext)
    f.seek(0)

def validate_bytes(data,ext):validate_stream(io.BytesIO(data),ext,len(data))

def filehash(p):
    with p.open('rb') as fp:return hashlib.file_digest(fp,'sha256').hexdigest()

def publish_bytes(name,data,formats):
    import paper
    p=desktop_file(name,formats)
    sha=hashlib.sha256(data).hexdigest()
    fp=tempfile.NamedTemporaryFile(dir=p.parent,prefix='PL-',suffix='.tmp',delete=False)
    tmp=Path(fp.name)
    try:
        with fp:
            fp.write(data);fp.flush();os.fsync(fp.fileno())
        if filehash(tmp)!=sha:raise ValueError('落盘校验失败')
        for i in range(1,1001):
            dst=desktop_file(name if i==1 else f'{p.stem} ({i}){p.suffix}',formats)
            if dst.parent!=tmp.parent:raise ValueError('桌面已变更')
            try:
                if os.name=='nt':tmp.rename(dst)
                else:os.link(tmp,dst);tmp.unlink()
            except FileExistsError:
                paper.ordinary(dst)
                if dst.stat().st_size==len(data) and filehash(dst)==sha:break
                continue
            break
        else:raise ValueError('同名过多')
        paper.ordinary(dst)
        if filehash(dst)!=sha:raise ValueError('校验失败，请检查桌面文件')
        return dict(status='已校验',name='桌面/'+dst.name,bytes=len(data),sha256=sha)
    finally:tmp.unlink(missing_ok=True)

@contextmanager
def delivery_lock(root):
    import paper
    root.mkdir(exist_ok=True)
    paper.ordinary(root,True)
    path=root/'transfer.lock'
    if os.path.lexists(path):paper.ordinary(path)
    with path.open('a+b') as lock:
        lock.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def destination(name,directory=False):
    import paper
    parts=name.split('/')
    for item in parts:paper.component(item)
    require(len(parts)<=10,'子目录超过8层')
    label=parts.pop(0) if len(parts)>1 else ''
    require(label in ('','工作区','桌面'),'只允许桌面或工作区')
    for alias,folder,deep in paper.roots():
        if alias!=('' if label=='工作区' else label):continue
        if alias:require(folder==paper.desktop_path(),'桌面授权路径不符')
        require(len(parts)==1 or deep,'请先授权包含子目录')
        parent=paper.validroot(folder)
        for item in parts[:-1]:
            parent=parent/item;paper.ordinary(parent,True)
            require(parent.resolve()==parent,'拒绝重定向目录')
        target=parent/parts[-1]
        require(not paper.home.is_relative_to(target),'不能操作程序目录')
        if directory:paper.ordinary(target,True)
        return target
    raise ValueError('目录未授权')

def new_target(name):
    full=name if name.startswith(('桌面/','工作区/')) else '桌面/'+name
    p=destination(full)
    if full.count('/')>1:
        import paper
        require((paper.home/'allow-subdelivery').is_file(),'请在授权目录勾选允许向桌面子目录直接交付，或先存桌面再确认移动')
    require(p.suffix.lower() in DELIVERY and len(p.name)<=200,'不支持的交付格式或文件名超过200字')
    return full,p

def publish_part(full,target,part,size,sha):
    import paper
    require(filehash(part)==sha and part.stat().st_size==size,'总校验失败，请检查源文件并重新传输')
    with part.open('rb') as fp:validate_stream(fp,target.suffix.lower(),size)
    stage=part
    try:
        if target.parent.stat().st_dev!=part.stat().st_dev:
            require(shutil.disk_usage(target.parent).free>size+32*MiB,'目标盘空间不足，请腾出文件大小另加32 MiB')
            with tempfile.NamedTemporaryFile(dir=target.parent,delete=False,suffix='.tmp') as temp:
                stage=Path(temp.name)
                with part.open('rb') as fp:shutil.copyfileobj(fp,temp,MiB)
                temp.flush();os.fsync(temp.fileno())
            require(filehash(stage)==sha,'跨盘复制校验失败，暂存仍保留')
        for i in range(1,1001):
            name=full if i==1 else full.rsplit('/',1)[0]+'/'+target.stem+' ('+str(i)+')'+target.suffix
            _,dst=new_target(name)
            require(dst.parent==target.parent,'目标授权已变化')
            try:
                if os.name=='nt':stage.rename(dst)
                else:os.link(stage,dst);stage.unlink()
            except FileExistsError:
                paper.ordinary(dst)
                if dst.stat().st_size==size and filehash(dst)==sha:break
                continue
            break
        else:raise ValueError('同名文件过多')
        paper.ordinary(dst)
        require(filehash(dst)==sha,'写入后文件发生变化，请核对')
        return dict(name=name,status='已校验',bytes=size,sha256=sha,progress=100)
    finally:
        if stage!=part:stage.unlink(missing_ok=True)

def deliver(name,sha256,size,offset,chunk_b64):
    import paper
    full,target=new_target(name)
    require(re.fullmatch('[0-9a-f]{64}',sha256) and 0<size<=MAX_FILE and -1<=offset<=size,'检查摘要、偏移和文件大小（上限8 GiB）')
    require(len(chunk_b64)<=1398104,'单块最多1 MiB')
    block=base64.b64decode(chunk_b64,validate=True)
    query=offset==-1 and not block
    require(query or (offset>=0 and len(block)<=BLOCK and offset+len(block)<=size and (block or offset==size)),'分块长度或位置无效')
    root=paper.home/'incoming-v1'
    key=hashlib.sha256(f'{target}\n{sha256}\n{size}'.encode()).hexdigest()
    part=root/(key+'.part')
    with delivery_lock(root):
        total=count=0
        for f in root.glob('*.part'):
            if not re.fullmatch(r'[0-9a-f]{64}\.part',f.name):continue
            paper.ordinary(f)
            if time.time()-f.stat().st_mtime>86400:f.unlink();continue
            total+=f.stat().st_size;count+=1
        if os.path.lexists(part):paper.ordinary(part)
        current=part.stat().st_size if part.exists() else 0
        if not query:
            if offset<current:
                with part.open('rb') as f:
                    f.seek(offset)
                    require(f.read(len(block))==block,'重发块与暂存不一致，请核对原件')
            else:
                require(offset==current,'分块不连续，请查询续传位置')
                if block:
                    require(total+len(block)<=2*MAX_FILE and (current or count<24),'暂存已满，24小时后清理闲置传输')
                    require(shutil.disk_usage(root).free>=size-current+32*MiB,'暂存盘空间不足')
                    with part.open('ab' if current else 'xb') as fp:
                        try:
                            fp.write(block);fp.flush()
                            if current+len(block)==size:os.fsync(fp.fileno())
                        except OSError:fp.truncate(current);raise
                    current+=len(block)
        if query and not current and target.is_file():
            paper.ordinary(target)
            if target.stat().st_size==size and filehash(target)==sha256:
                return dict(status='已校验',name=full,sha256=sha256,bytes=size,progress=100)
        if query or current<size:
            return dict(next_offset=current,bytes=current,size=size,progress=round(100*current/size,2),remaining=size-current)
        try:result=publish_part(full,target,part,size,sha256)
        except (ValueError,zipfile.BadZipFile,ET.XMLSyntaxError,KeyError):
            part.unlink(missing_ok=True);raise
        part.unlink(missing_ok=True)
        return result

# DOCX review views use local ZIP entries only. No field evaluation or external loads.
def word_lines(source,view):
    import json
    from lxml import etree as ET
    import re
    def key(el):return el.tag.rsplit('}',1)[-1] if isinstance(el.tag,str) else ''
    def attrs(el):return {k.rsplit('}',1)[-1]:v for k,v in el.attrib.items()}
    def parse(part):
        b=z.read(part)
        if len(b)>32*1024**2:raise ValueError('文档部件过大')
        root=ET.fromstring(b,parser=ET.XMLParser(resolve_entities=False,no_network=True,load_dtd=False))
        if root.getroottree().docinfo.doctype:raise ValueError('不支持外部文档类型')
        return root
    def chars(el):
        k=key(el)
        if k in ('t','delText','delInstrText'):return el.text or ''
        return {'tab':'\t','br':'\n','cr':'\n'}.get(k,'')
    def body(el):
        return ''.join('\n' if key(e)=='p' else chars(e) for e in el.iter()).strip('\n')
    def emit(**row):return json.dumps(row,ensure_ascii=False)
    with zipfile.ZipFile(source) as z:
        names=z.namelist()
        if len(names)>4096 or len(set(names))!=len(names) or sum(e.file_size for e in z.infolist())>96*1024**2:
            raise ValueError('文档部件重复或过大')
        parts=['word/document.xml']+[n for n in names if re.fullmatch(r'word/(?:header\d*|footer\d*|footnotes|endnotes)\.xml',n)]
        if view=='批注':
            anchors={};replies={};ids={};comments=[]
            for n in names:
                if re.fullmatch(r'word/comments\d*\.xml',n):
                    for c in parse(n):
                        if key(c)!='comment':continue
                        a=attrs(c);cid=a.get('id','')
                        para=[attrs(p).get('paraId') for p in c.iter() if key(p)=='p']
                        for i in para:
                            if i:ids[i]=cid
                        comments.append((cid,a,para,body(c)))
                elif n=='word/commentsExtended.xml':
                    for e in parse(n):
                        a=attrs(e)
                        if 'paraId' in a:replies[a['paraId']]=a
            if not comments:
                yield '未发现可解析的标准 Word 批注。';return
            for n in parts:
                buf=[];pos=pn=0;starts={}
                for e in parse(n).iter():
                    k=key(e)
                    if k=='p':pn+=1;buf.append('\n');pos+=1
                    if k in ('commentRangeStart','commentRangeEnd','commentReference'):
                        cid=attrs(e).get('id','')
                        if k=='commentRangeStart':starts[cid]=(pos,pn)
                        elif k=='commentRangeEnd' and cid in starts:
                            start,num=starts.pop(cid)
                            anchors[cid]=(n,num,pn,start,pos,buf)
                        elif k=='commentReference':anchors.setdefault(cid,(n,pn,pn,pos,pos,buf))
                    t=chars(e)
                    if t:buf.append(t);pos+=len(t)
                buf[:]=[''.join(buf)]
            for cid,a,para,text in comments:
                extra=next((replies[i] for i in reversed(para) if i in replies),{})
                parent=ids.get(extra.get('paraIdParent'))
                loc=anchors.get(cid) or anchors.get(parent)
                ref=None
                if loc:
                    n,first,last,start,end,buf=loc
                    ref=dict(part=n,paragraph=[first,last],quote=buf[0][start:min(end,start+3000)],truncated=end-start>3000,
                             before=buf[0][max(0,start-45):start],after=buf[0][end:end+45])
                yield emit(id=cid,author=a.get('author'),date=a.get('date'),reply_to=parent,done=extra.get('done'),anchor=ref,comment=text)
            return
        if view=='格式':
            for n in ('word/styles.xml','word/numbering.xml'):
                if n in names:
                    for e in parse(n):
                        yield emit(part=n,xml=ET.tostring(e,encoding='unicode',with_tail=False))
        for n in parts:
            pn=0
            for e in parse(n).iter():
                k=key(e)
                if k=='p':pn+=1
                if view=='修订' and (k in ('ins','del','moveFrom','moveTo') or k.endswith('PrChange')):
                    yield emit(part=n,paragraph=pn,change=k,info=attrs(e),text=body(e))
                if view=='附文' and (k in ('footnote','endnote','txbxContent','oMath') or k=='p' and n.startswith(('word/header','word/footer'))):
                    if attrs(e).get('type') in ('separator','continuationSeparator'):continue
                    yield emit(part=n,paragraph=pn,kind=k,id=attrs(e).get('id'),text=body(e))
                if view=='格式' and k in ('p','sectPr','tblPr','tcPr','trPr'):
                    yield emit(part=n,paragraph=pn,xml=ET.tostring(e,encoding='unicode',with_tail=False))

def slides(p):
    import posixpath
    from lxml import etree as ET
    with zipfile.ZipFile(p) as z:
        def parse(n):
            root=ET.fromstring(z.read(n),parser=ET.XMLParser(resolve_entities=False,no_network=True,load_dtd=False))
            if root.getroottree().docinfo.doctype:raise ValueError('不支持外部文档类型')
            return root
        links={e.get('Id'):posixpath.normpath(posixpath.join('ppt',e.get('Target',''))).lstrip('/')
               for e in parse('ppt/_rels/presentation.xml.rels')
               if e.get('Type','').endswith('/slide') and e.get('TargetMode')!='External'}
        for i,item in enumerate(parse('ppt/presentation.xml').findall('./{*}sldIdLst/{*}sldId'),1):
            n=links[next(v for k,v in item.attrib.items() if k.endswith('}id'))]
            if not n.startswith('ppt/slides/'):raise ValueError('幻灯片路径无效')
            root=parse(n)
            yield f'【第{i}张】'+('（隐藏）' if root.get('show') in ('false','0') else '')
            for para in root.iterfind('.//{*}p'):
                yield ''.join(t.text or '' for t in para.iterfind('.//{*}t'))
            if root.find('.//{*}pic') is not None:yield '【含图片，查看画面请读取原件】'

# XMind archives stay local. Never extract members or follow links.
def map_content(z):
    import json
    parts={e.filename:e for e in archive_entries(z,96*MiB)}
    key='content.json' if 'content.json' in parts else 'content.xml'
    require(key in parts and parts[key].file_size<=12*MiB,'缺少导图正文或正文超过 12 MiB')
    data=z.read(key)
    if key=='content.xml':
        root=xml_root(data)
        require(ET.QName(root).localname=='xmap-content','旧版导图结构异常')
        return root
    def unique(pairs):
        obj=dict(pairs)
        require(len(obj)==len(pairs),'导图含重复字段')
        return obj
    sheets=json.loads(data.decode('utf-8-sig'),object_pairs_hook=unique)
    require(isinstance(sheets,list) and sheets,'缺少画布')
    return sheets

def map_rows(sheets):
    legacy=not isinstance(sheets,list)
    def title(node):
        value=node.findtext('{*}title','') if legacy else node.get('title','')
        require(isinstance(value,str),'标题格式异常')
        return value
    def visit(node,depth,kind):
        require(depth<=96 and (legacy or isinstance(node,dict)),'主题结构异常或层级过深')
        if legacy:
            note=node.findtext('{*}notes/{*}plain','')
            groups=((g.get('type','attached'),g.findall('{*}topic')) for g in node.findall('{*}children/{*}topics'))
        else:
            note=((node.get('notes') or {}).get('plain') or {}).get('content','')
            groups=(node.get('children') or {}).items()
        yield depth,kind,title(node),note,node
        for category,topics in groups:
            require(isinstance(topics,list),'子主题格式异常')
            for child in topics:
                yield from visit(child,depth+1,category)
    for sheet in sheets.findall('{*}sheet') if legacy else sheets:
        yield -1,'sheet',title(sheet),'',None
        root=sheet.find('{*}topic') if legacy else sheet.get('rootTopic')
        require(root is not None,'画布缺少中心主题')
        yield from visit(root,0,'root')

def map_lines(path):
    import json
    with zipfile.ZipFile(path) as z:
        rows=map_rows(map_content(z))
        for level,kind,title,note,_ in rows:
            row=dict(level=level,type=kind,title=title)
            if note:row['note']=note
            yield json.dumps(row,ensure_ascii=False)

def map_bytes(text):
    import json,uuid
    def item(kind,title):
        return dict(id=uuid.uuid4().hex,**{'class':kind},title=title)
    sheet=item('sheet','画布 1')
    stack=[]
    for n,line in enumerate(text.splitlines(),1):
        if not line.strip():continue
        depth=len(line)-len(line.lstrip('\t'))
        require(depth<=min(96,len(stack)) and (depth or not stack)
                and not line[depth].isspace() and n<=30000,
                f'第 {n} 行需用制表符逐级缩进，只能有一个中心主题，最多三万行')
        topic=item('topic',line[depth:].rstrip())
        if depth:
            stack[depth-1].setdefault('children',{'attached':[]})['attached'].append(topic)
        else:
            sheet['rootTopic']=topic
            topic['structureClass']='org.xmind.ui.map.unbalanced'
        stack[depth:]=[topic]
    require(stack,'中心主题为空')
    files={'content.json':[sheet],'metadata.json':{'creator':{'name':'PaperLink','version':'7.3.1'},'activeSheetId':sheet['id']}}
    files['manifest.json']={'file-entries':{k:{} for k in files}}
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for name,obj in files.items():z.writestr(name,json.dumps(obj,ensure_ascii=False).encode())
    return out.getvalue()

def map_change(raw,changes,indices):
    import json
    out=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        sheets=map_content(z)
        require(isinstance(sheets,list),'旧版 XML 导图仅支持读取')
        require(not any('signature' in k.lower() or 'encryption' in k.lower() for k in z.namelist()),'不改动签名或加密导图')
        wanted={a:[] for a,b in changes}
        for _,_,title,_,node in map_rows(sheets):
            if node is not None and title in wanted:wanted[title].append(node)
        used=set()
        for (old,new),num in zip(changes,indices or [0]*len(changes),strict=True):
            matches=wanted[old]
            require(new.strip() and (0<num<=len(matches) or num==0 and len(matches)==1),'标题为空、未找到或重名，请核对完整标题及次序')
            node=matches[(num or 1)-1]
            require(id(node) not in used and not any(k in node for k in ('titleAttributed','richTitle','attributedTitle')),'同一主题重复修改或含富文本标题')
            used.add(id(node))
            node['title']=new
        data=json.dumps(sheets,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as dest:
            for entry in z.infolist():
                dest.writestr(entry.filename,data if entry.filename=='content.json' else z.read(entry))
        out.seek(0)
        with zipfile.ZipFile(out) as check:
            require(map_content(check)==sheets and check.namelist()==z.namelist(),'导图复核失败')
            for key in z.namelist():
                if key!='content.json':require(check.read(key)==z.read(key),'附件复核失败')
    return out.getvalue()

def check_map(z):
    """Validate external maps without unpacking resources onto disk."""
    import json
    sheets=map_content(z)
    require(isinstance(sheets,list),'仅接收新版 JSON 导图')
    for item in z.infolist():
        name=item.filename
        if item.is_dir() or name=='content.json':continue
        if name in ('manifest.json','metadata.json'):
            require(item.file_size<=4*MiB and isinstance(json.loads(z.read(item)),dict),'导图清单异常')
        elif name in ('content.xml','styles.xml','meta.xml','META-INF/manifest.xml'):
            require(item.file_size<=12*MiB,'兼容部件过大')
            root=xml_root(z.read(item))
            for el in root.iter():
                for k,v in el.attrib.items():
                    if k.split('}')[-1].lower() in ('href','src'):
                        require(v.startswith(('xap:resources/','xmind:#','#','https://','http://')),'拒绝外部文件链接')
        else:
            ext=Path(name).suffix.lower()
            require(name.startswith(('resources/','Thumbnails/')) and ext in ('.jpg','.jpeg','.png','.gif','.webp'),'仅接收带常规图片的导图')
            validate_bytes(z.read(item),ext)
    def inspect(obj):
        if isinstance(obj,dict):
            for key,v in obj.items():
                if key.lower() in ('href','src','xlink:href','hyperlink') and isinstance(v,str):
                    require(re.fullmatch(r'xap:resources/[^/\\:]+',v) or v.startswith(('https://','http://','xmind:#','#')),'不支持文件链接或特殊协议')
                inspect(v)
        elif isinstance(obj,list):
            for v in obj:inspect(v)
    inspect(sheets)
    require(any(row[0]==0 for row in map_rows(sheets)) and z.testzip() is None,'导图损坏')
    return sheets

def compose_map(outline,template,source,sha256,operations):
    import paper,json,uuid
    def uid():return uuid.uuid4().hex
    def load(name):
        path=paper.checked(name)
        require(path.suffix.lower()=='.xmind' and path.stat().st_size<=32*MiB,'请用不超过32 MiB的导图')
        return path.read_bytes()
    def dump(obj):return json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()
    require(len(operations)<=500000 and len(outline)<=300000,'单次输入过长')
    ops=json.loads(operations)
    require(isinstance(ops,list) and len(ops)<=500,'操作需为数组，最多500步')
    if source:
        require(not (outline or template),'已有导图编辑与套用模板不能同时进行')
        data=load(source)
        require(hashlib.sha256(data).hexdigest()==sha256,'来源已变更，请重读')
    else:
        require(outline.strip() and not sha256,'请提供大纲')
        data=map_bytes(outline)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        sheets=check_map(z)
        extras={k:z.read(k) for k in z.namelist() if k.startswith('resources/') and not k.endswith('/')}
        meta=json.loads(z.read('metadata.json')) if 'metadata.json' in z.namelist() else {}
    if template:
        with zipfile.ZipFile(io.BytesIO(load(template))) as z:
            base=map_content(z)
            require(isinstance(base,list) and base[0].get('theme'),'模板需为含主题的新版导图')
            theme=base[0]['theme']
            require(b'xap:' not in dump(theme),'不支持带资源引用的主题')
            sheets[0]['theme']=theme
            root=sheets[0]['rootTopic']
            sample=base[0]['rootTopic']
            for k in ('structureClass','style'):
                if k in sample:root[k]=sample[k]
    # Stable numbers across moves. Never use text matching to select a branch.
    nodes={}; owners={}; parents={}
    for sheet in sheets:
        for depth,kind,title,note,node in map_rows([sheet]):
            if node is None:continue
            n=len(nodes)+1
            nodes[n]=node;owners[n]=sheet
            if depth:
                parents[n]=(stack[depth-1],kind)
            else:stack=[]
            stack[depth:]=[n]
    serial=len(nodes)
    def pick(i):
        require(type(i)==int and i in nodes,'主题序号不存在')
        return nodes[i]
    def children(obj):return obj.setdefault('children',{}).setdefault('attached',[])
    def modifiable(node):
        require(not node.get('summaries') and not node.get('boundaries'),'请先处理已有概要或外框，避免范围错位')
    def insert(parent,child,op):
        modifiable(parent)
        items=children(parent)
        pos=op.get('index',len(items))
        require(type(pos)==int and 0<=pos<=len(items),'插入位置越界')
        items.insert(pos,child)
    def title(op):
        t=op['title']
        require(isinstance(t,str) and t.strip(),'标题不能为空')
        return t
    for op in ops:
        i=op['id'];node=pick(i);sheet=owners[i];act=op['op']
        if act=='add':
            child={'id':uid(),'class':'topic','title':title(op)}
            insert(node,child,op)
            serial+=1;nodes[serial]=child;owners[serial]=sheet;parents[serial]=(i,'attached')
        elif act in ('move','delete'):
            require(i in parents and parents[i][1]=='attached','仅操作普通子分支')
            old=pick(parents[i][0]);modifiable(old)
            branch={id(t) for _,_,_,_,t in map_rows([{'rootTopic':node}]) if t is not None}
            affected={j for j,t in nodes.items() if id(t) in branch}
            if act=='move':
                j=op['parent'];target=pick(j)
                require(j not in affected and owners[j] is sheet,'不能移入自身或跨画布')
            children(old).remove(node)
            if act=='move':
                insert(target,node,op);parents[i]=(j,'attached')
            else:
                gone={nodes[j]['id'] for j in affected}
                require(not any(r.get('end1Id') in gone or r.get('end2Id') in gone for r in sheet.get('relationships',[])),'分支含联系线，请先处理联系线')
                for j in affected:del nodes[j]
        elif act=='note':
            require(isinstance(op['text'],str),'备注必须为文字')
            node['notes']={'plain':{'content':op['text']}}
        elif act=='style':
            style=node.setdefault('style',{'id':uid()})
            props=style.setdefault('properties',{})
            for key,field in [('color','fo:color'),('fill','svg:fill')]:
                if key in op:
                    require(re.fullmatch('#[0-9a-fA-F]{6}',op[key]),'颜色使用#RRGGBB')
                    props[field]=op[key]
            if 'fill' in op:props['fill-pattern']='solid'
            if 'size' in op:
                require(type(op['size'])==int and 6<=op['size']<=128,'字号超出范围')
                props['fo:font-size']=str(op['size'])+'pt'
            if 'bold' in op:props['fo:font-weight']='bold' if op['bold'] else 'normal'
        elif act=='marker':
            require(re.fullmatch(r'(priority-[1-9]|flag-(red|green|blue|orange|yellow|purple))',op['value']),'不支持该标记')
            node.setdefault('markers',[]).append({'markerId':op['value']})
        elif act=='image':
            path=paper.checked(op['path']);ext=path.suffix.lower()
            require(ext in ('.jpg','.jpeg','.png') and path.stat().st_size<=12*MiB,'图片限12 MiB PNG/JPEG')
            img=path.read_bytes();validate_bytes(img,ext)
            key='resources/'+hashlib.sha256(img).hexdigest()+ext
            extras[key]=img
            require(sum(map(len,extras.values()))<=64*MiB,'图片合计超过64 MiB')
            node['image']={'src':'xap:'+key}
        elif act=='link':
            other=pick(op['to'])
            require(owners[op['to']] is sheet and other is not node,'联系线需同画布两个主题')
            sheet.setdefault('relationships',[]).append({'id':uid(),'class':'relationship','end1Id':node['id'],'end2Id':other['id'],'title':title(op)})
        elif act=='summary':
            start,end=op['start'],op['end']
            require(type(start)==type(end)==int and 0<=start<=end<len(children(node)),'概要范围无效')
            ref=uid()
            node.setdefault('summaries',[]).append({'id':uid(),'class':'summary','range':f'({start},{end})','topicId':ref})
            node['children'].setdefault('summary',[]).append({'id':ref,'class':'topic','title':title(op)})
        else:raise ValueError('未知操作')
    count=sum(row[-1] is not None for row in map_rows(sheets))
    extras.update({'content.json':dump(sheets),'metadata.json':dump(meta)})
    extras['manifest.json']=dump({'file-entries':{k:{} for k in extras}})
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for k,v in extras.items():z.writestr(k,v)
    result=out.getvalue()
    validate_bytes(result,'.xmind')
    return result,count

# Disk housekeeping. Only fixed, narrowly scoped leaves qualify for cleanup.
def on_volume(p,letter):
    return os.name=='nt' and p.drive.upper()==letter+':' and p.is_absolute()

def physical(p):
    require(p.is_absolute() and not str(p).startswith('\\') and '..' not in p.parts,'非本地路径')
    for d in reversed((p,*p.parents)):
        st=d.lstat()
        require(not stat.S_ISLNK(st.st_mode) and not getattr(st,'st_file_attributes',0)&0x401400,'跳过链接或云占位项')
    require(p.resolve(strict=True)==p,'路径发生重定向')
    return p

def disk_roots():
    import paper
    local=Path(os.environ['LOCALAPPDATA'])
    roam=Path(os.environ['APPDATA'])
    items={'Local':local,'Roaming':roam,'用户':Path.home(),'桌面':paper.desktop_path(),
           'ProgramData':Path('C:/ProgramData'),'Program Files':Path('C:/Program Files'),
           'Program Files (x86)':Path('C:/Program Files (x86)'),'Windows':Path('C:/Windows')}
    for name,fid in [('下载','374DE290-123F-4565-9164-39C4925E467B'),('文档','FDD39AD0-238F-46AF-ADB4-6C85480369C7')]:
        try:items[name]=paper.known_folder(fid)
        except (OSError,ValueError):pass
    return items

def cache_roots():
    local=Path(os.environ['LOCALAPPDATA'])
    roam=Path(os.environ['APPDATA'])
    result={'临时文件':(local/'Temp',30,'tmp'),'崩溃转储':(local/'CrashDumps',30,'dump'),
            'pip下载缓存':(local/'pip/Cache/http-v2',60,'pip')}
    for app,base in [('Xmind',roam/'Xmind'),('Notion',roam/'Notion'),('豆包',roam/'Doubao'),
                     ('豆包Local',local/'Doubao'),('Edge',local/'Microsoft/Edge/User Data/Default'),
                     ('Chrome',local/'Google/Chrome/User Data/Default')]:
        result[app+'网页缓存']=(base/'Cache/Cache_Data',30,'web')
        result[app+'代码缓存']=(base/'Code Cache/js',30,'web')
    return result

def eligible(p,kind):
    if kind=='tmp':return p.suffix.lower()=='.tmp' and not p.name.startswith('~')
    if kind=='dump':return p.suffix.lower()=='.dmp'
    if kind=='pip':return bool(re.fullmatch('[0-9a-f]{56}(?:[.]body)?',p.name))
    return kind=='web' and bool(re.fullmatch('[0-9a-fA-F]{16}_[01s]',p.name))

def walk_disk(root,deadline,state,depth=32):
    stack=[root]
    while stack:
        folder=stack.pop()
        try:
            physical(folder)
            with os.scandir(folder) as entries:
                for e in entries:
                    if time.monotonic()>=deadline:
                        state['partial']=True
                        return
                    try:
                        st=os.stat(e.path,follow_symlinks=False)
                        if stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&0x401404:
                            state['skipped']+=1;continue
                        if stat.S_ISDIR(st.st_mode):
                            if len(folder.parts)-len(root.parts)<depth:stack.append(Path(e.path))
                            elif depth:state['skipped']+=1
                        elif stat.S_ISREG(st.st_mode) and st.st_nlink==1:
                            yield Path(e.path),st
                        else:state['skipped']+=1
                    except OSError:state['skipped']+=1
        except (OSError,RuntimeError,ValueError):state['skipped']+=1

def deep_usage(area,sub=''):
    import paper,collections,heapq
    roots=disk_roots()
    require(area in roots,'未知范围')
    base=roots[area]
    require(on_volume(base,'C'),'目录不在 C 盘或不可用')
    parts=sub.split('/') if sub else []
    require(len(parts)<=6,'最多六层')
    for part in parts:paper.component(part)
    root=physical(base.joinpath(*parts))
    require(root.is_dir() and not root.is_relative_to(paper.home),'仅统计普通目录')
    sums=collections.Counter();installers=[]
    state=dict(partial=False,skipped=0)
    for p,st in walk_disk(root,time.monotonic()+15,state):
        rel=p.relative_to(root)
        sums[rel.parts[0] if len(rel.parts)>1 else '（本层文件）']+=st.st_size
        if area in ('下载','桌面') and st.st_size>=50*MiB and p.suffix.lower() in ('.exe','.msi','.msix','.msixbundle','.iso','.appx','.appxbundle'):
            heapq.heappush(installers,(st.st_size,p.relative_to(base).as_posix()))
            if len(installers)>50:heapq.heappop(installers)
    return dict(area=area,sub=sub,bytes_seen=sum(sums.values()),folders=sums.most_common(60),
                possible_installers=sorted(installers,reverse=True),**state,
                note='限时统计，单位字节。子目录可能重叠。仅列安装包候选，不运行或删除。')

def old_cache(group,seconds=8):
    import paper,heapq,pl3_actions as ops
    rules=cache_roots()
    require(group in rules,'未知清理类别')
    root,days,kind=rules[group]
    require(on_volume(root,'C') and root.is_relative_to(Path.home()) and not paper.home.is_relative_to(root),'只处理 C 盘用户配置目录')
    physical(root)
    require(root.is_dir(),'路径异常')
    state=dict(partial=False,skipped=0)
    cutoff=time.time()-days*86400
    rows=[];total=0;count=0
    for p,st in walk_disk(root,time.monotonic()+seconds,state,6 if kind=='pip' else 0):
        if not eligible(p,kind) or st.st_size<=0 or st.st_mtime>=cutoff or getattr(st,'st_file_attributes',0)&0x4003:continue
        try:
            paper.component(p.name);ops.visible(str(p))
            if kind=='pip' and not all(re.fullmatch('[0-9a-f]',part) for part in p.relative_to(root).parts[:-1]):continue
        except ValueError:continue
        total+=st.st_size;count+=1
        heapq.heappush(rows,(st.st_size,str(p),st.st_dev,st.st_ino,st.st_mtime_ns,st.st_ctime_ns))
        if len(rows)>500:heapq.heappop(rows)
    return dict(group=group,days=days,eligible_bytes=total,eligible_count=count,**state),sorted(rows,reverse=True)

def disk_overview():
    stats=[];skipped=[]
    for group in cache_roots():
        try:
            info,rows=old_cache(group,0.8)
            stats.append(info)
        except (ValueError,OSError,RuntimeError):skipped.append(group)
    return dict(drives=drives(),cache=stats,unavailable=skipped,
                locations={k:p.drive for k,p in disk_roots().items()},note='仅列过期候选，不含个人文档和安装包。未执行清理。')

def migration_source(name):
    import paper,pl3_actions as ops
    ops.visible(name)
    require(name.startswith('桌面/') or '/' not in name,'只迁移已授权的桌面和工作区文件')
    p=paper.checked(name)
    require(on_volume(p,'C') and p==destination(name) and not p.is_relative_to(paper.home),'仅迁移 C 盘已授权资料')
    require(p.suffix.lower() in paper.readable and not getattr(p.stat(),'st_file_attributes',0)&0x4001,'跳过只读或加密文件')
    physical(p)
    return p

def archive_path(name,create=False):
    root=Path('E:/')
    require('E' in drives(),'E 盘不是可用的本机固定磁盘')
    target=root/'PaperLink-Archive'/('桌面' if '/' in name else '工作区')/Path(name).name
    for d in [target.parent.parent,target.parent]:
        if os.path.lexists(d):require(physical(d).is_dir(),'目标目录异常')
        elif create:d.mkdir()
    require(not os.path.lexists(target),'归档目标同名，停止迁移')
    return target

def disk_plan(action,target):
    import json,pl3_actions as ops
    if action=='清理':
        info,rows=old_cache(target)
        require(not info['partial'],'目录未扫描完整，本次不执行')
        require(rows,'无符合条件的文件')
        desc=f"永久清理 {target}，不经过回收站。仅本批 {len(rows)} 个超过 {info['days']} 天的文件。请先关闭相关软件。"
        details='\n'.join(f'{r[1]}  {r[0]:,} B' for r in rows)
        def commit():
            import paper
            done=amount=miss=0
            for size,path,dev,ino,mtime,ctime in rows:
                p=Path(path)
                try:
                    physical(p);paper.ordinary(p)
                    st=p.lstat()
                    if (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)!=(dev,ino,size,mtime,ctime) or getattr(st,'st_file_attributes',0)&0x4001:
                        miss+=1;continue
                    p.unlink()
                    done+=1;amount+=size
                except (ValueError,OSError,RuntimeError):miss+=1
            return dict(removed=done,logical_bytes=amount,skipped=miss)
    elif action=='迁移到E盘':
        p=migration_source(target)
        dest=archive_path(target)
        before=disk_stamp(p)
        require(before[2]>0 and shutil.disk_usage(dest.anchor).free>before[2]+64*MiB,'空文件或 E 盘空间不足')
        rows=[(before[2],str(p),before,str(dest))]
        desc='归档到 E 盘。复制并核对 SHA-256 后永久移除 C 盘原文件，不经过回收站。原路径和快捷方式将失效。'
        details=f'{p}\n→ {dest}\nSHA-256 {before[-1]}'
        def commit():
            require(migration_source(target)==p and disk_stamp(p)==before and archive_path(target,True)==dest,'原件、目标或授权变化')
            copy_exclusive(p,dest)
            try:
                physical(dest)
                require(dest.stat().st_nlink==1 and dest.stat().st_size==before[2] and filehash(dest)==before[-1],'副本核对失败')
                require(migration_source(target)==p and disk_stamp(p)==before,'原件已变化')
                require(physical(dest).is_file() and filehash(dest)==before[-1],'副本已变化')
                p.unlink()
            except Exception as exc:raise ValueError('未确认移除成功，请检查两处文件，不要重复执行') from exc
            return dict(destination=str(dest),logical_bytes=before[2],sha256=before[-1])
    else:raise ValueError('不支持的操作')
    size=sum(r[0] for r in rows)
    key=hashlib.sha256(json.dumps([action,target,rows]).encode()).hexdigest()
    msg=f'{desc}\n预计减少约 {size/MiB:.2f} MiB（逻辑大小），以复查为准。\n{details}'
    return dict(action=action,target=target,preview_id=key,count=len(rows),estimated_bytes=size,
                sample=[(Path(r[1]).name,r[0]) for r in rows[:12]],notice=desc),msg,commit

def copy_exclusive(p,dest):
    import win32file
    win32file.CopyFile(str(p),str(dest),True)

def disk_stamp(p):
    import paper
    paper.ordinary(p)
    st=p.stat()
    require(st.st_size<=MAX_FILE,'单份不超过8 GiB')
    return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,filehash(p))

def duplicate_data():
    import paper
    groups={};seen=set();found={}
    end=time.monotonic()+16;budget=8*1024*MiB;skipped=0;partial=False
    for alias,r,deep in paper.roots():
        if not on_volume(r,'C'):continue
        try:
            paper.validroot(r)
            for n in paper.collect(r,deep):
                if time.monotonic()>=end or len(seen)>=30000:
                    partial=True;break
                name=(alias+'/' if alias else '')+n
                try:
                    s=paper.checked(name).stat()
                    key=(s.st_dev,s.st_ino)
                    if key in seen or s.st_size<MiB:continue
                    seen.add(key);groups.setdefault(s.st_size,[]).append(name)
                except (OSError,ValueError):skipped+=1
        except (OSError,ValueError):skipped+=1
    for size,names in sorted(groups.items(),reverse=True):
        if len(names)<2:continue
        for name in names:
            if size>budget or time.monotonic()>=end:partial=True;continue
            try:
                p=paper.checked(name);st=p.stat()
                require(st.st_size==size,'文件变化')
                budget-=size;h=filehash(p)
                require(paper.checked(name).stat().st_mtime_ns==st.st_mtime_ns,'文件变化')
                found.setdefault((size,h),[]).append(name)
            except (ValueError,OSError):skipped+=1
    rows=[dict(bytes=k[0],names=v[:15],count=len(v)) for k,v in found.items() if len(v)>1]
    return dict(groups=rows[:40],group_count=len(rows),partial=partial,skipped=skipped,
                note='仅 C 盘授权目录、单份至少 1 MiB。按 SHA-256 分组，不自动删除。')

# User-local application folders only. No arbitrary input paths or command lines.
FAMILIES={
 '豆包':('doubao','marscode'),
 '酷狗':('kugou','kgservice','kgmusic'),
 '网易云音乐':('cloudmusic','cloudhelper','netease','orpheus'),
 '微信':('wechat','weixin','wechatapp','weixinapp'),
 'QQ':('qq','tencentqq','qqnt','qqprotect'),
 '腾讯会议':('wemeet','tencentmeeting'),
}
def app_paths():
    local=Path(os.environ['LOCALAPPDATA'])
    roam=Path(os.environ['APPDATA'])
    result={}
    for family,leaf,exe in [('豆包','Doubao','Doubao.exe'),('酷狗','KuGou','KuGou.exe'),
        ('酷狗','KuGou/KuGou','KuGou.exe'),('网易云音乐','NetEase/CloudMusic','cloudmusic.exe'),
        ('网易云音乐','CloudMusic','cloudmusic.exe'),('微信','Tencent/WeChat','WeChat.exe'),
        ('微信','Tencent/Weixin','Weixin.exe'),('QQ','Tencent/QQ','QQ.exe'),
        ('QQ','QQ','QQ.exe'),('腾讯会议','Tencent/WeMeet','wemeetapp.exe'),
        ('腾讯会议','TencentMeeting','wemeetapp.exe')]:
        for prefix in ('Programs/',''):
            result[family+'·Local/'+prefix+leaf]=(family,local/prefix/leaf,exe)
    for family,area,leaf in [('豆包','Local','Doubao'),('豆包','Roaming','Doubao'),
       ('网易云音乐','Local','NetEase/CloudMusic'),('网易云音乐','Roaming','NetEase/CloudMusic'),
       ('酷狗','Roaming','KuGou8'),('酷狗','Local','KuGou8'),('腾讯会议','Roaming','Tencent/WeMeet'),
       ('微信','Roaming','Tencent/WeChat/Cache'),('微信','Roaming','Tencent/Weixin/Cache'),
       ('QQ','Roaming','Tencent/QQ/Cache'),('QQ','Roaming','Tencent/QQTemp'),
       ('QQ','Roaming','Tencent/QQ/Code Cache'),('QQ','Roaming','Tencent/QQ/CacheStorage'),
       ('QQ','Local','Tencent/QQ/Cache'),('腾讯会议','Local','Tencent/WeMeet/Cache'),
       ('微信','Local','Tencent/WeChat/Cache'),('微信','Local','Tencent/Weixin/Cache'),
       ('酷狗','Local','KuGou/Cache'),('网易云音乐','Local','NetEase/CloudMusicWeb')]:
        result[family+'·'+area+'/'+leaf]=(family,(local if area=='Local' else roam)/leaf,'')
    for family,area,leaf,label in [
        ('豆包','Local','Doubao/Application','程序目录'),
        ('豆包','Local','Doubao/User Data','用户数据'),
        ('网易云音乐','Local','NetEase/CloudMusic/Cache','缓存'),
        ('腾讯会议','Roaming','Tencent/WeMeet/Global/Data','应用数据')]:
        result[family+'·'+area+'/'+leaf]=(family,(local if area=='Local' else roam)/leaf,'')
    return result

def candidate_kind(p,exe):
    if p.name=='Application':return '程序目录'
    if p.name=='User Data':return '用户数据'
    if p.name=='Cache':return '缓存'
    if (p/'Application').is_dir() or (p/'Cache').is_dir():return '父目录，与子项重叠，优先选子项'
    return '程序或混合目录' if exe or any(p.glob('*.exe')) else '应用数据'

def app_candidates():
    import pl3_actions as ops,json
    apps=[];missing=[]
    try:records=json.loads(ops.powershell('四类应用'))
    except (ValueError,OSError):records=None
    deadline=time.monotonic()+15
    for key,(family,p,exe) in app_paths().items():
        try:
            if not on_volume(p,'C') or not os.path.lexists(p):continue
            if is_junction(p):
                apps.append(dict(target=key,state='已联接，需核对迁移记录'));continue
            physical(p)
            if not p.is_dir() or (exe and not (p/exe).is_file()):continue
            size,_,_,skip,partial=scan(p,min(deadline,time.monotonic()+1.5))
            apps.append(dict(target=key,bytes_seen=size,partial=partial,skipped=skip,
                         type=candidate_kind(p,exe)))
        except (ValueError,RuntimeError,OSError):missing.append(key)
    return dict(installed=records,candidates=apps,skipped=missing,drives=drives(),
        note='注册表为估计，仅固定候选可预览；程序、数据可能混合。先退出软件。跳过系统安装、共享根和聊天记录根目录。')

def require_closed(family):
    import pl3_actions as ops,json
    running=json.loads(ops.powershell('运行软件'))
    require(isinstance(running,list) and running and not any(str(proc).lower().startswith(FAMILIES[family]) for proc in running),'请先彻底退出'+family+'及相关后台，不自动结束进程')

def app_leaf(name):
    # Only filesystem-enumerated children of a fixed app root. Never accept input paths.
    import paper
    if name.startswith('.'):
        require(name not in ('.','..') and not name.endswith('.'),'无效目录项')
        paper.component('x'+name)
    else:
        paper.component(name)

def tree_inventory(root,hashes=False):
    import paper
    physical(root)
    require(root.is_dir(),'目录缺失')
    entries=[];todo=[root];total=0
    while todo:
        folder=todo.pop()
        physical(folder)
        with os.scandir(folder) as contents:
            for item in contents:
                p=Path(item.path)
                app_leaf(p.name)
                st=p.lstat()
                require(not stat.S_ISLNK(st.st_mode) and not getattr(st,'st_file_attributes',0)&0x405404,'跳过含链接、系统项、加密或占位文件的目录')
                rel=p.relative_to(root).as_posix()
                require(len(str(p))<=235 and len(entries)<100000,'路径过长或文件过多')
                if stat.S_ISDIR(st.st_mode):
                    todo.append(p);entries.append((rel,-1,0,''));continue
                require(st.st_nlink==1 and stat.S_ISREG(st.st_mode),'含硬链接或非常规文件')
                total+=st.st_size
                require(total<=32*1024*MiB,'单目录超过32 GiB，请分开处理')
                entries.append((rel,st.st_size,st.st_mtime_ns,filehash(p) if hashes else ''))
    return sorted(entries),total

def tree_id(entries):
    import json
    return hashlib.sha256(json.dumps(entries,separators=(',',':')).encode()).hexdigest()

def can_release(rows,dest):
    # Missing data is not evidence of a successful migration.
    current,total=tree_inventory(dest)
    require(total>0,'E 盘目标为空')
    present={n:size for n,size,_,_ in current}
    for name,size,_,_ in rows:
        if size<=0:continue
        parts={x.lower() for x in Path(name).parts[:-1]}
        if parts & {'cache','cache_data','code cache','gpucache','logs','crashpad'}:continue
        require(present.get(name,0)>0,'E 盘有非缓存文件缺失或为空，保留原备份')

def create_private(d):
    # A new protected directory. No inherited write access for other local users.
    import win32api,win32security as sec,win32file,pywintypes
    token=sec.OpenProcessToken(win32api.GetCurrentProcess(),8)
    sid=sec.GetTokenInformation(token,sec.TokenUser)[0]
    sddl='D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;'+sec.ConvertSidToStringSid(sid)+')'
    sa=pywintypes.SECURITY_ATTRIBUTES()
    sa.SECURITY_DESCRIPTOR=sec.ConvertStringSecurityDescriptorToSecurityDescriptor(sddl,1)
    win32file.CreateDirectory(str(d),sa)

def junction(data,link):
    import _winapi
    _winapi.CreateJunction(str(data),str(link))

def is_junction(p):
    return os.path.lexists(p) and getattr(p.lstat(),'st_reparse_tag',0)==0xA0000003

def valid_link(link,data):
    return is_junction(link) and os.path.samefile(link,physical(data))

def switch_tree(src,data,backup):
    require(not os.path.lexists(backup),'备份位置已存在')
    src.rename(backup)
    try:
        junction(data,src)
        require(valid_link(src,data),'目录联接校验失败')
    except Exception:
        if is_junction(src) and valid_link(src,data):src.rmdir()
        if not os.path.lexists(src):backup.rename(src)
        raise

def tree_copy(src,dest,rows):
    create_private(dest)
    for rel,size,_,_ in rows:
        out=dest/rel
        physical(out.parent)
        if size<0:out.mkdir()
        else:copy_exclusive(physical(src/rel),out)

def app_locations(key):
    import paper,win32api
    require(key in app_paths(),'非固定迁移候选')
    family,src,exe=app_paths()[key]
    require(on_volume(src,'C') and src.is_relative_to(Path.home()) and not paper.home.is_relative_to(src)
            and not src.is_relative_to(paper.home),'仅支持用户目录内的 C 盘软件')
    require('E' in drives() and all(win32api.GetVolumeInformation(str(Path(x)))[4].upper()=='NTFS' for x in ('C:/','E:/')),'需本机 C、E 固定 NTFS 卷')
    physical(src.parent)
    keyid=hashlib.sha256(str(src).casefold().encode()).hexdigest()[:16]
    dest=Path('E:/')/('PaperLink-'+src.name+'-'+keyid)
    backup=src.with_name(src.name+'.PaperLink-'+keyid)
    receipt=paper.home/('move-'+keyid+'.json')
    return family,src,exe,dest,backup,receipt

def application_plan(action,key):
    import json,paper,pl3_actions as ops
    family,src,exe,dest,backup,receipt=app_locations(key)
    require_closed(family)
    moving=action=='迁移软件目录'
    if moving:
        physical(src)
        if src.name=='Application':require(any(src.glob('*.exe')) or (src/'app').is_dir(),'不是预期的程序目录')
        if exe:paper.ordinary(src/exe)
        require(not any(os.path.lexists(x) for x in (backup,dest,receipt)),'目标、备份或迁移记录已存在，请先核对')
        base=src
    else:
        require(action in ('释放迁移备份','撤回软件迁移'),'操作无效')
        paper.ordinary(receipt)
        record=json.loads(receipt.read_text(encoding='utf8'))
        require(valid_link(src,dest) and record['paths']==list(map(str,[src,dest,backup])) and
                record['dest_id']==dest.stat().st_ino,'联接或目标与记录不符')
        base=backup
    rows,total=tree_inventory(base)
    require(total>0,'无数据')
    header=tree_id(rows)
    if moving:require(shutil.disk_usage(dest.anchor).free>total+512*MiB,'E 盘空间不足')
    else:
        require(header==record['stamp'],'原备份发生变化，停止')
        if action=='释放迁移备份':can_release(rows,dest)
    desc={'迁移软件目录':'复制、逐文件校验并建立联接。C 盘保留备份，暂不释放。请测试软件后再单独确认释放。更新或卸载可能受影响。',
          '释放迁移备份':'请先验证软件、登录和个人资料正常。永久删除此 C 盘备份，不经过回收站，之后不能一键撤回。',
          '撤回软件迁移':'恢复 C 盘迁移前的版本，保留 E 盘副本。迁移后的新内容仍在 E 盘，不自动合并。'}[action]
    token=tree_id([action,key,str(src),str(dest),header])
    preview=dict(action=action,target=key,preview_id=token,source=str(src),destination=str(dest),backup=str(backup),
                 count=len(rows),bytes=total,estimated_bytes=total if action=='释放迁移备份' else 0,notice=desc)
    message=f'{action} · {key}\n{desc}\n原路径 {src}\n目标 {dest}\n备份 {backup}\n共 {len(rows)} 项，{total/MiB:.1f} MiB。操作完成前不要打开软件。'
    def commit():
        require_closed(family)
        require(app_locations(key)==(family,src,exe,dest,backup,receipt),'路径变化')
        require(tree_inventory(base)[0]==rows,'目录变化，请重新预览')
        if moving:
            tree_copy(src,dest,rows)
            checked,_=tree_inventory(src,True)
            require(tree_inventory(dest,True)[0]==checked and tree_inventory(src)[0]==rows,'副本校验失败，保留原目录')
            require_closed(family)
            rec=dict(paths=list(map(str,[src,dest,backup])),stamp=header,digest=tree_id(checked),dest_id=dest.stat().st_ino)
            with receipt.open('x',encoding='utf8') as f:
                json.dump(rec,f);f.flush();os.fsync(f.fileno())
            try:switch_tree(src,dest,backup)
            except Exception as exc:
                raise ValueError(f'切换失败，请检查原位置 {src}、备份 {backup} 和 E 盘副本 {dest}，勿重复操作') from exc
            return dict(state='已联接，待用户验证。保留原备份',destination=str(dest),backup=str(backup))
        require(valid_link(src,dest) and record['dest_id']==dest.stat().st_ino and tree_id(tree_inventory(backup,True)[0])==record['digest'],'备份或目标已变化')
        if action=='撤回软件迁移':
            src.rmdir()
            try:backup.rename(src)
            except Exception:
                if not os.path.lexists(src):junction(dest,src)
                raise
            receipt.unlink()
            return dict(state='已恢复原目录，保留 E 盘副本',destination=str(dest))
        can_release(rows,dest)
        require_closed(family)
        for rel,size,mtime,_ in reversed(rows):
            p=physical(backup/rel)
            if size<0:p.rmdir()
            else:
                st=p.lstat()
                require(st.st_nlink==1 and (st.st_size,st.st_mtime_ns)==(size,mtime),'备份变化，停止')
                p.unlink()
        backup.rmdir();receipt.unlink()
        return dict(state='已移除原备份',logical_bytes=total)
    return preview,message,commit

async def disk_operation(action,target,mode,preview_id):
    import approval as a,asyncio
    require(mode in ('预览','执行') and (mode=='预览' or preview_id),'请先预览')
    plan=disk_plan if action in ('清理','迁移到E盘') else application_plan
    preview,msg,commit=await asyncio.to_thread(plan,action,target)
    if mode=='预览':return preview
    require(preview_id==preview['preview_id'],'预览已变化，停止执行')
    require(not a.busy,'已有确认进行中')
    a.busy=True
    try:
        log,deadline=a.start(action,target,'电脑弹窗')
        try:ok=await asyncio.wait_for(a.popup(msg),a.TTL)
        except Exception:
            log('确认失败，未执行');raise
        if not ok or time.monotonic()>=deadline:
            log('未批准');return dict(status='未执行，勿自动重试')
        log('仅批准本次')
        before=drives()
        try:result=await asyncio.to_thread(commit)
        except Exception:
            log('未全部完成，需核查两盘及备份');raise
        after=drives()
        delta={k:after[k]['free_bytes']-before[k]['free_bytes'] for k in ('C','E') if k in before and k in after}
        result.update(before=before,after=after,free_bytes_change=delta)
        try:log('完成 '+str(delta))
        except OSError:result['warning']='结果记录失败，请勿重复执行'
        return result
    finally:a.busy=False
