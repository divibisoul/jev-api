"""Evidence from JEV-owned subscriber and control effects, not a provider execution."""
from jev_logical_source import EVENT, CONTROL, Gateway, Source, encode, sha
KIND="ccro.sandhi.observation@1.0.0"

def make_observation(cap,origin,corr,p,receipt):
    event=cap==EVENT
    if (not event and cap!=CONTROL) or (event and receipt["state"]!="CONSUMED") or (not event and (receipt["state"]!="APPLIED" or receipt["before"]==receipt["after"])):return None
    if event and p["data"].get("kind")==KIND:return None
    identifier=p["eventId" if event else "commandId"]
    cycle="jev-"+sha(encode([origin,cap,corr,identifier]))[:48]
    phase_specs=[
        ("BEGINNING","INPUT_RECEIVED","JEV authenticated ingress payload record",{"origin":origin,"correlation":corr,"input":p},{"owner":"JEV","operation":cap,"id":identifier}),
        ("MIDDLE","VALIDATED_AND_ROUTED","JEV validated admission and owner dispatch",{"origin":origin,"correlation":corr,"id":identifier,"cap":cap,"admission":"VALIDATED"},{"owner":"JEV","origin":origin,"capability":cap}),
        ("END","EFFECT_APPLIED","JEV process-local native observation or Vagus admission effect",receipt,{"state":receipt["state"],"consumer":receipt["consumer"],"data_sha256":receipt["dataSha256"]} if event else {"state":receipt["state"],"effect":receipt["effect"],"before":receipt["before"],"after":receipt["after"]})
    ]
    phases=[{"phase":phase,"outcome":"OBSERVED","evidence":{"artifact_sha256":sha(encode({"phase":phase,"artifact":artifact})),"scope":scope,"state":state,"measure":measure}} for phase,state,scope,artifact,measure in phase_specs]
    return {"kind":KIND,"cycle_id":cycle,"next_cycle_id":cycle+"-next","prior_fruit_id":None,"operation":cap,"operation_correlation_id":corr,
        "fruit_poles":{"structuring":"Authenticated event admission contract" if event else "Authenticated scoped Vagus admission contract","manifesting":"Local JEV observation subscriber consumed input" if event else "Local JEV observation admission limit changed"},"phases":phases}

class SandhiPublisher:
    """Reuse the existing owner EventBus source and authenticated N07 gateway."""
    def __init__(self,gateway):self.source=Source(gateway.dispatch)
    def __call__(self,data):
        result=self.source.publish("CCRO",data)
        receipt=result.get("evidence",{})
        fruit=receipt.get("sandhi",{})
        state="SANDHI_COMMIT" if result.get("state")=="CONSUMED" and receipt.get("ccro_validation") is True and fruit.get("status")=="SANDHI_COMMIT" and fruit.get("local_record_complete") is True and isinstance(fruit.get("fruit_id"),str) else "UNCONFIRMED"
        detail=result.get("detail","") if result.get("state")=="FAILED" else fruit.get("status","NO_COMMIT")
        # Only a bounded transport diagnostic, never payload bytes or keys.
        detail=detail if isinstance(detail,str) and len(detail)<=160 and all(c.isalnum() or c in "_:-." for c in detail) else "REDACTED"
        print(f"JEV_SANDHI_OBSERVATION {data['cycle_id']} {state} {detail}",flush=True)
        return {"state":state,"evidence":receipt}
    def close(self):self.source.close()
