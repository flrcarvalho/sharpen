# CASA_IVIBET
## Camada de tradução — Ivibet → padrão global (FDC Capital)

> Este arquivo descreve **apenas** as particularidades da Ivibet.
> Toda regra de estrutura, taxonomia, descrição, resultado e **cálculo** de odd vive nos masters globais. Este arquivo **traduz**; não redefine.
> **Cálculo é global, localização é da casa.**
>
> Autoridades globais: `MASTER_OUTPUT_2026`, `MASTER_ESPORTES_2026`, `MASTER_APOSTAS_2026`, `MASTER_DESCRICAO_2026`, `MASTER_RESULTADO_2026`, `MASTER_PIPELINE_2026`.
> Saída final: **TSV** (ver `MASTER_OUTPUT_2026`).
>
> **A Ivibet é ESPELHO da Vave** (mesma plataforma `softlabs`, mesma API, mesmo inject e mesmo
> formatador), como a [`20bet`](CASA_20BET.md). O que é do motor está em [`CASA_VAVE.md`](CASA_VAVE.md).

---

> ⚠️ **CAPTURA NÃO VALIDADA (s487, 30/12/2026).** A casa entrou no SharpenUp pelo **ensino**: o
> Jonathan gravou o histórico com o New Bookies [Sharpenup] (pacotes #14 e #15), com 8 apostas (5
> abertas, 2 ganhas, 1 cashout). A validação é a **1ª captura real** (§14).

## 1. Identidade

- Casa canônica: `Ivibet` · sites: `ivi-betwins.com` (o da gravação, logado) e `ivibet.com` (mesmo
  app e mesma API, medido sem login). Histórico em **Perfil → Histórico de apostas**
  (`/br/cabinet/betting-history`).
- Moeda: a da **conta** (`currency: "BRL"` na amostra).
- Plataforma `softlabs` (app `ivimain`). API em `platform.<host da casa>`. Família `vv`.
- `Parceiro` / `Tipster`: não preenchidos na extração — vêm do workspace da app.

> **Grafia (s487):** `Ivibet`, a da marca (`<title>` do site). Medido em 30/12/2026: a base não
> tinha a casa em `parceiros`, `casas_meta` nem `bilhetes`. Chave `IVIBET`.

### 1.1 Prova do espelho

| Prova | Ivibet | Vave / 20bet |
|---|---|---|
| Lista | `GET platform.<host>/api/v2/bet/history?page&from&till&limit&lang` | idem |
| Resposta | `data.bets.{bets,events,competitors,leagues,sports,…}` | idem |
| Dicionários | `/api/market-descriptions/get-all-markets/pt` e `…/get-all-outcomes/pt`, sem login | idem |
| Auth | `authorization` + `client-timezone` | idem (Bearer) |

> **Suposição, não medida:** o Bearer em `localStorage.customer.token`, como nas irmãs (o gravador
> apaga credencial). Se não estiver lá, o inject aprende o header da própria página.

---

## 2. Modo de ingestão e layout

**Captura por API + replay** (SharpenUp · `extensor/vv_inject.js`, compartilhado), igual à
[`CASA_VAVE §2.1`](CASA_VAVE.md#21-modo-de-ingestão). `total` é o número de **páginas**.

**Ficha:** adaptador `vv`: **8 de 8** crus do pacote aceitos. `IVIBET` está em `CASAS_COM_FICHA` e em
`PRINT_LIBERADO` até a 1ª captura ser conferida.

---

## 3. ID do bilhete

- **Numérico de 8 dígitos** (`18317419`), o `id` do bilhete.
- Suposição: é o `#` do card, como nas irmãs. `couponId` é outro número e não vai para o marcador.

---

## 4. Data

**A coluna Data é a do EVENTO** (perna mais recente): `events[].ts` (unix UTC) em São Paulo. A
colocação é o `ts` do bilhete.

---

## 5. Status e Resultado

A régua é a da [`CASA_VAVE §5`](CASA_VAVE.md#5-status-e-resultado). O que a Ivibet mostrou:

| `status` | Leitura | Código |
|---|---|---|
| `0` (5) | Em aberto | *(vazio — não liquidar)* |
| `2` (2) · `winFull` = stake × odd | Ganhou (150 × 2,2 = 330) | `W` |
| `8` (1) · cashout | Encerrada com saque (§7) | `W` ou `V` |

`1` (perdida) e `3` (devolvida) voltaram vazias no filtro da tela: valem as leituras das irmãs.

---

## 6. Boost / promoção

A home oferece odds turbinadas. `bonusAmount` = 0 nos 8. Se vier, `Bônus da casa:` no bloco.

---

## 7. Cashout

**A 1ª amostra da família.** `18312049`: múltipla de 2, 150 @ 4,34, sacado **112,55**. O bilhete e as
duas pernas ficam em `status` **8**, e o valor aparece igual em `win`, `winFull` e `betCashoutAmount`
(`realProfitCashout` 37,45 = o prejuízo, sem sinal).

Regra global (`MASTER_RESULTADO §5.1.2` e `§5.6`): ≠ stake → `W`, odd = retorno ÷ stake; = stake →
`V`. Fora desse formato o bilhete sobe "a conferir". O objeto `cashout` da aberta (`amount: 144.5`) é
a **oferta**, não dinheiro.

---

## 8. Bônus

`freebetAmount` = 0 nos 8. Se vier, `Freebet incluído:` no bloco (o rótulo que o servidor lê).

---

## 9. Mapa de mercados (Ivibet → `Aposta` global)

O dicionário `/pt` vem em português **de Portugal**. Só os vistos no pacote:

| Ivibet exibe (mercado) | Aposta global |
|---|---|
| `Handicap (incluindo prolongamento)` (basquete) · `Handicap` (futebol) | Handicap |
| `Total` (handebol) · `<time> total` (futebol) | Gols |
| `Vencedor (incluindo prolongamento)` (basquete) | ML |
| `Cantos 1x2` (futebol) | Escanteios |

> `Cantos` = escanteios. Esportes: `Basquetebol` = Basquete, `Andebol` = Handebol.

---

## 10. Stake

Campo `amount`, na moeda da conta.

---

## 11. Odds

- **A odd do bilhete é `value`**, já o produto das pernas (2,18 × 1,99 = 4,34).
- **W:** `retorno ÷ stake`. Odd **nunca** truncada; decimal com vírgula.

---

## 12. Ruído a ignorar

O mesmo da [`CASA_VAVE §12`](CASA_VAVE.md#12-ruído-a-ignorar).

---

## 13. Pegadinhas (resumo rápido)

1. **Espelho da Vave**: o que mudar no motor muda nas três (`vv_inject.js`, `formatTicketVV`).
2. **Domínio alternativo**: a API é `platform.` do host da aba. Host novo exige o manifest.
3. **`cashout.amount` na aberta é oferta** (§7).

---

## 14. Validações específicas

- [ ] A conta foi cadastrada na moeda da carteira antes da 1ª captura.
- [ ] O código do card é o `id` de 8 dígitos (§3).
- [ ] Contagem capturada == total da lista sem filtro no período.
- [ ] **1ª perdida:** entra como `L`, com a odd do card.
- [ ] Cashout: `W` com odd = sacado ÷ stake.

---

## 15. Exemplos golden (bilhetes reais)

Pacote de ensino #15 (30/12/2026): `extensor/harness/fixtures/ivibet.history.json` (times
**fictícios**, `userId` zerado), `ivibet.dicionarios.json` e `ivibet.cru.json`.

| ID | Tipo | Status | Stake | Odd | Retorno |
|---|---|---|---|---|---|
| `18304428` | Simples | ganha | 150 | 2,2 | 330 |
| `18304420` | Simples | ganha | 150 | 2,22 | 333 |
| `18312049` | Múltipla 2 | cashout | 150 | 4,34 | 112,55 |
| `18317419` | Simples | aberta | 150 | 2,72 | potencial 408 |

---

## Feedback para a camada global / MODELO

1. A amostra de um espelho pode ensinar o motor inteiro: o cashout medido aqui passa a valer na
   Vave e na 20bet.
