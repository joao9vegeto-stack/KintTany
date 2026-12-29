import unittest
from discover import candidate_tables,OBSERVED
class Discovery(unittest.TestCase):
    def test_anchored_table(self):
        s,r=candidate_tables([(0x1000,1),(0x1004,2),(0x1008,3)],{1},set())
        self.assertEqual(s,[2,3]);self.assertEqual(r["anchored_method_tables"],1)
    def test_unanchored_and_short(self):
        s,r=candidate_tables([(0x1000,1),(0x1004,2),(0x2000,3),(0x2004,4),(0x2008,5)],{1},set())
        self.assertEqual(s,[])
    def test_priority_and_limit(self):
        entries=[(0x1000,1),(0x1004,2),(0x1008,3),(0x2000,10),(0x2004,11),(0x2008,12)]
        s,r=candidate_tables(entries,{1},{10},1)
        self.assertEqual(s,[11]);self.assertEqual(r["deferred_count"],3)
    def test_dedup(self):
        s,r=candidate_tables([(0x1000,1),(0x1004,2),(0x1008,2),(0x100c,3)],{1},set())
        self.assertEqual(s,[2,3])
    def test_observed_ledger(self):
        self.assertEqual(len(OBSERVED),11);self.assertEqual(len(set(OBSERVED)),11)
        self.assertIn(0x004e8c40,OBSERVED)
if __name__=="__main__":unittest.main(verbosity=2)
