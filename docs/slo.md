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
- Requests that never reach the API are not counted, for example when the API itself is down. Measuring it properly needs a probe outside the service.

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
