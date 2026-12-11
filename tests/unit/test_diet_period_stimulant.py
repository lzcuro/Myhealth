from datetime import date

import pytest

from baymax.skills.diet.period import InvalidPeriod, resolve_period, rolling_period
from baymax.skills.diet.schema import Quantity
from baymax.skills.diet.stimulant import StimulantCatalog
from tests.conftest import rec

D = date(2026, 10, 14)


def test_tc01_rolling_week_includes_end():
    p = rolling_period(date(2026, 10, 15))
    assert (p.start, p.end, p.length) == (date(2026, 10, 9), date(2026, 10, 15), 7)


def test_period_errors_and_clipping():
    with pytest.raises(InvalidPeriod, match="invalid_range"):
        resolve_period(date(2026, 10, 10), date(2026, 10, 9), date(2026, 10, 15))
    with pytest.raises(InvalidPeriod, match="future_period"):
        resolve_period(date(2026, 10, 16), date(2026, 10, 20), date(2026, 10, 15))
    assert resolve_period(date(2026, 10, 10), date(2026, 10, 20), date(2026, 10, 15)).end == date(2026, 10, 15)


def test_tc03_two_cans_double(cfg):
    m = StimulantCatalog(cfg.catalog).extract(rec(D, title="에너지 드링크 A 250ml(브랜드A)", quantity=Quantity(2, "can")))
    assert m.match_status == "exact_match"
    assert m.compounds["caffeine"].amount_mg == 200 and m.compounds["taurine"].amount_mg == 2000


def test_tc04_same_brand_other_size_is_unknown(cfg):
    m = StimulantCatalog(cfg.catalog).extract(rec(D, title="에너지 드링크 A 355ml(브랜드A)", quantity=Quantity(1, "can")))
    assert m.match_status == "no_match" and m.compounds["caffeine"].amount_mg is None
    assert m.needs_user_clarification


def test_unit_mismatch_is_unknown(cfg):
    cat = StimulantCatalog(cfg.catalog)
    assert cat.extract(rec(D, title="에너지 드링크 A 250ml(브랜드A)", quantity=Quantity(250, "ml"))).match_status == "unit_mismatch"


def test_sdk_record_without_quantity_uses_confirmed_servings(cfg):
    cat = StimulantCatalog(cfg.catalog)
    m = cat.extract(rec(D, title="아메리카노 톨(카페B)"))
    assert m.compounds["caffeine"].amount_mg == 150 and m.compounds["caffeine"].status == "verified"
    assert m.compounds["taurine"].status == "unknown"  # 카탈로그에 없는 성분은 0이 아니라 unknown
    assert cat.extract(rec(D, title="아메리카노 톨 2잔(카페B)")).compounds["caffeine"].amount_mg == 300


def test_needs_check_product_is_not_used(cfg):
    m = StimulantCatalog(cfg.catalog).extract(rec(D, title="아메리카노(카페C)"))
    assert m.match_status == "product_not_verified" and m.compounds["caffeine"].amount_mg is None


def test_brand_only_match_is_suggestion_without_mg():
    from baymax.config import load_diet_config
    m = StimulantCatalog(load_diet_config().catalog).extract(rec(D, title="몬스터 에너지 파이프라인 펀치(몬스터)"))
    assert m.match_status == "no_match" and m.compounds["caffeine"].amount_mg is None
    assert "stim-monster-zero-sugar-473" in m.suggested_catalog_ids


def test_real_catalog_values_follow_document():
    from baymax.config import load_diet_config
    products = {p["catalog_id"]: p for p in load_diet_config().catalog["products"]}
    assert products["stim-mega-americano-710"]["compounds"]["caffeine"]["amount_mg_per_basis"] == 236
    assert products["stim-compose-americano-700"]["verification"]["status"] == "needs_check"
    # 삼성 헬스 식품명 연결은 사용자가 확인한 것만 있다
    for p in products.values():
        assert all(t.get("confirmed_by") == "user" for t in p["match_titles"]), p["catalog_id"]


def test_user_confirmed_titles_map_to_store_values():
    from baymax.config import load_diet_config
    cat = StimulantCatalog(load_diet_config().catalog)
    mega = cat.extract(rec(D, title="아이스아메리카노(메가커피)"))
    assert (mega.catalog_id, mega.compounds["caffeine"].amount_mg) == ("stim-mega-americano-710", 236)
    king = cat.extract(rec(D, title="더킹 제로(핫식스)"))
    assert (king.catalog_id, king.compounds["caffeine"].amount_mg) == ("stim-hot6-the-king-zero-355", 100)
    # 아이스피치 제로는 다른 제품이라 더킹 제로 기록과 연결되지 않는다
    assert king.catalog_id != "stim-hot6-the-king-icepeach-zero-355"


def test_candidate_keywords(cfg):
    cat = StimulantCatalog(cfg.catalog)
    assert cat.is_candidate("몬스터 에너지 제로 슈거(몬스터)")
    assert cat.is_candidate("카페라떼")
    assert not cat.is_candidate("공기밥")
    assert not cat.is_candidate("beef steak")  # "tea"는 단어 경계로만
