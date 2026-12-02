# PROPOSTA: o usuário ensina a casa nova ao Sharpen

> **Estado (02/12/2026): proposta, sem código.** Desenhada com o Feca na conversa de
> 02/12, a partir dos pedidos de 99play e OddsTurbo feitos por usuários que têm conta
> nelas (a gente não tem).
>
> **Decisões do Feca (02/12/2026), que não se reabrem sem ele:**
> 1. Não mexer no SharpenUp de todos. A ferramenta é um **build especial** para poucas
>    contas liberadas (Gabriel, Arruda, Jonathan, na largada).
> 2. A casa ensinada **vai direto para produção**, para quem ensinou, no mesmo dia.
> 3. Cada semente nova gera **aviso no Telegram do Feca**, e ele pede a auditoria aqui.
> 4. Custo se avalia **depois de 3 casas**. A IA trabalha uma vez por casa, na montagem.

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
| Lixeira | `repository._mover_para_lixeira` | reverter uma semente sem soft-delete |

## 3. O fluxo

1. **Ensina.** Numa casa que o SharpenUp não reconhece, o build especial mostra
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
   > 🌱 Semente nova: **OddsTurbo** (oddsturbo.com), ensinada por Arruda. Plataforma:
   > própria. 47 bilhetes na amostra, 31 planilhados, 2 rótulos sem mapear. `sem-0007`.
7. **Audita.** O Feca pede "audita a semente sem-0007" e a skill de auditoria (§6)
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
4. **Toda linha leva a etiqueta da semente.** Semente errada sai em bloco (para a
   lixeira) e é recapturada com a configuração corrigida.

## 5. Onde cada peça mora

| Peça | Onde | Observação |
|---|---|---|
| Ensinar + gravar + guia | build especial do SharpenUp | mesmo código, recurso ligado só para conta liberada |
| Inject genérico | build especial | lê a configuração como **dado**; código remoto é proibido no Manifest V3, configuração não |
| Configuração da semente | Postgres, servida por rota | uma por casa, versionada |
| Amostras cruas | tabela isolada, só admin lê | apagadas na auditoria ou em 30 dias |
| Liberação de conta | `/admin` | o servidor recusa gravação de conta não liberada: o .zip vazado não serve para nada |
| Chamada da IA guia | servidor | `registrar_uso` com `caminho='semente'` |

**Uma semente por casa.** Se outro usuário tentar ensinar casa com semente ainda não
auditada, ele entra na mesma semente. Duas configurações disputando a mesma casa é o
caso a evitar.

## 6. A auditoria (`/sharpenup-semente`, skill a criar)

1. Conferir o mapeamento contra as amostras cruas, campo por campo.
2. Rodar o veredito do retorno em toda linha já gravada com a etiqueta e listar o que
   não fecha.
3. Listar os rótulos não mapeados e quantas linhas estão presas neles.
4. Checar se é **espelho de plataforma conhecida** (Altenar, BetBy, BetConstruct,
   Kambi): aí vira registro normal e sai do genérico.
5. Ler as amostras atrás de PII que a varredura por nome não pegou.

**Vereditos:** **promover** (vira casa oficial: `CASA_*.md`, inject, harness e gates, via
`/sharpenup-casa`); **corrigir** (ajusta a configuração e reprocessa só a etiqueta);
**reverter** (linhas da etiqueta para a lixeira, semente desligada).

## 7. O que fica de fora

- **A IA escrever inject e ele ir ao ar.** Código sem revisão no navegador de cliente
  fura o invariante "mudança = diff revisado + aprovação humana".
- **Casa que não é REST com JSON** (gRPC-Web como a Pitaco, WebSocket, detalhe do
  bilhete numa segunda chamada). O gancho grava, mas o inject genérico não sabe ler: a
  semente nasce só como amostra, e a casa segue pelo caminho de sempre.
- **Liberar para todos.** Só depois de 3 sementes auditadas e limpas.

## 8. Decisões em aberto

| # | Pergunta | Proposta |
|---|---|---|
| D1 | Onde mora a etiqueta da semente em `bilhetes` | coluna própria. `origem` decide escrita no UPSERT (`_ORIGEM_AUTORITATIVA`) e não deve ganhar um terceiro sentido; medir antes |
| D2 | A IA guia roda a cada resposta ou por lote | por lote de ~10 s: menos chamadas, e a orientação chega a tempo |
| D3 | Mascarar PII antes de subir | sim, na extensão, reusando o `PII` do `recon_casa.js` |
| D4 | O que o usuário ganha por ensinar | em aberto (só a casa, crédito, prioridade) |
| D5 | Build especial: distribuição | .zip manual, como o SharpenUp hoje |

## 9. Fases

1. **F1. Gravar guiado, sem ligar casa.** Build especial + gancho do `recon_casa.js` +
   IA guia + pacote na fila do `/admin` + aviso no Telegram. A casa ainda é feita por
   sessão nossa. Já tira o F12 da mão do usuário e mede se a guia funciona.
2. **F2. Configuração + inject genérico + as 4 travas + etiqueta.** A casa liga no mesmo
   dia, para quem ensinou.
3. **F3. Skill de auditoria e os três vereditos.**
4. **Revisão com o Feca depois de 3 sementes:** custo medido no `uso_tokens`, quantas
   eram REST simples, quantas viraram espelho, quantas precisaram de correção.

> Primeiro candidato natural: a **OddsTurbo** (plataforma própria, REST no mesmo
> domínio, `apostas?aba=aberto` e `apostas?aba=resolvidas&page=N`). Ela está sendo feita
> à mão em 02/12/2026, o que dá o gabarito para comparar com o que a semente teria
> produzido.

---

VERSÃO: 2026
ATUALIZADO: 2026-12-02 (proposta inicial, conversa com o Feca)
