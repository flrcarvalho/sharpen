"""Caixa com câmbio cruzado (s477): a casa liquida numa moeda, a conta é controlada noutra.

O caso: o Arruda cadastrou a Thunderpick em USDT, e a casa guarda tudo em EUR
(`CASA_THUNDERPICK §1.1`). As 300 apostas em EUR ficavam fora da Caixa e o "Resultado"
era o de 4 apostas (−72,88). Decisão do Feca (13/12/2026): o usuário escolhe UMA moeda,
o Sharpen converte sem IA e sem regravar aposta, e a conferência pode não bater no centavo.

Régua: o livro roda na moeda da CASA (lançamento e aposta na moeda da conta convertidos
pelo dia deles), o resultado volta à moeda da conta pela cotação de HOJE, os lançamentos
aparecem como digitados e a diferença do câmbio sobre eles é a linha `cambio`.

Gates, com mutação automática sobre uma cópia do `repository.py`:
1. `_caixa_projetar` (pura) com um `cruzado` montado à mão.
2. `_caixa_cruzado` (async) com um `cambio` dublado: a moeda da casa sai das apostas, e
   o par do USDT é o USD (o USDT/BRL da Binance tem ágio e errava 7% na conta real).

O que NÃO está coberto: a rede do câmbio (PTAX/Binance), a tela (conferida no navegador)
e o bolso de câmbio, que ignora o `cruzado` de propósito (BACKLOG).
"""
import asyncio
import importlib.util
import sys
import types
from decimal import Decimal
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
REPO = RAIZ / "app" / "repository.py"

# 1 EUR = N USDT em cada dia. Hoje 1,20.
CZ = {"moeda": "EUR", "hoje": 1.2,
      "dia": {"2026-10-01": 1.0, "2026-10-02": 1.25, "2026-10-03": 1.1}}

MOVS = [
    {"id": 1, "tipo": "inicial", "data": "2026-10-01", "valor": 100.0, "abertas_corte": [], "criado_em": "1"},
    {"id": 2, "tipo": "deposito", "data": "2026-10-02", "valor": 50.0, "criado_em": "2"},     # 40 EUR
    # dia sem cotação no mapa: usa a ANTERIOR mais próxima (10-03, 1,1) → 10 EUR
    {"id": 3, "tipo": "saque", "data": "2026-10-04", "valor": 11.0, "criado_em": "3"},
]
APOSTAS = [
    # EUR, W 10 @3 → +20 EUR
    {"id": 10, "stake": "60,00", "stake_orig": Decimal("10.00"), "moeda": "EUR", "odd": "3,00",
     "resultado": "W", "data": "02/10/2026"},
    # EUR aberta, 5 EUR presos
    {"id": 11, "stake": "30,00", "stake_orig": Decimal("5.00"), "moeda": "EUR", "odd": "2,00",
     "resultado": "", "data": "03/10/2026"},
    # USDT (moeda da conta), L 11 USDT em 03/10 → 10 EUR → −10 EUR
    {"id": 12, "stake": "60,00", "stake_orig": Decimal("11.00"), "moeda": "USDT", "odd": "2,00",
     "resultado": "L", "data": "03/10/2026"},
    # terceira moeda: fica fora e é contada
    {"id": 13, "stake": "20,00", "stake_orig": Decimal("4.00"), "moeda": "AUD", "odd": "2,00",
     "resultado": "L", "data": "03/10/2026"},
]
# Livro em EUR: 100 + 40 − 10 + (20 − 10) = 140; aberto 5; disponível 135.
# Em USDT hoje (×1,2): banca 168, aberto 6, disponível 162, P/L 12.
# Lançamentos como digitados: 100 + 50 − 11 = 139. Câmbio = 168 − (139 + 12) = 17.


def _conf(valor, projetado):
    return {"id": 9, "tipo": "conferencia", "data": "2026-10-05", "valor": valor,
            "projetado": projetado, "criado_em": "9"}


def _falhas(mod) -> list[str]:
    f = []

    def chk(c, m):
        if not c:
            f.append(m)

    def proj(movs=MOVS, moeda="USDT", cz=CZ, eventos=None):
        return mod._caixa_projetar([dict(m) for m in movs], [dict(a) for a in APOSTAS],
                                   moeda, "Thunderpick", eventos, cruzado=cz)

    r = proj()
    chk(r["banca"] == 168.0, f"banca 140 EUR × 1,2 = 168 USDT (veio {r['banca']})")
    chk(r["aberto"] == 6.0, f"em aberto 5 EUR × 1,2 = 6 (veio {r['aberto']})")
    chk(r["disponivel"] == 162.0, f"disponível 162 (veio {r['disponivel']})")
    chk(r["pl"] == 12.0, f"P/L 10 EUR × 1,2 = 12 (veio {r['pl']})")
    chk(r["n_liquidadas"] == 2, f"EUR e USDT liquidadas entram (veio {r['n_liquidadas']})")
    chk(r["inicial"] == 100.0 and r["depositos"] == 50.0 and r["saques"] == 11.0,
        f"lançamentos como DIGITADOS (veio {r['inicial']}/{r['depositos']}/{r['saques']})")
    cb = r.get("cambio") or {}
    chk(cb.get("valor") == 17.0, f"linha de câmbio 168 − 151 = 17 (veio {cb.get('valor')})")
    chk(cb.get("moeda") == "EUR" and cb.get("n_apostas") == 2,
        f"o câmbio diz a moeda da casa e quantas apostas converteu (veio {cb})")
    soma = r["inicial"] + r["depositos"] - r["saques"] + r["ajustes"] + r["pl"] + cb.get("valor", 0)
    chk(round(soma, 2) == r["banca"], f"as linhas somam a banca ({soma} × {r['banca']})")
    chk(r["n_sem_origem"] == 1, f"só a AUD fica de fora (veio {r['n_sem_origem']})")

    # Tolerância: 1% do disponível (1,62).
    chk(proj(MOVS + [_conf(163.5, 162.0)])["estado"] == "confere", "1,50 de 162 confere")
    chk(proj(MOVS + [_conf(164.0, 162.0)])["estado"] == "divergente", "2,00 de 162 diverge")

    # Sem cruzado: tudo como antes (EUR fora).
    s = proj(cz=None)
    chk(s["cambio"] is None and s["n_sem_origem"] == 3 and s["pl"] == -11.0,
        f"sem cruzado nada muda (veio {s['cambio']}/{s['n_sem_origem']}/{s['pl']})")
    # Conta BRL ignora o cruzado.
    chk(proj(moeda="BRL")["cambio"] is None, "conta BRL ignora o cruzado")
    # Bolso (eventos) ignora o cruzado.
    chk(proj(eventos=[])["cambio"] is None, "com eventos (bolso) o cruzado é ignorado")
    sem_conf_cz = proj(MOVS + [_conf(163.5, 162.0)], cz=None)
    chk(sem_conf_cz["tolerancia"] == 0.0, "sem cruzado a tolerância segue a de sempre")
    return f


def _falhas_async(mod) -> list[str]:
    f = []
    cot = {"EUR": 6.0, "USD": 5.0, "USDT": 5.5, "BRL": 1.0}   # EUR/USD = 1,2 ; EUR/USDT(Binance) = 1,09
    falso = types.ModuleType("cambio")

    async def carregar(moeda, isos):
        return None

    falso.carregar = carregar
    falso.cotacao = lambda moeda, iso: cot.get(moeda)
    velho = sys.modules.get("cambio")
    sys.modules["cambio"] = falso
    mod._hoje_caixa = lambda: "2026-10-05"
    try:
        cz = asyncio.run(mod._caixa_cruzado("USDT", [dict(m) for m in MOVS], [dict(a) for a in APOSTAS]))
        if not cz:
            return ["o cruzado não foi montado"]
        if cz["moeda"] != "EUR":
            f.append(f"a moeda da casa é a das apostas, a mais frequente fora da conta (veio {cz['moeda']})")
        if round(cz["hoje"], 4) != 1.2:
            f.append(f"USDT cruza pelo USD do PTAX, não pela Binance: 6/5 = 1,2 (veio {cz['hoje']})")
        nada = asyncio.run(mod._caixa_cruzado("USDT", [], [dict(APOSTAS[2])]))
        if nada is not None:
            f.append("sem aposta em outra moeda não há cruzado")
        brl = asyncio.run(mod._caixa_cruzado("BRL", [], [dict(a) for a in APOSTAS]))
        if brl is not None:
            f.append("conta BRL nunca tem cruzado")
    finally:
        if velho is not None:
            sys.modules["cambio"] = velho
        else:
            sys.modules.pop("cambio", None)
    return f


def _carregar(src: str, tmp_path, nome="repository_mutado"):
    alvo = tmp_path / f"{nome}.py"
    alvo.write_text(src, encoding="utf-8")
    spec = importlib.util.spec_from_file_location(nome, alvo)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_cruzado_projecao():
    import repository
    assert _falhas(repository) == []


def test_cruzado_montagem(tmp_path):
    mod = _carregar(REPO.read_text(encoding="utf-8").replace("\r\n", "\n"), tmp_path, "repository_copia")
    assert _falhas_async(mod) == []


MUTACOES = [
    ("a volta usa 1:1 em vez de hoje", 'h = float(cz["hoje"])', "h = 1.0"),
    ("o lançamento não converte",
     'm["valor"] = float(m.get("valor") or 0.0) / _caixa_cz_fator(cz, m.get("data"))',
     'm["valor"] = float(m.get("valor") or 0.0)'),
    ("a aposta na moeda da conta não converte", "                    v = v / f\n", ""),
    ("a aposta na moeda da casa fica fora", 'am in ({moeda, cz_moeda} - {""})', "am == moeda"),
    ("a tela mostra o depósito convertido", 'out["depositos"] = lanc_conta["deposito"]',
     'out["depositos"] = out["depositos"] * h'),
    ("sem tolerância de câmbio", 'tol = max(tol, 0.01 * abs(out["disponivel"]))', "pass"),
    ("o bolso também converte", "cruzado and eventos is None and moeda", "cruzado and moeda"),
    ("sem a cotação anterior mais próxima", "antes = [k for k in dia if k <= iso and dia[k]]", "antes = []"),
    ("a conta BRL também cruza", '    if moeda == "BRL":\n        return None\n    from collections', "    from collections"),
]
MUTACOES_ASYNC = [
    ("USDT cruza pela Binance", 'par = "USD" if moeda == "USDT" else moeda', "par = moeda"),
    ("a moeda da casa inclui a da conta", 'if m and m not in ("BRL", moeda)]', 'if m and m != "BRL"]'),
]


@pytest.mark.parametrize("titulo,de,para", MUTACOES, ids=[m[0] for m in MUTACOES])
def test_mutacoes_projecao(tmp_path, titulo, de, para):
    src = REPO.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert src.count(de) == 1, f"âncora «{titulo}» não é única ({src.count(de)})"
    mod = _carregar(src.replace(de, para, 1), tmp_path)
    assert _falhas(mod) or _falhas_async(mod), f"a mutação «{titulo}» passou despercebida"


@pytest.mark.parametrize("titulo,de,para", MUTACOES_ASYNC, ids=[m[0] for m in MUTACOES_ASYNC])
def test_mutacoes_montagem(tmp_path, titulo, de, para):
    src = REPO.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert src.count(de) == 1, f"âncora «{titulo}» não é única ({src.count(de)})"
    mod = _carregar(src.replace(de, para, 1), tmp_path)
    assert _falhas_async(mod), f"a mutação «{titulo}» passou despercebida"
