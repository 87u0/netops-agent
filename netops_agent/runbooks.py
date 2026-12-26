"""Runbook 检索：中英文混合的轻量字符 n-gram 检索，零第三方依赖。"""
from __future__ import annotations

import re
from typing import Any


def _terms(text: str) -> set[str]:
    """英文按单词、中文按二元字符组切分，够用于小规模 Runbook 检索。"""
    text = text.lower()
    words = set(re.findall(r"[a-z0-9]+", text))
    cjk = re.sub(r"[^\u4e00-\u9fff]", "", text)
    bigrams = {cjk[i : i + 2] for i in range(len(cjk) - 1)}
    return words | bigrams


class RunbookIndex:
    def __init__(self, runbooks: list[dict[str, Any]]):
        self.runbooks = runbooks
        self._doc_terms = {
            r["id"]: _terms(
                " ".join([r.get("title", ""), " ".join(r.get("keywords", [])), r.get("content", "")])
            )
            for r in runbooks
        }

    def search(self, query: str, top_k: int = 2) -> list[dict[str, Any]]:
        """返回按相关度排序的 Runbook 片段。"""
        q = _terms(query)
        q_lower = query.lower()
        scored: list[tuple[float, dict]] = []
        for runbook in self.runbooks:
            doc = self._doc_terms[runbook["id"]]
            coverage = len(q & doc) / max(len(q), 1)
            keyword_hits = sum(1 for k in runbook.get("keywords", []) if k.lower() in q_lower)
            score = coverage * 0.6 + min(keyword_hits, 3) * 0.15
            if score > 0:
                scored.append((score, runbook))
        scored.sort(key=lambda item: (-item[0], item[1]["id"]))

        results: list[dict[str, Any]] = []
        for score, runbook in scored[: max(int(top_k), 1)]:
            content = runbook.get("content", "").replace("\n", " ")
            results.append(
                {
                    "id": runbook["id"],
                    "title": runbook["title"],
                    "score": round(score, 4),
                    "snippet": content[:160] + ("…" if len(content) > 160 else ""),
                }
            )
        return results
