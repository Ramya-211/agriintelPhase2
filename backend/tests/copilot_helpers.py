"""MOCKED provider for deterministic tests. FakeLLM is NOT a canned-answer table: it builds its reply from the request it receives
(question text, evidence ids), so different questions produce different replies and the tests can prove each question reached the 'provider'."""
import hashlib
import re
import uuid

from app.copilot.llm import LLMResponse
from app.rag import ingest

NOW_MD = """---
title: {title}
publisher: Test Publisher
source_kind: authored
licence: Test licence
topic: {topic}
---
# {title}
{body}
"""


class FakeLLM:
    name, model = "fake", "fake-model-1"

    def __init__(self, script=None):
        self.requests, self.script = [], script

    def generate(self, req):
        self.requests.append(req)
        turn = req.messages[-1]["content"]
        q = re.search(r"<question>\n(.*?)\n</question>", turn, re.S).group(1)
        ids = re.findall(r'<source id="(S\d+)"', turn)
        if self.script:
            text = self.script(req, q, ids)
        else:
            digest = hashlib.sha1(q.encode()).hexdigest()[:6]
            text = f"[fake:{digest}] You asked: {q[:60]}. " + (f"Based on the supplied evidence {' '.join(f'[{i}]' for i in ids[:2])}." if ids else "No evidence was supplied.")
        return LLMResponse(text=text, provider=self.name, model=self.model, input_tokens=len(turn) // 4, output_tokens=len(text) // 4, latency_ms=3)

    @property
    def last_turn(self):
        return self.requests[-1].messages[-1]["content"]


def mid():
    return str(uuid.uuid4())


def write_doc(folder, name, title, body, topic="agronomy"):
    (folder / name).write_text(NOW_MD.format(title=title, body=body, topic=topic), encoding="utf-8")


def ingest_text_doc(tmp_path, name, title, body, topic="agronomy"):
    write_doc(tmp_path, name, title, body, topic)
    return ingest.ingest_file(tmp_path / name, tmp_path)
