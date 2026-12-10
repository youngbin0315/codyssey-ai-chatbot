class ChatError(Exception):
    """A chat failure with a safe message and the existing web error fields."""

    # 오류 종류는 code로 구분하고, 화면에 전달할 문장과 기존 웹 연동용 상태 코드를 함께 보관한다.
    def __init__(self, code: str, message: str, status_code: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
