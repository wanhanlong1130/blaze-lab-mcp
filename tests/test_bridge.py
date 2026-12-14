"""Offline integration and request tests. No account, API key or solver needed."""
import json
import os
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp.exceptions import ToolError

from blaze_mcp import CLOUD, create_server
from examples.section4 import cases, coil

ROOT = Path(__file__).resolve().parents[1]


class Tests(unittest.IsolatedAsyncioTestCase):
    def test_documented_endpoint(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        section = readme.split("## API access\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn(f"`{CLOUD}`", section)
        self.assertIn("BLAZE_API_KEY", section)
        self.assertEqual(readme.count(CLOUD), 1)
        self.assertTrue(CLOUD.startswith("https://") and CLOUD.endswith("/"))

    def test_illustrated_examples(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        illustrations = re.findall(r"!\[[^\]]*\]\((docs/figures/[^)]+\.svg)\)", readme)
        self.assertEqual(len(illustrations), 3)
        for name in illustrations:
            root = ElementTree.parse(ROOT / name).getroot()
            self.assertTrue(root.findtext("{http://www.w3.org/2000/svg}desc"))
        examples = [json.loads(code) for code in re.findall(
            r"```json\n(.*?)\n```", readme, re.DOTALL
        )]
        length, routing = [ex["inputs"]["condenser_coil"]["geometry"]
                           for ex in examples if "inputs" in ex]
        self.assertAlmostEqual(length["tube_length_m"], 1.143 * 1.10)
        self.assertEqual(routing["circuits"], [
            list(range(10, 0, -1)), list(range(11, 21)), list(range(30, 20, -1))
        ])
        self.assertEqual(routing["flow_fractions"], [1 / 3] * 3)

    async def test_stdio_without_credentials(self):
        params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "blaze_mcp.py")],
                                       env={"BLAZE_API_KEY": ""})
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            self.assertEqual({t.name for t in tools}, {
                "health", "catalog", "model_info", "equipment_info", "edit_equipment", "solve_model",
                "solve_refrigeration", "flowsheet", "coil", "seasonal", "lccp",
            })
            self.assertFalse(any("anyOf" in json.dumps(t.inputSchema) for t in tools))
            response = await session.call_tool("health", {})
            self.assertTrue(response.isError)
            self.assertIn("BLAZE_API_KEY", response.content[0].text)

    @patch.dict(os.environ, BLAZE_API_KEY="test-value")
    async def test_request(self):
        def handle(req):
            self.assertEqual(str(req.url), CLOUD + "models/refrigeration/solve")
            self.assertEqual(req.headers["authorization"], "Bearer test-value")
            self.assertEqual(req.method, "POST")
            self.assertEqual(json.loads(req.content)["inputs"], {
                "evaporator_hx": "geometry", "condenser_hx": "geometry", "compressor_speed_rpm": 1100
            })
            return httpx.Response(200, json={"diagnostics": {"converged": True}, "streams": [1]})

        bridge = create_server(transport=httpx.MockTransport(handle))
        response = await bridge.call_tool("solve_refrigeration", {"inputs": {"compressor_speed_rpm": 1100}})
        result = json.loads(response[0].text)
        self.assertTrue(result["diagnostics"]["converged"])
        self.assertNotIn("streams", result)

    @patch.dict(os.environ, BLAZE_API_KEY="test-value")
    async def test_rejected_graph_never_reaches_solver(self):
        seen = []

        def handle(req):
            seen.append(req.url.path)
            return httpx.Response(200, json={"valid": False, "diagnostics": ["missing edge"]})

        bridge = create_server(transport=httpx.MockTransport(handle))
        response = await bridge.call_tool("flowsheet", {"action": "solve", "graph": {"nodes": []}})
        self.assertFalse(json.loads(response[0].text)["valid"])
        self.assertEqual(seen, ["/api/v1/flowsheets/validate"])

    @patch.dict(os.environ, BLAZE_API_KEY="test-value")
    async def test_http_errors(self):
        seen = []

        def handle(req):
            seen.append(str(req.url))
            if len(seen) == 1:
                return httpx.Response(302, headers={"Location": "https://example.invalid/"})
            return httpx.Response(429, headers={"Retry-After": "8"}, text="busy test-value")

        bridge = create_server(transport=httpx.MockTransport(handle))
        with self.assertRaisesRegex(ToolError, "302"):
            await bridge.call_tool("health", {})
        with self.assertRaisesRegex(ToolError, "Retry-After 8") as error:
            await bridge.call_tool("health", {})
        self.assertNotIn("test-value", str(error.exception))
        self.assertEqual(seen, [CLOUD + "health"] * 2)

    async def test_input_guards(self):
        bridge = create_server(transport=httpx.MockTransport(lambda req: self.fail("unexpected request")))
        for name, data, detail in (
            ("solve_model", {"model": "../bad", "inputs": {}}, "catalog"),
            ("solve_refrigeration", {"inputs": {"compressor_map": {}, "compressor_speed_rpm": 1100}}, "inactive"),
            ("solve_refrigeration", {"inputs": {"condenser_ua_W_K": 0}}, "Geometry"),
            ("flowsheet", {"action": "solve"}, "exactly one"),
        ):
            with self.assertRaisesRegex(ToolError, detail):
                await bridge.call_tool(name, data)

    def test_independent_revisions(self):
        template = {"nodes": [{"type": "ref_" + role, "params": {}} for role in ("condenser", "evaporator")]}
        designs = {
            "evaporator": {"coil": {"geometry": {"tube_length_m": 0.45212}}},
            "condenser": {"coil": {"air_mass_flow_kg_s": 1.189653407833199, "geometry": {
                "height_tubes": 30, "depth_rows": 1, "tube_length_m": 1.143}}},
        }
        graphs = cases(template, designs)
        self.assertEqual(list(graphs), ["D02", "D03", "D04", "D05", "D06"])
        for code, graph in graphs.items():
            c = coil(graph, "condenser")
            self.assertAlmostEqual(c["geometry"]["tube_length_m"], 1.2573 if code == "D04" else 1.143)
            self.assertAlmostEqual(coil(graph, "evaporator")["geometry"]["tube_length_m"],
                                   0.497332 if code == "D03" else 0.45212)
            self.assertAlmostEqual(c["air_mass_flow_kg_s"], 1.189653407833199 * (1.2 if code == "D05" else 1))
            self.assertEqual("circuits" in c["geometry"], code == "D06")
        routing = coil(graphs["D06"], "condenser")["geometry"]
        self.assertEqual(routing["circuits"], [
            [10,9,8,7,6,5,4,3,2,1], [11,12,13,14,15,16,17,18,19,20], [30,29,28,27,26,25,24,23,22,21]
        ])
        self.assertEqual(routing["flow_fractions"], [1 / 3] * 3)
        self.assertNotIn("design", template["nodes"][0])
