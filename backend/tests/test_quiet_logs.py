"""Render 로그 정리 — 깨우기용 요청은 접근 로그에서 빼고 · 막힌 동안 같은 줄을 반복하지 않는지.
실행: python -m pytest tests/test_quiet_logs.py"""
import logging
import os

os.environ.setdefault("JWT_SECRET", "test")

from app.main import _QuietAccessLog  # noqa: E402
import app.services.enuri_search as e  # noqa: E402


def rec(method, path, status=200):
    return logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                             ("1.2.3.4:0", method, path, "1.1", status), None)


def test_깨우기_요청과_OPTIONS는_접근_로그에서_뺀다():
    f = _QuietAccessLog()
    assert not f.filter(rec("GET", "/"))
    assert not f.filter(rec("HEAD", "/"))
    assert not f.filter(rec("OPTIONS", "/api/naver/products"))
    assert f.filter(rec("GET", "/api/naver/products?query=x"))
    assert f.filter(rec("POST", "/"))


def test_에누리_쉬는_중_안내는_한_번만(capsys):
    e._mark_blocked("에누리 403")
    e._mark_blocked("에누리 403")
    e._mark_blocked("에누리 403")
    assert capsys.readouterr().out.count("10분 동안 쉼") == 1
