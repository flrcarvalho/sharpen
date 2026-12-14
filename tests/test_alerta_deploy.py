"""s479 (13/12/2026): alerta de deploy que falhou (`app/alerta_deploy.py`) e a conta de dias
úteis do PTAX parado (`aviso_diario.dias_uteis_sem_ptax`).

Mutações provadas em 13/12 (4 de 5 detectadas): sem a checagem do segredo →
test_segredo_errado_e_404; avisando todo evento → test_evento_que_nao_e_falha_nao_avisa; `<=` no
lugar de `<` no laço (conta hoje) → test_dias_uteis_nao_conta_hoje e outros; contando fim de
semana → test_dias_uteis_pula_fim_de_semana.
**Mutação inócua:** tirar o `not esperado` (env vazia) não quebra nada, e não é buraco: com a
env vazia só o segredo VAZIO bateria no `compare_digest`, e `/railway/webhook/` (segmento vazio)
não casa com a rota, que responde 404 antes. A trava fica como defesa redundante.

Não cobre: a entrega no Telegram (o `_disparar_aviso` é dublado), o webhook real da Railway
(conferido à parte com `test-webhook`) e a seção do PTAX dentro do aviso, que precisa do banco
e mora em `tests/test_repository_db.py` (test_c4_ptax_*).
"""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import alerta_deploy
import aviso_diario

SEGREDO = "s3gr3d0-de-teste"
FALHOU = {
    "type": "Deployment.failed",
    "details": {"commitHash": "b281feba22d0e89d", "commitMessage": "docs(changelog): nota\n\ncorpo"},
    "resource": {"service": {"name": "extrator"}, "environment": {"name": "production"},
                 "deployment": {"id": "b3b29c7b"}},
}


@pytest.fixture
def amb(monkeypatch):
    avisos: list[str] = []
    monkeypatch.setattr(alerta_deploy, "_disparar_aviso", avisos.append)
    monkeypatch.setenv("RAILWAY_WEBHOOK_SEGREDO", SEGREDO)
    app = FastAPI()
    app.include_router(alerta_deploy.router)
    return SimpleNamespace(tc=TestClient(app), avisos=avisos)


def test_falha_de_deploy_avisa_com_commit_e_servico(amb):
    r = amb.tc.post(f"/railway/webhook/{SEGREDO}", json=FALHOU)
    assert r.status_code == 200
    assert len(amb.avisos) == 1
    t = amb.avisos[0]
    assert "deploy FALHOU" in t and "extrator (production)" in t and "commit b281feb" in t
    assert "docs(changelog): nota" in t and "corpo" not in t      # só a 1ª linha da mensagem
    assert "NÃO está em produção" in t and "b3b29c7b" in t


def test_crash_avisa_com_texto_proprio(amb):
    amb.tc.post(f"/railway/webhook/{SEGREDO}", json={**FALHOU, "type": "Deployment.crashed"})
    assert "CAIU (crash)" in amb.avisos[0] and "NÃO está em produção" not in amb.avisos[0]


def test_evento_que_nao_e_falha_nao_avisa(amb):
    r = amb.tc.post(f"/railway/webhook/{SEGREDO}", json={**FALHOU, "type": "Deployment.deployed"})
    assert r.status_code == 200 and amb.avisos == []


def test_segredo_errado_e_404(amb):
    r = amb.tc.post("/railway/webhook/outro", json=FALHOU)
    assert r.status_code == 404 and amb.avisos == []


def test_sem_segredo_configurado_a_rota_nao_existe(amb, monkeypatch):
    monkeypatch.setenv("RAILWAY_WEBHOOK_SEGREDO", "")
    assert amb.tc.post("/railway/webhook/", json=FALHOU).status_code in (404, 405)
    assert amb.tc.post("/railway/webhook/x", json=FALHOU).status_code == 404
    assert amb.avisos == []


def test_corpo_que_nao_e_json_e_400(amb):
    r = amb.tc.post(f"/railway/webhook/{SEGREDO}", content=b"nao e json",
                    headers={"content-type": "application/json"})
    assert r.status_code == 400 and amb.avisos == []


def test_payload_torto_nao_derruba(amb):
    r = amb.tc.post(f"/railway/webhook/{SEGREDO}",
                    json={"type": "Deployment.failed", "details": None, "resource": "x"})
    assert r.status_code == 200 and "commit ?" in amb.avisos[0]


# ── dias úteis sem PTAX ───────────────────────────────────────────────────────
def test_dias_uteis_nao_conta_hoje():
    # último = sexta 11/12; hoje = segunda 14/12: o de hoje ainda não saiu → 0 faltando
    assert aviso_diario.dias_uteis_sem_ptax(date(2026, 12, 11), date(2026, 12, 14)) == 0


def test_dias_uteis_pula_fim_de_semana():
    # último = sexta 11/12; hoje = quinta 17/12 → faltam seg 14, ter 15, qua 16
    assert aviso_diario.dias_uteis_sem_ptax(date(2026, 12, 11), date(2026, 12, 17)) == 3


def test_dias_uteis_em_dia_e_zero():
    assert aviso_diario.dias_uteis_sem_ptax(date(2026, 12, 16), date(2026, 12, 17)) == 0
