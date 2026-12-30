import base64,hashlib,hmac,json,importlib.util,pathlib,pytest
spec=importlib.util.spec_from_file_location("receiver",pathlib.Path(__file__).with_name("jev-circulation-receiver.py"));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def test_n02_native_owner():
    key="test-n02-jev-pair-xxxxxxxxxxxxxxxxxxxxx"
    r=m.Receiver(key,origin="N02")
    def call(cap,i,bad=False):
        corr=f"corr-{i}";p={"origin":"N02","target":"JEV"}
        p.update({"eventId":corr,"correlationId":corr,"type":"soul.observation","data":{"value":i}} if cap==m.EVENT else {"commandId":corr,"causationId":corr,"command":"calm","processingRateFactor":.5,"priority":.85})
        raw=json.dumps(p,separators=(",",":")).encode();b=base64.b64encode(raw).decode()
        def mac(part,body):return hmac.new(key.encode(),f"soul.circulation/3{part}\nN02\nJEV\n{cap}\n{corr}\n{body}".encode(),hashlib.sha256).hexdigest()
        out=r.receive(cap,corr,{"origin":"N02","target":"JEV","body_b64":b,"originProof":"0"*64 if bad else mac("",b)})
        assert out["consumerProof"]==mac("/receipt",out["receipt_b64"])
        val=json.loads(base64.b64decode(out["receipt_b64"]))
        assert val["origin"]=="N02" and val["bodySha256"]==hashlib.sha256(raw).hexdigest()
        return val
    with pytest.raises(m.CirculationError,match="CIRCULATION_AUTH_REQUIRED"):call(m.EVENT,0,True)
    assert call(m.EVENT,1)["state"]=="CONSUMED"
    assert call(m.CONTROL,2)["after"]==4
    for i in range(3,7):assert call(m.EVENT,i)["state"]=="CONSUMED"
    with pytest.raises(m.CirculationError,match="CIRCULATION_RATE_LIMIT"):call(m.EVENT,7)
    assert call(m.CONTROL,8)["state"]=="NO_EFFECT"
    with pytest.raises(m.CirculationError,match="CIRCULATION_RATE_LIMIT"):call(m.EVENT,9)
