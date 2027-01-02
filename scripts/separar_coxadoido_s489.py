"""Separa o tipster Coxadoido do dono Feca em três, pelo nº de pernas (pedido do Feca, 01/01/2027).

    1 perna  -> Ceni.01      2 pernas -> Telê 92/93      3 ou mais -> MuricyRamalho

SÓ o dono `Feca`: o Gabriel tem um Coxadoido próprio, que fica como está.

A régua: ` // ` separa pernas (MASTER_DESCRICAO), e o bet builder da Cloudbet lista as seleções
com `; ` dentro de um trecho, inclusive dentro de uma dupla. Conferida contra o cru das casas
(4.256 apostas) em 01/01/2027. Múltipla sem as pernas na descrição vai em EXCECOES, à mão.

`origem_tipster` e `sugestao_em` NÃO mudam: sugestão do sistema não vira rótulo humano, senão o
matcher treinaria no próprio chute. O cadastro Coxadoido é arquivado, não apagado.

    python scripts/separar_coxadoido_s489.py             # ensaio
    python scripts/separar_coxadoido_s489.py --aplicar   # grava (retrato antes, em Backups/)
"""
import asyncio
import json
import os
import pathlib
import sys
from collections import Counter

import asyncpg

sys.stdout.reconfigure(encoding="utf-8")
RAIZ = pathlib.Path(__file__).resolve().parent.parent
DONO, ANTIGO = "Feca", "Coxadoido"
NOMES = {1: "Ceni.01", 2: "Telê 92/93", 3: "MuricyRamalho"}
OBS = {1: "Ex-Coxadoido: apostas simples, uma perna.",
       2: "Ex-Coxadoido: duplas, duas pernas.",
       3: "Ex-Coxadoido: triplas ou maiores, três pernas ou mais."}
# Múltiplas cuja descrição não traz as pernas: id -> grupo.
EXCECOES = {396516: 3, 395432: 3}


def pernas(descricao):
    return sum(t.split(" [")[0].count("; ") + 1 if t.startswith("Bet Builder - ") else 1
               for t in (descricao or "").split(" // "))


def _dsn():
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    for linha in (RAIZ / ".env").read_text(encoding="utf-8").splitlines():
        if linha.startswith("DATABASE_URL"):
            return linha.split("=", 1)[1].strip().strip("\"'")
    raise SystemExit("sem DATABASE_URL")


async def main(aplicar):
    conn = await asyncpg.connect(_dsn())
    try:
        async with conn.transaction():
            linhas = await conn.fetch(
                "SELECT id, descricao, aposta, tipster, origem_tipster FROM bilhetes "
                "WHERE dono = $1 AND tipster = $2 ORDER BY id" + (" FOR UPDATE" if aplicar else ""),
                DONO, ANTIGO)
            grupos = {1: [], 2: [], 3: []}
            for r in linhas:
                g = EXCECOES.get(r["id"]) or min(pernas(r["descricao"]), 3)
                grupos[g].append(r["id"])
                if r["aposta"] == "Múltipla" and g == 1:
                    raise SystemExit(f"múltipla sem pernas visíveis: {r['id']} {r['descricao']}")
            print("total", len(linhas), {NOMES[g]: len(i) for g, i in grupos.items()})
            if not aplicar or not linhas:
                print("ENSAIO, nada gravado." if not aplicar else "Nada a fazer.")
                return
            for nome in NOMES.values():
                if await conn.fetchval("SELECT 1 FROM tipsters WHERE dono=$1 AND nome=$2", DONO, nome):
                    raise SystemExit(f"já existe tipster {nome}")
            pasta = RAIZ / "Backups" / "s489-separar-coxadoido"
            pasta.mkdir(parents=True, exist_ok=True)
            with open(pasta / os.environ.get("RETRATO", "retrato.json"), "x", encoding="utf-8") as f:
                json.dump({"dono": DONO, "tipster": ANTIGO, "grupos": {NOMES[g]: i for g, i in grupos.items()}},
                          f, ensure_ascii=False)
            for g, ids in grupos.items():
                await conn.execute("INSERT INTO tipsters (dono, nome, obs) VALUES ($1, $2, $3)",
                                   DONO, NOMES[g], OBS[g])
                r = await conn.execute(
                    "UPDATE bilhetes SET tipster = $1, atualizado_em = NOW() "
                    "WHERE id = ANY($2) AND dono = $3 AND tipster = $4", NOMES[g], ids, DONO, ANTIGO)
                if int(r.split()[-1]) != len(ids):
                    raise SystemExit(f"{NOMES[g]}: esperava {len(ids)}, gravou {r}")
            await conn.execute("UPDATE tipsters SET arquivado = TRUE WHERE dono = $1 AND nome = $2",
                               DONO, ANTIGO)
            print("GRAVADO.")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main("--aplicar" in sys.argv))
