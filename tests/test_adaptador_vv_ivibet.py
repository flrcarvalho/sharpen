"""Gate do adaptador `vv` na Ivibet (espelho da Vave, plataforma própria `softlabs`), s487.

Os crus são `extensor/harness/fixtures/ivibet.cru.json`, montados pelo `vv_inject.js` REAL no
harness (o caso `ivibet.mjs` cobra que continuem iguais) sobre a resposta da casa gravada no ensino
#15 (Jonathan, 30/12/2026): 5 abertas, 2 ganhas e 1 CASHOUT, o primeiro da família. Times fictícios.

Mutações provadas (aplicadas, teste ao lado vermelho):
  1. sem o ramo do cashout                          → test_cashout_real_e_w_por_retorno_sobre_stake
  2. o ramo não olha as pernas                       → test_cashout_fora_do_formato_recusa[perna]
  3. o ramo não compara `winFull`                    → test_cashout_fora_do_formato_recusa[winFull]
  4. o ramo não compara `win`                        → test_cashout_fora_do_formato_recusa[win]
  5. `betCashoutAmount` aceito em qualquer status    → test_dinheiro_de_cashout_em_aberta_recusa

O QUE NÃO COBRE: perdida, devolvida, freebet, bônus, sistema e Bet Builder desta casa (sem amostra;
a régua da família está em `test_adaptador_vv.py` e `test_adaptador_vv_20bet.py`), nem o card.
"""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, "app")

import pytest  # noqa: E402

import ficha  # noqa: E402
from adaptadores import Recusa, vv  # noqa: E402

_FIX = Path(__file__).resolve().parent.parent / "extensor" / "harness" / "fixtures"
CRUS = {vv.codigo(c): c for c in vv.bilhetes_da_resposta(
    json.loads((_FIX / "ivibet.cru.json").read_text(encoding="utf-8")))}
CASHOUT = "18312049"


def _montar(cru):
    f, motivos = ficha.montar_ficha("vv", cru, "IVIBET")
    assert motivos == [], motivos
    return f, ficha.derivar(f)


def test_toda_a_fixture_monta():
    assert len(CRUS) == 8
    res = {}
    for cod, cru in CRUS.items():
        f, d = _montar(cru)
        assert (f["codigo"], f["moeda"], f["stake"]) == (cod, "BRL", "150")
        res[d["resultado"]] = res.get(d["resultado"], 0) + 1
    assert res == {"": 5, "W": 3}


def test_ganha_real():
    f, d = _montar(CRUS["18304428"])
    assert (f["status"], f["retorno"], d["resultado"], d["odd"]) == ("ganha", "330", "W", "2,2")
    assert f["pernas"][0]["esporte_casa"] == "Basquetebol"
    assert f["pernas"][0]["selecao_casa"].endswith("(-20.5)")


def test_cashout_real_e_w_por_retorno_sobre_stake():
    """150 @ 4,34 no card, sacado 112,55: W com odd 112,55 ÷ 150, P/L −37,45 (o
    `realProfitCashout` da casa diz 37,45)."""
    f, d = _montar(CRUS[CASHOUT])
    assert (f["status"], f["tipo"], f["retorno"]) == ("cashout", "multipla", "112.55")
    assert {p["status_perna"] for p in f["pernas"]} == {"cashout"}
    assert d["resultado"] == "W"
    odd = float(d["odd"].replace(",", "."))
    assert abs(150 * (odd - 1) + 37.45) < 0.005


def test_cashout_igual_a_stake_e_v():
    c = copy.deepcopy(CRUS[CASHOUT])
    c["bet"].update(win=150, winFull=150, betCashoutAmount=150)
    assert _montar(c)[1]["resultado"] == "V"


@pytest.mark.parametrize("qual", ["perna", "winFull", "win", "sem valor"])
def test_cashout_fora_do_formato_recusa(qual):
    c = copy.deepcopy(CRUS[CASHOUT])
    if qual == "perna":
        c["bet"]["details"][0]["status"] = 0
    elif qual == "sem valor":
        c["bet"]["betCashoutAmount"] = None
    else:
        c["bet"][qual] = 200
    with pytest.raises(Recusa, match="sem amostra"):
        vv.adaptar(c, "IVIBET")


def test_dinheiro_de_cashout_em_aberta_recusa():
    c = copy.deepcopy(CRUS["18317419"])
    c["bet"]["betCashoutAmount"] = 50
    with pytest.raises(Recusa, match="betCashoutAmount"):
        vv.adaptar(c, "IVIBET")
