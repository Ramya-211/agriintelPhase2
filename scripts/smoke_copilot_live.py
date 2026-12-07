"""Live smoke test for the Copilot LLM integration (run on a machine with a configured provider; NOT run in CI).

    cd backend && LLM_PROVIDER=anthropic LLM_MODEL=<model> LLM_API_KEY=<key> python ../scripts/smoke_copilot_live.py

Sends two brand-new questions through app.copilot.llm (the exact module the Copilot uses) and prints the evidence. Read-only: no database writes.
Exit code 0 only if the provider's replies prove generation (random arithmetic + a random nonce that exist nowhere else)."""
import json
import random
import sys
import uuid

sys.path.insert(0, ".")
from app.copilot import llm  # noqa: E402
from app.copilot.llm import LLMError, LLMRequest  # noqa: E402


def main() -> int:
    st = llm.status()
    print("config:", json.dumps(st))
    if not st["configured"]:
        print("NOT RUN: provider is not configured (", st["reason"], ")"); return 2
    a, b, nonce = random.randint(1000, 9999), random.randint(100, 999), uuid.uuid4().hex[:10]
    qs = [(f"Compute {a} multiplied by {b}. Reply with only the number.", lambda t: str(a * b) in t.replace(",", "")),
          (f"Write the code {nonce} backwards, then one short sentence on why legumes help soil. Start with the reversed code.", lambda t: nonce[::-1] in t)]
    ok = True
    try:
        p = llm.get_provider()
        for q, check in qs:
            r = p.generate(LLMRequest(system="Answer briefly and exactly.", messages=[{"role": "user", "content": q}], max_tokens=120, temperature=0))
            passed = check(r.text); ok &= passed
            print(json.dumps({"question": q, "answer": r.text, "provider": r.provider, "model": r.model, "request_id": r.request_id, "latency_ms": r.latency_ms,
                              "input_tokens": r.input_tokens, "output_tokens": r.output_tokens, "verified_generated": passed}, indent=2))
    except LLMError as e:
        print("PROVIDER ERROR:", e.code, "-", e.message, "| reason:", e.reason); return 1
    print("RESULT:", "PASS - the provider generated both answers" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
