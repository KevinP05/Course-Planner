"""Minimal OpenAI-compatible chat client (works with NRP Managed LLMs).

Configure with environment variables or a .env file in the project root:
    LLM_API_KEY   your NRP token (leave empty to run without an LLM)
    LLM_BASE_URL  default https://ellm.nrp-nautilus.io/v1
    LLM_MODEL     default gpt-oss (list available models: GET {base}/models)
"""
import json
import os
import re

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_dotenv(path=os.path.join(ROOT, ".env")):
    if not os.path.exists(path):
        return
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


class LLMError(RuntimeError):
    pass


class LLMClient:
    def __init__(self, api_key=None, base_url=None, model=None, timeout=180):
        load_dotenv()
        self.api_key = api_key if api_key is not None else os.environ.get("LLM_API_KEY", "")
        self.base_url = (base_url or os.environ.get("LLM_BASE_URL", "https://ellm.nrp-nautilus.io/v1")).rstrip("/")
        self.model = model or os.environ.get("LLM_MODEL", "gpt-oss")
        self.timeout = timeout

    @property
    def enabled(self):
        return bool(self.api_key)

    def chat(self, messages, temperature=0.2):
        if not self.enabled:
            raise LLMError("No LLM_API_KEY configured.")
        try:
            resp = requests.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json={"model": self.model, "messages": messages, "temperature": temperature},
                timeout=self.timeout,
            )
        except requests.RequestException as e:
            raise LLMError(f"Request failed: {e}") from e
        if resp.status_code != 200:
            raise LLMError(f"HTTP {resp.status_code}: {resp.text[:300]}")
        try:
            return resp.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError) as e:
            raise LLMError(f"Unexpected response format: {resp.text[:300]}") from e


def parse_json(text):
    """Extract the first JSON object from an LLM reply (handles ```json fences and chatter)."""
    if text is None:
        raise ValueError("Empty reply")
    text = re.sub(r"```(?:json)?", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("No JSON object found in reply")
    return json.loads(text[start:end + 1])
