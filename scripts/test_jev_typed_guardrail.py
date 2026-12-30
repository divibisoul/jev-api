import importlib.util
import pathlib
import sys
import json
import pytest
p=pathlib.Path(__file__).with_name("jev-typed-guardrail.py")
spec=importlib.util.spec_from_file_location("jev_typed_guardrail",p)
m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)

def valid():
    return {"request":{"model":"fixture-model","state":{"purpose":"synthetic shape check"},"questions":{
      "route":{"type":"choice","instructions":"Choose a route","criteria":{"one":"first","two":None}},
      "severity":{"type":"score","instructions":"Rank severity","criteria":["low","high"]},
      "review":{"type":"noul","instructions":"Review?"}}},
      "response":{"model":"fixture-model","answers":{"route":{"type":"choice","choice":"one","probabilities":{"one":0.9,"two":0.1},"confidence":0.9},
      "severity":{"type":"score","score":0.5,"confidence":0.7},
      "review":{"type":"noul","noul":0.25}}}}

def test_native_tool_contract_validate_three_types():
    x=m.validate_contract(valid())
    assert x["valid"] is True and x["question_count"]==3
    assert x["provider_executed"] is False and x["source_pin"]=="6bc07cf18b0641ea92343d8c589cfb922108b802"
    assert x["native_engine"]=="pydantic_ai.Tool.function_schema.validator"
    assert x["policy_state"]=="STRUCTURAL_ONLY_NO_ACTION_AUTHORIZED"

@pytest.mark.parametrize("change",[
 lambda v:v["response"]["answers"].pop("review"),
 lambda v:v["response"]["answers"].update({"unexpected":{"type":"noul","noul":0.1}}),
 lambda v:v["response"]["answers"]["review"].update({"noul":1.01}),
 lambda v:v["response"]["answers"]["review"].update({"noul":True}),
 lambda v:v["response"]["answers"]["route"].update({"choice":"not-declared"}),
 lambda v:v["response"]["answers"]["route"].update({"type":"noul","noul":0.5}),
 lambda v:v["response"]["answers"]["route"].update({"probabilities":{"other":0.5}}),
 lambda v:v["request"]["questions"]["severity"].update({"criteria":["same","same"]}),
 lambda v:v["request"].update({"state":4}),
 lambda v:v["response"]["answers"]["severity"].update({"score":float("inf")})
])
def test_invalid_fixture_denies_without_external_execution(change):
    v=valid();change(v);x=m.validate_contract(v)
    assert x["valid"] is False
    assert not x["provider_executed"]

def test_no_duplicate_keys():
    with pytest.raises(ValueError):m.decode_input(b'{"request":{},"request":{}}')
