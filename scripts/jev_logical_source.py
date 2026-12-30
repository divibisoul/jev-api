"""JEV-owned bounded observation publisher and Vagus control, via N07 Mesh.
No provider, independent network, retries after an ambiguous effect or paid service.
Contract: soul.circulation/3 + soul.logical.gateway/1.
"""
import base64, hashlib, hmac, json, os, queue, threading, time, uuid
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError

EVENT="soul.event.deliver@1.0.0"
CONTROL="soul.vagus.regulate@1.0.0"
TARGETS={*(f"N0{i}" for i in range(1,8)),"SARA","CCRO"}
def encode(p):return json.dumps(p,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def mac(key,b):return hmac.new(key.encode(),b,hashlib.sha256).hexdigest()
def proof(key,target,cap,corr,b64,part=""):
    return mac(key,f"soul.circulation/3{part}\nJEV\n{target}\n{cap}\n{corr}\n{b64}".encode())
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

class Gateway:
    def __init__(self,endpoint,key):
        u=urlsplit(endpoint)
        if u.scheme!="http" or u.hostname!="127.0.0.1" or not u.port or u.username or u.password or u.query or u.fragment or u.path not in ("","/") or len(key.encode())<32:raise ValueError("LOGICAL_GATEWAY_CONFIG")
        self.endpoint=endpoint.rstrip("/")+"/mesh/origin/circulation";self.key=key
    def request(self,target,cap,corr,payload):
        if target not in TARGETS:raise ValueError("CIRCULATION_IDENTITY")
        raw=encode({"origin":"JEV","target":target,"capability":cap,"correlation_id":corr,"issued_at_ms":int(time.time()*1000),"id":uuid.uuid4().hex,"payload":payload})
        req=Request(self.endpoint,data=raw,method="POST",headers={"Content-Type":"application/json","X-Logical-Origin-Hmac":mac(self.key,raw)})
        try:r=build_opener(NoRedirect).open(req,timeout=12)
        except HTTPError as e:r=e
        with r:
            data=r.read(65537);status=r.code;signature=r.headers.get("X-Logical-Receipt-Hmac","")
        if len(data)>65536 or not hmac.compare_digest(mac(self.key,b"soul.logical.gateway/1/receipt\n"+data),signature):raise RuntimeError("GATEWAY_RECEIPT_AUTH_INVALID")
        val=json.loads(data)
        if any(val.get(k)!=v for k,v in {"origin":"JEV","target":target,"capability":cap,"correlationId":corr,"gateway":"N07","requestSha256":sha(raw)}.items()):raise RuntimeError("GATEWAY_RECEIPT_IDENTITY")
        if status!=200 or val.get("state")!="RECEIPT_RECEIVED":raise RuntimeError(f"SOUL_MESH_REMOTE_ERROR:{target}:{status}:{val.get('code','UNKNOWN')}")
        return val["payload"]
    def mesh(self,target,corr):return self.request(target,"mesh.ping",corr,{})
    def dispatch(self,cap,p):
        target=p["target"];corr=p.get("correlationId",p.get("causationId"));key=os.getenv(f"SOUL_CIRCULATION_JEV_{target}_KEY","")
        if p.get("origin")!="JEV" or cap not in (EVENT,CONTROL) or len(key.encode())<32 or key==self.key:raise RuntimeError("CIRCULATION_PAIR_AUTH_REQUIRED")
        raw=encode(p);b=base64.b64encode(raw).decode()
        out=self.request(target,cap,corr,{"origin":"JEV","target":target,"body_b64":b,"originProof":proof(key,target,cap,corr,b)})
        if not isinstance(out,dict) or set(out)!={"receipt_b64","consumerProof"}:raise RuntimeError("OWNER_RECEIPT_INVALID")
        body=out["receipt_b64"]
        if not isinstance(body,str) or len(body)>10924 or not hmac.compare_digest(proof(key,target,cap,corr,body,"/receipt"),out["consumerProof"]):raise RuntimeError("OWNER_RECEIPT_AUTH")
        receipt=json.loads(base64.b64decode(body,validate=True))
        if receipt.get("origin")!="JEV" or (receipt.get("consumer")!=target and receipt.get("target")!=target) or (receipt.get("correlationId")!=corr and receipt.get("causationId")!=corr):raise RuntimeError("OWNER_RECEIPT_IDENTITY")
        if target in ("N07","SARA","CCRO"):
            if receipt.get("bodySha256")!=sha(raw):raise RuntimeError("OWNER_BODY_HASH")
        elif cap==EVENT and receipt.get("dataSha256")!=sha(encode(p["data"])):raise RuntimeError("OWNER_DATA_HASH")
        if cap==EVENT:
            if receipt.get("state")!="CONSUMED" or receipt.get("eventId")!=p["eventId"] or target=="CCRO" and receipt.get("ccro_validation") is not True:raise RuntimeError("OWNER_CONSUMPTION_INVALID")
        elif receipt.get("state") not in ("APPLIED","NO_EFFECT") or receipt.get("commandId")!=p["commandId"] or receipt.get("after")!=max(1,int(8*p["processingRateFactor"])):raise RuntimeError("OWNER_CONTROL_INVALID")
        result={"state":receipt["state"],"evidence":receipt}
        # Local attestation after actual pair HMAC and request identity checks.
        # Never copy a lookalike field from the wire; no key, raw body or MAC.
        if target=="CCRO" and cap==EVENT:
            result["receipt_authentication"]={"schema":"ccro.sandhi.source-receipt-auth@1.0.0",
                "scope":"SOURCE_VERIFIED_HMAC_AND_REQUEST_IDENTITY","origin":"JEV","target":target,
                "capability":cap,"correlation_id":corr,"event_id":p["eventId"],
                "request_body_sha256":sha(raw),"receipt_b64_sha256":sha(body.encode()),
                "consumer_proof_sha256":sha(out["consumerProof"].encode()),"source_verified":True,
                "offline_verification":"REQUIRES_ORIGINAL_ENVELOPE_AND_AUTHORIZED_KEY"}
        return result

class Source:
    """Owner-local event publication/consumption distinct from control workers."""
    def __init__(self,dispatch):
        self.dispatch=dispatch;self.closed=False;self.pending={};self.lock=threading.RLock();self.obs_subscribers={"soul.observation.outbound@1.0.0":self._consume}
        self.controls=queue.PriorityQueue(32);self.workers=[]
        for _ in range(3):
            t=threading.Thread(target=self._control,daemon=True);t.start();self.workers.append(t)
    def _consume(self,p):
        with self.lock:
            x=self.pending.get(p["eventId"])
            if self.closed or not x or x["p"]!=p or x["invoked"]:return
            x["invoked"]=1
        try:x["receipt"]=self.dispatch(EVENT,p)
        except Exception as exc:x["receipt"]={"state":"FAILED","detail":str(exc)}
    def publish(self,target,data):
        if self.closed or target not in TARGETS or not isinstance(data,dict):raise ValueError("CIRCULATION_IDENTITY")
        raw=encode(data)
        if len(raw)>4096:raise ValueError("CIRCULATION_PAYLOAD_BOUND")
        eid,corr=uuid.uuid4().hex,uuid.uuid4().hex
        p={"origin":"JEV","target":target,"eventId":eid,"correlationId":corr,"type":"soul.observation","data":json.loads(raw)}
        x={"p":p,"invoked":0}
        with self.lock:
            if len(self.pending)>=32:raise RuntimeError("CIRCULATION_CAPACITY")
            self.pending[eid]=x
        try:
            self.obs_subscribers["soul.observation.outbound@1.0.0"](p)
            if x["invoked"]!=1 or "receipt" not in x:raise RuntimeError("SOURCE_SUBSCRIBER_UNCONFIRMED")
            return {"eventId":eid,"correlationId":corr,"sourceSubscriberInvocations":1,**x["receipt"]}
        finally:
            with self.lock:self.pending.pop(eid,None)
    def _control(self):
        while not self.closed:
            try:_,_,deadline,p,out=self.controls.get(timeout=.1)
            except queue.Empty:continue
            try:
                if self.closed or time.monotonic()>deadline:out.put({"state":"REJECTED","detail":"CIRCULATION_EXPIRED_OR_DISABLED"})
                else:out.put(self.dispatch(CONTROL,p))
            except Exception as exc:out.put({"state":"UNCONFIRMED","detail":str(exc)})
            finally:self.controls.task_done()
    def regulate(self,target,factor,priority=.85):
        if self.closed or target not in TARGETS or not .1<=factor<=1 or not 0<=priority<=1:return {"state":"REJECTED","detail":"CIRCULATION_CONTROL_INVALID"}
        p={"origin":"JEV","target":target,"commandId":uuid.uuid4().hex,"causationId":uuid.uuid4().hex,"command":"calm","processingRateFactor":factor,"priority":priority};out=queue.Queue(1)
        try:self.controls.put_nowait((-priority,time.monotonic_ns(),time.monotonic()+15,p,out))
        except queue.Full:return {"state":"REJECTED","detail":"CIRCULATION_CAPACITY"}
        try:return out.get(timeout=15)
        except queue.Empty:return {"state":"UNCONFIRMED","detail":"CIRCULATION_EFFECT_TIMEOUT"}
    def close(self):
        self.closed=True
        for t in self.workers:t.join(.2)
