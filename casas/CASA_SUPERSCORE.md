# CASA_SUPERSCORE
## Camada de tradução — Superscore → padrão global (FDC Capital)

> Este arquivo descreve **apenas** as particularidades da Superscore.
> Toda regra de estrutura, taxonomia, descrição, resultado e **cálculo** de odd vive nos masters globais. Este arquivo **traduz**; não redefine.
> **Cálculo é global, localização é da casa.**
>
> Autoridades globais: `MASTER_OUTPUT_2026`, `MASTER_ESPORTES_2026`, `MASTER_APOSTAS_2026`, `MASTER_DESCRICAO_2026`, `MASTER_RESULTADO_2026`, `MASTER_PIPELINE_2026`.
> Saída final: **TSV** (ver `MASTER_OUTPUT_2026`).

---

> ⚠️ **ESPELHO DA CHUTE DA SORTE, CAPTURA NÃO VALIDADA (s474, 09/12/2026).** A casa entrou no
> SharpenUp **sem conta nossa**, pelo **ensino**: o Gabriel gravou a página de apostas com o New
> Bookies [Sharpenup] (pacote de ensino #3, `BACKLOG.md` 3.26). A API é a MESMA da Chute da Sorte
> (47 chaves da lista, nenhuma nova), então **tudo o que a [`CASA_CHUTEDASORTE.md`](CASA_CHUTEDASORTE.md)
> diz de §2 a §12 vale aqui**. Abaixo, só o que é desta casa. A validação é a **1ª captura real do
> Gabriel** (§14).

## 1. Identidade

- Casa canônica: `Superscore` · site: `superscore.pro`.
- Plataforma: a mesma da Chute da Sorte (própria, API sob `/api/` no MESMO domínio:
  `/api/my-slips`, `/api/conta`). Mesmos filtros da tela: `abertos`, `todos`, `ganhou`, `perdeu`,
  `cashout`, `cancelado`, `devolvido`.
- Moeda: a API não manda; vale a da conta (cadastro).
- `Parceiro` / `Tipster`: não preenchidos na extração — vêm do workspace da app.

> **Grafia (s474):** `Superscore`, a da BASE (1 conta do Gabriel em `parceiros`, 1 linha em
> `casas_meta`, 2 bilhetes por print, 2 `correcoes`, medido em 09/12/2026, uma grafia só). A chave
> de runtime do `content.js` é `superscore`.

---

## 2. Modo de ingestão e layout

**Captura por API, busca a frio só com o cookie** — o mesmo `extensor/cds_inject.js` da Chute da
Sorte, que só aceita resposta do host da aba. `GET /api/my-slips?filtro=todos` → `{ next, items }`,
cursor `antes=<id do último>`, fim autoritativo `next: null`. Medido na gravação: 2 bilhetes numa
página só, `next: null`.

**Ficha:** família `cds` (`app/adaptadores/cds.py`, o mesmo). `SUPERSCORE` está em
`CASAS_COM_FICHA` e **também em `PRINT_LIBERADO`** até a 1ª captura conferida. **Não está nas 3
listas da Railway**; entra depois da 1ª captura (§14).

---

## 3. ID do bilhete

- **`code`**, 8 caracteres `[A-Z0-9]` (`79KGCXX8`), como na Chute da Sorte. O `id` numérico de 8
  dígitos (`23437994`) é o cursor e sobe no bloco como "id interno".
- ⚠️ **O card mostra o `code` com HÍFEN no meio**: os 2 prints que o Gabriel subiu em 09/12/2026
  gravaram `79KG-CXX8` e `EB33-QKRV` (`codigo_ocr`). A captura grava o da API, **sem hífen**, como a
  Chute da Sorte, que já tem cerca de 30 bilhetes capturados assim. Consequência: as 2 linhas de print
  não dedupam por código. A `79KG-CXX8` é adotada pela Migração B' (mesma data, aposta, stake e
  odd); a `EB33-QKRV` **não** (o print gravou 08/12, o evento é 09/12 05:30 em SP) e vira par.
  Reparo: `scripts/reparar_duplicatas_codigo_ocr.py`, com ensaio e olho humano.

---

## 4. Data

**A coluna Data é a do EVENTO** (`MASTER_OUTPUT §4`): `groups[].startsAt`, em UTC, convertido
para Brasília. Jogo da madrugada cruza o dia: `2026-12-09T08:30:00Z` → 09/12/2026 05:30.

---

## 5. Status e Resultado

O mesmo de-para da `CASA_CHUTEDASORTE §5` (`result` conferido pelo `payout`). Medido aqui:
`won` com `payout` = stake × `priceFinal` no centavo (825 × 2,06 = 1.699,50; 375 × 2,4 = 900).
`status` só `validated`.

---

## 6. Boost / promoção

`turbo` nas múltiplas (5%): mesma leitura da `CASA_CHUTEDASORTE §6` (s483). `boost` e
`boostPercent` vieram nulos. **Sem amostra**: "a conferir".

---

## 7. Cashout

`cashoutValue` existe e veio nulo; o filtro `cashout` voltou vazio. **Sem amostra**: "a conferir".

---

## 8. Bônus

`freeBet` e `bonusStake` existem e vieram nulos. **Sem amostra**: "a conferir".

---

## 9. Mapa de mercados (Superscore → `Aposta` global)

Medidos: `Resultado Final` (futebol), `Total de pontos` (`Menos de 159`, basquete). Esporte em
inglês (`soccer`, `basketball`). Segue o global.

---

## 10. Stake

`stake`, número em reais (`825`).

---

## 11. Odds

`priceFinal` (igual ao `pricePre` e ao `priceSeen` nas 2 medidas). Odd **nunca** truncada.

---

## 12. Ruído a ignorar

`/api/conta` (dados pessoais e saldo, nunca entra).

---

## 13. Pegadinhas (resumo rápido)

1. **Espelho** — qualquer mudança no `cds_inject.js` ou no `formatTicketCDS` vale para as duas casas.
2. **Código com hífen no card** — a API não tem; o print tem (§3).
3. **Só 2 simples ganhas medidas** — aberta, perdida, múltipla e cashout seguem a Chute da Sorte.
4. **Captura não validada** (§14).

---

## 14. Validações específicas

**O que a 1ª captura real precisa confirmar** (pendente, `BACKLOG.md` 3.26):

- [ ] Contagem capturada == o que o histórico mostra.
- [ ] Ganha (e perdida, quando houver) lidas certo contra a tela.
- [ ] O par da `EB33-QKRV` (print × captura) reparado (§3).
- [ ] Botão Conectar provado em produção (`_casaConectavel('Superscore')`, com controle negativo).
- [ ] Depois disso: sair do `PRINT_LIBERADO` e entrar nas 3 listas da Ficha.

---

## 15. Exemplos golden (bilhetes reais)

Da gravação de ensino #3, conferidos contra o print do Gabriel (stake, odd e resultado batem):

| Código (API) | Card | Tipo | Stake | Odd | `payout` | Resultado |
|---|---|---|---|---|---|---|
| `79KGCXX8` | `79KG-CXX8` | simples, basquete | 825 | 2,06 | 1.699,50 | W |
| `EB33QKRV` | `EB33-QKRV` | simples, futebol | 375 | 2,4 | 900 | W |

---

## Feedback para a camada global / MODELO

1. Terceira casa vinda do ensino e a primeira que é espelho de uma casa que também veio pelo
   ensino: a comparação de chaves contra a fixture da irmã decidiu o espelho em uma linha.
