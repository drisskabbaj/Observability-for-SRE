# Service level objectives

## Terms

- **SLI**, service level indicator: a measurement. Here, the share of stock requests that succeed.
- **SLO**, service level objective: the internal target for that measurement. Here, 99.9% over 30 days.
- **SLA**, service level agreement: a contract with consequences for missing a target. This lab has none. A real one would normally be looser than the SLO, so that the team can react before the contract is broken.

## Definitions

Both objectives cover `GET /api/stock/{sku}` on the public API.

| Objective | Good events | Eligible events | Target |
| --- | --- | --- | --- |
| Availability | 2xx responses | 2xx and 5xx responses | 99.9% |
| Latency | 2xx responses within 300 ms | 2xx and 5xx responses | 99% |

- Client errors are not eligible. An unknown SKU is a correct answer.
- A 5xx counts against both objectives. A fast error is not a good response.
- Latency uses the 0.3 second histogram bucket, which gives an exact count. The p95 on the dashboard is an estimate for diagnosis.
- Requests that never reach the API are not counted, for example when the API itself is down. `TargetDown` covers that case. Measuring it properly needs a probe outside the service.

## Calculations

```text
SLI              = good events / eligible events
Error budget     = 1 - target
Burn rate        = (1 - SLI) / error budget
Budget remaining = 1 - 30-day burn rate
```

At a burn rate of 1, the budget lasts exactly 30 days. The remaining budget can be negative, which shows by how much it is overspent. Without traffic there is no result at all, because 0 of 0 requests is not 100%.

### Worked example

These numbers are invented to show the arithmetic.

The API receives 1,000,000 eligible requests in 30 days, and 400 return a 5xx.

- SLI: 999,600 / 1,000,000 = 99.96%
- Error budget: 0.1% of 1,000,000 = 1,000 failed requests
- Burn rate: 0.04% / 0.1% = 0.4
- Budget remaining: 1 - 0.4 = 60%, or 600 more failures

## Burn-rate alerts

| Alert | Long window | Short window | Threshold | Minimum requests | Severity |
| --- | --- | --- | --- | --- | --- |
| Fast | 1 hour | 5 minutes | 14.4 | 100 in 1 hour | Critical |
| Medium | 6 hours | 30 minutes | 6 | 200 in 6 hours | Critical |
| Slow | 3 days | 6 hours | 1 | 1,000 in 3 days | Warning |

The thresholds come from the [Google SRE Workbook](https://sre.google/workbook/alerting-on-slos/). A rate of 14.4 for one hour uses 2% of a 30-day budget: 14.4 / 720 hours.

The long window shows that the problem matters. The short window shows that it is still happening, so the alert clears soon after recovery.

**Low traffic.** With 20 requests in an hour, one failure is a burn rate of 50. The minimum request counts stop that from paging anyone. The cost is that a full outage in very light traffic does not trigger these alerts, so `TargetDown` works without traffic.

## Lab alert

`LabStockApiErrorsShortWindow` fires when more than 5% of requests fail over one minute. It lets the drill finish in minutes. It is not an objective and does not change the 30-day window.

## Incomplete history

Until Prometheus has collected 30 days of data, the 30-day figures describe only the collected period. The **Collected history** panel on the Reliability dashboard shows how long that is. A short outage in a new lab can overspend the budget because there is little healthy traffic to compare it with.
