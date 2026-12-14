# Blaze Lab MCP

An MCP client can use this bridge to load a refrigeration cycle, change a component and check the resulting flowsheet. The bridge runs locally over standard input and output (stdio). The Blaze Lab service runs the numerical calculations over HTTPS. The REST base URL belongs to the bridge and cannot serve as a remote MCP endpoint.

## Install and inspect the tools

From the repository root, use Python 3.10 or later.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
blaze-lab-mcp --list-tools
python -m unittest discover -s tests -v
```

Tool discovery and the offline tests work without a service account. The reference environment used Python 3.12, MCP 1.30.0, HTTPX 0.28.1 and Pydantic 2.14.4.

## Connect an MCP client

Use the installed executable as a stdio server. Replace the example path with the output of `command -v blaze-lab-mcp` in the active environment.

```json
{
  "mcpServers": {
    "blaze": {
      "command": "/absolute/path/to/.venv/bin/blaze-lab-mcp",
      "args": []
    }
  }
}
```

Have the client supply `BLAZE_API_KEY` to the server process through its secret manager or process environment. Repository access and service access are separate. The service operator issues keys. Keep them out of prompts, code and reports. Each live tool call sends its inputs to the hosted service. Use only equipment data that you are authorized to send.

Call `health` first and record `application_version` and `version` (the API version). For a quick check, call `solve_refrigeration` with `{"inputs":{}}`. To change only the condenser tube length, submit the following arguments in a separate call.

```json
{"inputs":{"condenser_coil":{"geometry":{"tube_length_m":1.2573}}}}
```

Check convergence and the energy residual before comparing capacity, power, cooling COP and condenser pressure drop. A COP comparison alone cannot confirm the tube order.

## Five cases from Section 4

[The example client](examples/section4.py) loads the refrigeration template and both dry-coil designs. It copies D02 independently for each change and saves the exact input graphs, server versions and full responses. Run it from this checkout with the service key supplied through the process environment.

```sh
python examples/section4.py > report.json
```

| Case | Change from D02 |
| --- | --- |
| D02 | Geometry calculations for both coils, with 0.45212 m evaporator tubes and 1.143 m condenser tubes |
| D03 | Increase the evaporator tube length by 10% |
| D04 | Increase the condenser tube length by 10% |
| D05 | Increase condenser air mass flow by 20% while retaining fan power and the heat transfer coefficient |
| D06 | Route three equal-flow circuits through tubes 10 to 1, 11 to 20 and 30 to 21, respectively |

The study used Blaze Lab 0.9.0 with API 1.3.0. This bridge targets Blaze Lab 0.9.2 with API 1.5.0. Compare the saved inputs, versions and unrounded metrics before interpreting differences from Table 2. The script runs new calculations using the available service. The recorded results and the separate offline solver and local MCP server for Section 5 belong to the manuscript’s accompanying files.

## MCP tools and HTTPS requests

The bridge sends authenticated requests to `https://1.14.60.157/api/v1/`. The routes below are relative to that base. A compound tool can make several requests. Allow time for a solve and respect the server’s `Retry-After` response on HTTP 429.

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

## Citation

Blaze Lab, 2026. Blaze Lab MCP: A bridge to the refrigeration simulation service. Version 0.1.0. GitHub. https://github.com/wanhanlong1130/blaze-lab-mcp
