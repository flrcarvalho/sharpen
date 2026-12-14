"""Gate do adaptador `ds` (plataforma própria; DeuSorte, `deusorte.bet`), s475.

O cru vem da fixture `extensor/harness/fixtures/deusorte.my-bets.json`: a resposta de
`GET /api/sportsbook/my-bets?status=pending&cashout=1` da gravação de ensino #6 (Gabriel, New
Bookies, 10/12/2026), verbatim. 9 apostas, TODAS em aberto: 7 simples e 2 múltiplas de tênis.

PROCEDÊNCIA: ninguém daqui leu o CARD. O valor esperado sai do DINHEIRO do próprio JSON
(`potential_return` = `stake` × `total_odds` nas 9) e do JS público da casa (`/_nuxt/BK3BCEVF.js`:
o de-para de status, a tabela de mercados, os ramos genéricos de seleção). Ganha, perdida e
anulada não têm amostra real: os testes delas usam clone da aberta com o campo trocado.

Mutações provadas (aplicadas, suíte vermelha), 10/12/2026: 10 aplicadas, 10 detectadas.
  1. código = `id` numérico
  2. `retorno` da Ficha = `potential_return`
  3. perdida sem exigir perna `lost`
  4. `won` vira ganha sem conferir o dinheiro
  5. sem a anulada pelo dinheiro
  6. cashout aceito
  7. `builder` aceito
  8. perna meia (`parcial`) aceita
  9. sem a checagem de mercado fora da tabela
 10. seleção não genérica vira o código cru
Mutação INÓCUA (registrada, não é buraco): ler o nome com `_MERCADOS.get(m, m)` em vez de
`_MERCADOS[m]` não muda nada, porque a checagem do item 9 já recusou antes.

Rótulo de gol por esporte (s465, 14/12/2026): 5 mutações aplicadas, 5 detectadas: sem os esportes
de gol, sem a regra do tênis, sem a recusa, sem o hóquei, tênis de volta a "Total de Gols".
INÓCUA: tirar a chamada `_mercado(p)` do laço de checagem, porque a montagem das pernas chama de
novo e recusa igual; a do laço só faz o motivo do gol sair antes do motivo de status.

O QUE NÃO COBRE: o card, reais × centavos (assumido reais), e TODO caso sem amostra real
(ganha, perdida, anulada, cashout, meia): só provam a recusa ou a conta do dinheiro sobre clones.
"""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, "app")

import pytest  # noqa: E402

import ficha  # noqa: E402
from adaptadores import ADAPTADORES, Recusa, ds  # noqa: E402

_FIX = Path(__file__).resolve().parent.parent / "extensor" / "harness" / "fixtures"
CRUS = ds.bilhetes_da_resposta(json.loads((_FIX / "deusorte.my-bets.json").read_text(encoding="utf-8")))
UMA = next(c for c in CRUS if c["id"] == 768)      # 400 @ 2,5, tn_ssa "no", início 10/12 15:00 -03
DUPLA = next(c for c in CRUS if c["id"] == 728)    # set_total "2" + tn_ssh "no"


def _montar(cru):
    f, motivos = ficha.montar_ficha("ds", cru, "DEUSORTE")
    assert motivos == [], motivos
    return f, ficha.derivar(f)


def _clone(base=UMA, perna=None, **campos):
    c = copy.deepcopy(base)
    c.update(campos)
    if perna:
        c["selections"][0].update(perna)
    return c


def test_familia_registrada_e_fixture_tem_9():
    assert ADAPTADORES["ds"] is ds
    assert len(CRUS) == 9
    assert ds.codigo(UMA) == "sb_4gjayra47j3wgp80mr8c"


def test_aberta_da_fixture():
    f, d = _montar(UMA)
    assert (f["codigo"], f["status"], f["stake"], f["odd"], f["retorno"], f["tipo"]) == \
        ("sb_4gjayra47j3wgp80mr8c", "aberta", "400", "2.5", None, "simples")
    assert (d["resultado"], d["odd"], d["data"]) == ("", "2,5", "10/12/2026")
    p = f["pernas"][0]
    assert (p["evento"], p["mercado_casa"], p["selecao_casa"], p["odd"], p["inicio"], p["status_perna"],
            p["esporte_casa"]) == \
        ("Carel Aubriel Ngounoue x Noah Zamora", "Fora Vence Sem Perder Set", "Não", "2.5",
         "2026-12-10T15:00:00-03:00", "aberta", "tennis")


def test_ganha_fecha_stake_vezes_odd():
    f, d = _montar(_clone(status="won", payout=1000, perna={"result": "won"}))
    assert (f["status"], f["retorno"], d["resultado"], d["odd"]) == ("ganha", "1000", "W", "2,5")


def test_perdida():
    for payout in (0, None):
        f, d = _montar(_clone(status="lost", payout=payout, perna={"result": "lost"}))
        assert (f["status"], f["retorno"], d["resultado"]) == ("perdida", "0", "L")


def test_perdida_exige_perna_perdida():
    with pytest.raises(Recusa):
        ds.adaptar(_clone(status="lost", payout=0, perna={"result": "won"}), "DEUSORTE")


@pytest.mark.parametrize("rotulo", ["void", "refunded"])
def test_anulada_pelo_dinheiro(rotulo):
    f, d = _montar(_clone(status=rotulo, payout=400, perna={"result": "void"}))
    assert (f["status"], d["resultado"]) == ("anulada", "V")


@pytest.mark.parametrize("campos", [
    {"status": "won", "payout": 990},     # não fecha (boost, meia)
    {"status": "won", "payout": 999.5},   # 50 centavos abaixo: fora do corte
    {"status": "won", "payout": None},
    {"status": "lost", "payout": 120},    # o "Retorno parcial" da tela
    {"status": "pending", "payout": 10},  # aberta com dinheiro
])
def test_dinheiro_que_nao_fecha_recusa(campos):
    with pytest.raises(Recusa):
        ds.adaptar(_clone(perna={"result": "won" if campos["status"] == "won" else "lost"}, **campos), "DEUSORTE")


@pytest.mark.parametrize("campos,perna,motivo", [
    ({"status": "cashout", "payout": 400}, None, "cashout"),
    ({"mode": "builder"}, None, "mode"),
    (None, {"parcial": "half_won"}, "meia"),
    (None, {"pa": 2}, "antecipado"),
    (None, {"super": {"texto": "x"}}, "super"),
    (None, {"market": "nao_existe"}, "fora da tabela"),
    (None, {"selection": "home_2-0"}, "sem tradução"),
    ({"reference": None}, None, "sem reference"),
    ({"stake": 0}, None, "sem stake"),
    ({"selections": []}, None, "sem seleções"),
    ({"status": "won", "payout": 1000}, {"result": "pending"}, "result"),
])
def test_sem_amostra_recusa(campos, perna, motivo):
    with pytest.raises(Recusa, match=motivo):
        ds.adaptar(_clone(perna=perna, **(campos or {})), "DEUSORTE")


def test_selecao_generica():
    casos = [({"selection": "home"}, "Carel Aubriel Ngounoue"), ({"selection": "away"}, "Noah Zamora"),
             ({"selection": "draw"}, "Empate"), ({"selection": "over", "line": 2.5}, "Mais de 2.5"),
             ({"selection": "under", "line": "21.5"}, "Menos de 21.5"), ({"selection": "yes"}, "Sim")]
    for perna, esperado in casos:
        f, _ = _montar(_clone(perna=perna))
        assert f["pernas"][0]["selecao_casa"] == esperado, perna
    with pytest.raises(Recusa):                      # mais de, sem linha
        ds.adaptar(_clone(perna={"selection": "over", "line": None}), "DEUSORTE")


def test_multipla_nao_generica_recusa_e_a_tabela_e_da_casa():
    # A dupla real tem `set_total` "2": a seleção não é genérica, e a Ficha recusa (vai à IA).
    with pytest.raises(Recusa, match="set_total"):
        ds.adaptar(DUPLA, "DEUSORTE")
    t = json.loads((Path("app") / "adaptadores" / "ds_mercados.json").read_text(encoding="utf-8"))
    assert t["fonte"].startswith("https://deusorte.bet/") and t["copiado_em"] == "2026-12-10"
    assert len(t["mercados"]) >= 200                  # a tabela não encolheu em silêncio
    assert t["mercados"]["set_total"] == "Total de Sets"


@pytest.mark.parametrize("esporte", ["football", "ice-hockey"])
def test_rotulo_de_gol_fica_no_esporte_de_gol(esporte):
    f, _ = _montar(_clone(perna={"sport": esporte, "market": "totals", "selection": "under", "line": "5.5"}))
    assert f["pernas"][0]["mercado_casa"] == "Total de Gols"


def test_totals_do_tenis_e_games_nunca_gols():
    # s465: sb_w2rb… (13/12) foi gravado Tênis / Gols. O `totals` da casa é o mesmo código em
    # todo esporte, e a tabela diz "Total de Gols".
    f, _ = _montar(_clone(perna={"sport": "tennis", "market": "totals", "selection": "under", "line": "23.5"}))
    assert f["pernas"][0]["mercado_casa"] == "Total de Games"
    assert f["pernas"][0]["selecao_casa"] == "Menos de 23.5"


@pytest.mark.parametrize("perna", [
    {"sport": "basketball", "market": "totals", "selection": "under", "line": "167.0"},   # medido 13/12
    {"sport": "tennis", "market": "team_totals_home", "selection": "over", "line": "10.5"},  # só o totals tem regra
    {"sport": "volleyball", "market": "totals", "selection": "over", "line": "180.5"},
])
def test_rotulo_de_gol_em_esporte_sem_regra_recusa(perna):
    with pytest.raises(Recusa, match="rótulo de gol sem regra"):
        ds.adaptar(_clone(perna=perna), "DEUSORTE")


def test_fixture_inteira_aceita_ou_recusa_com_motivo():
    aceitas = 0
    for c in CRUS:
        f, motivos = ficha.montar_ficha("ds", c, "DEUSORTE")
        if motivos:
            assert f["cru_recusado"] and f["codigo"] == c["reference"]
        else:
            aceitas += 1
            assert f["status"] == "aberta"
    assert aceitas >= 1
