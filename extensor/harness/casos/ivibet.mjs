// Ivibet (ivi-betwins.com, ivibet.com) — ESPELHO da Vave: a mesma API
// `GET platform.<host>/api/v2/bet/history`, o mesmo `vv_inject.js` e o mesmo `formatTicketVV`.
// Veio pelo ENSINO (pacotes #14 e #15, Jonathan, 30/12/2026), conta em BRL.
//
// A FIXTURE `ivibet.history.json` é a resposta da casa à aba sem filtro (30 dias, limit 10): 8
// bilhetes, 5 abertos, 2 ganhos e 1 CASHOUT, o primeiro da família. O gravador apagou os nomes: os
// TIMES são fictícios ("Mandante A"); ligas, esportes e países são os que a casa publica sem login.
// `userId` zerado. `ivibet.dicionarios.json` é o recorte dos dois dicionários públicos em `/pt`.
//
// O que este caso trava:
//   • CASHOUT real (18312049, múltipla de 2, 150 @ 4,34, sacado 112,55): `status` 8 no bilhete e nas
//     duas pernas, o valor repetido em `win`, `winFull` e `betCashoutAmount` → W por retorno ÷ stake.
//     Fora desse formato (clones), o bloco segue "a conferir".
//   • GANHA real que fecha com a odd (150 × 2,2 = 330), aberta e o domínio `platform.ivi-betwins.com`.
//
// NÃO COBERTO: perdida real (o filtro `status=1` voltou vazio; aqui é clone, e a régua está medida
// na Vave e na 20bet), devolvida, freebet, bônus, sistema, Bet Builder e o card da casa (nenhum
// print veio com o pacote: o código do card é suposto igual ao das irmãs).
import { rodarInject, carregarContent, fixture, linha } from "../sandbox.mjs";

export const casa = "Ivibet";

const ABERTA = /^em aberto \(aguardando resultado — NÃO liquidar; sem resultado\)$/;
const CASH = /^Cashout com retorno 112,55 BRL ≠ stake → W \(odd = retorno ÷ stake, MASTER_RESULTADO §5\.6\)$/;
const CONFERIR = /a conferir — não liquidar automaticamente/;
const ESPERADO = {
  "18317419": { st: ABERTA, odd: "2,72", pot: "408,00 BRL", col: "30/12/2026 08:53:07" },
  "18312052": { st: ABERTA, odd: "1,99", pot: "298,50 BRL", col: "29/12/2026 19:13:22" },
  "18312049": { st: CASH, odd: "4,34", col: "29/12/2026 19:12:59" },
  "18304428": { st: /^Ganhou → W \(retorno 330,00 BRL\)$/, odd: "2,2", col: "29/12/2026 09:22:32" },
  "18304420": { st: /^Ganhou → W \(retorno 333,00 BRL\)$/, odd: "2,22", col: "29/12/2026 09:21:50" },
};

const HOST = "https://ivi-betwins.com", API = "https://platform.ivi-betwins.com";
const TOKEN = "harness.token.falso.ivibet";
const HIST = () => JSON.parse(fixture("ivibet.history.json"));
const DIC = () => JSON.parse(fixture("ivibet.dicionarios.json"));

function casaIvi(registro) {
  const dic = DIC();
  return (url, opts) => {
    if (!String(url).startsWith(API)) return null;
    const u = new URL(String(url)), h = (opts && opts.headers) || {};
    const auth = h.authorization || h.Authorization || "";
    registro.push({ p: u.pathname, auth });
    if (/get-all-markets/.test(u.pathname)) return JSON.stringify(dic.markets);
    if (/get-all-outcomes/.test(u.pathname)) return JSON.stringify(dic.outcomes);
    if (u.pathname !== "/api/v2/bet/history") return JSON.stringify({ status: "ok", code: 200, data: {} });
    if (auth !== "Bearer " + TOKEN) return JSON.stringify({ status: "error", data: { messages: ["login"] }, code: 401 });
    return JSON.stringify(HIST());
  };
}

export async function capturar(registro = []) {
  const { ultima } = await rodarInject({
    inject: "vv_inject.js", href: HOST + "/br/cabinet/betting-history", semRequisicaoInicial: true,
    janelaExtra: { localStorage: { getItem: (k) => (k === "customer" ? JSON.stringify({ id: 1, token: TOKEN }) : null) } },
    pedido: "__sharpenupVVReq", responder: casaIvi(registro), ms: 600,
  });
  return ultima;
}

export async function rodar() {
  const registro = [], falhas = [];
  const ultima = await capturar(registro);
  if (!ultima) return { falhas: ["o inject não emitiu nenhuma mensagem"], testes: 0 };
  if (!ultima.hook || !ultima.fim) falhas.push("o inject não sinalizou `hook`/`fim`");
  if (ultima.semDicionario) falhas.push("o dicionário de mercados não carregou");
  if (!registro.some((r) => r.p === "/api/v2/bet/history")) falhas.push("o replay não chamou platform.ivi-betwins.com");
  const bilhetes = ultima.bilhetes || [], cru = ultima.cru || [];
  if (bilhetes.length !== 8 || cru.length !== 8) falhas.push(`esperava 8 bilhetes e 8 crus, vieram ${bilhetes.length} e ${cru.length}`);
  if (cru.some((c) => !c.cru || !c.cru.dicionario || "userId" in (c.cru.bet || {}))) falhas.push("cru sem dicionário ou com o `userId`");
  // O cru que o teste do servidor lê tem de ser o que o inject monta hoje.
  if (JSON.stringify(cru) !== JSON.stringify(JSON.parse(fixture("ivibet.cru.json")))) falhas.push("`ivibet.cru.json` não é mais o cru que o inject monta");

  const fmt = carregarContent().pegar("formatTicketVV");
  const porId = new Map(bilhetes.map((b) => [b.id, b]));
  let testes = 0;
  for (const b of bilhetes) {
    const txt = fmt(b);
    testes++;
    if (!txt.startsWith(`[Código: ${b.id}]`) || !/^\d{8}$/.test(b.id)) falhas.push(`${b.id}: marcador ou série do código`);
    if (linha(txt, "Moeda:") && linha(txt, "Moeda:") !== "BRL") falhas.push(`${b.id}: moeda "${linha(txt, "Moeda:")}"`);
    if (linha(txt, "Stake:") !== "150,00") falhas.push(`${b.id}: stake "${linha(txt, "Stake:")}"`);
    if (/\{[^}]*\}|sem nome|\[perna status /.test(txt)) falhas.push(`${b.id}: template, mercado ou status de perna sem resolver`);
  }
  for (const [id, e] of Object.entries(ESPERADO)) {
    const txt = fmt(porId.get(id) || {});
    if (!e.st.test(linha(txt, "Status:"))) falhas.push(`${id}: status "${linha(txt, "Status:")}"`);
    if (linha(txt, "Odd:") !== e.odd) falhas.push(`${id}: odd "${linha(txt, "Odd:")}", esperava ${e.odd}`);
    if (linha(txt, "Data (colocação):") !== e.col) falhas.push(`${id}: colocação "${linha(txt, "Data (colocação):")}"`);
    if (e.pot && linha(txt, "Retorno potencial (se ganhar):") !== e.pot) falhas.push(`${id}: potencial`);
  }
  {
    const txt = fmt(porId.get("18312049") || {});
    if (!/^- Cantos 1x2: Visitante B \[perna encerrada pelo cashout\]$/m.test(txt)) falhas.push("18312049: 1ª perna do cashout");
    if (!/^- Handicap \(incluindo prolongamento\): Visitante A \(\+28\.5\) \[perna encerrada pelo cashout\]$/m.test(txt)) falhas.push("18312049: `{-hcp}` com -28.5 não virou (+28.5)");
  }
  // Clones: fora do formato medido nada se decide sozinho; = stake é V; perdida é a régua da família.
  {
    const base = porId.get("18312049") || {};
    const c = (o) => linha(fmt(Object.assign({}, base, o)), "Status:");
    const pernaViva = (base.pernas || []).map((p, i) => Object.assign({}, p, i ? {} : { status: 0 }));
    for (const [nome, o] of [["perna ainda aberta", { pernas: pernaViva }], ["winFull diferente do sacado", { ganhoTotal: 200 }],
                             ["win diferente do sacado", { ganho: 37.45 }], ["sem betCashoutAmount", { cashout: null }],
                             ["cashout em status 2", { status: 2 }]]) {
      if (!CONFERIR.test(c(o))) falhas.push(`cashout com ${nome} virou "${c(o)}"`);
      testes++;
    }
    if (!/→ V$/.test(c({ cashout: 150, ganho: 150, ganhoTotal: 150 }))) falhas.push("cashout = stake não virou V");
    if (c({ status: 1, cashout: null, ganho: 0, ganhoTotal: 0 }) !== "Perdeu → L") falhas.push("perdida (clone) não virou L");
  }
  return { falhas, testes };
}
