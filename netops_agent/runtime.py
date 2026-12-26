"""组装 Agent：模拟器 + 工具 + 规划器。"""
from __future__ import annotations

from .agent import Agent
from .config import LLMConfig
from .data import get_scenario, load_runbooks, load_topology
from .network import NetworkSim
from .planner import OpenAICompatiblePlanner, RuleBasedPlanner
from .runbooks import RunbookIndex
from .tools import ToolRegistry


def build_agent(
    scenario: dict,
    provider: str = "mock",
    llm_config: LLMConfig | None = None,
    max_steps: int = 12,
) -> Agent:
    sim = NetworkSim(load_topology(), scenario)
    tools = ToolRegistry(sim, RunbookIndex(load_runbooks()))
    if provider == "mock":
        planner = RuleBasedPlanner()
    elif provider == "llm":
        planner = OpenAICompatiblePlanner(llm_config or LLMConfig.from_env())
    else:
        raise ValueError(f"不支持的 provider：{provider}（可选 mock / llm）")
    return Agent(tools, planner, max_steps=max_steps)


def run_scenario(
    scenario: dict,
    provider: str = "mock",
    llm_config: LLMConfig | None = None,
    max_steps: int = 12,
):
    return build_agent(scenario, provider, llm_config, max_steps).run(
        scenario["ticket"], scenario["id"]
    )


def run_by_id(scenario_id: str, provider: str = "mock", max_steps: int = 12):
    return run_scenario(get_scenario(scenario_id), provider=provider, max_steps=max_steps)
