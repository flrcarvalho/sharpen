# CASA_ODDSTURBO
## Camada de tradução — Oddsturbo → padrão global (FDC Capital)

> Este arquivo descreve **apenas** as particularidades da Oddsturbo.
> Toda regra de estrutura, taxonomia, descrição, resultado e **cálculo** de odd vive nos masters globais. Este arquivo **traduz**; não redefine.
> **Cálculo é global, localização é da casa.**
>
> Autoridades globais: `MASTER_OUTPUT_2026`, `MASTER_ESPORTES_2026`, `MASTER_APOSTAS_2026`, `MASTER_DESCRICAO_2026`, `MASTER_RESULTADO_2026`, `MASTER_PIPELINE_2026`.
> Saída final: **TSV** (ver `MASTER_OUTPUT_2026`).

> **Captura VALIDADA na 1ª captura real do Arruda (02/12/2026, 15:11, SharpenUp 0.8.0).** Não
> temos conta: o recon e a validação são dele. A captura gravou 14 bilhetes (10 abertos, 3 L,
> 1 W) e bateu com o harness (JLV7SD36 W @ 10,17315). O que ainda falta está em §14. A casa
> segue em `captura.PRINT_LIBERADO` até a decisão de tirá-la.

---

## 1. Identidade

- Casa canônica: `Oddsturbo` (t minúsculo) · site: `oddsturbo.com` · apostas nas abas
  **Em aberto** e **Resolvidas** (o caminho exato da tela não foi visto).
- Locale: pt-BR. Mercado e seleção em **português** (`Handicap Asiático`, `Mais/Menos
  Asiático - Escanteios`, `Empate Anula Aposta`); times e ligas verbatim; o esporte vem só como
  `sportId` numérico, e o caminho do escudo dá o nome em inglês (`football`, `basketball`).
- Moeda: **real** (a API não manda campo de moeda).
- Dinheiro do bilhete em **texto com ponto** (`"150.00"`); odd do bilhete em texto
  (`"10.173"`), odd da perna em número (`2.35`).
- Plataforma **PRÓPRIA**: site Next.js, API no mesmo domínio sob `/api/` (visto sem login:
  `/api/esportes`, `/api/auth/session`, `/api/conta/giros`). Não é Altenar, BetBy,
  BetConstruct nem Kambi. Família `ot` (inject `ot_inject.js`).
- ⚠️ **O rodapé mostra "solutiplay"**, provável fornecedor white-label. **Outra casa Solutiplay
  pode virar ESPELHO desta** (mesmo inject, formatador e adaptador, como Tivo/Betfast e as
  Altenar). Ao reconhecer casa nova, procure `solutiplay` no rodapé e `apostas?aba=` no F12.
- `Parceiro` / `Tipster`: não preenchidos na extração — vêm do workspace da app.

> **Grafia (s473):** `Oddsturbo`, a da base, não a da marca (`OddsTurbo`). Medido em
> 02/12/2026 com `ILIKE '%turbo%'`: 14 bilhetes (Gabriel, por print), 1 conta, 1 `casas_meta`,
> 28 `correcoes`, 6 `uso_tokens`, nada em `casa_config` nem `tipsters.casas`, uma grafia só.

---

## 2. Modo de ingestão e layout  ⭐

### 2.1 Modo de ingestão

**Captura por API, passivo + replay** (SharpenUp · `extensor/ot_inject.js`).

```
GET …/apostas?aba=aberto                                   (aba Em aberto)
GET …/apostas?aba=resolvidas&status=resolvidas&page=1      (aba Resolvidas)
→ { "bilhetes": [ … ], "pagina": 1, "temMais": false }
```

O que se sabe, e de onde:

- **Os dois nomes de requisição** vieram de print do DevTools (Arruda, 02/12/2026). **O caminho
  antes de `apostas` NÃO foi visto.** O provável é `/api/conta/apostas` (a área logada usa
  `/api/conta/giros`), mas nada está cravado: o hook casa qualquer URL **do mesmo host** cujo
  caminho termine em `apostas` com `aba=` na query, e o replay usa o caminho **aprendido**.
- **Sem a tela pedir a lista, o inject não pede nada** (sem busca a frio por caminho chutado) e
  avisa `semUrl`: o robô espera 60 s e manda abrir "Minhas apostas". Se a 1ª captura mostrar
  que a tela NÃO chama a API (lista no HTML, como CopaWin e GiroCerto), essa decisão se reabre.
- **Paginação:** `pagina` + `temMais`, sem total. O fim autoritativo é `temMais:false`. A aba
  Resolvidas é pedida com `page=N`; a Em aberto vai sem `page` na 1ª página (como a tela) e
  com `page=N` daí em diante. Rede de segurança: 200 páginas por aba, página que volta com
  outro número e página sem código novo. **Só a página 1 foi vista**, com `temMais:false`.
- Autenticação: presume-se o cookie; o inject reusa os cabeçalhos da requisição da tela.

### 2.3 Layout do bilhete (card)

**Não visto.** O código de 8 caracteres provavelmente é o do card; confirmar na validação.

---

## 2.5 Campos da API (o que o inject entrega)

| Campo | Na amostra de 02/12/2026 |
|---|---|
| `code` | 8 caracteres `[A-Z0-9]` (`JLV7SD36`), sem 0, O, 1 nem I → `[Código:]` |
| `id` | UUID interno. **Nunca** vai para o marcador |
| `slip_type` | `multiple` nas 5. A simples não foi vista |
| `status` | `pending` · `won` · `lost` |
| `total_stake` | stake em R$ (texto) |
| `total_odds` | ⚠️ produto das pernas **arredondado a 3 casas**; **não** é refeito com perna devolvida |
| `potential_payout` | stake × `total_odds`; ⚠️ **não muda** com perna meia já liquidada. Nunca entra como dinheiro |
| `actual_payout` | **o dinheiro que voltou**: `null` na aberta, `"0.00"` na perdida |
| `placed_at` · `settled_at` | ISO **UTC** com `Z` |
| `ao_vivo` · `combos` · `super_odd` · `odd_normal` · `super_odd_id` · `boost_id` · `freebet` · `stake_bonus` | `false` / `null` / `"0.00"` em toda a amostra |
| `pernas[]` | `jogo`, `casa`, `fora`, `inicio` (UTC, `+00:00`), `liga`, `sportId`, `fi`, `mercado`, `opcao`, `odd`, `status`, `placar`, `escudos`, `opcaoId`, `grupo`, `pagamentoAntecipado`, `paAlvo`, `resolvidoPor` |
| `pernas[].status` | `pending` · `won` · `lost` · `half_won` · `refunded` |
| `pernas[].sportId` | `6046` futebol, `48242` basquete, `131506` futebol americano (Jogano, s484) (ids no padrão LSports) |

> `fi` e o `opcaoId` (`<fi>_<mercado>_<seleção><fi>`) têm cara de feed estilo bet365 (o "FI" é
> o id de evento da bet365). Só uma pista para o recon de espelho.

**Ficha (s473):** adaptador `app/adaptadores/ot.py`, gate `tests/test_adaptador_ot.py`. Aceita a
MÚLTIPLA aberta, perdida, anulada (retorno = stake) e ganha cujo dinheiro fecha (§5); recusa o
resto, que vai à IA pelo texto: simples, sistema, super odd/boost, freebet, `stake_bonus`,
pagamento antecipado, múltipla ganha com perna meia e status desconhecido. Na fixture:
**5 de 5 aceitas**. A virada da Ficha (variáveis da Railway) espera a 1ª captura real.

---

## 3. ID do bilhete

`code` do bilhete (`JLV7SD36`). Os 14 bilhetes que a base já tinha (Gabriel, por print, todos
com `codigo_ocr`) usam o mesmo formato: 8 caracteres em todos, mesmo alfabeto. Por isso a
Migração B' deve adotá-los quando a captura trouxer o código verdadeiro.

---

## 4. Data

- **Coluna Data = dia do EVENTO em Brasília** (`pernas[].inicio` UTC → São Paulo), a perna
  mais recente (`MASTER_OUTPUT §4`). ⚠️ `2026-12-02T01:30:00+00:00` é **01/12** às 22:30: 3 das
  5 múltiplas da amostra mudariam de dia lidas em UTC.
- O bloco também leva a colocação (`placed_at`).

---

## 5. Status e Resultado

| `status` · pernas · dinheiro (`actual_payout`) | Leitura | Código |
|---|---|---|
| `pending` | Em aberto | *(vazio — não liquidar)* |
| `lost` · retorno 0 | Perdeu | `L`, odd = `total_odds` |
| qualquer liquidada · retorno = stake | Devolvida (rede do dinheiro) | `V` |
| `won` · todas `won` · retorno = stake × produto cheio das pernas (1 centavo) | Ganhou | `W`, odd = a que fecha (casa, senão produto) |
| `won` · retorno = stake × `total_odds` | Ganhou | `W`, odd da casa |
| `won` · pernas `won`/`refunded`/meia · retorno = stake × produto dos fatores | Ganhou com perna devolvida ou meia | `W`, odd = retorno ÷ stake |
| simples `won` · perna `half_won` · retorno = stake ÷ 2 × odd + stake ÷ 2 | Meia vitória | `HW` (sem amostra de simples) |
| simples `lost` · perna `half_lost` · retorno = stake ÷ 2 | Meia derrota | `HL` (sem amostra) |
| sistema, freebet, `stake_bonus`, status novo, retorno que não fecha | sobe cru | *(a conferir)* |

Fator de cada perna: `won` = odd · `refunded` = 1 · `half_won` = (odd + 1) ÷ 2 · `half_lost` =
0,5 · `lost` = 0. Meia dentro de múltipla é `W` com odd = retorno ÷ stake (`MASTER_RESULTADO
§5.6`), nunca `HW`/`HL`.

O bloco sempre leva `Status (API): status … · slip_type …`. Medido: `pending` 1, `won` 1, `lost` 3.

---

## 6. Boost / promoção

O nome da casa e os campos `super_odd`, `odd_normal`, `super_odd_id` e `boost_id` dizem que há
"super odd". Nenhuma aposta da amostra é turbinada. O formatador mostra `super odd (odd normal
X)` no `Status (API)` e deixa o dinheiro decidir; a Ficha **recusa**. Turbinada real: salvar o
JSON como fixture antes de liberar.

---

## 7. Cashout

Sem amostra. As pernas têm `pagamentoAntecipado`, `paAlvo` e `resolvidoPor` (vazios na
amostra). Status de cashout desconhecido sobe **a conferir**; a Ficha recusa perna com
pagamento antecipado ou `resolvidoPor`.

---

## 8. Bônus

`freebet` e `stake_bonus` no bilhete (`false` / `"0.00"` na amostra). Sobem a conferir até ser
medidos (`MASTER_RESULTADO §5.8` decide o resto).

---

## 9. Mapa de mercados (Oddsturbo → `Aposta` global)

Mercados vistos: `Handicap Asiático`, `1º Tempo - Handicap Asiático`, `Mais/Menos Asiático -
Escanteios`, `Mais/Menos em Escanteios - 1º Tempo`, `Handicap de Escanteios`, `Linha Asiática
(Gols)`, `Resultado Final`, `Empate Anula Aposta` (futebol) e `Total de Pontos` (basquete). A
categoria sai do `MASTER_APOSTAS` pelo objeto medido, sem atalho aqui.

---

## 10. Stake

`total_stake`, em R$.

---

## 11. Odds

- **L, V e aberta:** `total_odds` (a da casa, 3 casas).
- **W:** a odd que fecha o retorno em meio centavo, na ordem do `ficha._odd`: a da casa, senão o
  produto cheio das pernas, senão retorno ÷ stake. JLV7SD36: a `total_odds` é 10,173 e erra 2
  centavos; o produto 10,17315 fecha (150 × 10,17315 = 1.525,97).
- Odd **nunca** truncada; decimal com vírgula.

---

## 12. Ruído a ignorar

- `id` (UUID), `opcaoId`, `fi`, `grupo`, `paAlvo`, `escudos` (só o nome do esporte no caminho).
- `potential_payout` fora da aberta.

---

## 13. Pegadinhas (resumo rápido)

1. **`total_odds` arredondada a 3 casas**; o pagamento usa o produto cheio (§11).
2. **`total_odds` não exclui a perna devolvida** (CB5U6FB2: 14,124 com a de 2,2 `refunded`) (§5).
3. **Potencial da aberta não muda com perna meia** (TF2R67GZ) (§2.5).
4. **Data em UTC** vira o dia seguinte depois das 21h de Brasília (§4).
5. **Caminho da URL não visto**: o inject aprende da tela (§2.1).

---

## 14. Validações específicas

**1ª captura real do Arruda (02/12/2026):**

- [x] **A tela chama a API e o inject aprende o caminho:** 14 bilhetes gravados, iguais ao
      harness. O caminho exato não foi lido (o console da aba mostra
      `[SharpenUp ot_inject] lista aprendida em <caminho>`).
- [ ] **A paginação:** NÃO medida. Falta uma conta com mais de uma página de Resolvidas
      (`temMais:true`), o tamanho de página, `page=2`, e se a aba Em aberto pagina.
- [ ] **Status fora da amostra:** a perna `half_lost` já apareceu nos crus. Salvar os crus reais
      (`captura_crua`, casa `ODDSTURBO`) como fixture e trocar o clone do harness. Falta ver
      simples, anulada, cashout, super odd e freebet.
- [ ] Que o `code` é o código do card, e a odd que o card mostra (10,173?).
- [x] ~~Migração B' dos 14 de print do Gabriel~~: ele os apagou à mão em 02/12 15:08 (lixeira).
- [ ] Tirar a casa de `PRINT_LIBERADO` e pedir a virada da Ficha.

---

## 15. Exemplos golden (bilhetes reais)

Recon de 02/12/2026 (**5 múltiplas de R$ 150**): `extensor/harness/fixtures/oddsturbo.aberto.json`
e `oddsturbo.resolvidas.json`. Fonte = **o dinheiro do JSON** (o card não foi lido).

| Código | Estado | Odd casa | Retorno (R$) | Resultado | Odd gravada | Colocação (SP) | Evento (SP) |
|---|---|---|---|---|---|---|---|
| JLV7SD36 | `won` | 10,173 | 1.525,97 | `W` | 10,17315 | 01/12/2026 14:08 | 01/12/2026 16:45 |
| W7AMMB5Z | `lost` | 9,792 | 0 | `L` | 9,792 | 01/12/2026 14:11 | 01/12/2026 22:30 |
| CB5U6FB2 | `lost` (perna `refunded`) | 14,124 | 0 | `L` | 14,124 | 01/12/2026 14:05 | 01/12/2026 22:30 |
| E2LXA8TL | `lost` | 12,65 | 0 | `L` | 12,65 | 01/12/2026 14:03 | 01/12/2026 22:30 |
| TF2R67GZ | `pending` (perna `half_won`) | 6,435 | — (potencial 965,25) | aberta | 6,435 | 01/12/2026 14:09 | 02/12/2026 16:30 |

**Sem amostra:** simples · anulada · ganha com perna devolvida ou meia · cashout · super odd ·
freebet · `stake_bonus` · sistema · 2ª página.

---

## 16. Roteiro da 1ª captura

1. Instalar a extensão **SharpenUp 0.8.0** e dar **Ctrl+Shift+R** na aba da Oddsturbo **e** na
   aba do painel.
2. Abrir `oddsturbo.com` logado e **abrir "Minhas apostas"** (Em aberto ou Resolvidas): é dessa
   requisição que o inject aprende o caminho.
3. Conectar → Copiar bilhetes. O toast diz `respostas` e `vistos`; "abra Minhas apostas" =
   a tela ainda não pediu a lista.
4. Conferir no dashboard: contagem, código de 8 caracteres, data do evento, a odd da ganha.
5. Cumprir os itens da §14.

---

## Feedback para a camada global / MODELO

1. **Odd do bilhete arredondada abaixo do que paga.** A ganha não fecha pela odd da casa e
   fecha pelo produto das pernas: a ordem "casa, produto, retorno ÷ stake" do `ficha._odd`
   resolve sem regra de casa.
2. **Caminho de API não visto.** Primeira casa ligada só com o NOME da requisição: o inject
   aprende o caminho da tela em vez de cravá-lo.
