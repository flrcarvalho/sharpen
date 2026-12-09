"""`tools/baixar_pacote_ensino.py` (s474): o pacote sai do BANCO com o mesmo nome que a rota do
admin daria, e nunca vai para dentro do repo (é dado pessoal).

Mutação (09/12/2026): 2 aplicadas, 2 detectadas. (1) `nome_arquivo` sem o `.replace(':', '_')`
→ falha `test_nome_igual_ao_da_rota_do_admin` (host com porta). (2) `dentro_do_repo` devolvendo
sempre False → falha `test_destino_dentro_do_repo_e_recusado`.

NÃO cobre: o SELECT e a conexão (precisam do Postgres; conferido à mão contra produção em
09/12, pacote #5 byte a byte igual ao `/admin/ensino/5`).
"""
import re
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "tools"))
import baixar_pacote_ensino as b  # noqa: E402


def _nome_da_rota(pid, host):
    """Recorta a f-string REAL do `app/ensino.py` (não reimplementa) e a avalia."""
    src = (RAIZ / "app" / "ensino.py").read_text(encoding="utf-8")
    m = re.search(r'nome = (f"ensino-\{pid\}-[^\n]+\.json")', src)
    assert m, "a rota do admin mudou o nome do arquivo: atualize o baixar_pacote_ensino junto"
    return eval(m.group(1), {}, {"pid": pid, "linha": {"host": host}})  # noqa: S307


@pytest.mark.parametrize("host", ["betbluff10.io", "localhost:8000", "br-chutedasorte.com"])
def test_nome_igual_ao_da_rota_do_admin(host):
    assert b.nome_arquivo(7, host) == _nome_da_rota(7, host)


def test_destino_dentro_do_repo_e_recusado(tmp_path):
    assert b.dentro_do_repo(RAIZ / "tests")
    assert not b.dentro_do_repo(tmp_path)
    with pytest.raises(SystemExit):
        b.main(["5", "--pasta", str(RAIZ / "extensor")])
