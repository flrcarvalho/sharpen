"""Alerta de deploy que falhou (s479, 13/12/2026; BACKLOG 4.0f-b).

Em 10/12 e 13/12 dois deploys do `extrator` caíram no healthcheck: o boot esperava o lock do
schema (`init_db`) e desistia. A proteção da s438 segurou o site, porque o deploy anterior fica
no ar, mas **ninguém soube**: o commit ficou fora da produção e os pushes seguintes só de
docs são SKIPPED, então nada o reaplicava. Em 13/12 a home ficou ~3 h com a nota velha.

A Railway manda um webhook do projeto (`Deployment.failed`, `.crashed`, `.oom_killed`) para
esta rota, e ela repassa ao Feca pelo `TELEGRAM_ALERTA_*`, o mesmo canal do aviso diário.
Funciona justamente no caso que importa: quando o deploy NOVO falha, quem recebe é o ANTIGO,
que continua no ar.

Segurança: a rota é pública (a Railway não tem sessão), então o segredo vai no caminho e é
comparado em tempo constante. Sem `RAILWAY_WEBHOOK_SEGREDO`, a rota não existe (404), fail-
closed como o resto. O que sai no Telegram é serviço, ambiente, commit e id do deploy: nada
de usuário. Evento que não é falha é ignorado com 200, para a Railway não ficar reenviando.
"""
from __future__ import annotations

import hmac
import logging
import os

from fastapi import APIRouter, HTTPException, Request

logger = logging.getLogger("scanner")
router = APIRouter()

# Evento → como ele aparece no aviso. Só falha: o resto (deployed, building…) é ruído.
EVENTOS = {
    "Deployment.failed": "FALHOU",
    "Deployment.crashed": "CAIU (crash)",
    "Deployment.oom_killed": "CAIU (sem memória)",
}


def _segredo() -> str:
    return os.environ.get("RAILWAY_WEBHOOK_SEGREDO", "")


def _nome(dic: dict, chave: str) -> str:
    v = dic.get(chave)
    return str((v or {}).get("name") or "?") if isinstance(v, dict) else "?"


def montar(payload: dict) -> str | None:
    """O texto do aviso, ou None quando o evento não é falha."""
    tipo = payload.get("type")
    if tipo not in EVENTOS:
        return None
    det = payload.get("details") if isinstance(payload.get("details"), dict) else {}
    rec = payload.get("resource") if isinstance(payload.get("resource"), dict) else {}
    dep = rec.get("deployment") if isinstance(rec.get("deployment"), dict) else {}
    commit = str(det.get("commitHash") or "")[:7] or "?"
    msg = str(det.get("commitMessage") or "").strip().splitlines()
    linhas = [
        f"Sharpen · deploy {EVENTOS[tipo]}",
        f"{_nome(rec, 'service')} ({_nome(rec, 'environment')}) · commit {commit}"
        + (f" · {msg[0][:120]}" if msg else ""),
    ]
    if tipo == "Deployment.failed":
        linhas.append("O deploy anterior segue no ar: este commit NÃO está em produção. "
                      "Veja o log (lock do schema? script de banco rodando?) e refaça o deploy.")
    else:
        linhas.append("O serviço caiu depois de subir: confira se o site responde.")
    linhas.append(f"deployment {dep.get('id') or '?'}")
    return "\n".join(linhas)


def _disparar_aviso(texto: str) -> None:
    """O aviso do `main` (fire-and-forget, nunca levanta). Import tarde: `main` importa este
    módulo. Função própria para o teste dublar, no molde do `ensino._disparar_aviso`."""
    import main
    main.disparar_aviso(texto)


@router.post("/railway/webhook/{segredo}")
async def receber_webhook(segredo: str, request: Request):
    esperado = _segredo()
    if not esperado or not hmac.compare_digest(segredo.encode(), esperado.encode()):
        raise HTTPException(404, "Not Found")
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "JSON inválido")
    texto = montar(payload if isinstance(payload, dict) else {})
    if texto:
        logger.warning("railway: %s recebido, aviso disparado", payload.get("type"))
        _disparar_aviso(texto)
    return {"ok": True}
