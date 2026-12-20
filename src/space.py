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
DELIVERY=set(OFFICE)|{'.pdf','.png','.jpg','.jpeg','.txt','.md'}

def desktop_file(name,formats):
    import paper
    paper.component(name)
    if len(name)>145 or Path(name).suffix.lower() not in formats:
        raise ValueError('不支持此文件名或格式')
    for label,folder,_ in paper.roots():
        if label=='桌面' and folder==paper.desktop_path():
            return paper.validroot(folder)/name
    raise ValueError('请在授权目录添加我的桌面')

def validate_bytes(data,ext):
    if ext in OFFICE:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            entries=z.infolist()
            if len(entries)>4096 or sum(x.file_size for x in entries)>128*MiB:
                raise ValueError('文档解压后过大')
            if not data.startswith(b'PK\x03\x04') or not {OFFICE[ext],'[Content_Types].xml'}<=set(z.namelist()):
                raise ValueError('Office 格式不匹配')
            seen=set()
            for item in entries:
                n=item.filename.lower()
                if n in seen or '\\' in n or '..' in n.split('/') or n.startswith('/') or any(x in n for x in ('vbaproject','activex/','embeddings/','macrosheets/')):
                    raise ValueError('不接收重复部件、宏或嵌入对象')
                seen.add(n)
                chunk=z.read(item)
                if n.endswith(('.xml','.rels')):
                    body=chunk.replace(b'\0',b'').lower()
                    if any(x in body for x in (b'macroenabled',b'vbaproject',b'ddeauto',b'ddelink',b'oleobject',b'attachedtemplate',b'<!doctype')):
                        raise ValueError('不接收活动内容')
    elif ext in ('.txt','.md'):
        if b'\0' in data:raise ValueError('非 UTF-8 文本')
        data.decode('utf-8-sig')
    elif ext=='.pdf':
        if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-1024:]:raise ValueError('PDF 不完整')
    elif ext=='.png':
        if not data.startswith(b'\x89PNG\r\n\x1a\n') or not data.endswith(b'IEND\xaeB\x60\x82'):raise ValueError('PNG 不完整')
    elif ext not in ('.jpg','.jpeg') or not data.startswith(b'\xff\xd8\xff') or not data.endswith(b'\xff\xd9'):
        raise ValueError('图像格式不匹配')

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

def deliver(name,sha256,size,offset,chunk_b64):
    import paper
    target=desktop_file(name,DELIVERY)
    if not re.fullmatch('[0-9a-f]{64}',sha256) or not 0<=offset<size<=32*MiB or len(chunk_b64)>349528:
        raise ValueError('检查小写 SHA-256、大小和分块位置')
    block=base64.b64decode(chunk_b64,validate=True)
    if not 0<len(block)<=262144 or offset+len(block)>size:raise ValueError('无效块长')
    root=paper.home/'incoming-v1'
    key=hashlib.sha256(f'{name}\n{sha256}\n{size}'.encode()).hexdigest()
    part=root/(key+'.part')
    with delivery_lock(root):
        space=count=0
        for f in root.glob('*.part'):
            if not re.fullmatch(r'[0-9a-f]{64}\.part',f.name):continue
            paper.ordinary(f)
            if time.time()-f.stat().st_mtime>86400:f.unlink();continue
            space+=f.stat().st_size;count+=1
        if os.path.lexists(part):paper.ordinary(part)
        current=part.stat().st_size if part.exists() else 0
        if offset==0 and current:part.unlink();space-=current;current=0;count-=1
        if current!=offset:raise ValueError('块位置不符，下一偏移 '+str(current))
        if space+len(block)>96*MiB or (not current and count>=24):raise ValueError('暂存已满')
        with part.open('ab' if current else 'xb') as fp:fp.write(block)
        if offset+len(block)<size:return dict(next_offset=offset+len(block))
        try:
            raw=part.read_bytes()
            if len(raw)!=size or hashlib.sha256(raw).hexdigest()!=sha256:raise ValueError('文件校验失败，未交付')
            validate_bytes(raw,target.suffix.lower())
            return publish_bytes(name,raw,DELIVERY)
        finally:part.unlink(missing_ok=True)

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
