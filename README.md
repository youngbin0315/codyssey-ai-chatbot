# Codyssey AI Chatbot

코디세이 수강생이 실습 중 막힌 개발 개념을 질문하고, 직전 대화에 이어서 물어보는 웹 챗봇이다. 회원가입 → 로그인 → 질문 → 이어 묻기 → 내 기록 확인이 평가 시나리오다.

현재는 FastAPI 앱 뼈대, SQLite 스키마 초기화, 환경 변수 설정, A/B 연동 계약이 준비돼 있다. 웹 화면·인증·AI 기능은 아래 분담대로 구현한다. 평가용 외부 URL은 배포 후 여기에 적는다.

## 역할과 Codex 실행

| 담당 | 구현 | 시작 문서 |
|---|---|---|
| A · 팀원 | 인증, 세션, Jinja2 SSR 화면과 폼, 라우팅, 배포 | [A 작업 지시](docs/role-a.md) |
| B · netrunnerr25 | 입력 검증, AI 연동, 대화 컨텍스트, 사용자별 로그, 운영 로그 | [B 작업 지시](docs/role-b.md) |

각자 저장소를 열고 자기 역할 문서 첫 문단의 프롬프트를 Codex에 붙여넣는다. 저장소 공통 규칙은 [AGENTS.md](AGENTS.md), 파일 소유권과 API·DB 계약은 [아키텍처](docs/architecture.md)에 있다.

## 기술 스택

Python 3.12 · FastAPI · Uvicorn · Jinja2 SSR · HTML 폼/CSS · Starlette 세션 · Argon2 · SQLite · HTTPX · Linux HTTPS 배포.

브라우저가 폼으로 질문을 보내면 FastAPI가 세션을 확인한다. B의 서비스가 SQLite에서 본인 기록을 읽어 AI에 보내고, 응답을 저장한다. 서버가 렌더링한 채팅 화면에서 새 응답을 본다. 로그인한 브라우저에서 `GET /api/me/chats`로 평가용 JSON 기록도 확인할 수 있다.

## 로컬 실행

~~~bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
# .env의 SESSION_SECRET을 생성한 임의의 긴 값으로 설정한 뒤 실행
python -m uvicorn app.main:app --reload
~~~

`SESSION_SECRET`이 비어 있으면 앱 시작을 거부한다.
`curl -fsS http://127.0.0.1:8000/health` 응답은 `{"status":"ok"}`다. 앱 시작 시 SQLite 스키마가 생성된다.

| 변수 | 설정 |
|---|---|
| `DATABASE_PATH` | 기본 `data/chat.sqlite3`. 배포 시 영속 볼륨 내부의 쓰기 가능한 경로 |
| `SESSION_SECRET` | 세션 서명 키. `python -c 'import secrets; print(secrets.token_urlsafe(32))'`로 생성 |
| `SESSION_COOKIE_SECURE` | 로컬 HTTP는 `false`, 외부 HTTPS는 `true` |
| `AI_API_KEY` | AI 제공자가 발급한 키 |
| `AI_BASE_URL` | OpenAI 호환 API 기본 주소. 기본 `https://api.openai.com/v1` |
| `AI_MODEL` | 사용할 키로 호출 가능한 모델 ID |
| `AI_TIMEOUT_SECONDS` | HTTPX 타임아웃. 기본 25초 |
| `CHAT_HISTORY_TURNS` | AI에 보낼 최근 성공 질문·답변 쌍 수. 기본 3쌍 |

실제 값은 로컬 `.env`나 배포 환경 변수에 설정한다. Git에는 `.env.example`만 올린다.

## 배포와 검증

Linux에서 의존성을 설치하고 외부 HTTPS를 `python -m uvicorn app.main:app --host 0.0.0.0 --port 8000`에 연결한다. 프로세스 관리자에서 실행하고 영속 저장소를 연결한다. 평가 전 아래 순서로 확인한다.

1. 외부 네트워크에서 `/health`와 로그인 페이지를 연다.
2. 계정 1로 가입·로그인 → 질문 → “방금 뭐 물어봤지?” → 기록 조회를 확인한다.
3. 계정 2에서는 계정 1 기록이 보이지 않는지, 로그아웃 후 `/chat`와 기록 API가 차단되는지 확인한다.
4. 빈 질문·AI 타임아웃·AI 오류를 시험하고 화면 오류와 서버 로그를 확인한다. 성공한 요청은 `request_id`로 요청 수신부터 DB 저장까지 따라간다.
5. 재시작 후 대화 기록을 확인하고, 실제 배포 URL과 절차, 두 사람의 기여 요약 및 PR 링크를 README에 기록한다.
