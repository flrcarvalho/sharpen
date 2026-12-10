#!/usr/bin/env python3
"""Gate: toda casa com Ficha está VIRADA na Railway (s475, decisão do Feca de 10/12/2026).

"Não trabalhamos mais de outra forma": casa de captura com adaptador da Ficha
(`captura.CASAS_COM_FICHA`) entra nas TRÊS listas do serviço `extrator`, sem exceção:

  • `FICHA_SOMBRA_CASAS`      liga o adaptador;
  • `FICHA_CASAS_VIRADAS`     a Ficha grava o bilhete, sem IA;
  • `EXTRACAO_SEM_PENSAMENTO` o que ainda sobra para a IA vai sem pensamento.

O caso que originou o gate (s475): a Oddsturbo ficou de 02/12 a 05/12 fora das listas e
cada captura levava minutos, com ~2.600 tokens de saída por bilhete. Na conferência, mais 10
casas estavam fora (99play, Velvetspin, Chute da Sorte, Betbluff, Superbeteiros, Superscore,
Goldenbet, Locasbet, 1xBit, Kikobet). O `audit_sharpenup` cobra o adaptador, mas não lê a
Railway: a casa ia ao ar com Ficha pronta e desligada.

O CI não alcança a Railway; por isso o gate roda no fluxo da casa nova
(`/sharpenup-casa` Fase 6b, `/sharpenup-ensino` e `/sharpenup-validar`).

Uso:
    python tools/audit_ficha_railway.py            # confere (exit 1 se faltar casa)
    python tools/audit_ficha_railway.py --aplicar  # põe as que faltam nas 3 listas (1 redeploy)

`--aplicar` lê os valores atuais e só ACRESCENTA: casa que está na lista e não tem Ficha
fica (o gate avisa, não tira). `railway variables --set` substitui o valor inteiro e
dispara redeploy; nunca rode com script pesado de banco no ar (s428).
Depois do redeploy: `python scripts/semear_dicionario.py --aplicar`.

Não cobre: se o adaptador ACERTA (isso é a medição Ficha × IA nos crus reais, Fase 6b §4)
nem casa .bet.br (fica fora de `CASAS_COM_FICHA` por decisão de 11/11/2026).
"""
import pathlib
import shutil
import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
from captura import CASAS_COM_FICHA  # noqa: E402

SERVICO = "extrator"
LISTAS = ("FICHA_SOMBRA_CASAS", "FICHA_CASAS_VIRADAS", "EXTRACAO_SEM_PENSAMENTO")


def _railway() -> str:
    exe = shutil.which("railway")
    if not exe:
        sys.exit("FAIL: Railway CLI não encontrada (o gate precisa ler as listas do serviço).")
    return exe


def ler_listas() -> dict[str, list[str]]:
    out = subprocess.run([_railway(), "variables", "--service", SERVICO, "--kv"],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    if out.returncode != 0:
        sys.exit(f"FAIL: railway variables falhou: {out.stderr.strip()[:300]}")
    vals = {}
    for linha in out.stdout.splitlines():
        nome, _, valor = linha.partition("=")
        if nome in LISTAS:
            vals[nome] = [c.strip().upper() for c in valor.split(",") if c.strip()]
    return {n: vals.get(n, []) for n in LISTAS}


def main() -> int:
    aplicar = "--aplicar" in sys.argv[1:]
    listas = ler_listas()
    faltam = {n: sorted(CASAS_COM_FICHA - set(v)) for n, v in listas.items()}
    for n, v in listas.items():
        if "*" in v:
            print(f"AVISO {n} tem '*': o gate confere casa por casa e ignora o curinga.")
        sem_ficha = sorted(set(v) - CASAS_COM_FICHA - {"*"})
        if sem_ficha:
            print(f"AVISO {n} tem casa sem Ficha (fica, o gate não tira): {', '.join(sem_ficha)}")
    if not any(faltam.values()):
        print(f"OK: as {len(CASAS_COM_FICHA)} casas com Ficha estão nas 3 listas da Railway.")
        return 0
    for n, f in faltam.items():
        if f:
            print(f"FAIL {n}: faltam {', '.join(f)}")
    if not aplicar:
        print("Para virar: python tools/audit_ficha_railway.py --aplicar")
        return 1
    args = [_railway(), "variables", "--service", SERVICO]
    for n, v in listas.items():
        args += ["--set", f"{n}={','.join(v + faltam[n])}"]
    out = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", timeout=120)
    if out.returncode != 0:
        print(f"FAIL: railway variables --set falhou: {out.stderr.strip()[:300]}")
        return 1
    depois = ler_listas()
    resto = {n: sorted(CASAS_COM_FICHA - set(v)) for n, v in depois.items()}
    if any(resto.values()):
        print(f"FAIL: depois do --set ainda faltam: {resto}")
        return 1
    print("OK: casas acrescentadas, redeploy disparado. Depois dele: "
          "python scripts/semear_dicionario.py --aplicar")
    return 0


if __name__ == "__main__":
    sys.exit(main())
