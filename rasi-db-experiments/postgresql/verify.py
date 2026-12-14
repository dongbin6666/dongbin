"""Offline integrity and recomputation checks against this edition's archive."""
import hashlib, subprocess, sys, tempfile
from pathlib import Path
P = Path(__file__).resolve().parent
def verify():
    if not __debug__:
        raise RuntimeError('Use Python without -O or PYTHONOPTIMIZE')
    rows = (P / 'SHA256SUMS.txt').read_text(encoding='utf8').splitlines()
    for row in rows:
        digest, name = row.split('  ', 1)
        path = (P / name).resolve()
        if not path.is_relative_to(P) or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError('Checksum mismatch: ' + name)
    print('PASS SHA256', len(rows), 'files',flush=True)
    with tempfile.TemporaryDirectory(prefix='pg_recompute_') as tmp:
        output=Path(tmp)/'analysis'
        for name in ['audit.py','maintenance.py']:
            subprocess.run([sys.executable,'-B',name,'results',str(output)],cwd=P,check=True)
        ref=P/'results'/'analysis'
        files=sorted(f.name for f in ref.iterdir() if f.is_file())
        assert len(files)==8 and files==sorted(f.name for f in output.iterdir())
        for f in files:
            if (output/f).read_bytes()!=(ref/f).read_bytes():
                raise ValueError('Archive and recomputation differ: '+f)
        print('PASS 7 CSV tables and counts.json matched byte for byte')
        from check_tables import check
        check(output)
if __name__=='__main__':
    verify()
