# Shopee Affiliate Open API — Short link

**Fonte:** `Shopee API Documentation.pdf`  
**Visão geral:** [Shopee_Overview.md](Shopee_Overview.md) · **Erros:** [Shopee_Errors.md](Shopee_Errors.md)

---

## generateShortLink — GetShortLink

Converte URL de produto Shopee em link curto de afiliado.

**Mutation GraphQL:** `generateShortLink`  
**Result type:** `ShortLinkResult!`

### Uso no projeto

`adapters/shopee.py` chama quando `productOfferV2` não retorna `offerLink`:

```graphql
mutation GenerateShortLink($originUrl: String!) {
  generateShortLink(input: { originUrl: $originUrl }) {
    shortLink
  }
}
```

### Parâmetros (`input`)

| Campo | Tipo | Obrigatório | Descrição |
|-------|------|-------------|-----------|
| `originUrl` | String! | Sim | URL original do produto Shopee |
| `subIds` | [String] | Não | Sub-IDs (utm_content); até 5 valores |

Exemplo `originUrl`:

```text
https://shopee.com.br/Apple-Iphone-11-128GB-Local-Set-i.52377417.6309028319
```

Exemplo `subIds`: `["s1", "s2", "s3", "s4", "s5"]`

### Resposta

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `shortLink` | String! | URL curta de afiliado |

### Exemplo curl

```bash
curl -X POST 'https://open-api.affiliate.shopee.com.br/graphql' \
  -H 'Authorization: SHA256 Credential=APP_ID, Signature=..., Timestamp=...' \
  -H 'Content-Type: application/json' \
  --data-raw '{"query":"mutation { generateShortLink(input:{originUrl:\"https://shopee.com.br/...\", subIds:[\"s1\",\"s2\",\"s3\",\"s4\",\"s5\"]}) { shortLink } }"}'
```

### Notas

- Mesma autenticação SHA256 que queries — ver [Shopee_Overview.md](Shopee_Overview.md#autenticação-sha256).
- Domínios curtos comuns: `shope.ee`, `s.shopee.com.br` (já afiliados em `url_resolver`).
