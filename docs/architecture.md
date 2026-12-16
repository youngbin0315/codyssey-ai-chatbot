# SSR 아키텍처와 A/B 연동 계약

~~~mermaid
sequenceDiagram
    participant U as 브라우저
    participant W as SSR 라우트 A
    participant S as 채팅 서비스 B
    participant D as SQLite
    participant M as AI API
    U->>W: 로그인 쿠키와 질문 폼
    W->>W: 세션과 CSRF 확인
    W->>S: ask(user_id, question, request_id)
    S->>D: 질문 먼저 저장 (pending), 커밋
    S->>D: 사용자별 최근 completed 기록 조회
    S->>M: 문맥과 질문
    M-->>S: 답변
    S->>D: 답변 저장, completed로 변경
    S-->>W: 저장된 대화
    W-->>U: 303 /chat
    U->>W: GET /chat
    W->>S: history(user_id)
    W-->>U: 렌더링한 HTML
~~~

## 디렉토리와 소유권

~~~text
app/
  main.py              # A · lifespan, 세션 미들웨어, 라우터 조립
  config.py            # 공용 · 환경 변수
  db.py                # 공용 · SQLite 연결과 초기 스키마
  auth/                # A · 가입·로그인 규칙, 회원 SQL, 비밀번호와 세션 보안
    router.py          # A · 가입·로그인·로그아웃 URL과 HTTP 응답
    service.py         # A · 가입 입력 검증, 중복 처리, 로그인 확인
    repository.py      # A · 회원 SQL 저장·조회
    exceptions.py      # A · AuthError와 AuthFailure
  web/
    templates/         # A · Jinja2 HTML
    static/            # A · CSS
  chat/
    contracts.py       # 공용 · 기존 웹 코드의 import 경로
    interfaces.py      # B · ChatBackend 인터페이스
    router.py          # A/B 통합 · 채팅 화면·질문 제출·내 기록 API
    schemas.py         # 대화 데이터·상태·AI 메시지·API 응답 구조
    exceptions.py      # B · 채팅 예외 타입
    wiring.py          # B · 서비스 조립, 웹 의존성 제공
    service.py         # B · 채팅 처리 순서
    turn_policy.py     # B · 질문 검증과 대화 문맥 구성
    ai_client.py       # B · HTTPX AI 호출 및 제공자 오류 변환
    repository.py      # B · SQLAlchemy로 대화 조회·저장
    models.py          # B · 기존 SQLite 대화 행의 ORM 매핑
    telemetry.py       # B · 요청, AI, DB 추적 로그
tests/
  test_auth.py         # A
  test_web.py          # A
  test_chat.py         # B
  test_db.py           # 공용 날짜 스키마 이관·데이터 보존·롤백 검증
docs/
  architecture.md
  role-a.md
  role-b.md
~~~

기능별 폴더에서 `router.py`는 URL·HTTP 요청/응답, `schemas.py`는 전달 데이터와 API 직렬화 형식, `models.py`는 DB ORM 매핑, `service.py`는 비즈니스 흐름을 담당한다. 인증은 직접 SQL을 사용하고 전용 API 스키마가 없으므로 `auth/models.py`와 `auth/schemas.py`를 형식상 만들지 않는다. 템플릿·CSS는 공통 `web/`에 유지한다. SQLAlchemy의 `models.py`가 테이블을 생성하는 것은 아니며 실제 스키마·이관은 `app/db.py`가 관리한다.

## 웹 인터페이스 · A

| HTTP | 입력 | 성공 | 실패 |
|---|---|---|---|
| `GET /` | 세션 쿠키 | `303 /chat` 또는 `303 /login` | |
| `GET /signup`, `GET /login` | | 200 HTML 폼 | |
| `POST /signup` | `username`, `password`, `csrf_token` | `303 /login` | 422 입력 오류, 409 중복, 403 CSRF |
| `POST /login` | `username`, `password`, `csrf_token` | 세션 발급, `303 /chat` | 401 인증 실패, 403 CSRF |
| `POST /logout` | `csrf_token` | 세션 삭제, `303 /login` | 403 CSRF |
| `GET /chat` | 세션 쿠키 | 200 HTML, 최근 기록을 시간순 렌더링 | 미로그인 `303 /login` |
| `POST /chat` | `question`, `csrf_token` | `303 /chat` | 미로그인 `303 /login`, CSRF 403, 채팅 오류는 같은 화면에 메시지와 해당 상태 |
| `GET /api/me/chats` | 세션 쿠키 | 200 JSON, 최신순 최대 50건 | 미로그인 401, DB 조회 실패 500 |
| `GET /health` | | 200 `{"status":"ok"}` | |

폼 Content-Type은 `application/x-www-form-urlencoded`다. 질문 폼의 요청 예시는 `question=FastAPI%3F&csrf_token=...`이다. 성공한 질문은 POST → Redirect → GET을 사용한다. 오류 시 입력값과 안전한 안내 문구를 같은 HTML에 다시 렌더링한다. DB 조회 오류가 함께 발생해도 오류 페이지를 표시한다.

로그인한 브라우저에서 `/api/me/chats`를 열어 아래 형태를 확인한다.

~~~json
{"items":[{"id":12,"question":"FastAPI가 뭐야?","answer":"파이썬 웹 프레임워크야.","created_at":"2026-12-07T10:00:00Z","status":"completed","error_code":null}]}
~~~

미로그인 JSON 예시는 `{"detail":"로그인이 필요해요."}`다. 담당자는 Jinja2 이스케이프를 유지하고 각 폼에 세션 CSRF 토큰을 포함한다. 로그인 시 세션을 초기화하고 새 토큰을 발급한다.

## 서비스 인터페이스 · B

- A는 `app.chat.wiring.get_chat_backend(request)`를 FastAPI 의존성으로 사용한다.
- B는 `app/chat/wiring.py`에 `build_chat_backend(settings: Settings) -> ChatBackend`를 구현한다. A는 이를 앱 lifespan에서 호출해 `app.state.chat_backend`에 할당한다. 초기 통합 전에는 A의 테스트에서 의존성을 교체하고, B는 SQLite 임시 DB와 가짜 HTTP 응답으로 검증한다.
- `ask(*, user_id: int, question: str, request_id: str) -> ChatTurn`의 `user_id`는 인증 세션으로부터만 온다. SSR 라우트가 UUID를 생성하고 B에 전달한다.
- `history(*, user_id: int, limit: int = 50) -> list[ChatTurn]`은 최신순이다. A는 HTML에서 순서를 뒤집어 렌더링한다.
- `ChatTurn`은 `id`, `question`, nullable `answer`, UTC 시간대가 있는 `datetime` 타입의 `created_at`, `ChatStatus` 열거형 `status`, nullable `error_code`를 갖는다. JSON API에서는 시각을 ISO 8601 문자열로, 상태를 `pending`/`completed`/`failed` 문자열로 직렬화한다. 정책 오류는 `ChatError(code, message, status_code)`로 전달한다.

| 오류 코드 | HTTP | 처리 |
|---|---|---|
| `INVALID_QUESTION` | 422 | 질문에서 공백을 제거한 뒤 1~2,000자만 허용 |
| `AI_UNCONFIGURED` | 503 | AI 기능을 위한 제공자 설정 누락 |
| `AI_FAILURE` | 502 | AI HTTP 오류, 형식 오류 또는 빈 답변 |
| `AI_TIMEOUT` | 504 | HTTPX 타임아웃 |
| `DB_READ_FAILURE` / `DB_SAVE_FAILURE` | 500 | 내부 오류는 서버 로그에 남기고 화면에는 일반 안내 |
| `INTERNAL_FAILURE` | 500 | 예상하지 못한 실패, 원문 없이 일반 안내 |

질문 검증 후 AI 호출 전에 `pending` 행을 커밋한다. 초기 저장이 실패하면 AI를 호출하지 않는다. HTTPX로 `AI_BASE_URL` 아래의 `/chat/completions`를 호출한다. 코디세이 CoPA로 Claude를 호출할 때는 `/messages`를 사용한다. 최근 `completed` 질문·답변 3쌍을 기본으로 시간순 `user`/`assistant` 메시지에 넣고 이번 질문을 끝에 붙인다. 상태 필터를 DB의 LIMIT 전에 적용하며 `pending`/`failed` 행은 AI 문맥에서 제외한다. AI 응답 성공 시 같은 행에 답변을 넣고 `completed`로, 실패 시 질문을 남기고 `failed`와 안전한 오류 코드로 갱신한다. HTTPX 호출과 SQLite 작업은 동기 함수로 두고 SSR 라우트도 `def`로 구현한다.

화면·기록 API에서는 세 상태를 모두 조회한다. 실패한 기록의 재전송 폼은 기존 `POST /chat`과 CSRF 검증을 사용하며, 재시도는 새 시도 행을 생성해 실패 이력도 남긴다. SSR은 AI 결과를 기다린 뒤 응답하므로 실시간 갱신이나 자동 polling은 제공하지 않는다. 별도 GET에서 `pending`을 확인할 수 있다. 프로세스 강제 종료 또는 지속적인 DB 장애로 실패 상태 갱신까지 불가능하면 질문은 `pending`으로 남으며 자동 재개하지 않는다.

## DB와 로그 계약

~~~mermaid
erDiagram
    users ||--o{ chat_logs : "대화 기록을 남긴다"

    users {
        INTEGER id PK
        TEXT username UK
        TEXT password_hash
        DATETIME created_at
    }

    chat_logs {
        INTEGER id PK
        INTEGER user_id FK
        TEXT question
        TEXT answer
        DATETIME created_at
        TEXT status
        TEXT error_code
    }
~~~

| 테이블 | 필드 및 제약 | 사용 |
|---|---|---|
| `users` | `id` PK, 고유 `username`, `password_hash`, `created_at` DATETIME UTC | A가 회원 저장·인증 |
| `chat_logs` | `id` PK, `user_id` FK, `question`, nullable `answer`, `created_at` DATETIME UTC, `status`, nullable `error_code`, `(user_id,id)`와 `(user_id,status,id)` 인덱스 | B가 질문 시도 저장·상태 갱신·조회 |

A는 기존 `connect_db(settings.database_path)`로 회원을 관리한다. B는 같은 파일의 `chat_logs` 테이블을 SQLAlchemy로 매핑한다. `app/db.py`가 테이블·외래 키·인덱스를 정의하며 저장 구조는 질문 시도당 한 행이다. B는 세션에서 확인한 사용자 ID와 pending 상태를 조건으로 같은 행을 갱신한다. 최초 저장·문맥 조회·최종 갱신은 각각 짧은 트랜잭션으로 처리하고 AI를 기다리는 동안 DB 연결을 잡지 않는다.

`status`는 DB CHECK로 세 선택지만 허용한다. `pending`은 답변·오류 코드가 없고, `completed`는 비어 있지 않은 답변만 가지며, `failed`는 답변 없이 오류 코드를 가진다. 기존 성공 기록은 앱 시작 시 ID·내용·시각을 보존해 `completed`로 이관한다. TEXT 날짜 스키마와 DATETIME 날짜 스키마 모두 이관하며 재시작해도 상태를 초기화하지 않는다.

두 테이블의 `created_at` 선언은 `DATETIME`이며 ORM은 `DateTime`으로 읽는다. SQLite 내부에는 UTC ISO 8601 문자열이 저장되고 서비스에는 UTC `datetime`을 전달한다. 앱 시작 시 기존 `TEXT` 컬럼은 한 트랜잭션에서 테이블을 재구성해 이관한다. 회원·대화 ID와 내용, 비밀번호 해시, 시각의 소수점 정밀도, 고유 제약·외래 키·인덱스를 보존하며 기존 오프셋 시각은 UTC로 정규화한다. 날짜가 잘못됐거나 외래 키 무결성이 깨졌으면 전체 이관을 롤백하고 시작을 중단한다. 재시작 시 이미 `DATETIME`이면 재이관하지 않는다.

대화 기록은 사용자 본인의 기록을 확인하고, 다음 질문에 최근 대화 문맥을 전달하고, 답변이 저장됐는지 확인하는 데 사용한다. 로그인 후 `/api/me/chats`를 열거나 [B 검증 및 통합](role-b.md#b-검증-및-통합)의 SQLite 확인 명령을 사용한다.

B의 `ask`에서 `request_received` → `chat_status`(pending) → `ai_call_start` → `ai_call_success` 또는 `ai_call_failure` → `db_save_success` 또는 `chat_status`(failed)를 남긴다. DB 작업 실패는 `db_read_failure`/`db_save_failure`, 실패 상태조차 기록하지 못하면 `chat_status_update_failure`를 남긴다. 각 이벤트에 같은 `request_id`와 `user_id`를 사용한다. AI 호출에는 지연시간과 안전한 실패 코드, 상태 변경과 저장 성공에는 `chat_id`를 기록한다. 비밀값과 대화 원문은 로그에서 제외한다.
