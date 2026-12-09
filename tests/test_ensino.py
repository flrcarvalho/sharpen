"""Ensino de casa nova, F1 (`app/ensino.py`, `tools/build_newbookies.py`, `tools/recon_casa.js`).

As rotas rodam com pool DUBLÊ (registra cada SQL e devolve a linha de `usuarios` que o teste
pôs), login dublado (o cookie `fdc_sessao=TOK` é o arrudex) e IA dublada. Confere-se o que a rota MANDA ao banco, à IA e
ao Telegram, e o que DEVOLVE à extensão.

O gravador (`esboco`, `exportar`, `contagem`) é provado por execução em
`tests/js/ensino_esboco.mjs`, chamado daqui.

Não cobre: o Postgres de verdade (o DDL de `ensino_pacote` só é exercido no CI com banco), a
IA de verdade (a qualidade da orientação se mede com usuário, não aqui), o popup
(`newbookies/popup.js` fala com `chrome.*` e foi conferido por render), o Chrome mandando o
cookie para a extensão (só se prova instalando) e o `/admin`.

Mutação (02/12/2026): 18 aplicadas, 18 detectadas (12 em `ensino.py`, 3 no gravador, 3 no
build). Na 1ª rodada escaparam duas, ambas defeito do TESTE: a contagem de "cara de aposta"
passava porque o dado tinha uma resposta só (total = suspeitas = 1), e a do popup errou o alvo.
03/12/2026 (New Bookies: login do site no lugar do token, extensão à parte): 9 aplicadas, 9
detectadas (5 em `ensino.py`, 4 no build).
"""
import io
import json
import shutil
import subprocess
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import ensino

RAIZ = Path(__file__).resolve().parent.parent


# ── Dublês ───────────────────────────────────────────────────────────────────

class _Conn:
    def __init__(self, pool):
        self.pool = pool

    async def fetchrow(self, sql, *a):
        self.pool.sql.append(sql)
        self.pool.args.append(a)
        if "FROM usuarios" in sql:
            return self.pool.usuario
        if "FROM ensino_pacote" in sql:
            return self.pool.pacote
        if "UPDATE usuarios" in sql:
            return {"status": "ativo"} if self.pool.usuario else None
        return None

    async def fetchval(self, sql, *a):
        self.pool.sql.append(sql)
        self.pool.args.append(a)
        return 41

    async def execute(self, sql, *a):
        self.pool.sql.append(sql)
        self.pool.args.append(a)
        return "DELETE 0"


class _Acq:
    def __init__(self, pool):
        self.pool = pool

    async def __aenter__(self):
        return _Conn(self.pool)

    async def __aexit__(self, *e):
        return False


class _Pool:
    def __init__(self):
        self.usuario = {"status": "ativo", "ensina_casa": True}
        self.pacote = None
        self.sql, self.args = [], []

    def acquire(self):
        return _Acq(self)


class _IA:
    """Dublê do AsyncAnthropic: guarda o pedido e devolve a resposta que o teste pôs."""

    def __init__(self):
        self.pedidos = []
        self.stop_reason = "end_turn"
        self.texto = json.dumps({"mensagem": "Abra a aba de encerradas.", "rota_historico": "/api/x",
                                 "cobertura": {"aberta": True, "ganha": False, "perdida": False,
                                               "multipla": False}, "pronto": False})
        self.messages = self

    async def create(self, **kw):
        self.pedidos.append(kw)
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            content=[SimpleNamespace(type="text", text=self.texto)],
            usage=SimpleNamespace(input_tokens=1200, output_tokens=90,
                                  cache_read_input_tokens=0, cache_creation_input_tokens=0))


@pytest.fixture
def ambiente(monkeypatch):
    pool = _Pool()
    ia = _IA()
    usos, avisos = [], []

    async def _gp():
        return pool

    def _login(request):
        return "arrudex" if request.cookies.get("fdc_sessao") == "TOK" else None

    async def _uso(*a, **kw):
        usos.append((a, kw))

    monkeypatch.setattr(ensino, "get_pool", _gp)
    monkeypatch.setattr(ensino, "usuario_do_request", _login)
    monkeypatch.setattr(ensino, "registrar_uso", _uso)
    monkeypatch.setattr(ensino, "_ia", lambda: ia)
    monkeypatch.setattr(ensino, "eh_admin", lambda u: u == "Feca")
    monkeypatch.setattr(ensino, "_disparar_aviso", avisos.append)

    app = FastAPI()
    app.include_router(ensino.router)
    quem = {"u": "Feca"}
    app.dependency_overrides[ensino.usuario_atual] = lambda: quem["u"]
    return SimpleNamespace(tc=TestClient(app, cookies={"fdc_sessao": "TOK"}),
                           anon=TestClient(app), pool=pool, ia=ia, usos=usos, avisos=avisos,
                           quem=quem)


ESBOCO = [{"n": 1, "caminho": "/api/conta/apostas", "aposta": True,
           "forma": {"apostas": {"_n": 3, "_valores": {"status": ["Won", "Lost", "Open"]}}}}]
PACOTE = {"meta": {"host": "oddsturbo.com"},
          "capturas": [{"path": "/api/conta/apostas", "suspeito": True, "resposta": {"a": 1}},
                       {"path": "/api/versao", "suspeito": False, "resposta": {"v": 2}}]}


# ── Quem pode ────────────────────────────────────────────────────────────────

def test_status_sem_login_pede_o_site(ambiente):
    r = ambiente.anon.get("/ensino/status")
    assert r.status_code == 200
    assert r.json() == {"liberado": False, "logado": False, "motivo": ensino.SEM_LOGIN}


def test_status_liberado_diz_o_dono(ambiente):
    assert ambiente.tc.get("/ensino/status").json() == \
        {"liberado": True, "logado": True, "dono": "arrudex"}


def test_status_logado_e_nao_liberado_nao_pede_o_site(ambiente):
    ambiente.pool.usuario = {"status": "ativo", "ensina_casa": False}
    d = ambiente.tc.get("/ensino/status").json()
    assert d["liberado"] is False and d["logado"] is True and "liberada" in d["motivo"]


def test_sem_login_nao_grava_nem_chama_a_ia(ambiente):
    r1 = ambiente.anon.post("/ensino/guia", json={"host": "x.com", "esboco": ESBOCO})
    r2 = ambiente.anon.post("/ensino/enviar", json={"host": "x.com", "pacote": PACOTE})
    assert r1.status_code == 401 and r2.status_code == 401
    assert ambiente.ia.pedidos == [] and ambiente.avisos == []


@pytest.mark.parametrize("origem,ok", [
    ("https://site-qualquer.com", False),
    ("chrome-extension://abcdefghijklmnop", True),
    ("http://testserver", True),            # o próprio site
])
def test_post_so_da_extensao_ou_do_proprio_site(ambiente, origem, ok):
    r = ambiente.tc.post("/ensino/guia", json={"host": "x.com", "esboco": ESBOCO},
                         headers={"origin": origem})
    assert (r.status_code == 200) is ok
    assert bool(ambiente.ia.pedidos) is ok


@pytest.mark.parametrize("usuario", [
    {"status": "ativo", "ensina_casa": False},
    {"status": "suspenso", "ensina_casa": True},
    None,
])
def test_conta_nao_liberada_nao_grava_nem_chama_a_ia(ambiente, usuario):
    ambiente.pool.usuario = usuario
    r1 = ambiente.tc.post("/ensino/guia", json={"host": "x.com", "esboco": ESBOCO})
    r2 = ambiente.tc.post("/ensino/enviar", json={"host": "x.com", "pacote": PACOTE})
    assert r1.status_code == 403 and r2.status_code == 403
    assert ambiente.ia.pedidos == [] and ambiente.avisos == []
    assert not any("INSERT" in s for s in ambiente.pool.sql)


# ── A IA guia ────────────────────────────────────────────────────────────────

def test_guia_pede_json_estruturado_e_mede_o_custo(ambiente):
    r = ambiente.tc.post("/ensino/guia", json={"host": "oddsturbo.com",
                                               "esboco": ESBOCO})
    assert r.status_code == 200
    assert r.json()["mensagem"] == "Abra a aba de encerradas."
    pedido = ambiente.ia.pedidos[0]
    assert pedido["model"] == ensino.ENSINO_MODELO
    assert pedido["output_config"]["format"]["schema"] is ensino._SCHEMA_GUIA
    assert "Won" in pedido["messages"][0]["content"]
    (a, kw), = ambiente.usos
    assert kw == {"caminho": "ensino"}
    assert a[0] == "arrudex" and a[1] == "oddsturbo.com" and a[2] == ensino.ENSINO_MODELO
    assert a[5] == {"input": 1200, "output": 90, "cache_read": 0, "cache_write": 0}


def test_recusa_da_ia_vira_502_e_o_custo_fica_medido(ambiente):
    ambiente.ia.stop_reason = "refusal"
    r = ambiente.tc.post("/ensino/guia", json={"host": "x.com", "esboco": ESBOCO})
    assert r.status_code == 502
    assert len(ambiente.usos) == 1


def test_esboco_grande_demais_nao_chega_a_ia(ambiente):
    grande = [{"forma": "x" * (ensino.TETO_ESBOCO + 10)}]
    r = ambiente.tc.post("/ensino/guia", json={"host": "x.com", "esboco": grande})
    assert r.status_code == 413 and ambiente.ia.pedidos == [] and ambiente.usos == []


def test_esboco_vazio_responde_sem_gastar(ambiente):
    r = ambiente.tc.post("/ensino/guia", json={"host": "x.com", "esboco": []})
    assert r.status_code == 200 and r.json()["pronto"] is False
    assert ambiente.ia.pedidos == [] and ambiente.usos == []


# ── O pacote ─────────────────────────────────────────────────────────────────

def test_enviar_grava_o_pacote_purga_antes_e_avisa_o_feca(ambiente):
    r = ambiente.tc.post("/ensino/enviar", json={"host": "oddsturbo.com",
                                                 "versao": "0.7.97-ensino", "pacote": PACOTE})
    assert r.json() == {"ok": True, "id": 41}
    i_purga = next(i for i, s in enumerate(ambiente.pool.sql) if "DELETE FROM ensino_pacote" in s)
    i_ins = next(i for i, s in enumerate(ambiente.pool.sql) if "INSERT INTO ensino_pacote" in s)
    assert i_purga < i_ins
    args = ambiente.pool.args[i_ins]
    assert args[:5] == ("arrudex", "oddsturbo.com", "0.7.97-ensino", 2, 1)
    assert isinstance(args[5], str) and json.loads(args[5]) == PACOTE   # JSONB vai como texto
    assert args[6] == ensino.RETENCAO_DIAS
    (aviso,) = ambiente.avisos
    assert "oddsturbo.com" in aviso and "arrudex" in aviso and "#41" in aviso
    assert "/admin/ensino/41" in aviso
    # s474: o aviso manda PROCESSAR (até produção), e a sessão lê o pacote do banco.
    assert '"processa o pacote de ensino #41"' in aviso


def test_pacote_acima_do_teto_nao_grava(ambiente, monkeypatch):
    monkeypatch.setattr(ensino, "TETO_PACOTE", 100)
    r = ambiente.tc.post("/ensino/enviar", json={"host": "x.com", "pacote": PACOTE})
    assert r.status_code == 413
    assert not any("INSERT" in s for s in ambiente.pool.sql) and ambiente.avisos == []


def test_pacote_sem_capturas_nao_grava(ambiente):
    r = ambiente.tc.post("/ensino/enviar", json={"host": "x.com",
                                                 "pacote": {"meta": {}, "capturas": []}})
    assert r.status_code == 400 and ambiente.avisos == []


# ── Admin ────────────────────────────────────────────────────────────────────

def test_so_o_admin_baixa_o_pacote(ambiente):
    ambiente.pool.pacote = {"host": "oddsturbo.com", "payload": json.dumps(PACOTE)}
    ambiente.quem["u"] = "arrudex"
    assert ambiente.tc.get("/admin/ensino/41").status_code == 403
    ambiente.quem["u"] = "Feca"
    r = ambiente.tc.get("/admin/ensino/41")
    assert r.status_code == 200 and r.json() == PACOTE
    assert "attachment" in r.headers["content-disposition"]


def test_so_o_admin_libera_o_ensino(ambiente):
    ambiente.quem["u"] = "arrudex"
    r = ambiente.tc.post("/admin/usuarios/arrudex/ensino", json={"habilitado": True})
    assert r.status_code == 403
    assert not any("UPDATE usuarios" in s for s in ambiente.pool.sql)
    ambiente.quem["u"] = "Feca"
    r = ambiente.tc.post("/admin/usuarios/arrudex/ensino", json={"habilitado": True})
    assert r.json() == {"ok": True, "ensina_casa": True}


# ── O New Bookies (extensão à parte) ─────────────────────────────────────────

def test_o_sharpenup_normal_nao_carrega_o_ensino():
    ext = RAIZ / "extensor"
    assert not (ext / "recon_casa.js").exists()
    assert "ensino" not in (ext / "popup.html").read_text(encoding="utf-8")
    assert "/ensino/" not in (ext / "popup.js").read_text(encoding="utf-8")


def _build(monkeypatch):
    monkeypatch.syspath_prepend(str(RAIZ / "tools"))
    import build_newbookies
    return build_newbookies


def test_newbookies_tem_gravador_marca_e_nome_proprio(monkeypatch):
    b = _build(monkeypatch)
    dados, versao = b.montar()
    b.conferir(dados)
    with zipfile.ZipFile(io.BytesIO(dados)) as zf:
        man = json.loads(zf.read("manifest.json"))
        assert man["name"] == "New Bookies [Sharpenup]" and man["version"] == versao
        assert zf.read("recon_casa.js") == (RAIZ / "tools" / "recon_casa.js").read_bytes()
        assert zf.read("popup.css") == (RAIZ / "extensor" / "popup.css").read_bytes()


def _zip_com(manifest_extra=None, arquivo_extra=None):
    buf = io.BytesIO()
    man = json.loads((RAIZ / "newbookies" / "manifest.json").read_text(encoding="utf-8"))
    man.update(manifest_extra or {})
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("manifest.json", json.dumps(man))
        for n in ("popup.js", "popup.css", "recon_casa.js", "icons/icon16.png", "icons/icon128.png"):
            zf.writestr(n, "x")
        zf.writestr("popup.html", '<script src="popup.js"></script>')
        if arquivo_extra:
            zf.writestr(arquivo_extra, "x")
    return buf.getvalue()


@pytest.mark.parametrize("extra,arquivo", [
    ({"content_scripts": [{"matches": ["*://*/*"], "js": ["content.js"]}]}, None),
    ({"background": {"service_worker": "background.js"}}, None),
    ({"host_permissions": ["*://*/*"]}, None),
    (None, "stc_inject.js"),
])
def test_build_recusa_o_que_brigaria_com_o_sharpenup(monkeypatch, extra, arquivo):
    b = _build(monkeypatch)
    b.conferir(_zip_com())                       # o zip base passa
    with pytest.raises(SystemExit):
        b.conferir(_zip_com(extra, arquivo))


@pytest.mark.skipif(shutil.which("node") is None, reason="node ausente")
def test_gravador_esboca_e_exporta_sem_vazar_credencial():
    r = subprocess.run(["node", str(RAIZ / "tests" / "js" / "ensino_esboco.mjs")],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
