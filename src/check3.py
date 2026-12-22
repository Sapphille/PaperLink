import tempfile,sys,json,os,shutil,unittest
from unittest.mock import patch,Mock
from pathlib import Path
import paper,pl3_actions as ops
class Checks(unittest.TestCase):
    def test_app_dot_names(self):
        import space
        for leaf in ('.appdata','.config.json','.cache','.lock'):
            space.app_leaf(leaf)
            self.assertRaises(ValueError,paper.component,leaf)
        for leaf in ('.','..','../file','.bad:stream','.bad.','.bad ','x/y','~tmp','CON','bad\\dir'):
            self.assertRaises(ValueError,space.app_leaf,leaf)
        folder=self.d/'.config'
        folder.mkdir()
        (folder/'.data').write_bytes(b'fixture')
        rows,_=space.tree_inventory(self.d,True)
        self.assertIn('.config/.data',[x[0] for x in rows])

    def test_split_app_paths(self):
        import space
        with patch.dict(os.environ,{'LOCALAPPDATA':str(self.d),'APPDATA':str(self.w)}):
            paths=space.app_paths()
            for key in ('豆包·Local/Doubao/Application','豆包·Local/Doubao/User Data','网易云音乐·Local/NetEase/CloudMusic/Cache','腾讯会议·Roaming/Tencent/WeMeet/Global/Data'):
                self.assertIn(key,paths)
            self.assertEqual(paths['酷狗·Roaming/KuGou8'][1],self.w/'KuGou8')
    def test_backup_guard73(self):
        import space
        (self.x/'other.txt').write_bytes(b'other')
        rows=space.tree_inventory(self.d)[0]
        self.assertRaises(ValueError,space.can_release,rows,self.x)
        self.assertRaises(ValueError,space.physical,self.d/'..'/'desktop')
        if os.name!='nt':
            (self.x/'alias').symlink_to(self.dfile)
            self.assertRaises(ValueError,space.tree_inventory,self.x)
            self.assertRaises(ValueError,space.physical,self.x/'alias')

    def test_changed73(self):
        import time,space
        p=self.d/'one.tmp';p.write_bytes(b'old')
        os.utime(p,(time.time()-45*86400,)*2)
        with patch.object(space,'cache_roots',return_value={'test':(self.d,30,'tmp')}),patch.object(space,'on_volume',return_value=True),patch.object(Path,'home',return_value=self.d):
            _,_,commit=space.disk_plan('清理','test')
            p.write_bytes(b'new data')
            self.assertEqual(commit()['removed'],0)
            self.assertTrue(p.exists())
        with patch.object(ops,'powershell',return_value='["DoubaoHelper"]'):
            self.assertRaises(ValueError,space.require_closed,'豆包')

    def test_disk_cache(self):
        import space,asyncio,time,approval
        from unittest.mock import AsyncMock
        temp=self.d/'Temp';temp.mkdir()
        old=temp/'file.tmp';old.write_bytes(b'abc')
        recent=temp/'new.tmp';recent.write_bytes(b'new')
        keep=temp/'file.docx';keep.write_bytes(b'important')
        for p in (old,keep):os.utime(p,(time.time()-40*86400,)*2)
        with patch.object(space,'cache_roots',return_value={'test':(temp,30,'tmp')}),patch.object(space,'on_volume',return_value=True),patch.object(Path,'home',return_value=self.d),patch.object(space,'drives',return_value={}):
            view=asyncio.run(paper.disk_task('清理','test'))
            self.assertEqual(view['estimated_bytes'],3)
            def run():return asyncio.run(paper.disk_task('清理','test','执行',view['preview_id']))
            with patch.object(approval,'popup',AsyncMock(return_value=False)):run()
            self.assertTrue(old.exists())
            with patch.object(approval,'popup',AsyncMock(return_value=True)):
                self.assertEqual(run()['removed'],1)
            self.assertTrue(keep.exists() and recent.exists())
            self.assertRaises(ValueError,run)
            self.assertRaises(ValueError,space.disk_plan,'清理','../other')
            self.assertFalse(space.eligible(Path('notes.db'),'web'))
            self.assertTrue(space.eligible(Path('0123456789abcdef_0'),'web'))

    def test_disk_scan73(self):
        import space
        (self.d/'course.zip').write_bytes(b'A'*space.MiB)
        shutil.copyfile(self.d/'course.zip',self.d/'another.zip')
        with patch.object(space,'on_volume',return_value=True),patch.object(space,'disk_roots',return_value={'桌面':self.d}),patch.object(paper,'home',self.w):
            self.assertEqual(space.deep_usage('桌面')['bytes_seen'],2*space.MiB+8)
            self.assertRaises(ValueError,space.deep_usage,'桌面','../x')
        with patch.object(space,'on_volume',return_value=True):
            self.assertEqual(space.duplicate_data()['group_count'],1)

    def test_move73(self):
        import space
        target=self.x/'out.txt'
        def copy(p,d):
            with d.open('xb') as f:f.write(p.read_bytes())
        with patch.object(space,'on_volume',return_value=True),patch.object(space,'archive_path',return_value=target),patch.object(space,'copy_exclusive',copy),patch.object(paper,'home',self.d.parent/'private'),patch.object(space,'migration_source',return_value=self.dfile):
            _,_,commit=space.disk_plan('迁移到E盘',self.key)
            commit()
            self.assertFalse(self.dfile.exists())
            self.assertEqual(target.read_bytes(),b'original')

    def test_app_switch_failure(self):
        import space
        backup=self.x/'old'
        with patch.object(space,'junction',side_effect=OSError('blocked')):
            self.assertRaises(OSError,space.switch_tree,self.d,self.w,backup)
        self.assertTrue(self.dfile.exists())
        self.assertFalse(backup.exists())

    def test_app_move73(self):
        import space
        src=self.d/'demo';src.mkdir()
        (src/'app.txt').write_bytes(b'app')
        dest=self.x/'moved';backup=self.d/'backup';receipt=self.w/'ticket.json'
        def fake_link(d,p):p.mkdir()
        def fake_copy(p,d):shutil.copy2(p,d)
        def locate(key):return '豆包',src,'',dest,backup,receipt
        with patch.object(space,'app_locations',locate),patch.object(space,'create_private',lambda p:p.mkdir()),patch.object(space,'require_closed'),patch.object(space,'junction',fake_link),patch.object(space,'valid_link',return_value=True),patch.object(space,'copy_exclusive',fake_copy):
            for op in ('撤回软件迁移','释放迁移备份'):
                _,_,commit=space.application_plan('迁移软件目录','sample')
                commit()
                self.assertEqual((dest/'app.txt').read_bytes(),b'app')
                self.assertTrue(backup.exists())
                space.application_plan(op,'sample')[2]()
                self.assertFalse(backup.exists())
                if op=='撤回软件迁移':
                    self.assertTrue((src/'app.txt').exists())
                    shutil.rmtree(dest)
    def test_xmind_registration(self):
        import approval as a
        path=self.w/'Xmind.exe'
        path.write_bytes(b'fixture')
        before={'Blender':dict(path='existing',modes=['学习']),'Xmind':dict(modes=['家教'])}
        choices=list(a.xmind_choices(['Xmind.exe',self.w/'other.exe',self.d/'Xmind.exe',path,path]))
        self.assertEqual(len(choices),1)
        p,key=choices[0]
        a.register_xmind(before,p,key)
        self.assertEqual(before['Xmind'],dict(path=str(path),sha=key,modes=['家教']))
        self.assertEqual(before['Blender']['path'],'existing')
        path.write_bytes(b'changed')
        self.assertRaises(ValueError,a.register_xmind,before,p,key)
        self.assertNotIn('Xmind',a.registrations())

    def test_quiet_original(self):
        import approval as a,asyncio
        from unittest.mock import AsyncMock
        flag=paper.home/'allow-original'
        flag.touch()
        with patch.object(a,'popup',AsyncMock(return_value=False)) as pop,patch.object(a,'seal_cursor',json.dumps),patch.object(a,'unseal_cursor',json.loads):
            self.assertTrue(paper.file_check()['quiet_original'])
            token=asyncio.run(paper.read_original(self.key,'',3))['next_cursor']
            self.assertRaises(ValueError,asyncio.run,paper.read_original('../outside.txt'))
            pop.assert_not_awaited()
            flag.unlink()
            self.assertRaises(ValueError,asyncio.run,paper.read_original(self.key,token))
            self.assertRaises(ValueError,asyncio.run,paper.read_original(self.key))
            pop.assert_awaited_once()

    def test_map_tools(self):
        import approval as a,asyncio,zipfile,base64,space
        name='桌面/map.xmind'
        self.d.joinpath('pic.png').write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='))
        opset=[dict(op='add',id=1,title='第三'),dict(op='move',id=3,parent=2),dict(op='delete',id=4),
               dict(op='style',id=2,bold=True,color='#334455'),dict(op='marker',id=2,value='priority-1'),
               dict(op='note',id=2,text='备注'),dict(op='image',id=2,path='桌面/pic.png'),
               dict(op='link',id=2,to=3,title='联系'),dict(op='summary',id=1,start=0,end=1,title='总结')]
        res=paper.xmind_map(name,'中心\n\t第一\n\t第二\n\t待删',operations=json.dumps(opset))
        self.assertTrue(paper.file_check(name)['overwrite'])
        with zipfile.ZipFile(self.d/'map.xmind') as z:
            sh=space.check_map(z)[0];root=sh['rootTopic']
            self.assertEqual(sh['relationships'][0]['title'],'联系')
            self.assertEqual(root['summaries'][0]['topicId'],root['children']['summary'][0]['id'])
            first,last=root['children']['attached']
            self.assertEqual(last['title'],'第三')
            self.assertEqual(first['children']['attached'][0]['title'],'第二')
            self.assertIn(first['image']['src'][4:],z.namelist())
            self.assertEqual(first['style']['properties']['fo:color'],'#334455')
            self.assertEqual(first['markers'][0]['markerId'],'priority-1')
        self.assertIn('备注',paper.read_draft(name)['text'])
        self.assertRaises(ValueError,paper.xmind_map,'bad.xmind','中心\n\t甲\n\t\t乙',operations='[{"op":"move","id":2,"parent":3}]')
        other=paper.xmind_map('copy.xmind',source=name,sha256=res['sha256'],operations='[{"op":"note","id":2,"text":"updated"}]')
        preview=asyncio.run(paper.replace_document(name,res['sha256'],'预览','copy.xmind',other['sha256']))
        self.assertIn('预览',preview['status'])
        self.assertNotIn('updated',paper.read_draft(name)['text'])
        with patch.object(a,'resolve_apps',return_value=[(Path('Xmind.exe'),'mock')]),patch.object(a,'spawn') as spawn:
            a.prepare_open('XMind',name)[1]()
            self.assertEqual(spawn.call_args.args[1],[str(self.d/'map.xmind')])
        raw=(self.w/'copy.xmind').read_bytes()
        paper.deliver_file('received.xmind',a.digest(raw),len(raw),0,base64.b64encode(raw).decode())
        self.assertEqual(raw,(self.d/'received.xmind').read_bytes())
        with zipfile.ZipFile(self.w/'copy.xmind','a') as z:z.writestr('resources/file.exe',b'bad')
        self.assertRaises(ValueError,space.validate_bytes,(self.w/'copy.xmind').read_bytes(),'.xmind')

    def test_xmind(self):
        import asyncio,approval,io,zipfile
        name='桌面/课堂.xmind'
        paper.save_new_draft(name,'中心\n\t同名\n\t\t子主题\n\t同名')
        p=self.d/'课堂.xmind'
        with zipfile.ZipFile(p,'a') as z:z.writestr('resources/image.png',b'fixture')
        self.assertEqual(paper.find_documents(extension='.xmind')['total'],1)
        self.assertEqual(paper.file_check(name)['topics'],4)
        r=paper.read_draft(name)
        self.assertEqual([json.loads(x)['level'] for x in r['text'].splitlines()],[-1,0,1,2,1])
        raw=p.read_bytes()
        with self.assertRaises(ValueError):approval.prepare_change(raw,'.xmind',[('同名','新')])
        edit=paper.Edit(old='同名',new='新',occurrence=2)
        asyncio.run(paper.edit_document(name,r['sha256'],[edit]))
        self.assertEqual(raw,p.read_bytes())
        changed=approval.prepare_change(raw,'.xmind',[('同名','新')],[2])
        with zipfile.ZipFile(io.BytesIO(changed)) as z:
            self.assertEqual(z.read('resources/image.png'),b'fixture')
            self.assertEqual([t['title'] for t in json.loads(z.read('content.json'))[0]['rootTopic']['children']['attached']],['同名','新'])
        with self.assertRaises(ValueError):paper.save_new_draft('bad.xmind','A\n\t\tB')

    def test_xmind_legacy(self):
        import approval,zipfile
        p=self.w/'legacy.xmind'
        with zipfile.ZipFile(p,'w') as z:
            z.writestr('content.xml','<xmap-content xmlns="urn:example"><sheet><topic><title>中心</title><notes><plain>备注</plain></notes></topic></sheet></xmap-content>'.encode())
        self.assertIn('备注',paper.read_draft(p.name)['text'])
        self.assertFalse(paper.file_check(p.name)['edit_format'])
        with self.assertRaises(ValueError):approval.prepare_change(p.read_bytes(),'.xmind',[('中心','中心二')])
        with zipfile.ZipFile(p,'a') as z:z.writestr('../escape','bad')
        with self.assertRaises(ValueError):paper.read_draft(p.name)

    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name).resolve()
        self.d=root/'desktop';self.w=root/'work';self.x=root/'extra'
        for p in [self.d,self.w,self.x]:p.mkdir()
        self.dfile=self.d/'a.txt';self.dfile.write_bytes(b'original')
        self.key='桌面/a.txt'
        self.cfg=root/'folder.cfg';self.cfg.write_text(str(self.w),encoding='utf8')
        self.readers=root/'readers.json'
        self.readers.write_text(json.dumps([['桌面',str(self.d),True],['资料',str(self.x),True]]))
        for k,v in [('home',root),('config',self.cfg),('desktop_path',lambda:self.d)]:
            m=patch.object(paper,k,v);m.start();self.addCleanup(m.stop)
        for k,v in [('consent',Mock(return_value=False)),('powershell',Mock(return_value='["Test_1.2.3.4_x64__test"]')),('recycle',Mock())]:
            m=patch.object(ops,k,v);m.start();self.addCleanup(m.stop)
    def test_save(self):
        for ext in ['txt','md','docx','pdf','xlsx']:
            name='桌面/样稿.'+ext
            paper.save_new_draft(name,'春天来了')
            self.assertIn('春天来了',paper.read_draft(name)['text'])
            self.assertIn('(2)',paper.save_new_draft(name,'另一个版本'))
            self.assertIn('春天来了',paper.read_draft(name)['text'])
        self.assertRaises(ValueError,paper.checked,'资料/x.txt',True)
        for name in ['桌面/a/x.txt','桌面/../../x.txt','桌面/a.cmd','桌面/a.lnk','桌面/nul.txt','桌面/../a.md','桌面/a.txt:z.txt','桌面/ab\u202ec.txt']:
            self.assertRaises(ValueError,paper.save_new_draft,name,'x')
        self.readers.write_text('[]')
        self.assertRaises(ValueError,paper.save_new_draft,self.key,'x')
    def test_impostor(self):
        with patch.object(paper,'desktop_path',lambda:self.x):
            self.assertRaises(ValueError,paper.save_new_draft,self.key,'x')
    def test_deny(self):
        for action in ('删除','迁移'):ops.dofile(action,self.key)
        for action in ('卸载应用','迁移应用'):ops.doapp(action,'Test_1.2.3.4_x64__test')
        self.assertEqual(ops.consent.call_count,4)
        self.assertTrue(all(c.args==('列表',) for c in ops.powershell.call_args_list))
        ops.recycle.assert_not_called()
        self.assertTrue(self.dfile.exists());self.assertFalse((self.w/'a.txt').exists())
    def test_changed(self):
        def change(*args):self.dfile.write_bytes(b'other');return True
        ops.consent.side_effect=change
        self.assertRaises(ValueError,ops.dofile,'删除',self.key)
        ops.recycle.assert_not_called()
    def test_transfer(self):
        ops.consent.return_value=True
        fake=Mock()
        fake.CopyFile.side_effect=lambda a,b,c:shutil.copyfile(a,b)
        with patch.dict(sys.modules,{'win32file':fake}):ops.dofile('迁移',self.key)
        self.assertEqual((self.w/'a.txt').read_bytes(),b'original')
        self.assertRaises(ValueError,ops.dofile,'迁移',self.key)
        ops.recycle.assert_called_once_with(self.dfile)
    def test_plan(self):
        p=self.w/'待确认-1.txt'
        p.write_text(json.dumps(['删除',self.key]))
        ops.review(p);ops.consent.assert_called_once();ops.recycle.assert_not_called()
        for cmd in [['删除',self.key,self.key],['run','bad'],['卸载应用','bad;command'],['删除','../file.txt']]:
            p.write_text(json.dumps(cmd))
            self.assertRaises(ValueError,ops.review,p)
    def test_two_actions(self):
        ops.consent.side_effect=[True,False]
        ops.doapp('迁移应用','Test_1.2.3.4_x64__test')
        ops.doapp('卸载应用','Test_1.2.3.4_x64__test')
        self.assertEqual(ops.consent.call_count,2)
        self.assertEqual([c.args[0] for c in ops.powershell.call_args_list],['列表','迁移应用','列表'])
    def test_expiry(self):
        import approval,time
        commit=Mock()
        self.assertIn('过期',approval.finish(Mock(),True,time.monotonic()-1,commit))
        commit.assert_not_called()
    def test_popup(self):
        import approval,asyncio
        from unittest.mock import AsyncMock
        with patch.object(approval,'popup',AsyncMock(side_effect=[False,True,asyncio.TimeoutError()])):
            for n in (0,1,1):
                asyncio.run(approval.request(None,'删除',self.key,'电脑'))
                self.assertEqual(ops.recycle.call_count,n)
        self.assertTrue(self.dfile.exists())
    def test_auth_change(self):
        msg,commit=ops.preparefile('删除',self.key)
        self.readers.write_text('[]')
        self.assertRaises(ValueError,commit)
        ops.recycle.assert_not_called()
    def test_dialog(self):
        import approval
        compile(approval.DIALOG,'popup','exec')
    def test_group(self):
        import approval as a
        p=self.cfg.parent/'pet.exe';p.write_bytes(b'fake')
        db={'夏彦':{'path':str(p),'sha':a.appkey(p),'modes':['休息']}}
        with patch.object(a,'registrations',return_value=db),patch.object(a,'spawn') as spawn:
            self.assertEqual(a.catalog()['groups']['休息'],['夏彦'])
            self.assertRaises(ValueError,a.prepare_open,'软件','cmd.exe')
            msg,run=a.prepare_open('组合','休息')
            run();spawn.assert_called_once_with(p,[],p.parent)
            p.write_bytes(b'changed')
            self.assertRaises(ValueError,run)
            self.assertEqual(spawn.call_count,1)
    def test_no_commands(self):
        import approval as a
        p=self.cfg.parent/'cmd.exe';p.write_bytes(b'fake')
        self.assertRaises(ValueError,a.appkey,p)
        self.assertRaises(ValueError,a.prepare_open,'工作区','../foo')
        self.assertRaises(ValueError,a.prepare_open,'文档','../foo.txt')
    def test_doc_change(self):
        import approval as a
        msg,run=a.prepare_open('文档',self.key)
        self.dfile.write_bytes(b'changed')
        self.assertRaises(ValueError,run)
    def test_refuse_open(self):
        import approval as a,asyncio
        from unittest.mock import AsyncMock
        commit=Mock()
        with patch.object(a,'prepare_open',return_value=('sample',commit)),patch.object(a,'popup',AsyncMock(return_value=False)):
            asyncio.run(a.request(None,'打开文档',self.key,'电脑'))
            commit.assert_not_called()
    def test_documents(self):
        self.assertEqual(paper.find_documents(keyword='a.txt')['total'],1)
        (self.w/'copy.txt').write_bytes(self.dfile.read_bytes())
        self.assertEqual(paper.find_documents(order='重复内容')['total'],1)
        self.readers.write_text('[]')
        self.assertEqual(paper.find_documents(order='重复内容')['total'],0)
        self.assertRaises(ValueError,paper.find_documents,extension='exe')
    def test_reports(self):
        import space
        with patch.object(space,'drives',return_value={'E':{'free_GiB':50}}):
            self.assertEqual(space.diagnostics('磁盘')['drives']['E']['free_GiB'],50)
            self.assertRaises(ValueError,space.diagnostics,'执行')
            self.assertEqual(space.diagnostics('迁移候选')['packages'],['Test_1.2.3.4_x64__test'])
    def test_open_panel(self):
        import approval as a
        with patch.object(a,'spawn') as sp:
            paper.open_panel()
            self.assertEqual(sp.call_args.args[1],[str(paper.home/'panel.py')])
    def test_launcher_mismatch(self):
        import approval as a
        with patch.object(a,'registrations',return_value={'Word':{'path':str(self.d/'bad.exe'),'sha':'x'}}):
            self.assertRaises(ValueError,a.prepare_open,'软件','Word')
    def test_txt(self):
        import approval as a
        data=b'\xef\xbb\xbfhello\r\nworld\r\n'
        self.assertEqual(a.prepare_change(data,'.md',[('hello\nworld','new\ntext')]),b'\xef\xbb\xbfnew\r\ntext\r\n')
        for items in [[('xx','y')],[('l','Y')],[('hel','a'),('ell','z')],[('','y')]]:
            self.assertRaises(ValueError,a.prepare_change,data,'.txt',items)
    def test_docx(self):
        from docx import Document
        import approval as a,io,zipfile
        d=Document();p=d.add_paragraph()
        p.add_run('春天').bold=True;p.add_run('来了，我们出发。').italic=True
        d.add_table(rows=1,cols=1).cell(0,0).text='行程'
        d.sections[0].header.paragraphs[0].text='页眉'
        b=io.BytesIO();d.save(b)
        new=a.prepare_change(b.getvalue(),'.docx',[('春天来了','春天到了'),('出发','动身'),('行程','安排')])
        out=Document(io.BytesIO(new))
        self.assertEqual(out.paragraphs[0].text,'春天到了，我们动身。')
        self.assertTrue(out.paragraphs[0].runs[0].bold and out.paragraphs[0].runs[1].italic)
        self.assertEqual(out.tables[0].cell(0,0).text,'安排')
        with zipfile.ZipFile(b) as x,zipfile.ZipFile(io.BytesIO(new)) as y:
            for k in x.namelist():
                if k!='word/document.xml':self.assertEqual(x.read(k),y.read(k))
        self.assertRaises(ValueError,a.prepare_change,new,'.docx',[('页眉','test')])
    def test_complex(self):
        import approval as a,io
        from docx import Document
        d=Document();d.add_paragraph('test\tcell')
        buf=io.BytesIO();d.save(buf)
        self.assertRaises(ValueError,a.prepare_change,buf.getvalue(),'.docx',[('test','aa')])
    def test_preview(self):
        import approval as a,asyncio
        sha=paper.read_draft(self.key)['sha256']
        r=asyncio.run(a.edit(self.key,sha,[('original','updated')],'预览',''))
        self.assertEqual(r['count'],1)
        self.assertEqual(self.dfile.read_bytes(),b'original')
        self.assertFalse((paper.home/'.edit-backups').exists())
        self.assertRaises(ValueError,asyncio.run,a.edit(self.key,'wrong',[('original','updated')],'写回',''))
        (self.x/'b.txt').write_bytes(b'original')
        self.assertRaises(ValueError,a.snapshot,'资料/b.txt')
    def test_denied_edit(self):
        import approval as a,asyncio
        from unittest.mock import AsyncMock
        with patch.object(a,'popup',AsyncMock(return_value=False)),patch.object(a,'backup') as b:
            asyncio.run(a.edit(self.key,a.digest(b'original'),[('original','x')],'写回',''))
            b.assert_not_called()
            self.assertEqual(self.dfile.read_bytes(),b'original')
    def test_edit_change(self):
        import approval as a
        p,s,r=a.snapshot(self.key)
        p.write_bytes(b'other')
        self.assertRaises(ValueError,a.commit_edit,self.key,p,s,r,b'new',Mock())
        self.assertEqual(p.read_bytes(),b'other')
    def test_edit_roundtrip(self):
        import approval as a,asyncio,contextlib
        from unittest.mock import AsyncMock
        with contextlib.ExitStack() as stack:
            if os.name!='nt':
                fake=Mock()
                fake.CryptProtectData.side_effect=lambda b,*args:b
                fake.CryptUnprotectData.side_effect=lambda b,*args:('',b)
                stack.enter_context(patch.dict(sys.modules,{'win32crypt':fake}))
                stack.enter_context(patch.object(a,'replace_file',os.replace))
            stack.enter_context(patch.object(a,'popup',AsyncMock(return_value=True)))
            r=asyncio.run(a.edit(self.key,a.digest(b'original'),[('original','updated')],'写回',''))
            self.assertEqual(self.dfile.read_bytes(),b'updated')
            self.assertRaises(ValueError,a.recover,r['backup_id'],self.dfile,b'wrong')
            asyncio.run(a.edit(self.key,r['sha256'],[],'还原',r['backup_id']))
            self.assertEqual(self.dfile.read_bytes(),b'original')
            name='桌面/课程.xmind'
            paper.save_new_draft(name,'课程\n\t阅读')
            original=(self.d/'课程.xmind').read_bytes()
            r=asyncio.run(a.edit(name,a.digest(original),[('阅读','写作')],'写回',''))
            self.assertIn('写作',paper.read_draft(name)['text'])
            asyncio.run(a.edit(name,r['sha256'],[],'还原',r['backup_id']))
            self.assertEqual(original,(self.d/'课程.xmind').read_bytes())
            new=paper.xmind_map('replacement.xmind','新课\n\t章节')
            (paper.home/'allow-original').touch()
            with patch.object(a,'popup',AsyncMock(return_value=True)) as confirm:
                saved=asyncio.run(paper.replace_document(name,a.digest(original),'整稿覆盖','replacement.xmind',new['sha256']))
                confirm.assert_awaited_once()
            self.assertEqual((self.d/'课程.xmind').read_bytes(),(self.w/'replacement.xmind').read_bytes())
            asyncio.run(a.edit(name,saved['sha256'],[],'还原',saved['backup_id']))
            self.assertEqual(original,(self.d/'课程.xmind').read_bytes())
    def test_docx_multi(self):
        import approval as a,io
        from docx import Document
        d=Document();p=d.add_paragraph();p.add_run('123');p.add_run('456');p.add_run('789')
        b=io.BytesIO();d.save(b)
        for old,new in [('234567','x'),('123','1234'),('456',''),('789','78'),('3456','3AB56')]:
            raw=a.word_change(b.getvalue(),[(old,new)])
            self.assertEqual(Document(io.BytesIO(raw)).paragraphs[0].text,'123456789'.replace(old,new))
    def test_backup_failure(self):
        import approval as a
        p,s,r=a.snapshot(self.key)
        with patch.object(a,'backup',side_effect=OSError('full')),patch.object(a,'replace_file') as replace:
            self.assertRaises(OSError,a.commit_edit,self.key,p,s,r,b'new',Mock())
            replace.assert_not_called()
            self.assertEqual(p.read_bytes(),r)
    def test_locked(self):
        import approval as a
        p,s,r=a.snapshot(self.key)
        with patch.object(a,'backup',return_value='test'),patch.object(a,'replace_file',side_effect=PermissionError()):
            self.assertRaises(PermissionError,a.commit_edit,self.key,p,s,r,b'new',Mock())
            self.assertEqual(p.read_bytes(),r)
            self.assertEqual(list(p.parent.glob('.paperlink-*.tmp')),[])
    def test_word_owner(self):
        import approval as a
        (self.d/'abc.docx').write_bytes(b'test')
        (self.d/'~$c.docx').touch()
        self.assertRaises(ValueError,a.snapshot,'桌面/abc.docx')
    def test_whole_word(self):
        import approval as a,asyncio,contextlib
        from unittest.mock import AsyncMock
        from docx import Document
        p=self.d/'原稿.docx';q=self.w/'定稿.docx'
        p.write_bytes(paper.plain_word('旧稿'))
        d=Document();d.add_heading('新稿',0);d.add_table(rows=1,cols=1).cell(0,0).text='已修改';d.sections[0].header.paragraphs[0].text='页眉';d.save(q)
        old=p.read_bytes();new=q.read_bytes()
        with contextlib.ExitStack() as stack:
            if os.name!='nt':
                fake=Mock();fake.CryptProtectData.side_effect=lambda b,*args:b
                fake.CryptUnprotectData.side_effect=lambda b,*args:('',b)
                stack.enter_context(patch.dict(sys.modules,{'win32crypt':fake}))
                stack.enter_context(patch.object(a,'replace_file',os.replace))
            stack.enter_context(patch.object(a,'popup',AsyncMock(return_value=True)))
            r=asyncio.run(paper.replace_document('桌面/原稿.docx',a.digest(old),'整稿覆盖',q.name,a.digest(new)))
            self.assertEqual(p.read_bytes(),new)
            self.assertEqual(q.read_bytes(),new)
            self.assertEqual(list(self.d.glob('*.docx')),[p])
            asyncio.run(paper.edit_document('桌面/原稿.docx',r['sha256'],[],'还原',r['backup_id']))
            self.assertEqual(p.read_bytes(),old)
    def test_whole_text(self):
        import approval as a,asyncio
        from unittest.mock import AsyncMock
        p=self.d/'论文.docx'
        p.write_bytes(paper.plain_word('原来的论文'))
        sha=a.digest(p.read_bytes())
        args=('桌面/论文.docx',sha)
        for bad in ['','  ']:
            self.assertRaises(ValueError,asyncio.run,paper.replace_document(*args,new_text=bad))
        preview=asyncio.run(paper.replace_document(*args,new_text='完整的新稿'))
        self.assertEqual(preview['new_chars'],5)
        self.assertEqual(a.digest(p.read_bytes()),sha)
        with patch.object(a,'popup',AsyncMock(return_value=True)),patch.object(a,'backup',return_value='demo'),patch.object(a,'replace_file',os.replace):
            asyncio.run(paper.replace_document(*args,'整稿覆盖',new_text='完整的新稿'))
        self.assertEqual(paper.read_draft(args[0])['text'],'完整的新稿')
    def test_whole_source_changed(self):
        import approval as a,asyncio
        p=self.w/'new.txt';p.write_bytes(b'new')
        async def swap(msg):
            p.write_bytes(b'other')
            return True
        with patch.object(a,'popup',swap),patch.object(a,'backup') as backup:
            self.assertRaises(ValueError,asyncio.run,paper.replace_document(self.key,a.digest(b'original'),'整稿覆盖',p.name,a.digest(b'new')))
            backup.assert_not_called()
            self.assertEqual(self.dfile.read_bytes(),b'original')
    def test_whole_decline(self):
        import approval as a,asyncio
        from unittest.mock import AsyncMock
        with patch.object(a,'popup',AsyncMock(return_value=False)),patch.object(a,'backup') as backup:
            asyncio.run(paper.replace_document(self.key,a.digest(b'original'),'整稿覆盖',new_text='new'))
            backup.assert_not_called()
            self.assertEqual(self.dfile.read_bytes(),b'original')
    def test_raw_docx(self):
        import io,zipfile,hashlib,base64,approval
        from docx import Document
        from docx.opc.part import Part
        from docx.opc.constants import RELATIONSHIP_TYPE as RT,CONTENT_TYPE as CT
        from docx.opc.packuri import PackURI
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        doc=Document()
        doc.add_heading('版式核验',0)
        doc.add_table(rows=1,cols=2).cell(0,1).text='表格'
        line=doc.add_paragraph()
        line.add_run('样张').bold=True
        ref=OxmlElement('w:footnoteReference');ref.set(qn('w:id'),'1')
        line.add_run()._r.append(ref)
        part=Part(PackURI('/word/footnotes.xml'),CT.WML_FOOTNOTES,
            '<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:footnote w:id="1"><w:p><w:r><w:t>注释</w:t></w:r></w:p></w:footnote></w:footnotes>'.encode(),doc.part.package)
        doc.part.relate_to(part,RT.FOOTNOTES)
        doc.add_picture(io.BytesIO(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')))
        stream=io.BytesIO();doc.save(stream);raw=stream.getvalue()
        sha=hashlib.sha256(raw).hexdigest()
        name='样张.docx'
        with patch.object(approval,'signal_pet') as signal:
            for i in range(0,len(raw),8192):
                r=paper.deliver_file(name,sha,len(raw),i,base64.b64encode(raw[i:i+8192]).decode())
                if 'next_offset' in r:self.assertFalse((self.d/name).exists())
            self.assertEqual([x.args[0] for x in signal.call_args_list],['send','delivered'])
        self.assertEqual(r['sha256'],sha)
        self.assertEqual((self.d/name).read_bytes(),raw)
        with zipfile.ZipFile(self.d/name) as z:
            self.assertIn('word/media/image1.png',z.namelist())
            self.assertIn('word/footnotes.xml',z.namelist())
        self.assertEqual(Document(self.d/name).tables[0].cell(0,1).text,'表格')
    def test_delivery_limits(self):
        import base64,hashlib,space
        raw=b'new';sha=hashlib.sha256(raw).hexdigest()
        for name in ['x.docx','x.exe','../a.md','a.cmd','x.png','x.blend','x.txt:extra','a.lnk']:
            self.assertRaises(Exception,space.deliver,name,sha,3,0,'bmV3')
        for digest,offset,chunk in [('0'*64,0,'bmV3'),(sha,0,'!!'),(sha,1,'YQ==')]:
            self.assertRaises(ValueError,space.deliver,'a.txt',digest,3,offset,chunk)
        for _ in range(2):
            self.assertEqual(space.deliver('a.txt',sha,3,0,'bmV3')['name'],'桌面/a (2).txt')
        self.assertEqual(self.dfile.read_bytes(),b'original')
        self.assertFalse((self.d/'a (3).txt').exists())
        self.readers.write_text('[]')
        self.assertRaises(ValueError,space.deliver,'a.txt',sha,3,0,'bmV3')
    def test_model(self):
        import approval as a,asyncio
        from unittest.mock import AsyncMock
        for data in [dict(kind='python'),dict(kind='box',code='x'),dict(kind='box',size=[0,1,1]),dict(kind='mesh',vertices=[[0,0,0]]*3,faces=[[0,1,3]])]:
            with self.assertRaises(ValueError):ops.scene_spec([paper.Part(**data)])
        items=[paper.Part(kind='sphere')]
        compile(ops.SCENE,'scene','exec')
        with patch.object(a,'resolve_apps',return_value=[(Path('blender.exe'),'key')]),patch.object(a,'popup',AsyncMock(return_value=False)),patch.object(ops,'build_blend') as build:
            self.assertIn('未执行',asyncio.run(paper.blender_model('样稿.blend',items))['status'])
            build.assert_not_called()
        with patch.object(a,'resolve_apps',side_effect=[[(Path('blender.exe'),'key')],[(Path('blender.exe'),'changed')]]),patch.object(a,'popup',AsyncMock(return_value=True)),patch.object(ops,'build_blend') as build:
            self.assertRaises(ValueError,asyncio.run,paper.blender_model('样稿.blend',items))
            build.assert_not_called()
    def test_events(self):
        import approval as a,asyncio
        from unittest.mock import AsyncMock
        compile(a.CARD,'card','exec')
        self.assertEqual(sorted(v[0] for v in a.EVENTS.values()),list(range(1,14)))
        with patch.object(a,'signal_pet') as notify,patch.object(a,'popup',AsyncMock(return_value=False)):
            paper.read_draft(self.key)
            self.assertRaises(Exception,paper.read_draft,'桌面/不存在.txt')
            asyncio.run(paper.request_action('删除',self.key,None,'电脑'))
            self.assertEqual([x.args[0] for x in notify.call_args_list],['read','done','read','error','cancel'])
            ops.recycle.assert_not_called()
    def test_original(self):
        import approval as a,asyncio,base64
        from unittest.mock import AsyncMock
        raw=os.urandom(70000)
        p=self.d/'材料.pdf';p.write_bytes(raw)
        def get(cursor='',name='桌面/材料.pdf'):return asyncio.run(paper.read_original(name,cursor))
        with patch.object(a,'popup',AsyncMock(return_value=False)):
            self.assertRaises(ValueError,get)
        with patch.object(a,'popup',AsyncMock(return_value=True)) as ask,patch.object(a,'seal_cursor',lambda r:json.dumps(r)),patch.object(a,'unseal_cursor',json.loads):
            first=get();token=first['next_cursor']
            last=get(token)
            self.assertFalse(last['next_cursor'])
            self.assertEqual(last['offset'],49152)
            self.assertEqual(base64.b64decode(first['chunk_b64'])+base64.b64decode(last['chunk_b64']),raw)
            self.assertEqual(last['sha256'],a.digest(raw))
            self.assertRaises(ValueError,get,token,self.key)
            expired=json.loads(token);expired[-1]=0
            self.assertRaises(ValueError,get,json.dumps(expired))
            p.write_bytes(b'changed')
            self.assertRaises(ValueError,get,token)
            self.readers.write_text('[]')
            self.assertRaises(ValueError,get,token)
            ask.assert_awaited_once()
    def test_original_cursor(self):
        import approval as a
        if os.name=='nt':
            row=['file','sha',49152,10000]
            self.assertEqual(a.unseal_cursor(a.seal_cursor(row)),row)
    def test_extra_read_only(self):
        for ext in ['png','jpg','pptx','csv','webp','doc','xls','epub']:
            n='例子.'+ext
            (self.d/n).write_bytes(b'data')
            key='桌面/'+n
            self.assertIn(key,paper.list_drafts()['names'])
            self.assertRaises(ValueError,paper.checked,key,True)
            self.assertRaises(ValueError,ops.source,key)
        self.assertRaises(ValueError,paper.checked,'桌面/test.exe')
    def test_word_review(self):
        import zipfile
        p=self.d/'例子.docx'
        with zipfile.ZipFile(p,'w') as z:
            def put(n,xml):
                z.writestr('word/'+n+'.xml','<w:root xmlns:w="urn:w">'+xml+'</w:root>')
            put('document','<w:p><w:commentRangeStart w:id="1"/><w:t>甲</w:t></w:p><w:p><w:t>乙</w:t><w:commentRangeEnd w:id="1"/><w:del w:author="A"><w:delText>删</w:delText></w:del></w:p>')
            put('comments','<w:comment w:id="1" w:author="A"><w:p w:paraId="aa"><w:t>核对</w:t></w:p></w:comment><w:comment w:id="2"><w:p w:paraId="bb"><w:t>已查</w:t></w:p></w:comment>')
            put('commentsExtended','<w:commentEx w:paraId="bb" w:paraIdParent="aa"/>')
            put('footnotes','<w:footnote w:id="1"><w:p><w:t>注释</w:t></w:p></w:footnote>')
        def read(view):return paper.read_draft('桌面/例子.docx',word_view=view)['text']
        one,two=map(json.loads,read('批注').splitlines())
        self.assertEqual(one['anchor']['quote'],'甲\n乙')
        self.assertEqual(two['reply_to'],'1')
        self.assertEqual(two['anchor'],one['anchor'])
        self.assertIn('删',read('修订'))
        self.assertIn('注释',read('附文'))
        self.assertIn('commentRangeStart',read('格式'))
    def test_resume7(self):
        import space,hashlib,base64
        raw=b'first last';sha=hashlib.sha256(raw).hexdigest()
        def send(i,b):return space.deliver('ok.txt',sha,len(raw),i,base64.b64encode(b).decode())
        self.assertEqual(send(0,raw[:6])['next_offset'],6)
        self.assertEqual(send(-1,b'')['next_offset'],6)
        self.assertEqual(send(0,raw[:6])['next_offset'],6)
        self.assertRaises(ValueError,send,0,b'wrong')
        self.assertFalse((self.d/'ok.txt').exists())
        self.assertEqual(send(6,raw[6:])['sha256'],sha)
        self.assertEqual((self.d/'ok.txt').read_bytes(),raw)
        self.assertRaises(ValueError,space.deliver,'big.txt',sha,space.MAX_FILE+1,-1,'')
    def test_embedded7(self):
        import space,zipfile,io,approval as a
        from docx import Document
        from openpyxl import Workbook
        wb=Workbook();wb.active['A1']='示例';xlsx=io.BytesIO();wb.save(xlsx)
        doc=Document();doc.add_paragraph('需要调整的文字');sample=io.BytesIO();doc.save(sample)
        def embed(child,program='Excel.Sheet.12',target='embeddings/item.xlsx'):
            out=io.BytesIO()
            with zipfile.ZipFile(sample) as src,zipfile.ZipFile(out,'w') as dest:
                for n in src.namelist():
                    data=src.read(n)
                    if n=='word/document.xml':
                        data=data.replace(b'</w:body>',('<w:p><w:r><w:object><o:OLEObject xmlns:o="urn:schemas-microsoft-com:office:office" Type="Embed" ProgID="'+program+'" r:id="rIdTest"/></w:object></w:r></w:p></w:body>').encode())
                    if n=='word/_rels/document.xml.rels':
                        data=data.replace(b'</Relationships>',('<Relationship Id="rIdTest" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/package" Target="'+target+'"/></Relationships>').encode())
                    if n=='[Content_Types].xml':
                        data=data.replace(b'</Types>',b'<Default Extension="xlsx" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"/></Types>')
                    dest.writestr(n,data)
                dest.writestr('word/embeddings/item.xlsx',child)
            return out.getvalue()
        raw=embed(xlsx.getvalue());space.validate_bytes(raw,'.docx')
        updated=a.word_change(raw,[('需要调整','已经调整')])
        with zipfile.ZipFile(io.BytesIO(updated)) as z:self.assertEqual(z.read('word/embeddings/item.xlsx'),xlsx.getvalue())
        self.assertRaises(ValueError,space.validate_bytes,embed(xlsx.getvalue(),'Package'),'.docx')
        self.assertRaises(ValueError,space.validate_bytes,embed(xlsx.getvalue(),target='https://invalid.example/test'),'.docx')
        with zipfile.ZipFile(xlsx,'a') as zz:zz.writestr('xl/vbaProject.bin',b'inert')
        self.assertRaises(ValueError,space.validate_bytes,embed(xlsx.getvalue()),'.docx')
    def test_layout7(self):
        import io,approval as a,zipfile
        from docx import Document
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        doc=Document()
        doc.add_paragraph('一样')
        doc.add_paragraph('一样')
        doc.add_paragraph('下一段')
        p=doc.add_paragraph()
        def anchor(tag):
            e=OxmlElement('w:'+tag);e.set(qn('w:id'),'7');p._p.append(e)
        p.add_run('前文')
        anchor('commentRangeStart');p.add_run('批注句').bold=True;anchor('commentRangeEnd')
        mark=OxmlElement('w:footnoteReference');mark.set(qn('w:id'),'1');p.add_run()._r.append(mark)
        p.add_run('后文')
        rev=OxmlElement('w:ins');rev.set(qn('w:id'),'2');p._p.append(rev)
        r=OxmlElement('w:r');rev.append(r);t=OxmlElement('w:t');t.text='修订';r.append(t)
        prot=OxmlElement('w:documentProtection');prot.set(qn('w:enforcement'),'0');doc.settings.element.append(prot)
        b=io.BytesIO();doc.save(b);raw=b.getvalue()
        changes=[('一样','不同'),('下一段\n前文','下段\n开头'),('批注句','修改句'),('后文','结尾')]
        updated=a.prepare_change(raw,'.docx',changes,[2,0,0,0])
        paragraphs=Document(io.BytesIO(updated)).paragraphs
        self.assertEqual([p.text for p in paragraphs[:3]],['一样','不同','下段'])
        self.assertTrue(paragraphs[3].runs[1].bold)
        with zipfile.ZipFile(io.BytesIO(updated)) as z:
            xml=z.read('word/document.xml').decode()
            for part in ('commentRangeStart','commentRangeEnd','footnoteReference','修订','修改句','结尾'):self.assertIn(part,xml)
        for changes in [[('一样','不同')],[('后文修订','替换')],[('前文批注句','整体替换')],[('下一段\n前文','合并')]]:
            self.assertRaises(ValueError,a.prepare_change,raw,'.docx',changes)
        prot.set(qn('w:enforcement'),'1');b=io.BytesIO();doc.save(b)
        self.assertRaises(ValueError,a.prepare_change,b.getvalue(),'.docx',[('前文','调整')])
    def test_management7(self):
        import asyncio,approval as a
        from unittest.mock import AsyncMock
        def run(action,sources,target):
            return asyncio.run(paper.manage_files(action,sources,target))
        with patch.object(a,'popup',AsyncMock(return_value=False)):
            run('复制',[self.key],'桌面/no.txt');self.assertFalse((self.d/'no.txt').exists())
        with patch.object(a,'popup',AsyncMock(return_value=True)):
            run('新建文件夹',[],'桌面/资料')
            run('复制',[self.key],'桌面/资料/b.txt')
            run('重命名',['桌面/资料/b.txt'],'桌面/资料/副本.txt')
            run('重命名文件夹',['桌面/资料'],'桌面/材料')
            run('压缩',[self.key,'桌面/材料/副本.txt'],'桌面/合集.zip')
            self.assertEqual(paper.file_check('桌面/合集.zip')['count'],2)
            run('解压',['桌面/合集.zip'],'桌面/解压')
            self.assertEqual((self.d/'解压/副本.txt').read_bytes(),b'original')
            self.assertRaises(ValueError,run,'复制',[self.key],'桌面/解压/副本.txt')
            for n in ['资料/no.txt','桌面/../no.txt','桌面/x.exe','桌面/no.txt:stream']:
                self.assertRaises(ValueError,run,'复制',[self.key],n)
    def test_zip_guards7(self):
        import io,space,zipfile
        for name in ['../test.txt','x.exe','C:/x.txt','/x.txt','folder/CON.txt','folder\\test.txt','foo.zip']:
            buf=io.BytesIO()
            # Write a neutral placeholder to avoid platform path normalization at ZIP creation.
            placeholder='x'*len(name)
            with zipfile.ZipFile(buf,'w') as z:z.writestr(placeholder,b'x')
            sample=buf.getvalue().replace(placeholder.encode(),name.encode())
            with self.subTest(member=name):
                with zipfile.ZipFile(io.BytesIO(sample)) as z:self.assertEqual(z.infolist()[0].orig_filename,name)
                self.assertRaises(ValueError,space.validate_bytes,sample,'.zip')
    def test_binary_restore7(self):
        import asyncio,approval as a,contextlib
        from unittest.mock import AsyncMock
        old=b'%PDF-1.4\nold\n%%EOF';new=b'%PDF-1.4\nnew\n%%EOF'
        p=self.d/'原.pdf';p.write_bytes(old)
        (self.d/'新.pdf').write_bytes(new)
        with contextlib.ExitStack() as stack:
            if os.name!='nt':
                fake=Mock();fake.CryptProtectData.side_effect=lambda b,*args:b;fake.CryptUnprotectData.side_effect=lambda b,*args:('',b)
                stack.enter_context(patch.dict(sys.modules,{'win32crypt':fake}))
                stack.enter_context(patch.object(a,'replace_file',os.replace))
            stack.enter_context(patch.object(a,'popup',AsyncMock(return_value=True)))
            result=asyncio.run(paper.replace_document('桌面/原.pdf',a.digest(old),'整稿覆盖',source='桌面/新.pdf',source_sha256=a.digest(new)))
            self.assertEqual(p.read_bytes(),new)
            asyncio.run(paper.edit_document('桌面/原.pdf',a.digest(new),[],'还原',result['backup_id']))
            self.assertEqual(p.read_bytes(),old)
    def test_revoked7(self):
        import space,base64,hashlib
        (self.d/'文件').mkdir()
        def send():return space.deliver('桌面/文件/稿.txt',hashlib.sha256(b'abc').hexdigest(),3,0,'YWJj')
        self.assertRaises(ValueError,send)
        (paper.home/'allow-subdelivery').touch()
        self.assertEqual(send()['name'],'桌面/文件/稿.txt')
        _,commit=ops.manager_plan('复制',[self.key],'桌面/文件/第二份.txt')
        self.readers.write_text('[]')
        self.assertRaises(ValueError,commit)
        self.assertFalse((self.d/'文件/第二份.txt').exists())
    def test_conflict7(self):
        _,commit=ops.manager_plan('移动',[self.key],'桌面/新.txt')
        self.dfile.write_bytes(b'changed')
        self.assertRaises(ValueError,commit)
        self.assertFalse((self.d/'新.txt').exists())
        ops.recycle.assert_not_called()
    def test_progress7(self):
        import asyncio,approval as a,base64
        from unittest.mock import AsyncMock
        with patch.object(a,'popup',AsyncMock(return_value=True)) as pop,patch.object(a,'seal_cursor',json.dumps),patch.object(a,'unseal_cursor',json.loads):
            r=asyncio.run(paper.read_original(self.key,'',3,2))
            self.assertEqual(base64.b64decode(r['chunk_b64']),b'igi')
            self.assertEqual(r['next_offset'],5)
            r=asyncio.run(paper.read_original(self.key,r['next_cursor'],3))
            self.assertEqual(r['progress'],100)
            self.assertFalse(r['next_cursor'])
            pop.assert_awaited_once()
if __name__=='__main__':unittest.main()
