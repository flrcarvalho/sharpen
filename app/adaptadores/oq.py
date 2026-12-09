"""Adaptador da plataforma OddsIQ (família `oq`; Super Beteiros, `superbeteiros.com`; s474).

A 3ª plataforma nova que chegou pelo ENSINO (New Bookies [Sharpenup], pacote #4, Gabriel,
09/12/2026). O cru é um item de `apostas[]` do `GET /bets/c/_api/<portal>/v2/apostas?limite=…`,
o mesmo que o `oq_inject.js` busca, e chega VERBATIM. A leitura de cada campo é a do
`formatTicketOQ` do `content.js` e da `CASA_SUPERBETEIROS.md`. A conta do Gabriel tinha UMA aposta
(uma dupla ganha, `extensor/harness/fixtures/superbeteiros.apostas.json`); o vocabulário que a
amostra não mostrou saiu do JS público do site (schema zod e de-para da tela). Ninguém daqui leu
o card: o valor esperado dos testes sai do dinheiro do JSON.

  • dinheiro e odd em NÚMERO, em reais (assumido): `valor` (stake), `pago` (o que pagou;
    nullable), `retorno` (o POTENCIAL da colocação, nunca entra), `odd`.
  • status pelo DINHEIRO, com o cru concordando:
      `status` ≠ `settled` → aberta ·
      `pago` = `valor` → anulada (qualquer rótulo) ·
      `resultado` `won` + `pago` = `valor` × `odd` no centavo → ganha (medido) ·
      `resultado` ∉ {won, void} + `pago` 0 ou nulo + alguma perna `lost` → perdida (o rótulo da
      perdida não foi medido; a tela chama de perdida todo resultado que não é won/void).
    Qualquer outra combinação RECUSA (o texto leva à IA, que lê o bloco "a conferir").
  • a perna da liquidada continua `status: "open"` (medido): o resultado da perna é
    `legs["v2:<jogo>#<índice>"].outcome`.
  • data: a casa NÃO publica o início do evento na lista. As pernas vão sem `inicio`, e o
    `ficha.derivar` usa a colocação (`em`), como na 3et. O `fixture_id` começa por AAAAMMDD, mas
    tirar a data dele é dedução (fuso desconhecido), e o CLAUDE.md proíbe data estimada.
  • código = `ref` (`OQ-XXXX-XXXX`), nunca o `id` UUID.
  • esporte: a lista não manda. Vai nulo.
  • Sem amostra, RECUSA: `origem` ≠ `v2`, `turbo`, `vale`, pagamento antecipado (`pa`), criar
    aposta (`tipo` `criar` / `sub`), perna com `outcome` fora do de-para, perna meia.
"""
from __future__ import annotations

from decimal import Decimal

from . import Recusa, numero

_PERNA = {"won": "ganha", "lost": "perdida", "void": "anulada"}
_CENTAVO = Decimal("0.01")


def bilhetes_da_resposta(resposta) -> list:
    if isinstance(resposta, dict) and isinstance(resposta.get("apostas"), list):
        return resposta["apostas"]
    return []


def codigo(cru) -> str:
    return str((cru or {}).get("ref") or "") if isinstance(cru, dict) else ""


def _d(v) -> Decimal | None:
    n = numero(v)
    return Decimal(n) if n is not None else None


def _resultados_pernas(t: dict, pernas: list) -> list:
    """O `outcome` de cada perna, pela chave da tela (`v2:<jogo>#<índice>`); None se não há."""
    legs = t.get("legs") if isinstance(t.get("legs"), dict) else {}
    out = []
    for i, p in enumerate(pernas):
        jogo = p.get("jogo")
        lg = legs.get(f"v2:{'?' if jogo is None else jogo}#{i}")
        out.append(lg.get("outcome") if isinstance(lg, dict) else None)
    return out


def _status(t: dict, rp: list) -> str:
    st, res = t.get("status"), t.get("resultado")
    cru = f"status {st!r} · resultado {res!r}"
    stake, pago, odd = _d(t.get("valor")), _d(t.get("pago")), _d(t.get("odd"))
    if stake is None or stake <= 0:
        raise Recusa(f"{cru}: sem valor")
    if st != "settled":
        if pago:
            raise Recusa(f"{cru}: aberta com pago {pago} (a conferir)")
        return "aberta"
    if pago is not None and abs(pago - stake) < _CENTAVO:
        return "anulada"
    if res == "won" and pago is not None and odd is not None and odd > 1 \
            and abs(pago - stake * odd) <= _CENTAVO:
        return "ganha"
    if res not in ("won", "void") and not pago and "lost" in rp:
        return "perdida"
    raise Recusa(f"{cru}: pago {pago} sobre valor {stake} @ {odd} com pernas {rp!r} não fecha "
                 "(a conferir)")


def adaptar(t: dict, casa_key: str) -> dict:
    if not isinstance(t, dict) or not t.get("ref"):
        raise Recusa("bilhete sem ref")
    if t.get("origem") != "v2":
        raise Recusa(f"origem {t.get('origem')!r} sem amostra (só `v2` medido)")
    for campo in ("turbo", "vale"):
        if t.get(campo) is not None:
            raise Recusa(f"{campo} {t.get(campo)!r} sem amostra")
    pernas = [p for p in (t.get("pernas") or []) if isinstance(p, dict)]
    if not pernas:
        raise Recusa("aposta sem pernas")
    for p in pernas:
        if p.get("pa"):
            raise Recusa("pagamento antecipado sem amostra")
        if p.get("tipo") != "simples" or p.get("sub"):
            raise Recusa(f"perna tipo {p.get('tipo')!r} (criar aposta) sem amostra")
    rp = _resultados_pernas(t, pernas)
    status = _status(t, rp)
    if status != "aberta":
        for r in rp:
            if r not in _PERNA:
                raise Recusa(f"perna com outcome {r!r} sem amostra (a conferir)")
    return {
        "versao": "ficha/1",
        "casa": casa_key,
        "codigo": str(t["ref"]),
        "colocada_em": t.get("em") or None,
        "liquidada_em": None,             # a lista não publica a liquidação
        "status": status,
        "status_casa": f"status {t.get('status')} · resultado {t.get('resultado')} · origem {t.get('origem')}",
        "moeda": None,
        "stake": numero(t.get("valor")),
        "stake_freebet": None,
        "odd": numero(t.get("odd")),
        "odd_calculada": False,
        "retorno": None if status == "aberta" else (numero(t.get("pago")) or "0"),   # perdida com `pago` nulo: não pagou nada
        "tipo": "simples" if len(pernas) == 1 else "multipla",
        "sistema": None,
        "pernas": [{
            "esporte_casa": None,
            "evento": p.get("evento") or "",
            "mercado_casa": p.get("mercado") or "",
            "selecao_casa": p.get("sel") or "",
            "odd": numero(p.get("odd")),
            "inicio": None,               # a casa não publica (colocação, ver acima)
            # Na aberta, perna já decidida leva o resultado dela; a pendente fica aberta.
            "status_perna": _PERNA.get(r, "aberta") if status == "aberta" else _PERNA[r],
        } for p, r in zip(pernas, rp)],
        "origem": "servidor:adaptador_oq",
    }
