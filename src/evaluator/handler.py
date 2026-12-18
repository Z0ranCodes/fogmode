import json


def lambda_handler(event: dict, context: object) -> None:
    del event, context
    print(json.dumps({"event": "tick", "component": "evaluator"}))
