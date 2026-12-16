# EC2 운영 실습 가이드

명령은 AWS 콘솔의 **EC2 → codyssey-ai-chatbot → 연결 → EC2 Instance Connect**에서 열린 Linux 터미널에 입력한다. SSH로 접속한 터미널에서도 같은 명령을 쓸 수 있다.

## 1. 서버 운영 로그 검색

~~~bash
sudo journalctl -u codyssey-ai-chatbot -n 50 --no-pager
sudo journalctl -u codyssey-ai-chatbot -f
~~~

첫 명령은 최근 50줄을 보여준다. 두 번째 명령은 실시간으로 출력하며, `Ctrl+C`로 보기를 마친다.

최근 목록에서 필요한 로그가 밀렸다면 시간 범위를 지정한다. 아래는 2026년 12월 16일 **한국 시간 16시 1분**의 오류 실습을 찾는 예시다.

~~~bash
sudo journalctl -u codyssey-ai-chatbot --since "2026-12-16 07:01:00 UTC" --until "2026-12-16 07:02:00 UTC" --no-pager | grep -E 'ai_call_failure|status=failed|502 Bad Gateway'
~~~

| 찾을 항목 | 의미 |
| --- | --- |
| `request_received` / `ai_call_start` | 질문이 접수되고 AI 호출이 시작됐다. |
| `ai_call_success` / `ai_call_failure` | AI 호출 결과다. `latency_ms`는 호출에 걸린 시간이다. |
| `db_save_success` / `chat_status` | 기록 저장 결과 또는 상태 변경이다. |
| `POST /chat … 502 Bad Gateway` | 앱이 질문 제출에 반환한 HTTP 상태 코드다. |

같은 `request_id`로 한 요청의 처리 단계를 따라간다. `chat_id`가 찍히면 해당 DB 행을 찾을 수 있다. 실습에서 확인한 `AI_FAILURE`는 앱 오류 코드이고 `502`는 앱의 HTTP 응답이다.

## 2. SQLite 대화 기록 출력

배포 서버에서 확인한 SQLite 경로는 `/home/ec2-user/codyssey-ai-chatbot/data/chat.sqlite3`다. 배포 앱은 작업 디렉터리 기준의 상대 경로 `DATABASE_PATH=data/chat.sqlite3`를 사용한다. 실제 설정은 아래 명령으로 확인한다.

~~~bash
grep -E '^[[:space:]]*DATABASE_PATH[[:space:]]*=' /home/ec2-user/codyssey-ai-chatbot/.env
ls -l /home/ec2-user/codyssey-ai-chatbot/data/chat.sqlite3
~~~

`sqlite3` 명령이 없는 EC2에서도 Python 표준 라이브러리로 조회할 수 있다. 아래 `demo-user`를 시연 계정의 아이디로 바꾸고 블록 전체를 붙여 넣는다. 마지막 `PY`는 줄 맨 앞에 단독으로 둔다.

~~~bash
python3 - demo-user <<'PY'
import sqlite3
import sys
from contextlib import closing

db_uri = "file:/home/ec2-user/codyssey-ai-chatbot/data/chat.sqlite3?mode=ro"
with closing(sqlite3.connect(db_uri, uri=True)) as db:
    rows = db.execute("""
        SELECT c.id, c.created_at, c.status, c.question, c.answer
        FROM chat_logs AS c
        JOIN users AS u ON u.id = c.user_id
        WHERE u.username = ?
        ORDER BY c.id DESC
        LIMIT 20
    """, (sys.argv[1],)).fetchall()

    print(f"조회한 대화: {len(rows)}건")
    for chat_id, created_at, status, question, answer in rows:
        print(f"\n[{chat_id}] {created_at} | {status}")
        print(f"질문: {question}")
        print(f"답변: {answer or '(저장된 답변 없음)'}")
PY
~~~

`mode=ro`는 DB를 읽기 전용으로 연다. 브라우저에서는 로그인한 사용자가 `/chat`의 이전 대화 또는 `/api/me/chats`에서 본인 기록을 확인한다.

## 3. 챗봇 앱만 재시작

EC2 터미널에서 아래 명령을 실행한다. 앱이 시작하면서 저장된 `.env` 설정을 읽는다.

~~~bash
sudo systemctl restart codyssey-ai-chatbot
systemctl is-active codyssey-ai-chatbot
curl -fsS http://127.0.0.1:8000/health
~~~

`active`와 `{"status":"ok"}`를 확인한다. AI 키를 변경했다면 질문을 한 건 보내 실제 답변까지 확인한다.

## 4. EC2 재부팅과 접속 주소 확인

AWS 콘솔에서 챗봇 인스턴스를 선택한 뒤 **인스턴스 상태 → 인스턴스 재부팅**을 선택한다. 재부팅으로 터미널 연결이 끊기면 다시 연결한다. 서버가 돌아오면 두 서비스의 상태를 확인한다.

~~~bash
systemctl is-active codyssey-ai-chatbot codyssey-quick-tunnel
curl -fsS http://127.0.0.1:8000/health
~~~

Cloudflare Quick Tunnel이 새 주소를 발급했는지 이번 부팅 로그에서 확인한다. 결과 주소에 `/login`을 붙여 브라우저에서 연다.

~~~bash
sudo journalctl -b -u codyssey-quick-tunnel --no-pager | grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' | tail -1
~~~

## 5. 재부팅 후 운영 로그 영속성 검증

1. 재부팅 전에 확인할 로그의 시각, `request_id` 또는 HTTP 상태를 기록한다.
2. EC2를 재부팅하고 터미널에 다시 접속한다.
3. 부팅 목록에서 이전 부팅이 보이는지 확인하고, 이전 부팅 로그에서 같은 기록을 찾는다.

~~~bash
sudo journalctl --list-boots --no-pager
sudo journalctl -b -1 -u codyssey-ai-chatbot --no-pager | grep -F '502 Bad Gateway'
~~~

`-b -1`은 바로 이전 부팅이다. 실습에서는 EC2 재부팅 뒤 이전 부팅의 채팅 `502` 로그 4건을 다시 조회했다. 재부팅 전에도 `journalctl --directory=/var/log/journal`에서 해당 서비스 로그를 확인했다.
