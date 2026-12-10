from __future__ import annotations

from typing import TypedDict

import httpx

from app.chat.exceptions import ChatError


CODYSSEY_API_BASE = "https://copa.codyssey.kr/v1/"
ANTHROPIC_MAX_TOKENS = 1024


class Message(TypedDict):
    role: str
    content: str


class AIProvider:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/") + "/"
        self.api_key = api_key.strip()
        self.model = model.strip()
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    def complete(self, messages: list[Message]) -> str:
        if not self.api_key or not self.model:
            raise ChatError("AI_UNCONFIGURED", "AI 응답 기능이 아직 설정되지 않았어요.", 503)

        use_anthropic = self.base_url == CODYSSEY_API_BASE and self.model.startswith("claude-")
        endpoint = "chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        payload = {"model": self.model, "messages": messages}
        if use_anthropic:
            endpoint = "messages"
            headers["anthropic-version"] = "2023-06-01"
            payload["max_tokens"] = ANTHROPIC_MAX_TOKENS

        try:
            with httpx.Client(
                base_url=self.base_url,
                timeout=self.timeout_seconds,
                transport=self.transport,
                follow_redirects=False,
            ) as client:
                response = client.post(endpoint, headers=headers, json=payload)
                response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise ChatError(
                "AI_TIMEOUT", "응답이 지연되고 있어요. 잠시 후 다시 시도해 주세요.", 504
            ) from exc
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            raise ChatError(
                "AI_FAILURE", "AI 응답을 가져오지 못했어요. 잠시 후 다시 시도해 주세요.", 502
            ) from exc

        try:
            body = response.json()
            if use_anthropic:
                blocks = body["content"]
                if not isinstance(blocks, list):
                    raise TypeError("Expected Anthropic content blocks")
                answer = "".join(block["text"] for block in blocks if block["type"] == "text")
            else:
                answer = body["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ChatError("AI_FAILURE", "AI 답변을 읽을 수 없어요. 다시 시도해 주세요.", 502) from exc

        if not isinstance(answer, str) or not answer.strip():
            raise ChatError("AI_FAILURE", "AI 답변이 비어 있어요. 다시 시도해 주세요.", 502)
        return answer.strip()
