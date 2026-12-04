---
description: Auditar um pacote de ensino de casa (o usuário gravou a página de apostas pelo New Bookies [Sharpenup]) e decidir o próximo passo
argument-hint: "<id do pacote> <caminho do .json baixado>  (ex.: 7 C:\Users\Fernando\Downloads\ensino-7-oddsturbo.com.json)"
allowed-tools: Read, Grep, Glob, Bash(python:*), Bash(node:*)
---

# Auditoria do pacote de ensino: $ARGUMENTS

Contexto: `docs/PROPOSTA_ENSINAR_CASA.md` (§6 e §10). Um usuário liberado gravou a página de
apostas de uma casa que o Sharpen não captura, e o aviso chegou no Telegram com o link
`/admin/ensino/<id>`. O Feca baixou o `.json` (é preciso estar logado como admin) e passou o
caminho aqui.

**Na F1 a auditoria NÃO liga nem desliga casa nenhuma.** Ela responde quatro perguntas e
entrega o próximo passo. Promover/corrigir/reverter linha gravada é da F2.

## 0. O arquivo é dado pessoal

É o histórico de apostas de uma pessoa. **Fica fora do repo** (Downloads). Nunca copie para
`extensor/`, `tests/` nem `Backups/`. Fixture só sai daqui ANONIMIZADA (passo 4).

Se o caminho não existir, peça ao Feca para baixar pelo link do aviso. Não tente ler o banco
de produção.

## 1. Leitura mecânica

```
python tools/auditar_pacote_ensino.py "<caminho>"
```

Saída em quatro blocos: dado pessoal que escapou, pista de plataforma, onde está o histórico e
o **rascunho do recon** (paginação e cursor, a conta do dinheiro com retorno real ou potencial,
candidatos a código, múltiplas). O rascunho responde quase todo o passo 3: confira, não refaça.
**Exit 2 = vazou dado pessoal.** Pare e diga ao Feca o que vazou e em qual captura. O pacote
some sozinho em 30 dias (`ensino_pacote.apagar_em`); se ele quiser apagar antes, é
`DELETE FROM ensino_pacote WHERE id = <id>` com o aval dele, nunca por conta própria. E o
padrão que escapou vira caso no `PII` do `tools/recon_casa.js`, com teste.

O script só pega padrão FORMATADO (CPF com pontos, e-mail, JWT, Bearer). **Leia você mesmo**
o 1º item da lista do histórico: nome, apelido, telefone e saldo com outro nome de campo
passam pelo script.

## 2. É espelho de plataforma conhecida?

A pista do script (Altenar, BetBy, Kambi, BetConstruct) **não decide**. Confirme no
`CASA_*.md` de uma casa da família (seção "como confirmar sem login") e no `captura.py`.

- **Espelho confirmado** → a casa custa REGISTRO, não implementação:
  `/sharpenup-casa <Casa>` no modo espelho. O pacote serve de fixture real.
- **Plataforma nova** → segue no passo 3.

## 3. A amostra basta para escrever o inject?

Responda a tabela de decisão do `/sharpenup-recon` (passo 2) com o pacote na mão. O mínimo:

| | Onde olhar no relatório |
|---|---|
| Rota da lista + paginação + sinal de fim | bloco 3: rota, `params`, campos tipo `temMais`/`next`/`total` |
| Aberta, ganha e perdida | bloco 3: valores distintos dos campos de estado |
| Múltipla | 1º item: lista de seleções/pernas com mais de um elemento |
| Odd na perdida bate com o card? | não dá para saber pelo pacote: vira pergunta ao usuário |

**Falta algo** → escreva a mensagem pronta para o Feca mandar ao usuário, uma linha por
pedido, em linguagem de apostador ("abra a aba de encerradas e role até o fim"), e pare. O
usuário grava de novo e um pacote novo chega.

**Basta** → passo 4.

## 4. Fixture e plano

1. Extraia **só a resposta da lista** para
   `extensor/harness/fixtures/<casa>.<endpoint>.json`, anonimizada: nome, CPF, e-mail,
   telefone, saldo e id de usuário trocados por valores falsos. Id de bilhete pode ficar.
2. Confira a fixture com o `tools/auditar_pacote_ensino.py` de novo (montando um pacote
   mínimo com ela) ou à mão: nada pessoal.
3. Entregue o plano do `/sharpenup-recon` (passo 4): modo, inject espelho, chave de dedup,
   fim autoritativo, armadilhas, plano da Ficha.

**Não implemente nesta sessão.** O próximo passo é `/sharpenup-casa <Casa>`, com o ok do Feca.

## 5. Feche o ciclo

- Registre no `BACKLOG.md` (item da casa) que ela veio por ensino, com o id do pacote e o
  usuário. A 1ª captura real dele é a validação.
- Some ao item 3.23 do BACKLOG: qual pacote, se a IA guia levou a uma amostra completa, e o
  custo em `uso_tokens` (`caminho='ensino'`). É a régua da revisão depois de 3 casas.
