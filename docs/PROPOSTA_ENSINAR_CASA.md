# PROPOSTA: o usuário ensina a casa nova ao Sharpen

> **Estado (03/12/2026): F1 NO AR, agora como extensão À PARTE: o New Bookies [Sharpenup]** (§10).
> **Estado anterior (02/12/2026): F1 no ar (deploy `161b172`), skill de auditoria pronta.** Desenhada com o Feca na conversa de
> 02/12, a partir dos pedidos de 99play e OddsTurbo feitos por usuários que têm conta
> nelas (a gente não tem). A F1 (§9) foi implementada e foi ao ar no mesmo dia (`/ensino/status`
> respondendo em produção às 15h).
>
> **Nome: "ensino", nunca "semente".** `semente_log`/`semente_recusa` já são a semente do
> dicionário da Ficha; o pacote gravado é um **pacote de ensino** (`ensino_pacote`).
>
> **Decisões do Feca (02/12/2026), que não se reabrem sem ele:**
> 1. Não mexer no SharpenUp de todos. A ferramenta é um **build especial** para poucas
>    contas liberadas (Gabriel, Arruda, Jonathan, na largada).
> 2. A casa ensinada **vai direto para produção**, para quem ensinou, no mesmo dia.
> 3. Cada pacote de ensino novo gera **aviso no Telegram do Feca**, e ele pede a auditoria aqui.
> 4. Custo se avalia **depois de 3 casas**. A IA trabalha uma vez por casa, na montagem.
> 5. (03/12/2026) **Nada no SharpenUp normal, e ninguém desinstala nada.** A ferramenta é
>    uma extensão separada, com nome próprio, **New Bookies [Sharpenup]**: *"esse modelo é só
>    para algumas pessoas, é especial"*. O build especial do dia 02 (o SharpenUp inteiro com o
>    gravador em cima) pedia para tirar o SharpenUp antes, porque duas cópias misturam inject.

---

## 1. A dor

Casa nova exige alguém logado nela. Quem tem a conta é o usuário, e o caminho de hoje
pede dele F12, Network e "Copy response", ou o coletor de console
([`GUIA_RECON_TESTER.md`](GUIA_RECON_TESTER.md)). Funciona, mas:

- depende de uma sessão nossa para virar casa, e o usuário espera dias;
- o usuário não sabe se a amostra que mandou basta (faltou ganha? faltou múltipla?), e
  a gente só descobre no meio da implementação.

## 2. O que já existe e é reaproveitado

| Peça | Onde | O que dá de graça |
|---|---|---|
| Coletor de recon | [`../tools/recon_casa.js`](../tools/recon_casa.js) | gancho de `fetch`/XHR, apagar valor de header de credencial, varredura de PII por nome (com geolocalização), ruído de analytics, pista de rota de aposta, tetos de tamanho |
| Pipeline de bloco | `extensor/content.js` → `/extrair` → `/salvar` | a IA já traduz bloco de texto em TSV; os gates determinísticos já leem `[Código: ]`, `Stake:` e o retorno |
| Veredito do dinheiro | `repository._veredito_do_retorno` | prova `W/L/V/HW/HL` pelo retorno, sem ler rótulo |
| Aviso ao Feca | `TELEGRAM_ALERTA_*` (`app/main.py`, `app/aviso_diario.py`) | canal pronto, sem bot nem variável nova |
| Medição de custo | `repository.registrar_uso(..., caminho=)` | D50: nada gasta sem ser medido |
| Lixeira | `repository._mover_para_lixeira` | reverter uma casa ensinada sem soft-delete |

## 3. O fluxo

1. **Ensina.** Numa casa que o SharpenUp não reconhece, o New Bookies mostra
   "Ensinar esta casa". O usuário lê o que vai ser gravado (as três frases do
   `GUIA_RECON_TESTER`) e liga.
2. **Grava, guiado.** O gancho do `recon_casa.js` grava. A cada resposta nova, a IA olha
   o que chegou e diz o próximo passo ("achei 12 bilhetes, todos perdidos; abra
   Encerradas e procure uma ganha"; "falta uma múltipla"; "isso é do cassino, ignore").
   A gravação para quando a amostra cobre aberta, W, L e múltipla, ou quando ele clica
   "Terminei".
3. **Monta a configuração.** A IA propõe o mapeamento: rota da lista, paginação, sinal de
   fim, e onde ficam id, data do evento, stake, odd, retorno, status cru e pernas.
4. **O usuário confere.** A tela mostra 5 bilhetes traduzidos ao lado do que a casa
   exibe, e ele confirma um por um. Ele é o gabarito: está com a casa aberta.
5. **Liga.** Um inject genérico lê a configuração e escreve cada bilhete como **bloco**
   no formato que o `/extrair` já conhece. A IA de sempre traduz. A casa passa a
   capturar só para quem ensinou.
6. **Avisa.** Chega no Telegram do Feca:
   > 🎓 Casa ensinada: oddsturbo.com. Por: arrudex · 23 respostas gravadas, 2 com cara de
   > aposta. Pacote #7, com o link de download do admin. (Texto real: `ensino.texto_aviso`.)
7. **Audita.** O Feca pede "audita o pacote de ensino #7" e a skill de auditoria (§6)
   devolve um de três vereditos.

## 4. As quatro travas (por que dá para ir direto à produção)

O risco de produção direta não é custo, é **dado errado entrando calado**: mapeamento que
troca retorno por odd planilha sem erro, e o P/L do usuário fica errado.

1. **Conferência humana antes de ligar** (passo 4). Sem os 5 "confere", não liga.
2. **O dinheiro confere sozinho.** Todo bilhete passa pelo veredito do retorno. Se não
   fecha, não liquida: sobe como "a conferir".
3. **Rótulo desconhecido não vira resultado.** Status que a configuração não mapeou fica
   aberto, com aviso. Vale a rede do `CLAUDE.md`: resolvido, rótulo desconhecido e P/L
   exatamente 0 ⇒ `V`. Nunca `W`/`L` inferido.
4. **Toda linha leva a etiqueta do ensino.** Casa ensinada errada sai em bloco (para a
   lixeira) e é recapturada com a configuração corrigida.

## 5. Onde cada peça mora

| Peça | Onde | Observação |
|---|---|---|
| Ensinar + gravar + guia | New Bookies [Sharpenup], extensão à parte | só o gravador; sem captura, por isso convive com o SharpenUp |
| Inject genérico | a decidir na F2 | o New Bookies não captura; a casa ensinada roda no SharpenUp | lê a configuração como **dado**; código remoto é proibido no Manifest V3, configuração não |
| Configuração da casa ensinada | Postgres, servida por rota | uma por casa, versionada |
| Amostras cruas | tabela isolada, só admin lê | apagadas na auditoria ou em 30 dias |
| Liberação de conta | `/admin` | o servidor recusa gravação de conta não liberada: o .zip vazado não serve para nada |
| Chamada da IA guia | servidor | `registrar_uso` com `caminho='ensino'` |

**Um ensino por casa.** Se outro usuário tentar ensinar casa com pacote ainda não
auditado, ele entra no mesmo ensino. Duas configurações disputando a mesma casa é o
caso a evitar.

## 6. A auditoria (`/sharpenup-ensino`, skill a criar)

1. Conferir o mapeamento contra as amostras cruas, campo por campo.
2. Rodar o veredito do retorno em toda linha já gravada com a etiqueta e listar o que
   não fecha.
3. Listar os rótulos não mapeados e quantas linhas estão presas neles.
4. Checar se é **espelho de plataforma conhecida** (Altenar, BetBy, BetConstruct,
   Kambi): aí vira registro normal e sai do genérico.
5. Ler as amostras atrás de PII que a varredura por nome não pegou.

**Vereditos:** **promover** (vira casa oficial: `CASA_*.md`, inject, harness e gates, via
`/sharpenup-casa`); **corrigir** (ajusta a configuração e reprocessa só a etiqueta);
**reverter** (linhas da etiqueta para a lixeira, ensino desligado).

## 7. O que fica de fora

- **A IA escrever inject e ele ir ao ar.** Código sem revisão no navegador de cliente
  fura o invariante "mudança = diff revisado + aprovação humana".
- **Casa que não é REST com JSON** (gRPC-Web como a Pitaco, WebSocket, detalhe do
  bilhete numa segunda chamada). O gancho grava, mas o inject genérico não sabe ler: a
  casa ensinada nasce só como amostra, e a casa segue pelo caminho de sempre.
- **Liberar para todos.** Só depois de 3 casas ensinadas, auditadas e limpas.

## 8. Decisões em aberto

| # | Pergunta | Proposta |
|---|---|---|
| D1 | Onde mora a etiqueta do ensino em `bilhetes` | coluna própria. `origem` decide escrita no UPSERT (`_ORIGEM_AUTORITATIVA`) e não deve ganhar um terceiro sentido; medir antes |
| D2 | A IA guia roda a cada resposta ou por lote | **F1: sob demanda**, botão "O que falta gravar?". Uma chamada por clique; lote automático fica para quando houver painel na página |
| D3 | Mascarar PII antes de subir | **F1: sim, na página**, pelo próprio `recon_casa.js` (credencial e identidade por nome de campo) |
| D4 | O que o usuário ganha por ensinar | em aberto (só a casa, crédito, prioridade) |
| D5 | Distribuição | **F1: .zip manual** do New Bookies, gerado por `python tools/build_newbookies.py` |

## 9. Fases

1. **F1. Gravar guiado, sem ligar casa.** Build especial + gancho do `recon_casa.js` +
   IA guia + pacote na fila do `/admin` + aviso no Telegram. A casa ainda é feita por
   sessão nossa. Já tira o F12 da mão do usuário e mede se a guia funciona.
2. **F2. Configuração + inject genérico + as 4 travas + etiqueta.** A casa liga no mesmo
   dia, para quem ensinou.
3. **F3. Skill de auditoria e os três vereditos.**
4. **Revisão com o Feca depois de 3 casas ensinadas:** custo medido no `uso_tokens`, quantas
   eram REST simples, quantas viraram espelho, quantas precisaram de correção.

## 10. A F1 como ficou (02/12/2026)

| Peça | Onde |
|---|---|
| Rotas `/ensino/status`, `/ensino/guia`, `/ensino/enviar`, `/admin/ensino/{id}`, `/admin/usuarios/{u}/ensino` | `app/ensino.py` (uma linha de registro no `main.py`; isenção de CSRF em `_CAPTURA_ISENTAS`, com a origem conferida na própria rota: só `chrome-extension://` ou o site) |
| Conta | o **login do sharpen.bet** no mesmo Chrome (cookie de sessão), desde 03/12. Sem pareamento: o código é de uma conta de casa, e parear de novo derrubaria o SharpenUp dela |
| `usuarios.ensina_casa` e `ensino_pacote` (retenção de 30 dias, purga no próximo envio) | `app/database.py` |
| Botão "Liberar ensino" / "Cortar ensino" | `/admin`, ao lado do "Ligar bot" |
| Gravador: `esboco()`, `exportar()`, `contagem()` | `tools/recon_casa.js` (o roteiro de console segue igual) |
| Extensão New Bookies [Sharpenup] (manifest, popup) | `newbookies/`; permissões só `activeTab`, `scripting` e host no `www.sharpen.bet` |
| Zip (`dist/newbookies-<versão>.zip` e a pasta `dist/newbookies/`) | `tools/build_newbookies.py`, que junta `newbookies/` + `tools/recon_casa.js` + a marca do `extensor/` (css e ícones) e recusa content script, background, inject e host além do site |
| Gates | `tests/test_ensino.py` + `tests/js/ensino_esboco.mjs` (18 mutações em 02/12; 9 em 03/12 no login e no build; todas detectadas) |

**Como usar:** liberar a conta no `/admin` → `python tools/build_newbookies.py` → mandar o zip
com o roteiro do `GUIA_RECON_TESTER` → a pessoa instala **ao lado** do SharpenUp, entra no
sharpen.bet no mesmo Chrome, abre a casa, clica em "Ensinar esta casa", navega, pergunta "O que
falta gravar?" até a IA dizer que está pronto, e envia. O aviso chega no Telegram com o link do
pacote; a casa segue por `/sharpenup-recon` → `/sharpenup-casa`.

**F3, parte que não depende de F2 (02/12/2026):** a skill `/sharpenup-ensino` e o
`tools/auditar_pacote_ensino.py` (dado pessoal que escapou, pista de plataforma, onde está o
histórico; `tests/test_auditar_pacote_ensino.py`, 8 mutações, 8 detectadas). Os vereditos
promover/corrigir/reverter continuam esperando a F2, que é quem grava linha.

**O que a F1 não provou:** a extensão rodando de verdade (só a prévia do popup e o gravador
em VM), a qualidade da orientação da IA (precisa de usuário real) a seção "gravando" do popup
(a prévia mostrou só o estado inicial). O DDL foi provado pelo deploy: o `/healthz` só
responde depois do `init_db`.

> Primeiro candidato natural: a **OddsTurbo** (plataforma própria, REST no mesmo
> domínio, `apostas?aba=aberto` e `apostas?aba=resolvidas&page=N`). Ela está sendo feita
> à mão em 02/12/2026, o que dá o gabarito para comparar com o que o ensino teria
> produzido.

---

VERSÃO: 2026
ATUALIZADO: 2026-12-02 (proposta inicial, conversa com o Feca)

## 11. Rumo à automação total (decisão do Feca, 04/12/2026)

> *"A ideia é a cada nova bookie aprender e se preparar pra uma full automatização futura."*

Cada casa ensinada deixa duas coisas: a casa no ar e **um passo a menos de trabalho manual** na
próxima. A régua é o que a sessão ainda deduz à mão a partir do pacote.

| # | Casa (pacote) | Tipo | O que foi manual | O que virou automático |
|---|---|---|---|---|
| 1 | Velvetspin (#1, Gabriel) | espelho Altenar | reconhecer a família pelo gateway | pista de plataforma no auditor (já existia) |
| 2 | Chute da Sorte (#2, Gabriel) | plataforma própria, REST + cursor | paginação, conta do dinheiro, candidatos a código, múltipla | **rascunho do recon** no `tools/auditar_pacote_ensino.py` (§4 da saída, 6 mutações) |

**Os próximos degraus**, na ordem em que o trabalho manual aparece:

1. **Código no card.** O pacote não mostra a TELA, então o código do card é sempre pergunta ao
   usuário. Próximo: o New Bookies pede, no fim da gravação, para abrir um bilhete, e grava o
   texto visível do card junto (sem print); o auditor casa o candidato a código com o texto.
2. **Espelho registrado sozinho.** Família conhecida (Altenar, BetBy, BetConstruct, Kambi) custa
   só registro: os 12 pontos são mecânicos e já têm molde (`42a24c4`, `7f0cce3`). Próximo: um
   script que gera o diff do registro a partir do host e da grafia da base.
3. **Inject genérico REST + cursor/página.** A Chute da Sorte é o 1º caso de lista REST no
   mesmo domínio, só cookie, com cursor. Com mais um ou dois iguais, o inject vira configuração
   (rota, parâmetro de cursor, chave de fim, campo de código) lida como DADO, que é a F2.
4. **Adaptador da Ficha a partir da conta do dinheiro.** O rascunho já acha `retorno = stake ×
   odd`; com o de-para de status e as datas, o adaptador simples sai de um molde.

**O que não se automatiza:** a decisão de pôr no ar (ok do Feca) e a 1ª captura real conferida
contra a tela. É ela que prova a casa; o resto é preparação.

## Atualização de 09/12/2026 (s474): o pacote se lê do banco, e o fluxo vai até produção

Decisão do Feca: "user exportou, já vai pra nossa base; aqui eu aviso pra processar e
processa até colocar a casa em produção se tiver material suficiente, se não volto no
usuário". O download por `/admin/ensino/<id>` deixou de ser passo do fluxo (a rota
continua, como cópia para humano): `tools/auditar_pacote_ensino.py <id>` lê o pacote do
banco e audita, e o aviso do Telegram diz "processa o pacote de ensino #N". Da
auditoria ao push e à prova no ar, `/sharpenup-ensino` → `/sharpenup-casa` correm sem
pausa; material insuficiente vira pergunta pronta ao usuário.
