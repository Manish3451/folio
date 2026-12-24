"""Paid models behind the LLMPort and VLMPort: any OpenAI-compatible /chat/completions API
(OpenRouter by default, so one key reaches many models). Plain httpx, no SDK, so every request
body is visible in this file.

    complete_json(system, user)                       read_pages([png, png, ...])
        │ meter.ensure(estimate)  refuse BEFORE spending if the cap would be crossed
        │ POST /chat/completions  {"response_format": {"type": "json_object"}, ...}
        │   429 / 5xx / network error → wait 0.5 s, 1 s, 2 s and retry; then ProviderError
        │ cost = prompt tokens × input price + completion tokens × output price
        │ meter.add(cost)
        ▼
    LLMResponse(text, cost_usd, model)               lines per page, cost (≤ 5 pages per call)

Nothing here runs unless app/providers/factory.py builds it (key set, cap > 0, org switched it on).
Tests use httpx.MockTransport: no real call is ever made from the test suite.
"""

from __future__ import annotations

import base64
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from app.docai.jsonreply import parse_json
from app.ports import CostMeter, LLMResponse, ProviderError

RETRYABLE = {408, 409, 425, 429, 500, 502, 503, 504, 529}
VLM_PAGES_PER_CALL = 5
CHARS_PER_TOKEN = 4  # rough size of a token in English text, for the estimate before a call
IMAGE_TOKENS_ESTIMATE = 40_000  # high guess per page image (small models can bill an image as tens of thousands)


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens."""

    input: float
    output: float


# List prices when this was written; check the provider's page before a paid run. An unknown
# model is charged at FALLBACK_PRICE, a deliberately high price, so the cap errs on the safe side.
PRICES: dict[str, Price] = {
    "openai/gpt-4o-mini": Price(0.15, 0.60),
    "gpt-4o-mini": Price(0.15, 0.60),
    "openai/gpt-4o": Price(2.50, 10.00),
    "gpt-4o": Price(2.50, 10.00),
}
FALLBACK_PRICE = Price(5.00, 15.00)


def price_of(model: str) -> Price:
    return PRICES.get(model, FALLBACK_PRICE)


class _Client:
    """The shared part: one HTTP client, retries, cost from usage, the meter around every call."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        meter: CostMeter,
        base_url: str = "https://openrouter.ai/api/v1",
        transport: httpx.BaseTransport | None = None,
        retries: int = 2,
        sleep: Callable[[float], None] = time.sleep,
        timeout: float = 60.0,
    ) -> None:
        self.model, self.meter, self.retries, self.sleep = model, meter, retries, sleep
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.http = httpx.Client(
            timeout=timeout,
            transport=transport,
            headers={"Authorization": f"Bearer {api_key}", "X-Title": "folio"},
        )

    def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        last = "unknown error"
        for attempt in range(self.retries + 1):
            try:
                r = self.http.post(self.url, json=body)
                if r.status_code in RETRYABLE:
                    last = f"HTTP {r.status_code}: {r.text[:200]}"
                elif r.status_code >= 400:
                    raise ProviderError(f"HTTP {r.status_code}: {r.text[:300]}")
                else:
                    data = r.json()
                    if isinstance(data, dict) and "error" in data:  # some providers send 200 + error
                        last = str(data["error"])[:300]
                    else:
                        return data
            except httpx.TransportError as e:
                last = f"{type(e).__name__}: {e}"
            if attempt < self.retries:
                self.sleep(0.5 * 2**attempt)
        raise ProviderError(f"{self.model} failed after {self.retries + 1} attempts: {last}")

    def chat(self, messages: list[dict[str, Any]], *, max_tokens: int, estimate_input_tokens: int) -> LLMResponse:
        price = price_of(self.model)
        estimate = (estimate_input_tokens * price.input + max_tokens * price.output) / 1_000_000
        self.meter.ensure(estimate)  # raises BudgetExceeded: nothing is sent
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }
        data = self._post(body)
        try:
            text = data["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError) as e:
            raise ProviderError(f"unexpected reply from {self.model}: {str(data)[:200]}") from e
        usage = data.get("usage") or {}
        tokens_in, tokens_out = int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)
        cost = round((tokens_in * price.input + tokens_out * price.output) / 1_000_000, 6)
        if not usage:
            cost = round(estimate, 6)  # no usage reported: charge the estimate rather than nothing
        self.meter.add(cost)
        return LLMResponse(text=text, cost_usd=cost, model=str(data.get("model") or self.model))


class OpenAICompatibleLLM(_Client):
    name = "openai-compatible-llm"

    def complete_json(self, system: str, user: str, *, schema: dict[str, Any] | None = None) -> LLMResponse:
        if schema is not None:
            system += f"\n\nThe JSON must match this JSON Schema:\n{schema}"
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        return self.chat(messages, max_tokens=1200, estimate_input_tokens=(len(system) + len(user)) // CHARS_PER_TOKEN)


VLM_PROMPT = """Transcribe these document page images exactly, as a careful clerk would.
- One entry per printed or handwritten line, top to bottom, left to right. Keep a label and its value
  on the same line ("Invoice No:  A123"), with two spaces between columns.
- Copy text character for character. Do not fix spelling, do not add anything.
- A signature with no readable name is "[signature]".
Pages in this message, in order: {pages}
Reply with JSON only: {{"pages": [{{"page": <number>, "lines": ["<line>", ...]}}]}}"""


class OpenAICompatibleVLM(_Client):
    name = "openai-compatible-vlm"

    def read_pages(self, pngs: list[bytes]) -> tuple[list[list[str]], float]:
        out: list[list[str]] = [[] for _ in pngs]
        cost = 0.0
        for start in range(0, len(pngs), VLM_PAGES_PER_CALL):
            batch = list(range(start, min(start + VLM_PAGES_PER_CALL, len(pngs))))
            content: list[dict[str, Any]] = [
                {"type": "text", "text": VLM_PROMPT.format(pages=", ".join(str(i + 1) for i in batch))}
            ]
            content += [
                {"type": "image_url",
                 "image_url": {"url": "data:image/png;base64," + base64.b64encode(pngs[i]).decode()}}
                for i in batch
            ]  # fmt: skip
            reply = self.chat(
                [{"role": "user", "content": content}],
                max_tokens=1500 * len(batch),
                estimate_input_tokens=IMAGE_TOKENS_ESTIMATE * len(batch),
            )
            cost += reply.cost_usd
            try:
                pages = parse_json(reply.text).get("pages") or []
            except ValueError as e:
                raise ProviderError(f"{self.model} sent no readable JSON: {e}") from e
            for j, item in enumerate(pages):
                if not isinstance(item, dict):
                    continue
                n = item.get("page")
                index = n - 1 if isinstance(n, int) and n - 1 in batch else (batch[j] if j < len(batch) else None)
                if index is not None:
                    out[index] = [str(t).strip() for t in item.get("lines") or [] if str(t).strip()]
        return out, round(cost, 6)
