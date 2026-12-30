"""Local JEV contract guardrail. No inference, model, transport or authorization."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from pydantic_ai import _function_schema as native_schema, tools as native_tools
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError, model_validator
from pydantic_ai import Tool, __version__ as native_version

PIN = "6bc07cf18b0641ea92343d8c589cfb922108b802"
NATIVE_ENGINE = "pydantic_ai.Tool.function_schema.validator"
MAX_INPUT = 256 * 1024
NATIVE_EXPECTED = {"_function_schema.py":"15b52bb06f88edd6fa12ed5f45b6edb0733140e480c15f1c10034016f3dca031","tools.py":"9fefaecdeeffc283f1937bf682a602562b2af98fedf713bb12f7e256e33dd39b"}
NATIVE_OBSERVED={Path(module.__file__).name:hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest() for module in (native_schema,native_tools)}
Text = Annotated[str, Field(strict=True, min_length=1, max_length=4096)]
Probability = Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]
Finite = Annotated[float, Field(strict=True, allow_inf_nan=False)]


class StrictObject(BaseModel):
    # Unknown provider fields are retained rather than silently removed.
    model_config = ConfigDict(strict=True, extra="allow")


class ChoiceQuestion(StrictObject):
    type: Literal["choice"]
    instructions: Text
    criteria: Annotated[dict[Text, Text | None], Field(min_length=1, max_length=100)]


class ScoreQuestion(StrictObject):
    type: Literal["score"]
    instructions: Text
    criteria: Annotated[list[Text], Field(min_length=2, max_length=100)]

    @model_validator(mode="after")
    def distinct(self):
        if len(set(self.criteria)) != len(self.criteria):
            raise ValueError("score levels must be distinct")
        return self


class NoulQuestion(StrictObject):
    type: Literal["noul"]
    instructions: Text
    yes: Text | None = None
    no: Text | None = None


Question = Annotated[ChoiceQuestion | ScoreQuestion | NoulQuestion, Field(discriminator="type")]


class DecisionRequest(StrictObject):
    model: Text
    state: str | dict[str, JsonValue] | list[str]
    questions: Annotated[dict[Text, Question], Field(min_length=1, max_length=100)]


class ChoiceAnswer(StrictObject):
    type: Literal["choice"]
    choice: Text
    probabilities: dict[Text, Probability] | None = None
    confidence: Probability | None = None


class ScoreAnswer(StrictObject):
    type: Literal["score"]
    score: Finite
    # Source README describes a legend, but does not establish exact range/shape.
    legend: JsonValue | None = None
    probabilities: dict[Text, Probability] | list[Probability] | None = None
    confidence: Probability | None = None


class NoulAnswer(StrictObject):
    type: Literal["noul"]
    noul: Probability


Answer = Annotated[ChoiceAnswer | ScoreAnswer | NoulAnswer, Field(discriminator="type")]


class DecisionResponse(StrictObject):
    model: Text
    answers: Annotated[dict[Text, Answer], Field(min_length=1, max_length=100)]
    usage: dict[str, JsonValue] | None = None


class ContractPair(StrictObject):
    request: DecisionRequest
    response: DecisionResponse


def inspect_pair(pair: ContractPair) -> dict:
    """Inspect request and response correspondence without authorizing any action."""
    req,res=pair.request,pair.response
    if set(req.questions) != set(res.answers):
        raise ValueError("question/answer identity sets differ")
    for identity,question in req.questions.items():
        answer=res.answers[identity]
        if question.type!=answer.type:
            raise ValueError("question/answer types differ")
        if isinstance(question,ChoiceQuestion) and isinstance(answer,ChoiceAnswer):
            if answer.choice not in question.criteria:
                raise ValueError("undeclared choice")
            if answer.probabilities is not None and not set(answer.probabilities)<=set(question.criteria):
                raise ValueError("undeclared choice probability label")
    return {"question_count":len(req.questions),"types":sorted({q.type for q in req.questions.values()})}


# This is the actual pinned upstream Tool schema construction and compiled validator.
TOOL=Tool(inspect_pair, name="jev_typed_decision_contract", strict=True)


def base_receipt():
    return {"source_pin":PIN,"native_engine":NATIVE_ENGINE,"native_version":native_version,"native_source_hashes":NATIVE_OBSERVED,
            "provider_executed":False,"policy_state":"STRUCTURAL_ONLY_NO_ACTION_AUTHORIZED",
            "schema_sha256":hashlib.sha256(json.dumps(TOOL.tool_def.parameters_json_schema,sort_keys=True,separators=(",",":")).encode()).hexdigest()}


def validate_contract(value):
    receipt=base_receipt()
    if not native_version.endswith("+6bc07cf") or NATIVE_OBSERVED != NATIVE_EXPECTED:
        return {**receipt,"valid":False,"code":"JEV_NATIVE_PIN_VERSION_MISMATCH"}
    try:
        parsed=TOOL.function_schema.validator.validate_python(value)
        result=TOOL.function_schema.function(**parsed)
    except (ValidationError,ValueError,TypeError):
        # No record contents or submitted data in an error receipt.
        return {**receipt,"valid":False,"code":"JEV_TYPED_CONTRACT_REJECTED"}
    return {**receipt,**result,"valid":True,"code":"JEV_TYPED_CONTRACT_VERIFIED"}


def decode_input(raw:bytes):
    if len(raw)>MAX_INPUT:raise ValueError("input exceeds limit")
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:raise ValueError("duplicate JSON member")
            result[key]=value
        return result
    def invalid_constant(_):raise ValueError("non-finite JSON number")
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=invalid_constant)


if __name__=="__main__":
    if sys.argv[1:]==["--describe"]:
        output={**base_receipt(),"schema":TOOL.tool_def.parameters_json_schema,"scope":"LOCAL_TYPED_GUARDRAIL"}
    elif sys.argv[1:]:
        output={**base_receipt(),"valid":False,"code":"JEV_ARG_INVALID"}
    else:
        try:output=validate_contract(decode_input(sys.stdin.buffer.read(MAX_INPUT+1)))
        except (ValueError,UnicodeError):output={**base_receipt(),"valid":False,"code":"JEV_INVALID_JSON"}
    print(json.dumps(output,separators=(",",":"),allow_nan=False))
