"""Dicionário de termos da casa (`04_DICIONARIO.md`; s411, 12/10/2026).

A Ficha traz esporte e mercado como a CASA escreve (`esporte_casa`, `mercado_casa`). A planilha
precisa do esporte e da categoria do Sharpen. Este módulo traduz um pelo outro, sem IA, pela
tabela `dicionario_termos`, que nasce dos PARES que já existem: para o mesmo código, o termo do
cru contra o esporte e a categoria que a IA gravou em `bilhetes` (`04 §3`, semente automática;
quem semeia é `scripts/semear_dicionario.py`).

Regra do Feca (12/10): **termo sem par conhecido vai para a IA, como hoje.** `traduzir` devolve
o que faltou, e a virada (`app/virada.py`) não grava aquela aposta: o texto dela segue para a
IA. Nada aqui inventa categoria.

Como a linha da planilha sai da Ficha (as regras são as que a IA segue hoje, medidas contra o
banco pela régua antes de cada virada):
  • esporte: cada perna traduzida; esportes diferentes, ou 3+ jogos diferentes, = `Múltiplos`
    (`MASTER_ESPORTES §2`);
  • categoria: múltipla e sistema = `Múltipla`; simples = o mercado traduzido. Mercado com
    duas decisões da IA no banco não entra pelo mercado sozinho: entra pelo par mercado +
    seleção, quando ESSE par é unânime.

D24 (s412): **o termo entra com 1 voto e o erro se conserta depois** (`corrigir_termo`, origem
`feca`, que regrava as apostas da Ficha do mês corrente; o passado não, D10/D23). Por isso a
semente tem proteções (R27, pesquisa 001): só aprende valor que está no Master
(`app/taxonomia.py`), ignora aposta editada à mão (`correcoes` com campo `esporte`, `aposta` ou
`descricao`) e nunca aprende termo VAGO (`VAGOS`). E `Total` sem qualificador não é termo, é regra
(`categoria_do_total`): a categoria principal do esporte.

s413 (Feca, 12/10): **chamada extra à IA só para a descrição, nunca.** O dicionário tem um terceiro
tipo, `descricao`: o mercado da casa (sem lado, sem linha) → o nome do mercado no padrão do
Sharpen, aprendido da descrição que a IA escreveu, perna a perna (`app/descricao_ficha.py`).
E a semente decide pela MAIORIA quando ela tem 90% ou mais dos votos (P7 do parecer 013): o voto
isolado vai para a lista de revisão (`semente_log.revisao`), não derruba o termo.
"""
from __future__ import annotations

import re

_NUM = re.compile(r"\d+(?:[.,]\d+)*")
MULTIPLOS = "Múltiplos"
MULTIPLA = "Múltipla"
SEP = " | "                      # chave mercado + seleção

# Termos VAGOS (s412): nunca entram no dicionário e sempre vão para a IA. `especiais` virou
# `Futebol` para todas as casas com 1 voto (7Games, bet de Futebol e Tênis juntos). D36 (Feca,
# 19/10): `sporttypeid 300` é a gaveta de especiais da Altenar, não um esporte (`content.js`,
# `CASA_ESPORTIVA §12.2`); tinha virado `E-Sports` com 1 voto no `*` e na ESPORTIVA. A D37 (18/10),
# que punha o `sporttypeid 34` e o `31` aqui, foi revogada pela D49 (abaixo).
VAGOS = frozenset({"especiais", "sporttypeid 300"})

# D49 (Feca, 11/11/2026; revoga a D37): o número da Altenar É esporte. Em todo o cru guardado
# (14.928 pernas) cada `sportTypeId` anda com um `sportId` só, e os jogos confirmam o nome
# (`Auditorias/consultoria_ficha_2026-10/medicoes/2026-11-10_rc45_lista.md`). Vale para todas as
# casas (`*`) com o peso de uma correção do Feca: `carregar` põe esta camada embaixo das linhas
# `origem='feca'` do banco (uma correção gravada ainda vence) e a semente não aprende por cima.
#
# s464 (pedido do Feca, 22/11/2026): `18` = Floorball, pela mesma régua. O menu da Altenar
# medido em `CASA_ESPORTIVA §12` já dizia `18 Floorball`; ficou cru só porque Floorball não
# tinha valor oficial, e a D33 (19/10) o criou no MASTER. O único bilhete com o 18 em todo o
# cru guardado (Vavada 5679661219, Hawks Helsinki vs. Westend Indians, dois clubes da liga
# finlandesa de floorball) travou a Ficha e foi à IA, que errou a linha três vezes.
ESPORTE_D49 = {"sporttypeid 34": "Tênis de Mesa", "sporttypeid 31": "Críquete",
               "sporttypeid 23": "Futsal", "sporttypeid 82": "Rugby",
               "sporttypeid 18": "Floorball"}

# `Total` SEM qualificador (s412, Feca): a categoria principal do esporte. Esporte fora daqui:
# a IA decide. Tênis e Vôlei dependem da linha: até 4,5 é Sets.
TOTAL = "total"
TIME_TOTAL = "{time} total"            # s465: o total de UM time, sem o sufixo de prorrogação
# s465 (consultoria, 02/12/2026): mercado de jogador cuja categoria depende da LINHA, que não
# está no mercado. Gol de jogador no hóquei é `Anytime` na linha 0.5 e `Player Props` numa
# linha numérica (`MASTER_APOSTAS` §3 Anytime e §6 Futebol). Não traduz nem vota em chave
# nenhuma de categoria: vai sempre à IA. Sem isso, a chave do jogador (`<nome> goals`)
# aprenderia com 1 voto e passaria a valer para qualquer linha.
JOGADOR_PELA_LINHA = frozenset({"{jogador} goals"})
_TOTAL_POR_ESPORTE = {"Futebol": "Gols", "Hóquei": "Gols", "Handebol": "Gols",
                      "Basquete": "Pontos", "Futebol Americano": "Pontos"}
_TOTAL_POR_LINHA = {"Tênis": ("Sets", "Games"), "Vôlei": ("Sets", "Pontos")}
_OVER_UNDER = re.compile(r"^(over|under|acima|abaixo|mais|menos)(?:\s+de)?\s*([\d.,]+)?$", re.I)
_LADO = {"over": "Over", "acima": "Over", "mais": "Over",
         "under": "Under", "abaixo": "Under", "menos": "Under"}


def _linha_num(p: dict) -> float | None:
    for v in (p.get("linha"), p.get("selecao_casa")):
        m = _NUM.search(str(v or ""))
        if m:
            try:
                return float(m.group(0).replace(",", "."))
            except ValueError:
                return None
    return None


def categoria_do_total(esporte: str | None, p: dict) -> str | None:
    """A categoria do `Total` sem qualificador. None = a IA decide."""
    if esporte in _TOTAL_POR_ESPORTE:
        return _TOTAL_POR_ESPORTE[esporte]
    if esporte in _TOTAL_POR_LINHA:
        linha = _linha_num(p)
        if linha is None:
            return None
        ate, acima = _TOTAL_POR_LINHA[esporte]
        return ate if linha <= 4.5 else acima
    return None


def _jogo_v(ev: str) -> str:
    """`A vs B` / `A vs. B` / `A - B` (1xBet, 1win) → `A v B` (o separador do `MASTER_OUTPUT`),
    pelo mesmo `descricao_ficha.jogo` da descrição; evento que não é confronto fica como veio.
    s416: só trocava o `vs`, e o total puro da 1win saía `[FK Atyrau - Fc Yelimai]`."""
    import descricao_ficha
    return descricao_ficha.jogo(ev) or re.sub(r"\s+vs\.?\s+", " v ", ev or "")


# D43 (Feca, 01/11/2026; formato aprovado nas 5 linhas): o Bet Builder da Sportsbet.io é UMA perna
# `Bet Builder` com as seleções juntas por `;`, cada uma `<Estatística> do jogador - <Jogador> <N>+
# (Partida)`. Medido nos 52 bilhetes da casa (25 a 31/10): só Pontos, Rebotes e Assistências, todos
# de "Partida". Fora disso, a perna não tem forma própria e grava com o texto da casa (D40).
BET_BUILDER = "bet builder"
# s465: a Altenar escreve `BetBuilder` (normalizado `betbuilder`); é o mesmo mercado da D43.
_GRAFIAS_BB = frozenset({BET_BUILDER, "betbuilder"})


def _eh_bet_builder(merc: str) -> bool:
    return merc in _GRAFIAS_BB
_BB_SEL = re.compile(r"^(?P<stat>Pontos|Rebotes|Assistências) do jogador - (?P<jog>.+?) "
                     r"(?P<n>\d+\+) \(Partida\)$")


def descricao_bet_builder(p: dict) -> str | None:
    """`Amen Thompson - 10+ Rebotes / 10+ Pontos [Houston Rockets v Oklahoma City Thunder]`: o
    mesmo jogador junta os mercados com ` / `, na ordem da casa (`MASTER_DESCRICAO §16`);
    jogadores diferentes vão com ` // `, e o colchete é um só. None = alguma seleção fora do
    padrão medido."""
    grupos: list[tuple[str, list[str]]] = []
    for parte in str(p.get("selecao_casa") or "").split(";"):
        m = _BB_SEL.match(_limpo(parte))
        if not m:
            return None
        item = f"{m.group('n')} {m.group('stat')}"
        if grupos and grupos[-1][0] == m.group("jog"):
            grupos[-1][1].append(item)
        else:
            grupos.append((m.group("jog"), [item]))
    if not grupos:
        return None
    ev = _limpo(p.get("evento"))
    corpo = " // ".join(f"{jog} - {' / '.join(itens)}" for jog, itens in grupos)
    return f"{corpo} [{_jogo_v(ev)}]" if ev else corpo


def descricao_perna(p: dict) -> str | None:
    """Descrição de perna com forma própria (s412, Feca). None = a forma geral da virada.
      • `Total` sem qualificador: `Over X.X [A v B]`;
      • `Winner. Quarter N` e `Vencedor. Quarto N` (DEX): `Time X - NQ [A v B]` (é ML);
      • volta mais rápida (`fastest lap`): `<piloto> volta mais rápida [<prova>]`;
      • Bet Builder (D43): `descricao_bet_builder`."""
    merc = normalizar(p.get("mercado_casa"))
    if _eh_bet_builder(merc):
        return descricao_bet_builder(p)
    sel, ev = _limpo(p.get("selecao_casa")), _limpo(p.get("evento"))
    fim = f" [{_jogo_v(ev)}]" if ev else ""
    if merc == TOTAL:
        m = _OVER_UNDER.match(sel)
        if m:
            linha = m.group(2) or _limpo(p.get("linha"))
            if linha:
                return f"{_LADO[m.group(1).lower()]} {linha}{fim}"
        return None
    if merc in ("winner. quarter {n}", "vencedor. quarto {n}"):     # s416: o gêmeo em PT (D27)
        n = re.search(r"(\d+)", str(p.get("mercado_casa") or ""))
        return f"{sel} - {n.group(1)}Q{fim}" if sel and n else None
    if merc in ("fastest lap", "volta mais rápida"):
        return f"{sel} volta mais rápida [{ev}]" if sel and ev else None
    return None


def normalizar(termo, numeros: bool = True) -> str:
    """Minúsculo, sem espaço sobrando, número trocado por `{n}` (`04 §2`). No ESPORTE o número
    fica (`numeros=False`): a Altenar escreve `sportTypeId 4`, e o número É o esporte."""
    s = " ".join(str(termo or "").lower().split())
    return _NUM.sub("{n}", s) if numeros else s


def _esp(p: dict) -> str:
    return normalizar(p.get("esporte_casa"), numeros=False)


def _limpo(v) -> str:
    return " ".join(str(v or "").split())


# Seleção que é CÓDIGO: `1` e `2` são seleções diferentes, o número não é linha.
_SEL_CODIGO = frozenset({"1", "2", "x", "1x", "x2", "12"})


def sel_chave(sel, evento=None) -> str:
    """A seleção na chave do par mercado + seleção (s413, P6 do parecer 013): número vira `{n}`
    também nela (`total pontos | menos de 71.5` até `80.5` eram 10 termos), menos na seleção
    que é código (`1`, `2`, `X`, `1X`...). s415 (T1): o time ou jogador do jogo (`evento`) vira
    `{ent}`: `resultado da partida | ng ka long angus` era um termo por jogador."""
    import descricao_ficha
    s = normalizar(sel, numeros=False)
    if s in _SEL_CODIGO:
        return s
    s = _limpo(sel)
    t1, t2, _, _ = descricao_ficha._times(evento)
    for t in sorted((t1, t2), key=len, reverse=True):
        i, n = descricao_ficha._achar(s, t) if t else (-1, 0)
        if i >= 0:
            s = s[:i] + "{ent}" + s[i + n:]
    return normalizar(s)


def _par(p: dict) -> str:
    return normalizar(p.get("mercado_casa")) + SEP + sel_chave(p.get("selecao_casa"),
                                                               p.get("evento"))


def _merc_jogador(p: dict) -> str | None:
    """A chave de categoria com o jogador trocado por `{jogador}` (s415), ou None."""
    import descricao_ficha
    m = descricao_ficha.mercado_com_jogador(p)
    return normalizar(m) if m else None


def _merc_time(p: dict) -> str | None:
    """A chave de categoria com o time do jogo trocado por `{time}` (s427), ou None."""
    import descricao_ficha
    m = descricao_ficha.mercado_com_time(p)
    return normalizar(m) if m else None


def _merc_time_sem_prorrog(p: dict) -> str | None:
    """A chave `{time}` sem o sufixo de prorrogação (`{time} total (incluindo prolongamento)` →
    `{time} total`), ou None quando não há sufixo. s465 (Stake.com, 01/12/2026): só CONSULTA,
    como última tentativa; o voto continua na chave inteira e ela fica fora de `chaves()` (que
    diz onde a Ficha VOTA). A prorrogação é regra de liquidação, não muda a categoria."""
    import descricao_ficha
    m = descricao_ficha.mercado_com_time(p)
    if not m:
        return None
    sem = descricao_ficha._SUFIXO_PRORROG.sub("", m).strip()
    return normalizar(sem) if sem and sem != m.strip() else None


def chaves(f: dict) -> list[tuple[str, str]]:
    """As chaves (tipo, termo normalizado) que a tradução desta Ficha consulta, na ordem."""
    out = []
    pernas = f.get("pernas") or []
    for p in pernas:
        out.append(("esporte", _esp(p)))
    if f.get("tipo") == "simples" and len(pernas) == 1:
        p = pernas[0]
        out.append(("categoria", normalizar(p.get("mercado_casa"))))
        out.append(("categoria", _par(p)))
        if (mj := _merc_jogador(p)):
            out.append(("categoria", mj))
        if (mt := _merc_time(p)):
            out.append(("categoria", mt))
    return out


def traduzir(f: dict, termos: dict) -> tuple[str | None, str | None, list[tuple[str, str]]]:
    """(esporte, categoria, faltam). `termos` = {(tipo, termo normalizado): termo Sharpen}.
    Se `faltam` não está vazio, esporte ou categoria é None e a aposta vai para a IA."""
    pernas = f.get("pernas") or []
    faltam: list[tuple[str, str]] = []
    esportes = set()
    for p in pernas:
        k = ("esporte", _esp(p))
        if k[1] and k[1] not in VAGOS and k in termos:
            esportes.add(termos[k])
        else:
            faltam.append(k)
    jogos = {_limpo(p.get("evento")) for p in pernas} - {""}
    esporte = None
    if not faltam and esportes:
        esporte = MULTIPLOS if len(esportes) > 1 or len(jogos) >= 3 else next(iter(esportes))
    if any(_eh_bet_builder(normalizar(p.get("mercado_casa"))) for p in pernas):
        categoria = MULTIPLA       # D43: Bet Builder é Múltipla, mesmo de um jogo só (MASTER_APOSTAS)
    elif f.get("tipo") != "simples" or len(pernas) != 1:
        categoria = MULTIPLA if pernas else None
    else:
        merc = normalizar(pernas[0].get("mercado_casa"))
        par = _par(pernas[0])
        mj = _merc_jogador(pernas[0])
        mt = _merc_time(pernas[0])
        mtp = _merc_time_sem_prorrog(pernas[0])
        if merc in VAGOS or mj in JOGADOR_PELA_LINHA:
            categoria = None
        elif merc == TOTAL:
            categoria = categoria_do_total(esporte, pernas[0])
        else:
            categoria = termos.get(("categoria", merc)) or termos.get(("categoria", par)) \
                or (termos.get(("categoria", mj)) if mj else None)
            if categoria is None and mt == TIME_TOTAL:
                # s465 (consultoria, 02/12/2026): sem o sufixo, a regra do total do esporte vem
                # ANTES da chave `{time} total`, que vale para todos os esportes da casa e tinha
                # aprendido `Team Props` de um único "FC Barcelona total". Esporte fora da regra
                # vai à IA, nunca à chave.
                categoria = categoria_do_total(esporte, pernas[0])
            elif categoria is None and mt:
                categoria = termos.get(("categoria", mt))
            if categoria is None and mtp == TIME_TOTAL:
                # s465: o total do time é o total do esporte (`MASTER_APOSTAS` item 18 e §7:
                # `Pontos` no basquete, nunca `Team Props` nem `Handicap`), como o `Total` puro.
                # A IA dividiu 8 Pontos, 11 Handicap e 2 Team Props nessa chave (Stake.com).
                categoria = categoria_do_total(esporte, pernas[0])
            elif categoria is None and mtp:
                categoria = termos.get(("categoria", mtp))
        if categoria is None:
            faltam.append(("categoria", merc))
    return esporte, categoria, faltam


# ── D41 (Feca, 01/11/2026): o dicionário é da FAMÍLIA, não da casa ─────────────────────
# Casa espelho fala o mesmo vocabulário da irmã (a mesma API por baixo): o que a semente
# aprendeu na Vavada vale na BetMartini, e casa nova nasce com o dicionário da família. A
# família é a que a extensão grava no cru (`captura_crua.familia`): sem mapa à mão, a casa
# entra na família com o primeiro cru que manda.
FAMILIAS_TTL = 600.0                   # segundos: família muda quando entra casa nova, não a cada captura
_familias: dict = {"em": None, "mapa": {}}


async def irmas(conn, casa_key: str) -> list[str]:
    """As outras casas da família de `casa_key` (pelo cru), em ordem. Sem cru: nenhuma."""
    import time
    agora = time.monotonic()
    if _familias["em"] is None or agora - _familias["em"] > FAMILIAS_TTL:
        mapa: dict = {}
        for r in await conn.fetch("SELECT DISTINCT familia, casa FROM captura_crua"):
            mapa.setdefault(r["familia"], set()).add((r["casa"] or "").upper())
        _familias.update(em=agora, mapa=mapa)
    ck = (casa_key or "").upper()
    return sorted({c for casas in _familias["mapa"].values() if ck in casas
                   for c in casas if c != ck})


async def carregar(conn, casa_key: str, familia: bool = True) -> dict:
    """Os termos da casa, os da família (D41) e os que valem para todas (`*`). A correção do
    Feca vence a semente (inclusive a semente da casa contra a correção geral); dentro de
    cada origem, a casa vence a família e a família vence o geral. Termo VAGO nunca sai daqui.

    Da família só vem o termo em que as irmãs CONCORDAM (dentro da mesma origem): duas irmãs
    que traduzem o mesmo termo de jeitos diferentes não ensinam nada à terceira, e o termo
    fica com a IA até a casa aprender o dela. É a régua da semente (unanimidade), um nível
    acima."""
    ck = (casa_key or "").upper()
    da_familia = await irmas(conn, ck) if familia else []
    # (é do Feca, nível 0 geral · 1 família · 2 casa) → termos. A D49 nasce no geral do Feca.
    camadas: dict = {(True, 0): {("esporte", t): s for t, s in ESPORTE_D49.items()}}
    votos_familia: dict = {}               # (é do Feca, chave) → traduções das irmãs
    for r in await conn.fetch(
            "SELECT casa, tipo, termo_casa, termo_sharpen, origem FROM dicionario_termos "
            "WHERE casa = ANY($1::text[])", ["*", ck, *da_familia]):
        if r["termo_casa"] in VAGOS:
            continue
        feca, chave = r["origem"] == "feca", (r["tipo"], r["termo_casa"])
        if r["casa"] == "*":
            camadas.setdefault((feca, 0), {})[chave] = r["termo_sharpen"]
        elif r["casa"] == ck:
            camadas.setdefault((feca, 2), {})[chave] = r["termo_sharpen"]
        else:
            votos_familia.setdefault((feca, chave), set()).add(r["termo_sharpen"])
    for (feca, chave), traducoes in votos_familia.items():
        if len(traducoes) == 1:
            camadas.setdefault((feca, 1), {})[chave] = next(iter(traducoes))
    termos: dict = {}
    for feca in (False, True):
        for nivel in (0, 1, 2):
            termos.update(camadas.get((feca, nivel), {}))
    return termos


_ESPORTE_TXT = re.compile(r"Esporte:\s*([^·\r\n(]+)")
_TIPO_SIMPLES = re.compile(r"^Tipo:\s*Simples\b", re.MULTILINE)
_PERNA_TXT = re.compile(r"^\s*Jogo:", re.MULTILINE)


def esportes_do_texto(bruto: str) -> list[str] | None:
    """Os termos de esporte que o texto do SharpenUp escreveu num bloco (`sombra_rotulos`),
    no MESMO vocabulário do cru (o texto é montado da mesma API). Só quando dá para dizer de
    qual perna é cada um: bilhete simples, ou um `Esporte:` por perna. Senão, None."""
    termos = [t.strip() for t in _ESPORTE_TXT.findall(bruto or "")]
    if not termos:
        return None
    if _TIPO_SIMPLES.search(bruto) and len(termos) == 1:
        return termos
    if len(termos) == len(_PERNA_TXT.findall(bruto)) >= 2:
        return termos
    return None


def _master() -> tuple[frozenset, frozenset]:
    import taxonomia
    return frozenset(taxonomia.esportes_canonicos()), frozenset(taxonomia.categorias_canonicas())


import casa_chave as _casa_chave  # noqa: E402  (s438: a chave da casa, sem ponto)

_CHAVE_B = _casa_chave.sql("b.casa")

MAIORIA = 0.9                    # P7: com 90% ou mais dos votos, fica a maioria


def votar(pares, votos_texto=(), recusas: list | None = None) -> tuple[dict, dict, list]:
    """Semente (`04 §3`). `pares` = [(casa, Ficha, esporte da IA, categoria da IA[, descrição
    da IA])];
    `votos_texto` = [(casa, termos de esporte do texto, esporte da IA)], o complemento do
    `sombra_rotulos` (só esporte: no texto o mercado vem colado à seleção).
    Devolve ({(casa, tipo, termo): (termo Sharpen, ocorrências)} com os decididos,
    {(casa, tipo, termo): Counter} com os que a IA decidiu de mais de um jeito sem maioria,
    [revisão]: os votos isolados que a maioria de 90% venceu, para o Feca olhar).

    Só vota o que a Ficha isola sem ambiguidade: esporte de bilhete de UM esporte (a IA
    escreve `Múltiplos` também para 3 jogos do mesmo esporte, e aí o voto não diz nada do
    termo) e categoria de SIMPLES de uma perna.

    Proteções (s412, R27): voto com valor FORA do Master não conta (a IA às vezes escreve
    categoria que não existe); termo VAGO não vota; `Total` sem qualificador não vota (é regra,
    `categoria_do_total`).

    DESCRIÇÃO (s413): cada perna vota `chave do mercado → valor` (`descricao_ficha.votos`), e as
    variantes de escrita da IA para o mesmo mercado contam como um voto só (`canonico`); o valor
    guardado é a variante mais votada. Desde o D29 (s416) a descrição NÃO usa a maioria de 90%
    e nunca fica contradita: `descricao_ficha.decidir` (total puro, palavra do Master, mercado
    escrito, estilo, mais votada), e só o último caso vai para a revisão."""
    from collections import Counter, defaultdict

    import descricao_ficha
    esportes_m, categorias_m = _master()
    votos: dict = defaultdict(Counter)
    for casa, f, esp_ia, cat_ia, *resto in pares:
        casa = (casa or "").upper()
        if resto and resto[0]:
            rec = [] if recusas is not None else None
            for k, v in descricao_ficha.votos(f, resto[0], rec):
                votos[(casa, "descricao", k)][v] += 1
            for k, motivo, trecho in rec or []:           # D42: a recusa não some
                recusas.append((casa, "descricao", k, motivo, None, trecho))
        pernas = f.get("pernas") or []
        termos_esp = {_esp(p) for p in pernas} - {""}
        esp_ia, cat_ia = _limpo(esp_ia), _limpo(cat_ia)
        if len(termos_esp) == 1 and esp_ia and esp_ia != MULTIPLOS and esp_ia in esportes_m \
                and not termos_esp & VAGOS:
            votos[(casa, "esporte", next(iter(termos_esp)))][esp_ia] += 1
        elif recusas is not None and len(termos_esp) == 1 and esp_ia and esp_ia != MULTIPLOS \
                and esp_ia not in esportes_m and not termos_esp & VAGOS:
            recusas.append((casa, "esporte", next(iter(termos_esp)), "valor da IA fora do Master",
                            esp_ia, None))
        if recusas is not None and f.get("tipo") == "simples" and len(pernas) == 1 and cat_ia \
                and cat_ia != MULTIPLA and cat_ia not in categorias_m:
            recusas.append((casa, "categoria", normalizar(pernas[0].get("mercado_casa")),
                            "valor da IA fora do Master", cat_ia, None))
        if f.get("tipo") == "simples" and len(pernas) == 1 and cat_ia and cat_ia != MULTIPLA \
                and cat_ia in categorias_m:
            p = pernas[0]
            merc = normalizar(p.get("mercado_casa"))
            # D43: o Bet Builder tem categoria por regra (Múltipla); o voto da IA não ensina nada
            if merc and merc not in VAGOS and merc != TOTAL and not _eh_bet_builder(merc) \
                    and _merc_jogador(p) not in JOGADOR_PELA_LINHA:
                votos[(casa, "categoria", merc)][cat_ia] += 1
                votos[(casa, "categoria", _par(p))][cat_ia] += 1
                if (mj := _merc_jogador(p)):          # s415: o mercado de qualquer jogador
                    votos[(casa, "categoria", mj)][cat_ia] += 1
                if (mt := _merc_time(p)):             # s427: o mercado de qualquer time
                    votos[(casa, "categoria", mt)][cat_ia] += 1
    for casa, termos_txt, esp_ia in votos_texto:
        termos_esp = {normalizar(t, numeros=False) for t in termos_txt} - {""}
        esp_ia = _limpo(esp_ia)
        if len(termos_esp) == 1 and esp_ia and esp_ia != MULTIPLOS and esp_ia in esportes_m \
                and not termos_esp & VAGOS:
            votos[((casa or "").upper(), "esporte", next(iter(termos_esp)))][esp_ia] += 1
    unanimes, contraditos, revisao = {}, {}, []
    for k, c in votos.items():
        if k[1] == "descricao":
            # D29 (Feca, 14/10/2026): a descrição nunca fica contradita; a regra decide, e só
            # o empate que sobra (a mais votada, `e`) vai para a revisão
            termo, regra = descricao_ficha.decidir(k[2], c)
            unanimes[k] = (termo, sum(c.values()))
            if regra.startswith("e"):
                revisao.append({"casa": k[0], "tipo": k[1], "termo": k[2], "fica": termo,
                                "votos": dict(c), "empate": regra == "e-empate"})
            continue
        grupo = Counter()
        for v, n in c.items():
            grupo[descricao_ficha.canonico(v) if k[1] == "descricao" else v] += n
        topo, n_topo = grupo.most_common(1)[0]
        total = sum(c.values())
        if len(grupo) > 1 and n_topo / total < MAIORIA:
            contraditos[k] = c
            continue
        dentro = [v for v in c if (descricao_ficha.canonico(v) if k[1] == "descricao" else v)
                  == topo]
        termo = max(dentro, key=lambda v: (c[v], v))
        unanimes[k] = (termo, n_topo)
        if len(grupo) > 1:
            revisao.append({"casa": k[0], "tipo": k[1], "termo": k[2], "fica": termo,
                            "votos": dict(c)})
    # ESPORTE vale para todas as casas (`*`): o nome de um esporte não muda de casa para casa,
    # e a Altenar numera os esportes na plataforma (`sportTypeId 4` é o mesmo em toda casa
    # dela). É o que traduz o esporte que numa casa só apareceu em múltipla mista (`basquete`
    # na MyStake). Entra quando a decisão MAIS VOTADA é a mesma em todas as casas que viram o
    # termo; categoria não, porque o mercado é vocabulário de cada casa.
    por_termo: dict = defaultdict(dict)
    for (casa, tipo, termo), c in votos.items():
        if tipo == "esporte" and casa != "*":
            por_termo[termo][casa] = c
    for termo, casas in por_termo.items():
        topo = {c.most_common(1)[0][0] for c in casas.values()}
        if len(topo) == 1:
            unanimes[("*", "esporte", termo)] = (next(iter(topo)),
                                                 sum(sum(c.values()) for c in casas.values()))
    return unanimes, contraditos, revisao


# ── semente (`04 §3`): os pares que já existem ─────────────────────────────────────────

async def pares(conn) -> tuple[list, list, dict]:
    """Os pares que votam (ver `pares_completo`, que devolve também os votos retirados)."""
    return (await pares_completo(conn))[:3]


async def pares_completo(conn) -> tuple[list, list, dict, set]:
    """([(casa_key, Ficha, esporte da IA, categoria da IA, descrição da IA)], um por aposta com cru;
    [(casa_key, termos de esporte do texto, esporte da IA)], um por bilhete da sombra;
    contagem por fonte). Linha gravada pela própria Ficha (`origem = 'ficha'`) NÃO vota: o
    esporte dela saiu deste dicionário, e votar nela seria o dicionário votando em si mesmo."""
    import json
    from collections import Counter

    import ficha
    ultimo = {}
    for r in await conn.fetch("SELECT dono, casa, parceiro, familia, codigo, cru::text AS cru "
                              "FROM captura_crua ORDER BY id"):
        ultimo[(r["dono"], r["casa"], r["parceiro"], r["codigo"])] = r
    codigos = [k[3] for k in ultimo]
    # s438 (D39): a chave pela régua da virada (sem espaço, ponto e acento). Só sem espaço,
    # `Sportsbet.io` virava `SPORTSBET.IO`, nunca achava a linha da IA e votava pela sombra,
    # sem a trava da aposta editada à mão.
    nomes = {r["k"]: r["casa"] for r in await conn.fetch(
        f"SELECT DISTINCT {_casa_chave.sql('casa')} AS k, casa FROM bilhetes")}
    # Aposta editada à mão (`correcoes` com `esporte`, `aposta` ou `descricao`) não vota (R27): o dicionário
    # vale para todos os usuários da casa, e com 1 voto uma edição viraria regra para todos.
    # Também não cai para a `sombra_rotulos`: a decisão da IA ali é a que alguém corrigiu.
    bil = {(b["dono"], b["casa"], b["parceiro"], b["codigo_bilhete"]): b for b in await conn.fetch(
        "SELECT b.dono, b.casa, b.parceiro, b.codigo_bilhete, b.esporte, b.aposta, b.descricao, "
        "EXISTS (SELECT 1 FROM correcoes c WHERE c.bilhete_id = b.id "
        "        AND c.campo IN ('esporte', 'aposta', 'descricao') "
        "        AND c.origem IS DISTINCT FROM 'ficha') AS editada FROM bilhetes b "
        "WHERE b.codigo_bilhete = ANY($1::text[]) AND b.origem IS DISTINCT FROM 'ficha'", codigos)}
    # D42 commit 5 (s438): a descrição que o VIGIA leu pela IA numa aposta da Ficha vota, quando
    # não há voto melhor. A D40 tirou a IA do caminho da descrição desconhecida (a perna vai com o
    # texto da casa), e o vigia passou a ser a fonte que ainda lê essas apostas. Só a DESCRIÇÃO: o
    # vigia não lê esporte nem categoria (`vigia_registrar` guarda stake, odd, resultado e ela).
    vigia = {(v["dono"], v["casa"], v["codigo"]): v["descricao"] for v in await conn.fetch(
        "SELECT DISTINCT ON (dono, casa, codigo) dono, casa, codigo, ia->>'descricao' AS descricao "
        "FROM vigia_ficha WHERE ia IS NOT NULL AND coalesce(ia->>'descricao', '') <> '' "
        "AND codigo = ANY($1::text[]) ORDER BY dono, casa, codigo, criado_em DESC", codigos)}
    sombra = {(s["dono"], s["codigo"]): s for s in await conn.fetch(
        "SELECT DISTINCT ON (dono, codigo) dono, codigo, ia_esporte, ia_aposta, ia_descricao "
        "FROM sombra_rotulos WHERE codigo = ANY($1::text[]) ORDER BY dono, codigo, criado_em DESC",
        codigos)}
    out, fontes, retiradas = [], Counter(), set()
    for (dono, casa, parceiro, codigo), r in ultimo.items():
        f, motivos = ficha.montar_ficha(r["familia"], json.loads(r["cru"]), casa)
        if f is None or motivos:
            continue
        b = bil.get((dono, nomes.get(casa, casa), parceiro, codigo))
        if b and b["editada"]:
            fontes["editada à mão"] += 1
            retiradas |= chaves_que_votaria(casa, f)      # E1: a edição desfaz o que ela ensinou
        elif b:
            out.append((casa, f, b["esporte"], b["aposta"], b["descricao"]))
            fontes["bilhetes"] += 1
        elif (s := sombra.get((dono, codigo))):
            out.append((casa, f, s["ia_esporte"], s["ia_aposta"], s["ia_descricao"]))
            fontes["sombra_rotulos"] += 1
        elif (dv := vigia.get((dono, casa, codigo))):
            out.append((casa, f, "", "", dv))           # D42: só a descrição (ver acima)
            fontes["vigia"] += 1
        else:
            fontes["sem par"] += 1
    # Complemento de ESPORTE: o texto do SharpenUp em `sombra_rotulos` escreve o termo da casa
    # por perna (`Esporte: tennis`), desde antes do cru existir. Só onde dá para dizer de qual
    # perna é o termo (`esportes_do_texto`).
    editadas = {(r["dono"], r["codigo_bilhete"]) for r in await conn.fetch(
        "SELECT DISTINCT b.dono, b.codigo_bilhete FROM bilhetes b JOIN correcoes c "
        "ON c.bilhete_id = b.id WHERE c.campo IN ('esporte', 'aposta', 'descricao') "
        "AND c.origem IS DISTINCT FROM 'ficha' "
        "AND b.codigo_bilhete IS NOT NULL")}
    texto = []
    for s in await conn.fetch(
            "SELECT DISTINCT ON (dono, casa, codigo) dono, casa, codigo, bruto, ia_esporte "
            "FROM sombra_rotulos WHERE codigo IS NOT NULL ORDER BY dono, casa, codigo, "
            "criado_em DESC"):
        if (s["dono"], s["codigo"]) in editadas:
            for t in esportes_do_texto(s["bruto"]) or []:
                k = normalizar(t, numeros=False)
                retiradas |= {(_casa_chave.chave(s["casa"]), "esporte", k), ("*", "esporte", k)}
            continue
        termos = esportes_do_texto(s["bruto"])
        if termos:
            # s438: a mesma chave da virada; sem o ponto, a semente gravava `SPORTSBET.IO`,
            # `STAKE.COM` e `BETÃO` como casas paralelas no dicionário
            texto.append((_casa_chave.chave(s["casa"]), termos, s["ia_esporte"]))
    fontes["texto (esporte)"] = len(texto)
    return out, texto, dict(fontes), retiradas


def chaves_que_votaria(casa: str, f: dict) -> set:
    """As chaves (casa, tipo, termo) em que esta Ficha votaria, QUALQUER que fosse o valor:
    esporte (da casa e o `*`), categoria (simples) e descrição de cada perna. É o que a edição à
    mão da aposta RETIRA da semente (R27, E1), quando nenhum outro voto sustenta a chave."""
    import descricao_ficha
    casa = (casa or "").upper()
    out = set()
    for t, k in chaves(f):
        out.add((casa, t, k))
        if t == "esporte":
            out.add(("*", t, k))
    for p in f.get("pernas") or []:
        out |= {(casa, "descricao", k) for k in descricao_ficha.chaves_da_perna(p)}
    return out


async def gravar_semente(conn, unanimes: dict, retirar=(), contraditos=()) -> int:
    """Grava a rodada da semente numa transação. Linha `origem = 'feca'` nunca é tocada.

    E1 (D42, s438; Feca, 01/11/2026): a semente NÃO esquece. Ela era refeita do zero a cada
    rodada (DELETE de toda a semente e INSERT do que esta rodada votou), e a chave cuja fonte
    sumiu (linha apagada, aposta que passou a ser da Ficha, leitura que mudou) sumia junto:
    medido em 01/11, 350 chaves aprendidas e ausentes, 86 que saíram e voltaram com o mesmo valor.
    Agora a rodada só ACRESCENTA ou ATUALIZA (`unanimes`), e uma chave sai só com prova contra:
      • ficou contraditória nesta rodada (`contraditos`, esporte e categoria): a aposta volta
        para a IA, como sempre;
      • o voto que a sustentava veio de uma aposta EDITADA À MÃO (`retirar`, R27) e nenhum voto
        não editado a sustenta nesta rodada. Com 1 voto, a edição viraria regra para todos;
      • a casa é de grafia antiga (`SPORTSBET.IO`, `STAKE.COM`, `BETÃO`, antes da `casa_chave`):
        não some mais sozinha, então sai aqui."""
    import casa_chave
    fica = set(unanimes)
    async with conn.transaction():
        for r in await conn.fetch("SELECT DISTINCT casa FROM dicionario_termos "
                                  "WHERE origem = 'semente'"):
            if r["casa"] != "*" and casa_chave.chave(r["casa"]) != r["casa"]:
                await conn.execute("DELETE FROM dicionario_termos WHERE origem = 'semente' "
                                   "AND casa = $1", r["casa"])
        for c, t, termo in (set(retirar) | set(contraditos)) - fica:
            await conn.execute(
                "DELETE FROM dicionario_termos WHERE origem = 'semente' AND casa = $1 "
                "AND tipo = $2 AND termo_casa = $3", c, t, termo)
        for (c, t, termo), (sharpen, n) in unanimes.items():
            await conn.execute(
                """INSERT INTO dicionario_termos (casa, tipo, termo_casa, termo_sharpen,
                                                  origem, ocorrencias)
                   VALUES ($1, $2, $3, $4, 'semente', $5)
                   ON CONFLICT (casa, tipo, termo_casa) DO UPDATE
                     SET termo_sharpen = EXCLUDED.termo_sharpen,
                         ocorrencias = EXCLUDED.ocorrencias, atualizado_em = NOW()
                     WHERE dicionario_termos.origem = 'semente'""", c, t, termo, sharpen, n)
    return len(unanimes)


async def gravar_recusas(conn, recusas, origem: str = "semente") -> int:
    """D42 (s438; Feca: "todo voto recusado fica registrado com o motivo e o termo"). Uma linha
    por (casa, tipo, chave, motivo) na `semente_recusa`, com quantas vezes aconteceu NESTA rodada
    (`n`), o termo (o valor da IA, quando é ele que foi recusado) e um exemplo. A rodada da
    semente relê a base inteira, então `n` é o retrato da rodada, não um acumulado; `primeira_em`
    fica. `origem='gravacao'` (a perna que a Ficha gravou com o texto da casa, D40) soma por
    gravação. Devolve quantas chaves distintas foram registradas."""
    from collections import Counter
    n, ex = Counter(), {}
    for casa, tipo, chave, motivo, termo, exemplo in recusas:
        k = ((casa or "").upper(), tipo, chave or "", motivo)
        n[k] += 1
        ex.setdefault(k, (termo, (exemplo or "")[:300]))
    for (casa, tipo, chave, motivo), q in n.items():
        termo, exemplo = ex[(casa, tipo, chave, motivo)]
        await conn.execute(
            """INSERT INTO semente_recusa (casa, tipo, chave, motivo, termo, exemplo, n, origem)
               VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
               ON CONFLICT (casa, tipo, chave, motivo) DO UPDATE SET
                 termo = EXCLUDED.termo, exemplo = EXCLUDED.exemplo, ultima_em = NOW(),
                 n = CASE WHEN EXCLUDED.origem = 'gravacao' THEN semente_recusa.n + EXCLUDED.n
                          ELSE EXCLUDED.n END""",
            casa, tipo, chave, motivo, termo, exemplo, q, origem)
    return len(n)


def coberto_pelo_feca(feca, casa: str, tipo: str, termo: str) -> bool:
    """A correção do Feca vence a semente no termo E nas chaves mais específicas do mesmo
    mercado (`mercado | seleção`), na casa dela ou em todas (`*`). P5 do parecer 013: sem isso
    `winner. quarter {n} | <time>` voltava como "novo → Player Props" a cada rodada."""
    for c, t, ft in feca:
        if t == tipo and c in (casa, "*") and (termo == ft or termo.startswith(ft + SEP)):
            return True
    return False


async def semear(conn, gatilho: str = "manual", hoje=None) -> dict:
    """Refaz a semente e grava o resultado em `semente_log` (s412): termos por casa, termos
    contraditos e termos NOVOS desta rodada (que não estavam na semente anterior). Desde a
    s413 também a lista de revisão (o voto isolado que a maioria de 90% venceu) e, depois de
    gravar, regrava a DESCRIÇÃO das apostas da Ficha do mês corrente (`regravar_mes`)."""
    import json
    from collections import Counter
    p, texto, fontes, retiradas = await pares_completo(conn)
    recusas: list = []
    unanimes, contraditos, revisao = votar(p, texto, recusas)
    try:                                                  # D42: falha aqui não para a semente
        fontes = dict(fontes, recusas=await gravar_recusas(conn, recusas))
    except Exception:  # noqa: BLE001
        import logging
        logging.getLogger("scanner").exception("dicionário: semente_recusa não gravada")
    feca = [(r["casa"], r["tipo"], r["termo_casa"]) for r in await conn.fetch(
        "SELECT casa, tipo, termo_casa FROM dicionario_termos WHERE origem = 'feca'")]
    feca += [("*", "esporte", t) for t in ESPORTE_D49]       # D49: decisão do Feca no código
    unanimes = {k: v for k, v in unanimes.items() if not coberto_pelo_feca(feca, *k)}
    revisao = [r for r in revisao if not coberto_pelo_feca(feca, r["casa"], r["tipo"], r["termo"])]
    antes = {(r["casa"], r["tipo"], r["termo_casa"]): r["termo_sharpen"] for r in await conn.fetch(
        "SELECT casa, tipo, termo_casa, termo_sharpen FROM dicionario_termos "
        "WHERE origem = 'semente'")}
    n = await gravar_semente(conn, unanimes, retiradas, contraditos)
    depois = await conn.fetchval("SELECT count(*) FROM dicionario_termos WHERE origem = 'semente'")
    fontes = dict(fontes, preservadas=int(depois) - len(unanimes))   # E1: o que antes sumia
    por_casa = Counter(c for c, _, _ in unanimes)
    novos = [{"casa": c, "tipo": t, "termo": k, "para": v}
             for (c, t, k), (v, _) in sorted(unanimes.items()) if antes.get((c, t, k)) != v]
    contra = [{"casa": c, "tipo": t, "termo": k, "votos": dict(cnt)}
              for (c, t, k), cnt in sorted(contraditos.items())
              if (t == "descricao" or SEP not in k)          # a chave de descrição tem ` | `
              and not coberto_pelo_feca(feca, c, t, k)]     # s415: o Feca já decidiu
    regravadas = await regravar_mes(conn, aplicar=True, hoje=hoje, campos=("descricao",))
    await conn.execute(
        """INSERT INTO semente_log (gatilho, termos, termos_por_casa, contraditos, novos, fontes,
                                    revisao, regravadas)
           VALUES ($1, $2, $3::jsonb, $4::jsonb, $5::jsonb, $6::jsonb, $7::jsonb, $8)""",
        gatilho, n, json.dumps(por_casa, ensure_ascii=False),
        json.dumps(contra, ensure_ascii=False), json.dumps(novos, ensure_ascii=False),
        json.dumps(fontes, ensure_ascii=False), json.dumps(revisao, ensure_ascii=False),
        len(regravadas))
    return {"termos": n, "contraditos": len(contraditos), "novos": len(novos),
            "revisao": len(revisao), "regravadas": len(regravadas), "fontes": fontes}


# ── logo depois de um `/extrair` de casa virada que mandou termo novo à IA (s412) ─────────
_semeando = None
_de_novo = False


async def semear_agora(gatilho: str = "extrair") -> None:
    """Roda a semente já (fire-and-forget). Se uma estiver rodando, roda mais UMA depois dela:
    o termo que chegou durante a rodada não espera até as 04h."""
    import asyncio
    import logging

    from database import get_pool
    global _semeando, _de_novo
    if _semeando is not None:
        _de_novo = True
        return
    _semeando = asyncio.current_task()
    try:
        while True:
            _de_novo = False
            try:
                pool = await get_pool()
                async with pool.acquire() as conn:
                    r = await semear(conn, gatilho)
                logging.getLogger("scanner").info("dicionário: semente (%s), %s", gatilho, r)
            except Exception as e:  # noqa: BLE001
                logging.getLogger("scanner").exception("dicionário: a semente (%s) falhou", gatilho)
                import aviso_diario                # D42: entra no aviso do dia seguinte
                aviso_diario.registrar_falha(f"semente ({gatilho})", e)
            if not _de_novo:
                break
    finally:
        _semeando = None


# ── conserto de um termo (D24): a correção do Feca regrava o mês corrente ───────────────

def _mes(data: str) -> tuple[int, int] | None:
    """`bilhetes.data` guarda DD/MM/YYYY e ISO na mesma coluna."""
    m = re.match(r"^(\d{2})/(\d{2})/(\d{4})", data or "") or None
    if m:
        return int(m.group(3)), int(m.group(2))
    m = re.match(r"^(\d{4})-(\d{2})-\d{2}", data or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


async def corrigir_termo(conn, casa: str, tipo: str, termo: str, para: str,
                         aplicar: bool = False, hoje=None) -> list[dict]:
    """Grava a correção do Feca (`origem = 'feca'`, a semente nunca a sobrescreve) e regrava as
    apostas DA FICHA (`origem = 'ficha'`) do MÊS CORRENTE que usaram o termo: esporte,
    categoria e descrição. Mês passado não é tocado (D10, D23), nem campo que alguém editou à
    mão (`correcoes`). Devolve as mudanças; `aplicar=False` só mostra.

    `descricao` (s413): TERMO = a chave (`<esporte da casa> | <mercado>`, como o `semente_log`
    mostra) e PARA = o valor com as marcas (`{ou} Escanteios {n1}º Tempo`)."""
    import descricao_ficha
    casa, tipo = (casa or "").upper(), tipo
    if tipo not in ("esporte", "categoria", "descricao"):
        raise ValueError(f"tipo {tipo!r}: esporte, categoria ou descricao")
    if tipo == "descricao":
        termo = " ".join(str(termo or "").casefold().split())
        estranhas = set(re.findall(r"\{[a-z0-9]+\}", para)) - set(descricao_ficha.MARCAS) \
            - {"{n%d}" % i for i in range(1, 10)}
        if not para.strip() or estranhas or descricao_ficha.SEP not in termo:
            raise ValueError(f"{termo!r} → {para!r}: chave `esporte | mercado` e valor com as "
                             f"marcas {descricao_ficha.MARCAS} e {{n1}}…")
    else:
        termo = normalizar(termo, numeros=(tipo == "categoria"))
        esportes_m, categorias_m = _master()
        if para not in (esportes_m if tipo == "esporte" else categorias_m):
            raise ValueError(f"{para!r} não está no Master")
        if termo in VAGOS:
            raise ValueError(f"{termo!r} é vago: vai sempre para a IA")
    if aplicar:
        await conn.execute(
            """INSERT INTO dicionario_termos (casa, tipo, termo_casa, termo_sharpen, origem,
                                              confirmado)
               VALUES ($1, $2, $3, $4, 'feca', TRUE)
               ON CONFLICT (casa, tipo, termo_casa) DO UPDATE SET termo_sharpen = $4,
                 origem = 'feca', confirmado = TRUE, atualizado_em = NOW()""",
            casa, tipo, termo, para)

    def usa(f):
        if tipo == "descricao":
            return any(termo in descricao_ficha.chaves_da_perna(p) for p in f.get("pernas") or [])
        return termo in {k[1] if SEP not in k[1] else k[1].split(SEP)[0] for k in chaves(f)
                         if k[0] == tipo}
    return await regravar_mes(conn, casa, aplicar, hoje, usa, {(tipo, termo): para})


async def regravar_mes(conn, casa: str = "*", aplicar: bool = False, hoje=None, usa=None,
                       por_cima: dict | None = None,
                       campos=("esporte", "aposta", "descricao")) -> list[dict]:
    """Regrava as apostas DA FICHA do MÊS CORRENTE pelo dicionário de hoje (D24): `campos` de
    cada linha, quando o dicionário sabe o valor e ele mudou. Mês passado não é tocado (D10,
    D23), nem campo editado à mão. `usa(Ficha)` filtra; `por_cima` = termos que valem também no
    ensaio (a correção ainda não gravada). Devolve as mudanças.

    A semente chama com `campos=("descricao",)` depois de cada rodada (s413, item 5): o mercado
    aprendido conserta a descrição das linhas deste mês, e só ela."""
    import json
    from datetime import datetime, timedelta, timezone

    import ficha
    import virada
    hoje = hoje or datetime.now(timezone.utc) - timedelta(hours=3)
    mes = (hoje.year, hoje.month)
    casa = (casa or "*").upper()
    feitas = await conn.fetch(
        "SELECT dono, casa, codigo FROM ficha_virada WHERE estado = 'ficha' "
        "AND ($1 = '*' OR casa = $1)", casa)
    mudancas, cache = [], {}
    for fv in feitas:
        cru = await conn.fetchrow(
            "SELECT familia, cru::text AS cru FROM captura_crua WHERE dono = $1 AND casa = $2 "
            "AND codigo = $3 ORDER BY id DESC LIMIT 1", fv["dono"], fv["casa"], fv["codigo"])
        if not cru:
            continue
        f, motivos = ficha.montar_ficha(cru["familia"], json.loads(cru["cru"]), fv["casa"])
        if f is None or motivos or (usa and not usa(f)):
            continue
        if fv["casa"] not in cache:
            cache[fv["casa"]] = await carregar(conn, fv["casa"])
        termos = {**cache[fv["casa"]], **(por_cima or {})}
        novo = {}
        if "esporte" in campos or "aposta" in campos:
            esporte, categoria, faltam = traduzir(f, termos)
            if not faltam and esporte and categoria:
                novo.update({k: v for k, v in (("esporte", esporte), ("aposta", categoria))
                             if k in campos})
        if "descricao" in campos and (d := virada.descricao(f, termos)):
            novo["descricao"] = d
        if not novo:
            continue
        for b in await conn.fetch(
                "SELECT b.id, b.casa, b.data, b.esporte, b.aposta, b.descricao, "
                "ARRAY(SELECT DISTINCT c.campo FROM correcoes c WHERE c.bilhete_id = b.id "
                "      AND c.origem IS DISTINCT FROM 'ficha') AS ed "
                "FROM bilhetes b WHERE b.dono = $1 AND b.codigo_bilhete = $2 "
                f"AND {_CHAVE_B} = $3 AND b.origem = 'ficha'",
                fv["dono"], fv["codigo"], fv["casa"]):
            if _mes(b["data"]) != mes:
                continue
            muda = {k: v for k, v in novo.items() if v != b[k] and k not in (b["ed"] or [])}
            if not muda:
                continue
            mudancas.append({"id": b["id"], "dono": fv["dono"], "codigo": fv["codigo"],
                             "antes": {k: b[k] for k in muda}, "depois": muda})
            if aplicar:
                # s415 (RC34, R29): o antes e o depois ficam em `correcoes` (`origem = 'ficha'`,
                # que NÃO conta como edição à mão) e a linha renova o `atualizado_em`
                sets = ", ".join(f"{k} = ${i}" for i, k in enumerate(muda, 2))
                async with conn.transaction():
                    await conn.execute(f"UPDATE bilhetes SET {sets}, atualizado_em = NOW() "
                                       "WHERE id = $1", b["id"], *muda.values())
                    for k, v in muda.items():
                        await conn.execute(
                            "INSERT INTO correcoes (bilhete_id, dono, casa, campo, valor_anterior, "
                            "valor_novo, descricao, origem) VALUES ($1, $2, $3, $4, $5, $6, $7, "
                            "'ficha')", b["id"], fv["dono"], b["casa"], k, b[k], v,
                            b["descricao"])
    return mudancas


# ── uma vez por dia (Feca, 12/10: "o dicionário aprende sozinho uma vez por dia") ─────────

HORA_UTC = 7                     # 04h de Brasília, fora do horário de captura


def segundos_ate(hora_utc: int, agora=None) -> float:
    from datetime import datetime, timedelta, timezone
    agora = agora or datetime.now(timezone.utc)
    alvo = agora.replace(hour=hora_utc, minute=0, second=0, microsecond=0)
    if alvo <= agora:
        alvo += timedelta(days=1)
    return (alvo - agora).total_seconds()


async def diario() -> None:
    """Tarefa do `lifespan`: refaz a semente todo dia às `HORA_UTC`. Falha numa rodada só
    registra no log; o dicionário de ontem continua valendo."""
    import asyncio
    import logging

    from database import get_pool
    log = logging.getLogger("scanner")
    while True:
        await asyncio.sleep(segundos_ate(HORA_UTC))
        import aviso_diario
        try:
            pool = await get_pool()
            async with pool.acquire() as conn:
                r = await semear(conn, "diaria")
            log.info("dicionário: semente diária, %s", r)
        except Exception as e:  # noqa: BLE001
            log.exception("dicionário: a semente diária falhou; vale a de ontem")
            aviso_diario.registrar_falha("semente diária", e)
        try:                                       # D42: o aviso do dia ao Feca, rodou ou não
            pool = await get_pool()
            async with pool.acquire() as conn:
                await aviso_diario.enviar_diario(conn)
        except Exception:  # noqa: BLE001
            log.exception("dicionário: aviso diário não enviado")
