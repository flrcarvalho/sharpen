# CASA_CHUTEDASORTE
## Camada de tradução — Chute da Sorte → padrão global (FDC Capital)

> Este arquivo descreve **apenas** as particularidades da Chute da Sorte.
> Toda regra de estrutura, taxonomia, descrição, resultado e **cálculo** de odd vive nos masters globais. Este arquivo **traduz**; não redefine.
> **Cálculo é global, localização é da casa.**
>
> Autoridades globais: `MASTER_OUTPUT_2026`, `MASTER_ESPORTES_2026`, `MASTER_APOSTAS_2026`, `MASTER_DESCRICAO_2026`, `MASTER_RESULTADO_2026`, `MASTER_PIPELINE_2026`.
> Saída final: **TSV** (ver `MASTER_OUTPUT_2026`).

---

> ⚠️ **CAPTURA NÃO VALIDADA (s473, 04/12/2026).** A casa entrou no SharpenUp **sem conta
> nossa**, pelo **ensino**: o Gabriel gravou a página de apostas com o New Bookies [Sharpenup]
> (pacote de ensino #2, `BACKLOG.md` 3.25). Tudo aqui foi medido na gravação, menos o CARD:
> ninguém leu a tela. A validação é a **1ª captura real do Gabriel** (§14).

## 1. Identidade

- Casa canônica: `Chute da Sorte` · site: `br-chutedasorte.com` (o domínio tem o prefixo `br-`).
- Plataforma **própria**: a API mora no MESMO domínio, sob `/api/` (`/api/my-slips`,
  `/api/conta`, `/api/boosts`, `/api/regras`). Nenhuma das plataformas conhecidas.
- Moeda: a API não manda; vale a da conta (cadastro).
- `Parceiro` / `Tipster`: não preenchidos na extração — vêm do workspace da app.

> **Grafia (s473):** `Chute da Sorte`, a da BASE (1 conta em `parceiros`, 1 linha em
> `casas_meta`, nenhum bilhete, medido em 04/12/2026). Nome com espaço: a chave de runtime do
> `content.js` é `chutedasorte` (o caso da Jogo de Ouro, s256).

---

## 2. Modo de ingestão e layout

**Captura por API, busca a frio só com o cookie** (SharpenUp · `extensor/cds_inject.js`). A
requisição da tela não leva cabeçalho nenhum além do cookie (medido), então o inject não espera
a tela pedir.

- `GET /api/my-slips?filtro=todos` → `{ next, items }`, 10 por página, abertas incluídas.
- Paginação por **cursor**: `next` é o `id` do último bilhete e vai em `antes=`; o fim
  **autoritativo** é `next: null` (medido: 10 + 2, a 2ª página com `next: null`).
- A tela tem os filtros `abertos`, `ganhou`, `perdeu`, `cashout`, `cancelado`, `devolvido`; o
  inject usa só `todos` e escuta os outros quando a tela os pede.
- Sem login a API devolve erro, e o inject avisa `semLogin` (o autodiagnóstico manda logar).

**Ficha:** família `cds` (`app/adaptadores/cds.py`). `CHUTEDASORTE` está em `CASAS_COM_FICHA`
e **também em `PRINT_LIBERADO`** até a 1ª captura conferida. **Não está nas 3 listas da Railway**
(`FICHA_SOMBRA_CASAS`, `FICHA_CASAS_VIRADAS`, `EXTRACAO_SEM_PENSAMENTO`); entra depois da 1ª
captura (§14).

---

## 3. ID do bilhete

- **`code`**, 8 caracteres `[A-Z0-9]` (`V5A8NSCQ`) → dedup forte por ID. O `id` numérico de 8
  dígitos (`20308470`) é o cursor da lista e sobe no bloco como "id interno".
- ⚠️ **Não conferido no card** qual dos dois a tela mostra. Assumido o `code`, como a Oddsturbo.
  Se o card mostrar o número, troque o código no inject, no adaptador e no `CODIGO_EXEMPLO`
  **antes** de qualquer print entrar na base.

---

## 4. Data

**A coluna Data é a do EVENTO** (`MASTER_OUTPUT §4`): `groups[].startsAt`, em UTC, convertido
para Brasília (`2026-12-03T21:00:00Z` → 03/12/2026 18:00). A colocação é `createdAt`.

---

## 5. Status e Resultado

O `result` da aposta, conferido pelo **dinheiro** (`payout`):

| `result` | Dinheiro | Resultado |
|---|---|---|
| `open` | `payout` null | aberta |
| `won` | `payout` = stake × `priceFinal` no centavo | `W` |
| `won` com perna `half_won`, simples | `payout` = stake × odd efetiva | `HW`, com a odd do bilhete |
| `won` com perna `half_won`, múltipla | `payout` = stake × odd efetiva (+ turbo) | `W`, odd = `payout` ÷ stake |
| `lost` | `payout` = 0 | `L` |
| qualquer | `payout` = stake | `V` (rede do dinheiro) |
| outro / não fecha | — | a conferir (o texto leva à IA) |

`status` da aposta: só `validated` medido. A perna tem `result` próprio (`won`/`lost`/
`half_won`, null na aberta).

> **Meia vitória (s483, `GX6RHZ29`, card do Gabriel):** o `result` do bilhete continua `won` e o
> `priceFinal` continua o CHEIO (5,26); só o `payout` conta a meia. A odd efetiva é o produto com
> a perna meia valendo (1 + odd) ÷ 2, em 2 casas, metade para cima: 2,20 × 1,695 → 3,73. Na
> simples `J7BP8ZE6`, 1,575 → 1,58 (225 × 1,58 = 355,50).

---

## 6. Boost / promoção

**TurboOdds (s483):** só na múltipla, `turbo` = `{percent: 5, bonus}`, percentual sobre o LUCRO.
Na aberta o `bonus` é previsão; na ganha é o creditado (`GX6RHZ29`: 475 × 3,73 + 64,84 =
1.836,59); na perdida é 0. A Ficha só aceita a ganha se a conta fechar no centavo.

`groups[].boost`/`boostPercent` vieram nulos. **Sem amostra**: o adaptador recusa.

---

## 7. Cashout

`cashoutValue` e o filtro `cashout` existem; a conta não tinha nenhum. **Sem amostra**: "a
conferir". Há `GET /api/conta/apostas/encerrar?ids=` (a oferta de encerrar), que não entra.

---

## 8. Bônus

`freeBet` e `bonusStake` existem e vieram nulos. **Sem amostra**: "a conferir".

---

## 9. Mapa de mercados (Chute da Sorte → `Aposta` global)

Mercados em português, medidos: `Resultado Final`, `Total de gols no jogo` (`Mais de 4`),
`Ambos marcam` (`Sim`). Esporte em inglês (`soccer`). Segue o global; entra aqui só o que for
confirmado.

---

## 10. Stake

`stake`, número em reais (`310`). O potencial é `payoutPotential`, que só aparece na aberta.

---

## 11. Odds

`priceFinal` (igual ao `pricePre` nas 12 medidas). Odd **nunca** truncada; na ganha ela fecha
stake × odd no centavo.

---

## 12. Ruído a ignorar

`/api/boosts` (vitrine de odds), `/api/regras`, `/api/conta` (dados pessoais, nunca entra) e
`/api/conta/bonus`.

---

## 13. Pegadinhas (resumo rápido)

1. **Captura não validada** — veio pelo ensino; a 1ª captura do Gabriel é a prova (§14).
2. **Código assumido** — `code` e não o `id`; conferir no card (§3).
3. **Sem amostra** — cashout, freebet, boost e perna anulada em múltipla vão a conferir.
4. **Domínio com `br-`** — `br-chutedasorte.com`; outro domínio exige registro novo.

---

## 14. Validações específicas

**O que a 1ª captura real precisa confirmar** (pendente, `BACKLOG.md` 3.25):

- [ ] O código do card é o `code` (8 caracteres)?
- [ ] Contagem capturada == o que o histórico mostra (abertas inclusive).
- [ ] Ganha e perdida lidas certo contra a tela.
- [ ] Botão Conectar provado em produção (`_casaConectavel('Chute da Sorte')`, com controle negativo).
- [ ] Depois disso: sair do `PRINT_LIBERADO` e entrar nas 3 listas da Ficha.

---

## 15. Exemplos golden (bilhetes reais)

Da gravação de ensino #2 (sem leitura de card):

| Código | Tipo | Stake | Odd | `payout` | Resultado |
|---|---|---|---|---|---|
| `V5A8NSCQ` | simples | 310 | 2,81 | 871,10 | W |
| `34N3WSSG` | simples | 240 | 2,98 | 0 | L |
| `UPKRKXQQ` | simples | 800 | 1,81 | — | aberta (potencial 1.448) |

---

## Feedback para a camada global / MODELO

1. Segunda casa vinda do ensino, e a primeira de plataforma nova: a gravação trouxe o caminho,
   a paginação e o dinheiro, o que antes pedia recon com o F12 na mão do usuário.
