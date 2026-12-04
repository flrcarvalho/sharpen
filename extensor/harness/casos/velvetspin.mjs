// Velvetspin (Altenar / BIA) — 13ª casa do motor, ESPELHO das outras Altenar (s473). A
// primeira casa que chegou pelo ENSINO: o Gabriel gravou a página de apostas com o New Bookies
// [Sharpenup] em 04/12/2026 (pacote de ensino #1, BACKLOG 3.24).
//
// Sem inject, formatador ou robô próprios: reusa `vb_inject.js`, `formatTicketVB` e
// `roboVBPassive`. Este caso prova que o MESMO inject engancha NA ABA desta casa e que o
// `integration` dela sobrevive ao replay — é a única coisa que a separa das irmãs no gateway.
//
// O que sustenta o espelho, MEDIDO no pacote de ensino #1 (conta do Gabriel, logado):
//   • a página `velvetspin.io/sports` dispara o EXPANDIDO
//     (`POST sb2bethistory-gateway-altenar2.biahosted.com/api/WidgetReports/widgetExpandedBetHistory`,
//     4 vezes na gravação) e também `GetBetsCountWithEvents` e `GetOpenBetsCashoutValues`;
//   • o corpo real: `integration=apuesterapido4` (da PLATAFORMA, não da marca, como o `24games1`
//     da 99play: a casa é o HOST da aba, `captura.casa_de_host`), `culture=pt-BR`,
//     `numFormat=pt-BR`, `countryCode=BR`, `timezoneOffset=180`, `pageSize=10`;
//   • resposta `{bets, isLastPage}`, `id` numérico de 10 dígitos (`5735682361`), moeda `BRL`.
//
// ⚠ PROCEDÊNCIA: o pacote é dado pessoal e só tinha 3 apostas ABERTAS, então os bilhetes aqui
// são os da Estrela Bet (`estrelabet.*.json`) com o corpo DESTA casa — dito em voz alta em vez
// de fingir amostra. O que é da Velvetspin é o corpo da requisição, medido.
//
// A gravação mostrou só o EXPANDIDO; o caso exercita também o COMPACTO (seção 2), porque a
// mesma tela das irmãs troca de um para o outro conforme a aba.
//
// O QUE ESTE CASO **NÃO** COBRE: a leitura campo a campo (odd, stake, data, aberta, bônus,
// TAB no nome) está travada em `estrelabet.mjs`, `esportiva.mjs` e `sportaza.mjs`; o CORS
// deste tenant não foi medido (o fallback sem credencial do `pedirPagina` cobre os dois lados);
// ganha e perdida DESTA casa não foram vistas (a amostra só tinha abertas); e o registro (host
// no manifest/popup/`_HOSTS_POR_CASA`, botão Conectar), que é do `tools/audit_sharpenup.py`.
// A 1ª captura real do Gabriel é a validação.
//
// Mutação (04/12/2026) no `vb_inject.js`: 3 aplicadas, 2 detectadas AQUI (corpo do replay montado
// do zero; aba aberta nunca pedida). A 3ª (ignorar o `isLastPage` e parar na 1ª página) é
// inócua neste caso, que tem uma página só; quem a pega são `esportiva`, `jogodeouro` e
// `vaidebet` (6 casos vermelhos com ela).
import { rodarInject, carregarContent, fixture } from "../sandbox.mjs";

export const casa = "velvetspin";

const CORPO = (statuses) => JSON.stringify({
  culture: "pt-BR", timezoneOffset: 180, integration: "apuesterapido4", deviceType: 1, numFormat: "pt-BR",
  countryCode: "BR", dateFrom: "2026-08-20T03:00:00.000Z", dateTo: "2026-08-31T02:59:59.999Z",
  liveOnly: false, pageNumber: 1, pageSize: 10, statuses,
});
const CORPO_RESOLVIDAS = CORPO([1, 8, 2, 4, 18]);
const CORPO_ABERTAS = CORPO([0, 10, 3, 20, 17]);

const GATEWAY = "https://sb2bethistory-gateway-altenar2.biahosted.com/api/WidgetReports/";
const URL_EXPANDIDO = GATEWAY + "widgetExpandedBetHistory";
const URL_COMPACTO = GATEWAY + "widgetBetHistory";
const HREF = "https://velvetspin.io/sports";
const HEADERS_PAGINA = { Authorization: "Bearer harness-token-velvetspin", "Content-Type": "application/json" };

// Molde do COMPACTO: a 1ª aberta da fixture SEM `selections`, como o compacto real da Sportaza
// devolveu. Serve para o inject aprender url+headers; nunca pode virar bilhete.
function compacto() {
  const b = JSON.parse(fixture("estrelabet.open.json")).bets[0];
  const { selections, ...sem } = b;
  return JSON.stringify({ isLastPage: true, bets: [sem] });
}

// ⚠ O GATEWAY DA BETREBELS DEVOLVE VAZIO PARA JANELA LARGA (medido em 06/10/2026, e de novo na
// Sportaza em 30/10/2026). NESTA casa não foi medido; a seção 4 prova que o recuo do
// `vb_inject` vale no host dela, e que não dispara quando o gateway responde à janela larga.
const TETO_MEDIDO = 365;

function servidor({ tetoDias = null } = {}) {
  const resolvidas = fixture("estrelabet.settled.json");   // 8 bilhetes · isLastPage:true
  const abertas = fixture("estrelabet.open.json");         // 4 bilhetes · isLastPage:true
  const pedidos = [];
  let compactoServido = 0, semAuth = 0;
  const resp = (url, opts) => {
    const body = String((opts && opts.body) || "");
    const hdr = (opts && opts.headers) || {};
    if (url.includes("widgetBetHistory") && !url.includes("Expanded")) { compactoServido++; return compacto(); }
    if (!url.includes("widgetExpandedBetHistory")) return null;
    if (!hdr.Authorization) { semAuth++; return null; }
    pedidos.push(body);
    let o = null;
    try { o = JSON.parse(body); } catch (e) { return null; }
    if (tetoDias != null) {
      const span = (Date.parse(o.dateTo) - Date.parse(o.dateFrom)) / 86400000;
      if (span > tetoDias + 1) return JSON.stringify({ isLastPage: true, bets: [] });
    }
    const sts = Array.isArray(o.statuses) ? o.statuses : [];
    const pag = Number(o.pageNumber) || 1;
    if (sts.includes(0)) return pag === 1 ? abertas : JSON.stringify({ isLastPage: true, bets: [] });
    if (pag === 1) return resolvidas;
    return JSON.stringify({ isLastPage: true, bets: [] });
  };
  return { resp, pedidos, compacto: () => compactoServido, semAuth: () => semAuth };
}

async function umClique(corpoInicial, { href = HREF, url = URL_EXPANDIDO, ...opcoes } = {}) {
  const srv = servidor(opcoes);
  const { ultima } = await rodarInject({
    inject: "vb_inject.js",          // ← o MESMO das outras Altenar
    href,
    urlInicial: url,
    corpoInicial,
    optsInicial: { method: "POST", headers: HEADERS_PAGINA, body: corpoInicial },
    pedido: "__sharpenupVBReq",
    ms: 1200,
    responder: srv.resp,
  });
  return { ultima, pedidos: srv.pedidos, compacto: srv.compacto(), semAuth: srv.semAuth() };
}

const pediuStatus = (pedidos, n) =>
  pedidos.some((b) => { try { return JSON.parse(b).statuses.includes(n); } catch (e) { return false; } });

export async function rodar() {
  const falhas = [];
  let testes = 0;
  let colhido = null;

  // ── 1. Página que dispara o EXPANDIDO: um clique = as duas listas, com o integration DESTA casa ──
  for (const [rotulo, corpo] of [["expandido, aba Processado", CORPO_RESOLVIDAS], ["expandido, aba Aberto", CORPO_ABERTAS]]) {
    const { ultima, pedidos } = await umClique(corpo);
    testes++;
    if (!ultima) { falhas.push(`${rotulo}: o inject não emitiu nenhuma mensagem`); continue; }
    if (!ultima.hook) falhas.push(`${rotulo}: o inject não sinalizou 'hook' rodando em velvetspin.io`);
    if (!ultima.fim) falhas.push(`${rotulo}: não sinalizou 'fim' — o robô ficaria esperando o teto`);
    const bets = ultima.bets || [];
    if (bets.length !== 12) falhas.push(`${rotulo}: esperava 12 bilhetes (8 resolvidas + 4 abertas), vieram ${bets.length}`);
    if (!pediuStatus(pedidos, 0)) falhas.push(`${rotulo}: nunca pediu a aba ABERTA — aposta em aberto sumiria`);
    if (!pediuStatus(pedidos, 1)) falhas.push(`${rotulo}: nunca pediu a aba PROCESSADO`);

    // Um replay que montasse corpo do zero traria os bilhetes de OUTRA marca, ou nenhum.
    const doReplay = pedidos.slice(1);
    if (!doReplay.length) falhas.push(`${rotulo}: o replay não fez nenhuma requisição`);
    if (doReplay.some((b) => !/"integration"\s*:\s*"apuesterapido4"/.test(b)))
      falhas.push(`${rotulo}: o replay perdeu o "integration":"apuesterapido4" do corpo aprendido`);

    if (!colhido && bets.length) colhido = bets;
  }

  // ── 2. Página que dispara SÓ o COMPACTO (caso Betpix365/Sportaza): o inject aprende dele e
  // busca o expandido. Ponto (a) da 1ª captura real: a gravação só viu o expandido.
  for (const [rotulo, corpo] of [["compacto, aba Processado", CORPO_RESOLVIDAS], ["compacto, aba Aberto", CORPO_ABERTAS]]) {
    const { ultima, pedidos, compacto: servidos, semAuth } = await umClique(corpo, { url: URL_COMPACTO });
    testes++;
    if (!ultima) { falhas.push(`${rotulo}: o inject não emitiu nenhuma mensagem`); continue; }
    if (!ultima.fim) falhas.push(`${rotulo}: não sinalizou 'fim' — o robô ficaria esperando o teto`);
    if (!servidos) falhas.push(`${rotulo}: o compacto nunca foi servido — o caminho não foi exercitado`);
    if (semAuth) falhas.push(`${rotulo}: ${semAuth} replay(s) sem o Bearer aprendido do compacto`);
    const bets = ultima.bets || [];
    if (bets.length !== 12) falhas.push(`${rotulo}: esperava 12 bilhetes, vieram ${bets.length}`);
    if (bets.some((b) => !Array.isArray(b.selections) || !b.selections.length))
      falhas.push(`${rotulo}: bilhete sem pernas no lote — o corpo do COMPACTO virou bilhete`);
    if (!pediuStatus(pedidos, 0)) falhas.push(`${rotulo}: nunca pediu a aba ABERTA`);
    if (!pedidos.length || pedidos.some((b) => !/"integration"\s*:\s*"apuesterapido4"/.test(b)))
      falhas.push(`${rotulo}: o replay perdeu o "integration":"apuesterapido4" do corpo aprendido`);
  }
  if (!colhido) return { falhas: falhas.concat(["nenhum bilhete colhido — o resto do caso não roda"]), testes };

  // ── 3. Todo bloco abre com o código, no formato de 10 dígitos do motor, e é IDÊNTICO ao do
  // host da VaideBet — é isso que "espelho" quer dizer ──
  const fmt = carregarContent().pegar("formatTicketVB");
  for (const b of colhido) {
    testes++;
    const id = String(b.id);
    if (!fmt(b).startsWith(`[Código: ${id}]`)) falhas.push(`${id}: marcador [Código:] ausente/errado`);
    if (!/^\d{10}$/.test(id)) falhas.push(`${id}: id fora do formato numérico de 10 dígitos do motor`);
  }
  {
    testes++;
    const { ultima: pelaVB } = await umClique(CORPO_RESOLVIDAS,
      { href: "https://www.vaidebet.bet.br/sports?shareCode=IHLBJGT77FZ#/betHistory" });
    const vb = new Map(((pelaVB && pelaVB.bets) || []).map((b) => [String(b.id), b]));
    if (vb.size !== colhido.length) {
      falhas.push(`espelho: host vaidebet capturou ${vb.size} e host velvetspin ${colhido.length}`);
    } else {
      const dif = colhido.filter((b) => { const o = vb.get(String(b.id)); return !o || fmt(o) !== fmt(b); });
      if (dif.length) falhas.push(`espelho: ${dif.length} bloco(s) diferem entre os dois hosts`);
    }
  }

  // ── 4. Janela larga que volta VAZIA não pode virar "conta sem aberta" ──
  // (a) com o gateway cortando acima de 365 dias, as 4 abertas TÊM de chegar; (b) num gateway
  // que responde à janela larga, nenhuma requisição de recuo pode sair — o conserto é aditivo.
  {
    testes++;
    const { ultima } = await umClique(CORPO_RESOLVIDAS, { tetoDias: TETO_MEDIDO });
    const bets = (ultima && ultima.bets) || [];
    const abertas = bets.filter((b) => b.status === 0).length;
    if (abertas !== 4)
      falhas.push(`janela: com o gateway devolvendo vazio acima de ${TETO_MEDIDO} dias, vieram ${abertas} de 4 abertas — ` +
                  `a lista vazia da janela larga foi lida como "conta sem aberta"`);
    if (bets.length !== 12) falhas.push(`janela: esperava 12 bilhetes no total, vieram ${bets.length}`);
    if (!ultima || !ultima.fim) falhas.push('janela: não sinalizou "fim" no caminho do recuo');

    testes++;
    const { pedidos: p2 } = await umClique(CORPO_RESOLVIDAS);   // gateway sem teto
    const curtas = p2.slice(1).filter((b) => {
      try { const o = JSON.parse(b); return o.statuses.includes(0) && (Date.parse(o.dateTo) - Date.parse(o.dateFrom)) / 86400000 <= TETO_MEDIDO + 1; }
      catch (e) { return false; }
    });
    if (curtas.length)
      falhas.push(`janela: ${curtas.length} pedido(s) de abertas com janela recuada num gateway que respondeu à larga — o recuo tem de ser só para lista vazia`);
  }

  return { falhas, testes };
}
