"""Gate do adaptador `cds` (Chute da Sorte, plataforma própria `br-chutedasorte.com`), s473.

Os crus vêm das fixtures `extensor/harness/fixtures/chutedasorte.todos.json` e
`chutedasorte.todos-antes.json`: as duas páginas de `GET /api/my-slips?filtro=todos` da gravação
de ensino #2 (Gabriel, New Bookies, 04/12/2026), verbatim. 12 SIMPLES de futebol: 2 abertas, 5
ganhas, 5 perdidas.

PROCEDÊNCIA: ninguém daqui leu o CARD. O valor esperado sai do DINHEIRO do próprio JSON
(`payout` contra stake × `priceFinal`), com a conta escrita ao lado. A data é o `startsAt` do
grupo (UTC), e a da planilha sai pelo `ficha.derivar` em Brasília.

Mutações provadas (aplicadas, teste ao lado vermelho), 04/12/2026: 10 aplicadas, 10 detectadas.
  1. `retorno` = `payoutPotential`                        → test_ganha_fecha_stake_vezes_odd
  2. código = `id` numérico                               → test_familia_registrada_e_fixtures_montam
  3. `lost` vira perdida sem conferir payout zero         → test_dinheiro_que_nao_fecha_recusa
  4. `won` vira ganha sem conferir o dinheiro             → test_dinheiro_que_nao_fecha_recusa
  5. sem a anulada pelo dinheiro                          → test_anulada_pelo_dinheiro
  6. odd = `pricePre`                                     → test_odd_e_a_final
  7. simples de 2 grupos aceita                           → test_multipla_de_dois_grupos_recusa
  8. turbo aceito                                         → test_sem_amostra_recusa
  9. cashout aceito                                       → test_sem_amostra_recusa
 10. evento sem o `away`                                  → test_ganha_fecha_stake_vezes_odd

A MÚLTIPLA (s465) tem gate próprio, com os 9 crus reais da Superscore: test_adaptador_cds_multipla.py.

O QUE NÃO COBRE: o card, qual código ele mostra, o `liquidada_em` contra a tela, e TODO caso sem
amostra real (anulada, cashout, turbo, freebet, boost): os testes desses usam clone
dos reais com o campo trocado e só provam a recusa ou a conta do dinheiro.
"""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, "app")

import pytest  # noqa: E402

import ficha  # noqa: E402
from adaptadores import ADAPTADORES, Recusa, cds  # noqa: E402

_FIX = Path(__file__).resolve().parent.parent / "extensor" / "harness" / "fixtures"
CRUS = {}
for _nome in ("chutedasorte.todos.json", "chutedasorte.todos-antes.json"):
    for _c in cds.bilhetes_da_resposta(json.loads((_FIX / _nome).read_text(encoding="utf-8"))):
        CRUS[_c["code"]] = _c

GANHA = "V5A8NSCQ"     # 310 × 2,81 = 871,10 pago; jogo 03/12 21:00 UTC = 18:00 em Brasília
PERDIDA = "34N3WSSG"   # 240 @ 2,98, payout 0
ABERTA = "UPKRKXQQ"    # 800 @ 1,81, payout null, potencial 1.448


def _montar(cru):
    f, motivos = ficha.montar_ficha("cds", cru, "CHUTEDASORTE")
    assert motivos == [], motivos
    return f, ficha.derivar(f)


def _clone(cod=GANHA, grupo=None, perna=None, **campos):
    c = copy.deepcopy(CRUS[cod])
    c.update(campos)
    c["groups"][0].update(grupo or {})
    c["groups"][0]["legs"][0].update(perna or {})
    return c


def test_familia_registrada_e_fixtures_montam():
    assert ADAPTADORES["cds"] is cds
    assert len(CRUS) == 12
    contagem = {}
    for cod, cru in CRUS.items():
        f, _ = _montar(cru)
        assert f["codigo"] == cod and cds.codigo(cru) == cod
        assert f["moeda"] is None and f["tipo"] == "simples"
        contagem[f["status"]] = contagem.get(f["status"], 0) + 1
    assert contagem == {"aberta": 2, "ganha": 5, "perdida": 5}


def test_ganha_fecha_stake_vezes_odd():
    f, d = _montar(CRUS[GANHA])
    assert (f["status"], f["stake"], f["odd"], f["retorno"]) == ("ganha", "310", "2.81", "871.1")
    assert (d["resultado"], d["odd"], d["data"]) == ("W", "2,81", "03/12/2026")
    p = f["pernas"][0]
    assert (p["evento"], p["mercado_casa"], p["selecao_casa"], p["odd"], p["status_perna"], p["esporte_casa"]) == \
        ("Coquimbo x Universidad de Chile", "Resultado Final", "Universidad de Chile", "2.81", "ganha", "soccer")
    assert p["inicio"] == "2026-12-03T21:00:00.000Z"


def test_perdida_e_aberta():
    f, d = _montar(CRUS[PERDIDA])
    assert (f["status"], f["retorno"], d["resultado"], d["odd"]) == ("perdida", "0", "L", "2,98")
    f, d = _montar(CRUS[ABERTA])
    assert (f["status"], f["retorno"], f["odd"], d["resultado"]) == ("aberta", None, "1.81", "")
    assert f["pernas"][0]["status_perna"] == "aberta"


def test_odd_e_a_final():
    c = _clone(pricePre=2.5)          # se a casa mudasse a odd depois, vale a final (a do payout)
    f, _ = _montar(c)
    assert f["odd"] == "2.81"


def test_anulada_pelo_dinheiro():
    f, d = _montar(_clone(payout=310, result="won"))
    assert (f["status"], d["resultado"]) == ("anulada", "V")


@pytest.mark.parametrize("campos", [
    {"result": "lost", "payout": 715.2},     # lost com dinheiro (o potencial)
    {"payout": 900},                         # won que não fecha
    {"payout": 0},                           # won com payout zero
    {"payout": 871.0},                       # 10 centavos abaixo: fora do corte
    {"payout": None},                        # liquidada sem payout
])
def test_dinheiro_que_nao_fecha_recusa(campos):
    with pytest.raises(Recusa):
        cds.adaptar(_clone(**campos), "CHUTEDASORTE")


@pytest.mark.parametrize("campos,grupo,perna,motivo", [
    ({"kind": "sistema"}, None, None, "kind"),
    ({"status": "cancelled"}, None, None, "status"),
    ({"result": "void"}, None, None, "sem amostra"),
    ({"result": "cashout"}, None, None, "sem amostra"),
    ({"turbo": {"pct": 10}}, None, None, "turbo"),
    ({"freeBet": {"id": 1}}, None, None, "freeBet"),
    ({"bonusStake": 50}, None, None, "bonusStake"),
    ({"cashoutValue": 200}, None, None, "cashoutValue"),
    ({"closedReason": "cashout"}, None, None, "closedReason"),
    (None, {"boost": {"pct": 5}}, None, "boost"),
    (None, None, {"earlyPayout": {"at": 2}}, "antecipado"),
    (None, None, {"result": "half_won"}, "não mapeado"),
    ({"code": ""}, None, None, "sem code"),
    ({"stake": 0}, None, None, "sem stake"),
])
def test_sem_amostra_recusa(campos, grupo, perna, motivo):
    with pytest.raises(Recusa, match=motivo):
        cds.adaptar(_clone(grupo=grupo, perna=perna, **(campos or {})), "CHUTEDASORTE")


def test_multipla_de_dois_grupos_recusa():
    c = _clone()
    c["groups"].append(copy.deepcopy(c["groups"][0]))
    with pytest.raises(Recusa, match="grupo"):
        cds.adaptar(c, "CHUTEDASORTE")


def test_recusa_grava_o_code_nunca_o_id():
    f, motivos = ficha.montar_ficha("cds", _clone(kind="sistema"), "CHUTEDASORTE")
    assert motivos and f == {"codigo": GANHA, "cru_recusado": True}
