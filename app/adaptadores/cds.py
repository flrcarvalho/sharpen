"""Adaptador da Chute da Sorte (família `cds`, plataforma própria `br-chutedasorte.com`; s473).

A 2ª casa que chegou pelo ENSINO (New Bookies [Sharpenup], pacote #2, Gabriel, 04/12/2026). O
cru é um item de `items[]` do `GET /api/my-slips?filtro=todos`, o mesmo que o `cds_inject.js`
busca, e chega VERBATIM. A leitura de cada campo é a do `formatTicketCDS` do `content.js` e da
`CASA_CHUTEDASORTE.md`. Escrito sobre a gravação (`extensor/harness/fixtures/chutedasorte.*.json`,
12 SIMPLES de futebol: 2 abertas, 5 ganhas, 5 perdidas). Ninguém daqui leu o card: o valor
esperado dos testes sai do dinheiro do JSON.

  • dinheiro e odd em NÚMERO, em reais: `stake`, `payout` (o que voltou: 0 na perdida, null na
    aberta), `payoutPotential` (o da colocação, nunca entra), `priceFinal` (a odd; igual ao
    `pricePre` nas 12).
  • status pelo DINHEIRO, com o `result` cru concordando:
      `open` → aberta (stake e odd, sem retorno) ·
      `lost` + payout 0 → perdida · payout = stake → anulada ·
      `won` + payout = stake × `priceFinal` no centavo → ganha.
    Qualquer outra combinação RECUSA (o texto leva à IA, que lê o bloco "a conferir").
  • datas em ISO UTC (`createdAt`, `settledAt`, `groups[].startsAt`).
  • código = `code` (8 caracteres), nunca o `id` numérico (que é o cursor `antes=` da lista).
  • esporte: `groups[].sport` (`soccer`), cru em `esporte_casa`. Evento = `home x away`.
  • moeda: a API não manda. Vale a da conta.
  • MÚLTIPLA (s465, consultoria 14/12/2026; amostra: as 9 da Superscore, Gabriel, 12/12, 3 grupos
    de 1 perna, todas perdidas): `kind` `multipla`, um grupo por jogo (`kind` `single`, 1 perna),
    cada grupo vira uma perna com a odd dele (`priceFinal`). A odd do bilhete é o `priceFinal`
    do bilhete (o produto arredondado pela casa). Perdida precisa de ao menos uma perna perdida.
    O `turbo` da múltipla (5% sobre o lucro, `payoutPotential` = stake + lucro × 1,05) só passa
    com `bonus` 0: ele não mexe no dinheiro de perdida nem de aberta. Ganha com turbo paga acima
    de stake × odd e cai na recusa do dinheiro, que é onde deve cair até haver amostra.
  • Sem amostra, RECUSA: `kind` fora de `simples`/`multipla`, simples com mais de um grupo,
    grupo com mais de uma perna ou `kind` fora de `single`, múltipla de um grupo só, `turbo` na
    simples ou com bônus, `freeBet`, `bonusStake`, `cashoutValue`, `closedReason`, boost,
    pagamento antecipado, `status` fora de `validated`, `result` desconhecido.
"""
from __future__ import annotations

from decimal import Decimal

from . import Recusa, numero

_PERNA = {"open": "aberta", "won": "ganha", "lost": "perdida"}
_CENTAVO = Decimal("0.01")


def bilhetes_da_resposta(resposta) -> list:
    if isinstance(resposta, dict) and isinstance(resposta.get("items"), list):
        return resposta["items"]
    return []


def codigo(cru) -> str:
    return str((cru or {}).get("code") or "") if isinstance(cru, dict) else ""


def _d(v) -> Decimal | None:
    n = numero(v)
    return Decimal(n) if n is not None else None


def _status(t: dict) -> str:
    st = t.get("result")
    cru = f"result {st!r}"
    stake, ret, odd = _d(t.get("stake")), _d(t.get("payout")), _d(t.get("priceFinal"))
    if stake is None or stake <= 0:
        raise Recusa(f"{cru}: sem stake")
    if st == "open":
        if ret is not None:
            raise Recusa(f"{cru}: aberta com payout {ret} (a conferir)")
        return "aberta"
    if st not in ("won", "lost"):
        raise Recusa(f"{cru}: result sem amostra (a conferir)")
    if ret is None:
        raise Recusa(f"{cru}: liquidada sem payout")
    if abs(ret - stake) < _CENTAVO:
        return "anulada"
    if st == "lost" and ret == 0:
        return "perdida"
    if st == "won" and odd is not None and odd > 1 and abs(ret - stake * odd) <= _CENTAVO:
        return "ganha"
    raise Recusa(f"{cru}: payout {ret} sobre stake {stake} @ {odd} não fecha (a conferir)")


def _turbo_sem_efeito(t: dict) -> bool:
    """Múltipla: o turbo só passa sem bônus creditado (ele não mexe no dinheiro conferido)."""
    tb = t.get("turbo")
    return isinstance(tb, dict) and tb.get("bonus") in (None, 0)


def _perna(g: dict, status: str) -> dict:
    if g.get("boost") is not None or g.get("boostPercent") is not None:
        raise Recusa("boost sem amostra")
    if g.get("kind") not in (None, "single"):
        raise Recusa(f"grupo de kind {g.get('kind')!r} sem amostra")
    pernas = [p for p in (g.get("legs") or []) if isinstance(p, dict)]
    if len(pernas) != 1:
        raise Recusa(f"{len(pernas)} perna(s) no grupo: só o grupo de 1 perna foi medido")
    perna = pernas[0]
    if perna.get("earlyPayout") is not None:
        raise Recusa("pagamento antecipado sem amostra")
    rp = perna.get("result") if perna.get("result") is not None else g.get("result")
    if rp is None and status != "aberta":
        raise Recusa("perna sem result numa aposta liquidada")
    status_perna = "aberta" if rp is None else _PERNA.get(rp)
    if status_perna is None:
        raise Recusa(f"perna com result {rp!r} não mapeado")
    return {
        "esporte_casa": g.get("sport") or None,
        "evento": " x ".join(x for x in (g.get("home"), g.get("away")) if x),
        "mercado_casa": perna.get("market") or "",
        "selecao_casa": perna.get("label") or "",
        "odd": numero(perna.get("priceFinal")),
        "inicio": g.get("startsAt") or None,
        "status_perna": status_perna,
    }


def adaptar(t: dict, casa_key: str) -> dict:
    if not isinstance(t, dict) or not t.get("code"):
        raise Recusa("bilhete sem code")
    kind = t.get("kind")
    if kind not in ("simples", "multipla"):
        raise Recusa(f"kind {kind!r} sem amostra (só `simples` e `multipla` medidos)")
    if t.get("status") != "validated":
        raise Recusa(f"status {t.get('status')!r} sem amostra (só `validated` medido)")
    for campo in ("turbo", "freeBet", "bonusStake", "cashoutValue", "closedReason"):
        if campo == "turbo" and kind == "multipla" and _turbo_sem_efeito(t):
            continue
        if t.get(campo) not in (None, 0, False, ""):
            raise Recusa(f"{campo} {t.get(campo)!r} sem amostra")
    grupos = [g for g in (t.get("groups") or []) if isinstance(g, dict)]
    if kind == "simples" and len(grupos) != 1:
        raise Recusa(f"{len(grupos)} grupo(s): a simples medida tem 1 grupo")
    if kind == "multipla" and len(grupos) < 2:
        raise Recusa(f"múltipla com {len(grupos)} grupo(s): a medida tem um grupo por jogo")
    status = _status(t)
    pernas = [_perna(g, status) for g in grupos]
    if status == "perdida" and not any(p["status_perna"] == "perdida" for p in pernas):
        raise Recusa("perdida sem perna perdida (a conferir)")
    return {
        "versao": "ficha/1",
        "casa": casa_key,
        "codigo": str(t["code"]),
        "colocada_em": t.get("createdAt") or None,
        "liquidada_em": t.get("settledAt") or None,
        "status": status,
        "status_casa": f"result {t.get('result')} · status {t.get('status')} · kind {kind}",
        "moeda": None,
        "stake": numero(t.get("stake")),
        "stake_freebet": None,
        "odd": numero(t.get("priceFinal")),
        "odd_calculada": False,
        "retorno": None if status == "aberta" else numero(t.get("payout")),
        "tipo": kind,
        "sistema": None,
        "pernas": pernas,
        "origem": "servidor:adaptador_cds",
    }
