---
description: Auditar um pacote de ensino de casa (o usuário gravou a página de apostas pelo New Bookies [Sharpenup]) e levar a casa até produção
argument-hint: "<id do pacote>  (o #N do aviso no Telegram; ex.: 7)"
allowed-tools: Read, Grep, Glob, Bash(python:*), Bash(node:*)
---

# Auditoria do pacote de ensino: $ARGUMENTS

Contexto: `docs/PROPOSTA_ENSINAR_CASA.md` (§6 e §10). Um usuário liberado gravou a página de
apostas de uma casa que o Sharpen não captura e enviou: o pacote foi para o banco, e o aviso
chegou no Telegram com "processa o pacote de ensino #N". O Feca só repassa o número.

**Vai até produção, sem parar para pedir ok** (decisão do Feca, 09/12/2026: "segue sempre até
produção"). Auditoria → fixture → `/sharpenup-casa <Casa>` → gates → commit + push. Só para
quando falta um dado que nenhuma fonte dá (passo 3) ou quando vaza dado pessoal (passo 1).
Promover/corrigir/reverter linha JÁ gravada continua sendo da F2.

## 0. O arquivo é dado pessoal

É o histórico de apostas de uma pessoa. **Fica fora do repo** (Downloads). Nunca copie para
`extensor/`, `tests/` nem `Backups/`. Fixture só sai daqui ANONIMIZADA (passo 4).

**O pacote já está no banco** (`ensino_pacote`, gravado quando o usuário envia). Não abra
o site nem peça download: `python tools/auditar_pacote_ensino.py <id>` busca o pacote pelo
`#N` do aviso (só leitura, URL do Postgres pela Railway CLI), grava
`~/Downloads/ensino-<id>-<host>.json` e audita no mesmo comando. Sem número na mão,
`python tools/baixar_pacote_ensino.py` lista os pacotes recentes. Caminho de arquivo
também é aceito, para o que já estiver em Downloads.

## 1. Leitura mecânica

```
python tools/auditar_pacote_ensino.py <id>          # ou "<caminho>"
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

**Falta algo** → antes de pedir regravação, procure no **JS público do site** (os chunks que
a página carrega, baixados com `curl` para o scratchpad e lidos com `grep`): a chamada da lista
com seus `params`, o schema (zod costuma vir inteiro) e o de-para de estado. Conta nova com 1 ou
2 apostas não tem amostra maior para dar (pacote #4, Super Beteiros), e o bundle responde
paginação e vocabulário sem conta nenhuma. Só o que nem o bundle diz (o código impresso no card,
reais × centavos) vira pergunta ao usuário, em linguagem de apostador, e **não trava a
implementação**: assuma o mais provável, escreva a suposição no `CASA_*.md` e a 1ª captura real
confere.

**Basta** → passo 4.

## 4. Fixture e plano

1. Extraia **só a resposta da lista** para
   `extensor/harness/fixtures/<casa>.<endpoint>.json`, anonimizada: nome, CPF, e-mail,
   telefone, saldo e id de usuário trocados por valores falsos. Id de bilhete pode ficar.
2. Confira a fixture com o `tools/auditar_pacote_ensino.py` de novo (montando um pacote
   mínimo com ela) ou à mão: nada pessoal.
3. Entregue o plano do `/sharpenup-recon` (passo 4): modo, inject espelho, chave de dedup,
   fim autoritativo, armadilhas, plano da Ficha.

4. **Implemente na mesma sessão:** `/sharpenup-casa <Casa>` (espelho = registro; plataforma
   nova = inject + formatador + Ficha + harness), `/sharpenup-validar`, commit + push. A casa
   entra no `PRINT_LIBERADO` até a 1ª captura real, como Velvetspin e Chute da Sorte.
   **E sai VIRADA na Ficha** depois do deploy: `python tools/audit_ficha_railway.py --aplicar`
   e a semente do dicionário (`/sharpenup-casa` Fase 6b §5). Superscore, Betbluff e
   Superbeteiros foram ao ar sem isto na s474 e pagaram IA com pensamento até a s475.

## 5. Feche o ciclo

- Registre no `BACKLOG.md` (item da casa) que ela veio por ensino, com o id do pacote, o
  usuário e a versão do SharpenUp em que entrou. A 1ª captura real dele é a validação.
- Se a casa ganha recurso novo para o tester (ele passa a poder capturar), o aviso ao grupo
  segue o `CLAUDE.md` (mensagem pronta, só envia com "pode mandar").
- Some ao item 3.23 do BACKLOG: qual pacote, se a IA guia levou a uma amostra completa, e o
  custo em `uso_tokens` (`caminho='ensino'`). É a régua da revisão depois de 3 casas.
