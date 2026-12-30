import base64,json,hashlib,hmac,importlib.util,pathlib,pytest
spec=importlib.util.spec_from_file_location("jev_circulation_receiver",pathlib.Path(__file__).with_name("jev-circulation-receiver.py"))
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
def test_owner_receives_and_controls_real_admission():
    key="local-jev-origin-key-distinct-xxxxxxxx"
    now=[100.0];r=mod.Receiver(key,lambda:now[0])
    def call(cap, i, factor=.5, bad=False):
        corr="corr-"+str(i)
        p={"origin":"N01","target":"JEV","eventId":"e"+str(i),"correlationId":corr,"type":"soul.observation","data":{"value":i}} if cap==mod.EVENT else {"origin":"N01","target":"JEV","commandId":"c"+str(i),"causationId":corr,"command":"calm","processingRateFactor":factor,"priority":.85}
        b=base64.b64encode(json.dumps(p).encode()).decode()
        sig=mod.proof(key,"",cap,corr,b)
        result=r.receive(cap,corr,{"origin":"N01","target":"JEV","body_b64":b,"originProof":"0"*64 if bad else sig})
        assert result["consumerProof"]==mod.proof(key,"/receipt",cap,corr,result["receipt_b64"])
        return json.loads(base64.b64decode(result["receipt_b64"]))
    assert call(mod.EVENT,1)["consumer"]=="JEV"
    assert call(mod.CONTROL,2)["after"]==4
    for i in range(3,7):assert call(mod.EVENT,i)["state"]=="CONSUMED"
    with pytest.raises(mod.CirculationError,match="CIRCULATION_RATE_LIMIT"):call(mod.EVENT,7)
    assert call(mod.CONTROL,8)["state"]=="NO_EFFECT"
    with pytest.raises(mod.CirculationError,match="CIRCULATION_RATE_LIMIT"):call(mod.EVENT,9)
    with pytest.raises(mod.CirculationError,match="CIRCULATION_DUPLICATE"):call(mod.EVENT,3)
    with pytest.raises(mod.CirculationError,match="CIRCULATION_AUTH_REQUIRED"):call(mod.EVENT,11,bad=True)
    now[0]+=11
    for i in range(12,20):assert call(mod.EVENT,i)["state"]=="CONSUMED"
    with pytest.raises(mod.CirculationError,match="CIRCULATION_RATE_LIMIT"):call(mod.EVENT,20)
