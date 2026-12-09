"""Busca um pacote de ensino NO BANCO e grava o `.json` fora do repo (s474, decisão do Feca).

    python tools/baixar_pacote_ensino.py            # lista os pacotes recentes (id, quem, casa)
    python tools/baixar_pacote_ensino.py 5          # grava ~/Downloads/ensino-5-<host>.json

POR QUE EXISTE
--------------
O pacote JÁ está no nosso banco no instante em que o usuário envia pelo New Bookies
(`POST /ensino/enviar` grava em `ensino_pacote`). Até o pacote #5 (09/12/2026) a auditoria
começava por alguém logado como admin abrir `/admin/ensino/<id>` e baixar o arquivo: um passo
humano que repetia o que o banco já tinha, e que parou a auditoria do #4 até o Feca entrar no
site. Feca: "user exportou, já vai pra nossa base; aqui eu aviso pra processar e processa".

O que faz: UM `SELECT` (só leitura) em `ensino_pacote`, com a URL pública do Postgres lida da
Railway CLI (`railway variables --service Postgres --kv`, nunca impressa). Grava o `payload`
EXATAMENTE como a rota do admin serviria, com o mesmo nome de arquivo
(`ensino-<id>-<host>.json`), em `~/Downloads` — fora do repo, porque é o histórico de apostas
de uma pessoa (`/sharpenup-ensino` §0).

`--url-env VAR` lê a URL de uma variável de ambiente (Postgres de teste) em vez da Railway.
`--pasta DIR` troca o destino (nunca dentro do repo: o script recusa).
"""
from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def nome_arquivo(pid: int, host: str) -> str:
    """O mesmo nome que `GET /admin/ensino/{pid}` põe no Content-Disposition."""
    return f"ensino-{pid}-{(host or '').replace(':', '_')}.json"


def dentro_do_repo(p: Path) -> bool:
    try:
        p.resolve().relative_to(RAIZ)
        return True
    except ValueError:
        return False


def _url_railway() -> str:
    out = subprocess.run(["railway", "variables", "--service", "Postgres", "--kv"],
                         cwd=RAIZ, capture_output=True, text=True, shell=(os.name == "nt")).stdout
    for ln in out.splitlines():
        if ln.startswith("DATABASE_PUBLIC_URL="):
            return ln.split("=", 1)[1].strip()
    sys.exit("Railway CLI sem DATABASE_PUBLIC_URL (rode `railway status` e confira o link do projeto).")


async def _rodar(url: str, pid: int | None, pasta: Path) -> int:
    import asyncpg  # noqa: PLC0415  (dependência do app; import tarde para o --help rodar sem ela)
    conn = await asyncpg.connect(url)
    try:
        if pid is None:
            linhas = await conn.fetch(
                "SELECT id, dono, host, n_capturas, n_suspeitas, criado_em FROM ensino_pacote "
                "ORDER BY id DESC LIMIT 15")
            if not linhas:
                print("nenhum pacote no banco (a retenção apaga em 30 dias).")
            for r in linhas:
                print(f"#{r['id']:<4} {str(r['criado_em'])[:16]}  {r['dono']:<12} {r['host']:<28} "
                      f"{r['n_capturas']} respostas, {r['n_suspeitas']} com cara de aposta")
            return 0
        r = await conn.fetchrow(
            "SELECT host, payload::text AS payload FROM ensino_pacote WHERE id = $1", pid)
    finally:
        await conn.close()
    if not r:
        print(f"pacote #{pid} não está no banco (id errado, ou já apagado pela retenção de 30 dias).")
        return 1
    destino = pasta / nome_arquivo(pid, r["host"])
    destino.write_text(r["payload"], encoding="utf-8")
    print(destino)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("id", nargs="?", type=int, help="id do pacote (o #N do aviso); sem ele, lista")
    ap.add_argument("--url-env", help="variável de ambiente com a URL do Postgres (em vez da Railway)")
    ap.add_argument("--pasta", default=str(Path.home() / "Downloads"))
    a = ap.parse_args(argv)
    pasta = Path(a.pasta)
    if dentro_do_repo(pasta):
        sys.exit("destino dentro do repo: o pacote é dado pessoal e fica fora (Downloads).")
    pasta.mkdir(parents=True, exist_ok=True)
    url = os.environ[a.url_env] if a.url_env else _url_railway()
    if hasattr(sys.stdout, "reconfigure"):   # o auditor chama com stdout redirecionado
        sys.stdout.reconfigure(encoding="utf-8")
    return asyncio.run(_rodar(url, a.id, pasta))


if __name__ == "__main__":
    sys.exit(main())
