"""Sugestão automática de tipster (s488), lado do banco.

Cobre: nasce ligada; só entra aposta criada depois de ligada; cada aposta é tentada uma vez;
sugestão apagada não volta; tipster digitado nunca é sobrescrito; tipster arquivado ou
inexistente não entra; dono não alcança aposta alheia; pílula e filtro contam o mesmo.
NÃO cobre as rotas HTTP nem a tela (`tests/js/sugerir_auto.mjs`).
"""
import asyncio
import os

import pytest

TEST_DB = os.environ.get("TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not TEST_DB, reason="sem TEST_DATABASE_URL — harness de DB só roda com Postgres de teste")

if TEST_DB and not ("localhost" in TEST_DB or "127.0.0.1" in TEST_DB):
    raise RuntimeError("TEST_DATABASE_URL deve ser um Postgres de teste local.")

if TEST_DB:
    os.environ["DATABASE_URL"] = TEST_DB
    import database  # noqa: E402
    import repository  # noqa: E402
    from database import get_pool, init_db  # noqa: E402
    _LOOP = asyncio.new_event_loop()


def _run(coro):
    return _LOOP.run_until_complete(coro)


@pytest.fixture(scope="module", autouse=True)
def _fecha_pool_e_loop():
    yield
    if getattr(database, "_pool", None) is not None:
        _run(database._pool.close())
        database._pool = None
    _LOOP.close()


DONO, OUTRO = "TSug", "TSugB"
CONTA = ("Stake.com", "Gabriel")


async def _reset():
    await init_db()
    pool = await get_pool()
    async with pool.acquire() as conn:
        for t in ("bilhetes", "tipsters"):
            await conn.execute(f"DELETE FROM {t} WHERE dono = ANY($1)", [DONO, OUTRO])
        await conn.execute("DELETE FROM usuarios WHERE username = ANY($1)", [DONO, OUTRO])
        await conn.execute("INSERT INTO usuarios (username, status) VALUES ($1,'ativo'),($2,'ativo')", DONO, OUTRO)
        await conn.execute("INSERT INTO tipsters (dono, nome, arquivado) VALUES ($1,'Ana',FALSE),($1,'Velho',TRUE)", DONO)


async def _aposta(sig, dono=DONO, tipster="", idade="0"):
    pool = await get_pool()
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "INSERT INTO bilhetes (dono, casa, parceiro, assinatura, data, esporte, tipster, aposta, descricao, "
            "stake, odd, resultado, extraction_state, criado_em) VALUES ($1,$2,$3,$4,'01/01/2027','Futebol',$5,"
            "'ML','A vs B','100,00','1,90','W','resolvida', NOW() + $6::text::interval) RETURNING id",
            dono, *CONTA, sig, tipster, idade + " days")


async def _tip(i):
    pool = await get_pool()
    async with pool.acquire() as conn:
        r = await conn.fetchrow("SELECT tipster, origem_tipster FROM bilhetes WHERE id = $1", i)
    return r["tipster"], r["origem_tipster"]


async def _pend(dono=DONO):
    r = await repository.pendentes_de_sugestao(dono, *CONTA)
    return None if r is None else [b["id"] for b in r]


def test_nasce_ligada_e_so_ve_aposta_nova_sem_tipster():
    async def t():
        await _reset()
        assert await repository.sugerir_auto_ligado(DONO)
        await _aposta("velha", idade="-1")
        nova = await _aposta("nova")
        await _aposta("com", tipster="Bia")
        await _aposta("alheia", dono=OUTRO)
        assert await _pend() == [nova]
    _run(t())


def test_desligar_para_e_religar_nao_varre_o_intervalo():
    async def t():
        await _reset()
        await repository.definir_sugerir_auto(DONO, False)
        assert not await repository.sugerir_auto_ligado(DONO)
        assert await _pend() is None
        assert await repository.sugerir_auto_ligado(OUTRO), "desligar um dono nao desliga o outro"
        await _aposta("no_intervalo")
        await repository.definir_sugerir_auto(DONO, True)
        assert await _pend() == []
        nova = await _aposta("depois")
        await repository.definir_sugerir_auto(DONO, True)      # ligar o ligado nao move a data
        assert await _pend() == [nova]
    _run(t())


def test_grava_marca_todas_e_nao_tenta_de_novo():
    async def t():
        await _reset()
        a, b, c, d = [await _aposta(s) for s in "abcd"]
        await repository.atualizar_bilhete(d, {"tipster": "Ana"}, DONO)    # digitado no meio do caminho
        n = await repository.gravar_sugestoes(DONO, [a, b, c, d], {a: "Ana", b: "Velho", c: "NaoExiste", d: "Ana"})
        assert n == 1
        assert await _tip(a) == ("Ana", "sugerido")
        assert (await _tip(b))[0] == "" and (await _tip(c))[0] == ""
        assert await _tip(d) == ("Ana", "humano")
        assert await _pend() == []
        await repository.atualizar_bilhete(a, {"tipster": ""}, DONO)       # o usuario apagou a sugestao
        assert await _pend() == []
    _run(t())


def test_tipster_apagado_a_mao_nao_e_sugerido():
    async def t():
        await _reset()
        a, b = await _aposta("a"), await _aposta("b")
        await repository.atualizar_bilhete(a, {"tipster": "Ana"}, DONO)
        await repository.atualizar_bilhete(a, {"tipster": ""}, DONO)
        await repository.set_tipster_bulk([b], "Ana", DONO)
        await repository.set_tipster_bulk([b], "", DONO)
        assert await _pend() == []
    _run(t())


def test_nao_alcanca_aposta_de_outro_dono():
    async def t():
        await _reset()
        x = await _aposta("x", dono=OUTRO)
        assert await repository.gravar_sugestoes(DONO, [x], {x: "Ana"}) == 0
        assert (await _tip(x))[0] == "" and await _pend(OUTRO) == [x]
    _run(t())


def test_pilula_e_filtro_contam_o_mesmo():
    async def t():
        await _reset()
        a, b = await _aposta("a"), await _aposta("b")
        await repository.gravar_sugestoes(DONO, [a, b], {a: "Ana"})
        inc = await repository.contar_incompletos(DONO)
        lst = await repository.list_bilhetes(DONO, *CONTA, archived="all", pendencia="sugerido")
        assert [r["sugeridos"] for r in inc] == [1] and [r["id"] for r in lst] == [a]
        await repository.atualizar_bilhete(a, {"tipster": "Bia"}, DONO)    # o usuario corrigiu
        assert not await repository.list_bilhetes(DONO, *CONTA, archived="all", pendencia="sugerido")
    _run(t())


def test_pernas_do_perfil_grava_limpa_e_segura_o_cadastro():
    """s489. Perfil só com pernas não é "órfão sem info": a poda da listagem não pode apagá-lo."""
    async def t():
        await _reset()
        pool = await get_pool()
        async with pool.acquire() as conn:
            i = await conn.fetchval("SELECT id FROM tipsters WHERE dono=$1 AND nome='Ana'", DONO)
        assert await repository.atualizar_tipster_info(i, DONO, None, None, None, pernas="3+")
        ana = {r["nome"]: r for r in await repository.list_tipsters_cadastro(DONO)}["Ana"]
        assert ana["pernas"] == "3+" and ana["completo"]
        assert await repository.atualizar_tipster_info(i, DONO, None, None, "x")
        assert (await repository.list_tipsters_cadastro(DONO))[0]["pernas"] == "3+", "None mantém"
        assert await repository.atualizar_tipster_info(i, DONO, None, None, None, pernas="")
        assert (await repository.list_tipsters_cadastro(DONO))[0]["pernas"] is None
    _run(t())
