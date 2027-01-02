# BACKLOG — o que está aberto no Sharpen / Planilhador

> **Este arquivo responde UMA pergunta: o que está aberto e o que vem a seguir.**
> Estado atual do projeto → [`STATUS.md`](STATUS.md).
> Regras vinculantes → [`CLAUDE.md`](CLAUDE.md).
> O que aconteceu → [`docs/HISTORICO.md`](docs/HISTORICO.md).
>
> Criado em **2026-09-06** pela faxina de documentação
> ([`docs/FAXINA_PROPOSTA.md`](docs/FAXINA_PROPOSTA.md), Lote F). Até aqui o backlog vivia
> espalhado por **quatro** arquivos que se contradiziam — e três deles descreviam o projeto
> entre 30/06 e 19/07. A varredura da s261 já tinha registrado o custo disso: *"a primeira
> pendência que eu fui atacar já estava feita desde 26/07"*.

---

## Como ler este arquivo

**As marcas são as da varredura da s261** (`STATUS §5`), mantidas de propósito porque elas
separam o que foi provado do que foi suposto:

| Marca | Significa |
|---|---|
| **VIVA** | confirmada no código, com arquivo:linha conferido, na data indicada |
| **NÃO-MEDIDA** | plausível, mas ninguém provou (falta banco, amostra ou reprodução) |
| **HUMANA** | depende de ação fora do repo (Feca, Railway, Telegram, extensão) |

**Duas lições da varredura da s261, que continuam valendo:**

1. **Referência de linha apodrece.** O código anda, o backlog não. `app.js:1183`,
   `content.js:911` e `main.py:2354` já apontavam para linha errada. Referência aqui é
   **pista, nunca endereço** — confirme por `grep` do símbolo antes de agir.
2. **A ausência de marca não é "vivo".** Item sem varredura é item **não verificado**, e
   descobrir isso no meio da execução custa meia sessão.

**Regra de higiene:** item fechado sai daqui na mesma sessão em que fecha. Se virou regra,
vai para o lugar canônico (`MASTER_*` / `CASA_*` / `CLAUDE.md`); se virou história, vai para
o `docs/HISTORICO.md`. Este arquivo só guarda o que está **aberto**.

**Gate:** `python tools/check_docs.py` (invariante #10 do `CLAUDE.md`).

---

## 1. Bloqueado por ação humana

> Não há o que codar. Falta alguém clicar, colar uma variável, criar um grupo ou mandar um
> print. São os itens que ficam parados mais tempo justamente por isso.

*(bloco herdado do `STATUS §5`, verbatim — a varredura de 10/08, s261.)*

### 1.0 Auditoria de riscos de 13/12/2026 (s479): a ordem de correção. **VIVA, medida**

Repo `flrcarvalho/sharpen` é **PUBLIC** (`gh repo view`, 13/12). Tudo abaixo foi medido nesse
dia; nada foi alterado em produção. Ordem = risco, o mais alto primeiro.

1. **Hash bcrypt VIVO da senha do `Lava` está no repo público.** Varredura das 1.872 revisões
   cruzando cada variável do Railway (`extrator` e `Postgres`) com o histórico, sem imprimir
   valor: **só `SENHA_LAVA_HASH` aparece (5 vezes)**, desde `1247714` (29/06), e segue no HEAD
   em `docs/historico/HISTORICO_s061-s149.md`. É o mesmo hash da linha `Lava` (ativo) na
   tabela `usuarios`, ou seja, **autentica hoje**. Custo `$2b$12`: senha forte resiste,
   senha de dicionário cai offline. Nenhum outro segredo vivo no histórico (DATABASE_URL,
   senha do Postgres, ANTHROPIC, SESSION_SECRET, tokens de Telegram e bot: 0 ocorrências);
   `.env` nunca foi commitado; os demais achados são placeholder ou valor falso de teste.
   **Decisão do Feca (13/12/2026): não trocar a senha; SUSPENDER a conta.** Cenário: o Lava
   não grava nada no Sharpen desde 29/09/2026 (última escrita em `caixa_mov`/`bilhetes`;
   não há registro de login) e é operador do Feca (`parent_owner='Feca'`), então o que
   ele grava entra no painel consolidado do Feca. Feito em 14/12 01:20 UTC com o mesmo
   `UPDATE` de `definir_status_usuario` (`status='suspenso'`); a semente é `ON CONFLICT DO
   NOTHING` e não reativa no boot. A base dele segue visível ao Feca. **Se ele pedir para
   voltar, troque a senha ANTES de reativar** (`/admin/usuarios/Lava/aprovar`): o hash
   público continua no histórico do repo e volta a valer junto com a conta.
2. **Senha do Postgres sem rotação registrada, com proxy TCP público ligado** (→ §1.1).
3. Deploy que cai no healthcheck: **aviso no ar na s485** (28/12); resta a causa (→ §4.0f-b).
4. **CI: o commit que sobe a versão da extensão pula todos os gates** (→ §4.0f).
5. PTAX: **fechado na s485** (alarme de 3 dias úteis no `app/aviso_diario.py`).

**Retomada do item 2:** pelo runbook, com o banco livre. **Antes, falta confirmar que nenhum dos outros 9
projetos da Railway usa este Postgres** (a leitura das variáveis deles foi barrada pela verificação de
permissões).

### Bloqueado por ação humana (não é bilhete)

- **Ficha (s411): conferir a 1ª captura de cada casa VIRADA.** Em 12/10 ~19h40 UTC viraram
  MyStake, DEX, Bet Panda, Duel, Shuffle, Vavada, BetMartini e Megapari
  (`FICHA_CASAS_VIRADAS`, critério novo do Feca, `03_REGUA_NUMEROS §4`). Na 1ª captura de cada
  uma, conferir no banco: `ficha_virada` (decisão por código), `virada_log` (capturadas, pela
  Ficha, à IA, espera) e `medicoes/medir_virada_custo.py` (antes × depois); aposta nova com
  `origem='ficha'`; recusada e termo fora do dicionário pela IA. **Desde 10/12 (s475) as 41 casas
  de `CASAS_COM_FICHA` estão viradas, sem esperar cru** (gate `tools/audit_ficha_railway.py`).
  Sem cru medido ainda: PariPesa, 1xBit, Kikobet e Superscore; quando o cru chegar, rodar a
  medição Ficha × IA (`/sharpenup-casa` Fase 6b §4) e explicar toda divergência de dinheiro.
- **Ficha (s413): 1win, blocos C e D, e o que a amostra não cobriu.** Captura no ar na
  SharpenUp 0.7.53 (família `tp`, cru desde o 1º dia, sem adaptador). Falta, nesta ordem: (1) o
  Feca atualizar para a 0.7.53 e capturar a 1win com F5 na aba (a 1ª captura pela extensão
  instalada); (2) ~~adaptador `tp`~~ feito em 13/10 (`app/adaptadores/tp.py`, 8 mutações
  detectadas, as 5 fixtures viram Ficha aceita); `FICHA_SOMBRA_CASAS` + 1WIN; depois da 1ª
  captura, `scripts/reprocessar_ficha_cru.py --casa 1WIN --aplicar` e conferir que todo cru tem
  Ficha (recusa com motivo); (3) backtest, dicionário e virada (D22): só com o histórico
  capturado, porque o backtest compara contra o banco e hoje a 1win tem 0 cru e 0 bilhete. **Não validado:** status 4 (cashout? hoje sobe a conferir; 2 = ganha
  e 3 = anulada medidos na s419, com a ganha de perna anulada), simples, sistema, bônus, freebet, polybet, e outros espelhos da 1win (registrados `1win.io` e,
  desde a 0.7.54 de 14/10, `1win.com`, que fala com o mesmo gateway; espelho fora da lista é
  barrado pelo popup como "outra casa" e precisa entrar no manifest, no `CASA_HOSTS` do popup e
  no `_HOSTS_POR_CASA`). `casas/CASA_1WIN.md §5`.
- **Ficha (s417): para o consultor e o Feca.** (1) `semente_log.revisao`: 36 termos de descrição
  decididos pela mais votada (7 por empate exato: olhar primeiro), lista em
  `medicoes/medir_d29_contradicoes.py`. A olhar: Betrebels `1st half - total bookings` (Cartões ×
  Gols), 1win `total. {n} parte`, DEX `escanteios. vencedor` (`{ent}` × `VFL {ent}`). (2) **Vigia
  (D28): ligado em 14/10/2026 por 2 semanas; em 27/10, voltar a falar dele.** Duel e BetMartini já
  deram `linha` (a IA do vigia não devolveu a aposta): olhar junto. (3) D31: `empate devolve aposta`
  (Vavada, Betrebels) entrou como gêmeo do `empate anula` = DNB; confirmar. (4) `alerta_moeda` não
  tem tela: hoje só o aviso do `/salvar` e o log. (5) Leitor (parecer 020): no print (sem gabarito de
  códigos) ele só confere a forma, porque ali não há repescagem e a linha recusada seria aposta
  perdida; e o `/salvar` aceita odd e stake vazias (bot, s318). Também do Feca: a ordem dos nomes
  (`Leclerc, Charles`; a Ficha fica com o cru).
- **Ficha (s412): conferência da etapa 1.** O consultor confere no banco com o `virada_log` (colunas
  de motivo) e o `medicoes/medir_virada_custo.py`. O N3 já aconteceu em produção (s415: virada_log
  25 e 28, 7 códigos do Gabriel com texto mudado e cru anterior; a IA leu os 7). Recarregar a extensão
  não o provoca: cada captura reinjeta o `content.js` e o inject. Para provocar de propósito:
  `CRU_CAPTURA_DESLIGADA=1` por alguns minutos (a rota responde 503 e a extensão reenvia depois).
- **Ficha (s412): etapa 2, Master (D25), espera a liberação do Feca.** Críquete e Boxe no
  `MASTER_ESPORTES`; Defesas e Laterais no `MASTER_APOSTAS`; Dupla (2) / Tripla (3) / Múltipla (4+)
  no Master, na IA, na Ficha e no `contrato_texto.py`; grafias na §4 (Fórmula 1 = F1, Badmilton/
  Badmington = Badminton, Beisebol = Baseball, Esoccer = eSoccer), só daqui para frente; a semente
  conta só votos posteriores à mudança para os termos afetados; `/propagar-categoria` e
  `/audit-casas`; registrar a hora do deploy (o cache do prompt é reescrito uma vez por casa).
  Especiais e Aumentadas ficam fora (marca separada da categoria, em discussão).
- **Ficha (s411): o dicionário aprende uma vez por dia** (`dicionario.diario`, 07h UTC) e, desde a
  s412, logo depois do `/extrair` que mandou termo novo à IA (`semente_log`). Falta a fila
  `termos_pendentes` com a classificação em lote (`04_DICIONARIO §4`). Hoje, cobertura
  in-sample: MyStake 144/146, Shuffle 78/80, Megapari 18/19, Duel 66/70, Bet Panda 149/168,
  DEX 52/60, BetMartini 79/97, Vavada 40/57 (a Altenar numera esporte que só apareceu em
  múltipla mista: `sportTypeId 13/19/34/40` sem par).
- **Ficha (s411): a IA erra a regra do `Múltiplos`, a Ficha não (medido, 12/10).** Na régua, a IA
  gravou `Futebol` em múltipla de 3 jogos de futebol (MyStake 307597971 e mais 6), `Múltiplos` em
  dupla de 2 jogos de futebol (DEX fab8990b e mais 2) e `Futebol`/`Tênis` em dupla de esportes
  misturados (BetMartini 5505421133, Shuffle CfxToF6T). A Ficha segue o `MASTER_ESPORTES §2`.
  Nas casas viradas a aposta nova sai certa; a liquidada não é reescrita (D10). Corrigir o
  histórico é decisão do Feca. Nota: na aberta da IA que passa para a Ficha, o UPSERT mantém
  esporte, categoria e descrição de quem criou a linha (só `sync` os troca).
- **Ficha (s411): `03_REGUA §5` (régua por uma semana depois da virada) não foi construída.** Hoje
  a IA continua lendo a aposta ABERTA e tudo que a Ficha não grava; a régua sobre o cru
  (`medir_backtest_virada.py`) roda quando chamada. Falta a amostra automática.
- **Texto da Altenar escreve SISTEMA como `Múltipla` (s409, medido).** `_tipoVB`
  (`extensor/content.js`) olha só a quantidade de pernas; `type` 2 e `combLength` não vão para o
  texto. A IA grava sistema 2 de 3 como múltipla, sem a coluna `sistema` (BetMartini 5501503684,
  Vavada 5504107339, Betrebels 5499580342; P/L certo nos três, que perderam). Conserto é
  atualização da extensão: decisão do Feca. A Ficha sabe que é sistema (odd = média das linhas),
  e desde a s411 a virada preenche a 12ª coluna (`sistema`, `3x Duplas`) a partir da Ficha.
  Continua sem a coluna o sistema Altenar que vai pela IA (termo fora do dicionário, D10).

- ~~Login `ZoraEsports` 401~~ **RESOLVIDO na própria s238** — mas a lição fica: **conta nova deployada ANTES da env var de senha nasce com hash vazio na tabela `usuarios`, e o seed (`ON CONFLICT DO NOTHING`) nunca conserta** — colar a env var depois não basta (desde o Deploy B da s233 quem autentica é a TABELA via cache; a docstring do seed ainda descreve a Fase 1). Medido: `length(senha_hash)=0` na linha. Fix: UPDATE manual do hash (o Feca rodou o script via `!`; o classificador do Claude Code barra mexida direta em credencial de produção) → login 200 na primeira tentativa. **Ordem certa daqui em diante: env var no Railway PRIMEIRO, push da conta depois.**
- **Env vars de senha no Railway (s216, s218, s220) — estado NÃO instrumentado.** `SENHA_LAVAPESSOAL_HASH` **está no ar e o Lava entra** (confirmado pelo Feca em 31/07, s222). `SENHA_WILLIAMOLIVEIRA_HASH` e `SENHA_VINICIUSOLIVEIRA_HASH`: **não confirmadas** — podem já ter sido coladas; ninguém atualiza esta linha quando a ação acontece fora do repo.
- **Login por Telegram: o botão saiu da tela, a causa raiz continua aberta (s324). HUMANA + NÃO-MEDIDA.** O relato foi de uso: aperta e nada acontece. O `Entrar com Telegram` foi retirado do `/login`; o backend segue inteiro (`/auth/telegram/*`, `/auth/metodos`, `tests/test_login_social.py`). **Ninguém mediu por que o clique morre.** Suspeito principal: o `/setdomain` do BotFather nunca apontou para `www.sharpen.bet`, e o `oauth.telegram.org` recusa domínio não registrado sem sair do lugar. **Como medir, sem tocar em código:** abrir `/auth/telegram/ir` com o console aberto e ler o que o `oauth.telegram.org` responde. Se for isso, o conserto é no BotFather, fora do repo. Para devolver o botão: repor o `<a id="btn-telegram">` no `login.html`, voltar `temSocial` a olhar `m.telegram` e apagar `test_botao_telegram_esta_fora_da_tela` (o próprio teste diz isso).
  > ⚠️ **Esta linha é uma pendência declarada, não uma medição.** Não afirme a partir dela que um login está quebrado — foi exatamente o erro cometido na s222. Para saber de verdade: `POST /login` devolvendo **200** = hash certo; **401** = ausente ou diferente (429 é rate-limit, 500 é erro do app). Sem esse teste ou a palavra do Feca, escreva "não confirmado".

  Procedimento, se algum dia faltar mesmo: os hashes **não entram no git** — se perdidos, gerar de novo com bcrypt e colar na caixa de Variables do Railway (literal, 60 caracteres, sem espaço nas pontas; o `$` do `$2b$12$…` chega mutilado por qualquer shell que interpole variável).
- **`LavaPessoal`: 30 apostas com stake 0** (s222) — importadas, mas **invisíveis no dashboard** (`dashboard_rows` corta `stake <= 0`). 23 delas têm resultado. Aparecem na grade da **Extração** (`list_bilhetes` não filtra), então a correção é humana: preencher a stake lá e elas entram no P/L. Todas do tipster `Peixe`, abr–jul.
- **`LavaPessoal`: duas contas pré-existentes vazias** (s222) — `Bet365 | monster@2025 [Richard]` e `Betano | karlmarxrosa@aurainteligente.com [221193Cy*]`, criadas em 30/07, arquivadas, **zero** bilhetes. Não vieram do import e não foram tocadas. Se forem lixo de teste, apagar pelo botão Excluir do Painel de Contas (s219).

*(movidos da §2 em 06/09 — mesma marca HUMANA, texto intacto.)*

- **PassaTips VIP — o bot está pronto e PARADO num passo humano (s273). HUMANA.** Falta
  `PT_APOIO_ID`: **a Bot API do Telegram não cria grupo** (só cliente MTProto), então o
  apoio tem de ser criado à mão — Feca + `@passapano` (id `8290339271`) + `@sharpenbetbot`
  como **admin** (apagar mensagens e fixar). Falta também `SHARPEN_SENHA_PT` no Railway.
  O destino já está conferido por `getChat` (`-1003907895270`, `type: channel`) e o bot já
  é admin lá com `can_post_messages`/`can_edit_messages`. O tenant é **inerte** sem
  `PT_APOIO_ID`, então o código já em produção não faz nada até isso existir. **A 1ª
  captura ao vivo tem duas leituras críticas:** o bilhete tem de sair com o **esporte
  certo** (o padrão novo põe na 1ª linha) e a **casa vinda do host do link** — é o que a
  correção do `embutirLinks` destravou, e nenhum lote real atravessou a ponte ainda.
  Contador semeado em `data/passatips/contador.json` = **258**; a próxima do canal é a
  **#259**.
- **PassaTips — 3 passos humanos para fechar o buraco do #259 (s276). HUMANA.** O
  `/contador 271` já foi feito (18/08 09:33), então daqui para frente está limpo. Falta:
  **(1)** o tipster **repostar a aposta de hoje** no apoio (`Futebol` / `Over 3.5 gols -
  @2,25 (1,00u)` / link Betnacional) — ela virá como **#272**, porque hoje ela **não está
  na base**: o bot salvou às 09:20 sobre a linha importada `PT202608-259` e foi absorvida;
  **(2)** `/anular #259` para desarmar o painel antigo — ⚠️ isso **apaga** a linha
  `Under 1.5 cartões Elche` (17/08, id 186709), porque o bot guardou o id dela por engano;
  **(3)** reimportar a planilha, que recria essa linha exata. **Ordem importa: (1) antes de
  (2).** Enquanto o painel do #259 estiver armado, um clique ✅ vira o `L` do dia 17 em `W`
  (`resultado` não é congelado).
- **Zora — falta `/ressincronizar` (s276). HUMANA.** Só Chutes (62/62) e Rei do Criquete
  (65/67, 114 linhas repostas) já foram. A Zora é o único tenant que não passou; ela tem 17
  bilhetes e a última escrita é de 02/08, então provavelmente não há nada a repor — mas isso
  é dedução, não medição.
- **As 3 senhas de tipster no Railway podem sair (s276). HUMANA.** `SHARPEN_SENHA`,
  `SHARPEN_SENHA_ZORA` e `SHARPEN_SENHA_RC` só servem de fallback agora. Com os quatro
  botões ligados no `/admin`, apagá-las fecha a porta velha. Confirmar antes no log do boot:
  cada tenant loga `[sharpen:<user>] token de serviço`.
- **Bot Sharpen no Railway (s251) — falta o smoke test de ponta a ponta, que é do Feca.** O serviço está no ar e verificado por fora (contador conferido de volta do volume, `login ok` nas duas contas, fila do Telegram drenando), mas **nada passou pelo Telegram ainda** — eu não tenho acesso ao app. Fazer: mandar `/status` no apoio do Só Chutes; se responder com os bilhetes do mês, o caminho todo fechou. Sobraram dois diretórios aninhados de uma tentativa de upload (inofensivos, o `storage.js` não os lê), e **o CLI recusa deleção pedida por agente** — rodar `railway volume files delete --volume sharpen-bot-volume /sochutes/sochutes` e o mesmo para `/zora/zora`. **Solto (segurança):** o `SHARPEN_SENHA` do `SoChutes` tem **4 caracteres** numa conta de produção exposta na internet; trocar é `.env` → `scripts\exportar_env_railway.ps1` → `railway redeploy`. Detalhes de operação vivem no `README.md` do repo do bot, não aqui.

### 1.1 Rotação da senha do Postgres — `AUDITORIA_2026 #1`. HUMANA.

Runbook pronto e sem segredo nenhum dentro:
[`docs/runbook-rotacao-postgres.md`](docs/runbook-rotacao-postgres.md). Causa ~30-60s de
blip no app durante o redeploy; fazer em horário de baixo uso. As variáveis de conexão no
Railway são **literais** (não referências `${{}}`), então cada uma precisa ser atualizada à
mão.

**Estado em 13/12 (s479): NÃO feita.** O motivo original era a URL do banco ter passado pelo
chat em junho (`HISTORICO_s014-s062_estado`, `HISTORICO_s061-s149`), e não há registro de
rotação em lugar nenhum desde então. A senha atual de produção **não está no git** (conferido
nas 1.872 revisões) e é a mesma do `.env` local. Não dá para provar se é a de junho: as
transcrições daquela época já foram podadas. **O proxy TCP público do Postgres segue ligado**,
então o banco responde na internet só com essa senha. Proposta: rodar o runbook num horário
calmo, **sem nenhum push nem script de banco durante** (ver §4.0f-b), e atualizar o `.env`
local junto. Precisa do OK do Feca.

### 1.4 A validação ao vivo da adoção do código (s338). **VIVA — o reparo já foi APLICADO**

A regra, a barreira e o reparo estão no ar. **Feito em 09/09/2026:** a migração marcou as
**55** linhas de Blaze como `codigo_ocr`, e o reparo (autorizado pelo Feca) moveu **4**
linhas para `lixeira_bilhetes` — o grupo do Susanto na conta do Jonathan, que eram
**R$ 679,62 de lucro que nunca existiu**. Sobrou uma linha por bilhete e o ensaio agora
devolve `0 grupo(s) duplicado(s)`. germano (20 linhas com código torto) e Jaao26 (1) não
tinham duplicata: leram cada bilhete uma vez só.

**Falta a validação ao vivo, que só o operador faz:** rodar a captura da Blaze numa dessas
contas e conferir que a linha é **ADOTADA** (mesma linha física, código passa a ter 19
dígitos, `codigo_ocr` vira FALSE), em vez de nascer outra. É a única parte que o harness de
DB não alcança.

> A conferência é uma consulta: `select id, codigo_bilhete, codigo_ocr from bilhetes where
> dono='Jonathan' and casa='Blaze' and descricao ilike '%Susanto%'`. Continuar sendo
> `#212907` é o sinal de que a B' funcionou.

### 1.5 Casa nova na captura herda a dívida de código por print (s338). **VIVA, não medida**

O backfill de `codigo_ocr` cobriu **só a Blaze**, e por prova de DATA (a captura não existia
antes de 09/09 19:24). Toda outra casa que já era planilhada por print antes de ganhar
captura tem a mesma dívida, e ninguém a mediu: a pista barata é o **comprimento do código
variando entre linhas da MESMA casa**, que id de casa não faz.

Não dá para backfillar por palpite de formato: `_CASAS_MARCADOR_CODIGO` documenta o formato
de algumas casas em comentário, não em código, e errar aqui marca como suspeito um código
que está certo.

### 1.6 ~~O `CLAUDE.md` ESTOUROU o teto~~ **RESOLVIDO na s358 — gate verde**

Ficou aberto da s339 à s358, e nesse intervalo o arquivo foi de 65,4 KB a **72,8 KB**:
toda sessão que registrava regra nova somava, porque a saída conhecida ("mover caso para o
`CASOS.md`") já estava esgotada — a s339 mediu e registrou aqui que **não havia mais
duplicação para mover**, e concluiu que fechar o teto significaria "decidir qual regra sai".

**A medição estava certa e a conclusão não.** Havia uma terceira saída, que ninguém tinha
olhado: o arquivo guardava **PROCEDIMENTO** junto com regra. Texto que se lê **ao fazer**
(como diagnosticar um login que falha, como avisar os testers, como ligar o bot de um
tipster) não precisa estar na bíblia que se obedece **ao escrever código** — e o próprio
`CLAUDE.md` já apontava para `UI_REFERENCE`, `SHELL_SPEC` e os `MASTER_*`, então o padrão
existia.

Saíram inteiras, com ponteiro e sem cortar uma linha:
[`docs/RUNBOOK_CONTAS_E_ACESSO.md`](docs/RUNBOOK_CONTAS_E_ACESSO.md) (6,2 KB) e
[`docs/RUNBOOK_AVISO_TESTERS.md`](docs/RUNBOOK_AVISO_TESTERS.md) (3,2 KB). Com mais 0,5 KB
de caso movido para o `CASOS.md`, o arquivo fechou em **64,3 KB**.

> **A lição, e ela vale para o próximo teto:** "não há mais nada para mover" costuma
> significar "não há mais nada do TIPO que eu estava movendo". A pergunta que destravou não
> foi *o que corto?*, foi *o que aqui não é regra?*. Está escrita no invariante #10.

### 1.8 Sobraram 21 linhas ARQUIVADAS datadas no futuro pela folga (s339). **VIVA, medida**

O reparo da s339 (`scripts/corrigir_data_folga_s339.py`) filtra `archived = FALSE`, e o
escopo aprovado pelo Feca foi só o `Ctrl Alt Green`. Contando as arquivadas, **21 linhas já
resolvidas continuam com data posterior a hoje** — todas Bet365, de outros tipsters
(Coxadoido 15+2, Fatuch 6, Perereca Tips NFL 6, Aumentadinhas 3+1, MarcoF1 2, DartsVader 1
e outras). Nenhuma é do Ctrl Alt Green: as 8 dele estavam todas não arquivadas.

**Só as resolvidas contam.** Havia 43 arquivadas com data no futuro, mas 22 delas estão
ABERTAS, e aposta aberta em evento de amanhã tem data futura por direito. Resolvida com
evento no futuro é que é impossível.

O script já resolve: falta decidir o escopo. Ele exige `--dono` + `--tipster` de propósito
(ou `--tudo` por escrito), e roda em ensaio por padrão. **Decisão do Feca.**

> Isto é o retrato de HOJE, não o histórico. O piso de 188 linhas medido na s339 é maior e
> não é reparável por aqui: sem o kickoff no banco, não há como provar o deslocamento de
> uma linha cuja data já ficou no passado.

### 1.7 ~~O CI está VERMELHO por defeito do próprio gate, não do repo~~ (s338). **FECHADO (23/09, s385)**

**Conserto:** `checar_links` (`tools/check_docs.py`) passou a julgar link que sai da raiz do
repo **pela PASTA do alvo, não pelo arquivo**. Pasta existe na máquina (dev) ⇒ dá para
julgar, e arquivo ausente vira erro de digitação que REPROVA; pasta não existe (CI, onde a
irmã nem é baixada) ⇒ fora de escopo. A contagem sai NOMEADA na saída (`N conferido(s)
nesta máquina, M não conferível(is) daqui`), porque ignorar em silêncio seria o defeito
oposto.

**A primeira versão do conserto olhava só o ARQUIVO**, e com ela um `../pack/CLAUDEE.md`
escrito errado passaria em silêncio em toda máquina: ajustar um gate para parar de gritar
não pode transformá-lo em gate que nunca fala. Gate: `tests/test_check_docs_links.py`, com
as quatro situações (interno quebrado, externo sem a irmã, externo com a irmã e arquivo
errado, externo com a irmã e arquivo certo).

**Contexto:** fechado logo depois de os dois gates da captura entrarem no CI, e por causa
disso. Alarme novo num painel que já pisca vermelho não alerta ninguém.

> O texto original está abaixo, porque ele é quem explica o custo.

`check_docs.py` acusa 5 links quebrados no CI e **nenhum deles é quebrado**: são links para
`../pack/…`, que existe na máquina do Feca (é a pasta irmã) e **nunca** existe no checkout,
porque o repo publicado é só o `Planilhador/`. Confirmado em commits de sessões diferentes:
a falha é a mesma antes e depois desta sessão.

O custo não é cosmético. **CI cronicamente vermelho não é gate**: ninguém distingue a falha
nova da de sempre, e foi por isso que a quebra real desta sessão (um kwarg colidindo num
teste) passou despercebida até alguém abrir o log à mão.

Conserto: o `check_docs.py` precisa tratar link que sai da raiz do repo como **fora de
escopo**, não como quebrado. Um link para fora não é conferível de dentro.

### 1.13 O custo total da aba Contas não batia com o registrado na s364. **FECHADO (16/09, s369)**

**Não havia defeito na régua: os dois números estavam certos e liam tabelas de preço
diferentes.** R$ 59.600 era a régua com o `CUSTO_SEED` (11 pares cravados no `gestao.js`,
só para o username `Feca`); R$ 76.600 é a MESMA régua com o `custo_store` (14 pares). As
duas concordam em 10 pares, e **os três de Bet365 são idênticos** — que é a causa exata do
"só a Bet365 bate": a casa que bate é onde as fontes concordam.

Sobrou um resíduo **constante de R$ 500 em Superbet**, e era um **segundo defeito**: a conta
`arthurbarbosabets`, com 13 bilhetes, estava gravada com **colchete duplo**
(`arthurbarbosabets [[JC]]`). O `_splitParceiro` parte isso como fornecedor `[JC]`, a chave
vira `[JC]||Superbet`, que não existe em tabela de preço nenhuma, e o custo daquela conta
não existia — sem erro e sem zero visível. Ela foi renomeada entre a s366 e a s369.

Provado por REMOÇÃO: a `calcCostFiltered` recortada de produção rodou contra um dump do
Postgres real, duas vezes; devolvendo o colchete duplo ao dump ela dá **59.600 e 76.600,
exatos, casa por casa**. Varrido depois em 1.025 contas de todos os donos: **zero** nomes
com artefato de parse, então não houve mudança de código.

**As quatro hipóteses anteriores estavam certas em serem descartadas** — o erro de método
foi procurar UMA explicação para uma divergência que tinha DUAS.

→ [o caso](docs/CASOS.md#dois-numeros-certos-e-um-colchete-que-apagou-o-custo-de-13-bilhetes--s364-s366-s369)

### 1.22 `/extrair` não tem teto por usuário, e o custo cresce com quem entra (s374). **VIVA, medida — ADIADA POR DECISÃO DO FECA**

Só o **trial** tem teto (`TRIAL_MAX_EXTRACOES = 10`, `auth.py`, cobrado em `main.py:3361`).
**Usuário aprovado extrai sem limite e nada avisa ninguém.** O gasto só aparece no extrato.

Medido em `uso_tokens`: **R$ 287 em julho, R$ 448 em agosto, R$ 761 em setembro**, a ~R$ 0,048
por bilhete (Sonnet 5, depois da troca da s377). O número não cresce com o tempo, cresce com
**quem entra**: uma pessoa nova importando anos de histórico de 20 casas é milhares de bilhetes
num dia só.

**A decisão do Feca (22/09) foi NÃO pôr teto agora, e a razão fica registrada porque ela tem
prazo:** a fase é de testers, e o custo está em movimento (troca de modelo, IAs diferentes em
teste, tradutor determinístico em construção). *"O ideal é que usem para a gente inclusive
mapear e baratear esse custo. Ter um teto agora é um tiro no pé."* Travar um teto em cima de
um número que está mudando congela a medição justamente quando ela é o produto do momento.

**O que muda a decisão** (qualquer um destes é gatilho para reabrir):

- a torneira abrir para quem **não é tester**;
- o tradutor determinístico entrar e o custo por bilhete estabilizar;
- um mês passar de um valor que o Feca considere fora da curva.

**Quando reabrir, o desenho já está levantado e é barato:** teto configurável por usuário no
mesmo lugar onde o do trial já é cobrado, mais aviso no Telegram reusando o `avisar_admin`
(`main.py`), que já dispara em cadastro novo. Não é para impedir ninguém de usar; é para o dono
**saber no dia**, em vez de no extrato.

> **Sintoma para reconhecer isto noutro campo:** um limite que existe só no caminho de
> demonstração. Ele foi escrito quando o risco era o visitante anônimo, e nunca revisto quando
> o usuário real passou a poder o mesmo.

### 1.18 ~~O drill-down do tipster ficou fora do switch R$/u~~ (s374). **FECHADO (19/09, s375)**

**Decisão do Feca: o modal acompanha o switch.** O argumento que desempatou não foi só
consistência de tela — foi a régua: a conversão é feita **linha a linha, pela unidade
vigente na data de cada uma**, então a série em `u` é **normalizada por era** e a série
em R$ não é (uma stake de R$ 50 vale 2u numa época e 0,5u em outra). Drawdown e Monte
Carlo medem RISCO; para isso a série em unidades é a entrada mais honesta das duas.

### 1.21 Aba Contas: aviso ao grupo. **FECHADA em 22/09 — publicada.**

O Feca testou, pediu os ajustes (nome do 3o painel, bloco Geral recolhivel, default
`Ambas`, ordem do drill e o 4o painel) e mandou publicar. Saiu em 22/09 no grupo
`Sharpen - Testers`: **texto numerado** (message_id 4910) e **folder de uma pagina**
(4911), com a nota gravada em `app/changelog.json` no mesmo ato (`8aaf2f4`).

O folder e o material em [`docs/marketing/folders/contas/`](docs/marketing/folders/contas/README.md):
a tela REAL com os valores trocados para os da operacao do Feca e nomes ficticios. Ele
ficou fora da legenda da foto de proposito (a Bot API corta legenda em 1024 caracteres e
o texto tem 2.385), entao foram **dois envios**, o texto primeiro.

**O que continua aberto e e do Feca:** conferir o card **Custo das contas** do painel 3
contra a **tela de Custos**, que e a regua canonica. Sao duas superficies lendo o mesmo
dado, e e assim que se descobre se elas concordam.

### 1.19 O front duplica a lista de casas com captura, que o servidor já devolve (s375). **VIVA, medida**

`CASAS_CONECTAVEIS` (`app/static/index.html`) é um `Set` com **31 nomes escritos à mão**,
e `_casaConectavel()` decide por ele se o botão "Conectar" nasce vivo. O `GET /casas`
**já devolve** o campo `captura`, derivado do `_HOSTS_POR_CASA` (`app/captura.py`).

**Medido em 19/09/2026: os dois concordam — 31 no front, 31 no servidor, diferença zero
nos dois sentidos.** Ou seja, é duplicação que **ainda não** divergiu; não há número
errado na tela hoje. O custo que ela já cobra é de PROCESSO, e é recorrente:

- casa nova virou **ponto de registro** no [`GUIA_CASA_SHARPENUP`](docs/GUIA_CASA_SHARPENUP.md)
  e item no `audit_sharpenup.py`, só para manter as duas listas iguais;
- e obriga o aviso ao tester a mandar um **segundo `Ctrl+Shift+R`, no painel** — porque
  a lista é literal no HTML e aba aberta roda o JS antigo em memória. Sem essa linha o
  tester vê o botão travado e reporta como bug: aconteceu na s272 (Novibet), na s298
  (seletor de contas) e de novo na s374 (Betboo, a nota saiu sem a linha).

**O conserto** é `_casaConectavel` ler o `captura` do `/casas` em vez do `Set`, e a lista
se atualizar junto com o refresh do painel. Some um ponto de registro e some a linha do
aviso. **Não feito de propósito:** mexe no caminho que decide o botão de 31 casas, então
é mudança própria, com gate e medição na tela — não carona numa outra tarefa.

> **Sintoma para reconhecer isto noutro campo:** um fato que o servidor calcula e o front
> reescreve à mão. Enquanto os dois concordam parece inofensivo, e o preço aparece no
> PROCEDIMENTO — um passo a mais no guia, uma linha a mais em todo aviso.

### 1.20 Os 43 bilhetes rotulados `Tênis de Mesa` são badminton (s375). **VIVA, medida — reparo é decisão dos donos**

Medido ao propagar o esporte para a §7: dos 43 bilhetes que carregam o rótulo,
**14 casam com a lista auxiliar de Badminton** da própria §7 (`Supanida Katethong`,
`Nhat Nguyen`, `Jeon Hyeok-jin`, `Chou Tien-chen`, `Lee Chia-hao`…) e **nenhum** casa
com a de Tênis. Os 29 restantes não casam com lista nenhuma — o que é esperado, as
listas são top‑50 —, mas vários são badminton reconhecível (`Stoeva/Stoeva`,
`Tanya Hemanth`, `Ishrani Baruah`, `Rithvik Sanjeevi Satish Kumar`).

**Origem:** 41 dos 43 são **Bet365**, onde o esporte vem da IA lendo o bloco. O de‑para
determinístico da SportingBet/Betboo (`_ESPORTE_SPB[56]`) **não gravou nenhum deles** —
ele é a fonte confiável do rótulo e ainda não produziu linha.

**Por que a §7 ganhou o esporte mesmo assim:** o de‑para determinístico vai gravar
`Tênis de Mesa` na primeira aposta de tênis de mesa numa dessas casas, e valor fora da
lista canônica é dívida. A seção nasceu **sem lista de atletas**, de propósito, e a
Regra Crítica de raquete passou a exigir **sinal positivo** para o esporte, que nunca é
desempate — é isso que ataca a causa.

**O reparo dos 43 não foi feito:** são **5 donos**, e a decisão de não mexer em base de
outro dono sem ele pedir é precedente do projeto (s234). Além disso, corrigir o rótulo
agora repararia o sintoma antes de saber se a regra nova já evita a recaída — **medir
de novo depois de alguns lotes** é o passo barato. `esporte` está fora do `_SIG_COLS`,
então um UPDATE por id não mexe na dedup.

### 1.15 O `#220` do PassaTips sumiu no mesmo dia do `fetch failed` (s371). **VIVA, não medida**

Três coisas ficaram abertas depois da correção do download do print (`sharpen-bot`, `6493762`).

**(a) Dois bilhetes não existem.** Os das 14:38 e 14:41 de 17/09 falharam no download e não
foram publicados nem planilhados. Só voltam se o tipster reenviar o print. A correção evita o
próximo, não recupera esses.

**(b) O `#220` consumiu número e não tem desfecho no log.** Entre o `#219` (13:34) e o `#221`
(14:44) chegaram três fotos ao apoio: as duas que falharam, que caem **antes** da reserva do
número (`proximoNumero` roda depois da leitura do print), e uma às **14:38:14**, sem log de
sucesso nem de erro. Sobra ela. Os caminhos que consomem número e não logam no servidor são os
que avisam só no apoio: *"Li o print mas não consegui montar nenhuma aposta"* e *"todas as
linhas da legenda são 0u"*. **A prova está no apoio do PassaTips, às 14:38, e é olho humano.**
Enquanto ninguém olhar, isto é hipótese.

**(c) O caminho SEM download não foi exercido em produção.** O `usaVisao: false` está provado
no gate, com dublê de rede; o PassaTips não postou depois do deploy das 14:51. O próximo
bilhete dele confirma, e o log esperado é `[sharpen:passatips] bilhete #N` sem nenhuma linha
`[foto]` antes.

> **Sintoma para reconhecer (b) noutro lugar:** lacuna na numeração é o único vestígio que um
> caminho deixa quando reserva identidade antes de terminar. Quem reserva cedo e sai por
> `return` abre buraco, e buraco não dispara alarme nenhum.

### 1.17 Bilhete liquidado com data de evento no FUTURO (s373). **VIVA, medida**

Múltipla com pernas em dias diferentes que a casa liquida assim que a primeira perna perde: o
bilhete fica com a data do jogo mais tarde e nasce **resolvido no futuro**. Medido em 90 dias:

| Casa | Bilhetes | Donos | Maior gap |
|---|---|---|---|
| Bet365 | **112** | 5 | 7d |
| Pitaco | 25 | 1 | 3d |
| Pinnacle | 13 | 1 | 6d |
| Superbet | 13 | 3 | 138d |
| SportingBet | 12 | 1 | 1d |
| Estrela Bet | 11 | 1 | 1d |
| 1xBet · Betfast · Betboo · Betano | 8 | 4 | — |

Todos os exemplos conferidos são `L` — que é o esperado: a múltipla só resolve cedo quando
**perde** cedo.

**Não é defeito de casa nenhuma: é o `MASTER_OUTPUT §4`** ("em múltipla, a data é a da perna
mais recente"), que vale para todas.

**A proposta do Feca — "respeitar a data de liquidação" — NÃO é implementável hoje**, e isso
está medido, não suposto: a varredura de todos os campos dos dois endpoints da Bet365
(`summary` e `confirmation`, s373) achou **só** colocação (`DA`/`TP` do bilhete) e kickoff por
perna. **Não existe instante de liquidação.** Derivá-lo de quando NÓS capturamos é a mesma
estimativa que a s339 removeu, e que custou um mês fechando com o sinal trocado.

**A saída que preserva o princípio sem inventar:** em bilhete **já liquidado**, a perna que
manda é a mais recente **que já começou**. Um bilhete não pode ter sido resolvido por um jogo
que não começou, então descartar essas pernas elimina o impossível em vez de estimar — e todos
os kickoffs continuam vindo da casa. Na múltipla que perde é exato; na que ganha, o último jogo
já aconteceu e a regra coincide com a atual.

**O que fazer exige, nesta ordem:** escrever a regra no `MASTER_OUTPUT §4` (é lá que ela mora),
propagar para as casas que já formatam data por perna, e um gate por casa — o `bet365.mjs`
declara hoje, no bloco 9, que múltipla com pernas em dias diferentes **não é coberta** pelo
harness.

> **Sintoma para reconhecer isto noutro campo:** um registro cujo desfecho é anterior ao evento
> que o causou. Ele não dispara erro nenhum — some do MTD por um lado e aparece por outro,
> conforme o recorte da tela.

**Remedido em 09-10/10/2026 (s405), pelo sintoma que os testers veem:** a sidebar ("MÊS" =
mês inteiro) não bate com o MTD da tela (que corta em hoje). Feca, outubro: **15** liquidadas
datadas 10-11/10, **−R$ 1.107,63** só na sidebar (Duel, BetMartini, Vavada, Shuffle, DEX
Sport, MyStake). Gabriel: **7**, **−R$ 1.639,16** (Duel, Betcoin, DEX Sport, Megapari). A
diferença **cresce a cada dia do mês** e, no dia 31, a múltipla vai para o mês seguinte. Na
base inteira, ao menos **289** liquidadas têm data posterior ao último `atualizado_em`. As
casas novas (Altenar, BetBy, Duel) entraram na lista depois da medição de 90 dias acima.

**Contradiz o "todos são `L`":** três múltiplas da Duel do Feca (378266, 378284, 378286) estão
como `W` com odd **exatamente 0,92**, datadas no futuro. Pela régua, W com odd < 1 é
cashout, e três a 92% cravado é suspeito. Investigar à parte, antes de julgar a regra.

Decisão do Feca, 09/10/2026: múltipla que resolve cedo pertence ao dia em que foi
**processada**, e não ao dia da última perna. A "perna mais recente que já começou" acima
realiza isso sem estimar.

**Levantamento por casa (s405, 10/10/2026), feito sobre o bloco cru da `sombra_rotulos`.**
Base: 291 liquidadas com data posterior ao último `atualizado_em`; 228 ainda têm bloco (a
sombra guarda 120 dias). O que cada casa manda **por perna**:

| Grupo | Por perna | Casas | Bilhetes | Resolve |
|---|---|---|---|---|
| A | início **e** resultado | Duel, Estrela Bet, SportingBet, Betboo, Betfast, Betrebels, BetMartini, Vavada, Betfury, DEX Sport, MyStake, Betcoin, Betpanda, Pitaco | 95 | **56**, exato: data do início da perna perdida |
| B | início, sem resultado | Superbet, Pinnacle | 26 | só pela "perna que já começou" |
| C | placar na perna jogada, sem data | Megapari, 1xBet, PariPesa | 18 | não, sem mexer na captura |
| D | só a data mais tarde | **Bet365** | **159** | não, sem mexer na captura |

- **Cashout** não tem data em casa nenhuma (os três 0,92 da Duel são cashouts negativos,
  confirmado pelo Feca em 10/10: o número está certo, só a data erra).
- **O UPSERT congela `data` em linha resolvida**: a regra nova vale para captura nova e
  para linha que liquida depois de gravada aberta. O que já foi gravado resolvido só sai
  por script de reparo. 63 das 291 não têm mais bloco e ficam como estão.
- **Bet365 fica de fora por decisão do Feca (11/10/2026):** a operação não está na Bet365, e
  mexer na captura sem base nova para validar é erro. Precisa ser feito no futuro: a API já
  traz o kickoff de cada perna (`content.js`, laço do `Data (evento)`), falta imprimir todos
  e medir se há resultado por perna.

**Aplicado na s405 (11/10/2026):** `MASTER_OUTPUT §4.0.1` + `repository.corrigir_data_tsv` nos
dois caminhos do `/extrair`, gate `tests/test_data_multipla_perdida.py`, e o reparo do que já
está gravado em `scripts/reparar_data_multipla_s405.py` (**aplicação aguarda o Feca**).

**Auditoria independente (11/10/2026) e correção:** a 1ª versão redatava **aposta de
sistema** (10 no ensaio; Duel 378272, sistema 2/3, vivo até 10/10, ia para 08/10) e lia
`sel_status=4` como perdida também na **Stake**, onde é anulada (a fixture "Pitaco" do teste
era formato Stake). Corrigido: sistema fica fora, `sel_status` é lido por casa (Pitaco 4,
Stake 3), KTO `[LOST]` entrou, o MASTER diz "Bet365 fora", e o script roda numa transação só
com o snapshot gravado antes. Ensaio depois da correção: **271** linhas em 16 casas, 1
pulada. Novibet `[Lost]` não entra porque a perna não traz `Início:` (0 de 2.914). Shuffle
com `Liquidado em` no dia seguinte ao início (5 de 11): fica o dia do **início**, a mesma
régua da simples (proposta aprovada em 11/10). O que falta desta frente:

- **Órfã com data mudada:** `chave_orfa` inclui a data, então a Migração B/B' pode não adotar
  a órfã de um bilhete redatado (14 órfãs abertas em casas do grupo A, 103 linhas
  `codigo_ocr`). Medir ponta a ponta antes de mexer.
- **`Liquidado em:` publicado** (Shuffle, Betnacional, `content.js` 3574/3787): pela régua do
  início ele não muda a data da perna perdida, mas é a única data que cobre **cashout**.
- **"Perna que já começou"** (grupo B, Superbet e Pinnacle): não aplicada. Depende do
  instante da captura e erra quando a captura atrasa; fica para quando houver gate.
- Bet365 e o grupo C, como acima.

### 1.23 Apostas MANUAIS em conta de outra moeda gravadas como R$ (s404, câmbio). **VIVA, não medida**

Relato de tester (09/10/2026): a Kiko lançava à mão as apostas de uma conta cadastrada em
EUR e elas entravam como reais. O `/bilhetes/manual` pulava o `cambio.converter_linhas` do
`/salvar`: 40 € viravam R$ 40,00, com `moeda`, `stake_orig` e `cotacao` nulos. **Conserto no
ar desde o `a09aa01`** (a rota converte pela moeda da conta e recusa sem cotação; modal diz
`Stake (EUR)`), gate `tests/test_aposta_manual_moeda.py`, 3 mutações detectadas.

**O que ficou aberto:**
- **As linhas já gravadas.** Toda aposta `origem='manual'` de conta com `moeda <> 'BRL'` e
  `moeda` nula na linha tem a stake na moeda da casa lida como R$. Medir primeiro:
  `select p.dono, p.casa, p.nome, p.moeda, count(*) from bilhetes b join parceiros p on
  p.dono=b.dono and p.casa=b.casa and p.nome=b.parceiro where b.origem='manual' and
  p.moeda<>'BRL' and b.moeda is null group by 1,2,3,4`. Reparo por script com ensaio
  (reconverter pela cotação da data), ou o dono apaga e relança.
- **Editar a stake pelo MODAL** numa linha em outra moeda manda `stake` (R$), não
  `stake_orig`. Pela grade (duplo clique) já edita na moeda da conta; o modal não.

### 1.16 Grafia de casa já unificada volta pelo cadastro manual (s373). **VIVA, medida**

`Rei do Pitaco` foi unificada em `Pitaco` na s270 (54 bilhetes, 2 donos, assinaturas
recalculadas), e o comentário no `app/static/index.html` dizia, em 13/09, que *"não há mais
linha alguma em `Rei do Pitaco` para traduzir"*. Em 17/09 havia **4** — do `Ewanderson1`, com
código da casa e stake em R$, capturadas em 16/09 sob uma conta que ele criou à mão.

**A captura não é a culpada:** `_CASA_DISPLAY["PITACO"] = "Pitaco"` e o round-trip do
`/salvar` impõem a grafia registrada. Quem aceita nome livre é o **"+Nova conta"** — e aceitar
verbatim é regra, não defeito: title-casear mutila `BETesporte`, `VaideBet`, `KingPanda`. O
buraco é que **nada confere o nome digitado contra as grafias que já foram FUNDIDAS**.

Refundida na s373 (`unificar_casas.py --somente "Rei do Pitaco" --aplicar`), mas isso é
conserto, não trava: a próxima conta digitada assim recria a casa.

**O que falta medir antes de decidir o conserto:** quantas das 13 grafias do `MAPA` voltaram
a ter linha depois da unificação que as apagou (a `Faz1bet` já voltou uma vez, na s249, e foi
o que originou o `--somente`). Um `SELECT casa, count(*) FROM bilhetes WHERE casa = ANY(<as
13>)` responde, e é o mesmo que o `relatorio()` do script já imprime — **o script existe, o
hábito de rodá-lo não.** Candidato barato: o `audit_casas.py` passar a chamá-lo.

> **Sintoma para reconhecer isto noutro campo:** uma migração que se declara concluída num
> comentário de código. O comentário congela a medição do dia em que foi escrito; o dado
> continua andando. Regra sem gate não é cumprida — e aqui o gate seria uma linha de SQL.

### 1.12 A 0.7.13 está na home, e o grupo só é avisado na próxima versão (s365). **VIVA — só o aviso**

O `manifest.json` foi para **0.7.13** no `fe29c2b` (o horizonte da Bolsa de Aposta). O Feca
decidiu **não avisar o grupo agora** e juntar o recado com a próxima versão do SharpenUp. A
nota da home foi gravada por fora do aviso, com `--so-changelog` (`a040b8a`), e com ela os
**3 vermelhos** do `tests/test_changelog.py` voltaram ao verde: **20 passed**.

Falta só o aviso ao grupo, e ele não tem data: sai quando a próxima versão sair. **Enquanto
isso a 0.7.13 não chega a ninguém**, porque a distribuição da extensão é manual.

**O que este item guarda, e é por isso que ele continua aqui.** Aquele vermelho circulou
como órfão por três sessões: **360, 362 e 363** anotaram cada uma, no `STATUS.md`, que ele
era "de outra frente" — e era da s351, parada no disco sem commit havia dois dias.
**Vermelho que mais de uma sessão seguida descreve como sendo de outro não é ruído, é frente
pendurada**, e ninguém a adota porque cada uma sabe que não é sua. A pista custa um comando:
cruzar o vermelho com o `git status`, onde o arquivo acusado estava modificado o tempo todo.
→ [o caso](docs/CASOS.md#o-vermelho-que-três-sessões-disseram-ser-de-outra-frente)

> **E a correção deste item é um caso do invariante #8 numa forma nova.** Ele foi escrito
> dizendo "sem nota, CI vermelho" e estava errado **oito minutos depois**: a sessão vizinha
> tinha rodado o `--so-changelog` para a mesma pendência, quase no mesmo instante. Não foi
> arquivo alheio no index nem edição dentro da minha linha: foi **a mesma pendência
> trabalhada em paralelo**, sem colisão nenhuma no git. Com mais de uma sessão aberta, o
> `BACKLOG.md` envelhece enquanto se escreve nele; **releia o `git log` antes de descrever
> um estado que outra sessão também pode fechar.**
> → [o caso](docs/CASOS.md#8--a-mesma-pendência-trabalhada-em-paralelo-15092026)

### 1.3 O `STATUS.md` está a 1,8 KB do teto — o próximo `/encerrar` estoura o gate. **VIVA (07/09)**

Medido em 07/09: **48,2 KB** contra o teto de **50 KB** do `tools/check_docs.py`, com 3
blocos de sessão e 2 `_Anterior:` (ambos no máximo). O bloco da próxima sessão reprova o
gate, e é para isso que ele existe.

**A saída é rodar o corte, não subir o teto.** O procedimento é o do Lote B da faxina e o
`/encerrar` já o descreve: move o bloco de sessão mais antigo e o `_Anterior:` excedente
para `docs/historico/HISTORICO_s300-s327.md`, preservando o texto integral. Subir o teto
uma segunda vez é como o arquivo chegou a 187 KB na primeira.

> Não é escopo da faxina de documentação — ela fecha no Lote A. Fica aqui porque o gate vai
> reprovar e alguém vai precisar saber o que fazer.

### 1.9 A validação ao vivo do corte da Bolsa de Aposta (s350). **VIVA — a exclusão já foi APLICADA**

O corte está no ar (`main._CORTE_HISTORICO`, par `("feca", "bolsa de aposta")` → 01/01/2026) e
as **477** linhas de 2025 já saíram para `lixeira_bilhetes`. **Falta a única prova que fecha
isto, e só o operador faz:** recapturar a Bolsa de Aposta e conferir que elas **não voltam**.
A casa **varria** 3 anos por desenho (`DIAS_HISTORICO = 1095`), então a captura reencontrava
os mesmos códigos sozinha. **Isso mudou na s351** (`fe29c2b`, SharpenUp 0.7.13): o horizonte
virou 1 ano na 1ª captura desta casa neste navegador e **15 dias de liquidadas / 90 de
abertas** nas recapturas (`_bolsaHorizonte`, `extensor/content.js`).

**A prova continua possível, mas deixou de acontecer sozinha.** Uma recaptura comum não
alcança mais 2025, então uma varredura que não traga as 477 linhas não prova nada. Para
conferir, peça o histórico longo pelo `lookbackDias` do painel, que é a válvula do "quero
tudo de novo" e **só manda quando pede MAIS** que a régua. Se alguma linha de 2025 reaparecer
nessa varredura longa, o corte não está sendo aplicado ao texto daquela casa. É a mesma
pendência que a Betbra deixou na s344.

> A conferência é uma consulta: `select count(*) from bilhetes where lower(dono)='feca'
> and lower(casa)='bolsa de aposta' and (data like '%/2025' or data like '2025-%')`.
> Continuar **zero** depois da captura é o sinal.

### 1.11 `Esporte Da Sorte` e `Esportes da Sorte` seguem gêmeas na base (s357). **VIVA, medida**

São duas casas DIFERENTES no sistema (`casa` é texto em 7 tabelas). **Remedido em 15/09/2026**,
depois de a base do `Ewanderson1` ser zerada (s364): 102 bilhetes em `Esporte Da Sorte`
(Tonelada 99, Marques19981 3) contra 99 em `Esportes da Sorte` (Jaao26 44, arrudex 24,
realtrial 12, Feca 9, sohprops 7, Jonathan 3). Nenhuma linha dele sobrou em nenhuma das duas.
Unificar é recalcular assinatura, com o laço de `_counter`, e tem script próprio
(`scripts/unificar_casas.py`).

> Ordem que importa, a mesma da s289: unificar ANTES de registrar a grafia em
> `_CASA_DISPLAY`, nunca depois. Na ordem inversa o bilhete do outro dono fica numa casa que
> a conta dele não enxerga, e a grade nasce vazia sem erro nenhum.

### 1.2 `golden_set/bilhetes/` está vazio — `TURBO 19/07 #21`. HUMANA. **VIVA (06/09)**

Medido hoje: `golden_set/` tem só o `descricoes.jsonl` e o `README.md`. **Não existe
nenhuma regressão print → TSV por casa** — editar um `§9` errado não quebra teste nenhum.
Bloqueado em prints reais do Feca. É a mesma lacuna que a auditoria de 20/07 levantou por
outro caminho: *"a extração print→TSV nunca é verificada ponta a ponta"*.

---

## 2. Bloqueado por amostra / bilhete real

> A regra existe no MASTER; falta a casa mostrar o caso. Não dá para escrever o de-para de
> um rótulo que ninguém viu — e chutar aqui é o mesmo que o `else` do formatador: cria linha
> `aberta` para sempre, sem erro em lugar nenhum.

### 2.1 DEX Sport: aposta ABERTA volta à IA quando a casa muda idioma ou ordem das pernas (s408). **VIVA, medida**

A barreira de recaptura voltou a funcionar na DEX e na Shuffle na s408 (o código ia em
maiúsculas e nunca casava). O liquidado sai pelo estado, sempre. A aposta **aberta** só sai
se o bloco for byte a byte igual ao da última leitura, e a DEX devolve o mesmo bilhete em
outro idioma e com as pernas em outra ordem (medido no mapa da blueprint, Gabriel × DEX
11/10: `El Zamalek total: Under 1.5` → `Total de Zamalek: Debajo 1.5`; só 8 de 72 blocos
idênticos). Cada captura repaga essas abertas. É o lado seguro (custa, não perde).
**Para resolver falta amostra:** recon da DEX para saber se a API aceita idioma fixo e se a
ordem das pernas tem chave estável (`formatTicketDX`, `extensor/content.js`). Mudança na
extensão: `node extensor/harness/run.mjs` antes do commit.

*(bloco herdado do `STATUS §5`, verbatim — a varredura de 10/08, s261.)*

> **Varrido em 10/08/2026 (s261), contra o código e o git.** Motivo: a primeira pendência
> que eu fui atacar (`renomear_parceiro`) **já estava feita desde 26/07** — o §5 misturava
> item vivo com item vencido, e não dava para saber qual era qual sem abrir o código.
>
> As marcas usadas abaixo:
> **✅ VIVA** = confirmada no código nesta data, com o arquivo:linha conferido ·
> **NÃO-MEDIDA** = plausível, mas ninguém provou (falta banco, amostra ou reprodução) ·
> **HUMANA** = depende de ação fora do repo (Feca, Railway, Telegram, extensão).
>
> **Duas coisas que a varredura ensinou, e que valem para a próxima:**
> **(1) Referência de linha apodrece.** Três itens apontavam para linha errada
> (`app.js:1183`, `content.js:911`, `main.py:2354`) — o código andou, o §5 não. Referência
> aqui é **pista, nunca endereço**: confirme por `grep` do símbolo antes de agir.
> **(2) A ausência de marca não é "vivo".** Item sem varredura é item **não verificado** —
> e o custo de descobrir isso no meio da execução é meia sessão.

- **Bet365:** §6 rótulo visual do boost · §7 rótulo visual do cashout encerrado
- **Bet365 — sistema, as 3 linhas `L` congeladas (s265). HUMANA + NÃO-MEDIDA.** O conserto da
  odd de sistema vale para captura nova, e as **10 abertas** se corrigem sozinhas na próxima
  passada do robô (o `ON CONFLICT` refresca `odd` enquanto `extraction_state='aberta'`). As **3
  já resolvidas como `L`** ficaram com a odd do produto e o UPSERT **não** as toca. Corrigir
  exige a odd **por perna**, que o banco não guarda → só re-lendo o bilhete na casa. Não mexer
  sem o Feca: `L` não move P/L (perda = −stake), então a urgência é baixa e o risco de UPDATE
  cru é alto. Medir de novo com `python scripts/medir_sistemas_bet365.py` (read-only).
- **Bet365 — sistema SEM irmão só some na base ANTIGA (s265, 2ª parte). ✅ RESOLVIDA para
  frente, HUMANA para trás.** A partir da 0.6.45 a captura grava `sistema`/`sistema_linhas`,
  então bilhete novo é medido sem heurística (`sistema IS NOT NULL`) — e como a estrutura
  atravessa o congelamento do UPSERT, **re-capturar bilhete antigo faz backfill**. O que ainda
  não aparece é só o que nunca foi re-capturado: ali valem as heurísticas de irmão, que perdem
  quem apostou só as duplas. Fecha sozinho conforme o histórico for re-passado; medir com
  `python scripts/medir_sistemas_bet365.py` (a seção **(0)** é a exata).
- **Trixie / Yankee / Lucky na captura (s265). NÃO-MEDIDA — sem bilhete real.** Sistemas que
  **misturam** tamanhos de linha não fecham `C(n,k) = BC`, então o robô entrega o dado e manda
  calcular pelo `MASTER_RESULTADO §7` em vez de emitir número. Nenhum apareceu nos payloads
  vistos até aqui; com um bilhete real dá para travar a fórmula deles no harness também.
- **Betfair:** cashout **parcial** (`isPartialCashOut`) sem amostra — o total já está travado no harness (2 casos) · HW/HL sem amostra · Each Way com `0 < Retorno < Stake` (o §5 não cobre essa faixa; hoje sai "a conferir", sem chute)
- **Betano:** §5 rótulo de void/anulada · §8 bônus/freebet · `BonusOffer` em aposta **aberta** e em **cashout** (sem amostra dos dois)
- **Betano — a dívida do turbo `Criar Aposta Turbinada`, três frentes (s349). ✅ RESOLVIDA para
  frente, aberta para trás.** Desde a **0.7.12** o bloco soma o `BonusOffer.Winnings` ao retorno
  e a odd de W sai certa. O que falta:
  **(1) `CASA_BETANO §6` ainda afirma que *"em W a regra `Ganhos ÷ Aposta` já resolve o boost
  sozinha quando o card traz os valores em R$"*.** Não resolve: o `Ganhos` do card é **pré-boost**
  e o turbo aparece em linha separada, que foi exatamente o que a §6 mediu em 31/08 e concluiu ao
  contrário. Corrigir o texto e documentar o campo da API (hoje a §6 só descreve o card).
  **(2) MEDIR a dívida.** O UPSERT congela `odd` em linha resolvida, então **recapturar não
  conserta bilhete turbinado já gravado** — e nenhuma coluna do banco registra o turbo, então a
  contagem só sai comparando bloco × banco depois de uma recaptura. Todo W turbinado da Betano,
  de todos os donos, está com odd e P/L subestimados desde sempre.
  **(3) Script de reparo**, no molde do `scripts/corrigir_resultado_odd_s321.py`: ensaio por
  padrão, piso de R$ 1,00 e respeito à tabela `correcoes` (correção humana manda sobre a captura).
  Origem: bilhete `21048480456` do Diogo, R$165 a menos de P/L, medido contra o saldo da conta.
- **Pinnacle:** §5 rótulo exato de HW/HL no export (precisa de Asian Handicap de quarto liquidado)
- **Bolsa de Aposta:** §5 V/HW/HL · §6 boost · §7 cashout · §8 bônus · apostas Lay
- **Betnacional:** §5 HW/HL · §5 V (rótulo visual de void) · §7 cashout · §8 bônus
- **Jogo de Ouro:** §5 V/HW/HL · §5 rótulo do card na aba Cashout · §7 cashout · §8 bônus
- **KTO:** de-para do `betStatus` da API para VOID/Nula, Recusado, cashout encerrado e meia-liquidação. Também sem amostra: `systemBets` (`Simples (N)`, `Duplas (X), Triplas (Y)`), aposta grátis e stake dividida (duas entradas em `bets[]`). Confirmados hoje: `WON`, `LOST`, `OPEN`.

- **Betfast / Tivo (s211):** cashout · bônus · aposta de sistema · outright · **aposta ABERTA** (as 50 da amostra são liquidadas) · `§9` de duas categorias (`Total de defesas do goleiro` · `Handicap de mapas`/`Map Advantage`)
- **Jonbet:** ~~captura NÃO validada ao vivo~~ **VALIDADA na s249** — a extensão capturou na 1ª tentativa e gravou **13 bilhetes** (3 W · 7 L · 3 abertas), com código, stake e odd conferidos no banco. **A coluna Data ficou provada ao vivo:** saiu 04/08 (3) · 05/08 (4) · 06/08 (3) · **07/08 (3)**, e as 3 abertas são justamente as de 07/08 — eventos futuros, que a data de **colocação** teria carimbado em 05 ou 06/08. **Falta só a conferência visual do Feca contra o card** (contagem e datas lado a lado). Segue sem amostra: **cashout executado** · múltipla · bet builder · sistema · `half-won`/`half-lost` · `void`/`refund`/`rejected` · **boost** (`boost:false` em tudo) · **imposto** (`payout_tax:"0"` e `taxes` ausente — quando aparecer, decidir de uma vez se o `W` usa retorno bruto ou líquido, ver `CASA_JONBET` Feedback #2). `§9` só tem os 3 mercados de badminton confirmados.

- **Blaze (s337):** ⚠️ **captura NÃO validada ao vivo** — o harness e a API foram exercitados (a varredura completa rodou contra o servidor real, 165 bilhetes), mas nenhum lote passou pela extensão. Fazer: recarregar a extensão (**0.7.9**), **Ctrl+Shift+R** em `blaze.bet.br`, abrir **Esportes → As Minhas Apostas**, Conectar → "Copiar bilhetes", conferir contagem/datas/odds/código contra o card. **A leitura crítica é a ODD DO BILHETE `2518879929848968006`: tem de sair `1,92`, nunca `0`** — é o caso em que `k` e `total_k` vêm zerados juntos e o card deixa "Total de odds" vazio (`CASA_BLAZE §11.1`). Conferir junto que os dois `V` (`…964347` reembolsada e `…249307` cancelada) saem com odd **1**, e não com o produto das pernas. **Sem amostra** (a conta tem 165 bilhetes e nenhum destes): **aposta em aberto** · **cashout executado** (a aba voltou `count: 0`) · **boost** · **freebet** · **sistema** (`combinations` vazio em 165 de 165) · `half-won`/`half-lost` · imposto > 0. **Herda de graça o buraco das irmãs:** quando um cashout aparecer em qualquer uma das três casas BetBy, ele fecha o mesmo buraco nas outras duas. O `§9` tem 6 mercados confirmados e **mistura pt-BR com inglês** (`Vencedor` × `Winner`) porque o dicionário do tenant é parcial — a lista vai crescer.

- **Betboom (s250):** ⚠️ **captura NÃO validada ao vivo pela EXTENSÃO** — mas o **replay foi medido ao vivo na conta real na s340**, no navegador, e foi ali que apareceu o defeito do CORS (`credentials:"include"` recusado → replay zerado → só as 15 da 1ª tela). Com o fallback do `pedirPagina`, a varredura fechou `[21,21,21,5]` = **68 únicos, `count` 68**. Falta o lote passar pela extensão de ponta a ponta: recarregar a extensão (**0.7.10**), **Ctrl+Shift+R** em `betboom.bet.br`, **Esportes → o ícone de bilhetes na barra lateral** (`/sport/bets/`, é essa tela que dispara `my_bets/list`, não o "Histórico de apostas" do perfil), Conectar → "Copiar bilhetes", conferir contagem/datas/odds/código contra o card. **A contagem esperada é 68**, não 15. **A leitura crítica é a DATA** — nesta casa colocação e evento divergem em **7 de 7**, e a coluna Data tem de sair com a do **evento**. Sem amostra (a conta tem 7 bilhetes, todos simples, badminton): **cashout executado** · múltipla · bet builder · sistema · `half-won`/`half-lost` · `void`/`refund`/`rejected` · boost · imposto. As abas `Cashout efetuado`, `Canceladas` e `Reembolsadas` **existem na tela** mas vieram vazias — quando encherem, elas fecham buracos das **duas** casas BetBy de uma vez. `§9` só tem 2 mercados confirmados (`Vencedor`, `Handicap pontos`); `Total pontos` está na Jonbet e **não** foi importado para cá de propósito (camada fina).

- **Stake (s257):** ⚠️ **captura NÃO validada ao vivo** — o harness e a API foram exercitados (inclusive o replay, contra o servidor real), mas nenhum lote passou pela extensão. Fazer: recarregar a extensão (**0.6.41**), **Ctrl+Shift+R** em `stake.bet.br`, Conectar → "Copiar bilhetes", conferir contagem/datas/odds/código contra o card. **As duas leituras críticas são o STAKE DA ANULADA** (tem de sair `34,45`, não `0,00`) e o **resultado da anulada** (`V`, não `L` — o dinheiro é o mesmo zero da perdida). Sem amostra (a conta tem 17 bilhetes, todos múltiplas de 2 a 4 pernas, futebol e tênis): **simples** (`bet_type` foi `1` nas 17 — não há de-para provado para esse campo) · **boost** (`*_boosted` todos `null`, embora a home anuncie promoções) · **cashout executado** (os campos `bet_cashout_*` só existem no endpoint de ABERTAS; que `bet_status` sobra depois de sacar é desconhecido) · freebet/bônus (`bet_bonus_type` sempre `null`) · bet builder · eSports · `half-won`/`half-lost`. `§9` só tem 6 mercados confirmados; `Total asiático` está mapeado para `Gols` pelo princípio do objeto, **sem sinônimo no MASTER** (registrado no Feedback da casa).

- **Pitaco (s270):** ⚠️ **captura NÃO validada ao vivo** — o harness e a API foram exercitados
  (o replay rodou contra o servidor real, 200 e resposta idêntica à da tela), mas nenhum lote
  passou pela extensão. Fazer: recarregar a extensão (**0.6.46**), **Ctrl+Shift+R** em
  `pitaco.bet.br`, abrir **Minhas Apostas**, Conectar → "Copiar bilhetes". **As duas leituras
  críticas são do bilhete `80010000038606210`: a ODD tem de sair `3,6795` (não `3,67` — a casa
  exibe a odd arredondada e ela erra R$ 0,95 no retorno) e a DATA tem de ser a do evento,
  `15/08`, não a da colocação, `14/08`.** Conferir também que o lote traz **71** bilhetes (49
  finalizados + 22 abertos) e não 31 — 31 é o que a paginação por página devolveria, e é
  exatamente o defeito que o inject evita. Sem amostra: **bilhete simples** (a conta tem 51
  duplas e 20 triplas, nenhuma simples) · **cashout executado** (o filtro "Encerradas" veio com
  0 cards, embora o campo `.7` exista nas abertas com o valor de encerrar) · boost · freebet ·
  HW/HL. O `§9` tem 15 rótulos confirmados de 162 pernas reais. **A grafia já está unificada**
  (2ª parte da s270): a casa é `Pitaco` em toda a base — 57 bilhetes, 5 contas, resíduo zero
  da grafia velha e as 57 assinaturas conferidas contra o que a próxima captura vai gerar.

- **Novibet (s271):** o inject foi validado ao vivo — o `nv_inject.js` real rodou na página
  logada contra o servidor da casa e trouxe **42 bilhetes / 42 códigos únicos** (7 abertas,
  19 sistemas), com `hook:true`, `fim:true`, `truncado:false` e sem erro. Sem
  amostra: **bilhete simples** (a conta tem 3 de 2 seleções e 39 de 3) · **cashout executado**
  (`cashout` null em 42 de 42 — o card oferece, mas o preço vem por outro canal) · **imposto**
  (`withholdingTax` 0 em 35 de 35) · freebet · `costDiscount` · `isBanker` ·
  `overriddenResult` · e qualquer `result` fora de {Won, Lost, Pending} — **não há
  anulada/void na amostra**. O `§9` tem 34 rótulos confirmados de 123 pernas reais.
- **`Cobranças de lateral` e `Tiro de meta`: a régua ficou desalinhada de propósito
  (s273). NÃO-MEDIDA.** São a mesma família de `Faltas` (estatística de jogo), mas caem em
  lugares diferentes — lateral em `Outros` e tiro de meta em `Team Props`, por sinônimo
  explícito do `MASTER_APOSTAS §4`. A s273 criou **só** `Faltas`, que era o aprovado.
  Decidir se as duas viram categoria ou as duas viram `Outros` é mudança própria, com a
  regra de propagação inteira. Registrada no Feedback #2 da `CASA_BETFAST`.
- **O auto-deploy do `sharpen-bot` não está disparando com o push (s276). NÃO-MEDIDA.** O
  `casaPorHost` foi commitado às 12:07 e o bilhete `#131` falhou às 12:20 dizendo "não achei
  a casa" — código commitado e não rodando. É a mesma causa do `PT_APOIO_ID` não ser lido.
  **Deploy que não acontece é falha silenciosa:** o bot segue no ar respondendo, com código
  velho, e só se descobre por sintoma lateral. Investigar o gatilho do GitHub nesse serviço;
  até lá, conferir a aba Deployments depois de cada push.
- **O botão "Atualizar dados" mente na página pública `/tipsters/<slug>` (s276). ✅ VIVA.**
  A rota aceita e **ignora** o `?refresh=1` de propósito (cache de 5 min, `_PUBLICO_TTL`), e
  o botão promete algo que ela recusa — F5 e Ctrl+Shift+R também não furam, porque o cache é
  de servidor. Custou 4 minutos de "quebrou tudo" na s276. Duas saídas, decisão do Feca:
  esconder o botão no modo público (com rótulo "atualiza a cada 5 min") ou deixar o refresh
  furar o cache com teto por slug.
- **Imposto no `W`: bruto ou líquido? A decisão continua ADIADA, agora com duas casas
  esperando (s271).** A Novibet é a **primeira casa nossa com imposto explícito no payload**
  (`settlement.withholdingTax` + `taxBonus`), mas veio **0 em 35 de 35** — então dá para
  registrar o campo sem decidir a regra. A mesma pergunta está aberta na `CASA_JONBET`
  (Feedback #2, `payout_tax`). **Quando aparecer o primeiro bilhete com imposto ≠ 0, decidir
  de uma vez no `MASTER_RESULTADO`** e propagar às duas — decidir por casa criaria duas
  verdades para a mesma regra global.

- **Bot Sharpen — bilhete #21 do Só Chutes ainda está SEM a dupla (s252).** O fix está no ar (`dde8141`), mas ele não age sozinho sobre o passado: a recomposição roda quando o Telegram entrega um `edited_message`. **Fazer: editar a legenda do #21 no apoio outra vez.** Ela já diz `0,25u dupla`, então basta uma edição qualquer (pôr e tirar um espaço serve) para o bot responder `➕ Bilhete #21: acrescentei Sanguinetti + Sen 0.25u @ 9.75`, atualizar o post e planilhar. **O post do canal não é anulado nem renumerado** — os 28 👍 ficam. Qualquer pessoa com permissão de editar a mensagem serve; o bot escuta a edição, não quem editou. A dupla nasce **aberta** e a odd sai como produto das pernas (3,25 × 3 = 9,75), que é o que o card mostra; se algum dia divergir por boost ou arredondamento da casa, `/ajustar #21` com a foto crava a odd certa. **Sem amostra ainda:** a recomposição nunca rodou contra o Telegram de verdade, só contra o registro reconstruído no teste.
- **Betpix365 (s258):** ⚠️ **captura NÃO validada ao vivo** — o harness e a API foram exercitados (inclusive o replay e a paginação, contra o gateway real), mas nenhum lote passou pela extensão. Fazer: recarregar a extensão (**0.6.43**), **Ctrl+Shift+R** em `betpix365.bet.br`, abrir **Minhas Apostas**, Conectar → "Copiar bilhetes". **A leitura crítica é a ODD DA MÚLTIPLA `5255274526`: tem de sair `4,23`, não `4,08345` nem `4,08`** — a casa paga "Ganhos extra" (R$ 0,15) por fora da odd, e é a 1ª casa Altenar em que a odd declarada não explica o retorno. Conferir também que o lote tem **9 bilhetes** (a conta inteira) e não 0 — se vier 0 com hook ATIVO, o aprendizado do molde falhou (sessão expirada ou path mudado), **não** é tela errada. Sem amostra (a conta tem 9 resolvidas e **zero abertas**): **aposta em aberto** (a armadilha do `totalWin` potencial não pôde ser verificada aqui — segue travada nos harnesses da VaideBet e da Esportiva) · cashout executado (`cashOutValue: 0` em 9/9) · V/HW/HL · freebet · aposta ao vivo (`isLive: false` em todas) · qualquer esporte além de **futebol** (`sportTypeId: 1` em 9/9) · os 7 valores de `status` fora de {0,1,2}. O `§9` tem 9 rótulos confirmados, de **uma** conta pequena — a lista vai crescer.

- **Jogo de Ouro — 1ª tentativa ao vivo FALHOU (10/08). Diagnóstico feito, conserto NÃO aplicado.** O Feca capturou e recebeu `Jogo de Ouro: 0 bilhetes. Hook: ATIVO · respostas da API: 0 · bilhetes vistos: 0 · abra o histórico COMPLETO`. **A causa raiz do lote vazio ainda não foi medida** (falta a versão da extensão e o console do Feca), mas a investigação achou um defeito certo: **a s258 mudou o mecanismo e deixou 3 lugares mentindo.** O `vb_inject.js` ganhou `RX_APRENDE = /widget(?:Expanded)?BetHistory/i`, que aprende url+headers de **qualquer um** dos dois widgets e reescreve o path no replay. Ou seja, desde a **0.6.43 o painel lateral já serve de molde e a tela cheia deixou de ser obrigatória**. Só que o `git show b59c3cc --stat` confirma que a s258 **não tocou** `extensor/content.js`, `casas/CASA_JOGODEOURO.md` nem `extensor/harness/casos/jogodeouro.mjs`. Então: o toast (`content.js:867`) manda abrir a tela cheia, o comentário do ramo (`content.js:811-815`) afirma que só o expandido é casado, e a tabela do `CASA_JOGODEOURO §2.1.1` diz que o compacto **não** é capturado. Os três são pré-s258. **O `vb_inject.js` está certo; a documentação e a dica é que ficaram para trás.** Pior: `respostas: 0` hoje **mistura três causas** e o toast escolhe uma delas às cegas — (a) aba aberta antes da 0.6.43, sem POST novo (o SPA já tinha os dados em memória); (b) molde aprendido e **replay falhou** (Bearer expirado → 401); (c) endpoint mudou. **Medição que separa as três, e que só o Feca pode fazer:** versão em `chrome://extensions` + console filtrado por `[SharpenUp`, onde `hook instalado em`, `requisição capturada p/ replay` e `erro no replay` decidem. **Conserto proposto, aguardando aprovação:** (1) trocar o `extra` da Jogo de Ouro pelo texto da Betpix365 (recarregar / refazer login); (2) mandar no heartbeat se o **molde foi aprendido** (`reqCtx != null`) e o **último erro do replay**, para o toast apontar a causa em vez de chutar; (3) corrigir a tabela do `§2.1.1`; (4) travar o caminho novo no `casos/jogodeouro.mjs`, servindo **só** o compacto e exigindo lote cheio (hoje só o `betpix365.mjs` cobre isso, e o caso da Jogo de Ouro ainda entrega o expandido em `urlsExtra`). **✅ A metade documental do diagnóstico foi RECONFIRMADA na varredura da s261**, contra o código: `vb_inject.js:47` tem mesmo o `RX_APRENDE = /widget(?:Expanded)?BetHistory/i` (e `:133` aprende por ele), enquanto o toast (`content.js:869`) segue mandando *"abra o histórico COMPLETO"* e a tabela do `CASA_JOGODEOURO §2.1.1:59` segue marcando o compacto como **"Não"** capturado. Os dois estão errados desde a 0.6.43. **A causa raiz do lote vazio continua NÃO-MEDIDA** — isso não muda sem o console do Feca. **Não aplicado de propósito:** mexe em `vb_inject.js` e `content.js`, compartilhados pelas 4 casas Altenar, e o harness está verde (14 casos, 237 bilhetes) — mudança própria, com gates, depois da medição. Ao capturar de novo, conferir contagem/datas/odds/código contra o card; a odd é sempre a **pós-boost** (10 de 10 turbinados). Sem amostra: **aposta em aberto** (a conta tinha zero) · cashout executado · V/HW/HL · bônus · múltipla de jogos diferentes · qualquer esporte além de futebol · os 7 `status` fora de {0,1,2}. O **§9 (mapa de mercados) é herdado da era print e NÃO foi revisado** contra o payload: a amostra da API trouxe rótulos que ele não lista (`1º tempo - 1x2`, `1º tempo - total de escanteios`, `Chance dupla`); revisar quando houver lote real.

- **Esportiva (s254):** ⚠️ **captura NÃO validada ao vivo** — o harness e a API foram exercitados, mas nenhum lote passou pela extensão. Fazer: recarregar a extensão (**0.6.39**), **Ctrl+Shift+R** em `esportiva.bet.br` (recarregar a extensão *não* re-injeta em aba já aberta), Conectar → "Copiar bilhetes", conferir contagem/datas/odds/código contra o card. **As duas leituras críticas:** a **DATA** (tem de sair a do **evento** — 1 dos 13 diverge de dia) e a **odd**, que aqui é sempre a **pós-boost** (13 de 13 turbinados; a tela trunca a riscada). Sem amostra: **cashout executado** · múltipla de jogos diferentes · `void`/anulado · `half-won`/`half-lost` · bônus aplicado a bilhete · os 7 valores de `status` fora de {0,1,2} · qualquer esporte além de **futebol**. O `§9` tem 8 mercados confirmados, de **1 dia** de amostra — a lista vai crescer. **A conta tem mais histórico do que a fixture:** a página 2 já veio com `isLastPage:false`, então o lote real será bem maior que 13.

- **Superbet e BETesporte seguem SEM caso no harness** (anotado na s250, ao mexer no `content.js`). ✅ **VIVA (s263, encolhida)** — `extensor/harness/casos/` tem **15** arquivos e nenhuma das duas está lá; **a Pinnacle saiu da lista na s263** (`casos/pinnacle.mjs`, 14 bilhetes). As mudanças da s250 são aditivas (um `||` no ramo do `iniciarRobo` e uma entrada no mapa de autodiagnóstico) e não alcançam essas três — mas elas continuam dependendo de **teste ao vivo** a cada mexida no `content.js`.

- **`LavaPessoal`: 42 bilhetes em `Faz1bet` esperando a unificação da s199** (achado de passagem na s249, ao rodar o relatório do `unificar_casas.py`). A base dele foi importada na **s222**, depois da unificação, e trouxe de volta a grafia que a s199 tinha aposentado — `Faz1bet` → `Faz1Bet`. **Não aplicado de propósito:** é base de outro dono e mexe em `casa` de bilhete, então **recalcula 42 assinaturas** (a decisão da s234 vale: não tocar sem o dono pedir). Quando for: `python scripts/unificar_casas.py --somente Faz1bet` para o relatório, depois `--aplicar`. **A lição maior é do `MAPA`, não do LavaPessoal:** ele é cumulativo e **todo import futuro pode ressuscitar qualquer grafia já aposentada** — rodar o relatório sem filtro de tempos em tempos é o que revela isso.

- **Blindar o round-trip de casa no `/salvar` (proposto na s249, NÃO feito). ✅ VIVA (s261).** Quando a conta é resolvida por `parceiro_id`, `conta["casa"]` **já é** a grafia canônica daquela conta (`main.py:2472`) — e `:2478-2481` passa ela por `_casa_display(_display_to_key(...))` assim mesmo, o que só pode corromper; foi exatamente o que aconteceu com a Jonbet. (A linha `:2354` que esta pendência citava é de outro trecho hoje.) Gravar a casa **verbatim** nesse ramo fecha a classe inteira do defeito para toda casa que venha a ser registrada no `_CASA_DISPLAY` **depois** de já existirem contas. Mexe em caminho compartilhado por todas as casas → mudança própria, com harness e `pytest` antes. Hoje o mecanismo está de pé por sorte: **1 grafia quebrada em 57**, e só porque ninguém mais cadastrou conta antes do mapa.

**BetNacional — divergência de rótulo de data, NÃO medida (anotada de passagem na s248):** o
`formatTicketBNC` (`extensor/content.js:2439-2440`, com `t.colocada` — a linha `:2164` que
esta pendência citava mudou de lugar) emite só `Data (colocação):`, enquanto
`CASA_BETNACIONAL §4` diz que a coluna Data é a **do evento** — e que o campo do Histórico já é
"evento / liquidação". Pode ser só nome infeliz da variável (`t.colocada`), ou pode ser o mesmo
defeito que a VaideBet levou a produção na s210 e que a Jonbet quase repetiu (lá as duas datas
divergem em 7 de 10 bilhetes). **Custo de medir: baixo** — comparar `t.colocada` com
`pernas[].inicio` (o bloco já emite como `Início:`) num lote real da casa. Não mexer antes de
medir: se o campo já for o do evento, "corrigir" quebraria o que funciona.

Quando chegar um bilhete novo: abrir o arquivo da casa correspondente, preencher a pendência, rodar o checklist do `CLAUDE.md` se envolver categoria nova.

---

### 2.2 Cloudbet: posição juntada, a 1ª captura real e a juntada ABERTA (s445). **VIVA, só na bancada**

A 0.7.76 junta as apostas de uma sub-posição num bilhete (`CASA_CLOUDBET §2.6`) e tira da base,
pela lista de uuids do cru, as linhas que a captura anterior gravou uma a uma. Provado em harness,
adaptador e banco de teste (`cloudbet.posicoes.json`, 57 apostas reais), **não** numa captura de
verdade. Falta:
- **A 1ª captura do Feca com a 0.7.76:** as ~214 avulsas de 10/11 têm de virar o número de
  sub-posições daquele dia, com o mesmo P/L do dia antes e depois (lixeira com motivo
  `Juntadas no bilhete …`). Conferir também se aparecem as simples (`EVENT`) e as apostas
  além da 20ª de cada posição, que a 0.7.73 a 0.7.75 perdiam sem erro.
- **Juntada ABERTA:** a conta não tinha posição aberta com mais de uma aposta. O código não muda
  quando a posição cresce (`betLegIdentifier`), e a stake da linha aberta é refrescada pelo
  UPSERT, mas isso é dedução.
- Sub-posição em mais de uma moeda e cru acima de 64 KB (~150 apostas): sem amostra.

### 2.2b Cloudbet: perna sem nome de mercado e as 7 linhas "Mercado sem nome" (E1.4, s465). **VIVA, em recon**

Medido em 23/11/2026, só leitura, 30 dias (3.012 crus, 935 apostas; `cb_medicao*.py` no scratchpad
da s465). A lista (`/sports-betting/v4/bets/positions`) manda a seleção sem `marketName` nem
`outcomeName`: em **100%** das apostas com mais de 14 dias na captura (50 seleções, o replay de
360 dias) e em **1,9%** das recentes (84 de 4.399, inclusive com o evento em `TRADING`). A Ficha
recusa ("perna N: sem mercado nem seleção", 63 apostas; 25 de 17 a 23/11) e o texto leva
"(mercado sem nome)" à IA, que gravou literalmente **"Mercado sem nome"** em 7 linhas, todas do
Gabriel, conta `gfatuch [Fatuch]`, todas L: ids 430383, 430384, 430385, 430386, 430388 (só a 3ª
perna), 430389 (bbeac05d), 430390 (03234e4a). **Corrigir depois do conserto** (a descrição
congela no UPSERT; sai por script, com olho humano). Caminho decidido pela consultoria: A, o
recon do endpoint de evento sem `markets=x` (prazo 25/11); sem nome lá, B: montar a perna pela
chave (`marketKey`/`outcome`/`params`) só nas chaves medidas, `freetext` recusado, com ensaio do
dicionário antes de escrever. Nota: o `freetext` traz o nome no `params`
(`market_name=DK%20Metcalf%20Total%20Receptions`, `outcome=Under%204.5`).

### 2.3 Reliquidação: quantas apostas a casa refez e o banco não viu (s448). **VIVA, medida em parte (s453)**

> **s453 (14/11, varredura de 4 agentes, só leitura, 26 casas com cru):** 0 aberta presa por
> formatador fora da Stake 691299159 (consertada, 0.7.83). Reliquidação antiga achada só na
> Vavada (399827 L→W, 400375 W→L, Feca) e odd de boost congelada (381869, 412346, 429158):
> corrigidas por `scripts/corrigir_vavada_dinheiro_s453.py`, com os Ajustes que as tinham
> absorvido reduzidos ao resíduo. O resto do item abaixo segue valendo.

Desde a s448 o liquidado cujo veredito do texto (ou do cru final, na Ficha) é de outra classe
volta à leitura e o UPSERT troca resultado e odd juntos
([o caso](docs/casos/CASOS_CAPTURA.md)). Visto **uma** vez (1win 381894004, Ellen [Eu]). Falta:
- **Medir a base:** diff `captura_crua` (cru mais recente, `ficha.derivar`) × `bilhetes` por
  classe de resultado, todas as casas viradas e todos os donos, só leitura. Precisa de leitura
  de produção, que o modo auto barrou em 11/11 (pedir ao Feca). As achadas corrigem sozinhas na
  próxima captura de cada conta, menos as com correção humana de `resultado`.
- **Casa que não escreve `→ X` no Status** (texto sem veredito) e print: a reliquidação
  continua invisível nelas. Listar quais são antes de concluir que "está coberto".
- **Primeira reliquidação real depois do deploy:** conferir no log `reliquidação: N bilhete(s)`
  (pré-dedup) ou `virada: reliquidação` (Ficha) e a linha trocada no banco.

### 2.4 Caixa: o que a varredura da s453 deixou aberto (14/11/2026). **VIVA, medida**

Consertado na s453: fuso do "hoje" (`_hoje_caixa`), liquidada antes da ativação
(`liquidadas_corte`, só Caixa ligada daqui em diante), Stake SportBet com perna anulada.
Fica, por ordem de dinheiro:
- **Kalshi: venda e liquidação fora de yes/no somem do lote** (`app/kalshi.py` ~283-312,
  428-431) e a ordem gravada aberta fica aberta para sempre: Feca 413105 (US$ 29,96, a
  divergência de +29,98 desde 02/11) e Jaao26 (+39,90 constante desde 03/11, não provada). Os
  `alertas` do sync não são gravados em lugar nenhum: persistir antes de tudo.
- **Tardia já liquidada:** aposta feita E liquidada antes da ativação, capturada depois, conta
  o P/L (Gabriel MyStake darlyf 04/11: 5 apostas, −200). Prova possível: `aposta_em` (confirmar
  o fuso) no lugar de `criado_em`.
- **Ficha recusa e a IA nunca conclui, em silêncio** (arrudex 14/11: 20bet 69437421, 69437500,
  69438021 e Thunderpick C2293869/890/891/903/930, C2292237 sem linha; Jonathan Stake 687220975).
  `ficha_virada` = `ia` sem `extracao_log` depois: precisa de contador/alerta por conta.
- **10 Caixas ligadas antes da `liquidadas_corte`** com o defeito D1 (Gabriel Thunderpick
  laurabianchi146 −300; Jonathan Superbet viniga03 −250,84; Feca Pinnacle +216,24; Jonathan Bet365
  sandroquadros +202,39; Jaao26 GoldeBet +102,50 e 7Games +50; Ewanderson OnaBet −25; Jonathan
  Betfair Vanessa +13,28; Jaao26 Bet365 Vinicius +13,23). Onde já houve Ajuste, está absorvido;
  onde não, a próxima conferência acusa e o Ajuste resolve. Não recalcular para trás.
- **Famílias latentes de "a conferir" com retorno que o dinheiro prova** (0 caso vivo hoje):
  Cloudbet LOSS com retorno > 0 e WIN que não fecha (`_resultadoCB`); 3et Lose com retorno e Win
  que não fecha (`_resultadoET`); 1win status 2 com bônus de múltipla (`_resultadoTP`, Jaao26
  343965882); DEX (`_resultadoDX`); Sportsbet.io cashout (`_resultadoSBI` + `sbi.py:160`);
  Thunderpick cashout/cancelamento/múltipla com perna void (C2291370 vai prender se ganhar);
  20bet formatador atrás do adaptador (`_resultadoVV` × `vv.py:139`); BetBy `cashed out`.
  **MyStake/Tivo `Result 3 || ret 0 → L` decide pelo rótulo** (`_resultadoTV`): Result 3 com
  WinAmount > 0 viraria L. Regra única: o dinheiro decide (0 → L, = stake → V, fórmulas, senão
  W @ retorno ÷ stake), como o `_resultadoCW`.
- `_caixa_criado_iso` faz `.date()` de datetime UTC (captura noturna vira o dia seguinte).
- Thunderpick "Cancelled by player" (7 de outubro, Gabriel) gravadas L: o cru não diz se a
  stake voltou. Jonathan CopaWin 707567/707953 HL com odd 0,5 (P/L igual, cosmético).

## 3. Decisão do Feca pendente


### 2.4b Caixa com câmbio cruzado: o que ficou aberto (s477). **VIVA, medida em parte**

A Caixa de conta USDT com casa que liquida em EUR (Thunderpick do `arrudex`) passou a
converter na leitura (`_caixa_projetar(cruzado=…)`, regra no docstring). Ficou:

- **Bolso de câmbio ignora o cruzado.** Com `eventos` o cruzado é desligado de propósito:
  o bolso por moeda não tem onde pôr a linha de câmbio. Hoje o bolso USDT do Arruda não vê
  as apostas em EUR. Decidir com o Feca/Gabriel se o euro parado entra no bolso EUR.
- **As 4 apostas gravadas como USDT** (ids 465275, 465276, 465282, 465283, 18 e 19/11,
  `origem='extracao'`). Stake 18,2x igual à das apostas EUR do mesmo dia, então
  provavelmente são euro; sem prova, NÃO foram regravadas: o cruzado as converte pelo dia
  (efeito ~3 USDT). Conferir no extrato da casa.
- **Tolerância de 1%** é escolha, não medição. Reavaliar com as primeiras conferências.
- **~41 USDT** entre a simulação (511,61) e a conferência dele (552,81): dado ou cotação
  da casa. Só o extrato da Thunderpick decide.
- Conta **BRL** com aposta em moeda estrangeira (Jaao26 Stake.com/Shuffle, arrudex 20bet)
  segue sem cruzado; nenhuma tem Caixa ligada (medido em 13/12/2026).
### 3.0b Dólar e "≈ R$" da carteira Polymarket sem ponto de milhar (s433). **VIVA**

`fmtUSD` e `fmtBRLsub` (`index.html`, bloco Carteira da Polymarket) usam `toFixed` e imprimem
`$ 1192,72` e `≈ R$ 6464,54`. O R$ com `toFixed` fura o `UI_REFERENCE §5`; o dólar é a exceção
documentada (§5.3), mas sem milhar. Anterior à s433, mantido no redesenho para não misturar.
Decisão: trocar os dois para o milhar com ponto (`$ 1.192,72`, `≈ R$ 6.464,54`).

> Medido, com o número na mão, e parado esperando qual dos caminhos seguir. Nenhum destes é
> dúvida técnica.

**O invariante #8 do `CLAUDE.md` manda conferir com um comando que não detecta o caso (s360).**
A regra diz *"Confira com `git show --stat` depois de commitar; se levou arquivo alheio,
registre no `STATUS.md` e siga"*. O `--stat` lista o arquivo compartilhado como "um arquivo
que eu editei", e está certo: o hunk do outro está **dentro** dele. Aconteceu duas vezes no
mesmo dia, nos dois sentidos, entre a sessão de filtros e a de custos, e as duas conferiram
com o comando que a regra manda. O que detecta é `git show <sha> -- <arquivo>`, e só compensa
nos arquivos que duas sessões tocam ao mesmo tempo; o `app/static/dash/index.html` é o caso
exemplar, porque todo mundo bumpa `?v=` nele.
**Decisão:** trocar (ou complementar) aquela linha do invariante #8. Não mexi porque regra
vinculante é do Feca, e a sugestão veio de outra sessão.

**Duas regras novas saíram da mesma coordenação e ainda não têm lugar canônico (s360):**
- **Bump de `?v=` só vale junto com o código que ele anuncia.** Bump adiantado anuncia código
  que ainda não subiu, e quem carregar a página nessa janela guarda o arquivo velho sob a
  chave nova, permanentemente. É pior que bump nenhum. Medido: dois bumps subiram num commit
  antes do código deles, e foi preciso bumpar de novo para fechar a janela.
- **Decisão do dono relatada por outra sessão não é autorização.** A sessão de custos recusou
  remover as três telas do menu com base num recado desta sessão, e a recusa está certa: o
  Feca descobriria uma tela removida numa conversa em que não mandou remover. Informação de
  segunda mão orienta o recorte do trabalho; não autoriza o ato.

**Duplicatas da s356 — os 2 grupos que o script se RECUSA a decidir sozinho:**
- **Mbappe, Bet365/Feca/Taliacoelho01, 09/07.** `#48767` resolvida **W** (P/L +300,00) contra
  `#48771` resolvida **L** (−100,00). Mesma stake, mesma odd, mesma descrição, mesma extração,
  **as duas sem código** — não há no sistema nada que desempate, e escolher no escuro é
  inventar dado. Precisa da memória do Feca ou do extrato da casa.
  → `python scripts/reparar_duplicatas_codigo_fantasma.py --manter <id> --aplicar`
- **Nathan Potter, Betfair/Jonathan/vanessadiasdevargas, 01/07.** `#45567` **W** (+160,42)
  **sem** código contra `#47568` **L** (−200,53) **com** o código do robô
  (`O/25272582/0000921`). Aqui a régua do repo aponta (*fonte determinística manda*, e a órfã
  nunca dedupou), mas a escolha troca um W por um L e muda o P/L do Jonathan em **−R$ 360,95**:
  é decisão do dono, não do script.
- ~~Duplicatas na conta de demonstração `realtrial`~~ **DECIDIDO na s356: fica como está**
  (*"realtrial n tem importancia algumo, so deixar com esta"*). São 201 linhas que o
  `--incluir-demo` removeria, e elas voltariam na próxima importação de qualquer jeito,
  porque o export anonimizado randomiza o código. **A lição que fica, essa sim válida:** foi
  esse randômico que contaminou a primeira medição da bet365 (23 letras finais que a casa
  não usa, contra as 3 reais). Dado sintético na mesma tabela do dado real **entra em toda
  medição que ninguém filtrou** — separe por `dono` antes de concluir qualquer coisa.

**Badminton (s245) — medido, não aplicado (aguarda decisão do Feca):**
- ~~2 bilhetes em `Outro`~~ **CORRIGIDO na própria sessão** (ids 125105/125106 → `Badminton`) via `scripts/corrigir_esporte_bilhete.py` (novo), que **reusa `atualizar_bilhete`** em vez de rodar UPDATE cru — assim a trilha em `correcoes` é gravada (2 linhas, `esporte: Outro → Badminton`) e a assinatura é reavaliada (não muda: `esporte` ∉ `_SIG_COLS`). Base do Feca: **19 → 21** bilhetes de badminton, P/L do tipster **Bad Milton** 169,67 → **547,17** (+377,50 = os dois W que estavam fora do esporte). Varredura por nome de atleta + faixa de mercado não achou **nenhum outro** badminton escondido em `Tênis`/`Outro` na base do Feca; os 18 "candidatos" que o filtro pegou são todos legítimos de **times** (eBasket, Rugby, Basquete) — a fronteira que a regra nova já declara.
- **Superbet não emite esporte/liga no texto do bilhete. ✅ VIVA (s261).** `formatTicket` (`extensor/content.js:1034` — a linha `:911` que esta pendência citava é de outra função hoje) manda data, stake, odd, status e seleções, e **nenhum `Esporte (casa)`**; o grep dessa string no `content.js` só acha `:1292`, `:1457` e `:3148`, todos de outras casas. Fecharia o buraco de **todos** os esportes dessa casa, não só badminton — mas exige ler os nomes dos campos no JSON de `/user/{id}/tickets` (F12 → Network). Não há fixture de Superbet no harness.
- **Categoria (não esporte):** 5 bilhetes Betano de 10–11/06 com `Over 78.5 Pontos [dupla v dupla]` estão em `Player Props` — é total da **partida**, então `Pontos` (`MASTER_APOSTAS §6`); e 9 bilhetes em `Games` onde o mesmo §6 manda `Sets`.

**Achados de performance da s217 — medidos, não corrigidos (decisão do Feca, um por vez):**
- **`sims=10000` fixo mesmo com a base cheia. ✅ VIVA (s261)** — as 3 chamadas seguem lá: `charts/overview.js:320`, `charts/gestao.js:488`, `charts/performance.js:1081`. As chamadas passam `10000` explícito, o que **atropela** a escala adaptativa que o `_calcPValueMCraw` tem por dentro (`n>10000 → 3000`). Com 30.851 linhas são ~308 milhões de iterações por cálculo, duas vezes. Fora da thread principal a tela não trava mais, mas o valor ainda leva **~1 minuto** para chegar (conferido no demo com 24.000: os cards ficaram girando bem depois do render). Cair para ~2.000 sims em base grande resolveria — **muda número exibido** (p95/p99 e p-value), então exige antes/depois medido na mesa e aval do Feca.
- **`/uso/tokens` responde 500** em produção (visto ao cronometrar as rotas do feed). **NÃO-MEDIDA, mas a s261 achou uma causa candidata na leitura do código:** `uso_resumo` (`repository.py:2571` e `:2573`) monta `NOW() - $1::interval` e passa a **string** `"30 days"`. Com o cast explícito o Postgres resolve `$1` como tipo `interval`, e aí o asyncpg exige um `timedelta` — string levanta `DataError`. Isso explicaria um 500 **constante**, não intermitente. **O contraste está no mesmo arquivo:** a purga da lixeira (`:2367`, escrita depois) usa `NOW() - ($1 || ' days')::interval`, e a concatenação mantém `$1` como texto — é a forma segura, e a rota de tokens ficou na antiga. **Nenhum teste cobre `uso_resumo`**, o que é o motivo de ninguém ter percebido. **Provar antes de mexer:** basta um `SELECT NOW() - $1::interval` com `"30 days"` contra qualquer Postgres — se levantar `DataError`, é isto; se passar, a causa é outra e o palpite morre aqui.
- **A casca `/app` carrega 3 iframes e os 3 puxam `/dashboard/data`. ✅ VIVA (s261)** — as 3 chamadas conferidas: `inicio.html:483`, `index.html:3504` e `dash/assets/js/data.js:4`. `/inicio`, `/` (Extração) e `/dashboard/`, cada um montando o feed inteiro no servidor (3 × 11,6 MB por abertura). Um cache compartilhado entre os frames (ou o feed servido uma vez pela casca) cortaria 2/3 do trabalho.
- **Deep-link a frio monta a tela vazia. ✅ VIVA (s261).** Abrir `/app#dash/metrics` sem cache local: a casca chama `showPage('metrics')` antes de o `buildHTML` existir, `_lastPage`/`_lastPageSig` já ficam marcados (`app.js:459`), e o **caminho frio** do `loadData` (`app.js:1233-1250`) chama `buildHTML()` + `applyAparencia()` e **nunca** `renderPage` — o `showPage` seguinte volta cedo pelo `if(id===_lastPage&&sig===_lastPageSig)return` (`:458`). A tela fica com os `—` do markup. **O caminho quente já faz certo** (`:1225`, `if(_lastPage)renderPage(_lastPage)`), o que dá o formato do conserto: espelhar essa linha no ramo frio. **Pré-existente**, não veio da s217.

### 3.1 Solidez — o redesenho do KPI. `TURBO 19/07 #15/#16`. **Já tentado e revertido.**

O gate de rentabilidade e a separação "força do sinal × tamanho de amostra" foram
implementados (`1923052`) e **revertidos no mesmo dia** (`9394553`): o rumo estava errado —
o gate rebaixava a "Baixa" um tipster sólido (11 de 12 meses positivos) por um drawdown
normal, justo o que o KPI existe para não fazer. Precisa de **sessão dedicada de
redesenho**, não de um ajuste de peso. O propósito do KPI (mede ROBUSTEZ, não lucro) é a
premissa que o redesenho tem de respeitar.

### 3.2 Bet365 modo texto — **pausado por decisão do Feca**

O card fechado não expõe o detalhe. Segue pausado; não reabrir sem pedido.

### 3.3 O botão "Atualizar dados" mente na página pública `/tipsters/<slug>` (s276). VIVA.

O item está na §2 (é da varredura da s261). A decisão é de produto: esconder o botão no modo público
(com rótulo "atualiza a cada 5 min") ou deixar o refresh furar o cache com teto por slug.

### 3.4 O que o handoff `Contas e Parceiros Opção A` pede e ficou fora (s330). **Em parte superado pelo v2 (s331)** — o menu `⋯` saiu (os três botões voltaram para a linha) e `Sincronizando` deixou de existir no vocabulário.

As 5 fases estão aplicadas. Três pontos ficaram de fora **de propósito**, e nenhum é
dúvida técnica — os três são decisão de produto.

- **`Duplicar cadastro` e `Transferir de parceiro` no menu `⋯`.** O handoff lista os dois
  como itens do menu, mas **não existe nada por trás deles** no app: não há rota, não há
  função, não há tela. Item de menu que não faz nada é pior que item ausente, então o
  menu entrou com `Ver extrato da conta` e `Excluir conta…`, que são reais. Implementar
  qualquer um dos dois é feature nova, não hierarquia — e "Transferir de parceiro" mexe em
  `parceiro`, que entra na assinatura (`_assinatura`): exige recalcular o hash na mesma
  transação, senão o histórico duplica inteiro.
- **Tag `Sincronizando`.** Está no vocabulário fechado de `tagConciliacao` e **não é
  emitida por ninguém**: o app não publica "extração em curso" por conta. Fica no mapa
  para o dia em que houver a fonte ser uma linha, e não um rótulo novo inventado na linha.
- **`Contas por casa` e `Custos por fornecedor` saíram da página** (s330, rev. 2). O
  contador por casa já vive no cabeçalho de cada grupo da lista, e o custo por fornecedor
  tem casa própria no Dashboard (`Fornecedores & Parceiros` / `Custos de Contas`). Se
  algum dos dois voltar, a pergunta a responder antes é *o que ele diz que a lista já não
  diz* — foi por não responder isso que os dois viraram enfeite.

### 3.6 Duas medidas do handoff v2 que a escada do SHELL_SPEC não tem (s331). VIVA.

O handoff pede **título 19px** e **eyebrow 9px**. Nenhuma das duas existe na escada do
`SHELL_SPEC` (9 · 10 · 11 · 13 · 14 · 15 · 18 · 22), e o `check-tokens` barra px literal
nesses selectors de propósito — foi assim que o título virou 30px na s80d.

- **Título:** ficou em `--text-xl` (22px). O degrau abaixo é `--text-lg` (18px). Mexer
  aqui muda o topo de **todas** as telas, o Dashboard incluído, porque o `SHELL_SPEC`
  amarra `.pagehead-title` a `.page-title`. A parte do handoff que carregava o argumento
  (sair do azul) já foi feita na s330.
- **Eyebrow:** ficou em `--text-xxs` (10px). 9px em `--ink-soft` fica **abaixo** do piso
  de 9,5px que a Escada de Tinta — a regra-mãe que o próprio handoff cita — exige do
  papel *Label*.

Decisão de produto: descer o título para 18px em todo o app, ou manter 22. Não é dúvida
técnica.

### 3.5 O log de extrações repete `100%` em quase toda linha (s330). VIVA.

**Isto é a queixa do handoff que continua de pé**, e a tentativa de resolvê-la na s330
foi desfeita por resolver a coisa errada: o painel virou `Pendências`, e ele não é uma
fila de tarefa — é o **histórico de extrações**, o RAIO-X. Rótulo errado é pior que
rótulo repetido, então o rename saiu inteiro.

O problema real permanece: num log de 40 linhas, ~37 imprimem `100%` de confiança.
Número que quase nunca varia deixa de ser informação e vira textura, e a linha que
importa (a que traz `82%` e `pendência`) não se destaca de nada.

**O que NÃO fazer:** trocar o nome do painel; filtrar o log por padrão (esconde
histórico, que é o produto daquela tela). **Caminhos plausíveis, nenhum medido:**
imprimir a confiança só quando ela **não** é 100%, deixando a coluna vazia no caso
rotineiro; ou manter as 40 linhas e dar peso visual só às que têm pendência. Decisão de
produto — a coluna é do RAIO-X, que também vive na tela de Extração.

### 3.7 O tradutor determinístico virou pré-condição de DUAS casas, não de uma (s332). VIVA.

Medição de 08/09 ([`ESTUDO_PRECIFICACAO §7`](docs/ESTUDO_PRECIFICACAO_2026.md#7-revisão-de-08092026-s332--o-que-aconteceu-depois-de-a-e-c)):
as correções A e C fecharam o vazamento **fixo** (aquecedor de US$ 173 para US$ 12,5/mês)
mas o custo **variável** por bilhete subiu 12 % (R$ 0,078 para R$ 0,087). Com isso a
escada do §4 do estudo não fecha só com a Bet365 determinística: Pro e Operação ficariam
em 12 % de margem bruta.

- **Bet365 + Betano = 64,3 % da conta e 58 % dos bilhetes por IA.** Com as duas, a escada
  fecha em 41–64 %.
- **A Fase 0 já tem massa:** `sombra_rotulos` acumulou 13.965 pares em 21 casas em 13 dias
  (Bet365 8.691, Betano 2.065). Não falta amostra.
- **Decisão do Feca:** abrir a Fase 1 do [`PLANO_TRADUTOR_DETERMINISTICO`](docs/PLANO_TRADUTOR_DETERMINISTICO.md) pelas duas
  casas, ou só pela Bet365 e remedir depois.

> **Cuidado que a própria s332 ensina:** o `_BILHETES_POR_CHUNK = 6` da s301 acertou o que
> mirava (output e latência) e piorou o custo variável, porque cada pedaço relê o manual
> inteiro (`cache_read` por chamada de 156k para 231k). Toda otimização daqui em diante
> precisa declarar **qual** custo ela mira e medir o outro depois.

### 3.10 O prompt de sistema: três hipóteses testadas, três negativas (s336). FECHADA como medição, aberta como decisão.

O prompt de sistema é **45.904 tokens de masters mais 11.055 da Bet365**, relidos uma vez
por pedaço. Isso é **US$ 123/mês só de `cache_read` dos masters**, um terço da conta. Eu
apostei que boa parte fosse gordura. **Não é.** As três hipóteses baratas morreram:

| Hipótese | O que se mediu | Economia |
|---|---|---|
| Aparato editorial (rodapé de versão, ponteiro para caso, link) | **19 linhas em 8 arquivos** | **US$ 0,76/mês** |
| Cada casa carregar só os esportes que vê | a Bet365 usa **24 de 22 seções** | **US$ 7,30/mês** |
| Cortar os esportes de nicho | quebraria 4,4 % dos bilhetes | US$ 26/mês, inaceitável |

`build_system` manda o **arquivo cru, verbatim** (`app/prompts.py`), e mesmo assim quase
tudo ali é regra. **Os masters estão densos, não inchados.**

> **Fatiar por chamada está fora, e o motivo é o cache.** Todas as casas compartilham o
> mesmo prefixo de 45.904 tokens, e é isso que faz a releitura custar US$ 0,30/MTok em vez
> de US$ 3,00. Dar a cada casa um prefixo próprio multiplicaria as escritas de cache e o
> aquecedor só aquece um. **Mover conteúdo entre os dois breakpoints também não economiza
> nada:** os dois são lidos em toda chamada.

#### O que sobrou para decisão humana, e não é urgente

**A desproporção entre peso e volume**, que é achado de manutenção, não de custo:

| Esporte | % dos bilhetes | % do `MASTER_ESPORTES` |
|---|---|---|
| Futebol | **49,9 %** | 0,8 % (117 tokens) |
| Múltiplos | 23,3 % | 0,7 % |
| **Badminton** | 2,4 % | **25,2 %** (3.917 tok) |
| **Dardos** | 2,0 % | **29,5 %** (4.592 tok) |
| **Atletismo** | **0,01 %** (2 bilhetes na base inteira) | **7,3 %** (1.130 tok) |

Dardos, Badminton e Atletismo são **62 % do arquivo para 4,4 % dos bilhetes**.

**Isso provavelmente está certo**: o tamanho segue a AMBIGUIDADE, não o volume. Futebol
resolve em 117 tokens porque é óbvio; badminton inverte a ordem do nome e dardos tem
`legs`, `sets` e `180s`. Mas o **Atletismo com 1.130 tokens para 2 bilhetes em toda a
história** merece uma olhada de quem mantém o arquivo, e vale US$ 3/mês.

#### A única alavanca grande que sobrou, e ela tem preço

**Compilar os masters**: enviar ao modelo uma forma operacional compacta e manter o
documento completo para humanos. Levaria os 45.904 para talvez 20 mil, uns US$ 55/mês.

**Custo real disso:** cria uma SEGUNDA fonte de verdade, contra o invariante nº 1
(*"o app LÊ os masters, nunca escreve"*) e a regra de propagação. Toda categoria nova
passaria a ter dois lugares para atualizar, e o segundo é o que o modelo lê. É a família
do defeito que a camada fina existe para não repetir.

**Decisão do Feca**, e a minha recomendação é **não fazer agora**: o tradutor tira a IA do
caminho e torna o tamanho do prompt irrelevante para a parte que ele cobre. Comprimir o
manual para depois não precisar dele é trabalhar duas vezes.

### 3.9 O output que o parser descarta: medido, e menor do que a estimativa (s336). VIVA.

**A estimativa que eu dei ao Feca estava alta e está corrigida aqui.** A conta offline
(TSV real contado no `count_tokens`, que é gratuito) deu **70,8 % do output descartado**,
o equivalente a ~US$ 110/mês. O experimento controlado, com 4 chamadas reais sobre 6
bilhetes de Bet365, mostra que o número verdadeiro é **bem menor e muito ruidoso**.

O desperdício são **duas coisas de naturezas opostas**, e só uma é removível de graça:

| | O que é | Tamanho medido | Dá para cortar? |
|---|---|---|---|
| **Preâmbulo** | raciocínio bilhete a bilhete ANTES do bloco | 935 a 2.227 chars, varia 2,4× entre rodadas | **não sem risco** |
| **Notas** | análise escrita DEPOIS do bloco | 518 a 1.497 chars | **sim, de graça** |

**As notas não têm como melhorar o que já foi decidido** — elas vêm depois da resposta.
Já o preâmbulo é cadeia de raciocínio, e a s301 já viu que tirar espaço de deliberação
piora a extração.

**Duas medições que fecham o caminho e valem por si:**

1. **`claude-sonnet-4-6` NÃO aceita prefill de assistente.** A API responde
   `This model does not support assistant message prefill. The conversation must end
   with a user message.` Então a técnica clássica de forçar o início da resposta com a
   cerca ```` ```tsv ```` **está fora**. Fica registrado para ninguém tentar de novo.
2. **`stop_sequences=["\n```\n"]` funciona e é seguro.** Nas duas rodadas com ele o
   texto depois do bloco foi a **zero**, o `stop_reason` veio `stop_sequence`, e **o TSV
   saiu IDÊNTICO ao das rodadas sem ele, nas 4 execuções**.

⚠️ **A costura:** `_extract_tsv_rows` casa `` ```tsv\n(.*?)\n``` `` e **exige a cerca de
fechamento**, que a sequência de parada NÃO devolve na resposta. Quem implementar tem de
remontar a cerca antes de parsear, senão o parser devolve `[]` e a extração inteira some
sem erro — a família do §179 (chunk sem bloco ```tsv).

**Quanto vale:** as notas somam ~260 tokens por chamada. Com o ritmo atual (~2.240
chamadas/mês) isso é da ordem de **US$ 9/mês**, não os US$ 110 da estimativa. É barato de
fazer e não tem risco medido, mas **não é a alavanca que eu tinha anunciado** — a
economia grande continua sendo o tradutor e a barreira.

**Decisão do Feca:** ligar o `stop_sequences` (ganho pequeno, risco medido como zero, mas
mexe no caminho quente da extração) ou deixar para quando outra coisa já for tocar ali.

### 3.8 O MASTER é silencioso em 4 pontos, e a IA improvisa em 76,7 % das releituras (s333, ampliado na s336). VIVA.

> ⚠️ **Este item cresceu.** Ele começou como "a notação da linha partida", que continua
> abaixo e é a maior das quatro. A medição da s336 mostrou que o problema é geral, não de
> um mercado: → [`PLANO_TRADUTOR §II.9`](docs/PLANO_TRADUTOR_DETERMINISTICO.md#ii9-o-gate-da-fase-3-é-impossível-como-está-escrito-s336)

**Medido sobre 8.255 leituras da sombra: em 76,7 % delas a IA descreveu de forma
DIFERENTE algo que ela já tinha descrito.** No maior mercado da base (`Gols + -`, 4.123
leituras) a instabilidade é **100 %**, com doze formatos para a mesma seleção.

Isso tem duas consequências que valem mais que a economia de token:

1. **O gate da Fase 3 do tradutor é impossível como está escrito** ("< 1 % de divergência
   contra a IA"): o teto de acerto de qualquer tradutor determinístico contra este juiz é
   **~23 %**. A régua tem de passar a ser o MASTER, não a IA.
2. **A base tem a mesma aposta descrita de doze formas.** Não quebra o P/L, mas envenena
   leitura por descrição e a dedup de bilhete **sem código**, que compara descrição.

**As quatro decisões, por tamanho:**

| # | Decisão | Leituras que resolve | Status |
|---|---|---|---|
| **A** | Notação da linha: `Over` × `Mais de`, ponto × vírgula, forma da linha partida | **~5.000** | ✅ **FECHADA (s336)** |
| **B** | O objeto (`Gols`, `Pontos`, `Escanteios`) é obrigatório na descrição? | ~700 | ✅ **FECHADA (s336)** |
| **C** | Prop de SIM/NÃO: o rótulo entra na descrição, e em que forma | ~100 | aberta |
| **D** | Escopo de tempo: onde e como o período aparece | ~60 | aberta |
| **D′** | Escopo de TIME: `Time da Casa - …` / `Time Visitante - …` na descrição | **~480** | aberta (s386) |

> **A D′ é a gêmea ESPACIAL da D, e ela é a maior das duas por quase dez vezes.** Medido em
> 23/09: só em `Total de Cartões - 3 Opções` são **480 de 637 blocos (75,4 %)** com o
> qualificador de time, e a IA escreve o escopo **na descrição** (`Under 2.0 Cartões - Time
> da Casa`). O `_QUALIFICADORES` do tradutor **descarta**, e o `CASA_BET365 §9` diz que
> qualificador *"entra na descrição conforme o master, mas não muda a categoria"* — o
> comentário do código confundiu as duas coisas.
>
> ⚠️ **Isto já ESTÁ ACONTECENDO** em rótulos que estão no mapa: `Time Visitante - Total de
> Escanteios - 3 Opções` resolve por `total de escanteios` e sai sem o escopo. Não é
> pendência de cobertura, é descrição incompleta em produção.
>
> As duas pedem a mesma coisa do motor — um campo *"o qualificador entra na descrição,
> nesta forma"* — e por isso entram juntas, nunca como linha de tabela.
> → [`PLANO_TRADUTOR §II.10`](docs/PLANO_TRADUTOR_DETERMINISTICO.md#ii10-a-múltipla-s386-2309--e-o-que-o-motivo-do-fallback-estava-escondendo)

#### A e B, como o Feca decidiu em 09/09

1. **Linha asiática → sempre o QUARTO DE LINHA.** `Over 2.25 Gols`, nunca `Over 2.0,2.5`.
   **A recomendação que eu tinha dado era outra, e estava errada:** eu otimizei para "zero
   conversão no tradutor" e perdi o argumento que decide. Medido depois, **a Bet365 é a
   ÚNICA casa que manda as duas linhas** (2.207 blocos); as outras 21 já mandam `2,25`
   direto. Manter a forma dela faria a MESMA aposta ser descrita de dois jeitos conforme
   a casa, que é a inconsistência que esta frente existe para matar.
2. **Decimal da descrição é PONTO.** A vírgula do `MASTER_OUTPUT §12.1` vale para as
   colunas numéricas, e o motivo dela (a planilha em pt-BR ler ponto como milhar) não
   alcança texto. O item 5 do checklist do §19 dizia "decimal com `,`" **sem escopo**, e
   foi corrigido.
3. **O objeto é obrigatório, sempre.** `Over 2.5 Gols`, nunca `Over 2.5`, mesmo quando o
   esporte torna óbvio: "é óbvio" é julgamento, e julgamento refeito a cada leitura é a
   origem medida da variação.

**Aplicado:** `MASTER_DESCRICAO §10.1` (as duas regras) e **§10.1.1** (novo, a linha
asiática) · `MASTER_OUTPUT §19` item 5 (escopo) · `descricao_check` passou a derivar a
média **exata** das duas linhas do bloco, senão toda descrição de asiática da Bet365
reprovaria em `linha-fora-do-bloco`. Média errada continua reprovando, com teste para os
dois lados e prova por mutação. **Um teste antigo foi INVERTIDO** de propósito
(`test_media_de_linha_asiatica_partida_e_pega`), com o motivo escrito nele.

Fechada cada uma, ela entra no `MASTER_DESCRICAO`, o `descricao_check` ganha a checagem
positiva e o tradutor implementa. **Nenhuma linha de código do tradutor deveria ser
escrita antes da A**, senão ela é escrita contra um alvo que ainda vai mudar.

---

#### A (detalhe): a notação da LINHA PARTIDA

Medido na sombra: das 538 divergências de número entre tradutor e IA na Bet365,
**520 (96,7 %) são notação, não valor**. O `MASTER_DESCRICAO` mostra `Over 2.5 Gols`
(decimal com **ponto**) e **não diz nada sobre linha partida**. Sem regra, a IA escreve o
mesmo caso de três jeitos:

| A casa manda | A IA escreveu | O tradutor escreve |
|---|---|---|
| `Menos de 2.5,3.0` | `Under 2,5/3,0` | `Under 2.5,3.0` |
| `Menos de 4.0,4.5` | `Under 4,25` (média) | `Under 4.0,4.5` |
| `Menos de 3.0,3.5` | `Under 3.25` (média, com ponto) | `Under 3.0,3.5` |

**Decisão do Feca:** qual é a forma canônica. Três candidatas, e a escolha vale para os
dois lados (a IA passa a ser corrigida pelo MASTER, o tradutor passa a ter contra o que
conferir):

- **`3.0,3.5`** (as duas linhas, vírgula) — é o que a casa manda e o que o tradutor copia.
- **`3.0/3.5`** (as duas linhas, barra) — mais legível, e a barra não colide com decimal.
- **`3.25`** (a média) — mais curta, e **o sistema já a rejeita** (ver abaixo).

**A terceira já é ERRO hoje, e isso não é opinião: foi medido.** `checar_fidelidade`
exige que todo decimal da descrição exista no bloco cru daquele código, e `4,25` não
existe num bloco que diz `Menos de 4.0,4.5`. Rodando o gate contra os casos reais da
sombra:

| Descrição que a IA escreveu | `descricao_check` |
|---|---|
| `Under 3.0,3.5 [KRC Harelbeke v RFC Mandel Utd]` | passa |
| `Under 2,5/3,0 Gols [CD Coopsol v Juventud Huracán]` | passa |
| `Under 4,25 Gols [Auckland United (F) v …]` | **erro · `linha-fora-do-bloco`** |
| `Under 3.25 Gols [Wiener Sportclub (F) v …]` | **erro · `linha-fora-do-bloco`** |

**E o bilhete `FR8047691271I` aparece na sombra escrito dos DOIS jeitos** (`Under 3.0,3.5`
duas vezes, `Under 3.25 Gols` uma). Mesmo bilhete, mesma casa, mesmo dia: é a família do
"a IA acertou nas duas últimas e o banco ficou com a primeira", agora medida na notação.

> **Correção de uma afirmação minha da mesma sessão:** eu escrevi que a forma média
> quebraria HW/HL. **Não quebra.** O `_LINHA_PARTIDA_RE` (`repository.py:472`) aceita
> quarter (o ramo que casa decimal terminado em 25 ou 75), e toda média de duas
> meias-linhas consecutivas cai em
> `.25` ou `.75`. O que ela quebra é o gate de fidelidade, acima — argumento mais forte,
> e conferido.

Fechada a regra, ela entra no `MASTER_DESCRICAO` e o `descricao_check` ganha a checagem
positiva (hoje ele só reprova o que não está no bloco; não exige uma forma). Enquanto não
fechar, **não conte as 520 linhas de notação como divergência do tradutor** — não são.
→ [`PLANO_TRADUTOR_DETERMINISTICO §II.8`](docs/PLANO_TRADUTOR_DETERMINISTICO.md#ii8-a-sombra-medida-s333-0909--e-os-três-achados-que-mudaram-o-desenho)

### 3.11 O `_BILHETES_POR_CHUNK` trocou o pedaço GORDO pelo pedaço NUMEROSO (s376). VIVA, medida.

A s301 mediu que chunk grande faz o modelo deliberar em voz alta e perder linha, e pôs o
teto de 6 bilhetes por pedaço. O defeito que ela mirava era real e o conserto funcionou
(saída por bilhete de 761 para 202 tokens).

**O que ninguém mediu é o outro lado.** Antes, o `_MAX_CHUNKS = 4` travava o número de
pedaços, então o pedágio do manual era **constante por lote**. Com o teto por bilhete ele
virou **linear no tamanho do lote**: 100 bilhetes pagavam 4 manuais e hoje pagam 17.

Medido nas três janelas do `ESTUDO_PRECIFICACAO`:

| | Estudo | Agora |
|---|---|---|
| Pedaços por chamada | 3,28 | **4,85** (cauda até 103) |
| `cache_read` por chamada | 157 k | **297 k** |
| Chamadas de 17+ pedaços | 0 % da conta | **20 %** |

O `cache_read` explica **93 %** do aumento de 31 % no custo por bilhete, e metade dele é
este fator (a outra metade é o manual ter crescido, §3.12).

**Os dois extremos têm defeito e ninguém mediu o meio.** A s301 comparou 6, 12 e 23
bilhetes por pedaço olhando só saída e tempo; falta a mesma tabela com o `cache_read`
dentro. **Decisão do Feca:** abrir a medição do ponto ótimo (é um experimento controlado
sobre fixture congelada, não mexe em produção) ou esperar o tradutor, que tira a chamada
do caminho e torna a pergunta irrelevante para a parte que ele cobrir.

> Cuidado herdado da própria s332: toda otimização daqui precisa declarar **qual** custo
> ela mira e medir o outro depois. Esta é a terceira vez que uma mira acerta e a vizinha
> piora em silêncio.

### 3.13 O Haiku 4.5 — **ENCERRADO por medição nos dois papéis testados (s386, 24/09).**
> **Fechamento (s386, 24/09, US$ ~10 de experimento, worktree `exp/s386-custo-haiku`).**
> Critério gravado ANTES de rodar: o Haiku serve num papel se a diferença PAREADA de erro
> de significado contra o Sonnet, nos mesmos blocos, tiver teto de 95% <= 1 p.p. Medido em
> 720 blocos NOVOS de 10 donos, erros confirmados à mão contra o texto:
> - lendo tudo: **+3,5 p.p. [1,9; 5,0]**;
> - lendo só o que o tradutor não resolve: **+7,8 p.p. [5,2; 10,6]**.
> Com o Sonnet refazendo o que o Haiku errou, o fluxo fica em 5,1% de erro e poupa só
> US$ 0,0024/bloco. Os erros que nenhum gate pega são de sentido: time trocado, confronto
> inventado, perna perdida, "jardas de recepção" virando "jardas". A hipótese só reabre com
> fato novo (outro modelo, outra tarefa, como print).
> → registros em `_backups/experimento_s386/teste_73c526267066/`, runner
> `scripts/experimento_s386.py` (no branch).

> ⚠️ **Este item já esteve fechado com dois números FALSOS.** A versão anterior dizia que o
> Haiku "perdeu 8,7 % dos bilhetes e inventou 19 códigos". **Os dois eram defeito da minha
> bancada, não do modelo.** Remedido com a bancada corrigida: ele perde **zero** e inventa
> **zero**. Fica registrado porque documento errado fecha porta para a próxima sessão.

Bancada corrigida (`scripts/bancada_modelos.py`): 300 blocos, lotes de 6 blocos
**consecutivos de extrações reais**, `parceiro` real, juiz determinístico.

| | Sonnet 5 | **Haiku 4.5** | Sonnet 4.6 |
|---|---|---|---|
| Linhas devolvidas (de 300) | 300 | **300** | 294 |
| **Bilhete perdido** | 0 | **0** | **6** |
| **Código inventado** | 0 | **0** | 0 |
| Coluna comida (TAB vazio) | 0 % | 6,0 % | 0,3 % |
| **Descrição fora do MASTER** | 0 % | **25,7 %** | 0,7 % |
| Descrição infiel | 9,0 % | 12,9 % | 10,9 % |
| Custo do mesmo teste | US$ 4,83 | **US$ 0,75** | US$ 4,91 |

**O único bloqueio real é a descrição, e ela é 97 % FORMATO.** Classificados os 37 erros de
uma amostra: `over-under-pt` 24 (escreve *"Mais de 1.0 Cartões"* onde o MASTER manda
*"Over"*), `decimal-virgula` 12, e **1** de conteúdo. Ele entende o bilhete; escreve no
dialeto errado. É a mesma coisa que a IA fazia antes das decisões A e B da s336, quando a
conformidade em produção era 58 % e foi para 99,2 % só com regra escrita no MASTER.

**Duas correções determinísticas o colocam ao lado do Sonnet, a metade do preço (~R$ 1.000
por mês), e as duas valem por si — ver `4.6`.** Nenhuma delas envolve modelo.

> **O porém estratégico, e ele é o que decide a ORDEM:** o normalizador de descrição é 80 %
> do que o tradutor faz. Se vamos escrever código determinístico para compor descrição,
> isso **é** o tradutor — e ele custa **zero** token nas linhas que cobre, contra os 0,5x do
> Haiku. Construir o normalizador para viabilizar o Haiku é fazer a parte difícil e ficar
> com o prêmio pequeno.

**Decisão do Feca**, e ela só faz sentido depois do `4.6`: remedir os três modelos com os
normalizadores no caminho e deixar o número decidir. Se o Haiku empatar, são R$ 1.000/mês.

**NÃO MEDIDO em modelo nenhum: print e PDF.** É tarefa de visão, 70 % do custo dela é
saída, e é justamente onde o Haiku economizaria mais. Volume medido em `4.7`.

### 3.12 O manual cresceu 31 % e ninguém paga a conta explicitamente (s376). VIVA, medida.

Todo pedaço de toda chamada relê os masters inteiros. Medido no `git`, masters mais
`CASA_BET365`:

| | Bytes |
|---|---|
| 26/07/2026 | 128.648 |
| 26/08/2026 | 148.889 |
| 20/09/2026 | **168.751** |

O efeito aparece no `cache_read` **por pedaço**: 47,9 k → 61,2 k tokens (+28 %); na
Bet365, 49,4 k → 65,4 k. Cada seção nova é correta em si, e é cobrada de todo usuário em
toda extração.

**Isto não é pedido para cortar MASTER.** O `§3.10` já mediu que eles estão densos, não
inchados, e que as três hipóteses baratas de poda morreram. O que falta é o **orçamento**:
hoje uma seção entra sem ninguém dizer quanto ela custa por mês.

**Decisão do Feca:** adotar uma linha no gate de docs que imprima o tamanho somado dos
masters e o custo mensal implícito (é aritmética sobre `uso_tokens`, já temos as duas
pontas), para que o número apareça na hora de escrever, não três meses depois numa
auditoria.

---

### 3.17 Quanto o tipster CONSEGUIU passar, e não só quanto passou (s377). VIVA, medida.

Pedido do **Germano** em depoimento gravado (20/09, áudio 5; transcrição em
[`docs/marketing/depoimentos/`](docs/marketing/depoimentos/DEPOIMENTOS.md)). São **duas**
frentes, e a medição diz que elas têm viabilidades diferentes.

> *"Você diz que a stake era 300. A sua aposta média é 280. Então por que você não está
> apostando a sua stake toda? Porque eu não estou conseguindo pegar a stake toda por causa
> da liquidez. Aí você consegue medir a liquidez daquele grupo."*

**(a) Liquidez do grupo: falta o DADO, não o cálculo.** A comparação é trivial (stake-alvo
declarada × stake média efetiva por tipster), mas a stake-alvo **não existe na base**.
`tipsters.stake_min`/`stake_max` estão no schema desde a Fase B da auto-atribuição e
seguem **vazios em 100 % dos donos** — medido em 20/09: 0 preenchidos de 43 (realtrial),
34 (Feca), 34 (arrudex), 22 (Jonathan), 21 (germano) e 20 (Diogo). Não há UI para
preencher. Então o trabalho é: campo de stake-alvo no cadastro do tipster (em **unidade**,
que é como o tipster publica, e a tela já tem o switch R$/u), e a métrica sai de graça.

**(b) Juntar a mesma aposta feita em contas diferentes: o dado JÁ EXISTE e o fenômeno é
frequente.** Medido por `(dono, data, descricao)` com mais de um `parceiro`:

| Dono | Bilhetes | Grupos | Linhas envolvidas | % da base |
|---|---|---|---|---|
| germano | 1.670 | 49 | 103 | 6,2 % |
| Jonathan | 13.715 | 652 | 1.387 | 10,1 % |
| Feca | 37.296 | 1.580 | 3.315 | 8,9 % |

**O problema não é agrupar, é o CRITÉRIO — e a amostra já mostra os três modos de errar.**
Agrupando só por data e descrição aparecem grupos com **3 linhas em 2 contas** (duas na
mesma conta: ou é reentrada legítima, ou é duplicata), com **odds distintas** (mesma
seleção em Bet365, BigBet e icebet é o caso que o pedido quer somar; a mesma seleção
apostada em dois momentos com odd diferente talvez não seja) e com stakes que não parecem
da mesma ordem (`200,00 + 4,00`).

> ⚠️ **Não é a régua de duplicata, é a inversa dela.** A dedup exige stake, odd e descrição
> batendo os TRÊS; aqui o alvo é justamente juntar apostas de **stake diferente**
> (R$ 250 + R$ 200 = R$ 450). Usar uma régua no lugar da outra soma aposta que não é a
> mesma e infla o quanto o tipster "conseguiu passar".

**O que segura o risco:** a métrica é **derivada, nunca persistida** — como o `calcular_pl`.
Agrupar errado dá número errado na tela, e não escreve nada no banco.

**Decisão do Feca:** vale construir? Se valer, (a) é pré-requisito de (b) para a leitura
fazer sentido ("passou 450 de uma stake-alvo de 600"), e a ordem natural é campo primeiro,
agrupamento depois, com o critério nascendo de uma amostra que ele mesmo olhe.

---

### 3.14 O boost da Lottu nos outros donos (s379). **FECHADA por medição: não há dívida.**

Ficou aberta por vinte minutos, até a pergunta do Feca (*"quem mais vem usando a lottu?"*)
obrigar a medir em vez de supor. **Ninguém além do Feca perdeu dinheiro com o boost**, e a
prova é barata: o bloco antigo só imprimia a linha `odds_boost` **quando havia boost**, então
a `sombra_rotulos` responde sozinha.

| Dono | Blocos com boost | Ganhos | Dinheiro em jogo |
|---|---|---|---|
| Feca | 8 | 6 | R$ 1.170,93 — **já reparado** |
| Jaao26 | 3 códigos | **0** | nenhum |
| Ewanderson1 | 1 (`8077203`, e nem virou linha) | **0** | nenhum |

**O bônus só vira dinheiro em `WON`**, e fora do Feca todos os bilhetes com boost perderam.

**Os outros três donos não podem ter boost**, e a data prova: o boost aparece na casa em
**13/09/2026**, e realtrial parou em **02/08**, Jonathan em **21/07** e WilliamOliveira em
**26/08** — todos antes. A `sombra_rotulos` também não tem um bloco sequer deles.

> A régua que fechou isto serve para a próxima casa: quando o bloco cru só imprime a marca
> **na presença** do fenômeno, a sombra vira censo, e medir custa uma query.

### 3.15 As 198 descrições `Mercado Especial - REVISAR` da Lottu (s379). VIVA — e são **dois** defeitos, não um.

A soma fecha exata, e cada metade tem causa própria:

**(a) 11, do Feca — seleção vazia no Criador de Apostas.** Nasceram com a perna sem texto (o
defeito consertado na 0.7.17) e a IA preencheu os três campos com `REVISAR`.

**(b) 187, do WilliamOliveira — o DETALHE nunca chegou.** Captura única de **26/08**, e as
187 linhas estão **sem data, sem esporte, com `REVISAR` na descrição e todas travadas em
`aberta`**, com `resultado` nulo. Têm código, stake e odd (que vêm da lista); falta
exatamente o que só existe em `GET /bet/{_id}`. É a parte cara da Lottu, uma chamada por
bilhete — e o `roboLTPassive` já avisa por toast quando isso acontece, mas o aviso morreu
na tela de quem capturou. **São 187 de 205 abertas dele em toda a base**, ou seja, o
contador de abertas desse dono é quase todo este defeito.

**Recapturar não conserta (a):** o `ON CONFLICT` nunca atualiza `descricao` fora de
`origem='sync'`. **Mas (b) é diferente e mais barato:** linha `aberta` tem `data`, `odd` e
`stake` refrescados por qualquer reenvio, então **uma recaptura da conta dele, agora que o
detalhe sobe certo, resolve a maior parte** — sobra só a `descricao`, que segue congelada.

**O script de (a) não pode carregar um de-para de mercado** (`BOTH_TEAMS_TO_SCORE_YES` →
"Ambos marcam"): isso é trabalho do `MASTER_APOSTAS`, e um dicionário escondido num script
de reparo seria um segundo vocabulário fora dele. O caminho limpo é reapresentar os blocos à
IA pelo caminho normal de extração e gravar por `PATCH`.

### 3.16 Os R$ 46,35 que sobraram na Caixa da Lottu (s379). VIVA, do Feca.

Depois do reparo do boost, a Caixa projeta R$ 5.272,98 e a casa mostra R$ 5.226,63.
**Não é boost**: não há aposta aberta na Lottu (conferido na API), nem cashout, nem anulada
na janela, e as 58 liquidadas batem uma a uma.

Sobram duas explicações, e nenhuma é do Sharpen: movimento **fora do esportivo** (cassino,
depósito ou saque não lançado) ou o **saldo inicial de R$ 500,00**, redondo, digitado à mão
em 02/08 sem ter sido lido na tela. É o que o botão **Ajuste** existe para resolver, e a
decisão é do Feca depois de olhar o extrato da casa naquela data.

---

### 3.18 Frente 01 (MASTERs): publicar ou não, e nove decisões de regra (s387/s389). VIVA.

A auditoria dos MASTERs está pronta e **não publicada**: worktree `Planilhador-masters-s387`
(branch local `auditoria/masters-s387`), entrega em `_backups/auditoria_masters_s387/`
(comece por `06_resumo_para_fernando.md`). O patch `TUDO_contra_main_263ce9d.patch` aplica
limpo no main de 29/09. Verificação independente: `_backups/frente01_verificacao_2026-09-25/`.

**Para publicar, o Feca decide:**
1. A camada s386 (`patches/00_…`), que é base da frente. Sem ela, o G11 sai.
2. As mudanças de significado do `03_diff.md`: G01 (a Betano deixa de inverter), G04 (odd
   ausente = coluna vazia), G05 (meia em múltipla = W), G12 (1º quarto = Pontos), G16
   (`_INSTRUCAO`) e o código (gate de handicap partido, rótulo de meia, V exato, HW só com
   linha partida, data de referência em Brasília).
3. O replay do G16 e dos MASTERs, com teto (proposta: US$ 12). Mudança de prompt não se prova
   por teste estático.
4. Junto com o contrato de 4 campos, entra o `F01_teste_contrato_quarto_de_linha.patch`, ou o CI
   quebra.

**Decisões de regra (detalhe e exemplos em `05_decisoes_pendentes.md`):** D1 `Múltiplos` para
3+ jogos do mesmo esporte · D2 handicap de sets (`Sets` × `Handicap`) · D3 comparativo entre
times (objeto × `H2H`) · D4 `games` × badminton · D5 qual instante é a data · D6 forma do total
de time, `3` × `3.0`, confronto por perna no bet builder · D7 props de jogador no futebol ·
D8 `Boxe`, `Futsal`, `Hits` · D9 freebet. D1 e D6 travam o tradutor no fluxo.

### 3.19 Viabilidade econômica do fluxo de IA: tradutor + Sonnet sem pensamento (s386, 24–29/09). VIVA, medida.

**Tudo no worktree `Planilhador-exp-s386`, branch `exp/s386-custo-haiku`. Nada na main.**

**Medido (Bet365, 902 blocos NOVOS, 7 donos, fluxo completo pelo `/extrair` real):**

| | Sonnet com pensamento (produção) | Sonnet sem pensamento |
|---|---|---|
| Erro de significado, confirmado à mão | 0,7% [0,2–1,4] | 0,9% [0,4–1,7] |
| Falso negativo em 30 "sem erro detectado" | 0 | 0 |
| Retorno ao caminho atual | 16 blocos | 55 blocos |
| **Custo por bloco** | **US$ 0,00397** | **US$ 0,00308** |

Sem pensamento é ACEITÁVEL pelo critério pré-registrado (diferença pareada -0,3 a +0,8 p.p.).
`normalizar_forma` no portão (` @ `→` v `, Mais/Menos de→Over/Under) derruba o retorno para 21
blocos: **projeção** de US$ 0,00193/bloco, sem erro novo.

**Por usuário, 30 dias (25/08–24/09), R$/mês:** Feca 798 hoje → 377 no fluxo novo; Gabriel
739 → 425; Jonathan 487 → 202. A projeção só troca a Bet365 (tradutor rodado nos blocos reais
de cada um); as outras casas ficam com o gasto histórico, e são **60–75% do que sobra**.
Ninguém passa de 6.420 apostas/mês: as faixas de 8 e 10 mil são extrapolação linear
(R$ 498–529 e R$ 622–662). **Com o fluxo novo, um usuário de 6 mil custa mais que qualquer
plano do estudo** (o maior, R$ 149, cobre 15 contas; eles têm 29–44).

**A maior alavanca que sobrou, grátis de medir:** 42–67% das leituras Bet365 dos usuários
pesados são RELEITURAS de código já gravado, e o UPSERT descarta o significado que elas
produzem (não atualiza esporte/aposta/descrição fora de `sync`). Reusar o significado gravado
e ler só os números por código: projeção de mais 42–67% na Bet365 deles. Não implementado.

**Decisão do Feca já tomada (24/09, no experimento):** o mercado de total de UM time preserva
a qual time se refere; nome do time quando a fonte permite identificar, senão Casa/Visitante,
nunca apagar. Está no `MASTER_DESCRICAO §12.5.1` do branch.

**Decisões do Feca pendentes:**
1. Integrar à main as mudanças do branch. As de MASTER/CASA mudam também o caminho de hoje:
   §10.1 (a linha é copiada), §12.5.1, §12.2.1 (prop de sim/não do jogador), CASA_BET365 §9.
   ⚠️ A s387 tem patch de MASTER próprio (`Planilhador-masters-s387`): conciliar os dois.
2. `Chutes no Gol`/`Desarmes`/`Faltas` × `Player Props` (MASTER_APOSTAS §3 x CASA_BET365 §9).
3. Múltiplos do §2 × as correções manuais do dono (7 de 7 foram Múltiplos → esporte único).
4. Categoria das props de NFL/MLB "X (Mais de/Menos de)": é a maior família que o tradutor
   ainda manda ao modelo no formato atual.

**Próximos passos (em ordem):**
1. Ligar o tradutor ANTES do contrato no `/extrair` (hoje ele só roda em sombra) e medir em
   sombra na produção.
2. Releitura sem IA na Bet365: medir em sombra, grátis.
3. Betano no mesmo desenho: é a maior das outras casas.
4. Custo real dos bots de tipster: não está no `uso_tokens` (sohprops, SoChutes e outros
   aparecem com US$ 0).

**Lacunas declaradas:** print e texto sem código não se separam no `uso_tokens` (sem marca de
imagem); o `realtrial` (6,6 mil apostas/mês, US$ 0 de IA, parado em 13/09) tem origem
desconhecida; a primeira captura de cliente novo (histórico de até 3 anos) não entra no custo
mensal; impostos, infra, suporte e preço não medidos ou não decididos.
→ registros em `_backups/experimento_s386/` (`fluxo_6488ed625136`, `teste_73c526267066`),
runners `scripts/experimento_fluxo_s386.py` e `scripts/reavaliar_s386.py` (no branch).

### 3.20 A sombra de NÚMEROS com o Haiku 5.5 (s407). **VIVA — no ar, só armazenando.**
Pergunta do Feca: *"se eu trocar o Sonnet pelo Haiku, o que vai para o banco continua
certo?"*, com o critério *"stake, odd e resultado 100% iguais; descrição não importa"*.
A sombra agora guarda, por aposta, as quatro versões (Sonnet bruto/final, Haiku
bruto/final, o Haiku passado pelos MESMOS fiscais determinísticos) em `sombra_numeros`, e
os TSVs inteiros em `sombra_tsv`. Leitura: `python scripts/relatorio_sombra_numeros.py
--desde <data>`. Candidato trocado para `claude-haiku-5-5` a pedido do Feca (11/10), com
preço novo em `_PRECOS` e a tabela de prompt longo (> 100K tokens, 5x) cobrada por chamada.
Railway conferido pelo Feca em 11/10 (print das 21 variáveis do serviço `extrator`): não
existe `SOMBRA_MODELO` nem `SOMBRA_MODELO_PCT`, então vale o default do código, Haiku 5.5 em
100% das extrações.
**Falta:** só o relatório, e ele **roda quando o Feca pedir** (decisão dele, 11/10: *"eu peço
o relatorio quando for hora. apenas armazene."*). Até lá a sombra só grava.
**Lacunas declaradas:** linha sem código não é comparada (contada à parte); a sombra não
repesca, então o custo real do Haiku fica entre o dele e o dele mais a repescagem; no
sequencial com continuação a sombra lê uma vez só (marcado em `titular_continuou`).

### 3.21 (*) Fica para depois, por decisão do Feca (s409, 11/10). **NÃO mexer, NÃO medir.**
Os dois saíram do replay do fiscal que passou a ler a linha `Retorno:`
(`docs/PROJETO_FICHA_SHARPEN/medicoes/medir_fiscal_retorno_linha.py`).
- **(*) Lottu:** 6 apostas com odd que não fecha o retorno (ex.: `7,455` gravada, casa pagou
  `4,97`; P/L R$ 1.170 acima do pago). Eram o boost de 30% a 50% que a casa calculava errado na
  época; **o Feca já corrigiu na conta**, e a casa está fora do ar. **Rever só se a Lottu voltar
  a ser usada.**
- **(*) Folga de 0,5% do fiscal (`bate()` em `repository._veredito_do_retorno`) e o caso
  Novibet `347813`:** W @ 1,001, stake 51,00, retorno 51,05, que o fiscal lê como V porque testa
  V antes de W com folga de R$ 0,10 (P/L −R$ 0,05). **Rever depois da Ficha.**

### 3.22 Tipster padrão da conta (s438, 01/11/2026). **VIVA, anotada pelo Feca**

Conta que é toda de um tipster só pede um tipster padrão aplicado às apostas NOVAS (Ficha e IA).
Medido: o Gabriel marca toda aposta da Shuffle como `Coxadoido`, à mão, de 1 a 9 por dia de 09/10 a
31/10 (cerca de 100 marcações em `correcoes`), e remarcou as 109 em 01/11 depois de recapturar. O
"Sugerir tipsters" e a casa dedicada só agiam no clique; desde a s488 rodam sozinhos no fim do
processamento, o que pode já resolver este caso: medir antes de construir. Decisão do Feca: anotar, sem data.

### 3.23 O usuário ensina a casa nova ao Sharpen (02/12/2026). **F1 NO AR, 15 pacotes (3.24 a 3.35, e o #8 da Jack)**

Desenho em [`docs/PROPOSTA_ENSINAR_CASA.md`](docs/PROPOSTA_ENSINAR_CASA.md). Build especial do
SharpenUp para contas liberadas (Gabriel, Arruda, Jonathan), gravação guiada por IA a partir do
`tools/recon_casa.js`, aviso no `TELEGRAM_ALERTA_*` e auditoria aqui. Já decidido pelo Feca:
build especial, produção direta com as 4 travas, aviso no Telegram, custo revisto depois de 3 casas.
**No ar desde o deploy `161b172` (02/12)**; skill `/sharpenup-ensino` + `tools/auditar_pacote_ensino.py`
prontos (F3 sem os vereditos, que esperam a F2). **Desde 03/12 é uma extensão à parte, o New Bookies [Sharpenup]**
(`newbookies/`, conta pelo login do sharpen.bet, convive com o SharpenUp; decisão 5 da proposta).
**Liberados em 04/12:** Gabriel, Jonathan e arrudex (pedido do Feca); **o Feca em 09/12** (tinha
ficado de fora). **Provado em 04/12** (Gabriel,
New Bookies 1.0.0): o Chrome manda o cookie do sharpen.bet para a extensão, a seção "gravando"
roda numa casa e o envio chega com o aviso no Telegram.
**Régua das 3 casas:** pacote #1 (VelvetSpin, Gabriel, 40 respostas): espelho Altenar, amostra
suficiente para REGISTRO; a IA guia **não foi chamada** (US$ 0,00 em `uso_tokens`,
`caminho='ensino'`), ele enviou direto. Achado: o gravador apaga todo campo `name` (nome da
seleção e dos times também, não só da pessoa); para espelho não pesa, para plataforma nova tira
o texto do mercado da amostra. **Falta, do Feca:** decidir D4. **Falta medir:** a orientação da
IA numa gravação em que ela seja usada. Pacote #2 (Chute da Sorte, Gabriel, 13 respostas):
plataforma própria, amostra com aberta, ganha e perdida mas sem múltipla; a IA guia de novo **não
foi chamada** (US$ 0,00). Pacote #3 (Superscore, Gabriel, 8 respostas, 09/12): **espelho da Chute
da Sorte** (3.26), então a amostra mínima (2 ganhas) bastou para REGISTRO; o gravador passou
pelos 7 filtros da tela, que é o roteiro certo. **Custo não medido:** `GET /uso/tokens` devolveu
500 em produção para `dias=1`, `7` e `30` (09/12), então o `caminho='ensino'` ficou sem leitura.
Pacote #4 (Super Beteiros, Gabriel, 4 respostas, 09/12): plataforma nova (OddsIQ, 3.27), e a conta
tem **1 aposta só** (Gabriel confirmou): a gravação já era o histórico inteiro, e pedir outra não
traria nada. O que faltava (fim da lista, vocabulário de aberta e perdida) saiu do **JS público do
site**, sem conta: para conta nova, ler o bundle é o caminho quando a amostra não cresce. Custo da
IA guia também não medido (mesmo 500). **Atrito medido:** o Feca precisa baixar o pacote à mão,
logado como admin; o Chrome do Claude estava deslogado e a auditoria parou até ele entrar.
Pacote #5 (Betbluff, **Feca**, 18 respostas, 09/12): espelho Altenar (3.28), e a 1ª amostra com
ganha, perdida e aberta liquidadas de verdade (17 triplas), que virou a fixture do harness sem
bilhete de irmã. Baixado pelo Chrome do Claude, logado (`/admin/ensino/5`): o atrito acima
sumiu quando a sessão do navegador estava ativa. **Custo da IA guia MEDIDO no banco** (09/12,
leitura direta, contornando o 500 do `/uso/tokens`): **nenhuma linha** com `caminho='ensino'` em
`uso_tokens`, para dono nenhum. Nos 5 pacotes a IA guia nunca foi chamada: US$ 0,00.
Pacote #6 (Deu Sorte, Gabriel, 7 respostas, 10/12): plataforma nova (3.29), e a gravação só
pegou a aba **Em aberto** (`?status=pending`, 9 apostas): nenhuma liquidada. De novo o **JS
público** respondeu o que faltava (de-para de status, o token, o código do card e a tabela de
242 mercados), sem pedir regravação. 1º pacote lido direto do banco pelo `#N`
(`auditar_pacote_ensino.py 6`), sem o Feca baixar nada. Custo da IA guia medido no banco
(10/12, leitura direta): ainda **nenhuma linha** com `caminho='ensino'`; US$ 0,00 nos 6.
Pacote #7 (DonBet, **arrudex**, 20 respostas, 13/12): espelho da MyStake (3.30), e a **1ª vez
que a IA guia foi chamada**: 2 linhas em `uso_tokens` (`caminho='ensino'`, Sonnet 5, 13/12),
**US$ 0,0147** no total. Ela **não levou a uma amostra completa**: o popup ficou em "0 com cara
de aposta" com a lista de apostas aberta na tela, e o tester perguntou ao Feca se tinha feito algo
errado. **Causa provável (achado):** o gravador entra só na **janela de topo**
(`chrome.scripting.executeScript` sem `allFrames`), e o histórico da família BetConstruct
nasce num frame (é por isso que o `tv_inject.js` roda com `all_frames`). O `messagetosport` que
entrou foi só o polling do cupom (`{"Bets":[]}`). Para espelho não pesa (o motor sai das rotas
irmãs e dos prints); para plataforma nova servida em iframe, o pacote volta vazio. **A decidir:**
gravar com `allFrames: true` no New Bookies.
Pacote #8 (Jack, **Feca**, 3 respostas, 13/12): casa **já no ar** desde a 0.7.59 (4.0m), então
não havia o que implementar. **Confirma o achado do #7:** de novo BetConstruct, "0 com cara de
aposta", e só a janela de topo gravada (carteiras e o canal do CRM). IA guia: 1 chamada,
**US$ 0,0036** (`caminho='ensino'`, Sonnet 5). **Vazamento:** `?authToken=<uuid>` na URL do
canal do CRM (`…ft-crm.com/…/pusher/…`) e o `UserProfileId` das carteiras passaram pela limpeza
e pelo auditor. Corrigido na s477 (`recon_casa.js`: `authToken`/`token`/`jwt`/`secret` no crivo
de credencial, que agora vale também para campo de corpo, e `user_id`/`player_id`/`customer_id`/
`userprofileid` no de identidade; `auditar_pacote_ensino.py` acusa "token na URL"), com mutação
nos dois testes. **New Bookies 1.0.1**: quem grava com a 1.0.0 ainda deixa passar.
Pacote #9 (Betaro Bet, Gabriel, 11 respostas, 15/12): espelho Altenar (3.31), com amostra
liquidada de verdade (1 W com bônus, 2 L; a aba de abertas veio vazia), e a fixture é dado da
própria casa. IA guia **não foi chamada** (zero linhas `caminho='ensino'` depois de 13/12),
custo US$ 0,00. **Vazamento (não acusado pelo auditor):** o `GET api.koraigaming.com/bonus/balance`
entrou com o SALDO da conta (`data.real`, `data.total`), e o `WidgetAuth/SignIn` com
`encryptedPlayerId`/`encryptedExtId`. Nada disso foi para a fixture (só a resposta da lista). **A
fazer:** `real`/`total`/`balance` e `encrypted*Id` no crivo do `recon_casa.js` + o auditor, com
mutação, como na s477. O pacote se apaga sozinho em 14/01/2027.
Pacotes #10 (Craque VIP, Gabriel, 7 respostas) e #11 (Acerta Gol, Gabriel, 20 respostas), os
dois em 16/12: **espelhos da Oddsturbo** (Solutiplay, 3.32), achados pela rota `apostas?aba=` e
pelas chaves idênticas, não pelo rodapé. Amostra de 7 múltiplas cada, abertas e perdidas, sem
ganha. 1ª vez que o **caminho** da Solutiplay foi visto (`/api/conta/apostas`). O Gabriel subiu
as duas casas também por PRINT no mesmo dia, e o print serviu de conferência do card: os 14
`code` batem com a API, menos um erro de OCR (`7LSHWHKG` × `7LSWWHKG`). Nenhum dado pessoal
achado pelo auditor nem na leitura do 1º item. IA guia **não chamada** (nenhuma linha
`caminho='ensino'` depois de 13/12): US$ 0,00. Os pacotes se apagam sozinhos em 30 dias.
Pacote #12 (Jogano, **Feca**, 20 respostas, 26/12): o 3º espelho da Oddsturbo (3.33). Rota,
paginação e abertas completas (8 múltiplas); **nenhuma resolvida** (a aba veio vazia), o que só
não trava porque a plataforma já é conhecida. Nada pessoal. IA guia **não chamada**: US$ 0,00.

Pacote #13 (Weiss, **Feca**, 22 respostas, 28/12): espelho Altenar (3.34), com aberta, ganha e
perdida. O gravador viu só a lista compacta; 10 das 12 apostas têm detalhe porque o Feca abriu uma a
uma. Nada pessoal.

Pacotes #14 e #15 (Ivibet, **Jonathan**, 81 e 135 respostas, 30/12): a mesma conta gravada duas vezes,
espelho da Vave (3.35), com aberta, ganha e **cashout**. O auditor acusou token: eram 3 JWT de websocket
que valiam 60 segundos (já vencidos) e o `hittoken` do Yandex, que é contador de visita. O JWT passou
pela limpeza do gravador porque veio no **corpo** (`resposta.token`).

Pacote #17 (Betako, `betako.space`, **Gabriel**, 8 respostas, 02/01/2027): **sem amostra.**
A conta tem 0 apostas ("Nenhuma aposta ainda"); as "6 com cara de aposta" eram o caminho `/perfil/apostas`. Plataforma
desconhecida, telas em Next.js (`text/x-component`) e um JSON só, `/api/extrato?before=` (cursor `nextBefore`).
**Vazamento:** resposta em texto era gravada crua (e-mail e saldo do usuário). Corrigido na s491, **New Bookies
1.0.2**; o pacote foi apagado do banco. **Falta:** entregar o zip 1.0.2 a quem grava.
Pacote #16 (**a mesma Betako**, **Jonathan**, 21 respostas, 31/12): **tem a amostra**, e estava no banco sem ninguém
processar. `GET /api/esportes/bets` (sem parâmetro), 4 simples com aberta, ganha e perdida, dinheiro em centavos
(`stakeCents`, `creditedCents`), código `code` de 10 caracteres; sem múltipla e sem sinal de paginação. Gravado com a
versão antiga: trazia nome e e-mail do usuário e o saldo (`/api/saldo`, JSON, que a 1.0.2 **ainda não** limpa: é o item do
`balance` do pacote #9). IA guia: 2 chamadas, **US$ 0,0593**. Casa implementada por ele (3.36); pacote apagado do banco em 02/01, com aval do Feca.

### 3.24 Velvetspin (`velvetspin.io`), ensinada pelo Gabriel em 04/12/2026 (pacote #1). **No SharpenUp 0.8.1, falta a 1ª captura real**

Veio pelo New Bookies (3.23). Auditoria (`/sharpenup-ensino`): nenhum dado pessoal escapou; o
histórico é o `POST /api/WidgetReports/widgetExpandedBetHistory` do gateway
`sb2bethistory-gateway-altenar2.biahosted.com`, `integration=apuesterapido4` (é da plataforma, não
da marca, como o `24games1` da 99play), paginado por `pageNumber`/`pageSize` com fim em
`isLastPage`. Sport frontend em `api.velvetspin.live`. **É REGISTRO, não implementação**: o
`vb_inject.js` reconhece a casa pelo caminho e aprende o `integration` (`CASA_99PLAY` §1.1); o
molde é o commit `42a24c4` (99play, 12ª Altenar). A amostra só tem 3 apostas ABERTAS (2 triplas e
1 dupla, `status 0`): basta para o espelho, cujo adaptador já cobre ganha/perdida. A validação é
a 1ª captura real do Gabriel. Pacote some em 30 dias (`ensino_pacote.apagar_em`).
**Registrada no SharpenUp 0.8.1 (s473, 04/12)**, grafia da base `Velvetspin`, versão mínima 0.8.1,
em `CASAS_COM_FICHA` e em `PRINT_LIBERADO` (como 99play e Oddsturbo). **Falta:** (a) a 1ª captura
do Gabriel, com ganha e perdida lidas na tela; (b) `_casaConectavel('Velvetspin')` provado em
produção; (c) sair do `PRINT_LIBERADO` e entrar nas 3 listas da Ficha (`CASA_VELVETSPIN §14`).
Achado de passagem: o aviso "sem entrada no mapa de autodiagnóstico" do `audit_sharpenup` sai para
TODA casa: ele procura `const diag = {` e o `content.js` monta o mapa no `_diagRodada()`.

### 3.25 Chute da Sorte (`br-chutedasorte.com`), ensinada pelo Gabriel em 04/12/2026 (pacote #2). **No SharpenUp 0.8.2, falta a 1ª captura real**

Auditoria (`/sharpenup-ensino`): nenhum dado pessoal escapou (o `/api/conta` veio com nome, CPF,
e-mail e telefone redigidos). Grafia da base `Chute da Sorte` (1 conta em `parceiros` e
`casas_meta`, nenhum bilhete): nome com espaço, então confira a chave de runtime do `content.js`
(o caso da Jogo de Ouro, s256). Histórico: `GET /api/my-slips?filtro=todos` no próprio domínio,
`{next, items}`, paginado por cursor `antes=<id do último>` até `next: null` (12 bilhetes da conta
em 2 páginas de 10). Filtros da tela: `abertos`, `ganhou`, `perdeu`, `cashout`, `cancelado`,
`devolvido` (os três últimos vazios na conta). Bilhete: `id` numérico (8 díg.) e `code` de 8
caracteres; `result` `open`/`won`/`lost`; `stake`, `payout`, `payoutPotential` em REAIS com
decimal (310 × 2,81 = 871,1); odd `priceFinal` (há `pricePre`); `groups[].legs[]` com `market`,
`label`, `result`; data do evento em `groups[].startsAt`; `turbo`, `freeBet`, `bonusStake`,
`earlyPayout` e `cashoutValue` existem e vieram nulos. A conta só tem simples (Gabriel, 04/12).
**Implementada no SharpenUp 0.8.2 (s473, 04/12)**: `cds_inject.js` (busca a frio só com o cookie,
cursor `antes=` até `next: null`), `formatTicketCDS`/`roboCDSPassive`, adaptador `cds` da Ficha
(12 crus reais aceitos, 10 mutações detectadas), harness `casos/chutedasorte.mjs` com as 3
respostas reais (7 mutações, 6 detectadas, a 7ª inócua), versão mínima 0.8.2, `CASAS_COM_FICHA` e
`PRINT_LIBERADO`. **Falta:** (a) a 1ª captura do Gabriel, conferindo no card que o código é o
`code` (assumido, como a Oddsturbo); (b) `_casaConectavel('Chute da Sorte')` em produção; (c) sair
do `PRINT_LIBERADO` e entrar nas 3 listas da Ficha (`CASA_CHUTEDASORTE §14`).

**Aberto da s483 (24/12/2026), para a próxima versão da extensão:** o `_resultadoCDS`
(`extensor/content.js`) devolve "sem amostra (a conferir)" ANTES de imprimir o `payout`. Quando a
Ficha recusa ou falta termo, a IA e o gate de odd/resultado ficam sem o valor pago, e foi assim que
a `GX6RHZ29` entrou W @ 5,26. Imprimir o retorno nesse ramo dá ao `_veredito_do_retorno` o número
que falta. O caso medido já é da Ficha; isto é a rede para formato ainda não visto. Junto: `result`
`void` tem 3 amostras (simples, `payout` = stake) e o adaptador ainda o recusa.

### 3.26 Superscore (`superscore.pro`), ensinada pelo Gabriel em 09/12/2026 (pacote #3). **No SharpenUp 0.8.3, falta a 1ª captura real**

Auditoria (`/sharpenup-ensino`): nenhum dado pessoal escapou (o `/api/conta` veio com nome, CPF,
e-mail, telefone, username e nascimento redigidos; o saldo e o `id` UUID da conta vieram, mas
ficam fora da lista). **Mesma API da Chute da Sorte** (3.25): `GET /api/my-slips?filtro=…` no
próprio domínio, `{next, items}`, os mesmos 7 filtros e o mesmo `/api/conta`. Das 47 chaves da
lista, **nenhuma nova** contra as fixtures `chutedasorte.*`; as 5 que faltam são `groups[].now`
(placar ao vivo, só na aberta). Amostra: 2 simples ganhas (`79KGCXX8` basquete, `EB33QKRV`
futebol), `payout` = stake × `priceFinal` no centavo; conta criada em 07/12, sem aberta, perdida,
múltipla ou cashout. **É REGISTRO, não implementação:** `/sharpenup-casa Superscore` em modo
espelho, ensinando o host ao `cds_inject.js` e ao `content.js`, com a fixture
`superscore.todos.json` tirada do pacote. A validação é a 1ª captura real do Gabriel. Pacote
some em 30 dias (`ensino_pacote.apagar_em`).
**Registrada no SharpenUp 0.8.3 (s474, 09/12)**: grafia da base `Superscore`, mesmo `cds_inject`,
`formatTicketCDS` e adaptador `cds`; `CASAS_COM_FICHA` e `PRINT_LIBERADO`; versão mínima 0.8.3;
harness `casos/superscore.mjs` (fixture real + 1 perdida SINTÉTICA declarada, porque o contrato
cobra W e L; mutação do host do inject detectada). **O card mostra o código com hífen**
(`79KG-CXX8`, os 2 prints de 09/12) e a API sem: a captura grava sem, como a Chute da Sorte (que
já tem ~30 bilhetes capturados assim, logo a irmã está VIVA e o `code` é o do card). **Falta:**
(a) a 1ª captura do Gabriel; (b) o par da `EB33-QKRV`: a Migração B' não a adota (print em 08/12,
evento em 09/12), reparo por `scripts/reparar_duplicatas_codigo_ocr.py` com olho humano; (c)
sair do `PRINT_LIBERADO` (`CASA_SUPERSCORE §14`).
**No ar (09/12, `00f805a`):** `_casaConectavel('Superscore')` true, controle negativo false, `/casas`
com a casa em `captura`. **Aviso ao grupo publicado** (09/12, mensagem 5448, `589adcb`, com o
"pode mandar" do Feca): Superscore, Chute da Sorte, Velvetspin e Oddsturbo, como nota da 0.8.5
(a Betbluff e a Superbeteiros já tinham saído no aviso da outra sessão, `a8e7153`).

### 3.27 Superbeteiros (`superbeteiros.com`), ensinada pelo Gabriel em 09/12/2026 (pacote #4). **No SharpenUp 0.8.5, falta a 1ª captura real**

Auditoria (`/sharpenup-ensino`): nenhum dado pessoal escapou (a lista não traz identidade; o
gravador apagou os `name` de time e seleção, de novo). **Plataforma OddsIQ** (`oddsiq.com.br`, que
hospeda logos e é o "portal"): rotas `/bets/c/_api/<portal>/…` com portal `tUuW9kA9YkC-`, código
`OQ-XXXX-XXXX`. Nada no repo a conhecia. Outra casa OddsIQ tende a virar REGISTRO pelo `<portal>`.
Histórico: `GET /bets/c/_api/<portal>/v2/apostas?limite=50`, `{apostas: [...]}`. **Não pagina:** o
JS do site (`chunks/0qirxk_s5wyi-.js`, `let $=50`) pede uma vez só e pagina na TELA, 10 por vez
(`SETTLED_PAGE`). Sem sinal de fim; o inject pede `limite` alto e acusa na Ficha quando volta
cheio (teto do servidor não medido). Bilhete (schema zod do bundle): `id` UUID, `ref` (o código
provável, falta conferir no card), `odd`, `valor`, `retorno` (potencial), `pago` (nullable, o que
pagou), `status` (`settled` ou outro = aberta), `resultado` (`won`/`void`/outro = perdida), `em`
(instante da APOSTA, não do evento), `pernas[]` (`sel`, `mercado`, `evento`, `odd`, `jogo`, `tipo`,
`pa` = pagamento antecipado, `sub[]` = criar aposta), `legs{"v2:<jogo>#<i>"}` com o resultado da
perna em `outcome` (`won`/`lost`/`void`/`half_won`/`half_lost`), `turbo`, `vale`; há `/encerrar`
(cashout). Amostra: 1 dupla ganha, 400 × 4,83 = 1932 = `pago`. Fixture
`extensor/harness/fixtures/superbeteiros.apostas.json` (sem commit até a implementação).
**Armadilhas:** (1) a perna da aposta liquidada continua `status: open`: o resultado dela mora no
`legs`, pela chave `v2:<jogo>#<índice>`; (2) resultado pelo DINHEIRO (`pago` contra `valor` e
`odd`, régua do `_veredito_do_retorno`), não pelo rótulo, porque cashout e meia não têm rótulo
próprio no bilhete; (3) DATA: a lista só traz `em`. O `fixture_id` começa por `AAAAMMDD`, mas
deduzir a data dele é inferência (fuso desconhecido); decidir antes de implementar.
**Data decidida: a colocação** (`em`), como a 3et (o `fixture_id` seria data deduzida). O Gabriel
confirmou que a conta só tem essa aposta. **Implementada no SharpenUp 0.8.5 (s474, 09/12)**, grafia da
BASE `Superbeteiros` (1 conta e 1 bilhete por print; a da marca, `Super Beteiros`, deixaria a captura
invisível): `oq_inject.js` (família pela PLATAFORMA, outra casa OddsIQ vira registro), `formatTicketOQ`/
`roboOQPassive`, adaptador `oq` (22 testes, 10/10 mutações), harness `casos/superbeteiros.mjs` (15/15
mutações), `CASA_SUPERBETEIROS.md`, versão mínima 0.8.5, `CASAS_COM_FICHA` e `PRINT_LIBERADO`.
**Falta:** (a) a 1ª captura do Gabriel conferindo no card o código (`ref`) e os reais; (b) o bilhete
de print já gravado: adotado pela Migração B' (`codigo_ocr`) ou duplicado (medir antes, só leitura);
(c) ~~`_casaConectavel` em produção~~ provado em 09/12 (true, e false no controle negativo); (d) sair do `PRINT_LIBERADO` e entrar nas 3
listas da Ficha; (e) teto real do `limite` no servidor, se a conta passar de 50 apostas.

### 3.28 Betbluff (`betbluff10.io`), ensinada pelo Feca em 09/12/2026 (pacote #5). **No SharpenUp 0.8.4, falta a 1ª captura real**

Auditoria (`/sharpenup-ensino`): nenhum dado pessoal escapou (token redigido, `name` de seleção e
time redigidos, sem saldo nem id de usuário). **Espelho Altenar**, 14ª casa: mesma rota
`widgetExpandedBetHistory` no gateway `altenar2`, `integration=betbluff.io`, `culture=en-AU`
(mercados em **inglês**, 1ª Altenar assim), conta em **USD**, espelho **numerado**. Amostra: 17
triplas (2 ganhas, 10 perdidas, 5 abertas); o adaptador `vb` aceitou 17 de 17. Registrada no
SharpenUp 0.8.4 (s474): mesmo `vb_inject`, `formatTicketVB`, `roboVBPassive`; hosts
`betbluff10.io` e `betbluff.io`; `CASAS_COM_FICHA` + `PRINT_LIBERADO`; versão mínima 0.8.4;
harness `casos/betbluff.mjs` com as respostas REAIS (27 conferências; mutação 2/2 no inject).
**Falta:** (a) cadastrar a conta Betbluff em **USD** no Sharpen antes da 1ª captura (não havia
conta nem bilhete com `bluff` em 09/12); (b) a 1ª captura do Feca, conferindo a paginação das
perdidas (`isLastPage:false` na gravação) e o nome da seleção (redigido no pacote);
(c) `_casaConectavel('Betbluff')` em produção; (d) sair do `PRINT_LIBERADO` e entrar nas 3 listas
da Ficha (`CASA_BETBLUFF §14`). **Achado de passagem:** o `content_diag()` do
`tools/audit_sharpenup.py` procura `const diag = {` e acha 0 entradas: o WARN "sem entrada no
mapa de autodiagnóstico" sai para TODA casa de robô, com a entrada presente.

### 3.29 Deu Sorte (`deusorte.bet`), ensinada pelo Gabriel em 10/12/2026 (pacote #6). **No SharpenUp 0.8.6, falta a 1ª captura real**

Auditoria (`/sharpenup-ensino`): nenhum dado pessoal escapou (o `Authorization` veio redigido; a
lista não traz identidade). **Plataforma própria** (Nuxt, multi-tenant: `tenants/deusorte_bet_db`),
família nova `ds`. A gravação tinha só a aba Em aberto: 9 apostas de tênis (7 simples, 2
múltiplas), nenhuma liquidada. O resto saiu do JS público (`/_nuxt/BK3BCEVF.js`):
`GET /api/sportsbook/my-bets` sem parâmetro traz todos os status; **autentica por
`Authorization: Bearer`** (token em `localStorage.token`, ou `sessionStorage.token_entrar_como`
no modo admin), não por cookie; status `pending/won/lost/void/cashout/refunded`; perna com
`result` e `parcial` (meia); o card mostra o `reference` (`sb_…`); mercado e seleção em
**código**, com o nome do mercado tirado da tabela da casa (242 códigos,
`app/adaptadores/ds_mercados.json`). Grafia da BASE `Deu Sorte` (a conta do Gabriel, criada
depois do pacote). Entrou na 0.8.6 (s475): `ds_inject.js`, `formatTicketDS`/`roboDSPassive`,
adaptador `ds` (10/10 mutações), harness `casos/deusorte.mjs` (17/17 mutações),
`CASAS_COM_FICHA` + `PRINT_LIBERADO`, versão mínima 0.8.6.
**Falta:** (a) a 1ª captura do Gabriel, conferindo o código do card, ganha e perdida reais (a
amostra não tem nenhuma) e se a lista passa de 50 (o parâmetro de paginação é palpite:
`limit`/`per_page`); (b) `_casaConectavel('Deu Sorte')` em produção; (c) virar a Ficha
(`tools/audit_ficha_railway.py --aplicar` depois do deploy) e medir Ficha × IA quando o cru
chegar; (d) sair do `PRINT_LIBERADO` (`CASA_DEUSORTE §14`). Seleção não genérica (ex.:
`set_total` "2") sobe crua e o adaptador recusa: vai à IA.

### 3.30 DonBet (`donbet.com`), ensinada pelo arrudex em 13/12/2026 (pacote #7). **No SharpenUp 0.8.7, falta a 1ª captura real**

Auditoria (`/sharpenup-ensino`): nenhum dado pessoal escapou (20 respostas, nenhuma com a lista de
apostas). **Espelho da MyStake**, 8ª casa BetConstruct: `POST donbet.com/api/game/p/messagetosport`
200 logado, as rotas irmãs da rede (`getWalletsWithBonusInfo`, `getFreeSpinPopupWithGameImages`)
e, nos prints do tester, a tela "My Bets" da família (`Express`, `Win Amount`, `Cash Out`,
`Rebet`, o "+3%" do `RiskBonusPercent`). De fora o Cloudflare dá 403 em tudo, então a prova
401 × 404 da Jack/Locasbet não roda; a prova é o pacote. Conta em BRL, site em inglês. Grafia
`DonBet`, medida antes: nenhuma variante na base (não confundir com `Donald Bet`). Registrada no
SharpenUp 0.8.7 (s476), molde Locasbet: mesmo `tv_inject.js`/`formatTicketTV`, adaptador `tv` da
Ficha, `CASAS_COM_FICHA` + `PRINT_LIBERADO`, versão mínima 0.8.7, harness `casos/donbet.mjs` com a
fixture EMPRESTADA da MyStake (o `gethistory` não está no pacote, 3.23), `CODIGO_EXEMPLO`
`315606856` real (card). **Falta:** (a) a 1ª captura do arrudex, conferindo o `gethistory`, o
`Company` e o bônus do `315446971` (Won, +3%, 1.064,02 no card) (`CASA_DONBET §16`); (b)
~~`_casaConectavel('DonBet')` em produção~~ provado em 13/12 (true, e false no controle
negativo); (c) ~~nota da 0.8.7 + aviso ao grupo~~ publicados em 13/12 (mensagem 5449,
`b281feb`); Ficha virada (deploy `a06d942f`); (d) sair do `PRINT_LIBERADO`.

### 3.31 Betaro Bet (`betarobet.com`), ensinada pelo Gabriel em 15/12/2026 (pacote #9). **No SharpenUp 0.8.8, falta a 1ª captura real**

Auditoria (`/sharpenup-ensino`): nenhum padrão formatado vazou; o saldo vazou por outro nome de
campo (3.23). **Espelho Altenar**, 15ª casa: `widgetExpandedBetHistory` no gateway `altenar2`,
`integration=apuesterapido4`, o MESMO da Velvetspin (é da plataforma; a casa é o host), `pt-BR`,
BRL. Grafia da BASE `Betaro Bet` (1 conta em `parceiros`/`casas_meta`, nenhum bilhete, 16/12).
Registrada no SharpenUp 0.8.8 (s480): mesmo `vb_inject.js`/`formatTicketVB`/adaptador `vb`
(3 de 3 crus aceitos), `CASAS_COM_FICHA` + `PRINT_LIBERADO`, versão mínima 0.8.8, harness
`casos/betarobet.mjs` com as respostas REAIS (mutação 2/2 no inject), `CODIGO_EXEMPLO`
`5784598793`. **Falta:** (a) a 1ª captura do Gabriel (abertas, código do card, nome da seleção,
`CASA_BETAROBET §14`); (b) `_casaConectavel('Betaro Bet')` em produção; (c) nota da 0.8.8 +
aviso ao grupo (pede o "pode mandar"); (d) sair do `PRINT_LIBERADO`.

### 3.32 Craque VIP (`craque.vip`) e Acerta Gol (`acertagol.vip`), ensinadas pelo Gabriel em 16/12/2026 (pacotes #10 e #11). **No SharpenUp 0.8.9, falta a 1ª captura real**

Auditoria (`/sharpenup-ensino`): nada pessoal. **Espelhos da Oddsturbo** (Solutiplay): mesma API
`/api/conta/apostas?aba=`, as mesmas 19 chaves do bilhete e 18 da perna. Grafia da BASE
`Craque VIP` e `Acerta Gol` (1 conta e 7 bilhetes por print cada, 16/12). Registradas no SharpenUp
0.8.9 (s481): mesmo `ot_inject.js`/`formatTicketOT`/adaptador `ot` (14 de 14 crus aceitos),
`CASAS_COM_FICHA` + `PRINT_LIBERADO`, versão mínima 0.8.9, harness `casos/craquevip.mjs` e
`casos/acertagol.mjs` com as respostas REAIS, `CODIGO_EXEMPLO` `35G6P544`/`37W6C3RX`. **Inject:**
a tela dos espelhos pede a aba aberta com `status=aberto&page=1` e o replay agora repete essa
forma quando a vê (`abertoComStatus`); a Oddsturbo segue com `aba=aberto` (o `oddsturbo.mjs`
ganhou a checagem; mutação 2/2, 1 inócua). **Achado:** perna sem escudo leva o `sportId` cru
(`48242`) ao `esporte_casa` (`CASA_CRAQUEVIP §9`). **Falta:** (a) a 1ª captura do Gabriel (ganha,
contagem, dedup com as 14 linhas do print, adoção da `7LSHWHKG`; `§14` de cada casa); (b)
`_casaConectavel` das duas em produção; (c) aviso ao grupo: **feito em 26/12** na nota da
0.8.10 (mensagem 5451); (d) sair do `PRINT_LIBERADO`. **Gate cego, anterior a esta sessão:** o
`audit_sharpenup` não acha mais o mapa `diag` do `content.js` e dá "sem autodiagnóstico" para
toda casa (Oddsturbo inclusive).

### 3.33 Jogano (`jogano.net`), ensinada pelo Feca em 26/12/2026 (pacote #12). **No SharpenUp 0.8.10, falta a 1ª captura real**

Auditoria (`/sharpenup-ensino`): nada pessoal. **Espelho da Oddsturbo** (Solutiplay, no HTML
público do site): mesma API `/api/conta/apostas?aba=`, as mesmas 19 chaves do bilhete e 18 da
perna. A casa não existia na base; grafia `Jogano`, a da marca. Registrada na 0.8.10 (s484):
mesmo `ot_inject.js`/`formatTicketOT`/adaptador `ot` (8 de 8 crus aceitos), `CASAS_COM_FICHA` +
`PRINT_LIBERADO`, versão mínima 0.8.10, harness `casos/jogano.mjs` com as respostas REAIS,
`CODIGO_EXEMPLO` `RCMY7YE3`. **A amostra só tem abertas:** a ganha e a perdida do harness são
sintéticas, declaradas. **Falta:** (a) a 1ª captura real, com resolvidas (`CASA_JOGANO §14`);
(b) rodar `semear_dicionario.py --aplicar` quando houver cru da casa (não rodado em 26/12: sem cru
não muda nada para ela); (c) aviso ao grupo + nota da 0.8.10: **feitos
em 26/12** (mensagem 5451, com Craque VIP e Acerta Gol juntas); (d) sair do `PRINT_LIBERADO`;
(e) conferir como a Ficha lê o esporte `131506` (futebol americano sem escudo). **Feito em 26/12:**
virada nas 3 listas da Railway (`audit_ficha_railway` verde) e botão Conectar provado em produção.

### 3.34 Weiss (`weiss.bet`), ensinada pelo Feca em 28/12/2026 (pacote #13). **No SharpenUp 0.8.11, falta a 1ª captura real**

Auditoria (`/sharpenup-ensino`): nada pessoal. **Espelho Altenar**, 16ª casa: `integration=weiss`,
gateway `altenar2`, `en-GB`. A casa não existia na base; grafia `Weiss`, a da marca. Registrada na
0.8.11 (s486): mesmo `vb_inject.js`/`formatTicketVB`/adaptador `vb` (10 de 10 crus aceitos),
`CASAS_COM_FICHA` + `PRINT_LIBERADO`, versão mínima 0.8.11, harness `casos/weiss.mjs`,
`CODIGO_EXEMPLO` `5825922254`. **Câmbio:** a casa manda `currency: "UST"` (USDT), que não estava na
tabela; conta em real gravaria USDT como R$ sem aviso. Corrigido em `cambio._SIMBOLO`/`_COMPATIVEIS`.
**Falta:** (a) a 1ª captura real, que confirma o **expandido** para esta casa (a gravação só viu o
compacto) e o resto do `CASA_WEISS §14`; (b) aviso ao grupo + nota da 0.8.11 (pede o "pode mandar");
(c) `semear_dicionario.py --aplicar` quando houver cru; (d) sair do `PRINT_LIBERADO`. **Feito em 28/12:**
virada nas 3 listas da Railway (`audit_ficha_railway` verde, deploy `936e0a2c`) e botão Conectar provado em produção.

### 3.35 Ivibet (`ivi-betwins.com`, `ivibet.com`), ensinada pelo Jonathan em 30/12/2026 (pacotes #14 e #15). **No SharpenUp 0.8.12, falta a 1ª captura real**

**Espelho da Vave/20bet** (plataforma `softlabs`, família `vv`), conta em BRL. A casa não existia na
base; grafia `Ivibet`, a da marca. Registrada na 0.8.12 (s487): mesmo `vv_inject.js`/`formatTicketVV`/
adaptador `vv` (8 de 8 crus), `CASAS_COM_FICHA` + `PRINT_LIBERADO`, harness `casos/ivibet.mjs`,
`CODIGO_EXEMPLO` `18304428`. **Cashout ensinado à família** (`status` 8): valia "a conferir" e ficaria
aberto; a base não tinha nenhum da Vave nem da 20bet.
**Falta:** (a) a 1ª captura real, com uma perdida, e o resto do `CASA_IVIBET §14`; (b)
`semear_dicionario.py --aplicar` quando houver cru (`Cantos 1x2` ainda não está no dicionário);
(c) sair do `PRINT_LIBERADO`; (d) a limpeza do gravador apagar JWT no corpo da resposta.
**Feito em 30/12:** virada nas 3 listas da Railway (deploy `905d7bdf`), botão Conectar provado em produção,
aviso ao grupo (mensagem 5452) e nota da 0.8.12, só com a Ivibet: a Weiss (3.34) segue sem aviso.

### 3.36 Betako (`betako.space`), ensinada pelo Jonathan em 31/12/2026 (pacote #16; o #17, do Gabriel, veio sem aposta). **No SharpenUp 0.8.13, falta a 1ª captura real**

**Espelho da GiroCerto** (família `gc`): mesma rota `GET /api/esportes/bets`, mesmas chaves do bilhete. A
base já tinha a casa por print (10 bilhetes, grafia `Betako`). Registrada na 0.8.13 (s492): mesmo
`gc_inject.js`/`formatTicketGC`/adaptador `gc` (3 de 4 crus; a aberta vai à IA), `CASAS_COM_FICHA` +
`PRINT_LIBERADO`, harness `casos/betako.mjs`, `CODIGO_EXEMPLO` `47AC4L34TH`.
**Falta:** (a) a 1ª captura real e o resto do `CASA_BETAKO §14`, com atenção a duplicata contra os 10 por print;
(b) `semear_dicionario.py --aplicar` quando houver cru. **Feito em 02/01:** virada nas 3 listas da
Railway (deploy `2ce9e690`) e botão Conectar provado em produção, com controle negativo; aviso ao grupo (`message_id 5454`) e nota da 0.8.13.
**Aberta na família `gc`:** o adaptador recusa por falta de amostra, e a amostra agora existe: em 02/01/2027 a
`captura_crua` tinha 286 crus `accepted` da GiroCerto (234 simples, 52 múltiplas), todos com crédito 0. Cada um
paga IA. Liberar pede decidir `pending`/`placing` (ainda podem virar `rejected`) e a perna `review`, que não está no de-para.
Também há 5 `cashed_out` reais para medir.

## 4. Dívida técnica medida

### 4.0zu Thunderpick do JH (`Jaao26`): 3 linhas a corrigir antes da recaptura (s493, 02/01/2027). **VIVA, medida; espera o aval do Feca**

O leitor foi consertado na s493, mas o JH ja tinha contornado a mao, e recapturar agora pode duplicar:
- `472951` San Jose: manual, sem codigo; e a `S11182637`.
- `472825` Waterhouse: manual, sem codigo, R$ 218,84; parece somar a `S11174988` e a `S11174980`.
- `472715` Kassel Huskies (`S11172034`) gravada com o codigo da LOS x LYON (`S10423019`), que ficou
  fora da base. A data e a stake originais eram da LOS x LYON; o JH as corrigiu a mao. **Nao se sabe
  por que a linha misturada passou pela fidelidade.**

Fora da base: `S11189313` (Al Hilal, escanteios). Capturar periodo longo nessa conta duplica: as
linhas de setembro e outubro entraram em 18/10 sem codigo.

### 4.0zc `_stream_contrato` não registra o uso quando a extração é interrompida (s465, 27/11/2026). **VIVA, lida no código, desligado por padrão**
Mesmo defeito que a s465 fechou no paralelo e no sequencial (commit `6445801`, gate `tests/test_extrair_cancelado_registra_uso.py`): o `registrar_uso` só roda antes do `done`, e cliente que fecha a conexão deixa a chamada paga sem linha no `uso_tokens` (D50). Antes de ligar o `CONTRATO_TEXTO_CASAS`, aplicar o mesmo `finally` com `_registrar_uso_interrompido`.

### 4.0zd Aviso "moeda do cru diverge da conta" na Cloudbet (s465, 27/11/2026). **VIVA, vista no log, não medida**
A captura da Cloudbet subiu aposta em USDC numa conta cadastrada em BRL, e o log avisou "moeda do cru diverge da conta". Medir quantas contas da Cloudbet têm o aviso e decidir o tratamento, como foi feito na Stake.com da Ellen (`f104484`).

### 4.0ze Cloudbet: perna de prop sai sem status quando o bilhete liquida antes dela (s465, 27/11/2026). **VIVA, lida no cru, anterior ao E1.4**
Na 61494653 (múltipla perdida, `completeTime` 27/11 18:37Z) a casa fechou o bilhete pela perna perdida (`quarter_total`, LOSS) e mandou as duas props de jogador com `result` PENDING, na aposta e na posição. O `_estado_grupo` devolve `status_perna` None para PENDING de bilhete liquidado. O resultado do bilhete está certo; só a perna fica sem status. Decidir se fica None (a casa não liquidou) ou se ganha um valor próprio, e medir quantas pernas estão assim.

### 4.0zf Restos do plano de confiabilidade (auditoria de 17/11/2026). **VIVA, nove itens parciais**
Os nove itens que o [`PLANO_CONFIABILIDADE.md`](docs/auditoria_2026-11-17/PLANO_CONFIABILIDADE.md) fechou como parciais. O que ficou feito e o commit estão lá; aqui fica só a parte que falta (pedido E4.3 do plano do marco zero).
- **Confiabilidade 2.4** (pareamento e fila de captura no Postgres, `ee29d2e`): o dashboard recarregado perde o id da sessão, e a fila daquela sessão expira em 6 h.
- **Confiabilidade 3.3** (versão mínima da extensão, `74def2e`): o aviso de versão com gravidade.
- **Confiabilidade 3.4** (inject carimba a versão, `42bafee`): o FAB do `content.js` ainda não passa pela checagem de versão.
- **Confiabilidade 6.3** (wrapper de fetch, `718e8cf`): feito só no Início e no Dashboard; falta o wrapper único nas outras telas.
- **Confiabilidade 6.4** (conta errada × arquivada, `74def2e`): mover histórico entre contas pela tela.
- **Confiabilidade 6.5** (captura parcial declarada, s460): o corte por "30 s parado" e o teto de páginas (Altenar, 600) não sobem do inject; o dashboard não mostra o estado.
- **Confiabilidade 7.1** (envio fatiado, `9c72bf6`): o servidor aceita até 16 MB por campo; fatiar na extensão continua aberto.
- **Confiabilidade 7.3** (feed fora do event loop, `ec23947`): falta o decode do asyncpg fora do loop, o cache por dono e o feed incremental.
- **Confiabilidade 7.5** (limitador de chamadas à IA, `3d96fae`): há teto global de 16; falta a cota por dono.

### 4.0zj Duas chaves `{time} total` que a semente aprendeu na categoria errada (s465, 02/12/2026). **VIVA, medida em 13/12**
Fora do escopo do marco zero até 07/12 (parecer 025). No `dicionario_termos` de 13/12, as duas com `origem='semente'` e 1 ocorrência:
- `ROOBET` · `{time} total (incl. overtime)` → `Handicap`. Total do time é o total do esporte (`MASTER_APOSTAS` item 18 e §7), nunca handicap.
- `CLOUDBET` · `{time} total games` → `ML`. Total de games é `Games` (tênis) ou o total do esporte; `ML` não.
A chave vale para todo time da casa. Corrigir com `scripts/corrigir_termo.py` (ensaio antes, mostrando quantas apostas de dezembro regravam) e conferir se a regra do total do esporte (`dicionario.traduzir`, s465) já cobre o caso sem a linha feca.

### 4.0zk Os 8 RacingBet do Gabriel são retentados a cada `/extrair` da Stake.com (s465, 03/12/2026). **VIVA, medida em 13/12**
Apostas de dez/2024, `ficha_virada` `ia` / `Ficha recusada` / `nao_lida`, pendentes desde 09/11 e tocadas de novo em 13/12 23:23 UTC. Em `app/virada.py` a recusa (`ia(cod, "Ficha recusada")`, linha 412-413) vem antes da trava de idade D51 (`_travas.ficha_velha`, linha 421), então aposta finalizada com mais de 12 meses que a Ficha recusa nunca é barrada e volta como pendente a cada captura. Fora do `virada_log`, dentro da linha `ficha_virada` do `mz_cobranca.sql`. Decidir se a trava de idade passa a rodar antes da recusa (precisa da data do cru recusado).

### 4.0zl E3 do marco zero: o gasto do sharpen-bot nunca foi medido (s465, parecer 025). **VIVA, não medida**
O bot (`vision.js`) gasta sem registro no `uso_tokens` (RC48, D50). O E3 pedia uma imagem real mandada ao bot e a linha correspondente no `uso_ia.jsonl` conferida; a imagem nunca foi mandada e nenhuma linha foi medida. Saiu do marco zero porque o bot gasta pouco; volta quando a Fase 2 abrir ou antes, se o custo do bot aparecer na fatura.

### 4.0zm Deu Sorte: o mercado `fp_atc` não está na tabela da casa (s465, 14/12/2026). **VIVA, medida**
O `ds_mercados.json` (copiado do bundle em 10/12) não tem o código `fp_atc`, então a Ficha recusa ("mercado 'fp_atc' fora da tabela da casa") e a aposta vai à IA. Nos crus até 13/12: **5 códigos**, todos futebol do Gabriel. A IA também não sabe o mercado: 4 viraram `Outros` com descrição `Under 4 (fp_atc) [...]` ou `Under 4 [...]` (`sb_mn1t…`, `sb_xmy5…`, `sb_xoul…`, `sb_c7h3…`) e 1 virou `Under 5.5 Gols` (`sb_ygl9…`). Não é laço: cada código volta à IA só quando o cru muda (aberta → liquidada, US$ 0,04 por chamada quando vai sozinho). Achar o nome do mercado no bundle atual da casa (`/_nuxt/*.js`, objetos `f1`/`Zs`) ou num print do card, entrar na tabela, e corrigir as 5 linhas.

### 4.0zn As 48 chaves por nome de jogador da Stake.com que contrariam as 11 linhas feca (s465, 14/12/2026). **VIVA, medida; decisão depois de 21/12 (consultoria)**
A chave do jogador (`<nome> <mercado>`, semente) vence a genérica `{jogador} <mercado>` (`dicionario.traduzir`), então as linhas feca gravadas em 14/12 nas genéricas não alcançam esses jogadores. Nenhuma foi gravada (consultoria, 14/12). Apostas da Ficha de DEZEMBRO que cada uma regravaria hoje: **1 no total** (`daniel bellinger receivingyards`); as outras 47 só pesam em aposta futura do jogador. Todas estão `Player Props`:
- → `Double-Double` (5): ayo dosunmu, bam adebayo, jalen johnson, jamal murray, walker kessler.
- → `Jardas`, `longestpassingcompletion` (1): josh allen. `longestreception` (3): justice hill, kalif raymond, tony pollard. `longestrush` (1): tommy devito. `passingyards` (1): patrick mahomes.
- → `Jardas`, `receivingyards` (22): ben yurosek, colby parkinson, **daniel bellinger (1 aposta)**, dawson knox, derrick henry, efton chism iii, eli raridon, elijah higgins, foster moreau, germie bernard, jack bech, josh cameron, josh downs, keon coleman, makai lemon, marshawn lloyd, marvin harrison jr., reggie virgil, simi fehoko, tez johnson, tony pollard, travis etienne jr.
- → `Jardas`, `rushingyards` (15): austin ekeler, baker mayfield, cam ward, chase brown, chris rodriguez jr., j.j. mccarthy, javonte williams, josh allen, kirk cousins, kyle mccord, mac jones, samaje perine, seth mcgowan, travis etienne jr., tyjae spears.
Caminho possível: `corrigir_termo` em cada uma, ou a semente parar de votar na chave por nome quando existe linha feca na genérica.

### 4.0zo Bet builder da Altenar: mercados do MESMO jogador saem com ` // `, não com ` / ` (s465, 14/12/2026). **VIVA, medida; PRIORIDADE ALTA, depois de 21/12** (consultoria, 14/12)
O `MASTER_DESCRICAO §16` junta mercados do mesmo jogador com ` / ` (a D43 da Sportsbet.io faz `Amen Thompson - 10+ Rebotes / 10+ Pontos`). No bet builder da Altenar (s465) o nome do jogador vem na SELEÇÃO (`Giannis Antetokounmpo (MIA) mais 27,5`), o `decompor` não o reconhece, e juntar por texto foi recusado (consultoria, 14/12). Hoje sai cada seleção com o nome, separadas por ` // `, com um colchete. Os 6 casos no backtest de 14/12:
- Betbluff, Feca: 5762819335 (Giannis Antetokounmpo, Pontos + Rebotes), 5769435431 (Paul George, Pontos + 3pt), 5769436102 (Jayson Tatum, Pontos + Rebotes), 5769444894 (Victor Wembanyama, Pontos + Rebotes).
- Betbluff, Gabriel: 5769338900 (Paul George, Pontos + 3pt).
- Vavada, Feca: 5604296328 (Gui Santos, Assistências + Rebotes, depois de Georges Niang).
Resolver exige o jogador como dado da perna (o adaptador o tem no `spec`, chave `29`, `sa:player:…`), nunca por comparação de texto.
Frequência: na 1ª captura da Betbluff depois do deploy (arrudex, 14/12 15:23 UTC), **8 dos 10** bet builders eram do mesmo jogador. Por isso a prioridade.

### 4.0zp Total da Altenar com vírgula na descrição da Ficha (`Over 61,5`) (s465, 14/12/2026). **VIVA, medida**
A forma fixa do `Total` (`dicionario.descricao_perna`, s412) copia a linha da seleção da casa, e a Altenar escreve `Mais de 61,5`; sai `Over 61,5 [Viking TIF v Elverum Handball]`, contra o ponto do resto da base. Linhas da Ficha com `Over|Under N,N` na descrição em 14/12: **24, em 2 casas** (Vavada 19, Betbluff 5), **6 delas de dezembro**. O bet builder (s465) já tira a linha do `spec` com ponto; a aposta simples não. Corrigir no adaptador `vb` (linha do `spec`, como no bet builder) e regravar as linhas do mês corrente pela régua de sempre (D10/D23: mês fechado não se toca).

### 4.0zq `virada_log.pela_ficha` não conta o que a Ficha grava pela ROTA DO CRU (s465, 15/12/2026). **VIVA, medida**
`pela_ficha` conta só o que a Ficha resolve DENTRO do `/extrair` (`resolver_no_extrair`). Quando o cru chega antes do texto, a rota do cru (`virada.gravar_aceitas`) grava primeiro, e no `/extrair` a aposta já está no banco: entra em `ja_no_banco`. GiroCerto: `pela_ficha = 0` todo dia desde 02/12. Prova (Jonathan, 14/12): a rota do cru marcou 10 códigos `ficha` às 11:51:54 e gravou as linhas com `origem='ficha'`; o log das 11:52:01 saiu com `pela_ficha 0`, `ja_no_banco 32`. Semana 07 a 13/12, `pela_ficha` do log × decisões `ficha` na `ficha_virada` (aproximado: a `ficha_virada` guarda só o último estado): 20BET 64 × 238, Stake.com 150 × 276, Oddsturbo 58 × 171, GiroCerto 0 × 31, Cloudbet 1 × 22. A medição diária da consultoria lê esse campo. Falta: contador EXATO da rota do cru no `virada_log`, e a **Thunderpick ao contrário** (286 no log × 0 decisões na `ficha_virada`), não investigada.

### 4.0zt Medir o Sonnet 5.6 contra o Sonnet 5 (s485, 28/12/2026). **VIVA, decisão do Feca depois da medição**
O 5.6 (21/12) tem o mesmo preço do 5, com leitura de cache a US$ 0,10 em vez de 0,20. Nos 30 dias até
28/12 a leitura de cache foi US$ 27,64 de US$ 85,76: a troca pouparia **até US$ 14 por mês (16%), se o
resto do consumo ficasse igual**. Não deve ficar: o 5.6 não desliga o pensamento (`disabled` = 400), e
as casas da `EXTRACAO_SEM_PENSAMENTO` rodam sem ele porque a saída caía de 11.407 para 1.545 tokens por
pedaço (11/10). **Trocar só o ID quebra a extração dessas casas.** Medir cego, sobre blocos reais, com
`effort: low` no 5.6 (e `thinking: between_tools` no 5.5, que desliga o pensamento), custo e acerto lado
a lado; conferir antes a retenção de dados do 5.6. Prazo natural: a validade do `config.py` vence em 28/03/2027.

### 4.0zs Oddsturbo: `Time da Casa`/`Time Visitante` no texto da casa (D40) com o jogo já conhecido (s465, 16/12/2026). **VIVA, medida**
Depois da regravação de 15 e 16/12, **32 linhas da Oddsturbo de dezembro** têm o `[A v B]` e ainda dizem `Time da Casa`/`Time Visitante` (mais a 462031, que a Ficha recusa). Estão entre as 220 que só ganharam o colchete, então a Ficha de HOJE escreve assim (D40, texto da casa: `Total de Gols - Time da Casa - Mais de 1.5 [Nancy v Clermont]`). Em 4 o termo é o nome do mercado (`O Time da Casa Não Sofre Gols - Sim`), e esse fica. Nos 16 aprovados em 15/12 a troca pelo nome do time saiu da Ficha; por que nesses 32 não sai **não foi investigado** (hipótese: cru diferente). Lista: `descricao ~ 'Time (da Casa|Visitante)'`, casa Oddsturbo, origem ficha.

### 4.0d 219 apostas antigas sem data (s466, 24/11/2026). **VIVA, medida**
219 apostas antigas sem data (WilliamOliveira/Lottu 187 de 26/08; Betfair de realtrial, Jonathan, Marques19981, Jaao26 e ViniciusOliveira). Não vêm da edição em lote. Investigar a origem depois do marco zero.

### 4.0a A Extração dispara ~63 `GET /parceiros` por carga (s433). **VIVA, medida nos logs HTTP**
Um por casa (`carregarParceiros`, `index.html`), no mesmo segundo, a cada abrir da página
(Gabriel, 28/10 19h48: 63 chamadas em 22h48:06-07 UTC). Cada uma leva ~50 ms; a soma pesa em
rede lenta. Existe `/parceiros?arquivados=true` que devolve tudo de uma vez.

### 4.0b A semente do dicionário segura o event loop (s433). **VIVA, medida nos logs HTTP**
`dicionario.semear_agora` (gatilho `extrair`) roda o `votar` (Python puro) dentro do processo
web a cada captura com termo novo: 30-70 s por rodada, 4 rodadas em 10 min no dia 29/10, e um
`PATCH /bilhetes` levou 5,2 s no meio de uma (o normal é ~20 ms). Caminho: `asyncio.to_thread`
no `votar` e juntar as rodadas que chegam em sequência.

### 4.0c `.qbtn.active` é branco sobre o acento (s433). **VIVA**
`dash/assets/css/components.css`: o seletor de período de TODAS as telas do dash usa `#fff`
sobre `--accent` (3,36:1). A Escada pede tinta escura (`var(--bg)`, 5,8:1). A página de Logs
reusou o componente como está para não criar um segundo estilo; trocar é uma linha e vale
para todas as telas de uma vez.

> Achado, com arquivo e linha, e não corrigido. Aqui a referência é pista, não endereço.

### 4.17 O popup do tipster ignora o filtro de Operador (s421). **VIVA, lida no código, não medida na tela**
Mesma família do popup da casa consertado na s421 (`openCasaDrill` passou a aplicar `sp_`,
`ti_` e `op_casas`). O `openTipsterDrill` (`charts/performance.js`) monta a base com Esporte e
Casa da aba Tipsters e deixa o `op_tipsters` de fora: com um operador filtrado, o card do
tipster recorta e o popup soma os de todos. Só aparece para quem tem mais de um operador (o
grupo nem é pintado com um só). Consertar é uma linha no `filter`; confira na tela, no demo,
se o custo do popup já recorta por operador antes de mexer, senão o conserto troca um
descompasso por outro.

### 4.16 Bet365: resolvedor de abertas depende do fuso (s409). **VIVA, medida — falha CONHECIDA no harness**
O caso `extensor/harness/casos/bet365.mjs` (`resolverAbertas`) falha nas **11 checagens do
resolvedor** quando o harness roda em UTC, que é o fuso do CI, e passa no fuso de Brasília.
Reproduzir: `TZ=UTC node extensor/harness/run.mjs bet365`. O CI estava vermelho por isso desde a
s407 (`0b7a671`), e o passo vermelho TRAVAVA os seguintes (auditoria do SharpenUp, tokens de
marca, gate de documentação), que deixaram de rodar no CI.
**Isolado, sem mexer na Bet365** (decisão do Feca, 11/10): `CONHECIDAS` em
`extensor/harness/run.mjs` absorve só as falhas do caso Bet365 que começam por `resolver`; elas
são impressas como `~ falha CONHECIDA`, e qualquer outra falha (inclusive outra da Bet365)
continua derrubando o gate (provado por mutação). Em UTC, se a conhecida deixar de aparecer, o
executor avisa para tirá-la da lista.
**Consertar quando a Bet365 migrar para a Ficha**, e tirar a entrada de `CONHECIDAS` junto.
Ainda não se sabe se o defeito é do teste (data montada em hora local) ou do `b3_inject.js`
(carimbo convertido pelo fuso da máquina): descobrir isso é o 1º passo.

### 4.0a Freebet = dinheiro da casa, em TODAS as casas — regra no MASTER, P/L ainda NÃO (s392). **VIVA, medida**

**Decisão do Feca, 03 e 04/10/2026**, escrita no `MASTER_RESULTADO §5.8`: `P/L = retorno −
(stake − freebet)`; V e cashout de freebet inteira = 0 (volta crédito); HW/HL e cashout de
freebet parcial = a conferir. A Caixa não desconta o stake da freebet; turnover e ROI usam o
dinheiro real. Hoje o Feca lança Ajuste à mão na Caixa para a conferência bater (Betfast,
Tivo, MyStake); é esse ajuste que some.

**Feito:** a regra no MASTER e o **passo 2a**: `freebets_do_texto` lê o valor do bloco
(`Freebet incluído: X` e o `aposta grátis (freebet) — o stake não saiu do saldo` da
SportingBet), o `/extrair` devolve `freebets`, o front transporta, e o `/salvar` grava
`bilhetes.stake_freebet` em R$ (pela cotação da stake), **só preenchendo** — a recaptura marca
o histórico, inclusive em linha resolvida. Gate: `tests/test_freebet_captura.py` (6 mutações) +
2 casos no `test_repository_db.py` (só no CI). Medido na sombra: 20 de 20 lidos, 0 falso
positivo em 3.000 blocos.

**Passo 2b (+ o 2d, no mesmo commit):** `calcular_pl(stake, odd, resultado, freebet)` pela §5.8
em todo leitor do banco (grade, feed, resumo por conta, CSV, unidades do tipster, "Resolver
abertas") e a Caixa nas TRÊS pontas juntas (P/L, em aberto, preso no corte — só o P/L deixaria
a projeção errada pelo valor da freebet), com a freebet voltando à moeda da conta USD/USDT pela
cotação. O "Desfazer" da exclusão leva a coluna. Os gates do TSV (`corrigir_stake_tsv`,
`contrato_texto`) ficam sem freebet de propósito: rodam antes do banco e decidem rótulo, não
P/L. Gate: `tests/test_freebet_pl.py` (8 mutações; regressão sem freebet nos 5 resultados).
**Lacuna declarada:** cashout de freebet INTEIRA (P/L 0 pela §5.8) chega como W e é
indistinguível de vitória sem a captura marcar o cashout.

**Passo 2c (dashboard):** o feed manda `stake_freebet` só nas linhas que têm; o `aplicarFeed`
(`_aplicarFreebet`, um ponto só) troca o `stake` pelo dinheiro real e guarda o apostado em
`stake_cheio`. Turnover, ROI, odd média, exposição e Monte Carlo leem o real sem mudar de
código; exibição, ordenação, filtro de faixa, EDIÇÃO (`_apEditVal`) e tamanho de aposta
(unidade inferida e assinatura de stakes do tipster) leem `stakeCheio`. Linha sem freebet não
muda. Gate: `tests/test_freebet_front.py` (8 mutações) + tela medida em headless no demo com
uma freebet injetada (turnover −R$ 430 exato, input de edição com 430, zero PAGEERROR).
Falta, um por vez:

3. **Cashout de freebet ACIMA do stake:** o abaixo do stake já dá 0 (W com odd < 1 é cashout
   por construção, `calcular_pl`); o acima segue indistinguível de vitória até a captura
   marcar o cashout. Nenhum caso conhecido.
4. **Casas que marcam freebet SEM valor**, de propósito não lidas: Betbra (`aposta grátis
   (freebet)` sem a frase do saldo) e BetBy (`Freebet: sim (conferir …)`). Precisa de amostra
   que diga quanto do stake foi freebet.

Bilhetes de prova: MyStake `306558902` e `306690190` (R$ 45,00 cada). Backfill pela sombra
APLICADO pelo Feca em 04/10/2026 (`scripts/backfill_freebet_sombra.py`): 18 linhas, conferidas
no banco, +R$ 292,50 de P/L. Falta conferir ao vivo a Caixa da MyStake.

### 4.0b `hisminus: true` — o HISTÓRICO gravado antes da 0.7.40 tem o sinal trocado (s392). **VIVA, medida**

A captura foi corrigida na 0.7.40 (`formatTicketTV` inverte a linha quando `hisminus: true`,
travado no harness da MyStake e da BetFast, com controle negativo). O que falta é o que já foi
gravado: o UPSERT congela `descricao`, então a recaptura **não** conserta. Confirmado no banco
em 04/10: MyStake `306558636` (`Scarborough Athletic +0.25`, era −0,25) e `306558758`
(`Chatam Town -0.75`, era +0,75). Tivo/Betfast/Faz1bet: não medido — a sombra não guarda o
`hisminus`, então achar as linhas exige comparar a descrição gravada com o bloco NOVO da
recaptura. Não afeta P/L (vem do bilhete). Saída: editar na grade (os 2 da MyStake) ou um
script com ensaio que case bloco novo × descrição gravada.

### 4.0d O painel ao vivo do Polymarket não lista combo aberta (s397). **VIVA, medida**

O sync passou a gravar combo (`CASA_POLYMARKET §16`), mas o `coletar_dashboard` ainda
monta a lista de posições ativas só de `/positions`, onde combo não existe. Na carteira do
Feca em 05/10/2026 eram 14 combos abertas fora da lista e da contagem. O cash e o
portfólio (`/value`) não dependem disso. Saída: o painel usar o mesmo `_fetch_combos` só
com `status=OPEN`. Também sem prova: combo vendida antes de liquidar (nenhuma medida).

### 4.0f O CI: o commit que sobe a versão da extensão pula TODOS os gates (s479). **APLICADO em 13/12 — falta a prova**

**Aplicado (s479):** `if: ${{ !cancelled() }}` nos 8 passos depois do pytest em
`.github/workflows/ci.yml`; instalar e compilar seguem barrando. YAML conferido. **Falta a
prova:** o próximo run vermelho por `test_changelog` (o commit de casa nova) tem de mostrar os
8 passos RODANDO. Se mostrar, o item sai daqui e vai para o `HISTORICO.md`.

**A Bet365 em UTC não reproduz mais** (13/12): `TZ=UTC node extensor/harness/run.mjs` passa
local (`CONH. Bet365`, 3 bilhetes) e o passo "Regressão da captura" está verde em todo run
verde do CI. Quem consertou não registrou aqui (o defeito original, da s397: resolver não
achava o carimbo paginando em UTC).

**O vermelho de hoje é outro, e é um só.** Das 22 falhas desde 04/12 (gh run list), as 22
são `tests/test_changelog.py` (`test_repo_esta_verde`, `test_a_copia_intocada_tambem_esta_verde`,
`test_render_da_home_em_node`): o commit da casa nova sobe o `manifest` e a nota do changelog
só entra depois do "pode mandar" do Feca. O commit seguinte (o do changelog) volta verde. **O
CI não está quebrado em todo push:** 13/12 teve 4 verdes seguidos. O gate está certo; o
defeito é de ORDEM: ele roda dentro do 1º passo de pytest e, falhando, **o GitHub pula o
harness de DB, o harness da captura, o contrato de liquidação, a auditoria do SharpenUp, os
tokens e o gate de docs**, justamente no commit que mexe em `extensor/`. De 04/12 a 09/12
foram 5 dias sem nenhum desses gates rodar, e o deploy da Railway não espera o CI.

**Correção mínima proposta:** `if: ${{ !cancelled() }}` em cada passo depois do pytest no
`.github/workflows/ci.yml` (todos os gates rodam e o run continua vermelho). Alternativa:
tirar o `test_changelog` do 1º pytest para um passo próprio no fim. Não mascarar o gate.

### 4.0f-b Deploy que cai no healthcheck por lock do schema (s479). **VIVA, medida**

Dois deploys do `extrator` falharam no healthcheck: `fedcd732` (10/12 18:08Z) e `b3b29c7b`
(13/12 16:37Z, falha às 16:42Z = 13h42 BRT, commit `b281feb`, só o `changelog.json`). Os dois
pelo mesmo motivo: o boot roda `init_db` → `SCHEMA_SQL` (78 `ALTER TABLE`, lock exclusivo),
outra transação segurava a tabela, e o `lock_timeout` de 5 s esgotou 6 tentativas em dois
boots seguidos até estourar a janela de 300 s (`LockNotAvailableError`, log
"lock do schema não saiu em 6 tentativas; o boot falha e o deploy anterior segue no ar").
**É a proteção da s438 funcionando**: o site não caiu, ao contrário de 25/10. Causa provável
em 13/12: a s476 rodou `semear_dicionario --aplicar` em produção e deu push da nota do
changelog no meio, o mesmo padrão de 25/10 (por timing, sem log com o pid). `/eventos` foi
descartado (filas em memória; o LISTEN não trava tabela). Nada aberto no banco ao medir.

**Vai voltar a acontecer** sempre que houver push durante script de banco ou transação longa.
O dano é silencioso: o commit fica fora do ar (em 13/12 a home ficou ~3 h com a nota velha até
o deploy das 19:46Z) e os pushes seguintes só de docs são SKIPPED, então nada reaplica.
**No ar desde a s485 (28/12/2026):** webhook da Railway (`Deployment.failed/crashed/oom_killed`) →
`app/alerta_deploy.py` → Telegram do Feca. O aviso cobre o silêncio, não a causa. **Falta:** reforçar no
runbook de scripts que não há push com script de banco rodando.

### 4.0i Betcoin e Betrebels: validar ao vivo e trocar a fixture emprestada (s395). **VIVA, só no harness**

A Betcoin entrou na 0.7.43 (7ª casa BetBy, `CASA_BETCOIN.md`) e a Betrebels na 0.7.44 (6ª
Altenar, `CASA_BETREBELS.md`). As duas passam no harness com fixture de outra casa servida no
host delas (Betpanda e Estrela Bet), e `CODIGO_EXEMPLO` também emprestado.

- **Betrebels, abertas:** a 0.7.46 recua a janela para 365 dias quando a de 730 volta vazia
  (`CASA_BETREBELS §2.1`, medido ao vivo pelo Feca em 08/10: 730 → 0, 365/90/30 → 7). Falta
  a captura pela extensão trazer as 7, incluindo 5497736946, 5497732293, 5497640668 e
  5497621320.
- **Betrebels `.com`:** registrada na 0.7.55 (s418, 16/10) porque o popup barrava a aba do Lava
  em `www.betrebels.com`. Motor não medido ali: se a captura vier "hook ativo, 0 respostas",
  o `.com` não é o mesmo Altenar e precisa de recon no F12.
- **Betcoin:** 1ª captura ao vivo.
- Trocar fixture e `CODIGO_EXEMPLO` das duas pelos da conta real, e provar o botão Conectar em
  produção (`_casaConectavel`).
- **Moeda no Altenar:** o `formatTicketVB` escreve `R$` em todo valor e não emite `Moeda:` nem o
  carimbo que os formatadores cripto têm. A conversão segue a moeda do cadastro da conta, então
  conta em USDT (a do parceiro do Feca na Betrebels) e a BetMartini dependem do cadastro certo.
  Proposto, não aprovado.

### 4.0j Vavada: validar ao vivo e trocar a fixture emprestada (s403). **VIVA, só no harness**

8ª casa Altenar (`integration=vavada`, `altenar2`, SDK em `vavada.com/pt-br/sports`, recon de
08/10/2026 sem login). Entrou sem conta de teste: harness com a fixture da Estrela Bet servida no
host dela e `CODIGO_EXEMPLO` emprestado.

- Medir a grafia na base antes da 1ª conta (`parceiros`, `bilhetes`, `casas_meta`): não medida.
- 1ª captura ao vivo, provar o botão Conectar em produção e trocar fixture e `CODIGO_EXEMPLO`.
- Casa cripto: a moeda da conta depende do cadastro (ver **Moeda no Altenar** em 4.0i).
- Só `vavada.com` está registrado; domínio espelho não engancha.

### 4.0k Kikobet: validar ao vivo, trocar a fixture emprestada e o espelho numerado (s404). **VIVA, só no harness**

9ª casa Altenar (`integration=kikobet`, `altenar2`, SDK em `/en-gb/sportsbook`, recon de
09/10/2026 sem login). `kikobet.com` redireciona para o espelho numerado `kikobet23.com`; os dois
estão registrados. Entrou sem conta de teste: fixture da Estrela Bet e `CODIGO_EXEMPLO` emprestados.

- Medir a grafia na base antes da 1ª conta (`parceiros`, `bilhetes`, `casas_meta`): não medida.
- 1ª captura ao vivo, provar o botão Conectar em produção e trocar fixture e `CODIGO_EXEMPLO`.
- Quando o número do espelho trocar, o domínio novo entra no manifest, no `popup.js` e no
  `_HOSTS_POR_CASA`, com versão nova. Decidir se vale um registro por família de domínio.
- Mercados provavelmente em inglês (`culture=en-GB`), moeda da conta não medida.

### 4.0l MelBet: validar ao vivo e trocar a fixture emprestada (s420). **VIVA, só no harness**

A MelBet entrou na 0.7.57 como 6ª espelho da 1xBet (`CASA_MELBET.md`), **sem recon de conta**:
ninguém aqui tinha conta e o Claude in Chrome barra o domínio. Medido por fora: mesmo
`sys-v3-host-app` das espelho (`Desktop/Melbet`), e o único código da base (`88772424445`,
print do Jaao26) é da série de 11 dígitos. O harness serve a fixture da PariPesa no endereço da
MelBet, com teto de `Count` 500 e 3.

- 1ª captura ao vivo de um tester: o roteiro do que conferir está no `CASA_MELBET §16`.
- Se o popup disser "hook ATIVO · respostas 0" com o histórico aberto, o caminho da API é outro.
- Trocar fixture e `CODIGO_EXEMPLO` pelos da conta real, e provar o botão Conectar em produção.

### 4.0m Jack: trocar a fixture emprestada (s424). **VIVA e capturando; a fixture ainda é da MyStake**

A Jack (`jack.com`) entrou na 0.7.59 como 5ª casa BetConstruct, espelho da MyStake
(`CASA_JACK.md`), **sem conta**. O harness serve a fixture da MyStake no endereço da Jack e
compara os blocos byte a byte.

**Validada ao vivo** (medido no banco em 13/12, s477): Gabriel 14 bilhetes (20-21/10), arrudex
462 (`virada_log` diário desde 07/12, Ficha no caminho) e o Feca em 13/12: 10 capturadas, 1 pela
Ficha, **0 para a IA**, 0 recusadas, e ele conferiu na tela ("pareceu bem correto"). Ficha nas 3
listas da Railway (`audit_ficha_railway.py`, 43 casas). Múltiplas de 3 pernas, odd com 4 casas.

- Falta só: trocar fixture e `CODIGO_EXEMPLO` (emprestados da MyStake) por bilhetes da própria
  Jack, e conferir o `CASA_JACK` (corpo herdado) contra o cru real.

### 4.0x Locasbet: validar ao vivo e trocar a fixture emprestada (s437). **VIVA, só no harness**

A Locasbet entrou na 0.7.71 como 7ª casa BetConstruct, espelho da MyStake (`CASA_LOCASBET.md`),
**sem conta**, pelo caminho da Jack: 401 contra 404 no `messagetosport` em `locasbet12.com` e
`locas.bet`, mesmo `helpers.js` com o mesmo hash. O harness serve a fixture da MyStake em três
hosts da casa e compara os blocos byte a byte.

- Grafia já unificada (01/11): a conta do Gabriel era `Locas.bet` e virou `Locasbet` pelo
  `unificar_casas.py --aplicar` (1 `parceiros`, 1 `casas_meta`, 0 bilhetes), conferido na base.
- **Domínio que roda o número:** registrados `locas.bet`, `locasbet.com` e `locasbet12` a `20`.
  Se a casa passar do 20, acrescentar em `_HOSTS_POR_CASA`, manifest e popup (`CASA_LOCASBET §1`).
- 1ª captura ao vivo (o Gabriel tem a conta): roteiro no `CASA_LOCASBET §16`. Conferir a moeda
  (`USDT` no cadastro) contra o `CurrencySTR` do bilhete.
- Trocar fixture e `CODIGO_EXEMPLO` (emprestado da MyStake) pelos da conta real, e provar o botão
  Conectar em produção (`_casaConectavel('Locasbet')` com controle negativo).

### 4.0n Vave: medir aberta, devolvida e cashout; virar a Ficha (s425, s427). **VIVA, ganha medida, adaptador escrito**

A Vave entrou na 0.7.60 com recon na conta do Feca (`CASA_VAVE.md`, `vv_inject.js`, plataforma
própria `softlabs`). A conta tinha **11 bilhetes, todos perdidos**: `win`/`winFull` em ganha,
`betCashoutAmount`, os status `0`/`2`/`3`/`8`, freebet, bônus, bet builder e sistema nunca
foram vistos. Hoje só o dinheiro decide (`CASA_VAVE §5`): `W` exige `winFull` = stake × odd ou
`win` = stake × (odd − 1); o resto sobe "a conferir" e **fica aberto até alguém medir**.

- Ganha medida em 23/10/2026 nos crus reais (`win` = `winFull` = retorno, `CASA_VAVE §2.5`). Falta
  trocar o clone do harness por um ganho real na fixture.
- 1ª aberta: o potencial = `taxesData.potentialWinAmount` está medido na 20bet (s428, espelho,
  `casos/20bet.mjs`). Falta provar no harness que a liquidada vence a aberta (sem cobertura).
- Fuso do `finishedAt` não provado; está fora do bloco.
- Adaptador `vv` (s427, 0.7.63): o cru leva o `dicionario`. `VAVE` nas 3 listas da Railway desde
  25/10/2026 (s428). Falta a 1ª captura conferida no `virada_log`.
- O domínio troca (`34evav91.com`): o manifest tem esse e `vave.com`; outro número cai no inject
  tardio do popup, que parte do token do `localStorage` (provado ao vivo colando o inject depois
  do load). Ainda não provado pela extensão instalada.

### 4.0q 20bet: virar a Ficha e validar a 1ª captura (s428). **VIVA, só no harness**

A 20bet entrou na 0.7.64 como espelho da Vave (`CASA_20BET.md`), recon no Chrome do Feca na conta
do Gabriel (12 bilhetes em USD: 10 perdidos, 2 abertos, 3 bet builders). O inject real foi rodado
sobre a resposta da casa no sandbox, não pela extensão instalada.

- `20BET` nas 3 listas da Railway desde 25/10/2026, SEM backtest (decisão do Feca: "precisa sim
  estar todas nas fichas"). Falta a 1ª captura conferida no `virada_log` (pela Ficha × para a IA).
- 1ª captura pela extensão: contagem contra a lista `All`, código de 8 dígitos dedupando com os
  57 bilhetes de print do Gabriel, conta cadastrada em USD.
- Bet builder vai à IA (a Ficha recusa): a casa só manda as seleções como texto
  (`betBetBuilderLegs`). Se o volume crescer, decidir se a Ficha aceita perna única com o texto.
- Sem amostra: ganha, cashout, bônus ("20bet boost" das combos prontas), freebet.

### 4.0r Sportsbet.io: virar a Ficha, medir outra moeda e cashout (s428). **VIVA, só no harness + inject ao vivo**

A Sportsbet.io entrou na 0.7.65 (`CASA_SPORTSBETIO.md`, `sbi_inject.js`, adaptador `sbi`), recon na
conta do Feca em USDT (18 liquidadas, 13 abertas). O inject real rodou ao vivo colado na aba; a
captura pela extensão instalada ainda não.

- `SPORTSBETIO` nas 3 listas da Railway desde 25/10/2026, SEM backtest (mesma decisão). Falta a
  1ª captura conferida no `virada_log`.
- **Escala:** 1e8 medida em USDT e, desde a s465, em USDC (5 reais do Jonathan, `d8f167e`).
  **BRL segue sem prova** e, desde a s465, nem vai à IA (`app/travas_entrada.py`): o inject divide
  toda moeda por 1e8 e a conta em real virava `Stake: 0,01`. Os 185 BRL da base são de 2023 e não
  têm gabarito. Indício, não prova: o mercado "(máx. R$10)" tem `stakeAmount` 999999 (1e5?). Para
  destravar, medir uma conta em real contra o CARD, nos dois lados (inject e adaptador).
- Sem amostra: cashout (`cashout.instances`), freebet, sistema, anulada inteira; `cashBackStake`
  sem significado medido.
- Bet Builder vai à IA (perna única com `;`). 11 de 31 bilhetes do recon eram Bet Builder.

### 4.0s Tornadobet: validar ao vivo e trocar a fixture emprestada (s428). **VIVA, só no harness**

Entrou na 0.7.66 sem conta de teste, espelho da BetMartini (`CASA_TORNADOBET.md`). O harness serve
os bilhetes da Estrela Bet no host dela. Na 1ª captura: fixture da conta, cards lidos na tela,
corpo real (`culture`, `countryCode`, `timezoneOffset`), moeda do cadastro, e os 25 bilhetes de print
do Gabriel dedupando. Espelho numerado: o número difere entre pessoas no mesmo dia; domínio novo
precisa entrar no manifest, `popup.js` e `_HOSTS_POR_CASA` com versão nova.

### 4.0t Stake.com: medir aposta comum liquidada, cashout e boost (s428). **VIVA, inject ao vivo**

Entrou na 0.7.67 (`CASA_STAKECOM.md`, `stc_inject.js`, adaptador `stc`). A conta do recon tinha
só props liquidadas (15) e apostas comuns abertas (3, Fórmula 1). Sem amostra: `SportBet` liquidada
(estado das pernas e `payout`), cashout ≠ stake, cancelada, corrida, XMulti, boost/promoção. O inject
usa cópia literal das queries da página: se a casa mudar o schema, a query inteira falha (o erro da
casa sobe no autodiagnóstico). Falta a 1ª captura pela extensão instalada.

**E1.3 (s465):** a XMulti LIQUIDADA em USDT passa pela Ficha (backtest D22 nas 142 de 30 dias:
stake, resultado e retorno 142/142; odd 141, a divergência é a da IA abaixo; data 132, nas 10
outras a IA gravou a colocação e a Ficha segue o `MASTER_OUTPUT §4`). Abertos:
- **Passo 2: as abertas sem `iid`**, medido em 23/11 (só leitura, `stc_abertas.py` da s465): 383
  props e 98 XMulti passaram a liquidadas, o `aliases()` ligou todas sem linha dupla, stake e odd
  do bilhete iguais. Gasto estimado das abertas desde 09/11: ~58% (props US$ 6,01, XMulti 1,84).
  - **Props aberta: NO AR em 23/11 (`e12dbec`, deploy `0afc79f4`). Falta só ler a 1ª captura
    da Stake.com depois do deploy (`virada_log`: pela_ficha, aberta_atrasada, para_ia,
    ficha_recusada); conferida, o item sai daqui (s465).** Código =
    UUID do `bet.id` (`stc._codigo_da_aberta`, só `SwishBet`, só aberta, só sem `iid`). A lista
    de abertas não traz o NOME do esporte, só o slug: `stc._ESPORTE_DO_SLUG` o leva ao nome que a
    casa escreve na liquidada (3 esportes medidos; fora deles, esporte vazio e IA). **Decisão da
    consultoria (aceito):** o mapa, e não o slug cru no dicionário (a descrição sairia "texto da
    casa" até a semente aprender, e congelaria). Aceitas também as duas lacunas (irmãs não
    conferidas e XMulti aberta atrasada vão à IA).
    Trava nova: aberta cuja liquidada (outro código) já tem cru nesta conta é atrasada e não
    grava nem vai à IA (`ficha.codigos_irmaos`, `virada.ATRASADA`); em 30 dias, 0 casos.
    **Condição da consultoria:** sem linha gravada, a atrasada não conta como `pela_ficha` no
    `virada_log`; vai à coluna própria `aberta_atrasada` (S7, 4 de 4 mutações detectadas).
    Backtest nas 383 (dicionário de produção): 383 montam com o UUID, 383 gravariam (83 com
    perna em texto da casa), linha = a da liquidada em 365; 6 diferem só na odd (perna anulada:
    a liquidação refresca a odd da aberta) e 11 só na descrição (a liquidada em `Basquete` ou
    com outro nome de time). Contra a linha da IA: stake e odd 382/382; esporte difere em 72
    (a Ficha diz `Múltiplos` em 3+ jogos, a IA o esporte) e descrição em 183 (dicionário × texto
    da casa copiado pela IA). Gates: `test_adaptador_stc.py` (mutações 17-23) e 5 testes de
    banco `test_stc_*` (S1-S6), 13 de 13 mutações detectadas.
  - **XMulti aberta fica com a IA:** a perna traz a cotação ao vivo (mudou em 81 de 98) e a Ficha
    exige odd por perna. Só volta com uma fonte da odd da perna na aberta. A trava de atrasada
    não a cobre (ela recusa antes); a aberta atrasada de XMulti pela IA segue possível (0 em 30
    dias).
- **692098480 (Gabriel), sem prazo:** a IA gravou odd 9,201848977, 0,17 USDT a mais que o pago
  (70 × 9,19945194 = 643,96). A Ficha não corrige linha existente; corrigir à mão ou por script.
- RacingBet segue recusada (8 do Gabriel, sem gabarito).
- **Boxe (3 códigos):** esporte que o dicionário da Stake.com não conhece; vão à IA. Sem prazo.
- **Duas linhas com esporte fora do Master (s465, 24/11):** 452101 (696793225) e 452103
  (696778375), Jonathan, `Pessoal [Pessoal]`, L, gravadas pela IA em 22/11 com esporte `Hóquei no
  Gelo` (o Master diz `Hóquei`). A semente recusou o voto (`semente_recusa`, "valor da IA fora do
  Master", n 2) e o dicionário segue certo (`hóquei no gelo → Hóquei`). Corrigir por script; a
  recaptura não conserta (o UPSERT congela esporte).
- **Odd com ruído de float (s465):** 698119540 (Jonathan, cashout SwishBet, W) gravou odd
  `0,9237534710000001` (= 323,31 ÷ 350). O valor está certo, só não foi arredondado. Ver quem
  grava a odd de cashout sem arredondar antes de corrigir a linha.
- **Semente divergente em `rushingyards` (s465):** na captura do Jonathan de 24/11 07:00, a IA
  classificou o mesmo mercado como `Jardas` (697951507, `rachaad white rushingyards`) e como
  `Player Props` (697942216, `samaje perine rushingyards`), e a semente aprendeu os dois. A chave
  da categoria é jogador + estatística, então cada jogador novo vai uma vez à IA e pode cair de
  um lado ou do outro. Decidir a categoria de `rushingyards` antes de corrigir as chaves.
- **Cashout de SwishBet com retorno ≠ stake segue recusado (s465, regra 5):** 1 código em 30
  dias (698119540), vai à IA, que gravou certo o dinheiro. A XMulti perdida com perna `pending`
  ou `providerBet 'confirmAccepted'` saiu daqui: entrou no E1.3 (29/11, `CASA_STAKECOM §5`).
- Conferir na próxima captura que os 201 códigos marcados "termo fora do dicionário" (já cobertos
  pela semente de 23/11) foram pela Ficha.

### 4.0w Kalshi: no ar e sincronizando; restam os casos não medidos (s439). **VIVA**

Casa por API, irmã da Polymarket (`casas/CASA_KALSHI.md`). Construída na s435 (coletor) e
na s439 (chave cifrada, `/kalshi/sync`, painel com o passo a passo, Caixa automática), com
aval do Feca para o `include_router` no `main.py` (01/11). O que segue aberto:
- **`KALSHI_CHAVE_CIFRA` criada** na Railway pelo Feca (01/11, 22:40). **Trocar o valor
  invalida toda chave guardada** (o usuário reconecta).
- **1ª sincronização real feita** na conta do Feca (01/11, à noite): aposta e Caixa
  conferidas por ele na tela ("parece ter sincronizado e estar certinho").
- **Tolerância da Caixa:** a Kalshi guarda 4 casas e o Sharpen centavos, como a
  Polymarket, mas o `_caixa_tol` (`repository.py`, da Ficha) só abre a faixa √n para a
  Polymarket. Com poucas apostas o meio centavo basta; com centenas, deve virar
  divergência de arredondamento. Pedir a linha ao dono do `repository.py`.
- **Não medido:** unidade de `revenue` do settlement (só veio 0), venda antes de liquidar,
  mercado anulado/escalar, saque, `fee_cents` de depósito, `/historical/positions`.
  Conferir na 1ª W e no 1º saque.
- **Popup sem prints:** os prints da tela de criação da chave mostram a chave privada do
  Feca; o passo a passo saiu só em texto, com os rótulos da tela. Print borrado é opcional.
- **HUMANA:** a chave usada no recon apareceu inteira num print na conversa. É só leitura,
  mas o Feca apaga e cria outra (e conecta a nova pelo painel).
### 4.0v Sportaza: 1ª captura pela extensão instalada e a virada da Ficha (s434). **VIVA, harness com fixture real**

Entrou na 0.7.69, 11ª Altenar, espelho da Vavada, recon LOGADO na conta do Feca (USD,
`CASA_SPORTAZA.md`). Harness e adaptador `vb` com 6 bilhetes reais conferidos no card.
- 1ª captura pela 0.7.69 instalada, conferida contra as abas (30/10/2026: 9 abertas, 18
  processadas em 10 dias) e no `virada_log` depois de `SPORTAZA` nas 3 listas da Railway.
- **Conta cadastrada em USD antes de capturar**: o bloco diz `R$` e não escreve `Moeda:`.
- **`status 21`**: a tela pede `[1,8,21,2,4,18]` nas processadas e o `vb_inject` não pede o 21.
  Zero aposta no 21 nesta conta em 365 dias. Medir o que é (cashout? anulada?) antes de mexer no
  inject compartilhado das 11 casas.
- Espelho numerado (`sportaza-5178.com`): domínio novo entra no manifest, `popup.js` e
  `_HOSTS_POR_CASA`, com versão nova.

### 4.0zg 99play: validar a 1ª captura real, sair do print liberado e virar a Ficha (s472). **VIVA, só no harness**

Entrou na 0.7.97, 12ª Altenar, espelho da Kikobet/Tornadobet (`CASA_99PLAY.md`), **sem conta**:
recon de 02/12/2026 no Chrome sem login (`99play.io/sports`, `altenarWSDK` na página,
`integration=24games1`, da plataforma e não da marca). O harness serve a fixture da Estrela Bet
no host dela, pelos dois caminhos de widget. Grafia da base `99play` (1 conta do Jaao26 em BRL,
22 bilhetes). **Nada provado de ponta a ponta.** A 1ª captura real de um usuário confirma:
- (a) se a tela dispara o `widgetExpandedBetHistory` ou só o compacto, como a Betpix365;
- (b) a moeda da conta (cassino cripto: USDT, como a Betrebels?), com o cadastro acertado ANTES;
- (c) se o host da aba é mesmo `99play.io` (outro domínio exige manifest, `popup.js` e
  `_HOSTS_POR_CASA`, com versão nova).

Depois dela: fixture da conta no harness, cards lidos na tela, `CODIGO_EXEMPLO` capturado,
os 10 bilhetes de print do Jaao26 dedupando (Migração B'), `99PLAY` fora do `PRINT_LIBERADO`
(decisão do Feca, 02/12/2026: só sai quando a captura for conferida). Ficha virada em 10/12
(s475; 59 de 60 crus reais batendo com a IA, 1 recusa). Botão Conectar a provar
em produção quando o deploy voltar (parado desde 27/11, trial da Railway). Aviso ao grupo:
**só depois da validação**, e com o "pode mandar" do Feca.

### 4.0zh Oddsturbo: sair do print liberado (s473). **VIVA, captura VALIDADA em 02/12, Ficha virada em 05/12**

Entrou na 0.8.0, plataforma PRÓPRIA (Next.js, rodapé "solutiplay"), família `ot`
(`CASA_ODDSTURBO.md`), **sem conta**: recon do Arruda em 02/12/2026 por "Copy response" (5
múltiplas, só a página 1, sem card lido). Grafia da base `Oddsturbo` (14 bilhetes do Gabriel por
print, 8 caracteres). **1ª captura real do Arruda em 02/12 15:11 ("deu bom", print da grade):**
14 bilhetes (10 abertos, 3 L, 1 W), JLV7SD36 W @ 10,17315 como no harness.
- (a) caminho e tela chamando a API: **PROVADO** pela captura (o inject só pede depois de aprender);
- (b) **paginação**: NÃO medida (14 e 26 códigos por conta; não se sabe se houve `page=2`);
- (c) **status fora da amostra**: a perna `half_lost` já apareceu nos crus; salvar os crus reais
  (`captura_crua`, casa `ODDSTURBO`) como fixture no lugar dos clones sintéticos.

O Gabriel apagou os 14 bilhetes de print à mão (02/12 15:08, lixeira de 90 dias), então não há
Migração B' a provar; os 26 crus dele ainda não foram extraídos. Falta: `ODDSTURBO` fora do
`PRINT_LIBERADO` (decisão do Feca). Ficha virada em 05/12 (s475): até 10/12, 92 apostas pela
Ficha e 40 pela IA em 26 capturas, custo da IA de ~US$ 0,40-0,80 para ~US$ 0,08 por leitura. Aviso ao grupo: **não sai**
(decisão do Feca, 02/12/2026). Nota da 0.8.0 na home: pendente, e sem ela o `test_changelog` segue vermelho.

### 4.0zi `audit_sharpenup`: o check do autodiagnóstico está cego (s473). **VIVA**

`content_diag()` procura `const diag = {…}[casa]`, e o mapa virou o retorno de `_diagRodada()`:
devolve conjunto VAZIO e acusa "sem entrada no mapa de autodiagnóstico" em TODA casa de robô
(medido em 02/12/2026: GiroCerto e Oddsturbo, que têm a entrada). É WARN, então ninguém viu.
Conserto: apontar o regex para o objeto dentro de `_diagRodada` e provar por mutação.

### 4.0zc Roobet: validar ao vivo e trocar a fixture emprestada (s470). **VIVA, só no harness**

Entrou na 0.7.95, 8ª BetBy, espelho da Duel/Betfury (`CASA_ROOBET.md`), **sem conta**. O harness
serve os bilhetes da Betpanda no host dela (`api-g-c7818b61-607`). Aviso ao grupo: **não sai**,
pedido do Feca (27/11/2026); nota só na home. Virada da Ficha FEITA (27/11 20:00, redeploy
`bf2e11c1`) e botão Conectar provado em produção com controle negativo.
- **Não provado:** que a lista logada sai em `/api/v1/my_bets/list` (sem sessão só aparece o
  long-poll público). A 1ª captura confirma; se não enganchar, `/sharpenup-diagnostico`.
- Na 1ª captura: conta cadastrada na moeda certa antes, fixture da conta no harness, cards lidos
  na tela, `CODIGO_EXEMPLO` real no `audit_sharpenup.py` e o `virada_log` lido.

### 4.0zb Vem com Sorte: virar a Ficha e validar a 1ª captura (s467). **VIVA, harness com fixture real + replay ao vivo**

Entrou na 0.7.93 (plataforma própria, família `vcs`, `CASA_VEMCOMSORTE.md`). O replay a frio
foi provado na aba logada do Feca (7 de 7, `fim`); a extensão instalada não rodou. Aviso ao
grupo: **não sai**, pedido do Feca (26/11/2026); nota só na home.
- **Virada: FEITA** (26/11/2026 14:10; as três listas lidas na CLI terminam em VEMCOMSORTE,
  redeploy `1ce451c2` SUCCESS). Semente do dicionário fica com o job das 04h (sem par gravado
  da casa ainda). Falta conferir a 1ª captura no `virada_log` (pela_ficha × para_ia ×
  ficha_recusada).
- **1ª captura:** botão Conectar já provado em produção (`_casaConectavel` com controle
  negativo). Falta Copiar bilhetes pela extensão instalada e conferir contagem, código, data
  do evento e a odd completa no dashboard.
- **Sem amostra, o adaptador recusa:** simples, `VOID`, `CASHOUT`, `HALF_WIN`/`HALF_LOSE`,
  `SYSTEM`/`FLEXIBLE`/`ONE_CUT`, ganha com perna não-`WIN`. Medir quando aparecer.
- **Janela de ~123 dias:** a API não alcança bilhete mais antigo. Se o dono quiser o
  histórico anterior, só por print.
- O WARN de autodiagnóstico do `audit_sharpenup` é o defeito já registrado no 4.0za.

### 4.0za Epicbet: a captura do Gabriel (s462). **VIVA, virada, 1ª captura conferida**

Entrou na 0.7.91 (plataforma própria tRPC, família `eb`, `CASA_EPICBET.md`). Virada, botão e
1ª captura (a do Feca, 13 bilhetes, 11 pela Ficha) estão provados no `DIARIO.md` da Ficha
(22/11/2026). Print recusado como em toda casa de captura (Feca, 22/11/2026). Aviso ao grupo: **não sai**, decisão do Feca (22/11/2026). Sem ele, quem parear
com extensão anterior à 0.7.91 toma 426; a 0.7.92 passa a mostrar o motivo no popup.
- **1ª captura do Gabriel:** ele tem 17 bilhetes da Epicbet gravados em 21/11 17:39 UTC
  (códigos 1 a 17, `origem='extracao'`, todos resolvidos). O código é o mesmo `sequence` que a
  captura manda: conferir no banco que nenhuma linha duplica e que a stake (R$, congelada na
  linha resolvida) ficou a dele.
- **Sem amostra, o adaptador recusa:** simples, cashout, boost, bet builder, anulada, ganha com
  perna pushed/meia, `partially_won`, `cashed out`, `campaign settled`. Medir quando aparecer.
- **`audit_sharpenup` cego ao autodiagnóstico:** procura `const diag = {` no `content.js`, que
  virou `_diagRodada()`; acusa WARN em TODA casa de captura.

### 4.0z GiroCerto: virar a Ficha, validar a 1ª captura e a janela de 50 (s455). **VIVA, harness com fixture real**

Entrou na 0.7.84, plataforma própria, família `gc`, recon LOGADO no Chrome do Feca
(`CASA_GIROCERTO.md`). Harness e adaptador com 50 bilhetes reais, inject provado ao vivo na aba.
- ~~Virada nas 3 listas da Railway~~ e ~~botão Conectar provado em produção~~: feitos na s455
  (16/11/2026). A semente manual travou (conexão perdida); a diária das 04h cobre, e só há o
  que semear depois do 1º cru da GiroCerto.
- ~~1ª captura pela extensão instalada~~: feita (s461, 18/11/2026). Jonathan 40 bilhetes,
  Gabriel 2, nenhum cru sem bilhete. 11 pela Ficha, o resto pela IA por "termo fora do
  dicionário" (casa nova; a semente diária cobre). Duas datas erradas da IA corrigidas por
  `scripts/corrigir_data_girocerto_s461.py`. Falta conferir que a próxima captura vai mais
  pela Ficha depois da semente.
- **A API só entrega os 50 mais recentes.** Decidido (Feca, 16/11/2026): o print segue aceito
  na GiroCerto (`captura.PRINT_LIBERADO`). Aberto: o mesmo bilhete por print e pela extensão
  dedupa pelo `code`, mas o print da GiroCerto já errou 1 código em 107 (9 caracteres): medir
  duplicata (print × captura) nas contas do Jonathan e do Gabriel.
- ~~Múltipla~~: suportada na 0.7.90 e na Ficha (s461, 2 reais do Gabriel): perdida, ganha cheia
  e ganha com perna anulada. **Sem amostra, o adaptador recusa:** aberta, builder, múltipla com
  perna meia, cashout, freebet, turbinada. Medir cada uma quando aparecer numa conta viva.

### 4.0y CopaWin: virar a Ficha e validar a 1ª captura (s451). **VIVA, harness com fixture real**

Entrou na 0.7.77 (aviso ao grupo na 0.7.78), plataforma própria, família `cw`, recon LOGADO
na conta limitada do Feca (`CASA_COPAWIN.md`). Harness e adaptador com 15 bilhetes reais.
- **Virada:** `COPAWIN` em `FICHA_SOMBRA_CASAS`, `FICHA_CASAS_VIRADAS` e
  `EXTRACAO_SEM_PENSAMENTO` (Railway, serviço `extrator`; comando com o Feca), depois
  `python scripts/semear_dicionario.py --aplicar`.
- **Botão Conectar em produção:** `_casaConectavel('CopaWin')` × controle negativo, e
  `COPAWIN` em `captura` no `/casas`. O Chrome travou antes da prova.
- **1ª captura pela extensão instalada**, conferida no `virada_log` (pela_ficha × para_ia).
- **Sem amostra, o adaptador recusa:** múltipla `void` ou com cashout, boost e a Odd Turbinada.
  Medir cada uma quando aparecer numa conta viva. Aberta e múltipla saíram desta lista na s465
  (E1.2): medidas em 30 dias de `captura_crua`.
- **Simples `won` que não fecha (s465, sem prazo):** 18 códigos do Jonathan em 30 dias (até
  22/11/2026), retorno ≠ stake × odd (ex.: 75 sobre 150 @ 2,02, retorno = stake/2; 417 sobre
  300 @ 1,78). Parece meia vitória/derrota sem linha partida ou produto da casa. Seguem com a IA.
  Medir contra o card antes de liberar.
- **`boost_pct` (s465, sem prazo):** 1 código do Jonathan (705192, `boost_pct` 5.00, `lost`).
  Sem amostra de `won` com boost, a conta do retorno não está provada.
- **Múltipla `won` que nenhuma conta explica (s465):** 12 em 30 dias (6 com perna PERDIDA e
  `status won` com retorno, ex. 713945 pagou stake × 1,9425 com uma perna perdida). Produto da
  casa sem amostra; o adaptador recusa e a IA lê. Medir no card.
- **A IA gravou W numa aposta ABERTA (s465, 836516 do Jonathan, 23/11/2026 01:14 UTC):** o bloco
  dizia `Status: em aberto (... NÃO liquidar; sem resultado)` e a nota da própria IA diz
  "Resultado deixado VAZIO", mas a linha nasceu `W/resolvida` (origem `extracao`; o
  `corrigir_stake_tsv` reproduzido local não cria nem tira o W). Nenhum portão confere o
  resultado da IA contra um bloco "em aberto". Com o E1.2 a aberta da CopaWin vai pela Ficha;
  nas outras casas o furo segue. **Risco R48 da consultoria (D02).** Medido em 23/11/2026 (só
  leitura, 30 dias, `scratchpad/r48_medir.py` da s465): 3.875 linhas `extracao` com resultado;
  2.258 com cru do mesmo código até 15 min antes da criação; em 751 esse cru era ABERTO pela
  Ficha real. Dessas, 723 liquidaram na casa com o MESMO resultado do banco (não dá para saber
  com que resultado a linha nasceu: o banco não guarda isso), 16 têm o cru mais recente recusado
  pela Ficha (não julgadas) e 12 seguem abertas na casa. Das 12, 11 nasceram SEM resultado e
  ganharam um por correção humana (`correcoes.valor_anterior` vazio, `origem` NULL). **Sobra só o
  836516.** Fica aqui; se repetir, vira item do plano.
- **Jaao26 entrava por print** (166 bilhetes, 15 a 27/10). Com `COPAWIN` em `CASAS_COM_FICHA`,
  print e PDF dela são recusados no `/extrair`: ele precisa da extensão.

### 4.0u Soh Props - Nômade: o que ficou aberto no onboarding (s430). **VIVA, medida**

- **Jogo da madrugada postado na véspera.** `4h35` postado às 18:58 do dia 23 é jogo do dia 24, e o
  bot ao vivo usa a data da MENSAGEM (`dataDaLegenda` só lê data escrita ou `amanha`). No passado
  corrigi à mão (#29). "Hora menor que a da mensagem → dia seguinte" erraria em aposta feita com o
  jogo em andamento: **decisão do Feca** (regra × pedir a data na legenda, `25-10 4h35`).
- **`0.5❌` sem o `u`** não vira linha de stake (`RE_LINHA_STAKE` exige o `u`). Ao vivo vira aviso
  ("assumi 1u"), não perda calada.
- **Casas sem `CASA_*.md`:** `Win.Bet` só existe no bot e nos mapas de favicon (a CopaWin
  ganhou o dela na s451; a 99play, na s472, item 4.0zg). Leitura por print na tela de Extração não tem arquivo de tradução.
- **99play cai no globo:** o favicon dela só existe num CDN (`api.koraigaming.com`) que o Google
  S2 não lê. A CopaWin estava em `copawnbr.com`; a s451 passou os mapas a `wncopa.com`, o domínio
  medido no recon, e o ícone **não foi conferido** na tela.
- **As 9 abertas do passado** (`SPN202610-28/30/31/32/35/36/37/47/48`) não estão no storage do bot:
  o resultado entra pelo dashboard, não por edição da legenda.

### 4.0p Casas .bet.br em banho-maria: o cru nunca chegou (s427). **PARADA, decisão do Feca**

Decisão do Feca (23/10/2026): "Essas casas não estão sendo usadas por ninguém no momento, precisa
aguardar a legislação liberar. Deixar tudo pronto, porém em banho maria para quando voltarem."

Bet365 (2.265 bilhetes nos últimos 30 dias quando medido), Betano (504), Stake, Novibet, Superbet,
Pinnacle e Betnacional mandam texto e nunca gravaram cru na `captura_crua`, embora o inject mande.
Paripesa e 1xBit (fora do .bet.br) também não. Causa não medida; hipótese da Bet365: o histórico
mora num iframe e o content roda só no topo (`all_frames:false`). Quando voltarem: captura ao vivo
com o console aberto (`[SharpenUp] cru da rodada:`), depois adaptador por família, backtest e
virada, como as outras.

### 4.0o Thunderpick: mensagem do cadastro em EUR, medir devolvida/cashout/freebet (s426). **VIVA, 1ª captura pendente**

A Thunderpick entrou na 0.7.61 com recon na conta do Feca (`CASA_THUNDERPICK.md`,
`thp_inject.js`, plataforma própria). A conta é **sempre em euro** e a tela da casa pode
mostrar outra moeda, convertida pelo câmbio do DIA (`CASA_THUNDERPICK §1.1`).

- **Mensagem no cadastro da conta** (pedido do Feca, 22/10/2026): ao escolher Thunderpick,
  explicar que a conta é em EUR, que a Caixa Inteligente confere em EUR e que, para comparar
  com a casa, a exibição da casa tem de estar em EUR. Texto aprovado pelo Feca ANTES, depois
  `/nova-ui`.
- **Pergunta aberta:** a frente de moeda tem sigilo (02/10: fora de aviso, changelog e home).
  A mensagem do cadastro é exceção?
- Ideia, não decidida: "ver em USD" como exibição do sistema inteiro (não por casa). Contra
  a ideia de deixar o usuário escolher outra moeda NA CONTA: o `/salvar` grava pela moeda
  cadastrada e EUR lido como USD erra ~12%, e a Caixa divergiria todo dia só de câmbio.
- 1ª devolvida/cancelada/cashout/freebet/boost: salvar o JSON como fixture e trocar o clone.
- `gameId` fora do mapa (6, 10, 11, 14, 15, 43): medir pela liga e somar ao `_ESPORTE_THP`
  (`content.js`) E ao `_ESPORTE` (`app/adaptadores/thp.py`). 23 e 31 vistos só em múltipla.
- Teto do `take` não medido: com mais de 100 liquidadas, conferir a contagem contra a casa.
- 98 crus do Gabriel (e 6 do Feca) chegaram sem linha no banco: a captura não foi salva.
- Captura pela extensão instalada e botão Conectar em produção: não provados.

### 4.0h Shuffle: validar ao vivo a 1ª captura e decidir o aviso (s401). **VIVA, só no harness**

A Shuffle entrou no SharpenUp 0.7.47 (`shf_inject.js`, `CASA_SHUFFLE.md`) com o harness verde
sobre a conta inteira do Feca (31 bilhetes). Nada rodou na casa pela extensão ainda.

- **1ª captura ao vivo** na conta do Feca, **cadastrada em USDT antes**: esperado 31+ bilhetes,
  o sistema de 54,996 sobre 60 como `W` @ 0,9166, a múltipla com perna PUSHED como `W` @
  5,1192 (não 11,52). Conferir no console da aba que o token foi aprendido sem abrir Minhas
  Apostas (`[SharpenUp shf_inject] token aprendido de …`).
- ~~Provar o botão Conectar em produção~~ **feito em 08/10/2026**: `_casaConectavel('Shuffle')`
  true, controle negativo false, `Shuffle` em `GET /casas` → `captura`.
- **Aviso ao grupo:** é capacidade nova; a nota da home saiu genérica. Falta a decisão do Feca
  (anunciar a Shuffle pelo nome ou manter sigilo como as casas cripto).
- Sem amostra: cashout executado, anulada/cancelada, `PARTIAL`, boost, bet builder, outra moeda.

### 4.0g 1xBit: validar ao vivo, e medir o teto de `Count` nas outras espelho (s399). **VIVA, não medida nas outras**

A 1xBit recusa `Count` acima de 500 (HTTP 400, `CASA_1XBIT §2.2`) e o `x1_inject` passou a
recuar para o teto e partir a janela. Duas coisas abertas:

- **1ª captura ao vivo** na conta do Feca (cadastrada em USDT): esperado 8 de 8, todos `L`, a
  `88346311263` com odd 8,9179 (não os 33,175 do card).
- **SapphireBet, PariPesa e Megapari** têm na `CASA_*.md` a medição COPIADA da 1xBet
  (`Count:5000` devolvendo 95), nunca repetida no caminho `/bethistory-api/Web/`. Se tiverem o
  mesmo teto, a captura delas morria no 1º pedido do replay desde a s391 e só entregava a janela
  da tela (as validações de 04/10 tinham poucas apostas, dentro da janela). A 0.7.45 já cobre;
  falta medir para corrigir as docs e saber se houve bilhete perdido: `Count:501` no console da
  casa, com os headers da requisição real.

### 4.0e Caixa da Polymarket: o que acontece quando a trava não fecha (s397, fonte trocada na s398). **VIVA, não medida**

Desde a s398 a Caixa automática lê depósitos e saques do extrato da própria Polymarket
(`/v2/activity`), e não mais do Blockscout, que passou a responder 403 em 06/10/2026
(`CASA_POLYMARKET §17`). A trava continua: o extrato somado tem de dar o saldo on-chain.
Se não fechar, a Caixa para de conferir e o sync avisa, e **não há segundo caminho**: o
`eth_getLogs` direto é lento demais para o histórico inteiro (12-22 s por pedido nos
RPCs gratuitos). Nenhum caso de trava aberta foi visto ainda. Também em aberto:
lançamento automático apagado no extrato **volta** no próximo sync (o `ref` deixa de
existir e o INSERT entra de novo). E os textos que ainda falam em "blockchain" e
"transferências" no aviso do sync (`main._polymarket_caixa`) e no motivo da trava
(`repository.caixa_polymarket_sync`) ficaram para depois, porque os dois arquivos
estavam com a outra sessão aberta.

### 4.0c A trava de `fim` do replay que nunca destrava — a 2ª captura na mesma aba devolve o acumulado velho (s393). **VIVA na família, medida só na DEX**

Corrigida na DEX Sport (0.7.42, `53b7e11`): o `fimReplay` do inject e o `<casa>FimReal` do
`content.js` latchavam em `true` na 1ª rodada, e a 2ª captura na mesma aba reenviava o mapa
velho sem tocar a rede — aposta liquidada entre as duas subia `em aberto` (`b779a93a`, Feca).
A Bolsa destrava só o lado do inject (`bda_inject.js`, s299); o `bdaFimReal` do content segue
latchado. Pelo grep (s393), o `fimReplay` sem reset no pedido existe em `kto_inject`, `stk_inject`,
`pn_inject`, `nv_inject`, `jb_inject`, `pt_inject`, `rg_inject`, `bnc_inject` e `tv_inject` — **não medido** se cada um cai no
mesmo sintoma (depende de o content formatar na 1ª leitura e de o mapa guardar a versão velha).
Saída: o padrão da DEX (pedido novo = rodada do zero nos dois lados) com o caso de 2ª rodada
no harness de cada casa, mutação nas duas metades. **Também falta:** validar a DEX ao vivo com
duas capturas seguidas sem fechar a aba.

*(bloco herdado do `STATUS §5`, verbatim — a varredura de 10/08, s261.)*

**Próximo passo (backlog vivo, um por vez):**
- **Régua de caixa, etapas 3 a 5: três telas ainda medem custo com a régua velha (s358). VIVA, medida.**
  (Numeração própria do redesenho da RÉGUA — não confundir com as Fatias do
  [`PLANO_CUSTOS_TELA_UNICA.md`](docs/PLANO_CUSTOS_TELA_UNICA.md), que são da TELA.)
  Subiram as etapas 1 (custo de conta em regime de caixa), 2 (o parque na Visão Geral),
  3 (o filtro de tipster recortando a assinatura), 4 (custos gerais descendo no P/L),
  5b (o `_c2num` lendo pelo `parseNum`) e a parte da 5 que não depende de decisão:
  - **As três telas antigas saíram do MENU (s358), e o código delas continua lá.** Decisão
    do Feca em 14/09/2026. `Custos de Contas`, `Custos de Tipsters` e `Fornecedores &
    Parceiros` não aparecem mais em nenhuma das duas sidebars, mas as páginas seguem
    alcançáveis por hash direto (`#dash/custos`) — a volta é uma linha. **Remover o código
    é o passo seguinte e não é mecânico:** `_ctTipsters`, `_ctSituacao`, `_ctSugestao` e
    `buildCostState` são lidos pela tela nova, e `renderParceiros` leva junto o eixo
    Tipster que a s360 pôs nele. A régua velha (`custoData × contagem`) dessas três não foi
    consertada de propósito. **Esperar o Feca confirmar que não sentiu falta.**

- **~~Remover o `CUSTO_SEED`~~ (s360). FECHADO (16/09, s369).**
  Saiu do `gestao.js`. A guarda dele era `window.__dono==='Feca' && custoData vazio`, ou
  seja **um único usuário**, e ele passou a ter os 14 pares dele em `custo_store` — medido,
  o fetch enche o `custoData` antes de qualquer fallback, então a remoção foi no-op. Com o
  servidor fora do ar a tela agora mostra R$ 0, que é a verdade daquele instante.
  **A condição que eu tinha escrito aqui ("depois que os 16 donos tiverem guardado") era
  ampla demais** e teria segurado a remoção por meses sem motivo: o seed nunca alcançou
  nenhum outro dono. Ao escrever condição de fechamento, ela tem de ser sobre quem o
  código REALMENTE toca.
  **O que continua aberto é outro item, logo abaixo:** os donos com custo só no navegador.

- **Quatro harnesses de JS recortam função sem o ramo de UMA linha (s369). VIVA, medida.**
  `tests/js/cobranca_tipster.mjs`, `recorrencia_gerais.mjs`, `recorte_custos.mjs` e
  `topo_drawdown.mjs` têm o `recorteFn` só na forma multilinha, que vai até o próximo `}`
  em **coluna zero**. Numa one-liner (`costKey`, `normForn`, `msGet`) ele engole tudo até
  a próxima função multilinha, inclusive declarações de topo de arquivo, e o harness nasce
  com identificador duplicado. **Os quatro passam hoje, e isso é sorte, não correção:** o
  `custo_janela_vida.mjs` também passava, e quebrou no minuto em que o `CUSTO_SEED` saiu
  do `gestao.js` — o `};` dele era a parada acidental do recorte do `costKey`. O conserto
  é o mesmo em todos, três linhas (tentar a one-liner primeiro), mas **mexer em gate verde
  sem falha na mesa é mudança sem prova**; fazer quando um deles quebrar, ou numa passada
  dedicada com a suíte antes e depois.
  **Sintoma para reconhecer isto noutro campo:** um teste que passa por causa de um detalhe
  do código sob teste que ninguém escolheu — aqui, a posição de uma chave de fechamento.

- **Varrer o resto do produto contra a regra "nada local" (s368). VIVA, parcial.**
  A s368 fechou o **custo** (três telas) e a **carteira do Polymarket**. A varredura de
  `localStorage` no produto listou o resto, e ele não foi auditado item a item: `_actKey`
  (`sharpen_activity`), `_histKey` (`sharpen_raiox_hist`) e `dash_tipunit::<dono>`.
  **O corte para julgar cada um é "o usuário digitou isso?"** — se digitou, vai para o
  Postgres escopado por dono; se é conveniência daquele navegador (largura de coluna, aba
  lembrada, painel recolhido, marca d'água de throttle), fica. Os três acima parecem
  histórico/preferência, mas **parecer não é medir**: `dash_tipunit` é escolha do dono e
  hoje não atravessa máquina. Regra e gate em `CLAUDE.md` / `tests/test_nada_local_no_usuario.py`.

- **O `.money` está definido em TRÊS arquivos (s362/s363). VIVA, medida.**
  `app/static/shell.css` (a base canônica, posta aqui pelo bloco de tipster),
  `app/static/dash/assets/css/components.css` e um `<style>` inline no
  `app/static/inicio.html`. As três descrevem o mesmo componente do `UI_REFERENCE §5` e
  hoje **não divergem em nada que apareça na tela** — as duas antigas carregam depois da
  do shell e, com a mesma specificity, continuam vencendo, então nada mudou nas telas que
  já existiam. **O risco é o de sempre: a próxima correção entra numa cópia só.** Unificar
  é tirar o bloco do `components.css` e o `<style>` do `inicio.html` e conferir as duas
  telas renderizadas — mecânico, mas precisa de medição, porque o `components.css` tem
  ajustes de contexto (`.kpi-val .money { width:auto }`) que a base não tem.

- **A Visão Geral tem largura mínima de ~844px e estoura abaixo de ~1100 de janela (s358). VIVA, medida.**
  Medido headless contra o `servidor_demo`, com a página carregada JÁ na largura (não por
  resize): com a janela em 1024 o iframe do dash fica com 760px e **45 elementos** passam
  da borda, a começar pela `.main` (844px) e pela `#page-overview` (798px). Em 1366 não há
  overflow. **Não é da faixa do parque** — ela acompanha a `#page-overview` exatamente como
  o grid de KPIs (mesma largura nas cinco medições). É a mesma família do caso de 1366 da
  s357, que foi resolvido na Extração e no Painel de Contas e **não** na Visão Geral.
  **Sintoma para reconhecer isto:** medir por `setViewport` DEPOIS do render dá número
  errado (a página não reflui), e foi o que quase virou um falso positivo aqui.
- **O `/casas` do `servidor_demo` não devolve o campo `captura` (s347). VIVA, medida.** A rota real passou a devolver `captura` na s345 (`GET /casas`), e o mock em `scripts/demo/servidor_demo.py` ficou com `{"casas": [...]}` só. Consequência: no demo o **selo de captura** e o **aviso antes de processar** nunca acendem sozinhos — todo harness que os exercite tem de alimentar `CASAS_CAPTURA` à mão, e um print de material de venda sai sem o selo sem que nada acuse. É uma linha no mock. **Sintoma para reconhecer isto noutro campo:** o demo serve o front REAL, então campo novo na rota é dívida silenciosa do lado dele.
- **O `motivo` da lixeira carrega o número da sessão FIXO no script (s350). VIVA, medida.**
  `scripts/excluir_historico_fora_do_corte.py` monta o motivo com `s344` literal, então as 477
  linhas da Bolsa de Aposta foram gravadas como *"histórico anterior ao corte da casa (bolsa de
  aposta · 01/01/2026 · s344)"*. Casa e data estão certas; a sessão não. Ninguém perde dado por
  isso, mas o motivo é o que explica a exclusão a quem for restaurar, e ele aponta para a sessão
  errada. **Conserto: tirar a sessão do texto** (a régua e a data já identificam o ato).
- **`var(--text1)` não existe em token nenhum, e tem 4 usos (s341). VIVA, sem defeito visível.**
  `dash/assets/js/app.js` usa `color:var(--text1)` nos títulos dos drills de **tipster**, **casa**
  e **esporte** e no cabeçalho do modal de editar aposta. O token **não está definido** em
  `dash/assets/css/tokens.css`, em `app/static/tokens.css` nem no `pack/`. Hoje isso **não dá
  defeito**: sem valor, a propriedade cai no `color` herdado, e `html, body` já é `--ink`
  (`layout.css:8`) — exatamente a cor certa. É token MORTO, e o problema é que ele **passa em
  qualquer grep de cor** e sobrevive a auditoria: quem trocar a cor do body um dia leva os quatro
  títulos junto, sem aviso. **Conserto: trocar por `var(--ink)` nos 4 pontos** (`grep -n "var(--text1)"
  app/static/dash/assets/js/app.js`). Achado na s341, ao escrever o `shConfirm()` — que **nasceu
  com `--ink`, sem replicar a violação**.
- **`@app.post("/tipsters/sugerir")` está registrado DUAS vezes (s341). VIVA — a 2a é inalcançável.**
  `app/main.py:4094` (`sugerir_tipsters_route`, o matcher por evidência da s289) e `:4236`
  (`sugerir_tipster_route`, que o próprio docstring chama de *"de gaveta/teste"*). O FastAPI casa
  na ordem de registro, então **a primeira vence sempre** e a segunda é código morto que ainda
  carrega um `SugerirTipsterRequest` e uma chamada a `sugerir_tipster`. **Perigo real: quem editar
  a de baixo achando que é a rota em uso não vê efeito nenhum** — e não há erro que denuncie.
  Conserto: apagar a segunda, ou renomeá-la para um path próprio se o teste de gaveta ainda
  servir. Conferir antes se `tests/test_rota_sugerir.py` mira alguma das duas.
- **A Jonbet é a única das três casas do `jb_inject` sem o CORS medido (s340). VIVA.** Betboom
  (`api-32-sp-c7818b61-598`) e Blaze (`api-31-sp-c7818b61-584`) foram medidas no navegador e
  **as duas recusam `credentials:"include"`**. A Jonbet roda no MESMO cluster e MESMO hash da
  Blaze, mas a conta estava deslogada no Chrome do teste. O fallback já a cobre, então isto
  **não é bug aberto, é medição faltando**: quando houver sessão, repetir a mesma chamada com
  e sem `credentials` e anotar em `CASA_JONBET §2.1`. Se as três recusarem, o `include`
  vira tentativa perdida em toda captura e pode simplesmente sair.
- **`credentials:"include"` sem fallback em 12 injects (s340). VIVA, não medida.** A Betboom
  provou que a recusa de credencial pelo CORS **zera o replay inteiro** em vez de degradá-lo,
  e que o sintoma não parece defeito: a captura volta com o punhado que o hook passivo colheu
  da tela. Só `vb_inject` (s303) e `jb_inject` (s340) têm o fallback; seguem sem ele
  `bda_inject`, `bds_inject`, `bf_inject`, `bnc_inject`, `kto_inject`, `nv_inject`,
  `pn_inject`, `pt_inject`, `rg_inject`, `spb_inject`, `stk_inject`, `tv_inject` e
  `x1_inject`. **A política é por TENANT, não por motor**, então nenhuma dessas está provada
  por herança. **Medir antes de mexer** (é uma linha de F12 na casa logada: repetir a chamada
  do replay com e sem `credentials`), e comparar a contagem capturada com o `count`/total que
  a API declara. O conserto, quando for, é o `pedirPagina` do `vb_inject.js:175-204` copiado
  verbatim — aditivo, nunca troca o caminho de quem já funciona.
- **Backfill eSoccer — Feca FEITO (s234); resta o residual dos outros donos, se eles quiserem.** A auditoria da s234 varreu a Bet365 inteira e viu, fora do Feca: **Gabriel** ~14 bilhetes eSoccer como `Futebol` (tipsters próprios `Esoccer`/`LBB`) + **1 linha com grafia `Esoccer` na coluna esporte** (única da base; padroniza para `eSoccer` se mexer); Jonathan/William/LavaPessoal só têm eBasket-like (fora do escopo eSoccer). Método pronto e testado: script da s234 (`Backups/esoccer-backfill-feca-2026-08-02/`) — UPDATE por id auditado + perfil do tipster ganhando `eSoccer` nos `esportes` (senão o filtro duro do matcher mata as sugestões em silêncio, lição s221). `esporte`/`tipster` fora de `_SIG_COLS` → dedup intacta. Decisão do Feca (s234): **não tocar na base de outros donos sem eles pedirem**.
- **Matcher: "feudo empírico" — medido na s221, NÃO implementado.** O `Sugerir tipsters` é 100 % **declarativo**: lê só os perfis (casas · esportes · mercados · dica de stake) e **nunca** o histórico. Por isso as stakes **quebradas** (109,38 · 112,18 · 184,21…) ficam eternamente vazias — nenhum perfil declara quebrada na Bet365, e por stake elas são de todo mundo (M&M 284 · SóChutes 121 · SóTudo 31 · LBB 30). **O sinal que falta está na própria base:** no trio **casa · esporte · categoria**, um tipster domina. Medido na janela de 2.207 bilhetes que a tela **já carrega** (dá para computar no front, sem endpoint novo): `Bet365·Futebol·Gols → LBB 98 %` (226) · `Bet365·Futebol·Escanteios → SóTudo 82 %` (257) · `Bet365·eBasket·Pontos → Ctrl Alt Green 100 %` (219) · `Bet365·Tênis·ML → Robotenis 99 %` (168) · `Superbet·Múltiplos·Múltipla → Arrudex 92 %` (169) · `BETesporte·Futebol·Múltipla → Peixe 100 %`. Regra proposta: tipster **ativo** com ≥ 90 % e ≥ 15 bilhetes no trio leva; senão cai no matcher declarativo de hoje. **Cuidado que o próprio caso do 199 ensina:** o dono de um trio **muda com o tempo** (SóTudo → LBB entre maio e julho), então a janela precisa ser **recente**, não a base inteira — na base inteira `Bet365·Futebol·Gols` cai para 52 % de LBB e o critério não dispara. Fazer só depois de backtest com **holdout temporal** (treina no passado, mede no futuro), nunca in-sample.
- **Excluir conta: o caminho nunca rodou contra Postgres de verdade** (s219). ✅ **VIVA (s261)** — `tests/test_repository_db.py` tem 17 testes DB-real e **nenhum** toca `excluir_parceiro`. Os 7 casos de `test_excluir_parceiro.py` usam conn simulado, como o resto da suíte. Três coisas ficaram sem prova real: o `DELETE ... RETURNING to_jsonb(b.*)`, o cast `::jsonb` do snapshot no INSERT da lixeira, e o corpo do `DELETE` via HTTP. **Teste barato, fazer antes de excluir qualquer conta com histórico:** criar conta descartável, capturar 1 ou 2 bilhetes, excluir pelo modal, e rodar `python scripts/restaurar_conta_lixeira.py` para ver se a linha aparece com a contagem certa. Depois `--aplicar` num id e conferir se as apostas voltam. A forma travada seria um caso em `tests/test_repository_db.py` (roda no CI com `TEST_DATABASE_URL`, nunca em prod).
- **Betfast: rodar a captura pela EXTENSÃO** (s211). A API já foi validada ao vivo (varredura do teto: 32 de 32, ver acima), mas o robô em si nunca rodou: recarregar a extensão, **Ctrl+Shift+R** na aba, capturar e conferir contagem/datas/odds/código no dashboard. **O gatilho do teto continua sem exercício ao vivo** — a conta que loga no navegador tem 32 bilhetes e não chega nas 50; para ver o toast *"a captura foi além do teto"* seria preciso rodar na conta `fecanario`.
- ~~**Pinnacle sem fixture no harness** (s201)~~ **FEITO na s263** — `fixtures/pinnacle.settled.json` (6 bilhetes reais, inclusive uma múltipla de 2 pernas e a anulada) + `fixtures/pinnacle.open.json` + `casos/pinnacle.mjs` travam a ordem do replay, o freio por lista, o de-para posicional e o `CANCELLED → V`. **O que a fixture ainda NÃO cobre está escrito no cabeçalho do caso:** as duas ABERTAS são **derivadas** de linhas reais (a conta usada não tinha nenhuma em aberto no dia — a própria Pinnacle respondeu lista vazia nas três variantes de corpo testadas), `PUSHED`/`VOID`/`REFUND` seguem sem amostra, HW/HL também, e o campo 45 (categoria) é null nas 8 linhas. **A divergência "exibida × Retorno ÷ Stake" continua sem medição:** o payload traz P/L, não retorno, e o caso confere a odd exibida contra o JSON — não resolve a pergunta do §11.
- ~~**bet365 sem caso no harness** (s202)~~ **FEITO na s244** — `casos/bet365.mjs` trava a guarda `b3Emissivel`, o merge summary+confirmation, o corte do bloco KYC, a odd fracionária e o buraco da data. Harness passou de 7 para 8 casos (154 bilhetes).
- **Bet365 — data em bet builder de MESMO JOGO: DECISÃO DO FECA, medido e não corrigido** (s244). O `confirmation` desse tipo de bilhete vem com `TP=00010101000000` (sem kickoff) → `_dataFimB3` devolve vazio → o bloco sai **sem linha de data mesmo com o detalhe OK** → o backend cai na data de referência (= hoje). Provado por execução contra a fixture real, não deduzido. **O dado existe e está sem uso:** `da` (do confirmation, `DA=20260722233620`) e `tp` (do summary), ambos data de **colocação**. Usá-los contraria `CASA_BET365 §4`, que decide *"colocação nunca"* (cadeia `evento → informada → Brasília-hoje`) — logo é **mudança de regra**, não conserto de bug, e precisa da sua aprovação + atualização do §4 na mesma sessão. **CONFIRMADO na base, no fim da própria s244** (a 1ª medição tinha dado inconclusiva: 41,5% dos multi-seleção contra 24,1% dos simples, com captura diária confundindo o sinal — aquele número foi **descartado**, não use). O marcador `' // '` era grosseiro: mistura múltipla **entre jogos**, que tem kickoff, com bet builder de **mesmo jogo**, que não tem. Marcador exato: **2+ trechos e todos os confrontos `[A v B]` IGUAIS**. Com **controle dentro do mesmo lote** de captura (elimina o confundidor), `data == dia da captura`: **mesmo jogo 14/27 = 51,9%** · entre jogos 16/71 = 22,5% · simples 58/420 = 13,8%. O caso sem explicação inocente: no lote de 04/08 18:53:31, **0 de 20** simples eram do dia da captura e **2 de 2** bet builders de mesmo jogo eram. **Escala: pequena** — 34 bilhetes dessa classe na Bet365 do Feca desde 01/07, ~18 com data suspeita; hoje foram **6** (Internacional×Corinthians, Palmeiras×Fortaleza, Athletico-PR×Vitória, Juventude×Atlético-MG, Sonego×Griekspoor, Yu Chen Han×A Yeon Yoo). Dos 218 bilhetes Bet365 que entraram hoje, 84 têm data de hoje e **só esses 6** são da classe defeituosa; os outros 78 derivam do kickoff real. **O Feca viu o sintoma e o reportou** ("apostas de dias anteriores aparecendo como de hoje"), foi medido, ele leu o resultado e **decidiu não corrigir agora**. **Enquadramento para a decisão, quando ela vier:** a regra atual não escolhe entre colocação e data do evento — escolhe entre **colocação** (data do bilhete, erra por horas) e **o dia em que a captura rodou** (data da máquina, erra por semanas no modo Período). Proposta: cadeia `kickoff das pernas → colocação → data informada`, aplicando colocação **só** quando a API não dá kickoff, com o `CASA_BET365 §4` atualizado na mesma mudança. `casos/bet365.mjs` trava o estado atual **de propósito**: mexer nisso falha o gate e obriga a decisão consciente.
- ~~**Limpeza dos 139 da `marloncezar01`**~~ **APLICADA pelo Feca na s244** (o classificador barra escrita destrutiva em prod, então ele rodou via `!`). Verificado por fora, não pela saída do script: snapshot `removidos-Feca-20260804T194239Z.json` com **139 linhas de 22 colunas**, todas sem código e todas do parceiro certo, somando **exatos R$ 3.721,45** — o mesmo valor medido antes do DELETE. Base: **4447 → 4308** · sem-código **3586 → 3447** · `data = hoje` **168 → 29** (os 29 legítimos, que têm código) · lote do dia **206 → 67**, com código, data correta e confronto na descrição. Todos os deltas = 139.
- **Jonathan: 10 bilhetes Bet365 sem código em 04/08 — SUSPEITO, não confirmado** (s244). Mesma casa e mesmo dia do defeito do Feca, conta `edy-luc@hotmail.com [Gustavo]`, 10 de 10 sem código. **Não dá para separar robô de print pelo dado**: a coluna `origem` é `extracao` nos dois caminhos. Se for o mesmo defeito, o mesmo script limpa (trocando `--dono`/`--parceiro`); antes disso, perguntar ao Jonathan se ele capturou por print. **Não mexer na base de outro dono sem ele pedir** (mesma decisão da s234).
- ~~**`renomear_parceiro` não recalcula a assinatura** (s198)~~ **VENCIDA — feito em `50e68ee` (26/07)**, achado na varredura da s261. A função recalcula via `_assinatura_pos_edicao` com escalada de `_counter`, dentro da mesma transação (`repository.py:2439-2448`), e tem 4 testes em `tests/test_renomear_parceiro_assinatura.py`. O `CLAUDE.md` já a listava sob *"Quem já faz certo"* — **o §5 é que ficou para trás por duas semanas**, e eu quase gastei uma sessão "consertando" o que estava pronto.
- **41 apostas com odd truncada em reticências** (`2.50001664442...`): 22 Bet365, 6 Novibet, 6 Bolsa, 4 Betfair, 3 Esportiva Bet. A instrução proíbe reticências e uma odd assim não converte para número — mexe em P/L, não é cosmético. **NÃO-MEDIDA desde então (s261): a contagem é a do dia em que foi escrita e só o banco diz se ainda são 41** — `SELECT casa, count(*) FROM bilhetes WHERE odd LIKE '%...%' GROUP BY casa`.
- **165 bilhetes sem odd no sistema — MEDIDO na s262, não é defeito, não corrigir às cegas.** 149 são `origem='import'` (a planilha de origem trazia `0,00` na coluna Odd das perdidas; o import copia verbatim) e a esmagadora maioria é `L`, onde a odd não entra no P/L. Por dono: Feca 144 · LavaPessoal 8 · Lava 6 · ViniciusOliveira 4 · Jonathan 3. **A única classe que machuca é `W`/`HW`,** onde P/L vira não-calculável, e são **2**: `#18205` (Feca, KTO, 16/04, stake 331,57) e uma do LavaPessoal — as duas já em `extraction_state='aberta'` desde o backfill da s259. Backfill da odd das antigas **não é viável**: a Bet365 não mostra mais bilhete de abril/maio. Se for mexer, mexer só nas 2 de `W`.
- **`/uso/tokens` mostra um "custo por item" errado por ~10× (s295 §5.2, reconferido na s332 e ainda de pé).** `n_itens` é `len(base_content)` (`app/main.py:3069`), o número de **imagens/blocos de texto do lote**, não de bilhetes. A tela acusa US$ 0,14–0,22 por "item" enquanto o custo real por bilhete é US$ 0,017. **Quem olhar aquela tela para decidir preço decide errado.** Conserto: renomear a coluna para o que ela é (`blocos`), ou passar a contagem real de linhas do TSV para o `registrar_uso`. Enquanto não for feito, o número confiável sai do join `uso_tokens × bilhetes` por (dono, casa, dia), que é como o §7 do estudo mediu.
- **Dois "Banca total" na mesma tela do Painel de Contas, e eles divergem (achado medindo na s333, NÃO corrigido).** O KPI `Banca total` imprime `totais.banca` (soma de TODA conta com caixa ligada) e a faixa `BANCA TOTAL` dentro da Concentração imprime a soma das **casas com `banca > 0`**. Casa cujo total ficou zero ou negativo entra num e não no outro: na base de demonstração deu **R$ 98.264,58 contra R$ 101.245,83**, lado a lado. É a família de *"os dois números certos que pareciam defeito"* — os dois estão certos pela conta e a tela não diz que a régua é outra. Veio da s331c, quando a faixa entrou na Concentração para servir de denominador dos `% da banca`. **Conserto de uma linha, e a decisão é sua:** ou a faixa passa a imprimir `totais.banca` (e aí os `%` da lista deixam de somar 100), ou ela ganha o recorte no rótulo (`banca das casas com caixa`). Medir na base real antes: `select casa, sum(banca) ... having sum(banca) <= 0` diz quantas casas caem no vão.
- **Remedir o custo em 30 dias (a partir de 08/10/2026).** A janela do §7 tem 15 dias e é volátil: a semana de 31/08 custou US$ 128,22 (ritmo de US$ 550/mês) e a de 24/08 custou US$ 54,88 (ritmo de US$ 235/mês). Os scripts de medição da s332 não foram versionados (são read-only, rodaram do scratchpad); o método está descrito no §7 e se refaz em minutos.
- **Infra do Railway continua não medida** (estudo §5.3): app + Postgres + `sharpen-bot`. É custo fixo, dilui com escala, mas define o piso do tier de entrada. Medir antes de publicar preço.
- Preencher pendências das casas existentes assim que amostras reais chegarem (ver lista acima).
- **Solto (cosmético): favicon da KTO aponta para `kto.com`; o domínio real é `kto.bet.br`. ✅ VIVA (s261) — e são QUATRO arquivos, cinco ocorrências, não os "3 mapas" que esta linha dizia:** `extensor/popup.js:16` · `app/static/index.html:2432` · `app/static/dash/assets/js/data.js:52` **e** `:107` (o mesmo arquivo grafa duas vezes, uma na URL do serviço de favicon e outra no mapa de domínio) · `app/static/inicio.html:297`. É a mesma armadilha da memória *"Favicons: 3 mapas"* — o contador estava desatualizado, então **corrigir por `grep` de `kto.com`, nunca pela lista**.
- **Tela "Em Aberto" fora do material de venda** (s215): `scripts/demo/capturar.mjs` não captura a tela nova — o servidor de demonstração já a serve, falta só decidir se ela entra no showcase (e a numeração dos arquivos existentes muda). **Decisão do Feca: entra, mas só depois de a tela estar finalizada.**
- **Material de venda: 4 correções abertas nas capturas** (s214). O pipeline funciona (`scripts/demo/`: perfil → base fictícia → servidor → `capturar.mjs`) e as 8 telas saíram, mas quatro coisas travam o uso na landing. **(1) Contas irreais: o mock devolve 1.830 contas, o real são 102** — `servidor_demo.py:_parceiros()` deriva conta de cada par (parceiro, casa) visto no feed, então cada pessoa nasce com ~18 contas. **E a tela repete essas 1.830 embaixo de cada uma das 29 casas, somando 53.070** — essa segunda multiplicação foi medida, não diagnosticada; conferir se é forma do payload antes de mexer no front. **(2) `Diagnóstico de Risco` sai em "calculando…"**: é Monte Carlo de 10.000 simulações sobre 24 mil apostas e o screenshot dispara antes de terminar — esperar o cálculo, não o relógio. É o painel que sustenta o argumento estatístico da página. **(3) Custo de contas e de tipsters em R$ 0**, então o "P/L Líquido" fica idêntico ao bruto e a tela perde justamente o recurso que diferencia — popular `/custos/store` no mock. **(4) `Nível de Solidez: Baixa`**, com MDD 90,88% e Recovery Factor 0,94×. É coerente com odd média 7,7, mas é a nossa própria régua reprovando a operação da demonstração. Subir o edge de 4,5% para ~8% leva o ROI a ~4% e a folga para faixa saudável, sem sair do plausível.
- **Landing do usuário final: reescrita aprovada, não feita** (s214). O Feca pediu duas frentes: **tirar detalhe de arquitetura** e **entrar com print real**. Sai da página a seção "Integramos o motor" (Kambi/BetConstruct/Altenar), a aba "API do motor" do hero (`Koef`, `WinAmount`), os pesos e cortes da Solidez, "27 categorias fechadas", os "94,5% de acerto de categoria" e a faixa de números do hero. Fica o que é confiança e não mecanismo: não pedimos senha, a extensão não aposta nem move saldo, e o bloco "o que o Sharpen não é". **A ordem importa: print primeiro, texto depois** — hoje a página se defende explicando o mecanismo porque não mostra nada. Fonte em `docs/marketing/landing-usuario-final.html`.
- **Em Aberto: relato do Gabriel SEM confirmação** (s215, aberto): funciona para o Feca (57 abertas, R$ 13.325, conferido na sessão logada em `www.sharpen.bet`), mas o Gabriel disse que não. **Hipótese principal: casca velha ainda gravada no navegador dele** — o `no-cache` só vale a partir da próxima ida ao servidor, não desfaz cache já gravado; `Ctrl+Shift+R` uma vez resolve (F5 normal pode não recarregar o iframe do dashboard). **Antes de mexer na tela, distinguir pelo que ele vê:** cards com título e corpo vazio, sem nenhum KPI = ainda é cache; os 4 KPIs em `R$ 0` / "nada em aberto" = não é bug, a base dele não tem aposta aberta (conferir de quem é a base pelo filtro "Operador"). O jeito de medir é ler quais scripts o navegador dele carregou (`[...frame.contentDocument.scripts].map(s=>s.src)`) — versão antiga ou tag ausente = cache.
- **Frente worldwide (nova, plano aprovado):** construir a Fase 1 do [`docs/PLANO_EXTRACAO_WORLDWIDE.md`](docs/PLANO_EXTRACAO_WORLDWIDE.md) (confidence da IA + guardrail de enum) quando o Feca quiser. Fase 0 já validada (zero-shot 94,5% de acerto de categoria). Meta: extração universal + cache aprendido → "+adicionar conta" em autosserviço.

---

### 4.1 `AUDITORIA_2026` — os achados que continuam abertos

> Origem: [`docs/AUDITORIA_2026.md`](docs/arquivo/2026-07-10_AUDITORIA_2026.md) (vai para
> `docs/arquivo/2026-07-10_AUDITORIA_2026.md` no Lote D desta faxina). **O número original
> foi preservado** — `#32` aqui é o `#32` de lá, para o rastro não se perder.
>
> Aquele documento se declarava "único e vivo" e não era reconciliado desde **10/07 (s122)**.
> Cinco achados que ele mostrava como abertos **já estavam fechados** — a lista de "não
> reabrir" está logo abaixo.

| # | Achado | Estado medido em 06/09 |
|---|---|---|
| **#32** | Polymarket mistura `entry_odd` / `realized_odd` | **VIVA** — `_calc_odd` (`app/polymarket.py:894`) devolve um número só, e o comentário da `:987` admite "odd de entrada, **ou** a efetiva na liquidação". Maior risco quant aberto |
| **#44** | Observabilidade zero (sem `request_id`, sem log estruturado) | **VIVA** — zero ocorrências de `request_id` em `app/*.py`. Depurar produção é às cegas |
| **#16** | `SELECT *` em rotas | **VIVA e PIOROU** — eram 2, hoje são **6** em `app/repository.py` |
| **#10** | `scripts/import_lava.py` com caminho pessoal | **VIVA** — a `:23` ainda tem `CSV_PATH = r'C:\Users\Fernando\...'`. Script one-off |
| **#37** | `alert`/`confirm` em fluxo crítico | **VIVA** — 5 ocorrências de `confirm(` em `app/static/index.html` |
| #1 | Rotação da senha do Postgres | HUMANA — ver §1.1 |
| #8 | Dashboard abre sem login (os dados dão 401, a casca ainda monta) | NÃO-MEDIDA desde 07/07 |
| #11 | Backend monolítico (`main.py`) | Manutenibilidade, zero risco de runtime. Aceito por ora |
| #12 | Frontend monolítico (`index.html`) | Dívida do `PLANO_CASCA_UNIFICADA` |
| #13 / #25 | Dinheiro/odd/data como TEXT, cálculo em `float` | **Adiado por desenho** — `ADR-001`, com gate. Erro medido << 1 centavo |
| #14 | Schema inline no boot | `ADR-001` Fase 0 |
| #17 | Dashboard carrega a base inteira | `ADR-002` Fase 1 (gzip) feita; Fase 2 condicional |
| #18 | IA sem quota/fila global | Semáforo(4) por request; teto global ausente. Aceito para poucos operadores |
| #19 | Cache warmer por instância | Não endereçado |
| #20 | Paginação por offset | Não endereçado (baixo) |
| #28 | Odd média sem definição de void | Não documentado nem testado explicitamente |
| #34 | Handlers inline no HTML | É por isso que a CSP mantém `'unsafe-inline'` |
| #35 | Cores literais | `check-tokens` verde; drift residual segue |
| #38 | Mensagens de erro genéricas | Não endereçado |
| #39 | Acessibilidade | Não endereçado |
| #46 | Modelos Anthropic hardcoded | Decisão humana consciente (`config.py`) |
| #47 | RPCs públicos da Polymarket | Não endereçado |
| #48 | Mojibake / encoding | Não tratado sistematicamente |
| #49 | Multi-tenancy só lógica (sem RBAC/billing formal) | Isolamento por `dono` consistente. Over-engineering para hoje |
| #50 | Sem estratégia formal de beta/release (SLO, rollback) | O CI dá o guardrail |

> O **#24** ("modo ver como confunde") saiu da lista: o achado era **invertido** — o
> comportamento é proteção deliberada, da sessão 82.

#### NÃO REABRIR — fechados que o documento antigo mostrava como abertos

Verificados por `grep` em **06/09/2026**. Estão aqui para ninguém gastar sessão neles:

| # | Dizia | Está |
|---|---|---|
| #4 | rate limit confia em `X-Forwarded-For` spoofável | **fechado** — `app/main.py:1941-1946`, 1 hop confiável do Railway |
| #6 | `SESSION_SECRET` efêmero, só avisa | **fechado** — `app/auth.py:38-49`; em produção o app **não sobe** sem a env |
| #15 | falta índice em `criado_em`/`codigo_bilhete` | **fechado** — `idx_bilhetes_dono_criado` e `idx_bilhetes_dono_codigo` (`app/database.py:178-181`) |
| #22 | delete em massa sem limite | **fechado por outro caminho** — `lixeira_contas` (`app/database.py:362`) + confirmação reconferida no servidor |
| #36 | Google Fonts externo | **fechado** — zero `fonts.googleapis` em `app/static/`; `fonts.css` + 4 `.woff2` self-hosted |

---

### 4.2 `AUDITORIA TURBO 19/07` — os que sobraram vivos

> Origem: [`docs/AUDITORIA_TURBO_2026-07-19.md`](docs/arquivo/2026-07-19_AUDITORIA_TURBO.md) (vai
> para `docs/arquivo/` no Lote D). Dos 25 achados, **19 fecharam** — o tracker interno do
> próprio documento registra as ondas das sessões 158 e 160, e conferi os principais no
> código hoje (`custo_tipster JSONB` em `database.py:334`, índices, `.dockerignore`,
> `test_auth.py`, autodiagnóstico das casas-robô, HW=½ no backend, ` // ` como separador
> único). O `#14` (`domain.py`) foi **morto por decisão** na s160: premissa obsoleta.

| # | Achado | Estado medido em 06/09 |
|---|---|---|
| ~~#6~~ | ~~Tooltip do gráfico de Esportes vaza HTML cru~~ | **FECHADO (07/09)** — `charts/performance.js:156` usa `_txtPL(e[1].l)`, o formatador de texto puro que a recomendação pedia. Eu o tinha deixado como "a confirmar"; a reconciliação achou o `grep` certo. Ver [`docs/RECONCILIACAO_TURBO_20-07.md`](docs/RECONCILIACAO_TURBO_20-07.md) #85 |
| **#15/#16** | Solidez | **ABERTO** — ver §3.1 (revertido, precisa de redesenho) |
| **#18** | Backtest do matcher sem split temporal | **ABERTO** — a regra "assinatura tem ERA" já está no `CLAUDE.md`; o **holdout temporal** nunca foi construído. Roteado à frente de tipster |
| **#21** | `golden_set/bilhetes/` vazio | **VIVA** — ver §1.2 |
| #22 / #23 | Docs de consolidação defasados; itens resolvidos listados como abertos | **EM ANDAMENTO — é esta faxina.** Fecha ao fim do Lote E |
| #24 | Link quebrado no `HISTORICO` | **VIVA** — `docs/HISTORICO.md` linka `docs/HISTORICO.md` (resolve para `docs/docs/…`). Conserto de 1 linha, Lote D. Já pego pelo `tools/check_docs.py` |
| #25 | `Backups/` sem política de retenção | **VIVA e pior** — 551 pastas, 128 MB, **165 cópias** de `STATUS.md`/`HISTORICO.md` (21,2 MB). Lote A |

---

### 4.3 `AUDITORIA TURBO 20/07` — os 17 ALTOS, **remedidos hoje**

> Origem: [`docs/AUDITORIA_TURBO_2026-07-20.md`](docs/arquivo/2026-07-20_AUDITORIA_TURBO_PROFUNDA.md) (vai
> para `docs/arquivo/` no Lote D). 219 agentes, 104 achados brutos, **95 confirmados** após
> verificação adversarial (9 refutados) — e **nenhum tracker**.
>
> **Estes 17 não foram copiados: foram remedidos contra o código em 06/09/2026.** Copiar o
> estado declarado é exatamente o que produziu a `AUDITORIA_2026` mostrando 5 achados
> fechados como abertos.

**5 fecharam sozinhos desde 20/07** — não reabrir:

| # | Dizia | Está |
|---|---|---|
| C2 | XSS refletido em `/extensao?v=` | **fechado** — `app/static/extensao.html:143` documenta o escape |
| C3 | Offboarding via env não revoga sessão (token vive 30 dias) | **fechado** — `ler_token` (`app/auth.py`) ganhou gate de status a cada request (revoga em ≤60s) **e** gate de impressão de senha (s275) |
| D3 | Monte Carlo síncrono trava o browser | **fechado** — Web Worker em `charts/gestao.js:535` **e** `charts/performance.js:1080` |
| B4 | P/L Líquido mistura custo de tipster da vida inteira com contas filtradas | **fechado na s322** — `charts/overview.js:14-26` soma só os meses do período, e o comentário cita o achado Turbo por nome |
| D1 | Casca zero-responsiva (0 `@media`) | **parcial** — `app/static/app.html` tem 4 `@media` hoje; `dash/assets/css/layout.css` segue com **0**. Continua aberto para o Dashboard |

**12 seguem abertos:**

| # | Achado | Estado medido em 06/09 | Sev |
|---|---|---|---|
| **Compl. #1** | `apps_script/Code_LavaFatuch.gs` — `doGet` **público, sem autenticação** | **VIVA** — `doGet(e)` na linha 95, nenhum token ou segredo no arquivo. É a fronteira que alimenta o `app/planilha_viva.py`: a base financeira **ao vivo** do Fatuch. Qualquer um com a URL lê | **o mais urgente** |
| **A1** | `bcrypt` síncrono no `POST /login` congela o event loop (1 worker) | **VIVA** — `resultado_login` é chamado direto em `app/main.py:1962`, **fora** de `asyncio.to_thread`. O `/signup` e a troca de senha **já** usam `to_thread` (`:2149`, `:2584`), então o caminho da correção já existe no próprio arquivo | alto |
| **A2** | `/extensao/download` re-zipa a pasta inteira, síncrono, público, sem cache | **VIVA** — `extensao_download` (`app/main.py:1908`) sem cache por versão | alto |
| **A3** | `/dashboard/data` serializa a base + `gzip` síncrono no loop | **VIVA** — `app/main.py:3399-3403` comprime dentro do handler | alto |
| **A4** | Upload multipart parseado ANTES da auth | **PARCIAL** — há `413` por imagem (12 MB), por PDF (25 MB) e por total (60 MB) em `app/main.py:2837-2973`, mas **depois** do parse. Falta o limite de corpo no middleware ASGI | alto |
| **A5** | Sem teto de **bytes** agregado nas capturas | **VIVA** — `app/captura.py` só tem teto de **contagem** (`MAX_CAPTURAS = 60`, `MAX_SESSOES = 300`). Sessão abandonada retém ~960 MB; num container de 1 GB, 1 sessão = OOM | alto |
| **B1** | Chunker do modo cego fragmenta 1 bilhete via `split('\n\n')` | **VIVA, com atenuante** — `app/main.py:892` segue no `else`, mas ele já marca `por_bilhete = False`, então não promete fronteira que não tem. O risco de stake/odd corrompidos em casa NOVA continua | alto |
| **B2** | Import de XLS múltiplo: a UI mostra N cards, o backend processa só o primeiro | **VIVA** — `app/static/index.html:5324` manda `xlsFiles[0]`. Arrastar 3 planilhas evapora 2, sem card, alerta ou log. O onboarding depende disso | alto |
| **B3** | Dois goldens ensinam o separador `' + '` PROIBIDO | **A CONFIRMAR** — `casas/CASA_VITORIABET.md` e `casas/CASA_BETNACIONAL.md` têm ocorrências de ` + `, mas o `grep` não separa exemplo de prosa. **`casas/` está fora do escopo desta faxina** — medir e corrigir é sessão própria | alto |
| **C1** | XSS armazenado via nome de casa (modo cego), em 6 sinks | **A CONFIRMAR** — precisa rastrear os sinks um a um. O nome de casa entra **verbatim** por regra (`casa_canonica`), então o escape tem de estar na renderização | alto |
| **D2** | Pareamento + rate-limit em memória de processo | **VIVA** — `_SESSOES` é um `dict` de processo (`app/captura.py:201`). Subir para 2+ réplicas no Railway mata o handshake da captura e multiplica o orçamento de brute-force | alto |
| **D4** | Feed `SELECT *` sem `LIMIT` + P/L em Python por request | **VIVA** — `app/repository.py:1774`, `SELECT * FROM bilhetes WHERE dono = $1 ORDER BY criado_em` sem teto. É a raiz do A3 | alto |

### 4.4 O que sobrou da Auditoria Turbo — reconciliado em 07/09

> Feito: [`docs/RECONCILIACAO_TURBO_20-07.md`](docs/RECONCILIACAO_TURBO_20-07.md).

**Os 78 do mergulho de 20/07 não existem por escrito.** O documento enumera 16 itens
(`A1-A5`, `B1-B4`, `C1-C3`, `D1-D4`) e reporta "36 médios + 34 baixos + 8 info" **só como
contagem** no sumário. Não há `findings.json` do dia 20 — o único é o de 19/07. E o rodapé
do próprio documento diz por quê: **"Deliverables uncommitted."**

Em vez deles foi reconciliado o corpus que **existe**: os **139 achados enumerados** do
`findings.json` de 19/07, com arquivo, linha, evidência e recomendação — dos quais o
relatório daquele dia só promoveu 25 para a tabela de prioridades.

**Placar: 40 fechados · 68 abertos · 20 a confirmar na tela · 8 parciais · 3 que não eram
achado.** Cada um remedido contra o código de 07/09, nunca copiado.

**O que ficou como trabalho, em ordem de impacto:**

1. **`#129` — a coluna `Odd` guarda DUAS grandezas e nenhum MASTER as nomeia.**
   `MASTER_PIPELINE:114` diz `L ou V → ODDS TOTAIS do bilhete`; `MASTER_RESULTADO §5.1.1`
   manda *"preservar a odd estrutural original… não remover automaticamente seleções
   anuladas"*. Em múltipla com perna anulada os dois dão números diferentes.

   **Não é dinheiro — é consistência de coluna.** `calcular_pl` (`app/repository.py`) só lê
   a odd em `W` e `HW`; o comentário é explícito: *"Para L/V/HL a odd é irrelevante ao
   P/L"*. `L → 0.0`, `V → stake`. E a Caixa Inteligente prende **stake**, não retorno
   potencial, então odd de aberta também não toca caixa. O que sai errado é a **leitura**:
   em `W` a coluna guarda a odd **liquidada** (`Retorno ÷ Stake`, imposta pelo gate
   determinístico da s321), e em `L`/`V`/aberta ela pode guardar a **contratada**. Duas
   grandezas na mesma coluna, sem rótulo — e é isso que envenena odd média, odd média de
   sistema (`MASTER_RESULTADO §7.3`) e qualquer comparação de odd entre bilhetes.

   **O risco de dedup foi MEDIDO e deu ZERO** (07/09, só `SELECT`). A odd entra na
   `_assinatura` via `_norm_odd`, então duas leituras da mesma múltipla sem código
   gerariam assinaturas distintas e **duplicariam** — a mecânica do `14` × `14,00` da s327.
   Procurei: múltiplas sem código, agrupadas pela chave real da assinatura
   (`casa|parceiro|data|aposta|descricao|stake`), com odd divergente de valor.
   **192 grupos / 387 linhas, e os 192 são `origem='import'` — ZERO de `extracao`**,
   apesar de haver **528** múltiplas sem código vindas de extração na base. A superfície
   existe e nunca foi exercida. Com código: 19 grupos, **0** com o mesmo `codigo_bilhete`
   (são bilhetes distintos — o código está protegendo).

   Os 192 do import não são este defeito: o importador copia a odd da coluna da planilha
   verbatim, sem passar pelos MASTERs.

   **Portanto: dívida de DOCUMENTAÇÃO, não incidente.** Mexe em `global/`, que está fora
   do escopo da faxina. A decisão de regra pode esperar — e ela é sobre **nomear as duas
   grandezas**, não sobre escolher entre dois textos.

   > População em risco, para dimensionar quando a sessão acontecer: **23.398 múltiplas
   > `L`/`V` (20,19 % da base)** — Bet365 10.163 · Betano 4.950 · Superbet 3.719. A fatia
   > com perna anulada de fato **não é medível**: `bilhetes` não guarda perna, e só 3
   > linhas em toda a base trazem a palavra na descrição. O único percentual real é o da
   > `CASA_1XBET`: **9 em 66 perdidos (13,6 %)**.
   ### As casas NÃO discordam entre si — elas descrevem casas diferentes

   Eu tinha reportado que quatro arquivos de casa "legislaram sozinhos e discordam". **Está
   errado, e a correção muda o desenho da solução.** Relendo os quatro, cada um descreve o
   comportamento **daquela casa**, e os quatro comportamentos são genuinamente distintos:

   | Casa | O que a casa faz com a odd quando há perna anulada | Onde |
   |---|---|---|
   | **Pitaco** | **Recalcula** e publica a vigente; a original só aparece **quando mudou** — dois campos, um deles condicional | `CASA_PITACO §…` (`.1.3` odd vigente, `.1.4` odd original) |
   | **Novibet** · **Betfast/Tivo** | **Expõem as duas, sempre**, em campos separados | `placedPrice.value` × `finalPrice.value` · `Koef` × `WinKoef` |
   | **1xBet** | **Recalcula só em `W`**; em `L` o `Coef` fica **pré-anulação** (9 de 9 perdidos) | `CASA_1XBET §5` |
   | **Betano** | **Não expõe odd total** no texto resolvido — só as odds por seleção | `CASA_BETANO:192-196` |

   As "escolhas divergentes" que eu li como conflito são, na verdade, **cada arquivo
   traduzindo a sua casa** — que é exatamente o invariante #2 (*a casa traduz, não redefine*)
   funcionando. A `CASA_BETFAST` manda ficar com o `Koef` cheio em `L` porque é o único
   número que a casa dá ali; a `CASA_BET365` colapsa a perna para `1,00` porque a Bet365 não
   dá odd combinada resolvida. Não há discordância a arbitrar.

   **O conflito real é outro, e é global:** `PIPELINE` e `RESULTADO` falam de **UMA** odd, e
   existem **DUAS** grandezas — a **contratada** (no momento da aposta) e a **liquidada** (o
   que a casa de fato usou para pagar). Nenhum dos seis MASTERs nomeia essa distinção, então
   cada casa foi obrigada a inventar a sua no `§5`. A saída não é escolher entre
   `PIPELINE §3.1` e `RESULTADO §5.1.1` — é **nomear as duas grandezas no global** e dizer
   qual vai para a coluna `Odd` em cada resultado. Aí os quatro arquivos de casa deixam de
   ser exceções e viram o que deveriam ser: o mapa de qual campo da casa alimenta qual
   grandeza.

2. **`#114` — o `bf_inject` dispara até 400 requisições autenticadas** na Betfair
   (`bf_inject.js:176`), sem backoff. É o único inject que **cria** tráfego em vez de só ler.
3. **`#116` — `postMessage` sem validação de origem** no `content.js`, que roda em `*://*/*`.
4. Os outros 65 abertos e os 20 de tela estão listados um a um no documento.

**Ainda sem endereço: as 31 lacunas de completude** do mergulho de 20/07 — as superfícies
que ninguém nunca auditou. Seguem em prosa, sem id. As duas mais quentes (os 4 injects que
viram P/L e os `import_*.py` que fazem `DELETE FROM bilhetes` contra o `DATABASE_URL` de
produção sem dry-run) **não** foram cobertas: auditá-las é leitura de código novo, não
reconciliação. É a próxima sessão desta frente.

---

### 4.6 A tela de Custos abre VAZIA quando se chega por link direto ou F5 (s377). VIVA, medida.

Medido em **produção**, na conta de demonstração `/realtrial`, em 20/09, com puppeteer.

| Como se chega em Custos | `#c2Body` |
|---|---|
| Clicando no item **Custos** do menu | **10.622** caracteres (pinta certo) |
| Abrindo `…/app#dash/custos_v2` direto, ou dando **F5** em cima da tela | **0** (só o cabeçalho e os filtros) |

**Não é falta de dado e não é erro de JS.** As três rotas respondem 200 e com conteúdo
(`/custos/store` 1.700 bytes, `/custos/conta` 8 chaves, `/parceiros` 10 KB); no frame do
dash, `ctData` tem 50 chaves, `cgData` 5, `custoData` 8 e `DADOS` 48.546. Não há
`onerror` nem `unhandledrejection` em frame nenhum, e as quatro cargas do roteador
(`contasLoad`, `ctLoad`, `tipstersCadastroLoad`, `precosFornLoad`) **resolvem** quando
chamadas à mão. Chamar `renderCustos2()` no console pinta a tela inteira na hora.

**Mexer num filtro NÃO conserta** — então não é a família do "custo chega depois do 1º
render" (o `_ctRepintou`, `CLAUDE.md`), em que a tela abre com `R$ 0` e se corrige ao
tocar num controle. Aqui ela nunca pinta.

**Hipótese, não confirmada:** `renderCustos2` começa com `if (!host) return`, onde `host`
é `#c2Body` (`charts/custos2.js:598`). No deep link o `.then()` da linha
`dash/assets/js/app.js:666` provavelmente roda antes de o HTML da página existir: a função
é chamada uma vez, cai no `return`, e **ninguém a chama de novo**. Pelo menu o DOM já está
montado, e por isso funciona. Confirmar é barato: logar `!!document.getElementById('c2Body')`
na entrada dela nos dois caminhos.

**Por que importa agora:** é a única tela do dash em que isso foi visto (Visão Geral,
Tipsters e Contas abrem certo por deep link), e F5 em cima da própria tela é o caminho
mais comum de todos. Na demonstração pública, o visitante que recarrega em Custos vê
uma página em branco sem erro nenhum.

> Achado pela Equipe 2 enquanto reconhecia as telas para o vídeo
> (`scripts/demo/recon_realtrial.mjs`). **A correção é da Equipe 1** — é `app/**`.

### 4.5 A aba Contas rola 18px na horizontal a 1366, com o drill aberto (s373). VIVA, medida.

Sintoma: em 1366 de largura, abrir o drill de uma casa faz a pagina rolar 18px para o
lado. Fechada ela da +0; a 1440 e acima da +0 nas duas situacoes. `document.scrollLeft`
chega a 18 de verdade, entao nao e artefato de medicao.

A mecanica, medida na cadeia de ancestrais:

    main.main     rect 1120  scroll 1120  client 1120   display:block  min-width:auto
    div.app       rect 1102  scroll 1120  client 1102   display:flex
    div#root      rect 1102  scroll 1120  client 1102

O `.main` e item flex (`layout.css:201`, `flex: 1`) e herda `min-width: auto`, que
proibe um item flex de encolher abaixo do min-content do proprio conteudo. Com o drill
aberto a pagina fica alta, aparece a barra de rolagem vertical, o util cai de 1120 para
1102, e o `main` se recusa a acompanhar porque seu min-content e 1120,31.

Quem cria o piso e o `#contasContent`, com min-content de 1075 (mais os 56 de padding do
`.main-content` da 1131). Dentro dele o `div.cn-drill` mede 1041, entao ele sozinho nao
explica: falta identificar qual dos cinco filhos (`cn-regua`, `cn-q3`, `cn-secao`,
`cn-ovf`, `cn-defs`) contribui com o resto.

**Por que nao foi corrigido junto:** a correcao canonica e `min-width: 0` no `.main`, e
isso e CSS de casca, valendo para TODAS as telas. A aba Apostas ja transborda +194 em
1366 por conta propria, e com `min-width: 0` o `main` passaria a encolher, trocando o
transbordo com rolagem por conteudo vazando do container sem rolagem. Mexer ali exige
medir as telas todas, e nao cabia numa mudanca de nome de painel (invariante 6).

**Gate que ja cobre:** `scripts/demo/medir_aba_contas.mjs` mede transbordo em cinco
larguras e acusa este caso hoje. Ele e quem encontrou.

**Remedido em 21/09, com o 4o painel no ar:** 1366 segue em +18 e **1280 da +104**. O
1280 esta abaixo da faixa que o medidor cobre e nao foi investigado; a tabela do drill
tem 11 colunas e o suspeito natural e ela, nao o `.main`. Medir antes de concluir.

**Pista para quem pegar:** medir o min-content dos cinco filhos do `#contasContent` um a
um (`el.style.width = 'min-content'` e ler o rect) antes de mexer em qualquer CSS. O
culpado pode ser local, e ai a correcao nao precisa tocar a casca.

### 4.6 O modelo come a coluna vazia da aposta ABERTA, e vira órfã (s378). VIVA, medida.

Bilhete **em aberto** não tem `resultado`, então a coluna 10 do TSV sai vazia. O modelo às
vezes **omite o campo em vez de emitir o TAB**, a linha chega com 10 campos em vez de 11, e
o `parse_tsv` (que lê o código em `parts[10]`) não acha código nenhum. A linha entra sem
código = **órfã**, e órfã vira fantasma (ver o `CLAUDE.md`).

É textualmente o defeito da s193, o mesmo que já engoliu 5 dias de Betfair: *"o `strip()`
deslocava todas as colunas uma casa à esquerda: `resultado` recebia o código"*.

| Medido na saída CRUA, 300 blocos | |
|---|---|
| Sonnet 5 | 0 % |
| Sonnet 4.6 (até 20/09 em produção) | 0,3 % |
| Haiku 4.5 | 6,0 % |

**No banco o número é menor** (2 de 898 abertas da Bet365 = 0,2 %), porque a camada de
reparo pega parte. Mas o mecanismo está vivo e não tem gate.

**O conserto é determinístico e de uma linha de lógica:** linha com 10 campos cujo último
campo é um código presente em `codigos_do_texto` = coluna faltando; reinsere o TAB antes de
parsear. **Vale para TODOS os modelos de uma vez**, inclusive os que já gravaram órfãs.

**Irmão dele: o normalizador de FORMATO.** O `checar_descricao` já **detecta**
`over-under-pt` e `decimal-virgula`; fazer ele **corrigir** fecha 97 % dos desvios de
descrição de qualquer modelo. Os dois juntos são o pré-requisito do `3.13` e valem
independente dele — ver a ressalva estratégica lá (isto é 80 % do tradutor).

### 4.7 Print e PDF: 3,2 % dos bilhetes, e dois donos concentram (s378). VIVA, medida.

Medido pelo marcador definitivo (`bilhetes.codigo_ocr`, que marca código lido de imagem),
30 dias: **1.283 de 39.741 bilhetes de extração = 3,23 %**.

| Dono | Casa | Bilhetes por print |
|---|---|---|
| **Jaao26** | Betano | 641 |
| **Jaao26** | Bet365 | 213 |
| germano | icebet | 89 |
| Jaao26 | Betnacional | 39 |

**Jaao26 é 28,1 % dos bilhetes dele por print**; o resto da base está em 0 %. O Feca não
usa print.

> ⚠️ **O proxy do `ESTUDO_PRECIFICACAO §III.1` (`input > 25.000` = imagem) SUPERESTIMA.**
> Ele acusa 43,8 % da conta em "imagem", mas pega junto todo lote grande de TEXTO — pelo
> proxy o Feca teria 107 prints de Bet365, e ele não manda print. Use `codigo_ocr` para
> contar bilhete e trate o proxy como TETO de custo, nunca como contagem.

**Por que importa:** print é irredutível enquanto houver IA (70 % do custo dele é a IA
escrevendo; não há cache que resolva) e é o único caminho que o tradutor **nunca** cobre.
É também o que nenhum modelo foi testado fazendo.

### 4.8 Um dono gastou US$ 13,42 e gravou ZERO bilhete (s378). VIVA, medida.

`ricardo05`, em 12/09: **17 chamadas de imagem** na Betano (input médio 55 mil tokens),
**US$ 13,33**. Mais uma no dia 18. Bilhetes gravados nos 30 dias: **0**. Na base inteira:
**0**.

A extração rodou e foi paga; o `/salvar` nunca recebeu, ou recebeu e recusou. Como
`/extrair` e `/salvar` são endpoints separados, **pagar sem gravar não gera erro nenhum**.

O custo por bilhete dele fica em **US$ 13,42**, contra US$ 0,02 da média — o número só
aparece porque o denominador é zero, e é essa a informação.

**Duas coisas para olhar, e a segunda é de produto:**

1. **Isto não tem alarme.** Ninguém no sistema pergunta "houve chamada e não houve
   gravação?", e a resposta está a um `JOIN` de distância. É irmão do
   `_barreira_lembrar`: gasto real que nenhuma tela mostra.
2. **Pode ser um usuário travado.** Alguém que tentou 17 prints num dia, não conseguiu, e
   não voltou. Vale a conversa antes da métrica.

### 4.9 Os 82 bilhetes da Bet365 em que o dinheiro discordava do banco (s382). **FECHADA na bet365**; sobra uma varredura nas outras casas.

**Aplicado em 23/09:** `corrigir_meia_vitoria_s356.py --casa Bet365 --aplicar`, **63 linhas**
(62 `W→HW` e 1 `L→V`), trilha em `correcoes`. A taxa de `W` conferida contra o retorno subiu
de **98,7% para 99,8%** e os `HW` da base foram de **124 para 187**. O P/L mexeu **R$ 178,76**,
sendo R$ 180 de um bilhete que a casa **devolveu** e estava gravado como perdido; os outros 62
somam −R$ 1,24 de arredondamento, como se esperava (`W @ retorno÷stake` e `HW @ odd da casa`
pagam o mesmo).

**O reparo ganhou duas travas antes de rodar, as duas nascidas de falso positivo medido** —
[o caso](docs/casos/CASOS_BET365.md#a-stake-editada-à-mão-que-quase-virou-r-30750-de-pl--reparo-da-meia-vitória-s382):
correção humana em **`stake`** (a régua LÊ a stake do banco contra o retorno do bloco; editada
uma e não o outro, o veredito erra de categoria) e a **ambiguidade do `stake/2`** (`HL` e
cashout de metade pagam igual, e o `CLAUDE.md` manda não escrever onde o dinheiro não muda).

**O que sobrou, e por que não foi tocado:**

- **19 bilhetes com correção humana** em `resultado`, `odd` ou `stake`. Decisão do dono manda
  sobre captura. Se algum estiver errado, o caminho é `--id <n>`, com olho humano.
- **1 bilhete ambíguo** (`#213760`), que fica como está por regra.
- **34 linhas em OUTRAS casas**, medidas no mesmo dia e **não aplicadas**: o veredito não muda
  o resultado (`L→L` 31 · `V→V` 3), só a **odd**, e o P/L não se move. É outra família (odd
  divergente em bilhete perdido ou devolvido), fora do que foi analisado aqui, e merece a
  mesma conferência caso a caso antes de qualquer escrita — o `#262170` mostrou o preço de
  aplicar em lote sem olhar a procedência de cada campo.

> **O defeito que produzia os `W→HW` já estava morto antes deste reparo.** Medição por data:
> **zero** dos 65 nasceu depois de 2026-09-13 23:12, quando o gate da s356 (`odd do BLOCO
> antes da odd da IA`) entrou. Os 65 são de 28/08 a 13/09. O que segue aberto é de ROBUSTEZ,
> não de vazamento: **a extensão continua escrevendo `Ganho → W` para meia vitória** e quem
> conserta é o servidor, uma camada remendando a outra. Consertar na origem (`_resultadoB3`,
> `content.js`) está na fila junto com o botão "Resolver apostas abertas".

### 4.10 ~~A interface nova da bet365~~ **ALARME FALSO — eu medi a tela errada (s382).**

**Registrado e desmentido no mesmo dia.** Eu abri "Minhas Apostas" pelo menu do topo, caí em
`#/MB/SB`, não achei nenhuma das âncoras da captura e conclui que a casa estava migrando a
tela por baixo da gente. O Feca corrigiu com prints: **`#/MB/SB` não é a tela do SharpenUp.**

O caminho da captura é **bonequinho → Histórico → Apostas Resolvidas / Apostas Pendentes**,
em `#/ME/X8020`, e o conteúdo vive num **iframe de `members.bet365.bet.br/home/mainpage.asp`**
— que é justamente onde a extensão injeta (`all_frames: true`). Medido depois da correção: a
tela certa chama `/sportshistoryapi/summary` normalmente. **Nada está migrando; as duas telas
sempre coexistiram, para coisas diferentes.**

> **A lição, e é o motivo de este item ficar aqui em vez de ser apagado:** eu tinha uma
> medição de banco que CONTRADIZIA a minha conclusão e segui mesmo assim. O Jonathan tinha
> capturado 639 bilhetes naquele mesmo dia, com 639 carimbos. Isso já provava que a captura
> achava a tela; em vez de perguntar "então qual tela é?", eu escrevi o alarme e só citei o
> número como "as duas interfaces convivem".
>
> **Dado que contradiz a sua conclusão não é ruído para acomodar no texto — é a conclusão
> que está errada.** Mesma família do *"o remoto responde 200 e rápido e mesmo assim o seu
> laço conta falha"*: quando a medição e a teoria divergem, a teoria cede.
>
> E o gesto barato que faltou: **perguntar ao Feca qual é o caminho**, antes de concluir. Ele
> respondeu com cinco prints em dois minutos.

### 4.11 ~~"Resolver apostas abertas" manda a odd da 1ª PERNA~~ **FECHADA no mesmo dia (s387).**

Medido e corrigido: a odd que viaja passou a ser a **do bilhete** (produto das pernas; vazia em SISTEMA e em perna sem odd), e o dublê do harness ganhou múltipla, sistema e perna sem odd — 4 mutações, 4 detectadas. Os números e a lição ficam no caso, que é onde mora a prova:
[a odd que era a da primeira perna](docs/casos/CASOS_BET365.md#a-odd-que-era-a-da-primeira-perna-e-ela-valia-30-das-abertas-s387).

### 4.12 Escrita de robô vira "correção humana" na tabela `correcoes` (s387). VIVA, medida.

`atualizar_bilhete` chama `_registrar_correcoes` para todo campo alterado, e **sete scripts
de reparo leem `correcoes` como decisão do dono** (`corrigir_meia_vitoria_s356.py`,
`corrigir_resultado_odd_s321.py`, `corrigir_odd_infiel_s311.py`, `corrigir_stake_infiel_s311.py`,
`corrigir_data_folga_s339.py`, `corrigir_boost_lottu_s371.py`, e o próprio
`repository.campos_corrigidos`). A tabela **não tem coluna de origem**, então robô e humano
são indistinguíveis depois do fato.

Consequência: toda linha que o "Resolver apostas abertas" liquidar fica **blindada contra
reparo futuro** como se o dono a tivesse editado. A dívida já existe pelo `PATCH` do bot de
tipster; o que muda é a escala, porque o botão escreve em lote.

**Decisão pendente do Feca** (é a régua de procedência, não código): coluna `origem` em
`correcoes` com valor `humano`/`robo`, e os scripts passando a respeitar só o `humano`.
Mesma família do *"correção humana MANDA sobre a captura"* do `CLAUDE.md`, com o detalhe de
que hoje ninguém sabe qual correção é humana.

### 4.13 Captura na conta ERRADA: quarta vez. **Trava do servidor NO AR (s388)**; falta a da extensão.

A conta de destino vem do **pareamento** (`popup.js`), e nenhum inject olha quem esta logado
na casa. Capturar com a conta X selecionada e a casa logada na Y grava o historico de Y dentro
de X, sem erro. Casa com codigo nao sobrescreve nada (a assinatura inclui `parceiro`), entao o
sintoma nao e dado estragado, e **a Caixa de X parar de fechar**.

| Sessao | Casa | Lote intruso |
|---|---|---|
| s266 | Bet365 | 72 (`Taliacoelho01` -> `marloncezar01`) |
| s267 | Betano | 213 (`elianemaria12233`, origem nunca achada) |
| s370 | Bet365 | 235 (`BrunnoAD` -> `matheushds62`) |
| s388 | Superbet | 73 (`erick_vilanova` -> `mamapaul03`) |

O conserto e sempre manual e por script (`mover_bilhetes_entre_contas.py`,
`remover_lote_conta_errada.py`, `podar_conta_para_lista.py`), depois que alguem percebe.

**Duas travas possiveis, e elas se completam:**

1. ~~No servidor~~ **FEITA na s388**: `/captura/enviar` recusa com 409 o lote cuja MAIORIA
   de codigos ja mora noutra conta do mesmo dono e casa (`main._conta_errada`). Nao pega a 1a
   captura da conta Y (Y ainda nao tem nada gravado).
2. **Na extensao, por identidade da casa:** a Superbet imprime o id do usuario na URL que o
   inject ja escuta (`/user/<id>/tickets`, `sb_inject.js`). Gravar o id na 1a captura da conta
   e recusar id diferente depois. Pega tambem a 1a captura, mas e casa a casa.
3. **O texto do 409 na extensao.** `background.js` mostra texto FIXO para 409 ("Casa
   incompativel — o site nao corresponde a conexao") e o content emenda "a conexao caiu no
   envio". O servidor ja manda o nome da conta no `detail`; falta a extensao ler e mostrar.
   Pede versao nova do SharpenUp.

**Medicao de passagem (28/09), nao investigada:** codigo presente em duas contas do mesmo dono
e casa em `Tonelada/BETesporte` (64), `Diogo/Novibet` (10) e `germano/Bet365` (8). Pode ser a
mesma familia, pode ser codigo curto que se repete na casa: medir antes de chamar de intruso.

### 4.14 Bot de tipster grava as mesmas colunas por regex, contra o MASTER (s389). VIVA.

8 defeitos medidos pela verificação da frente 01, não corrigidos: `Total de Gols` vira
`Anytime` (`grego.js:525`), odd arredondada a 3 casas (`arred`), combo de 2 esportes vira o
esporte da 1ª perna (`reidocriquete.js:430`), mercado cru em português na descrição, e outros.
Os testes do bot selam parte dos desvios. Detalhe em
`_backups/frente01_verificacao_2026-09-25/ADENDO_F01.md`. Frente própria (ordem: B1, B6, B2).

### 4.15 Pendências técnicas da frente 01 (s387). VIVAS, com impedimento.

Detalhe, reprodução e impedimento de cada uma em `_backups/auditoria_masters_s387/02_achados_e_matriz.md`.

- **P01, ALTA:** o gate de odd/resultado pelo retorno é cego em 8 formatadores (`Retorno:` em
  linha própria) e na Pinnacle (só `P/L`). Odd = retorno passa. Exige replay com blocos reais
  dessas casas antes de ampliar o que o gate escreve.
- **P02:** cashout a menos de 0,5% do retorno cheio vira `W @ odd do bloco`. Mesmo impedimento.
- **P03:** cashout abaixo da stake sai "a conferir HW/HL" do formatador e a linha fica aberta.
  Conserto no `content.js`, com harness.
- **P05:** a data não tem gate determinístico (a stake tem). Medir na sombra antes.
- **P06:** `parse_tsv` descarta em silêncio linha com menos de 10 campos; o front não lê
  `rejeitados`.
- **P13:** stake `1.500` é 1,5 no backend e 1.500 no front.
- **P16:** stake crua e odd mutável na assinatura sem código: aberta liquidada vira linha nova.
- **P17:** `data_valida` aceita `31/02/2026` e `12/31/2026`.
- **Odd de W gravada com `.10f`:** o código arredonda na 10ª casa; o MASTER pede 14 sem
  arredondar. Decidir com o ADR-001.
- **Exemplos da Betnacional 382 e 454:** o confronto não aparece na entrada mostrada
  (`PIPELINE §5.3`). Conferir no card antes de mexer.

### 4.18 Travas de entrada (s465, D51): o que ficou aberto. **VIVA, sem prazo**

`app/travas_entrada.py` tira do texto, antes da IA, a aposta FINALIZADA com mais de 12 meses
(D51, Feca, 22/11/2026; aberta entra sempre) e a Sportsbet.io em moeda sem escala medida.

- **Superbet escreve o status cru** (`win`/`lost`/`cashout`, `formatTicket` do `content.js`), sem
  `→ X`: a liquidada velha dela ENTRA (fail-open). Idem a Bet365 "a conferir HW/HL" e todo status
  "a conferir" (cashout, freebet). Para fechar: veredito no formatador, com harness.
- **Ficha recusada e velha que o texto NÃO trouxe:** o cru recusado não tem data, a rota do cru
  não a julga, e ela vira aviso de "não lida". Só acontece quando a janela do robô corta, ou seja,
  depois da correção B abaixo.
- **Correção B (economia de busca):** `pisoSanidade = cutoff − 730 dias` (`content.js:1398`) é
  relativo, e o robô não para em liquidada mais velha que isso (foi o que trouxe 2023 inteiro).
  Antes de trocar por piso fixo, achar no histórico POR QUE ele é relativo.
- **O corte histórico (`main._data_do_bloco`) não lê `Data (evento mais recente):`**, que 17
  formatadores escrevem (RG, JB, DX, CW, GC, EB, SHF, TP, VV, SBI, STC, THP, CB, TV, VB, SPB, LT):
  nessas casas ele cai na `Data (colocação):`, contra a regra do `CLAUDE.md` (o corte manda pela
  data do EVENTO). Sem efeito hoje (só Feca × Betbra/Bolsa de Aposta têm corte, e elas escrevem
  `Data (evento):`).
- **8 da Stake.com do Gabriel (dez/2024) recusados pela Ficha:** o replay os contou pelo cru
  (`active: false`, todas as datas de dez/2024), não pelo texto. Conferir no `virada_log` depois
  do deploy.

## 5. Planos com fase aberta

> Um plano só sai daqui quando **todas** as fases dele fecham. Plano com uma fase aberta é
> backlog, não história.

| Frente | Doc-fonte | O que falta | Horizonte |
|---|---|---|---|
| **Confiabilidade (auditoria de 17/11)** | [`docs/auditoria_2026-11-17/PLANO_CONFIABILIDADE.md`](docs/auditoria_2026-11-17/PLANO_CONFIABILIDADE.md) | Auditoria independente com 6 agentes (relatórios na mesma pasta). **8 fases, ~35 itens**, em execução desde 17/11 por decisão do Feca (atacar tudo, chamar só em necessidade). A lista com o status de cada item vive no plano, não aqui. Mais grave: dado de um usuário aparecendo e sendo gravado na conta de outro no mesmo navegador (Fase 1). Produção não foi auditada (acesso negado ao agente) | 🔴 |
| **SaaS multiusuário** | [`docs/PLANO_MULTIUSUARIO_2026.md`](docs/PLANO_MULTIUSUARIO_2026.md) | **Fase 4 (pagamento)**: gate `assinatura_ativa` + webhook. As Fases 1, 2 e 3 estão no ar (s233–s236). **Gateway decidido na s342: Asaas**, por levantamento de 21 provedores (Efí é o plano B). O critério que decidiu não foi preço, foi **quem leva o Pix até a assinatura** — Stripe e Pagar.me só fazem recorrência por cartão. Três gates ANTES de qualquer código, e nenhum é engenharia: **(1)** idade do CNPJ, porque o Pix Automático exige CNPJ ativo há 6 meses (Asaas e Cielo) e sem isso sobra QR mensal que o cliente paga à mão; **(2)** CNAE primário de software, nunca 92.00-3, porque o MCC deriva dele e é o MCC que cria o risco (a Pagar.me publica esse de-para); **(3)** ler o Anexo I de Bets dos Termos da Asaas logado (está atrás de 403, e é onde repousa todo o sinal positivo dela). **Não abrir a conta antes da Fase 4.1** — os 3 meses de tarifa promocional contam da criação, não da 1ª venda. E ligar cobrança de Pro/Operação só depois do tradutor: o `ESTUDO_PRECIFICACAO §7.5` mede os dois negativos com o custo de hoje | 🟡 |
| **Barreira de recaptura** | [`docs/PLANO_BARREIRA_RECAPTURA.md`](docs/PLANO_BARREIRA_RECAPTURA.md) | **Fases 0 e 1 no ar.** ⚠️ **A Fase 1 subiu MORTA em 09/09 e só foi descoberta em 20/09** (s376): o `_filtro_conta` não qualificava a tabela e o `JOIN` de `blocos_conhecidos` levantava `AmbiguousColumnError` dentro do `except`, que devolve `{}`. Ela não pulou **um bloco sequer** em 11 dias, com o CI verde. Consertado e provado contra produção. **Falta a Fase 2, e ela agora é obrigatória, não opcional:** comparar `uso_tokens` dos 7 dias anteriores ao deploy de 20/09 com os 7 seguintes. Corte esperado, medido sem hindsight sobre a sombra: **34,2 % das leituras** (Bet365 39,7 %), ~US$ 230/mês | 🟡 |
| **Tradutor determinístico** | [`docs/PLANO_TRADUTOR_DETERMINISTICO.md`](docs/PLANO_TRADUTOR_DETERMINISTICO.md) | Fases 1 a 4. A Fase 0 roda em **modo sombra**. A correção **B** segue **bloqueada** (`§IV.6`). **Remedição de 08/09** ([`ESTUDO_PRECIFICACAO §7`](docs/ESTUDO_PRECIFICACAO_2026.md#7-revisão-de-08092026-s332--o-que-aconteceu-depois-de-a-e-c)): a pré-condição do preço virou **Bet365 + Betano**, não a Bet365 sozinha. **s386, sobre 28.473 blocos: a MÚLTIPLA entrou e a cobertura foi de 64,0 % a 71,0 %, com conformidade 99,99 %** — esporte pelo `Tipo: Múltipla`, odd estrutural pelo produto das pernas (`§7.2`) e a grafia gêmea `Gols +/-`. **O motor segue DESLIGADO** (a virada por casa é a Fase 3). O maior balde agora é `mercado desconhecido` (6.398), e dentro dele o **escopo** (tempo + time, `§3.8` C/D/D′) é o maior grupo nomeado → [`§II.10`](docs/PLANO_TRADUTOR_DETERMINISTICO.md#ii10-a-múltipla-s386-2309--e-o-que-o-motivo-do-fallback-estava-escondendo) | 🔴 |
| **Perfil de Tipster** | [`docs/PLANO_TIPSTER.md`](docs/PLANO_TIPSTER.md) | **P1** resultado em unidades (backend pronto; a UI trava no formato "u", passa pelo `/nova-ui`) · **P2** atribuição por watermark · **P3** Telegram como fonte. Fase 0 no ar (`origem_tipster`) | 🟢 / 🟡 / 🔵 |
| **Resolvedor de atribuição** | [`docs/PLANO_INTELIGENCIA_TIPSTER.md`](docs/PLANO_INTELIGENCIA_TIPSTER.md) | ⚠️ **doc defasado** — descreve o matcher **v5, de 15/07**; ele mudou muito desde então (corte de valor redondo e `valores.size===1` na s221, peso declarativo na s289, volta do declarado onde a base é cega na s310). A tese (o resolvedor) segue aberta; o texto precisa de banner de data | 🟡 |
| **Extração worldwide** | [`docs/PLANO_EXTRACAO_WORLDWIDE.md`](docs/PLANO_EXTRACAO_WORLDWIDE.md) | Fases 1 a 5 (confidence da IA + guardrail de enum). Fase 0 validada | 🟡 |
| **Custos numa tela so** | [`docs/PLANO_CUSTOS_TELA_UNICA.md`](docs/PLANO_CUSTOS_TELA_UNICA.md) | **Fatias 0, 1 e 2 no ar** (s348 e s352): previa so-leitura · preco do fornecedor com vigencia em `fornecedor_preco` · custo proprio por conta em `parceiros.custo`, NULL = herda, sem backfill e com o total medido parado em 29.400 · tipo de cobranca do tipster em `custo_store.custo_tipster_meta` · categoria e recorrencia dos custos gerais, com as duas abas gravando. **Decisao do Feca ainda aberta:** qual regua de custo vira a UNICA (janela de vida x lancamento) — e de agregacao, nao de armazenamento. Falta: **5** Bookies recebe custo e P/L liquido por casa, e as tres telas antigas saem do menu. **Proximo passo e humano:** o Feca navegar na previa com a base real antes da Fatia 1 | 🟡 |
| **Perfil de demonstracao `/realtrial`** | (sem doc-fonte; o registro integral esta em [`docs/historico/HISTORICO_s300-s327.md`](docs/historico/HISTORICO_s300-s327.md), sessao 354) | **NO AR em www.sharpen.bet/realtrial.** Quem abre o link vira um dono efemero (`trial_<10hex>`) e le a base `realtrial` junto com o que ele mesmo capturar; escrita fica presa ao dono efemero. **Fatias 1 a 4 fechadas:** export anonimizado (`scripts/realtrial/exportar.py`, 41 provas / 11 de 12 mutacoes) · import (`importar.py`, 48.899 bilhetes, 270 contas, 110 tipsters, ROI 3,59%) · rota + sessao efemera + `auth.escopo_de_leitura` e `auth.dono_leitura` em 23 rotas GET (`tests/test_realtrial_sessao.py`, 21 provas / 11 de 11 mutacoes) · tetos (10 extracoes por visitante em `uso_tokens`, 3 sessoes por IP/dia) · Caixa ligada (`ligar_caixa.py`, 201 contas, 320 lancamentos). **Falta:** (a) o que o visitante CADASTRA nao aparece nas telas de gestao (elas leem a base da demo); corrigir exige o repository aceitar LISTA de donos · (b) o contador nao separa print de captura (balcao unico de 10; o pedido era 5+5) · (c) 21 bilhetes datados no futuro seguem na base. **Cuidado ja medido (s356):** dado sintetico na MESMA tabela do real entra em toda medicao que ninguem filtrou por `dono` — o codigo randomizado da demo contaminou a medicao de formato da bet365 | 🟢 |
| **Casca unificada** | [`docs/PLANO_CASCA_UNIFICADA.md`](docs/PLANO_CASCA_UNIFICADA.md) | **Fatia 3**: topbar compartilhada, poda de CSS morto, aposentar links cross-app. Fatias 1 e 2 no ar. Fatia 4 (SPA único) só se o host com iframe não bastar | 🟢 |
| **Polymarket incremental** | [`docs/PLANO_POLY_INCREMENTAL.md`](docs/PLANO_POLY_INCREMENTAL.md) | A marca d'água não existe em `app/polymarket.py` (conferido hoje). É caminho de dinheiro: **precisa de teste de paridade na carteira do Feca** antes de subir | 🟡 |
| **Dashboard opção C** | [`docs/PLANO_DASHBOARD_C.md`](docs/PLANO_DASHBOARD_C.md) | Não iniciado. Condicional à medição pós-gzip (`ADR-002` Fase 2) | 🔵 |
| **Flag de inferência por campo** | [`docs/PLANO_INFERENCIA_POR_CAMPO.md`](docs/PLANO_INFERENCIA_POR_CAMPO.md) | Sem código. Precisa de OK do Feca + passo dedicado (mexe no pipeline de extração) | 🔵 |
| **Dinheiro → NUMERIC/Decimal** | [`docs/ADR-001-migracao-numeric-decimal.md`](docs/ADR-001-migracao-numeric-decimal.md) | Fase 0. **Adiado por desenho**, com gate | 🔵 |
| **Dashboard 1ª carga** | [`docs/ADR-002-dashboard-primeira-carga.md`](docs/ADR-002-dashboard-primeira-carga.md) | Fase 2 (agregação no servidor), condicional à medição | 🔵 |
| **Assinatura de tipsters** | `Ideias/Estudo_Assinatura_Tipsters_Sharpen.pdf` + `Ideias/Modelo_Financeiro_Rota_propag_Sharpen.pdf` | Estudo concluído (s122), execução **não iniciada**. Rota B (gateway regulado com split — **Asaas**); Stripe descartada. Próximo: fundir os 2 PDFs num documento mestre e a conversa comercial com a Asaas. Depende da Fase 4 do SaaS. **A s342 mediu o risco de segmento e ele é PIOR aqui que na rota A** — a rota A é software de gestão e não aparece em lista nenhuma; a rota B é venda de prognóstico e aparece: a Gumroad, único processador do mundo que documenta a fronteira e que nos **permite** explicitamente (*"bet logs, bankroll and session trackers, profit-and-loss spreadsheets"*), proíbe do outro lado *"picks, predictions, tips or 'signals'"*. Some que split de tipster nos torna marketplace, com obrigação contratual de policiar o segmento dos parceiros. **Não construir antes do gate 3 da Fase 4** (Anexo I da Asaas), e a pergunta ao comercial vai por escrito, com a resposta guardada. Vedam por escrito e alcançam software de terceiro: Iugu, Mercado Pago, AbacatePay, Pagali, e todo o bloco de infoproduto (a Eduzz nomeia *"robôs, softwares ou jogos digitais de aposta"*) | 🔵 |
| **Câmbio, corretoras e realização** | [`docs/PLANO_MOEDA_POR_CONTA.md` § passo 6](docs/PLANO_MOEDA_POR_CONTA.md#passo-6-câmbio-corretoras-e-realização-desenho-s398) | **No ar (s398), 6.0 a 6.8.** Corretoras, transferência com taxa, venda que realiza, bolso por moeda com custo médio, card no Painel de Contas e câmbio no P/L Líquido. Medido em produção: todos os bolsos fecham. **Falta (uso):** Feca com 6 saques USDT sem destino (1.136,31) e Gabriel com 1 (500): cadastrar a corretora e informar o destino; Gabriel com 5 contas USDT sem Caixa. **Falta (validação ao vivo):** o primeiro saque com destino, a primeira venda e o card com dado real no navegador do Feca | 🟢 |
| **Conta em outra moeda + 4 casas cripto** | [`docs/PLANO_MOEDA_POR_CONTA.md`](docs/PLANO_MOEDA_POR_CONTA.md) | **Passo 1 no ar (s390):** stake convertida para R$ no `/salvar` (USD pela PTAX, USDT pela abertura do candle da Binance), origem em `moeda`/`stake_orig`/`cotacao`. **Passos 2 e 3 no ar (s391):** moeda no cadastro da conta, aviso quando a moeda da casa contradiz a da conta, e o valor original na grade (com seletor) e na Base Completa. **Bet Panda validada ao vivo (s391):** 45 de 45, stake e resultado certos, cotação da Binance respondendo do Railway. **Dexsport capturando (s391), falta validar ao vivo.** **BetFury e Duel capturando (s393, espelhos BetBy sem conta de teste): falta 1ª captura real, fixture da conta no harness e `CODIGO_EXEMPLO` real no `audit_sharpenup.py`.** **4c no ar e validado ao vivo (s391): SapphireBet, PariPesa e Megapari** (grafias unificadas, `audit_grafias` verde) · a conta SapphireBet do Feca está em USDT e a casa manda USD: confirmar a moeda antes de capturar (carimbo de colocação entrou junto, nas casas de outra moeda). **Falta:** ~~(5) Caixa em USD/USDT~~ no ar (s391), falta validar ao vivo · ~~(6) Editar a casa da conta~~ resolvido (s391): era a base vencendo o registro, ver [o caso](docs/CASOS.md#duas-autoridades-para-o-nome-da-casa--megapari-e-dex-sport-s391). **s392 no ar:** Bet365 da Austrália (`bet365.com.au`) e da Argentina (`bet365.bet.ar`) na captura (SharpenUp 0.7.38; Guatemala usa o `bet365.com`) · conta em **EUR, AUD e ARS** (EUR/AUD pela PTAX genérica, ARS = USDT/BRL ÷ USDT/ARS na Binance) · a ativação da Caixa diz a moeda da conta. **Falta (s392):** validar ao vivo a 1ª captura da Bet365 AU, porque a API do `.com.au` nunca foi medida, só deduzida igual à BR · a conta Ivan [Fatuch] na Bet365 precisa estar em AUD antes de ativar a Caixa · os comentários de `parceiros.moeda` e `bilhetes.moeda` no `database.py` ainda dizem `BRL | USD | USDT` · GBP/CAD/CHF etc. entram só com um botão e uma linha no `_PTAX_MOEDAS`, se alguém pedir. **Sigilo do Feca:** estas casas não vão para aviso aos testers, changelog nem home | 🟢 |
| **Matriz de confiabilidade das casas** | [`docs/CASAS_CONFIABILIDADE.md`](docs/CASAS_CONFIABILIDADE.md) | Espelha **13 de 28** casas. Atualizar é sessão própria (lê `casas/`, fora do escopo da faxina) | 🟡 |

> **Vencido, registrado para não voltar:** o `Ideias/README` pedia "instalar a extensão nos
> perfis Octo **após aprovação** na Chrome Web Store". A loja **não aprova** extensão de
> apostas — a distribuição do SharpenUp é **sempre manual**, por link fixo em
> `sharpen.bet/extensao`. Não há aprovação a esperar.

---

## 6. Não medido / a reconciliar

**O custo do Feca nao esta no Postgres** (medido na s354, leitura pura). `custo_store` tem linha para Diogo, Gabriel, germano, Jaao26, Jonathan, Marques19981, perereca, ricardo05 e Tonelada — **e nenhuma para `Feca`**, nem geral, nem por tipster, nem por conta. `fornecedor_preco` esta vazia para todos os donos. A hipotese e que o custo dele nunca saiu do `localStorage` (`dash_custos_v2::<dono>`), de onde a s167 migrou os demais; **nao foi provado** — provar exige abrir o navegador dele. Consequencia medida hoje: no export do `/realtrial` so o custo do Jonathan tem o que anonimizar. Nao e urgente, mas enquanto isso o **Custo de Contas do Feca e zero** em toda tela que o leia do banco.

> Aqui mora o que só o Postgres, a tela ou uma sessão dedicada respondem. **Nada nesta seção
> autoriza afirmação** — são perguntas, não fatos.

*(bloco herdado do `STATUS §5`, verbatim — a varredura de 10/08, s261.)*

### O que a varredura da s261 NÃO conseguiu classificar

**Cinco pendências são de DADO, não de código — nenhuma delas é verificável por leitura**, e todas trazem número datado que só o Postgres confirma:

| Pendência | Query que decide |
|---|---|
| 41 odds com reticências | `SELECT casa, count(*) FROM bilhetes WHERE odd LIKE '%...%' GROUP BY casa` |
| `LavaPessoal`: 42 em `Faz1bet` | `SELECT count(*) FROM bilhetes WHERE dono='LavaPessoal' AND casa='Faz1bet'` |
| `LavaPessoal`: 30 com stake 0 | `SELECT count(*) FROM bilhetes WHERE dono='LavaPessoal' AND stake IN ('','0','0,00')` |
| `LavaPessoal`: 2 contas vazias | `SELECT p.nome FROM parceiros p LEFT JOIN bilhetes b ON …` |
| Residual do backfill eSoccer | contagem por dono, fora do Feca |

O `DATABASE_URL` de produção está no `.env` local. **Medir é só SELECT e não muda nada** — mas é base de outros donos, então segue a decisão da s234: **ler pode, tocar só se o dono pedir.**

---

### 6.1 Itens que dependem de olhar a tela, não de `grep`

- **`TURBO 19/07 #6`** — tooltip de Esportes com HTML cru. Ver §4.2.
- **`TURBO 20/07 C1`** — os 6 sinks do nome de casa. Ver §4.3.
- **`TURBO 20/07 B3`** — os goldens com ` + `. Ver §4.3; mexe em `casas/`.

---

## Procedência — de onde veio cada parte

| Seção | Origem | Data da fonte |
|---|---|---|
| §1 (bloco herdado), §2, §3 (Badminton, perf. s217, BetNacional), §4 (abertura), §6 (bloco herdado) | `STATUS.md §5`, **verbatim** | varredura de **10/08/2026 (s261)**, com itens até a s328 |
| §1.1, §4.1 | `docs/AUDITORIA_2026.md` | reconciliado em 10/07/2026; **remedido em 06/09** |
| §1.2, §3.1, §4.2 | `docs/AUDITORIA_TURBO_2026-07-19.md` | tracker até a s160; **remedido em 06/09** |
| §4.3, §4.4, §6.1 | `docs/AUDITORIA_TURBO_2026-07-20.md` | 20/07/2026, sem tracker; **os 17 ALTOS remedidos em 06/09** |
| §5 | `docs/PLANO_*.md`, `docs/ADR-*.md`, `Ideias/README.md` | status lido de cada doc + conferência no código em 06/09 |

**Prova de que nada se perdeu:** as **192** linhas não-vazias do `STATUS §5` (linhas
1242–1463) foram conferidas uma a uma dentro deste arquivo — zero faltando, com contraprova
por canário.

**O que ainda NÃO entrou aqui:** os 78 achados MÉDIO/BAIXO e as 31 lacunas de completude do
TURBO 20/07. Eles estão representados por **um item vivo** (§4.4), não pelo conteúdo.

---

_Atualizado: 2026-09-06 (faxina de documentação, Lote F)._
