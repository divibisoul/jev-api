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

@pytest.mark.parametrize("mode",["valid","missing","pending","wrong-fruit","bad-mac"])
def test_jev_identity_reference_export(mode,monkeypatch,capsys):
    from jev_logical_source import Gateway,sha,encode,proof
    from jev_sandhi_observation import SandhiPublisher
    key="fixture-pair-jev-ccro-key-xxxxxxxxxxxxxxxxxxx"
    gateway=Gateway("http://127.0.0.1:19999","fixture-logical-gateway-key-yyyyyyyyyyyyyyyy")
    monkeypatch.setenv("SOUL_CIRCULATION_JEV_CCRO_KEY",key)
    cycle="jev-fixture-cycle"
    fid="SANDHI-FRUIT:"+sha(encode(["jev",cycle]))
    identity="c"*64
    def request(target,cap,corr,packet):
        raw=base64.b64decode(packet["body_b64"]);p=json.loads(raw)
        fruit={"status":"SANDHI_COMMIT","fruit_id":fid,"record_sha256":"b"*64,"snapshot_sha256":"a"*64,
               "identity_registration_sha256":identity,"identity_registration_status":"LOCAL_IDENTITY_REGISTERED",
               "owner_attested":True,"local_record_complete":True,"canonical_promotion":False,"external_execution_verified":False,
               "durability_state":"FILE_PERSISTED_NOT_RESTART_VERIFIED"}
        if mode=="missing":fruit.pop("identity_registration_sha256")
        if mode=="pending":fruit["identity_registration_status"]="LAW_REGISTRATION_PENDING"
        if mode=="wrong-fruit":fruit["fruit_id"]="SANDHI-FRUIT:"+"d"*64
        r={"origin":"JEV","consumer":"CCRO","correlationId":corr,"eventId":p["eventId"],"state":"CONSUMED",
           "bodySha256":sha(raw),"ccro_validation":True,"sandhi":fruit}
        b=base64.b64encode(encode(r)).decode()
        return {"receipt_b64":b,"consumerProof":"0"*64 if mode=="bad-mac" else proof(key,target,cap,corr,b,"/receipt")}
    monkeypatch.setattr(gateway,"request",request)
    pub=SandhiPublisher(gateway)
    try:pub({"cycle_id":cycle,"operation_correlation_id":"native-jev-fixture","kind":"ccro.sandhi.observation@1.0.0"})
    finally:pub.close()
    out=capsys.readouterr().out
    entries=[json.loads(line.split(" ",1)[1]) for line in out.splitlines() if line.startswith("JEV_SANDHI_IDENTITY_REFERENCE ")]
    assert len(entries)==1
    item=entries[0]
    assert item["operation_correlation_id"]=="native-jev-fixture"
    if mode=="valid":
        assert item["identity_registration_sha256"]==identity
        assert item["identity_registration_sha256_state"]=="AUTHENTICATED_RECEIPT_FIELD"
        assert item["receipt_authentication"]["source_verified"] is True
        assert item["fruit_id"]==fid
    else:
        assert "identity_registration_sha256" not in item
        assert item["identity_registration_sha256_state"]=="LACUNA"
    assert key not in out
