"""Ponte de captura — pareamento efêmero extensão ⇄ dashboard.

Modelo de dispositivo (igual parear WhatsApp Web / Chromecast): uma SESSÃO liga
uma instância da extensão a um slot (dono, casa, parceiro) por um código curto.

Fluxo:
  1. Dashboard chama `criar_sessao` → devolve um `codigo` legível (copiado p/ o
     usuário) e um `sessao_id` secreto (o dashboard faz poll com ele).
  2. Extensão chama `conectar(codigo)` → recebe um `token_ext` longo (usado só
     para enviar capturas; o código curto sozinho não envia nada).
  3. Extensão manda prints/texto via `adicionar_captura` (autenticada pelo token).
  4. Dashboard faz poll e `drenar_capturas` injeta na área de colar.

Persistência (s459, auditoria de 17/11 — SERVIDOR P3, EXTENSÃO A1, ESCALA A6, TRAVAS A6).
Até a s458 o registro vivia SÓ em memória, e "reinício derruba as pontes, o usuário só
reconecta" era aceito como efêmero. Medido: com até 12 deploys por dia, todo mundo era
desconectado várias vezes por dia, e o que estava na fila sumia depois de a extensão já ter
mostrado "Bilhetes enviados ✓" e apagado a própria cópia. Agora:
  · a sessão é gravada em `captura_sessao` (token só como hash) e a memória é um atalho;
    quem não está na memória (processo novo) é procurado no banco;
  · a fila mora em `captura_fila`; o dashboard que CONFIRMA (`ack`) só perde a captura
    depois de confirmar; o que não confirma (aba antiga, sem o código novo) mantém a
    entrega única de antes, para não receber a mesma captura duas vezes;
  · se o banco falhar, tudo cai no comportamento antigo, em memória, e o log diz.
"""
import hashlib
import logging
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

logger = logging.getLogger("scanner")

# Alfabeto sem caracteres ambíguos (0/O, 1/I/L) — o código é digitado/colado à mão.
_CODIGO_ALFABETO = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_CODIGO_LEN = 8                     # 8 chars de 31 símbolos ≈ 8.5e11 combinações

SESSAO_TTL = 6 * 60 * 60           # sessão viva por até 6h sem atividade
CODIGO_TTL = 15 * 60               # código válido p/ CONECTAR por 15 min
MAX_CAPTURAS = 60                  # fila máxima por sessão (anti-OOM)
MAX_SESSOES = 300                  # teto global de sessões vivas

# Modo de captura por casa. Betano, Superbet, Bet365, BETesporte, Betfair e Pinnacle = texto
# (robô); Pinnacle: o robô lê a RESPOSTA da API POST /member-service/v2/wager-filter (array
# posicional convertido em objeto pelo pn_inject: id, odd, stake, status, datas, seleção,
# pernas) e RE-EMITE a busca das duas abas (Decidido + Não decidido) — abertas e encerradas
# numa rodada, sem OCR e sem trocar aba na tela.
# o resto = print (moldura + Snap). Superbet: cada card tem o CÓDIGO no atributo `id`
# (exato, sem OCR). Bet365: sem ID nem data, mas o texto do card vem completo no DOM
# (mesmo recolhido) → robô lê tudo sem clicar. BETesporte: o robô lê a RESPOSTA da API
# /api/bet/RequestUserTickets (JSON exato: id, odd, value, status, date) — resolve o ID
# que não aparece na lista (só no "Ver Cupom") → dedup passa a funcionar. Betfair: o robô
# lê a RESPOSTA da API POST /activity/sportsbook (JSON exato: betId O/…, settledDate,
# status WON/LOST/VOID, stake, odd) — data de resolução de TODO bilhete, perda inclusive
# (o extrato CSV não tinha linha p/ perda). Substitui o fluxo texto+extrato com join no código.
# KTO: por API (Kambi) via `kto_inject` — GET /coupon/history.json, repaginado por range_start
# até `range.more:false`, então o operador não clica "Mostrar mais".
# ⚠ A s190 tentou pôr a KTO no robô de TEXTO genérico e não funcionou: o `roboScroll` parte o
# innerText por LINHA EM BRANCO, e a lista da KTO não tem linha em branco entre cupons — os
# ~140 bilhetes viravam UM bloco com menu e rodapé, e a IA perdia ~90% em silêncio. Refeito por
# API na s192. Antes de marcar uma casa nova como "texto", confira essa fronteira
# (docs/GUIA_CASA_SHARPENUP.md, Fase 1).
# TIVO: por API (BetConstruct) via `tv_inject` — POST /api/game/p/messagetosport com
# {name:"gethistory"}. Sem paginação: uma chamada devolve a conta inteira com `Count`.
# BETFAST: ESPELHO da Tivo (s211) — mesmo motor BetConstruct, mesmo caminho de API, mesmos
# nomes de campo; muda o domínio e a cor. Usa o MESMO `tv_inject.js`, sem código duplicado.
# FAZ1BET: 3ª casa do mesmo motor (s284), espelho das duas acima. Também usa o `tv_inject.js`.
# MYSTAKE: 4ª casa do mesmo motor (s392). Reviews públicas atribuíam o sportsbook à Upgaming;
# o F12 logado provou BetConstruct (mesmo `gethistory`, mesmas chaves, `Company: 28`).
# JACK: 5ª casa do mesmo motor (s424), espelho da MyStake. Provado por fora, sem conta: na
# aba de `jack.com` o `messagetosport` responde 401 e uma rota falsa 404 (a mesma prova da
# s392), e o sportsbook mora em `/br/sportsbook`, o caminho da MyStake. Mesmo inject.
# GOLDENBET: 6ª casa do mesmo motor (s436), espelho da MyStake. Provado LOGADO: o mesmo
# `gethistory` em `goldenbet.com/api/game/p/messagetosport`, mesmas chaves, `Company: 73`.
# 1ª conta da família em DÓLAR (`CurrencySTR: "USD"`). Mesmo inject.
# DONBET: 8ª casa do mesmo motor (s476), espelho da MyStake, veio pelo ENSINO (pacote #7,
# arrudex, 13/12/2026). Provado LOGADO pelo pacote: `POST donbet.com/api/game/p/messagetosport`
# 200 com sessão, ao lado das rotas irmãs da rede (`getWalletsWithBonusInfo`,
# `getFreeSpinPopupWithGameImages`), e o card com o "+3%" do `RiskBonusPercent`. Mesmo inject.
# LOCASBET: 7ª casa do mesmo motor (s437), espelho da MyStake. Provado por fora, sem conta,
# como a Jack: na aba de `locasbet12.com` o `messagetosport` responde 401 e uma rota falsa 404,
# e a página carrega o mesmo `scripts/common/helpers.js`. `locas.bet` (domínio da conta do
# Gabriel) passa na mesma prova e serve o mesmo `helpers.js`, com o mesmo hash. Mesmo inject.
# O motor foi provado ANTES de registrar: 401 no `messagetosport` contra 404 numa rota falsa,
# `sbloader.js` 200, e os 118 campos do payload real são subconjunto exato dos das outras
# duas. O harness roda a fixture dela pelos TRÊS hosts e compara os blocos byte a byte.
# ESPORTIVA: ESPELHO da VaideBet (s254) — mesmo motor Altenar/BIA, MESMO host de gateway
# (`sb2bethistory-gateway-altenar2.biahosted.com`) e mesmo endpoint; muda só o
# `integration` (`esportiva` × `vaidebet`). Usa o MESMO `vb_inject.js`.
# BETPIX365: 4ª casa Altenar (s258). ⚠ É a única que NÃO dispara o `widgetExpandedBetHistory`
# por conta própria — a tela dela chama só o widget compacto, e o inject aprende url+headers
# dele para então buscar o expandido. Também usa o MESMO `vb_inject.js`.
# ESTRELABET: 5ª casa Altenar (s303) e a mais LISA da família na SUPERFÍCIE — a tela cheia do
# histórico dispara o `widgetExpandedBetHistory` sozinha, na window de topo, e o clone passivo
# resolve. O que ela tem de próprio é o CORS do gateway, que recusa `credentials:"include"`
# para o tenant dela; quem trata é o `pedirPagina` do `vb_inject.js`. Mesmo inject.
_MODO_POR_CASA = {"BETANO": "texto", "SUPERBET": "texto", "BET365": "texto", "BETESPORTE": "texto", "BETFAIR": "texto", "PINNACLE": "texto", "KTO": "texto", "TIVO": "texto", "VAIDEBET": "texto", "BETFAST": "texto", "FAZ1BET": "texto", "BETNACIONAL": "texto", "JONBET": "texto", "BETBOOM": "texto", "BLAZE": "texto", "BETPANDA": "texto", "BETFURY": "texto", "DUEL": "texto", "BETCOIN": "texto", "ROOBET": "texto","DEXSPORT": "texto", "SHUFFLE": "texto", "1WIN": "texto", "ESPORTIVA": "texto", "JOGODEOURO": "texto", "STAKE": "texto", "BETPIX365": "texto", "ESTRELABET": "texto", "BETREBELS": "texto", "BETMARTINI": "texto", "VAVADA": "texto", "KIKOBET": "texto", "TORNADOBET": "texto", "SPORTAZA": "texto", "99PLAY": "texto", "VELVETSPIN": "texto", "BETBLUFF": "texto", "BETAROBET": "texto", "WEISS": "texto","IVIBET": "texto","PITACO": "texto", "NOVIBET": "texto", "SPORTINGBET": "texto", "LOTTU": "texto", "1XBET": "texto", "SAPPHIREBET": "texto", "PARIPESA": "texto", "MEGAPARI": "texto", "1XBIT": "texto", "MELBET": "texto", "MYSTAKE": "texto", "JACK": "texto", "GOLDENBET": "texto", "LOCASBET": "texto", "DONBET": "texto","VAVE": "texto", "20BET": "texto", "SPORTSBETIO": "texto", "STAKECOM": "texto", "THUNDERPICK": "texto", "3ET": "texto", "CLOUDBET": "texto", "COPAWIN": "texto", "GIROCERTO": "texto", "BETAKO": "texto", "ODDSTURBO": "texto", "CRAQUEVIP": "texto", "ACERTAGOL": "texto", "JOGANO": "texto", "CHUTEDASORTE": "texto", "SUPERSCORE": "texto", "SUPERBETEIROS": "texto", "DEUSORTE": "texto", "EPICBET": "texto", "VEMCOMSORTE": "texto",
                   # Betboo (s372) — espelho da SportingBet: mesmo inject, mesmo formatador,
                   # logo o mesmo modo. So muda a marca.
                   "BETBOO": "texto",
                   "BOLSADEAPOSTA": "texto",
                   # Betbra (s343) — casa ESPELHO da Bolsa: mesma plataforma, mesmas rotas de
                   # casca (`/b/exchange` · `/fbook`), os mesmos dois injects. So muda a marca.
                   "BETBRA": "texto",
                   # Motor Rogue (s335) — tres casas espelho, um inject so.
                   "BETAO": "texto", "R7": "texto", "7GAMES": "texto"}


def modo_da_casa(casa_key: str) -> str:
    return _MODO_POR_CASA.get((casa_key or "").upper(), "print")


# Domínios operacionais (BR) por casa — amarração casa↔site: uma captura vinda do site
# de uma casa CONHECIDA não pode ser gravada no slot de OUTRA casa (ex.: conectar código
# de Betfair e capturar na Superbet). Só as casas de robô estão aqui (é onde flui dado
# estruturado e onde o engano dói); casa de print com domínio desconhecido → None → passa
# (não bloqueia captura legítima que não temos como verificar).
_HOSTS_POR_CASA = {
    "SUPERBET":   ("superbet.bet.br", "superbet.com"),
    "BETANO":     ("betano.bet.br",),
    # Bet365 fora do Brasil (s392): a mesma plataforma, só muda o domínio do país. Medido em
    # 03/10/2026: `bet365.com.au` (Austrália) e `bet365.bet.ar` (Argentina) respondem; a
    # Guatemala não tem domínio próprio e usa o `bet365.com`. País novo = domínio aqui, no
    # `CASA_HOSTS` do popup e nos dois `matches` da Bet365 no manifest.
    "BET365":     ("bet365.com", "bet365.bet.br", "bet365.com.au", "bet365.bet.ar"),
    "BETESPORTE": ("betesporte.bet.br",),
    "BETFAIR":    ("betfair.bet.br",),
    "PINNACLE":   ("pinnacle.bet.br",),
    "KTO":        ("kto.bet.br",),
    # Novibet (s271) — plataforma PRÓPRIA (gateway BlueBrown), sem parentesco com
    # Altenar/BetBy/Kambi/BetConstruct. A API vive no MESMO host da casa (`/spt/api/…`), então
    # não há domínio de gateway separado para listar aqui.
    "NOVIBET":    ("novibet.bet.br",),
    # 1xBet (s298) — plataforma PRÓPRIA (app Vue, API em `/service/`). Como na Novibet, a API
    # de bilhetes vive no MESMO host da casa, então não há gateway separado para listar. O
    # `.com` global NÃO entra: a operação regulada é a `.bet.br` (mesmo critério da Pitaco).
    "1XBET":      ("1xbet.bet.br",),
    # Espelhos da 1xBet (s391). SapphireBet e Megapari trocam de DOMÍNIO (a Megapari
    # redireciona `megapari.com` para espelhos como `2479527mp.pro`): ficam aqui os conhecidos,
    # e domínio novo passa (`casa_de_host` só barra domínio de OUTRA casa conhecida).
    "SAPPHIREBET": ("sbethub2365.com",),
    "PARIPESA":   ("paripesa.com",),
    "MEGAPARI":   ("megapari.com", "2479527mp.pro", "4569421mp.pro"),  # 4569421mp: 12/10/2026
    # 1xBit (s399): também roda em espelho numerado (`1xbit1.com` é o do recon).
    "1XBIT":      ("1xbit.com", "1xbit1.com"),
    # MelBet (s420): 5ª espelho. Mesmo `sys-v3-host-app` das outras (conferido no bundle,
    # `Desktop/Melbet`); `melbet.com` respondeu direto do Brasil em 18/10/2026.
    "MELBET":     ("melbet.com",),
    # SportingBet (s289) — motor bwin/Entain, o primeiro deste motor aqui. A API de
    # bilhetes vive no MESMO host da casa (`/pt-br/sports/api/mybets/betslips`), então não
    # há gateway separado para listar. O `.com` global NÃO entra: a operação regulada é a
    # `.bet.br` (mesmo critério da Pitaco).
    "SPORTINGBET": ("sportingbet.bet.br",),
    # Betboo (s372) — 2a casa do motor bwin/Entain, espelho da SportingBet. Como na gemea,
    # a API de bilhetes vive no MESMO host da casa, entao nao ha gateway separado para
    # listar. ⚠ O `.com` global NAO entra: a operacao regulada e a `.bet.br`. E a amarracao
    # casa<->site importa mais aqui do que de costume: `betboo` e substring de `betboom`
    # (outra casa, motor BetBy), e o que separa as duas e o `casa_de_host` comparar host
    # EXATO ou subdominio, nunca substring.
    "BETBOO":     ("betboo.bet.br",),
    # Lottu (s290) — motor NGBras. Aqui vai o domínio da CASA (é a amarração casa<->site);
    # a API mora noutro host (`alpha-sb.ngbras.com`), que o inject alcança a partir desta
    # página e por isso não entra neste mapa.
    "LOTTU":      ("lottu.bet.br",),
    # Bolsa de Aposta (s299) — DOIS ambientes, dois fornecedores, e nenhum dos dois serve
    # a lista a partir do host da casa: o Exchange responde em `mexchange-api.<domínio>` e
    # o Sportsbook em `prod<N>-<N>.msjxk.com`. Aqui vai o domínio da CASA, que é o que a
    # amarração casa↔site compara (a página em que o operador está é a casca); os hosts de
    # API não entram neste mapa, como já acontece na Lottu.
    "BOLSADEAPOSTA": ("bolsadeaposta.bet.br",),
    # Betbra (s343) — mesma plataforma da Bolsa, mesma logica: aqui vai o dominio da CASA.
    # O Exchange responde em `mexchange-api.betbra.bet.br` e o Sportsbook em
    # `prod20454-176166310.msjxk.com` (o sufixo do host difere do da Bolsa, e por isso o
    # manifest usa curinga) — hosts de API nao entram neste mapa.
    "BETBRA":     ("betbra.bet.br",),
    # Pitaco (s270) — plataforma PRÓPRIA, gRPC-Web/protobuf. Antiga "Rei do Pitaco"; a grafia
    # velha foi unificada no banco na mesma sessão. O domínio antigo (`reidopitaco.com.br`)
    # NÃO entra: a operação regulada é a `.bet.br`.
    "PITACO":     ("pitaco.bet.br",),
    # Motor Rogue (s335) — três casas espelho. Como na Novibet e na 1xBet, a API de bilhetes
    # vive no MESMO host da casa (`/api/sportsbook/rogue/v1/…`), então não há gateway
    # separado para listar aqui. A amarração casa↔site é justamente o que impede capturar a
    # R7 estando no Betão: são domínios diferentes rodando o mesmo motor, e o payload não
    # traz nada que identifique a casa (o espaço de ids é compartilhado — ver CASA_7GAMES §3).
    "BETAO":      ("betao.bet.br",),
    "R7":         ("r7.bet.br",),
    "7GAMES":     ("7games.bet.br",),
    # Stake (s257). Roda a MESMA Kambi da KTO, mas atrás de um REST próprio
    # (`web-api.stake.bet.br/restapi/v1/betslip/*`) — por isso NÃO é casa espelho: tem inject
    # e formatador próprios. A ABA continua sendo o site da casa.
    "STAKE":      ("stake.bet.br",),
    "TIVO":       ("tivo.bet.br",),
    "VAIDEBET":   ("vaidebet.bet.br",),
    # Espelho da VaideBet: mesmo Altenar/BIA, MESMO gateway de histórico
    # (`sb2bethistory-gateway-altenar2.biahosted.com`) — o que separa as duas é o
    # `integration` do corpo. A ABA continua sendo o site da casa.
    "ESPORTIVA":  ("esportiva.bet.br",),
    # 3ª casa Altenar (s256). ⚠ Esta serve DOIS widgets de histórico: o painel lateral usa
    # `widgetBetHistory` (compacto) e a tela cheia usa `widgetExpandedBetHistory` — só a
    # segunda é capturada. Ver CASA_JOGODEOURO §2.1.
    "JOGODEOURO": ("jogodeouro.bet.br",),
    # 4ª casa Altenar (s258). Aqui a página dispara SÓ o widget compacto
    # (`widgetBetHistory`); quem busca o `widgetExpandedBetHistory` é o replay do inject,
    # reusando o `Authorization` aprendido. A ABA continua sendo o site da casa.
    "BETPIX365":  ("betpix365.bet.br",),
    # 5ª casa Altenar (s303). O histórico sai do mesmo gateway `biahosted.com`, que não entra
    # aqui — a amarração casa↔site olha o host da ABA, e a aba é o site da casa. Só o
    # `.bet.br` regulado: o `estrelabet.com` do mapa de favicons é a operação antiga e NÃO
    # autoriza captura (mesmo critério da Pitaco e da 1xBet).
    "ESTRELABET": ("estrelabet.bet.br",),
    # 6ª casa Altenar (s395), grega. O SDK monta na própria página `betrebels.gr/sports`
    # (`integration=betrebels`, cluster `altenar2`). Moeda é da CONTA: há conta em real e em USDT.
    # `betrebels.com` (s418, 16/10): o domínio do Lava; o popup barrava a aba como outra casa.
    "BETREBELS":  ("betrebels.gr", "betrebels.com"),
    # 7ª casa Altenar (s402). SDK na própria página `betmartini.com/en-gb/sports`
    # (`integration=betmartini`, cluster `altenar2`). Site internacional: abre em inglês.
    "BETMARTINI": ("betmartini.com",),
    # 8ª casa Altenar (s403). SDK na própria página `vavada.com/pt-br/sports`
    # (`integration=vavada`, cluster `altenar2`). Cassino cripto internacional, abre em pt-BR.
    "VAVADA":     ("vavada.com",),
    # 9ª casa Altenar (s404). SDK na própria página `/en-gb/sportsbook` (`integration=kikobet`,
    # cluster `altenar2`). O canônico `kikobet.com` redireciona para um espelho NUMERADO
    # (`kikobet23.com` em 09/10/2026); o número troca quando o espelho cai.
    "KIKOBET":    ("kikobet.com", "kikobet23.com"),
    # 10ª casa Altenar (s428). SDK na própria página `/sportsbook` (`integration=tornadobet`,
    # cluster `altenar2`). Espelho NUMERADO: o Feca usa `tornadobet82.com`, e `tornadobet.com`
    # redirecionava para `tornadobet34.com` no mesmo dia (25/10/2026).
    "TORNADOBET": ("tornadobet.com", "tornadobet82.com", "tornadobet34.com"),
    # 11ª casa Altenar (s434). SDK na própria página `/pt/sports` (`integration=sportaza`,
    # cluster `altenar2`, `culture=pt-PT`). Espelho NUMERADO: o Feca usa `sportaza-5178.com`
    # (30/10/2026); `sportaza.com` é o domínio da marca no rodapé.
    "SPORTAZA":   ("sportaza.com", "sportaza-5178.com"),
    # 12ª casa Altenar (s472). SDK na própria página `99play.io/sports` (`integration=24games1`,
    # que é da plataforma por trás e não da marca; cluster `altenar2`). Recon de 02/12/2026 sem
    # login: o host da aba de HISTÓRICO não foi visto; a 1ª captura real confirma.
    "99PLAY":     ("99play.io",),
    # 13ª casa Altenar (s473), a 1ª que chegou pelo ENSINO (pacote #1, Gabriel, 04/12/2026).
    # `integration=apuesterapido4` (da plataforma, não da marca), cluster `altenar2`; a gravação
    # foi feita em `velvetspin.io/sports`. Sport frontend em `api.velvetspin.live` (não é a aba).
    "VELVETSPIN": ("velvetspin.io",),
    # 14ª casa Altenar (s474), a 2ª que chegou pelo ENSINO (pacote #5, Feca, 09/12/2026).
    # `integration=betbluff.io`, cluster `altenar2`. Espelho NUMERADO: a gravação foi feita em
    # `betbluff10.io`; `betbluff.io` é o domínio da marca (os dois dão 403 fora do navegador).
    "BETBLUFF":   ("betbluff10.io", "betbluff.io"),
    # 15ª casa Altenar (s480), a 3ª Altenar que chegou pelo ENSINO (pacote #9, Gabriel, 15/12/2026).
    # `integration=apuesterapido4` (da PLATAFORMA, o mesmo da Velvetspin): a casa é o HOST da aba.
    "BETAROBET":  ("betarobet.com",),
    # 16ª casa Altenar (s486), veio pelo ENSINO (pacote #13, Feca, 28/12/2026). `integration=weiss`,
    # cluster `altenar2`. Como a Betpix365, a tela (`weiss.bet/sport/betHistory`) dispara SÓ o widget
    # compacto; o `vb_inject` aprende dele e pede o expandido. Dinheiro em `UST` (USDT).
    "WEISS":      ("weiss.bet",),
    # A Betfast serve tanto `betfast.bet.br` quanto `www.betfast.bet.br` (as duas devolvem
    # 200, sem redirecionar). O `casa_de_host` abaixo casa subdomínio, então uma entrada cobre.
    "BETFAST":    ("betfast.bet.br",),
    # 3ª casa BetConstruct (s284), espelho de Tivo/Betfast. Motor provado antes do registro:
    # `/api/game/p/messagetosport` responde 401 (rota falsa do mesmo prefixo dá 404) e
    # `/sportsbookv4/sbloader.js` responde 200 — e os 118 campos do payload real são um
    # subconjunto exato dos das outras duas, sem nenhum campo novo. Só `faz1.bet.br` (o
    # site não usa `www`), e o `casa_de_host` casa subdomínio se um dia usar.
    "FAZ1BET":    ("faz1.bet.br",),
    # 4ª casa BetConstruct (s392). Só `mystake.bet` foi provado logado (sportsbook em
    # `/br/sportsbook`); `mystake.com` e `mystake2.com` são a mesma marca atrás do mesmo
    # desafio Cloudflare, registrados para o espelho não exigir versão nova da extensão.
    # Fora do `.bet.br`: a casa não é regulada no Brasil. `stake.bet.br` (casa Stake) NÃO
    # colide: o `casa_de_host` casa host exato ou subdomínio, nunca substring.
    "MYSTAKE":    ("mystake.bet", "mystake.com", "mystake2.com"),
    # 5ª casa BetConstruct (s424), espelho da MyStake. `www.jack.com` dá 301 para a raiz.
    # Fora do `.bet.br`, como a MyStake: a casa não é regulada no Brasil.
    "JACK":       ("jack.com",),
    # 6ª casa BetConstruct (s436), espelho da MyStake, provada logada. Sportsbook em
    # `/eng/sportsbook` (o `/br/sportsbook` dá 404). Fora do `.bet.br`, conta em dólar.
    "GOLDENBET":  ("goldenbet.com",),
    # 7ª casa BetConstruct (s437), espelho da MyStake, sem conta. ⚠ DOMÍNIO QUE RODA: a casa
    # troca o número (`locasbet12.com` em 01/11/2026; responderam também 13, 14 e a raiz
    # `locasbet.com`, que dá 403 de fora; `locas.bet` é o domínio fixo da marca, 200. Do 1 ao 11
    # e do 15 ao 20, nada). Do 12 ao 20 entra adiantado. Número novo
    # fora da lista: acrescentar aqui, no manifest e no popup (CASA_LOCASBET §1).
    # 8ª casa BetConstruct (s476), espelho da MyStake, pelo ensino #7. Sportsbook em `/en/sportsbook`.
    "DONBET":     ("donbet.com",),
    "LOCASBET":   ("locas.bet", "locasbet.com", "locasbet12.com", "locasbet13.com", "locasbet14.com", "locasbet15.com", "locasbet16.com", "locasbet17.com", "locasbet18.com", "locasbet19.com", "locasbet20.com"),
    # A API vive em prod-betnacional-bets.bet6.com.br, mas a ABA (origem da captura) é o
    # site da casa — o backstop casa↔site olha o host da aba, não o da API.
    "BETNACIONAL": ("betnacional.bet.br",),
    # Mesma situação da BetNacional: a API é do BetBy (api-NN-sp-<hash>.sptpub.com) e o
    # renderer vem de jonbet.sptpub.com, mas a ABA é o site da casa.
    "JONBET":     ("jonbet.bet.br",),
    # Espelho da Jonbet: mesmo BetBy, outro cluster (`api-32-…` × `api-31-…`) e outro tenant
    # do renderer (betboombr.sptpub.com). A ABA continua sendo o site da casa.
    "BETBOOM":    ("betboom.bet.br",),
    # 3ª casa BetBy (s336). O renderer sai de `blaze.sptpub.com` e a API de
    # `api-31-sp-c7818b61-….sptpub.com`, mas a ABA continua sendo o site da casa.
    "BLAZE":      ("blaze.bet.br",),
    # 4ª casa BetBy (s391). O renderer sai de `betpanda.sptpub.com` e a API de
    # `api-a-c7818b61-600.sptpub.com`; a ABA é o site da casa.
    "BETPANDA":   ("betpandacasino.io",),
    # 5ª e 6ª casas BetBy (s393), espelhos sem linha nova de captura. BetFury: renderer em
    # `sports.betfury.ai`, API em `api-g-c7818b61-607.sptpub.com`. Duel: renderer em
    # `duel.sptpub.com`, API em `api-a-c7818b61-600.sptpub.com` (o host da Betpanda). Nas duas
    # o renderer monta na própria página (sem iframe) e a ABA é o site da casa.
    # `betfury.io` (s456): domínio de origem da casa, o que o arrudex usa.
    "BETFURY":    ("betfury.com", "betfury.io"),
    "DUEL":       ("duel.com",),
    # 7ª casa BetBy (s395), espelho sem linha nova. Renderer em `betcoin.sptpub.com`, API em
    # `api-i-c7818b61-624.sptpub.com`, sportsbook em `/sportbook/`; a ABA é o site da casa.
    "BETCOIN":    ("betcoin.ag",),
    # 8ª casa BetBy (s470), espelho sem linha nova. Renderer em `roobet.sptpub.com`, API em
    # `api-g-c7818b61-607.sptpub.com` (o host da Betfury), sportsbook em `/pt/sports`.
    "ROOBET":     ("roobet.com",),
    # Plataforma própria (s391). A API sai de `prod.dexsport.work`; a ABA é o site da casa.
    "DEXSPORT":   ("dexsport.io",),
    # Plataforma própria, GraphQL no host da casa (s401).
    "SHUFFLE":    ("shuffle.com",),
    # Plataforma própria `top-parser` (s413). A API sai de `api-gateway.top-parser.com`; a ABA
    # é o site da casa. Só domínios medidos (`1win.com`, 14/10: o mesmo gateway): espelho novo
    # passa aqui (`casa_de_host` só barra domínio de OUTRA casa conhecida), mas o popup e o
    # manifest precisam dele.
    "1WIN":       ("1win.io", "1win.com"),
    # Plataforma própria `softlabs` (s425). Roda em domínio NUMERADO (`34evav91.com` no recon,
    # logado); `vave.com` serve o mesmo app (`vavemain`, medido sem login). A API é
    # `platform.<host da aba>`. Espelho novo passa aqui (`casa_de_host` só barra domínio de
    # OUTRA casa conhecida).
    "VAVE":       ("vave.com", "34evav91.com"),
    # Espelho da Vave (s428), também em domínio NUMERADO (`20betz0ne1.com` no recon, logado).
    "20BET":      ("20bet.com", "20betz0ne1.com"),
    # 2º espelho da Vave (s487), veio pelo ENSINO (pacotes #14 e #15, Jonathan, 30/12/2026), logado em
    # `ivi-betwins.com`. `ivibet.com` serve o mesmo app e a mesma API (`platform.<host>`, medido sem login).
    "IVIBET":     ("ivibet.com", "ivi-betwins.com"),
    # Plataforma própria GraphQL (s428). API `/graphql` no mesmo domínio da aba.
    "SPORTSBETIO": ("sportsbet.io",),
    # A Stake INTERNACIONAL (s428), GraphQL no mesmo domínio. ⚠ `stake.bet.br` é a `STAKE`.
    "STAKECOM":   ("stake.com",),
    # Plataforma própria (s426). A API é `/api/*` no MESMO domínio da aba.
    "THUNDERPICK": ("thunderpick.io",),
    # Plataforma própria (s441). A API é /betting/v3/eurasian/* no MESMO domínio da aba.
    "3ET":        ("3et.com",),
    # Plataforma própria (s442). A API é /sports-betting/v4/* no MESMO domínio da aba.
    "CLOUDBET":   ("cloudbet.com",),
    # Plataforma própria (s451). A API é /api/bet/my-bets no MESMO domínio da aba.
    "COPAWIN":    ("wncopa.com",),
    # Plataforma própria (s455). A API é /api/esportes/bets no MESMO domínio da aba.
    "GIROCERTO":  ("girocerto.fun",),
    # Espelho da GiroCerto (s492), ensino #16 (Jonathan) e #17 (Gabriel). Mesma API, mesmo domínio da aba.
    "BETAKO":     ("betako.space",),
    # Plataforma própria (s473). A API é …/apostas?aba= no MESMO domínio da aba (caminho
    # completo não visto no recon; o inject o aprende da tela).
    "ODDSTURBO":  ("oddsturbo.com",),
    # Espelhos da Oddsturbo (s481), plataforma Solutiplay, vindos do ENSINO (pacotes #10 e #11,
    # Gabriel, 16/12/2026). Mesma API `/api/conta/apostas?aba=` no MESMO domínio da aba.
    "CRAQUEVIP":  ("craque.vip",),
    "ACERTAGOL":  ("acertagol.vip",),
    # 3º espelho da Oddsturbo (s484), ensino #12 (Feca, 26/12/2026). Mesma API, mesmo domínio da aba.
    "JOGANO":     ("jogano.net",),
    # Plataforma própria (s473), a 2ª que veio pelo ENSINO (pacote #2, Gabriel). A API é
    # `/api/my-slips` no MESMO domínio da aba; o domínio da marca tem o prefixo `br-`.
    "CHUTEDASORTE": ("br-chutedasorte.com",),
    # Espelho da Chute da Sorte (s474), a 3ª que veio pelo ENSINO (pacote #3, Gabriel): mesma
    # API `/api/my-slips` no MESMO domínio da aba.
    "SUPERSCORE":   ("superscore.pro",),
    # Plataforma OddsIQ (s474), a 3ª plataforma nova que veio pelo ENSINO (pacote #4, Gabriel). A
    # API é `/bets/c/_api/<portal>/v2/apostas` no MESMO domínio da aba.
    "SUPERBETEIROS": ("superbeteiros.com",),
    # Plataforma própria (s475), a 4ª plataforma nova que veio pelo ENSINO (pacote #6, Gabriel). A
    # API é `/api/sportsbook/my-bets` no MESMO domínio da aba, com o Bearer da sessão.
    "DEUSORTE":   ("deusorte.bet",),
    # Plataforma própria, tRPC (s462). A API é /s/sport-bet/user/... no MESMO domínio da aba.
    "EPICBET":    ("epicbet.com",),
    # Plataforma própria (s467). A API é /api/bettor/bet:history no MESMO domínio da aba.
    "VEMCOMSORTE": ("vemcomsorte.com",),
}


# Casas que o SharpenUp captura, por casa_key. É uma VISTA do mapa acima, nunca uma
# segunda lista: casa que entra na captura entra aqui junto, sem ninguém lembrar. O
# dashboard usa isto para acender o selo "extração automática" ao lado do nome da casa
# (`GET /casas` → `captura`). Gate: tests/test_casas_captura.py.
CASAS_COM_CAPTURA: frozenset[str] = frozenset(_HOSTS_POR_CASA)


def casa_tem_captura(casa_key: str) -> bool:
    """A casa (chave canônica, ex.: 'BOLSADEAPOSTA') é lida pelo robô do SharpenUp?
    Quem tem só o nome de exibição converte antes com `main._display_to_key`."""
    return (casa_key or "").strip().upper() in CASAS_COM_CAPTURA


# Casas com FICHA (s450, D50 + relatório `custo_print_2026-11-10` §6): a extensão manda o CRU
# delas e há adaptador em `app/adaptadores` (família do inject). Nelas o `/extrair` recusa
# print e PDF: a aposta entra pela extensão, sem IA. Texto colado continua. As `.bet.br` ficam
# FORA (decisão do Feca, 11/11/2026): a família pode ter adaptador, mas pela extensão elas vão
# como texto à IA, e bloquear o print ali não corta custo. A lista é derivada do manifesto
# (família com adaptador × host fora de `.bet.br` × `_HOSTS_POR_CASA`) e o gate
# `tests/test_bloqueio_print.py` a refaz: casa nova com adaptador quebra o teste até entrar aqui.
CASAS_COM_FICHA = frozenset({
    "1WIN", "99PLAY", "1XBIT", "20BET", "3ET", "BETCOIN", "BETFURY", "BETMARTINI", "BETPANDA", "BETREBELS",
    "CLOUDBET", "COPAWIN", "DEXSPORT", "EPICBET", "GIROCERTO", "DUEL", "GOLDENBET", "JACK", "KIKOBET", "LOCASBET", "DONBET", "MEGAPARI",
    "MELBET", "MYSTAKE", "ODDSTURBO", "CHUTEDASORTE", "SUPERSCORE", "SUPERBETEIROS", "DEUSORTE", "PARIPESA", "ROOBET", "SAPPHIREBET", "SHUFFLE", "SPORTAZA", "SPORTSBETIO",
    "STAKECOM", "THUNDERPICK", "TORNADOBET", "VAVADA", "VAVE", "VELVETSPIN", "BETBLUFF", "BETAROBET", "VEMCOMSORTE",
    "CRAQUEVIP", "ACERTAGOL", "JOGANO", "WEISS", "IVIBET", "BETAKO",
})
MSG_PRINT_BLOQUEADO = ("Esta casa é extraída pela extensão SharpenUp. Abra a aba da casa e "
                       "capture por ela.")


# Exceção ao bloqueio de print, POR CASA (decisão do Feca, 16/11/2026, s455). A casa segue em
# `CASAS_COM_FICHA` (a extensão manda o cru e a Ficha lê sem IA), mas o print e o PDF dela
# continuam aceitos. Cenário da GiroCerto: a API só entrega as 50 apostas mais recentes, sem
# paginação, e o Jaao26 fazia ~20 por dia por print; o que sai da janela antes de uma captura
# só entra por print. Se a casa ganhar histórico na API, a exceção pode cair — quem reavaliar
# precisa saber que ela nasceu da janela de 50.
# 99play (s472, Feca 02/12/2026): entrou na captura SEM conta de teste, e até hoje ela só entrou
# por print (Jaao26). Bloquear o print antes da 1ª captura real provar o caminho deixaria a
# casa sem porta nenhuma. Sai daqui quando a captura de um usuário for conferida (BACKLOG).
# Oddsturbo (s473, 02/12/2026): mesmo cenário da 99play. Sem conta nossa; a base inteira (14
# bilhetes do Gabriel) entrou por print, e a 1ª captura real é a do Arruda.
# Velvetspin (s473, 04/12/2026): mesmo cenário. Sem conta nossa; a casa veio pelo ensino do
# Gabriel (pacote #1), e a 1ª captura real é a dele.
# Chute da Sorte (s473, 04/12/2026): mesmo cenário da Velvetspin (ensino #2, Gabriel).
# Superscore (s474, 09/12/2026): espelho da Chute da Sorte (ensino #3, Gabriel); mesmo cenário.
# Betbluff (s474, 09/12/2026): espelho Altenar (ensino #5, Feca); sai na 1ª captura conferida.
# Betaro Bet (s480, 16/12/2026): espelho Altenar (ensino #9, Gabriel); mesmo cenário.
# Super Beteiros (s474, 09/12/2026): plataforma OddsIQ (ensino #4, Gabriel, conta com 1 aposta).
# DeuSorte (s475, 10/12/2026): plataforma própria (ensino #6, Gabriel, 9 apostas todas abertas).
# Craque VIP e Acerta Gol (s481, 16/12/2026): espelhos da Oddsturbo (ensino #10 e #11, Gabriel);
# a base das duas (7 bilhetes cada) entrou por print no mesmo dia. Mesmo cenário.
# Jogano (s484, 26/12/2026): espelho da Oddsturbo (ensino #12, Feca, 8 apostas todas abertas).
# Weiss (s486, 28/12/2026): espelho Altenar (ensino #13, Feca); o expandido não foi visto.
# Ivibet (s487, 30/12/2026): espelho da Vave (ensino #14 e #15, Jonathan); sem perdida na amostra.
# Betako (s492, 02/01/2027): espelho da GiroCerto (ensino #16, Jonathan), com a MESMA lista sem
# paginação: se a janela de 50 valer aqui, a exceção fica pelo motivo da GiroCerto.
PRINT_LIBERADO = frozenset({"DONBET", "GIROCERTO", "99PLAY", "ODDSTURBO", "VELVETSPIN", "CHUTEDASORTE", "SUPERSCORE",
                            "BETBLUFF", "SUPERBETEIROS", "DEUSORTE", "BETAROBET", "CRAQUEVIP", "ACERTAGOL",
                            "JOGANO", "WEISS", "IVIBET", "BETAKO"})


def casa_com_ficha(casa_key: str) -> bool:
    """O print da casa (chave canônica) é recusado: ela entra pela Ficha (s450) e não está
    em `PRINT_LIBERADO` (s455)."""
    k = (casa_key or "").strip().upper()
    return k in CASAS_COM_FICHA and k not in PRINT_LIBERADO


def casa_de_host(host: str) -> str | None:
    """casa_key da casa CONHECIDA dona do domínio, ou None se não reconhecido.
    Casa o host exato ou subdomínio (ex.: myactivity.betfair.bet.br → BETFAIR)."""
    h = (host or "").strip().lower()
    if not h:
        return None
    for casa_key, hosts in _HOSTS_POR_CASA.items():
        if any(h == x or h.endswith("." + x) for x in hosts):
            return casa_key
    return None


@dataclass
class Captura:
    id: str
    tipo: str            # "imagem" | "texto"
    media_type: str      # ex.: "image/png" (vazio p/ texto)
    data: str            # imagem em base64 OU o texto puro
    recebido: float


@dataclass
class Sessao:
    sessao_id: str
    codigo: str
    dono: str
    casa: str
    casa_key: str
    parceiro: str
    modo: str
    criado: float
    atividade: float
    token_ext: str = ""
    conectado: bool = False
    versao_ext: str = ""          # versão da extensão pareada (p/ sinalizar desatualizado)
    capturas: list = field(default_factory=list)


_LOCK = threading.Lock()
_SESSOES: dict[str, Sessao] = {}   # sessao_id -> Sessao


def conta_errada(total: int, por_conta: dict[str, int]) -> tuple[str, int] | None:
    """`(conta, n)` quando a MAIORIA dos `total` códigos do lote já é de outra conta do mesmo
    dono e casa (`repository.codigos_em_outra_conta`); senão None. É a regra da trava de
    captura na conta errada (s388), num lugar só: vale para o texto (`main._checar_conta_errada`)
    e para o cru da Ficha (`ficha._processar`, s453). Maioria, e não "qualquer um": há bases com
    código nas duas contas por captura errada antiga (28/09: germano/Bet365, 4 de 11), e ali o
    lote é da conta que capturou."""
    if total <= 0 or not por_conta:
        return None
    conta, n = max(por_conta.items(), key=lambda kv: kv[1])
    return (conta, n) if 2 * n > total else None


def _agora() -> float:
    return time.time()


def _prune(agora: float) -> None:
    """Remove sessões inativas há mais que SESSAO_TTL. Chamar sob _LOCK."""
    mortas = [sid for sid, s in _SESSOES.items() if agora - s.atividade > SESSAO_TTL]
    for sid in mortas:
        _SESSOES.pop(sid, None)


def _novo_codigo() -> str:
    """Código único entre as sessões vivas, no formato ABCD-EFGH."""
    ativos = {s.codigo for s in _SESSOES.values()}
    while True:
        bruto = "".join(secrets.choice(_CODIGO_ALFABETO) for _ in range(_CODIGO_LEN))
        codigo = f"{bruto[:4]}-{bruto[4:]}"
        if codigo not in ativos:
            return codigo


def criar_sessao(dono: str, casa: str, casa_key: str, parceiro: str) -> Sessao:
    """Cria uma sessão de pareamento para o dashboard. Devolve a Sessao."""
    agora = _agora()
    with _LOCK:
        _prune(agora)
        # Teto global: se estourar, derruba a sessão mais antiga inativa.
        if len(_SESSOES) >= MAX_SESSOES:
            mais_velha = min(_SESSOES.values(), key=lambda s: s.atividade)
            _SESSOES.pop(mais_velha.sessao_id, None)
        sess = Sessao(
            sessao_id=secrets.token_urlsafe(24),
            codigo=_novo_codigo(),
            dono=dono,
            casa=casa,
            casa_key=casa_key,
            parceiro=parceiro,
            modo=modo_da_casa(casa_key),
            criado=agora,
            atividade=agora,
        )
        _SESSOES[sess.sessao_id] = sess
        return sess


def sessao_por_id(sessao_id: str) -> Sessao | None:
    with _LOCK:
        return _SESSOES.get(sessao_id)


def conectar(codigo: str) -> Sessao | None:
    """A extensão troca o código curto por um token de envio. O código só vale
    para conectar dentro de CODIGO_TTL; depois disso, gere outro no dashboard."""
    agora = _agora()
    alvo = (codigo or "").strip().upper()
    with _LOCK:
        _prune(agora)
        for sess in _SESSOES.values():
            if sess.codigo == alvo:
                if agora - sess.criado > CODIGO_TTL:
                    return None      # código expirado para conexão
                if not sess.token_ext:
                    sess.token_ext = secrets.token_urlsafe(32)
                sess.conectado = True
                sess.atividade = agora
                return sess
        return None


def registrar_versao(sess: Sessao, versao: str) -> None:
    """Guarda a versão reportada pela extensão nos handshakes (conectar/validar/enviar).
    Insumo do sinal de 'desatualizada' que o popup e o extrator mostram. Vazio = ignora
    (extensão antiga que ainda não reporta versão — tratada como desatualizada na leitura)."""
    v = (versao or "").strip()
    if not v:
        return
    with _LOCK:
        sess.versao_ext = v


def sessao_por_token(token: str) -> Sessao | None:
    if not token:
        return None
    with _LOCK:
        for sess in _SESSOES.values():
            if sess.token_ext and secrets.compare_digest(sess.token_ext, token):
                sess.atividade = _agora()
                return sess
        return None


def adicionar_captura(sess: Sessao, tipo: str, media_type: str, data: str) -> bool:
    """Enfileira uma captura. False se a fila está cheia (o dashboard precisa
    drenar antes)."""
    with _LOCK:
        if len(sess.capturas) >= MAX_CAPTURAS:
            return False
        sess.capturas.append(Captura(
            id=secrets.token_hex(6),
            tipo=tipo,
            media_type=media_type,
            data=data,
            recebido=_agora(),
        ))
        sess.atividade = _agora()
        return True


def drenar_capturas(sess: Sessao) -> list[Captura]:
    """Devolve as capturas pendentes e esvazia a fila (entrega única)."""
    with _LOCK:
        pendentes = sess.capturas
        sess.capturas = []
        sess.atividade = _agora()
        return pendentes


def encerrar(sessao_id: str) -> None:
    with _LOCK:
        _SESSOES.pop(sessao_id, None)


# ── Persistência no Postgres (s459) ──────────────────────────────────────────────────
# As funções síncronas acima continuam sendo a regra (código, TTL, teto da fila); as
# assíncronas abaixo gravam e recuperam. As rotas chamam SEMPRE as assíncronas.
#
# Quanto tempo uma captura entregue a um dashboard que confirma espera o `ack` antes de ser
# entregue de novo. Cobre a resposta do poll que se perdeu (aba fechada, rede, deploy).
REENTREGA_APOS = 45.0
_ATIVIDADE_GRAVA_A_CADA = 60.0      # não grava `atividade` a cada envio

_db_avisou = False


def _hash_token(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def _ts(t: float) -> datetime:
    return datetime.fromtimestamp(t, tz=timezone.utc)


async def _pool():
    from database import get_pool  # import tardio: os testes de fórmula dublam o módulo
    return await get_pool()


def _falhou(onde: str) -> None:
    """Banco indisponível: segue em memória, e avisa no log uma vez por processo (o log
    de cada envio enterraria o resto)."""
    global _db_avisou
    if not _db_avisou:
        _db_avisou = True
        logger.exception("captura: persistência indisponível (%s); seguindo só em memória", onde)


async def _gravar_sessao(sess: Sessao) -> None:
    try:
        pool = await _pool()
        await pool.execute(
            """INSERT INTO captura_sessao
                 (sessao_id, codigo, dono, casa, casa_key, parceiro, modo, criado, atividade,
                  token_hash, conectado, versao_ext)
               VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
               ON CONFLICT (sessao_id) DO UPDATE SET
                 atividade = EXCLUDED.atividade, token_hash = EXCLUDED.token_hash,
                 conectado = EXCLUDED.conectado, versao_ext = EXCLUDED.versao_ext""",
            sess.sessao_id, sess.codigo, sess.dono, sess.casa, sess.casa_key, sess.parceiro,
            sess.modo, _ts(sess.criado), _ts(sess.atividade),
            _hash_token(sess.token_ext) if sess.token_ext else None,
            sess.conectado, sess.versao_ext or "",
        )
        sess._gravada_em = _agora()
    except Exception:
        _falhou("gravar sessão")


def _de_linha(r) -> Sessao:
    s = Sessao(
        sessao_id=r["sessao_id"], codigo=r["codigo"], dono=r["dono"], casa=r["casa"],
        casa_key=r["casa_key"], parceiro=r["parceiro"], modo=r["modo"],
        criado=r["criado"].timestamp(), atividade=r["atividade"].timestamp(),
        conectado=bool(r["conectado"]), versao_ext=r["versao_ext"] or "",
    )
    s._gravada_em = _agora()
    return s


async def _do_banco(campo: str, valor: str) -> Sessao | None:
    """Sessão viva (dentro do TTL) achada no banco por `sessao_id`, `codigo` ou
    `token_hash`, e posta na memória."""
    assert campo in ("sessao_id", "codigo", "token_hash")
    try:
        pool = await _pool()
        r = await pool.fetchrow(
            f"SELECT * FROM captura_sessao WHERE {campo} = $1 AND atividade > $2 "
            f"ORDER BY atividade DESC LIMIT 1",
            valor, _ts(_agora() - SESSAO_TTL))
    except Exception:
        _falhou("ler sessão")
        return None
    if not r:
        return None
    with _LOCK:
        viva = _SESSOES.get(r["sessao_id"])
        if viva:
            return viva
        sess = _de_linha(r)
        _SESSOES[sess.sessao_id] = sess
        return sess


async def criar_sessao_dur(dono: str, casa: str, casa_key: str, parceiro: str) -> Sessao:
    sess = criar_sessao(dono, casa, casa_key, parceiro)
    await _gravar_sessao(sess)
    try:   # poda preguiçosa do que já venceu (a fila vai junto, ON DELETE CASCADE)
        pool = await _pool()
        await pool.execute("DELETE FROM captura_sessao WHERE atividade < $1",
                           _ts(_agora() - SESSAO_TTL))
    except Exception:
        _falhou("podar sessões")
    return sess


async def sessao_por_id_dur(sessao_id: str) -> Sessao | None:
    if not sessao_id:
        return None
    return sessao_por_id(sessao_id) or await _do_banco("sessao_id", sessao_id)


async def conectar_dur(codigo: str) -> Sessao | None:
    alvo = (codigo or "").strip().upper()
    if alvo and not any(s.codigo == alvo for s in list(_SESSOES.values())):
        await _do_banco("codigo", alvo)          # pareado antes de um deploy
    sess = conectar(codigo)
    if sess:
        await _gravar_sessao(sess)
    return sess


async def sessao_por_token_dur(token: str) -> Sessao | None:
    if not token:
        return None
    sess = sessao_por_token(token)
    if not sess:
        achada = await _do_banco("token_hash", _hash_token(token))
        if achada:
            with _LOCK:
                achada.token_ext = token     # o banco só tem o hash; quem provou foi o token
                achada.atividade = _agora()
            sess = achada
    if sess and _agora() - getattr(sess, "_gravada_em", 0.0) > _ATIVIDADE_GRAVA_A_CADA:
        await _gravar_sessao(sess)
    return sess


async def registrar_versao_dur(sess: Sessao, versao: str) -> None:
    antes = getattr(sess, "versao_ext", "")
    registrar_versao(sess, versao)
    if getattr(sess, "versao_ext", "") != antes:
        await _gravar_sessao(sess)


class SessaoEncerrada(Exception):
    """A sessão saiu do banco entre o token ser validado e a captura chegar (2.6, s460)."""


async def adicionar_captura_dur(sess: Sessao, tipo: str, media_type: str, data: str) -> bool:
    """Enfileira no banco. False se a fila (não confirmada) está cheia. Sem banco, a fila
    em memória de antes. Levanta `SessaoEncerrada` se o dashboard encerrou a sessão.

    2.6 (s460, medido em produção às 17:55:41 UTC de 17/11): o dashboard do arrudex encerrou a
    sessão no MESMO instante em que a extensão enviou para ela. O INSERT bateu na FK, o
    `except` abaixo tratou como "banco fora" e guardou a captura na memória de uma sessão que
    ninguém mais lê, respondendo 200: a extensão mostrou "enviado" e a captura sumiu. Sessão
    que não existe mais não é falha do banco: é recusa, e o texto fica guardado na extensão."""
    try:
        pool = await _pool()
        async with pool.acquire() as c:
            async with c.transaction():
                # Serializa por sessão: dois envios simultâneos não estouram o teto juntos.
                viva = await c.fetchval(
                    "SELECT 1 FROM captura_sessao WHERE sessao_id=$1 FOR UPDATE", sess.sessao_id)
                if viva is None:
                    with _LOCK:
                        so_memoria = sess.sessao_id in _SESSOES
                    if not so_memoria:
                        raise SessaoEncerrada(sess.sessao_id)
                    # Sessão criada com o banco fora: nunca teve linha. Fila em memória,
                    # como antes (o `_gravar_sessao` periódico a leva ao banco depois).
                    return adicionar_captura(sess, tipo, media_type, data)
                n = await c.fetchval("SELECT count(*) FROM captura_fila WHERE sessao_id=$1",
                                     sess.sessao_id)
                if n >= MAX_CAPTURAS:
                    return False
                await c.execute(
                    "INSERT INTO captura_fila (id, sessao_id, tipo, media_type, data, recebido) "
                    "VALUES ($1,$2,$3,$4,$5,$6)",
                    secrets.token_hex(6), sess.sessao_id, tipo, media_type, data, _ts(_agora()))
        with _LOCK:
            sess.atividade = _agora()
        return True
    except SessaoEncerrada:
        raise
    except Exception:
        _falhou("enfileirar captura")
        return adicionar_captura(sess, tipo, media_type, data)


async def entregar_capturas(sess: Sessao, ack: list[str] | None) -> list[Captura]:
    """O que o dashboard deve receber agora.

    `ack=None` (dashboard sem o código novo): entrega única, como antes — sai da fila ao ser
    entregue. `ack=[...]` (pode ser lista vazia): apaga as confirmadas e entrega o que nunca
    foi entregue mais o que foi entregue há mais de REENTREGA_APOS sem confirmação."""
    memoria = drenar_capturas(sess)          # o que caiu na memória com o banco fora
    try:
        pool = await _pool()
        async with pool.acquire() as c:
            async with c.transaction():
                if ack:
                    await c.execute(
                        "DELETE FROM captura_fila WHERE sessao_id=$1 AND id = ANY($2::text[])",
                        sess.sessao_id, list(ack))
                if ack is None:
                    rows = await c.fetch(
                        "DELETE FROM captura_fila WHERE sessao_id=$1 "
                        "RETURNING id, tipo, media_type, data, recebido", sess.sessao_id)
                else:
                    rows = await c.fetch(
                        "UPDATE captura_fila SET entregue_em = NOW() WHERE sessao_id=$1 AND "
                        "(entregue_em IS NULL OR entregue_em < NOW() - make_interval(secs => $2)) "
                        "RETURNING id, tipo, media_type, data, recebido",
                        sess.sessao_id, REENTREGA_APOS)
    except Exception:
        _falhou("entregar capturas")
        return memoria
    do_banco = [Captura(id=r["id"], tipo=r["tipo"], media_type=r["media_type"] or "",
                        data=r["data"], recebido=r["recebido"].timestamp())
                for r in sorted(rows, key=lambda r: r["recebido"])]
    return memoria + do_banco


async def encerrar_dur(sessao_id: str) -> None:
    encerrar(sessao_id)
    try:
        pool = await _pool()
        await pool.execute("DELETE FROM captura_sessao WHERE sessao_id=$1", sessao_id)
    except Exception:
        _falhou("encerrar sessão")
