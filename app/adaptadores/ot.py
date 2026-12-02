"""Adaptador da Oddsturbo (família `ot`, plataforma própria `oddsturbo.com`; s473).

O cru é um item de `bilhetes[]` do `GET …/apostas?aba=aberto|resolvidas`, o mesmo que o
`ot_inject.js` escuta e repagina, e chega VERBATIM (o inject não o normaliza). A leitura de
cada campo é a do `formatTicketOT` do `content.js` e da `CASA_ODDSTURBO.md`. Escrito ANTES do
1º cru real chegar ao banco, sobre o recon de 02/12/2026 (Copy response de um usuário, não o
card: `extensor/harness/fixtures/oddsturbo.*.json`, 5 múltiplas de R$ 150, 1 aberta, 1 ganha,
3 perdidas). Ninguém daqui leu o card: o valor esperado dos testes sai do dinheiro do JSON.

  • dinheiro e odd do bilhete em TEXTO com ponto (`"150.00"`, `"10.173"`); odd da perna em
    número. `actual_payout` é o dinheiro que voltou (0 na perdida, null na aberta);
    `potential_payout` é o da colocação, não muda com perna meia, e nunca entra.
  • `total_odds` é o produto das pernas ARREDONDADO a 3 casas; o pagamento usa o produto
    CHEIO (JLV7SD36: 10,17315 → "10.173", pagou 1.525,97). A ganha fecha por um dos dois.
  • `total_odds` não é refeita com perna `refunded` (CB5U6FB2). Ganha com perna devolvida
    fecha por stake × produto das pernas NÃO devolvidas (a devolvida paga 1), e o
    `ficha._odd` grava retorno ÷ stake.
  • status pelo DINHEIRO, com o enum cru concordando:
      `pending` → aberta (stake e `total_odds`, sem retorno) ·
      `lost` + retorno 0 → perdida · `won` + retorno = stake → anulada ·
      `won` sem perna perdida ou aberta + retorno fechando no centavo → ganha.
    Qualquer outra combinação RECUSA (o texto leva à IA, que lê o bloco "a conferir").
  • datas em ISO com fuso (`placed_at` com `Z`, `pernas[].inicio` com `+00:00`).
  • código = `code` (8 caracteres), nunca o `id` UUID. Os 14 bilhetes da base por print já
    usam o `code` (medido em 02/12/2026, 8 caracteres em todos).
  • esporte: só `sportId` numérico (6046 futebol, 48242 basquete); o caminho do escudo diz o
    nome (`/api/escudos/football/…`), e é ele que vai em `esporte_casa`.
  • moeda: a API não manda. Vale a da conta (decisão do Feca, D0 pergunta 5).
  • Sem amostra, RECUSA: `slip_type` fora de `multiple` (a SIMPLES inclusive), múltipla
    ganha com perna meia (`half_won`/`half_lost`), sistema (`combos`), super odd / boost,
    freebet, `stake_bonus` > 0, pagamento antecipado / `resolvidoPor`, status desconhecido.
"""
from __future__ import annotations

import re
from decimal import Decimal

from . import Recusa, numero

_PERNA = {"pending": "aberta", "won": "ganha", "lost": "perdida", "half_won": "meio_ganha",
          "half_lost": "meio_perdida", "refunded": "anulada"}
_CENTAVO = Decimal("0.01")
_ESCUDO = re.compile(r"/escudos/([a-z0-9_-]+)/", re.I)


def bilhetes_da_resposta(resposta) -> list:
    if isinstance(resposta, dict) and isinstance(resposta.get("bilhetes"), list):
        return resposta["bilhetes"]
    return []


def codigo(cru) -> str:
    return str((cru or {}).get("code") or "") if isinstance(cru, dict) else ""


def _d(v) -> Decimal | None:
    n = numero(v)
    return Decimal(n) if n is not None else None


def _esporte(l: dict) -> str | None:
    esc = l.get("escudos") if isinstance(l.get("escudos"), dict) else {}
    for lado in ("casa", "fora"):
        src = (esc.get(lado) or {}).get("src") if isinstance(esc.get(lado), dict) else None
        m = _ESCUDO.search(str(src or ""))
        if m:
            return m.group(1)
    return str(l["sportId"]) if l.get("sportId") not in (None, "") else None


def _produto(odds) -> Decimal | None:
    p = Decimal(1)
    for o in odds:
        if o is None or o <= 1:
            return None
        p *= o
    return p


def _status(t: dict, pernas: list) -> str:
    st = t.get("status")
    cru = f"status {st!r}"
    stake, ret, odd = _d(t.get("total_stake")), _d(t.get("actual_payout")), _d(t.get("total_odds"))
    if stake is None or stake <= 0:
        raise Recusa(f"{cru}: sem total_stake")
    if st == "pending":
        return "aberta"
    if st not in ("won", "lost"):
        raise Recusa(f"{cru}: status sem amostra (a conferir)")
    if ret is None:
        raise Recusa(f"{cru}: liquidada sem actual_payout")
    pst = [p.get("status") for p in pernas]
    if st == "lost" and ret == 0:
        return "perdida"
    if st == "won" and abs(ret - stake) < _CENTAVO:
        return "anulada"
    if st == "won" and not ({"lost", "pending"} & set(pst)):
        if {"half_won", "half_lost"} & set(pst):
            raise Recusa(f"{cru}: múltipla ganha com perna meia, sem amostra (a conferir)")
        validas = _produto(_d(p.get("odd")) for p in pernas if p.get("status") != "refunded")
        for conta in (odd, validas):
            if conta is not None and abs(ret - stake * conta) <= _CENTAVO:
                return "ganha"
    raise Recusa(f"{cru}: retorno {ret} sobre stake {stake} @ {odd} com pernas {pst!r} não fecha "
                 "(a conferir)")


def adaptar(t: dict, casa_key: str) -> dict:
    if not isinstance(t, dict) or not t.get("code"):
        raise Recusa("bilhete sem code")
    tipo = t.get("slip_type")
    if tipo != "multiple":
        raise Recusa(f"slip_type {tipo!r} sem amostra (só `multiple` medido)")
    pernas = [p if isinstance(p, dict) else {} for p in (t.get("pernas") or [])]
    if len(pernas) < 2:
        raise Recusa(f"múltipla com {len(pernas)} perna(s)")
    if t.get("combos") is not None:
        raise Recusa("sistema (combos) sem amostra")
    if t.get("super_odd") or t.get("boost_id") is not None or t.get("super_odd_id") is not None \
            or t.get("odd_normal") is not None:
        raise Recusa("super odd / boost sem amostra")
    if t.get("freebet"):
        raise Recusa("freebet sem amostra")
    bonus = _d(t.get("stake_bonus"))
    if bonus is not None and bonus != 0:
        raise Recusa(f"stake_bonus {t.get('stake_bonus')!r} sem amostra")
    for p in pernas:
        if p.get("status") not in _PERNA:
            raise Recusa(f"perna com status {p.get('status')!r} não mapeado")
        if p.get("pagamentoAntecipado") or p.get("resolvidoPor") is not None:
            raise Recusa("pagamento antecipado / resolvidoPor sem amostra")
    status = _status(t, pernas)
    return {
        "versao": "ficha/1",
        "casa": casa_key,
        "codigo": str(t["code"]),
        "colocada_em": t.get("placed_at") or None,
        "liquidada_em": t.get("settled_at") or None,
        "status": status,
        "status_casa": f"status {t.get('status')} · slip_type {tipo}",
        "moeda": None,
        "stake": numero(t.get("total_stake")),
        "stake_freebet": None,
        "odd": numero(t.get("total_odds")),
        "odd_calculada": False,
        "retorno": None if status == "aberta" else numero(t.get("actual_payout")),
        "tipo": "multipla",
        "sistema": None,
        "pernas": [{
            "esporte_casa": _esporte(p),
            "evento": p.get("jogo") or "",
            "mercado_casa": p.get("mercado") or "",
            "selecao_casa": p.get("opcao") or "",
            "odd": numero(p.get("odd")),
            "inicio": p.get("inicio") or None,
            "status_perna": _PERNA[p["status"]],
        } for p in pernas],
        "origem": "servidor:adaptador_ot",
    }
