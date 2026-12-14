import tempfile,sys,json,os,shutil,unittest
from unittest.mock import patch,Mock
from pathlib import Path
import paper,pl3_actions as ops
class Checks(unittest.TestCase):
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
if __name__=='__main__':unittest.main()
