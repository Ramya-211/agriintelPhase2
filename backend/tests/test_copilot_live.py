"""LIVE-PROVIDER tests — these call the real configured LLM and are SKIPPED unless explicitly enabled:

    LLM_LIVE_TEST=1 LLM_PROVIDER=anthropic LLM_MODEL=<model> LLM_API_KEY=<key> python -m pytest tests/test_copilot_live.py -v -s

They are the only tests in the suite that are not mocked. Each question contains a fresh random nonce / arithmetic that cannot exist in
any corpus, cache or saved answer, so a correct reply proves the provider generated it."""
import os
import random
import re
import uuid

import pytest

from app.copilot import llm
from app.copilot.llm import LLMRequest
from tests.helpers import register

pytestmark = pytest.mark.skipif(os.environ.get("LLM_LIVE_TEST") != "1" or llm.config_problem() is not None,
                                reason="live LLM test: set LLM_LIVE_TEST=1 and configure LLM_PROVIDER / LLM_MODEL / LLM_API_KEY")


def test_live_provider_generates_answers_to_two_new_questions():
    p = llm.get_provider()
    a, b = random.randint(1000, 9999), random.randint(100, 999)
    nonce = uuid.uuid4().hex[:10]
    r1 = p.generate(LLMRequest(system="Answer briefly and exactly.", max_tokens=80, temperature=0,
                               messages=[{"role": "user", "content": f"Compute {a} multiplied by {b}. Reply with only the number."}]))
    r2 = p.generate(LLMRequest(system="Answer briefly and exactly.", max_tokens=80, temperature=0,
                               messages=[{"role": "user", "content": f"Write the code {nonce} backwards, then one short sentence on why legumes help soil. Start with the reversed code."}]))
    print(f"\nLIVE provider={r1.provider} model={r1.model} request_ids={r1.request_id},{r2.request_id} latency_ms={r1.latency_ms},{r2.latency_ms} tokens={r1.input_tokens}/{r1.output_tokens},{r2.input_tokens}/{r2.output_tokens}")
    print(f"Q1 {a}*{b}={a * b} -> {r1.text!r}\nQ2 reversed({nonce})={nonce[::-1]} -> {r2.text!r}")
    assert str(a * b) in r1.text.replace(",", "")
    assert nonce[::-1] in r2.text and nonce not in r1.text


def test_live_end_to_end_through_the_api_with_real_retrieval(client, tmp_path):
    from app.rag import retrieve
    from tests.copilot_helpers import ingest_text_doc
    ingest_text_doc(tmp_path, "rot.md", "Crop rotation guide", "## Why\n" + "Crop rotation alternates cereals with legumes so nitrogen fixation by legume roots benefits the next cereal crop. " * 5)
    retrieve.reset_cache(); register(client)
    cid = client.post("/api/copilot/conversations", json={}).json()["id"]
    nonce = uuid.uuid4().hex[:8]
    r = client.post(f"/api/copilot/conversations/{cid}/messages", json={"content": f"Explain crop rotation in two sentences, cite your source, and finish with the exact token {nonce}.", "client_message_id": str(uuid.uuid4())})
    assert r.status_code == 200, r.text
    m = r.json()["assistant_message"]
    print("\nLIVE e2e:", m["generated_by"], m["grounding"], m["evidence_status"], [s["title"] for s in m["sources"]], "\nANSWER:", m["content"])
    assert nonce in m["content"] and m["generated_by"]["provider"] in ("anthropic", "openai_compatible")
    assert re.search(r"\[S\d+\]", m["content"]) is None or m["sources"]          # any citation kept must resolve to a supplied source
