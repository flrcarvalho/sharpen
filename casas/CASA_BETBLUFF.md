# CASA_BETBLUFF
## Camada de tradução — Betbluff → padrão global (FDC Capital)

> Este arquivo descreve **apenas** as particularidades da Betbluff.
> Toda regra de estrutura, taxonomia, descrição, resultado e **cálculo** de odd vive nos masters globais. Este arquivo **traduz**; não redefine.
> **Cálculo é global, localização é da casa.**
>
> Autoridades globais: `MASTER_OUTPUT_2026`, `MASTER_ESPORTES_2026`, `MASTER_APOSTAS_2026`, `MASTER_DESCRICAO_2026`, `MASTER_RESULTADO_2026`, `MASTER_PIPELINE_2026`.
> Saída final: **TSV** (ver `MASTER_OUTPUT_2026`).

---

> ⚠️ **CAPTURA NÃO VALIDADA (s474, 09/12/2026).** A casa entrou no SharpenUp pelo **ensino**: o
> Feca gravou a página de apostas com o New Bookies [Sharpenup] (pacote de ensino #5). A gravação
> mediu a requisição de verdade e trouxe 17 apostas (2 ganhas, 10 perdidas, 5 abertas, todas
> triplas), que viraram a fixture do harness. A validação é a **1ª captura real do Feca** (§14).

## 1. Identidade

- Casa canônica: `Betbluff` · site: `betbluff10.io` (espelho **numerado**; `betbluff.io` é o
  domínio da marca e o valor do `integration`). O histórico fica em
  `https://betbluff10.io/en/sports?page=betHistory`.
- Motor: **Altenar / BIA**, cluster `altenar2`. O histórico vem do gateway
  `sb2bethistory-gateway-altenar2.biahosted.com`.
- `integration=betbluff.io`. Não decide a casa (§1.1).
- Moeda: **`USD`** em todas as 17 apostas do pacote (`currency`). Quem converte é o servidor,
  pela moeda do CADASTRO ([`docs/PLANO_MOEDA_POR_CONTA.md`](../docs/PLANO_MOEDA_POR_CONTA.md)):
  **cadastre a conta em USD antes da 1ª captura** (§10).
- `Parceiro` / `Tipster`: não preenchidos na extração — vêm do workspace da app.

> **Grafia (s474):** `Betbluff`. Medido em 09/12/2026: nenhuma linha com `bluff` em `bilhetes`
> nem em `parceiros`. A grafia nasce aqui; a marca escreve "BetBluff" no logo, mas sem base que
> a use, vale a caixa simples, como `Velvetspin`.

### 1.1 Espelho das outras Altenar

Décima quarta casa do mesmo motor, medida no pacote de ensino #5 (conta do Feca, logado,
09/12/2026):

| Prova | Betbluff | Velvetspin |
|---|---|---|
| Histórico | `POST .../WidgetReports/widgetExpandedBetHistory` (gateway `altenar2`) | idem |
| `integration` | `betbluff.io` | `apuesterapido4` |
| Corpo | `culture=en-AU`, `numFormat=en-GB`, `countryCode=BR`, `timezoneOffset=180`, `pageSize=10` | `pt-BR`, `pt-BR`, `BR`, `180`, `10` |
| Resposta | `{bets, isLastPage}`, `id` de 10 dígitos | idem |

**O `integration` não identifica a casa**: o `vb_inject.js` casa por **PATH** e só preserva o
`integration` aprendido no replay; no servidor, quem decide é o **host da aba**
(`captura.casa_de_host` contra o `_HOSTS_POR_CASA`). Harness: `casos/betbluff.mjs`.

> **Ao mexer numa das Altenar, confira as outras.**

> ⚠️ **Hosts registrados: `betbluff10.io` e `betbluff.io`** (manifest, `popup.js`,
> `_HOSTS_POR_CASA`; subdomínio engancha). Espelho numerado troca de número sem aviso
> (`betbluff11.io`…): a extensão **não engancha** até o host novo entrar nos três lugares e sair
> versão nova. Sintoma: "0 bilhetes" com a aba aberta no histórico. Confira primeiro o host. Os
> dois domínios respondem 403 a cliente fora do navegador (09/12/2026), então o redirecionamento
> entre eles não foi medido.

---

## 2. Modo de ingestão e layout

**Captura por API + replay** (SharpenUp · `extensor/vb_inject.js`, compartilhado). Endpoint,
abas (`statuses`), paginação (`pageNumber` até `isLastPage`) e autenticação (Bearer) idênticos à
[`CASA_ESTRELABET`](CASA_ESTRELABET.md) §2. A tela pede uma requisição por filtro:
`[1,8,21,2,4,18]` (todas resolvidas), `[1,8,21]`, `[2]`, `[4,18]` e `[0,10,3,20,17]` (abertas),
além de `GetOpenBetsCashoutValues`. A gravação viu só o **expandido**. **Não medido:** se o
gateway aceita `credentials:"include"` para este tenant e se ele devolve vazio para janela larga
([`CASA_BETREBELS`](CASA_BETREBELS.md) §2.1). O inject cobre os dois casos.

**Ficha:** família `vb` (`app/adaptadores/vb.py`), a mesma das irmãs. Nos 17 crus do pacote o
adaptador aceitou **17 de 17** (10 perdidas, 2 ganhas, 5 abertas; moeda `USD`), sem recusa.
`BETBLUFF` está em `CASAS_COM_FICHA` e **também em `PRINT_LIBERADO`** até a 1ª captura ser
conferida. **Não está nas 3 listas da Railway** (`FICHA_SOMBRA_CASAS`, `FICHA_CASAS_VIRADAS`,
`EXTRACAO_SEM_PENSAMENTO`): a virada pede cru real gravado no banco, que só existe depois da 1ª
captura.

---

## 3. ID do bilhete

- **Numérico, 10 dígitos** (`5757202546`), como em toda Altenar → **dedup forte por ID**.

---

## 4. Data

**A coluna Data é a do EVENTO** (`MASTER_OUTPUT §4`), em Brasília, como nas irmãs.
`eventDate` vem em UTC (`2026-12-10T01:30:00Z`) e o formatador converte.

---

## 5. Status e Resultado

Enum do motor, regra da [`CASA_ESPORTIVA`](CASA_ESPORTIVA.md) §5 (inclusive `status 8` = anulada).
No pacote: `0` aberta, `1` ganha (`totalWin = totalStake × totalOdds`, exato nas 2), `2` perdida
(`totalWin = 0`). A perdida traz pernas ainda `pendente` (`status 0` na seleção): a múltipla
perde na 1ª perna perdida, e isso é normal. Status desconhecido sobe cru e "a conferir".

---

## 6. Boost / promoção

Regras das irmãs ([`CASA_ESTRELABET`](CASA_ESTRELABET.md) §6). Retorno de aberta é **potencial**
(`totalWin` da aberta). Nenhuma aposta do pacote tinha `bonus` > 0.

---

## 7. Cashout

Regra das irmãs ([`CASA_ESTRELABET`](CASA_ESTRELABET.md) §7). `cashOutValue` em aberta é oferta,
nunca liquidação. Nenhum cashout no pacote.

---

## 8. Bônus

Regra das irmãs ([`CASA_ESTRELABET`](CASA_ESTRELABET.md) §8 e [`CASA_VAIDEBET`](CASA_VAIDEBET.md)).

---

## 9. Mapa de mercados (Betbluff → `Aposta` global)

Segue o global e o vocabulário Altenar já mapeado nas irmãs. ⚠️ **`culture=en-AU`: os mercados
vêm em INGLÊS** (`Total (incl. OT)`, `Points (incl. OT)`, `Winner`, `Total maps`,
`First set - total points`), ao contrário das irmãs em português. O nome da seleção veio
redigido no pacote (o gravador apaga todo campo `name`), então a linha da aposta só aparece na
1ª captura. Entra aqui só o que for **confirmado** no dado real desta casa.

---

## 10. Stake

`totalStake`, número (`40`, e uma de `36.58`). ⚠️ **O `formatTicketVB` rotula todo dinheiro
como `R$`** e não escreve a linha `Moeda:`, como na [`CASA_SPORTAZA`](CASA_SPORTAZA.md) (também
USD). O valor chega certo porque o servidor converte pela moeda do **cadastro**: conta cadastrada
em BRL grava 40 dólares como R$ 40, **sem erro**. O aviso de moeda divergente não dispara.

---

## 11. Odds

Regra das irmãs: odd **nunca** truncada (`18,293856`); W = `retorno ÷ stake` (bônus pago por fora
da odd).

---

## 12. Ruído a ignorar

O mesmo das irmãs Altenar ([`CASA_ESTRELABET`](CASA_ESTRELABET.md)), mais o
`campeon.ft-crm.com/rewards-graphql-api` (programa de recompensas) que a página chama.

---

## 13. Pegadinhas (resumo rápido)

1. **Conta em USD** — cadastre em USD antes da 1ª captura (§10).
2. **Espelho numerado** — `betbluff10.io` hoje; número novo exige versão nova (§1.1).
3. **Mercado em inglês** — `en-AU`, diferente das irmãs (§9).
4. **Print liberado** — exceção ao bloqueio de print da Ficha, até a validação (§2).

---

## 14. Validações específicas

**O que a 1ª captura real precisa confirmar:**

- [ ] Conta cadastrada em **USD** antes da captura.
- [ ] Contagem capturada == o que as abas do histórico mostram (abertas inclusive, e todas as
      páginas das perdidas: a gravação viu `isLastPage:false`).
- [ ] Nome da seleção lido (veio redigido no pacote) e mercado em inglês traduzido certo.
- [ ] Botão Conectar provado em produção (`_casaConectavel('Betbluff')`, com controle negativo).
- [ ] Depois disso: sair do `PRINT_LIBERADO` e entrar nas 3 listas da Ficha.

---

## 15. Exemplos golden (bilhetes reais)

Do pacote de ensino #5 (resposta da casa, travados em `casos/betbluff.mjs`):

| Código | Status | Stake | Odd | Retorno |
|---|---|---|---|---|
| `5753399016` | ganha (W) | 40 | 18,293856 | 731,75 |
| `5753404575` | ganha (W) | 40 | 7,920288 | 316,81 |
| `5757202546` | perdida (L) | 40 | 17 | 0 |
| `5754324518` | perdida (L) | 36,58 | 16,77561 | 0 |
| `5758079724` | aberta | 40 | 10,89 | potencial 435,60 |

---

## Feedback para a camada global / MODELO

1. 14ª Altenar registrada sem linha nova de captura.
2. Segunda casa que chegou pelo ensino, e a primeira com amostra liquidada (ganha e perdida):
   a fixture do harness é dado da própria casa, não de uma irmã.
3. Primeira Altenar com `culture` em inglês.
