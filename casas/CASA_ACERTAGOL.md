# CASA_ACERTAGOL
## Camada de tradução — Acerta Gol → padrão global (FDC Capital)

> Este arquivo descreve **apenas** as particularidades da Acerta Gol.
> Toda regra de estrutura, taxonomia, descrição, resultado e **cálculo** de odd vive nos masters globais. Este arquivo **traduz**; não redefine.
> **Cálculo é global, localização é da casa.**
>
> Autoridades globais: `MASTER_OUTPUT_2026`, `MASTER_ESPORTES_2026`, `MASTER_APOSTAS_2026`, `MASTER_DESCRICAO_2026`, `MASTER_RESULTADO_2026`, `MASTER_PIPELINE_2026`.
> Saída final: **TSV** (ver `MASTER_OUTPUT_2026`).

---

> ⚠️ **CAPTURA NÃO VALIDADA (s481, 16/12/2026).** A casa entrou no SharpenUp **sem conta
> nossa**, pelo **ensino** (pacote #10/#11, Gabriel; esta é a #11, `BACKLOG.md` 3.23). É
> **espelho da Oddsturbo** (Solutiplay), gravada no mesmo dia que a Craque VIP. **A ficha
> completa da gravação está na [`CASA_CRAQUEVIP.md`](CASA_CRAQUEVIP.md)** (rota, paginação,
> forma da aba aberta, Ficha, esporte sem escudo) e o de-para na
> [`CASA_ODDSTURBO.md`](CASA_ODDSTURBO.md). Aqui fica só o que é desta casa.

## 1. Identidade

- Casa canônica: `Acerta Gol` · site: `acertagol.vip` · apostas em `/minhas-apostas`.
- Plataforma **Solutiplay**: mesma API `/api/conta/apostas?aba=`, as mesmas chaves (medido).
- Moeda: a API não manda; vale a da conta.
- `Parceiro` / `Tipster`: vêm do workspace da app.

> **Grafia (s481):** `Acerta Gol`, a da BASE. Medido em 16/12/2026 com `ILIKE '%acerta%'`:
> 1 conta, 1 `casas_meta`, 7 bilhetes (Gabriel, por print, no mesmo dia), 9 `correcoes`,
> 1 `uso_tokens`; uma grafia só. Chave de runtime do `content.js`: `acertagol`.

---

## 2. Modo de ingestão e layout

Igual à Craque VIP (`ot_inject.js`, passivo + replay, aba aberta com `status=aberto&page=1`,
fim por `temMais:false`, só a página 1 vista). Família `ot` na Ficha; `ACERTAGOL` em
`CASAS_COM_FICHA` e em `PRINT_LIBERADO` até a 1ª captura conferida. Os 7 crus da gravação
passam pelo adaptador sem recusa (4 abertas, 3 perdidas).

---

## 3. ID do bilhete

**`code`**, 8 caracteres `[A-Z0-9]` (`37W6C3RX`). O `id` é UUID interno.

> ⚠️ **O print de 16/12 leu UM código errado:** gravou `7LSHWHKG` para o bilhete que a API
> chama `7LSWWHKG` (o `W` virou `H`). A linha tem `codigo_ocr` ligado, então a **Migração B'**
> do UPSERT a adota quando a captura trouxer o código verdadeiro. Os outros 6 batem.

---

## 4. Data

Data do EVENTO, `pernas[].inicio` UTC → Brasília (Oddsturbo §4).

---

## 5. Status e Resultado

De-para da [`CASA_ODDSTURBO.md §5`](CASA_ODDSTURBO.md). Medido aqui: `pending` (aberta) e
`lost` com `actual_payout` "0.00" (`L`). Pernas `pending`, `won`, `lost`.

> O print de 16/12 gravou `KH6DN93S` e `7LSHWHKG` como `L`; a API, minutos antes, as mostrava
> `pending`. Quem decide é a captura: a linha do print já resolvida não volta a aberta.

---

## 6. Boost / promoção · 7. Cashout · 8. Bônus

Nenhum na amostra (`super_odd`/`freebet` falsos, `stake_bonus` "0.00"). **Sem amostra.**

---

## 9. Mapa de mercados (Acerta Gol → `Aposta` global)

Futebol (`sportId` 6046): `Handicap Asiático`, `1º Tempo - Handicap Asiático`,
`Linha Asiática (Gols)`, `Handicap - Resultado`, `Ambos Marcam`, `Gols Mais/Menos`,
`Total de Gols - <time>`, `Mais/Menos Asiático - Cartões`. Basquete (48242): `Total de Pontos`,
`1º Tempo - Handicap`, `Mais/Menos 3º Período`. Segue o global.

> `Total de Gols - <time>` traz o NOME do time no mercado: a chave do dicionário precisa
> generalizar (`{time}`, s427).

---

## 10. Stake · 11. Odds

Iguais à Craque VIP: stake em texto com ponto (`"300.00"`); `total_odds` arredondado a 3
casas (`WW54FGRN`: produto 12,371875, a casa manda `"12.372"`).

## 12. Ruído a ignorar

O da Craque VIP, mais `/api/esportes/boosts`, `/api/esportes/superodds`, `/api/cassino` e
`/api/banners` (vitrines).

---

## 13. Pegadinhas (resumo rápido)

1. **Captura não validada** (§14).
2. **Espelho** — mudança no `ot_inject` vale para as três casas Solutiplay.
3. **Código do print com erro de OCR** (§3).

---

## 14. Validações específicas

**O que a 1ª captura real precisa confirmar** (pendente, `BACKLOG.md` 3.23):

- [ ] Contagem capturada == o que o histórico mostra (abertas inclusive).
- [ ] `7LSHWHKG` (print) adotada como `7LSWWHKG`, sem duplicata; as outras 6 deduplicam pelo `code`.
- [ ] Ganha lida certo contra a tela (a amostra não tinha ganha).
- [ ] Botão Conectar provado em produção (`_casaConectavel('Acerta Gol')`, com controle negativo).
- [ ] Depois disso: sair do `PRINT_LIBERADO`.

---

## 15. Exemplos golden (bilhetes reais)

Da gravação de ensino #11 (múltiplas de 3 pernas, R$ 300):

| Código | Stake | Odd | `actual_payout` | Resultado |
|---|---|---|---|---|
| `37W6C3RX` | 300 | 48,75 | 0 | L |
| `L3N45624` | 300 | 11,34 | 0 | L |
| `WW54FGRN` | 300 | 12,372 | 0 | L |
| `6XP65WDQ` | 300 | 23,522 | — | aberta (potencial 7.056,60) |

---

## Feedback para a camada global / MODELO

1. Duas casas da mesma plataforma gravadas no mesmo dia pelo mesmo usuário: o ensino achou o
   espelho sem ninguém procurar o rodapé.
