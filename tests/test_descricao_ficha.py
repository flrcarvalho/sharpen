"""Gate do dicionário de DESCRIÇÃO da Ficha (`app/descricao_ficha.py`; s413, 12/10/2026).

Regra do Feca: chamada extra à IA só para a descrição, nunca. O mercado é aprendido UMA vez,
sem lado e sem linha, e depois nenhuma variação dele vai à IA.

Pares REAIS (`tests/ficha_descricao_pares.json`, gerado do banco só com SELECT: perna do cru ×
o trecho que a IA escreveu para ela, 35 mercados de 7 casas). Em cada par, um bilhete ENSINA
e outro bilhete do mesmo mercado, com outra linha, outro lado ou outro jogo, CONFERE: a Ficha
monta a descrição dele igual à da IA sem nunca ter visto aquela variação.

Mutações provadas (aplicadas, teste ao lado vermelho):
  M1. o lado fica na chave                                → test_chave_sem_lado_e_sem_linha
  M2. a linha fica na chave (sem `{n}`)                   → test_chave_sem_lado_e_sem_linha
  M3. sem o esporte na chave                              → test_mesmo_mercado_em_outro_esporte…
  M4. `1`/`2`/`X` ficam como código                       → test_selecao_1_2_x_vira_o_time_ou_empate
  M5. o jogo sai com `vs`                                 → test_separador_do_jogo_e_sempre_v
  M6. o período fica fixo no valor (sem `{nK}`)           → test_o_periodo_vira_marca
  M6b. número que não veio do cru fica no valor          → test_descricao_que_nao_fecha_com_o_cru_nao_vota
  M7. voto que não fecha com o cru vale                   → test_descricao_que_nao_fecha_com_o_cru_nao_vota
      (escaparam na 1ª rodada: a M6 mirava o ramo do número de fora, e a M7 era barrada
      também pela regra do número; cada uma ganhou um caso que só ela barra)
  M8. número do cru que não chega à descrição passa       → test_a_linha_do_cru_tem_de_chegar_a_descricao
  M9. variantes da IA contam como votos diferentes        → test_variantes_da_ia_sao_um_voto_so
  M10. a seleção do par mantém o número (P6)              → test_par_da_selecao_troca_numero
  M11. o Feca não cobre a chave mais específica (P5)      → test_feca_cobre_as_chaves_mais_especificas
  M13. o período segue a IA, não o Master (§12.10)        → test_o_periodo_vira_marca
  M14. o mercado do LADO aceita voto sem o time          → test_descricao_que_nao_fecha_com_o_cru_nao_vota
  M15. o `semente_log` esconde a contradição de descrição  → test_semente_log_registra…
  M12. pernas fora da ordem do cru                       → test_montagem_igual_a_da_ia_nas_fixtures
  Inócua (registrada): exigir o time também no voto do mercado com o NOME do time; o
  `aprender` já recusa a descrição sem o `{time}` que o cru tem (é a M7).
  Mais 6 no cabeçalho de `test_virada.py` (D1, D2) e do harness de banco (D3 a D6).
  s415 (T1, o jogador fora da chave; 13/10/2026), 15 de 15 detectadas:
  J1. a chave ignora o jogador                           → test_dois_jogadores_no_mesmo_mercado…
  J2. (saiu na s416: o voto na chave do próprio jogador não existe mais, D29)
  J3. a montagem não tenta a chave de qualquer jogador   → test_dois_jogadores…
  J4. a chave do próprio jogador vem primeiro            → test_d27_ressaltos_rebotes…
  J5. palavra de mercado vira jogador                    → test_jogador_nao_e_palavra_de_mercado…
  J6. o time do jogo vira jogador                        → test_jogador_nao_e_palavra_de_mercado…
  J7. sem a abreviação (`Sr.`) no nome                   → test_jogador_nao_e_palavra_de_mercado…
  J8. a seleção com o time fica na chave de categoria    → test_selecao_com_o_time_do_jogo_vira_ent…
  J9. `traduzir` sem a chave de categoria do jogador     → test_dois_jogadores…
  J10. a semente não vota no mercado do jogador          → test_dois_jogadores…
  J11. o handicap do mercado (1xBet) não vira `{hc}`     → test_handicap_da_1xbet…
  J12. o lado do handicap fica na chave                  → test_handicap_da_1xbet…
  J13. sem trocar a letra cirílica (`Handiсap`)          → test_handicap_da_1xbet…
  J14. a linha do handicap não precisa chegar            → test_handicap_da_1xbet…
  J15. `Individual Total 2` não diz o time               → test_handicap_da_1xbet… (15 de 15)
  J16. a lista de contradições mostra o termo do Feca    → test_semente_log_registra…
  (bateria: `scratchpad/mutar5.py` da s415; V1 a V4 e W1 a W7 nos cabeçalhos do harness de
  banco e de `test_virada.py`)
  s416 (D29, D27, 1win; 14/10/2026), 17 de 17 detectadas (e as da s415 de novo, todas pegas):
  D1. sem a regra a (total puro)                         → test_d29_a_ordem_das_regras
  D2. sem a regra b                                      → test_d29_a_ordem_das_regras
  D3. a regra b sem o esqueleto (a forma que omite ganha) → test_d29_a_ordem_das_regras
  D4. sem a regra c                                      → test_d29_a_ordem_das_regras
  D5. a regra c sem exigir palavra de verdade (`VFL`)    → test_d29_a_ordem_das_regras
  D6. o minuto não vira um estilo só                     → test_d29_dois_estilos…
  D7. o `canonico` não usa o estilo                      → test_d29_dois_estilos…
  D8. `Ressaltos`/`Rebounds` não viram `Rebotes`         → test_d27_ressaltos_rebotes…
  D9. `PRA` não é reconhecido                            → test_d29_a_ordem_das_regras
  D10. a descrição volta à maioria de 90%                → test_d29_dois_estilos…
  D11. o empate exato não é marcado                      → test_d29_a_ordem_das_regras
  D12. a regra e não vai para a revisão                  → test_semente_log_descricao_nao_fica…
  J17. o lado do jogo (`Time de Fora`) vira jogador      → test_jogador_nao_e_palavra_de_mercado…
  J18. o jogador só no começo da chave                   → test_jogador_depois_do_subjogo…
  J19. `Vencedor. Quarto` sem a forma do Feca            → test_vencedor_quarto_e_o_gemeo…
  H1. handicap positivo sem sinal (1win)                 → test_handicap_positivo_sem_sinal…
  H2. o total puro com o jogo em ` - ` (1win)            → test_total_puro_da_1win…
  s417 (D31; 14/10/2026): N1 `Pontos + Rebotes` sem nome e N2 `Rebotes + Assistências` sem
  nome → test_d29_a_ordem_das_regras, 2 de 2 detectadas (`scratchpad/mutar7.py`).
  (bateria: `scratchpad/mutar6.py` da s416; W3, W9, R1 e R2 no harness de banco e em
  `test_virada.py`)
  s465 (` x ` no evento, consultoria 15/12/2026), 3 de 3 detectadas:
  X1. sem o ` x ` na tupla                               → test_evento_com_x_vira_jogo
  X2. o ` x ` antes do ` - ` (passa a decidir primeiro)  → test_evento_com_x_vira_jogo
  X3. o ` x ` sem diferenciar caixa (`X` também parte)   → test_evento_com_x_vira_jogo

O QUE NÃO COBRE: se o nome do mercado que a IA escreveu está CERTO (o dicionário aprende o que
ela escreve; o erro se conserta depois, D24, `corrigir_termo.py descricao`), a ordem dos nomes
(`Leclerc, Charles`: a IA vira em metade das vezes; a Ficha fica com o cru, `MASTER_DESCRICAO
§9`) e a 1xBet além do que as fixtures têm (19 crus, o subjogo no nome do jogo). O jogador
só é achado no COMEÇO do mercado (a DEX); jogador no meio do mercado (`Total de remates de
Luca Cagnoni`) segue uma chave por jogador.
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, "app")

import descricao_ficha as D  # noqa: E402
import dicionario  # noqa: E402

PARES = json.loads((Path(__file__).resolve().parent / "ficha_descricao_pares.json")
                   .read_text(encoding="utf-8"))


def _p(esporte, evento, mercado, selecao=None, linha=None):
    return {"esporte_casa": esporte, "evento": evento, "mercado_casa": mercado,
            "selecao_casa": selecao, "linha": linha}


def _aprende(p, ia):
    return D.votos({"pernas": [p]}, ia)


def test_chave_sem_lado_e_sem_linha():
    """`1-st half corner over 4.5`, `over 3.5` e `under 5.5` são o MESMO mercado (Feca)."""
    ks = {D.chave(_p("Football", "A vs B", "Corners. Total. 1-st half", s))
          for s in ("Over 4.5", "Over 3.5", "Under 5.5")}
    assert ks == {"football | corners. total. {n}-st half"}
    # a 1xBet escreve o lado e a linha dentro do mercado
    ks = {D.chave(_p("Futebol", "A - B", m)) for m in
          ("Total acima de (2.5)", "Total abaixo de (3.5)", "Total < (1.5)")}
    assert ks == {"futebol | total ({n})"}
    # mas QUAL time não é linha: Equipa 1 e Equipa 2 são mercados diferentes
    assert D.chave(_p("Futebol", "A - B", "Equipa 1 Total acima de 0.5 no minuto 10")) \
        != D.chave(_p("Futebol", "A - B", "Equipa 2 Total acima de 0.5 no minuto 10"))
    # o time do jogo escrito no mercado vira `{time}`
    assert D.chave(_p("football", "Kashima Antlers vs Gamba Osaka", "Corners Gamba Osaka total",
                      "Over 4.5")) == "football | corners {time} total"


def test_mesmo_mercado_em_outro_esporte_e_outra_chave():
    """`1st half - total` é `Gols 1º Tempo` no futebol e `Pontos 1ª Metade` no basquete."""
    a = D.chave(_p("Soccer", "A vs B", "1st half - total", "over 1.5"))
    b = D.chave(_p("Basketball", "A vs B", "1st half - total", "over 81.5"))
    assert a != b and a.startswith("soccer | ") and b.startswith("basketball | ")


def test_montagem_igual_a_da_ia_nas_fixtures():
    """Para cada mercado real: o bilhete que ensina gera o valor; o OUTRO bilhete (outra linha,
    outro lado, outro jogo) sai igual ao que a IA escreveu para ele."""
    assert len(PARES) >= 30 and len({x["casa"] for x in PARES}) >= 7
    for x in PARES:
        votos = _aprende(x["ensina"], x["ensina"]["ia"])
        assert votos == [(x["chave"], x["valor"])], x
        termos = {("descricao", x["chave"]): x["valor"]}
        assert D.chave(x["confere"]) == x["chave"], x
        desc, faltam = D.montar({"pernas": [x["confere"]]}, termos)
        assert (desc, faltam) == (x["confere"]["ia"], []), x
    # múltipla: perna a perna, unidas por ` // `, na ordem do cru
    a, b = PARES[0]["confere"], PARES[1]["confere"]
    termos = {("descricao", PARES[0]["chave"]): PARES[0]["valor"],
              ("descricao", PARES[1]["chave"]): PARES[1]["valor"]}
    assert D.montar({"pernas": [a, b]}, termos)[0] == f"{a['ia']} // {b['ia']}"
    assert D.montar({"pernas": [b, a]}, termos)[0] == f"{b['ia']} // {a['ia']}"


def test_selecao_1_2_x_vira_o_time_ou_empate():
    """MyStake manda a seleção como `2` e a linha à parte; a IA escreve o time."""
    p = _p("Futebol", "FC Augsburgo vs Bayern de Munique", "Handicap de escanteios", "2", "-3.5")
    assert _aprende(p, "Bayern de Munique -3.5 Escanteios [FC Augsburgo v Bayern de Munique]") \
        == [("futebol | handicap de escanteios", "{ent} {hc} Escanteios")]
    termos = {("descricao", "futebol | handicap de escanteios"): "{ent} {hc} Escanteios"}
    q = _p("Futebol", "Lazio vs Monza", "Handicap de escanteios", "1", "+1.5")
    assert D.montar({"pernas": [q]}, termos)[0] == "Lazio +1.5 Escanteios [Lazio v Monza]"
    # 1xBet: `X` no mercado é o empate, `V2` o time de fora
    x = _p("Futebol", "KDV - Khimik Dzerzhinsk", "X")
    assert _aprende(x, "Empate [KDV v Khimik Dzerzhinsk]") == [("futebol | x", "{ent}")]
    v2 = _p("Futebol", "Agropecuario - Ferrocarril Midland", "V2")
    assert D.montar({"pernas": [v2]}, {("descricao", "futebol | v{n}"): "{ent}"})[0] \
        == "Ferrocarril Midland [Agropecuario v Ferrocarril Midland]"


def test_separador_do_jogo_e_sempre_v():
    termos = {("descricao", "x | vencedor"): "{ent}"}
    for ev in ("A vs. B", "A vs B", "A v B", "A - B"):
        assert D.montar({"pernas": [_p("X", ev, "Vencedor", "B")]}, termos)[0] == "B [A v B]"
    # evento que não é confronto não vira jogo (`MASTER_DESCRICAO §8`)
    assert D.jogo("Grande Prêmio do Bahrein. Corrida. Apostas Especiais") == ""


def test_evento_com_x_vira_jogo():
    """s465: Oddsturbo, GiroCerto, Deu Sorte, Chute da Sorte/Superscore e Superbeteiros mandam
    `Casa x Fora`. O ` x ` vem por último: só decide quando nenhum separador de antes aparece,
    e o jogo das outras casas não muda (backtest em todas as casas: só essas 6 mudam)."""
    termos = {("descricao", "x | vencedor"): "{ent}"}
    p = _p("X", "Estoril Praia x Santa Clara", "Vencedor", "Santa Clara")
    assert D.montar({"pernas": [p]}, termos)[0] == "Santa Clara [Estoril Praia v Santa Clara]"
    assert D.jogo("Cincinnati Bengals x Kansas City Chiefs") == \
        "Cincinnati Bengals v Kansas City Chiefs"
    # o separador de antes continua mandando: o ` x ` dentro de um nome não parte o jogo
    assert D.jogo("Time x Sub - Outro Time") == "Time x Sub v Outro Time"
    # maiúsculo é nome, não separador
    assert D.jogo("Malcolm X United") == ""


def test_o_periodo_vira_marca():
    """`Winner. Set 1` e `Winner. Set 2` são o mesmo mercado; o número do período não é a linha
    e não pode ficar fixo no valor."""
    p = _p("tennis", "Shelbayh Abedallah vs Glinka Daniil", "Winner. Set 1", "Shelbayh Abedallah")
    assert _aprende(p, "Shelbayh Abedallah 1º Set [Shelbayh Abedallah v Glinka Daniil]") \
        == [("tennis | winner. set {n}", "{ent} {n1}º Set")]
    q = _p("tennis", "Sinner vs Alcaraz", "Winner. Set 2", "Alcaraz")
    assert D.montar({"pernas": [q]}, {("descricao", "tennis | winner. set {n}"): "{ent} {n1}º Set"}
                    )[0] == "Alcaraz 2º Set [Sinner v Alcaraz]"
    # o recorte de período segue o Master (§12.10) pelo esporte do Sharpen, não a maioria da IA
    termos = {("descricao", "basquete | {n}ª metade - handicap"): "{ent} {hc} {n1}º Tempo",
              ("descricao", "futebol | {n}ª metade - handicap"): "{ent} {hc} {n1}ª Metade",
              ("esporte", "basquete"): "Basquete", ("esporte", "futebol"): "Futebol"}
    b = _p("Basquete", "Joventut vs Bnei", "1ª metade - handicap", "1", "-11")
    f = _p("Futebol", "Holanda vs Sérvia", "1ª metade - handicap", "2", "+0.5")
    assert D.montar({"pernas": [b]}, termos)[0] == "Joventut -11 1ª Metade [Joventut v Bnei]"
    assert D.montar({"pernas": [f]}, termos)[0] == "Sérvia +0.5 1º Tempo [Holanda v Sérvia]"


def test_descricao_que_nao_fecha_com_o_cru_nao_vota():
    p = _p("Soccer", "Boston vs Southend", "Total corners", "over 9.5")
    assert _aprende(p, "Over 9.5 Escanteios [Boston v Southend]") == \
        [("soccer | total corners", "{ou} Escanteios")]
    assert _aprende(p, "Under 9.5 Escanteios [Boston v Southend]") == []      # outro lado
    assert _aprende(p, "Over 8.5 Escanteios [Boston v Southend]") == []       # outra linha
    assert _aprende(p, "Over 9.5 Escanteios [Leeds v Southend]") == []        # outro jogo
    assert _aprende(p, "Boston v Southend - Over 9.5 Escanteios [Boston v Southend]") == []
    # nome do jogo que sobra no valor depois das marcas
    ml = _p("Soccer", "Boston vs Southend", "Winner", "Boston")
    assert _aprende(ml, "Boston [Boston v Southend]") == [("soccer | winner", "{ent}")]
    assert _aprende(ml, "Boston Vencedor Boston [Boston v Southend]") == []
    # a seleção do cru não está na descrição: a IA descreveu o OUTRO time
    assert _aprende(ml, "Southend [Boston v Southend]") == []
    # número que não veio do cru (nem linha, nem número do mercado): não vota
    assert _aprende(p, "Over 9.5 Escanteios 1º Tempo [Boston v Southend]") == []
    # mercado do time sem o time: a IA escreveu o total do jogo
    t = _p("football", "Kashima Antlers vs Gamba Osaka", "Corners Gamba Osaka total", "Over 4.5")
    assert _aprende(t, "Over 4.5 Escanteios [Kashima Antlers v Gamba Osaka]") == []
    assert _aprende(t, "Gamba Osaka Over 4.5 Escanteios [Kashima Antlers v Gamba Osaka]") == \
        [("football | corners {time} total", "{time} {ou} Escanteios")]
    # o mesmo quando o mercado diz o LADO (MyStake: `Time de casa total de cartões`)
    c = _p("Futebol", "Lazio vs Monza", "Time de casa total de cartões", "Acima", "2.5")
    assert _aprende(c, "Over 2.5 Cartões [Lazio v Monza]") == []
    assert _aprende(c, "Lazio Over 2.5 Cartões [Lazio v Monza]") == \
        [("futebol | time de casa total de cartões", "{t1} {ou} Cartões")]


def test_a_linha_do_cru_tem_de_chegar_a_descricao():
    """Valor que não pede a linha, numa perna que tem linha, não monta: a aposta vai à IA."""
    p = _p("Soccer", "A vs B", "Handicap", "A (-1.5)")
    assert D.montar_perna(p, "{ent}") is None
    assert D.montar_perna(p, "{ent} {hc}") == "A -1.5 [A v B]"
    assert D.montar_perna(_p("Soccer", "A vs B", "Total", "Ímpar"), "{ou} Gols") is None


def test_variantes_da_ia_sao_um_voto_so():
    """`Time - Over` e `Time Over`, `1ª Metade` e `1º Tempo`: o mesmo mercado escrito de dois
    jeitos pela IA. O valor guardado é a variante mais votada."""
    assert D.canonico("{t2} - {ou} Escanteios") == D.canonico("{t2} {ou} Escanteios")
    assert D.canonico("{ou} Pontos {n1}ª Metade") == D.canonico("{ou} Pontos {n1}º Tempo")
    f = {"tipo": "simples", "pernas": [_p("Futebol", "A vs B", "Time de fora total de escanteios",
                                          "Acima", "4.5")]}
    pares = ([("MYSTAKE", f, "Futebol", "Escanteios", "B Over 4.5 Escanteios [A v B]")] * 7
             + [("MYSTAKE", f, "Futebol", "Escanteios", "B - Over 4.5 Escanteios [A v B]")] * 3)
    unanimes, contraditos, _ = dicionario.votar(pares)
    k = ("MYSTAKE", "descricao", "futebol | time de fora total de escanteios")
    assert unanimes[k] == ("{t2} {ou} Escanteios", 10) and k not in contraditos


def test_par_da_selecao_troca_numero():
    """P6 (parecer 013): `total pontos | menos de 71.5` até `80.5` eram 10 termos."""
    def par(sel):
        f = {"tipo": "simples", "pernas": [_p("Badminton", "A vs B", "Total pontos", sel)]}
        return dicionario.chaves(f)[-1]
    assert par("Menos de 71.5") == par("Menos de 80.5") == ("categoria", "total pontos | menos de {n}")
    assert par("1") != par("2")                                   # código não é linha


def test_feca_cobre_as_chaves_mais_especificas():
    """P5 (parecer 013): a correção do Feca vence também `mercado | seleção`."""
    feca = [("DEXSPORT", "categoria", "winner. quarter {n}")]
    assert dicionario.coberto_pelo_feca(feca, "DEXSPORT", "categoria", "winner. quarter {n}")
    assert dicionario.coberto_pelo_feca(feca, "DEXSPORT", "categoria",
                                        "winner. quarter {n} | bursaspor")
    assert not dicionario.coberto_pelo_feca(feca, "MYSTAKE", "categoria", "winner. quarter {n}")
    assert not dicionario.coberto_pelo_feca(feca, "DEXSPORT", "categoria", "winner. quarter")
    assert dicionario.coberto_pelo_feca([("*", "categoria", "fastest lap")], "BETPANDA",
                                        "categoria", "fastest lap | norris, lando")


def test_semente_log_descricao_nao_fica_contradita_e_o_empate_vai_para_a_revisao(monkeypatch):
    """D29 (s416): a descrição nunca entra na lista de contraditos; o empate que a regra não
    decide (`e`, a mais votada) vai para a REVISÃO. A categoria segue com os 90% e com a lista
    de contraditos, e o termo que o Feca já corrigiu sai das duas listas (s415)."""
    f = {"tipo": "simples", "pernas": [_p("Baseball", "A vs B", "Total hits", "over 9.5")]}

    async def pares(conn):        # s438 (E1): `semear` lê `pares_completo` (+ votos retirados)
        return ([("DUEL", f, "Baseball", "Pontos", "Over 9.5 Hits [A v B]"),
                 ("DUEL", f, "Baseball", "Corridas", "Over 9.5 Rebatidas [A v B]")], [], {}, set())

    async def nada(*a, **k):
        return []

    async def grava(conn, u, *a):
        return len(u)
    monkeypatch.setattr(dicionario, "pares_completo", pares)
    monkeypatch.setattr(dicionario, "regravar_mes", nada)
    monkeypatch.setattr(dicionario, "gravar_semente", grava)

    class _C:
        async def fetch(self, sql, *a):
            return []

        async def execute(self, sql, *a):
            self.args = a

        async def fetchval(self, sql, *a):    # s438 (E1): a contagem das chaves preservadas
            return 0
    c = _C()
    asyncio.run(dicionario.semear(c, "teste"))
    contra, revisao = json.loads(c.args[3]), json.loads(c.args[6])
    assert [x["tipo"] for x in contra] == ["categoria"]            # `total hits`: Pontos × Corridas
    assert [(x["tipo"], x["termo"]) for x in revisao] == [("descricao", "baseball | total hits")]

    # s415: o termo que o Feca já corrigiu sai das listas (não é mais para revisar)
    class _CF(_C):
        async def fetch(self, sql, *a):
            if "origem = 'feca'" in sql:
                return [{"casa": "DUEL", "tipo": "descricao", "termo_casa": "baseball | total hits"},
                        {"casa": "DUEL", "tipo": "categoria", "termo_casa": "total hits"}]
            return []
    c = _CF()
    asyncio.run(dicionario.semear(c, "teste"))
    assert json.loads(c.args[3]) == [] and json.loads(c.args[6]) == []


def _mega(evento, mercado, codigo):
    return {"tipo": "simples", "codigo": codigo, "pernas": [_p("Football", evento, mercado)]}


def test_d29_dois_estilos_do_mesmo_mercado_saem_pela_ficha():
    """D29 (d): estilo não é voto diferente. Megapari, `Team 1 Total Over 1.5 In 75 Minute`: a IA
    escreveu `até 75'` num bilhete e `75º Minuto` no outro (reais, 13/10). Até a s415 eram dois
    votos 1 × 1, a chave ficava contradita e toda aposta desse mercado ia para a IA. Agora é um
    voto só, na forma `{n}min` (o Master não tem forma para o minuto), e o terceiro bilhete,
    que a semente nunca viu, sai pela Ficha."""
    a = _mega("Scotland (Women) - Czech Republic (Women)", "Team 1 Total Over 1.5 In 75 Minute", "m1")
    b = _mega("Vissel Kobe - Jeonbuk Hyundai Motors", "Team 1 Total Under 2.5 In 75 Minute", "m2")
    termos, contra = _semente([
        ("MEGAPARI", a, "Futebol", "Gols",
         "Scotland (Women) Over 1.5 Gols até 75' [Scotland (Women) v Czech Republic (Women)]"),
        ("MEGAPARI", b, "Futebol", "Gols",
         "Vissel Kobe Under 2.5 Gols 75º Minuto [Vissel Kobe v Jeonbuk Hyundai Motors]")],
        casa="MEGAPARI")
    k = "football | team 1 total {n} in {n} minute"
    assert contra == {} and termos[("descricao", k)] == "{time} {ou} Gols {n3}min"
    novo = _mega("Austria (Women) - Kosovo (Women)", "Team 1 Total Over 2.5 In 75 Minute", "m3")
    assert dicionario.traduzir(novo, termos) == ("Futebol", "Gols", [])
    assert D.montar(novo, termos, dicionario.descricao_perna) == (
        "Austria (Women) Over 2.5 Gols 75min [Austria (Women) v Kosovo (Women)]", [])
    # os estilos de minuto que a IA escreveu na Megapari (semente_log 17) são uma forma só
    for v in ("{time} {ou} Gols {n3}min", "{time} - {ou} Gols {n3}º Minuto",
              "{time} {ou} Gols {n3} Min", "{time} - {ou} Gols ({n3} min)",
              "{time} {ou} Gols até {n3}'", "{time} {ou} Gols (até Min {n3})",
              "{time} {ou} Gols até o {n3}º Minuto", "{time} {ou} Gols In {n3} Minute",
              "{time} {ou} Gols no {n3}º Minuto", "{time} - {ou} Gols {n3} Minutos",
              "{time} {ou} Gols Primeiros {n3} Minutos"):
        assert D.canonico(v) == "{time} {ou} Gols {n3}min", v


def test_d29_a_ordem_das_regras():
    """D29: a. total puro sem objeto; b. a palavra do Master; c. o mercado escrito vence o time
    sozinho; d. estilo (já no agrupamento); e. a mais votada, para a revisão."""
    dec = D.decidir
    # a. total puro: só `{ou}`, mesmo com o objeto em maioria
    assert dec("basketball | total. com prorrogação", {"{ou} Pontos": 4, "{ou}": 1}) == ("{ou}", "a")
    assert dec("mixed martial arts | total", {"{ou} Rounds": 3, "{ou} Total": 1}) == ("{ou}", "a")
    assert dec("hóquei no gelo | total (incluindo prolongamento e penalties)",
               {"{ou} Gols": 6, "{ou} Total": 1}) == ("{ou}", "a")
    # … e só no total PURO (com objeto no mercado não é a)
    assert dec("football | shots towards the goal total ({n})",
               {"{ou} Chutes no Gol": 6, "{ou} Chutes": 4})[1] != "a"
    # b. a palavra do Master vence a que não é dele (mesmo em minoria)
    assert dec("baseball | total hits ({n})", {"{ou} Hits": 3, "{ou} Corridas": 1})         == ("{ou} Corridas", "b")
    assert dec("baseball | most hits - team 2", {"{time} - Most Hits": 2, "{time} - Mais Hits": 1})         == ("{time} - Mais Hits", "b")
    # … só entre formas do mesmo esqueleto: a que OMITE o minuto (1 voto, todas as palavras do
    # Master) não derruba as 63 que o escrevem (Megapari, 14/10; foi a 1ª versão desta regra)
    k = "football | team 1 total {n} in {n} minute"
    assert dec(k, {"{time} {ou} Gols {n3}º Minuto": 19, "{time} - {ou} Gols {n3}min": 44,
                   "{time} {ou} Gols": 1, "{time} {ou} Gols {n1}º Tempo": 1})[0]         == "{time} - {ou} Gols {n3}min"                 # a variante mais votada, no estilo único
    # c. o mercado escrito vence o time sozinho; `VFL` não é mercado (não decide)
    assert dec("football | ambas as equipes vão marcar", {"{ent}": 3, "Ambas Marcam - {ent}": 1})         == ("Ambas Marcam - {ent}", "c")
    assert dec("baseball | most hits - team 2", {"{time} - Most Hits": 2, "{time}": 1})         == ("{time} - Most Hits", "c")
    assert dec("football | escanteios. vencedor", {"{ent}": 1, "VFL {ent}": 1})[1] == "e-empate"
    # d. o estilo (` - `, minuto, `Ressaltos`/`Rebounds`, `PRA`) é um voto só
    assert dec("basketball | {jogador}. ressaltos. com prorrogação",
               {"{jogador} - {ou} Rebotes": 5, "{jogador} - {ou} Rebounds": 4,
                "{jogador} - {ou} Ressaltos": 14}) == ("{jogador} - {ou} Rebotes", "unico")
    assert D.estilo("{jogador} - {ou} PRA") == D.estilo("{jogador} - {ou} Pontos+Rebotes+Assistências")         == "{jogador} - {ou} Pontos + Assistências + Rebotes"
    # D31 (s417): `Rebotes + Assistências` e `Pontos + Rebotes`, em qualquer ordem e grafia
    assert D.estilo("{ent} - {ou} Rebotes+Assistências") == "{ent} - {ou} Rebotes + Assistências"
    assert D.estilo("{jogador} - {ou} Assists + Rebounds") == "{jogador} - {ou} Rebotes + Assistências"
    assert D.estilo("{jogador} - {ou} Rebotes + Pontos") == "{jogador} - {ou} Pontos + Rebotes"
    assert D.estilo("{jogador} - {ou} Points+Ressaltos") == "{jogador} - {ou} Pontos + Rebotes"
    # combinação que o Feca não decidiu fica como veio (só a grafia)
    assert D.estilo("{ent} - {ou} Rebotes+Rebotes") == "{ent} - {ou} Rebotes+Rebotes"
    # e. empate que nenhuma regra decide: a mais votada, para a revisão
    assert dec("baseball | total hits ({n})", {"{ou} Hits": 1, "{ou} Rebatidas": 2})         == ("{ou} Rebatidas", "e")


# ── s415 (T1): o jogador fora da chave ───────────────────────────────────────────────────

_DEX_JOGO = "BC Dubai vs Crvena Zvezda"


def _dex(mercado, selecao, codigo):
    return {"tipo": "simples", "codigo": codigo,
            "pernas": [_p("basketball", _DEX_JOGO, mercado, selecao)]}


def _semente(pares, casa="DEXSPORT"):
    """A semente de verdade (`dicionario.votar`) e os termos da casa, como o `carregar`."""
    unanimes, contraditos, _ = dicionario.votar(pares)
    termos = {(t, k): v for (c, t, k), (v, _) in unanimes.items() if c in ("*", casa)}
    return termos, contraditos


def test_dois_jogadores_no_mesmo_mercado_o_primeiro_ensina_o_segundo_sai_pela_ficha():
    """DEX (13/10): `basketball | alec peters. ressaltos. com prorrogação` era uma chave POR
    jogador, e todo jogador novo ia para a IA. O primeiro ensina; o segundo, que a semente
    nunca viu, sai pela Ficha: esporte, categoria e descrição, sem IA."""
    ensina = _dex("Dwayne Bacon. Ressaltos. Com prorrogação", "Menos 3.5", "a1")
    confere = _dex("Alec Peters. Ressaltos. Com prorrogação", "Mais 5.5", "a2")
    termos, _ = _semente([("DEXSPORT", ensina, "Basquete", "Player Props",
                           "Dwayne Bacon - Under 3.5 Rebotes [BC Dubai v Crvena Zvezda]")])
    assert termos[("descricao", "basketball | {jogador}. ressaltos. com prorrogação")] \
        == "{jogador} - {ou} Rebotes"
    assert ("descricao", D.chave(confere["pernas"][0])) not in termos   # a do 2º não existe
    assert dicionario.traduzir(confere, termos) == ("Basquete", "Player Props", [])
    assert D.montar(confere, termos, dicionario.descricao_perna) == (
        "Alec Peters - Over 5.5 Rebotes [BC Dubai v Crvena Zvezda]", [])


def test_d27_ressaltos_rebotes_e_rebounds_sao_um_mercado_so():
    """D27 (s416): `Ressaltos`, `Rebotes` e `Rebounds` = `Rebotes`. Na s415 a chave de qualquer
    jogador ficava contradita e o jogador novo ia para a IA; agora sai pela Ficha. A chave do
    próprio jogador, com o nome, só vale quando é do Feca (a semente não vota mais nela)."""
    a, b = (_dex(f"{n}. Ressaltos. Com prorrogação", "Menos 3.5", n) for n in ("Joel Parra",
                                                                                 "Moses Wright"))
    termos, contra = _semente([
        ("DEXSPORT", a, "Basquete", "Player Props", "Joel Parra - Under 3.5 Rebotes [BC Dubai v Crvena Zvezda]"),
        ("DEXSPORT", b, "Basquete", "Player Props", "Moses Wright - Under 3.5 Ressaltos [BC Dubai v Crvena Zvezda]")])
    assert contra == {}
    assert ("descricao", "basketball | joel parra. ressaltos. com prorrogação") not in termos
    novo = _dex("Zach LeDay. Ressaltos. Com prorrogação", "Mais 4.5", "y")
    assert D.montar(novo, termos) == ("Zach LeDay - Over 4.5 Rebotes [BC Dubai v Crvena Zvezda]", [])
    # a correção do Feca para UM jogador vence a de qualquer jogador? Não: a de qualquer um vem
    # primeiro (é a regra do mercado); a do jogador só entra sem ela
    so_dele = {("descricao", "basketball | zach leday. ressaltos. com prorrogação"): "{ou} X"}
    assert D.montar(novo, so_dele)[0] == "Over 4.5 X [BC Dubai v Crvena Zvezda]"
    assert D.montar(novo, {**so_dele, **termos})[0] == \
        "Zach LeDay - Over 4.5 Rebotes [BC Dubai v Crvena Zvezda]"


def test_jogador_nao_e_palavra_de_mercado_nem_time():
    """`_jogador`: duas palavras ou mais com maiúscula no começo do mercado, antes de `. ` ou de
    `Total`. Mercado (`Match Winner`, `Double Chance. 1st Half`) e time do jogo não são jogador."""
    J = D._jogador
    assert J("Alec Peters. Ressaltos. Com prorrogação") == "Alec Peters"
    assert J("Jerian Grant Total de pontos. Com prorrogação") == "Jerian Grant"
    assert J("Kyle Pitts Sr. Total receções") == "Kyle Pitts Sr."
    assert J("Luca Cagnoni total de remates à baliza (incl. prolongamento)") == "Luca Cagnoni"
    assert J("Escanteios Anderlecht total") == "" and J("Corners Manchester City total") == ""
    assert J("Sander van Ockenburg. 180s") == "Sander van Ockenburg"
    for m in ("Match Winner", "Double Chance. 1st Half", "Handicap. Com prorrogação",
              "Total. 1ª metade", "Corners. Double chance", "Ambas as equipes vão marcar"):
        assert J(m) == "", m
    # s416: o LADO do jogo não é jogador (MyStake: `Time de Fora total de escanteios` virava
    # `{jogador} total de escanteios`, juntando o mercado da casa e o de fora)
    for m in ("Time de Fora total de escanteios", "Time de Casa total de cartões",
              "Home Team total corners", "Away Team total cards"):
        assert J(m) == "", m
    assert J("Kaspiy Aktau total. 1-st half", ("Kaspiy Aktau", "Oulu")) == ""
    assert J("Kaspiy Aktau. Escanteios", ("Kaspiy Aktau", "Oulu")) == ""        # time do jogo
    # a chave de categoria troca o jogador também
    f = _dex("Alec Peters. Ressaltos. Com prorrogação", "Menos 3.5", "z")
    assert ("categoria", "{jogador}. ressaltos. com prorrogação") in dicionario.chaves(f)


def test_jogador_depois_do_subjogo_da_megapari():
    """s416: na Megapari o jogo é `Players' stats A - Players' stats B` e o prefixo entra no
    mercado efetivo (`players' stats Breanna Stewart total assists`): o jogador vira
    `{jogador}` também no meio da chave, e não só no começo."""
    p = _p("Basketball", "Players' stats New York Liberty (Women) - Players' stats Atlanta Dream "
           "(Women) (Including Overtime)", "Breanna Stewart Total Assists Over 3.5")
    assert D.chave(p, jogador=True) == "basketball | players' stats {jogador} total assists {n}"
    v = D.aprender(p, "Breanna Stewart - Over 3.5 Assistências [New York Liberty (Women) v "
                      "Atlanta Dream (Women) (Including Overtime)]")
    assert v == "{jogador} - {ou} Assistências"


def test_vencedor_quarto_e_o_gemeo_do_winner_quarter():
    """D27 (s416): `Vencedor. Quarto N` (DEX em português) segue o que o Feca decidiu para
    `Winner. Quarter N`: ML, descrição `Time X - NQ [A v B]`."""
    for merc in ("Winner. Quarter 1", "Vencedor. Quarto 1"):
        p = _p("basketball", "BC Dubai vs Crvena Zvezda", merc, "BC Dubai")
        assert dicionario.descricao_perna(p) == "BC Dubai - 1Q [BC Dubai v Crvena Zvezda]", merc


def test_selecao_com_o_time_do_jogo_vira_ent_na_chave_de_categoria():
    """`resultado da partida | ng ka long angus` era um termo por jogador (T1)."""
    ev = "Ng Ka Long Angus vs Lee Zii Jia"
    assert dicionario.sel_chave("Ng Ka Long Angus", ev) == "{ent}"
    assert dicionario.sel_chave("Lee Zii Jia", ev) == "{ent}"
    assert dicionario.sel_chave("Roma ou empate", "Roma vs Lazio") == "{ent} ou empate"
    assert dicionario.sel_chave("Peristeri (+6)", "Peristeri vs AEK") == "{ent} (+{n})"
    assert dicionario.sel_chave("1", ev) == "1" and dicionario.sel_chave("X", ev) == "x"
    assert dicionario.sel_chave("Over 2.5", ev) == "over {n}"


def test_handicap_da_1xbet_lado_e_sinal_sao_o_mesmo_mercado():
    """Megapari (T1): `Handicap 1 (-1.5)`, `Handicap 1 (1.5)` e `Handicap 2 (2.5)` são UM
    mercado; o lado vira o `{time}` e o sinal com a linha vira o `{hc}`."""
    jogo = "Lakers - Celtics"
    ps = [_p("Basketball", jogo, m) for m in ("Handicap 1 (-1.5)", "Handicap 1 (1.5)",
                                               "Handicap 2 (2.5)", "Handicap 2 (-3)")]
    assert {D.chave(p) for p in ps} == {"basketball | handicap {hc}"}
    termos = dict(_aprende_termos(ps[0], "Lakers -1.5 [Lakers v Celtics]"))
    assert D.montar({"pernas": [ps[2]]}, termos)[0] == "Celtics +2.5 [Lakers v Celtics]"
    assert D.montar({"pernas": [ps[3]]}, termos)[0] == "Celtics -3 [Lakers v Celtics]"
    # a linha do mercado tem de chegar à descrição
    assert D.montar({"pernas": [ps[2]]}, {("descricao", "basketball | handicap {hc}"): "{time}"}) \
        == (None, ["basketball | handicap {hc}"])
    # `Individual Total 2` diz QUAL time: vira `{time}` (a IA votava `{t1}` contra `{t2}`)
    it = _p("Football", "Lakers - Celtics", "Individual Total 2 Over (0.5)")
    assert D.decompor(it)["time"] == "Celtics"
    assert _aprende(it, "Celtics Over 0.5 Gols [Lakers v Celtics]") == \
        [("football | individual total 2 ({n})", "{time} {ou} Gols")]
    # a Megapari escreve `Handiсap` com o `с` cirílico
    assert D.chave(_p("Esports", "A - B", "Handiсap 2 (1.5) Rounds")) == "esports | handicap {hc} rounds"


def _aprende_termos(p, ia):
    return {("descricao", k): v for k, v in _aprende(p, ia)}


def test_handicap_positivo_sem_sinal_da_1win():
    """s416: a 1win escreve o handicap positivo sem sinal (`FC Slavia Mozyr 1.5`, real, 13/10).
    A Ficha lia o nome com o número junto e descrevia `FC Slavia Mozyr 1.5`; a IA escreveu
    `+1.5`. Só em mercado de handicap: fora dele o número é parte do nome. Mutação H1 (sem o
    ramo): detectada."""
    p = _p("Futebol", "Din Minsk - FC Slavia Mozyr", "Handicap", "FC Slavia Mozyr 1.5")
    d = D.decompor(p)
    assert (d["ent"], d["hc"]) == ("FC Slavia Mozyr", "+1.5")
    assert D.aprender(p, "FC Slavia Mozyr +1.5 [Din Minsk v FC Slavia Mozyr]") == "{ent} {hc}"
    assert D.montar_perna(p, "{ent} {hc}") == "FC Slavia Mozyr +1.5 [Din Minsk v FC Slavia Mozyr]"
    assert D.decompor(_p("Futebol", "A - B", "Handicap", "B 0"))["hc"] == "0"
    assert D.decompor(_p("Futebol", "A - B", "Handicap", "B -1.5"))["hc"] == "-1.5"
    assert D.decompor(_p("Futebol", "A - B", "Vencedor", "Time 2"))["ent"] == "Time 2"


def test_total_puro_da_1win_sai_com_v_no_jogo():
    """s416: a forma própria do total puro (D24) só trocava `vs` por `v`; o jogo da 1win vem
    com ` - ` e a descrição saía `Over 3 [FK Atyrau - Fc Yelimai]` (real, 13/10). Mutação H2
    (volta o `_jogo_v` antigo): detectada."""
    p = _p("Futebol", "FK Atyrau - Fc Yelimai", "Total", "Acima De 3")
    assert dicionario.descricao_perna(p) == "Over 3 [FK Atyrau v Fc Yelimai]"
    p = _p("soccer", "A vs. B", "Total", "Under 2.5")
    assert dicionario.descricao_perna(p) == "Under 2.5 [A v B]"



# ── D40 (s438, Feca 01/11/2026): a perna sem par grava com o texto da casa ───────────────
# Mutações provadas: sem o `_limpo` (TAB e quebra chegam ao TSV) → texto_da_casa_limpo;
# colchete sem o `jogo` (fica `vs.`) → texto_da_casa_limpo; perna sem par derruba a múltipla
# inteira de novo → montar_com_texto_da_casa.

def test_texto_da_casa_limpo_e_no_formato_aprovado():
    p = _p("Futebol", "Vicenza  vs.\nPisa", "Total\tcantos", "Mais de\n11.5")
    assert D.texto_da_casa(p) == "Total cantos - Mais de 11.5 [Vicenza v Pisa]"
    assert "\t" not in D.texto_da_casa(p) and "\n" not in D.texto_da_casa(p)
    assert D.texto_da_casa(_p("Futebol", "A vs B", "Total acima de (2.5)", None)) == \
        "Total acima de (2.5) [A v B]"                       # 1xBet: a seleção mora no mercado
    assert D.texto_da_casa(_p("F1", "Corrida", "Winner", "Norris, Lando")) == "Winner - Norris, Lando"
    assert D.texto_da_casa(_p("F", "A vs B", "", "")) is None


def test_montar_com_texto_da_casa_so_na_perna_sem_par():
    termos = {("descricao", "futebol | vencedor"): "{ent}"}
    a = _p("Futebol", "A vs B", "Vencedor", "A")
    b = _p("Futebol", "C vs D", "Mercado novo", "Sim")
    assert D.montar({"pernas": [a, b]}, termos) == (None, ["futebol | mercado novo"])
    assert D.montar({"pernas": [a, b]}, termos, texto_da_casa_se_faltar=True) == (
        "A [A v B] // Mercado novo - Sim [C v D]", ["futebol | mercado novo"])



# ── D42, commit 2 (s438): a leitura da descrição ──────────────────────────────────────────
# Exemplos reais da semana de 26/10 a 01/11 (replay sem banco), salvo onde dito. Replay contra o
# dicionário de produção: votos da IA 3.257 → 3.529; 46 apostas passam a ser cobertas; perdem a
# cobertura só 4, todas do E3 (`Sim [jogo]`, que não diz o mercado). Mutações provadas:
#   C2a. prefixo comum volta a ser cortado sempre           → prefixo_so_de_subjogo
#   C2b. sem o sufixo de período no time 2                  → sufixo_de_periodo_e_prorrogacao
#   C2c. a prorrogação volta a entrar na chave              → jogador_depois_do_subjogo_da_megapari
#   C2d. `_mesmo_jogo` sem ignorar a prorrogação            → jogador_depois_do_subjogo_da_megapari
#   C2e. prova da F1 volta a virar confronto                → prova_da_f1_nao_e_confronto
#   C2f. sem `más` no lado                                  → mas_e_lado
#   C2g. `Sim` sozinho volta a ensinar/montar               → sim_nao_sozinho_nao_e_descricao
#   C2h. sem o ordinal por extenso                          → ordinal_por_extenso
#   C2i. sem a chave antiga como 2ª tentativa (E4)          → ordinal_chave_antiga_segue_valendo
#   C2j. sem a linha asiática                               → linha_asiatica
#   C2k. sem o nome invertido de 2 palavras (E5)            → nome_invertido_sem_virgula
# Sem exemplo medido na semana (teste sintético): `más` (E3) e o nome invertido sem vírgula (E5).

def test_prefixo_so_de_subjogo():
    assert D._times("Los Angeles Lakers - Los Angeles Clippers")[:3] == \
        ("Los Angeles Lakers", "Los Angeles Clippers", "")
    assert D.jogo("FC Slavia Mozyr - FC Torpedo-BelAZ Zhodino") == \
        "FC Slavia Mozyr v FC Torpedo-BelAZ Zhodino"
    assert D._times("Cantos Monterrey - Cantos Pachuca")[:3] == ("Monterrey", "Pachuca", "Cantos")
    assert D._times("Cantos VfL Wolfsburg - Cantos VfL Osnabruck")[:3] == \
        ("VfL Wolfsburg", "VfL Osnabruck", "Cantos")
    assert D._times("Estatísticas dos jogadores Miami Heat - Estatísticas dos jogadores Dallas "
                    "Mavericks")[2] == "Estatísticas dos jogadores"


# c1.1 (Feca, 02/11/2026): pernas REAIS da Megapari (cru de produção, só SELECT). A estatística
# no nome do jogo entra na chave, separada da de gols; o começo comum que NÃO é estatística fica.
#   S1. sem `fouls` na lista                                → estatistica_do_jogo_entra_na_chave
#   S2. sem `shots towards the goal` (chutes totais)        → estatistica_do_jogo_entra_na_chave
#   S3. sem `offsides`                                      → estatistica_do_jogo_entra_na_chave
#   S4. sem `shots on target` (chutes no gol)               → estatistica_do_jogo_entra_na_chave
#   S5. prefixo comum cortado sempre (regra genérica)       → prefixo_so_de_subjogo e
#                                                             comeco_comum_que_nao_e_estatistica_fica
def test_estatistica_do_jogo_entra_na_chave():
    gols = _p("Football", "Le Mans - Toulouse", "Total Over (2.5)", None)
    faltas = _p("Football", "Fouls Le Mans - Fouls Toulouse", "Total Under (25.5)", None)
    chutes = _p("Football", "Shots Towards The Goal Le Mans - Shots Towards The Goal Toulouse",
                "Total Over (28.5)", None)
    no_gol = _p("Football", "Shots On Target Union Berlin - Shots On Target Borussia Dortmund",
                "Total Under (9.5)", None)
    imped = _p("Football", "Offsides Troyes AC - Offsides RC Lens", "Individual Total 1 Under (1.5)",
               None)
    ks = {D.chave(p) for p in (gols, faltas, chutes, no_gol)}
    assert len(ks) == 4, ks                                   # cada estatística na sua chave
    assert D.chave(gols) == "football | total ({n})"
    assert D.chave(faltas) == "football | fouls total ({n})"
    assert D.chave(chutes) == "football | shots towards the goal total ({n})"
    assert D.chave(no_gol) == "football | shots on target total ({n})"
    assert D.chave(imped) == "football | offsides individual total 1 ({n})"
    assert D.jogo(faltas["evento"]) == "Le Mans v Toulouse"   # o jogo da IA, e o pareamento acha
    assert D.jogo(imped["evento"]) == "Troyes AC v RC Lens"
    assert D.alinhar([faltas, chutes], "Under 25.5 Faltas [Le Mans v Toulouse] // Over 28.5 "
                     "Chutes [Le Mans v Toulouse]") == []     # mesmo jogo: segue sem par (de propósito)
    assert D.alinhar([imped, no_gol], "Troyes AC - Under 1.5 Impedimentos [Troyes AC v RC Lens] // "
                     "Under 9.5 Chutes no Gol [Union Berlin v Borussia Dortmund]") == \
        [(imped, "Troyes AC - Under 1.5 Impedimentos [Troyes AC v RC Lens]"),
         (no_gol, "Under 9.5 Chutes no Gol [Union Berlin v Borussia Dortmund]")]


def test_comeco_comum_que_nao_e_estatistica_fica():
    assert D.jogo("Los Angeles Rams - Los Angeles Chargers 1 Metade") == \
        "Los Angeles Rams v Los Angeles Chargers"
    assert D.jogo("Clube Atletico Paranaense - Clube Atletico Mineiro") == \
        "Clube Atletico Paranaense v Clube Atletico Mineiro"
    assert D.jogo("C.D. Municipal Limeno - C.D. Luis Angel Firpo 2nd half").startswith(
        "C.D. Municipal Limeno v C.D. Luis Angel Firpo")
    assert D.jogo("1. Heidenheim - 1. Kaiserslautern") == "1. Heidenheim v 1. Kaiserslautern"


# c1.1 (Feca, 02/11/2026): o prefixo só sai quando abre os DOIS lados do jogo.
#   S6. `and` → `or` no corte do `_times`                  → estatistica_so_nos_dois_lados
def test_estatistica_so_nos_dois_lados():
    assert D._times("Fouls Galatasaray - Fouls Barcelona")[:3] == \
        ("Galatasaray", "Barcelona", "Fouls")
    assert D._times("Breaks Team - Outro")[:3] == ("Breaks Team", "Outro", "")
    assert D._times("Outro - Breaks Team")[:3] == ("Outro", "Breaks Team", "")
    assert D._times("Breaks Team v Outro")[:3] == ("Breaks Team", "Outro", "")
    p = _p("Football", "Fouls Galatasaray - Barcelona", "Total Over (2.5)", None)
    assert D.chave(p) == "football | total ({n})"
    assert D.jogo(p["evento"]) == "Fouls Galatasaray v Barcelona"


# c3 (Feca, 02/11/2026): pernas REAIS (cru de produção, só SELECT). O período que a IA escreve
# (`1º Tempo`) não pode ser aprendido pelo índice do time nem pela linha do mercado.
#   T1. `_ocupados` vazio (sem trava)                       → periodo_nao_e_o_indice_nem_a_linha
#   T2. sem a linha entre parênteses (`(-1)`)               → periodo_nao_e_o_indice_nem_a_linha
#   T3. índice com `\b` (pega `Handicap 1-st half`)        → periodo_nao_e_o_indice_nem_a_linha
#   T4. trava em todo uso, não só no período                → uso_que_nao_e_periodo_segue_livre
# Não cobre: a semente inteira (o replay de 3.997 pares fica no DIARIO: 14 consertos, 0 pioras).
def test_periodo_nao_e_o_indice_nem_a_linha():
    hc = _p("Futebol", "Rigas Futbola skola - Grobina 1.ª parte", "Handicap 1 (-1)")
    assert D.aprender(hc, "Rigas Futbola skola -1 1ª Parte [Rigas Futbola skola v Grobina]") == \
        "{time} {hc} {n3}ª Parte"                     # antes: {n1}, o índice do time
    tot = _p("Futebol", "Kimberley De Mar Del Plata - Deportivo Rincon 1.ª parte",
             "Total individual 1 abaixo de (0.5)")
    assert D.aprender(tot, "Kimberley De Mar Del Plata Under 0.5 Gols 1º Tempo [Kimberley De Mar "
                      "Del Plata v Deportivo Rincon]") == "{time} {ou} Gols {n3}º Tempo"
    dex = _p("football", "Rapid Wien vs Hartberg", "Corners. Handicap 1-st half", "Rapid Wien -2.5")
    assert D.aprender(dex, "Rapid Wien -2.5 1º Tempo [Rapid Wien v Hartberg]") == \
        "{ent} {hc} {n1}º Tempo"                      # `1-st` é o tempo, não o time


def test_uso_que_nao_e_periodo_segue_livre():
    p = _p("Football", "Albania - San Marino", "Team 1 Total Over 3 In 75 Minute")
    assert D.aprender(p, "Albania v San Marino - Team 1 Total Over 3 In 75 Minute "
                      "[Albania v San Marino]") == "{time} v {t2} - Team {n1} Total {ou} In {n3} Minute"


def test_sufixo_de_periodo_e_prorrogacao():
    assert D._times("Green Bay Packers - Dallas Cowboys 2 Half") == \
        ("Green Bay Packers", "Dallas Cowboys", "", "2 Half")
    assert D._times("Jacksonville Jaguars - Houston Texans (Including Overtime)") == \
        ("Jacksonville Jaguars", "Houston Texans", "", "")
    assert D._times("San Francisco 49ers - Washington Commanders 1 Half")[3] == "1 Half"
    assert D._times("Atlanta Dream (Feminino) - Golden State Walkiries (Feminino)")[1] == \
        "Golden State Walkiries (Feminino)"
    p = _p("American Football", "Green Bay Packers - Dallas Cowboys 2 Half", "Handicap 2 (-0.5)",
           None)
    assert D.chave(p) == "american football | handicap {hc} {n} half"
    # c3: o tempo vem do `2 Half` ({n3}), não do `Handicap 2` do time (antes: {n1}, o defeito)
    assert D.aprender(p, "Dallas Cowboys -0.5 2º Tempo [Green Bay Packers v Dallas Cowboys]") == \
        "{time} {hc} {n3}º Tempo"


def test_prova_da_f1_nao_e_confronto():
    ev = "Mexican Grand Prix Practice 1 vs Winner"
    assert D.jogo(ev) == "Mexican Grand Prix Practice 1" and D._times(ev) == ("", "", "", "")
    p = _p("Formula 1", ev, "Winner", "Hadjar, Isack")
    assert D.aprender(p, "Hadjar, Isack [Mexican Grand Prix Practice 1]") == "{ent}"
    assert D.texto_da_casa(p) == "Winner - Hadjar, Isack [Mexican Grand Prix Practice 1]"


def test_mas_e_lado():
    assert D.decompor(_p("Futebol", "A vs B", "Total", "Más de 2.5"))["ou"] == "Over 2.5"


def test_sim_nao_sozinho_nao_e_descricao():
    p = _p("Futebol", "NK Carda vs NK Limbus Pekre", "Ambas as equipes marcam", "Sim")
    assert D.votos({"pernas": [p]}, "Sim [NK Carda v NK Limbus Pekre]") == []
    assert D.votos({"pernas": [p]}, "Ambas Marcam - Sim [NK Carda v NK Limbus Pekre]") == \
        [("futebol | ambas as equipes marcam", "Ambas Marcam - {ent}")]
    termos = {("descricao", "futebol | ambas as equipes marcam"): "{ent}"}
    assert D.montar({"pernas": [p]}, termos)[0] is None
    assert D.montar({"pernas": [p]}, termos, texto_da_casa_se_faltar=True)[0] == \
        "Ambas as equipes marcam - Sim [NK Carda v NK Limbus Pekre]"


def test_ordinal_por_extenso():
    assert D._ordinais("Primeiro set - total jogos") == "1 set - total jogos"
    assert D._ordinais("Quarto quarto - handicap (incl. prorrogação)") == \
        "4 quarto - handicap (incl. prorrogação)"
    assert D._ordinais("Quarto de final") == "Quarto de final"          # sem período depois
    p = _p("tennis", "Terence Atmane vs. Soonwoo Kwon", "Primeiro set - total jogos", "Menos de 9.5")
    assert D.aprender(p, "Under 9.5 Games 1º Set [Terence Atmane v Soonwoo Kwon]") == \
        "{ou} Games {n1}º Set"


def test_ordinal_chave_antiga_segue_valendo():
    """A chave aprendida antes do E4 (`primeiro quarto - total`) monta até a nova existir."""
    p = _p("sporttypeid 2", "Tortona vs. Cb San Pablo Burgos", "Primeiro quarto - total",
           "Mais de 41.5")
    antiga = {("descricao", "sporttypeid 2 | primeiro quarto - total"): "{ou} Pontos 1º Quarto"}
    assert D.montar({"pernas": [p]}, antiga)[0] == \
        "Over 41.5 Pontos 1º Quarto [Tortona v Cb San Pablo Burgos]"
    nova = {("descricao", "sporttypeid 2 | {n} quarto - total"): "{ou} Pontos {n1}º Quarto"}
    assert D.montar({"pernas": [p]}, nova)[0] == \
        "Over 41.5 Pontos 1º Quarto [Tortona v Cb San Pablo Burgos]"


def test_linha_asiatica():
    p = _p("Futebol", "GC Mascara - NA Hussein Dey", "Total Asiático", "Menos de 1.5/2")
    d = D.decompor(p)
    assert d["ou"] == "Under 1.75" and d["fieis"] == ["1.75"]
    assert D.aprender(p, "Under 1.75 Gols [GC Mascara v NA Hussein Dey]") == "{ou} Gols"


# s465 (4.0zr, 16/12/2026): a Oddsturbo manda a linha partida com VÍRGULA (`Mais de 2.5,3.0`), e o
# `_num` fazia `Over 2.5.3.0 Gols` (12 linhas de dezembro regravadas assim pela semente). Pela
# `MASTER_DESCRICAO §10.1.1` vira o quarto de linha. Mutações provadas:
#   L1. sem a regra da vírgula                              → linha_partida_com_virgula
#   L2. sem a trava da meia linha (`1.5,2.5` vira média)    → virgula_que_nao_e_linha_partida
#   L3. sem a trava de 3 números (lista partida ao meio)    → virgula_que_nao_e_linha_partida
#   L4. o sinal negativo se perde                           → linha_partida_com_virgula
#   L5. sem exigir ponto nos dois lados: INÓCUA. Decimal com vírgula sozinho (`2,5`, `1,5`)
#       não tem meia linha de distância entre as metades, e a trava L2 já o barra.
def test_linha_partida_com_virgula():
    p = _p("Futebol", "Leicester City - Sheffield Wednesday", "Linha Asiática (Gols)",
           "Mais de 2.5,3.0")
    d = D.decompor(p)
    assert d["ou"] == "Over 2.75" and d["fieis"] == ["2.75"]
    t = {("descricao", "futebol | linha asiática (gols)"): "{ou} Gols"}
    assert D.montar({"pernas": [p]}, t)[0] == "Over 2.75 Gols [Leicester City v Sheffield Wednesday]"
    assert D._asiatica("Menos de 0.5,1.0") == "Menos de 0.75"
    assert D._asiatica("Mais de 2.5, 3.0") == "Mais de 2.75"
    assert D._asiatica("-0.5,-1.0") == "-0.75"
    assert D._asiatica("0.0,-0.5") == "-0.25"
    assert D._asiatica("+0.0,+0.5") == "+0.25"


def test_virgula_que_nao_e_linha_partida():
    assert D._asiatica("Mais de 2,5") == "Mais de 2,5"            # decimal com vírgula
    assert D._asiatica("1.5,2.5") == "1.5,2.5"                    # uma linha inteira de distância
    assert D._asiatica("+0.5,-0.5") == "+0.5,-0.5"                # lados opostos
    assert D._asiatica("1.5, 2.0, 2.5") == "1.5, 2.0, 2.5"        # lista, não par
    assert D._asiatica("1.5,2.0,2.5") == "1.5,2.0,2.5"


# 4.0zr (01/01/2027): a grafia crua ainda nascia por dois caminhos fora do dicionário (472572 e
# 472610, Jogano). Mutações provadas:
#   L6. `texto_da_casa` sem a conversão                     → texto_da_casa_converte_linha_partida
#   L7. `texto_da_casa` com a regra da barra (`_asiatica`)  → texto_da_casa_nao_mexe_na_barra
#   L8. `parse_tsv` sem a conversão                         → descricao_da_ia_converte_linha_partida
#   L9. `parse_tsv` convertendo também sem código           → descricao_da_ia_sem_codigo_fica
# NÃO cobre: a tela da Extração mostra o texto da IA como veio; a conversão é ao salvar.
def test_texto_da_casa_converte_linha_partida():
    p = _p("Futebol", "Talaea El Gaish vs Ceramika Cleopatra", "Mais/Menos Asiático - 1º Período",
           "Menos de 0.5,1.0")
    assert D.texto_da_casa(p) == ("Mais/Menos Asiático - 1º Período - Menos de 0.75 "
                                  "[Talaea El Gaish v Ceramika Cleopatra]")


def test_texto_da_casa_nao_mexe_na_barra():
    p = _p("Futebol", "A vs B", "Intervalo/Final", "1/2")
    assert D.texto_da_casa(p) == "Intervalo/Final - 1/2 [A v B]"


def _linha_ia(codigo):
    return "\t".join(["27/12/2026", "Futebol", "", "Jogano", "C1", "Handicap Asiático",
                      "Al Arabi Doha 0.0,-0.5 1º Tempo [Al Arabi Doha v Lusail]", "100,00",
                      "1,90", "W", codigo])


def test_descricao_da_ia_converte_linha_partida():
    import repository
    r = repository.parse_tsv(_linha_ia("FK897U35"))[0]
    assert r["descricao"] == "Al Arabi Doha -0.25 1º Tempo [Al Arabi Doha v Lusail]"


def test_descricao_da_ia_sem_codigo_fica():
    import repository
    r = repository.parse_tsv(_linha_ia(""))[0]
    assert r["descricao"] == "Al Arabi Doha 0.0,-0.5 1º Tempo [Al Arabi Doha v Lusail]"


def test_nome_invertido_sem_virgula():
    assert "Vsevolod Kheresko" in D._variantes("Kheresko Vsevolod")
    assert D._achar("Vsevolod Kheresko - 1º Set", "Kheresko Vsevolod") == (0, len("Kheresko Vsevolod"))
    assert len(D._variantes("Jan Blazek Junior")) == 1                    # 3 palavras: não inverte



# ── D42, commit 3 (s438): o voto recusado não some ────────────────────────────────────────
# Mutações provadas: o motivo do `aprender` não chega às recusas → recusas_com_motivo; a perna
# sem trecho da IA não é registrada → recusas_com_motivo; o `votar` não repassa → votar_registra.

def test_recusas_com_motivo():
    a = _p("Futebol", "A vs B", "Total cantos", "Mais de 9.5")
    b = _p("Futebol", "C vs D", "Vencedor", "C")
    rec = []
    assert D.votos({"pernas": [a, b]}, "Over 9.5 Escanteios [X v Y] // C [C v D]", rec) == \
        [("futebol | vencedor", "{ent}")]
    assert rec == [("futebol | total cantos", "perna sem trecho da IA do mesmo jogo",
                    "Over 9.5 Escanteios [X v Y] // C [C v D]")]
    rec = []
    t = _p("Futebol", "Stjernen vs. Storhamar", "Stjernen total", "Over 1.5")
    D.votos({"pernas": [t]}, "Over 1.5 [Stjernen v Storhamar]", rec)
    assert rec[0][1] == "IA sem {time} (Stjernen)"
    rec = []
    q = _p("tennis", "A vs B", "Total jogos", "Menos de 9.5")
    D.votos({"pernas": [q]}, "Under 9.5 Games 1º Set [A v B]", rec)
    assert rec[0][1] == "número que sobrou (1)"
    rec = []
    s1 = _p("Futebol", "A vs B", "Ambas as equipes marcam", "Sim")
    D.votos({"pernas": [s1]}, "Sim [A v B]", rec)
    assert rec[0][1] == "seleção Sim/Não sozinha"


def test_votar_registra_valor_fora_do_master():
    f = {"tipo": "simples", "pernas": [_p("Futebol", "A vs B", "Mercado X", "1")]}
    rec = []
    dicionario.votar([("CASA", f, "Futebol", "Categoria Que Não Existe", "")], (), rec)
    assert ("CASA", "categoria", "mercado x", "valor da IA fora do Master",
            "Categoria Que Não Existe", None) in rec

# s485 (28/12/2026): termo da semente sem espaço entre as marcas. Mutação: sem o replace → vermelho.
def test_marcas_coladas_no_termo_nao_colam_o_time_na_linha():
    p = _p("Futebol", "Hunedoara x FC Botosani", "1º Tempo - Handicap Asiático", "Hunedoara 0.0,-0.5")
    assert D.montar_perna(p, "{ent}{hc} {n1}º Tempo") == \
        "Hunedoara -0.25 1º Tempo [Hunedoara v FC Botosani]"
