import base64,json,importlib.util,pathlib,pytest,sys
sys.path.insert(0,str(pathlib.Path(__file__).parent))
spec=importlib.util.spec_from_file_location("receiver",pathlib.Path(__file__).with_name("jev-circulation-receiver.py"))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def test_actual_owned_receiver_emits_only_completed_effects():
    seen=[]
    def publish(data):
        seen.append(data)
        raise RuntimeError("unconfirmed fixture")
    key="test-n02-jev-pair-distinct-xxxxxxxxxxxx"
    receiver=m.Receiver(key,origin="N02",sandhi_publisher=publish)
    def call(cap,i,bad=False,kind=None):
        corr=f"corr-{i}";p={"origin":"N02","target":"JEV"}
        p.update({"eventId":corr,"correlationId":corr,"type":"soul.observation","data":{"value":i,**({"kind":kind} if kind else {})}} if cap==m.EVENT else {"commandId":corr,"causationId":corr,"command":"calm","processingRateFactor":.5,"priority":.85})
        raw=m.encoded(p);b=base64.b64encode(raw).decode()
        out=receiver.receive(cap,corr,{"origin":"N02","target":"JEV","body_b64":b,"originProof":"0"*64 if bad else m.origin_proof(key,"N02","",cap,corr,b)})
        assert out["consumerProof"]==m.origin_proof(key,"N02","/receipt",cap,corr,out["receipt_b64"])
        return json.loads(base64.b64decode(out["receipt_b64"]))
    assert call(m.EVENT,1)["state"]=="CONSUMED"
    assert len(seen)==1 and seen[0]["kind"]=="ccro.sandhi.observation@1.0.0"
    assert [p["evidence"]["state"] for p in seen[0]["phases"]]==["INPUT_RECEIVED","VALIDATED_AND_ROUTED","EFFECT_APPLIED"]
    assert len({p["evidence"]["artifact_sha256"] for p in seen[0]["phases"]})==3
    with pytest.raises(m.CirculationError,match="DUPLICATE"):call(m.EVENT,1)
    with pytest.raises(m.CirculationError,match="AUTH_REQUIRED"):call(m.EVENT,2,True)
    assert len(seen)==1
    assert call(m.CONTROL,3)["state"]=="APPLIED"
    assert len(seen)==2 and seen[1]["phases"][2]["evidence"]["measure"]["after"]==4
    assert call(m.CONTROL,4)["state"]=="NO_EFFECT"
    assert call(m.EVENT,5,kind="ccro.sandhi.observation@1.0.0")["state"]=="CONSUMED"
    assert len(seen)==2
