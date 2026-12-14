"""Reproduce the published payload, or stage a new one locally. No network writes."""
import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ('paper.py', 'panel.py', 'space.py', 'approval.py', 'pl3_actions.py',
         'updater.py', 'check3.py', 'probe.py')


def build():
    files = {}
    for name in FILES:
        p = ROOT / 'src' / name
        if p.is_symlink():
            raise ValueError(name)
        code = p.read_text(encoding='utf-8')
        compile(code, name, 'exec')
        files[name] = code
    match = re.search(r'^VERSION="([0-9]+[.][0-9]+[.][0-9]+)"$', files['updater.py'], re.M)
    if not match:
        raise ValueError('Check updater.py VERSION')
    version = match.group(1)
    info = dict(product='PaperLink', version=version)
    raw = (json.dumps(dict(info, files=files), ensure_ascii=False, separators=(',', ':')) + '\n').encode()
    if len(raw) > 1500000:
        raise ValueError('Exceeds 5.0 updater size limit')
    info['sha256'] = hashlib.sha256(raw).hexdigest()
    return info, raw


def main():
    args = argparse.ArgumentParser()
    args.add_argument('--stage', action='store_true', help='Write a newer version under dist/')
    current = json.loads((ROOT / 'latest.json').read_text(encoding='utf-8'))
    info, raw = build()
    name = info['sha256'] + '.plupdate'
    if args.parse_args().stage:
        def numeric(v):
            return tuple(map(int, v.split('.')))
        if numeric(info['version']) <= numeric(current['version']):
            raise ValueError('Increment VERSION before staging')
        dest = ROOT / 'dist' / info['version']
        dest.mkdir(parents=True, exist_ok=False)
        (dest / name).write_bytes(raw)
        (dest / 'latest.json').write_bytes((json.dumps(info) + '\n').encode())
        print(dest)
    elif info != current or (ROOT / name).read_bytes() != raw:
        raise ValueError('Source, manifest and published package must match')
    print(info['version'], name)


if __name__ == '__main__':
    main()
