import httpx

from app.chat.exceptions import ChatError
from app.chat.schemas import AIMessage


CODYSSEY_API_BASE = "https://copa.codyssey.kr/v1/"
ANTHROPIC_MAX_TOKENS = 1024


# AI API 주소·모델·인증 정보를 받아 외부 요청을 보내고, 답변 텍스트를 돌려준다.
class AIClient:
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
        # 테스트에서는 HTTPX 모의 통신을 주입할 수 있다. 실행 환경에서는 HTTPX의 기본 통신을 사용한다.
        self.transport = transport

    def complete(self, messages: list[AIMessage]) -> str:
        if not self.api_key or not self.model:
            raise ChatError("AI_UNCONFIGURED", "AI 응답 기능이 아직 설정되지 않았어요.", 503)

        # 기본은 OpenAI 호환 형식이다. 코디세이 주소에서 Claude를 선택한 경우 Anthropic 호환 형식을 사용한다.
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
        # 대기 시간 초과와 기타 HTTP 실패를 구별해 서비스가 화면에 전달할 채팅 오류로 변환한다.
        except httpx.TimeoutException as exc:
            raise ChatError(
                "AI_TIMEOUT", "응답이 지연되고 있어요. 잠시 후 다시 시도해 주세요.", 504
            ) from exc
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            raise ChatError(
                "AI_FAILURE", "AI 응답을 가져오지 못했어요. 잠시 후 다시 시도해 주세요.", 502
            ) from exc

        try:
            # 제공자별 JSON 구조에서 답변 텍스트를 읽는다. 예상 형식이 깨져도 사용자가 볼 오류로 처리한다.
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

        # 내용이 비었거나 문자열이 아닌 응답은 성공한 답변으로 저장되지 않게 막는다.
        if not isinstance(answer, str) or not answer.strip():
            raise ChatError("AI_FAILURE", "AI 답변이 비어 있어요. 다시 시도해 주세요.", 502)
        return answer.strip()
