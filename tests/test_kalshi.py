"""Kalshi (s435) — o coletor traduz a conta pela API, sem IA.

Fixture: a aposta REAL do recon de 30/10/2026 (conta do Feca), recortada aos campos
que o coletor lê. É um combo de mesmo jogo, perdido: 231,74 cotas a US$ 0,081 + taxa
US$ 1,20756. O golden do `casas/CASA_KALSHI.md §15` sai daqui.

O que NÃO cobre (sem amostra): o formato de `revenue` numa vitória, venda antes de
liquidar além de "fica fora do lote", mercado anulado/escalar além de "levanta", o
histórico arquivado (`/historical/positions`) e a Caixa. A rede HTTP é dublada por
`httpx.MockTransport`: a assinatura é conferida contra a chave pública, mas nunca contra
a Kalshi de verdade.

Mutação: 13 aplicadas em 30/10/2026, 12 detectadas. A que escapa é INÓCUA: tirar o
`_normalizar_pem` não quebra nada porque a `cryptography` 48 já aceita sozinha as quatro
formas de colar (uma linha, a quebra da tela da Kalshi, recuo, `\\r\\n`). Ele fica pela
faixa do `requirements.txt` (a partir da 42, não medida).

s482 (mercado que o live não serve): 5 mutações em 21/12/2026, 5 detectadas (sem
isolamento, sem desvio ao arquivo, isolar qualquer erro, aceitar arquivo vazio, 404 como
erro genérico). NÃO cobre o formato real de `/historical/markets/{ticker}`.
"""
import asyncio
import base64
import json

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

import kalshi

ORDEM = "01a18a7b-b308-7092-9090-73f505ebce19"
TICKER = "KXMVECROSSCATEGORY-S20265YRLKBHJASBWFORV-P3OK25B7M"

FILL = {
    "action": "buy", "count_fp": "231.74", "created_time": "2026-10-30T01:45:25.391108Z",
    "fee_cost": "1.207560", "fill_id": "0727a395-7f29-ba7a-c643-bf29430792c2",
    "market_ticker": TICKER, "no_price_dollars": "0.9190", "order_id": ORDEM,
    "side": "yes", "ticker": TICKER, "yes_price_dollars": "0.0810",
}
SETTLEMENT = {"ticker": TICKER, "market_result": "no", "revenue": 0,
              "settled_time": "2026-10-30T04:27:23.6105Z", "yes_count_fp": "231.74"}


def _ordem(**kw):
    ordens, _ = kalshi.agrupar_ordens([{**FILL, **kw}])
    return ordens[ORDEM]


# ── Ordem, stake e taxa ──────────────────────────────────────────────────────

def test_stake_e_custo_mais_taxa_da_ordem_real():
    o = _ordem()
    assert o["cotas"] == pytest.approx(231.74)
    assert o["custo"] == pytest.approx(18.77094)
    assert o["taxa"] == pytest.approx(1.20756)
    assert o["custo"] + o["taxa"] == pytest.approx(19.9785)


def test_lado_no_usa_o_preco_do_no():
    o = _ordem(side="no")
    assert o["custo"] == pytest.approx(231.74 * 0.919)


def test_fills_da_mesma_ordem_somam_e_fill_repetido_conta_uma_vez():
    f2 = {**FILL, "fill_id": "outro", "count_fp": "10", "fee_cost": "0.05"}
    ordens, _ = kalshi.agrupar_ordens([FILL, f2, FILL])   # FILL repetido: live + arquivado
    o = ordens[ORDEM]
    assert o["cotas"] == pytest.approx(241.74)
    assert o["taxa"] == pytest.approx(1.25756)


def test_venda_tira_o_mercado_inteiro_do_lote():
    venda = {**FILL, "fill_id": "v1", "order_id": "outra", "action": "sell"}
    ordens, vendas = kalshi.agrupar_ordens([FILL, venda])
    assert ordens == {}
    assert vendas == [TICKER]


# ── Resultado pelo dinheiro ──────────────────────────────────────────────────

def test_combo_perdido_e_L_com_odd_cotas_sobre_stake():
    res, odd = kalshi.liquidacao(_ordem(), SETTLEMENT)
    assert res == "L"
    assert odd == pytest.approx(231.74 / 19.9785)          # 11,5995, não o 12,35 da tela


def test_lado_certo_e_W_com_odd_retorno_sobre_stake():
    res, odd = kalshi.liquidacao(_ordem(), {**SETTLEMENT, "market_result": "yes"})
    assert res == "W"
    assert odd == pytest.approx(231.74 / 19.9785)


def test_retorno_igual_a_stake_e_V():
    # 10 cotas a US$ 0,99 + US$ 0,10 de taxa = US$ 10,00; acertou → retorno US$ 10,00
    o = _ordem(count_fp="10", yes_price_dollars="0.99", fee_cost="0.10")
    res, _ = kalshi.liquidacao(o, {**SETTLEMENT, "market_result": "yes"})
    assert res == "V"


def test_sem_liquidacao_e_aberta():
    assert kalshi.liquidacao(_ordem(), None) is None


def test_liquidacao_nao_medida_levanta_em_vez_de_chutar():
    with pytest.raises(kalshi.KalshiErro):
        kalshi.liquidacao(_ordem(), {**SETTLEMENT, "market_result": "void"})


# ── Data, esporte, descrição ─────────────────────────────────────────────────

def test_data_e_a_do_jogo_pelo_ticker_nao_a_da_liquidacao():
    assert kalshi.data_do_ticker("KXNBA2D-26OCT29MEMPOR") == "2026-10-29"
    assert kalshi._iso_brt(SETTLEMENT["settled_time"]) == "2026-10-30"   # o dia seguinte
    assert kalshi.data_do_ticker("KXMVECROSSCATEGORY-S20265YRLKBHJASBWFORV") == ""


NBA = {"tags": ["Basketball"]}


def test_esporte_mesmo_jogo_fica_com_o_esporte():
    evs = ["KXNBA2D-26OCT29MEMPOR", "KXNBAAST-26OCT29MEMPOR"]
    assert kalshi.esporte_e_jogo([NBA, NBA], evs) == "Basquete"


def test_esporte_tres_jogos_ou_dois_esportes_e_multiplos():
    tres = ["KXNBA2D-26OCT29MEMPOR", "KXNBA2D-26OCT29LALBOS", "KXNBA2D-26OCT29NYKMIA"]
    assert kalshi.esporte_e_jogo([NBA] * 3, tres) == "Múltiplos"
    kalshi.ESPORTE_POR_TAG["Soccer"] = "Futebol"
    try:
        assert kalshi.esporte_e_jogo([NBA, {"tags": ["Soccer"]}],
                                     ["KXNBA2D-26OCT29MEMPOR", "KXEPL-26OCT29ARSCHE"]) == "Múltiplos"
    finally:
        del kalshi.ESPORTE_POR_TAG["Soccer"]


def test_tag_desconhecida_e_outro():
    assert kalshi.esporte_e_jogo([{"tags": ["Politics"]}], ["KXFED-26DEC"]) == "Outro"


def test_lado_no_na_descricao():
    assert kalshi.descricao_perna({"title": "Ja Morant: 10+ assists"}, "no") == "Não: Ja Morant: 10+ assists"


def test_golden_da_linha():
    o = _ordem()
    res, odd = kalshi.liquidacao(o, SETTLEMENT)
    r = kalshi.montar_linha(o, "Feca [Eu]", esporte="Basquete", aposta="Múltipla",
                            descricao="d", iso="2026-10-29", cotacao=5.3744,
                            resultado=res, odd=odd)
    assert r["data"] == "29/10/2026"
    assert r["stake_orig"] == 19.98 and r["moeda"] == "USD"
    assert r["stake"] == "107,37"                      # 19,9785 × 5,3744
    assert r["taxa_orig"] == pytest.approx(1.20756)    # informação: já dentro da stake
    assert r["odd"].startswith("11,5994")
    assert r["codigo_bilhete"] == ORDEM and r["casa"] == "Kalshi"


# ── Chave: formato, assinatura e escopo ──────────────────────────────────────

def _par():
    priv = ed25519.Ed25519PrivateKey.generate()
    pem = priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).decode()
    return priv, pem


def test_pem_numa_linha_so_carrega():
    # A cópia da tela da Kalshi vem com espaços no lugar das quebras de linha.
    _, pem = _par()
    uma_linha = " ".join(pem.split())
    assert "\n" not in uma_linha
    kalshi.carregar_chave(uma_linha)


def test_pem_invalido_da_mensagem_de_chave():
    with pytest.raises(kalshi.KalshiChaveInvalida):
        kalshi.carregar_chave("-----BEGIN PRIVATE KEY----- lixo -----END PRIVATE KEY-----")


def _cliente(priv, escopos, key_id):
    pub = priv.public_key()

    def handler(req: httpx.Request):
        ts = req.headers["KALSHI-ACCESS-TIMESTAMP"]
        sig = base64.b64decode(req.headers["KALSHI-ACCESS-SIGNATURE"])
        # Assina o caminho SEM query: verificar levanta se a mensagem for outra.
        pub.verify(sig, (ts + "GET" + req.url.path).encode())
        assert req.url.path == "/trade-api/v2/api_keys"
        return httpx.Response(200, json={"api_keys": [
            {"api_key_id": key_id, "name": "Sharpen", "scopes": escopos}]})
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


KEY_ID = "55bd53ea-6b28-4d31-b9a1-0d8c52eb45d6"


def test_chave_so_leitura_passa_e_assinatura_confere():
    priv, pem = _par()
    cred = kalshi.Credencial(KEY_ID, pem)

    async def go():
        async with _cliente(priv, ["read"], KEY_ID) as c:
            await kalshi.conferir_chave(c, cred)
    asyncio.run(go())


@pytest.mark.parametrize("escopos", [["read", "write"], ["write"], ["read", "write::trade"]])
def test_chave_que_pode_operar_e_recusada(escopos):
    priv, pem = _par()
    cred = kalshi.Credencial(KEY_ID, pem)

    async def go():
        async with _cliente(priv, escopos, KEY_ID) as c:
            await kalshi.conferir_chave(c, cred)
    with pytest.raises(kalshi.KalshiChaveInvalida):
        asyncio.run(go())


# ── Mercado que o live não serve (s482) ──────────────────────────────────────
# O caso real: 18/12/2026, conta do tester JH, `GET /markets/KXNHLGOAL-26DEC…` deu 404 e a
# sincronização inteira parou desde 05/12. O formato de `/historical/markets/{ticker}` NÃO
# foi medido (a doc não abriu da rede da s482): o dublê assume `{"market": {...}}`, o mesmo
# do live. O teste prova o desvio e o isolamento, não o formato do arquivo.

VIVO, ARQUIVADO, SUMIDO, FORA = (
    "KXNBA2D-26DEC01MEMPOR-JM", "KXNHLGOAL-26DEC06TORBOS-WN", "KXNHLGOAL-26DEC07TORMTL-XX",
    "KXNHLGOAL-26DEC08TORNYR-YY")


def _fill(oid, ticker):
    return {**FILL, "fill_id": f"f-{oid}", "order_id": oid, "ticker": ticker,
            "market_ticker": ticker}


def _sync_dublado(monkeypatch, rotas_404, rotas_500=()):
    """Roda `coletar` contra uma Kalshi dublada. Devolve (resultado, rotas pedidas)."""
    pedidas = []
    mercado = lambda t: {"ticker": t, "title": f"Mercado {t}", "event_ticker": t.rsplit("-", 1)[0]}

    def handler(req: httpx.Request):
        rota = req.url.path.removeprefix("/trade-api/v2/")
        pedidas.append(rota)
        if rota in rotas_404:
            return httpx.Response(404, json={"error": "not_found"})
        if rota in rotas_500:
            return httpx.Response(500)
        if rota == "api_keys":
            return httpx.Response(200, json={"api_keys": [{"api_key_id": KEY_ID, "scopes": ["read"]}]})
        if rota == "portfolio/fills":
            return httpx.Response(200, json={"fills": [_fill("o1", VIVO), _fill("o2", ARQUIVADO),
                                                       _fill("o3", SUMIDO), _fill("o4", FORA)]})
        if rota in ("historical/fills", "portfolio/settlements", "portfolio/deposits",
                    "portfolio/withdrawals"):
            chave = rota.split("/")[1]
            return httpx.Response(200, json={chave: []})
        if rota == "historical/positions":
            return httpx.Response(200, json={"market_positions": []})
        if rota == "portfolio/balance":
            return httpx.Response(200, json={"balance_dollars": "0"})
        for pre in ("markets/", "historical/markets/"):
            if rota.startswith(pre):
                return httpx.Response(200, json={"market": mercado(rota.removeprefix(pre))})
        if rota.startswith("events/"):
            return httpx.Response(200, json={"event": {"title": "Jogo: x"}})
        if rota.startswith("series/"):
            return httpx.Response(200, json={"series": {"tags": []}})
        raise AssertionError(f"rota não dublada: {rota}")

    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient",
                        lambda **kw: original(transport=httpx.MockTransport(handler)))
    async def _carregar(moeda, isos):
        return None
    monkeypatch.setattr(kalshi.cambio, "carregar", _carregar)
    monkeypatch.setattr(kalshi.cambio, "cotacao", lambda moeda, iso: 5.0)
    for cache in ("_CACHE_MERCADO", "_CACHE_EVENTO", "_CACHE_SERIE"):
        monkeypatch.setattr(kalshi, cache, {})          # cache de módulo: limpo por teste
    _, pem = _par()
    res = asyncio.run(kalshi.coletar(kalshi.Credencial(KEY_ID, pem), "Conta"))
    return res, pedidas


def test_mercado_fora_do_live_vem_do_arquivo_e_o_sumido_sai_do_lote_com_aviso(monkeypatch):
    res, pedidas = _sync_dublado(monkeypatch, {
        f"markets/{ARQUIVADO}", f"markets/{SUMIDO}", f"historical/markets/{SUMIDO}",
        f"events/{FORA.rsplit('-', 1)[0]}"})
    codigos = {r["codigo_bilhete"] for r in res["linhas"]}
    # o1 do live, o2 do arquivo; o3 (404 nos dois) e o4 (evento 404) saem, o resto segue.
    assert codigos == {"o1", "o2"}
    assert f"historical/markets/{ARQUIVADO}" in pedidas
    assert f"historical/markets/{VIVO}" not in pedidas          # o arquivo só no 404
    desc = {r["codigo_bilhete"]: r["descricao"] for r in res["linhas"]}
    assert f"Mercado {ARQUIVADO}" in desc["o2"]
    avisos = " | ".join(res["alertas"])
    assert f"Mercado {SUMIDO} fora do lote" in avisos and "nem no histórico" in avisos
    assert f"Mercado {FORA} fora do lote" in avisos
    assert "erro" not in res["caixa"]                            # a Caixa também segue


def test_kalshi_fora_do_ar_continua_derrubando_o_sync(monkeypatch):
    # 5xx não é "mercado sumido": lote parcial ali seria silêncio. Sobe o erro.
    monkeypatch.setattr(kalshi, "_RETRY_BASE", 0)
    with pytest.raises(kalshi.KalshiErro, match="não respondeu"):
        _sync_dublado(monkeypatch, set(), {f"markets/{VIVO}"})


def test_arquivo_sem_market_sai_do_lote_em_vez_de_descrever_vazio(monkeypatch):
    original = kalshi._get

    async def _get(client, cred, rota, params=None):
        if rota == f"historical/markets/{ARQUIVADO}":
            return {"outra_chave": {}}
        return await original(client, cred, rota, params)
    monkeypatch.setattr(kalshi, "_get", _get)
    res, _ = _sync_dublado(monkeypatch, {f"markets/{ARQUIVADO}"})
    assert "o2" not in {r["codigo_bilhete"] for r in res["linhas"]}
    assert any(ARQUIVADO in a and "formato ainda não medido" in a for a in res["alertas"])


def test_credencial_nao_vaza_a_chave_no_repr():
    _, pem = _par()
    cred = kalshi.Credencial(KEY_ID, pem)
    corpo = pem.split("-----")[2].strip()[:20]
    assert corpo not in repr(cred) and KEY_ID not in repr(cred)
