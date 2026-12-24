"""Gate do TURBO pago e da PERNA MEIO GANHA no adaptador `cds` (s483, relato do Gabriel, 24/12/2026).

O caso: `GX6RHZ29`, dupla de R$ 475 @ 5,26 com a 2ª perna `half_won` e turbo de 5%. A Ficha
recusava, o texto ia à IA sem o valor pago e a base ficou com W @ 5,26 (+R$ 661,91 de lucro que
não existiu). Crus verbatim do `captura_crua` em `tests/ficha_turbo_chutedasorte.json`.

PROCEDÊNCIA: o `GX6RHZ29` foi conferido no CARD (print do Gabriel: 475 @ 5,26, turbo + R$ 64,84,
prêmio R$ 1.836,59). Os outros três saem do dinheiro do JSON.

Mutações provadas (24/12/2026): 11 aplicadas, 11 detectadas (meia valendo cheia, sem arredondar,
arredondando para baixo, bônus sem prova, bônus ignorado, simples meia como W, aberta com turbo
recusada, perdida com bônus aceita, `half_lost` valendo 1, perna perdida e perna anulada aceitas).

O QUE NÃO COBRE: ganha com turbo e SEM perna meia, e perna `half_lost`, não têm amostra real (os
testes usam clone e só provam a conta); perna anulada na múltipla continua recusando.
"""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, "app")

import pytest  # noqa: E402

import ficha  # noqa: E402
from adaptadores import Recusa, cds  # noqa: E402

_ARQ = Path(__file__).resolve().parent / "ficha_turbo_chutedasorte.json"
CRUS = {c["code"]: c for c in json.loads(_ARQ.read_text(encoding="utf-8"))["crus"]}
DUPLA, ABERTA, PERDIDA, SIMPLES = "GX6RHZ29", "SDD5PZ49", "RAKAR46A", "J7BP8ZE6"


def _montar(cru):
    f, motivos = ficha.montar_ficha("cds", cru, "CHUTEDASORTE")
    assert motivos == [], motivos
    return f, ficha.derivar(f)


def _dupla(perna2=None, **campos):
    c = copy.deepcopy(CRUS[DUPLA])
    c.update(campos)
    if perna2:
        c["groups"][1]["result"] = c["groups"][1]["legs"][0]["result"] = perna2
    return c


def test_dupla_meio_ganha_com_turbo_paga_o_que_a_casa_pagou():
    f, d = _montar(CRUS[DUPLA])
    assert (f["status"], f["odd"], f["retorno"]) == ("ganha", "5.26", "1836.59")
    assert [p["status_perna"] for p in f["pernas"]] == ["ganha", "meio_ganha"]
    assert (d["resultado"], d["odd"], d["data"]) == ("W", "3,8665052632", "23/12/2026")
    assert round(475 * float(d["odd"].replace(",", ".")), 2) == 1836.59


def test_aberta_com_bonus_previsto_entra_aberta():
    f, d = _montar(CRUS[ABERTA])
    assert CRUS[ABERTA]["turbo"]["bonus"] == 134.33
    assert (f["status"], f["retorno"], d["resultado"], d["odd"]) == ("aberta", None, "", "3,7")


def test_perdida_com_perna_meio_ganha():
    f, d = _montar(CRUS[PERDIDA])
    assert (d["resultado"], d["odd"]) == ("L", "5,66")
    assert [p["status_perna"] for p in f["pernas"]] == ["perdida", "meio_ganha"]


def test_simples_meio_ganha_e_hw_com_a_odd_da_casa():
    f, d = _montar(CRUS[SIMPLES])          # 225 × 1,58 (1,575 para cima) = 355,50
    assert (f["status"], d["resultado"], d["odd"]) == ("meio_ganha", "HW", "2,15")


def test_ganha_cheia_com_turbo():
    # 475 × 5,26 + 5% de 2.023,50 (101,18) = 2.599,68, o próprio `payoutPotential` da casa
    c = _dupla("won", payout=2599.68, turbo={"from": None, "bonus": 101.18, "percent": 5})
    _, d = _montar(c)
    assert (d["resultado"], d["odd"]) == ("W", "5,4730105263")


def test_perna_meio_perdida_so_pela_conta():
    # 2,20 × 0,5 = 1,10 → 522,50, sem turbo
    _, d = _montar(_dupla("half_lost", payout=522.5, turbo=None))
    assert (d["resultado"], d["odd"]) == ("W", "1,1")


@pytest.mark.parametrize("cru,motivo", [
    (_dupla(payout=1836.70), "não fecha"),                                        # 11 centavos
    (_dupla(payout=2599.68), "não fecha"),                                        # o potencial
    (_dupla(turbo=None), "não fecha"),                                            # sem o bônus
    (_dupla(payout=1871.75, turbo={"from": None, "bonus": 100, "percent": 5}), "percentual"),
    (_dupla(turbo={"from": None, "bonus": 64.84, "percent": None}), "percentual"),
    (_dupla("lost"), "não fecha"),                                                # won com perna perdida
    (_dupla("void", payout=1045, turbo=None), "não fecha"),                       # anulada: sem amostra
    (_dupla(result="lost", payout=0), "turbo"),                                   # bônus na perdida
    (_dupla(result="open", payout=1836.59), "aberta com payout"),
])
def test_o_que_a_conta_nao_prova_recusa(cru, motivo):
    with pytest.raises(Recusa, match=motivo):
        cds.adaptar(cru, "CHUTEDASORTE")


def test_ganha_com_perna_perdida_recusa_mesmo_fechando():
    c = _dupla("lost", payout=2498.5, turbo=None)          # 475 × 5,26 no centavo
    with pytest.raises(Recusa, match="não fecha"):
        cds.adaptar(c, "CHUTEDASORTE")
