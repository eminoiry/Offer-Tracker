"""Tests for scripts/push_ml_session.py — offline, no SSH."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from push_ml_session import (  # noqa: E402
    PushConfig,
    build_remote_command,
    build_ssh_argv,
    main,
    remote_session_path,
    resolve_push_config,
    run_push,
    validate_session_file,
)


def _write_session(path: Path, cookies: list[dict] | None = None) -> None:
    payload = {
        "cookies": cookies
        if cookies is not None
        else [
            {"name": "ssid", "value": "abc", "domain": ".mercadolivre.com.br"},
        ]
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


class TestValidateSessionFile:
    def test_valid_session(self, tmp_path):
        session = tmp_path / "ml_session.json"
        _write_session(session)
        stats = validate_session_file(session)
        assert stats.cookie_count == 1
        assert stats.ml_cookie_count == 1
        assert stats.size_bytes > 0

    def test_missing_file(self, tmp_path):
        with pytest.raises(ValueError, match="não encontrado"):
            validate_session_file(tmp_path / "missing.json")

    def test_empty_file(self, tmp_path):
        session = tmp_path / "ml_session.json"
        session.write_text("", encoding="utf-8")
        with pytest.raises(ValueError, match="vazio"):
            validate_session_file(session)

    def test_invalid_json(self, tmp_path):
        session = tmp_path / "ml_session.json"
        session.write_text("{not json", encoding="utf-8")
        with pytest.raises(ValueError, match="JSON inválido"):
            validate_session_file(session)

    def test_no_ml_cookies(self, tmp_path):
        session = tmp_path / "ml_session.json"
        _write_session(
            session,
            [{"name": "x", "value": "y", "domain": ".example.com"}],
        )
        with pytest.raises(ValueError, match="mercadolivre.com.br"):
            validate_session_file(session)


class TestBuildRemoteCommand:
    def test_upload_and_chmod_only(self):
        cmd = build_remote_command("/app/data", restart=False, compose_dir="")
        assert "cat > '/app/data/ml_session.json'" in cmd
        assert "chmod 600 '/app/data/ml_session.json'" in cmd
        assert "docker compose" not in cmd

    def test_restart_requires_compose_dir(self):
        with pytest.raises(ValueError, match="ML_SERVER_COMPOSE_DIR"):
            build_remote_command("/app/data", restart=True, compose_dir="")

    def test_restart_appends_docker(self):
        cmd = build_remote_command(
            "/app/data",
            restart=True,
            compose_dir="/home/offer/Offer-Tracker",
        )
        assert "docker compose restart offer-tracker" in cmd
        assert "cd '/home/offer/Offer-Tracker'" in cmd


class TestBuildSshArgv:
    def test_includes_batch_mode_no(self):
        argv = build_ssh_argv("root", "100.1.2.3", "cat > /tmp/x")
        assert argv[:3] == ["ssh", "-o", "BatchMode=no"]
        assert argv[3] == "root@100.1.2.3"
        assert argv[4] == "cat > /tmp/x"


class TestResolvePushConfig:
    def test_cli_overrides_settings(self):
        settings = MagicMock(
            ml_server_host="from-env",
            ml_server_user="env-user",
            ml_server_data_path="/env/data",
            ml_server_compose_dir="/env/project",
            mercadolivre_session_path=Path("data/ml_session.json"),
        )
        args = MagicMock(
            host="cli-host",
            user="cli-user",
            data_path="/cli/data",
            compose_dir="/cli/project",
            session=None,
            restart=True,
            dry_run=False,
        )
        config = resolve_push_config(args, settings)
        assert config.host == "cli-host"
        assert config.user == "cli-user"
        assert config.data_path == "/cli/data"
        assert config.compose_dir == "/cli/project"
        assert config.restart is True

    def test_missing_required_raises(self):
        settings = MagicMock(
            ml_server_host="",
            ml_server_user="",
            ml_server_data_path="",
            ml_server_compose_dir="",
            mercadolivre_session_path=Path("data/ml_session.json"),
        )
        args = MagicMock(
            host=None,
            user=None,
            data_path=None,
            compose_dir=None,
            session=None,
            restart=False,
            dry_run=False,
        )
        with pytest.raises(ValueError, match="Configuração incompleta"):
            resolve_push_config(args, settings)


class TestRunPush:
    def test_dry_run_does_not_invoke_ssh(self, tmp_path):
        session = tmp_path / "ml_session.json"
        _write_session(session)
        config = PushConfig(
            host="100.1.2.3",
            user="root",
            data_path="/app/data",
            compose_dir="",
            session_path=session,
            restart=False,
            dry_run=True,
        )
        with patch("push_ml_session.subprocess.run") as mock_run:
            code = run_push(config)
        assert code == 0
        mock_run.assert_not_called()

    def test_success_invokes_ssh_with_session_stdin(self, tmp_path):
        session = tmp_path / "ml_session.json"
        _write_session(session)
        config = PushConfig(
            host="100.1.2.3",
            user="root",
            data_path="/app/data",
            compose_dir="",
            session_path=session,
            restart=False,
            dry_run=False,
        )
        mock_result = MagicMock(returncode=0)
        with patch("push_ml_session.subprocess.run", return_value=mock_result) as mock_run:
            code = run_push(config)
        assert code == 0
        mock_run.assert_called_once()
        _, kwargs = mock_run.call_args
        assert kwargs["stdin"] is not None

    def test_ssh_failure_returns_exit_code(self, tmp_path):
        session = tmp_path / "ml_session.json"
        _write_session(session)
        config = PushConfig(
            host="100.1.2.3",
            user="root",
            data_path="/app/data",
            compose_dir="",
            session_path=session,
            restart=False,
            dry_run=False,
        )
        mock_result = MagicMock(returncode=255)
        with patch("push_ml_session.subprocess.run", return_value=mock_result):
            code = run_push(config)
        assert code == 255


class TestMain:
    def test_main_dry_run_success(self, tmp_path):
        session = tmp_path / "ml_session.json"
        _write_session(session)
        argv = [
            "--host",
            "100.1.2.3",
            "--user",
            "root",
            "--data-path",
            "/app/data",
            "--session",
            str(session),
            "--dry-run",
        ]
        with patch("push_ml_session.get_settings") as mock_settings:
            mock_settings.return_value = MagicMock(
                ml_server_host="",
                ml_server_user="",
                ml_server_data_path="",
                ml_server_compose_dir="",
                mercadolivre_session_path=session,
            )
            assert main(argv) == 0

    def test_main_invalid_session_returns_1(self, tmp_path):
        session = tmp_path / "ml_session.json"
        session.write_text("{}", encoding="utf-8")
        argv = [
            "--host",
            "100.1.2.3",
            "--user",
            "root",
            "--data-path",
            "/app/data",
            "--session",
            str(session),
        ]
        with patch("push_ml_session.get_settings") as mock_settings:
            mock_settings.return_value = MagicMock(
                ml_server_host="",
                ml_server_user="",
                ml_server_data_path="",
                ml_server_compose_dir="",
                mercadolivre_session_path=session,
            )
            assert main(argv) == 1


class TestRemoteSessionPath:
    def test_joins_data_dir(self):
        assert remote_session_path("/app/data") == "/app/data/ml_session.json"
        assert remote_session_path("/app/data/") == "/app/data/ml_session.json"
