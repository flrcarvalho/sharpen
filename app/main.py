import asyncio
import weakref
import base64
import csv
import gzip
import hashlib
import hmac
import io
import json
import logging
import math
import os
import random
import re
import time
import uuid
import zipfile
from contextlib import asynccontextmanager
from datetime import date as _date, datetime, timezone
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import urlencode, urlsplit

import httpx

import xlrd

from anthropic import (
    APIConnectionError, APIStatusError, AsyncAnthropic, RateLimitError,
)
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, field_validator

from auth import (
    COOKIE_NAME, SESSION_MAX_AGE, VER_COMO_COOKIE, atualizar_cache_usuarios,
    coproprietarios, criar_token, criar_token_curto, dono_efetivo,
    dono_leitura,
    escopo_de_leitura,
    dono_efetivo_ou_bot, eh_admin, email_de, gerar_hash_senha, operadores_de,
    planilha_ao_vivo, pode_ver_como, resultado_login, tem_senha, usuario_atual,
    usuario_atual_ou_bot, usuario_ativo, usuario_do_request, validar_token_curto,
    verificar_credenciais,
)
# O modulo inteiro, alem dos nomes acima: a rota /realtrial precisa de
# PREFIXO_TRIAL, TRIAL_DIAS e registrar_usuario_no_cache, e importa-los soltos
# so alongaria a lista sem ganhar nada.
import auth as auth_mod
import captura as _captura
import ativos as _ativos
import eventos as _eventos
import matcher
from planilha_viva import dashboard_rows_ao_vivo
from config import ALLOWED_MODELS, CASAS_DIR, DEFAULT_MODEL
from taxonomia import categorias_canonicas, esportes_canonicos
from database import (
    atualizar_email_usuario, atualizar_senha_usuario,
    buscar_usuario_social, carregar_usuarios, criar_usuario,
    criar_usuario_social, definir_bot_habilitado, definir_status_usuario,
    get_poly_wallet, init_db, listar_usuarios, salvar_poly_wallet,
    seed_usuarios, usernames_em_uso, vincular_social,
)
from polymarket import CambioIndisponivel, coletar_dashboard, coletar_sync
import cambio as _cambio
from prompts import build_system
import contrato_texto as _contrato
from repository import (
    absorver_consolidadas, conta_arquivada, horizonte_da_conta,
    registrar_extracao, fechar_extracao, listar_extracoes, painel_conta,
    alinhar_tsv, categorias_do_dono, codigos_odd_vazia, odd_vazia_ganha,
    analisar_extracao,
    arquivar_parceiro, atualizar_bilhete, auto_arquivar, contar_arquivados,
    casas_com_parceiros, contar_bilhetes, contar_incompletos, contar_pendencias,
    definir_sugerir_auto, gravar_sugestoes, pendentes_de_sugestao, sugerir_auto_ligado,
    anexar_sistema_tsv,
    corrigir_codigos_tsv,
    corrigir_stake_tsv,
    corrigir_data_tsv,
    set_casa_dominio, get_casas_dominios,
    get_custo_store, salvar_custo_store,
    get_custo_conta, salvar_custo_conta, definir_custo_conta, salvar_cobranca_tipster,
    adicionar_renovacao, remover_renovacao,
    listar_precos_fornecedor, registrar_preco_fornecedor, remover_preco_fornecedor,
    calcular_pl,
    criar_parceiro, criar_sessao_trial, dashboard_rows, data_valida,
    extracoes_do_trial,
    deletar_bilhetes, excluir_bilhetes_lote,
    manter_voltaram, excluir_de_vez, listar_excluidas_de_vez, liberar_excluidas_de_vez,
    codigos_excluidos_de_vez,
    export_bilhetes, get_ativos_tipster, get_codigos_existentes,
    get_codigos_resolvidos, vereditos_do_texto, get_tipster_por_codigo,
    remover_bilhetes_supersedidos,
    polymarket_conta_em_usd, caixa_polymarket_sync,
    codigos_em_outra_conta,
    flags_pos_edicao, flags_pos_edicao_lote, atualizar_bilhetes_lote,
    flags_pos_edicao, limpar_ativos_tipster, list_bilhetes, list_esportes,
    list_mercados, list_tipsters,
    criar_tipster, list_tipsters_cadastro, arquivar_tipster, reativar_tipster,
    atualizar_tipster_info, renomear_tipster, resumo_tipster,
    casas_visao, salvar_casa_config, casas_dedicadas, rotulos_humanos, dominio_esportes,
    get_escada_unidade, set_unidade, remover_unidade, resultado_em_unidades,
    get_escadas_todas, sugerir_tipster,
    resultado_valido, set_ativo_tipster, set_tipster_bulk,
    casa_canonica, excluir_parceiro, get_parceiro, list_parceiros, parse_tsv,
    moeda_da_conta, _num_or_none,
    editar_parceiro, reativar_parceiro, renomear_parceiro, restaurar_bilhetes, resumo_conta,
    resumo_parceiro, resumo_perfil, upsert_bilhetes,
    logo_salvar, logo_ler, logo_apagar, logo_donos,
    CAIXA_TIPOS, caixa_conta, caixa_lancar, caixa_editar_mov, caixa_excluir_mov, caixa_visao,
    cambio_visao, corretora_criar, corretora_editar, corretora_arquivar, corretora_excluir,
    corretora_lancar, corretora_editar_mov, corretora_excluir_mov,
    validar_linhas, valor_monetario_valido,
    registrar_uso, uso_resumo, registrar_sombra,
    registrar_sombra_modelo, pontuar_saida, custo_usd,
    registrar_sombra_numeros, custo_usd_chamada,
    blocos_por_codigo, blocos_conhecidos, hash_bloco, registrar_blocos_vistos,
    conferir_cobertura, codigos_do_texto, codigos_do_tsv, carimbos_do_texto, freebets_do_texto,
    casar_abertas_por_carimbo, resultado_da_aposta_encontrada, campos_corrigidos,
    ORIGEM_BOT, _ORIGEM_RESOLVER,
)
from descricao_check import checar_fidelidade
import logo_imagem   # normalização/saneamento da logo da conta (s362)
import sombra_numeros as _sombra_numeros   # odd/stake/resultado do candidato × titular (s407)

logger = logging.getLogger("scanner")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

_client = AsyncAnthropic()

# Tarefas fire-and-forget (ex.: gravar uso de tokens sem bloquear o stream). Guarda
# uma referência forte até concluir — senão o GC pode matar a task antes da hora.
_bg_tasks: set = set()
def _fire(coro):
    t = asyncio.create_task(coro)
    _bg_tasks.add(t)
    t.add_done_callback(_bg_tasks.discard)

_MAX_CHUNKS = 4         # PISO de paralelismo, não teto de tamanho: lote pequeno continua
                        # fatiado em até 4 pedaços (ver `_BILHETES_POR_CHUNK`).
# s459 (auditoria de 17/11, ESCALA A4): teto GLOBAL de chamadas simultâneas à IA. O semáforo
# de 8 abaixo é criado por requisição; 4 usuários extraindo ao mesmo tempo faziam 32 chamadas
# simultâneas (medido), e no pico todo mundo tomava 429/overload junto. Um por event loop
# (os testes rodam vários loops; o semáforo prende ao primeiro que o usa).
_MAX_IA_GLOBAL = int(os.environ.get("IA_SIMULTANEAS_MAX", "16") or 16)
_IA_GLOBAL: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()


def _ia_global() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    s = _IA_GLOBAL.get(loop)
    if s is None:
        s = _IA_GLOBAL[loop] = asyncio.Semaphore(_MAX_IA_GLOBAL)
    return s


_MAX_CONCURRENT = 8      # requests simultâneos à API (semáforo). Subiu de 4 p/ 8 para PDF
                        # grande: mais chunks pequenos em paralelo → o chunk mais lento
                        # termina antes e a extração não estoura o timeout de borda.
_IMGS_POR_CHUNK = 3     # páginas de PDF / imagens por chunk. Chunk enxuto = resposta rápida;
                        # 50 páginas viram ~17 chunks pequenos (concorrência limitada pelo
                        # semáforo) em vez de 4 chunks gordos de ~13 páginas que travavam.
# Teto de BILHETES por chunk quando o split é por marcador de bilhete — o gêmeo do
# `_IMGS_POR_CHUNK` para o caminho de texto, que não tinha teto nenhum.
#
# Com `_MAX_CHUNKS` sozinho o número de chunks era fixo em 4, então lote grande não virava
# mais chunks: virava chunks mais GORDOS. Medido na s301 com os 91 bilhetes reais da 1xBet
# (`extensor/harness/fixtures/1xbet.bethistory.json`), mesmo modelo e mesmo prompt:
#
#   bilhetes/chunk │ tempo  │ saída  │ tokens por bilhete │ blocos ```tsv
#          6       │  26,5s │  1.214 │        202         │ 1
#         12       │ 105,3s │  6.900 │        575         │ 1
#         23 (era) │ 272,0s │ 17.500 │        761         │ 2  ← e 10 linhas sem stake
#
# O custo por bilhete EXPLODE com o tamanho do chunk: acima de ~12 o modelo para de extrair
# e começa a deliberar em voz alta (no chunk de 23, só 14,6% da saída era o bloco TSV; o
# resto era rascunho, e ele ainda se corrigia num SEGUNDO bloco ```tsv que o parser descarta).
# Chunk enxuto é mais rápido E mais barato — 91 bilhetes saem de ~270s para ~60s e de 70k
# para ~18k tokens de saída.
#
# ⚠️ O teto NUNCA reduz o número de chunks — é `min()` contra o tamanho que o `_MAX_CHUNKS`
# já daria. Isso é deliberado e é o que respeita o aviso logo abaixo: um "piso de bilhetes"
# que agrupasse lote pequeno num chunk só o mandaria para o `_stream_sequential`, e a
# Superbet-texto sairia na ordem trocada sem erro nenhum.
_BILHETES_POR_CHUNK = 6
# Teto da espera do escalonamento de cache (s295, ver `_stream_parallel`). É rede de
# segurança, não cronômetro: o caso normal libera em ~2–5s, no 1º token do chunk 0. O
# número existe só para que um chunk 0 travado não segure a extração inteira — expirar
# custa dinheiro (os chunks voltam a escrever o cache juntos), nunca dado.
_STAGGER_TIMEOUT = 25

# ⚠️ NÃO agrupe blocos por um piso de bilhetes (a "correção B" do estudo de custo) sem
# antes unificar a regra de INVERSÃO DE LINHAS. Medido na s295: `_stream_parallel` inverte
# quando `casa ∈ {BET365, BETANO, BETFAIR}` **ou** é Superbet-TEXTO; o `_stream_sequential`
# recebe `seq_reverse`, que **não** inclui a Superbet. Hoje isso não aparece porque lote com
# 2+ bilhetes sempre cai no paralelo — um piso mandaria lote pequeno para o sequencial e a
# Superbet-texto sairia na ordem trocada, **sem erro nenhum**. Regra duplicada é regra que
# diverge. Ver `docs/PLANO_TRADUTOR_DETERMINISTICO.md`.

# Limites de upload (validados no servidor — o teto do front é contornável).
_MAX_IMGS = 15
_MAX_IMG_BYTES = 12 * 1024 * 1024     # 12 MB por imagem
_MAX_TOTAL_BYTES = 60 * 1024 * 1024   # 60 MB somando todas as imagens
_MAX_XLS_BYTES = 20 * 1024 * 1024     # 20 MB para o XLS
_ALLOWED_IMG_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}
# PDF (ex.: extrato "Apostas Resolvidas" da Bet365 salvo como PDF): convertido no
# servidor para 1 PNG por página, injetado no MESMO caminho de imagem da extração
# (chunking, ordem newest-first e detecção de sobreposição reaproveitados). Cada
# página conta como 1 imagem no teto _MAX_IMGS.
_MAX_PDF_BYTES = 25 * 1024 * 1024     # 25 MB por PDF
_MAX_PDF_PAGES = 50                   # páginas por PDF (extrato de semana/mês tem muitas).
                                     # Também é o teto COMBINADO de blocos de imagem
                                     # (imagens coladas + páginas de PDF) num envio. Colagem
                                     # avulsa de imagens segue limitada a _MAX_IMGS (15).
_PDF_RENDER_ZOOM = 2.0                # zoom-alvo (~150 dpi) para página tamanho carta/A4
_PDF_MAX_LONG_PX = 2400              # teto do lado maior do PNG: página gigante (pôster,
                                     # export largo) NÃO é renderizada a 2.0x — o zoom cai
                                     # para caber aqui. Evita bitmap gigante que trava/estoura
                                     # memória e derrubava o request com 500.

# Retry com backoff exponencial para picos da API Anthropic (overloaded 529 / rate-limit 429).
_RETRY_MAX = 4          # tentativas extras além da primeira
_RETRY_BASE = 1.0       # segundos: espera = base * 2**(tentativa-1) → 1s, 2s, 4s, 8s


def _is_retryable(exc: Exception) -> bool:
    """True para erros transitórios que valem nova tentativa (sobrecarga/limite/conexão)."""
    if isinstance(exc, (APIConnectionError, RateLimitError)):
        return True
    if isinstance(exc, APIStatusError):
        if getattr(exc, "status_code", None) in (429, 500, 502, 503, 529):
            return True
        body = getattr(exc, "body", None)
        if isinstance(body, dict):
            tipo = (body.get("error") or {}).get("type")
            if tipo in ("overloaded_error", "rate_limit_error", "api_error"):
                return True
    return False
_TSV_HEADER = "Data\tEsporte\tTipster\tCasa\tParceiro\tAposta\tDescrição\tStake\tOdd\tResultado\tCódigo"

_CASA_DISPLAY: dict[str, str] = {
    "BET365":         "Bet365",
    # ⚠ A CHAVE é `BETAO` (sem til) e o DISPLAY é `Betão` (com til) — o `_display_to_key`
    # acha a chave pelo display, então o round-trip fecha. Mas o `content.js` compara o
    # DISPLAY em minúsculas para escolher o robô, e por isso o ramo dele aceita `"betão"` E
    # `"betao"`: aceitar só um lado é o defeito silencioso da Jogo de Ouro (s256).
    #
    # Grafia MEDIDA antes de registrar (s335), nas tabelas onde `casa` é texto: 44 bilhetes,
    # 5 contas, 3 `casas_meta`, 1 `casa_config` e 17 correções, TODOS em `Betão`, sem
    # nenhuma variante. Round-trip conferido nas 94 grafias distintas de `parceiros`: 0
    # quebradas antes e 0 depois. Ver o aviso de mudança RETROATIVA em
    # docs/SHARPENUP_ARQUITETURA.md §5 — é o defeito que matou a Jonbet na s249.
    "BETAO":          "Betão",
    "BETANO":         "Betano",
    # ⚠ A MARCA escreve "BetBoom", mas a canônica aqui é "Betboom" — medido antes de
    # registrar (s250): a base já tem 172 bilhetes, 3 contas e 3 perfis de tipster nessa
    # grafia. Registrar uma casa neste mapa é mudança RETROATIVA (reinterpreta toda conta
    # que já existe na grafia gêmea); foi assim que a Jonbet quebrou na s249. Aqui o
    # round-trip `_casa_display(_display_to_key("Betboom"))` fecha em identidade.
    "BETBOOM":        "Betboom",
    # 3ª casa BetBy (s336). Grafia MEDIDA antes do registro, e Única em toda a base:
    # `Blaze` em bilhetes (86), parceiros (3), casas_meta (4), correcoes (92), uso_tokens
    # (10) e tipsters.casas. Round-trip `_casa_display(_display_to_key("Blaze"))` fecha em
    # identidade — nenhuma conta muda de casa por causa deste registro.
    "BLAZE":          "Blaze",
    # 4ª casa BetBy (s391). Grafia da MARCA (o site escreve `Betpanda` no logo e no título),
    # porque a base não tinha nenhuma: medido em 03/10/2026, zero conta e zero bilhete com
    # `panda` fora a KingPanda. `casa_canonica` ignora espaço e caixa, então quem digitar
    # "Bet Panda" cai aqui, sem gêmea. SIGILO: fora de aviso aos testers, changelog e home.
    "BETPANDA":       "Betpanda",
    # 5ª e 6ª casas BetBy (s393). Grafia da BASE, não da marca (o site escreve `BetFury`):
    # medido em 04/10/2026, já havia 1 conta `Betfury` e 1 `Duel` em `parceiros`, zero
    # bilhete. Com a da marca, a 1ª captura abriria conta paralela.
    "BETFURY":        "Betfury",
    "DUEL":           "Duel",
    # 7ª casa BetBy (s395). Grafia da BASE: medido em 05/10/2026, 1 conta `Betcoin` em
    # `parceiros` e em `casas_meta`, zero bilhete.
    "BETCOIN":        "Betcoin",
    # 8ª casa BetBy (s470). Sem grafia na base (medido em 27/11/2026: nenhuma casa `roo*` em
    # 153), então vale a da MARCA, que o site escreve `Roobet` no título.
    "ROOBET":         "Roobet",
    # Plataforma PRÓPRIA (s391). Grafia = a da CONTA que já existia (`DEX Sport`, criada pelo
    # Feca em 03/10/2026), por decisão dele: a base manda, não a marca. A 1ª versão registrou
    # `Dexsport` e a conta `DEX Sport` caiu em modo print, porque o round-trip compara a caixa
    # mas NÃO ignora espaço. SIGILO: fora de aviso aos testers, changelog e home.
    "DEXSPORT":       "DEX Sport",
    # Plataforma PRÓPRIA, 1ª casa GraphQL (s401). A base não tinha a casa em grafia
    # nenhuma (medido em 08/10/2026, 7 tabelas), então vale a da marca.
    "SHUFFLE":        "Shuffle",
    # Plataforma PRÓPRIA `top-parser` (s413). A base não tinha a casa em grafia nenhuma
    # (medido em 12/10/2026, `audit_grafias`), então vale a da marca, em caixa baixa.
    "1WIN":           "1win",
    # Plataforma PRÓPRIA `softlabs` (s425). A grafia é a da BASE: `Vave` em `parceiros`,
    # `bilhetes`, `casas_meta` e `correcoes` (1 conta do Gabriel, 6 bilhetes de print, medido
    # em 21/10/2026). ⚠ Vizinha de VAVADA, que é outra casa.
    "VAVE":           "Vave",
    # ESPELHO da Vave (s428), mesma plataforma `softlabs`. A grafia é a da BASE: `20bet` em
    # `parceiros` (1 conta do Gabriel), `bilhetes` (57 de print), `casas_meta`, `correcoes` e
    # `uso_tokens`, medido em 25/10/2026. A marca escreve `20Bet`; a base manda.
    "20BET":          "20bet",
    # ESPELHO da Vave (s487), veio pelo ENSINO (pacotes #14 e #15, Jonathan). A base não tinha a casa
    # em tabela nenhuma (30/12/2026); vale a grafia da marca (`<title>` do site).
    "IVIBET":         "Ivibet",
    # Plataforma PRÓPRIA GraphQL (s428). A grafia é a da BASE: `Sportsbet.io` em `parceiros`
    # (2 contas, Gabriel e Jaao26), `bilhetes` (6 de print), `casas_meta`, `correcoes` e
    # `uso_tokens`, medido em 25/10/2026. 1ª casa com PONTO no nome: a chave não tem o ponto
    # (as chaves são alfanuméricas), e o front e o content.js tiram ponto e espaço ao comparar.
    "SPORTSBETIO":    "Sportsbet.io",
    # A Stake INTERNACIONAL (s428), plataforma própria GraphQL. ⚠ Não é a `STAKE` (stake.bet.br):
    # outro motor, outro id, conta em cripto. A grafia é a da BASE: `Stake.com` em `parceiros`
    # (1 conta do Jaao26), `bilhetes` (288 de import), `casas_meta`, `correcoes` e `uso_tokens`,
    # medido em 25/10/2026. Ponto no nome: a chave não o tem, como a Sportsbet.io.
    "STAKECOM":       "Stake.com",
    # Plataforma PRÓPRIA (s426, feeds Oddin/DATA.BET). A base não tinha a casa em grafia
    # nenhuma (medido em 22/10/2026, `audit_grafias`, 136 casas), então vale a da marca.
    "THUNDERPICK":    "Thunderpick",
    # Plataforma PRÓPRIA (s441, API `/betting/v3/eurasian/`). A base não tinha a casa em grafia
    # nenhuma (medido em 08/11/2026 em parceiros, bilhetes, casas_meta e correcoes), então vale
    # a da marca, em minúsculas como no logo.
    "3ET":            "3et",
    # Plataforma PRÓPRIA (s442, API `/sports-betting/v4/`). A base JÁ tinha a casa, por print e
    # manual, como `Cloudbet` (medido em 10/11/2026: 283 bilhetes, 2 contas, 2 casas_meta, 874
    # correcoes, uma grafia só), então vale a da base.
    "CLOUDBET":       "Cloudbet",
    # Plataforma PRÓPRIA (s451, `wncopa.com`, API `/api/bet/my-bets`). A base JÁ tinha a casa,
    # por print e pelo bot, como `CopaWin` (medido em 12/11/2026: 303 bilhetes, 1 conta, 1
    # casas_meta, 199 correcoes, 13 uso_tokens, uma grafia só), então vale a da base.
    "COPAWIN":        "CopaWin",
    # Plataforma PRÓPRIA (s455, `girocerto.fun`, API `/api/esportes/bets`). A base JÁ tinha a
    # casa, por print, como `GiroCerto` (medido em 15/11/2026: 107 bilhetes, 1 conta, 1
    # casas_meta, 241 correcoes, 11 uso_tokens, uma grafia só), então vale a da base.
    "GIROCERTO":      "GiroCerto",
    # Espelho da GiroCerto (s492). Grafia da base (02/01/2027: 10 bilhetes por print, 2 contas).
    "BETAKO":         "Betako",
    # Plataforma PRÓPRIA (s473, `oddsturbo.com`, API `…/apostas?aba=`). A base JÁ tinha a casa,
    # por print, como `Oddsturbo`, t minúsculo (medido em 02/12/2026: 14 bilhetes, 1 conta, 1
    # casas_meta, 28 correcoes, 6 uso_tokens, uma grafia só), então vale a da base, não a da
    # marca (`OddsTurbo` deixaria a conta do Gabriel sem enxergar a captura, s249).
    "ODDSTURBO":      "Oddsturbo",
    # Espelhos da Oddsturbo (s481, Solutiplay), vindos do ENSINO (pacotes #10 e #11, Gabriel).
    # Grafia da BASE, não do domínio: `Craque VIP` (craque.vip) e `Acerta Gol` (acertagol.vip),
    # 1 conta, 1 casas_meta e 7 bilhetes por print cada, uma grafia só (medido em 16/12/2026).
    "CRAQUEVIP":      "Craque VIP",
    "ACERTAGOL":      "Acerta Gol",
    # 3º espelho da Oddsturbo (s484), ensino #12 (Feca). A base não tinha a casa em tabela nenhuma
    # (26/12/2026); vale a grafia da marca (`og:site_name` do site).
    "JOGANO":         "Jogano",
    # Plataforma própria (s473), a 2ª que veio pelo ENSINO (pacote #2, Gabriel). Grafia da BASE:
    # `Chute da Sorte` em `parceiros` e `casas_meta` (1 linha cada, 04/12/2026); nenhum bilhete.
    "CHUTEDASORTE":   "Chute da Sorte",
    # Espelho da Chute da Sorte (s474, ensino #3, Gabriel). Grafia da BASE: `Superscore` em
    # `parceiros`, `casas_meta`, `correcoes` e nos 2 bilhetes por print (09/12/2026), uma só.
    "SUPERSCORE":     "Superscore",
    # Plataforma OddsIQ (s474, ensino #4, Gabriel). Grafia da BASE: `Superbeteiros` (1 conta e
    # 1 bilhete por print, audit_grafias de 09/12/2026); a marca escreve `Super Beteiros`.
    "SUPERBETEIROS":  "Superbeteiros",
    # Plataforma própria (s475, ensino #6, Gabriel). Grafia da BASE: `Deu Sorte`, com espaço (a
    # conta do Gabriel em `parceiros` e `casas_meta`, criada em 10/12/2026 depois do pacote; nenhum
    # bilhete). A marca escreve `DeuSorte.Bet`.
    "DEUSORTE":       "Deu Sorte",
    # Plataforma PRÓPRIA (s462, `epicbet.com`, API tRPC `ticket.listWithMatchInfo`). A base JÁ
    # tinha a casa, por print, como `Epicbet` (medido em 21/11/2026: 10 bilhetes, 1 conta, 10
    # correcoes, 4 uso_tokens, uma grafia só em bilhetes/parceiros), então vale a da base.
    "EPICBET":        "Epicbet",
    # Plataforma PRÓPRIA (s467, `vemcomsorte.com`, API `/api/bettor/bet:history`). A base não
    # tinha a casa em grafia nenhuma (medido em 26/11/2026 em parceiros, bilhetes, casas_meta,
    # correcoes e uso_tokens, procurando "sorte" sem caixa e sem espaço), então vale a da marca.
    "VEMCOMSORTE":    "Vem com Sorte",
    "BETESPORTE":     "BETesporte",
    "BETFAIR":        "Betfair",
    "BETFAST":        "Betfast",
    "FAZ1BET":        "Faz1bet",
    # Grafia MEDIDA na base antes de registrar (s392): `MyStake` em `parceiros` (2 contas) e
    # `casas_meta`, nenhuma variante. NÃO confundir com `STAKE` (outra casa, 643 bilhetes).
    "MYSTAKE":        "MyStake",
    # Grafia MEDIDA na base antes de registrar (s424): `Jack` em `parceiros` e `casas_meta`
    # (1 conta do Gabriel, nenhum bilhete), nenhuma variante.
    "JACK":           "Jack",
    # Grafia MEDIDA na base antes de registrar (s436): nenhuma variante de GoldenBet em
    # base nenhuma (`audit_grafias`), então a grafia é a da casa nova, verbatim.
    "GOLDENBET":      "GoldenBet",
    # Grafia decidida pelo Feca (s437): `Locasbet`. Conferida na base antes de registrar
    # (CASA_LOCASBET §1).
    "LOCASBET":       "Locasbet",
    # Grafia MEDIDA na base antes de registrar (s476): nenhuma variante de DonBet em bilhetes,
    # parceiros, casas_meta e casa_config. ⚠ Não confundir com `Donald Bet` (donald.bet.br).
    "DONBET":         "DonBet",
    "BETNACIONAL":    "Betnacional",
    # ⚠ NÃO confundir com `PixBet`, que é OUTRA casa e tem 56 bilhetes na base (medido s258).
    # `PIXBET` não está neste mapa, então o round-trip dela segue verbatim e nada é
    # reinterpretado. A grafia canônica aqui foi MEDIDA antes de registrar: já existiam
    # 1 conta em `parceiros` e 1 linha em `casas_meta` exatamente como `Betpix365`
    # (0 bilhetes — a conta nasceu sem captura). Ver o aviso de mudança RETROATIVA em
    # docs/SHARPENUP_ARQUITETURA.md §5.
    "BETPIX365":      "Betpix365",
    "BOLSADEAPOSTA":  "Bolsa de Aposta",
    # Betbra (s343) — a MESMA plataforma da Bolsa de Aposta com outra marca (Exchange
    # LayBack em `mexchange.betbra.bet.br` + Sportsbook msjxk em `/fbook`). A grafia foi
    # MEDIDA antes de registrar, como manda o aviso de mudança RETROATIVA em
    # docs/SHARPENUP_ARQUITETURA.md §5: `Betbra` é a ÚNICA grafia na base, em todas as
    # tabelas onde `casa` é texto — 5 contas em `parceiros`, 158 bilhetes, 1 em
    # `casas_meta`, 23 em `correcoes`, 1 em `uso_tokens`, 0 em `tipsters.casas`. Não há
    # `BetBra` em lugar nenhum do banco, apesar de `scripts/import_dashboard_xlsx.py` mapear
    # para essa grafia gêmea — o import nunca rodou com ela aqui.
    "BETBRA":         "Betbra",
    # ⚠ A MARCA escreve "EsportivaBet" (logo) / "Esportiva Bet" (título), mas a canônica
    # aqui é "Esportiva" — MEDIDO antes de registrar (s254): a base já tinha 351 bilhetes,
    # 2 contas e 4 perfis de tipster nessa grafia, e nenhuma linha em "Esportiva Bet".
    # (Há resquício de `Esportivabet` em casas_meta/correcoes/uso_tokens, do bug antigo de
    # title-case descrito acima; ele NÃO entra no mapa, então o round-trip das duas grafias
    # fecha em identidade e nenhuma conta existente é reinterpretada.)
    "ESPORTIVA":      "Esportiva",
    # ⚠ A MARCA escreve "EstrelaBet" (logo e título), mas a canônica aqui é "Estrela Bet" —
    # MEDIDO antes de registrar (s303), nas 7 tabelas onde `casa` é texto: 41 bilhetes
    # (26 do dono `passapano`, 15 do `Feca`), 3 contas em `parceiros`, 1 `casas_meta` e
    # 1 `casa_config`, TODOS em `Estrela Bet` e nenhuma variante (`ilike '%estrela%'` deu
    # uma única grafia). Round-trip conferido nas 69 grafias distintas de `parceiros`: 0
    # quebradas. Ver o aviso de mudança RETROATIVA em docs/SHARPENUP_ARQUITETURA.md §5 —
    # é o defeito que matou a Jonbet na s249. A casa já era usada por PRINT, então isto é
    # upgrade de print para API, não cadastro.
    "ESTRELABET":     "Estrela Bet",
    # 6ª casa Altenar (s395). Grafia da BASE: medido em 05/10/2026, 1 conta `Betrebels` em
    # `parceiros` e em `casas_meta`, zero bilhete (a marca escreve `BetRebels`).
    "BETREBELS":      "Betrebels",
    # 7ª casa Altenar (s402). Base sem grafia nenhuma (medido em 08/10/2026: zero em `parceiros`,
    # `bilhetes` e `casas_meta`), então vale a da marca.
    "BETMARTINI":     "BetMartini",
    # 8ª casa Altenar (s403). Nenhuma menção a `vavada` no repo; a base NÃO foi medida
    # (sem acesso ao banco nesta sessão). Grafia da marca em title case.
    "VAVADA":         "Vavada",
    # 9ª casa Altenar (s404). Nenhuma menção a `kikobet` no repo; a base NÃO foi medida.
    # Grafia da marca em title case.
    "KIKOBET":        "Kikobet",
    # 10ª casa Altenar (s428), espelho da BetMartini. Grafia da BASE: `Tornadobet` em
    # `parceiros` (1 conta do Gabriel), `bilhetes` (25 de print), `casas_meta`, `correcoes` e
    # `uso_tokens`, medido em 25/10/2026.
    "TORNADOBET":     "Tornadobet",
    # 11ª casa Altenar (s434), espelho da Vavada. Nenhuma linha em `parceiros`, `bilhetes`,
    # `casas_meta`, `correcoes` ou `uso_tokens` (medido em 30/10/2026): grafia da marca.
    "SPORTAZA":       "Sportaza",
    # 12ª casa Altenar (s472), `integration=24games1`. Grafia da BASE: `99play` em `parceiros`
    # (1 conta do Jaao26, BRL), `bilhetes` (22: 10 de print do Jaao26 e 12 do bot sohprops),
    # `casas_meta`, `correcoes` e `uso_tokens`, medido em 02/12/2026. Minúscula, como a marca.
    "99PLAY":         "99play",
    # 13ª casa Altenar (s473), a 1ª que veio pelo ENSINO (pacote #1, Gabriel). Grafia da BASE:
    # `Velvetspin` em `parceiros` e `casas_meta` (1 linha cada, 04/12/2026); nenhum bilhete.
    "VELVETSPIN":     "Velvetspin",
    # 14ª casa Altenar (s474), a 2ª que veio pelo ENSINO (pacote #5, Feca). Grafia nova: nenhuma
    # linha com `bluff` em `bilhetes` nem em `parceiros` (medido em 09/12/2026).
    "BETBLUFF":       "Betbluff",
    # 15ª casa Altenar (s480), veio pelo ENSINO (pacote #9, Gabriel). Grafia da BASE: `Betaro Bet`
    # em `parceiros` e `casas_meta` (1 linha cada, 16/12/2026); nenhum bilhete. O host é betarobet.com.
    "BETAROBET":      "Betaro Bet",
    # 16ª casa Altenar (s486), veio pelo ENSINO (pacote #13, Feca). A base não tinha a casa em
    # tabela nenhuma (28/12/2026); vale a grafia da marca (`og:site_name` do site).
    "WEISS":          "Weiss",
    "JOGODEOURO":     "Jogo de Ouro",
    "JONBET":         "Jonbet",
    "KINGPANDA":      "KingPanda",
    "KTO":            "KTO",
    "LOTTU":          "Lottu",
    "PINNACLE":       "Pinnacle",
    # A antiga "Rei do Pitaco" (`pitaco.bet.br`). **`Pitaco` é o nome padrão desde a s270** —
    # a grafia velha foi unificada no banco na mesma sessão (`scripts/unificar_casas.py
    # --somente "Rei do Pitaco"`): 54 bilhetes de 2 donos movidos, 54 assinaturas
    # recalculadas, resíduo ZERO nas 7 tabelas onde `casa` é texto. Não recriar a chave
    # `REIDOPITACO`: ela deixaria de casar com qualquer linha do banco.
    "PITACO":         "Pitaco",
    # A base já usava esta grafia MUITO antes do registro: 849 bilhetes de 4 donos, 9 contas,
    # 2 `casas_meta`, 109 `correcoes` e 4 `tipsters.casas` — todos em `Novibet`, sem nenhuma
    # variante (medido na s271, `ilike '%novi%'` nas 7 tabelas). Round-trip conferido antes de
    # registrar: 59 grafias distintas em `parceiros`, 0 quebradas. Ver o aviso de mudança
    # RETROATIVA em docs/SHARPENUP_ARQUITETURA.md §5 — é o defeito que matou a Jonbet na s249.
    "NOVIBET":        "Novibet",
    # A base JÁ usava esta grafia antes do registro: 267 bilhetes e 1 conta (dono `arrudex`,
    # conta `Eu`, `origem='import'`), todos com `codigo_bilhete` vazio. Grafia ÚNICA — a
    # varredura das 7 tabelas onde `casa` é texto não achou `1XBET`, `1x Bet` nem variante
    # nenhuma (s298). Round-trip conferido antes de registrar. Ver o aviso de mudança
    # RETROATIVA em docs/SHARPENUP_ARQUITETURA.md §5 — é o defeito que matou a Jonbet na s249.
    "1XBET":          "1xBet",
    # Espelhos da 1xBet (s391): MESMO endpoint e JSON, caminho `/bethistory-api/Web/`.
    # Grafias = as da BASE. `Megapari` já existia (2 contas) e a 1ª versão registrou
    # `MegaPari`: o round-trip abaixo gravou a captura numa casa que a conta não via (s249).
    # SIGILO: fora de
    # aviso aos testers, changelog e home (nota genérica).
    "SAPPHIREBET":    "SapphireBet",
    "PARIPESA":       "PariPesa",
    "MEGAPARI":       "Megapari",
    # 1xBit (s399): 4ª espelho, mesmo caminho `/bethistory-api/Web/`, conta em USDT. A base
    # não tinha a casa em grafia nenhuma (medido em 06/10/2026), então vale a da marca.
    "1XBIT":          "1xBit",
    # MelBet (s420): 5ª espelho. A grafia é a da BASE (`MelBet`, 1 conta de tester por print,
    # medido em 18/10/2026), não a da marca no site (`Melbet`).
    "MELBET":         "MelBet",
    "POLYMARKET":     "Polymarket",
    "KALSHI":         "Kalshi",          # s435: casa por API, irmã da Polymarket (aval do Feca, 30/10)
    # 2ª e 3ª casas do motor Rogue (s335), espelho do Betão acima.
    #
    # ⚠ A R7 tinha GÊMEA no banco: `R7` (40 bilhetes de 2 donos, 3 contas, 17 correções)
    # contra `r7.bet` (1 bilhete, 2 contas) — um domínio cadastrado à mão como se fosse nome
    # de casa. A base decidiu, não a marca. A gêmea foi unificada ANTES desta linha entrar
    # (`scripts/unificar_casas.py --somente r7.bet --aplicar`): na ordem inversa, o bilhete
    # do outro dono ficaria numa casa que a conta dele não enxerga — grade vazia, sem erro
    # nenhum, o defeito da s249.
    "R7":             "R7",
    # Grafia única, medida: 7 bilhetes (2 donos), 2 contas, 1 `casas_meta`, 2 correções,
    # todos em `7Games`. O nome começa com dígito — a chave equivalente no mapa de
    # autodiagnóstico do content.js precisa de aspas (`"7games":`), como a "1xbet".
    "7GAMES":         "7Games",
    # A base já usava esta grafia antes do registro (1 conta e 8 bilhetes do LavaPessoal,
    # medidos na s257) — então o round-trip `_casa_display(_display_to_key("Stake"))` continua
    # identidade e nenhuma conta existente deixa de casar com os bilhetes. Ver o aviso de
    # mudança RETROATIVA em docs/SHARPENUP_ARQUITETURA.md §5.
    "STAKE":          "Stake",
    # A base já usava esta grafia muito antes do registro, e a MEDIÇÃO decidiu (s289):
    # `SportingBet` tinha 119 bilhetes / 5 contas / 4 donos (Feca, Tonelada, Jonathan,
    # LavaPessoal) contra 4 bilhetes / 1 conta em `Sportingbet` (Diogo). A gêmea foi
    # unificada ANTES desta linha entrar — `scripts/unificar_casas.py --somente Sportingbet
    # --aplicar`, 4 bilhetes movidos e 4 assinaturas recalculadas, zero colisão. Na ordem
    # inversa, os 4 bilhetes do Diogo ficariam numa casa que a conta dele não enxerga:
    # grade vazia, sem erro nenhum — o defeito que matou a Jonbet na s249 (ver o aviso de
    # mudança RETROATIVA em docs/SHARPENUP_ARQUITETURA.md §5).
    "SPORTINGBET":    "SportingBet",
    # Betboo (s372) — 2ª casa do motor bwin/Entain, espelho da SportingBet. Aqui a medição
    # foi mais simples que a da gêmea: `Betboo` é grafia ÚNICA no banco (154 bilhetes /
    # 5 contas / 4 donos), sem gêmea para unificar antes, então o round-trip
    # `_casa_display(_display_to_key("Betboo"))` já era identidade e nenhuma conta deixa de
    # casar com os bilhetes dela. ⚠ NÃO confundir com `BETBOOM` (motor BetBy, 523 bilhetes),
    # que é outra casa: os dois nomes diferem por uma letra e o `betboo` é substring do
    # `betboom` — a amarração casa↔site aqui é por host exato ou subdomínio, nunca por
    # substring, e é isso que impede a confusão em runtime.
    "BETBOO":         "Betboo",
    "SUPERBET":       "Superbet",
    "TIVO":           "Tivo",
    "VAIDEBET":       "VaideBet",
    "VITORIABET":     "Vitória Bet",
}


def _casa_display(key: str) -> str:
    # Casa MAPEADA → nome oficial. Casa fora do mapa (modo cego / worldwide): a
    # "chave" JÁ É o próprio display verbatim (ver _display_to_key), então devolve
    # como está — NUNCA .title(). Title-casear destruía nomes de casa cega:
    # "Rei do Pitaco" virava "Rei Do Pitaco"; combinado com o replace de espaço do
    # _display_to_key, "Esportiva Bet" virava "Esportivabet" e criava conta paralela.
    return _CASA_DISPLAY.get(key.upper(), key)


def _display_to_key(name: str) -> str:
    """Converte display name ou chave para a chave canônica (ex: 'Bolsa de Aposta' → 'BOLSADEAPOSTA').

    Para casa FORA do mapa (modo cego), a chave é o próprio nome preservado verbatim
    (apenas trim) — assim o round-trip _casa_display(_display_to_key(x)) == x e o nome
    de casas de 2+ palavras não é mais mutilado (espaço/caixa preservados)."""
    upper = name.upper()
    if upper in _CASA_DISPLAY:
        return upper
    for key, display in _CASA_DISPLAY.items():
        if display.upper() == upper:
            return key
    return name.strip()


def _norm_casa(nome: str) -> str:
    return "".join(str(nome or "").split()).lower()


def _casa_registrada(nome: str) -> str | None:
    """A grafia OFICIAL quando a casa está no registro, comparando sem caixa e sem espaço
    ("megapari", "Mega Pari", "MEGAPARI" → "Megapari"). Casa fora do registro: None.

    NASCEU DE (s391, Megapari): havia DUAS autoridades para o nome da casa. Criar/editar
    conta usava a grafia da BASE (`casa_canonica`); o `/salvar` usava a do REGISTRO
    (`_casa_display`). Quando divergiam, a conta ficava numa grafia e os bilhetes noutra,
    sem erro (a grade filtra `casa = $1` exato). Agora todos os caminhos passam por aqui, e
    `tools/audit_grafias.py` acusa base e registro fora de linha."""
    n = _norm_casa(nome)
    if not n:
        return None
    for key, display in _CASA_DISPLAY.items():
        if n == _norm_casa(key) or n == _norm_casa(display):
            return display
    return None


async def casa_oficial(nome: str) -> str:
    """O nome com que a casa é GRAVADA, em qualquer caminho (criar conta, editar conta,
    `/salvar` sem conta): registro primeiro; fora dele, a grafia que já existe na base
    (`casa_canonica`); casa nova entra verbatim."""
    nome = (nome or "").strip()
    if not nome:
        return nome
    return _casa_registrada(nome) or await casa_canonica(nome)


# ── Cache warmer ──────────────────────────────────────────────────────────────

# Intervalo do aquecedor. O TTL do cache é de 1h (`prompts._CACHE_TTL`) e a leitura o
# renova sem custo, então 55 min deixa 5 min de folga — o prazo é contado do INÍCIO da
# requisição que lê/escreve, não do fim da resposta.
#
# Era 240s (TTL de 5 min). Medido na s295: 360 pings/dia × 53.555 tokens × US$0,30/MTok =
# **US$ 173/mês** que NÃO apareciam em `uso_tokens` (o `registrar_uso` só grava o caminho
# da extração). Ele gastava US$ 173 para evitar US$ 68 de escrita — prejuízo de US$ 105/mês.
# A 55 min o mesmo aquecimento custa ~US$ 13/mês.
#
# A prova de que ele roda e de que aquece UMA casa só: das casas com ≥8 chamadas em 60 dias,
# a Superbet é a única com `cache_write = 0` em 100% delas (130 de 130). Bet365 paga escrita
# em 41%. O valor real do aquecedor está no bloco dos 6 masters, que é comum a TODA casa —
# o bloco `CASA_SUPERBET` vir junto é efeito colateral, não o objetivo.
_WARMER_INTERVALO = 55 * 60


# ── Sombra de MODELO: o candidato barato lendo o MESMO lote ───────────────────
#
# Decisão do Feca (s383): *"tudo que o Sonnet fizer, o Haiku tem que receber EXATAMENTE
# a mesma instrução no background, com custo separado e documentado"*.
#
# Ela existe porque a bancada offline (`scripts/bancada_modelos.py`) é um RETRATO: 300
# blocos, escolhidos por mim, num dia. Ela já errou duas vezes por defeito de arranjo da
# entrada e reprovou um modelo por engano (ver `docs/CASOS.md`). A sombra em produção não
# tem esse problema: a entrada é a real, na distribuição real, incluindo print e PDF, que
# a bancada nunca cobriu.
#
# TRÊS REGRAS DE DESENHO, e as três são sobre não machucar o usuário:
#   1. Roda DEPOIS do `done`, fire-and-forget. A extração já terminou quando ela começa.
#   2. `except` próprio e largo: falha da sombra não vira erro de ninguém.
#   3. NÃO entra em `uso_tokens`. Aquela tabela é a conta da operação e é lida por toda
#      medição de preço; gasto de experimento ali envenenaria as duas leituras.
#
# ⚠️ **ELA CUSTA DINHEIRO DE VERDADE.** No ritmo atual são ~US$ 150 a 200/mês a mais
# enquanto estiver ligada, e o cache dela é separado do titular (cada modelo tem o seu),
# então as primeiras chamadas de cada casa pagam escrita. É investigação paga, com prazo:
# desligar é pôr `_SOMBRA_MODELO = ""`.
#
# `SOMBRA_MODELO_PCT` permite amostrar sem deploy (100 = tudo, 0 = desligado).
_SOMBRA_MODELO = os.environ.get("SOMBRA_MODELO", "claude-haiku-5-5").strip()
_SOMBRA_MODELO_PCT = int(os.environ.get("SOMBRA_MODELO_PCT", "100") or 0)

# ── Pensamento do titular (s409, Projeto Ficha Sharpen D1) ─────────────────────────────
# O Sonnet 5 pensa por padrão quando a chamada não diz nada, e o pensamento é faturado como
# saída: medido em 5 lotes reais da DEX Sport, 11.407 tokens de saída por pedaço com ele
# contra 1.545 sem (`docs/PROJETO_FICHA_SHARPEN/DIARIO.md`, 11/10). Na mesma medição, sem
# pensamento a IA errou 1 odd em 30 apostas, e é o fiscal (`_veredito_do_retorno`, s409) que
# a corrige; com ele, 30 de 30.
#
# CHAVE: `EXTRACAO_SEM_PENSAMENTO` = lista de casas (`DEXSPORT,MEGAPARI`) ou `*` para
# todas. Vazia = como sempre. Vale SÓ para lote de TEXTO: print e PDF não foram medidos sem
# pensamento e seguem como sempre. Lida a cada chamada, como a `CONTRATO_TEXTO_CASAS`.
_SEM_PENSAMENTO = {"thinking": {"type": "disabled"}}


def _casas_sem_pensamento() -> set[str]:
    return {c.strip().upper() for c in os.environ.get("EXTRACAO_SEM_PENSAMENTO", "").split(",")
            if c.strip()}


def _pensamento_kw(casa_key: str, blocos: list[dict]) -> dict:
    """Os kwargs de `thinking` da chamada do titular. `{}` = o padrão do modelo."""
    casas = _casas_sem_pensamento()
    if not casas or ("*" not in casas and (casa_key or "").upper() not in casas):
        return {}
    if any(isinstance(b, dict) and b.get("type") != "text" for b in blocos):
        return {}
    return dict(_SEM_PENSAMENTO)


def _sombra_vale_agora() -> bool:
    if not _SOMBRA_MODELO or _SOMBRA_MODELO_PCT <= 0:
        return False
    return _SOMBRA_MODELO_PCT >= 100 or random.randint(1, 100) <= _SOMBRA_MODELO_PCT


async def _sombra_modelo(dono: str, casa: str, system: list[dict],
                         lotes: list[list[dict]], texto: str | None,
                         titular: str, contrato: str | None = None,
                         particao=None, titular_bruto: str | None = None,
                         titular_final: str | None = None,
                         titular_tk: dict | None = None,
                         titular_tk_total: dict | None = None,
                         codigo_ocr: bool = False, betfair_dates: dict | None = None,
                         continuou: bool = False) -> None:
    """Replica o lote no modelo candidato e guarda custo + placar determinístico.

    `lotes` são os MESMOS pedaços que o titular recebeu (chunks no paralelo, o content
    inteiro no sequencial), com o MESMO `system`. Fielmente a mesma pergunta: se a
    entrada fosse diferente, o placar não compararia nada.

    `contrato` (s386): no contrato de 4 campos o titular recebeu o prompt ENXUTO e os
    lotes de 4 campos, e a sombra recebe os mesmos; o juiz passa a ser o
    `contrato_texto.pontuar_4campos`, com as mesmas chaves do `pontuar_saida`.

    Sombra de NÚMEROS (s407): com `titular_final` presente, a resposta do candidato
    passa pelos MESMOS fiscais determinísticos do titular (`_fiscais_da_sombra`) e as
    quatro versões de stake/odd/resultado vão para a `sombra_numeros`. Nenhuma chamada
    nova: é a mesma resposta que o placar já lia. No contrato de 4 campos ela não roda
    (não há TSV de 11 colunas para comparar), e os parâmetros ficam no default.
    """
    tk = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    custo = 0.0
    paradas: list[str] = []
    extracao_id = uuid.uuid4()
    partes: list[str] = []
    respostas: list[str] = []
    erro = None
    tem_imagem = any(b.get("type") == "image" for lote in lotes for b in lote
                     if isinstance(b, dict))
    try:
        for lote in lotes:
            async with _client.messages.stream(
                model=_SOMBRA_MODELO, max_tokens=64000, system=system,
                messages=[{"role": "user", "content": lote}],
            ) as stream:
                async for _ in stream.text_stream:
                    pass
                fin = await stream.get_final_message()
            u = fin.usage
            tk_lote = {"input": u.input_tokens, "output": u.output_tokens,
                       "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
                       "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0}
            for k in tk:
                tk[k] += tk_lote[k]
            # Por chamada: o preço do candidato muda com o tamanho do prompt de CADA uma.
            custo += custo_usd_chamada(_SOMBRA_MODELO, tk_lote)
            paradas.append(str(fin.stop_reason))
            txt = "".join(b.text for b in fin.content if b.type == "text")
            if contrato:
                respostas.append(txt)
            else:
                partes.extend(_extract_tsv_rows(txt))
    except Exception as e:
        erro = f"{type(e).__name__}: {e}"[:400]

    if contrato and particao is not None:
        placar = _contrato.pontuar_4campos("\n".join(respostas), particao)
        await registrar_sombra_modelo(dono, casa, _SOMBRA_MODELO, titular, len(lotes),
                                      tem_imagem, tk, placar, erro, contrato=contrato,
                                      custo=custo)
    else:
        placar = pontuar_saida("\n".join(partes), texto)
        await registrar_sombra_modelo(dono, casa, _SOMBRA_MODELO, titular,
                                      len(lotes), tem_imagem, tk, placar, erro,
                                      custo=custo, extracao_id=extracao_id)
        # `try` PRÓPRIO: falha aqui não pode apagar o placar, que já foi gravado acima.
        # Com a chamada do candidato quebrada (`erro`) não há o que comparar: as apostas
        # sairiam todas "faltando" e o relatório culparia o modelo por uma queda de rede.
        if titular_final is not None and erro is None:
            try:
                bruto = f"```tsv\n{_TSV_HEADER}\n" + "\n".join(partes) + "\n```"
                final, repescaria = _fiscais_da_sombra(bruto, texto, codigo_ocr, betfair_dates)
                cmp = _sombra_numeros.comparar(titular_bruto, titular_final, bruto, final,
                                               texto, codigo_ocr)
                await registrar_sombra_numeros(
                    extracao_id, dono, casa, _SOMBRA_MODELO, titular,
                    {"titular_bruto": titular_bruto, "titular_final": titular_final,
                     "candidato_bruto": bruto, "candidato_final": final},
                    cmp["linhas"], titular_tk or {}, titular_tk_total or titular_tk or {},
                    custo, ",".join(paradas), repescaria, continuou)
                r = cmp["resumo"]
                logger.info("sombra-números %s: comparadas=%d iguais(stake/odd/res/3)="
                            "%d/%d/%d/%d faltou=%d sobrou=%d inventado=%d repescaria=%d",
                            _SOMBRA_MODELO, r["comparadas"], r["iguais_stake"],
                            r["iguais_odd"], r["iguais_res"], r["iguais_tres"],
                            r["faltou"], r["sobrou"], r["inventado"], repescaria)
            except Exception:
                logger.warning("sombra-números: falhou", exc_info=True)
    logger.info("sombra-modelo %s: %d lote(s) · US$ %.4f · blocos=%d linhas=%d "
                "sem_codigo=%d inventado=%d%s",
                _SOMBRA_MODELO, len(lotes), custo,
                placar["blocos"], placar["linhas"], placar["sem_codigo"],
                placar["cod_inventado"], f" ERRO={erro}" if erro else "")


async def _leitor(tsv: str, texto: str | None, dono: str, casa: str, rotulo: str,
                  final: bool = False, parceiro: str = "") -> tuple[str, dict]:
    """O LEITOR (s417, parecer 020), antes de qualquer fiscal: cada campo no seu tipo
    (`repository.conferir_linha`). A linha com o Tipster pulado é realinhada; a que não bate
    SAI do lote, e a cobertura a pede de novo à IA (na casa virada, o código com Ficha já nem
    chega aqui). Com gabarito de códigos no texto vale tudo: casa da captura, categoria
    (Master ∪ base do dono), código obrigatório e odd obrigatória. Sem gabarito (print), só a
    forma, porque ali não há repescagem: a linha recusada seria aposta perdida."""
    gabarito = bool(codigos_do_texto(texto)) if texto else False
    kw = {"exige_odd": False}
    if gabarito:
        # s423 (Feca: nenhuma aposta é descartada em silêncio). A odd vazia não derruba a linha
        # quando o bloco daquele código MANDA deixá-la vazia (`codigos_odd_vazia`), nem na
        # passada FINAL, a de depois da repescagem: ali uma recusa por odd seria a aposta
        # sumindo, porque não há outra chance. A 1ª passada segue exigindo a odd fora disso:
        # a recusa vira código faltante e a repescagem pede a odd de novo.
        # `conta` (s493): a conta pode se chamar como a casa, e aí Parceiro = casa é o certo.
        kw = {"casa": casa or None, "conta": parceiro, "categorias": await categorias_do_dono(dono),
              "exige_codigo": True, "exige_odd": not final,
              "odd_vazia": codigos_odd_vazia(texto)}
    tsv, st = alinhar_tsv(tsv, **kw)
    if st["realinhadas"] or st["recusadas"]:
        logger.warning("%s leitor: %d linha(s) realinhada(s) (Tipster pulado), %d recusada(s) "
                       "fora do tipo: %s", rotulo, st["realinhadas"], st["recusadas"],
                       st["exemplos"])
    # W/HW sem odd: o P/L não se calcula e a linha fica `aberta` (`estado_extracao`). Grava,
    # e o Feca é avisado; só na passada final, para avisar uma vez por extração.
    if final and (ganhas := odd_vazia_ganha(tsv)):
        logger.warning("%s leitor: %d ganha(s) sem odd em %s/%s, gravada(s) aberta(s): %s",
                       rotulo, len(ganhas), dono, casa, ganhas[:5])
        disparar_aviso(f"⚠️ Sharpen: {len(ganhas)} aposta(s) ganha(s) sem odd na extração de "
                       f"{casa} ({dono}), gravada(s) como aberta(s): {', '.join(ganhas[:5])}")
    return tsv, st


def _fiscais_da_sombra(tsv: str, texto: str | None, codigo_ocr: bool,
                       betfair_dates: dict | None) -> tuple[str, int]:
    """Os fiscais DETERMINÍSTICOS do titular, na MESMA ordem, aplicados ao candidato.

    Ficam de fora os dois que chamam a IA (`_garantir_cobertura` e
    `_garantir_fidelidade`): custam dinheiro, e a sombra não faz chamada nova. Da
    cobertura entra só a parte sem IA, que é a reconciliação de órfãs; o que ela
    teria repescado é CONTADO e devolvido, nunca buscado.

    Ordem do caminho paralelo (`_stream_parallel`): código contra o texto → código
    fantasma → [cobertura: órfãs] → [fidelidade] → datas Betfair → stake → data da
    múltipla → 12ª coluna. O sequencial difere só na inversão de linhas, que não muda
    nenhum número (a comparação é por código, não por posição).
    """
    tsv, _ = alinhar_tsv(tsv, exige_odd=False)        # o leitor, só a forma (s417)
    tsv, _ = corrigir_codigos_tsv(tsv, texto)
    tsv, _ = _corrigir_codigos_fantasma(tsv, texto, codigo_ocr)
    tsv, _ = _reconciliar_orfas(tsv, texto)
    repescaria = len(conferir_cobertura(tsv, texto)["faltantes"])
    if betfair_dates:
        tsv = _apply_betfair_dates(tsv, betfair_dates)
    tsv, _ = corrigir_stake_tsv(tsv, texto)
    tsv, _ = corrigir_data_tsv(tsv, texto)
    tsv, _ = anexar_sistema_tsv(tsv, texto)
    return tsv, repescaria


async def _cache_warmer():
    """Mantém o cache dos masters vivo nos vãos longos de tráfego (TTL = 1h).

    `max_tokens=0` é a forma canônica de pré-aquecer: a API roda o prefill (escreve o cache
    no breakpoint), devolve `content: []` e `stop_reason: "max_tokens"` e **não fatura token
    de saída**. O `max_tokens=1` anterior era o workaround antigo, que gerava uma resposta
    de um token para descartar.

    D50 (Feca, 11/11/2026, "nada pode ser gasto sem ser medido"): cada chamada grava o uso
    em `uso_tokens`, `caminho = 'aquecedor'`, com o `usage` que a resposta já traz. O dono é
    `AQUECEDOR_DONO`: o gasto é do sistema, de ninguém em particular.
    """
    await asyncio.sleep(30)
    while True:
        await _aquecer_uma_vez()
        await asyncio.sleep(_WARMER_INTERVALO)


async def _aquecer_uma_vez() -> None:
    """Uma rodada do aquecedor: uma chamada por variante, cada uma com o uso registrado (D50)."""
    for variante in _variantes_do_aquecedor():
        try:
            r = await _client.messages.create(
                model=DEFAULT_MODEL,
                max_tokens=0,
                system=build_system("SUPERBET"),
                messages=[{"role": "user", "content": "warmup"}],
                **variante,
            )
            _fire(registrar_uso(AQUECEDOR_DONO, "SUPERBET", DEFAULT_MODEL, 1, 0,
                                _tokens_da_resposta(r), caminho="aquecedor"))
        except Exception:
            pass


AQUECEDOR_DONO = "_sistema"


def _tokens_da_resposta(r) -> dict:
    """O `usage` de uma resposta da Anthropic no formato do `registrar_uso`."""
    u = getattr(r, "usage", None)
    return {"input": getattr(u, "input_tokens", 0) or 0,
            "output": getattr(u, "output_tokens", 0) or 0,
            "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
            "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0}


def _caminho_do_lote(base: list[dict], tem_pdf: bool, caminho: str | None) -> str | None:
    """`uso_tokens.caminho` de uma extração (D50): 'pdf' no lote com página de PDF, 'print' no
    lote com imagem colada, e o que já vinha (vazio no texto, 'contrato4' e cia.) no resto.
    Lote misto de imagem e PDF conta como 'pdf'. Sem isto o print não aparecia no registro: só a
    sombra o marcava (`sombra_modelo.tem_imagem`)."""
    if caminho is None and any(b.get("type") == "image" for b in base):
        return "pdf" if tem_pdf else "print"
    return caminho


def _variantes_do_aquecedor() -> list[dict]:
    """Quais versões do prefixo dos 6 manuais gerais o aquecedor mantém vivas.

    O pensamento entra na chave do cache (medido na s409: a chamada sem pensamento NÃO leu
    o cache escrito pela chamada com ele). O aquecedor usa a Superbet, que não está na
    `EXTRACAO_SEM_PENSAMENTO`, então sem isto as casas da lista perdiam o cache dos manuais
    gerais e pagavam a escrita (~US$ 0,26) no lugar da leitura (~US$ 0,013).

    Com a chave não vazia aquece SÓ a sem pensamento (decisão do Feca, 26/11/2026, E2.2).
    Medido em 14 dias de `uso_tokens` (12 a 26/11): 327 chamadas na sem pensamento contra 8
    na padrão (7 prints), e cada variante custava ~US$ 3/semana ao aquecedor. A padrão
    aquecia 0 a 1 chamada por semana. Sem ela, print, PDF e casa fora da lista seguem
    funcionando igual e só pagam a escrita do bloco dos manuais quando chegam frias
    (~US$ 0,25 cada; cache que falta é escrito, não é erro). Chave vazia: a padrão, como sempre.
    """
    return [dict(_SEM_PENSAMENTO)] if _casas_sem_pensamento() else [{}]


async def _sombra_e_semente(dono: str, casa: str, texto: str | None, tsv: str) -> None:
    """Grava a sombra (bruto × decisão da IA) e, se este `/extrair` de casa virada mandou termo
    fora do dicionário para a IA, roda a semente LOGO DEPOIS (s412): a decisão que a IA acabou
    de tomar já vota (`dicionario.pares` lê a `sombra_rotulos` quando o bilhete ainda não foi
    salvo), e o termo não espera a rodada das 04h."""
    await registrar_sombra(dono, casa, texto, tsv)
    import virada as _virada
    if _virada.tomar_termo_novo(dono, casa):
        import dicionario as _dicionario
        await _dicionario.semear_agora("extrair")


async def _vigia_rodar(dono: str, casa_key: str, casa: str, parceiro: str, texto: str,
                       candidatos: list[str]) -> None:
    """Vigia da virada (s415, `virada.vigia_*`): lê pela IA, numa chamada à parte, até
    `VIGIA_POR_DIA` apostas que a Ficha gravou e que estão nesta captura
    (`virada.vigia_candidatos`), UMA chamada por casa e SEMANA de qualquer dono (D28, RC46),
    passa a resposta pelos mesmos fiscais determinísticos do titular e compara o DINHEIRO com a
    linha da Ficha. A resposta não vai para o `/salvar`: a IA não grava nada. Nunca levanta."""
    import virada as _virada
    from datetime import datetime, timedelta, timezone
    hoje = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%d/%m/%Y")
    semana = _virada.semana_brasilia()
    if not _virada.vigia_reservar(casa_key, semana):
        return                                          # outra captura já leva a da semana
    chamou = False
    try:
        from database import get_pool
        pool = await get_pool()
        async with pool.acquire() as conn:
            vagas = await _virada.vigia_vagas(conn, casa_key)
            amostra = await _virada.vigia_candidatos(conn, dono, casa_key, candidatos, vagas)
        if not amostra:
            return
        chamou = True
        instrucao = {"type": "text", "text": _INSTRUCAO.format(
            casa=casa, parceiro=parceiro or "(não informado)", data_referencia=hoje)}
        recorte = _blocos_dos_codigos(texto, amostra)
        linhas, tk = await _repescar_faltantes(
            build_system(casa_key), texto, amostra, DEFAULT_MODEL, instrucao,
            _pensamento_kw(casa_key, [{"type": "text", "text": recorte}]))
        _fire(registrar_uso(dono, casa, DEFAULT_MODEL, 1, len(amostra), tk, caminho="vigia"))
        tsv, _ = _fiscais_da_sombra("\n".join(linhas), recorte, False, None)
        async with pool.acquire() as conn:
            div = await _virada.vigia_registrar(conn, dono, casa_key, amostra, tsv,
                                                    parceiro or "")
        logger.info("vigia: %s/%s · %d aposta(s) da Ficha lida(s) pela IA, %d divergente(s), "
                    "US$ %.4f", dono, casa_key, len(amostra), div,
                    custo_usd_chamada(DEFAULT_MODEL, tk))
    except Exception:  # noqa: BLE001 — o vigia nunca derruba a captura
        chamou = False
        logger.exception("vigia: falhou para %s/%s", dono, casa_key)
    finally:
        if not chamou:
            _virada.vigia_soltar(casa_key, semana)


async def _barreira_lembrar(dono: str, casa: str, texto: str | None) -> None:
    """Grava o hash dos blocos que ACABARAM de ser lidos pela IA. A leitura da barreira
    é lá no `_dedup_superbet_text`; aqui só a memória.

    ⚠️ **`texto` aqui é o texto FILTRADO**, o mesmo que foi para o modelo. Bloco que a
    barreira pulou não entra: o hash dele já está gravado e é justamente o que fez o
    salto acontecer. Gravar o texto original apagaria a distinção entre "li isto" e
    "vi passar".

    Fire-and-forget, igual ao uso e à sombra: lembrar não pode custar a extração de
    ninguém. Falha aqui significa que o bilhete será relido na próxima — caro, nunca
    errado, que é o lado certo de errar neste mecanismo.
    """
    try:
        await registrar_blocos_vistos(dono, casa, texto)
    except Exception:
        logger.warning("barreira: memória não gravada (o bilhete será relido)", exc_info=True)


async def _usuarios_refresher():
    """Recarrega o cache de identidade do banco a cada 60s (TTL defensivo do
    PLANO_MULTIUSUARIO §1.2): aprovar/suspender usuário propaga a todos os
    workers em ≤60s sem custo no hot-path. Falha mantém o último cache bom."""
    while True:
        await asyncio.sleep(60)
        try:
            # s459 (SERVIDOR P1): a geração vista ANTES da leitura; recarga feita por uma rota
            # enquanto o SELECT corria vence este retrato.
            import auth as _auth
            vista = _auth.geracao_cache_usuarios()
            atualizar_cache_usuarios(await carregar_usuarios(), geracao_lida=vista)
        except Exception:
            logger.exception("refresh do cache de usuarios falhou — mantendo o último estado bom")


_tarefas_vida: set = set()


def _tarefa_de_fundo(coro, nome: str) -> None:
    """s459 (auditoria de 17/11, SERVIDOR P12): tarefa de vida inteira do app com referência
    guardada (o loop só guarda referência fraca, e a tarefa podia ser coletada) e com log
    quando ela MORRE. Antes uma exceção fora do `try` delas parava o aquecedor, o refresher ou
    o LISTEN em silêncio, e ninguém sabia que o tempo real tinha parado."""
    t = asyncio.create_task(coro)
    _tarefas_vida.add(t)

    def _fim(tt):
        _tarefas_vida.discard(tt)
        if tt.cancelled():
            return
        exc = tt.exception()
        if exc is not None:
            logger.error("tarefa de fundo '%s' MORREU: %s: %s", nome, type(exc).__name__, exc,
                         exc_info=exc)
    t.add_done_callback(_fim)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await init_db()
    # Fase 1 (PLANO_MULTIUSUARIO_2026): semeia a tabela `usuarios` (idempotente,
    # ON CONFLICT DO NOTHING) e carrega o cache de identidade do banco — a
    # tabela é a fonte de verdade desde o Deploy B. Falha aqui NÃO derruba o
    # boot: o cache segue com a semente dos dicts de auth.py (comportamento
    # idêntico ao pré-Deploy B) e o refresher tenta de novo a cada 60s.
    try:
        await seed_usuarios()
        atualizar_cache_usuarios(await carregar_usuarios())
    except Exception:
        logger.exception("seed/carga inicial de usuarios falhou — cache segue na semente; refresher reitera")
    _tarefa_de_fundo(_cache_warmer(), "aquecedor")
    _tarefa_de_fundo(_usuarios_refresher(), "refresher de usuários")
    # Tempo real (s241): LISTEN base_mudou numa conexão dedicada; alimenta /eventos.
    _tarefa_de_fundo(_eventos.escutar_banco(), "LISTEN base_mudou")
    # Ficha (s411): o dicionário de termos refaz a semente sozinho uma vez por dia.
    import dicionario as _dicionario
    _tarefa_de_fundo(_dicionario.diario(), "semente diária")
    # D42 (s438): a mensagem de teste do aviso diário, UMA vez na vida do banco (`aviso_admin`)
    import aviso_diario as _aviso_diario
    _tarefa_de_fundo(_aviso_diario.teste_uma_vez(), "aviso diário (teste)")
    yield


# ── Teto de campo de formulário (s459, auditoria de 17/11, EXTENSÃO A4) ─────────────────
# O Starlette recusa com 400 ("Part exceeded maximum size of 1024KB") todo campo de texto de
# formulário acima de 1 MB. O `/captura/enviar` manda a captura INTEIRA num campo só, e o
# `/extrair` recebe o texto colado do mesmo jeito: medido, o teto cabia entre ~920 e ~3.900
# bilhetes conforme a casa. Quem voltava depois de meses tomava "Erro ao enviar (400)", o
# Reenviar repetia o mesmo 400 e a pendência sumia em 24 h. Arquivo (imagem/PDF) não entra
# nessa conta: o limite é de campo sem nome de arquivo.
_MAX_CAMPO_FORM = 16 * 1024 * 1024


def _ampliar_campo_de_formulario() -> None:
    import inspect as _inspect
    from starlette import formparsers as _fp
    from starlette.requests import Request as _Req
    if "max_part_size" in _inspect.signature(_Req.form).parameters:   # starlette >= 0.46
        if getattr(_Req.form, "_s459", False):
            return
        _original = _Req.form

        def form(self, *, max_files=1000, max_fields=1000, max_part_size=_MAX_CAMPO_FORM):
            return _original(self, max_files=max_files, max_fields=max_fields,
                             max_part_size=max_part_size)
        form._s459 = True
        _Req.form = form
    else:                                                              # starlette 0.40–0.45
        _fp.MultiPartParser.max_part_size = _MAX_CAMPO_FORM


_ampliar_campo_de_formulario()

app = FastAPI(title="Sharpen — Scanner de Bets", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")

# Ficha Sharpen em MODO SOMBRA (s409). Único ponto de registro: a rota, as regras e a
# gravação moram em `app/ficha.py` (decisão do Feca, 11/10). A isenção de CSRF dela está
# em `_CAPTURA_ISENTAS`, como a das outras rotas da extensão.
from ficha import router as _ficha_router  # noqa: E402
from ficha import absorvidos_do_cru, aliases_do_cru, moedas_do_cru, registrar_alerta_moeda  # noqa: E402
app.include_router(_ficha_router)

# Kalshi (s439): chave cifrada, Sincronizar e Caixa automática. Único ponto de registro,
# no molde da Ficha: tudo mora em `app/kalshi_rotas.py` (aval do Feca, 01/11).
from kalshi_rotas import router as _kalshi_router  # noqa: E402
app.include_router(_kalshi_router)

# Ensinar casa nova pelo usuário, F1 (02/12/2026). Único ponto de registro, no molde da
# Ficha: tudo mora em `app/ensino.py`. A isenção de CSRF está em `_CAPTURA_ISENTAS`.
from ensino import router as _ensino_router  # noqa: E402
app.include_router(_ensino_router)

# Alerta de deploy que falhou (s479, BACKLOG 4.0f-b): webhook da Railway → Telegram do Feca.
# Único ponto de registro; tudo mora em `app/alerta_deploy.py`. Sem Origin, passa no CSRF.
from alerta_deploy import router as _alerta_deploy_router  # noqa: E402
app.include_router(_alerta_deploy_router)


# ── Cabeçalhos de segurança (CSP + hardening) ─────────────────────────────────
# Defesa em profundidade junto do escaping do frontend. A CSP restringe as origens
# às realmente usadas e bloqueia o resto. Chart.js/html2canvas agora são VENDORIZADOS
# (app/static/dash/vendor/) → script-src não precisa mais de CDN externo, só 'self'.
# 'unsafe-inline' segue necessário enquanto o front usa handlers/estilos inline
# (removê-los é o próximo passo para dropar o 'unsafe-inline' e travar em 'self' puro).
# frame-ancestors 'self' preserva os iframes da casca (/app). connect-src 'self': o
# front só fala com a própria origem (a Polymarket é chamada server-side).
_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; "  # fontes agora são SELF-HOST (/static/fonts.css) — sem Google Fonts
    "font-src 'self'; "  # woff2 servidos de /static/fonts/ (mesma origem)
    "img-src 'self' data: blob: https:; "  # favicons das casas: o s2/favicons do Google redireciona p/ gstatic → libera imagem https (não executa script)
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'self'"
)


@app.middleware("http")
async def _security_headers(request: Request, call_next):
    # s459 (3.2): a revalidação de HTML é decidida AQUI, pelo ETag do conteúdo reescrito
    # (ver `ativos.py`). O StaticFiles responderia 304 pelo ETag de `mtime` dele, e o
    # navegador ficaria com a página que aponta para os assets velhos. Por isso a
    # condicional do pedido de página não chega a ele.
    rota = request.url.path
    pedido_pagina = request.method == "GET" and not _ativos.e_asset(rota)
    se_nao_mudou = None
    if pedido_pagina:
        for k, v in request.scope["headers"]:
            if k == b"if-none-match":
                se_nao_mudou = v.decode("latin-1")
        # Só o StaticFiles responde 304 sozinho, e só para o que ele serve como página.
        if rota.endswith(("/", ".html")):
            request.scope["headers"] = [(k, v) for k, v in request.scope["headers"]
                                        if k not in (b"if-none-match", b"if-modified-since")]
    resp = await call_next(request)
    resp.headers["X-Sharpen-Build"] = _ativos.build_id()
    if (pedido_pagina and resp.status_code == 200
            and resp.headers.get("content-type", "").startswith("text/html")):
        corpo = b"".join([parte async for parte in resp.body_iterator])
        try:
            corpo, etag = _ativos.html_versionado(corpo, rota)
        except Exception:
            logger.exception("ativos: falha ao versionar %s; vai sem reescrever", rota)
            etag = None
        cabecalhos = {k: v for k, v in resp.headers.items()
                      if k.lower() not in ("content-length", "etag", "last-modified")}
        if etag:
            cabecalhos["ETag"] = etag
        if etag and se_nao_mudou and etag in [x.strip() for x in se_nao_mudou.split(",")]:
            resp = Response(status_code=304, headers={k: v for k, v in cabecalhos.items()
                                                      if k.lower() != "content-type"})
        else:
            resp = Response(content=corpo, status_code=200, headers=cabecalhos)
    elif _ativos.e_asset(rota) and resp.status_code in (200, 304):
        resp.headers["Cache-Control"] = _ativos.cache_control_do_asset(
            rota, request.query_params.get("v"))
    resp.headers.setdefault("Content-Security-Policy", _CSP)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    # ── HTML nunca fica preso no cache do navegador (s215) ────────────────────
    # Os assets levam `?v=` no src, então bumpar a versão os renova. Mas o `?v=`
    # vive DENTRO do HTML — e o HTML não tinha `Cache-Control` nenhum, o que faz
    # o navegador escolher sozinho por quanto tempo não perguntar ao servidor
    # (heurística de ~10% da idade do arquivo: horas ou dias).
    #
    # O efeito é pior do que "dado velho": o navegador serve a casca ANTIGA e ela
    # referencia os assets pelas URLs antigas — que hoje devolvem o conteúdo NOVO.
    # Tela nova aparece, script novo não, porque a tag que o chama só existe na
    # casca nova. Foi exatamente o que aconteceu com a tela "Em Aberto": a página
    # montou vazia porque o `<script src="charts/abertas.js">` nunca foi pedido.
    #
    # `no-cache` NÃO proíbe guardar — obriga a REVALIDAR. Com o ETag que o
    # StaticFiles já manda, o custo normal é um 304 sem corpo. Só HTML: JS/CSS
    # seguem cacheáveis, senão o `?v=` perderia a razão de existir.
    # Travado em tests/test_cache_headers.py (os dois lados da regra).
    #
    # s459 (auditoria de 17/11, NAVEGADOR M2): a rota que pede MAIS que isso manda. `/`,
    # `/app`, `/inicio` e `/login` declaram `no-store`, e esta linha o sobrescrevia por
    # `no-cache` — a página voltava inteira da memória pelo botão Voltar (bfcache),
    # inclusive depois do "Sair". Só preenche quando a rota não disse nada.
    #
    # E dado de usuário em JSON nunca é guardado por ninguém no caminho (SERVIDOR P8): sem
    # `Cache-Control`, nada impedia um proxy/CDN na frente do domínio de guardar o feed de
    # uma pessoa. Rota que quer cache público (`/metricas`) declara o dela.
    ctype = resp.headers.get("content-type", "")
    if "cache-control" not in resp.headers:
        if ctype.startswith("text/html"):
            resp.headers["Cache-Control"] = "no-cache, must-revalidate"
        elif ctype.startswith("application/json"):
            resp.headers["Cache-Control"] = "private, no-store"
    return resp


# ── Proteção CSRF leve: checagem de Origin/Referer ────────────────────────────
# Cookie de sessão + dados financeiros → validamos a origem das requisições que
# MUTAM estado (POST/PUT/PATCH/DELETE). SameSite=Lax já barra o CSRF clássico;
# isto é o cinto adicional. Regra: havendo Origin (ou, na falta, Referer), o host
# tem de bater com o host da própria requisição (Railway encaminha em
# X-Forwarded-Host) ou com um host extra em ALLOWED_ORIGIN_HOSTS. Sem Origin nem
# Referer (cliente não-browser) não há o que verificar → passa. Métodos seguros
# (GET/HEAD/OPTIONS) são isentos. Registrado como middleware DEPOIS de
# _security_headers → roda ANTES dele (outermost), rejeitando cedo.
_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# Rotas da EXTENSÃO de captura: chegam com Origin da casa (superbet.com) ou da
# própria extensão (chrome-extension://…), nunca do sharpen.bet, então bateriam
# no guarda de origem. São isentas do guarda porque fazem a PRÓPRIA autenticação
# — /conectar exige um código válido e curto; /enviar e /validar exigem o token de sessão.
# A ponte da extensão fala da ORIGEM DA CASA (bet365.bet.br), nunca do nosso host, e
# por isso estas rotas ficam fora do guarda de origem — elas se autenticam pelo TOKEN
# da sessão de captura, que é o que o guarda protegeria. `resolver-abertas` entrou
# junto na s382: sem isso, o POST da extensão levava **403** e o operador via
# "Erro ao aplicar (403)" sem nenhuma pista do motivo.
_CAPTURA_ISENTAS = {"/captura/conectar", "/captura/enviar", "/captura/validar",
                    "/captura/resolver-abertas",
                    "/captura/ficha",   # Ficha Sharpen, modo sombra (s409): `app/ficha.py`
                    "/ensino/guia", "/ensino/enviar"}   # ensino de casa (02/12): `app/ensino.py`
_ALLOWED_ORIGIN_HOSTS = {
    h.strip().lower()
    for h in os.environ.get("ALLOWED_ORIGIN_HOSTS", "").split(",")
    if h.strip()
}


def _host_de(valor: str) -> str:
    """Host (minúsculo, sem esquema nem porta) de uma URL de Origin/Referer ou de um Host."""
    if not valor:
        return ""
    if "://" in valor:
        return (urlsplit(valor).hostname or "").lower()
    return valor.split(":")[0].strip().lower()


@app.middleware("http")
async def _csrf_origin_guard(request: Request, call_next):
    if request.method in _UNSAFE_METHODS and request.url.path not in _CAPTURA_ISENTAS:
        fonte = request.headers.get("origin") or request.headers.get("referer")
        if fonte:
            proprio = _host_de(request.headers.get("x-forwarded-host")
                               or request.headers.get("host") or "")
            permitidos = {h for h in ({proprio} | _ALLOWED_ORIGIN_HOSTS) if h}
            if _host_de(fonte) not in permitidos:
                logger.warning("Origem bloqueada em %s %s: %s",
                               request.method, request.url.path, fonte)
                return JSONResponse(status_code=403, content={"detail": "Origem não autorizada."})
    return await call_next(request)


@app.get("/healthz")
async def healthz():
    """Liveness para o HEALTHCHECK do container — sem auth, sem tocar o banco."""
    return {"ok": True}


@app.get("/versao")
async def versao_do_codigo():
    """Identidade do código de TELA no ar (s459, 3.1). A casca compara com a que carregou e,
    quando muda, recarrega num momento seguro. Sem auth: não diz nada além de um hash."""
    return {"build": _ativos.build_id()}


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception):
    # Loga o detalhe internamente; ao cliente vai só uma mensagem genérica
    # (não vazar tipo/mensagem da exceção, que pode revelar schema/caminhos).
    logger.exception("Erro não tratado em %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "Erro interno. Tente novamente."},
    )


# ── Helpers XLS ──────────────────────────────────────────────────────────────

def _xls_sel_labels(sel: list[str]) -> list[str]:
    l1 = sel[1].strip() if len(sel) > 1 else ""
    l2 = sel[2].strip() if len(sel) > 2 else ""
    l3 = sel[3].strip() if len(sel) > 3 else ""
    if "-vs-" in l1:
        return ["Seleção", "Confronto", "Mercado", "Competição"]
    if "-vs-" in l2:
        if "Props de Jogadores" in l3:
            return ["Mercado seleção", "Jogador", "Confronto", "Tipo de mercado"]
        return ["Seleção", "Mercado específico", "Confronto", "Tipo de mercado"]
    return ["Seleção", "Linha 2", "Mercado", "Competição"]


def _xls_parse_rows(raw: bytes) -> list[dict]:
    wb = xlrd.open_workbook(file_contents=raw)
    ws = wb.sheet_by_index(0)
    rows = []
    for r in range(1, ws.nrows):
        det = str(ws.cell_value(r, 1)).strip().split("\n")
        sel = str(ws.cell_value(r, 2)).strip().split("\n")
        odd_raw = str(ws.cell_value(r, 3)).split("\n")[0].strip()
        stake_raw = str(ws.cell_value(r, 4)).split("\n")[0].replace("Risco:", "").strip()
        vd = ws.cell_value(r, 5)
        pl = f"{vd:+.2f}" if isinstance(vd, float) else str(vd)
        status_raw = str(ws.cell_value(r, 6)).strip().replace("\n", " | ")
        bet_id = det[0].strip() if det else ""
        rows.append({
            "id": bet_id, "det": det, "sel": sel,
            "odd": odd_raw, "stake": stake_raw, "pl": pl, "status": status_raw,
        })
    return rows


def _format_xls_rows(rows: list[dict]) -> str:
    parts = ["ARQUIVO XLS PINNACLE:\n"]
    for row in rows:
        det, sel = row["det"], row["sel"]
        labels = _xls_sel_labels(sel)
        block = [f"=== Aposta ID {row['id']} ==="]
        if len(det) > 1: block.append(f"Esporte: {det[1].strip()}")
        if len(det) > 2: block.append(f"Colocada: {det[2].strip()}")
        if len(det) > 3: block.append(f"Liquidada: {det[3].strip()}")
        for i, line in enumerate(sel):
            line = line.strip()
            if line:
                label = labels[i] if i < len(labels) else f"Info {i+1}"
                block.append(f"{label}: {line}")
        block += [f"Odd: {row['odd']}", f"Stake: {row['stake']}",
                  f"P&L: {row['pl']}", f"Status: {row['status']}"]
        parts.append("\n".join(block))
    return "\n\n".join(parts)


async def _parse_xls(raw: bytes, dono: str, casa: str = "", parceiro: str = "") -> tuple[str, int]:
    rows = _xls_parse_rows(raw)
    if not rows:
        return "", 0
    all_ids = [r["id"] for r in rows if r["id"]]
    # "Já tenho" = já tenho NESTA CONTA (ver a nota de escopo em `repository.py`).
    known_ids = await get_codigos_existentes(all_ids, dono, casa, parceiro)
    new_rows = [r for r in rows if r["id"] not in known_ids]
    skipped = len(rows) - len(new_rows)
    new_rows_oldest_first = list(reversed(new_rows))
    if not new_rows_oldest_first:
        return "", skipped
    return _format_xls_rows(new_rows_oldest_first), skipped


# ── Betano LEGADO: split por bilhete + pré-dedup por ID (formato antigo de scraping) ──
# ⚠️ NÃO é mais o caminho da Betano. Desde a migração p/ ingestão por API (bn_inject), a
# Betano emite o marcador [Código: ...] e é roteada como Superbet/BETesporte (ver
# _build_chunks e o dispatch de pré-dedup). Estas funções cobrem só o formato ANTIGO
# (linha-tipo Simples/Dupla + rodapé ID:), hoje inalcançável exceto pelo fallback de texto
# — mantidas como referência histórica; podem ser removidas quando o fallback sair.
_BETANO_SPLIT_RE = re.compile(r'(?m)(?=^(?:Simples|Dupla|Tripla|\d+-seleções)\s*$)')
_BETANO_ID_RE = re.compile(r'^ID:\s*(\d+)', re.MULTILINE)


def _split_betano_bilhetes(text: str) -> list[str]:
    """Divide o texto colado da Betano em blocos de 1 bilhete cada."""
    return [b.strip() for b in _BETANO_SPLIT_RE.split(text) if b.strip()]


async def _dedup_betano_text(text: str, dono: str, casa: str = "",
                             parceiro: str = "") -> tuple[str, int]:
    """Remove bilhetes já liquidados no banco + duplicatas de scroll dentro do colar.

    Retorna (texto_filtrado, qtd_ignorada). Mantém a ordem original (mais recente no topo).
    Bilhetes sem ID legível são sempre mantidos.
    """
    blocks = _split_betano_bilhetes(text)
    if len(blocks) < 2:
        return text, 0

    ids = []
    for b in blocks:
        m = _BETANO_ID_RE.search(b)
        ids.append(m.group(1) if m else None)

    # Escopado na CONTA: bilhete que já existe em OUTRA conta do mesmo dono não pode
    # sumir do lote desta aqui (ver a nota em `repository.py`).
    ja_resolvidos = await get_codigos_resolvidos([i for i in ids if i], dono, casa, parceiro)

    mantidos: list[str] = []
    vistos: set[str] = set()
    skipped = 0
    for block, bid in zip(blocks, ids):
        if bid:
            if bid in vistos or bid in ja_resolvidos:
                skipped += 1
                continue
            vistos.add(bid)
        mantidos.append(block)

    if not mantidos:
        return "", skipped
    return "\n\n".join(mantidos), skipped


# ── Superbet: split por bilhete + pré-dedup por ID ─────────────────────────────

# Cada bilhete Superbet (texto do robô) começa com o marcador "[Código: XXXX-XXXXXX]".
# O robô lê o código exato do atributo `id` do DOM (sem OCR) → o marcador é a fronteira
# 100% confiável do bilhete, equivalente à linha-tipo do Betano.
_SUPERBET_SPLIT_RE = re.compile(r'(?m)(?=^\[Código:\s)')
_SUPERBET_ID_RE = re.compile(r'^\[Código:\s*([^\]\r\n]+?)\s*\]', re.MULTILINE)
# A Bet365 (robô b3_inject) emite o MESMO marcador `[Código: BR…]` como 1ª linha de cada
# bilhete → usa este mesmo split/ID. Antes havia um `_BET365_SPLIT_RE` por `[Bilhete Bet365]`,
# marcador que o `formatTicketB3` NUNCA emitiu → o chunk nunca dividia e o lote inteiro ia num
# request só (sem paralelismo), e a bet365 ficava fora do pré-dedup. Corrigido: cai no split das
# demais.

# LISTA ÚNICA das casas cujo robô emite `[Código: …]` como 1ª linha de cada bilhete. Ela governa
# DUAS coisas que precisam andar juntas: o chunking (fatiar pelo marcador, não pelo frágil
# "\n\n") e o pré-dedup (descartar, ANTES da IA, o que já está resolvido no banco).
#
# Existia como duas tuplas literais repetidas a ~1100 linhas de distância — e a Pinnacle entrou
# na captura (s170) sem ser somada a nenhuma das duas: ficou 5 dias re-enviando à IA todos os
# bilhetes já resolvidos (456 no banco em 25/07) a cada recaptura, e fatiando pelo fallback.
# Uma lista só é o que impede a próxima casa de repetir isso — `tools/audit_sharpenup.py` confere.
#
# A BETFAIR fica de fora de propósito: ela tem duas ingestões (captura com marcador e o legado
# texto+extrato sem marcador) e é roteada POR CONTEÚDO (`"[Código:" in texto`), não por casa.
_CASAS_MARCADOR_CODIGO = frozenset({
    "SUPERBET", "BETESPORTE", "BETANO", "BET365", "KTO", "PINNACLE", "TIVO", "VAIDEBET",
    "BETFAST", "FAZ1BET", "MYSTAKE", "JACK", "GOLDENBET", "LOCASBET", "DONBET", "BETNACIONAL", "JONBET", "BETBOOM", "ESPORTIVA", "JOGODEOURO", "STAKE",
    # Blaze (s336) — 3ª casa BetBy. Mesmo espaço de IDs do motor da Jonbet/Betboom:
    # numérico de 19 dígitos, o mesmo número que o card estampa em "ID da aposta".
    "BLAZE",
    # Bet Panda (s391) — 4ª casa BetBy. Mesmo espaço de IDs: numérico de 19 dígitos, o
    # mesmo número que o card estampa em "ID da aposta".
    "BETPANDA",
    # BetFury e Duel (s393) — 5ª e 6ª casas BetBy. Mesmo espaço de IDs: numérico de 19 dígitos.
    "BETFURY",
    "DUEL",
    # Betcoin (s395) — 7ª casa BetBy. Mesmo espaço de IDs: numérico de 19 dígitos.
    "BETCOIN",
    # Roobet (s470) — 8ª casa BetBy. Mesmo espaço de IDs: numérico de 19 dígitos.
    "ROOBET",
    # Dexsport (s391) — plataforma própria. ID = UUID, o mesmo que o card estampa inteiro em
    # "ID da aposta".
    "DEXSPORT",
    # Shuffle (s401) — plataforma própria (GraphQL). ID = nanoid de 21 caracteres.
    "SHUFFLE",
    # 1win (s413) — plataforma própria `top-parser`. ID = numérico de 9 dígitos, o mesmo
    # número que o card estampa como "ID".
    "1WIN",
    # Vave (s425) — plataforma própria `softlabs`. ID = numérico de 7 dígitos, o "#5435097"
    # que o card estampa.
    "VAVE",
    # 20bet (s428) — espelho da Vave. ID = numérico de 8 dígitos, o "#68651106" do card, o
    # mesmo dos 57 bilhetes que a base já tinha por print.
    "20BET",
    # Ivibet (s487) — espelho da Vave. ID = numérico de 8 dígitos (`18317419`, pacote de ensino #15).
    "IVIBET",
    # Sportsbet.io (s428) — plataforma própria GraphQL. ID = o ObjectId de 24 hex que o botão
    # "ID" do card copia (`6addf2d1bf9e9d0001d7fda3`).
    "SPORTSBETIO",
    # Stake.com (s428) — a Stake internacional. ID = o número do `bet.iid` ("sport:676297455"),
    # o "ID da Aposta: 676.297.455" do modal, 9 dígitos.
    "STAKECOM",
    # Thunderpick (s426) — plataforma própria. ID = `wagerId` com PREFIXO de tipo, posto pela
    # extensão: `C2225866` (múltipla, série ~2,2M) / `S10277912` (simples, 4,9M–10,3M). As
    # duas séries são independentes e o prefixo é o que impede a colisão na dedup.
    "THUNDERPICK",
    # 3et (s441) — plataforma própria. ID = `betId` do bilhete, numérico de 8 dígitos
    # (`51776597`). As pernas têm `betId` próprio de outra série (64M); só o do bilhete é código.
    "3ET",
    # Cloudbet (s442) — plataforma própria. ID = `uuid` da APOSTA (36 caracteres, o "ID:" do card
    # expandido). O `positionId` (hash de 40) é da posição e não é código.
    "CLOUDBET",
    # CopaWin (s451) — plataforma própria. ID = `id` do bilhete, numérico de 6 dígitos
    # (`660753`), o mesmo do `data-bet-id` do card. O `id` de cada item (7 dígitos) é da perna.
    "COPAWIN",
    # GiroCerto (s455) — plataforma própria. ID = `code` do bilhete, 10 caracteres [A-Z0-9]
    # (`ZHUUMZ423Z`), o mesmo do rodapé do card e do print. O `id` (UUID) é interno.
    "GIROCERTO",
    # Betako (s492) — espelho da GiroCerto, mesmo `code` de 10 caracteres (`47AC4L34TH`).
    "BETAKO",
    # Oddsturbo (s473) — plataforma própria. ID = `code` do bilhete, 8 caracteres [A-Z0-9]
    # (`JLV7SD36`), o mesmo dos 14 bilhetes que a base já tinha por print. O `id` (UUID) é interno.
    "ODDSTURBO",
    # Craque VIP e Acerta Gol (s481) — espelhos da Oddsturbo. Mesmo `code` de 8 caracteres
    # (`35G6P544`, `37W6C3RX`), o mesmo que os prints de 16/12/2026 já gravaram.
    "CRAQUEVIP",
    "ACERTAGOL",
    # Jogano (s484) — espelho da Oddsturbo, mesmo `code` de 8 caracteres (`RCMY7YE3`).
    "JOGANO",
    # Chute da Sorte (s473) — plataforma própria. ID = `code`, 8 caracteres [A-Z0-9] (`V5A8NSCQ`).
    # O `id` numérico (8 dígitos) é o cursor da lista, interno.
    "CHUTEDASORTE",
    # Superscore (s474) — espelho da Chute da Sorte: mesmo `code` de 8 caracteres (`79KGCXX8`).
    # O card mostra com hífen no meio (`79KG-CXX8`, os 2 prints de 09/12); a API manda sem.
    "SUPERSCORE",
    # Super Beteiros (s474) — plataforma OddsIQ. ID = `ref` (`OQ-RFGR-DE32`, assumido: o card não
    # foi lido). O `id` (UUID) é interno.
    "SUPERBETEIROS",
    # DeuSorte (s475) — plataforma própria. ID = `reference` (`sb_4gjayra47j3wgp80mr8c`), o "ID da
    # aposta" que o card estampa (lido no JS público da casa). O `id` (768) é interno.
    "DEUSORTE",
    # EpicBet (s462) — plataforma própria. ID = `sequence` do ticket, o "ID" do card (1, 2, 3…
    # por conta), o mesmo código que a base já tinha por print. O `bet.id` (8 dígitos) é interno.
    "EPICBET",
    # Vem com Sorte (s467) — plataforma própria. ID = `id` da aposta, numérico de 7 dígitos
    # (`3602620`). As pernas têm `id` próprio de outra série (10 dígitos), que não é código.
    "VEMCOMSORTE",
    "BETPIX365",
    # Estrela Bet (s303) — 5ª casa Altenar. Mesmo espaço de IDs do motor: numérico de 10
    # dígitos, o mesmo número que o rodapé do card estampa como `ID:`.
    "ESTRELABET",
    # Betrebels (s395) — 6ª casa Altenar. Mesmo espaço de IDs: numérico de 10 dígitos.
    "BETREBELS",
    # BetMartini (s402) — 7ª casa Altenar. Mesmo espaço de IDs: numérico de 10 dígitos.
    "BETMARTINI",
    # Vavada (s403) — 8ª casa Altenar. Mesmo espaço de IDs: numérico de 10 dígitos.
    "VAVADA",
    # Kikobet (s404) — 9ª casa Altenar. Mesmo espaço de IDs: numérico de 10 dígitos.
    "KIKOBET",
    # Tornadobet (s428) — 10ª casa Altenar. Mesmo espaço de IDs: numérico de 10 dígitos (os 25
    # bilhetes de print já gravados têm esse formato, `5558042202`).
    "TORNADOBET",
    # Sportaza (s434) — 11ª casa Altenar. Numérico de 10 dígitos (`5590494619`, conta do Feca).
    "SPORTAZA",
    # 99play (s472) — 12ª casa Altenar. Numérico de 10 dígitos (os 10 bilhetes de print do
    # Jaao26 já gravados têm esse formato, `5568493385`).
    "99PLAY",
    # Velvetspin (s473) — 13ª casa Altenar. Numérico de 10 dígitos (`5735682361`, pacote de ensino #1).
    "VELVETSPIN",
    # Betbluff (s474) — 14ª casa Altenar. Numérico de 10 dígitos (`5757202546`, pacote de ensino #5).
    "BETBLUFF",
    # Betaro Bet (s480) — 15ª casa Altenar. Numérico de 10 dígitos (`5784598793`, pacote de ensino #9).
    "BETAROBET",
    # Weiss (s486) — 16ª casa Altenar. Numérico de 10 dígitos (`5825922254`, pacote de ensino #13).
    "WEISS",
    "PITACO",
    "NOVIBET",
    "SPORTINGBET",
    # Betboo (s372) — espelho da SportingBet, mesmo formatador e logo o mesmo marcador
    # `[Código: …]`. Os ids são do MESMO espaço do motor bwin/Entain: alfanumérico de 10,
    # sem separador (`20RSMW9KJA`), reconhecido pela regex GENÉRICA do repository.
    "BETBOO",
    "LOTTU",
    "1XBET",
    # Espelhos da 1xBet (s391): o mesmo `BetId` numérico que o card estampa.
    "SAPPHIREBET", "PARIPESA", "MEGAPARI", "1XBIT", "MELBET",
    # Bolsa de Aposta (s299) — vale para os DOIS ambientes: o Exchange emite
    # `[Código: 119530135]` (9 dígitos) e o Sportsbook `[Código: 867908924308574209]`
    # (18). Séries distintas, sem risco de colisão, e o marcador é o mesmo — então uma
    # entrada só cobre os dois.
    "BOLSADEAPOSTA",
    # Betbra (s343) — casa espelho da Bolsa: os mesmos dois formatadores, logo o mesmo
    # marcador `[Código: …]`. As séries são as da plataforma, não as da Bolsa: Exchange
    # numérico de 7–8 dígitos (medido: 5393061 … 12567916, a série cresce) e Sportsbook de
    # 18. Não colidem com as da Bolsa para efeito de dedup, porque `casa` entra na
    # assinatura — mas o Exchange da Betbra tem MENOS dígitos que o da Bolsa (9), então
    # comprimento não serve para adivinhar de que casa é um código.
    "BETBRA",
    # Motor Rogue (s335) — as TRÊS casas espelho emitem `[Código: …]` pelo mesmo
    # `formatTicketRG`. O id é numérico de 18 dígitos (`PurchaseTicketId`) e o espaço de ids
    # é COMPARTILHADO entre elas (são sequenciais por instante de criação no motor, não por
    # casa) — o que não gera colisão de dedup, porque `casa` entra na assinatura, mas
    # significa que um código sozinho não diz de que casa é.
    "BETAO", "R7", "7GAMES",
})


def _split_superbet_bilhetes(text: str) -> list[str]:
    """Divide o texto colado da Superbet em blocos de 1 bilhete cada."""
    return [b.strip() for b in _SUPERBET_SPLIT_RE.split(text) if b.strip()]


# ── Corte de histórico por casa: anterior ao corte não se planilha ─────────────
#
# Casa que exporta o histórico inteiro traz junto o que o dono NÃO quer na base. E apagar
# as linhas do banco não resolve: a captura reencontra os mesmos códigos na varredura
# seguinte e regrava tudo, sem erro nenhum. Exclusão sem corte é exclusão que dura até a
# próxima captura — a mesma família de "volta pela CASA, nunca pelo banco".
#
# O corte vive AQUI, e não na extensão, por dois motivos medidos:
#   • o `bda_inject` varre 3 anos por DESENHO (`DIAS_HISTORICO = 1095`, fixo: a janela
#     curta do painel trouxe 21 de 418 bilhetes na s299) e é COMPARTILHADO com a Bolsa de
#     Aposta e com todo dono. Encurtar o horizonte lá quebraria a casa que ele protege;
#   • aqui a régua é por (dono, casa) e roda ANTES da IA: o bloco cortado não paga leitura,
#     não vira TSV e não chega ao `/salvar`.
#
# FAIL-OPEN por desenho: bloco sem data legível é MANTIDO. Esconder bilhete é o modo de
# falha caro deste mecanismo (ninguém reclama do que não apareceu); reprocessar um a mais
# custa só o que a barreira de recaptura já devolve.
_CORTE_HISTORICO: dict[tuple[str, str], _date] = {
    # Feca × Betbra (s344). A 1ª captura da casa (s343) gravou 411 bilhetes de uma vez, dos
    # quais 298 eram de 01/06/2025 a 31/10/2025 — e a Betbra é a ÚNICA casa deste dono com
    # bilhete de 2025, toda a base dele começa em 2026. Decisão do dono, 10/09/2026.
    ("feca", "betbra"): _date(2026, 1, 1),
    # Feca × Bolsa de Aposta (s346). Mesma decisão, mesma data, mesma plataforma: depois da
    # limpeza da Betbra esta era a ÚNICA casa do dono com bilhete anterior a 2026 — 477 das
    # 905 linhas dele aqui, de 01/06/2025 a 31/12/2025, todas já resolvidas. Medido em
    # 13/09/2026, antes de declarar. As contas dos outros donos nesta casa (Jonathan, 336;
    # sohprops, 13) são só de 2026 e, de todo modo, a régua é por par exato.
    ("feca", "bolsa de aposta"): _date(2026, 1, 1),
}

# A data que manda é a MESMA que decide a coluna Data do bilhete: o EVENTO, não a colocação
# (`CASA_BOLSADEAPOSTA §4`). Ler a outra faria o corte discordar da linha que ele filtra —
# aposta colocada em dezembro para um jogo de janeiro é do dia do jogo.
_DATA_EVENTO_BLOCO_RE = re.compile(r'^Data \(evento\):\s*(\d{2})/(\d{2})/(\d{4})', re.MULTILINE)
_DATA_COLOCACAO_BLOCO_RE = re.compile(r'^Data \(colocação\):\s*(\d{2})/(\d{2})/(\d{4})', re.MULTILINE)


def _data_do_bloco(bloco: str) -> _date | None:
    """Data do bloco cru pela régua da coluna Data. `None` = sem data legível."""
    m = _DATA_EVENTO_BLOCO_RE.search(bloco) or _DATA_COLOCACAO_BLOCO_RE.search(bloco)
    if not m:
        return None
    try:
        return _date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def _corte_historico_text(text: str, dono: str, casa: str) -> tuple[str, int]:
    """Descarta o bloco anterior ao corte declarado para (dono, casa).

    Devolve `(texto, n_cortados)`. Sem corte declarado o texto sai intacto: a busca é por
    par EXATO, então nenhuma casa entra aqui sem uma decisão escrita no mapa acima.
    """
    corte = _CORTE_HISTORICO.get(((dono or "").strip().lower(),
                                  (casa or "").strip().lower()))
    if not corte or not text:
        return text, 0
    blocos = _split_superbet_bilhetes(text)
    if not blocos:
        return text, 0
    mantidos = []
    for bloco in blocos:
        d = _data_do_bloco(bloco)
        if d is not None and d < corte:
            continue
        mantidos.append(bloco)
    n = len(blocos) - len(mantidos)
    if n:
        logger.info("corte de histórico: %d bilhete(s) anteriores a %s descartados · %s/%s",
                    n, corte.strftime("%d/%m/%Y"), dono, casa)
    return ("\n\n".join(mantidos) if mantidos else ""), n


def _travas_de_entrada(text: str, casa_key: str, hoje=None) -> tuple[str, dict, dict]:
    """As travas de entrada (`app/travas_entrada.py`, s465): aposta finalizada há mais de 12
    meses (D51; aberta entra sempre) e conta da Sportsbet.io em moeda sem escala medida. O bloco barrado sai do
    texto ANTES do pré-dedup, da Ficha e da IA.

    Devolve `(texto, {código: motivo}, {motivo: n})`; a virada marca os códigos para não
    virarem aviso falso de "não lida" (`virada.marcar_barradas`). Só bloco COM `[Código:]`
    (o que um robô de captura escreveu) é julgado: texto colado à mão vira um bloco só, e uma
    linha `Data:` velha nele cortaria a colagem inteira."""
    import travas_entrada as _travas
    if not text:
        return text, {}, {}
    blocos = _split_superbet_bilhetes(text)
    if not blocos:
        return text, {}, {}
    hoje = hoje or _travas.hoje_brasilia()
    mantidos, barrados, n = [], {}, {}
    for bloco in blocos:
        m = _SUPERBET_ID_RE.search(bloco)
        cod = m.group(1).strip() if m else ""
        motivo = _travas.motivo_do_bloco(casa_key, bloco, hoje) if cod else None
        if motivo is None:
            mantidos.append(bloco)
            continue
        n[motivo] = n.get(motivo, 0) + 1
        barrados[cod] = motivo
    if not n:
        return text, {}, {}
    logger.info("travas de entrada: %s · %s", n, casa_key)
    return ("\n\n".join(mantidos) if mantidos else ""), barrados, n


# ── Betfair: join determinístico bilhete↔extrato pelo ID O/… ────────────────────
# O bilhete traz o ID (O/25146258/XXXX) mas NÃO a data; o extrato CSV traz a data de
# liquidação por ID. Antes o CSV INTEIRO ia pro modelo fazer o join → chamada única
# gigante, sem paralelismo, e `network error` em conta grande (Duka ~1044). Agora o
# código monta o mapa ID→data e preenche depois: os bilhetes viram texto normal,
# fatiado e paralelo, e o CSV nunca vai pro modelo.
_BETFAIR_SETTLED_RE = re.compile(r'(?:Bet Settled|Voided Bet Refund)\s*\(Bet Ref:\s*(O/\d+/\d+)\)')
_BETFAIR_ID_LINE_RE = re.compile(r'ID da aposta:\s*(O/\d+/\d+)')
_MESES_PT = {"jan": "01", "fev": "02", "mar": "03", "abr": "04", "mai": "05", "jun": "06",
             "jul": "07", "ago": "08", "set": "09", "out": "10", "nov": "11", "dez": "12"}


def _betfair_data(fonte: str) -> str:
    """'10-jul-26 17:26:50' → '10/07/2026'. Vazio se não parsear.

    O PONTO da abreviação é opcional (`\\.?`): em 25/07/2026 a Betfair passou a emitir
    '10-jul.-26'. Gêmeo do `_dbrBF` do `extensor/content.js` — se um mudar, mude o outro.
    """
    m = re.match(r'\s*(\d{1,2})-([a-zç]{3})\.?-(\d{2})', (fonte or "").strip().lower())
    if not m:
        return ""
    mes = _MESES_PT.get(m.group(2), "")
    return f"{m.group(1).zfill(2)}/{mes}/20{m.group(3)}" if mes else ""


def _parse_betfair_csv(csv_content: str) -> dict[str, str]:
    """Mapa {ID O/… : DD/MM/AAAA} das linhas `Bet Settled` / `Voided Bet Refund` do
    extrato. Colocação (`Transaction ID: S/…`) é ignorada — o S/ não casa com o bilhete."""
    mapa: dict[str, str] = {}
    try:
        rows = list(csv.reader(io.StringIO(csv_content or "")))
    except Exception:
        return mapa
    for row in rows:
        if len(row) < 2:
            continue
        hit = _BETFAIR_SETTLED_RE.search(row[1])
        if hit:
            data = _betfair_data(row[0])
            if data:
                mapa[hit.group(1)] = data
    return mapa


def _split_betfair_bilhetes(text: str) -> list[str]:
    """Divide o texto colado da Betfair em blocos de 1 bilhete. Fronteira = a linha
    'ID da aposta: O/…' que FECHA cada bilhete (o header 'Você ganhou R$…' e o tipo
    Simples/Dupla ficam junto do bilhete seguinte, o que é indiferente pro modelo)."""
    blocos: list[str] = []
    atual: list[str] = []
    for ln in (text or "").splitlines():
        atual.append(ln)
        if _BETFAIR_ID_LINE_RE.search(ln):
            bloco = "\n".join(atual).strip()
            if bloco:
                blocos.append(bloco)
            atual = []
    resto = "\n".join(atual).strip()
    if resto:
        blocos.append(resto)
    return blocos


async def _dedup_superbet_text(text: str, dono: str, casa: str = "",
                               parceiro: str = "", casa_key: str = "",
                               info: dict | None = None, barrados: dict | None = None,
                               fora_travas: dict | None = None) -> tuple[str, int]:
    """Espelha `_dedup_betano_text` para a Superbet.

    Remove bilhetes já liquidados no banco + duplicatas dentro do colar. A chave é o
    código do marcador `[Código: ...]`, que vem exato do DOM (sem OCR). Mantém a ordem
    original. Bilhetes sem marcador legível são sempre mantidos.

    **Fase 1 da barreira de recaptura** (`docs/PLANO_BARREIRA_RECAPTURA.md`): além do
    que já está `resolvida`, sai também o bilhete cujo **bloco é byte a byte o mesmo**
    da última leitura. Isso pega o buraco que sobrava: aposta ABERTA relida sem ter
    mudado nada. Ela nunca pôde ser descartada por estado (bilhete aberto TEM de ser
    reprocessado, senão nunca liquida) e por isso era 32,5% de tudo que se pagava,
    medido em 15.318 blocos reais na s334/s336.

    ⚠️ **O hash é sempre do bloco de `blocos_por_codigo`, NUNCA do `block` daqui.** Os
    dois recortes cortam em fronteiras diferentes (aqui o bloco vem COM o marcador; lá,
    sem) e o gravador usa o de lá. Hashear o bloco errado faria a barreira nunca
    disparar, em silêncio — que é o modo de falha caro deste mecanismo, porque ninguém
    reclama de economia que não aconteceu.

    **Casa VIRADA (Ficha, s411):** sai também todo código que a Ficha resolveu, ABERTO ou
    liquidado (`virada.resolver_no_extrair`, que antes espera o cru da mesma captura chegar).
    A IA só recebe o que a Ficha não resolveu: Ficha recusada, termo (ou descrição) fora do
    dicionário, ou cru que não chegou a tempo.
    """
    import virada as _virada
    casa_key = casa_key or _virada.chave_da_casa(casa)
    virou = _virada.virada(casa_key)
    blocks = _split_superbet_bilhetes(text)
    if len(blocks) < 2 and not virou:
        if info is not None:   # contagem da barra de progresso (s433)
            info["total"] = info["para_ia"] = len(blocks)
            info["lendo"] = [r for r in (_resumo_do_bloco(b) for b in blocks) if r]
        return text, 0

    # Código na caixa em que veio, NUNCA em maiúsculas. O banco grava o código verbatim
    # (`bilhetes` pelo UPSERT, `bloco_visto` pelo `registrar_blocos_vistos`) e as duas
    # consultas comparam por igualdade exata. Com `.upper()` aqui, código com minúscula
    # nunca casava e a barreira não pulava NADA, em silêncio: DEX Sport (UUID) e Shuffle
    # (nanoid) pagavam o lote inteiro a cada captura (s407). E comparar sem caixa no SQL
    # seria pior: no nanoid `aB3` e `Ab3` são bilhetes diferentes, e pular o errado
    # some com aposta. A caixa é parte da identidade, como no UPSERT.
    ids = []
    for b in blocks:
        m = _SUPERBET_ID_RE.search(b)
        ids.append(m.group(1).strip() if m else None)

    codigos = [i for i in ids if i]
    # Escopado na CONTA: bilhete que já existe em OUTRA conta do mesmo dono não pode
    # sumir do lote desta aqui (ver a nota em `repository.py`).
    # O de-para de hash usa o MESMO recorte do gravador. Ver o aviso do docstring.
    blocos_txt = blocos_por_codigo(text)
    # `vereditos` (s448): o liquidado cujo `Status: … → X` contradiz o resultado gravado é a
    # CASA reliquidando, e volta à leitura em vez de ser pulado (`get_codigos_resolvidos`).
    vereditos = vereditos_do_texto(blocos_txt)
    ja_resolvidos = await get_codigos_resolvidos(codigos, dono, casa, parceiro,
                                                 vereditos=vereditos)
    # s460: o código que o usuário EXCLUIU DE VEZ sai aqui, antes da IA e da Ficha: o UPSERT
    # já não o grava (`exclusao_confirmada`), e lê-lo seria pagar por nada.
    if (de_vez := await codigos_excluidos_de_vez(codigos, dono, casa)):
        ja_resolvidos = set(ja_resolvidos) | de_vez
    # Para PULAR, a leitura anterior tem de ter chegado ao banco (`gravados`, s424): sem
    # isso, a aposta aberta que liquidou e cuja leitura não foi salva era pulada para
    # sempre como "sem mudança" (MyStake 308613169). Ver `blocos_conhecidos`.
    conhecidos = await blocos_conhecidos(dono, casa, codigos, parceiro, gravados=True)
    por_codigo = {k: hash_bloco(v) for k, v in blocos_txt.items()}
    pela_ficha: set[str] = set()
    segurados: set[str] = set()
    velhas_ficha: set[str] = set()
    atrasadas: set[str] = set()
    espera, fica_ia = 0.0, {}
    if virou:
        # N3 (parecer 012): a Ficha só tira o código se o cru é desta captura OU se o bloco
        # não mudou desde a última leitura. Texto mudado com cru velho vai para a IA. Aqui
        # a pergunta é só "o texto mudou?", e a régua é a solta: o bilhete que a Ficha
        # resolve foi ela quem gravou, ANTES de o hash ser lembrado. E não exige a linha no
        # banco (s447): aposta apagada e recapturada com o texto igual tem o cru guardado
        # válido, e a extensão não reenvia cru igual. Com o JOIN ela ficava segurada sem saída.
        vistos_hash = await blocos_conhecidos(dono, casa, codigos, parceiro,
                                              exigir_linha=False)
        iguais = {c for c in codigos if por_codigo.get(c) is not None
                  and vistos_hash.get(c) == por_codigo[c]}
        # `no_texto` + `info` (s423): o código que a Ficha recusou e que ESTE texto não traz
        # vira pendente, e `info["nao_lidas"]` volta para o aviso da tela. D39 (01/11/2026):
        # `segurados` = sem cru novo e sem cru liquidado (ou cru que não chegou): saem do lote
        # da IA como os da Ficha e ficam pendentes ("captura incompleta", `info["incompletas"]`).
        # `blocos_txt` leva o veredito do texto para conferir o cru guardado liquidado.
        # s465: o código que a trava de entrada tirou do texto continua "no texto" para o
        # `_pendentes`: a casa o mandou e ele foi decidido de propósito, não esquecido.
        # E1.3 passo 2: a contagem das atrasadas não pode depender de o chamador passar `info`.
        vinfo = info if info is not None else {}
        pela_ficha, espera, fica_ia, segurados = await _virada.resolver_no_extrair(
            dono, casa_key, casa, parceiro, [c for c in dict.fromkeys(codigos)
                                             if c not in ja_resolvidos], iguais,
            no_texto=list(dict.fromkeys(list(codigos) + list(barrados or {}))), info=vinfo,
            blocos=blocos_txt)
        # s465: a Ficha que a régua de idade barrou na `aplicar` (texto sem data legível e cru
        # com ela) também sai do lote, sem IA: o texto não disse nada que a desmentisse.
        velhas_ficha = set((info or {}).pop("velhas_ficha", None) or ())
        if velhas_ficha:
            import travas_entrada as _travas
            fora_travas = dict(fora_travas or {})
            fora_travas[_travas.IDADE] = fora_travas.get(_travas.IDADE, 0) + len(velhas_ficha)
            if info is not None:            # o `/extrair` soma na contagem da tela
                info["velhas_ficha_n"] = len(velhas_ficha)
        # E1.3 passo 2 (s465): a aberta atrasada sai do lote como as da Ficha, mas SEM linha
        # gravada: conta à parte (`aberta_atrasada`), nunca como `pela_ficha`.
        atrasadas = set(vinfo.pop("atrasadas_ficha", None) or ())
        # RC44 (parecer 023 §2.3): a rota do cru pode gravar DURANTE a espera acima, e o código
        # que ela liquidou nesse meio-tempo a `aplicar` pula (`_liquidados`, D10) sem dar
        # motivo: ele ia à IA à toa (20BET do Gabriel, 06/11: 129 apostas, US$ 0,94). Refaz o
        # "já no banco" com a MESMA função e o MESMO filtro de conta, só para quem ainda iria à
        # IA. Nunca com o `_liquidados` da virada: ele não filtra a conta, e a aposta de outra
        # conta do mesmo dono sumiria do lote desta (a nota de escopo acima).
        restantes = [c for c in dict.fromkeys(codigos) if c not in ja_resolvidos
                     and c not in pela_ficha and c not in segurados]
        if restantes and (tardios := await get_codigos_resolvidos(
                restantes, dono, casa, parceiro, vereditos=vereditos)):
            logger.info("virada: %d código(s) liquidado(s) pela rota do cru durante a espera "
                        "saem do lote da IA · %s/%s", len(tardios), dono, casa)
            ja_resolvidos = set(ja_resolvidos) | tardios

    mantidos: list[str] = []
    vistos: set[str] = set()
    skipped = inalterados = n_ficha = n_atrasadas = 0
    for block, bid in zip(blocks, ids):
        if bid:
            if bid in vistos or bid in ja_resolvidos:
                skipped += 1
                continue
            if bid in pela_ficha:
                vistos.add(bid)
                if bid in atrasadas:
                    n_atrasadas += 1
                else:
                    n_ficha += 1
                skipped += 1
                continue
            if bid in segurados:               # D39: espera o cru, nunca vai à IA
                vistos.add(bid)
                skipped += 1
                continue
            if bid in velhas_ficha:            # s465 (D51): contada nas travas, não aqui
                vistos.add(bid)
                continue
            atual = por_codigo.get(bid)
            if atual is not None and conhecidos.get(bid) == atual:
                inalterados += 1
                skipped += 1
                continue
            vistos.add(bid)
        mantidos.append(block)

    if inalterados:
        logger.info("barreira: %d bilhete(s) sem nenhuma mudança desde a última leitura "
                    "· %s/%s", inalterados, dono, casa)
    if virou:
        # O motivo de cada código que de fato seguiu para a IA (um código, um motivo).
        motivos: dict[str, int] = {}
        for bid in vistos - pela_ficha - segurados - velhas_ficha:
            if (m := fica_ia.get(bid)):
                motivos[m] = motivos.get(m, 0) + 1
        logger.info("virada: %s/%s · %d capturada(s), %d pela Ficha, %d à IA, %d esperando cru "
                    "(espera %.1f s) %s", dono, casa, len(set(codigos)), n_ficha, len(mantidos),
                    len(segurados), espera, motivos)
        if info is not None:
            info["motivos"] = motivos   # página de Logs, parte só do admin (s433)
        _fire(_virada.registrar(dono, casa_key, len(set(codigos)),
                                len(set(codigos) & ja_resolvidos), n_ficha, inalterados,
                                len(mantidos), espera, motivos, len(segurados),
                                fora_travas=fora_travas, atrasadas=n_atrasadas))
        if motivos.get("termo fora do dicionário") or motivos.get("descrição fora do dicionário"):
            _virada.marcar_termo_novo(dono, casa)
        # A Ficha LEU estes blocos: sem o `bloco_visto` deles, a captura seguinte (texto igual,
        # cru não reenviado) acharia o texto "mudado" e mandaria a aposta de volta à IA.
        if pela_ficha:
            _fire(_barreira_lembrar(dono, casa, "\n\n".join(
                b for b, i in zip(blocks, ids) if i in pela_ficha)))
        # Vigia (s415): candidatas = as desta captura que estão no banco (a Ficha as resolveu
        # agora ou pela rota do cru, antes); quem escolhe é `vigia_candidatos`.
        if _virada.vigia_por_dia() and (cands := sorted((pela_ficha | ja_resolvidos)
                                                        & set(codigos))):
            _fire(_vigia_rodar(dono, casa_key, casa, parceiro, text, cands))

    if info is not None:
        # Contagem da barra de progresso (s433): bilhetes DISTINTOS do texto (o código repetido
        # pelo scroll conta uma vez; bloco sem código conta sempre) e quantos seguem à IA.
        # A tela só mostra "N de M prontas": de onde cada uma saiu não é assunto do usuário.
        info["total"] = len(set(codigos)) + sum(1 for i in ids if not i)
        info["para_ia"] = len(mantidos)
        info["lendo"] = [r for r in (_resumo_do_bloco(b) for b in mantidos[:_LENDO_MAX]) if r]
    if not mantidos:
        return "", skipped
    return "\n\n".join(mantidos), skipped


# Linha "processando" da lista (s433, entrega 1.3): enquanto a IA lê, a tela mostra cada
# bilhete pendente no lugar dele, com o que o bloco da casa já diz sem leitura nenhuma.
# Tudo é CÓPIA do bloco: o código do marcador, a data e a stake. Stake com dois valores no
# mesmo bloco é ambígua (a régua do `corrigir_stake_tsv`) e vai vazia, nunca adivinhada.
_LENDO_MAX = 300
_DATA_BLOCO_RE = re.compile(r"^Data:\s*(\d{2}/\d{2}/\d{4})", re.MULTILINE)
_STAKE_LENDO_RE = re.compile(r"^Stake:\s*(?:R\$\s*)?([\d.,]+)", re.MULTILINE)


def _resumo_do_bloco(bloco: str) -> dict | None:
    m = _SUPERBET_ID_RE.search(bloco)
    if not m:
        return None
    stakes = {s.rstrip(".,") for s in _STAKE_LENDO_RE.findall(bloco)}
    data = _DATA_BLOCO_RE.search(bloco)
    return {"codigo": m.group(1).strip(),
            "data": data.group(1) if data else "",
            "stake": stakes.pop() if len(stakes) == 1 else ""}


# ── Instrução ─────────────────────────────────────────────────────────────────

_INSTRUCAO = (
    "Extraia os bilhetes das imagens para TSV no padrão Sharpen.\n"
    "Casa analisada: {casa}\n"
    "Parceiro: {parceiro}\n"
    "Data de referência da captura: {data_referencia}\n"
    "  → Hoje = {data_referencia} · Ontem = dia anterior · Amanhã = dia seguinte\n"
    "  → NUNCA usar o horário de processamento para resolver datas relativas\n"
    "Tipster: SEMPRE VAZIO. Campo vazio = TAB extra.\n\n"
    "LEITURA DAS IMAGENS — REGRAS OBRIGATÓRIAS:\n"
    "  1. Leia cada imagem INTEIRAMENTE, de cima até o final. Os campos financeiros\n"
    "     aparecem APÓS as seleções — leia-os também.\n"
    "     Não gere output de uma imagem antes de terminar de lê-la por completo.\n"
    "  2. Bilhetes podem estar LADO A LADO (layout horizontal) OU empilhados. Em\n"
    "     ambos os casos: CONTE todos os bilhetes distintos visíveis, depois extraia\n"
    "     EXATAMENTE esse número de linhas TSV. Nenhum bilhete pode ser omitido.\n"
    "  3. O ID/código do bilhete é a IDENTIDADE da aposta. Dois bilhetes com IDs\n"
    "     DIFERENTES são SEMPRE apostas distintas → extraia AMBOS, uma linha para cada,\n"
    "     mesmo que TODO o resto seja idêntico (mesmas seleções, odd, stake, data e até\n"
    "     o mesmo confronto). Ex.: duas apostas iguais feitas com 1 min de diferença têm\n"
    "     IDs distintos = 2 linhas. NUNCA funda, agrupe ou descarte um bilhete como\n"
    "     'repetido' quando os IDs diferem. Só trate como o MESMO bilhete se o ID for\n"
    "     idêntico (ex.: o mesmo print aparecendo duas vezes por sobreposição de scroll).\n\n"
    "MÚLTIPLA — 1 bilhete = 1 linha no TSV:\n"
    "  • Aposta (col 6): 'Múltipla' — palavra-chave fixa, NUNCA o texto das seleções.\n"
    "  • Descrição (col 7): TODAS as N seleções concatenadas com ' // '.\n"
    "  • Stake (col 8): valor apostado em R$ — consulte o arquivo da casa para o rótulo exato.\n"
    "  • Odd (col 9): multiplicador — consulte o arquivo da casa para o rótulo exato.\n"
    "  • Esporte (regra de Múltiplos, MASTER_ESPORTES §2): 'Múltiplos' quando houver mistura\n"
    "     de esportes OU acumulada de 3+ confrontos [A v B] DIFERENTES entre as pernas (mesmo\n"
    "     sendo tudo do MESMO esporte, ex.: 3 jogos de Futebol → 'Múltiplos'). NÃO usar\n"
    "     'Múltiplos' em 1–2 seleções, nem em bet builder (MESMO confronto em todas as pernas,\n"
    "     qualquer nº de mercados) → nesses casos, o esporte do jogo.\n\n"
    "RESULTADO — LEITURA OBRIGATÓRIA ANTES DA ODD:\n"
    "  Leia o RÓTULO/STATUS do bilhete ANTES de ler qualquer campo financeiro.\n"
    "  'Perdida' / 'Perdido' → resultado = L. ENCERRE aqui: não leia RO, não calcule RO ÷ Stake.\n"
    "  'Anulado' / 'Void' / 'Reembolso' → resultado = V. Use odd exibida.\n"
    "  'Ganha' / 'Ganho' / verde com Retorno REALIZADO > 0 → resultado = W.\n"
    "  ⚠️ ABERTA / NÃO LIQUIDADA → coluna Resultado VAZIA (TAB extra), JAMAIS W/L/V:\n"
    "     status 'em aberto', 'não liquidado', 'a conferir', 'aguardando', 'pendente', 'open'\n"
    "     — OU retorno rotulado como POTENCIAL/possível (= Stake × Odd, ainda NÃO realizado).\n"
    "     Retorno potencial NUNCA decide W: um bilhete aberto tem retorno potencial > 0 e mesmo\n"
    "     assim fica SEM resultado (fora do P/L). Use a odd exibida na coluna Odd. Só existe\n"
    "     W/L/V quando o bilhete está LIQUIDADO — nunca chute o resultado de uma aposta aberta.\n"
    "  ⚠️ ALERTA OCR: 'R$0,00' pode ser lido erroneamente como 'R50' ou 'R$50' ($ confundido com 5).\n"
    "     Se rótulo = 'Perdida', o RO real é sempre R$0,00 — qualquer leitura de RO > 0 é erro de OCR.\n\n"
    "ODD — REGRAS INVIOLÁVEIS (aplicar em ordem):\n"
    "  1. W (sem rótulo 'Perdida', RO > 0) → Odd = Retorno Obtido ÷ Stake.\n"
    "     Boost incluído no retorno: use o retorno final, ignore o campo de odd.\n"
    "  2. L (rótulo 'Perdida') → Odd = odd combinada exibida no bilhete.\n"
    "     Se a casa NÃO exibe odd combinada (ex.: Betano múltiplas, só odds por perna)\n"
    "     → Odd = produto das odds das seleções. NUNCA calcule RO ÷ Stake (RO = R$0,00 em 'Perdida').\n"
    "  3. V (void/reembolso) → Odd = odd combinada do bilhete (ou produto das pernas se não exibida).\n"
    "  PRECISÃO (INQUEBRÁVEL): exata, SEM arredondamento, JAMAIS truncar para 2 casas.\n"
    "     Use quantas casas decimais forem necessárias (máx. 12). NUNCA reticências (... ou …).\n"
    "     Ex: 1,90917218543046 · 8,580978 · 75,26066666666666\n"
    "  SEPARADOR DECIMAL (INQUEBRÁVEL): odd SEMPRE com VÍRGULA, JAMAIS com ponto.\n"
    "     Todo cálculo (÷ ou ×) produz resultado com ponto — CONVERTA o ponto em vírgula ANTES de escrever.\n"
    "     CORRETO: 75,26066666666666 · 127,672839    ERRADO: 75.26066666666666 · 127.672839\n"
    "     Motivo: a planilha (pt-BR) lê o ponto como separador de milhar e corrompe a odd "
    "(8.580978 vira 8.580.978).\n\n"
    "COLUNAS — NUNCA INVERTER:\n"
    "  Col 6 (Aposta)    = categoria CURTA ('Múltipla', 'ML', 'Gols'...) — NUNCA o texto das seleções\n"
    "  Col 7 (Descrição) = texto LONGO das seleções\n"
    "  Col 8 (Stake)     = valor monetário apostado (ex: 200,00) — NUNCA a odd\n"
    "  Col 9 (Odd)       = multiplicador/cotação (ex: 37,86) — NUNCA o valor apostado\n\n"
    "Responda EXATAMENTE neste formato:\n\n"
    "```tsv\n"
    "Data\tEsporte\tTipster\tCasa\tParceiro\tAposta\tDescrição\tStake\tOdd\tResultado\tCódigo\n"
    "[uma linha por bilhete]\n"
    "```\n\n"
    "Código (11ª coluna, sempre presente): ID/código do bilhete (ex: '890J-QD71FJ').\n"
    "Se não houver ID visível: TAB extra ao final. Nunca omita a coluna.\n\n"
    "## Notas Críticas\n"
    "Somente se houver campo genuinamente ambíguo, dado faltante ou decisão não óbvia "
    "nestes bilhetes de {casa}. Máximo 5 itens concisos.\n"
    "Se nenhum: escreva apenas a palavra Nenhuma."
)


# ── Helpers de paralelismo ────────────────────────────────────────────────────

def _build_chunks(base_content: list[dict], instrucao_block: dict, casa_key: str = "") -> list[list[dict]]:
    """
    Divide base_content em chunks para processamento paralelo.
    Cada chunk recebe instrucao_block no final.
    Retorna lista com 1 elemento quando não vale paralelizar.
    """
    images = [b for b in base_content if b.get("type") == "image"]
    texts  = [b for b in base_content if b.get("type") == "text"]

    # Caso 1: múltiplas imagens → divide em chunks pequenos (_IMGS_POR_CHUNK páginas
    # cada). Chunk enxuto = resposta rápida; a concorrência é limitada pelo semáforo
    # (_MAX_CONCURRENT), então muitos chunks NÃO viram muitos requests simultâneos.
    # Antes o teto era 4 chunks → 50 páginas viravam 4 chunks de ~13 páginas, lentos
    # demais, e a extração estourava o timeout de borda (stream cortado sem "done").
    if len(images) >= 2:
        size = max(1, _IMGS_POR_CHUNK)
        chunks = [images[i:i+size] + [instrucao_block] for i in range(0, len(images), size)]
        if len(chunks) > 1:
            return chunks
        # 1 só chunk (≤ _IMGS_POR_CHUNK imagens) → deixa cair no sequencial (return final)

    # Caso 2: só texto → divide por blocos de apostas
    if not images and texts:
        full_text = "\n\n".join(b["text"] for b in texts)
        # CSV+texto (Betfair): a IA faz o join bilhete↔extrato pelo ID `O/…`. Vai numa
        # ÚNICA chamada sequencial (atômica). NÃO fatiar duplicando o CSV por chunk: em
        # paralelo isso manda o extrato inteiro 4× ao mesmo tempo (pesado) e, se um chunk
        # falha, o modo paralelo descarta os bilhetes dele EM SILÊNCIO (perda parcial).
        # O "network error" de conta muito grande é problema separado — a resolver com
        # filtragem do CSV por ID do bilhete (chunk pequeno), não com CSV duplicado.
        if "DADOS CSV:" in full_text:
            return [base_content + [instrucao_block]]
        # `por_bilhete` = o split caiu num marcador que é fronteira REAL de bilhete
        # (`[Código: …]`, `=== Aposta ID`, `ID da aposta: O/…`). Só aí o teto de
        # `_BILHETES_POR_CHUNK` pode valer: no fallback "\n\n" um bloco é um PARÁGRAFO, e
        # apertar o chunk multiplicaria as fronteiras que cortam bilhete no meio (colagem de
        # 200 parágrafos passaria de 3 cortes para 33).
        por_bilhete = True
        if "=== Aposta ID" in full_text:
            blocks = re.split(r'(?=^=== Aposta ID)', full_text, flags=re.MULTILINE)
        elif casa_key.upper() in _CASAS_MARCADOR_CODIGO:
            # Split no marcador [Código: ...] = fronteira do bilhete (exato do DOM/API). Betano
            # (bn_inject), Bet365 (b3_inject) e KTO (kto_inject) emitem o mesmo marcador → todas
            # fatiam igual. A Bet365 antes caía num `[Bilhete Bet365]` inexistente → não dividia,
            # ia tudo num request só; agora fatia e paraleliza como as demais.
            blocks = _SUPERBET_SPLIT_RE.split(full_text)
        elif casa_key.upper() == "BETFAIR":
            # Betfair tem DUAS ingestões:
            #   • CAPTURA (bf_inject, atual): bloco traz o marcador [Código: O/…] + a Data
            #     já resolvida (settledDate do JSON) → fatia como Superbet/Betano.
            #   • LEGADO texto+extrato: sem [Código:], a Data vem do join no código →
            #     fronteira = a linha "ID da aposta: O/…".
            if "[Código:" in full_text:
                blocks = _SUPERBET_SPLIT_RE.split(full_text)
            else:
                blocks = _split_betfair_bilhetes(full_text)
        else:
            blocks = full_text.split("\n\n")
            por_bilhete = False
        blocks = [b.strip() for b in blocks if b.strip()]
        if len(blocks) >= 2:
            n = min(_MAX_CHUNKS, len(blocks))
            size = math.ceil(len(blocks) / n)
            if por_bilhete:
                # `min()`, nunca substituição: o teto só APERTA o chunk (acima de ~24
                # bilhetes), jamais agrupa lote pequeno em menos chunks.
                size = min(size, _BILHETES_POR_CHUNK)
            return [
                [{"type": "text", "text": "\n\n".join(blocks[i:i+size])}, instrucao_block]
                for i in range(0, len(blocks), size)
            ]

    return [base_content + [instrucao_block]]


# O recorte do bloco ```tsv, UM lugar só (s464). O padrão antigo (quatro cópias) exigia
# uma quebra de linha ANTES do fechamento, e o bloco VAZIO ("```tsv\n```") não tem.
# É o que sobra quando a IA responde sem cabeçalho e o leitor recusa a única linha: o
# recorte não achava o bloco, `_set_tsv_rows` devolvia o texto intacto e a linha que a
# repescagem acabara de trazer SUMIA, com o log dizendo "1 linha(s) repescada(s)"
# (Vavada 5679661219, 22/11/2026: múltipla perdida de 40, Caixa 40 acima da casa).
# Aqui o conteúdo pode ser vazio; quem lê descarta as linhas em branco.
_TSV_BLOCO_RE = re.compile(r'```tsv[ \t]*\n(.*?)```', re.DOTALL)


def _bloco_tsv(text: str):
    """O match do 1º bloco ```tsv, vazio inclusive. `group(1)` = o miolo (pode ser '')."""
    return _TSV_BLOCO_RE.search(text or "")


def _linhas_do_bloco(m) -> list[str]:
    """As linhas do miolo, sem as em branco (o miolo termina em '\\n' ou é vazio)."""
    return [l for l in m.group(1).split('\n') if l.strip()]


def _extract_tsv_rows(text: str) -> list[str]:
    m = _bloco_tsv(text)
    if not m:
        return []
    lines = _linhas_do_bloco(m)
    if lines and lines[0].startswith("Data\t"):
        lines = lines[1:]
    return lines


def _reverse_tsv_rows(text: str) -> str:
    """Inverte a ordem das linhas de dados dentro do bloco ```tsv (preserva header e o
    resto do texto, ex.: ## Notas Críticas). Usado no caminho SEQUENCIAL das casas de feed
    newest-first (Bet365): o modelo emite em ordem natural de leitura; a planilha exige
    mais-antigo→mais-recente. O caminho paralelo já faz isso via
    _combine_parallel_results(reverse_rows=True)."""
    m = _bloco_tsv(text)
    if not m:
        return text
    lines = _linhas_do_bloco(m)
    header: list[str] = []
    if lines and lines[0].startswith("Data\t"):
        header = [lines[0]]
        rows = lines[1:]
    else:
        rows = lines
    rows = [r for r in rows if r.strip()]
    rows.reverse()
    novo = "```tsv\n" + "\n".join(header + rows) + "\n```"
    return text[:m.start()] + novo + text[m.end():]


def _set_tsv_rows(text: str, rows: list[str]) -> str:
    """Troca as linhas de dados do bloco ```tsv preservando header e o resto do texto.
    Espelha `_reverse_tsv_rows`, que faz o mesmo com a lista invertida.

    Sem bloco nenhum (a IA respondeu só com notas, s179) e com linhas a pôr, o bloco é
    CRIADO, com cabeçalho, antes do resto do texto. Devolver o texto intacto ali era
    jogar fora as linhas que o chamador acabou de pedir à IA, sem erro (s464)."""
    m = _bloco_tsv(text)
    if not m:
        if not rows:
            return text
        resto = (text or "").strip()
        novo = "```tsv\n" + "\n".join([_TSV_HEADER] + rows) + "\n```"
        return novo + ("\n\n" + resto if resto else "")
    linhas = _linhas_do_bloco(m)
    header = [linhas[0]] if (linhas and linhas[0].startswith("Data\t")) else []
    novo = "```tsv\n" + "\n".join(header + rows) + "\n```"
    return text[:m.start()] + novo + text[m.end():]


def _blocos_dos_codigos(texto: str, codigos: list[str]) -> str:
    """Recorta do texto-fonte só os blocos dos códigos pedidos, na ordem do texto.

    Fronteira de bloco = o mesmo marcador que `_build_chunks` usa para fatiar
    (`[Código: …]` / `=== Aposta ID`). Cada bloco fica INTEIRO — o modelo relê o
    bilhete completo, não um fragmento."""
    if "=== Aposta ID" in texto:
        blocos = re.split(r'(?=^=== Aposta ID)', texto, flags=re.MULTILINE)
    else:
        blocos = _SUPERBET_SPLIT_RE.split(texto)
    alvo = set(codigos)
    escolhidos = []
    for b in blocos:
        if not b.strip():
            continue
        if any(c in b for c in alvo):
            escolhidos.append(b.strip())
    return "\n\n".join(escolhidos)


async def _repescar_faltantes(system: list[dict], texto: str, faltantes: list[str],
                              modelo: str, instrucao_block: dict,
                              pensamento: dict | None = None) -> tuple[list[str], dict]:
    """Reprocessa SÓ os bilhetes que não voltaram, num chunk único.

    Barato por construção: manda apenas os blocos faltantes (o system, que é o caro,
    vem do cache). Qualquer erro aqui é engolido — a repescagem é uma segunda chance,
    nunca pode derrubar a extração que já deu certo."""
    tokens = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    recorte = _blocos_dos_codigos(texto, faltantes)
    if not recorte:
        return [], tokens
    conteudo = [{"type": "text", "text": recorte}, instrucao_block]
    try:
        acc = ""
        async with _client.messages.stream(
            model=modelo, max_tokens=64000, system=system,
            messages=[{"role": "user", "content": conteudo}], **(pensamento or {}),
        ) as stream:
            async for pedaco in stream.text_stream:
                acc += pedaco
            fin = await stream.get_final_message()
        u = fin.usage
        tokens["input"]       += u.input_tokens
        tokens["output"]      += u.output_tokens
        tokens["cache_read"]  += getattr(u, "cache_read_input_tokens", 0)
        tokens["cache_write"] += getattr(u, "cache_creation_input_tokens", 0)
        return _extract_tsv_rows(acc), tokens
    except Exception as e:
        logger.error("repescagem falhou: %s", e)
        return [], tokens


# Marcador de bilhete SEM id (bet365 cujo detalhe não chegou). Onde ele aparece, uma
# linha com a 11ª coluna vazia é LEGÍTIMA e a reconciliação abaixo não pode tocá-la.
_MARCADOR_VAZIO_RE = re.compile(r"(?m)^\[Código:\s*\]")


def _corrigir_codigos_fantasma(resultado: str, texto: str | None,
                               tem_imagem: bool) -> tuple[str, dict]:
    """O código que a IA escreveu existe no texto do robô? Se não existe, é inventado.

    O `codigo_bilhete` entra na assinatura (`_assinatura`), então UM caractere trocado
    não é um erro de digitação: é um bilhete NOVO para o sistema. E quem escreve essa
    coluna é a IA, copiando o `[Código: …]` do bloco — a única coluna de identidade que
    nunca teve extração determinística, ao contrário da stake (`corrigir_stake_tsv`) e
    da 12ª (`anexar_sistema_tsv`).

    Medido na s356 com `bloco_visto`/`sombra_rotulos`, que guardam o código que o robô
    REALMENTE emitiu: 20 códigos inventados em 9.475 bilhetes (0,21%). Na bet365 a letra
    final real é só `I`, `W` ou `F`, e a troca é quase sempre `F ↔ I` — foi assim que
    `TQ8770485441I` (resolvido L) virou também `TQ8770485441W`, aberto para sempre, com
    o robô tendo mandado `…I` nas seis capturas.

    O estrago tem duas metades, e a segunda é a que produz o par no MESMO lote: com o
    código falso na 11ª coluna, `conferir_cobertura` acha que o bilhete verdadeiro não
    voltou, repesca, e a linha repescada entra AO LADO da inventada. Daí 21 dos 22 pares
    da bet365 terem nascido no mesmo segundo.

    Duas saídas, as mesmas da reconciliação de órfãs e pela mesma prova (`checar_fidelidade`,
    sem IA, microssegundos):

    1. **Adoção** — o código falso é trocado pelo de um bloco ainda LIVRE de que a linha
       é fiel, só quando o par é único nos dois sentidos. Não há snap por semelhança de
       string aqui, e é de propósito: o código da bet365 é sequencial (`…381I`/`…382I`),
       e semelhança trocaria um código válido pelo do bilhete vizinho — a mesma razão do
       `_ID_MINLEN` no `corrigir_codigos_tsv`.
    2. **Esvaziamento** — sem par único, a 11ª coluna vai a vazio e a linha vira órfã.
       Órfã tem três travas depois desta (`_reconciliar_orfas`, Migração B do UPSERT,
       adoção por recaptura); código inventado não tem nenhuma, e garante linha nova.

    NO-OP integral quando o lote tem IMAGEM: ali o código vem do print, legitimamente
    fora do texto, e é o `codigo_ocr` que trata a procedência (s338). Também no-op em
    casa sem marcador, onde não há gabarito nenhum.
    """
    vazio = {"fantasmas": 0, "adotados": 0, "esvaziados": 0, "exemplos": []}
    if not texto or tem_imagem:
        return resultado, vazio
    esperados = codigos_do_texto(texto)
    if not esperados:
        return resultado, vazio

    linhas = _extract_tsv_rows(resultado)
    reais = set(esperados)
    fantasmas = [i for i, l in enumerate(linhas)
                 if len(l.split("\t")) > 10 and l.split("\t")[10].strip()
                 and l.split("\t")[10].strip() not in reais]
    if not fantasmas:
        return resultado, vazio

    vistos = {l.split("\t")[10].strip() for l in linhas
              if len(l.split("\t")) > 10 and l.split("\t")[10].strip()}
    livres = [c for c in esperados if c not in vistos]
    blocos = _blocos_por_codigo(texto)

    cand: dict[int, list[str]] = {}
    for i in fantasmas:
        desc = linhas[i].split("\t")[6].strip()
        cand[i] = [c for c in livres
                   if blocos.get(c) and not checar_fidelidade(desc, blocos[c])] if desc else []

    adotados, esvaziados, exemplos = 0, 0, []
    for i in fantasmas:
        celulas = linhas[i].split("\t")
        falso = celulas[10].strip()
        cs = cand[i]
        # o bloco só é adotado quando serve a ESTA linha e a nenhuma outra fantasma
        if len(cs) == 1 and sum(1 for outros in cand.values() if cs[0] in outros) == 1:
            celulas[10] = cs[0]
            livres.remove(cs[0])
            adotados += 1
            if len(exemplos) < 5:
                exemplos.append({"ia": falso, "bloco": cs[0], "acao": "adotado"})
        else:
            celulas[10] = ""
            esvaziados += 1
            if len(exemplos) < 5:
                exemplos.append({"ia": falso, "bloco": "", "acao": "esvaziado"})
        linhas[i] = "\t".join(celulas)

    resultado = _set_tsv_rows(resultado, linhas)
    return resultado, {"fantasmas": len(fantasmas), "adotados": adotados,
                       "esvaziados": esvaziados, "exemplos": exemplos}


def _reconciliar_orfas(resultado: str, texto: str | None) -> tuple[str, dict]:
    """A linha que voltou SEM código: devolve o dono a ela, ou descarta a cópia.

    `conferir_cobertura` cobra QUANTIDADE por código — ela não sabe que o bilhete
    "faltante" pode estar ali, como uma linha que perdeu a 11ª coluna. E a repescagem
    só ACRESCENTA (`_extract_tsv_rows(resultado) + novas`); ninguém removia a órfã. Os
    dois desfechos deixavam linha sem código:

      · repescagem funciona → DUAS linhas do mesmo bilhete no mesmo lote;
      · repescagem falha    → a órfã fica, e sem código ela nunca dedupa: quando o
                              bilhete liquida, entra linha NOVA e a velha fica `aberta`
                              para sempre (s327, a múltipla do Falkirk na Betnacional).

    Duas operações, ambas conservadoras:

    1. **Adoção** — a órfã recebe o código do bloco faltante com que ela é fiel
       (`checar_fidelidade`: todo nome próprio e todo decimal da descrição existem
       naquele bloco). Só quando o par é único NOS DOIS SENTIDOS: a órfã casa com um
       único bloco livre, e aquele bloco casa com uma única órfã. Ambíguo não vira chute.
    2. **Descarte** — sobrando órfã depois disso, e não havendo mais nenhum bilhete do
       texto sem linha própria, ela é cópia de alguém que já tem a sua. Sai.

    NO-OP integral onde a coluna 11 vazia é normal: casa sem marcador (prints, texto
    colado à mão) e texto que traga QUALQUER `[Código: ]` vazio.
    """
    vazio = {"orfas": 0, "orfas_adotadas": 0, "orfas_descartadas": 0}
    if not texto:
        return resultado, vazio
    esperados = codigos_do_texto(texto)
    if not esperados or _MARCADOR_VAZIO_RE.search(texto):
        return resultado, vazio

    linhas = _extract_tsv_rows(resultado)
    orfas = [i for i, l in enumerate(linhas)
             if len(l.split("\t")) > 10 and not l.split("\t")[10].strip()]
    if not orfas:
        return resultado, vazio

    vistos = codigos_do_tsv(resultado)
    livres = [c for c in esperados if c not in vistos]
    blocos = _blocos_por_codigo(texto)

    # 1) Adoção — candidatos por órfã, e só o par 1-a-1 é aceito.
    cand: dict[int, list[str]] = {}
    for i in orfas:
        desc = linhas[i].split("\t")[6].strip()
        cand[i] = [c for c in livres
                   if blocos.get(c) and not checar_fidelidade(desc, blocos[c])] if desc else []
    adotadas = 0
    for i, cs in cand.items():
        if len(cs) != 1:
            continue
        cod = cs[0]
        if sum(1 for outros in cand.values() if cod in outros) != 1:
            continue                      # o bloco serve a mais de uma órfã: ambíguo
        celulas = linhas[i].split("\t")
        celulas[10] = cod
        linhas[i] = "\t".join(celulas)
        livres.remove(cod)
        adotadas += 1

    # 2) Descarte — a órfã que sobrou é cópia de alguém que já tem a sua linha.
    #
    # Dois critérios, e o segundo nasceu de um fantasma real (s356, a múltipla do
    # Lankshear na bet365, id 265429): o primeiro exige que NENHUM bilhete do texto
    # tenha ficado sem linha, e num lote grande quase sempre sobra algum código livre —
    # basta um para a órfã atravessar as duas portas e ficar `aberta` para sempre.
    #
    # O segundo julga a órfã por si: ela é fiel a UM único bloco do texto (entre todos,
    # não só os livres) e aquele bloco JÁ tem linha própria, com código. Então ela é a
    # segunda leitura do mesmo bilhete, e sai. Fiel a mais de um bloco não decide nada —
    # é o caso de dois bilhetes de conteúdo idêntico, onde descartar apagaria aposta real.
    descartadas = 0
    sobrando = {i for i in orfas if not linhas[i].split("\t")[10].strip()}
    if sobrando and not livres:
        copias = set(sobrando)
    else:
        com_linha = {l.split("\t")[10].strip() for l in linhas
                     if len(l.split("\t")) > 10 and l.split("\t")[10].strip()}
        copias = set()
        for i in sobrando:
            desc = linhas[i].split("\t")[6].strip()
            if not desc:
                continue
            fieis = [c for c, b in blocos.items() if b and not checar_fidelidade(desc, b)]
            if len(fieis) == 1 and fieis[0] in com_linha:
                copias.add(i)
    if copias:
        linhas = [l for j, l in enumerate(linhas) if j not in copias]
        descartadas = len(copias)

    if adotadas or descartadas:
        resultado = _set_tsv_rows(resultado, linhas)
    return resultado, {"orfas": len(orfas), "orfas_adotadas": adotadas,
                       "orfas_descartadas": descartadas}


async def _garantir_cobertura(system: list[dict], resultado: str, texto: str | None,
                              modelo: str, instrucao_block: dict | None,
                              reverse_rows: bool, pensamento: dict | None = None
                              ) -> tuple[str, dict, dict]:
    """Confere se todo bilhete do texto-fonte virou linha; repesca o que faltou.

    Sessão 179: um chunk que responde SEM o bloco ```tsv contribui com zero linhas e
    `chunks_falhos` (que só conta exceção) não acusa — 39 de 61 bilhetes da Superbet
    sumiram e a tela disse "✓ 22 novo(s)". Aqui a perda é detectada pelo gabarito de
    códigos (determinístico, vem do DOM) e corrigida com uma segunda chamada só do que
    faltou. O que ainda assim não voltar sobe como aviso ALTO para o operador.

    Casa sem marcador de código (Bet365, prints) → `esperados` = 0 → no-op integral.
    Retorna (resultado, cobertura, tokens_extras).
    """
    tokens = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    cobertura = conferir_cobertura(resultado, texto)
    faltantes = cobertura["faltantes"]

    def _fechar(res: str, cob: dict, faltavam: list[str],
                repescou: bool = False) -> tuple[str, dict, dict]:
        """Reconcilia as órfãs e recalcula a cobertura DEPOIS delas.

        Roda em todos os caminhos de saída, inclusive quando não houve repescagem: o
        bilhete "faltante" pode já estar ali como linha sem a 11ª coluna, e é
        justamente esse desfecho que deixava fantasma no banco.
        """
        res, orfas = _reconciliar_orfas(res, texto)
        mexeu = orfas["orfas_adotadas"] or orfas["orfas_descartadas"]
        if mexeu:
            cob = conferir_cobertura(res, texto)
            logger.info("cobertura: %d órfã(s) adotada(s) · %d descartada(s)",
                        orfas["orfas_adotadas"], orfas["orfas_descartadas"])
        # Reordena pela posição no texto-fonte, mas SÓ quando toda linha tem código
        # conhecido (caso das casas com marcador). Se alguma linha não tem, mantém a
        # ordem de chegada e deixa as repescadas no fim — nunca embaralha o que já
        # estava certo. Depois da adoção, porque é ela que dá código à órfã.
        #
        # Só quando ESTE passo mexeu no TSV: sem linha nova nem órfã reconciliada, a
        # ordem que chegou é a que o combine montou, e reordená-la aqui seria mudar
        # calado o que o resto do sistema lê como ordem de envio.
        if repescou or mexeu:
            ordem = {c: i for i, c in enumerate(codigos_do_texto(texto))}
            def _pos(linha: str):
                parts = linha.split("\t")
                return ordem.get(parts[10].strip()) if len(parts) > 10 else None
            linhas = _extract_tsv_rows(res)
            if linhas and all(_pos(l) is not None for l in linhas):
                linhas.sort(key=lambda l: -_pos(l) if reverse_rows else _pos(l))
                res = _set_tsv_rows(res, linhas)
        return res, {**cob, "recuperados": len(faltavam) - len(cob["faltantes"]), **orfas}, tokens

    if not faltantes or not texto or instrucao_block is None:
        return _fechar(resultado, cobertura, faltantes)

    logger.warning("cobertura: %d de %d bilhete(s) não voltaram — repescando: %s",
                   len(faltantes), cobertura["esperados"], ", ".join(faltantes[:10]))
    novas, tokens = await _repescar_faltantes(system, texto, faltantes, modelo, instrucao_block,
                                              pensamento)
    if not novas:
        return _fechar(resultado, cobertura, faltantes)

    # Ordem: o texto-fonte vem newest-first e a planilha exige oldest→newest — a mesma
    # inversão que o combine já aplicou às linhas originais.
    if reverse_rows:
        novas = list(reversed(novas))
    todas = _extract_tsv_rows(resultado) + novas
    resultado = _set_tsv_rows(resultado, todas)
    # s464: a contagem do log vem do que ENTROU no resultado, não do que a IA devolveu.
    # Foi o "1 linha(s) repescada(s)" com o bloco final vazio que escondeu a Vavada.
    entraram = len(_extract_tsv_rows(resultado))
    if entraram != len(todas):
        logger.error("cobertura: %d linha(s) repescada(s) e só %d de %d chegaram ao resultado: "
                     "linha perdida na montagem do bloco tsv", len(novas), entraram, len(todas))
    logger.info("cobertura: %d linha(s) repescada(s)", len(novas))
    return _fechar(resultado, conferir_cobertura(resultado, texto), faltantes, repescou=True)


# ── Fidelidade: a linha pertence ao bilhete dela? (s302) ──────────────────────
# A cobertura acima cobra QUANTIDADE — todo bilhete virou linha. Esta cobra
# PROCEDÊNCIA: a linha do código X foi escrita a partir do bloco do código X?
#
# O caso que abriu a regra (Betfair O/…/0001941): o bloco dizia `Norwich x Burnley ·
# Mais/Menos de 3,5 Cartões` e a linha saiu `Matthew Dennant [Norwich v Burnley]`,
# Dardos, ML — a seleção do bilhete VIZINHO no mesmo chunk. Cobertura: 65 de 65, verde.
# `checar_descricao`: verde (a forma é impecável). O defeito só aparece comparando a
# linha com o texto que a gerou, que é o que `checar_fidelidade` faz.
#
# A REPESCAGEM É A CORREÇÃO, não só o aviso: o bloco suspeito volta ao modelo SOZINHO
# (`_repescar_faltantes` recorta só os códigos pedidos), e bilhete sem vizinho no chunk
# não tem de quem copiar. Medido na sombra: das 3 leituras do 0001941 na mesma extração,
# 2 saíram certas — a IA acerta quando relê, e o que faltava era alguém perguntar de novo.
#
# CONSERVADORA POR DESENHO: a linha nova só entra se ela PASSAR no gate. Nunca troca
# uma linha que passa por outra que passa (isso seria trocar estilo por estilo, o ruído
# que o congelamento do UPSERT existe para barrar) e nunca troca certo por errado.


def _blocos_por_codigo(texto: str) -> dict[str, str]:
    """Mapa código → bloco cru, pela MESMA fronteira que o chunker usa para fatiar.

    Casa sem marcador `[Código: …]` devolve {} → todo o gate vira no-op. É o
    comportamento certo: sem código não há como saber qual bloco gerou qual linha, e
    suspeitar no escuro custaria repescagem paga em cima de bilhete correto.
    """
    if not texto:
        return {}
    blocos: dict[str, str] = {}
    for b in _SUPERBET_SPLIT_RE.split(texto):
        if not b.strip():
            continue
        m = _SUPERBET_ID_RE.search(b)
        if m:
            blocos.setdefault(m.group(1).strip(), b)
    return blocos


def _linhas_infieis(resultado: str, blocos: dict[str, str]) -> dict[str, list]:
    """Códigos cuja linha não bate com o próprio bloco → {código: [Problema, …]}."""
    suspeitos: dict[str, list] = {}
    for linha in _extract_tsv_rows(resultado):
        celulas = linha.split("\t")
        if len(celulas) <= 10:
            continue
        codigo = celulas[10].strip()
        bruto = blocos.get(codigo)
        if not codigo or bruto is None:
            continue
        probs = checar_fidelidade(celulas[6].strip(), bruto)
        if probs:
            suspeitos[codigo] = probs
    return suspeitos


async def _garantir_fidelidade(system: list[dict], resultado: str, texto: str | None,
                               modelo: str, instrucao_block: dict | None,
                               pensamento: dict | None = None) -> tuple[str, dict, dict]:
    """Repesca a linha que não pertence ao próprio bilhete. Retorna
    (resultado, fidelidade, tokens_extras).

    `fidelidade` = {suspeitas, corrigidas, restantes, exemplos} — vai no `done` do
    stream para o rail mostrar o que sobrou sem que o operador tenha de conferir à mão.
    """
    tokens = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    vazio = {"suspeitas": 0, "corrigidas": 0, "restantes": 0, "exemplos": []}
    if not texto or instrucao_block is None:
        return resultado, vazio, tokens

    blocos = _blocos_por_codigo(texto)
    if not blocos:
        return resultado, vazio, tokens

    suspeitos = _linhas_infieis(resultado, blocos)
    if not suspeitos:
        return resultado, vazio, tokens

    logger.warning("fidelidade: %d linha(s) não batem com o próprio bloco — repescando: %s",
                   len(suspeitos), ", ".join(list(suspeitos)[:10]))
    novas, tokens = await _repescar_faltantes(system, texto, list(suspeitos), modelo,
                                              instrucao_block, pensamento)

    # Indexa a repescagem por código e troca SÓ o que passa a valer.
    nova_por_codigo: dict[str, str] = {}
    for linha in novas:
        celulas = linha.split("\t")
        if len(celulas) <= 10:
            continue
        cod = celulas[10].strip()
        if cod in suspeitos and not checar_fidelidade(celulas[6].strip(), blocos[cod]):
            nova_por_codigo.setdefault(cod, linha)

    if nova_por_codigo:
        trocadas = []
        for linha in _extract_tsv_rows(resultado):
            celulas = linha.split("\t")
            cod = celulas[10].strip() if len(celulas) > 10 else ""
            trocadas.append(nova_por_codigo.get(cod, linha))
        resultado = _set_tsv_rows(resultado, trocadas)

    restantes = {c: p for c, p in suspeitos.items() if c not in nova_por_codigo}
    fidelidade = {
        "suspeitas": len(suspeitos),
        "corrigidas": len(nova_por_codigo),
        "restantes": len(restantes),
        "exemplos": [{"codigo": c, "problemas": [x.msg for x in p]}
                     for c, p in list(restantes.items())[:5]],
    }
    logger.info("fidelidade: %d corrigida(s) na repescagem · %d ainda suspeita(s)",
                len(nova_por_codigo), len(restantes))
    return resultado, fidelidade, tokens


def _apply_betfair_dates(tsv: str, date_map: dict) -> str:
    """Preenche a coluna Data (col 0) de cada linha pelo Código = ID `O/…` (data de
    liquidação do extrato, `date_map`). Perda (que não gera linha no extrato) → interpola
    pela data do bilhete de ID mais próximo (a lista é sequencial por ID). Determinístico;
    substitui o join que o modelo fazia lendo o CSV. Opera dentro do bloco ```tsv."""
    if not date_map:
        return tsv
    m = _bloco_tsv(tsv)
    if not m:
        return tsv
    linhas = _linhas_do_bloco(m)
    header = [linhas[0]] if (linhas and linhas[0].startswith("Data\t")) else []
    corpo = linhas[len(header):]
    rows = [ln.split('\t') for ln in corpo if ln.strip()]

    def _idnum(cells):
        cod = cells[10] if len(cells) > 10 else ""
        mm = re.search(r'O/\d+/(\d+)', cod)
        return int(mm.group(1)) if mm else None

    # 1) data AUTORITATIVA do extrato pelo ID (sobrescreve o que o modelo tenha posto);
    #    marca as demais (perdas, sem linha no extrato) p/ interpolar.
    conhecidos: list[tuple] = []   # (idnum, data) das que casaram no extrato
    faltantes: list = []           # cells sem match (perdas)
    for cells in rows:
        cod = cells[10].strip() if len(cells) > 10 else ""
        if cod in date_map:
            cells[0] = date_map[cod]
            idn = _idnum(cells)
            if idn is not None:
                conhecidos.append((idn, date_map[cod]))
        else:
            faltantes.append(cells)
    # 2) perdas → data do bilhete de ID mais próximo entre os que casaram (sempre
    #    recalculada, nunca confia na data que o modelo eventualmente escreveu).
    if conhecidos:
        for cells in faltantes:
            idn = _idnum(cells)
            if idn is None:
                continue
            cells[0] = min(conhecidos, key=lambda kv: abs(kv[0] - idn))[1]

    novas = ["\t".join(c) for c in rows]
    bloco = "```tsv\n" + "\n".join(header + novas) + "\n```"
    return tsv[:m.start()] + bloco + tsv[m.end():]


def _combine_parallel_results(results: list[tuple[int, str, dict]], reverse_rows: bool = False) -> tuple[str, dict, list[int]]:
    all_rows: list[str] = []
    total_tokens = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    notes: list[str] = []

    for idx, text, tokens in results:
        for k in total_tokens:
            total_tokens[k] += tokens.get(k, 0)
        all_rows.extend(_extract_tsv_rows(text))
        m = re.search(r'## Notas Críticas\n(.*?)(?=\n##|\Z)', text, re.DOTALL)
        if m:
            nota = m.group(1).strip()
            if nota and nota.lower() != "nenhuma":
                notes.append(f"[Chunk {idx + 1}] {nota}")

    # Inversão no nível de LINHA (Superbet texto): o modelo emitiu em ordem de captura
    # (newest-first); a planilha exige oldest→newest. Reverter aqui — ANTES da detecção
    # de scroll — garante que os índices sinalizados batam com a ordem final salva.
    if reverse_rows:
        all_rows.reverse()

    # Detecta suspeitos de sobreposição de scroll (linhas adjacentes, mesma chave invariante)
    # NÃO remove — apenas sinaliza os índices para o frontend mostrar badge azul
    def _scroll_key(row_str: str):
        parts = row_str.split('\t')
        if len(parts) < 9:
            return None
        # Código (11ª coluna) presente e não-vazio → identidade única do bilhete: NUNCA é
        # sobreposição de scroll. Espelha a regra de dedup do banco (código diferente →
        # bilhetes distintos, sempre INSERT). Sem isto, dois bilhetes reais de conteúdo
        # idêntico mas IDs diferentes (ex.: duas apostas iguais feitas com 1 min de
        # diferença na Superbet) eram falsamente marcados como duplicata de scroll.
        codigo = parts[10].strip() if len(parts) > 10 else ""
        if codigo:
            return ("COD", codigo)
        # Sem ID visível (ex.: Bet365): heurística por conteúdo. Normaliza odd para 2
        # casas decimais para absorver diferenças de precisão entre chunks (ex: um chunk lê
        # "1,83" e outro calcula "1,8331168..." — mesma aposta, string diferente).
        try:
            odd_norm = round(float(parts[8].replace(',', '.')), 2)
        except (ValueError, IndexError):
            odd_norm = parts[8]
        return (parts[0], parts[3], parts[4], parts[7], odd_norm)  # data, casa, parceiro, stake, odd(normalizado)

    scroll_overlap_indices: list[int] = []
    prev_key = None
    for i, row in enumerate(all_rows):
        k = _scroll_key(row)
        if k is not None and k == prev_key:
            scroll_overlap_indices.append(i)
        prev_key = k

    if scroll_overlap_indices:
        notes.insert(0,
            f"⚠️ {len(scroll_overlap_indices)} aposta(s) com suspeita de sobreposição de scroll "
            "sinalizadas com badge azul na grade — verifique e delete se necessário."
        )

    tsv_block = f"```tsv\n{_TSV_HEADER}\n" + "\n".join(all_rows) + "\n```"
    notes_section = "\n\n## Notas Críticas\n" + ("\n".join(notes) if notes else "Nenhuma")
    return tsv_block + notes_section, total_tokens, scroll_overlap_indices


# ── Stream functions ──────────────────────────────────────────────────────────

_TK_CHAVES = ("input", "output", "cache_read", "cache_write")


async def _registrar_uso_interrompido(dono: str, casa: str, modelo: str, chamadas: int,
                                      n_itens: int, caminho: str | None, rotulo: str, *,
                                      partes=(), tarefas=(), fila: asyncio.Queue | None = None):
    """Registra o uso de uma extração que saiu SEM chegar ao `done` (D50, s465).

    Chamada pelo `finally` dos dois caminhos, em segundo plano (`_fire`): o gerador já foi
    cancelado e não pode esperar nada. Soma o que já tinha voltado (`partes`), ESPERA as
    tarefas de pedaço que ainda estavam em voo (no paralelo elas não são canceladas junto
    com o gerador, então seguem gastando) e soma o que elas puseram na `fila`.

    O que NÃO entra, por não haver número: a chamada cortada no meio (o sequencial cancela a
    sua; a repescagem em curso morre com o gerador). A API não devolve o uso de um stream
    interrompido, e estimar seria inventar o custo.
    """
    if tarefas:
        await asyncio.gather(*tarefas, return_exceptions=True)
    lotes = list(partes)
    if fila is not None:
        while not fila.empty():
            lotes.append(fila.get_nowait()[2])   # (idx, texto, tokens, erro)
    soma = dict.fromkeys(_TK_CHAVES, 0)
    for tk in lotes:
        for k in soma:
            soma[k] += (tk or {}).get(k, 0)
    logger.warning("%s: extração saiu sem o done (cliente fechou ou erro); uso registrado "
                   "assim mesmo: %s", rotulo, soma)
    if any(soma.values()):
        await registrar_uso(dono, casa, modelo, chamadas, n_itens, soma, caminho=caminho)


async def _stream_sequential(system: list[dict], content: list[dict], modelo: str, xls_skipped: int, texto: str | None = None,
                             dono: str = "", casa: str = "", n_itens: int = 0, reverse_rows: bool = False,
                             betfair_dates: dict | None = None, codigo_ocr: bool = False,
                             fora_corte: int = 0, caminho: str | None = None,
                             pensamento: dict | None = None, parceiro: str = ""):
    t_start = time.perf_counter()
    # D50 (s465): ver a nota no `_stream_parallel`. Aqui a chamada em voo é cancelada pelo
    # próprio laço; o `finally` registra as partes que já tinham voltado.
    registrado = False
    total_tokens = dict.fromkeys(_TK_CHAVES, 0)
    part = 0
    try:
        accumulated = ""
        messages = [{"role": "user", "content": content}]

        while True:
            part += 1
            t_chunk = time.perf_counter()
            if part > 1:
                yield f"data: {json.dumps({'continuation': part})}\n\n"
                messages = [
                    {"role": "user", "content": content},
                    {"role": "assistant", "content": accumulated},
                    {"role": "user", "content": "Continue a extração de onde parou."},
                ]

            q: asyncio.Queue = asyncio.Queue()
            _msgs = messages

            async def _call(_m=_msgs):
                emitted = False   # uma vez que um token foi enviado, não dá pra re-tentar sem duplicar
                attempt = 0
                while True:
                    try:
                        async with _client.messages.stream(
                            model=modelo, max_tokens=64000,
                            system=system, messages=_m, **(pensamento or {}),
                        ) as stream:
                            async for chunk in stream.text_stream:
                                emitted = True
                                await q.put(("t", chunk))
                            fin = await stream.get_final_message()
                        await q.put(("done", fin))
                        return
                    except Exception as e:
                        if _is_retryable(e) and not emitted and attempt < _RETRY_MAX:
                            attempt += 1
                            await asyncio.sleep(_RETRY_BASE * (2 ** (attempt - 1)))
                            continue
                        await q.put(("err", e))
                        return

            task = asyncio.create_task(_call())
            msg = None
            try:
                while True:
                    try:
                        kind, val = await asyncio.wait_for(q.get(), timeout=20)
                    except asyncio.TimeoutError:
                        yield f"data: {json.dumps({'keepalive': True})}\n\n"
                        continue
                    if kind == "t":
                        accumulated += val
                        yield f"data: {json.dumps({'t': val})}\n\n"
                    elif kind == "done":
                        msg = val
                        break
                    else:
                        raise val
            finally:
                if not task.done():
                    task.cancel()
                    try:
                        await task
                    except (asyncio.CancelledError, Exception):
                        pass
                else:
                    await task

            u = msg.usage
            total_tokens["input"]       += u.input_tokens
            total_tokens["output"]      += u.output_tokens
            total_tokens["cache_read"]  += getattr(u, "cache_read_input_tokens", 0)
            total_tokens["cache_write"] += getattr(u, "cache_creation_input_tokens", 0)
            logger.info("seq chunk %d: %.1fs | in=%d out=%d cache_read=%d stop=%s",
                        part, time.perf_counter() - t_chunk,
                        u.input_tokens, u.output_tokens,
                        getattr(u, "cache_read_input_tokens", 0), msg.stop_reason)

            if msg.stop_reason != "max_tokens":
                break

        logger.info("seq total: %.1fs | parts=%d | out=%d",
                    time.perf_counter() - t_start, part, total_tokens["output"])
        # Para a sombra de números (s407): o titular ANTES de qualquer fiscal e o custo
        # só da leitura principal, sem a repescagem que a sombra não faz.
        titular_bruto, tk_base = accumulated, dict(total_tokens)
        # O leitor (s417): antes de tudo, cada campo no seu tipo. Antes da cobertura de
        # propósito: a linha recusada vira código faltante, e a repescagem a pede de novo.
        accumulated, leitor = await _leitor(accumulated, texto, dono, casa, "seq",
                                            parceiro=parceiro)
        # Correção determinística do ID contra o texto colado (o ID é a identidade;
        # a IA não copia números de 18 dígitos com fidelidade). No-op sem texto.
        accumulated, id_fix = corrigir_codigos_tsv(accumulated, texto)
        if id_fix["corrigidos"] or id_fix["incertos"]:
            logger.info("seq id-fix: corrigidos=%d incertos=%d", id_fix["corrigidos"], id_fix["incertos"])
        # Feed newest-first (Bet365) num único chunk: inverte as linhas p/ oldest→newest,
        # espelhando o que o paralelo faz. O modelo emitiu em ordem natural de leitura.
        if reverse_rows:
            accumulated = _reverse_tsv_rows(accumulated)
        # Cobertura: todo bilhete do texto virou linha? Roda DEPOIS da inversão para as
        # linhas repescadas entrarem na mesma ordem final.
        # Código determinístico (s356): a 11ª coluna tem de ser um código que EXISTE no
        # texto do robô. Roda ANTES da cobertura de propósito — código inventado faz o
        # bilhete verdadeiro parecer faltante, e a repescagem então entrega a segunda
        # linha do par no mesmo lote.
        accumulated, cod_fix = _corrigir_codigos_fantasma(accumulated, texto, codigo_ocr)
        if cod_fix["fantasmas"]:
            logger.warning("seq código: %d código(s) que não existem no texto do robô — "
                           "%d adotado(s) do bloco, %d esvaziado(s): %s",
                           cod_fix["fantasmas"], cod_fix["adotados"],
                           cod_fix["esvaziados"], cod_fix["exemplos"])
        accumulated, cobertura, tk_extra = await _garantir_cobertura(
            system, accumulated, texto, modelo, content[-1] if content else None, reverse_rows,
            pensamento)
        for k in total_tokens:
            total_tokens[k] += tk_extra.get(k, 0)
        # Fidelidade: a linha do código X saiu do bloco do código X? Roda DEPOIS da
        # cobertura porque a repescagem de lá acrescenta linhas — que também precisam
        # passar por aqui.
        accumulated, fidelidade, tk_fid = await _garantir_fidelidade(
            system, accumulated, texto, modelo, content[-1] if content else None, pensamento)
        for k in total_tokens:
            total_tokens[k] += tk_fid.get(k, 0)
        # Betfair: preenche a Data pelo ID (join com o extrato, feito no código).
        if betfair_dates:
            accumulated = _apply_betfair_dates(accumulated, betfair_dates)
        # Stake determinística (s311): a coluna 8 vem do bloco daquele código, não da IA.
        # Mesma posição da 12ª coluna e pelo mesmo motivo — depois da cobertura e da
        # fidelidade, para que linha nascida numa repescagem também passe por aqui.
        # O leitor de novo, sobre o que a cobertura e a fidelidade trouxeram: a repescagem
        # também pode pular coluna, e o conferidor abaixo só vê linha no lugar.
        accumulated, leitor2 = await _leitor(accumulated, texto, dono, casa, "seq pós-repesca",
                                      final=True, parceiro=parceiro)
        # s423: a linha que a passada final ainda recusa sai do lote; ela tem de
        # aparecer na tela como faltante (o "REPROCESSE"), nunca sumir em silêncio.
        if leitor2["recusadas"] and texto:
            cobertura = {**cobertura,
                         "faltantes": conferir_cobertura(accumulated, texto)["faltantes"]}
        leitor = {k: leitor[k] + leitor2[k] for k in ("realinhadas", "recusadas")} | {
            "exemplos": leitor["exemplos"] + leitor2["exemplos"]}
        accumulated, stake_fix = corrigir_stake_tsv(accumulated, texto)
        if stake_fix["stakes"]:
            logger.warning("seq stake: %d linha(s) com stake do bilhete errado — corrigidas "
                           "pelo bloco cru: %s", stake_fix["stakes"], stake_fix["exemplos"])
        if stake_fix["financeiro"]:
            logger.warning("seq financeiro: %d linha(s) com odd/resultado que o RETORNO do "
                           "bloco desmente — corrigidas: %s",
                           stake_fix["financeiro"], stake_fix["exemplos_fin"])
        # Data da múltipla que perdeu cedo (s405, `MASTER_OUTPUT §4.0.1`): depois da stake,
        # porque o resultado final pode ter sido corrigido lá.
        accumulated, data_fix = corrigir_data_tsv(accumulated, texto)
        if data_fix["datas"]:
            logger.warning("seq data: %d múltipla(s) perdida(s) datada(s) pela perna perdida: %s",
                           data_fix["datas"], data_fix["exemplos"])
        # 12ª coluna (estrutura de SISTEMA) — determinística, lida do texto do robô e casada
        # pelo código. POR ÚLTIMO de propósito: depois da repesca de cobertura e da inversão,
        # senão linha nascida ali ficaria sem a coluna, em silêncio.
        accumulated, sis_fix = anexar_sistema_tsv(accumulated, texto)
        if sis_fix["sistemas"]:
            logger.info("seq sistema: %d linha(s) marcada(s) como sistema", sis_fix["sistemas"])
        _fire(registrar_uso(dono, casa, modelo, part, n_itens, total_tokens, caminho=caminho))
        registrado = True
        # Fase 0 do tradutor (modo sombra): guarda bruto×decisão para o mapa se
        # escrever sozinho. Vem DEPOIS de `anexar_sistema_tsv` porque o corpo de
        # treino tem de ser o TSV FINAL — o mesmo que foi para o banco, não um
        # intermediário. Fire-and-forget, igual ao uso: observar não pode custar
        # a extração de ninguém.
        _fire(_sombra_e_semente(dono, casa, texto, accumulated))
        # Memória da barreira de recaptura — ver `_barreira_lembrar`.
        _fire(_barreira_lembrar(dono, casa, texto))
        # Sombra de MODELO: o candidato lê o MESMO content, com o MESMO system.
        if _sombra_vale_agora():
            _fire(_sombra_modelo(dono, casa, system, [content], texto, modelo,
                                 titular_bruto=titular_bruto, titular_final=accumulated,
                                 titular_tk=tk_base, titular_tk_total=dict(total_tokens),
                                 codigo_ocr=codigo_ocr, betfair_dates=betfair_dates,
                                 continuou=part > 1))
        yield f"data: {json.dumps({'done': True, 'resultado': accumulated, 'stop_reason': msg.stop_reason, 'modelo': modelo, 'xls_skipped': xls_skipped, 'fora_corte': fora_corte, 'tokens': total_tokens, 'id_fix': id_fix, 'cobertura': cobertura, 'fidelidade': fidelidade, 'stake_fix': stake_fix, 'cod_fix': cod_fix, 'leitor': leitor, 'codigo_ocr': codigo_ocr, 'carimbos': carimbos_do_texto(texto), 'moedas': _cambio.moedas_do_texto(texto), 'freebets': freebets_do_texto(texto)})}\n\n"
    except Exception:
        logger.exception("Erro no stream sequencial")
        yield f"data: {json.dumps({'error': 'Erro ao processar a extração. Tente novamente.'})}\n\n"
    finally:
        if not registrado:
            _fire(_registrar_uso_interrompido(dono, casa, modelo, part, n_itens, caminho, "seq",
                                              partes=[dict(total_tokens)]))


async def _stream_parallel(system: list[dict], chunks: list[list[dict]], modelo: str, xls_skipped: int, casa_key: str = "", texto: str | None = None,
                           dono: str = "", casa: str = "", n_itens: int = 0, betfair_dates: dict | None = None,
                           codigo_ocr: bool = False, fora_corte: int = 0, caminho: str | None = None,
                           pensamento: dict | None = None, parceiro: str = ""):
    n_chunks = len(chunks)
    t_start = time.perf_counter()
    sem = asyncio.Semaphore(_MAX_CONCURRENT)
    result_queue: asyncio.Queue = asyncio.Queue()
    # Escalonamento do 1º chunk (s295). Todos os chunks mandam o MESMO prompt de sistema.
    # Disparados juntos com o cache frio, todos erram e TODOS escrevem: medido, 26.456
    # tokens de `cache_write` médio nas chamadas frias, para um bloco de casa que tem
    # 5k–11k. Soltando o chunk 0 primeiro, os demais LEEM o que ele gravou — 0,1× a base
    # em vez de 2×. O sinal é o PRIMEIRO TOKEN do chunk 0: ele só sai depois do prefill,
    # que é exatamente quando a entrada de cache passa a existir (esperar o chunk 0
    # TERMINAR seria serializar a extração; esperar o prefill não é).
    cache_quente = asyncio.Event()

    async def _call_chunk(idx: int, chunk_content: list[dict]):
        """Espera o cache do chunk 0 esquentar e delega. NUNCA trava: o `wait_for` tem
        timeout e o `finally` libera o portão mesmo se o chunk 0 estourar."""
        if idx > 0:
            try:
                await asyncio.wait_for(cache_quente.wait(), timeout=_STAGGER_TIMEOUT)
            except asyncio.TimeoutError:
                logger.info("par: stagger expirou em %.0fs — soltando chunk %d assim mesmo",
                            _STAGGER_TIMEOUT, idx + 1)
        try:
            await _call_chunk_inner(idx, chunk_content)
        finally:
            if idx == 0:
                cache_quente.set()

    async def _call_chunk_inner(idx: int, chunk_content: list[dict]):
        async with sem, _ia_global():
            t0 = time.perf_counter()
            accumulated = ""
            tokens = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
            try:
                messages = [{"role": "user", "content": chunk_content}]
                while True:
                    # Retry com backoff por tentativa: acumula em buffer local e só
                    # comita em `accumulated` no sucesso (evita duplicar em re-tentativa).
                    attempt = 0
                    while True:
                        attempt_text = ""
                        try:
                            async with _client.messages.stream(
                                model=modelo, max_tokens=64000,
                                system=system, messages=messages, **(pensamento or {}),
                            ) as stream:
                                async for chunk in stream.text_stream:
                                    # 1º token do chunk 0 = prefill terminou = o cache do
                                    # prompt de sistema já existe. Libera os outros chunks.
                                    if idx == 0 and not cache_quente.is_set():
                                        cache_quente.set()
                                    attempt_text += chunk
                                fin = await stream.get_final_message()
                            break
                        except Exception as e:
                            if _is_retryable(e) and not attempt_text and attempt < _RETRY_MAX:
                                attempt += 1
                                logger.warning("par chunk %d/%d retry %d (%s)",
                                               idx + 1, n_chunks, attempt, type(e).__name__)
                                await asyncio.sleep(_RETRY_BASE * (2 ** (attempt - 1)))
                                continue
                            raise
                    accumulated += attempt_text

                    u = fin.usage
                    tokens["input"]       += u.input_tokens
                    tokens["output"]      += u.output_tokens
                    tokens["cache_read"]  += getattr(u, "cache_read_input_tokens", 0)
                    tokens["cache_write"] += getattr(u, "cache_creation_input_tokens", 0)

                    if fin.stop_reason != "max_tokens":
                        break
                    messages = [
                        {"role": "user", "content": chunk_content},
                        {"role": "assistant", "content": accumulated},
                        {"role": "user", "content": "Continue a extração de onde parou."},
                    ]

                logger.info("par chunk %d/%d: %.1fs | out=%d",
                            idx + 1, n_chunks, time.perf_counter() - t0, tokens["output"])
                await result_queue.put((idx, accumulated, tokens, None))
            except Exception as e:
                logger.error("par chunk %d/%d erro: %s", idx + 1, n_chunks, e)
                await result_queue.put((idx, "", tokens, e))

    # D50 (s465): o uso tem de ser registrado mesmo quando o gerador NÃO chega ao `done`.
    # O caso: 24/11/2026, Jaao26 na Cloudbet. O cliente fechou a conexão depois que os 5
    # pedaços já tinham voltado; o Starlette cancelou o gerador num `yield` do laço, o
    # `CancelledError` não é `Exception`, e as 5 chamadas pagas ficaram sem linha no
    # `uso_tokens`, sem log de erro e sem linha no `extracao_log`. Os pedaços são tarefas
    # próprias e seguem gastando depois do cancelamento: o registro espera por eles.
    registrado = False
    extra = dict.fromkeys(_TK_CHAVES, 0)   # repescagens de cobertura e fidelidade
    tasks: list = []
    completed = []
    try:
        tasks = [asyncio.create_task(_call_chunk(i, chunks[i])) for i in range(n_chunks)]
        chunks_falhos = 0   # chunk que falhou = bilhetes daquele pedaço NÃO extraídos (aviso visível)

        try:
            for _ in range(n_chunks):
                while True:
                    try:
                        idx, text, tokens, err = await asyncio.wait_for(result_queue.get(), timeout=20)
                        break
                    except asyncio.TimeoutError:
                        yield f"data: {json.dumps({'keepalive': True})}\n\n"
                if err:
                    logger.error("par chunk %d falhou (continuando): %s", idx + 1, err)
                    completed.append((idx, "", tokens))
                    chunks_falhos += 1
                else:
                    completed.append((idx, text, tokens))
                yield f"data: {json.dumps({'chunk_progress': idx + 1, 'of': n_chunks})}\n\n"
        except Exception:
            logger.exception("Erro no stream paralelo")
            await asyncio.gather(*tasks, return_exceptions=True)
            yield f"data: {json.dumps({'error': 'Erro ao processar a extração. Tente novamente.'})}\n\n"
            return

        await asyncio.gather(*tasks, return_exceptions=True)
        try:
            # Regras de ordenação por casa (a grade exibe o último inserido no topo →
            # p/ a bet mais nova ficar no topo, o TSV tem de ser salvo do mais ANTIGO p/ o
            # mais novo, i.e. inverter quando a entrada vem newest-first):
            # - Pinnacle XLS: texto pré-invertido pelo parser → chunk 0 = mais antigo → reverse=False
            # - Superbet PRINT: usuário cola na ordem certa → reverse=False
            # - Superbet TEXTO (scanner) e todo o resto: entrada newest-first → reverse=True
            is_xls_mode = any(
                isinstance(b, dict) and b.get("type") == "text" and "=== Aposta ID" in b.get("text", "")
                for b in chunks[0]
            )
            superbet_print = casa_key.upper() == "SUPERBET" and any(
                isinstance(b, dict) and b.get("type") == "image" for b in chunks[0]
            )
            # Casas de feed newest-first (Bet365, Superbet-texto): o modelo emite em ordem de
            # CAPTURA/leitura natural (§2 "não inverter"). A inversão p/ oldest→newest tem de
            # ser no nível de LINHA, não de chunk: com >_MAX_CHUNKS bilhetes os chunks têm 2+
            # cada e inverter só a ORDEM DOS CHUNKS embaralha em blocos (o bug de ordem que a
            # Bet365 apresentava — ex.: 6 bilhetes T1..T6 saíam T5,T6,T3,T4,T1,T2). Inverter as
            # LINHAS finais é determinístico e não depende de o modelo obedecer a instrução.
            superbet_text = casa_key.upper() == "SUPERBET" and not superbet_print
            # Betfair (texto dos bilhetes em ordem da Fonte A, newest-first) entra no reverse
            # por LINHA como a Bet365 — agora que é paralela, não dá p/ depender do modelo.
            reverse_rows_casa = casa_key.upper() in ("BET365", "BETANO", "BETFAIR") or superbet_text
            if reverse_rows_casa:
                completed.sort(key=lambda x: x[0])   # ordem de captura (idx crescente)
                resultado, total_tokens, scroll_overlap_indices = _combine_parallel_results(completed, reverse_rows=True)
            else:
                reverse_chunks = not (is_xls_mode or superbet_print)
                completed.sort(key=lambda x: x[0], reverse=reverse_chunks)
                resultado, total_tokens, scroll_overlap_indices = _combine_parallel_results(completed)
            logger.info("par total: %.1fs | chunks=%d | out=%d",
                        time.perf_counter() - t_start, n_chunks, total_tokens["output"])
            # Para a sombra de números (s407) — ver a nota no caminho sequencial.
            titular_bruto, tk_base = resultado, dict(total_tokens)
            # O leitor (s417): ver a nota no seq.
            resultado, leitor = await _leitor(resultado, texto, dono, casa, "par",
                                              parceiro=parceiro)
            # Correção determinística do ID contra o texto colado (ver nota no seq).
            resultado, id_fix = corrigir_codigos_tsv(resultado, texto)
            if id_fix["corrigidos"] or id_fix["incertos"]:
                logger.info("par id-fix: corrigidos=%d incertos=%d", id_fix["corrigidos"], id_fix["incertos"])
            # Código determinístico (s356): ver a nota no seq. Antes da cobertura pelo mesmo
            # motivo — é a repescagem que transforma um código inventado em DUAS linhas.
            resultado, cod_fix = _corrigir_codigos_fantasma(resultado, texto, codigo_ocr)
            if cod_fix["fantasmas"]:
                logger.warning("par código: %d código(s) que não existem no texto do robô — "
                               "%d adotado(s) do bloco, %d esvaziado(s): %s",
                               cod_fix["fantasmas"], cod_fix["adotados"],
                               cod_fix["esvaziados"], cod_fix["exemplos"])
            # Cobertura: chunk que responde sem o bloco ```tsv some em silêncio (o
            # `chunks_falhos` só conta exceção). Confere pelo gabarito de códigos e repesca.
            resultado, cobertura, tk_extra = await _garantir_cobertura(
                system, resultado, texto, modelo,
                chunks[0][-1] if chunks and chunks[0] else None, reverse_rows_casa, pensamento)
            for k in total_tokens:
                total_tokens[k] += tk_extra.get(k, 0)
                extra[k] += tk_extra.get(k, 0)
            # Fidelidade: a linha do código X saiu do bloco do código X? Ver a nota no seq.
            resultado, fidelidade, tk_fid = await _garantir_fidelidade(
                system, resultado, texto, modelo,
                chunks[0][-1] if chunks and chunks[0] else None, pensamento)
            for k in total_tokens:
                total_tokens[k] += tk_fid.get(k, 0)
                extra[k] += tk_fid.get(k, 0)
            if cobertura.get("recuperados") or fidelidade.get("corrigidas"):
                # A lista de linhas mudou → os índices de sobreposição de scroll não valem
                # mais. São só um badge azul de dica; descartar é seguro (e casa com código
                # nunca é marcada como sobreposição — ver `_scroll_key`).
                scroll_overlap_indices = []
            # Betfair: preenche a Data pelo ID (join com o extrato, feito no código).
            if betfair_dates:
                resultado = _apply_betfair_dates(resultado, betfair_dates)
            # Stake determinística (s311) — ver nota no caminho sequencial. Aqui é onde ela
            # mais importa: o carryover de stake nasce da vizinhança DENTRO de um chunk.
            resultado, leitor2 = await _leitor(resultado, texto, dono, casa, "par pós-repesca",
                                          final=True, parceiro=parceiro)
            # s423: a linha que a passada final ainda recusa sai do lote; ela tem de
            # aparecer na tela como faltante (o "REPROCESSE"), nunca sumir em silêncio.
            if leitor2["recusadas"] and texto:
                cobertura = {**cobertura,
                             "faltantes": conferir_cobertura(resultado, texto)["faltantes"]}
            leitor = {k: leitor[k] + leitor2[k] for k in ("realinhadas", "recusadas")} | {
                "exemplos": leitor["exemplos"] + leitor2["exemplos"]}
            resultado, stake_fix = corrigir_stake_tsv(resultado, texto)
            if stake_fix["stakes"]:
                logger.warning("par stake: %d linha(s) com stake do bilhete errado — corrigidas "
                               "pelo bloco cru: %s", stake_fix["stakes"], stake_fix["exemplos"])
            if stake_fix["financeiro"]:
                logger.warning("par financeiro: %d linha(s) com odd/resultado que o RETORNO do "
                               "bloco desmente — corrigidas: %s",
                               stake_fix["financeiro"], stake_fix["exemplos_fin"])
            # Data da múltipla que perdeu cedo (s405, `MASTER_OUTPUT §4.0.1`): depois da stake,
            # porque o resultado final pode ter sido corrigido lá.
            resultado, data_fix = corrigir_data_tsv(resultado, texto)
            if data_fix["datas"]:
                logger.warning("par data: %d múltipla(s) perdida(s) datada(s) pela perna perdida: %s",
                               data_fix["datas"], data_fix["exemplos"])
            # 12ª coluna (estrutura de SISTEMA) — ver nota no caminho sequencial.
            resultado, sis_fix = anexar_sistema_tsv(resultado, texto)
            if sis_fix["sistemas"]:
                logger.info("par sistema: %d linha(s) marcada(s) como sistema", sis_fix["sistemas"])
            _fire(registrar_uso(dono, casa, modelo, n_chunks, n_itens, total_tokens, caminho=caminho))
            registrado = True
            # Fase 0 do tradutor (modo sombra) — ver a nota no caminho sequencial.
            _fire(_sombra_e_semente(dono, casa, texto, resultado))
            # Memória da barreira de recaptura — ver `_barreira_lembrar`.
            _fire(_barreira_lembrar(dono, casa, texto))
            # Sombra de MODELO: os MESMOS chunks, com o MESMO system. Ver `_sombra_modelo`.
            if _sombra_vale_agora():
                _fire(_sombra_modelo(dono, casa, system, chunks, texto, modelo,
                                     titular_bruto=titular_bruto, titular_final=resultado,
                                     titular_tk=tk_base, titular_tk_total=dict(total_tokens),
                                     codigo_ocr=codigo_ocr, betfair_dates=betfair_dates))
            yield f"data: {json.dumps({'done': True, 'resultado': resultado, 'stop_reason': 'end_turn', 'modelo': modelo, 'xls_skipped': xls_skipped, 'fora_corte': fora_corte, 'tokens': total_tokens, 'scroll_overlap_indices': scroll_overlap_indices, 'id_fix': id_fix, 'chunks_falhos': chunks_falhos, 'cobertura': cobertura, 'fidelidade': fidelidade, 'stake_fix': stake_fix, 'cod_fix': cod_fix, 'leitor': leitor, 'codigo_ocr': codigo_ocr, 'carimbos': carimbos_do_texto(texto), 'moedas': _cambio.moedas_do_texto(texto), 'freebets': freebets_do_texto(texto)})}\n\n"
        except Exception:
            logger.exception("par-final error")
            yield f"data: {json.dumps({'error': 'Erro ao consolidar a extração. Tente novamente.'})}\n\n"
    finally:
        if not registrado:
            _fire(_registrar_uso_interrompido(
                dono, casa, modelo, n_chunks, n_itens, caminho, "par",
                partes=[tk for _, _, tk in completed] + [extra],
                tarefas=tasks, fila=result_queue))


# ── Contrato de texto de 4 campos (s386) — DESLIGADO por padrão ──────────────
#
# Só roda quando `_contrato.ligado(casa)` e o lote é SÓ texto (ver `/extrair`). Ver o
# cabeçalho de `app/contrato_texto.py` para o desenho e as garantias.
#
#   texto ─► particionar ─► cobertos ─► IA de 4 campos (prompt enxuto) ─► montar
#                 │                                                    └─ rejeitados ─┐
#                 └─ encaminhados antes da IA ───────────────────────────────────────┤
#                                                     caminho de HOJE, intacto ◄─────┘
#   linhas do contrato + linhas do caminho de hoje ─► ordem final ─► um `done` só
#
# CUSTO, completo e separável em `uso_tokens.caminho`: 'contrato4' (as chamadas de 4
# campos, com continuações) e 'atual_pos_contrato' (o caminho de hoje rodando os
# encaminhados, com a repescagem e a fidelidade dele). A sombra fica na tabela dela, com
# `contrato='contrato4'`. Tentativa que falhou antes do 1º token não devolve `usage`:
# ela é CONTADA (`tentativas`) mas não tem tokens a registrar — o mesmo limite do caminho
# de hoje.

def _evento(ev: str) -> dict | None:
    """O JSON de um evento SSE `data: {...}` (None se não for um)."""
    if not ev.startswith("data: "):
        return None
    try:
        return json.loads(ev[6:].strip())
    except ValueError:
        return None


async def _stream_contrato(texto: str, casa_key: str, casa: str, parceiro: str, modelo: str,
                           dono: str, xls_skipped: int, fora_corte: int, gerador_de_hoje):
    """Gerador SSE do contrato. `gerador_de_hoje(texto, caminho)` é o MESMO gerador que o
    `/extrair` usa desligado, aplicado só ao texto encaminhado."""
    t0 = time.perf_counter()
    zero = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    try:
        particao = _contrato.particionar(texto, casa_key)
    except Exception:
        logger.exception("contrato: particionar falhou — lote inteiro pelo caminho de hoje")
        async for ev in gerador_de_hoje(texto, "atual_pos_contrato"):
            yield ev
        return

    tk4 = dict(zero)
    chamadas = tentativas = 0
    lotes = _contrato.lotes_ia(particao, _BILHETES_POR_CHUNK)
    system4 = _contrato.build_system_enxuto(casa_key) if lotes else []
    instr = {"type": "text", "text": _contrato.INSTRUCAO.format(casa=casa)}
    respostas: list[str] = ["" for _ in lotes]
    falhos: set[int] = set()
    sem = asyncio.Semaphore(_MAX_CONCURRENT)

    async def _uma(i: int, txt: str):
        nonlocal chamadas, tentativas
        async with sem, _ia_global():
            content = [{"type": "text", "text": txt}, instr]
            messages = [{"role": "user", "content": content}]
            acc = ""
            while True:
                attempt = 0
                while True:
                    parte = ""
                    try:
                        async with _client.messages.stream(
                            model=modelo, max_tokens=64000, system=system4, messages=messages,
                        ) as stream:
                            async for pedaco in stream.text_stream:
                                parte += pedaco
                            fin = await stream.get_final_message()
                        break
                    except Exception as e:
                        if _is_retryable(e) and not parte and attempt < _RETRY_MAX:
                            attempt += 1
                            tentativas += 1
                            await asyncio.sleep(_RETRY_BASE * (2 ** (attempt - 1)))
                            continue
                        raise
                acc += parte
                chamadas += 1
                u = fin.usage
                tk4["input"] += u.input_tokens
                tk4["output"] += u.output_tokens
                tk4["cache_read"] += getattr(u, "cache_read_input_tokens", 0) or 0
                tk4["cache_write"] += getattr(u, "cache_creation_input_tokens", 0) or 0
                if fin.stop_reason != "max_tokens":
                    break
                messages = [{"role": "user", "content": content},
                            {"role": "assistant", "content": acc},
                            {"role": "user", "content": "Continue de onde parou."}]
            respostas[i] = acc

    tasks = [asyncio.create_task(_uma(i, t)) for i, t in enumerate(lotes)]
    feitas = 0
    pendentes = set(tasks)
    while pendentes:
        prontas, pendentes = await asyncio.wait(pendentes, timeout=20)
        if not prontas:
            yield f"data: {json.dumps({'keepalive': True})}\n\n"
            continue
        for t in prontas:
            feitas += 1
            if t.exception() is not None:
                falhos.add(tasks.index(t))
                logger.error("contrato: lote %d falhou (vai inteiro ao caminho de hoje): %s",
                             tasks.index(t) + 1, t.exception())
            yield f"data: {json.dumps({'chunk_progress': feitas, 'of': len(tasks)})}\n\n"

    mt = _contrato.montar(particao, "\n".join(respostas), casa, parceiro)
    if falhos:
        cods_falhos = {m.group(1) for i in falhos
                       for m in re.finditer(r"(?m)^\[Código:\s*([^\]\r\n]*?)\s*\]", lotes[i])}
        mt.atual = [(c, b, (["chamada do contrato falhou"] if c in cods_falhos else ms))
                    for c, b, ms in mt.atual]
        mt.rejeitados = [(c, b, (["chamada do contrato falhou"] if c in cods_falhos else ms))
                         for c, b, ms in mt.rejeitados]
    if lotes:
        _fire(registrar_uso(dono, casa, modelo, chamadas, len(particao.cobertos), tk4,
                            caminho="contrato4"))
        if _sombra_vale_agora():
            _fire(_sombra_modelo(dono, casa, system4, [[{"type": "text", "text": t}, instr]
                                                       for t in lotes],
                                 particao.texto_ia, modelo, contrato="contrato4",
                                 particao=particao))
    # ⚠️ A barreira de recaptura dos ACEITOS só é gravada no fim, junto do `done` (ver lá
    # embaixo). Gravar aqui, antes do caminho de hoje terminar, deixava um bilhete que
    # mudou de aberto para liquidado marcado como LIDO mesmo quando a outra metade falha
    # e nada é entregue: a próxima captura o pularia e a liquidação nunca chegaria.
    aceitos = _contrato.texto_dos_aceitos(particao, mt)

    # A outra metade: o caminho de hoje, sem alteração, só com os encaminhados.
    antigo = None
    resto = _contrato.texto_dos_encaminhados(mt.atual)
    if resto.strip():
        async for ev in gerador_de_hoje(resto, "atual_pos_contrato"):
            obj = _evento(ev)
            if obj is not None and obj.get("done"):
                antigo = obj
                continue
            if obj is not None and obj.get("error"):
                # Falha do caminho de hoje derruba o lote inteiro, como derrubaria
                # desligado: entregar só a metade do contrato esconderia a perda.
                yield ev
                return
            yield ev

    try:
        linhas_antigas = _extract_tsv_rows(antigo["resultado"]) if antigo else []
        linhas_contrato = [l for l in (mt.tsv or "").split("\n") if l.strip()]
        finais = _contrato.ordenar_final(texto, linhas_antigas, linhas_contrato)
        resultado = _contrato.juntar_resultado(antigo["resultado"] if antigo else "",
                                               finais, _TSV_HEADER)
        tokens = dict(zero)
        for k in tokens:
            tokens[k] = int((antigo or {}).get("tokens", {}).get(k, 0)) + tk4[k]
        info = _contrato.resumo(particao, mt)
        info.update({"chamadas": chamadas, "tentativas": tentativas, "lotes_falhos": len(falhos),
                     "tokens": tk4, "custo_usd": round(custo_usd(modelo, tk4), 6),
                     "cobertura_final": conferir_cobertura(resultado, texto)})
        payload = {
            "stop_reason": "end_turn",
            "id_fix": {"corrigidos": 0, "incertos": 0},
            "cobertura": conferir_cobertura(resultado, texto),
            "fidelidade": {"suspeitas": 0, "corrigidas": 0, "restantes": 0, "exemplos": []},
            "stake_fix": {"stakes": 0, "exemplos": [], "financeiro": 0, "exemplos_fin": []},
            "cod_fix": {"fantasmas": 0, "adotados": 0, "esvaziados": 0, "exemplos": []},
            "chunks_falhos": 0,
        }
        if antigo:
            payload.update({k: v for k, v in antigo.items() if k != "done"})
        payload.update({
            "done": True, "resultado": resultado, "modelo": modelo, "tokens": tokens,
            "xls_skipped": xls_skipped, "fora_corte": fora_corte, "codigo_ocr": False,
            # os índices de sobreposição eram das linhas do caminho antigo sozinho;
            # depois da junção não apontam para nada (e casa com código nunca é marcada).
            "scroll_overlap_indices": [],
            "carimbos": carimbos_do_texto(texto),
            "moedas": _cambio.moedas_do_texto(texto),
            "freebets": freebets_do_texto(texto),
            "contrato": info,
        })
        # As duas metades terminaram e o `done` vai sair: só AGORA os aceitos contam como
        # lidos — o mesmo instante em que o caminho de hoje grava a barreira dele.
        if aceitos:
            _fire(_sombra_e_semente(dono, casa, aceitos, mt.tsv))
            _fire(_barreira_lembrar(dono, casa, aceitos))
        logger.info("contrato: %.1fs | cobertos=%d linhas=%d antes=%d depois=%d "
                    "chamadas=%d tentativas=%d US$ %.4f",
                    time.perf_counter() - t0, info["cobertos"], info["linhas"],
                    info["encaminhados_antes"], info["rejeitados_depois"],
                    chamadas, tentativas, info["custo_usd"])
        yield f"data: {json.dumps(payload)}\n\n"
    except Exception:
        logger.exception("contrato: erro ao juntar as duas metades")
        yield f"data: {json.dumps({'error': 'Erro ao consolidar a extração. Tente novamente.'})}\n\n"


# ── Rotas ─────────────────────────────────────────────────────────────────────

@app.get("/")
async def root(request: Request):
    # Sem sessão válida → tela de login.
    #
    # ⚠️ A landing de venda (`static/landing.html`) chegou a servir esta rota por ~20
    # minutos na s294 e foi RETIRADA no mesmo dia, a pedido do Feca: *"para uma
    # primeira versão tá bom, mas não quero ela online"*. A página continua no repo
    # e é revisável em `/landing`, que EXIGE sessão. Publicar = trocar o `/landing`
    # por este bloco de novo e devolver `robots` para `index` no HTML.
    if not usuario_do_request(request):
        return RedirectResponse("/login", status_code=303)
    content = (Path(__file__).parent / "static" / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(content=content, headers={"Cache-Control": "no-cache, no-store, must-revalidate"})


@app.get("/landing")
async def landing_previa(request: Request):
    """Prévia da landing de venda — NÃO é pública. Exige sessão, de propósito.

    Existe para o Feca revisar a página em URL de verdade (com as imagens servidas
    pelo `/static`, que é como ela vai se comportar no ar) sem que nenhum visitante
    a alcance. Anônimo vai para o login, igual a qualquer tela interna.

    Enquanto for prévia, o HTML declara `robots: noindex, nofollow`. Trocar isso é
    parte do gesto de publicar, não um detalhe separado.
    """
    if not usuario_do_request(request):
        return RedirectResponse("/login", status_code=303)
    conteudo = (Path(__file__).parent / "static" / "landing.html").read_text(encoding="utf-8")
    return HTMLResponse(content=conteudo, headers={"Cache-Control": "no-cache, no-store, must-revalidate"})


@app.get("/app")
async def app_shell(request: Request):
    # Casca única (Fatia 2): sidebar persistente + Planilhador e Dashboard em iframes.
    # Porta de entrada padrão; '/' e '/dashboard/' redirecionam pra cá quando abertos
    # fora de um iframe (ver os scripts de "embedded" nos dois apps).
    if not usuario_do_request(request):
        return RedirectResponse("/login", status_code=303)
    content = (Path(__file__).parent / "static" / "app.html").read_text(encoding="utf-8")
    return HTMLResponse(content=content, headers={"Cache-Control": "no-cache, no-store, must-revalidate"})


@app.get("/inicio")
async def inicio_page(request: Request):
    # Home pós-login (SPEC "Pagina Inicio"): carregada como iframe da casca (/app).
    # Todos os números vêm dos mesmos endpoints dos dashboards (/dashboard/data,
    # /bilhetes, /parceiros, /incompletos) + histórico RAIO-X em localStorage.
    if not usuario_do_request(request):
        return RedirectResponse("/login", status_code=303)
    content = (Path(__file__).parent / "static" / "inicio.html").read_text(encoding="utf-8")
    return HTMLResponse(content=content, headers={"Cache-Control": "no-cache, no-store, must-revalidate"})


# ── Autenticação ──────────────────────────────────────────────────────────────

@app.get("/realtrial")
async def realtrial(request: Request):
    """Demonstração pública: entra como visitante, sem cadastro e sem senha.

    Cada visitante ganha um dono EFÊMERO próprio e passa a ver a base de
    demonstração (`auth.DONO_DEMO`) junto com o que ele mesmo capturar. O dono
    efêmero é o que torna isto seguro: o visitante usa o SharpenUp na casa
    DELE, com apostas reais dele, e um dono compartilhado faria o próximo
    visitante ver a carteira do anterior.

    Quem já tem sessão (trial ou conta de verdade) NÃO ganha outra: abrir o
    link duas vezes criaria um trial órfão a cada clique, e um usuário logado
    que clicasse por curiosidade perderia a própria sessão.
    """
    atual = usuario_do_request(request)
    if atual:
        return RedirectResponse("/app", status_code=303)

    # Só o teto de extrações não segura: limpar o cookie criaria um visitante
    # novo com o balcão zerado. O IP vem do ÚLTIMO valor do X-Forwarded-For
    # (`_client_ip`), que é o que o proxy do Railway viu e o cliente não forja.
    ip = _client_ip(request)
    agora = time.time()
    recentes = [t for t in _trial_por_ip.get(ip, []) if agora - t < 86400]
    if len(recentes) >= auth_mod.TRIAL_SESSOES_POR_IP:
        _trial_por_ip[ip] = recentes
        raise HTTPException(429, (
            "Você já abriu a demonstração hoje. Volte amanhã ou fale com a "
            "gente para uma conta."))

    try:
        sessao = await criar_sessao_trial(auth_mod.PREFIXO_TRIAL, auth_mod.TRIAL_DIAS)
    except Exception as e:                                   # noqa: BLE001
        logger.exception("realtrial: falha ao criar sessão")
        raise HTTPException(503, "Demonstração indisponível no momento.") from e

    usuario = sessao["username"]
    # O cache de identidade tem TTL de 60 s e `ler_token` exige usuário ATIVO
    # nele. Sem registrar agora, a sessão nasce morta e o visitante toma 401
    # por um minuto — justamente no clique que ele acabou de dar.
    auth_mod.registrar_usuario_no_cache(usuario, {
        "senha_hash": None, "status": "ativo", "role": "user",
        "parent_owner": None, "planilha_url": None, "email": None,
        "bot_habilitado": False,
    })

    recentes.append(agora)
    _trial_por_ip[ip] = recentes

    resp = RedirectResponse("/app", status_code=303)
    resp.set_cookie(
        key=COOKIE_NAME, value=criar_token(usuario),
        max_age=auth_mod.TRIAL_DIAS * 24 * 3600,
        httponly=True, samesite="lax", secure=True,
    )
    return resp


@app.get("/login")
async def login_page(request: Request):
    # Já logado → vai direto para a casca única.
    if usuario_do_request(request):
        return RedirectResponse("/app", status_code=303)
    content = (Path(__file__).parent / "static" / "login.html").read_text(encoding="utf-8")
    return HTMLResponse(content=content, headers={"Cache-Control": "no-cache, no-store, must-revalidate"})


@app.get("/privacidade")
async def privacidade_page():
    # Pública (sem login): política de privacidade da extensão SharpenUp, exigida pela
    # Chrome Web Store. URL estável p/ o formulário de privacidade da loja.
    content = (Path(__file__).parent / "static" / "privacidade.html").read_text(encoding="utf-8")
    return HTMLResponse(content=content, headers={"Cache-Control": "no-cache"})


# ── Extensão SharpenUp: versão, página de download e .zip ─────────────────────
# A extensão NÃO está na Chrome Web Store (rejeitada pela política de jogos de azar)
# e é instalada como "unpacked" — que não tem auto-update. A distribuição é um link
# fixo (sharpen.bet/extensao) que serve SEMPRE a última versão + detecção de quem
# está velho (a extensão reporta a própria versão nos handshakes de captura).
#
# Fonte ÚNICA da versão publicada = extensor/manifest.json no deploy. Bumpar a
# versão lá é o gesto que faz o sistema detectar e avisar os instalados antigos.
_EXTENSOR_DIR = Path(__file__).parent.parent / "extensor"


def _versao_extensao() -> str:
    """Versão publicada, lida do manifest da extensão no deploy. '' se ausente/ilegível."""
    try:
        manifest = json.loads((_EXTENSOR_DIR / "manifest.json").read_text(encoding="utf-8"))
        return str(manifest.get("version", "")).strip()
    except Exception:
        return ""


def _versao_tupla(v: str) -> tuple:
    """'0.3.8' -> (0, 3, 8) para comparação numérica. Partes não-numéricas viram 0."""
    partes = []
    for p in (v or "").split("."):
        try:
            partes.append(int(p))
        except ValueError:
            partes.append(0)
    return tuple(partes)


# ── Versão MÍNIMA da extensão (s459, auditoria de 17/11, EXTENSÃO A3) ──────────────────────
# O servidor anotava a versão e nunca a usava: extensão velha numa casa cujo contrato mudou
# seguia "capturando" errado, aceita. Aqui fica a versão em que o contrato de cada casa passou
# a valer; abaixo dela a captura é recusada com o motivo e onde baixar. Só entra casa em que a
# versão anterior PROVADAMENTE captura errado:
#   · GIROCERTO 0.7.84 — antes não há ramo da casa e o robô genérico manda o texto da página;
#   · THUNDERPICK 0.7.86 — antes o inject usa a rota de liquidadas que a casa desligou (404);
#   · EPICBET 0.7.91 — antes não há ramo da casa e o robô genérico manda o texto da página;
#   · VEMCOMSORTE 0.7.93 — idem: antes não há inject nem ramo da casa.
#   · ODDSTURBO 0.8.0 — idem (s473).
# `EXT_VERSAO_MINIMA` (env) vale para todas as casas, para o dia em que o contrato geral mudar.
_VERSAO_MINIMA_POR_CASA = {"GIROCERTO": "0.7.84", "THUNDERPICK": "0.7.86", "EPICBET": "0.7.91", "VEMCOMSORTE": "0.7.93",
                           "ODDSTURBO": "0.8.0",
                           # VELVETSPIN 0.8.1 (s473): antes não há host no manifest nem ramo da casa.
                           "VELVETSPIN": "0.8.1",
                           # CHUTEDASORTE 0.8.2 (s473): antes não há inject nem ramo da casa.
                           "CHUTEDASORTE": "0.8.2",
                           # SUPERSCORE 0.8.3 (s474): antes o manifest não injeta o cds_inject no host.
                           "SUPERSCORE": "0.8.3",
                           # BETBLUFF 0.8.4 (s474): antes não há host no manifest nem ramo da casa.
                           "BETBLUFF": "0.8.4",
                           # SUPERBETEIROS 0.8.5 (s474): antes não há inject nem ramo da casa.
                           "SUPERBETEIROS": "0.8.5",
                           # DEUSORTE 0.8.6 (s475): antes não há inject nem ramo da casa.
                           "DEUSORTE": "0.8.6",
                           # BETAROBET 0.8.8 (s480): antes não há host no manifest nem ramo da casa.
                           "BETAROBET": "0.8.8",
                           # CRAQUEVIP/ACERTAGOL 0.8.9 (s481): antes o manifest não injeta o ot_inject.
                           "CRAQUEVIP": "0.8.9", "ACERTAGOL": "0.8.9",
                           # JOGANO 0.8.10 (s484): antes o manifest não injeta o ot_inject em jogano.net.
                           "JOGANO": "0.8.10",
                           # WEISS 0.8.11 (s486): antes o manifest não injeta o vb_inject em weiss.bet.
                           "WEISS": "0.8.11",
                           # IVIBET 0.8.12 (s487): antes o content não conhece a casa nem o cashout da família.
                           "IVIBET": "0.8.12",
                           # BETAKO 0.8.13 (s492): antes o manifest não injeta o gc_inject em betako.space.
                           "BETAKO": "0.8.13",
                           # DONBET 0.8.7 (s476): antes o manifest não injeta o tv_inject em donbet.com.
                           "DONBET": "0.8.7"}


def _versao_minima(casa_key: str) -> str:
    por_casa = _VERSAO_MINIMA_POR_CASA.get((casa_key or "").upper(), "")
    geral = os.environ.get("EXT_VERSAO_MINIMA", "").strip()
    return max([v for v in (por_casa, geral) if v], key=_versao_tupla, default="")


def _cobrar_versao_minima(casa_key: str, versao: str, casa: str) -> None:
    minima = _versao_minima(casa_key)
    if minima and _versao_tupla(versao or "0") < _versao_tupla(minima):
        raise HTTPException(
            426,
            f"A captura da {casa} exige o SharpenUp {minima} ou mais novo (instalado: "
            f"{versao or 'versão antiga'}). Baixe a versão nova em sharpen.bet/extensao, "
            f"atualize a extensão e recarregue a aba da casa (F5).")


def versao_desatualizada(v_ext: str) -> bool:
    """True se a versão instalada é menor que a publicada — OU ausente (extensão antiga
    que ainda não reporta versão). Sem referência publicada → nunca afirma desatualizado."""
    atual = _versao_extensao()
    if not atual:
        return False
    if not (v_ext or "").strip():
        return True
    return _versao_tupla(v_ext) < _versao_tupla(atual)


@app.get("/publico/metricas")
async def publico_metricas():
    """Agregados públicos para o contador da landing. Sem sessão, de propósito.

    Só contagem, sem nome de ninguém, e sem a base de demonstração — a régua e o
    porquê estão em `metricas_publicas.py`. O cache é de lá (30 s); o
    `Cache-Control` aqui repete o mesmo prazo para o navegador não pedir mais
    rápido do que o número muda.
    """
    from metricas_publicas import metricas_publicas
    dados = await metricas_publicas()
    return JSONResponse(dados, headers={"Cache-Control": "public, max-age=30"})


@app.get("/extensao")
async def extensao_page():
    # Pública (sem login): página de instalação/atualização do SharpenUp. É o único
    # canal de distribuição — o link fixo sempre serve a última versão. O botão
    # "Atualizar" do popup abre aqui com ?v=<versão instalada> para mostrar o status.
    content = (Path(__file__).parent / "static" / "extensao.html").read_text(encoding="utf-8")
    return HTMLResponse(content=content, headers={"Cache-Control": "no-cache"})


@app.get("/bot")
async def bot_page():
    # Pública (sem login): manual de operação do @sharpenbetbot nos grupos —
    # o dia a dia, os comandos e o passo a passo de colocar um tipster no ar.
    # Sem login de propósito: quem precisa dela abre no celular, no meio do
    # grupo, e exigir sessão ali é o atrito que faz ninguém ler. Não há dado de
    # ninguém na página; ela descreve comandos que só funcionam para quem já
    # está cadastrado como tipster do apoio.
    content = (Path(__file__).parent / "static" / "bot.html").read_text(encoding="utf-8")
    return HTMLResponse(content=content, headers={"Cache-Control": "no-cache"})


@app.get("/extensao/versao")
async def extensao_versao():
    # Versão publicada — a página /extensao e a extensão comparam contra a instalada.
    return {"versao": _versao_extensao()}


_CHANGELOG_PATH = Path(__file__).parent / "changelog.json"
_changelog_cache: tuple[float, dict] | None = None   # (mtime, payload)


def _ler_changelog() -> dict:
    """Changelog das duas caixas da home, lido do disco com cache por mtime.

    Servido por rota (e não como arquivo estático) por dois motivos: o navegador nunca
    fica com uma versão velha em cache — o `?v=` do estático dependeria de alguém lembrar
    de bumpar, que é exatamente o hábito que deixou a home 8 versões atrás — e um JSON
    quebrado vira lista vazia em vez de 500 na home inteira."""
    global _changelog_cache
    try:
        mtime = _CHANGELOG_PATH.stat().st_mtime
    except OSError:
        return {"novidades": [], "sharpenup": []}
    if _changelog_cache and _changelog_cache[0] == mtime:
        return _changelog_cache[1]
    try:
        dados = json.loads(_CHANGELOG_PATH.read_text(encoding="utf-8"))
        payload = {
            "novidades": dados.get("novidades") or [],
            "sharpenup": dados.get("sharpenup") or [],
        }
    except (OSError, ValueError):
        logger.exception("changelog: arquivo ilegível — a home fica sem as caixas")
        payload = {"novidades": [], "sharpenup": []}
    _changelog_cache = (mtime, payload)
    return payload


@app.get("/changelog")
async def changelog(request: Request):
    # Fonte única das caixas "Novidades" e "SharpenUp — versão a versão" do /inicio.
    # Exige sessão: é changelog interno (expõe casa em desenvolvimento e número de versão).
    if not usuario_do_request(request):
        raise HTTPException(401, "Não autenticado.")
    return JSONResponse(
        _ler_changelog(),
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


@app.get("/extensao/download")
async def extensao_download():
    # .zip da extensão gerado on-the-fly a partir de extensor/ no deploy → é sempre,
    # automaticamente, a versão publicada. O usuário descompacta e faz no navegador
    # "Carregar sem compactação" apontando para a pasta. Sem passo de build manual.
    if not _EXTENSOR_DIR.is_dir():
        raise HTTPException(404, "Pacote da extensão indisponível.")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for caminho in sorted(_EXTENSOR_DIR.rglob("*")):
            if caminho.is_file():
                zf.write(caminho, caminho.relative_to(_EXTENSOR_DIR).as_posix())
    ver = _versao_extensao() or "0"
    nome = f"sharpenup-{ver}.zip"
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )


class LoginRequest(BaseModel):
    usuario: str
    senha: str


# Rate limit de login em memória (reseta no reinício). Tolerante: não tranca
# usuário legítimo, só desacelera brute-force dos 2 usuários conhecidos.
_LOGIN_WINDOW = 300        # janela de 5 min
_LOGIN_MAX_FAILS = 10      # falhas permitidas por IP na janela
_login_fails: dict[str, list[float]] = {}

# Sessões de demonstração abertas por IP (janela de 24 h). Em memória, como o
# `_login_fails`: reinício zera, e isso é aceitável aqui porque o teto de
# EXTRAÇÕES — que é o que custa dinheiro — vive no banco e não zera.
_trial_por_ip: dict[str, list[float]] = {}


def _client_ip(request: Request) -> str:
    # Atrás do proxy do Railway (1 hop confiável). O cliente PODE forjar o X-Forwarded-For,
    # mas o proxy ANEXA o IP real de quem conectou como ÚLTIMO valor da lista. Pegar o
    # leftmost (o que o cliente alega) deixaria um brute-force trocar a chave de rate-limit
    # a cada tentativa (basta mandar um XFF diferente). Pegamos o ÚLTIMO valor = o IP que
    # o Railway de fato viu — não spoofável pelo cliente.
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[-1].strip()
    return request.client.host if request.client else "?"


@app.post("/login")
async def login(body: LoginRequest, request: Request):
    ip = _client_ip(request)
    now = time.time()
    fails = [t for t in _login_fails.get(ip, []) if now - t < _LOGIN_WINDOW]
    if len(fails) >= _LOGIN_MAX_FAILS:
        _login_fails[ip] = fails
        raise HTTPException(429, "Muitas tentativas. Aguarde alguns minutos e tente novamente.")

    usuario = body.usuario.strip()
    # bcrypt custa ~0,4 s de CPU: no event loop ele travava TODO mundo durante cada login
    # (medido: 10 logins simultâneos levaram o /healthz de 4 ms a 5,3 s). O cadastro e a
    # troca de senha já rodavam em thread (s459, auditoria de 17/11, ESCALA A5).
    veredito = await asyncio.to_thread(resultado_login, usuario, body.senha)
    if veredito != "ok":
        # Mensagem específica SÓ com a senha certa (resultado_login devolve
        # 'invalido' para senha errada — sem enumeração de contas/status).
        if veredito == "pendente":
            raise HTTPException(403, "Cadastro em análise — você será liberado assim que for aprovado.")
        if veredito == "suspenso":
            raise HTTPException(403, "Conta suspensa. Fale com o administrador.")
        fails.append(now)
        _login_fails[ip] = fails
        await asyncio.sleep(0.5)  # atraso constante desacelera brute-force
        raise HTTPException(401, "Usuário ou senha inválidos.")

    _login_fails.pop(ip, None)  # sucesso limpa o contador do IP
    resp = JSONResponse({"ok": True, "usuario": usuario})
    resp.set_cookie(
        key=COOKIE_NAME,
        value=criar_token(usuario),
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=True,
    )
    return resp


@app.post("/logout")
async def logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE_NAME)
    resp.delete_cookie(VER_COMO_COOKIE)   # sai limpo: encerra também o "ver como"
    return resp


# ── Aviso ao admin (canal de SAÍDA do app) ────────────────────────────────────
# O cadastro nascia mudo: a conta ficava `pendente` no /admin e NADA avisava
# ninguém. Na prática o dono só descobria abrindo a tela por acaso — um cadastro
# chegou a esperar 2 dias, e três de um mesmo dia só foram vistos porque alguém
# perguntou "chegou mais alguém?". Tela que depende de ser lembrada não é aviso.
#
# ⚠️ Variáveis PRÓPRIAS, deliberadamente separadas do TELEGRAM_BOT_TOKEN do
# login social: aquela é o interruptor do botão "Entrar com Telegram", e apagá-la
# para desligar o botão NÃO pode calar o aviso de cadastro. Um canal, um
# interruptor. Mesmo fail-safe do resto: sem env var, vira no-op silencioso.
TELEGRAM_ALERTA_TOKEN = os.environ.get("TELEGRAM_ALERTA_TOKEN", "")
TELEGRAM_ALERTA_CHAT_ID = os.environ.get("TELEGRAM_ALERTA_CHAT_ID", "")

# Referência forte às tarefas em voo: o asyncio só guarda weakref das tasks, e
# sem isto o coletor pode matar o aviso no meio do caminho (falha silenciosa e
# intermitente, a pior de diagnosticar).
_tarefas_aviso: set[asyncio.Task] = set()


def _alerta_configurado() -> bool:
    return bool(TELEGRAM_ALERTA_TOKEN and ":" in TELEGRAM_ALERTA_TOKEN and TELEGRAM_ALERTA_CHAT_ID)


async def avisar_admin(texto: str) -> bool:
    """Manda um aviso ao admin pelo Telegram. NUNCA levanta.

    O aviso é efeito colateral de uma ação do usuário (cadastrar-se). Deixar a
    exceção subir trocaria um problema pequeno ("o dono não foi avisado") por um
    grande ("a pessoa não conseguiu se cadastrar porque o Telegram caiu").
    Devolve True só quando o Telegram confirmou a entrega.
    """
    if not _alerta_configurado():
        return False
    try:
        async with httpx.AsyncClient(timeout=8) as cli:
            r = await cli.post(
                f"https://api.telegram.org/bot{TELEGRAM_ALERTA_TOKEN}/sendMessage",
                json={
                    "chat_id": TELEGRAM_ALERTA_CHAT_ID,
                    "text": texto,
                    "disable_web_page_preview": True,
                },
            )
        r.raise_for_status()
        return True
    except Exception:
        # sem parse_mode no envio: texto cru não tem escaping para errar, e um
        # nome com _ ou * não pode ser o motivo de um aviso não sair.
        logger.exception("aviso admin: envio falhou (a ação do usuário segue normal)")
        return False


def disparar_aviso(texto: str) -> None:
    """Fire-and-forget: o aviso não segura a resposta ao usuário nem por 1s.

    O try/except cobre o AGENDAMENTO, não só o envio: `avisar_admin` já engole
    tudo por dentro, mas se o `create_task` falhasse (loop fechado, por exemplo)
    a exceção subiria pelo `/signup` e derrubaria o cadastro — justamente o que
    esta função existe para impedir. Sem o guard, o aviso vira um jeito NOVO de
    o cadastro falhar.
    """
    if not _alerta_configurado():
        return
    try:
        tarefa = asyncio.create_task(avisar_admin(texto))
        _tarefas_aviso.add(tarefa)
        tarefa.add_done_callback(_tarefas_aviso.discard)
    except Exception:
        logger.exception("aviso admin: agendamento falhou (a ação do usuário segue normal)")


def _texto_cadastro_novo(usuario: str, email: str | None, via: str) -> str:
    return (
        "🔔 Novo cadastro no Sharpen\n\n"
        f"Usuário: {usuario}\n"
        f"E-mail: {email or '—'}\n"
        f"Entrou por: {via}\n\n"
        f"Aprovar em {BASE_URL_PUBLICA}/admin"
    )


# ── Cadastro self-service (Fase 2 — "aberto com aprovação") ───────────────────
# Qualquer um se cadastra; a conta nasce `pendente` e só loga depois que um
# admin aprovar no /admin. Ver docs/PLANO_MULTIUSUARIO_2026.md §Fase 2.

_USUARIO_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.\-]{2,23}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validar_senha(senha: str) -> str | None:
    """Regra ÚNICA de senha aceitável — cadastro, troca no perfil e redefinição.

    Extraída do `validar_cadastro` na s275, quando a troca de senha virou uma
    segunda porta de entrada para o mesmo campo: com a regra copiada, apertar o
    mínimo num lugar deixaria o outro frouxo em silêncio.
    """
    if len(senha) < 8:
        return "A senha precisa de pelo menos 8 caracteres."
    if len(senha) > 128:
        return "Senha longa demais (máximo 128 caracteres)."
    return None


def validar_email(email: str) -> str | None:
    """Regra única de e-mail — cadastro e troca no perfil."""
    if len(email) > 254 or not _EMAIL_RE.fullmatch(email):
        return "E-mail inválido."
    return None


def validar_cadastro(usuario: str, email: str, senha: str) -> str | None:
    """Valida os campos do cadastro. Retorna a mensagem de erro, ou None se ok.

    O username vira a coluna `dono` de TODAS as tabelas de dados (texto usado
    verbatim no sistema inteiro) — por isso o formato é restrito: 3–24 chars,
    começa com letra, sem espaço/acento (grafia é identidade; ver CLAUDE.md
    "casa é texto").
    """
    if not _USUARIO_RE.fullmatch(usuario):
        return ("Usuário inválido: 3 a 24 caracteres, começando com letra, "
                "só letras, números, ponto, hífen ou _ (sem espaços/acentos).")
    return validar_email(email) or validar_senha(senha)


class SignupRequest(BaseModel):
    usuario: str
    email: str
    senha: str


# Rate limit próprio do cadastro (mais apertado que o do login: criar conta é
# raro; 5/h por IP segura spam de cadastros pendentes sem atrapalhar ninguém).
_SIGNUP_WINDOW = 3600
_SIGNUP_MAX = 5
_signup_hits: dict[str, list[float]] = {}


@app.post("/signup")
async def signup(body: SignupRequest, request: Request):
    ip = _client_ip(request)
    now = time.time()
    hits = [t for t in _signup_hits.get(ip, []) if now - t < _SIGNUP_WINDOW]
    if len(hits) >= _SIGNUP_MAX:
        raise HTTPException(429, "Muitos cadastros deste endereço. Tente novamente mais tarde.")

    usuario = body.usuario.strip()
    email = body.email.strip()
    erro = validar_cadastro(usuario, email, body.senha)
    if erro:
        raise HTTPException(400, erro)

    hits.append(now)
    _signup_hits[ip] = hits
    senha_hash = await asyncio.to_thread(gerar_hash_senha, body.senha)
    conflito = await criar_usuario(usuario, email, senha_hash)
    if conflito == "usuario":
        raise HTTPException(409, "Este nome de usuário já existe.")
    if conflito == "email":
        raise HTTPException(409, "Este e-mail já tem cadastro.")

    # Recarrega o cache JÁ (sem esperar o refresher): o login deste usuário
    # passa a responder "cadastro em análise" imediatamente.
    atualizar_cache_usuarios(await carregar_usuarios())
    logger.info("signup: cadastro pendente criado — usuario=%s email=%s", usuario, email)
    disparar_aviso(_texto_cadastro_novo(usuario, email, "formulário de senha"))
    return {"ok": True, "mensagem": "Cadastro recebido! Sua conta está em análise — você poderá entrar assim que for aprovada."}


# ── Painel de admin (aprovação de cadastros) ──────────────────────────────────

def _exigir_admin(usuario: str) -> None:
    """Gate das rotas /admin/*: papel `admin` na tabela usuarios (via cache)."""
    if not eh_admin(usuario):
        raise HTTPException(403, "Acesso restrito ao administrador.")


@app.get("/admin")
async def admin_page(request: Request):
    # Página fora da casca (/app): só o admin a usa. Não-admin não descobre
    # nada — cai no /app como se a rota não existisse para ele.
    usuario = usuario_do_request(request)
    if not usuario:
        return RedirectResponse("/login", status_code=303)
    if not eh_admin(usuario):
        return RedirectResponse("/app", status_code=303)
    content = (Path(__file__).parent / "static" / "admin.html").read_text(encoding="utf-8")
    return HTMLResponse(content=content, headers={"Cache-Control": "no-cache, no-store, must-revalidate"})


@app.get("/admin/usuarios")
async def admin_listar_usuarios(usuario: str = Depends(usuario_atual)):
    _exigir_admin(usuario)
    return {"usuarios": await listar_usuarios(), "eu": usuario}


@app.post("/admin/usuarios/{username}/aprovar")
async def admin_aprovar(username: str, usuario: str = Depends(usuario_atual)):
    """Aprova um cadastro pendente (ou reativa um suspenso) — status='ativo'."""
    _exigir_admin(usuario)
    if not await definir_status_usuario(username, "ativo"):
        raise HTTPException(404, "Usuário não encontrado.")
    atualizar_cache_usuarios(await carregar_usuarios())
    logger.info("admin: %s aprovou/reativou %s", usuario, username)
    return {"ok": True}


@app.post("/admin/usuarios/{username}/suspender")
async def admin_suspender(username: str, usuario: str = Depends(usuario_atual)):
    """Suspende um usuário: login barrado E sessão revogada em ≤60s (C3)."""
    _exigir_admin(usuario)
    if username == usuario:
        raise HTTPException(400, "Não dá para suspender a própria conta de admin.")
    if not await definir_status_usuario(username, "suspenso"):
        raise HTTPException(404, "Usuário não encontrado.")
    atualizar_cache_usuarios(await carregar_usuarios())
    logger.info("admin: %s suspendeu %s", usuario, username)
    return {"ok": True}


class BotHabilitadoRequest(BaseModel):
    habilitado: bool


@app.post("/admin/usuarios/{username}/bot")
async def admin_bot_habilitado(username: str, body: BotHabilitadoRequest,
                               usuario: str = Depends(usuario_atual)):
    """Liga/desliga o planilhamento pelo bot de tipster na base deste usuário.

    É a autorização do token de serviço (s273): sem este flag o `SHARPEN_BOT_TOKEN`
    não escreve nada no dono, mesmo válido. Existir como BOTÃO é o ponto — antes
    disso, pôr um tipster novo no bot exigia guardar a senha dele numa env var e
    subir deploy; agora é aprovar a conta e ligar aqui.

    Só faz sentido em conta ATIVA: o gate de identidade do bot exige 'ativo'
    também, então ligar para um pendente/suspenso não daria acesso nenhum e só
    criaria a impressão de que deu.
    """
    _exigir_admin(usuario)
    if body.habilitado and not usuario_ativo(username):
        raise HTTPException(400, "Aprove a conta antes de liberar o bot.")
    if not await definir_bot_habilitado(username, body.habilitado):
        raise HTTPException(404, "Usuário não encontrado.")
    atualizar_cache_usuarios(await carregar_usuarios())
    logger.info("admin: %s %s o bot para %s", usuario,
                "habilitou" if body.habilitado else "desabilitou", username)
    return {"ok": True, "bot_habilitado": body.habilitado}


# ── Login social (Fase 3 — Google OIDC + Telegram) ────────────────────────────
# FAIL-SAFE por env var: sem credenciais, /auth/metodos responde tudo False, os
# botões nem aparecem no login.html e as rotas dão 404 — deployável dormente.
# Os DOIS fluxos são 100% por redirect de navegador (nenhum script externo — a
# CSP fica intacta) e convergem em _resolver_social → criar_token + cookie, o
# mesmo ponto de sessão do login por senha. Conta desconhecida NUNCA entra
# direto: nasce `pendente` no mesmo funil de aprovação do /signup.
# Ver docs/PLANO_MULTIUSUARIO_2026.md §Fase 3.

GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
# Base pública dos redirects de OAuth (callback registrado no Google Console).
BASE_URL_PUBLICA = os.environ.get("PUBLIC_BASE_URL", "https://www.sharpen.bet")


def _google_configurado() -> bool:
    return bool(GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET)


def _telegram_configurado() -> bool:
    # O bot_id (metade numérica do token) monta a URL do oauth.telegram.org.
    return bool(TELEGRAM_BOT_TOKEN and ":" in TELEGRAM_BOT_TOKEN)


def derivar_username(base: str, em_uso: set[str]) -> str:
    """Deriva um username válido (mesma régua do validar_cadastro) a partir do
    e-mail/nome vindo do provedor social. Sanitiza para o charset permitido,
    garante 1ª letra e 3–24 chars; colisão (case-insensitive, contra
    usernames_em_uso) ganha sufixo numérico crescente."""
    limpo = re.sub(r"[^A-Za-z0-9_.\-]", "", base or "")
    limpo = re.sub(r"^[^A-Za-z]+", "", limpo)[:24] or "usuario"
    if len(limpo) < 3:
        limpo = (limpo + "000")[:3]
    candidato, i = limpo, 2
    while candidato.lower() in em_uso:
        sufixo = str(i)
        candidato = limpo[: 24 - len(sufixo)] + sufixo
        i += 1
    return candidato


def _claims_do_id_token(id_token: str) -> dict | None:
    """Extrai e valida os claims do id_token da Google.

    A assinatura NÃO é verificada de propósito: o token acabou de chegar da
    própria Google (endpoint /token, TLS + client_secret) — não é um token
    apresentado pelo cliente. Validamos iss, aud (nosso client_id), exp e sub.
    E-mail não-verificado é descartado (nunca casar conta por e-mail que a
    Google não confirmou — vetor clássico de account takeover)."""
    try:
        parte = id_token.split(".")[1]
        parte += "=" * (-len(parte) % 4)
        claims = json.loads(base64.urlsafe_b64decode(parte))
    except Exception:
        return None
    if claims.get("iss") not in ("https://accounts.google.com", "accounts.google.com"):
        return None
    if claims.get("aud") != GOOGLE_CLIENT_ID:
        return None
    if int(claims.get("exp", 0)) < time.time():
        return None
    if not claims.get("sub"):
        return None
    if claims.get("email") and not claims.get("email_verified"):
        claims = dict(claims, email=None)
    return claims


def _telegram_dados_validos(dados: dict, bot_token: str, agora: float | None = None) -> bool:
    """Valida o payload do Login do Telegram (spec oficial): HMAC-SHA256 do
    data-check-string (campos ordenados, sem o `hash`) com chave
    SHA256(bot_token), + frescor de `auth_date` ≤ 10 min (payload velho não
    loga — anti-replay)."""
    recebido = dados.get("hash", "")
    if not recebido or not dados.get("id") or not dados.get("auth_date"):
        return False
    pares = sorted(f"{k}={v}" for k, v in dados.items() if k != "hash")
    chave = hashlib.sha256(bot_token.encode()).digest()
    esperado = hmac.new(chave, "\n".join(pares).encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(esperado, recebido):
        return False
    try:
        idade = (agora if agora is not None else time.time()) - int(dados["auth_date"])
    except (TypeError, ValueError):
        return False
    return -60 <= idade <= 600  # -60 tolera clock skew


async def _resolver_social(
    *,
    google_sub: str | None = None,
    telegram_id: str | None = None,
    email: str | None = None,
    nome: str | None = None,
) -> tuple[str, str | None]:
    """Converge os dois provedores: acha o usuário pelo vínculo, ou vincula pela
    1ª vez via e-mail verificado, ou cria a conta pendente. Retorna
    (destino_do_redirect, username_para_cookie|None) — cookie só quando ativo."""
    campo, valor = ("google_sub", google_sub) if google_sub else ("telegram_id", telegram_id)
    u = await buscar_usuario_social(campo, valor)
    if u is None and email:
        # 1º login social de uma conta que já existia (e-mail VERIFICADO pela
        # Google — _claims_do_id_token já descartou os não-verificados).
        u = await buscar_usuario_social("email", email)
        if u is not None:
            await vincular_social(u["username"], campo, valor)
            logger.info("social: %s vinculado a %s via e-mail", campo, u["username"])
    if u is None:
        base = (email or "").split("@")[0] or (nome or "")
        username = derivar_username(base, await usernames_em_uso())
        await criar_usuario_social(
            username, email, google_sub=google_sub, telegram_id=telegram_id, nome=nome
        )
        atualizar_cache_usuarios(await carregar_usuarios())
        logger.info("social: cadastro pendente criado via %s — %s", campo, username)
        # Mesmo aviso do /signup: conta pendente nasce nestes DOIS pontos, e
        # cobrir só um recria em silêncio o buraco que este aviso veio fechar.
        disparar_aviso(_texto_cadastro_novo(
            username, email, "Google" if google_sub else "Telegram"))
        return "/login?social=pendente", None
    if u["status"] == "pendente":
        return "/login?social=pendente", None
    if u["status"] != "ativo":
        return "/login?social=suspenso", None
    logger.info("social: login de %s via %s", u["username"], campo)
    return "/app", u["username"]


def _com_cookie_de_sessao(resp: Response, username: str) -> Response:
    resp.set_cookie(
        key=COOKIE_NAME,
        value=criar_token(username),
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=True,
    )
    return resp


@app.get("/auth/metodos")
async def auth_metodos():
    """Diz ao login.html quais botões sociais mostrar (fail-safe por env var)."""
    return {"google": _google_configurado(), "telegram": _telegram_configurado()}


@app.get("/auth/google")
async def auth_google():
    if not _google_configurado():
        raise HTTPException(404, "Login Google não configurado.")
    params = urlencode({
        "client_id": GOOGLE_CLIENT_ID,
        "redirect_uri": f"{BASE_URL_PUBLICA}/auth/google/callback",
        "response_type": "code",
        "scope": "openid email profile",
        "state": criar_token_curto("oauth-google"),
        "prompt": "select_account",
    })
    return RedirectResponse(f"https://accounts.google.com/o/oauth2/v2/auth?{params}", status_code=302)


@app.get("/auth/google/callback")
async def auth_google_callback(code: str = "", state: str = "", error: str = ""):
    if not _google_configurado():
        raise HTTPException(404, "Login Google não configurado.")
    if error or not code or not validar_token_curto(state, "oauth-google"):
        return RedirectResponse("/login?social=erro", status_code=303)
    try:
        async with httpx.AsyncClient(timeout=15) as cli:
            r = await cli.post("https://oauth2.googleapis.com/token", data={
                "code": code,
                "client_id": GOOGLE_CLIENT_ID,
                "client_secret": GOOGLE_CLIENT_SECRET,
                "redirect_uri": f"{BASE_URL_PUBLICA}/auth/google/callback",
                "grant_type": "authorization_code",
            })
        r.raise_for_status()
        claims = _claims_do_id_token(r.json().get("id_token", ""))
    except Exception:
        logger.exception("oauth google: troca de código falhou")
        return RedirectResponse("/login?social=erro", status_code=303)
    if not claims:
        return RedirectResponse("/login?social=erro", status_code=303)
    try:
        destino, username = await _resolver_social(
            google_sub=str(claims["sub"]), email=claims.get("email"), nome=claims.get("name"),
        )
    except Exception:
        logger.exception("oauth google: resolução do usuário falhou")
        return RedirectResponse("/login?social=erro", status_code=303)
    resp = RedirectResponse(destino, status_code=303)
    return _com_cookie_de_sessao(resp, username) if username else resp


@app.get("/auth/telegram/ir")
async def auth_telegram_ir():
    """Manda o navegador para a página de autorização do Telegram (fluxo SEM
    widget embarcado — a CSP do app não abre para scripts externos). O retorno
    vem no fragmento #tgAuthResult da página /auth/telegram/retorno."""
    if not _telegram_configurado():
        raise HTTPException(404, "Login Telegram não configurado.")
    bot_id = TELEGRAM_BOT_TOKEN.split(":", 1)[0]
    params = urlencode({
        "bot_id": bot_id,
        "origin": BASE_URL_PUBLICA,
        "return_to": f"{BASE_URL_PUBLICA}/auth/telegram/retorno",
    })
    return RedirectResponse(f"https://oauth.telegram.org/auth?{params}", status_code=302)


# Página-ponte do retorno do Telegram: o oauth.telegram.org devolve os dados no
# FRAGMENTO da URL (#tgAuthResult=<base64url>), que nunca chega ao servidor —
# este HTML mínimo lê o fragmento e o entrega ao POST /auth/telegram, que aí sim
# valida o HMAC e decide. Sem script externo (CSP intacta).
_TELEGRAM_RETORNO_HTML = """<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="UTF-8"><title>Entrando… — Sharpen</title></head>
<body style="background:#0A0D12;color:#95A1B0;font-family:sans-serif;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0">
<p>Concluindo login…</p>
<script>
(async () => {
  // Aceita base64url (-_) E base64 padrão (+/): o alfabeto que o Telegram usa
  // no fragmento não está medido contra o serviço real, e um charset apertado
  // truncaria o payload em silêncio — o usuário só veria "?social=erro".
  const m = location.hash.match(/tgAuthResult=([A-Za-z0-9_+\\/\\-=]+)/);
  if (!m) { location.replace('/login?social=erro'); return; }
  try {
    const b64 = m[1].replace(/-/g, '+').replace(/_/g, '/');
    // ⚠️ UTF-8 é LOAD-BEARING aqui, não estética. `atob` devolve binary string
    // (1 char por BYTE), então JSON.parse(atob(...)) entrega "FernÃ£o" onde o
    // Telegram assinou "Fernão" — o data-check-string muda, o HMAC do servidor
    // deixa de bater e o login morre em 401 para todo nome com acento ou emoji.
    // O sintoma é idêntico ao de token errado / setdomain faltando, então o
    // defeito se disfarça de erro de configuração. Travado em
    // tests/test_login_social.py (ponte + acento).
    const bytes = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
    const dados = JSON.parse(new TextDecoder().decode(bytes));
    const r = await fetch('/auth/telegram', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(dados),
    });
    const j = await r.json().catch(() => ({}));
    location.replace(j.destino || '/login?social=erro');
  } catch (_) { location.replace('/login?social=erro'); }
})();
</script></body></html>"""


@app.get("/auth/telegram/retorno")
async def auth_telegram_retorno():
    if not _telegram_configurado():
        raise HTTPException(404, "Login Telegram não configurado.")
    return HTMLResponse(_TELEGRAM_RETORNO_HTML, headers={"Cache-Control": "no-cache, no-store, must-revalidate"})


@app.post("/auth/telegram")
async def auth_telegram(request: Request):
    if not _telegram_configurado():
        raise HTTPException(404, "Login Telegram não configurado.")
    try:
        dados = await request.json()
    except Exception:
        raise HTTPException(400, "Payload inválido.")
    if not isinstance(dados, dict) or not _telegram_dados_validos(dados, TELEGRAM_BOT_TOKEN):
        raise HTTPException(401, "Dados de login do Telegram inválidos ou expirados.")
    try:
        destino, username = await _resolver_social(
            telegram_id=str(dados["id"]),
            nome=dados.get("username") or dados.get("first_name"),
        )
    except Exception:
        logger.exception("telegram: resolução do usuário falhou")
        raise HTTPException(500, "Falha ao concluir o login. Tente novamente.")
    resp = JSONResponse({"destino": destino})
    return _com_cookie_de_sessao(resp, username) if username else resp


@app.get("/me")
async def me(request: Request):
    """Identidade da sessão + estado de 'ver como'.

    `usuario` = quem está logado (real). `dono_efetivo` = base sendo visualizada
    (igual a `usuario`, ou um operador). `operadores` = operadores que este
    usuário pode visualizar (vazio para quem não é dono)."""
    real = usuario_atual(request)
    return {
        "usuario": real,
        "dono_efetivo": dono_efetivo(request),
        "operadores": operadores_de(real),
        # Perfil (s275): alimentam o modal "Minha conta". `tem_senha` False =
        # conta só-social, que não tem senha para trocar — o formulário some.
        "email": email_de(real),
        "tem_senha": tem_senha(real),
        # Carteira do Polymarket (s366): vivia só no localStorage, então não
        # atravessava máquina nenhuma. Vem pelo dono EFETIVO, porque a tela que a
        # usa mostra a base que está sendo vista, não a credencial de quem olha.
        "poly_wallet": await get_poly_wallet(dono_efetivo(request)),
        "sugerir_auto": await sugerir_auto_ligado(dono_efetivo(request)),
    }


class PolyWalletRequest(BaseModel):
    wallet: str = ""


@app.post("/polymarket/carteira")
async def salvar_poly_wallet_route(body: PolyWalletRequest,
                                   dono: str = Depends(dono_efetivo)):
    """Guarda a carteira do Polymarket do dono. String vazia apaga.

    `dono_efetivo` e não `usuario_atual`: isto é configuração da BASE (qual
    carteira aquela operação acompanha), não credencial de quem está logado — ao
    contrário das duas rotas de "Minha conta" logo abaixo, onde a distinção é
    fronteira de privilégio."""
    await salvar_poly_wallet(dono, body.wallet or "")
    return {"salvo": True}


# ── Minha conta: senha e e-mail do próprio usuário (s275) ────────────────────
# As DUAS rotas usam `usuario_atual` (identidade REAL da sessão) e nunca
# `dono_efetivo`: um operador em "ver como" enxerga a base do supervisor, e se
# a credencial saísse do dono efetivo ele trocaria a SENHA DO SUPERVISOR. É a
# mesma distinção que o /me expõe, e aqui ela é a fronteira de privilégio.

class TrocarSenhaRequest(BaseModel):
    senha_atual: str
    senha_nova: str


class TrocarEmailRequest(BaseModel):
    email: str


# Rate limit da troca de senha: a rota é autenticada, mas confere a senha atual
# — logo é um oráculo para chutá-la a partir de uma sessão roubada. 10/h por IP
# não atrapalha ninguém (trocar senha é raro) e fecha o brute-force.
_SENHA_WINDOW = 3600
_SENHA_MAX = 10
_senha_hits: dict[str, list[float]] = {}


@app.post("/conta/senha")
async def trocar_senha(body: TrocarSenhaRequest, request: Request):
    usuario = usuario_atual(request)
    ip = _client_ip(request)
    now = time.time()
    hits = [t for t in _senha_hits.get(ip, []) if now - t < _SENHA_WINDOW]
    if len(hits) >= _SENHA_MAX:
        raise HTTPException(429, "Muitas tentativas. Aguarde alguns minutos e tente novamente.")

    if not tem_senha(usuario):
        raise HTTPException(400, "Esta conta entra por login social e não tem senha.")
    erro = validar_senha(body.senha_nova)
    if erro:
        raise HTTPException(400, erro)

    # A senha ATUAL é exigida mesmo com sessão válida: o cookie dura 30 dias e
    # pode estar numa máquina emprestada. Sessão prova "entrou um dia", não
    # "é a pessoa agora".
    hits.append(now)
    _senha_hits[ip] = hits
    if not await asyncio.to_thread(verificar_credenciais, usuario, body.senha_atual):
        await asyncio.sleep(0.5)   # mesmo atraso constante do /login
        raise HTTPException(401, "Senha atual incorreta.")
    if body.senha_nova == body.senha_atual:
        raise HTTPException(400, "A senha nova precisa ser diferente da atual.")

    senha_hash = await asyncio.to_thread(gerar_hash_senha, body.senha_nova)
    if not await atualizar_senha_usuario(usuario, senha_hash):
        raise HTTPException(404, "Usuário não encontrado.")
    # Recarga IMEDIATA, sem esperar o refresher de 60s: a impressão do hash no
    # cookie é lida DESTE cache, então sem isto o token novo emitido logo abaixo
    # nasceria inválido e o usuário cairia no /login com a senha certa.
    atualizar_cache_usuarios(await carregar_usuarios())
    _senha_hits.pop(ip, None)      # sucesso limpa o contador do IP
    logger.info("conta: senha trocada — usuario=%s", usuario)

    # Cookie novo com a impressão nova. As OUTRAS sessões deste usuário morrem
    # aqui (é o ponto da fatia): quem trocou a senha continua dentro, quem
    # estava com o cookie antigo — inclusive um roubado — cai na próxima request.
    resp = JSONResponse({"ok": True, "mensagem": "Senha alterada. As outras sessões foram encerradas."})
    resp.set_cookie(
        key=COOKIE_NAME,
        value=criar_token(usuario),
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=True,
    )
    # O "ver como" também é assinado com a impressão do ALVO e segue válido;
    # só o cookie de sessão precisava ser reemitido.
    return resp


@app.post("/conta/email")
async def trocar_email(body: TrocarEmailRequest, request: Request):
    """Define/troca o e-mail da própria conta.

    Existe para as contas anteriores ao autosserviço (13 das 24 na s275, todas
    sem e-mail): é o que vai permitir a elas recuperar a senha sozinhas quando
    o envio por e-mail subir. Não há verificação de posse ainda — o próprio
    fluxo de recuperação a fará, ao exigir que o link chegue na caixa.
    """
    usuario = usuario_atual(request)
    email = body.email.strip()
    erro = validar_email(email)
    if erro:
        raise HTTPException(400, erro)
    if await atualizar_email_usuario(usuario, email) == "email":
        raise HTTPException(409, "Este e-mail já está em uso por outra conta.")
    atualizar_cache_usuarios(await carregar_usuarios())
    logger.info("conta: e-mail atualizado — usuario=%s", usuario)
    return {"ok": True, "email": email}


class VerComoRequest(BaseModel):
    alvo: str | None = None     # operador a visualizar; vazio/None = voltar a si


@app.post("/ver-como")
async def ver_como(body: VerComoRequest, request: Request):
    """Define (ou limpa) o operador que o dono está visualizando.

    Só donos podem assumir a visão dos próprios operadores (`pode_ver_como`).
    Grava um cookie assinado; as rotas de dados leem o dono efetivo dele."""
    real = usuario_atual(request)
    alvo = (body.alvo or "").strip()
    if not alvo or alvo == real:
        resp = JSONResponse({"ok": True, "dono_efetivo": real})
        resp.delete_cookie(VER_COMO_COOKIE)
        return resp
    if not pode_ver_como(real, alvo):
        raise HTTPException(403, "Sem permissão para visualizar este operador.")
    resp = JSONResponse({"ok": True, "dono_efetivo": alvo})
    resp.set_cookie(
        key=VER_COMO_COOKIE,
        value=criar_token(alvo),
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=True,
    )
    return resp


@app.get("/casas")
async def listar_casas(dono: str = Depends(dono_leitura)):
    manuais = {
        _casa_display(p.stem.removeprefix("CASA_"))
        for p in CASAS_DIR.glob("CASA_*.md")
        if p.stem != "CASA_MODELO"
    }
    # inclui casas inativas importadas (têm parceiros/dados, mas não têm manual)
    com_dados = set(await casas_com_parceiros(dono))
    dominios = await get_casas_dominios(dono)
    casas = sorted(manuais | com_dados)
    # `captura` = as casas DESTA resposta que o SharpenUp lê por API, na MESMA grafia em
    # que elas vão em `casas`. É subconjunto, não lista paralela: o front compara por
    # igualdade e não normaliza nada — `casa` é TEXTO e cada grafia é uma casa diferente
    # no sistema, então quem sabe converter é `_display_to_key`, que mora aqui.
    captura = [c for c in casas if _captura.casa_tem_captura(_display_to_key(c))]
    # `ficha` (s450): as casas desta resposta em que o print é recusado (`casa_com_ficha`),
    # na mesma grafia de `casas`, pelo mesmo motivo do `captura`.
    ficha = [c for c in casas if _captura.casa_com_ficha(_display_to_key(c))]
    return {"casas": casas, "dominios": dominios, "captura": captura, "ficha": ficha}


class CasaMetaRequest(BaseModel):
    casa: str
    dominio: str = ""


@app.post("/casas/meta")
async def salvar_casa_meta(body: CasaMetaRequest, dono: str = Depends(dono_efetivo)):
    """Salva o domínio de uma casa (por dono) para o favicon (Fase 2)."""
    await set_casa_dominio(dono, body.casa.strip(), body.dominio.strip())
    return {"ok": True}


@app.get("/extracoes/log")
async def extracoes_log(dias: int = 1, casa: str = "", so_aviso: bool = False,
                        dono: str = Depends(dono_efetivo), usuario: str = Depends(usuario_atual)):
    """Página de Logs (s433): uma linha por extração do dono, mais nova primeiro. A parte
    do motor (caminho de cada aposta, notas da IA, custo) só sai para o admin."""
    dias = max(1, min(90, dias))
    return {"extracoes": await listar_extracoes(dono, dias, casa.strip(), so_aviso,
                                                admin=eh_admin(usuario))}


@app.get("/uso/tokens")
async def uso_tokens_endpoint(dias: int = 30, dono: str = Depends(usuario_atual)):
    """Resumo de uso/custo de tokens dos últimos `dias`. Admin (`usuarios.role`)
    vê a carteira inteira (todos os donos, com quebra por dono); os demais veem só
    o próprio uso. Base p/ afiar o custo e priorizar parsers determinísticos."""
    dias = max(1, min(365, dias))
    return await uso_resumo(dono, dias, todos=eh_admin(dono))


# ── Ponte de captura (extensão ⇄ dashboard) ───────────────────────────────────
# Modelo de pareamento: o dashboard gera um código curto ligado a (dono, casa,
# parceiro); a extensão troca o código por um token e passa a enviar capturas;
# o dashboard faz poll e injeta na área de colar. Lógica/registro em captura.py.

class ParearRequest(BaseModel):
    casa: str
    parceiro: str = ""
    confirmar_arquivada: bool = False   # s453: o dono confirmou processar em conta arquivada


async def _trava_conta_arquivada(dono: str, casa: str, parceiro: str, confirmado: bool) -> None:
    """Conta ARQUIVADA não recebe aposta nova sem o dono confirmar (s453, pedido do Feca).

    O caso: em 13/11/2026 a captura da 1win caiu na `Feca [Eu]`, arquivada desde 28/10, porque a
    tela de Extração aceita as duas abas (s381). A Ficha gravou 13 apostas lá antes de alguém
    notar, e a marca de "já lido" deixou 4 liquidações presas na conta certa. Medido em 60 dias:
    3 capturas na conta errada, 2 delas numa ARQUIVADA de nome quase igual (`eu` × `Eu`).

    Duas portas, porque a Ficha grava pela sessão da extensão sem passar pelo `/extrair`: o
    pareamento (`/captura/parear`) e o `/extrair`. A tela pergunta antes (`shConfirm`) e manda
    `confirmar_arquivada`; o 409 aqui é a rede para quem chega sem a pergunta. Confirmar não
    reativa a conta: arquivar continua sendo decisão de cadastro."""
    if confirmado:
        return
    arq = await conta_arquivada(dono, casa, parceiro)
    if arq is None:
        return
    quando = arq["arquivada_em"]
    desde = f" desde {quando:%d/%m/%Y}" if quando else ""
    raise HTTPException(409, f"A conta {parceiro.strip()} está arquivada{desde}. Confirme na tela "
                             "para processar novas apostas nela, ou escolha outra conta.")


@app.post("/captura/parear")
async def captura_parear(req: ParearRequest, dono: str = Depends(usuario_atual)):
    """Dashboard cria a sessão de pareamento. Usa o dono REAL (dado novo vai para
    quem está logado — mesma regra de /extrair)."""
    casa_key = _display_to_key(req.casa)
    await _trava_conta_arquivada(dono, casa_key, req.parceiro or "", req.confirmar_arquivada)
    sess = await _captura.criar_sessao_dur(dono, _casa_display(casa_key), casa_key, (req.parceiro or "").strip())
    return {"sessao_id": sess.sessao_id, "codigo": sess.codigo, "modo": sess.modo,
            "casa": sess.casa, "parceiro": sess.parceiro}


def _ack_lista(ack: Optional[str]) -> list[str] | None:
    """`?ack=` ausente = dashboard antigo (entrega única). Presente, mesmo vazio = o
    dashboard confirma o que recebeu, e o que ele não confirmar volta a ser entregue."""
    if ack is None:
        return None
    return [x for x in (ack or "").split(",") if x.strip()][:200]


@app.get("/captura/sessao/{sessao_id}")
async def captura_poll(sessao_id: str, dono: str = Depends(usuario_atual),
                       ack: Optional[str] = None):
    """Poll do dashboard: estado da conexão + capturas pendentes.

    s459: com `?ack=<ids>` a captura só sai da fila quando o dashboard confirma que a
    recebeu (a resposta perdida num deploy ou numa queda de rede não a apaga mais)."""
    sess = await _captura.sessao_por_id_dur(sessao_id)
    if not sess or sess.dono != dono:
        raise HTTPException(404, "Sessão de captura não encontrada.")
    pend = await _captura.entregar_capturas(sess, _ack_lista(ack))
    return {
        "conectado": sess.conectado,
        "modo": sess.modo, "casa": sess.casa, "parceiro": sess.parceiro,
        # Sinal de versão para o extrator marcar "ponte desatualizada". Só afirma
        # desatualizado depois que a extensão conectou (senão o slot recém-criado,
        # ainda sem ponte, apareceria falsamente velho).
        "versao_ext": sess.versao_ext,
        "versao_atual": _versao_extensao(),
        "desatualizada": versao_desatualizada(sess.versao_ext) if sess.conectado else False,
        "capturas": [
            {"id": c.id, "tipo": c.tipo, "media_type": c.media_type, "data": c.data}
            for c in pend
        ],
    }


@app.post("/captura/sessao/{sessao_id}/encerrar")
async def captura_encerrar(sessao_id: str, dono: str = Depends(usuario_atual)):
    sess = await _captura.sessao_por_id_dur(sessao_id)
    if sess and sess.dono == dono:
        await _captura.encerrar_dur(sessao_id)
    return {"ok": True}


class ConectarRequest(BaseModel):
    codigo: str
    versao: str = ""              # versão da extensão (p/ detectar instalação antiga)


@app.post("/captura/conectar")
async def captura_conectar(req: ConectarRequest):
    """Extensão troca o código curto pelo token de envio + metadados do slot.
    Isenta do guarda CSRF (Origin da casa/extensão); autentica pelo código."""
    sess = await _captura.conectar_dur(req.codigo)
    if not sess:
        raise HTTPException(404, "Código inválido ou expirado.")
    await _captura.registrar_versao_dur(sess, req.versao)
    _cobrar_versao_minima(sess.casa_key, req.versao, sess.casa)
    return {"token": sess.token_ext, "casa": sess.casa, "parceiro": sess.parceiro,
            "modo": sess.modo, "dono": sess.dono,
            "versao_atual": _versao_extensao(), "desatualizada": versao_desatualizada(req.versao)}


class ValidarRequest(BaseModel):
    token: str
    versao: str = ""              # versão da extensão (p/ detectar instalação antiga)


@app.post("/captura/validar")
async def captura_validar(req: ValidarRequest):
    """Extensão valida o token AO ABRIR o popup: a sessão vive em memória (TTL + some no
    restart do servidor), mas o token fica salvo na extensão → sem isto o popup mostrava
    'conectado' com a sessão já morta. 401 = sessão inexistente/expirada (o popup limpa o
    token órfão e volta a parear). Isenta do guarda CSRF; autentica pelo token."""
    sess = await _captura.sessao_por_token_dur(req.token)
    if not sess:
        raise HTTPException(401, "Sessão de captura expirada.")
    await _captura.registrar_versao_dur(sess, req.versao)
    _cobrar_versao_minima(sess.casa_key, req.versao, sess.casa)
    # 7.6 (s460, auditoria EXT A6): a janela da captura era 30 dias fixos no cliente, sem
    # relação com a última leitura daquela conta. Quem volta depois de 3 meses capturava 30 e
    # perdia os 60 do meio. O servidor sabe quando leu esta conta pela última vez; a extensão
    # usa o MAIOR entre a janela do usuário e este número. None = conta sem nada gravado.
    try:
        horizonte = await horizonte_da_conta(sess.dono, sess.casa, sess.parceiro)
    except Exception:  # noqa: BLE001 — sem o número, vale a janela do usuário, como antes
        logger.warning("horizonte da conta indisponível: %s %s/%s", sess.dono, sess.casa,
                       sess.parceiro, exc_info=True)
        horizonte = None
    return {"ok": True, "casa": sess.casa, "parceiro": sess.parceiro,
            "modo": sess.modo, "dono": sess.dono, "horizonte_dias": horizonte,
            "versao_atual": _versao_extensao(), "desatualizada": versao_desatualizada(req.versao)}


# ── Trava de captura na conta ERRADA (s388) ────────────────────────────────────
# A conta de destino vem do PAREAMENTO, e nenhum inject olha quem está logado na casa.
# Capturar com a conta X pareada e a casa logada na Y gravava o histórico de Y dentro de
# X, sem erro: com código, a assinatura inclui `parceiro`, então nada é sobrescrito e o
# único sintoma é a Caixa de X parar de fechar. Quatro vezes medidas (s266, s267, s370,
# s388; `BACKLOG 4.13`), todas consertadas à mão depois que alguém percebeu.
#
# O sinal é o código, que é único na casa: se a MAIORIA dos códigos do lote já mora
# noutra conta do mesmo dono e casa, o lote é daquela conta. Na s388 foram 73 de 73; na
# s370, 229 de 235. Maioria, e não "qualquer um", porque há bases com código gravado nas
# duas contas por captura errada antiga (28/09: germano/Bet365, 4 de 11 num lote); ali o
# lote é da conta que capturou, e recusá-lo impediria justamente a captura certa.
#
# ⚠️ Limite conhecido: não pega a 1ª captura da conta Y (ela ainda não tem nada gravado
# para comparar). Essa metade é da extensão, por identidade da casa (`BACKLOG 4.13`).
#
# Fail-OPEN: se a consulta falhar, o lote passa. A trava protege contra erro de operação
# raro; derrubar toda captura quando o banco soluça seria trocar um defeito por outro.
#
# s453: a regra mora em `captura.conta_errada`, porque o CRU da Ficha (`/captura/ficha`) grava
# aposta sem passar por aqui. Foi por lá que 13 apostas da 1win entraram na `Feca [Eu]`.
_conta_errada = _captura.conta_errada


async def _checar_conta_errada(sess, texto: str) -> None:
    """Levanta 409 quando o lote de texto é de outra conta (ver `_conta_errada`)."""
    codigos = codigos_do_texto(texto)
    if not codigos:
        return   # print, texto sem marcador: não há o que comparar
    try:
        por_conta = await codigos_em_outra_conta(codigos, sess.dono, sess.casa, sess.parceiro)
    except Exception:
        logger.exception("trava de conta errada: consulta falhou, lote segue · %s/%s/%s",
                         sess.dono, sess.casa, sess.parceiro)
        return
    achado = _conta_errada(len(codigos), por_conta)
    if not achado:
        return
    conta, n = achado
    logger.warning("trava de conta errada: %d de %d códigos já são da conta %r · lote "
                   "recusado para %s/%s/%s", n, len(codigos), conta,
                   sess.dono, sess.casa, sess.parceiro)
    # s459 (auditoria de 17/11, TRAVAS A1): quando a "outra conta" está ARQUIVADA, a mensagem
    # antiga mandava parear nela, e lá a trava de conta arquivada pedia confirmação: um beco
    # para quem reorganizou as contas e voltou meses depois. A mensagem agora diz o que é.
    arq = None
    try:
        arq = await conta_arquivada(sess.dono, sess.casa, conta)
    except Exception:
        arq = None
    if arq is not None:
        raise HTTPException(
            409,
            f"Conta incompatível: {n} de {len(codigos)} bilhetes desta captura já estão na "
            f"conta {conta}, que está ARQUIVADA. Se a {sess.casa} logada é a mesma conta, "
            f"desarquive {conta} e capture nela (ou renomeie {conta} para {sess.parceiro} em "
            f"Contas). Se é outra conta, confira qual login está aberto na {sess.casa}.",
        )
    # s471: a mensagem mandava "gerar o código da conta certa e clicar em Reenviar", mas desde
    # a fila 7.2 (s460) o Reenviar só manda para a MESMA conta da rodada: pareado na conta
    # certa, o guardado nem aparece. A saída real é copiar de novo na conta certa.
    raise HTTPException(
        409,
        f"Conta incompatível: {n} de {len(codigos)} bilhetes desta captura já são da "
        f"conta {conta}, não da {sess.parceiro}. Confira qual conta está logada na "
        f"{sess.casa}: conecte a extensão na conta certa e copie os bilhetes de novo.",
    )


@app.post("/captura/enviar")
async def captura_enviar(
    token: str = Form(...),
    tipo: str = Form("imagem"),
    texto: Optional[str] = Form(None),
    imagem: Optional[UploadFile] = File(default=None),
    origem: Optional[str] = Form(None),
    versao: str = Form(""),
    parcial: str = Form(""),
):
    """Extensão envia uma captura (print ou texto). Autentica pelo token de sessão.
    Isenta do guarda CSRF."""
    sess = await _captura.sessao_por_token_dur(token)
    if not sess:
        raise HTTPException(401, "Token de captura inválido ou expirado.")
    await _captura.registrar_versao_dur(sess, versao)
    _cobrar_versao_minima(sess.casa_key, versao, sess.casa)

    # Amarração casa↔site (backstop do servidor): se a captura veio do site de uma casa
    # CONHECIDA diferente da casa da sessão, rejeita — impede gravar (ex.) Superbet no slot
    # da Betfair, mesmo com o cliente adulterado. Origem desconhecida (casa de print) → passa.
    if origem:
        casa_origem = _captura.casa_de_host(origem)
        # ⚠ Comparação EXATA — só funciona porque cada casa tem UMA chave. Se um dia duas
        # chaves apontarem para o mesmo host (foi o caso da Pitaco na s270, enquanto as
        # grafias `PITACO` e `REIDOPITACO` conviviam), `casa_de_host` devolve sempre a
        # primeira e este `!=` rejeita com 409 quem capturou do site CERTO — erro impossível
        # de entender para o operador. Naquele caso a saída foi unificar a grafia; se
        # reaparecer, a alternativa é uma tabela de equivalência aqui.
        if casa_origem and casa_origem != (sess.casa_key or "").upper():
            raise HTTPException(
                409,
                f"Casa incompatível: a captura veio de {origem}, mas a conexão é "
                f"{sess.casa}. Gere um código de pareamento para a casa certa.",
            )

    # 6.5 (s460): a extensão declara a rodada PARCIAL (erro do inject com bilhetes já colhidos).
    # Fica no log da captura: o texto não muda, e o servidor sabe que faltou parte.
    if parcial:
        logger.warning("captura PARCIAL: %s %s/%s · %s", sess.dono, sess.casa, sess.parceiro,
                       parcial[:300])
    try:
        if tipo == "texto":
            if not (texto and texto.strip()):
                raise HTTPException(400, "Texto vazio.")
            await _checar_conta_errada(sess, texto)
            ok = await _captura.adicionar_captura_dur(sess, "texto", "", texto)
        else:
            if imagem is None:
                raise HTTPException(400, "Imagem ausente.")
            ctype = (imagem.content_type or "").lower()
            if ctype not in _ALLOWED_IMG_TYPES:
                raise HTTPException(400, f"Tipo de imagem não suportado: {ctype or 'desconhecido'}.")
            raw = await imagem.read()
            if len(raw) > _MAX_IMG_BYTES:
                raise HTTPException(413, "Imagem excede o limite de 12 MB.")
            ok = await _captura.adicionar_captura_dur(
                sess, "imagem", ctype, base64.standard_b64encode(raw).decode())
    except _captura.SessaoEncerrada:
        # 2.6 (s460): 401, o mesmo de token expirado, porque é o que a extensão já trata:
        # guarda o texto, limpa o token e pede para reconectar e reenviar.
        logger.warning("captura para sessão encerrada no dashboard: %s %s/%s · recusada",
                       sess.dono, sess.casa, sess.parceiro)
        raise HTTPException(401, "A conexão foi encerrada no dashboard enquanto a captura "
                                 "chegava. Nada foi perdido: reconecte e clique em Reenviar.")

    if not ok:
        raise HTTPException(429, "Fila de capturas cheia — processe no dashboard antes de enviar mais.")
    return {"ok": True}


def _pdf_para_blocos_imagem(raw: bytes, nome: str) -> list[dict]:
    """Renderiza cada página de um PDF em PNG e devolve blocos de imagem no formato
    do payload da Anthropic (base64). Reaproveita todo o pipeline de imagem: cada
    página vira um "screenshot" como se tivesse sido colado. Import de fitz (PyMuPDF)
    é preguiçoso — se a lib faltar, o erro é claro em vez de derrubar o boot do app.

    Blindagem (uma página ruim NÃO pode derrubar o request com 500):
    - zoom adaptativo: página grande (pôster/export largo) cai de resolução para caber
      em _PDF_MAX_LONG_PX — sem isso o bitmap explode e trava/estoura memória;
    - cada página é renderizada em try/except: página que falha é pulada, não aborta;
    - se NENHUMA página rende, devolve 400 limpo em vez de estourar."""
    try:
        import fitz  # PyMuPDF
    except ImportError:
        raise HTTPException(500, "Suporte a PDF indisponível no servidor (PyMuPDF ausente).")

    try:
        doc = fitz.open(stream=raw, filetype="pdf")
    except Exception:
        raise HTTPException(400, f"PDF ilegível ou corrompido: '{nome}'.")

    # PDF com senha: tenta abrir sem senha; se exigir, erro claro (não 500).
    if getattr(doc, "needs_pass", False):
        if not doc.authenticate(""):
            doc.close()
            raise HTTPException(400, f"PDF '{nome}' está protegido por senha — remova a proteção e reenvie.")

    if doc.page_count > _MAX_PDF_PAGES:
        n = doc.page_count
        doc.close()
        raise HTTPException(413, f"PDF '{nome}' tem {n} páginas; máximo de {_MAX_PDF_PAGES} por envio. Divida o extrato em partes menores.")

    blocos: list[dict] = []
    falhas = 0
    try:
        for i in range(doc.page_count):
            try:
                pagina = doc[i]
                rect = pagina.rect
                lado_maior_pt = max(rect.width, rect.height) or 1.0
                # zoom-alvo 2.0x, mas nunca a ponto de o lado maior passar de _PDF_MAX_LONG_PX.
                zoom = min(_PDF_RENDER_ZOOM, _PDF_MAX_LONG_PX / lado_maior_pt)
                zoom = max(zoom, 0.5)  # piso: página gigantesca ainda sai legível
                pix = pagina.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
                png = pix.tobytes("png")
                blocos.append({
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/png",
                        "data": base64.standard_b64encode(png).decode(),
                    },
                })
            except Exception:
                falhas += 1
                logger.exception("pdf '%s': falha ao renderizar página %d (pulada)", nome, i + 1)
    finally:
        doc.close()

    if not blocos:
        raise HTTPException(400, f"Não foi possível renderizar nenhuma página do PDF '{nome}'.")
    if falhas:
        logger.warning("pdf '%s': %d página(s) pulada(s) por erro de renderização", nome, falhas)
    return blocos


async def _com_triagem(fluxo, triagem: dict):
    """O mesmo fluxo SSE do `/extrair`, com a contagem da barra de progresso na frente."""
    yield f"data: {json.dumps({'triagem': triagem})}\n\n"
    async for ev in fluxo:
        yield ev


_NOTAS_RE = re.compile(r"##\s*Notas Cr[ií]ticas\s*\n([\s\S]*?)(?=##\s|$)")


def _avisos_do_done(d: dict) -> list[str]:
    """Os avisos que pedem ação, na língua do usuário (página de Logs, s433). São os mesmos
    que o card da extração já mostrava: parte não lida e descrição de outro bilhete."""
    avisos = []
    cob = d.get("cobertura") or {}
    if cob.get("faltantes"):
        avisos.append(f"{len(cob['faltantes'])} aposta(s) do texto não foram lidas: processe de novo")
    if d.get("chunks_falhos"):
        avisos.append("parte do lote falhou: processe de novo")
    fid = d.get("fidelidade") or {}
    if fid.get("restantes"):
        avisos.append(f"{fid['restantes']} aposta(s) com descrição que parece de outro bilhete: confira")
    if d.get("fora_moeda"):
        avisos.append(f"{d['fora_moeda']} aposta(s) em conta de real: ainda não suportada nesta casa")
    return avisos


async def _com_log(fluxo, dono: str, casa: str, parceiro: str, contagem: dict, t0: float):
    """Passa o fluxo do `/extrair` adiante e grava a linha da página de Logs quando ele fecha
    (`done` ou `error`). O id volta dentro do `done` (`log_id`) para o `/salvar` completar a
    linha. Falha ao gravar não toca o fluxo: o pior caso é a extração sem linha no log."""
    async for ev in fluxo:
        if ev.startswith("data: ") and ('"done"' in ev or '"error"' in ev):
            try:
                d = json.loads(ev[6:])
            except ValueError:
                d = None
            if isinstance(d, dict) and (d.get("done") or d.get("error")):
                # s465: as travas de entrada contam ANTES do gerador que fecha o fluxo (são três
                # caminhos até o `done`); a contagem entra aqui, num lugar só, para a tela.
                fora = contagem.get("fora_travas") or {}
                if d.get("done") and fora:
                    import travas_entrada as _travas
                    d["fora_idade"] = fora.get(_travas.IDADE, 0)
                    d["fora_moeda"] = fora.get(_travas.MOEDA, 0)
                avisos = [] if d.get("error") else _avisos_do_done(d)
                m = _NOTAS_RE.search(d.get("resultado") or "")
                log_id = await registrar_extracao(
                    dono, casa, parceiro, total=contagem.get("total"),
                    prontas=(contagem["total"] - contagem["para_ia"]) if "total" in contagem else None,
                    para_ia=contagem.get("para_ia"), segundos=time.monotonic() - t0,
                    situacao="erro" if d.get("error") else ("aviso" if avisos else "ok"),
                    avisos=[d["error"]] if d.get("error") else avisos,
                    motivos=contagem.get("motivos"), notas=(m.group(1).strip() if m else ""),
                    modelo=d.get("modelo") or "", tokens=d.get("tokens"))
                if d.get("done") and log_id:
                    d["log_id"] = log_id
                if d.get("done") and (log_id or fora):
                    ev = f"data: {json.dumps(d)}\n\n"
        yield ev


@app.post("/extrair")
async def extrair(
    casa: str = Form(...),
    parceiro: str = Form(""),
    modelo: str = Form(DEFAULT_MODEL),
    texto: Optional[str] = Form(None),
    csv_content: Optional[str] = Form(None),
    imagens: list[UploadFile] = File(default=[]),
    pdfs: list[UploadFile] = File(default=[]),
    xls_file: Optional[UploadFile] = File(default=None),
    data_referencia: Optional[str] = Form(None),
    confirmar_arquivada: str = Form(""),   # s453: "1" = o dono confirmou a conta arquivada
    # Criação de dado NOVO usa o dono REAL (usuario_atual), não dono_efetivo: em
    # modo "ver como operador", uma extração nova vai para a base de quem está
    # LOGADO, nunca para a do operador visualizado — evita poluir a base alheia por
    # engano (o cookie de "ver como" dura 30 dias). Gestão de dado existente
    # (deletar/editar/listar) segue em dono_efetivo. Decisão do Feca, sessão 82.
    dono: str = Depends(usuario_atual),
):
    if modelo not in ALLOWED_MODELS:
        raise HTTPException(400, f"Modelo não permitido. Opções: {ALLOWED_MODELS}")
    t0_extrair = time.monotonic()   # tempo da linha da página de Logs (s433)

    # Teto do visitante da demonstração. Vem ANTES de qualquer leitura de
    # arquivo: a chamada à IA é o que custa, e recusar depois de processar o
    # upload gastaria banda e memória à toa. 429 (e não 403) porque é limite de
    # uso, e é o código que o front já sabe mostrar.
    if auth_mod.eh_trial(dono):
        gastas = await extracoes_do_trial(dono)
        if gastas >= auth_mod.TRIAL_MAX_EXTRACOES:
            raise HTTPException(429, (
                f"Você usou as {auth_mod.TRIAL_MAX_EXTRACOES} extrações da "
                "demonstração. Fale com a gente para liberar uma conta."))

    casa_key = _display_to_key(casa)
    if not casa_key.strip():
        raise HTTPException(400, "Casa não informada.")
    await _trava_conta_arquivada(dono, casa_key, parceiro, confirmar_arquivada == "1")
    # s450: casa com Ficha não aceita print nem PDF, antes de ler arquivo e de chamar a IA. A
    # aposta entra pela extensão (cru, sem IA); texto colado continua. As `.bet.br` ficam fora.
    if _captura.casa_com_ficha(casa_key) and (any(f.filename for f in imagens)
                                              or any(f.filename for f in pdfs)):
        raise HTTPException(400, _captura.MSG_PRINT_BLOQUEADO)
    # Modo cego (Fase 2 worldwide): casa sem CASA_*.md NÃO é mais rejeitada —
    # a extração roda só com os masters globais e o sistema aprende pelo uso.
    # (build_system já lida com a ausência do manual.)

    base_content: list[dict] = []

    if len(imagens) > _MAX_IMGS:
        raise HTTPException(413, f"Máximo de {_MAX_IMGS} imagens por envio.")

    total_bytes = 0
    for img in imagens:
        ctype = (img.content_type or "").lower()
        if ctype not in _ALLOWED_IMG_TYPES:
            raise HTTPException(400, f"Tipo de imagem não suportado: {ctype or 'desconhecido'}.")
        raw = await img.read()
        total_bytes += len(raw)
        if len(raw) > _MAX_IMG_BYTES:
            raise HTTPException(413, f"Imagem '{img.filename}' excede o limite de 12 MB.")
        if total_bytes > _MAX_TOTAL_BYTES:
            raise HTTPException(413, "Tamanho total das imagens excede 60 MB.")
        base_content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": ctype,
                "data": base64.standard_b64encode(raw).decode(),
            },
        })

    # PDFs → cada página vira um bloco de imagem, no mesmo caminho das colagens.
    # A renderização é CPU-bound (síncrona); roda em thread para NÃO travar o event
    # loop enquanto converte um extrato de muitas páginas (seguraria os outros requests).
    _tem_pdf = False   # D50: o registro separa 'pdf' de 'print' (`_caminho_do_lote`)
    for pdf in pdfs:
        raw = await pdf.read()
        if not raw:
            continue
        if len(raw) > _MAX_PDF_BYTES:
            raise HTTPException(413, f"PDF '{pdf.filename}' excede o limite de 25 MB.")
        blocos = await asyncio.to_thread(_pdf_para_blocos_imagem, raw, pdf.filename or "arquivo.pdf")
        for b in blocos:
            total_bytes += (len(b["source"]["data"]) * 3) // 4  # tamanho aprox. do PNG decodificado
            if total_bytes > _MAX_TOTAL_BYTES:
                raise HTTPException(413, "Tamanho total das imagens excede 60 MB.")
        base_content.extend(blocos)
        _tem_pdf = _tem_pdf or bool(blocos)

    # Teto combinado: imagens coladas + páginas de PDF não passam de _MAX_PDF_PAGES
    # (cada uma vira um chunk potencial na extração).
    _n_imgs = sum(1 for b in base_content if b.get("type") == "image")
    if _n_imgs > _MAX_PDF_PAGES:
        raise HTTPException(413, f"Máximo de {_MAX_PDF_PAGES} imagens/páginas por envio (recebidas {_n_imgs}).")

    xls_skipped = 0
    fora_corte = 0
    fora_travas: dict = {}   # {motivo: n} das travas de entrada (s465)
    contagem: dict = {}   # preenchida pelo pré-dedup: vira o evento `triagem` (s433)

    if texto:
        # Corte de histórico da casa (ver `_corte_historico_text`): sai ANTES do pré-dedup e
        # antes da IA. O que é anterior ao corte não se lê, não se paga e não se grava — e
        # é isto que faz a exclusão do histórico velho sobreviver à próxima captura.
        # Contado à parte de `xls_skipped` de propósito: "ignorada porque já está salva" e
        # "ignorada porque é anterior ao corte" são coisas diferentes na tela.
        texto, fora_corte = _corte_historico_text(texto, dono, _casa_display(casa_key))
        # Travas de entrada (s465): D51 (finalizada há mais de 12 meses) e moeda sem escala medida. Mesmo
        # lugar do corte, pelo mesmo motivo: o que sai aqui não se lê, não se paga e não se
        # grava. A marca na virada vem ANTES do pré-dedup: a rota do cru deste mesmo lote já
        # decidiu esses códigos como `ia` (Ficha recusada), e sem a marca eles virariam aviso
        # de "não lida" (`virada._pendentes`) ou "sem linha" (`_marcar_sem_linha`).
        texto, barrados, fora_travas = _travas_de_entrada(texto, casa_key)
        if barrados:
            import virada as _virada
            await _virada.marcar_barradas(dono, casa_key, barrados)

    if texto:
        # Betano (texto): pré-dedup por ID antes de chamar o modelo — descarta
        # bilhetes já liquidados no banco e duplicatas de scroll dentro do colar.
        # Betfair via CAPTURA (bf_inject) usa o mesmo marcador [Código: O/…] → entra na
        # pré-dedup. A Bet365 (b3_inject) também emite [Código: BR…] → entra (descarta os já
        # RESOLVIDOS no banco antes de gastar IA; abertos sem código são sempre mantidos). A KTO
        # (kto_inject, API Kambi) emite [Código: <couponRef>] → entra pelo mesmo caminho. O
        # legado texto+extrato (sem [Código:]) fica de fora (é dedupado depois). A lista de
        # casas é a MESMA do chunking (`_CASAS_MARCADOR_CODIGO`) — as duas andam juntas, e
        # mantê-las como tuplas separadas foi o que deixou a Pinnacle fora das duas.
        # Só descarta o que está `resolvida` no banco: bilhete ABERTO segue sendo reprocessado,
        # senão nunca seria atualizado ao liquidar (ver `get_codigos_resolvidos`).
        if casa_key.upper() in _CASAS_MARCADOR_CODIGO or \
           (casa_key.upper() == "BETFAIR" and "[Código:" in texto):
            # Mesmo marcador [Código: ...] → pré-dedup por ID (descarta bilhetes já
            # liquidados no banco + duplicatas de scroll dentro do colar). A Betano migrou
            # p/ ingestão por API (bn_inject) e passou a usar o mesmo marcador das outras.
            # A conta entra no filtro: "já resolvido" passa a valer só NESTA conta. O nome
            # vem do formulário e pode estar velho se a conta foi renomeada no meio do
            # caminho — o pior caso é não pular nada (a IA reprocessa e o UPSERT dedupa),
            # nunca esconder bilhete, que era o modo de falha antigo.
            texto, n_skip = await _dedup_superbet_text(
                texto, dono, _casa_display(casa_key), parceiro, casa_key=casa_key,
                info=contagem, barrados=barrados, fora_travas=fora_travas)
            xls_skipped += n_skip
            if (n_velhas := contagem.pop("velhas_ficha_n", 0)):
                import travas_entrada as _travas
                fora_travas = {**fora_travas,
                               _travas.IDADE: fora_travas.get(_travas.IDADE, 0) + n_velhas}
        if texto:
            base_content.append({"type": "text", "text": texto})
    elif fora_travas:
        # Lote inteiro barrado (s465): sem texto não há pré-dedup, e a casa virada ficaria sem a
        # linha do `virada_log` desta captura, que é onde as travas são medidas.
        import virada as _virada
        if _virada.virada(casa_key):
            _fire(_virada.registrar(dono, casa_key.upper(), 0, 0, 0, 0, 0,
                                    fora_travas=fora_travas))
    if fora_travas:
        # Página de Logs (`extracao_log.motivos`) mede as travas em TODA casa, virada ou não; o
        # pré-dedup grava `motivos` por cima, então a soma vem depois dele. O `done` leva as
        # contagens para a tela (`_com_log`).
        contagem["motivos"] = {**(contagem.get("motivos") or {}), **fora_travas}
        contagem["fora_travas"] = fora_travas

    betfair_dates: dict | None = None
    if csv_content:
        if casa_key.upper() == "BETFAIR":
            # Join determinístico no CÓDIGO: parseia o extrato → mapa ID→data. O CSV NÃO
            # vai pro modelo (fim do payload gigante + network error); os bilhetes viram
            # texto normal, fatiado/paralelo, e a data é preenchida depois pelo ID.
            betfair_dates = _parse_betfair_csv(csv_content)
            logger.info("betfair: extrato com %d datas (join por ID no codigo)", len(betfair_dates))
        else:
            base_content.append({"type": "text", "text": f"DADOS CSV:\n{csv_content}"})

    if xls_file:
        raw = await xls_file.read()
        if len(raw) > _MAX_XLS_BYTES:
            raise HTTPException(413, "Arquivo XLS excede o limite de 20 MB.")
        xls_text, n_skip = await _parse_xls(raw, dono, _casa_display(casa_key), parceiro)
        xls_skipped += n_skip
        if xls_text:
            base_content.append({"type": "text", "text": xls_text})

    # Barra de progresso (s433): "N de M prontas" logo no 1º evento. Só quando a conta é
    # conhecida, que é o lote de texto com marcador de código e SEM imagem; com print ou
    # planilha o total não existe antes da IA ler, e a tela mostra a barra sem número.
    triagem = None
    if "total" in contagem and not any(b.get("type") == "image" for b in base_content) \
            and not xls_file:
        triagem = {"total": contagem["total"],
                   "prontas": max(0, contagem["total"] - contagem["para_ia"]),
                   "lendo": contagem.get("lendo", [])}

    if not base_content:
        if xls_skipped > 0 or fora_corte > 0 or fora_travas:
            _payload = json.dumps({"done": True, "resultado": "", "modelo": modelo,
                                   "xls_skipped": xls_skipped, "fora_corte": fora_corte,
                                   "tokens": {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}})
            async def _only_skipped():
                if triagem:
                    yield f"data: {json.dumps({'triagem': triagem})}\n\n"
                yield f"data: {_payload}\n\n"
            return StreamingResponse(_com_log(_only_skipped(), dono, _casa_display(casa_key),
                                              parceiro, contagem, t0_extrair),
                                     media_type="text/event-stream",
                                     headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
        raise HTTPException(400, "Envie pelo menos uma imagem ou texto.")

    from datetime import date as _date
    ref = data_referencia or _date.today().strftime("%d/%m/%Y")
    instrucao_block = {
        "type": "text",
        "text": _INSTRUCAO.format(
            casa=_casa_display(casa_key),
            parceiro=parceiro or "(não informado)",
            data_referencia=ref,
        ),
    }

    _casa_disp = _casa_display(casa_key)

    def _gerador_de_hoje(texto_x: str | None, base_x: list[dict], caminho: str | None = None):
        """O caminho de sempre. Desligado o contrato, é chamado com (texto, base_content)
        e faz EXATAMENTE o que fazia; o contrato o chama só com os encaminhados."""
        system = build_system(casa_key)
        chunks = _build_chunks(base_x, instrucao_block, casa_key)
        use_parallel = len(chunks) > 1
        caminho = _caminho_do_lote(base_x, _tem_pdf, caminho)

        logger.info("extrair: casa=%s modelo=%s imgs=%d texts=%d chunks=%d parallel=%s",
                    casa_key, modelo,
                    sum(1 for b in base_x if b.get("type") == "image"),
                    sum(1 for b in base_x if b.get("type") == "text"),
                    len(chunks), use_parallel)

        _n_itens = len(base_x)   # imagens + blocos de texto (proxy de itens do lote)
        # PROCEDENCIA DO CODIGO (s338). Lote com imagem = o codigo da 11a coluna foi LIDO do
        # card pela IA, e num id longo ela erra quase sempre (Blaze: 53 de 55 com comprimento
        # errado). O flag viaja no `done` e volta no /salvar, onde vira a coluna `codigo_ocr`
        # -- e e ela que autoriza a captura a ADOTAR a linha depois, em vez de duplicar.
        # Lote misto (imagem + texto) conta como imagem: procedencia se decide pelo pior caso.
        _codigo_ocr = any(b.get("type") == "image" for b in base_x)
        _pensamento = _pensamento_kw(casa_key, base_x)
        if _pensamento:
            logger.info("extrair: casa=%s sem pensamento (EXTRACAO_SEM_PENSAMENTO)", casa_key)
        if use_parallel:
            return _stream_parallel(system, chunks, modelo, xls_skipped, casa_key, texto_x,
                                    dono=dono, casa=_casa_disp, n_itens=_n_itens, betfair_dates=betfair_dates,
                                    codigo_ocr=_codigo_ocr, fora_corte=fora_corte, caminho=caminho,
                                    pensamento=_pensamento, parceiro=parceiro)
        # Bet365/Betano/Betfair são feed newest-first: no chunk único, o sistema inverte p/
        # oldest→newest (ex.: 1 bilhete só, ou o fallback de texto antigo em bloco único).
        seq_reverse = casa_key.upper() in ("BET365", "BETANO", "BETFAIR")
        return _stream_sequential(system, base_x + [instrucao_block], modelo, xls_skipped, texto_x,
                                  dono=dono, casa=_casa_disp, n_itens=_n_itens, reverse_rows=seq_reverse,
                                  betfair_dates=betfair_dates, codigo_ocr=_codigo_ocr,
                                  fora_corte=fora_corte, caminho=caminho, pensamento=_pensamento,
                                  parceiro=parceiro)

    # Contrato de texto de 4 campos (s386): só com `CONTRATO_TEXTO_CASAS` ligando a casa
    # E lote que é SÓ texto — imagem, PDF, CSV e XLS seguem o caminho de sempre.
    so_texto = (bool(texto) and len(base_content) == 1
                and base_content[0].get("type") == "text" and not betfair_dates)
    if so_texto and _contrato.ligado(casa_key):
        generator = _stream_contrato(
            texto, casa_key, _casa_disp, parceiro, modelo, dono, xls_skipped, fora_corte,
            lambda t, cam: _gerador_de_hoje(t, [{"type": "text", "text": t}], cam))
    else:
        generator = _gerador_de_hoje(texto, base_content)

    if triagem:
        generator = _com_triagem(generator, triagem)
    generator = _com_log(generator, dono, _casa_disp, parceiro, contagem, t0_extrair)

    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ── Fase 2: banco de dados ────────────────────────────────────────────────────

class SalvarRequest(BaseModel):
    tsv: str
    confianca: Optional[float] = None
    casa: Optional[str] = None
    parceiro: Optional[str] = None
    # ID da conta (tabela `parceiros`). Quando vem, MANDA sobre casa/parceiro-texto: o
    # nome é lido do banco no instante da gravação. Sem isto, um rename de conta com o
    # lote em voo gravava o nome VELHO (o card carrega uma cópia rasa do parceiro, com o
    # nome congelado no clique) e os bilhetes viravam órfãos — invisíveis em todas as
    # telas, sem erro nenhum (sessão 195, Tivo: 22 bilhetes). Opcional: extensão, import,
    # Polymarket e /bilhetes/manual seguem mandando só o texto.
    parceiro_id: Optional[int] = None
    # Instante do ENVIO (clique em Extrair), ISO 8601 do cliente. Vira o criado_em do
    # lote para o feed respeitar a ordem de envio, e não a de conclusão do processamento
    # (extrações paralelas: a mais lenta salvava por último e furava a fila). Ausente/
    # inválido → fallback NOW() no banco (sync/import/extensão seguem como antes).
    submitted_at: Optional[str] = None
    # PROCEDÊNCIA DO CÓDIGO (s338): True quando a extração que gerou este TSV tinha
    # IMAGEM, ou seja, o código da 11ª coluna foi lido do card pela IA e não do
    # `[Código: …]` da captura. Vem do `done` do /extrair, que é quem sabe o que entrou
    # no lote. Vira a coluna `codigo_ocr` e é o que autoriza a Migração B' a adotar a
    # linha quando o bilhete voltar pela captura. Ausente → False (import, bot,
    # Polymarket e /bilhetes/manual não passam por OCR de código).
    codigo_ocr: bool = False
    # CARIMBO DE COLOCAÇÃO por bilhete (`{código: 20260722233620}`), lido do TEXTO CRU no
    # /extrair e transportado pelo front, igual ao `codigo_ocr`. Vira a coluna `aposta_em`.
    # Não passa pelo TSV de propósito: é campo de IDENTIDADE, e identidade transcrita por
    # IA erra (é o que o `_corrigir_codigos_fantasma` existe para consertar). Ausente →
    # `{}`, e a coluna fica nula (import, bot, Polymarket, print, casa sem carimbo).
    carimbos: Optional[dict] = None
    # MOEDAS que a casa informou no lote (s391), lidas do texto cru no /extrair
    # (`cambio.moedas_do_texto`) e transportadas pelo front, igual ao `carimbos`. Só
    # avisam: a moeda da CONTA continua mandando na conversão. Ausente → `[]`.
    moedas: Optional[list[str]] = None
    # FREEBET por bilhete (s392, `MASTER_RESULTADO §5.8`): `{código: valor}`, lido do texto
    # cru no /extrair (`freebets_do_texto`) e transportado pelo front, igual ao `carimbos`.
    # Vira a coluna `stake_freebet`. Ausente → nenhuma linha marcada (import, bot, print).
    freebets: Optional[dict] = None
    # Linha da página de Logs (s433) que o `/extrair` abriu e devolveu no `done`. O `/salvar`
    # completa novas/atualizadas nela. Ausente (bot, import, Ficha) → não toca log nenhum.
    log_id: Optional[int] = None


# Criação de dado NOVO → dono REAL (ver nota em /extrair): salva sempre na base de
# quem está logado, mesmo em modo "ver como operador". Decisão do Feca, sessão 82.
@app.post("/salvar")
async def salvar(body: SalvarRequest, dono: str = Depends(usuario_atual_ou_bot),
                 dono_view: str = Depends(dono_efetivo_ou_bot)):
    r = await gravar_tsv(body, dono, dono_view)
    if body.log_id:
        # Mesmo dono que abriu a linha no /extrair (o real, nunca o "ver como").
        await fechar_extracao(body.log_id, dono, r.get("inseridos", r.get("salvos", 0)) or 0,
                              r.get("atualizados", 0) or 0,
                              [str(a) for a in (r.get("alertas") or [])][:20])
    return r


async def gravar_tsv(body: SalvarRequest, dono: str, dono_view: str,
                     origem: str = "extracao") -> dict:
    """O `/salvar` inteiro, chamável por dentro. `origem` NÃO vem do corpo de propósito: é
    procedência, e `sync` é autoritativa no UPSERT; só código do servidor a escolhe (a
    virada da Ficha grava `ficha`, `app/virada.py`)."""
    rows = parse_tsv(body.tsv)
    if not rows:
        raise HTTPException(400, "Nenhuma linha válida encontrada no TSV.")

    # Conta pelo ID = fonte de verdade (ver nota no SalvarRequest). Busca no dono
    # EFETIVO porque é por ele que as contas são listadas ("ver como"); a gravação
    # do bilhete segue no dono REAL, como antes. Sem match, nada muda.
    casa_txt, parceiro_txt = body.casa, body.parceiro
    moeda = None
    if body.parceiro_id:
        conta = await get_parceiro(body.parceiro_id, dono_view)
        if conta:
            casa_txt, parceiro_txt = conta["casa"], conta["nome"]
            moeda = conta.get("moeda") or _cambio.BRL
    elif casa_txt:
        # Sem conta pela qual resolver (extensão, import, /salvar direto): pelo menos não
        # deixa nascer uma gêmea por caixa/espaço de uma casa já existente.
        casa_txt = await casa_oficial(casa_txt)

    # A casa gravada é a DA CONTA quando ela veio pelo ID, verbatim, e a da regra única
    # (`casa_oficial`) quando não veio (s391). Nunca o round-trip pelo registro: era ele que
    # gravava a 1ª captura da Megapari como `MegaPari`, numa casa que a conta não via. Conta
    # em grafia variante não nasce mais (criar/editar usam a regra única); a que já existia,
    # o `tools/audit_grafias.py` acusa — e enquanto existir, os bilhetes ficam VISÍVEIS nela.
    casa_key = _display_to_key(casa_txt) if casa_txt else None
    for row in rows:
        if casa_key:
            row["casa"] = casa_txt
        if parceiro_txt:
            row["parceiro"] = parceiro_txt
        row["tipster"] = ""

    # Moeda da CONTA (s390). Pelo ID quando veio; senão pelo par (casa, nome) que a
    # extensão manda em texto. Lote sem casa única (import misto) fica em R$.
    if moeda is None and casa_key and parceiro_txt:
        moeda = await moeda_da_conta(dono_view, rows[0]["casa"], parceiro_txt)
    moeda = moeda or _cambio.BRL

    # Posição de cada linha no TSV PARSEADO, antes de qualquer filtro: as recusas da
    # conversão de moeda (abaixo) precisam da mesma numeração do `validar_linhas`, que o
    # front usa para remontar o mapa código→id pelas linhas aceitas.
    for i, row in enumerate(rows, 1):
        row["_linha"] = i

    # Validação de fronteira: grava só as linhas com campo financeiro válido; as
    # malformadas (stake/odd/resultado/data presentes e ilegíveis) voltam à UI para
    # correção, sem bloquear as boas nem contaminar o P/L. Incompleta (campo vazio)
    # NÃO é rejeitada — é aposta aberta/leitura parcial, tratada como aviso.
    rows, rejeitadas = validar_linhas(rows)

    # Conta em outra moeda: a stake chega como a casa mostrou e sai em R$, pela cotação
    # do dia da aposta (`app/cambio.py`). DEPOIS da validação, que confere o número cru.
    # Sem cotação a linha é recusada pelo mesmo caminho das malformadas: gravar USDT como
    # se fosse R$ é o erro caro, e a recaptura seguinte grava o que faltou.
    alertas_cambio: list[str] = []
    # MOEDA DO CRU VENCE A DA CONTA (s417, D30). O cru guardado de cada código (`captura_crua`,
    # pelo adaptador da família) diz a moeda em que a casa mostrou a aposta; a da conta só
    # vale quando o cru não diz (regra 5A). Vale para a IA e para a Ficha: as duas passam
    # aqui. Onde as duas discordam, a linha vai na moeda do cru e o alerta aponta a conta.
    moedas_linha: dict = {}
    if casa_key and parceiro_txt and rows:
        do_cru = await moedas_do_cru(
            dono, casa_key, parceiro_txt,
            [(r.get("codigo_bilhete") or "").strip() for r in rows])
        for cod, mc in do_cru.items():
            if (m := _cambio.moeda_do_cru(moeda, mc)):
                moedas_linha[cod] = m
    if moedas_linha:
        casa_nome = rows[0].get("casa") or casa_txt or ""
        for m in sorted(set(moedas_linha.values())):
            n = sum(1 for v in moedas_linha.values() if v == m)
            alertas_cambio.append(
                f"A casa mostrou {m} em {n} aposta(s) desta captura, mas a conta "
                f"{parceiro_txt} ({casa_nome}) está cadastrada em {moeda}. Essas stakes foram "
                f"gravadas em {m}, como a casa mostrou. Se a conta é em {m}, ajuste no Painel "
                "de Contas."
            )
        logger.warning("salvar: %s %s/%s · moeda do cru diverge da conta (%s): %s",
                       dono, casa_key, parceiro_txt, moeda, moedas_linha)
        _fire(registrar_alerta_moeda(dono, casa_key, parceiro_txt, moeda, moedas_linha))
    # A casa disse uma moeda que não cabe na da conta: AVISA apontando a conta e grava
    # assim mesmo, pela moeda cadastrada. Bloquear deixaria a captura parada por uma
    # divergência que só o dono resolve; calar deixaria USDT gravado como R$ sem rastro.
    # A que o cru já resolveu (acima) não repete o aviso: ali ela NÃO foi gravada como a
    # da conta.
    resolvidas = set(moedas_linha.values())
    contra = [v for v in _cambio.moedas_contraditorias(moeda, body.moedas)
              if _cambio.moeda_do_cru(moeda, v) not in resolvidas]
    if contra and parceiro_txt:
        casa_nome = rows[0].get("casa") or casa_txt or ""
        alertas_cambio.append(
            f"A casa informou {', '.join(contra)} nesta captura, mas a conta "
            f"{parceiro_txt} ({casa_nome}) está cadastrada em {moeda}. As stakes foram "
            f"gravadas como {moeda}. Se a conta é em outra moeda, ajuste no Painel de "
            "Contas: a troca vale para as próximas capturas."
        )
    if (moeda != _cambio.BRL or moedas_linha) and rows:
        for m in sorted(({moeda} | set(moedas_linha.values())) - {_cambio.BRL}):
            try:
                await _cambio.carregar(m, _cambio.datas_do_lote(rows, body.carimbos))
            except CambioIndisponivel as exc:
                alertas_cambio.append(str(exc))
        rows, recusadas_cambio = _cambio.converter_linhas(
            rows, moeda, body.carimbos, _num_or_none, moedas_linha)
        if recusadas_cambio:
            rejeitadas = sorted(rejeitadas + recusadas_cambio, key=lambda r: r["linha"])
    for row in rows:
        row.pop("_linha", None)

    # Converte o instante de envio do cliente em datetime aware. `fromisoformat` de
    # versões antigas não aceita o sufixo 'Z' → normaliza para +00:00. Qualquer falha
    # cai em None (o banco usa NOW()).
    criado_base = None
    if body.submitted_at:
        try:
            criado_base = datetime.fromisoformat(body.submitted_at.replace("Z", "+00:00"))
        except (ValueError, TypeError):
            criado_base = None

    # Outros códigos da MESMA aposta, pelo cru guardado (s445): a Stake.com grava a aberta com o
    # UUID e devolve a liquidada com o número. O UPSERT adota a linha aberta (Migração C).
    aliases: dict = {}
    if casa_key and parceiro_txt and rows:
        aliases = await aliases_do_cru(
            dono, casa_key, parceiro_txt,
            [(r.get("codigo_bilhete") or "").strip() for r in rows])

    if rows:
        inseridos, atualizados, ids, alertas, duplicatas = await upsert_bilhetes(
            rows, dono, confianca=body.confianca, criado_base=criado_base, origem=origem,
            coproprietarios=coproprietarios(dono), codigo_ocr=body.codigo_ocr,
            carimbos=body.carimbos, freebets=body.freebets, aliases=aliases,
        )
    else:
        inseridos, atualizados, ids, alertas, duplicatas = 0, 0, [], [], {}
    alertas = alertas_cambio + alertas

    # Bilhete JUNTADO (s445, Cloudbet): a casa junta N apostas da mesma posição num card só, e a
    # captura grava uma linha por posição. As linhas que a captura anterior gravou por aposta
    # saem agora, pela lista de códigos que o CRU guardado diz (nunca pelo TSV da IA). O cru
    # sobe em paralelo ao texto: se ainda não chegou, a chegada dele (`/captura/ficha`) faz.
    if ids and casa_key and parceiro_txt:
        juntados = await absorvidos_do_cru(
            dono, casa_key, parceiro_txt,
            [(r.get("codigo_bilhete") or "").strip() for r in rows])
        if juntados:
            try:
                n_juntadas = await absorver_consolidadas(dono, casa_key, parceiro_txt, juntados)
            except Exception:  # noqa: BLE001 — o lote já está gravado; o cru tenta de novo
                logger.warning("salvar: absorção de juntadas falhou para %s/%s", dono, casa_key,
                               exc_info=True)
                n_juntadas = 0
            if n_juntadas:
                alertas.append(
                    f"{n_juntadas} aposta(s) que a captura anterior gravou uma a uma foram "
                    "juntadas no bilhete da posição, como a casa mostra. As linhas avulsas "
                    "foram para a lixeira (restauráveis por 90 dias).")

    for r in rejeitadas:
        detalhe = f" · {r['resumo']}" if r["resumo"] else ""
        alertas.append(
            f"Linha {r['linha']} não salva — {r['erro']} (valor: '{r['valor']}'){detalhe}. "
            "Corrija no bilhete e reenvie."
        )

    arquivados = 0
    if ids and (casa_txt or rows):
        # Usa o MESMO display name com que as linhas foram gravadas (acima), senão
        # o filtro do auto_arquivar não casa. Antes: _casa_display(body.casa.upper())
        # transformava "Bolsa de Aposta" em "Bolsa De Aposta" (D maiúsculo) e o
        # arquivamento silenciosamente não ocorria para casas multi-palavra.
        casa_display = _casa_display(casa_key) if casa_key else rows[0].get("casa", "")
        parceiro_nome = parceiro_txt or (rows[0].get("parceiro", "") if rows else "")
        arquivados = await auto_arquivar(casa_display, parceiro_nome, len(ids), dono)

    # Resumo do rail "Análise IA": confiança (heurística sobre as linhas) + KPIs +
    # notas estruturadas (só problemas reais). Não toca na IA de extração.
    analise = analisar_extracao(rows, duplicatas)

    # Conta em que as linhas REALMENTE caíram. O front compara com a conta ativa e grita
    # quando diverge — antes, "salvei 22" e "a grade voltou 0" conviviam sem ninguém notar.
    gravado_casa = _casa_display(casa_key) if casa_key else (rows[0].get("casa", "") if rows else "")
    gravado_parceiro = parceiro_txt or (rows[0].get("parceiro", "") if rows else "")

    return {"salvos": inseridos + atualizados, "inseridos": inseridos, "atualizados": atualizados,
            "ids": ids, "alertas": alertas, "duplicatas": duplicatas, "arquivados": arquivados,
            "analise": analise, "rejeitados": rejeitadas,
            "casa": gravado_casa, "parceiro": gravado_parceiro, "moeda": moeda}


class PolymarketSyncRequest(BaseModel):
    wallet: str
    parceiro: str


_WALLET_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")


@app.post("/polymarket/sync")
async def polymarket_sync(body: PolymarketSyncRequest, dono: str = Depends(usuario_atual)):
    """Sincroniza uma carteira Polymarket via API e salva na grade (casa='Polymarket'):
    Rota de CRIAÇÃO → usa usuario_atual (não dono_efetivo): dado novo vai para a base de
    quem está LOGADO mesmo em modo "ver como" (igual /extrair, /salvar, /bilhetes/manual),
    para não poluir a base do operador visualizado (regra da sessão 82).
    posições RESOLVIDAS (W/L/V) + posições ATIVAS como bilhete ABERTO (resultado vazio,
    sem P/L, até liquidarem). Reusa upsert/auto-arquivar — mesma resposta do /salvar."""
    wallet = (body.wallet or "").strip()
    if not _WALLET_RE.match(wallet):
        raise HTTPException(400, "Carteira inválida — informe um endereço 0x… (42 caracteres).")
    parceiro = (body.parceiro or "").strip()
    if not parceiro:
        raise HTTPException(400, "Selecione um parceiro antes de sincronizar.")

    try:
        resolvidas, ativas, caixa_dados = await coletar_sync(wallet, parceiro)
    except CambioIndisponivel as exc:
        # Mensagem controlada por nós (não vaza internals); 503 = tente de novo depois.
        raise HTTPException(503, str(exc))
    except Exception:
        logger.exception("Falha na coleta Polymarket")
        raise HTTPException(502, "Erro ao consultar a Polymarket. Tente novamente.")

    # Uma posição é OU ativa OU resolvida no mesmo snapshot, mas resolvidas vêm PRIMEIRO e
    # removemos das ativas qualquer código já resolvido: garante que uma ativa processada
    # depois nunca reseta (resultado→'') uma resolvida por coincidência de código no lote.
    cods_resolvidos = {r["codigo_bilhete"] for r in resolvidas if r.get("codigo_bilhete")}
    ativas = [a for a in ativas if a.get("codigo_bilhete") not in cods_resolvidos]
    rows = resolvidas + ativas

    if not rows:
        return {"salvos": 0, "inseridos": 0, "atualizados": 0, "ids": [],
                "alertas": ["Nenhum bilhete encontrado para esta carteira."],
                "duplicatas": {}, "arquivados": 0, "coletados": 0}

    # Carry-over: tipster atribuído a uma ativa ANTES desta feature (via a tabela
    # polymarket_ativos_tipster) acompanha o bilhete. Agora a ativa já é um bilhete aberto
    # com coluna tipster própria; manter o carry-over migra os tipsters legados para
    # `bilhetes` (a tabela é aposentada aos poucos). O upsert preserva tipster não-vazio.
    codigos = [r["codigo_bilhete"] for r in rows if r.get("codigo_bilhete")]
    salvos = await get_ativos_tipster(dono, codigos)
    for r in rows:
        t = salvos.get(r.get("codigo_bilhete", ""))
        if t:
            r["tipster"] = t

    # Mercado que ganhou uma 2ª compra: o código migra de `cid` para `cid__i` e a linha
    # antiga (código cru) some do radar do UPSERT — vira fantasma presa em "aberta".
    # Antes de gravar, herdamos o tipster dela; depois de gravar, ela é removida.
    cids_fatiados = sorted({r["codigo_bilhete"].split("__")[0] for r in rows
                            if "__" in (r.get("codigo_bilhete") or "")})
    if cids_fatiados:
        tipster_cru = await get_tipster_por_codigo(dono, "Polymarket", parceiro, cids_fatiados)
        for r in rows:
            cid = (r.get("codigo_bilhete") or "").split("__")[0]
            if not r.get("tipster") and tipster_cru.get(cid):
                r["tipster"] = tipster_cru[cid]

    inseridos, atualizados, ids, alertas, duplicatas = await upsert_bilhetes(rows, dono, origem="sync")
    # Só agora (upsert concluído) a linha de código cru pode sair: o SQL exige que as
    # fatias irmãs já existam, então um upsert que tenha falhado não apaga nada.
    fantasmas = await remover_bilhetes_supersedidos(dono, "Polymarket", parceiro, cids_fatiados)
    if fantasmas:
        alertas.append(
            f"{len(fantasmas)} linha(s) duplicada(s) removida(s): o mercado ganhou uma "
            "compra nova e a linha antiga ficou órfã do código do bilhete."
        )
    # Tipster migrado da tabela de ativas para `bilhetes`: apaga as linhas correspondentes
    # para não reinjetar (e sobrescrever uma edição da grade) no próximo re-sync.
    if salvos:
        await limpar_ativos_tipster(dono, list(salvos.keys()))
    arquivados = await auto_arquivar("Polymarket", parceiro, len(ids), dono)
    # A carteira é em dólar e o lote acima gravou a origem em dólar de cada aposta: a
    # conta passa a USD (grade com o valor original, Caixa em dólar). Depois do upsert,
    # para a conta nunca ficar em USD com apostas sem a origem.
    if await polymarket_conta_em_usd(dono, parceiro):
        alertas.append(f"A conta {parceiro} passou a ser em dólar (USD), a moeda da carteira: "
                       "a grade mostra o valor original de cada aposta.")
    caixa = await _polymarket_caixa(dono, parceiro, caixa_dados, alertas)

    return {"salvos": inseridos + atualizados, "inseridos": inseridos, "atualizados": atualizados,
            "ids": ids, "alertas": alertas, "duplicatas": duplicatas, "arquivados": arquivados,
            "coletados": len(rows), "caixa": caixa}


async def _polymarket_caixa(dono: str, parceiro: str, dados: dict, alertas: list) -> dict | None:
    """Caixa da Polymarket depois do sync (s397). Nunca derruba o sync: o que der errado
    vira ALERTA na resposta, apontando o motivo — a conferência velha continuando na tela
    sem explicação seria o silêncio que a Caixa existe para acabar."""
    if dados.get("erro"):
        logger.warning("caixa polymarket: leitura falhou: %s", dados["erro"])
        alertas.append("Caixa da Polymarket não atualizada: a leitura da carteira na blockchain "
                       "falhou. As apostas foram sincronizadas; tente de novo em alguns minutos.")
        return None
    try:
        res = await caixa_polymarket_sync(dono, parceiro, dados)
    except Exception:
        logger.exception("caixa polymarket: gravação falhou")
        alertas.append("Caixa da Polymarket não atualizada: erro ao gravar. As apostas foram "
                       "sincronizadas.")
        return None
    if not res.get("ok"):
        alertas.append(f"Caixa da Polymarket não conferida: {res.get('motivo')}.")
        return None
    cx = res.get("caixa") or {}
    if cx.get("estado") == "divergente" and cx.get("divergencia") is not None:
        d = cx["divergencia"]
        lado = "a mais na carteira" if d > 0 else "a menos na carteira"
        valor = f"{abs(d):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        alertas.append(f"Caixa da Polymarket: US$ {valor} {lado} do que o Sharpen calcula. "
                       "Confira no extrato da Caixa.")
    return {"estado": cx.get("estado"), "divergencia": cx.get("divergencia"),
            "novos": res.get("novos", 0)}


@app.get("/polymarket/dashboard")
async def polymarket_dashboard(wallet: str, dono: str = Depends(dono_leitura)):
    """Estado ao vivo da carteira Polymarket: KPIs (posições ativas, portfólio, cash,
    total) + tabela de posições ativas, com o tipster salvo de cada uma mesclado."""
    wallet = (wallet or "").strip()
    if not _WALLET_RE.match(wallet):
        raise HTTPException(400, "Carteira inválida — informe um endereço 0x… (42 caracteres).")
    try:
        dash = await coletar_dashboard(wallet)
    except Exception as exc:
        logger.exception("Falha no dashboard Polymarket")
        raise HTTPException(502, "Erro ao consultar a Polymarket. Tente novamente.")
    codigos = [a["codigo"] for a in dash["ativas"] if a.get("codigo")]
    salvos = await get_ativos_tipster(dono, codigos)
    for a in dash["ativas"]:
        a["tipster"] = salvos.get(a["codigo"], "")
    return dash


class AtivoTipsterRequest(BaseModel):
    codigo: str
    tipster: str = ""


@app.post("/polymarket/ativo-tipster")
async def polymarket_ativo_tipster(body: AtivoTipsterRequest, dono: str = Depends(dono_efetivo)):
    """Salva o tipster de uma posição ativa (persistido até a aposta resolver e migrar)."""
    codigo = (body.codigo or "").strip()
    if not codigo:
        raise HTTPException(400, "Código da posição ausente.")
    await set_ativo_tipster(dono, codigo, (body.tipster or "").strip())
    return {"ok": True}


@app.get("/eventos")
async def eventos_sse(dono: str = Depends(dono_efetivo)):
    """Canal de tempo real (SSE): avisa "sua base mudou" para a tela recarregar
    sozinha — a casca (/app) assina UMA conexão e propaga ao loadData() dos
    iframes (s241). A fonte é o trigger `trg_bilhetes_base_mudou` no Postgres,
    então extração, captura da extensão, sync, edição, exclusão e até script de
    import contam — sem instrumentar rota por rota.

    O escopo é o MESMO do /dashboard/data: dono efetivo + operadores dele — a
    captura de um operador reflete na tela do supervisor na hora. O evento não
    carrega dado (só o dono que mudou); quem busca o dado é o loadData.
    """
    entrada = _eventos.assinar(escopo_de_leitura(dono))
    fila = entrada[1]

    async def gen():
        try:
            # Handshake: destrava proxies que só liberam o stream após o 1º byte
            # e dá à casca a confirmação de canal aberto.
            yield f"data: {json.dumps({'ok': True})}\n\n"
            while True:
                try:
                    mudou = await asyncio.wait_for(fila.get(), timeout=20)
                except asyncio.TimeoutError:
                    # Keepalive: mantém proxies acordados e faz o servidor
                    # descobrir cliente desconectado (a escrita falha → finally).
                    yield f"data: {json.dumps({'keepalive': True})}\n\n"
                    continue
                # Coalesce: rajada de avisos (lote em vários COMMITs) vira um só.
                while not fila.empty():
                    fila.get_nowait()
                yield f"data: {json.dumps({'base_mudou': mudou})}\n\n"
        finally:
            _eventos.cancelar(entrada)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/dashboard/data")
async def dashboard_data(request: Request, dono: str = Depends(dono_efetivo), refresh: bool = False):
    """Fonte de dados do Betting Dashboard (mesmo contrato do Code.gs/Apps Script),
    montada do Postgres e filtrada pelo dono logado — substitui a planilha. O
    dashboard client-side faz toda a matemática; aqui só servimos o array cru.

    Para um DONO supervisor, o feed é CONSOLIDADO: a base dele + a dos seus
    operadores num só array (cada linha marcada com `operador`); o front soma
    tudo e oferece um filtro por operador. Operador comum vê só a própria base.

    NOTA: esta rota é registrada ANTES do StaticFiles montado em /dashboard (no fim
    do arquivo), então o Starlette a resolve primeiro — /dashboard/data nunca cai
    no servidor de estáticos.
    """
    # Trial da demonstração lê a base `realtrial` junto com a própria; conta
    # normal lê a dela + a dos operadores. Uma função só para os dois casos,
    # porque a direção da união é oposta entre eles (ver `escopo_de_leitura`).
    escopo = escopo_de_leitura(dono)
    # Cada dono do escopo lê da sua fonte: planilha AO VIVO (Apps Script /exec,
    # Fase 1) quando registrada, senão Postgres. O contrato de linha é idêntico
    # nos dois casos (o Code.gs espelha `dashboard_rows`), então o feed sai
    # consolidado e transparente para o front.
    rows: list[dict] = []
    donos_postgres: list[str] = []
    for d in escopo:
        url = planilha_ao_vivo(d)
        if url:
            # refresh=1 (clique manual em "Atualizar dados") força reconstrução
            # ao vivo da planilha; sem isso o botão não fura os caches do feed.
            rows += await dashboard_rows_ao_vivo(d, url, refresh=refresh)
        else:
            donos_postgres.append(d)
    if donos_postgres:
        rows += await dashboard_rows(donos_postgres)
    payload = {
        "ok": True,
        "data": rows,
        "builtAt": datetime.now(timezone.utc).isoformat(),
        "count": len(rows),
        "operadores": escopo,
        "dono": dono,          # dono efetivo — o front escopa o store de custos por ele
    }
    # Compressão DIRECIONADA (só esta rota): o feed é um JSON grande (~toda a base) e
    # altamente compressível → gzip corta ~85-90% da transferência, que é o gargalo
    # da 1ª carga sem cache (#17). Não usamos GZipMiddleware global de propósito: ele
    # bufferizaria os streams SSE da extração (keepalive). Aqui é uma resposta única.
    # s459 (auditoria ESCALA A1): JSON e gzip numa thread (1,8 s de CPU para 60 mil linhas,
    # medido); no event loop eles travavam a tela de todos os outros usuários.
    aceita_gzip = "gzip" in request.headers.get("accept-encoding", "").lower()

    def _serializar():
        b = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        return b, (gzip.compress(b, compresslevel=6) if aceita_gzip and len(b) > 1024 else None)
    body, comprimido = await asyncio.to_thread(_serializar)
    if comprimido is not None:
        return Response(
            content=comprimido,
            media_type="application/json",
            headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"},
        )
    return Response(content=body, media_type="application/json")


@app.get("/exportar.csv")
async def exportar_csv(dono: str = Depends(dono_leitura)):
    """Backup completo da base do dono: todas as linhas, todas as colunas, em CSV
    (separador ';' + BOM → abre limpo no Excel pt-BR, decimal vírgula preservado).

    A última coluna, `pl`, NÃO existe no banco: o P/L é derivado na leitura
    (`calcular_pl`), então o `SELECT *` do `export_bilhetes` nunca a traria. Vai no
    arquivo porque em meio green/red (HW/HL) o lucro é de meia aposta e não dá para
    refazer a conta na planilha a partir de stake e odd. Vazia = aposta aberta ou P/L
    não calculável (vitória sem odd legível)."""
    rows = await export_bilhetes(dono)
    buf = io.StringIO()
    buf.write("﻿")  # BOM p/ Excel reconhecer UTF-8
    if rows:
        campos = list(rows[0].keys()) + ["pl"]
        w = csv.DictWriter(buf, fieldnames=campos, delimiter=";", extrasaction="ignore")
        w.writeheader()
        for r in rows:
            linha = {k: ("" if v is None else str(v)) for k, v in r.items()}
            pl = calcular_pl(r.get("stake"), r.get("odd"), r.get("resultado"),
                             r.get("stake_freebet"))
            # Decimal vírgula, como o resto do arquivo. Hífen comum no negativo — o
            # minus U+2212 do padrão de tela viraria texto no Excel.
            linha["pl"] = "" if pl is None else f"{pl:.2f}".replace(".", ",")
            w.writerow(linha)
    from datetime import datetime as _dt
    nome = f"sharpen_base_{dono}_{_dt.now().strftime('%Y-%m-%d_%H%M')}.csv"
    return StreamingResponse(
        iter([buf.getvalue().encode("utf-8")]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )


class DeletarRequest(BaseModel):
    ids: list[int]
    # Fase 7 (s438): qual botão da Extração excluiu (`selecionadas`/`desfazer_analise`); vira o
    # motivo da lixeira. Chave fora da lista = `selecionadas` (o texto é do servidor).
    motivo: Optional[str] = None


@app.delete("/bilhetes")
async def deletar_bilhetes_route(body: DeletarRequest, dono: str = Depends(dono_efetivo_ou_bot)):
    if not body.ids:
        raise HTTPException(400, "Lista de IDs vazia.")
    linhas = await deletar_bilhetes(body.ids, dono, body.motivo or "")
    # `linhas` volta ao cliente para o undo por toast (Desfazer → POST /bilhetes/restaurar).
    # Fase 7: as linhas estão na lixeira, cada uma com o seu `lixeira_id`.
    return {"deletados": len(linhas), "linhas": linhas}


@app.delete("/bilhetes/{bilhete_id}")
async def deletar_bilhete_route(bilhete_id: int, dono: str = Depends(dono_efetivo)):
    linhas = await deletar_bilhetes([bilhete_id], dono, "uma")
    if not linhas:
        raise HTTPException(404, "Bilhete não encontrado.")
    return {"deletado": True, "linhas": linhas}


class RestaurarRequest(BaseModel):
    linhas: list[dict]


@app.post("/bilhetes/restaurar")
async def restaurar_bilhetes_route(body: RestaurarRequest, dono: str = Depends(dono_efetivo)):
    """Undo da exclusão: re-insere as linhas capturadas no DELETE. `dono` vem da
    sessão (o cliente não injeta), igual ao delete."""
    restaurados = await restaurar_bilhetes(body.linhas, dono)
    return {"restaurados": restaurados}


class VoltaramRequest(BaseModel):
    # `ids` = as linhas marcadas; vazio com `casa` + `parceiro` = TODAS as que voltaram naquela
    # conta (o "Manter todas" / "Excluir todas de vez" da grade, que passa de uma página).
    ids: list[int] = []
    casa: Optional[str] = None
    parceiro: Optional[str] = None


def _escopo_voltaram(body: VoltaramRequest) -> dict:
    if not body.ids and not ((body.casa or "").strip() and (body.parceiro or "").strip()):
        raise HTTPException(400, "Nenhuma aposta selecionada.")
    return {"ids": body.ids or None, "casa": body.casa if not body.ids else None,
            "parceiro": body.parceiro if not body.ids else None}


# s460 (Feca, 18/11/2026): a aposta que o usuário excluiu e a captura trouxe de volta entra
# marcada (`bilhetes.voltou_excluida`). "Manter" tira a marca; "Excluir de vez" leva à lixeira e
# bloqueia o código (`exclusao_confirmada`), que a captura passa a pular. Dono EFETIVO: atuam
# sobre a tela, como o /bilhetes/lote.
@app.post("/bilhetes/voltaram/manter")
async def manter_voltaram_route(body: VoltaramRequest, dono: str = Depends(dono_efetivo)):
    e = _escopo_voltaram(body)
    return {"mantidas": await manter_voltaram(e["ids"], dono, e["casa"], e["parceiro"])}


@app.post("/bilhetes/voltaram/excluir-de-vez")
async def excluir_de_vez_route(body: VoltaramRequest, dono: str = Depends(dono_efetivo)):
    e = _escopo_voltaram(body)
    res = await excluir_de_vez(e["ids"], dono, e["casa"], e["parceiro"])
    if res["excluidas"]:
        matcher.invalidar(dono)
    return res


@app.get("/bilhetes/excluidas-de-vez")
async def listar_excluidas_de_vez_route(dono: str = Depends(dono_leitura)):
    return {"itens": await listar_excluidas_de_vez(dono)}


class LiberarRequest(BaseModel):
    chaves: list[list[str]]     # [[chave da casa, código], ...]


@app.post("/bilhetes/excluidas-de-vez/liberar")
async def liberar_excluidas_de_vez_route(body: LiberarRequest, dono: str = Depends(dono_efetivo)):
    if not body.chaves:
        raise HTTPException(400, "Nenhuma aposta selecionada.")
    return {"liberadas": await liberar_excluidas_de_vez(body.chaves, dono)}


class ExcluirLoteRequest(BaseModel):
    ids: list[int]
    # Quantas apostas o usuário DIGITOU no modal. Tem de bater com len(ids): a UI trava o
    # botão até isso, mas rota destrutiva reconfere no servidor (mesma régua do Excluir conta).
    confirmar: int


# Exclusão em massa da Base Completa / Em Aberto (s432). Diferente do DELETE /bilhetes, o
# que sai vai para `lixeira_bilhetes` — a seleção chega a dezenas de milhares de linhas e a
# tela não tem toast de desfazer. Dono EFETIVO, como o /bilhetes/lote: atua sobre a tela.
@app.post("/bilhetes/excluir-lote")
async def excluir_bilhetes_lote_route(body: ExcluirLoteRequest, dono: str = Depends(dono_efetivo)):
    res = await excluir_bilhetes_lote(body.ids, dono, body.confirmar)
    if not res["ok"]:
        raise HTTPException(400, res["motivo"])
    # Bilhete com tipster é treino do matcher; sumir com milhares deles muda o modelo.
    if res["excluidos"]:
        matcher.invalidar(dono)
    return res


@app.get("/conta/resumo")
async def resumo_da_conta(
    casa: str, parceiro: str, dono: str = Depends(dono_leitura)
):
    """KPIs agregados de UMA conta (casa+parceiro), para a faixa no topo do
    extrator: P/L, turnover, apostas, ROI, win rate, duração e dias ativos.
    Números batem com o card da casa no Dashboard (mesmos filtros)."""
    return await resumo_conta(dono, casa, parceiro)


class ConferirContaRequest(BaseModel):
    casa: str
    parceiro: str
    ids: list[int]


@app.get("/conta/conferir")
async def conferir_conta_route(casa: str, parceiro: str, dono: str = Depends(dono_efetivo)):
    """D44: confere cada aposta da conta contra o cru que a casa mandou (sem IA, régua do
    vigia) e lista onde o dinheiro diverge. Só lê."""
    import conferir_conta
    from database import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        return await conferir_conta.divergencias(conn, dono, casa, parceiro)


@app.post("/conta/conferir/aplicar")
async def conferir_conta_aplicar_route(body: ConferirContaRequest,
                                       dono: str = Depends(dono_efetivo)):
    """D44: corrige as divergências marcadas. O cliente manda só os ids: o servidor confere
    de novo e escreve pela edição de sempre (rastro em `correcoes`)."""
    import conferir_conta
    if not body.ids:
        raise HTTPException(400, "Nenhuma aposta marcada.")
    return await conferir_conta.aplicar(dono, body.casa, body.parceiro, body.ids[:500])


@app.get("/conta/painel")
async def painel_da_conta(casa: str, parceiro: str, dono: str = Depends(dono_leitura)):
    """Painel da conta na Extração (s433, 2.2): curva do P/L com topo e mínima, dias para o
    calendário e o resultado de cada tipster. Mesma régua do `/conta/resumo`."""
    return await painel_conta(dono, casa, parceiro)


@app.get("/ficha/nao_lidas")
async def ficha_nao_lidas(casa: str, dono: str = Depends(dono_leitura)):
    """Apostas pendentes desta casa (`virada._pendentes`), para o aviso da tela:
    `nao_lidas` = a Ficha recusou e o texto da captura não trouxe (s423, "capture de novo");
    `incompletas` = D39, cru que não chegou ou leitura que não virou linha ("captura
    incompleta: atualize a aba da casa (F5) e extraia de novo"). Casa não virada = 0 e 0."""
    import virada as _virada
    return await _virada.avisos(dono, _virada.chave_da_casa(casa))


# ── Bloco de tipster na sidebar: perfil + logo da conta (s362) ────────────────
# O bloco `.sb-tipster` vive nas DUAS cascas (o host em /app e a vitrine pública em
# /tipsters/<slug>), e as duas leem daqui. Identidade e números numa rota, os bytes
# da logo noutra: o JSON do perfil entra no caminho crítico do boot e carregar a
# imagem junto dobraria o payload para dizer um booleano.


def _resposta_logo(mime: str, dados: bytes, etag: str, request: Request) -> Response:
    """Serve os bytes da logo com as três travas que um upload de terceiro exige.

    · CSP `default-src 'none'` — SVG aberto DIRETO na barra de endereços vira
      documento (dentro de `<img>` não viraria), e aí script rodaria na origem do
      app. Esta CSP é MAIS restrita que a global do `_security_headers`, e vence
      porque aquele middleware usa `setdefault`. O saneamento do `logo_imagem` é a
      camada anterior; esta é a rede.
    · ETag — a URL da logo é estável (não tem hash no caminho), então sem ele trocar
      a logo deixaria a antiga na tela até o cache do navegador expirar.

    `X-Content-Type-Options: nosniff` NÃO é repetido aqui: o `_security_headers`
    já o põe em toda resposta. Repetir foi o primeiro impulso, e a mutação mostrou
    que a linha era inócua — o teste continuava verde sem ela porque o middleware
    cobria o caso.
    """
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    return Response(
        content=dados,
        media_type=mime,
        headers={
            "ETag": etag,
            "Cache-Control": "private, max-age=60",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
            "Content-Disposition": "inline",
        },
    )


@app.get("/conta/perfil")
async def perfil_da_conta(dono: str = Depends(dono_leitura)):
    """Identidade + ROI/PL (mês × histórico) da conta, para o bloco da sidebar.

    O escopo é `escopo_de_leitura` — o MESMO do /dashboard/data. Um supervisor vê o
    feed consolidado dele e dos operadores; se a sidebar somasse só a base própria,
    dois números vizinhos na mesma tela discordariam, e o certo pareceria defeito.

    `nome`/`plano` saem do registro público quando o dono tem vitrine; senão o nome é
    o próprio username (é o que o rodapé da sidebar já mostrava) e o plano é `None`.
    """
    escopo = escopo_de_leitura(dono)
    pub = perfil_publico_do_dono(dono)
    numeros = await resumo_perfil(escopo)
    com_logo = await logo_donos([dono])
    return {
        "dono": dono,
        "nome": (pub or {}).get("nome") or dono,
        "plano": (pub or {}).get("plano"),
        "slug": (pub or {}).get("slug"),
        "tem_logo": dono in com_logo,
        "mes": numeros["mes"],
        "historico": numeros["historico"],
    }


@app.get("/conta/logo")
async def ler_logo_da_conta(request: Request, dono: str = Depends(dono_leitura)):
    """Logo da conta logada. 404 quando não há — a tela cai no monograma."""
    achado = await logo_ler(dono)
    if not achado:
        raise HTTPException(404, "Esta conta não tem logo.")
    mime, dados, etag = achado
    return _resposta_logo(mime, dados, etag, request)


@app.post("/conta/logo")
async def subir_logo_da_conta(
    arquivo: UploadFile = File(...), dono: str = Depends(dono_efetivo)
):
    """Sobe (ou substitui) a logo da conta.

    A validação inteira vive em `logo_imagem.normalizar`, que lê o tipo dos BYTES e
    ignora o content-type do multipart: o cabeçalho é dado do cliente, e vira o
    Content-Type com que servimos o arquivo de volta.

    Lê no máximo `LIMITE_BYTES + 1`: recusar depois de carregar 300 MB na memória é
    recusar tarde demais, e o limite existe exatamente para isso.
    """
    bruto = await arquivo.read(logo_imagem.LIMITE_BYTES + 1)
    try:
        mime, dados = logo_imagem.normalizar(bruto)
    except logo_imagem.LogoInvalida as e:
        raise HTTPException(400, str(e))
    await logo_salvar(dono, mime, dados)
    return {"ok": True, "tem_logo": True, "bytes": len(dados)}


@app.delete("/conta/logo")
async def apagar_logo_da_conta(dono: str = Depends(dono_efetivo)):
    """Remove a logo. Sem ela, o avatar volta ao monograma — nunca a um placeholder."""
    apagou = await logo_apagar(dono)
    return {"ok": True, "tem_logo": False, "apagou": apagou}


# ── Caixa: auditoria de saldo por conta (s314) ────────────────────────────────
# Escrita usa `dono_efetivo`, como TODA rota de dados: o supervisor que está vendo
# a base de um operador escreve nela — é assim que renomear, excluir e editar conta
# já funcionam, e um segundo critério só para a caixa criaria uma regra de acesso
# que ninguém lembraria de manter.
class CaixaLancarRequest(BaseModel):
    parceiro_id: int
    tipo: str
    data: str
    valor: float
    obs: Optional[str] = None
    # s398: saque com destino / depósito com origem numa corretora, e a taxa da rede.
    corretora_id: Optional[int] = None
    taxa: Optional[float] = None


@app.get("/caixa/conta")
async def caixa_conta_route(parceiro_id: int, dono: str = Depends(dono_leitura)):
    """Projeção + extrato da caixa de UMA conta (o box da tela de Extração)."""
    res = await caixa_conta(dono, parceiro_id)
    if res is None:
        raise HTTPException(404, "Conta não encontrada.")
    return res


@app.get("/caixa/visao")
async def caixa_visao_route(dono: str = Depends(dono_leitura)):
    """Banca consolidada: por casa, por conta e os totais (Painel de Contas)."""
    return await caixa_visao(dono)


@app.post("/caixa/lancar")
async def caixa_lancar_route(body: CaixaLancarRequest, dono: str = Depends(dono_efetivo)):
    if body.tipo not in CAIXA_TIPOS:
        raise HTTPException(400, "Tipo de lançamento inválido.")
    res = await caixa_lancar(dono, body.parceiro_id, body.tipo, body.data,
                             body.valor, body.obs or "", body.corretora_id, body.taxa)
    if not res.get("ok"):
        raise HTTPException(400, res.get("motivo", "Não foi possível lançar."))
    return res


class CaixaEditarRequest(BaseModel):
    data: str
    valor: float
    obs: Optional[str] = None
    # s398: só com `transferencia` a corretora e a taxa são regravadas (None limpa). Sem
    # ela, um cliente antigo editando a data não apaga o destino de um saque.
    transferencia: bool = False
    corretora_id: Optional[int] = None
    taxa: Optional[float] = None


@app.patch("/caixa/movimento/{mov_id}")
async def caixa_editar_mov_route(mov_id: int, body: CaixaEditarRequest,
                                 dono: str = Depends(dono_efetivo)):
    """Edita data, valor e observação de um lançamento. O TIPO não muda: trocar um
    depósito em saque é apagar um fato e criar outro."""
    res = await caixa_editar_mov(dono, mov_id, body.data, body.valor, body.obs or "",
                                 body.transferencia, body.corretora_id, body.taxa)
    if not res.get("ok"):
        motivo = res.get("motivo", "Não foi possível editar.")
        raise HTTPException(404 if "não encontrado" in motivo else 400, motivo)
    return res


@app.delete("/caixa/movimento/{mov_id}")
async def caixa_excluir_mov_route(mov_id: int, dono: str = Depends(dono_efetivo)):
    res = await caixa_excluir_mov(dono, mov_id)
    if not res.get("ok"):
        raise HTTPException(404, res.get("motivo", "Lançamento não encontrado."))
    return res


# ── Corretoras e câmbio (s398, passo 6 do `docs/PLANO_MOEDA_POR_CONTA.md`) ─────────────
# Mesmas regras de acesso da Caixa: leitura por `dono_leitura`, escrita por `dono_efetivo`.
def _ou_400(res: dict, padrao: str) -> dict:
    if not res.get("ok"):
        motivo = res.get("motivo", padrao)
        raise HTTPException(404 if "não encontrad" in motivo else 400, motivo)
    return res


@app.get("/cambio/visao")
async def cambio_visao_route(dono: str = Depends(dono_leitura)):
    """Bolso de câmbio por moeda + corretoras com saldo e extrato (Contas & Parceiros)."""
    return await cambio_visao(dono)


class CorretoraRequest(BaseModel):
    nome: str


@app.post("/corretoras")
async def corretora_criar_route(body: CorretoraRequest, dono: str = Depends(dono_efetivo)):
    return _ou_400(await corretora_criar(dono, body.nome), "Não foi possível criar.")


@app.post("/corretoras/{corretora_id}/editar")
async def corretora_editar_route(corretora_id: int, body: CorretoraRequest,
                                 dono: str = Depends(dono_efetivo)):
    return _ou_400(await corretora_editar(dono, corretora_id, body.nome), "Não foi possível editar.")


@app.post("/corretoras/{corretora_id}/arquivar")
async def corretora_arquivar_route(corretora_id: int, dono: str = Depends(dono_efetivo)):
    return _ou_400(await corretora_arquivar(dono, corretora_id, True), "Não foi possível arquivar.")


@app.post("/corretoras/{corretora_id}/reativar")
async def corretora_reativar_route(corretora_id: int, dono: str = Depends(dono_efetivo)):
    return _ou_400(await corretora_arquivar(dono, corretora_id, False), "Não foi possível reativar.")


@app.delete("/corretoras/{corretora_id}")
async def corretora_excluir_route(corretora_id: int, dono: str = Depends(dono_efetivo)):
    return _ou_400(await corretora_excluir(dono, corretora_id), "Não foi possível excluir.")


class CorretoraMovRequest(BaseModel):
    tipo: str
    data: str
    moeda: str
    valor: float
    valor_brl: Optional[float] = None
    obs: Optional[str] = None


@app.post("/corretoras/{corretora_id}/lancar")
async def corretora_lancar_route(corretora_id: int, body: CorretoraMovRequest,
                                 dono: str = Depends(dono_efetivo)):
    return _ou_400(await corretora_lancar(dono, corretora_id, body.tipo, body.data, body.moeda,
                                          body.valor, body.valor_brl, body.obs or ""),
                   "Não foi possível lançar.")


class CorretoraMovEditarRequest(BaseModel):
    data: str
    valor: float
    valor_brl: Optional[float] = None
    obs: Optional[str] = None


@app.patch("/corretoras/movimento/{mov_id}")
async def corretora_editar_mov_route(mov_id: int, body: CorretoraMovEditarRequest,
                                     dono: str = Depends(dono_efetivo)):
    return _ou_400(await corretora_editar_mov(dono, mov_id, body.data, body.valor,
                                              body.valor_brl, body.obs or ""),
                   "Não foi possível editar.")


@app.delete("/corretoras/movimento/{mov_id}")
async def corretora_excluir_mov_route(mov_id: int, dono: str = Depends(dono_efetivo)):
    return _ou_400(await corretora_excluir_mov(dono, mov_id), "Não foi possível excluir.")


@app.get("/incompletos")
async def listar_incompletos(dono: str = Depends(dono_leitura)):
    """Contagem de bilhetes INCOMPLETOS por parceiro/casa, para os badges da sidebar:
    azul = sem tipster; âmbar = abertos (sem resultado)."""
    linhas = await contar_incompletos(dono)
    por_parceiro = [
        {"casa": r["casa"], "parceiro": r["parceiro"],
         "sem_tipster": r["sem_tipster"], "abertas": r["abertas"],
         # s460: excluídas pelo usuário que a captura trouxe de volta (pílula amarela)
         "voltaram": r.get("voltaram", 0),
         "sugeridos": r.get("sugeridos", 0)}      # s488: pílula "Tipster sugerido"
        for r in linhas
    ]
    por_casa_tipster: dict[str, int] = {}
    por_casa_aberta: dict[str, int] = {}
    for r in linhas:
        por_casa_tipster[r["casa"]] = por_casa_tipster.get(r["casa"], 0) + r["sem_tipster"]
        por_casa_aberta[r["casa"]] = por_casa_aberta.get(r["casa"], 0) + r["abertas"]
    return {
        "por_parceiro": por_parceiro,
        "por_casa_tipster": por_casa_tipster,
        "por_casa_aberta": por_casa_aberta,
    }


@app.get("/pendencias")
async def listar_pendencias(
    casa: Optional[str] = None,
    parceiro: Optional[str] = None,
    archived: str = "all",
    dono: str = Depends(dono_leitura),
):
    """Contadores dos chips de pendência da conta ativa (sem odd / sem stake /
    categoria a confirmar / sem tipster). É a ponte do aviso do RAIO-X, que conta o
    LOTE, para a GRADE, que é paginada: sem isto o usuário sabe que há 4 bilhetes
    sem odd e não tem como achá-los."""
    return await contar_pendencias(
        dono, casa=casa or None, parceiro=parceiro or None, archived=archived,
    )


@app.get("/bilhetes")
async def listar_bilhetes(
    casa: Optional[str] = None,
    parceiro: Optional[str] = None,
    extraction_state: Optional[str] = None,
    archived: str = "false",
    order: str = "asc",
    limit: int = 500,
    offset: int = 0,
    pendencia: Optional[str] = None,
    dono: str = Depends(dono_efetivo),
):
    limit = max(1, min(limit, 1000))
    offset = max(0, offset)
    rows = await list_bilhetes(
        dono,
        casa=casa or None,
        parceiro=parceiro or None,
        extraction_state=extraction_state or None,
        archived=archived,
        limit=limit,
        offset=offset,
        order=order,
        pendencia=pendencia or None,
    )
    total = await contar_bilhetes(
        dono,
        casa=casa or None,
        parceiro=parceiro or None,
        extraction_state=extraction_state or None,
        archived=archived,
        pendencia=pendencia or None,
    )
    arquivados_count = 0
    if archived != "true" and (casa or parceiro):
        arquivados_count = await contar_arquivados(casa or "", parceiro or "", dono)
    return {
        "bilhetes": rows, "total": total, "arquivados": arquivados_count,
        "limit": limit, "offset": offset,
    }


class ResolverAbertasRequest(BaseModel):
    """"Resolver apostas abertas" (bet365) — ver `docs/PLANO_RESOLVER_ABERTAS.md`.

    `encontrados` é o que a extensão leu da LISTA da casa (`/sportshistoryapi/summary`),
    um item por bilhete: `carimbo` (o `TP`, 14 dígitos), `stake`, `odd`, `retorno` e,
    quando houver, `codigo`. Nada aqui passa por IA: são os números que a casa publicou.
    """
    casa: Optional[str] = None
    parceiro: Optional[str] = None
    parceiro_id: Optional[int] = None
    encontrados: list[dict] = []
    # Ensaio é o PADRÃO, e o segundo clique é que grava. Grupo e banco não têm desfazer.
    aplicar: bool = False


async def _resolver_abertas(dono: str, casa_txt: str, parceiro_txt: str,
                            encontrados: list[dict], aplicar: bool) -> dict:
    """O miolo, compartilhado pelas DUAS portas (painel por sessão, extensão por token).

    Uma função só porque são a mesma decisão: duplicar aqui seria duas réguas de escrita
    que divergem no primeiro ajuste — e é escrita em cima de dinheiro.
    """
    abertas = await list_bilhetes(
        dono, casa=casa_txt, parceiro=parceiro_txt,
        extraction_state="aberta", archived="all", limit=1000,
    )
    casamento = casar_abertas_por_carimbo(abertas, encontrados or [])
    travados = await campos_corrigidos([a["id"] for a, _ in casamento["pares"]],
                                       ("resultado", "odd", "stake"))
    aplicados, a_conferir = [], []
    for aberta, achado in casamento["pares"]:
        res, odd_nova, motivo = resultado_da_aposta_encontrada(aberta, achado)
        if not res:
            a_conferir.append({"id": aberta["id"], "motivo": motivo})
            continue
        if aberta["id"] in travados:
            a_conferir.append({"id": aberta["id"],
                               "motivo": "tem correção humana — decisão do dono manda"})
            continue
        campos = {"resultado": res}
        if odd_nova:
            campos["odd"] = odd_nova
        item = {"id": aberta["id"], "codigo": aberta.get("codigo_bilhete"),
                "descricao": aberta.get("descricao"), "stake": aberta.get("stake"),
                "odd_antes": aberta.get("odd"), "odd_depois": odd_nova or aberta.get("odd"),
                "resultado": res, "retorno": achado.get("retorno"),
                "pl_antes": calcular_pl(aberta.get("stake"), aberta.get("odd"), None),
                "pl_depois": calcular_pl(aberta.get("stake"), odd_nova or aberta.get("odd"), res,
                                         aberta.get("stake_freebet"))}
        if aplicar:
            # D44 item 3: liquidação pelos números da casa é robô (`origem='resolver'`), não
            # trava a aposta como se fosse correção do dono
            item["gravado"] = await atualizar_bilhete(aberta["id"], campos, dono,
                                                      rastro=_ORIGEM_RESOLVER)
        aplicados.append(item)
    return {
        "ensaio": not aplicar,
        "conta": {"casa": casa_txt, "parceiro": parceiro_txt},
        "abertas_no_banco": len(abertas),
        "recebidos_da_casa": len(encontrados or []),
        "resolvidos": aplicados,
        "a_conferir": a_conferir,
        "ambiguos": [a["id"] for a in casamento["ambiguos"]],
        "sem_par": [a["id"] for a in casamento["sem_par"]],
        "sem_carimbo": [a["id"] for a in casamento["sem_chave"]],
        "recebidos_sem_chave": len(casamento["sem_chave_casa"]),
    }


@app.get("/captura/abertas")
async def captura_abertas(token: str):
    """As apostas ABERTAS da conta desta sessão de captura, para a extensão ir buscá-las.

    Porta da EXTENSÃO, autenticada pelo token de captura — o mesmo do `/captura/enviar`.
    Existe porque **não há canal do painel para a extensão**: a sessão só transporta no
    sentido extensão → painel (`adicionar_captura` / `drenar_capturas`). Então quem começa
    o trabalho é a extensão, que já se autentica por token.

    Devolve só o que o casamento precisa. O `aposta_em` é o carimbo de colocação, e é por
    ele que a extensão monta o `to` da chamada à casa.
    """
    sess = await _captura.sessao_por_token_dur(token)
    if not sess:
        raise HTTPException(401, "Token de captura inválido ou expirado.")
    abertas = await list_bilhetes(
        sess.dono, casa=sess.casa, parceiro=sess.parceiro,
        extraction_state="aberta", archived="all", limit=1000,
    )
    # ⚠️ NUNCA filtra por `archived` (ver a nota na rota do painel): aposta aberta antiga
    # está sempre arquivada, e são justamente as plantadas que isto existe para resolver.
    # ── A APOSTA DE CONTROLE, e ela é o que separa "não existe" de "quebrou" ─────
    # A casa devolve corpo VAZIO nos dois casos: quando não há aposta na janela pedida e
    # quando o token deixa de servir (o dia em que ela renomear qualquer peça do mecanismo).
    # Sem desempate, o botão passaria a dizer "todas ainda abertas" para sempre, sem erro.
    #
    # O desempate é uma aposta desta mesma conta que JÁ RESOLVEU e tem carimbo: se nem ela
    # voltar, não é a casa que está vazia. Vai a mais recente — quanto mais nova, mais perto
    # da janela que a extensão vai consultar de qualquer jeito.
    resolvidas = await list_bilhetes(
        sess.dono, casa=sess.casa, parceiro=sess.parceiro,
        extraction_state="resolvida", archived="all", limit=50, order="desc",
    )
    controle = next(({"carimbo": b["aposta_em"], "codigo": b.get("codigo_bilhete")}
                     for b in resolvidas if b.get("aposta_em")), None)
    return {"conta": {"casa": sess.casa, "parceiro": sess.parceiro},
            # `controle` ausente (conta nova, sem nenhuma resolvida com carimbo) NÃO é erro:
            # a extensão reporta o resultado como não-confiável, e quem lê decide.
            "controle": controle,
            "abertas": [{"id": b["id"], "aposta_em": b.get("aposta_em"),
                         "stake": b.get("stake"), "odd": b.get("odd"),
                         "data": b.get("data"), "codigo": b.get("codigo_bilhete")}
                        for b in abertas]}


@app.post("/captura/resolver-abertas")
async def captura_resolver_abertas(body: ResolverAbertasRequest, token: str):
    """Porta da EXTENSÃO para aplicar — mesmo miolo da porta do painel."""
    sess = await _captura.sessao_por_token_dur(token)
    if not sess:
        raise HTTPException(401, "Token de captura inválido ou expirado.")
    return await _resolver_abertas(sess.dono, sess.casa, sess.parceiro,
                                   body.encontrados or [], body.aplicar)


@app.post("/bet365/resolver-abertas")
async def bet365_resolver_abertas(
    body: ResolverAbertasRequest,
    dono: str = Depends(usuario_atual),
    dono_view: str = Depends(dono_efetivo),
):
    """Liquida aposta ABERTA com o retorno que a LISTA da casa publicou.

    Zero `confirmation`, zero IA: o resultado sai das cinco fórmulas de `calcular_pl` lidas
    ao contrário (`_veredito_do_retorno`), a mesma função do gate de extração.

    ⚠️ **O alvo NUNCA filtra por `archived`.** `arquivar_bilhetes_antigos` mantém sem
    arquivar só os ~40 bilhetes mais recentes de cada (casa, parceiro, dono), então numa
    conta movimentada **aposta aberta antiga está SEMPRE arquivada** — e são justamente as
    plantadas que este caminho existe para resolver. Um `WHERE NOT archived` deixaria a
    funcionalidade cega para o seu próprio caso de uso, e o sintoma seria "não achou nada".
    """
    casa_txt, parceiro_txt = body.casa, body.parceiro
    if body.parceiro_id:
        conta = await get_parceiro(body.parceiro_id, dono_view)
        if conta:
            casa_txt, parceiro_txt = conta["casa"], conta["nome"]
    if not casa_txt or not parceiro_txt:
        raise HTTPException(400, "Informe a conta (parceiro_id, ou casa e parceiro).")
    return await _resolver_abertas(dono, casa_txt, parceiro_txt,
                                   body.encontrados or [], body.aplicar)


class _BilheteFinanceiroBase(BaseModel):
    """Validação de fronteira dos campos financeiros (stake/odd/resultado/data) nas
    rotas de escrita: barra valor inválido ANTES de tocar o banco, para não
    contaminar o P/L derivado (odd×stake). Vazio/ausente é permitido (campo
    opcional ou "limpar"); quando preenchido, tem de ser válido. Erro → 422.
    `check_fields=False`: os campos vivem nas subclasses."""

    @field_validator("stake", "odd", "stake_orig", check_fields=False)
    @classmethod
    def _valida_monetario(cls, v, info):
        if not valor_monetario_valido(v):
            raise ValueError(f"{info.field_name} inválido: informe um número maior que zero.")
        return v

    @field_validator("resultado", check_fields=False)
    @classmethod
    def _valida_resultado(cls, v):
        if not resultado_valido(v):
            raise ValueError("resultado deve ser W, L, V, HW, HL ou vazio.")
        return v

    @field_validator("data", check_fields=False)
    @classmethod
    def _valida_data(cls, v):
        if not data_valida(v):
            raise ValueError("data inválida: use DD/MM/AAAA.")
        return v


class BilheteManualRequest(_BilheteFinanceiroBase):
    casa: str
    parceiro: str
    data: Optional[str] = ""
    esporte: Optional[str] = ""
    tipster: Optional[str] = ""
    aposta: Optional[str] = ""
    descricao: Optional[str] = ""
    stake: Optional[str] = ""
    odd: Optional[str] = ""
    resultado: Optional[str] = ""


# Criação de dado NOVO → dono REAL (mesma regra de /extrair e /salvar, sessão 82):
# a aposta manual vai sempre para a base de quem está logado.
@app.post("/bilhetes/manual")
async def inserir_bilhete_manual(body: BilheteManualRequest, dono: str = Depends(usuario_atual)):
    if not (body.casa or "").strip() or not (body.parceiro or "").strip():
        raise HTTPException(400, "Casa e parceiro são obrigatórios.")
    resultado = (body.resultado or "").strip().upper()
    if resultado and resultado not in {"W", "L", "V", "HW", "HL"}:
        raise HTTPException(400, "Resultado deve ser W, L, V, HW, HL ou vazio.")
    row = {
        "casa": body.casa.strip(), "parceiro": body.parceiro.strip(),
        "data": (body.data or "").strip(),
        "esporte": (body.esporte or "").strip(),
        "tipster": (body.tipster or "").strip(),
        "aposta": (body.aposta or "").strip(),
        "descricao": (body.descricao or "").strip(),
        "stake": (body.stake or "").strip(),
        "odd": (body.odd or "").strip(),
        "resultado": resultado,
        "codigo_bilhete": "",
    }
    # Conta em outra moeda (s404): a stake digitada é a que a casa mostra, e sai em R$
    # pelo MESMO conversor do /salvar, com a origem guardada ao lado. Antes esta rota
    # pulava a conversão e 40 € viravam R$ 40,00, sem moeda e sem cotação (Kiko, EUR).
    # Sem cotação a aposta NÃO entra: gravar euro como real é o erro caro.
    moeda = await moeda_da_conta(dono, row["casa"], row["parceiro"])
    if moeda != _cambio.BRL:
        try:
            await _cambio.carregar(moeda, _cambio.datas_do_lote([row], None))
        except CambioIndisponivel as exc:
            raise HTTPException(503, str(exc))
        ok, recusadas = _cambio.converter_linhas([row], moeda, None, _num_or_none)
        if recusadas:
            raise HTTPException(422, f"Aposta não salva: {recusadas[0]['erro']}. "
                                     "Confira a data e tente de novo.")
        row = ok[0]
    inseridos, atualizados, ids, _alertas, _dup = await upsert_bilhetes(
        [row], dono, origem="manual",
    )
    if not ids:
        raise HTTPException(500, "Não foi possível inserir a aposta.")
    return {"id": ids[0], "inserido": inseridos > 0, "atualizado": atualizados > 0}


class TipsterLoteRequest(BaseModel):
    ids: list[int]
    tipster: str


# Edição de dado existente → dono EFETIVO (mesma regra do PATCH single): atua sobre
# as apostas que estão sendo vistas na grade.
@app.post("/bilhetes/tipster")
async def informar_tipster_lote(body: TipsterLoteRequest, dono: str = Depends(dono_efetivo_ou_bot)):
    if not body.ids:
        raise HTTPException(400, "Nenhuma aposta selecionada.")
    tip = (body.tipster or "").strip()
    if not tip:
        raise HTTPException(400, "Informe o tipster.")
    atualizados = await set_tipster_bulk(body.ids, tip, dono)
    return {"atualizados": atualizados}


def _recusar_data_vazia(campos: dict) -> None:
    """Edição não apaga a `data` de aposta (s466, decisão do Feca em 24/11/2026).

    Aposta sem data some de toda tela com período, e recapturar não devolve: a linha
    resolvida congela a `data` no UPSERT e a edição fica em `correcoes` como correção
    humana. Os dois únicos eventos do histórico foram a edição em massa de TIPSTER levando
    "Data (limpar)" junto, por tique ligado sem querer (Jaao26 28/09: 7; Jonathan 24/11: 100).
    Não há caso legítimo para apagar a data; trocar por outra continua livre.

    Não afeta linha que já nasceu sem data: o front só manda o campo que MUDOU, então
    `data: ""` aqui é sempre alguém apagando uma data que existia.
    """
    if "data" in campos and not str(campos["data"] or "").strip():
        raise HTTPException(400, "A data não pode ficar em branco.")


class EditarLoteRequest(BaseModel):
    ids: list[int]
    # Só os campos que fazem sentido aplicar IGUAIS a N apostas. Stake, odd e descrição
    # ficam de fora de propósito: o mesmo valor em N linhas é quase sempre erro, e em
    # linha ainda aberta de casa sincronizada o próximo envio do robô desfaz sem aviso
    # (`_CAMPOS_VOLATEIS`). Editar esses três segue sendo linha a linha, no modal.
    data: Optional[str] = None
    esporte: Optional[str] = None
    tipster: Optional[str] = None
    casa: Optional[str] = None
    parceiro: Optional[str] = None
    aposta: Optional[str] = None
    resultado: Optional[str] = None


# Edição de dado existente → dono EFETIVO (mesma regra do PATCH single e do
# /bilhetes/tipster, que este generaliza): atua sobre as apostas que estão na tela.
@app.post("/bilhetes/lote")
async def editar_bilhetes_lote(body: EditarLoteRequest, dono: str = Depends(dono_efetivo)):
    """Aplica o mesmo patch a várias apostas. Generaliza o `/bilhetes/tipster`, que só
    sabia um campo.

    `None` = não mexe; string vazia = LIMPA o campo. Os dois casos são distintos e o
    cliente precisa dos dois — "não mexer no tipster" e "apagar o tipster" não podem ser
    a mesma coisa. Por isso o front marca campo a campo o que entra no patch, em vez de
    inferir por "está vazio".

    Devolve `atualizados` e `ignorados` (ids que não são deste dono ou não existem mais):
    contagem devolvida pela API é dado, não enfeite — quem chama tem de lê-la antes de
    dizer ao usuário que planilhou.
    """
    if not body.ids:
        raise HTTPException(400, "Nenhuma aposta selecionada.")
    campos = {k: v for k, v in body.model_dump(exclude={"ids"}).items() if v is not None}
    if not campos:
        raise HTTPException(400, "Nenhum campo para alterar.")
    _recusar_data_vazia(campos)
    # `resultado_valido` já aceita vazio (= aposta aberta), que aqui significa LIMPAR.
    if "resultado" in campos and not resultado_valido(campos["resultado"]):
        raise HTTPException(400, f"Resultado inválido: {campos['resultado']}")
    res = await atualizar_bilhetes_lote(body.ids, campos, dono)
    # Rótulo HUMANO de tipster é treino novo para o matcher — e em lote é MUITO treino de
    # uma vez. Derruba o modelo em cache para a próxima extração já aprender da correção.
    if res["atualizados"] and "tipster" in campos:
        matcher.invalidar(dono)
    # Os dois avisos que só o banco sabe, agora como CONTAGEM (ver flags_pos_edicao_lote):
    # mercado trocado em bilhete sem código duplica na próxima captura; data editada em
    # aposta ainda ABERTA de fonte automática é desfeita pelo próximo envio do robô.
    # Em lote os dois deixam de ser detalhe: são o resultado esperado vezes N.
    avisos = await flags_pos_edicao_lote(body.ids, dono, set(campos))
    return {**res, **avisos}


@app.get("/tipsters")
async def listar_tipsters(dono: str = Depends(dono_leitura)):
    return {"tipsters": await list_tipsters(dono)}


@app.get("/esportes")
async def listar_esportes(dono: str = Depends(dono_leitura)):
    return {"esportes": await list_esportes(dono)}


@app.get("/mercados")
async def listar_mercados(dono: str = Depends(dono_leitura)):
    """Mercados já usados por este dono, do mais para o menos frequente (com contagem).

    Alimenta o menu de duplo-clique da coluna `Aposta` na grade da Extração — ali o
    cliente só tem a PÁGINA de bilhetes da conta aberta, então a frequência não pode
    ser contada no navegador. O dashboard não consome esta rota de propósito: lá os
    favoritos saem de `DADOS ∪ DADOS_ABERTAS`, que para um supervisor inclui a base
    dos operadores — contar aqui daria um menu que não corresponde à tela.

    O menu COMPLETO (botão ✎) é esta lista ∪ `/taxonomia`, unida no cliente.
    """
    return {"mercados": await list_mercados(dono)}


@app.get("/taxonomia")
async def taxonomia(dono: str = Depends(dono_leitura)):
    """Esportes e categorias VÁLIDOS, lidos dos MASTERs (`app/taxonomia.py`).

    Complementa `/esportes`, que só devolve o que o dono já apostou: quem ainda não tem
    base precisa dos valores canônicos para preencher o perfil do tipster à mão. A tela
    usa a UNIÃO das duas — o canônico oferece o que ele ainda não apostou, a base
    preserva a grafia herdada de import antigo (`Fórmula 1`, `Esoccer`) que o canônico
    não tem e que os bilhetes dele realmente usam.
    """
    return {"esportes": list(esportes_canonicos()), "categorias": list(categorias_canonicas())}


# ── Fase 4: parceiros persistidos ─────────────────────────────────────────────

class ParceiroCriarRequest(BaseModel):
    casa: str
    nome: str
    # Moeda da CONTA (s391): BRL, USD ou USDT. Ausente = BRL na conta nova e "mantém" na
    # arquivada que o ON CONFLICT reativa (ver `criar_parceiro`).
    moeda: Optional[str] = None


def _moeda_da_rota(valor: Optional[str]) -> Optional[str]:
    """Valida a moeda na FRONTEIRA. Vazio/ausente = None ("não mexe"); fora da lista do
    `cambio.MOEDAS` = 400. Gravar uma moeda que o câmbio não conhece faria toda captura
    da conta ser recusada no `/salvar` por "sem cotação", com a conta parecendo normal."""
    m = (valor or "").strip().upper()
    if not m:
        return None
    if m not in _cambio.MOEDAS:
        raise HTTPException(400, f"Moeda inválida: use {', '.join(_cambio.MOEDAS)}.")
    return m


@app.get("/parceiros")
async def listar_parceiros(casa: Optional[str] = None, arquivados: bool = False,
                           dono: str = Depends(dono_leitura)):
    rows = await list_parceiros(dono, casa=casa or None, incluir_arquivados=arquivados)
    return {"parceiros": rows}


@app.post("/parceiros")
async def criar_parceiro_route(body: ParceiroCriarRequest, dono: str = Depends(dono_efetivo)):
    casa_key = _display_to_key(body.casa)
    nome = body.nome.strip()
    if not nome:
        raise HTTPException(400, "Nome do parceiro não pode ser vazio.")
    if not casa_key.strip():
        raise HTTPException(400, "Casa não informada.")
    moeda = _moeda_da_rota(body.moeda)
    # Casa nova (Fase 2 worldwide): não exige mais CASA_*.md. A casa passa a
    # existir pelo uso (parceiro + bilhetes) e a extração roda em modo cego.
    # A casa NASCE aqui — é o ponto certo para impedir uma gêmea por caixa/espaço de uma
    # casa que já existe ("Pixbet" quando o sistema já tem "PixBet"). Casa realmente nova
    # segue entrando verbatim (ver `casa_canonica`).
    row = await criar_parceiro(await casa_oficial(body.casa), nome, dono, moeda)
    return row


class CustoContaPropriaRequest(BaseModel):
    """`custo=None` (ou vazio) apaga o valor próprio e a conta volta a herdar o preço
    do fornecedor. Não é zero: zero seria uma conta de graça."""
    custo: Optional[float | str] = None


@app.post("/parceiros/{parceiro_id}/custo")
async def definir_custo_conta_route(parceiro_id: int, body: CustoContaPropriaRequest,
                                    dono: str = Depends(dono_efetivo)):
    try:
        ok = await definir_custo_conta(parceiro_id, dono, body.custo)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not ok:
        raise HTTPException(status_code=404, detail="conta não encontrada")
    return {"salvo": True, "custo": body.custo if body.custo not in ("", None) else None}


class RenovacaoRequest(BaseModel):
    """Renovação paga por uma conta: valor e DATA do pagamento (AAAA-MM-DD). A data
    decide o mês em que o dinheiro entra no P/L, então não tem default."""
    valor: float | str
    data: str


@app.post("/parceiros/{parceiro_id}/renovacoes")
async def adicionar_renovacao_route(parceiro_id: int, body: RenovacaoRequest,
                                    dono: str = Depends(dono_efetivo)):
    try:
        item = await adicionar_renovacao(parceiro_id, dono, body.valor, body.data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if item is None:
        raise HTTPException(status_code=404, detail="conta não encontrada")
    return {"salvo": True, "renovacao": item}


@app.delete("/parceiros/{parceiro_id}/renovacoes/{renovacao_id}")
async def remover_renovacao_route(parceiro_id: int, renovacao_id: str,
                                  dono: str = Depends(dono_efetivo)):
    if not await remover_renovacao(parceiro_id, dono, renovacao_id):
        raise HTTPException(status_code=404, detail="renovação não encontrada")
    return {"removido": True}


@app.post("/parceiros/{parceiro_id}/arquivar")
async def arquivar_parceiro_route(parceiro_id: int, dono: str = Depends(dono_efetivo)):
    ok = await arquivar_parceiro(parceiro_id, dono)
    if not ok:
        raise HTTPException(404, "Parceiro não encontrado.")
    return {"arquivado": True}


class AtualizarBilheteRequest(_BilheteFinanceiroBase):
    data: Optional[str] = None
    esporte: Optional[str] = None
    tipster: Optional[str] = None
    casa: Optional[str] = None
    parceiro: Optional[str] = None
    aposta: Optional[str] = None
    descricao: Optional[str] = None
    stake: Optional[str] = None
    odd: Optional[str] = None
    resultado: Optional[str] = None
    # Stake na MOEDA DA CONTA (s398): a grade vendo em USDT edita o valor que a casa mostra,
    # e o R$ é refeito pela cotação gravada na linha (`repository._origem_pos_edicao`).
    stake_orig: Optional[str] = None
    # Procedência do rótulo de tipster (Fase 0). O front manda 'sugerido' quando vem do
    # botão de auto-atribuição; ausência num set de tipster → 'humano' (default no repo).
    origem_tipster: Optional[str] = None


@app.patch("/bilhetes/{bilhete_id}")
async def atualizar_bilhete_route(bilhete_id: int, body: AtualizarBilheteRequest,
                                  request: Request,
                                  dono: str = Depends(dono_efetivo_ou_bot)):
    campos = {k: v for k, v in body.model_dump().items() if v is not None}
    _recusar_data_vazia(campos)
    # D44 item 3: sem sessão de navegador, quem passou pelo `dono_efetivo_ou_bot` foi o token do
    # bot (a sessão vem primeiro lá). O rastro diz 'bot', e continua correção HUMANA.
    rastro = None if usuario_do_request(request) else ORIGEM_BOT
    ok = await atualizar_bilhete(bilhete_id, campos, dono, rastro=rastro)
    if not ok:
        raise HTTPException(404, "Bilhete não encontrado ou sem campos válidos.")
    # Rótulo HUMANO de tipster é treino novo para o matcher por evidência: derruba o modelo em
    # cache para o próximo lote já aprender da correção. Rótulo 'sugerido' não conta — o modelo
    # não pode aprender do próprio chute (s289, ver app/matcher.py).
    if "tipster" in campos and campos.get("origem_tipster", "humano") != "sugerido":
        matcher.invalidar(dono)
    # Avisos que só o banco sabe (ver `flags_pos_edicao`): mercado trocado em bilhete sem
    # código duplica na próxima captura; data/odd/stake editados em aposta ainda ABERTA de
    # fonte automática são desfeitos pelo próximo envio do robô. Os dois falham em
    # silêncio — a tela aceita e salva —, então o aviso é na hora, para quem está olhando.
    # Uma consulta só, e apenas quando os campos editados interessam.
    # A stake na moeda da conta é uma edição de STAKE para os avisos (s398).
    if "stake_orig" in campos:
        campos = {**campos, "stake": campos["stake_orig"]}
    extra = await flags_pos_edicao(bilhete_id, dono, set(campos))
    return {"atualizado": True, **extra}


@app.post("/parceiros/{parceiro_id}/reativar")
async def reativar_parceiro_route(parceiro_id: int, dono: str = Depends(dono_efetivo)):
    ok = await reativar_parceiro(parceiro_id, dono)
    if not ok:
        raise HTTPException(404, "Parceiro não encontrado.")
    return {"arquivado": False}


class ParceiroRenomearRequest(BaseModel):
    nome: str


@app.get("/parceiros/{parceiro_id}/resumo")
async def resumo_parceiro_route(parceiro_id: int, dono: str = Depends(dono_leitura)):
    """Identidade + nº de apostas da conta. Só o modal de exclusão consome: o número
    que a tela promete apagar tem de vir da mesma consulta que o DELETE usa."""
    res = await resumo_parceiro(parceiro_id, dono)
    if not res:
        raise HTTPException(404, "Conta não encontrada.")
    return res


class ParceiroExcluirRequest(BaseModel):
    # Nome exato da conta, digitado pelo operador no modal. Conferido no repositório
    # — a rota é destrutiva e não pode confiar só no cliente para a confirmação.
    confirmar: str


@app.delete("/parceiros/{parceiro_id}")
async def excluir_parceiro_route(parceiro_id: int, body: ParceiroExcluirRequest,
                                 dono: str = Depends(dono_efetivo)):
    """Exclui a conta e TODAS as apostas dela. Snapshot fica em `lixeira_contas`
    por LIXEIRA_DIAS (restauração manual: scripts/restaurar_conta_lixeira.py)."""
    res = await excluir_parceiro(parceiro_id, dono, body.confirmar)
    if not res.get("ok"):
        motivo = res.get("motivo", "Não foi possível excluir.")
        raise HTTPException(404 if "não encontrada" in motivo else 400, motivo)
    return res


@app.post("/parceiros/{parceiro_id}/renomear")
async def renomear_parceiro_route(parceiro_id: int, body: ParceiroRenomearRequest,
                                  dono: str = Depends(dono_efetivo)):
    res = await renomear_parceiro(parceiro_id, body.nome, dono)
    if not res.get("ok"):
        raise HTTPException(400, res.get("motivo", "Não foi possível renomear."))
    return res


class ParceiroEditarRequest(BaseModel):
    # `nome` já vem no modelo canônico "Parceiro [Fornecedor]": o fornecedor NÃO é coluna,
    # mora dentro do nome (ver `_PARCEIRO_RE` no repositório). O modal de edição monta os
    # dois campos de volta num nome só, exatamente como o de criação.
    nome: str
    # Ausente = mantém a casa atual. Presente = MOVE a conta e todas as apostas dela.
    casa: Optional[str] = None
    # Data de compra da conta (AAAA-MM-DD). Ausente = não mexe. Abre a janela de vida que
    # decide em quais períodos o custo de aquisição aparece na Visão Geral (s322).
    adquirida_em: Optional[str] = None
    # Moeda da conta (s391). Ausente = não mexe. Trocar vale daqui para frente: nenhum
    # bilhete já gravado é reconvertido (decisão do Feca, 03/10/2026).
    moeda: Optional[str] = None


@app.post("/parceiros/{parceiro_id}/editar")
async def editar_parceiro_route(parceiro_id: int, body: ParceiroEditarRequest,
                                dono: str = Depends(dono_efetivo)):
    """Edita nome e/ou casa da conta. Mover de casa arrasta os bilhetes e recalcula a
    assinatura de cada um — `casa` entra no hash junto com `parceiro`."""
    casa = (body.casa or "").strip()
    if casa:
        # Mesma trava do POST /parceiros: a casa é texto, e uma gêmea por caixa/espaço
        # ("Pixbet" quando já existe "PixBet") nasceria aqui se passasse verbatim.
        casa = await casa_oficial(casa)
    # Converte na FRONTEIRA: a coluna é DATE e o asyncpg exige datetime.date — string
    # crua estoura dentro do driver e vira 500 na rota (s314).
    adquirida = (body.adquirida_em or "").strip()
    adquirida_dt = None
    if adquirida:
        try:
            adquirida_dt = _date.fromisoformat(adquirida)
        except ValueError:
            raise HTTPException(400, "Data de aquisição inválida (use AAAA-MM-DD).")
    moeda = _moeda_da_rota(body.moeda)
    res = await editar_parceiro(parceiro_id, body.nome, casa or None, dono, adquirida_dt, moeda)
    if not res.get("ok"):
        motivo = res.get("motivo", "Não foi possível editar a conta.")
        raise HTTPException(404 if "não encontrada" in motivo else 400, motivo)
    return res


# ── Fatia 0: cadastro de tipster (Perfil de Tipster) ──────────────────────────
# NÃO confundir com GET /tipsters acima (autocomplete dos nomes já usados). Estas
# rotas gerem a TABELA `tipsters`. Espelham o CRUD de /parceiros, com dono_efetivo.
# Ver docs/PLANO_TIPSTER.md.

class TipsterCriarRequest(BaseModel):
    nome: str


class TipsterInfoRequest(BaseModel):
    casas: Optional[str] = None
    mercados: Optional[str] = None
    obs: Optional[str] = None
    # Fase B (detecção): faixa de stake típica (aceita número ou "1.234,50") e apelidos/
    # marca d'água (CSV). None = não mexe; "" = limpa. Ver repository.sugerir_tipster.
    stake_min: Optional[float | str] = None
    stake_max: Optional[float | str] = None
    apelidos: Optional[str] = None
    dica_stake: Optional[str] = None
    esportes: Optional[str] = None
    pernas: Optional[Literal["", "1", "2", "3+"]] = None


class TipsterRenomearRequest(BaseModel):
    nome: str


@app.get("/tipsters/cadastro")
async def listar_tipsters_cadastro(arquivados: bool = False, dono: str = Depends(dono_leitura)):
    rows = await list_tipsters_cadastro(dono, incluir_arquivados=arquivados)
    return {"tipsters": rows}


@app.post("/tipsters/cadastro")
async def criar_tipster_route(body: TipsterCriarRequest, dono: str = Depends(dono_efetivo)):
    nome = body.nome.strip()
    if not nome:
        raise HTTPException(400, "Nome do tipster não pode ser vazio.")
    return await criar_tipster(nome, dono)


@app.patch("/tipsters/{tipster_id}/info")
async def atualizar_tipster_info_route(tipster_id: int, body: TipsterInfoRequest,
                                       dono: str = Depends(dono_efetivo)):
    ok = await atualizar_tipster_info(tipster_id, dono, body.casas, body.mercados, body.obs,
                                      stake_min=body.stake_min, stake_max=body.stake_max,
                                      apelidos=body.apelidos, dica_stake=body.dica_stake,
                                      esportes=body.esportes, pernas=body.pernas)
    if not ok:
        raise HTTPException(404, "Tipster não encontrado ou sem campos válidos.")
    return {"atualizado": True}


class BilheteSugRequest(BaseModel):
    """Um bilhete sem tipster, do jeito que a tela da Extração o tem em mãos."""
    id: str
    casa: Optional[str] = ""
    esporte: Optional[str] = ""
    aposta: Optional[str] = ""
    stake: Optional[float | str] = ""      # o front manda STRING BR ("250,00")
    descricao: Optional[str] = ""


class SugerirTipstersRequest(BaseModel):
    bilhetes: list[BilheteSugRequest] = []


@app.post("/tipsters/sugerir")
async def sugerir_tipsters_route(body: SugerirTipstersRequest, dono: str = Depends(dono_efetivo)):
    """Sugere o tipster de cada bilhete a partir do que o dono JÁ ROTULOU à mão (s289).

    Substitui o matcher declarativo (que pontuava o perfil de Tipster / Método) como caminho
    principal — ele fazia 75 % de precisão na carteira do Feca e mandava 212 de 287 erros para
    um tipster só. Ver `app/matcher.py` para a medição e os dois cortes de confiança.

    A resposta diz a `fonte`, e a tela precisa disso:
      · 'evidencia'    — o modelo respondeu; o que não veio é abstenção deliberada, e a coluna
                         fica VAZIA. Não caia no declarativo aqui: era ele que errava.
      · 'declarativo'  — dono sem histórico rotulado suficiente. A tela usa o matcher local,
                         que segue valendo (é ele que acerta 100 % na carteira do Jaao26).

    Casa DEDICADA a 1 tipster (curada em `casa_config`) crava antes de tudo — é curadoria
    humana explícita, mais forte que qualquer inferência. READ-ONLY: nada é gravado aqui; quem
    grava é o PATCH de cada bilhete, com `origem_tipster='sugerido'`."""
    if not body.bilhetes:
        return {"sugestoes": {}, "fonte": "evidencia", "treino": 0}

    dedicadas = await casas_dedicadas(dono)
    dominio = await dominio_esportes(dono)
    modelo = matcher.modelo_em_cache(dono)
    if modelo is None:
        modelo = matcher.treinar(await rotulos_humanos(dono))
        matcher.guardar_modelo(dono, modelo)

    # Só tipster ATIVO pode ser sugerido — arquivado não volta por inferência.
    cadastro = await list_tipsters_cadastro(dono, incluir_arquivados=False)
    ativos = [t["nome"] for t in cadastro]
    ativos_set = set(ativos)
    # Pernas declaradas no perfil (s489). Com TODOS os ativos definidos por pernas não há o que
    # inferir: a contagem decide, mesmo no dono sem histórico nenhum.
    regras = {t["nome"]: t["pernas"] for t in cadastro if t.get("pernas")}
    so_pernas = bool(ativos) and len(regras) == len(ativos)
    fonte = "evidencia" if so_pernas or modelo.treino >= matcher.MIN_TREINO else "declarativo"

    sugestoes: dict[str, str] = {}
    for b in body.bilhetes:
        dono_casa = dedicadas.get(re.sub(r"\s+", "", (b.casa or "").strip().lower()), [])
        if len(dono_casa) == 1 and dono_casa[0] in ativos_set and matcher.bate_pernas(
                regras.get(dono_casa[0]), matcher.contar_pernas(b.descricao, b.aposta)):
            sugestoes[b.id] = dono_casa[0]
            continue
        if fonte != "evidencia":
            # Esporte praticamente exclusivo é evidência direta, não inferência: vale mesmo no
            # dono que ainda cai no matcher declarativo.
            dono_esp = matcher.dono_do_esporte(dominio, b.esporte, ativos)
            if dono_esp:
                sugestoes[b.id] = dono_esp
            continue
        # Casa dedicada a 2 donos restringe o pool e o modelo desempata entre eles.
        pool = [n for n in dono_casa if n in ativos_set] if len(dono_casa) == 2 else ativos
        nome = matcher.decidir(modelo, pool, regras, b.casa, b.esporte, b.aposta, b.stake,
                               b.descricao, dominio=dominio)
        if nome:
            sugestoes[b.id] = nome
    # `novatos` + `folga_declarada` abrem a segunda passada NA TELA (s310): onde este modelo se
    # calou, o matcher declarativo do `index.html` pode falar — mas só sobre quem a base mal
    # conhece e só com folga alta. A decisão de QUEM é novato e de QUANTA folga exigir é do
    # servidor de propósito: o declarativo já vive no front, e replicar os dois cortes lá criaria
    # dois números para a mesma regra. Ver `app/matcher.py` para a medição.
    return {"sugestoes": sugestoes, "fonte": fonte, "treino": modelo.treino,
            "novatos": matcher.novatos(modelo, ativos) if fonte == "evidencia" else [],
            "folga_declarada": matcher.FOLGA_DECLARADA}


class SugerirAutoRequest(BaseModel):
    ligado: bool


@app.post("/tipsters/auto")
async def definir_sugerir_auto_route(body: SugerirAutoRequest, dono: str = Depends(dono_efetivo)):
    """Liga ou desliga o "Sugerir tipsters" automático do dono (s488)."""
    await definir_sugerir_auto(dono, body.ligado)
    return {"ligado": body.ligado}


@app.get("/tipsters/auto/pendentes")
async def pendentes_de_sugestao_route(parceiro_id: int, dono: str = Depends(dono_efetivo)):
    """O que o automático deve tentar nesta conta. Pelo ID: conta renomeada com o lote em
    voo continua achando as apostas."""
    conta = await get_parceiro(parceiro_id, dono)
    if not conta:
        raise HTTPException(404, "Parceiro não encontrado.")
    bilhetes = await pendentes_de_sugestao(dono, conta["casa"], conta["nome"])
    return {"ligado": bilhetes is not None, "bilhetes": bilhetes or []}


class GravarSugestoesRequest(BaseModel):
    tentados: list[int] = []
    sugestoes: dict[int, str] = {}


@app.post("/tipsters/auto/gravar")
async def gravar_sugestoes_route(body: GravarSugestoesRequest, dono: str = Depends(dono_efetivo)):
    return {"gravadas": await gravar_sugestoes(dono, body.tentados, body.sugestoes)}


class CasaConfigRequest(BaseModel):
    """Curadoria de uma casa: modo 'dedicada' (1-2 tipsters) ou 'multi' (compartilhada).
    `origem` = 'sharpen' (aplicada da sugestão) | 'custom' (editada à mão)."""
    casa: str
    modo: str
    tipsters: Optional[str] = ""
    origem: Optional[str] = "custom"


@app.get("/casas/config")
async def listar_casas_config(dono: str = Depends(dono_leitura)):
    """Registro de Casas: evidência de pureza + sugestão de casa-feudo + config atual."""
    return {"casas": await casas_visao(dono)}


@app.post("/casas/config")
async def salvar_casa_config_route(body: CasaConfigRequest, dono: str = Depends(dono_efetivo)):
    ok = await salvar_casa_config(dono, body.casa, body.modo, body.tipsters or "", body.origem or "custom")
    if not ok:
        raise HTTPException(400, "Config de casa inválida (modo 'dedicada' com 1-2 tipsters ou 'multi'; origem 'sharpen'/'custom').")
    return {"salvo": True}


# ── Custos por dono (Custo por Tipster + Custos Gerais) ───────────────────────
# Persistem os custos da tela Gestão › Custos no Postgres, por dono (antes só em
# localStorage global → sumiam ao trocar de aparelho). Semeados uma vez pela
# página /dashboard/importar-custos.html. Ver database.custo_store / STATUS s165.
class CustoStoreRequest(BaseModel):
    """Blob de custos do dono: custo_tipster = {tipster:{"YYYY-MM": valor}},
    custo_geral = [{id, tipo, values}]. O front manda sempre o estado completo."""
    custo_tipster: dict = {}
    custo_geral: list = []
    # `semear` = este é o PRIMEIRO envio deste navegador para um servidor que ainda
    # não tinha custo deste dono. Só ele une; a edição normal substitui, senão
    # apagar um lançamento deixaria de funcionar. Ver salvar_custo_store.
    semear: bool = False
    # s459: o que o front LEU do servidor. Com ela o servidor aplica só a diferença (merge de
    # três vias) e duas abas param de apagar o lançamento uma da outra. Sem ela, substitui.
    base: Optional[dict] = None


@app.get("/custos/store")
async def get_custo_store_route(dono: str = Depends(dono_leitura)):
    """Custos do dono. `existe=False` = servidor ainda vazio p/ este dono → o front
    usa o cache local e a página de importação oferece semear a partir do navegador."""
    dados = await get_custo_store(dono)
    if dados is None:
        return {"existe": False, "custo_tipster": {}, "custo_geral": [], "custo_tipster_meta": {}}
    return {"existe": True, **dados}


@app.post("/custos/store")
async def salvar_custo_store_route(body: CustoStoreRequest, dono: str = Depends(dono_efetivo)):
    await salvar_custo_store(dono, body.custo_tipster or {}, body.custo_geral or [],
                             semear=bool(body.semear), base=body.base)
    return {"salvo": True}


# Custo por conta/fornecedor ({fornecedor||casa: numero}) — antes só no localStorage
# dash_custos_v2::<dono> (dashboard gestao.js + extrator index.html). Coluna custo_conta
# de custo_store; endpoint PRÓPRIO p/ não colidir com o blob tipster/geral acima.
class CustoContaRequest(BaseModel):
    custo_conta: dict = {}
    # Ver CustoStoreRequest.semear — mesma regra, mesmo motivo.
    semear: bool = False
    base: Optional[dict] = None     # ver CustoStoreRequest.base (s459)


class CobrancaTipsterRequest(BaseModel):
    """`cobranca` vazio apaga o tipo (volta a "a definir"), que é diferente de
    `sem_cobranca` — um é ausência de resposta, o outro é a resposta."""
    tipster: str
    cobranca: Optional[str] = ""
    parametro: Optional[str] = ""
    ate: Optional[str] = ""


@app.post("/custos/tipster/cobranca")
async def salvar_cobranca_tipster_route(body: CobrancaTipsterRequest,
                                        dono: str = Depends(dono_efetivo)):
    try:
        return await salvar_cobranca_tipster(dono, body.tipster, body.cobranca or "",
                                             body.parametro or "", body.ate or "")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/custos/conta")
async def get_custo_conta_route(dono: str = Depends(dono_leitura)):
    """`existe` = há custo por-conta de verdade no servidor (dict não-vazio). Uma linha
    criada só pelo import de tipster/geral tem custo_conta vazio → existe=False (o front
    ainda oferece importar o por-conta)."""
    dados = await get_custo_conta(dono)
    conta = (dados or {}).get("custo_conta") or {}
    return {"existe": bool(conta), "custo_conta": conta}


@app.post("/custos/conta")
async def salvar_custo_conta_route(body: CustoContaRequest, dono: str = Depends(dono_efetivo)):
    await salvar_custo_conta(dono, body.custo_conta or {}, semear=bool(body.semear), base=body.base)
    return {"salvo": True}


class PrecoFornecedorRequest(BaseModel):
    """Um degrau da tabela de preço: quanto o fornecedor cobra por conta naquela
    casa, a partir de qual data."""
    fornecedor: str
    casa: str
    valor: float | str
    vigente_desde: str


@app.get("/custos/fornecedor")
async def listar_precos_fornecedor_route(dono: str = Depends(dono_leitura)):
    """Histórico completo. O front deriva o vigente de hoje — a régua de qual preço
    valia quando é a MESMA no servidor e na tela (`_preco_vigente_em`)."""
    return {"precos": await listar_precos_fornecedor(dono)}


@app.post("/custos/fornecedor")
async def registrar_preco_fornecedor_route(body: PrecoFornecedorRequest,
                                           dono: str = Depends(dono_efetivo)):
    try:
        return await registrar_preco_fornecedor(
            dono, body.fornecedor, body.casa, body.valor, body.vigente_desde)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/custos/fornecedor/{preco_id}")
async def remover_preco_fornecedor_route(preco_id: int, dono: str = Depends(dono_efetivo)):
    if not await remover_preco_fornecedor(dono, preco_id):
        raise HTTPException(status_code=404, detail="preço não encontrado")
    return {"removido": True}


class SugerirTipsterRequest(BaseModel):
    """Entrada da auto-atribuição (esqueleto). `texto` = marca d'água/apelido lido do
    print — hoje a extração ainda não devolve isso, então a rota é de gaveta/teste."""
    casa: Optional[str] = ""
    stake: Optional[float | str] = None
    texto: Optional[str] = ""


@app.post("/tipsters/sugerir")
async def sugerir_tipster_route(body: SugerirTipsterRequest, dono: str = Depends(dono_efetivo)):
    tipsters = await list_tipsters_cadastro(dono, incluir_arquivados=False)
    sugestoes = sugerir_tipster(
        {"casa": body.casa, "stake": body.stake, "texto": body.texto}, tipsters
    )
    return {"sugestoes": sugestoes}


@app.post("/tipsters/{tipster_id}/arquivar")
async def arquivar_tipster_route(tipster_id: int, dono: str = Depends(dono_efetivo)):
    ok = await arquivar_tipster(tipster_id, dono)
    if not ok:
        raise HTTPException(404, "Tipster não encontrado.")
    return {"arquivado": True}


@app.post("/tipsters/{tipster_id}/reativar")
async def reativar_tipster_route(tipster_id: int, dono: str = Depends(dono_efetivo)):
    ok = await reativar_tipster(tipster_id, dono)
    if not ok:
        raise HTTPException(404, "Tipster não encontrado.")
    return {"arquivado": False}


@app.get("/tipsters/{tipster_id}/resumo")
async def resumo_tipster_route(tipster_id: int, dono: str = Depends(dono_leitura)):
    """Identidade + o que o rename vai tocar. Só o modal de confirmação consome: o número
    que a tela promete atualizar tem de vir da mesma consulta que o UPDATE usa."""
    res = await resumo_tipster(tipster_id, dono)
    if not res:
        raise HTTPException(404, "Tipster não encontrado.")
    return res


@app.post("/tipsters/{tipster_id}/renomear")
async def renomear_tipster_route(tipster_id: int, body: TipsterRenomearRequest,
                                 dono: str = Depends(dono_efetivo)):
    res = await renomear_tipster(tipster_id, body.nome, dono)
    if not res.get("ok"):
        raise HTTPException(400, res.get("motivo", "Não foi possível renomear."))
    # O modelo do matcher é treinado dos rótulos HUMANOS da base e cacheado por dono —
    # ele guarda o nome ANTIGO em todo perfil aprendido. Sem derrubar o cache, a próxima
    # extração sugeriria um tipster que não existe mais, e o `/bilhetes/tipster` gravaria
    # o nome velho de volta na base recém-renomeada (mesma família da casa dedicada
    # apontando para o órfão). Não é opcional: é a 7ª ponta da propagação.
    matcher.invalidar(dono)
    return res


# ── Fatia 1: escada de unidade + resultado em "u" (motor, sem UI ainda) ────────
# O tipster é referenciado por NOME (query param) — evita encoding no path. O render
# de "u" (switch R$⇄u, fmtU) é UI e passa pelo /nova-ui na fatia da interface.

class UnidadeSegmentoRequest(BaseModel):
    tipster: str
    vigente_desde: str
    # float | str: aceita número ou string BR ("1.234,50"); set_unidade normaliza
    # via _num_or_none (mesma máquina de número do resto do sistema).
    valor: float | str


@app.get("/tipsters/unidades")
async def get_escada_route(tipster: str, dono: str = Depends(dono_leitura)):
    return {"escada": await get_escada_unidade(dono, tipster)}


@app.post("/tipsters/unidades")
async def set_unidade_route(body: UnidadeSegmentoRequest, dono: str = Depends(dono_efetivo)):
    res = await set_unidade(dono, body.tipster, body.vigente_desde, body.valor)
    if not res.get("ok"):
        raise HTTPException(400, res.get("motivo", "Não foi possível salvar o valor da unidade."))
    return res


@app.delete("/tipsters/unidades/{unidade_id}")
async def remover_unidade_route(unidade_id: int, dono: str = Depends(dono_efetivo)):
    ok = await remover_unidade(unidade_id, dono)
    if not ok:
        raise HTTPException(404, "Degrau da escada não encontrado.")
    return {"removido": True}


@app.get("/tipsters/resultado-unidades")
async def resultado_unidades_route(tipster: str, dono: str = Depends(dono_leitura)):
    return await resultado_em_unidades(dono, tipster)


@app.get("/tipsters/escadas")
async def escadas_todas_route(dono: str = Depends(dono_leitura)):
    return {"escadas": await get_escadas_todas(dono)}


# ── Vitrine pública de tipster (sem auth, somente leitura) ────────────────────
# sharpen.bet/tipsters/<slug> — o PRÓPRIO Betting Dashboard servido em modo
# público (decisão do Feca, s226: o cliente do tipster navega, filtra e analisa
# como se fosse a base dele — a "experiência Sharpen" — 100% em UNIDADES).
# Duas rotas: a casca (shell do dash + window.MODO_PUBLICO injetado) e o feed
# (/tipsters/<slug>/data, mesmo contrato de /dashboard/data, cache de 5 min).
# SÓ slugs do registro abaixo existem (o resto é 404: nenhum dono vira público
# por acidente). ORDEM IMPORTA: rotas de path dinâmico registradas DEPOIS de
# todas as /tipsters/* de API (o Starlette casa na ordem de registro), e
# /tipsters/{slug}/data ANTES de /tipsters/{slug} (mais específica primeiro).
#
# `plano` (s362) é o SELO do bloco de tipster na sidebar, e por isso saiu de dentro
# do `nome`: "Soh Props - Vip" virou nome `Soh Props` + plano `VIP`. O nome é
# IDENTIDADE e o plano é DIREITO DE ACESSO — coladas na mesma string, a tela não
# consegue dar tipografia diferente a cada uma, e foi isso que rebaixou o nome do
# tipster a metadado da marca Sharpen. `None` = conta sem assinatura: o selo âmbar
# some e a tela diz "Sem plano" (nunca um selo vazio, que leria como defeito).
TIPSTERS_PUBLICOS: dict[str, dict] = {
    "sochutes": {"dono": "SoChutes", "nome": "Só Chutes", "plano": None},
    "zoraesports": {"dono": "ZoraEsports", "nome": "Zora eSports", "plano": None},
    # 3º tipster (s260). O slug é o nome de MARCA (`fleury`); o dono é o username
    # com que ele se cadastrou no site (`Flurray`) — os dois divergem de propósito
    # e é o registro que faz a ponte. Base 100 % em unidades, como o modo pede.
    "fleury": {"dono": "Flurray", "nome": "Fleury", "plano": None},
    # 4º tipster (s264). Aqui marca e username COINCIDEM — conferido na tabela
    # `usuarios` (ativo, cadastro em autosserviço), não deduzido do nome da
    # planilha. Base multiesporte em unidades: escanteios, props e múltiplas.
    "reidocriquete": {"dono": "reidocriquete", "nome": "Rei do Criquete", "plano": None},
    # 5º tipster (s272). Marca e username DIVERGEM de novo, como no Fleury: a
    # marca é `PassaTips VIP` e o username é `passapano` (conferido na tabela
    # `usuarios` — ativo, cadastro em autosserviço em 17/08/2026). Base
    # MULTIESPORTE em unidades: 911 apostas em 20 esportes, 02/06 → 17/08/2026.
    "passatipsvip": {"dono": "passapano", "nome": "PassaTips", "plano": "VIP"},
    # 6º tipster (s306). Marca e username DIVERGEM de novo: a marca é
    # `RogerinComeuMeuSaldo` e o username é `Rogeringambler` (conferido na tabela
    # `usuarios` — ativo, hash de 60 chars, cadastro em autosserviço em
    # 31/08/2026, e-mail maodevaca.precos@gmail.com). O arquivo importado se
    # chama `sobolas.csv` e a marca chegou a ser "SoBolas" no começo da conversa:
    # nem o nome do arquivo nem o apelido inicial são fonte de nada. Base de
    # 393 apostas em unidades, 10/04 → 31/08/2026, em DUAS eras que não se
    # parecem (props de NBA até 30/05; multiesporte a partir de 27/07).
    "rogerincomeumeusaldo": {"dono": "Rogeringambler", "nome": "RogerinComeuMeuSaldo", "plano": None},
    # 7º tipster (s316). Marca, slug e username são TRÊS strings diferentes, e
    # nenhuma delas é o nome do arquivo: os CSV se chamam `SOH PROPS`, a marca
    # que o Feca fechou é `Soh Props - Vip`, o slug é `sohpropsvips` e o username
    # do cadastro é `sohprops` (conferido na tabela `usuarios` — e-mail
    # jabuticabaxp@gmail.com, hash de 60 chars, cadastro em autosserviço e
    # aprovado para `ativo` em 03/09/2026). Base de 7.276 apostas em unidades,
    # 05/01 → 03/09/2026, **100 % prop de jogador de FUTEBOL** — a primeira
    # carteira monomodal do registro. Duas eras de escrita, não de aposta: até
    # 31/03 o título traz o confronto por extenso, de 01/04 em diante é só
    # sobrenome + mercado em código (`olise shot3`).
    # Exclui o Nômade (e não "só o Vip"): as 925 linhas de `Lucas`/`Rafael` de
    # março também são do Vip e sumiriam de uma lista de inclusão.
    "sohpropsvips": {"dono": "sohprops", "nome": "Soh Props", "plano": "VIP",
                     "excluir_tipsters": ["Soh Props - Nômade"]},
    # 8º tipster (s325). Marca e username DIVERGEM pela quinta vez: a marca é
    # `Grego Tips - VIP` (o nome do canal) e o username do cadastro é
    # `gregozxrd` (conferido na tabela `usuarios` — e-mail
    # alyssongrego587@gmail.com, hash de 60 chars, cadastro em autosserviço e
    # aprovado para `ativo` em 06/09/2026). Base de 956 apostas em unidades,
    # 01/08 → 01/09/2026, quase toda **prop de jogador de futebol** (Chutes 472,
    # Anytime 229) — a segunda carteira quase monomodal do registro, depois do
    # Soh Props. O fechamento de agosto que ele publicou no canal (924 apostas,
    # +127,84u, ROI 13,02%) reconcilia com o import: conferência contra fonte
    # externa, não só contra a própria planilha.
    "gregotipsvip": {"dono": "gregozxrd", "nome": "Grego Tips", "plano": "VIP"},
    # 9º slug (26/10/2026), e o 1º que NÃO é a conta inteira. O Soh Props - Nômade é
    # outro grupo dos mesmos donos e mora na MESMA conta `sohprops` (decisão do Feca:
    # "pros donos pode ser juntas", "as planilhas sim tem links diferentes pros
    # clientes"). A coluna `tipster` separa as duas carteiras, e cada slug declara o
    # recorte dele: este mostra SÓ o Nômade, e o `sohpropsvips` acima o exclui.
    # Entra DEPOIS do Vip de propósito: `perfil_publico_do_dono` devolve o 1º slug do
    # dono, e a sidebar dos donos continua sendo a do Vip.
    "sohpropsnomade": {"dono": "sohprops", "nome": "Soh Props", "plano": "NÔMADE",
                       "so_tipsters": ["Soh Props - Nômade"]},
}


def _chave_tipster(nome: str) -> str:
    """Compara nome de tipster sem caixa, espaço nas pontas nem diferença de
    normalização Unicode (o `Ô` pode chegar composto ou decomposto)."""
    import unicodedata
    return unicodedata.normalize("NFC", (nome or "").strip()).casefold()


def recorte_publico(cfg: dict, rows: list[dict]) -> list[dict]:
    """O recorte de tipster de um slug público. Sem `so_tipsters` nem
    `excluir_tipsters` o slug mostra a conta inteira, como sempre mostrou."""
    so = {_chave_tipster(t) for t in cfg.get("so_tipsters") or []}
    fora = {_chave_tipster(t) for t in cfg.get("excluir_tipsters") or []}
    if so:
        rows = [r for r in rows if _chave_tipster(r.get("tipster")) in so]
    if fora:
        rows = [r for r in rows if _chave_tipster(r.get("tipster")) not in fora]
    return rows

_PUBLICO_TTL = 300  # 5 min — feed é público; o cache em memória protege o Postgres
_publico_data_cache: dict[str, tuple[float, bytes, bytes]] = {}  # slug → (ts, json, gzip)
_DASH_SHELL = Path(__file__).parent / "static" / "dash" / "index.html"


def perfil_publico_do_dono(dono: str) -> dict | None:
    """Índice REVERSO do registro: dono (username) → {slug, nome, plano}.

    O registro é chaveado por slug porque é assim que a URL pública chega. O bloco
    da sidebar faz a pergunta ao contrário — "quem é o dono logado?" — e é a MESMA
    fonte que responde às duas, de propósito: um segundo cadastro de nome de marca
    divergiria do primeiro no dia em que alguém renomeasse um só.

    Montado a cada chamada (8 entradas, dicionário literal) em vez de cacheado: o
    custo é nada e um cache aqui seria mais uma coisa a invalidar.
    """
    alvo = (dono or "").casefold()
    for slug, cfg in TIPSTERS_PUBLICOS.items():
        if cfg["dono"].casefold() == alvo:
            return {"slug": slug, "nome": cfg["nome"], "plano": cfg.get("plano")}
    return None


@app.get("/tipsters/{slug}/data")
async def dados_publicos_tipster(slug: str, request: Request, refresh: bool = False):
    """Feed do modo público — mesmo contrato de /dashboard/data (o front é o
    mesmo), montado por dashboard_rows (mesmo P/L derivado; nunca 2ª fórmula).
    `refresh` é aceito e IGNORADO: o botão "Atualizar dados" do dash manda
    ?refresh=1, mas visitante anônimo não fura o cache de 5 min."""
    cfg = TIPSTERS_PUBLICOS.get(slug.lower())
    if not cfg:
        raise HTTPException(404, "Página não encontrada.")
    agora = time.time()
    hit = _publico_data_cache.get(slug.lower())
    if not hit or agora - hit[0] >= _PUBLICO_TTL:
        rows = recorte_publico(cfg, await dashboard_rows([cfg["dono"]]))
        payload = {
            "ok": True,
            "data": rows,
            "builtAt": datetime.now(timezone.utc).isoformat(),
            "count": len(rows),
            "operadores": [cfg["dono"]],
            "dono": cfg["dono"],
        }
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        hit = (agora, body, gzip.compress(body, compresslevel=6))
        _publico_data_cache[slug.lower()] = hit
    if "gzip" in request.headers.get("accept-encoding", "").lower():
        return Response(
            content=hit[2],
            media_type="application/json",
            headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"},
        )
    return Response(content=hit[1], media_type="application/json")


@app.get("/tipsters/{slug}/logo")
async def logo_publica_tipster(slug: str, request: Request):
    """Logo da vitrine pública. Registrada ANTES de `/tipsters/{slug}`: o Starlette
    casa na ordem de registro, e o slug dinâmico engoliria este caminho.

    Sem auth por desenho (a vitrine é pública) e SÓ para slug do registro — o dono
    nunca vem da URL, o que impede pedir a logo de uma conta qualquer pelo username.
    """
    cfg = TIPSTERS_PUBLICOS.get(slug.lower())
    if not cfg:
        raise HTTPException(404, "Página não encontrada.")
    achado = await logo_ler(cfg["dono"])
    if not achado:
        raise HTTPException(404, "Este tipster não tem logo.")
    mime, dados, etag = achado
    return _resposta_logo(mime, dados, etag, request)


@app.get("/tipsters/{slug}")
async def pagina_publica_tipster(slug: str):
    cfg = TIPSTERS_PUBLICOS.get(slug.lower())
    if not cfg:
        raise HTTPException(404, "Página não encontrada.")
    html = _DASH_SHELL.read_text(encoding="utf-8")
    # Injeção ANTES do script de guarda do shell (que redirecionaria para /app):
    # a flag ativa o modo público no front; o <base> resolve os assets relativos
    # (assets/js/…) para /dashboard/, onde o StaticFiles já os serve. Só valores
    # do REGISTRO entram no HTML — nada vindo de fora da caixa.
    inj = (
        "<script>window.MODO_PUBLICO="
        + json.dumps(
            {"slug": slug.lower(), "nome": cfg["nome"], "plano": cfg.get("plano")},
            ensure_ascii=False,
        )
        + ';</script>\n  <base href="/dashboard/">'
    )
    html = html.replace("<head>", "<head>\n  " + inj, 1)
    # HTML segue a regra da casa (middleware força no-cache — s215); o custo real
    # está no feed, que tem o cache de 5 min acima.
    return HTMLResponse(html)


# ── Betting Dashboard (mesma origem) ──────────────────────────────────────────
# Serve o front do dashboard (cópia viva em static/dash/) que lê /dashboard/data,
# filtrado pelo login. A planilha/Apps Script no GitHub Pages segue como backup
# congelado. Montado por ÚLTIMO de propósito: o Starlette casa rotas na ordem de
# registro, então /dashboard/data (definida acima) resolve antes deste StaticFiles;
# só /dashboard/ e /dashboard/assets|brand/... caem aqui. O shell é estático e não
# sensível (o dado é que exige cookie em /dashboard/data); abrir sem login carrega
# a casca mas a chamada de dados retorna 401.
app.mount(
    "/dashboard",
    StaticFiles(directory=str(Path(__file__).parent / "static" / "dash"), html=True),
    name="dashboard",
)

