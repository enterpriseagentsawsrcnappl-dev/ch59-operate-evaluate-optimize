"""Model adapter for the operations assistant. The model writes the report summary and chooses the next
tool. Proposals and their evidence come from code, so a model can reword them but cannot invent them.
OfflineModel is deterministic (tests and the local demo). BedrockModel is the optional adapter.
"""

from __future__ import annotations

import json
from typing import Any, Protocol

from app.config import Settings

STEPS = ("collect_month", "build_report", "propose_changes")


class ChatModel(Protocol):
    name: str

    def next_step(self, state: dict[str, Any]) -> dict[str, Any]: ...

    def summarise(self, report: dict[str, Any]) -> str: ...


class OfflineModel:
    name = "offline-ops-v1"

    def next_step(self, state: dict[str, Any]) -> dict[str, Any]:
        for step in STEPS:
            if step not in state["done"]:
                return {"tool": step}
        return {"final": "Report and proposals are ready for review.", "stop": True}

    def summarise(self, report: dict[str, Any]) -> str:
        return (f"{report['month']}: quality {report['quality_pass_rate']}%, cost {report['cost_usd']} USD, "
                f"{report['incidents']['count']} incident(s), {report['incidents']['high']} high severity.")


class BedrockModel:  # pragma: no cover (needs AWS credentials; not used in tests)
    name = "bedrock"

    def __init__(self, settings: Settings) -> None:
        import boto3

        self._client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        self._model_id = settings.bedrock_model_id

    def _ask(self, prompt: str) -> str:
        resp = self._client.converse(modelId=self._model_id,
                                     messages=[{"role": "user", "content": [{"text": prompt}]}],
                                     inferenceConfig={"maxTokens": 200, "temperature": 0})
        return resp["output"]["message"]["content"][0]["text"].strip()

    def next_step(self, state: dict[str, Any]) -> dict[str, Any]:
        return json.loads(self._ask("Reply JSON only: {\"tool\": one of " + ", ".join(STEPS) +
                                    "} or {\"final\": text, \"stop\": true}. State: " + json.dumps(state, default=str)))

    def summarise(self, report: dict[str, Any]) -> str:
        return self._ask("Summarise this monthly operations report in two sentences. Do not add figures. "
                         + json.dumps(report, default=str))


def build_model(settings: Settings) -> ChatModel:
    if settings.model_provider == "bedrock":
        return BedrockModel(settings)
    return OfflineModel()
