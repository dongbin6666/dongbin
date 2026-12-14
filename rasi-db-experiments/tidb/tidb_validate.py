"""Isolated TiDB validation: smoke, optional full run, independent cohort and trace audit."""
import sys
import json
import os
import time
import platform
import subprocess
import argparse
import hashlib
from pathlib import Path
from contextlib import closing
from engine import DB

def schedule(full):
    jobs=[('smoke','run.py',True),('cohort_smoke','validation.py',True)]
    if full:
        jobs.extend([('matrix','run.py',False),('holdout','validation.py',False)])
    return jobs

def main():
    p=argparse.ArgumentParser()
    p.add_argument('new_folder',type=Path)
    p.add_argument('--full',action='store_true')
    args=p.parse_args()
    root=args.new_folder.resolve()
    root.mkdir(exist_ok=False,parents=True)
    here=Path(__file__).resolve().parent
    started=time.time()
    def call(name,cmd):
        with (root/(name+'.txt')).open('x',encoding='utf8') as f:
            result=subprocess.run([sys.executable,'-B',str(here/cmd[0]),*cmd[1:]],
                                   stdout=f,stderr=subprocess.STDOUT,env={**os.environ,'PYTHONUTF8':'1'})
        if result.returncode!=0:
            raise RuntimeError('Inspect '+name+'.txt before continuing')
    with closing(DB('tidb')) as db:
        meta=dict(version=db.rows('SELECT tidb_version()')[0][0],port=int(os.getenv('RASI_PORT','4000')),
                  engine=db.version,driver_python=sys.version,operating_system=platform.platform(),
                  logical_cpu=os.cpu_count(),start_unix=started)
        try:
            meta['component_counts']=db.rows('SELECT TYPE,VERSION,COUNT(*) FROM information_schema.cluster_info GROUP BY TYPE,VERSION')
        except Exception as e:
            meta['component_counts_unavailable']=type(e).__name__
        (root/'server.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2,default=str),encoding='utf8')
    for name,script,smoke in schedule(args.full):
        folder=str(root/name)
        print('Run',name,flush=True)
        call(name,[script,'--out',folder,'--engine','tidb']+(['--smoke'] if smoke else []))
        call(name+'_audit',['audit.py' if script=='run.py' else 'validate_results.py',folder])
        if not smoke and script=='run.py':
            call('matrix_details',['details.py',folder])
        print('Audited',name,flush=True)
    (root/'elapsed_seconds.txt').write_text(str(time.time()-started),encoding='utf8')
    files=sorted(x for x in root.rglob('*') if x.is_file())
    manifest=''.join(hashlib.sha256(x.read_bytes()).hexdigest()+'  '+x.relative_to(root).as_posix()+'\n' for x in files)
    (root/'SHA256SUMS.txt').write_text(manifest,encoding='ascii')
    (root/'FINISHED').write_text('full\n' if args.full else 'smoke only\n',encoding='ascii')


if __name__=='__main__':
    main()
