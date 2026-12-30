"""JEV-owned local event subscriber and scoped Vagus admission. No provider calls."""
import base64
import hashlib
import hmac
import json
import math
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

EVENT="soul.event.deliver@1.0.0"
CONTROL="soul.vagus.regulate@1.0.0"
IDENT=re.compile(r"^[A-Za-z0-9._:-]{1,128}$")

class CirculationError(RuntimeError):
    def __init__(self,code,status=422):
        super().__init__(code);self.status=status

def proof(key,domain,cap,corr,b64):
    return hmac.new(key.encode(),("soul.n01.circulation/2"+domain+"\n"+cap+"\n"+corr+"\n"+b64).encode(),hashlib.sha256).hexdigest()

def origin_proof(key,origin,domain,cap,corr,b64):
    if origin=="N01":return proof(key,domain,cap,corr,b64)
    return hmac.new(key.encode(),("soul.circulation/3"+domain+"\n"+origin+"\nJEV\n"+cap+"\n"+corr+"\n"+b64).encode(),hashlib.sha256).hexdigest()

def encoded(value):
    return json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()

def unique_pairs(items):
    result={}
    for k,v in items:
        if k in result:raise ValueError("duplicate JSON key")
        result[k]=v
    return result

def parse(raw):
    return json.loads(raw,object_pairs_hook=unique_pairs,parse_constant=lambda x:(_ for _ in ()).throw(ValueError("nonfinite")))

class Receiver:
    def __init__(self,key,clock=time.monotonic,*,origin="N01",sandhi_publisher=None):
        if len(key.encode())<32 or not (re.fullmatch(r"N0[1-7]",origin) or origin in ("SARA","CCRO")):raise CirculationError("CIRCULATION_CONFIG_INVALID",503)
        self.key=key;self.origin=origin;self.clock=clock;self.seen={};self.history=[];self.sandhi_publisher=sandhi_publisher
        self.limit=8;self.used=0;self.expires=0.0;self.lock=threading.RLock()
        # Owner-local dispatch to two different consumers. No model provider execution.
        self.subscribers={EVENT:self.consume_observation,CONTROL:self.regulate_admission}

    def consume_observation(self,p,corr):
        receipt={"state":"CONSUMED","consumer":"JEV","eventId":p["eventId"],"correlationId":corr,"scope":"JEV_OWNER_PROCESS_LOCAL_OBSERVATION_SUBSCRIBER","dataSha256":hashlib.sha256(encoded(p["data"])).hexdigest(),"provider_executed":False}
        self.history.append(receipt)
        return receipt

    def regulate_admission(self,p,corr):
        before=self.limit;after=max(1,math.floor(8*p["processingRateFactor"]))
        if before!=after:
            self.limit=after;self.used=0;self.expires=self.clock()+10
        receipt={"state":"APPLIED" if before!=after else "NO_EFFECT","target":"JEV","commandId":p["commandId"],"causationId":corr,"effect":"OBSERVATION_ADMISSION_LIMIT","before":before,"after":after,"ttlSeconds":10,"scope":"JEV_OWNER_PROCESS_LOCAL_OBSERVATION_ADMISSION_ONLY","provider_executed":False}
        self.history.append(receipt)
        return receipt

    def receive(self,cap,corr,outer):
        if cap not in self.subscribers or not isinstance(corr,str) or not IDENT.fullmatch(corr) or not isinstance(outer,dict) or set(outer)!={"origin","target","body_b64","originProof"} or outer["origin"]!=self.origin or outer["target"]!="JEV":raise CirculationError("CIRCULATION_IDENTITY")
        b64=outer["body_b64"];sig=outer["originProof"]
        if not isinstance(b64,str) or len(b64)>12288 or not isinstance(sig,str) or not hmac.compare_digest(origin_proof(self.key,self.origin,"",cap,corr,b64),sig):raise CirculationError("CIRCULATION_AUTH_REQUIRED",403)
        try:
            raw=base64.b64decode(b64,validate=True)
            if len(raw)>8192 or base64.b64encode(raw).decode()!=b64:raise ValueError("bound")
            p=parse(raw)
        except (ValueError,UnicodeError):raise CirculationError("CIRCULATION_PAYLOAD_INVALID") from None
        if not isinstance(p,dict) or p.get("origin")!=self.origin or p.get("target")!="JEV":raise CirculationError("CIRCULATION_IDENTITY")
        if cap==EVENT:
            identifier=p.get("eventId")
            if set(p)!={"origin","target","eventId","correlationId","type","data"} or p.get("correlationId")!=corr or p.get("type")!="soul.observation" or not isinstance(p.get("data"),dict) or len(encoded(p["data"]))>4096:raise CirculationError("CIRCULATION_EVENT_INVALID")
        else:
            identifier=p.get("commandId");f=p.get("processingRateFactor");priority=p.get("priority")
            if set(p)!={"origin","target","commandId","causationId","command","processingRateFactor","priority"} or p.get("causationId")!=corr or p.get("command")!="calm" or type(f) not in (float,int) or not math.isfinite(f) or not .1<=f<=1 or type(priority) not in (float,int) or not 0<=priority<=1:raise CirculationError("CIRCULATION_CONTROL_INVALID")
        if not isinstance(identifier,str) or not IDENT.fullmatch(identifier):raise CirculationError("CIRCULATION_IDENTITY")
        with self.lock:
            now=self.clock();self.seen={i:t for i,t in self.seen.items() if now-t<120}
            if identifier in self.seen:raise CirculationError("CIRCULATION_DUPLICATE",409)
            if len(self.seen)>=4096:raise CirculationError("CIRCULATION_CAPACITY",429)
            self.seen[identifier]=now
            if now>=self.expires:self.limit,self.used,self.expires=8,0,now+10
            if cap==EVENT:
                if self.used>=self.limit:raise CirculationError("CIRCULATION_RATE_LIMIT",429)
                self.used+=1
            receipt=self.subscribers[cap](p,corr)
            if self.origin!="N01":receipt.update(origin=self.origin,bodySha256=hashlib.sha256(raw).hexdigest())
            self.history=self.history[-100:]
            out=base64.b64encode(encoded(receipt)).decode()
            response={"receipt_b64":out,"consumerProof":origin_proof(self.key,self.origin,"/receipt",cap,corr,out)}
        # Existing effect is complete. Optional fruit publication may be unconfirmed;
        # never replay or alter the signed owner receipt because of delivery failure.
        if self.sandhi_publisher is not None:
            try:
                from jev_sandhi_observation import make_observation
                observation=make_observation(cap,self.origin,corr,p,receipt)
                if observation is not None:self.sandhi_publisher(observation)
            except Exception:print(f"JEV_SANDHI_OBSERVATION {corr} UNCONFIRMED",flush=True)
        return response

class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup();self.connection.settimeout(5)
    def log_message(self,*args):pass
    def respond(self,status,val):
        raw=encoded(val);self.send_response(status);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        self.respond(200 if self.path=="/health" else 404,{"owner":"JEV","scope":"PROCESS_LOCAL_OBSERVATION_RECEIVER"})
    def do_POST(self):
        if self.path!="/v1/circulation":return self.respond(404,{"code":"NOT_FOUND"})
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<=16384:raise CirculationError("CIRCULATION_PAYLOAD_BOUND",413)
            m=parse(self.rfile.read(length))
            if not isinstance(m,dict) or set(m)!={"source","gateway","capability","correlation_id","timestamp_ms","payload"} or not isinstance(m["source"],str) or not (re.fullmatch(r"N0[1-7]",m["source"]) or m["source"] in ("SARA","CCRO")) or m["gateway"]!="N07" or type(m["timestamp_ms"]) is not int or abs(int(time.time()*1000)-m["timestamp_ms"])>30000:raise CirculationError("CIRCULATION_IDENTITY")
            receiver=self.server.receivers.get(m["source"])
            if receiver is None:raise CirculationError("CIRCULATION_CONFIG_INVALID",503)
            self.respond(200,receiver.receive(m["capability"],m["correlation_id"],m["payload"]))
        except CirculationError as exc:self.respond(exc.status,{"code":str(exc)})
        except (ValueError,TypeError,KeyError,OSError):self.respond(400,{"code":"CIRCULATION_PAYLOAD_INVALID"})

def main():
    if os.getenv("JEV_CIRCULATION_ENABLED")!="true":raise RuntimeError("CIRCULATION_DISABLED")
    keys={"N01":os.getenv("SOUL_N01_CIRCULATION_JEV_KEY","")}
    keys.update({f"N0{i}":os.getenv(f"SOUL_CIRCULATION_N0{i}_JEV_KEY","") for i in range(2,8)})
    if os.getenv("SOUL_ORIGIN_CIRCULATION_V3_ENABLED")=="true":
        keys.update({origin:os.getenv(f"SOUL_CIRCULATION_{origin}_JEV_KEY","") for origin in ("SARA","CCRO")})
    sandhi=None
    if os.getenv("JEV_SANDHI_OBSERVATION_ENABLED")=="true":
        if os.getenv("SOUL_ORIGIN_CIRCULATION_V3_ENABLED")!="true":raise RuntimeError("SANDHI_REQUIRES_AUTHENTICATED_V3")
        from jev_sandhi_observation import SandhiPublisher, Gateway
        gateway=Gateway(os.environ["SOUL_MESH_N07_URL"],os.environ["SOUL_LOGICAL_JEV_GATEWAY_KEY"])
        sandhi=SandhiPublisher(gateway)
    receivers={origin:Receiver(key,origin=origin,sandhi_publisher=sandhi) for origin,key in keys.items() if len(key.encode())>=32 and list(keys.values()).count(key)==1}
    if not receivers:raise RuntimeError("CIRCULATION_CONFIG_INVALID")
    server=HTTPServer(("127.0.0.1",int(os.environ["JEV_CIRCULATION_PORT"])),Handler);server.receivers=receivers
    try:server.serve_forever()
    finally:
        server.server_close()
        if sandhi is not None:sandhi.close()

if __name__=="__main__":main()
