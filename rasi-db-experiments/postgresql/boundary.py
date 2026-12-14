"""A separate stress cohort, chosen after the first holdback. Reuses the same frozen rule."""
import test_policy as tp
from experiment import *
def border():
    a=[(seed,h,b) for seed in range(401,406) for h,n in [(.3,(5,6)),(.75,(2,3))] for b in n]
    random.Random(10214).shuffle(a)
    return a
def main(vis,out):
    model=tp.fit(vis)
    with private(out):
        (out/'locked.json').write_text(json.dumps(model,indent=2))
        src=Path(__file__).parent
        hashes={f:hashlib.sha256((src/f).read_bytes()).hexdigest() for f in ('policy.py','cluster.py','workload.py','experiment.py','decision.py','test_policy.py','boundary.py')}
        (out/'protocol.json').write_text(json.dumps({'cases':border(),'mode':'stress','code':hashes,'query':rotation(61)['Q2']},indent=1))
        with contextlib.closing(connect()) as conn:
            c=conn.cursor();c.execute('SET client_min_messages=warning; SET default_statistics_target=500')
            for j,(seed,h,b) in enumerate(border()):
                r=tp.trial(c,model,seed,h,b)
                (out/('run_%03d_%03d_%02d.json.gz'%(seed,h*1000,b))).write_bytes(gzip.compress(json.dumps(r,separators=(',',':')).encode(),mtime=0))
                print('done',j+1,seed,h,b,r['choice'],[round(r['arms'][g]['cost'],3) for g in ['skip','maintain']],flush=True)
    (out/'COMPLETE').write_text('20\n')
if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    main(Path(sys.argv[1]),Path(sys.argv[2]))
