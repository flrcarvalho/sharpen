import os

import asyncpg

_pool: asyncpg.Pool | None = None

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS bilhetes (
    id               SERIAL PRIMARY KEY,
    casa             TEXT NOT NULL,
    parceiro         TEXT NOT NULL,
    assinatura       TEXT NOT NULL,
    data             TEXT,
    esporte          TEXT,
    tipster          TEXT,
    aposta           TEXT,
    descricao        TEXT,
    stake            TEXT,
    odd              TEXT,
    resultado        TEXT,
    extraction_state TEXT NOT NULL DEFAULT 'aberta'
                         CHECK (extraction_state IN ('aberta', 'resolvida')),
    confianca        REAL,
    criado_em        TIMESTAMPTZ DEFAULT NOW(),
    atualizado_em    TIMESTAMPTZ DEFAULT NOW(),
    codigo_bilhete   TEXT,
    archived         BOOLEAN NOT NULL DEFAULT FALSE,
    UNIQUE (casa, parceiro, assinatura)
);

-- Migrações seguras: adicionam colunas se ainda não existirem
ALTER TABLE bilhetes ADD COLUMN IF NOT EXISTS codigo_bilhete TEXT;
ALTER TABLE bilhetes ADD COLUMN IF NOT EXISTS archived BOOLEAN NOT NULL DEFAULT FALSE;

-- Estrutura de SISTEMA (s265): `3 x Duplas`, `4 x Triplas`, Trixie… A odd de um sistema é
-- a MÉDIA das linhas, não o produto (MASTER_RESULTADO §7.3), mas nada no banco dizia que a
-- linha era sistema: `Aposta` é a categoria canônica (`Múltipla`) e a descrição de um
-- `3 x Duplas` é IDÊNTICA à da tripla das mesmas seleções. Sem estas colunas não dá para
-- varrer o histórico atrás de odd de sistema errada, nem medir o volume desse tipo de aposta
-- — e ele cresce. NULL = não é sistema (o caso normal). São dados de ESTRUTURA, imutáveis:
-- não entram na assinatura (`_SIG_COLS`) e o UPSERT só os preenche, nunca os apaga, então
-- re-capturar bilhete antigo faz backfill sem violar o congelamento financeiro.
ALTER TABLE bilhetes ADD COLUMN IF NOT EXISTS sistema TEXT;
ALTER TABLE bilhetes ADD COLUMN IF NOT EXISTS sistema_linhas INTEGER;

-- PROCEDÊNCIA DO CÓDIGO (s338). O `codigo_bilhete` entra na assinatura, então um dígito
-- trocado é um bilhete NOVO. Só que o código nem sempre foi LIDO da mesma fonte:
--   · captura (texto do robô) → vem do `[Código: …]`, exato da API/DOM. Confiável.
--   · print (imagem)          → a IA lê o número do card. Num id de 19 dígitos ela erra
--                               quase sempre, e cada leitura erra DIFERENTE.
-- Medido na Blaze (s338): 53 dos 55 códigos gravados por print têm comprimento errado
-- (17, 18, 20, 21 dígitos), um foi gravado como `270625314492244...` e dois com espaço no
-- meio. O mesmo bilhete do Jonathan estava 5 vezes na base, com 5 códigos diferentes.
-- Comparação: Betboom (77 de 77) e Jonbet (18 de 18), que só entram por captura, têm os
-- 19 dígitos exatos em 100% dos casos.
--
-- TRUE = o código desta linha foi lido de IMAGEM e não é de confiança. É o que autoriza a
-- Migração B' do UPSERT (`repository.upsert_bilhetes`) a ADOTAR a linha quando o mesmo
-- bilhete voltar pela captura com o código verdadeiro, em vez de inserir uma segunda.
-- Uma vez confirmado por fonte confiável, nunca volta a TRUE (ver o ON CONFLICT).
ALTER TABLE bilhetes ADD COLUMN IF NOT EXISTS codigo_ocr BOOLEAN NOT NULL DEFAULT FALSE;

-- Carimbo de COLOCAÇÃO da aposta, verbatim da casa, 14 dígitos (`20260722233620`).
-- Hoje só a bet365 preenche; coluna nula não quebra nada.
--
-- POR QUE ELA EXISTE: a bet365 não dá identidade estável. O `ID` do summary é da VISÃO
-- (últimas 24h vêm no namespace `D1`; 48h e Intervalo de Datas, no `D0`) e muda de novo
-- quando a aposta resolve, então uma aposta gravada como ABERTA não tem endereço para
-- ser reencontrada depois — sabe-se QUEM procurar (o código) e não ONDE ele está. O `TP`
-- é o mesmo nas duas visões (6 de 6 pares conferidos pelo código de comprovante) e é o
-- campo pelo qual a casa FILTRA o histórico. Com ele, o resultado de uma aposta aberta
-- sai da LISTA, sem abrir o detalhe de ninguém.
--
-- ⚠️ SEM CONVERSÃO DE FUSO, de propósito. O `_dataKickoffB3` converte UK→Brasília por um
-- fuso ASSUMIDO, não medido; uma chave convertida obrigaria os dois lados do casamento a
-- repetir a mesma suposição. Como chave, o fuso não importa: importa os dois lados lerem
-- a mesma string. Por isso é TEXT e não TIMESTAMPTZ — não é data, é identidade, e quem
-- tratá-la como data vai datar bilhete por aqui.
ALTER TABLE bilhetes ADD COLUMN IF NOT EXISTS aposta_em TEXT;
-- s459 (auditoria de 17/11, SERVIDOR P10): o instante em que uma LEITURA da aposta chegou ao
-- banco. Só o UPSERT da gravação (`/salvar`, Ficha, bot) o move. A barreira de recaptura usava
-- `atualizado_em` como prova de "leitura gravada", e qualquer outra escrita (tipster em lote,
-- tipster sugerido, edição, semente diária) renovava esse carimbo: a aposta liquidada na casa
-- passava a ser pulada com a linha aberta no banco. Sem backfill de propósito: linha antiga
-- fica NULL e a barreira cai no `atualizado_em`, como era, até a próxima leitura.
ALTER TABLE bilhetes ADD COLUMN IF NOT EXISTS lido_em TIMESTAMPTZ;
ALTER TABLE bilhetes ALTER COLUMN lido_em SET DEFAULT NOW();

-- Backfill da Blaze — determinístico, não heurístico: a Blaze só entrou na captura em
-- 09/09/2026 19:24 BRT (commit d3f2233). Toda linha de Blaze criada ANTES desse instante
-- veio de print, porque não existia outro caminho. Não vale para Jonbet/Betboom, cuja
-- captura é anterior às linhas delas, nem para casa nenhuma sem essa prova de data.
-- Idempotente: o WHERE já exclui o que foi marcado.
UPDATE bilhetes SET codigo_ocr = TRUE
 WHERE casa = 'Blaze'
   AND codigo_bilhete IS NOT NULL AND btrim(codigo_bilhete) <> ''
   AND codigo_ocr = FALSE
   AND criado_em < TIMESTAMPTZ '2026-09-09 22:24:00+00';

-- Aposentado o fluxo de copiar/marcar para a planilha (sessão 89): a coluna
-- copy_state ('pendente'|'copiada') não é mais usada por nenhum código. DROP é
-- metadados no Postgres (rápido, não reescreve a tabela) e idempotente (IF EXISTS).
ALTER TABLE bilhetes DROP COLUMN IF EXISTS copy_state;

-- Multiusuário: coluna dono. Registros pré-existentes pertencem ao dono do projeto ('Feca').
ALTER TABLE bilhetes ADD COLUMN IF NOT EXISTS dono TEXT NOT NULL DEFAULT 'Feca';

-- Troca a unicidade para incluir o dono: cada usuário tem seu próprio espaço.
-- (sem isto, dois usuários não poderiam ter o mesmo casa+parceiro+assinatura)
DO $$
BEGIN
    ALTER TABLE bilhetes DROP CONSTRAINT IF EXISTS bilhetes_casa_parceiro_assinatura_key;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'bilhetes_dono_casa_parceiro_assinatura_key'
    ) THEN
        ALTER TABLE bilhetes
            ADD CONSTRAINT bilhetes_dono_casa_parceiro_assinatura_key
            UNIQUE (dono, casa, parceiro, assinatura);
    END IF;
END$$;

-- Normalizar nomes de casas: UPPERCASE → display name
UPDATE bilhetes  SET casa = 'Bet365'   WHERE casa = 'BET365';
UPDATE bilhetes  SET casa = 'Betano'   WHERE casa = 'BETANO';
UPDATE bilhetes  SET casa = 'Betfair'  WHERE casa = 'BETFAIR';
UPDATE bilhetes  SET casa = 'Pinnacle' WHERE casa = 'PINNACLE';
UPDATE bilhetes  SET casa = 'Superbet' WHERE casa = 'SUPERBET';

CREATE TABLE IF NOT EXISTS parceiros (
    id        SERIAL PRIMARY KEY,
    casa      TEXT NOT NULL,
    nome      TEXT NOT NULL,
    arquivado BOOLEAN NOT NULL DEFAULT FALSE,
    criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (casa, nome)
);

-- Multiusuário: dono dos parceiros (mesma lógica de bilhetes).
ALTER TABLE parceiros ADD COLUMN IF NOT EXISTS dono TEXT NOT NULL DEFAULT 'Feca';

-- s459 (auditoria de 17/11, ESCALA A12): o DEFAULT acima só existia para dar dono às linhas
-- anteriores ao multiusuário, e isso já aconteceu. Mantido, ele faz todo INSERT que esqueça
-- o `dono` gravar na base do administrador em vez de falhar: o pior jeito de errar num
-- sistema com vários donos. Sem default, o esquecimento vira erro NOT NULL na hora.
ALTER TABLE bilhetes ALTER COLUMN dono DROP DEFAULT;
ALTER TABLE parceiros ALTER COLUMN dono DROP DEFAULT;

DO $$
BEGIN
    ALTER TABLE parceiros DROP CONSTRAINT IF EXISTS parceiros_casa_nome_key;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'parceiros_dono_casa_nome_key'
    ) THEN
        ALTER TABLE parceiros
            ADD CONSTRAINT parceiros_dono_casa_nome_key
            UNIQUE (dono, casa, nome);
    END IF;
END$$;

-- Normalizar nomes de casas em parceiros: UPPERCASE → display name.
-- (DEPOIS do CREATE TABLE parceiros — senão, em banco vazio, o UPDATE roda antes da
--  tabela existir e faz rollback de todo o SCHEMA_SQL, travando o init de zero.)
UPDATE parceiros SET casa = 'Bet365'   WHERE casa = 'BET365';
UPDATE parceiros SET casa = 'Betano'   WHERE casa = 'BETANO';
UPDATE parceiros SET casa = 'Betfair'  WHERE casa = 'BETFAIR';
UPDATE parceiros SET casa = 'Pinnacle' WHERE casa = 'PINNACLE';
UPDATE parceiros SET casa = 'Superbet' WHERE casa = 'SUPERBET';

-- Janela de vida da conta (s322). O custo de aquisição é um valor ÚNICO, pago na compra,
-- e ele "existe" enquanto a conta existe: todo período filtrado que cruzar [adquirida_em,
-- fim] cobra o custo cheio dessa conta. Antes a Visão Geral lançava o custo num ÚNICO dia
-- — o da primeira aposta LIQUIDADA —, então filtrar qualquer outro dia dava R$ 0 mesmo com
-- a conta em uso (reclamação do tester Jaao26, em vídeo).
--   adquirida_em → começo da janela. Sem ela sobrava inferir pela 1ª aposta, que ignora a
--                  conta comprada e ainda não usada (invisível no KPI, mas presente nos
--                  R$ 3.100 da aba Custos — os dois números discordavam por construção).
--   arquivada_em → fim da janela quando a conta é encerrada de propósito. Sem carimbo, o
--                  fim é a ÚLTIMA aposta (conta limitada / caída em desuso).
-- Ambas DATE (não TIMESTAMPTZ): a janela é comparada com `bilhetes.data`, que é dia.
ALTER TABLE parceiros ADD COLUMN IF NOT EXISTS adquirida_em DATE;
-- Custo PRÓPRIO da conta (s348, Fatia 2). NULL = herda do fornecedor, que é o caso
-- normal: "você pode comprar 10 contas a um valor x, e duas você acabou colocando
-- outro preço individual" (Feca). Só a EXCEÇÃO fica gravada aqui.
--
-- Por isso NÃO há backfill: preencher as 171 contas com o preço do par de hoje
-- transformaria toda conta em exceção e congelaria o preço herdado — quando o
-- fornecedor reajustasse, nenhuma conta acompanharia. Com NULL o total não se
-- move na migração (a derivação cai no mesmo preço de par que já era usado) e a
-- herança continua viva.
ALTER TABLE parceiros ADD COLUMN IF NOT EXISTS custo NUMERIC(12,2);
ALTER TABLE parceiros ADD COLUMN IF NOT EXISTS arquivada_em DATE;
-- Renovações da conta (s381). O fornecedor vende X dias de uso e, em vez de devolver a
-- conta, o dono paga de novo, quase sempre outro valor. Cada renovação é dinheiro que
-- saiu noutro DIA, então não se soma ao `custo` da compra: é uma lista de
-- [{id, valor, data}] e cada item cobra no mês em que foi pago (regra "custo pertence
-- ao dia em que o dinheiro saiu"). Sem prazo nem vencimento, por decisão do Feca:
-- "cada fornecedor trabalha de uma forma". JSONB na própria linha, e não tabela, porque
-- a lista viaja junto com o cadastro que o Dashboard já carrega (`/parceiros`).
ALTER TABLE parceiros ADD COLUMN IF NOT EXISTS renovacoes JSONB NOT NULL DEFAULT '[]'::jsonb;
-- Moeda em que a CONTA aposta (s390): BRL | USD | USDT. É do cadastro, e não da casa nem
-- da API, porque a API não distingue: a Bet Panda manda `currency: "$"` com a carteira em
-- Tether. O `/salvar` lê daqui e converte a stake para BRL (`app/cambio.py`).
ALTER TABLE parceiros ADD COLUMN IF NOT EXISTS moeda TEXT NOT NULL DEFAULT 'BRL';

-- Backfill de `adquirida_em`: a MENOR entre o `criado_em` do cadastro e a 1ª aposta da
-- conta. Em base importada o `criado_em` é a data do IMPORT, bem posterior às apostas que
-- vieram junto — usar só ele daria a toda conta antiga uma janela que começa ontem.
--
-- `bilhetes.data` é TEXT e guarda DD/MM/YYYY (o `_data_iso` do repositório converte na
-- saída; ISO também passa direto, então as DUAS formas convivem na coluna). Ler só uma
-- delas encontraria quase nada. `to_date` é tolerante e nunca levanta — importante aqui,
-- porque um erro dentro do SCHEMA_SQL faz rollback do schema INTEIRO e trava o init de
-- zero (mesma armadilha do UPDATE de nomes de casa acima).
--
-- Roda uma vez: o guard do IF EXISTS evita varrer `bilhetes` a cada start.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM parceiros WHERE adquirida_em IS NULL) THEN
        WITH primeira AS (
            SELECT b.dono, b.casa, b.parceiro,
                   MIN(CASE
                        WHEN b.data ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' THEN to_date(b.data, 'YYYY-MM-DD')
                        WHEN b.data ~ '^[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}$' THEN to_date(b.data, 'DD/MM/YYYY')
                       END) AS d
              FROM bilhetes b
             GROUP BY b.dono, b.casa, b.parceiro
        )
        UPDATE parceiros p
           SET adquirida_em = LEAST(p.criado_em::date, COALESCE(pr.d, p.criado_em::date))
          FROM primeira pr
         WHERE p.adquirida_em IS NULL
           AND pr.dono = p.dono AND pr.casa = p.casa AND pr.parceiro = p.nome;
        -- Conta cadastrada que nunca apostou: a janela começa no cadastro.
        UPDATE parceiros SET adquirida_em = criado_em::date WHERE adquirida_em IS NULL;
    END IF;
EXCEPTION WHEN others THEN
    -- Rede de segurança: este backfill é CONVENIÊNCIA, o init do banco não é. Sem ele a
    -- coluna fica NULL e o front cai no começo de janela antigo (a 1ª aposta) — degradação
    -- silenciosa e reversível. Deixar estourar trocaria isso por um app que não sobe.
    RAISE WARNING 'backfill de parceiros.adquirida_em falhou: %', SQLERRM;
END$$;

-- Origem do registro: extracao (IA) | sync (Polymarket API) | import (migração da planilha).
ALTER TABLE bilhetes ADD COLUMN IF NOT EXISTS origem TEXT NOT NULL DEFAULT 'extracao';

-- Stake original em USD (só Polymarket: o valor que saiu da conta, antes da conversão
-- USD→BRL). NULL para casas em R$ nativo. Número cru; a máscara é responsabilidade da UI.
ALTER TABLE bilhetes ADD COLUMN IF NOT EXISTS stake_usd REAL;

-- Aposta feita em OUTRA moeda (s390, `app/cambio.py`). A coluna `stake` continua sempre
-- em BRL, para nenhuma tela, KPI, dedup ou P/L precisar saber que moeda existe; estas três
-- guardam a ORIGEM do número, para a tela mostrar o valor na moeda da conta e para a
-- conversão ser auditável. NULL nas três = aposta em R$ nativo.
--   moeda      → a da conta no instante da gravação (USD | USDT)
--   stake_orig → a stake como a casa mostrou, na moeda acima
--   cotacao    → a taxa moeda→BRL usada (`stake = stake_orig × cotacao`)
ALTER TABLE bilhetes ADD COLUMN IF NOT EXISTS moeda TEXT;
ALTER TABLE bilhetes ADD COLUMN IF NOT EXISTS stake_orig NUMERIC(14,2);
ALTER TABLE bilhetes ADD COLUMN IF NOT EXISTS cotacao NUMERIC(14,6);

-- FREEBET (s392, `MASTER_RESULTADO §5.8`, decisão do Feca de 03/10/2026): quanto do stake
-- foi dinheiro da CASA, em R$ (a mesma unidade da coluna `stake`). NULL = sem freebet.
-- Dinheiro real = stake − stake_freebet. Vem do bloco da captura (`freebets_do_texto`),
-- nunca da IA: o TSV não tem coluna para isso e o stake continua CHEIO nele.
ALTER TABLE bilhetes ADD COLUMN IF NOT EXISTS stake_freebet NUMERIC(14,2);

-- Procedência do RÓTULO de tipster (Fase 0 do PLANO_INTELIGENCIA_TIPSTER): humano |
-- sugerido | telegram | importado | extracao. NULL = legado (linha anterior ao rastreio).
-- Separa verdade (humano/import/telegram) de chute do sistema (sugerido) → o treino
-- futuro nunca aprende da própria sugestão. NÃO entra em _SIG_COLS (não mexe na assinatura).
ALTER TABLE bilhetes ADD COLUMN IF NOT EXISTS origem_tipster TEXT;

-- Índices da tabela mais quente (bilhetes). Sem eles, toda home do dashboard faz
-- seq scan + sort em memória por dono, e o pré-dedup por código varre sem índice.
-- IF NOT EXISTS = idempotente (roda a cada boot sem recriar). A dedup por assinatura
-- (dono, casa, parceiro, assinatura) já é servida pelo índice UNIQUE — não repetir aqui.
--   • feed/listagem: SELECT ... WHERE dono=$ ORDER BY criado_em, id
CREATE INDEX IF NOT EXISTS idx_bilhetes_dono_criado
    ON bilhetes (dono, criado_em, id);
--   • pré-dedup por código do bilhete (parcial: só as linhas que têm código)
CREATE INDEX IF NOT EXISTS idx_bilhetes_dono_codigo
    ON bilhetes (dono, codigo_bilhete) WHERE codigo_bilhete IS NOT NULL;

-- Tipster atribuído a POSIÇÕES ATIVAS da Polymarket (dashboard ao vivo).
-- Vive separado de `bilhetes` (que só guarda apostas resolvidas/exportáveis);
-- chave = código do bilhete (conditionId/__i). Carregado p/ a grade quando resolve.
CREATE TABLE IF NOT EXISTS polymarket_ativos_tipster (
    dono          TEXT NOT NULL,
    codigo        TEXT NOT NULL,
    tipster       TEXT NOT NULL DEFAULT '',
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (dono, codigo)
);

-- Log de uso de tokens da API Anthropic por extração (observabilidade de custo).
-- Uma linha por chamada a /extrair que consumiu modelo. custo_usd é calculado no
-- ato (preço por modelo × tokens) — congela o custo mesmo se o preço mudar depois.
CREATE TABLE IF NOT EXISTS uso_tokens (
    id           SERIAL PRIMARY KEY,
    criado_em    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    dono         TEXT NOT NULL,
    casa         TEXT,
    modelo       TEXT,
    chunks       INT NOT NULL DEFAULT 1,
    n_itens      INT NOT NULL DEFAULT 0,
    input        BIGINT NOT NULL DEFAULT 0,
    output       BIGINT NOT NULL DEFAULT 0,
    cache_read   BIGINT NOT NULL DEFAULT 0,
    cache_write  BIGINT NOT NULL DEFAULT 0,
    custo_usd    REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS uso_tokens_dono_criado ON uso_tokens (dono, criado_em);

-- Correções do usuário (Fase 1 do plano worldwide). Cada vez que alguém edita um
-- campo de um bilhete, registramos rótulo→antigo→novo. É a SEMENTE do cache
-- aprendido (Fase 3): por casa, o que a extração errou e o humano corrigiu.
-- Append-only; nunca altera o bilhete. Ver docs/PLANO_EXTRACAO_WORLDWIDE.md.
CREATE TABLE IF NOT EXISTS correcoes (
    id             BIGSERIAL PRIMARY KEY,
    bilhete_id     BIGINT,
    dono           TEXT NOT NULL,
    casa           TEXT,
    campo          TEXT NOT NULL,
    valor_anterior TEXT,
    valor_novo     TEXT,
    descricao      TEXT,
    criado_em      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS correcoes_casa_campo ON correcoes (casa, campo);

-- Metadados de casa por dono (Fase 2): domínio para o favicon das casas novas
-- adicionadas em autosserviço. O front (faviconUrl) resolve o ícone pelo domínio
-- via Google S2 e aplica o chip padrão do sistema (REFERENCIA_CHIPS_CASAS.md).
CREATE TABLE IF NOT EXISTS casas_meta (
    dono          TEXT NOT NULL,
    casa          TEXT NOT NULL,
    dominio       TEXT,
    criado_em     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (dono, casa)
);

-- ── Tipsters — Perfil de Tipster (Fatia 0) ────────────────────────────────────
-- Dá existência de verdade ao tipster, que hoje é só texto livre em bilhetes.tipster.
-- Chave (dono, nome): mesmo tipster em N casas = UM registro; unificação por nome
-- SEMPRE (decisão do Feca, 2026-07-14). Quer separar? Nomes distintos ("João 365").
-- Espelha `parceiros`. Os campos de info (casas/mercados/obs) nascem vazios → tipster
-- "incompleto" (sinal (i) no onboarding). Ver docs/PLANO_TIPSTER.md.
CREATE TABLE IF NOT EXISTS tipsters (
    id        SERIAL PRIMARY KEY,
    nome      TEXT NOT NULL,
    dono      TEXT NOT NULL DEFAULT 'Feca',
    casas     TEXT,
    mercados  TEXT,
    obs       TEXT,
    arquivado BOOLEAN NOT NULL DEFAULT FALSE,
    criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (dono, nome)
);

-- Fase B (esqueleto da auto-atribuição): campos que vão ALIMENTAR a detecção do tipster
-- na extração (ainda de gaveta — ver repository.sugerir_tipster). Aditivo e idempotente.
--   stake_min/stake_max = faixa de stake típica (R$); bilhete fora da faixa perde pontos.
--   apelidos            = marca d'água / apelidos no print (CSV); o sinal MAIS forte.
ALTER TABLE tipsters ADD COLUMN IF NOT EXISTS stake_min REAL;
ALTER TABLE tipsters ADD COLUMN IF NOT EXISTS stake_max REAL;
ALTER TABLE tipsters ADD COLUMN IF NOT EXISTS apelidos  TEXT;
-- Dica de stake: nota livre sobre a gestão de stake do tipster (ex.: "unidade 500, mas
-- passo 501/500,01 pra facilitar a leitura"). Separada de `obs` (observações gerais).
ALTER TABLE tipsters ADD COLUMN IF NOT EXISTS dica_stake TEXT;
-- Esportes principais (CSV): mais um sinal de identificação (um tipster só de tênis se
-- destaca na hora). Alimenta o "Sharpen sugere" e a futura auto-atribuição.
ALTER TABLE tipsters ADD COLUMN IF NOT EXISTS esportes TEXT;
-- Pernas (s489): '1' | '2' | '3+' | NULL = qualquer. Declarado, o "Sugerir tipsters" só indica
-- este tipster em aposta com essa quantidade de pernas (`matcher.decidir`).
ALTER TABLE tipsters ADD COLUMN IF NOT EXISTS pernas TEXT;
-- s459: mesmo motivo do `bilhetes.dono`: tipster sem dono é erro, nunca base do admin.
ALTER TABLE tipsters ALTER COLUMN dono DROP DEFAULT;

-- Backfill idempotente: todo tipster distinto já presente nos bilhetes vira registro
-- (incompleto). Roda a cada boot; ON CONFLICT DO NOTHING → nunca duplica nem
-- ressuscita um tipster que foi arquivado à mão.
INSERT INTO tipsters (dono, nome)
SELECT DISTINCT dono, tipster FROM bilhetes
WHERE tipster IS NOT NULL AND tipster <> ''
ON CONFLICT (dono, nome) DO NOTHING;

-- ── Escada de valor-da-unidade no tempo (Perfil de Tipster, Fatia 1) ──────────
-- Cada linha é um DEGRAU: "a partir de vigente_desde, 1u do tipster vale `valor`
-- reais". A unidade é uma VIEW DERIVADA (como o P/L): NÃO se guarda "quantas u tinha
-- a aposta" — guarda-se só esta escada, e u = P/L_R$ ÷ valor_vigente_na_data. Assim
-- corrigir stake retroativa recalcula o histórico de graça. Chave por NOME (igual
-- bilhetes.tipster); renomear_tipster propaga. Ver docs/PLANO_TIPSTER.md §P1.
CREATE TABLE IF NOT EXISTS tipster_unidade (
    id            SERIAL PRIMARY KEY,
    dono          TEXT NOT NULL,
    tipster       TEXT NOT NULL,
    vigente_desde TEXT NOT NULL,   -- ISO YYYY-MM-DD: data em que este valor passa a valer
    valor         REAL NOT NULL,   -- R$ por 1 unidade a partir de vigente_desde (> 0)
    criado_em     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (dono, tipster, vigente_desde)
);

-- ── Casa dedicada (auto-atribuição por casa-feudo) ────────────────────────────
-- Muitas casas de nicho são MONOGÂMICAS na operação do dono: na BETesporte é sempre
-- Peixe, independente do valor. É um sinal FORTE que o matcher subusava (casa valia só
-- +5, afogado). Aqui o dono declara casa→tipster(s): 1 dono = crava; 2 = restringe o
-- candidato e o stake desempata; 'multi' = casa compartilhada (ignora). Linha ausente =
-- casa ainda não curada. A tela nasce pré-preenchida com a SUGESTÃO derivada da pureza
-- observada (só rótulos humanos, sem 'sugerido' → sem circularidade); o dono só confirma.
-- NÃO plugado no matcher na Etapa 1 (só o registro + curadoria). Ver STATUS s148.
CREATE TABLE IF NOT EXISTS casa_config (
    dono          TEXT NOT NULL,
    casa          TEXT NOT NULL,
    modo          TEXT NOT NULL DEFAULT 'dedicada',   -- 'dedicada' | 'multi'
    tipsters      TEXT NOT NULL DEFAULT '',           -- CSV de 1-2 nomes quando modo='dedicada'
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (dono, casa)
);
-- Procedência da curadoria da casa (tag "Origem" da tela): 'sharpen' = aplicada da sugestão
-- do sistema; 'custom' = o dono editou à mão. Qualquer edição de atribuição/tipster marca
-- 'custom'. Aditivo; linha nova default 'custom' (só se cria linha ao salvar = ação humana).
ALTER TABLE casa_config ADD COLUMN IF NOT EXISTS origem TEXT NOT NULL DEFAULT 'custom';

-- ── Custos por dono (Custo por Tipster + Custos Gerais) ───────────────────────
-- Migra o custo de assinatura/serviço (Gestão › Custos) do localStorage do
-- navegador para o Postgres, por dono. Antes vivia SÓ em localStorage (chaves
-- GLOBAIS custoTipsterData/custoGeralData, sem dono) → não sincronizava entre
-- aparelhos e não tinha backup: o que era digitado num PC sumia ao abrir noutro
-- (incidente Jonathan, 2026-07-19 — abriu noutra máquina e viu tudo zerado menos
-- um tipster). Blob único por dono: custo_tipster = {tipster:{"YYYY-MM":"valor"}};
-- custo_geral = [{id,tipo,values:{"YYYY-MM":"valor"}}]. O front sempre grava o
-- estado completo (como fazia no localStorage). Semeado UMA vez pela página
-- /dashboard/importar-custos.html (lê o localStorage do PC certo e sobe). O
-- dashboard nunca cria este registro sozinho quando há custo legado no navegador
-- (evita oficializar cópia parcial do aparelho errado). Ver STATUS s165.
CREATE TABLE IF NOT EXISTS custo_store (
    dono          TEXT PRIMARY KEY,
    custo_tipster JSONB NOT NULL DEFAULT '{}'::jsonb,
    custo_geral   JSONB NOT NULL DEFAULT '[]'::jsonb,
    custo_conta   JSONB NOT NULL DEFAULT '{}'::jsonb,
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- custo_conta: custo por conta/fornecedor {fornecedor||casa: numero} (antes só no
-- localStorage dash_custos_v2::<dono>, mesma fragilidade cross-device do CT/CG). ALTER
-- p/ a custo_store que JÁ existe em prod desde s165. Ver STATUS s167 / [[custo_conta_isolado_por_dono]].
ALTER TABLE custo_store ADD COLUMN IF NOT EXISTS custo_conta JSONB NOT NULL DEFAULT '{}'::jsonb;

-- Tipo de cobrança do tipster (s348, Fatia 3): {tipster: {cobranca, parametro, ate}}.
--   mensalidade  → o valor do mês anterior SE ARRASTA (é o mesmo todo mês)
--   staking      → NÃO se arrasta: o valor muda todo mês e o campo nasce vazio
--   temporada    → pago de uma vez; os meses seguintes ficam COBERTOS até `ate`
--   sem_cobranca → resolve o mês sem valor (tipster que não cobra)
--
-- `parametro` é RÓTULO, não motor: guarda o percentual ou o R$/unidade combinado
-- para a tela lembrar. "O usuário apenas imputa o valor" (Feca) — não há cálculo
-- de staking aqui, e não haver é a decisão, não uma pendência.
--
-- Fica na MESMA chave (o nome do tipster) que `custo_tipster` já usa, e não numa
-- tabela à parte, porque nem todo tipster da tela tem cadastro em `tipsters`. O
-- preço de manter a chave por nome é o rename: `renomear_tipster` move esta coluna
-- junto, no mesmo lugar em que já move `custo_tipster`.
ALTER TABLE custo_store ADD COLUMN IF NOT EXISTS custo_tipster_meta JSONB NOT NULL DEFAULT '{}'::jsonb;

-- ── Lixeira de contas excluídas (rede de segurança da exclusão) ───────────────
-- A exclusão de conta é HARD DELETE: apaga a linha em `parceiros` e TODOS os
-- bilhetes dela. Esta tabela guarda o snapshot por 7 dias para o caso de
-- arrependimento (restauração manual via scripts/restaurar_conta_lixeira.py).
--
-- Por que uma tabela separada e NÃO um soft-delete (coluna `excluido` em
-- bilhetes): soft-delete obrigaria a filtrar em dezenas de queries espalhadas
-- (dashboard, KPIs, dedup, export, P/L) e UM esquecimento vira lucro fantasma —
-- a mesma família de bug do UPSERT meio-atualizado documentada no CLAUDE.md.
-- Aqui nada mais no sistema lê esta tabela: acoplamento zero, por construção.
--
-- Por que o snapshot é JSONB e não uma tabela-espelho de `bilhetes`: a `bilhetes`
-- ganha coluna de tempos em tempos via ALTER TABLE, e um espelho pararia de
-- copiar a coluna nova em silêncio. `to_jsonb(b.*)` copia a linha inteira, seja
-- ela qual for hoje ou amanhã — imune a drift de schema.
--
-- Purga preguiçosa (sem cron): toda exclusão apaga antes o que passou de 7 dias.
-- Mesmo padrão da poda de tipster órfão em list_tipsters_cadastro().
CREATE TABLE IF NOT EXISTS lixeira_contas (
    id           BIGSERIAL PRIMARY KEY,
    dono         TEXT NOT NULL,
    casa         TEXT NOT NULL,
    parceiro     TEXT NOT NULL,
    arquivado    BOOLEAN NOT NULL DEFAULT FALSE,   -- estado da conta no momento da exclusão
    n_bilhetes   INT NOT NULL DEFAULT 0,
    bilhetes     JSONB NOT NULL DEFAULT '[]'::jsonb,
    excluido_em  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS lixeira_contas_dono_excluido
    ON lixeira_contas (dono, excluido_em);

-- ── Usuários (Fase 1 do PLANO_MULTIUSUARIO_2026 — Deploy A) ───────────────────
-- Futura fonte de verdade da identidade (hoje: dicts hardcoded em auth.py +
-- env vars SENHA_<USER>_HASH). NESTA fase a tabela só é criada e semeada
-- (seed_usuarios) para inspeção — NENHUM código de auth a lê ainda; a virada
-- de chave é o Deploy B. `username` = coluna `dono` das tabelas de dados
-- (integridade lógica, sem FK — dono órfão de importação não pode travar).
--   status  → "aberto com aprovação": cadastro novo nasce 'pendente' até o
--             admin aprovar; login/sessão só passam com 'ativo' (é isto que
--             resolve o C3 da auditoria: desativar = revogar sessão na hora).
--   role    → 'admin' aprova cadastros (substituirá o hardcode "Feca").
--   parent_owner → substitui o dict OPERADORES (NULL = dono).
--   planilha_url → substitui PLANILHAS_AO_VIVO ('' /NULL = lê do Postgres).
--   senha_hash NULL → conta que loga só via social (Google/Telegram, Fase 3).
CREATE TABLE IF NOT EXISTS usuarios (
    username      TEXT PRIMARY KEY,
    senha_hash    TEXT,
    email         TEXT UNIQUE,
    nome          TEXT,
    status        TEXT NOT NULL DEFAULT 'pendente'
                     CHECK (status IN ('ativo','pendente','suspenso')),
    role          TEXT NOT NULL DEFAULT 'user'
                     CHECK (role IN ('admin','user')),
    parent_owner  TEXT,
    planilha_url  TEXT,
    google_sub    TEXT UNIQUE,
    telegram_id   TEXT UNIQUE,
    criado_em     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- `bot_habilitado` (s273) — o bot de tipster pode planilhar NA BASE DESTE dono.
-- Antes disso o bot fazia login COMO o tipster, então cada tipster novo obrigava
-- a guardar a senha DELE numa env var do Railway (eram três: Só Chutes, Zora e
-- Rei do Criquete). Não escalava e ainda punha credencial de terceiro sob nossa
-- guarda. Agora o bot usa UM token de serviço (SHARPEN_BOT_TOKEN, criado uma vez)
-- e diz em qual dono está escrevendo pelo header X-Sharpen-Dono; este flag é a
-- autorização, e é um botão no painel /admin. Tipster novo = aprovar + ligar.
-- Nasce FALSE de propósito: conta aprovada não ganha escrita de robô de brinde.
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS bot_habilitado BOOLEAN NOT NULL DEFAULT FALSE;

-- ── Carteira do Polymarket: dado do DONO, não do navegador (s366) ─────────────
-- O endereço que ele digita vivia só no localStorage (`poly-wallet`), então
-- trocar de máquina, limpar dados ou abrir um perfil novo significava digitar
-- tudo de novo — e ninguém tinha como saber que o valor estava lá. É a mesma
-- família do custo que viveu anos fora do servidor. Regra do Feca, s366: nada
-- que o usuário digite repousa no navegador. `planilha_url` é a vizinha de
-- prateleira (config por usuário na própria linha), e esta segue o mesmo molde.
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS poly_wallet TEXT;

-- ── Sugerir tipsters automático (s488) ────────────────────────────────────────
-- Ligado por padrão (Feca, 01/01/2027), e o dono pode desligar. A coluna guarda DESDE
-- QUANDO está ligado, e NULL é desligado: só aposta que entrou depois disso é sugerida
-- sozinha. Quem já existia recebe o instante desta migração, então a base antiga sem
-- tipster fica como está; conta nova recebe o instante em que foi criada.
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS sugerir_auto_desde TIMESTAMPTZ DEFAULT NOW();
-- `sugestao_em`: quando o tipster desta aposta foi decidido ou tentado pela 1ª vez (sugestão
-- ou edição). Preenchida = o automático não tenta de novo, e é isso que impede a sugestão
-- apagada pelo usuário de voltar sozinha no processamento seguinte.
ALTER TABLE bilhetes ADD COLUMN IF NOT EXISTS sugestao_em TIMESTAMPTZ;

-- ── Tempo real: aviso de mudança na base (s241) ───────────────────────────────
-- Qualquer escrita em `bilhetes` (INSERT/UPDATE/DELETE — venha do app, da
-- extensão, do sync da Polymarket ou de script de import) dispara
-- pg_notify('base_mudou', dono). O backend escuta numa conexão dedicada
-- (eventos.py) e repassa via SSE (/eventos) para as telas abertas recarregarem
-- sozinhas. O trigger fica na TABELA, e não em hooks no código, para que nenhum
-- escritor fique de fora por esquecimento. pg_notify deduplica payload igual
-- dentro da mesma transação → lote de N bilhetes num só COMMIT vira 1 aviso.
CREATE OR REPLACE FUNCTION notificar_base_mudou() RETURNS trigger AS $fn$
BEGIN
    PERFORM pg_notify('base_mudou', COALESCE(NEW.dono, OLD.dono));
    RETURN NULL;
END;
$fn$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_bilhetes_base_mudou ON bilhetes;
CREATE TRIGGER trg_bilhetes_base_mudou
    AFTER INSERT OR UPDATE OR DELETE ON bilhetes
    FOR EACH ROW EXECUTE FUNCTION notificar_base_mudou();

-- ── Fase 0 do tradutor determinístico: MODO SOMBRA (s297) ─────────────────────
-- Grava, por bilhete extraído, o BLOCO BRUTO que o robô da casa emitiu ao lado da
-- DECISÃO que a IA tomou. É o corpo de treino do tradutor — hoje esse par não
-- existe em lugar nenhum: `bilhetes` guarda só a categoria canônica (o resultado),
-- nunca o rótulo que a casa usou (a entrada), e o `§9` dos arquivos de casa lista
-- de 4 a 35 mercados confirmados, longe de cobrir o mundo real.
--
-- ⚠️ ISTO NÃO É O MAPA — é a OBSERVAÇÃO de onde o mapa vai sair. O nome é
-- `sombra_rotulos` de propósito: quem procurar uma tabela de-para pronta não vai
-- achar aqui, e é bom que não ache.
--
-- POR QUE O BLOCO INTEIRO, e não o rótulo do mercado já isolado: medido na s297,
-- **só 4 dos 16 formatadores emitem o mercado como campo próprio** (`Mercado:` na
-- BETesporte e na Superbet, `Rótulo da casa:` no Pitaco, `Marcação da casa:` na
-- KTO). Nos outros 12 — a Bet365 inclusive, que é 43% do custo — ele vem
-- POSICIONAL, concatenado na linha de seleção (`jogo · mercado · seleção`), com
-- formato próprio de cada casa. Isolar isso no backend AGORA seria escrever o
-- parser por casa antes de ter o dado que diz como ele deve ser — exatamente o
-- trabalho que esta fase existe para informar. Gravamos cru; a agregação sai em
-- SQL depois, e errar a agregação não custa nada porque a matéria-prima ficou.
--
-- Uma linha por bilhete por extração (re-extração do mesmo bilhete grava de novo,
-- de propósito: é assim que se vê a IA decidir DIFERENTE para a mesma entrada).
-- Sem FK para `bilhetes`: a sombra observa a EXTRAÇÃO, e sobrevive a bilhete
-- apagado. Volume esperado ~15 mil linhas/mês; a purga preguiçosa abaixo segura.
CREATE TABLE IF NOT EXISTS sombra_rotulos (
    id           BIGSERIAL PRIMARY KEY,
    criado_em    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    dono         TEXT NOT NULL,
    casa         TEXT,
    codigo       TEXT,             -- código do bilhete; é o que pareia bruto × decisão
    bruto        TEXT NOT NULL,    -- o bloco do robô, verbatim (entrada da IA)
    ia_esporte   TEXT,             -- decisão 1: esporte canônico
    ia_aposta    TEXT,             -- decisão 2: categoria de mercado
    ia_descricao TEXT              -- decisão 3: a descrição montada (o campo de risco)
);
CREATE INDEX IF NOT EXISTS sombra_rotulos_casa_criado ON sombra_rotulos (casa, criado_em);

-- ── Sombra de MODELO: o candidato barato lendo o MESMO lote, em paralelo ─────
-- Decisão do Feca (s383): *"tudo que o Sonnet fizer, o Haiku tem que receber
-- EXATAMENTE a mesma instrução no background, com custo separado e documentado"*.
--
-- Uma linha por extração: o que o modelo candidato gastou e como ele se saiu,
-- medido pelos MESMOS juízes determinísticos que já rodam em produção
-- (`codigos_do_texto`, `checar_descricao`, `checar_fidelidade`). A IA nunca é
-- juiz de si mesma: a s336 mediu que ela discorda dela própria em 76,7% das
-- releituras.
--
-- POR QUE UMA TABELA NOVA e não uma flag em `uso_tokens`: aquela tabela responde
-- "quanto a operação custou", e é lida pela tela de custo e por toda medição de
-- preço. Misturar gasto de experimento com gasto de produção envenenaria os dois
-- — é a mesma armadilha do `realtrial` contaminando a medição de formato (s356).
-- O custo da sombra é REAL e sai do mesmo cartão, mas é investigação, não COGS.
--
-- ⚠️ A sombra é fire-and-forget e NUNCA pode afetar a extração do usuário: ela
-- roda depois do `done`, com `except` próprio, e falha dela não vira erro dele.
CREATE TABLE IF NOT EXISTS sombra_modelo (
    id            BIGSERIAL PRIMARY KEY,
    criado_em     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    dono          TEXT NOT NULL,
    casa          TEXT,
    modelo        TEXT NOT NULL,     -- o candidato (o titular fica em uso_tokens)
    modelo_titular TEXT,             -- contra quem ele está sendo comparado
    lotes         INT  NOT NULL DEFAULT 0,   -- pedaços replicados (= os do titular)
    tem_imagem    BOOLEAN NOT NULL DEFAULT FALSE,  -- print/PDF: a tarefa é outra
    input         BIGINT NOT NULL DEFAULT 0,
    output        BIGINT NOT NULL DEFAULT 0,
    cache_read    BIGINT NOT NULL DEFAULT 0,
    cache_write   BIGINT NOT NULL DEFAULT 0,
    custo_usd     REAL   NOT NULL DEFAULT 0,
    -- o placar, pelos juízes determinísticos
    blocos        INT NOT NULL DEFAULT 0,    -- blocos com código que entraram
    linhas        INT NOT NULL DEFAULT 0,    -- linhas TSV que voltaram
    sem_codigo    INT NOT NULL DEFAULT 0,    -- bloco que não voltou com código
    cod_inventado INT NOT NULL DEFAULT 0,    -- código que não existe no texto-fonte
    coluna_comida INT NOT NULL DEFAULT 0,    -- linha com <11 campos (TAB vazio omitido)
    fora_master   INT NOT NULL DEFAULT 0,    -- descrição que o MASTER reprova
    infiel        INT NOT NULL DEFAULT 0,    -- nome/decimal que não existe no bloco
    descricoes    INT NOT NULL DEFAULT 0,    -- denominador das duas de cima
    erro          TEXT                       -- a sombra falhou; a extração não soube
);
CREATE INDEX IF NOT EXISTS sombra_modelo_criado ON sombra_modelo (criado_em);

-- ── Contrato de TEXTO de 4 campos (s386, `app/contrato_texto.py`) ───────────────
-- Duas colunas ANULÁVEIS e sem default: linha antiga fica NULL e nenhuma leitura
-- existente muda. Só o caminho novo, quando LIGADO, escreve nelas.
--   uso_tokens.caminho     NULL = extração de hoje · 'contrato4' = a chamada de 4
--                          campos · 'atual_pos_contrato' = o caminho de hoje rodando
--                          SÓ os bilhetes que o contrato encaminhou (antes ou depois
--                          da IA). Somar os três dá o custo completo de um lote.
--   sombra_modelo.contrato NULL = a sombra de hoje (TSV de 11 colunas) ·
--                          'contrato4' = a sombra julgando a resposta de 4 campos.
--                          O placar tem outro sentido nos dois: não se somam.
ALTER TABLE uso_tokens    ADD COLUMN IF NOT EXISTS caminho  TEXT;
ALTER TABLE sombra_modelo ADD COLUMN IF NOT EXISTS contrato TEXT;

-- ── Sombra de NÚMEROS (s407): o candidato gravaria a MESMA stake, odd e resultado? ──
-- O placar da `sombra_modelo` confere código, colunas e descrição; ele nunca olhou
-- número. Critério do Feca: *"a única coisa que não pode errar é número"*. Aqui fica,
-- por aposta, o que cada modelo escreveu ANTES e DEPOIS dos fiscais determinísticos.
--   `extracao_id` amarra as três tabelas: a linha da `sombra_modelo` (custo + placar),
--   a da `sombra_tsv` (os TSVs inteiros, para reanalisar sem chamada nova) e as N de
--   `sombra_numeros`. Linha antiga da `sombra_modelo` fica NULL.
--   Os números vão NORMALIZADOS como texto (`str(Decimal)`; `!<cru>` quando ilegível;
--   NULL quando o lado não tem a aposta ou o campo veio vazio). Texto e não NUMERIC
--   porque "ilegível" é um valor que precisa ser comparado e contado.
--   Retenção: a mesma da `sombra_rotulos` (`_SOMBRA_DIAS`), purga preguiçosa.
ALTER TABLE sombra_modelo ADD COLUMN IF NOT EXISTS extracao_id UUID;

CREATE TABLE IF NOT EXISTS sombra_tsv (
    extracao_id     UUID PRIMARY KEY,
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    dono            TEXT NOT NULL,
    casa            TEXT,
    modelo          TEXT NOT NULL,
    modelo_titular  TEXT,
    titular_bruto   TEXT,            -- o Sonnet antes de qualquer fiscal
    titular_final   TEXT,            -- o que voltou para a tela
    candidato_bruto TEXT,            -- o Haiku como veio
    candidato_final TEXT,            -- o Haiku depois dos MESMOS fiscais determinísticos
    -- custo do titular NA MESMA extração. `base` = só a leitura principal; `total` =
    -- com a repescagem de cobertura e fidelidade, que a sombra NÃO roda (custa IA).
    titular_input        BIGINT NOT NULL DEFAULT 0,
    titular_output       BIGINT NOT NULL DEFAULT 0,
    titular_cache_read   BIGINT NOT NULL DEFAULT 0,
    titular_cache_write  BIGINT NOT NULL DEFAULT 0,
    titular_custo_base   REAL NOT NULL DEFAULT 0,
    titular_custo_total  REAL NOT NULL DEFAULT 0,
    candidato_custo      REAL NOT NULL DEFAULT 0,
    candidato_stop       TEXT,       -- stop_reason de cada chamada (refusal aparece aqui)
    candidato_repescaria INT NOT NULL DEFAULT 0,  -- bilhetes que a cobertura repescaria
    titular_continuou    BOOLEAN NOT NULL DEFAULT FALSE  -- seq com continuação: a sombra só leu 1 vez
);
CREATE INDEX IF NOT EXISTS sombra_tsv_criado ON sombra_tsv (criado_em);

CREATE TABLE IF NOT EXISTS sombra_numeros (
    id              BIGSERIAL PRIMARY KEY,
    extracao_id     UUID NOT NULL,
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    dono            TEXT NOT NULL,
    casa            TEXT,
    codigo          TEXT NOT NULL,
    ocorrencia      INT  NOT NULL DEFAULT 1,  -- o mesmo código 2x no lote pareia pela ordem
    stake_tb TEXT, stake_tf TEXT, stake_cb TEXT, stake_cf TEXT,  -- t=titular c=candidato
    odd_tb   TEXT, odd_tf   TEXT, odd_cb   TEXT, odd_cf   TEXT,  -- b=bruto  f=final
    res_tb   TEXT, res_tf   TEXT, res_cb   TEXT, res_cf   TEXT,
    faltou          BOOLEAN NOT NULL DEFAULT FALSE,  -- o titular tem, o candidato não
    sobrou          BOOLEAN NOT NULL DEFAULT FALSE,  -- o candidato tem, o titular não
    inventado       BOOLEAN NOT NULL DEFAULT FALSE,  -- código do candidato fora do texto
    igual_stake     BOOLEAN,         -- NULL quando falta um dos lados
    igual_odd       BOOLEAN,
    igual_res       BOOLEAN
);
CREATE INDEX IF NOT EXISTS sombra_numeros_criado ON sombra_numeros (criado_em);
CREATE INDEX IF NOT EXISTS sombra_numeros_extracao ON sombra_numeros (extracao_id);

-- ── Barreira de recaptura (Fase 0 do `docs/PLANO_BARREIRA_RECAPTURA.md`) ──────
-- O hash do último bloco cru que a IA leu para cada bilhete. Serve a UMA pergunta:
-- "este bloco é byte a byte o mesmo que eu já paguei para ler?". Se for, não há o
-- que reprocessar; se não for, alguma coisa mudou e o bilhete volta para a IA.
--
-- POR QUE O HASH DO BLOCO, e não o par (código, resultado) que seria o óbvio:
-- medido na s334 sobre 15.318 blocos reais, as duas chaves decidem igual em 97,7%
-- dos casos, e nos 2,3% restantes o bloco mudou COM o `Status:` igual — a chave por
-- rótulo pularia e perderia a mudança. Além disso o texto de status não é fonte
-- confiável de estado: `_resultadoB3` (`extensor/content.js`) escreve `Ganho → W`
-- para QUALQUER retorno maior que a stake, meia vitória inclusive. Comparar bytes
-- não herda esse defeito porque não interpreta nada.
--
-- POR QUE TABELA PRÓPRIA, e não coluna em `bilhetes` nem reuso de `sombra_rotulos`:
-- a sombra tem retenção de 120 dias, grava uma linha por EXTRAÇÃO (o mesmo bilhete
-- N vezes, de propósito) e desaparece quando o tradutor virar. Aqui é UMA linha por
-- bilhete, permanente. E ficar fora de `bilhetes` mantém o `ON CONFLICT` da dedup
-- intocado — acoplamento zero por construção, mesmo princípio da lixeira de contas.
--
-- A CHAVE NÃO INCLUI `parceiro`, ao contrário da assinatura de dedup: código de
-- bilhete é único dentro da casa, e o mesmo dono ter duas contas na mesma casa com o
-- mesmo código não é cenário real. Limitação declarada, não esquecimento.
CREATE TABLE IF NOT EXISTS bloco_visto (
    dono          TEXT NOT NULL,
    casa          TEXT NOT NULL,
    codigo        TEXT NOT NULL,
    bloco_hash    TEXT NOT NULL,     -- sha1 do bloco cru, hex
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (dono, casa, codigo)
);

-- ── Caixa: auditoria de saldo por conta (s314) ────────────────────────────────
-- O extrato de dinheiro da conta na casa: saldo inicial, depósitos, saques,
-- ajustes e conferências. O saldo PROJETADO nunca é gravado — é derivado destes
-- lançamentos mais o P/L dos bilhetes, na mesma família do `calcular_pl`: campo
-- derivado envelhece; lançamento não.
--
-- Chave é `parceiro_id`, NÃO o par (casa, parceiro) em texto. `casa` já é texto em
-- 7 tabelas e cada grafia é uma casa diferente; mover a conta de casa (s312) teria
-- de propagar para cá também. Com a FK, renomear e mover não tocam nada aqui.
--
--   tipo:
--     inicial     → o saldo informado numa data. É o CORTE: só o que veio depois
--                   entra na conta. Um por conta (índice único parcial abaixo).
--     deposito    → dinheiro que entrou (positivo).
--     saque       → dinheiro que saiu (positivo; o sinal está no tipo).
--     ajuste      → bônus, freebet creditada, cashback, correção (pode ser negativo).
--     conferencia → o saldo que a CASA mostrava naquele dia. Não muda a projeção:
--                   é o confronto que denuncia dinheiro saindo sem registro.
--
--   projetado     → só em `conferencia`: o que o Sharpen projetava NAQUELE momento.
--                   Gravado, não recalculado: a projeção de hoje inclui aposta que
--                   nem existia na data da conferência, e o registro tem de continuar
--                   dizendo o que foi conferido, não o que seria conferido hoje.
--   abertas_corte → só em `inicial`: ids dos bilhetes que já estavam ABERTOS na data
--                   do corte. O dinheiro deles saiu ANTES do corte (logo não está no
--                   saldo informado) e volta INTEIRO — stake + P/L — quando liquidam.
--                   Sem essa lista, toda conta com aposta viva no dia da configuração
--                   nascia com uma divergência permanente do tamanho desses retornos.
CREATE TABLE IF NOT EXISTS caixa_mov (
    id            BIGSERIAL PRIMARY KEY,
    dono          TEXT NOT NULL,
    parceiro_id   INTEGER NOT NULL REFERENCES parceiros(id) ON DELETE CASCADE,
    tipo          TEXT NOT NULL
                    CHECK (tipo IN ('inicial','deposito','saque','ajuste','conferencia')),
    data          DATE NOT NULL,
    valor         NUMERIC(14,2) NOT NULL,
    obs           TEXT,
    projetado     NUMERIC(14,2),
    abertas_corte INTEGER[],
    criado_em     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS caixa_mov_dono_parceiro ON caixa_mov (dono, parceiro_id, data);
CREATE UNIQUE INDEX IF NOT EXISTS caixa_mov_um_inicial ON caixa_mov (parceiro_id)
    WHERE tipo = 'inicial';
-- Moeda do lançamento (s391): a da CONTA no instante em que foi lançado. NULL = a moeda da
-- conta (todo lançamento anterior a esta coluna, e o caso normal). Existe para a conta que
-- um dia trocar de moeda: lançamento numa moeda que já não é a da conta fica FORA da caixa,
-- e a tela diz quantos, em vez de somar USDT como se fosse real.
ALTER TABLE caixa_mov ADD COLUMN IF NOT EXISTS moeda TEXT;
-- Lançamento AUTOMÁTICO (s397, Caixa da Polymarket): `ref` = o hash da transação na
-- blockchain de onde o depósito/saque/ajuste saiu. Único por conta, para o sync poder
-- regravar a lista inteira a cada rodada sem duplicar. NULL = lançamento à mão.
ALTER TABLE caixa_mov ADD COLUMN IF NOT EXISTS ref TEXT;
-- s453: `liquidadas_corte` → só em `inicial` com corte = HOJE: ids das apostas JÁ LIQUIDADAS no
-- instante da ativação com evento a partir do corte. `bilhetes.data` é a do EVENTO, e o retorno
-- delas já está no saldo informado; sem a lista a projeção somava o P/L de novo (Jonathan CopaWin
-- 12/11: −367,25 na 1ª conferência). NULL = conta ligada antes disto (o Ajuste já absorveu).
ALTER TABLE caixa_mov ADD COLUMN IF NOT EXISTS liquidadas_corte INTEGER[];
CREATE UNIQUE INDEX IF NOT EXISTS caixa_mov_ref ON caixa_mov (parceiro_id, ref)
    WHERE ref IS NOT NULL;

-- CORRETORAS E CÂMBIO (s398, passo 6 do `docs/PLANO_MOEDA_POR_CONTA.md`). Decisão do Feca
-- com o Gabriel (06/10/2026): o dinheiro em USDT circula entre casas por corretora
-- (Binance, Bybit), e o câmbio só se REALIZA quando o dono troca a moeda por real. A
-- corretora não é casa: não tem aposta, não tem custo de conta e não entra em filtro, por
-- isso tabela própria e não `parceiros` (lido por dezenas de queries que a tratariam como
-- casa sem aposta).
--   · `corretoras`     → o cadastro. Arquivar tira da tela; excluir só sem movimento.
--   · `corretora_mov`  → o que acontece DENTRO da corretora, por moeda: `inicial` (saldo
--                        numa data, o corte dela naquela moeda), `compra` (paguei R$
--                        `valor_brl`, recebi `valor`), `venda` (vendi `valor`, recebi R$
--                        `valor_brl`: é ESTA que realiza o câmbio) e `ajuste`.
--   · `caixa_mov.corretora_id` + `taxa` → a TRANSFERÊNCIA entre casa e corretora é UM
--                        lançamento só, visto pelos dois lados: o saque da casa com destino
--                        é a entrada da corretora (`valor − taxa`), e o depósito na casa com
--                        origem é a saída da corretora (`valor + taxa`). Dois lançamentos
--                        ligados poderiam morrer separados e deixar saldo fantasma.
CREATE TABLE IF NOT EXISTS corretoras (
    id            BIGSERIAL PRIMARY KEY,
    dono          TEXT NOT NULL,
    nome          TEXT NOT NULL,
    arquivada_em  TIMESTAMPTZ,
    criado_em     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS corretoras_dono_nome ON corretoras (dono, lower(nome));
CREATE TABLE IF NOT EXISTS corretora_mov (
    id            BIGSERIAL PRIMARY KEY,
    dono          TEXT NOT NULL,
    corretora_id  BIGINT NOT NULL REFERENCES corretoras(id) ON DELETE CASCADE,
    tipo          TEXT NOT NULL CHECK (tipo IN ('inicial','compra','venda','ajuste')),
    data          DATE NOT NULL,
    moeda         TEXT NOT NULL,
    valor         NUMERIC(14,2) NOT NULL,
    valor_brl     NUMERIC(14,2),
    obs           TEXT,
    criado_em     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS corretora_mov_dono ON corretora_mov (dono, corretora_id, data);
-- RESTRICT: corretora com transferência gravada não se apaga (o saldo dela é feito delas).
ALTER TABLE caixa_mov ADD COLUMN IF NOT EXISTS corretora_id BIGINT
    REFERENCES corretoras(id) ON DELETE RESTRICT;
ALTER TABLE caixa_mov ADD COLUMN IF NOT EXISTS taxa NUMERIC(14,2);

-- A exclusão de conta é hard delete com snapshot (ver `lixeira_contas` acima). Os
-- lançamentos da caixa saem junto pelo ON DELETE CASCADE, então precisam entrar no
-- MESMO snapshot — senão restaurar a conta devolveria as apostas e perderia o
-- dinheiro. JSONB pelo mesmo motivo dos bilhetes: imune a coluna nova.
ALTER TABLE lixeira_contas ADD COLUMN IF NOT EXISTS caixa JSONB NOT NULL DEFAULT '[]'::jsonb;

-- LIXEIRA DE BILHETE (s338). Mesma regra da `lixeira_contas`, um degrau abaixo: reparo em
-- massa que apaga LINHA (não conta inteira) move o que sai para cá, e mais nada no sistema
-- lê esta tabela. Nasceu do reparo das duplicatas por código de OCR
-- (`scripts/reparar_duplicatas_codigo_ocr.py`), onde o mesmo bilhete tinha 5 linhas com 5
-- códigos diferentes e só uma podia ficar.
--   · JSONB, nunca tabela-espelho: `bilhetes` ganha coluna via ALTER de tempos em tempos e
--     um espelho pararia de copiar a coluna nova em silêncio.
--   · `motivo` diz qual reparo tirou a linha, e `mantido_id` para qual linha ela foi
--     fundida — sem isso o snapshot não se explica sozinho meses depois.
-- Sem retenção automática: apagar daqui é decisão humana, e o volume é de reparo, não de uso.
CREATE TABLE IF NOT EXISTS lixeira_bilhetes (
    id           BIGSERIAL PRIMARY KEY,
    dono         TEXT NOT NULL,
    motivo       TEXT NOT NULL,
    mantido_id   INT,
    bilhete      JSONB NOT NULL,
    excluido_em  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS lixeira_bilhetes_dono_excluido
    ON lixeira_bilhetes (dono, excluido_em);

-- ── Aposta EXCLUÍDA que volta pela captura (s460, Feca 18/11/2026) ───────────────
-- A captura varre o histórico da casa, e a aposta que o usuário apagou volta inteira na
-- varredura seguinte. Antes ela entrava calada; agora entra MARCADA (`voltou_excluida`), e a
-- grade pergunta: manter (a marca sai) ou excluir de vez (vai para a lixeira e o código entra
-- em `exclusao_confirmada`, que o UPSERT e o pré-dedup do /extrair pulam, sem custo de IA).
-- `exclusao_confirmada` não pode ser a lixeira: a lixeira expira em 90 dias, e "de vez" não
-- expira. Chave pela CHAVE da casa (`casa_chave.chave`), a mesma régua da virada, porque o
-- código é único na casa e a grafia da casa varia. Desfazer é a lista "Excluídas de vez".
ALTER TABLE bilhetes ADD COLUMN IF NOT EXISTS voltou_excluida TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS lixeira_bilhetes_dono_codigo
    ON lixeira_bilhetes (dono, (bilhete->>'codigo_bilhete'));
CREATE TABLE IF NOT EXISTS exclusao_confirmada (
    dono         TEXT NOT NULL,
    casa         TEXT NOT NULL,     -- chave da casa (casa_chave.chave)
    codigo       TEXT NOT NULL,
    casa_nome    TEXT,              -- como a tela mostrava, para a lista de desfazer
    parceiro     TEXT,
    descricao    TEXT,
    data         TEXT,
    excluido_em  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (dono, casa, codigo)
);

-- ── Preço do fornecedor, com DATA DE VIGÊNCIA (s348, Fatia 1) ────────────────
-- Uma linha por (fornecedor, casa, data em que o preço passou a valer). O preço
-- muda com o tempo — "em agosto subiu o preço, ou fiz um deal melhor" (Feca) —, e
-- um campo único não sabe disso: registrar R$ 950 a partir de agosto não pode
-- reescrever o que as contas de janeiro custaram.
--
-- Por que tabela e não mais uma chave no JSONB de `custo_store`: as telas ANTIGAS
-- leem `custo_conta` como {par: NUMERO} e quebrariam com uma lista aninhada. Elas
-- seguem no ar até a Fatia 5, então o formato delas não pode mudar.
--
-- A ponte entre as duas formas: quem escreve aqui ESPELHA o preço vigente HOJE em
-- `custo_store.custo_conta[fornecedor||casa]`, na mesma transação. Uma fonte de
-- verdade (esta tabela) e uma vista derivada (o JSONB), nunca duas fontes.
--
-- SEM BACKFILL, de propósito: os preços que já existem no `custo_conta` não têm
-- data, e inventar uma seria data derivada por estimativa — o que o CLAUDE.md
-- barra. Par sem linha aqui lê como "preço sem data", e o histórico dele começa
-- no primeiro preço que o dono registrar.
CREATE TABLE IF NOT EXISTS fornecedor_preco (
    id            SERIAL PRIMARY KEY,
    dono          TEXT NOT NULL,
    fornecedor    TEXT NOT NULL,
    casa          TEXT NOT NULL,
    valor         NUMERIC(12,2) NOT NULL,
    vigente_desde DATE NOT NULL,
    criado_em     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (dono, fornecedor, casa, vigente_desde)
);
CREATE INDEX IF NOT EXISTS fornecedor_preco_dono_par
    ON fornecedor_preco (dono, fornecedor, casa, vigente_desde DESC);

-- ── Logo da conta: o avatar do bloco de tipster na sidebar (s362) ────────────
-- Uma linha por DONO (não por `tipsters.id`): a logo é da CONTA, que é o que a
-- vitrine pública expõe (`TIPSTERS_PUBLICOS` mapeia slug → dono) e o que o
-- usuário logado tem para editar. Tipster cadastrado dentro da base do dono é
-- outra entidade e não tem página própria — dar logo a ele agora seria campo
-- que ninguém preenche.
--
-- Os BYTES ficam aqui, não no filesystem: o Railway roda a partir do Dockerfile
-- sem volume montado, então arquivo gravado em disco some no deploy seguinte, em
-- silêncio — o avatar voltaria ao monograma sem ninguém ter mexido em nada.
--
-- `mime` guarda o tipo JÁ NORMALIZADO (image/png ou image/svg+xml), nunca o que o
-- navegador declarou no upload: o Content-Type do multipart é dado do cliente e
-- vira o Content-Type da resposta, então confiar nele é deixar o remetente
-- escolher como o browser interpreta os bytes.
CREATE TABLE IF NOT EXISTS conta_logo (
    dono          TEXT PRIMARY KEY,
    mime          TEXT NOT NULL,
    bytes         BYTEA NOT NULL,
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ── Ficha Sharpen em MODO SOMBRA (Projeto Ficha Sharpen, D1; s409) ─────────────────
-- A Ficha crua que a extensão manda (`app/ficha.py`), ACEITA ou RECUSADA com o motivo:
-- recusada nunca some, senão vira "faltou" sem causa na régua (decisão do Feca, 11/10).
-- Nada no sistema lê esta tabela além da régua: ela não toca `bilhetes`.
--   `casa` = casa_key e `parceiro` = conta, ambos da SESSÃO de captura, nunca da Ficha.
--   Aceita dedupa por (dono, casa, conta, código, impressão): a mesma Ficha duas vezes não
--   duplica, e impressão nova (a casa mudou o bilhete) entra como linha nova.
--   Recusada dedupa pelo conteúdo (`hash_bruto`).
CREATE TABLE IF NOT EXISTS ficha_sombra (
    id          BIGSERIAL PRIMARY KEY,
    recebido_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    dono        TEXT NOT NULL,
    casa        TEXT NOT NULL,
    parceiro    TEXT NOT NULL DEFAULT '',
    codigo      TEXT NOT NULL DEFAULT '',
    impressao   TEXT NOT NULL DEFAULT '',
    aceita      BOOLEAN NOT NULL,
    motivos     TEXT[] NOT NULL DEFAULT '{}',
    ficha       JSONB NOT NULL,
    hash_bruto  TEXT NOT NULL,
    versao_ext  TEXT NOT NULL DEFAULT '',
    origem      TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS ficha_sombra_aceita
    ON ficha_sombra (dono, casa, parceiro, codigo, impressao) WHERE aceita;
CREATE UNIQUE INDEX IF NOT EXISTS ficha_sombra_recusada
    ON ficha_sombra (dono, casa, hash_bruto) WHERE NOT aceita;
CREATE INDEX IF NOT EXISTS ficha_sombra_codigo ON ficha_sombra (dono, casa, codigo);

-- O CRU de cada bilhete, como a casa devolveu (s409, desenho aprovado pelo Feca em 11/10): a
-- extensão manda o objeto e o SERVIDOR monta a Ficha com o adaptador da família
-- (`app/adaptadores/`). Guardado para TODAS as casas desde o 1º dia, para que adaptador novo
-- ou corrigido possa ser rodado sobre o que já chegou, sem atualizar a extensão.
--   `cru` já passou pelo filtro de nome exato (`app/cru.py`); `removidos` são os CAMINHOS
--   cortados, nunca os valores. `hash` é recalculado aqui, sobre o cru filtrado.
--   Cru igual não grava de novo; cru mudado (aberta que liquidou) entra como linha nova.
CREATE TABLE IF NOT EXISTS captura_crua (
    id          BIGSERIAL PRIMARY KEY,
    recebido_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    dono        TEXT NOT NULL,
    casa        TEXT NOT NULL,
    parceiro    TEXT NOT NULL DEFAULT '',
    familia     TEXT NOT NULL,
    codigo      TEXT NOT NULL,
    hash        TEXT NOT NULL,
    cru         JSONB NOT NULL,
    removidos   TEXT[] NOT NULL DEFAULT '{}',
    versao_ext  TEXT NOT NULL DEFAULT '',
    origem      TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS captura_crua_unica
    ON captura_crua (dono, casa, parceiro, codigo, hash);
-- s459 (auditoria de 17/11, ESCALA A9): o cru é gravado ANTES de a Ficha ser montada; se a
-- requisição morria entre os dois (deploy, pool travado, exceção), o reenvio achava o cru
-- igual e pulava: a aposta nunca entrava pela Ficha. `processado_em` só é preenchido no FIM,
-- e cru igual sem ele é processado de novo. As linhas que já existiam nascem marcadas
-- (default de constante: o Postgres não reescreve a tabela) e as novas nascem NULL.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name = 'captura_crua' AND column_name = 'processado_em') THEN
        ALTER TABLE captura_crua ADD COLUMN IF NOT EXISTS processado_em TIMESTAMPTZ
            DEFAULT '2000-01-01 00:00:00+00';
        ALTER TABLE captura_crua ALTER COLUMN processado_em DROP DEFAULT;
    END IF;
END $$;
CREATE INDEX IF NOT EXISTS captura_crua_casa ON captura_crua (casa, recebido_em);
-- A Ficha montada aponta o cru de onde saiu.
ALTER TABLE ficha_sombra ADD COLUMN IF NOT EXISTS cru_id BIGINT;
-- Moeda do cru × moeda da conta (s417, D30): o `/salvar` grava a stake na moeda que o CRU
-- disse e anota aqui cada código em que ela não cabe na moeda cadastrada da conta.
CREATE TABLE IF NOT EXISTS alerta_moeda (
    dono        TEXT NOT NULL,
    casa        TEXT NOT NULL,
    parceiro    TEXT NOT NULL,
    codigo      TEXT NOT NULL,
    moeda_conta TEXT NOT NULL,
    moeda_cru   TEXT NOT NULL,
    primeiro_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ultimo_em   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (dono, casa, parceiro, codigo)
);

-- Dicionário de termos da casa (`04_DICIONARIO.md`; s411, 12/10/2026): o termo como a casa o
-- escreve (normalizado, `app/dicionario.normalizar`) → o esporte ou a categoria do Sharpen.
-- Quem lê é a virada (`app/virada.py`); termo que não está aqui vai para a IA, como hoje.
--   `origem`: `semente` (par cru × decisão da IA no banco, só os unânimes;
--   `scripts/semear_dicionario.py`) · `feca` (escrito à mão, a semente nunca sobrescreve).
--   `casa` = casa_key, ou `*` quando o termo vale para todas.
CREATE TABLE IF NOT EXISTS dicionario_termos (
    casa          TEXT NOT NULL,
    tipo          TEXT NOT NULL CHECK (tipo IN ('esporte', 'categoria', 'descricao')),
    termo_casa    TEXT NOT NULL,
    termo_sharpen TEXT NOT NULL,
    origem        TEXT NOT NULL DEFAULT 'semente',
    confirmado    BOOLEAN NOT NULL DEFAULT FALSE,
    ocorrencias   INTEGER NOT NULL DEFAULT 0,
    criado_em     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (casa, tipo, termo_casa)
);

-- Casa VIRADA (s411): o que a Ficha decidiu da última vez para cada código (`app/virada.py`).
--   `estado` = `ficha` (gravada pela Ficha; o código sai do lote da IA) ou `ia` (recusada, termo
--   fora do dicionário, recusada no /salvar: a IA lê). `impressao` = a do cru: cru igual com
--   `ficha` sai do lote sem regravar. `casa` = casa_key.
CREATE TABLE IF NOT EXISTS ficha_virada (
    dono          TEXT NOT NULL,
    casa          TEXT NOT NULL,
    codigo        TEXT NOT NULL,
    impressao     TEXT NOT NULL DEFAULT '',
    estado        TEXT NOT NULL CHECK (estado IN ('ficha', 'ia', 'barrada')),
    motivo        TEXT NOT NULL DEFAULT '',
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (dono, casa, codigo)
);
-- s423 (Feca: nenhuma aposta é descartada em silêncio): `ia` cujo código NÃO veio no texto da
-- captura e não tem linha no banco = aposta que ninguém lê. A Ficha a recusou e a IA nunca a
-- recebeu (Jaao26, Shuffle, 14/10: 16 de 43). `pendente_desde` a marca; a tela avisa e cada
-- `/extrair` seguinte da casa a tenta de novo pela Ficha (`virada._pendentes`). NULL = não pendente.
ALTER TABLE ficha_virada ADD COLUMN IF NOT EXISTS pendente_desde TIMESTAMPTZ;
-- D39 (s438, 01/11/2026): POR QUE a aposta está pendente. NULL ou `nao_lida` = s423 (acima);
-- `captura_incompleta` = cru guardado aberto com texto mudado, ou cru que não chegou: a aposta não
-- vai à IA e espera o cru novo; `sem_linha` = foi à IA e não virou linha. Regras em `virada.py`.
ALTER TABLE ficha_virada ADD COLUMN IF NOT EXISTS aviso TEXT;
-- s465: `barrada` = uma trava de ENTRADA tirou a aposta (`app/travas_entrada.py`: D51, finalizada
-- com mais de 12 meses; Sportsbet.io em moeda sem escala medida). Nem Ficha nem IA, e por isso nunca vira aviso
-- de "não lida" ou "sem linha" (que só olham `ia`). A tabela nasceu com o CHECK de dois estados,
-- e sem trocá-lo o INSERT de `barrada` levanta: na `aplicar` ele derrubaria a gravação dos estados
-- das Fichas já gravadas. Troca só quando o CHECK não tem `barrada` (não revalida a cada boot).
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conrelid = 'ficha_virada'::regclass
          AND conname = 'ficha_virada_estado_check'
          AND pg_get_constraintdef(oid) LIKE '%barrada%'
    ) THEN
        ALTER TABLE ficha_virada DROP CONSTRAINT IF EXISTS ficha_virada_estado_check;
        ALTER TABLE ficha_virada ADD CONSTRAINT ficha_virada_estado_check
            CHECK (estado IN ('ficha', 'ia', 'barrada'));
    END IF;
END$$;

-- Uma linha por `/extrair` de casa virada (s411): a métrica de cada virada, antes × depois
-- (`docs/PROJETO_FICHA_SHARPEN/medicoes/medir_virada_custo.py`). `capturadas` = códigos
-- distintos no texto; `para_ia` = blocos que seguiram para a IA.
CREATE TABLE IF NOT EXISTS virada_log (
    id          BIGSERIAL PRIMARY KEY,
    criado_em   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    dono        TEXT NOT NULL,
    casa        TEXT NOT NULL,
    capturadas  INTEGER NOT NULL,
    ja_no_banco INTEGER NOT NULL,
    pela_ficha  INTEGER NOT NULL,
    inalterados INTEGER NOT NULL,
    para_ia     INTEGER NOT NULL,
    espera_s    REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS virada_log_casa ON virada_log (casa, criado_em);
-- s412: o MOTIVO de cada código que foi para a IA (um código, um motivo). `sem_cru_novo` = o
-- bloco de texto mudou desde a última leitura e nenhum cru desta captura chegou (furo N3,
-- parecer 012): o cru guardado é anterior e não pode esconder a liquidação.
ALTER TABLE virada_log ADD COLUMN IF NOT EXISTS ficha_recusada INTEGER NOT NULL DEFAULT 0;
ALTER TABLE virada_log ADD COLUMN IF NOT EXISTS termo_fora     INTEGER NOT NULL DEFAULT 0;
ALTER TABLE virada_log ADD COLUMN IF NOT EXISTS fora_do_master INTEGER NOT NULL DEFAULT 0;
ALTER TABLE virada_log ADD COLUMN IF NOT EXISTS recusada_salvar INTEGER NOT NULL DEFAULT 0;
ALTER TABLE virada_log ADD COLUMN IF NOT EXISTS cru_nao_chegou INTEGER NOT NULL DEFAULT 0;
ALTER TABLE virada_log ADD COLUMN IF NOT EXISTS sem_cru_novo   INTEGER NOT NULL DEFAULT 0;
-- D39 (s438): quantos códigos ficaram FORA da IA esperando cru ("captura incompleta").
ALTER TABLE virada_log ADD COLUMN IF NOT EXISTS captura_incompleta INTEGER NOT NULL DEFAULT 0;
-- D39, a saída: quantos SEGURADOS esgotaram (2 `/extrair` ou 24 h sem cru novo) e foram à IA.
ALTER TABLE virada_log ADD COLUMN IF NOT EXISTS captura_esgotada INTEGER NOT NULL DEFAULT 0;
-- s449: o código liquidado noutra CONTA do mesmo dono e casa, e não nesta. Vai à IA nesta conta
-- (o pré-dedup filtra a conta), e antes ia sem motivo nenhum (a `aplicar` só o pulava).
ALTER TABLE virada_log ADD COLUMN IF NOT EXISTS outra_conta INTEGER NOT NULL DEFAULT 0;
-- s465 (E1.1 do marco zero): as travas de ENTRADA (`app/travas_entrada.py`), que tiram o bloco do
-- texto antes do pré-dedup, da Ficha e da IA. `fora_idade` = D51 (Feca, 22/11/2026: aposta
-- FINALIZADA com mais de 12 meses não entra; aberta entra sempre); `fora_moeda` = Sportsbet.io em moeda sem escala
-- medida. Não entram em `capturadas`.
ALTER TABLE virada_log ADD COLUMN IF NOT EXISTS fora_idade INTEGER NOT NULL DEFAULT 0;
ALTER TABLE virada_log ADD COLUMN IF NOT EXISTS fora_moeda INTEGER NOT NULL DEFAULT 0;
-- E1.3 passo 2 (s465): a aberta ATRASADA (Stake.com: a props com UUID cuja liquidada já chegou
-- com o número). Sai do lote da IA sem gravar linha; está em `capturadas` e nunca em `pela_ficha`.
ALTER TABLE virada_log ADD COLUMN IF NOT EXISTS aberta_atrasada INTEGER NOT NULL DEFAULT 0;

-- D42 (s438): todo voto que a semente RECUSA fica registrado com o motivo e o termo (antes sumia em
-- silêncio), e a perna que a Ficha grava com o texto da casa por falta de par (`origem =
-- 'gravacao'`). Uma linha por (casa, tipo, chave, motivo): `n` = quantas vezes na última rodada
-- da semente (ou, na gravação, o total). É o que o aviso diário ao Feca lê (`dicionario.py`).
-- D42 (s438): o aviso ao Feca pelo TELEGRAM_ALERTA_* (`app/aviso_diario.py`). A linha é RESERVADA
-- antes do envio (`ON CONFLICT DO NOTHING`): no máximo um aviso por `chave` (`diario-AAAA-MM-DD`,
-- `teste-s438`), mesmo com duas réplicas ou reinício. `ok` = o Telegram confirmou a entrega.
CREATE TABLE IF NOT EXISTS aviso_admin (
    chave       TEXT PRIMARY KEY,
    criado_em   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ok          BOOLEAN,
    texto       TEXT
);

CREATE TABLE IF NOT EXISTS semente_recusa (
    casa        TEXT NOT NULL,
    tipo        TEXT NOT NULL,
    chave       TEXT NOT NULL,
    motivo      TEXT NOT NULL,
    termo       TEXT,
    exemplo     TEXT,
    n           INTEGER NOT NULL DEFAULT 0,
    origem      TEXT NOT NULL DEFAULT 'semente',
    primeira_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ultima_em   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (casa, tipo, chave, motivo)
);

-- Uma linha por rodada da semente do dicionário (s412): `gatilho` = diaria (04h de Brasília),
-- extrair (logo depois de um `/extrair` de casa virada que mandou termo novo à IA) ou manual.
-- `novos` = termos que não estavam na semente anterior (os "novos do dia" somam as rodadas).
CREATE TABLE IF NOT EXISTS semente_log (
    id              BIGSERIAL PRIMARY KEY,
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    gatilho         TEXT NOT NULL,
    termos          INTEGER NOT NULL,
    termos_por_casa JSONB NOT NULL DEFAULT '{}',
    contraditos     JSONB NOT NULL DEFAULT '[]',
    novos           JSONB NOT NULL DEFAULT '[]',
    fontes          JSONB NOT NULL DEFAULT '{}'
);

-- s413: o dicionário de DESCRIÇÃO (`app/descricao_ficha.py`). `tipo = 'descricao'`, `termo_casa`
-- = `<esporte da casa> | <mercado normalizado>`, `termo_sharpen` = o valor com as marcas
-- (`{ou} Escanteios {n1}º Tempo`). `descricao_fora` = mercado sem par: a aposta foi para a IA.
-- `revisao` = os votos isolados que a maioria de 90% venceu (P7); `regravadas` = apostas da
-- Ficha do mês corrente cuja descrição a rodada consertou.
ALTER TABLE dicionario_termos DROP CONSTRAINT IF EXISTS dicionario_termos_tipo_check;
ALTER TABLE dicionario_termos ADD CONSTRAINT dicionario_termos_tipo_check
    CHECK (tipo IN ('esporte', 'categoria', 'descricao'));
ALTER TABLE virada_log ADD COLUMN IF NOT EXISTS descricao_fora INTEGER NOT NULL DEFAULT 0;

-- s433: uma linha por `/extrair` (página de Logs). Substitui o histórico do RAIO-X, que vivia
-- no navegador (`sharpen_raiox_hist`) e sumia ao trocar de computador. O `/extrair` grava ao
-- fechar o fluxo; o `/salvar` completa `novas`/`atualizadas`/`alertas` pelo `log_id`.
-- `motivos`, `notas`, `modelo` e `custo_usd` são da parte só do admin: o usuário vê quantas
-- apostas entraram, nunca o caminho de cada uma.
CREATE TABLE IF NOT EXISTS extracao_log (
    id          BIGSERIAL PRIMARY KEY,
    criado_em   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    dono        TEXT NOT NULL,
    casa        TEXT NOT NULL DEFAULT '',
    parceiro    TEXT NOT NULL DEFAULT '',
    total       INTEGER,
    prontas     INTEGER,
    para_ia     INTEGER,
    novas       INTEGER,
    atualizadas INTEGER,
    segundos    REAL NOT NULL DEFAULT 0,
    situacao    TEXT NOT NULL DEFAULT 'ok',
    avisos      JSONB NOT NULL DEFAULT '[]',
    motivos     JSONB NOT NULL DEFAULT '{}',
    notas       TEXT NOT NULL DEFAULT '',
    modelo      TEXT NOT NULL DEFAULT '',
    custo_usd   REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS extracao_log_dono ON extracao_log (dono, criado_em DESC);
ALTER TABLE semente_log ADD COLUMN IF NOT EXISTS revisao JSONB NOT NULL DEFAULT '[]';
ALTER TABLE semente_log ADD COLUMN IF NOT EXISTS regravadas INTEGER NOT NULL DEFAULT 0;

-- s415 (RC34, R29): a regravação da Ficha (`dicionario.regravar_mes`) grava o antes e o depois
-- em `correcoes`, com `origem = 'ficha'`. NULL = correção humana (ou script antigo): é ela que
-- manda sobre a captura, e a regravação automática NÃO conta como edição à mão (senão a próxima
-- correção do Feca não regravaria mais a linha, e a aposta sairia da semente).
ALTER TABLE correcoes ADD COLUMN IF NOT EXISTS origem TEXT;

-- s415 (RC34): o vigia da virada (`virada.vigia_*`, desligado sem `VIGIA_POR_DIA`). Uma
-- amostra das apostas que a Ficha gravou também é lida pela IA, numa chamada à parte, só para
-- comparar o dinheiro (stake, odd, resultado); a IA não grava nada. Uma linha por aposta
-- conferida; `campos` = os que divergem (`linha` = a IA não devolveu linha para o código).
CREATE TABLE IF NOT EXISTS vigia_ficha (
    id          BIGSERIAL PRIMARY KEY,
    criado_em   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    dono        TEXT NOT NULL,
    casa        TEXT NOT NULL,
    codigo      TEXT NOT NULL,
    ficha       JSONB NOT NULL,
    ia          JSONB,
    divergente  BOOLEAN NOT NULL,
    campos      TEXT[] NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS vigia_ficha_casa ON vigia_ficha (casa, criado_em);

-- s439: a chave da API da Kalshi, uma por CONTA (`app/kalshi_rotas.py`). A conta é privada
-- e toda leitura vai assinada com a chave do usuário, então ela precisa morar no servidor.
-- A chave privada entra CIFRADA (Fernet, segredo na env var `KALSHI_CHAVE_CIFRA`, nunca no
-- banco) e nunca volta para a tela: o GET devolve só o começo do `key_id`. Só é aceita
-- chave SÓ LEITURA (`kalshi.conferir_chave`). Excluir a conta apaga a chave junto (CASCADE).
CREATE TABLE IF NOT EXISTS kalshi_chave (
    parceiro_id  INTEGER PRIMARY KEY REFERENCES parceiros(id) ON DELETE CASCADE,
    dono         TEXT NOT NULL,
    key_id       TEXT NOT NULL,
    pem_cifrado  TEXT NOT NULL,
    conferida_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ultimo_sync  TIMESTAMPTZ
);

-- s458 (17/11/2026): o PTAX de Fechamento já lido, por moeda e dia. O firewall do BCB passou a
-- recusar o IP de saída da Railway (`200 text/html` "Request Rejected"), e sem cotação o
-- `/salvar` recusa toda linha em USD/EUR/AUD. Cotação de dia passado nunca muda: o servidor
-- grava cada carga boa aqui e, quando o BCB recusa, lê daqui (`polymarket._ptax_banco_*`).
-- Quem alcança o BCB preenche por fora: `scripts/semear_ptax.py`. Mesma fonte, mesmo número.
CREATE TABLE IF NOT EXISTS cotacao_ptax (
    moeda     TEXT NOT NULL,
    data      DATE NOT NULL,
    venda     NUMERIC NOT NULL,
    gravada_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (moeda, data)
);

-- s459 (auditoria de 17/11, PLANO_CONFIABILIDADE 2.4): o pareamento da extensão e a fila de
-- capturas viviam só na memória do processo, e todo deploy (até 12 por dia) desconectava
-- todo mundo e apagava a fila já confirmada à extensão. A memória virou atalho; isto é a
-- fonte. O token da extensão fica só como hash. A fila sai quando o dashboard confirma.
CREATE TABLE IF NOT EXISTS captura_sessao (
    sessao_id  TEXT PRIMARY KEY,
    codigo     TEXT NOT NULL,
    dono       TEXT NOT NULL,
    casa       TEXT NOT NULL,
    casa_key   TEXT NOT NULL,
    parceiro   TEXT NOT NULL,
    modo       TEXT NOT NULL,
    criado     TIMESTAMPTZ NOT NULL,
    atividade  TIMESTAMPTZ NOT NULL,
    token_hash TEXT,
    conectado  BOOLEAN NOT NULL DEFAULT FALSE,
    versao_ext TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_captura_sessao_token ON captura_sessao (token_hash);
CREATE INDEX IF NOT EXISTS ix_captura_sessao_codigo ON captura_sessao (codigo);
CREATE INDEX IF NOT EXISTS ix_captura_sessao_atividade ON captura_sessao (atividade);
CREATE TABLE IF NOT EXISTS captura_fila (
    id          TEXT PRIMARY KEY,
    sessao_id   TEXT NOT NULL REFERENCES captura_sessao(sessao_id) ON DELETE CASCADE,
    tipo        TEXT NOT NULL,
    media_type  TEXT NOT NULL DEFAULT '',
    data        TEXT NOT NULL,
    recebido    TIMESTAMPTZ NOT NULL,
    entregue_em TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_captura_fila_sessao ON captura_fila (sessao_id, recebido);

-- Ensinar casa nova pelo usuário, F1 (02/12/2026, `app/ensino.py`,
-- docs/PROPOSTA_ENSINAR_CASA.md). `ensina_casa` é o botão do /admin, no molde do
-- `bot_habilitado`: nasce FALSE, conta aprovada não ganha gravação de brinde.
-- `ensino_pacote` guarda o que o usuário gravou na página de apostas da casa. É dado
-- financeiro pessoal (o histórico dele), por isso: tabela que MAIS NADA lê, só o admin
-- baixa, e a linha morre em `apagar_em` (purga preguiçosa no próximo envio).
-- Não confundir com `semente_*`, que é a semente do dicionário da Ficha.
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS ensina_casa BOOLEAN NOT NULL DEFAULT FALSE;
CREATE TABLE IF NOT EXISTS ensino_pacote (
    id           BIGSERIAL PRIMARY KEY,
    criado_em    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    dono         TEXT NOT NULL,
    host         TEXT NOT NULL,
    versao_ext   TEXT NOT NULL DEFAULT '',
    n_capturas   INTEGER NOT NULL,
    n_suspeitas  INTEGER NOT NULL DEFAULT 0,
    payload      JSONB NOT NULL,
    apagar_em    TIMESTAMPTZ NOT NULL
);
"""


def dsn() -> str:
    """DSN do Postgres no formato que o asyncpg aceita (postgres:// → postgresql://).
    Compartilhado com eventos.py, que abre uma conexão DEDICADA fora do pool."""
    return os.environ["DATABASE_URL"].replace("postgres://", "postgresql://", 1)


# ── Teto de espera (s459, auditoria de 17/11, ESCALA A3) ─────────────────────────
# O pool tinha 5 conexões e nenhum prazo em lugar nenhum: `acquire()` esperava para sempre,
# e uma consulta parada num lock (o caso "script de banco rodando à mão") segurava a
# conexão para sempre. Medido: com um lock externo em `parceiros`, o feed de um usuário que
# nem toca a tabela ficou preso > 20 s, e o `/healthz` seguia 200 — nada reiniciava.
# Os tetos aqui não são de desempenho; são para o que TRAVOU virar erro com nome em vez de
# tela girando sem fim. Por isso são largos.
#   · POOL_ACQUIRE_TIMEOUT: quanto uma requisição espera por uma conexão livre.
#   · statement_timeout / lock_timeout: no servidor, por conexão do app. Scripts de banco
#     abrem conexão própria e não herdam nada disto. O `init_db` zera o statement_timeout
#     na transação dele (`SET LOCAL`), porque o backfill do schema pode ser longo.
POOL_ACQUIRE_TIMEOUT = 60.0
POOL_SERVER_SETTINGS = {"statement_timeout": "300s", "lock_timeout": "60s"}


class _PoolComTeto:
    """Invólucro do `asyncpg.Pool` que dá prazo a todo `acquire()` sem prazo explícito.

    O `Pool` tem `__slots__` e não deixa trocar o método na instância; subclassear exige
    repetir o construtor, que muda entre versões do asyncpg. Os atalhos `fetch`/`execute`
    do próprio pool passam por aqui para herdar o mesmo prazo."""

    __slots__ = ("_p",)

    def __init__(self, pool: asyncpg.Pool):
        self._p = pool

    def acquire(self, *, timeout: float | None = None):
        return self._p.acquire(timeout=POOL_ACQUIRE_TIMEOUT if timeout is None else timeout)

    async def execute(self, query, *args, timeout=None):
        async with self.acquire() as c:
            return await c.execute(query, *args, timeout=timeout)

    async def executemany(self, command, args, *, timeout=None):
        async with self.acquire() as c:
            return await c.executemany(command, args, timeout=timeout)

    async def fetch(self, query, *args, timeout=None, record_class=None):
        async with self.acquire() as c:
            return await c.fetch(query, *args, timeout=timeout, record_class=record_class)

    async def fetchrow(self, query, *args, timeout=None, record_class=None):
        async with self.acquire() as c:
            return await c.fetchrow(query, *args, timeout=timeout, record_class=record_class)

    async def fetchval(self, query, *args, column=0, timeout=None):
        async with self.acquire() as c:
            return await c.fetchval(query, *args, column=column, timeout=timeout)

    def __getattr__(self, nome):
        return getattr(self._p, nome)


async def get_pool() -> asyncpg.Pool:
    global _pool
    if _pool is None:
        _pool = _PoolComTeto(await asyncpg.create_pool(
            dsn(),
            min_size=1,
            max_size=5,
            max_inactive_connection_lifetime=60,
            server_settings=POOL_SERVER_SETTINGS,
        ))
    return _pool


# O DDL do startup não pode esperar lock para sempre (s438; a queda de 25/10/2026). Os ~58
# `ALTER TABLE` do SCHEMA_SQL pedem lock EXCLUSIVO mesmo quando a coluna já existe (o
# `IF NOT EXISTS` é conferido depois do lock). Com uma transação longa segurando a tabela
# (um script de banco rodando à mão), o ALTER esperava sem fim e, atrás dele, toda consulta a
# `bilhetes` enfileirava: o Sharpen inteiro parava em "Waiting for application startup".
# Agora cada tentativa desiste do lock em `DDL_LOCK_TIMEOUT`, faz rollback do schema inteiro
# (o SCHEMA_SQL já era atômico: um script só, uma transação) e tenta de novo depois de
# `DDL_PAUSA`. Esgotadas as tentativas, o boot FALHA, e com o healthcheck do `railway.toml`
# o deploy anterior continua no ar em vez de mandar tráfego para um container travado.
# `SET LOCAL`, nunca `SET`: a conexão volta ao pool e não pode levar o timeout para as
# consultas do app.
# Não cobre: o backfill de `parceiros.adquirida_em` (bloco `DO … EXCEPTION WHEN others`)
# ENGOLE o estouro de lock como WARNING e segue; ele roda de novo no próximo boot.
DDL_LOCK_TIMEOUT = "5s"
DDL_TENTATIVAS = 6
DDL_PAUSA = 10.0


async def init_db() -> None:
    import asyncio
    import logging
    pool = await get_pool()
    for tentativa in range(1, DDL_TENTATIVAS + 1):
        try:
            async with pool.acquire() as conn:
                async with conn.transaction():
                    await conn.execute(f"SET LOCAL lock_timeout = '{DDL_LOCK_TIMEOUT}'")
                    # O teto de 300 s das conexões do app (s459) não vale para o schema:
                    # o backfill dele cresce com a base e não pode derrubar o boot.
                    await conn.execute("SET LOCAL statement_timeout = 0")
                    await conn.execute(SCHEMA_SQL)
            return
        except asyncpg.exceptions.LockNotAvailableError:
            if tentativa >= DDL_TENTATIVAS:
                logging.getLogger("scanner").error(
                    "init_db: lock do schema não saiu em %d tentativas; o boot falha e o "
                    "deploy anterior segue no ar", DDL_TENTATIVAS)
                raise
            logging.getLogger("scanner").warning(
                "init_db: tabela travada por outra transação (tentativa %d de %d); "
                "nova tentativa em %.0f s", tentativa, DDL_TENTATIVAS, DDL_PAUSA)
            await asyncio.sleep(DDL_PAUSA)


async def seed_usuarios() -> None:
    """Seed idempotente da tabela `usuarios` a partir dos dicts de auth.

    Fase 1 / Deploy A do PLANO_MULTIUSUARIO_2026: popula a tabela com os
    usuários atuais SEM mudar comportamento — o auth continua lendo os dicts.
    ON CONFLICT DO NOTHING: o que já está no banco nunca é sobrescrito (rodar
    a cada boot é seguro; senha trocada via env continua valendo porque quem
    autentica nesta fase são os dicts, não a tabela).
    """
    from auth import linhas_seed_usuarios  # import local: evita acoplar database→auth no import

    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.executemany(
            """
            INSERT INTO usuarios (username, senha_hash, status, role, parent_owner, planilha_url)
            VALUES ($1, $2, $3, $4, $5, $6)
            ON CONFLICT (username) DO NOTHING
            """,
            linhas_seed_usuarios(),
        )


async def criar_usuario(username: str, email: str, senha_hash: str) -> str | None:
    """Cria um cadastro PENDENTE (Fase 2 — "aberto com aprovação").

    Retorna None se criou, ou o motivo do conflito ('usuario' | 'email').
    A checagem é case-insensitive de propósito: 'feca' e 'Feca' seriam DONOS
    diferentes no resto do sistema (a coluna `dono` é texto), então grafia
    gêmea de um username existente precisa ser barrada aqui, na porta.
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        conflito = await conn.fetchrow(
            """
            SELECT
                EXISTS (SELECT 1 FROM usuarios WHERE lower(username) = lower($1)) AS u,
                EXISTS (SELECT 1 FROM usuarios WHERE lower(email)    = lower($2)) AS e
            """,
            username, email,
        )
        if conflito["u"]:
            return "usuario"
        if conflito["e"]:
            return "email"
        try:
            await conn.execute(
                """
                INSERT INTO usuarios (username, senha_hash, email, status, role)
                VALUES ($1, $2, $3, 'pendente', 'user')
                """,
                username, senha_hash, email,
            )
        except asyncpg.UniqueViolationError:
            return "usuario"  # corrida entre o SELECT e o INSERT: perde educadamente
    return None


async def atualizar_senha_usuario(username: str, senha_hash: str) -> bool:
    """Grava o hash novo da senha. True se o usuário existia.

    O chamador é obrigado a recarregar o cache de auth logo em seguida — e não
    só pelo login: desde a s275 a impressão do `senha_hash` entra no cookie, e
    é o cache que `ler_token` consulta. Sem a recarga, o usuário troca a senha
    e a sessão dele (a nova, recém-emitida) é recusada até o refresher rodar.
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        r = await conn.execute(
            "UPDATE usuarios SET senha_hash = $2, atualizado_em = NOW() WHERE username = $1",
            username, senha_hash,
        )
    return r.endswith(" 1")


async def atualizar_email_usuario(username: str, email: str) -> str | None:
    """Define/troca o e-mail da conta. None se gravou, 'email' se já é de outro.

    Existe para as contas anteriores ao autosserviço (13 das 24 na s275, todas
    com `email` NULL): sem e-mail elas não têm como recuperar senha sozinhas e
    dependem do admin para sempre. Mesma checagem case-insensitive do cadastro
    — `Fulano@x.com` e `fulano@x.com` são a mesma caixa postal, e a UNIQUE do
    Postgres, que é sensível a caixa, não barraria a segunda.
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        dono = await conn.fetchval(
            "SELECT username FROM usuarios WHERE lower(email) = lower($1)", email
        )
        if dono is not None and dono != username:
            return "email"
        try:
            await conn.execute(
                "UPDATE usuarios SET email = $2, atualizado_em = NOW() WHERE username = $1",
                username, email,
            )
        except asyncpg.UniqueViolationError:
            return "email"  # corrida entre o SELECT e o UPDATE: perde educadamente
    return None


async def get_poly_wallet(username: str) -> str:
    """Carteira do Polymarket do dono. Vazio = nunca informada.

    Antes isto vivia no `localStorage` (`poly-wallet`) e por isso não atravessava
    máquina nenhuma. Regra do Feca (s366): nada que o usuário digite repousa no
    navegador. Ver o ALTER em cima desta tabela."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        v = await conn.fetchval(
            "SELECT poly_wallet FROM usuarios WHERE username = $1", username)
    return (v or "").strip()


async def salvar_poly_wallet(username: str, wallet: str) -> None:
    """Grava (ou apaga, com string vazia) a carteira do dono. Endereço vazio vira
    NULL em vez de '': a coluna passa a significar "não informada" em um valor só,
    e não em dois que todo leitor precisaria conhecer."""
    w = (wallet or "").strip() or None
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE usuarios SET poly_wallet = $2, atualizado_em = NOW() WHERE username = $1",
            username, w)


async def listar_usuarios() -> list[dict]:
    """Lista para o painel /admin — pendentes primeiro, depois mais recentes.
    NUNCA devolve senha_hash (hash não sai do banco nem para admin)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        linhas = await conn.fetch(
            """
            SELECT username, email, status, role, parent_owner,
                   COALESCE(planilha_url, '') <> '' AS planilha_viva,
                   bot_habilitado, ensina_casa, criado_em
            FROM usuarios
            ORDER BY (status = 'pendente') DESC, criado_em DESC
            """
        )
    return [dict(l) for l in linhas]


async def definir_status_usuario(username: str, status: str) -> bool:
    """Aprovar ('ativo') / suspender ('suspenso') / voltar a 'pendente'.
    True se o usuário existia. O chamador recarrega o cache de auth."""
    if status not in ("ativo", "pendente", "suspenso"):
        raise ValueError(f"status inválido: {status!r}")
    pool = await get_pool()
    async with pool.acquire() as conn:
        r = await conn.execute(
            "UPDATE usuarios SET status = $2, atualizado_em = NOW() WHERE username = $1",
            username, status,
        )
    return r.endswith(" 1")  # asyncpg devolve 'UPDATE 1' / 'UPDATE 0'


# Campos de vínculo social permitidos (Fase 3). Whitelist: o nome do campo entra
# na SQL por f-string, então NUNCA pode vir de entrada do usuário sem passar aqui.
_CAMPOS_SOCIAIS = ("google_sub", "telegram_id", "email")


async def buscar_usuario_social(campo: str, valor: str) -> dict | None:
    """Acha o usuário dono deste vínculo social (ou deste e-mail). None = não há."""
    if campo not in _CAMPOS_SOCIAIS:
        raise ValueError(f"campo social inválido: {campo!r}")
    comparacao = "lower(email) = lower($1)" if campo == "email" else f"{campo} = $1"
    pool = await get_pool()
    async with pool.acquire() as conn:
        linha = await conn.fetchrow(
            f"SELECT username, status, role FROM usuarios WHERE {comparacao}", valor
        )
    return dict(linha) if linha else None


async def vincular_social(username: str, campo: str, valor: str, email: str | None = None) -> None:
    """Grava o vínculo social num usuário existente (1º login Google/Telegram de
    uma conta que já existia). O e-mail só preenche se estava vazio — nunca
    sobrescreve um e-mail já cadastrado."""
    if campo not in ("google_sub", "telegram_id"):
        raise ValueError(f"campo social inválido: {campo!r}")
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            f"""
            UPDATE usuarios
            SET {campo} = $2, email = COALESCE(email, $3), atualizado_em = NOW()
            WHERE username = $1
            """,
            username, valor, email,
        )


async def usernames_em_uso() -> set[str]:
    """Usernames existentes em lowercase — base da derivação de username social
    (colisão case-insensitive é colisão; ver criar_usuario)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        linhas = await conn.fetch("SELECT lower(username) AS u FROM usuarios")
    return {l["u"] for l in linhas}


async def criar_usuario_social(
    username: str,
    email: str | None,
    *,
    google_sub: str | None = None,
    telegram_id: str | None = None,
    nome: str | None = None,
) -> None:
    """Cria a conta PENDENTE de quem chegou via Google/Telegram (sem senha local:
    senha_hash NULL). Mesmo funil de aprovação do /signup."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO usuarios (username, email, nome, status, role, google_sub, telegram_id)
            VALUES ($1, $2, $3, 'pendente', 'user', $4, $5)
            """,
            username, email, nome, google_sub, telegram_id,
        )


async def carregar_usuarios() -> list[dict]:
    """Lê a tabela `usuarios` no formato do `auth._usuarios_cache` (Deploy B).

    Devolve a lista crua; quem troca o cache é `auth.atualizar_cache_usuarios`
    (que ignora lista vazia — fail-safe contra leitura quebrada).
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        linhas = await conn.fetch(
            """
            SELECT username, senha_hash, email, status, role, parent_owner,
                   planilha_url, bot_habilitado
            FROM usuarios
            """
        )
    return [dict(l) for l in linhas]


async def definir_bot_habilitado(username: str, habilitado: bool) -> bool:
    """Liga/desliga o planilhamento pelo bot de tipster nesta base (s273).

    É a autorização do token de serviço: sem este flag, o token não escreve nada
    no dono, mesmo válido. True se o usuário existia; o chamador recarrega o
    cache de auth (o flag é lido de lá a cada request)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        r = await conn.execute(
            "UPDATE usuarios SET bot_habilitado = $2, atualizado_em = NOW() "
            "WHERE username = $1",
            username, habilitado,
        )
    return r.endswith(" 1")
