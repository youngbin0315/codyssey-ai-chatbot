# B 작업 지시 · netrunnerr25

Codex에 복사할 프롬프트

> 이 저장소의 B 담당이다. AGENTS.md, docs/architecture.md, docs/role-b.md를 읽고 입력 검증, HTTPX AI 호출, SQLite 대화 기록과 최근 문맥, 타임아웃 및 서버 로그를 구현해. app/chat/contracts.py 계약에 맞추고 HTML·세션·라우팅·app/main.py는 A에게 맡겨. 임시 SQLite와 HTTPX MockTransport 또는 가짜 제공자로 A 기능 없이 검증해. 각 단계의 실제 변경을 커밋하고, 실행한 명령·검증 결과를 보고해. 내 담당 기능만 구현하고, 상대방 리뷰 전 PR을 머지하지 마.

## 브랜치와 작업 순서

각 브랜치는 선행 PR을 머지한 최신 main에서 시작한다. 본인 브랜치 3개에서 실제 변경을 단계별로 기록한다.

| 브랜치 | 커밋 단위 예시 |
|---|---|
| `feat/b-ai` | HTTPX 요청·메시지 형식, 정상 응답 파싱, 타임아웃·오류 매핑, AI 클라이언트 검증 |
| `feat/b-chat` | 사용자별 SQLite 저장·조회, 질문 검증, 최근 문맥 구성, 전체 채팅 처리, 의존성 조립 팩터리 |
| `feat/b-logs` | 요청 단위 로그, 장애·사용자 격리 검증, 실제 AI 설정 및 기록 확인 문서 |

- 첫 작업으로 발급된 모델과 키를 로컬 환경 변수에서 호출해 확인한다. 설정이 없으면 모의 응답 테스트 결과와 실제 호출 여부를 구분한다.
- `app/chat/repository.py`는 기존 SQLite 대화 테이블을 SQLAlchemy로 읽고 쓴다. 읽기 세션을 닫고 AI를 호출한 뒤 새 쓰기 트랜잭션으로 저장한다.
- `service.py`는 처리 순서를 맡고, `turn_policy.py`는 검증과 문맥을, `ai_client.py`는 제공자 통신을, `telemetry.py`는 처리 로그를 담당한다. AI 오류 시 원본 응답을 노출하지 않고 `ChatError`를 전달한다.
- `app/chat/wiring.py`에 `build_chat_backend(settings)`를 구현한다. 미설정 상태에서도 기록 조회와 앱 시작은 가능하도록 두고, 질문 시 503을 반환한다. A에게 팩터리 연결에 필요한 PR을 공유한다.

## 완료 조건

AI 호출 전 pending 질문 저장, 성공/실패 상태 갱신, 실패 질문 보존과 재시도, 완료된 문맥의 순서·개수, 계정 간 기록 격리, 공백과 길이 검증, AI 타임아웃·비정상 응답·DB 실패를 확인한다. 로그에서 요청 수신부터 AI와 DB 처리까지 같은 `request_id`로 찾아볼 수 있어야 한다.

## B 검증 및 통합

DB 조회를 처음 실습한다면 **[DB 대화 기록 조회 실습](db-inspection.md)**을 먼저 따른다. DB 준비(A: 배포 서버, B: 로컬·사본, C: 가상 데이터) 중 하나를 선택한 뒤, 열기 → 테이블·구조 확인 → 전체·사용자별 조회 → 종료 순서로 명령을 실행할 수 있다.

저장소 루트에서 아래 명령으로 B 기능을 독립 검증한다. 임시 SQLite와 HTTPX MockTransport를 사용하므로 AI 키나 A의 라우터가 없어도 실행된다.

~~~bash
python -m unittest discover -s tests -p test_chat.py -v
~~~

A의 앱 조립에서 기존 lifespan에 `build_chat_backend(app.state.settings)`를 호출한 결과를 `app.state.chat_backend`에 연결한다. SSR 라우트는 기존 `get_chat_backend` 의존성과 `ChatError.code/message/status_code` 계약을 사용한다. AI 키나 모델이 비어 있으면 새 질문에서 503을 반환하고 기존 대화 조회는 작동한다.

실제 연동은 발급받은 `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL`을 자체 환경에 설정한 뒤 로그인한 화면에서 첫 질문과 후속 질문을 보내 확인한다. 브라우저에서 `/api/me/chats`를 열어 해당 사용자 기록을 확인한다. SQLite에서 점검할 경우 아래 `1`을 테스트 사용자 ID로 바꾼다.

~~~bash
python -m sqlite3 data/chat.sqlite3 "SELECT id, user_id, created_at, question, answer FROM chat_logs WHERE user_id = 1 ORDER BY id DESC LIMIT 10;"
~~~

서버 로그에서 같은 `request_id`의 요청 수신, pending 저장, AI 호출, 응답 결과, 최종 상태 갱신을 확인한다. AI 실패 요청도 질문 행을 남기고 failed로 갱신한다. 최초 질문 저장이 실패하면 AI를 호출하지 않으며, 실패 상태 갱신까지 DB 장애로 실패하면 최초 pending 행을 보존한다. 기존 TEXT/DATETIME 스키마 이관·롤백과 화면·API 재시도까지 포함하려면 `python -m unittest discover -s tests -v`로 전체 검증한다.
