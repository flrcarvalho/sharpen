"""Sugestão automática de tipster (s488), lado da tela. O SQL está em `test_sugerir_auto_db.py`."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
MJS = RAIZ / "tests" / "js" / "sugerir_auto.mjs"
INDEX = RAIZ / "app" / "static" / "index.html"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node ausente")


def _node(env=None):
    return subprocess.run(["node", str(MJS)], capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, **(env or {})}, timeout=60)


def test_prova_por_execucao():
    r = _node()
    assert r.returncode == 0, r.stdout + r.stderr


MUTACOES = [
    ("ignora o desligado", "if (!d.ligado || !d.bilhetes.length) return '';", ""),
    ("marca só as sugeridas", "tentados: d.bilhetes.map(b => b.id)", "tentados: [...mapa.keys()]"),
    ("queima a tentativa com o matcher fora", "    if (fonte === 'sem-servidor') throw new Error('matcher fora do ar');\n", ""),
    ("queima a tentativa sem perfil", "    if (fonte === 'sem-perfis') return '';\n", ""),
    ("recarrega a lista da conta errada", "if (parceiroSelecionado && parceiroSelecionado.id === parceiro.id) _recarregarGradeDeFora(true);",
     "_recarregarGradeDeFora(true);"),
    ("só o 1º lote", "i < vazios.length; i += 200", "i < 200; i += 200"),
    ("2ª passada fala por cima da base", "if (nome && novatos.has(nome))", "if (nome)"),
]


@pytest.mark.parametrize("nome,de,para", MUTACOES, ids=[m[0] for m in MUTACOES])
def test_mutacao_deixa_vermelho(tmp_path, nome, de, para):
    src = INDEX.read_text(encoding="utf-8")
    assert src.count(de) == 1, f"âncora não é única: {de!r} ({src.count(de)})"
    copia = tmp_path / "index.html"
    copia.write_text(src.replace(de, para), encoding="utf-8")
    assert _node({"ALVO_INDEX": str(copia)}).returncode != 0, f"a mutação «{nome}» passou despercebida"


def test_roda_no_fim_do_processamento():
    src = INDEX.read_text(encoding="utf-8")
    corpo = src[src.index("async function runExtractionCard("):]
    corpo = corpo[:corpo.index("\n}\n")]
    assert corpo.index("_avisarNaoLidas(") < corpo.index("_sugerirAutoDaConta(parceiro)") < corpo.index("} catch (e) {\n    if (e.name === 'AbortError')")
