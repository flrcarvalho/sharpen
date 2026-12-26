# CASA_JOGANO
## Camada de tradução — Jogano → padrão global (FDC Capital)

> Este arquivo descreve **apenas** as particularidades da Jogano.
> Toda regra de estrutura, taxonomia, descrição, resultado e **cálculo** de odd vive nos masters globais. Este arquivo **traduz**; não redefine.
> **Cálculo é global, localização é da casa.**
>
> Autoridades globais: `MASTER_OUTPUT_2026`, `MASTER_ESPORTES_2026`, `MASTER_APOSTAS_2026`, `MASTER_DESCRICAO_2026`, `MASTER_RESULTADO_2026`, `MASTER_PIPELINE_2026`.
> Saída final: **TSV** (ver `MASTER_OUTPUT_2026`).

---

> ⚠️ **CAPTURA NÃO VALIDADA (s484, 26/12/2026).** A casa entrou no SharpenUp pelo **ensino**
> (pacote #12, Feca, `BACKLOG.md` 3.33). É **espelho da Oddsturbo** (Solutiplay): o de-para está
> na [`CASA_ODDSTURBO.md`](CASA_ODDSTURBO.md) e a ficha da rota na
> [`CASA_CRAQUEVIP.md`](CASA_CRAQUEVIP.md). Aqui fica só o que é desta casa. **A gravação só tinha
> apostas abertas**: ganha, perdida e devolvida desta casa ainda não foram vistas.

## 1. Identidade

- Casa canônica: `Jogano` · site: `jogano.net` · apostas em `/minhas-apostas`.
- Plataforma **Solutiplay** (o nome está no HTML público do site): mesma API
  `/api/conta/apostas?aba=`, as mesmas 19 chaves do bilhete e 18 da perna, nenhuma nova (medido).
- Locale pt-BR. Moeda: a API não manda; vale a da conta.
- `Parceiro` / `Tipster`: vêm do workspace da app.

> **Grafia (s484):** `Jogano`, a da marca (`og:site_name` do site). A base não tinha a casa em
> tabela nenhuma em 26/12/2026 (`ILIKE '%jogano%'` em toda coluna `casa`). Chave de runtime do
> `content.js`: `jogano`.

---

## 2. Modo de ingestão e layout

Igual à Craque VIP (`ot_inject.js`, passivo + replay, aba aberta com `status=aberto&page=1`,
fim por `temMais:false`, só a página 1 vista). A aba Resolvidas veio com `bilhetes: []`. Família
`ot` na Ficha; `JOGANO` em `CASAS_COM_FICHA` e em `PRINT_LIBERADO` até a 1ª captura conferida.
Os 8 crus da gravação passam pelo adaptador sem recusa (8 abertas).

---

## 3. ID do bilhete

**`code`**, 8 caracteres `[A-Z0-9]` (`RCMY7YE3`). O `id` é UUID interno.

---

## 4. Data

Data do EVENTO, `pernas[].inicio` UTC → Brasília (Oddsturbo §4).

---

## 5. Status e Resultado

De-para da [`CASA_ODDSTURBO.md §5`](CASA_ODDSTURBO.md). Medido aqui: só `pending` (aberta), com
`actual_payout` null. As pernas também só `pending`.

---

## 6. Boost / promoção

`super_odd` falso e `boost_id` nulo nos 8. **Sem amostra.**

## 7. Cashout

A casa oferece cashout
(`/api/esportes/cashout` respondeu valor para 6 das 8 abertas), mas nenhuma aposta
encerrada foi vista. **Sem amostra**: "a conferir".

## 8. Bônus

`freebet` falso e `stake_bonus` "0.00" nos 8. **Sem amostra.**

---

## 9. Mapa de mercados (Jogano → `Aposta` global)

Futebol (`sportId` 6046): `Handicap Asiático`, `Handicap Asiático - Cartões`,
`Handicap de Escanteios`, `Linha Asiática (Gols)`, `Mais/Menos Asiático - 1º Período`,
`Mais/Menos Asiático - Cartões`, `Mais/Menos Cartões - <time>`, `Mais/Menos em Escanteios - <time>`,
`Mais/Menos em Escanteios - 1º Tempo`, `Total de Gols - <time>`. Segue o global.

**Futebol Americano (`sportId` 131506), 1ª vez na família:**
`Handical Asiático Incluindo Tempo Suplementar`, `Handicap Asiático Ao Intervalo`,
`Mais/Menos - <time>$Incluindo Tempo Suplementar`. NFL e NCAA.

> - `Handical` é erro de digitação **da casa**: é Handicap.
> - O `$` em `Mais/Menos - Northwestern Wildcats$Incluindo Tempo Suplementar` é separador da
>   casa, não moeda: é o total de pontos do time, com prorrogação.
> - Sem escudo, o adaptador `ot` grava o `sportId` cru (`131506`, `6046`) em `esporte_casa`; com
>   escudo, o nome do caminho (`american-football`, `football`). Mesmo caso da `CASA_CRAQUEVIP §9`.

---

## 10. Stake

Texto com ponto (`"200.00"`), reais.

## 11. Odds

`total_odds` arredondado a 3 casas (`RCMY7YE3`: produto
6,6125475, a casa manda `"6.613"`). Linha asiática partida vem com vírgula (`Mais de 3.0,3.5`).

## 12. Ruído a ignorar

O da Craque VIP, mais `/api/arena/cartoes`, `/api/regras`, `/api/versao` e
`/api/conta/mensagens/contagem`.

---

## 13. Pegadinhas (resumo rápido)

1. **Captura não validada**, e sem nenhuma resolvida na amostra (§14).
2. **Espelho**: mudança no `ot_inject` vale para as quatro casas Solutiplay.
3. **`Handical` e `$`** no nome do mercado de futebol americano (§9).

---

## 14. Validações específicas

**O que a 1ª captura real precisa confirmar** (pendente, `BACKLOG.md` 3.33):

- [ ] Contagem capturada == o que o histórico mostra (abertas inclusive).
- [ ] Ganha, perdida e devolvida lidas certo contra a tela (a amostra só tinha abertas).
- [ ] O `code` é o código impresso no card.
- [ ] Futebol americano lido como `Futebol Americano`, com e sem escudo.
- [x] Botão Conectar provado em produção (`_casaConectavel('Jogano')` `true`, casa inexistente `false`, 26/12/2026).
- [ ] Depois disso: sair do `PRINT_LIBERADO`.

---

## 15. Exemplos golden (bilhetes reais)

Da gravação de ensino #12 (múltiplas de 3 pernas, R$ 200, todas abertas):

| Código | Stake | Odd | Potencial | Resultado |
|---|---|---|---|---|
| `RCMY7YE3` | 200 | 6,613 | 1.322,60 | aberta |
| `UBGZVWMP` | 200 | 43,725 | 8.745,00 | aberta |
| `JUEHLZSD` | 200 | 10,2 | 2.040,00 | aberta |
