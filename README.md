# Codyssey AI Chatbot

실습 중 막힌 개념을 검색할 때마다 질문의 배경을 다시 설명해야 하는 코디세이 수강생을 위한 웹 챗봇이다. 최근 대화를 이어 받아 후속 질문을 할 수 있다. 회원가입 → 로그인 → 질문 → 이어 묻기 → 내 기록 확인이 평가 시나리오다.

FastAPI 앱에서 회원가입, 세션 로그인, Claude 채팅, 최근 대화 문맥 전달, 사용자별 SQLite 기록 조회를 지원한다.

유효한 질문은 AI 호출 전에 `pending`으로 저장한다. 답변 성공 시 `completed`, 실패 시 `failed`와 안전한 오류 코드로 갱신해 실패한 질문도 기록에 남긴다. 실패 기록의 ‘이 질문 다시 보내기’는 새 시도로 저장되며 AI 문맥에는 완료된 대화만 사용한다. 기록 API는 `status`, nullable `answer`, nullable `error_code`를 반환한다. SSR 응답은 AI 결과를 기다리며 상태를 실시간 갱신하지 않는다. 프로세스 종료·지속적인 DB 장애로 최종 갱신이 불가능하면 저장된 질문은 `pending`으로 남는다.

평가용 접속 주소는 [챗봇 로그인](https://don-marc-sector-style.trycloudflare.com/login)이다. Cloudflare Quick Tunnel의 임시 주소이며 터널을 재시작하면 새 주소를 확인해야 한다.

## 역할과 Codex 실행

| 담당 | 구현 | 시작 문서 |
|---|---|---|
| A · youngbin0315 | 회원가입과 세션·CSRF, Jinja2 화면, 채팅·기록 라우트, 앱 시작 시 백엔드 연결, 코디세이 Claude 통합 검증, Linux 배포 설정 | [A 작업 지시](docs/role-a.md) |
| B · netrunnerr25 | 질문 검증, AI 연동, 대화 문맥, 사용자별 대화 기록 ORM, 요청별 운영 로그 | [B 작업 지시](docs/role-b.md) |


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


각자 저장소를 열고 자기 역할 문서 첫 문단의 프롬프트를 Codex에 붙여넣는다. 저장소 공통 규칙은 [AGENTS.md](AGENTS.md), 파일 소유권과 API·DB 계약은 [아키텍처](docs/architecture.md)에 있다.

## 기술 스택

코드는 기능별로 배치한다. 인증 요청은 `app/auth/router.py`, 채팅 화면·질문·기록 API는 `app/chat/router.py`, 채팅 DB 모델은 `app/chat/models.py`, 데이터·API 응답 형식은 `app/chat/schemas.py`에 있다. 처리 흐름은 각 기능의 `service.py`, DB 작업은 `repository.py`에 유지한다. 공통 HTML·CSS는 `app/web/`에서 관리한다. 파일 배치 변경 후에도 URL·DB 스키마·응답 형식은 동일하며 전체 테스트 47개로 검증했다.

Python 3.12 · FastAPI · Uvicorn · Jinja2 SSR · HTML 폼/CSS · Starlette 세션 · Argon2 · SQLite · SQLAlchemy(채팅 기록) · HTTPX · Linux HTTPS 배포.

브라우저가 폼으로 질문을 보내면 FastAPI가 세션을 확인한다. B의 서비스가 SQLite에서 본인 기록을 읽어 AI에 보내고, 응답을 저장한다. 서버가 렌더링한 채팅 화면에서 새 응답을 본다. 로그인한 브라우저에서 `GET /api/me/chats`로 평가용 JSON 기록도 확인할 수 있다. [DB 구조와 ERD](docs/architecture.md#db와-로그-계약), [SQLite 직접 확인](docs/role-b.md#b-검증-및-통합).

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

`users`와 `chat_logs`의 생성 시각은 `DATETIME`으로 선언하고 앱에서는 UTC 시간대가 있는 Python `datetime`으로 다룬다. JSON API는 ISO 8601 문자열을 반환한다. 기존 `TEXT` 컬럼은 앱 시작 시 자동 이관한다. ID·내용·비밀번호 해시·시각·제약을 보존하며, 잘못된 날짜나 외래 키 오류가 있으면 롤백한다. 기존 DB를 사용하는 배포에서는 서버를 중지하고 DB 파일을 백업한 뒤 새 버전을 시작한다. 날짜 이관·재시작·롤백을 포함한 전체 검증은 `python -m unittest discover -s tests -v`로 실행한다.

기존 `chat_logs`도 시작 시 상태 컬럼과 nullable 답변을 가진 구조로 자동 이관한다. 기존 질문·답변은 ID와 시각을 유지한 `completed` 기록이 된다. 상태 선택지와 답변·오류 코드 조합은 DB CHECK 제약으로 검증한다. 테이블은 계속 `users`, `chat_logs` 두 개다.

| 변수 | 설정 |
|---|---|
| `DATABASE_PATH` | 기본 `data/chat.sqlite3`. 배포 시 영속 볼륨 내부의 쓰기 가능한 경로 |
| `SESSION_SECRET` | 세션 서명 키. `python -c 'import secrets; print(secrets.token_urlsafe(32))'`로 생성 |
| `SESSION_COOKIE_SECURE` | 로컬 HTTP는 `false`, 외부 HTTPS는 `true` |
| `AI_API_KEY` | AI 제공자가 발급한 키 |
| `AI_BASE_URL` | AI API 기본 주소. 코디세이 Claude는 `https://copa.codyssey.kr/v1`. 기본값은 `https://api.openai.com/v1` |
| `AI_MODEL` | 사용할 키로 호출 가능한 모델 ID |
| `AI_TIMEOUT_SECONDS` | HTTPX 타임아웃. 기본 25초 |
| `CHAT_HISTORY_TURNS` | AI에 보낼 최근 성공 질문·답변 쌍 수. 기본 3쌍 |

실제 값은 로컬 `.env`나 배포 환경 변수에 설정한다. Git에는 `.env.example`만 올린다.

코디세이 Claude로 실행하려면 `AI_API_KEY`에 코디세이에서 발급한 Anthropic 호환 키를 넣고, `AI_BASE_URL=https://copa.codyssey.kr/v1`과 `AI_MODEL=claude-haiku-4`를 설정한다. 앱은 이 조합으로 `/v1/messages`를 호출한다.

## 로컬 검증 결과

질문 상태 개선은 Python 3.12에서 전체 47개 테스트를 통과했다. AI 호출 전 pending 커밋, 실패 질문 보존, 완료된 문맥만 사용, 사용자별 상태 갱신 제한, TEXT/DATETIME 기존 DB 이관과 롤백, 새로고침 후 실패 기록·API 조회·CSRF 재시도를 확인했다. 임시 DB와 모의 AI를 사용했으며 운영 서버 배포·운영 DB 이관·실제 AI 호출은 수행하지 않았다.

날짜 타입 통합 변경은 Python 3.12에서 전체 36개 테스트를 통과했다. 기존 SQLite의 `TEXT` 시각을 `DATETIME`으로 이관하면서 데이터·외래 키·고유 제약·인덱스와 소수점 정밀도를 보존하는지, 이관 오류 시 롤백되는지, API와 화면이 날짜를 직렬화하는지 검증했다. 이 검증은 임시 DB와 모의 AI 응답을 사용했으며 실제 AI 호출이나 운영 DB 이관은 수행하지 않았다.

`main`의 `f9ff98d`에서 `python -m unittest discover -s tests`로 30개 테스트가 통과했다. 임시 SQLite와 실제 코디세이 Claude 호출로 이어 묻기, 답변 표시, 사용자별 기록 분리, 앱 재시작 후 기록 조회를 확인했다.

## Linux 배포

### 배포 전 준비

- Python 3.12가 설치된 Linux 서버와 외부 HTTPS 도메인을 준비한다.
- B의 `build_chat_backend(settings)` 구현이 `main`에 병합되고 A의 앱 lifespan에서 backend를 등록하는지 확인한다. 이 연결이 빠지면 로그인 사용자의 `/chat` 및 기록 API 요청이 `503`을 반환한다.

### 실제 배포 환경 (AWS EC2)

Amazon Linux 2023의 `ec2-user`로 배포했다. `sudo dnf install -y git python3.12 python3.12-pip`로 준비한 뒤, 최신 `main`을 `/home/ec2-user/codyssey-ai-chatbot`에 체크아웃하고 Python 3.12 가상환경에 `requirements.txt`를 설치했다. 서버의 프로젝트 루트에 권한을 `600`으로 제한한 `.env`를 두고, 아래 환경 변수 예시에서 `DATABASE_PATH`를 `/home/ec2-user/chatbot-data/chat.sqlite3`로 설정했다. DB 디렉터리는 `ec2-user`가 쓸 수 있어야 한다.

EC2의 `codyssey-ai-chatbot.service`는 `User=ec2-user`와 `WorkingDirectory=/home/ec2-user/codyssey-ai-chatbot`을 사용한다. 실행 명령은 `/home/ec2-user/codyssey-ai-chatbot/.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`이다.

Cloudflare Quick Tunnel은 같은 EC2의 별도 systemd 서비스 `codyssey-quick-tunnel.service`로 실행한다. 서비스 실행 명령은 `/home/ec2-user/.local/bin/cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8000`이다. 최초 발급 주소와 실행 로그는 `sudo journalctl -u codyssey-quick-tunnel -n 40 --no-pager`로 확인한다. 앱 로그는 `sudo journalctl -u codyssey-ai-chatbot -n 40 --no-pager`로 확인한다.

코드를 다시 배포할 때는 EC2의 프로젝트 경로에서 `git pull --ff-only origin main`으로 갱신하고, 의존성이 변경됐으면 `.venv/bin/python -m pip install -r requirements.txt`를 실행한 뒤 `sudo systemctl restart codyssey-ai-chatbot`으로 앱을 재시작한다. 앱 서비스만 재시작하면 터널 주소를 유지할 수 있다.

### 일반 Linux 서버 설치 예시

아래 예시는 앱을 `/opt/codyssey-ai-chatbot`에 두고 SQLite를 `/var/lib/codyssey-ai-chatbot`에 보관한다. 실제 서버의 사용자와 설치 경로에 맞게 조정한다.

~~~bash
sudo useradd --system --home /opt/codyssey-ai-chatbot --shell /usr/sbin/nologin codyssey
sudo install -d -o codyssey -g codyssey /var/lib/codyssey-ai-chatbot
sudo git clone https://github.com/youngbin0315/codyssey-ai-chatbot.git /opt/codyssey-ai-chatbot
sudo chown -R codyssey:codyssey /opt/codyssey-ai-chatbot
sudo -u codyssey python3.12 -m venv /opt/codyssey-ai-chatbot/.venv
sudo -u codyssey /opt/codyssey-ai-chatbot/.venv/bin/python -m pip install -r /opt/codyssey-ai-chatbot/requirements.txt
~~~

`python3.12 --version`으로 Python 버전을 확인한다. 배포할 코드가 `main`에 병합됐는지도 확인한다.

### 환경 변수와 비밀값

`/etc/codyssey-ai-chatbot.env`를 서버에서 만들고 권한을 `600`으로 설정한다. 이 파일은 Git에 추가하지 않는다. 아래 값은 설명용 자리표시자이므로 실제 서버에서 교체한다.

~~~bash
sudo install -o root -g root -m 600 /dev/null /etc/codyssey-ai-chatbot.env
sudoedit /etc/codyssey-ai-chatbot.env
~~~

~~~dotenv
DATABASE_PATH=/var/lib/codyssey-ai-chatbot/chat.sqlite3
SESSION_SECRET=<generate-a-private-random-value>
SESSION_COOKIE_SECURE=true
AI_API_KEY=<provider-key>
AI_BASE_URL=https://copa.codyssey.kr/v1
AI_MODEL=claude-haiku-4
AI_TIMEOUT_SECONDS=25
CHAT_HISTORY_TURNS=3
~~~

세션 키는 서버에서 `python3.12 -c 'import secrets; print(secrets.token_urlsafe(32))'`로 생성한다. `AI_API_KEY`와 실제 세션 키는 비밀값 관리 도구나 서버 환경 변수로만 전달한다. `.env.example`에는 실제 비밀값을 넣지 않는다. 서비스 사용자가 `/var/lib/codyssey-ai-chatbot`에 쓸 수 있어야 SQLite 파일이 유지된다.

### systemd로 실행

저장소의 `deploy/codyssey-ai-chatbot.service`를 `/etc/systemd/system/`에 설치한다. 서비스 파일은 Uvicorn을 `127.0.0.1:8000`에만 바인딩한다. Nginx 또는 관리형 프록시에서 HTTPS를 종료하고 요청을 이 주소로 전달한다.

~~~bash
sudo install -m 644 deploy/codyssey-ai-chatbot.service /etc/systemd/system/codyssey-ai-chatbot.service
sudo systemctl daemon-reload
sudo systemctl enable --now codyssey-ai-chatbot
sudo systemctl status codyssey-ai-chatbot
~~~

HTTPS 프록시는 `Host`, `X-Forwarded-For`, `X-Forwarded-Proto` 헤더를 전달하도록 설정한다. 외부 HTTPS 요청의 쿠키에서 `Secure`, `HttpOnly`, `SameSite=lax` 속성을 확인한다. `SESSION_COOKIE_SECURE=true` 설정은 HTTPS를 통해서만 세션 쿠키가 전달되게 한다.

### 외부 및 영속성 확인

외부 네트워크에서 다음 명령을 실행한다. `YOUR_DOMAIN`은 실제 TLS 인증서가 연결된 도메인으로 바꾼다.

~~~bash
curl -fsS https://YOUR_DOMAIN/health
~~~

응답이 `{"status":"ok"}`인지 확인한다. 이후 회원가입·로그인·질문·기록 조회를 하고, 서비스를 재시작한 뒤 같은 계정의 기록이 남아 있는지 확인한다. 로그아웃 상태의 `/chat`은 `/login`으로 이동하고 `/api/me/chats`는 `401`이어야 한다. 다른 계정의 기록이 노출되지 않는지도 확인한다.

| 배포 항목 | 현재 상태 |
|---|---|
| 외부 HTTPS URL | [챗봇 로그인](https://don-marc-sector-style.trycloudflare.com/login) |
| 외부 `/health` 응답 | 앱 재시작 후에도 같은 주소에서 `200 OK` 및 `{"status":"ok"}` 확인 |
| 가입·로그인 및 접근 제어 | 외부 HTTPS에서 가입·로그인과 미로그인 기록 API `401` 확인 |
| Claude 채팅과 기록 조회 | 실제 답변 표시, 이어 묻기, `/api/me/chats` 조회 및 두 계정의 기록 분리 확인 |
| 재시작 후 SQLite 기록 유지 | 로컬 및 EC2에서 확인. EC2 앱 재시작 후 같은 계정으로 재시작 전 대화 기록을 확인함 |
| 세션 쿠키 | 외부 HTTPS 로그인에서 `Secure`, `HttpOnly`, `SameSite=lax` 확인 |

터널을 재시작한 경우 새 주소에서 외부 접속을 확인한 뒤 평가용 URL을 갱신한다. 서버 로그에는 비밀값이나 대화 원문을 남기지 않는다.
