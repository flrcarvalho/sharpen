"""Primeira leitura de um pacote de ensino de casa (F3 do docs/PROPOSTA_ENSINAR_CASA.md).

    python tools/auditar_pacote_ensino.py <ensino-N-host.json>

O arquivo é o que o admin baixa em `/admin/ensino/<id>` (link do aviso no Telegram). Ele é o
histórico de apostas de uma pessoa: **fica fora do repo** (Downloads), nunca em `extensor/` nem
em `tests/`. A fixture que vai para o harness sai daqui só DEPOIS de anonimizada.

O script não decide nada sozinho. Ele faz a parte mecânica, para a skill `/sharpenup-ensino`:

  1. **Dado pessoal que escapou** da limpeza por nome de campo do `recon_casa.js`: CPF formatado,
     e-mail, token JWT, `Bearer`, e header de credencial com valor. Achou → exit 2.
  2. **Plataforma conhecida** pelo host/caminho das requisições (Altenar, BetBy, Kambi,
     BetConstruct). É PISTA: casa espelho se confirma no `CASA_*.md` da família.
  3. **Onde está o histórico**: as listas de objetos com cara de bilhete, com os campos do 1º
     item e os valores DISTINTOS dos campos de estado (é por eles que se vê ganha/perdida/aberta).

Gate: `tests/test_auditar_pacote_ensino.py`.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

PLATAFORMAS = [
    ("Altenar", re.compile(r"biahosted|altenar", re.I)),
    ("BetBy", re.compile(r"sptpub|betby", re.I)),
    ("Kambi", re.compile(r"kambi", re.I)),
    ("BetConstruct", re.compile(r"betconstruct|swarm|messagetosport", re.I)),
]

PII_VALOR = [
    ("CPF", re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")),
    ("e-mail", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("token JWT", re.compile(r"\beyJ[\w-]{8,}\.[\w-]{8,}\.")),
    ("Bearer", re.compile(r"\bBearer\s+[\w.-]{8,}", re.I)),
]
HEADER_SEGREDO = re.compile(r"^(authorization|cookie|set-cookie|x-[\w-]*(auth|token|key|session)[\w-]*)$", re.I)

CHAVE_BILHETE = re.compile(r"stake|odd|amount|valor|status|state|result|ticket|bet|aposta|retorno|"
                           r"payout|win|ganho|selec|leg|perna", re.I)
CHAVE_ESTADO = re.compile(r"status|state|result|resultado|situa", re.I)


def _textos(v, caminho="$"):
    """(caminho, string) de todo valor de texto, recursivo."""
    if isinstance(v, str):
        yield caminho, v
    elif isinstance(v, dict):
        for k, x in v.items():
            yield from _textos(x, f"{caminho}.{k}")
    elif isinstance(v, list):
        for i, x in enumerate(v):
            yield from _textos(x, f"{caminho}[{i}]")


def vazamentos(pacote: dict) -> list[str]:
    achados = []
    for c in pacote.get("capturas", []):
        n = c.get("n")
        for k, v in (c.get("headers") or {}).items():
            if HEADER_SEGREDO.match(k) and not str(v).startswith("<REDIGIDO"):
                achados.append(f"captura {n}: header {k} com valor")
        for campo in ("resposta", "corpo", "url"):
            for caminho, s in _textos(c.get(campo), f"{campo}"):
                for nome, rx in PII_VALOR:
                    if rx.search(s):
                        achados.append(f"captura {n}: {nome} em {caminho}")
    return achados


def plataformas(pacote: dict) -> dict[str, int]:
    vistas: dict[str, int] = {}
    for c in pacote.get("capturas", []):
        alvo = c.get("url") or c.get("path") or ""
        for nome, rx in PLATAFORMAS:
            if rx.search(alvo):
                vistas[nome] = vistas.get(nome, 0) + 1
    return vistas


def _listas(v, caminho="$"):
    """(caminho, lista) de toda lista não vazia de objetos."""
    if isinstance(v, list):
        if v and all(isinstance(x, dict) for x in v):
            yield caminho, v
        for i, x in enumerate(v[:3]):
            yield from _listas(x, f"{caminho}[{i}]")
    elif isinstance(v, dict):
        for k, x in v.items():
            yield from _listas(x, f"{caminho}.{k}")


def historicos(pacote: dict) -> list[dict]:
    """Listas com cara de bilhete, da mais provável para a menos."""
    saida = []
    for c in pacote.get("capturas", []):
        if not isinstance(c.get("resposta"), (dict, list)):
            continue
        for caminho, lista in _listas(c["resposta"]):
            chaves = list(lista[0].keys())
            pontos = sum(1 for k in chaves if CHAVE_BILHETE.search(k))
            if pontos < 2:
                continue
            estados: dict[str, list] = {}
            for it in lista:
                for k, x in it.items():
                    if CHAVE_ESTADO.search(k) and not isinstance(x, (dict, list)):
                        vals = estados.setdefault(k, [])
                        if x not in vals and len(vals) < 12:
                            vals.append(x)
            saida.append({"captura": c.get("n"), "metodo": c.get("metodo"), "rota": c.get("path"),
                          "params": sorted((c.get("params") or {}).keys()), "onde": caminho,
                          "itens": len(lista), "pontos": pontos, "campos": chaves[:25],
                          "estados": estados})
    return sorted(saida, key=lambda h: (-h["pontos"], -h["itens"]))


def relatorio(pacote: dict) -> tuple[str, int]:
    meta = pacote.get("meta") or {}
    linhas = [f"# Pacote de ensino: {meta.get('host', '?')}",
              f"{len(pacote.get('capturas', []))} capturas · gerado {meta.get('gerado', '?')}", ""]
    vaz = vazamentos(pacote)
    linhas.append("## 1. Dado pessoal que escapou da limpeza")
    linhas += [f"- ⚠ {v}" for v in vaz] or ["- nada achado pelos padrões (CPF formatado, e-mail, JWT, Bearer, header)"]
    plat = plataformas(pacote)
    linhas += ["", "## 2. Plataforma (pista)"]
    linhas += [f"- {p}: {n} requisição(ões)" for p, n in plat.items()] or ["- nenhuma conhecida: plataforma própria ou nova"]
    linhas += ["", "## 3. Onde está o histórico"]
    hs = historicos(pacote)
    if not hs:
        linhas.append("- nenhuma lista com cara de bilhete. A gravação não pegou a página de apostas.")
    for h in hs[:6]:
        linhas.append(f"- captura {h['captura']} · {h['metodo']} {h['rota']} params={h['params']} · "
                      f"{h['onde']} · {h['itens']} itens")
        linhas.append(f"  campos: {', '.join(h['campos'])}")
        for k, vals in h["estados"].items():
            linhas.append(f"  {k}: {vals}")
    return "\n".join(linhas), (2 if vaz else 0)


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("uso: python tools/auditar_pacote_ensino.py <ensino-N-host.json>")
    arq = Path(sys.argv[1])
    raiz = Path(__file__).resolve().parent.parent
    try:
        arq.resolve().relative_to(raiz)
        print("⚠ O pacote está DENTRO do repo. Mova para fora (Downloads): é dado pessoal.\n")
    except ValueError:
        pass
    texto, codigo = relatorio(json.loads(arq.read_text(encoding="utf-8")))
    sys.stdout.reconfigure(encoding="utf-8")
    print(texto)
    sys.exit(codigo)


if __name__ == "__main__":
    main()
