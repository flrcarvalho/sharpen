#!/usr/bin/env python3
"""Auditoria da SUPERFÍCIE DE REGISTRO do SharpenUp (FDC Capital / Planilhador).

Uma casa nova só funciona ponta a ponta se ela estiver registrada em ~12 lugares
espalhados por 4 camadas (backend, front do dashboard, extensão, documentação).
Nada, hoje, garante que as listas concordem entre si — e é exatamente aí que as
sessões se perdem:

  • s191 — KTO estava em `_MODO_POR_CASA` (backend dizia "texto") mas fora de
    `CASAS_CONECTAVEIS` (front) → o botão "Conectar" nascia morto e NADA da
    sessão anterior chegava a rodar.
  • s189 — bet365 fora do `_build_chunks`/pré-dedup → lote inteiro num request só.
  • s192 — bet365 emite `[Código: BR…]`, mas nenhuma regex de `repository.py`
    reconhece o formato → a conferência de cobertura (o guarda contra perda
    silenciosa de chunk, s179) fica DESLIGADA justo na casa de maior volume.

Este script lê as listas reais e cruza. Determinístico, read-only, sem rede.

Uso:
    python tools/audit_sharpenup.py            # todas as casas
    python tools/audit_sharpenup.py KTO BET365 # só as citadas
Saída: relatório legível + exit code 1 se houver qualquer FAIL.
"""
import json
import pathlib
import re
import sys
import unicodedata

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP = ROOT / "app"
EXT = ROOT / "extensor"

MAIN_PY = APP / "main.py"
CAPTURA_PY = APP / "captura.py"
INDEX_HTML = APP / "static" / "index.html"
INICIO_HTML = APP / "static" / "inicio.html"
DATA_JS = APP / "static" / "dash" / "assets" / "js" / "data.js"
POPUP_JS = EXT / "popup.js"
CONTENT_JS = EXT / "content.js"
MANIFEST = EXT / "manifest.json"

# ── Exemplo REAL do código de bilhete que cada casa de captura emite no marcador
# `[Código: …]`. Serve para provar que `repository.py::codigos_do_texto` reconhece o
# formato — é esse gabarito que liga a conferência de cobertura (perda silenciosa de
# chunk, s179). CASA NOVA DE CAPTURA ENTRA AQUI, com um código real do bilhete.
CODIGO_EXEMPLO: dict[str, str] = {
    # id real da conta (o W de 18/08 — "Vasco to qualify" com BIG ODD, stake 50 →
    # retorno 125,00). Formato PRÓPRIO do motor bwin/Entain: alfanumérico de 10,
    # sem separador — reconhecido pela regex GENÉRICA do repository, não por uma
    # regex por casa (achado #5 da auditoria).
    # id real da conta (o W de 29/07 no Vitória x Palmeiras, stake 50 -> retorno 175).
    # Numérico de 7 dígitos, reconhecido pela regex GENÉRICA do repository.
    "LOTTU":      "6512222",
    "SPORTINGBET": "20PGTUNX29",
    # Betboo (s372) — espelho da SportingBet, MESMO espaço de ids do motor bwin/Entain:
    # alfanumérico de 10, sem separador, reconhecido pela regex GENÉRICA do repository. O id
    # abaixo é o único W da conta (16/09/2026, múltipla de 2 pernas de MLB, stake 201 →
    # R$ 1.524,59, conferido no card). ⚠ Como Betão/R7/7Games, um id sozinho NÃO diz de que
    # casa é: as duas casas compartilham o formato. Não há colisão de dedup (`casa` entra na
    # assinatura), mas a amarração casa↔site é o que impede gravar na casa errada.
    "BETBOO":     "20RSMW9KJA",
    "SUPERBET":   "891L-YJ3VAH",
    "BETANO":     "20675937607",
    "BETESPORTE": "190989817",
    "BETFAIR":    "O/25146258/0001775",
    "PINNACLE":   "3089350167",
    "KTO":        "12939510404",
    "TIVO":       "298710215",
    # Betfast é espelho da Tivo e compartilha o espaço de IDs do motor BetConstruct — este é
    # um bilhete real da conta (o W de 22/07, retorno R$ 1.604,28).
    "BETFAST":    "298388575",
    # id real da conta (a perdida de 22/08 com Koef 13,25 — o único dos 9 em que o card e o
    # payload mostram a mesma odd). 3ª casa do motor BetConstruct: mesmo espaço de IDs,
    # numérico de 9 dígitos, como Tivo e Betfast.
    "FAZ1BET":    "301526505",
    # id real da conta (a 1ª perdida de 02/10, Koef 12,235). 4ª casa BetConstruct: mesmo
    # espaço de IDs, numérico de 9 dígitos.
    "MYSTAKE":    "306558258",
    # ⚠ EMPRESTADO da MyStake (s424): a Jack entrou sem conta e sem bilhete na base. É o
    # mesmo espaço de IDs do motor (numérico de 9 dígitos); trocar pelo 1º id real da Jack.
    "JACK":       "306558258",
    # id real da conta (s436): a simples de badminton de 29/10, 75 USD, perdida.
    "GOLDENBET":  "309877580",
    # ⚠ EMPRESTADO da MyStake (s437), como o da Jack: a Locasbet entrou sem conta. Mesmo espaço
    # de IDs do motor (numérico de 9 dígitos); trocar pelo 1º id real da Locasbet.
    "LOCASBET":   "306558258",
    # id real (s476): a dupla Express aberta do pacote de ensino #7 (R$ 90 @ 11,18), lida no card.
    "DONBET":     "315606856",
    "VAIDEBET":   "5234878919",
    # id real da conta (o W de 09/08 na Bahia × Vasco, stake 124 → retorno 198,40). A
    # Esportiva é espelho da VaideBet e compartilha o espaço de IDs do motor Altenar:
    # mesmo formato numérico de 10 dígitos.
    "ESPORTIVA":  "5277832732",
    # id real da conta (o W de 08/08 no Boca × Vélez, stake 30 → retorno 99,00). 3ª casa do
    # motor Altenar: mesmo espaço de IDs, numérico de 10 dígitos.
    "JOGODEOURO": "5273475058",
    # id real da conta (a múltipla W de 02/08 com "Ganhos extra" de R$ 0,15). 4ª casa do
    # motor Altenar: mesmo espaço de IDs, numérico de 10 dígitos.
    "BETPIX365":  "5255274526",
    # id real da conta (o W de 28/08 que pagou R$ 1.727,40 sobre R$ 150 — o mesmo bilhete em
    # que a "SuperMúltipla" de R$ 75,11 faz a odd do card não explicar o retorno). 5ª casa do
    # motor Altenar: mesmo espaço de IDs, numérico de 10 dígitos.
    "ESTRELABET": "5346391363",
    # 6a casa Altenar (s395). Entrou sem conta de teste: o exemplo e o id da Estrela Bet,
    # declarado. Prova o formato numerico de 10 digitos do motor. Trocar na 1a captura.
    "BETREBELS":  "5346391363",
    # 7a casa Altenar (s402). Sem conta de teste: mesmo id declarado da Estrela Bet, que prova
    # o formato numerico de 10 digitos do motor. Trocar na 1a captura.
    "BETMARTINI": "5346391363",
    # 8a casa Altenar (s403). Sem conta de teste: mesmo id declarado da Estrela Bet, que prova
    # o formato numerico de 10 digitos do motor. Trocar na 1a captura.
    "VAVADA":     "5346391363",
    # 9a casa Altenar (s404). Sem conta de teste: mesmo id declarado da Estrela Bet, que prova
    # o formato numerico de 10 digitos do motor. Trocar na 1a captura.
    "KIKOBET":    "5346391363",
    # 10a casa Altenar (s428). Sem conta de teste, mas o codigo e REAL: um dos 25 bilhetes de
    # print que a base ja tinha (Gabriel, 21/10/2026), numerico de 10 digitos do motor.
    "TORNADOBET": "5558042202",
    # 11a casa Altenar (s434). Codigo REAL da conta do Feca (simples ganha, 30/10/2026).
    "SPORTAZA":   "5590494619",
    # 12a casa Altenar (s472). Sem conta de teste, mas o codigo e REAL: um dos 10 bilhetes de
    # print que a base ja tinha (Jaao26, 25/10/2026), numerico de 10 digitos do motor.
    "99PLAY":     "5568493385",
    # 13a casa Altenar (s473). Codigo REAL do pacote de ensino #1 (Gabriel, aberta, 04/12/2026).
    "VELVETSPIN": "5735682361",
    # 14a casa Altenar (s474). Codigo REAL do pacote de ensino #5 (Feca, perdida, 09/12/2026).
    "BETBLUFF":   "5757202546",
    # 15a casa Altenar (s480). Codigo REAL do pacote de ensino #9 (Gabriel, ganha, 15/12/2026).
    "BETAROBET":  "5784598793",
    # 16a casa Altenar (s486). Codigo REAL do pacote de ensino #13 (Feca, ganha, 27/12/2026).
    "WEISS":      "5825922254",
    "BET365":     "JR8714690761I",
    # Motor Rogue (s335) — ids reais das três contas, todos `PurchaseTicketId` numérico de
    # 18 dígitos, reconhecidos pela regex GENÉRICA do repository (não há regex por casa).
    # ⚠ O espaço de ids é COMPARTILHADO entre as três: o `885255718436737024` (7Games) e o
    # `885255808819798016` (R7) nasceram com 22 segundos de diferença. Isso não gera colisão
    # de dedup (`casa` entra na assinatura), mas um id sozinho não diz de que casa é.
    "BETAO":      "872134288308391936",   # o W de futebol, 598,00 → 1.004,64
    "R7":         "885258522240761856",   # o W de 09/09, 250,00 → 612,50 (conferido no card)
    "7GAMES":     "885255718436737024",   # o W de 09/09, 200,00 → 368,00
    # ticket_id real da conta (a Super Odds aberta de 01/08) — formato NXBNAC + 24 dígitos.
    "BETNACIONAL": "NXBNAC000142211281785609607878",
    # id real do BetBy (a ganha de 04/08, R$ 623,01) — numérico de 19 dígitos. ⚠ Os ids da
    # Jonbet são QUASE IDÊNTICOS entre si (…475463 × …475401 diferem em 3 chars): ela fica
    # FORA do snap por edit-distance de `corrigir_codigos_tsv` de propósito — nenhuma das três
    # regexes de lá casa 19 dígitos. A cobertura funciona pelo marcador genérico.
    "JONBET":     "2696533322854707365",
    # id real do BetBy (a ganha de 05/08, R$ 906,00 — `sum` 300 × `total_k` 3,02). Betboom é
    # espelho da Jonbet e compartilha o espaço de IDs do motor: mesmo formato numérico de 19
    # dígitos e, pelo mesmo motivo da Jonbet, FORA do snap por edit-distance.
    "BETBOOM":    "2696881722674520125",
    # id real do BetBy (a ganha de 28/06/2025, R$ 3,00 @1,96 -> R$ 5,88, conferida no
    # card). 3a casa do motor: mesmo formato numerico de 19 digitos e, pelo mesmo motivo
    # da Jonbet/Betboom, FORA do snap por edit-distance de `corrigir_codigos_tsv`.
    "BLAZE":      "2550618250014765290",
    # id real do BetBy na Bet Panda (a ganha de 02/10/2026, 70,00 $ @1,80 -> 126,00 $,
    # conferida no card). 4a casa do motor: mesmo formato numerico de 19 digitos.
    "BETPANDA":   "2717948654752248251",
    # 5a e 6a casas BetBy (s393). Entraram sem conta de teste, entao NAO ha id real delas:
    # o exemplo e o id da Betpanda, declarado. Prova o que importa aqui, que o formato
    # numerico de 19 digitos do motor e reconhecido. Trocar pelo id real na 1a captura.
    "BETFURY":    "2717948654752248251",
    "DUEL":       "2717948654752248251",
    # 7a casa BetBy (s395), mesma situacao: sem conta de teste, id da Betpanda declarado.
    "BETCOIN":    "2717948654752248251",
    # 8a casa BetBy (s470), sem conta de teste: id da Betpanda declarado. Trocar na 1a captura.
    "ROOBET":     "2717948654752248251",
    # UUID real da Dexsport (a ganha de 01/10/2026, 25 usdt @5,03 -> 125,75, conferida no card
    # do SDK). Plataforma propria: o id e o UUID inteiro, sem prefixo.
    "DEXSPORT":   "3345134c-ef5a-4dac-a4cd-1c4344961467",
    # Shuffle (s401): nanoid de 21 (alfanumérico + `_`/`-`), o id do bilhete da conta do
    # Feca (a múltipla de 3 do Padres × Brewers, perdida, odd 14,93856). Reconhecido pela
    # regex GENÉRICA do repository.
    "SHUFFLE":    "Cfn16FgUcNikYecjCrA4j",
    "1WIN":       "337819068",
    # Vave (s425): o "#5435097" do card, a múltipla de 2 perdida de 20/10/2026 (30 USDT @9,19),
    # conta do Feca. Numérico de 7 dígitos.
    "VAVE":       "5435097",
    # 20bet (s428, espelho da Vave): o "#68651106" do card, a múltipla de 3 perdida de 23/10/2026
    # (25 USD @7,36, Lost · Returned · Won). Numérico de 8 dígitos.
    "20BET":      "68651106",
    # Ivibet (s487, espelho da Vave): código REAL do pacote de ensino #15 (Jonathan, ganha, 29/12/2026).
    "IVIBET":     "18304428",
    # Betako (s492, espelho da GiroCerto): código REAL do pacote de ensino #16 (ganha, 30/12/2026).
    "BETAKO":     "47AC4L34TH",
    # Sportsbet.io (s428): o ObjectId que o botão "ID" do card copia, a múltipla de 3 perdida de
    # 25/10/2026 (25 USDT @11,64), conta do Feca. 24 hex, minúsculo.
    "SPORTSBETIO": "6addf2d1bf9e9d0001d7fda3",
    # Stake.com (s428): o "ID da Aposta: 676.297.455" do modal, a props perdida de 23/10/2026
    # (75 USDT @2,27), conta do Feca. Número do `bet.iid`, 9 dígitos.
    "STAKECOM":   "676297455",
    # Thunderpick (s426): a múltipla de 3 da NBA ganha em 22/10/2026 (22,26 EUR @8,41), conta
    # do Feca. `wagerId` com o prefixo de tipo que a extensão põe (C múltipla / S simples).
    "THUNDERPICK": "C2225866",
    # 3et (s441): a dupla ganha de 07/11/2026 (22 USD @6,814, retorno 149,908), conta do Feca.
    # `betId` do bilhete, numérico de 8 dígitos (as pernas têm outra série, que não é código).
    "3ET":        "51776597",
    # Cloudbet (s442): a perdida Bet Builder de 09/11/2026 (30 USDT @6,934), conta do recon.
    # `uuid` da APOSTA (o "ID:" do card expandido), nunca o `positionId` da posição.
    "CLOUDBET":   "225709c2-3e94-467c-9812-37379a7082cf",
    # CopaWin (s451): a ganha de 07/11/2026 (R$ 825 @2,20, retorno R$ 1.815), conta do Jaao26.
    # `id` do bilhete (o `data-bet-id` do card), nunca o `id` do item (a perna).
    "COPAWIN":    "660730",
    # GiroCerto (s455): a ganha de 01/11/2026 (R$ 750 @2,02, recebido R$ 1.515), conta do recon.
    # `code` do bilhete (o do rodapé do card), nunca o `id` UUID.
    "GIROCERTO":  "ZHUUMZ423Z",
    # Oddsturbo (s473): a múltipla ganha do recon de 02/12/2026 (R$ 150, pagou R$ 1.525,97).
    "ODDSTURBO":  "JLV7SD36",
    # Espelhos da Oddsturbo (s481). Códigos REAIS dos pacotes de ensino #10/#11 (perdidas, 16/12/2026).
    "CRAQUEVIP":  "35G6P544",
    "ACERTAGOL":  "37W6C3RX",
    # Jogano (s484): código REAL do pacote de ensino #12 (aberta, 26/12/2026).
    "JOGANO":     "RCMY7YE3",
    # Chute da Sorte (s473): a simples ganha da gravação de ensino #2 (R$ 310 @ 2,81, pagou 871,10).
    "CHUTEDASORTE": "V5A8NSCQ",
    # Superscore (s474): a simples ganha de basquete da gravação de ensino #3 (R$ 825 @ 2,06, pagou 1.699,50).
    "SUPERSCORE": "79KGCXX8",
    # Super Beteiros (s474): a dupla ganha da gravação de ensino #4 (R$ 400 @ 4,83, pagou 1.932).
    "SUPERBETEIROS": "OQ-RFGR-DE32",
    # DeuSorte (s475): a simples aberta de tênis da gravação de ensino #6 (R$ 400 @ 2,5).
    "DEUSORTE": "sb_4gjayra47j3wgp80mr8c",
    # Epicbet (s462): a ganha de 20/11/2026 (40 USDT @7,14, payout 285,6), conta do recon.
    # `sequence` (o "ID" do card), nunca o `bet.id` (39939822).
    "EPICBET":    "11",
    # Vem com Sorte (s467): a múltipla ganha de 25/11/2026 (R$ 250 @6,5958 com Combo Boost,
    # retorno R$ 1.648,95), conta do recon. `id` da aposta, 7 dígitos.
    "VEMCOMSORTE": "3602620",
    # `internal_bet_id` real da conta (a perdida de 07/08, stake R$18,88 @3,95) — numérico de
    # 7 dígitos. ⚠ É o ID que o CARD estampa; o `ticket_id` (11 dígitos) NÃO vai para o
    # marcador, senão print e captura gerariam códigos diferentes para o mesmo bilhete.
    "STAKE":      "8342050",
    # Código real da conta (a ganha de 15/08 que pagou R$ 550,45) — numérico de 17 dígitos.
    # ⚠ Como os da Jonbet/Betboom, os códigos da Pitaco são QUASE IDÊNTICOS entre si
    # (…632231 × …632214, sequenciais por segundo de colocação): ela fica FORA do snap por
    # edit-distance de `corrigir_codigos_tsv` — e fica de graça, porque nenhuma das regexes
    # que alimentam o snap casa 17 dígitos (`_ID_BETESPORTE_RE` para em 12). A cobertura
    # funciona pelo marcador genérico `_ID_MARCADOR_RE`.
    "PITACO":     "80010000038631931",
    # ticketId real da conta (o sistema `Doublesx 3` ganho de 16/08, R$ 332,41 sobre R$ 303) —
    # numérico de 9 dígitos, o mesmo número que o card estampa com `#`. Cai no
    # `_ID_BETESPORTE_RE` (\d{6,12}), e o gate `_ID_MINLEN=16` barra o snap por edit-distance
    # nesses códigos curtos: código errado vira "incerto", nunca é corrompido.
    "NOVIBET":    "474269610",
    # BetId real da conta (a W de 26/08 com perna anulada: stake 150 -> retorno 621,25).
    # Numerico de 8 digitos, o mesmo numero que o card estampa. Cai no `_ID_BETESPORTE_RE`
    # (\d{6,12}), e o gate `_ID_MINLEN=16` barra o snap por edit-distance nesses codigos
    # curtos: codigo errado vira "incerto", nunca e corrompido.
    "1XBET":      "16108953",
    # Espelhos da 1xBet (s391): BetIds reais conferidos no card de cada casa.
    "SAPPHIREBET": "88153060447",
    "PARIPESA":   "88194577145",
    "MEGAPARI":   "88192410319",
    "1XBIT":      "88342462855",
    # MelBet (s420): o único código da base, lido de PRINT (`codigo_ocr`). Mesma série de 11
    # dígitos das outras espelho.
    "MELBET":     "88772424445",
    # Bolsa de Aposta: o Exchange usa 9 dígitos e o Sportsbook 18. Séries distintas na mesma
    # casa — o gabarito aqui é o do Exchange, que é onde estão 418 dos 435 bilhetes.
    "BOLSADEAPOSTA": "119530135",
    # Betbra (s343) — casa espelho da Bolsa, mesmas duas series. O gabarito e o Exchange,
    # onde estao 403 dos 413 bilhetes da conta. ⚠ A serie do Exchange da Betbra tem 7-8
    # digitos e a da Bolsa tem 9: mesma plataforma, contadores INDEPENDENTES por casa. O id
    # abaixo e o `lose` de 08/09/2026 (Boca Juniors vs Sao Paulo, stake 40, odd 13).
    "BETBRA":     "12536715",
}

# Casas de captura cuja ingestão é condicional no backend (o texto pode vir do
# fluxo legado, sem marcador) — não exigimos presença literal nas tuplas do main.py.
CONDICIONAIS_NO_BACKEND = {"BETFAIR"}

# ── Ficha Sharpen: TODA casa de captura sai da IA pelo adaptador da família (s427) ──
# A Thunderpick (s426) e a Vave (s425) entraram com inject, formatador e cru, e SEM adaptador:
# o cru chegava, nenhum virava Ficha e cada bilhete ia à IA (exportação lenta). O Feca: "TODAS
# AS CASAS PRECISAM ESTAR ASSIM". A família é o prefixo do inject (`vv_inject.js` → `vv`) e o
# adaptador mora em `app/adaptadores/<família>.py`, registrado em `ADAPTADORES`.
#
# Famílias sem adaptador POR DECISÃO, com data e cenário (regra de morte §2). Fora desta lista,
# casa de captura sem adaptador é FAIL.
FAMILIAS_SEM_ADAPTADOR = {
    # Feca, 23/10/2026: as casas .bet.br "não estão sendo usadas por ninguém no momento,
    # precisa aguardar a legislação liberar. Deixar tudo pronto, porém em banho maria".
    # Nenhuma delas gravou cru até hoje (BACKLOG §4.0p).
    "b3": "banho-maria .bet.br (Bet365)", "bda": "banho-maria .bet.br (Bolsa de Aposta, Betbra)",
    "be": "banho-maria .bet.br (BetEsporte)", "bf": "banho-maria .bet.br (Betfair)",
    "bn": "banho-maria .bet.br (Betano)", "bnc": "banho-maria .bet.br (Betnacional)",
    "kto": "banho-maria .bet.br (KTO)", "lt": "banho-maria .bet.br (Lottu)",
    "nv": "banho-maria .bet.br (Novibet)", "pn": "banho-maria .bet.br (Pinnacle)",
    "pt": "banho-maria .bet.br (Pitaco)", "rg": "banho-maria .bet.br (7Games, Betão, R7)",
    "sb": "banho-maria .bet.br (Superbet)", "spb": "banho-maria .bet.br (Sportingbet, Betboo)",
    "stk": "banho-maria .bet.br (Stake)",
}
ADAPTADORES_PY = APP / "adaptadores" / "__init__.py"


# ── leitura das listas reais ──────────────────────────────────────────────────

def _txt(p: pathlib.Path) -> str:
    return p.read_text(encoding="utf-8")


def casas_display() -> dict[str, str]:
    """`_CASA_DISPLAY` do main.py: CHAVE_MAIUSCULA -> Nome Canônico."""
    src = _txt(MAIN_PY)
    m = re.search(r"_CASA_DISPLAY[^=]*=\s*\{(.*?)\n\}", src, re.DOTALL)
    if not m:
        raise SystemExit("FATAL: não achei _CASA_DISPLAY em app/main.py")
    return dict(re.findall(r'"([A-Z0-9]+)":\s*"([^"]+)"', m.group(1)))


def modo_por_casa() -> dict[str, str]:
    src = _txt(CAPTURA_PY)
    m = re.search(r"_MODO_POR_CASA\s*=\s*\{(.*?)\}", src, re.DOTALL)
    return dict(re.findall(r'"([A-Z0-9]+)":\s*"(\w+)"', m.group(1))) if m else {}


def hosts_backend() -> dict[str, set[str]]:
    src = _txt(CAPTURA_PY)
    m = re.search(r"_HOSTS_POR_CASA\s*=\s*\{(.*?)\n\}", src, re.DOTALL)
    out: dict[str, set[str]] = {}
    if m:
        for chave, corpo in re.findall(r'"([A-Z0-9]+)":\s*\(([^)]*)\)', m.group(1)):
            out[chave] = set(re.findall(r'"([^"]+)"', corpo))
    return out


def hosts_popup() -> dict[str, set[str]]:
    src = _txt(POPUP_JS)
    m = re.search(r"const CASA_HOSTS\s*=\s*\{(.*?)\n\}", src, re.DOTALL)
    out: dict[str, set[str]] = {}
    if m:
        for nome, corpo in re.findall(r'"([^"]+)":\s*\[([^\]]*)\]', m.group(1)):
            out[nome] = set(re.findall(r'"([^"]+)"', corpo))
    return out


def conectaveis() -> set[str]:
    m = re.search(r"const CASAS_CONECTAVEIS\s*=\s*new Set\(\[(.*?)\]\)", _txt(INDEX_HTML), re.DOTALL)
    return set(re.findall(r"'([A-Z0-9]+)'", m.group(1))) if m else set()


def normaliza_conectavel() -> str:
    """A normalização que `_casaConectavel` aplica ANTES de consultar o Set.

    Existe porque estar na lista NÃO basta: o front consulta com a casa **como está no
    banco** (o display, `Jogo de Ouro`), enquanto as chaves do Set são as do
    `_CASA_DISPLAY`, sem espaço. Até a s256 toda casa de captura tinha nome de uma palavra
    e `.toUpperCase()` bastava; a Jogo de Ouro foi a primeira composta e o botão "Conectar"
    nasceu desabilitado **com a casa devidamente registrada** — o audit passava verde
    porque conferia a lista, não o runtime. Devolve "" se a função sumiu/mudou de forma.
    """
    m = re.search(r"function _casaConectavel\(casa\)\s*\{\s*return CASAS_CONECTAVEIS\.has\((.*?)\);", _txt(INDEX_HTML))
    return m.group(1) if m else ""


def display_casa_conectavel(display: str) -> bool:
    """Simula `_casaConectavel(display)` do front — o teste que faltava.

    As transformações são LIDAS da expressão real (`normaliza_conectavel`), nunca
    presumidas: quando o front ganhou o `normalize('NFD')` para tratar acento (s335, o
    `Betão`), este simulador tinha de acompanhar — senão ele reprovaria uma casa que o
    runtime aceita, que é o falso VERMELHO simétrico do bug que ele existe para pegar.
    """
    expr = normaliza_conectavel()
    chave = display
    # Remove diacríticos, como o front faz desde a s335 (`Betão` → `BETAO`).
    if "normalize" in expr:
        chave = "".join(c for c in unicodedata.normalize("NFD", chave)
                        if not unicodedata.combining(c))
    chave = chave.upper()
    if "replace" in expr:                      # tira espaços, como o front faz hoje
        chave = re.sub(r"[\s.]+" if r"[\s.]" in expr else r"\s+", "", chave)   # e o ponto (s428)
    return chave in conectaveis()


def bloco(src: str, nome: str, abre: str = "{", fecha: str = "}") -> str:
    """Corpo textual do literal `nome = { … }` (primeiro fechamento em coluna 0/1)."""
    m = re.search(re.escape(nome) + r"\s*=\s*" + re.escape(abre) + r"(.*?)\n\s*" + re.escape(fecha),
                  src, re.DOTALL)
    return m.group(1) if m else ""


_CHAVE_JS = re.compile(r"""(?:[{,]|^)\s*(?:'([^']+)'|"([^"]+)"|([A-Za-z_$][\w$]*))\s*:""", re.M)


def chaves_js(corpo: str) -> set[str]:
    """Chaves de um objeto JS (aspas simples/duplas ou identificador nu).

    Vários mapas do projeto põem MAIS DE UMA chave por linha (`SUPERBET: 'Superbet',
    BET365: 'Bet365',`) — por isso a âncora é `{`/`,`/início de linha, não só o início.
    Comentários saem antes: uma linha `// … no dashboard):` casaria como chave.
    """
    limpo = re.sub(r"//[^\n]*", "", corpo)
    return {a or b or c for a, b, c in _CHAVE_JS.findall(limpo)}


def tuplas_backend_com(chave: str) -> tuple[bool, bool]:
    """(está no chunker, está no pré-dedup) do main.py.

    Desde a s194 as duas decisões saem da MESMA lista nomeada `_CASAS_MARCADOR_CODIGO` — antes
    eram duas tuplas literais repetidas a ~1100 linhas de distância, e foi assim que a Pinnacle
    ficou fora das duas. Aqui conferimos as três coisas: a casa está na lista, e cada um dos
    dois pontos de uso realmente CONSULTA a lista (ninguém re-inlinou um literal).
    """
    src = _txt(MAIN_PY)
    m = re.search(r"_CASAS_MARCADOR_CODIGO\s*=\s*frozenset\(\{(.*?)\}\)", src, re.DOTALL)
    if not m:                                    # lista sumiu → não dá para afirmar nada
        return False, False
    na_lista = f'"{chave}"' in m.group(1)
    usa_chunker = bool(re.search(r"casa_key\.upper\(\) in _CASAS_MARCADOR_CODIGO:", src))
    usa_predup = bool(re.search(r"if casa_key\.upper\(\) in _CASAS_MARCADOR_CODIGO or", src))
    return (na_lista and usa_chunker), (na_lista and usa_predup)


def injects_popup() -> dict[str, str]:
    """Dispatch do popup: Nome Canônico -> arquivo de inject."""
    src = _txt(POPUP_JS)
    # O mapa vai até o `: null;` final. Até a s420 o recorte era de 900 caracteres fixos e lia
    # 10 das 45 casas: a conferência do manifest abaixo ficava cega para as outras 35.
    i = src.find("const inj =")
    trecho = src[i:src.find(": null;", i)]
    return dict(re.findall(r'casa === "([^"]+)"\s*\?\s*"([\w.]+)"', trecho))


def manifest_injects() -> dict[str, list[str]]:
    """arquivo de inject -> lista de matches declarados no manifest."""
    man = json.loads(_txt(MANIFEST))
    out: dict[str, list[str]] = {}
    for cs in man.get("content_scripts", []):
        for js in cs.get("js", []):
            out.setdefault(js, []).extend(cs.get("matches", []))
    return out


def content_dispatch() -> set[str]:
    """Casas com ramo próprio em `iniciarRobo` (senão caem no roboScroll genérico)."""
    src = _txt(CONTENT_JS)
    ini = src.find("async function iniciarRobo()")
    fim = src.find("async function roboScroll(", ini)
    return set(re.findall(r'casa === "(\w+)"', src[ini:fim]))


def chave_runtime_content(display: str) -> str:
    """O valor que a variável `casa` do `iniciarRobo` REALMENTE assume para este display.

    O `content.js` recebe do pareamento o NOME DE EXIBIÇÃO (`Jogo de Ouro`), não a chave
    (`JOGODEOURO`), e normaliza antes de comparar. Reproduzimos a normalização real lendo a
    linha do código — se ela mudar, o audit acompanha em vez de mentir.

    Sem isto o audit era um espelho: comparava o literal `casa === "jogodeouro"` com a chave
    `JOGODEOURO.lower()` — a mesma string, dos dois lados, e nunca o valor de runtime. Foi
    assim que a Jogo de Ouro passou verde enquanto raspava o rodapé do site (s256).
    """
    m = re.search(r'const casa = \(cfg\.casa \|\| ""\)\.toLowerCase\(\)(.*?);', _txt(CONTENT_JS))
    expr = m.group(1) if m else ""
    v = display.lower()
    if "replace" in expr:                      # tira espaços, como o content.js faz hoje
        v = re.sub(r"[\s.]+" if r"[\s.]" in expr else r"\s+", "", v)   # e o ponto (s428)
    return v


def content_diag() -> set[str]:
    """Casas com entrada no mapa de autodiagnóstico (0 bilhetes → causa provável)."""
    src = _txt(CONTENT_JS)
    m = re.search(r"const diag = \{(.*?)\}\[casa\]", src, re.DOTALL)
    # ⚠ A chave pode vir ENTRE ASPAS, e às vezes ela é obrigada a vir. A 1xBet (s298) é a
    # primeira casa cujo nome começa com dígito, e `1xbet: {` é erro de sintaxe em JS —
    # identificador não começa com número. Sem aceitar a forma citada, o audit acusaria
    # "sem entrada no autodiagnóstico" para uma entrada que está lá e funciona.
    return set(re.findall(r"(?m)^\s*[\"']?(\w+)[\"']?:\s*\{", m.group(1))) if m else set()


def codigo_reconhecido(exemplo: str) -> bool:
    """`repository.py::codigos_do_texto` enxerga esse formato de código?"""
    sys.path.insert(0, str(APP))
    try:
        from repository import codigos_do_texto  # noqa: PLC0415
    except Exception as e:                                    # pragma: no cover
        print(f"  (aviso: não consegui importar repository.py: {e})")
        return True                                           # não acusa falso positivo
    return bool(codigos_do_texto(f"[Código: {exemplo}]"))


# ── auditoria por casa ────────────────────────────────────────────────────────

def adaptadores_registrados() -> set[str]:
    """As famílias do dict `ADAPTADORES` (lido do texto, sem importar o app) que têm o .py."""
    m = re.search(r"^ADAPTADORES\s*=\s*\{([^}]*)\}", _txt(ADAPTADORES_PY), re.M)
    fams = set(re.findall(r"[\"']([a-z0-9]+)[\"']\s*:", m.group(1))) if m else set()
    return {f for f in fams if (APP / "adaptadores" / f"{f}.py").exists()}


def familia_da_casa(chave: str, display: str, ctx: dict) -> str | None:
    """O prefixo do inject que escuta a casa: pelo popup, senão pelo host no manifest."""
    inj = ctx["inj_popup"].get(display)
    if not inj:
        hb = ctx["hosts_back"].get(chave, set())
        inj = next((f for f, ms in ctx["inj_manifest"].items()
                    if any(h in m for h in hb for m in ms)), None)
    return inj[: -len("_inject.js")] if inj and inj.endswith("_inject.js") else None


def auditar(chave: str, display: str, ctx: dict) -> list[tuple[str, str]]:
    a: list[tuple[str, str]] = []
    modo = ctx["modos"].get(chave, "print")

    # ── camada IA / dashboard (vale para TODA casa) ──
    if not (ROOT / "casas" / f"CASA_{chave}.md").exists():
        a.append(("WARN", f"sem casas/CASA_{chave}.md (roda em modo cego — ok, mas sem tradução fina)"))
    if chave not in ctx["nomes_html"]:
        a.append(("FAIL", "ausente em index.html NOMES"))
    for rotulo, chaves in (("index.html DOMINIOS", ctx["dominios_html"]),
                           ("dash/data.js CASA_ICONS", ctx["icons_js"]),
                           ("dash/data.js HOUSE_DOMAIN", ctx["house_js"]),
                           ("inicio.html CASA_DOMAIN", ctx["dominio_inicio"])):
        if display not in chaves:
            a.append(("WARN", f"'{display}' ausente em {rotulo} (favicon quebrado nessa tela)"))

    if modo != "texto":
        return a   # casa de print: acaba aqui (não usa robô nem inject)

    # ── camada de captura (só casas de robô) ──
    hb = ctx["hosts_back"].get(chave)
    if not hb:
        a.append(("FAIL", "modo 'texto' sem entrada em captura.py _HOSTS_POR_CASA "
                          "(o backstop casa↔site do servidor fica cego)"))
    if chave not in ctx["conectaveis"]:
        a.append(("FAIL", "ausente em index.html CASAS_CONECTAVEIS → o botão 'Conectar' "
                          "nasce DESABILITADO e nada da captura roda (bug da s191)"))
    # Estar na lista NÃO basta: o front consulta com o DISPLAY vindo do banco
    # (`parceiroSelecionado.casa`), não com a chave. Casa de nome composto quebrava aqui
    # com tudo "registrado" — foi o botão morto da Jogo de Ouro na s256.
    elif not display_casa_conectavel(display):
        a.append(("FAIL", f"'{display}' não passa por `_casaConectavel()` em runtime "
                          f"(o front consulta com o nome do banco, não com a chave '{chave}') → "
                          "botão 'Conectar' DESABILITADO mesmo com a casa registrada"))
    hp = ctx["hosts_popup"].get(display)
    if hp is None:
        a.append(("WARN", f"'{display}' ausente em popup.js CASA_HOSTS "
                          "(sem a mensagem amigável de 'aba errada'; não bloqueia)"))
    elif hb and hp != hb:
        a.append(("FAIL", f"popup.js CASA_HOSTS {sorted(hp)} ≠ captura.py _HOSTS_POR_CASA {sorted(hb)}"))

    # ⚠ O que importa é o valor de RUNTIME, não a chave: o content.js recebe o display do
    # pareamento. Casa de nome composto cai no roboScroll genérico — e o robô genérico não
    # falha, ele RASPA A PÁGINA (na s256 a Jogo de Ouro mandou o rodapé do site para a IA).
    runtime = chave_runtime_content(display)
    if runtime not in ctx["dispatch"]:
        a.append(("FAIL", f'content.js iniciarRobo() sem ramo para `casa === "{runtime}"` '
                          f'(o valor real que "{display}" assume em runtime) → cai no '
                          "roboScroll genérico e RASPA A PÁGINA em vez de falhar"))
    if runtime not in ctx["diag"]:
        a.append(("WARN", "sem entrada no mapa de autodiagnóstico do content.js "
                          "(0 bilhetes vira aviso genérico, sem causa provável)"))

    inj = ctx["inj_popup"].get(display)
    if inj:
        if not (EXT / inj).exists():
            a.append(("FAIL", f"popup.js aponta para {inj}, que não existe em extensor/"))
        matches = ctx["inj_manifest"].get(inj)
        if not matches:
            a.append(("FAIL", f"{inj} não está declarado no manifest.json content_scripts → "
                              "só injeta via popup (aba já aberta antes falha em silêncio)"))
        elif hb:
            faltando = [h for h in hb if not any(h in m for m in matches)]
            if faltando:
                a.append(("WARN", f"manifest.json não cobre {faltando} para {inj}"))

    chunker, predup = ctx["tuplas"](chave)
    if chave not in CONDICIONAIS_NO_BACKEND:
        if not chunker:
            # Sem a tupla o texto ainda fatia pelo fallback `\n\n` (os robôs juntam os
            # blocos com linha em branco), então HOJE costuma funcionar. É WARN e não
            # FAIL por isso — mas é frágil: um bloco que contenha linha em branco vira
            # dois bilhetes. O marcador `[Código:]` é a fronteira certa (bug da s189).
            a.append(("WARN", "ausente na tupla do chunker (main.py _build_chunks) → fatia "
                              "pelo fallback frágil `\\n\\n` em vez do marcador [Código:]"))
        if not predup:
            a.append(("FAIL", "ausente na tupla do pré-dedup (main.py) → paga IA de novo "
                              "por TODO bilhete já resolvido no banco a cada recaptura"))

    if modo == "texto":
        fam = familia_da_casa(chave, display, ctx)
        if fam is None:
            a.append(("WARN", "não achei o inject da casa (popup nem manifest): a família da "
                              "Ficha não pôde ser conferida"))
        elif fam not in ctx["adaptadores"] and fam not in FAMILIAS_SEM_ADAPTADOR:
            a.append(("FAIL", f"família `{fam}` sem adaptador da Ficha (app/adaptadores/{fam}.py "
                              "+ ADAPTADORES) → todo bilhete desta casa vai à IA, lento e caro. "
                              "Casa nova entra com adaptador, testes, backtest e virada "
                              "(/sharpenup-casa Fase 6b)"))

    ex = CODIGO_EXEMPLO.get(chave)
    if not ex:
        a.append(("WARN", "sem exemplo de código em tools/audit_sharpenup.py CODIGO_EXEMPLO "
                          "(não dá para provar que a conferência de cobertura funciona)"))
    elif not codigo_reconhecido(ex):
        a.append(("FAIL", f"repository.py não reconhece o código '{ex}' → conferência de "
                          "cobertura DESLIGADA nesta casa (perda silenciosa de chunk passa batido)"))
    return a


def main(argv: list[str]) -> int:
    display = casas_display()
    ctx = {
        "modos": modo_por_casa(),
        "hosts_back": hosts_backend(),
        "hosts_popup": hosts_popup(),
        "conectaveis": conectaveis(),
        "nomes_html": chaves_js(bloco(_txt(INDEX_HTML), "const NOMES")),
        "dominios_html": chaves_js(bloco(_txt(INDEX_HTML), "const DOMINIOS")),
        "icons_js": chaves_js(bloco(_txt(DATA_JS), "CASA_ICONS")),
        "house_js": chaves_js(bloco(_txt(DATA_JS), "HOUSE_DOMAIN")),
        "dominio_inicio": chaves_js(bloco(_txt(INICIO_HTML), "const CASA_DOMAIN")),
        "dispatch": content_dispatch(),
        "diag": content_diag(),
        "inj_popup": injects_popup(),
        "inj_manifest": manifest_injects(),
        "tuplas": tuplas_backend_com,
        "adaptadores": adaptadores_registrados(),
    }

    alvos = [c.upper() for c in argv] if argv else sorted(display)
    desconhecidas = [c for c in alvos if c not in display]
    for c in desconhecidas:
        print(f"  ?    {c}: não existe em _CASA_DISPLAY (app/main.py)")
    alvos = [c for c in alvos if c in display]

    modo = ctx["modos"]
    captura = [c for c in alvos if modo.get(c) == "texto"]
    print(f"Casas registradas: {len(display)}  ·  auditadas: {len(alvos)}  "
          f"·  de captura (robô): {len(captura)}\n")

    total_fail = 0
    for chave in alvos:
        achados = auditar(chave, display[chave], ctx)
        fails = [x for x in achados if x[0] == "FAIL"]
        total_fail += len(fails)
        rotulo = "robô" if modo.get(chave) == "texto" else "print"
        if not achados:
            print(f"  OK   {chave} ({rotulo})")
        else:
            print(f"  {'FAIL' if fails else 'WARN'} {chave} ({rotulo})")
            for sev, msg in achados:
                print(f"         [{sev}] {msg}")
    print()
    if total_fail:
        print(f"RESULTADO: {total_fail} FAIL(s) — a casa NÃO está registrada por inteiro.")
        return 1
    print("RESULTADO: sem FAILs. (WARNs são cosméticos/diagnóstico — avaliar caso a caso.)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
