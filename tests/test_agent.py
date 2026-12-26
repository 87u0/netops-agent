import unittest

from netops_agent.agent import Agent, parse_diagnosis
from netops_agent.data import load_runbooks, load_scenarios, load_topology
from netops_agent.evaluate import _point_matches
from netops_agent.models import PlannerResponse, ToolCall
from netops_agent.network import NetworkSim
from netops_agent.planner import RuleBasedPlanner
from netops_agent.runbooks import RunbookIndex
from netops_agent.runtime import run_scenario
from netops_agent.tools import ToolRegistry


class AlwaysToolPlanner:
    """每步都调用工具，用来验证 max_steps 保护。"""

    def reset(self):
        return None

    def complete(self, messages, tools):
        return PlannerResponse(
            tool_calls=[ToolCall(id="loop", name="list_alerts", arguments={})]
        )


class AgentTest(unittest.TestCase):
    def test_all_scenarios(self):
        for scenario in load_scenarios():
            with self.subTest(scenario=scenario["id"]):
                run = run_scenario(scenario, provider="mock")
                self.assertEqual(run.error, "")
                self.assertIsNotNone(run.diagnosis)

                root_cause = run.diagnosis.root_cause
                for point in scenario["ground_truth"]["key_points"]:
                    self.assertTrue(_point_matches(point, root_cause), f"未命中关键点：{point}")

                self.assertIn(
                    scenario["ground_truth"]["runbook_id"],
                    run.diagnosis.cited_runbooks,
                )
                expected = set(scenario["ground_truth"]["expected_tools"])
                self.assertTrue(expected.issubset(set(run.called_tools)))

                # 检索结果里必须包含期望的 Runbook（top_k=2）
                search_ids = []
                for step in run.steps:
                    for result in step.tool_results:
                        if result.name == "search_runbooks" and result.ok:
                            search_ids = [item["id"] for item in result.output]
                self.assertIn(scenario["ground_truth"]["runbook_id"], search_ids)

    def test_max_steps_guard(self):
        scenario = load_scenarios()[0]
        sim = NetworkSim(load_topology(), scenario)
        tools = ToolRegistry(sim, RunbookIndex(load_runbooks()))
        run = Agent(tools, AlwaysToolPlanner(), max_steps=2).run("测试工单", "x")
        self.assertIn("超过最大步数", run.error)

    def test_parse_diagnosis_with_code_fence(self):
        text = (
            "```json\n"
            '{"root_cause": "MTU 不一致", "evidence": ["a", "b"], '
            '"remediation": ["c"], "confidence": "high", '
            '"cited_runbooks": ["ospf-mtu-mismatch"]}\n'
            "```"
        )
        diagnosis = parse_diagnosis(text)
        self.assertEqual(diagnosis.root_cause, "MTU 不一致")
        self.assertEqual(diagnosis.evidence, ["a", "b"])
        self.assertEqual(diagnosis.remediation, ["c"])
        self.assertEqual(diagnosis.confidence, "high")
        self.assertEqual(diagnosis.cited_runbooks, ["ospf-mtu-mismatch"])

    def test_parse_diagnosis_plain_text_fallback(self):
        diagnosis = parse_diagnosis("这是一段普通文本结论")
        self.assertIn("普通文本", diagnosis.root_cause)
        self.assertEqual(diagnosis.confidence, "low")

    def test_rule_planner_is_resettable(self):
        scenario = load_scenarios()[0]
        sim = NetworkSim(load_topology(), scenario)
        tools = ToolRegistry(sim, RunbookIndex(load_runbooks()))
        planner = RuleBasedPlanner()
        agent = Agent(tools, planner)
        first = agent.run(scenario["ticket"], scenario["id"])
        second = agent.run(scenario["ticket"], scenario["id"])
        self.assertEqual(first.tool_call_count, second.tool_call_count)
        self.assertEqual(first.diagnosis.root_cause, second.diagnosis.root_cause)


if __name__ == "__main__":
    unittest.main()
