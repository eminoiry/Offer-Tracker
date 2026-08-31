Task 10 — Bot devolve o link do site em vez do link de afiliado cru
Contexto: projeto "Offer Tracker". Hoje, quando alguém manda um link de produto no bot do
Telegram, o fluxo resolve o link de afiliado e devolve/posta esse link diretamente. Com o
site novo (Fase 2), o objetivo de negócio é que o bot devolva o link da LP do SITE (ex:
https://seusite.pages.dev/oferta/<slug>) em vez do link de afiliado cru — assim, quando a
pessoa clica e depois vai comprar, o Referer HTTP registrado pelo marketplace é o seu
site, cumprindo a exigência de página pública de afiliado do Mercado Livre.

Objetivo: ajustar bot/telegram_bot.py pra devolver a URL do site como resultado principal,
com fallback seguro caso a sincronização com o site tenha falhado.

Requisitos:
1. Adicionar em config.py a variável SITE_BASE_URL (ex: https://seusite.pages.dev),
   documentar no .env.example.
2. No handler que processa um link recebido e no comando /post (ambos em
   bot/telegram_bot.py), depois de chamar o AffiliateRouter.resolve() (que agora, da Task
   9, já tenta sincronizar com o site e sinaliza se deu certo):
   - Se a sincronização deu certo: montar a URL como f"{SITE_BASE_URL}/oferta/{slug}" e
     usar essa URL na mensagem enviada/postada (texto e no botão inline "Comprar").
   - Se a sincronização falhou: usar o link de afiliado original como fallback (o
     comportamento de hoje), e incluir na mensagem enviada ao ADMIN (não no canal público)
     um aviso de que a sincronização com o site falhou pra essa oferta específica, incluindo
     o slug/link, pra você poder investigar depois. Não expor esse aviso técnico na
     mensagem do canal público de ofertas.
3. Atualizar a formatação da mensagem postada no canal (Formata mensagem: titulo, preco,
   desconto, marketplace) garantindo que o botão inline "Comprar" sempre aponte pra URL
   final decidida no passo anterior (site ou fallback).
4. Adicionar/ajustar testes em tests/ cobrindo: sincronização bem-sucedida resulta em URL
   do site na mensagem; sincronização falha resulta em fallback pro link de afiliado E
   dispara aviso pro admin (pode mockar o envio de mensagem do bot pra verificar que foi
   chamado com o conteúdo esperado).
5. Não alterar a lógica de extração de dados dos adapters nem o schema do SQLite/site sync
   — escopo é só a montagem da mensagem final e a decisão de qual URL usar.

Critério de aceite: mandar um link de produto real de teste (ou mockado) pro bot resulta
numa mensagem com o link do site (não o link de afiliado cru) quando tudo funciona; se a
sincronização falhar (simulável no teste), a mensagem pro canal usa o link de afiliado
como fallback e o admin recebe aviso separado; testes novos passam junto com os
existentes.