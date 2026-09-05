"""Push local ml_session.json to the homelab TV box via SSH (password prompt).

Official workflow after ml_login.py on the dev machine:
  python scripts/push_ml_session.py
  python scripts/push_ml_session.py --restart

Requires ML_SERVER_* in .env (dev machine only). Password is typed interactively.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import Settings, get_settings

REMOTE_SESSION_NAME = "ml_session.json"
SSH_OPTIONS = ("-o", "BatchMode=no")


@dataclass(frozen=True)
class SessionStats:
    cookie_count: int
    ml_cookie_count: int
    size_bytes: int


@dataclass(frozen=True)
class PushConfig:
    host: str
    user: str
    data_path: str
    compose_dir: str
    session_path: Path
    restart: bool
    dry_run: bool


def shell_quote(value: str) -> str:
    return "'" + value.replace("'", "'\"'\"'") + "'"


def remote_session_path(data_path: str) -> str:
    return f"{data_path.rstrip('/')}/{REMOTE_SESSION_NAME}"


def validate_session_file(session_path: Path) -> SessionStats:
    if not session_path.exists():
        raise ValueError(f"Arquivo de sessão não encontrado: {session_path}")
    if not session_path.is_file():
        raise ValueError(f"Caminho de sessão não é arquivo: {session_path}")

    raw = session_path.read_bytes()
    if not raw.strip():
        raise ValueError(f"Arquivo de sessão vazio: {session_path}")

    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"JSON inválido em {session_path}: {exc}") from exc

    cookies = payload.get("cookies") if isinstance(payload, dict) else None
    if not isinstance(cookies, list) or not cookies:
        raise ValueError(f"Nenhum cookie em {session_path}")

    ml_cookie_count = 0
    for entry in cookies:
        if not isinstance(entry, dict):
            continue
        domain = str(entry.get("domain", ""))
        name = entry.get("name")
        value = entry.get("value")
        if name and value is not None and "mercadolivre.com.br" in domain:
            ml_cookie_count += 1

    if ml_cookie_count == 0:
        raise ValueError(
            f"Nenhum cookie mercadolivre.com.br em {session_path} — "
            "rode ml_login.py antes de enviar"
        )

    return SessionStats(
        cookie_count=len(cookies),
        ml_cookie_count=ml_cookie_count,
        size_bytes=len(raw),
    )


def build_remote_command(
    data_path: str,
    *,
    restart: bool,
    compose_dir: str,
) -> str:
    target = shell_quote(remote_session_path(data_path))
    parts = [f"cat > {target}", f"chmod 600 {target}"]
    if restart:
        if not compose_dir.strip():
            raise ValueError(
                "ML_SERVER_COMPOSE_DIR é obrigatório com --restart "
                "(pasta do projeto no servidor)"
            )
        quoted_dir = shell_quote(compose_dir.strip())
        parts.append(
            f"cd {quoted_dir} && docker compose restart offer-tracker"
        )
    return " && ".join(parts)


def build_ssh_argv(user: str, host: str, remote_command: str) -> list[str]:
    return [
        "ssh",
        *SSH_OPTIONS,
        f"{user}@{host}",
        remote_command,
    ]


def resolve_push_config(args: argparse.Namespace, settings: Settings) -> PushConfig:
    host = (args.host or settings.ml_server_host).strip()
    user = (args.user or settings.ml_server_user).strip()
    data_path = (args.data_path or settings.ml_server_data_path).strip()
    compose_dir = (args.compose_dir or settings.ml_server_compose_dir).strip()
    session_path = Path(args.session or settings.mercadolivre_session_path)

    missing = [
        name
        for name, value in (
            ("ML_SERVER_HOST", host),
            ("ML_SERVER_USER", user),
            ("ML_SERVER_DATA_PATH", data_path),
        )
        if not value
    ]
    if missing:
        raise ValueError(
            "Configuração incompleta: "
            + ", ".join(missing)
            + ". Defina no .env ou passe --host/--user/--data-path."
        )

    return PushConfig(
        host=host,
        user=user,
        data_path=data_path,
        compose_dir=compose_dir,
        session_path=session_path,
        restart=bool(args.restart),
        dry_run=bool(args.dry_run),
    )


def run_push(config: PushConfig) -> int:
    stats = validate_session_file(config.session_path)
    remote_cmd = build_remote_command(
        config.data_path,
        restart=config.restart,
        compose_dir=config.compose_dir,
    )
    ssh_argv = build_ssh_argv(config.user, config.host, remote_cmd)
    destination = remote_session_path(config.data_path)

    print(f"Sessão local: {config.session_path}")
    print(
        f"Cookies: {stats.cookie_count} total, "
        f"{stats.ml_cookie_count} mercadolivre.com.br "
        f"({stats.size_bytes} bytes)"
    )
    print(f"Destino remoto: {config.user}@{config.host}:{destination}")
    if config.restart:
        print("Pós-upload: chmod 600 + docker compose restart offer-tracker")
    else:
        print("Pós-upload: chmod 600")

    if config.dry_run:
        print("\n[dry-run] Comando SSH:")
        print(" ".join(ssh_argv))
        print(f"[dry-run] stdin: conteúdo de {config.session_path}")
        return 0

    print("\nConectando via SSH — digite a senha SSH do TV box quando solicitado.")
    with config.session_path.open("rb") as stdin_file:
        result = subprocess.run(ssh_argv, stdin=stdin_file)

    if result.returncode != 0:
        print(
            f"\nFalha no upload (exit {result.returncode}). "
            "Verifique host, usuário, senha e caminhos.",
            file=sys.stderr,
        )
        return result.returncode

    print("\nSessão enviada com sucesso.")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Envia ml_session.json local para o TV box via SSH"
    )
    parser.add_argument(
        "--host",
        help="IP/host Tailscale do servidor (default: ML_SERVER_HOST no .env)",
    )
    parser.add_argument(
        "--user",
        help="Usuário SSH (default: ML_SERVER_USER no .env)",
    )
    parser.add_argument(
        "--data-path",
        help="Pasta data/ no servidor (default: ML_SERVER_DATA_PATH no .env)",
    )
    parser.add_argument(
        "--compose-dir",
        help="Pasta do projeto no servidor para --restart (ML_SERVER_COMPOSE_DIR)",
    )
    parser.add_argument(
        "--session",
        help="Arquivo local de sessão (default: MERCADOLIVRE_SESSION_PATH)",
    )
    parser.add_argument(
        "--restart",
        action="store_true",
        help="Reinicia o container offer-tracker após o upload",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Mostra o que faria sem conectar ao servidor",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    settings = get_settings()
    try:
        config = resolve_push_config(args, settings)
    except ValueError as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1

    try:
        return run_push(config)
    except ValueError as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
