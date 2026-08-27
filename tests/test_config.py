"""Tests for config settings."""

from config import Settings


class TestProxyList:
    def test_empty_proxy_string(self):
        settings = Settings(scraper_proxies="")
        assert settings.proxy_list == []

    def test_single_proxy(self):
        settings = Settings(scraper_proxies="http://proxy1:8080")
        assert settings.proxy_list == ["http://proxy1:8080"]

    def test_multiple_proxies(self):
        settings = Settings(
            scraper_proxies="http://proxy1:8080,http://proxy2:8080,http://proxy3:8080"
        )
        assert len(settings.proxy_list) == 3

    def test_proxies_with_spaces(self):
        settings = Settings(scraper_proxies="http://proxy1:8080 , http://proxy2:8080")
        assert settings.proxy_list == ["http://proxy1:8080", "http://proxy2:8080"]

    def test_proxies_with_empty_entries(self):
        settings = Settings(scraper_proxies="http://proxy1:8080,,http://proxy2:8080,")
        assert settings.proxy_list == ["http://proxy1:8080", "http://proxy2:8080"]
