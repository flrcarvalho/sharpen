"""Harness de camada-DB (#11 da auditoria turbo) — exerce `upsert_bilhetes` e o escopo por
`dono` contra um Postgres REAL. Cobre o caminho de ESCRITA de dinheiro que o conftest normal
stuba (~50 funções async sem teste: dinheiro, dedup, tenancy).

Só roda quando `TEST_DATABASE_URL` aponta para um Postgres de TESTE local (CI). Sem essa var
(dev local, ambiente do Feca), a suíte inteira é PULADA — nunca toca o banco de produção.
O CI sobe um serviço `postgres:16` em localhost e seta a var. Ver `tests/conftest.py`.
"""
import asyncio
import os

import pytest

TEST_DB = os.environ.get("TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not TEST_DB,
    reason="sem TEST_DATABASE_URL — harness de DB só roda no CI (Postgres de teste)",
)

# Trava de segurança: recusa qualquer URL que não seja um Postgres local de teste. Impede,
# por construção, apontar o harness (que faz TRUNCATE) para o banco de produção.
if TEST_DB and not ("localhost" in TEST_DB or "127.0.0.1" in TEST_DB):
    raise RuntimeError(
        "TEST_DATABASE_URL deve ser um Postgres de teste local (localhost/127.0.0.1) — "
        "recusando por segurança para nunca tocar produção."
    )

if TEST_DB:
    # get_pool() lê DATABASE_URL; apontamos para o banco de teste ANTES de importar o
    # repository/database reais (o conftest já pulou os stubs por causa de TEST_DATABASE_URL).
    os.environ["DATABASE_URL"] = TEST_DB
    import database  # noqa: E402
    import repository  # noqa: E402
    from database import get_pool, init_db  # noqa: E402

    # UM único event loop para todo o módulo. O pool asyncpg é cacheado num global
    # (`database._pool`) e fica PRESO ao loop onde nasceu. Se cada teste usasse seu próprio
    # `asyncio.run()` (loop novo), o 2º teste reusaria o pool preso ao loop já fechado —
    # "got Future attached to a different loop". E fechar/terminar o pool de outro loop também
    # falha ("Event loop is closed"), porque o abort agenda um call_soon no loop antigo. Um
    # loop compartilhado resolve os dois: pool nasce e morre no mesmo loop.
    _LOOP = asyncio.new_event_loop()


def _run(coro):
    """Roda a corrotina no loop compartilhado do módulo (ver bloco acima)."""
    return _LOOP.run_until_complete(coro)


@pytest.fixture(scope="module", autouse=True)
def _fecha_pool_e_loop():
    """Fecha o pool DENTRO do loop que o criou (senão o abort bate em loop já fechado) e só
    então fecha o loop. Roda uma vez ao fim do módulo."""
    yield
    if getattr(database, "_pool", None) is not None:
        _run(database._pool.close())
        database._pool = None
    _LOOP.close()


def _row(**kw):
    """Linha mínima válida para `upsert_bilhetes` (Betano resolvida, com código)."""
    base = dict(
        casa="Betano", parceiro="Feca [Eu]", codigo_bilhete="BET1",
        data="01/07/2026", esporte="Futebol", tipster="",
        aposta="ML", descricao="Time A vs Time B", stake="100,00",
        odd="1,90", resultado="W", stake_usd=None,
    )
    base.update(kw)
    return base


async def _reset():
    """Schema idempotente + tabela `bilhetes` limpa antes de cada teste."""
    await init_db()
    pool = await get_pool()
    async with pool.acquire() as conn:
        # `correcoes` junto (s460): sem FK para `bilhetes`, ela sobrevivia ao TRUNCATE, e com o
        # `RESTART IDENTITY` a correção de um teste caía no `bilhete_id` do teste seguinte.
        await conn.execute("TRUNCATE bilhetes, correcoes RESTART IDENTITY CASCADE")


async def _count(dono):
    pool = await get_pool()
    async with pool.acquire() as conn:
        return await conn.fetchval("SELECT COUNT(*) FROM bilhetes WHERE dono=$1", dono)


async def _get(dono, codigo):
    pool = await get_pool()
    async with pool.acquire() as conn:
        return await conn.fetchrow(
            "SELECT * FROM bilhetes WHERE dono=$1 AND codigo_bilhete=$2", dono, codigo
        )


def test_upsert_insere_depois_atualiza():
    """Mesmo código reprocessado → INSERT na 1ª, UPDATE na 2ª (dedup por ID, nunca duplica)."""
    async def body():
        await _reset()
        ins, upd, ids, _alertas, _dup = await repository.upsert_bilhetes([_row()], "TDonoA")
        assert (ins, upd) == (1, 0)
        assert len(ids) == 1
        ins2, upd2, ids2, _a2, _d2 = await repository.upsert_bilhetes([_row()], "TDonoA")
        assert (ins2, upd2) == (0, 1)
        assert ids2 == ids                      # mesma linha física
        assert await _count("TDonoA") == 1
    _run(body())


def test_upsert_isola_por_dono():
    """Mesmo código sob donos diferentes = linhas distintas; um dono nunca vê a do outro."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([_row()], "TDonoA")
        await repository.upsert_bilhetes([_row()], "TDonoB")   # mesmo código, outro dono
        assert await _count("TDonoA") == 1
        assert await _count("TDonoB") == 1
        ra = await _get("TDonoA", "BET1")
        rb = await _get("TDonoB", "BET1")
        assert ra["dono"] == "TDonoA" and rb["dono"] == "TDonoB"
        assert ra["id"] != rb["id"]            # duas linhas físicas separadas
    _run(body())


def test_upsert_canoniza_resultado_minusculo():
    """Lado da ESCRITA do bug case-sensitive (#179): 'w'/'v' minúsculo entra e é gravado
    canônico ('W'/'V') via .strip().upper() no upsert — senão ficava 'aberta' (parecia
    resolvido mas contava como aguardando). A regressão existente só cobria a leitura."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([_row(codigo_bilhete="C1", resultado="  w ")], "TDonoA")
        r = await _get("TDonoA", "C1")
        assert r["resultado"] == "W"
        assert r["extraction_state"] != "aberta"
    _run(body())


def test_upsert_aberta_para_resolvida_nao_rebaixa():
    """Bilhete ABERTO (sem resultado/odd) que resolve depois: as 2 blindagens do ON CONFLICT.
    (1) resolve preenche resultado e refresca odd (era 'aberta'); (2) uma re-leitura tardia
    'aberta' (sem resultado) NÃO rebaixa a linha já resolvida nem apaga a odd."""
    async def body():
        await _reset()
        # Aberto: sem resultado e sem odd → extraction_state 'aberta'.
        await repository.upsert_bilhetes([_row(resultado="", odd="")], "TDonoA")
        r = await _get("TDonoA", "BET1")
        assert r["extraction_state"] == "aberta"
        assert (r["resultado"] or "") == ""

        # Resolve: mesmo código → mesma assinatura → UPDATE. odd é refrescada (era 'aberta').
        await repository.upsert_bilhetes([_row(resultado="W", odd="1,90")], "TDonoA")
        r = await _get("TDonoA", "BET1")
        assert (r["resultado"] or "").upper() == "W"
        assert r["extraction_state"] != "aberta"
        assert r["odd"] == "1,90"

        # Blindagem 1: re-leitura tardia 'aberta' (sem resultado) não rebaixa a resolvida.
        await repository.upsert_bilhetes([_row(resultado="", odd="")], "TDonoA")
        r = await _get("TDonoA", "BET1")
        assert (r["resultado"] or "").upper() == "W"      # continua resolvida
        assert r["odd"] == "1,90"                          # odd preservada
        assert await _count("TDonoA") == 1                 # nunca duplicou
    _run(body())


# ── Conta em outra moeda (s390, `app/cambio.py`) ─────────────────────────────
#
# A stake vai ao banco SEMPRE em R$; `moeda`/`stake_orig`/`cotacao` guardam a origem. A
# regra que só o Postgres prova: a origem ANDA JUNTO com a stake, na mesma condição do
# congelamento. Atualizar uma sem as outras deixaria `stake ≠ stake_orig × cotacao`.

def _usdt(**kw):
    base = dict(casa="Dex Sport", moeda="USDT", stake="130,00", stake_orig=25.0, cotacao=5.2)
    base.update(kw)
    return _row(**base)


def test_moeda_grava_a_origem_da_stake_com_os_tipos_da_coluna():
    """NUMERIC exige Decimal no asyncpg: um float aqui estoura DataError no driver."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([_usdt()], "TDonoA")
        r = await _get("TDonoA", "BET1")
        assert r["stake"] == "130,00"
        assert r["moeda"] == "USDT"
        assert str(r["stake_orig"]) == "25.00"
        assert str(r["cotacao"]) == "5.200000"
    _run(body())


def test_moeda_segue_a_stake_ao_liquidar_e_congela_depois():
    async def body():
        await _reset()
        await repository.upsert_bilhetes([_usdt(resultado="", stake_orig=20.0,
                                                stake="104,00")], "TDonoA")
        # Liquida: a linha estava 'aberta', stake e origem refrescam JUNTAS.
        await repository.upsert_bilhetes([_usdt(resultado="W")], "TDonoA")
        r = await _get("TDonoA", "BET1")
        assert (r["stake"], str(r["stake_orig"])) == ("130,00", "25.00")
        # Resolvida: re-leitura com outra cotação não mexe em NENHUMA das quatro.
        await repository.upsert_bilhetes([_usdt(resultado="W", stake="250,00",
                                                stake_orig=50.0, cotacao=5.0)], "TDonoA")
        r = await _get("TDonoA", "BET1")
        assert (r["stake"], str(r["stake_orig"]), str(r["cotacao"])) == \
            ("130,00", "25.00", "5.200000")
    _run(body())


def test_lote_em_reais_numa_aberta_larga_a_origem_velha():
    """Conta que deixou de ser USDT: a stake nova está em R$, e a origem USDT não pode
    ficar ao lado dela dizendo outra coisa."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([_usdt(resultado="")], "TDonoA")
        await repository.upsert_bilhetes([_row(casa="Dex Sport", resultado="",
                                               stake="90,00")], "TDonoA")
        r = await _get("TDonoA", "BET1")
        assert r["stake"] == "90,00"
        assert r["moeda"] is None and r["stake_orig"] is None and r["cotacao"] is None
    _run(body())


def test_moeda_da_conta_vem_do_cadastro_e_o_padrao_e_real():
    async def body():
        await _reset()
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM parceiros WHERE dono = 'TDonoA'")
            await conn.execute(
                "INSERT INTO parceiros (dono, casa, nome, moeda) VALUES "
                "('TDonoA', 'Dex Sport', 'Feca', 'USDT'), ('TDonoA', 'Betano', 'Feca', DEFAULT)")
        assert await repository.moeda_da_conta("TDonoA", "Dex Sport", "Feca") == "USDT"
        assert await repository.moeda_da_conta("TDonoA", "Betano", "Feca") == "BRL"
        assert await repository.moeda_da_conta("TDonoA", "Nenhuma", "Feca") == "BRL"
        # Isolamento por dono: a conta USDT de um não vale para o outro.
        assert await repository.moeda_da_conta("TDonoB", "Dex Sport", "Feca") == "BRL"
    _run(body())


def test_polymarket_conta_passa_a_usd_so_a_dela():
    """s397: o sync põe em USD a conta Polymarket que gravou; nenhuma outra conta muda."""
    async def body():
        await _reset()
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM parceiros WHERE dono IN ('TDonoA', 'TDonoB')")
            await conn.execute(
                "INSERT INTO parceiros (dono, casa, nome) VALUES "
                "('TDonoA', 'Polymarket', 'Feca [Eu]'), ('TDonoA', 'Betano', 'Feca [Eu]'), "
                "('TDonoB', 'Polymarket', 'Feca [Eu]')")
        assert await repository.polymarket_conta_em_usd("TDonoA", "Feca [Eu]") is True
        assert await repository.polymarket_conta_em_usd("TDonoA", "Feca [Eu]") is False
        assert await repository.moeda_da_conta("TDonoA", "Polymarket", "Feca [Eu]") == "USD"
        assert await repository.moeda_da_conta("TDonoA", "Betano", "Feca [Eu]") == "BRL"
        assert await repository.moeda_da_conta("TDonoB", "Polymarket", "Feca [Eu]") == "BRL"
    _run(body())


def test_caixa_polymarket_lanca_confere_e_nao_duplica():
    """s397: o sync grava depósitos/ajustes da blockchain (um por hash), o inicial
    automático e a conferência; rodar de novo não duplica nada. Trava aberta: grava os
    movimentos (são reais), mas não confere."""
    async def body():
        await _reset()
        pool = await get_pool()
        async with pool.acquire() as conn:
            # TDonoB também: outro teste deste módulo cria conta Polymarket para ele, e a
            # asserção "dono sem conta não grava" dependeria da ordem dos testes.
            await conn.execute("DELETE FROM parceiros WHERE dono IN ('TDonoA', 'TDonoB')")
            await conn.execute("INSERT INTO parceiros (dono, casa, nome, moeda) VALUES "
                               "('TDonoA', 'Polymarket', 'Feca [Eu]', 'USD')")
        await repository.upsert_bilhetes([_poly(
            codigo_bilhete="0xL", resultado="L", stake="500,00", odd="2,00", data="07/05/2026",
            moeda="USD", stake_orig=100.0, cotacao=5.0)], "TDonoA", origem="sync")
        dados = {
            "movimentos": [
                {"ref": "0xdep", "tipo": "deposito", "valor": 300.0, "data": "2026-05-06", "obs": "Depósito"},
                {"ref": "0xreb", "tipo": "ajuste", "valor": 2.5, "data": "2026-05-08", "obs": "Rebate"},
            ],
            "saldo": 202.5, "inicio": "2026-05-06", "trava": {"ok": True, "diferenca": 0.0},
        }
        r1 = await repository.caixa_polymarket_sync("TDonoA", "Feca [Eu]", dados)
        assert r1["ok"] and r1["novos"] == 2
        cx = r1["caixa"]
        # 0 + 300 + 2,5 − 100 (a L em DÓLAR, pela stake_orig) = 202,5 → confere
        assert cx["ligada"] and cx["moeda"] == "USD" and cx["disponivel"] == 202.5
        assert cx["estado"] == "confere" and cx["data_corte"] == "2026-05-06"
        r2 = await repository.caixa_polymarket_sync("TDonoA", "Feca [Eu]", dados)
        assert r2["novos"] == 0
        async with pool.acquire() as conn:
            n = await conn.fetch("SELECT tipo, count(*) c FROM caixa_mov WHERE dono = 'TDonoA' GROUP BY tipo")
        assert {x["tipo"]: x["c"] for x in n} == {"inicial": 1, "deposito": 1, "ajuste": 1, "conferencia": 1}
        trava_aberta = {**dados, "movimentos": [], "trava": {"ok": False, "diferenca": 281.82}}
        r3 = await repository.caixa_polymarket_sync("TDonoA", "Feca [Eu]", trava_aberta)
        assert not r3["ok"] and "não fechou" in r3["motivo"]
        sem_conta = await repository.caixa_polymarket_sync("TDonoB", "Feca [Eu]", dados)
        assert not sem_conta["ok"]
    _run(body())


def test_caixa_kalshi_golden_confere_e_nao_duplica():
    """s439: a Caixa da Kalshi com o golden REAL do recon de 30/10 (`CASA_KALSHI §15`):
    1 depósito US$ 299,63 − 1 combo perdido US$ 19,9785 (gravado 19,98) = 279,65 contra o
    `balance_dollars` 279,6515. Rodar de novo não duplica; outro dono não é tocado; a chave
    some com a conta (CASCADE)."""
    import kalshi
    import kalshi_rotas

    async def body():
        await _reset()
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM parceiros WHERE dono IN ('TDonoA', 'TDonoB')")
            pid = await conn.fetchval(
                "INSERT INTO parceiros (dono, casa, nome, moeda) VALUES "
                "('TDonoA', 'Kalshi', 'Feca [Eu]', 'USD') RETURNING id")
            await conn.execute(
                "INSERT INTO kalshi_chave (parceiro_id, dono, key_id, pem_cifrado) "
                "VALUES ($1, 'TDonoA', 'k', 'cifrado')", pid)
        await repository.upsert_bilhetes([_row(
            casa="Kalshi", parceiro="Feca [Eu]", codigo_bilhete="01a18a7b-b308-7092-9090-73f505ebce19",
            resultado="L", stake="107,95", odd="11,5995", data="29/10/2026",
            moeda="USD", stake_orig=19.98, cotacao=5.403)], "TDonoA", origem="sync")
        movs, _ = kalshi.movimentos_caixa([{
            "amount_cents": 29963, "created_ts": 1793298479, "fee_cents": 0,
            "id": "01a188eb-6066-7116-8f93-37fdfa2b842e", "status": "applied"}], [])
        dados = {"movimentos": movs, "saldo": 279.6515, "inicio": "2026-10-29"}
        r1 = await kalshi_rotas.caixa_kalshi_sync("TDonoA", pid, dados)
        assert r1["ok"] and r1["novos"] == 1
        cx = r1["caixa"]
        assert cx["ligada"] and cx["moeda"] == "USD" and cx["data_corte"] == "2026-10-29"
        assert cx["disponivel"] == 279.65 and cx["estado"] == "confere"
        r2 = await kalshi_rotas.caixa_kalshi_sync("TDonoA", pid, dados)
        assert r2["novos"] == 0
        async with pool.acquire() as conn:
            n = await conn.fetch("SELECT tipo, count(*) c FROM caixa_mov WHERE dono = 'TDonoA' "
                                 "AND parceiro_id = $1 GROUP BY tipo", pid)
            assert {x["tipo"]: x["c"] for x in n} == {"inicial": 1, "deposito": 1, "conferencia": 1}
            # Saldo que mudou na Kalshi sem aposta nova = divergência registrada, não absorvida.
        r3 = await kalshi_rotas.caixa_kalshi_sync("TDonoA", pid, {**dados, "saldo": 250.0})
        assert r3["caixa"]["estado"] == "divergente"
        assert not (await kalshi_rotas.caixa_kalshi_sync("TDonoB", pid, dados))["ok"]
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM parceiros WHERE id = $1", pid)
            assert await conn.fetchval("SELECT count(*) FROM kalshi_chave WHERE parceiro_id = $1", pid) == 0
    _run(body())


def test_cambio_corretora_transferencia_venda_e_bolso():
    """s398 (passo 6): a corretora, o saque com destino e taxa, a venda que realiza e o
    bolso pelo `cambio_visao`, no SQL de verdade. Cotação fixa (5,00 em todo dia, 4,50
    hoje) para o teste não depender da Binance."""
    from unittest.mock import patch
    import cambio

    async def _nada(*a, **k):
        return None

    async def _hoje(moedas):
        return {"BRL": 1.0, **{m: 4.5 for m in moedas if m != "BRL"}}

    async def body():
        await _reset()
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM caixa_mov WHERE dono = 'TDonoC'")
            await conn.execute("DELETE FROM corretoras WHERE dono = 'TDonoC'")
            await conn.execute("DELETE FROM parceiros WHERE dono = 'TDonoC'")
        await repository.criar_parceiro("Betpanda", "Feca", "TDonoC", "USDT")
        async with pool.acquire() as conn:
            pid = await conn.fetchval("SELECT id FROM parceiros WHERE dono = 'TDonoC'")
        assert (await repository.caixa_lancar("TDonoC", pid, "inicial", "2026-10-01", 200.0))["ok"]
        cr = await repository.corretora_criar("TDonoC", "Binance")
        assert cr["ok"]
        assert not (await repository.corretora_criar("TDonoC", "binance"))["ok"], "nome único sem caixa"
        cid = cr["id"]
        r = await repository.caixa_lancar("TDonoC", pid, "saque", "2026-10-03", 50.0, "",
                                          cid, 1.0)
        assert r["ok"]
        assert (await repository.corretora_lancar("TDonoC", cid, "venda", "2026-10-04", "USDT",
                                                  49.0, 230.0))["ok"]
        with patch.object(cambio, "carregar", _nada), \
             patch.object(cambio, "cotacao", lambda m, iso: 5.0), \
             patch.object(repository, "_caixa_taxas_hoje", _hoje):
            v = await repository.cambio_visao("TDonoC")
            b = v["bolsos"]["USDT"]
            assert b["qtd"] == 150.0 and b["custo_brl"] == 750.0
            assert b["taxas_brl"] == 5.0 and b["realizado_brl"] == -15.0
            assert b["papel_brl"] == -75.0 and b["fecha"]
            corr = v["corretoras"][0]
            assert corr["nome"] == "Binance" and corr["saldos"] == {"USDT": 0.0}
            assert not (await repository.corretora_excluir("TDonoC", cid))["ok"], \
                "com lançamento a corretora não se apaga"
            assert (await repository.corretora_arquivar("TDonoC", cid, True))["ok"]
            async with pool.acquire() as conn:
                mid = await conn.fetchval(
                    "SELECT id FROM caixa_mov WHERE dono = 'TDonoC' AND tipo = 'saque'")
            # Editar a data sem `transferencia` não apaga o destino…
            assert (await repository.caixa_editar_mov("TDonoC", mid, "2026-10-03", 50.0))["ok"]
            assert (await repository.cambio_visao("TDonoC"))["bolsos"]["USDT"]["n_sem_destino"] == 0
            # …e com `transferencia` sem corretora, o saque passa a não ter destino.
            assert (await repository.caixa_editar_mov("TDonoC", mid, "2026-10-03", 50.0, "",
                                                      True, None, None))["ok"]
            assert (await repository.cambio_visao("TDonoC"))["bolsos"]["USDT"]["n_sem_destino"] == 1
    _run(body())


def test_moeda_no_cadastro_cria_lista_edita_e_reativa_sem_perder():
    """Passo 2 da moeda (s391): o cadastro grava, a listagem devolve e a edição troca.

    As duas regras que só o Postgres prova: `None` NÃO MEXE (na edição e na reativação de
    conta arquivada pelo ON CONFLICT do `criar_parceiro`) e a moeda é escrita ANTES do
    atalho de "nada mudou" (trocar só a moeda é edição legítima). Sem o COALESCE, recriar
    pelo campo inline uma conta USDT arquivada a devolveria em BRL."""
    async def body():
        await _reset()
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM parceiros WHERE dono = 'TDonoMoeda'")

        c = await repository.criar_parceiro("Dex Sport", "Feca", "TDonoMoeda", "USDT")
        assert c["moeda"] == "USDT"
        b = await repository.criar_parceiro("Betano", "Feca", "TDonoMoeda")
        assert b["moeda"] == "BRL", "conta sem moeda escolhida nasce em real"
        lista = {p["casa"]: p["moeda"] for p in await repository.list_parceiros("TDonoMoeda")}
        assert lista == {"Dex Sport": "USDT", "Betano": "BRL"}

        # Só a moeda muda: nome e casa iguais, e mesmo assim grava.
        assert (await repository.editar_parceiro(b["id"], "Feca", None, "TDonoMoeda",
                                                 None, "USD"))["ok"]
        assert await repository.moeda_da_conta("TDonoMoeda", "Betano", "Feca") == "USD"
        # None = não mexe.
        assert (await repository.editar_parceiro(b["id"], "Feca", None, "TDonoMoeda"))["ok"]
        assert await repository.moeda_da_conta("TDonoMoeda", "Betano", "Feca") == "USD"

        # Reativação pelo ON CONFLICT sem moeda: mantém a que a conta tinha.
        async with pool.acquire() as conn:
            await conn.execute("UPDATE parceiros SET arquivado = TRUE WHERE id = $1", c["id"])
        r = await repository.criar_parceiro("Dex Sport", "Feca", "TDonoMoeda")
        assert r["id"] == c["id"] and r["moeda"] == "USDT", "a reativação apagou a moeda"
        # Com moeda escolhida, a reativação adota a escolhida.
        r = await repository.criar_parceiro("Dex Sport", "Feca", "TDonoMoeda", "USD")
        assert r["moeda"] == "USD"
    _run(body())


def test_moeda_original_no_feed_e_a_edicao_que_limpa():
    """Passo 3 da moeda (s391). O feed do dashboard leva `moeda`/`stake_orig` SÓ na linha
    convertida, e a listagem da grade traz o `pl_orig`. s398 (passo 6.1): a edição à mão da
    stake RECALCULA a origem pela cotação da linha em vez de apagá-la, e a stake digitada
    na moeda refaz o R$. Regravar o mesmo número (o modal reenvia tudo) não mexe."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([_usdt(), _row(codigo_bilhete="BET2", casa="Betano")],
                                         "TDonoA")
        feed = {l["casa"]: l for l in await repository.dashboard_rows(["TDonoA"])}
        assert feed["Dex Sport"]["moeda"] == "USDT" and feed["Dex Sport"]["stake_orig"] == 25.0
        assert feed["Dex Sport"]["lucro_orig"] is not None
        assert "moeda" not in feed["Betano"] and "stake_orig" not in feed["Betano"]
        assert "lucro_orig" not in feed["Betano"]

        grade = {l["codigo_bilhete"]: l for l in await repository.list_bilhetes("TDonoA")}
        assert grade["BET1"]["pl_orig"] is not None
        assert grade["BET2"]["pl_orig"] is None

        bid = grade["BET1"]["id"]
        assert await repository.atualizar_bilhete(bid, {"stake": "130"}, "TDonoA")
        r = await _get("TDonoA", "BET1")
        assert r["moeda"] == "USDT", "regravar o mesmo número não pode apagar a origem"
        assert await repository.atualizar_bilhete(bid, {"stake": "156,00"}, "TDonoA")
        r = await _get("TDonoA", "BET1")
        assert r["stake"] == "156,00"
        assert r["moeda"] == "USDT" and float(r["stake_orig"]) == 30.0
        assert float(r["cotacao"]) == 5.2, "a cotação é a do dia da aposta e não muda"
        assert await repository.atualizar_bilhete(bid, {"stake_orig": "40,00"}, "TDonoA")
        r = await _get("TDonoA", "BET1")
        assert r["stake"] == "208,00" and float(r["stake_orig"]) == 40.0
        bet2 = grade["BET2"]["id"]
        assert not await repository.atualizar_bilhete(bet2, {"stake_orig": "40,00"}, "TDonoA"), \
            "linha em real não aceita stake em moeda: não há cotação para converter"
    _run(body())


# ── Fantasma do código cru (Polymarket: mercado ganha a 2ª compra) ────────────
#
# O código do bilhete depende de QUANTAS compras o mercado tem: 1 compra grava
# `cid`, e quando entra a 2ª o coletor passa a emitir `cid__0`/`cid__1`. A linha
# antiga some do radar do UPSERT e fica congelada em "aberta", esperando um
# resultado que nunca chega (caso real: 1 linha na base do Feca, s200).

def _poly(**kw):
    """Linha Polymarket em aberto. Os padrões entram por dict (não como keyword fixa),
    senão um `_poly(resultado=...)` colidiria com o padrão homônimo."""
    base = dict(casa="Polymarket", parceiro="Feca [Eu]", resultado="", odd="2,50")
    base.update(kw)
    return _row(**base)


def test_remove_codigo_cru_quando_mercado_vira_fatiado():
    """Código cru sai quando as fatias irmãs existem; o resto da conta não é tocado."""
    async def body():
        await _reset()
        # 1º sync: uma compra só → código CRU, aposta em aberto.
        await repository.upsert_bilhetes([_poly(codigo_bilhete="0xCID")], "TDonoA")
        # 2º sync: entrou a 2ª compra → o coletor passa a emitir as fatias.
        await repository.upsert_bilhetes([
            _poly(codigo_bilhete="0xCID__0", descricao="M [1/2]", resultado="L"),
            _poly(codigo_bilhete="0xCID__1", descricao="M [2/2]", resultado="W"),
        ], "TDonoA")
        # Um mercado de compra única, que NÃO pode ser afetado.
        await repository.upsert_bilhetes([_poly(codigo_bilhete="0xOUTRO",
                                                descricao="Outro")], "TDonoA")
        assert await _count("TDonoA") == 4          # o fantasma ainda está lá

        apagadas = await repository.remover_bilhetes_supersedidos(
            "TDonoA", "Polymarket", "Feca [Eu]", ["0xCID", "0xOUTRO"])
        assert len(apagadas) == 1
        assert apagadas[0]["codigo_bilhete"] == "0xCID"
        assert await _count("TDonoA") == 3
        assert await _get("TDonoA", "0xCID") is None       # fantasma removido
        assert await _get("TDonoA", "0xCID__0") is not None  # fatias intactas
        assert await _get("TDonoA", "0xCID__1") is not None
        assert await _get("TDonoA", "0xOUTRO") is not None   # compra única preservada
    _run(body())


def test_nao_remove_codigo_cru_sem_fatias_irmas():
    """Guarda auto-verificável: sem as fatias no banco (upsert falhou), nada é apagado."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([_poly(codigo_bilhete="0xCID")], "TDonoA")
        apagadas = await repository.remover_bilhetes_supersedidos(
            "TDonoA", "Polymarket", "Feca [Eu]", ["0xCID"])
        assert apagadas == []
        assert await _get("TDonoA", "0xCID") is not None
    _run(body())


def test_remove_codigo_cru_respeita_dono_e_conta():
    """A remoção é escopada: não alcança outro dono nem outra conta da mesma casa."""
    async def body():
        await _reset()
        for dono in ("TDonoA", "TDonoB"):
            await repository.upsert_bilhetes([_poly(codigo_bilhete="0xCID")], dono)
            await repository.upsert_bilhetes([
                _poly(codigo_bilhete="0xCID__0", descricao="M [1/2]"),
                _poly(codigo_bilhete="0xCID__1", descricao="M [2/2]"),
            ], dono)
        # Outra conta do MESMO dono, com o mesmo código cru.
        await repository.upsert_bilhetes([_poly(codigo_bilhete="0xCID",
                                                parceiro="Feca [Outra]")], "TDonoA")

        apagadas = await repository.remover_bilhetes_supersedidos(
            "TDonoA", "Polymarket", "Feca [Eu]", ["0xCID"])
        assert len(apagadas) == 1
        assert await _count("TDonoB") == 3          # outro dono intocado
        pool = await get_pool()
        async with pool.acquire() as conn:
            outra = await conn.fetchval(
                "SELECT COUNT(*) FROM bilhetes WHERE dono='TDonoA' AND parceiro='Feca [Outra]'")
        assert outra == 1                            # outra conta intocada
    _run(body())


def test_get_tipster_por_codigo_so_traz_preenchido():
    """Carry-over do tipster: só devolve o que foi de fato atribuído."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([
            _poly(codigo_bilhete="0xCID", tipster="Nomade"),
            _poly(codigo_bilhete="0xVAZIO", descricao="Sem tipster", tipster=""),
        ], "TDonoA")
        got = await repository.get_tipster_por_codigo(
            "TDonoA", "Polymarket", "Feca [Eu]", ["0xCID", "0xVAZIO"])
        assert got == {"0xCID": "Nomade"}
    _run(body())


# ── Fonte determinística manda; fonte de IA continua blindada (s204) ─────────
#
# A blindagem congela odd/data/stake ao resolver, para a re-leitura ruidosa da IA não
# estragar a linha. Mas com fonte determinística ela impede que uma CORREÇÃO DE CÁLCULO
# alcance a linha antiga — e como `resultado` nunca foi blindado, o resultado novo
# convivia com a odd velha (28 linhas Polymarket com lucro fantasma).

def test_sync_refresca_financeiro_de_linha_ja_resolvida():
    """origem='sync': a fonte manda em odd/data/stake mesmo na linha já resolvida."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes(
            [_row(casa="Polymarket", resultado="W", odd="1,96", stake="601,92",
                  data="02/06/2026")], "TDonoA", origem="sync")
        # O cálculo do coletor foi corrigido: mesma aposta, odd na metade.
        await repository.upsert_bilhetes(
            [_row(casa="Polymarket", resultado="W", odd="0,98", stake="601,92",
                  data="03/06/2026")], "TDonoA", origem="sync")
        r = await _get("TDonoA", "BET1")
        assert r["odd"] == "0,98"            # correção chegou
        assert r["data"] == "03/06/2026"
        assert (r["resultado"] or "").upper() == "W"
        assert await _count("TDonoA") == 1   # nunca duplicou
    _run(body())


def test_extracao_ia_continua_blindada_em_linha_resolvida():
    """origem='extracao' (IA): resolvida segue congelada — a blindagem original vale."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([_row(resultado="W", odd="1,90")], "TDonoA")
        await repository.upsert_bilhetes([_row(resultado="W", odd="9,99",
                                               stake="777,00")], "TDonoA")
        r = await _get("TDonoA", "BET1")
        assert r["odd"] == "1,90"             # re-leitura da IA NÃO sobrescreve
        assert r["stake"] == "100,00"
    _run(body())


def test_sync_preserva_tipster_ao_refrescar():
    """A fonte manda no dinheiro, mas não apaga o tipster atribuído na grade."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes(
            [_row(casa="Polymarket", tipster="Nomade", odd="1,96")], "TDonoA", origem="sync")
        await repository.upsert_bilhetes(
            [_row(casa="Polymarket", tipster="", odd="0,98")], "TDonoA", origem="sync")
        r = await _get("TDonoA", "BET1")
        assert r["odd"] == "0,98" and r["tipster"] == "Nomade"
    _run(body())


def test_sync_refresca_classificacao_de_linha_ja_resolvida():
    """esporte/aposta/descricao nunca eram atualizados (só no INSERT) — com fonte
    determinística isso trancava a correção do classificador fora do banco."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes(
            [_row(casa="Polymarket", esporte="Outro", aposta="Player Props",
                  descricao="O/U 1.5 Rounds")], "TDonoA", origem="sync")
        await repository.upsert_bilhetes(
            [_row(casa="Polymarket", esporte="MMA", aposta="Rounds",
                  descricao="O/U 1.5 Rounds")], "TDonoA", origem="sync")
        r = await _get("TDonoA", "BET1")
        assert r["esporte"] == "MMA" and r["aposta"] == "Rounds"
        assert await _count("TDonoA") == 1
    _run(body())


def test_extracao_ia_nao_sobrescreve_classificacao():
    """Fora do sync a classificação segue intocada: a IA relê com ruído e o operador
    corrige na grade — uma re-extração não pode desfazer a correção dele."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([_row(esporte="Futebol", aposta="Escanteios")], "TDonoA")
        await repository.upsert_bilhetes([_row(esporte="Outro", aposta="Outros")], "TDonoA")
        r = await _get("TDonoA", "BET1")
        assert r["esporte"] == "Futebol" and r["aposta"] == "Escanteios"
    _run(body())


# ── Pendências da grade (s258) ────────────────────────────────────────────────
#
# O predicado roda no Postgres: só um banco de verdade prova que a regex classifica
# como o rail conta. O caso que motivou tudo é o 1º: múltipla PERDIDA da Betfair que
# chegou sem odd (o P/L está certo — perda é −stake — mas a linha é invisível na
# grade paginada). O `stake` em pt-BR com ponto de milhar é o outro: ele derrubaria
# a query se o predicado fizesse cast para numeric.

def test_contar_pendencias_e_filtro_de_listagem():
    async def body():
        await _reset()
        await repository.upsert_bilhetes([
            _row(codigo_bilhete="P1", odd="", resultado="L"),              # sem odd
            _row(codigo_bilhete="P2", odd="0,00"),                         # odd zerada
            _row(codigo_bilhete="P3", stake="", odd="2,10"),               # sem stake
            _row(codigo_bilhete="P4", aposta="Outros ⚠️", odd="2,10"),     # categoria incerta
            _row(codigo_bilhete="P5", stake="1.914,56", odd="1,90",
                 tipster="Peixe"),                                         # completa (milhar pt-BR)
        ], "TDonoA")

        p = await repository.contar_pendencias("TDonoA")
        assert p["sem_odd"] == 2          # P1 e P2 (vazia e zerada)
        assert p["sem_stake"] == 1        # P3
        assert p["categoria"] == 1        # P4
        assert p["sem_tipster"] == 4      # todas menos P5

        # A listagem filtrada devolve exatamente as mesmas linhas que o chip conta.
        linhas = await repository.list_bilhetes("TDonoA", archived="all", pendencia="sem_odd")
        assert {r["codigo_bilhete"] for r in linhas} == {"P1", "P2"}
        assert await repository.contar_bilhetes("TDonoA", archived="all", pendencia="sem_odd") == 2

        # Stake pt-BR com ponto de milhar NÃO é pendência (nem quebra a query).
        semstake = await repository.list_bilhetes("TDonoA", archived="all", pendencia="sem_stake")
        assert {r["codigo_bilhete"] for r in semstake} == {"P3"}
    _run(body())


def test_pendencia_desconhecida_nao_filtra_nada():
    """Querystring adulterada não vira SQL: o nome fora do dicionário é ignorado e a
    listagem volta completa (falha ABERTA, nunca com fragmento interpolado)."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([_row(codigo_bilhete="Q1")], "TDonoA")
        linhas = await repository.list_bilhetes(
            "TDonoA", archived="all", pendencia="odd IS NULL) OR (1=1")
        assert len(linhas) == 1
    _run(body())


def test_pendencia_isolada_por_dono():
    """O contador é da conta do dono — nunca conta pendência do vizinho."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([_row(codigo_bilhete="R1", odd="")], "TDonoA")
        await repository.upsert_bilhetes([_row(codigo_bilhete="R2", odd="")], "TDonoB")
        assert (await repository.contar_pendencias("TDonoA"))["sem_odd"] == 1
        assert (await repository.contar_pendencias("TDonoB"))["sem_odd"] == 1
    _run(body())


def test_perda_sem_odd_grava_resolvida():
    """s259 — o lado da ESCRITA do alinhamento `estado_extracao` × `calcular_pl`.
    Perda sem odd (múltipla que a casa entregou sem `combinedOdds`) tem P/L completo
    (−stake) e não pode nascer 'aberta': ficaria no badge âmbar para sempre. Já a
    VITÓRIA sem odd continua 'aberta' — ali o P/L é não-calculável."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([
            _row(codigo_bilhete="S1", resultado="L", odd=""),
            _row(codigo_bilhete="S2", resultado="V", odd=""),
            _row(codigo_bilhete="S3", resultado="W", odd=""),
        ], "TDonoA")
        assert (await _get("TDonoA", "S1"))["extraction_state"] == "resolvida"
        assert (await _get("TDonoA", "S2"))["extraction_state"] == "resolvida"
        assert (await _get("TDonoA", "S3"))["extraction_state"] == "aberta"

        # E o chip "Sem odd" continua enxergando as três — a pendência de campo vazio
        # não depende do estado (é isso que mantém a linha achável na grade).
        assert (await repository.contar_pendencias("TDonoA"))["sem_odd"] == 3
    _run(body())


# ── flags_pos_edicao: os dois avisos que a tela dá depois de salvar (s286) ─────────
# São AVISOS, não bloqueios — mas cada um cobre um jeito de a edição do usuário morrer em
# silêncio, e a condição de cada um mora no banco (código do bilhete, estado, origem).
# Por isso valem um teste contra Postgres REAL: a regra é uma leitura de linha, e um stub
# só provaria que o `if` do Python funciona.


def test_flags_sem_codigo_so_em_bilhete_sem_codigo():
    """`aposta` está em `_SIG_COLS` quando não há código: renomear o mercado muda a
    assinatura e a próxima captura INSERE em vez de deduplicar. Com código, o hash é
    ID|casa|parceiro|codigo — a aposta não entra, e nenhum aviso deve aparecer."""
    async def body():
        await _reset()
        _i, _u, ids_com, _a, _d = await repository.upsert_bilhetes([_row()], "TDonoA")
        _i2, _u2, ids_sem, _a2, _d2 = await repository.upsert_bilhetes(
            [_row(codigo_bilhete="", descricao="Sem codigo", stake="55,00")], "TDonoA")

        f = await repository.flags_pos_edicao(ids_com[0], "TDonoA", {"aposta"})
        assert f["sem_codigo"] is False
        f = await repository.flags_pos_edicao(ids_sem[0], "TDonoA", {"aposta"})
        assert f["sem_codigo"] is True
    _run(body())


def test_flags_volatil_so_enquanto_a_aposta_esta_aberta():
    """Enquanto `extraction_state='aberta'`, o `ON CONFLICT` refresca data/odd/stake a cada
    reenvio: a edição manual é DESFEITA sem aviso. Depois de resolver, o congelamento
    começa e a edição passa a valer — o aviso não pode aparecer aí, ou vira ruído."""
    async def body():
        await _reset()
        _i, _u, abertos, _a, _d = await repository.upsert_bilhetes(
            [_row(codigo_bilhete="AB1", resultado="", odd="")], "TDonoA")
        _i2, _u2, resolvidos, _a2, _d2 = await repository.upsert_bilhetes(
            [_row(codigo_bilhete="RS1")], "TDonoA")

        f = await repository.flags_pos_edicao(abertos[0], "TDonoA", {"stake"})
        assert f["volatil"] is True
        f = await repository.flags_pos_edicao(resolvidos[0], "TDonoA", {"odd", "data"})
        assert f["volatil"] is False
    _run(body())


def test_flags_volatil_nao_acusa_linha_lancada_a_mao():
    """Aposta `manual` não tem robô por trás — ninguém vai reenviá-la, então editar
    stake/odd/data nela vale, mesmo em aberto. Avisar ali seria alarme falso."""
    async def body():
        await _reset()
        _i, _u, ids, _a, _d = await repository.upsert_bilhetes(
            [_row(codigo_bilhete="MAN1", resultado="", odd="")], "TDonoA", origem="manual")
        f = await repository.flags_pos_edicao(ids[0], "TDonoA", {"stake"})
        assert f["volatil"] is False
    _run(body())


def test_flags_so_consulta_o_que_foi_editado_e_respeita_o_dono():
    """Campo sem armadilha → `{}` (nem consulta). Linha de OUTRO dono → `{}`, para a tela
    nunca inventar aviso sobre bilhete que não é dela — mesmo isolamento do resto."""
    async def body():
        await _reset()
        _i, _u, ids, _a, _d = await repository.upsert_bilhetes(
            [_row(codigo_bilhete="", resultado="", odd="")], "TDonoA")
        assert await repository.flags_pos_edicao(ids[0], "TDonoA", {"tipster"}) == {}
        assert await repository.flags_pos_edicao(ids[0], "TDonoA", set()) == {}
        assert await repository.flags_pos_edicao(ids[0], "TDonoB", {"aposta", "stake"}) == {}
        # e o caminho feliz continua devolvendo as duas juntas quando as duas se aplicam
        f = await repository.flags_pos_edicao(ids[0], "TDonoA", {"aposta", "stake"})
        assert f == {"sem_codigo": True, "volatil": True}
    _run(body())


# ── Modo sombra (Fase 0 do tradutor, s297) ───────────────────────────────────
# Estes dois exercem a camada que `tests/test_sombra.py` declara NÃO cobrir: o
# INSERT em lote e a PURGA por retenção. Existem porque o defeito real da s297 só
# aparecia com Postgres de verdade — o intervalo ia como `$1::interval` e o asyncpg
# recusa string crua nesse tipo. Como o INSERT já tinha commitado, a função devolvia
# 0 com as 4 linhas gravadas: erro invisível, do tipo meio-atualizado.

def test_sombra_grava_e_pareia_no_banco():
    """O corpo de treino chega ao banco com o bloco colado na decisão certa."""
    async def body():
        await _reset()
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("TRUNCATE sombra_rotulos RESTART IDENTITY")
        texto = ("[Código: AAA1]\nEsporte (casa): Soccer\nSeleções:\n  • Time A\n\n"
                 "[Código: BBB2]\nEsporte (casa): Tennis\nSeleções:\n  • Sinner\n")
        tsv = ("01/07/2026\tFutebol\t\tPinnacle\tc1\tML\tTime A\t10,00\t1,50\tW\tAAA1\n"
               "01/07/2026\tTênis\t\tPinnacle\tc1\tML\tSinner\t10,00\t1,75\tW\tBBB2")
        n = await repository.registrar_sombra("TDonoA", "Pinnacle", texto, tsv)
        assert n == 2, "o INSERT precisa relatar o que gravou (a purga não pode zerar isso)"
        async with pool.acquire() as conn:
            linhas = await conn.fetch(
                "SELECT codigo, bruto, ia_esporte FROM sombra_rotulos "
                "WHERE dono='TDonoA' ORDER BY id")
        assert [l["codigo"] for l in linhas] == ["AAA1", "BBB2"]
        # cada bloco é o do próprio bilhete — cruzar aqui envenena o corpo de treino
        assert "Time A" in linhas[0]["bruto"] and "Sinner" not in linhas[0]["bruto"]
        assert "Sinner" in linhas[1]["bruto"] and "Time A" not in linhas[1]["bruto"]
        assert [l["ia_esporte"] for l in linhas] == ["Futebol", "Tênis"]
    _run(body())


def test_sombra_purga_o_velho_e_preserva_o_novo():
    """A purga por retenção roda de verdade (o bug da s297 era exatamente ela)."""
    async def body():
        await _reset()
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("TRUNCATE sombra_rotulos RESTART IDENTITY")
            # linha plantada ALÉM da janela de retenção
            await conn.execute(
                "INSERT INTO sombra_rotulos (criado_em, dono, casa, codigo, bruto) "
                "VALUES (NOW() - ($1 || ' days')::interval, 'TDonoA', 'Pinnacle', 'VELHO', 'x')",
                str(repository._SOMBRA_DIAS + 5))
        texto = "[Código: NOVO1]\nSeleções:\n  • Time A\n"
        tsv = "01/07/2026\tFutebol\t\tPinnacle\tc1\tML\tTime A\t10,00\t1,50\tW\tNOVO1"
        assert await repository.registrar_sombra("TDonoA", "Pinnacle", texto, tsv) == 1
        async with pool.acquire() as conn:
            codigos = [r["codigo"] for r in await conn.fetch(
                "SELECT codigo FROM sombra_rotulos WHERE dono='TDonoA'")]
        assert "NOVO1" in codigos, "a linha nova tem de sobreviver à própria purga"
        assert "VELHO" not in codigos, "a purga por retenção não rodou"
    _run(body())


# ── Barreira de recaptura: o JOIN, que é SQL e só o banco prova (s376) ───────
#
# `tests/test_barreira_recaptura.py` declara no cabeçalho que NÃO toca o banco e que o
# JOIN de `blocos_conhecidos` "tem de ser conferido contra o Postgres real antes de a
# barreira valer em produção". Ninguém foi conferir, e o limite declarado virou o buraco:
# o `_filtro_conta` acrescentava ` AND casa = $3` sem qualificar a tabela, as DUAS do JOIN
# têm essa coluna, e o `AmbiguousColumnError` caía no `except` que devolve `{}`. Resultado
# medido em produção: de 09/09 a 20/09 a barreira NÃO pulou um bloco sequer, com o CI
# verde o tempo todo, porque o modo de falha dela é economia que não acontece.
#
# Estes dois exercem `registrar_blocos_vistos` + `blocos_conhecidos` de ponta a ponta.

async def _reset_barreira():
    await _reset()
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute("TRUNCATE bloco_visto")


def test_blocos_conhecidos_filtra_por_conta_no_banco():
    """O caso que estava quebrado: COM casa e parceiro, o JOIN tem de devolver o hash.

    Antes do conserto esta chamada levantava `AmbiguousColumnError` lá dentro e a função
    devolvia `{}` — verde em teste de unidade, morta em produção."""
    async def body():
        await _reset_barreira()
        texto = "[Código: BAR1]\nStake: R$ 10,00\nSeleções:\n  • Time A\n"
        await repository.upsert_bilhetes(
            [_row(casa="Bet365", parceiro="Feca [Eu]", codigo_bilhete="BAR1")], "TDonoA")
        assert await repository.registrar_blocos_vistos("TDonoA", "Bet365", texto) == 1

        esperado = repository.hash_bloco(repository.blocos_por_codigo(texto)["BAR1"])
        # sem escopo de conta (comportamento antigo dos chamadores que não têm a conta)
        assert await repository.blocos_conhecidos("TDonoA", None, ["BAR1"]) == {"BAR1": esperado}
        # COM escopo de conta — é esta que a barreira usa, e é esta que morria
        assert await repository.blocos_conhecidos(
            "TDonoA", "Bet365", ["BAR1"], "Feca [Eu]") == {"BAR1": esperado}
        # conta errada não pode entregar o hash: "já tenho" significa "nesta conta"
        assert await repository.blocos_conhecidos(
            "TDonoA", "Bet365", ["BAR1"], "Outra [Conta]") == {}
        # dono errado idem (tenancy)
        assert await repository.blocos_conhecidos(
            "TDonoB", "Bet365", ["BAR1"], "Feca [Eu]") == {}
    _run(body())


def test_hash_sem_bilhete_no_banco_nao_e_conhecido():
    """Costura 3 contra o banco: `/extrair` e `/salvar` são endpoints separados, então o
    hash pode existir para bilhete que nunca chegou à tabela. Sem o JOIN ele ficaria
    invisível para sempre — a barreira o pularia e a aposta nunca entraria."""
    async def body():
        await _reset_barreira()
        texto = "[Código: ORFAO1]\nStake: R$ 10,00\nSeleções:\n  • Time A\n"
        assert await repository.registrar_blocos_vistos("TDonoA", "Bet365", texto) == 1
        assert await repository.blocos_conhecidos(
            "TDonoA", "Bet365", ["ORFAO1"], "Feca [Eu]") == {}
    _run(body())


def test_s447_texto_igual_nao_exige_a_linha_no_banco():
    """s447 (Cloudbet do Feca, 11/11/2026): a pergunta "o texto mudou?" da Ficha
    (`exigir_linha=False`) vê o hash da aposta APAGADA; a barreira (com o JOIN) não vê, e
    por isso nunca pula a apagada. Escopo dono + casa, como a chave do `bloco_visto`."""
    async def body():
        await _reset_barreira()
        texto = "[Código: APAG1]\nStake: R$ 10,00\nStatus: Em aberto\n"
        assert await repository.registrar_blocos_vistos("TDonoA", "Cloudbet", texto) == 1
        esperado = repository.hash_bloco(repository.blocos_por_codigo(texto)["APAG1"])
        assert await repository.blocos_conhecidos(
            "TDonoA", "Cloudbet", ["APAG1"], "Ellen [Eu]") == {}
        assert await repository.blocos_conhecidos(
            "TDonoA", "Cloudbet", ["APAG1"], "Ellen [Eu]", exigir_linha=False) \
            == {"APAG1": esperado}
        assert await repository.blocos_conhecidos(
            "TDonoB", "Cloudbet", ["APAG1"], exigir_linha=False) == {}
        assert await repository.blocos_conhecidos(
            "TDonoA", "Stake.com", ["APAG1"], exigir_linha=False) == {}
    _run(body())


def test_hash_de_leitura_nao_salva_nao_vale_para_pular():
    """s424 (MyStake 308613169): a aposta ABERTA já tem linha no banco, então o JOIN
    sozinho não distingue "li e salvei" de "li e não salvei". A barreira (`gravados=True`)
    só aceita o hash quando o bilhete foi gravado DEPOIS dele; a régua solta (o `iguais`
    da Ficha) continua vendo o hash. Depois do `/salvar` (outro UPSERT), os dois veem."""
    async def body():
        await _reset_barreira()
        texto = "[Código: ABERTA1]\nStake: R$ 10,00\nStatus: Ganhou → W\n"
        await repository.upsert_bilhetes(
            [_row(casa="Bet365", parceiro="Feca [Eu]", codigo_bilhete="ABERTA1")], "TDonoA")
        # a IA leu o bloco novo DEPOIS de a linha existir, e ninguém salvou
        assert await repository.registrar_blocos_vistos("TDonoA", "Bet365", texto) == 1
        esperado = repository.hash_bloco(repository.blocos_por_codigo(texto)["ABERTA1"])
        assert await repository.blocos_conhecidos(
            "TDonoA", "Bet365", ["ABERTA1"], "Feca [Eu]", gravados=True) == {}
        assert await repository.blocos_conhecidos(
            "TDonoA", "Bet365", ["ABERTA1"], "Feca [Eu]") == {"ABERTA1": esperado}
        # o `/salvar` da leitura chega: agora pode pular
        await repository.upsert_bilhetes(
            [_row(casa="Bet365", parceiro="Feca [Eu]", codigo_bilhete="ABERTA1")], "TDonoA")
        assert await repository.blocos_conhecidos(
            "TDonoA", "Bet365", ["ABERTA1"], "Feca [Eu]", gravados=True) == {"ABERTA1": esperado}
    _run(body())


def test_s459_outra_escrita_na_linha_nao_prova_que_a_leitura_chegou():
    """Auditoria de 17/11 (SERVIDOR P10): a prova da barreira era `bilhetes.atualizado_em`, e
    QUALQUER escrita o renova. Aqui: a IA leu o bloco liquidado e ninguém salvou; depois o
    dono rotula o tipster em lote. Antes a barreira passava a pular o bloco e a aposta ficava
    aberta para sempre. Com `lido_em`, só o UPSERT de uma leitura prova."""
    async def body():
        await _reset_barreira()
        texto = "[Código: ABERTA2]\nStake: R$ 10,00\nStatus: Ganhou → W\n"
        await repository.upsert_bilhetes(
            [_row(casa="Bet365", parceiro="Feca [Eu]", codigo_bilhete="ABERTA2")], "TDonoA")
        assert await repository.registrar_blocos_vistos("TDonoA", "Bet365", texto) == 1
        pool = await get_pool()
        bid = await pool.fetchval("SELECT id FROM bilhetes WHERE codigo_bilhete='ABERTA2'")
        await asyncio.sleep(0.01)
        await repository.set_tipster_bulk([bid], "Tipster X", "TDonoA")
        assert await repository.blocos_conhecidos(
            "TDonoA", "Bet365", ["ABERTA2"], "Feca [Eu]", gravados=True) == {}, \
            "o rótulo de tipster não pode valer como leitura gravada"
        await repository.upsert_bilhetes(
            [_row(casa="Bet365", parceiro="Feca [Eu]", codigo_bilhete="ABERTA2")], "TDonoA")
        assert "ABERTA2" in await repository.blocos_conhecidos(
            "TDonoA", "Bet365", ["ABERTA2"], "Feca [Eu]", gravados=True)
    _run(body())


# ── Janela de vida da conta (s322/s323) ──────────────────────────────────────
# Estes três exercem o SCHEMA_SQL de verdade. Sem eles o job de banco só provava que a
# migração NÃO EXPLODE: o backfill roda dentro de um `DO ... EXCEPTION WHEN others` (um erro
# ali faria rollback do schema inteiro), então uma falha sairia como WARNING e o CI ficaria
# verde com a coluna vazia. Engolir a exceção transforma falha em dado ausente — a mesma
# armadilha do `_ptax` da s247; a saída é medir o RESULTADO, não a ausência de erro.

def test_backfill_de_adquirida_em_le_a_data_no_formato_do_BANCO():
    """`bilhetes.data` é TEXT e guarda DD/MM/YYYY (ISO também passa direto — as duas formas
    convivem na coluna). Ler só ISO faria o backfill não achar quase nada e toda conta antiga
    nascer com a janela começando no `criado_em`, que em base importada é a data do IMPORT."""
    async def body():
        await _reset()
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM parceiros WHERE dono = 'TDonoJanela'")
            # Cadastro criado HOJE (como num import), com apostas bem anteriores.
            await conn.execute(
                "INSERT INTO parceiros (dono, casa, nome, adquirida_em) "
                "VALUES ('TDonoJanela', 'Betano', 'Velha [Eu]', NULL)")
            for data in ("15/03/2026", "20/04/2026"):          # formato do banco
                await conn.execute(
                    "INSERT INTO bilhetes (dono, casa, parceiro, assinatura, data, stake, odd, resultado) "
                    "VALUES ('TDonoJanela', 'Betano', 'Velha [Eu]', $1, $2, '10,00', '1,50', 'W')",
                    "sigjanela" + data, data)
            # Conta ISO, para provar que o outro ramo do CASE também é lido.
            await conn.execute(
                "INSERT INTO parceiros (dono, casa, nome, adquirida_em) "
                "VALUES ('TDonoJanela', 'Bet365', 'Iso [Eu]', NULL)")
            await conn.execute(
                "INSERT INTO bilhetes (dono, casa, parceiro, assinatura, data, stake, odd, resultado) "
                "VALUES ('TDonoJanela', 'Bet365', 'Iso [Eu]', 'sigjaneliso', '2026-02-09', '10,00', '1,50', 'W')")
            # Conta que nunca apostou: a janela começa no cadastro.
            await conn.execute(
                "INSERT INTO parceiros (dono, casa, nome, adquirida_em) "
                "VALUES ('TDonoJanela', 'Superbet', 'SemAposta [Eu]', NULL)")

        await init_db()   # é aqui que o backfill roda

        async with pool.acquire() as conn:
            linhas = {r["nome"]: r for r in await conn.fetch(
                "SELECT nome, adquirida_em, criado_em::date AS cad FROM parceiros "
                "WHERE dono = 'TDonoJanela'")}
        assert str(linhas["Velha [Eu]"]["adquirida_em"]) == "2026-03-15", (
            "o backfill não leu DD/MM/YYYY — toda conta antiga nasceria com a janela "
            "começando na data do import")
        assert str(linhas["Iso [Eu]"]["adquirida_em"]) == "2026-02-09", "o ramo ISO não foi lido"
        assert linhas["SemAposta [Eu]"]["adquirida_em"] == linhas["SemAposta [Eu]"]["cad"], (
            "conta sem aposta nenhuma deveria cair no criado_em")
    _run(body())


def test_renovacao_entra_na_lista_da_conta_e_sai_pelo_id():
    """Renovação (s381) é valor + DATA do pagamento, anexada à conta. Cobre o que só o
    banco prova: o JSONB volta como str e a listagem entrega lista, o `||` anexa sem
    apagar a anterior, o DELETE tira só o item do id, e nada disso cruza dono."""
    from datetime import date

    async def body():
        await _reset()
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM parceiros WHERE dono IN ('TDonoRen', 'TOutroRen')")
            pid = await conn.fetchval(
                "INSERT INTO parceiros (dono, casa, nome, adquirida_em) "
                "VALUES ('TDonoRen', 'Superbet', 'c1 [Richard]', CURRENT_DATE) RETURNING id")

        antes = await repository.list_parceiros("TDonoRen")
        assert antes[0]["renovacoes"] == [], "conta nova tem de nascer com lista vazia"

        a = await repository.adicionar_renovacao(pid, "TDonoRen", "350.00", "2026-09-10")
        b = await repository.adicionar_renovacao(pid, "TDonoRen", 90, date(2026, 8, 1).isoformat())
        assert a and b and a["id"] != b["id"]
        assert a == {"id": a["id"], "valor": 350.0, "data": "2026-09-10"}

        ren = (await repository.list_parceiros("TDonoRen"))[0]["renovacoes"]
        assert [r["data"] for r in ren] == ["2026-08-01", "2026-09-10"], "a lista volta ordenada pela data"

        # Outro dono não anexa nem apaga na conta alheia.
        assert await repository.adicionar_renovacao(pid, "TOutroRen", 10, "2026-09-10") is None
        assert not await repository.remover_renovacao(pid, "TOutroRen", a["id"])

        assert await repository.remover_renovacao(pid, "TDonoRen", a["id"])
        ren = (await repository.list_parceiros("TDonoRen"))[0]["renovacoes"]
        assert [r["id"] for r in ren] == [b["id"]], "apagar tirou mais (ou menos) que o item"
        assert not await repository.remover_renovacao(pid, "TDonoRen", a["id"]), \
            "apagar o que já não existe não é sucesso"

        assert await repository.remover_renovacao(pid, "TDonoRen", b["id"])
        ren = (await repository.list_parceiros("TDonoRen"))[0]["renovacoes"]
        assert ren == [], "a lista vazia tem de voltar como [], nunca NULL"

        for ruim in [(0, "2026-09-10"), ("-5", "2026-09-10"), ("abc", "2026-09-10"), (10, "10/09/2026")]:
            with pytest.raises(ValueError):
                await repository.adicionar_renovacao(pid, "TDonoRen", *ruim)
    _run(body())


def test_arquivar_carimba_o_fim_da_janela_e_reativar_apaga():
    """O carimbo é o que faz o custo parar nos períodos seguintes. Arquivar duas vezes não
    pode empurrar o fim para a frente (COALESCE), e reativar tem de reabrir a janela — senão
    a conta volta a ser usada com o custo sumido dos dias em que ela já está em uso."""
    async def body():
        await _reset()
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM parceiros WHERE dono = 'TDonoJanela2'")
            pid = await conn.fetchval(
                "INSERT INTO parceiros (dono, casa, nome, adquirida_em) "
                "VALUES ('TDonoJanela2', 'Betano', 'Conta [Eu]', CURRENT_DATE) RETURNING id")

        assert await repository.arquivar_parceiro(pid, "TDonoJanela2")
        async with pool.acquire() as conn:
            r = await conn.fetchrow("SELECT arquivado, arquivada_em FROM parceiros WHERE id=$1", pid)
        assert r["arquivado"] and r["arquivada_em"] is not None, "arquivar não carimbou o fim"
        primeiro = r["arquivada_em"]

        # Recuar o carimbo e arquivar de novo: o COALESCE tem de PRESERVAR o original.
        async with pool.acquire() as conn:
            await conn.execute(
                "UPDATE parceiros SET arquivada_em = DATE '2026-01-05' WHERE id=$1", pid)
        assert await repository.arquivar_parceiro(pid, "TDonoJanela2")
        async with pool.acquire() as conn:
            de_novo = await conn.fetchval("SELECT arquivada_em FROM parceiros WHERE id=$1", pid)
        assert str(de_novo) == "2026-01-05", "arquivar de novo empurrou o fim da janela"

        assert await repository.reativar_parceiro(pid, "TDonoJanela2")
        async with pool.acquire() as conn:
            r = await conn.fetchrow("SELECT arquivado, arquivada_em FROM parceiros WHERE id=$1", pid)
        assert not r["arquivado"] and r["arquivada_em"] is None, "reativar não reabriu a janela"
        assert primeiro is not None
    _run(body())


def test_editar_parceiro_grava_a_data_de_compra_sem_mexer_em_nada_mais():
    """A data entra como `datetime.date`: coluna DATE + asyncpg que não converte tipo, então
    string crua estouraria DENTRO do driver e viraria 500 na rota (s314). E a escrita mora
    ANTES do atalho de "nada mudou" — trocar só a data é uma edição legítima."""
    from datetime import date

    async def body():
        await _reset()
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM parceiros WHERE dono = 'TDonoJanela3'")
            pid = await conn.fetchval(
                "INSERT INTO parceiros (dono, casa, nome, adquirida_em) "
                "VALUES ('TDonoJanela3', 'Betano', 'Conta [Eu]', CURRENT_DATE) RETURNING id")

        res = await repository.editar_parceiro(pid, "Conta [Eu]", None, "TDonoJanela3", date(2026, 2, 1))
        assert res["ok"], res
        async with pool.acquire() as conn:
            r = await conn.fetchrow("SELECT nome, casa, adquirida_em FROM parceiros WHERE id=$1", pid)
        assert str(r["adquirida_em"]) == "2026-02-01", "a data de compra não foi gravada"
        assert r["nome"] == "Conta [Eu]" and r["casa"] == "Betano", "a edição mexeu no que não devia"

        # None = não mexe (é o que a rota manda quando o campo vem vazio).
        assert (await repository.editar_parceiro(pid, "Conta [Eu]", None, "TDonoJanela3", None))["ok"]
        async with pool.acquire() as conn:
            mantida = await conn.fetchval("SELECT adquirida_em FROM parceiros WHERE id=$1", pid)
        assert str(mantida) == "2026-02-01", "None deveria PRESERVAR a data, não apagá-la"
    _run(body())


def test_migracao_b_adota_orfa_quando_a_odd_so_muda_de_FORMATO():
    """s327 — o fantasma da Betnacional, ponta a ponta.

    A captura de 05/09 perdeu a 11ª coluna e gravou a múltipla do Falkirk SEM código,
    `aberta`, com `odd = "14"`. Em 06/09 o MESMO bilhete voltou liquidado, agora com
    código e `odd = "14,00"`. A Migração B comparava a odd como string CRUA, não adotou
    a órfã, e o bilhete entrou como linha NOVA — a velha ficou `aberta` para sempre.
    """
    async def body():
        await _reset()
        orfa = dict(codigo_bilhete="", resultado="", odd="14",
                    descricao="Falkirk // Wycombe // Preston")
        await repository.upsert_bilhetes([_row(**orfa)], "TDonoOrfa")
        assert await _count("TDonoOrfa") == 1

        # Mesmo bilhete, agora COM código e a odd escrita noutro formato.
        liquidado = dict(codigo_bilhete="NXBNAC1", resultado="L", odd="14,00",
                         descricao="Falkirk // Wycombe // Preston")
        await repository.upsert_bilhetes([_row(**liquidado)], "TDonoOrfa")

        assert await _count("TDonoOrfa") == 1, "duplicou: a órfã não foi adotada"
        r = await _get("TDonoOrfa", "NXBNAC1")
        assert r["resultado"] == "L"
        assert r["extraction_state"] != "aberta", "sobrou fantasma aberto"
    _run(body())


def test_migracao_b_nao_deixa_dois_bilhetes_adotarem_a_mesma_orfa():
    """Uma órfã só pode ser adotada UMA vez (o `pop` do índice).

    Sem isso, dois bilhetes do mesmo lote com data+aposta+stake+odd iguais reivindicariam
    a MESMA linha antiga: a segunda adoção reescreveria a assinatura recém-gravada pela
    primeira. A Migração B não duplica quando erra — ela sequestra.
    """
    async def body():
        await _reset()
        await repository.upsert_bilhetes(
            [_row(codigo_bilhete="", resultado="", odd="14", descricao="Órfã única")],
            "TDonoOrfa2")
        assert await _count("TDonoOrfa2") == 1

        # Dois bilhetes COM código, indistinguíveis pela chave da Migração B.
        await repository.upsert_bilhetes([
            _row(codigo_bilhete="COD-A", resultado="L", odd="14,00", descricao="Bilhete A"),
            _row(codigo_bilhete="COD-B", resultado="W", odd="14,00", descricao="Bilhete B"),
        ], "TDonoOrfa2")

        assert await _count("TDonoOrfa2") == 2, "um adota a órfã, o outro insere"
        pool = await get_pool()
        async with pool.acquire() as conn:
            sem_codigo = await conn.fetchval(
                "SELECT COUNT(*) FROM bilhetes WHERE dono='TDonoOrfa2' AND codigo_bilhete IS NULL")
            assinaturas = await conn.fetchval(
                "SELECT COUNT(DISTINCT assinatura) FROM bilhetes WHERE dono='TDonoOrfa2'")
        assert sem_codigo == 0, "sobrou linha sem código — o fantasma que a s327 caçou"
        assert assinaturas == 2, "as duas linhas colidiram na mesma assinatura"
    _run(body())


def test_upsert_adota_aberta_que_chegou_depois_da_caixa_ligada():
    """s327 — a LIGAÇÃO: `upsert_bilhetes` chama `_caixa_adotar_abertas_tardias`.

    A decisão de quem entra é testada com dublê em `tests/test_caixa_abertas_tardias.py`;
    o que só este harness pega é o fio solto — se alguém remover a chamada do
    `upsert_bilhetes`, lá tudo continua verde e a Caixa volta a nascer torta.

    Cenário medido: Caixa ligada às 03:17:32 com o banco ainda sem aberta nenhuma; o
    `/salvar` das 03:18:19 grava uma aposta capturada às 03:17:27 — antes da ativação.
    """
    from datetime import datetime, timedelta, timezone

    async def body():
        await _reset()
        pool = await get_pool()
        agora = datetime.now(timezone.utc)
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM parceiros WHERE dono = 'TDonoTardia'")
            pid = await conn.fetchval(
                "INSERT INTO parceiros (dono, casa, nome) "
                "VALUES ('TDonoTardia', 'Betnacional', 'Conta [Eu]') RETURNING id")
            # Caixa ligada AGORA, sem nenhuma aberta no banco → abertas_corte vazio.
            mov = await conn.fetchval(
                "INSERT INTO caixa_mov (dono, parceiro_id, tipo, data, valor, abertas_corte) "
                "VALUES ('TDonoTardia', $1, 'inicial', CURRENT_DATE, 1, '{}') RETURNING id", pid)

        # A captura é ANTERIOR à ativação; o /salvar chega depois.
        ins, _upd, ids, _a, _d = await repository.upsert_bilhetes(
            [_row(casa="Betnacional", parceiro="Conta [Eu]", codigo_bilhete="TARDIA1",
                  resultado="", odd="14")],
            "TDonoTardia", criado_base=agora - timedelta(seconds=5))
        assert ins == 1

        async with pool.acquire() as conn:
            lista = await conn.fetchval("SELECT abertas_corte FROM caixa_mov WHERE id=$1", mov)
        assert list(lista or []) == ids, (
            "a aberta que já estava viva no corte não entrou no abertas_corte")

    _run(body())


def test_upsert_nao_adota_aberta_feita_DEPOIS_da_caixa_ligada():
    """O simétrico, e é ele que impede a correção de virar outro erro: o stake dessa
    saiu depois da leitura do saldo, então ela entra pelo P/L — adotá-la faria a
    projeção nascer alta em exatamente um stake."""
    from datetime import datetime, timedelta, timezone

    async def body():
        await _reset()
        pool = await get_pool()
        agora = datetime.now(timezone.utc)
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM parceiros WHERE dono = 'TDonoTardia2'")
            pid = await conn.fetchval(
                "INSERT INTO parceiros (dono, casa, nome) "
                "VALUES ('TDonoTardia2', 'Betnacional', 'Conta [Eu]') RETURNING id")
            mov = await conn.fetchval(
                "INSERT INTO caixa_mov (dono, parceiro_id, tipo, data, valor, abertas_corte) "
                "VALUES ('TDonoTardia2', $1, 'inicial', CURRENT_DATE, 1, '{}') RETURNING id", pid)

        await repository.upsert_bilhetes(
            [_row(casa="Betnacional", parceiro="Conta [Eu]", codigo_bilhete="TARDIA2",
                  resultado="", odd="14")],
            "TDonoTardia2", criado_base=agora + timedelta(minutes=5))

        async with pool.acquire() as conn:
            lista = await conn.fetchval("SELECT abertas_corte FROM caixa_mov WHERE id=$1", mov)
        assert list(lista or []) == [], "adotou aposta feita depois da leitura do saldo"

    _run(body())


# ── Migração B' (s338): o código lido de IMAGEM é adotado pelo código da captura ────
# O caso que abriu a regra: a Blaze do Jonathan. O card estampa um id de 19 dígitos, a
# IA lendo o PRINT erra quase sempre (53 de 55 códigos com comprimento errado) e erra
# DIFERENTE a cada leitura. Como o código entra na assinatura, o mesmo bilhete virou
# 5 linhas. Quando a captura chegou, com o código verdadeiro, ia virar a 6ª.

def _blaze(**kw):
    """Bilhete da Blaze — o formato do caso real (id numérico longo).

    Os campos entram por `dict.update` e não por `**kw` direto: passar `data=` no teste
    colidiria com o `data=` do default (`got multiple values`), e é justamente `data` que
    um dos casos precisa mudar para provar que a adoção não atravessa bilhetes.
    """
    base = dict(casa="Blaze", parceiro="jonathan@x [Pessoal]",
                data="31/08/2026", esporte="Badminton", aposta="ML",
                descricao="Susanto, Yulia Yosephine [Susanto v Pancasari]",
                stake="200,00", odd="1,85", resultado="W")
    base.update(kw)
    return _row(**base)


def test_captura_adota_a_linha_cujo_codigo_veio_de_print():
    """Print grava `codigo_ocr=TRUE` com o código torto; a captura chega com o código
    verdadeiro e ADOTA a linha — uma linha só, agora com o código certo e confiável."""
    async def body():
        await _reset()
        ins, _u, ids, _a, _d = await repository.upsert_bilhetes(
            [_blaze(codigo_bilhete="27062531440244968824")], "TOcrA", codigo_ocr=True)
        assert ins == 1
        r = await _get("TOcrA", "27062531440244968824")
        assert r["codigo_ocr"] is True, "print tem de gravar a procedência do código"

        ins2, upd2, ids2, _a2, _d2 = await repository.upsert_bilhetes(
            [_blaze(codigo_bilhete="2706253144924490123")], "TOcrA")
        assert (ins2, upd2) == (0, 1), "a captura inseriu de novo em vez de adotar"
        assert ids2 == ids, "adotou outra linha física"
        assert await _count("TOcrA") == 1
        novo = await _get("TOcrA", "2706253144924490123")
        assert novo is not None and novo["id"] == ids[0]
        assert novo["codigo_ocr"] is False, "código confirmado pela captura continua suspeito"
    _run(body())


def test_print_nao_adota_print():
    """Duas leituras de imagem são duas incertezas: trocar um código duvidoso por outro
    não torna nenhum dos dois verdadeiro, e escolheria no escuro qual é o dono da linha.
    Aqui as duas linhas coexistem — é o `reparar_duplicatas_codigo_ocr.py` que resolve,
    com olho humano."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes(
            [_blaze(codigo_bilhete="27062531440244968824")], "TOcrB", codigo_ocr=True)
        await repository.upsert_bilhetes(
            [_blaze(codigo_bilhete="2706253144924498034")], "TOcrB", codigo_ocr=True)
        assert await _count("TOcrB") == 2
    _run(body())


def test_captura_nao_adota_quando_ha_dois_candidatos():
    """Ambíguo não vira chute. Duas linhas de print com o mesmo data+aposta+stake+odd não
    dizem qual delas é este bilhete, e adotar a errada não duplica: SEQUESTRA a identidade
    de outro bilhete (o UPDATE reescreve código e assinatura de uma linha existente)."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes(
            [_blaze(codigo_bilhete="27062531440244968824")], "TOcrC", codigo_ocr=True)
        await repository.upsert_bilhetes(
            [_blaze(codigo_bilhete="2706253144924498034")], "TOcrC", codigo_ocr=True)
        ins, _u, _i, _a, _d = await repository.upsert_bilhetes(
            [_blaze(codigo_bilhete="2706253144924490123")], "TOcrC")
        assert ins == 1, "adotou uma das duas candidatas no escuro"
        assert await _count("TOcrC") == 3
    _run(body())


def test_captura_nao_adota_linha_de_outro_bilhete():
    """A chave da adoção é `chave_orfa` (casa+conta+data+aposta+stake+odd). Bilhete de
    outro dia, ou de outra stake, não é este — e adotá-lo apagaria o código de uma linha
    que não tem nada a ver."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes(
            [_blaze(codigo_bilhete="27062531440244968824", data="30/08/2026")],
            "TOcrD", codigo_ocr=True)
        ins, _u, _i, _a, _d = await repository.upsert_bilhetes(
            [_blaze(codigo_bilhete="2706253144924490123")], "TOcrD")
        assert ins == 1
        assert await _count("TOcrD") == 2
        velha = await _get("TOcrD", "27062531440244968824")
        assert velha is not None, "a linha do outro dia perdeu o código"
    _run(body())


def test_linha_sem_codigo_nao_e_marcada_como_ocr():
    """Casa sem marcador grava linha SEM código; ela já é da Migração B. Marcá-la aqui
    encheria o índice da B' de linha que ela nunca vai adotar."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes(
            [_blaze(codigo_bilhete="")], "TOcrE", codigo_ocr=True)
        pool = await get_pool()
        async with pool.acquire() as conn:
            r = await conn.fetchrow("SELECT * FROM bilhetes WHERE dono='TOcrE'")
        assert r["codigo_bilhete"] is None and r["codigo_ocr"] is False
    _run(body())


def test_confianca_do_codigo_so_desce():
    """Linha confirmada pela captura não volta a ser suspeita porque alguém colou um print
    depois. A fórmula é um AND das duas pontas, não um COALESCE."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([_blaze(codigo_bilhete="COD9")], "TOcrF")
        await repository.upsert_bilhetes([_blaze(codigo_bilhete="COD9")], "TOcrF",
                                         codigo_ocr=True)
        r = await _get("TOcrF", "COD9")
        assert r["codigo_ocr"] is False
    _run(body())


def test_codigos_em_outra_conta_so_conta_o_que_esta_la_e_nao_aqui():
    """A consulta da trava de conta errada (s388), contra o Postgres.

    Três fronteiras: o código tem de estar noutra conta do MESMO dono e casa; código que
    também está nesta conta não conta (herança de captura errada antiga, senão a
    recaptura certa seria recusada); e casa/dono diferentes não se misturam."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([
            _row(casa="Superbet", parceiro="erick [A]", codigo_bilhete="SB1"),
            _row(casa="Superbet", parceiro="erick [A]", codigo_bilhete="SB2"),
            _row(casa="Superbet", parceiro="erick [A]", codigo_bilhete="SB3"),
            # SB3 também mora na conta que captura: não pode contar contra ela
            _row(casa="Superbet", parceiro="mama [R]", codigo_bilhete="SB3"),
            # mesmo código noutra CASA não é a mesma aposta
            _row(casa="Betano", parceiro="erick [A]", codigo_bilhete="SB4"),
        ], "TDonoA")
        # mesmo código noutro DONO: tenancy
        await repository.upsert_bilhetes(
            [_row(casa="Superbet", parceiro="erick [A]", codigo_bilhete="SB5")], "TDonoB")

        lote = ["SB1", "SB2", "SB3", "SB4", "SB5", "NOVO"]
        assert await repository.codigos_em_outra_conta(
            lote, "TDonoA", "Superbet", "mama [R]") == {"erick [A]": 2}
        # da própria conta que tem os códigos, nada é "de outra conta"
        assert await repository.codigos_em_outra_conta(
            ["SB1", "SB2"], "TDonoA", "Superbet", "erick [A]") == {}
        assert await repository.codigos_em_outra_conta(
            [], "TDonoA", "Superbet", "mama [R]") == {}
    _run(body())


# ── Freebet (s392, `MASTER_RESULTADO §5.8`) ───────────────────────────────────
#
# A coluna `stake_freebet` só PREENCHE: a parte da casa numa aposta não muda depois de feita.
# Duas coisas que só o Postgres prova: o NUMERIC aceita o que o `_freebet_da_linha` manda
# (Decimal), e o COALESCE vale em linha JÁ RESOLVIDA — é assim que a recaptura marca o
# histórico — sem que uma recaptura sem a marca (extensão velha, print) a apague.

def test_freebet_grava_e_recaptura_sem_marca_nao_apaga():
    async def body():
        await _reset()
        fb = {"FB1": "45,00"}
        await repository.upsert_bilhetes([_row(codigo_bilhete="FB1", stake="45,00",
                                               resultado="L")], "TDonoA", freebets=fb)
        r = await _get("TDonoA", "FB1")
        assert str(r["stake_freebet"]) == "45.00"
        await repository.upsert_bilhetes([_row(codigo_bilhete="FB1", stake="45,00",
                                               resultado="L")], "TDonoA")
        r = await _get("TDonoA", "FB1")
        assert str(r["stake_freebet"]) == "45.00"
        assert r["stake"] == "45,00"                        # o stake continua CHEIO
    _run(body())


def test_freebet_marca_linha_ja_resolvida_na_recaptura():
    async def body():
        await _reset()
        await repository.upsert_bilhetes([_row(codigo_bilhete="FB2", stake="45,00",
                                               resultado="L")], "TDonoA")
        assert (await _get("TDonoA", "FB2"))["stake_freebet"] is None
        await repository.upsert_bilhetes([_row(codigo_bilhete="FB2", stake="45,00",
                                               resultado="L")], "TDonoA",
                                         freebets={"FB2": "45,00"})
        assert str((await _get("TDonoA", "FB2"))["stake_freebet"]) == "45.00"
        assert await _count("TDonoA") == 1
    _run(body())


def test_ficha_sombra_grava_aceita_e_recusada_e_nao_duplica():
    """Ficha Sharpen em modo sombra (s409): o INSERT real, com os tipos que o asyncpg exige
    (`TEXT[]` como lista, `JSONB` como texto). Mesma Ficha duas vezes não duplica; impressão
    nova entra como linha nova; recusada fica gravada com o motivo e também não duplica."""
    import ficha

    async def body():
        await init_db()
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("TRUNCATE ficha_sombra RESTART IDENTITY")
        boa = {"codigo": "C1", "impressao": "i1", "status": "ganha"}
        ruim = {"codigo": "C2", "status": "won"}
        regs = [ficha._registro(boa, []), ficha._registro(ruim, ["status desconhecido: 'won'"])]
        assert await ficha.gravar("TDonoA", "DEXSPORT", "conta [Op]", "0.7.51", "dexsport.io",
                                  regs) == 2
        assert await ficha.gravar("TDonoA", "DEXSPORT", "conta [Op]", "0.7.51", "dexsport.io",
                                  regs) == 0
        nova = ficha._registro(dict(boa, impressao="i2"), [])
        assert await ficha.gravar("TDonoA", "DEXSPORT", "conta [Op]", "", "", [nova]) == 1
        async with pool.acquire() as conn:
            linhas = await conn.fetch(
                "SELECT casa, parceiro, codigo, aceita, motivos, ficha->>'status' st "
                "FROM ficha_sombra ORDER BY id")
        assert [(l["codigo"], l["aceita"]) for l in linhas] == [("C1", True), ("C2", False),
                                                                ("C1", True)]
        assert linhas[1]["motivos"] == ["status desconhecido: 'won'"]
        assert linhas[1]["st"] == "won" and linhas[0]["parceiro"] == "conta [Op]"
    _run(body())


def test_captura_crua_grava_uma_vez_e_cru_mudado_vira_linha_nova():
    """O cru da casa (s409): JSONB como texto, `removidos` como lista; cru igual não grava de
    novo (devolve None), cru mudado entra como linha nova, e a Ficha aponta o `cru_id`."""
    import cru as _cru
    import ficha

    async def body():
        await init_db()
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("TRUNCATE captura_crua RESTART IDENTITY")
            await conn.execute("TRUNCATE ficha_sombra RESTART IDENTITY")
        bilhete = {"id": "1d15646f-c666", "amount": 40, "payout": 158.8}
        item = {"codigo": bilhete["id"], "cru": bilhete, "hash": _cru.impressao(bilhete),
                "removidos": ["user"]}
        ids = await ficha.gravar_cru("TDonoA", "DEXSPORT", "conta [Op]", "dx", "0.7.52",
                                     "dexsport.io", [item])
        assert ids[0] is not None
        # s459 (ESCALA A9): cru igual ainda NÃO processado (a requisição morreu no meio) volta
        # para ser processado; depois de marcado, o igual devolve None como antes.
        assert await ficha.gravar_cru("TDonoA", "DEXSPORT", "conta [Op]", "dx", "", "",
                                      [item]) == ids
        await ficha.marcar_processados(ids)
        assert await ficha.gravar_cru("TDonoA", "DEXSPORT", "conta [Op]", "dx", "", "",
                                      [item]) == [None]
        mudado = dict(bilhete, payout=0)
        ids2 = await ficha.gravar_cru("TDonoA", "DEXSPORT", "conta [Op]", "dx", "", "",
                                      [dict(item, cru=mudado, hash=_cru.impressao(mudado))])
        assert ids2[0] is not None and ids2[0] != ids[0]
        reg = ficha._registro({"codigo": bilhete["id"], "impressao": "i"}, [], ids[0])
        assert await ficha.gravar("TDonoA", "DEXSPORT", "conta [Op]", "", "", [reg]) == 1
        async with pool.acquire() as conn:
            linhas = await conn.fetch("SELECT codigo, removidos, cru->>'payout' p "
                                      "FROM captura_crua ORDER BY id")
            cru_id = await conn.fetchval("SELECT cru_id FROM ficha_sombra")
        assert [(l["codigo"], l["p"]) for l in linhas] == [("1d15646f-c666", "158.8"),
                                                          ("1d15646f-c666", "0")]
        assert linhas[0]["removidos"] == ["user"] and cru_id == ids[0]
    _run(body())


# ── Virada da Ficha (`03_REGUA_NUMEROS §7`, s409): os 3 bilhetes chegam ao banco ──────────
# Mutações provadas contra este harness (Postgres local de teste, 12/10/2026; ver o
# cabeçalho de `tests/test_virada.py`):
#   A. a virada não grava a aceita (`gravar_aceitas` devolve 0)  → tres_bilhetes vermelho
#   B. a rota só monta a Ficha com a sombra ligada (sem o `or`)  → tres_bilhetes vermelho
#   C. o `/salvar` sem a `origem` da Ficha                        → tres_bilhetes vermelho
#   D. a virada ignora a chave (grava sempre)                     → desligada[VAVADA] vermelho
#      (escapava enquanto o caso "desligada" rodava com a sombra também desligada: a Ficha
#      nem era montada. O estado de produção é sombra LIGADA e virada desligada.)
#   s411 (dicionário e D10, mesmo Postgres local):
#   E. a virada grava mesmo com termo fora do dicionário          → termo_fora vermelho
#   s411, 2ª rodada (a aposta sai da IA na origem, enquanto aberta; D10 = não reescrever a
#   LIQUIDADA):
#   G. sem o filtro de liquidada (`_liquidados` vazio)            → d10_liquidada vermelho
#   H. o pré-dedup não corta o que a Ficha resolveu               → aberta_sai_da_ia vermelho
#   I. o /extrair não lê o cru guardado (só a rota grava)         → cru_guardado vermelho
#   O. a semente vota na linha gravada pela Ficha                 → virada_semente_nao_vota vermelho
#   s412 (furo N3, motivos, dicionário; 13/10/2026). O teste do N3 foi escrito ANTES da correção
#   e falhava (a IA recebia `[]`):
#   P. sem a checagem do cru velho (N3)                         → n3_texto_mudou vermelho
#   Q. a Ficha não grava o `bloco_visto` do que resolveu        → n3_texto_igual vermelho
#   S. o motivo não vai ao `virada_log`                         → n3_texto_mudou vermelho
#   Y. a aposta editada à mão vota                              → semente_ignora_aposta_editada vermelho
#   AH. o texto (`sombra_rotulos`) da aposta editada vota       → semente_ignora_aposta_editada vermelho
#   AA. o conserto mexe no mês passado                          → corrigir_termo vermelho
#   AB. o conserto passa por cima da correção manual            → corrigir_termo vermelho
#   AC. o conserto aceita valor fora do Master                  → corrigir_termo vermelho
#   AD. a semente não roda depois da IA                         → semente_roda_logo_depois vermelho
#   AE. sem `semente_log`                                       → semente_ignora + semente_roda vermelhos
#   s413 (dicionário de descrição; 13/10/2026):
#   D3. a semente não aprende a descrição da IA                 → virada_descricao_nova vermelho
#   D4. a semente não regrava a descrição do mês corrente       → semente_regrava_a_descricao vermelho
#   D5. a regravação mexe no mês passado                        → semente_regrava_a_descricao vermelho
#   D6. o motivo `descrição fora do dicionário` não vai ao log   → virada_descricao_nova vermelho

_VIRADA = ("5508528206", "5504514128", "5500000003")     # aceita, recusada, sem cru


def _virada_cenario(monkeypatch, chave, sombra="", termos=True, aberta=False):
    import json as _json
    from pathlib import Path
    from types import SimpleNamespace

    import ficha
    import main

    crus = _json.loads((Path(__file__).resolve().parent / "ficha_crus_familias.json")
                       .read_text(encoding="utf-8"))
    sess = SimpleNamespace(dono="TDonoV", casa_key="VAVADA", casa=main._casa_display("VAVADA"),
                           parceiro="conta [Op]")
    monkeypatch.setattr(ficha._captura, "sessao_por_token", lambda t: sess)
    monkeypatch.setattr(ficha._captura, "registrar_versao", lambda s, v: None)
    monkeypatch.setenv("FICHA_SOMBRA_CASAS", sombra)
    monkeypatch.delenv("CRU_CAPTURA_DESLIGADA", raising=False)
    monkeypatch.setenv("FICHA_CASAS_VIRADAS", chave)
    # s417 (D30): o cru da Vavada diz USD, e a moeda do cru vence a da conta; a cotação é fixa
    # (5,0) para o cenário não depender da rede: a stake 25 USD grava R$ 125,00.
    from unittest.mock import AsyncMock
    monkeypatch.setattr(main._cambio, "carregar", AsyncMock(return_value=None))
    monkeypatch.setattr(main._cambio, "cotacao", lambda m, iso: 1.0 if m == "BRL" else 5.0)
    aceita, recusada, _ = _VIRADA
    cru_aceita = dict(crus[aceita], status=0) if aberta else crus[aceita]
    payload = {"token": "t", "versao": "0.7.51", "familia": "vb", "itens": [
        {"codigo": aceita, "cru": cru_aceita},
        {"codigo": recusada, "cru": dict(crus[recusada], status=7)}]}   # status 7: recusa
    # O lote de TEXTO da mesma captura: os 3 bilhetes, como o SharpenUp manda sempre.
    texto = "\n\n".join(f"[Código: {c}]\nStake: 10\nStatus: Perdido\n" for c in _VIRADA)
    # Dicionário (s411): os termos da aceita, com o par que a semente daria. Sem eles, a
    # aceita vai para a IA (termo fora do dicionário).
    import dicionario
    from adaptadores import vb
    chaves = dicionario.chaves(vb.adaptar(crus[aceita], "VAVADA")) if termos else []
    sess.termos = [("VAVADA", t, k, "Futebol" if t == "esporte" else "Total de Escanteios")
                   for t, k in chaves]
    # s413: o dicionário de DESCRIÇÃO das duas pernas da aceita (o que a IA ensinou)
    if termos:
        sess.termos += [("VAVADA", "descricao", k, v) for k, v in _DESC_ACEITA.items()]
    return sess, payload, texto


_DESC_ACEITA = {"sporttypeid 1 | total cantos": "{ou} Escanteios",
                "sporttypeid 19 | handicap de sets": "{ent} {hc} Sets"}
_IA_ACEITA = ("Over 11.5 Escanteios [Vicenza v Pisa] // "
              "Haro Rioja (F) +1.5 Sets [Haro Rioja (F) v Haris (F)]")


async def _virada_ponta_a_ponta(sess, payload, texto, antes=None, virar_no_extrair=None,
                                na_espera=None):
    """Rota da Ficha → `/extrair` (o pré-dedup de sempre) → IA dublê → `/salvar`.
    `antes` = linha que a IA já tinha gravado (código, resultado). `virar_no_extrair` = a
    chave passa a valer só DEPOIS da rota (o cru chegou antes da virada). `na_espera` (RC44) =
    a corrida: a rota do cru roda DENTRO da espera do `/extrair` (`virada.esperar_cru`), depois
    do primeiro "já no banco", seguida de `na_espera()`."""
    import os
    import ficha
    import main

    await _reset()
    pool = await get_pool()
    async with pool.acquire() as conn:
        for t in ("captura_crua", "ficha_sombra", "bloco_visto", "dicionario_termos",
                  "ficha_virada", "virada_log", "sombra_rotulos", "vigia_ficha"):
            await conn.execute(f"TRUNCATE {t}")
        for casa, tipo, termo, sharpen in getattr(sess, "termos", []):
            await conn.execute("INSERT INTO dicionario_termos (casa, tipo, termo_casa, "
                               "termo_sharpen) VALUES ($1, $2, $3, $4) ON CONFLICT DO NOTHING",
                               casa, tipo, termo, sharpen)
    if antes:
        cod, res = antes
        await main.gravar_tsv(main.SalvarRequest(
            tsv=f"10/10/2026\tFutebol\t\t{sess.casa}\t{sess.parceiro}\tML\tTime A [A vs B]"
                f"\t10\t2\t{res}\t{cod}", casa=sess.casa, parceiro=sess.parceiro),
            sess.dono, sess.dono)
    import virada
    espera_real = virada.esperar_cru
    if na_espera is None:
        resp = await ficha.receber(payload)
    else:
        resp = {}

        async def _corrida(dono, casa_key, *a, **k):
            resp.update(await ficha.receber(payload))
            await na_espera()
            return 0.0
        virada.esperar_cru = _corrida
    if virar_no_extrair is not None:
        os.environ["FICHA_CASAS_VIRADAS"] = virar_no_extrair
    try:
        para_ia, cortados = await main._dedup_superbet_text(texto, sess.dono, sess.casa,
                                                            sess.parceiro)
    finally:
        virada.esperar_cru = espera_real
    lidos = repository.codigos_do_texto(para_ia)
    tsv = "\n".join(f"10/10/2026\tFutebol\t\t{sess.casa}\t{sess.parceiro}\tML\t"
                    f"Time A [A vs B]\t10\t2\tL\t{c}" for c in lidos)
    if lidos:                         # lote vazio não vai ao `/salvar` (a extensão não manda)
        await main.gravar_tsv(main.SalvarRequest(tsv=tsv, casa=sess.casa,
                                                 parceiro=sess.parceiro), sess.dono, sess.dono)
    await asyncio.sleep(0.1)          # a métrica vai por `_fire`
    async with pool.acquire() as conn:
        banco = {r["codigo_bilhete"]: (r["origem"], r["resultado"]) for r in await conn.fetch(
            "SELECT codigo_bilhete, origem, resultado FROM bilhetes WHERE dono = $1", sess.dono)}
        sess.log = [dict(r) for r in await conn.fetch(
            "SELECT capturadas, ja_no_banco, pela_ficha, para_ia FROM virada_log")]
    return resp, sorted(lidos), cortados, banco


def test_virada_tres_bilhetes_chegam_ao_banco(monkeypatch):
    """Casa virada: a Ficha aceita grava pela Ficha e SAI do lote da IA; a recusada vai para a
    IA pelo texto. D39 (s438): a SEM cru não vai mais à IA; fica pendente com o aviso "captura
    incompleta". Nenhum some: dois no banco, o terceiro pendente e avisado."""
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA")
    resp, lidos, cortados, banco = _run(_virada_ponta_a_ponta(sess, payload, texto))
    assert resp["fichas"] == {"aceitas": 1, "recusadas": 1} and resp["na_planilha"] == 1
    assert (lidos, cortados) == ([recusada], 2)
    assert banco == {aceita: ("ficha", "W"), recusada: ("extracao", "L")}
    assert _run(_avisos_ficha(sess.dono)) == {sem_cru: "captura_incompleta"}


def test_rc44_corrida_da_rota_do_cru_com_o_extrair(monkeypatch):
    """RC44 (parecer 023 §2.3, a 20BET do Gabriel em 06/11/2026): o `/extrair` calcula o "já no
    banco" ANTES de esperar o cru; a rota do cru grava a aceita LIQUIDADA nesse meio-tempo e a
    `aplicar` a pula (`_liquidados`) sem motivo. Ela ia à IA à toa. Depois da espera, o
    `/extrair` pergunta de novo, com a mesma função e o mesmo filtro de conta.

    E a outra metade: na mesma janela, o código da recusada é gravado noutra CONTA do mesmo
    dono e casa. Aqui ele continua indo à IA e entra na conta certa; com o `_liquidados` da
    virada (sem filtro de conta) ele sumiria do lote desta.
    Mutações (s449, detectadas): R1 sem a segunda conferência (a aceita vai à IA), R2 a
    segunda conferência sem a conta (a recusada some do lote).
    Não cobre: a espera de verdade (o dublê de `esperar_cru` roda a rota do cru dentro dela)."""
    import main
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA")
    outra = "outra [Op]"

    async def na_espera():
        await main.gravar_tsv(main.SalvarRequest(
            tsv=f"10/10/2026	Futebol		{sess.casa}	{outra}	ML	Time A [A vs B]"
                f"	10	2	L	{recusada}", casa=sess.casa, parceiro=outra),
            sess.dono, sess.dono)
    resp, lidos, cortados, banco = _run(_virada_ponta_a_ponta(sess, payload, texto,
                                                              na_espera=na_espera))
    assert resp["fichas"] == {"aceitas": 1, "recusadas": 1} and resp["na_planilha"] == 1
    assert lidos == [recusada], "a liquidada pela rota do cru na espera não vai à IA"
    assert cortados == 2
    async def linhas():
        pool = await get_pool()
        async with pool.acquire() as conn:
            return sorted(tuple(r.values()) for r in await conn.fetch(
                "SELECT codigo_bilhete, parceiro, origem, resultado FROM bilhetes "
                "WHERE dono = $1", sess.dono))
    assert _run(linhas()) == sorted([
        (aceita, sess.parceiro, "ficha", "W"),
        (recusada, sess.parceiro, "extracao", "L"),
        (recusada, outra, "extracao", "L")])
    assert sess.log == [{"capturadas": 3, "ja_no_banco": 1, "pela_ficha": 0, "para_ia": 1}]


def test_liquidada_em_outra_conta_vai_a_ia_com_motivo_proprio(monkeypatch):
    """s449 (ponto 2 da RC44): o código liquidado noutra CONTA do mesmo dono e casa, e não nesta,
    vai à IA nesta conta (o pré-dedup filtra a conta), mas a `aplicar` o pulava sem motivo e a
    `virada_log` o contava como "à IA sem motivo", junto da corrida. Agora leva
    `liquidada em outra conta` (coluna `outra_conta`). O liquidado NESTA conta continua sem
    motivo (ele não vai à IA: o pré-dedup e a RC44 o tiram).
    Mutações (s449, detectadas): O1 sem o motivo (volta a pular calado), O2 a divisão sem a
    conta (o liquidado nesta conta ganha o motivo).
    Não cobre: a IA (dublê) nem a Ficha gravando o código noutra conta (D10: ela não grava)."""
    import main
    import virada
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA")
    outra = "outra [Op]"

    async def na_espera():
        await main.gravar_tsv(main.SalvarRequest(
            tsv=f"10/10/2026	Futebol		{sess.casa}	{outra}	ML	Time A [A vs B]"
                f"	10	2	L	{recusada}", casa=sess.casa, parceiro=outra),
            sess.dono, sess.dono)
    _, lidos, _, _ = _run(_virada_ponta_a_ponta(sess, payload, texto, na_espera=na_espera))
    assert lidos == [recusada]

    async def ler():
        # a `aplicar` direto, com dois liquidados: a aceita (nesta conta, pela rota do cru) e um
        # código só na outra (a recusada já entrou nesta conta pela IA dublê)
        so_na_outra = "5500000099"
        await main.gravar_tsv(main.SalvarRequest(
            tsv=f"10/10/2026	Futebol		{sess.casa}	{outra}	ML	Time A [A vs B]"
                f"	10	2	L	{so_na_outra}", casa=sess.casa, parceiro=outra),
            sess.dono, sess.dono)
        pool = await get_pool()
        async with pool.acquire() as conn:
            log = dict(await conn.fetchrow("SELECT outra_conta, ficha_recusada FROM virada_log"))
            _, fica = await virada.aplicar(conn, sess.dono, "VAVADA", sess.casa, sess.parceiro,
                                           {aceita: (None, ["x"]), so_na_outra: (None, ["x"])})
            return log, fica, so_na_outra
    log, fica, so_na_outra = _run(ler())
    assert log == {"outra_conta": 1, "ficha_recusada": 0}
    assert fica == {so_na_outra: virada.OUTRA_CONTA}, "o liquidado nesta conta não ganha motivo"


def test_virada_semente_nao_vota_na_linha_da_propria_ficha(monkeypatch):
    """O esporte da linha `origem='ficha'` saiu do dicionário: votar nela seria o dicionário
    votando em si mesmo. A aceita gravada pela Ficha fica sem par; a linha da IA vota."""
    import dicionario
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA")
    _run(_virada_ponta_a_ponta(sess, payload, texto))

    async def fontes():
        pool = await get_pool()
        async with pool.acquire() as conn:
            return (await dicionario.pares(conn))[2]
    assert _run(fontes()) == {"sem par": 1, "texto (esporte)": 0}


def test_virada_metrica_por_captura(monkeypatch):
    """Métrica de cada virada (Feca, 12/10): capturadas, quantas a IA não leu, quantas foram."""
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA")
    _run(_virada_ponta_a_ponta(sess, payload, texto))
    # D39 (s438): o código SEM cru não vai mais à IA; fica pendente ("captura incompleta").
    assert sess.log == [{"capturadas": 3, "ja_no_banco": 1, "pela_ficha": 0, "para_ia": 1}]


def test_virada_aberta_sai_da_ia_na_origem(monkeypatch):
    """A Ficha aceita grava a aposta ABERTA, e o pré-dedup a tira do lote da IA."""
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA", aberta=True)
    resp, lidos, cortados, banco = _run(_virada_ponta_a_ponta(sess, payload, texto))
    assert resp["na_planilha"] == 1 and banco[aceita] == ("ficha", None)
    # D39 (s438): o código SEM cru não vai mais à IA; fica pendente ("captura incompleta").
    assert (lidos, cortados) == ([recusada], 2)
    assert sess.log == [{"capturadas": 3, "ja_no_banco": 0, "pela_ficha": 1, "para_ia": 1}]


def test_virada_cru_guardado_antes_da_virada(monkeypatch):
    """A extensão não reenvia cru igual: o cru que chegou ANTES da virada (só sombra) é lido
    no `/extrair` e a Ficha grava a aposta. Sem isso a aberta antiga ficaria com a IA."""
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "", sombra="VAVADA")
    resp, lidos, cortados, banco = _run(_virada_ponta_a_ponta(
        sess, payload, texto, virar_no_extrair="VAVADA"))
    assert resp["na_planilha"] == 0
    # D39 (s438): o código SEM cru não vai mais à IA; fica pendente ("captura incompleta").
    assert banco[aceita] == ("ficha", "W") and (lidos, cortados) == ([recusada], 2)


def test_virada_termo_fora_do_dicionario_vai_para_a_ia(monkeypatch):
    """Regra do Feca (12/10): termo sem par conhecido vai para a IA, como hoje. A Ficha é
    aceita e guardada, mas não vai à planilha; a IA lê os três."""
    resp, lidos, cortados, banco = _run(_virada_ponta_a_ponta(
        *_virada_cenario(monkeypatch, "VAVADA", termos=False)))
    assert resp["fichas"] == {"aceitas": 1, "recusadas": 1} and resp["na_planilha"] == 0
    # D39 (s438): o código SEM cru não vai mais à IA; fica pendente ("captura incompleta").
    assert (lidos, cortados) == (sorted(_VIRADA[:2]), 1)
    assert {o for o, _ in banco.values()} == {"extracao"} and len(banco) == 2


def test_virada_aberta_da_ia_passa_para_a_ficha(monkeypatch):
    """Aposta ABERTA que a IA gravou antes da virada passa para a Ficha na próxima captura: a
    Ficha grava o resultado (a linha mantém a origem de quem a criou) e o código sai do lote."""
    aceita, recusada, sem_cru = _VIRADA
    resp, lidos, cortados, banco = _run(_virada_ponta_a_ponta(
        *_virada_cenario(monkeypatch, "VAVADA"), antes=(aceita, "")))
    assert resp["na_planilha"] == 1
    # D39 (s438): o código SEM cru não vai mais à IA; fica pendente ("captura incompleta").
    assert (lidos, cortados) == ([recusada], 2)
    assert banco[aceita] == ("extracao", "W") and len(banco) == 2


def test_virada_d10_liquidada_nao_e_reescrita(monkeypatch):
    """D10 (Feca, 12/10): "não mexer no passado é não ir futricar as apostas de mês passado".
    A LIQUIDADA no banco fica como está, e a IA não a lê.

    s460: o banco diz W (com outra odd) e a Ficha diz W: mesma CLASSE. Até aqui o cenário era
    banco L × Ficha W, que desde a s448 é RELIQUIDAÇÃO (a casa trocou a classe) e é regravado
    de propósito. O teste só passava com sobra de outro teste: o `_reset` não limpava
    `correcoes`, e com `RESTART IDENTITY` a correção HUMANA do teste da s448 caía no mesmo
    `bilhete_id` e segurava a regravação. Em banco novo (o CI) falhava sempre."""
    aceita, recusada, sem_cru = _VIRADA
    resp, lidos, cortados, banco = _run(_virada_ponta_a_ponta(
        *_virada_cenario(monkeypatch, "VAVADA"), antes=(aceita, "W")))
    assert resp["na_planilha"] == 0
    # D39 (s438): o código SEM cru não vai mais à IA; fica pendente ("captura incompleta").
    assert (lidos, cortados) == ([recusada], 2)
    assert banco[aceita] == ("extracao", "W")


# ── s465 (E1.2, CopaWin): a aberta pela Ficha nunca rebaixa linha resolvida ────────────────
# Condição (c) da consultoria. O cru é o REAL do 836516 (Jonathan, `pending`, a aposta que a IA
# gravou W em 23/11/2026; `tests/fixtures/cw_multipla_s465.json`). Caminho real: rota do cru
# (`ficha.receber` → `virada.aplicar`) → pré-dedup do `/extrair` → IA dublê → `/salvar`.
# DUAS camadas seguram, e as mutações (Postgres local, 22/11/2026) medem cada uma:
#   CW1. `virada._liquidados` vazio: a Ficha manda a aberta ao `/salvar` (na_planilha 1), e o
#        UPSERT ("vazio nunca rebaixa") mantém W/resolvida  → nao_rebaixa vermelho (na_planilha)
#   CW1b. só o UPSERT rebaixando (resultado = EXCLUDED, estado sem a trava): ESCAPA, inócua
#        neste caminho, porque o `_liquidados` não deixa a aberta chegar ao `/salvar`
#   CW2. as duas fora: a linha vira ('extracao', None, 'aberta')  → nao_rebaixa vermelho (estado)
#   CW3. a aberta volta a recusar no `cw.py`                     → os dois vermelhos
def _cw_aberta_cenario(monkeypatch):
    import json as _json
    from pathlib import Path
    from types import SimpleNamespace

    import ficha
    import main

    fx = _json.loads((Path(__file__).resolve().parent / "fixtures" / "cw_multipla_s465.json")
                     .read_text(encoding="utf-8"))
    cod = "836516"
    cru = fx["aberta_simples"][cod]["cru"]
    sess = SimpleNamespace(dono="TDonoCW", casa_key="COPAWIN", casa=main._casa_display("COPAWIN"),
                           parceiro="Richard [Richard]")
    monkeypatch.setattr(ficha._captura, "sessao_por_token", lambda t: sess)
    monkeypatch.setattr(ficha._captura, "registrar_versao", lambda s, v: None)
    monkeypatch.setenv("FICHA_SOMBRA_CASAS", "")
    monkeypatch.delenv("CRU_CAPTURA_DESLIGADA", raising=False)
    monkeypatch.setenv("FICHA_CASAS_VIRADAS", "COPAWIN")
    sess.termos = [("COPAWIN", "esporte", "futebol", "Futebol"),
                   ("COPAWIN", "categoria", "resultado final ({n} min)", "ML"),
                   ("COPAWIN", "categoria", "resultado final ({n} min) | {ent}", "ML")]
    payload = {"token": "t", "versao": "0.7.92", "familia": "cw",
               "itens": [{"codigo": cod, "cru": cru}]}
    texto = (f"[Código: {cod}]\nStake: R$ 187,00\n"
             "Status: em aberto (aguardando resultado — NÃO liquidar; sem resultado)\n")
    return sess, payload, texto, cod


async def _estado_da_linha(dono, cod):
    pool = await get_pool()
    async with pool.acquire() as conn:
        r = await conn.fetchrow("SELECT origem, resultado, extraction_state FROM bilhetes "
                                "WHERE dono = $1 AND codigo_bilhete = $2", dono, cod)
    return tuple(r) if r else None


def test_cw_aberta_nao_rebaixa_linha_resolvida(monkeypatch):
    sess, payload, texto, cod = _cw_aberta_cenario(monkeypatch)
    resp, lidos, _cortados, banco = _run(_virada_ponta_a_ponta(sess, payload, texto,
                                                               antes=(cod, "W")))
    assert resp["fichas"] == {"aceitas": 1, "recusadas": 0}     # a aberta monta na Ficha
    # O ESTADO da linha primeiro: é ele que a condição (c) pede, e é por ele que as mutações
    # do cabeçalho se medem (a asserção do `na_planilha` mediria só a 1ª camada).
    assert _run(_estado_da_linha(sess.dono, cod)) == ("extracao", "W", "resolvida")
    assert resp["na_planilha"] == 0 and lidos == []


def test_cw_aberta_sem_linha_entra_aberta_pela_ficha(monkeypatch):
    """Controle do teste acima: sem a linha resolvida, o MESMO cru grava pela Ficha, aberto.
    Sem ele, o teste de cima passaria com a aberta nem chegando à planilha."""
    sess, payload, texto, cod = _cw_aberta_cenario(monkeypatch)
    resp, lidos, _cortados, banco = _run(_virada_ponta_a_ponta(sess, payload, texto))
    assert resp["na_planilha"] == 1 and lidos == []
    origem, resultado, estado = _run(_estado_da_linha(sess.dono, cod))
    assert (origem, resultado or "", estado) == ("ficha", "", "aberta")


# ── s465 (E1.3 passo 2, Stake.com): a props ABERTA pela Ficha, com o UUID como código ─────────
# Crus REAIS do par fbc8f266 (`tests/fixtures/stc_props_aberta_s465.json`): a aberta (lista de
# abertas, sem `iid`, código = UUID do `bet.id`) e a liquidada da MESMA aposta (691539512, L).
# A moeda vai a `brl` nos dois crus (só aqui): a conta do teste é em real e o câmbio buscaria
# cotação na rede; o que se prova é a identidade da linha, não o dinheiro.
# Caminho real: rota do cru (`ficha.receber` → `virada.aplicar`) → pré-dedup do `/extrair` →
# IA dublê → `/salvar` (Migração C pelo `aliases_do_cru`). Mutações (Postgres local, 23/11/2026,
# 6 de 6 detectadas):
#   S1. sem o `if cod in atrasadas` na `aplicar`               → atrasada e mesmo_lote vermelhos
#   S2. `codigos_irmaos` devolvendo {}                         → atrasada e mesmo_lote vermelhos
#   S3. `stc.aliases` devolvendo []                            → adota, atrasada e mesmo_lote
#   S4. `_codigo_da_aberta` devolvendo ""                      → controle, adota e atrasada
#   S5. sem a Migração C no UPSERT (o laço dos aliases)         → adota vermelho
#   S6. `virada._liquidados` vazio (a camada do E1.2)           → nao_rebaixa vermelho (na_planilha)
#   S7. a atrasada contada como `pela_ficha` no `main` (condição da consultoria), e as três
#       pontas do caminho da contagem: `aplicar` sem preencher `atrasadas_out`, `resolver_no_
#       extrair` sem repassar ao `info`, `registrar` sem receber `atrasadas` → cada uma deixa
#       atrasada e mesmo_lote vermelhos (`virada_log.pela_ficha` / `aberta_atrasada`; 4 de 4)
# O QUE NÃO COBRE: a falha da consulta das irmãs (`sem_conferir`, a aberta vai à IA); conta
# diferente na mesma casa (a busca filtra a conta, como a Migração C); o câmbio (moeda em brl).
_STC_UID = "fbc8f266-3d9a-4b1c-bf11-4c49da7d4a4a"


def _stc_cenario(monkeypatch):
    import copy as _copy
    import json as _json
    from pathlib import Path
    from types import SimpleNamespace

    import ficha
    import main

    par = _json.loads((Path(__file__).resolve().parent / "fixtures" / "stc_props_aberta_s465.json")
                      .read_text(encoding="utf-8"))["pares"][_STC_UID]
    aberta, liquidada = _copy.deepcopy(par["aberta"]), _copy.deepcopy(par["liquidada"])
    for c in (aberta, liquidada):
        c["bet"]["currency"] = "brl"
    sess = SimpleNamespace(dono="TDonoSTC", casa_key="STAKECOM", casa=main._casa_display("STAKECOM"),
                           parceiro="Conta [C]")
    monkeypatch.setattr(ficha._captura, "sessao_por_token", lambda t: sess)
    monkeypatch.setattr(ficha._captura, "registrar_versao", lambda s, v: None)
    monkeypatch.setenv("FICHA_SOMBRA_CASAS", "")
    monkeypatch.delenv("CRU_CAPTURA_DESLIGADA", raising=False)
    monkeypatch.setenv("FICHA_CASAS_VIRADAS", "STAKECOM")
    sess.termos = [("STAKECOM", "esporte", "basquetebol", "Basquete"),
                   ("STAKECOM", "categoria", "zach lavine assists", "Player Props")]
    liq = par["codigo_liquidada"]
    blocos = {_STC_UID: (f"[Código: {_STC_UID}]\nStake: 27,00\n"
                         "Status: em aberto (aguardando resultado — NÃO liquidar; sem resultado)\n"),
              liq: f"[Código: {liq}]\nStake: 27,00\nStatus: Perdida → L\n"}
    crus = {_STC_UID: aberta, liq: liquidada}

    def lote(*cods):
        return ({"token": "t", "versao": "0.7.92", "familia": "stc",
                 "itens": [{"codigo": c, "cru": crus[c]} for c in cods]},
                "\n\n".join(blocos[c] for c in cods))
    return sess, lote, liq


async def _stc_captura_seguinte(sess, payload, texto):
    """A captura seguinte da mesma conta, SEM zerar o banco: rota do cru → `/extrair` → IA dublê
    → `/salvar`. Devolve (códigos que foram à IA, {código: (estado, resultado)}, nº de linhas)."""
    import ficha
    import main
    await asyncio.sleep(0.1)
    await ficha.receber(payload)
    para_ia, _ = await main._dedup_superbet_text(texto, sess.dono, sess.casa, sess.parceiro)
    lidos = repository.codigos_do_texto(para_ia)
    if lidos:
        await main.gravar_tsv(main.SalvarRequest(tsv="\n".join(
            f"10/10/2026\tBasquete\t\t{sess.casa}\t{sess.parceiro}\tPlayer Props\tX [A vs B]"
            f"\t27\t2\t\t{c}" for c in lidos), casa=sess.casa, parceiro=sess.parceiro),
            sess.dono, sess.dono)
    return sorted(lidos), await _stc_linhas(sess.dono)


async def _stc_linhas(dono):
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT id, codigo_bilhete, origem, resultado, extraction_state "
                                "FROM bilhetes WHERE dono = $1 ORDER BY id", dono)
    return [(r["id"], r["codigo_bilhete"], r["origem"], r["resultado"] or "",
             r["extraction_state"]) for r in rows]


def test_stc_props_aberta_entra_pela_ficha_com_o_uuid(monkeypatch):
    """Controle: a aberta sozinha grava pela Ficha, ABERTA, com o UUID como código."""
    sess, lote, _liq = _stc_cenario(monkeypatch)
    resp, lidos, _c, _b = _run(_virada_ponta_a_ponta(sess, *lote(_STC_UID)))
    assert resp["fichas"] == {"aceitas": 1, "recusadas": 0}
    assert lidos == [] and resp["na_planilha"] == 1
    assert [x[1:] for x in _run(_stc_linhas(sess.dono))] == [(_STC_UID, "ficha", "", "aberta")]


def test_stc_liquidada_adota_a_aberta_que_a_ficha_gravou(monkeypatch):
    """(b): a liquidada (número) adota a linha aberta (UUID) que a própria Ficha gravou: a MESMA
    linha (mesmo id) passa a ter o número e o resultado, e não nasce uma segunda."""
    sess, lote, liq = _stc_cenario(monkeypatch)
    _run(_virada_ponta_a_ponta(sess, *lote(_STC_UID)))
    [(id_aberta, *_)] = _run(_stc_linhas(sess.dono))
    lidos, linhas = _run(_stc_captura_seguinte(sess, *lote(liq)))
    assert lidos == []
    assert linhas == [(id_aberta, liq, "ficha", "L", "resolvida")]


def test_stc_aberta_atrasada_nao_cria_segunda_linha(monkeypatch):
    """(a): a liquidada já está gravada (com o número) e o cru ABERTO da mesma aposta chega
    depois. O `_liquidados` não a vê (a linha está sob o número); sem a trava a Ficha gravaria
    uma 2ª linha, ABERTA para sempre, com a stake contada em aberto na Caixa."""
    import virada
    sess, lote, liq = _stc_cenario(monkeypatch)
    _run(_virada_ponta_a_ponta(sess, *lote(liq)))
    antes = _run(_stc_linhas(sess.dono))
    assert [x[1:] for x in antes] == [(liq, "ficha", "L", "resolvida")]
    lidos, linhas = _run(_stc_captura_seguinte(sess, *lote(_STC_UID)))
    assert linhas == antes and lidos == []                 # nem grava, nem vai à IA
    assert _run(_motivo_virada(sess.dono, _STC_UID)) == ("ficha", virada.ATRASADA)
    # sem linha gravada, a atrasada não é `pela_ficha`: conta à parte
    assert _run(_ultimo_virada_log()) == {"capturadas": 1, "ja_no_banco": 0, "pela_ficha": 0,
                                          "aberta_atrasada": 1, "para_ia": 0}


def test_stc_aberta_e_liquidada_no_mesmo_lote_uma_linha(monkeypatch):
    """(a), no MESMO lote, a liquidada primeiro: sem a trava, a liquidada grava (não há aberta a
    adotar) e a aberta vem logo depois como linha nova."""
    sess, lote, liq = _stc_cenario(monkeypatch)
    resp, lidos, _c, _b = _run(_virada_ponta_a_ponta(sess, *lote(liq, _STC_UID)))
    assert lidos == []
    assert [x[1:] for x in _run(_stc_linhas(sess.dono))] == [(liq, "ficha", "L", "resolvida")]
    # a liquidada a rota do cru já gravou (`ja_no_banco`); a aberta é a atrasada
    assert _run(_ultimo_virada_log()) == {"capturadas": 2, "ja_no_banco": 1, "pela_ficha": 0,
                                          "aberta_atrasada": 1, "para_ia": 0}


def test_stc_aberta_nao_rebaixa_linha_resolvida_com_o_uuid(monkeypatch):
    """(a), a forma do E1.2: a linha RESOLVIDA está sob o próprio UUID (IA ou mão) e o cru
    aberto chega. `_liquidados` + "vazio nunca rebaixa" seguram, como na CopaWin."""
    sess, lote, _liq = _stc_cenario(monkeypatch)
    resp, lidos, _c, _b = _run(_virada_ponta_a_ponta(sess, *lote(_STC_UID), antes=(_STC_UID, "W")))
    assert resp["fichas"] == {"aceitas": 1, "recusadas": 0}
    assert _run(_estado_da_linha(sess.dono, _STC_UID)) == ("extracao", "W", "resolvida")
    assert resp["na_planilha"] == 0 and lidos == []


async def _ultimo_virada_log():
    await asyncio.sleep(0.1)          # a métrica vai por `_fire`
    pool = await get_pool()
    async with pool.acquire() as conn:
        r = await conn.fetchrow("SELECT capturadas, ja_no_banco, pela_ficha, aberta_atrasada, "
                                "para_ia FROM virada_log ORDER BY id DESC LIMIT 1")
    return dict(r) if r else None


async def _motivo_virada(dono, cod):
    pool = await get_pool()
    async with pool.acquire() as conn:
        r = await conn.fetchrow("SELECT estado, motivo FROM ficha_virada WHERE dono = $1 AND "
                                "codigo = $2", dono, cod)
    return tuple(r) if r else None


async def _virada_segunda_captura(sess, texto, envelhecer=True):
    """2ª captura da mesma casa SEM cru novo (a extensão recarregada sem F5 na aba da casa:
    o texto chega, o cru não). `envelhecer` = o cru guardado é de uma captura anterior."""
    import main
    await asyncio.sleep(0.1)          # o `bloco_visto` da 1ª vai por `_fire`
    pool = await get_pool()
    if envelhecer:
        async with pool.acquire() as conn:
            await conn.execute("UPDATE captura_crua SET recebido_em = recebido_em - "
                               "interval '1 hour'")
    para_ia, _ = await main._dedup_superbet_text(texto, sess.dono, sess.casa, sess.parceiro)
    await asyncio.sleep(0.1)
    async with pool.acquire() as conn:
        log = await conn.fetchrow("SELECT pela_ficha, para_ia, sem_cru_novo, captura_incompleta "
                                  "FROM virada_log ORDER BY id DESC LIMIT 1")
    return repository.codigos_do_texto(para_ia), dict(log)


def test_virada_n3_texto_mudou_sem_cru_novo_fica_pendente(monkeypatch):
    """Furo N3 (parecer 012): aposta aberta com Ficha; o texto chega RESOLVIDO e nenhum cru
    novo chega. O cru guardado (aberto) não pode esconder a liquidação. Antes da D39 a IA lia
    o bloco; desde a D39 (s438) a aposta NÃO vai à IA: fica aberta no banco, pendente com o
    aviso "captura incompleta", esperando o cru novo (a sem cru, idem)."""
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA", aberta=True)
    _run(_virada_ponta_a_ponta(sess, payload, texto))
    mudou = texto.replace(f"[Código: {aceita}]\nStake: 10\nStatus: Perdido",
                          f"[Código: {aceita}]\nStake: 10\nStatus: Ganho")
    assert mudou != texto
    lidos, log = _run(_virada_segunda_captura(sess, mudou))
    assert lidos == []
    assert log == {"pela_ficha": 0, "para_ia": 0, "sem_cru_novo": 0, "captura_incompleta": 2}
    assert _run(_avisos_ficha(sess.dono)) == {aceita: "captura_incompleta",
                                              sem_cru: "captura_incompleta"}


def test_virada_r32_cru_32s_antes_do_extrair_e_desta_captura(monkeypatch):
    """R32 (s416): Duel, 14/10 (virada_log 43): 13 crus chegaram às 04:21:55 e o `/extrair` às
    04:22:27. A janela fixa de 30 s os julgava velhos e 8 apostas foram à IA à toa. Regra
    nova: o cru vale para esta captura se chegou DEPOIS do último `/extrair` da mesma casa e
    dono. Cru de antes da extração passada continua velho (o N3, no teste de cima).
    Mutações R1 (volta a janela fixa) e R2 (qualquer cru vale, sem o N3): detectadas."""
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA", aberta=True)
    _run(_virada_ponta_a_ponta(sess, payload, texto))
    mudou = texto.replace(f"[Código: {aceita}]\nStake: 10\nStatus: Perdido",
                          f"[Código: {aceita}]\nStake: 10\nStatus: Ganho")

    async def recuar():
        pool = await get_pool()
        async with pool.acquire() as conn:
            # o `/extrair` passado foi há 10 min; o cru novo chegou 32 s antes deste
            await conn.execute("UPDATE virada_log SET criado_em = NOW() - interval '10 minutes'")
            await conn.execute("UPDATE captura_crua SET recebido_em = NOW() - interval '32 seconds'")
    _run(recuar())
    lidos, log = _run(_virada_segunda_captura(sess, mudou, envelhecer=False))
    assert aceita not in lidos
    assert log["sem_cru_novo"] == 0 and log["pela_ficha"] == 1


def test_virada_n3_texto_igual_sem_cru_novo_fica_com_a_ficha(monkeypatch):
    """A outra metade da regra: bloco igual ao da última leitura, cru antigo → a Ficha segura
    o código (é a barreira de hoje). Prova também que a Ficha grava o `bloco_visto` do que
    resolveu: sem ele, toda captura seguinte mandaria a aberta de volta à IA."""
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA", aberta=True)
    _run(_virada_ponta_a_ponta(sess, payload, texto))
    lidos, log = _run(_virada_segunda_captura(sess, texto))
    assert aceita not in lidos
    assert log["sem_cru_novo"] == 0


from pathlib import Path  # noqa: E402

_SIMPLES = "CfqYSukd8DqCGMcrVfm4x"     # Shuffle real: simples, BADMINTON, `Handicap pontos`


async def _simples_no_banco(conn, sess, pela_ficha=False):
    """Põe o cru simples real em `captura_crua` e a aposta em `bilhetes`: pela IA (Badminton,
    Handicap) ou, com `pela_ficha`, pela virada (`aplicar`, com os termos no dicionário)."""
    import json as _json

    import ficha
    import main
    import virada
    crus = _json.loads((Path(__file__).resolve().parent / "ficha_crus_familias.json")
                       .read_text(encoding="utf-8"))
    await conn.execute("INSERT INTO captura_crua (dono, casa, parceiro, familia, codigo, hash, cru) "
                       "VALUES ($1, 'VAVADA', $2, 'shf', $3, 'h', $4::jsonb)", sess.dono,
                       sess.parceiro, _SIMPLES, _json.dumps(crus[_SIMPLES]))
    if pela_ficha:
        for t, k, v in (("esporte", "badminton", "Badminton"),
                        ("categoria", "handicap pontos", "Handicap"),
                        ("descricao", "badminton | handicap pontos", "{ent} {hc} Pontos")):
            await conn.execute("INSERT INTO dicionario_termos (casa, tipo, termo_casa, "
                               "termo_sharpen) VALUES ('VAVADA', $1, $2, $3) "
                               "ON CONFLICT DO NOTHING", t, k, v)
        f = ficha.montar_ficha("shf", crus[_SIMPLES], "VAVADA")
        feitos, fica = await virada.aplicar(conn, sess.dono, "VAVADA", sess.casa, sess.parceiro,
                                            {_SIMPLES: f})
        assert feitos == {_SIMPLES}, fica
    else:
        await main.gravar_tsv(main.SalvarRequest(
            tsv=f"10/10/2026\tBadminton\t\t{sess.casa}\t{sess.parceiro}\tHandicap\t"
                f"A +2.5 [A v B]\t10\t2\tL\t{_SIMPLES}", casa=sess.casa,
            parceiro=sess.parceiro), sess.dono, sess.dono)


def test_semente_ignora_aposta_editada_a_mao_e_grava_o_log(monkeypatch):
    """R27: com 1 voto, uma edição manual viraria regra para todos os usuários da casa. A
    aposta com `correcoes` em `esporte`/`aposta` não vota; cada rodada vai ao `semente_log`."""
    import dicionario
    sess, payload, texto = _virada_cenario(monkeypatch, "", sombra="VAVADA")
    _run(_virada_ponta_a_ponta(sess, payload, texto))
    termo = "badminton"

    async def rodar():
        pool = await get_pool()
        async with pool.acquire() as conn:
            await _simples_no_banco(conn, sess)
            # o texto do SharpenUp também vota no esporte (`sombra_rotulos`): a edição à mão
            # tira os DOIS votos, senão o texto reporia o termo sozinho
            await conn.execute(
                "INSERT INTO sombra_rotulos (dono, casa, codigo, bruto, ia_esporte, ia_aposta) "
                "VALUES ($1, 'Vavada', $2, $3, 'Badminton', 'Handicap')", sess.dono, _SIMPLES,
                "Tipo: Simples\nSeleções:\n- X\n    Jogo: A vs B · Esporte: badminton · Início: x\n")
            await conn.execute("TRUNCATE semente_log")
            r1 = await dicionario.semear(conn, "teste")
            d1 = await conn.fetchval("SELECT termo_sharpen FROM dicionario_termos WHERE "
                                     "casa = 'VAVADA' AND tipo = 'esporte' AND termo_casa = $1", termo)
            bid = await conn.fetchval("SELECT id FROM bilhetes WHERE codigo_bilhete = $1", _SIMPLES)
            await conn.execute("INSERT INTO correcoes (bilhete_id, dono, casa, campo, valor_anterior, "
                               "valor_novo) VALUES ($1, 'TDonoV', 'Vavada', 'esporte', 'Futebol', "
                               "'Futebol')", bid)
            r2 = await dicionario.semear(conn, "teste")
            d2 = await conn.fetchval("SELECT termo_sharpen FROM dicionario_termos WHERE "
                                     "casa = 'VAVADA' AND tipo = 'esporte' AND termo_casa = $1", termo)
            await conn.execute("TRUNCATE captura_crua")
            log = [dict(r) for r in await conn.fetch(
                "SELECT gatilho, termos, novos, fontes FROM semente_log ORDER BY id")]
            await conn.execute("TRUNCATE correcoes")
            return r1, d1, r2, d2, log
    r1, d1, r2, d2, log = _run(rodar())
    assert d1 == "Badminton" and d2 is None
    assert r2["fontes"].get("editada à mão") == 1
    assert [l["gatilho"] for l in log] == ["teste", "teste"]
    import json as _json
    assert {"casa": "VAVADA", "tipo": "esporte", "termo": termo, "para": "Badminton"} \
        in _json.loads(log[0]["novos"])


def test_semente_roda_logo_depois_da_ia_quando_o_termo_era_novo(monkeypatch):
    """s412: `/extrair` de casa virada que mandou termo fora do dicionário à IA → a semente
    roda logo depois de a decisão da IA ser gravada (`_sombra_e_semente`), não só às 04h."""
    import main
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA", termos=False)
    _run(_virada_ponta_a_ponta(sess, payload, texto))
    tsv = "\n".join(f"10/10/2026\tFutebol\t\t{sess.casa}\t{sess.parceiro}\tML\t"
                    f"Time A [A vs B]\t10\t2\tL\t{c}" for c in _VIRADA)

    async def rodar():
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("TRUNCATE semente_log")
        await main._sombra_e_semente(sess.dono, sess.casa, texto, tsv)
        await main._sombra_e_semente(sess.dono, sess.casa, texto, tsv)   # só a 1ª semeia
        async with pool.acquire() as conn:
            g = [r["gatilho"] for r in await conn.fetch("SELECT gatilho FROM semente_log")]
            n = await conn.fetchval("SELECT count(*) FROM sombra_rotulos")
        return g, n
    g, n = _run(rodar())
    assert g == ["extrair"] and n > 0


def test_corrigir_termo_regrava_so_a_ficha_do_mes_corrente(monkeypatch):
    """D24: a correção do Feca (`origem='feca'`) regrava as apostas da Ficha do MÊS CORRENTE
    que usaram o termo. Mês passado (D10/D23) e campo editado à mão ficam como estão."""
    from datetime import datetime

    import dicionario
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA")
    _run(_virada_ponta_a_ponta(sess, payload, texto))
    termo, cod = "handicap pontos", _SIMPLES

    async def rodar():
        pool = await get_pool()
        async with pool.acquire() as conn:
            await _simples_no_banco(conn, sess, pela_ficha=True)
            data = await conn.fetchval("SELECT data FROM bilhetes WHERE codigo_bilhete = $1", cod)
            d, m, a = (data.split("/") if "/" in data else data[:10].split("-")[::-1])
            mes = datetime(int(a), int(m), 15)
            fora = datetime(int(a) + 1, int(m), 15)
            ensaio = await dicionario.corrigir_termo(conn, "VAVADA", "categoria", termo, "Pontos",
                                                     hoje=mes)
            nada = await dicionario.corrigir_termo(conn, "VAVADA", "categoria", termo, "Pontos",
                                                   aplicar=True, hoje=fora)
            esp_fora = await conn.fetchval("SELECT aposta FROM bilhetes WHERE codigo_bilhete = $1",
                                           cod)
            feito = await dicionario.corrigir_termo(conn, "VAVADA", "categoria", termo, "Pontos",
                                                    aplicar=True, hoje=mes)
            linha = await conn.fetchrow("SELECT aposta, origem FROM bilhetes WHERE "
                                        "codigo_bilhete = $1", cod)
            dic = await conn.fetchrow("SELECT termo_sharpen, origem FROM dicionario_termos WHERE "
                                      "casa = 'VAVADA' AND tipo = 'categoria' AND termo_casa = $1", termo)
            # campo editado à mão não é tocado
            bid = await conn.fetchval("SELECT id FROM bilhetes WHERE codigo_bilhete = $1", cod)
            await conn.execute("INSERT INTO correcoes (bilhete_id, dono, casa, campo, valor_anterior, "
                               "valor_novo) VALUES ($1, 'TDonoV', 'Vavada', 'aposta', 'x', 'y')", bid)
            editada = await dicionario.corrigir_termo(conn, "VAVADA", "categoria", termo, "Gols",
                                                      aplicar=True, hoje=mes)
            await conn.execute("TRUNCATE correcoes")
            outra = await conn.fetchval("SELECT count(*) FROM bilhetes WHERE codigo_bilhete "
                                        "<> $1 AND aposta = 'Pontos'", cod)
        return ensaio, nada, esp_fora, feito, dict(linha), dict(dic), editada, outra
    ensaio, nada, esp_fora, feito, linha, dic, editada, outra = _run(rodar())
    assert [m["depois"]["aposta"] for m in ensaio] == ["Pontos"]
    assert nada == [] and esp_fora == "Handicap"
    assert [m["depois"] for m in feito] == [{"aposta": "Pontos"}]
    assert linha == {"aposta": "Pontos", "origem": "ficha"}
    assert dic == {"termo_sharpen": "Pontos", "origem": "feca"}
    assert editada == [] and outra == 0
    with pytest.raises(ValueError):
        _run(_corrigir_fora_do_master())


def test_virada_descricao_nova_grava_com_o_texto_da_casa_e_depois_aprende(monkeypatch):
    """D40 (Feca, 01/11/2026): mercado sem par de descrição NÃO manda mais a aposta à IA (antes ia,
    com o motivo `descricao_fora`). A Ficha grava a perna sem par com o texto da casa. Quando a IA
    escreve a descrição daquele mercado noutra aposta (aqui: a sombra), a semente o aprende com 1
    voto (D24) e a aposta seguinte do MESMO mercado sai inteira do dicionário."""
    import json as _json

    import ficha
    import main
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA", aberta=True)
    sess.termos = [t for t in sess.termos if t[2] != "sporttypeid 1 | total cantos"]

    async def rodar():
        pool = await get_pool()
        resp, lidos, _, _ = await _virada_ponta_a_ponta(sess, payload, texto)
        async with pool.acquire() as conn:
            log1 = dict(await conn.fetchrow("SELECT pela_ficha, descricao_fora FROM virada_log"))
            banco1 = dict(await conn.fetchrow("SELECT origem, descricao FROM bilhetes "
                                              "WHERE codigo_bilhete = $1", aceita))
            # os termos de esporte/categoria do teste são do Feca: a semente só refaz a dela
            await conn.execute("UPDATE dicionario_termos SET origem = 'feca'")
            await conn.execute("TRUNCATE semente_log")
        tsv = f"10/10/2026\tMúltiplos\t\t{sess.casa}\t{sess.parceiro}\tMúltipla\t{_IA_ACEITA}" \
              f"\t25\t7,6\t\t{aceita}"
        # D40: nenhuma aposta foi à IA por descrição; a IA leu o mercado noutra aposta (a
        # sombra) e a semente roda (aqui, à mão; em produção, depois de qualquer IA ou às 04h)
        import dicionario as _dic
        await main.registrar_sombra(sess.dono, sess.casa, texto, tsv)
        async with pool.acquire() as conn:
            await _dic.semear(conn, "extrair")
        async with pool.acquire() as conn:
            aprendeu = await conn.fetchval(
                "SELECT termo_sharpen FROM dicionario_termos WHERE casa = 'VAVADA' AND "
                "tipo = 'descricao' AND termo_casa = 'sporttypeid 1 | total cantos'")
            gat = [r["gatilho"] for r in await conn.fetch("SELECT gatilho FROM semente_log")]
        # a aposta seguinte do mesmo mercado: outro código, outra linha, outro lado
        crus = _json.loads((Path(__file__).resolve().parent / "ficha_crus_familias.json")
                           .read_text(encoding="utf-8"))
        novo = _json.loads(_json.dumps(crus[aceita]))
        novo.update(id=5508528299, status=0)
        novo["selections"][0]["name"] = "Menos de 9.5"
        await ficha.receber(dict(payload, itens=[{"codigo": "5508528299", "cru": novo}]))
        texto2 = "[Código: 5508528299]\nStake: 10\nStatus: Aberto\n"
        para_ia, _ = await main._dedup_superbet_text(texto2, sess.dono, sess.casa, sess.parceiro)
        await asyncio.sleep(0.1)
        async with pool.acquire() as conn:
            linha = dict(await conn.fetchrow(
                "SELECT origem, descricao FROM bilhetes WHERE codigo_bilhete = '5508528299'"))
            log2 = dict(await conn.fetchrow("SELECT pela_ficha, para_ia, descricao_fora FROM "
                                            "virada_log ORDER BY id DESC LIMIT 1"))
        return (lidos, log1, banco1, aprendeu, gat, repository.codigos_do_texto(para_ia), linha,
                log2)
    lidos, log1, banco1, aprendeu, gat, lidos2, linha, log2 = _run(rodar())
    assert aceita not in lidos and log1 == {"pela_ficha": 1, "descricao_fora": 0}
    assert banco1 == {"origem": "ficha", "descricao": "Total cantos - Mais de 11.5 [Vicenza v Pisa]"
                      " // Haro Rioja (F) +1.5 Sets [Haro Rioja (F) v Haris (F)]"}
    assert aprendeu == "{ou} Escanteios" and gat == ["extrair"]
    assert lidos2 == [] and log2 == {"pela_ficha": 1, "para_ia": 0, "descricao_fora": 0}
    assert linha == {"origem": "ficha", "descricao": "Under 9.5 Escanteios [Vicenza v Pisa] // "
                                                     "Haro Rioja (F) +1.5 Sets [Haro Rioja (F) v Haris (F)]"}


def test_semente_regrava_a_descricao_da_ficha_do_mes_corrente(monkeypatch):
    """s413, item 5: quando o mercado é aprendido (ou muda), a semente regrava a descrição das
    linhas da Ficha DESTE mês. Mês passado não é tocado (D10, D23), nem a linha editada à mão."""
    from datetime import datetime

    import dicionario
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA")
    _run(_virada_ponta_a_ponta(sess, payload, texto))
    cod = _SIMPLES

    async def rodar():
        pool = await get_pool()
        async with pool.acquire() as conn:
            await _simples_no_banco(conn, sess, pela_ficha=True)
            antes = await conn.fetchval("SELECT descricao FROM bilhetes WHERE codigo_bilhete = $1", cod)
            data = await conn.fetchval("SELECT data FROM bilhetes WHERE codigo_bilhete = $1", cod)
            d, m, a = (data.split("/") if "/" in data else data[:10].split("-")[::-1])
            mes, fora = datetime(int(a), int(m), 15), datetime(int(a) + 1, int(m), 15)
            # o mercado passa a ter outro valor no dicionário (a correção do Feca, D24); os
            # termos do teste viram `feca` para a semente não os apagar ao refazer a dela
            await conn.execute("UPDATE dicionario_termos SET origem = 'feca'")
            await conn.execute("UPDATE dicionario_termos SET termo_sharpen = '{ent} {hc} Pontos HC' "
                               "WHERE tipo = 'descricao' AND termo_casa = 'badminton | handicap pontos'")
            await conn.execute("TRUNCATE semente_log")
            nada = await dicionario.semear(conn, "teste", hoje=fora)
            feito = await dicionario.regravar_mes(conn, hoje=mes, campos=("descricao",))
            r = await dicionario.semear(conn, "teste", hoje=mes)          # a semente regrava
            log = [x["regravadas"] for x in await conn.fetch(
                "SELECT regravadas FROM semente_log ORDER BY id")]
            depois = await conn.fetchval("SELECT descricao FROM bilhetes WHERE codigo_bilhete = $1", cod)
            bid = await conn.fetchval("SELECT id FROM bilhetes WHERE codigo_bilhete = $1", cod)
            await conn.execute("INSERT INTO correcoes (bilhete_id, dono, casa, campo, valor_anterior, "
                               "valor_novo) VALUES ($1, 'TDonoV', 'Vavada', 'descricao', 'x', 'y')", bid)
            await conn.execute("UPDATE dicionario_termos SET termo_sharpen = '{ent} {hc} Pontos' "
                               "WHERE tipo = 'descricao' AND termo_casa = 'badminton | handicap pontos'")
            editada = await dicionario.regravar_mes(conn, aplicar=True, hoje=mes,
                                                    campos=("descricao",))
            await conn.execute("TRUNCATE correcoes")
        return antes, (nada, r, log), feito, depois, editada
    antes, (nada, r, log), feito, depois, editada = _run(rodar())
    assert antes == "Golubeva, Mariia +12.5 Pontos [Golubeva, Mariia v Ryberg, Anna Siess]"
    assert nada["regravadas"] == 0 and r["regravadas"] == 1 and log == [0, 1]
    assert [m["depois"] for m in feito] == [{"descricao": antes.replace("Pontos", "Pontos HC")}]
    assert depois == antes.replace("Pontos", "Pontos HC") and editada == []


def test_regravacao_grava_antes_e_depois_em_correcoes(monkeypatch):
    """s415 (RC34, R29): toda regravação de descrição grava o antes e o depois em `correcoes`
    (`origem = 'ficha'`) e renova o `atualizado_em`. E essa linha NÃO conta como edição à mão:
    a correção seguinte do Feca ainda regrava; só a edição humana trava.
    Mutações (s415, detectadas): V1 sem a linha em `correcoes`, V2 a linha sem `origem`, V3 sem
    renovar o `atualizado_em`, V4 a linha automática lida como edição à mão.
    Não cobre: a `sombra_rotulos` da aposta da Ficha com correção automática (o filtro de
    `editadas` em `dicionario.pares`); hoje só a Ficha tem essa correção, e a linha dela não vota."""
    from datetime import datetime

    import dicionario
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA")
    _run(_virada_ponta_a_ponta(sess, payload, texto))
    cod = _SIMPLES
    chave = "badminton | handicap pontos"

    async def rodar():
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("TRUNCATE correcoes")
            await _simples_no_banco(conn, sess, pela_ficha=True)
            b = await conn.fetchrow("SELECT id, data, descricao FROM bilhetes "
                                    "WHERE codigo_bilhete = $1", cod)
            d, m, a = (b["data"].split("/") if "/" in b["data"] else b["data"][:10].split("-")[::-1])
            mes = datetime(int(a), int(m), 15)
            await conn.execute("UPDATE bilhetes SET atualizado_em = '2000-01-01' WHERE id = $1", b["id"])
            await conn.execute("UPDATE dicionario_termos SET termo_sharpen = '{ent} {hc} Pontos HC' "
                               "WHERE tipo = 'descricao' AND termo_casa = $1", chave)
            um = await dicionario.regravar_mes(conn, aplicar=True, hoje=mes, campos=("descricao",))
            trilha = [dict(r) for r in await conn.fetch(
                "SELECT bilhete_id, campo, valor_anterior, valor_novo, origem FROM correcoes")]
            atual = await conn.fetchval("SELECT atualizado_em > '2001-01-01' FROM bilhetes "
                                        "WHERE id = $1", b["id"])
            await conn.execute("UPDATE dicionario_termos SET termo_sharpen = '{ent} {hc} Pontos HC2' "
                               "WHERE tipo = 'descricao' AND termo_casa = $1", chave)
            dois = await dicionario.regravar_mes(conn, aplicar=True, hoje=mes, campos=("descricao",))
            await conn.execute("INSERT INTO correcoes (bilhete_id, dono, casa, campo, valor_anterior, "
                               "valor_novo) VALUES ($1, 'TDonoV', 'Vavada', 'descricao', 'x', 'y')",
                               b["id"])
            await conn.execute("UPDATE dicionario_termos SET termo_sharpen = '{ent} {hc} Pontos' "
                               "WHERE tipo = 'descricao' AND termo_casa = $1", chave)
            humano = await dicionario.regravar_mes(conn, aplicar=True, hoje=mes, campos=("descricao",))
            await conn.execute("TRUNCATE correcoes")
        return b, um, trilha, atual, dois, humano
    b, um, trilha, atual, dois, humano = _run(rodar())
    novo = b["descricao"].replace("Pontos", "Pontos HC")
    assert [x["depois"] for x in um] == [{"descricao": novo}]
    assert trilha == [{"bilhete_id": b["id"], "campo": "descricao", "valor_anterior": b["descricao"],
                       "valor_novo": novo, "origem": "ficha"}]
    assert atual is True
    assert [x["depois"] for x in dois] == [{"descricao": b["descricao"].replace("Pontos", "Pontos HC2")}]
    assert humano == []


def test_vigia_le_pela_ia_compara_e_nao_grava(monkeypatch):
    """s415 (RC34): com `VIGIA_POR_DIA`, a aposta que a Ficha acabou de gravar também é lida pela
    IA (aqui um dublê, sem chamada paga), numa chamada à parte. A divergência de DINHEIRO fica em
    `vigia_ficha` e o custo em `uso_tokens` (`caminho = 'vigia'`); a linha da Ficha não muda.
    D28 (s416): UMA chamada por casa por dia, de qualquer dono: a captura seguinte do mesmo dia
    não chama a IA de novo, nem com aposta nova a conferir (a reserva em memória é limpa antes,
    para a prova ser a do banco, como depois de um restart).
    Mutações (s415, detectadas): W3 sem a cota do dia, W4 confere aposta da IA, W5 a aberta
    conferida não volta ao liquidar, W6 a resposta do vigia vai ao `/salvar`, W7 sem os fiscais.
    Não cobre: a chamada à IA de verdade (dublê) e o custo (só a linha em `uso_tokens`)."""
    import main
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA")
    monkeypatch.setenv("VIGIA_POR_DIA", "2")
    chamadas = []

    async def ia_duble(system, texto_, faltantes, modelo, instrucao, pensamento=None):
        chamadas.append(list(faltantes))
        linha = (f"10/10/2026\tMúltiplos\t\t{sess.casa}\t{sess.parceiro}\tMúltipla\t{_IA_ACEITA}"
                 f"\t99\t7,6\tW\t{aceita}")
        return [linha], {"input": 100, "output": 50, "cache_read": 1000, "cache_write": 0}
    monkeypatch.setattr(main, "_repescar_faltantes", ia_duble)
    monkeypatch.setattr(main, "build_system", lambda casa_key: [])

    async def rodar():
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("TRUNCATE vigia_ficha")
            await conn.execute("DELETE FROM uso_tokens WHERE caminho = 'vigia'")
        await _virada_ponta_a_ponta(sess, payload, texto)
        await asyncio.sleep(0.3)                        # o vigia vai por `_fire`
        # 2ª captura no mesmo dia: a aceita já foi conferida NESTE resultado, e as outras duas
        # são da IA (`origem = 'extracao'`): nada a conferir, nenhuma chamada
        await main._dedup_superbet_text(texto, sess.dono, sess.casa, sess.parceiro)
        await asyncio.sleep(0.3)
        async with pool.acquire() as conn:
            vig = [dict(r) for r in await conn.fetch(
                "SELECT codigo, divergente, campos, ia->>'stake' AS ia_stake FROM vigia_ficha")]
            uso = await conn.fetchval("SELECT count(*) FROM uso_tokens WHERE caminho = 'vigia'")
            linha = tuple(await conn.fetchrow("SELECT stake, resultado FROM bilhetes "
                                              "WHERE codigo_bilhete = $1", aceita))
            vagas = await virada.vigia_vagas(conn, "VAVADA")       # a chamada de hoje já foi
            # a aberta conferida volta a ser candidata quando liquida
            ja = await virada.vigia_candidatos(conn, sess.dono, "VAVADA", list(_VIRADA), 5)
            await conn.execute("UPDATE vigia_ficha SET ficha = ficha || '{\"resultado\": \"\"}'")
            aberta = await virada.vigia_candidatos(conn, sess.dono, "VAVADA", list(_VIRADA), 5)
        # D28: com aposta a conferir de novo, a casa não chama a IA uma segunda vez no dia (a
        # cota é da casa: `vigia_vagas` nem recebe o dono)
        virada._vigia_reservas.clear()
        await main._vigia_rodar(sess.dono, "VAVADA", sess.casa, sess.parceiro, texto, [aceita])
        return vig, uso, linha, vagas, ja, aberta
    import virada
    vig, uso, linha, vagas, ja, aberta = _run(rodar())
    assert chamadas == [[aceita]]
    # a resposta passa pelos fiscais do titular: a stake (99 no dublê) vem do `Stake:` do bloco
    # e o resultado do `Status:` dele (o texto do cenário diz 10 e Perdido; a Ficha, 25 e W)
    assert vig == [{"codigo": aceita, "divergente": True, "campos": ["stake", "resultado"],
                    "ia_stake": "10"}]
    assert uso == 1 and linha == ("125,00", "W")         # a IA não gravou nada (25 USD × 5)
    assert vagas == 0 and ja == [] and aberta == [aceita]


def test_vigia_uma_chamada_por_casa_por_semana(monkeypatch):
    """RC46 (s449, parecer 023 §2.5, como a D28 previa): o vigia chama a IA uma vez por casa por
    SEMANA (segunda a domingo, Brasília), não mais por dia. Duas capturas na mesma semana, em
    dias diferentes: uma chamada. A chamada anterior na semana passada (domingo 23:59 em
    Brasília, que já é segunda em UTC): mais uma. A reserva em memória é limpa entre as
    capturas para a prova ser a do banco, como depois de um restart.
    Mutações (s449, detectadas): V1 a cota volta a ser do dia, V2 a semana em UTC.
    Não cobre: a chamada à IA de verdade (dublê)."""
    import main
    import virada
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA")
    monkeypatch.setenv("VIGIA_POR_DIA", "2")
    chamadas = []

    async def ia_duble(system, texto_, faltantes, modelo, instrucao, pensamento=None):
        chamadas.append(list(faltantes))
        linha = (f"10/10/2026	Múltiplos		{sess.casa}	{sess.parceiro}	Múltipla	{_IA_ACEITA}"
                 f"	99	7,6	W	{aceita}")
        return [linha], {"input": 100, "output": 50, "cache_read": 0, "cache_write": 0}
    monkeypatch.setattr(main, "_repescar_faltantes", ia_duble)
    monkeypatch.setattr(main, "build_system", lambda casa_key: [])
    # a chamada anterior, movida no tempo: `$1` = o instante, em Brasília, relativo ao início
    # da semana corrente
    mover = ("UPDATE vigia_ficha SET criado_em = (date_trunc('week', NOW() AT TIME ZONE "
             "'America/Sao_Paulo') + $1::interval) AT TIME ZONE 'America/Sao_Paulo', "
             "ficha = ficha || '{\"resultado\": \"\"}'")
    # outro dia da MESMA semana: segunda 00:01, ou domingo 23:00 se hoje for segunda
    mesma = ("SELECT CASE WHEN extract(isodow FROM NOW() AT TIME ZONE 'America/Sao_Paulo') = 1 "
             "THEN interval '6 days 23 hours' ELSE interval '1 minute' END")

    async def rodar():
        pool = await get_pool()
        await _virada_ponta_a_ponta(sess, payload, texto)
        await asyncio.sleep(0.3)                        # o vigia vai por `_fire`
        uma = len(chamadas)
        async with pool.acquire() as conn:
            await conn.execute(mover, await conn.fetchval(mesma))
        virada._vigia_reservas.clear()
        await main._vigia_rodar(sess.dono, "VAVADA", sess.casa, sess.parceiro, texto, [aceita])
        mesma_semana = len(chamadas)
        async with pool.acquire() as conn:
            await conn.execute(mover, timedelta(minutes=-1))     # domingo 23:59 da anterior
        virada._vigia_reservas.clear()
        await main._vigia_rodar(sess.dono, "VAVADA", sess.casa, sess.parceiro, texto, [aceita])
        async with pool.acquire() as conn:
            uso = await conn.fetchval("SELECT count(*) FROM uso_tokens WHERE caminho = 'vigia' "
                                      "AND dono = $1", sess.dono)
        virada._vigia_reservas.clear()
        return uma, mesma_semana, len(chamadas), uso
    from datetime import timedelta

    async def limpar():
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM uso_tokens WHERE caminho = 'vigia'")
    _run(limpar())
    assert _run(rodar()) == (1, 1, 2, 2)
    assert chamadas == [[aceita], [aceita]]


async def _corrigir_fora_do_master():
    import dicionario
    pool = await get_pool()
    async with pool.acquire() as conn:
        await dicionario.corrigir_termo(conn, "VAVADA", "categoria", "x", "Especiais")


@pytest.mark.parametrize("sombra", ["VAVADA", ""])
def test_virada_desligada_e_o_caminho_de_hoje(monkeypatch, sombra):
    """Chave vazia, com a sombra ligada (o estado de produção em 12/10) ou não: a Ficha só
    vai à `ficha_sombra`, nada vai à planilha por ela, e a IA lê os três bilhetes."""
    resp, lidos, cortados, banco = _run(_virada_ponta_a_ponta(
        *_virada_cenario(monkeypatch, "", sombra)))
    assert resp["fichas"]["aceitas"] == (1 if sombra else 0) and resp["na_planilha"] == 0
    assert (lidos, cortados) == (sorted(_VIRADA), 0)
    assert {o for o, _ in banco.values()} == {"extracao"} and len(banco) == 3


# ── s423: a aposta que ninguém lê (Feca, 19/10: nenhuma aposta é descartada em silêncio) ─────
# O caso real: Jaao26, Shuffle, 14/10. 43 crus chegaram; a Ficha recusou 18 (termo fora do
# dicionário) e o texto da captura trazia 9 códigos. Os 16 que a Ficha recusou e que o texto
# não trouxe nunca chegaram à IA. Os 3 crus da fixture são dessa captura
# (`tests/ficha_crus_shuffle_s423.json`): 2 vieram no texto, 1 só no cru.
# Mutações provadas no Postgres local (19/10/2026):
#   N1. `_pendentes` não marca                                → nao_lida_vira_pendente vermelho
#   N2. sem a nova tentativa pela Ficha                       → nao_lida_vira_pendente vermelho
#   N3. marca também o `ia` de antes do último `/extrair`     → decidida_antes vermelho
#   N4. não solta o pendente que veio no texto                → pendente_que_volta_no_texto vermelho
#   N5. "tem linha no banco" sem a casa, nas 3 consultas de `_pendentes`, uma por vez: a da
#       marca e a que solta → codigo_igual_noutra_casa vermelho; a da nova tentativa →
#       pendente_com_codigo_noutra_casa vermelho (até o §4.18 ela era inócua: o `_liquidados`
#       do `aplicar` filtrava só dono e código e descartava o código antes).
#   L1. `_liquidados` sem a casa                              → liquidada_noutra_casa vermelho
#   L2. o `aplicar` passa a grafia de exibição, não a chave   → virada_d10_liquidada vermelho
_SHF_TEXTO = ("CfzyExJmdtCXqiXvmoX1M", "CftTxAri7pJ7srmpPvcLb")
_SHF_FORA = "CfaTsJtwJCTPAfcRqRKLF"


def _shuffle_cenario(monkeypatch):
    import json as _json
    from pathlib import Path
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    import ficha
    import main
    crus = _json.loads((Path(__file__).resolve().parent / "ficha_crus_shuffle_s423.json")
                       .read_text(encoding="utf-8"))
    sess = SimpleNamespace(dono="TDonoS", casa_key="SHUFFLE", casa=main._casa_display("SHUFFLE"),
                           parceiro="Shuffle")
    monkeypatch.setattr(ficha._captura, "sessao_por_token", lambda t: sess)
    monkeypatch.setattr(ficha._captura, "registrar_versao", lambda s, v: None)
    monkeypatch.setenv("FICHA_SOMBRA_CASAS", "")
    monkeypatch.delenv("CRU_CAPTURA_DESLIGADA", raising=False)
    monkeypatch.setenv("FICHA_CASAS_VIRADAS", "SHUFFLE")
    monkeypatch.setattr(main._cambio, "carregar", AsyncMock(return_value=None))
    monkeypatch.setattr(main._cambio, "cotacao", lambda m, iso: 1.0 if m == "BRL" else 5.0)
    payload = {"token": "t", "versao": "0.7.53", "familia": "shf",
               "itens": [{"codigo": c, "cru": crus[c]} for c in crus]}
    texto = "\n\n".join(f"[Código: {c}]\nStake: 20\nStatus: Ganho\n" for c in _SHF_TEXTO)
    return sess, payload, texto, crus


async def _shuffle_captura(sess, texto, payload=None):
    """Rota do cru (quando há cru) → `/extrair` → IA dublê → `/salvar`. Devolve o que foi à IA e
    quantas ficaram não lidas."""
    import ficha
    import main
    if payload:
        await ficha.receber(payload)
    info = {}
    para_ia, _ = await main._dedup_superbet_text(texto, sess.dono, sess.casa, sess.parceiro,
                                                 info=info)
    lidos = repository.codigos_do_texto(para_ia)
    if lidos:
        tsv = "\n".join(f"13/10/2026\tHóquei\t\t{sess.casa}\t{sess.parceiro}\tML\t"
                        f"Time A [A v B]\t20\t2,5\tW\t{c}" for c in lidos)
        await main.gravar_tsv(main.SalvarRequest(tsv=tsv, casa=sess.casa,
                                                 parceiro=sess.parceiro), sess.dono, sess.dono)
    await asyncio.sleep(0.1)          # o `virada_log` vai por `_fire`
    return sorted(lidos), info.get("nao_lidas")


async def _shuffle_reset():
    await _reset()
    pool = await get_pool()
    async with pool.acquire() as conn:
        for t in ("captura_crua", "ficha_sombra", "bloco_visto", "dicionario_termos",
                  "ficha_virada", "virada_log", "sombra_rotulos", "vigia_ficha"):
            await conn.execute(f"TRUNCATE {t}")
    return pool


async def _shuffle_aprende(pool, crus, codigo):
    """O dicionário aprende o termo da aposta pendente (o que a semente faria depois de a IA
    ler outra aposta do mesmo mercado)."""
    import dicionario
    import ficha
    f, _ = ficha.montar_ficha("shf", crus[codigo], "SHUFFLE")
    async with pool.acquire() as conn:
        for t, k in dicionario.chaves(f):
            await conn.execute("INSERT INTO dicionario_termos (casa, tipo, termo_casa, "
                               "termo_sharpen) VALUES ('SHUFFLE', $1, $2, $3) "
                               "ON CONFLICT DO NOTHING", t, k,
                               "Hóquei" if t == "esporte" else "ML")


async def _banco_shf(pool, dono):
    async with pool.acquire() as conn:
        return {r["codigo_bilhete"]: r["origem"] for r in await conn.fetch(
            "SELECT codigo_bilhete, origem FROM bilhetes WHERE dono = $1", dono)}


def test_s423_nao_lida_vira_pendente_e_a_proxima_captura_a_grava(monkeypatch):
    """O cru que a Ficha recusou e que o texto não trouxe vira pendente (a tela avisa), e a
    captura seguinte, com o termo já aprendido, a grava pela Ficha sem nenhum texto dela."""
    import virada
    sess, payload, texto, crus = _shuffle_cenario(monkeypatch)
    monkeypatch.setattr(virada, "descricao", lambda f, termos: "Time A [A v B]")

    async def body():
        pool = await _shuffle_reset()
        lidos, n = await _shuffle_captura(sess, texto, payload)
        n_tela = (await virada.avisos(sess.dono, "SHUFFLE"))["nao_lidas"]
        banco1 = await _banco_shf(pool, sess.dono)
        await _shuffle_aprende(pool, crus, _SHF_FORA)
        lidos2, n2 = await _shuffle_captura(sess, texto)
        return (lidos, n, n_tela, banco1, lidos2, n2, await _banco_shf(pool, sess.dono),
                (await virada.avisos(sess.dono, "SHUFFLE"))["nao_lidas"])
    lidos, n, n_tela, banco1, lidos2, n2, banco2, n_fim = _run(body())
    assert lidos == sorted(_SHF_TEXTO) and n == 1 and n_tela == 1
    assert _SHF_FORA not in banco1 and set(banco1) == set(_SHF_TEXTO)
    assert lidos2 == [] and n2 == 0 and n_fim == 0
    assert banco2[_SHF_FORA] == "ficha"


def test_s423_decidida_antes_do_ultimo_extrair_nao_volta(monkeypatch):
    """Os 16 de 14/10 do Jaao26 não voltam: ele refez o histórico à mão por print, e
    recuperá-los duplicaria. Só conta o `ia` decidido DEPOIS do último `/extrair`."""
    import ficha
    import virada
    sess, payload, texto, crus = _shuffle_cenario(monkeypatch)
    monkeypatch.setattr(virada, "descricao", lambda f, termos: "Time A [A v B]")

    async def body():
        pool = await _shuffle_reset()
        await ficha.receber(payload)
        async with pool.acquire() as conn:
            # a decisão é de antes de uma extração que já passou (o cenário de 14/10)
            await conn.execute("UPDATE ficha_virada SET atualizado_em = NOW() - interval '2 hours'")
            await conn.execute("INSERT INTO virada_log (dono, casa, capturadas, ja_no_banco, "
                               "pela_ficha, inalterados, para_ia, criado_em) VALUES "
                               "($1, 'SHUFFLE', 9, 0, 0, 0, 2, NOW() - interval '1 hour')",
                               sess.dono)
        await _shuffle_aprende(pool, crus, _SHF_FORA)
        _, n = await _shuffle_captura(sess, texto)
        return n, await _banco_shf(pool, sess.dono)
    n, banco = _run(body())
    assert n == 0 and _SHF_FORA not in banco


def test_s423_pendente_que_volta_no_texto_sai_da_conta(monkeypatch):
    """O pendente que a captura seguinte traz no texto vai à IA pelo caminho de sempre e deixa
    de contar como não lido."""
    sess, payload, texto, crus = _shuffle_cenario(monkeypatch)

    async def body():
        pool = await _shuffle_reset()
        _, n = await _shuffle_captura(sess, texto, payload)
        com = texto + f"\n\n[Código: {_SHF_FORA}]\nStake: 20\nStatus: Ganho\n"
        lidos2, n2 = await _shuffle_captura(sess, com)
        return n, lidos2, n2, await _banco_shf(pool, sess.dono)
    n, lidos2, n2, banco = _run(body())
    assert n == 1 and lidos2 == [_SHF_FORA] and n2 == 0 and banco[_SHF_FORA] == "extracao"


def test_s423_codigo_igual_noutra_casa_nao_tira_a_pendencia(monkeypatch):
    """O mesmo código numa OUTRA casa do mesmo dono não é esta aposta: segue não lida.
    A linha da outra casa entra DEPOIS da rota do cru, para provar só o `_pendentes`; antes dela,
    é o `_liquidados` do `aplicar` (teste seguinte)."""
    import ficha
    import main
    sess, payload, texto, crus = _shuffle_cenario(monkeypatch)

    async def body():
        await _shuffle_reset()
        await ficha.receber(payload)
        await main.gravar_tsv(main.SalvarRequest(
            tsv=f"30/09/2026\tFutebol\t\tBetano\tconta\tML\tTime A [A v B]\t10\t2\tL\t{_SHF_FORA}",
            casa="Betano", parceiro="conta"), sess.dono, sess.dono)
        _, n = await _shuffle_captura(sess, texto)
        return n
    assert _run(body()) == 1


async def _banco_casa(pool, dono, codigo):
    async with pool.acquire() as conn:
        return {r["casa"]: (r["origem"], r["resultado"]) for r in await conn.fetch(
            "SELECT casa, origem, resultado FROM bilhetes WHERE dono = $1 AND codigo_bilhete = $2",
            dono, codigo)}


def test_s423_liquidada_noutra_casa_nao_tira_a_aposta_da_ficha(monkeypatch):
    """BACKLOG §4.18: o código já LIQUIDADO noutra casa do dono (aqui a Betano, antes da rota do
    cru) não é esta aposta. A Ficha a decide e a grava na Shuffle; a linha da Betano fica igual.
    E na casa dela a linha da Betano segue contando como liquidada (D10)."""
    import virada
    sess, payload, texto, crus = _shuffle_cenario(monkeypatch)
    monkeypatch.setattr(virada, "descricao", lambda f, termos: "Time A [A v B]")

    async def body():
        pool = await _shuffle_reset()
        await main_gravar(sess, f"30/09/2026\tFutebol\t\tBetano\tconta\tML\tTime A [A v B]\t10\t2"
                                f"\tL\t{_SHF_FORA}", "Betano", "conta")
        await _shuffle_aprende(pool, crus, _SHF_FORA)
        _, n = await _shuffle_captura(sess, texto, payload)
        noutra = await _banco_casa(pool, sess.dono, _SHF_FORA)
        async with pool.acquire() as conn:      # na casa dela, a da Betano segue liquidada
            liq = await virada._liquidados(conn, sess.dono, "BETANO", [_SHF_FORA])
        return n, noutra, liq
    n, noutra, liq = _run(body())
    assert n == 0
    assert noutra["Betano"] == ("extracao", "L") and noutra[sess.casa][0] == "ficha"
    assert liq == {_SHF_FORA}


def test_s423_pendente_com_codigo_noutra_casa_e_tentado_de_novo(monkeypatch):
    """O pendente cujo código aparece LIQUIDADO noutra casa entre uma captura e a seguinte
    continua sendo tentado (passo 1 do `_pendentes`, na mesma casa) e sai pela Ficha."""
    import virada
    sess, payload, texto, crus = _shuffle_cenario(monkeypatch)
    monkeypatch.setattr(virada, "descricao", lambda f, termos: "Time A [A v B]")

    async def body():
        pool = await _shuffle_reset()
        _, n = await _shuffle_captura(sess, texto, payload)
        await main_gravar(sess, f"30/09/2026\tFutebol\t\tBetano\tconta\tML\tTime A [A v B]\t10\t2"
                                f"\tL\t{_SHF_FORA}", "Betano", "conta")
        await _shuffle_aprende(pool, crus, _SHF_FORA)
        _, n2 = await _shuffle_captura(sess, texto)
        return n, n2, await _banco_casa(pool, sess.dono, _SHF_FORA)
    n, n2, banco = _run(body())
    assert n == 1 and n2 == 0
    assert banco[sess.casa][0] == "ficha" and banco["Betano"] == ("extracao", "L")


async def main_gravar(sess, tsv, casa, parceiro):
    import main
    await main.gravar_tsv(main.SalvarRequest(tsv=tsv, casa=casa, parceiro=parceiro),
                          sess.dono, sess.dono)


# ── s423, A3: o rastro da Ficha em `correcoes` ───────────────────────────────────────────────
# O caso real: DEX Sport, Gabriel, 850e48f2-34ef-412b-80df-cd2ae6899b79 (id 383282), 14/10. A Ficha
# a gravou ABERTA com odd 6,05; a perna DNB anulou, e a captura das 23:40 a liquidou W com 2,48.
# A mudança estava certa e não deixou rastro: o UPSERT nunca grava em `correcoes`.
# Mutações provadas no Postgres local (19/10/2026):
#   R1. sem o `_rastro_ficha` depois do UPSERT                 → a3_odd_da_ficha vermelho
#   R2. o rastro grava em qualquer origem                      → a3_so_a_ficha vermelho
#   R3. `campos_corrigidos` volta a contar a origem `ficha`    → a3_rastro_nao_e_humano vermelho
#   R4. sem a stake/moeda/cotação no rastro (só a odd)         → a3_stake_e_moeda vermelho
# O que NÃO está coberto: o caminho de fallback do `UniqueViolationError` (corrida de dois
# `/salvar`), que este harness não provoca; ele chama o mesmo `_rastro_ficha`.
_DEX_A3 = "850e48f2-34ef-412b-80df-cd2ae6899b79"


async def _reset_a3():
    """`_reset` não limpa `correcoes`, e o id do bilhete recomeça em 1: sobra de outro teste
    apareceria como rastro deste."""
    await _reset()
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute("TRUNCATE correcoes")


def _linha_dex(odd, res, stake="251,98"):
    return (f"14/10/2026\tMúltiplos\t\tDEX Sport\tDEX Sport\tMúltipla\t"
            f"DNB Decic [Sutjeska Niksic v Decic] // Jared Rhoden - Under 3.5 Rebotes "
            f"[Paris Basketball v Virtus Bologna]\t{stake}\t{odd}\t{res}\t{_DEX_A3}")


async def _gravar_dex(dono, tsv, origem):
    import main
    return await main.gravar_tsv(main.SalvarRequest(tsv=tsv, casa="DEX Sport",
                                                    parceiro="DEX Sport"),
                                 dono, dono, origem=origem)


async def _correcoes_de(dono):
    pool = await get_pool()
    async with pool.acquire() as conn:
        return [(r["campo"], r["valor_anterior"], r["valor_novo"], r["origem"]) for r in
                await conn.fetch("SELECT c.campo, c.valor_anterior, c.valor_novo, c.origem "
                                 "FROM correcoes c JOIN bilhetes b ON b.id = c.bilhete_id "
                                 "WHERE b.dono = $1 ORDER BY c.id", dono)]


def test_a3_odd_da_ficha_que_muda_deixa_linha_em_correcoes():
    async def body():
        await _reset_a3()
        await _gravar_dex("TDonoA3", _linha_dex("6,05", ""), "ficha")
        await _gravar_dex("TDonoA3", _linha_dex("2,48", "W"), "ficha")
        # já resolvida: a releitura não muda nada, e nada vai ao rastro
        await _gravar_dex("TDonoA3", _linha_dex("2,48", "W"), "ficha")
        return await _correcoes_de("TDonoA3")
    assert _run(body()) == [("odd", "6,05", "2,48", "ficha")]


def test_a3_so_a_ficha_deixa_rastro():
    async def body():
        await _reset_a3()
        await _gravar_dex("TDonoA3", _linha_dex("6,05", ""), "extracao")
        await _gravar_dex("TDonoA3", _linha_dex("2,48", "W"), "extracao")
        return await _correcoes_de("TDonoA3")
    assert _run(body()) == []


def test_a3_stake_e_moeda_andam_no_rastro():
    async def body():
        await _reset_a3()
        await _gravar_dex("TDonoA3", _linha_dex("6,05", "", stake="377,98"), "ficha")
        await _gravar_dex("TDonoA3", _linha_dex("6,05", "", stake="75,00"), "ficha")
        return await _correcoes_de("TDonoA3")
    assert ("stake", "377,98", "75,00", "ficha") in _run(body())


def test_a3_rastro_nao_e_correcao_humana():
    """`campos_corrigidos` é o "correção humana manda" dos scripts de reparo: o rastro da Ficha é
    robô e não trava nada; a edição à mão continua travando."""
    async def body():
        await _reset_a3()
        await _gravar_dex("TDonoA3", _linha_dex("6,05", ""), "ficha")
        await _gravar_dex("TDonoA3", _linha_dex("2,48", "W"), "ficha")
        pool = await get_pool()
        async with pool.acquire() as conn:
            bid = await conn.fetchval("SELECT id FROM bilhetes WHERE dono = 'TDonoA3'")
        so_ficha = await repository.campos_corrigidos([bid], ("odd",))
        await repository.atualizar_bilhete(bid, {"odd": "2,50"}, "TDonoA3")
        com_humana = await repository.campos_corrigidos([bid], ("odd",))
        return bid, so_ficha, com_humana
    bid, so_ficha, com_humana = _run(body())
    assert so_ficha == set() and com_humana == {bid}


# ── Página de Logs (s433, entrega 1.4): `extracao_log` ───────────────────────
# O que estes testes NÃO cobrem: o embrulho do fluxo (`main._com_log`), que decide QUANDO
# gravar, e a rota `/extracoes/log` (a decisão do admin vem do `auth.eh_admin`). Aqui é a
# gravação, o fechamento escopado por dono e o corte do que só o admin vê.

async def _log_reset():
    await init_db()
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute("TRUNCATE extracao_log RESTART IDENTITY")


def test_s433_log_grava_e_o_salvar_completa():
    async def body():
        await _log_reset()
        lid = await repository.registrar_extracao(
            "TDonoA", "Vavada", "Ellen [Eu]", total=26, prontas=21, para_ia=5, segundos=28.4,
            situacao="aviso", avisos=["2 aposta(s) com descrição que parece de outro bilhete: confira"],
            motivos={"descrição fora do dicionário": 4}, notas="nota", modelo="claude-sonnet-5",
            tokens={"input": 1000, "output": 200, "cache_read": 0, "cache_write": 0})
        assert lid
        await repository.fechar_extracao(lid, "TDonoA", 5, 1, [])
        rows = await repository.listar_extracoes("TDonoA", 1)
        assert len(rows) == 1
        r = rows[0]
        assert (r["total"], r["novas"], r["atualizadas"], r["situacao"]) == (26, 5, 1, "aviso")
        assert r["avisos"] == ["2 aposta(s) com descrição que parece de outro bilhete: confira"]
    _run(body())


def test_s433_log_sem_admin_nao_leva_o_motor():
    """O caminho de cada aposta, as notas e o custo NÃO saem do servidor para o usuário."""
    async def body():
        await _log_reset()
        await repository.registrar_extracao("TDonoA", "Vavada", "c", total=3, prontas=1, para_ia=2,
                                            motivos={"termo fora do dicionário": 2}, notas="x",
                                            modelo="claude-sonnet-5",
                                            tokens={"input": 12000, "output": 900})
        user = (await repository.listar_extracoes("TDonoA", 1))[0]
        adm = (await repository.listar_extracoes("TDonoA", 1, admin=True))[0]
        assert "admin" not in user
        assert not {"prontas", "para_ia", "motivos", "notas", "modelo", "custo_usd"} & set(user)
        assert adm["admin"]["para_ia"] == 2
        assert adm["admin"]["motivos"] == {"termo fora do dicionário": 2}
        assert adm["admin"]["custo_usd"] > 0
    _run(body())


def test_s433_fechar_de_outro_dono_nao_toca_a_linha():
    async def body():
        await _log_reset()
        lid = await repository.registrar_extracao("TDonoA", "Vavada", "c", total=3)
        await repository.fechar_extracao(lid, "TDonoB", 99, 99, ["invasão"])
        r = (await repository.listar_extracoes("TDonoA", 1))[0]
        assert (r["novas"], r["atualizadas"], r["situacao"], r["avisos"]) == (None, None, "ok", [])
        assert await repository.listar_extracoes("TDonoB", 1) == []
    _run(body())


def test_s433_alerta_do_salvar_rebaixa_ok_para_aviso_e_so_aviso_filtra():
    async def body():
        await _log_reset()
        a = await repository.registrar_extracao("TDonoA", "Vavada", "c", total=3)
        await repository.registrar_extracao("TDonoA", "Duel", "c", total=1)
        await repository.fechar_extracao(a, "TDonoA", 2, 0, ["odd fora da faixa"])
        so = await repository.listar_extracoes("TDonoA", 1, so_aviso=True)
        assert [r["casa"] for r in so] == ["Vavada"]
        assert so[0]["situacao"] == "aviso" and so[0]["avisos"] == ["odd fora da faixa"]
        assert len(await repository.listar_extracoes("TDonoA", 1)) == 2
    _run(body())


def test_s433_resumo_da_conta_traz_o_em_aberto():
    """O card "Em aberto" da faixa (2.1) lê `extraction_state` do banco: aberta conta, resolvida não."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([
            _row(codigo_bilhete="A1", resultado="", stake="50,00"),
            _row(codigo_bilhete="A2", resultado="", stake="25,50"),
            _row(codigo_bilhete="R1", resultado="W", stake="100,00"),
        ], "TDonoA")
        r = await repository.resumo_conta("TDonoA", "Betano", "Feca [Eu]")
        assert (r["em_aberto_qtd"], r["em_aberto"]) == (2, 75.5)
        assert r["apostas"] == 1                 # o resto do resumo segue só com a resolvida
    _run(body())


def test_s433_painel_da_conta_le_o_banco():
    """A rota do painel (2.2) usa o mesmo recorte da faixa: só esta conta, só liquidada na curva."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([
            _row(codigo_bilhete="P1", resultado="W", data="01/10/2026", tipster="Ana"),
            _row(codigo_bilhete="P2", resultado="L", data="02/10/2026", tipster=""),
            _row(codigo_bilhete="P3", resultado="", data="03/10/2026", tipster=""),
            _row(codigo_bilhete="X1", resultado="W", data="01/10/2026", parceiro="Outra [Eu]"),
        ], "TDonoA")
        p = await repository.painel_conta("TDonoA", "Betano", "Feca [Eu]")
        assert [d["data"] for d in p["dias"]] == ["2026-10-01", "2026-10-02"]
        assert p["topo"] == {"valor": 90.0, "data": "2026-10-01"}
        assert [t["nome"] for t in p["tipsters"]] == ["Ana"] and p["sem_tipster"] == 2
    _run(body())


def test_s433_faixa_e_painel_seguem_a_regra_da_freebet():
    """§5.8: freebet perdida não é dinheiro do apostador. Faixa (resumo), painel (curva e
    tipster) e o "Em aberto" leem a coluna `stake_freebet`, como a sidebar e a Caixa."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([
            _row(codigo_bilhete="F1", resultado="L", stake="45,00", data="01/10/2026", tipster="Ana"),
            _row(codigo_bilhete="F2", resultado="", stake="30,00", data="02/10/2026"),
        ], "TDonoA", freebets={"F1": "45,00", "F2": "20,00"})
        r = await repository.resumo_conta("TDonoA", "Betano", "Feca [Eu]")
        assert r["pl"] == 0.0 and r["turnover"] == 0.0
        assert (r["em_aberto_qtd"], r["em_aberto"]) == (1, 10.0)
        p = await repository.painel_conta("TDonoA", "Betano", "Feca [Eu]")
        assert p["dias"][0]["pl"] == 0.0 and p["atual"] == 0.0
        assert p["tipsters"][0]["pl"] == 0.0
    _run(body())


# ── s438 (Extra): o DDL do startup não espera lock para sempre (queda de 25/10/2026) ──────
# Não cobre: o tempo real da Railway (healthcheck), que é config (`test_deploy_config.py`);
# nem o backfill `DO … EXCEPTION`, que engole o estouro por desenho (comentário no database).

async def _segura_bilhetes():
    """Uma conexão FORA do pool com transação aberta lendo `bilhetes`: AccessShareLock, que
    basta para o `ALTER TABLE` do SCHEMA_SQL esperar (como o script de 25/10)."""
    import asyncpg
    c = await asyncpg.connect(TEST_DB)
    tr = c.transaction()
    await tr.start()
    await c.fetchval("SELECT count(*) FROM bilhetes")
    return c, tr


def test_s438_init_db_desiste_do_lock_em_vez_de_esperar_para_sempre(monkeypatch):
    """Com a tabela travada, o `init_db` levanta LockNotAvailable no timeout. Sem o
    `SET LOCAL lock_timeout` ele esperaria até a outra transação acabar (o `wait_for` estoura)."""
    import asyncpg
    monkeypatch.setattr(database, "DDL_LOCK_TIMEOUT", "300ms")
    monkeypatch.setattr(database, "DDL_TENTATIVAS", 1)

    async def body():
        await init_db()                                   # schema pronto antes de travar
        c, tr = await _segura_bilhetes()
        try:
            with pytest.raises(asyncpg.exceptions.LockNotAvailableError):
                await asyncio.wait_for(init_db(), timeout=5)
        finally:
            await tr.rollback()
            await c.close()
    _run(body())


def test_s438_init_db_tenta_de_novo_quando_o_lock_sai(monkeypatch):
    """A 1ª tentativa estoura; a trava sai durante a pausa; a 2ª passa e o boot segue."""
    monkeypatch.setattr(database, "DDL_LOCK_TIMEOUT", "300ms")
    monkeypatch.setattr(database, "DDL_TENTATIVAS", 3)
    monkeypatch.setattr(database, "DDL_PAUSA", 0.5)

    async def body():
        await init_db()
        c, tr = await _segura_bilhetes()

        async def soltar():
            await asyncio.sleep(0.6)                      # depois do 1º estouro (300 ms)
            await tr.rollback()
        solta = asyncio.ensure_future(soltar())
        try:
            await asyncio.wait_for(init_db(), timeout=10)  # não levanta
        finally:
            await solta
            await c.close()
    _run(body())


def test_s459_caixa_duas_adocoes_simultaneas_nao_se_apagam():
    """Auditoria de 17/11 (ESCALA A8), roteiro do auditor: duas chamadas REAIS de
    `_caixa_adotar_abertas_tardias`, cada uma na sua conexão, as duas lendo antes de qualquer
    uma gravar (Ficha pela extensão + /salvar do extrator na mesma conta). Antes o resultado
    era `[111]` em vez de `[111, 222]`: o stake de R$ 70 sumia da projeção da Caixa."""
    import asyncpg
    from datetime import datetime, timedelta, timezone

    class _Lenta:
        """Segura o UPDATE até as duas leituras terem acontecido."""
        def __init__(s, c, barreira):
            s.c, s.b = c, barreira

        async def fetchrow(s, *a, **k):
            return await s.c.fetchrow(*a, **k)

        async def execute(s, q, *a):
            if q.startswith("UPDATE caixa_mov"):
                await s.b.wait()
            return await s.c.execute(q, *a)

    async def body():
        await init_db()
        pool = await get_pool()
        await pool.execute("DELETE FROM caixa_mov WHERE dono='TRace'")
        await pool.execute("DELETE FROM parceiros WHERE dono='TRace'")
        pid = await pool.fetchval(
            "INSERT INTO parceiros(dono,casa,nome) VALUES('TRace','CasaR','ContaR') RETURNING id")
        ativ = datetime.now(timezone.utc)
        mid = await pool.fetchval(
            "INSERT INTO caixa_mov(dono,parceiro_id,tipo,data,valor,abertas_corte,criado_em) "
            "VALUES('TRace',$1,'inicial',CURRENT_DATE,1000,'{}',$2) RETURNING id", pid, ativ)
        antes = ativ - timedelta(seconds=30)
        hoje = datetime.now().date().strftime("%d/%m/%Y")
        a1 = {"id": 111, "stake": "50", "resultado": None, "data": hoje, "criado_em": antes}
        a2 = {"id": 222, "stake": "70", "resultado": None, "data": hoje, "criado_em": antes}
        bar = asyncio.Event()
        c1 = await asyncpg.connect(TEST_DB)
        c2 = await asyncpg.connect(TEST_DB)
        try:
            t1 = asyncio.ensure_future(repository._caixa_adotar_abertas_tardias(
                _Lenta(c1, bar), "TRace", [("CasaR", "ContaR", a1)]))
            t2 = asyncio.ensure_future(repository._caixa_adotar_abertas_tardias(
                _Lenta(c2, bar), "TRace", [("CasaR", "ContaR", a2)]))
            await asyncio.sleep(0.3)
            bar.set()
            await asyncio.gather(t1, t2)
        finally:
            await c1.close()
            await c2.close()
        final = await pool.fetchval("SELECT abertas_corte FROM caixa_mov WHERE id=$1", mid)
        assert sorted(final) == [111, 222], f"uma adoção apagou a outra: {final}"
    _run(body())


def test_s459_custos_duas_abas():
    """O mesmo cenário do auditor (NAVEGADOR A1) contra o Postgres: as duas abas leram o
    mesmo estado; cada uma grava a sua mudança com a base que leu."""
    async def body():
        await init_db()
        pool = await get_pool()
        await pool.execute("DELETE FROM custo_store WHERE dono='TAbas'")
        await repository.salvar_custo_store("TAbas", {"Tip Um": {"2026-11": "100"}}, [])
        lido = await repository.get_custo_store("TAbas")
        base = {"custo_tipster": lido["custo_tipster"], "custo_geral": lido["custo_geral"]}
        await repository.salvar_custo_store(
            "TAbas", {"Tip Um": {"2026-11": "100"}, "Tip Dois": {"2026-11": "250"}}, [], base=base)
        await repository.salvar_custo_store("TAbas", {"Tip Um": {"2026-11": "120"}}, [], base=base)
        fim = await repository.get_custo_store("TAbas")
        assert fim["custo_tipster"] == {"Tip Um": {"2026-11": "120"}, "Tip Dois": {"2026-11": "250"}}

        await repository.salvar_custo_conta("TAbas", {"A||Bet365": 950})
        b2 = {"A||Bet365": 950}
        await repository.salvar_custo_conta("TAbas", {"A||Bet365": 950, "B||Betano": 600}, base=b2)
        await repository.salvar_custo_conta("TAbas", {"A||Bet365": 900}, base=b2)
        assert (await repository.get_custo_conta("TAbas"))["custo_conta"] == {
            "A||Bet365": 900, "B||Betano": 600}
    _run(body())


def test_s459_pareamento_e_fila_sobrevivem_ao_deploy():
    """Auditoria de 17/11 (SERVIDOR P3, EXTENSÃO A1): o pareamento e a fila viviam só na
    memória, e todo deploy desconectava a extensão e apagava a fila. Aqui o "deploy" é apagar
    `captura._SESSOES` (o que um processo novo tem) e ver a mesma sessão voltar do banco."""
    import captura

    async def body():
        await init_db()
        captura._SESSOES.clear()
        s = await captura.criar_sessao_dur("TDonoCap", "Superbet", "SUPERBET", "conta [X]")
        s2 = await captura.conectar_dur(s.codigo)
        token = s2.token_ext
        assert token
        assert await captura.adicionar_captura_dur(s2, "texto", "", "bilhete 1")

        captura._SESSOES.clear()                                   # ── deploy ──
        volta = await captura.sessao_por_token_dur(token)
        assert volta is not None and volta.sessao_id == s.sessao_id, "a extensão perdeu o pareamento"
        assert (volta.dono, volta.casa_key, volta.parceiro) == ("TDonoCap", "SUPERBET", "conta [X]")
        assert await captura.sessao_por_token_dur("token-falso") is None

        captura._SESSOES.clear()                                   # ── outro deploy ──
        dash = await captura.sessao_por_id_dur(s.sessao_id)
        assert dash is not None, "o dashboard perdeu a sessão"
        e1 = await captura.entregar_capturas(dash, [])
        assert [c.data for c in e1] == ["bilhete 1"], "a fila se perdeu no deploy"
        # Sem confirmação, não volta antes do prazo de reentrega...
        assert await captura.entregar_capturas(dash, []) == []
        # ...e volta depois dele (a resposta do 1º poll pode ter se perdido).
        pool = await get_pool()
        await pool.execute("UPDATE captura_fila SET entregue_em = NOW() - interval '1 hour'")
        e2 = await captura.entregar_capturas(dash, [])
        assert [c.id for c in e2] == [e1[0].id]
        # Confirmou: sai da fila.
        assert await captura.entregar_capturas(dash, [e1[0].id]) == []
        assert await pool.fetchval("SELECT count(*) FROM captura_fila WHERE sessao_id=$1",
                                   s.sessao_id) == 0

        # Dashboard antigo (sem `ack`): entrega única, como antes — não recebe duas vezes.
        assert await captura.adicionar_captura_dur(dash, "texto", "", "bilhete 2")
        assert [c.data for c in await captura.entregar_capturas(dash, None)] == ["bilhete 2"]
        await pool.execute("UPDATE captura_fila SET entregue_em = NOW() - interval '1 hour'")
        assert await captura.entregar_capturas(dash, None) == []

        # Teto da fila vale no banco.
        for i in range(captura.MAX_CAPTURAS):
            assert await captura.adicionar_captura_dur(dash, "texto", "", f"b{i}")
        assert not await captura.adicionar_captura_dur(dash, "texto", "", "estoura")

        await captura.encerrar_dur(s.sessao_id)
        captura._SESSOES.clear()
        assert await captura.sessao_por_token_dur(token) is None
        assert await pool.fetchval("SELECT count(*) FROM captura_fila WHERE sessao_id=$1",
                                   s.sessao_id) == 0
    _run(body())


def test_s459_codigo_gerado_antes_do_deploy_ainda_conecta():
    import captura

    async def body():
        await init_db()
        captura._SESSOES.clear()
        s = await captura.criar_sessao_dur("TDonoCap", "Betano", "BETANO", "c [Y]")
        captura._SESSOES.clear()                                   # ── deploy ──
        conectada = await captura.conectar_dur(s.codigo)
        assert conectada is not None and conectada.sessao_id == s.sessao_id
        captura._SESSOES.clear()
        assert (await captura.sessao_por_token_dur(conectada.token_ext)).conectado
        await captura.encerrar_dur(s.sessao_id)
    _run(body())


def test_s459_insert_sem_dono_falha_em_vez_de_cair_na_base_do_admin():
    """Auditoria de 17/11 (ESCALA A12): `dono DEFAULT 'Feca'` mandava todo INSERT que
    esquecesse o dono para a base do administrador. Sem o default, é erro NOT NULL."""
    import asyncpg

    async def body():
        await init_db()
        pool = await get_pool()
        async with pool.acquire() as c:
            for tabela, sql in (
                ("bilhetes", "INSERT INTO bilhetes (casa, parceiro, assinatura) VALUES ('X','Y','s459')"),
                ("parceiros", "INSERT INTO parceiros (casa, nome) VALUES ('X','s459')"),
                ("tipsters", "INSERT INTO tipsters (nome) VALUES ('s459')"),
            ):
                with pytest.raises(asyncpg.exceptions.NotNullViolationError):
                    await c.execute(sql)
                assert await c.fetchval(
                    "SELECT column_default FROM information_schema.columns "
                    "WHERE table_name=$1 AND column_name='dono'", tabela) is None
    _run(body())


def test_s438_o_lock_timeout_nao_vaza_para_a_conexao_do_pool():
    """`SET LOCAL`: depois do `init_db`, as conexões do pool estão com o lock_timeout padrão
    (0 = sem limite). Um `SET` de sessão faria as consultas do app desistirem em 5 s.
    Mutação INÓCUA medida (s438): trocar `SET LOCAL` por `SET` não quebra este teste, porque
    o pool do asyncpg roda `RESET ALL` ao devolver a conexão. O teste fica como guarda do dia
    em que alguém mudar o reset do pool (`reset=` / `setup=` no `create_pool`)."""
    async def body():
        await init_db()
        pool = await get_pool()
        conns = [await pool.acquire() for _ in range(pool.get_size())]
        try:
            # s459: o pool tem lock_timeout próprio (`POOL_SERVER_SETTINGS`); o que não pode
            # é o 5 s do DDL vazar para ele.
            for conn in conns:
                assert await conn.fetchval("SHOW lock_timeout") == "1min"
        finally:
            for conn in conns:
                await pool.release(conn)
    _run(body())



# ── s438 · D39: falta de cru nunca vai à IA, e aposta nunca some em silêncio ─────────────
# Mutações provadas (aplicadas, teste ao lado vermelho):
#   D39g. o cru velho liquidado volta a ser segurado         → d39_cru_liquidado_regrava
#   D39h. `contradiz` sempre falso                           → d39_texto_desmente_o_cru
#   D39i. a soltura do `captura_incompleta` some             → d39_cru_novo_solta_o_aviso
#   D39j. sem o `_marcar_sem_linha`                          → d39_ia_sem_linha_vira_pendente
#   D39k. a soltura do `sem_linha` sem "tem linha"           → d39_ia_sem_linha_vira_pendente
#   D39l. a soltura do `sem_linha` sem olhar a lixeira       → d39_ia_sem_linha_na_lixeira
#   D39m. a chave SQL da virada volta a tirar só o espaço    → d39_grafia_com_ponto_acha_a_linha
#   D39n. o voto do texto volta a tirar só o espaço          → d39_semente_vota_na_chave_sem_ponto
#   D39p. sem a saída do segurado (nunca esgota)              → d39_segurada_esgota
#   D39q. sem o "uma vez" (esgota de novo com o mesmo cru)    → d39_segurada_esgota
#   D39r. a saída sem a regra das 24 h                        → d39_segurada_ha_24h
#   D39s. a saída sem a contagem de `/extrair`                → d39_segurada_esgota
# Não cobre: o tempo real (D39_DESDE e SEM_LINHA_FOLGA são zerados aqui) e o aviso na tela
# (`tests/js/aviso_captura_incompleta.mjs`).

async def _avisos_ficha(dono):
    pool = await get_pool()
    async with pool.acquire() as conn:
        return {r["codigo"]: r["aviso"] for r in await conn.fetch(
            "SELECT codigo, aviso FROM ficha_virada WHERE dono = $1 AND pendente_desde "
            "IS NOT NULL", dono)}


async def _sql(q, *a):
    pool = await get_pool()
    async with pool.acquire() as conn:
        return await conn.execute(q, *a)


def test_d39_cru_liquidado_regrava_a_aposta_apagada_sem_ia(monkeypatch):
    """Shuffle do Gabriel, 31/10: as apostas foram apagadas e recapturadas sem cru novo; o cru
    guardado já estava LIQUIDADO e as 108 foram à IA duas vezes (US$ 1,51). D39 (a): a Ficha as
    regrava do cru guardado, e o veredito do texto (`→ W`) confere com o cru."""
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA")
    _run(_virada_ponta_a_ponta(sess, payload, texto))
    _run(_sql("DELETE FROM bilhetes WHERE codigo_bilhete = $1", aceita))
    mudou = texto.replace(f"[Código: {aceita}]\nStake: 10\nStatus: Perdido",
                          f"[Código: {aceita}]\nStake: 10\nStatus: Ganhou → W")
    lidos, log = _run(_virada_segunda_captura(sess, mudou))
    assert aceita not in lidos and log["pela_ficha"] == 1 and log["sem_cru_novo"] == 0

    async def origem():
        pool = await get_pool()
        async with pool.acquire() as conn:
            return await conn.fetchval("SELECT origem || ' ' || resultado FROM bilhetes "
                                       "WHERE codigo_bilhete = $1", aceita)
    assert _run(origem()) == "ficha W"


def test_d39_texto_desmente_o_cru_guardado_e_a_aposta_espera(monkeypatch):
    """D39 (a), a trava: o texto diz `→ L` e o cru guardado diz ganha (a casa reliquidou depois
    do último cru). A Ficha não grava o resultado velho e a IA não lê: a aposta espera o cru."""
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA")
    _run(_virada_ponta_a_ponta(sess, payload, texto))
    _run(_sql("DELETE FROM bilhetes WHERE codigo_bilhete = $1", aceita))
    mudou = texto.replace(f"[Código: {aceita}]\nStake: 10\nStatus: Perdido",
                          f"[Código: {aceita}]\nStake: 10\nStatus: Perdeu → L")
    lidos, log = _run(_virada_segunda_captura(sess, mudou))
    assert aceita not in lidos and log["pela_ficha"] == 0
    assert _run(_avisos_ficha(sess.dono))[aceita] == "captura_incompleta"


def test_d39_cru_novo_solta_o_aviso_e_a_ficha_grava(monkeypatch):
    """(b): a aberta segurada sai do aviso quando o cru novo chega e a Ficha a decide."""
    import ficha
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA", aberta=True)
    _run(_virada_ponta_a_ponta(sess, payload, texto))
    mudou = texto.replace(f"[Código: {aceita}]\nStake: 10\nStatus: Perdido",
                          f"[Código: {aceita}]\nStake: 10\nStatus: Ganho")
    _run(_virada_segunda_captura(sess, mudou))
    assert aceita in _run(_avisos_ficha(sess.dono))
    import json as _json
    crus = _json.loads((Path(__file__).resolve().parent / "ficha_crus_familias.json")
                       .read_text(encoding="utf-8"))
    _run(ficha.receber({"token": "t", "versao": "0.7.71", "familia": "vb",
                        "itens": [{"codigo": aceita, "cru": crus[aceita]}]}))   # liquidado
    lidos, log = _run(_virada_segunda_captura(sess, mudou, envelhecer=False))
    assert aceita not in lidos and aceita not in _run(_avisos_ficha(sess.dono))


def _sem_linha_cenario(monkeypatch):
    """1ª captura: a recusada vai à IA e vira linha; aqui a linha some (o leitor recusou, o
    `/salvar` não aconteceu). A 2ª captura não traz a recusada no texto."""
    import virada
    monkeypatch.setattr(virada, "D39_DESDE", virada.datetime(2020, 1, 1, tzinfo=virada.timezone.utc))
    monkeypatch.setattr(virada, "SEM_LINHA_FOLGA", 0.0)
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA")
    _run(_virada_ponta_a_ponta(sess, payload, texto))
    _run(_sql("DELETE FROM bilhetes WHERE codigo_bilhete = $1", recusada))
    # o `_reset` não limpa a lixeira, e o teste da lixeira deixa a linha dele no banco de teste
    _run(_sql("DELETE FROM lixeira_bilhetes WHERE dono = $1", sess.dono))
    sem_ela ="\n\n".join(b for b in texto.split("\n\n") if recusada not in b)
    return sess, sem_ela, recusada


def test_d39_ia_sem_linha_vira_pendente_e_sai_quando_a_linha_chega(monkeypatch):
    """(c): Duel 2728364620980039864, 31/10: foi à IA duas vezes, o leitor recusou as duas
    linhas, e a aposta ficou 22 h fora do banco sem aviso nenhum. Agora a captura seguinte a
    marca pendente ("sem linha"), a tela conta como captura incompleta, e o aviso sai quando
    a linha existe."""
    import virada
    sess, sem_ela, recusada = _sem_linha_cenario(monkeypatch)
    _run(_virada_segunda_captura(sess, sem_ela, envelhecer=False))
    assert _run(_avisos_ficha(sess.dono))[recusada] == "sem_linha"
    assert _run(virada.avisos(sess.dono, "VAVADA"))["incompletas"] >= 1
    import main
    _run(main.gravar_tsv(main.SalvarRequest(
        tsv=f"10/10/2026\tFutebol\t\t{sess.casa}\t{sess.parceiro}\tML\tTime A [A vs B]"
            f"\t10\t2\tL\t{recusada}", casa=sess.casa, parceiro=sess.parceiro),
        sess.dono, sess.dono))
    _run(_virada_segunda_captura(sess, sem_ela, envelhecer=False))
    assert recusada not in _run(_avisos_ficha(sess.dono))


def test_d39_ia_sem_linha_na_lixeira_nao_vira_pendente(monkeypatch):
    """(c) só avisa: a aposta que o usuário excluiu pela lixeira não vira pendente."""
    sess, sem_ela, recusada = _sem_linha_cenario(monkeypatch)
    _run(_sql("INSERT INTO lixeira_bilhetes (dono, motivo, bilhete) VALUES ($1, 'teste', "
              "jsonb_build_object('codigo_bilhete', $2::text))", sess.dono, recusada))
    _run(_virada_segunda_captura(sess, sem_ela, envelhecer=False))
    assert recusada not in _run(_avisos_ficha(sess.dono))


def test_d39_chave_sql_igual_a_do_python_no_registro_inteiro():
    """(d): a mesma regra nos dois lados. Se o SQL e o Python divergirem numa casa, a virada
    deixa de ver a linha dela em silêncio."""
    import ast
    import re
    import casa_chave
    src = (Path(__file__).resolve().parents[1] / "app" / "main.py").read_text(encoding="utf-8")
    reg = ast.literal_eval(re.search(r"^_CASA_DISPLAY[^=]*=\s*(\{.*?^\})", src,
                                     re.M | re.S).group(1))
    nomes = sorted(set(reg.values()) | {" Vitória  Bet ", "Stake.com", "sportsbet.io"})

    async def body():
        pool = await get_pool()
        async with pool.acquire() as conn:
            return {r["n"]: r["k"] for r in await conn.fetch(
                f"SELECT n, {casa_chave.sql('n')} AS k FROM unnest($1::text[]) AS n", nomes)}
    sql = _run(body())
    assert {n: (sql[n], casa_chave.chave(n)) for n in nomes if sql[n] != casa_chave.chave(n)} == {}


def test_d39_grafia_com_ponto_acha_a_linha_no_banco():
    """(d): `Sportsbet.io` no banco é a casa `SPORTSBETIO` da virada. Antes, `_liquidados` e
    `_no_banco` não achavam a linha (6 apostas da Stake.com do Feca davam "sem linha")."""
    import virada

    async def body():
        await _reset()
        await repository.upsert_bilhetes([_row(casa="Sportsbet.io", codigo_bilhete="SBI1")],
                                         "TDonoG")
        pool = await get_pool()
        async with pool.acquire() as conn:
            return (await virada._liquidados(conn, "TDonoG", "SPORTSBETIO", ["SBI1"]),
                    await virada._no_banco(conn, "TDonoG", "SPORTSBETIO", ["SBI1"]))
    assert _run(body()) == ({"SBI1"}, {"SBI1"})


def test_d39_semente_vota_na_chave_sem_ponto():
    """(d): o voto do texto (`sombra_rotulos`) da `Sportsbet.io` vai para a chave `SPORTSBETIO`;
    antes ia para `SPORTSBET.IO`, uma casa paralela no dicionário que a virada nunca lia."""
    import dicionario

    async def body():
        await _reset()
        await _sql("TRUNCATE sombra_rotulos")
        await _sql("INSERT INTO sombra_rotulos (dono, casa, codigo, bruto, ia_esporte) VALUES "
                   "('TDonoG', 'Sportsbet.io', 'SBI2', $1, 'Futebol')",
                   "[Código: SBI2]\nTipo: Simples\nEsporte: soccer\n")
        pool = await get_pool()
        async with pool.acquire() as conn:
            return (await dicionario.pares(conn))[1]
    assert _run(body()) == [("SPORTSBETIO", ["soccer"], "Futebol")]



def test_d39_segurada_esgota_depois_de_2_extrair_e_vai_a_ia_uma_vez(monkeypatch):
    """A saída do segurado (Feca, 01/11): a extensão não reenvia cru igual, então a aposta cujo
    texto muda sem o cru mudar (cashout na tela) ficaria segurada para sempre. Segurada há 2
    `/extrair` da mesma casa e dono, ela vai à IA UMA vez (`captura incompleta esgotada`); na
    captura seguinte, com o MESMO cru, não vai de novo nem volta a ser segurada."""
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA", aberta=True)
    _run(_virada_ponta_a_ponta(sess, payload, texto))
    mudou = texto.replace(f"[Código: {aceita}]\nStake: 10\nStatus: Perdido",
                          f"[Código: {aceita}]\nStake: 10\nStatus: Cashout 7,50")
    # a sem cru já está segurada desde a 1ª captura; a aberta é segurada na 2ª
    lidos2, _ = _run(_virada_segunda_captura(sess, mudou))                    # segura a aberta
    assert lidos2 == [] and aceita in _run(_avisos_ficha(sess.dono))
    lidos3, _ = _run(_virada_segunda_captura(sess, mudou, envelhecer=False))  # a sem cru esgota
    assert lidos3 == [sem_cru] and aceita in _run(_avisos_ficha(sess.dono))
    lidos4, log4 = _run(_virada_segunda_captura(sess, mudou, envelhecer=False))  # a aberta esgota

    async def esgotadas():
        pool = await get_pool()
        async with pool.acquire() as conn:
            return await conn.fetchval("SELECT captura_esgotada FROM virada_log "
                                       "ORDER BY id DESC LIMIT 1")
    assert lidos4 == [aceita] and _run(esgotadas()) == 1
    assert aceita not in _run(_avisos_ficha(sess.dono))
    lidos5, log5 = _run(_virada_segunda_captura(sess, mudou, envelhecer=False))  # uma vez só
    assert lidos5 == [] and aceita not in _run(_avisos_ficha(sess.dono))


def test_s459_d39_liquidada_na_casa_e_aberta_no_banco_volta_a_ia(monkeypatch):
    """Auditoria de 17/11 (TRAVAS A3): a segurada que esgota vai à IA uma vez; se essa leitura
    não chega ao banco, ela não ia NUNCA mais (o teste acima, com texto sem veredito, segue
    valendo). Quando o texto da casa já diz que liquidou (`→ W`) e a linha segue aberta, a
    ida não virou dado: volta à IA na captura seguinte, em vez de ficar aberta para sempre."""
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA", aberta=True)
    _run(_virada_ponta_a_ponta(sess, payload, texto))
    mudou = texto.replace(f"[Código: {aceita}]\nStake: 10\nStatus: Perdido",
                          f"[Código: {aceita}]\nStake: 10\nStatus: Ganho 20,00 → W")
    _run(_virada_segunda_captura(sess, mudou))                                 # segura a aberta
    _run(_virada_segunda_captura(sess, mudou, envelhecer=False))               # a sem cru esgota
    lidos4, _ = _run(_virada_segunda_captura(sess, mudou, envelhecer=False))   # a aberta esgota
    assert aceita in lidos4
    # a leitura da IA não foi salva: a linha continua aberta
    lidos5, _ = _run(_virada_segunda_captura(sess, mudou, envelhecer=False))
    assert aceita in lidos5, "liquidada na casa e aberta no banco: tinha de voltar à IA"


def test_d39_segurada_ha_24h_vai_a_ia(monkeypatch):
    """A outra porta da saída: segurada há mais de 24 h vai à IA, mesmo sem 2 `/extrair`. A
    contagem de `/extrair` fica desligada aqui: recuar o `pendente_desde` faz as capturas
    anteriores contarem, e a regra das 24 h ficava sem prova (a mutação dela escapava, s438)."""
    import virada
    monkeypatch.setattr(virada, "SEGURADA_EXTRAIRS", 99)
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA", aberta=True)
    _run(_virada_ponta_a_ponta(sess, payload, texto))
    mudou = texto.replace(f"[Código: {aceita}]\nStake: 10\nStatus: Perdido",
                          f"[Código: {aceita}]\nStake: 10\nStatus: Cashout 7,50")
    assert _run(_virada_segunda_captura(sess, mudou))[0] == []
    _run(_sql("UPDATE ficha_virada SET pendente_desde = NOW() - interval '25 hours' "
              "WHERE codigo = $1", aceita))
    lidos, _ = _run(_virada_segunda_captura(sess, mudou, envelhecer=False))
    assert aceita in lidos



# ── s438 · Fase 7: toda exclusão de aposta passa pela lixeira ─────────────────────────────
# Mutações provadas (aplicadas, teste ao lado vermelho):
#   F7a. `deletar_bilhetes` volta a apagar de vez             → f7_extracao_vai_para_a_lixeira
#   F7b. o "Desfazer" não tira a linha da lixeira             → f7_desfazer_tira_da_lixeira
#   F7c. o texto do motivo vem do cliente                     → f7_motivo_e_do_servidor
#   F7d. a Polymarket volta a apagar de vez                   → f7_polymarket_vai_para_a_lixeira
#   F7e. o "sem linha" não olha a `lixeira_contas`            → f7_conta_excluida_nao_vira_sem_linha
# O gate estático (nenhum DELETE de aposta fora da lixeira) é `tests/test_lixeira_sempre.py`.
#   F7f. sem o expurgo, ou com prazo de 99999 dias            → f7_expurgo_de_90_dias
#   F7g. o `mantido_id` não chega à lixeira                   → f7_scripts_mantido_e_snapshot
#   F7h. a exclusão em massa (Base Completa) sem o expurgo    → f7_expurgo_na_exclusao_em_massa

async def _lixeira(dono):
    pool = await get_pool()
    async with pool.acquire() as conn:
        return [dict(r) for r in await conn.fetch(
            "SELECT id, motivo, bilhete->>'codigo_bilhete' AS codigo FROM lixeira_bilhetes "
            "WHERE dono = $1 ORDER BY id", dono)]


def test_f7_extracao_vai_para_a_lixeira():
    """A exclusão da tela de Extração (que apagava de vez) guarda cada linha na lixeira, com o
    motivo do botão, e devolve o `lixeira_id` de cada uma para o "Desfazer"."""
    async def body():
        await _reset()
        await _sql("DELETE FROM lixeira_bilhetes WHERE dono = 'TDonoF'")
        await repository.upsert_bilhetes([_row(codigo_bilhete="X1"), _row(codigo_bilhete="X2")],
                                         "TDonoF")
        pool = await get_pool()
        async with pool.acquire() as conn:
            ids = [r["id"] for r in await conn.fetch(
                "SELECT id FROM bilhetes WHERE dono = 'TDonoF' ORDER BY id")]
        linhas = await repository.deletar_bilhetes(ids, "TDonoF", "desfazer_analise")
        return linhas, await _lixeira("TDonoF"), await _count("TDonoF")
    linhas, lix, n = _run(body())
    assert n == 0 and sorted(x["codigo"] for x in lix) == ["X1", "X2"]
    assert {x["motivo"] for x in lix} == {"desfazer análise (tela de Extração) (2)"}
    assert sorted(x["lixeira_id"] for x in linhas) == sorted(x["id"] for x in lix)
    assert {x["codigo_bilhete"] for x in linhas} == {"X1", "X2"}


def test_f7_desfazer_tira_da_lixeira_o_que_voltou():
    """O "Desfazer" do toast devolve a aposta e tira a cópia dela da lixeira; a que colidiu (o
    código voltou por outra captura nesse meio tempo) fica lá: o dado novo mandou."""
    async def body():
        await _reset()
        await _sql("DELETE FROM lixeira_bilhetes WHERE dono = 'TDonoF'")
        await repository.upsert_bilhetes([_row(codigo_bilhete="X1"), _row(codigo_bilhete="X2")],
                                         "TDonoF")
        pool = await get_pool()
        async with pool.acquire() as conn:
            ids = [r["id"] for r in await conn.fetch(
                "SELECT id FROM bilhetes WHERE dono = 'TDonoF' ORDER BY id")]
        linhas = await repository.deletar_bilhetes(ids, "TDonoF", "selecionadas")
        await repository.upsert_bilhetes([_row(codigo_bilhete="X2")], "TDonoF")   # voltou
        n = await repository.restaurar_bilhetes(linhas, "TDonoF")
        return n, await _lixeira("TDonoF"), await _count("TDonoF")
    n, lix, total = _run(body())
    assert n == 1 and total == 2
    assert [x["codigo"] for x in lix] == ["X2"]


def test_f7_motivo_e_do_servidor():
    """O motivo da lixeira é um texto do servidor; chave desconhecida vira "selecionadas"."""
    async def body():
        await _reset()
        await _sql("DELETE FROM lixeira_bilhetes WHERE dono = 'TDonoF'")
        await repository.upsert_bilhetes([_row(codigo_bilhete="X1")], "TDonoF")
        pool = await get_pool()
        async with pool.acquire() as conn:
            i = await conn.fetchval("SELECT id FROM bilhetes WHERE dono = 'TDonoF'")
        await repository.deletar_bilhetes([i], "TDonoF", "<script>qualquer coisa")
        return await _lixeira("TDonoF")
    assert [x["motivo"] for x in _run(body())] == ["exclusão pela tela de Extração (selecionadas) (1)"]


def test_f7_polymarket_vai_para_a_lixeira():
    """A limpeza automática da fatia duplicada da Polymarket também guarda a linha."""
    async def body():
        await _reset()
        await _sql("DELETE FROM lixeira_bilhetes WHERE dono = 'TDonoF'")
        await repository.upsert_bilhetes([
            _row(casa="Polymarket", parceiro="carteira", codigo_bilhete="0xabc", resultado=""),
            _row(casa="Polymarket", parceiro="carteira", codigo_bilhete="0xabc__0")], "TDonoF")
        fora = await repository.remover_bilhetes_supersedidos("TDonoF", "Polymarket", "carteira",
                                                              ["0xabc"])
        return fora, await _lixeira("TDonoF")
    fora, lix = _run(body())
    assert [x["codigo_bilhete"] for x in fora] == ["0xabc"]
    assert [(x["codigo"], x["motivo"]) for x in lix] == [
        ("0xabc", "fatia duplicada da Polymarket (automático)")]


def test_f7_conta_excluida_nao_vira_sem_linha(monkeypatch):
    """O aviso "sem linha" da D39 (c) reconhece a aposta que saiu junto com a CONTA
    (`lixeira_contas`): excluir a conta não pode deixar as apostas dela pendentes para sempre."""
    sess, sem_ela, recusada = _sem_linha_cenario(monkeypatch)
    _run(_sql("DELETE FROM lixeira_contas WHERE dono = $1", sess.dono))
    _run(_sql("INSERT INTO lixeira_contas (dono, casa, parceiro, arquivado, n_bilhetes, bilhetes) "
              "VALUES ($1, 'Vavada', 'x', FALSE, 1, jsonb_build_array(jsonb_build_object("
              "'codigo_bilhete', $2::text, 'casa', 'Vavada')))", sess.dono, recusada))
    _run(_virada_segunda_captura(sess, sem_ela, envelhecer=False))
    _run(_sql("DELETE FROM lixeira_contas WHERE dono = $1", sess.dono))
    assert recusada not in _run(_avisos_ficha(sess.dono))



def test_f7_expurgo_de_90_dias():
    """Expurgo da lixeira de apostas (Feca, 01/11): 90 dias, não 7. O que passou do prazo sai na
    exclusão seguinte daquele dono; o que tem 89 dias fica (a prova do Gabriel era de semanas)."""
    async def body():
        await _reset()
        await _sql("DELETE FROM lixeira_bilhetes WHERE dono IN ('TDonoF', 'TDonoOutro')")
        for dias, cod, dono in ((91, "VELHA", "TDonoF"), (89, "RECENTE", "TDonoF"),
                                (91, "DOUTRO", "TDonoOutro")):
            await _sql("INSERT INTO lixeira_bilhetes (dono, motivo, bilhete, excluido_em) VALUES "
                       "($1, 't', jsonb_build_object('codigo_bilhete', $2::text), "
                       "NOW() - make_interval(days => $3))", dono, cod, dias)
        await repository.upsert_bilhetes([_row(codigo_bilhete="X1")], "TDonoF")
        pool = await get_pool()
        async with pool.acquire() as conn:
            i = await conn.fetchval("SELECT id FROM bilhetes WHERE dono = 'TDonoF'")
        await repository.deletar_bilhetes([i], "TDonoF", "uma")
        return (sorted(x["codigo"] for x in await _lixeira("TDonoF")),
                [x["codigo"] for x in await _lixeira("TDonoOutro")])
    meu, outro = _run(body())
    assert meu == ["RECENTE", "X1"] and outro == ["DOUTRO"]


def test_f7_scripts_mantido_e_snapshot():
    """Os scripts de reparo guardam qual linha ficou no lugar (`mantido_id`), e os que gravam
    backup em arquivo recebem a linha inteira (`snapshot`)."""
    import json as _json

    async def body():
        await _reset()
        await _sql("DELETE FROM lixeira_bilhetes WHERE dono = 'TDonoF'")
        await repository.upsert_bilhetes([_row(codigo_bilhete="X1")], "TDonoF")
        pool = await get_pool()
        async with pool.acquire() as conn:
            fora = await repository._mover_para_lixeira(conn, "dono = $1", ["TDonoF"],
                                                        "reparo teste", mantido_id=4242,
                                                        snapshot=True)
            mant = await conn.fetchval("SELECT mantido_id FROM lixeira_bilhetes "
                                       "WHERE dono = 'TDonoF'")
        return fora, mant
    fora, mant = _run(body())
    assert mant == 4242 and len(fora) == 1
    assert _json.loads(fora[0]["bilhete"])["codigo_bilhete"] == "X1"



def test_f7_expurgo_na_exclusao_em_massa():
    """A exclusão em massa da Base Completa expurga pelo mesmo prazo de 90 dias."""
    async def body():
        await _reset()
        await _sql("DELETE FROM lixeira_bilhetes WHERE dono = 'TDonoF'")
        await _sql("INSERT INTO lixeira_bilhetes (dono, motivo, bilhete, excluido_em) VALUES "
                   "('TDonoF', 't', jsonb_build_object('codigo_bilhete', 'VELHA'), "
                   "NOW() - interval '91 days')")
        await repository.upsert_bilhetes([_row(codigo_bilhete="X1")], "TDonoF")
        pool = await get_pool()
        async with pool.acquire() as conn:
            i = await conn.fetchval("SELECT id FROM bilhetes WHERE dono = 'TDonoF'")
        await repository.excluir_bilhetes_lote([i], "TDonoF", 1)
        return sorted(x["codigo"] for x in await _lixeira("TDonoF"))
    assert _run(body()) == ["X1"]



# ── s438 · D42 / E1: a semente para de esquecer ───────────────────────────────────────────
# Mutações provadas (aplicadas, teste ao lado vermelho):
#   E1a. volta o DELETE de toda a semente a cada rodada        → e1_semente_nao_esquece
#   E1b. ON CONFLICT DO NOTHING (a chave não muda de valor)    → e1_voto_novo_atualiza
#   E1c. a grafia antiga não sai                               → e1_grafia_antiga_sai
#   E1d. a edição à mão não retira mais a chave (R27)          → e1_edicao_retira_a_categoria
#        (no teste da R27 o esporte também sai pelo voto do texto: a mutação escapava ali)
# Não cobre: a chave errada aprendida com 1 voto e cuja fonte sumiu SEM edição à mão fica até
# um voto novo ou a correção do Feca (`corrigir_termo`), como manda o D24.

async def _semente(conn):
    import dicionario
    return {(r["casa"], r["tipo"], r["termo_casa"]): r["termo_sharpen"] for r in await conn.fetch(
        "SELECT casa, tipo, termo_casa, termo_sharpen FROM dicionario_termos "
        "WHERE origem = 'semente'")}


def test_e1_semente_nao_esquece_quando_a_fonte_some(monkeypatch):
    """A chave aprendida fica quando a aposta que a ensinou sai do banco (apagada, ou passou a
    ser da Ficha): antes a rodada seguinte a apagava e a aposta voltava à IA."""
    import dicionario
    sess, payload, texto = _virada_cenario(monkeypatch, "", sombra="VAVADA")
    _run(_virada_ponta_a_ponta(sess, payload, texto))

    async def rodar():
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM dicionario_termos WHERE origem = 'semente'")
            await _simples_no_banco(conn, sess)
            await dicionario.semear(conn, "teste")
            antes = await _semente(conn)
            await conn.execute("DELETE FROM bilhetes WHERE codigo_bilhete = $1", _SIMPLES)
            r = await dicionario.semear(conn, "teste")
            depois = await _semente(conn)
            await conn.execute("TRUNCATE captura_crua")
            return antes, depois, r
    antes, depois, r = _run(rodar())
    k = ("VAVADA", "esporte", "badminton")
    assert antes.get(k) == "Badminton" and depois.get(k) == "Badminton"
    assert r["fontes"]["preservadas"] >= 1


def test_e1_voto_novo_atualiza_a_chave(monkeypatch):
    """Acumular não é congelar: voto novo e unânime troca o valor da chave da semente."""
    import dicionario
    sess, payload, texto = _virada_cenario(monkeypatch, "", sombra="VAVADA")
    _run(_virada_ponta_a_ponta(sess, payload, texto))

    async def rodar():
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM dicionario_termos WHERE origem = 'semente'")
            await conn.execute("INSERT INTO dicionario_termos (casa, tipo, termo_casa, "
                               "termo_sharpen, origem) VALUES ('VAVADA', 'esporte', 'badminton', "
                               "'Tênis', 'semente')")
            await _simples_no_banco(conn, sess)
            await dicionario.semear(conn, "teste")
            d = await _semente(conn)
            await conn.execute("TRUNCATE captura_crua")
            return d
    assert _run(rodar()).get(("VAVADA", "esporte", "badminton")) == "Badminton"


def test_e1_grafia_antiga_sai_da_semente(monkeypatch):
    """`SPORTSBET.IO` e cia. não somem mais sozinhas (a semente acumula): saem na gravação."""
    import dicionario

    async def rodar():
        await _reset()
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("TRUNCATE captura_crua")
            await conn.execute("DELETE FROM dicionario_termos")
            await conn.execute("INSERT INTO dicionario_termos (casa, tipo, termo_casa, "
                               "termo_sharpen, origem) VALUES ('SPORTSBET.IO', 'esporte', 'soccer', "
                               "'Futebol', 'semente'), ('VAVADA', 'esporte', 'x', 'Futebol', "
                               "'semente'), ('STAKE.COM', 'esporte', 'y', 'Futebol', 'feca')")
            await dicionario.semear(conn, "teste")
            return [(r["casa"], r["origem"]) for r in await conn.fetch(
                "SELECT casa, origem FROM dicionario_termos ORDER BY casa")]
    assert _run(rodar()) == [("STAKE.COM", "feca"), ("VAVADA", "semente")]



def test_e1_edicao_a_mao_retira_a_categoria_que_a_aposta_ensinou(monkeypatch):
    """R27 com a semente que acumula: a aposta editada à mão retira a CATEGORIA e a DESCRIÇÃO que
    ela ensinou (o texto do SharpenUp só vota esporte, então só o voto da linha as sustentava)."""
    import dicionario
    sess, payload, texto = _virada_cenario(monkeypatch, "", sombra="VAVADA")
    _run(_virada_ponta_a_ponta(sess, payload, texto))

    async def rodar():
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM dicionario_termos WHERE origem = 'semente'")
            await _simples_no_banco(conn, sess)
            await dicionario.semear(conn, "teste")
            antes = await _semente(conn)
            bid = await conn.fetchval("SELECT id FROM bilhetes WHERE codigo_bilhete = $1", _SIMPLES)
            await conn.execute("INSERT INTO correcoes (bilhete_id, dono, casa, campo, valor_anterior, "
                               "valor_novo) VALUES ($1, 'TDonoV', 'Vavada', 'aposta', 'Handicap', "
                               "'Handicap')", bid)
            await dicionario.semear(conn, "teste")
            depois = await _semente(conn)
            await conn.execute("TRUNCATE captura_crua")
            await conn.execute("TRUNCATE correcoes")
            return antes, depois
    antes, depois = _run(rodar())
    cat = {k: v for k, v in antes.items() if k[1] == "categoria"}
    assert cat and all(k not in depois for k in cat)



# ── s438 · D42 commit 3: semente_recusa ───────────────────────────────────────────────────
# Mutações provadas: a semente não grava as recusas → c3_semente_grava_a_recusa; a gravação da
# Ficha não registra a perna sem par → c3_perna_sem_par_vai_para_a_recusa; o `n` da gravação deixa
# de somar → c3_perna_sem_par_vai_para_a_recusa.

async def _recusas():
    pool = await get_pool()
    async with pool.acquire() as conn:
        return [dict(r) for r in await conn.fetch(
            "SELECT casa, tipo, chave, motivo, termo, n, origem FROM semente_recusa ORDER BY chave, motivo")]


def test_c3_semente_grava_a_recusa(monkeypatch):
    """O voto de descrição que a semente recusa fica na `semente_recusa`, com motivo e exemplo."""
    import dicionario
    sess, payload, texto = _virada_cenario(monkeypatch, "", sombra="VAVADA")
    _run(_virada_ponta_a_ponta(sess, payload, texto))

    async def rodar():
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("TRUNCATE semente_recusa")
            await _simples_no_banco(conn, sess)
            # a IA escreveu a descrição de OUTRO jogo: o voto é recusado
            await conn.execute("UPDATE bilhetes SET descricao = 'A +2.5 [X v Y]' "
                               "WHERE codigo_bilhete = $1", _SIMPLES)
            r = await dicionario.semear(conn, "teste")
            await conn.execute("TRUNCATE captura_crua")
            return r
    r = _run(rodar())
    rec = _run(_recusas())
    assert r["fontes"]["recusas"] >= 1
    assert any(x["tipo"] == "descricao" and x["origem"] == "semente" and x["n"] >= 1 for x in rec)


def test_c3_perna_sem_par_vai_para_a_recusa(monkeypatch):
    """A perna que a Ficha grava com o texto da casa (D40) fica registrada (`origem='gravacao'`),
    e o `n` soma a cada gravação: é a lista de mercados que faltam no dicionário."""
    import virada
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA")
    sess.termos = [t for t in sess.termos if t[2] != "sporttypeid 1 | total cantos"]
    _run(_sql("TRUNCATE semente_recusa"))
    _run(_virada_ponta_a_ponta(sess, payload, texto))
    rec = [x for x in _run(_recusas()) if x["origem"] == "gravacao"]
    assert [(x["chave"], x["n"]) for x in rec] == [("sporttypeid 1 | total cantos", 1)]

    async def de_novo():
        import json as _json
        crus = _json.loads((Path(__file__).resolve().parent / "ficha_crus_familias.json")
                           .read_text(encoding="utf-8"))
        f = virada._ficha.montar_ficha("vb", crus[aceita], "VAVADA")
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM bilhetes WHERE codigo_bilhete = $1", aceita)
            await virada.aplicar(conn, sess.dono, "VAVADA", sess.casa, sess.parceiro, {aceita: f})
    _run(de_novo())
    rec = [x for x in _run(_recusas()) if x["origem"] == "gravacao"]
    assert [x["n"] for x in rec] == [2]



# ── s438 · D42 commit 4: o aviso diário ao Feca (`app/aviso_diario.py`) ───────────────────
# Mutações provadas: sem a reserva da `aviso_admin` (manda duas vezes) → c4_um_aviso_por_dia e
# c4_teste_uma_vez; sem a seção de pendentes → c4_aviso_conta_sem_dado_pessoal; sem a de captura
# esgotada → idem; agrupando por dono (vaza o usuário) → idem; a falha da semente não entra →
# c4_falha_da_semente_entra; dia quieto manda mesmo assim → c4_dia_quieto_nao_manda.
# Não cobre: a entrega no Telegram de verdade (o `avisar_admin` é dublado) e o horário das 04h.

async def _aviso_limpo():
    import aviso_diario
    aviso_diario._falhas.clear()
    await _reset()                                   # schema atual (init_db)
    pool = await get_pool()
    async with pool.acquire() as conn:
        for t in ("semente_recusa", "aviso_admin", "virada_log", "ficha_virada", "semente_log",
                  "cotacao_ptax"):
            await conn.execute(f"TRUNCATE {t}")
        await conn.execute("INSERT INTO semente_log (gatilho, termos, fontes) VALUES "
                           "('diaria', 10, '{\"preservadas\": 3}')")
    return pool


def _avisar_dublado(monkeypatch):
    import main
    enviados = []

    async def falso(texto):
        enviados.append(texto)
        return True
    monkeypatch.setattr(main, "avisar_admin", falso)
    return enviados


def test_c4_dia_quieto_nao_manda(monkeypatch):
    import aviso_diario
    enviados = _avisar_dublado(monkeypatch)

    async def rodar():
        pool = await _aviso_limpo()
        async with pool.acquire() as conn:
            return await aviso_diario.montar(conn), await aviso_diario.enviar_diario(conn)
    texto, ok = _run(rodar())
    assert texto is None and ok is False and enviados == []


def test_c4_aviso_conta_sem_dado_pessoal(monkeypatch):
    """As cinco seções saem com contagem por casa, e o nome do usuário nunca aparece."""
    import aviso_diario

    async def rodar():
        pool = await _aviso_limpo()
        async with pool.acquire() as conn:
            await conn.execute("INSERT INTO semente_recusa (casa, tipo, chave, motivo, n, origem) "
                               "VALUES ('VAVADA', 'descricao', 'futebol | x', 'IA sem {time} (A)', 5, "
                               "'semente'), ('DUEL', 'descricao', 'f1 | winner', 'sem par', 2, "
                               "'gravacao')")
            await conn.execute("INSERT INTO ficha_virada (dono, casa, codigo, estado, aviso, "
                               "pendente_desde) VALUES ('TDonoSecreto', 'SHUFFLE', 'c1', 'ia', "
                               "'captura_incompleta', NOW() - interval '25 hours')")
            await conn.execute("INSERT INTO virada_log (dono, casa, capturadas, ja_no_banco, "
                               "pela_ficha, inalterados, para_ia, captura_esgotada) VALUES "
                               "('TDonoSecreto', 'MEGAPARI', 3, 0, 0, 0, 1, 2)")
            return await aviso_diario.montar(conn)
    t = _run(rodar())
    assert "Recusas repetidas" in t and "VAVADA · descricao · futebol | x" in t
    assert "Mercados gravados com o texto da casa" in t and "DUEL · f1 | winner (2)" in t
    assert "Pendentes há mais de 24 h: 1 (SHUFFLE: 1)" in t
    assert "Captura incompleta esgotada (24 h): 2 (MEGAPARI: 2)" in t
    assert "Semente das 04h: 10 termo(s) na rodada, 3 preservada(s)" in t
    assert "TDonoSecreto" not in t


# s479: PTAX parado entra no aviso. Mutações: sem a seção → test_c4_ptax_parado_avisa; avisando
# toda moeda (sem o corte de PTAX_DIAS_UTEIS) → test_c4_ptax_em_dia_nao_avisa.
def _ptax_em(conn, dias: dict):
    return conn.executemany("INSERT INTO cotacao_ptax (moeda, data, venda) VALUES ($1, $2, 5.0)",
                            [(m, d) for m, d in dias.items()])


def test_c4_ptax_parado_avisa(monkeypatch):
    import aviso_diario
    from datetime import date
    monkeypatch.setattr(aviso_diario, "_hoje_brt", lambda: "2026-12-17")

    async def rodar():
        pool = await _aviso_limpo()
        async with pool.acquire() as conn:
            await _ptax_em(conn, {"USD": date(2026, 12, 11), "EUR": date(2026, 12, 16)})
            return await aviso_diario.montar(conn)
    t = _run(rodar())
    assert "PTAX parado: USD desde 11/12 (3 dia(s) útil(eis))" in t
    assert "EUR desde" not in t


def test_c4_ptax_em_dia_nao_avisa(monkeypatch):
    import aviso_diario
    from datetime import date
    monkeypatch.setattr(aviso_diario, "_hoje_brt", lambda: "2026-12-17")

    async def rodar():
        pool = await _aviso_limpo()
        async with pool.acquire() as conn:
            await _ptax_em(conn, {"USD": date(2026, 12, 14), "EUR": date(2026, 12, 16)})
            return await aviso_diario.montar(conn)
    assert _run(rodar()) is None                       # 2 úteis atrás: abaixo do corte, dia quieto


def test_c4_falha_da_semente_entra(monkeypatch):
    import aviso_diario

    async def rodar():
        pool = await _aviso_limpo()
        aviso_diario.registrar_falha("semente diária", RuntimeError("banco fora"))
        async with pool.acquire() as conn:
            return await aviso_diario.montar(conn)
    t = _run(rodar())
    aviso_diario._falhas.clear()
    assert "A semente FALHOU 1 vez(es): semente diária: RuntimeError banco fora" in t


def test_c4_um_aviso_por_dia(monkeypatch):
    import aviso_diario
    enviados = _avisar_dublado(monkeypatch)

    async def rodar():
        pool = await _aviso_limpo()
        async with pool.acquire() as conn:
            await conn.execute("INSERT INTO semente_recusa (casa, tipo, chave, motivo, n) VALUES "
                               "('VAVADA', 'descricao', 'k', 'm', 4)")
            r1 = await aviso_diario.enviar_diario(conn)
            r2 = await aviso_diario.enviar_diario(conn)
            ok = await conn.fetchval("SELECT ok FROM aviso_admin WHERE chave LIKE 'diario-%'")
            return r1, r2, ok
    r1, r2, ok = _run(rodar())
    assert (r1, r2, ok) == (True, False, True) and len(enviados) == 1


def test_c4_teste_uma_vez(monkeypatch):
    import aviso_diario
    enviados = _avisar_dublado(monkeypatch)

    async def rodar():
        await _aviso_limpo()
        return await aviso_diario.teste_uma_vez(), await aviso_diario.teste_uma_vez()
    assert _run(rodar()) == (True, False)
    assert enviados == ["teste do aviso diário da semente"]


# c1.2 (Feca, 02/11/2026): o aviso só com o que está travado de verdade.
#   M1. `travadas` devolve tudo (sem filtro)                → c12_aviso_so_o_travado
#   M2. termo só da casa (`familia=False`)                  → idem (a da família volta)
#   M3. sem a correção do Feca no geral (`*`)               → idem
#   M4. filtro por chave sem o tipo                         → idem (categoria com a mesma chave sai)
# Não cobre: termo VAGO (a `carregar` já o descarta, testado nela).
def test_c12_aviso_so_o_travado(monkeypatch):
    import aviso_diario
    import dicionario

    async def rodar():
        pool = await _aviso_limpo()
        dicionario._familias.update(em=None, mapa={})
        async with pool.acquire() as conn:
            await conn.execute("TRUNCATE dicionario_termos")
            await conn.execute("TRUNCATE captura_crua")
            await conn.execute(
                "INSERT INTO semente_recusa (casa, tipo, chave, motivo, n, origem) VALUES "
                "('MEGAPARI', 'descricao', 'football | x', 'm', 8, 'semente'), "
                "('MEGAPARI', 'descricao', 'football | da casa', 'm', 7, 'semente'), "
                "('MEGAPARI', 'descricao', 'football | da irma', 'm', 6, 'semente'), "
                "('MEGAPARI', 'descricao', 'football | do feca', 'm', 5, 'semente'), "
                "('MEGAPARI', 'descricao', 'football | so categoria', 'm', 4, 'semente'), "
                "('MEGAPARI', 'descricao', 'football | sem par', '', 3, 'gravacao'), "
                "('MEGAPARI', 'descricao', 'football | aprendido', '', 2, 'gravacao')")
            await conn.execute(
                "INSERT INTO dicionario_termos (casa, tipo, termo_casa, termo_sharpen, origem) "
                "VALUES ('MEGAPARI', 'descricao', 'football | da casa', 'A', 'semente'), "
                "('MELBET', 'descricao', 'football | da irma', 'B', 'semente'), "
                "('*', 'descricao', 'football | do feca', 'C', 'feca'), "
                "('MEGAPARI', 'categoria', 'football | so categoria', 'D', 'semente'), "
                "('MEGAPARI', 'descricao', 'football | aprendido', 'E', 'semente')")
            await conn.execute(
                "INSERT INTO captura_crua (dono, casa, parceiro, codigo, familia, hash, cru) "
                "VALUES ('t', 'MEGAPARI', 'p', 'c1', 'x1', 'h1', '{}'), "
                "('t', 'MELBET', 'p', 'c2', 'x1', 'h2', '{}')")
            return await aviso_diario.montar(conn)
    t = _run(rodar())
    dicionario._familias.update(em=None, mapa={})
    assert "Recusas repetidas sem termo (≥3 na rodada): 2 chave(s); 3 já com termo" in t
    assert "football | x · m (8)" in t and "football | so categoria · m (4)" in t
    for k in ("da casa", "da irma", "do feca", "aprendido"):
        assert f"football | {k}" not in t, k
    assert "ainda sem termo (24 h): 1; 1 já aprendidos" in t and "football | sem par (3)" in t



# ── s438 · D42 commit 5: o vigia como fonte de voto da descrição ──────────────────────────
# Mutações provadas: a semente não lê o vigia → c5_semente_aprende_pelo_vigia; o vigia não prioriza
# a gravada com texto da casa → c5_vigia_escolhe_o_texto_da_casa; a gravação não marca a aposta →
# test_virada.py::test_d40_descricao_fora_do_dicionario_grava_com_o_texto_da_casa.

def test_c5_semente_aprende_pelo_vigia(monkeypatch):
    """A perna sem par foi gravada com o texto da casa (D40); o vigia leu a aposta pela IA, e a
    descrição dele vota: a semente aprende o mercado, e a regravação do mês vai trocar o texto."""
    import dicionario
    aceita, recusada, sem_cru = _VIRADA
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA")
    sess.termos = [t for t in sess.termos if t[2] != "sporttypeid 1 | total cantos"]
    _run(_virada_ponta_a_ponta(sess, payload, texto))

    async def rodar():
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("UPDATE dicionario_termos SET origem = 'feca'")
            await conn.execute("INSERT INTO vigia_ficha (dono, casa, codigo, ficha, ia, divergente, "
                               "campos) VALUES ($1, 'VAVADA', $2, '{}'::jsonb, $3::jsonb, false, "
                               "'{}')", sess.dono, aceita,
                               '{"descricao": "%s"}' % _IA_ACEITA)
            r = await dicionario.semear(conn, "teste")
            v = await conn.fetchval("SELECT termo_sharpen FROM dicionario_termos WHERE casa = "
                                    "'VAVADA' AND tipo = 'descricao' AND termo_casa = $1",
                                    "sporttypeid 1 | total cantos")
            return r, v
    r, v = _run(rodar())
    assert r["fontes"].get("vigia") == 1 and v == "{ou} Escanteios"


def test_c5_vigia_escolhe_o_texto_da_casa():
    """Com 1 vaga, o vigia lê primeiro a aposta gravada com texto da casa, mesmo sendo a mais velha."""
    import virada

    async def rodar():
        await _reset()
        await repository.upsert_bilhetes([_row(casa="Vavada", codigo_bilhete="VELHA")], "TDonoC",
                                         origem="ficha")
        await repository.upsert_bilhetes([_row(casa="Vavada", codigo_bilhete="NOVA")], "TDonoC",
                                         origem="ficha")
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("TRUNCATE ficha_virada")
            await conn.execute("TRUNCATE vigia_ficha")
            await conn.execute("INSERT INTO ficha_virada (dono, casa, codigo, estado, motivo) VALUES "
                               "('TDonoC', 'VAVADA', 'VELHA', 'ficha', $1), "
                               "('TDonoC', 'VAVADA', 'NOVA', 'ficha', '')", virada.TEXTO_DA_CASA)
            return await virada.vigia_candidatos(conn, "TDonoC", "VAVADA", ["VELHA", "NOVA"], 1)
    assert _run(rodar()) == ["VELHA"]


# ── D44 (s438, LOCAL): "Conferir conta com a casa" ───────────────────────────────────────
_D44_COD = "6add3525bf9e9d0001ae48c4"          # Sportsbet.io da fixture: 30,01 @ 4,75, perdida


async def _d44_cenario(conn):
    import json as _json

    from adaptadores import sbi
    fix = Path(__file__).resolve().parent.parent / "extensor" / "harness" / "fixtures"
    crus = {sbi.codigo(c): c for c in sbi.bilhetes_da_resposta(
        _json.loads((fix / "sportsbetio.settled.json").read_text(encoding="utf-8")))}
    await conn.execute("TRUNCATE captura_crua RESTART IDENTITY")
    await conn.execute("TRUNCATE correcoes RESTART IDENTITY")
    await conn.execute("INSERT INTO captura_crua (dono, casa, parceiro, familia, codigo, hash, cru) "
                       "VALUES ('TDonoD', 'SPORTSBETIO', 'conta [Op]', 'sbi', $1, 'h', $2::jsonb)",
                       _D44_COD, _json.dumps(crus[_D44_COD]))
    # a conta é em USDT, como o cru: a linha guarda a stake da casa em `stake_orig`
    await conn.execute("DELETE FROM parceiros WHERE dono = 'TDonoD'")
    await conn.execute("INSERT INTO parceiros (dono, casa, nome, moeda) "
                       "VALUES ('TDonoD', 'Sportsbet.io', 'conta [Op]', 'USDT')")
    await conn.execute("UPDATE bilhetes SET moeda = 'USDT', stake_orig = 30.01, cotacao = 5, "
                       "stake = '150,05' WHERE dono = 'TDonoD' AND codigo_bilhete = $1", _D44_COD)


def test_d44_confere_corrige_e_deixa_rastro():
    """A linha gravada como W (a casa diz L) aparece, é corrigida pelo id e deixa rastro em
    `correcoes`; a aposta sem cru só conta. Depois de corrigida, a conta confere."""
    import conferir_conta

    async def rodar():
        await _reset()
        rows = [_row(casa="Sportsbet.io", parceiro="conta [Op]", codigo_bilhete=_D44_COD,
                     stake="30,01", odd="4,75", resultado="W"),
                _row(casa="Sportsbet.io", parceiro="conta [Op]", codigo_bilhete="SEMCRU")]
        await repository.upsert_bilhetes(rows, "TDonoD")
        pool = await get_pool()
        async with pool.acquire() as conn:
            await _d44_cenario(conn)
            antes = await conferir_conta.divergencias(conn, "TDonoD", "Sportsbet.io", "conta [Op]")
        bid = antes["divergentes"][0]["id"]
        feito = await conferir_conta.aplicar("TDonoD", "Sportsbet.io", "conta [Op]", [bid, 999999])
        async with pool.acquire() as conn:
            depois = await conferir_conta.divergencias(conn, "TDonoD", "Sportsbet.io", "conta [Op]")
            linha = await conn.fetchrow("SELECT resultado, odd, extraction_state FROM bilhetes "
                                        "WHERE id = $1", bid)
            rastro = await conn.fetch("SELECT campo, valor_anterior, valor_novo, origem "
                                      "FROM correcoes WHERE bilhete_id = $1", bid)
        return antes, feito, depois, linha, rastro

    antes, feito, depois, linha, rastro = _run(rodar())
    assert (antes["conferidas"], antes["sem_cru"]) == (1, 1)
    assert [d["campos"] for d in antes["divergentes"]] == [["resultado"]]
    assert antes["divergentes"][0]["oferecida"]
    assert feito["corrigidas"] == 1
    assert feito["recusadas"] == [{"id": 999999, "motivo": "já confere com a casa"}]
    assert linha["resultado"] == "L" and linha["extraction_state"] != "aberta"
    assert ("resultado", "W", "L", "conferir") in [tuple(r) for r in rastro]
    assert depois["divergentes"] == []


def test_d44_correcao_do_botao_nao_trava():
    """Feca, 02/11: a correção feita pelo botão (`origem='conferir'`) não é correção humana. Se a
    linha voltar a divergir (a casa reliquidou), o botão oferece de novo e a resolução por
    carimbo (`campos_corrigidos`) não a trava. Uma correção HUMANA depois disso trava."""
    import conferir_conta

    async def rodar():
        await _reset()
        await repository.upsert_bilhetes(
            [_row(casa="Sportsbet.io", parceiro="conta [Op]", codigo_bilhete=_D44_COD,
                  stake="30,01", odd="4,75", resultado="W")], "TDonoD")
        pool = await get_pool()
        async with pool.acquire() as conn:
            await _d44_cenario(conn)
            bid = await conn.fetchval("SELECT id FROM bilhetes WHERE dono = 'TDonoD'")
        assert (await conferir_conta.aplicar("TDonoD", "Sportsbet.io", "conta [Op]",
                                             [bid]))["corrigidas"] == 1
        travado = await repository.campos_corrigidos([bid], ("resultado", "odd", "stake"))
        async with pool.acquire() as conn:
            # a linha volta a divergir sem passar pela edição (como uma recaptura)
            await conn.execute("UPDATE bilhetes SET resultado = 'W' WHERE id = $1", bid)
            de_novo = await conferir_conta.divergencias(conn, "TDonoD", "Sportsbet.io",
                                                        "conta [Op]")
        assert await repository.atualizar_bilhete(bid, {"resultado": "V"}, "TDonoD")
        humano = await repository.campos_corrigidos([bid], ("resultado", "odd", "stake"))
        async with pool.acquire() as conn:
            depois = await conferir_conta.divergencias(conn, "TDonoD", "Sportsbet.io",
                                                       "conta [Op]")
        return bid, travado, de_novo, humano, depois

    bid, travado, de_novo, humano, depois = _run(rodar())
    assert travado == set()
    assert de_novo["divergentes"][0]["oferecida"]
    assert humano == {bid}
    assert depois["divergentes"][0]["motivo"] == "corrigida à mão"



# ── D44 item 3 (Feca, 03/11/2026): origem em todo caminho que grava `correcoes` ──────────
# "Robô = só ficha, conferir e resolver. Qualquer outra origem, ou NULL, é humana." Mutações:
#   R1 o Resolver sem rastro (volta a NULL)          → test_d44_resolver_grava_origem_e_nao_trava
#   R2 'resolver' fora de ORIGENS_DE_ROBO             → test_d44_resolver_grava_origem_e_nao_trava
#   R3 'bot' dentro de ORIGENS_DE_ROBO                → test_d44_bot_e_script_seguem_humanos
#   R4 origem desconhecida vira robô (filtro por IN)  → test_d44_bot_e_script_seguem_humanos
_D44_CARIMBO = "20260722233620"


def test_d44_resolver_grava_origem_e_nao_trava():
    """A liquidação do "Resolver apostas abertas" (bet365, números da casa) grava
    `origem='resolver'` e não trava a aposta: a resolução seguinte por carimbo e o Conferir
    continuam podendo corrigi-la."""
    import main

    async def rodar():
        await _reset()
        await repository.upsert_bilhetes(
            [_row(casa="Bet365", parceiro="conta [Op]", codigo_bilhete="R1", stake="180,00",
                  odd="1,9", resultado="")], "TDonoR")
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("TRUNCATE correcoes RESTART IDENTITY")
            await conn.execute("UPDATE bilhetes SET aposta_em = $1 WHERE dono = 'TDonoR'",
                               _D44_CARIMBO)
            bid = await conn.fetchval("SELECT id FROM bilhetes WHERE dono = 'TDonoR'")
        feito = await main._resolver_abertas(
            "TDonoR", "Bet365", "conta [Op]",
            [{"carimbo": _D44_CARIMBO, "stake": "180.00", "odd": "1.9", "retorno": "342.00"}],
            True)
        async with pool.acquire() as conn:
            rastro = await conn.fetch("SELECT campo, origem FROM correcoes WHERE bilhete_id = $1",
                                      bid)
        trava = await repository.campos_corrigidos([bid], ("resultado", "odd", "stake"))
        return bid, feito, rastro, trava

    bid, feito, rastro, trava = _run(rodar())
    assert [(i["resultado"], i["gravado"]) for i in feito["resolvidos"]] == [("W", True)], feito
    assert ("resultado", "resolver") in [tuple(r) for r in rastro]
    assert {r["origem"] for r in rastro} == {"resolver"}
    assert trava == set()


def test_d44_bot_e_script_seguem_humanos():
    """'bot' (o tipster digitando), 'script_s321' e NULL são correção HUMANA e travam; só
    ficha, conferir e resolver não travam."""
    async def rodar():
        await _reset()
        origens = [None, "bot", "script_s321", "script_s429", "ficha", "conferir", "resolver"]
        await repository.upsert_bilhetes(
            [_row(codigo_bilhete=f"O{i}") for i in range(len(origens))], "TDonoO")
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("TRUNCATE correcoes RESTART IDENTITY")
            ids = {r["codigo_bilhete"]: r["id"] for r in await conn.fetch(
                "SELECT id, codigo_bilhete FROM bilhetes WHERE dono = 'TDonoO'")}
            por_id = {}
            for i, o in enumerate(origens):
                por_id[ids[f"O{i}"]] = o
                await conn.execute(
                    "INSERT INTO correcoes (bilhete_id, dono, casa, campo, valor_anterior, "
                    "valor_novo, origem) VALUES ($1, 'TDonoO', 'Betano', 'resultado', 'L', 'W', $2)",
                    ids[f"O{i}"], o)
        trava = await repository.campos_corrigidos(list(por_id), ("resultado",))
        return {por_id[b] for b in trava}

    assert _run(rodar()) == {None, "bot", "script_s321", "script_s429"}

def test_d44_correcao_humana_nao_e_desfeita():
    """Quem corrigiu o resultado à mão manda: a divergência aparece, mas o aplicar recusa."""
    import conferir_conta

    async def rodar():
        await _reset()
        await repository.upsert_bilhetes(
            [_row(casa="Sportsbet.io", parceiro="conta [Op]", codigo_bilhete=_D44_COD,
                  stake="30,01", odd="4,75", resultado="L")], "TDonoD")
        pool = await get_pool()
        async with pool.acquire() as conn:
            await _d44_cenario(conn)
            bid = await conn.fetchval("SELECT id FROM bilhetes WHERE dono = 'TDonoD'")
        assert await repository.atualizar_bilhete(bid, {"resultado": "W"}, "TDonoD")
        async with pool.acquire() as conn:
            visto = await conferir_conta.divergencias(conn, "TDonoD", "Sportsbet.io", "conta [Op]")
        feito = await conferir_conta.aplicar("TDonoD", "Sportsbet.io", "conta [Op]", [bid])
        async with pool.acquire() as conn:
            res = await conn.fetchval("SELECT resultado FROM bilhetes WHERE id = $1", bid)
        return visto, feito, res

    visto, feito, res = _run(rodar())
    d = visto["divergentes"][0]
    assert not d["oferecida"] and d["motivo"] == "corrigida à mão"
    assert feito == {"corrigidas": 0, "recusadas": [{"id": d["id"], "motivo": "corrigida à mão"}]}
    assert res == "W"


# ── Migração C (s445): a aposta que troca de código entre aberta e liquidada ────────────────
# O caso: a Stake.com do Gabriel. A aberta de props/XMulti não traz `iid` e a extensão a grava
# com o UUID (`bet.id`); liquidada, ela volta do histórico com o número. Sem adoção, a
# liquidada entrava como linha nova e a aberta ficava `aberta` para sempre ("atrasadas").
# O par vem do cru (`ficha.aliases_do_cru`); aqui ele chega pronto em `aliases`.
_UUID = "18295be1-18c6-4fee-859d-00c401239fca"


def _stc(**kw):
    base = dict(casa="Stake.com", parceiro="gfatuch [Fatuch]", data="10/11/2026",
                esporte="Múltiplos", aposta="Múltiplos", descricao="A // B // C",
                stake="40,00", odd="10,97827363", resultado="")
    base.update(kw)
    return _row(**base)


def test_liquidada_adota_a_aberta_de_outro_codigo():
    """Mutação: tirar a Migração C → 2 linhas, a aberta sobra."""
    async def body():
        await _reset()
        _i, _u, ids, _a, _d = await repository.upsert_bilhetes(
            [_stc(codigo_bilhete=_UUID)], "TAliasA")
        assert (await _get("TAliasA", _UUID))["extraction_state"] == "aberta"
        ins, upd, ids2, alertas, _d2 = await repository.upsert_bilhetes(
            [_stc(codigo_bilhete="689207229", resultado="L")], "TAliasA",
            aliases={"689207229": [_UUID]})
        assert (ins, upd) == (0, 1), "a liquidada entrou como linha nova"
        assert ids2 == ids, "adotou outra linha física"
        assert await _count("TAliasA") == 1
        r = await _get("TAliasA", "689207229")
        assert r["resultado"] == "L" and r["extraction_state"] == "resolvida"
        assert await _get("TAliasA", _UUID) is None
        assert not alertas
    _run(body())


def test_sem_alias_a_liquidada_continua_linha_nova():
    """Controle: sem o par do cru, nada é adotado por semelhança."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([_stc(codigo_bilhete=_UUID)], "TAliasB")
        ins, _u, _i, _a, _d = await repository.upsert_bilhetes(
            [_stc(codigo_bilhete="689207229", resultado="L")], "TAliasB")
        assert ins == 1 and await _count("TAliasB") == 2
    _run(body())


def test_alias_nao_atravessa_conta_nem_dono():
    """O par é da conta: a aberta de OUTRA conta, ou de outro dono, com o mesmo UUID, fica."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes(
            [_stc(codigo_bilhete=_UUID, parceiro="outra [X]")], "TAliasC")
        await repository.upsert_bilhetes([_stc(codigo_bilhete=_UUID)], "TAliasOutro")
        ins, _u, _i, _a, _d = await repository.upsert_bilhetes(
            [_stc(codigo_bilhete="689207229", resultado="L")], "TAliasC",
            aliases={"689207229": [_UUID]})
        assert ins == 1
        assert await _count("TAliasC") == 2
        assert (await _get("TAliasOutro", _UUID))["extraction_state"] == "aberta"
    _run(body())


def test_as_duas_ja_existem_avisa_e_nao_apaga():
    """Liquidada e aberta já gravadas (captura antiga): a adoção colidiria. Não apaga nada,
    não aborta o lote, e AVISA apontando a aberta que sobrou."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([_stc(codigo_bilhete=_UUID)], "TAliasD")
        await repository.upsert_bilhetes(
            [_stc(codigo_bilhete="689207229", resultado="L")], "TAliasD")
        ins, upd, _i, alertas, _d = await repository.upsert_bilhetes(
            [_stc(codigo_bilhete="689207229", resultado="L")], "TAliasD",
            aliases={"689207229": [_UUID]})
        assert (ins, upd) == (0, 1)
        assert await _count("TAliasD") == 2
        assert any(_UUID in a and "689207229" in a for a in alertas), alertas
    _run(body())


# ── s445: bilhete JUNTADO tira da base as linhas que substitui (Cloudbet) ───────────────────
# A captura anterior gravava cada aposta de uma posição com o `uuid`; agora grava uma linha por
# sub-posição. `absorver_consolidadas` move as velhas para a lixeira, e só quando a nova existe.
# Mutações (11/11/2026), 7 de 7 detectadas: sem exigir a linha nova, apagar o próprio código, sem
# a conta no filtro, sem herdar o tipster, sem trocar o `abertas_corte`, e a chamada desligada no
# `/salvar` e no `/captura/ficha`. As duas pontas (o cru
# chega antes ou depois da juntada) em `test_s445_absorcao_nas_duas_pontas`. NÃO COBRE: correção
# manual numa avulsa, que se perde.

def _cb(codigo, **kw):
    base = dict(casa="Cloudbet", parceiro="Conta CB", codigo_bilhete=codigo,
                descricao="POR vs OKC", stake="2,00", odd="10,00", resultado="L")
    base.update(kw)
    return _row(**base)


async def _codigos(dono):
    pool = await get_pool()
    async with pool.acquire() as conn:
        return sorted(r["codigo_bilhete"] for r in await conn.fetch(
            "SELECT codigo_bilhete FROM bilhetes WHERE dono=$1", dono))


def test_s445_juntada_tira_as_avulsas_e_herda_o_tipster():
    async def body():
        await _reset()
        await _sql("DELETE FROM lixeira_bilhetes WHERE dono = 'TJunta'")
        await repository.upsert_bilhetes([_cb("u1"), _cb("u2"), _cb("u3")], "TJunta")
        await _sql("UPDATE bilhetes SET tipster = 'Tip A' WHERE dono = 'TJunta'")
        # Outra conta e outro dono com o MESMO uuid: não podem sair.
        await repository.upsert_bilhetes([_row(casa="Cloudbet", parceiro="Outra", codigo_bilhete="u1",
                                               descricao="POR vs OKC")], "TJunta")
        await repository.upsert_bilhetes([_cb("u2")], "TJuntaB")
        await repository.upsert_bilhetes([_cb("LEG1", stake="6,00")], "TJunta")
        n = await repository.absorver_consolidadas("TJunta", "CLOUDBET", "Conta CB",
                                                   {"LEG1": ["u1", "u2", "u3", "LEG1"]})
        assert n == 3
        assert await _codigos("TJunta") == ["LEG1", "u1"]           # o u1 que sobra é da "Outra"
        assert await _codigos("TJuntaB") == ["u2"]
        assert (await _get("TJunta", "LEG1"))["tipster"] == "Tip A"
        pool = await get_pool()
        async with pool.acquire() as conn:
            lix = await conn.fetchval("SELECT COUNT(*) FROM lixeira_bilhetes WHERE dono='TJunta'")
        assert lix == 3
        # Segunda vez: nada mais a tirar.
        assert await repository.absorver_consolidadas("TJunta", "CLOUDBET", "Conta CB",
                                                      {"LEG1": ["u1", "u2", "u3"]}) == 0
    _run(body())


def test_s445_sem_a_linha_nova_nada_sai():
    """O cru chega antes do `/salvar`: tirar as avulsas antes da juntada existir sumiria com o
    dinheiro até a próxima captura."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([_cb("u1"), _cb("u2")], "TJunta2")
        n = await repository.absorver_consolidadas("TJunta2", "CLOUDBET", "Conta CB",
                                                   {"LEG2": ["u1", "u2"]})
        assert n == 0 and await _codigos("TJunta2") == ["u1", "u2"]
    _run(body())


def test_s445_juntada_troca_os_ids_no_abertas_corte_da_caixa():
    async def body():
        await _reset()
        await repository.upsert_bilhetes([_cb("u1", resultado=""), _cb("u2", resultado=""),
                                          _cb("LEG3", resultado="")], "TJunta3")
        u1, u2, leg = [(await _get("TJunta3", c))["id"] for c in ("u1", "u2", "LEG3")]
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM parceiros WHERE dono = 'TJunta3'")   # rodada anterior
            pid = await conn.fetchval("INSERT INTO parceiros (dono, casa, nome) VALUES "
                                      "('TJunta3', 'Cloudbet', 'Conta CB') RETURNING id")
            await conn.execute("INSERT INTO caixa_mov (dono, parceiro_id, tipo, data, valor, "
                               "abertas_corte) VALUES ('TJunta3', $1, 'inicial', CURRENT_DATE, 0, "
                               "$2::int[])", pid, [u1, u2, 777])
        await repository.absorver_consolidadas("TJunta3", "CLOUDBET", "Conta CB",
                                               {"LEG3": ["u1", "u2"]})
        async with pool.acquire() as conn:
            corte = await conn.fetchval("SELECT abertas_corte FROM caixa_mov WHERE parceiro_id=$1", pid)
            await conn.execute("DELETE FROM parceiros WHERE id=$1", pid)
        assert sorted(corte) == sorted([777, leg])
    _run(body())


def _s445_cenario(monkeypatch):
    import json as _json
    from pathlib import Path
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    import ficha
    import main
    from adaptadores import cb

    fx = Path(__file__).resolve().parent.parent / "extensor" / "harness" / "fixtures" / "cloudbet.posicoes.json"
    crus = {cb.codigo(c): c for c in cb.bilhetes_da_resposta(_json.loads(fx.read_text(encoding="utf-8")))}
    leg = "0dbcfd56af57199afd64a7846b1d8eb2fb038db3"          # 6 apostas juntadas
    sess = SimpleNamespace(dono="TJunta4", casa_key="CLOUDBET", casa=main._casa_display("CLOUDBET"),
                           parceiro="Conta CB")
    monkeypatch.setattr(ficha._captura, "sessao_por_token", lambda t: sess)
    monkeypatch.setattr(ficha._captura, "registrar_versao", lambda s, v: None)
    monkeypatch.delenv("CRU_CAPTURA_DESLIGADA", raising=False)
    monkeypatch.setenv("FICHA_SOMBRA_CASAS", "")
    monkeypatch.setenv("FICHA_CASAS_VIRADAS", "")
    # O cru diz USDT e a moeda do cru vence a da conta: cotação fixa, sem rede.
    monkeypatch.setattr(main._cambio, "carregar", AsyncMock(return_value=None))
    monkeypatch.setattr(main._cambio, "cotacao", lambda m, iso: 1.0 if m == "BRL" else 5.0)

    def tsv(codigos):
        return "\n".join(f"11/11/2026\tBasquete\t\t{sess.casa}\t{sess.parceiro}\tBet Builder\t"
                         f"A [POR vs OKC]\t5\t7\tL\t{c}" for c in codigos)

    async def salvar(codigos):
        return await main.gravar_tsv(main.SalvarRequest(tsv=tsv(codigos), casa=sess.casa,
                                                        parceiro=sess.parceiro), sess.dono, sess.dono)

    async def cru_chega():
        return await ficha.receber({"token": "t", "versao": "0.7.76", "familia": "cb",
                                    "itens": [{"codigo": leg, "cru": crus[leg]}]})

    async def limpar():
        await _reset()
        await _sql("DELETE FROM captura_crua WHERE dono = $1", sess.dono)
        await _sql("DELETE FROM lixeira_bilhetes WHERE dono = $1", sess.dono)
    return sess, leg, cb.absorvidos(crus[leg]), salvar, cru_chega, limpar


def test_s445_absorcao_nas_duas_pontas(monkeypatch):
    """O cru sobe em paralelo ao texto. (1) Cru antes da juntada: ele não tira nada (sem a linha
    nova o dinheiro sumiria), e o `/salvar` da juntada tira. (2) Juntada antes do cru: o `/salvar`
    não sabe o que substituir, e a chegada do cru tira."""
    sess, leg, uuids, salvar, cru_chega, limpar = _s445_cenario(monkeypatch)
    assert len(uuids) == 6

    async def um():
        await limpar()
        await salvar(uuids)
        await cru_chega()
        assert await _codigos(sess.dono) == sorted(uuids)
        r = await salvar([leg])
        assert await _codigos(sess.dono) == [leg]
        assert any("juntadas" in str(a) for a in r.get("alertas") or []), r.get("alertas")
    _run(um())

    async def dois():
        await limpar()
        await salvar(uuids + [leg])
        assert len(await _codigos(sess.dono)) == 7
        await cru_chega()
        assert await _codigos(sess.dono) == [leg]
    _run(dois())


# ── s448: a CASA reliquidou uma aposta já liquidada ──────────────────────────────────────────
# 1win 381894004 da Ellen [Eu] (Feca, 11/11/2026): paga como ganha a 2,84, refeita como perdida
# dois dias depois; o pré-dedup e o `virada._liquidados` pulavam o código liquidado e o banco
# ficou com W para sempre. Mutações em `tools`/scratch da sessão, lista no STATUS.
# Não cobre: a IA lendo o bloco reaberto (dublada nos testes da barreira) e a captura real.

def _uw(codigo, **kw):
    base = dict(casa="1win", parceiro="Ellen [Eu]", codigo_bilhete=codigo,
                descricao="Kristiansund KBK 2º Tempo", stake="40,00", odd="2,84", resultado="W")
    base.update(kw)
    return _row(**base)


async def _linha_1win(dono, codigo):
    pool = await get_pool()
    async with pool.acquire() as conn:
        return await conn.fetchrow("SELECT id, resultado, odd, extraction_state FROM bilhetes "
                                   "WHERE dono = $1 AND codigo_bilhete = $2", dono, codigo)


def test_s448_resolvidos_reabre_a_reliquidada_e_respeita_o_humano():
    """W no banco e L no texto: sai do "já resolvido". Correção HUMANA de resultado (origem
    NULL) manda e segue pulada; a correção de ROBÔ (origem 'ficha') não blinda nada."""
    async def body():
        await _reset()
        d = "TReliq"
        await _sql("DELETE FROM correcoes WHERE dono = $1", d)
        await repository.upsert_bilhetes([_uw("R1"), _uw("R2"), _uw("R3", resultado="L"),
                                          _uw("R4", parceiro="Outra conta")], d)
        r1, r2 = await _linha_1win(d, "R1"), await _linha_1win(d, "R2")
        await _sql("INSERT INTO correcoes (bilhete_id, dono, casa, campo, valor_anterior, "
                   "valor_novo, origem) VALUES ($1, $2, '1win', 'resultado', 'L', 'W', NULL), "
                   "($3, $2, '1win', 'resultado', 'L', 'W', 'ficha')", r2["id"], d, r1["id"])
        cods = ["R1", "R2", "R3", "R4"]
        v = {c: "L" for c in cods}
        return (await repository.get_codigos_resolvidos(cods, d, "1win", "Ellen [Eu]"),
                await repository.get_codigos_resolvidos(cods, d, "1win", "Ellen [Eu]",
                                                        vereditos=v),
                await repository.get_codigos_resolvidos(cods, d, "1win", "Ellen [Eu]",
                                                        vereditos={"R1": "W", "R3": "HL"}))
    sem, com, iguais = _run(body())
    assert sem == {"R1", "R2", "R3"}, "sem vereditos, o pré-dedup é o de sempre"
    assert com == {"R2", "R3"}, "R1 reabre; R2 tem correção humana; R3 já é L"
    assert iguais == {"R1", "R2", "R3"}, "mesma classe não reabre"


def test_s448_upsert_da_reliquidacao_troca_resultado_e_odd():
    """W → L e L → W numa linha JÁ resolvida: o resultado troca (sempre trocou) e a odd vai
    junto, senão a L → W ficaria com a odd velha e o lucro errado. Mesma classe (W → HW) não
    descongela a odd."""
    async def body():
        await _reset()
        d = "TReliqU"
        await repository.upsert_bilhetes([_uw("A1"), _uw("A2", resultado="L", odd="6,18"),
                                          _uw("A3"), _uw("A4")], d)
        await repository.upsert_bilhetes([_uw("A1", resultado="L", odd="8,52"),
                                          _uw("A2", resultado="W", odd="3,17"),
                                          _uw("A3", resultado="HW", odd="9,99"),
                                          _uw("A4", resultado="", odd="9,99")], d)
        return [await _linha_1win(d, c) for c in ("A1", "A2", "A3", "A4")]
    a1, a2, a3, a4 = _run(body())
    assert (a1["resultado"], a1["odd"]) == ("L", "8,52")
    assert (a2["resultado"], a2["odd"]) == ("W", "3,17"), "L → W leva a odd da reliquidação"
    assert (a3["resultado"], a3["odd"]) == ("HW", "2,84"), "mesma classe: odd segue congelada"
    assert (a4["resultado"], a4["odd"]) == ("W", "2,84"),         "releitura SEM resultado (aba Em aberto) não rebaixa nem descongela a odd"
    assert repository.calcular_pl("40,00", a2["odd"], "W") == 86.8


def test_s448_ficha_regrava_a_reliquidada(monkeypatch):
    """A rota da Ficha: o cru final diz W e o banco tem L (a casa reliquidou depois de a linha
    ser gravada). Antes o `_liquidados` pulava o código e nada mudava. Com correção humana de
    resultado, segue pulado."""
    sess, payload, texto = _virada_cenario(monkeypatch, "VAVADA", sombra="VAVADA")

    async def rodar(humano):
        import ficha
        import json as _json
        import virada
        await _reset()
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM correcoes WHERE dono = $1", sess.dono)
            await conn.execute("DELETE FROM captura_crua WHERE dono = $1", sess.dono)
            await conn.execute("DELETE FROM ficha_virada WHERE dono = $1", sess.dono)
            await _simples_no_banco(conn, sess, pela_ficha=True)
            linha = await conn.fetchrow("SELECT id FROM bilhetes WHERE codigo_bilhete = $1",
                                        _SIMPLES)
            # o banco ficou com a liquidação ANTIGA, de outra classe, e de outro cru
            await conn.execute("UPDATE bilhetes SET resultado = 'L', odd = '9,99' WHERE id = $1",
                               linha["id"])
            await conn.execute("UPDATE ficha_virada SET impressao = 'cru-antigo' "
                               "WHERE codigo = $1", _SIMPLES)
            if humano:
                await conn.execute(
                    "INSERT INTO correcoes (bilhete_id, dono, casa, campo, valor_anterior, "
                    "valor_novo, origem) VALUES ($1, $2, 'Vavada', 'resultado', 'W', 'L', NULL)",
                    linha["id"], sess.dono)
            crus = _json.loads((Path(__file__).resolve().parent / "ficha_crus_familias.json")
                               .read_text(encoding="utf-8"))
            f = ficha.montar_ficha("shf", crus[_SIMPLES], "VAVADA")
            feitos, fica = await virada.aplicar(conn, sess.dono, "VAVADA", sess.casa,
                                                sess.parceiro, {_SIMPLES: f})
            r = await conn.fetchrow("SELECT resultado, odd FROM bilhetes WHERE id = $1",
                                    linha["id"])
            return feitos, (r["resultado"], r["odd"])
    feitos, linha = _run(rodar(False))
    assert feitos == {_SIMPLES} and linha == ("W", "1,82"), (linha, feitos)
    feitos, linha = _run(rodar(True))
    assert linha == ("L", "9,99"), "correção humana manda sobre a reliquidação"


# ── 4.1 / 7.4 (s460): o lote do `upsert_bilhetes` é UMA transação, com trava por conta ────
# Mutações provadas (aplicadas ao repository.py, teste vermelho, revertidas):
#   1. sem a transação (`async with pool.acquire() as conn:`) → os três abaixo
#   2. sem o advisory lock                                    → test_s460_lote_da_mesma_conta_espera…
#   3. sem o SAVEPOINT do INSERT                              → test_s460_colisao_no_lote_nao_aborta…
# NÃO cobre: o SAVEPOINT do `_rastro_ficha` (falha de INSERT em `correcoes` não se provoca
# sem dublar a conexão) e a ordem fixa das chaves (deadlock entre dois lotes com as mesmas contas em ordem
# trocada é difícil de provocar de forma determinística aqui; a ordem é `sorted`).

def test_s460_lote_e_atomico(monkeypatch):
    """Erro no fim do lote desfaz o lote INTEIRO. Antes, as linhas já gravadas ficavam."""
    async def explode(*_a, **_k):
        raise RuntimeError("falha no meio do lote")

    async def body():
        await _reset()
        monkeypatch.setattr(repository, "_caixa_adotar_abertas_tardias", explode)
        with pytest.raises(RuntimeError):
            await repository.upsert_bilhetes(
                [_row(codigo_bilhete=f"ATOM{i}") for i in range(5)], "TDono460")
        return await _count("TDono460")
    assert _run(body()) == 0


def test_s460_um_aviso_base_mudou_por_lote():
    """ESC A2: 843 avisos num lote de 1.000 linhas (medido na auditoria). Agora, 1."""
    import asyncpg

    async def body():
        await _reset()
        avisos = []
        ouvinte = await asyncpg.connect(TEST_DB)
        await ouvinte.add_listener("base_mudou", lambda *a: avisos.append(a[3]))
        try:
            await repository.upsert_bilhetes(
                [_row(codigo_bilhete=f"AV{i}") for i in range(40)], "TDono460")
            await asyncio.sleep(0.5)
        finally:
            await ouvinte.close()
        return [a for a in avisos if a == "TDono460"]
    assert len(_run(body())) == 1


def test_s460_lote_da_mesma_conta_espera_o_outro(monkeypatch):
    """Dois `/salvar` da MESMA conta não se intercalam (disputa de órfã, ESC A7); de contas
    diferentes, sim. O lote A fica parado DENTRO da transação dele."""
    original = repository._caixa_adotar_abertas_tardias
    solta = asyncio.Event()
    chamadas = []

    async def segura_o_primeiro(conn, dono, novas):
        chamadas.append(dono)
        if len(chamadas) == 1:
            await solta.wait()
        return await original(conn, dono, novas)

    async def body():
        await _reset()
        monkeypatch.setattr(repository, "_caixa_adotar_abertas_tardias", segura_o_primeiro)
        a = asyncio.ensure_future(repository.upsert_bilhetes(
            [_row(codigo_bilhete="LK1")], "TDono460"))
        await asyncio.sleep(0.3)
        outra = asyncio.ensure_future(repository.upsert_bilhetes(
            [_row(codigo_bilhete="LK3", parceiro="Outra [Eu]")], "TDono460"))
        mesma = asyncio.ensure_future(repository.upsert_bilhetes(
            [_row(codigo_bilhete="LK2")], "TDono460"))
        await asyncio.sleep(0.8)
        estado = (a.done(), outra.done(), mesma.done())
        solta.set()
        await asyncio.gather(a, outra, mesma)
        return estado, await _count("TDono460")
    estado, n = _run(body())
    assert estado == (False, True, False), estado    # só a outra conta passou
    assert n == 3


def test_s460_colisao_no_lote_nao_aborta_o_resto():
    """O `except UniqueViolationError` do INSERT agora roda dentro da transação do lote: sem
    o SAVEPOINT, a 1ª colisão deixaria a transação abortada e o lote inteiro cairia.
    A colisão é provocada de verdade: a sequência do `id` recua para um id que já existe."""
    async def body():
        await _reset()
        await repository.upsert_bilhetes([_row(codigo_bilhete="COL0")], "TDono460")
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("SELECT setval(pg_get_serial_sequence('bilhetes', 'id'), 1, false)")
        await repository.upsert_bilhetes(
            [_row(codigo_bilhete="COL1"), _row(codigo_bilhete="COL2")], "TDono460")
        return await _count("TDono460")
    # COL1 colide no id 1 (cai no `except`, que não acha linha para atualizar); COL2 entra
    assert _run(body()) == 2


# ── 2.6 e 7.6 (s460) ─────────────────────────────────────────────────────────────────────
# Mutações provadas (aplicadas, teste vermelho, revertidas):
#   1. `adicionar_captura_dur` sem a checagem da sessão viva → test_s460_captura_para_sessao…
#   2. recusa também a sessão só em memória                  → test_s460_sessao_so_em_memoria…
#   3. horizonte sem a folga / sem o teto                     → test_s460_horizonte_da_conta

def test_s460_captura_para_sessao_encerrada_e_recusada():
    """2.6, medido em produção (17/11 17:55:41 UTC): o dashboard encerrou a sessão no mesmo
    instante em que a extensão enviou para ela; o INSERT bateu na FK, o servidor guardou a
    captura na memória de uma sessão morta e respondeu 200. A captura sumiu com "enviado"."""
    import captura

    async def body():
        await init_db()
        captura._SESSOES.clear()
        s = await captura.criar_sessao_dur("TDono460", "Superbet", "SUPERBET", "conta [X]")
        ext = await captura.conectar_dur(s.codigo)
        await captura.encerrar_dur(s.sessao_id)          # o dashboard encerra…
        with pytest.raises(captura.SessaoEncerrada):     # …e a extensão envia em seguida
            await captura.adicionar_captura_dur(ext, "texto", "", "bilhete perdido")
        assert not captura.drenar_capturas(ext), "a captura foi para a memória de novo"
    _run(body())


def test_s460_sessao_so_em_memoria_segue_aceitando():
    """Sessão criada com o banco fora nunca teve linha: não é encerrada, segue na memória."""
    import captura

    async def body():
        await init_db()
        captura._SESSOES.clear()
        s = await captura.criar_sessao_dur("TDono460", "Superbet", "SUPERBET", "conta [Y]")
        ext = await captura.conectar_dur(s.codigo)
        pool = await get_pool()
        await pool.execute("DELETE FROM captura_sessao WHERE sessao_id = $1", s.sessao_id)
        assert await captura.adicionar_captura_dur(ext, "texto", "", "bilhete em memória")
        assert [c.data for c in captura.drenar_capturas(ext)] == ["bilhete em memória"]
    _run(body())


def test_s460_horizonte_da_conta():
    """7.6: a janela da captura alcança a última leitura gravada DESTA conta, com folga."""
    from datetime import datetime, timedelta, timezone
    agora = datetime(2026, 11, 17, 12, 0, tzinfo=timezone.utc)
    assert repository._dias_do_horizonte(None, agora) is None
    assert repository._dias_do_horizonte(agora - timedelta(days=92, hours=3), agora) == 93 + 2
    assert repository._dias_do_horizonte(agora - timedelta(hours=1), agora) == 1 + 2
    assert repository._dias_do_horizonte(agora - timedelta(days=900), agora) == 365

    async def body():
        await _reset()
        assert await repository.horizonte_da_conta("TDono460", "Betano", "Feca [Eu]") is None
        await repository.upsert_bilhetes([_row(codigo_bilhete="HZ1")], "TDono460")
        pool = await get_pool()
        await pool.execute("UPDATE bilhetes SET lido_em = NOW() - interval '40 days', "
                           "criado_em = NOW() - interval '50 days' WHERE codigo_bilhete = 'HZ1'")
        dias = await repository.horizonte_da_conta("TDono460", "Betano", "Feca [Eu]")
        outra = await repository.horizonte_da_conta("TDono460", "Betano", "Outra [Eu]")
        return dias, outra
    dias, outra = _run(body())
    # 40 dias e alguns milissegundos arredondam PARA CIMA (41), mais a folga de 2
    assert dias == 43 and outra is None, (dias, outra)


# ── 5.5 (s460): cru recusado no /salvar não conta como processado ─────────────────────────
# Mutações provadas (aplicadas ao ficha.py, teste vermelho, revertidas):
#   1. sem a 2ª consulta do `gravar_cru`        → test_s460_cru_recusado_no_salvar_volta…
#   2. sem o filtro do motivo                    → test_s460_cru_recusado_no_salvar_volta…
#   3. sem o NOT EXISTS da aposta resolvida      → test_s460_cru_recusado_no_salvar_volta…

def test_s460_cru_recusado_no_salvar_volta_a_ser_processado():
    """As 9 do arrudex: o `/salvar` interno recusou (câmbio), o cru ficou "processado" e o
    cru igual seguinte era pulado. Volta enquanto a recusa for a última decisão e a aposta
    não estiver resolvida nesta conta; nunca volta por outro motivo."""
    import ficha

    async def body():
        await _reset()
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM captura_crua WHERE dono = 'TDono460'")
            await conn.execute("DELETE FROM ficha_virada WHERE dono = 'TDono460'")
        item = {"codigo": "C2299104", "cru": {"id": "C2299104", "status": "lost"},
                "hash": "h1", "removidos": []}
        args = ("TDono460", "THUNDERPICK", "Arruda", "thp", "0.7.86", "x")
        [i1] = await ficha.gravar_cru(*args, [item])
        await ficha.marcar_processados([i1])
        assert await ficha.gravar_cru(*args, [item]) == [None]       # processado: pula

        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO ficha_virada (dono, casa, codigo, impressao, estado, motivo) "
                "VALUES ('TDono460', 'THUNDERPICK', 'C2299104', '', 'ia', 'termo fora do dicionário')")
        assert await ficha.gravar_cru(*args, [item]) == [None]       # outro motivo: pula

        async with pool.acquire() as conn:
            await conn.execute("UPDATE ficha_virada SET motivo = 'recusada no /salvar' "
                               "WHERE dono = 'TDono460'")
        volta = await ficha.gravar_cru(*args, [item])

        await repository.upsert_bilhetes([_row(casa="Thunderpick", parceiro="Arruda",
                                               codigo_bilhete="C2299104", resultado="L")],
                                         "TDono460")
        resolvida = await ficha.gravar_cru(*args, [item])
        return i1, volta, resolvida
    i1, volta, resolvida = _run(body())
    assert volta == [i1], "o cru recusado no /salvar não voltou"
    assert resolvida == [None], "aposta já resolvida na conta não reabre o cru"
