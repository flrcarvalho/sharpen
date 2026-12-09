// Betbluff (Altenar / BIA) — 14ª casa do motor, ESPELHO das outras Altenar (s474). A segunda
// que chegou pelo ENSINO: o Feca gravou a página de apostas com o New Bookies [Sharpenup] em
// 09/12/2026 (pacote de ensino #5).
//
// Sem inject, formatador ou robô próprios: reusa `vb_inject.js`, `formatTicketVB` e
// `roboVBPassive`. Este caso prova que o MESMO inject engancha NA ABA desta casa, que o
// `integration` dela sobrevive ao replay, e lê os bilhetes REAIS da gravação.
//
// O que sustenta o espelho, MEDIDO no pacote de ensino #5 (conta do Feca, logado):
//   • a página `betbluff10.io/en/sports?page=betHistory` dispara o EXPANDIDO
//     (`POST sb2bethistory-gateway-altenar2.biahosted.com/api/WidgetReports/widgetExpandedBetHistory`,
//     6 vezes na gravação, uma por aba/filtro) e `GetOpenBetsCashoutValues`;
//   • o corpo real: `integration=betbluff.io`, `culture=en-AU`, `numFormat=en-GB`,
//     `countryCode=BR`, `timezoneOffset=180`, `pageSize=10`; a tela pede um filtro de status
//     por aba (`[1,8,21]` ganhas, `[2]` perdidas, `[4,18]`, `[0,10,3,20,17]` abertas, e a aba
//     "todas" `[1,8,21,2,4,18]`);
//   • resposta `{bets, isLastPage}`, `id` numérico de 10 dígitos (`5757202546`), moeda **USD**.
//
// PROCEDÊNCIA: as fixtures `betbluff.settled.json` (12: 2 ganhas + 10 perdidas) e
// `betbluff.open.json` (5 abertas) são as respostas da gravação, com os nomes que o gravador
// já tinha redigido trocados por `(omitido)`. Sem saldo nem id de usuário na resposta. Os
// valores esperados abaixo (odd, retorno, stake) são os do bilhete da casa, não do código.
//
// O QUE ESTE CASO **NÃO** COBRE: o compacto (a gravação só viu o expandido; o caminho está
// travado em `velvetspin.mjs`, `sportaza.mjs` e `betpix365.mjs`); a paginação além da 1ª página
// (as abas da gravação tinham `isLastPage:false` nas perdidas; quem trava o avanço por
// `pageNumber` é `esportiva`, `jogodeouro` e `vaidebet`); o CORS deste tenant; aposta simples,
// anulada e cashout DESTA casa (a amostra só tinha triplas); a MOEDA (o `formatTicketVB`
// rotula todo dinheiro como R$ e quem converte é o servidor, pela moeda do CADASTRO — a conta
// tem de ser USD, `CASA_BETBLUFF.md`); e o registro (manifest/popup/`_HOSTS_POR_CASA`/botão
// Conectar), que é do `tools/audit_sharpenup.py`. A 1ª captura real do Feca é a validação.
//
// Mutação (09/12/2026) no `vb_inject.js`: 2 aplicadas, 2 detectadas (corpo do replay montado
// do zero, perdendo o `integration`; aba aberta nunca pedida). As do formatador (odd, retorno
// potencial, código) não foram mutadas aqui: `content.js` tinha edição de outra sessão em curso,
// e as mesmas linhas estão travadas por `estrelabet`, `esportiva` e `sportaza`.
import { rodarInject, carregarContent, fixture } from "../sandbox.mjs";

export const casa = "betbluff";

const CORPO = (statuses) => JSON.stringify({
  dateTo: "2026-12-10T02:59:59.999Z", culture: "en-AU", dateFrom: "2026-11-29T03:00:00.000Z",
  liveOnly: false, pageSize: 10, statuses, numFormat: "en-GB", deviceType: 1, pageNumber: 1,
  countryCode: "BR", integration: "betbluff.io", timezoneOffset: 180,
});
const CORPO_RESOLVIDAS = CORPO([1, 8, 21, 2, 4, 18]);
const CORPO_ABERTAS = CORPO([0, 10, 3, 20, 17]);

const URL_EXPANDIDO = "https://sb2bethistory-gateway-altenar2.biahosted.com/api/WidgetReports/widgetExpandedBetHistory";
const HREF = "https://betbluff10.io/en/sports?page=betHistory";
const HEADERS_PAGINA = { Authorization: "Bearer harness-token-betbluff", "Content-Type": "application/json" };
const N_RES = 12, N_AB = 5, N_TOTAL = N_RES + N_AB;

function servidor() {
  const resolvidas = fixture("betbluff.settled.json");
  const abertas = fixture("betbluff.open.json");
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
    if (pag !== 1) return JSON.stringify({ isLastPage: true, bets: [] });
    return sts.includes(0) ? abertas : resolvidas;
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
  // código, status no texto, odd, retorno (null = não escreve "Retorno:"), potencial
  { id: "5753399016", status: "Ganho → W", odd: "18,293856", retorno: "R$ 731,75" },
  { id: "5753404575", status: "Ganho → W", odd: "7,920288", retorno: "R$ 316,81" },
  { id: "5757202546", status: "Perdeu → L", odd: "17", retorno: null },
  { id: "5754324518", status: "Perdeu → L", odd: "16,77561", retorno: null, stake: "R$ 36,58" },
  { id: "5758079724", status: "em aberto (aguardando resultado — NÃO liquidar; sem resultado)", odd: "10,89",
    potencial: "R$ 435,60" },
  { id: "5758077389", status: "em aberto (aguardando resultado — NÃO liquidar; sem resultado)", odd: "26,804308",
    potencial: "R$ 1072,17" },   // o bloco não escreve milhar; a casa estampa 1,072.17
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
    if (!ultima.hook) falhas.push(`${rotulo}: o inject não sinalizou 'hook' rodando em betbluff10.io`);
    if (!ultima.fim) falhas.push(`${rotulo}: não sinalizou 'fim' — o robô ficaria esperando o teto`);
    const bets = ultima.bets || [];
    if (bets.length !== N_TOTAL)
      falhas.push(`${rotulo}: esperava ${N_TOTAL} bilhetes (${N_RES} resolvidas + ${N_AB} abertas), vieram ${bets.length}`);
    if (!pediuStatus(pedidos, 0)) falhas.push(`${rotulo}: nunca pediu a aba ABERTA — aposta em aberto sumiria`);
    if (!pediuStatus(pedidos, 2)) falhas.push(`${rotulo}: nunca pediu as PERDIDAS`);
    const doReplay = pedidos.slice(1);
    if (!doReplay.length) falhas.push(`${rotulo}: o replay não fez nenhuma requisição`);
    if (doReplay.some((b) => !/"integration"\s*:\s*"betbluff\.io"/.test(b)))
      falhas.push(`${rotulo}: o replay perdeu o "integration":"betbluff.io" do corpo aprendido`);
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
    if (!t.includes(`Stake: ${e.stake || "R$ 40,00"}`)) falhas.push(`${e.id}: stake esperada ${e.stake || "R$ 40,00"}`);
    if (e.retorno && !t.includes(`Retorno: ${e.retorno}`)) falhas.push(`${e.id}: retorno esperado ${e.retorno}`);
    if (e.potencial) {
      if (!t.includes(`Retorno potencial: ${e.potencial}`)) falhas.push(`${e.id}: retorno POTENCIAL esperado ${e.potencial}`);
      if (/^Retorno: /m.test(t)) falhas.push(`${e.id}: aberta escreveu "Retorno:" (leria como dinheiro recebido)`);
    }
    if (!/Múltipla \(3 seleções\)/.test(t)) falhas.push(`${e.id}: esperava "Múltipla (3 seleções)"`);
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
      falhas.push(`espelho: host vaidebet capturou ${vb.size} e host betbluff ${colhido.length}`);
    } else {
      const dif = colhido.filter((b) => { const o = vb.get(String(b.id)); return !o || fmt(o) !== fmt(b); });
      if (dif.length) falhas.push(`espelho: ${dif.length} bloco(s) diferem entre os dois hosts`);
    }
  }

  // ── 4. Domínio da marca: o inject também roda em `betbluff.io` ──
  {
    testes++;
    const { ultima } = await umClique(CORPO_RESOLVIDAS, { href: "https://betbluff.io/en/sports?page=betHistory" });
    if (!ultima || (ultima.bets || []).length !== N_TOTAL)
      falhas.push(`betbluff.io: esperava ${N_TOTAL} bilhetes, vieram ${((ultima && ultima.bets) || []).length}`);
  }

  return { falhas, testes };
}
