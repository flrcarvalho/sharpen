# STATUS — Masters & Casas (FDC Capital / Planilhador)

Documento de rehydration de sessão. Quem abrir o Claude Code neste repo lê isto primeiro.

> ⚠️ **STATUS ≠ fonte de regras.** Este arquivo é um **changelog/rehydration** (o que mudou e por quê). As regras vinculantes vivem nos **`global/MASTER_*`** (domínio de apostas), em **`pack/tokens/tokens.css`** + **`pack/CLAUDE.md`** (marca/design) e nos **`CLAUDE.md`** (operacional). Não decida uma regra consultando o STATUS — siga o ponteiro para o canônico.

Repo local: `C:\Users\Fernando\Downloads\FDC Capital\Planilhador`

_Atualizado: 2026-12-10 (sessao 475: **Ficha: as 41 casas de captura viradas, e casa nova nasce virada, sem excecao.** Relato do Feca: a Oddsturbo levava "200 horas" para processar. Medido em producao (so leitura): a casa estava fora das 3 listas da Railway e ia 100% a IA com pensamento, chunks de 55 a 104 s e ~2.600 tokens de saida por bilhete (Chute da Sorte: ~370). Virada em 05/12 (`FICHA_SOMBRA_CASAS`, `FICHA_CASAS_VIRADAS`, `EXTRACAO_SEM_PENSAMENTO`, deploy 7b06eb72); ate 10/12, 26 capturas, 92 apostas pela Ficha e 40 pela IA, custo de ~US$ 0,40-0,80 para ~US$ 0,08 por leitura; dicionario com 4 termos dela pela semente das 04h. **A conferencia achou mais 10 casas fora das listas** (99play, Velvetspin, Chute da Sorte, Betbluff, Superbeteiros, Superscore, Goldenbet, Locasbet, 1xBit, Kikobet; PariPesa so na sem pensamento): o `audit_sharpenup` cobra o adaptador e nao le a Railway, e as casas do ensino (s473/s474) iam ao ar com a Ficha desligada. Replay Ficha x IA nos crus reais (latest cru por codigo, `derivar()` x linha gravada, resultado, stake e odd): 99play 59 batem/1 recusa, Velvetspin 28/1, Chute da Sorte 31/3 recusas (`void` sem amostra), Betbluff 50/50, Goldenbet 39/39, Locasbet 51/1, Superbeteiros 2/1; a stake das contas em USD bate com `stake_orig` (a da linha e em R$), e as 3 divergencias de resultado sao cru ANTIGO (aberto) com a linha liquidada depois pela IA, nao erro do adaptador. Superscore, PariPesa, 1xBit e Kikobet sem cru. **Decisao do Feca (10/12/2026): todas viram, "nao trabalhamos mais de outra forma"; sem lista de excecao.** As 3 listas com as 41 casas de `CASAS_COM_FICHA` (deploy cf32c60c SUCCESS 10/12 14:43) e semente do dicionario rodada depois do deploy. Gate novo `tools/audit_ficha_railway.py` (le a Railway pela CLI, FAIL em casa com Ficha fora de qualquer lista, `--aplicar` acrescenta as que faltam num redeploy so; mutacao com casa ficticia deu FAIL nas 3). Documentacao: CLAUDE.md (tabela de casa nova), `/sharpenup-casa` Fase 6b §5 (o Claude vira na mesma sessao, a CLI nao e mais bloqueada), `/sharpenup-validar`, `/sharpenup-ensino`, GUIA Fase 6b; BACKLOG: saiu a excecao 1xBit/Kikobet e o "fora da virada ate a 1a captura" de Jack, Locasbet e Thunderpick; 4.0zh fica so com o `PRINT_LIBERADO`. **Proximo:** conferir no `virada_log` a 1a captura virada das 10 casas e medir PariPesa, 1xBit, Kikobet e Superscore quando o cru chegar.)_

_Anterior: 2026-12-09 (sessao 474: **Superbeteiros no SharpenUp (0.8.5), plataforma OddsIQ nova, a 3a plataforma nova que veio pelo ensino (pacote #4, Gabriel). Captura NAO validada.** O Feca pediu: "segue sempre ate producao", sem a trava entre auditoria e implementacao, e o pacote baixado por mim (skill `sharpenup-ensino` reescrita, `46fe052`; memoria `ensino_segue_ate_producao`). O pacote foi baixado pelo Chrome logado do Feca. A conta tinha UMA aposta (dupla ganha, 400 @ 4,83, pagou 1932), e o Gabriel confirmou que e tudo; o resto saiu do JS publico do site (schema zod e de-para da tela): a lista `GET /bets/c/_api/<portal>/v2/apostas?limite=50` NAO pagina no servidor, a perna liquidada continua `status: open` (o resultado mora em `legs["v2:<jogo>#<i>"].outcome`), `resultado` won/void/outro. Codigo `ref` (`OQ-XXXX-XXXX`) e reais ASSUMIDOS (card nao lido). Data = colocacao (`em`), como na 3et: o `fixture_id` comeca por AAAAMMDD, mas seria data deduzida. `oq_inject.js` (portal aprendido do caminho ou da chamada da tela; lista cheia pede `limite=1000` e avisa `cheio`, que vira rodada parcial), `formatTicketOQ`/`roboOQPassive`, adaptador `oq` da Ficha (22 testes, 10/10 mutacoes), harness `casos/superbeteiros.mjs` (21 conferencias, 15/15 mutacoes; duas escaparam na 1a bateria e viraram caso). **Grafia da BASE `Superbeteiros`** (1 conta e 1 bilhete por print): registrei `Super Beteiros` primeiro porque filtrei a saida do `audit_grafias`, que so lista casa registrada; o audit pegou e troquei antes do commit. Registro: captura.py (modo, host, `CASAS_COM_FICHA`, `PRINT_LIBERADO`), main.py (display, marcador de codigo, versao minima 0.8.5), index.html, inicio.html, data.js, manifest, popup, content.js (ramo e autodiagnostico), `CODIGO_EXEMPLO`, `FIXTURES_POR_FAMILIA`, ARQUITETURA; snapshot do contrato regravado (so o caso novo mudou) e cobertura `L,V,W,a_conferir,aberta`. Gates: harness 73 casos verdes (1466 bilhetes), audit_sharpenup/audit_casas/audit_grafias sem FAIL, pytest 2784 verde fora os 3 de `test_changelog`. Sessoes paralelas no mesmo dia: Superscore 0.8.3 (`00f805a`, BACKLOG 3.26) e Betbluff 0.8.4 (`ddb222d`, BACKLOG 3.28), sem entrada propria aqui. **No ar** (09/12, `4b11745`): `/casas` com a casa em `captura` (fora de `ficha`, que e o print recusado: esta no `PRINT_LIBERADO`), `_casaConectavel('Superbeteiros')` true e false no controle negativo. Aviso ao grupo publicado com o "pode mandar" do Feca (message_id 5446) e a nota da home (`a8e7153`). **A sessao da Betbluff publicou a 5447 para a mesma 0.8.5**, com a Superbeteiros junto: o grupo recebeu duas notas, a home ficou com uma so (mesmo id `su-085`). Regra nova no `RUNBOOK_AVISO_TESTERS`: so uma sessao publica a versao. **Pendente, decisao do Feca:** apagar a 5446 (conferir antes com `editMessageText` identico). **Proximo (BACKLOG 3.27):** a 1a captura do Gabriel confere codigo, reais e o bilhete de print ja gravado (adocao pelo `codigo_ocr`, ou duplicata); depois sair do `PRINT_LIBERADO` e a virada da Ficha. **Superscore 0.8.3 no ar** (`00f805a`, botao provado em producao). **Aviso ao grupo:** a 0.8.5 saiu em duas mensagens no mesmo dia, Betbluff + Superbeteiros (`a8e7153`) e Superscore + Chute da Sorte + Velvetspin + Oddsturbo (`589adcb`, mensagem 5448); `test_changelog` voltou a 20/20. Superscore: proximo no BACKLOG 3.26. **Filtro "Todos" marca tudo (pedido do Gabriel):** no multiselect do dash, "Todos" agora aparece com todas as caixinhas marcadas, e desmarcar uma deixa "todas menos ela" (antes selecionava SO a clicada). A selecao vazia segue sendo "sem filtro" para o resto do sistema; remarcar tudo volta a vazia. Regra no `toggleMS` (o clique do dropdown), nao no `msToggle`, que os chips da Base Completa usam para "so esta". `filters.js?v=15`; gate `tests/js/multiselect_todos_marcados.mjs` (3/3 mutacoes), medido no demo headless. Bugfix, sem aviso ao grupo.)_

_Anterior: 2026-12-02 (sessao 473: **Oddsturbo no SharpenUp (0.8.0), plataforma PROPRIA nova (Next.js, rodape "solutiplay"), sem conta. **VALIDADA na 1a captura real do Arruda (02/12 15:11, "deu bom" com print da grade).** Medido no banco: 14 bilhetes do `arrudex` (10 abertos, 3 L, 1 W), codigo de 8 caracteres, JLV7SD36 W @ 10,17315, W7AMMB5Z L @ 9,792, TF2R67GZ aberta, datas 01/12 e 02/12 em Brasilia, iguais ao harness. Crus na 0.8.0: 14 do Arruda e 26 do Gabriel; perna `half_lost` apareceu (fora da amostra do recon). Ficha sem linha (casa fora das listas, esperado). O Gabriel APAGOU os 14 bilhetes de print dele pela tela de Extracao as 15:08 (lixeira, 90 dias) e nao extraiu os 26 crus ainda (nenhum uso de texto dele). Recon do Arruda (02/12, "Copy response" do DevTools, nao o card): `apostas?aba=aberto` e `apostas?aba=resolvidas&status=resolvidas&page=1`, resposta `{bilhetes, pagina, temMais}`; 5 multiplas de R$ 150 (1 aberta com perna `half_won`, 1 ganha, 3 perdidas, 1 com perna `refunded`), sem campo de usuario (fixtures conferidas byte a byte; os .txt nao entraram no repo). O CAMINHO antes de `apostas` nao foi visto: o `ot_inject.js` casa `…/apostas?aba=` no mesmo host, aprende o caminho da requisicao da TELA e repagina as duas abas ate `temMais:false`; sem a tela pedir, nao pede nada e avisa `semUrl` (sem busca a frio por caminho chutado). Status medidos: bilhete `pending`/`won`/`lost`; perna `pending`/`won`/`lost`/`half_won`/`refunded`. Os 4 liquidados fecham pelo `_veredito_do_retorno`. Armadilhas: `total_odds` e o produto ARREDONDADO a 3 casas e o pagamento usa o cheio (JLV7SD36: 10,173 x 150 = 1.525,95, pagou 1.525,97; odd gravada 10,17315, a mesma do `ficha._odd`); `total_odds` nao exclui perna devolvida; potencial da aberta nao muda com perna meia; 3 de 5 mudam de dia em UTC. Rotulo fora da amostra sobe "a conferir", com a rede do dinheiro (retorno = stake => V). Grafia da BASE `Oddsturbo` (medido `ILIKE '%turbo%'`: 14 bilhetes do Gabriel por print, 8 caracteres, 1 conta, 28 correcoes; a marca `OddsTurbo` cegaria a conta dele). Registro: main.py display, marcador de codigo e versao minima 0.8.0 (so esses trechos; o roteador `ensino` no main.py e da outra sessao e NAO entrou); captura.py modo, host, `CASAS_COM_FICHA` e `PRINT_LIBERADO` ate a captura conferida; index.html NOMES/DOMINIOS/`CASAS_CONECTAVEIS`; data.js; inicio.html; content.js ouvinte, `formatTicketOT`, `roboOTPassive`, ramo e autodiagnostico; manifest e popup; `CODIGO_EXEMPLO` JLV7SD36. Ficha: adaptador `ot` (aceita a multipla aberta, perdida, anulada e ganha que fecha; recusa simples, meia em ganha, sistema, boost, freebet, bonus, antecipado), `tests/test_adaptador_ot.py`, mutacoes 12/12; virada da Ficha so depois da captura real. Harness `casos/oddsturbo.mjs` 34 conferencias, mutacoes 16/16; HW/HL/V/W com perna devolvida so por clone sintetico. Contrato de liquidacao regravado (so linhas da Oddsturbo) e cobertura declarada. Gates: harness 68 casos verdes (1363 bilhetes), cru_mutacao, audit_sharpenup, audit_casas, audit_grafias, check_docs e check-tokens sem FAIL, pytest 2693 verde fora os 3 de `test_changelog` (sem nota da 0.8.0 na home ate a validacao, como a 0.7.97). Achado: o check de autodiagnostico do `audit_sharpenup` esta cego para TODA casa (BACKLOG 4.0zi). **NO AR:** `e18d1af`, deploy `919f9cc4` SUCCESS (02/12 14:43; a Railway voltou depois do trial); `/extensao/versao` = 0.8.0; botao provado em producao (`_casaConectavel('Oddsturbo')` true, controle negativo false; `/casas` com a casa em `captura`). Captura provada pela do Arruda (acima). Aviso ao grupo: NAO sai (decisao do Feca, 02/12/2026). **Proximo (BACKLOG 4.0zh):** (a) caminho e tela chamando a API: PROVADO pela captura; (b) paginacao: nao medida (conta com poucas apostas); (c) status fora da amostra: salvar os crus reais como fixture (ha `half_lost`); depois sair do `PRINT_LIBERADO`, virada da Ficha (3 listas da Railway, comando ao Feca), nota na home (sem aviso ao grupo).)_



> **Histórico completo das sessões 332 → 14** → [`docs/HISTORICO.md`](docs/HISTORICO.md)

---

## Onde parei (fim da sessão 342)

> **Sessão longa, de custo e do tradutor.** O registro durável está nos planos; isto aqui
> é o mapa para retomar.

### O que entrou no ar hoje

| | Onde está |
|---|---|
| Estudo de custo **remedido** | [`ESTUDO_PRECIFICACAO_2026 §7`](docs/ESTUDO_PRECIFICACAO_2026.md) |
| **Barreira de recaptura**, Fases 0 e 1 | [`PLANO_BARREIRA_RECAPTURA.md`](docs/PLANO_BARREIRA_RECAPTURA.md) (novo) |
| O gate do tradutor **trocado** | [`PLANO_TRADUTOR §II.9`](docs/PLANO_TRADUTOR_DETERMINISTICO.md) |
| Decisões **A e B** do Feca, aplicadas | `MASTER_DESCRICAO §10.1` e **§10.1.1** · `MASTER_OUTPUT §19` |

### O achado que reorganiza a frente

**Em 76,7% das releituras a IA descreveu de forma diferente algo que ela mesma já tinha
descrito.** No maior mercado da base a mesma seleção saiu de **doze** jeitos. O teto de
acerto de qualquer tradutor determinístico contra esse juiz é **~23%**.

E a causa não é a casa (a entrada é byte a byte idêntica) nem só o buraco do MASTER. A
instabilidade segue **quantas decisões o modelo precisa tomar para montar a frase**:

| A descrição exige | Instável |
|---|---|
| Copiar um nome | 18% |
| Montar com linha meia (**tem** template) | 42% |
| Montar com linha partida (sem template) | **100%** |

> **Descrição montada por modelo estocástico não converge para um formato só, por melhor
> que fique o MASTER.** Só compor em código elimina. O tradutor ganhou com isso uma
> segunda justificativa que não depende do preço da API: **ele é o que dá formato único
> ao dado.**

### Onde o tradutor está

| | |
|---|---|
| Cobertura na Bet365 | **68,0%** (7.606 de 11.186) |
| **Conformidade com o MASTER** | **100,0%** contra 67,1% da IA |
| Maior buraco de cobertura | `mercado desconhecido`, 1.644 bilhetes |

### O PRÓXIMO PASSO, concreto

**Ampliar o mapa com a régua nova.** Ela mudou o jogo: rótulo que eu rejeitei na s334 por
"divergir 98% da IA" pode estar certo. Já reavaliei os 10 podados e **dois voltaram**
(`total de pontos`, `corrida - handicap`); os outros quatro têm agora motivo nomeado no
próprio `app/tradutor.py`, logo abaixo do mapa. Falta rodar a mesma reavaliação nos
**1.644 bilhetes de `mercado desconhecido`**, que é onde está o volume.

O script que produz a lista de trabalho está descrito no `PLANO_TRADUTOR §II.8`; ele
casa cada rótulo desconhecido com a maioria da IA e a frequência.

### O que depende do Feca

`BACKLOG §3.8`, decisões **C** (prop de SIM/NÃO, ~100 leituras) e **D** (escopo de tempo,
~60). São pequenas perto das ~5.700 que A e B resolveram, mas destravam quatro rótulos
que hoje estão de fora com motivo escrito.

### Três hipóteses de custo que MORRERAM medidas

Estão no `BACKLOG §3.10`, e valem por poupar a próxima sessão de tentar de novo: aparato
editorial no prompt (**US$ 0,76/mês**), fatiar esportes por casa (**US$ 7,30**), e cortar
o preâmbulo do output (**o modelo não aceita prefill de assistente**; sobra US$ 9/mês pelo
`stop_sequences`). **Os masters estão densos, não inchados.**

### Duas coisas que não são minhas e ficaram vermelhas

- **`CLAUDE.md` está em 65,4 KB, acima do teto de 65.** Veio commitado em `db5b77c` /
  `cea574b`. Pela regra do próprio arquivo, o conserto é mover **caso** para o
  `docs/CASOS.md`, nunca subir o teto.
- **`test_changelog` com 3 falhas:** o `extensor/manifest.json` está numa versão sem nota
  de changelog. Resolve rodando o `scripts/avisar_testers.py`.

---

## Sessão 344 — as 298 de 2025 saíram, e o que impede elas de voltarem

### O que estava errado

A 1ª captura da Betbra (s343) gravou **411 bilhetes de uma vez**, e **298 eram de 2025**
(01/06 a 31/10). A Betbra é a **única** casa deste dono com bilhete daquele ano: toda a
base dele começa em 2026. A exportação da casa trouxe o histórico inteiro junto.

### A metade que faltava: apagar não bastava

`extensor/bda_inject.js` varre **3 anos** por desenho (`DIAS_HISTORICO = 1095`), e o
`lookbackDias` do painel só é respeitado quando pede **mais**. Isso é deliberado desde a
s299, quando a janela curta fez o robô trazer 21 de 418 bilhetes da Bolsa.

Consequência: a próxima captura reencontra os mesmos 298 códigos e regrava tudo, sem erro
nenhum. **Exclusão sem corte dura até a varredura seguinte**, que é a mesma família do
"volta pela CASA, nunca pelo banco". E não havia nada no sistema segurando isso:
`lixeira_bilhetes` é snapshot de reparo, ninguém a consulta no `/salvar`.

### Onde o corte ficou, e por quê

No **`/extrair`**, não na extensão. Dois motivos:

| | |
|---|---|
| O inject é **compartilhado** com a Bolsa de Aposta e vale para todo dono | encurtar o horizonte lá quebraria a casa que ele existe para proteger |
| Aqui a régua é por **(dono, casa)** e roda **antes da IA** | o bloco cortado não paga leitura, não vira TSV e não chega ao `/salvar` |

Régua em `main._CORTE_HISTORICO`, um mapa de par exato: **Feca × Betbra, nada anterior a
01/01/2026**. Casa nenhuma entra ali sem decisão escrita.

Três decisões de leitura, todas com gate próprio:

- A data que manda é a do **EVENTO**, a mesma que decide a coluna Data. Ler a colocação
  cortaria aposta feita em dezembro para jogo de janeiro.
- Bloco **sem data legível FICA** (fail-open). Esconder bilhete é o modo de falha caro,
  porque ninguém reclama do que não apareceu; um a mais para a IA é o que a barreira de
  recaptura já devolve.
- A contagem tem **balde próprio** na tela (`fora_corte`), nunca somada em `xls_skipped`:
  "já salva" afirma que existe uma linha no banco, e esta nunca existiu.

### O que saiu da base

Aplicado **depois** de conferir o deploy no ar (o `/static/index.html` de produção já
servia o campo novo), por `scripts/excluir_historico_fora_do_corte.py`, que lê a régua do
próprio `_CORTE_HISTORICO` em vez de repetir a data.

| | |
|---|---|
| Movidas para `lixeira_bilhetes` | **298**, motivo nomeado, snapshot JSONB |
| Saiu da base | R$ 10.125,25 de turnover · **+R$ 5.262,25 de P/L** |
| Restam na Betbra do Feca | **113**, todas de 2026 |
| Bilhete de 2025 em qualquer casa dele | **zero** |
| Contas dos outros 4 donos na Betbra | intactas |

### Gates

`tests/test_corte_historico.py`: 16 casos sobre blocos **reais** da `sombra_rotulos`,
**6 de 7 mutações detectadas**. A 7ª é inócua (o log some) e está registrada como tal.

A mutação nº 5 é a que interessa: **a chamada removida da rota**. Sem ela o corte fica
verde e inútil, que é como uma regra sem gate morre neste repo.

863 passed / 36 skipped · `check-tokens` verde · `index.html` renderizado headless sem
erro de script.

### Pendente

**Validar ao vivo:** recapturar a Betbra e conferir que as 298 não voltam. É o único teste
que fecha isto, porque o gate lê o fonte da rota, não a executa ponta a ponta.

> **Duas sessões no mesmo `index.html`.** O 1º commit levou junto o selo de captura que a
> outra sessão estava escrevendo no arquivo. Corrigido **antes do push**: o blob do índice
> foi trocado por uma versão com só os meus hunks, e o trabalho dela seguiu intacto no
> working copy. O `git show --stat` é o que acusa isso, e ele só serve se for lido.

---

## Sessão 343 — Betbra: a casa espelho e o cupom que virava múltipla falsa

### A casa

A **Betbra** entrou na captura como **casa espelho da Bolsa de Aposta** — é a mesma
plataforma com outra marca. Medido no navegador, lendo o `src` real dos dois iframes:
rotas de casca idênticas (`/b/exchange` · `/fbook`), Exchange LayBack em
`mexchange.betbra.bet.br` (cookie, 0 parâmetros) e Sportsbook msjxk em
`prod20454-176166310.msjxk.com` (`operatorToken` na URL). **Zero inject novo, zero
formatador novo:** os dois já derivavam o endereço de `location`.

**O único bloqueio real era o `match` do manifest**, preso em `*.bolsadeaposta.bet.br` —
o `bda_inject` nunca subiria em `mexchange.betbra.bet.br`. O Sportsbook já vinha coberto
pelo curinga `*://*.msjxk.com/*`.

Volume: **403 ofertas no Exchange** (mai/2025 → set/2026, varridas em 29 chamadas com zero
erro) e 7 liquidadas + 3 abertas no Sportsbook.

### O achado: `Selections` não é a lista do que foi apostado

No Criador de Apostas (bet builder) o Sportsbook manda, dentro do MESMO array: as **pernas
soltas**, cada uma com a odd de mercado dela — que não foi apostada —, e uma entrada
**agregada** do cupom (`MarketTypeId: "QA0"`), com a odd do conjunto e os textos das pernas
concatenados por ` | `. Quem diz o que entrou é **`MappedSelections`**, uma lista de índices.

O código lia todas. Uma aposta de **4,61** virava uma múltipla de **26,72** (1,13 × 2,30 ×
2,23 × 4,61) — **sem erro nenhum, e com o P/L continuando certo**, porque a odd do bilhete
vem de outro campo. Errariam só turnover, ROI e a assinatura de stake do matcher. Mesma
família de "a stake que era do vizinho, com o P/L intacto" (s311).

Medido em **10 de 10** bilhetes: a odd bate com o produto das *mapped* em 10/10 e com o
produto de todas em **0/10**.

> **O defeito atravessou o recon da Bolsa sem aparecer.** Lá `MappedSelections` é sempre
> `[0]` com uma seleção só: as duas leituras coincidem. O caso da Bolsa fica **verde com ou
> sem a correção** — falso verde do tipo 2 do `CLAUDE.md` ("o dado sintético não exerce a
> regra"), e está escrito no cabeçalho dos dois arquivos.

**Decisões de formato**, todas contra a tela: a ordem das pernas vem do **texto agregado**
(o array traz outra ordem — o `SelectionId` da agregada é `0VS0|2|1`); a perna de um cupom
**não tem odd própria** no bloco (publicá-la seria oferecer à IA um número que parece conta
feita e não é); e o tipo virou `Criador de Apostas (bet builder — N seleções do MESMO jogo,
odd única do cupom)`, nunca "Múltipla", que mentiria em três frentes.

### O boost, que a Bolsa tinha como "não confirmado"

`ClientOdds` é a odd **com** boost e `DbTrueOdds` da agregada é a **sem**. A tela risca a
segunda e estampa a primeira (`2.89 → 3.36`). A odd que vale é a `ClientOdds` do bilhete —
200 × 3,36 = 672 = "Retorno Total" da tela. A regra global de W (`retorno ÷ stake`) absorve
o boost sozinha; o percentual **não** se deduz do `Campaigns[].Type` (1,32 e 1,16 medidos em
tipos diferentes).

### Gates

| | |
|---|---|
| Harness | **28 casos, 447 bilhetes** — verde |
| Mutação | **5 de 5 detectadas** pelo caso Betbra · **0 de 5** pelo caso Bolsa |
| `audit_sharpenup` / `audit_casas` / `audit_changelog` | sem FAIL |
| `pytest` | 826 passed / 36 skipped |
| Manifest | 0.7.10 → **0.7.11**, aviso publicado no grupo (`message_id 3380`) |

As 5 mutações confirmam por medição o que o cabeçalho do caso dizia por dedução: **a fixture
da Bolsa não protege esta regra.** Sem o caso da Betbra, a correção teria entrado parecendo
coberta.

### Duas coisas medidas antes de registrar

**A grafia.** `_CASA_DISPLAY` é retroativo, e o código já tinha duas grafias divergentes
(`import_arrudex_xlsx.py` grava `Betbra`, `import_dashboard_xlsx.py` grava `BetBra`). No
banco só existe **`Betbra`**, em todas as cinco tabelas onde `casa` é texto: 5 contas, 158
bilhetes, 1 em `casas_meta`, 23 em `correcoes`, 1 em `uso_tokens`. A decisão do Feca
("Betbra para todos") confirmou a base.

**As séries de código são por CASA, não por plataforma.** Exchange da Betbra: 7–8 dígitos.
Exchange da Bolsa: 9. Mesma plataforma, contadores independentes — **comprimento de código
não diz de que casa o bilhete é**.

### Pendente

**Validação ao vivo**, que não fecha sem o operador: recarregar a extensão, **Ctrl+Shift+R
na aba da Betbra** (recarregar a extensão não re-injeta em aba já aberta) e **F5 no
dashboard** (a casa nova não aparece no seletor numa aba que já estava aberta).

**Sem cobertura automatizada no harness, e portanto ainda dependentes de teste ao vivo:**
`SUPERBET` e `BETESPORTE` — nenhuma das duas tocada por este diff.

**Não provado nesta casa** (medido, não suposto): `lay` (403 de 403 são `back`),
cashout/Retirada, freebet, `push_win`/`push_lose`, casamento parcial no Exchange, e
`MappedSelections` com 2+ índices (múltipla de eventos diferentes).

---

---

## 1. O que estamos construindo

A base de conhecimento (masters) do scanner de bets. Camada **global** (regra única, muda devagar) + camada **por casa** (traduz cada casa para a língua global). A saída final é **TSV**.

---

## 2. Invariantes (não se quebram)

1. O app **lê** os masters, **nunca escreve** neles. Mudança de regra = diff revisado por humano + commit. Git é a porta de aprovação.
2. O arquivo de casa **traduz** a casa para a língua global; **não redefine** regra global.
3. **Cálculo é global, localização é da casa.** Ex.: "W → Retorno÷Stake" é global; "o retorno está no campo PRÊMIO" é da Superbet.
4. Nenhuma regra nova é aplicada sozinha. Propor como diff, esperar aprovação.

---

## 3. Estrutura-alvo do repo

```
/global/                 (autoridade única — 6 masters)
    MASTER_PIPELINE_2026.md
    MASTER_ESPORTES_2026.md
    MASTER_APOSTAS_2026.md
    MASTER_DESCRICAO_2026.md
    MASTER_RESULTADO_2026.md
    MASTER_OUTPUT_2026.md
/casas/                  (1 arquivo por casa — traduz, nunca redefine)
    CASA_MODELO.md         (gabarito — 15 seções)
    CASA_BET365.md
    CASA_BETANO.md
    CASA_BETESPORTE.md
    CASA_BETFAIR.md
    CASA_BETNACIONAL.md
    CASA_BOLSADEAPOSTA.md
    CASA_KINGPANDA.md
    CASA_KTO.md
    CASA_LOTTU.md
    CASA_NOVIBET.md        (plataforma própria BlueBrown — replay que ALARGA o filtro)
    CASA_PINNACLE.md
    CASA_PITACO.md         (ex-"Rei do Pitaco" — gRPC-Web/protobuf; 2 grafias, 1 manual)
    CASA_POLYMARKET.md     (por API, não IA)
    CASA_SUPERBET.md
    CASA_TIVO.md
    CASA_BETFAST.md        (espelho técnico da Tivo — mesmo motor BetConstruct)
    CASA_JONBET.md
    CASA_BETBOOM.md        (espelho técnico da Jonbet — mesmo motor BetBy/sptpub)
    CASA_VAIDEBET.md
    CASA_ESPORTIVA.md      (espelho técnico da VaideBet — mesmo motor Altenar/BIA)
    CASA_JOGODEOURO.md     (3ª casa Altenar — captura na TELA CHEIA do histórico)
    CASA_BETPIX365.md      (4ª casa Altenar — a casa NÃO chama o endpoint que ela precisa)
    CASA_ESTRELABET.md     (5ª casa Altenar — a mais lisa na tela; o gateway recusa credencial)
    CASA_STAKE.md          (mesma Kambi da KTO, mas REST próprio — captura NÃO é espelho)
    CASA_VITORIABET.md
/golden_set/
    bilhetes/              (print + TSV esperado)
/docs/                   (guias, referências, ADRs, planos VIVOS — índice em docs/README.md)
    CASOS.md               (os casos que originaram as regras do CLAUDE.md; não auto-carregado)
    HISTORICO.md           (índice) → historico/  (6 partições por faixa de sessão)
    arquivo/               (o que virou registro; índice em arquivo/README.md)
CLAUDE.md                  (regras vinculantes)
STATUS.md                  (este arquivo — estado atual + as 3 últimas sessões)
BACKLOG.md                 (tudo que está aberto)
```

**Um arquivo, uma pergunta** (invariante #10), com gate em `python tools/check_docs.py`.

Os 6 MASTER_*.md vivem em `/global/`; as **28** casas em `/casas/` (Polymarket por API, as demais por IA/texto), mais o gabarito `CASA_MODELO.md`.

---

## 4. Estado atual

- **Produto no ar** em `sharpen.bet` (dashboard + extração); deploy automático via Railway.
- **Multi-tenant:** vários donos (Feca, Fatuch, Diogo, Jonathan, Lava, LavaPessoal…) + operadores; dados isolados por `dono` no Postgres (regras de tenancy/dedup no `CLAUDE.md`). Identidade na tabela `usuarios` do Postgres via cache em memória (s233 — Fase 1 do `docs/PLANO_MULTIUSUARIO_2026.md`); os dicts de `app/auth.py` são a SEMENTE. Conta nova = 1 linha em `USUARIOS` (`app/auth.py`) + `SENHA_<USER>_HASH` no Railway (o seed leva ao banco no boot); base nasce vazia sem migration. Suspender no banco (`status`) revoga login E sessão em ≤60s.
- **Base do Feca:** migração planilha → Postgres **completa e reconciliada**.
- **Base do `LavaPessoal` (s222):** 2.877 apostas importadas do `.xlsx` pessoal do Lava (23/02 → 30/07/2026), `origem='import'`, conta `Padrão` em cada uma das 19 casas (ele não anota fornecedor). Script próprio e idempotente: `scripts/import_lavapessoal_xlsx.py` (re-rodar limpa só `origem='import'` daquele dono; captura da extensão sobrevive). **Não confundir com o dono `Lava`** — são bases distintas que só compartilham o apelido. **O P/L do dashboard não bate com a planilha de origem por desenho** (ela contabiliza em unidade; ver s222 no topo).
- **Base do `SoChutes` (s224):** 23.199 apostas all-time do tipster Só Chutes (17/09/2024 → 27/07/2026) importadas do `.xlsx`, `origem='import'`, conta `Padrão` (Bet365/Superbet/Betano; casa não informada entrou como Bet365 — decisão do Feca). **Stake em UNIDADES** (1u = 1; o P/L do dashboard é o P/L em unidades: +1.381,29u). Script idempotente: `scripts/import_sochutes_xlsx.py`. O planilhamento novo é do **bot Sharpen** (repo próprio `BOTS/sharpen-bot`, ver s223), que desde a **s251** roda 24/7 no Railway — serviço `sharpen-bot`, no mesmo projeto do app, com o estado em volume próprio. Ele escreve nesta base por `/salvar` + `/bilhetes/tipster`: **mudança no contrato dessas rotas quebra o bot em silêncio.**
- **Base do `Flurray` / tipster Fleury (s260):** 473 apostas (11/06 → 09/08/2026) importadas do `.xlsx`, `origem='import'`, conta `Padrão` em cada uma das 4 casas (Bet365, Betano, Superbet, BetMGM). Base de **nicho**: 100 % mercados de finalização no futebol. **Stake em UNIDADES** (1u = 1; P/L +122,30u sobre 447,80u de turnover). Script idempotente: `scripts/import_fleury_xlsx.py`. **⚠️ A marca é `Fleury` e o username é `Flurray`** — o `dono` é sempre o username; a ponte entre os dois é o `TIPSTERS_PUBLICOS`. Conta criada pelo próprio usuário no site e aprovada pelo Feca (Fase 2): **sem env var, sem linha em `app/auth.py`**. Página pública: **`/tipsters/fleury`** (3ª do sistema).
- **Base do `passapano` / tipster PassaTips VIP (s273):** 911 apostas (02/06 → 17/08/2026) importadas do `.xlsx`, `origem='import'`, conta `Padrão` em cada uma das 7 casas (Bet365, Betano, Betnacional, Betvip, Estrela Bet, Novibet, Suprema Bet). Base **multiesporte**: 20 esportes, de futebol e tênis a polo aquático e críquete. **Stake em UNIDADES** (1u = 1; P/L +90,20u sobre 1.102,61u de turnover liquidado). Script idempotente: `scripts/import_passatips_xlsx.py`. **⚠️ A marca é `PassaTips VIP` e o username é `passapano`** — mesmo caso do Fleury. Conta criada pelo próprio usuário no site e aprovada pelo Feca (Fase 2): **sem env var, sem linha em `app/auth.py`**. Página pública: **`/tipsters/passatipsvip`** (5ª do sistema). O planilhamento novo é do **bot Sharpen** (4º tenant, `passatips`) — **1º perfil sem visão**, porque a legenda dele já traz tudo.
- **Casas:** 28 arquivos em `casas/` (extração por IA/texto) + **Polymarket** por API.
- **Fatuch:** dashboard lê a planilha viva do LavaFatuch via Apps Script (leitura por **cabeçalho**, não por posição); coluna `Espelho` = fornecedor. Sem base no Postgres (tudo vem da planilha).
- **Captura:** extensão **SharpenUp** (moldura+Snap e robô de rolagem) no ar, pareando por código. **25 casas por API** (injetor no mundo MAIN, dado exato): Superbet, BETesporte, Betano, Betfair, Pinnacle, Bet365, KTO (Kambi, s192), Tivo (s196), VaideBet (Altenar, s210), **Betfast** (s211 — **espelho da Tivo**: mesmo motor BetConstruct, mesmo `tv_inject.js`), BetNacional, Jonbet (BetBy/sptpub, s248), **Betboom** (s250 — **espelho da Jonbet**: mesmo motor BetBy, mesmo `jb_inject.js`) **Pitaco** (s270 — plataforma própria, **gRPC-Web/protobuf binário**, replay puro) **Novibet** (s271 — plataforma própria BlueBrown, replay puro que **alarga o filtro** da tela: ela pede 24 h e só as fechadas) e **Estrela Bet** (s303 — **5ª casa Altenar**, mesmo `vb_inject.js`; a mais lisa na TELA e a única cujo gateway **recusa `credentials:"include"`**). **Dois pares de espelho, zero código duplicado** — o inject casa por caminho de API, nunca por host, e é isso que faz a casa seguinte da mesma plataforma custar registro em vez de implementação.
- **Apostas em aberto (s215):** o feed (`dashboard_rows`) carrega a aposta não liquidada marcada `resultado='ABERTA'`, `lucro=0`. Ela aparece no topo da **Minha Base** (ex-"Apostas") e tem tela própria em **Minhas Apostas › Em Aberto** (`charts/abertas.js`): KPIs de exposição, horizonte por faixa de dia, calendário por data do evento, barras por casa e por tipster, lista completa. **Nenhuma métrica a soma** — `aplicarFeed` separa `DADOS` (encerradas) de `DADOS_ABERTAS`, e Início/Extração cortam por `resultado==='ABERTA'`.
- **Modelo de extração:** Sonnet 4.6 (`config.py`).

---

## 5. Pendências

> **As pendências mudaram de casa.** Elas moram em **[`BACKLOG.md`](BACKLOG.md)**, na raiz —
> organizadas por natureza (bloqueado por humano · por amostra · decisão do Feca · dívida
> técnica medida · planos com fase aberta · não medido), com as marcas
> **VIVA / NÃO-MEDIDA / HUMANA** da varredura da s261 preservadas.
>
> Motivo: o §5 tinha **51 KB** e ficava atrás de 124 KB de changelog. Quatro arquivos
> disputavam o papel de "onde o projeto está" e três descreviam o projeto de julho. Ver
> [`docs/FAXINA_PROPOSTA.md`](docs/FAXINA_PROPOSTA.md).
>
> **Pendência nova vai para o `BACKLOG.md`, nunca para cá** (invariante #10 do `CLAUDE.md`).
> Gate: `python tools/check_docs.py`.

As três mais quentes de hoje, com o resto no `BACKLOG.md`:

1. **`apps_script/Code_LavaFatuch.gs` expõe a base do Fatuch sem autenticação nenhuma.**
   `doGet(e)` na linha 95, zero token ou segredo no arquivo — e é a fronteira que alimenta o
   `app/planilha_viva.py`, a base financeira **ao vivo** de um cliente. Qualquer um com a URL
   lê. Medido em 06/09. → `BACKLOG §4.3`, e é sessão própria.

2. **PassaTips: 3 passos humanos para fechar o buraco do #259, e a ORDEM importa.**
   Enquanto o painel do #259 estiver armado, um clique ✅ vira o `L` do dia 17 em `W`
   (`resultado` não é congelado). O `/anular #259` **apaga** a linha `Under 1.5 cartões
   Elche`, então o tipster tem de repostar **antes**. → `BACKLOG §1`.

3. **Polymarket ainda mistura `entry_odd` e `realized_odd`** (`AUDITORIA_2026 #32`).
   `_calc_odd` (`app/polymarket.py:894`) devolve um número só, e o próprio comentário da
   `:987` admite "odd de entrada, **ou** a efetiva na liquidação". É o maior risco quant
   aberto e mexe em P/L. → `BACKLOG §4.1`.

---

## 6. Rodar / produção

**App em produção:** `https://sharpen.bet/` (www.sharpen.bet → Railway)

Para rodar localmente:
```
cd app
pip install -r requirements.txt
# .env na raiz do Planilhador com ANTHROPIC_API_KEY e DATABASE_URL
uvicorn main:app --reload
# Abrir http://localhost:8000
```

---

## 7. Workflow

- **Backup antes de editar** — sempre em `Planilhador/Backups/<nome-descritivo>/`. Nunca usar `FDC Capital/Backups/` (é compartilhada por outros projetos da empresa).
- Arquivos completos, nunca diffs parciais.
- Uma mudança por etapa aprovada.
- Atualizar este STATUS.md ao fim de cada etapa.
- Projeto tem git + GitHub (`flrcarvalho/sharpen`, renomeado de `extrator` na sessão 129). Deploy automático via Railway conectado ao GitHub — push dispara deploy.
