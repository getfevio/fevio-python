# fevio (Python)

Python client for the Fevio company data API. One small class, sync, one dependency (`httpx`).

```sh
pip install fevio
```

## Sites

| `site=` | Data | Base URL |
|---|---|---|
| `"uk"` (default) | UK companies from Companies House | `https://www.fevio.co.uk/api/v1` |
| `"ro"` | Romanian companies | `https://www.fevio.ro/api/v1` |
| `"co"` | UK, Romania and the other countries in `countries()` | `https://www.fevio.co/api/v1` |

Create an API key in your Fevio account under **Account › API keys**, then pass it or set `FEVIO_API_KEY`.

## Examples

```python
from fevio import Fevio, FevioError

uk = Fevio()  # reads FEVIO_API_KEY

tesco = uk.company("00445790")
print(tesco["data"]["name"], tesco["cost"], tesco["credits"])

hits = uk.search("greggs", status="active", per_page=25)
for c in hits["data"]["results"]:
    print(c["company_number"], c["name"])

accounts = uk.financials("00445790", years=[2024, 2025])
score = uk.score("00445790")

# Officers and owners can answer "pending" (free) while Fevio reads Companies House.
import time
officers = uk.officers("00445790")
while officers.get("state") == "pending":
    time.sleep(4)
    officers = uk.officers("00445790")

ro = Fevio(site="ro")
petrom = ro.company("1590082")            # OMV Petrom
ro.search("dedeman", judet="Bacău")
ro.anaf("1590082")

eu = Fevio(site="co")
print(eu.countries())                     # free, no key
eu.company("ro:1590082")                  # cc:id, or eu.company("1590082", country="ro")

try:
    uk.company("99999999")
except FevioError as e:
    print(e.status, e.code)               # 404 COMPANY_NOT_FOUND
```

Every answer is the decoded JSON: `{"cost": ..., "credits": ..., "data": ...}`. Errors raise `FevioError` with `status`, `code` and `message`.

## Methods

| Method | UK | RO | co |
|---|---|---|---|
| `credits()` | yes | yes | yes |
| `search(q, status, page, per_page)` | yes | + `judet` | + `country` |
| `company(number)` | yes | yes | + `country` |
| `batch(numbers)` | yes | yes | + `country` |
| `financials(number, years)` | yes | yes | + `country` |
| `resolve(q, number, domain, postcode, town, limit)` | yes | `q, cui, domain, town, limit` | + `country` |
| `officers`, `owners`, `screening`, `beneficial_owners`, `score`, `filings` | yes | | yes |
| `location`, `contacts`, `changes(days)`, `countries()` | | | yes |
| `anaf`, `administrators`, `activities`, `efactura`, `monitor_oficial(limit)` | | yes | |

A method or parameter a site does not have raises `ValueError` before any request is sent. The list of endpoints comes from the OpenAPI specs (`src/fevio/operations.json`).

Prices per call and the free monthly credits are on the docs: https://docs.fevio.co.uk, https://docs.fevio.ro, https://docs.fevio.co.

## Tests

```sh
pip install -e ".[test]" && pytest
```

The tests use a mocked transport and never call the API.

## Licence

MIT
