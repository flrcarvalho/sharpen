"""Captura segue em segundo plano quando a conta da tela muda (s490, relato do Feca).

O comportamento roda em `tests/js/captura_segundo_plano.mjs`, sobre o trecho real do
`index.html`. Aqui: verde no código de hoje e VERMELHO em cada mutação (numa cópia).
Mutação inócua, de propósito fora da lista: não confirmar (ack) na 1ª entrega. A captura volta e é
confirmada na volta seguinte, pela lista de vistos.
NÃO cobre o `runExtractionCard` nem a aba do Sharpen fechada no meio.
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
MJS = RAIZ / "tests" / "js" / "captura_segundo_plano.mjs"
INDEX = RAIZ / "app" / "static" / "index.html"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node ausente")


def _rodar(env_extra=None):
    return subprocess.run(["node", str(MJS)], capture_output=True, text=True, encoding="utf-8",
                          env=dict(os.environ, **(env_extra or {})), timeout=60)


def test_prova_por_execucao():
    r = _rodar()
    assert r.returncode == 0, r.stdout + r.stderr


MUTACOES = [
    ("a troca não passa a captura", "_seguiu = _extPassarAdiante();", "_seguiu = false;"),
    ("lote mexido segue mesmo assim", "  if (temAlgo && !daCaptura) return false;\n", ""),
    ("formulário não é limpo", "  if (temAlgo) limparExtrator(true);", "  if (false) limparExtrator(true);"),
    ("ponte fica com a tela", "  extSessao = null;                       // a ponte", "  // a ponte"),
    ("não espera a leitura anterior", "      if (pr && !pr.fim) continue;\n", ""),
    ("não espera a fila calar", "Date.now() - ultima < limite) continue;", "false) continue;"),
    ("fecha a ponte logo depois do envio", "espera = EXT_FUNDO_SOBRA_MS;", "break;"),
    ("captura repetida entra de novo", "{ job.ack.push(c.id); continue; }", "{ job.ack.push(c.id); }"),
    ("print na espera curta", "job.arquivos.length ? EXT_AUTO_ESPERA_IMG_MS : EXT_AUTO_ESPERA_MS", "EXT_AUTO_ESPERA_MS"),
    ("print além do limite se perde", "{ cheio = true; continue; }",
     "{ job.ack.push(c.id); job.vistos.add(c.id); continue; }"),
    ("usa a conta da tela", "form.append('casa', parceiro.casa);", "form.append('casa', parceiroSelecionado.casa);"),
    ("nunca fecha a ponte", "fetch(`/captura/sessao/${job.sessao_id}/encerrar`", "void (`${job.sessao_id}`"),
    ("página recarrega no meio", "_activeStreams.size || _extFundo.size", "_activeStreams.size"),
]


@pytest.mark.parametrize("nome,de,para", MUTACOES, ids=[m[0] for m in MUTACOES])
def test_mutacao_deixa_vermelho(tmp_path, nome, de, para):
    txt = INDEX.read_text(encoding="utf-8")
    assert txt.count(de) == 1, f"alvo da mutação não achado: {de!r}"
    copia = tmp_path / "index.html"
    copia.write_text(txt.replace(de, para), encoding="utf-8")
    r = _rodar({"ALVO_INDEX": str(copia)})
    assert r.returncode != 0, f"mutação '{nome}' passou verde:\n{r.stdout}"
