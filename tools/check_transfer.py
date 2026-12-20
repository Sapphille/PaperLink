"""Offline transport fault injection with temporary files and simulated consent."""
import asyncio
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch
from transfer import receive, send

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import approval
import paper


def run():
    with tempfile.TemporaryDirectory(dir=paper.home) as folder:
        root = Path(folder).resolve()
        desk = root / 'desktop'
        desk.mkdir()
        settings = root / 'folder.cfg'
        settings.write_text(str(root / 'work'), encoding='utf8')
        (root / 'readers.json').write_text(json.dumps([['桌面', str(desk), True]]), encoding='utf8')
        f = root / 'a.txt'
        f.write_bytes(b'abc' * 100000)
        failures = set()

        def call(tool, **args):
            if tool == 'read_original':
                result = asyncio.run(paper.read_original(**args))
            else:
                assert tool == 'deliver_file'
                result = paper.deliver_file(**args)
            if tool not in failures and (args.get('offset') == 49152 or args.get('cursor')):
                failures.add(tool)
                raise TimeoutError()
            return result

        with (patch.object(paper, 'home', root), patch.object(paper, 'config', settings),
              patch.object(paper, 'desktop_path', lambda: desk),
              patch.object(approval, 'popup', AsyncMock(return_value=True)) as ask,
              patch.object(approval, 'seal_cursor', json.dumps),
              patch.object(approval, 'unseal_cursor', json.loads)):
            name = send(f, call)['name']
            final = receive(name, root / 'out.txt', call)
            assert len(failures) == 2 and final.read_bytes() == f.read_bytes()
            ask.assert_awaited_once()
            print('Recovered both lost responses with one approval.')


if __name__ == '__main__':
    run()
