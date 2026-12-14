from unittest import TestCase,main
from engine import DB,queries,canonical,sample,data,names,regressed,WEIGHTS
from run import trek,calibrate,propose,loss,bad,objective
from plans import qpr,join_profile
from contextlib import closing

def fixture(join='HashJoin',factor=10):
    # Constructed numbers for testing control flow; not a measured execution plan.
    def row(label,cost,est,act,tab=''):
        return dict(id=label,estRows=est,actRows=act,estCost=cost,**{'access object':tab})
    return [row('StreamAgg_1',100 if join=='HashJoin' else 75,1,1),
            row('└─'+join+'_2',90 if join=='HashJoin' else 70,50,60),
            row('  ├─TableReader_3(Build)',10,10,10*factor),
            row('  │ └─TableFullScan_4',11,10,10*factor,'table:b'),
            row('  └─TableReader_5(Probe)',50,30,30),
            row('    └─TableFullScan_6',75,30,30,'table:o')]

class Methods(TestCase):
    def test_no_flag_without_underestimation(self):
        self.assertFalse(qpr(fixture(),fixture(factor=1),fixture('IndexJoin'),.9)['risk'])

    def test_score(self):
        x=qpr(fixture(),fixture(),fixture('IndexJoin'),.9)
        self.assertIs(x['risk'],True)
        self.assertEqual((x['before'],x['after']),(370.,615.))

    def test_missing(self):
        f=fixture()
        f[2]['actRows']=None
        self.assertIsNone(qpr(fixture(),f,fixture('IndexJoin'),.9)['risk'])
        self.assertIsNone(join_profile([]))

    def test_nonadditive(self):
        f=fixture('IndexJoin')
        f[1]['estCost']=54
        self.assertIsNone(qpr(fixture(),fixture(),f,.9)['risk'])

    def test_two_gates(self):
        self.assertIs(qpr(fixture(),fixture(),fixture('IndexJoin'),.05)['risk'],False)
        self.assertIs(qpr(fixture(),fixture(),fixture(),.9)['risk'],False)

    def test_index_identification(self):
        self.assertEqual(names([{'access object':'table:orders, index:i_buyer_time(buyer_id, tick)'}]),{'i_buyer_time'})
        self.assertEqual(names([{'detail':'SCAN orders USING COVERING INDEX i_cover'}]),{'i_cover'})
        self.assertFalse(names([{'detail':'not_i_shop'}]))

    def test_sample(self):
        b,o=data(25000,.4,5)
        s=sample(o,5)
        self.assertEqual(len(s),20000)
        self.assertEqual(len({r[0] for r in s}),20000)
        self.assertTrue(set(r[2] for r in s)<={r[0] for r in b})
        self.assertEqual(s,sample(o,5))

    def test_threshold(self):
        self.assertFalse(regressed(10,11))
        self.assertFalse(regressed(.05,.2))
        self.assertTrue(regressed(10,11.1))

    def test_parts(self):
        for q in WEIGHTS:
            self.assertEqual(len({queries(p,40000)[q] for p in range(3)}),3)

    def test_action_space(self):
        p=dict(propose(['i_shop','i_t'],{'i_shop'}))
        self.assertEqual(p['cover_shop'],['i_cover','i_t'])
        self.assertEqual(p['remove_i_shop'],['i_t'])

    def test_objective(self):
        a={'indexes':[],'med':{k:10.0 for k in WEIGHTS}}
        b={'indexes':['i_shop'],'med':{k:1.0 for k in WEIGHTS}}
        b['med']['Q2']=12.
        self.assertLess(loss(b),loss(a))
        self.assertLess(objective(a,a),objective(a,b))
        self.assertEqual(bad(a,b),['Q2'])

    def test_end_to_end(self):
        with closing(DB('sqlite')) as db:
            db.load(*data(22000,.7,5))
            d=trek(db,queries(0,22000),3,3)
            self.assertLessEqual(len(d['indexes']),4)
            c=calibrate(db,queries(1,22000),d['indexes'],4,3)
            self.assertIsNone(c['qpr']['risk'])
            self.assertEqual(c['chosen']['V'],c['chosen']['E'])
            for m in c['options'].values():
                self.assertEqual(c['baseline']['checksums'],m['checksums'])
            with self.assertRaises(ValueError):
                db.set_indexes(['unregistered'])

if __name__=='__main__':
    main()
