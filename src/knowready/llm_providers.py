"""LLM provider abstraction.

* `AnthropicProvider` - real Claude API, key read from the ANTHROPIC_API_KEY
  environment variable (or .env). Never hard-coded.
* `MockProvider` - no network, no key. Produces deterministic, heuristic
  observations in the same JSON format, so the whole pipeline can be
  demonstrated and tested without credentials. Its output is labelled as mock.

Select with KNOWREADY_LLM_PROVIDER = auto (default) | mock | anthropic.
`auto` uses Anthropic when a key is present, otherwise mock.
"""

from __future__ import annotations

import json
import os
import re
from abc import ABC, abstractmethod
from typing import Any


class LLMError(RuntimeError):
    """Any failure talking to an LLM provider (network, auth, rate limit, timeout)."""


class LLMConfigError(LLMError):
    """Provider requested but not configured (e.g. missing API key or SDK)."""


class LLMProvider(ABC):
    name: str = "base"
    model: str = "n/a"

    @abstractmethod
    def complete(self, system: str, user: str, payload: dict[str, Any] | None = None) -> str:
        """Return the raw text response. `payload` is the structured submission (used by mock)."""


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, api_key: str | None = None, model: str | None = None,
                 timeout: float = 60.0, max_tokens: int = 2000):
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
        if not self.api_key:
            raise LLMConfigError("ANTHROPIC_API_KEY is not set (add it to .env; see .env.example).")
        self.model = model or os.getenv("KNOWREADY_LLM_MODEL", "claude-sonnet-5-5")
        self.timeout = timeout
        self.max_tokens = max_tokens
        try:
            import anthropic  # imported lazily so mock mode needs no SDK
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise LLMConfigError("The 'anthropic' package is not installed: pip install anthropic") from exc
        self._client = anthropic.Anthropic(api_key=self.api_key, timeout=timeout, max_retries=2)

    def complete(self, system: str, user: str, payload: dict[str, Any] | None = None) -> str:
        try:
            resp = self._client.messages.create(
                model=self.model, max_tokens=self.max_tokens, temperature=0,
                system=system, messages=[{"role": "user", "content": user}],
            )
        except Exception as exc:  # network, auth, rate-limit, server errors
            raise LLMError(f"{type(exc).__name__}: {exc}") from exc
        return "".join(getattr(block, "text", "") for block in resp.content)


# --------------------------------------------------------------------------- #
# Mock provider: transparent heuristics, clearly labelled as not an LLM.
# --------------------------------------------------------------------------- #
_VAGUE = ["everything", "various", "general", "improve efficiency", "make things better", "not sure",
          "stuff", "things", "etc"]
_UNCERTAIN = ["i think", "not sure", "somewhere", "probably", "maybe", "don't know", "dont know", "some of"]
_AI_TOOLS = ["chatgpt", "copilot", "gemini", "claude", "ai", "gpt", "llm", "bard"]


def _words(text: str | None) -> int:
    return len(re.findall(r"[A-Za-z0-9']+", text or ""))


def _has(text: str | None, phrases: list[str]) -> list[str]:
    t = f" {(text or '').casefold()} "
    return [p for p in phrases if re.search(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])", t)]


class MockProvider(LLMProvider):
    """Offline stand-in for an LLM, returning the same JSON schema."""

    name = "mock"
    model = "mock-heuristics-v1"

    def complete(self, system: str, user: str, payload: dict[str, Any] | None = None) -> str:
        a = payload or {}
        findings: list[dict] = []

        def add(category, severity, evidence, explanation, question, human=True):
            findings.append({"category": category, "severity": severity, "evidence": evidence,
                             "explanation": explanation, "follow_up_question": question,
                             "requires_human_review": human})

        process = a.get("process_to_improve") or ""
        if process and (_words(process) < 8 or (_has(process, _VAGUE) and _words(process) < 16)):
            add("vague_process_description", "high" if _words(process) < 8 else "medium", process,
                "The description does not name a specific process, the people involved or the problem it causes.",
                "Which single process would you like to improve first, who carries it out, and what goes wrong today?")

        documented, location = a.get("processes_documented"), a.get("documentation_location") or ""
        if documented in ("Yes, fully", "Partly"):
            if not location:
                add("missing_or_insufficient_documentation", "medium", f"Processes documented: {documented}",
                    "The organisation says processes are documented but does not say where.",
                    "Where is your process documentation kept, and who maintains it?")
            elif _has(location, _UNCERTAIN):
                add("missing_or_insufficient_documentation", "medium", location,
                    f"The organisation says processes are documented ({documented}) but is unsure where the "
                    "documentation is kept, so it is unclear whether it is usable.",
                    "Could you share an example of a documented process and say how up to date it is?")
        if documented == "No" and location and location.casefold() not in ("none", "n/a", "na", "-"):
            add("contradictory_answers", "high", f"Processes documented: No / Location: {location}",
                "The response says processes are not documented but names where documentation is stored.",
                "Are some processes documented in that location? Which ones?")

        rating, governance = a.get("data_quality"), a.get("data_governance_policy")
        if rating == 5 and governance in ("No", "Not sure"):
            add("contradictory_answers", "medium", f"Data quality: 5/5 / Data governance policy: {governance}",
                "Top data-quality rating without a documented governance policy is unusual and should be confirmed.",
                "What makes you rate your data quality as excellent, and how is it maintained without a policy?")
        if isinstance(rating, int) and rating <= 2:
            add("weak_data_quality_explanation", "low", f"Data quality: {rating}/5",
                "Data quality is rated low, but the questionnaire does not ask why, so the underlying "
                "problems are unknown.",
                "What are the main data quality problems (e.g. duplicates, missing fields, inconsistent formats)?")

        ai_tools = a.get("ai_tools") or ""
        says_none = bool(re.match(r"^\s*(no|none|nothing|not (yet|currently|using|at the moment))\b",
                                  ai_tools, flags=re.IGNORECASE))
        tools = [] if says_none else _has(ai_tools, _AI_TOOLS)
        if tools and governance in ("No", "Not sure"):
            add("unclear_ai_usage_or_governance", "high" if governance == "No" else "medium", ai_tools,
                f"The organisation reports using AI tools ({', '.join(tools)}) and "
                + ("reports no documented data governance policy" if governance == "No"
                   else "is unsure whether it has a data governance policy")
                + ", so it is unclear what data is entered into these tools and under what rules.",
                "Which tasks are AI tools used for, what data is entered into them, and is there any guidance for staff?")
        elif not says_none and _has(ai_tools, ["informally", "some staff", "lots of things", "various"]):
            add("unclear_ai_usage_or_governance", "medium", ai_tools,
                "AI use is described in general terms only.",
                "Which AI tools are used, by whom and for which tasks?")

        if a.get("knowledge_management_system") == "Not sure":
            add("needs_clarification", "low", "Knowledge management system: Not sure",
                "The respondent is unsure whether a central knowledge management system exists.",
                "Where do staff usually look for procedures or past work when they need it?")

        summary = (f"Mock review (heuristic, no LLM): {len(findings)} observation(s)."
                   if findings else "Mock review (heuristic, no LLM): no issues detected.")
        return json.dumps({"summary": summary, "findings": findings})


def get_provider(name: str | None = None) -> LLMProvider:
    """Return the configured provider. `auto` -> Anthropic if a key exists, else mock."""
    choice = (name or os.getenv("KNOWREADY_LLM_PROVIDER", "auto")).strip().lower()
    if choice == "mock":
        return MockProvider()
    if choice == "anthropic":
        return AnthropicProvider()
    if choice == "auto":
        if os.getenv("ANTHROPIC_API_KEY"):
            try:
                return AnthropicProvider()
            except LLMConfigError:
                return MockProvider()
        return MockProvider()
    raise LLMConfigError(f"Unknown LLM provider '{choice}'. Use auto, mock or anthropic.")
