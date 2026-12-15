"""Gate da MÚLTIPLA no adaptador `cds` (Superscore / Chute da Sorte), s465.

Os crus são os 9 da Superscore (Gabriel, 12/12/2026), verbatim do `captura_crua`, em
`tests/ficha_multipla_superscore.json`: 3 grupos de 1 perna cada, todas PERDIDAS, todas com
`turbo` {percent 5, bonus 0}. A consultoria (14/12/2026) aceitou os 9 como amostra.

PROCEDÊNCIA: ninguém daqui leu o card. O esperado sai do dinheiro do JSON (payout 0 = perdida)
e do resultado de cada grupo. A odd do bilhete é o `priceFinal` da casa, conferido contra o
produto dos grupos (8,83 ≈ 2,98 × 1,83 × 1,62 = 8,8345).

Mutações provadas (aplicadas, teste ao lado vermelho), 14/12/2026: 9 aplicadas, 9 detectadas.
  1. múltipla de 1 grupo aceita                → test_multipla_de_um_grupo_recusa
  2. turbo com bônus creditado aceito          → test_turbo_creditado_ou_ganha_com_turbo_recusa
  3. turbo aceito também na simples            → test_turbo_creditado_ou_ganha_com_turbo_recusa
  4. perdida sem perna perdida aceita          → test_perdida_sem_perna_perdida_recusa
  5. odd do bilhete fora do `priceFinal`       → test_as_9_montam_como_multipla_perdida
  6. odd da perna fora do `priceFinal` dela    → test_as_9_montam_como_multipla_perdida
  7. `kind` do grupo livre                     → test_grupo_sem_amostra_recusa
  8. `tipo` fixo em simples                    → test_as_9_montam_como_multipla_perdida
  9. grupo de 2 pernas aceito                  → test_grupo_de_duas_pernas_recusa

O QUE NÃO COBRE: múltipla GANHA, ANULADA e ABERTA reais (não há amostra; os testes delas usam
clone das perdidas com o dinheiro trocado e só provam a conta e a recusa); o turbo com bônus
creditado (recusa por desenho); grupo de mais de uma perna; o card.
"""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, "app")

import pytest  # noqa: E402

import ficha  # noqa: E402
from adaptadores import Recusa, cds  # noqa: E402

_ARQ = Path(__file__).resolve().parent / "ficha_multipla_superscore.json"
CRUS = {c["code"]: c for c in json.loads(_ARQ.read_text(encoding="utf-8"))["crus"]}

UMA = "2VGXGSS8"     # 300 @ 8,83 (2,98 × 1,83 × 1,62), Santa Clara perdeu, os outros dois ganharam


def _montar(cru):
    f, motivos = ficha.montar_ficha("cds", cru, "SUPERSCORE")
    assert motivos == [], motivos
    return f, ficha.derivar(f)


def _clone(cod=UMA, **campos):
    c = copy.deepcopy(CRUS[cod])
    c.update(campos)
    return c


def _ganha(c):
    """Clone ganho: todos os grupos `won` e payout = stake × odd, sem turbo."""
    for g in c["groups"]:
        g["result"] = "won"
        g["legs"][0]["result"] = "won"
    c.update(result="won", payout=round(c["stake"] * c["priceFinal"], 2), turbo=None)
    return c


def test_as_9_montam_como_multipla_perdida():
    assert len(CRUS) == 9
    for cod, cru in CRUS.items():
        f, d = _montar(cru)
        assert (f["codigo"], f["tipo"], f["status"], f["retorno"]) == (cod, "multipla", "perdida", "0")
        assert len(f["pernas"]) == 3
        assert f["odd"] == str(cru["priceFinal"]) and d["resultado"] == "L"
        assert [p["odd"] for p in f["pernas"]] == [str(g["priceFinal"]) for g in cru["groups"]]


def test_uma_perna_por_grupo_com_o_resultado_dele():
    f, d = _montar(CRUS[UMA])
    assert [(p["evento"], p["mercado_casa"], p["selecao_casa"], p["status_perna"], p["esporte_casa"])
            for p in f["pernas"]] == [
        ("Estoril Praia x Santa Clara", "Resultado Final", "Santa Clara", "perdida", "soccer"),
        ("Villarreal x Rayo Vallecano", "Resultado Final", "Villarreal", "ganha", "soccer"),
        ("Paris Saint-Germain x Paris", "Resultado Final", "Paris Saint-Germain", "ganha", "soccer"),
    ]
    assert f["pernas"][0]["inicio"] == "2026-12-12T15:30:00.000Z"
    assert (d["odd"], d["data"]) == ("8,83", "12/12/2026")


def test_ganha_pelo_dinheiro_e_anulada():
    f, d = _montar(_ganha(_clone()))
    assert (f["status"], d["resultado"], d["odd"]) == ("ganha", "W", "8,83")
    f, d = _montar(_clone(result="won", payout=300))
    assert (f["status"], d["resultado"]) == ("anulada", "V")


def test_aberta():
    c = _clone(result="open", payout=None, settledAt=None)
    for g in c["groups"]:
        g["result"] = None
        g["legs"][0]["result"] = None
    f, d = _montar(c)
    assert (f["status"], f["retorno"], d["resultado"]) == ("aberta", None, "")
    assert {p["status_perna"] for p in f["pernas"]} == {"aberta"}


def test_turbo_creditado_ou_ganha_com_turbo_recusa():
    c = _ganha(_clone())
    c["turbo"] = {"from": None, "bonus": 0, "percent": 5}
    c["payout"] = c["payoutPotential"]          # 2.766,45: stake + lucro × 1,05, não fecha stake × odd
    with pytest.raises(Recusa, match="não fecha"):
        cds.adaptar(c, "SUPERSCORE")
    with pytest.raises(Recusa, match="turbo"):
        cds.adaptar(_clone(turbo={"from": None, "bonus": 117.45, "percent": 5}), "SUPERSCORE")


def test_turbo_na_simples_continua_recusando():
    c = _clone()
    c.update(kind="simples", groups=c["groups"][:1])
    with pytest.raises(Recusa, match="turbo"):
        cds.adaptar(c, "SUPERSCORE")


def test_multipla_de_um_grupo_recusa():
    c = _clone()
    c["groups"] = c["groups"][:1]
    with pytest.raises(Recusa, match="um grupo por jogo"):
        cds.adaptar(c, "SUPERSCORE")


@pytest.mark.parametrize("grupo,perna,motivo", [
    ({"kind": "betbuilder"}, None, "kind"),
    ({"boost": {"pct": 5}}, None, "boost"),
    (None, {"earlyPayout": {"at": 2}}, "antecipado"),
    (None, {"result": "void"}, "não mapeado"),
])
def test_grupo_sem_amostra_recusa(grupo, perna, motivo):
    c = _clone()
    c["groups"][1].update(grupo or {})
    c["groups"][1]["legs"][0].update(perna or {})
    with pytest.raises(Recusa, match=motivo):
        cds.adaptar(c, "SUPERSCORE")


def test_grupo_de_duas_pernas_recusa():
    c = _clone()
    c["groups"][1]["legs"].append(copy.deepcopy(c["groups"][1]["legs"][0]))
    with pytest.raises(Recusa, match="perna"):
        cds.adaptar(c, "SUPERSCORE")


def test_perdida_sem_perna_perdida_recusa():
    c = _clone()
    for g in c["groups"]:
        g["result"] = "won"
        g["legs"][0]["result"] = "won"
    with pytest.raises(Recusa, match="sem perna perdida"):
        cds.adaptar(c, "SUPERSCORE")


def test_perna_liquidada_sem_result_recusa():
    c = _clone()
    c["groups"][2]["result"] = None
    c["groups"][2]["legs"][0]["result"] = None
    with pytest.raises(Recusa, match="sem result"):
        cds.adaptar(c, "SUPERSCORE")
