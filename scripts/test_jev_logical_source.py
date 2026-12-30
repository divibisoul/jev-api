import pathlib,sys,pytest
sys.path.insert(0,str(pathlib.Path(__file__).parent))
from jev_logical_source import Source, Gateway, EVENT, CONTROL

def test_source_single_owner_and_control():
    calls=[]
    def dispatch(cap,p):
        calls.append((cap,p.copy()))
        return {"state":"CONSUMED" if cap==EVENT else "APPLIED","evidence":{"origin":p["origin"]}}
    source=Source(dispatch)
    try:
        r=source.publish("N01",{"x":1})
        assert r["state"]=="CONSUMED" and r["sourceSubscriberInvocations"]==1
        assert calls[0][0]==EVENT and calls[0][1]["origin"]=="JEV"
        assert calls[0][1]["eventId"]==r["eventId"]
        assert source.regulate("N01",.5)["state"]=="APPLIED"
        assert calls[1][0]==CONTROL and calls[1][1]["origin"]=="JEV"
        with pytest.raises(ValueError):source.publish("JEV",{})
        assert len(calls)==2
    finally:source.close()
    with pytest.raises(ValueError):source.publish("N01",{})

def test_gateway_endpoint_identity():
    key="test-gateway-jev-xxxxxxxxxxxxxxxxxxxx"
    for bad in ["https://127.0.0.1:1234","http://example.com:1234","http://127.0.0.1:1234/foo","http://127.0.0.1:1234?x=1"]:
        with pytest.raises(ValueError):Gateway(bad,key)
    g=Gateway("http://127.0.0.1:1234",key)
    assert g.endpoint=="http://127.0.0.1:1234/mesh/origin/circulation"
