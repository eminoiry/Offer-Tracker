Task 2 — Restringir shutdown do WebUI a admin
Contexto: projeto "Offer Tracker". A tabela de ACL do README mostra que a rota de
shutdown do dashboard (POST /api/shutdown, que manda SIGTERM no processo) está liberada
para "usuário comum" também, bastando estar logado — igual /status e /post, que já são
admin-only.

Objetivo: restringir /api/shutdown para que só usuários cujo username esteja em
TELEGRAM_ADMIN_USERNAMES (ou equivalente de admin do WebUI, se for uma lista separada —
confira em config.py e web/auth.py qual é a fonte da verdade de "quem é admin" hoje)
consigam derrubar o processo.

Requisitos:
1. Localizar em web/routes.py a rota de shutdown e o decorator/dependency de auth
   atualmente usado (provavelmente algo que só checa "está logado", sem checar admin).
2. Criar (ou reaproveitar, se já existir para /status e /post) uma dependency
   require_admin que valida se o usuário da sessão é admin, e aplicá-la à rota de
   shutdown.
3. Se a rota de shutdown for chamada por um usuário não-admin, retornar HTTP 403 com
   mensagem clara, e logar a tentativa (usuário + timestamp) no sistema de logs existente
   (EventBus), já que é uma ação sensível.
4. Atualizar a tabela de ACL no README.md refletindo a mudança (WebUI shutdown vira
   "Admin apenas").
5. Adicionar um teste em tests/ cobrindo: (a) admin consegue chamar shutdown, (b) usuário
   comum recebe 403.
6. Não alterar nenhuma outra rota do dashboard nem a lógica dos adapters — escopo é só
   essa rota e a dependency de autorização.

Critério de aceite: usuário comum logado que tenta POST /api/shutdown recebe 403; admin
consegue derrubar o processo normalmente; teste novo passa junto com os 44 já existentes.