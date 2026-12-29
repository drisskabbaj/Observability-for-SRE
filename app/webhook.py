"""Local alert receiver. It keeps recent notifications in memory so that drills can check them."""

import json
from collections import deque
from datetime import datetime, timezone

from fastapi import FastAPI, Request

app = FastAPI(title="Alert webhook receiver")
received: deque[dict] = deque(maxlen=500)


@app.post("/alerts")
async def receive(request: Request):
    payload = await request.json()
    now = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    for alert in payload["alerts"]:
        entry = {
            "received_at": now,
            "status": alert["status"],
            "labels": alert["labels"],
            "annotations": alert["annotations"],
            "starts_at": alert["startsAt"],
            "ends_at": alert["endsAt"],
        }
        received.append(entry)
        print(json.dumps(entry), flush=True)
    return {"accepted": len(payload["alerts"])}


@app.get("/alerts")
async def list_alerts():
    return list(received)


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}
