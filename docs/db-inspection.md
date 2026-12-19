# DB 대화 기록 조회 실습

아래 **1단계의 A/B/C 중 하나를 선택**한 뒤 **2~8단계를 순서대로** 실행한다. `bash` 블록은 터미널에, `sql` 블록은 SQLite를 연 뒤 `sqlite>` 화면에 입력한다. 프롬프트 기호는 입력하지 않는다.

여기서는 사용자 질문·답변을 저장한 `chat_logs`를 조회한다. 서버 운영 로그(`journalctl`)와는 다르다. 조회는 읽기 전용으로 진행한다.

## 1. 조회할 DB 준비 — A/B/C 중 하나만 선택

### A. 배포 서버의 실제 기록 조회

배포한 팀원에게 현재 서버 주소·SSH 사용자·키 파일 경로와 접근 권한을 받는다. 브라우저에 사이트를 여는 것만으로는 DB에 접근할 수 없다. 아래 자리표시자를 실제 값으로 바꿔 내 컴퓨터 터미널에서 실행한다. 비밀번호·키 파일 내용은 문서나 Git에 넣지 않는다.

```bash
ssh -i "키파일의_실제_경로" ec2-user@서버주소
```

SSH 접속 성공 후 **서버 터미널**에서 실행한다. 아래는 README에 기록된 배포 DB 경로다. 배포 담당자가 변경했다면 실제 경로로 바꾼다.

```bash
CHAT_DB_PATH=/home/ec2-user/chatbot-data/chat.sqlite3
ls -l "$CHAT_DB_PATH"
```

파일 정보가 나오면 2단계로 간다. 접속 실패·파일 없음·권한 오류가 나오면 담당자에게 주소·경로·권한을 확인한다. 내 컴퓨터에서 같은 경로를 입력해도 서버 DB를 볼 수 없다.

### B. 로컬 앱 DB 또는 전달받은 DB 사본 조회

내 컴퓨터의 VS Code 터미널에서 저장소 루트로 이동한다. 이 컴퓨터의 경로는 다음과 같다.

```bash
cd /Users/admin/Downloads/codyssey-ai-chatbot
```

로컬 앱을 실행해 만든 기본 DB가 있다면:

```bash
CHAT_DB_PATH="$PWD/data/chat.sqlite3"
ls -l "$CHAT_DB_PATH"
```

팀원에게 정상적으로 백업한 DB 사본을 받았다면 위 경로 설정 대신 다음의 경로를 바꿔 실행한다.

```bash
CHAT_DB_PATH="/받은/DB파일의/실제경로.sqlite3"
ls -l "$CHAT_DB_PATH"
```

파일이 있으면 2단계로 간다. 없다면 C로 연습하거나 담당자에게 DB 사본을 받는다. 배포 DB와 로컬 DB는 별개이며 배포 기록이 로컬로 자동 복사되지 않는다.

### C. DB가 없으면 가상 데이터로 연습

SSH·API 키 없이 바로 연습하는 방법이다. 가상 계정 두 명과 대화 세 건을 별도 `data/practice.sqlite3`에 만든다. 실제 서비스의 데이터가 아니며 로그인 가능한 계정도 아니다. Python 3가 필요하고 외부 패키지 설치는 필요 없다.

아래 블록 전체를 실행한다. 같은 파일이 이미 있으면 덮어쓰지 않고 중단한다. 기존 연습 파일을 계속 사용하려면 생성 블록을 건너뛰고 다음 경로 설정부터 진행한다.

```bash
cd /Users/admin/Downloads/codyssey-ai-chatbot
python3 - <<'PY'
from pathlib import Path
from app.db import connect_db, init_db

path = Path("data/practice.sqlite3")
if path.exists():
    raise SystemExit("연습 DB가 이미 있습니다. 생성은 건너뛰고 경로 설정부터 진행하세요.")
init_db(path)
with connect_db(path) as connection:
    connection.executemany(
        "INSERT INTO users (id, username, password_hash) VALUES (?, ?, ?)",
        [(1, "practice_alice", "practice-only-not-login"),
         (2, "practice_bob", "practice-only-not-login")],
    )
    connection.executemany(
        "INSERT INTO chat_logs (user_id, question, answer, status, error_code) VALUES (?, ?, ?, ?, ?)",
        [(1, "리스트가 뭐야?", "여러 값을 순서대로 담는 자료형입니다.", "completed", None),
         (2, "튜플이 뭐야?", "값을 변경할 수 없는 시퀀스입니다.", "completed", None),
         (1, "예제 보여줘", None, "failed", "AI_TIMEOUT")],
    )
print("가상 데이터 3건 생성:", path.resolve())
PY
```

같은 터미널에서 다음을 실행하고 2단계로 간다.

```bash
CHAT_DB_PATH="$PWD/data/practice.sqlite3"
ls -l "$CHAT_DB_PATH"
```

## 2. SQLite를 읽기 전용으로 열기

```bash
sqlite3 --version
sqlite3 -readonly "$CHAT_DB_PATH"
```

`sqlite>`가 나오면 DB 안으로 들어온 상태다. 이후 SQL 블록을 입력한다. 파일 열기 오류는 1단계의 경로·권한을 확인한다. `CHAT_DB_PATH`는 같은 터미널에서 설정해야 한다.

macOS에는 SQLite CLI가 일반적으로 설치돼 있다. `command not found`라면 배포 담당자에게 설치를 요청하거나, Python 3.12 이상에서 `python3.12 -m sqlite3 "$CHAT_DB_PATH"`로 열 수 있다. Python 대체 CLI에는 위 읽기 전용 옵션이 적용되지 않으므로 아래 조회 명령만 실행한다.

## 3. DB 파일·테이블 확인

```sql
.databases
.tables
```

`.databases`에는 선택한 파일 경로, `.tables`에는 `users`, `chat_logs`가 보여야 한다. 테이블이 없으면 다른 DB일 수 있으므로 `.quit` 후 경로를 확인한다.

## 4. 컬럼과 외래 키 확인

```sql
.schema users
.schema chat_logs
PRAGMA foreign_key_list(chat_logs);
```

`users.id`는 사용자 기본 키, `chat_logs.id`는 대화 기본 키, `chat_logs.user_id`는 `users.id`를 참조하는 외래 키다. 최신 구조에는 `status`, `error_code`가 있다. 예전 배포 DB에는 없을 수 있으므로 6단계 기본 조회는 두 버전 모두에서 사용할 수 있다.

## 5. 출력 설정·사용자 목록 확인

```sql
.headers on
.mode line
SELECT id, username, created_at FROM users ORDER BY id;
```

C의 가상 DB라면 `practice_alice`, `practice_bob` 두 계정이 나온다. 확인할 아이디를 이 목록에서 고른다. 비밀번호 해시는 조회하지 않는다.

## 6. 전체 사용자의 대화 조회

```sql
SELECT c.id, u.username, c.question, c.answer, c.created_at
FROM chat_logs AS c
JOIN users AS u ON u.id = c.user_id
ORDER BY c.id DESC
LIMIT 20;
```

최근 20건이 나온다. 전체 행을 보려면 `LIMIT 20`을 제거한다. C에서는 세 건이다. `JOIN`은 대화의 사용자 번호를 회원 테이블과 연결해 아이디를 함께 보여준다.

4단계에서 상태 컬럼이 있는 것을 확인했다면 아래 명령으로 상태까지 조회한다.

```sql
SELECT c.id, u.username, c.question, c.answer, c.status, c.error_code, c.created_at
FROM chat_logs AS c
JOIN users AS u ON u.id = c.user_id
ORDER BY c.id DESC
LIMIT 20;
```

`pending`은 답변 대기, `completed`는 완료, `failed`는 실패다. 답변이 없으면 NULL이라 빈칸으로 표시될 수 있다. 예전 DB에서 `no such column`이 나오면 상태 컬럼 없는 기본 조회를 사용한다.

## 7. 특정 사용자만 조회·사용자별 개수 확인

아래 `practice_alice`를 5단계에서 확인한 실제 아이디(예: `suuu`)로 바꾼다. C는 그대로 실행한다.

```sql
SELECT c.id, c.question, c.answer, c.created_at
FROM chat_logs AS c
JOIN users AS u ON u.id = c.user_id
WHERE u.username = 'practice_alice'
ORDER BY c.id DESC;
```

C에서는 두 건이 나온다. 실제 DB에서 결과가 없으면 아이디 철자와 기록 존재 여부를 확인한다. 아이디에 작은따옴표가 있으면 SQL 문자열 안에서는 작은따옴표 두 개로 표현한다.

```sql
SELECT u.id, u.username, COUNT(c.id) AS chat_count
FROM users AS u
LEFT JOIN chat_logs AS c ON c.user_id = u.id
GROUP BY u.id, u.username
ORDER BY u.id;
```

C에서는 `practice_alice` 2건, `practice_bob` 1건이다. `LEFT JOIN` 덕분에 대화가 없는 사용자도 0건으로 표시한다.

## 8. 종료

```sql
.quit
```

`sqlite>` 대신 기존 터미널 프롬프트가 나오면 종료된 것이다. A에서 SSH로 접속했다면 서버 접속도 끝낼 경우에만 터미널에서 `exit`를 입력한다.

## DB 직접 접속 없이 본인 기록만 확인

사이트에 로그인한 같은 브라우저에서 사이트 주소 뒤에 `/api/me/chats`를 붙여 연다. JSON의 `items`에 본인 기록이 최신순으로 최대 50건 나온다. 전체 사용자 조회 API는 제공하지 않는다. 전체 기록은 위 절차처럼 권한 있는 DB 접근으로 확인한다.
