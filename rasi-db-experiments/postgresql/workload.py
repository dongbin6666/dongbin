"""The six SQL templates and seeded data generator ported from the earlier RASI experiment."""
import random,hashlib,json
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


def rotation(j,n=120000):
    assert 0<=j<90
    return {
        'Q1':f'SELECT SUM(amount) FROM orders WHERE shop_id={100+7*j}',
        'Q2':f'SELECT SUM(amount) FROM orders WHERE shop_id=1 AND amount>={400+67*j}',
        'Q3':f'SELECT SUM(amount) FROM orders WHERE buyer_id={200+113*j} AND tick>={n//4+97*j}',
        'Q4':f'SELECT SUM(o.amount) FROM buyers b JOIN orders o ON b.id=o.buyer_id WHERE b.zone_id={10+j}',
        'Q5':f'SELECT COUNT(*) FROM orders WHERE state_id={1+j%5} AND tick>={int(.94*n)+j*19}',
        'Q6':f'SELECT id,tick FROM orders WHERE tick<{n-200-73*j} ORDER BY tick DESC,id DESC LIMIT 30'
    }

