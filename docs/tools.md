# MCP tools and HTTPS requests

[Return to the examples](../README.md) · [API address and key requests](../README.md#api-access)

The bridge exposes 11 tools. All paths below are relative to the [current HTTPS base URL](../README.md#api-access). A single tool may issue several requests. If the service returns HTTP 429, wait for the interval in `Retry-After` before trying again.

Use `blaze-lab-mcp --list-tools` to inspect the complete input schemas offline. For model or equipment fields, use `model_info` or `equipment_info` with a key. The three solve tools accept `"full": true` to include the detailed response.

| Tool | Example arguments | Main HTTPS requests |
| --- | --- | --- |
| `health` | `{}` | GET `health` |
| `catalog` | `{"section":"templates"}` | GET `models`, `equipment/catalog` or `flowsheets/templates` |
| `model_info` | `{"model":"refrigeration"}` | GET `models/{model}` and `models/{model}/defaults` |
| `equipment_info` | `{"kind":"ref_condenser"}` | GET `equipment/{kind}/defaults` and `equipment/catalog` |
| `edit_equipment` | `{"edit":{"type":"ref_condenser","coil":{"geometry":{"tube_length_m":1.2573}}}}` | POST `equipment/edit` returns a validated copy |
| `solve_model` | `{"model":"refrigeration","inputs":{}}` | POST `models/{model}/solve` with native model defaults |
| `solve_refrigeration` | `{"inputs":{}}` | POST `models/refrigeration/solve` with both coils in geometry mode by default |
| `flowsheet` | `{"action":"solve","template":"refrigeration"}` | GET `flowsheets/templates`, POST `flowsheets/validate` and, if valid, POST `flowsheets/solve` |
| `coil` | `action` is `import`, `export` or `rate` | POST `equipment/coil/import/{kind}`, `equipment/coil/export` or `equipment/coil/rate-single-phase` |
| `seasonal` | `{"action":"catalog"}` | GET `seasonal/catalog` or `seasonal/schema`, POST `seasonal/calculate` |
| `lccp` | `{"action":"defaults"}` | GET `lccp/defaults` or POST `lccp/{action}` |

For direct HTTPS use, supply the same key as a Bearer token. This Python example submits the geometry reference case without using MCP.

```python
import os
import httpx
from blaze_mcp import CLOUD

auth = {"Authorization": "Bearer " + os.environ["BLAZE_API_KEY"]}
with httpx.Client(base_url=CLOUD, headers=auth, timeout=75, trust_env=False) as client:
    response = client.get("health")
    response.raise_for_status()
    print(response.json())
    inputs = {"evaporator_hx": "geometry", "condenser_hx": "geometry"}
    response = client.post("models/refrigeration/solve", json={"inputs": inputs})
    response.raise_for_status()
    result = response.json()
    print(result["diagnostics"], result["metrics"])
```
