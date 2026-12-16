// Betaro Bet (Altenar / BIA) — 15ª casa do motor, ESPELHO das outras Altenar (s480). A terceira
// Altenar que chegou pelo ENSINO: o Gabriel gravou a página de apostas com o New Bookies
// [Sharpenup] em 15/12/2026 (pacote de ensino #9).
//
// Sem inject, formatador ou robô próprios: reusa `vb_inject.js`, `formatTicketVB` e
// `roboVBPassive`. Este caso prova que o MESMO inject engancha NA ABA desta casa, que o
// `integration` dela sobrevive ao replay, e lê os bilhetes REAIS da gravação.
//
// O que sustenta o espelho, MEDIDO no pacote de ensino #9 (conta do Gabriel, logado):
//   • a página `betarobet.com/sports` dispara o EXPANDIDO
//     (`POST sb2bethistory-gateway-altenar2.biahosted.com/api/WidgetReports/widgetExpandedBetHistory`,
//     6 vezes na gravação, uma por aba/filtro) depois do `WidgetAuth/SignIn` do mesmo cluster;
//   • o corpo real: `integration=apuesterapido4` (da PLATAFORMA, o MESMO da Velvetspin: a casa é o
//     HOST da aba, `captura.casa_de_host`), `culture=pt-BR`, `numFormat=pt-BR`, `countryCode=BR`,
//     `timezoneOffset=180`, `pageSize=10`; filtros de status por aba (`[1,8,21,2,4,18]` todas,
//     `[1,8,21]` ganhas, `[2]` perdidas, `[4,18]`, `[0,10,3,17,20]` abertas);
//   • resposta `{bets, isLastPage}`, `id` numérico de 10 dígitos (`5784598793`), moeda `BRL`.
//
// PROCEDÊNCIA: `betarobet.settled.json` (3: 1 ganha + 2 perdidas, todas múltiplas) é a resposta da
// aba "todas" da gravação, com os nomes que o gravador já tinha redigido trocados por `(omitido)`.
// Sem saldo nem id de usuário na resposta. A aba de abertas veio VAZIA (`bets: []`). Os valores
// esperados abaixo (odd, retorno, stake, bônus) são os do bilhete da casa, não do código: a ganha
// fecha pela régua do dinheiro, `357,14 × 9,84 = 3.514,26 + bônus 63,14 = 3.577,40` (a casa
// estampa 3.577,39), e por isso a odd do bloco é `retorno ÷ stake`, não a `totalOdds`.
//
// O QUE ESTE CASO **NÃO** COBRE: aberta, simples, anulada e cashout DESTA casa (a amostra não
// tinha; abertas travadas em `estrelabet`, `sportaza` e `betbluff`); o compacto (a gravação só viu
// o expandido; travado em `velvetspin`, `sportaza` e `betpix365`); a paginação além da 1ª página
// (`esportiva`, `jogodeouro`, `vaidebet`); o CORS deste tenant; e o registro (manifest/popup/
// `_HOSTS_POR_CASA`/botão Conectar), que é do `tools/audit_sharpenup.py`. A 1ª captura real do
// Gabriel é a validação.
//
// Mutação (16/12/2026) no `vb_inject.js`: 2 aplicadas, 2 detectadas (corpo do replay montado do
// zero, perdendo o `integration`; aba aberta nunca pedida, que só a "aba todas" acusa: na aba de
// abertas o pedido inicial da própria página já leva o status 0). As do formatador (odd de W pelo
// retorno, bônus, código) não foram mutadas aqui: as mesmas linhas estão travadas por `estrelabet`,
// `esportiva`, `sportaza` e `betbluff`.
import { rodarInject, carregarContent, fixture } from "../sandbox.mjs";

export const casa = "betarobet";

const CORPO = (statuses) => JSON.stringify({
  dateTo: "2026-12-16T02:59:59.999Z", culture: "pt-BR", dateFrom: "2026-11-16T03:00:00.000Z",
  liveOnly: false, pageSize: 10, statuses, numFormat: "pt-BR", deviceType: 1, pageNumber: 1,
  countryCode: "BR", integration: "apuesterapido4", timezoneOffset: 180,
});
const CORPO_RESOLVIDAS = CORPO([1, 8, 21, 2, 4, 18]);
const CORPO_ABERTAS = CORPO([0, 10, 3, 17, 20]);

const URL_EXPANDIDO = "https://sb2bethistory-gateway-altenar2.biahosted.com/api/WidgetReports/widgetExpandedBetHistory";
const HREF = "https://betarobet.com/sports";
const HEADERS_PAGINA = { Authorization: "Bearer harness-token-betarobet", "Content-Type": "application/json" };
const N_TOTAL = 3;
const VAZIA = JSON.stringify({ bets: [], isLastPage: true });   // a aba de abertas da gravação

function servidor() {
  const resolvidas = fixture("betarobet.settled.json");
  const pedidos = [];
  const resp = (url, opts) => {
    if (!url.includes("widgetExpandedBetHistory")) return null;
    const hdr = (opts && opts.headers) || {};
    if (!hdr.Authorization) return null;
    const body = String((opts && opts.body) || "");
    pedidos.push(body);
    let o = null;
    try { o = JSON.parse(body); } catch (e) { return null; }
    const sts = Array.isArray(o.statuses) ? o.statuses : [];
    const pag = Number(o.pageNumber) || 1;
    if (pag !== 1) return VAZIA;
    return sts.includes(0) ? VAZIA : resolvidas;
  };
  return { resp, pedidos };
}

async function umClique(corpoInicial, { href = HREF } = {}) {
  const srv = servidor();
  const { ultima } = await rodarInject({
    inject: "vb_inject.js",          // ← o MESMO das outras Altenar
    href,
    urlInicial: URL_EXPANDIDO,
    corpoInicial,
    optsInicial: { method: "POST", headers: HEADERS_PAGINA, body: corpoInicial },
    pedido: "__sharpenupVBReq",
    ms: 1200,
    responder: srv.resp,
  });
  return { ultima, pedidos: srv.pedidos };
}

const pediuStatus = (pedidos, n) =>
  pedidos.some((b) => { try { return JSON.parse(b).statuses.includes(n); } catch (e) { return false; } });

// Valores do bilhete da casa (resposta real da gravação).
const ESPERADO = [
  { id: "5784598793", status: "Ganho → W", odd: "10,01677213", stake: "R$ 357,14", retorno: "R$ 3577,39",
    bonus: "R$ 63,14", pernas: 3 },
  { id: "5784804643", status: "Perdeu → L", odd: "4,00911", stake: "R$ 500,00", retorno: null, pernas: 2 },
  { id: "5784660488", status: "Perdeu → L", odd: "7,015943", stake: "R$ 500,00", retorno: null, pernas: 3 },
];

export async function rodar() {
  const falhas = [];
  let testes = 0;
  let colhido = null;

  // ── 1. Um clique = as duas listas, com o integration DESTA casa ──
  for (const [rotulo, corpo] of [["aba todas", CORPO_RESOLVIDAS], ["aba abertas", CORPO_ABERTAS]]) {
    const { ultima, pedidos } = await umClique(corpo);
    testes++;
    if (!ultima) { falhas.push(`${rotulo}: o inject não emitiu nenhuma mensagem`); continue; }
    if (!ultima.hook) falhas.push(`${rotulo}: o inject não sinalizou 'hook' rodando em betarobet.com`);
    if (!ultima.fim) falhas.push(`${rotulo}: não sinalizou 'fim' — o robô ficaria esperando o teto`);
    const bets = ultima.bets || [];
    if (bets.length !== N_TOTAL) falhas.push(`${rotulo}: esperava ${N_TOTAL} bilhetes, vieram ${bets.length}`);
    if (!pediuStatus(pedidos, 0)) falhas.push(`${rotulo}: nunca pediu a aba ABERTA — aposta em aberto sumiria`);
    if (!pediuStatus(pedidos, 2)) falhas.push(`${rotulo}: nunca pediu as PERDIDAS`);
    const doReplay = pedidos.slice(1);
    if (!doReplay.length) falhas.push(`${rotulo}: o replay não fez nenhuma requisição`);
    if (doReplay.some((b) => !/"integration"\s*:\s*"apuesterapido4"/.test(b)))
      falhas.push(`${rotulo}: o replay perdeu o "integration":"apuesterapido4" do corpo aprendido`);
    if (!colhido && bets.length) colhido = bets;
  }
  if (!colhido) return { falhas: falhas.concat(["nenhum bilhete colhido — o resto do caso não roda"]), testes };

  // ── 2. Leitura dos bilhetes REAIS, contra o valor da casa ──
  const fmt = carregarContent().pegar("formatTicketVB");
  const porId = new Map(colhido.map((b) => [String(b.id), b]));
  for (const e of ESPERADO) {
    testes++;
    const b = porId.get(e.id);
    if (!b) { falhas.push(`${e.id}: bilhete não colhido`); continue; }
    const t = fmt(b);
    if (!t.startsWith(`[Código: ${e.id}]`)) falhas.push(`${e.id}: 1ª linha não é o [Código:]`);
    if (!t.includes(`Status: ${e.status}`)) falhas.push(`${e.id}: status esperado "${e.status}"`);
    if (!new RegExp(`^Odd: ${e.odd.replace(/[.,]/g, "\\$&")}$`, "m").test(t))
      falhas.push(`${e.id}: odd esperada ${e.odd} (nunca truncada, decimal com vírgula)`);
    if (!t.includes(`Stake: ${e.stake}`)) falhas.push(`${e.id}: stake esperada ${e.stake}`);
    if (e.retorno && !t.includes(`Retorno: ${e.retorno}`)) falhas.push(`${e.id}: retorno esperado ${e.retorno}`);
    if (!e.retorno && /^Retorno: /m.test(t)) falhas.push(`${e.id}: perdida escreveu "Retorno:"`);
    if (e.bonus && !t.includes(`bônus (${e.bonus})`)) falhas.push(`${e.id}: bônus ${e.bonus} fora do bloco`);
    if (!t.includes(`Múltipla (${e.pernas} seleções)`)) falhas.push(`${e.id}: esperava "Múltipla (${e.pernas} seleções)"`);
  }
  for (const b of colhido) {
    testes++;
    if (!/^\d{10}$/.test(String(b.id))) falhas.push(`${b.id}: id fora do formato numérico de 10 dígitos do motor`);
  }

  // ── 3. Espelho: o mesmo lote pelo host da VaideBet dá blocos IDÊNTICOS ──
  {
    testes++;
    const { ultima: pelaVB } = await umClique(CORPO_RESOLVIDAS,
      { href: "https://www.vaidebet.bet.br/sports?shareCode=IHLBJGT77FZ#/betHistory" });
    const vb = new Map(((pelaVB && pelaVB.bets) || []).map((b) => [String(b.id), b]));
    if (vb.size !== colhido.length) {
      falhas.push(`espelho: host vaidebet capturou ${vb.size} e host betarobet ${colhido.length}`);
    } else {
      const dif = colhido.filter((b) => { const o = vb.get(String(b.id)); return !o || fmt(o) !== fmt(b); });
      if (dif.length) falhas.push(`espelho: ${dif.length} bloco(s) diferem entre os dois hosts`);
    }
  }

  return { falhas, testes };
}
