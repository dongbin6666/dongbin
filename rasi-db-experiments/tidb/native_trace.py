"""Read-only tracing of our own serialized SQLite snapshot with the public C API.
No Python object internals. One prepare/step/finalize per query. Never time the main runs here.
"""
import ctypes as C
from ctypes.util import find_library
import os
import sqlite3
import _sqlite3
from pathlib import Path
from engine import canonical

P=C.c_void_p
I=C.c_int
LL=C.c_longlong
S=C.c_char_p
IP=C.POINTER(I)
CALLBACK=C.CFUNCTYPE(I,C.c_uint,P,P,P)


def library():
    if os.name=='nt':
        path=Path(_sqlite3.__file__).with_name('sqlite3.dll')
        if not path.is_file():
            raise OSError('Expected sqlite3.dll beside _sqlite3.pyd')
    else:
        path=find_library('sqlite3')
        if not path:
            raise OSError('Shared SQLite library missing')
    lib=C.CDLL(str(path))
    def bind(fn,restype,*args):
        f=getattr(lib,'sqlite3_'+fn)
        f.restype=restype
        f.argtypes=list(args)
    bind('libversion',S)
    bind('sourceid',S)
    bind('open',I,S,C.POINTER(P))
    bind('close',I,P)
    bind('errmsg',S,P)
    bind('deserialize',I,P,S,P,LL,LL,C.c_uint)
    bind('trace_v2',I,P,C.c_uint,CALLBACK,P)
    bind('prepare_v2',I,P,S,I,C.POINTER(P),C.POINTER(S))
    bind('step',I,P)
    bind('column_count',I,P)
    bind('column_type',I,P,I)
    bind('column_int64',LL,P,I)
    bind('stmt_readonly',I,P)
    bind('stmt_status',I,P,I,I)
    bind('db_status',I,P,I,IP,IP,I)
    bind('finalize',I,P)
    if lib.sqlite3_libversion().decode()!=sqlite3.sqlite_version:
        raise RuntimeError('C and Python SQLite versions differ')
    return lib


def trace(db,queries,checksums):
    if db.ti:
        raise ValueError('native SQLite trace requires SQLite')
    lib=library()
    if db.rows('select sqlite_source_id()')[0][0]!=lib.sqlite3_sourceid().decode():
        raise RuntimeError('SQLite source id mismatch')
    mem=C.create_string_buffer(db.conn.serialize())
    handle=P()
    def check(rc):
        if rc!=0:
            raise RuntimeError((rc,lib.sqlite3_errmsg(handle).decode() if handle else 'open'))
    def page_status(code):
        cur,hi=I(),I()
        check(lib.sqlite3_db_status(handle,code,C.byref(cur),C.byref(hi),0))
        return cur.value
    events=[]
    @CALLBACK
    def callback(code,ctx,statement,extra):
        if code==1:
            events.append(['stmt',None])
        elif code==2:
            events.append(['profile_ns',C.cast(extra,C.POINTER(LL))[0]])
        return 0
    def execute(sql,readonly=True):
        stmt=P()
        check(lib.sqlite3_prepare_v2(handle,sql.encode('utf8'),-1,C.byref(stmt),None))
        try:
            if readonly and not lib.sqlite3_stmt_readonly(stmt):
                raise ValueError('read-only benchmark queries required')
            events.clear()
            hits=page_status(7)
            misses=page_status(8)
            rows=[]
            while True:
                rc=lib.sqlite3_step(stmt)
                if rc==101:
                    break
                if rc!=100:
                    check(rc)
                rows.append(tuple(None if lib.sqlite3_column_type(stmt,j)==5
                                  else lib.sqlite3_column_int64(stmt,j)
                                  for j in range(lib.sqlite3_column_count(stmt))))
            counters={k:lib.sqlite3_stmt_status(stmt,n,0) for k,n in
                      [('fullscan_steps',1),('sorts',2),('autoindex_rows',3),('vm_steps',4),('runs',6)]}
            counters.update(hits=page_status(7)-hits,misses=page_status(8)-misses,
                            events=list(events),checksum=canonical(rows))
            return counters
        finally:
            check(lib.sqlite3_finalize(stmt))
    check(lib.sqlite3_open(b':memory:',C.byref(handle)))
    try:
        # SQLITE_DESERIALIZE_READONLY=4. mem remains live until sqlite3_close.
        check(lib.sqlite3_deserialize(handle,b'main',C.cast(mem,P),len(mem)-1,len(mem)-1,4))
        execute('PRAGMA automatic_index=OFF',False)
        check(lib.sqlite3_trace_v2(handle,3,callback,None))
        out={}
        for name,sql in queries.items():
            execute(sql)
            stats=execute(sql)
            if stats['checksum']!=checksums[name] or [e[0] for e in stats['events']]!=['stmt','profile_ns']:
                raise RuntimeError(('inconsistent native trace',name,stats))
            if stats['runs']!=1 or stats['autoindex_rows']!=0:
                raise RuntimeError(('trace setup error',name))
            out[name]=stats
        return out
    finally:
        check(lib.sqlite3_close(handle))
