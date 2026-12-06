import pytest


@pytest.fixture(autouse=True)
def _reset_block_switches():
    """다나와 · 에누리 차단 스위치(10분 건너뛰기)는 모듈 전역 상태라 테스트끼리 섞이지 않게 매번 끈다."""
    import app.services.danawa_search as d
    import app.services.enuri_search as e
    d._blocked.clear()
    e._blocked_at = 0.0
    yield
    d._blocked.clear()
    e._blocked_at = 0.0
