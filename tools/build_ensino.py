"""Gera o SharpenUp de ENSINO: o build especial do "ensinar casa nova" (F1).

    python tools/build_ensino.py

Sai em `dist/sharpenup-ensino-<versão>.zip` (`dist/` é gitignored). É o `extensor/` de hoje,
mais três mudanças, e nada além delas:

  1. `recon_casa.js` (de `tools/`) entra na raiz: é o gravador que o popup injeta na aba.
  2. `ensino.js` (de `tools/ensino_popup.js`) entra na raiz, e o `popup.html` ganha o <script>.
  3. O manifest passa a se chamar "SharpenUp Ensino". A VERSÃO é a mesma do SharpenUp normal:
     o servidor cobra versão mínima por número e o build de ensino tem de passar por ele.

O `harness/` fica de fora (é bancada, não extensão).

Quem instala ESTE build tira o SharpenUp normal antes: duas cópias ligadas misturam inject
(memória `varias_copias_da_extensao_misturam_inject`). O pedido vai junto com o zip.

Gate: o script confere que cada uma das três mudanças aconteceu e para com erro se não.
"""
from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
EXT = RAIZ / "extensor"
GRAVADOR = RAIZ / "tools" / "recon_casa.js"
POPUP_ENSINO = RAIZ / "tools" / "ensino_popup.js"
SAIDA = RAIZ / "dist"

TAG_POPUP = '<script src="popup.js"></script>'


def montar() -> tuple[bytes, str]:
    manifest = json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))
    versao = manifest["version"]
    manifest["name"] = "SharpenUp Ensino"
    manifest["description"] = ("SharpenUp com o modo de ensinar casa nova ao Sharpen. "
                               "Só para contas liberadas. Tire o SharpenUp normal antes.")

    popup = (EXT / "popup.html").read_text(encoding="utf-8")
    if popup.count(TAG_POPUP) != 1:
        sys.exit(f"popup.html sem exatamente um {TAG_POPUP!r}: o build não sabe onde pôr o ensino.")
    popup = popup.replace(TAG_POPUP, TAG_POPUP + '\n  <script src="ensino.js"></script>')

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for caminho in sorted(EXT.rglob("*")):
            rel = caminho.relative_to(EXT).as_posix()
            if not caminho.is_file() or rel.startswith("harness/"):
                continue
            if rel == "manifest.json":
                zf.writestr(rel, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
            elif rel == "popup.html":
                zf.writestr(rel, popup)
            elif rel in ("recon_casa.js", "ensino.js"):
                sys.exit(f"extensor/{rel} existe: o ensino não pode morar no SharpenUp normal.")
            else:
                zf.write(caminho, rel)
        zf.write(GRAVADOR, "recon_casa.js")
        zf.write(POPUP_ENSINO, "ensino.js")
    return buf.getvalue(), versao


def conferir(dados: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(dados)) as zf:
        nomes = set(zf.namelist())
        faltam = {"manifest.json", "popup.html", "popup.js", "recon_casa.js", "ensino.js"} - nomes
        if faltam:
            sys.exit(f"zip sem {sorted(faltam)}")
        if any(n.startswith("harness/") for n in nomes):
            sys.exit("o harness entrou no zip")
        if '<script src="ensino.js"></script>' not in zf.read("popup.html").decode("utf-8"):
            sys.exit("popup.html sem o <script> do ensino")
        if json.loads(zf.read("manifest.json"))["name"] != "SharpenUp Ensino":
            sys.exit("manifest sem o nome do build de ensino")


def main() -> None:
    dados, versao = montar()
    conferir(dados)
    SAIDA.mkdir(exist_ok=True)
    destino = SAIDA / f"sharpenup-ensino-{versao}.zip"
    destino.write_bytes(dados)
    print(f"OK  {destino}  ({len(dados) / 1024:.0f} KB, versão {versao})")


if __name__ == "__main__":
    main()
