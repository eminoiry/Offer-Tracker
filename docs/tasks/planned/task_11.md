Task 11 — ML: metadados e link afiliado via API + httpx (Playwright como fallback)
Contexto: projeto "Offer Tracker". O adapter do Mercado Livre (adapters/mercadolivre.py) usa
Playwright para tudo: abre a página do produto, extrai título/preço/imagem do DOM, localiza
o botão "Compartilhar", clica nele e intercepta a resposta da API interna de afiliados. Esse
fluxo funcionou por meses, mas o ML detectou o padrão e passou a exibir captcha com
frequência, bloqueando o scraping. Esta task adiciona dois atalhos via httpx que ficam na
frente do Playwright nas duas operações caras: extração de metadados e geração do link
afiliado. O Playwright continua intacto como fallback.

Dependência: adendos Task 10 concluídos. **Antes de:** Task 12 (scheduler) — ML estável
reduz captcha e carga de Playwright antes de buscas automáticas em volume.

Objetivo: implementar `_fetch_metadata_via_api` e `_create_affiliate_link_via_api` em
adapters/mercadolivre.py e refatorar `_get_deal_info_unlocked` para usá-los como caminho
principal, mantendo o comportamento existente como rede de segurança.

Requisitos:

1. Implementar o método privado `_fetch_metadata_via_api(self, url: str) -> dict | None`
   na classe MercadoLivreAdapter. Ele deve:
   a. Extrair o item ID do ML a partir da URL usando a regex r'MLB[\-]?(\d+)' (aplicada
      no caminho da URL, removendo hífens do match se presentes — ex: "MLB-45731856"
      vira "MLB45731856"). Se não encontrar nenhum ID, retornar None imediatamente com
      log de nível DEBUG.
   b. Fazer GET https://api.mercadolibre.com/items/{item_id} via httpx.AsyncClient
      sem autenticação (API pública), com timeout de 10 segundos.
   c. Da resposta JSON, extrair:
      - title: campo "title" (str)
      - price: campo "price" (float)
      - original_price: campo "original_price" (float ou None — ausente quando não há
        desconto)
      - image_url: primeiro elemento de "pictures" → campo "url" (ou None se a lista
        estiver vazia ou ausente)
      - available: campo "status" == "active" (bool)
   d. Retornar um dict com essas cinco chaves, ou None se a requisição falhar (status
      != 200, timeout, erro de rede) — sempre logar o erro antes de retornar None.

2. Implementar o método privado `_create_affiliate_link_via_api(self, url: str) -> str | None`
   na classe MercadoLivreAdapter. Ele deve:
   a. Verificar se o arquivo settings.mercadolivre_session_path existe. Se não existir,
      retornar None (sem log de erro — ausência de sessão é condição esperada).
   b. Ler o arquivo como JSON (formato Playwright storage_state: objeto com chave
      "cookies", que é uma lista de dicts com campos "name", "value", "domain", etc.).
      Filtrar apenas os cookies cujo "domain" contém "mercadolivre.com.br" e montar um
      dict simples {name: value} para passar ao httpx.
   c. Fazer POST https://www.mercadolivre.com.br/affiliate-program/api/v2/affiliates/createLink
      via httpx.AsyncClient com:
      - cookies=<dict construído acima>
      - headers: {"Content-Type": "application/json", "Accept": "application/json",
        "User-Agent": mesmo valor já usado em adapters/browser.py}
      - body JSON: {"urls": [url], "tag": settings.mercadolivre_affiliate_tag}
      - timeout: 10 segundos
   d. Da resposta JSON, extrair o link afiliado. A estrutura esperada pode variar —
      tentar os campos "short_url", e dentro de uma possível lista "links[0].short_url"
      ou "links[0].url". Retornar o primeiro valor não-nulo encontrado.
   e. Retornar None (com log de WARNING) se: status == 401 ou 403 (sessão inválida),
      status não-200, timeout, erro de parse. Em caso de 401/403, também acionar
      `self._handle_expired_session(url)` para notificar o admin (reutilizar a função
      existente).

3. Refatorar `_get_deal_info_unlocked` mantendo a abertura do Playwright, mas
   reorganizando em duas cadeias de fallback independentes:

   METADADOS:
     a. Tentar _fetch_metadata_via_api(clean_url) — se retornar dict com dados,
        usar diretamente (title, price, original_price, image_url, available).
     b. Se retornar None, extrair do DOM via Playwright como hoje (locators existentes
        para h1, preço, og:image). O page.goto() ainda precisa acontecer nesse fallback.

   LINK AFILIADO (após ter os metadados):
     a. Tentar _create_affiliate_link_via_api(clean_url) — se retornar str, usar.
     b. Se retornar None, tentar _extract_meli_la_via_api(page) — mantida intacta,
        sem nenhuma alteração em sua implementação.
     c. Se retornar None, usar _fallback_affiliate_url(url) como hoje.

   Atenção: se os metadados vieram da API pública (passo a do bloco METADADOS), o
   Playwright ainda precisa abrir a página se o link afiliado precisar do fallback
   _extract_meli_la_via_api (passo b do bloco LINK AFILIADO) — o page.goto() deve
   acontecer nesse caso. Se _create_affiliate_link_via_api tiver sucesso, a página
   não precisa ser aberta. Estruture o fluxo para adiar o goto() o máximo possível.

   O SourceType deve refletir o caminho percorrido:
   - API pública + createLink → SourceType.SCRAPER (já tem auth de afiliado)
   - API pública + meli.la via Playwright → SourceType.SCRAPER
   - API pública + fallback template → SourceType.SCRAPER_NEEDS_AUTH
   - DOM Playwright + qualquer caminho de afiliado → mesmo critério atual

4. Não alterar nenhuma das seguintes funções — elas devem permanecer exatamente como
   estão, apenas mudar de posição na cadeia de chamada:
   - _extract_meli_la_via_api
   - _fallback_affiliate_url
   - _is_on_login_page
   - _handle_expired_session
   - _follow_affiliate_redirect
   - _navigate_to_first_product

5. Não alterar config.py nem adicionar variáveis de ambiente. As configurações
   necessárias (mercadolivre_session_path, mercadolivre_affiliate_tag) já existem.
   httpx já é dependência do projeto (usado em adapters/url_resolver.py e
   adapters/shopee.py) — não adicionar ao requirements.txt.

6. Atualizar tests/test_mercadolivre_adapter.py adicionando cobertura dos novos
   caminhos. Os testes existentes devem continuar passando sem modificação. Adicionar:
   a. Teste de `_fetch_metadata_via_api` com resposta 200 bem-formada (mock httpx):
      verifica que title, price, original_price, image_url e available são extraídos
      corretamente.
   b. Teste de `_fetch_metadata_via_api` sem ID na URL: retorna None sem chamar httpx.
   c. Teste de `_fetch_metadata_via_api` com resposta 404 da API: retorna None.
   d. Teste de `_create_affiliate_link_via_api` com cookies válidos e resposta 200
      (mock httpx): retorna a URL do link afiliado.
   e. Teste de `_create_affiliate_link_via_api` com resposta 401: retorna None e chama
      _handle_expired_session (verificar que a notificação foi disparada).
   f. Teste de `_create_affiliate_link_via_api` sem arquivo de sessão: retorna None
      sem chamar httpx.
   g. Teste de integração do fluxo em `_get_deal_info_unlocked` com API de metadados
      sucesso + createLink sucesso: verifica que page.goto() NÃO é chamado.
   h. Teste de integração com API de metadados sucesso + createLink falha + meli.la
      via Playwright sucesso: verifica que page.goto() É chamado como fallback.
   Todos os testes devem ser offline (sem chamada de rede real) — usar unittest.mock
   ou pytest-mock para mockar httpx.AsyncClient.

Critério de aceite: `python -m pytest tests/ -v` passa integralmente sem nenhum teste
quebrado. Em execução real (sem mock), enviar uma URL de produto ML com ID no caminho
(padrão /p/MLB... ou produto.mercadolivre.com.br/MLB-...) produz no log do EventBus a
linha "ML metadata via API: <título>" sem abrir o Playwright para a página do produto;
se o ml_session.json estiver presente e válido, também produz "ML affiliate via
createLink: <url>" sem clicar no botão de compartilhar.
