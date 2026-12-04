"""Gera o New Bookies [Sharpenup]: a extensão de ensinar casa nova ao Sharpen (F1).

    python tools/build_newbookies.py

Sai em `dist/newbookies-<versão>.zip` (`dist/` é gitignored) e na pasta `dist/newbookies/`,
pronta para "Carregar sem compactação" no teste local.

É uma extensão À PARTE do SharpenUp (Feca, 03/12/2026: "nada no sharpenup normal; esse modelo é
só para algumas pessoas, é especial"). Não captura nada, e por isso convive com o SharpenUp no
mesmo Chrome sem desinstalar nenhum dos dois. O zip junta:

  1. `newbookies/` (manifest, popup.html, popup.js): o que é só dela;
  2. `tools/recon_casa.js`: o gravador que o popup injeta na aba (um arquivo só no repo, que
     também serve ao recon de console);
  3. `extensor/popup.css` e `extensor/icons/`: a marca do SharpenUp, sem cópia no repo.

A versão é a do `newbookies/manifest.json`, própria: o servidor não cobra versão dela.

Gate: `conferir` para com erro se faltar arquivo, se entrar content script ou injeção de casa
(aí ela voltaria a brigar com o SharpenUp) ou se a permissão de host sair do www.sharpen.bet.
"""
from __future__ import annotations

import io
import json
import shutil
import sys
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
NB = RAIZ / "newbookies"
EXT = RAIZ / "extensor"
SAIDA = RAIZ / "dist"

NOME = "New Bookies [Sharpenup]"
HOST_API = "https://www.sharpen.bet/*"


def arquivos() -> list[tuple[Path, str]]:
    """(origem, caminho no zip) de tudo que entra."""
    itens = [(p, p.relative_to(NB).as_posix()) for p in sorted(NB.rglob("*")) if p.is_file()]
    itens.append((RAIZ / "tools" / "recon_casa.js", "recon_casa.js"))
    itens.append((EXT / "popup.css", "popup.css"))
    itens += [(p, "icons/" + p.name) for p in sorted((EXT / "icons").glob("*.png"))]
    return itens


def montar() -> tuple[bytes, str]:
    versao = json.loads((NB / "manifest.json").read_text(encoding="utf-8"))["version"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for origem, nome in arquivos():
            zf.write(origem, nome)
    return buf.getvalue(), versao


def conferir(dados: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(dados)) as zf:
        nomes = set(zf.namelist())
        faltam = {"manifest.json", "popup.html", "popup.js", "popup.css", "recon_casa.js",
                  "icons/icon16.png", "icons/icon128.png"} - nomes
        if faltam:
            sys.exit(f"zip sem {sorted(faltam)}")
        man = json.loads(zf.read("manifest.json"))
        if man.get("name") != NOME:
            sys.exit(f"manifest sem o nome {NOME!r}")
        if man.get("content_scripts") or man.get("background"):
            sys.exit("o New Bookies não pode ter content script nem background: brigaria com o SharpenUp")
        if any(n.endswith("_inject.js") or n == "content.js" for n in nomes):
            sys.exit("injeção de casa entrou no zip")
        if man.get("host_permissions") != [HOST_API]:
            sys.exit(f"host_permissions tem de ser só {HOST_API}")
        if '<script src="popup.js"></script>' not in zf.read("popup.html").decode("utf-8"):
            sys.exit("popup.html sem o popup.js")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    dados, versao = montar()
    conferir(dados)
    SAIDA.mkdir(exist_ok=True)
    destino = SAIDA / f"newbookies-{versao}.zip"
    destino.write_bytes(dados)
    pasta = SAIDA / "newbookies"
    shutil.rmtree(pasta, ignore_errors=True)
    with zipfile.ZipFile(io.BytesIO(dados)) as zf:
        zf.extractall(pasta)
    print(f"OK  {destino}  ({len(dados) / 1024:.0f} KB, versão {versao})\n    pasta: {pasta}")


if __name__ == "__main__":
    main()
