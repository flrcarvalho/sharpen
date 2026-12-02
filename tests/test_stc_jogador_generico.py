"""s465 (Stake.com, 01/12/2026): a props com o nome do jogador generaliza no dicionário.

A props da Stake.com (`SwishBet`) chega como `<jogador> <estatística>` ("Goga Bitadze rebounds"),
sem marca de onde o nome acaba. O `_jogador` do `descricao_ficha` só acha o fim antes de um ponto
ou de "total", então a chave `{jogador} rebounds` nunca se formava: cada jogador novo era uma
chave nova e ia à IA por termo fora do dicionário (30/11: 26 do Jonathan, 0 pela Ficha). O
adaptador já tem o jogador separado (`competitor.name`) e agora o entrega no campo `jogador` da
perna; o `descricao_ficha._jogador_da_perna` o usa quando ele está escrito no mercado.

O total de UM time com prorrogação ("Yale Bulldogs total (incluindo prolongamento)") cai no
total do esporte (`categoria_do_total`): `MASTER_APOSTAS` item 18 e §7, `Pontos` no basquete,
nunca `Team Props` nem `Handicap`. Só consulta: o voto da semente segue na chave inteira.

Fixture `tests/fixtures/stc_jogador_s465.json`, crus de produção como chegaram (sem `user`):
  • 695804754 Goga Bitadze rebounds · 701344656 Trae Young rebounds (dois jogadores, uma chave);
  • 697223423 J.J. McCarthy rushingyards (o ponto do nome cortaria o `_jogador`);
  • 702329019 Yale Bulldogs total (incluindo prolongamento), `SportBet`.

Backtest (só leitura, 01/12/2026, `bt_stc.py` no scratchpad da sessão, fora do repo): dos 130
códigos do Jonathan que foram à IA por termo fora desde 21/11, 125 passam com a chave genérica
aprendida só com linhas da IA ANTERIORES a cada decisão (0 sem ela); 0 divergências de dinheiro
(`virada.vigia_comparar`) contra a linha da IA.

Mutações provadas (teste ao lado vermelho):
  1. o adaptador sem o campo `jogador`                → test_adaptador_entrega_o_jogador, …_mesma_chave
  2. `mercado_com_jogador` sem `_jogador_da_perna`     → test_dois_jogadores_mesma_chave…
  3. `decompor` sem `_jogador_da_perna`                → test_descricao_pela_chave_generica
  4. o campo aceito mesmo fora do mercado              → test_jogador_fora_do_mercado_nao_vale
  5. o campo aceito quando é o time do jogo            → test_jogador_que_e_time_nao_vale
  6. sem a regra do total do time                      → test_total_do_time_com_prorrogacao…
  7. a regra antes da chave da casa                    → test_chave_da_casa_manda_sobre_a_regra
  8. `traduzir` sem o `JOGADOR_PELA_LINHA`             → test_gol_de_jogador_vai_sempre_para_a_ia
  9. `votar` sem o `JOGADOR_PELA_LINHA`                → test_gol_de_jogador_nao_vota_em_categoria

Gol de jogador (consultoria, 02/12/2026): a categoria depende da linha (0.5 é `Anytime`, linha
numérica é `Player Props`), e a linha não está no mercado. Fica fora de toda chave de categoria
e vai sempre à IA.

O QUE NÃO COBRE: a categoria que a semente vai aprender para cada `{jogador} <estatística>` (vem
do voto da IA; a lista dos mercados em que a IA diverge está no relatório da s465), outras casas
(o campo é opcional e só o `stc` o preenche), e a chave específica de um time já aprendida
(`yale bulldogs total` → Handicap), que vence a regra e se corrige por termo.

Total de time SEM sufixo (consultoria, 02/12/2026): a regra do total do esporte vem ANTES da
chave `{time} total` (que valia `Team Props` para todo esporte, aprendido de um FC Barcelona).
Esporte fora da regra vai à IA, nunca à chave.
  10. a chave `{time} total` antes da regra            → test_total_sem_sufixo_a_regra_vem_antes…
  11. fora da regra, cair na chave                     → test_total_sem_sufixo_fora_da_regra…
"""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, "app")

import dicionario  # noqa: E402
import descricao_ficha  # noqa: E402
import ficha  # noqa: E402
import virada  # noqa: E402

_RAIZ = Path(__file__).resolve().parent.parent
_FIX = json.loads((_RAIZ / "tests" / "fixtures" / "stc_jogador_s465.json").read_text(encoding="utf-8"))
CRUS = {c["iid"].split(":")[1]: c for c in _FIX}
ESP = {("esporte", "basquetebol"): "Basquete", ("esporte", "futebol americano"): "Futebol Americano"}


def _f(cod):
    f, motivos = ficha.montar_ficha("stc", copy.deepcopy(CRUS[cod]), "STAKECOM")
    assert not motivos, motivos
    return f


def test_adaptador_entrega_o_jogador():
    assert _f("695804754")["pernas"][0]["jogador"] == "Goga Bitadze"
    assert _f("697223423")["pernas"][0]["jogador"] == "J.J. McCarthy"
    assert _f("702329019")["pernas"][0].get("jogador") is None          # SportBet: sem jogador


def test_dois_jogadores_mesma_chave_e_passa_pela_ficha():
    t = {**ESP, ("categoria", "{jogador} rebounds"): "Player Props"}
    for cod in ("695804754", "701344656"):
        f = _f(cod)
        assert dicionario._merc_jogador(f["pernas"][0]) == "{jogador} rebounds"
        assert dicionario.traduzir(f, t) == ("Basquete", "Player Props", [])


def test_descricao_pela_chave_generica():
    f = _f("697223423")
    t = {**ESP, ("categoria", "{jogador} rushingyards"): "Player Props",
         ("descricao", "futebol americano | {jogador} rushingyards"): "{jogador} - {ou} Jardas Corridas"}
    assert virada.descricao(f, t) == \
        "J.J. McCarthy - Under 15.5 Jardas Corridas [New York Giants v Jacksonville Jaguars]"


def test_sem_o_campo_volta_ao_de_antes():
    p = _f("695804754")["pernas"][0]
    p.pop("jogador")
    assert dicionario._merc_jogador(p) is None


def test_jogador_fora_do_mercado_nao_vale():
    p = dict(_f("695804754")["pernas"][0], jogador="Nikola Jokic")
    assert dicionario._merc_jogador(p) is None
    # o `aprender` troca `d["jogador"]` por `{jogador}` na descrição da IA: um nome que não está
    # no mercado não pode chegar lá
    assert descricao_ficha.decompor(p)["jogador"] == ""


def test_jogador_que_e_time_nao_vale():
    p = dict(_f("695804754")["pernas"][0], mercado_casa="Orlando Magic rebounds",
             jogador="Orlando Magic")
    assert descricao_ficha.mercado_com_jogador(p) is None


def test_total_do_time_com_prorrogacao_e_o_total_do_esporte():
    f = _f("702329019")
    assert dicionario.traduzir(f, ESP) == ("Basquete", "Pontos", [])
    # a chave que a semente aprendeu errado (Team Props, de um FC Barcelona) não entra aqui
    assert dicionario.traduzir(f, {**ESP, ("categoria", "{time} total"): "Team Props"})[1] == "Pontos"
    # e o voto continua na chave inteira: a consulta extra não vira chave de voto
    assert ("categoria", "{time} total") not in dicionario.chaves(f)


def test_chave_da_casa_manda_sobre_a_regra():
    f = _f("702329019")
    t = {**ESP, ("categoria", "{time} total (incluindo prolongamento)"): "Handicap"}
    assert dicionario.traduzir(f, t)[1] == "Handicap"


def _gol_de_jogador():
    """A perna de rebote do Goga Bitadze com o mercado de gol de jogador do hóquei (o formato
    que a Stake.com manda: `<jogador> goals`)."""
    f = _f("695804754")
    f["pernas"][0].update(mercado_casa="Nikita Kucherov goals", jogador="Nikita Kucherov",
                          esporte_casa="Hóquei no gelo")
    return f


def test_gol_de_jogador_vai_sempre_para_a_ia():
    f = _gol_de_jogador()
    assert dicionario._merc_jogador(f["pernas"][0]) == "{jogador} goals"
    t = {("esporte", "hóquei no gelo"): "Hóquei",
         ("categoria", "nikita kucherov goals"): "Anytime",
         ("categoria", "{jogador} goals"): "Anytime"}
    esporte, categoria, faltam = dicionario.traduzir(f, t)
    assert esporte == "Hóquei" and categoria is None and faltam


def test_gol_de_jogador_nao_vota_em_categoria():
    unanimes, _, _ = dicionario.votar([("STAKECOM", _gol_de_jogador(), "Hóquei", "Anytime")])
    assert not [k for k in unanimes if k[1] == "categoria"], unanimes
    # o voto de esporte segue: o esporte não depende da linha
    assert unanimes[("STAKECOM", "esporte", "hóquei no gelo")][0] == "Hóquei"


def _total_sem_sufixo(esporte_casa=None):
    """O total do Yale sem o sufixo de prorrogação ("Yale Bulldogs total")."""
    f = _f("702329019")
    f["pernas"][0]["mercado_casa"] = "Yale Bulldogs total"
    if esporte_casa:
        f["pernas"][0]["esporte_casa"] = esporte_casa
    return f


ERRADA = {("categoria", "{time} total"): "Team Props"}     # a de produção (um FC Barcelona)


def test_total_sem_sufixo_a_regra_vem_antes_da_chave():
    f = _total_sem_sufixo()
    assert dicionario._merc_time(f["pernas"][0]) == "{time} total"
    assert dicionario.traduzir(f, {**ESP, **ERRADA}) == ("Basquete", "Pontos", [])
    t = {("esporte", "futebol"): "Futebol", **ERRADA}
    assert dicionario.traduzir(_total_sem_sufixo("Futebol"), t)[1] == "Gols"


def test_total_sem_sufixo_fora_da_regra_vai_a_ia_e_nao_a_chave():
    t = {("esporte", "rugby"): "Rugby", **ERRADA}
    esporte, categoria, faltam = dicionario.traduzir(_total_sem_sufixo("Rugby"), t)
    assert esporte == "Rugby" and categoria is None and faltam


def test_total_sem_sufixo_chave_do_time_manda():
    # a chave do PRÓPRIO mercado ("yale bulldogs total") ainda vence: é correção por termo
    t = {**ESP, **ERRADA, ("categoria", "yale bulldogs total"): "Handicap"}
    assert dicionario.traduzir(_total_sem_sufixo(), t)[1] == "Handicap"


def test_sem_esporte_traduzido_vai_para_a_ia():
    esporte, categoria, faltam = dicionario.traduzir(_f("702329019"), {})
    assert categoria is None and faltam
