"""Output contracts shared by the generator, judge and evaluation harness."""

VERDICTS = ("supported", "contradicted", "unsupported")


def object_schema(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


STRING = {"type": "string"}
ANSWER_SCHEMA = object_schema(
    outcome={"type": "string", "enum": ["answer", "abstain"]},
    units={"type": "array", "items": object_schema(text=STRING, citation=STRING)},
)
JUDGE_SCHEMA = object_schema(
    assessments={"type": "array", "items": object_schema(
        index={"type": "integer"}, verdict={"type": "string", "enum": list(VERDICTS)}, reason=STRING,
    )},
    complete={"type": "boolean"}, completion_reason=STRING,
)


def require_fields(value, schema):
    if not isinstance(value, dict) or set(value) != set(schema["required"]):
        raise ValueError("object fields do not match the output contract")


def bounded_text(text, maximum):
    return isinstance(text, str) and bool(text.strip()) and len(text) <= maximum


def validate_answer(answer):
    require_fields(answer, ANSWER_SCHEMA)
    units = answer["units"]
    if answer["outcome"] not in ("answer", "abstain") or not isinstance(units, list) or len(units) > 8:
        raise ValueError("invalid answer status or units")
    if bool(units) != (answer["outcome"] == "answer"):
        raise ValueError("answers need cited units; abstentions cannot contain claims")
    for unit in units:
        require_fields(unit, ANSWER_SCHEMA["properties"]["units"]["items"])
        if not bounded_text(unit["text"], 500) or not bounded_text(unit["citation"], 100):
            raise ValueError("invalid claim text or citation")
    return answer


def validate_judgment(judgment, unit_count):
    require_fields(judgment, JUDGE_SCHEMA)
    assessments = judgment["assessments"]
    if not isinstance(assessments, list) or len(assessments) != unit_count:
        raise ValueError("judge must assess every answer unit exactly once")
    if type(judgment["complete"]) is not bool or not bounded_text(judgment["completion_reason"], 1000):
        raise ValueError("invalid completion judgment")
    indices = []
    for row in assessments:
        require_fields(row, JUDGE_SCHEMA["properties"]["assessments"]["items"])
        if type(row["index"]) is not int or row["verdict"] not in VERDICTS or not bounded_text(row["reason"], 600):
            raise ValueError("invalid claim index, verdict or reason")
        indices.append(row["index"])
    if sorted(indices) != list(range(1, unit_count + 1)):
        raise ValueError("judge used duplicate, missing or unknown unit indices")
    return judgment
