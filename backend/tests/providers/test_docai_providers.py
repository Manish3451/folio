"""Paid adapters with httpx.MockTransport only: no real request ever leaves the machine.

Also the factory: nothing paid is built unless the server AND the org switched it on.
"""

from __future__ import annotations

import json

import httpx
import pytest

from app.core.config import Settings
from app.ports import BudgetExceeded, CostMeter, ProviderError
from app.providers.factory import make_llm, make_ocr, make_vlm
from app.providers.ocr_rapid import RapidOCRAdapter
from app.providers.openai_compat import FALLBACK_PRICE, OpenAICompatibleLLM, OpenAICompatibleVLM


def _reply(content: str, prompt_tokens: int = 1000, completion_tokens: int = 200) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": "openai/gpt-4o-mini",
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens},
        },
    )


def _llm(handler, meter: CostMeter | None = None, **kw) -> OpenAICompatibleLLM:
    return OpenAICompatibleLLM(
        api_key="test-key",
        model="openai/gpt-4o-mini",
        meter=meter or CostMeter(1.0),
        transport=httpx.MockTransport(handler),
        sleep=lambda s: None,
        **kw,
    )


def test_llm_sends_json_mode_and_charges_from_usage():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        assert request.url == "https://openrouter.ai/api/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-key"
        return _reply('{"ok": true}')

    meter = CostMeter(1.0)
    r = _llm(handler, meter).complete_json("system", "user")
    assert r.text == '{"ok": true}' and r.model == "openai/gpt-4o-mini"
    body = seen[0]
    assert body["response_format"] == {"type": "json_object"} and body["temperature"] == 0
    assert body["messages"][0] == {"role": "system", "content": "system"}
    assert r.cost_usd == pytest.approx((1000 * 0.15 + 200 * 0.60) / 1e6)
    assert meter.spent_usd == pytest.approx(r.cost_usd)


def test_llm_retries_then_gives_up():
    calls = []

    def flaky(request):
        calls.append(1)
        return httpx.Response(503, text="busy") if len(calls) < 3 else _reply("{}")

    assert _llm(flaky).complete_json("s", "u").text == "{}" and len(calls) == 3
    with pytest.raises(ProviderError, match="failed after 3 attempts: HTTP 429"):
        _llm(lambda r: httpx.Response(429, text="slow down")).complete_json("s", "u")
    with pytest.raises(ProviderError, match="HTTP 401"):
        _llm(lambda r: httpx.Response(401, text="bad key")).complete_json("s", "u")


def test_budget_exceeded_sends_nothing():
    calls = []
    with pytest.raises(BudgetExceeded):
        _llm(lambda r: calls.append(1) or _reply("{}"), CostMeter(0.0)).complete_json("s", "u")
    assert calls == []


def test_unknown_model_is_priced_high():
    llm = OpenAICompatibleLLM(
        api_key="k",
        model="some/new-model",
        meter=CostMeter(1.0),
        transport=httpx.MockTransport(lambda r: _reply("{}", 1_000_000, 0)),
    )
    assert llm.complete_json("s", "u").cost_usd == pytest.approx(FALLBACK_PRICE.input)


def test_vlm_sends_page_images_five_per_call():
    bodies: list[dict] = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        images = [c for c in body["messages"][0]["content"] if c["type"] == "image_url"]
        pages = [{"page": i + 1, "lines": [f"line of image {len(bodies)}-{i}"]} for i in range(len(images))]
        return _reply(json.dumps({"pages": pages}))

    vlm = OpenAICompatibleVLM(
        api_key="k", model="openai/gpt-4o-mini", meter=CostMeter(5.0), transport=httpx.MockTransport(handler)
    )
    lines, cost = vlm.read_pages([b"\x89PNG-fake"] * 7)
    assert len(bodies) == 2  # 5 + 2 pages
    first = bodies[0]["messages"][0]["content"]
    assert first[1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert len(lines) == 7 and lines[5] == ["line of image 2-0"]
    assert cost > 0


def test_vlm_unreadable_reply_is_a_provider_error():
    vlm = OpenAICompatibleVLM(
        api_key="k", model="m", meter=CostMeter(5.0), transport=httpx.MockTransport(lambda r: _reply("I see a cat"))
    )
    with pytest.raises(ProviderError, match="no readable JSON"):
        vlm.read_pages([b"png"])


def _settings(**kw) -> Settings:
    base = {"llm_provider": "openrouter", "vlm_provider": "openrouter", "llm_api_key": "k", "llm_max_cost_usd": 1.0}
    return Settings(_env_file=None, **(base | kw))


def test_factory_builds_paid_providers_only_when_server_and_org_allow():
    meter = CostMeter(1.0)
    assert make_llm(_settings(), {"llm_enabled": True}, meter) is not None
    assert make_vlm(_settings(), {"vlm_enabled": True}, meter) is not None
    assert make_llm(_settings(), {}, meter) is None  # the org did not switch it on
    assert make_llm(_settings(llm_api_key=""), {"llm_enabled": True}, meter) is None  # no key
    assert make_llm(_settings(llm_max_cost_usd=0), {"llm_enabled": True}, meter) is None  # no budget
    assert make_vlm(_settings(vlm_provider="off"), {"vlm_enabled": True}, meter) is None
    openai = make_llm(_settings(llm_provider="openai"), {"llm_enabled": True}, meter)
    assert openai.url == "https://api.openai.com/v1/chat/completions" and openai.model == "gpt-4o-mini"


def test_factory_ocr():
    assert isinstance(make_ocr(_settings()), RapidOCRAdapter)
    assert make_ocr(_settings(ocr_engine="off")) is None
