"""Tests for core/offer_ranking.py — offline."""

import json
from pathlib import Path

import pytest

from core.offer_ranking import (
    REJECT_BLOCKED_KEYWORD,
    REJECT_DIVERSITY_CLASS_LIMIT,
    REJECT_INTERNATIONAL_SELLER,
    REJECT_INTERNATIONAL_SHIPPING,
    REJECT_LOW_COMMISSION,
    REJECT_LOW_DISCOUNT,
    REJECT_LOW_SALES,
    REJECT_PRICE_OUT_OF_RANGE,
    DiversityConfig,
    DiversityGroup,
    ShopeeSearchRules,
    is_blocked_by_content,
    is_brazilian_local_offer,
    load_search_filters,
    rank_candidates,
    score_deal,
    select_diverse,
    select_top,
    select_winners_per_keyword,
)


def _good_candidate(**overrides) -> dict:
    base = {
        "itemId": "12345",
        "productName": "Fone Bluetooth Premium",
        "commissionRate": "0.08",
        "priceDiscountRate": 25,
        "sales": 500,
        "ratingStar": "4.8",
        "priceMin": "99.90",
        "productLink": "https://shopee.com.br/fone-i.1.12345",
        "offerLink": "https://shope.ee/abc",
    }
    base.update(overrides)
    return base


@pytest.fixture
def rules() -> ShopeeSearchRules:
    return ShopeeSearchRules(
        min_commission_rate=0.05,
        min_discount_percent=10,
        min_sales=100,
        min_rating=4.5,
        max_price=500,
    )


@pytest.fixture
def blocked() -> list[str]:
    return ["sexual", "vape", "adulto"]


class TestLoadSearchFilters:
    def test_valid_file(self, tmp_path: Path):
        path = tmp_path / "search_filters.json"
        path.write_text(
            json.dumps(
                {
                    "keywords": ["fone bluetooth"],
                    "shopee": {"min_commission_rate": 0.05, "sort_type": 5},
                    "blocked_keywords": ["vape"],
                    "max_offers_per_run": 10,
                    "dedup_hours": 24,
                }
            ),
            encoding="utf-8",
        )
        config = load_search_filters(path)
        assert config.keywords == ["fone bluetooth"]
        assert config.shopee.sort_type == 5
        assert config.blocked_keywords == ["vape"]
        assert config.max_offers_per_run == 10

    def test_missing_file_raises(self, tmp_path: Path):
        with pytest.raises(ValueError, match="not found"):
            load_search_filters(tmp_path / "missing.json")

    def test_invalid_json_raises(self, tmp_path: Path):
        path = tmp_path / "bad.json"
        path.write_text("{not json", encoding="utf-8")
        with pytest.raises(ValueError, match="Invalid JSON"):
            load_search_filters(path)

    def test_empty_keywords_raises(self, tmp_path: Path):
        path = tmp_path / "empty.json"
        path.write_text(
            json.dumps({"keywords": [], "shopee": {}}),
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="search terms"):
            load_search_filters(path)

    def test_keywords_from_diversity_groups_only(self, tmp_path: Path):
        path = tmp_path / "search_filters.json"
        path.write_text(
            json.dumps(
                {
                    "shopee": {"min_commission_rate": 0.05},
                    "diversity": {
                        "groups": [
                            {
                                "id": "suplementos",
                                "keywords": ["creatina", "whey", "vitaminas"],
                                "max_offers": 1,
                            },
                            {
                                "id": "eletronicos",
                                "keywords": ["fone bluetooth"],
                                "max_offers": 2,
                            },
                        ],
                    },
                }
            ),
            encoding="utf-8",
        )
        config = load_search_filters(path)
        assert config.keywords == ["creatina", "whey", "vitaminas", "fone bluetooth"]
        assert config.diversity.keyword_to_group["whey"] == "suplementos"


class TestBlockedKeywords:
    def test_blocked_term_case_insensitive(self, blocked):
        assert is_blocked_by_content("Produto SEXUAL Importado", blocked)

    def test_clean_product_passes(self, blocked):
        assert not is_blocked_by_content("Fone Bluetooth JBL", blocked)

    def test_score_rejects_blocked(self, rules, blocked):
        candidate = _good_candidate(productName="Brinquedo Sexual Adulto")
        score, reason = score_deal(candidate, rules, blocked)
        assert score is None
        assert reason == REJECT_BLOCKED_KEYWORD

    def test_score_skips_blocked_when_disabled(self, rules, blocked):
        candidate = _good_candidate(productName="Brinquedo Sexual Adulto")
        score, reason = score_deal(
            candidate, rules, blocked, apply_blocked_keywords=False
        )
        assert reason != REJECT_BLOCKED_KEYWORD
        assert score is not None


class TestHardFilters:
    def test_low_commission(self, rules, blocked):
        score, reason = score_deal(
            _good_candidate(commissionRate="0.01"), rules, blocked
        )
        assert score is None
        assert reason == REJECT_LOW_COMMISSION

    def test_low_discount(self, rules, blocked):
        score, reason = score_deal(
            _good_candidate(priceDiscountRate=5), rules, blocked
        )
        assert score is None
        assert reason == REJECT_LOW_DISCOUNT

    def test_low_sales(self, rules, blocked):
        score, reason = score_deal(_good_candidate(sales=10), rules, blocked)
        assert score is None
        assert reason == REJECT_LOW_SALES

    def test_price_too_high(self, rules, blocked):
        score, reason = score_deal(
            _good_candidate(priceMin="999.00"), rules, blocked
        )
        assert score is None
        assert reason == REJECT_PRICE_OUT_OF_RANGE


class TestScoreAndSelectTop:
    def test_good_candidate_gets_score(self, rules, blocked):
        score, reason = score_deal(_good_candidate(), rules, blocked)
        assert reason is None
        assert score is not None
        assert score > 0

    def test_select_top_orders_by_score(self, rules, blocked):
        low = _good_candidate(productName="Fone A", commissionRate="0.06")
        high = _good_candidate(productName="Fone B", commissionRate="0.12")
        top = select_top([low, high], rules, blocked, max_n=1)
        assert len(top) == 1
        assert top[0]["productName"] == "Fone B"

    def test_rank_candidates_splits_accepted_rejected(self, rules, blocked):
        good = _good_candidate()
        bad = _good_candidate(productName="Item com Vape", commissionRate="0.08")
        accepted, rejected = rank_candidates([good, bad], rules, blocked, max_n=5)
        assert len(accepted) == 1
        assert len(rejected) == 1
        assert rejected[0][1] == REJECT_BLOCKED_KEYWORD


class TestInternationalFilter:
    def test_rejects_international_title(self, rules, blocked):
        candidate = _good_candidate(productName="Produto Shopee Internacional Premium")
        score, reason = score_deal(
            candidate,
            rules,
            blocked,
            international_markers=["shopee internacional"],
        )
        assert score is None
        assert reason == REJECT_INTERNATIONAL_SELLER

    def test_rejects_non_br_link(self, rules, blocked):
        candidate = _good_candidate(
            productLink="https://shopee.sg/product/1",
        )
        assert not is_brazilian_local_offer(
            candidate, international_markers=["shopee internacional"]
        )

    def test_local_br_passes(self, rules, blocked):
        candidate = _good_candidate(
            productName="Fone Bluetooth",
            shopName="Loja Brasil Oficial",
        )
        assert is_brazilian_local_offer(
            candidate, international_markers=["shopee internacional"]
        )

    def test_cb_option_one_rejects_without_title_marker(self, rules, blocked):
        candidate = _good_candidate(
            productName="Creatina Monohidratada 300g",
            shopName="Loja Fitness",
            cb_option=1,
        )
        score, reason = score_deal(
            candidate,
            rules,
            blocked,
            international_markers=["shopee internacional"],
        )
        assert score is None
        assert reason == REJECT_INTERNATIONAL_SHIPPING

    def test_cb_option_zero_passes_without_title_marker(self, rules, blocked):
        candidate = _good_candidate(
            productName="Creatina Monohidratada 300g",
            cb_option=0,
        )
        score, reason = score_deal(
            candidate,
            rules,
            blocked,
            international_markers=["shopee internacional"],
        )
        assert score is not None
        assert reason is None

    def test_shop_location_international_rejects(self, rules, blocked):
        candidate = _good_candidate(
            productName="Fone Bluetooth",
            shop_location="Overseas",
        )
        score, reason = score_deal(candidate, rules, blocked, international_markers=[])
        assert score is None
        assert reason == REJECT_INTERNATIONAL_SHIPPING

    def test_api_failure_falls_back_to_markers(self, rules, blocked):
        candidate = _good_candidate(
            productName="Produto Shopee Internacional",
        )
        score, reason = score_deal(
            candidate,
            rules,
            blocked,
            international_markers=["shopee internacional"],
            fallback_to_markers=True,
        )
        assert score is None
        assert reason == REJECT_INTERNATIONAL_SELLER

    def test_api_failure_clean_title_passes(self, rules, blocked):
        candidate = _good_candidate(productName="Fone Bluetooth Nacional")
        score, reason = score_deal(
            candidate,
            rules,
            blocked,
            international_markers=["shopee internacional"],
            fallback_to_markers=True,
        )
        assert score is not None


class TestDiversity:
    @pytest.fixture
    def diversity_config(self) -> DiversityConfig:
        return DiversityConfig(
            max_per_source_keyword=1,
            groups=(
                DiversityGroup(id="suplementos", keywords=("creatina",), max_offers=1),
                DiversityGroup(
                    id="beleza",
                    keywords=("shampoo", "creme hidratante", "perfume"),
                    max_offers=3,
                ),
            ),
            keyword_to_group={
                "creatina": "suplementos",
                "shampoo": "beleza",
                "creme hidratante": "beleza",
                "perfume": "beleza",
            },
            group_max={"suplementos": 1, "beleza": 3},
        )

    def test_select_diverse_limits_beleza_to_three(self, diversity_config):
        winners = [
            (
                _good_candidate(
                    productName="Shampoo Top",
                    commissionRate="0.12",
                    itemId="b1",
                    productLink="https://shopee.com.br/b1-i.1.1",
                ),
                25.0,
                "shampoo",
            ),
            (
                _good_candidate(
                    productName="Creme 1",
                    commissionRate="0.11",
                    itemId="b2",
                    productLink="https://shopee.com.br/b2-i.1.2",
                ),
                24.0,
                "creme hidratante",
            ),
            (
                _good_candidate(
                    productName="Creme 2",
                    commissionRate="0.10",
                    itemId="b3",
                    productLink="https://shopee.com.br/b3-i.1.3",
                ),
                23.0,
                "creme hidratante",
            ),
            (
                _good_candidate(
                    productName="Perfume X",
                    commissionRate="0.09",
                    itemId="b4",
                    productLink="https://shopee.com.br/b4-i.1.4",
                ),
                22.0,
                "perfume",
            ),
            (
                _good_candidate(
                    productName="Creme 3",
                    commissionRate="0.08",
                    itemId="b5",
                    productLink="https://shopee.com.br/b5-i.1.5",
                ),
                21.0,
                "creme hidratante",
            ),
        ]

        selected, rejected = select_diverse(winners, diversity_config, max_offers=15)
        beleza_count = sum(
            1 for _c, _s, kw in selected if kw in ("shampoo", "creme hidratante", "perfume")
        )
        assert beleza_count == 3
        assert len(rejected) == 2
        assert all(r == REJECT_DIVERSITY_CLASS_LIMIT for _c, r in rejected)

    def test_select_diverse_only_one_suplemento(self, diversity_config, rules, blocked):
        creatinas = [
            (
                _good_candidate(
                    productName=f"Creatina {i}",
                    itemId=str(i),
                    productLink=f"https://shopee.com.br/creatina-i.1.{i}",
                    commissionRate="0.15",
                ),
                30.0 - i,
                "creatina",
            )
            for i in range(4)
        ]
        selected, _rejected = select_diverse(creatinas, diversity_config, max_offers=15)
        assert len(selected) == 1
        assert selected[0][2] == "creatina"

    def test_select_diverse_round_robin_includes_other_group(self):
        diversity_config = DiversityConfig(
            max_per_source_keyword=3,
            groups=(
                DiversityGroup(
                    id="beleza",
                    keywords=("shampoo", "creme hidratante", "perfume"),
                    max_offers=3,
                ),
                DiversityGroup(id="cozinha", keywords=("air fryer",), max_offers=3),
            ),
            keyword_to_group={
                "shampoo": "beleza",
                "creme hidratante": "beleza",
                "perfume": "beleza",
                "air fryer": "cozinha",
            },
            group_max={"beleza": 3, "cozinha": 3},
        )
        winners = [
            (
                _good_candidate(
                    productName=f"Beleza {i}",
                    itemId=f"bel{i}",
                    productLink=f"https://shopee.com.br/bel{i}-i.1.{i}",
                ),
                50.0 - i,
                "shampoo",
            )
            for i in range(5)
        ]
        winners.append(
            (
                _good_candidate(
                    productName="Air Fryer Barato",
                    itemId="coz1",
                    productLink="https://shopee.com.br/coz1-i.1.1",
                ),
                10.0,
                "air fryer",
            )
        )

        selected, _rejected = select_diverse(winners, diversity_config, max_offers=4)
        keywords = [kw for _c, _s, kw in selected]

        assert "air fryer" in keywords
        assert len(selected) == 4

    def test_winners_per_keyword_takes_best_only(self, rules, blocked):
        by_kw = {
            "creatina": [
                _good_candidate(productName="Creatina A", commissionRate="0.06"),
                _good_candidate(productName="Creatina B", commissionRate="0.12"),
            ]
        }
        winners, _rej = select_winners_per_keyword(
            by_kw, rules, blocked, international_markers=[], max_per_keyword=1
        )
        assert len(winners) == 1
        assert winners[0][0]["productName"] == "Creatina B"
