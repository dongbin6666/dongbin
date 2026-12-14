"""Run non-overlapping scene shards in private PostgreSQL clusters on disjoint CPU sets."""
import os,subprocess,sys
from pathlib import Path
os.umask(0o077)
root=Path(sys.argv[1])
workers=int(sys.argv[2]) if len(sys.argv)>2 else 3
cpus=sorted(os.sched_getaffinity(0))
assert 1<=workers<=3 and len(cpus)>=2*workers
root.mkdir(parents=True,exist_ok=False)
jobs=[]
for rank in range(workers):
    cpu=','.join(str(a) for a in cpus[rank*2:rank*2+2])
    cmd=['taskset','-c',cpu,sys.executable,'-B','experiment.py','study',str(root/f'w{rank}'),str(rank),str(workers)]
    with (root/f'w{rank}.log').open('w') as f:
        jobs.append(subprocess.Popen(cmd,stdout=f,stderr=subprocess.STDOUT))
codes=[p.wait() for p in jobs]
print('exit status of workers',codes,flush=True)
if any(codes):sys.exit(1)
(root/'FINISHED').write_text('34\n')
