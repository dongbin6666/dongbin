"""Read the fields used by the Go CPU profile, per https://github.com/google/pprof/blob/main/proto/profile.proto ."""
import gzip,sys,json
from collections import Counter,defaultdict
from pathlib import Path

def varint(b,i):
    x=0
    for shift in range(0,70,7):
        n=b[i]; i+=1
        x+=(n&127)<<shift
        if n<128: return x,i
    raise ValueError('varint overflow')

def msg(b):
    d=defaultdict(list)
    i=0
    while i<len(b):
        tag,i=varint(b,i)
        if tag%8==0: v,i=varint(b,i)
        elif tag%8==2:
            n,i=varint(b,i)
            v=b[i:i+n]; i+=n
        elif tag%8 in (1,5):
            n=8 if tag%8==1 else 4
            v=b[i:i+n]; i+=n
        else: raise ValueError('unexpected wire type')
        d[tag//8].append(v)
    if i!=len(b): raise ValueError('truncated message')
    return d

def ints(xs):
    for b in xs:
        if isinstance(b,int):
            yield b
        else:
            i=0
            while i<len(b):
                x,i=varint(b,i)
                yield x

def read(path):
    p=msg(gzip.decompress(Path(path).read_bytes()))
    strings=[s.decode('utf8','replace') for s in p[6]]
    dims=[(strings[m[1][0]],strings[m[2][0]]) for m in map(msg,p[1])]
    idx=dims.index(('cpu','nanoseconds'))
    funcs={m[1][0]:strings[m[2][0]] for m in map(msg,p[5])}
    locs={m[1][0]:[funcs[l[1][0]] for l in map(msg,m[4])] or ['[unknown]'] for m in map(msg,p[4])}
    flat,cumulative=Counter(),Counter()
    total=0
    for s in map(msg,p[2]):
        stack=[f for k in ints(s[1]) for f in locs[k]]
        value=list(ints(s[2]))[idx]
        total+=value
        flat[stack[0] if stack else '[unknown]']+=value
        for f in set(stack): cumulative[f]+=value
    if not (total>0 and sum(flat.values())==total): raise ValueError('invalid CPU total')
    def top(counts):
        return [{'function':k,'cpu_ms':v/1e6,'percent':100*v/total} for k,v in sorted(counts.items(),key=lambda kv:(-kv[1],kv[0]))]
    return dict(period_ns=p[12][0],duration_s=p[10][0]/1e9,total_cpu_ms=total/1e6,flat=top(flat),inclusive=top(cumulative))

if __name__=='__main__':
    print(json.dumps(read(sys.argv[1]),indent=1))
