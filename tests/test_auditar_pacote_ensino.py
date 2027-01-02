"""`tools/auditar_pacote_ensino.py`: a 1ª leitura de um pacote de ensino de casa.

Pacote sintético no formato do `recon_casa.js::exportar()`. Confere as três saídas: dado pessoal
que escapou (exit 2), pista de plataforma e onde está o histórico com os estados distintos.

Não cobre: pacote real (nenhum chegou ainda), CPF sem pontuação (de propósito: 11 dígitos
soltos são id de bilhete em várias casas, e o alarme falso cansaria quem lê).

Mutação (02/12/2026): 8 aplicadas, 8 detectadas. Rascunho do recon (04/12/2026): 6 aplicadas,
6 detectadas (o corte da odd com decimal, o do campo que vale 1, o real antes do potencial, o
cursor, o código numérico e a contagem de múltipla). Na 1ª rodada a dos estados repetidos
escapou: o dado não repetia status nenhum, e aí "distinto" e "todos" davam o mesmo. Daí o K4.
"""
import copy
import importlib.util
from pathlib import Path

import pytest

# Import pelo CAMINHO, sem pôr `tools/` no sys.path da sessão inteira de testes.
_spec = importlib.util.spec_from_file_location(
    "auditar_pacote_ensino", Path(__file__).resolve().parent.parent / "tools" / "auditar_pacote_ensino.py")
ap = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ap)

LIMPO = {
    "meta": {"host": "oddsturbo.com", "gerado": "2026-12-02T15:00:00Z"},
    "capturas": [
        {"n": 1, "metodo": "GET", "path": "/api/conta/apostas", "url": "https://oddsturbo.com/api/conta/apostas",
         "params": {"aba": "resolvidas", "page": "1"},
         "headers": {"authorization": "<REDIGIDO · 120 chars>", "accept": "application/json"},
         "resposta": {"temMais": False, "bilhetes": [
             {"code": "JLV7SD36", "status": "ganha", "valor": 10, "total_odds": 2.1, "selecoes": [{"x": 1}]},
             {"code": "K2", "status": "perdida", "valor": 5, "total_odds": 1.8, "selecoes": []},
             {"code": "K3", "status": "aberta", "valor": 7, "total_odds": 3.0, "selecoes": []},
             {"code": "K4", "status": "ganha", "valor": 4, "total_odds": 1.5, "selecoes": []},
         ]}},
        {"n": 2, "metodo": "GET", "path": "/api/versao", "url": "https://oddsturbo.com/api/versao",
         "headers": {}, "resposta": {"versao": "1.2"}},
    ],
}


def _copia():
    import copy
    return copy.deepcopy(LIMPO)


def test_pacote_limpo_sai_com_zero_e_acha_o_historico():
    texto, codigo = ap.relatorio(_copia())
    assert codigo == 0
    (h, *_) = ap.historicos(_copia())
    assert h["rota"] == "/api/conta/apostas" and h["onde"] == "$.bilhetes" and h["itens"] == 4
    assert h["estados"]["status"] == ["ganha", "perdida", "aberta"]
    assert h["params"] == ["aba", "page"]
    assert "nenhuma conhecida" in texto


def test_lista_sem_cara_de_bilhete_nao_e_historico():
    p = _copia()
    p["capturas"][0]["resposta"] = {"banners": [{"img": "a.png", "link": "/x"}]}
    assert ap.historicos(p) == []


@pytest.mark.parametrize("valor,nome", [
    ("123.456.789-00", "CPF"),
    ("fulano@gmail.com", "e-mail"),
    ("(11) 91234-5678", "telefone"),
    ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abc", "token JWT"),
    ("Bearer abcdef123456", "Bearer"),
])
def test_dado_pessoal_no_corpo_acende_e_sai_com_2(valor, nome):
    p = _copia()
    p["capturas"][0]["resposta"]["bilhetes"][0]["obs"] = valor
    achados = ap.vazamentos(p)
    assert any(nome in a and "bilhetes[0].obs" in a for a in achados), achados
    assert ap.relatorio(p)[1] == 2


def test_dado_da_conta_na_tela_em_texto_acende_e_redigido_nao():
    # Pacote #17 (Betako, 02/01/2027): tela do Next.js em texto. Valor FALSO abaixo.
    p = _copia()
    p["capturas"][1]["resposta"] = '["$","span",null,{"data-user-balance":true,"children":"987,65"}]'
    assert ap.vazamentos(p) == ["captura 2: dado da conta na tela em resposta"]
    assert ap.relatorio(p)[1] == 2
    p["capturas"][1]["resposta"] = '["$","span",null,{"data-user-balance":true,"children":"<REDIGIDO>"}]'
    assert ap.vazamentos(p) == []


def test_header_de_credencial_com_valor_acende():
    p = _copia()
    p["capturas"][0]["headers"]["authorization"] = "abc123"
    assert ap.vazamentos(p) == ["captura 1: header authorization com valor"]


def test_header_redigido_nao_acende():
    assert ap.vazamentos(_copia()) == []


def test_token_na_url_acende_e_redigido_nao():
    # Pacote #8 (Jack, 13/12/2026): o `authToken` do canal do CRM chegou inteiro na URL.
    # Valor FALSO abaixo, só com a forma (uuid).
    p = _copia()
    p["capturas"][1]["url"] = ("https://crm.exemplo/api-exposer/external/pusher/casa"
                               "?authToken=00000000-1111-2222-3333-444444444444")
    assert ap.vazamentos(p) == ["captura 2: token na URL em url"]
    assert ap.relatorio(p)[1] == 2
    p["capturas"][1]["url"] = "https://crm.exemplo/pusher/casa?authToken=%3CREDIGIDO%3E&page=2"
    assert ap.vazamentos(p) == []


@pytest.mark.parametrize("url,plat", [
    ("https://sb2bethistory-gateway-altenar2.biahosted.com/api/x", "Altenar"),
    ("https://api.sptpub.com/history", "BetBy"),
    ("https://eu1.offering-api.kambicdn.com/x", "Kambi"),
    ("https://tivo.bet.br/api/game/p/messagetosport", "BetConstruct"),
])
def test_pista_de_plataforma(url, plat):
    p = _copia()
    p["capturas"][1]["url"] = url
    assert ap.plataformas(p) == {plat: 1}


# ── 4. rascunho do recon (s473) ─────────────────────────────────────────────────────
# Molde da Chute da Sorte (pacote #2): cursor `antes=<id do último>`, fim em `next: null`,
# retorno real (0 na perdida, null na aberta) e potencial que fecha em todos. `linhas` vale 1
# em todos e `selecoes` é contagem inteira: nenhum dos dois pode virar "odd".
def _slip(i, code, result, stake, odd, payout):
    return {"id": i, "code": code, "result": result, "stake": stake, "priceFinal": odd,
            "payout": payout, "payoutPotential": round(stake * odd, 2), "linhas": 1, "selecoes": 3,
            "groups": [{"legs": [{"x": 1}]}]}


PAGINADO = {
    "meta": {"host": "br-chutedasorte.com"},
    "capturas": [
        {"n": 1, "metodo": "GET", "path": "/api/my-slips", "params": {"filtro": "todos"},
         "resposta": {"next": 102, "items": [
             _slip(104, "AAA11111", "won", 310, 2.81, 871.1),
             _slip(103, "BBB22222", "open", 800, 1.81, None),
             _slip(102, "CCC33333", "lost", 240, 2.98, 0)]}},
        {"n": 2, "metodo": "GET", "path": "/api/my-slips", "params": {"filtro": "todos", "antes": "102"},
         "resposta": {"next": None, "items": [
             _slip(101, "DDD44444", "won", 600, 2.0, 1200),
             dict(_slip(100, "EEE55555", "lost", 75, 3.47, 0), groups=[{"legs": [{"x": 1}, {"x": 2}]}])]}},
    ],
}


def test_rascunho_acha_cursor_e_fim():
    r = ap.rascunho(PAGINADO)
    assert r["rota"] == "/api/my-slips" and r["itens"] == 5
    assert r["paginacao"] == {"fim": ["next"], "cursor": ["antes"], "params": ["antes", "filtro"]}


def test_rascunho_dinheiro_real_antes_do_potencial_e_sem_contagem():
    din = ap.rascunho(PAGINADO)["dinheiro"]
    assert din[0][:2] == ("stake", "payout") and din[0][2] == "priceFinal"
    assert din[0][3:] == (2, "real")              # as duas ganhas; perdida e aberta não provam
    assert ("stake", "payoutPotential", "priceFinal", 5, "potencial") in din
    assert not any("selecoes" in t[:3] or "linhas" in t[:3] for t in din)
    assert len({(t[1], frozenset((t[0], t[2]))) for t in din}) == len(din)   # sem o trio comutado


def test_rascunho_codigos_e_multipla():
    r = ap.rascunho(PAGINADO)
    assert r["codigos"]["texto"] == ["code (ex. AAA11111)"]
    assert "id (ex. 104)" in r["codigos"]["numero"]
    assert r["multiplas"] == 1


def test_relatorio_traz_o_rascunho():
    texto, codigo = ap.relatorio(copy.deepcopy(PAGINADO))
    assert codigo == 0
    assert "## 4. Rascunho do recon" in texto
    assert "cursor ['antes']" in texto and "payout = stake × priceFinal fecha em 2 item(ns) (retorno real)" in texto
