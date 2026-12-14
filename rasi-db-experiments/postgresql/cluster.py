"""Create an isolated, non-networked PG instance. Never uses an existing PGDATA."""
from pathlib import Path
import hashlib,os,sys,tempfile,subprocess as sp,shutil,json,platform,time,contextlib
import psycopg2
ROOT=Path(__file__).resolve().parent
def connect():
    c=psycopg2.connect(host=os.environ['RASI_SOCKET'],port=55417,dbname='postgres',user='rasi',application_name='rasipg')
    c.autocommit=True
    return c
def listen(cur):
    cur.execute("LOAD %s",(os.environ['RASI_HOOK'],))
    cur.execute("""SET client_min_messages=notice; SET auto_explain.log_level=notice;
    SET auto_explain.log_format=json; SET auto_explain.log_analyze=on;
    SET auto_explain.log_buffers=on; SET auto_explain.log_timing=on;
    SET auto_explain.log_wal=on; SET auto_explain.log_min_duration=0""")
def trace(cur,sql):
    c=cur.connection;c.notices.clear()
    cur.execute(sql);rows=cur.fetchall()
    notices=[n for n in c.notices if 'plan:' in n]
    assert len(notices)==1, c.notices
    n=notices[0]
    x=json.JSONDecoder().raw_decode(n[n.index('{'):])[0]
    assert x['Query Text']==sql and 'Actual Rows' in x['Plan']
    return {'sql':sql,'plan':x['Plan'],'duration_ms':float(n.split('duration:')[1].split()[0])},rows
@contextlib.contextmanager
def private(out):
    if os.geteuid()==0:raise RuntimeError('Run as an unprivileged user')
    os.umask(0o077)
    binpath=Path(os.environ['PGBIN']).resolve()
    pg=binpath/'pg_ctl'
    version=sp.check_output([binpath/'postgres','--version'],text=True).strip()
    if not version.startswith('postgres (PostgreSQL) 16.'):raise RuntimeError(version)
    source=ROOT/'auto_explain.c'
    assert hashlib.sha256(source.read_bytes()).hexdigest()=='f3924c4989c68809fe84801d97f0a319ea9073c3027c933c2c2c062a2cae800d'
    tmp=Path(tempfile.mkdtemp(prefix='rasi_pg_',dir='/tmp'))
    db=tmp/'db'
    hook=tmp/'auto_explain.so'
    os.environ['RASI_SOCKET']=str(tmp)
    os.environ['RASI_HOOK']=str(hook)
    out.mkdir(parents=True,exist_ok=False)
    print('instance',version,str(tmp),flush=True)
    inc=sp.check_output([binpath/'pg_config','--includedir-server'],text=True).strip()
    sp.run([os.environ.get('CC','gcc'),'-shared','-fPIC','-O2','-I'+inc,'-I'+str(binpath.parent/'include'),str(source),'-o',str(hook)],check=True)
    sp.run([binpath/'initdb','-D',db,'-U','rasi','--locale=C','-E','UTF8','--auth-local=trust','--auth-host=reject','--no-instructions'],check=True,stdout=sp.DEVNULL)
    with (db/'postgresql.conf').open('a') as f:
        f.write(f"""
listen_addresses=''
port=55417
unix_socket_directories='{tmp}'
unix_socket_permissions=0700
max_connections=16
shared_buffers='384MB'
work_mem='16MB'
maintenance_work_mem='64MB'
max_parallel_workers_per_gather=0
jit=off
track_io_timing=on
autovacuum=off
max_wal_size='1GB'
checkpoint_timeout='15min'
log_min_messages=warning
fsync=on
synchronous_commit=on
full_page_writes=on
""")
    sp.run([pg,'-D',db,'-l',tmp/'log','-w','start'],check=True)
    try:
        with contextlib.closing(connect()) as c:
            cur=c.cursor()
            cur.execute("""SELECT name,setting,unit FROM pg_settings WHERE name=ANY(%s) ORDER BY 1""",
              (['server_version','server_version_num','max_connections','shared_buffers','fsync','synchronous_commit','full_page_writes','work_mem','max_parallel_workers_per_gather','track_io_timing','autovacuum','random_page_cost','seq_page_cost','effective_cache_size','default_statistics_target','jit','block_size','checkpoint_timeout','max_wal_size','wal_compression','listen_addresses'],))
            info={'version':version,'python':sys.version.split()[0],'driver':psycopg2.__version__,'system':platform.platform(),
              'settings':cur.fetchall(),'cpu_set':sorted(os.sched_getaffinity(0)),'load':os.getloadavg(),
              'cpu':next((l.split(':')[1].strip() for l in Path('/proc/cpuinfo').read_text().splitlines() if l.startswith('model name')),'unknown')}
            (out/'environment.json').write_text(json.dumps(info,indent=1))
            listen(cur)
            tr,rows=trace(cur,'SELECT sum(x) FROM generate_series(1,100) AS g(x)')
            assert rows==[(5050,)]
            print('hook',tr['plan']['Node Type'],tr['duration_ms'],flush=True)
        yield
    finally:
        sp.run([pg,'-D',db,'-m','fast','-w','stop'],check=True)
        assert not (db/'postmaster.pid').exists()
        (out/'STOPPED').write_text('private postgres stopped\n')
        if tmp.parent==Path('/tmp') and tmp.name.startswith('rasi_pg_') and tmp.resolve()==tmp:
            shutil.rmtree(tmp)
if __name__=='__main__':
    with private(Path(sys.argv[1])):print('ready')
