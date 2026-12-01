"""Adaptador da Stake.com (família `stc`, a Stake INTERNACIONAL, plataforma própria GraphQL; s428).

⚠ Não é a `STAKE` (stake.bet.br, Kambi atrás de REST, sem adaptador). Casas e famílias diferentes.

O cru é o que o `stc_inject.js` monta: `{iid, bet}`, com `bet` = o objeto da aposta como a casa
mandou (sem o `user`, que traz o nome da conta) e `iid` ao lado, porque no histórico ele mora fora
da aposta e a props (`SwishBet`) não o repete. A leitura de cada campo é a do `formatTicketSTC`
(`content.js`) e da `CASA_STAKECOM.md`; escrito das fixtures `extensor/harness/fixtures/stakecom.
*.json` (15 props liquidadas e 3 abertas de Fórmula 1, conta do Feca em USDT, 25/10/2026),
cruzadas com os cards de `/pt/my-bets/sports`.

  • CÓDIGO: o número do `iid` (`sport:676297455` → `676297455`, o "ID da Aposta" do modal).
  • DINHEIRO em número, na moeda da conta (`currency`, minúsculo na casa). `payout` é o RETORNO.
  • ODD da casa: `odds` na props, `potentialMultiplier` na aposta comum (o card arredonda a 2).
  • status: `active` / `confirmed` aberta · retorno = stake anulada (o dinheiro decide; é o caso do
    "Retirado" medido) · `settled*` com retorno 0 perdida · retorno = stake × odd ao meio centavo
    ganha. O resto, RECUSA.
  • PERNA comum (`SportBet`): `status` pending/won/lost; `voidFactor` 1 anulada. PROPS (`SwishBet`):
    a perna não diz o resultado; na simples, ela herda o do bilhete.
  • MERCADO da props: `<jogador> <estatística>` ("Matisse Thybulle rebounds"); seleção
    `<over|under> <linha>`. O jogador vai também no campo `jogador` da perna (s465, 01/12/2026):
    sem ele o `{jogador}` do dicionário não generalizava (o nome não tem marca de fim), e em
    30/11 as 24 props do Jonathan foram à IA por termo fora do dicionário.
  • XMulti (`SportsbookXMultiBet`, E1.3, s465): só a LIQUIDADA (`_betStatus` settled), em USDT,
    sem cashout. O dinheiro decide: `payout` 0 perdida, = stake anulada, = stake ×
    `payoutMultiplier` ganha. Odd da casa = `_potentialMultiplier` (o produto das pernas); com
    perna anulada a casa paga o produto das não anuladas e a Ficha deriva retorno ÷ stake. Perna
    em `prices[0]`; a comum diz o resultado em `result._status`, a de props nunca (`result` null).
    A aberta segue recusada: a perna dela traz a cotação AO VIVO, não a da aposta (medido: mudou
    em 77 de 92 passagens).
  • XMulti PERDIDA com perna que a casa ainda não liquidou (E1.3 parte nova, s465, 29/11): o
    bilhete perde por uma perna e as outras seguem `pending` ou com `providerBet`
    `confirmAccepted`. O dinheiro já está fechado (`payout` 0) e a perna fica SEM resultado
    (`status_perna` None): nunca se afirma o que a casa ainda não afirmou. Só na perdida.
  • Sem amostra, RECUSA: corrida, XMulti aberta, promoção/boost (`promotionBet`, `customPrices`,
    `adjustments`), cashout parcial (`cashouts`) e cashout com retorno ≠ stake.
  • ALIASES (s445): a aberta de props/XMulti não traz `iid` e a extensão a grava com o UUID do
    `bet.id`; o `aliases(cru)` da liquidada devolve esse UUID para o `/salvar` adotar a linha.
  • PROPS ABERTA (E1.3 passo 2, s465): passa pela Ficha com o UUID como código
    (`_codigo_da_aberta`). A trava contra a aberta atrasada (a liquidada já gravada com o
    número) é da virada, que acha a irmã pelo `ALIAS_CAMINHO` (`ficha.codigos_irmaos`).
"""
from __future__ import annotations

import re
from decimal import Decimal
from email.utils import parsedate_to_datetime

from . import Recusa, numero

_MEIO_CENTAVO = Decimal("0.005")
_PERNA = {"pending": "aberta", "won": "ganha", "lost": "perdida", "void": "anulada", "cancelled": "anulada"}
_LISTAS_ABERTAS = ("activeSportBets", "activeSwishBetList", "activeRacingBets", "activeSportsbookXMultiBetList")
_IID = re.compile(r"^sport:(\d+)$")


def bilhetes_da_resposta(resposta) -> list:
    """A mensagem do inject (`[{codigo, cru}]`) ou a resposta da casa às duas queries."""
    if isinstance(resposta, list):
        return [x["cru"] for x in resposta if isinstance(x, dict) and isinstance(x.get("cru"), dict)]
    u = ((resposta or {}).get("data") or {}).get("user") if isinstance(resposta, dict) else None
    if not isinstance(u, dict):
        return []
    out = [{"iid": x.get("iid"), "bet": x.get("bet")} for x in (u.get("sportBetList") or [])
           if isinstance(x, dict) and isinstance(x.get("bet"), dict)]
    for k in _LISTAS_ABERTAS:
        for b in u.get(k) or []:
            if isinstance(b, dict):
                out.append({"iid": (b.get("bet") or {}).get("iid"), "bet": b})
    return out


def codigo(cru) -> str:
    if not isinstance(cru, dict):
        return ""
    m = _IID.match(str(cru.get("iid") or ""))
    return m.group(1) if m else ""


# Onde mora, no cru, o código que o `aliases()` devolve (o UUID do `bet.id`): as chaves do
# caminho do operador `#>>` do Postgres. É por ele que a virada acha a LIQUIDADA de uma aberta
# sem `iid` (`ficha.codigos_irmaos`), conferindo cada uma pelo próprio `aliases()`.
ALIAS_CAMINHO = ("bet", "id")


def aliases(cru) -> list[str]:
    """Os OUTROS códigos com que esta mesma aposta já pode estar no banco (s445).

    A aberta de props (`SwishBet`) e de XMulti não traz `iid`: a extensão a grava com o UUID
    (`bet.id`) como código. Liquidada, ela volta do histórico com o número do `iid`. O `bet.id`
    é o mesmo nas duas listas (medido: 689207229 = 18295be1-…, conta do Gabriel), então o cru
    da liquidada diz qual linha aberta é ela."""
    if not isinstance(cru, dict):
        return []
    cod = codigo(cru)
    uid = str((cru.get("bet") or {}).get("id") or "").strip()
    return [uid] if cod and uid and uid != cod else []


def _d(v) -> Decimal | None:
    n = numero(v)
    return Decimal(n) if n is not None else None


def _limpo(v) -> str:
    return " ".join(str(v or "").split())


def _iso(v) -> str | None:
    try:
        return parsedate_to_datetime(str(v)).isoformat() if v else None
    except (TypeError, ValueError):
        return None


def _odd(b: dict):
    return b.get("odds") if b.get("__typename") == "SwishBet" and b.get("odds") is not None else b.get("potentialMultiplier")


def _status(b: dict) -> str:
    st = b.get("status")
    if b.get("active") is True or st in ("confirmed", "pending"):
        return "aberta"
    stake, ret, odd = _d(b.get("amount")), _d(b.get("payout")), _d(_odd(b))
    if stake is None or stake <= 0 or ret is None:
        raise Recusa(f"status {st!r} sem amount ou sem payout")
    if abs(ret - stake) <= _MEIO_CENTAVO:
        return "anulada"              # o dinheiro decide: P/L zero, qualquer que seja o rótulo
    if st == "cashout" or st == "cashoutPending":
        raise Recusa(f"cashout com payout {b.get('payout')!r} ≠ stake (sem amostra; a conferir)")
    if str(st or "").startswith("settled"):
        if ret == 0:
            return "perdida"
        if odd and abs(ret - stake * odd) <= _MEIO_CENTAVO:
            return "ganha"
        # s453 (691299159 do Gabriel): múltipla com perna anulada paga stake × `payoutMultiplier`
        # (70 × 4,482 = 313,74), não stake × a odd cheia. O dinheiro da casa prova a vitória, e a
        # Ficha deriva a odd (retorno ÷ stake). Vale para toda múltipla, qualquer tipo; na
        # simples o multiplicador é a própria odd, e fora dela segue recusada.
        mult = _d(b.get("payoutMultiplier"))
        if (len(b.get("outcomes") or []) > 1 and ret > 0 and mult and mult > 0
                and abs(ret - stake * mult) <= _MEIO_CENTAVO):
            return "ganha"
    raise Recusa(f"status {st!r} com payout {b.get('payout')!r} sobre amount {b.get('amount')!r} "
                 f"e odd {_odd(b)!r} (sem amostra; a conferir)")


# O nome que a casa escreve para o `slug` do esporte, medido nos crus de `captura_crua` (30 dias
# até 23/11/2026: 4.502 pernas de props com nome, em 3.221 crus de três contas; harness:
# `tests/test_adaptador_stc.py::test_props_aberta_monta_com_o_uuid_e_bate_com_a_liquidada`).
# Só os três esportes que a props aberta trouxe (1.428 pernas). `basketball` sai `Basquetebol`
# (2.116 pernas) e não `Basquete` (83): a casa escreve os dois, às vezes na mesma conta, e o
# dicionário da Stake.com aprendeu as chaves de descrição no majoritário.
_ESPORTE_DO_SLUG = {"basketball": "Basquetebol", "ice-hockey": "Hóquei no Gelo",
                    "american-football": "Futebol Americano"}


def _fixture(fx: dict) -> dict:
    fx = fx or {}
    tor = fx.get("tournament") or {}
    sp = ((tor.get("category") or {}).get("sport")) or {}
    dados = fx.get("data") or {}
    # `teams` diz quem é mandante (`qualifier`); corrida e outright não têm times.
    times = {t.get("qualifier"): _limpo(t.get("name")) for t in (dados.get("teams") or []) if isinstance(t, dict)}
    casa, fora = times.get("home"), times.get("away")
    # E1.3 passo 2 (s465): a lista de ABERTAS não pede o nome do esporte, só o `slug`. Ele vira o
    # nome que a PRÓPRIA casa escreve na liquidada (`_ESPORTE_DO_SLUG`), para a aberta cair nas
    # mesmas chaves de esporte, categoria e DESCRIÇÃO do dicionário: a descrição da 1ª gravação
    # congela (o UPSERT só a refaz em `sync`/REVISAR). Slug fora do mapa: esporte vazio, IA.
    return {"evento": _limpo(fx.get("name") or dados.get("name")), "liga_casa": _limpo(tor.get("name")) or None,
            "esporte_casa": _limpo(sp.get("name")) or _ESPORTE_DO_SLUG.get(_limpo(sp.get("slug"))),
            "inicio": _iso(dados.get("startTime")),
            "mandante": casa or None, "visitante": fora or None}


# XMulti: resultado da perna comum em `result._status`. `voidedLost` (1 caso medido, 696459550 do
# Gabriel, bilhete perdido) não se afirma: a perna fica sem resultado, e só em bilhete perdido.
_PERNA_XM = {"won": "ganha", "lost": "perdida", "voided": "anulada"}

# E1.3 parte nova (s465, 29/11): a perna que a casa ainda não liquidou, num bilhete que JÁ perdeu.
# Medido em 30 dias (até 29/11/2026, 723 crus de XMulti settled de três contas): 59
# códigos perdidos passaram por um cru assim. `providerBet` `confirmAccepted` só aparece em
# bilhete perdido (129 pernas: 68 props, 49 comuns `pending`, 12 comuns `won`), e `pending` com
# `settleAccepted` também (14). Em todo cru seguinte a perna virou `settleAccepted`, com a mesma
# cotação, e o dinheiro do bilhete não mudou em nenhum dos 59 (stake, payout e odd iguais).
_PROVIDER_LIQUIDADO = "settleAccepted"
_PROVIDER_PENDENTE = "confirmAccepted"


def _status_xmulti(b: dict) -> str:
    st = b.get("_betStatus")
    if b.get("active") is True or st == "confirmed":
        raise Recusa("XMulti aberta sem amostra (a perna traz a cotação ao vivo; o texto leva à IA)")
    if st != "settled":
        raise Recusa(f"XMulti _betStatus {st!r} sem amostra (o texto leva à IA)")
    if _limpo(b.get("currency")).lower() != "usdt":
        raise Recusa(f"XMulti em {b.get('currency')!r} sem amostra (medida só em USDT)")
    if _d(b.get("cashoutMultiplier")) not in (None, 0):
        raise Recusa(f"XMulti com cashoutMultiplier {b.get('cashoutMultiplier')!r} sem amostra")
    stake, ret, mult = _d(b.get("amount")), _d(b.get("payout")), _d(b.get("payoutMultiplier"))
    if stake is None or stake <= 0 or ret is None:
        raise Recusa("XMulti sem amount ou sem payout")
    if abs(ret - stake) <= _MEIO_CENTAVO:
        return "anulada"
    if ret == 0:
        return "perdida"
    if ret > stake and mult and abs(ret - stake * mult) <= _MEIO_CENTAVO:
        return "ganha"
    raise Recusa(f"XMulti com payout {b.get('payout')!r} sobre amount {b.get('amount')!r} e "
                 f"payoutMultiplier {b.get('payoutMultiplier')!r} (sem amostra; a conferir)")


def _perna_xmulti(o: dict, status: str) -> dict:
    precos = o.get("prices") or []
    if len(precos) != 1:
        raise Recusa(f"perna XMulti com {len(precos)} preços sem amostra")
    if o.get("deductions") or (o.get("result") or {}).get("deadheatMultiplier") not in (None, 0):
        raise Recusa("perna XMulti com dedução ou dead heat sem amostra")
    pb = (o.get("providerBet") or {}).get("status")
    if pb != _PROVIDER_LIQUIDADO and not (pb == _PROVIDER_PENDENTE and status == "perdida"):
        raise Recusa(f"perna XMulti com providerBet {pb!r} sem amostra")
    p = precos[0]
    mt = (o.get("_market") or {}).get("__typename")
    res = (o.get("result") or {}).get("_status")
    # Perna que a casa ainda não liquidou, num bilhete perdido: o resultado dela não se afirma,
    # nem o `won` que já aparece com o `providerBet` em `confirmAccepted` (o `pending` já sai sem
    # resultado, porque não está no `_PERNA_XM`).
    pendente = status == "perdida" and pb == _PROVIDER_PENDENTE
    if mt == "SwishMarket":
        if o.get("result") is not None:
            raise Recusa("perna de props da XMulti com resultado, sem amostra")
        return _perna_swish({"outcome": p.get("outcome"), "lineType": p.get("lineType"),
                             "odds": p.get("odds")}, None)
    if mt != "SportMarket":
        raise Recusa(f"perna XMulti de mercado {mt!r} sem amostra")
    if res not in _PERNA_XM and not (res in ("voidedLost", "pending") and status == "perdida"):
        raise Recusa(f"perna XMulti com resultado {res!r} sem amostra")
    return dict(_fixture(o.get("_fixture")), mercado_casa=_limpo((o.get("_market") or {}).get("name")),
                selecao_casa=_limpo((p.get("outcome") or {}).get("name")), linha=None,
                odd=numero(p.get("odds")), status_perna=None if pendente else _PERNA_XM.get(res))


def _perna_sport(o: dict) -> dict:
    fx = _fixture(o.get("fixture"))
    out = o.get("outcome") or {}
    estado = "anulada" if numero(out.get("voidFactor")) == "1" else _PERNA.get(str(o.get("status") or ""))
    return dict(fx, mercado_casa=_limpo((o.get("market") or {}).get("name")), selecao_casa=_limpo(out.get("name")),
                linha=None, odd=numero(o.get("odds")), status_perna=estado)


def _perna_swish(o: dict, herdado) -> dict:
    out = o.get("outcome") or {}
    game = ((out.get("market") or {}).get("game")) or {}
    fx = _fixture(game.get("fixture"))
    if not fx["evento"]:
        fx["evento"] = " - ".join(x for x in (game.get("homeTeam"), game.get("awayTeam")) if x)
    jogador = _limpo((out.get("competitor") or {}).get("name"))
    linha = numero(out.get("line"))
    # s465 (Stake.com, 01/12/2026): o jogador vai TAMBÉM em campo próprio. No mercado
    # `<jogador> <estatística>` não há marca de onde o nome acaba, e o `{jogador}` do dicionário
    # nunca se formava: cada jogador novo era uma chave nova, indo para a IA.
    return dict(fx, mercado_casa=f"{jogador} {_limpo(out.get('name'))}".strip(),
                selecao_casa=f"{_limpo(o.get('lineType'))} {linha or ''}".strip(), linha=linha,
                odd=numero(o.get("odds")), status_perna="anulada" if o.get("cancel") else herdado,
                jogador=jogador or None)


def _codigo_da_aberta(cru: dict) -> str:
    """E1.3 passo 2 (s465): a props ABERTA (`SwishBet`) não traz `iid`, e o código dela é o UUID
    do `bet.id`, o MESMO que a extensão grava (`stc_inject._codigo`) e que o `aliases()` da
    liquidada devolve para o `/salvar` adotar a linha. Só a props, só aberta e só sem `iid`
    nenhum: a XMulti aberta segue com a IA (a perna traz a cotação ao vivo), e `iid` de outro
    prefixo segue recusado. Medido (23/11/2026, 30 dias): nas 383 passagens aberta → liquidada
    a stake, a odd do bilhete e a odd de cada perna não mudaram."""
    b = cru.get("bet") or {}
    if b.get("__typename") != "SwishBet" or str(cru.get("iid") or "").strip():
        return ""
    if not (b.get("active") is True or b.get("status") in ("confirmed", "pending")):
        return ""
    return str(b.get("id") or "").strip()


def adaptar(cru: dict, casa_key: str) -> dict:
    cod = codigo(cru) or _codigo_da_aberta(cru)
    if not cod:
        raise Recusa("bilhete sem iid")
    b = cru.get("bet") or {}
    tipo = b.get("__typename")
    if tipo not in ("SportBet", "SwishBet", "SportsbookXMultiBet"):
        raise Recusa(f"tipo {tipo!r} sem amostra (o texto leva à IA)")
    for campo in ("promotionBet",):
        if b.get(campo):
            raise Recusa(f"{campo} sem amostra (o texto leva à IA)")
    for campo in ("customPrices", "adjustments", "cashouts"):
        if b.get(campo):
            raise Recusa(f"{campo} preenchido sem amostra (o texto leva à IA)")
    xm = tipo == "SportsbookXMultiBet"
    status = _status_xmulti(b) if xm else _status(b)
    outs = b.get("outcomes") or []
    if not outs:
        raise Recusa("bilhete sem outcomes")
    if xm:
        if len(outs) < 2:
            raise Recusa(f"XMulti com {len(outs)} perna sem amostra")
        pernas = [_perna_xmulti(o, status) for o in outs]
        if status == "ganha" and any(p["status_perna"] == "perdida" for p in pernas):
            # Ganha pelo dinheiro com uma perna comum perdida não se explica (a CopaWin teve 6
            # assim, E1.2). Sem amostra, fica com a IA.
            raise Recusa("XMulti ganha com perna perdida (sem amostra; a conferir)")
    elif tipo == "SportBet":
        pernas = [_perna_sport(o) for o in outs]
    else:
        herdado = status if len(outs) == 1 and status in ("aberta", "ganha", "perdida") else None
        pernas = [_perna_swish(o, herdado) for o in outs]
    ret = numero(b.get("payout"))
    return {
        "versao": "ficha/1",
        "casa": casa_key,
        "codigo": cod,
        "colocada_em": _iso(b.get("createdAt")),
        "liquidada_em": None,
        "status": status,
        "status_casa": (f"{tipo} · _betStatus {b.get('_betStatus')}" if xm else
                        f"{tipo} · status {b.get('status')} · customBet {b.get('customBet')}"),
        "moeda": _limpo(b.get("currency")).upper() or None,
        "stake": numero(b.get("amount")),
        "stake_freebet": None,
        "odd": numero(b.get("_potentialMultiplier") if xm else _odd(b)),
        "odd_calculada": False,
        "retorno": None if status == "aberta" else "0" if status == "perdida" else ret,
        "tipo": "multipla" if len(pernas) > 1 else "simples",
        "sistema": None,
        "pernas": pernas,
        "origem": "servidor:adaptador_stc",
    }
