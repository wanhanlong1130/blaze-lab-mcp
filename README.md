# Blaze Lab MCP

Build a refrigeration cycle, change one component and check the result. The bridge connects a local [Model Context Protocol](https://modelcontextprotocol.io/) (MCP) client to the Blaze Lab solver over HTTPS.

[API access](#api-access) · [Quick start](#quick-start) · [Worked examples](#worked-examples) · [All 11 tools](docs/tools.md) · [Citation](#citation)

![D02 single-stage R410A cycle with calculated temperatures and pressures at the compressor, condenser, expansion valve and evaporator outlets.](docs/figures/d02-cycle.svg)

**D02 · Reference cycle.** Follow the arrows from the compressor to the condenser, expansion valve and evaporator. Each temperature and pressure pair describes the refrigerant leaving a component. The calculation gives 8.18 kW of cooling for 1.91 kW of electrical input.

## API access

| Service information | Details |
| --- | --- |
| **Temporary HTTPS base URL** | `https://1.14.60.157/api/v1/` |
| **Address status** | This IP address is temporary. The official service URL will replace it here when available. |
| **API key** | **Contact the corresponding author** of *Generating and revising refrigeration models with AI agents* to request a key. Repository access alone does not grant access to the solver. |
| **Authentication** | Supply `BLAZE_API_KEY` through your client's secret manager or the server process environment. Direct HTTPS requests use Bearer authentication. |

Configure your MCP client to launch the local bridge over **stdio**. The IP address above is the REST API used by the bridge. Keep keys out of prompts, configuration files, GitHub issues and reports. Live calls send the supplied equipment data to the hosted solver.

## Quick start

From the repository root, install with Python 3.10 or later. Listing the tools and running the tests work offline after installation and require no key.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
blaze-lab-mcp --list-tools
python -m unittest discover -s tests -v
```

<details>
<summary><strong>Configure a desktop MCP client</strong></summary>

Replace the example path with the output of `command -v blaze-lab-mcp` in the active environment. Configure the client to pass `BLAZE_API_KEY` to this process.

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

Call `health` with `{}` and record `application_version` and `version` (the API version). Then call `solve_refrigeration` with `{"inputs":{}}` to run D02 with both heat exchangers in geometry mode.

</details>

## Worked examples

Each change starts from a fresh copy of D02. The diagrams and table use local calculations with Blaze Lab 0.9.2 and API 1.5.0. Section 4 of the paper reports the earlier runs with Blaze Lab 0.9.0 and API 1.3.0.

### D04 · Lengthen the condenser tubes

Increase each tube length from 1.1430 to 1.2573 m. Keep the four original refrigerant circuits. Send these arguments to `solve_refrigeration`.

```json
{
  "inputs": {
    "condenser_coil": {
      "geometry": {"tube_length_m": 1.2573}
    }
  }
}
```

![D04 finned-tube condenser showing the additional 114.3 mm and the changes in cooling capacity, COP and refrigerant pressure drop.](docs/figures/d04-condenser.svg)

The longer tubes raise the coefficient of performance (COP) from 4.284 to 4.427. The refrigerant pressure drop also rises, from 1.490 to 1.649 kPa.

### D06 · Reroute the same 30 tubes

Return to the original tube length. Split the refrigerant equally among three paths and check each ordered tube list from inlet to outlet.

![D06 condenser circuit A runs from tube 10 to 1, B from 11 to 20 and C from 30 to 21. Each carries one third of the refrigerant.](docs/figures/d06-circuits.svg)

<details>
<summary><strong>Show the complete D06 arguments for solve_refrigeration</strong></summary>

```json
{
  "inputs": {
    "condenser_coil": {
      "geometry": {
        "circuits": [
          [10, 9, 8, 7, 6, 5, 4, 3, 2, 1],
          [11, 12, 13, 14, 15, 16, 17, 18, 19, 20],
          [30, 29, 28, 27, 26, 25, 24, 23, 22, 21]
        ],
        "flow_fractions": [0.3333333333333333, 0.3333333333333333, 0.3333333333333333]
      }
    }
  }
}
```

</details>

Reversing circuit B preserves both the tube count and the flow split. Check that the first tube is **11** and the last is **20**. A COP comparison alone cannot establish the flow direction.

### Run all five cases

With a key in the environment, run the [Section 4 client](examples/section4.py) from the repository root. It retrieves the template and coil designs, validates each flowsheet and saves the server versions, input graphs and full results.

```sh
python examples/section4.py > report.json
```

| Case | Change from D02 | Cooling (kW) | Input (kW) | COP | Condenser pressure drop (kPa) |
| --- | --- | ---: | ---: | ---: | ---: |
| D02 | Reference cycle | 8.180 | 1.910 | 4.284 | 1.490 |
| D03 | Evaporator tubes 10% longer | 8.320 | 1.919 | 4.335 | 1.533 |
| D04 | Condenser tubes 10% longer | 8.257 | 1.865 | 4.427 | 1.649 |
| D05 | Condenser air mass flow up 20% | 8.231 | 1.881 | 4.377 | 1.498 |
| D06 | Three equal-flow condenser circuits | 8.298 | 1.842 | 4.505 | 3.342 |

At a condenser pressure-drop limit of 2 kPa, D04 qualifies and D06 exceeds the limit. Check convergence, the energy residual and unrounded metrics before selecting a design. D05 holds fan power and the air-side heat transfer coefficient fixed.

The recorded study results and the separate local MCP server for the offline example in Section 5 are part of the paper's accompanying files. For other calculations, see the [tool reference and direct HTTPS example](docs/tools.md).

## Citation

Blaze Lab, 2026. *Blaze Lab MCP: A bridge to the refrigeration simulation service*. Version 0.1.1. [GitHub](https://github.com/wanhanlong1130/blaze-lab-mcp). [Citation metadata](CITATION.cff)
