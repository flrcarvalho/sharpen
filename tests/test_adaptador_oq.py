"""Gate do adaptador `oq` (plataforma OddsIQ; Super Beteiros, `superbeteiros.com`), s474.

O cru vem da fixture `extensor/harness/fixtures/superbeteiros.apostas.json`: a resposta de
`GET /bets/c/_api/<portal>/v2/apostas?limite=50` da gravação de ensino #4 (Gabriel, New Bookies,
09/12/2026), verbatim. A conta tinha UMA aposta: dupla ganha, 400 @ 4,83, pagou 1932.

PROCEDÊNCIA: ninguém daqui leu o CARD. O valor esperado sai do DINHEIRO do próprio JSON
(`pago` contra `valor` × `odd`), com a conta escrita ao lado. A data é a colocação (`em`, UTC;
a casa não publica o início do evento), e a da planilha sai pelo `ficha.derivar` em Brasília.
Aberta, perdida e anulada não têm amostra real: os testes delas usam clone da ganha com o campo
trocado, no vocabulário que o JS público da casa usa (schema zod e de-para da tela).

Mutações provadas (aplicadas, suíte vermelha), 09/12/2026: 10 aplicadas, 10 detectadas.
  1. `retorno` da Ficha = `retorno` da casa (potencial)
  2. código = `id` UUID
  3. perdida sem exigir perna `lost`
  4. `won` vira ganha sem conferir o dinheiro
  5. sem a anulada pelo dinheiro
  6. resultado da perna lido do `pernas[].status` (que diz `open` na liquidada)
  7. chave do `legs` sem o índice
  8. turbo aceito
  9. criar aposta aceita
 10. data pelo `fixture_id` (`inicio` preenchido)

O QUE NÃO COBRE: o card, qual código ele mostra (`ref` assumido), reais × centavos (assumido
reais), e TODO caso sem amostra real (aberta, perdida, anulada, cashout, meia): só provam a
recusa ou a conta do dinheiro sobre clones.
"""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, "app")

import pytest  # noqa: E402

import ficha  # noqa: E402
from adaptadores import ADAPTADORES, Recusa, oq  # noqa: E402

_FIX = Path(__file__).resolve().parent.parent / "extensor" / "harness" / "fixtures"
CRUS = oq.bilhetes_da_resposta(json.loads((_FIX / "superbeteiros.apostas.json").read_text(encoding="utf-8")))
GANHA = CRUS[0]        # 400 × 4,83 = 1932 pago; colocada 08/12 11:30 UTC = 08:30 em Brasília
CHAVES = ["v2:2026120878ACD6FE#0", "v2:20261208E5AF51C5#1"]


def _montar(cru):
    f, motivos = ficha.montar_ficha("oq", cru, "SUPERBETEIROS")
    assert motivos == [], motivos
    return f, ficha.derivar(f)


def _clone(outcomes=None, perna=None, **campos):
    c = copy.deepcopy(GANHA)
    c.update(campos)
    for k, o in zip(CHAVES, outcomes or []):
        if o is None:
            c["legs"].pop(k, None)
        else:
            c["legs"][k]["outcome"] = o
    if perna:
        c["pernas"][0].update(perna)
    return c


def test_familia_registrada_e_fixture_monta():
    assert ADAPTADORES["oq"] is oq
    assert len(CRUS) == 1
    f, _ = _montar(GANHA)
    assert f["codigo"] == "OQ-RFGR-DE32" == oq.codigo(GANHA)
    assert (f["moeda"], f["tipo"], len(f["pernas"])) == (None, "multipla", 2)


def test_ganha_fecha_valor_vezes_odd():
    f, d = _montar(GANHA)
    assert (f["status"], f["stake"], f["odd"], f["retorno"]) == ("ganha", "400", "4.83", "1932")
    assert (d["resultado"], d["odd"], d["data"]) == ("W", "4,83", "08/12/2026")
    p0, p1 = f["pernas"]
    assert (p0["evento"], p0["mercado_casa"], p0["selecao_casa"], p0["odd"], p0["status_perna"]) == \
        ("Minnesota Wild x Edmonton Oilers", "Assistências do Jogador (inclui prorrogação)",
         "Evan Bouchard Menos de 0.5", "2.16", "ganha")
    assert (p1["evento"], p1["selecao_casa"], p1["odd"], p1["status_perna"]) == \
        ("LR Vicenza Virtus x Mantova", "Mantova", "2.24", "ganha")
    assert p0["inicio"] is None and p1["inicio"] is None      # a casa não publica o evento


def test_aberta():
    c = _clone(outcomes=[None, None], status="open", resultado=None, pago=None)
    f, d = _montar(c)
    assert (f["status"], f["retorno"], f["odd"], d["resultado"]) == ("aberta", None, "4.83", "")
    assert [p["status_perna"] for p in f["pernas"]] == ["aberta", "aberta"]
    # Perna já decidida numa aberta leva o resultado dela.
    f, _ = _montar(_clone(outcomes=["won", None], status="open", resultado=None, pago=None))
    assert [p["status_perna"] for p in f["pernas"]] == ["ganha", "aberta"]


def test_perdida():
    for pago in (0, None):
        f, d = _montar(_clone(outcomes=["won", "lost"], resultado="lost", pago=pago))
        assert (f["status"], f["retorno"], d["resultado"]) == ("perdida", "0", "L")


def test_perdida_exige_perna_perdida():
    with pytest.raises(Recusa):
        oq.adaptar(_clone(resultado="lost", pago=0), "SUPERBETEIROS")      # pernas todas ganhas


def test_anulada_pelo_dinheiro():
    f, d = _montar(_clone(outcomes=["void", "void"], resultado="void", pago=400))
    assert (f["status"], d["resultado"]) == ("anulada", "V")


@pytest.mark.parametrize("campos", [
    {"pago": 1900},                      # won que não fecha (cashout, meia)
    {"pago": 1931.5},                    # 50 centavos abaixo: fora do corte
    {"pago": None},                      # won sem pago
    {"pago": 0},                         # won com pago zero
    {"resultado": "lost", "pago": 1932}, # perdida com dinheiro
])
def test_dinheiro_que_nao_fecha_recusa(campos):
    with pytest.raises(Recusa):
        oq.adaptar(_clone(**campos), "SUPERBETEIROS")


@pytest.mark.parametrize("campos,outcomes,perna,motivo", [
    ({"origem": "v1"}, None, None, "origem"),
    ({"turbo": {"codigo": "X"}}, None, None, "turbo"),
    ({"vale": {"id": 1}}, None, None, "vale"),
    (None, None, {"pa": True}, "antecipado"),
    (None, None, {"tipo": "criar"}, "criar aposta"),
    (None, None, {"sub": [{"sel": "a"}]}, "criar aposta"),
    (None, ["half_won", "won"], None, "outcome"),
    ({"ref": None}, None, None, "sem ref"),
    ({"valor": 0}, None, None, "sem valor"),
    ({"pernas": []}, None, None, "sem pernas"),
])
def test_sem_amostra_recusa(campos, outcomes, perna, motivo):
    with pytest.raises(Recusa, match=motivo):
        oq.adaptar(_clone(outcomes=outcomes, perna=perna, **(campos or {})), "SUPERBETEIROS")


def test_perna_sem_outcome_na_liquidada_recusa():
    with pytest.raises(Recusa, match="outcome"):
        oq.adaptar(_clone(outcomes=[None, "won"], pago=400 * 4.83), "SUPERBETEIROS")
