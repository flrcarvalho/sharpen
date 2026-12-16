# CASA_CRAQUEVIP
## Camada de tradução — Craque VIP → padrão global (FDC Capital)

> Este arquivo descreve **apenas** as particularidades da Craque VIP.
> Toda regra de estrutura, taxonomia, descrição, resultado e **cálculo** de odd vive nos masters globais. Este arquivo **traduz**; não redefine.
> **Cálculo é global, localização é da casa.**
>
> Autoridades globais: `MASTER_OUTPUT_2026`, `MASTER_ESPORTES_2026`, `MASTER_APOSTAS_2026`, `MASTER_DESCRICAO_2026`, `MASTER_RESULTADO_2026`, `MASTER_PIPELINE_2026`.
> Saída final: **TSV** (ver `MASTER_OUTPUT_2026`).

---

> ⚠️ **CAPTURA NÃO VALIDADA (s481, 16/12/2026).** A casa entrou no SharpenUp **sem conta
> nossa**, pelo **ensino**: o Gabriel gravou a página de apostas com o New Bookies [Sharpenup]
> (pacote de ensino #10, `BACKLOG.md` 3.23). É **espelho da Oddsturbo** (plataforma Solutiplay):
> tudo que não estiver aqui vale como na [`CASA_ODDSTURBO.md`](CASA_ODDSTURBO.md). A validação é
> a **1ª captura real do Gabriel** (§14). A irmã da mesma gravação é a
> [`CASA_ACERTAGOL.md`](CASA_ACERTAGOL.md).

## 1. Identidade

- Casa canônica: `Craque VIP` · site: `craque.vip` · apostas em `/minhas-apostas` (abas
  **Em aberto** e **Resolvidas**).
- Plataforma **Solutiplay**, a mesma da Oddsturbo: Next.js, API no MESMO domínio sob `/api/`
  (`/api/conta/apostas`, `/api/esportes`, `/api/aovivo`, `/api/esportes/cashout`). As 19 chaves do
  bilhete e as 18 da perna são as da Oddsturbo, nenhuma nova (medido na gravação).
- Locale pt-BR, mercados em português; esporte só como `sportId` (6046 futebol, 48242 basquete).
- Moeda: a API não manda; vale a da conta (cadastro).
- `Parceiro` / `Tipster`: não preenchidos na extração — vêm do workspace da app.

> **Grafia (s481):** `Craque VIP`, a da BASE, não a do domínio. Medido em 16/12/2026 com
> `ILIKE '%craque%'`: 1 conta, 1 `casas_meta`, 7 bilhetes (Gabriel, por print, no mesmo dia da
> gravação), 1 `uso_tokens`; uma grafia só. Nome com espaço: a chave de runtime do `content.js`
> é `craquevip` (o caso da Jogo de Ouro, s256).

---

## 2. Modo de ingestão e layout

**Captura por API, passivo + replay** (SharpenUp · `extensor/ot_inject.js`, o mesmo da
Oddsturbo). O caminho, que na Oddsturbo nunca foi visto, aqui **foi**:

```
GET /api/conta/apostas?aba=aberto&status=aberto&page=1          (aba Em aberto)
GET /api/conta/apostas?aba=resolvidas&status=resolvidas&page=1  (aba Resolvidas)
→ { "bilhetes": [ … ], "pagina": 1, "temMais": false }
```

- A tela pede a aba aberta **com** `status=aberto&page=1` (a da Oddsturbo, em 02/12, só
  `aba=aberto`). O replay repete a forma que a tela usou (`abertoComStatus`, s481).
- Sem a tela pedir a lista, o inject não pede nada (`semUrl`): o robô manda abrir Minhas apostas.
- **Paginação:** `pagina` + `temMais`, fim autoritativo `temMais:false`. Só a página 1 foi
  vista, com `temMais:false` nas duas abas.
- A tela também chama `GET /api/esportes/cashout?ids=<uuid>,…` (a oferta de encerrar das
  abertas); não entra.

**Ficha:** família `ot` (`app/adaptadores/ot.py`). `CRAQUEVIP` está em `CASAS_COM_FICHA` e
**também em `PRINT_LIBERADO`** até a 1ª captura conferida, e entra nas 3 listas da Railway na
virada do deploy (`audit_ficha_railway.py --aplicar`). Os 7 crus da gravação passam pelo
adaptador sem recusa (4 abertas, 3 perdidas).

---

## 3. ID do bilhete

**`code`**, 8 caracteres `[A-Z0-9]` (`35G6P544`) → dedup forte por ID. O `id` é UUID interno.
**Conferido contra o print:** os 7 códigos que o Gabriel subiu por print em 16/12/2026 são os
7 `code` da API, caractere por caractere.

---

## 4. Data

**A coluna Data é a do EVENTO** (`MASTER_OUTPUT §4`): o início da perna mais recente,
`pernas[].inicio` em UTC, convertido para Brasília. A colocação é `placed_at`. Igual à Oddsturbo.

---

## 5. Status e Resultado

O de-para é o da [`CASA_ODDSTURBO.md §5`](CASA_ODDSTURBO.md), pelo dinheiro. Medido aqui:

| `status` | Dinheiro | Resultado |
|---|---|---|
| `pending` | `actual_payout` null | aberta (o potencial sobe como "Retorno potencial") |
| `lost` | `actual_payout` "0.00" | `L` |

Perna: `pending`, `won`, `lost`. O bilhete perdido pode ter perna ainda `pending` (a casa
liquida a múltipla assim que uma perna perde).

---

## 6. Boost / promoção

`super_odd`, `boost_id` existem e vieram falsos/nulos. **Sem amostra** (Oddsturbo §6).

## 7. Cashout

A tela consulta a oferta (`/api/esportes/cashout`); nenhuma aposta encerrada na amostra.
**Sem amostra**: "a conferir".

## 8. Bônus

`freebet` falso e `stake_bonus` "0.00" nos 7. **Sem amostra**.

---

## 9. Mapa de mercados (Craque VIP → `Aposta` global)

Mercados medidos (todos basquete): `Handicap de Pontos`, `Total de Pontos`,
`1º Quarto - Handicap de Pontos Alternativo`, `1º Tempo - Total - Alternativas`. Segue o global.

> **Esporte sem escudo.** Várias pernas vêm com `escudos.casa`/`fora` sem `src` (ou `null`):
> aí o adaptador `ot` grava o `sportId` cru (`48242`) em `esporte_casa`, e com escudo o nome do
> caminho (`basketball`). São dois termos para o mesmo esporte no dicionário da Ficha; o
> número é aprendido como os ids da Altenar e da Thunderpick. A Oddsturbo tinha escudo em
> todas as pernas da amostra.

---

## 10. Stake

`total_stake` em texto com ponto (`"300.00"`), reais.

## 11. Odds

`total_odds` em texto, **arredondado a 3 casas** (o produto cheio de `35G6P544` é 9,72315;
a casa manda `"9.723"`). Odd **nunca** truncada. O print grava 2 casas (`9,72`): a captura
traz a da casa, mas a linha do print já resolvida tem a odd congelada pelo UPSERT.

## 12. Ruído a ignorar

`/api/esportes` (vitrine), `/api/aovivo`, `/api/trafego/evento` (POST de telemetria),
`/api/esportes/cashout`, as páginas `?_rsc=` do Next.js.

---

## 13. Pegadinhas (resumo rápido)

1. **Captura não validada** — veio pelo ensino; a 1ª captura do Gabriel é a prova (§14).
2. **Espelho, não casa nova** — mudou o inject da Oddsturbo, mexa nos três (Oddsturbo, Craque
   VIP, Acerta Gol) e rode os três casos do harness.
3. **Aba aberta com `status=aberto`** — o replay copia a tela; se a casa mudar a forma, o
   `casos/craquevip.mjs` acusa.
4. **Esporte numérico sem escudo** (§9).

---

## 14. Validações específicas

**O que a 1ª captura real precisa confirmar** (pendente, `BACKLOG.md` 3.23):

- [ ] Contagem capturada == o que o histórico mostra (abertas inclusive).
- [ ] As 7 linhas do print de 16/12 deduplicam com a captura pelo `code` (nenhuma duplicata).
- [ ] Ganha lida certo contra a tela (a amostra não tinha ganha).
- [ ] Botão Conectar provado em produção (`_casaConectavel('Craque VIP')`, com controle negativo).
- [ ] Depois disso: sair do `PRINT_LIBERADO`.

---

## 15. Exemplos golden (bilhetes reais)

Da gravação de ensino #10 (todas múltiplas de 3 pernas, R$ 300):

| Código | Stake | Odd | `actual_payout` | Resultado |
|---|---|---|---|---|
| `35G6P544` | 300 | 9,723 | 0 | L |
| `3LQ28DSD` | 300 | 15,912 | 0 | L |
| `WU3RVVTQ` | 300 | 8,179 | 0 | L |
| `6ZURNGQF` | 300 | 12,5 | — | aberta (potencial 3.750) |

---

## Feedback para a camada global / MODELO

1. Primeiro espelho Solutiplay. O rodapé "solutiplay" que a `CASA_ODDSTURBO.md §1` mandou
   procurar não apareceu na gravação; o que entregou o espelho foi a rota `apostas?aba=` e as
   chaves do bilhete idênticas.
