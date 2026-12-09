// Super Beteiros (`superbeteiros.com`) — plataforma OddsIQ (s474), a 3ª plataforma nova que
// chegou pelo ENSINO: o Gabriel gravou a página de apostas com o New Bookies [Sharpenup] em
// 09/12/2026 (pacote de ensino #4, BACKLOG 3.27).
//
// FIXTURE: a resposta REAL de `GET /bets/c/_api/tUuW9kA9YkC-/v2/apostas?limite=50` da gravação,
// verbatim (`superbeteiros.apostas.json`). A conta tinha UMA aposta (o Gabriel confirmou): uma
// dupla ganha, 400 @ 4,83, `pago` 1932. Não há dado pessoal: só jogos, mercados e valores.
//
// ⚠ NINGUÉM LEU O CARD. O valor esperado sai do DINHEIRO do JSON (`pago` = `valor` × `odd`). A
// data é a COLOCAÇÃO (`em`, UTC) em São Paulo: a casa não publica o início do evento.
// O que a amostra não mostrou (aberta, perdida, anulada, a ausência de paginação) saiu do JS
// público do site (`chunks/0qirxk_s5wyi-.js` e `2zjeqm_ho8vee.js`): os testes desses usam
// clones da ganha com o campo trocado.
//
// O que se trava, em ordem:
//   1. busca a frio na página de apostas: o portal sai do caminho, um pedido `limite=50`;
//   2. na página raiz o portal sai da chamada que a tela faz (`/ao-vivo`);
//   3. sem portal nenhum o inject não pede nada e avisa `semUrl`;
//   4. sem login (401) a busca para e avisa;
//   5. lista CHEIA (50): pede o limite alto e fica com a maior; se a casa recusar, fica com os
//      50 e avisa `cheio`;
//   6. formatador: código, odd, stake, status pelo dinheiro, colocação em SP, as duas pernas com
//      o resultado do `legs` (a perna da liquidada diz `open`), e o potencial SÓ na aberta;
//   7. o que não tem amostra sobe "a conferir": turbo, vale, criar aposta, pagamento antecipado,
//      ganha que não fecha, perdida sem perna perdida; e a rede do dinheiro (pago = valor ⇒ V).
//
// O QUE ESTE CASO **NÃO** COBRE: a leitura do card (a 1ª captura real do Gabriel confere); qual
// código o card mostra (assumido o `ref` `OQ-…`); reais × centavos (assumido reais); o teto real
// do `limite` no servidor; aberta, perdida, anulada, cashout e meia REAIS desta casa.
//
// Mutação (09/12/2026): 15 aplicadas, 15 detectadas (8 no `oq_inject.js`: portal da página,
// portal da chamada, limite alto, aviso `cheio`, chave do `legs` sem índice, `retorno` =
// potencial, pedir sem portal, 401 sem aviso; 7 no `formatTicketOQ`: perdida sem perna perdida,
// sem a rede do V, potencial na liquidada, perna meia e turbo aceitos, data rotulada como evento,
// ganha sem conferir o dinheiro). Duas escaparam na 1ª bateria e viraram os casos 6b e o registro
// de pedido em qualquer portal.
import { rodarInject, carregarContent, fixture, linha } from "../sandbox.mjs";

export const casa = "superbeteiros";

const HOST = "https://superbeteiros.com";
const PORTAL = "tUuW9kA9YkC-";
const API = "/bets/c/_api/" + PORTAL;
const CONF = /a conferir/;
const REAL = JSON.parse(fixture("superbeteiros.apostas.json")).apostas[0];

// N apostas sintéticas (clones da real, `ref` distinto) para a lista cheia.
function lista(n) {
  const out = [];
  for (let i = 0; i < n; i++) out.push(Object.assign(JSON.parse(JSON.stringify(REAL)), { ref: "OQ-TEST-" + String(i).padStart(4, "0"), id: "uuid-" + i }));
  return JSON.stringify({ apostas: out });
}

// A perdida CRUA (a amostra não tem): a dupla real com a 2ª perna perdida e `pago` 0. Passa pelo
// inject inteiro, e é o que separa `pago` (o que pagou) de `retorno` (o potencial, 1932).
function perdidaCrua() {
  const c = JSON.parse(JSON.stringify(REAL));
  c.ref = "OQ-PERD-0001"; c.id = "uuid-perdida";
  c.resultado = "lost"; c.pago = 0;
  c.legs["v2:20261208E5AF51C5#1"].outcome = "lost";
  return c;
}

function casaDublada(pedidos, { status401 = false, cheia = 0, alto = null, comPerdida = false } = {}) {
  return (url) => {
    const u = new URL(url);
    if (u.pathname === API + "/ao-vivo") return JSON.stringify({ rows: [], sports: [] });
    // Todo pedido à lista conta, de QUALQUER portal: pedir com o portal errado (ou `null`) é falha.
    if (u.pathname.endsWith("/v2/apostas")) pedidos.push(u.pathname === API + "/v2/apostas" ? u.search : u.pathname + u.search);
    if (u.pathname !== API + "/v2/apostas") return null;
    if (status401) return { __status: 401, corpo: '{"detail":"unauthorized"}' };
    const lim = Number(u.searchParams.get("limite"));
    if (comPerdida) return JSON.stringify({ apostas: [REAL, perdidaCrua()] });
    if (!cheia) return fixture("superbeteiros.apostas.json");
    if (lim <= 50) return lista(Math.min(cheia, lim));
    return alto == null ? lista(Math.min(cheia, lim)) : alto;
  };
}

async function frio(opcoes = {}, { href = HOST + "/bets/c/" + PORTAL + "/apostas?aba=liquidadas", urlInicial = null, relogio } = {}) {
  const pedidos = [];
  const { ultima } = await rodarInject({
    inject: "oq_inject.js",
    href,
    semRequisicaoInicial: !urlInicial,
    urlInicial: urlInicial || undefined,
    optsInicial: urlInicial ? { method: "GET" } : undefined,
    pedido: "__sharpenupOQReq",
    responder: casaDublada(pedidos, opcoes),
    relogio,
    ms: 900,
  });
  return { ultima, pedidos };
}

export async function rodar() {
  const falhas = [];
  let testes = 0;

  // ── 1. busca a frio: o portal do caminho da página, um pedido de 50 ──
  const { ultima, pedidos } = await frio();
  testes++;
  if (!ultima) return { falhas: ["o inject não emitiu nenhuma mensagem"], testes };
  if (!ultima.hook) falhas.push("o inject não emitiu `hook:true` (autodiagnóstico cego)");
  if (!ultima.fim) falhas.push("não sinalizou `fim` — o robô ficaria esperando o teto");
  if (ultima.semUrl) falhas.push("portal no caminho da página e mesmo assim `semUrl`");
  if (ultima.cheio) falhas.push("1 aposta e o inject disse `cheio`");
  const bilhetes = ultima.bilhetes || [];
  if (bilhetes.length !== 1) falhas.push(`esperava 1 bilhete, vieram ${bilhetes.length}`);
  if (JSON.stringify(pedidos) !== JSON.stringify(["?limite=50"]))
    falhas.push(`pedidos da busca: ${JSON.stringify(pedidos)} (esperado só ?limite=50)`);
  if ((ultima.cru || []).length !== 1 || !(ultima.cru[0].cru || {}).legs)
    falhas.push("cru sem o bilhete VERBATIM (legs ausente)");
  if ((ultima.cru || [])[0] && ultima.cru[0].codigo !== "OQ-RFGR-DE32") falhas.push(`cru com código ${ultima.cru[0].codigo}`);

  // ── 2. página raiz: o portal sai da chamada da tela ──
  {
    testes++;
    const { ultima: u2, pedidos: p2 } = await frio({}, { href: HOST + "/", urlInicial: HOST + API + "/ao-vivo" });
    if (!u2 || u2.semUrl) falhas.push("raiz: o portal da chamada /ao-vivo não foi aprendido");
    if (p2.length !== 1 || ((u2 && u2.bilhetes) || []).length !== 1) falhas.push(`raiz: ${p2.length} pedido(s), ${((u2 && u2.bilhetes) || []).length} bilhete(s)`);
  }

  // ── 3. sem portal: não pede nada e avisa ──
  {
    testes++;
    const { ultima: u3, pedidos: p3 } = await frio({}, { href: HOST + "/", relogio: "turbo" });
    if (!u3 || !u3.semUrl) falhas.push("sem portal: o inject não avisou `semUrl`");
    if (!u3 || !u3.fim) falhas.push("sem portal: não sinalizou `fim`");
    if (p3.length) falhas.push(`sem portal: pediu ${p3.length} vez(es) sem saber o caminho`);
  }

  // ── 4. sem login ──
  {
    testes++;
    const { ultima: u4, pedidos: p4 } = await frio({ status401: true });
    if (!u4 || !u4.semLogin) falhas.push("401: o inject não avisou `semLogin`");
    if (!u4 || !u4.fim) falhas.push("401: não sinalizou `fim`");
    if (p4.length !== 1) falhas.push(`401: insistiu (${p4.length} pedidos)`);
  }

  // ── 5. lista cheia ──
  {
    testes++;
    const { ultima: u5, pedidos: p5 } = await frio({ cheia: 73 });
    const n5 = ((u5 && u5.bilhetes) || []).length;
    if (n5 !== 73) falhas.push(`cheia: esperava 73 pelo limite alto, vieram ${n5}`);
    if (JSON.stringify(p5) !== JSON.stringify(["?limite=50", "?limite=1000"])) falhas.push(`cheia: pedidos ${JSON.stringify(p5)}`);
    if (u5 && u5.cheio) falhas.push("cheia: o limite alto trouxe tudo e mesmo assim `cheio`");

    testes++;
    const { ultima: u6 } = await frio({ cheia: 73, alto: JSON.stringify({ apostas: [] }) });
    const n6 = ((u6 && u6.bilhetes) || []).length;
    if (n6 !== 50) falhas.push(`limite alto VAZIO: esperava manter os 50, ficaram ${n6}`);
    if (!u6 || !u6.cheio) falhas.push("limite alto vazio: não avisou `cheio`");

    testes++;
    const { ultima: u7 } = await frio({ cheia: 73, alto: { __status: 422, corpo: '{"detail":"limite"}' } });
    if (((u7 && u7.bilhetes) || []).length !== 50 || !(u7 && u7.cheio)) falhas.push("limite alto RECUSADO (422): não manteve os 50 com `cheio`");
  }

  // ── 6. formatador ──
  const fmt = carregarContent().pegar("formatTicketOQ");
  const b = bilhetes[0] || {};
  {
    testes++;
    const txt = fmt(b);
    if (!txt.startsWith("[Código: OQ-RFGR-DE32]")) falhas.push(`marcador [Código:] ausente/errado:\n${txt}`);
    if (linha(txt, "Data (colocação):") !== "08/12/2026 08:30:24") falhas.push(`colocação "${linha(txt, "Data (colocação):")}" (o em vem em UTC)`);
    if (linha(txt, "Data (evento")) falhas.push("data de evento inventada (a casa não publica)");
    if (linha(txt, "Stake:") !== "400,00") falhas.push(`stake "${linha(txt, "Stake:")}"`);
    if (linha(txt, "Odd:") !== "4,83") falhas.push(`odd "${linha(txt, "Odd:")}"`);
    if (!/^Ganhou → W \(retorno R\$ 1932,00\)$/.test(linha(txt, "Status:"))) falhas.push(`status "${linha(txt, "Status:")}"`);
    if (linha(txt, "Tipo:") !== "Múltipla (2 seleções)") falhas.push(`tipo "${linha(txt, "Tipo:")}"`);
    if (linha(txt, "Retorno potencial:")) falhas.push("\"Retorno potencial\" num bilhete liquidado");
    if (!linha(txt, "Status (API):").includes("id interno 232cf23a-bdda-4c6b-b067-39b28f3062d8")) falhas.push("falta o id interno no bloco");
    for (const p of ["- Assistências do Jogador (inclui prorrogação): Evan Bouchard Menos de 0.5 [perna ganha]",
                     "- 1º Tempo - Mais Escanteios: Mantova [perna ganha]",
                     "    Jogo: Minnesota Wild x Edmonton Oilers · placar final 1×5",
                     "    Odd da seleção: 2,16", "    Odd da seleção: 2,24"]) {
      if (!txt.includes(p)) falhas.push(`seleção mal escrita (falta "${p}"):\n${txt}`);
    }
  }

  // ── 6b. a perdida CRUA, pelo inject inteiro: `pago` 0 (não o potencial) e a perna do `legs` ──
  {
    testes++;
    const { ultima: u8 } = await frio({ comPerdida: true });
    const per = ((u8 && u8.bilhetes) || []).find((x) => x.id === "OQ-PERD-0001");
    const txt = per ? fmt(per) : "";
    if (linha(txt, "Status:") !== "Perdeu → L") falhas.push(`perdida crua: status "${linha(txt, "Status:")}"`);
    if (!txt.includes("- 1º Tempo - Mais Escanteios: Mantova [perna perdida]")) falhas.push(`perdida crua: perna mal lida:\n${txt}`);
  }

  // ── 7. aberta, perdida, anulada; o que não tem amostra sobe "a conferir" ──
  {
    const varia = (mud, pernas) => {
      const c = Object.assign(JSON.parse(JSON.stringify(b)), mud);
      if (pernas) c.sels = c.sels.map((s, i) => Object.assign(s, pernas[i] || {}));
      return fmt(c);
    };
    const casos = [
      ["aberta", { status: "open", resultado: "", retorno: null }, [{ status: "" }, { status: "" }], /^em aberto/],
      ["perdida", { resultado: "lost", retorno: 0 }, [{}, { status: "lost" }], /^Perdeu → L$/],
      ["perdida com pago nulo", { resultado: "lost", retorno: null }, [{}, { status: "lost" }], /^Perdeu → L$/],
      ["perdida sem perna perdida", { resultado: "lost", retorno: 0 }, null, CONF],
      ["pago = valor", { resultado: "void", retorno: 400 }, null, /→ V$/],
      ["ganha que não fecha", { retorno: 1900 }, null, CONF],
      ["turbo", { turbo: true }, null, CONF],
      ["vale", { vale: true }, null, CONF],
      ["criar aposta", {}, [{ tipo: "criar" }], CONF],
      ["pagamento antecipado", {}, [{ antecipado: true }], CONF],
      ["perna meia", {}, [{ status: "half_won" }], CONF],
    ];
    for (const [rot, mud, pernas, rx] of casos) {
      testes++;
      const st = linha(varia(mud, pernas), "Status:");
      if (!rx.test(st)) falhas.push(`${rot}: status "${st}"`);
    }
    testes++;
    const ab = varia({ status: "open", resultado: "", retorno: null }, [{ status: "" }, { status: "" }]);
    if (linha(ab, "Retorno potencial:") !== "R$ 1932,00") falhas.push(`aberta: potencial "${linha(ab, "Retorno potencial:")}"`);
    if (!ab.includes("[perna em aberto]")) falhas.push(`aberta: perna sem resultado mal escrita:\n${ab}`);
  }

  return { falhas, testes };
}
