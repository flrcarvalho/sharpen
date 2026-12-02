# CASA_99PLAY
## Camada de tradução — 99play → padrão global (FDC Capital)

> Este arquivo descreve **apenas** as particularidades da 99play.
> Toda regra de estrutura, taxonomia, descrição, resultado e **cálculo** de odd vive nos masters globais. Este arquivo **traduz**; não redefine.
> **Cálculo é global, localização é da casa.**
>
> Autoridades globais: `MASTER_OUTPUT_2026`, `MASTER_ESPORTES_2026`, `MASTER_APOSTAS_2026`, `MASTER_DESCRICAO_2026`, `MASTER_RESULTADO_2026`, `MASTER_PIPELINE_2026`.
> Saída final: **TSV** (ver `MASTER_OUTPUT_2026`).

---

> ⚠️ **CAPTURA NÃO VALIDADA (s472, 02/12/2026).** A casa entrou no SharpenUp **sem conta de
> teste**: o harness roda com bilhetes da Estrela Bet e nada foi provado de ponta a ponta. A
> validação depende da **1ª captura real de um usuário**, que precisa confirmar os três pontos
> do §14 (widget, moeda, host). Até lá, não afirme que a captura funciona.

## 1. Identidade

- Casa canônica: `99play` · site: `99play.io` (cassino internacional). A seção de esportes fica
  em `https://99play.io/sports` (hash `#/overview`).
- Motor: **Altenar / BIA**, cluster `altenar2`. O `altenarWSDK` monta na própria página (window
  de topo): o SDK vem de `sb2wsdk-altenar2.biahosted.com/altenarWSDK.js` (CDN
  `sb2wsdk-cdn-altenar2.biahosted.net`).
- `integration=24games1`. **Não é o nome da marca**: parece ser o da plataforma por trás
  (`api-direto.aurumigaming.com`, `api.koraigaming.com`). Não decide a casa (§1.1).
- Moeda: **da conta**, como nas Altenar internacionais. Quem converte é o servidor, pela moeda do
  CADASTRO ([`docs/PLANO_MOEDA_POR_CONTA.md`](../docs/PLANO_MOEDA_POR_CONTA.md)). A única conta
  da base (Ja26, do Jaao26) está cadastrada em **BRL**; a moeda que a casa usa nessa conta **não
  foi medida** (cassino cripto pode ter conta em USDT, como a Betrebels).
- `Parceiro` / `Tipster`: não preenchidos na extração — vêm do workspace da app.

> **Grafia (s472):** `99play`, a da BASE, minúscula como a marca. Medido em 02/12/2026: `99play`
> em `parceiros` (1 conta, Jaao26), `bilhetes` (22: 10 de print do Jaao26 entre 23 e 25/10/2026 e
> 12 do bot do sohprops), `casas_meta`, `correcoes` e `uso_tokens`, sem outra grafia. Os
> bilhetes de print têm código numérico de 10 dígitos (`5568493385`), o formato do motor, e
> estão marcados `codigo_ocr`: a Migração B' adota a linha quando a captura trouxer o código.

### 1.1 Espelho da Kikobet/Tornadobet (e das outras Altenar)

Décima segunda casa do mesmo motor, provada no recon de 02/12/2026 (Chrome, **sem login**):

| Prova | 99play | Kikobet |
|---|---|---|
| SDK | `sb2wsdk-altenar2.biahosted.com` na página | idem |
| `integration` | `24games1` | `kikobet` |
| cluster | `altenar2` | `altenar2` |

**O `integration` não identifica a casa**, e isso foi conferido no código: o `vb_inject.js`
casa por **PATH** (`widgetExpandedBetHistory`) e só preserva o `integration` aprendido no
replay; no servidor, quem decide a casa é o **host da aba** (`captura.casa_de_host` contra o
`_HOSTS_POR_CASA`). Se outra marca da mesma plataforma aparecer com `24games1`, ela é outra casa
pelo host. Harness: `casos/99play.mjs`.

> **Ao mexer numa das Altenar, confira as outras.**

> ⚠️ **Host registrado: só `99play.io`** (manifest, `popup.js`, `_HOSTS_POR_CASA`; subdomínio
> engancha). O host da aba de **histórico** não foi visto (recon sem login). Se a casa usar
> outro domínio ou espelho, a extensão **não engancha** até ele entrar nos três lugares e sair
> versão nova. Sintoma: "0 bilhetes" com a aba aberta no histórico. Confira primeiro o host.

---

## 2. Modo de ingestão e layout

**Captura por API + replay** (SharpenUp · `extensor/vb_inject.js`, compartilhado). Endpoint,
abas (`statuses`), paginação (`pageNumber` até `isLastPage`) e autenticação (Bearer) idênticos à
[`CASA_ESTRELABET`](CASA_ESTRELABET.md) §2. **Não medido:** se o histórico desta casa dispara o
widget expandido ou só o compacto (como a Betpix365 e a Sportaza), se o gateway aceita
`credentials:"include"` para este tenant e se ele devolve vazio para janela larga
([`CASA_BETREBELS`](CASA_BETREBELS.md) §2.1). O inject cobre os três casos, e o harness exercita
os dois caminhos de widget.

**Ficha:** família `vb` (`app/adaptadores/vb.py`), a mesma das irmãs. `99PLAY` está em
`CASAS_COM_FICHA` (o gate `test_bloqueio_print` refaz a lista pelo manifest), mas **também em
`PRINT_LIBERADO`** (decisão do Feca, 02/12/2026): até hoje a casa só entrou por print, e
recusar o print antes de a captura ser provada a deixaria sem porta. **Não está nas 3 listas da
Railway** (`FICHA_SOMBRA_CASAS`, `FICHA_CASAS_VIRADAS`, `EXTRACAO_SEM_PENSAMENTO`): sem cru
real, não há o que conferir. Os dois passos são do BACKLOG, depois da 1ª captura.

---

## 3. ID do bilhete

- **Numérico, 10 dígitos**, como em toda Altenar → **dedup forte por ID**.

---

## 4. Data

**A coluna Data é a do EVENTO** (`MASTER_OUTPUT §4`), em Brasília, como nas irmãs.

---

## 5. Status e Resultado

Enum do motor, regra da [`CASA_ESPORTIVA`](CASA_ESPORTIVA.md) §5 (inclusive `status 8` = anulada).
Status desconhecido sobe cru e "a conferir".

---

## 6. Boost / promoção

Regras das irmãs ([`CASA_ESTRELABET`](CASA_ESTRELABET.md) §6). Retorno de aberta é **potencial**.

---

## 7. Cashout

Regra das irmãs ([`CASA_ESTRELABET`](CASA_ESTRELABET.md) §7). `cashOutValue` em aberta é oferta,
nunca liquidação.

---

## 8. Bônus

Regra das irmãs ([`CASA_ESTRELABET`](CASA_ESTRELABET.md) §8 e [`CASA_VAIDEBET`](CASA_VAIDEBET.md)).

---

## 9. Mapa de mercados (99play → `Aposta` global)

Sem amostra própria ainda: segue o global e o vocabulário Altenar já mapeado nas irmãs. O
`culture` do histórico não foi medido, então o idioma dos mercados também não. Entra aqui só o
que for **confirmado** no dado real desta casa.

---

## 10. Stake

`totalStake`, número. ⚠️ **O `formatTicketVB` rotula todo dinheiro como `R$`** e não escreve a
linha `Moeda:`. Numa conta em outra moeda o servidor converte pela moeda do cadastro, mas o aviso
de moeda divergente **não dispara**: conta cadastrada na moeda errada converte errado em silêncio.
A conta Ja26 está em BRL no cadastro; se a casa mostrar USDT, o cadastro muda **antes** da
captura.

---

## 11. Odds

Regra das irmãs: odd **nunca** truncada; W = `retorno ÷ stake` (bônus pago por fora da odd).

---

## 12. Ruído a ignorar

O mesmo das irmãs Altenar ([`CASA_ESTRELABET`](CASA_ESTRELABET.md)).

---

## 13. Pegadinhas (resumo rápido)

1. **Captura não validada** — entrou sem conta; a 1ª captura real é a prova (§14).
2. **`integration` da plataforma** — `24games1` não é a marca; a casa é o host (§1.1).
3. **Moeda da CONTA** — cassino cripto; confira o cadastro antes da 1ª captura (§10).
4. **Sem fixture própria** — o harness serve bilhetes da Estrela Bet no host desta casa.
5. **Print liberado** — exceção ao bloqueio de print da Ficha, até a validação (§2).

---

## 14. Validações específicas

**O que a 1ª captura real precisa confirmar** (pendente, `BACKLOG.md` 4.0zg):

- [ ] (a) **Widget:** a tela de histórico dispara o `widgetExpandedBetHistory` ou só o compacto
      (`widgetBetHistory`), como a Betpix365? Veja no F12 → Network, ou no log
      `[SharpenUp]` do inject.
- [ ] (b) **Moeda da conta:** BRL, USD ou USDT? O cadastro tem de bater **antes** da captura.
- [ ] (c) **Host da aba:** é mesmo `99play.io`? Outro domínio exige registro novo (§1.1).
- [ ] Contagem capturada == o que as abas do histórico mostram (abertas inclusive).
- [ ] Os 10 bilhetes de print do Jaao26 dedupam com a captura (mesmo código de 10 dígitos).
- [ ] Botão Conectar provado em produção (`_casaConectavel('99play')`, com controle negativo).
- [ ] Fixture da conta no harness, cards lidos na tela e corpo real (`culture`, `countryCode`,
      `timezoneOffset`) conferido; `CODIGO_EXEMPLO` trocado por um código capturado.
- [ ] Depois disso: sair do `PRINT_LIBERADO` e entrar nas 3 listas da Ficha.

---

## 15. Exemplos golden (bilhetes reais)

**Sem amostra de captura** (a casa entrou sem conta de teste, s472). O código `5568493385` é de
um bilhete de print real da base (Jaao26, 25/10/2026). A tabela golden entra na 1ª captura.

---

## Feedback para a camada global / MODELO

1. 12ª Altenar registrada sem linha nova de captura, como a Kikobet e a Tornadobet.
2. Primeira Altenar cujo `integration` é da plataforma e não da marca (`24games1`). Reforça que
   o host da aba é a identidade da casa; se outra marca da plataforma entrar, o `integration`
   vai repetir.
