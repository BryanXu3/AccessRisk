"""Loopback-only Ollama transport for the offline triage benchmark."""

import http.client
import json

DEFAULT_MODEL = "qwen3.8:27b"
_MAX_RESPONSE_BYTES = 1024 * 1024


class OllamaError(RuntimeError):
    """The local Ollama request failed or returned an invalid response."""


class OllamaChat:
    """Send bounded, non-streaming requests to the local Ollama daemon."""

    def __init__(self, model: str, *, timeout: float = 60):
        if not model.strip() or "/" in model or model.lower().endswith(("-cloud", ":cloud")):
            raise ValueError("Specify an installed local Ollama model tag")
        if timeout <= 0:
            raise ValueError("Ollama timeout must be positive")
        self.model = model
        self.timeout = timeout
        self.native_schema_unavailable = False

    def chat(
        self,
        messages: list[dict],
        *,
        tools: list[dict] | None = None,
        schema: dict | None = None,
    ) -> dict:
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": "low" if self.model.lower().startswith("gpt-oss") else False,
            "keep_alive": "2m",
            "options": {"num_ctx": 8192, "temperature": 0, "num_predict": 768},
        }
        if tools is not None:
            payload["tools"] = tools

        if schema is not None and not self.native_schema_unavailable:
            payload["format"] = schema
        elif schema is not None:
            payload["messages"] = self._with_text_schema(messages, schema)

        status, body = self._request(payload)
        if status == 501 and "format" in payload and self._is_schema_incompatibility(body):
            self.native_schema_unavailable = True
            del payload["format"]
            payload["messages"] = self._with_text_schema(messages, schema)
            status, body = self._request(payload)

        if status != 200:
            raise OllamaError(f"Local Ollama /api/chat returned HTTP {status}")
        try:
            response = json.loads(body)
        except (ValueError, UnicodeError) as exc:
            raise OllamaError("Local Ollama /api/chat returned invalid JSON") from exc
        if not isinstance(response, dict) or not isinstance(response.get("message"), dict):
            raise OllamaError("Local Ollama /api/chat response has no message")
        return response["message"]

    @staticmethod
    def _is_schema_incompatibility(body: bytes) -> bool:
        error = body.lower()
        return b"schema" in error or b"structured output" in error

    @staticmethod
    def _with_text_schema(messages: list[dict], schema: dict) -> list[dict]:
        instruction = (
            "For the final answer, return one JSON value matching this schema. "
            "Do not include Markdown or surrounding text.\n"
            + json.dumps(schema, separators=(",", ":"))
        )
        if messages and messages[0].get("role") == "system":
            system_message = dict(messages[0])
            system_message["content"] = system_message.get("content", "") + "\n\n" + instruction
            return [system_message, *messages[1:]]
        return [{"role": "system", "content": instruction}, *messages]

    def _request(self, payload: dict) -> tuple[int, bytes]:
        # A direct connection neither consults proxy settings nor follows redirects.
        connection = http.client.HTTPConnection("127.0.0.1", 11434, timeout=self.timeout)
        try:
            connection.request(
                "POST",
                "/api/chat",
                body=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with connection.getresponse() as response:
                body = response.read(_MAX_RESPONSE_BYTES + 1)
                if len(body) > _MAX_RESPONSE_BYTES:
                    raise OllamaError("Local Ollama response exceeded the size limit")
                return response.status, body
        except (OSError, http.client.HTTPException) as exc:
            raise OllamaError(f"Local Ollama /api/chat failed ({type(exc).__name__})") from exc
        finally:
            connection.close()
