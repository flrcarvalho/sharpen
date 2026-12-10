# CASA_DEUSORTE
## Camada de tradução — DeuSorte → padrão global (FDC Capital)

> Este arquivo descreve **apenas** as particularidades da DeuSorte.
> Toda regra de estrutura, taxonomia, descrição, resultado e **cálculo** de odd vive nos masters globais. Este arquivo **traduz**; não redefine.
> **Cálculo é global, localização é da casa.**
>
> Autoridades globais: `MASTER_OUTPUT_2026`, `MASTER_ESPORTES_2026`, `MASTER_APOSTAS_2026`, `MASTER_DESCRICAO_2026`, `MASTER_RESULTADO_2026`, `MASTER_PIPELINE_2026`.
> Saída final: **TSV** (ver `MASTER_OUTPUT_2026`).

---

> ⚠️ **CAPTURA NÃO VALIDADA (s475, 10/12/2026).** A casa entrou no SharpenUp **sem conta
> nossa**, pelo **ensino**: o Gabriel gravou a página de apostas com o New Bookies [Sharpenup]
> (pacote de ensino #6, `BACKLOG.md` 3.28). A gravação tinha **9 apostas, todas em aberto** (7
> simples e 2 múltiplas, todas de tênis). O vocabulário da liquidada saiu do **JS público do
> site** (`/_nuxt/BK3BCEVF.js`: o de-para de status `Xl`, o rótulo de perna `Na`, a tabela de
> mercados e o token). Ninguém leu o CARD. A validação é a **1ª captura real do Gabriel** (§14).

## 1. Identidade

- Casa canônica: `Deu Sorte` (o site escreve `DeuSorte.Bet`) · site: `deusorte.bet`.
- Plataforma **própria**, em Nuxt, **multi-tenant** (os assets moram em
  `imagekit.io/…/tenants/deusorte_bet_db/`; o storage usa o prefixo `vorex:`). Outra marca da
  mesma plataforma tende a ser REGISTRO: mesmo inject (`ds_inject.js`), formatador
  (`formatTicketDS`) e adaptador (`ds`). **Como confirmar sem login:** a página chama
  `GET /api/sportsbook/events?sport=Futebol` e o bundle tem `"/api/sportsbook/my-bets"`.
- Moeda: a API não manda; vale a da conta (cadastro).
- `Parceiro` / `Tipster`: não preenchidos na extração — vêm do workspace da app.

> **Grafia (s475):** `Deu Sorte`, com espaço, a da BASE: o Gabriel cadastrou a conta assim em
> 10/12/2026, depois de enviar o pacote (`parceiros` e `casas_meta`, 1 linha cada, nenhum
> bilhete). Registrar a da marca (`DeuSorte`) gravaria a captura numa casa que a conta não
> enxerga (s391, Megapari). A chave do registro é `DEUSORTE`; a de runtime do `content.js` é
> `deusorte`.

---

## 2. Modo de ingestão e layout

**Captura por API, busca a frio com o token da sessão** (SharpenUp · `extensor/ds_inject.js`).

- `GET /api/sportsbook/my-bets` (sem parâmetro) → `{ bets: [...] }`, todos os status juntos, as
  mais recentes primeiro. A tela repete `?status=pending&cashout=1` para as abertas (é o que a
  gravação pegou).
- **Autenticação por header, não por cookie:** `Authorization: Bearer <token>`. A tela lê o token
  de `sessionStorage.token_entrar_como` (modo "entrar como", do admin) ou de
  `localStorage.token`. O inject aprende o header da própria chamada da tela e, a frio, monta o
  mesmo pelo storage. **Sem token o inject não pede nada** e avisa `semLogin`.
- **Não há paginação conhecida.** A tela trata 50 itens como lista cortada
  (`e.length>=50 ? Math.min(...ids)` no bundle). Se voltarem **50**, o inject tenta UMA vez
  `?limit=1000&per_page=1000` (**nomes não medidos**) e fica com a resposta maior; se a casa
  ignorar, ficam os 50 e a mensagem leva `cheio: true` (aposta mais antiga fora do alcance).

### 2.5 Campos da API (da gravação + bundle)

| Campo | Leitura |
|---|---|
| `reference` | o código (`sb_4gjayra47j3wgp80mr8c`), o "ID da aposta" do card (bundle) |
| `id` | numérico interno (768) |
| `mode` | `single` · `multi` · `builder` (criar aposta; sem amostra) |
| `stake` | número, em **reais** (`potential_return` = `stake` × `total_odds` nas 9) |
| `total_odds` | odd do bilhete |
| `potential_return` | o retorno **potencial** da colocação |
| `payout` | o que **pagou** (null na aberta) |
| `status` | `pending` · `won` · `lost` · `void` · `cashout` · `refunded` (de-para `Xl` da tela; só `pending` medido) |
| `placed_at`, `settled_at` | colocação e liquidação, ISO com fuso `-03:00` |
| `cashout` | `{value, available, reason}`: a **oferta** da aberta, não é dinheiro |
| `selections[]` | `match`, `home`, `away`, `league`, `sport` (código: `tennis`), `market` (código), `selection` (código), `line`, `odds`, `commence` (**início do evento**), `live`, `result`, `parcial`, `pa`, `super`, `ev_status`, `placar_final`, `ext` |

---

## 3. ID do bilhete

- **`reference`**, `sb_` + 20 caracteres → dedup forte por ID. O `id` (768) sobe no bloco como
  "id interno".
- O card mostra o `reference` com botão de copiar (`esportes.idAposta` + `s.reference`, no
  bundle). **Não conferido num card real.**

---

## 4. Data

A coluna Data é o **início do evento** (`selections[].commence`); na múltipla, o **mais recente**
das pernas (o bloco escreve `Data (evento mais recente)`). A colocação sobe ao lado, só como
contexto.

---

## 5. Status e Resultado

Pelo **dinheiro** (`payout`), com o `status` cru concordando:

| `status` | Dinheiro | Pernas (`result`) | Resultado |
|---|---|---|---|
| `pending` | — | — | aberta (**medido**) |
| qualquer | `payout` = `stake` | — | `V` (rede do dinheiro; `void` e `refunded`) |
| `won` | `payout` = `stake` × `total_odds` no centavo | — | `W` |
| `lost` | `payout` 0 ou nulo | alguma `lost` | `L` |
| `lost` | `payout` > 0 | — | a conferir (a tela chama de "Retorno parcial": meia derrota) |
| `cashout` / outro / não fecha | — | — | a conferir (o texto leva à IA) |

Resultado da perna: `result` (`pending` · `won` · `lost` · `void`) e, por cima dele, `parcial`
(`half_won` · `half_lost`, "Ganhou/Perdeu metade" na tela). `pa: 2` é pagamento antecipado já
pago (a tela conta a perna como ganha). Perna meia e pagamento antecipado sobem "a conferir".

---

## 6. Boost / promoção

`selections[].super` (super odd, com `texto`) existe e veio nulo. **Sem amostra**: "a conferir" e
o adaptador recusa.

---

## 7. Cashout

`POST /api/sportsbook/bet/{id}/cashout` existe; `status: cashout` com `payout` é o encerrado. A
oferta da aberta (`cashout.value`: 360 sobre 400 apostados) **não é retorno**. **Sem amostra**:
"a conferir".

---

## 8. Bônus

Nada na lista. Sem amostra.

---

## 9. Mapa de mercados (DeuSorte → `Aposta` global)

O mercado e a seleção chegam em **código**. O nome do mercado vem da tabela da **própria casa**
(242 códigos, copiada do bundle em 10/12/2026 para `app/adaptadores/ds_mercados.json`; o
`content.js` leva uma cópia, e o harness trava as duas iguais). A seleção só é traduzida nos
tokens que a tela trata igual em todo mercado: `home`/`away` (o nome do time), `draw` (Empate),
`over`/`under` com linha (Mais/Menos de), `yes`/`no` (Sim/Não). **O resto sobe cru**, com o
código ao lado (`Total de Sets: seleção "2"`): leia com o mandante, o visitante e a linha.

Medidos (todos tênis): `tn_ssa` "Fora Vence Sem Perder Set" (`no` → o visitante NÃO vence sem
perder set), `tn_ssh` "Casa Vence Sem Perder Set", `set_total` "Total de Sets" (`2` → 2 sets).
"Casa"/"Fora" no nome do mercado são o mandante/visitante do `Jogo`. Esporte: o `sport` vem em
código inglês (`tennis` = Tênis). Segue o global; entra aqui só o que for confirmado.

---

## 10. Stake

`stake`, número (`400`). O potencial é `potential_return`, que só entra no bloco da aberta.

---

## 11. Odds

`total_odds` do bilhete (na tripla, `10.568`). Odd **nunca** truncada. Cada perna tem a sua, que
sobe como "Odd da seleção".

---

## 12. Ruído a ignorar

`/api/sportsbook/events` (vitrine, ~750 KB por chamada), `/resumo`, `/super-odds`, `/search` e o
`/api/user` (dados pessoais, nunca entra).

---

## 13. Pegadinhas (resumo rápido)

1. **Captura não validada** — veio pelo ensino, só com abertas; a 1ª captura do Gabriel é a prova (§14).
2. **Bearer, não cookie** — sem o token do storage a casa não reconhece ninguém (§2).
3. **Mercado e seleção em código** — o nome sai da tabela da casa; seleção não genérica sobe crua (§9).
4. **`lost` com dinheiro** — é meia derrota ("Retorno parcial"), nunca `L` (§5).
5. **Sem paginação conhecida** — 50 por vez; `cheio` no autodiagnóstico (§2).

---

## 14. Validações específicas

**O que a 1ª captura real precisa confirmar** (pendente, `BACKLOG.md` 3.28):

- [ ] O código do card é o `reference` (`sb_…`)?
- [ ] Contagem capturada == o que o histórico mostra (as liquidadas inclusive: a amostra não tinha nenhuma).
- [ ] Ganha e perdida lidas certo contra a tela (`payout` e o `result` de cada perna).
- [ ] Botão Conectar provado em produção (`_casaConectavel('Deu Sorte')`, com controle negativo).
- [ ] Depois disso: sair do `PRINT_LIBERADO` e entrar nas 3 listas da Ficha.

---

## 15. Exemplos golden (bilhetes reais)

Da gravação de ensino #6 (sem leitura de card, todas em aberto):

| Código | Tipo | Stake | Odd | Potencial | Início (SP) | Resultado |
|---|---|---|---|---|---|---|
| `sb_4gjayra47j3wgp80mr8c` | simples | 400 | 2,5 | 1000 | 10/12/2026 15:00 | aberta |
| `sb_bulxeinsqh5pzjpifhwo` | tripla | 300 | 10,568 | 3170,4 | (o mais recente das 3) | aberta |

---

## Feedback para a camada global / MODELO

1. Primeira casa do ensino com **mercado em código**: a tabela de nomes da própria casa estava
   inteira no JS público. Copiá-la (com data e URL) é traduzir, não inventar; já o rótulo da
   seleção depende de uma função por mercado, e só os ramos genéricos vieram junto.
