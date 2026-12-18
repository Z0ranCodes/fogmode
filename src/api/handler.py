import json


def lambda_handler(event: dict, context: object) -> dict[str, object]:
    del event, context
    return {
        "statusCode": 200,
        "headers": {"content-type": "application/json"},
        "body": json.dumps({"ok": True}),
    }
