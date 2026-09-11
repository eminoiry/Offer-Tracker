"""Centralized help texts for Telegram bot commands."""

from __future__ import annotations

from core.bot_search import strip_flag_prefix

_BARE_HELP_TOKENS = frozenset({"help", "h"})


def _is_help_token(arg: str) -> bool:
    token = str(arg).strip()
    remainder = strip_flag_prefix(token)
    if remainder is not None:
        return remainder.lower() in _BARE_HELP_TOKENS
    return token.lower() in _BARE_HELP_TOKENS


def args_contain_help(args: list[str]) -> bool:
    """True if any arg is a help request (including bare 'help' without dashes)."""
    return any(_is_help_token(a) for a in args)


def args_are_only_help_meta(args: list[str]) -> bool:
    """True when every arg is solely a help token (e.g. /search_admin --help)."""
    if not args:
        return False
    return all(_is_help_token(a) for a in args)


def search_help(is_admin: bool) -> str:
    lines = [
        "Busca ofertas Shopee por termo ou link.",
        "",
        "Uso:",
        "/search <termo ou link Shopee>",
        "",
        "Exemplos:",
        "/search fone bluetooth",
        "/search https://shopee.com.br/...",
        "",
        "Retorna até 5 ofertas (uma mensagem cada) com link da LP do site.",
        "Use /help para ver todos os comandos.",
    ]
    if is_admin:
        lines.extend(
            [
                "",
                "Admin — busca avançada:",
                "/search_admin [flags] <termo ou link>",
                "/search_admin --help — lista de flags",
            ]
        )
    return "\n".join(lines)


def search_admin_help() -> str:
    return "\n".join(
        [
            "Busca Shopee com filtros opcionais (somente admin).",
            "",
            "Uso:",
            "/search_admin [flags] <termo ou link>",
            "",
            "Flags:",
            "  --sem-afiliado     preview com link Shopee; sem LP/SQLite",
            "  --sem-filtros      ignora thresholds do search_filters",
            "  --min-vendas=N     override de vendas mínimas",
            "  --min-nota=N       override de nota mínima",
            "  --max-preco=N      override de preço máximo",
            "  --min-desconto=N   override de desconto mínimo",
            "  --ordem=preco      ordena por preço (asc)",
            "  --ordem=score      ordena por score (padrão)",
            "",
            "Nota: flags precisam de -, -- ou — (Telegram pode trocar -- por travessão).",
            "",
            "Exemplos:",
            "/search_admin --sem-afiliado furadeira bosch",
            "/search_admin --min-vendas=0 --ordem=preco iphone",
            "/search_admin --sem-filtros torneira pex",
        ]
    )


def search_usage_short() -> str:
    return (
        "Uso: /search <termo ou link Shopee>\n"
        "Ex.: /search fone bluetooth\n"
        "Digite /search --help para mais detalhes."
    )


def search_admin_usage_short() -> str:
    return (
        "Uso: /search_admin [flags] <termo ou link>\n"
        "Digite /search_admin --help para ver todas as flags."
    )


def general_help(is_admin: bool) -> str:
    lines = [
        "Comandos disponíveis:",
        "",
        "Enviar link Shopee ou Mercado Livre — converte e gera LP do site",
        "/search <termo ou link Shopee> — até 5 ofertas com preview",
        "/search --help — detalhes da busca",
        "/help — este resumo",
    ]
    if is_admin:
        lines.extend(
            [
                "",
                "Admin:",
                "/post <url> — publica oferta no canal",
                "/search_admin [flags] <termo> — busca com filtros relaxados",
                "/search_admin --help — lista de flags",
                "/buscar_agora — busca automática Shopee (grade)",
                "/status — status do monitoramento",
            ]
        )
    return "\n".join(lines)


def start_message(is_admin: bool) -> str:
    if is_admin:
        return (
            "Offer Tracker Bot (Admin)\n\n"
            "Envie um link de produto ou use os comandos do bot.\n"
            "Use /help para ver comandos disponíveis."
        )
    return (
        "Offer Tracker Bot\n\n"
        "Envie um link de produto Shopee ou Mercado Livre.\n"
        "Use /help para ver comandos disponíveis."
    )
