"""Gate do BET BUILDER da Altenar (adaptador `vb`), s465, 14/12/2026.

Os crus são REAIS, da Betbluff (`tests/ficha_bet_builder_altenar.json`, lidos de `captura_crua`
em 14/12, só leitura): 5762821850 (futebol, ganho, 40 @ 4, retorno 160), 5762819335 (props de
jogador no basquete, perdido, 40 @ 4,5) e 5769446631 (futebol, perdido, 40 @ 7,5). Os valores
esperados saem do DINHEIRO do próprio cru (`totalWin` = `totalStake` × `totalOdds`) e da regra
do `MASTER_DESCRICAO §16` (seleções com ` // `, UM `[Confronto]`). A linha da IA desses mesmos
bilhetes bate em esporte, categoria, odd, stake e resultado (backtest de 14/12: 61 de 61).

Mutações provadas (aplicadas, suíte vermelha), 14/12/2026: 13 aplicadas, 13 detectadas.
  1. bet builder volta a recusar          8. sub-perna sem a marca `bet_builder`
  2. sem a recusa de múltipla/sistema     9. `validar` dispensa a odd de qualquer perna
  3. aceita bet builder de 1 seleção     10. colchete repetido (sem o §16)
  4. seleção sem a linha do `spec`       11. colchete tirado sem exigir a marca
  5. sem a recusa da linha fora do nome  12. sem a grafia `betbuilder` na D43
  6. status de seleção fora do mapa      13. status da seleção-mãe em vez do `bbOdd` (escapou
  7. odd que não é a `totalOdds`             na 1ª rodada: buraco de teste, fechado)

O QUE NÃO COBRE: bet builder dentro de múltipla ou sistema (recusa; 1 na Vavada, sem amostra
para ler), cashout de bet builder, e a junção de mercados do MESMO jogador com ` / ` (§16), que
fica em aberto: hoje cada seleção sai com o nome do jogador, separadas por ` // `.
"""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, "app")

import pytest  # noqa: E402

import descricao_ficha  # noqa: E402
import dicionario  # noqa: E402
import ficha  # noqa: E402
import virada  # noqa: E402
from adaptadores import Recusa, vb  # noqa: E402

CRUS = {str(t["id"]): t for t in json.loads(
    (Path(__file__).resolve().parent / "ficha_bet_builder_altenar.json").read_text(encoding="utf-8"))}
GANHO, PROPS, PERDIDO = "5762821850", "5762819335", "5769446631"


def _montar(cod, cru=None):
    f, motivos = ficha.montar_ficha("vb", cru or CRUS[cod], "BETBLUFF")
    assert motivos == [], motivos
    return f


@pytest.mark.parametrize("cod,resultado,odd", [(GANHO, "W", "4"), (PROPS, "L", "4,5"), (PERDIDO, "L", "7,5")])
def test_bet_builder_real_monta_com_a_odd_do_bilhete(cod, resultado, odd):
    f = _montar(cod)
    d = ficha.derivar(f)
    assert (d["resultado"], d["stake"], d["odd"]) == (resultado, "40", odd)
    assert f["tipo"] == "multipla" and len(f["pernas"]) == 2
    assert all(p["odd"] is None and p["bet_builder"] for p in f["pernas"])
    assert len({p["bet_builder"] for p in f["pernas"]}) == 1


def test_linha_sai_do_spec_com_ponto():
    f = _montar(GANHO)
    assert [p["selecao_casa"] for p in f["pernas"]] == ["Frosinone", "Mais de 2.5"]
    f = _montar(PROPS)
    assert f["pernas"][0]["selecao_casa"] == "Giannis Antetokounmpo (MIA) mais 27.5"


def test_status_da_selecao_vem_do_bbodd():
    assert [p["status_perna"] for p in _montar(GANHO)["pernas"]] == ["ganha", "ganha"]
    assert [p["status_perna"] for p in _montar(PERDIDO)["pernas"]] == ["perdida", "perdida"]
    # Perdido com uma seleção ganha: o status é de CADA bbOdd, nunca o da seleção-mãe (nos 3
    # crus reais as duas seleções concordam, e a mutação que lia a mãe escapava).
    c = copy.deepcopy(CRUS[PERDIDO])
    c["selections"][0]["bbOdds"][0]["status"] = 1
    assert [p["status_perna"] for p in _montar(PERDIDO, c)["pernas"]] == ["ganha", "perdida"]


def test_categoria_multipla_e_um_esporte_so():
    termos = {("esporte", "sporttypeid 1"): "Futebol"}
    esp, cat, faltam = dicionario.traduzir(_montar(GANHO), termos)
    assert (esp, cat, faltam) == ("Futebol", "Múltipla", [])


def test_descricao_um_colchete_so_master_descricao_16():
    # Sem dicionário: cada seleção cai no texto da casa (D40), e o colchete é UM, no fim.
    desc = virada.descricao_para_gravar(_montar(GANHO), {})
    assert desc == "1x2 - Frosinone // Over 2.5 [Udinese v Frosinone]"
    assert desc.count("[") == 1


def test_perna_sem_marca_continua_com_colchete_proprio():
    pernas = [{"evento": "A vs B"}, {"evento": "C vs D"}]
    partes = ["x [A v B]", "y [C v D]"]
    assert descricao_ficha._um_colchete_por_bet_builder(pernas, partes) == partes


def test_validar_so_dispensa_odd_da_sub_perna_de_bet_builder():
    f = _montar(GANHO)
    sem_marca = copy.deepcopy(f)
    for p in sem_marca["pernas"]:
        p.pop("bet_builder")
    assert any("odd ausente" in m for m in ficha.validar(sem_marca, "BETBLUFF"))
    assert ficha.validar(f, "BETBLUFF") == []


def _clone(cod=GANHO):
    return copy.deepcopy(CRUS[cod])


def test_bet_builder_dentro_de_multipla_recusa():
    c = _clone()
    outra = copy.deepcopy(c["selections"][0])
    outra.update(isBetBuilder=False, id=1, eventId=2, price=1.5)
    outra.pop("bbOdds", None)
    c["selections"].append(outra)
    with pytest.raises(Recusa, match="dentro de múltipla"):
        vb.adaptar(c, "BETBLUFF")


def test_bet_builder_com_uma_selecao_recusa():
    c = _clone()
    c["selections"][0]["bbOdds"] = c["selections"][0]["bbOdds"][:1]
    with pytest.raises(Recusa, match="1 seleção"):
        vb.adaptar(c, "BETBLUFF")


def test_status_de_selecao_fora_do_mapa_recusa():
    c = _clone()
    c["selections"][0]["bbOdds"][0]["status"] = 99
    with pytest.raises(Recusa, match="status 99"):
        vb.adaptar(c, "BETBLUFF")


def test_linha_do_spec_fora_da_selecao_recusa():
    c = _clone()
    c["selections"][0]["bbOdds"][1]["spec"] = '{"1":"3.5"}'
    with pytest.raises(Recusa, match="linha 3.5"):
        vb.adaptar(c, "BETBLUFF")


def test_grafia_betbuilder_e_o_bet_builder_da_d43():
    assert dicionario._eh_bet_builder(dicionario.normalizar("BetBuilder"))
    assert dicionario._eh_bet_builder("bet builder")
    f = {"tipo": "simples", "pernas": [{"esporte_casa": "x", "evento": "A vs B",
                                         "mercado_casa": "BetBuilder", "selecao_casa": "y"}]}
    assert dicionario.traduzir(f, {("esporte", "x"): "Futebol"})[1] == "Múltipla"
