# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
import unittest,sys,pathlib
sys.path.insert(0,str(pathlib.Path(__file__).parents[1]))
from step2.simulator import *
class T(unittest.TestCase):
 def s(self): return Simulator()
 def test_owned_only(self):
  s=self.s(); self.assertEqual(s.ingest(Comment("1","@other",None,"x",9,1))["kind"],"REJECT_NOT_OWNED")
 def test_playlist(self):
  s=self.s(); self.assertEqual(s.ingest(Comment("1","@elpelegrino","Other","x",9,1))["kind"],"REJECT_PLAYLIST")
 def test_hype_never_queues_or_pays(self):
  s=self.s(); self.assertEqual(s.ingest(Comment("1","@jemstur",None,"hype",999,0))["kind"],"HYPE_ONLY_NO_QUEUE"); self.assertEqual(s.spent,0)
 def test_queue_hype_orders(self):
  s=self.s(); s.ingest(Comment("a","@jemstur",None,"x",1,1)); s.ingest(Comment("b","@jemstur",None,"x",5,1)); self.assertEqual(s.queue[0].id,"b")
 def test_no_verdict_no_tip(self):
  s=self.s(); s.ingest(Comment("a","@jemstur",None,"x",1,1)); self.assertEqual(s.verdict("a","agent")["kind"],"PAY_BLOCKED_NO_VERDICT")
 def test_verdict_simulated_only(self):
  s=self.s(); s.ingest(Comment("a","@jemstur",None,"x",1,1)); r=s.verdict("a","VERDICT-JEM-a"); self.assertFalse(r["data"]["real_transfer"]); self.assertEqual(r["data"]["pay"],"OFF")
 def test_daily_cap(self):
  s=self.s()
  for i in range(101):
   s.ingest(Comment(str(i),"@jemstur",None,"x",1,1)); r=s.verdict(str(i),f"VERDICT-JEM-{i}")
  self.assertEqual(r["kind"],"PAY_BLOCKED_DAILY_CAP"); self.assertAlmostEqual(s.spent,0.001)
 def test_receipts_verify(self):
  s=self.s(); s.ingest(Comment("a","@jemstur",None,"x",1,1)); s.prejudge("a",.9); self.assertTrue(s.verify())
 def test_constants(self): self.assertEqual((TIP_SOL,DAILY_CAP_SOL,PAY),(0.00001,0.001,"OFF"))
if __name__=="__main__": unittest.main()
