"""Gate do adaptador `ot` (Oddsturbo, plataforma própria `oddsturbo.com`), s473.

Os crus vêm das fixtures `extensor/harness/fixtures/oddsturbo.aberto.json` e
`oddsturbo.resolvidas.json`: as duas respostas inteiras de `GET …/apostas?aba=…` no recon de
02/12/2026 (Copy response de um usuário com conta; conferidas byte a byte com o arquivo que ele
mandou, sem campo de usuário nenhum). 5 múltiplas de R$ 150: 1 aberta, 1 ganha, 3 perdidas.

PROCEDÊNCIA: ninguém daqui leu o CARD. O valor esperado sai do DINHEIRO do próprio JSON
(`actual_payout` contra stake × odd), com a conta escrita ao lado. A data é o início da perna
(UTC), e a da planilha sai pelo `ficha.derivar` em Brasília.

Mutações provadas (aplicadas, teste ao lado vermelho), 02/12/2026: 12 aplicadas, 12 detectadas.
  1. `retorno` = `potential_payout`                         → test_ganha_fecha_pelo_produto_cheio
  2. código = `id` (UUID)                                   → test_familia_registrada_e_fixtures_montam
  3. `lost` vira perdida sem conferir retorno zero          → test_dinheiro_que_nao_fecha_recusa
  4. `won` vira ganha sem conferir o dinheiro               → test_dinheiro_que_nao_fecha_recusa
  5. só a `total_odds` (sem o produto das pernas)           → test_familia_registrada_e_fixtures_montam
  6. a perna devolvida entra no produto                     → test_ganha_com_perna_devolvida
  7. perna meia aceita na múltipla ganha                    → test_sem_amostra_recusa
  8. simples aceita                                         → test_sem_amostra_recusa
  9. sistema aceito                                         → test_sem_amostra_recusa
 10. freebet aceito                                         → test_sem_amostra_recusa
 11. esporte = `sportId` mesmo com escudo                   → test_ganha_fecha_pelo_produto_cheio
 12. sem a anulada pelo dinheiro                            → test_anulada_pelo_dinheiro

O QUE NÃO COBRE: o card, o `liquidada_em` contra a tela, e TODO caso sem amostra real (simples,
ganha com perna devolvida ou meia, anulada, cashout, boost, freebet, sistema): os testes desses
usam clone dos reais com o campo trocado e só provam a recusa ou a conta do dinheiro.
"""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, "app")

import pytest  # noqa: E402

import ficha  # noqa: E402
from adaptadores import ADAPTADORES, Recusa, ot  # noqa: E402

_FIX = Path(__file__).resolve().parent.parent / "extensor" / "harness" / "fixtures"
CRUS = {}
for _nome in ("oddsturbo.aberto.json", "oddsturbo.resolvidas.json"):
    for _c in ot.bilhetes_da_resposta(json.loads((_FIX / _nome).read_text(encoding="utf-8"))):
        CRUS[_c["code"]] = _c

GANHA = "JLV7SD36"     # 2,35 × 1,95 × 2,22 = 10,17315 ("10.173"); 150 × 10,17315 = 1.525,97 pago
PERDIDA = "W7AMMB5Z"   # retorno 0,00; última perna 02/12 01:30 UTC = 01/12 22:30 em Brasília
DEVOLV = "CB5U6FB2"    # perdida com a perna de 2,2 `refunded`; total_odds 14,124 a inclui
ABERTA = "TF2R67GZ"    # pending, uma perna `half_won`, potencial 965,25 = 150 × 6,435


def _montar(cru):
    f, motivos = ficha.montar_ficha("ot", cru, "ODDSTURBO")
    assert motivos == [], motivos
    return f, ficha.derivar(f)


def _clone(cod=GANHA, pernas=None, **campos):
    c = copy.deepcopy(CRUS[cod])
    c.update(campos)
    for i, mudanca in (pernas or {}).items():
        c["pernas"][i].update(mudanca)
    return c


def test_familia_registrada_e_fixtures_montam():
    assert ADAPTADORES["ot"] is ot
    assert len(CRUS) == 5
    contagem = {}
    for cod, cru in CRUS.items():
        f, _ = _montar(cru)
        assert f["codigo"] == cod and ot.codigo(cru) == cod
        assert f["moeda"] is None and f["tipo"] == "multipla"
        contagem[f["status"]] = contagem.get(f["status"], 0) + 1
    assert contagem == {"aberta": 1, "ganha": 1, "perdida": 3}


def test_ganha_fecha_pelo_produto_cheio():
    """A casa mostra 10,173 e pagou pelo produto cheio, 10,17315 (150 × 10,173 = 1.525,95)."""
    f, d = _montar(CRUS[GANHA])
    assert (f["status"], f["stake"], f["odd"], f["retorno"]) == ("ganha", "150", "10.173", "1525.97")
    assert (d["resultado"], d["odd"], d["data"]) == ("W", "10,17315", "01/12/2026")
    assert f["colocada_em"] == "2026-12-01T17:08:01.778Z"
    p = f["pernas"][0]
    assert (p["evento"], p["mercado_casa"], p["selecao_casa"], p["odd"], p["status_perna"], p["esporte_casa"]) == \
        ("Antequera x Levante", "Handicap Asiático", "Antequera 0.0,+0.5", "2.35", "ganha", "football")
    assert p["inicio"] == "2026-12-01T18:00:00+00:00"


def test_perdidas_batem_com_o_dinheiro():
    f, d = _montar(CRUS[PERDIDA])
    assert (f["status"], f["retorno"], d["resultado"], d["odd"], d["data"]) == ("perdida", "0", "L", "9,792", "01/12/2026")
    f, d = _montar(CRUS[DEVOLV])
    assert (f["status"], f["odd"], d["resultado"], d["odd"]) == ("perdida", "14.124", "L", "14,124")
    assert [p["status_perna"] for p in f["pernas"]] == ["anulada", "perdida", "perdida"]
    assert f["pernas"][1]["esporte_casa"] == "basketball"


def test_aberta_sem_retorno():
    f, d = _montar(CRUS[ABERTA])
    assert (f["status"], f["retorno"], f["odd"], d["resultado"]) == ("aberta", None, "6.435", "")
    assert [p["status_perna"] for p in f["pernas"]] == ["ganha", "meio_ganha", "aberta"]


def test_ganha_com_perna_devolvida():
    """A devolvida paga 1: 150 × 2,4 × 2,675 = 963,00 (a `total_odds` 14,124 incluía o 2,2)."""
    c = _clone(DEVOLV, pernas={1: {"status": "won"}, 2: {"status": "won"}}, status="won", actual_payout="963.00")
    f, d = _montar(c)
    assert (f["status"], d["resultado"], d["odd"]) == ("ganha", "W", "6,42")


def test_anulada_pelo_dinheiro():
    c = _clone(DEVOLV, pernas={1: {"status": "refunded"}, 2: {"status": "refunded"}}, status="won", actual_payout="150.00")
    f, d = _montar(c)
    assert (f["status"], d["resultado"]) == ("anulada", "V")


@pytest.mark.parametrize("cod,campos,pernas", [
    (PERDIDA, {"actual_payout": "1468.80"}, None),       # lost com dinheiro (o potencial)
    (GANHA, {"actual_payout": "1400.00"}, None),         # won que não fecha
    (GANHA, {"actual_payout": "0.00"}, None),            # won com retorno zero
    (GANHA, {"actual_payout": "1525.90"}, None),         # 7 centavos abaixo: fora do corte
    (GANHA, {}, {2: {"status": "lost"}}),                # won com perna perdida
    (GANHA, {}, {2: {"status": "pending"}}),             # won com perna aberta
    (DEVOLV, {"status": "won", "actual_payout": "1000.00"}, {1: {"status": "won"}, 2: {"status": "won"}}),  # 963 seria a conta
])
def test_dinheiro_que_nao_fecha_recusa(cod, campos, pernas):
    with pytest.raises(Recusa, match="não fecha"):
        ot.adaptar(_clone(cod, pernas=pernas, **campos), "ODDSTURBO")


@pytest.mark.parametrize("campos,pernas,motivo", [
    ({"status": "cashout"}, None, "sem amostra"),
    ({"status": "void"}, None, "sem amostra"),
    ({"slip_type": "single"}, None, "slip_type"),
    ({"slip_type": "system"}, None, "slip_type"),
    ({"combos": [2, 3]}, None, "sistema"),
    ({"super_odd": True}, None, "super odd"),
    ({"odd_normal": "9.5"}, None, "super odd"),
    ({"boost_id": 7}, None, "super odd"),
    ({"freebet": True}, None, "freebet"),
    ({"stake_bonus": "10.00"}, None, "stake_bonus"),
    ({}, {0: {"pagamentoAntecipado": True}}, "antecipado"),
    ({}, {0: {"resolvidoPor": "cashout"}}, "antecipado"),
    ({}, {0: {"status": "zzz"}}, "perna"),
    ({}, {0: {"status": "half_won"}}, "meia"),
    ({}, {0: {"status": "half_lost"}}, "meia"),
    ({"code": ""}, None, "sem code"),
    ({"total_stake": "0.00"}, None, "total_stake"),
])
def test_sem_amostra_recusa(campos, pernas, motivo):
    with pytest.raises(Recusa, match=motivo):
        ot.adaptar(_clone(pernas=pernas, **campos), "ODDSTURBO")


def test_uma_perna_recusa():
    c = _clone()
    c["pernas"] = c["pernas"][:1]
    with pytest.raises(Recusa, match="perna"):
        ot.adaptar(c, "ODDSTURBO")


def test_recusa_grava_o_code_nunca_o_uuid():
    f, motivos = ficha.montar_ficha("ot", _clone(slip_type="single"), "ODDSTURBO")
    assert motivos and f == {"codigo": GANHA, "cru_recusado": True}
