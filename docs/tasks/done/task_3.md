Task 3 — Proteger a sessão autenticada do Mercado Livre (ml_session.json)
Contexto: projeto "Offer Tracker". O arquivo data/ml_session.json guarda o storage_state
do Playwright com cookies de uma sessão logada no Mercado Livre — na prática é uma
credencial. Hoje não há garantia de que ele esteja fora do controle de versão, não há
permissão de arquivo restrita, e quando a sessão expira o scraper provavelmente falha
silenciosamente até alguém notar e rodar scripts/ml_login.py manualmente de novo.

Objetivo: tratar esse arquivo como segredo e avisar proativamente quando a sessão morrer.

Requisitos:
1. Confirmar que data/ml_session.json, data/webui_users.txt e data/.secret_key estão no
   .gitignore do projeto (criar o .gitignore se não existir, ou adicionar as entradas que
   faltarem). Não versionar nada dentro de data/.
2. Em scripts/ml_login.py, depois de salvar o storage_state, ajustar a permissão do
   arquivo para 600 (leitura/escrita só do dono) usando os.chmod — em sistemas Windows
   isso pode ser um no-op seguro, então trate a exceção sem quebrar o script.
3. No adapters/mercadolivre.py, identificar o ponto onde a navegação falha por sessão
   inválida/expirada (ex: redirecionamento pra tela de login do ML em vez do produto
   esperado, ou erro ao tentar interceptar o XHR de compartilhamento). Adicionar detecção
   explícita desse cenário (não deixar cair num erro genérico).
4. Quando a sessão expirada for detectada, disparar uma notificação para os admins via
   Telegram (reaproveitar o bot já existente em bot/telegram_bot.py — mandar mensagem
   direta pros usernames de TELEGRAM_ADMIN_USERNAMES) avisando que a sessão do ML expirou
   e que scripts/ml_login.py precisa ser rodado novamente. Isso deve acontecer no máximo
   uma vez por período razoável (ex: não notificar de novo a cada tentativa de scraping
   nos próximos X minutos — evitar spam), pode usar uma flag em memória simples no
   MonitorState existente.
5. Não alterar a lógica de extração de dados do produto (título, preço, imagem) nem o
   fluxo do Shopee adapter — escopo é autenticação/sessão do ML e proteção de arquivos
   sensíveis.

Critério de aceite: arquivos sensíveis fora do git e com permissão 600 onde suportado;
simular uma sessão inválida (ex: apagar/corromper ml_session.json de teste) resulta em
mensagem clara pros admins no Telegram, sem o processo travar ou falhar silenciosamente.