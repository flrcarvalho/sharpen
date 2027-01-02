# CASA_BETAKO
## Camada de tradução — Betako → padrão global (FDC Capital)

> Este arquivo descreve **apenas** as particularidades da Betako.
> Toda regra de estrutura, taxonomia, descrição, resultado e **cálculo** de odd vive nos masters globais. Este arquivo **traduz**; não redefine.
> **Cálculo é global, localização é da casa.**
>
> Autoridades globais: `MASTER_OUTPUT_2026`, `MASTER_ESPORTES_2026`, `MASTER_APOSTAS_2026`, `MASTER_DESCRICAO_2026`, `MASTER_RESULTADO_2026`, `MASTER_PIPELINE_2026`.
> Saída final: **TSV** (ver `MASTER_OUTPUT_2026`).

---

> ⚠️ **CAPTURA NÃO VALIDADA (s492, 02/01/2027).** A casa entrou no SharpenUp pelo **ensino**
> (pacote #16, Jonathan, `BACKLOG.md` 3.36). É **espelho da GiroCerto**: o de-para completo está na
> [`CASA_GIROCERTO.md`](CASA_GIROCERTO.md). Aqui fica só o que é desta casa.

## 1. Identidade

- Casa canônica: `Betako` · site: `betako.space` · apostas em **Esportes → Minhas apostas**
  (`/esportes?aba=apostas`).
- Plataforma: a da GiroCerto (Next.js, API `/api/esportes/*` no mesmo domínio). Medido: mesma rota e
  as mesmas chaves do bilhete; a perna só acrescenta `homeMedia`/`awayMedia` (escudos).
- Locale pt-BR. Moeda: **real**, em centavos inteiros (`stakeCents: 15000` = R$ 150,00).
- `Parceiro` / `Tipster`: vêm do workspace da app.

> **Grafia (s492):** `Betako`, a da base. Medido em 02/01/2027: 10 bilhetes por print (30 e
> 31/12/2026), todos com código de 10 caracteres, como o `code` da API. Chave do `content.js`: `betako`.

---

## 2. Modo de ingestão e layout

Igual à GiroCerto (`gc_inject.js`, busca ativa só com o cookie, família `gc` na Ficha).

```
GET https://betako.space/api/esportes/bets
→ [ { "id", "code", "kind", "status", "stakeCents", "odds", "originalOdds", … }, … ]
```

- ⚠️ **`/perfil/apostas` é o histórico do cassino**, não o das esportivas: mostra 0 apostas com
  bilhete esportivo na conta. Foi a tela gravada no pacote #17, que veio sem amostra.
- ⚠️ **Janela de 50: suposta, não medida.** A GiroCerto só entrega os 50 mais recentes, sem paginação;
  a conta da amostra tinha 4 apostas. Por isso a casa fica em `PRINT_LIBERADO`.
- ⚠️ **`POST` na mesma URL faz aposta.** O inject só manda `GET`.

---

## 3. ID do bilhete

**`code`**, 10 caracteres `[A-Z0-9]` (`47AC4L34TH`). O `id` é UUID interno.

---

## 4. Data

Dia do EVENTO em Brasília, `legs[].startsAt` UTC → São Paulo (GiroCerto §4).

---

## 5. Status e Resultado

De-para da [`CASA_GIROCERTO.md §5`](CASA_GIROCERTO.md). Medido aqui: `won` (crédito = stake ×
`originalOdds`), `lost` (crédito 0) e `pending`.

- `pending` e `placing` duram cerca de 5 segundos (`acceptAt`), enquanto a casa confirma a aposta; depois vira
  `accepted` ou `rejected`. A da amostra (`YX6LWWACGF`) virou `accepted`. Os dois saem "em aberto".
- ⚠️ Capturar dentro desses segundos uma aposta que a casa depois **recuse** deixa uma linha aberta que
  não existe. Não medido; vale para a família.
- **Aberta vai à IA** pelo texto: o adaptador `gc` recusa aberta (`BACKLOG.md` 3.36).

O código público do site nomeia os estados do bilhete (`accepted` "Em aberto", `cashed_out` "Cashout",
`voiding` "Cancelando", `rejected` "Recusada") e os da perna (`half_won`, `half_lost`): os mesmos da GiroCerto.

---

## 6. Boost / promoção

`originalOdds` = `odds` nos 4. **Sem amostra.**

## 7. Cashout

`cashedCents` 0 e `lastCashout` nulo nos 4. **Sem amostra**: "a conferir".

## 8. Bônus

`freebet` falso nos 4. **Sem amostra.**

---

## 9. Mapa de mercados (Betako → `Aposta` global)

Mercados vistos: futebol `Resultado final` e `1x2` (o mesmo mercado com dois nomes); basquete `Vencedor (incluindo
Prorrogação)` e `Handicap alternativo (incluindo Prorrogação) -8.0`. A categoria sai do
`MASTER_APOSTAS`, sem atalho aqui.

---

## 10. Stake

`stakeCents ÷ 100`, em R$.

## 11. Odds

`originalOdds`, nunca `odds` (reescrita na liquidação: GiroCerto §11).

## 12. Ruído a ignorar

O da GiroCerto, mais `homeMedia` e `awayMedia`.

---

## 13. Pegadinhas (resumo rápido)

1. **Captura não validada** (§14).
2. **Espelho**: mudança no `gc_inject` ou no `formatTicketGC` vale para as duas casas.
3. **`/perfil/apostas` é cassino** (§2).

---

## 14. Validações específicas

**O que a 1ª captura real precisa confirmar** (pendente, `BACKLOG.md` 3.36):

- [ ] Contagem capturada == o que "Minhas apostas" mostra (abertas inclusive).
- [ ] Ganha, perdida e anulada lidas certo contra a tela.
- [ ] Os bilhetes já gravados por print não duplicam (mesmo `code`).
- [ ] Conta com mais de 50 apostas: a lista para em 50, como na GiroCerto?
- [ ] Múltipla, meia, cashout e freebet: salvar o JSON como fixture.
- [x] Botão Conectar provado em produção (`_casaConectavel('Betako')` `true`, casa inexistente `false`, 02/01/2027).
- [ ] Depois disso: decidir se sai do `PRINT_LIBERADO` (se a janela de 50 valer, fica).

---

## 15. Exemplos golden (bilhetes reais)

Da gravação de ensino #16 (`extensor/harness/fixtures/betako.bets.json`, 4 simples). Valores do JSON,
ninguém leu o card.

| Código | Mercado | Stake (R$) | Odd | Retorno (R$) | Evento (SP) | Resultado |
|---|---|---|---|---|---|---|
| `47AC4L34TH` | 1x2 | 150,00 | 2,06 | 309,00 | 30/12/2026 | W |
| `9V22NRAGMS` | Vencedor (incl. Prorrogação) | 150,00 | 1,71 | 256,50 | 30/12/2026 | W |
| `ZYWQWM4D2S` | Handicap alternativo -8.0 | 150,00 | 1,94 | 0 | 30/12/2026 | L |
| `YX6LWWACGF` | Resultado final | 10,00 | 3,40 | aberta | 31/12/2026 | aberta |
