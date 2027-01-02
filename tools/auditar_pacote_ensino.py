"""Primeira leitura de um pacote de ensino de casa (F3 do docs/PROPOSTA_ENSINAR_CASA.md).

    python tools/auditar_pacote_ensino.py 5                       # o #N do aviso: lido do BANCO
    python tools/auditar_pacote_ensino.py <ensino-N-host.json>    # ou um arquivo já baixado

Com o número, o pacote vem do banco (`tools/baixar_pacote_ensino.py`, s474) e é gravado em
Downloads: ninguém precisa abrir `/admin/ensino/<id>` no navegador. Ele é o
histórico de apostas de uma pessoa: **fica fora do repo** (Downloads), nunca em `extensor/` nem
em `tests/`. A fixture que vai para o harness sai daqui só DEPOIS de anonimizada.

O script não decide nada sozinho. Ele faz a parte mecânica, para a skill `/sharpenup-ensino`:

  1. **Dado pessoal que escapou** da limpeza por nome de campo do `recon_casa.js`: CPF formatado,
     e-mail, token JWT, `Bearer`, e header de credencial com valor. Achou → exit 2.
  2. **Plataforma conhecida** pelo host/caminho das requisições (Altenar, BetBy, Kambi,
     BetConstruct). É PISTA: casa espelho se confirma no `CASA_*.md` da família.
  3. **Onde está o histórico**: as listas de objetos com cara de bilhete, com os campos do 1º
     item e os valores DISTINTOS dos campos de estado (é por eles que se vê ganha/perdida/aberta).
  4. **Rascunho do recon** (s473, o passo rumo à automação): o que nas duas primeiras casas
     ensinadas (Velvetspin, Chute da Sorte) foi deduzido À MÃO sai daqui sozinho:
       - paginação: chave de fim na resposta (`next`, `isLastPage`, `temMais`…) e CURSOR, quando
         o valor de um parâmetro é o id do último item de outra resposta (`antes=19141557`);
       - dinheiro: o trio de campos numéricos em que retorno = stake × odd no centavo, e em
         quantos itens fecha (prova a escala: real ou centavo);
       - código: campos de texto curto `[A-Z0-9]` únicos por item, e ids numéricos (o card
         decide qual é o código; isto só lista os candidatos);
       - múltipla: quantos itens têm mais de uma seleção nas listas internas.
     É RASCUNHO para o `/sharpenup-ensino`: não decide nada, aponta onde olhar.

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
    # Pacote #8 (Jack, 13/12/2026): `?authToken=<uuid>` na URL de um canal de notificações.
    # O que o gravador redige sai como `%3CREDIGIDO%3E`; valor de verdade aqui é credencial.
    ("token na URL", re.compile(r"[?&][\w-]*(?:token|auth|secret|session|jwt)[\w-]*="
                                r"(?!%3CREDIGIDO|<REDIGIDO)[^&\s]{6,}", re.I)),
    ("telefone", re.compile(r"\(\d{2}\)\s?9?\s?\d{4}[-\s]?\d{4}\b")),
    # Pacote #17 (Betako, 02/01/2027): tela do Next.js em texto. O saldo estava num elemento
    # `data-user-balance` e ninguém acusou: só o e-mail, que tem forma própria.
    ("dado da conta na tela", re.compile(r'"data-(?:user|player|customer|account|profile)-[\w-]+"'
                                         r'[^{}]{0,400}?"children"\s*:\s*"(?!<REDIGIDO)[^"]+"', re.I)),
]
HEADER_SEGREDO = re.compile(r"^(authorization|cookie|set-cookie|x-[\w-]*(auth|token|key|session)[\w-]*)$", re.I)

CHAVE_BILHETE = re.compile(r"stake|odd|amount|valor|status|state|result|ticket|bet|aposta|retorno|"
                           r"payout|win|ganho|selec|leg|perna", re.I)
CHAVE_ESTADO = re.compile(r"status|state|result|resultado|situa", re.I)
CHAVE_FIM = re.compile(r"^(next|nextCursor|cursor|isLastPage|lastPage|temMais|hasMore|hasNext|"
                       r"total|totalCount|count|pages|totalPages|pagina|page|pageNumber)$", re.I)
CODIGO_TEXTO = re.compile(r"^[A-Z0-9]{6,14}$")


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


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str) and re.fullmatch(r"-?\d+(\.\d+)?", v.strip()):
        return float(v)
    return None


def paginacao(pacote: dict, rota: str) -> dict:
    """Chaves de fim nas respostas da rota e o parâmetro que é CURSOR (o valor dele é o id do
    último item de outra resposta da mesma rota)."""
    caps = [c for c in pacote.get("capturas", []) if c.get("path") == rota and isinstance(c.get("resposta"), dict)]
    fim = sorted({k for c in caps for k in c["resposta"] if CHAVE_FIM.match(k)})
    ultimos = set()
    for c in caps:
        for _, lista in _listas(c["resposta"]):
            it = lista[-1]
            for k in ("id", "Id", "ID", "betId", "uuid"):
                if it.get(k) is not None:
                    ultimos.add(str(it[k]))
            break
    cursor = sorted({k for c in caps for k, v in (c.get("params") or {}).items() if str(v) in ultimos})
    params = sorted({k for c in caps for k in (c.get("params") or {})})
    return {"fim": fim, "cursor": cursor, "params": params}


def dinheiro(lista: list) -> list[tuple]:
    """(stake, retorno, odd, n, tipo) dos trios de campos numéricos do 1º nível em que retorno =
    stake × odd no centavo, do que fecha em mais itens para o que fecha em menos.

    Quatro cortes, todos nascidos dos dois primeiros pacotes: a ODD tem de ter algum valor com
    decimal (contagem inteira, como `linesCount × selectionsCount`, fecha a conta e não é
    dinheiro); campo que vale 1 em todo item fica fora (é a identidade da multiplicação);
    stake × odd e odd × stake são o mesmo trio; e o retorno é `real` quando zera ou
    falta em algum item (perdida, aberta) e `potencial` quando fecha em TODOS (a casa o calcula
    na colocação, então ele não prova o que foi pago). O real vem primeiro."""
    campos = sorted({k for it in lista for k, v in it.items() if _num(v) is not None})
    # Campo que vale 1 em todo item (`linesCount` numa simples) multiplica qualquer conta.
    campos = [k for k in campos if any(_num(it.get(k)) not in (None, 1.0) for it in lista)]
    decimais = {k for k in campos if any((_num(it.get(k)) or 0) % 1 for it in lista)}
    achados, vistos = [], set()
    for s in campos:
        for r in campos:
            for o in sorted(decimais):
                if len({s, r, o}) < 3 or (r, frozenset((s, o))) in vistos:
                    continue
                n = 0
                for it in lista:
                    vs, vr, vo = _num(it.get(s)), _num(it.get(r)), _num(it.get(o))
                    if vs and vr and vo and vo > 1 and vs > 0 and abs(vr - vs * vo) <= 0.011:
                        n += 1
                if n:
                    vistos.add((r, frozenset((s, o))))
                    real = any(not _num(it.get(r)) for it in lista)
                    achados.append((s, r, o, n, "real" if real else "potencial"))
    return sorted(achados, key=lambda a: (a[4] != "real", -a[3]))


def codigos(lista: list) -> dict:
    """Candidatos a código: texto curto [A-Z0-9] e id numérico, únicos e presentes em todo item."""
    texto, numero = [], []
    for k in sorted({k for it in lista for k in it}):
        vals = [it.get(k) for it in lista]
        if any(v is None for v in vals) or len(set(map(str, vals))) != len(vals):
            continue
        if all(isinstance(v, str) and CODIGO_TEXTO.match(v) and not v.isdigit() for v in vals):
            texto.append(f"{k} (ex. {vals[0]})")
        elif all(isinstance(v, int) and not isinstance(v, bool) for v in vals) or \
                all(isinstance(v, str) and v.isdigit() for v in vals):
            numero.append(f"{k} (ex. {vals[0]})")
    return {"texto": texto, "numero": numero}


def multiplas(lista: list) -> int:
    """Itens com alguma lista interna de objetos com mais de um elemento (seleções/pernas/grupos)."""
    def tem(v):
        if isinstance(v, list):
            if len(v) > 1 and all(isinstance(x, dict) for x in v):
                return True
            return any(tem(x) for x in v)
        if isinstance(v, dict):
            return any(tem(x) for x in v.values())
        return False
    return sum(1 for it in lista if any(tem(v) for v in it.values()))


def rascunho(pacote: dict) -> dict | None:
    """O recon que a skill escrevia à mão, sobre a lista de histórico mais provável."""
    hs = historicos(pacote)
    if not hs:
        return None
    h = hs[0]
    itens = {}
    for c in pacote.get("capturas", []):
        if c.get("path") != h["rota"] or not isinstance(c.get("resposta"), (dict, list)):
            continue
        for caminho, lista in _listas(c["resposta"]):
            if caminho == h["onde"]:
                for it in lista:
                    chave = json.dumps(it, sort_keys=True, ensure_ascii=False)
                    itens[chave] = it
    lista = list(itens.values())
    return {"rota": h["rota"], "metodo": h["metodo"], "itens": len(lista),
            "paginacao": paginacao(pacote, h["rota"]), "dinheiro": dinheiro(lista)[:3],
            "codigos": codigos(lista), "multiplas": multiplas(lista)}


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
    r = rascunho(pacote)
    linhas += ["", "## 4. Rascunho do recon (automático, confira)"]
    if not r:
        linhas.append("- sem histórico, sem rascunho.")
    else:
        pg = r["paginacao"]
        linhas.append(f"- lista: {r['metodo']} {r['rota']} · {r['itens']} bilhete(s) distintos na gravação")
        linhas.append(f"- paginação: fim por {pg['fim'] or 'nenhuma chave conhecida'}; "
                      f"cursor {pg['cursor'] or 'não visto'}; parâmetros {pg['params']}")
        if r["dinheiro"]:
            for s_, r_, o_, n, tipo in r["dinheiro"]:
                linhas.append(f"- dinheiro: {r_} = {s_} × {o_} fecha em {n} item(ns) (retorno {tipo})")
        else:
            linhas.append("- dinheiro: nenhum trio fecha retorno = stake × odd (sem ganha na amostra, "
                          "dinheiro em centavo ou em texto: confira à mão)")
        cd = r["codigos"]
        linhas.append(f"- código (o card decide): texto {cd['texto'] or '-'}; numérico {cd['numero'] or '-'}")
        linhas.append(f"- múltipla: {r['multiplas']} item(ns) com mais de uma seleção")
    return "\n".join(linhas), (2 if vaz else 0)


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("uso: python tools/auditar_pacote_ensino.py <id do pacote | ensino-N-host.json>")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    alvo = sys.argv[1].lstrip("#")
    if alvo.isdigit():
        # O número do aviso (#N): busca NO BANCO, sem navegador (`tools/baixar_pacote_ensino.py`).
        import contextlib, io  # noqa: E401, PLC0415
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import baixar_pacote_ensino as baixar  # noqa: PLC0415
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            if baixar.main([alvo]) != 0:
                sys.exit(saida.getvalue().strip() or f"pacote #{alvo} não encontrado")
        caminho = saida.getvalue().strip().splitlines()[-1]
        print(f"pacote #{alvo} lido do banco → {caminho}\n")
        arq = Path(caminho)
    else:
        arq = Path(sys.argv[1])
    raiz = Path(__file__).resolve().parent.parent
    try:
        arq.resolve().relative_to(raiz)
        print("⚠ O pacote está DENTRO do repo. Mova para fora (Downloads): é dado pessoal.\n")
    except ValueError:
        pass
    texto, codigo = relatorio(json.loads(arq.read_text(encoding="utf-8")))
    print(texto)
    sys.exit(codigo)


if __name__ == "__main__":
    main()
