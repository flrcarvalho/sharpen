# CASA_WEISS
## Camada de tradução — Weiss → padrão global (FDC Capital)

> Este arquivo descreve **apenas** as particularidades da Weiss.
> Toda regra de estrutura, taxonomia, descrição, resultado e **cálculo** de odd vive nos masters globais. Este arquivo **traduz**; não redefine.
> **Cálculo é global, localização é da casa.**
>
> Autoridades globais: `MASTER_OUTPUT_2026`, `MASTER_ESPORTES_2026`, `MASTER_APOSTAS_2026`, `MASTER_DESCRICAO_2026`, `MASTER_RESULTADO_2026`, `MASTER_PIPELINE_2026`.
> Saída final: **TSV** (ver `MASTER_OUTPUT_2026`).

---

> ⚠️ **CAPTURA NÃO VALIDADA (s486, 28/12/2026).** A casa entrou no SharpenUp pelo **ensino**: o
> Feca gravou o histórico com o New Bookies [Sharpenup] em 28/12/2026 (pacote de ensino #13), com
> 12 apostas (3 abertas, 1 ganha, 8 perdidas). A validação é a **1ª captura real** (§14).

## 1. Identidade

- Casa canônica: `Weiss` · site: `weiss.bet`. Histórico em `https://weiss.bet/sport/betHistory`.
- Motor: **Altenar / BIA**, cluster `altenar2`, `integration=weiss`.
- Moeda: a casa manda **`UST`** em `currency`, a sigla de 3 letras da Altenar para **USDT** (§10).
- `Parceiro` / `Tipster`: não preenchidos na extração — vêm do workspace da app.

> **Grafia (s486):** `Weiss`, a da marca (`og:site_name` do site). Medido em 28/12/2026: a base não
> tinha a casa em `parceiros`, `casas_meta` nem `bilhetes`. Chave `WEISS`.

### 1.1 Espelho das outras Altenar

Décima sexta casa do motor, medida no pacote de ensino #13 (conta do Feca, logado):

| Prova | Weiss | Betpix365 |
|---|---|---|
| Gateway | `sb2bethistory-gateway-altenar2.biahosted.com` | idem |
| Lista que a tela dispara | **só** `widgetBetHistory` (compacto) | idem |
| Detalhe | `WidgetGetBetDetails`, um por bilhete | idem |
| Resposta | `{bets, isLastPage}`, `id` de 10 dígitos | idem |

> **Ao mexer numa das Altenar, confira as outras.**

> Host registrado: `weiss.bet` (manifest, `popup.js`, `_HOSTS_POR_CASA`; subdomínio engancha). Se a
> casa trocar de domínio, a extensão **não engancha** até o host novo entrar nos três lugares.

---

## 2. Modo de ingestão e layout

**Captura por API + replay** (SharpenUp · `extensor/vb_inject.js`, compartilhado). O compacto não
traz `selections`, então ele serve só de **molde** (URL, Bearer, `integration`): o inject troca o
path e pede o `widgetExpandedBetHistory`, como na [`CASA_BETPIX365`](CASA_BETPIX365.md).

> **Suposição, não medida:** o gateway responde o **expandido** para `integration=weiss`. A gravação
> só viu o compacto. Se a 1ª captura vier com "0 bilhetes" e a tela aberta no histórico, é aqui
> que se olha primeiro.

**Ficha:** família `vb` (`app/adaptadores/vb.py`): **10 de 10** crus do pacote aceitos. `WEISS` está
em `CASAS_COM_FICHA` e em `PRINT_LIBERADO` até a 1ª captura ser conferida.

---

## 3. ID do bilhete

- **Numérico, 10 dígitos** (`5825922254`) → **dedup forte por ID**. Suposição não medida: é o mesmo
  número que o card estampa (assim nas irmãs).

---

## 4. Data

**A coluna Data é a do EVENTO** (`MASTER_OUTPUT §4`), em Brasília. `eventDate` vem em UTC e o
formatador converte: a NFL de `2026-12-28T01:20:00Z` é do dia **27**.

---

## 5. Status e Resultado

Enum do motor, regra da [`CASA_ESPORTIVA`](CASA_ESPORTIVA.md) §5. No pacote: `0` aberta, `1` ganha,
`2` perdida. A múltipla é dada como perdida **antes** de todas as pernas acabarem (perna ainda em
`0`): normal. Status desconhecido sobe cru e "a conferir".

---

## 6. Boost / promoção

Regras das irmãs ([`CASA_ESTRELABET`](CASA_ESTRELABET.md) §6). Nenhum no pacote.

---

## 7. Cashout

Regra das irmãs ([`CASA_ESTRELABET`](CASA_ESTRELABET.md) §7). `cashOutValue` em aberta é **oferta**,
nunca liquidação. Nenhum cashout no pacote (a aba veio vazia).

---

## 8. Bônus

Regra das irmãs ([`CASA_ESTRELABET`](CASA_ESTRELABET.md) §8). Nenhum no pacote.

---

## 9. Mapa de mercados (Weiss → `Aposta` global)

Segue o global e o vocabulário Altenar em **inglês** (`culture=en-GB`), como a
[`CASA_BETBLUFF`](CASA_BETBLUFF.md). Vistos: `Winner`, `Player receptions (incl. OT)`,
`Player receptions Over/Under (incl. OT)`, `Player passing touchdowns (incl. OT)`,
`Player field goals Over/Under (incl. OT)`, `Goals Over/Under (incl. OT)`, `<time> total bookings`,
`<jogador> total 180s`. O nome da seleção veio redigido no pacote e só aparece na 1ª captura.

**Esporte:** `sportTypeId` `1`, `9`, `16` e `20` já mapeados; o `34` (tênis de mesa) sobe **cru** de
propósito, como nas irmãs ([`CASA_BETAROBET`](CASA_BETAROBET.md) §9).

---

## 10. Stake

`totalStake`, na moeda da conta, com até 8 casas (`43.11865384`).

> **`UST` = USDT.** O servidor traduz (`cambio._SIMBOLO`, s486) e converte para R$ pela cotação do
> USDT. Conta cadastrada em real também converte, com aviso para corrigir o cadastro. Cadastre a
> conta em **USDT**. O bloco de texto escreve `R$` em todo dinheiro, como nas irmãs: é rótulo.

---

## 11. Odds

Regra das irmãs: odd **nunca** truncada (`13,800173`); W = `retorno ÷ stake`. Na ganha do pacote as
duas concordam: `30,55714285 × 14,76 = 451,02`.

---

## 12. Ruído a ignorar

O mesmo das irmãs Altenar ([`CASA_ESTRELABET`](CASA_ESTRELABET.md)).

---

## 13. Pegadinhas (resumo rápido)

1. **Só o compacto na tela** — o expandido é pedido pelo inject (§2).
2. **`UST` é USDT** (§10).
3. **Print liberado** — exceção ao bloqueio de print da Ficha, até a validação (§2).

---

## 14. Validações específicas

**O que a 1ª captura real precisa confirmar:**

- [ ] O expandido responde para esta casa (§2).
- [ ] Contagem capturada == o que o histórico mostra, abertas inclusive.
- [ ] O código do card é o `id` de 10 dígitos (§3).
- [ ] A stake na grade é a da casa em USDT, convertida para R$ (§10).
- [ ] Nome da seleção lido (veio redigido no pacote).
- [ ] `virada_log` da 1ª captura: pela_ficha × para_ia.
- [ ] Depois disso: sair do `PRINT_LIBERADO`.

---

## 15. Exemplos golden (bilhetes reais)

Do pacote de ensino #13 (resposta da casa, em USDT, travados em `casos/weiss.mjs`):

| Código | Status | Stake | Odd | Retorno |
|---|---|---|---|---|
| `5825922254` | ganha (W), tripla | 30,56 | 14,76 | 451,02 |
| `5831250361` | perdida (L), simples | 43,12 | 2,3 | 0 |
| `5831518642` | aberta, tripla | 30 | 13,800173 | potencial 414,01 |

---

## Feedback para a camada global / MODELO

1. 16ª Altenar registrada sem linha nova de captura; a 2ª que só dispara o compacto.
2. Primeira casa a mandar `UST`: sigla de moeda fora da tabela cala o câmbio, e a stake vira R$.
