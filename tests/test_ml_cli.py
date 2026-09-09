"""Tests for scripts/ml_cli.py — offline, no Playwright/SSH."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from ml_cli import (
    build_debug_argv,
    build_login_argv,
    build_push_argv,
    format_status,
    run_script,
)
from config import Settings


class TestBuildLoginArgv:
    def test_default_affiliates_preset(self):
        argv = build_login_argv("affiliates")
        assert argv[0] == "--url"
        assert "afiliados" in argv[1] or "linkbuilder" in argv[1]

    def test_full_https_url(self):
        url = "https://www.mercadolivre.com.br/p/MLB123"
        argv = build_login_argv(url)
        assert argv == ["--url", url]

    def test_empty_uses_affiliates(self):
        argv = build_login_argv("")
        assert argv[0] == "--url"
        assert argv[1].startswith("https://")


class TestBuildDebugArgv:
    def test_product_preset(self):
        argv = build_debug_argv(
            "product",
            save_session=False,
            no_http=False,
            save_files=True,
        )
        assert "--url" in argv
        assert "/p/MLB" in argv[argv.index("--url") + 1]
        assert "--no-save" not in argv
        assert "--save-session" not in argv

    def test_flags(self):
        argv = build_debug_argv(
            "https://www.mercadolivre.com.br/p/MLB999",
            save_session=True,
            no_http=True,
            save_files=False,
        )
        assert "--save-session" in argv
        assert "--no-http" in argv
        assert "--no-save" in argv


class TestBuildPushArgv:
    def test_no_flags(self):
        assert build_push_argv(restart=False, dry_run=False) == []

    def test_restart_and_dry_run(self):
        argv = build_push_argv(restart=True, dry_run=True)
        assert argv == ["--restart", "--dry-run"]


class TestFormatStatus:
    def test_missing_session_suggests_login(self, tmp_path):
        session = tmp_path / "ml_session.json"
        settings = Settings(
            mercadolivre_session_path=session,
            ml_server_host="100.1.2.3",
            ml_server_user="root",
            ml_server_data_path="/app/data",
        )
        text = format_status(settings)
        assert "não encontrado" in text
        assert "opção 1" in text

    def test_valid_session_suggests_push(self, tmp_path):
        session = tmp_path / "ml_session.json"
        session.write_text(
            json.dumps(
                {
                    "cookies": [
                        {
                            "name": "ssid",
                            "value": "x",
                            "domain": ".mercadolivre.com.br",
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        settings = Settings(
            mercadolivre_session_path=session,
            ml_server_host="100.1.2.3",
            ml_server_user="root",
            ml_server_data_path="/app/data",
        )
        text = format_status(settings)
        assert "Estado: OK" in text
        assert "opção 3" in text


class TestRunScript:
    def test_invokes_subprocess_with_script_path(self):
        with patch("ml_cli.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0)
            code = run_script("ml_login.py", ["--url", "affiliates"])
        assert code == 0
        args = mock_run.call_args[0][0]
        assert args[-2] == "--url"
        assert "ml_login.py" in args[1]


class TestWizardFlow:
    def test_wizard_skips_push_when_login_fails(self):
        from ml_cli import action_wizard

        settings = MagicMock()
        with (
            patch("ml_cli.action_login", return_value=1) as mock_login,
            patch("ml_cli.action_push") as mock_push,
        ):
            code = action_wizard(settings)
        assert code == 1
        mock_login.assert_called_once()
        mock_push.assert_not_called()
