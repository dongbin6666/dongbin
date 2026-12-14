"""Additional decision, plan-format, trace and smoke audit tests, no live TiDB required."""
from unittest import TestCase
import tempfile
from pathlib import Path
from contextlib import closing,redirect_stdout
from io import StringIO
from validation import run,choose_sample
from engine import DB,WEIGHTS,queries,data
from plans import join_profile
from native_trace import trace
from validate_results import audit
from tidb_validate import schedule


def m(default=10,**extras):
    return dict(med={q:extras.get(q,default) for q in WEIGHTS})


class FollowUp(TestCase):
    def test_equal_requires_ten_percent(self):
        self.assertFalse(choose_sample(m(),m(),m(9.1)))
        self.assertTrue(choose_sample(m(),m(),m(9)))
        self.assertFalse(choose_sample(m(),m(),None))

    def test_cannot_shift_alarms(self):
        self.assertFalse(choose_sample(m(),m(Q2=16),m(1,Q3=13)))
        self.assertTrue(choose_sample(m(),m(Q2=16),m()))

    def test_trace_counters_and_results(self):
        with closing(DB('sqlite')) as db:
            db.load(*data(24000,.75,105))
            qs=queries(2,24000)
            ref=db.measure(qs,1,105)['checksums']
            a=trace(db,qs,ref)
            self.assertEqual(a['Q2']['fullscan_steps'],23999)
            self.assertEqual(a['Q2']['events'][0],['stmt',None])
            db.set_indexes(['i_cover'])
            c=trace(db,qs,ref)
            self.assertEqual(c['Q2']['fullscan_steps'],0)
            self.assertEqual(c['Q2']['checksum'],a['Q2']['checksum'])
            self.assertGreater(c['Q2']['vm_steps'],0)
            self.assertRaises(RuntimeError,trace,db,qs,{**ref,'Q1':'broken'})

    def test_plan_shape(self):
        # Hand-made TiDB-style tree with nested Build/Probe in the look-up operator.
        raw=[('StreamAgg_17',''),('└─IndexJoin_31',''),('  ├─TableReader_18(Build)',''),
             ('  │ └─TableFullScan_16','table:buyers'),('  └─IndexLookUp_36(Probe)',''),
             ('    ├─IndexRangeScan_32(Build)','table:orders, index:i_buyer_time(buyer_id,tick)'),
             ('    └─TableRowIDScan_34(Probe)','table:orders')]
        tree=join_profile([{'id':name,'access object':obj} for name,obj in raw])
        self.assertEqual(tree[1]['op'],'IndexJoin')
        self.assertEqual(tree[2]['orders']['role'],'Probe')
        self.assertEqual(tree[2]['buyers']['role'],'Build')

    def test_pipeline(self):
        self.assertEqual(len(schedule(False)),2)
        self.assertEqual(schedule(True)[:2],schedule(False))
        self.assertEqual([x[0] for x in schedule(True)[2:]],['matrix','holdout'])

    def test_shared_execution_and_audit(self):
        with tempfile.TemporaryDirectory() as d,redirect_stdout(StringIO()):
            root=Path(d)/'smoke'
            run(root,'sqlite',True)
            r=audit(root)[0]
            self.assertLess(len(r['physical']),len(r['mapping']))
            self.assertEqual(set(r['mapping'].values()),set(r['physical']))
            with (root/'summary.csv').open('a') as f:
                f.write('invalid\n')
            self.assertRaises(ValueError,audit,root)
