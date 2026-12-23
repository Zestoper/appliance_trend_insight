"""조달청 나라장터쇼핑몰 제품: 실제 응답을 우리 상품 모양으로 바꾸기 · 업소용 거르기 · 검색 · 저장.
실행: python -m pytest tests/test_g2b_shop.py"""
import asyncio
import json
import os
from datetime import date
from pathlib import Path

os.environ.setdefault("JWT_SECRET", "test")

import httpx  # noqa: E402
import pytest  # noqa: E402

import app.services.g2b_shop as g  # noqa: E402
import app.services.naver_cache as nc  # noqa: E402
from app.routers import product_info, public_products  # noqa: E402

ROWS = json.loads((Path(__file__).parent / "fixtures" / "g2b_rows.json").read_text(encoding="utf-8"))
TODAY = "20261223"


@pytest.fixture
def items():
    return g.to_items(ROWS, today=TODAY)


@pytest.fixture
def stored(monkeypatch, items):
    """저장된 제품이 있는 상태 (DB 없이)."""
    groups = {"": [{**it, "until": "20991231"} for it in items]}
    monkeypatch.setattr(g, "_mem", (g.time.time(), {"at": "2026-12-23T03:30+09:00", "groups": groups}))


def by_model(items, model):
    return next((it for it in items if it["model"] == model), None)


def test_줄_하나를_상품으로(items):
    it = by_model(items, "FG24KN")
    assert it["title"] == "LG전자 세탁기 FG24KN" and it["brand"] == "LG전자" and it["category"] == "세탁기"
    assert it["price"] == 1300000 and it["priceKind"] == "contract"      # 최저가와 다른 가격이라는 표시
    assert it["image"].startswith("https://shop.g2b.go.kr/") and it["id"].startswith("g2b:")
    assert it["specs"]["capacity"] == "24kg" and it["specs"]["energy"] == "1등급"
    rows = dict(it["specs"]["groups"][0]["rows"])
    assert rows["원산지"] == "베트남" and rows["계약 기간"].endswith("일까지")


def test_화면_크기는_인치로(items):
    assert by_model(items, "KU43F6000FFXKR")["title"] == "삼성전자 TV 43인치 KU43F6000FFXKR"
    assert by_model(items, "100QNED86BK")["specs"]["capacity"] == "100인치"      # 모델명의 86이 아니라 실제 252cm
    assert g.tv_inches(125, "50NU850BGNA") == 50 and g.tv_inches(123.2, "LET4950KD") == 49


def test_해외_공장_이름은_브랜드로(items):
    assert by_model(items, "VR80F01ADG")["title"] == "삼성전자 로봇청소기 VR80F01ADG"
    assert by_model(items, "CRP-BR065FB")["brand"] == "쿠쿠"           # 만든 곳은 Topim · 계약 업체가 쿠쿠
    assert by_model(items, "HQ32TVHD") is None                         # 무슨 브랜드인지 알 수 없는 공장 이름


@pytest.mark.parametrize("model", [
    "SKK-TKW",          # 건조기 설치키트 (부품)
    "SR-7615",          # 업소용 건조기 330만원
    "43UT931C",         # 병원용 TV 489만원
    "KYC-12500",        # 산업용 이동식 에어컨
    "AP230CSPDHH1PP",   # 냉방 23kW 업소용
    "DSJ-N185",         # 하루 183L 산업용 제습기
    "GE-15PRM",         # 건물 청소용 청소기
    "LEFS-525R",        # 식당용 냉장고 505L
    "LEFD-1765R",       # 식당용 냉장고 1701L
    "Zium-om2402",      # 텔레비전 받침대
])
def test_집에서_쓰지_않는_것은_뺀다(items, model):
    assert by_model(items, model) is None


def test_같은_모델은_가장_싼_계약만(items):
    same = [it for it in items if it["model"] == "KR-CI3700N"]
    prices = [int(r["cntrctPrceAmt"]) for r in ROWS if "KR-CI3700N" in r["prdctSpecNm"]]
    assert len(prices) > 1 and len(same) == 1 and same[0]["price"] == min(prices)


def test_계약이_끝난_제품은_뺀다():
    assert g.to_items(ROWS, today="20990101") == []


def test_등급은_인증_칸이_없으면_에너지공단_것으로():
    row = next(r for r in ROWS if "RK80F49C1X" in r["prdctSpecNm"])
    assert "등급" not in (row.get("prodctCertList") or "")
    assert g.to_item(row)["specs"]["energy"] is None                       # 모르면 비워 둔다
    assert g.to_item(row, {"냉장고": {"RK80F49C1X": 2}})["specs"]["energy"] == "2등급"


def test_검색(items):
    def found(category="", q=""):
        return {it["model"] for it in g.match(items, category, q)}
    assert found("김치냉장고") == {"DDLP22ATWNS1", "RK80F49C1X", "RQ33DG71G1S9"}
    assert found("냉장고", "삼성") == {"RK80F49C1X", "RQ33DG71G1S9", "RS84DB5661CW", "RM70H91RMA"}
    assert found("LG 냉장고") == {"B315W11"}
    assert found("텔레비전") == found("TV") == {"KU43F6000FFXKR", "100QNED86BK"}
    assert found("엘지 세탁기") == {"FG24KN"}
    assert found("", "rk80f49c1x") == {"RK80F49C1X"}                       # 품목 없이 모델명만
    assert found("냉장고", "스탠드형 삼성전자") == {"RK80F49C1X", "RQ33DG71G1S9"}
    assert found("헤어드라이어") == set() and found("책상") == set()


def test_정렬(items):
    tv = g.match(items, "TV")
    assert [it["price"] for it in g.ordered(tv, "asc")] == sorted(it["price"] for it in tv)
    assert g.ordered(items)[0]["brand"] == "삼성전자"                       # 기본 순서는 많이 찾는 브랜드 먼저
    days = [it["registered"] for it in g.ordered(items, "date")]
    assert days == sorted(days, reverse=True)


def test_목록_주소(stored):
    def call(**kw):
        return asyncio.run(public_products.public_products(**{"category": "", "q": "", "page": 1, "display": 15, "sort": "sim", **kw}))
    got = call(category="냉장고", display=2)
    assert got["total"] == 6 and len(got["items"]) == 2 and got["updated_at"].startswith("2026-12-23")
    assert len(call(category="냉장고", display=2, page=3)["items"]) == 2
    assert call()["total"] == 0


def test_자료를_못_읽으면_빈_목록(monkeypatch):
    async def boom():
        raise RuntimeError("DB 연결 안 됨")
    monkeypatch.setattr(g, "all_items", boom)
    got = asyncio.run(public_products.public_products(category="TV", q="", page=1, display=15, sort="sim"))
    assert got["items"] == [] and got["total"] == 0


def test_상세_사양과_비슷한_제품은_조달청_것으로(stored, items, monkeypatch):
    async def no_search(**kw):
        raise AssertionError("판매처 상품과 섞으면 안 된다")
    monkeypatch.setattr("app.routers.naver.search_products", no_search)
    me = by_model(items, "RK80F49C1X")
    spec = asyncio.run(product_info.product_specs(title=me["title"], id=me["id"], variants=True))
    assert spec["found"] and spec["source"] == "g2b" and spec["specs"]["capacity"] == "487L"
    assert not asyncio.run(product_info.product_specs(title="없는 제품", id="g2b:0", variants=True))["found"]
    big = by_model(items, "RS84DB5661CW")
    near = asyncio.run(product_info.similar_products(title=big["title"], price=big["price"], category="냉장고",
                                                     id=big["id"], capacity="845L", kind=None))
    assert [it["model"] for it in near["items"]] == ["RM70H91RMA"]          # 901L · 용량과 가격이 가까운 것만


def test_상태_주소에_조달청_제품_수와_시각(stored, items, monkeypatch):
    async def last():
        return None
    monkeypatch.setattr("app.services.live_price.last_price_at", last)
    got = asyncio.run(product_info.price_status())
    assert got["public_products"] == len(items) and got["public_at"] == "2026-12-23T03:30+09:00"


def test_판매처에_없는_모델은_오류_대신_가격_없음(monkeypatch):
    from app.routers import naver

    async def none(**kw):
        raise RuntimeError("저장된 결과도 없음")
    monkeypatch.setattr(naver, "danawa_search_products", none)
    monkeypatch.setattr(naver, "NAVER_MAINTENANCE_MODE", True)
    assert asyncio.run(naver.get_best_price(query="LG전자 세탁기 FG24KN", category="세탁기", ref_price=0)) == {"available": False}


# ── 받아서 저장하기 ──────────────────────────────────────────────

def client_with(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def ok(rows, total=None):
    return httpx.Response(200, json={"response": {"header": {"resultCode": "00"},
                                                  "body": {"items": rows, "totalCount": total or len(rows)}}})


def test_1년씩_나눠_받고_다른_품목은_버린다(monkeypatch):
    monkeypatch.setattr(g, "_PAUSE", 0)
    asked = []

    def handler(req):
        asked.append((req.url.params["inqryBgnDate"], req.url.params["inqryEndDate"]))
        return ok([r for r in ROWS if "텔레비전" in r["dtilPrdctClsfcNoNm"]])
    rows = asyncio.run(g.fetch_rows(client_with(handler), "텔레비전", date(2026, 12, 23)))
    assert {r["dtilPrdctClsfcNoNm"] for r in rows} == {"텔레비전"}
    assert asked[0] == ("20251224", "20261223") and asked[1][1] == "20251223" and len(asked) == g.YEARS


def test_오류_문구에_인증키가_없다(monkeypatch):
    monkeypatch.setattr(g, "_PAUSE", 0)
    monkeypatch.setattr(g, "G2B_API_KEY", "secret-key-1234")

    def handler(req):
        return httpx.Response(200, json={"nkoneps.com.response.ResponseError":
                                         {"header": {"resultCode": "07", "resultMsg": "입력범위값 초과 에러"}}})
    with pytest.raises(g.G2bError) as e:
        asyncio.run(g.fetch_rows(client_with(handler), "텔레비전", date(2026, 12, 23)))
    assert "07" in str(e.value) and "secret-key-1234" not in str(e.value)


@pytest.fixture
def cache(monkeypatch):
    box = {}

    async def get(key):
        return box.get(key)

    async def put(key, data, ttl_hours=0):
        box[key] = data
    monkeypatch.setattr(nc, "get_db_cache_stale", get)
    monkeypatch.setattr(nc, "set_db_cache", put)
    monkeypatch.setattr(g, "_mem", None)
    monkeypatch.setattr(g, "G2B_API_KEY", "k")
    return box


def test_일부_품목이_실패하면_어제_것을_남긴다(monkeypatch, cache):
    old = {"id": "g2b:1", "until": "20991231", "category": "선풍기"}
    cache[g.CACHE_KEY] = {"at": "어제", "groups": {"선풍기": [old]}}

    async def fetch(client, detail, today):
        if detail == "선풍기":
            raise httpx.ConnectTimeout("")
        return [{**r, "cntrctEndDate": "20991231"} for r in ROWS if r["dtilPrdctClsfcNoNm"] == detail]
    monkeypatch.setattr(g, "fetch_rows", fetch)
    n = asyncio.run(g.refresh_products())
    saved = cache[g.CACHE_KEY]["groups"]
    assert n > 5 and saved["선풍기"] == [old] and saved["김치냉장고"]


def test_키가_없거나_전부_실패하면_오늘_다시_받는다(monkeypatch, cache):
    async def fail(client, detail, today):
        raise g.G2bError("HTTP 403")
    monkeypatch.setattr(g, "fetch_rows", fail)
    assert asyncio.run(g.refresh_products()) is False and g.CACHE_KEY not in cache
    monkeypatch.setattr(g, "G2B_API_KEY", "")
    assert asyncio.run(g.refresh_products()) is False
