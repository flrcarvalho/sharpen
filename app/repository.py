import asyncio
import hashlib
import json
import logging
import re
import math
import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

import asyncpg

from database import get_pool
import casa_chave as _cc
from descricao_check import checar_descricao, checar_fidelidade, resumo_lote
from descricao_ficha import linha_partida_virgula
from tradutor import _num_bloco  # noqa: F401  (reexport — ver a nota no lugar antigo)

logger = logging.getLogger("scanner")

# Colunas do TSV (índices 0–9)
_COLS = ["data", "esporte", "tipster", "casa", "parceiro",
         "aposta", "descricao", "stake", "odd", "resultado"]

_RESULTADOS_VALIDOS = {"W", "L", "V", "HW", "HL"}


def _norm_odd(v: str) -> str:
    """Normaliza odd para 2 casas decimais antes de gerar a assinatura.

    Absorve variações de precisão entre chunks paralelos: o AI pode ler
    a odd exibida no cabeçalho ("1,83") ou calcular RO/stake ("1,8331168...").
    Ambas representam a mesma aposta; sem normalização viriam assinaturas
    diferentes e o UPSERT falharia, inserindo duplicatas silenciosas.
    """
    try:
        return f"{round(float(v.replace(',', '.')), 2):.2f}"
    except (ValueError, AttributeError):
        return v


def chave_orfa(casa, parceiro, data, aposta, stake, odd) -> tuple:
    """Identidade de uma linha SEM código, para a Migração B do UPSERT.

    Quando um bilhete chega COM código e já existe no banco uma linha do mesmo bilhete
    SEM código (re-extração que perdeu o ID, import por imagem anterior ao XLS), a
    Migração B adota a linha antiga em vez de inserir uma nova. Esta é a chave que
    decide "é o mesmo bilhete".

    A odd entra NORMALIZADA, pela mesma régua de `_assinatura` — que é quem define, no
    resto do sistema, se duas linhas são o mesmo bilhete. Comparando a string CRUA,
    `14` e `14,00` eram odds diferentes: a órfã não era adotada, o bilhete liquidado
    entrava como linha NOVA e a velha ficava `aberta` para sempre, sem erro e sem aviso
    (s327 — a múltipla do Falkirk na Betnacional, que ainda apareceu na Caixa como
    R$ 150,00 "em aberto" num dia em que a casa não tinha pendente nenhuma).

    `descricao` fica DE FORA de propósito: a Migração B nasceu para casar linha de
    import por imagem com a captura da casa, e é justamente a descrição que diverge
    entre as duas. Quem restringe é data+aposta+stake+odd, na mesma conta e no mesmo dono.
    """
    return (casa or "", parceiro or "", data or "", aposta or "",
            stake or "", _norm_odd(odd or ""))


def _num_or_none(v) -> float | None:
    """Converte número ("1.234,50" / "1,81" / "75.2606") para float; None se ilegível.

    Duas convenções coexistem no histórico:
      - BR com vírgula decimal: "1.234,50" → ponto é milhar, vírgula é decimal.
      - Odd calculada com ponto decimal: "75.26066..." (múltiplas Betano, s50),
        sem vírgula nenhuma → o ponto JÁ é o separador decimal.

    Regra: se há vírgula, ela manda (ponto = milhar). Sem vírgula, o ponto é
    decimal e deve ser preservado — removê-lo transformava "75.26" em 7526...,
    estourando o P/L derivado. Confirmado no banco: 5 odds nesse formato, 0 stakes.

    Devolve None (não 0.0) quando ausente/ilegível — para os pontos onde um valor
    inválido NÃO pode virar zero em silêncio: o guard de odd em `calcular_pl` (uma
    vitória com odd ilegível não pode virar −stake) e a validação de entrada da API.
    """
    if v is None:
        return None
    s = str(v).strip().rstrip(".")  # remove reticências/ponto solto ao final
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")  # padrão BR: ponto = milhar
    # sem vírgula: o ponto (se houver) já é decimal — não mexe
    try:
        return float(s)
    except ValueError:
        return None


def _num(v) -> float:
    """`_num_or_none` com 0.0 no lugar de None — compat com os filtros `> 0` a jusante."""
    n = _num_or_none(v)
    return n if n is not None else 0.0


def _dec(v) -> Decimal | None:
    """Número para coluna NUMERIC. O asyncpg não converte: float levanta `DataError`
    dentro do driver. `str()` antes, para não levar o lixo binário do float."""
    if v is None or v == "":
        return None
    return Decimal(str(v))


def calcular_pl(stake, odd, resultado, freebet=None) -> float | None:
    """P/L líquido da aposta (= coluna L da planilha de origem).

    Campo DERIVADO — calculado sob demanda na leitura, nunca persistido. Assim
    edições de stake/odd/resultado refletem na hora e o app continua só lendo
    o banco. Espelha o SWITCH da planilha:

        Valor (retorno bruto)        P/L = Valor − stake
        W  → stake × odd
        L  → 0
        V  → stake                   (void/cashout=stake → P/L = 0)
        HW → (stake/2) × odd + stake/2
        HL → stake/2

    A odd já vem normalizada pelas regras de extração (W: RO÷stake com boost;
    cashout≠stake: cashout÷stake), então `stake × odd` reproduz o retorno real
    sem tratamento extra. Retorna None enquanto a aposta está aberta (sem
    resultado), equivalente ao "-" da planilha.

    FREEBET (`MASTER_RESULTADO §5.8`, decisão do Feca de 03-04/10/2026): `freebet` é a
    parte do stake que foi dinheiro da CASA (coluna `stake_freebet`, mesma unidade da
    stake). O retorno não muda; muda o que saiu do bolso:

        P/L = retorno − (stake − freebet)     em W e L
        V   → 0                               a casa devolve a freebet como CRÉDITO
        HW / HL com freebet → None            sem amostra: "a conferir", não liquidar

    Sem freebet (None, 0, ilegível ou maior que a stake) o P/L é o de sempre, ao centavo.

    CASHOUT de freebet INTEIRA vale 0 pela §5.8 (volta como NOVA freebet). Ele chega como W
    com `odd = cashout ÷ stake` (§5.6), e só é reconhecível quando a odd fica ABAIXO DE 1:
    vitória nenhuma paga menos que o stake, então W com odd < 1 é cashout por construção —
    prova, não estimativa (Jonathan, Superbet `899Z-EBX0V7`: R$ 30 → R$ 23,83, odd 0,794).
    LACUNA CONHECIDA: cashout de freebet ACIMA do stake segue indistinguível de vitória sem
    a captura marcar o cashout (BACKLOG 4.0a).
    """
    res = (resultado or "").strip().upper()
    if res not in _RESULTADOS_VALIDOS:
        return None
    s = _num(stake)
    # A odd só entra em W e HW. Nesses, uma odd ilegível/≤0 NÃO pode virar 0.0 em
    # silêncio (transformaria uma vitória em −stake no P/L da grade e no agregado).
    # Devolve None = "não calculável" → a linha é tratada como aberta: fica fora do
    # feed e dos KPIs, e a Análise IA já sinaliza "sem odd" para o operador corrigir.
    # Para L/V/HL a odd é irrelevante ao P/L, então não bloqueia.
    o = 0.0
    if res in ("W", "HW"):
        o = _num_or_none(odd)
        if o is None or o <= 0:
            return None
    valor = {
        "W":  s * o,
        "L":  0.0,
        "V":  s,
        "HW": (s / 2) * o + (s / 2),
        "HL": s / 2,
    }[res]
    fb = _freebet_valida(freebet, s)
    if fb:
        if res == "V":
            return 0.0
        if res in ("HW", "HL"):
            return None
        if res == "W" and o < 1 and fb >= s - 0.005:
            return 0.0                          # cashout de freebet inteira (ver acima)
        return round(valor - (s - fb), 2)
    return round(valor - s, 2)


def _freebet_valida(freebet, stake: float) -> float:
    """A freebet que vale para a conta, ou 0. Ausente, ilegível, ≤ 0 ou MAIOR que a stake
    não é freebet de nada: a aposta conta como normal (o comportamento de antes da regra)."""
    if freebet is None or freebet == "":
        return 0.0
    fb = _num_or_none(freebet)
    if fb is None or fb <= 0 or fb > stake + 0.005:
        return 0.0
    return fb


def dinheiro_real(stake, freebet=None) -> float:
    """O que saiu do BOLSO do apostador: `stake − freebet` (§5.8). É o que conta como
    turnover e o que a Caixa desconta do saldo quando a aposta é feita."""
    s = _num(stake)
    return round(s - _freebet_valida(freebet, s), 2)


def unidade_vigente(escada, data_iso: str | None) -> float | None:
    """Valor da unidade (R$) vigente numa data, dada a ESCADA de um tipster.

    `escada` = lista de segmentos {vigente_desde: 'YYYY-MM-DD', valor: float}, cada um
    dizendo "a partir de vigente_desde, 1u vale `valor` reais" (função-degrau no tempo).
    Retorna o valor do degrau ativo em `data_iso`. Datas ANTES do primeiro degrau usam
    o primeiro valor (a 1ª stake vale da primeira aposta pra trás também — sem buraco de
    "sem stake", regra do Feca). Escada vazia ou data ilegível → None.

    NUNCA reprocessa o passado com a unidade nova: é o degrau que preserva o resultado
    real em u (o exemplo dos 135u do PLANO_TIPSTER). Mesma filosofia derivada de
    `calcular_pl` — nada em "u" é persistido; guarda-se só a escada.
    """
    if not escada or not data_iso:
        return None
    segs = sorted(escada, key=lambda s: s["vigente_desde"])
    aplicavel = segs[0]["valor"]  # clamp à esquerda: antes do 1º degrau vale o 1º valor
    for s in segs:
        if s["vigente_desde"] <= data_iso:
            aplicavel = s["valor"]
        else:
            break
    return aplicavel


def pl_em_unidades(linhas, escada, unidade_fallback: float | None = None) -> dict:
    """Resultado em UNIDADES de um conjunto de apostas de UM tipster.

    `linhas` = lista de {pl: float, data: 'YYYY-MM-DD'} já com o P/L em R$ derivado
    (calcular_pl) e a data resolvida. Para cada aposta divide o P/L pela unidade
    VIGENTE NA DATA dela (degrau) e soma:  P/L em u = Σ (pl_R$ ÷ unidade_da_data).

    Sem escada: cai no `unidade_fallback` (a stake média do cliente) e marca
    usou_fallback. Sem escada E sem fallback: a aposta entra em sem_unidade e fica de
    fora da soma. O número em u só é "de carteira honesto" quando sem_unidade == 0
    (senão a soma é parcial → a UI avisa).
    """
    total = 0.0
    usou_fallback = False
    sem_unidade = 0
    n = 0
    for ln in linhas:
        pl = ln.get("pl")
        if pl is None:
            continue
        u = unidade_vigente(escada, ln.get("data"))
        if u is None and unidade_fallback is not None:
            u, usou_fallback = unidade_fallback, True
        if u is None or u <= 0:
            sem_unidade += 1
            continue
        total += pl / u
        n += 1
    return {"u": round(total, 2), "usou_fallback": usou_fallback,
            "sem_unidade": sem_unidade, "n": n}


def sugerir_tipster(bilhete: dict, tipsters: list, *, limite: int = 3) -> list[dict]:
    """ESQUELETO da auto-atribuição (Perfil de Tipster, Fase B) — função PURA.

    Dado um `bilhete` ({casa, stake, texto}) e a lista de tipsters CADASTRADOS (cada um
    com nome, casas, stake_min, stake_max, apelidos), pontua e ranqueia os candidatos.
    NÃO está plugada na extração — é de gaveta: quando a extração passar a devolver o
    texto de marca d'água do print (`texto`), esta função vira a sugestão do tipster.

    Sinais (pesos):
      - apelido / marca d'água presente no texto → +100 (forte e específico)
      - casa do bilhete entre as casas do tipster → +10
      - stake dentro da faixa [stake_min, stake_max] → +5
    Só devolve candidatos com score > 0, do maior pro menor. O sort é estável → empate
    preserva a ordem de entrada. Comparações são case-insensitive e ignoram espaços.
    """
    def _norm(s):
        return s.strip().lower() if isinstance(s, str) else ""

    def _slug(s):
        return re.sub(r"\s+", "", _norm(s))

    casa = _slug(bilhete.get("casa"))
    texto = _norm(bilhete.get("texto"))
    stake = _num_or_none(bilhete.get("stake"))

    ranked = []
    for t in tipsters:
        score, motivos = 0, []
        apelidos = [a for a in (_norm(x) for x in (t.get("apelidos") or "").split(",")) if a]
        if texto and any(a in texto for a in apelidos):
            score += 100
            motivos.append("apelido")
        casas = {c for c in (_slug(x) for x in (t.get("casas") or "").split(",")) if c}
        if casa and casa in casas:
            score += 10
            motivos.append("casa")
        smin, smax = t.get("stake_min"), t.get("stake_max")
        if stake is not None and (smin is not None or smax is not None):
            if (smin is None or stake >= smin) and (smax is None or stake <= smax):
                score += 5
                motivos.append("stake")
        if score > 0:
            ranked.append({"nome": t.get("nome"), "score": score, "motivos": motivos})
    ranked.sort(key=lambda r: r["score"], reverse=True)
    return ranked[:limite] if limite else ranked


# Parceiro no formato "Conta [Fornecedor]" → separa conta e fornecedor.
# Mesmo regex do Code.gs (getData) para o dashboard bater com a planilha.
_PARCEIRO_RE = re.compile(r"^(.+?)\s*\[(.+?)\]$")


def _data_iso(v) -> str | None:
    """Data do banco (DD/MM/YYYY) → ISO (YYYY-MM-DD), formato que o dashboard espera.

    Passa direto se já estiver em ISO. Devolve None se ilegível (a linha é então
    descartada do feed, espelhando o filtro de data do Code.gs).
    """
    s = (v or "").strip() if isinstance(v, str) else (str(v).strip() if v else "")
    if not s:
        return None
    if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        return s
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", s)
    if m:
        d, mth, y = m.groups()
        return f"{y}-{int(mth):02d}-{int(d):02d}"
    return None


# ── Validação de entrada (fronteira da API) ───────────────────────────────────
# Um valor financeiro inválido nunca deve entrar no banco e contaminar o P/L
# derivado (odd×stake). Estas checagens são a barreira usada pelos validators
# Pydantic das rotas de escrita (PATCH/manual). Vazio = permitido (campo opcional
# ou "limpar"); quando preenchido, tem de ser válido.

def resultado_valido(v) -> bool:
    """True se `v` é vazio (aposta aberta) ou um código de resultado conhecido."""
    s = (str(v).strip().upper() if v is not None else "")
    return s == "" or s in _RESULTADOS_VALIDOS


# Resultados em que a odd é LOAD-BEARING: sem ela `calcular_pl` devolve None e a linha
# some do feed. Em L/V/HL o P/L não usa odd (perda = −stake, void = 0), então exigir odd
# ali marcava como "aguardando" uma linha que já está completa para todo efeito de dinheiro.
_RESULTADOS_ODD_OBRIGATORIA = frozenset({"W", "HW"})


def estado_extracao(resultado, odd) -> str:
    """Deriva `extraction_state` de (resultado, odd). 'resolvida' EXIGE resultado
    canônico; a odd só é exigida onde o P/L depende dela (W/HW). Decisão do Feca
    (sessão 133): resultado sem odd não é 'resolvida limpa' — mas isso valia para a
    VITÓRIA, cujo P/L fica não-calculável. Alinhado com `calcular_pl` na s259.

    **Por que mudou:** L/V/HL sem odd ficavam 'aberta' PARA SEMPRE — o P/L estava certo
    e a linha aparecia no feed (`dashboard_rows` não gateia por estado), mas o badge
    âmbar as contava como "aguardando resultado" e elas nunca saíam de lá. Caso real que
    fechou o diagnóstico (s259): 4 múltiplas PERDIDAS da Betfair que a casa entregou sem
    `combinedOdds` — o usuário via 6 pendências onde havia 2. Era o achado
    `docs/auditoria_turbo/gerente_Codigo.md:29`.

    A odd continua sinalizada como pendência onde importa: o chip "Sem odd" da grade
    (`_PENDENCIAS_SQL`) e a nota do RAIO-X (`analisar_extracao`) contam por campo vazio,
    não por `extraction_state` — quem quer completar a odd de uma perda continua achando
    a linha."""
    res = (resultado or "").strip().upper()
    if res not in _RESULTADOS_VALIDOS:
        return "aberta"
    if res in _RESULTADOS_ODD_OBRIGATORIA and (_num_or_none(odd) or 0) <= 0:
        return "aberta"
    return "resolvida"


def valor_monetario_valido(v) -> bool:
    """True se `v` é vazio ou um número > 0 (stake/odd). Rejeita lixo e ≤ 0."""
    s = (str(v).strip() if v is not None else "")
    if not s:
        return True
    n = _num_or_none(s)
    return n is not None and n > 0


def data_valida(v) -> bool:
    """True se `v` é vazio ou uma data reconhecível (DD/MM/YYYY ou ISO)."""
    s = (str(v).strip() if v is not None else "")
    return not s or _data_iso(s) is not None


# ── O LEITOR confere o TIPO de cada campo, não só a contagem (s417, parecer 020) ──────────
# Na BetMartini de 14/10 às 14:43 a IA pulou a coluna Tipster e, em duas linhas, pôs um campo
# vazio a mais antes do código: a contagem deu 11, a descrição caiu em Aposta, a stake em
# Descrição, a odd em Stake, e o conferidor de stake trocou a odd 4,761 pela stake 25,00. As
# duas foram gravadas sem odd. A linha de 10 campos (só o Tipster pulado) também era lida
# deslocada, com o código no Resultado, e o `validar_linhas` a recusava em silêncio.
#
# A regra: cada campo no seu tipo. Linha fora do tipo tem UMA hipótese de conserto, a do
# defeito medido (Tipster pulado; o campo vazio que sobrar entre o Resultado e o Código
# sai). Se a linha consertada bate em TODOS os campos, ela vale; senão é RECUSADA, nunca
# gravada: no `/extrair` ela sai do lote e a cobertura a pede de novo à IA.
# Código: só o que NÃO pode ser código (espaço, dinheiro com vírgula, data). O resto, código
# curto ou trocado, é com o `corrigir_codigos_tsv`, que o confere contra o texto do robô.
_CODIGO_RE = re.compile(r"^\S+$")
_SO_NUMERO = re.compile(r"[\d.,]+")
_PARECE_DESCRICAO = re.compile(r"\[[^\]]+\]|\s//\s")


def _chave_casa(c) -> str:
    return re.sub(r"[^0-9a-z]", "", str(c or "").casefold())


def conferir_linha(parts: list[str], casa: str | None = None,
                   categorias: set[str] | frozenset | None = None,
                   exige_codigo: bool = False, exige_odd: bool = True,
                   odd_vazia: set[str] | frozenset | None = None,
                   conta: str | None = None) -> list[str]:
    """Os campos fora do TIPO numa linha da planilha (Data … Código). `[]` = linha boa.

    data no campo de data · número > 0 na stake e na odd (odd vazia é recusa, aberta ou
    liquidada, com `exige_odd`, MENOS no código cujo bloco manda deixá-la vazia: `odd_vazia`,
    s423) · resultado conhecido ou vazio · código com cara de código
    (nunca dinheiro nem data; obrigatório com `exige_codigo`) · casa igual à da captura (com
    `casa`) · Aposta é categoria (`categorias`), e nunca uma descrição · Descrição nunca é
    só um número."""
    if len(parts) < 10:
        return ["colunas"]
    p = [str(x).strip() for x in parts[:11]] + [""] * max(0, 11 - len(parts))
    out = []
    if p[0] and _data_iso(p[0]) is None:
        out.append("data")
    if not p[1] or _data_iso(p[1]) or _SO_NUMERO.fullmatch(p[1]) or _PARECE_DESCRICAO.search(p[1]):
        out.append("esporte")
    if (_num_or_none(p[7]) or 0) <= 0:
        out.append("stake")
    # s423: a extensão ESCREVE no bloco "deixe a odd VAZIA" quando a casa não manda a cotação
    # (sistema da 1xBet sem `Coef`, `content.js`). Exigir a odd ali recusava a linha que a IA
    # escreveu certa, e a repescagem devolvia a mesma: a aposta sumia sem erro.
    if p[8] or (exige_odd and not (odd_vazia and p[10] in odd_vazia)):
        if (_num_or_none(p[8]) or 0) <= 0:
            out.append("odd")
    if not resultado_valido(p[9]):
        out.append("resultado")
    if p[10]:
        if not _CODIGO_RE.match(p[10]) or "," in p[10] or _data_iso(p[10]):
            out.append("código")
    elif exige_codigo:
        out.append("código")
    # A casa da captura e a que a IA escreve diferem em grafia (`Stake.com` × `Stake`): vale
    # uma conter a outra. OUTRA casa (`SportingBet` numa captura da MyStake) não. Vazia passa:
    # não é sinal de coluna trocada (medido: 3 linhas boas na sombra), e o `/salvar` grava a
    # casa da conta de qualquer jeito; o deslocamento os outros campos pegam.
    if casa is not None and p[3]:
        a_, b_ = _chave_casa(p[3]), _chave_casa(casa)
        if not a_ or not b_ or (a_ not in b_ and b_ not in a_):
            out.append("casa")
    # A casa no campo do Tipster é a assinatura do Tipster pulado (a extração da BetMartini).
    if casa is not None and p[2] and _chave_casa(p[2]) == _chave_casa(casa):
        out.append("tipster")
    # A casa no campo do Parceiro também é coluna trocada, MENOS quando a conta se chama como a
    # casa (`conta`, s493): ali é o valor certo, e a recusa derrubava TODA linha da IA (Jaao26,
    # conta "Thunderpick" na Thunderpick: 18 leituras seguidas sem gravar o que foi à IA).
    if casa is not None and p[4] and _chave_casa(p[4]) == _chave_casa(casa) \
            and _chave_casa(conta) != _chave_casa(casa):
        out.append("parceiro")
    if not p[5] or _PARECE_DESCRICAO.search(p[5]) or _SO_NUMERO.fullmatch(p[5]) or (
            categorias is not None and p[5] not in categorias):
        out.append("aposta")
    if not p[6] or _SO_NUMERO.fullmatch(p[6]):
        out.append("descrição")
    return out


# As assinaturas de linha DESLOCADA que o `/salvar` barra em qualquer origem (bot, import,
# extensão): descrição ou número no campo da Aposta, número sozinho no da Descrição. As outras
# checagens são do leitor do `/extrair`, onde a casa e a categoria são conhecidas.
def deslocada(parts: list[str]) -> bool:
    if len(parts) < 10:
        return False
    import taxonomia
    e, a, d = str(parts[1]).strip(), str(parts[5]).strip(), str(parts[6]).strip()
    return bool(_PARECE_DESCRICAO.search(a) or _SO_NUMERO.fullmatch(a)
                or (d and (_SO_NUMERO.fullmatch(d) or d in taxonomia.categorias_canonicas()))
                or (e and (_data_iso(e) or _SO_NUMERO.fullmatch(e) or _PARECE_DESCRICAO.search(e))))


_CATEGORIAS_DONO: dict = {}


async def categorias_do_dono(dono: str) -> frozenset:
    """As categorias que valem no leitor: o Master (`taxonomia`) unido às que a base do dono
    já usa (Especiais, Aumentadas, Dupla, Defesas: ~500 das 14.962 linhas de 30 dias, fora do
    Master até a etapa 2), sem as que têm cara de descrição. Cache de 10 min por dono."""
    import time as _t
    import taxonomia
    agora = _t.monotonic()
    c = _CATEGORIAS_DONO.get(dono)
    if c and agora - c[0] < 600:
        return c[1]
    cats = set(taxonomia.categorias_canonicas())
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            for r in await conn.fetch("SELECT DISTINCT aposta FROM bilhetes WHERE dono = $1 "
                                      "AND aposta IS NOT NULL AND aposta <> ''", dono):
                if not _PARECE_DESCRICAO.search(r["aposta"]):
                    cats.add(r["aposta"])
    except Exception:  # noqa: BLE001 — sem a base, só o Master (mais recusa, nunca grava errado)
        logger.warning("leitor: categorias da base de %s indisponíveis", dono, exc_info=True)
        # s459 (auditoria de 17/11, SERVIDOR P5): o ramo de ERRO não vai para o cache. Antes
        # ele ficava 10 min como se fosse a resposta, e o leitor recusava as categorias da
        # base (Especiais, Aumentadas) muito depois de o banco ter voltado.
        return frozenset(cats)
    _CATEGORIAS_DONO[dono] = (agora, frozenset(cats))
    return _CATEGORIAS_DONO[dono][1]


def alinhar_linha(parts: list[str], **kw) -> tuple[list[str] | None, bool, list[str]]:
    """(linha, realinhada?, motivos). A linha boa volta como veio. A fora do tipo tenta a
    hipótese do Tipster pulado; se ainda não bate, volta `None` com os motivos da ORIGINAL."""
    p = [str(x).strip() for x in parts]
    extra = p[11:]                                   # 12ª coluna (sistema), do backend
    motivos = conferir_linha(p[:11], **kw)
    if not motivos:
        return p[:11] + extra if len(p) >= 11 else p + [""] * (11 - len(p)), False, []
    q = p[:2] + [""] + p[2:]
    # o campo vazio que sobrou ENTRE o Resultado e o Código sai (5525074378, 5525070140)
    while len(q) > 11 and q[10] == "" and q[11] != "":
        del q[10]
    while len(q) > 11 and q[-1] == "":
        q.pop()
    if len(q) == 10:
        q.append("")
    if len(q) == 11 and not conferir_linha(q, **kw):
        return q, True, []
    return None, False, motivos


_ODD_VAZIA_RE = re.compile(r"deixe a odd vazia", re.I)


def codigos_odd_vazia(texto: str | None) -> frozenset:
    """Códigos cujo bloco cru manda deixar a odd VAZIA (a casa não informou a cotação; a
    instrução é da extensão, `content.js`). Função PURA, pelo mesmo recorte da cobertura."""
    return frozenset(c for c, b in blocos_por_codigo(texto).items() if _ODD_VAZIA_RE.search(b))


def odd_vazia_ganha(tsv: str) -> list[str]:
    """Códigos (ou a descrição, sem código) das linhas W/HW sem odd: P/L incalculável, a linha
    fica `aberta` (`estado_extracao`) e o Feca é avisado (s423)."""
    out = []
    for line in (tsv or "").split("\n"):
        p = line.rstrip("\r").split("\t")
        if len(p) < 10 or p[0].strip().lower() in ("data", "date"):
            continue
        if not p[8].strip() and p[9].strip().upper() in _RESULTADOS_ODD_OBRIGATORIA:
            out.append((p[10].strip() if len(p) > 10 else "") or p[6].strip()[:60])
    return out


def alinhar_tsv(tsv: str, **kw) -> tuple[str, dict]:
    """O leitor sobre o TSV inteiro: linha boa passa, realinhável é realinhada, e a fora do
    tipo SAI (texto livre e cabeçalho passam intactos). Devolve (tsv, {realinhadas,
    recusadas, exemplos})."""
    out, realinhadas, recusadas, exemplos = [], 0, 0, []
    for line in (tsv or "").split("\n"):
        parts = line.rstrip("\r").split("\t")
        if len(parts) < 10 or parts[0].strip().lower() in ("data", "date", "código"):
            out.append(line)
            continue
        linha, re_, motivos = alinhar_linha(parts, **kw)
        if linha is None:
            recusadas += 1
            if len(exemplos) < 5:
                exemplos.append({"codigo": next((x.strip() for x in reversed(parts)
                                                 if x.strip()), ""), "motivos": motivos})
            continue
        realinhadas += re_
        out.append("\t".join(linha))
    return "\n".join(out), {"realinhadas": realinhadas, "recusadas": recusadas,
                            "exemplos": exemplos}


def parse_tsv(tsv: str) -> list[dict]:
    """Converte bloco TSV em lista de dicts. Ignora linhas vazias e cabeçalho.

    NUNCA usar `line.strip()` aqui: a 1ª coluna (Data) pode vir legitimamente VAZIA — a
    própria instrução manda deixar em branco quando a casa não informa a data — e aí a
    linha começa com TAB. O `strip()` engolia esse TAB e **deslocava todas as colunas uma
    casa à esquerda**: `odd` recebia 'W', `resultado` recebia o código, e o `validar_linhas`
    rejeitava 100% do lote. O `/salvar` devolvia "0 novos · N alertas" e não gravava nada,
    sem erro visível. Foi o que engoliu 5 dias de Betfair quando a casa mudou o formato de
    data (sessão 193) — bug GERAL, não daquela casa. Recorta só a quebra de linha e faz o
    strip por CAMPO, que limpa espaços sem destruir a informação de campo vazio.
    """
    rows = []
    for line in tsv.splitlines():
        line = line.rstrip("\r\n")
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split("\t")]
        if len(parts) < 10:
            continue
        # Leitor (s417, parecer 020): a linha DESLOCADA (Tipster pulado) é realinhada se a
        # hipótese bate em todos os campos; se não, segue na MESMA posição (o front casa as
        # recusas pela posição) marcada, e o `validar_linhas` a recusa. Nunca grava.
        desloc = False
        if deslocada(parts) or (len(parts) == 10 and not resultado_valido(parts[9])):
            linha, _re, _m = alinhar_linha(parts, exige_odd=False)
            if linha is not None:
                parts = linha
            else:
                desloc = True
        row = dict(zip(_COLS, parts[:10]))
        if desloc:
            row["_deslocada"] = True
        # Ignora linha de cabeçalho se presente
        if row["data"].lower() in ("data", "date", "código"):
            continue
        # 11ª coluna: código do bilhete (opcional)
        codigo = parts[10].strip() if len(parts) > 10 else ""
        if codigo:
            row["codigo_bilhete"] = codigo
            # A IA às vezes copia a linha partida da casa (`0.0,-0.5`); o MASTER_DESCRICAO
            # §10.1.1 quer o quarto de linha. Só COM código: sem ele a descrição entra na
            # assinatura, e a releitura de linha antiga deixaria de deduplicar.
            row["descricao"] = linha_partida_virgula(row["descricao"])
        # 12ª coluna: estrutura de SISTEMA, no formato `"<N>x <rótulo>"` (ex.: `3x Duplas`) —
        # o mesmo rótulo que a casa imprime no cabeçalho do bilhete. Ela NÃO é escrita pela
        # IA: o backend a anexa a partir do texto-fonte (`anexar_sistema_tsv`), casando pelo
        # código. Ausente = bilhete de linha única, que é o caso normal.
        if len(parts) > 11 and parts[11].strip():
            m = _SISTEMA_COL_RE.match(parts[11].strip())
            if m:
                row["sistema_linhas"] = int(m.group(1))
                row["sistema"] = m.group(2).strip()
        rows.append(row)
    return rows


# ── Estrutura de SISTEMA: do texto-fonte para a 12ª coluna ────────────────────
# `3 x Duplas` (3 apostas de 2 seleções) e a TRIPLA das mesmas 3 seleções chegam à IA com as
# mesmas odds e a mesma descrição — só a ESTRUTURA os separa, e ela não cabe em nenhuma das 10
# colunas da planilha. Em vez de pedir mais uma coluna à IA (que erraria, e mexeria no formato
# canônico de TODAS as casas), o backend a extrai do texto do robô e a anexa ele mesmo: o robô
# já emite `Tipo: SISTEMA <rótulo> — <N> apostas de <k> seleção(ões)` logo abaixo do
# `[Código: …]`, e o código é a chave. Determinístico, sem IA no caminho.
_SISTEMA_COL_RE = re.compile(r"^(\d+)x\s+(.+)$")
_SISTEMA_TXT_RE = re.compile(
    r"^Tipo:\s*SISTEMA\s+(.+?)\s+—\s+(\d+)\s+apostas\b", re.MULTILINE)


def sistemas_do_texto(texto: str | None) -> dict[str, tuple[str, int]]:
    """Mapa `código → (rótulo, nº de linhas)` lido do texto do robô.

    Só entra bilhete que tem AS DUAS coisas: o marcador `[Código: …]` e a linha
    `Tipo: SISTEMA …` no bloco dele. Bilhete de linha única não aparece no mapa —
    ausência aqui significa "não é sistema", e é o caso normal.
    """
    if not texto or "SISTEMA" not in texto:
        return {}
    mapa: dict[str, tuple[str, int]] = {}
    # Fatia por bilhete pelo MESMO marcador que o chunker usa para partir o texto
    # (`_ID_MARCADOR_RE` — o gabarito genérico, que já cobre qualquer casa).
    blocos = _ID_MARCADOR_RE.split(texto)
    # split com 1 grupo de captura → [antes, cod1, bloco1, cod2, bloco2, …]
    for i in range(1, len(blocos) - 1, 2):
        codigo = (blocos[i] or "").strip()
        m = _SISTEMA_TXT_RE.search(blocos[i + 1] or "")
        if not codigo or not m:
            continue
        rotulo = m.group(1).strip()
        # O robô escreve `?` quando a casa não nomeou o tipo — nº de linhas ainda vale.
        if rotulo in ("", "?"):
            rotulo = "Sistema"
        mapa[codigo] = (rotulo, int(m.group(2)))
    return mapa


def anexar_sistema_tsv(tsv: str, texto: str | None) -> tuple[str, dict]:
    """Anexa a 12ª coluna (estrutura do sistema) às linhas cujo código está no texto.

    Roda DEPOIS de toda a montagem do TSV (correção de código, inversão, cobertura,
    repesca), para que nenhuma linha nasça depois e fique sem a coluna. Linha sem
    código, ou com código que não é sistema, passa intacta — e o TSV que já vem sem a
    11ª coluna é preenchido com um campo vazio, senão a 12ª cairia na casa da 11ª.

    Retorna (tsv, {"sistemas": n}).
    """
    mapa = sistemas_do_texto(texto)
    if not mapa:
        return tsv, {"sistemas": 0}
    linhas = tsv.split("\n")
    n = 0
    for i, line in enumerate(linhas):
        parts = line.split("\t")
        if len(parts) < 10:
            continue                                  # nota/texto livre: passa intacto
        codigo = parts[10].strip() if len(parts) > 10 else ""
        if not codigo or codigo not in mapa:
            continue
        rotulo, qtd = mapa[codigo]
        while len(parts) < 11:
            parts.append("")
        parts = parts[:11] + [f"{qtd}x {rotulo}"]      # sobrescreve 12ª antiga, se houver
        linhas[i] = "\t".join(parts)
        n += 1
    return "\n".join(linhas), {"sistemas": n}


# ── Stake determinística: do texto-fonte para a coluna 8 ──────────────────────
# A stake NUNCA é calculada — ela é CÓPIA. O robô já a lê da API da casa e a imprime no
# bloco daquele código; pedir que a IA a transcreva é dar a um modelo uma tarefa em que
# ele não pode acrescentar nada e só pode errar. E erra: na s311 a Pinnacle 3113103675
# (LOUD v MIBR) foi gravada com `400,00`, a stake do bilhete `3114339695` **duas linhas
# acima no mesmo chunk** — o carryover que a s302 documentou na descrição, agora no
# financeiro. (O `CLAUDE.md` dizia que "o financeiro não viaja junto". Era observação
# medida, não garantia.)
#
# POR QUE ISSO PASSA POR TODOS OS GATES: a stake errada não deixa rastro. A descrição é
# a certa, então `checar_descricao` e `checar_fidelidade` passam; o código está lá, então
# a cobertura conta o bilhete; e a odd de W, derivada de `Retorno ÷ Stake`, é recalculada
# **sobre a stake errada** — `(400 + 330,48) ÷ 400 = 1,8262` — o que mantém o P/L EXATO.
# Sobra errado só o que ninguém confere: turnover, ROI e a assinatura de stake que o
# matcher de tipster usa (o bilhete perdeu o Zora porque 400 não é a stake dele).
#
# Medida da cirurgia, na sombra inteira (26/08–01/09, 5.128 blocos, 20 casas): a linha
# `Stake:` casa a regex ancorada em **100%** dos blocos, sempre com UM valor. E a
# divergência bloco × banco eram 3 linhas em 3.700 (0,08%) — as três, carryover de vizinho.
#
# Escopo: só o caminho de TEXTO (casas de API, onde o robô monta o bloco). Extração por
# print não tem `[Código: …]` com `Stake:` e passa intacta.
#
# s460 (contrato de liquidação, 8.1): a moeda DEPOIS do número (`Stake: 30,00 USDT`, o
# `_dinTV` da família MyStake/Jack/GoldenBet/LocasBet em conta fora do real) é aceita. A
# âncora de fim de linha a recusava, e o gate de stake, odd e resultado deixou de rodar
# nessa família inteira sem erro nenhum: a medição de agosto que o autorizou é anterior
# ao sufixo. Só sigla em maiúsculas (USD, USDT, EUR): texto livre depois do número segue
# recusado.
_STAKE_TXT_RE = re.compile(r"^[ \t]*Stake:[ \t]*R?\$?[ \t]*([\d.,]+)(?:[ \t]+[A-Z]{3,5})?[ \t]*\r?$",
                           re.MULTILINE)
# `Odd total:` (casas que dão a odd combinada) OU `Odd:` (bet365 e cia., seleção única).
# SEM âncora de fim de linha: a Betano imprime `Odd total: 2,596 (= Retorno ÷ Stake)`, e a
# âncora que existia aqui fazia a odd do bloco ser ignorada justamente nela.
_ODD_TOTAL_TXT_RE = re.compile(r"^[ \t]*Odd(?: total)?:[ \t]*([\d.,]+)", re.MULTILINE)
_PL_TXT_RE = re.compile(r"P/L\s*(-?[\d.,]+)")
# RETORNO REALIZADO — o valor que a casa pagou. É o que fecha o gate da odd e do resultado
# (s321): dele saem as cinco fórmulas do `calcular_pl` ao contrário. O lookbehind mantém
# `Retorno potencial:` de fora de propósito — potencial não é retorno, e confundir os dois
# liquidaria aposta VIVA pelo valor que ela ainda poderia pagar.
_RETORNO_TXT_RE = re.compile(r"(?<!potencial )\bretornos?\b[: ]*(?:R\$[ \t]*)?([\d][\d.,]*)",
                             re.IGNORECASE)
# O mesmo retorno numa LINHA PRÓPRIA (`Retorno: 183,30 USD`, `Retorno: R$ 145,00`), que é como
# 1xBet, Altenar, Novibet, Bolsa de Aposta e outras o imprimem (s409). Sem ela o gate nunca
# rodava nessas casas: medido em blocos ganhos de outubro, 0 de 40 na Megapari, 0 de 40 na
# BetMartini. Coluna ZERO de propósito, e só `Retorno:` com dois-pontos colados: `Retorno
# potencial:` (aposta aberta) não casa, e linha recuada é de perna, não do bilhete.
_RETORNO_LINHA_RE = re.compile(r"^Retorno:[ \t]*(?:R\$[ \t]*)?([\d][\d.,]*)", re.MULTILINE)
_STATUS_TXT_RE = re.compile(r"^[ \t]*Status:[ \t]*(.+)$", re.MULTILINE)
# Linha asiática PARTIDA (`3.0,3.5` · `2,5/3,0` · `4.0-4.5`) ou quarter (`+0.25`). É o
# ÚNICO lugar onde meia vitória/derrota existe: sem ela, retorno = stake/2 é cashout de
# metade, não HL. Ver `MASTER_RESULTADO §7`.
_LINHA_PARTIDA_RE = re.compile(
    r"\d+[.,]\d+[ \t]*[,/\-][ \t]*[-+]?\d+[.,]\d+|[-+]?\d+[.,](?:25|75)\b")


# `_num_bloco` MUDOU DE CASA na s386 e segue reexportado aqui (todo mundo que o usava
# continua chamando `repository._num_bloco`). Ele foi para o `app/tradutor.py` porque
# passou a ter um SEGUNDO chamador — a odd estrutural da múltipla, que precisa da MESMA
# régua de separador em `Decimal` — e o `tradutor` é o módulo sem dependência nenhuma dos
# dois. Duplicar a régua era o caminho que o `CLAUDE.md` proíbe: "reuse o `parseNum`, não
# escreva um segundo parser". A régua em si não mudou uma vírgula.


def _financeiro_do_texto(texto: str | None) -> dict[str, dict]:
    """Mapa `código → {stake, odd_total, pl, retorno, status}` lido do texto do robô.

    Só entra bilhete cujo bloco traz UM valor de `Stake:` — bloco com dois valores
    distintos é ambíguo e fica de fora (fail-closed: sem prova, não se corrige nada).
    `odd_total`/`pl`/`retorno` são opcionais e só existem nas casas que os imprimem.
    """
    if not texto or "Stake:" not in texto:
        return {}
    mapa: dict[str, dict] = {}
    # Mesmo marcador que o chunker usa para fatiar (`_ID_MARCADOR_RE`), então a fronteira
    # do bloco aqui é a mesma que a IA enxergou.
    blocos = _ID_MARCADOR_RE.split(texto)
    # split com 1 grupo de captura → [antes, cod1, bloco1, cod2, bloco2, …]
    for i in range(1, len(blocos) - 1, 2):
        codigo = (blocos[i] or "").strip()
        corpo = blocos[i + 1] or ""
        valores = _STAKE_TXT_RE.findall(corpo)
        if not codigo or len(set(valores)) != 1:
            continue
        if _num_or_none(valores[0]) is None:
            continue
        odd = _ODD_TOTAL_TXT_RE.search(corpo)
        pl = _PL_TXT_RE.search(corpo)
        # O `Status:` é a linha onde o retorno realizado viaja em quase todas as casas
        # ("Ganho → W (retorno R$ 195,53)", "Perdido → L · Retorno R$0,00", "win · retorno
        # 2520,13"). Guardamos o texto inteiro: o VALOR fecha o gate, e as palavras cobrem
        # os dois extremos que algumas casas escrevem sem número.
        status = _STATUS_TXT_RE.search(corpo)
        stt = status.group(1) if status else None
        ret = _RETORNO_TXT_RE.search(stt) if stt else None
        # O `Status:` manda quando traz o número; a linha própria é a segunda fonte.
        if ret is None:
            ret = _RETORNO_LINHA_RE.search(corpo)
        mapa[codigo] = {
            "stake": valores[0],
            "odd_total": odd.group(1) if odd else None,
            "pl": pl.group(1) if pl else None,
            "retorno": ret.group(1) if ret else None,
            "status": stt,
            # Num SISTEMA a odd da LINHA é a MÉDIA das apostas (`MASTER_RESULTADO §7.3`) e a
            # do bloco é a do cupom: são grandezas diferentes, e deixar a do bloco mandar no
            # veredito reescreveria a média correta. Só aqui o `odd_total` deixa de ser fonte.
            "sistema": bool(_SISTEMA_TXT_RE.search(corpo)),
        }
    return mapa


def _retorno_do_bloco(info: dict, stake: float) -> float | None:
    """Retorno REALIZADO que o bloco prova. None = não dá para provar → não se mexe em nada.

    Aposta em aberto sai daqui como None por desenho: `Retorno potencial:` já não casa a
    regex, e o texto "em aberto" barra o resto. Liquidar aposta viva pelo retorno potencial
    seria o pior estrago possível deste gate.
    """
    stt = (info.get("status") or "").lower()
    if not stt or "em aberto" in stt:
        return None
    valor = _num_bloco(info.get("retorno"))
    if valor is not None:
        return valor
    # Sem número explícito, só os dois extremos saem do rótulo sem ambiguidade.
    if "perdido" in stt or "perdeu" in stt or "lost" in stt:
        return 0.0
    if "devolvid" in stt or "void" in stt or "anulad" in stt:
        return stake
    return None


# ── A linha que a IA deixou ABERTA com o resultado declarado no bloco (8.2, s460) ─────────
# O formatador escreveu `Ganhou → W (retorno 39,00)`, o bloco prova o retorno, e a IA deixou
# a coluna do resultado vazia: a aposta ficava aberta, e o gate de odd/resultado não abria
# porque linha sem resultado não tem P/L para comparar. Agora o servidor grava, e só quando
# o DINHEIRO concorda com a declaração (W declarado e HW provado também vale: o `Ganho → W`
# da Bet365, s356).
#
# O que NÃO se decide aqui, por evidência (s460): o "a conferir". O plano pedia decidir pelo
# dinheiro quando o rótulo da casa é desconhecido. Medido: (1) o estoque de produção de
# "liquidada na casa, aberta no Sharpen" em 17/11 não tinha NENHUMA aposta presa por rótulo
# (as 9 vieram do câmbio e do cru marcado como processado); (2) nos blocos do harness, os
# "a conferir" são ambíguos de propósito: odd derivada impressa como se fosse da casa,
# `won` que paga menos que a stake, a palavra "cashout" dentro da EXPLICAÇÃO do formatador
# ("não fecha stake × odd: HW/HL, boost ou cashout"); (3) o CLAUDE.md: "inferir W/L de um
# rótulo que não se conhece é chute". Quando nenhuma fórmula fecha, "retorno − stake" pode
# nem ser o P/L (cashout parcial pago à parte).
_RESULTADO_SETA_RE = re.compile(r"→\s*(HW|HL|W|L|V)\b")


def _bloco_declarou(status: str | None, retorno: float | None) -> str:
    """O resultado que o FORMATADOR declarou, quando o bloco também prova o retorno. "" se o
    Status é "a conferir" (mesmo com seta dentro: a Cloudbet de apostas juntadas escreve os
    vereditos de cada uma na mensagem), se não há seta, ou se o retorno não é provado."""
    stt = status or ""
    if retorno is None or "a conferir" in stt.lower():
        return ""
    m = _RESULTADO_SETA_RE.search(stt)
    return m.group(1) if m else ""


def _odd_da_stake(info: dict, resultado: str, stake: float) -> str | None:
    """Odd que a stake correta produz em W. None = não há como provar, não mexe.

    Em W a odd é `Retorno ÷ Stake` e o Retorno sai do P/L (`CASA_PINNACLE §11`) — então
    ela muda junto com a stake e deixá-la para trás seria pior que o erro original: a
    linha ficaria com o P/L errado, que é justamente o que hoje continua certo. Em L/V a
    odd não depende da stake, e sem `P/L` no bloco não há de onde derivar: nos dois casos
    devolve None.

    Quando o `Odd total:` do bloco bate com a conta (±0,005), devolve o texto do bloco —
    preserva a precisão original em vez de imprimir um float (`MASTER_OUTPUT`: odd sem
    limite de casas decimais).
    """
    if (resultado or "").strip().upper() != "W" or not stake:
        return None
    pl = _num_or_none(info.get("pl"))
    if pl is None:
        return None
    calculada = (stake + pl) / stake
    exibida = info.get("odd_total")
    if exibida is not None:
        n = _num_or_none(exibida)
        if n is not None and abs(n - calculada) <= 0.005:
            return exibida
    return f"{calculada:.6f}".rstrip("0").rstrip(".").replace(".", ",")


def _veredito_do_retorno(stake: float, odd: float, retorno: float, descricao: str,
                         odd_bloco: str | None,
                         odd_bloco_manda: bool = True) -> tuple[str, str | None]:
    """(resultado, odd nova ou None) que o RETORNO do bloco determina. Determinístico.

    São as cinco fórmulas de `calcular_pl` lidas ao contrário — dado o retorno, qual código
    o produz. A ordem importa:

        retorno == 0                         → L
        retorno == stake                     → V     (void/cashout = stake)
        retorno == stake × odd               → W
        retorno == (stake/2) × odd + stake/2 → HW
        retorno == stake/2                   → HL    (só com linha asiática partida)
        nenhuma delas                        → cashout: W, odd = retorno ÷ stake

    V antes de W porque cashout igual à stake é V pelo MASTER, ainda que `stake × 1,00`
    também dê o mesmo número. W antes de HW porque as duas fórmulas coincidem em odd 1,00.
    HL por último e só com linha partida: sem ela, metade da stake de volta é cashout.

    ⚠️ O TEXTO DO STATUS NÃO SERVE DE FONTE PARA O RESULTADO, só o número. `_resultadoB3`
    (`extensor/content.js`) escreve `Ganho → W` para QUALQUER retorno maior que a stake —
    meia vitória inclusive. Um gate que lesse o rótulo reescreveria como W os 14 bilhetes
    HW que estão certos (medido na s321).

    ⚠️ **A ODD DO BLOCO É TESTADA PRIMEIRO, e é isso que fecha a meia vitória** (s356). A
    odd da IA não é fonte: é transcrição, e numa meia vitória rotulada `Ganho → W` a IA
    fecha a conta aplicando a regra de cashout (`odd = retorno ÷ stake`, `MASTER_RESULTADO
    §5.6`). O resultado é internamente consistente — `retorno == stake × odd` bate exato —
    e por isso o gate confirmava `W` e nunca chegava a testar `HW`. Medido: 39 bilhetes,
    todos em linha asiática partida, com a odd gravada em `1,475…` onde a casa mandou
    `1,95`. O P/L não muda (é o mesmo retorno); erram a odd, o rótulo e toda estatística
    que derive deles. → [o caso](docs/CASOS.md#a-meia-vitória-que-a-odd-adulterada-escondia--s356)

    `odd_bloco_manda=False` onde a odd do bloco **não** descreve a linha: hoje só o SISTEMA,
    cuja odd é a MÉDIA das apostas (`MASTER_RESULTADO §7.3`) enquanto o bloco imprime a do
    cupom. Ali a do bloco volta a valer só como grafia, no ramo de cashout.
    """
    # R$ 0,10 ou 0,5%, o que for maior. Absoluta sozinha reprova odd de muitas casas
    # decimais (a exibida vem arredondada, o retorno não); relativa sozinha é frouxa
    # demais em valor baixo.
    # s460 (contrato de liquidação, 8.1): o piso de 0,10 é da escala do REAL. Em moeda de
    # valor alto (Shuffle em BTC: stake 0,00123) ele é 80 vezes a stake, e TODO retorno
    # "batia" com a stake: W virava V. O piso passa a ser no máximo 1% da stake, o que não
    # muda nada a partir de 10 unidades de stake (medido em 17/11: nenhuma aposta da base
    # tem stake abaixo de 0,32, então nada gravado muda de veredito).
    piso = min(0.10, stake * 0.01) if stake > 0 else 0.10

    def bate(a: float, b: float) -> bool:
        return abs(a - b) <= max(piso, abs(b) * 0.005)

    def _codigo_para(o: float) -> str | None:
        """Qual código o retorno produz COM ESTA ODD. None = nenhuma fórmula fecha."""
        if retorno == 0:
            return "L"
        if bate(retorno, stake):
            return "V"
        if o > 0 and bate(retorno, stake * o):
            return "W"
        if o > 0 and bate(retorno, (stake / 2) * o + stake / 2):
            return "HW"
        if bate(retorno, stake / 2) and _LINHA_PARTIDA_RE.search(descricao or ""):
            return "HL"
        return None

    # 1) A odd que a CASA imprimiu, quando ela descreve esta linha. Fonte determinística
    #    manda sobre transcrição — o mesmo princípio do `corrigir_stake_tsv`.
    n_bloco = _num_bloco(odd_bloco) if (odd_bloco and odd_bloco_manda) else None
    if n_bloco is not None and n_bloco > 0:
        veredito = _codigo_para(n_bloco)
        if veredito is not None:
            # Só devolve odd nova quando ela de fato difere da gravada: trocar `1,95` por
            # `1,950` seria ruído de estilo, que o congelamento do UPSERT existe para barrar.
            muda = odd is None or odd <= 0 or abs(n_bloco - odd) > 0.005
            # A folga de 0,005 é sobre a ODD, e a stake a multiplica: `3,9672` contra `3,97`
            # passava como grafia e custava R$ 0,11 numa stake de 40 (DEX, s409 — a IA sem
            # pensamento multiplicou as pernas de uma múltipla GANHA). Dentro da folga, quem
            # desempata é o RETORNO: a odd da casa entra quando ELA fecha o retorno no
            # centavo e a da linha não. Não é "a casa sempre manda": onde a casa arredonda a
            # odd na tela, é a da linha que fecha e fica; onde nenhuma fecha, nada prova nada.
            if not muda and veredito in ("W", "HW"):
                def _fecha(o: float) -> bool:
                    paga = stake * o if veredito == "W" else (stake / 2) * o + stake / 2
                    return abs(paga - retorno) <= 0.005 + 1e-9
                muda = _fecha(n_bloco) and not _fecha(odd)
            return veredito, (odd_bloco if muda else None)

    # 2) A odd da linha (a que a IA escreveu), como sempre foi.
    veredito = _codigo_para(odd)
    if veredito is not None:
        return veredito, None
    # Nada bateu: ou houve cashout, ou a IA errou a odd. Nos dois casos a odd que vale é a
    # que o dinheiro provou (`MASTER_RESULTADO §5.6` e §7.1: em W, odd = Retorno ÷ Stake).
    calculada = retorno / stake
    # Quando o bloco IMPRIME a odd e ela bate com a conta, vale o texto do bloco — mesma
    # preferência do `_odd_da_stake`. Preserva a precisão original da casa em vez de gravar
    # a dízima do retorno arredondado ao centavo: no caso que abriu a s321 é `1,975`, não
    # `1,9750505051`.
    if odd_bloco:
        n = _num_bloco(odd_bloco)
        if n is not None and abs(n - calculada) <= 0.005:
            return "W", odd_bloco
    return "W", f"{calculada:.10f}".rstrip("0").rstrip(".").replace(".", ",")


def corrigir_stake_tsv(tsv: str, texto: str | None) -> tuple[str, dict]:
    """Sobrescreve a coluna 8 (Stake) com o valor do bloco daquele código.

    Irmão do `anexar_sistema_tsv`: determinístico, casado pelo código, sem IA no caminho.
    Roda DEPOIS da cobertura e da fidelidade — linha nascida numa repescagem também
    precisa passar por aqui. Linha sem código, ou código ausente do texto, passa intacta.

    Retorna (tsv, {"stakes": n, "exemplos": [...]}) — (código, o que a IA escreveu, o que
    o bloco diz). Vai para o log em WARNING e viaja no `done` do stream: correção
    silenciosa conserta o número e não ensina nada a quem opera. O rail ainda NÃO mostra
    esses exemplos (mudança de UI passa pelo `/nova-ui`); o campo existe para quando isso
    for feito.
    """
    mapa = _financeiro_do_texto(texto)
    vazio = {"stakes": 0, "exemplos": [], "financeiro": 0, "exemplos_fin": []}
    if not mapa:
        return tsv, vazio
    linhas = tsv.split("\n")
    n, exemplos = 0, []
    n_fin, exemplos_fin = 0, []
    for i, line in enumerate(linhas):
        parts = line.split("\t")
        if len(parts) < 10:
            continue                                  # nota/texto livre: passa intacto
        codigo = parts[10].strip() if len(parts) > 10 else ""
        info = mapa.get(codigo)
        if not codigo or not info:
            continue
        # O conferidor não corrige valor em linha DESALINHADA (s417, parecer 020): a coluna 8
        # dela não é a stake, e foi assim que a odd 4,761 virou 25,00.
        # Stake, odd e resultado fora do tipo são o trabalho dele; o que trava é o sinal de
        # COLUNA trocada (Aposta, Descrição, Data ou Código no lugar errado).
        if deslocada(parts) or {"aposta", "descrição", "data", "código"} & set(
                conferir_linha(parts, exige_odd=False)):
            continue
        mexeu = False
        stake_bloco, stake_ia = info["stake"], parts[7].strip()
        n_bloco, n_ia = _num_or_none(stake_bloco), _num_or_none(stake_ia)
        if n_bloco is not None and (n_ia is None or abs(n_bloco - n_ia) > 0.005):
            parts[7] = stake_bloco
            odd_nova = _odd_da_stake(info, parts[9].strip(), n_bloco)
            if odd_nova:
                parts[8] = odd_nova
            mexeu = True
            n += 1
            if len(exemplos) < 5:
                exemplos.append({"codigo": codigo, "ia": stake_ia, "bloco": stake_bloco})

        # ── ODD e RESULTADO contra o retorno do bloco (s321) ──────────────────────────
        # Roda SEMPRE que o bloco prova o retorno, e não só quando a stake diverge. Era
        # esse o buraco: até aqui a odd só era reconferida como efeito colateral da
        # correção de stake (`_odd_da_stake`, dentro do `if` acima), então stake certa +
        # odd errada passava reto. Foi assim que `Under 4.0 Gols [Loiske v TP-T]` foi
        # gravado com odd 195,53 — o RETORNO, que o bloco imprime na linha do Status — e
        # virou um P/L de +R$ 19.258,47 onde o real era +R$ 96,53. O `resultado` nunca
        # teve conferência nenhuma; ganha uma agora, pela mesma prova.
        stake_final = _num_or_none(parts[7].strip())
        retorno = _retorno_do_bloco(info, stake_final) if stake_final else None
        if stake_final and stake_final > 0 and retorno is not None:
            res_ia, odd_ia = parts[9].strip().upper(), _num_or_none(parts[8].strip())
            res_novo, odd_nova = _veredito_do_retorno(
                stake_final, odd_ia or 0.0, retorno, parts[6], info.get("odd_total"),
                odd_bloco_manda=not info.get("sistema"))
            # Escreve por DINHEIRO ou por PROCEDÊNCIA, e a segunda porta nasceu da s356.
            #
            # Dinheiro: onde o retorno é exatamente stake/2 o rótulo lê como HL ou como
            # cashout de metade — ambíguo — mas o P/L é idêntico nos dois; trocar ali seria
            # ruído por ruído. Mesmo motivo pelo qual o UPSERT congela a extração por IA.
            #
            # Procedência: `W @ retorno÷stake` e `HW @ odd da casa` pagam EXATAMENTE o mesmo,
            # então a porta do dinheiro nunca abre — e era por ela que as 39 meias vitórias
            # passavam. Aqui a ambiguidade tem juiz: uma das odds foi impressa pela casa e a
            # outra a IA derivou. Exige as DUAS coisas (rótulo muda E odd muda) para não
            # reabrir o caso do HL, onde o rótulo é o mesmo e não há fonte que desempate.
            #
            # Linha ABERTA (8.2, s460): sem resultado não há P/L para comparar, e a porta acima
            # nunca abria. Ela se fecha aqui só quando o FORMATADOR declarou o resultado e o
            # dinheiro concorda com ele: ver `_bloco_declarou`.
            declarado = "" if res_ia else _bloco_declarou(info.get("status"), retorno)
            if declarado and (res_novo == declarado or (declarado, res_novo) == ("W", "HW")):
                odd_fim = odd_nova or parts[8].strip()
                n_fim = _num_or_none(odd_fim)
                pl_fim = calcular_pl(parts[7], odd_fim, res_novo) if n_fim else None
                # Toda decisão aqui fecha o DINHEIRO no centavo: P/L = retorno − stake.
                if n_fim and n_fim > 0 and pl_fim is not None and \
                        abs(pl_fim - (retorno - stake_final)) < 0.01:
                    if len(exemplos_fin) < 5:
                        exemplos_fin.append({"codigo": codigo, "res_ia": "",
                                             "res_bloco": res_novo, "odd_ia": parts[8].strip(),
                                             "odd_bloco": odd_fim,
                                             "retorno": info.get("retorno"),
                                             "motivo": "aberta com o resultado declarado no bloco"})
                    parts[9] = res_novo
                    parts[8] = odd_fim
                    mexeu = True
                    n_fin += 1
            pl_ia = calcular_pl(parts[7], parts[8], res_ia)
            pl_novo = calcular_pl(parts[7], odd_nova or parts[8], res_novo)
            n_nova = _num_or_none(odd_nova) if odd_nova else None
            restaura = (res_novo != res_ia and n_nova is not None
                        and abs(n_nova - (odd_ia or 0.0)) > 0.005)
            if pl_ia is not None and pl_novo is not None and (
                    abs(pl_novo - pl_ia) >= 0.01 or restaura):
                if len(exemplos_fin) < 5:
                    exemplos_fin.append({"codigo": codigo, "res_ia": res_ia,
                                         "res_bloco": res_novo, "odd_ia": parts[8].strip(),
                                         "odd_bloco": odd_nova or parts[8].strip(),
                                         "retorno": info.get("retorno")})
                parts[9] = res_novo
                if odd_nova:
                    parts[8] = odd_nova
                mexeu = True
                n_fin += 1

        if mexeu:
            linhas[i] = "\t".join(parts)
    return "\n".join(linhas), {"stakes": n, "exemplos": exemplos,
                               "financeiro": n_fin, "exemplos_fin": exemplos_fin}


# ── Data da múltipla que perdeu antes da última perna (s405, `MASTER_OUTPUT §4.0.1`) ──
# A regra geral data a múltipla pela perna mais recente, e a casa liquida assim que a
# primeira perna perde: o bilhete nascia RESOLVIDO NO FUTURO, saía do MTD e só aparecia na
# sidebar ("MÊS" = mês inteiro). Medido em 10/10/2026: 291 bilhetes, 56 resolvíveis pelo
# que o bloco já traz (BACKLOG 1.17).
#
# Só o que a casa PUBLICA decide: a perna marcada perdida e o `Início:` dela. Os rótulos
# são os que a extensão escreve: `[perdeu]` (Altenar, Kambi/Entain, Betfast/MyStake),
# `[lost]` (BetBy), `[LOST]` (KTO) e `[perna perdida]` (DEX/Shuffle). Rótulo que não está
# aqui não move data nenhuma: chutar a semântica de um código de casa é estimativa.
# `[meia derrota]` fica de fora de propósito, porque meia derrota não encerra a múltipla.
# A Novibet escreve `[Lost]` e passa no mesmo padrão, mas não move nada: a perna dela não
# traz `Início:` (medido em 11/10/2026 na sombra: 0 de 2.914 pernas).
_PERNA_PERDIDA_RE = re.compile(r"\[(?:perdeu|lost|perna perdida)(?:\]| ·)", re.I)
# `sel_status=N` é o número CRU da API, e o mesmo número muda de sentido por casa: na
# Pitaco 4 é perdeu (`CASA_PITACO`); na Stake 3 é perdida e 4 é anulada (`CASA_STAKE`).
# A casa é reconhecida pelo `Status (API):` do cabeçalho, que cada formatador escreve do
# seu jeito (Pitaco `status=4`; Stake `bet_status=3 · ticket_status=…`; a Shuffle escreve
# `status=LOST · …`, que não casa). Casa nova com `sel_status=` fora daqui não move data.
_SEL_PERDIDA_POR_CASA = (
    (re.compile(r"^Status \(API\): status=\d+\r?$", re.M), "4"),                  # Pitaco
    (re.compile(r"^Status \(API\): bet_status=\d+ · ticket_status=", re.M), "3"),   # Stake
)
# Aposta de SISTEMA não acaba quando uma perna perde: as outras combinações seguem vivas
# (Duel 378272, sistema 2/3, ficou aberto até a última perna). Cada formatador marca o
# sistema no cabeçalho: `Tipo: Sistema…`/`Tipo: SISTEMA…` (Betfast, BetBy, KTO, Shuffle,
# Bet365, Novibet, R7), `type=SYSTEM_BET` (Shuffle), `BetTypeName=Sistema` (1xBet e cia.).
_SISTEMA_RE = re.compile(r"^Tipo:\s*sistema\b|type=SYSTEM_BET|BetTypeName=(?:Sistema|System)\b",
                         re.M | re.I)
_INICIO_PERNA_RE = re.compile(r"Início:\s*(\d{2})/(\d{2})/(\d{4})")
# A perna começa numa linha "- " no nível de cima; `Jogo:`/`Início:` vêm indentados abaixo.
_PERNA_SPLIT_RE = re.compile(r"\n(?=- )")


def data_da_perna_perdida(bloco: str | None) -> str | None:
    """ISO (`YYYY-MM-DD`) do início da perna perdida mais cedo, ou None. Função PURA.

    None quando nenhuma perna traz os dois sinais juntos (rótulo de perdida E `Início:`
    próprio), e sempre em aposta de sistema. O cabeçalho (antes da 1ª perna) nunca conta
    como perna: o `Status (API): lost` dele descreve o bilhete, não uma perna.
    """
    if not bloco:
        return None
    cabecalho, *pernas = _PERNA_SPLIT_RE.split(bloco)
    if _SISTEMA_RE.search(cabecalho):
        return None
    sel = next((n for casa, n in _SEL_PERDIDA_POR_CASA if casa.search(cabecalho)), None)
    sel_re = re.compile(rf"\[sel_status={sel}(?:\]| ·)") if sel else None
    datas = []
    for perna in pernas:
        if not (_PERNA_PERDIDA_RE.search(perna) or (sel_re and sel_re.search(perna))):
            continue
        m = _INICIO_PERNA_RE.search(perna)
        if m:
            datas.append(f"{m.group(3)}-{m.group(2)}-{m.group(1)}")
    return min(datas) if datas else None


def corrigir_data_tsv(tsv: str, texto: str | None) -> tuple[str, dict]:
    """Reescreve a coluna 1 (Data) da múltipla PERDIDA com o início da perna perdida.

    Irmão do `corrigir_stake_tsv`: determinístico, casado pelo código, sem IA no caminho.
    Roda depois dele, porque o `resultado` final (coluna 10) pode ter sido corrigido lá.

    Só move a data PARA TRÁS. Data que já é igual ou anterior à da perna perdida fica: a
    regra existe para tirar o bilhete do futuro, não para reescrever datas que a IA acertou.
    Linha sem código, código ausente do texto, resultado ≠ L ou data ilegível passam intactos.
    """
    blocos = blocos_por_codigo(texto)
    vazio = {"datas": 0, "exemplos": []}
    if not blocos:
        return tsv, vazio
    linhas = tsv.split("\n")
    n, exemplos = 0, []
    for i, line in enumerate(linhas):
        parts = line.split("\t")
        if len(parts) < 11:
            continue
        codigo = parts[10].strip()
        if not codigo or parts[9].strip().upper() != "L":
            continue
        red = data_da_perna_perdida(blocos.get(codigo))
        atual = _data_iso(parts[0].strip())
        if not red or not atual or red >= atual:
            continue
        nova = f"{red[8:10]}/{red[5:7]}/{red[0:4]}"
        if len(exemplos) < 5:
            exemplos.append({"codigo": codigo, "ia": parts[0].strip(), "perna_perdida": nova})
        parts[0] = nova
        linhas[i] = "\t".join(parts)
        n += 1
    return "\n".join(linhas), {"datas": n, "exemplos": exemplos}


# ── Correção determinística do ID contra o texto-fonte ────────────────────────
# O ID do bilhete é a IDENTIDADE (dedup por ID; regra do CLAUDE.md). Porém a IA
# NÃO reproduz um número de 18–19 dígitos com fidelidade: transpõe/inventa dígitos
# ao escrever a resposta, DIFERENTE a cada extração — mesmo lendo do texto colado.
# Resultado: o mesmo bilhete re-extraído recebe IDs diferentes → a dedup por ID acha
# que é novo → duplicata (ver STATUS sessão 100, conta KingPanda·Ellen 178→83).
#
# Fix (respeita "o ID é rei"): quando há TEXTO colado, os IDs verdadeiros estão nele
# literalmente. Esta função NÃO deduplica por conteúdo — só garante que o ID gravado
# é um ID que EXISTE no texto-fonte. Nunca inventa: se não dá para recuperar com
# segurança, deixa o ID como veio e conta como "incerto".
_ID_TEXTO_RE = re.compile(r"ID:\s*(\d{12,25})")
# Superbet: o código vem exato do DOM no marcador [Código: XXXX-XXXXXX] (alfanumérico,
# ~11 chars). Só entra no conjunto de IDs reais para VALIDAR (claim exato); o gate
# _ID_MINLEN=16 abaixo bloqueia naturalmente o snap por edit-distance nesses códigos
# curtos — logo, código Superbet errado vira "incerto", nunca é corrompido por snap.
_ID_SUPERBET_RE = re.compile(r"\[Código:\s*([0-9A-Za-z]{3,6}-[0-9A-Za-z]{4,8})\]")
# BETesporte: mesmo marcador [Código: ...], mas o id vem da API como número puro
# (ex.: 189070937). Também só valida por claim exato (o gate _ID_MINLEN=16 barra o snap
# por edit-distance nesses ~9 dígitos → código errado vira "incerto", nunca é corrompido).
_ID_BETESPORTE_RE = re.compile(r"\[Código:\s*(\d{6,12})\]")
# (Havia aqui um `_ID_BETFAIR_RE` para o formato `O/conta/seq`. Ele existia SÓ como gabarito
# de cobertura e foi absorvido pela regex genérica abaixo — que cobre Betfair, bet365 e
# qualquer casa futura. As duas regexes acima seguem vivas porque alimentam o
# `corrigir_codigos_tsv`, que é outro mecanismo.)
# GABARITO GENÉRICO (só para `codigos_do_texto`): qualquer conteúdo no marcador `[Código: …]`
# em INÍCIO DE LINHA. É o espelho exato do `_SUPERBET_ID_RE`/`_SUPERBET_SPLIT_RE` do main.py —
# de propósito: a fronteira que o chunker usa para FATIAR passa a ser a mesma que a conferência
# usa para COBRAR. Se o chunker considera um bilhete, a cobertura o exige de volta.
#
# Por que genérico e não mais uma regex por casa: as quatro regexes acima cobrem formato a
# formato, e a bet365 (`JR8714690761I`) simplesmente nunca foi adicionada — resultado: a
# conferência de cobertura (o guarda contra chunk que some sem erro, s179) ficou DESLIGADA
# justamente na casa de maior lote, e ninguém tinha como perceber. Casa nova agora entra de
# graça, sem regex nova (era o achado #5 da auditoria do SharpenUp).
#
# Seguro porque aqui o código só é usado em comparação EXATA (gabarito). Ele NÃO entra no
# `corrigir_codigos_tsv`, que faz snap por edit-distance: o código da bet365 é SEQUENCIAL
# (`QR1560103381I` / `…382I` / `…383I` — 130 pares a ≤2 chars no banco), então um snap por
# semelhança trocaria um código VÁLIDO pelo do bilhete vizinho. O gate `_ID_MINLEN=16` já barra
# esses 13 chars de qualquer forma; este comentário existe para ninguém "melhorar" isso depois.
#
# `[Código: ]` VAZIO (bet365 cujo detalhe não chegou) não vira gabarito — o `.strip()` esvazia
# e o filtro descarta. Sem isso, todo bilhete sem detalhe viraria "faltante" falso → repescagem
# à toa e linha duplicada no TSV.
_ID_MARCADOR_RE = re.compile(r"^\[Código:\s*([^\]\r\n]+?)\s*\]", re.MULTILINE)
_ID_MINLEN = 16    # ID muito curto = a IA truncou demais → irrecuperável, não arrisca
_ID_MARGIN = 3     # o ID real mais próximo tem de ganhar do 2º por ≥3 (senão ambíguo)
_ID_MAXDIST = 8    # acima disso a leitura destruiu o número → não confia no snap
# Gates calibrados nas 108 cópias garbled reais da conta KingPanda·Ellen:
# corrigem 81, ZERO corrupção, 27 ficam "incerto" (IDs truncados p/ 12–15 dígitos).


def _edit_distance(a: str, b: str) -> int:
    """Distância de Levenshtein (sem libs). Números curtos → barato."""
    if a == b:
        return 0
    n = len(b)
    dp = list(range(n + 1))
    for i, ca in enumerate(a, 1):
        prev, dp[0] = dp[0], i
        for j, cb in enumerate(b, 1):
            prev, dp[j] = dp[j], min(dp[j] + 1, dp[j - 1] + 1, prev + (ca != cb))
    return dp[n]


def codigos_do_texto(texto: str | None) -> list[str]:
    """Códigos de bilhete presentes no texto-fonte, na ORDEM em que aparecem, sem repetir.

    É a lista determinística do que a extração TEM de devolver: cada `[Código: …]` /
    `ID: …` é uma fronteira de bilhete injetada pelo robô a partir do DOM/API — não é
    leitura de IA. Serve de gabarito para `conferir_cobertura`.

    O marcador é lido pela regex GENÉRICA (`_ID_MARCADOR_RE`), a mesma fronteira do
    chunker — toda casa de robô entra sem regex própria. Casa sem marcador (prints,
    legado colado à mão) devolve lista vazia → quem chama trata como "não dá para
    conferir" e segue o comportamento antigo.
    """
    if not texto:
        return []
    achados: list[tuple[int, str]] = []
    # `_ID_MARCADOR_RE` entra AQUI e não no `corrigir_codigos_tsv`: aqui o código só é
    # lido como gabarito (comparação exata); lá ele viraria alvo de snap por
    # edit-distance, que é outro comportamento (e perigoso em código sequencial —
    # ver a nota na definição da regex).
    for rx in (_ID_TEXTO_RE, _ID_MARCADOR_RE):
        achados.extend((m.start(), m.group(1).strip()) for m in rx.finditer(texto))
    achados.sort(key=lambda p: p[0])
    vistos: set[str] = set()
    ordem: list[str] = []
    for _, cod in achados:
        if cod and cod not in vistos:
            vistos.add(cod)
            ordem.append(cod)
    return ordem


# Carimbo de colocação que o robô imprime no bloco (hoje só a bet365). Rótulo lido de
# forma TOLERANTE (`Carimbo` + qualquer coisa + `:`) de propósito: o texto do rótulo é
# prosa dirigida à IA e vai mudar; o que não muda é o nome do campo e os 14 dígitos.
_CARIMBO_RE = re.compile(r"^Carimbo\b[^:\r\n]*:\s*(\d{14})\s*$", re.MULTILINE)


def carimbos_do_texto(texto: str | None) -> dict[str, str]:
    """`{código do bilhete: carimbo de colocação}` lido do TEXTO CRU do robô.

    NASCEU DE: a bet365 não dá identidade estável. O `ID` do summary é da VISÃO (24h no
    namespace `D1`, 48h e Intervalo de Datas no `D0`) e muda de novo quando o bilhete
    resolve, então uma aposta que está no banco como ABERTA não tem endereço para ser
    reencontrada depois. O `TP` (carimbo de colocação) é o mesmo nas duas visões — 6 de 6
    pares conferidos pelo código de comprovante — e é ele que permite achar a aposta na
    LISTA de resolvidas, sem abrir o detalhe de ninguém.

    POR QUE NÃO PASSA PELO TSV, nem pela IA: este é um campo de IDENTIDADE, e a última
    coluna de identidade que a IA transcreve (o código) erra 0,21% em lote de texto —
    `_corrigir_codigos_fantasma` existe por causa disso. Aqui o dado está no texto que o
    robô escreveu; lê-se de lá, pelo mesmo caminho determinístico do `codigos_do_texto` e
    do `Stake:` do `corrigir_stake_tsv`. A IA nunca chega a ter oportunidade de errar.

    O pareamento é POSICIONAL dentro do bloco: cada `[Código: …]` abre um bilhete e o
    carimbo vale até o próximo marcador. Bloco sem carimbo (print, casa sem marcador,
    extensão velha) simplesmente não entra no mapa — ausência viaja como ausência.
    """
    if not texto:
        return {}
    marcas = sorted(
        [(m.start(), m.group(1).strip()) for rx in (_ID_TEXTO_RE, _ID_MARCADOR_RE)
         for m in rx.finditer(texto)],
        key=lambda p: p[0],
    )
    if not marcas:
        return {}
    out: dict[str, str] = {}
    for i, (pos, cod) in enumerate(marcas):
        if not cod or cod in out:
            continue
        fim = marcas[i + 1][0] if i + 1 < len(marcas) else len(texto)
        achado = _CARIMBO_RE.search(texto, pos, fim)
        if achado:
            out[cod] = achado.group(1)
    return out


# Freebet com VALOR: Superbet, Betfair e BetConstruct (Tivo/Betfast/Faz1bet/MyStake).
_FREEBET_VALOR_RE = re.compile(r"^Freebet inclu[íi]do:\s*(?:R\$\s*)?([\d.,]+)", re.MULTILINE)
# Freebet SEM valor, mas que diz que o stake inteiro não saiu do saldo: SportingBet/Betboo.
_FREEBET_INTEIRA_RE = re.compile(
    r"^Marca[çc][ãa]o da casa: aposta gr[áa]tis \(freebet\) .{0,3}o stake n[ãa]o saiu do saldo",
    re.MULTILINE)
_STAKE_BLOCO_RE = re.compile(r"^Stake:\s*(?:R\$\s*)?([\d.,]+)", re.MULTILINE)


def freebets_do_texto(texto: str | None) -> dict[str, str]:
    """`{código do bilhete: valor da freebet}` lido do TEXTO CRU do robô (s392).

    `MASTER_RESULTADO §5.8` (decisão do Feca, 03/10/2026): freebet é dinheiro da casa, e o
    P/L de uma aposta com freebet é `retorno − (stake − freebet)`. O TSV não tem coluna para
    isso (`MASTER_OUTPUT §2`, 10 colunas imutáveis) e a IA nunca desconta nada do stake: o
    valor vem daqui, pelo mesmo caminho determinístico do `carimbos_do_texto`, e vira a
    coluna `stake_freebet`.

    Dois rótulos são lidos:
      • `Freebet incluído: X` — o valor está escrito (freebet parcial ou inteira);
      • `Marcação da casa: aposta grátis (freebet) — o stake não saiu do saldo` — sem valor,
        mas a própria frase diz que é o stake INTEIRO, então o valor é o `Stake:` do bloco.

    NÃO lidos, de propósito (BACKLOG): a Betbra (`aposta grátis (freebet)` sem a frase do
    saldo) e as casas BetBy (`Freebet: sim (conferir …)`). Nenhum dos dois diz QUANTO do
    stake foi freebet, e deduzir "inteira" seria chute com cara de dado.

    Bloco com dois valores de freebet diferentes, ou freebet maior que o stake do bloco, é
    ambíguo e fica fora do mapa — ausência viaja como ausência, e o bilhete conta como
    aposta normal (o comportamento de antes da regra).
    """
    if not texto:
        return {}
    marcas = sorted(
        [(m.start(), m.group(1).strip()) for rx in (_ID_TEXTO_RE, _ID_MARCADOR_RE)
         for m in rx.finditer(texto)],
        key=lambda p: p[0],
    )
    out: dict[str, str] = {}
    for i, (pos, cod) in enumerate(marcas):
        if not cod or cod in out:
            continue
        fim = marcas[i + 1][0] if i + 1 < len(marcas) else len(texto)
        bloco = texto[pos:fim]
        stakes = {_num_or_none(s) for s in _STAKE_BLOCO_RE.findall(bloco)}
        stake = next(iter(stakes)) if len(stakes) == 1 else None
        valores = {v.rstrip(".,") for v in _FREEBET_VALOR_RE.findall(bloco)}
        if len(valores) > 1:
            continue                                   # ambíguo: não escreve nada
        if valores:
            valor = valores.pop()
        elif _FREEBET_INTEIRA_RE.search(bloco) and stake:
            valor = _STAKE_BLOCO_RE.search(bloco).group(1).rstrip(".,")
        else:
            continue
        n = _num_or_none(valor)
        if n is None or n <= 0 or (stake is not None and n > stake + 0.005):
            continue
        out[cod] = valor
    return out


# ── "Resolver apostas abertas" (bet365) — o casamento ─────────────────────────
# Desenho em `docs/PLANO_RESOLVER_ABERTAS.md`. Aqui mora a única parte que decide
# escrita, e ela é PURA de propósito: recebe as duas listas e devolve o que casou, o que
# ficou ambíguo e o que sobrou. Sem banco, sem rede, sem IA — assim o gate exercita a
# regra, e não um dublê dela.
#
# ⚠️ **Casamento errado não perde bilhete: CORROMPE.** Escreve o resultado de uma aposta em
# outra, e o P/L fecha certo nas DUAS pontas porque os dois valores existem. É a mesma
# família da descrição e da stake que vieram do vizinho. Daí a trava ser par ÚNICO NOS DOIS
# SENTIDOS: a chave tem de casar UMA aberta com UM bilhete da lista da casa. Chave que
# serve a dois não decide nada.

def _chave_carimbo(carimbo, stake, odd) -> str | None:
    """`carimbo|stake|odd` normalizados, ou None quando falta peça.

    A odd passa pelo `_norm_odd`, a mesma régua da `chave_orfa`: em string crua `14` não é
    `14,00` e o casamento falha em silêncio. A stake vira 2 casas porque é dinheiro — a
    casa imprime `180.00` e o banco pode ter `180`.
    """
    c = str(carimbo or "").strip()
    if not re.fullmatch(r"\d{14}", c):
        return None
    s = _num_or_none(stake)
    o = _norm_odd(odd) if odd not in (None, "") else ""
    if s is None or s <= 0 or not o:
        return None
    return f"{c}|{s:.2f}|{o}"


def casar_abertas_por_carimbo(abertas: list[dict], encontrados: list[dict]) -> dict:
    """Casa apostas ABERTAS no banco com o que a lista da casa devolveu.

    `abertas`: dicts com `id`, `aposta_em`, `stake`, `odd` (o que o banco tem).
    `encontrados`: dicts com `carimbo`, `stake`, `odd` e o que mais a casa mandar.

    Devolve `{"pares": [(aberta, encontrado)], "ambiguos": [...], "sem_chave": [...],
    "sem_par": [...]}`. Nada aqui escreve: quem decide gravar é o chamador, e só depois de
    passar pelas travas do §7 do plano.
    """
    def indexar(itens, campo_carimbo):
        por_chave: dict[str, list] = {}
        sem_chave = []
        for it in itens:
            k = _chave_carimbo(it.get(campo_carimbo), it.get("stake"), it.get("odd"))
            if k is None:
                sem_chave.append(it)
            else:
                por_chave.setdefault(k, []).append(it)
        return por_chave, sem_chave

    idx_abertas, sem_chave_abertas = indexar(abertas or [], "aposta_em")
    idx_casa, sem_chave_casa = indexar(encontrados or [], "carimbo")

    pares, ambiguos, sem_par = [], [], []
    for k, grupo in idx_abertas.items():
        achados = idx_casa.get(k, [])
        # Par único NOS DOIS SENTIDOS. Uma aberta e um bilhete da casa, e só.
        if len(grupo) == 1 and len(achados) == 1:
            pares.append((grupo[0], achados[0]))
        elif not achados:
            sem_par.extend(grupo)
        else:
            ambiguos.extend(grupo)
    return {"pares": pares, "ambiguos": ambiguos, "sem_par": sem_par,
            "sem_chave": sem_chave_abertas, "sem_chave_casa": sem_chave_casa}


def resultado_da_aposta_encontrada(aberta: dict, encontrado: dict) -> tuple[str | None, str | None, str]:
    """`(resultado, odd nova ou None, motivo)` que o RETORNO da casa determina.

    Delega ao `_veredito_do_retorno` — as mesmas cinco fórmulas de `calcular_pl` lidas ao
    contrário, a mesma função do gate de extração e do script de reparo. Não há régua nova
    aqui, e é de propósito: régua duplicada é régua que diverge.

    ⚠️ **Retorno AUSENTE não vira zero.** Zero é uma odd/retorno que existe e passa por toda
    checagem de forma — com ele, o bilhete GANHO vira `L`. Ausência viaja como ausência: o
    bilhete sai como "a conferir" e ninguém escreve nada.
    """
    stake = _num_or_none(aberta.get("stake"))
    if stake is None or stake <= 0:
        return None, None, "stake ilegível no banco"
    bruto = encontrado.get("retorno")
    if bruto is None or str(bruto).strip() == "":
        return None, None, "a casa não devolveu retorno (aposta ainda aberta lá?)"
    retorno = _num_bloco(bruto)
    if retorno is None:
        return None, None, f"retorno ilegível: {bruto!r}"
    odd_linha = _num_or_none(aberta.get("odd")) or 0.0
    # A odd da CASA vem no `OD` do summary e é a fonte mais limpa que existe para esta
    # conta. Em SISTEMA ela não descreve a linha (é a do cupom), e ali não manda — a mesma
    # exceção do `corrigir_stake_tsv`.
    odd_casa = encontrado.get("odd")
    e_sistema = bool(aberta.get("sistema"))
    res, odd_nova = _veredito_do_retorno(
        stake, odd_linha, retorno, aberta.get("descricao") or "",
        None if e_sistema else (str(odd_casa) if odd_casa not in (None, "") else None),
        odd_bloco_manda=not e_sistema,
    )
    return res, odd_nova, ""


async def campos_corrigidos(ids: list[int], campos: tuple[str, ...]) -> set[int]:
    """Ids que já têm correção HUMANA em algum destes campos.

    Correção humana manda sobre captura, certa ou errada: é decisão do dono da conta. Quem
    for escrever por robô consulta isto antes.

    ⚠️ **A lista de campos tem de conter os que a régua LÊ, não só os que ela ESCREVE.**
    Medido na s382 (`#262170`): o reparo travava em `resultado` e `odd`, mas a conta é
    feita entre a **stake do banco** e o **retorno da casa** — com a stake editada à mão e a
    fonte intacta, o veredito compara números de origens diferentes e erra de categoria, não
    de margem. Eram R$ 307,50 escritos por cima de uma decisão do dono.
    """
    if not ids:
        return set()
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT DISTINCT bilhete_id FROM correcoes "
            "WHERE bilhete_id = ANY($1) AND campo = ANY($2) "
            # s423: o rastro da Ficha (`_rastro_ficha`) é robô, não decisão do dono; D44:
            # a correção do "Conferir conta com a casa" também (`ORIGENS_DE_ROBO`)
            "AND COALESCE(origem, '') <> ALL($3::text[])",
            list(ids), list(campos), list(ORIGENS_DE_ROBO))
    return {r["bilhete_id"] for r in rows}


def codigos_do_tsv(tsv: str) -> set[str]:
    """Códigos presentes na 11ª coluna das linhas-bilhete do TSV."""
    out: set[str] = set()
    for line in (tsv or "").split("\n"):
        if line.startswith("Data\t"):
            continue          # cabeçalho: a 11ª coluna dele é o rótulo "Código"
        parts = line.split("\t")
        if len(parts) >= 11 and parts[10].strip():
            out.add(parts[10].strip())
    return out


def conferir_cobertura(tsv: str, texto: str | None) -> dict:
    """Bilhetes que estavam no texto-fonte e NÃO voltaram no TSV.

    Motivo (sessão 179): `_extract_tsv_rows` devolve [] quando um chunk responde sem o
    bloco ```tsv — o pedaço inteiro some SEM erro, e `chunks_falhos` (que só conta
    exceção) não acusa. Numa extração real da Superbet, 39 dos 61 bilhetes evaporaram
    e a tela mostrou "✓ 22 novo(s)". Como o gabarito de códigos é determinístico
    (vem do DOM), a perda é detectável sem IA nenhuma.

    Retorna {"esperados": n, "faltantes": [códigos na ordem do texto]}.
    esperados == 0 → casa sem marcador de código: não dá para conferir (no-op).
    """
    esperados = codigos_do_texto(texto)
    if not esperados:
        return {"esperados": 0, "faltantes": []}
    vistos = codigos_do_tsv(tsv)
    return {"esperados": len(esperados),
            "faltantes": [c for c in esperados if c not in vistos]}


def corrigir_codigos_tsv(tsv: str, texto: str | None) -> tuple[str, dict]:
    """Corrige a 11ª coluna (código do bilhete) de cada linha TSV para o ID REAL
    presente no `texto` colado. Cirúrgico e conservador:

      - ID que já bate exatamente com um ID do texto → mantém (reivindica o slot).
      - ID garbled recuperável (gates len/margem/distância + alvo livre) → snap para
        o ID verdadeiro mais próximo.
      - Senão → mantém o que a IA escreveu e conta como "incerto" (nunca inventa).

    Só toca linhas que são bilhete (≥11 colunas TAB e a 11ª preenchida); notas e
    texto livre passam intactos. Sem `texto` ou sem `ID:` no texto → no-op.
    Retorna (tsv_corrigido, {"corrigidos": n, "incertos": m}).
    """
    if not texto:
        return tsv, {"corrigidos": 0, "incertos": 0}
    # Betano (ID: numérico) + Superbet ([Código: alfanumérico]). Numa extração o texto
    # é de uma casa só, então os dois nunca se misturam no mesmo colar.
    reais = _ID_TEXTO_RE.findall(texto) + _ID_SUPERBET_RE.findall(texto) + _ID_BETESPORTE_RE.findall(texto)
    if not reais:
        return tsv, {"corrigidos": 0, "incertos": 0}
    reais_set = set(reais)

    linhas = tsv.split("\n")
    alvos: list[tuple[int, list[str]]] = []   # (índice da linha, colunas) das linhas-bilhete
    for i, line in enumerate(linhas):
        parts = line.split("\t")
        if len(parts) >= 11 and parts[10].strip():
            alvos.append((i, parts))

    claimed: set[str] = set()
    # 1) exatos reivindicam seu ID primeiro (protege contra um garbled roubar um ID
    #    que já é de outra linha por leitura exata).
    pendentes: list[tuple[int, list[str]]] = []
    for i, parts in alvos:
        cod = parts[10].strip()
        if cod in reais_set and cod not in claimed:
            claimed.add(cod)
        else:
            pendentes.append((i, parts))

    corrigidos = incertos = 0
    for i, parts in pendentes:
        cod = parts[10].strip()
        livres = [rid for rid in reais_set if rid not in claimed]
        if not livres:
            incertos += 1
            continue
        dists = sorted((_edit_distance(cod, rid), rid) for rid in livres)
        best_d, best_id = dists[0]
        second_d = dists[1][0] if len(dists) > 1 else 999
        if len(cod) >= _ID_MINLEN and (second_d - best_d) >= _ID_MARGIN and best_d <= _ID_MAXDIST:
            parts[10] = best_id
            linhas[i] = "\t".join(parts)
            claimed.add(best_id)
            corrigidos += 1
        else:
            incertos += 1

    return "\n".join(linhas), {"corrigidos": corrigidos, "incertos": incertos}


def validar_linhas(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Separa as linhas com campo financeiro MALFORMADO (presente e ilegível) das
    salváveis, para o `/salvar` gravar as boas e devolver as ruins à UI.

    Rejeita apenas o que é *presente e inválido*: stake/odd que não são número > 0,
    resultado fora de {W,L,V,HW,HL}, ou data ilegível. NÃO rejeita linha só por estar
    INCOMPLETA (campo vazio) — stake/odd/resultado/data vazios são aposta aberta ou
    leitura parcial da IA, sinalizados como aviso (analisar_extracao), não erro.

    Retorna (validas, rejeitadas). Cada rejeitada = {linha, campo, valor, erro, resumo}
    (linha = posição 1-based na lista parseada; resumo identifica o bilhete p/ o operador).
    """
    validas: list[dict] = []
    rejeitadas: list[dict] = []
    for i, row in enumerate(rows, 1):
        problema = None
        if row.get("_deslocada"):
            problema = ("aposta", row.get("aposta"), "linha desalinhada — as colunas não "
                        "batem com o tipo de cada campo (a IA pulou ou somou uma coluna)")
        for campo in (("stake", "odd") if problema is None else ()):
            if not valor_monetario_valido(row.get(campo)):
                problema = (campo, row.get(campo), f"{campo} inválido — não é um número maior que zero")
                break
        if problema is None and not resultado_valido(row.get("resultado")):
            problema = ("resultado", row.get("resultado"), "resultado deve ser W, L, V, HW, HL ou vazio")
        if problema is None and not data_valida(row.get("data")):
            problema = ("data", row.get("data"), "data inválida — use DD/MM/AAAA")
        if problema is None:
            validas.append(row)
            continue
        campo, valor, msg = problema
        resumo = " · ".join(
            x for x in [row.get("data"), row.get("aposta"), row.get("descricao")] if x
        )[:80]
        rejeitadas.append({"linha": i, "campo": campo, "valor": valor, "erro": msg, "resumo": resumo})
    return validas, rejeitadas


# ── Análise de confiança da extração (heurística explicável) ──────────────────
# Score de confiança = % médio de campos-chave preenchidos/válidos por bilhete.
# NÃO mexe na IA: lê só as linhas já extraídas. Penaliza categoria incerta
# (`Outros ⚠️`/sinal ⚠) e odd/stake ausentes. `resultado` vazio é bilhete ABERTO
# (esperado) → não penaliza; só conta quando preenchido. Notas = SÓ problemas reais
# (decisão do Feca, sessão 81): nada de parede de notas verdes — quando está tudo
# limpo, devolve uma única nota "ok". Anomalia de stake foi descartada de propósito
# (tipster sai vazio na extração e stakes variam por tipster → média por conta seria
# ruído). A nota livre da IA é fundida no FRONTEND (vem do /extrair, não do /salvar).
def _campo_preenchido(v) -> bool:
    return bool((v or "").strip())


def _aposta_incerta(aposta: str) -> bool:
    a = (aposta or "").strip().lower()
    return ("⚠" in aposta) or a.startswith("outros")


def analisar_extracao(rows: list[dict], duplicatas: dict | None = None) -> dict:
    """Resumo do rail "Análise IA": {confianca, itens, duplicadas, notas}.

    confianca: 0..1 (ou None se lote vazio). notas: lista de
    {tipo: 'info'|'warn'|'ok', n, titulo, texto} — só problemas reais.
    """
    n = len(rows)
    if not n:
        return {"confianca": None, "itens": 0, "duplicadas": 0, "notas": []}

    total_aplic = 0          # campos aplicáveis somados em todos os bilhetes
    total_ok = 0             # campos preenchidos/válidos
    sem_odd = sem_stake = incertos = 0

    for r in rows:
        aposta = (r.get("aposta") or "").strip()
        incerta = _aposta_incerta(aposta)
        odd_ok = _num(r.get("odd")) > 0
        stake_ok = _num(r.get("stake")) > 0
        campos = [
            _campo_preenchido(r.get("data")),
            _campo_preenchido(r.get("esporte")),
            _campo_preenchido(aposta) and not incerta,
            odd_ok,
            stake_ok,
        ]
        # resultado: só é aplicável quando preenchido (bilhete resolvido); vazio =
        # aposta aberta, esperado, não entra no denominador.
        resultado = (r.get("resultado") or "").strip().upper()
        if resultado:
            campos.append(resultado in _RESULTADOS_VALIDOS)
        total_aplic += len(campos)
        total_ok += sum(1 for c in campos if c)
        if not odd_ok:
            sem_odd += 1
        if not stake_ok:
            sem_stake += 1
        if incerta:
            incertos += 1

    confianca = (total_ok / total_aplic) if total_aplic else None

    # Cópias extras (occ>1) — a 1ª ocorrência não é "a duplicata".
    dups = sum(1 for occ_total in (duplicatas or {}).values()
               if isinstance(occ_total, (list, tuple)) and occ_total and occ_total[0] > 1)

    notas = []
    if incertos:
        notas.append({"tipo": "warn", "n": "MERCADO",
                      "titulo": f"{incertos} aposta(s) sem categoria definida",
                      "texto": "Classificadas como <b>Outros ⚠️</b> — confira e ajuste a categoria na grade."})
    if sem_odd:
        notas.append({"tipo": "warn", "n": "ODD",
                      "titulo": f"{sem_odd} bilhete(s) sem odd",
                      "texto": "Odd ausente ou ilegível no print — preencha na grade antes de exportar."})
    if sem_stake:
        notas.append({"tipo": "warn", "n": "STAKE",
                      "titulo": f"{sem_stake} bilhete(s) sem stake",
                      "texto": "Stake ausente — confira o valor apostado no bilhete."})
    if dups:
        notas.append({"tipo": "info", "n": "DUPLICATA",
                      "titulo": f"{dups} possível(is) duplicata(s) no lote",
                      "texto": "Bilhetes idênticos sem ID visível — se vierem de imagens diferentes, confira e delete se necessário."})

    # Conformidade da descrição (checador determinístico, MASTER_DESCRICAO). Warn-only:
    # nunca bloqueia salvar — só sinaliza p/ o operador revisar/re-extrair. É a rede
    # "indo pra frente" contra descrição colapsada (que distorce a dedup).
    desc = resumo_lote(rows)
    desc_total = desc["com_erro"] + desc["com_aviso"]
    if desc_total:
        partes = []
        if desc["com_erro"]:
            partes.append(f"{desc['com_erro']} fora do padrão (separador de confronto, Over/Under em português ou conteúdo proibido)")
        if desc["com_aviso"]:
            partes.append(f"{desc['com_aviso']} de marcador/props <b>sem confronto</b>")
        notas.append({"tipo": "warn", "n": "DESCRIÇÃO",
                      "titulo": f"{desc_total} bilhete(s) com descrição a revisar",
                      "texto": "Confira na grade: " + "; ".join(partes) +
                               ". Descrição incompleta/colapsada distorce a deduplicação — o ideal é re-extrair."})

    if not notas:
        notas.append({"tipo": "ok", "n": "OK",
                      "titulo": "Extração limpa",
                      "texto": f"{n} item(ns) sem pendências — datas, odds, stakes e categorias conferem."})

    return {"confianca": confianca, "itens": n, "duplicadas": dups, "notas": notas}


def _assinatura(row: dict, _counter: int = 1) -> str:
    codigo = row.get("codigo_bilhete", "").strip()
    if codigo:
        raw = "|".join(["ID", row.get("casa", ""), row.get("parceiro", ""), codigo])
    else:
        # Regra do Feca (casa SEM ID): duplicata SÓ quando stake + odd + descrição batem
        # os TRÊS. Qualquer divergência = bilhetes distintos. O `stake` é obrigatório aqui:
        # sem ele, dois bilhetes reais que só diferem no valor apostado (comum — o mesmo
        # mercado apostado com stakes diferentes) colidiam na assinatura e um sobrescrevia
        # o outro (perda silenciosa). `data`/`aposta` seguem no hash como salvaguarda extra
        # (só tornam a chave MAIS restritiva → nunca fundem distintos).
        raw = "|".join([
            row.get("casa", ""), row.get("parceiro", ""),
            row.get("data", ""), row.get("aposta", ""), row.get("descricao", ""),
            row.get("stake", ""), _norm_odd(row.get("odd", "")),
        ])
        if _counter > 1:
            raw += f"|{_counter}"
    return hashlib.sha256(raw.encode()).hexdigest()[:20]


# Colunas que entram no hash de `_assinatura`. Editar qualquer uma delas invalida a
# assinatura gravada — ver `_assinatura_pos_edicao`.
_SIG_COLS = frozenset({"casa", "parceiro", "data", "aposta", "descricao", "stake", "odd"})


async def _assinatura_pos_edicao(conn, antes, safe: dict, dono: str,
                                 bilhete_id: int) -> str | None:
    """Assinatura que o bilhete deve ter DEPOIS da edição. None = não mexer.

    `atualizar_bilhete` edita colunas que entram no hash (`aposta`, `descricao`, `stake`,
    `odd`, `data`, `casa`, `parceiro`). Sem recalcular, a assinatura fica velha e a
    re-extração do mesmo bilhete gera uma assinatura nova que NÃO colide com ela → o
    UPSERT não dedupa e duplica (mesma família do gap de re-extração sem código).

    Colisão: se o conteúdo final bater com OUTRA linha da mesma conta, escala o `_counter`
    igual ao `upsert_bilhetes` já faz para bilhetes distintos de conteúdo idêntico (regra
    do Feca: sem ID, duplicata só quando stake+odd+descrição batem os três).

    Bilhete COM código não aceita counter — o hash por ID ignora `_counter` — então numa
    colisão devolve None e mantém a assinatura atual (o comportamento de hoje; nunca pior).
    """
    final = {c: (safe.get(c, antes[c]) or "") for c in _SIG_COLS}
    final["codigo_bilhete"] = antes["codigo_bilhete"] or ""
    if _assinatura(final) == antes["assinatura"]:
        return None  # conteúdo do hash não mudou
    tem_codigo = bool(final["codigo_bilhete"].strip())
    for cnt in range(1, 51):
        sig = _assinatura(final, _counter=cnt)
        livre = await conn.fetchval(
            """SELECT NOT EXISTS (
                   SELECT 1 FROM bilhetes
                   WHERE dono = $1 AND casa = $2 AND parceiro = $3
                     AND assinatura = $4 AND id <> $5)""",
            dono, final["casa"], final["parceiro"], sig, bilhete_id)
        if livre:
            # sig == a atual acontece quando a linha já usava counter e o slot dela
            # continua sendo o certo: nada a gravar.
            return None if sig == antes["assinatura"] else sig
        if tem_codigo:
            break  # escalar não sai do lugar: o hash por código ignora `_counter`
    logger.warning(
        "assinatura pós-edição colide para o bilhete %s (dono=%s); mantida a atual — "
        "uma re-extração deste bilhete pode duplicar", bilhete_id, dono)
    return None


# Origem cuja FONTE é determinística: recalcula o bilhete inteiro do zero a cada leitura
# (hoje só o `/polymarket/sync`, que lê a API on-chain da carteira). Para ela o UPSERT
# refresca `odd`/`data`/`stake` mesmo na linha JÁ resolvida — a fonte manda sempre.
#
# Por que a exceção existe (s204): a blindagem que congela os campos financeiros ao
# resolver protege a extração por IA, onde a re-leitura é ruidosa e sobrescrever seria
# pior que manter. Mas com fonte determinística ela vira uma parede: uma correção do
# CÁLCULO nunca alcança a linha antiga. Foi exatamente o que aconteceu quando o cálculo
# do mercado anulado foi corrigido — o `resultado` (que nunca foi blindado) mudou de L
# para W e a `odd` ficou a antiga, dobrada, deixando 28 linhas com lucro fantasma:
# blindar metade dos campos é pior que blindar todos ou nenhum.
#
# Contrapartida aceita pelo Feca: edição manual de data/stake/odd numa aposta de casa
# sincronizada não sobrevive ao próximo sync (o `tipster` sobrevive — ver o COALESCE).
_ORIGEM_AUTORITATIVA = "sync"


def _freebet_da_linha(row: dict, codigo: str, freebets: dict | None) -> Decimal | None:
    """O valor da coluna `stake_freebet` desta linha, em R$ (s392).

    O mapa traz o valor como a casa escreveu, na moeda do bloco. Em conta de outra moeda
    o `/salvar` já converteu a stake (`stake = stake_orig × cotacao`), e a freebet anda
    pela MESMA cotação — senão `stake − freebet` misturaria R$ com USDT. Freebet maior que
    a stake gravada não é freebet de nada: fica nula, e a linha conta como aposta normal.
    """
    if not codigo or not freebets:
        return None
    fb = _num_or_none(freebets.get(codigo))
    if fb is None or fb <= 0:
        return None
    cot = _num_or_none(row.get("cotacao"))
    if cot:
        fb = fb * cot
    stake = _num_or_none(row.get("stake"))
    if stake is None or fb > stake + 0.005:
        return None
    return _dec(round(fb, 2))


# Rastro da Ficha (s423, A3; Feca: "toda mudança de odd ou stake feita pela Ficha deixa linha em
# correcoes"). A origem da stake anda com ela (`moeda`, `cotacao`): sem as duas, a D30 não teria
# deixado rastro de moeda. `origem='ficha'` em `correcoes` NÃO é correção humana
# (`campos_corrigidos` a ignora), e o dicionário só lê esporte/aposta/descrição.
_ORIGEM_FICHA = "ficha"
# D44 (Feca, 02/11/2026): a correção feita pelo "Conferir conta com a casa" também é robô. Ela
# grava `origem='conferir'` e NÃO conta como correção humana: a reliquidação da casa (e o próprio
# botão) continua podendo corrigir a linha depois. A que o dono digita (origem NULL) segue
# intocável.
_ORIGEM_CONFERIR = "conferir"
# Item 3 da D44 (Feca, 03/11/2026): "Robô = só ficha, conferir e resolver. Qualquer outra origem,
# ou NULL, é humana." O "Resolver apostas abertas" da bet365 liquida com os números da casa e é
# robô. O bot dos tipsters (`/ajustar`, odd, desanular) grava 'bot' só para dizer de onde veio:
# é gente digitando, e conta como correção HUMANA. Script grava 'script_sNNN' e também é humano
# (correção que o Feca autorizou). As linhas antigas com NULL ficam como estão.
_ORIGEM_RESOLVER = "resolver"
ORIGEM_BOT = "bot"
ORIGENS_DE_ROBO = (_ORIGEM_FICHA, _ORIGEM_CONFERIR, _ORIGEM_RESOLVER)
_RASTRO_FICHA = ("odd", "stake", "moeda", "cotacao")


def _txt(v) -> str:
    return "" if v is None else str(v)


async def _rastro_ficha(conn, dono: str, antes, depois) -> None:
    """Uma linha em `correcoes` (`origem='ficha'`) por campo de `_RASTRO_FICHA` que o UPSERT da
    Ficha mudou. Nunca derruba o `/salvar`: falha aqui é logada.

    Roda dentro da transação do lote (4.1, s460), por isso o SAVEPOINT: sem ele, um INSERT que
    falhasse aqui deixaria a transação abortada e o resto do lote cairia junto, ao contrário
    do que a frase acima promete."""
    try:
        async with conn.transaction():
            for campo in _RASTRO_FICHA:
                a, d = _txt(antes[campo]), _txt(depois[campo])
                if a != d:
                    await conn.execute(
                        "INSERT INTO correcoes (bilhete_id, dono, casa, campo, valor_anterior, "
                        "valor_novo, descricao, origem) VALUES ($1, $2, $3, $4, $5, $6, $7, $8)",
                        antes["id"], dono, antes["casa"], campo, a or None, d or None,
                        antes["descricao"], _ORIGEM_FICHA)
    except Exception:  # noqa: BLE001
        logger.exception("rastro da Ficha não gravado em correcoes (bilhete %s)", antes["id"])


# EXCEÇÃO "REVISAR" ao congelamento (s460, decisão do Feca em 18/11/2026).
# `Mercado Especial - REVISAR` (MASTER_DESCRICAO §18) é o que a IA grava quando não soube ler o
# mercado: um MARCADOR, não dado. Com o congelamento, a recaptura nunca o trocava, e o único
# jeito de corrigir era apagar e capturar de novo. Medido na produção (06 a 16/11): o Gabriel
# apagou 1.126 apostas pela tela de Extração, e em 471 a descrição que voltou era outra.
# A regra: a linha gravada com REVISAR (em descrição, esporte ou categoria) aceita a leitura que
# chega SEM ele, e os três campos trocam JUNTOS (blindar metade é pior que blindar todos). A
# leitura que ainda diz REVISAR não toca em nada. Correção humana não é afetada: quem editou à
# mão já tirou o marcador. O texto ' ' entre os campos impede "REVI" + "SAR" de casar.
# Quem também deixa a linha voltar à leitura: `sql_a_revisar` (pré-dedup, barreira e Ficha).
def sql_a_revisar(descricao: str, esporte: str, aposta: str) -> str:
    """Expressão SQL que é verdadeira quando algum dos três campos traz o marcador."""
    return (f"((COALESCE({descricao}, '') || ' ' || COALESCE({esporte}, '') || ' ' || "
            f"COALESCE({aposta}, '')) LIKE '%REVISAR%')")


def _troca_revisar(velho: tuple[str, str, str], novo: tuple[str, str, str]) -> str:
    return (f"({sql_a_revisar(*velho)} AND NULLIF({novo[0]}, '') IS NOT NULL "
            f"AND NOT {sql_a_revisar(*novo)})")


_TROCA_REVISAR_UPSERT = _troca_revisar(
    ("bilhetes.descricao", "bilhetes.esporte", "bilhetes.aposta"),
    ("EXCLUDED.descricao", "EXCLUDED.esporte", "EXCLUDED.aposta"))
_TROCA_REVISAR_FALLBACK = _troca_revisar(("descricao", "esporte", "aposta"), ("$15", "$13", "$14"))


async def upsert_bilhetes(
    rows: list[dict], dono: str, confianca: float | None = None,
    origem: str = "extracao", criado_base: datetime | None = None,
    coproprietarios: list[str] | None = None, codigo_ocr: bool = False,
    carimbos: dict[str, str] | None = None,
    freebets: dict[str, str] | None = None,
    aliases: dict[str, list[str]] | None = None,
) -> tuple[int, int, list[int], list[str], dict]:
    """Retorna (inseridos, atualizados, ids, alertas, duplicatas).

    `aliases` é `{código: [outros códigos da MESMA aposta]}`, lido do cru guardado
    (`ficha.aliases_do_cru`, s445). Alimenta a Migração C: a linha que a aposta deixou
    com o código antigo é adotada pelo novo em vez de virar uma segunda linha.

    duplicatas: {str(db_id): [occurrence, total]} — bets suspeitas de duplicidade no lote.

    `codigo_ocr` marca a PROCEDÊNCIA do código deste lote: True quando ele foi lido de
    IMAGEM (a IA lendo o número no card) e não do `[Código: …]` da captura. É o que
    autoriza a Migração B' a adotar a linha depois, quando o mesmo bilhete voltar pela
    captura com o código verdadeiro. Ver a coluna `codigo_ocr` no `database.py`.

    `carimbos` é `{código: carimbo de colocação}`, lido do texto cru pelo
    `carimbos_do_texto` — nunca do TSV. Vira a coluna `aposta_em`, que é o que permite
    reencontrar na LISTA da casa uma aposta que já está no banco como aberta. Só PREENCHE
    (ver o `COALESCE` no ON CONFLICT): o instante em que uma aposta foi feita não muda, e
    recaptura de bilhete antigo vira backfill de graça, inclusive em linha já resolvida —
    o mesmo desenho de `sistema`/`sistema_linhas`.

    `freebets` é `{código: valor da freebet}`, lido do texto cru pelo `freebets_do_texto`
    (s392, `MASTER_RESULTADO §5.8`). Vira a coluna `stake_freebet`, em R$: em conta de
    outra moeda o valor é convertido pela MESMA `cotacao` da stake. Também só PREENCHE —
    a parte da casa numa aposta não muda depois de feita, e assim a recaptura marca o
    histórico de graça, inclusive em linha já resolvida.
    """
    pool = await get_pool()
    ids: list[int] = []
    alertas: list[str] = []
    inseridos = 0
    atualizados = 0

    # Pré-conta ocorrências de cada base_sig para bets sem ID
    base_sig_totals: dict[str, int] = {}
    for row in rows:
        if not row.get("codigo_bilhete", "").strip():
            bs = _assinatura(row)
            base_sig_totals[bs] = base_sig_totals.get(bs, 0) + 1

    batch_sig_counters: dict[str, int] = {}     # base_sig → contagem atual no lote
    sig_to_first_row: dict[str, int] = {}       # base_sig → índice da 1ª ocorrência
    dup_row_info: dict[int, tuple[int, int]] = {}   # row_idx → (occurrence, total)
    id_per_row: list[int | None] = []           # db_id por posição de row
    # (casa, parceiro, aposta) das abertas INSERIDAS agora, no formato que
    # `_caixa_abertas_ids` lê — ver `_caixa_adotar_abertas_tardias`.
    abertas_tardias: list[tuple[str, str, dict]] = []

    # 4.1 (s460, auditoria ESC A2/A7): o LOTE é uma transação só. Antes cada comando era um
    # commit próprio (até 5 por linha): erro ou deploy no meio deixava o lote pela metade,
    # sem como saber, e o trigger `base_mudou` avisava as telas a CADA linha (843 avisos num
    # lote de 1.000, medido). `conn` já existe quando `conn.transaction()` é avaliado: os
    # itens de um `async with` entram da esquerda para a direita.
    async with pool.acquire() as conn, conn.transaction():
        # Um lote por CONTA de cada vez. Os índices de órfãs abaixo (`sem_cod_no_banco`,
        # `ocr_no_banco`) são lidos no começo e usados no laço: dois `/salvar` simultâneos da
        # mesma conta podiam adotar a MESMA órfã. Ordem fixa das chaves: dois lotes com as
        # mesmas contas não se travam um ao outro. Espera sob o `lock_timeout` do pool (60 s).
        for chave in sorted({(row.get("casa", ""), row.get("parceiro", "")) for row in rows}):
            await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
                               "upsert\x1f%s\x1f%s\x1f%s" % (dono, chave[0], chave[1]))
        # Rede de segurança (camada 2): índice dos bilhetes que JÁ estão no banco COM
        # código, por (casa, parceiro, stake, odd). Serve para avisar quando uma linha
        # que chega SEM código bater com um bilhete já salvo COM código nesta conta —
        # sinal de re-extração que perdeu o ID. A dedup por código não pega (a linha
        # nova não tem código) e a assinatura de conteúdo inclui `data`, que muda ao
        # reprocessar em outro dia. Aqui NÃO apaga nem mescla: só sinaliza (`alertas`).
        coded_por_conta: dict[tuple[str, str, float, str], list[str]] = {}
        contas_sem_cod = {
            (row.get("casa", ""), row.get("parceiro", ""))
            for row in rows if not row.get("codigo_bilhete", "").strip()
        }
        for casa_k, parc_k in contas_sem_cod:
            recs = await conn.fetch(
                """SELECT codigo_bilhete, stake, odd FROM bilhetes
                   WHERE dono = $1 AND casa = $2 AND parceiro = $3
                     AND codigo_bilhete IS NOT NULL AND btrim(codigo_bilhete) <> ''""",
                dono, casa_k, parc_k,
            )
            for rr in recs:
                st = _num(rr["stake"])
                if st <= 0:
                    continue
                k = (casa_k, parc_k, round(st, 2), _norm_odd(rr["odd"] or ""))
                coded_por_conta.setdefault(k, []).append(rr["codigo_bilhete"])

        # Índice da Migração B (ver adiante): linhas que JÁ estão no banco SEM código,
        # por (casa, parceiro, data, aposta, stake, odd NORMALIZADA). Uma consulta por
        # conta, em vez de um UPDATE-com-subconsulta por linha do lote — e, principalmente,
        # a odd entra aqui pela MESMA régua da assinatura (`_norm_odd`).
        sem_cod_no_banco: dict[tuple, list[int]] = {}
        contas_com_cod = {
            (row.get("casa", ""), row.get("parceiro", ""))
            for row in rows if row.get("codigo_bilhete", "").strip()
        }
        for casa_k, parc_k in contas_com_cod:
            recs = await conn.fetch(
                """SELECT id, data, aposta, stake, odd FROM bilhetes
                   WHERE dono = $1 AND casa = $2 AND parceiro = $3
                     AND codigo_bilhete IS NULL""",
                dono, casa_k, parc_k,
            )
            for rr in recs:
                k = chave_orfa(casa_k, parc_k, rr["data"], rr["aposta"],
                               rr["stake"], rr["odd"])
                sem_cod_no_banco.setdefault(k, []).append(rr["id"])

        # Índice da Migração B' (s338): linhas que já estão no banco com um código lido de
        # IMAGEM (`codigo_ocr = TRUE`). Elas são órfãs de fato — o código que carregam não
        # é o do bilhete, é o que a IA achou que leu —, mas a Migração B não as enxerga
        # porque `codigo_bilhete IS NULL` é falso para elas.
        #
        # Só monta quando o lote que chega é CONFIÁVEL (`not codigo_ocr`): dois prints não
        # se adotam. Print contra print é incerto contra incerto, e trocar um código
        # duvidoso por outro só embaralharia qual dos dois é o dono da linha.
        ocr_no_banco: dict[tuple, list[int]] = {}
        if not codigo_ocr:
            for casa_k, parc_k in contas_com_cod:
                recs = await conn.fetch(
                    """SELECT id, data, aposta, stake, odd FROM bilhetes
                       WHERE dono = $1 AND casa = $2 AND parceiro = $3
                         AND codigo_ocr = TRUE""",
                    dono, casa_k, parc_k,
                )
                for rr in recs:
                    k = chave_orfa(casa_k, parc_k, rr["data"], rr["aposta"],
                                   rr["stake"], rr["odd"])
                    ocr_no_banco.setdefault(k, []).append(rr["id"])

        # Dedup CRUZADA (linhagem supervisor↔operadores): assinaturas que JÁ existem
        # sob um co-proprietário para as contas deste lote. Contas físicas são
        # compartilhadas dentro da linhagem — um supervisor pode repassar ao operador
        # uma conta que usou (ex.: Feca arquiva e o Lava assume). Um bilhete cujo
        # `sig` bate aqui é a MESMA aposta física recapturada do histórico
        # compartilhado; inserir sob o outro dono a contaria duas vezes no painel do
        # supervisor. Auto-escopada: só colide quando casa+parceiro batem EXATAMENTE
        # entre donos (conta genuinamente compartilhada) — contas próprias do operador
        # têm parceiro diferente e nunca entram aqui. Casas com código (Betano) tornam
        # a assinatura (ID|casa|parceiro|codigo) à prova de erro. Inclui arquivados
        # (as antigas do supervisor costumam estar archived=TRUE).
        sig_de_coproprietario: set[str] = set()
        if coproprietarios:
            contas = {(row.get("casa", ""), row.get("parceiro", "")) for row in rows}
            for casa_k, parc_k in contas:
                recs = await conn.fetch(
                    """SELECT assinatura FROM bilhetes
                       WHERE dono = ANY($1) AND casa = $2 AND parceiro = $3""",
                    coproprietarios, casa_k, parc_k,
                )
                for rr in recs:
                    sig_de_coproprietario.add(rr["assinatura"])

        # s460 (Feca, 18/11/2026): a aposta excluída que volta pela captura. Dois conjuntos
        # por (chave da casa, código), lidos uma vez por lote: o que o usuário EXCLUIU DE VEZ
        # (não grava) e o que ele excluiu pela tela e está na lixeira (grava MARCADA).
        de_vez, excluidas_tela = await _excluidas_do_lote(conn, dono, rows)
        voltaram = bloqueadas = 0

        for i, row in enumerate(rows):
            codigo = row.get("codigo_bilhete", "").strip()

            if not codigo:
                base_sig = _assinatura(row)
                total = base_sig_totals.get(base_sig, 1)
                cnt = batch_sig_counters.get(base_sig, 0) + 1
                batch_sig_counters[base_sig] = cnt
                sig = _assinatura(row, _counter=cnt)

                if total > 1:
                    dup_row_info[i] = (cnt, total)
                    if cnt == 1:
                        sig_to_first_row[base_sig] = i
                    else:
                        primeiro = sig_to_first_row[base_sig] + 1  # 1-indexado
                        alertas.append(
                            f"Bilhete {i + 1} idêntico ao bilhete {primeiro} (sem ID visível) — "
                            "se da mesma imagem são apostas distintas (ok); "
                            "se de imagens diferentes pode ser duplicata de scroll — "
                            "verifique e delete se necessário."
                        )

                # Camada 2: a linha chega SEM código mas bate stake+odd com um bilhete
                # já salvo COM código nesta conta? Provável re-extração que perdeu o ID
                # (a dedup por código não pega). Só avisa — não apaga nem mescla.
                st = _num(row.get("stake"))
                if st > 0:
                    k = (row.get("casa", ""), row.get("parceiro", ""),
                         round(st, 2), _norm_odd(row.get("odd") or ""))
                    coincid = coded_por_conta.get(k)
                    if coincid:
                        alertas.append(
                            f"Bilhete {i + 1} sem ID visível bate stake+odd com um "
                            f"bilhete já salvo COM ID (código {coincid[0]}) — provável "
                            "re-extração que perdeu o ID. Confira e delete este se for repetido."
                        )
            else:
                sig = _assinatura(row)

            # Guard da dedup cruzada: se esta assinatura já pertence a um co-proprietário
            # da conta compartilhada, é a MESMA aposta física já planilhada pelo outro
            # dono (histórico anterior ao repasse). Não insere sob este dono — evita a
            # dupla contagem no painel do supervisor. Só sinaliza; não apaga nada.
            if sig in sig_de_coproprietario:
                alertas.append(
                    f"Bilhete {i + 1} já pertence a outro operador desta conta "
                    f"({row.get('casa', '')} / {row.get('parceiro', '')}) — "
                    "histórico anterior ao repasse, ignorado."
                )
                id_per_row.append(None)
                continue

            chave_cod = (_cc.chave(row.get("casa")), codigo) if codigo else None
            if chave_cod in de_vez:
                bloqueadas += 1
                id_per_row.append(None)
                continue

            if codigo:
                # Migração A: normaliza assinatura de linha existente com mesmo código.
                # O guard NOT EXISTS impede mover a linha para uma assinatura que JÁ
                # existe (dono,casa,parceiro,assinatura) — isso violaria a unique e,
                # por estar FORA do try/except do INSERT, abortaria o lote inteiro
                # ("0 exportadas"). Se o destino já existe, a linha antiga é uma
                # duplicata inofensiva: pula a consolidação e deixa o ON CONFLICT
                # abaixo atualizar a linha canônica.
                await conn.execute(
                    """UPDATE bilhetes SET assinatura = $1
                       WHERE casa = $2 AND parceiro = $3
                         AND codigo_bilhete = $4 AND assinatura != $1
                         AND dono = $5
                         AND NOT EXISTS (
                             SELECT 1 FROM bilhetes b2
                             WHERE b2.dono = $5 AND b2.casa = $2
                               AND b2.parceiro = $3 AND b2.assinatura = $1
                         )""",
                    sig, row.get("casa", ""), row.get("parceiro", ""), codigo, dono,
                )
                # Migração C (s445): adota a linha que a MESMA aposta deixou com OUTRO código.
                # A Stake.com grava a aberta de props/XMulti com o UUID (`bet.id`) e a devolve
                # liquidada com o número do `iid`; sem isto a liquidada entra como linha nova e
                # a aberta fica `aberta` para sempre (o "atrasadas" do Gabriel). O par vem do
                # CRU guardado (`aliases_do_cru`), nunca de semelhança: é a casa dizendo que é a
                # mesma aposta. Uma linha por vez (`LIMIT 1`) e o mesmo guard NOT EXISTS da
                # Migração A — colisão aqui abortaria o lote inteiro.
                for alias in (aliases or {}).get(codigo, ()):
                    st_c = await conn.execute(
                        """
                        UPDATE bilhetes SET assinatura = $1, codigo_bilhete = $2
                         WHERE id = (SELECT id FROM bilhetes
                                      WHERE dono = $3 AND casa = $4 AND parceiro = $5
                                        AND lower(codigo_bilhete) = lower($6)
                                      ORDER BY id LIMIT 1)
                           AND NOT EXISTS (
                               SELECT 1 FROM bilhetes b2
                                WHERE b2.dono = $3 AND b2.casa = $4 AND b2.parceiro = $5
                                  AND (b2.assinatura = $1
                                       OR lower(b2.codigo_bilhete) = lower($2))
                           )
                        """,
                        sig, codigo, dono, row.get("casa", ""), row.get("parceiro", ""), alias,
                    )
                    if st_c.endswith(" 1"):
                        logger.info("upsert: %s adotou a linha do código %s (mesma aposta)",
                                    codigo, alias)
                        continue
                    # As duas linhas já existem: a aberta antiga sobra. Avisa, nunca apaga.
                    resta = await conn.fetchval(
                        """SELECT count(*) FROM bilhetes
                            WHERE dono = $1 AND casa = $2 AND parceiro = $3
                              AND lower(codigo_bilhete) = lower($4)
                              AND extraction_state = 'aberta'""",
                        dono, row.get("casa", ""), row.get("parceiro", ""), alias,
                    )
                    if resta:
                        alertas.append(
                            f"A aposta {codigo} já tem linha própria e sobrou outra ABERTA com o "
                            f"código {alias}, que é a mesma aposta antes de liquidar. Exclua a "
                            "aberta para não contar duas vezes."
                        )
                # Migração B: adota linha sem código que bate em data+aposta+stake+odd
                # (bets importadas via imagem antes do suporte a XLS). Mesmo guard
                # NOT EXISTS da Migração A: só adota se a assinatura de destino estiver
                # livre, evitando colisão não tratada que mataria o lote.
                #
                # A identidade da órfã é `chave_orfa` (odd NORMALIZADA — ver lá o porquê
                # e o caso que abriu a regra). Cada órfã é adotada UMA vez (`pop`): dois
                # bilhetes do lote com o mesmo data+aposta+stake+odd não podem
                # reivindicar a mesma linha antiga.
                candidatos = sem_cod_no_banco.get(chave_orfa(
                    row.get("casa"), row.get("parceiro"), row.get("data"),
                    row.get("aposta"), row.get("stake"), row.get("odd")))
                if candidatos:
                    await conn.execute(
                        """
                        UPDATE bilhetes SET assinatura = $1, codigo_bilhete = $2
                        WHERE id = $3 AND assinatura != $1
                          AND NOT EXISTS (
                              SELECT 1 FROM bilhetes b2
                              WHERE b2.dono = $4 AND b2.casa = $5
                                AND b2.parceiro = $6 AND b2.assinatura = $1
                          )
                        """,
                        sig, codigo, candidatos.pop(0), dono,
                        row.get("casa", ""), row.get("parceiro", ""),
                    )
                # Migração B' (s338): adota a linha cujo código foi lido de IMAGEM quando
                # o MESMO bilhete volta pela captura com o código verdadeiro. Sem isto o
                # código novo não bate com o código torto, a assinatura não colide, e o
                # bilhete entra de novo — foi como um bilhete da Blaze chegou a 5 linhas.
                #
                # Roda DEPOIS da Migração A (mesmo código, quando o OCR por acaso acertou)
                # e da B (linha sem código): as duas são certezas, esta é uma inferência.
                #
                # Duas travas que a Migração B não tem, porque aqui o candidato carrega um
                # código próprio e adotar errado REESCREVE a identidade de outro bilhete:
                #   · candidato ÚNICO — dois prints com o mesmo data+aposta+stake+odd não
                #     dizem qual é este bilhete. Ambíguo não vira chute (o reparo em massa
                #     é do `scripts/reparar_duplicatas_codigo_ocr.py`, com olho humano).
                #   · nada a fazer se a Migração B já adotou nesta linha, senão o mesmo
                #     bilhete puxaria duas linhas antigas para a mesma assinatura.
                elif ocr_no_banco:
                    cand_ocr = ocr_no_banco.get(chave_orfa(
                        row.get("casa"), row.get("parceiro"), row.get("data"),
                        row.get("aposta"), row.get("stake"), row.get("odd")))
                    if cand_ocr and len(cand_ocr) == 1:
                        await conn.execute(
                            """
                            UPDATE bilhetes
                               SET assinatura = $1, codigo_bilhete = $2, codigo_ocr = FALSE
                             WHERE id = $3 AND assinatura != $1
                               AND NOT EXISTS (
                                   SELECT 1 FROM bilhetes b2
                                   WHERE b2.dono = $4 AND b2.casa = $5
                                     AND b2.parceiro = $6 AND b2.assinatura = $1
                               )
                            """,
                            sig, codigo, cand_ocr.pop(0), dono,
                            row.get("casa", ""), row.get("parceiro", ""),
                        )

            # .upper() canoniza o código (W/L/V/HW/HL). Sem isso, um 'v'/'w' minúsculo
            # (extração/edição) não bate em _RESULTADOS_VALIDOS e o bilhete fica 'aberta'
            # — parece resolvido (badge/PL já upperam) mas conta como "aguardando resultado".
            resultado = row.get("resultado", "").strip().upper() or None
            # Sem odd (linha colapsada) → 'aberta': não entra no feed nem duplica em
            # silêncio até o operador completar a odd (ver estado_extracao).
            extraction_state = estado_extracao(resultado, row.get("odd"))
            # criado_em ancorado na hora de ENVIO (criado_base), com +i µs por linha para
            # manter a ordem interna do lote estritamente crescente — espelha o NOW()-por-
            # linha antigo. None → COALESCE cai no DEFAULT NOW() (sync/import/extensão).
            criado_em_val = criado_base + timedelta(microseconds=i) if criado_base else None
            # Rastro da Ficha (s423, A3): o que a linha tinha ANTES, para gravar em `correcoes`
            # o que o UPSERT mudar. Só na origem `ficha`, a única que reescreve a linha por robô
            # sem passar pela edição à mão (DEX 850e48f2: odd 6,05 → 2,48 sem rastro).
            antes_ficha = None
            if origem == _ORIGEM_FICHA:
                antes_ficha = await conn.fetchrow(
                    "SELECT id, casa, descricao, " + ", ".join(_RASTRO_FICHA) + " FROM bilhetes "
                    "WHERE dono = $1 AND casa = $2 AND parceiro = $3 AND assinatura = $4",
                    dono, row.get("casa", ""), row.get("parceiro", ""), sig)
            try:
                # SAVEPOINT (4.1): dentro da transação do lote, um erro de SQL aborta tudo o
                # que vem depois. A colisão do `except` abaixo é ESPERADA e tratada, então ela
                # desfaz só este INSERT, e o lote segue.
                async with conn.transaction():
                    rec = await conn.fetchrow(
                    """
                    INSERT INTO bilhetes
                        (dono, casa, parceiro, assinatura, codigo_bilhete, data, esporte, tipster,
                         aposta, descricao, stake, odd, resultado,
                         extraction_state, confianca, stake_usd, origem, criado_em,
                         sistema, sistema_linhas, codigo_ocr, aposta_em,
                         moeda, stake_orig, cotacao, stake_freebet)
                    VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,
                            COALESCE($18::timestamptz, NOW()), $19, $20, $21, $22,
                            $23, $24, $25, $26)
                    ON CONFLICT (dono, casa, parceiro, assinatura) DO UPDATE SET
                        -- preserva o tipster existente quando o lote vier sem tipster
                        -- (extração/sync sempre mandam ''); só sobrescreve com valor real
                        tipster          = COALESCE(NULLIF(EXCLUDED.tipster, ''), bilhetes.tipster),
                        codigo_bilhete   = COALESCE(bilhetes.codigo_bilhete, EXCLUDED.codigo_bilhete),
                        -- Aposta ABERTA (Betano etc.) sobe sem resultado e vira 'aberta'.
                        -- Quando FECHA, a re-extração (mesmo BetId → mesma assinatura) traz o
                        -- resultado e faz UPSERT: atualiza, nunca duplica. DUAS blindagens:
                        --  1) resultado VAZIO nunca sobrescreve um resultado já gravado
                        --     (uma re-leitura tardia da aba "Em aberto" não rebaixa a linha
                        --      já resolvida de volta p/ 'aberta').
                        --  2) só quando a linha ESTAVA 'aberta' e agora resolve é que os
                        --     campos financeiros (odd/data/stake) são refrescados com a
                        --     verdade da liquidação — vitória com boost passa a odd = Retorno
                        --     ÷ Stake, etc. Linha já resolvida fica intacta. A assinatura por
                        --     código não usa esses campos → o match não quebra.
                        --     EXCEÇÃO `origem = 'sync'` (ver _ORIGEM_AUTORITATIVA): fonte
                        --     determinística recalcula tudo do zero, então ela MANDA sempre.
                        resultado        = COALESCE(NULLIF(EXCLUDED.resultado, ''), bilhetes.resultado),
                        extraction_state = CASE
                            WHEN NULLIF(EXCLUDED.resultado, '') IS NULL
                                 AND NULLIF(bilhetes.resultado, '') IS NOT NULL
                            THEN bilhetes.extraction_state
                            ELSE EXCLUDED.extraction_state END,
                        -- RELIQUIDAÇÃO (s448): a casa trocou a CLASSE do resultado de
                        -- uma linha já resolvida (W ↔ L ↔ V). O resultado nunca foi
                        -- congelado, então ele já mudava; a odd não, e L → W ficaria
                        -- com a odd velha: o UPSERT meio-atualizado, lucro errado. A odd
                        -- anda JUNTO com a troca de classe, e só com ela (W → HW, mesma
                        -- classe, segue congelada: quem decide a meia é a odd da casa).
                        odd = CASE WHEN bilhetes.extraction_state = 'aberta'
                                        OR EXCLUDED.origem = 'sync'
                                        OR (CASE WHEN NULLIF(EXCLUDED.resultado, '') IN ('W','HW') THEN '+'
                                                 WHEN NULLIF(EXCLUDED.resultado, '') IN ('L','HL') THEN '-'
                                                 WHEN NULLIF(EXCLUDED.resultado, '') = 'V' THEN '0' END)
                                           IS DISTINCT FROM
                                           (CASE WHEN bilhetes.resultado IN ('W','HW') THEN '+'
                                                 WHEN bilhetes.resultado IN ('L','HL') THEN '-'
                                                 WHEN bilhetes.resultado = 'V' THEN '0' END)
                                           AND EXCLUDED.resultado IN ('W','HW','L','HL','V')
                                   THEN COALESCE(NULLIF(EXCLUDED.odd, ''), bilhetes.odd)
                                   ELSE bilhetes.odd END,
                        data = CASE WHEN bilhetes.extraction_state = 'aberta'
                                         OR EXCLUDED.origem = 'sync'
                                    THEN COALESCE(NULLIF(EXCLUDED.data, ''), bilhetes.data)
                                    ELSE bilhetes.data END,
                        stake = CASE WHEN bilhetes.extraction_state = 'aberta'
                                          OR EXCLUDED.origem = 'sync'
                                     THEN COALESCE(NULLIF(EXCLUDED.stake, ''), bilhetes.stake)
                                     ELSE bilhetes.stake END,
                        -- A ORIGEM da stake (moeda, valor na moeda, taxa) anda JUNTO com a
                        -- stake: troca EXATAMENTE quando a stake troca, inclusive para NULL
                        -- (conta que deixou de ser USDT grava stake em R$ e larga a origem
                        -- velha). Atualizar uma sem as outras deixaria `stake ≠ stake_orig ×
                        -- cotacao`, o UPSERT meio-atualizado da stake.
                        moeda = CASE WHEN (bilhetes.extraction_state = 'aberta'
                                           OR EXCLUDED.origem = 'sync')
                                          AND NULLIF(EXCLUDED.stake, '') IS NOT NULL
                                     THEN EXCLUDED.moeda ELSE bilhetes.moeda END,
                        stake_orig = CASE WHEN (bilhetes.extraction_state = 'aberta'
                                                OR EXCLUDED.origem = 'sync')
                                               AND NULLIF(EXCLUDED.stake, '') IS NOT NULL
                                          THEN EXCLUDED.stake_orig ELSE bilhetes.stake_orig END,
                        cotacao = CASE WHEN (bilhetes.extraction_state = 'aberta'
                                             OR EXCLUDED.origem = 'sync')
                                            AND NULLIF(EXCLUDED.stake, '') IS NOT NULL
                                       THEN EXCLUDED.cotacao ELSE bilhetes.cotacao END,
                        -- Classificação (esporte/aposta/descrição) NUNCA foi atualizada:
                        -- só entrava no INSERT. Com fonte determinística isso trava a
                        -- correção do classificador fora do banco — foi o que segurou 40
                        -- linhas mal classificadas. Fora do `sync`, segue intocada (a IA
                        -- relê com ruído e o operador edita na grade).
                        -- EXCEÇÃO "REVISAR" (s460, Feca 18/11/2026): o marcador de "não soube
                        -- ler" não é dado, então a leitura que sai SEM ele substitui os três
                        -- campos juntos (ver `_troca_revisar`).
                        esporte = CASE WHEN EXCLUDED.origem = 'sync' OR __TROCA_REVISAR__
                                       THEN COALESCE(NULLIF(EXCLUDED.esporte, ''), bilhetes.esporte)
                                       ELSE bilhetes.esporte END,
                        aposta = CASE WHEN EXCLUDED.origem = 'sync' OR __TROCA_REVISAR__
                                      THEN COALESCE(NULLIF(EXCLUDED.aposta, ''), bilhetes.aposta)
                                      ELSE bilhetes.aposta END,
                        descricao = CASE WHEN EXCLUDED.origem = 'sync' OR __TROCA_REVISAR__
                                         THEN COALESCE(NULLIF(EXCLUDED.descricao, ''), bilhetes.descricao)
                                         ELSE bilhetes.descricao END,
                        -- backfill do USD em re-sync; nunca apaga um valor já gravado
                        stake_usd        = COALESCE(EXCLUDED.stake_usd, bilhetes.stake_usd),
                        -- Estrutura do sistema: IMUTÁVEL (um `3 x Duplas` nunca vira outra
                        -- coisa), então só PREENCHE — nunca sobrescreve nem apaga. É o que
                        -- faz a re-captura de bilhete ANTIGO virar backfill de graça, sem
                        -- tocar em nada de financeiro nem violar o congelamento (s265).
                        sistema          = COALESCE(bilhetes.sistema, EXCLUDED.sistema),
                        sistema_linhas   = COALESCE(bilhetes.sistema_linhas, EXCLUDED.sistema_linhas),
                        -- Procedência do código: só continua "lido de imagem" enquanto as
                        -- DUAS pontas forem imagem. Um AND, e não um COALESCE, porque isto
                        -- é confiança: basta uma leitura confiável para o código deixar de
                        -- ser suspeito, e nenhuma leitura de print o rebaixa de volta.
                        codigo_ocr       = bilhetes.codigo_ocr AND EXCLUDED.codigo_ocr,
                        -- Carimbo de colocação: IMUTÁVEL (o instante em que a aposta foi
                        -- feita não muda), então só PREENCHE. Assim a recaptura de um
                        -- bilhete antigo faz backfill de graça, inclusive em linha já
                        -- resolvida, sem violar o congelamento da extração por IA — o
                        -- mesmo desenho de `sistema`/`sistema_linhas`.
                        aposta_em        = COALESCE(bilhetes.aposta_em, EXCLUDED.aposta_em),
                        -- Freebet (s392): a parte da casa não muda depois de feita a aposta,
                        -- então só PREENCHE, como o carimbo — e vale em linha resolvida.
                        stake_freebet    = COALESCE(bilhetes.stake_freebet, EXCLUDED.stake_freebet),
                        atualizado_em    = NOW(),
                        -- s459: a leitura CHEGOU (prova da barreira; ver database.py)
                        lido_em          = NOW()
                    RETURNING id, (xmax = 0) AS was_inserted, odd, stake, moeda, cotacao
                    """.replace("__TROCA_REVISAR__", _TROCA_REVISAR_UPSERT),
                    dono, row.get("casa", ""), row.get("parceiro", ""), sig,
                    codigo or None,
                    row.get("data"), row.get("esporte"), row.get("tipster"),
                    row.get("aposta"), row.get("descricao"),
                    row.get("stake"), row.get("odd"), resultado,
                    extraction_state, confianca, row.get("stake_usd"), origem,
                    criado_em_val,
                    row.get("sistema") or None, row.get("sistema_linhas"),
                    bool(codigo) and codigo_ocr,
                    (carimbos or {}).get(codigo) if codigo else None,
                    row.get("moeda"), _dec(row.get("stake_orig")), _dec(row.get("cotacao")),
                    _freebet_da_linha(row, codigo, freebets),
                )
            except asyncpg.UniqueViolationError:
                # Defesa: o ON CONFLICT acima absorve a colisão na quase totalidade dos
                # casos, mas uma corrida entre dois /salvar do mesmo lote (ex.: reenvio
                # durante a extração lenta) pode deixar escapar um unique_violation. Sem
                # este fallback, UMA linha repetida abortaria o lote inteiro ("0 exportadas").
                # Aqui aplicamos manualmente o mesmo UPDATE que o ON CONFLICT faria e
                # seguimos o loop, contando a linha como atualizada.
                rec = await conn.fetchrow(
                    """
                    UPDATE bilhetes SET
                        tipster          = COALESCE(NULLIF($5, ''), tipster),
                        codigo_bilhete   = COALESCE(codigo_bilhete, $6),
                        -- mesmas 2 blindagens do ON CONFLICT acima (aberta→resolvida):
                        resultado        = COALESCE(NULLIF($7, ''), resultado),
                        extraction_state = CASE
                            WHEN NULLIF($7, '') IS NULL AND NULLIF(resultado, '') IS NOT NULL
                            THEN extraction_state ELSE $8 END,
                        odd   = CASE WHEN extraction_state = 'aberta' OR $12 = 'sync'
                                     THEN COALESCE(NULLIF($9,  ''), odd)   ELSE odd   END,
                        data  = CASE WHEN extraction_state = 'aberta' OR $12 = 'sync'
                                     THEN COALESCE(NULLIF($10, ''), data)  ELSE data  END,
                        stake = CASE WHEN extraction_state = 'aberta' OR $12 = 'sync'
                                     THEN COALESCE(NULLIF($11, ''), stake) ELSE stake END,
                        -- origem da stake anda junto com ela (espelha o ON CONFLICT)
                        moeda = CASE WHEN (extraction_state = 'aberta' OR $12 = 'sync')
                                          AND NULLIF($11, '') IS NOT NULL
                                     THEN $20 ELSE moeda END,
                        stake_orig = CASE WHEN (extraction_state = 'aberta' OR $12 = 'sync')
                                               AND NULLIF($11, '') IS NOT NULL
                                          THEN $21 ELSE stake_orig END,
                        cotacao = CASE WHEN (extraction_state = 'aberta' OR $12 = 'sync')
                                            AND NULLIF($11, '') IS NOT NULL
                                       THEN $22 ELSE cotacao END,
                        esporte   = CASE WHEN $12 = 'sync' OR __TROCA_REVISAR__
                                         THEN COALESCE(NULLIF($13, ''), esporte)   ELSE esporte   END,
                        aposta    = CASE WHEN $12 = 'sync' OR __TROCA_REVISAR__
                                         THEN COALESCE(NULLIF($14, ''), aposta)    ELSE aposta    END,
                        descricao = CASE WHEN $12 = 'sync' OR __TROCA_REVISAR__
                                         THEN COALESCE(NULLIF($15, ''), descricao) ELSE descricao END,
                        -- estrutura imutável: só preenche (espelha o ON CONFLICT acima)
                        sistema          = COALESCE(sistema, $16),
                        sistema_linhas   = COALESCE(sistema_linhas, $17),
                        -- espelha o ON CONFLICT: confiança só desce, nunca sobe
                        codigo_ocr       = codigo_ocr AND $18,
                        -- carimbo de colocação: imutável, só preenche (espelha o ON CONFLICT)
                        aposta_em        = COALESCE(aposta_em, $19),
                        -- freebet: só preenche (espelha o ON CONFLICT)
                        stake_freebet    = COALESCE(stake_freebet, $23),
                        atualizado_em    = NOW(),
                        lido_em          = NOW()
                    WHERE dono = $1 AND casa = $2 AND parceiro = $3 AND assinatura = $4
                    RETURNING id, FALSE AS was_inserted, odd, stake, moeda, cotacao
                    """.replace("__TROCA_REVISAR__", _TROCA_REVISAR_FALLBACK),
                    dono, row.get("casa", ""), row.get("parceiro", ""), sig,
                    row.get("tipster"), codigo or None, resultado, extraction_state,
                    row.get("odd"), row.get("data"), row.get("stake"), origem,
                    row.get("esporte"), row.get("aposta"), row.get("descricao"),
                    row.get("sistema") or None, row.get("sistema_linhas"),
                    bool(codigo) and codigo_ocr,
                    (carimbos or {}).get(codigo) if codigo else None,
                    row.get("moeda"), _dec(row.get("stake_orig")), _dec(row.get("cotacao")),
                    _freebet_da_linha(row, codigo, freebets),
                )
            if rec:
                db_id = rec["id"]
                ids.append(db_id)
                id_per_row.append(db_id)
                if rec["was_inserted"]:
                    inseridos += 1
                    if chave_cod in excluidas_tela:
                        await conn.execute(
                            "UPDATE bilhetes SET voltou_excluida = NOW() WHERE id = $1", db_id)
                        voltaram += 1
                    # Aposta que NASCE aberta e cuja captura é anterior a uma Caixa já
                    # ligada: candidata a ter ficado de fora do `abertas_corte` pela
                    # corrida descrita em `_caixa_adotar_abertas_tardias`.
                    if extraction_state == "aberta" and _num(row.get("stake")) > 0:
                        abertas_tardias.append((
                            row.get("casa", ""), row.get("parceiro", ""),
                            {"id": db_id, "stake": row.get("stake"), "resultado": "",
                             "data": row.get("data"), "criado_em": criado_em_val},
                        ))
                else:
                    atualizados += 1
                    if antes_ficha is not None and antes_ficha["id"] == db_id:
                        await _rastro_ficha(conn, dono, antes_ficha, rec)
            else:
                id_per_row.append(None)

        await _caixa_adotar_abertas_tardias(conn, dono, abertas_tardias)

    if voltaram:
        alertas.append(
            f"{voltaram} aposta(s) que você tinha excluído voltaram pela captura. Estão "
            "marcadas em amarelo na lista: mantenha ou exclua de vez.")
    if bloqueadas:
        logger.info("upsert: %d aposta(s) excluídas de vez não gravadas · %s", bloqueadas, dono)

    # Monta mapa duplicatas: str(db_id) → [occurrence, total]
    duplicatas: dict[str, list[int]] = {}
    for row_idx, (occ, total) in dup_row_info.items():
        db_id = id_per_row[row_idx] if row_idx < len(id_per_row) else None
        if db_id is not None:
            duplicatas[str(db_id)] = [occ, total]

    return inseridos, atualizados, ids, alertas, duplicatas


# Colunas capturadas na exclusão e re-inseridas na restauração (undo). Preservam a
# identidade exata do bilhete — sobretudo `assinatura`, para não re-rodar a dedup.
_COLS_RESTAURAR = (
    "casa", "parceiro", "assinatura", "codigo_bilhete", "data", "esporte", "tipster",
    "aposta", "descricao", "stake", "odd", "resultado", "extraction_state",
    "confianca", "stake_usd", "origem", "moeda", "stake_orig", "cotacao",
    # s392: a freebet também volta no undo — sem ela, excluir e desfazer apagaria a marca.
    "stake_freebet",
)


# Fase 7 (s438; Feca, 01/11/2026): TODA exclusão de aposta passa pela lixeira. A tela de
# Extração ("Excluir N selecionadas", "Desfazer análise", a lixeira da linha) apagava de vez:
# em 31/10 a Shuffle inteira do Gabriel sumiu assim, e a prova do que estava errado nela (a
# Caixa de 17/10 tinha divergido US$ 556) sumiu junto. Sem lixeira, o aviso "sem linha" da D39
# também não distingue a aposta apagada de propósito da que se perdeu.
# Gate: `tests/test_lixeira_sempre.py` (nenhum `DELETE FROM bilhetes` no app fora daqui, do
# `excluir_bilhetes_lote` e do `excluir_parceiro`, que guarda na `lixeira_contas`).
MOTIVOS_EXCLUSAO = {
    "selecionadas": "exclusão pela tela de Extração (selecionadas)",
    "desfazer_analise": "desfazer análise (tela de Extração)",
    "uma": "exclusão de uma aposta pela tela",
}


# Expurgo da lixeira de apostas (Feca, 01/11/2026): 90 dias, não os 7 da lixeira de contas. O
# caso do Gabriel mostra que a prova pode ser pedida semanas depois (a Caixa divergiu em 17/10, a
# exclusão foi em 31/10). Preguiçoso, sem cron: a cada exclusão, o que DAQUELE dono passou do prazo
# sai (o índice `lixeira_bilhetes_dono_excluido` cobre a consulta).
LIXEIRA_BILHETES_DIAS = 90


async def _expurgar_lixeira(conn, dono: str) -> None:
    await conn.execute(
        "DELETE FROM lixeira_bilhetes WHERE dono = $1 "
        "AND excluido_em < NOW() - make_interval(days => $2)", dono, LIXEIRA_BILHETES_DIAS)


async def _mover_para_lixeira(conn, where: str, params: list, motivo: str,
                              mantido_id: int | None = None,
                              snapshot: bool = False) -> list[dict]:
    """Apaga de `bilhetes` (alias `b`) o que `where` casa e GUARDA cada linha na
    `lixeira_bilhetes`, numa instrução só (snapshot e DELETE são a mesma operação; CLAUDE.md,
    "Excluir dado"). Devolve as colunas de `_COLS_RESTAURAR` de cada linha e o `lixeira_id`
    dela, para o "Desfazer" tirar da lixeira o que voltou.

    Também a usam os scripts (`scripts/_lixeira.py`, Fase 7): `mantido_id` = a linha que ficou no
    lugar (reparo de duplicata); `snapshot=True` devolve a linha inteira em `bilhete` (JSONB como
    texto), para o script gravar o backup em arquivo. O expurgo de `LIXEIRA_BILHETES_DIAS` roda
    antes, para cada dono das linhas que vão sair."""
    n = len(params)
    cols = ", ".join(f"sai.{c}" for c in _COLS_RESTAURAR)
    extra = ", to_jsonb(sai.*)::text AS bilhete" if snapshot else ""
    for dono in await conn.fetch(f"SELECT DISTINCT b.dono FROM bilhetes b WHERE {where}",
                                 *params):
        await _expurgar_lixeira(conn, dono["dono"])
    recs = await conn.fetch(
        f"""WITH sai AS (DELETE FROM bilhetes b WHERE {where} RETURNING b.*),
                 lix AS (INSERT INTO lixeira_bilhetes (dono, motivo, mantido_id, bilhete)
                         SELECT sai.dono, ${n + 1}, ${n + 2}::int, to_jsonb(sai.*) FROM sai
                         RETURNING id, (bilhete->>'id')::bigint AS bid)
            SELECT {cols}{extra}, lix.id AS lixeira_id
              FROM sai JOIN lix ON lix.bid = sai.id""",
        *params, motivo, mantido_id,
    )
    return [dict(r) for r in recs]


async def absorver_consolidadas(dono: str, casa_key: str, parceiro: str,
                                mapa: dict[str, list[str]]) -> int:
    """Tira da base as linhas que um bilhete JUNTADO substitui (s445, Cloudbet).

    A casa junta N apostas da mesma sub-posição num card só, e a captura passou a gravar uma
    linha por sub-posição (código = `betLegIdentifier`). Antes, cada aposta virava uma linha com
    o `uuid` dela. `mapa` = {código novo: [uuids que ele substitui]}, que o adaptador da família
    tira do CRU (`absorvidos`): nunca de texto da IA.

    Por código novo, numa transação: só age se a linha NOVA já existe na mesma conta (sem ela,
    tirar as velhas sumiria com o dinheiro até a próxima captura), compara código por IGUALDADE
    exata e nunca toca no próprio código novo. As velhas vão para a `lixeira_bilhetes`. Antes de
    sair, a linha nova herda o tipster quando todas as velhas tinham o MESMO e ela não tem
    nenhum, e o `abertas_corte` da Caixa troca os ids velhos pelo novo (o stake dessas apostas
    saiu antes do corte e continua tendo de voltar). Devolve quantas linhas saíram."""
    if not mapa or not dono or not casa_key:
        return 0
    import casa_chave as _cc
    chave = _cc.chave(casa_key)
    pool = await get_pool()
    total = 0
    async with pool.acquire() as conn:
        for novo, velhos in mapa.items():
            velhos = sorted({str(v) for v in velhos if v and str(v) != novo})
            if not novo or not velhos:
                continue
            async with conn.transaction():
                base = (f"b.dono = $1 AND {_cc.sql('b.casa')} = $2 "
                        "AND COALESCE(b.parceiro, '') = $3")
                alvo = await conn.fetchrow(
                    f"SELECT b.id, COALESCE(b.tipster, '') AS tipster FROM bilhetes b "
                    f"WHERE {base} AND b.codigo_bilhete = $4 ORDER BY b.id LIMIT 1",
                    dono, chave, parceiro or "", novo)
                if not alvo:
                    continue
                antigas = await conn.fetch(
                    f"SELECT b.id, COALESCE(b.tipster, '') AS tipster FROM bilhetes b "
                    f"WHERE {base} AND b.codigo_bilhete = ANY($4::text[])",
                    dono, chave, parceiro or "", velhos)
                if not antigas:
                    continue
                ids = [r["id"] for r in antigas]
                tipsters = {r["tipster"] for r in antigas}
                if not alvo["tipster"] and len(tipsters) == 1 and next(iter(tipsters)):
                    await conn.execute("UPDATE bilhetes SET tipster = $1 WHERE id = $2",
                                       next(iter(tipsters)), alvo["id"])
                # s459 (ESCALA A8): troca os ids velhos pelo novo NUM comando só, sobre o
                # valor que está na linha no momento do UPDATE (ler e regravar em dois passos
                # perdia a adoção que outro `/salvar` fizesse no meio).
                await conn.execute(
                    "UPDATE caixa_mov SET abertas_corte = (SELECT array_agg(DISTINCT x ORDER BY x) "
                    "FROM unnest(ARRAY(SELECT y FROM unnest(abertas_corte) y "
                    "WHERE y <> ALL($2::int[])) || ARRAY[$3::int]) x) "
                    "WHERE dono = $1 AND abertas_corte && $2::int[]",
                    dono, ids, alvo["id"])
                sairam = await _mover_para_lixeira(
                    conn, "b.id = ANY($1) AND b.dono = $2", [ids, dono],
                    f"Juntadas no bilhete {novo} (mesma posição da casa, {len(ids)} aposta(s))",
                    mantido_id=alvo["id"])
                total += len(sairam)
                logger.info("absorver: %s %s/%s · %d linha(s) juntadas em %s", dono, chave,
                            parceiro, len(sairam), novo)
    return total


# ── Aposta EXCLUÍDA que volta pela captura (s460, Feca 18/11/2026) ───────────────────────
# Só a exclusão feita pelo USUÁRIO na tela marca a volta: os motivos de `MOTIVOS_EXCLUSAO` e o
# da exclusão em massa começam por "exclusão" ou "desfazer análise". Os automáticos (Juntadas,
# reparo de duplicata por script) tiram a linha porque ela está repetida; a volta deles não é
# a aposta que o usuário quis tirar.
_MOTIVO_DO_USUARIO = "(l.motivo LIKE 'exclusão%' OR l.motivo LIKE 'desfazer análise%')"
MOTIVO_DE_VEZ = "excluída de vez pela tela (voltou pela captura)"


async def _excluidas_do_lote(conn, dono: str, rows: list[dict]) -> tuple[set, set]:
    """(excluídas de vez, excluídas pela tela e na lixeira), por (chave da casa, código)."""
    codigos = sorted({(r.get("codigo_bilhete") or "").strip() for r in rows} - {""})
    if not codigos:
        return set(), set()
    de_vez = {(r["casa"], r["codigo"]) for r in await conn.fetch(
        "SELECT casa, codigo FROM exclusao_confirmada WHERE dono = $1 AND codigo = ANY($2::text[])",
        dono, codigos)}
    casa_sql = _cc.sql("(l.bilhete->>'casa')")
    tela = {(r["casa"], r["codigo"]) for r in await conn.fetch(
        f"SELECT DISTINCT {casa_sql} AS casa, "
        "l.bilhete->>'codigo_bilhete' AS codigo FROM lixeira_bilhetes l "
        f"WHERE l.dono = $1 AND l.bilhete->>'codigo_bilhete' = ANY($2::text[]) "
        f"AND {_MOTIVO_DO_USUARIO}", dono, codigos)}
    return de_vez, tela


def _escopo_voltaram(ids, dono, casa, parceiro) -> tuple[str, list]:
    """WHERE (alias `b`) das linhas marcadas: as `ids` dadas, ou todas da conta."""
    if ids:
        return ("b.id = ANY($1::int[]) AND b.dono = $2 AND b.voltou_excluida IS NOT NULL",
                [sorted({int(i) for i in ids}), dono])
    return ("b.dono = $1 AND b.casa = $2 AND b.parceiro = $3 AND b.voltou_excluida IS NOT NULL",
            [dono, casa or "", parceiro or ""])


async def manter_voltaram(ids, dono: str, casa: str | None = None,
                          parceiro: str | None = None) -> int:
    """"Manter": tira a marca. Devolve quantas linhas mudaram (só as do dono)."""
    where, params = _escopo_voltaram(ids, dono, casa, parceiro)
    pool = await get_pool()
    async with pool.acquire() as conn:
        st = await conn.execute(
            f"UPDATE bilhetes b SET voltou_excluida = NULL WHERE {where}", *params)
    return int(st.split()[-1])


async def excluir_de_vez(ids, dono: str, casa: str | None = None,
                         parceiro: str | None = None) -> dict:
    """"Excluir de vez": grava o bloqueio (dono, chave da casa, código) e MOVE a linha para a
    lixeira, numa transação. Só linha marcada e com código: sem código não há o que bloquear,
    e a linha nunca marcada já tem o "Excluir" de sempre."""
    where, params = _escopo_voltaram(ids, dono, casa, parceiro)
    where += " AND COALESCE(btrim(b.codigo_bilhete), '') <> ''"
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                f"""INSERT INTO exclusao_confirmada
                        (dono, casa, codigo, casa_nome, parceiro, descricao, data)
                    SELECT b.dono, {_cc.sql('b.casa')}, btrim(b.codigo_bilhete), b.casa,
                           b.parceiro, b.descricao, b.data
                      FROM bilhetes b WHERE {where}
                    ON CONFLICT (dono, casa, codigo) DO NOTHING""", *params)
            sairam = await _mover_para_lixeira(conn, where, params, MOTIVO_DE_VEZ)
    logger.info("excluir de vez: dono=%s · %d aposta(s)", dono, len(sairam))
    return {"excluidas": len(sairam)}


async def listar_excluidas_de_vez(dono: str) -> list[dict]:
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT casa, codigo, casa_nome, parceiro, descricao, data, excluido_em "
            "FROM exclusao_confirmada WHERE dono = $1 ORDER BY excluido_em DESC, codigo", dono)
    return [dict(r) for r in rows]


async def liberar_excluidas_de_vez(chaves: list, dono: str) -> int:
    """Desfaz o bloqueio. A aposta volta na próxima captura (sem marca: a exclusão dela agora
    tem o motivo de "de vez", que não é o da tela)."""
    pares = [(str(c[0]), str(c[1])) for c in chaves or [] if len(c) == 2]
    if not pares:
        return 0
    pool = await get_pool()
    async with pool.acquire() as conn:
        st = await conn.execute(
            "DELETE FROM exclusao_confirmada WHERE dono = $1 AND (casa, codigo) IN "
            "(SELECT * FROM unnest($2::text[], $3::text[]))",
            dono, [p[0] for p in pares], [p[1] for p in pares])
    return int(st.split()[-1])


async def codigos_excluidos_de_vez(codigos: list[str], dono: str, casa: str | None) -> set[str]:
    """Para o pré-dedup do /extrair: os códigos deste lote que o dono excluiu de vez nesta
    casa. Falha na leitura não esconde nada (o UPSERT segura do mesmo jeito)."""
    codigos = [c for c in (codigos or []) if c]
    if not codigos or not casa:
        return set()
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT codigo FROM exclusao_confirmada WHERE dono = $1 AND casa = $2 "
                "AND codigo = ANY($3::text[])", dono, _cc.chave(casa), codigos)
        return {r["codigo"] for r in rows}
    except Exception:  # noqa: BLE001
        logger.warning("excluídas de vez: leitura falhou (segue sem pular)", exc_info=True)
        return set()


async def deletar_bilhetes(ids: list[int], dono: str, motivo: str = "") -> list[dict]:
    """Exclui os bilhetes pela tela de Extração: MOVE para a `lixeira_bilhetes` (Fase 7) e
    RETORNA as linhas (com `lixeira_id`) para o "Desfazer" do toast. `motivo` = uma chave de
    `MOTIVOS_EXCLUSAO`; o texto é do servidor, nunca do cliente."""
    pool = await get_pool()
    texto = MOTIVOS_EXCLUSAO.get(motivo, MOTIVOS_EXCLUSAO["selecionadas"])
    async with pool.acquire() as conn:
        return await _mover_para_lixeira(conn, "b.id = ANY($1) AND b.dono = $2",
                                         [ids, dono], f"{texto} ({len(ids)})")


async def excluir_bilhetes_lote(ids: list[int], dono: str, confirmar: int) -> dict:
    """Exclusão em massa pela tela (Base Completa / Em Aberto). MOVE para `lixeira_bilhetes`.

    Irmã do `deletar_bilhetes`, mas com outra régua, porque o tamanho muda a natureza: o
    `deletar_bilhetes` apaga de vez e confia no toast de "Desfazer" da Extração, que segura
    as linhas no navegador por 7 s. Aqui a seleção chega a dezenas de milhares de linhas
    (um clique no "selecionar todas") e não existe toast — então o que sai vai inteiro para
    a lixeira, e voltar é decisão humana, por script.

    Duas travas, as mesmas do `excluir_parceiro`:
      · `confirmar` tem de ser o número de apostas selecionadas. A UI só libera o botão
        quando ele é digitado, mas a rota é destrutiva e não pode depender só do cliente.
      · Snapshot e DELETE são UMA instrução (`WITH sai AS (DELETE … RETURNING to_jsonb)`):
        ler antes e apagar depois abriria janela para uma lixeira que não corresponde ao
        que saiu.

    O escopo é o `dono` da sessão: id de outro dono não casa no WHERE e volta em
    `ignorados` (contagem é dado — quem chama compara com o que mandou)."""
    alvo = sorted({int(i) for i in (ids or [])})
    if not alvo:
        return {"ok": False, "motivo": "Nenhuma aposta selecionada."}
    if confirmar != len(alvo):
        return {"ok": False, "motivo": "O número digitado não confere com o de apostas selecionadas."}
    motivo = f"exclusão em massa pela tela ({len(alvo)} selecionadas)"
    pool = await get_pool()
    async with pool.acquire() as conn:
        await _expurgar_lixeira(conn, dono)          # 90 dias (s438), como `_mover_para_lixeira`
        st = await conn.execute(
            """WITH sai AS (
                   DELETE FROM bilhetes b WHERE b.id = ANY($1) AND b.dono = $2
                   RETURNING b.dono, to_jsonb(b.*) AS linha)
               INSERT INTO lixeira_bilhetes (dono, motivo, mantido_id, bilhete)
               SELECT dono, $3, NULL, linha FROM sai""",
            alvo, dono, motivo,
        )
    n = int(st.split()[-1])                  # "INSERT 0 n"
    logger.info("exclusão em massa: dono=%s selecionadas=%d movidas=%d", dono, len(alvo), n)
    return {"ok": True, "excluidos": n, "ignorados": len(alvo) - n, "total": len(alvo)}


async def restaurar_bilhetes(linhas: list[dict], dono: str) -> int:
    """Re-insere bilhetes apagados (undo). Idempotente: se a linha ainda existir
    (ou colidir na unique), o ON CONFLICT DO NOTHING a ignora. `dono` vem da sessão.
    Fase 7: a linha que VOLTOU sai da lixeira (`lixeira_id`, do mesmo dono e da mesma
    assinatura); a que colidiu fica lá, porque o dado novo mandou e a cópia ainda vale."""
    if not linhas:
        return 0
    pool = await get_pool()
    restaurados = 0
    async with pool.acquire() as conn:
        for l in linhas:
            rec = await conn.fetchrow(
                """
                INSERT INTO bilhetes
                    (dono, casa, parceiro, assinatura, codigo_bilhete, data, esporte, tipster,
                     aposta, descricao, stake, odd, resultado, extraction_state, confianca,
                     stake_usd, origem, moeda, stake_orig, cotacao, stake_freebet)
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,
                        $18,$19,$20,$21)
                ON CONFLICT (dono, casa, parceiro, assinatura) DO NOTHING
                RETURNING id
                """,
                dono, l.get("casa", ""), l.get("parceiro", ""), l.get("assinatura"),
                l.get("codigo_bilhete"), l.get("data"), l.get("esporte"), l.get("tipster"),
                l.get("aposta"), l.get("descricao"), l.get("stake"), l.get("odd"),
                l.get("resultado"), l.get("extraction_state") or "aberta",
                l.get("confianca"), l.get("stake_usd"), l.get("origem") or "restauracao",
                l.get("moeda"), _dec(l.get("stake_orig")), _dec(l.get("cotacao")),
                _dec(l.get("stake_freebet")),
            )
            if rec:
                restaurados += 1
                lix = l.get("lixeira_id")
                if lix is not None:
                    await conn.execute(
                        "DELETE FROM lixeira_bilhetes WHERE id = $1 AND dono = $2 "
                        "AND bilhete->>'assinatura' IS NOT DISTINCT FROM $3",
                        int(lix), dono, l.get("assinatura"))
    return restaurados


async def auto_arquivar(casa: str, parceiro: str, batch_size: int, dono: str) -> int:
    """Arquiva apostas antigas, mantendo max(batch_size, 40) mais recentes visíveis.

    Retorna o número de apostas arquivadas nesta chamada.
    """
    keep = max(batch_size, 40)
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            """
            WITH ranked AS (
                SELECT id,
                       ROW_NUMBER() OVER (ORDER BY criado_em DESC) AS rn
                FROM bilhetes
                WHERE casa = $1 AND parceiro = $2 AND dono = $4
            )
            UPDATE bilhetes
            SET archived = CASE WHEN ranked.rn > $3 THEN TRUE ELSE FALSE END
            FROM ranked
            WHERE bilhetes.id = ranked.id
              AND bilhetes.archived != (ranked.rn > $3)
            """,
            casa, parceiro, keep, dono,
        )
    updated = int(result.split()[-1])
    return updated


async def contar_arquivados(casa: str, parceiro: str, dono: str) -> int:
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT COUNT(*) FROM bilhetes WHERE casa = $1 AND parceiro = $2 AND dono = $3 AND archived = TRUE",
            casa, parceiro, dono,
        )
    return row[0]


async def contar_incompletos(dono: str) -> list[dict]:
    """Conta, por casa+parceiro, bilhetes 'incompletos': sem tipster (azul na sidebar)
    e abertos/sem resultado (âmbar). Inclui arquivados — a pendência existe
    independentemente de o bilhete estar visível na grade. Só retorna grupos com
    pelo menos uma pendência (mantém o payload pequeno).

    Desde a s262 estes dois números NÃO são só informativos: cada um vira um badge
    clicável que FILTRA a grade da Extração. Por isso o predicado tem de ser
    literalmente o mesmo dos dois lados, senão o badge diz 7 e a lista mostra 5 —
    'sem tipster' reusa `_PENDENCIAS_SQL` (que é o que `/bilhetes?pendencia=`
    aplica) e 'abertas' é `extraction_state = 'aberta'` (o que `?extraction_state=`
    aplica). O `btrim` importa: tipster com espaço em branco só, sem ele, entrava
    numa contagem e ficava fora da outra."""
    sem_tip = _PENDENCIAS_SQL["sem_tipster"]
    voltou = _PENDENCIAS_SQL["voltou"]          # s460: o mesmo predicado do filtro da grade
    sugerido = _PENDENCIAS_SQL["sugerido"]      # s488: idem, pílula "Sugeridos"
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT casa, parceiro,
                       COUNT(*) FILTER (WHERE {sem_tip})                  AS sem_tipster,
                       COUNT(*) FILTER (WHERE extraction_state = 'aberta') AS abertas,
                       COUNT(*) FILTER (WHERE {voltou})                   AS voltaram,
                       COUNT(*) FILTER (WHERE {sugerido})                 AS sugeridos
                FROM bilhetes
                WHERE dono = $1
                GROUP BY casa, parceiro
                HAVING COUNT(*) FILTER (WHERE {sem_tip}) > 0
                    OR COUNT(*) FILTER (WHERE extraction_state = 'aberta') > 0
                    OR COUNT(*) FILTER (WHERE {voltou}) > 0
                    OR COUNT(*) FILTER (WHERE {sugerido}) > 0""",
            dono,
        )
    return [dict(r) for r in rows]


# ── Pendências da grade (ponte "aviso do RAIO-X → linha na tela") ─────────────
# O rail conta os problemas do LOTE (`analisar_extracao`), mas quem precisa corrigir
# procura a LINHA — e numa conta paginada de 110 bilhetes achar 4 células vazias é
# caça manual (feedback de usuário, s258: "ficou complicado de achá-las"). Estes
# predicados são a mesma pergunta feita ao banco, para o chip filtrar a conta INTEIRA
# (todas as páginas), não só a que está carregada.
#
# Espelham `analisar_extracao`: lá a régua é `_num(...) > 0` e `_aposta_incerta`.
# Vazio-ou-zero por regex (nunca cast para numeric): `stake` vem em pt-BR com ponto de
# milhar ("1.914,56") e um `::numeric` estouraria a query inteira com erro de sintaxe
# numa linha só. Regex não levanta exceção — no pior caso classifica errado 1 linha.
_PENDENCIAS_SQL = {
    "sem_odd":     "(odd IS NULL OR btrim(odd) = '' OR btrim(odd) ~ '^0+([.,]0+)?$')",
    "sem_stake":   "(stake IS NULL OR btrim(stake) = '' OR btrim(stake) ~ '^0+([.,]0+)?$')",
    # Categoria a confirmar: vazia, 'Outros…' ou marcada com ⚠ pela IA (= `_aposta_incerta`).
    "categoria":   "(aposta IS NULL OR btrim(aposta) = '' OR aposta ILIKE 'outros%' OR aposta LIKE '%⚠%')",
    "sem_tipster": "(tipster IS NULL OR btrim(tipster) = '')",
    # s460: excluída pelo usuário que a captura trouxe de volta (pílula amarela da grade).
    "voltou":      "(voltou_excluida IS NOT NULL)",
    # s488: tipster posto pelo Sharpen nos últimos 7 dias. A janela é o que faz a pílula se
    # esvaziar sozinha: sem ela, mostraria para sempre tudo o que já foi sugerido na conta.
    "sugerido":    "(origem_tipster = 'sugerido' AND btrim(COALESCE(tipster, '')) <> '' "
                   "AND sugestao_em > NOW() - INTERVAL '7 days')",
}


def _filtros_bilhetes(dono, casa, parceiro, extraction_state, archived, pendencia=None):
    """Monta a cláusula WHERE compartilhada entre a listagem e a contagem."""
    filters, params = [], []
    for col, val in [("dono", dono), ("casa", casa), ("parceiro", parceiro),
                     ("extraction_state", extraction_state)]:
        if val is not None:
            params.append(val)
            filters.append(f"{col} = ${len(params)}")
    if archived == "false":
        filters.append("archived = FALSE")
    elif archived == "true":
        filters.append("archived = TRUE")
    # "all" → sem filtro
    # Pendência só entra pelo dicionário (nome desconhecido é ignorado, nunca
    # interpolado): o SQL é constante, o valor do usuário nunca vira fragmento.
    if pendencia and pendencia in _PENDENCIAS_SQL:
        filters.append(_PENDENCIAS_SQL[pendencia])
    where = ("WHERE " + " AND ".join(filters)) if filters else ""
    return where, params


async def contar_pendencias(dono: str, casa: str | None = None,
                            parceiro: str | None = None,
                            archived: str = "all") -> dict:
    """Contadores dos chips de pendência de uma conta: quantos bilhetes estão sem
    odd, sem stake, com categoria a confirmar e sem tipster. `archived='all'` por
    padrão porque é o que a grade da Extração mostra — o chip tem de bater com o
    que o usuário vê na lista."""
    where, params = _filtros_bilhetes(dono, casa, parceiro, None, archived)
    cols = ", ".join(f"COUNT(*) FILTER (WHERE {sql}) AS {nome}"
                     for nome, sql in _PENDENCIAS_SQL.items())
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(f"SELECT {cols} FROM bilhetes {where}", *params)
    return {k: (row[k] or 0) for k in _PENDENCIAS_SQL}


async def list_bilhetes(
    dono: str,
    casa: str | None = None,
    parceiro: str | None = None,
    extraction_state: str | None = None,
    archived: str = "false",   # "false" | "true" | "all"
    limit: int = 500,
    offset: int = 0,
    order: str = "asc",
    pendencia: str | None = None,
) -> list[dict]:
    pool = await get_pool()
    where, params = _filtros_bilhetes(dono, casa, parceiro, extraction_state, archived, pendencia)
    # order: "asc"/"desc" = por criado_em (ordem de captura). "data_desc" = grade da Extração:
    # EM ABERTO (sem resultado) no TOPO, depois RESOLVIDOS por data do EVENTO desc (mais recente
    # primeiro). `data` é texto DD/MM/AAAA → to_date guardado por regex (vazio/malformado vira NULL
    # → fim do grupo). Empate no mesmo dia = ordem de captura (criado_em). Só a grade usa isto; a
    # exportação segue em "asc" (mais antigo embaixo), caminho separado.
    if order == "data_desc":
        order_clause = (
            "ORDER BY (CASE WHEN NULLIF(resultado, '') IS NULL THEN 0 ELSE 1 END) ASC, "
            "(CASE WHEN data ~ '^[0-9]{2}/[0-9]{2}/[0-9]{4}$' THEN to_date(data, 'DD/MM/YYYY') END) "
            "DESC NULLS LAST, criado_em DESC, id DESC"
        )
    else:
        order_sql = "ASC" if order == "asc" else "DESC"
        order_clause = f"ORDER BY criado_em {order_sql}, id {order_sql}"
    params.append(limit)
    limit_ph = f"${len(params)}"
    params.append(offset)
    offset_ph = f"${len(params)}"

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"SELECT * FROM bilhetes {where} {order_clause} LIMIT {limit_ph} OFFSET {offset_ph}",
            *params,
        )
    out = []
    for r in rows:
        d = dict(r)
        # Campo derivado (não persistido): P/L líquido para o Dashboard.
        d["pl"] = calcular_pl(d.get("stake"), d.get("odd"), d.get("resultado"),
                              d.get("stake_freebet"))
        d["pl_orig"] = _pl_na_moeda_original(d)
        out.append(d)
    return out


def _pl_na_moeda_original(d: dict) -> float | None:
    """P/L na moeda da conta (s391, passo 3), para o seletor R$ / moeda original da grade.

    Sai do `calcular_pl` aplicado à `stake_orig`, a MESMA fórmula do P/L em R$. Nunca
    `pl ÷ cotacao`: a stake em R$ foi arredondada ao centavo na conversão, e dividir de
    volta devolveria um P/L que difere do da casa por centavos. Sem origem (conta em R$,
    linha editada à mão, Polymarket), None: ausência viaja como ausência."""
    orig = d.get("stake_orig")
    if orig is None or not d.get("moeda"):
        return None
    return calcular_pl(f"{float(orig):.2f}".replace(".", ","), d.get("odd"), d.get("resultado"),
                       _freebet_na_origem(d))


def _freebet_na_origem(d: dict) -> float | None:
    """A `stake_freebet` (em R$) levada à moeda da `stake_orig`, pela mesma cotação."""
    fb, cot = d.get("stake_freebet"), _num_or_none(d.get("cotacao"))
    if fb is None or not cot:
        return None
    return round(float(fb) / cot, 2)


async def contar_bilhetes(
    dono: str,
    casa: str | None = None,
    parceiro: str | None = None,
    extraction_state: str | None = None,
    archived: str = "false",
    pendencia: str | None = None,
) -> int:
    """Total de bilhetes que casam o filtro (para paginação: "X de Y apostas")."""
    pool = await get_pool()
    where, params = _filtros_bilhetes(dono, casa, parceiro, extraction_state, archived, pendencia)
    async with pool.acquire() as conn:
        row = await conn.fetchrow(f"SELECT COUNT(*) FROM bilhetes {where}", *params)
    return row[0]


async def casas_com_parceiros(dono: str) -> list[str]:
    """Casas que têm parceiros deste dono — inclui casas inativas importadas (sem
    manual CASA_*.md). Une-se à lista de manuais para a sidebar mostrar tudo."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT DISTINCT casa FROM parceiros WHERE dono = $1", dono,
        )
    return [r["casa"] for r in rows]


async def export_bilhetes(dono: str) -> list[dict]:
    """Backup completo: TODAS as linhas do dono, TODAS as colunas, sem limite,
    em ordem cronológica de inserção. Alimenta o export CSV (rede de segurança
    antes de qualquer migração)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM bilhetes WHERE dono = $1 ORDER BY criado_em ASC, id ASC",
            dono,
        )
    return [dict(r) for r in rows]


def _resumir_apostas(rows: list[dict]) -> dict:
    """Agrega P/L, turnover, ROI, win rate, duração e dias ativos de uma lista de
    apostas (dicts com stake/odd/resultado/data). PURA (sem DB) para ser testável —
    é o núcleo de `resumo_conta`. Mesmos filtros de `dashboard_rows`: resultado
    válido, stake>0, P/L numérico (odd ilegível numa vitória → linha excluída),
    data ISO.

    Devolve: apostas (settled + void, contadas em `apostas`), P/L, turnover (exclui
    Void), ROI, win rate, duração (span 1ª→última, em dias) e dias ativos.
    """
    pl = turn = 0.0
    n = settled = wins = 0
    hw = hl = 0  # contagens de HW/HL p/ a fração do win rate (achado #17)
    datas: set[str] = set()
    dmin = dmax = None
    for r in rows:
        resultado = (r.get("resultado") or "").strip().upper()
        if resultado not in _RESULTADOS_VALIDOS:
            continue
        stake = _num(r.get("stake"))
        if stake <= 0:
            continue
        lucro = calcular_pl(r.get("stake"), r.get("odd"), resultado, r.get("stake_freebet"))
        if lucro is None:
            continue
        data_iso = _data_iso(r.get("data"))
        if not data_iso:
            continue
        pl += lucro
        n += 1
        if resultado != "V":
            # turnover = dinheiro do apostador (§5.8): a freebet não é volume dele
            turn += dinheiro_real(r.get("stake"), r.get("stake_freebet"))
            settled += 1
            if resultado in ("W", "HW"):
                wins += 1
            if resultado == "HW":
                hw += 1
            elif resultado == "HL":
                hl += 1
        datas.add(data_iso)
        if dmin is None or data_iso < dmin:
            dmin = data_iso
        if dmax is None or data_iso > dmax:
            dmax = data_iso
    roi = (pl / turn * 100) if turn > 0 else 0.0
    # Espelha o wrFrac do front (app.js, achado #17): HW=½ vitória, HL=½ derrota,
    # Void fora do denominador. wins já é W+HW; num = wins−½·hw, den = settled−½·hw−½·hl.
    wr_den = settled - 0.5 * hw - 0.5 * hl
    wr = ((wins - 0.5 * hw) / wr_den * 100) if wr_den > 0 else 0.0
    duracao = 0
    if dmin and dmax:
        duracao = (date.fromisoformat(dmax) - date.fromisoformat(dmin)).days + 1
    return {
        "apostas": n,
        "pl": round(pl, 2),
        "turnover": round(turn, 2),
        "roi": round(roi, 2),
        "win_rate": round(wr, 2),
        "duracao_dias": duracao,
        "dias_ativos": len(datas),
        "primeira": dmin,
        "ultima": dmax,
    }


async def resumo_conta(dono: str, casa: str, parceiro: str) -> dict:
    """Resumo agregado de UMA conta (casa+parceiro) para a faixa de KPIs no topo
    do extrator, incluindo arquivados — números batem com o card da casa no Betting
    Dashboard (mesmos filtros). A matemática vive em `_resumir_apostas` (pura,
    testável); aqui só buscamos as linhas da conta e delegamos.
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            # `stake_freebet` é load-bearing (§5.8): sem ela a freebet perdida sai do P/L
            # como dinheiro do apostador, a mesma falha que a s405 fechou no `resumo_perfil`.
            "SELECT stake, odd, resultado, data, extraction_state, stake_freebet FROM bilhetes "
            "WHERE dono = $1 AND casa = $2 AND parceiro = $3",
            dono, casa, parceiro,
        )
    linhas = [dict(r) for r in rows]
    return {**_resumir_apostas(linhas), **_em_aberto(linhas)}


async def painel_conta(dono: str, casa: str, parceiro: str) -> dict:
    """Painel da conta na Extração (s433, entrega 2.2): a curva do P/L dia a dia com topo e
    mínima, e o resultado de cada tipster nesta conta. Mesmo SELECT e mesmos filtros do
    `resumo_conta`, de propósito: a curva termina no P/L do card da faixa, ao lado dela."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT stake, odd, resultado, data, tipster, stake_freebet FROM bilhetes "
            "WHERE dono = $1 AND casa = $2 AND parceiro = $3",
            dono, casa, parceiro,
        )
    return _painel_conta([dict(r) for r in rows])


def _painel_conta(rows: list[dict]) -> dict:
    """PURA. Filtros do `_resumir_apostas` (resultado válido, stake > 0, P/L numérico, data
    legível). A curva segue a régua do `calcTopoDrawdown` do dash (memória
    `topo_drawdown_dia_a_dia`): DIA A DIA, nunca aposta a aposta (a `data` não tem hora), e
    partindo do ZERO, então topo >= 0 e mínima <= 0, com a data `None` quando o extremo é o
    próprio início. Tipster vazio vira "sem tipster" e não ganha card."""
    por_dia: dict[str, list] = {}
    tips: dict[str, dict] = {}
    sem_tipster = 0
    for r in rows:
        nome = (r.get("tipster") or "").strip()
        resultado = (r.get("resultado") or "").strip().upper()
        if not nome:
            sem_tipster += 1
        if resultado not in _RESULTADOS_VALIDOS:
            continue
        stake = _num(r.get("stake"))
        if stake <= 0:
            continue
        lucro = calcular_pl(r.get("stake"), r.get("odd"), resultado, r.get("stake_freebet"))
        if lucro is None:
            continue
        data_iso = _data_iso(r.get("data"))
        if not data_iso:
            continue
        dia = por_dia.setdefault(data_iso, [0.0, 0])
        dia[0] += lucro
        dia[1] += 1
        if not nome:
            continue
        t = tips.setdefault(nome, {"nome": nome, "apostas": 0, "pl": 0.0, "turnover": 0.0,
                                   "wins": 0.0, "den": 0.0, "odds": []})
        t["apostas"] += 1
        t["pl"] += lucro
        if resultado != "V":
            t["turnover"] += dinheiro_real(r.get("stake"), r.get("stake_freebet"))
            # Win rate com a fração do HW/HL (achado #17), a mesma do `_resumir_apostas`.
            t["wins"] += {"W": 1, "HW": 0.5}.get(resultado, 0)
            t["den"] += {"HW": 0.5, "HL": 0.5}.get(resultado, 1)
            odd = _num(r.get("odd"))
            if odd > 0:
                t["odds"].append(odd)
    dias = [{"data": d, "pl": round(v[0], 2), "apostas": v[1]} for d, v in sorted(por_dia.items())]
    acc = topo = minima = 0.0
    topo_data = minima_data = None
    for d in dias:
        acc += d["pl"]
        if acc > topo:
            topo, topo_data = acc, d["data"]
        if acc < minima:
            minima, minima_data = acc, d["data"]
    tipsters = []
    for t in tips.values():
        tipsters.append({
            "nome": t["nome"], "apostas": t["apostas"], "pl": round(t["pl"], 2),
            "roi": round(t["pl"] / t["turnover"] * 100, 2) if t["turnover"] > 0 else 0.0,
            "win_rate": round(t["wins"] / t["den"] * 100, 2) if t["den"] > 0 else 0.0,
            "odd_media": round(sum(t["odds"]) / len(t["odds"]), 2) if t["odds"] else None,
        })
    tipsters.sort(key=lambda t: (-t["apostas"], t["nome"].lower()))
    return {"dias": dias, "atual": round(acc, 2),
            "topo": {"valor": round(topo, 2), "data": topo_data},
            "minima": {"valor": round(minima, 2), "data": minima_data},
            "tipsters": tipsters, "sem_tipster": sem_tipster}


def _em_aberto(rows: list[dict]) -> dict:
    """Quantas apostas da conta ainda esperam resultado e quanto de stake está nelas (s433,
    card "Em aberto" da faixa da Extração). A régua é a do selo "Aguardando resultado" da
    lista: `extraction_state = 'aberta'`. Stake ilegível não soma, mas a aposta conta. O valor
    é o dinheiro REAL (§5.8), o mesmo "em aberto" da Caixa: a parte freebet nunca saiu do bolso."""
    qtd, valor = 0, 0.0
    for r in rows:
        if (r.get("extraction_state") or "") != "aberta":
            continue
        qtd += 1
        valor += max(0.0, dinheiro_real(r.get("stake"), r.get("stake_freebet")))
    return {"em_aberto_qtd": qtd, "em_aberto": round(valor, 2)}


# ── Perfil da conta: os números do bloco de tipster na sidebar (s362) ─────────
# O bloco mostra ROI e P/L em duas colunas — mês corrente contra vida inteira — e
# é CONTEXTO DA CONTA, não da consulta: filtro de tela não o recorta (SPEC §3 do
# handoff). Por isso ele não pode sair do `filtrarPagina` do dash.
#
# A matemática é `_resumir_apostas`, a MESMA de `resumo_conta` e com os mesmos
# filtros de `dashboard_rows`. Isso é deliberado: o bloco fica na sidebar, ao lado
# da KPI strip da Visão Geral, e dois números vizinhos medindo a mesma coisa com
# réguas diferentes leem como defeito mesmo quando os dois estão certos.
#
# `donos` é o ESCOPO DE LEITURA (dono efetivo + operadores), não um dono só, senão
# a sidebar de um supervisor discordaria do feed consolidado que ele vê ao lado.


async def resumo_perfil(donos: list[str], hoje: date | None = None) -> dict:
    """ROI/P/L de `donos` em duas janelas: mês corrente e histórico completo.

    Devolve `{"mes": {...}, "historico": {...}}`, cada um no contrato de
    `_resumir_apostas` (com `apostas`, `pl`, `roi`, …). Mês vazio não é zero: a
    tela distingue "nenhuma aposta resolvida" (`apostas == 0`, célula vira `—`) de
    "P/L zerado", e é `apostas` que carrega essa diferença.
    """
    if not donos:
        vazio = _resumir_apostas([])
        return {"mes": vazio, "historico": vazio}
    # `stake_freebet` é load-bearing: `_resumir_apostas` lê a coluna, e linha que chega
    # sem ela vira dinheiro do apostador (§5.8). Ficou fora deste SELECT desde a s392 e
    # a sidebar cobrava cada freebet perdida inteira, enquanto o feed ao lado dava 0
    # (s405: −R$ 668,78 no Feca e −R$ 271,83 no Gabriel em outubro).
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT stake, odd, resultado, data, stake_freebet FROM bilhetes "
            "WHERE dono = ANY($1::text[])",
            list(donos),
        )
    linhas = [dict(r) for r in rows]
    # O recorte do mês é feito AQUI, em Python, e não no WHERE: `bilhetes.data`
    # guarda DD/MM/YYYY e ISO na MESMA coluna, então um filtro por SQL acharia só
    # metade da base. `_data_iso` é o único lugar que sabe ler as duas formas.
    prefixo = (hoje or date.today()).strftime("%Y-%m")
    do_mes = [r for r in linhas if (_data_iso(r.get("data")) or "").startswith(prefixo)]
    return {"mes": _resumir_apostas(do_mes), "historico": _resumir_apostas(linhas)}


# ── Logo da conta (avatar do bloco de tipster) ───────────────────────────────
# Bytes em `conta_logo` (ver o comentário da tabela no database.py). Ausência é
# ausência: `logo_ler` devolve None e a tela cai no monograma — nunca um
# placeholder cinza, que faria toda conta nova nascer com buraco visual.


async def logo_salvar(dono: str, mime: str, dados: bytes) -> None:
    """Grava (ou substitui) a logo do dono. `mime` já normalizado pelo chamador."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO conta_logo (dono, mime, bytes, atualizado_em) "
            "VALUES ($1, $2, $3, NOW()) "
            "ON CONFLICT (dono) DO UPDATE SET mime = EXCLUDED.mime, "
            "bytes = EXCLUDED.bytes, atualizado_em = NOW()",
            dono, mime, dados,
        )


async def logo_ler(dono: str) -> tuple[str, bytes, str] | None:
    """(mime, bytes, etag) da logo do dono, ou None se ele não tem uma.

    O etag sai do `atualizado_em`, não do conteúdo: a rota é servida com cache de
    navegador e sem ele a logo trocada continuaria aparecendo a antiga.
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT mime, bytes, atualizado_em FROM conta_logo WHERE dono = $1", dono
        )
    if not row:
        return None
    return row["mime"], bytes(row["bytes"]), f'W/"{row["atualizado_em"].timestamp():.0f}"'


async def logo_apagar(dono: str) -> bool:
    """Remove a logo do dono. True se havia uma."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        r = await conn.execute("DELETE FROM conta_logo WHERE dono = $1", dono)
    return r.split()[-1] != "0"


async def logo_donos(donos: list[str]) -> set[str]:
    """Quais dos `donos` têm logo — uma ida ao banco, não N.

    Existe para o `/conta/perfil` responder `tem_logo` sem carregar os bytes: o
    front só precisa saber se pinta o `<img>` ou o monograma, e trazer a imagem
    junto do JSON dobraria o payload de um boot que já é o caminho crítico.
    """
    if not donos:
        return set()
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT dono FROM conta_logo WHERE dono = ANY($1::text[])", list(donos)
        )
    return {r["dono"] for r in rows}


# ── Caixa: auditoria de saldo por conta (s314) ────────────────────────────────
# A pergunta que a Caixa responde é "quanto esta conta DEVERIA ter na casa hoje" —
# e a resposta só vale confrontada com o que a casa mostra de verdade. É esse
# confronto (a conferência) que denuncia dinheiro saindo sem registro.
#
# A conta, e por que ela é esta:
#
#   banca      = saldo inicial + preso no corte + depósitos − saques ± ajustes + P/L
#   em aberto  = Σ stake das apostas elegíveis ainda não liquidadas
#   disponível = banca − em aberto        ← é ESTE que a casa mostra na tela
#
# Toda aposta mexe no saldo DUAS vezes: −stake quando é feita, +retorno quando
# liquida. Para a aposta que nasce depois do corte as duas pontas estão dentro da
# janela, e o líquido é exatamente o P/L (ou −stake, enquanto aberta). Para a
# aposta que já estava ABERTA no corte, só a segunda ponta está: o stake saiu do
# saldo antes da data informada, então ele não está no saldo informado e volta
# INTEIRO (stake + P/L) quando liquidar. É por isso que `abertas_corte` existe —
# sem ela, toda conta com aposta viva no dia da configuração nasceria com uma
# divergência permanente do tamanho desses retornos, e a auditoria acusaria a si
# mesma para sempre.
CAIXA_TIPOS = ("inicial", "deposito", "saque", "ajuste", "conferencia")
_CAIXA_LANCAMENTOS = ("deposito", "saque", "ajuste")
# Abaixo de um centavo é ruído de arredondamento, não divergência.
CAIXA_TOL = 0.005


def _caixa_criado_iso(criado) -> str:
    """`criado_em` (datetime do banco ou string ISO) → 'AAAA-MM-DD'. '' se não der.

    Um lugar só: `_caixa_projetar` e `_caixa_abertas_ids` comparam a mesma coisa
    (quando o Sharpen conheceu a linha) e não podem discordar sobre como lê-la.
    """
    if criado is None:
        return ""
    if hasattr(criado, "date"):
        return criado.date().isoformat()
    return str(criado)[:10]


def _caixa_cz_fator(cz: dict, iso: str | None) -> float:
    """Quantas unidades da moeda da CONTA vale 1 unidade da moeda da CASA no dia `iso`.
    Sem cotação daquele dia, a anterior mais próxima do mapa; sem nenhuma, a de hoje.
    Perder um depósito inteiro por falta de cotação é pior que errar o câmbio dele."""
    dia = cz.get("dia") or {}
    if iso:
        if dia.get(iso):
            return float(dia[iso])
        antes = [k for k in dia if k <= iso and dia[k]]
        if antes:
            return float(dia[max(antes)])
    return float(cz["hoje"])


def _caixa_projetar(movs: list[dict], apostas: list[dict], moeda: str = "BRL",
                    casa: str = "", eventos: list | None = None,
                    cruzado: dict | None = None) -> dict:
    """Projeção da caixa de UMA conta. PURA (sem DB) — é o núcleo testável.

    `eventos` (s398): lista que, quando passada, recebe o que mexeu no saldo DENTRO da janela
    da Caixa, na moeda da conta, para o bolso de câmbio (`app/bolso.py`): o saldo do corte
    (inicial + o que estava preso), cada depósito/saque/ajuste (com a corretora e a taxa da
    transferência) e o P/L de cada aposta liquidada com a cotação dela. É a MESMA janela e a
    MESMA conta da projeção, para o bolso nunca discordar do saldo da casa.

    `moeda` (s391) é a da CONTA. Em conta USD/USDT a caixa inteira roda NA MOEDA DA CONTA:
    o saldo que se confere é o que a casa mostra, em USDT, e converter lançamentos para R$
    faria a divergência nunca zerar (a cotação muda todo dia). Por isso:
      · a stake de cada aposta é a ORIGINAL (`stake_orig`, gravada pelo `/salvar`), e o P/L
        sai do `calcular_pl` sobre ela — a mesma régua do `pl_orig` da grade;
      · aposta SEM origem nessa moeda (editada à mão antes da s398, quando a edição ainda
        limpava a origem; hoje ela recalcula) fica FORA e é
        contada em `n_sem_origem`: somar R$ como USDT é o erro caro;
      · lançamento com `moeda` gravada e diferente da conta fica FORA e é contado em
        `n_mov_outra_moeda`; `moeda` vazia é a da conta (todo lançamento anterior a ela).
    Conta em BRL: nada muda, byte a byte.

    `cruzado` (s477): a CASA liquida numa moeda e o usuário controla a conta noutra. A
    Thunderpick guarda tudo em EUR (`CASA_THUNDERPICK §1.1`) e o Arruda cadastrou a conta em
    USDT; sem isto as 300 apostas em EUR ficavam fora e o "Resultado" era o de 4 apostas.
    Decisão do Feca (13/12/2026): o usuário escolhe UMA moeda e o Sharpen se vira, sem IA e
    sem regravar aposta, aceitando que a conferência não bata no centavo. O dinheiro na casa
    É da moeda dela, e a tela da casa mostra esse saldo × câmbio de HOJE. Então:
      · o livro roda na moeda da CASA: lançamento digitado na moeda da conta vira moeda da
        casa pela cotação do dia dele (quando o dinheiro entrou), e aposta gravada na moeda
        da conta idem, pelo dia da aposta;
      · o resultado volta à moeda da conta pela cotação de HOJE, a mesma conta da tela da casa;
      · os lançamentos aparecem como foram DIGITADOS, e a diferença do câmbio sobre eles vira
        a linha `cambio` (dinheiro de verdade: euro parado sobe e desce contra o dólar). Assim
        as linhas da tela continuam somando a banca.
    Formato: {"moeda": "EUR", "hoje": fator, "dia": {iso: fator}}, fator = moeda da conta por
    1 da casa. Montado por `_caixa_cruzado` (async, rede). Com `eventos` (bolso de câmbio) o
    cruzado é IGNORADO: o bolso por moeda não tem onde pôr a linha de câmbio (BACKLOG).

    `movs`   : lançamentos, cada um {tipo, data (ISO), valor, obs, projetado,
               abertas_corte, criado_em, id}.
    `apostas`: bilhetes da conta, cada um {id, stake, odd, resultado, data}.

    Sem lançamento `inicial` a caixa está DESLIGADA e nada é projetado: o saldo
    não se deduz do histórico. Número inventado numa tela de auditoria vale menos
    que célula vazia.
    """
    vazio = {
        "ligada": False, "estado": "desligada",
        "inicial": 0.0, "data_corte": None,
        "preso_corte": 0.0, "n_preso_corte": 0,
        "depositos": 0.0, "n_depositos": 0,
        "saques": 0.0, "n_saques": 0,
        "ajustes": 0.0, "n_ajustes": 0,
        "pl": 0.0, "n_liquidadas": 0,
        # O que o corte DEIXOU DE FORA. Não entra em soma nenhuma: existe para a tela
        # poder dizer por que o "Resultado" da caixa não é o P/L da conta — quem
        # compara os dois sem essa frase conclui, com razão, que o número está errado.
        "pl_anterior": 0.0, "n_anteriores": 0,
        "aberto": 0.0, "n_abertas": 0,
        "banca": 0.0, "disponivel": 0.0,
        "conferencia": None, "divergencia": None,
        "moeda": moeda, "n_sem_origem": 0, "n_mov_outra_moeda": 0, "tolerancia": 0.0,
        # s477: conta numa moeda, casa liquidando noutra (ver `cruzado`). None = não houve.
        "cambio": None,
    }
    n_mov_outra = sum(1 for m in movs if m.get("moeda") and m.get("moeda") != moeda)
    if n_mov_outra:
        movs = [m for m in movs if not (m.get("moeda") and m.get("moeda") != moeda)]
    n_sem_origem = 0
    cz = None
    if (cruzado and eventos is None and moeda != "BRL" and cruzado.get("hoje")
            and (cruzado.get("moeda") or "").upper() not in ("", "BRL", moeda)):
        cz = cruzado
    cz_moeda = (cz or {}).get("moeda", "").upper()
    n_cz = 0
    # Lançamentos como DIGITADOS (moeda da conta), para a tela e para a linha de câmbio.
    lanc_conta = {"inicial": 0.0, "deposito": 0.0, "saque": 0.0, "ajuste": 0.0}
    if moeda != "BRL":
        convertidas = []
        for a in apostas:
            orig = a.get("stake_orig")
            am = (a.get("moeda") or "").upper()
            if orig is not None and am in ({moeda, cz_moeda} - {""}):
                b = dict(a)
                v = float(orig)
                fb = _freebet_na_origem(a)
                if cz and am == moeda:
                    # Gravada na moeda da conta: leva à da casa pelo dia da aposta.
                    f = _caixa_cz_fator(cz, _data_iso(a.get("data"))
                                        or _caixa_criado_iso(a.get("criado_em")))
                    v = v / f
                    fb = None if fb is None else round(fb / f, 2)
                elif cz:
                    n_cz += 1
                b["stake"] = f"{v:.2f}".replace(".", ",")
                b["stake_freebet"] = fb
                convertidas.append(b)
            elif _num(a.get("stake")) > 0:
                n_sem_origem += 1
        apostas = convertidas
    vazio["n_sem_origem"] = n_sem_origem
    vazio["n_mov_outra_moeda"] = n_mov_outra
    ini = next((m for m in movs if m.get("tipo") == "inicial"), None)
    if not ini:
        return vazio

    if cz:
        corte0 = ini.get("data") or ""
        conv = []
        for m in movs:
            t = m.get("tipo")
            if t in lanc_conta and (t == "inicial" or (m.get("data") or "") >= corte0):
                lanc_conta[t] += float(m.get("valor") or 0.0)
            if t in lanc_conta:
                m = dict(m)
                m["valor"] = float(m.get("valor") or 0.0) / _caixa_cz_fator(cz, m.get("data"))
                if t == "inicial":
                    ini = m
            conv.append(m)
        movs = conv

    corte = ini.get("data")
    abertas_corte = {int(i) for i in (ini.get("abertas_corte") or [])}
    # s453: liquidadas ANTES da ativação com evento ≥ corte (ver `_caixa_liquidadas_ids`).
    liquidadas_corte = {int(i) for i in (ini.get("liquidadas_corte") or [])}

    out = dict(vazio)
    out["ligada"] = True
    out["inicial"] = round(float(ini.get("valor") or 0.0), 2)
    out["data_corte"] = corte

    for m in movs:
        tipo = m.get("tipo")
        if tipo not in _CAIXA_LANCAMENTOS:
            continue
        # Lançamento anterior ao corte já está embutido no saldo informado — somá-lo
        # seria contar o mesmo dinheiro duas vezes.
        if corte and (m.get("data") or "") < corte:
            continue
        v = float(m.get("valor") or 0.0)
        if eventos is not None:
            eventos.append({"tipo": tipo, "data": m.get("data"), "valor": v,
                            "mov_id": m.get("id"), "corretora_id": m.get("corretora_id"),
                            "taxa": m.get("taxa")})
        if tipo == "deposito":
            out["depositos"] += v; out["n_depositos"] += 1
        elif tipo == "saque":
            out["saques"] += v; out["n_saques"] += 1
        else:
            out["ajustes"] += v; out["n_ajustes"] += 1

    for a in apostas:
        stake = _num(a.get("stake"))
        if stake <= 0:
            continue
        # Freebet (§5.8): a parte da casa NUNCA saiu do saldo. Aberto e preso no corte
        # descontam só o dinheiro real; o P/L abaixo já é `retorno − dinheiro real`. As três
        # pontas mudam JUNTAS — só o P/L deixaria a projeção errada pelo valor da freebet.
        fb = a.get("stake_freebet")
        real = dinheiro_real(a.get("stake"), fb)
        bid = a.get("id")
        no_corte = bid is not None and int(bid) in abertas_corte
        # Aposta ABERTA pode não ter data nenhuma, e isso não é defeito: onde a coluna
        # Data é a data de RESOLUÇÃO (Betfair, `extensor/content.js`), a aberta sobe com
        # ela vazia de propósito — a resolução ainda não existe. Sem fallback, `data_iso`
        # None derruba a condição abaixo e a linha é lida como ANTERIOR ao corte: some
        # das duas pontas (não entra na banca, não entra em "em aberto") e o stake nunca
        # é descontado, deixando a projeção alta em exatamente um stake (s326: Betfair
        # `Duka [Eu]`, R$ 301,00 — a Caixa acusava divergência que era dela). Sem data, o
        # único sinal de QUANDO o stake saiu da conta é `criado_em`.
        data_iso = _data_iso(a.get("data")) or _caixa_criado_iso(a.get("criado_em"))
        ja_no_saldo = bid is not None and int(bid) in liquidadas_corte
        if not no_corte and (ja_no_saldo or not (corte and data_iso and data_iso >= corte)):
            # Fora da janela: já está embutida no saldo informado. Contamos só para
            # poder DIZER isso na tela (ver `pl_anterior` no dicionário acima).
            res_ant = (a.get("resultado") or "").strip().upper()
            if res_ant in _RESULTADOS_VALIDOS:
                lucro_ant = calcular_pl(a.get("stake"), a.get("odd"), res_ant, fb)
                if lucro_ant is not None:
                    out["pl_anterior"] += lucro_ant
                    out["n_anteriores"] += 1
            continue
        if no_corte:
            # O stake saiu da conta ANTES do corte: entra na banca inicial, e sai de
            # novo em "em aberto" enquanto a aposta não liquidar.
            out["preso_corte"] += real
            out["n_preso_corte"] += 1
        resultado = (a.get("resultado") or "").strip().upper()
        if not resultado:
            out["aberto"] += real; out["n_abertas"] += 1
            continue
        if resultado not in _RESULTADOS_VALIDOS:
            continue
        lucro = calcular_pl(a.get("stake"), a.get("odd"), resultado, fb)
        if lucro is None:
            continue
        out["pl"] += lucro; out["n_liquidadas"] += 1
        if eventos is not None:
            eventos.append({"tipo": "pl", "data": data_iso, "valor": lucro,
                            "cot": a.get("cotacao")})

    if eventos is not None:
        # O saldo do corte entra no bolso pela cotação do DIA do corte: o informado mais o
        # que estava preso em aposta aberta (que é dinheiro da conta, só não disponível).
        eventos.append({"tipo": "inicial", "data": corte,
                        "valor": out["inicial"] + out["preso_corte"]})
    banca = (out["inicial"] + out["preso_corte"] + out["depositos"]
             - out["saques"] + out["ajustes"] + out["pl"])
    if cz:
        # De volta à moeda da conta pela cotação de HOJE (a conta que a tela da casa faz).
        # Lançamentos voltam como digitados; o que o câmbio fez com eles é a linha própria.
        h = float(cz["hoje"])
        banca = banca * h
        for k in ("preso_corte", "pl", "pl_anterior", "aberto"):
            out[k] = out[k] * h
        out["inicial"] = round(lanc_conta["inicial"], 2)
        out["depositos"] = lanc_conta["deposito"]
        out["saques"] = lanc_conta["saque"]
        out["ajustes"] = lanc_conta["ajuste"]
        variacao = banca - (out["inicial"] + out["preso_corte"] + out["depositos"]
                            - out["saques"] + out["ajustes"] + out["pl"])
        out["cambio"] = {"moeda": cz_moeda, "taxa": round(h, 6), "n_apostas": n_cz,
                         "valor": round(variacao, 2)}
    out["banca"] = round(banca, 2)
    out["aberto"] = round(out["aberto"], 2)
    out["disponivel"] = round(banca - out["aberto"], 2)
    for k in ("preso_corte", "depositos", "saques", "ajustes", "pl", "pl_anterior"):
        out[k] = round(out[k], 2)

    # ── Estado da conferência ──────────────────────────────────────────────────
    # A divergência é a que foi MEDIDA na conferência (valor observado − projetado
    # naquele momento), nunca recalculada contra a projeção de hoje: a de hoje já
    # inclui aposta que nem existia lá atrás.
    confs = [m for m in movs if m.get("tipo") == "conferencia"]
    if not confs:
        out["estado"] = "nunca"
        return out
    ult = max(confs, key=lambda m: (m.get("criado_em") or "", m.get("id") or 0))
    proj = ult.get("projetado")
    div = None if proj is None else round(float(ult.get("valor") or 0.0) - float(proj), 2)
    out["conferencia"] = {
        "data": ult.get("data"), "valor": round(float(ult.get("valor") or 0.0), 2),
        "projetado": None if proj is None else round(float(proj), 2), "divergencia": div,
    }
    out["divergencia"] = div
    tol = _caixa_tol(casa, out["n_liquidadas"] + out["n_abertas"])
    if cz:
        # s477: a nossa cotação (PTAX) não é a da casa, e a diferença muda todo dia sem
        # aposta nenhuma. 1% do saldo é ESCOLHA, não medição (Feca aceitou "não bate no
        # centavo"); reavaliar com a 1ª conferência real em EUR→USDT que bater.
        tol = max(tol, 0.01 * abs(out["disponivel"]))
    out["tolerancia"] = round(tol, 2) if tol > CAIXA_TOL else 0.0
    if div is None or abs(div) < tol:
        out["estado"] = "confere"
        return out
    depois = [m for m in movs
              if m.get("tipo") in _CAIXA_LANCAMENTOS
              and (m.get("criado_em") or "") > (ult.get("criado_em") or "")]
    # Decisão do Feca (29/09/2026): o Ajuste que FECHA a divergência medida — mesmo
    # valor, lançado depois da conferência — É a conciliação. O dono viu a diferença e
    # a aceitou pelo nome; a conta fica `confere`, e o que vem depois é operação
    # normal, como depois de uma conferência que bateu. Antes o próprio Ajuste contava
    # como "lançamento posterior" e a conta pedia reconferência para sempre (a Lottu
    # por R$ 0,01). A divergência não some: continua em `conferencia.divergencia` e o
    # Ajuste continua no extrato.
    fechou = next((m for m in depois if m.get("tipo") == "ajuste"
                   and abs(float(m.get("valor") or 0.0) - div) < CAIXA_TOL), None)
    if fechou is not None:
        out["conferencia"]["ajuste"] = div
        out["estado"] = "confere"
        return out
    # Divergência endereçada de outro jeito (o operador lançou o que faltava) deixa de
    # gritar e passa a pedir uma reconferência — o número antigo já não descreve a conta.
    out["estado"] = "reconferir" if depois else "divergente"
    return out


def _caixa_tol(casa: str, n_apostas: int) -> float:
    """Até onde a diferença da conferência ainda é "bate". Meio centavo em toda casa.

    Exceção: a Polymarket (s397). Ali a conferência compara o Sharpen com a BLOCKCHAIN,
    que guarda 6 casas decimais, e o Sharpen guarda centavos: cada aposta arredonda
    stake e P/L ao centavo, e o erro soma como passeio aleatório (cresce com √n, não com
    n). Medido em 06/10/2026 na carteira do Feca (596 apostas, `coletar_sync` contra o
    saldo on-chain): US$ 0,12 de diferença depois de corrigidos os defeitos reais. A
    margem é 1,25 centavo × √n (~3 desvios-padrão de um erro uniforme de meio centavo
    em duas pontas): ~US$ 0,30 hoje, ~US$ 1,25 com 10 mil apostas. Os defeitos que a
    Caixa existe para pegar eram de centenas de dólares (taxa US$ 730, stake zero
    US$ 544, anulado US$ 260). É PLACAR, não prova: o harness é o `coletar_sync`."""
    if casa == "Polymarket":
        return max(CAIXA_TOL, 0.0125 * (max(n_apostas, 0) ** 0.5))
    return CAIXA_TOL


def _caixa_mov_dict(r) -> dict:
    """Linha de `caixa_mov` → dict JSON-serializável (DATE→ISO, NUMERIC→float)."""
    data = r["data"]
    criado = r["criado_em"]
    return {
        "id": r["id"], "tipo": r["tipo"],
        "data": data.isoformat() if hasattr(data, "isoformat") else str(data),
        "valor": float(r["valor"]),
        "obs": r["obs"] or "",
        "projetado": None if r["projetado"] is None else float(r["projetado"]),
        "abertas_corte": list(r["abertas_corte"] or []),
        "liquidadas_corte": list(r.get("liquidadas_corte") or []),
        "criado_em": criado.isoformat() if hasattr(criado, "isoformat") else str(criado),
        "moeda": r.get("moeda"),
        # s397: hash da transação do lançamento AUTOMÁTICO (Caixa da Polymarket); "" à mão.
        "ref": r.get("ref") or "",
        # s398: transferência com uma corretora (destino do saque / origem do depósito) e a
        # taxa que a rede cobrou. None = lançamento comum.
        "corretora_id": r.get("corretora_id"),
        "taxa": None if r.get("taxa") is None else float(r["taxa"]),
    }


async def _caixa_conta_row(conn, parceiro_id: int, dono: str):
    return await conn.fetchrow(
        "SELECT id, casa, nome, arquivado, moeda FROM parceiros WHERE id = $1 AND dono = $2",
        parceiro_id, dono,
    )


def _moeda_conta(p) -> str:
    """Moeda da conta numa linha de `parceiros` (Record ou dict de teste). Vazio = BRL."""
    try:
        return (p.get("moeda") or "BRL").upper()
    except Exception:
        return "BRL"


async def _caixa_cruzado(moeda: str, movs: list[dict], apostas: list[dict]) -> dict | None:
    """O `cruzado` do `_caixa_projetar` (s477): a moeda em que a CASA liquidou as apostas,
    quando difere da moeda da conta, e o fator moeda-da-conta por 1 da casa em cada dia que
    a Caixa precisa (lançamentos, apostas gravadas na moeda da conta, hoje).

    Conta BRL fica fora: o R$ dela já é visão convertida pelo `/salvar`, e mudar a conta da
    Caixa em real é outra decisão. A moeda da casa é a das apostas com `stake_orig`: é o que
    a captura determinística grava (a Thunderpick manda `Moeda: EUR`), sem cadastro novo.
    Câmbio indisponível devolve None: a Caixa volta ao comportamento anterior e o motivo
    vai ao log, nunca uma conversão inventada."""
    if moeda == "BRL":
        return None
    from collections import Counter
    cont = Counter((a.get("moeda") or "").upper() for a in apostas
                   if a.get("stake_orig") is not None)
    cands = [(n, m) for m, n in cont.items() if m and m not in ("BRL", moeda)]
    if not cands:
        return None
    casa_moeda = max(cands)[1]
    hoje = _hoje_caixa()
    isos = {hoje}
    for m in movs:
        if m.get("data"):
            isos.add(str(m["data"])[:10])
    for a in apostas:
        if (a.get("moeda") or "").upper() == moeda and a.get("stake_orig") is not None:
            iso = _data_iso(a.get("data")) or _caixa_criado_iso(a.get("criado_em"))
            if iso:
                isos.add(min(iso, hoje))
    import cambio as _cambio
    # O fator é a cotação CRUZADA (as duas → R$, divididas), e as duas pernas precisam da
    # MESMA régua: o USDT/BRL da Binance carrega o ágio do mercado cripto brasileiro sobre o
    # dólar, e cruzá-lo com o EUR do PTAX errava 7% contra a tela da Thunderpick (s477,
    # conta do Arruda: 516 projetado × 552,81 na casa). A casa converte por EUR/USD de
    # mercado, tratando USDT como dólar; aqui também.
    par = "USD" if moeda == "USDT" else moeda
    try:
        await _cambio.carregar(casa_moeda, sorted(isos))
        await _cambio.carregar(par, sorted(isos))
    except Exception as exc:
        logger.warning("caixa: câmbio %s→%s indisponível: %s", casa_moeda, moeda, exc)
        return None

    def fator(iso):
        c, m = _cambio.cotacao(casa_moeda, iso), _cambio.cotacao(par, iso)
        return c / m if c and m else None

    # Hoje: a moeda da conta pode não ter candle/boletim do dia ainda; recua até 10 dias.
    f_hoje = None
    d0 = date.fromisoformat(hoje)
    for back in range(0, 10):
        f_hoje = fator((d0 - timedelta(days=back)).isoformat())
        if f_hoje:
            break
    if not f_hoje:
        logger.warning("caixa: sem cotação %s→%s para hoje", casa_moeda, moeda)
        return None
    dia = {}
    for iso in isos:
        f = fator(iso)
        if f:
            dia[iso] = f
    return {"moeda": casa_moeda, "hoje": f_hoje, "dia": dia}


async def _caixa_apostas(conn, dono: str, casa: str, parceiro: str) -> list[dict]:
    # `criado_em` entra porque `_caixa_abertas_no_corte` precisa saber o que o Sharpen
    # JÁ CONHECIA antes do corte — a data do bilhete é a do EVENTO, não a da aposta.
    rows = await conn.fetch(
        "SELECT id, stake, odd, resultado, data, criado_em, stake_orig, moeda, cotacao, "
        "stake_freebet FROM bilhetes "
        "WHERE dono = $1 AND casa = $2 AND parceiro = $3",
        dono, casa, parceiro,
    )
    return [dict(r) for r in rows]


async def caixa_conta(dono: str, parceiro_id: int) -> dict | None:
    """Caixa de UMA conta: projeção + extrato completo. None se a conta não é do dono."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        p = await _caixa_conta_row(conn, parceiro_id, dono)
        if not p:
            return None
        movs = [_caixa_mov_dict(r) for r in await conn.fetch(
            "SELECT * FROM caixa_mov WHERE dono = $1 AND parceiro_id = $2 "
            "ORDER BY data, id", dono, parceiro_id)]
        apostas = await _caixa_apostas(conn, dono, p["casa"], p["nome"])
    moeda = _moeda_conta(p)
    res = _caixa_projetar(movs, apostas, moeda, p["casa"],
                          cruzado=await _caixa_cruzado(moeda, movs, apostas))
    res["parceiro_id"] = parceiro_id
    res["casa"] = p["casa"]
    res["parceiro"] = p["nome"]
    res["movimentos"] = movs
    return res


async def caixa_lancar(dono: str, parceiro_id: int, tipo: str, data: str,
                       valor: float, obs: str = "", corretora_id=None, taxa=None) -> dict:
    """Grava um lançamento e devolve a caixa recalculada.

    Dois tipos carregam dado que só existe NO MOMENTO do lançamento e por isso é
    gravado, nunca recalculado depois:
      · `inicial`     → a lista de bilhetes já abertos na data do corte;
      · `conferencia` → o saldo que o Sharpen projetava quando o operador conferiu.
    """
    tipo = (tipo or "").strip().lower()
    v = _caixa_valida(tipo, data, valor)
    if isinstance(v, dict):
        return v
    data, valor = v

    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            p = await _caixa_conta_row(conn, parceiro_id, dono)
            if not p:
                return {"ok": False, "motivo": "Conta não encontrada."}
            # s398: saque com destino / depósito com origem numa corretora, e a taxa.
            tr = await _caixa_transf_valida(conn, dono, p, tipo, corretora_id, taxa, valor)
            if isinstance(tr, dict):
                return tr
            corretora_id, taxa = tr

            abertas: list[int] | None = None
            liquidadas: list[int] | None = None
            projetado: float | None = None

            if tipo == "inicial":
                abertas = await _caixa_abertas_no_corte(conn, dono, p["casa"], p["nome"], data)
                liquidadas = _caixa_liquidadas_ids(
                    await _caixa_apostas(conn, dono, p["casa"], p["nome"]), data, _hoje_caixa())
                await conn.execute(
                    "DELETE FROM caixa_mov WHERE dono = $1 AND parceiro_id = $2 AND tipo = 'inicial'",
                    dono, parceiro_id,
                )
            elif tipo == "conferencia":
                movs = [_caixa_mov_dict(r) for r in await conn.fetch(
                    "SELECT * FROM caixa_mov WHERE dono = $1 AND parceiro_id = $2 "
                    "ORDER BY data, id", dono, parceiro_id)]
                if not any(m["tipo"] == "inicial" for m in movs):
                    return {"ok": False, "motivo": "Informe o saldo inicial antes de conferir."}
                apostas = await _caixa_apostas(conn, dono, p["casa"], p["nome"])
                moeda = _moeda_conta(p)
                # s477: a conferência grava o projetado com o MESMO câmbio que a tela mostra.
                projetado = _caixa_projetar(
                    movs, apostas, moeda, p["casa"],
                    cruzado=await _caixa_cruzado(moeda, movs, apostas))["disponivel"]

            # NUMERIC do Postgres é Decimal no asyncpg: passar float aqui levanta
            # DataError e a rota devolve 500. Foi assim que o primeiro "Ativar" da
            # produção não fez nada — o erro existia, só não estava na frente de quem
            # clicou. `str()` antes do Decimal preserva o valor já arredondado em 2
            # casas, sem o lixo binário do float (Decimal(1950.1) ≠ Decimal("1950.1")).
            # TODO argumento vai no TIPO da coluna — o asyncpg não converte nada:
            #   DATE     → datetime.date  (string levanta DataError; sem o `::date`
            #              o tipo vem da coluna e não há ambiguidade)
            #   NUMERIC  → Decimal        (float levanta DataError)
            #   INTEGER[]→ list[int] | None
            # Foram os dois primeiros que deixaram o "Ativar" mudo em produção, um em
            # cada tentativa: o 500 acontecia no driver, antes de qualquer SQL rodar.
            # `tests/test_caixa_lancar.py::test_cada_argumento_do_insert_vai_no_tipo_da_coluna`
            # trava a lista inteira de uma vez, para não haver uma terceira rodada.
            await conn.execute(
                "INSERT INTO caixa_mov (dono, parceiro_id, tipo, data, valor, obs, "
                "projetado, abertas_corte, moeda, corretora_id, taxa) "
                "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)",
                dono, parceiro_id, tipo, date.fromisoformat(data), Decimal(str(valor)),
                (obs or "").strip()[:280],
                None if projetado is None else Decimal(str(projetado)), abertas,
                # A moeda da conta NESTE instante (s391): o valor foi digitado nela.
                _moeda_conta(p),
                # s398: BIGINT → int; NUMERIC → Decimal; ausência viaja como NULL.
                corretora_id, None if taxa is None else Decimal(str(taxa)),
            )
            if tipo == "inicial":
                # Fora do INSERT de propósito: o gate dos 11 argumentos trava aquela forma.
                await conn.execute(
                    "UPDATE caixa_mov SET liquidadas_corte = $1 WHERE dono = $2 "
                    "AND parceiro_id = $3 AND tipo = 'inicial'", liquidadas, dono, parceiro_id)
    logger.info("caixa: %s dono=%s conta=%s valor=%.2f data=%s",
                tipo, dono, parceiro_id, valor, data)
    res = await caixa_conta(dono, parceiro_id)
    return {"ok": True, "caixa": res}


async def caixa_polymarket_sync(dono: str, parceiro: str, dados: dict) -> dict:
    """Atualiza a Caixa da conta Polymarket com o que o sync leu da carteira (s397).

    Três escritas, numa transação:
      1. depósitos/saques/ajustes lidos na blockchain (`polymarket._caixa_movimentos`),
         cada um com o hash da transação em `ref`: o índice único `caixa_mov_ref` faz
         o sync regravar a lista inteira sem duplicar;
      2. o `inicial` (R$ 0 no 1º dia da carteira), só se a conta ainda não tem. A
         carteira nasceu vazia e a blockchain tem o histórico inteiro, então não há
         saldo a digitar nem aposta "presa no corte";
      3. a CONFERÊNCIA: o saldo observado (on-chain + a resgatar) contra o projetado,
         só quando um dos dois mudou desde a última (sem isso cada sync empilharia uma
         conferência igual). Se a TRAVA não fechou, a lista de transferências pode ter
         perdido um depósito: grava os movimentos que leu (são reais), mas NÃO confere.

    A conferência registra, não absorve (regra da Caixa): grava o projetado daquele
    momento e nunca o recalcula."""
    brt = timezone(timedelta(hours=-3))
    hoje = datetime.now(brt).date()
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            p = await conn.fetchrow(
                "SELECT id, casa, nome, arquivado, moeda FROM parceiros "
                "WHERE dono = $1 AND casa = 'Polymarket' AND nome = $2", dono, parceiro)
            if not p:
                return {"ok": False, "motivo": f"a conta {parceiro} não está cadastrada"}
            pid = p["id"]
            moeda = _moeda_conta(p)
            novos = 0
            for m in dados.get("movimentos") or []:
                st = await conn.execute(
                    "INSERT INTO caixa_mov (dono, parceiro_id, tipo, data, valor, obs, moeda, ref) "
                    "VALUES ($1,$2,$3,$4,$5,$6,$7,$8) "
                    "ON CONFLICT (parceiro_id, ref) WHERE ref IS NOT NULL DO NOTHING",
                    dono, pid, m["tipo"], date.fromisoformat(m["data"]),
                    Decimal(str(m["valor"])), (m.get("obs") or "")[:280], moeda, m["ref"])
                novos += int(st.split()[-1])
            if not await conn.fetchval(
                    "SELECT 1 FROM caixa_mov WHERE parceiro_id = $1 AND tipo = 'inicial'", pid):
                await conn.execute(
                    "INSERT INTO caixa_mov (dono, parceiro_id, tipo, data, valor, obs, "
                    "abertas_corte, moeda) VALUES ($1,$2,'inicial',$3,$4,$5,$6,$7)",
                    dono, pid, date.fromisoformat(dados["inicio"]), Decimal("0"),
                    "Início da carteira (automático)", [], moeda)
            trava = dados.get("trava") or {}
            if not trava.get("ok"):
                return {"ok": False, "novos": novos, "trava": trava,
                        "motivo": "a lista de transferências da blockchain não fechou com o "
                                  f"saldo da carteira (diferença US$ {trava.get('diferenca')})"}
            movs = [_caixa_mov_dict(r) for r in await conn.fetch(
                "SELECT * FROM caixa_mov WHERE dono = $1 AND parceiro_id = $2 "
                "ORDER BY data, id", dono, pid)]
            apostas = await _caixa_apostas(conn, dono, p["casa"], p["nome"])
            projetado = round(_caixa_projetar(movs, apostas, moeda, p["casa"])["disponivel"], 2)
            valor = round(float(dados["saldo"]), 2)
            ult = await conn.fetchrow(
                "SELECT valor, projetado FROM caixa_mov WHERE parceiro_id = $1 "
                "AND tipo = 'conferencia' ORDER BY criado_em DESC, id DESC LIMIT 1", pid)
            if not (ult and ult["projetado"] is not None
                    and float(ult["valor"]) == valor and float(ult["projetado"]) == projetado):
                await conn.execute(
                    "INSERT INTO caixa_mov (dono, parceiro_id, tipo, data, valor, obs, "
                    "projetado, moeda) VALUES ($1,$2,'conferencia',$3,$4,$5,$6,$7)",
                    dono, pid, hoje, Decimal(str(valor)),
                    "Automática: saldo da carteira na blockchain + a resgatar",
                    Decimal(str(projetado)), moeda)
    res = await caixa_conta(dono, pid)
    logger.info("caixa polymarket: dono=%s conta=%s novos=%d estado=%s div=%s",
                dono, pid, novos, res and res.get("estado"), res and res.get("divergencia"))
    return {"ok": True, "novos": novos, "trava": trava, "caixa": res}


def _caixa_valida(tipo: str, data: str, valor) -> tuple[str, float] | dict:
    """Fronteira comum de `caixa_lancar` e `caixa_editar_mov`. Duas validações que
    envelhecem separado seriam duas regras para o mesmo fato."""
    if tipo not in CAIXA_TIPOS:
        return {"ok": False, "motivo": "Tipo de lançamento inválido."}
    iso = _data_iso(data)
    if not iso:
        return {"ok": False, "motivo": "Data inválida."}
    try:
        valor = round(float(valor), 2)
    except (TypeError, ValueError):
        return {"ok": False, "motivo": "Valor inválido."}
    # Só o ajuste pode ser negativo (correção para baixo). Depósito e saque têm o
    # sinal no TIPO — aceitar negativo ali deixaria o mesmo fato com duas grafias.
    if tipo != "ajuste" and valor < 0:
        return {"ok": False, "motivo": "Valor não pode ser negativo."}
    if tipo in ("deposito", "saque") and valor == 0:
        return {"ok": False, "motivo": "Informe um valor maior que zero."}
    if abs(valor) > 100_000_000:
        return {"ok": False, "motivo": "Valor fora da faixa."}
    return iso, valor


def _hoje_caixa() -> str:
    """O "hoje" da Caixa, no fuso de BRASÍLIA (a data que o operador digita no modal).

    s453 (Jonathan, Cloudbet, 12/11/2026 23:54): `date.today()` no Railway é a data UTC.
    Entre 21h e meia-noite de Brasília ela já é AMANHÃ, o corte digitado (hoje em
    Brasília) parecia PASSADO e caía no ramo "piso" de `_caixa_abertas_ids`: o
    `abertas_corte` saiu vazio, as 11 apostas vivas tiveram o stake descontado duas
    vezes e a Caixa nasceu R$ 284,57 abaixo da casa. 19 ativações caíram nessa janela.
    """
    return datetime.now(timezone(timedelta(hours=-3))).date().isoformat()


def _caixa_abertas_ids(abertas: list[dict], corte: str, hoje: str, ate=None) -> list[int]:
    """Quais apostas ABERTAS já tinham tirado o stake da conta quando o saldo foi lido.

    PURA, para poder ser testada — e ela precisa ser, porque a regra ingênua está
    errada de um jeito que só aparece na conta de quem tem aposta futura:

    `data` no Sharpen é a data do EVENTO, não a da aposta. Uma aposta feita ONTEM
    para um jogo da PRÓXIMA SEMANA tem `data` DEPOIS do corte — e mesmo assim o
    stake dela já saiu da conta, logo já está descontado do saldo que o operador
    acabou de ler. Filtrar só por `data < corte` deixava essa aposta de fora, a
    projeção descontava o stake DE NOVO e a conta nascia com divergência.

    Duas situações, dois critérios:

      · corte = HOJE (o caminho que a tela recomenda) → TODA aposta aberta entra:
        se ela está aberta agora, o stake saiu antes de agora, ponto. É exato.
      · corte no PASSADO → não dá para reconstruir o que estava aberto naquele dia;
        entram as que PROVADAMENTE já existiam: evento anterior ao corte, ou linha
        que o Sharpen já tinha antes do corte (`criado_em`). É um piso, não o exato
        — e é por isso que o modal recomenda informar o saldo de hoje.
    """
    out = []
    for a in abertas:
        if (a.get("resultado") or "").strip() or _num(a.get("stake")) <= 0:
            continue
        criado = a.get("criado_em")
        # `ate` = o instante em que o saldo foi lido. Só o backfill passa isso: rodando
        # DEPOIS da ativação, sem esse corte ele adotaria apostas feitas mais tarde no
        # mesmo dia — cujo stake saiu DEPOIS da leitura — e inflaria a projeção. Na
        # ativação `ate` é None (o agora), e nenhuma aposta pode ser mais nova que ele.
        if ate is not None and criado is not None and criado > ate:
            continue
        if corte >= hoje:
            out.append(a["id"])
            continue
        criado_iso = _caixa_criado_iso(criado)
        if (_data_iso(a.get("data")) or "") < corte or (criado_iso and criado_iso < corte):
            out.append(a["id"])
    return out


def _caixa_liquidadas_ids(apostas: list[dict], corte: str, hoje: str) -> list[int]:
    """Quais apostas JÁ LIQUIDADAS na ativação o `_caixa_projetar` contaria de novo.

    PURA. O espelho do `_caixa_abertas_ids`: lá o stake da aberta saiu antes da leitura;
    aqui o RETORNO da liquidada já entrou. A janela da projeção é `data ≥ corte`, e `data` é
    a do EVENTO: aposta de hoje que já liquidou tem o lucro dentro do saldo que o operador
    acabou de digitar, e somá-lo seria contar duas vezes. Medido (s453): Jonathan CopaWin
    12/11, 8 apostas, −367,25 na 1ª conferência; 11 Caixas com o mesmo defeito.

    Só com corte = HOJE (Brasília): é o único caso em que "liquidada agora" prova
    "liquidada antes da leitura". Corte no passado não tem como saber quando cada uma liquidou.
    """
    if corte < hoje:
        return []
    out = []
    for a in apostas:
        if (a.get("resultado") or "").strip().upper() not in _RESULTADOS_VALIDOS:
            continue
        data_iso = _data_iso(a.get("data")) or _caixa_criado_iso(a.get("criado_em"))
        if data_iso and data_iso >= corte:
            out.append(a["id"])
    return out


async def _caixa_adotar_abertas_tardias(conn, dono: str, novas: list[tuple]) -> int:
    """Adota no `abertas_corte` a aposta que já estava viva no corte e só CHEGOU depois.

    `abertas_corte` mede o que o SHARPEN SABIA no instante da ativação — não o que a
    CASA TINHA. Entre a captura começar e o `/salvar` gravar existe uma janela de ~1
    minuto, e ligar a Caixa dentro dela grava uma lista VAZIA que nunca mais se revisita.
    Medido (s327, Betnacional / renanfernando01 [Richard]):

        03:17:32  Caixa ligada     → abertas_corte = []   (o banco não tinha aberta ainda)
        03:18:19  /salvar grava    → 3 apostas nascem ABERTAS: R$ 600,00
        03:18:35  Conferência      → projetado −599,00, e o Ajuste CIMENTOU os R$ 600,00

    O dinheiro sai da conta na casa, não no nosso banco. Uma linha que **nasce** aberta
    (logo, não liquidada quando foi capturada) e cuja captura (`criado_em`) é anterior à
    ativação estava, comprovadamente, viva quando o saldo foi lido — o stake já tinha
    saído. Não é heurística: a aposta não pode ter liquidado e desliquidado.

    Três travas:
      · só linha recém-INSERIDA (a que já existia na ativação, ou entrou na lista ou
        ficou fora por decisão do `_caixa_abertas_ids` — não se reabre aquilo);
      · a decisão é do próprio `_caixa_abertas_ids`, com `ate` = instante da ativação —
        um segundo critério aqui divergiria do original em silêncio;
      · a lista só CRESCE. Tirar id nenhum: quem já estava lá foi reconhecido na
        ativação, e removê-lo descontaria o stake duas vezes.

    Sem `criado_em` (import/sync, que caem no `NOW()` do INSERT) a linha nasce depois da
    ativação por construção e nunca é adotada.
    """
    if not novas:
        return 0
    hoje = _hoje_caixa()
    total = 0
    for casa, parceiro in {(c, p) for c, p, _ in novas}:
        ini = await conn.fetchrow(
            """SELECT m.id, m.data, m.criado_em, m.abertas_corte
                 FROM caixa_mov m JOIN parceiros p ON p.id = m.parceiro_id
                WHERE m.tipo = 'inicial' AND m.dono = $1 AND p.casa = $2 AND p.nome = $3
                ORDER BY m.criado_em DESC LIMIT 1""",
            dono, casa, parceiro)
        if not ini:
            continue                      # conta sem Caixa ligada: nada a fazer
        ja = {int(i) for i in (ini["abertas_corte"] or [])}
        # Só entra quem tem `criado_em` COMPARÁVEL com o instante da ativação: sem ele
        # (import/sync, que caem no NOW() do INSERT) não há prova de que a aposta
        # antecede o corte, e sem fuso a comparação levantaria TypeError dentro do
        # `/salvar` — derrubando a gravação inteira por causa de uma linha de caixa.
        candidatas = [a for c, p, a in novas
                      if (c, p) == (casa, parceiro)
                      and getattr(a.get("criado_em"), "tzinfo", None) is not None]
        if not candidatas:
            continue
        eleitas = _caixa_abertas_ids(candidatas, ini["data"].isoformat(), hoje,
                                     ate=ini["criado_em"])
        add = [i for i in eleitas if i not in ja]
        if not add:
            continue
        # s459 (auditoria de 17/11, ESCALA A8): UNIÃO no próprio UPDATE, nunca a lista lida
        # acima. Dois `/salvar` da mesma conta (Ficha + extrator) liam a mesma lista e o
        # segundo gravava por cima do primeiro: medido `[111]` em vez de `[111, 222]`, o
        # stake de uma aposta aberta sumia da projeção.
        await conn.execute(
            "UPDATE caixa_mov SET abertas_corte = (SELECT array_agg(DISTINCT x ORDER BY x) "
            "FROM unnest(COALESCE(abertas_corte, '{}'::int[]) || $1::int[]) x) WHERE id = $2",
            sorted(set(add)), ini["id"])
        total += len(add)
        logger.info("caixa: %d aposta(s) aberta(s) chegaram depois da ativação e entraram "
                    "no abertas_corte de %s / %s", len(add), casa, parceiro)
    return total


async def _caixa_abertas_no_corte(conn, dono: str, casa: str, parceiro: str,
                                  corte: str) -> list[int]:
    todas = await _caixa_apostas(conn, dono, casa, parceiro)
    return _caixa_abertas_ids(todas, corte, _hoje_caixa())


async def caixa_editar_mov(dono: str, mov_id: int, data: str, valor: float,
                           obs: str = "", transferencia: bool = False,
                           corretora_id=None, taxa=None) -> dict:
    """Edita um lançamento já gravado (data, valor e observação).

    O TIPO não muda: trocar um depósito em saque é apagar um fato e criar outro, e a
    tela reflete isso — o segmento de tipo some no modo edição.

    Duas conservações deliberadas:
      · `inicial` → a lista `abertas_corte` é REFEITA, porque mudar a data do corte
        muda quais apostas estavam abertas nele;
      · `conferencia` → o `projetado` é PRESERVADO. Ele registra o que o Sharpen
        projetava naquele dia; recalculá-lo com a projeção de hoje reescreveria o
        passado e apagaria a divergência que a conferência mediu.
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "SELECT c.tipo, c.parceiro_id, p.casa, p.nome, p.moeda FROM caixa_mov c "
                "JOIN parceiros p ON p.id = c.parceiro_id "
                "WHERE c.id = $1 AND c.dono = $2", mov_id, dono)
            if not row:
                return {"ok": False, "motivo": "Lançamento não encontrado."}
            v = _caixa_valida(row["tipo"], data, valor)
            if isinstance(v, dict):
                return v
            iso, valor = v
            # s398: a corretora e a taxa só mudam quando o formulário as manda
            # (`transferencia`). Um cliente antigo, sem esses campos, não pode apagar o
            # destino de um saque só por editar a data.
            if transferencia:
                tr = await _caixa_transf_valida(conn, dono, row, row["tipo"],
                                                corretora_id, taxa, valor)
                if isinstance(tr, dict):
                    return tr
                await conn.execute(
                    "UPDATE caixa_mov SET corretora_id = $1, taxa = $2 WHERE id = $3 AND dono = $4",
                    tr[0], None if tr[1] is None else Decimal(str(tr[1])), mov_id, dono)
            abertas = None
            if row["tipo"] == "inicial":
                abertas = await _caixa_abertas_no_corte(
                    conn, dono, row["casa"], row["nome"], iso)
            await conn.execute(
                "UPDATE caixa_mov SET data = $1, valor = $2, obs = $3, "
                "abertas_corte = CASE WHEN tipo = 'inicial' THEN $4::int[] ELSE abertas_corte END "
                "WHERE id = $5 AND dono = $6",
                date.fromisoformat(iso), Decimal(str(valor)),
                (obs or "").strip()[:280], abertas, mov_id, dono,
            )
    logger.info("caixa: editado #%s (%s) dono=%s valor=%.2f data=%s",
                mov_id, row["tipo"], dono, valor, iso)
    return {"ok": True, "tipo": row["tipo"],
            "caixa": await caixa_conta(dono, row["parceiro_id"])}


async def caixa_excluir_mov(dono: str, mov_id: int) -> dict:
    """Apaga um lançamento. Apagar o `inicial` DESLIGA a caixa (a projeção perde o
    corte) — a UI avisa; aqui a regra é só não deixar apagar de outro dono."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "DELETE FROM caixa_mov WHERE id = $1 AND dono = $2 RETURNING parceiro_id, tipo",
            mov_id, dono,
        )
    if not row:
        return {"ok": False, "motivo": "Lançamento não encontrado."}
    res = await caixa_conta(dono, row["parceiro_id"])
    return {"ok": True, "tipo": row["tipo"], "caixa": res}


async def _caixa_taxas_hoje(moedas: set[str]) -> dict[str, float | None]:
    """Cotação de HOJE de cada moeda → R$, para somar contas em outra moeda no total em
    reais. BRL é 1. Falha de rede ou moeda sem cotação devolve None para ela — quem chama
    deixa a conta FORA da soma, nunca a soma como se fosse real."""
    import cambio as _cambio
    hoje = datetime.now(timezone(timedelta(hours=-3))).date().isoformat()
    out: dict[str, float | None] = {"BRL": 1.0}
    for m in moedas:
        if m == "BRL":
            continue
        try:
            await _cambio.carregar(m, [hoje])
            out[m] = _cambio.cotacao(m, hoje)
        except Exception:
            logger.warning("caixa: sem cotação %s→BRL para %s", m, hoje)
            out[m] = None
    return out


async def caixa_visao(dono: str) -> dict:
    """Caixa de TODAS as contas do dono, agregada por casa — o Painel de Contas.

    Uma varredura só (bilhetes + lançamentos do dono), agrupada em memória: pedir
    conta por conta seria a mesma armadilha do câmbio da Polymarket (s247), com a
    latência e a chance de falha crescendo com o número de contas.

    Conta sem caixa configurada NÃO vira zero: entra com `ligada:false` e fica fora
    de toda soma, com o contador dizendo quantas faltam. Total que engole conta
    desconhecida mente com cara de exatidão.
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        parceiros = await conn.fetch(
            "SELECT id, casa, nome, arquivado, moeda FROM parceiros WHERE dono = $1", dono)
        movs = [(_caixa_mov_dict(r), r["parceiro_id"]) for r in await conn.fetch(
            "SELECT * FROM caixa_mov WHERE dono = $1 ORDER BY data, id", dono)]
        # `criado_em` é obrigatório: `_caixa_projetar` o usa como data efetiva quando a
        # aposta não tem data (aberta de casa cuja Data é a de resolução). Omiti-lo aqui
        # faria o Painel de Contas projetar DIFERENTE da tela da conta, com a mesma conta.
        apostas = await conn.fetch(
            "SELECT id, casa, parceiro, stake, odd, resultado, data, criado_em, stake_orig, moeda, "
            "cotacao, stake_freebet "
            "FROM bilhetes WHERE dono = $1", dono)

    por_conta: dict[int, list[dict]] = {}
    for m, pid in movs:
        por_conta.setdefault(pid, []).append(m)
    por_chave: dict[tuple, list[dict]] = {}
    for a in apostas:
        por_chave.setdefault((a["casa"], a["parceiro"]), []).append(dict(a))

    # Última CAPTURA da conta = maior `criado_em` entre os bilhetes dela. É agregação
    # do que já veio na varredura acima — nenhuma consulta nova, nenhum dado novo.
    #
    # ⚠️ O nome é `ultima_captura` e não `ultima_extracao` de propósito: o que se mede
    # aqui é quando o último BILHETE daquela conta foi gravado, não quando a extração
    # rodou. Uma extração que não achou bilhete novo não aparece — e é exatamente esse
    # o sinal que a tag `Parada há N dias` procura (conta ativa que parou de produzir).
    # Rotular de "extração" prometeria uma medição que este campo não faz.
    #
    # `criado_em` mistura tz-aware e naive na mesma coluna (linha antiga de import), e
    # comparar os dois levanta TypeError — a naive entra como UTC para o max valer.
    ultima: dict[tuple, datetime] = {}
    for a in apostas:
        ts = a["criado_em"]
        if not ts:
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        k = (a["casa"], a["parceiro"])
        if k not in ultima or ts > ultima[k]:
            ultima[k] = ts

    # Conta em outra moeda (s391): a caixa dela roda na moeda DELA, e cada linha leva o valor
    # nessa moeda. As SOMAS (por casa e total) são em R$, então a conta entra nelas convertida
    # pela cotação de HOJE — aproximação, e a tela diz isso (`aproximado`). Sem cotação, a
    # conta fica FORA da soma e é contada em `sem_cotacao`: nunca somar USDT como real.
    taxas = await _caixa_taxas_hoje({_moeda_conta(p) for p in parceiros})

    contas, casas = [], {}
    tot = {"banca": 0.0, "disponivel": 0.0, "aberto": 0.0,
           "contas": 0, "ligadas": 0, "sem_caixa": 0, "a_conferir": 0, "batidas": 0,
           "aproximado": 0, "sem_cotacao": 0}
    for p in parceiros:
        moeda = _moeda_conta(p)
        movs_p = por_conta.get(p["id"], [])
        aps_p = por_chave.get((p["casa"], p["nome"]), [])
        # s477: o mesmo câmbio cruzado da tela da conta, senão o Painel discorda dela.
        cz = await _caixa_cruzado(moeda, movs_p, aps_p) if movs_p else None
        res = _caixa_projetar(movs_p, aps_p, moeda, p["casa"], cruzado=cz)
        taxa = taxas.get(moeda)
        uc = ultima.get((p["casa"], p["nome"]))
        linha = {
            "parceiro_id": p["id"], "casa": p["casa"], "parceiro": p["nome"],
            "arquivado": p["arquivado"], "ligada": res["ligada"], "estado": res["estado"],
            "banca": res["banca"], "disponivel": res["disponivel"],
            "aberto": res["aberto"], "divergencia": res["divergencia"],
            "conferencia": res["conferencia"],
            "ultima_captura": uc.isoformat() if uc else None,
            "moeda": moeda,
            # Valores em R$ para as somas. Em BRL são os mesmos; em outra moeda, convertidos
            # pela cotação de hoje; sem cotação, None (a conta não entra na soma).
            **{k + "_brl": (round(res[k] * taxa, 2) if taxa else None)
               for k in ("banca", "disponivel", "aberto")},
        }
        contas.append(linha)
        if p["arquivado"]:
            continue   # arquivada não entra na banca: é conta fora de operação
        c = casas.setdefault(p["casa"], {
            "casa": p["casa"], "contas": 0, "ligadas": 0, "sem_caixa": 0,
            "banca": 0.0, "disponivel": 0.0, "aberto": 0.0, "a_conferir": 0,
            # `batidas` = contas cujo saldo foi CONFERIDO contra a casa e bateu. É o que
            # separa, na tela, o saldo "batido" do meramente "calculado".
            "batidas": 0, "conferencia": None})
        c["contas"] += 1
        tot["contas"] += 1
        if not res["ligada"]:
            c["sem_caixa"] += 1; tot["sem_caixa"] += 1
            continue
        c["ligadas"] += 1; tot["ligadas"] += 1
        if not taxa:
            c["sem_cotacao"] = c.get("sem_cotacao", 0) + 1; tot["sem_cotacao"] += 1
        else:
            if moeda != "BRL":
                c["aproximado"] = c.get("aproximado", 0) + 1; tot["aproximado"] += 1
            for k in ("banca", "disponivel", "aberto"):
                v = res[k] * taxa
                c[k] += v; tot[k] += v
        if res["estado"] == "divergente":
            c["a_conferir"] += 1; tot["a_conferir"] += 1
        if res["estado"] == "confere":
            c["batidas"] += 1; tot["batidas"] = tot.get("batidas", 0) + 1
        conf = res.get("conferencia")
        if conf and (c["conferencia"] is None or conf["data"] > c["conferencia"]):
            c["conferencia"] = conf["data"]

    for c in casas.values():
        for k in ("banca", "disponivel", "aberto"):
            c[k] = round(c[k], 2)
    for k in ("banca", "disponivel", "aberto"):
        tot[k] = round(tot[k], 2)
    lista = sorted(casas.values(), key=lambda c: (-c["banca"], c["casa"]))
    return {"casas": lista, "contas": contas, "totais": tot}


# ── Corretoras e câmbio (s398, passo 6 do `docs/PLANO_MOEDA_POR_CONTA.md`) ──────────────
#
# A corretora guarda moeda (USDT, USD…) entre uma casa e outra, e é nela que o dono troca a
# moeda por real. O saldo dela é DERIVADO, como o da Caixa: saldo inicial por moeda +
# transferências das casas (o mesmo lançamento de Caixa, visto do outro lado) + compras −
# vendas ± ajustes. O câmbio do dono sai do `app/bolso.py`.

CORRETORA_TIPOS = ("inicial", "compra", "venda", "ajuste")


def _corretora_valida(tipo: str, data: str, moeda: str, valor,
                      valor_brl=None) -> tuple | dict:
    """Fronteira comum de lançar e editar na corretora."""
    import cambio as _cambio
    if tipo not in CORRETORA_TIPOS:
        return {"ok": False, "motivo": "Tipo de lançamento inválido."}
    iso = _data_iso(data)
    if not iso:
        return {"ok": False, "motivo": "Data inválida."}
    moeda = (moeda or "").strip().upper()
    if moeda not in _cambio.MOEDAS or moeda == "BRL":
        return {"ok": False, "motivo": "Moeda inválida: a corretora guarda moeda estrangeira."}
    try:
        valor = round(float(valor), 2)
    except (TypeError, ValueError):
        return {"ok": False, "motivo": "Valor inválido."}
    if tipo != "ajuste" and valor < 0:
        return {"ok": False, "motivo": "Valor não pode ser negativo."}
    if tipo in ("compra", "venda") and valor == 0:
        return {"ok": False, "motivo": "Informe a quantidade."}
    brl = None
    if tipo in ("compra", "venda"):
        try:
            brl = round(float(valor_brl), 2)
        except (TypeError, ValueError):
            return {"ok": False, "motivo": "Informe o valor em R$."}
        if brl <= 0:
            return {"ok": False, "motivo": "Informe o valor em R$."}
    if abs(valor) > 100_000_000 or (brl or 0) > 1_000_000_000:
        return {"ok": False, "motivo": "Valor fora da faixa."}
    return iso, moeda, valor, brl


def _corretora_dict(r) -> dict:
    arq = r["arquivada_em"]
    return {"id": r["id"], "nome": r["nome"],
            "arquivada": arq is not None,
            "arquivada_em": arq.isoformat() if arq is not None else None}


def _corretora_mov_dict(r) -> dict:
    d, criado = r["data"], r["criado_em"]
    return {"id": r["id"], "corretora_id": r["corretora_id"], "tipo": r["tipo"],
            "data": d.isoformat() if hasattr(d, "isoformat") else str(d),
            "moeda": r["moeda"], "valor": float(r["valor"]),
            "valor_brl": None if r["valor_brl"] is None else float(r["valor_brl"]),
            "obs": r["obs"] or "",
            "criado_em": criado.isoformat() if hasattr(criado, "isoformat") else str(criado)}


async def corretora_criar(dono: str, nome: str) -> dict:
    nome = (nome or "").strip()[:60]
    if not nome:
        return {"ok": False, "motivo": "Informe o nome da corretora."}
    pool = await get_pool()
    async with pool.acquire() as conn:
        ja = await conn.fetchrow(
            "SELECT id, arquivada_em FROM corretoras WHERE dono = $1 AND lower(nome) = lower($2)",
            dono, nome)
        if ja:
            if ja["arquivada_em"] is not None:
                # Recriar uma arquivada a devolve, com o saldo dela: é a mesma corretora.
                await conn.execute("UPDATE corretoras SET arquivada_em = NULL WHERE id = $1", ja["id"])
                return {"ok": True, "id": ja["id"], "reativada": True}
            return {"ok": False, "motivo": "Já existe uma corretora com esse nome."}
        cid = await conn.fetchval(
            "INSERT INTO corretoras (dono, nome) VALUES ($1, $2) RETURNING id", dono, nome)
    return {"ok": True, "id": cid}


async def corretora_editar(dono: str, corretora_id: int, nome: str) -> dict:
    nome = (nome or "").strip()[:60]
    if not nome:
        return {"ok": False, "motivo": "Informe o nome da corretora."}
    pool = await get_pool()
    async with pool.acquire() as conn:
        outra = await conn.fetchval(
            "SELECT id FROM corretoras WHERE dono = $1 AND lower(nome) = lower($2) AND id <> $3",
            dono, nome, corretora_id)
        if outra:
            return {"ok": False, "motivo": "Já existe uma corretora com esse nome."}
        st = await conn.execute("UPDATE corretoras SET nome = $1 WHERE id = $2 AND dono = $3",
                                nome, corretora_id, dono)
    if st.split()[-1] != "1":
        return {"ok": False, "motivo": "Corretora não encontrada."}
    return {"ok": True}


async def corretora_arquivar(dono: str, corretora_id: int, arquivar: bool) -> dict:
    """Arquivar tira a corretora da tela e dos destinos de saque; não mexe no saldo."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        st = await conn.execute(
            "UPDATE corretoras SET arquivada_em = CASE WHEN $1 THEN COALESCE(arquivada_em, NOW()) "
            "ELSE NULL END WHERE id = $2 AND dono = $3", arquivar, corretora_id, dono)
    if st.split()[-1] != "1":
        return {"ok": False, "motivo": "Corretora não encontrada."}
    return {"ok": True}


async def corretora_excluir(dono: str, corretora_id: int) -> dict:
    """Só sem movimento nenhum: o saldo de uma corretora é feito dos lançamentos dela e das
    transferências das casas. Com histórico, o caminho é arquivar."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            n = await conn.fetchval(
                "SELECT (SELECT COUNT(*) FROM corretora_mov WHERE corretora_id = $1 AND dono = $2)"
                " + (SELECT COUNT(*) FROM caixa_mov WHERE corretora_id = $1 AND dono = $2)",
                corretora_id, dono)
            if n:
                return {"ok": False, "motivo": f"A corretora tem {n} lançamento(s). Arquive em vez de excluir."}
            st = await conn.execute("DELETE FROM corretoras WHERE id = $1 AND dono = $2",
                                    corretora_id, dono)
    if st.split()[-1] != "1":
        return {"ok": False, "motivo": "Corretora não encontrada."}
    return {"ok": True}


async def corretora_lancar(dono: str, corretora_id: int, tipo: str, data: str, moeda: str,
                           valor, valor_brl=None, obs: str = "") -> dict:
    tipo = (tipo or "").strip().lower()
    v = _corretora_valida(tipo, data, moeda, valor, valor_brl)
    if isinstance(v, dict):
        return v
    iso, moeda, valor, brl = v
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            ok = await conn.fetchval("SELECT 1 FROM corretoras WHERE id = $1 AND dono = $2",
                                     corretora_id, dono)
            if not ok:
                return {"ok": False, "motivo": "Corretora não encontrada."}
            if tipo == "inicial":
                # Um saldo inicial por moeda: informar de novo SUBSTITUI (é o corte dela).
                await conn.execute(
                    "DELETE FROM corretora_mov WHERE corretora_id = $1 AND dono = $2 "
                    "AND tipo = 'inicial' AND moeda = $3", corretora_id, dono, moeda)
            # Argumento no TIPO da coluna (o asyncpg não converte): DATE e NUMERIC.
            await conn.execute(
                "INSERT INTO corretora_mov (dono, corretora_id, tipo, data, moeda, valor, "
                "valor_brl, obs) VALUES ($1,$2,$3,$4,$5,$6,$7,$8)",
                dono, corretora_id, tipo, date.fromisoformat(iso), moeda, Decimal(str(valor)),
                None if brl is None else Decimal(str(brl)), (obs or "").strip()[:280])
    logger.info("corretora: %s dono=%s corretora=%s %s %.2f brl=%s data=%s",
                tipo, dono, corretora_id, moeda, valor, brl, iso)
    return {"ok": True}


async def corretora_editar_mov(dono: str, mov_id: int, data: str, valor,
                               valor_brl=None, obs: str = "") -> dict:
    """Edita data, quantidade, R$ e observação. Tipo e moeda não mudam (são o fato)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT tipo, moeda FROM corretora_mov WHERE id = $1 AND dono = $2", mov_id, dono)
        if not row:
            return {"ok": False, "motivo": "Lançamento não encontrado."}
        v = _corretora_valida(row["tipo"], data, row["moeda"], valor, valor_brl)
        if isinstance(v, dict):
            return v
        iso, _m, valor, brl = v
        await conn.execute(
            "UPDATE corretora_mov SET data = $1, valor = $2, valor_brl = $3, obs = $4 "
            "WHERE id = $5 AND dono = $6",
            date.fromisoformat(iso), Decimal(str(valor)),
            None if brl is None else Decimal(str(brl)), (obs or "").strip()[:280], mov_id, dono)
    return {"ok": True}


async def corretora_excluir_mov(dono: str, mov_id: int) -> dict:
    pool = await get_pool()
    async with pool.acquire() as conn:
        st = await conn.execute("DELETE FROM corretora_mov WHERE id = $1 AND dono = $2",
                                mov_id, dono)
    if st.split()[-1] != "1":
        return {"ok": False, "motivo": "Lançamento não encontrado."}
    return {"ok": True}


async def _caixa_transf_valida(conn, dono: str, p, tipo: str, corretora_id, taxa,
                               valor: float) -> tuple | dict:
    """Destino do saque / origem do depósito e a taxa da transferência (s398).

    Só em conta de outra moeda (a corretora guarda moeda estrangeira) e só em saque ou
    depósito. A taxa é opcional e só existe com corretora: sem corretora não há
    transferência, e a taxa não teria de onde sair."""
    if corretora_id in (None, "", 0):
        return None, None
    if tipo not in ("saque", "deposito"):
        return {"ok": False, "motivo": "Só saque e depósito têm corretora."}
    if _moeda_conta(p) == "BRL":
        return {"ok": False, "motivo": "Conta em R$ não transfere para corretora."}
    try:
        corretora_id = int(corretora_id)
    except (TypeError, ValueError):
        return {"ok": False, "motivo": "Corretora inválida."}
    ok = await conn.fetchval("SELECT 1 FROM corretoras WHERE id = $1 AND dono = $2",
                             corretora_id, dono)
    if not ok:
        return {"ok": False, "motivo": "Corretora não encontrada."}
    if taxa in (None, ""):
        return corretora_id, None
    try:
        taxa = round(float(taxa), 2)
    except (TypeError, ValueError):
        return {"ok": False, "motivo": "Taxa inválida."}
    if taxa < 0:
        return {"ok": False, "motivo": "A taxa não pode ser negativa."}
    if tipo == "saque" and taxa >= valor:
        return {"ok": False, "motivo": "A taxa não pode ser maior que o saque."}
    return corretora_id, (taxa or None)


async def cambio_visao(dono: str) -> dict:
    """Bolsos de câmbio + corretoras do dono, numa varredura só (a regra da s247).

    Para cada conta de casa em outra moeda, a MESMA projeção da Caixa (`_caixa_projetar`)
    devolve os eventos que mexeram no saldo; as corretoras somam os lançamentos delas e as
    transferências; o `bolso.montar_bolsos` aplica o custo médio. Cotação que falta (rede,
    dia sem candle) não vira zero: o bolso conta e a tela diz."""
    import bolso as _bolso
    import cambio as _cambio
    pool = await get_pool()
    async with pool.acquire() as conn:
        parceiros = await conn.fetch(
            "SELECT id, casa, nome, arquivado, moeda FROM parceiros WHERE dono = $1 "
            "AND COALESCE(moeda, 'BRL') <> 'BRL'", dono)
        movs = [_caixa_mov_dict(r) | {"parceiro_id": r["parceiro_id"]} for r in await conn.fetch(
            "SELECT * FROM caixa_mov WHERE dono = $1 ORDER BY data, id", dono)]
        apostas = await conn.fetch(
            "SELECT b.id, b.casa, b.parceiro, b.stake, b.odd, b.resultado, b.data, b.criado_em, "
            "b.stake_orig, b.moeda, b.cotacao, b.stake_freebet FROM bilhetes b "
            "JOIN parceiros p ON p.dono = b.dono AND p.casa = b.casa AND p.nome = b.parceiro "
            "WHERE b.dono = $1 AND COALESCE(p.moeda, 'BRL') <> 'BRL'", dono)
        corretoras = [_corretora_dict(r) for r in await conn.fetch(
            "SELECT * FROM corretoras WHERE dono = $1 ORDER BY lower(nome)", dono)]
        cmovs = [_corretora_mov_dict(r) for r in await conn.fetch(
            "SELECT * FROM corretora_mov WHERE dono = $1 ORDER BY data, id", dono)]

    pmap = {p["id"]: p for p in parceiros}
    por_conta: dict[int, list] = {}
    for m in movs:
        por_conta.setdefault(m["parceiro_id"], []).append(m)
    por_chave: dict[tuple, list] = {}
    for a in apostas:
        por_chave.setdefault((a["casa"], a["parceiro"]), []).append(dict(a))

    contas = []
    for p in parceiros:
        moeda = _moeda_conta(p)
        ev: list = []
        res = _caixa_projetar(por_conta.get(p["id"], []),
                              por_chave.get((p["casa"], p["nome"]), []), moeda, p["casa"], ev)
        contas.append({"parceiro_id": p["id"], "casa": p["casa"], "parceiro": p["nome"],
                       "arquivado": p["arquivado"], "moeda": moeda, "ligada": res["ligada"],
                       "banca": res["banca"], "eventos": ev,
                       "rotulo": f'{p["casa"]} · {p["nome"]}'})

    nomes = {c["id"]: c["nome"] for c in corretoras}
    transf = []
    for m in movs:
        if m.get("corretora_id") is None:
            continue
        p = pmap.get(m["parceiro_id"])
        if not p:
            continue
        transf.append({"mov_id": m["id"], "corretora_id": m["corretora_id"], "tipo": m["tipo"],
                       "data": m["data"], "valor": m["valor"], "taxa": m.get("taxa"),
                       "moeda": (m.get("moeda") or _moeda_conta(p)).upper(),
                       "parceiro_id": p["id"],
                       "rotulo": f'{p["casa"]} · {p["nome"]}'})
    for m in cmovs:
        m["rotulo"] = nomes.get(m["corretora_id"], "")

    # Cotações: as datas que o bolso vai pedir, por moeda, carregadas UMA vez por moeda.
    datas: dict[str, set] = {}
    for c in contas:
        if not c["ligada"]:
            continue
        for e in c["eventos"]:
            if e.get("data"):
                datas.setdefault(c["moeda"], set()).add(str(e["data"])[:10])
    for t in transf:
        datas.setdefault(t["moeda"], set()).add(str(t["data"])[:10])
    for m in cmovs:
        datas.setdefault(m["moeda"], set()).add(m["data"])
    falhou: set = set()
    for moeda, isos in datas.items():
        try:
            await _cambio.carregar(moeda, sorted(isos))
        except Exception:
            logger.warning("cambio: sem cotações %s para o bolso de %s", moeda, dono)
            falhou.add(moeda)

    def cot_dia(moeda, iso):
        if moeda in falhou or not iso:
            return None
        try:
            return _cambio.cotacao(moeda, str(iso)[:10])
        except Exception:
            return None

    hoje = await _caixa_taxas_hoje(set(datas) | {c["moeda"] for c in contas})
    bolsos = _bolso.montar_bolsos(contas, cmovs, transf, cot_dia, hoje)
    saldos = _bolso.saldos_corretoras(cmovs, transf)
    for c in corretoras:
        c["saldos"] = {m: v for (cid, m), v in saldos.items() if cid == c["id"]}
        c["movimentos"] = [m for m in cmovs if m["corretora_id"] == c["id"]]
        c["transferencias"] = [t for t in transf if t["corretora_id"] == c["id"]]
    return {"bolsos": bolsos, "corretoras": corretoras,
            "cotacoes_hoje": {m: v for m, v in hoje.items() if m != "BRL"}}


async def dashboard_rows(donos: list[str]) -> list[dict]:
    """Feed do Betting Dashboard no MESMO contrato do Code.gs/Apps Script.

    Monta do Postgres (fonte única) o array que o dashboard client-side consome.
    Recebe uma LISTA de donos — para um DONO supervisor, é ele + os operadores
    dele, consolidando as bases num só feed; cada linha leva o campo `operador`
    (= o dono daquela linha) para o filtro de operador no front. Espelha os
    filtros do getData() da planilha:
      - resultado ∈ {W,L,V,HW,HL};
      - stake > 0;
      - P/L numérico (aposta aberta, P/L None, fica de fora);
      - data conversível para ISO.
    Inclui Polymarket (todas as linhas do banco). `conta`/`fornecedor` saem do
    parceiro "Conta [Fornecedor]"; `lucro` = P/L derivado (calcular_pl).

    APOSTAS ABERTAS (sessão 215): linha com `resultado` VAZIO sai no feed marcada
    `resultado='ABERTA'` e `lucro=0`, no MESMO contrato das demais. Antes elas eram
    descartadas aqui, e o front (que já tinha o split `DADOS` × `DADOS_ABERTAS`)
    nunca recebia nada — a lista de Apostas e a tela "Em Aberto" ficavam cegas para
    o que a captura passou a importar. `lucro=0` é seguro porque `aplicarFeed`
    separa ABERTA de tudo o que alimenta métrica: nenhum KPI/gráfico as soma.
    `resultado` preenchido mas fora de {W,L,V,HW,HL} continua sendo lixo → descarte.
    """
    # s459 (auditoria de 17/11, ESCALA A1): a transformação linha a linha (2,4 s para 60 mil
    # linhas, medido) rodava no event loop e travava TODOS os usuários enquanto um carregava a
    # base. Agora roda numa thread; a leitura do banco segue assíncrona.
    out = []
    for dono in donos:
        rows = await export_bilhetes(dono)
        out += await asyncio.to_thread(_linhas_do_feed, rows, dono)
    return out


def _linhas_do_feed(rows, dono: str) -> list[dict]:
    """O miolo síncrono do `dashboard_rows` (roda fora do event loop)."""
    out = []
    if True:
        for r in rows:
            resultado = (r.get("resultado") or "").strip().upper()
            aberta = not resultado
            if not aberta and resultado not in _RESULTADOS_VALIDOS:
                continue
            stake = _num(r.get("stake"))
            if stake <= 0:
                continue
            if aberta:
                resultado, lucro = "ABERTA", 0.0
            else:
                lucro = calcular_pl(r.get("stake"), r.get("odd"), resultado,
                                    r.get("stake_freebet"))
                if lucro is None:
                    continue
            data_iso = _data_iso(r.get("data"))
            if not data_iso:
                continue
            parceiro = (r.get("parceiro") or "").strip()
            conta, fornecedor = parceiro, ""
            m = _PARCEIRO_RE.match(parceiro)
            if m:
                conta, fornecedor = m.group(1).strip(), m.group(2).strip()
            linha = {
                # id da linha no Postgres — usado pela página de Apostas do dashboard
                # para editar/deletar (PATCH/DELETE /bilhetes/{id}). Linhas da planilha
                # ao vivo (dashboard_rows_ao_vivo) não têm id → chegam sem esta chave e
                # o front trata como não-editável.
                "id": r.get("id"),
                "data": data_iso,
                "esporte": (r.get("esporte") or "").strip(),
                "tipster": (r.get("tipster") or "").strip(),
                "casa": (r.get("casa") or "").strip(),
                "parceiro": parceiro,
                "conta": conta,
                "fornecedor": fornecedor,
                "aposta": (r.get("aposta") or "").strip(),
                "descricao": (r.get("descricao") or "").strip(),
                "stake": stake,
                "odd": _num(r.get("odd")),
                "resultado": resultado,
                "lucro": lucro,
                "operador": dono,
            }
            # FREEBET (s392, `MASTER_RESULTADO §5.8`): só nas linhas que têm, como a moeda
            # abaixo. O front transforma `stake` em dinheiro real para turnover/ROI e guarda o
            # valor apostado em `stake_cheio` para exibir e editar (`aplicarFeed`).
            _fb = _freebet_valida(r.get("stake_freebet"), stake)
            if _fb:
                linha["stake_freebet"] = _fb
            # Moeda da CONTA (s391): só nas linhas convertidas, para a Base Completa
            # mostrar o valor original sob o R$. Linha em real não carrega nada, e o feed
            # (~toda a base) não engorda por uma coluna que quase ninguém tem.
            if r.get("moeda") and r.get("stake_orig") is not None:
                linha["moeda"] = r["moeda"]
                linha["stake_orig"] = float(r["stake_orig"])
                # Mesma régua da grade (`_pl_na_moeda_original`); aberta não tem P/L.
                if not aberta:
                    linha["lucro_orig"] = _pl_na_moeda_original(r)
            # `criado_em` SÓ nas abertas: a tela "Em Aberto" mede há quanto tempo a
            # aposta está parada (o mesmo sinal de 48h+ do Início). Carimbar as ~30k
            # encerradas custaria ~1MB de feed sem nenhum consumidor.
            if aberta and r.get("criado_em"):
                linha["criado_em"] = r["criado_em"]
            out.append(linha)
    return out


async def list_tipsters(dono: str) -> list[str]:
    """Tipsters distintos já usados por este dono — alimenta o autocomplete da grade."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT DISTINCT tipster FROM bilhetes "
            "WHERE dono = $1 AND tipster IS NOT NULL AND tipster <> '' "
            "ORDER BY tipster",
            dono,
        )
    return [r["tipster"] for r in rows]


async def list_esportes(dono: str) -> list[str]:
    """Esportes distintos já usados por este dono — alimenta o autocomplete do editor."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT DISTINCT esporte FROM bilhetes "
            "WHERE dono = $1 AND esporte IS NOT NULL AND esporte <> '' "
            "ORDER BY esporte",
            dono,
        )
    return [r["esporte"] for r in rows]


async def list_mercados(dono: str) -> list[dict]:
    """Mercados (coluna `Aposta`) já usados por este dono, do mais para o menos frequente.

    Irmão de `list_esportes`, com uma diferença que é o ponto do recurso: devolve a
    CONTAGEM junto. O menu de duplo-clique da grade mostra os favoritos do operador, e
    "favorito" aqui é medido pelo uso — ninguém marca nada à mão.

    A ordem é por frequência (desempate alfabético, senão dois mercados de mesma
    contagem trocariam de lugar entre uma carga e outra). O menu completo — este ∪ a
    taxonomia do MASTER, via `/taxonomia` — é montado no cliente.
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT aposta, COUNT(*) AS n FROM bilhetes "
            "WHERE dono = $1 AND aposta IS NOT NULL AND aposta <> '' "
            "GROUP BY aposta ORDER BY n DESC, aposta ASC",
            dono,
        )
    return [{"nome": r["aposta"], "n": r["n"]} for r in rows]


# Campos cujo valor a captura REESCREVE enquanto a aposta não liquida (ver o `ON CONFLICT`
# de `upsert_bilhetes`: com `extraction_state = 'aberta'`, odd/data/stake são refrescados
# por qualquer reenvio).
_CAMPOS_VOLATEIS = frozenset({"data", "odd", "stake"})


async def flags_pos_edicao(bilhete_id: int, dono: str, campos: set[str]) -> dict:
    """Duas coisas que a TELA precisa dizer depois de salvar — e que só o banco sabe.

    `sem_codigo` (quando `aposta` foi editada): o bilhete não tem código visível, então
    `aposta` está no hash da assinatura (`_SIG_COLS`). A edição já recalcula, mas a próxima
    captura da casa gera a assinatura do nome ANTIGO, não colide, e o UPSERT insere uma
    SEGUNDA linha em vez de deduplicar.

    `volatil` (quando data/odd/stake foram editados): a linha continua `aberta` e não é
    `manual`, então o próximo envio do robô refresca esses campos e **desfaz a edição sem
    aviso** — a tela aceita, salva, e o valor antigo volta. Corrigir isso é NA FONTE, ou
    depois da liquidação (o congelamento só começa quando a linha resolve).

    As duas são só AVISO: nada aqui bloqueia nem altera o que foi gravado. Uma consulta
    só, e apenas quando os campos editados interessam. Bilhete de outro dono → `{}`, para
    a tela não inventar aviso sobre linha que não é dela.
    """
    quer_codigo = "aposta" in campos
    quer_volatil = bool(_CAMPOS_VOLATEIS & campos)
    if not (quer_codigo or quer_volatil):
        return {}
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT codigo_bilhete, extraction_state, origem FROM bilhetes "
            "WHERE id = $1 AND dono = $2",
            bilhete_id, dono,
        )
    if not row:
        return {}
    out: dict = {}
    if quer_codigo:
        out["sem_codigo"] = not (row["codigo_bilhete"] or "").strip()
    if quer_volatil:
        # Lido DEPOIS do update de propósito: completar a odd de uma aposta sem odd promove
        # a linha para 'resolvida' na mesma chamada, e aí o aviso seria falso.
        out["volatil"] = (row["extraction_state"] == "aberta"
                          and (row["origem"] or "") != "manual")
    return out


async def get_ativos_tipster(dono: str, codigos: list[str]) -> dict[str, str]:
    """Tipster salvo para posições ativas Polymarket (codigo → tipster), deste dono."""
    if not codigos:
        return {}
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT codigo, tipster FROM polymarket_ativos_tipster "
            "WHERE dono = $1 AND codigo = ANY($2::text[])",
            dono, codigos,
        )
    return {r["codigo"]: r["tipster"] for r in rows}


async def set_ativo_tipster(dono: str, codigo: str, tipster: str) -> None:
    """Salva (ou limpa) o tipster de uma posição ativa Polymarket."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO polymarket_ativos_tipster (dono, codigo, tipster)
               VALUES ($1, $2, $3)
               ON CONFLICT (dono, codigo) DO UPDATE
                   SET tipster = EXCLUDED.tipster, atualizado_em = NOW()""",
            dono, codigo, tipster,
        )


async def get_tipster_por_codigo(dono: str, casa: str, parceiro: str,
                                 codigos: list[str]) -> dict[str, str]:
    """codigo_bilhete → tipster já gravado na conta (só os não vazios)."""
    if not codigos:
        return {}
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT codigo_bilhete, tipster FROM bilhetes "
            "WHERE dono = $1 AND casa = $2 AND parceiro = $3 "
            "AND codigo_bilhete = ANY($4::text[]) AND COALESCE(tipster,'') <> ''",
            dono, casa, parceiro, codigos,
        )
    return {r["codigo_bilhete"]: r["tipster"] for r in rows}


async def polymarket_conta_em_usd(dono: str, parceiro: str) -> bool:
    """Põe em USD a conta Polymarket que o sync está gravando. True se mudou agora.

    A carteira é em dólar e o sync grava a origem em dólar de toda aposta
    (`polymarket._origem_usd`), então a conta é USD por fato, não por escolha: a grade
    passa a mostrar o valor original e a Caixa roda em dólar (s397). Ao contrário da
    troca de moeda feita à mão (s391, "vale daqui para frente"), aqui nada fica para
    trás: o mesmo sync refresca a origem do histórico inteiro."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        st = await conn.execute(
            "UPDATE parceiros SET moeda = 'USD' "
            "WHERE dono = $1 AND casa = 'Polymarket' AND nome = $2 AND moeda <> 'USD'",
            dono, parceiro,
        )
    return int(st.split()[-1]) > 0          # "UPDATE n"


async def remover_bilhetes_supersedidos(dono: str, casa: str, parceiro: str,
                                        cids: list[str]) -> list[dict]:
    """Apaga a linha de código CRU (`cid`) de um mercado que passou a ser fatiado
    (`cid__0`, `cid__1`, …), devolvendo as linhas apagadas.

    Por que existe: no Polymarket o código do bilhete depende de QUANTAS compras o
    mercado tem — 1 compra grava `cid`, e quando entra a 2ª o coletor passa a emitir
    `cid__i`. A linha antiga então nunca mais é alcançada por um UPSERT: vira fantasma,
    congelada no estado em que estava (tipicamente "aberta", esperando um resultado que
    jamais chega) e contando como aposta a mais. Ela é duplicata de uma das fatias.

    A remoção é auto-verificável no próprio SQL: só apaga o código cru se JÁ existirem
    fatias irmãs dele na mesma conta (`split_part` em vez de `LIKE`, que trataria o `_`
    do sufixo como curinga). Se o upsert das fatias falhou, nada é apagado.
    Fase 7 (s438): a linha sai pela lixeira, como toda exclusão de aposta."""
    if not cids:
        return []
    pool = await get_pool()
    async with pool.acquire() as conn:
        return await _mover_para_lixeira(
            conn,
            """b.dono = $1 AND b.casa = $2 AND b.parceiro = $3
               AND b.codigo_bilhete = ANY($4::text[])
               AND EXISTS (SELECT 1 FROM bilhetes s
                           WHERE s.dono = b.dono AND s.casa = b.casa
                             AND s.parceiro = b.parceiro
                             AND s.codigo_bilhete <> b.codigo_bilhete
                             AND split_part(s.codigo_bilhete, '__', 1) = b.codigo_bilhete)""",
            [dono, casa, parceiro, cids], "fatia duplicada da Polymarket (automático)")


async def limpar_ativos_tipster(dono: str, codigos: list[str]) -> int:
    """Apaga as linhas de tipster de ativas que já migraram para `bilhetes` (a aposta
    resolveu). Sem isso, o carry-over reinjetaria o tipster antigo a cada re-sync,
    sobrescrevendo uma edição feita na grade; e a tabela cresceria sem limite."""
    if not codigos:
        return 0
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "DELETE FROM polymarket_ativos_tipster "
            "WHERE dono = $1 AND codigo = ANY($2::text[])",
            dono, codigos,
        )
    return int(result.split()[-1])




# ── Tipsters — cadastro (Perfil de Tipster, Fatia 0) ──────────────────────────
# NÃO confundir com list_tipsters() acima, que devolve os NOMES distintos já usados
# nos bilhetes (autocomplete da grade). As funções abaixo gerem a TABELA `tipsters`
# (o cadastro em si). Espelham o CRUD de parceiros. Ver docs/PLANO_TIPSTER.md.

async def garantir_tipster(dono: str, nome: str) -> None:
    """Auto-cadastro: garante que o tipster existe na tabela no instante em que o nome
    é digitado num bilhete. DO NOTHING → não duplica nem ressuscita um arquivado.
    Best-effort: nunca deve derrubar a escrita do bilhete que a disparou."""
    nome = (nome or "").strip()
    if not nome:
        return
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO tipsters (dono, nome) VALUES ($1, $2) "
                "ON CONFLICT (dono, nome) DO NOTHING",
                dono, nome,
            )
    except Exception:
        logger.exception("auto-cadastro de tipster falhou (não-fatal)")


async def criar_tipster(nome: str, dono: str) -> dict:
    """Cadastro explícito (ou reativação) de um tipster. Espelha criar_parceiro."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO tipsters (dono, nome)
            VALUES ($1, $2)
            ON CONFLICT (dono, nome) DO UPDATE SET arquivado = FALSE
            RETURNING id, nome, casas, mercados, obs, arquivado, criado_em
            """,
            dono, nome,
        )
    return dict(row)


async def list_tipsters_cadastro(dono: str, incluir_arquivados: bool = False) -> list[dict]:
    """Tipsters CADASTRADOS (a tabela), com campos de info. `completo` = tem ao menos um
    campo de info preenchido; senão nasce incompleto (sinal (i) no onboarding)."""
    pool = await get_pool()
    filtro = "WHERE dono = $1"
    if not incluir_arquivados:
        filtro += " AND arquivado = FALSE"
    async with pool.acquire() as conn:
        # Poda de órfãos: tipster com 0 bilhetes E nenhuma info é um typo já corrigido na base
        # cuja linha de cadastro ficou pra trás (o backfill do boot só ADICIONA, nunca remove).
        # Pedido do Feca: "typo corrigido → some da lista". Guardado e seguro — nunca apaga quem
        # tem bilhete (o backfill o traria de volta) nem quem tem info curada (some só o lixo,
        # não o trabalho). Não há criação manual de tipster na UI, então 0 bilhetes = sempre órfão.
        # ARQUIVADO também fica (s463): arquivar é decisão do dono, como info curada. E o
        # "0 bilhetes" aqui só olha a base do PRÓPRIO dono, mas o supervisor vê na tela os
        # tipsters dos operadores (feed consolidado): o Deano, só na base do Lava, era
        # arquivado pelo Feca e apagado na listagem seguinte, voltando como ativo.
        await conn.execute(
            "DELETE FROM tipsters t WHERE t.dono = $1 AND t.arquivado = FALSE "
            "AND t.casas IS NULL AND t.mercados IS NULL AND t.obs IS NULL AND t.apelidos IS NULL "
            "AND t.dica_stake IS NULL AND t.esportes IS NULL AND t.stake_min IS NULL AND t.stake_max IS NULL "
            "AND t.pernas IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM bilhetes b WHERE b.dono = t.dono AND b.tipster = t.nome)",
            dono)
        rows = await conn.fetch(
            f"SELECT id, nome, casas, mercados, obs, stake_min, stake_max, apelidos, "
            f"dica_stake, esportes, pernas, arquivado, criado_em "
            f"FROM tipsters {filtro} ORDER BY nome ASC",
            dono,
        )
    out = []
    for r in rows:
        d = dict(r)
        d["completo"] = bool(d.get("casas") or d.get("mercados") or d.get("obs")
                             or d.get("apelidos") or d.get("dica_stake") or d.get("esportes")
                             or d.get("pernas")
                             or d.get("stake_min") is not None
                             or d.get("stake_max") is not None)
        out.append(d)
    return out


async def arquivar_tipster(tipster_id: int, dono: str) -> bool:
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE tipsters SET arquivado = TRUE WHERE id = $1 AND dono = $2", tipster_id, dono
        )
    return result.split()[-1] == "1"


async def reativar_tipster(tipster_id: int, dono: str) -> bool:
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE tipsters SET arquivado = FALSE WHERE id = $1 AND dono = $2", tipster_id, dono
        )
    return result.split()[-1] == "1"


async def atualizar_tipster_info(tipster_id: int, dono: str, casas: str | None,
                                 mercados: str | None, obs: str | None,
                                 stake_min=None, stake_max=None,
                                 apelidos: str | None = None,
                                 dica_stake: str | None = None,
                                 esportes: str | None = None,
                                 pernas: str | None = None) -> bool:
    """Preenche os campos de info do perfil (casas, mercados, observações, dica de stake +
    os campos de detecção da Fase B: faixa de stake e apelidos/marca d'água).
    Regra: `None` mantém o valor atual; para os campos de texto string vazia LIMPA; para
    stake_min/stake_max, `""`/valor ilegível → NULL (via _num_or_none)."""
    sets, params = [], []
    for col, val in (("casas", casas), ("mercados", mercados), ("obs", obs),
                     ("apelidos", apelidos), ("dica_stake", dica_stake),
                     ("esportes", esportes), ("pernas", pernas)):
        if val is not None:
            params.append(val.strip() or None)
            sets.append(f"{col} = ${len(params)}")
    for col, val in (("stake_min", stake_min), ("stake_max", stake_max)):
        if val is not None:                       # "" → _num_or_none → None → limpa (NULL)
            params.append(_num_or_none(val))
            sets.append(f"{col} = ${len(params)}")
    if not sets:
        return False
    params.append(tipster_id)
    id_ph = len(params)
    params.append(dono)
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            f"UPDATE tipsters SET {', '.join(sets)} WHERE id = ${id_ph} AND dono = ${len(params)}",
            *params,
        )
    return result.split()[-1] == "1"


# ── Casa dedicada (registro + curadoria) ──────────────────────────────────────
# Casa-feudo: casa usada por 1 (ou 2) tipster(s) na operação do dono. A sugestão nasce
# da PUREZA observada nos rótulos HUMANOS (exclui 'sugerido' → sem circularidade). Estas
# funções só montam o registro e a curadoria; o matcher NÃO usa ainda (Etapa 1). Ver STATUS.
CASA_MIN_VOL = 8       # volume mínimo da casa p/ ter sugestão confiável
CASA_SHARE = 0.10      # tipster só é candidato a dono se ocupa ≥10% das apostas da casa
CASA_COVER = 0.85      # os 1-2 donos precisam cobrir ≥85% do volume (senão a cauda = multi)


async def casas_visao(dono: str) -> list[dict]:
    """Para cada casa vista nos bilhetes do dono, devolve a evidência de pureza (top
    tipster + share + volume + nº de tipsters), a SUGESTÃO de casa-feudo e a config atual
    (se já curada). Ordena por volume. READ-ONLY sobre os bilhetes."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT casa, tipster, COUNT(*) AS n FROM bilhetes "
            "WHERE dono = $1 AND tipster IS NOT NULL AND tipster <> '' "
            "AND (origem_tipster IS DISTINCT FROM 'sugerido') "
            "GROUP BY casa, tipster", dono)
        cfg_rows = await conn.fetch(
            "SELECT casa, modo, tipsters, origem FROM casa_config WHERE dono = $1", dono)
        ativos = await conn.fetch(
            "SELECT nome FROM tipsters WHERE dono = $1 AND arquivado = FALSE", dono)
    ativos_set = {r["nome"] for r in ativos}
    cfg = {r["casa"]: {"modo": r["modo"], "tipsters": r["tipsters"], "origem": r["origem"]} for r in cfg_rows}
    por_casa: dict[str, dict] = {}
    for r in rows:
        casa = (r["casa"] or "").strip()
        if not casa:
            continue
        d = por_casa.setdefault(casa, {"total": 0, "dist": {}})
        d["total"] += r["n"]
        d["dist"][(r["tipster"] or "").strip()] = r["n"]
    out = []
    for casa, d in por_casa.items():
        total = d["total"]
        dist = sorted(d["dist"].items(), key=lambda x: -x[1])
        top_nome, top_n = dist[0]
        # Sugestão de feudo: donos = tipsters ATIVOS com share individual ≥ CASA_SHARE (corta a
        # cauda), no máximo os 2 maiores. Só é 'dedicada' se esses 1-2 cobrem ≥ CASA_COVER do
        # volume; senão a cauda é grande = casa compartilhada → 'multi'. Ex.: Bet365 tem 2 acima
        # de 10% mas juntos <30% → multi; BETesporte é 99% Peixe → dedicada.
        donos = [nome for nome, n in dist if nome in ativos_set and n / total >= CASA_SHARE][:2]
        cobertura = sum(d["dist"][nm] for nm in donos) / total if donos else 0
        if total < CASA_MIN_VOL:
            sug_modo, sug_tipsters = None, []            # pouco dado → sem sugestão, Feca decide
        elif donos and cobertura >= CASA_COVER:
            sug_modo, sug_tipsters = "dedicada", donos
        else:
            sug_modo, sug_tipsters = "multi", []
        c = cfg.get(casa)
        # CURADORIA VENCIDA — a linha salva não passa mais na regra que a sugeriu (s310).
        #
        # `casa_config` é um RETRATO DATADO: uma vez curada, a linha crava para sempre, e casa
        # dedicada é resolvida ANTES do matcher (`/tipsters/sugerir`) — com 2 nomes ela restringe
        # o pool a eles, então todo o resto da carteira sai da cédula sem o modelo ser ouvido.
        # Quando um tipster novo entra na casa depois da curadoria, a pureza cai, a curadoria
        # deixa de se sustentar e **o erro é silencioso**: nada na tela muda.
        #
        # Medido na s310: `Feca · Betnacional · dedicada · Peixe,Arrudex`, salva em 25/08 quando
        # passava nos 85%. Iranian, Sonny e TC Insider entraram depois e ela caiu para 82% — e
        # seguiu cravando Peixe em basquete, vôlei e escanteios. Em 143 bilhetes de 60 dias isso
        # era 24 erros contra 2 do modelo livre.
        #
        # O aviso reusa `sug_modo`, calculado logo acima: a regra que SUGERE e a que AVISA são a
        # mesma, e não podem divergir. Só acende no caso inequívoco — curada 'dedicada' e a
        # evidência de hoje dizendo 'multi'. `sug_modo is None` (volume < CASA_MIN_VOL) nunca
        # acende: pouco dado não é evidência de nada. Medido em 49 casas curadas de 2 donos:
        # acende só na Betnacional, e fica apagada até na Tivo (89,6%, perto do corte).
        vencida = bool(c and c["modo"] == "dedicada" and sug_modo == "multi")
        curados = [t.strip() for t in (c["tipsters"] or "").split(",") if t.strip()] if c else []
        out.append({
            "casa": casa, "total": total, "n_tipsters": len(d["dist"]),
            "top": top_nome, "top_share": round(100 * top_n / total),
            "sugestao_modo": sug_modo, "sugestao_tipsters": sug_tipsters,
            "modo": c["modo"] if c else None,             # None = ainda não curada
            "tipsters": c["tipsters"] if c else "",
            "origem": c["origem"] if c else None,         # 'sharpen' | 'custom' | None (não curada)
            "curadoria_vencida": vencida,
            # Quanto a curadoria salva deixa de fora HOJE. É o custo dela em apostas, não uma
            # medida de pureza: conta contra os tipsters CURADOS, não contra os 2 maiores.
            "fora_do_pool": (sum(n for nm, n in d["dist"].items() if nm not in curados)
                             if vencida else 0),
        })
    out.sort(key=lambda x: -x["total"])
    return out


async def rotulos_humanos(dono: str) -> list[dict]:
    """Histórico rotulado À MÃO do dono — o treino do matcher por evidência (`app/matcher.py`).

    `origem_tipster = 'sugerido'` fica DE FORA: é chute do próprio sistema, e treinar nele faz
    o matcher aprender a repetir o próprio erro (a mesma razão pela qual `casas_visao` já exclui
    'sugerido' ao medir a pureza de uma casa). READ-ONLY."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT casa, esporte, aposta, stake, descricao, tipster FROM bilhetes "
            "WHERE dono = $1 AND tipster IS NOT NULL AND tipster <> '' "
            "AND (origem_tipster IS DISTINCT FROM 'sugerido')", dono)
    return [dict(r) for r in rows]


async def dominio_esportes(dono: str) -> dict[str, tuple[str, int, int]]:
    """Para cada esporte do dono: quem é o maior tipster nele, quantos bilhetes são dele e
    quantos o esporte tem. Alimenta `matcher.dono_do_esporte` (s289).

    Ao contrário de `rotulos_humanos`, conta TODOS os rótulos — inclusive os que o sistema
    sugeriu e o dono não corrigiu. A pergunta aqui é "de quem é este esporte na operação", e um
    rótulo aceito responde. O preço é ser a única parte do matcher que se realimenta; os cortes
    de `PUREZA_ESPORTE`/`MIN_ESPORTE` existem para segurar isso. Agrega no banco — trazer 30 mil
    linhas para contar em Python seria desperdício. READ-ONLY."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT lower(btrim(esporte)) AS esp, btrim(tipster) AS tip, COUNT(*) AS n "
            "FROM bilhetes WHERE dono = $1 AND tipster IS NOT NULL AND btrim(tipster) <> '' "
            "AND esporte IS NOT NULL AND btrim(esporte) <> '' "
            "GROUP BY 1, 2", dono)
    total: dict[str, int] = {}
    melhor: dict[str, tuple[str, int]] = {}
    for r in rows:
        esp, tip, n = r["esp"], r["tip"], r["n"]
        total[esp] = total.get(esp, 0) + n
        if n > melhor.get(esp, ("", 0))[1]:
            melhor[esp] = (tip, n)
    return {esp: (melhor[esp][0], melhor[esp][1], total[esp]) for esp in total}


async def casas_dedicadas(dono: str) -> dict[str, list[str]]:
    """Casas que o dono CUROU como dedicadas: slug(casa) → [tipster1(, tipster2)].
    Só o que está salvo em `casa_config` — sugestão não curada não entra (s288/s289)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT casa, tipsters FROM casa_config WHERE dono = $1 AND modo = 'dedicada'", dono)
    out: dict[str, list[str]] = {}
    for r in rows:
        tips = [t.strip() for t in (r["tipsters"] or "").split(",") if t.strip()][:2]
        if tips:
            out[re.sub(r"\s+", "", (r["casa"] or "").strip().lower())] = tips
    return out


async def salvar_casa_config(dono: str, casa: str, modo: str, tipsters: str,
                             origem: str = "custom") -> bool:
    """Upsert da curadoria de uma casa. modo='dedicada' exige 1-2 tipsters; 'multi' zera a
    lista. `origem` = 'sharpen' (aplicada da sugestão) | 'custom' (editada à mão). Chave
    (dono, casa). Retorna False se o input for inválido."""
    casa = (casa or "").strip()
    modo = (modo or "").strip().lower()
    origem = (origem or "custom").strip().lower()
    if not casa or modo not in ("dedicada", "multi") or origem not in ("sharpen", "custom"):
        return False
    if modo == "dedicada":
        tips_list = [t.strip() for t in (tipsters or "").split(",") if t.strip()]
        if not (1 <= len(tips_list) <= 2):
            return False
        tips = ",".join(tips_list)
    else:
        tips = ""
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO casa_config (dono, casa, modo, tipsters, origem, atualizado_em) "
            "VALUES ($1, $2, $3, $4, $5, NOW()) "
            "ON CONFLICT (dono, casa) DO UPDATE SET modo = $3, tipsters = $4, origem = $5, atualizado_em = NOW()",
            dono, casa, modo, tips, origem)
    return True


# Tudo o que referencia um tipster pelo NOME. O rename tem de varrer a lista INTEIRA:
# quem ficar para trás não dá erro nenhum, vira órfão silencioso — a casa dedicada aponta
# para um nome que não existe e o matcher para de cravar; o custo do tipster continua
# cobrado no KPI sem linha na tela onde se lança (a família do "tipster cobrado e
# ineditável"). `tipsters.nome` é a identidade; as outras cinco são referências.
#
#   tabela                      | coluna           | forma
#   ----------------------------|------------------|---------------------------------
#   tipsters                    | nome             | a própria identidade
#   bilhetes                    | tipster          | texto direto
#   tipster_unidade             | tipster          | texto direto (escada de unidade)
#   polymarket_ativos_tipster   | tipster          | texto direto
#   casa_config                 | tipsters         | CSV de 1-2 nomes
#   custo_store                 | custo_tipster    | CHAVE de um blob JSONB
#
# `tipster` NÃO entra em `_SIG_COLS`, então renomear não invalida assinatura nenhuma —
# ao contrário de `casa`/`parceiro`, que exigem recálculo (ver `_assinatura_pos_edicao`).
_TIPSTER_REFS_TEXTO = (
    ("bilhetes", "tipster"),
    ("tipster_unidade", "tipster"),
    ("polymarket_ativos_tipster", "tipster"),
)


def _csv_tipsters(csv: str) -> list[str]:
    """CSV de nomes da `casa_config` → lista limpa. Mesma quebra do `salvar_casa_config`."""
    return [t.strip() for t in (csv or "").split(",") if t.strip()]


async def resumo_tipster(tipster_id: int, dono: str) -> dict | None:
    """Identidade do tipster + o que o rename vai tocar, contado AGORA no banco.

    Alimenta o modal de confirmação, e pela mesma régua do `resumo_parceiro`: o número
    que a tela promete atualizar sai da mesma cláusula que o UPDATE vai usar, não de
    `/dashboard/data` (que é cacheado e, em conta com planilha viva, atrasa dezenas de
    minutos — mostraria uma contagem velha numa tela que promete "isto será atualizado").
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT id, nome, arquivado FROM tipsters WHERE id = $1 AND dono = $2",
            tipster_id, dono,
        )
        if not row:
            return None
        nome = row["nome"]
        n_bilhetes = await conn.fetchval(
            "SELECT COUNT(*) FROM bilhetes WHERE dono = $1 AND tipster = $2", dono, nome)
        n_unidades = await conn.fetchval(
            "SELECT COUNT(*) FROM tipster_unidade WHERE dono = $1 AND tipster = $2", dono, nome)
        n_poly = await conn.fetchval(
            "SELECT COUNT(*) FROM polymarket_ativos_tipster WHERE dono = $1 AND tipster = $2",
            dono, nome)
        casas = await conn.fetch(
            "SELECT casa, tipsters FROM casa_config WHERE dono = $1 AND tipsters <> ''", dono)
        blob = await conn.fetchval(
            "SELECT custo_tipster FROM custo_store WHERE dono = $1", dono)
    # Conta pelo ELEMENTO do CSV, nunca por substring: "Peixe" vive dentro de "Peixinho",
    # e o número que a tela promete não pode contar uma casa que o UPDATE não vai tocar.
    n_casas = sum(1 for c in casas if nome in _csv_tipsters(c["tipsters"]))
    ct = json.loads(blob) if isinstance(blob, str) else (blob or {})
    return {
        "id": row["id"], "nome": nome, "arquivado": row["arquivado"],
        "n_bilhetes": int(n_bilhetes or 0), "n_unidades": int(n_unidades or 0),
        "n_polymarket": int(n_poly or 0), "n_casas_config": n_casas,
        "tem_custo": bool(isinstance(ct, dict) and ct.get(nome)),
    }


async def renomear_tipster(tipster_id: int, novo_nome: str, dono: str) -> dict:
    """Renomeia o tipster e propaga a TODAS as referências por nome (`_TIPSTER_REFS_TEXTO`
    + o CSV da `casa_config` + a chave do blob de custo). Espelha `renomear_parceiro`.

    Colisão respeita UNIQUE (dono, nome): se o novo nome já existe, recusa e explica —
    fundir dois tipsters é decisão manual (reatribuir os bilhetes), não efeito colateral
    silencioso do rename.

    Tudo numa transação só: um rename meio-aplicado é a família do UPSERT
    meio-atualizado — o bilhete apontando para um nome e o custo para outro é pior que
    não ter renomeado. Devolve a contagem POR PONTA, para a tela poder dizer o que mexeu.
    """
    novo_nome = (novo_nome or "").strip()
    if not novo_nome:
        return {"ok": False, "motivo": "Nome vazio."}
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "SELECT nome FROM tipsters WHERE id = $1 AND dono = $2", tipster_id, dono
            )
            if not row:
                return {"ok": False, "motivo": "Tipster não encontrado."}
            antigo = row["nome"]
            if antigo == novo_nome:
                return {"ok": True, "antigo": antigo, "nome": novo_nome,
                        "bilhetes_atualizados": 0, "unidades": 0, "polymarket": 0,
                        "casas_config": 0, "custo_movido": False}
            existe = await conn.fetchval(
                "SELECT 1 FROM tipsters WHERE dono = $1 AND nome = $2 AND id <> $3",
                dono, novo_nome, tipster_id,
            )
            if existe:
                return {"ok": False, "motivo": "Já existe um tipster com esse nome."}
            await conn.execute(
                "UPDATE tipsters SET nome = $1 WHERE id = $2 AND dono = $3",
                novo_nome, tipster_id, dono,
            )
            # A escada é UNIQUE (dono, tipster, vigente_desde). Degrau já gravado sob o
            # nome NOVO é órfão por definição (nenhum tipster se chamava assim até agora,
            # é UNIQUE) e travaria o UPDATE com UniqueViolation. Sai antes, e só o que
            # colidiria — nunca a escada inteira do destino.
            await conn.execute(
                "DELETE FROM tipster_unidade WHERE dono = $1 AND tipster = $2 "
                "AND vigente_desde IN (SELECT vigente_desde FROM tipster_unidade "
                "                      WHERE dono = $1 AND tipster = $3)",
                dono, novo_nome, antigo,
            )
            contagens = {}
            for tabela, coluna in _TIPSTER_REFS_TEXTO:
                res = await conn.execute(
                    f"UPDATE {tabela} SET {coluna} = $1 WHERE dono = $2 AND {coluna} = $3",
                    novo_nome, dono, antigo,
                )
                contagens[tabela] = int(res.split()[-1])
            # `casa_config.tipsters` é CSV: troca o ELEMENTO, não o texto. `replace` cru
            # mutilaria "Zé" dentro de "Zé Turbo" e deixaria a lista sem sentido.
            n_casas = 0
            casas = await conn.fetch(
                "SELECT casa, tipsters FROM casa_config WHERE dono = $1 AND tipsters <> ''",
                dono)
            for c in casas:
                lista = _csv_tipsters(c["tipsters"])
                if antigo not in lista:
                    continue
                nova = [novo_nome if t == antigo else t for t in lista]
                # dedup preservando a ordem: a casa aceita 1-2 nomes e o novo pode já
                # estar lá (curadoria feita com os dois nomes do mesmo tipster).
                vistos, limpa = set(), []
                for t in nova:
                    if t not in vistos:
                        vistos.add(t)
                        limpa.append(t)
                await conn.execute(
                    "UPDATE casa_config SET tipsters = $1, atualizado_em = NOW() "
                    "WHERE dono = $2 AND casa = $3",
                    ",".join(limpa), dono, c["casa"])
                n_casas += 1
            # `custo_store.custo_tipster` é {tipster: {"AAAA-MM": valor}} — o nome é CHAVE.
            # Chave já existente no destino é órfã (o tipster com esse nome não existe;
            # a poda de `list_tipsters_cadastro` remove o cadastro, não o custo), então os
            # meses se fundem e a ORIGEM vence: ela é a que tem tipster vivo por trás.
            custo_movido = False
            blob = await conn.fetchval(
                "SELECT custo_tipster FROM custo_store WHERE dono = $1 FOR UPDATE", dono)
            ct = json.loads(blob) if isinstance(blob, str) else blob
            if isinstance(ct, dict) and antigo in ct:
                destino = ct.get(novo_nome)
                origem = ct.pop(antigo) or {}
                if isinstance(destino, dict) and isinstance(origem, dict):
                    fundido = dict(destino)
                    fundido.update(origem)
                else:
                    fundido = origem
                ct[novo_nome] = fundido
                await conn.execute(
                    "UPDATE custo_store SET custo_tipster = $1::jsonb, atualizado_em = NOW() "
                    "WHERE dono = $2", json.dumps(ct), dono)
                custo_movido = True
            # O TIPO de cobrança mora na mesma chave-nome (Fatia 3) e tem de viajar
            # junto: renomear e deixar o tipo para trás faria o tipster voltar a
            # "a definir" e parar de arrastar a mensalidade, sem erro nenhum.
            blob_m = await conn.fetchval(
                "SELECT custo_tipster_meta FROM custo_store WHERE dono = $1 FOR UPDATE", dono)
            meta = json.loads(blob_m) if isinstance(blob_m, str) else blob_m
            if isinstance(meta, dict) and antigo in meta:
                meta[novo_nome] = meta.pop(antigo)
                await conn.execute(
                    "UPDATE custo_store SET custo_tipster_meta = $1::jsonb, atualizado_em = NOW() "
                    "WHERE dono = $2", json.dumps(meta), dono)
    return {
        "ok": True, "antigo": antigo, "nome": novo_nome,
        "bilhetes_atualizados": contagens.get("bilhetes", 0),
        "unidades": contagens.get("tipster_unidade", 0),
        "polymarket": contagens.get("polymarket_ativos_tipster", 0),
        "casas_config": n_casas, "custo_movido": custo_movido,
    }


# ── Escada de unidade (Perfil de Tipster, Fatia 1) ────────────────────────────
# As funções PURAS (unidade_vigente, pl_em_unidades) vivem lá em cima, junto de
# calcular_pl. Estas são só os wrappers de banco. Ver docs/PLANO_TIPSTER.md §P1.

async def get_escada_unidade(dono: str, tipster: str) -> list[dict]:
    """Escada de valor-da-unidade no tempo de um tipster (degraus ordenados)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, vigente_desde, valor FROM tipster_unidade "
            "WHERE dono = $1 AND tipster = $2 ORDER BY vigente_desde ASC",
            dono, tipster,
        )
    return [dict(r) for r in rows]


async def set_unidade(dono: str, tipster: str, vigente_desde: str, valor) -> dict:
    """Insere/atualiza um degrau (a partir de `vigente_desde`, 1u = `valor` reais).
    Valida data e valor > 0. Upsert por (dono, tipster, vigente_desde)."""
    tipster = (tipster or "").strip()
    if not tipster:
        return {"ok": False, "motivo": "Tipster não informado."}
    di = _data_iso(vigente_desde)
    if not di:
        return {"ok": False, "motivo": "Data inválida (use DD/MM/AAAA)."}
    v = _num_or_none(valor)
    if v is None or v <= 0:
        return {"ok": False, "motivo": "Valor da unidade deve ser maior que zero."}
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO tipster_unidade (dono, tipster, vigente_desde, valor)
               VALUES ($1, $2, $3, $4)
               ON CONFLICT (dono, tipster, vigente_desde)
               DO UPDATE SET valor = EXCLUDED.valor
               RETURNING id, vigente_desde, valor""",
            dono, tipster, di, v,
        )
    return {"ok": True, "segmento": dict(row)}


async def remover_unidade(unidade_id: int, dono: str) -> bool:
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "DELETE FROM tipster_unidade WHERE id = $1 AND dono = $2", unidade_id, dono
        )
    return result.split()[-1] == "1"


async def resultado_em_unidades(dono: str, tipster: str) -> dict:
    """P/L de um tipster em UNIDADES, usando a escada dele (via pl_em_unidades). Sem
    escada, cai na stake média das apostas resolvidas do PRÓPRIO tipster (fallback) e
    marca usou_fallback. NOTA: o PLANO_TIPSTER sugere como default a média GLOBAL do
    cliente; aqui uso a do próprio tipster (self-contido) — trocar é só mudar o fallback."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT data, stake, odd, resultado, stake_freebet FROM bilhetes "
            "WHERE dono = $1 AND tipster = $2", dono, tipster,
        )
        esc = await conn.fetch(
            "SELECT vigente_desde, valor FROM tipster_unidade "
            "WHERE dono = $1 AND tipster = $2", dono, tipster,
        )
    escada = [dict(r) for r in esc]
    linhas, stakes = [], []
    for r in rows:
        pl = calcular_pl(r["stake"], r["odd"], r["resultado"], r["stake_freebet"])
        if pl is None:
            continue
        di = _data_iso(r["data"])
        if di is None:
            continue
        linhas.append({"pl": pl, "data": di})
        s = _num(r["stake"])
        if s > 0:
            stakes.append(s)
    fallback = (sum(stakes) / len(stakes)) if (not escada and stakes) else None
    res = pl_em_unidades(linhas, escada, unidade_fallback=fallback)
    res["pl_reais"] = round(sum(ln["pl"] for ln in linhas), 2)
    res["tem_escada"] = bool(escada)
    return res


async def get_escadas_todas(dono: str) -> dict:
    """Todas as escadas do dono, agrupadas por tipster. O front computa o resultado em
    unidades sobre as linhas JÁ FILTRADAS do dashboard (respeita data/esporte/casa) — por
    isso entregamos as escadas cruas, não o u pronto. Payload pequeno (1 linha por degrau);
    a maioria dos tipsters não tem escada e cai no fallback de média (calculado no cliente)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT tipster, vigente_desde, valor FROM tipster_unidade WHERE dono = $1 "
            "ORDER BY tipster, vigente_desde", dono)
    out: dict = {}
    for r in rows:
        out.setdefault(r["tipster"], []).append(
            {"vigente_desde": r["vigente_desde"], "valor": r["valor"]})
    return out


# ── Parceiros ─────────────────────────────────────────────────────────────────

async def criar_parceiro(casa: str, nome: str, dono: str, moeda: str | None = None) -> dict:
    """Cria a conta, ou REATIVA a arquivada de mesmo (casa, nome).

    `moeda` (s391) é a da conta: BRL, USD ou USDT, validada por quem chama. `None` = não
    escolheu (a criação inline da lista lateral só tem o nome): a conta nova nasce BRL e a
    reativada MANTÉM a que tinha. Sem o COALESCE, recriar pelo campo inline uma conta USDT
    arquivada a devolveria em BRL, e a captura seguinte gravaria USDT como se fosse R$.
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO parceiros (dono, casa, nome, adquirida_em, moeda)
            VALUES ($1, $2, $3, CURRENT_DATE, COALESCE($4, 'BRL'))
            ON CONFLICT (dono, casa, nome) DO UPDATE
                SET arquivado = FALSE, arquivada_em = NULL,
                    moeda = COALESCE($4, parceiros.moeda)
            RETURNING id, casa, nome, arquivado, criado_em, adquirida_em, arquivada_em, moeda
            """,
            dono, casa, nome, moeda,
        )
    return dict(row)


async def casa_canonica(nome: str) -> str:
    """A grafia com que ESTA casa já existe no sistema — ou `nome`, se ela é nova.

    `casa` é TEXTO em todas as tabelas, então cada grafia vira uma casa DIFERENTE: contas,
    KPIs, filtros e favicon separados. Foi assim que "PixBet" (Feca) e "Pixbet" (Jonathan)
    passaram meses convivendo como duas casas — cada base importada trouxe a sua, e ninguém
    via a divisão porque cada dono só enxerga a própria (s199: 8 grupos, 358 bilhetes).

    Casa NOVA continua entrando verbatim: não title-caseia, não remove espaço, não mutila
    "Rei do Pitaco" (a regra da s141 segue de pé). A trava é só contra criar uma GÊMEA por
    caixa/espaço de uma casa que já existe.

    Busca em `parceiros` (350 linhas) e não em `bilhetes` (dezenas de milhares): toda casa
    nasce junto com uma conta — o fluxo da UI exige escolher/criar a conta antes de extrair.
    Consulta global de propósito: a casa é do mundo, não do dono; se o Jonathan cadastra
    "pixbet", ele cai na "PixBet" que já existe e as bases não se separam de novo.
    """
    nome = (nome or "").strip()
    if not nome:
        return nome
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT casa FROM parceiros
                WHERE lower(replace(casa, ' ', '')) = lower(replace($1, ' ', ''))
                GROUP BY casa
                ORDER BY COUNT(*) DESC, casa
                LIMIT 1""",
            nome,
        )
    return row["casa"] if row else nome


async def get_parceiro(parceiro_id: int, dono: str) -> dict | None:
    """A conta pelo ID — fonte de verdade do par (casa, nome) na hora de gravar.

    O `/salvar` recebia casa/parceiro como TEXTO vindo do cliente. O card de extração
    carrega uma cópia RASA do parceiro (nome congelado no clique), então renomear a conta
    com um lote em voo fazia o lote ser gravado com o nome VELHO: bilhete órfão, invisível
    em todas as telas, sem erro (sessão 195 — Tivo, 22 bilhetes). Resolvendo pelo ID no
    instante da gravação, o rename deixa de importar.
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT id, casa, nome, arquivado, moeda FROM parceiros WHERE id = $1 AND dono = $2",
            parceiro_id, dono,
        )
    return dict(row) if row else None


async def moeda_da_conta(dono: str, casa: str, nome: str) -> str:
    """A moeda cadastrada da conta (casa, nome), para o caminho que não manda o ID (a
    extensão manda o par em texto). Conta não cadastrada aposta em R$: é o que valia
    antes da moeda existir, e uma conta nova nasce BRL de qualquer jeito."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        moeda = await conn.fetchval(
            "SELECT moeda FROM parceiros WHERE dono = $1 AND casa = $2 AND nome = $3",
            dono, casa, nome,
        )
    return moeda or "BRL"


async def list_parceiros(dono: str, casa: str | None = None, incluir_arquivados: bool = False) -> list[dict]:
    pool = await get_pool()
    params = [dono]
    filters = [f"dono = ${len(params)}"]
    if casa is not None:
        params.append(casa)
        filters.append(f"casa = ${len(params)}")
    if not incluir_arquivados:
        filters.append("arquivado = FALSE")
    where = "WHERE " + " AND ".join(filters)
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"SELECT id, casa, nome, arquivado, criado_em, adquirida_em, arquivada_em, custo, "
            f"renovacoes, moeda FROM parceiros {where} ORDER BY criado_em ASC",
            *params,
        )
    # `custo` é NUMERIC → Decimal no asyncpg; o JSON da rota não serializa Decimal.
    # None segue None de propósito: é "herda do fornecedor", que é diferente de zero.
    # `renovacoes` é JSONB e volta como str (sem codec), igual ao `custo_store`.
    return [dict(r, custo=(float(r["custo"]) if r["custo"] is not None else None),
                 renovacoes=_renovacoes_de(r["renovacoes"])) for r in rows]


# 7.6 (s460): a janela da captura, decidida pelo servidor. Folga de 2 dias para cobrir o fuso e
# a aposta liquidada na virada do dia; teto de um ano (a captura de quem volta depois de mais
# que isso precisa de decisão humana sobre o histórico, `_CORTE_HISTORICO`).
HORIZONTE_FOLGA_DIAS = 2
HORIZONTE_TETO_DIAS = 365


def _dias_do_horizonte(ultima: datetime | None, agora: datetime) -> int | None:
    """Dias de janela para alcançar a última leitura gravada, com folga. None = sem leitura."""
    if ultima is None:
        return None
    if ultima.tzinfo is None:
        ultima = ultima.replace(tzinfo=timezone.utc)
    dias = math.ceil(max(0.0, (agora - ultima).total_seconds()) / 86400) + HORIZONTE_FOLGA_DIAS
    return min(dias, HORIZONTE_TETO_DIAS)


async def horizonte_da_conta(dono: str, casa: str, parceiro: str) -> int | None:
    """Quantos dias a captura desta conta precisa varrer para não deixar buraco desde a última
    leitura que o servidor GRAVOU (`lido_em`; linha antiga, `criado_em`). A extensão usa o maior
    entre isto e a janela do usuário. A casa é comparada pela chave, como em `conta_arquivada`."""
    if not dono or not casa or not (parceiro or "").strip():
        return None
    import casa_chave as _cc
    pool = await get_pool()
    async with pool.acquire() as conn:
        ultima = await conn.fetchval(
            f"SELECT max(COALESCE(lido_em, criado_em)) FROM bilhetes WHERE dono = $1 "
            f"AND {_cc.sql('casa')} = $2 AND parceiro = $3",
            dono, _cc.chave(casa), parceiro.strip())
    return _dias_do_horizonte(ultima, datetime.now(timezone.utc))


async def conta_arquivada(dono: str, casa: str, parceiro: str) -> dict | None:
    """A conta está arquivada? `{"arquivada_em": date | None}` se sim, None se ativa ou se não
    existe no cadastro (s453). A casa é comparada pela chave (`casa_chave`), porque a tela manda o
    nome de exibição e a extensão a chave.

    Por quê: em 13/11/2026 a captura da 1win caiu na `Feca [Eu]`, arquivada desde 28/10, e a
    Ficha gravou 13 apostas lá. A trava (`main._trava_conta_arquivada`) pergunta antes."""
    if not dono or not casa or not (parceiro or "").strip():
        return None
    import casa_chave as _cc
    # Falha ABERTA: a trava é uma pergunta, não o dado. Com o banco fora a extração falha logo
    # adiante de qualquer jeito, e travar aqui só trocaria um erro pelo outro.
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            r = await conn.fetchrow(
                f"SELECT arquivado, arquivada_em FROM parceiros WHERE dono = $1 "
                f"AND {_cc.sql('casa')} = $2 AND nome = $3 ORDER BY arquivado ASC LIMIT 1",
                dono, _cc.chave(casa), parceiro.strip())
    except Exception:  # noqa: BLE001
        logger.warning("conta_arquivada: leitura falhou para %s/%s (segue sem travar)", dono, casa,
                       exc_info=True)
        return None
    if r is None or not r["arquivado"]:
        return None
    return {"arquivada_em": r["arquivada_em"]}


def _renovacoes_de(blob) -> list[dict]:
    lista = json.loads(blob) if isinstance(blob, str) else (blob or [])
    return sorted((x for x in lista if isinstance(x, dict)), key=lambda x: str(x.get("data") or ""))


async def adicionar_renovacao(parceiro_id: int, dono: str, valor, data) -> dict | None:
    """Anexa uma renovação (valor pago + DATA do pagamento) à conta. A data é
    obrigatória: é ela que decide em que mês o dinheiro entra no P/L, e renovação sem
    data não teria mês a que pertencer. Devolve o item gravado, ou None se a conta não
    é deste dono."""
    try:
        v = Decimal(str(valor).strip())
    except (InvalidOperation, TypeError):
        raise ValueError("valor inválido")
    if v <= 0:
        raise ValueError("o valor tem de ser maior que zero")
    try:
        d = date.fromisoformat(str(data).strip())
    except (TypeError, ValueError):
        raise ValueError("data inválida (use AAAA-MM-DD)")
    item = {"id": secrets.token_hex(4), "valor": float(v.quantize(Decimal("0.01"))),
            "data": d.isoformat()}
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE parceiros SET renovacoes = renovacoes || $1::jsonb WHERE id = $2 AND dono = $3",
            json.dumps([item]), parceiro_id, dono)
    return item if result.split()[-1] == "1" else None


async def remover_renovacao(parceiro_id: int, dono: str, renovacao_id: str) -> bool:
    """Tira UMA renovação da lista pelo id. False se a conta não é deste dono ou se o
    id não estava lá — apagar o que não existe não é sucesso."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE parceiros p SET renovacoes = COALESCE((SELECT jsonb_agg(e) "
            "FROM jsonb_array_elements(p.renovacoes) e WHERE e->>'id' <> $1), '[]'::jsonb) "
            "WHERE p.id = $2 AND p.dono = $3 AND EXISTS (SELECT 1 FROM "
            "jsonb_array_elements(p.renovacoes) e WHERE e->>'id' = $1) RETURNING p.id",
            str(renovacao_id), parceiro_id, dono)
    return row is not None


async def definir_custo_conta(parceiro_id: int, dono: str, custo) -> bool:
    """Grava o custo PRÓPRIO de uma conta, ou o apaga para ela voltar a herdar do
    fornecedor. `custo=None` é a volta à herança — e é por isso que ele não pode ser
    confundido com zero, que é uma conta de graça DECLARADA. Zero é aceito desde a s381
    (decisão do Feca, "zero é preço"): a conta de brinde de um fornecedor que tem tabela
    na casa é zerada aqui e deixa de herdar a tabela."""
    if custo is None or (isinstance(custo, str) and not custo.strip()):
        v = None
    else:
        try:
            v = Decimal(str(custo))
        except (InvalidOperation, TypeError):
            raise ValueError("valor inválido")
        if not v.is_finite() or v < 0:
            raise ValueError("o custo não pode ser negativo")
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE parceiros SET custo = $1 WHERE id = $2 AND dono = $3",
            v, parceiro_id, dono)
    return result.split()[-1] == "1"


async def arquivar_parceiro(parceiro_id: int, dono: str) -> bool:
    """Arquiva a conta e CARIMBA o fim da janela de vida dela (s322).

    O carimbo é o que faz o custo de aquisição parar de aparecer nos períodos seguintes:
    sem ele o fim da janela cai na última aposta, que serve para conta limitada / em desuso
    mas não distingue "parei de usar" de "encerrei". Só carimba se ainda não havia carimbo
    — arquivar duas vezes não deve mover o fim para a frente.
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE parceiros SET arquivado = TRUE, "
            "arquivada_em = COALESCE(arquivada_em, CURRENT_DATE) "
            "WHERE id = $1 AND dono = $2", parceiro_id, dono
        )
    return result.split()[-1] == "1"


def _correcoes_diff(antes, safe: dict) -> list[tuple]:
    """Pares (campo, antigo, novo) dos campos que de fato mudaram. Puro/testável.
    `antes` = valores atuais (Record ou dict); `safe` = valores novos já filtrados.
    None e string vazia contam como iguais (não é correção)."""
    out = []
    for campo, novo in safe.items():
        antigo = antes.get(campo)
        if (antigo or "") == (novo or ""):
            continue
        out.append((campo, antigo, novo))
    return out


async def _registrar_correcoes(conn, bilhete_id: int, dono: str, antes, safe: dict,
                               origem: str | None = None) -> None:
    """Grava em `correcoes` cada campo alterado (semente do cache aprendido — Fase 3).
    `origem` NULL = correção humana; robô declara a sua (`ORIGENS_DE_ROBO`).
    NUNCA falha a edição: qualquer erro aqui é engolido e logado."""
    try:
        casa, desc = antes.get("casa"), antes.get("descricao")
        for campo, antigo, novo in _correcoes_diff(antes, safe):
            await conn.execute(
                "INSERT INTO correcoes (bilhete_id, dono, casa, campo, valor_anterior, "
                "valor_novo, descricao, origem) VALUES ($1,$2,$3,$4,$5,$6,$7,$8)",
                bilhete_id, dono, casa, campo, antigo, novo, desc, origem)
    except Exception:
        logger.exception("registro de correção falhou (não-fatal)")


_EDITAVEIS_BILHETE = frozenset({"data", "esporte", "tipster", "casa", "parceiro",
                                "aposta", "descricao", "stake", "odd", "resultado"})


def _campos_editaveis(campos: dict) -> dict:
    """Filtra o patch e canoniza o `resultado` para maiúscula ANTES de gravar e de derivar
    o estado: digitar 'v' precisa virar 'V' no banco, senão fica 'aberta' e conta como
    "aguardando resultado" (ver `estado_extracao`)."""
    safe = {k: v for k, v in campos.items() if k in _EDITAVEIS_BILHETE}
    if "resultado" in safe:
        safe["resultado"] = (safe["resultado"] or "").strip().upper()
    return safe


def _origem_pos_edicao(antes, safe: dict, stake_orig=None) -> dict:
    """O que a edição à mão faz com a ORIGEM da stake (`moeda`/`stake_orig`/`cotacao`).

    s398 (passo 6.1 do `docs/PLANO_MOEDA_POR_CONTA.md`, decisão do Feca com o Gabriel em
    06/10/2026): **a verdade é a moeda da conta**. A edição não apaga mais a origem (era a
    regra de 03/10, que tirava a aposta da Caixa em USDT e do câmbio): ela RECALCULA, pela
    MESMA `cotacao` gravada, que é a do dia em que a aposta foi feita.

      · `stake_orig` digitada (a grade vendo na moeda da conta) → grava ela e refaz o R$:
        `stake = stake_orig × cotacao`, a mesma conta do `/salvar`. Linha sem origem
        RECUSA: não há cotação para converter, e gravar USDT como R$ é o erro caro;
      · `stake` em R$ que MUDOU de número numa linha com origem → refaz `stake_orig =
        stake ÷ cotacao`. Mesmo número noutra grafia (`130,00` × `130`) não mexe: o modal
        reenvia todos os campos;
      · sem snapshot (`antes` None) não há cotação para recalcular: limpa, porque origem
        errada é pior que origem ausente.

    Devolve {} (nada), {"limpa": True}, {"recusa": True}, ou as colunas a gravar."""
    if antes is None:
        return {"limpa": True} if ("stake" in safe or stake_orig is not None) else {}
    cot = antes.get("cotacao")
    cot = float(cot) if cot is not None else 0.0
    tem = cot > 0 and bool(antes.get("moeda"))
    if stake_orig is not None:
        v = _num_or_none(stake_orig)
        if not tem or v is None or v <= 0:
            return {"recusa": True}
        return {"stake": f"{v * cot:.2f}".replace(".", ","), "stake_orig": round(v, 2)}
    if "stake" not in safe:
        return {}
    novo = _num_or_none(safe["stake"])
    if novo == _num_or_none(antes.get("stake")) or not tem:
        return {}
    if novo is None:
        return {"limpa": True}
    return {"stake_orig": round(novo / cot, 2)}


async def atualizar_bilhete(bilhete_id: int, campos: dict, dono: str,
                            rastro: str | None = None) -> bool:
    """A edição de sempre. `rastro` = a origem gravada em `correcoes` (None = humana)."""
    safe = _campos_editaveis(campos)
    # `stake_orig` (s398) não é coluna editável direta: ela vira `stake` + `stake_orig` lá
    # dentro, depois de ler a cotação da linha. Sozinha ela também é uma edição.
    if not safe and campos.get("stake_orig") is None:
        return False
    pool = await get_pool()
    async with pool.acquire() as conn:
        ok = await _atualizar_bilhete_conn(conn, bilhete_id, campos, safe, dono, rastro)
    # Cadastro automático: editar o tipster de um bilhete faz o tipster existir na base.
    if ok and safe.get("tipster"):
        await garantir_tipster(dono, safe["tipster"])
    return ok


async def atualizar_bilhetes_lote(ids: list[int], campos: dict, dono: str) -> dict:
    """Aplica o MESMO patch a várias apostas de uma vez (edição em massa).

    Chama o mesmo miolo do `atualizar_bilhete`, um id por vez, numa conexão só. Não é
    um `UPDATE ... WHERE id = ANY(...)` de propósito: o UPDATE cru pularia o recálculo da
    ASSINATURA (`casa`, `parceiro`, `data` e `aposta` estão em `_SIG_COLS`), o
    `extraction_state`, o `origem_tipster` e o registro em `correcoes`. Assinatura velha
    não dá erro — só faz a próxima captura da casa não deduplicar e **duplicar o histórico
    inteiro** (s198/s312). Um lote de 300 linhas com a assinatura errada é 300 vezes o
    mesmo defeito.

    Aplicação é POR LINHA, sem transação envolvendo o lote todo, e a resposta diz quantas
    entraram e quais ficaram de fora — mesma régua do `/salvar`, que grava as boas e
    devolve as recusadas em `rejeitados`. Tudo-ou-nada aqui trocaria 297 edições boas por
    zero por causa de 3 ids que não são deste dono. Quem chama TEM de ler a contagem: essa
    é a metade que o CLAUDE.md cobra de quem escreve na planilha.
    """
    safe = _campos_editaveis(campos)
    if not ids or not safe:
        return {"atualizados": 0, "ignorados": list(ids or []), "total": len(ids or [])}
    ignorados: list[int] = []
    n = 0
    pool = await get_pool()
    async with pool.acquire() as conn:
        for bid in ids:
            if await _atualizar_bilhete_conn(conn, bid, campos, safe, dono):
                n += 1
            else:
                # Linha inexistente ou de outro dono. Não é erro do lote — é escopo.
                ignorados.append(bid)
    if n and safe.get("tipster"):
        await garantir_tipster(dono, safe["tipster"])
    return {"atualizados": n, "ignorados": ignorados, "total": len(ids)}


async def flags_pos_edicao_lote(ids: list[int], dono: str, campos: set[str]) -> dict:
    """Irmão em lote do `flags_pos_edicao`: em vez de dois booleanos, duas CONTAGENS.

    Um aviso que diz "algumas podem ser desfeitas" sem dizer quantas vira caça manual numa
    seleção de 300 linhas. Uma consulta só, e apenas quando os campos editados interessam.
    """
    quer_codigo = "aposta" in campos
    quer_volatil = bool(_CAMPOS_VOLATEIS & campos)
    if not ids or not (quer_codigo or quer_volatil):
        return {}
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT
                   COUNT(*) FILTER (
                       WHERE COALESCE(TRIM(codigo_bilhete), '') = '') AS sem_codigo,
                   COUNT(*) FILTER (
                       WHERE extraction_state = 'aberta'
                         AND COALESCE(origem, '') <> 'manual')        AS volatil
               FROM bilhetes WHERE dono = $1 AND id = ANY($2::int[])""",
            dono, ids,
        )
    out: dict = {}
    if quer_codigo:
        out["sem_codigo"] = int(row["sem_codigo"] or 0)
    if quer_volatil:
        out["volatil"] = int(row["volatil"] or 0)
    return out


async def _atualizar_bilhete_conn(conn, bilhete_id: int, campos: dict,
                                  safe: dict, dono: str, rastro: str | None = None) -> bool:
    """O miolo da edição de UM bilhete, sobre uma conexão já aberta.

    Existe separado só para o lote poder reusá-lo sem abrir N conexões — e para haver UMA
    implementação da regra, não duas. `safe` já vem filtrado/canonizado
    (`_campos_editaveis`); `campos` cru segue junto porque `origem_tipster` não é campo
    editável de bilhete e é lido de lá.
    """
    # snapshot ANTES do update: registra a correção (rótulo→antigo→novo) E fornece
    # resultado/odd atuais p/ recomputar o estado quando só um dos dois é editado.
    # Defensivo: se o snapshot falhar, a edição segue normalmente.
    antes = None
    try:
        antes = await conn.fetchrow(
            "SELECT * FROM bilhetes WHERE id = $1 AND dono = $2", bilhete_id, dono)
    except Exception:
        logger.exception("snapshot p/ correção falhou (não-fatal)")
    # Origem da stake ANTES de montar o SET: a stake digitada na moeda da conta vira a
    # `stake` em R$ aqui, e daí em diante segue o caminho de toda stake (correção, estado).
    origem = _origem_pos_edicao(antes, safe, campos.get("stake_orig"))
    if origem.get("recusa"):
        return False
    if "stake" in origem:
        safe = {**safe, "stake": origem["stake"]}
    sets, params = [], []
    for col, val in safe.items():
        params.append(val)
        sets.append(f"{col} = ${len(params)}")
    # Recalcula extraction_state quando resultado OU odd muda, com o valor FINAL de
    # cada um (novo se editado, senão o já gravado). Assim completar a odd de uma
    # aposta 'aberta' (sem odd) promove p/ 'resolvida'; apagar a odd rebaixa.
    if ("resultado" in safe or "odd" in safe) and antes is not None:
        res_final = safe.get("resultado", antes["resultado"])
        odd_final = safe.get("odd", antes["odd"])
        params.append(estado_extracao(res_final, odd_final))
        sets.append(f"extraction_state = ${len(params)}")
    elif "resultado" in safe:  # snapshot falhou: regra antiga (só resultado)
        params.append("resolvida" if safe["resultado"] in _RESULTADOS_VALIDOS else "aberta")
        sets.append(f"extraction_state = ${len(params)}")

    if origem.get("limpa"):
        sets += ["moeda = NULL", "stake_orig = NULL", "cotacao = NULL"]
    elif "stake_orig" in origem:
        params.append(Decimal(str(origem["stake_orig"])))
        sets.append(f"stake_orig = ${len(params)}")

    # Procedência do rótulo de tipster (Fase 0): grava origem_tipster quando o tipster
    # muda. Sem origem declarada → 'humano' (só o botão de sugestão manda 'sugerido').
    # Tipster limpo (vazio) → NULL. origem_tipster ∉ _SIG_COLS → não mexe na assinatura.
    if "tipster" in safe:
        _tip = (safe["tipster"] or "").strip()
        params.append((campos.get("origem_tipster") or "humano") if _tip else None)
        sets.append(f"origem_tipster = ${len(params)}")
        sets.append("sugestao_em = NOW()")   # s488: daqui em diante o automático não mexe

    # Ponto de retorno SEM assinatura: fallback se a corrida abaixo estourar a unique.
    sets_base, params_base = list(sets), list(params)

    # Recalcula a assinatura quando a edição toca o hash — senão a linha fica com a
    # assinatura velha e uma re-extração do mesmo bilhete duplica.
    if antes is not None and not _SIG_COLS.isdisjoint(safe):
        nova_sig = await _assinatura_pos_edicao(conn, antes, safe, dono, bilhete_id)
        if nova_sig:
            params.append(nova_sig)
            sets.append(f"assinatura = ${len(params)}")

    async def _exec(sets_: list, params_: list) -> str:
        p = list(params_)
        p.append(bilhete_id)
        id_ph = len(p)
        p.append(dono)
        return await conn.execute(
            f"UPDATE bilhetes SET {', '.join(sets_)}, atualizado_em = NOW() "
            f"WHERE id = ${id_ph} AND dono = ${len(p)}", *p)

    try:
        result = await _exec(sets, params)
    except asyncpg.UniqueViolationError:
        # Corrida: alguém ocupou a assinatura entre a checagem e o UPDATE. A edição do
        # usuário não pode falhar por isso — regrava sem tocar na assinatura.
        logger.warning("assinatura pós-edição colidiu em corrida no bilhete %s; "
                       "edição aplicada mantendo a assinatura atual", bilhete_id)
        result = await _exec(sets_base, params_base)
    ok = result.split()[-1] == "1"
    if ok and antes is not None:
        await _registrar_correcoes(conn, bilhete_id, dono, antes, safe, rastro)
    return ok


async def set_casa_dominio(dono: str, casa: str, dominio: str) -> None:
    """Guarda o domínio de uma casa (por dono) para o favicon. Upsert idempotente.
    Domínio vazio vira NULL (cai no fallback do faviconUrl)."""
    if not casa.strip():
        return
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO casas_meta (dono, casa, dominio) VALUES ($1, $2, $3)
               ON CONFLICT (dono, casa)
               DO UPDATE SET dominio = EXCLUDED.dominio, atualizado_em = NOW()""",
            dono, casa.strip(), (dominio or "").strip() or None)


async def get_casas_dominios(dono: str) -> dict:
    """Mapa casa→domínio do dono (só casas com domínio definido)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT casa, dominio FROM casas_meta WHERE dono = $1 AND dominio IS NOT NULL", dono)
    return {r["casa"]: r["dominio"] for r in rows}


async def get_custo_store(dono: str) -> dict | None:
    """Custos do dono (Custo por Tipster + Custos Gerais + o TIPO de cobrança) — ver database.custo_store.
    Retorna None se o dono AINDA NÃO tem registro (servidor "vazio" → o front sabe
    que precisa importar do navegador). custo_tipster = {tipster:{"YYYY-MM":val}};
    custo_geral = [{id,tipo,values}]. Espelha get_casas_dominios. JSONB volta como
    str no asyncpg (sem codec) → json.loads."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT custo_tipster, custo_geral, custo_tipster_meta FROM custo_store WHERE dono = $1", dono)
    if row is None:
        return None
    ct = row["custo_tipster"]
    cg = row["custo_geral"]
    meta = row["custo_tipster_meta"]
    if isinstance(ct, str):
        ct = json.loads(ct)
    if isinstance(cg, str):
        cg = json.loads(cg)
    if isinstance(meta, str):
        meta = json.loads(meta)
    return {"custo_tipster": ct or {}, "custo_geral": cg or [],
            "custo_tipster_meta": meta or {}}


def _unir_custo_tipster(velho: dict, novo: dict) -> dict:
    """União MÊS A MÊS, não por tipster. `custo_tipster` é {tipster: {'AAAA-MM': v}};
    unir só no primeiro nível trocaria o mapa inteiro de um tipster e apagaria meses
    que só existem do outro lado — que é justamente o dado que a semeadura veio
    salvar. O novo vence no mês que os dois têm."""
    out = {t: dict(m or {}) for t, m in (velho or {}).items()}
    for t, meses in (novo or {}).items():
        out.setdefault(t, {}).update(meses or {})
    return out


def _unir_custo_geral(velho: list, novo: list) -> list:
    """União por `id`. `custo_geral` é uma LISTA de {id, tipo, values}, então
    concatenar duplicaria a linha 'VPS' em vez de uni-la. Quem não tem `id` entra
    como linha nova: sem chave não há como decidir que é a mesma."""
    out, por_id = [], {}
    for linha in list(velho or []) + list(novo or []):
        if not isinstance(linha, dict):
            continue
        chave = linha.get("id")
        if chave is None:
            out.append(linha)
            continue
        if chave in por_id:
            alvo = por_id[chave]
            vals = dict(alvo.get("values") or {})
            vals.update(linha.get("values") or {})
            alvo.update({k: v for k, v in linha.items() if k != "values"})
            alvo["values"] = vals
        else:
            copia = dict(linha)
            copia["values"] = dict(linha.get("values") or {})
            por_id[chave] = copia
            out.append(copia)
    return out


# ── Merge de três vias (s459, auditoria de 17/11 — NAVEGADOR A1, ESCALA A11) ────────────
# O front manda o estado INTEIRO e o servidor substituía. Duas abas (ou celular + PC): a aba
# aberta antes gravava o estado velho dela por cima e o lançamento da outra SUMIA, sem erro
# (medido: "Tip Dois R$ 250" apagado). Agora o front manda também a `base` (o que ele leu do
# servidor), e o servidor aplica só a DIFERENÇA base → novo sobre o que está gravado agora.
# Quem não manda `base` (aba com o JS antigo) continua substituindo, como antes.

def _diff_dict(atual: dict, base: dict, novo: dict) -> dict:
    """Aplica em `atual` o que mudou de `base` para `novo`, chave a chave."""
    out = dict(atual or {})
    base, novo = base or {}, novo or {}
    for k in set(base) | set(novo):
        if base.get(k) == novo.get(k):
            continue
        if k in novo:
            out[k] = novo[k]
        else:
            out.pop(k, None)
    return out


def _diff_custo_tipster(atual: dict, base: dict, novo: dict) -> dict:
    out = {t: dict(m or {}) for t, m in (atual or {}).items()}
    base, novo = base or {}, novo or {}
    for t in set(base) | set(novo):
        if t in base and t not in novo:
            out.pop(t, None)                     # a aba apagou o tipster inteiro
            continue
        b, n = base.get(t) or {}, novo.get(t) or {}
        if b == n and t in base:
            continue
        out[t] = _diff_dict(out.get(t) or {}, b, n)
    return out


def _diff_custo_geral(atual: list, base: list, novo: list) -> list:
    def por_id(lista):
        return {l.get("id"): l for l in (lista or []) if isinstance(l, dict) and l.get("id") is not None}
    bmap, nmap = por_id(base), por_id(novo)
    out = [dict(l, values=dict(l.get("values") or {}))
           for l in (atual or []) if isinstance(l, dict)]
    apagados = set(bmap) - set(nmap)
    out = [l for l in out if l.get("id") not in apagados]
    omap = por_id(out)
    for i, n in nmap.items():
        b, o = bmap.get(i), omap.get(i)
        if o is None:
            if b is None or n != b:              # linha nova (ou editada depois de apagada lá)
                novo_l = dict(n, values=dict(n.get("values") or {}))
                out.append(novo_l)
                omap[i] = novo_l
            continue
        if b is None:                            # as duas abas criaram o mesmo id
            o["values"] = {**o.get("values", {}), **(n.get("values") or {})}
            o.update({k: v for k, v in n.items() if k != "values"})
            continue
        for k in (set(b) | set(n)) - {"values"}:
            if b.get(k) != n.get(k):
                o[k] = n.get(k)
        o["values"] = _diff_dict(o.get("values") or {}, b.get("values") or {}, n.get("values") or {})
    # Linha sem id não tem chave para fundir: a do `novo` entra se não estava na base.
    out += [l for l in (novo or []) if isinstance(l, dict) and l.get("id") is None
            and l not in (base or [])]
    return out


async def salvar_custo_store(dono: str, custo_tipster: dict, custo_geral: list,
                             semear: bool = False, base: dict | None = None) -> None:
    """Upsert do blob de custos do dono. Substitui o registro inteiro — o front
    sempre manda o estado completo (como o localStorage fazia). Espelha
    salvar_casa_config. Passa JSON como texto + cast ::jsonb (sem codec global).

    `semear=True` UNE com o que já está lá, pelo mesmo motivo do
    `salvar_custo_conta`: o dono pode ter conjuntos diferentes em máquinas
    diferentes, nenhum no servidor, e a primeira a escrever não pode encolher a
    outra. A união é feita em Python, e não com `||`, porque nenhuma das duas
    estruturas une corretamente no primeiro nível (ver as duas funções acima)."""
    ct = custo_tipster if isinstance(custo_tipster, dict) else {}
    cg = custo_geral if isinstance(custo_geral, list) else []
    pool = await get_pool()
    async with pool.acquire() as conn:
        if base is not None and not semear:
            b_ct = base.get("custo_tipster") if isinstance(base.get("custo_tipster"), dict) else {}
            b_cg = base.get("custo_geral") if isinstance(base.get("custo_geral"), list) else []
            async with conn.transaction():
                row = await conn.fetchrow(
                    "SELECT custo_tipster, custo_geral FROM custo_store "
                    "WHERE dono = $1 FOR UPDATE", dono)
                a_ct, a_cg = ({}, []) if row is None else (row["custo_tipster"], row["custo_geral"])
                if isinstance(a_ct, str):
                    a_ct = json.loads(a_ct)
                if isinstance(a_cg, str):
                    a_cg = json.loads(a_cg)
                ct = _diff_custo_tipster(a_ct or {}, b_ct, ct)
                cg = _diff_custo_geral(a_cg or [], b_cg, cg)
                await conn.execute(
                    "INSERT INTO custo_store (dono, custo_tipster, custo_geral, atualizado_em) "
                    "VALUES ($1, $2::jsonb, $3::jsonb, NOW()) "
                    "ON CONFLICT (dono) DO UPDATE SET custo_tipster = EXCLUDED.custo_tipster, "
                    "custo_geral = EXCLUDED.custo_geral, atualizado_em = NOW()",
                    dono, json.dumps(ct), json.dumps(cg))
            return
        if semear:
            # Lê e grava na MESMA conexão e transação: entre um e outro cabe a
            # escrita de outra aba do mesmo dono, e a união perderia o que ela pôs.
            async with conn.transaction():
                row = await conn.fetchrow(
                    "SELECT custo_tipster, custo_geral FROM custo_store "
                    "WHERE dono = $1 FOR UPDATE", dono)
                if row is not None:
                    v_ct, v_cg = row["custo_tipster"], row["custo_geral"]
                    if isinstance(v_ct, str):
                        v_ct = json.loads(v_ct)
                    if isinstance(v_cg, str):
                        v_cg = json.loads(v_cg)
                    ct = _unir_custo_tipster(v_ct or {}, ct)
                    cg = _unir_custo_geral(v_cg or [], cg)
                await conn.execute(
                    "INSERT INTO custo_store (dono, custo_tipster, custo_geral, atualizado_em) "
                    "VALUES ($1, $2::jsonb, $3::jsonb, NOW()) "
                    "ON CONFLICT (dono) DO UPDATE SET custo_tipster = EXCLUDED.custo_tipster, "
                    "custo_geral = EXCLUDED.custo_geral, atualizado_em = NOW()",
                    dono, json.dumps(ct), json.dumps(cg))
            return
        await conn.execute(
            "INSERT INTO custo_store (dono, custo_tipster, custo_geral, atualizado_em) "
            "VALUES ($1, $2::jsonb, $3::jsonb, NOW()) "
            "ON CONFLICT (dono) DO UPDATE SET custo_tipster = EXCLUDED.custo_tipster, "
            "custo_geral = EXCLUDED.custo_geral, atualizado_em = NOW()",
            dono, json.dumps(ct), json.dumps(cg))


COBRANCAS = ("mensalidade", "staking", "temporada", "sem_cobranca")


async def salvar_cobranca_tipster(dono: str, tipster: str, cobranca: str,
                                  parametro: str = "", ate: str = "") -> dict:
    """Grava (ou apaga) o tipo de cobrança de UM tipster.

    `cobranca` vazio apaga a chave e o tipster volta a "a definir" — que é diferente
    de `sem_cobranca`, onde o dono AFIRMOU que não paga. Um é ausência de resposta,
    o outro é a resposta."""
    nome = (tipster or "").strip()
    if not nome:
        raise ValueError("tipster é obrigatório")
    cob = (cobranca or "").strip()
    if cob and cob not in COBRANCAS:
        raise ValueError("cobrança inválida")

    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            blob = await conn.fetchval(
                "SELECT custo_tipster_meta FROM custo_store WHERE dono = $1 FOR UPDATE", dono)
            meta = json.loads(blob) if isinstance(blob, str) else blob
            meta = dict(meta or {})
            if not cob:
                meta.pop(nome, None)
            else:
                item = {"cobranca": cob}
                if (parametro or "").strip():
                    item["parametro"] = parametro.strip()
                if cob == "temporada" and (ate or "").strip():
                    item["ate"] = ate.strip()
                meta[nome] = item
            await conn.execute(
                "INSERT INTO custo_store (dono, custo_tipster_meta, atualizado_em) "
                "VALUES ($1, $2::jsonb, NOW()) "
                "ON CONFLICT (dono) DO UPDATE SET custo_tipster_meta = EXCLUDED.custo_tipster_meta, "
                "atualizado_em = NOW()",
                dono, json.dumps(meta))
    return {"tipster": nome, "cobranca": cob or None}


async def get_custo_conta(dono: str) -> dict | None:
    """Custo por conta/fornecedor do dono ({"fornecedor||casa": numero}) — coluna
    custo_conta de custo_store. Retorna None se o dono não tem registro nenhum. O
    row pode existir (do import de tipster/geral) com custo_conta vazio; a rota
    decide `existe` pela NÃO-vacuidade do dict. JSONB→str no asyncpg → json.loads."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT custo_conta FROM custo_store WHERE dono = $1", dono)
    if row is None:
        return None
    v = row["custo_conta"]
    if isinstance(v, str):
        v = json.loads(v)
    return {"custo_conta": v or {}}


async def salvar_custo_conta(dono: str, custo_conta: dict, semear: bool = False,
                             base: dict | None = None) -> None:
    """Upsert do custo por conta/fornecedor, tocando SÓ a coluna custo_conta (não
    mexe em custo_tipster/custo_geral). Front manda o estado completo. Linha nova
    nasce com os outros custos no default da coluna ('{}'/'[]').

    `semear=True` UNE em vez de substituir, e existe por um caso medido: o custo
    viveu anos só no localStorage, então o mesmo dono pode ter conjuntos DIFERENTES
    em máquinas diferentes, nenhum deles no servidor. Se a máquina com menos chaves
    escrever primeiro, ela vira a verdade e a outra adota o conjunto menor na carga
    seguinte — dado perdido sem erro nenhum. Na união o servidor só CRESCE.

    A edição normal (`semear=False`) continua substituindo, e tem de continuar:
    apagar um custo é tirar a chave do dict, e união nenhuma apaga chave."""
    if base is not None and not semear:
        # s459: merge de três vias (ver `_diff_dict`), pelo mesmo motivo do blob de tipster.
        pool = await get_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                atual = await conn.fetchval(
                    "SELECT custo_conta FROM custo_store WHERE dono = $1 FOR UPDATE", dono)
                if isinstance(atual, str):
                    atual = json.loads(atual)
                novo = _diff_dict(atual or {}, base if isinstance(base, dict) else {},
                                  custo_conta if isinstance(custo_conta, dict) else {})
                await conn.execute(
                    "INSERT INTO custo_store (dono, custo_conta, atualizado_em) "
                    "VALUES ($1, $2::jsonb, NOW()) "
                    "ON CONFLICT (dono) DO UPDATE SET custo_conta = EXCLUDED.custo_conta, "
                    "atualizado_em = NOW()",
                    dono, json.dumps(novo))
        return
    cc = json.dumps(custo_conta if isinstance(custo_conta, dict) else {})
    # `||` de jsonb é right-biased: mantém o que já estava e deixa o novo vencer
    # onde as chaves coincidem.
    fonte = ("COALESCE(custo_store.custo_conta, '{}'::jsonb) || EXCLUDED.custo_conta"
             if semear else "EXCLUDED.custo_conta")
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO custo_store (dono, custo_conta, atualizado_em) "
            "VALUES ($1, $2::jsonb, NOW()) "
            f"ON CONFLICT (dono) DO UPDATE SET custo_conta = {fonte}, atualizado_em = NOW()",
            dono, cc)


# ── Preço do fornecedor, com vigência (s348, Fatia 1) ────────────────────────
# O preço mora em `fornecedor_preco`; `custo_store.custo_conta` vira VISTA dele.
# Toda escrita aqui reespelha o vigente de hoje lá, na mesma transação — duas
# formas do mesmo dado, nunca duas fontes.
#
# ⚠️ asyncpg não converte tipo: NUMERIC exige Decimal (float levanta DataError) e
# DATE exige datetime.date. Sem `::numeric`/`::date` no SQL — com o cast o tipo do
# parâmetro fica ambíguo; sem ele vem da coluna. Ver CLAUDE.md.

def _preco_chave(fornecedor: str, casa: str) -> str:
    """A chave do JSONB legado. Mesma grafia que o dashboard monta em custoData."""
    return f"{(fornecedor or '').strip()}||{(casa or '').strip()}"


def _preco_vigente_em(linhas: list[dict], quando: date) -> float | None:
    """O valor que valia em `quando`: a linha de maior `vigente_desde` que não é
    posterior a ele. Nenhuma → None (o preço ainda não existia naquela data)."""
    validas = [l for l in linhas if l["vigente_desde"] <= quando]
    if not validas:
        return None
    return float(max(validas, key=lambda l: l["vigente_desde"])["valor"])


async def listar_precos_fornecedor(dono: str) -> list[dict]:
    """Todo o histórico de preço do dono, mais novo primeiro. `valor` sai float e
    `vigente_desde` sai ISO — a rota devolve JSON, não Decimal nem date."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, fornecedor, casa, valor, vigente_desde FROM fornecedor_preco "
            "WHERE dono = $1 ORDER BY fornecedor, casa, vigente_desde DESC", dono)
    return [{"id": r["id"], "fornecedor": r["fornecedor"], "casa": r["casa"],
             "valor": float(r["valor"]), "vigente_desde": r["vigente_desde"].isoformat()}
            for r in rows]


async def _espelhar_custo_conta(conn, dono: str, fornecedor: str, casa: str) -> float | None:
    """Reescreve `custo_store.custo_conta[par]` com o preço vigente HOJE. Roda dentro
    da transação de quem chamou. Par que ficou sem preço nenhum sai da chave — deixar
    o valor velho lá faria a tela antiga mostrar um preço que já não existe."""
    rows = await conn.fetch(
        "SELECT valor, vigente_desde FROM fornecedor_preco "
        "WHERE dono = $1 AND fornecedor = $2 AND casa = $3", dono, fornecedor, casa)
    vigente = _preco_vigente_em([dict(r) for r in rows], date.today())

    row = await conn.fetchrow(
        "SELECT custo_conta FROM custo_store WHERE dono = $1 FOR UPDATE", dono)
    atual = row["custo_conta"] if row else {}
    if isinstance(atual, str):
        atual = json.loads(atual)
    atual = dict(atual or {})

    chave = _preco_chave(fornecedor, casa)
    if vigente is None:
        atual.pop(chave, None)
    else:
        atual[chave] = vigente

    await conn.execute(
        "INSERT INTO custo_store (dono, custo_conta, atualizado_em) "
        "VALUES ($1, $2::jsonb, NOW()) "
        "ON CONFLICT (dono) DO UPDATE SET custo_conta = EXCLUDED.custo_conta, atualizado_em = NOW()",
        dono, json.dumps(atual))
    return vigente


async def registrar_preco_fornecedor(dono: str, fornecedor: str, casa: str,
                                     valor, vigente_desde) -> dict:
    """Grava um preço a partir de uma data. Dois registros na MESMA data são o mesmo
    degrau (UPSERT), não dois — senão um erro de digitação viraria história."""
    fornecedor = (fornecedor or "").strip()
    casa = (casa or "").strip()
    if not fornecedor or not casa:
        raise ValueError("fornecedor e casa são obrigatórios")
    try:
        v = Decimal(str(valor))
    except (InvalidOperation, TypeError):
        raise ValueError("valor inválido")
    if v <= 0:
        raise ValueError("o preço tem de ser maior que zero")
    d = vigente_desde if isinstance(vigente_desde, date) else date.fromisoformat(str(vigente_desde))

    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "INSERT INTO fornecedor_preco (dono, fornecedor, casa, valor, vigente_desde) "
                "VALUES ($1, $2, $3, $4, $5) "
                "ON CONFLICT (dono, fornecedor, casa, vigente_desde) "
                "DO UPDATE SET valor = EXCLUDED.valor RETURNING id",
                dono, fornecedor, casa, v, d)
            vigente = await _espelhar_custo_conta(conn, dono, fornecedor, casa)
    return {"id": row["id"], "fornecedor": fornecedor, "casa": casa,
            "valor": float(v), "vigente_desde": d.isoformat(), "vigente_hoje": vigente}


async def remover_preco_fornecedor(dono: str, preco_id: int) -> bool:
    """Apaga UM degrau do histórico (registro errado). O espelho é refeito a partir
    do que sobrou, então apagar o degrau de hoje faz o anterior voltar a valer."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "DELETE FROM fornecedor_preco WHERE dono = $1 AND id = $2 "
                "RETURNING fornecedor, casa", dono, preco_id)
            if row is None:
                return False
            await _espelhar_custo_conta(conn, dono, row["fornecedor"], row["casa"])
    return True


# ── Sugerir tipsters automático (s488) ────────────────────────────────────────
# Roda no fim do processamento da conta. Quem decide o nome é a MESMA régua do botão
# (`/tipsters/sugerir` + matcher da tela); aqui só se diz quais apostas entram e se grava.

async def sugerir_auto_ligado(dono: str) -> bool:
    pool = await get_pool()
    async with pool.acquire() as conn:
        return bool(await conn.fetchval(
            "SELECT sugerir_auto_desde IS NOT NULL FROM usuarios WHERE username = $1", dono))


async def definir_sugerir_auto(dono: str, ligado: bool) -> None:
    """Ligar conta a partir de AGORA: o que entrou com ele desligado fica como está.
    Ligar de novo o que já está ligado não mexe na data."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE usuarios SET sugerir_auto_desde = "
            "CASE WHEN $2 THEN COALESCE(sugerir_auto_desde, NOW()) END, "
            "atualizado_em = NOW() WHERE username = $1", dono, ligado)


async def pendentes_de_sugestao(dono: str, casa: str, parceiro: str) -> list[dict] | None:
    """Apostas da conta que o automático ainda não tentou. None = está desligado."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        desde = await conn.fetchval(
            "SELECT sugerir_auto_desde FROM usuarios WHERE username = $1", dono)
        if desde is None:
            return None
        rows = await conn.fetch(
            "SELECT id, casa, esporte, aposta, stake, descricao FROM bilhetes "
            "WHERE dono = $1 AND casa = $2 AND parceiro = $3 AND criado_em >= $4 "
            f"AND sugestao_em IS NULL AND {_PENDENCIAS_SQL['sem_tipster']} ORDER BY id",
            dono, casa, parceiro, desde)
    return [dict(r) for r in rows]


async def gravar_sugestoes(dono: str, tentados: list[int], sugestoes: dict[int, str]) -> int:
    """Grava o que foi sugerido e marca todas as tentadas. Devolve quantas ganharam tipster.

    Nunca por cima de tipster que já está lá: entre a leitura e esta escrita o usuário pode
    ter digitado o dele, e o dele vale. Só tipster ATIVO do cadastro entra."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            rows = await conn.fetch(
                "UPDATE bilhetes b SET tipster = t.nome, origem_tipster = 'sugerido', "
                "sugestao_em = NOW(), atualizado_em = NOW() "
                "FROM unnest($2::int[], $3::text[]) AS s(bid, nome) "
                "JOIN tipsters t ON t.dono = $1 AND t.nome = s.nome AND NOT t.arquivado "
                "WHERE b.id = s.bid AND b.dono = $1 AND btrim(COALESCE(b.tipster, '')) = '' "
                "RETURNING b.id",
                dono, list(sugestoes.keys()), list(sugestoes.values()))
            await conn.execute(
                "UPDATE bilhetes SET sugestao_em = NOW() "
                "WHERE dono = $1 AND id = ANY($2::int[]) AND sugestao_em IS NULL",
                dono, tentados)
    return len(rows)


async def set_tipster_bulk(ids: list[int], tipster: str, dono: str) -> int:
    """Atribui o mesmo tipster a várias apostas de uma vez (1 UPDATE atômico).
    Só toca linhas do próprio dono. Retorna quantas foram atualizadas."""
    if not ids:
        return 0
    # Bulk é operação MANUAL → procedência 'humano' (tipster vazio → NULL). Fase 0.
    origem = "humano" if (tipster or "").strip() else None
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE bilhetes SET tipster = $1, origem_tipster = $4, sugestao_em = NOW(), "
            "atualizado_em = NOW() "
            "WHERE id = ANY($2) AND dono = $3",
            tipster, ids, dono, origem,
        )
    n = int(result.split()[-1])
    if n:
        # Cadastro automático: o tipster passa a existir na base ao ser atribuído.
        await garantir_tipster(dono, tipster)
    return n


async def reativar_parceiro(parceiro_id: int, dono: str) -> bool:
    """Reativar reabre a janela de vida: o fim volta a ser NULL (s322). Sem isso a conta
    voltaria a existir carregando um fim antigo, e o custo dela sumiria de todo período
    posterior ao arquivamento — inclusive dos dias em que ela já está em uso de novo."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE parceiros SET arquivado = FALSE, arquivada_em = NULL "
            "WHERE id = $1 AND dono = $2", parceiro_id, dono
        )
    return result.split()[-1] == "1"


# Retenção da lixeira de contas excluídas. Ver `lixeira_contas` em database.py.
LIXEIRA_DIAS = 7


async def resumo_parceiro(parceiro_id: int, dono: str) -> dict | None:
    """Identidade da conta + quantas apostas ela tem HOJE no banco.

    Alimenta o modal de confirmação da exclusão. A contagem sai da mesma cláusula
    que o DELETE vai usar (`dono + casa + parceiro`), então o número exibido é
    exatamente o que será apagado — não uma estimativa de outra fonte.

    Não serve `/dashboard/data` para isso de propósito: aquele feed é cacheado e,
    em conta que lê planilha viva, chega a atrasar dezenas de minutos — mostraria
    um número desatualizado numa tela que promete "isto será apagado".
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT id, casa, nome, arquivado FROM parceiros WHERE id = $1 AND dono = $2",
            parceiro_id, dono,
        )
        if not row:
            return None
        n = await conn.fetchval(
            "SELECT COUNT(*) FROM bilhetes WHERE dono = $1 AND casa = $2 AND parceiro = $3",
            dono, row["casa"], row["nome"],
        )
    return {"id": row["id"], "casa": row["casa"], "nome": row["nome"],
            "arquivado": row["arquivado"], "bilhetes": int(n or 0)}


async def excluir_parceiro(parceiro_id: int, dono: str, confirmar_nome: str) -> dict:
    """Exclui a conta e TODAS as apostas dela. Irreversível pela UI.

    `confirmar_nome` tem de bater com o nome gravado. A UI já exige que o operador
    digite o nome, mas a rota é destrutiva e não pode depender só do cliente para
    isso: sem a conferência aqui, um `DELETE /parceiros/7` disparado por engano
    (histórico do navegador, script, curl) apagaria o histórico inteiro de uma conta.

    Tudo numa transação, nesta ordem:
      1. purga da lixeira o que passou de LIXEIRA_DIAS (preguiçosa, sem cron);
      2. DELETE dos bilhetes com RETURNING to_jsonb — a MESMA operação que apaga
         é a que produz o snapshot, então é impossível gravar uma lixeira que não
         corresponda ao que saiu;
      3. grava o snapshot em `lixeira_contas`;
      4. DELETE da linha em `parceiros`.

    Escopo do que NÃO é apagado, e por quê:
      · `correcoes` e `uso_tokens` — só têm `casa`, não `parceiro`: não há como
        escopar por conta. São log de aprendizado da extração e de custo, não dado
        da conta.
      · `casas_meta` / `casa_config` — pertencem à CASA, que continua existindo
        (pode ter outras contas, e recriar uma conta lá deve voltar com o favicon
        e a curadoria intactos).
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "SELECT casa, nome, arquivado FROM parceiros WHERE id = $1 AND dono = $2",
                parceiro_id, dono,
            )
            if not row:
                return {"ok": False, "motivo": "Conta não encontrada."}
            casa, nome = row["casa"], row["nome"]
            if (confirmar_nome or "").strip() != nome:
                return {"ok": False, "motivo": "O nome digitado não confere com o da conta."}

            await conn.execute(
                "DELETE FROM lixeira_contas WHERE excluido_em < NOW() - ($1 || ' days')::interval",
                str(LIXEIRA_DIAS),
            )
            snap = await conn.fetch(
                "DELETE FROM bilhetes b WHERE b.dono = $1 AND b.casa = $2 AND b.parceiro = $3 "
                "RETURNING to_jsonb(b.*) AS linha",
                dono, casa, nome,
            )
            linhas = [r["linha"] for r in snap]
            # A caixa da conta sairia sozinha pelo ON DELETE CASCADE de `parceiros`.
            # Ela entra no MESMO snapshot, pela MESMA operação que apaga: restaurar a
            # conta e perder o dinheiro lançado seria a lixeira meio-cheia.
            snap_caixa = await conn.fetch(
                "DELETE FROM caixa_mov c WHERE c.dono = $1 AND c.parceiro_id = $2 "
                "RETURNING to_jsonb(c.*) AS linha",
                dono, parceiro_id,
            )
            caixa = [r["linha"] for r in snap_caixa]
            # asyncpg devolve jsonb como str (sem codec global registrado); o array
            # inteiro entra como texto + cast ::jsonb — mesmo padrão de salvar_casa_config.
            await conn.execute(
                "INSERT INTO lixeira_contas (dono, casa, parceiro, arquivado, n_bilhetes, bilhetes, caixa) "
                "VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7::jsonb)",
                dono, casa, nome, row["arquivado"], len(linhas),
                "[" + ",".join(linhas) + "]",
                "[" + ",".join(caixa) + "]",
            )
            await conn.execute(
                "DELETE FROM parceiros WHERE id = $1 AND dono = $2", parceiro_id, dono
            )
    logger.info("conta excluída: dono=%s casa=%s parceiro=%s bilhetes=%d (lixeira %dd)",
                dono, casa, nome, len(linhas), LIXEIRA_DIAS)
    return {"ok": True, "casa": casa, "nome": nome,
            "bilhetes_excluidos": len(linhas), "lixeira_dias": LIXEIRA_DIAS}


async def renomear_parceiro(parceiro_id: int, novo_nome: str, dono: str) -> dict:
    """Renomeia a conta mantendo a casa. Wrapper fino de `editar_parceiro`."""
    return await editar_parceiro(parceiro_id, novo_nome, None, dono)


async def editar_parceiro(parceiro_id: int, novo_nome: str, nova_casa: str | None,
                          dono: str, adquirida_em: date | None = None,
                          moeda: str | None = None) -> dict:
    """Edita a conta (nome e/ou casa), propaga aos bilhetes E recalcula a assinatura.

    Os bilhetes referenciam o parceiro por TEXTO (`bilhetes.casa + bilhetes.parceiro`), então
    sem propagar os dois as apostas ficariam órfãs. E `casa` e `parceiro` entram JUNTOS no hash
    de `_assinatura` — com ou sem código de bilhete —, então sem RECALCULAR a assinatura toda
    conta editada ficava com o hash antigo: a próxima captura da mesma conta calculava uma
    assinatura nova, não colidia com nada, o UPSERT não dedupava e o histórico inteiro
    DUPLICAVA. Mesma família do `_assinatura_pos_edicao` (s145), que cobriu a edição de
    bilhete e deixou a conta de fora.

    `nova_casa=None` (ou igual à atual) = só rename — o caminho que a rota /renomear usa desde
    a s198. Mover de casa é a extensão da s312: o modal de edição passou a oferecer a casa
    porque "fornecedor" e "casa errada" eram os dois motivos reais de mexer numa conta, e o
    fornecedor mora DENTRO do nome (modelo "Parceiro [Fornecedor]"). Quem chama resolve a
    grafia por `casa_canonica` ANTES — casa é texto, e uma gêmea por caixa nasceria aqui.

    `adquirida_em` (s322) é opcional e `None` = NÃO MEXE. Ela abre a janela de vida que
    decide em quais períodos o custo da conta aparece, e o valor que o backfill chutou (a
    menor entre `criado_em` e a 1ª aposta) erra sempre que a conta foi comprada bem antes de
    apostar — é o único jeito de corrigir isso à mão. Escrita ANTES da checagem de "nada
    mudou": trocar só a data é uma edição legítima, e o atalho de saída a engoliria.

    `moeda` (s391) segue a mesma regra: `None` = não mexe, gravada antes do atalho. Trocar a
    moeda vale DAQUI PARA FRENTE (decisão do Feca, 03/10/2026): nenhum bilhete é
    reconvertido. A aposta liquidada tem a stake congelada pelo UPSERT; a aberta é refrescada
    pela recaptura e passa a converter pela moeda nova, que é a leitura certa do que a casa
    mostra.

    Tudo numa transação. Retorna {ok, motivo?, casa, nome, bilhetes_atualizados,
    assinaturas_recalculadas}.
    """
    novo_nome = (novo_nome or "").strip()
    if not novo_nome:
        return {"ok": False, "motivo": "Nome vazio."}
    nova_casa = (nova_casa or "").strip() or None
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "SELECT casa, nome FROM parceiros WHERE id = $1 AND dono = $2", parceiro_id, dono
            )
            if not row:
                return {"ok": False, "motivo": "Conta não encontrada."}
            casa, antigo = row["casa"], row["nome"]
            if adquirida_em is not None:
                # Coluna DATE: o asyncpg não converte — string aqui levanta
                # "'str' object has no attribute 'toordinal'" DENTRO do driver (s314).
                await conn.execute(
                    "UPDATE parceiros SET adquirida_em = $1 WHERE id = $2 AND dono = $3",
                    adquirida_em, parceiro_id, dono,
                )
            if moeda is not None:
                await conn.execute(
                    "UPDATE parceiros SET moeda = $1 WHERE id = $2 AND dono = $3",
                    moeda, parceiro_id, dono,
                )
            destino = nova_casa or casa
            if antigo == novo_nome and destino == casa:
                return {"ok": True, "casa": casa, "nome": antigo,
                        "bilhetes_atualizados": 0, "assinaturas_recalculadas": 0}
            # Colisão: já existe outra conta com esse nome na casa de DESTINO (viola UNIQUE).
            existe = await conn.fetchval(
                "SELECT 1 FROM parceiros WHERE dono = $1 AND casa = $2 AND nome = $3 AND id <> $4",
                dono, destino, novo_nome, parceiro_id,
            )
            if existe:
                return {"ok": False, "motivo": "Já existe uma conta com esse nome nesta casa."}
            await conn.execute(
                "UPDATE parceiros SET casa = $1, nome = $2 WHERE id = $3 AND dono = $4",
                destino, novo_nome, parceiro_id, dono,
            )
            # Lê ANTES de mexer: o recálculo precisa do conteúdo que entra no hash.
            antes = await conn.fetch(
                """SELECT id, casa, parceiro, data, aposta, descricao, stake, odd,
                          codigo_bilhete, assinatura
                     FROM bilhetes
                    WHERE dono = $1 AND casa = $2 AND parceiro = $3
                    ORDER BY id""",
                dono, casa, antigo,
            )
            res = await conn.execute(
                "UPDATE bilhetes SET casa = $1, parceiro = $2 "
                "WHERE dono = $3 AND casa = $4 AND parceiro = $5",
                destino, novo_nome, dono, casa, antigo,
            )
            # Recálculo DEPOIS do UPDATE: a checagem de colisão do `_assinatura_pos_edicao`
            # procura irmãs "na mesma conta", que só agora é a nova (casa E nome).
            # Uma consulta por bilhete — a conta é a unidade de trabalho do operador (dezenas
            # a poucas centenas de linhas), e roda uma vez por edição, não por extração.
            recalculadas = 0
            for b in antes:
                nova = await _assinatura_pos_edicao(
                    conn, b, {"casa": destino, "parceiro": novo_nome}, dono, b["id"])
                if nova:
                    await conn.execute(
                        "UPDATE bilhetes SET assinatura = $1 WHERE id = $2 AND dono = $3",
                        nova, b["id"], dono,
                    )
                    recalculadas += 1
    return {"ok": True, "casa": destino, "nome": novo_nome,
            "bilhetes_atualizados": int(res.split()[-1]),
            "assinaturas_recalculadas": recalculadas}


# Escopo do pré-dedup por código: a CONTA, não o dono.
#
# O UPSERT trata conta como espaço separado (`UNIQUE (dono, casa, parceiro, assinatura)`),
# mas o pré-dedup filtrava só por `dono` — então um bilhete que já existisse em QUALQUER
# conta do dono era descartado ANTES de chegar na IA e nunca entrava na conta que estava
# sendo extraída. Foi o que fez a 2ª extração da Tivo (s198) trazer 2 de 25: os outros 20
# estavam na conta órfã, invisível, e o operador poderia repetir a extração à vontade sem
# nunca ver o lote aparecer. Casa+parceiro chegam como filtro OPCIONAL para não mudar os
# chamadores que não têm a conta em mãos (o comportamento antigo é o fallback).
#
# ⚠️ **`tabela` não é enfeite: sem ele, este filtro MATA em silêncio a query que tem JOIN.**
# `bilhetes` e `bloco_visto` têm as duas colunas (`casa`, `parceiro`/`casa`), então um
# ` AND casa = $3` cru vira `AmbiguousColumnError` dentro do `except` do chamador, que
# devolve `{}` e segue "sem pular nada". Foi assim que a barreira de recaptura ficou MORTA
# de 09/09 a 20/09 com o CI verde: ela nunca pulou um bloco sequer, e o modo de falha é
# economia que não acontece — ninguém abre chamado por isso.
# Quem usa UMA tabela não passa nada (o comportamento antigo); quem faz JOIN passa o alias.
def _filtro_conta(params: list, casa: str | None, parceiro: str | None,
                  tabela: str = "") -> str:
    pfx = f"{tabela}." if tabela else ""
    sql = ""
    if casa:
        params.append(casa)
        sql += f" AND {pfx}casa = ${len(params)}"
    if parceiro:
        params.append(parceiro)
        sql += f" AND {pfx}parceiro = ${len(params)}"
    return sql


async def get_codigos_existentes(codigos: list[str], dono: str, casa: str | None = None,
                                 parceiro: str | None = None) -> set[str]:
    """Retorna subset de codigos que já existem no banco (deste dono / desta conta)."""
    if not codigos:
        return set()
    params = [codigos, dono]
    sql = ("SELECT codigo_bilhete FROM bilhetes "
           "WHERE codigo_bilhete = ANY($1::text[]) AND dono = $2")
    sql += _filtro_conta(params, casa, parceiro)
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(sql, *params)
    return {row["codigo_bilhete"] for row in rows}


# ── Reliquidação: a CASA muda o resultado de aposta já liquidada (s448) ──────────────────
# O pré-dedup existe para não pagar leitura do que já está resolvido, e por isso o bilhete
# liquidado NUNCA mais chegava ao banco. Quando a casa reliquida (1win 381894004 da Ellen
# [Eu], Feca, 11/11/2026: paga como ganha a 2,84 com a perna do Kristiansund anulada e
# refeita como PERDIDA dois dias depois), o Sharpen ficava com o resultado velho para
# sempre, sem erro, e só a Caixa denunciava (113,60 USDT acima da casa).
# A prova é de graça: o bloco da extensão traz o veredito (`Status: … → X`). Bloco que
# CONTRADIZ o resultado gravado deixa de ser "já resolvido" e segue para a leitura. Só a
# CLASSE conta (ganhou, perdeu, devolveu), como no `virada.contradiz`: o texto escreve `W`
# também para meia vitória, e quem decide a meia é a leitura, não o rótulo.
# **Correção humana manda** (`correcoes.origem` NULL no campo `resultado`): a aposta que
# alguém corrigiu à mão continua pulada, mesmo com a casa dizendo outra coisa.
CLASSE_RESULTADO = {"W": "+", "HW": "+", "L": "-", "HL": "-", "V": "0"}
_VEREDITO_BLOCO = re.compile(r"Status:[^\n]*→\s*(HW|HL|W|L|V)\b")


def vereditos_do_texto(blocos: dict[str, str] | None) -> dict[str, str]:
    """{código: veredito} dos blocos que trazem `Status: … → X`. Bloco sem veredito (aberta,
    "a conferir", casa que não o escreve) fica de fora: sem prova, nada se reabre."""
    out = {}
    for cod, bloco in (blocos or {}).items():
        m = _VEREDITO_BLOCO.search(bloco or "")
        if cod and m:
            out[cod] = m.group(1)
    return out


def reliquidou(gravado: str | None, veredito: str | None) -> bool:
    """O veredito novo é de OUTRA classe que o resultado gravado. Qualquer lado
    desconhecido (vazio, rótulo fora do código) não prova nada."""
    a = CLASSE_RESULTADO.get((gravado or "").strip().upper())
    b = CLASSE_RESULTADO.get((veredito or "").strip().upper())
    return bool(a and b and a != b)


async def get_codigos_resolvidos(codigos: list[str], dono: str, casa: str | None = None,
                                 parceiro: str | None = None,
                                 vereditos: dict[str, str] | None = None) -> set[str]:
    """Retorna subset de codigos já salvos E liquidados (extraction_state = 'resolvida').

    Usado no pré-dedup de texto: pula bilhetes que já estão no banco como resolvidos, mas
    NÃO pula os salvos como 'aberta' — assim uma aposta que estava em aberto (vinda de
    print) e agora aparece liquidada no texto ainda é processada para atualizar o resultado.

    Com `casa`/`parceiro`, "já tenho esse bilhete" passa a significar "já tenho NESTA
    conta" — ver a nota de escopo acima.

    `vereditos` ({código: W/L/V/HW/HL} do texto, `vereditos_do_texto`): o código cujo
    veredito CONTRADIZ o resultado gravado sai do conjunto, para a casa que reliquidou
    chegar ao banco (s448, nota acima). Linha com correção humana de `resultado` não sai.
    """
    if not codigos:
        return set()
    params = [codigos, dono]
    sql = ("""SELECT b.codigo_bilhete, b.resultado,
                     EXISTS (SELECT 1 FROM correcoes c
                              WHERE c.bilhete_id = b.id AND c.dono = b.dono AND c.campo = 'resultado'
                                AND c.origem IS NULL) AS humano
                FROM bilhetes b
               WHERE b.codigo_bilhete = ANY($1::text[])
                 AND b.extraction_state = 'resolvida'
                 AND b.dono = $2""")
    # s460: a liquidada gravada com REVISAR volta à leitura, para a exceção do UPSERT ter o
    # que aplicar (`sql_a_revisar`). Sem isto ela era pulada aqui e o marcador ficava.
    sql += " AND NOT " + sql_a_revisar("b.descricao", "b.esporte", "b.aposta")
    sql += _filtro_conta(params, casa, parceiro, "b")
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(sql, *params)
    resolvidos = {row["codigo_bilhete"] for row in rows}
    vereditos = vereditos or {}
    reabrir = {r["codigo_bilhete"] for r in rows
               if not r["humano"]
               and reliquidou(r["resultado"], vereditos.get(r["codigo_bilhete"]))}
    if reabrir:
        logger.info("reliquidação: %d bilhete(s) que a casa mudou depois de liquidar voltam "
                    "à leitura · %s/%s %s", len(reabrir), dono, casa, sorted(reabrir)[:10])
    return resolvidos - reabrir


async def codigos_em_outra_conta(codigos: list[str], dono: str, casa: str,
                                 parceiro: str) -> dict[str, int]:
    """Quantos destes códigos já estão gravados em OUTRA conta do mesmo dono e casa.

    Devolve `{parceiro: n}`. É o insumo da trava de captura na conta errada
    (`main._conta_errada`): código de bilhete é único na casa, então um lote cujos
    códigos já moram noutra conta foi capturado com a casa logada nela.

    Código que TAMBÉM está nesta conta não conta. Há bases com o mesmo código nas
    duas contas, herança de captura errada nunca limpa (medido em 28/09: Tonelada,
    Diogo, germano); contá-lo faria a recaptura LEGÍTIMA de qualquer das duas ser
    recusada, e a trava viraria a perda.
    """
    if not codigos or not casa or not parceiro:
        return {}
    sql = """SELECT o.parceiro, COUNT(DISTINCT o.codigo_bilhete) AS n
               FROM bilhetes o
              WHERE o.codigo_bilhete = ANY($1::text[])
                AND o.dono = $2 AND o.casa = $3 AND o.parceiro <> $4
                AND NOT EXISTS (SELECT 1 FROM bilhetes p
                                 WHERE p.dono = $2 AND p.casa = $3 AND p.parceiro = $4
                                   AND p.codigo_bilhete = o.codigo_bilhete)
              GROUP BY o.parceiro"""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(sql, list(codigos), dono, casa, parceiro)
    return {row["parceiro"]: int(row["n"]) for row in rows}


# ── Log de uso de tokens (observabilidade de custo) ───────────────────────────
# Preço USD por MTok (input, output, cache write, cache read). Fonte: tabela de
# preços da API Anthropic. Ao mudar o preço, atualize aqui — o custo já gravado
# permanece congelado (foi calculado no ato da extração).
#
# `cache_write` é o preço do TTL de **1 hora** (2× a base), não o de 5 min (1,25×).
# Desde a s295 todo `cache_control` do projeto nasce com `ttl: "1h"` — ver
# `prompts._CACHE_TTL`, que é o único lugar onde o TTL é declarado. **As duas constantes
# andam juntas:** trocar o TTL sem trocar o preço faz este log mentir para baixo, e é
# justamente ele que decide quais casas entram na fila do tradutor determinístico.
#
# O `usage` da API devolve a quebra (`cache_creation.ephemeral_1h_input_tokens` /
# `ephemeral_5m_input_tokens`), mas o projeto usa um TTL só: um preço basta. Se algum dia
# convivermos com os dois, a quebra é o caminho — não uma média.
# ⚠️ **Trocar o modelo sem acrescentar a linha aqui faz este log MENTIR, e mentir para
# o lado que esconde a economia.** O `_PRECO_PADRAO` é silencioso: um modelo fora da
# tabela é cobrado ao preço do Sonnet 4.6, então uma troca para um modelo 33% mais
# barato apareceria como custo idêntico e a conclusão seria "a troca não adiantou".
# As duas constantes andam juntas com o `config.ALLOWED_MODELS`, e o gate que amarra
# as duas é `tests/test_modelo_e_preco.py`.
_PRECOS = {
    "claude-sonnet-5":   {"input": 2.0, "output": 10.0, "cache_read": 0.20, "cache_write": 4.00},
    "claude-opus-5":     {"input": 5.0, "output": 25.0, "cache_read": 0.50, "cache_write": 10.00},
    # Candidato da sombra de modelo (s383). Não está em `ALLOWED_MODELS` e NÃO atende
    # usuário: entra aqui porque a `sombra_modelo` precisa precificar o que ele gastou,
    # e sem a linha o custo dela sairia ao preço do Sonnet 4.6 — o experimento inteiro
    # mentiria para o lado que favorece o candidato.
    "claude-haiku-4-5":  {"input": 1.0, "output": 5.0, "cache_read": 0.10, "cache_write": 2.00},
    # Candidato da sombra desde a s407. Tabela de prompt ATÉ 100K tokens; acima disso o
    # preço é 5x e mora em `_PRECOS_PROMPT_LONGO`, que só o `custo_usd_chamada` lê.
    "claude-haiku-5-5":  {"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write": 0.20},
    # Geração anterior: fora do ALLOWED_MODELS desde a s377, mas a linha FICA. O
    # `custo_usd` é chamado com o modelo que a linha registrou, e há 60 dias de
    # `uso_tokens` em Sonnet 4.6 que qualquer remedição histórica vai reprecificar.
    "claude-sonnet-4-6": {"input": 3.0, "output": 15.0, "cache_read": 0.30, "cache_write": 6.00},
    "claude-opus-4-8":   {"input": 5.0, "output": 25.0, "cache_read": 0.50, "cache_write": 10.00},
}
_PRECO_PADRAO = _PRECOS["claude-sonnet-4-6"]


def custo_usd(modelo: str, tk: dict) -> float:
    """Custo em USD de um lote de tokens para um modelo (preço por MTok / 1e6)."""
    p = _PRECOS.get(modelo)
    if p is None:
        # Nunca levanta: `registrar_uso` engole exceção, e aí o gasto sumiria do log
        # inteiro em vez de sair aproximado. Mas grita, porque a partir daqui todo
        # número de custo deste modelo está errado.
        logger.warning("custo_usd: modelo %r fora de _PRECOS — cobrando ao preço do "
                       "%s. O uso_tokens vai MENTIR até alguém acrescentar a linha.",
                       modelo, "claude-sonnet-4-6")
        p = _PRECO_PADRAO
    return (
        tk.get("input", 0) * p["input"]
        + tk.get("output", 0) * p["output"]
        + tk.get("cache_read", 0) * p["cache_read"]
        + tk.get("cache_write", 0) * p["cache_write"]
    ) / 1_000_000


# Modelos com DUAS tabelas de preço, escolhidas pelo tamanho do prompt de cada chamada
# (entrada + cache lido + cache escrito). O `custo_usd` recebe tokens SOMADOS de várias
# chamadas e não tem como saber qual passou do limiar; por isso a régua por chamada é
# outra função, e só a sombra a usa (o titular não tem modelo de duas tabelas).
_LIMIAR_PROMPT_LONGO = 100_000
_PRECOS_PROMPT_LONGO = {
    "claude-haiku-5-5":  {"input": 0.50, "output": 2.50, "cache_read": 0.05, "cache_write": 1.00},
}


def custo_usd_chamada(modelo: str, tk: dict) -> float:
    """Custo de UMA chamada, com a tabela de prompt longo quando ela se aplica."""
    longo = _PRECOS_PROMPT_LONGO.get(modelo)
    prompt = tk.get("input", 0) + tk.get("cache_read", 0) + tk.get("cache_write", 0)
    if longo is None or prompt <= _LIMIAR_PROMPT_LONGO:
        return custo_usd(modelo, tk)
    return (
        tk.get("input", 0) * longo["input"]
        + tk.get("output", 0) * longo["output"]
        + tk.get("cache_read", 0) * longo["cache_read"]
        + tk.get("cache_write", 0) * longo["cache_write"]
    ) / 1_000_000


async def registrar_uso(dono: str, casa: str, modelo: str, chunks: int,
                        n_itens: int, tokens: dict, caminho: str | None = None) -> None:
    """Grava uma linha de uso por extração. Fire-and-forget: nunca derruba o
    stream (erros são só logados).

    `caminho` só vem do contrato de texto (s386, `contrato_texto.py`): `None` grava
    exatamente o INSERT de sempre, e a coluna fica NULL."""
    try:
        custo = custo_usd(modelo, tokens)
        pool = await get_pool()
        async with pool.acquire() as conn:
            args = (dono, casa, modelo, int(chunks or 1), int(n_itens or 0),
                    int(tokens.get("input", 0)), int(tokens.get("output", 0)),
                    int(tokens.get("cache_read", 0)), int(tokens.get("cache_write", 0)), custo)
            if caminho is None:
                await conn.execute(
                    """INSERT INTO uso_tokens
                         (dono, casa, modelo, chunks, n_itens, input, output, cache_read, cache_write, custo_usd)
                       VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)""", *args)
            else:
                await conn.execute(
                    """INSERT INTO uso_tokens
                         (dono, casa, modelo, chunks, n_itens, input, output, cache_read, cache_write,
                          custo_usd, caminho)
                       VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)""", *args, caminho)
    except Exception:
        logger.warning("registrar_uso falhou (uso não gravado)", exc_info=True)


# ── Fase 0 do tradutor: MODO SOMBRA ───────────────────────────────────────────
# Guarda o par (bloco bruto do robô) → (o que a IA decidiu), pareado pelo CÓDIGO
# do bilhete. Ver o comentário da tabela `sombra_rotulos` em database.py para o
# porquê de gravar o bloco inteiro em vez do rótulo já isolado.
#
# O QUE ESTA FUNÇÃO NÃO COBRE, e é de propósito:
#   • bilhete SEM código não entra. O pareamento bruto×decisão é por código, e sem
#     ele não há como saber qual linha do TSV corresponde a qual bloco. Print e
#     casa sem marcador ficam de fora — que é justo, porque print também fica de
#     fora do tradutor (não há payload para traduzir).
#   • código que a IA devolveu mas não existe no texto não entra (e vice-versa):
#     só o que casa dos dois lados vira linha.
_SOMBRA_DIAS = 120          # janela de retenção; purga preguiçosa, sem cron
_SOMBRA_BRUTO_MAX = 4000    # teto por bloco: corta bilhete-monstro, não a coluna


def blocos_por_codigo(texto: str | None, teto: int | None = None) -> dict[str, str]:
    """`{código do bilhete: bloco cru}`. Função PURA.

    Parte o texto pelo **mesmo marcador** que o chunker usa para fatiar e que a
    conferência de cobertura usa para cobrar. Reusar a fronteira é o que mantém as
    leituras do texto de acordo entre si — três parsers do mesmo texto com fronteiras
    diferentes é como se perde bilhete sem erro nenhum.

    `teto` corta cada bloco: a sombra corta em `_SOMBRA_BRUTO_MAX` para não guardar
    bilhete-monstro. **A barreira de recaptura NÃO corta**, e isso é load-bearing: um
    byte diferente depois do teto é uma mudança que ela precisa enxergar, e cortar a
    entrada do hash faria dois blocos diferentes virarem o mesmo hash.
    """
    if not texto:
        return {}
    # split com 1 grupo de captura → [antes, cod1, bloco1, cod2, bloco2, …]
    partes = _ID_MARCADOR_RE.split(texto)
    blocos: dict[str, str] = {}
    for i in range(1, len(partes) - 1, 2):
        codigo = (partes[i] or "").strip()
        if codigo and codigo not in blocos:      # 1ª ocorrência manda
            bruto = partes[i + 1] or ""
            blocos[codigo] = bruto[:teto] if teto else bruto
    return blocos


def hash_bloco(bruto: str | None) -> str:
    """sha1 hex do bloco. É a chave da barreira de recaptura.

    **`strip()` antes de hashear, e isso é load-bearing.** O mesmo bilhete passa por
    DOIS recortes diferentes no caminho: `blocos_por_codigo` (que corta pelo marcador e
    devolve o que vem DEPOIS dele) e `_split_superbet_bilhetes` (que corta por outra
    fronteira e devolve o bloco COM o marcador), e o texto ainda é re-emendado com
    `"\\n\\n".join(...)` no pré-dedup. Só o miolo é estável entre as três formas; a borda
    não é. Sem o `strip()` o hash gravado nunca bateria com o hash conferido, e a
    barreira **não pularia nada, em silêncio** — o modo de falha caro seria "não
    economizou e ninguém notou".

    Espaço na borda não carrega dado, então normalizá-lo não esconde mudança nenhuma.

    `errors="replace"` porque a barreira nunca pode levantar: bloco com byte estranho
    tem de gerar UM hash estável, não uma exceção no caminho da extração."""
    return hashlib.sha1((bruto or "").strip().encode("utf-8", "replace")).hexdigest()


async def blocos_conhecidos(dono: str, casa: str, codigos, parceiro: str | None = None,
                            gravados: bool = False,
                            exigir_linha: bool = True) -> dict[str, str]:
    """`{código: hash}` do que a barreira pode pular. Falha devolve `{}` — sem memória
    ela não pula nada, que é o lado seguro.

    ⚠️ **O `JOIN` com `bilhetes` é a costura 3 do plano, não zelo.** `/extrair` e
    `/salvar` são endpoints SEPARADOS: a extração devolve o TSV e o front chama o
    `/salvar` depois. O hash é gravado no fim da extração, então ele pode existir para
    um bilhete que **nunca chegou ao banco** (aba fechada, erro de rede, linha recusada
    por `validar_linhas`). Sem o JOIN, esse bilhete ficaria invisível para sempre.

    ⚠️ **`gravados=True`: existir no banco não basta, a LEITURA tem de ter chegado lá**
    (s424). O JOIN só prova que há uma linha, e a aposta ABERTA tem linha desde a 1ª
    captura. Quando ela liquida, o bloco muda, a IA lê o novo e o hash novo é gravado; se
    o `/salvar` dessa leitura não acontece, a captura seguinte achava o bloco "conhecido"
    e pulava, e a aposta ficava aberta PARA SEMPRE, sem erro (MyStake 308613169, ganha
    R$ 912,38 na casa, aberta no Sharpen, 20/10/2026). Com `gravados`, o hash só vale
    quando o bilhete foi gravado DEPOIS dele (`b.atualizado_em >= v.atualizado_em`): todo
    UPSERT do `/salvar` carimba `atualizado_em = NOW()`. É o que a barreira usa para
    PULAR. A comparação solta (sem o carimbo) fica para quem só pergunta "o texto mudou?"
    (o `iguais` da Ficha), onde quem escreve é a própria Ficha, antes do hash.
    Não cobre: edição à mão (ou tipster sugerido) na linha aberta DEPOIS de uma leitura
    não salva também carimba o bilhete e libera o salto.

    De quebra o JOIN cobre bilhete apagado pelo usuário, conta movida de casa e base
    restaurada de backup: em todos, a barreira volta a processar sozinha.

    O escopo de conta segue o mesmo de `get_codigos_resolvidos` — "já tenho este
    bilhete" significa "já tenho NESTA conta".

    ⚠️ **`exigir_linha=False` é só para quem pergunta "o texto mudou?", nunca para PULAR**
    (s447). É o `iguais` da Ficha: texto igual ao da última leitura quer dizer que o cru
    guardado ainda descreve a aposta, e isso não depende de a linha existir. Com o JOIN, a
    aposta que o usuário APAGOU e recapturou caía como "texto mudou"; o cru, igual, não é
    reenviado pela extensão (`cruEnviado`), e a aposta aberta ficava segurada como
    "captura incompleta" sem saída nenhuma (Cloudbet do Feca, 11/11/2026: 32 apagadas,
    recapturadas, 0 gravadas). Sem a linha não há conta para filtrar: o escopo é dono e
    casa, como a chave do `bloco_visto`, e o código é único na casa.
    """
    codigos = [c for c in (codigos or []) if c]
    if not codigos:
        return {}
    if not exigir_linha:
        assert not gravados, "gravados exige a linha no banco"
        try:
            params = [codigos, dono]
            sql = """SELECT codigo, bloco_hash FROM bloco_visto
                      WHERE codigo = ANY($1::text[]) AND dono = $2"""
            if casa:
                params.append(casa)
                sql += f" AND casa = ${len(params)}"
            pool = await get_pool()
            async with pool.acquire() as conn:
                linhas = await conn.fetch(sql, *params)
            return {r["codigo"]: r["bloco_hash"] for r in linhas}
        except Exception:
            logger.warning("barreira: leitura de bloco_visto falhou (segue sem pular nada)",
                           exc_info=True)
            return {}
    try:
        params = [codigos, dono]
        sql = """SELECT b.codigo_bilhete AS codigo, v.bloco_hash
                   FROM bilhetes b
                   JOIN bloco_visto v
                     ON v.dono = b.dono AND v.casa = b.casa AND v.codigo = b.codigo_bilhete
                  WHERE b.codigo_bilhete = ANY($1::text[])
                    AND b.dono = $2"""
        if gravados:
            # s459 (auditoria SERVIDOR P10): a prova é o `lido_em`, que só a gravação de uma
            # leitura move. O `atualizado_em` qualquer escrita renova (tipster em lote, semente
            # diária…), e aí a aposta liquidada na casa era pulada com a linha aberta. Linha
            # anterior à coluna (NULL) cai no critério antigo até a próxima leitura.
            sql += " AND COALESCE(b.lido_em, b.atualizado_em) >= v.atualizado_em"
            # s460: a linha com REVISAR nunca é "lida": o bloco igual vai de novo à leitura.
            sql += " AND NOT " + sql_a_revisar("b.descricao", "b.esporte", "b.aposta")
        # `tabela="b"` é obrigatório aqui: as DUAS tabelas do JOIN têm `casa`. Ver o
        # aviso no `_filtro_conta` e `test_blocos_conhecidos_filtra_por_conta_no_banco`.
        sql += _filtro_conta(params, casa, parceiro, tabela="b")
        pool = await get_pool()
        async with pool.acquire() as conn:
            linhas = await conn.fetch(sql, *params)
        return {r["codigo"]: r["bloco_hash"] for r in linhas}
    except Exception:
        logger.warning("barreira: leitura de bloco_visto falhou (segue sem pular nada)",
                       exc_info=True)
        return {}


async def registrar_blocos_vistos(dono: str, casa: str, texto: str | None) -> int:
    """Grava o hash de cada bloco do texto. Fire-and-forget: NUNCA derruba o stream.

    Roda no `done` da extração, ao lado da sombra. Grava **depois** de a IA responder,
    não antes: bloco que entrou mas cuja extração falhou não pode ficar marcado como
    lido — senão a barreira o pularia na próxima e o bilhete nunca entraria.
    """
    try:
        blocos = blocos_por_codigo(texto)
        if not blocos:
            return 0
        linhas = [(dono, casa, cod, hash_bloco(b)) for cod, b in blocos.items()]
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.executemany(
                """INSERT INTO bloco_visto (dono, casa, codigo, bloco_hash)
                   VALUES ($1,$2,$3,$4)
                   ON CONFLICT (dono, casa, codigo) DO UPDATE
                     SET bloco_hash = EXCLUDED.bloco_hash, atualizado_em = NOW()""",
                linhas)
        return len(linhas)
    except Exception:
        logger.warning("barreira: registro de bloco_visto falhou", exc_info=True)
        return 0


def parear_sombra(dono: str, casa: str, texto: str | None, tsv: str) -> list[tuple]:
    """Pareia bloco bruto × decisão da IA pelo CÓDIGO do bilhete. Função PURA.

    Devolve a lista de tuplas prontas para o INSERT, na ordem do TSV. Vazia quando
    não há nada que case dos dois lados — que é o caso normal de print e de casa
    sem marcador de código.
    """
    if not texto or not tsv:
        return []
    blocos = blocos_por_codigo(texto, teto=_SOMBRA_BRUTO_MAX)
    if not blocos:
        return []

    linhas = []
    for row in parse_tsv(tsv):
        codigo = (row.get("codigo_bilhete") or "").strip()
        bruto = blocos.get(codigo)
        if not codigo or bruto is None:
            continue
        linhas.append((dono, casa, codigo, bruto,
                       row.get("esporte") or "", row.get("aposta") or "",
                       row.get("descricao") or ""))
    return linhas


def pontuar_saida(tsv: str, texto: str | None) -> dict:
    """Placar DETERMINÍSTICO de um TSV contra o texto-fonte. Função PURA.

    É o juiz da sombra de modelo, e não usa IA em lugar nenhum — a s336 mediu que a IA
    discorda dela mesma em 76,7% das releituras, então "concorda com o titular" não é
    medida de qualidade. Aqui só entram conferências que o repo já usa em produção.

    O que cada número quer dizer, do mais grave para o menos:

      `sem_codigo`    bloco entrou e não voltou com código. É o pior: ou o bilhete sumiu,
                      ou a linha nasce órfã (e órfã vira fantasma).
      `cod_inventado` código que NÃO existe no texto-fonte. Identidade falsa = linha
                      duplicada no banco.
      `coluna_comida` linha com menos de 11 campos: o modelo omitiu o TAB do campo vazio
                      (o `resultado` da aposta ABERTA) e o código escorregou de coluna.
      `fora_master`   a descrição viola o MASTER (`checar_descricao`).
      `infiel`        nome próprio ou decimal que não existe no bloco daquele código.
    """
    out = {"blocos": 0, "linhas": 0, "sem_codigo": 0, "cod_inventado": 0,
           "coluna_comida": 0, "fora_master": 0, "infiel": 0, "descricoes": 0}
    blocos = blocos_por_codigo(texto)
    out["blocos"] = len(blocos)
    linhas = [l for l in (tsv or "").splitlines() if l.strip()]
    out["linhas"] = len(linhas)
    for l in linhas:
        if len(l.split("\t")) < 11:
            out["coluna_comida"] += 1
    validos = set(blocos)
    devolvidos = set()
    for row in parse_tsv(tsv or ""):
        cod = (row.get("codigo_bilhete") or "").strip()
        inventado = bool(cod) and cod not in validos
        if inventado:
            out["cod_inventado"] += 1
        elif cod:
            devolvidos.add(cod)
        # A descrição é pontuada MESMO na linha de código inventado: senão um modelo que
        # erra as duas coisas esconde a segunda atrás da primeira, e o placar o premia.
        desc = (row.get("descricao") or "").strip()
        if not desc:
            continue
        out["descricoes"] += 1
        if [p for p in checar_descricao(row.get("aposta") or "", desc) if p[0] == "erro"]:
            out["fora_master"] += 1
        bruto = blocos.get(cod)
        if bruto and [p for p in checar_fidelidade(desc, bruto) if p[0] == "erro"]:
            out["infiel"] += 1
    out["sem_codigo"] = len(validos - devolvidos)
    return out


async def registrar_sombra_modelo(dono: str, casa: str, modelo: str, titular: str,
                                  lotes: int, tem_imagem: bool, tokens: dict,
                                  placar: dict, erro: str | None = None,
                                  contrato: str | None = None,
                                  custo: float | None = None,
                                  extracao_id=None) -> None:
    """Grava uma linha da sombra de modelo. Fire-and-forget: NUNCA derruba o stream.

    O custo vai calculado pelo `custo_usd` (mesma tabela de preços do titular), e
    **separado do `uso_tokens` de propósito**: aquela tabela é a conta da operação e é
    lida por toda medição de preço. Experimento não pode entrar nela.

    `contrato` (s386) marca a sombra que julgou a resposta de 4 campos; `None` grava o
    INSERT de sempre. Os dois placares têm sentidos diferentes e não se somam.

    `custo` (s407): quando vem, já foi somado chamada a chamada (`custo_usd_chamada`),
    que é o único jeito de cobrar a tabela de prompt longo. `extracao_id` amarra esta
    linha às da `sombra_numeros` e da `sombra_tsv`.
    """
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            args = (dono, casa, modelo, titular, int(lotes), bool(tem_imagem),
                    int(tokens.get("input", 0)), int(tokens.get("output", 0)),
                    int(tokens.get("cache_read", 0)), int(tokens.get("cache_write", 0)),
                    float(custo if custo is not None else custo_usd(modelo, tokens)),
                    int(placar.get("blocos", 0)), int(placar.get("linhas", 0)),
                    int(placar.get("sem_codigo", 0)), int(placar.get("cod_inventado", 0)),
                    int(placar.get("coluna_comida", 0)), int(placar.get("fora_master", 0)),
                    int(placar.get("infiel", 0)), int(placar.get("descricoes", 0)),
                    erro, contrato, extracao_id)
            # `contrato` e `extracao_id` são anuláveis e sem default: mandar NULL é o
            # mesmo que não mandar, então um INSERT só serve aos três casos.
            await conn.execute(
                """INSERT INTO sombra_modelo
                     (dono, casa, modelo, modelo_titular, lotes, tem_imagem,
                      input, output, cache_read, cache_write, custo_usd,
                      blocos, linhas, sem_codigo, cod_inventado, coluna_comida,
                      fora_master, infiel, descricoes, erro, contrato, extracao_id)
                   VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21,$22)""",
                *args)
    except Exception:
        logger.warning("sombra_modelo: nao gravada", exc_info=True)


async def registrar_sombra_numeros(extracao_id, dono: str, casa: str, modelo: str,
                                   titular: str, tsvs: dict, linhas: list[dict],
                                   titular_tk: dict, titular_tk_total: dict,
                                   candidato_custo: float, candidato_stop: str,
                                   repescaria: int, continuou: bool) -> None:
    """Grava a sombra de NÚMEROS (s407). Fire-and-forget: NUNCA derruba o stream.

    `tsvs` = {titular_bruto, titular_final, candidato_bruto, candidato_final}.
    `linhas` = `sombra_numeros.comparar(...)["linhas"]`. Uma transação só: a extração
    entra inteira ou não entra, para o relatório nunca ler meia comparação.
    """
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    """INSERT INTO sombra_tsv
                         (extracao_id, dono, casa, modelo, modelo_titular,
                          titular_bruto, titular_final, candidato_bruto, candidato_final,
                          titular_input, titular_output, titular_cache_read,
                          titular_cache_write, titular_custo_base, titular_custo_total,
                          candidato_custo, candidato_stop, candidato_repescaria,
                          titular_continuou)
                       VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19)""",
                    extracao_id, dono, casa, modelo, titular,
                    tsvs.get("titular_bruto"), tsvs.get("titular_final"),
                    tsvs.get("candidato_bruto"), tsvs.get("candidato_final"),
                    int(titular_tk.get("input", 0)), int(titular_tk.get("output", 0)),
                    int(titular_tk.get("cache_read", 0)), int(titular_tk.get("cache_write", 0)),
                    float(custo_usd(titular, titular_tk)),
                    float(custo_usd(titular, titular_tk_total)),
                    float(candidato_custo), candidato_stop, int(repescaria), bool(continuou))
                if linhas:
                    await conn.executemany(
                        """INSERT INTO sombra_numeros
                             (extracao_id, dono, casa, codigo, ocorrencia,
                              stake_tb, stake_tf, stake_cb, stake_cf,
                              odd_tb, odd_tf, odd_cb, odd_cf,
                              res_tb, res_tf, res_cb, res_cf,
                              faltou, sobrou, inventado, igual_stake, igual_odd, igual_res)
                           VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,
                                   $16,$17,$18,$19,$20,$21,$22,$23)""",
                        [(extracao_id, dono, casa, l["codigo"], int(l["ocorrencia"]),
                          l["stake_tb"], l["stake_tf"], l["stake_cb"], l["stake_cf"],
                          l["odd_tb"], l["odd_tf"], l["odd_cb"], l["odd_cf"],
                          l["res_tb"], l["res_tf"], l["res_cb"], l["res_cf"],
                          bool(l["faltou"]), bool(l["sobrou"]), bool(l["inventado"]),
                          l["igual_stake"], l["igual_odd"], l["igual_res"])
                         for l in linhas])
            # Purga preguiçosa, FORA da transação e com `try` próprio: a escrita acima
            # já commitou, e faxina nunca pode desmentir a escrita (ver `registrar_sombra`).
            try:
                for tabela in ("sombra_tsv", "sombra_numeros"):
                    await conn.execute(
                        f"DELETE FROM {tabela} WHERE criado_em < NOW() - ($1 || ' days')::interval",
                        str(_SOMBRA_DIAS))
            except Exception:
                logger.warning("sombra_numeros: purga falhou", exc_info=True)
    except Exception:
        logger.warning("sombra_numeros: nao gravada", exc_info=True)


async def registrar_sombra(dono: str, casa: str, texto: str | None, tsv: str) -> int:
    """Grava o corpo de treino do tradutor. Fire-and-forget: NUNCA derruba o stream.

    Devolve quantas linhas gravou (0 quando não há o que parear) — o retorno existe
    para o chamador poder logar sem ir ao banco.
    """
    try:
        linhas = parear_sombra(dono, casa, texto, tsv)
        if not linhas:
            return 0

        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.executemany(
                """INSERT INTO sombra_rotulos
                     (dono, casa, codigo, bruto, ia_esporte, ia_aposta, ia_descricao)
                   VALUES ($1,$2,$3,$4,$5,$6,$7)""",
                linhas,
            )
            # Purga preguiçosa (mesmo idioma da lixeira de contas): sem cron, sem
            # serviço novo. Roda barato porque o índice é (casa, criado_em).
            #
            # ⚠️ `try` PRÓPRIO, e não é zelo: o INSERT acima já COMMITOU quando esta
            # linha roda. Um erro aqui dentro do mesmo `except` faria a função
            # devolver 0 **com as linhas gravadas** — a linha meio-atualizada que o
            # CLAUDE.md descreve, agora no registro de quanto se observou. Foi
            # exatamente o que aconteceu na s297: o intervalo ia como `$1::interval`
            # (asyncpg recusa string crua aí), as 4 linhas entraram e a função
            # relatou 0. Faxina nunca pode desmentir a escrita.
            try:
                await conn.execute(
                    "DELETE FROM sombra_rotulos WHERE criado_em < NOW() - ($1 || ' days')::interval",
                    str(_SOMBRA_DIAS),
                )
            except Exception:
                logger.warning("sombra: purga falhou (as linhas novas ESTÃO gravadas)",
                               exc_info=True)
        logger.info("sombra: %d linha(s) de %s", len(linhas), casa or "?")
        return len(linhas)
    except Exception:
        logger.warning("registrar_sombra falhou (sombra não gravada)", exc_info=True)
        return 0


async def uso_resumo(dono: str, dias: int = 30, todos: bool = False) -> dict:
    """Resumo de uso/custo dos últimos `dias`. Se `todos`, agrega TODOS os donos
    (visão da carteira inteira, p/ o dono do projeto) e inclui quebra por dono."""
    pool = await get_pool()
    janela = f"{int(dias)} days"
    async with pool.acquire() as conn:
        if todos:
            filtro, args = "criado_em >= NOW() - $1::interval", (janela,)
        else:
            filtro, args = "dono = $2 AND criado_em >= NOW() - $1::interval", (janela, dono)

        total = await conn.fetchrow(
            f"""SELECT COUNT(*) extracoes, COALESCE(SUM(n_itens),0) itens,
                       COALESCE(SUM(input),0) input, COALESCE(SUM(output),0) output,
                       COALESCE(SUM(cache_read),0) cache_read, COALESCE(SUM(cache_write),0) cache_write,
                       COALESCE(SUM(custo_usd),0) custo_usd
                FROM uso_tokens WHERE {filtro}""", *args)
        por_casa = await conn.fetch(
            f"""SELECT casa, COUNT(*) extracoes, COALESCE(SUM(n_itens),0) itens,
                       COALESCE(SUM(custo_usd),0) custo_usd
                FROM uso_tokens WHERE {filtro}
                GROUP BY casa ORDER BY custo_usd DESC""", *args)
        por_dia = await conn.fetch(
            f"""SELECT date_trunc('day', criado_em)::date dia, COUNT(*) extracoes,
                       COALESCE(SUM(n_itens),0) itens, COALESCE(SUM(custo_usd),0) custo_usd
                FROM uso_tokens WHERE {filtro}
                GROUP BY dia ORDER BY dia""", *args)
        por_dono = []
        if todos:
            por_dono = await conn.fetch(
                f"""SELECT dono, COUNT(*) extracoes, COALESCE(SUM(n_itens),0) itens,
                           COALESCE(SUM(custo_usd),0) custo_usd
                    FROM uso_tokens WHERE {filtro}
                    GROUP BY dono ORDER BY custo_usd DESC""", *args)

    d = dict(total)
    itens = d["itens"] or 0
    d["custo_por_item_usd"] = (d["custo_usd"] / itens) if itens else 0.0
    return {
        "dias": int(dias), "escopo": "todos" if todos else dono,
        "total": d,
        "por_casa": [dict(r) for r in por_casa],
        "por_dia": [dict(r) for r in por_dia],
        "por_dono": [dict(r) for r in por_dono],
    }


# ── Demonstração pública: dono efêmero por visitante (/realtrial) ────────────
async def criar_sessao_trial(prefixo: str, dias: int) -> dict:
    """Cria um dono EFÊMERO para um visitante da demonstração e o devolve.

    A conta nasce ATIVA e SEM SENHA. Sem senha não é descuido: `verificar_
    credenciais` é fail-closed (hash vazio nunca autentica), então a conta não
    é logável pela tela de login — só pelo cookie que esta rota entrega. E a
    `impressao_senha` de quem não tem hash é constante, então o cookie continua
    válido pelos gates de `ler_token`.

    Purga preguiçosa antes de criar, no mesmo padrão da lixeira de contas: sem
    cron, o custo fica no caminho de quem chega.
    """
    import secrets
    pool = await get_pool()
    async with pool.acquire() as conn:
        apagados = await _purgar_trials(conn, prefixo, dias)
        for _ in range(8):
            username = f"{prefixo}{secrets.token_hex(5)}"
            criado = await conn.fetchval(
                """INSERT INTO usuarios (username, status, role, nome)
                   VALUES ($1, 'ativo', 'user', 'Visitante da demonstração')
                   ON CONFLICT (username) DO NOTHING
                   RETURNING username""",
                username)
            if criado:
                return {"username": criado, "purgados": apagados}
    raise RuntimeError("não consegui gerar um id de trial livre")


async def _purgar_trials(conn, prefixo: str, dias: int) -> int:
    """Apaga donos efêmeros vencidos e TUDO que eles geraram.

    `starts_with` e não `LIKE '<prefixo>%'`: em LIKE o `_` do `trial_` é
    curinga de um caractere, e o padrão pegaria `trialX…` também. É a mesma
    família do prefixo que parecia livre e não estava (s316) — ali o regex
    ancorado no formato não enxergava código nativo de casa.

    Apaga o DADO antes do usuário: se a transação cair no meio, sobra usuário
    sem dado (inofensivo) em vez de dado órfão sem dono (invisível e eterno).
    """
    velhos = [r["username"] for r in await conn.fetch(
        """SELECT username FROM usuarios
           WHERE starts_with(username, $1)
             AND criado_em < NOW() - ($2 || ' days')::interval""",
        prefixo, str(int(dias)))]
    if not velhos:
        return 0
    async with conn.transaction():
        for tabela in ("bilhetes", "parceiros", "tipsters", "custo_store", "caixa_mov",
                       "extracao_log"):
            try:
                await conn.execute(
                    f"DELETE FROM {tabela} WHERE dono = ANY($1)", velhos)
            except asyncpg.UndefinedTableError:
                pass
        await conn.execute("DELETE FROM usuarios WHERE username = ANY($1)", velhos)
    logger.info("realtrial: purgados %d trial(s) vencido(s)", len(velhos))
    return len(velhos)


async def extracoes_do_trial(dono: str) -> int:
    """Quantas extrações este visitante já gastou.

    Conta `uso_tokens`, que tem uma linha por chamada a `/extrair` que consumiu
    modelo — então extração que falhou antes da IA não queima crédito, e o
    contador sobrevive a restart do serviço (o que um contador em memória não
    faria: bastaria esperar um deploy para zerar).
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "SELECT count(*) FROM uso_tokens WHERE dono = $1", dono) or 0


# ── Página de Logs (s433): uma linha por `/extrair` ───────────────────────────
# O `/extrair` grava ao fechar o fluxo (`registrar_extracao`) e devolve o id no `done`; o
# `/salvar` completa o que só ele sabe (`fechar_extracao`). As duas escritas nunca derrubam
# a extração: falhou, a aposta está salva e só o log fica sem a linha.
_LOG_SITUACOES = ("ok", "aviso", "erro")


async def registrar_extracao(dono: str, casa: str, parceiro: str, *, total=None, prontas=None,
                             para_ia=None, segundos: float = 0.0, situacao: str = "ok",
                             avisos=(), motivos=None, notas: str = "", modelo: str = "",
                             tokens: dict | None = None) -> int | None:
    try:
        custo = custo_usd(modelo, tokens) if (modelo and tokens) else 0.0
        pool = await get_pool()
        async with pool.acquire() as conn:
            return await conn.fetchval(
                """INSERT INTO extracao_log (dono, casa, parceiro, total, prontas, para_ia,
                                             segundos, situacao, avisos, motivos, notas,
                                             modelo, custo_usd)
                   VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9::jsonb,$10::jsonb,$11,$12,$13)
                   RETURNING id""",
                dono, casa or "", parceiro or "", total, prontas, para_ia, float(segundos),
                situacao if situacao in _LOG_SITUACOES else "ok",
                json.dumps(list(avisos), ensure_ascii=False),
                json.dumps(motivos or {}, ensure_ascii=False), notas or "", modelo or "",
                float(custo))
    except Exception:
        logger.warning("extracao_log: linha nao gravada", exc_info=True)
        return None


async def fechar_extracao(log_id: int, dono: str, novas: int, atualizadas: int,
                          alertas: list[str] | None = None) -> None:
    """Completa a linha com o que o `/salvar` gravou. Escopada por dono: um `log_id` de outra
    base não é tocado. Alerta do `/salvar` vira aviso e rebaixa `ok` para `aviso`."""
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """UPDATE extracao_log
                      SET novas = $3, atualizadas = $4,
                          avisos = avisos || $5::jsonb,
                          situacao = CASE WHEN jsonb_array_length($5::jsonb) > 0
                                           AND situacao = 'ok' THEN 'aviso' ELSE situacao END
                    WHERE id = $1 AND dono = $2""",
                int(log_id), dono, int(novas), int(atualizadas),
                json.dumps(list(alertas or []), ensure_ascii=False))
    except Exception:
        logger.warning("extracao_log: fechamento nao gravado (id %s)", log_id, exc_info=True)


async def listar_extracoes(dono: str, dias: int = 1, casa: str = "",
                           so_aviso: bool = False, admin: bool = False) -> list[dict]:
    """As extrações do dono no período, mais nova primeiro (teto de 500 linhas). Sem `admin`,
    os campos do motor (`para_ia`, `prontas`, `motivos`, `notas`, `modelo`, `custo_usd`) não
    saem do servidor: a tela do usuário não os recebe nem escondidos."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT * FROM extracao_log
                WHERE dono = $1 AND criado_em >= NOW() - make_interval(days => $2)
                  AND ($3 = '' OR casa = $3)
                  AND (NOT $4 OR situacao <> 'ok')
                ORDER BY criado_em DESC LIMIT 500""",
            dono, int(dias), casa or "", bool(so_aviso))
    publicos = ("id", "casa", "parceiro", "total", "novas", "atualizadas", "segundos",
                "situacao")
    out = []
    for r in rows:
        d = {k: r[k] for k in publicos}
        d["criado_em"] = r["criado_em"].isoformat()
        d["avisos"] = json.loads(r["avisos"]) if isinstance(r["avisos"], str) else r["avisos"]
        if admin:
            d["admin"] = {"prontas": r["prontas"], "para_ia": r["para_ia"],
                          "motivos": json.loads(r["motivos"]) if isinstance(r["motivos"], str)
                          else r["motivos"],
                          "notas": r["notas"], "modelo": r["modelo"],
                          "custo_usd": round(float(r["custo_usd"] or 0), 6)}
        out.append(d)
    return out
