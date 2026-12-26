import json
import unittest
from unittest.mock import patch

from netops_agent.config import LLMConfig
from netops_agent.planner import OpenAICompatiblePlanner


class FakeResponse:
    def __init__(self, payload):
        self._data = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class OpenAIPlannerTest(unittest.TestCase):
    def test_parses_tool_call_and_builds_request(self):
        planner = OpenAICompatiblePlanner(
            LLMConfig(api_key="test-key", base_url="https://example.com", model="test-model")
        )
        payload = {
            "choices": [
                {
                    "message": {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "get_device_status",
                                    "arguments": '{"device": "SW-ACC-01"}',
                                },
                            }
                        ],
                    }
                }
            ]
        }
        captured = {}

        def fake_urlopen(request, timeout=None):
            captured["url"] = request.full_url
            captured["body"] = json.loads(request.data.decode("utf-8"))
            return FakeResponse(payload)

        tools = [
            {"type": "function", "function": {"name": "get_device_status", "parameters": {}}}
        ]
        with patch("netops_agent.planner.urllib.request.urlopen", fake_urlopen):
            response = planner.complete([{"role": "user", "content": "x"}], tools)

        self.assertEqual(len(response.tool_calls), 1)
        self.assertEqual(response.tool_calls[0].name, "get_device_status")
        self.assertEqual(response.tool_calls[0].arguments, {"device": "SW-ACC-01"})
        self.assertEqual(captured["url"], "https://example.com/chat/completions")
        self.assertEqual(captured["body"]["tools"][0]["function"]["name"], "get_device_status")
        self.assertEqual(captured["body"]["tool_choice"], "auto")
        self.assertEqual(captured["body"]["temperature"], 0.0)

    def test_missing_key_raises(self):
        planner = OpenAICompatiblePlanner(LLMConfig(api_key=""))
        with self.assertRaises(RuntimeError):
            planner.complete([], [])


if __name__ == "__main__":
    unittest.main()
