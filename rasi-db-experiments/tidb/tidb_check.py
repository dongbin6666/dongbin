"""Run the real server path on a fresh, isolated, loopback TiDB test instance."""
import argparse, os, sys, subprocess
from pathlib import Path
from contextlib import closing
from engine import DB

def main():
    p=argparse.ArgumentParser()
    p.add_argument('new_folder',type=Path)
    p.add_argument('--full',action='store_true',help='run the matrix after the smoke test passes')
    args=p.parse_args()
    root=args.new_folder.resolve()
    root.mkdir(parents=True,exist_ok=False)
    here=Path(__file__).resolve().parent
    with closing(DB('tidb')) as db:
        print('TiDB',db.version,flush=True)
        (root/'version.txt').write_text(str(db.rows('SELECT tidb_version()')[0][0]),encoding='utf8')
    def do(name,*extra):
        out=root/name
        subprocess.run([sys.executable,str(here/'run.py'),'--engine','tidb','--out',str(out),*extra],check=True)
        report=subprocess.check_output([sys.executable,str(here/'audit.py'),str(out)],text=True)
        (root/(name+'_audit.txt')).write_text(report,encoding='utf8')
        print(report)
    do('smoke','--smoke')
    if args.full:
        do('matrix')

if __name__=='__main__':
    main()
