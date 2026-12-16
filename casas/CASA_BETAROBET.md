# CASA_BETAROBET
## Camada de tradução — Betaro Bet → padrão global (FDC Capital)

> Este arquivo descreve **apenas** as particularidades da Betaro Bet.
> Toda regra de estrutura, taxonomia, descrição, resultado e **cálculo** de odd vive nos masters globais. Este arquivo **traduz**; não redefine.
> **Cálculo é global, localização é da casa.**
>
> Autoridades globais: `MASTER_OUTPUT_2026`, `MASTER_ESPORTES_2026`, `MASTER_APOSTAS_2026`, `MASTER_DESCRICAO_2026`, `MASTER_RESULTADO_2026`, `MASTER_PIPELINE_2026`.
> Saída final: **TSV** (ver `MASTER_OUTPUT_2026`).

---

> ⚠️ **CAPTURA NÃO VALIDADA (s480, 16/12/2026).** A casa entrou no SharpenUp pelo **ensino**: o
> Gabriel gravou a página de apostas com o New Bookies [Sharpenup] em 15/12/2026 (pacote de
> ensino #9). A gravação mediu a requisição de verdade e trouxe 3 apostas (1 ganha, 2 perdidas,
> todas múltiplas; a aba de abertas veio vazia), que viraram a fixture do harness. A validação é
> a **1ª captura real do Gabriel** (§14).

## 1. Identidade

- Casa canônica: `Betaro Bet` · site: `betarobet.com`. O histórico fica na própria página de
  esportes (`https://betarobet.com/sports`).
- Motor: **Altenar / BIA**, cluster `altenar2`. O histórico vem do gateway
  `sb2bethistory-gateway-altenar2.biahosted.com`; a autenticação do widget é o
  `sb2auth-altenar2.biahosted.com/api/WidgetAuth/SignIn`.
- `integration=apuesterapido4`, **o mesmo da [`CASA_VELVETSPIN`](CASA_VELVETSPIN.md)**: é da
  plataforma (as duas usam o backend `api.koraigaming.com` para saldo e bônus), não da marca.
  Não decide a casa (§1.1).
- Moeda: **`BRL`** (`currency` das 3 apostas e o `SignIn` do widget).
- `Parceiro` / `Tipster`: não preenchidos na extração — vêm do workspace da app.

> **Grafia (s480):** `Betaro Bet`, a da BASE. Medido em 16/12/2026: `Betaro Bet` em `parceiros`
> e `casas_meta` (1 linha cada), nenhum bilhete, nenhuma outra grafia. A chave é `BETAROBET` e o
> content da extensão a vê como `betarobet` (tira espaço e ponto).

### 1.1 Espelho das outras Altenar

Décima quinta casa do mesmo motor, medida no pacote de ensino #9 (conta do Gabriel, logado,
15/12/2026):

| Prova | Betaro Bet | Velvetspin |
|---|---|---|
| Histórico | `POST .../WidgetReports/widgetExpandedBetHistory` (gateway `altenar2`) | idem |
| `integration` | `apuesterapido4` | `apuesterapido4` |
| Corpo | `culture=pt-BR`, `numFormat=pt-BR`, `countryCode=BR`, `timezoneOffset=180`, `pageSize=10` | idem |
| Resposta | `{bets, isLastPage}`, `id` de 10 dígitos | idem |

**O `integration` não identifica a casa** (aqui é literalmente o mesmo de outra casa): o
`vb_inject.js` casa por **PATH** e só preserva o `integration` aprendido no replay; no servidor,
quem decide é o **host da aba** (`captura.casa_de_host` contra o `_HOSTS_POR_CASA`). Harness:
`casos/betarobet.mjs`.

> **Ao mexer numa das Altenar, confira as outras.**

> Host registrado: `betarobet.com` (manifest, `popup.js`, `_HOSTS_POR_CASA`; subdomínio
> engancha). Se a casa trocar de domínio, a extensão **não engancha** até o host novo entrar nos
> três lugares e sair versão nova. Sintoma: "0 bilhetes" com a aba aberta no histórico.

---

## 2. Modo de ingestão e layout

**Captura por API + replay** (SharpenUp · `extensor/vb_inject.js`, compartilhado). Endpoint,
abas (`statuses`), paginação (`pageNumber` até `isLastPage`) e autenticação (Bearer) idênticos à
[`CASA_ESTRELABET`](CASA_ESTRELABET.md) §2. A tela pede uma requisição por filtro:
`[1,8,21,2,4,18]` (todas resolvidas), `[1,8,21]`, `[2]`, `[4,18]` e `[0,10,3,17,20]` (abertas).
A gravação viu só o **expandido**. **Não medido:** se o gateway aceita `credentials:"include"`
para este tenant e se ele devolve vazio para janela larga ([`CASA_BETREBELS`](CASA_BETREBELS.md)
§2.1). O inject cobre os dois casos.

**Ficha:** família `vb` (`app/adaptadores/vb.py`), a mesma das irmãs. Nos 3 crus do pacote o
adaptador aceitou **3 de 3** (2 perdidas, 1 ganha com bônus), sem recusa. `BETAROBET` está em
`CASAS_COM_FICHA`, nas 3 listas da Railway (virada) e **também em `PRINT_LIBERADO`** até a 1ª
captura ser conferida.

---

## 3. ID do bilhete

- **Numérico, 10 dígitos** (`5784598793`), como em toda Altenar → **dedup forte por ID**.
  Suposição não medida: é o mesmo número que o card estampa (assim em todas as irmãs).

---

## 4. Data

**A coluna Data é a do EVENTO** (`MASTER_OUTPUT §4`), em Brasília, como nas irmãs.
`eventDate` vem em UTC (`2026-12-15T19:45:00Z`) e o formatador converte.

---

## 5. Status e Resultado

Enum do motor, regra da [`CASA_ESPORTIVA`](CASA_ESPORTIVA.md) §5. No pacote: `1` ganha, `2`
perdida (`totalWin = 0`). A perdida traz pernas ganhas e perdidas misturadas: a múltipla perde na
perna perdida, e isso é normal. Nenhuma aberta, anulada ou cashout na amostra. Status
desconhecido sobe cru e "a conferir".

---

## 6. Boost / promoção

Regras das irmãs ([`CASA_ESTRELABET`](CASA_ESTRELABET.md) §6). Retorno de aberta é **potencial**.

---

## 7. Cashout

Regra das irmãs ([`CASA_ESTRELABET`](CASA_ESTRELABET.md) §7). `cashOutValue` em aberta é oferta,
nunca liquidação. Nenhum cashout no pacote.

---

## 8. Bônus

Regra das irmãs ([`CASA_ESTRELABET`](CASA_ESTRELABET.md) §8, "SuperMúltipla"): o `bonus` é pago
**por fora da odd**. Medido na ganha `5784598793`: `357,14 × 9,84 = 3.514,26 + 63,14 = 3.577,40`,
e a casa paga `totalWin 3.577,39`. A odd da declarada (`9,84`) não explica o retorno: **W =
`retorno ÷ stake` = 10,01677213** (o bloco escreve essa, e a "Marcação da casa: aposta com bônus").

---

## 9. Mapa de mercados (Betaro Bet → `Aposta` global)

Segue o global e o vocabulário Altenar já mapeado nas irmãs, em **português** (`culture=pt-BR`):
`Vencedor`, `Handicap de sets`, `1º tempo - total cartões`, `Primeiro quarto - total`,
`Terceiro quarto - total`, `Primeiro set - total pontos`. O nome da seleção veio redigido no
pacote (o gravador apaga todo campo `name`), então a linha da aposta só aparece na 1ª captura.

**Esporte:** `sportTypeId 34` apareceu (perna de tênis de mesa: o `menu/sports` da casa dá
`sportId 77` = ícone `table-tennis`, o mesmo `sportId` da perna). Ele já era conhecido como
"Tênis de mesa" e fica **cru** de propósito no `_ESPORTE_VB` (o `MASTER_ESPORTES` não tem valor
oficial); quem nomeia é a IA ou o dicionário.

---

## 10. Stake

`totalStake`, número em reais (`500`, `357.14`).

---

## 11. Odds

Regra das irmãs: odd **nunca** truncada (`7,015943`, `4,00911`); W = `retorno ÷ stake` (§8).

---

## 12. Ruído a ignorar

O mesmo das irmãs Altenar ([`CASA_ESTRELABET`](CASA_ESTRELABET.md)), mais `api.koraigaming.com`
(`/bonus/balance`, `/bonus/rollover-status`, da plataforma) e o
`/sports-native-api-apuesterapido4/api/v2/*` (menu e ao vivo) do próprio domínio.

---

## 13. Pegadinhas (resumo rápido)

1. **`integration` igual ao da Velvetspin** — a casa é o host (§1.1).
2. **Bônus por fora da odd** — W pelo dinheiro (§8).
3. **Print liberado** — exceção ao bloqueio de print da Ficha, até a validação (§2).

---

## 14. Validações específicas

**O que a 1ª captura real precisa confirmar:**

- [ ] Contagem capturada == o que as abas do histórico mostram (abertas inclusive).
- [ ] O código do card é o `id` de 10 dígitos (§3).
- [ ] Nome da seleção lido (veio redigido no pacote).
- [ ] Botão Conectar provado em produção (`_casaConectavel('Betaro Bet')`, com controle negativo).
- [ ] `virada_log` da 1ª captura: pela_ficha × para_ia.
- [ ] Depois disso: sair do `PRINT_LIBERADO`.

---

## 15. Exemplos golden (bilhetes reais)

Do pacote de ensino #9 (resposta da casa, travados em `casos/betarobet.mjs`):

| Código | Status | Stake | Odd | Retorno |
|---|---|---|---|---|
| `5784598793` | ganha (W), tripla com bônus 63,14 | 357,14 | 10,01677213 (casa: 9,84) | 3.577,39 |
| `5784804643` | perdida (L), dupla | 500 | 4,00911 | 0 |
| `5784660488` | perdida (L), tripla | 500 | 7,015943 | 0 |

---

## Feedback para a camada global / MODELO

1. 15ª Altenar registrada sem linha nova de captura.
2. Primeira vez que duas casas dividem o MESMO `integration` (Velvetspin e Betaro Bet,
   `apuesterapido4`): prova viva de que a casa é o host, nunca o corpo.
