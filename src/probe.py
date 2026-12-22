import asyncio,tempfile,shutil,sys,json,os
from pathlib import Path
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
async def test():
    with tempfile.TemporaryDirectory(dir=os.environ.get("PAPERLINK_CHECK_DIR",str(Path(__file__).resolve().parent))) as temp:
        folder=Path(temp).resolve()
        w=folder/'work';d=folder/'extra';sub=d/'sub'
        w.mkdir();sub.mkdir(parents=True)
        (d/'a.txt').write_text('hello')
        (sub/'b.txt').write_text('sub')
        (folder/'folder.cfg').write_text(str(w),encoding='utf8')
        def allow(val): (folder/'readers.json').write_text(json.dumps([['测试目录',str(d),val]]))
        allow(False)
        if os.name!='nt':(w/'link.txt').symlink_to(d/'a.txt')
        f=folder/'paper.py'
        shutil.copyfile(Path(__file__).with_name('paper.py'),f)
        for n in ('approval.py','pl3_actions.py','space.py'):shutil.copyfile(Path(__file__).with_name(n),folder/n)
        # Test only against a temporary directory; no access to the real desktop.
        testdesk=folder/'desktop';testdesk.mkdir()
        code=f.read_text(encoding='utf8')
        f.write_text(code.replace("    app.run(transport='stdio')","    desktop_path=lambda:home/'desktop'\n    app.run(transport='stdio')"),encoding='utf8')
        params=StdioServerParameters(command=sys.executable,args=[str(f)],env={'PYTHONUTF8':'1'})
        async with stdio_client(params) as (r,wr),ClientSession(r,wr) as s:
            await s.initialize()
            assert len((await s.list_tools()).tools)==20
            assert {'disk_scan','disk_task'} <= {t.name for t in (await s.list_tools()).tools}
            assert 'read_original' in [t.name for t in (await s.list_tools()).tools]
            async def call(tool,error=False,**kwargs):
                out=await s.call_tool(tool,kwargs)
                assert bool(out.isError)==error,(tool,str(out.content)[:240])
                if not error and tool!='save_new_draft': return json.loads(out.content[0].text)
            assert (await call('file_check'))['version']=='7.3.1'
            assert (await call('confirmation_status'))['version']=='7.3.1'
            await call('disk_task',True,action='清理',target='../outside')
            await call('disk_task',True,action='清理',target='临时文件',mode='执行')
            assert (await call('find_documents',keyword='a.txt'))['total']==1
            import base64,hashlib
            blob=('排版不变'*6000).encode()
            sha=hashlib.sha256(blob).hexdigest()
            (folder/'readers.json').write_text(json.dumps([['桌面',str(testdesk),False]]))
            for offset in range(0,len(blob),49152):
                res=await call('deliver_file',name='稿.md',size=len(blob),offset=offset,sha256=sha,
                    chunk_b64=base64.b64encode(blob[offset:offset+49152]).decode())
                if offset==0:assert res['next_offset']==49152
            assert res['sha256']==sha and (testdesk/'稿.md').read_bytes()==blob
            await call('blender_model',True,name='sample.blend',objects=[dict(kind='sphere')])
            allow(False)
            assert (await call('list_launchers'))['apps']==[]
            await call('open_item',True,kind='软件',target='never-registered')
            await call('computer_report',True,section='无效请求')
            await call('request_action',True,action='删除',target='../test.txt')
            assert (await call('list_drafts'))['names']==['测试目录/a.txt']
            for name in ['测试目录/sub/b.txt','../a.txt','link.txt','C:/x.txt','NUL.txt','测试目录/../folder.cfg','x.txt:y.txt']:
                await call('read_draft',True,name=name)
            await call('save_new_draft',True,name='测试目录/c.txt',text='x')
            allow(True)
            assert (await call('read_draft',name='测试目录/sub/b.txt'))['text']=='sub'
            for ext in ['txt','docx','md','xlsx','pdf']:
                n='a.'+ext; content='春天来了' if ext!='txt' else '春天来了'*3000
                await call('save_new_draft',name=n,text=content)
                await call('save_new_draft',True,name=n,text='x')
                res=await call('read_draft',name=n)
                text=res['text']
                if res['next_offset']:text+=(await call('read_draft',name=n,offset=res['next_offset']))['text']
                assert content in text,text[:60]
            assert (await call('read_draft',name='测试目录/a.txt'))['text']=='hello'
            (folder/'readers.json').write_text('[]')
            await call('read_draft',True,name='测试目录/a.txt')
            assert (await call('list_drafts'))['total']==5
            key=(await call('read_draft',name='a.md'))['sha256']
            preview=await call('edit_document',name='a.md',sha256=key,edits=[dict(old='春天来了',new='下雨了')])
            assert preview['count']==1 and (w/'a.md').read_text(encoding='utf8')=='春天来了'
            whole=await call('replace_document',target='a.md',target_sha256=key,new_text='完整新稿')
            assert whole['new_chars']==4 and (w/'a.md').read_text(encoding='utf8')=='春天来了'
            await call('save_new_draft',name='map.xmind',text='课程\n\t阅读')
            assert (await call('find_documents',extension='xmind'))['total']==1
            result=await call('read_draft',name='map.xmind')
            assert '阅读' in result['text']
            assert (await call('edit_document',name='map.xmind',sha256=result['sha256'],edits=[dict(old='阅读',new='写作')]))['count']==1
            mapped=await call('xmind_map',name='styled.xmind',outline='中心\n\t一',operations='[{"op":"add","id":1,"title":"二"}]')
            assert mapped['topics']==3
        import mcp.types as types,re
        replies=['accept','decline','wrong','cancel']
        async def confirm(ctx,params):
            code=re.search(r'输入 (\d{6})',params.message).group(1)
            mode=replies.pop(0)
            if mode in ('decline','cancel'):return types.ElicitResult(action=mode)
            return types.ElicitResult(action='accept',content={'confirmation':code if mode=='accept' else '000000'})
        async with stdio_client(params) as (r,wr),ClientSession(r,wr,elicitation_callback=confirm) as s:
            await s.initialize()
            for expected in ['测试已确认','未获本次确认','未获本次确认','未获本次确认']:
                result=await s.call_tool('request_action',{'action':'确认测试','target':''})
                assert expected in result.content[0].text,result.content[0].text
            assert not replies
        print('MCP forms OK')
    print('MCP OK')
if __name__=='__main__':asyncio.run(test())
