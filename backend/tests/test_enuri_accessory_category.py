"""에누리 카테고리 이름의 부속품 칸도 소모품으로 거르는지.
실행: python -m pytest tests/test_enuri_accessory_category.py"""
from app.utils.danawa_category import is_accessory_category


def item(cats):
    return {"title": "x", "categories": cats}


def test_에누리_내솥_패킹_칸은_소모품():
    # 실제 에누리 결과: "쿠쿠전자 CRP-LHTR0610FW 내솥 + 패킹" → ["전기밥솥", "내솥/패킹"]
    assert is_accessory_category(item(["전기밥솥", "내솥/패킹"]))


def test_본품_칸은_소모품이_아니다():
    for cats in (["전기밥솥", "압력밥솥"], ["로봇청소기", "물걸레 로봇청소기"], ["청소기", "무선청소기"],
                 ["세탁기", "드럼세탁기"], ["드라이기", "헤어드라이기"], ["주방가전", "김치냉장고", "뚜껑형"]):
        assert not is_accessory_category(item(cats)), cats
