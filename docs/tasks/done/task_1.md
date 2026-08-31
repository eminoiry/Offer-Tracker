Task 1 — Forçar troca de senha padrão no primeiro login
Contexto: projeto "Offer Tracker" (bot Telegram + dashboard FastAPI). O WebUI tem um
usuário padrão admin/admin123 documentado no README, criado por um script manual em
data/webui_users.txt (bcrypt). Isso é um risco: se alguém não trocar a senha, o dashboard
fica exposto com credencial conhecida.

Objetivo: eliminar a possibilidade de rodar o sistema com a senha padrão sem perceber.

Requisitos:
1. No startup do FastAPI (main.py, lifespan), se data/webui_users.txt não existir ou
   estiver vazio, gerar automaticamente um usuário "admin" com senha aleatória seguro
   (secrets.token_urlsafe, mínimo 16 caracteres) e imprimir essa senha UMA VEZ no log/
   stdout em destaque, deixando claro que é a senha inicial e deve ser trocada.
2. Adicionar um campo is_default_password (ou equivalente) no armazenamento de usuários
   (pode ser um arquivo separado data/.password_flags ou uma coluna, à sua escolha,
   mantendo compatibilidade com o formato atual de webui_users.txt).
3. Enquanto is_default_password for true para o usuário logado, toda rota do dashboard
   (exceto a própria tela de troca de senha) deve redirecionar para uma tela obrigatória
   de "trocar senha" antes de liberar qualquer outra ação.
4. Adicionar rota POST /change-password que: valida a senha atual, exige nova senha com
   no mínimo 8 caracteres, faz o hash com bcrypt (mesmo padrão já usado no projeto) e
   marca is_default_password como false.
5. Atualizar o README removendo a menção a "admin/admin123" como credencial fixa,
   substituindo pela explicação do novo fluxo (senha gerada no primeiro start).
6. Não alterar nada do fluxo do bot do Telegram nem dos adapters (shopee.py,
   mercadolivre.py) — escopo é só autenticação do WebUI (web/auth.py, web/routes.py,
   main.py, README.md).

Critério de aceite: rodar o sistema do zero (sem webui_users.txt) gera senha aleatória
no log, login com essa senha força a tela de troca antes de qualquer outra rota, e depois
da troca o fluxo normal do dashboard funciona sem restrição.