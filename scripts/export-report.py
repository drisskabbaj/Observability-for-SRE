#!/usr/bin/env python3
"""Turn the observations of an incident drill into a Markdown report.

Exits with an error if any expected evidence is missing. The report is still written
and names what is missing.
"""

import json
import sys
from datetime import datetime

REQUIRED = {
    "baseline": "Healthy baseline metrics",
    "symptom": "HTTP 503 seen by a client",
    "metric": "Raised 5xx ratio in Prometheus",
    "firing": "Firing notification at the webhook",
    "log": "Error log in Loki",
    "trace": "Matching trace in Tempo",
    "recovery": "HTTP 200 after the restart",
    "resolved": "Resolved notification at the webhook",
    "traffic": "k6 traffic summary",
}


def parse(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def seconds(start, end):
    return f"{(parse(end) - parse(start)).total_seconds():.1f} s"


def build(data):
    found, times = data["evidence"], data.get("times")
    missing = [text for key, text in REQUIRED.items() if key not in found]
    if not times:
        missing.append("Complete set of drill timestamps")
    lines = ["# Incident report: stock API outage", ""]
    add = lines.append

    add(f"Result: **{'incomplete, evidence is missing' if missing else 'all evidence collected'}**")
    add("")
    add("This was a controlled drill on a local lab. All times are UTC.")
    if missing:
        lines += ["", "## Missing evidence", ""] + [f"- {item}" for item in missing]

    lines += ["", "## Timeline", "", "| Time | Type | Event |", "| --- | --- | --- |"]
    for item in sorted(data["timeline"], key=lambda entry: parse(entry["at"])):
        stamp = parse(item["at"]).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        lines.append(f"| {stamp} | {item['kind'].capitalize()} | {item['text']} |")

    lines += ["", "## User-visible symptoms", ""]
    if symptom := found.get("symptom"):
        add(
            f"Stock requests returned HTTP {symptom['status']} in {symptom['seconds']:.3f} s "
            f"with the message \"{symptom['body']['detail']}\"."
        )
    if traffic := found.get("traffic"):
        add("")
        add(
            f"k6 sent {traffic['requests']} requests during the drill: {traffic['status_200']} returned 200, "
            f"{traffic['status_503']} returned 503 and {traffic['unexpected']} returned anything else."
        )

    lines += ["", "## Detection and recovery", "", "| Measure | Observed |", "| --- | --- |"]
    if times:
        add(f"| Fault injected to first 503 seen by the probe | {seconds(times['fault'], times['first_failure'])} |")
        if "firing" in found:
            add(f"| Fault injected to firing notification | {seconds(times['fault'], found['firing']['received_at'])} |")
        add(f"| Restart command to first HTTP 200 | {seconds(times['restart'], times['recovered'])} |")
        if "resolved" in found:
            add(f"| Restart command to resolved notification | {seconds(times['restart'], found['resolved']['received_at'])} |")
        add(f"| Fault injected to first HTTP 200 | {seconds(times['fault'], times['recovered'])} |")
    else:
        add("| All measures | Not available, the drill did not finish |")

    lines += ["", "## Evidence", ""]
    if base := found.get("baseline"):
        add(
            f"- **Baseline:** {base['request_rate']:.2f} requests per second, "
            f"{base['error_ratio']:.2%} errors, p95 {base['p95_seconds'] * 1000:.1f} ms."
        )
    if metric := found.get("metric"):
        add(f"- **Metric:** the one-minute 5xx ratio had reached {metric['error_ratio']:.2%} when first seen above 5%.")
    if firing := found.get("firing"):
        add(f"- **Alert:** `{firing['labels']['alertname']}`: {firing['annotations']['summary']}.")
    if log := found.get("log"):
        add(
            f"- **Log:** `{log['message']}`, severity {log['severity']}, error type `{log['error_type']}`, "
            f"trace ID `{log['trace_id']}`."
        )
    if trace := found.get("trace"):
        add("- **Trace:** the same trace ID in Tempo has these spans and none from inventory:")
        for span in trace:
            detail = f", exception `{', '.join(span['exceptions'])}`" if span["exceptions"] else ""
            add(f"  - `{span['service']}` {span['kind']} `{span['name']}`: {span['status']}{detail}")

    lines += ["", "## Cause and recovery", ""]
    if found.get("symptom") and found.get("trace"):
        add("- **Injected fault:** the drill stopped the inventory container.")
        add(
            "- **Cause confirmed by the signals:** the API could not reach inventory. "
            "Its outgoing call failed and no inventory span exists for the same trace."
        )
    else:
        add("- The collected evidence does not confirm a cause.")
    if found.get("recovery"):
        add("- **Recovery:** the drill restarted inventory and stock requests succeeded again.")
    else:
        add("- **Recovery:** not confirmed by this drill.")

    lines += [
        "",
        "## Follow-up actions",
        "",
        "These are proposals, not completed work.",
        "",
        "- Run more than one inventory instance so that one stopped process is not an outage.",
        "- Serve the last known stock level, marked as stale, when inventory is unavailable.",
        "- Add a circuit breaker so that a slow dependency does not hold every request until the timeout.",
        "",
    ]
    return "\n".join(lines), missing


def main():
    if len(sys.argv) != 3:
        sys.exit("Usage: export-report.py OBSERVATIONS.json REPORT.md")
    with open(sys.argv[1], encoding="utf-8") as source:
        report, missing = build(json.load(source))
    with open(sys.argv[2], "w", encoding="utf-8", newline="\n") as target:
        target.write(report)
    print(f"Report: {sys.argv[2]}")
    if missing:
        sys.exit("Missing evidence: " + "; ".join(missing))


if __name__ == "__main__":
    main()
