// Chute da Sorte (`br-chutedasorte.com`) — plataforma PRÓPRIA (s473), a 2ª casa que chegou
// pelo ENSINO: o Gabriel gravou a página de apostas com o New Bookies [Sharpenup] em 04/12/2026
// (pacote de ensino #2, BACKLOG 3.25).
//
// FIXTURES: as três respostas REAIS de `GET /api/my-slips` da gravação, verbatim
// (`chutedasorte.todos.json` = 1ª página de `filtro=todos`, 10 bilhetes, `next: 19141557`;
// `chutedasorte.todos-antes.json` = `antes=19141557`, 2 bilhetes, `next: null`;
// `chutedasorte.abertos.json` = `filtro=abertos`, as 2 abertas). Não há dado pessoal nelas: só
// times, mercados e valores da aposta. 12 SIMPLES de futebol: 2 abertas, 5 ganhas, 5 perdidas.
//
// ⚠ NINGUÉM LEU O CARD. O valor esperado sai do DINHEIRO do JSON: nas 5 ganhas `payout` =
// `stake` × `priceFinal` no centavo, nas perdidas `payout` = 0, nas abertas `payout` = null.
// A data esperada é o `startsAt` (UTC) convertido para São Paulo (UTC−3).
//
// O que se trava, em ordem:
//   1. busca a frio: um pedido leva TUDO (as duas páginas pelo cursor `antes=`), sem a tela
//      pedir, e para no `next: null`;
//   2. a lista que a TELA pede (`filtro=abertos`) também entra (o hook);
//   3. sem login (401) a busca para e avisa, sem inventar lista vazia;
//   4. cursor repetido não vira laço;
//   5. formatador: código, odd, stake, status pelo dinheiro, datas em SP, seleção completa, e o
//      potencial SÓ na aberta;
//   6. o que não tem amostra sobe "a conferir": múltipla, turbo, cashout, status desconhecido,
//      ganha que não fecha stake × odd; e a rede do dinheiro (retorno = stake ⇒ V).
//
// O QUE ESTE CASO **NÃO** COBRE: a leitura do card (a 1ª captura real do Gabriel confere);
// qual código o card mostra (assumido o `code` de 8 caracteres, como a Oddsturbo; o `id`
// numérico vai no bloco como "id interno"); múltipla, cashout, devolvida e cancelada desta casa
// (a conta não tinha nenhuma).
//
// Mutação (04/12/2026): 7 aplicadas, 6 detectadas (4 no `cds_inject.js`, 3 no `formatTicketCDS`).
// A que escapa é INÓCUA: tirar a trava do cursor repetido não muda nada, porque a página repetida
// não traz código novo e a trava "nada novo" já para a busca. Ficou como 2ª rede.
import { rodarInject, carregarContent, fixture, linha } from "../sandbox.mjs";

export const casa = "chutedasorte";

const HOST = "https://br-chutedasorte.com";
const CONF = /a conferir/;

function casaDublada(pedidos, { status401 = false, cursorPreso = false } = {}) {
  return (url) => {
    const u = new URL(url);
    if (u.pathname !== "/api/my-slips") return null;
    pedidos.push(u.search);
    if (status401) return { __status: 401, corpo: '{"error":"unauthorized"}' };
    const filtro = u.searchParams.get("filtro"), antes = u.searchParams.get("antes");
    if (filtro === "abertos") return fixture("chutedasorte.abertos.json");
    if (filtro !== "todos") return JSON.stringify({ next: null, items: [] });
    if (cursorPreso) return fixture("chutedasorte.todos.json");     // sempre a mesma página
    if (!antes) return fixture("chutedasorte.todos.json");
    if (antes === "19141557") return fixture("chutedasorte.todos-antes.json");
    return JSON.stringify({ next: null, items: [] });
  };
}

async function frio(opcoes = {}) {
  const pedidos = [];
  const { ultima } = await rodarInject({
    inject: "cds_inject.js",
    href: HOST + "/",
    semRequisicaoInicial: true,
    pedido: "__sharpenupCDSReq",
    responder: casaDublada(pedidos, opcoes),
    ms: 900,
  });
  return { ultima, pedidos };
}

// O esperado de cada bilhete, do JSON (dinheiro) e do `startsAt` em SP.
const ESPERADO = {
  UPKRKXQQ: { stake: "800,00", odd: "1,81", st: /^em aberto/, evento: "04/12/2026 10:00:00", coloc: "04/12/2026 09:47:30",
              perna: "- Resultado Final: Negeri Sembilan FC [perna sem resultado]", pot: "R$ 1448,00" },
  TQ3DZPUK: { stake: "170,00", odd: "3,41", st: /^em aberto/, pot: "R$ 579,70" },
  V5A8NSCQ: { stake: "310,00", odd: "2,81", st: /^Ganhou → W \(retorno R\$ 871,10\)$/, evento: "03/12/2026 18:00:00",
              perna: "- Resultado Final: Universidad de Chile [perna ganha]" },
  EYE968U7: { stake: "600,00", odd: "2", st: /^Ganhou → W \(retorno R\$ 1200,00\)$/ },
  UJJBFEDD: { stake: "445,00", odd: "1,9", st: /^Ganhou → W \(retorno R\$ 845,50\)$/ },
  "34N3WSSG": { stake: "240,00", odd: "2,98", st: /^Perdeu → L$/, perna: "- Resultado Final: Palmeiras [perna perdida]" },
  SPY882BW: { stake: "675,00", odd: "1,89", st: /^Perdeu → L$/, perna: "- Total de gols no jogo: Mais de 4 [perna perdida]" },
  UFTW6BBM: { stake: "75,00", odd: "3,47", st: /^Perdeu → L$/, perna: "- Ambos marcam: Sim [perna perdida]" },
};

export async function rodar() {
  const falhas = [];
  let testes = 0;

  // ── 1. busca a frio: as duas páginas pelo cursor, e o fim no `next: null` ──
  const { ultima, pedidos } = await frio();
  testes++;
  if (!ultima) return { falhas: ["o inject não emitiu nenhuma mensagem"], testes };
  if (!ultima.hook) falhas.push("o inject não emitiu `hook:true` (autodiagnóstico cego)");
  if (!ultima.fim) falhas.push("não sinalizou `fim` — o robô ficaria esperando o teto");
  const bilhetes = ultima.bilhetes || [];
  if (bilhetes.length !== 12) falhas.push(`esperava 12 bilhetes (10 + 2 pelo cursor), vieram ${bilhetes.length}`);
  if (JSON.stringify(pedidos) !== JSON.stringify(["?filtro=todos", "?filtro=todos&antes=19141557"]))
    falhas.push(`pedidos da busca: ${JSON.stringify(pedidos)} (esperado todos e depois antes=19141557)`);
  const abertas = bilhetes.filter((b) => b.status === "open").length;
  if (abertas !== 2) falhas.push(`esperava as 2 abertas dentro de filtro=todos, vieram ${abertas}`);
  if ((ultima.cru || []).length !== bilhetes.length) falhas.push(`cru: ${(ultima.cru || []).length} para ${bilhetes.length} bilhetes`);
  if ((ultima.cru || []).some((c) => !c.cru || !c.cru.groups)) falhas.push("cru sem o bilhete VERBATIM (groups ausente)");

  // ── 2. a lista que a TELA pede também entra ──
  {
    testes++;
    const ped = [];
    const { ultima: u2 } = await rodarInject({
      inject: "cds_inject.js", href: HOST + "/apostas",
      urlInicial: HOST + "/api/my-slips?filtro=abertos", optsInicial: { method: "GET" },
      pedido: "__sharpenupCDSReq", responder: casaDublada(ped), ms: 900,
    });
    const ids = new Set(((u2 && u2.bilhetes) || []).map((b) => b.id));
    if (!ids.has("UPKRKXQQ") || !ids.has("TQ3DZPUK")) falhas.push("hook: as abertas que a tela pediu não entraram");
    if (ids.size !== 12) falhas.push(`hook + busca: esperava 12 bilhetes, vieram ${ids.size}`);
  }

  // ── 3. sem login: para e avisa ──
  {
    testes++;
    const { ultima: u3, pedidos: p3 } = await frio({ status401: true });
    if (!u3 || !u3.semLogin) falhas.push("401: o inject não avisou `semLogin`");
    if (!u3 || !u3.fim) falhas.push("401: não sinalizou `fim`");
    if (p3.length !== 1) falhas.push(`401: insistiu (${p3.length} pedidos)`);
  }

  // ── 4. cursor repetido não vira laço ──
  {
    testes++;
    const { ultima: u4, pedidos: p4 } = await frio({ cursorPreso: true });
    if (!u4 || !u4.fim) falhas.push("cursor preso: não terminou");
    if (p4.length > 2) falhas.push(`cursor preso: ${p4.length} pedidos (laço)`);
  }

  // ── 5. formatador ──
  const fmt = carregarContent().pegar("formatTicketCDS");
  for (const b of bilhetes) {
    testes++;
    const txt = fmt(b);
    if (!txt.startsWith(`[Código: ${b.id}]`)) falhas.push(`${b.id}: marcador [Código:] ausente/errado`);
    if (!/^[A-Z0-9]{8}$/.test(b.id)) falhas.push(`${b.id}: código fora do formato de 8 caracteres`);
    if (!linha(txt, "Status (API):").includes("id interno " + b.numero)) falhas.push(`${b.id}: falta o id interno no bloco`);
    if (linha(txt, "Tipo:") !== "Simples") falhas.push(`${b.id}: tipo "${linha(txt, "Tipo:")}"`);
    if (b.status !== "open" && linha(txt, "Retorno potencial:")) falhas.push(`${b.id}: "Retorno potencial" num bilhete liquidado`);
    if (b.status !== "open" && CONF.test(linha(txt, "Status:"))) falhas.push(`${b.id}: liquidada da amostra ficou a conferir ("${linha(txt, "Status:")}")`);
  }
  for (const [cod, e] of Object.entries(ESPERADO)) {
    const b = bilhetes.find((x) => x.id === cod);
    if (!b) { falhas.push(`${cod}: bilhete ausente`); continue; }
    testes++;
    const txt = fmt(b);
    if (linha(txt, "Stake:") !== e.stake) falhas.push(`${cod}: stake esperada ${e.stake}, veio "${linha(txt, "Stake:")}"`);
    if (linha(txt, "Odd:") !== e.odd) falhas.push(`${cod}: odd esperada ${e.odd}, veio "${linha(txt, "Odd:")}"`);
    if (!e.st.test(linha(txt, "Status:"))) falhas.push(`${cod}: status "${linha(txt, "Status:")}"`);
    if (e.evento && linha(txt, "Data (evento mais recente):") !== e.evento)
      falhas.push(`${cod}: evento esperado ${e.evento}, veio "${linha(txt, "Data (evento mais recente):")}" (o startsAt vem em UTC)`);
    if (e.coloc && linha(txt, "Data (colocação):") !== e.coloc) falhas.push(`${cod}: colocação "${linha(txt, "Data (colocação):")}"`);
    if (e.perna && !txt.includes(e.perna)) falhas.push(`${cod}: seleção mal escrita:\n${txt}`);
    if (e.pot && linha(txt, "Retorno potencial:") !== e.pot) falhas.push(`${cod}: potencial "${linha(txt, "Retorno potencial:")}"`);
  }
  {
    const txt = fmt(bilhetes.find((x) => x.id === "UPKRKXQQ") || {});
    if (!txt.includes("Jogo: Kelantan Red Warrior FC x Negeri Sembilan FC · Esporte: soccer · Início: 04/12/2026 10:00:00"))
      falhas.push(`UPKRKXQQ: contexto da seleção mal escrito:\n${txt}`);
  }

  // ── 6. o que não tem amostra sobe "a conferir"; a rede do dinheiro decide V ──
  {
    const base = bilhetes.find((x) => x.id === "V5A8NSCQ");
    const varia = (mud) => fmt(Object.assign(JSON.parse(JSON.stringify(base)), mud));
    const casos = [
      ["múltipla", { sels: base.sels.concat(base.sels) }, CONF],
      ["turbo", { turbo: true }, CONF],
      ["cashout", { cashout: 500 }, CONF],
      ["status desconhecido", { status: "void", retorno: 400 }, CONF],
      ["ganha que não fecha", { retorno: 900 }, CONF],
      ["retorno = stake", { retorno: 310 }, /→ V$/],
      ["retorno zero sem lost", { status: "won", retorno: 0 }, CONF],
    ];
    for (const [rot, mud, rx] of casos) {
      testes++;
      const st = linha(varia(mud), "Status:");
      if (!rx.test(st)) falhas.push(`sem amostra (${rot}): status "${st}"`);
    }
  }

  return { falhas, testes };
}
