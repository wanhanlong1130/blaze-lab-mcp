"""Run five independent refrigeration cases via the hosted service using MCP over stdio."""
import asyncio
from copy import deepcopy
import json
from math import isclose
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def coil(graph, role):
    node, = [n for n in graph["nodes"] if n["type"] == "ref_" + role]
    return node["design"]["coil"]


def cases(template, designs):
    """Build D02 from the template and create each alternative from a fresh copy."""
    base = deepcopy(template)
    for role in ("evaporator", "condenser"):
        node, = [n for n in base["nodes"] if n["type"] == "ref_" + role]
        node["params"][role + "_hx"] = "geometry"
        node["design"] = deepcopy(designs[role])
    condenser = coil(base, "condenser")["geometry"]
    if (condenser["height_tubes"] * condenser["depth_rows"] != 30
            or not isclose(condenser["tube_length_m"], 1.143)
            or not isclose(coil(base, "evaporator")["geometry"]["tube_length_m"], 0.45212)
            or not isclose(coil(base, "condenser")["air_mass_flow_kg_s"], 1.189653407833199)):
        raise ValueError("The server defaults have changed. Check the reference geometry and airflow.")
    graphs = {f"D0{i}": deepcopy(base) for i in range(2, 7)}
    coil(graphs["D03"], "evaporator")["geometry"]["tube_length_m"] *= 1.10
    coil(graphs["D04"], "condenser")["geometry"]["tube_length_m"] *= 1.10
    coil(graphs["D05"], "condenser")["air_mass_flow_kg_s"] *= 1.20
    routing = coil(graphs["D06"], "condenser")["geometry"]
    routing["circuits"] = [list(range(10, 0, -1)), list(range(11, 21)), list(range(30, 20, -1))]
    routing["flow_fractions"] = [1 / 3] * 3
    return graphs


async def run(call):
    health = await call("health")
    template = await call("flowsheet", action="template", template="refrigeration")
    designs = {}
    for role in ("evaporator", "condenser"):
        data = await call("equipment_info", kind="ref_" + role)
        designs[role] = data["equipment"]["design"]
    report = {"health": health, "cases": {}}
    for case, graph in cases(template["graph"], designs).items():
        # The bridge validates each graph before submitting a solve.
        result = await call("flowsheet", action="solve", graph=graph, full=True)
        if not result.get("converged"):
            raise RuntimeError(f"{case} failed validation or convergence: {result.get('diagnostics')}")
        report["cases"][case] = {"graph": graph, "result": result}
    return report


async def main():
    key = os.environ.get("BLAZE_API_KEY")
    if not key:
        raise SystemExit("Set BLAZE_API_KEY in the environment to run the hosted example.")
    params = StdioServerParameters(
        command=sys.executable, args=[str(Path(__file__).resolve().parents[1] / "blaze_mcp.py")],
        env={"BLAZE_API_KEY": key},
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()

        async def call(name, **args):
            reply = await session.call_tool(name, args)
            if reply.isError:
                raise RuntimeError(reply.content[0].text)
            return json.loads(reply.content[0].text)

        print(json.dumps(await run(call), indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    asyncio.run(main())
