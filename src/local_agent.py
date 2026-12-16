"""Constrained JSON calls to the shared local model."""

import json
import time
from urllib.request import Request, urlopen


ALIAS = "qwen3-4b-instruct-2507-q4_K_M"
SYSTEM = "你修订中文运营报告。只依据输入。返回满足结构的紧凑单行 JSON。"
CALLS = 2
TOKENS = 12000
GENERATION = 640
TIMEOUT = 180
TOOL_LIMIT = 8
STRING = {"type": "string"}


def array(items):
    return {"type": "array", "items": items}


def record(**fields):
    return {"type": "object", "properties": fields, "required": list(fields),
            "additionalProperties": False}


def enum(*choices):
    return {"type": "string", "enum": list(choices)}


def compact(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


class LocalAgent:
    def __init__(self, port):
        self.url = f"http://127.0.0.1:{port}"
        self.calls = []

    def request(self, path, data, timeout):
        req = Request(self.url + path, data=compact(data).encode("utf-8"),
                      headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=timeout) as response:
            return json.load(response)

    def ask(self, stage, prompt, data, schema):
        if len(self.calls) >= CALLS:
            raise ValueError("Model call limit")
        content = prompt + "\n" + compact(data)
        rendered = f"<|im_start|>system\n{SYSTEM}<|im_end|>\n<|im_start|>user\n{content}<|im_end|>\n<|im_start|>assistant\n"
        started = time.perf_counter()
        note = {"stage": stage, "input": data}
        self.calls.append(note)
        try:
            count = len(self.request("/tokenize", {"content": rendered, "parse_special": True}, 20)["tokens"])
            remaining = TOKENS - sum(row.get("usage", {}).get("total_tokens", 0) for row in self.calls)
            limit = min(GENERATION, remaining - count - 16, 4096 - count - 16)
            if limit < 64:
                raise ValueError("Context or token budget exhausted")
            answer = self.request("/v1/chat/completions", {
                "model": ALIAS, "messages": [{"role": "system", "content": SYSTEM},
                                             {"role": "user", "content": content}],
                "response_format": {"type": "json_schema", "json_schema": {"name": stage, "schema": schema}},
                "temperature": 0, "seed": 42, "max_tokens": limit, "stream": False,
            }, TIMEOUT)
            note["usage"] = answer["usage"]
            choice = answer["choices"][0]
            note.update(output=choice["message"]["content"], finish=choice["finish_reason"])
            if answer["model"] != ALIAS or choice["finish_reason"] == "length":
                raise ValueError("Unexpected model or truncated output")
            return json.loads(note["output"])
        except (OSError, KeyError, TypeError, ValueError) as error:
            note["error"] = str(error)
            raise ValueError(f"{stage}: {error}") from error
        finally:
            note["seconds"] = round(time.perf_counter() - started, 6)
