# CASA_DONBET
## Camada de tradução — DonBet → padrão global (FDC Capital)

> Este arquivo descreve **apenas** as particularidades da DonBet.
> Toda regra de estrutura, taxonomia, descrição, resultado e **cálculo** de odd vive nos masters globais. Este arquivo **traduz**; não redefine.
> **Cálculo é global, localização é da casa.**
>
> Autoridades globais: `MASTER_OUTPUT_2026`, `MASTER_ESPORTES_2026`, `MASTER_APOSTAS_2026`, `MASTER_DESCRICAO_2026`, `MASTER_RESULTADO_2026`, `MASTER_PIPELINE_2026`.
> Saída final: **TSV** (ver `MASTER_OUTPUT_2026`).

> ⚠ **Corpo HERDADO da [`CASA_MYSTAKE`](CASA_MYSTAKE.md)** (s476, 13/12/2026). A DonBet veio pelo
> **ensino** (pacote #7, gravado pelo tester `arrudex`): o pacote prova o motor logado, mas o
> pedido do histórico não entrou nele (§1.1). Tudo abaixo que não está em §1 é a leitura da
> MyStake, que roda o mesmo motor. A 1ª captura real é o recon (§16): o que ela desmentir sai daqui.

---

## 1. Identidade

- Casa canônica: `DonBet` · marca na tela: "DONBET" (logo em caixa alta).
- Grafia **medida na base** antes do registro (s476): nenhuma variante em `bilhetes`,
  `parceiros`, `casas_meta` e `casa_config`. A grafia é a da casa nova, verbatim.
- ⚠ **Não confundir com `Donald Bet`** (`donald.bet.br`): outra casa, outra chave (`DONALDBET`).
- Domínio: `donbet.com`. De fora (curl), o Cloudflare devolve **403** para qualquer rota, inclusive
  a falsa: a prova 401 × 404 que registrou a Jack e a Locasbet **não roda daqui**. A prova é o pacote (§1.1).
- Sportsbook em `/en/sportsbook` (`/en/sportsbook/mybets` é a lista de apostas). Conta medida em
  **BRL**, navegando em **inglês** (`Express`, `Win Amount`, `Race to 5 corners`).
- **Fora do `.bet.br`**: a casa não é regulada no Brasil.
- Motor: **BetConstruct** (sportsbook v4) — o mesmo da [`CASA_MYSTAKE`](CASA_MYSTAKE.md),
  [`CASA_GOLDENBET`](CASA_GOLDENBET.md), [`CASA_JACK`](CASA_JACK.md), [`CASA_LOCASBET`](CASA_LOCASBET.md),
  [`CASA_TIVO`](CASA_TIVO.md), [`CASA_BETFAST`](CASA_BETFAST.md) e [`CASA_FAZ1BET`](CASA_FAZ1BET.md).
- `Parceiro` / `Tipster`: não preenchidos na extração — vêm do workspace da app.

### 1.1 Oitava casa do mesmo motor — provado logado, pelo pacote de ensino #7

| Prova (pacote #7, 20 respostas, 13/12/2026) | Resultado |
|---|---|
| `POST donbet.com/api/game/p/messagetosport` | **200** com a sessão (3 vezes, resposta `{"Bets":[]}`, o polling do cupom) |
| rotas irmãs da rede MyStake/GoldenBet | `getWalletsWithBonusInfo`, `getFreeSpinPopupWithGameImages`, `getUserCurrentBonus`, `getActiveLeaderBoards` |
| tela "My Bets" (prints do tester) | Status / ID `#315606856` / Date / Type `Express` / Stake / Odds / Win Amount, `Cash Out`, `Rebet` |
| bônus de odd no card | `+3%` / `+4%` ao lado do Win Amount = `RiskBonusPercent` (`CASA_MYSTAKE §6`) |

**Não provado:** o `gethistory` em si, o `Company` e o conjunto de chaves da resposta. O gravador do
New Bookies só escuta a **janela de topo** e o pedido do histórico não aparece no pacote; o
`tv_inject.js` roda em `all_frames`, então não depende disso. Consequência de engenharia:
**mesmo `extensor/tv_inject.js`, mesmo `formatTicketTV`**.

> **Ao mexer numa das oito, confira as outras.**

---

## 2. Modo de ingestão e layout

### 2.1 Modo de ingestão

**Captura por API** (SharpenUp · `tv_inject.js`), herdada da MyStake (`CASA_MYSTAKE §2.1`):
a mesma URL serve polling (o `messagetosport` pequeno é ignorado pela forma da resposta) e o
histórico vem inteiro, com `Count`, sem paginação. Família com Ficha (adaptador `tv`): a casa
nasce **virada**.

### 2.2 Tipo do bilhete declarado

Medido nos prints: a coluna "Type" diz `Express` para múltipla (a MyStake em PT diz `Expresso`);
o nº de seleções vem de `Items.length`.

### 2.3 Layout do bilhete

Lista tabular sem linha em branco entre bilhetes (prints do pacote): **nunca robô de texto**.

---

## 2.5 Campos da API (o que o inject entrega)

Herdados da `CASA_MYSTAKE §2.5` (`TicketType` 3 = freebet, `Items[].Result` 6 = meia derrota,
`FinalPosition.hisminus`, `RiskBonusPercent`, `CurrencySTR`). Conferir na 1ª captura (§16).

---

## 3. ID do bilhete

- **Numérico, 9 dígitos**, como as irmãs: `315606856` (a dupla Express de R$ 90 @ 11,18, aberta,
  lida no card do pacote). É o `CODIGO_EXEMPLO` do `audit_sharpenup`.
- Dedup forte por ID. Vai para a 11ª coluna interna (`Código`). A dedup é por (casa, parceiro, código).

---

## 4. Data

**Coluna Data do TSV = data do EVENTO da perna mais recente** (`MASTER_OUTPUT §4`):
`Items[].Game.StartTime`, a mais recente; nunca o `ActionTime` (colocação).

---

## 5. Status e Resultado

De-para do bilhete herdado das irmãs (`CASA_FAZ1BET §5`, `CASA_MYSTAKE §5`). Na tela: `Current`
(aberta), `Won`, `Lost`. `Result 6` da perna = meia derrota; o P/L vem do bilhete, e em simples
quem decide `HL` é o dinheiro.

---

## 6. Boost / promoção

Herdado da `CASA_MYSTAKE §6`: `RiskBonusPercent` é bônus de odd pago sobre o LUCRO da ganha,
fora do `WinAmount`. `retorno = WinAmount + (WinAmount − Amount) × pct`, ao centavo, metade
para cima; `odd = retorno ÷ Amount`. **Visto no card da DonBet** (`+3%`, `+4%`), valores não medidos no cru.

---

## 7. Cashout

Vale a regra global (`MASTER_RESULTADO §5.1.2` e `§5.6`). O card oferece `Cash Out`; sem amostra liquidada por cashout.

---

## 8. Bônus e FREEBET

Herdado da `CASA_MYSTAKE §8`: `TicketType 3` = aposta inteira com freebet, o bloco emite
`Freebet incluído: <valor>` e o `Stake:` continua cheio. `IsBonus` não é freebet. A conta do
tester tem "Claim Freebet 67.50 BRL" na tela.

---

## 9. Mapa de mercados (DonBet → `Aposta` global)

Rótulos vistos nos prints (inglês), ainda sem cru: `Race to 5 corners`, `Most corners`,
`2nd half - Total cards`, `1st half - Handicap`, `2nd half - Hometeam total cards`,
`4th quarter - Total points`, `Awayteam throw-in`, `Awayteam total shots`. São os mesmos da
GoldenBet em inglês (`CASA_GOLDENBET §9`); até a 1ª captura vale o `CASA_MYSTAKE §9` (espelho
compartilha código, **não** dicionário).

---

## 10. Stake

- Origem: `Amount`. Em freebet, `Amount` é o valor da freebet (§8).
- ⚠ **Não** usar `CalculatedBetAmount` (rateio por perna).

---

## 11. Odds

- Origem: `Koef`, **precisão completa** (na ganha, `WinKoef`). A tela trunca em 2 casas: nunca ler a odd do card.

---

## 12. Ruído a ignorar

Mesmo conjunto das irmãs (`CASA_MYSTAKE §12`): placeholder `{p1_r}`, `Team1Score`/`Team2Score`, `CalculatedBetAmount`, `Price`, `Company`, `Player.*`. ⚠ `hisminus: true` inverte o sinal da linha.

---

## 13. Pegadinhas (resumo rápido)

- **Não é a Donald Bet.**
- **"F" = freebet = `TicketType 3`**, e `IsBonus` continua `false`.
- **`Result 6` = meia derrota.**
- `hisminus: true` → sinal da linha invertido na tela.
- Odd: a tela trunca → sempre `Koef`.
- `messagetosport` pequeno (`{"Bets":[]}`) é polling do cupom, não histórico.

---

## 14. Validações específicas

> **Transversais:** `MASTER_PIPELINE_2026 §8` + `MASTER_OUTPUT_2026 §17–§18`.

- Coluna Data = evento mais recente.
- Odd com precisão completa, decimal com vírgula.

---

## 15. Exemplos golden (bilhetes reais)

<!-- TODO: a DonBet entrou na s476 pelo ensino, sem o gethistory no pacote. A regressão da captura
     roda a fixture EMPRESTADA da MyStake pelo host da DonBet (`extensor/harness/casos/donbet.mjs`).
     Preencher com o 1º lote. Do card: 315606856 aberta (R$ 90 @ 11,18), 315446971 Won
     (R$ 150 @ 6,91, +3%, Win Amount 1.064,02), 315452564 Lost (R$ 150 @ 9,48). -->

---

## 16. O que falta medir (a 1ª captura real é o recon)

0. **Antes:** SharpenUp 0.8.7 ou mais nova, Ctrl+Shift+R no painel e na aba da casa.
1. **O `gethistory` logado:** mesma forma `{Error, Tickets, Count}` e o `Company` da DonBet.
2. **O bônus de odd:** conferir o `315446971` (Won, `+3%`): `1.064,02` do card × `WinAmount` + bônus.
3. **Os rótulos de mercado** em inglês, para o §9 e o dicionário da Ficha.
4. Conferir contagem, datas, odds e código do lote contra o card.
5. Se o popup disser "hook ATIVO · respostas 0" com o histórico aberto, o caminho da API é outro.

---

VERSÃO: 2026
STATUS: REGISTRADA PELO ENSINO (8ª casa do motor BetConstruct, espelho da MyStake, motor provado logado pelo pacote #7) · **captura ponta a ponta não rodada** · corpo herdado da MyStake · golden a preencher (§15)
CASA: DonBet
