// Superscore (`superscore.pro`) — ESPELHO da Chute da Sorte (s474), a 3ª casa que chegou pelo
// ENSINO: o Gabriel gravou a página de apostas com o New Bookies [Sharpenup] em 09/12/2026
// (pacote de ensino #3, BACKLOG 3.26). Mesma API (`GET /api/my-slips?filtro=…`, `{next, items}`),
// mesmos 7 filtros, 47 chaves e nenhuma nova contra as fixtures `chutedasorte.*`. Mesmo inject
// (`cds_inject.js`), mesmo formatador (`formatTicketCDS`) e mesmo adaptador da Ficha (`cds`).
//
// FIXTURE: a resposta REAL de `filtro=todos` da gravação, verbatim (`superscore.todos.json`):
// 2 SIMPLES ganhas, `next: null` na 1ª página. Sem dado pessoal: só times, mercados e valores.
//
// O que este caso acrescenta ao `chutedasorte.mjs` (que trava a família inteira):
//   1. a busca a frio roda no HOST da Superscore (o inject só aceita o mesmo host da aba) e
//      para no `next: null` da 1ª página, sem pedir `antes=`;
//   2. o formatador lê os dois bilhetes reais desta casa: código, stake, odd, status pelo
//      dinheiro, evento em SP (a de futebol cruza a meia-noite em UTC: 08:30Z = 05:30 em SP) e
//      a seleção de basquete, esporte que a Chute da Sorte não tinha;
//   3. uma perdida SINTÉTICA (a ganha real com `lost` e payout 0, declarada) sai com L: a conta
//      não tinha perdida e o contrato de liquidação cobra W e L de toda casa;
//   4. sem login (401) a busca para e avisa.
//
// O valor esperado sai do DINHEIRO do JSON e do print que o Gabriel subiu em 09/12/2026 (as
// duas linhas `79KG-CXX8` R$ 825 @ 2,06 W e `EB33-QKRV` R$ 375 @ 2,4 W, `codigo_ocr`): stake,
// odd e resultado batem. O print mostra o código com HÍFEN no meio; a API manda sem. A captura
// grava o da API, como a Chute da Sorte (que já tem ~30 bilhetes capturados assim).
//
// O QUE ESTE CASO **NÃO** COBRE: aberta, perdida, múltipla e cashout desta casa (a conta não
// tinha nenhuma; quem trava é o `chutedasorte.mjs`, da mesma plataforma); o hífen do card.
import { rodarInject, carregarContent, fixture, linha } from "../sandbox.mjs";

export const casa = "superscore";

const HOST = "https://superscore.pro";

function casaDublada(pedidos, { status401 = false } = {}) {
  return (url) => {
    const u = new URL(url);
    if (u.pathname !== "/api/my-slips") return null;
    pedidos.push(u.host + u.search);
    if (status401) return { __status: 401, corpo: '{"error":"unauthorized"}' };
    if (u.searchParams.get("filtro") !== "todos") return JSON.stringify({ next: null, items: [] });
    if (u.searchParams.get("antes")) return JSON.stringify({ next: null, items: [] });
    return fixture("superscore.todos.json");
  };
}

const ESPERADO = {
  "79KGCXX8": { numero: "23437994", stake: "825,00", odd: "2,06", st: /^Ganhou → W \(retorno R\$ 1699,50\)$/,
                evento: "08/12/2026 20:00:00", coloc: "08/12/2026 16:18:18",
                perna: "- Total de pontos: Menos de 159 [perna ganha]",
                jogo: "Jogo: Aerco Osasco x União Corinthians · Esporte: basketball" },
  EB33QKRV:   { numero: "23152684", stake: "375,00", odd: "2,4", st: /^Ganhou → W \(retorno R\$ 900,00\)$/,
                evento: "09/12/2026 05:30:00", coloc: "08/12/2026 08:54:50",
                perna: "- Resultado Final: PSIM Yogyakarta [perna ganha]",
                jogo: "Jogo: PSIM Yogyakarta x PSS Sleman · Esporte: soccer" },
};

export async function rodar() {
  const falhas = [];
  let testes = 0;

  // ── 1. busca a frio no host da Superscore, fim no `next: null` da 1ª página ──
  const pedidos = [];
  const { ultima } = await rodarInject({
    inject: "cds_inject.js", href: HOST + "/", semRequisicaoInicial: true,
    pedido: "__sharpenupCDSReq", responder: casaDublada(pedidos), ms: 900,
  });
  testes++;
  if (!ultima) return { falhas: ["o inject não emitiu nenhuma mensagem no host da Superscore"], testes };
  if (!ultima.hook) falhas.push("o inject não emitiu `hook:true` (autodiagnóstico cego)");
  if (!ultima.fim) falhas.push("não sinalizou `fim` — o robô ficaria esperando o teto");
  const bilhetes = ultima.bilhetes || [];
  if (bilhetes.length !== 2) falhas.push(`esperava 2 bilhetes, vieram ${bilhetes.length}`);
  if (JSON.stringify(pedidos) !== JSON.stringify(["superscore.pro?filtro=todos"]))
    falhas.push(`pedidos da busca: ${JSON.stringify(pedidos)} (esperado só filtro=todos, no host da casa)`);
  if ((ultima.cru || []).length !== bilhetes.length) falhas.push(`cru: ${(ultima.cru || []).length} para ${bilhetes.length} bilhetes`);

  // ── 2. formatador nos dois bilhetes reais ──
  const fmt = carregarContent().pegar("formatTicketCDS");
  for (const [cod, e] of Object.entries(ESPERADO)) {
    const b = bilhetes.find((x) => x.id === cod);
    if (!b) { falhas.push(`${cod}: bilhete ausente`); continue; }
    testes++;
    const txt = fmt(b);
    if (!txt.startsWith(`[Código: ${cod}]`)) falhas.push(`${cod}: marcador [Código:] ausente/errado`);
    if (!linha(txt, "Status (API):").includes("id interno " + e.numero)) falhas.push(`${cod}: falta o id interno ${e.numero}`);
    if (linha(txt, "Stake:") !== e.stake) falhas.push(`${cod}: stake esperada ${e.stake}, veio "${linha(txt, "Stake:")}"`);
    if (linha(txt, "Odd:") !== e.odd) falhas.push(`${cod}: odd esperada ${e.odd}, veio "${linha(txt, "Odd:")}"`);
    if (!e.st.test(linha(txt, "Status:"))) falhas.push(`${cod}: status "${linha(txt, "Status:")}"`);
    if (linha(txt, "Data (evento mais recente):") !== e.evento)
      falhas.push(`${cod}: evento esperado ${e.evento}, veio "${linha(txt, "Data (evento mais recente):")}"`);
    if (linha(txt, "Data (colocação):") !== e.coloc) falhas.push(`${cod}: colocação "${linha(txt, "Data (colocação):")}"`);
    if (linha(txt, "Retorno potencial:")) falhas.push(`${cod}: "Retorno potencial" num bilhete liquidado`);
    if (!txt.includes(e.perna)) falhas.push(`${cod}: seleção mal escrita:\n${txt}`);
    if (!txt.includes(e.jogo)) falhas.push(`${cod}: contexto do jogo mal escrito:\n${txt}`);
  }

  // ── 2b. perdida SINTÉTICA (declarada): a ganha real com `lost` e payout 0 ──
  // A conta não tinha perdida; o contrato de liquidação exige W e L de toda casa do harness.
  // O de-para de L é o da Chute da Sorte (5 perdidas REAIS no `chutedasorte.mjs`); aqui só se
  // prova que o bloco desta casa sai com L pelo dinheiro.
  {
    testes++;
    const b = bilhetes.find((x) => x.id === "79KGCXX8");
    if (b) {
      const p = JSON.parse(JSON.stringify(b));
      p.status = "lost"; p.retorno = 0;
      (p.sels || []).forEach((s) => { s.status = "lost"; });
      const txt = fmt(p);
      if (!/^Perdeu → L$/.test(linha(txt, "Status:"))) falhas.push(`perdida sintética: status "${linha(txt, "Status:")}"`);
      if (!txt.includes("[perna perdida]")) falhas.push(`perdida sintética: perna sem "perdida":\n${txt}`);
    }
  }

  // ── 3. sem login: para e avisa ──
  {
    testes++;
    const p3 = [];
    const { ultima: u3 } = await rodarInject({
      inject: "cds_inject.js", href: HOST + "/", semRequisicaoInicial: true,
      pedido: "__sharpenupCDSReq", responder: casaDublada(p3, { status401: true }), ms: 900,
    });
    if (!u3 || !u3.semLogin) falhas.push("401: o inject não avisou `semLogin`");
    if (p3.length !== 1) falhas.push(`401: insistiu (${p3.length} pedidos)`);
  }

  return { falhas, testes };
}
