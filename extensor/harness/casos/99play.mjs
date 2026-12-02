// 99play (Altenar / BIA) — 12ª casa do motor, ESPELHO da Kikobet/Tornadobet e das outras
// Altenar (s472).
//
// Sem inject, formatador ou robô próprios: reusa `vb_inject.js`, `formatTicketVB` e
// `roboVBPassive`. Este caso prova que o MESMO inject engancha NA ABA desta casa e que o
// `integration` dela sobrevive ao replay — é a única coisa que a separa das irmãs no gateway.
//
// O que sustenta o espelho, medido no recon (02/12/2026, Chrome, SEM login):
//   • `99play.io/sports` (hash `#/overview`) carrega `sb2wsdk-altenar2.biahosted.com/altenarWSDK.js`
//     NA PRÓPRIA página (`window.altenarWSDK` existe no topo; CDN `sb2wsdk-cdn-altenar2.biahosted.net`);
//   • `integration=24games1`. NÃO é o nome da marca: parece ser o da plataforma por trás
//     (`api-direto.aurumigaming.com`, `api.koraigaming.com`). Não decide nada aqui: o `RX` do
//     inject casa por PATH, e a casa é decidida pelo HOST da aba (`captura.casa_de_host`). O
//     replay só precisa PRESERVAR o valor, e é o que a seção 1 trava;
//   • mesmo cluster `altenar2` das irmãs.
//   • Prova de fora: os 10 bilhetes de PRINT da base (Jaao26, 23-25/10/2026) têm código
//     numérico de 10 dígitos, o formato do motor (`5568493385`).
//
// ⚠ PROCEDÊNCIA: a casa entrou SEM conta de teste, então não há fixture DELA. Os bilhetes são
// os da Estrela Bet (`estrelabet.*.json`), e os CORPOS abaixo são os dela com o `integration`
// trocado — dito em voz alta em vez de fingir amostra. `culture`, `countryCode` e
// `timezoneOffset` reais do histórico da 99play NÃO foram medidos.
//
// Como não sabemos se a tela de histórico dispara o EXPANDIDO (Estrela Bet, Kikobet) ou só o
// COMPACTO (Betpix365, Sportaza), o caso exercita os DOIS caminhos (seções 1 e 2).
//
// O QUE ESTE CASO **NÃO** COBRE: a leitura campo a campo (odd, stake, data, aberta, bônus,
// TAB no nome) está travada em `estrelabet.mjs`, `esportiva.mjs` e `sportaza.mjs`; o CORS
// deste tenant não foi medido (o fallback sem credencial do `pedirPagina` cobre os dois lados);
// a MOEDA (cassino cripto pode ter conta em USDT, como a Betrebels): o `formatTicketVB` rotula
// todo dinheiro como R$ e não escreve `Moeda:`, então numa conta em outra moeda a conversão
// vale pela moeda do CADASTRO e o aviso de moeda divergente não dispara; e o registro (host no
// manifest/popup/`_HOSTS_POR_CASA`, botão Conectar), que é do `tools/audit_sharpenup.py`.
// Na 1ª captura real, troque a fixture pela da conta e leia os cards na tela.
import { rodarInject, carregarContent, fixture } from "../sandbox.mjs";

export const casa = "99play";

const CORPO = (statuses) => JSON.stringify({
  culture: "pt-BR", timezoneOffset: 180, integration: "24games1", deviceType: 1, numFormat: "en-GB",
  countryCode: "BR", dateFrom: "2026-08-20T03:00:00.000Z", dateTo: "2026-08-31T02:59:59.999Z",
  liveOnly: false, pageNumber: 1, pageSize: 10, statuses,
});
const CORPO_RESOLVIDAS = CORPO([1, 8, 2, 4, 18]);
const CORPO_ABERTAS = CORPO([0, 10, 3, 20, 17]);

const GATEWAY = "https://sb2bethistory-gateway-altenar2.biahosted.com/api/WidgetReports/";
const URL_EXPANDIDO = GATEWAY + "widgetExpandedBetHistory";
const URL_COMPACTO = GATEWAY + "widgetBetHistory";
const HREF = "https://99play.io/sports#/overview";
const HEADERS_PAGINA = { Authorization: "Bearer harness-token-99play", "Content-Type": "application/json" };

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
    if (!ultima.hook) falhas.push(`${rotulo}: o inject não sinalizou 'hook' rodando em 99play.io`);
    if (!ultima.fim) falhas.push(`${rotulo}: não sinalizou 'fim' — o robô ficaria esperando o teto`);
    const bets = ultima.bets || [];
    if (bets.length !== 12) falhas.push(`${rotulo}: esperava 12 bilhetes (8 resolvidas + 4 abertas), vieram ${bets.length}`);
    if (!pediuStatus(pedidos, 0)) falhas.push(`${rotulo}: nunca pediu a aba ABERTA — aposta em aberto sumiria`);
    if (!pediuStatus(pedidos, 1)) falhas.push(`${rotulo}: nunca pediu a aba PROCESSADO`);

    // Um replay que montasse corpo do zero traria os bilhetes de OUTRA marca, ou nenhum.
    const doReplay = pedidos.slice(1);
    if (!doReplay.length) falhas.push(`${rotulo}: o replay não fez nenhuma requisição`);
    if (doReplay.some((b) => !/"integration"\s*:\s*"24games1"/.test(b)))
      falhas.push(`${rotulo}: o replay perdeu o "integration":"24games1" do corpo aprendido`);

    if (!colhido && bets.length) colhido = bets;
  }

  // ── 2. Página que dispara SÓ o COMPACTO (caso Betpix365/Sportaza): o inject aprende dele e
  // busca o expandido. Ponto (a) da 1ª captura real: qual dos dois a 99play dispara.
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
    if (!pedidos.length || pedidos.some((b) => !/"integration"\s*:\s*"24games1"/.test(b)))
      falhas.push(`${rotulo}: o replay perdeu o "integration":"24games1" do corpo aprendido`);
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
      falhas.push(`espelho: host vaidebet capturou ${vb.size} e host 99play ${colhido.length}`);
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
