"""Shared fixtures: dispose SQLite engine, centralized test identifiers.

Identificadores de teste (TEST_ADMINS) sao valores FICTICIOS, padronizados em
um unico lugar para nao ficarem espalhados (e nunca conterem dados reais do
usuario). Nao leem o .env real.
"""

import pytest

from core.db import dispose_db
from web.auth import sign_session


class TestAdmins:
    """Valores ficticios de teste para validar autorizacao de admin."""

    admin_user = "admin_test"
    regular_user = "user_test"

    @classmethod
    def admin_session(cls) -> str:
        return sign_session(cls.admin_user)

    @classmethod
    def regular_session(cls) -> str:
        return sign_session(cls.regular_user)


TEST_ADMINS = TestAdmins


@pytest.fixture(autouse=True)
def _cleanup_db():
    yield
    dispose_db()

