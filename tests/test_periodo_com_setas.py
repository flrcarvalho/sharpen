"""Hoje, Semana, Mês e Ano com setas, 7d com 7 datas e período que acompanha a tela (s488).

O comportamento é provado em `tests/js/periodo_com_setas.mjs`, sobre as funções recortadas de
produção; aqui ele é invocado e provado por MUTAÇÃO. NÃO cobre o desenho na tela."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
JS = RAIZ / "app" / "static" / "dash" / "assets" / "js"
MJS = RAIZ / "tests" / "js" / "periodo_com_setas.mjs"
ALVOS = {"ALVO_FILTERS": JS / "filters.js", "ALVO_PERF": JS / "charts" / "performance.js"}

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node ausente")


def _node(env=None):
    return subprocess.run(["node", str(MJS)], capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, **(env or {})}, timeout=60)


def test_prova_por_execucao():
    r = _node()
    assert r.returncode == 0, r.stdout + r.stderr


MUTACOES = [
    ("ano não anda", "ALVO_FILTERS", "ini=new Date(a+n,0,1);", "ini=new Date(a,0,1);"),
    ("período fechado termina hoje", "ALVO_FILTERS", "dt:n===0?_today():_ymd(fim)", "dt:_today()"),
    ("semana começa no domingo", "ALVO_FILTERS", "((h.getDay()||7)-1)", "h.getDay()"),
    ("7d volta a ter 8 datas", "ALVO_FILTERS", "d.getDate()-(n-1)", "d.getDate()-n"),
    ("a barra entra no futuro", "ALVO_FILTERS", "st.off=Math.min(0,(st.off||0)+delta)", "st.off=(st.off||0)+delta"),
    ("o período não acompanha", "ALVO_FILTERS", "function rqb(p){_espalharPeriodo(p);", "function rqb(p){"),
    ("Custos e Em Aberto são atropelados", "ALVO_FILTERS", "if(q===p||_PERIODO_PROPRIO.has(q))return;", "if(q===p)return;"),
    ("Custos manda nas outras", "ALVO_FILTERS", "  if(_PERIODO_PROPRIO.has(p))return;\n", ""),
    ("popup perde o deslocamento", "ALVO_PERF", "off:st.off||0,df:st.df", "off:0,df:st.df"),
    ("popup entra no futuro", "ALVO_PERF", "off:Math.min(0,(st.off||0)+delta)", "off:(st.off||0)+delta"),
]


@pytest.mark.parametrize("nome,alvo,de,para", MUTACOES, ids=[m[0] for m in MUTACOES])
def test_mutacao_deixa_vermelho(tmp_path, nome, alvo, de, para):
    src = ALVOS[alvo].read_text(encoding="utf-8")
    assert src.count(de) == 1, f"âncora não é única: {de!r} ({src.count(de)})"
    copia = tmp_path / "alvo.js"
    copia.write_text(src.replace(de, para), encoding="utf-8")
    r = _node({alvo: str(copia)})
    assert r.returncode != 0, f"a mutação «{nome}» passou despercebida"


def test_os_tres_popups_usam_a_mesma_barra():
    app = (JS / "app.js").read_text(encoding="utf-8")
    perf = (JS / "charts" / "performance.js").read_text(encoding="utf-8")
    for sfx in ("", "Casa", "Sport"):
        assert "${_barraPeriodoDrill('%s')}" % sfx in app
        for f in (f"window.navDrill{sfx}=", f"window.setDrill{sfx}Type=", f"window.setDrill{sfx}Quick=",
                  f"window.setDrill{sfx}All=", f"window.setDrill{sfx}Inherit="):
            assert f in perf, f


def test_toda_tela_com_periodo_nasce_com_estado():
    """Contas monta a barra na 1ª visita; sem o estado criado no boot ela não recebia o período."""
    app = (JS / "app.js").read_text(encoding="utf-8")
    corpo = app[app.index("function buildHTML(){"):]
    assert "_PAGS_FILTRO.forEach(gfs);" in corpo[:corpo.index("innerHTML")]
