"""Tests for bot/help_texts.py."""

from bot.help_texts import (
    args_are_only_help_meta,
    args_contain_help,
    general_help,
    search_admin_help,
    search_help,
)


class TestArgsContainHelp:
    def test_detects_double_dash_help(self):
        assert args_contain_help(["--help"]) is True

    def test_detects_short_flag(self):
        assert args_contain_help(["-h"]) is True

    def test_detects_em_dash_help_from_telegram(self):
        assert args_contain_help(["—help"]) is True
        assert args_are_only_help_meta(["—help"]) is True

    def test_detects_bare_help_without_dashes(self):
        assert args_contain_help(["help"]) is True

    def test_false_for_normal_args(self):
        assert args_contain_help(["fone", "bluetooth"]) is False

    def test_only_help_meta(self):
        assert args_are_only_help_meta(["--help"]) is True
        assert args_are_only_help_meta(["help"]) is True
        assert args_are_only_help_meta(["--help", "fone"]) is False


class TestGeneralHelp:
    def test_user_does_not_see_admin_commands(self):
        text = general_help(False)
        assert "/search" in text
        assert "/buscar_agora" not in text
        assert "/search_admin" not in text

    def test_admin_sees_admin_commands(self):
        text = general_help(True)
        assert "/buscar_agora" in text
        assert "/search_admin" in text
        assert "/status" in text


class TestSearchHelp:
    def test_admin_sees_search_admin_reference(self):
        text = search_help(True)
        assert "/search_admin --help" in text

    def test_user_does_not_see_search_admin(self):
        text = search_help(False)
        assert "/search_admin" not in text


class TestSearchAdminHelp:
    def test_lists_all_flags(self):
        text = search_admin_help()
        assert "--sem-afiliado" in text
        assert "--sem-filtros" in text
        assert "--ordem=preco" in text
