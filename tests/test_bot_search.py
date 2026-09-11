"""Tests for core/bot_search.py — offline."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from core.bot_search import (
    AdminSearchFlags,
    BotSearchResult,
    derive_keyword_from_product_name,
    flags_to_rule_overrides,
    parse_admin_flags,
    persist_ranked_results,
    resolve_search_keyword,
    search_and_rank,
)
from core.models import DealData, SourceType
from core.offer_ranking import (
    REJECT_BLOCKED_KEYWORD,
    SearchFiltersConfig,
    SearchRuleOverrides,
    ShopeeSearchRules,
    DomesticShippingConfig,
    DiversityConfig,
    SchedulerPublishConfig,
    merge_search_rules,
    score_deal,
)


def _filters_config() -> SearchFiltersConfig:
    return SearchFiltersConfig(
        keywords=["fone"],
        shopee=ShopeeSearchRules(
            min_commission_rate=0.05,
            min_discount_percent=10,
            min_sales=100,
            min_rating=4.5,
            max_price=500,
            limit_per_page=50,
        ),
        blocked_keywords=["sexual"],
        international_markers=[],
        domestic_shipping=DomesticShippingConfig(),
        diversity=DiversityConfig(max_per_source_keyword=1, groups=()),
    )


def _candidate(**overrides) -> dict:
    base = {
        "itemId": "1",
        "productName": "Fone Bluetooth",
        "commissionRate": "0.08",
        "priceDiscountRate": 25,
        "sales": 500,
        "ratingStar": "4.8",
        "priceMin": "99.90",
        "productLink": "https://shopee.com.br/fone-i.1.1",
    }
    base.update(overrides)
    return base


class TestParseAdminFlags:
    def test_help_flag_not_treated_as_search_term(self):
        flags, terms = parse_admin_flags(["--help"])
        assert terms == []
        assert flags.sem_afiliado is False

    def test_parses_boolean_and_value_flags(self):
        flags, terms = parse_admin_flags(
            ["--sem-afiliado", "--min-vendas=0", "--ordem=preco", "iphone", "15"]
        )
        assert flags.sem_afiliado is True
        assert flags.min_vendas == 0
        assert flags.ordem == "preco"
        assert terms == ["iphone", "15"]

    def test_sem_filtros_flag(self):
        flags, terms = parse_admin_flags(["--sem-filtros", "torneira"])
        assert flags.sem_filtros is True
        assert terms == ["torneira"]

    def test_bare_flag_name_is_search_term(self):
        flags, terms = parse_admin_flags(["sem-afiliado", "furadeira"])
        assert flags.sem_afiliado is False
        assert terms == ["sem-afiliado", "furadeira"]

    def test_value_flag_with_space_separator(self):
        flags, terms = parse_admin_flags(["--min-vendas", "0", "iphone"])
        assert flags.min_vendas == 0
        assert terms == ["iphone"]

    def test_em_dash_prefix_from_telegram_autocorrect(self):
        flags, terms = parse_admin_flags(["—sem-filtros", "—min-vendas", "0", "torneira"])
        assert flags.sem_filtros is True
        assert flags.min_vendas == 0
        assert terms == ["torneira"]

    def test_em_dash_inline_value(self):
        flags, terms = parse_admin_flags(["—ordem=preco", "whey"])
        assert flags.ordem == "preco"
        assert terms == ["whey"]

    def test_bare_flag_equals_is_search_term(self):
        flags, terms = parse_admin_flags(["ordem=preco", "whey"])
        assert flags.ordem == "score"
        assert terms == ["ordem=preco", "whey"]

    def test_flags_never_leak_into_search_terms(self):
        flags, terms = parse_admin_flags(
            [
                "--sem-filtros",
                "--min-nota=0",
                "--ordem",
                "preco",
                "torneira pex",
            ]
        )
        assert flags.sem_filtros is True
        assert flags.min_nota == 0.0
        assert flags.ordem == "preco"
        assert terms == ["torneira pex"]
        assert not any(t.startswith("-") for t in terms)


class TestDeriveKeyword:
    def test_strips_stopwords(self):
        assert derive_keyword_from_product_name(
            "Fone de Ouvido Bluetooth JBL com Case"
        ) == "fone ouvido bluetooth jbl case"

    def test_short_name_uses_token(self):
        assert derive_keyword_from_product_name("AB") == "ab"


class TestMergeSearchRules:
    def test_disable_all_zeros_thresholds(self):
        base = ShopeeSearchRules(min_sales=100, max_price=500)
        merged = merge_search_rules(base, SearchRuleOverrides(disable_all=True))
        assert merged.min_sales == 0
        assert merged.max_price == 999_999.0

    def test_partial_override(self):
        base = ShopeeSearchRules(min_sales=100)
        merged = merge_search_rules(
            base, SearchRuleOverrides(min_sales=0, max_price=2000)
        )
        assert merged.min_sales == 0
        assert merged.max_price == 2000


class TestBlockedKeywordsSkipped:
    def test_score_deal_ignores_blocklist_when_disabled(self):
        rules = ShopeeSearchRules()
        blocked = ["sexual"]
        candidate = _candidate(productName="Produto Sexual Teste")
        score, reason = score_deal(
            candidate,
            rules,
            blocked,
            apply_blocked_keywords=False,
        )
        assert reason != REJECT_BLOCKED_KEYWORD
        assert score is not None


@pytest.mark.asyncio
async def test_resolve_search_keyword_from_shopee_link():
    shopee = MagicMock()
    shopee.can_handle.return_value = True
    shopee.get_deal_info = AsyncMock(
        return_value=MagicMock(title="Fone Bluetooth JBL Premium Edition")
    )

    keyword = await resolve_search_keyword(
        shopee, "https://shopee.com.br/fone-i.1.12345"
    )

    assert keyword == "fone bluetooth jbl premium edition"
    shopee.get_deal_info.assert_awaited_once()


@pytest.mark.asyncio
async def test_search_and_rank_returns_top_n():
    shopee = MagicMock()
    shopee.search_offers = AsyncMock(
        return_value=[
            _candidate(productName="A", commissionRate="0.06"),
            _candidate(productName="B", commissionRate="0.12", itemId="2"),
        ]
    )
    ranked, rejected = await search_and_rank(
        shopee,
        "fone",
        _filters_config(),
        max_results=1,
    )
    assert len(ranked) == 1
    assert ranked[0][0]["productName"] == "B"
    assert rejected >= 0


@pytest.mark.asyncio
async def test_persist_ranked_results_resolves_deals():
    router = MagicMock()
    deal = DealData(
        title="Fone",
        price=99.9,
        affiliate_url="https://shope.ee/x",
        source_url="https://shopee.com.br/fone-i.1.1",
        marketplace="shopee",
        source_type=SourceType.API,
        slug="fone-abc",
    )
    router.resolve = AsyncMock(return_value=deal)

    results = await persist_ranked_results(
        router,
        [(_candidate(), 10.0)],
        skip_affiliate=False,
    )

    router.resolve.assert_awaited_once_with(
        "https://shopee.com.br/fone-i.1.1",
        source="search",
    )
    assert len(results) == 1
    assert results[0].deal is deal


@pytest.mark.asyncio
async def test_persist_skips_resolve_when_sem_afiliado():
    router = MagicMock()
    router.resolve = AsyncMock()

    results = await persist_ranked_results(
        router,
        [(_candidate(), 5.0)],
        skip_affiliate=True,
    )

    router.resolve.assert_not_awaited()
    assert results[0].public_url == "https://shopee.com.br/fone-i.1.1"
    assert results[0].deal is None


class TestFlagsToOverrides:
    def test_sem_filtros_disables_all(self):
        overrides = flags_to_rule_overrides(AdminSearchFlags(sem_filtros=True))
        assert overrides.disable_all is True
