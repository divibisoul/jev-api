"""Opt-in bounded JEV owner source proof, no provider invocation."""
import os,json,uuid,pathlib
from jev_logical_source import Source,Gateway
assert os.getenv("JEV_CIRCULATION_ENABLED")=="true" and os.getenv("SOUL_ORIGIN_CIRCULATION_V3_ENABLED")=="true"
g=Gateway(os.environ["SOUL_MESH_N07_URL"],os.environ["SOUL_LOGICAL_JEV_GATEWAY_KEY"])
source=Source(g.dispatch)
targets=[f"N0{i}" for i in range(1,8)]+["SARA","CCRO"]
if os.getenv("JEV_LOGICAL_PROOF_TARGETS"):targets=os.environ["JEV_LOGICAL_PROOF_TARGETS"].split(",")
rows=[];output=pathlib.Path(os.environ["JEV_LOGICAL_PROOF_OUTPUT"])
def save(t,m,r):
    rows.append({"origin":"JEV","target":t,"mechanism":m,**r});output.write_text(json.dumps(rows,ensure_ascii=False,indent=2));print(t,m,r["state"],flush=True)
try:
    for target in targets:
        corr=uuid.uuid4().hex;p=g.mesh(target,corr)
        if target=="SARA":assert p["operation"]=="audit" and p["correlation_id"]==corr,p
        elif target=="CCRO":assert p["result"]["valid"] is True and p["correlation_id"]==corr,p
        else:assert p["ok"] is True and (p.get("nucleus")==target or target=="N03" and p.get("handler")=="N03.mesh.ping"),p
        save(target,"MESH",{"state":"AUTHENTICATED_TRANSPORT_RECEIVED" if target.startswith("N0") else "BOUNDED_NATIVE_OPERATION_VERIFIED","correlationId":corr,"evidence":p})
        e=source.publish(target,{"origin":"JEV","fixture":True,"value":17});assert e["state"]=="CONSUMED",e;save(target,"EVENT_BUS",e)
        c=source.regulate(target,.5);assert c["state"]=="APPLIED" and c["evidence"]["before"]==8,c
        admitted=[]
        for i in range(4):
            r=source.publish(target,{"index":i});assert r["state"]=="CONSUMED",r;admitted.append(r["eventId"])
        refused=source.publish(target,{"index":4});assert refused["state"]=="FAILED" and "SOUL_MESH_REMOTE_ERROR" in refused["detail"],refused
        repeat=source.regulate(target,.5);assert repeat["state"]=="NO_EFFECT",repeat
        again=source.publish(target,{"index":5});assert again["state"]=="FAILED" and "SOUL_MESH_REMOTE_ERROR" in again["detail"],again
        save(target,"VAGUS",{**c,"admitted":admitted,"refused":refused,"repeat":repeat,"again":again})
finally:source.close()
