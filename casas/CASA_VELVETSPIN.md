# CASA_VELVETSPIN
## Camada de tradução — Velvetspin → padrão global (FDC Capital)

> Este arquivo descreve **apenas** as particularidades da Velvetspin.
> Toda regra de estrutura, taxonomia, descrição, resultado e **cálculo** de odd vive nos masters globais. Este arquivo **traduz**; não redefine.
> **Cálculo é global, localização é da casa.**
>
> Autoridades globais: `MASTER_OUTPUT_2026`, `MASTER_ESPORTES_2026`, `MASTER_APOSTAS_2026`, `MASTER_DESCRICAO_2026`, `MASTER_RESULTADO_2026`, `MASTER_PIPELINE_2026`.
> Saída final: **TSV** (ver `MASTER_OUTPUT_2026`).

---

> ⚠️ **CAPTURA NÃO VALIDADA (s473, 04/12/2026).** A casa entrou no SharpenUp **sem conta
> nossa**, pelo **ensino**: o Gabriel gravou a página de apostas com o New Bookies [Sharpenup]
> (pacote de ensino #1, `BACKLOG.md` 3.24). A gravação mediu a requisição de verdade, mas só
> tinha 3 apostas ABERTAS. O harness roda com bilhetes da Estrela Bet. A validação é a **1ª
> captura real do Gabriel** (§14).

## 1. Identidade

- Casa canônica: `Velvetspin` · site: `velvetspin.io` (cassino internacional). A seção de
  esportes fica em `https://velvetspin.io/sports`. O sport frontend chama `api.velvetspin.live`,
  que não é a aba.
- Motor: **Altenar / BIA**, cluster `altenar2`. O histórico vem do gateway
  `sb2bethistory-gateway-altenar2.biahosted.com`.
- `integration=apuesterapido4`. **Não é o nome da marca**: é da plataforma por trás, como o
  `24games1` da [`CASA_99PLAY`](CASA_99PLAY.md). Não decide a casa (§1.1).
- Moeda: `BRL` nas 3 apostas do pacote (`currency`). Quem converte é o servidor, pela moeda do
  CADASTRO ([`docs/PLANO_MOEDA_POR_CONTA.md`](../docs/PLANO_MOEDA_POR_CONTA.md)).
- `Parceiro` / `Tipster`: não preenchidos na extração — vêm do workspace da app.

> **Grafia (s473):** `Velvetspin`, a da BASE. Medido em 04/12/2026: `Velvetspin` em `parceiros`
> (1 conta) e `casas_meta` (1 linha); nenhum bilhete, nenhuma outra grafia.

### 1.1 Espelho das outras Altenar

Décima terceira casa do mesmo motor, medida no pacote de ensino #1 (conta do Gabriel, logado,
04/12/2026):

| Prova | Velvetspin | 99play |
|---|---|---|
| Histórico | `POST .../WidgetReports/widgetExpandedBetHistory` (gateway `altenar2`) | idem |
| `integration` | `apuesterapido4` | `24games1` |
| Corpo | `culture=pt-BR`, `numFormat=pt-BR`, `countryCode=BR`, `timezoneOffset=180`, `pageSize=10` | não medido |
| Resposta | `{bets, isLastPage}`, `id` de 10 dígitos | idem |

**O `integration` não identifica a casa**: o `vb_inject.js` casa por **PATH** e só preserva o
`integration` aprendido no replay; no servidor, quem decide é o **host da aba**
(`captura.casa_de_host` contra o `_HOSTS_POR_CASA`). Harness: `casos/velvetspin.mjs`.

> **Ao mexer numa das Altenar, confira as outras.**

> ⚠️ **Host registrado: só `velvetspin.io`** (manifest, `popup.js`, `_HOSTS_POR_CASA`;
> subdomínio engancha). Se a casa usar outro domínio ou espelho, a extensão **não engancha**
> até ele entrar nos três lugares e sair versão nova. Sintoma: "0 bilhetes" com a aba aberta no
> histórico. Confira primeiro o host.

---

## 2. Modo de ingestão e layout

**Captura por API + replay** (SharpenUp · `extensor/vb_inject.js`, compartilhado). Endpoint,
abas (`statuses`), paginação (`pageNumber` até `isLastPage`) e autenticação (Bearer) idênticos à
[`CASA_ESTRELABET`](CASA_ESTRELABET.md) §2. A gravação viu o **expandido** (4 vezes) e também
`GetBetsCountWithEvents` e `GetOpenBetsCashoutValues`. **Não medido:** se o gateway aceita
`credentials:"include"` para este tenant e se ele devolve vazio para janela larga
([`CASA_BETREBELS`](CASA_BETREBELS.md) §2.1). O inject cobre os dois casos.

**Ficha:** família `vb` (`app/adaptadores/vb.py`), a mesma das irmãs. `VELVETSPIN` está em
`CASAS_COM_FICHA` e **também em `PRINT_LIBERADO`**, como a 99play e a Oddsturbo: sem conta nossa,
recusar o print antes de a captura ser provada deixaria a casa sem porta. **Não está nas 3
listas da Railway** (`FICHA_SOMBRA_CASAS`, `FICHA_CASAS_VIRADAS`, `EXTRACAO_SEM_PENSAMENTO`):
sem cru real liquidado, não há o que conferir. Os dois passos são do BACKLOG, depois da 1ª
captura.

---

## 3. ID do bilhete

- **Numérico, 10 dígitos** (`5735682361`), como em toda Altenar → **dedup forte por ID**.

---

## 4. Data

**A coluna Data é a do EVENTO** (`MASTER_OUTPUT §4`), em Brasília, como nas irmãs.

---

## 5. Status e Resultado

Enum do motor, regra da [`CASA_ESPORTIVA`](CASA_ESPORTIVA.md) §5 (inclusive `status 8` = anulada).
No pacote só apareceu `status 0` (aberta). Status desconhecido sobe cru e "a conferir".

---

## 6. Boost / promoção

Regras das irmãs ([`CASA_ESTRELABET`](CASA_ESTRELABET.md) §6). Retorno de aberta é **potencial**.
O pacote tem aposta com `bonus` > 0 (boost de múltipla); `totalWin` já o inclui.

---

## 7. Cashout

Regra das irmãs ([`CASA_ESTRELABET`](CASA_ESTRELABET.md) §7). `cashOutValue` em aberta é oferta,
nunca liquidação.

---

## 8. Bônus

Regra das irmãs ([`CASA_ESTRELABET`](CASA_ESTRELABET.md) §8 e [`CASA_VAIDEBET`](CASA_VAIDEBET.md)).

---

## 9. Mapa de mercados (Velvetspin → `Aposta` global)

Segue o global e o vocabulário Altenar já mapeado nas irmãs (`culture=pt-BR`: mercados em
português, ex. `Primeiro quarto - 2 total`). Entra aqui só o que for **confirmado** no dado real
desta casa.

---

## 10. Stake

`totalStake`, número. ⚠️ **O `formatTicketVB` rotula todo dinheiro como `R$`** e não escreve a
linha `Moeda:`. A conta do pacote está em BRL; numa conta em outra moeda o servidor converte pela
moeda do cadastro, e o aviso de moeda divergente **não dispara**.

---

## 11. Odds

Regra das irmãs: odd **nunca** truncada; W = `retorno ÷ stake` (bônus pago por fora da odd).

---

## 12. Ruído a ignorar

O mesmo das irmãs Altenar ([`CASA_ESTRELABET`](CASA_ESTRELABET.md)).

---

## 13. Pegadinhas (resumo rápido)

1. **Captura não validada** — veio pelo ensino; a 1ª captura do Gabriel é a prova (§14).
2. **`integration` da plataforma** — `apuesterapido4` não é a marca; a casa é o host (§1.1).
3. **Sem fixture própria** — o pacote só tinha abertas; o harness serve bilhetes da Estrela Bet.
4. **Print liberado** — exceção ao bloqueio de print da Ficha, até a validação (§2).

---

## 14. Validações específicas

**O que a 1ª captura real precisa confirmar** (pendente, `BACKLOG.md` 3.24):

- [ ] Contagem capturada == o que as abas do histórico mostram (abertas inclusive).
- [ ] Ganha e perdida desta casa lidas certo (o pacote não tinha nenhuma).
- [ ] Botão Conectar provado em produção (`_casaConectavel('Velvetspin')`, com controle negativo).
- [ ] Fixture da conta no harness e cards lidos na tela; `CODIGO_EXEMPLO` conferido.
- [ ] Depois disso: sair do `PRINT_LIBERADO` e entrar nas 3 listas da Ficha.

---

## 15. Exemplos golden (bilhetes reais)

**Sem amostra liquidada.** O código `5735682361` é de uma aposta aberta real do pacote de
ensino #1 (tripla, NBA). A tabela golden entra na 1ª captura.

---

## Feedback para a camada global / MODELO

1. 13ª Altenar registrada sem linha nova de captura.
2. Primeira casa que chegou pelo ensino (New Bookies): a gravação do usuário trouxe o corpo real
   da requisição, o que o recon sem login da 99play não teve.
