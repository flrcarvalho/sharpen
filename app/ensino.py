"""Ensinar casa nova pelo usuário: F1 (docs/PROPOSTA_ENSINAR_CASA.md).

O usuário liberado grava a página de apostas da casa com o **New Bookies [Sharpenup]**, uma
extensão À PARTE do SharpenUp (`newbookies/`, montada por `tools/build_newbookies.py`): só o
gravador (`tools/recon_casa.js`), sem captura nenhuma, e por isso convive com o SharpenUp no
mesmo Chrome. Daqui saem três coisas:

  * `GET  /ensino/status`  a extensão pergunta se a conta pode ensinar.
  * `POST /ensino/guia`    a IA lê o ESBOÇO do que foi gravado (forma + amostra curta, nunca o
                           pacote inteiro) e diz, em linguagem de apostador, o próximo passo.
  * `POST /ensino/enviar`  o pacote vai para `ensino_pacote`, tabela que mais nada lê, e o Feca
                           recebe o aviso no `TELEGRAM_ALERTA_*`.

E duas do admin: baixar um pacote (`GET /admin/ensino/{id}`) e liberar a conta
(`POST /admin/usuarios/{username}/ensino`).

**F1 NÃO liga casa nenhuma.** O pacote vira casa por uma sessão nossa (`/sharpenup-casa`),
como sempre. Configuração, inject genérico e etiqueta nas linhas são da F2.

Autenticação: o LOGIN do sharpen.bet no mesmo Chrome (cookie de sessão; a extensão tem
permissão de host no www.sharpen.bet, e o Chrome manda o cookie junto). Não há pareamento: o
código de pareamento é de uma conta de casa, e parear de novo derrubaria o SharpenUp dela. O
cookie prova o DONO; a liberação é a coluna `usuarios.ensina_casa`, lida direto do banco a cada
chamada (sem cache: desligar no /admin vale na próxima chamada).

Origem (POST): as rotas estão em `main._CAPTURA_ISENTAS` desde o tempo do token, e agora valem
por cookie. O cookie é `SameSite=Lax` (POST de outro site não o leva), e `_origem_ok` fecha a
porta de novo: só a própria extensão (`chrome-extension://`) ou o próprio site.

Custo (D50): toda chamada da IA guia grava em `uso_tokens` com `caminho='ensino'`.

"Semente" NÃO é o nome disto: `semente_log`/`semente_recusa` são a semente do dicionário da
Ficha. Aqui é "ensino".
"""
from __future__ import annotations

import json
import logging
import os

from anthropic import AsyncAnthropic
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from auth import eh_admin, usuario_atual, usuario_do_request
from config import DEFAULT_MODEL
from database import get_pool
from repository import registrar_uso

logger = logging.getLogger("scanner")
router = APIRouter()

# O modelo do projeto (config.DEFAULT_MODEL), trocável sem deploy de código.
ENSINO_MODELO = os.environ.get("ENSINO_MODELO", "").strip() or DEFAULT_MODEL

# O esboço é FORMA, não dado: acima disto a extensão mandou o pacote no lugar do esboço.
TETO_ESBOCO = 80_000
# O `recon_casa.js` corta em 24 MB; o servidor aceita um pouco menos e diz por quê.
TETO_PACOTE = 20 * 1024 * 1024
RETENCAO_DIAS = 30

_cliente: AsyncAnthropic | None = None


def _ia() -> AsyncAnthropic:
    global _cliente
    if _cliente is None:
        _cliente = AsyncAnthropic()
    return _cliente


# ── Quem pode ─────────────────────────────────────────────────────────────────

SEM_LOGIN = "Entre no sharpen.bet neste Chrome para ensinar uma casa."


def _origem_ok(request: Request) -> bool:
    """POST só da extensão ou do próprio site. Sem Origin (cliente fora do navegador) passa:
    ele não tem o cookie de ninguém."""
    origem = request.headers.get("origin") or ""
    if not origem or origem.startswith("chrome-extension://"):
        return True
    proprio = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "")
    return (urlsplit(origem).hostname or "").lower() == proprio.split(":")[0].strip().lower()


async def _dono_liberado(request: Request) -> str:
    """Usuário logado, se a conta está ativa E liberada para ensinar. Senão, 401/403."""
    if request.method != "GET" and not _origem_ok(request):
        raise HTTPException(403, "Origem não autorizada.")
    dono = usuario_do_request(request)
    if not dono:
        raise HTTPException(401, SEM_LOGIN)
    pool = await get_pool()
    async with pool.acquire() as conn:
        linha = await conn.fetchrow(
            "SELECT status, ensina_casa FROM usuarios WHERE username = $1", dono)
    if not linha or linha["status"] != "ativo" or not linha["ensina_casa"]:
        raise HTTPException(403, "Sua conta não está liberada para ensinar casa nova. "
                                 "Fale com o Sharpen.")
    return dono


@router.get("/ensino/status")
async def ensino_status(request: Request):
    """`logado` separa "entre no site" de "conta não liberada": a extensão mostra um botão
    para abrir o sharpen.bet só no primeiro caso."""
    try:
        dono = await _dono_liberado(request)
    except HTTPException as e:
        return {"liberado": False, "logado": e.status_code != 401, "motivo": e.detail}
    return {"liberado": True, "logado": True, "dono": dono}


# ── A IA guia ─────────────────────────────────────────────────────────────────

SISTEMA_GUIA = """Você orienta um apostador que está gravando a página de apostas de uma casa \
para o Sharpen aprender a ler essa casa. Ele não é técnico: nunca fale de F12, JSON, API, \
endpoint, requisição ou código.

Você recebe um ESBOÇO das respostas de rede que a página carregou enquanto ele navegava: \
para cada uma, o caminho, o status e a forma do conteúdo, com alguns valores de exemplo.

Decida, só pelo que está no esboço:
1. Qual resposta (se alguma) é o histórico de apostas dele. Feed de odds, cassino, banners, \
saldo e configuração não são histórico.
2. Quais tipos de aposta já apareceram: em aberto, ganha, perdida, múltipla (mais de uma \
seleção no mesmo bilhete). Marque só o que dá para ver nos valores de exemplo. Na dúvida, \
marque falso.
3. O próximo passo, em UMA ou DUAS frases curtas, em português do Brasil. Exemplos do tom: \
"Abra a aba de apostas encerradas.", "Role a lista até o fim para carregar mais apostas.", \
"Clique em uma aposta múltipla para abrir o detalhe."

Se nada parece histórico, peça para ele abrir a página "Minhas apostas" e trocar de aba. Se \
a lista parece paginada (página, cursor, "carregar mais"), peça para carregar mais uma vez.

`pronto` é verdadeiro só quando o histórico foi achado e já há aposta em aberto, ganha e \
perdida. Múltipla é desejável, não obrigatória. Quando `pronto`, a mensagem diz que ele já \
pode clicar em "Enviar ao Sharpen"."""

_SCHEMA_GUIA = {
    "type": "object",
    "properties": {
        "mensagem": {"type": "string"},
        "rota_historico": {"type": "string"},
        "cobertura": {
            "type": "object",
            "properties": {
                "aberta": {"type": "boolean"},
                "ganha": {"type": "boolean"},
                "perdida": {"type": "boolean"},
                "multipla": {"type": "boolean"},
            },
            "required": ["aberta", "ganha", "perdida", "multipla"],
            "additionalProperties": False,
        },
        "pronto": {"type": "boolean"},
    },
    "required": ["mensagem", "rota_historico", "cobertura", "pronto"],
    "additionalProperties": False,
}


def tokens_do_uso(u) -> dict:
    """`response.usage` → o dict que o `registrar_uso` espera."""
    return {"input": getattr(u, "input_tokens", 0) or 0,
            "output": getattr(u, "output_tokens", 0) or 0,
            "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
            "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0}


class GuiaRequest(BaseModel):
    host: str = Field(max_length=200)
    esboco: list = Field(default_factory=list)


@router.post("/ensino/guia")
async def ensino_guia(body: GuiaRequest, request: Request):
    dono = await _dono_liberado(request)
    texto = json.dumps(body.esboco, ensure_ascii=False)
    if len(texto) > TETO_ESBOCO:
        raise HTTPException(413, "O esboço veio grande demais. Atualize o New Bookies.")
    if not body.esboco:
        return {"mensagem": "Ainda não gravei nada. Abra a página \"Minhas apostas\" da casa.",
                "rota_historico": "", "pronto": False,
                "cobertura": {"aberta": False, "ganha": False, "perdida": False,
                              "multipla": False}}
    try:
        resp = await _ia().messages.create(
            model=ENSINO_MODELO,
            max_tokens=8000,
            system=SISTEMA_GUIA,
            output_config={"effort": "low",
                           "format": {"type": "json_schema", "schema": _SCHEMA_GUIA}},
            messages=[{"role": "user",
                       "content": f"Casa: {body.host}\n\nEsboço:\n{texto}"}],
        )
    except Exception:
        logger.exception("ensino: a IA guia falhou (%s, %s)", dono, body.host)
        raise HTTPException(502, "Não consegui falar com a IA agora. Tente de novo em instantes.")

    # Medido sempre, mesmo quando a resposta não serve (D50).
    await registrar_uso(dono, body.host, ENSINO_MODELO, 1, len(body.esboco),
                        tokens_do_uso(resp.usage), caminho="ensino")

    if resp.stop_reason != "end_turn":
        logger.warning("ensino: guia parou por %s (%s, %s)", resp.stop_reason, dono, body.host)
        raise HTTPException(502, "A IA não conseguiu responder desta vez. Tente de novo.")
    try:
        bruto = next(b.text for b in resp.content if b.type == "text")
        return json.loads(bruto)
    except (StopIteration, ValueError):
        logger.warning("ensino: guia sem JSON (%s, %s)", dono, body.host)
        raise HTTPException(502, "A IA respondeu fora do formato. Tente de novo.")


# ── O pacote ──────────────────────────────────────────────────────────────────

class EnviarRequest(BaseModel):
    host: str = Field(max_length=200)
    versao: str = Field(default="", max_length=40)
    pacote: dict


def texto_aviso(pid: int, dono: str, host: str, n: int, suspeitas: int) -> str:
    return (f"🎓 Casa ensinada: {host}\n"
            f"Por: {dono} · {n} respostas gravadas, {suspeitas} com cara de aposta\n"
            f"Pacote #{pid}: https://www.sharpen.bet/admin/ensino/{pid}\n"
            # O pacote já está no banco: a sessão o lê por `tools/baixar_pacote_ensino.py` e vai
            # até produção (decisão do Feca, 09/12/2026). O link fica só como cópia para humano.
            f"Peça aqui: \"processa o pacote de ensino #{pid}\"")


@router.post("/ensino/enviar")
async def ensino_enviar(body: EnviarRequest, request: Request):
    dono = await _dono_liberado(request)
    capturas = body.pacote.get("capturas")
    if not isinstance(capturas, list) or not capturas:
        raise HTTPException(400, "Nada gravado ainda. Navegue pelas apostas e tente de novo.")
    texto = json.dumps(body.pacote, ensure_ascii=False)
    if len(texto.encode("utf-8")) > TETO_PACOTE:
        raise HTTPException(413, "A gravação passou de 20 MB. Recarregue a página, ligue de novo "
                                 "e grave só as abas de apostas.")
    suspeitas = sum(1 for c in capturas if isinstance(c, dict) and c.get("suspeito"))
    pool = await get_pool()
    async with pool.acquire() as conn:
        # Purga preguiçosa: sem cron, como a lixeira.
        await conn.execute("DELETE FROM ensino_pacote WHERE apagar_em < NOW()")
        pid = await conn.fetchval(
            """INSERT INTO ensino_pacote (dono, host, versao_ext, n_capturas, n_suspeitas,
                                          payload, apagar_em)
               VALUES ($1, $2, $3, $4, $5, $6::jsonb,
                       NOW() + make_interval(days => $7))
               RETURNING id""",
            dono, body.host, body.versao, len(capturas), suspeitas, texto, RETENCAO_DIAS)
    logger.info("ensino: pacote #%s de %s (%s, %d capturas)", pid, dono, body.host, len(capturas))
    _disparar_aviso(texto_aviso(pid, dono, body.host, len(capturas), suspeitas))
    return {"ok": True, "id": pid}


def _disparar_aviso(texto: str) -> None:
    """O aviso do `main` (fire-and-forget, nunca levanta). Import tarde: `main` importa este
    módulo. Função própria para o teste dublar sem trocar o `main` em `sys.modules`."""
    import main
    main.disparar_aviso(texto)


# ── Admin ─────────────────────────────────────────────────────────────────────

@router.get("/admin/ensino/{pid}")
async def admin_baixar_pacote(pid: int, usuario: str = Depends(usuario_atual)):
    if not eh_admin(usuario):
        raise HTTPException(403, "Acesso restrito ao administrador.")
    pool = await get_pool()
    async with pool.acquire() as conn:
        linha = await conn.fetchrow(
            "SELECT host, payload::text AS payload FROM ensino_pacote WHERE id = $1", pid)
    if not linha:
        raise HTTPException(404, "Pacote não encontrado (ou já apagado pela retenção).")
    nome = f"ensino-{pid}-{linha['host'].replace(':', '_')}.json"
    return Response(content=linha["payload"], media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


class EnsinoHabilitadoRequest(BaseModel):
    habilitado: bool


@router.post("/admin/usuarios/{username}/ensino")
async def admin_ensino_habilitado(username: str, body: EnsinoHabilitadoRequest,
                                  usuario: str = Depends(usuario_atual)):
    if not eh_admin(usuario):
        raise HTTPException(403, "Acesso restrito ao administrador.")
    pool = await get_pool()
    async with pool.acquire() as conn:
        linha = await conn.fetchrow(
            "UPDATE usuarios SET ensina_casa = $2, atualizado_em = NOW() "
            "WHERE username = $1 RETURNING status", username, body.habilitado)
    if not linha:
        raise HTTPException(404, "Usuário não encontrado.")
    logger.info("admin: %s %s o ensino de casa para %s", usuario,
                "liberou" if body.habilitado else "cortou", username)
    return {"ok": True, "ensina_casa": body.habilitado}
