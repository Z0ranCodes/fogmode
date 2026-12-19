import os
from datetime import datetime, timezone
from decimal import Decimal

import boto3


def main() -> None:
    table_name = os.environ.get("TIMETABLE_TABLE")
    region = os.environ.get("AWS_DEFAULT_REGION")
    if not table_name:
        raise RuntimeError("Missing required environment variable: TIMETABLE_TABLE")
    if not region:
        raise RuntimeError("Missing required environment variable: AWS_DEFAULT_REGION")

    table = boto3.resource("dynamodb", region_name=region).Table(table_name)
    now = int(datetime.now(timezone.utc).timestamp())
    with table.batch_writer() as batch:
        for index in range(1, 13):
            departure_ts = now + index * 30 * 60
            train_id = f"HUB-DEST-{index:03d}"
            batch.put_item(
                Item={
                    "station_code": "HUB",
                    "dep_key": f"{departure_ts}#{train_id}",
                    "departure_ts": Decimal(str(departure_ts)),
                    "train_id": train_id,
                    "train_name": f"Demo Service {index:02d}",
                    "dest": "DEST",
                }
            )
    print(f"Seeded 12 HUB-to-DEST services in {table_name}.")


if __name__ == "__main__":
    main()
