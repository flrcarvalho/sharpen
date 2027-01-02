"""Tipster definido pelo nº de PERNAS no perfil (s489, pedido do Feca).

Cobre a contagem (Python e tela têm de concordar), a decisão e a rota.
NÃO cobre: o SQL da coluna `pernas` (test_sugerir_auto_db.py) nem a aparência do campo."""
import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

sys.path.insert(0, "app")
import main  # noqa: E402
import matcher  # noqa: E402
from test_rota_sugerir import _post, _sem_cache, cenario  # noqa: E402,F401

RAIZ = Path(__file__).resolve().parent.parent
P1, P2, P3 = "Time A [A v B]", "Time A [A v B] // Time C [C v D]", "A [A v B] // C [C v D] // E [E v F]"
BB = "Bet Builder - X Points: Over 1.5; Y Assists: Under 2.5 [A v B]"
CASOS = [
    (P1, "ML", 1), (P2, "Múltipla", 2), (P3, "Múltipla", 3), (P3 + " // G [G v H]", "Múltipla", 4),
    (BB, "Múltipla", 2), (BB + " // C [C v D]", "Múltipla", 3),
    ("A; B [A v B]", "ML", 1),                 # `;` só conta dentro do bet builder
    ("6x Multis", "Múltipla", None), ("", "ML", None), ("   ", "Múltipla", None),
]
REGRAS = {"Ceni": "1", "Tele": "2", "Muricy": "3+"}


@pytest.mark.parametrize("desc,aposta,n", CASOS)
def test_contagem(desc, aposta, n):
    assert matcher.contar_pernas(desc, aposta) == n


@pytest.mark.skipif(shutil.which("node") is None, reason="node ausente")
def test_a_tela_conta_igual_ao_servidor():
    r = subprocess.run(
        ["node", str(RAIZ / "tests/js/sugerir_pernas.mjs"), json.dumps([c[:2] for c in CASOS])],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
        env={**os.environ, "ALVO_INDEX": str(RAIZ / "app/static/index.html")})
    assert r.returncode == 0, r.stderr
    esperado = [[n, *(matcher.bate_pernas(x, n) for x in ("", "1", "2", "3+"))]
                for n in (matcher.contar_pernas(d, a) for d, a, _ in CASOS)]
    assert json.loads(r.stdout) == esperado


def _linha(tipster, desc, stake="200", casa="Vavada", esporte="Basquete", aposta="Múltipla"):
    return {"tipster": tipster, "descricao": desc, "stake": stake, "casa": casa,
            "esporte": esporte, "aposta": aposta}


def _decidir(m, ativos, regras, desc, stake="200", esporte="Basquete", aposta="Múltipla", **k):
    return matcher.decidir(m, ativos, regras, "Vavada", esporte, aposta, stake, desc, **k)


def test_so_pernas_decide_sem_historico():
    m = matcher.treinar([])
    for desc, ap, nome in ((P1, "ML", "Ceni"), (P2, "Múltipla", "Tele"), (P3, "Múltipla", "Muricy")):
        assert _decidir(m, REGRAS, REGRAS, desc, aposta=ap) == nome
    assert _decidir(m, REGRAS, REGRAS, "6x Multis") is None


def test_com_outro_tipster_o_historico_decide_entre_os_que_batem():
    m = matcher.treinar([_linha("Tele", P2)] * 40 + [_linha("Muricy", P3)] * 40
                        + [_linha("Peixe", P2, "56", esporte="Futebol")] * 80)
    ativos = [*REGRAS, "Peixe"]
    assert _decidir(m, ativos, REGRAS, P2) == "Tele"
    assert _decidir(m, ativos, REGRAS, P3) == "Muricy"
    assert _decidir(m, ativos, REGRAS, P2, "56", "Futebol") == "Peixe"


def test_com_outro_tipster_sem_historico_nao_ha_chute():
    assert _decidir(matcher.treinar([]), [*REGRAS, "Peixe"], REGRAS, P2) is None


def test_sobrar_so_quem_nao_declarou_nao_vira_certeza():
    assert _decidir(matcher.treinar([]), ["Tele", "Peixe"], {"Tele": "2"}, P3) is None


def test_quem_nao_bate_nao_come_a_folga_do_irmao():
    """O caso medido: mesma casa, esporte e stake; só as pernas separam."""
    m = matcher.treinar([_linha("Tele", P2)] * 3 + [_linha("Muricy", P3)] * 3 + [_linha("Peixe", P2, "56", esporte="Futebol")] * 60)
    ativos = [*REGRAS, "Peixe"]
    assert _decidir(m, ativos, {}, P2) is None, "sem a regra o irmão empata (senão o teste não prova nada)"
    assert _decidir(m, ativos, REGRAS, P2) == "Tele"


def test_esporte_exclusivo_nao_passa_por_cima_das_pernas():
    dom = {"dardos": ("Muricy", 40, 40)}
    assert _decidir(matcher.treinar([]), [*REGRAS, "Peixe"], REGRAS, P2, esporte="Dardos", dominio=dom) is None
    assert _decidir(matcher.treinar([]), [*REGRAS, "Peixe"], REGRAS, P3, esporte="Dardos", dominio=dom) == "Muricy"


def test_dois_com_a_mesma_quantidade_o_historico_separa():
    regras = {"A": "2", "B": "2"}
    m = matcher.treinar([_linha("A", P2, "200")] * 40 + [_linha("B", P2, "56", esporte="Futebol")] * 40)
    assert _decidir(m, regras, regras, P2) == "A"
    assert _decidir(matcher.treinar([]), regras, regras, P2) is None


def test_sem_pernas_declaradas_nada_muda():
    m = matcher.treinar([_linha("A", P2, "200")] * 40 + [_linha("B", P2, "56", esporte="Futebol")] * 40)
    for st, esp in (("200", "Basquete"), ("56", "Futebol"), ("77", "Tênis")):
        assert _decidir(m, ["A", "B"], {}, P2, st, esp) == matcher.sugerir(
            m, ["A", "B"], "Vavada", esp, "Múltipla", st, P2)


# ── rota ─────────────────────────────────────────────────────────────────────
@pytest.fixture
def com_pernas(cenario, monkeypatch):  # noqa: F811
    async def _cad(dono, incluir_arquivados=False):
        return [{"nome": n, "pernas": cenario["regras"].get(n)} for n in cenario["ativos"]]
    monkeypatch.setattr(main, "list_tipsters_cadastro", _cad)
    cenario["ativos"], cenario["regras"] = list(REGRAS), dict(REGRAS)
    return cenario


def _b(i, desc, aposta="Múltipla", casa="Vavada"):
    return {"id": str(i), "casa": casa, "esporte": "Basquete", "aposta": aposta, "stake": "200,00", "descricao": desc}


def test_rota_so_pernas_responde_mesmo_sem_historico(com_pernas):
    r = _post([_b(1, P1, "ML"), _b(2, P2), _b(3, P3), _b(4, "6x Multis")])
    assert r["fonte"] == "evidencia"
    assert r["sugestoes"] == {"1": "Ceni", "2": "Tele", "3": "Muricy"}


def test_rota_casa_dedicada_respeita_as_pernas(com_pernas):
    com_pernas["dedicadas"] = {"vavada": ["Muricy"]}
    assert _post([_b(1, P2), _b(2, P3)])["sugestoes"] == {"1": "Tele", "2": "Muricy"}


def test_rota_sem_historico_e_com_outro_ativo_segue_declarativo(com_pernas):
    com_pernas["ativos"].append("Peixe")
    assert _post([_b(1, P2)])["fonte"] == "declarativo"


def test_valor_invalido_e_recusado(com_pernas):
    from test_rota_sugerir import cliente
    assert cliente.patch("/tipsters/1/info", json={"pernas": "4"}).status_code == 422


# ── mutações ─────────────────────────────────────────────────────────────────
MUT_PY = [
    ("matcher.py", '''if t.startswith("Bet Builder - ") else 1''', '''if False else 1'''),
    ("matcher.py", "return None if n == 1 and _norm(aposta) == \"múltipla\" else n", "return n"),
    ("matcher.py", 'n >= 3 if regra == "3+"', 'n == 3 if regra == "3+"'),
    ("matcher.py", "if len(cabem) == 1 and all(regras.get(x) for x in ativos)", "if len(cabem) == 1"),
    ("matcher.py", "if len(cabem) == 1 and all(regras.get(x) for x in ativos)", "if False"),
    ("matcher.py", "return sugerir(m, cabem, casa", "return sugerir(m, ativos, casa"),
    ("main.py", "so_pernas or modelo.treino", "modelo.treino"),
]


def _mutar(pasta, arq, de, para):
    """True = a mutação foi detectada (o pytest do arquivo mutado ficou vermelho)."""
    ign = shutil.ignore_patterns("__pycache__")
    for d in ("app", "global", "casas", "tests/js"):
        shutil.copytree(RAIZ / d, pasta / d, ignore=ign)
    for t in ("conftest.py", "test_rota_sugerir.py", "test_sugerir_pernas.py"):
        shutil.copy(RAIZ / "tests" / t, pasta / "tests" / t)
    alvo = pasta / "app" / arq
    src = alvo.read_bytes().decode("utf-8").replace("\r\n", "\n")
    assert src.count(de) == 1, f"âncora não é única: {de!r}"
    alvo.write_text(src.replace(de, para), encoding="utf-8")
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider",
                        "tests/test_sugerir_pernas.py"],
                       cwd=pasta, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "MUTANDO": "1"}, timeout=110)
    return r.returncode == 1


@pytest.mark.skipif(bool(os.environ.get("MUTANDO")), reason="já dentro de uma mutação")
def test_cada_mutacao_e_detectada(tmp_path):
    with ThreadPoolExecutor(4) as ex:         # em paralelo: cada uma sobe um pytest próprio
        r = list(ex.map(lambda x: _mutar(tmp_path / str(x[0]), *x[1]), enumerate(MUT_PY)))
    assert all(r), [m[1:] for m, ok in zip(MUT_PY, r) if not ok]
