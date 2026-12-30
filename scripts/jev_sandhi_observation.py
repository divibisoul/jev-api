"""Evidence from JEV-owned subscriber and control effects, not a provider execution."""
import json, re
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
        # A reference, not a second ledger or independent verification of SARA.
        safe=lambda v:isinstance(v,str) and re.fullmatch(r"[A-Za-z0-9_.:@-]{1,128}",v) is not None
        hexdigest=lambda v:isinstance(v,str) and re.fullmatch(r"[a-f0-9]{64}",v) is not None
        cycle=data.get("cycle_id");operation_corr=data.get("operation_correlation_id")
        identity={"cycle_id":cycle if safe(cycle) else None,"operation_correlation_id":operation_corr if safe(operation_corr) else None,
            "identity_registration_sha256_state":"LACUNA"}
        auth=result.get("receipt_authentication")
        if (state=="SANDHI_COMMIT" and safe(cycle) and safe(operation_corr) and isinstance(auth,dict) and
            auth.get("source_verified") is True and auth.get("origin")=="JEV" and auth.get("target")=="CCRO" and
            auth.get("correlation_id")==result.get("correlationId") and auth.get("event_id")==result.get("eventId") and
            fruit.get("fruit_id")=="SANDHI-FRUIT:"+sha(encode(["jev",cycle])) and
            fruit.get("owner_attested") is True and fruit.get("external_execution_verified") is False and
            fruit.get("canonical_promotion") is False and fruit.get("identity_registration_status")=="LOCAL_IDENTITY_REGISTERED" and
            all(hexdigest(fruit.get(k)) for k in ("identity_registration_sha256","record_sha256","snapshot_sha256")) and
            fruit.get("durability_state") in ("FILE_PERSISTED_NOT_RESTART_VERIFIED","PROCESS_LOCAL_NOT_DURABLE")):
            identity.update({k:fruit[k] for k in ("fruit_id","record_sha256","snapshot_sha256","identity_registration_sha256","identity_registration_status","durability_state")})
            identity.update(identity_registration_sha256_state="AUTHENTICATED_RECEIPT_FIELD",
                reference_scope="SOURCE_VERIFIED_OWNER_RECEIPT_NOT_LEDGER_RECONSTRUCTION",receipt_authentication=auth)
        print("JEV_SANDHI_IDENTITY_REFERENCE "+json.dumps(identity,separators=(",",":")),flush=True)
        return {"state":state,"evidence":receipt}
    def close(self):self.source.close()
