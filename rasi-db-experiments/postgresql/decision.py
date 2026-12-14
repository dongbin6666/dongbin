"""Freeze maintenance decisions from the visibility cohort before measuring the last cohort."""
import gzip,json,hashlib,math,random
from pathlib import Path
from statistics import median as med
from itertools import product
def fit(vis):
    src=sorted(Path(vis).glob('run_*.json.gz'))
    cohort=[json.loads(gzip.decompress(p.read_bytes())) for p in src]
    levels=[.001,.3,.75]
    assert sorted((r['seed'],r['hot']) for r in cohort)==list(product(range(201,206),levels))
    result={}
    for h in levels:
        part=[r for r in cohort if r['hot']==h]
        cost=med(x['vacuum_ms']['X'] for x in part)
        gap=med(med(x['dirty']['ms']['X']['Q2'])-med(x['vacuum']['ms']['X']['Q2']) for x in part)
        minimum=(math.floor(cost/gap)+1) if gap>0 else None
        result[str(h)]=dict(gap=gap,cost=cost,min_reads=minimum)
    return {'rules':result,'sources':{x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in src}}
def decide(model,h,b):
    d=model['rules'][str(h)]
    return 'maintain' if b*d['gap']>d['cost'] else 'skip'
def cases():
    keys=list(product(range(301,306),[.001,.3,.75],[1,4,16]))
    random.Random(12422).shuffle(keys)
    return keys
