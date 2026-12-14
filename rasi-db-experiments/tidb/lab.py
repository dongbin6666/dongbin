"""Launch a private, short-lived TiDB lab on the loopback interface. Ubuntu/Linux only."""
import os, sys, subprocess as sp, time, json, socket, urllib.request, signal, tempfile, pathlib
from pathlib import Path

base=Path(os.environ['RT']).resolve()
tools=base/'tools'
log=base/'logs'
data=base/'data'
port=15413
host='127.0.0.1'
ports=(port,port+1,port+2,port+3,port+4,port+5)
addr=lambda i:host+':'+str(ports[i])
url=lambda i:'http://'+addr(i)
def start():
    if (base/'lab.json').exists():
        raise ValueError("Use a fresh runtime directory")
    for d in (log,data): d.mkdir(exist_ok=True)
    for p in ports:
        with socket.socket() as s: s.bind((host,p))
    (base/'pd.toml').write_text('[replication]\nmax-replicas = 1\n')
    (base/'tikv.toml').write_text('''memory-usage-limit = "3GB"
[storage.block-cache]
capacity = "768MB"
[readpool.unified]
min-thread-count = 1
max-thread-count = 4
[raftstore]
store-pool-size = 2
apply-pool-size = 2
[rocksdb]
max-background-jobs = 2
[raftdb]
max-background-jobs = 2
''')
    procs=[]
    cpu=','.join(map(str,sorted(os.sched_getaffinity(0))[:8]))
    def spawn(name,args,health):
        binary=str(tools/(name+'-server'))
        args=[binary]+args+['--log-file='+str(log/(name+'.log'))]
        with (log/(name+'.console')).open('xb') as f:
            p=sp.Popen(['taskset','-c',cpu]+args, env={**os.environ,'GOMAXPROCS':'4','GOMEMLIMIT':'2GiB'},
                  cwd=base,stdin=sp.DEVNULL,stdout=f,stderr=sp.STDOUT,start_new_session=True)
        procs.append(dict(binary=binary,pid=p.pid,cpu=cpu,argv=args))
        (base/'lab.json').write_text(json.dumps(procs,indent=2))
        print('starting',name,p.pid,flush=True)
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for i in range(120):
            if p.poll() is not None: raise RuntimeError(name+' exited')
            try:
                with opener.open(health,timeout=2) as r:
                    if r.status==200: return
            except OSError: pass
            time.sleep(1)
        raise TimeoutError(name)
    try:
        spawn('pd',['--name=rasi-pd','--data-dir='+str(data/'pd'),'--client-urls='+url(2),
              '--peer-urls='+url(3),'--advertise-client-urls='+url(2),'--advertise-peer-urls='+url(3),
              '--initial-cluster=rasi-pd='+url(3),'--config='+str(base/'pd.toml')],url(2)+'/health')
        spawn('tikv',['--addr='+addr(4),'--advertise-addr='+addr(4),'--status-addr='+addr(5),
              '--pd='+addr(2),'--data-dir='+str(data/'tikv'),'--config='+str(base/'tikv.toml')],url(5)+'/status')
        spawn('tidb',['--host='+host,'--advertise-address='+host,'-P='+str(port),'--status-host='+host,
              '--status='+str(ports[1]),'--store=tikv','--path='+addr(2)],url(1)+'/status')
        print('TiDB ready',addr(0),flush=True)
    except BaseException:
        stop()
        raise
def stop():
    if not (base/'lab.json').exists(): return
    for x in reversed(json.loads((base/'lab.json').read_text())):
        pid=x['pid']
        def ours():
            try: return os.readlink('/proc/%d/exe'%pid)==x['binary'] and Path(x['binary']).parent==tools
            except FileNotFoundError: return False
        if ours():
            os.kill(pid,signal.SIGTERM)
            for _ in range(90):
                if not ours(): break
                time.sleep(1)
            if ours(): raise RuntimeError('check running lab process '+str(pid))
            print('stopped',Path(x['binary']).name,flush=True)
if __name__=='__main__':
    {'start':start,'stop':stop}[sys.argv[1]]()
