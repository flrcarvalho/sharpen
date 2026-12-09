# CASA_SUPERBETEIROS
## Camada de tradução — Super Beteiros → padrão global (FDC Capital)

> Este arquivo descreve **apenas** as particularidades da Super Beteiros.
> Toda regra de estrutura, taxonomia, descrição, resultado e **cálculo** de odd vive nos masters globais. Este arquivo **traduz**; não redefine.
> **Cálculo é global, localização é da casa.**
>
> Autoridades globais: `MASTER_OUTPUT_2026`, `MASTER_ESPORTES_2026`, `MASTER_APOSTAS_2026`, `MASTER_DESCRICAO_2026`, `MASTER_RESULTADO_2026`, `MASTER_PIPELINE_2026`.
> Saída final: **TSV** (ver `MASTER_OUTPUT_2026`).

---

> ⚠️ **CAPTURA NÃO VALIDADA (s474, 09/12/2026).** A casa entrou no SharpenUp **sem conta
> nossa**, pelo **ensino**: o Gabriel gravou a página de apostas com o New Bookies [Sharpenup]
> (pacote de ensino #4, `BACKLOG.md` 3.27). A conta dele tinha **uma aposta só** (uma dupla
> ganha). O que a amostra não mostrou saiu do **JS público do site** (schema zod da lista e o
> de-para da tela, `chunks/0qirxk_s5wyi-.js` e `chunks/2zjeqm_ho8vee.js`). Ninguém leu o CARD. A
> validação é a **1ª captura real do Gabriel** (§14).

## 1. Identidade

- Casa canônica: `Superbeteiros` (a marca escreve `Super Beteiros`) · site: `superbeteiros.com`.
- Plataforma **OddsIQ** (`oddsiq.com.br`, que hospeda os escudos): um site serve várias marcas,
  cada uma com um **portal** no caminho (`/bets/c/<portal>/…`; o da Super Beteiros é
  `tUuW9kA9YkC-`). Outra casa OddsIQ tende a ser REGISTRO, não implementação: mesmo inject
  (`oq_inject.js`), mesmo formatador, mesmo adaptador (`oq`).
- Moeda: a API não manda; vale a da conta (cadastro).
- `Parceiro` / `Tipster`: não preenchidos na extração — vêm do workspace da app.

> **Grafia (s474):** `Superbeteiros`, a da BASE (1 conta e 1 bilhete por print, medido pelo
> `tools/audit_grafias.py` em 09/12/2026), não a da marca (`Super Beteiros`): registrar a da marca
> gravaria a captura numa casa que a conta não enxerga (s391, Megapari). A chave de runtime do
> `content.js` é `superbeteiros`.

---

## 2. Modo de ingestão e layout

**Captura por API, busca a frio só com o cookie** (SharpenUp · `extensor/oq_inject.js`).

- `GET /bets/c/_api/<portal>/v2/apostas?limite=50` → `{ apostas: [...] }`, abertas e
  liquidadas juntas, as mais recentes primeiro.
- **Não há paginação no servidor.** A tela pede `limite=50` uma vez (`let $=50` no bundle) e
  pagina na própria tela, 10 por vez. Sem cursor, sem total, sem sinal de fim.
- O inject pede os 50 da tela; se voltarem **50 (cheio)**, pede `limite=1000` e fica com a
  resposta maior. Se a casa recusar ou não trouxer mais, ficam os 50 e a mensagem leva
  `cheio: true` (pode haver aposta mais antiga fora do alcance). **O teto real do servidor não
  foi medido.**
- O **portal** sai do caminho da página (`/bets/c/<portal>/apostas`) ou de qualquer chamada da
  tela à API (`/bets/c/_api/<portal>/…`, a raiz chama `/ao-vivo`). Sem portal o inject não pede
  nada (`semUrl`).
- Sem login a API devolve erro, e o inject avisa `semLogin`.

### 2.5 Campos da API (da gravação + schema do bundle)

| Campo | Leitura |
|---|---|
| `ref` | o código (`OQ-RFGR-DE32`) |
| `id` | UUID interno |
| `valor` | stake, número (assumido **reais**: a carteira usa o sufixo `_cent` quando é centavo) |
| `odd` | odd do bilhete (na dupla, 4,83; o produto das pernas é 4,8384, e a casa TRUNCA: vale a dela, nunca o produto) |
| `retorno` | o retorno **potencial** da colocação (1932) |
| `pago` | o que **pagou**, nullable (1932 na ganha) |
| `status` | `settled` = liquidada; qualquer outro = aberta (de-para da tela) |
| `resultado` | `won` · `void` · outro = perdida (de-para da tela; só `won` medido) |
| `em` | instante da **colocação**, ISO com fuso |
| `origem` | `v1` · `v2` (só `v2` medido) |
| `pernas[]` | `sel`, `mercado`, `evento`, `odd`, `jogo` (id do jogo), `tipo` (`simples` · `criar`), `vivo`, `pa` (pagamento antecipado), `sub[]` (seleções do criar aposta), `regra`, `cru`, `status` |
| `legs` | `{"v2:<jogo>#<índice>": {outcome, outcome_label, score_ft, …}}`: o **resultado da perna** |
| `turbo`, `vale` | nulos na amostra |

---

## 3. ID do bilhete

- **`ref`**, `OQ-XXXX-XXXX` (`OQ-RFGR-DE32`) → dedup forte por ID. O `id` (UUID) sobe no bloco
  como "id interno".
- ⚠️ **Não conferido no card.** Assumido o `ref` (tem cara de código de bilhete; o UUID não).
  Se o card mostrar outro, troque no inject, no adaptador e no `CODIGO_EXEMPLO` **antes** de
  qualquer print entrar na base.

---

## 4. Data

**A API não publica o início do evento** na lista. A coluna Data é a **colocação** (`em`), de
UTC para São Paulo, como na 3et e na Novibet (`2026-12-08T11:30:24+00:00` → 08/12/2026 08:30).

> O `fixture_id` das pernas começa por `AAAAMMDD` (`2026120878ACD6FE`), mas tirar a data dele é
> **dedução** (fuso desconhecido), e o `CLAUDE.md` proíbe data derivada por estimativa. O
> `/v2/dados/jogos.json` traz o `inicio` de cada jogo, mas só dos jogos que ainda estão na
> vitrine: a data da aposta mudaria quando o jogo saísse dela.

---

## 5. Status e Resultado

Pelo **dinheiro** (`pago`), com o cru concordando:

| `status` · `resultado` | Dinheiro | Pernas (`legs[].outcome`) | Resultado |
|---|---|---|---|
| ≠ `settled` | — | — | aberta |
| `settled` · `won` | `pago` = `valor` × `odd` no centavo | — | `W` (**medido**) |
| `settled` · qualquer | `pago` = `valor` | — | `V` (rede do dinheiro) |
| `settled` · ∉ {won, void} | `pago` 0 ou nulo | alguma `lost` | `L` |
| outro / não fecha | — | — | a conferir (o texto leva à IA) |

⚠️ **A perna da aposta liquidada continua `status: "open"`** (medido). O resultado da perna é
`legs["v2:<jogo>#<índice>"].outcome`: `won` · `lost` · `void` · `half_won` · `half_lost` (do
bundle; só `won` medido). Perna meia sobe "a conferir".

---

## 6. Boost / promoção

`turbo` (`{codigo, odd_normal, odd_turbo}`) existe e veio nulo; a home anuncia "ODD TURBINADA".
**Sem amostra**: "a conferir" e o adaptador recusa.

---

## 7. Cashout

Há `GET /bets/c/_api/<portal>/v2/encerrar` (a oferta) e pagamento antecipado por perna (`pa`).
A conta não tinha nenhum. **Sem amostra**: o dinheiro que não fecha sobe "a conferir".

---

## 8. Bônus

`vale` (voucher) existe e veio nulo; a carteira fala em apostas grátis e rollover. **Sem
amostra**: "a conferir".

---

## 9. Mapa de mercados (Super Beteiros → `Aposta` global)

Mercados em português, medidos: `Assistências do Jogador (inclui prorrogação)` (`Evan Bouchard
Menos de 0.5`, hóquei), `1º Tempo - Mais Escanteios` (`Mantova`). A lista **não manda o
esporte**: a IA o deduz do jogo e do mercado. Criar aposta (`tipo` `criar`, seleções em `sub[]`)
sem amostra. Segue o global; entra aqui só o que for confirmado.

---

## 10. Stake

`valor`, número (`400`). O potencial é `retorno`, que só entra no bloco da aberta.

---

## 11. Odds

`odd` do bilhete. Odd **nunca** truncada; na ganha ela fecha `valor` × `odd` no centavo. Cada
perna tem a sua (`2,16`, `2,24`), que sobe como "Odd da seleção".

---

## 12. Ruído a ignorar

`/ao-vivo` (vitrine ao vivo), `/v2/dados/jogos.json` (3.189 jogos da vitrine, 2,5 MB),
`/v2/encerrar` e a carteira (dados pessoais, nunca entra).

---

## 13. Pegadinhas (resumo rápido)

1. **Captura não validada** — veio pelo ensino, com 1 aposta; a 1ª captura do Gabriel é a prova (§14).
2. **Perna liquidada diz `open`** — o resultado mora no `legs` (§5).
3. **Sem data de evento** — a Data é a colocação (§4).
4. **Sem paginação** — 50 da tela, limite alto se cheio, `cheio` no autodiagnóstico (§2).
5. **Código e unidade assumidos** — `ref` e reais (§3, §2.5).

---

## 14. Validações específicas

**O que a 1ª captura real precisa confirmar** (pendente, `BACKLOG.md` 3.27):

- [ ] O código do card é o `ref` (`OQ-…`)?
- [ ] `valor` em reais (o card de R$ 400 diz 400)?
- [ ] Contagem capturada == o que o histórico mostra (abertas inclusive).
- [ ] Aberta e perdida lidas certo contra a tela (o rótulo da perdida no `resultado`).
- [ ] Botão Conectar provado em produção (`_casaConectavel('Superbeteiros')`, com controle negativo).
- [ ] Depois disso: sair do `PRINT_LIBERADO` e entrar nas 3 listas da Ficha.

---

## 15. Exemplos golden (bilhetes reais)

Da gravação de ensino #4 (sem leitura de card):

| Código | Tipo | Stake | Odd | `pago` | Colocação (SP) | Resultado |
|---|---|---|---|---|---|---|
| `OQ-RFGR-DE32` | dupla | 400 | 4,83 | 1932 | 08/12/2026 08:30 | W |

---

## Feedback para a camada global / MODELO

1. Primeira casa do ensino em que a conta não tinha amostra maior para dar: o JS público do
   site respondeu paginação e vocabulário sem conta nenhuma. Vale como passo do
   `/sharpenup-ensino` quando a gravação é curta.
