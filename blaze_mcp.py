"""MCP bridge for the hosted Blaze Lab HTTPS API. Use --list-tools for offline discovery."""
import argparse
import asyncio
import json
import os
import re
from typing import Literal

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field

# Temporary HTTPS endpoint. Update this constant and the README API access table together.
CLOUD = "https://1.14.60.157/api/v1/"
Object = dict[str, object]


def identifier(value: str) -> str:
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,79}", value):
        raise ToolError("Use an ID from the Blaze catalog.")
    return value


def summarize(result: dict, full: bool):
    if full:
        return result
    return {k: v for k, v in result.items() if k in (
        "model", "metrics", "valid", "converged", "solver", "diagnostics", "balance", "utilities")}


# Single-speed compressor maps supersede these controls in API 1.5.0.
INACTIVE_CONTROLS = (
    "compressor_speed_rpm", "compressor_displacement_cm3_rev",
    "compressor_volumetric_efficiency", "compressor_isentropic_efficiency",
)


def create_server(*, transport=None):
    """Expose only predetermined API routes. Tests can inject an in-memory transport."""
    lock = asyncio.Lock()
    server = FastMCP("blaze", log_level="WARNING", instructions=(
        "Blaze Lab sends model inputs to the hosted solver. Inspect the units and defaults "
        "before editing. Check convergence, residuals and diagnostics before comparing cases. "
        "Equipment edits return copies."
    ))

    async def call(route, body=None, *, params=None, xml=None):
        key = os.environ.get("BLAZE_API_KEY", "").strip()
        if not key or not key.isascii() or not key.isprintable() or " " in key:
            raise ToolError("Set BLAZE_API_KEY in the server environment before calling tools.")
        headers = {"Authorization": "Bearer " + key}
        kwargs = {}
        if body is not None:
            kwargs["json"] = body
        if xml is not None:
            kwargs.update(content=xml.encode(), headers={"Content-Type": "application/xml"})
        try:
            async with lock, httpx.AsyncClient(
                base_url=CLOUD, headers=headers, transport=transport,
                timeout=75, follow_redirects=False, trust_env=False,
            ) as client:
                r = await client.request("POST" if kwargs else "GET", route, params=params, **kwargs)
        except httpx.HTTPError as exc:
            raise ToolError(f"Blaze HTTPS request failed ({type(exc).__name__})") from None
        if not r.is_success:
            retry = r.headers.get("Retry-After")
            detail = r.text if r.status_code in (400, 404, 422, 429) else r.reason_phrase
            message = f"Blaze HTTP {r.status_code} {detail}" + (f" Retry-After {retry}s" if retry else "")
            raise ToolError(message.replace(key, "[redacted]")[:3000])
        if route == "equipment/coil/export":
            return {"xml": r.text}
        return r.json()

    @server.tool()
    async def health() -> dict:
        """Return the service status, application version and API version."""
        return {"backend": "cloud", **await call("health")}

    @server.tool()
    async def catalog(section: Literal["models", "equipment", "templates"] = "models") -> dict:
        """List available models, equipment types or flowsheet templates."""
        route, group = {"models": ("models", "models"), "equipment": ("equipment/catalog", "blocks"),
                        "templates": ("flowsheets/templates", "templates")}[section]
        items = (await call(route))[group]
        return {section: [{k: x[k] for k in ("id", "type", "name", "label", "description") if k in x}
                          for x in items]}

    @server.tool()
    async def model_info(model: str = "refrigeration") -> dict:
        """Retrieve model inputs, units, defaults and structured input descriptions."""
        path = "models/" + identifier(model)
        return {**await call(path), "defaults": (await call(path + "/defaults"))["inputs"]}

    @server.tool()
    async def equipment_info(kind: str) -> dict:
        """Return the equipment specification and default document for a kind such as ref_condenser."""
        doc = await call(f"equipment/{identifier(kind)}/defaults")
        specs = (await call("equipment/catalog"))["blocks"]
        return {"equipment": doc, "spec": next(s for s in specs if s["type"] == kind)}

    @server.tool()
    async def edit_equipment(edit: Object) -> dict:
        """Validate and return an equipment copy. Supply type or equipment in edit, with optional params, coil or compressor_map. A coil patch selects geometry. Set compressor_map to null to remove a map."""
        return await call("equipment/edit", edit)

    @server.tool()
    async def solve_model(model: str, inputs: Object, full: bool = False) -> dict:
        """Solve a model using its native defaults with the supplied overrides. Set full for streams and component details."""
        return summarize(await call(f"models/{identifier(model)}/solve", {"inputs": inputs}), full)

    @server.tool()
    async def solve_refrigeration(inputs: Object, full: bool = False) -> dict:
        """Solve a single-stage refrigeration cycle with both coils in geometry mode by default. Pass inputs={} for the reference, or override fields such as condenser_coil.geometry.tube_length_m or compressor_speed_rpm. Return the request, metrics and diagnostics."""
        data = {"evaporator_hx": "geometry", "condenser_hx": "geometry", **inputs}
        for role in ("evaporator", "condenser"):
            if data[role + "_hx"] == "geometry":
                if any(role + suffix in data for suffix in ("_air_mass_flow_kg_s", "_ua_W_K")):
                    raise ToolError(f"Geometry uses {role}_coil.air_mass_flow_kg_s, not UA controls")
            elif role + "_coil" in data:
                raise ToolError(f"Set {role}_hx=geometry to apply {role}_coil")
        if data.get("compressor_map") is not None:
            if inactive := sorted(data.keys() & set(INACTIVE_CONTROLS)):
                raise ToolError(f"Remove controls inactive in map10: {inactive}")
        return {"inputs": data, **await solve_model("refrigeration", data, full)}

    # DSH 0.2.2 rejects anyOf. Use optional object fields with factories rather than nullable unions.
    @server.tool()
    async def flowsheet(action: Literal["template", "validate", "solve"], template: str = "",
                        graph: Object = Field(default_factory=dict), devices: Object = Field(default_factory=dict),
                        full: bool = False) -> dict:
        """Load, validate or solve a flowsheet. Supply a template ID or a graph. Optional devices replace parameters and design by node ID. A solve validates the graph first."""
        if bool(template) == bool(graph):
            raise ToolError("Supply exactly one of template or graph")
        if template:
            items = (await call("flowsheets/templates"))["templates"]
            graph = next((t["graph"] for t in items if t["id"] == template), None)
            if graph is None:
                raise ToolError("Unknown template. See catalog(templates).")
        if devices:
            nodes = {n["id"]: n for n in graph["nodes"]}
            for node_id, device in devices.items():
                if not isinstance(device, dict) or node_id not in nodes or device.get("type") != nodes[node_id]["type"]:
                    raise ToolError(f"Check device type and node ID: {node_id}")
                doc = await call("equipment/validate", device)
                nodes[node_id]["params"] = doc["params"]
                nodes[node_id].pop("design", None)
                if "design" in doc:
                    nodes[node_id]["design"] = doc["design"]
        if action == "template":
            return {"graph": graph}
        checked = await call("flowsheets/validate", graph)
        if action == "validate" or not checked["valid"]:
            return checked
        return summarize(await call("flowsheets/solve", graph), full)

    @server.tool()
    async def coil(action: Literal["import", "export", "rate"], kind: Literal["", "ref_evaporator", "ref_condenser"] = "",
                   xml: str = "", equipment: Object = Field(default_factory=dict), boundary: Object = Field(default_factory=dict)) -> dict:
        """Import CHX text with kind and xml, export an equipment document, or rate a single-phase coil with equipment and boundary."""
        if action == "import":
            if not xml or not kind:
                raise ToolError("Supply xml and kind")
            return await call("equipment/coil/import/" + kind, xml=xml)
        if not equipment:
            raise ToolError("Supply equipment")
        if action == "export":
            return await call("equipment/coil/export", equipment)
        if not boundary:
            raise ToolError("Supply boundary")
        return await call("equipment/coil/rate-single-phase", {"equipment": equipment, "boundary": boundary})

    @server.tool()
    async def seasonal(action: Literal["catalog", "schema", "calculate"], data: Object = Field(default_factory=dict)) -> dict:
        """Inspect seasonal efficiency versions or schemas, or calculate SEER/HSPF from data."""
        if action == "calculate":
            return await call("seasonal/calculate", data or {})
        return await call("seasonal/" + action, params=data if action == "schema" else None)

    @server.tool()
    async def lccp(action: Literal["defaults", "calculate", "seasonal", "import-performance-table", "import-cycle-results"],
                   data: Object = Field(default_factory=dict)) -> dict:
        """Get life cycle climate performance defaults, import performance data, evaluate seasonal use or calculate emissions."""
        if action == "defaults":
            return await call("lccp/defaults")
        if not data:
            raise ToolError("Supply data")
        return await call("lccp/" + action, data)

    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list-tools", action="store_true", help="Print MCP input schemas without network access")
    options = parser.parse_args()
    server = create_server()
    if options.list_tools:
        tools = asyncio.run(server.list_tools())
        print(json.dumps([t.model_dump(mode="json", exclude_none=True) for t in tools], indent=2))
        return
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
