from unittest import TestCase
from contextlib import closing
import random,itertools
from rotating import make_sql,decide,score,POOL,key,STATIC,replay
from engine import DB,data,queries,WEIGHTS
from check_rotating import check_replay
from profile_read import ints,msg
from tidb_report import diagnostics

class TiDBFollowUp(TestCase):
    def test_disjoint_literal_sets(self):
        for k in WEIGHTS:
            a={make_sql(i)[k] for i in range(80)}
            self.assertEqual(len(a),80)
            self.assertTrue(a.isdisjoint(queries(j,120000)[k] for j in range(3)))

    def test_replay_and_corruption(self):
        with closing(DB('sqlite')) as a, closing(DB('sqlite')) as b:
            buyers,orders=data(20000,.3,211)
            for db in (a,b): db.load(buyers,orders)
            b.set_indexes(STATIC['W'])
            k=key(STATIC['W'])
            ids=[1,2,3]
            runs,sch=replay({'pk':a,k:b},ids,990)
            record=dict(calibration=runs,cal_schedule=sch,mapping={'A':'pk','W':k})
            self.assertEqual(check_replay(record,'calibration',ids,990),36)
            runs[k]['checksums']['Q1'][0]='different'
            with self.assertRaisesRegex(ValueError,'semantic mismatch'):
                check_replay(record,'calibration',ids,990)

    def test_write_pair_control(self):
        self.assertEqual(set(STATIC['K'])^set(STATIC['W']),{'i_shop','i_cover'})
        self.assertEqual(set(STATIC['U'])^set(STATIC['T']),{'i_buyer_time','i_bta'})
        self.assertEqual(set(STATIC['W'])^set(STATIC['T']),{'i_zone','i_t'})

    def test_distinct_candidates_and_3pc_gate(self):
        mp={k:k for k in POOL}
        d={k:dict(indexes=[],med={q:10.0 for q in WEIGHTS}) for k in POOL}
        d['K']['med']={q:9.8 for q in WEIGHTS}
        self.assertEqual(decide(d,mp)['choice'],'A')
        d['K']['med']={q:8.0 for q in WEIGHTS}
        self.assertEqual(decide(d,mp)['choice'],'K')
        d['K']['med']['Q2']=15
        self.assertEqual(decide(d,mp)['choice'],'A')

    def test_trace_extraction(self):
        rows=[{'id':'└─TableRowIDScan_3','actRows':'119','execution info':'proc_keys: 119, copr_cache_hit_ratio: 0.00'}]
        d=diagnostics({'actual':rows,'trace':[{'operation':'trace','duration':'10ms'},{'operation':' └─tikv.RPC'}]})
        self.assertEqual((d['proc_keys'],d['row_id'],d['all_hit'],d['rpc']),(119,119,0,1))

    def test_wire_unpack(self):
        # Packed and unpacked unsigned varints
        self.assertEqual(list(ints(msg(bytes.fromhex('0a0301ac020802'))[1])),[1,300,2])
        self.assertRaises(ValueError,msg,bytes.fromhex('0a0501'))
