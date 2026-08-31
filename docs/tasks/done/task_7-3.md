Task 7.3 — Corrigir tratamento de erro silencioso e dead code (backend)
Contexto: projeto "Offer Tracker". A auditoria encontrou pontos onde exceções são
engolidas sem log (escondendo bugs reais de banco de dados) e um bloco de código morto
inalcançável.

Requisitos:
1. core/db.py — nas três funções `insert_offer`, `get_offer_by_slug`, `get_recent_offers`,
   os blocos `except Exception: return None` (ou `return []`) devem, antes de retornar,
   logar a exceção com detalhes suficientes pra debugar depois (usar o mesmo padrão de log
   usado no resto do projeto — provavelmente o EventBus ou o logging padrão do Python, veja
   o que já é convenção em outros módulos como adapters/mercadolivre.py). Não precisa
   re-lançar a exceção (o comportamento de "falha não quebra o fluxo do bot" deve ser
   mantido, é intencional), só parar de ser silencioso.
2. adapters/mercadolivre.py, método `_navigate_to_first_product` (por volta das linhas
   365-376): há dois blocos `except Exception as exc` consecutivos, sendo o segundo
   inalcançável (dead code copiado por engano). Remover o bloco duplicado, mantendo só um
   tratamento de exceção correto e funcional nesse método.
3. Revisar o método inteiro `_navigate_to_first_product` depois de remover o bloco morto,
   pra garantir que a lógica de tratamento de erro restante ainda faz sentido sozinha (não
   dependia de nenhum efeito colateral do bloco removido).
4. Rodar tests/test_mercadolivre_adapter.py depois da mudança pra garantir que nada
   relacionado a esse método quebrou.
5. Não alterar nenhuma outra lógica de negócio nesses arquivos além do que foi pedido
   aqui.

Critério de aceite: os três pontos de `db.py` agora logam a exceção antes de retornar
None/[]; `mercadolivre.py` não tem mais blocos `except` duplicados/inalcançáveis; todos os
testes existentes continuam passando.