import unittest

from netops_agent.data import load_runbooks, load_topology
from netops_agent.models import ToolCall
from netops_agent.network import NetworkSim
from netops_agent.runbooks import RunbookIndex
from netops_agent.tools import ToolRegistry


def make_registry():
    scenario = {
        "id": "t",
        "title": "t",
        "ticket": "",
        "alerts": [
            {
                "alert_id": "A-1",
                "severity": "warning",
                "device": "SW-ACC-01",
                "message": "test alert",
                "timestamp": "2026-12-24 00:00:00",
            }
        ],
        "faults": {},
    }
    sim = NetworkSim(load_topology(), scenario)
    return ToolRegistry(sim, RunbookIndex(load_runbooks()))


class ToolRegistryTest(unittest.TestCase):
    def setUp(self):
        self.registry = make_registry()

    def test_tool_names(self):
        self.assertEqual(
            set(self.registry.tool_names()),
            {
                "list_alerts",
                "list_devices",
                "get_device_status",
                "get_interface_counters",
                "get_config",
                "run_ping",
                "test_tcp_connect",
                "search_runbooks",
            },
        )

    def test_openai_tool_schema(self):
        tools = self.registry.openai_tools()
        self.assertEqual(len(tools), 8)
        for tool in tools:
            self.assertEqual(tool["type"], "function")
            self.assertIn("name", tool["function"])
            self.assertIn("parameters", tool["function"])

    def test_execute_list_alerts(self):
        result = self.registry.execute(ToolCall("1", "list_alerts", {}))
        self.assertTrue(result.ok)
        self.assertEqual(len(result.output), 1)

    def test_execute_list_devices(self):
        result = self.registry.execute(ToolCall("1", "list_devices", {}))
        self.assertTrue(result.ok)
        names = [item["name"] for item in result.output]
        self.assertEqual(len(names), 10)
        self.assertIn("SW-CORE-01", names)

    def test_unknown_tool(self):
        result = self.registry.execute(ToolCall("1", "drop_database", {}))
        self.assertFalse(result.ok)
        self.assertIn("unknown tool", result.error)

    def test_unknown_device(self):
        result = self.registry.execute(ToolCall("1", "get_device_status", {"device": "NO-SUCH"}))
        self.assertFalse(result.ok)

    def test_missing_argument(self):
        result = self.registry.execute(ToolCall("1", "run_ping", {"src": "PC-USER-01"}))
        self.assertFalse(result.ok)

    def test_ping_and_tcp_tools(self):
        ping = self.registry.execute(
            ToolCall("1", "run_ping", {"src": "PC-USER-01", "dst": "SRV-APP-01"})
        )
        self.assertTrue(ping.ok)
        self.assertTrue(ping.output["success"])
        tcp = self.registry.execute(
            ToolCall("2", "test_tcp_connect", {"src": "PC-USER-01", "dst": "SRV-APP-01", "port": 443})
        )
        self.assertTrue(tcp.ok)
        self.assertTrue(tcp.output["connected"])

    def test_search_runbooks_tool(self):
        result = self.registry.execute(
            ToolCall("1", "search_runbooks", {"query": "ACL deny 443", "top_k": 2})
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.output[0]["id"], "acl-deny-https")


if __name__ == "__main__":
    unittest.main()
