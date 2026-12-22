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
    files={'content.json':[sheet],'metadata.json':{'creator':{'name':'PaperLink','version':'7.2'},'activeSheetId':sheet['id']}}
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
