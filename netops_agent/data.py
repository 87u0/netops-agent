"""数据加载：拓扑、场景、Runbook 都在项目根目录的 data/ 下。"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"


@lru_cache(maxsize=None)
def _load(name: str) -> list | dict:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def load_topology() -> dict:
    return _load("topology.json")


def load_scenarios() -> list[dict]:
    return _load("scenarios.json")


def load_runbooks() -> list[dict]:
    return _load("runbooks.json")


def get_scenario(scenario_id: str) -> dict:
    """支持完整 id 或前缀（如 s1）。"""
    scenarios = load_scenarios()
    for scenario in scenarios:
        if scenario["id"] == scenario_id:
            return scenario
    for scenario in scenarios:
        if scenario["id"].startswith(scenario_id):
            return scenario
    raise KeyError(f"未知场景：{scenario_id}")
