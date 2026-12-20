"""Reference transport adapter. Pass a synchronous MCP call returning the structured result.
No network setup or credentials. Never log chunks or resume tokens.
"""
import base64
import hashlib
import os
from pathlib import Path
import time

MAXIMUM = 8 << 30


def check(ok, why):
    if not ok:
        raise ValueError(why)


def file_hash(path):
    with path.open('rb') as fp:
        return hashlib.file_digest(fp, 'sha256').hexdigest()


def send(path, call, name=None, progress=None, block=49152):
    """Resume by name, digest and length. Retry transport errors only, never policy errors."""
    path = Path(path)
    size = path.stat().st_size
    check(0 < block <= 1 << 20 and 0 < size <= MAXIMUM, 'invalid size')
    key = dict(name=name or path.name, sha256=file_hash(path), size=size)
    expected = path.stat()
    offset = -1
    retries = 0
    with path.open('rb') as stream:
        while True:
            stat = os.fstat(stream.fileno())
            check((stat.st_mtime_ns, stat.st_size) == (expected.st_mtime_ns, size), 'source changed')
            chunk = b''
            if offset >= 0:
                stream.seek(offset)
                chunk = stream.read(block)
            try:
                result = call('deliver_file', **key, offset=offset,
                              chunk_b64=base64.b64encode(chunk).decode('ascii'))
            except (ConnectionError, TimeoutError):
                if retries >= 3:
                    raise
                retries += 1
                time.sleep(0.25 * retries)
                offset = -1
                continue
            if 'next_offset' not in result:
                check(result['sha256'] == key['sha256'] and result['bytes'] == size,
                      'destination verification failed')
                if progress:
                    progress(size, size)
                return result
            next_offset = result['next_offset']
            check(0 <= next_offset <= size and (offset == -1 or next_offset > offset), 'bad offset')
            offset = next_offset
            if progress:
                progress(offset, size)


def receive(name, path, call, progress=None, block=49152):
    """A single explicit approval. Resume an interrupted partial on a new approved run."""
    path = Path(path)
    check(not os.path.lexists(path) and 0 < block <= 1 << 20, 'invalid destination or block size')
    key = hashlib.sha256(name.encode()).hexdigest()[:20]
    part = path.with_name(path.name + '.' + key + '.part')
    check(not part.is_symlink(), 'linked partial')
    mode = 'r+b' if part.exists() else 'x+b'
    token = ''
    with part.open(mode) as stream:
        st = os.fstat(stream.fileno())
        check(st.st_nlink == 1 and st.st_size <= MAXIMUM, 'invalid partial')
        offset = st.st_size
        # Request the last byte again if a previous transfer stopped before final verification.
        if offset:
            offset -= 1
        stream.seek(offset)
        sha = None
        retries = 0
        while True:
            try:
                result = call('read_original', name=name, cursor=token, chunk_size=block,
                              start_at=0 if token else offset)
            except (ConnectionError, TimeoutError):
                if not token or retries >= 3:
                    raise
                retries += 1
                time.sleep(0.25 * retries)
                continue
            if sha is None:
                sha, size = result['sha256'], result['size']
            check(result['sha256'] == sha and result['offset'] == offset and
                  result['size'] == size and 0 <= offset < size <= MAXIMUM, 'source changed')
            chunk = base64.b64decode(result['chunk_b64'], validate=True)
            check(hashlib.sha256(chunk).hexdigest() == result['chunk_sha256'] and
                  0 < len(chunk) <= min(block, size - offset), 'bad chunk')
            stream.write(chunk)
            offset += len(chunk)
            token = result['next_cursor']
            if progress:
                progress(offset, size)
            if not token:
                check(offset == size, 'incomplete download')
                stream.truncate()
                stream.flush()
                os.fsync(stream.fileno())
                break
    check(file_hash(part) == sha, 'mismatched partial; keep it separate and choose a fresh target')
    if os.name == 'nt':
        part.rename(path)
    else:
        os.link(part, path)
        part.unlink()
    return path
