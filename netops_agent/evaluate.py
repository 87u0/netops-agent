"""评测脚本：对内置场景跑回归，输出根因命中、Runbook 引用、工具召回等指标。

注意：
- provider=mock 时，数字来自规则规划器，只用于验证工具链/状态机/评测脚本，不代表模型能力；
- provider=llm 时，才是真实模型效果，需要配置 .env 中的 API Key。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .data import load_scenarios
from .runtime import run_scenario


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _point_matches(point, text: str) -> bool:
    """key_point 可以是字符串，也可以是同义词列表（任一命中即可）。"""
    options = point if isinstance(point, list) else [point]
    lowered = text.lower()
    return any(str(option).lower() in lowered for option in options)


def evaluate(provider: str = "mock", max_steps: int = 12) -> dict:
    rows: list[dict] = []
    for scenario in load_scenarios():
        run = run_scenario(scenario, provider=provider, max_steps=max_steps)
        ground_truth = scenario["ground_truth"]
        called = run.called_tools
        expected = ground_truth["expected_tools"]
        recall = len(set(called) & set(expected)) / max(len(set(expected)), 1)

        root_cause = run.diagnosis.root_cause if run.diagnosis else ""
        key_points = ground_truth["key_points"]
        key_hits = [point for point in key_points if _point_matches(point, root_cause)]
        root_ok = bool(run.diagnosis) and len(key_hits) == len(key_points)
        runbook_ok = bool(run.diagnosis) and ground_truth["runbook_id"] in run.diagnosis.cited_runbooks

        rows.append(
            {
                "id": scenario["id"],
                "title": scenario["title"],
                "root_cause_match": root_ok,
                "key_points": f"{len(key_hits)}/{len(key_points)}",
                "runbook_match": runbook_ok,
                "tool_recall": round(recall, 3),
                "tools_called": len(called),
                "tools_expected": len(expected),
                "elapsed_ms": round(run.elapsed_ms, 2),
                "error": run.error,
                "diagnosis": run.diagnosis.to_dict() if run.diagnosis else None,
            }
        )

    summary = {
        "provider": provider,
        "scenarios": len(rows),
        "root_cause_accuracy": round(_mean([1.0 if r["root_cause_match"] else 0.0 for r in rows]), 3),
        "runbook_accuracy": round(_mean([1.0 if r["runbook_match"] else 0.0 for r in rows]), 3),
        "avg_tool_recall": round(_mean([r["tool_recall"] for r in rows]), 3),
        "avg_tools_called": round(_mean([r["tools_called"] for r in rows]), 2),
        "avg_elapsed_ms": round(_mean([r["elapsed_ms"] for r in rows]), 2),
        "errors": sum(1 for r in rows if r["error"]),
    }
    return {"summary": summary, "results": rows}


def render_markdown(report: dict) -> str:
    summary = report["summary"]
    provider = summary["provider"]
    lines = [
        "# NetOps Copilot 评测报告",
        "",
        f"- 规划器：`{provider}`",
        f"- 场景数：{summary['scenarios']}",
        f"- 根因命中率：{summary['root_cause_accuracy']:.1%}",
        f"- Runbook 引用正确率：{summary['runbook_accuracy']:.1%}",
        f"- 平均工具召回率：{summary['avg_tool_recall']:.1%}",
        f"- 平均工具调用次数：{summary['avg_tools_called']}",
        f"- 平均耗时：{summary['avg_elapsed_ms']} ms",
        f"- 错误数：{summary['errors']}",
        "",
    ]
    if provider == "mock":
        lines += [
            "> 说明：`mock` 使用规则规划器回放预设诊断路径，仅用于离线回归测试，",
            "> 验证工具链、状态机与评测脚本是否正常，**不代表大模型能力**。",
            "> 真实模型效果请配置 `.env` 后运行 `python -m netops_agent.evaluate --provider llm`。",
            "",
        ]
    else:
        lines += [
            "> 说明：`llm` 通过 OpenAI 兼容接口调用真实模型，指标反映端到端诊断效果；",
            "> 不同模型/提示词/温度会显著影响结果，建议多次运行取平均。",
            "",
        ]

    lines += [
        "| 场景 | 根因命中 | 关键点 | Runbook 引用 | 工具召回 | 工具调用 | 耗时(ms) | 错误 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in report["results"]:
        lines.append(
            "| {id} | {root} | {points} | {runbook} | {recall:.1%} | {calls} | {elapsed} | {error} |".format(
                id=row["id"],
                root="通过" if row["root_cause_match"] else "未通过",
                points=row["key_points"],
                runbook="通过" if row["runbook_match"] else "未通过",
                recall=row["tool_recall"],
                calls=row["tools_called"],
                elapsed=row["elapsed_ms"],
                error=row["error"] or "-",
            )
        )
    lines += ["", "## 各场景诊断", ""]
    for row in report["results"]:
        diagnosis = row.get("diagnosis") or {}
        root_cause = diagnosis.get("root_cause") or row.get("error") or "（无诊断）"
        lines.append(f"- **{row['id']}**：{root_cause}")
    lines.append("")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="运行 NetOps Copilot 评测")
    parser.add_argument("--provider", choices=["mock", "llm"], default="mock")
    parser.add_argument("--max-steps", type=int, default=12)
    parser.add_argument("--out", default="", help="Markdown 报告输出路径，默认 reports/eval_<provider>.md")
    parser.add_argument("--json", action="store_true", help="把完整报告 JSON 打印到标准输出")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = evaluate(provider=args.provider, max_steps=args.max_steps)
    markdown = render_markdown(report)

    out = Path(args.out) if args.out else Path("reports") / f"eval_{args.provider}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(markdown, encoding="utf-8")

    print(markdown)
    print(f"报告已写入：{out.resolve()}")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["summary"]["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
