# Codyssey AI Chatbot 작업 지침

이 저장소는 FastAPI와 Jinja2를 사용하는 서버 렌더링 앱이다. 먼저 README와 docs/architecture.md, 선택한 역할의 docs/role-a.md 또는 docs/role-b.md를 읽는다. 두 역할을 한 에이전트 세션에서 동시에 구현하지 않는다.

| 역할 | 작업 범위 | 브랜치 |
|---|---|---|
| A | 인증, 세션·CSRF, SSR 폼·페이지, HTTP 라우트, 앱 조립과 배포 | feat/a-auth, feat/a-ssr, feat/a-deploy |
| B | 질문 검증, AI 클라이언트, 문맥, 대화 저장과 조회, 처리 로그 | feat/b-ai, feat/b-chat, feat/b-logs |

- A는 SSR에서 app.chat.wiring.get_chat_backend를 의존성으로 받는다. 테스트는 그 의존성만 교체할 수 있다. B는 HTML, 세션, 웹 라우터를 작성하지 않는다.
- B는 app/chat/wiring.py의 build_chat_backend(settings)를 구현한다. A만 app/main.py에서 앱 시작 시 이 팩터리를 호출해 app.state.chat_backend에 등록한다. 작동하는 설정을 연결해 재검증한다.
- app/chat/contracts.py, app/db.py, app/config.py, requirements.txt는 공용 파일이다. 계약을 바꿀 경우 팀원과 한 PR에서 합의한다.
- SQLite는 파라미터 바인딩으로 사용한다. 세션에서 확인한 사용자 ID만 조회·저장에 사용하고 AI 요청을 기다리는 동안 DB 연결을 잡고 있지 않는다.
- 모든 폼 POST의 CSRF를 확인한다. 비밀번호는 Argon2로 저장하고, Jinja2 자동 이스케이프를 유지한다.
- 실제 비밀값과 대화 내용을 서버 로그에 기록하지 않는다. 환경 변수 추가 시 .env.example과 README를 갱신한다.
- 각자 자신의 GitHub 계정에 연결된 Git 작성자 정보로 작업한다. 각 팀원은 변경 단위별 유의미한 커밋 10개 이상을 남긴다. 초기화용 커밋은 개인 할당량에서 제외한다.
- 기능 브랜치에서 PR을 올리고 상대의 리뷰를 받아 merge commit으로 합친다. 브랜치·PR·테스트 결과를 사실대로 보고한다. 외부 URL의 확인 결과와 실제 개인 기여는 통합 때 README에 적는다.
