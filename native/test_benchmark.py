import unittest
from benchmark import Scenario,Shaper,percentiles,gate,MAX_QUEUE_SECONDS
class BenchmarkTests(unittest.TestCase):
    def test_percentiles(self):
        self.assertEqual(percentiles(range(1,101)),{'p50':50,'p95':95,'p99':99,'max':100})
        self.assertIsNone(percentiles([])['p95'])
    def test_directional_bandwidth_and_delay(self):
        s=Shaper(Scenario('test',20,0,0,1),42)
        a=s.schedule(10,0,b'x'*1000);b=s.schedule(10,0,b'x'*1000)
        c=s.schedule(10,1,b'x'*1000)
        self.assertAlmostEqual(a,10.028224)
        self.assertAlmostEqual(b-a,.008224)
        self.assertAlmostEqual(a,c)
        for _ in range(100):s.schedule(10,0,b'x'*1000)
        self.assertGreater(s.queue_drops,0)
        self.assertLessEqual(s.available[0]-10,MAX_QUEUE_SECONDS)
    def test_seeded_loss_and_blackout(self):
        scenario=Scenario('test',10,5,.2,20,10,2)
        a=Shaper(scenario,1);b=Shaper(scenario,1)
        self.assertEqual([a.schedule(i,0,b'x') for i in range(100)],[b.schedule(i,0,b'x') for i in range(100)])
        self.assertGreater(a.random_drops,0);self.assertEqual(a.burst_drops,20)
        self.assertIsNone(a.schedule(200,0,b'x',True));self.assertEqual(a.blackout_drops,1)
    def test_gate_is_not_competitive_performance_claim(self):
        row={'scenario':{'name':'clean'},'submitted_frames':200,'delivery_pct':99,'transport_latency_ms':{'p95':20}}
        self.assertEqual(gate([row]),[])
        row['delivery_pct']=10;self.assertTrue(gate([row]))
if __name__=='__main__':unittest.main()
