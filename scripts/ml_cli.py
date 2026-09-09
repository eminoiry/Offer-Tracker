"""Interactive menu for ML homelab tools: login, debug, push session.

Usage:
  python scripts/ml_cli.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent

sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(SCRIPTS_DIR))

from config import Settings, get_settings
from ml_debug import URL_PRESETS, resolve_url as resolve_debug_url
from ml_login import START_URLS, _resolve_start_url
from push_ml_session import validate_session_file

TITLE = "Offer Tracker — ML Toolkit"

MENU = """
1) Login / captcha (ml_login)      — salvar ml_session.json
2) Debug HTTP + browser (ml_debug)
3) Enviar sessão ao TV box (push_ml_session)
4) Fluxo completo: login → push
5) Status da sessão e config
0) Sair
"""


def build_login_argv(url_input: str) -> list[str]:
    resolved = _resolve_start_url(url_input.strip() or "affiliates")
    return ["--url", resolved]


def build_debug_argv(
    url_input: str,
    *,
    save_session: bool,
    no_http: bool,
    save_files: bool,
) -> list[str]:
    resolved = resolve_debug_url(url_input.strip())
    argv = ["--url", resolved]
    if save_session:
        argv.append("--save-session")
    if no_http:
        argv.append("--no-http")
    if not save_files:
        argv.append("--no-save")
    return argv


def build_push_argv(*, restart: bool, dry_run: bool) -> list[str]:
    argv: list[str] = []
    if restart:
        argv.append("--restart")
    if dry_run:
        argv.append("--dry-run")
    return argv


def run_script(script_name: str, argv: list[str]) -> int:
    script_path = SCRIPTS_DIR / script_name
    result = subprocess.run(
        [sys.executable, str(script_path), *argv],
        cwd=PROJECT_ROOT,
    )
    return int(result.returncode)


def prompt_yes_no(question: str, *, default: bool = False) -> bool:
    suffix = "[S/n]" if default else "[s/N]"
    raw = input(f"{question} {suffix}: ").strip().lower()
    if not raw:
        return default
    return raw in ("s", "sim", "y", "yes")


def prompt_line(question: str, default: str = "") -> str:
    if default:
        raw = input(f"{question} [{default}]: ").strip()
        return raw or default
    return input(f"{question}: ").strip()


def _session_status(settings: Settings) -> tuple[str, bool]:
    """Return (detail text, session_valid)."""
    path = settings.mercadolivre_session_path
    lines = [f"Sessão: {path}"]
    if not path.exists():
        lines.append("  Estado: arquivo não encontrado")
        return "\n".join(lines), False
    try:
        stats = validate_session_file(path)
        lines.append(
            f"  Estado: OK — {stats.cookie_count} cookies "
            f"({stats.ml_cookie_count} ML), {stats.size_bytes} bytes"
        )
        return "\n".join(lines), True
    except ValueError as exc:
        lines.append(f"  Estado: inválida — {exc}")
        return "\n".join(lines), False


def format_status(settings: Settings) -> str:
    session_block, session_ok = _session_status(settings)
    lines = [
        "",
        "── Status ──",
        session_block,
        "",
        "Servidor (push):",
        f"  ML_SERVER_HOST: {settings.ml_server_host or '(não configurado)'}",
        f"  ML_SERVER_USER: {settings.ml_server_user or '(não configurado)'}",
        f"  ML_SERVER_DATA_PATH: {settings.ml_server_data_path or '(não configurado)'}",
    ]
    push_ready = all(
        (
            settings.ml_server_host.strip(),
            settings.ml_server_user.strip(),
            settings.ml_server_data_path.strip(),
        )
    )
    lines.append("")
    if session_ok and push_ready:
        lines.append("Próximo passo: opção 3 (push) ou 4 (fluxo completo).")
    elif session_ok:
        lines.append("Próximo passo: configure ML_SERVER_* no .env e use opção 3.")
    else:
        lines.append("Próximo passo: opção 1 (login) para gerar/atualizar a sessão.")
    lines.append("")
    return "\n".join(lines)


def action_status(settings: Settings) -> None:
    print(format_status(settings))


def action_login() -> int:
    presets = ", ".join(sorted(START_URLS))
    print(f"\nPresets login: {presets}")
    print("Ou cole uma URL https://...")
    url_input = prompt_line("URL ou preset", default="affiliates")
    try:
        argv = build_login_argv(url_input)
    except SystemExit as exc:
        print(f"URL inválida: {exc}")
        return 1
    print(f"\nExecutando: ml_login.py {' '.join(argv)}\n")
    return run_script("ml_login.py", argv)


def action_debug() -> int:
    presets = ", ".join(sorted(URL_PRESETS))
    print(f"\nPresets debug: {presets}")
    print("Ou cole uma URL https://...")
    url_input = prompt_line("URL ou preset", default="product")
    save_session = prompt_yes_no("Salvar cookies no bot ao encerrar (--save-session)?")
    no_http = prompt_yes_no("Só browser, sem replay HTTP (--no-http)?")
    save_files = prompt_yes_no("Salvar artefatos em data/ml_debug/?", default=True)
    try:
        argv = build_debug_argv(
            url_input,
            save_session=save_session,
            no_http=no_http,
            save_files=save_files,
        )
    except SystemExit as exc:
        print(f"URL inválida: {exc}")
        return 1
    print(f"\nExecutando: ml_debug.py {' '.join(argv)}\n")
    return run_script("ml_debug.py", argv)


def action_push(settings: Settings) -> int:
    _, session_ok = _session_status(settings)
    if not session_ok:
        print("\nSessão inválida ou ausente. Use a opção 1 (login) primeiro.\n")
        return 1

    host = settings.ml_server_host.strip()
    user = settings.ml_server_user.strip()
    data_path = settings.ml_server_data_path.strip()
    if not host or not user or not data_path:
        print("\nML_SERVER_HOST, ML_SERVER_USER e ML_SERVER_DATA_PATH são obrigatórios no .env.\n")
        return 1

    print(f"\nDestino: {user}@{host}:{data_path.rstrip('/')}/ml_session.json")
    restart = prompt_yes_no("Reiniciar container após upload (--restart)?")
    dry_run = prompt_yes_no("Dry-run (só mostrar comando)?")

    argv = build_push_argv(restart=restart, dry_run=dry_run)
    print(f"\nExecutando: push_ml_session.py {' '.join(argv) or '(sem flags)'}\n")
    return run_script("push_ml_session.py", argv)


def action_wizard(settings: Settings) -> int:
    print("\n── Fluxo completo: login → push ──\n")
    code = action_login()
    if code != 0:
        print("\nLogin falhou ou foi cancelado. Push não será executado.\n")
        return code

    _, session_ok = _session_status(settings)
    if not session_ok:
        print("\nSessão ainda inválida após login. Verifique e tente o push manual (opção 3).\n")
        return 1

    if not prompt_yes_no("Enviar sessão ao TV box agora?", default=True):
        print("\nSessão salva localmente. Use a opção 3 quando quiser enviar.\n")
        return 0

    return action_push(settings)


def print_header() -> None:
    print()
    print("=" * len(TITLE))
    print(TITLE)
    print("=" * len(TITLE))


def main_menu_loop() -> int:
    settings = get_settings()
    while True:
        print_header()
        print(MENU)
        try:
            choice = input("Escolha: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nAté logo.")
            return 0

        if choice == "0":
            print("Até logo.")
            return 0
        if choice == "1":
            code = action_login()
        elif choice == "2":
            code = action_debug()
        elif choice == "3":
            code = action_push(settings)
        elif choice == "4":
            code = action_wizard(settings)
            settings = get_settings()
        elif choice == "5":
            action_status(settings)
            code = 0
        else:
            print("Opção inválida.")
            continue

        if choice in ("1", "2", "3", "4") and code != 0:
            print(f"\nComando terminou com código {code}.")

        if not prompt_yes_no("\nVoltar ao menu?", default=True):
            print("Até logo.")
            return 0


def main() -> int:
    try:
        return main_menu_loop()
    except KeyboardInterrupt:
        print("\nAté logo.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
