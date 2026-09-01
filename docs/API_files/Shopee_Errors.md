# Shopee Affiliate Open API — Erros e troubleshooting

**Fonte:** `Shopee API Documentation.pdf`  
**Contexto geral:** [Shopee_Overview.md](Shopee_Overview.md)

---

## Códigos de erro (consolidado)

| Código | Descrição | Ação típica |
|--------|-----------|-------------|
| `11000` | BusinessError | Ver mensagem; parâmetros ou estado da conta |
| `11001` | ParamsError: `{reason}` | Corrigir variáveis GraphQL / tipos |
| `11002` | BindAccountError: `{reason}` | Vincular conta afiliado no portal Shopee |
| `10020` | InvalidSignature | Recalcular SHA256 (`APP_ID + timestamp + body + secret`) |
| `10020` | Your App has been disabled | App desabilitado no console Shopee |
| `10020` | RequestExpired | Timestamp fora da janela aceita |
| `10020` | InvalidTimestamp | Formato/valor de timestamp inválido |
| `10020` | InvalidCredential | `APP_ID` incorreto |
| `10020` | InvalidAuthorizationHeader | Header `Authorization` malformado |
| `10020` | UnsupportedAuthType | Usar `SHA256 Credential=...` |
| `10030` | Rate limit exceeded | Backoff; reduzir frequência (scheduler) |
| `10031` | access deny | Permissão insuficiente na operação |
| `10032` | invalid affiliate id | Affiliate ID inválido |
| `10033` | account is frozen | Conta congelada — suporte Shopee |
| `10034` | affiliate id in blacklist | Conta na blacklist |
| `10035` | Sem acesso à Open API Platform | Solicitar acesso via [formulário BR](https://help.shopee.com.br/portal/webform/bbce78695c364ba18c9cbceb74ec9091) |

**Nota:** vários erros distintos compartilham código `10020` no PDF; a mensagem no body GraphQL diferencia o caso.

---

## Diagnóstico rápido

```mermaid
flowchart TD
    req[POST graphql] --> auth{Auth OK?}
    auth -->|10020 signature| fixSign[Verificar body exato + timestamp + secret]
    auth -->|10035| requestAccess[Formulário acesso Open API]
    auth -->|10032-34| account[Conta afiliado / blacklist]
    auth -->|OK| biz{11000/11001?}
    biz -->|11001| params[Variáveis GraphQL]
    biz -->|11002| bind[Bind account portal]
    biz -->|10030| rate[Rate limit / backoff]
```

---

## Relação com o adapter (`adapters/shopee.py`)

| Situação observada | Causa provável |
|--------------------|----------------|
| `Shopee API credentials missing` (log local) | `SHOPEE_APP_ID` ou `SHOPEE_APP_SECRET` vazio no `.env` |
| `httpx raise_for_status` 401/403 | Assinatura ou credenciais — ver `10020` |
| `ValueError: Cannot extract Shopee item ID` | URL sem padrão reconhecido — ver `url_resolver.extract_shopee_item_id` |
| `nodes` vazio em `productOfferV2` | `itemId` inválido ou produto fora do programa de afiliados |
| Fallback `SCRAPER_NEEDS_AUTH` | Sem credenciais — deal com `affiliate_url` = URL original |

O adapter **não** implementa retry automático em rate limit (`10030`); falha na primeira exceção HTTP/GraphQL.

---

## scrollId (relatórios)

Erros de cursor expirado ao paginar `conversionReport` / `validatedReport`:

- `scrollId` válido por **~30 segundos** após emissão.
- Requisição **sem** `scrollId` deve esperar **> 30s** entre chamadas.
- Paginas 2+ **obrigam** `scrollId` da resposta anterior.

Detalhes: [Shopee_Reports.md](Shopee_Reports.md).

---

## Referências

- Auth: [Shopee_Overview.md](Shopee_Overview.md#autenticação-sha256)
- Ofertas: [Shopee_Offers.md](Shopee_Offers.md)
- PDF original: `docs/API_files/Shopee API Documentation.pdf`
