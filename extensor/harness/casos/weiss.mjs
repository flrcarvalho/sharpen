// Weiss (Altenar / BIA) — 16ª casa do motor, ESPELHO das outras Altenar (s486). Chegou pelo
// ENSINO: o Feca gravou `weiss.bet/sport/betHistory` em 28/12/2026 (pacote de ensino #13).
//
// Sem inject, formatador ou robô próprios: reusa `vb_inject.js`, `formatTicketVB` e
// `roboVBPassive`. MEDIDO no pacote (conta do Feca, logado):
//   • a tela dispara SÓ o COMPACTO (`POST …/WidgetReports/widgetBetHistory`) e um
//     `WidgetGetBetDetails` por bilhete aberto na tela, como a Betpix365;
//   • corpo: `integration=weiss`, `culture=en-GB`, `numFormat=en-GB`, `pageSize=10`; abertas
//     `[0,10,3,20,17]`, resolvidas `[1,8,21,2,4,18]`;
//   • resposta `{bets, isLastPage}`, `id` de 10 dígitos, moeda **`UST`** (USDT).
//
// PROCEDÊNCIA: `weiss.compacto.json` são os 12 bilhetes REAIS do compacto (sem `selections`).
// `weiss.settled.json` (7) e `weiss.open.json` (3) são os `bet` REAIS dos `WidgetGetBetDetails`,
// remontados em `{bets, isLastPage}`: o objeto tem os mesmos campos do expandido das irmãs, menos
// `eventName`/`selectionsCount`, que o formatador não lê. Nomes redigidos → `(omitido)`.
//
// O QUE ESTE CASO **NÃO** COBRE: que o gateway responda o EXPANDIDO para `integration=weiss` (a
// gravação não o viu; suposição pelo precedente da Betpix365, a 1ª captura real confere); o CORS
// deste tenant; anulada e cashout desta casa; paginação além da 1ª página; a conversão da moeda
// (é do servidor: `tests/test_moeda_do_cru.py`); e o registro (`tools/audit_sharpenup.py`).
import { rodarInject, carregarContent, fixture } from "../sandbox.mjs";

export const casa = "weiss";

const CORPO = (statuses) => JSON.stringify({
  dateTo: "2026-12-29T02:59:59.999Z", culture: "en-GB", dateFrom: "2026-12-18T03:00:00.000Z",
  liveOnly: false, pageSize: 10, statuses, numFormat: "en-GB", deviceType: 1, pageNumber: 1,
  countryCode: "BR", integration: "weiss", timezoneOffset: 180,
});
const CORPO_RESOLVIDAS = CORPO([1, 8, 21, 2, 4, 18]);
const CORPO_ABERTAS = CORPO([0, 10, 3, 20, 17]);

const URL_COMPACTO = "https://sb2bethistory-gateway-altenar2.biahosted.com/api/WidgetReports/widgetBetHistory";
const HEADERS_PAGINA = { Authorization: "Bearer harness-token-weiss", "Content-Type": "application/json" };
const N_TOTAL = 10;
// Estão no compacto e não têm detalhe na gravação: se aparecerem, o compacto virou bilhete.
const SO_NO_COMPACTO = ["5825926189", "5825918174"];

function servidor() {
  const pedidos = [];
  let semAuth = 0;
  const resp = (url, opts) => {
    if (/\/widgetBetHistory/.test(url)) return fixture("weiss.compacto.json");
    if (!url.includes("widgetExpandedBetHistory")) return null;
    if (!((opts && opts.headers) || {}).Authorization) { semAuth++; return null; }
    const body = String((opts && opts.body) || "");
    pedidos.push(body);
    let o = null;
    try { o = JSON.parse(body); } catch (e) { return null; }
    if ((Number(o.pageNumber) || 1) !== 1) return JSON.stringify({ isLastPage: true, bets: [] });
    return fixture((o.statuses || []).includes(0) ? "weiss.open.json" : "weiss.settled.json");
  };
  return { resp, pedidos, semAuth: () => semAuth };
}

async function umClique(corpo, href = "https://weiss.bet/sport/betHistory") {
  const srv = servidor();
  const { ultima } = await rodarInject({
    inject: "vb_inject.js",          // ← o MESMO das outras Altenar
    href,
    urlInicial: URL_COMPACTO,
    optsInicial: { method: "POST", headers: HEADERS_PAGINA, body: corpo },
    pedido: "__sharpenupVBReq",
    ms: 1200,
    responder: srv.resp,
  });
  return { ultima, pedidos: srv.pedidos, semAuth: srv.semAuth() };
}

const pediuStatus = (pedidos, n) => pedidos.some((b) => (JSON.parse(b).statuses || []).includes(n));

const ABERTA = "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
// Valores do bilhete da casa (resposta real da gravação), não do código.
const ESPERADO = [
  { id: "5825922254", status: "Ganho → W", odd: "14,76", stake: "30,56", retorno: "451,02", tipo: "Múltipla (3 seleções)", esporte: "Futebol Americano" },
  { id: "5831250361", status: "Perdeu → L", odd: "2,3", stake: "43,12", tipo: "Simples", evento: "28/12/2026 17:15:00" },
  { id: "5825928956", status: "Perdeu → L", odd: "10,798375", stake: "40,00", tipo: "Múltipla (3 seleções)", evento: "27/12/2026 22:20:00" },
  { id: "5830548420", status: "Perdeu → L", odd: "6,045", stake: "22,92", tipo: "Múltipla (2 seleções)" },
  { id: "5831550020", status: ABERTA, odd: "2,45", stake: "50,00", potencial: "122,50", tipo: "Simples", esporte: "Futebol Americano", evento: "28/12/2026 22:15:00" },
  { id: "5831518642", status: ABERTA, odd: "13,800173", stake: "30,00", potencial: "414,01", tipo: "Múltipla (3 seleções)", esporte: "Dardos" },
];

export async function rodar() {
  const falhas = [];
  let testes = 0;
  let colhido = null;

  // ── 1. A página só chama o compacto; as duas listas saem do expandido ──
  for (const [rotulo, corpo] of [["aba resolvidas", CORPO_RESOLVIDAS], ["aba abertas", CORPO_ABERTAS]]) {
    const { ultima, pedidos, semAuth } = await umClique(corpo);
    testes++;
    if (!ultima) { falhas.push(`${rotulo}: o inject não emitiu nenhuma mensagem`); continue; }
    if (!ultima.hook) falhas.push(`${rotulo}: não sinalizou 'hook' rodando em weiss.bet`);
    if (!ultima.fim) falhas.push(`${rotulo}: não sinalizou 'fim' — o robô ficaria esperando o teto`);
    const bets = ultima.bets || [];
    if (bets.length !== N_TOTAL) falhas.push(`${rotulo}: esperava ${N_TOTAL} bilhetes, vieram ${bets.length}`);
    if (bets.some((b) => SO_NO_COMPACTO.includes(String(b.id)) || !(b.selections || []).length))
      falhas.push(`${rotulo}: bilhete do COMPACTO (sem selections) entrou no lote`);
    if (!pedidos.length) falhas.push(`${rotulo}: nunca pediu o expandido`);
    if (semAuth) falhas.push(`${rotulo}: replay sem o Authorization aprendido`);
    if (!pediuStatus(pedidos, 0)) falhas.push(`${rotulo}: nunca pediu as ABERTAS`);
    if (!pediuStatus(pedidos, 2)) falhas.push(`${rotulo}: nunca pediu as PERDIDAS`);
    if (pedidos.some((b) => JSON.parse(b).integration !== "weiss"))
      falhas.push(`${rotulo}: o replay perdeu o integration "weiss"`);
    if (!colhido && bets.length) colhido = bets;
  }
  if (!colhido) return { falhas: falhas.concat(["nenhum bilhete colhido — o resto do caso não roda"]), testes };

  // ── 2. Leitura dos bilhetes REAIS ──
  const fmt = carregarContent().pegar("formatTicketVB");
  const porId = new Map(colhido.map((b) => [String(b.id), b]));
  for (const e of ESPERADO) {
    testes++;
    const b = porId.get(e.id);
    if (!b) { falhas.push(`${e.id}: bilhete não colhido`); continue; }
    const linhas = fmt(b).split("\n");
    const quer = (l) => { if (!linhas.includes(l)) falhas.push(`${e.id}: faltou a linha "${l}"`); };
    if (linhas[0] !== `[Código: ${e.id}]`) falhas.push(`${e.id}: 1ª linha não é o [Código:]`);
    quer(`Status: ${e.status}`);
    quer(`Odd: ${e.odd}`);
    quer(`Stake: R$ ${e.stake}`);
    quer(`Tipo: ${e.tipo}`);
    if (e.evento) quer(`Data (evento mais recente): ${e.evento}`);
    if (e.potencial) quer(`Retorno potencial: R$ ${e.potencial}`);
    if (e.retorno) quer(`Retorno: R$ ${e.retorno}`);
    else if (linhas.some((l) => l.startsWith("Retorno: "))) falhas.push(`${e.id}: escreveu "Retorno:" sem ter pago`);
    if (e.esporte && !linhas.some((l) => l.startsWith(`Esporte: ${e.esporte} `))) falhas.push(`${e.id}: esporte ≠ ${e.esporte}`);
  }

  // ── 3. A moeda da casa viaja no cru (é por ela que o servidor converte) ──
  testes++;
  if (colhido.some((b) => b.currency !== "UST")) falhas.push("a moeda `UST` se perdeu no caminho");

  // ── 4. Espelho: pelo host da VaideBet os blocos são IDÊNTICOS ──
  testes++;
  const { ultima: irma } = await umClique(CORPO_RESOLVIDAS, "https://www.vaidebet.bet.br/sports#/betHistory");
  const vb = new Map(((irma && irma.bets) || []).map((b) => [String(b.id), b]));
  if (vb.size !== colhido.length || colhido.some((b) => !vb.get(String(b.id)) || fmt(vb.get(String(b.id))) !== fmt(b)))
    falhas.push("espelho: os blocos diferem entre os dois hosts");

  return { falhas, testes };
}
