"""Adaptador da DeuSorte (família `ds`, plataforma própria `deusorte.bet`; s475).

A 4ª plataforma nova que chegou pelo ENSINO (New Bookies [Sharpenup], pacote #6, Gabriel,
10/12/2026). O cru é um item de `bets[]` do `GET /api/sportsbook/my-bets`, o mesmo que o
`ds_inject.js` busca, e chega VERBATIM. A leitura de cada campo é a do `formatTicketDS` do
`content.js` e da `CASA_DEUSORTE.md`. A gravação tinha 9 apostas, TODAS em aberto
(`extensor/harness/fixtures/deusorte.my-bets.json`); o vocabulário da liquidada saiu do JS público
do site (`/_nuxt/BK3BCEVF.js`). Ninguém daqui leu o card: o valor esperado dos testes sai do
dinheiro do JSON.

  • dinheiro e odd em NÚMERO, em reais: `stake`, `payout` (o que pagou; null na aberta),
    `potential_return` (o da colocação, nunca entra), `total_odds`.
  • status pelo DINHEIRO, com o `status` cru concordando:
      `pending` → aberta ·
      `payout` = `stake` → anulada (qualquer rótulo, `void` e `refunded` inclusive) ·
      `won` + `payout` = `stake` × `total_odds` no centavo → ganha ·
      `lost` + `payout` 0 ou nulo + alguma perna `lost` → perdida (`lost` com retorno é o
      "Retorno parcial" da tela: recusa).
    Qualquer outra combinação RECUSA (o texto leva à IA, que lê o bloco "a conferir").
  • datas em ISO com fuso (`placed_at`, `settled_at`, `selections[].commence` = o INÍCIO).
  • código = `reference` (`sb_…`, o "ID da aposta" do card), nunca o `id` numérico.
  • mercado e seleção chegam em CÓDIGO. O nome do mercado vem da tabela da PRÓPRIA casa
    (`ds_mercados.json`, copiada do bundle, data e URL no cabeçalho); código fora da tabela
    recusa. A seleção só se traduz nos tokens genéricos que a tela trata igual em todo mercado
    (lado, mais/menos com linha, sim/não); qualquer outra recusa.
  • esporte: `sport` (`tennis`), cru em `esporte_casa`. Evento = `match`.
  • Sem amostra, RECUSA: `mode` fora de single/multi (`builder` é o criar aposta), `cashout`,
    perna com `parcial` (meia), `pa` 2 (pagamento antecipado), `super` (super odd), perna de
    liquidada com resultado fora de won/lost/void.
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from . import Recusa, numero

_TABELA = json.loads(Path(__file__).with_name("ds_mercados.json").read_text(encoding="utf-8"))
_MERCADOS = _TABELA["mercados"]
_PERNA = {"won": "ganha", "lost": "perdida", "void": "anulada"}
_CENTAVO = Decimal("0.01")

# s465 (consultoria, 14/12/2026): a tabela da casa não leva o esporte. O código `totals` sai
# "Total de Gols" também no tênis e no basquete (crus de 13/12: tênis 5 códigos, basquete 1), e a
# chave do dicionário não leva esporte: o "total de gols | mais de {n}" que a semente aprendeu no
# futebol (`Gols`) gravaria o total de games do tênis como `Gols` (sb_w2rb…, 13/12, pela IA).
# Rótulo de gol só vale onde a unidade é gol (futebol e hóquei, os dois medidos). Tênis troca
# para games (`MASTER_APOSTAS`: Games, "Mercados de games em Tênis"), só no `totals`, o único
# medido. Qualquer outro esporte RECUSA: sem regra, vai à IA.
_ROTULO_DE_GOL = frozenset(k for k, v in _MERCADOS.items() if "Gol" in v)
_ESPORTES_DE_GOL = frozenset({"football", "ice-hockey"})
_GOL_POR_ESPORTE = {("tennis", "totals"): "Total de Games"}


def _mercado(p: dict) -> str:
    m, esporte = p.get("market"), p.get("sport")
    if m not in _ROTULO_DE_GOL or esporte in _ESPORTES_DE_GOL:
        return _MERCADOS[m]
    if (esporte, m) in _GOL_POR_ESPORTE:
        return _GOL_POR_ESPORTE[(esporte, m)]
    raise Recusa(f"mercado {m!r} ({_MERCADOS[m]}) em {esporte!r}: rótulo de gol sem regra para o esporte")


def bilhetes_da_resposta(resposta) -> list:
    if isinstance(resposta, dict) and isinstance(resposta.get("bets"), list):
        return resposta["bets"]
    return []


def codigo(cru) -> str:
    return str((cru or {}).get("reference") or "") if isinstance(cru, dict) else ""


def _d(v) -> Decimal | None:
    n = numero(v)
    return Decimal(n) if n is not None else None


def _selecao(s: dict) -> str:
    """Os ramos genéricos do `Ba` da tela; fora deles, recusa (chutar rótulo é inventar)."""
    v, ln = s.get("selection"), s.get("line")
    lado = {"home": s.get("home"), "away": s.get("away")}
    if v in lado:
        if not lado[v]:
            raise Recusa(f"seleção {v!r} sem o nome do time")
        return str(lado[v])
    if v == "draw":
        return "Empate"
    if v in ("over", "under") and ln not in (None, ""):
        return ("Mais de " if v == "over" else "Menos de ") + str(ln)
    if v == "yes":
        return "Sim"
    if v == "no":
        return "Não"
    raise Recusa(f"seleção {v!r} do mercado {s.get('market')!r} sem tradução genérica")


def _status(t: dict, pernas: list) -> str:
    st = t.get("status")
    cru = f"status {st!r}"
    stake, pago, odd = _d(t.get("stake")), _d(t.get("payout")), _d(t.get("total_odds"))
    if stake is None or stake <= 0:
        raise Recusa(f"{cru}: sem stake")
    if st == "pending":
        if pago:
            raise Recusa(f"{cru}: aberta com payout {pago} (a conferir)")
        return "aberta"
    if st == "cashout":
        raise Recusa(f"{cru}: cashout sem amostra")
    if pago is not None and abs(pago - stake) < _CENTAVO:
        return "anulada"
    if st == "won" and pago is not None and odd is not None and odd > 1 \
            and abs(pago - stake * odd) <= _CENTAVO:
        return "ganha"
    if st == "lost" and not pago and any(p.get("result") == "lost" for p in pernas):
        return "perdida"
    raise Recusa(f"{cru}: payout {pago} sobre stake {stake} @ {odd} não fecha (a conferir)")


def adaptar(t: dict, casa_key: str) -> dict:
    if not isinstance(t, dict) or not t.get("reference"):
        raise Recusa("bilhete sem reference")
    if t.get("mode") not in ("single", "multi"):
        raise Recusa(f"mode {t.get('mode')!r} sem amostra (só single/multi medidos)")
    pernas = [p for p in (t.get("selections") or []) if isinstance(p, dict)]
    if not pernas:
        raise Recusa("aposta sem seleções")
    for p in pernas:
        if p.get("parcial"):
            raise Recusa(f"perna {p.get('parcial')!r} (meia) sem amostra")
        if p.get("pa") == 2:
            raise Recusa("pagamento antecipado sem amostra")
        if p.get("super") is not None:
            raise Recusa("super odd sem amostra")
        if p.get("market") not in _MERCADOS:
            raise Recusa(f"mercado {p.get('market')!r} fora da tabela da casa")
        _mercado(p)                       # rótulo de gol em esporte sem regra recusa aqui
    status = _status(t, pernas)
    if status != "aberta":
        for p in pernas:
            if p.get("result") not in _PERNA:
                raise Recusa(f"perna com result {p.get('result')!r} numa liquidada (a conferir)")
    return {
        "versao": "ficha/1",
        "casa": casa_key,
        "codigo": str(t["reference"]),
        "colocada_em": t.get("placed_at") or None,
        "liquidada_em": t.get("settled_at") or None,
        "status": status,
        "status_casa": f"status {t.get('status')} · mode {t.get('mode')}",
        "moeda": None,
        "stake": numero(t.get("stake")),
        "stake_freebet": None,
        "odd": numero(t.get("total_odds")),
        "odd_calculada": False,
        "retorno": None if status == "aberta" else (numero(t.get("payout")) or "0"),   # perdida com payout nulo: não pagou nada
        "tipo": "simples" if len(pernas) == 1 else "multipla",
        "sistema": None,
        "pernas": [{
            "esporte_casa": p.get("sport") or None,
            "evento": p.get("match") or " x ".join(x for x in (p.get("home"), p.get("away")) if x),
            "mercado_casa": _mercado(p),
            "selecao_casa": _selecao(p),
            "odd": numero(p.get("odds")),
            "inicio": p.get("commence") or None,
            # Na aberta, perna já decidida leva o resultado dela; a pendente fica aberta.
            "status_perna": _PERNA.get(p.get("result"), "aberta") if status == "aberta" else _PERNA[p.get("result")],
        } for p in pernas],
        "origem": "servidor:adaptador_ds",
    }
