"""Gate do JOGADOR da GiroCerto (`adaptadores/gc.py`, s465, consultoria 15/12/2026).

A casa escreve o jogador no MEIO do mercado (`Placar (Incl. prorrogação) Mohamed Diawara do
jogador 4.5`), e o `{jogador}` do dicionário só o achava no começo: cada jogador novo virava uma
chave nova e ia à IA (78 termos fora em 07 a 13/12). O nome vem limpo no `pick`, antes do
`Mais de`/`Menos de`, e o adaptador o passa no campo `jogador` da perna.

Crus REAIS (`tests/ficha_girocerto_jogador.json`, só SELECT na `captura_crua`): o placar e a
dupla assistências + rebotes do basquete, as jardas do futebol americano e o escanteio por
equipe, em que o nome do `pick` é TIME (`Panamá menos de 2.5`).

Mutações provadas (aplicadas, teste ao lado vermelho), 15/12/2026, 4 de 4 detectadas:
  G1. sem o campo `jogador` na perna                   → test_jogador_no_meio_do_mercado_vira_chave_generica
  G2. sem exigir 2 palavras (`Panamá` vira jogador)    → test_time_de_uma_palavra_nao_e_jogador
  G3. sem exigir o nome escrito no mercado             → test_nome_fora_do_mercado_nao_e_jogador
  G4. o lado com caixa exata (`menos de` não casa)     → test_jogador_no_meio_do_mercado_vira_chave_generica

O QUE NÃO COBRE: o ALVO das 16 chaves genéricas (é dado, gravado como linha feca com o ok da
consultoria: jardas → `Jardas`, o resto `Player Props`), time de 2 palavras escrito no `pick` de
um mercado por equipe (quem o tira é o `descricao_ficha._jogador_da_perna`, pelos times do
evento, e isso depende do separador ` x ` no evento) e a descrição (a GiroCerto não tem chave de
descrição: sai pelo texto da casa, D40).
"""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, "app")

import dicionario  # noqa: E402
import ficha  # noqa: E402

CRUS = {c["code"]: c for c in json.loads(
    (Path(__file__).resolve().parent / "ficha_girocerto_jogador.json").read_text(
        encoding="utf-8"))["crus"]}
PLACAR, JARDAS, PANAMA, DUPLA = "39QYTL8UFT", "DMVLUSEXTT", "9D59X8E6FV", "3C8SLQ2BBT"


def _perna(cru):
    f, motivos = ficha.montar_ficha("gc", cru, "GIROCERTO")
    assert motivos == [], motivos
    return f, f["pernas"][0]


def test_jogador_no_meio_do_mercado_vira_chave_generica():
    esperado = {
        PLACAR: ("Mohamed Diawara", "placar (incl. prorrogação) {jogador} do jogador {n}"),
        JARDAS: ("Christian McCaffrey", "rush jardas {jogador} do jogador {n}"),
        DUPLA: ("Saddiq Bey",
                "assistências do jogador and rebotes (incl. prorrogação) {jogador} {n}"),
    }
    for cod, (nome, chave) in esperado.items():
        _, p = _perna(CRUS[cod])
        assert p["jogador"] == nome, cod
        assert dicionario._merc_jogador(p) == chave, cod


def test_a_chave_generica_traduz_o_jogador_que_nunca_apareceu():
    """Um jogador visto ensina; o outro, nunca visto, sai pela mesma chave, sem IA."""
    termos = {("categoria", "placar (incl. prorrogação) {jogador} do jogador {n}"):
              "Player Props",
              ("categoria", "rush jardas {jogador} do jogador {n}"): "Jardas",
              ("esporte", "basketball"): "Basquete",
              ("esporte", "american-football"): "Futebol Americano"}
    for cod, alvo in ((PLACAR, "Player Props"), (JARDAS, "Jardas")):
        cru = copy.deepcopy(CRUS[cod])
        l = cru["legs"][0]
        velho = l["pick"].split(" Mais de")[0].split(" Menos de")[0]
        l["market"] = l["market"].replace(velho, "Fulano de Tal Novo")
        l["pick"] = l["pick"].replace(velho, "Fulano de Tal Novo")
        f, _ = _perna(cru)
        _, categoria, faltam = dicionario.traduzir(f, termos)
        assert (categoria, faltam) == (alvo, []), cod


def test_time_de_uma_palavra_nao_e_jogador():
    _, p = _perna(CRUS[PANAMA])
    assert p["jogador"] is None


def test_nome_fora_do_mercado_nao_e_jogador():
    cru = copy.deepcopy(CRUS[PLACAR])
    cru["legs"][0]["market"] = "Placar (Incl. prorrogação) do jogador 4.5"
    _, p = _perna(cru)
    assert p["jogador"] is None
