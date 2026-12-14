"""Deterministic SQL workload for an isolated TiDB instance and a local SQLite rehearsal."""
import hashlib, json, os, random, re, sqlite3, time, uuid
from statistics import median

CAT={
 'i_shop':('orders',('shop_id',)),
 'i_buyer_time':('orders',('buyer_id','tick')),
 'i_state_time':('orders',('state_id','tick')),
 'i_t':('orders',('tick',)),
 'i_zone':('buyers',('zone_id',)),
 'i_buyer':('orders',('buyer_id',)),
 'i_state':('orders',('state_id',)),
 'i_cover':('orders',('shop_id','amount'))
}
PRIMARY=list(CAT)[:7]
HAND=['i_shop','i_buyer','i_state','i_zone']
COLUMNS={'buyers':{'id','zone_id'},'orders':{'id','shop_id','buyer_id','state_id','tick','amount'}}
WEIGHTS={'Q1':8,'Q2':1,'Q3':5,'Q4':3,'Q5':2,'Q6':1}


def queries(part,n):
    # 0 sample tuning, 1 full calibration, 2 final evaluation. Constants are internal.
    if part not in (0,1,2):
        raise ValueError(part)
    return {
      'Q1':f'SELECT SUM(amount) FROM orders WHERE shop_id={23+part*9}',
      'Q2':f'SELECT SUM(amount) FROM orders WHERE shop_id=1 AND amount>={200+part*73}',
      'Q3':f'SELECT SUM(amount) FROM orders WHERE buyer_id={105+part*4} AND tick>={n//4+part*53}',
      'Q4':f'SELECT SUM(o.amount) FROM buyers b JOIN orders o ON b.id=o.buyer_id WHERE b.zone_id={6+part}',
      'Q5':f'SELECT COUNT(*) FROM orders WHERE state_id={2+part} AND tick>={int(.94*n)+part*13}',
      'Q6':f'SELECT id,tick FROM orders WHERE tick<{n-100-17*part} ORDER BY tick DESC,id DESC LIMIT 30'
    }


def data(n,hot,seed):
    rng=random.Random(seed)
    buyers=[(j,rng.randrange(1,101)) for j in range(1,12001)]
    orders=[]
    for j in range(1,n+1):
        cold=rng.randrange(2,1002)
        shop=1 if rng.random()<hot else cold
        orders.append((j,shop,rng.randrange(1,12001),rng.randrange(1,6),j,rng.randrange(100,50001)))
    return buyers,orders


def sample(orders,seed):
    k=min(len(orders),1000000,max(20000,round(.05*len(orders))))
    return sorted(random.Random(seed+7829).sample(orders,k))


def canonical(rows):
    # The templates return integers, NULL, or exact integral Decimal SUMs.
    return hashlib.sha256(json.dumps([[None if v is None else int(v) for v in row]
                                      for row in rows]).encode()).hexdigest()


def regressed(a,b):
    return b-a>0.2 and b>a*1.10


def names(plan):
    used=set()
    for row in plan:
        text=' '.join(str(x) for x in row.values()).lower()
        used.update(n for n in CAT if re.search(r'\b'+re.escape(n)+r'\b',text))
    return used


class DB:
    def __init__(self,engine):
        self.ti=engine=='tidb'
        self.schema=None
        self.current=set()
        self.history=[]
        if not self.ti:
            self.conn=sqlite3.connect(':memory:',cached_statements=0)
            self.conn.execute('PRAGMA automatic_index=OFF')
            self.version=sqlite3.sqlite_version
        else:
            import pymysql
            self.conn=pymysql.connect(host='127.0.0.1',port=int(os.getenv('RASI_PORT','4000')),
                user=os.getenv('RASI_USER','root'),password=os.getenv('RASI_PASSWORD',''),
                autocommit=True,charset='utf8mb4',connect_timeout=6,read_timeout=300)
            self.version=self.rows('SELECT VERSION()')[0][0]
            if 'tidb' not in self.version.lower():
                self.conn.close()
                raise RuntimeError('Expected TiDB')
            s='rasi_lab_'+uuid.uuid4().hex
            self.rows('CREATE DATABASE '+s)
            self.schema=s
            self.rows('USE '+s)

    def close(self):
        try:
            if self.schema and re.fullmatch('rasi_lab_[a-f0-9]{32}',self.schema):
                self.rows('DROP DATABASE '+self.schema)
        finally:
            self.conn.close()

    def rows(self,sql,params=None,records=False):
        c=self.conn.cursor()
        try:
            c.execute(sql) if params is None else c.execute(sql,params)
            if not c.description:
                return []
            raw=c.fetchall()
            if records:
                return [dict(zip([x[0] for x in c.description],r)) for r in raw]
            return list(raw)
        finally:
            c.close()

    def load(self,buyers,orders):
        self.rows('CREATE TABLE buyers(id INTEGER PRIMARY KEY,zone_id INT NOT NULL)')
        self.rows('CREATE TABLE orders(id INTEGER PRIMARY KEY,shop_id INT NOT NULL,'
                  'buyer_id INT NOT NULL,state_id INT NOT NULL,tick INT NOT NULL,amount INT NOT NULL)')
        for table,items in [('buyers',buyers),('orders',orders)]:
            cols=','.join(['%s' if self.ti else '?']*len(items[0]))
            c=self.conn.cursor()
            try:
                for i in range(0,len(items),1000):
                    c.executemany('INSERT INTO '+table+' VALUES ('+cols+')',items[i:i+1000])
            finally:
                c.close()
            self.conn.commit()
            if self.rows('SELECT COUNT(*) FROM '+table)[0][0]!=len(items):
                raise ValueError('row count mismatch')
        self.stats()

    def stats(self):
        if self.ti:
            for table in COLUMNS:
                self.rows('ANALYZE TABLE '+table)
        else:
            self.rows('ANALYZE')

    def set_indexes(self,idx):
        idx=set(idx)
        if not idx<=CAT.keys():
            raise ValueError(idx)
        start=time.perf_counter()
        old=self.current.copy()
        for name in sorted(old-idx):
            table=CAT[name][0]
            self.rows('DROP INDEX '+name+(' ON '+table if self.ti else ''))
            self.current.remove(name)
        for name in sorted(idx-old):
            table,cols=CAT[name]
            self.rows('CREATE INDEX '+name+' ON '+table+' ('+','.join(cols)+')')
            self.current.add(name)
        if idx!=old:
            self.stats()
        self.history.append(dict(old=sorted(old),new=sorted(idx),ddl_analyze_s=time.perf_counter()-start))

    def plan(self,sql):
        return self.rows(("EXPLAIN FORMAT='verbose' " if self.ti else 'EXPLAIN QUERY PLAN ')+sql,records=True)

    def diag(self,sql):
        if self.ti:
            actual=self.rows('EXPLAIN ANALYZE '+sql,records=True)
            trace=self.rows("TRACE FORMAT='row' "+sql,records=True)
            if not actual or not trace:
                raise ValueError('missing TiDB execution trace')
            return dict(actual=actual,trace=trace)
        steps=[0]
        def callback():
            steps[0]+=100
            return 0
        self.conn.set_progress_handler(callback,100)
        try:
            self.rows(sql)
        finally:
            self.conn.set_progress_handler(None,0)
        return dict(vm_steps_rounded_down=steps[0])

    def measure(self,qs,reps,seed,ref=None,diagnose=False):
        plans={k:self.plan(sql) for k,sql in qs.items()}
        answer={k:canonical(self.rows(sql)) for k,sql in qs.items()}
        if ref is not None and answer!=ref:
            raise ValueError('warm-up result mismatch')
        samples={k:[] for k in qs}
        rng=random.Random(seed)
        for _ in range(reps):
            order=list(qs)
            rng.shuffle(order)
            for k in order:
                start=time.perf_counter_ns()
                rows=self.rows(qs[k])
                elapsed=(time.perf_counter_ns()-start)/1e6
                if canonical(rows)!=answer[k]:
                    raise ValueError('timed result mismatch: '+k)
                samples[k].append(elapsed)
        result=dict(indexes=sorted(self.current),sql=qs,plans=plans,checksums=answer,
                    ms=samples,med={k:median(v) for k,v in samples.items()})
        if diagnose:
            result['diagnostics']={k:self.diag(sql) for k,sql in qs.items()}
        if not self.ti:
            result['actual_index_bytes']=self.rows("SELECT coalesce(sum(pgsize),0) FROM dbstat WHERE name GLOB 'i_*'")[0][0]
        return result

    def advisor(self,qs,limit):
        # Per-query recommendation with frequency aggregation, not global native history.
        if not self.ti or self.current:
            raise RuntimeError('advisor requires a clean TiDB database')
        scores={}
        raw={}
        for q,sql in qs.items():
            rows=self.rows('RECOMMEND INDEX RUN FOR %s',(sql,),records=True)
            raw[q]=rows
            for row in rows:
                rec={k.lower():str(v) for k,v in row.items()}
                table=rec['table'].strip(chr(96)).lower()
                cols=tuple(v.strip().strip(chr(96)).lower() for v in rec['index_columns'].split(','))
                if table not in COLUMNS or not cols or not set(cols)<=COLUMNS[table]:
                    raise ValueError('Unexpected recommendation: '+str(row))
                signature=table,cols
                name=next((k for k,v in CAT.items() if v==signature),None)
                if name is None:
                    name='i_native_'+str(len(CAT))
                    CAT[name]=signature
                scores[name]=scores.get(name,0)+WEIGHTS[q]
        return sorted(scores,key=lambda k:(-scores[k],k))[:limit],raw
