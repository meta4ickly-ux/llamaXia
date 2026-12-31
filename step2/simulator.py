# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""Step 2 watch/tipping simulator. Simulator only: no wallet, monitoring, or transfers.
Pay OFF. Devnet first if ever activated by pilot verdict."""
from dataclasses import dataclass, field
import hashlib, json
ALLOWED={"@elpelegrino","@jemstur"}; PLAYLISTS={"JeTstream"}
TIP_SOL=0.00001; DAILY_CAP_SOL=0.001; PAY="OFF"; NETWORK="devnet-simulator"
@dataclass
class Comment:
 id:str; channel:str; playlist:str|None; text:str; hype:int=0; learning:float=0.0
@dataclass
class Simulator:
 day:str="2026-12-20"; spent:float=0.0; queue:list=field(default_factory=list); receipts:list=field(default_factory=list); _prev:str="0"*64
 def _log(self,kind,data):
  body={"kind":kind,"data":data,"prev":self._prev}; h=hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()
  r={**body,"hash":h}; self.receipts.append(r); self._prev=h; return r
 def ingest(self,c:Comment):
  if c.channel not in ALLOWED: return self._log("REJECT_NOT_OWNED",{"id":c.id,"channel":c.channel})
  if c.playlist and c.playlist not in PLAYLISTS: return self._log("REJECT_PLAYLIST",{"id":c.id})
  # hype only orders queue; learning signal required to enter judge queue
  if c.learning<=0: return self._log("HYPE_ONLY_NO_QUEUE",{"id":c.id,"hype":c.hype})
  self.queue.append(c); self.queue.sort(key=lambda x:(-x.hype,-x.learning,x.id))
  return self._log("QUEUED_FOR_PREJUDGE",{"id":c.id,"hype":c.hype,"learning":c.learning})
 def prejudge(self,cid,score):
  c=next((x for x in self.queue if x.id==cid),None)
  if not c: raise ValueError("not queued")
  return self._log("PREJUDGE",{"id":cid,"score":score,"verdict_required":"Jem"})
 def verdict(self,cid,token):
  # token format VERDICT-JEM-<id>; simulator token only, no payment capability
  if token!=f"VERDICT-JEM-{cid}": return self._log("PAY_BLOCKED_NO_VERDICT",{"id":cid})
  if round(self.spent+TIP_SOL,10)>DAILY_CAP_SOL: return self._log("PAY_BLOCKED_DAILY_CAP",{"id":cid,"cap":DAILY_CAP_SOL})
  self.spent=round(self.spent+TIP_SOL,10); self.queue=[x for x in self.queue if x.id!=cid]
  return self._log("SIMULATED_TIP",{"id":cid,"sol":TIP_SOL,"network":NETWORK,"real_transfer":False,"pay":PAY})
 def verify(self):
  prev="0"*64
  for r in self.receipts:
   body={"kind":r["kind"],"data":r["data"],"prev":prev}
   if r["prev"]!=prev or r["hash"]!=hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest(): return False
   prev=r["hash"]
  return True
