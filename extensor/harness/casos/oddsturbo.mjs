// Oddsturbo (plataforma PRÓPRIA, `oddsturbo.com`, rodapé "solutiplay") — s473.
//
// O que o recon mediu (02/12/2026, um usuário COM conta, "Copy response" do DevTools; nós não
// temos conta e ninguém daqui viu a tela):
//   • aba "Em aberto":   GET …/apostas?aba=aberto
//   • aba "Resolvidas":  GET …/apostas?aba=resolvidas&status=resolvidas&page=1
//     O DevTools mostrou só o NOME da requisição: o caminho antes de `apostas` não foi visto
//     (o provável é `/api/conta/apostas`). Este caso usa DE PROPÓSITO outro caminho
//     (`/api/minha-area/apostas`) para provar que o inject usa o caminho APRENDIDO.
//   • resposta `{ bilhetes:[…], pagina, temMais }` nas duas abas; dinheiro em texto com ponto.
//   • as fixtures são as duas respostas inteiras, byte a byte (conferido), sem campo de usuário
//     nenhum: 5 múltiplas de R$ 150, 1 aberta (com perna `half_won`), 1 ganha, 3 perdidas (1
//     com perna `refunded`). NÃO HÁ simples, boost, cashout, freebet, sistema nem void.
//
// PROCEDÊNCIA DOS VALORES ESPERADOS: o DINHEIRO do próprio JSON (`actual_payout` contra stake ×
// odd), porque não há card lido. Toda conta está escrita ao lado. A data é o início da perna
// mais recente (UTC → São Paulo).
//
// AS ARMADILHAS QUE ESTE CASO TRAVA
//
// 1. `total_odds` É O PRODUTO ARREDONDADO A 3 CASAS e o pagamento usa o CHEIO (JLV7SD36: 2,35 ×
//    1,95 × 2,22 = 10,17315; "10.173"; pagou 1.525,97, e 150 × 10,173 = 1.525,95). A ganha
//    fecha pelo produto e a odd gravada é o produto, a mesma do `ficha._odd`.
// 2. FUSO: 3 das 5 têm a última perna depois da meia-noite UTC (`2026-12-02T01:30Z`), que em
//    Brasília é 01/12 às 22:30. Data em UTC jogaria o bilhete para o dia seguinte.
// 3. `total_odds` NÃO é refeita com perna devolvida (CB5U6FB2: 14,124 = 2,2 × 2,4 × 2,675, com
//    a perna de 2,2 `refunded`). Ganha assim só fecha pelo fator de cada perna.
// 4. `potential_payout` da aberta NÃO muda com a perna meia (TF2R67GZ: 965,25 = 150 × 6,435, com
//    a perna `half_won` já liquidada). Sai só como "Retorno potencial", nunca como retorno.
// 5. O caminho da lista é APRENDIDO, nunca chutado: sem a tela pedir a lista, o inject não pede
//    nada e avisa `semUrl`. Outro host e outro método não contam.
// 6. PAGINAÇÃO por `page` até `temMais:false`; página repetida (sem código novo) encerra.
//
// MUTAÇÕES (s473, 02/12/2026): 16 aplicadas, 16 detectadas. Inject: caminho chutado, busca a
// frio, `temMais` ignorado, sem anti-loop, outro host aceito, retorno = potencial, Resolvidas sem
// `status=resolvidas`. Formatador: ganha só pela odd da casa, data pela perna mais cedo,
// devolvida pagando a odd, sem a rede do V, odd da ganha = a da casa, potencial em todo
// bilhete, retorno zero vira L com qualquer status, sistema liquidado, meia sem a perna.
// O QUE NÃO COBRE: o card (ninguém o leu), o caminho real da URL, uma 2ª página real,
// simples, boost (`super_odd`), cashout (`pagamentoAntecipado`/`resolvidoPor`), freebet,
// `stake_bonus`, sistema (`combos`) e todo status fora de pending/won/lost (bilhete) e
// pending/won/lost/half_won/refunded (perna). Os sintéticos são clones dos reais com um campo
// trocado e só provam que o desconhecido sobe "a conferir".
import { rodarInject, carregarContent, fixture, linha } from "../sandbox.mjs";

export const casa = "ODDSTURBO";

const HREF = "https://oddsturbo.com/minha-conta/apostas";
const BASE = "https://oddsturbo.com/api/minha-area/apostas";
const URL_ABERTO = BASE + "?aba=aberto";

const W = (r) => new RegExp(`^Ganhou → W \\(retorno R\\$ ${r}\\)$`);
const WP = (r) => new RegExp(`^Ganhou → W \\(retorno R\\$ ${r}; múltipla com perna devolvida ou meia, odd = retorno ÷ stake\\)$`);
const L = /^Perdeu → L$/;
const AB = /^em aberto \(aguardando resultado — NÃO liquidar; sem resultado\)$/;
const CONF = /a conferir — não liquidar automaticamente/;

// Valores pelo dinheiro do JSON (ver o cabeçalho); colocação e evento em Brasília.
const ESPERADO = {
  // 150 × 10,17315 = 1.525,9725 → pagou 1.525,97 (armadilha 1)
  "JLV7SD36": { st: W("1525,97"), odd: "10,17315", data: "01/12/2026 14:08", evento: "01/12/2026 16:45:00" },
  // perdidas: retorno "0.00", odd = total_odds
  "W7AMMB5Z": { st: L, odd: "9,792", data: "01/12/2026 14:11", evento: "01/12/2026 22:30:00" },
  "CB5U6FB2": { st: L, odd: "14,124", data: "01/12/2026 14:05", evento: "01/12/2026 22:30:00" },
  "E2LXA8TL": { st: L, odd: "12,65", data: "01/12/2026 14:03", evento: "01/12/2026 22:30:00" },
  // aberta: sem retorno, odd = total_odds
  "TF2R67GZ": { st: AB, odd: "6,435", data: "01/12/2026 14:09", evento: "02/12/2026 16:30:00" },
};

const aba = (url) => { try { return new URL(url).searchParams.get("aba"); } catch (e) { return null; } };
const pagina = (url) => { try { return new URL(url).searchParams.get("page"); } catch (e) { return null; } };

function responderPadrao(fxA, fxR, pedidas) {
  return (url, opts) => {
    if (!url.startsWith(BASE + "?")) return null;
    if (pedidas) pedidas.push({ url, metodo: ((opts && opts.method) || "GET").toUpperCase() });
    if (aba(url) === "aberto") return JSON.stringify(fxA);
    if (aba(url) === "resolvidas") return JSON.stringify(fxR);
    return null;
  };
}

export async function rodar() {
  const fxA = JSON.parse(fixture("oddsturbo.aberto.json"));
  const fxR = JSON.parse(fixture("oddsturbo.resolvidas.json"));
  const pedidas = [];

  // A tela abre "Em aberto" (a requisição que o hook aprende) e o content pede a rodada.
  const { ultima } = await rodarInject({
    inject: "ot_inject.js", href: HREF, urlInicial: URL_ABERTO,
    pedido: "__sharpenupOTReq",
    responder: responderPadrao(fxA, fxR, pedidas),
  });

  const falhas = [];
  if (!ultima) return { falhas: ["o inject não emitiu nenhuma mensagem"], testes: 0 };
  if (!ultima.hook) falhas.push("o inject não emitiu `hook:true` (autodiagnóstico cego)");
  if (!ultima.fim) falhas.push("o inject não sinalizou `fim` (o robô ficaria esperando o teto)");
  if (ultima.semUrl) falhas.push("`semUrl` ligado com a lista aprendida");
  const bilhetes = ultima.bilhetes || [];
  const total = fxA.bilhetes.length + fxR.bilhetes.length;
  if (bilhetes.length !== total) falhas.push(`esperava ${total} bilhetes normalizados, vieram ${bilhetes.length}`);
  if (bilhetes.some((b) => !/^[A-Z0-9]{8}$/.test(b.id))) falhas.push("o id do bilhete não é o `code` de 8 caracteres");
  // 1 da tela + 1 por aba no replay
  if (ultima.respostas !== 3) falhas.push(`respostas = ${ultima.respostas}, esperava 3 (a da tela + as 2 abas)`);
  const replay = pedidas.slice(1);
  if (replay.length !== 2) falhas.push(`o replay pediu ${replay.length} página(s), esperava 2: ${JSON.stringify(replay.map((p) => p.url))}`);
  if (pedidas.some((p) => p.metodo !== "GET")) falhas.push("o inject mandou método diferente de GET");
  const res = replay.find((p) => aba(p.url) === "resolvidas");
  if (!res || !/status=resolvidas/.test(res.url) || pagina(res.url) !== "1") {
    falhas.push(`a aba Resolvidas não foi pedida como a tela pede (status=resolvidas&page=1): ${res && res.url}`);
  }
  if (!replay.every((p) => p.url.startsWith(BASE + "?"))) falhas.push("o replay não usou o caminho APRENDIDO (armadilha 5)");
  // s481: a tela da Oddsturbo pede só `aba=aberto`, e o replay repete ISSO. O `status=aberto&page=1`
  // dos espelhos (craquevip.mjs) só entra quando a tela o manda.
  const abe = replay.find((p) => aba(p.url) === "aberto");
  if (!abe || new URL(abe.url).search !== "?aba=aberto") falhas.push(`a aba Em aberto não foi pedida como a tela pede (só aba=aberto): ${abe && abe.url}`);
  if (!Array.isArray(ultima.cru) || ultima.cru.length !== total) falhas.push("o inject não mandou o cru de cada bilhete");
  else {
    const c = ultima.cru.find((x) => x.codigo === "JLV7SD36");
    if (!c || !c.cru || c.cru.code !== "JLV7SD36" || c.cru.total_odds !== "10.173" || !Array.isArray(c.cru.pernas)) {
      falhas.push("o cru da ganha não é o bilhete da casa verbatim (com `code`, `total_odds` e `pernas`)");
    }
  }

  const fmt = carregarContent().pegar("formatTicketOT");
  let testes = 0;
  for (const b of bilhetes) {
    const txt = fmt(b);
    if (!txt.startsWith(`[Código: ${b.id}]`)) falhas.push(`${b.id}: marcador [Código:] ausente/errado`);
    if (!linha(txt, "Status (API):")) falhas.push(`${b.id}: falta o status cru da API`);
    if (b.status !== "pending" && linha(txt, "Retorno potencial:")) falhas.push(`${b.id}: "Retorno potencial" num bilhete liquidado`);
    if (b.status !== "pending" && CONF.test(linha(txt, "Status:"))) falhas.push(`${b.id}: liquidada da amostra ficou a conferir ("${linha(txt, "Status:")}")`);
  }

  for (const [cod, e] of Object.entries(ESPERADO)) {
    const b = bilhetes.find((x) => x.id === cod);
    if (!b) { falhas.push(`${cod}: bilhete ausente`); continue; }
    const txt = fmt(b);
    testes++;
    const odd = linha(txt, "Odd:"), st = linha(txt, "Status:"), stake = linha(txt, "Stake:");
    if (odd !== e.odd) falhas.push(`${cod}: odd esperada ${e.odd}, veio "${odd}"`);
    if (!e.st.test(st)) falhas.push(`${cod}: status "${st}"`);
    if (stake !== "150,00") falhas.push(`${cod}: stake esperada 150,00, veio "${stake}"`);
    if (!linha(txt, "Data (colocação):").startsWith(e.data)) falhas.push(`${cod}: colocação esperada ${e.data}, veio "${linha(txt, "Data (colocação):")}"`);
    if (linha(txt, "Data (evento mais recente):") !== e.evento) falhas.push(`${cod}: evento esperado ${e.evento}, veio "${linha(txt, "Data (evento mais recente):")}" (armadilha 2: o início vem em UTC)`);
    if (linha(txt, "Tipo:") !== "Múltipla (3 seleções)") falhas.push(`${cod}: tipo "${linha(txt, "Tipo:")}"`);
  }

  // Armadilha 4: o potencial só aparece na aberta, rotulado como potencial.
  {
    const txt = fmt(bilhetes.find((x) => x.id === "TF2R67GZ") || {});
    if (linha(txt, "Retorno potencial:") !== "R$ 965,25") falhas.push(`TF2R67GZ: retorno potencial "${linha(txt, "Retorno potencial:")}"`);
    if (!txt.includes("- Handicap Asiático: Colchester United +1.0,+1.5 [perna meia vitória]")) falhas.push(`TF2R67GZ: perna meia mal escrita:\n${txt}`);
    if (!txt.includes("- Handicap de Escanteios: Sunderland +3.5 [perna em aberto]")) falhas.push("TF2R67GZ: perna em aberto mal escrita");
    const per = fmt(bilhetes.find((x) => x.id === "W7AMMB5Z") || {});
    if (/1468|1\.468/.test(per)) falhas.push("W7AMMB5Z: o potencial R$ 1.468,80 entrou no bloco da perdida");
  }
  // Armadilha 3 e a seleção completa: mercado, opção, jogo, liga, esporte, placar e a odd.
  {
    const txt = fmt(bilhetes.find((x) => x.id === "CB5U6FB2") || {});
    if (!txt.includes("- Empate Anula Aposta: Walsall [perna devolvida]")) falhas.push(`CB5U6FB2: perna devolvida mal escrita:\n${txt}`);
    if (!txt.includes("Jogo: Houston Rockets x Toronto Raptors · Liga: NBA · Esporte: basketball · Início: 01/12/2026 22:30:00 · Placar: 119-114")) {
      falhas.push(`CB5U6FB2: contexto da perna de basquete mal escrito:\n${txt}`);
    }
    if (!/Odd da seleção: 2,675/.test(txt)) falhas.push("CB5U6FB2: a odd de cada seleção sumiu");
  }

  testes += sinteticos(falhas, fmt, bilhetes);
  testes += await semUrl(falhas, fxA, fxR);
  testes += await esperaATela(falhas, fxA, fxR);
  testes += await paginacao(falhas, fxA, fxR);
  testes += await paginaRepetida(falhas, fxA, fxR);
  testes += await semLixo(falhas, fxA);
  testes += await deslogado(falhas);
  testes += await novaRodada(falhas, fxA, fxR);
  return { falhas, testes };
}

// Clones dos bilhetes reais com um campo trocado: o que a amostra não tem sobe a conferir ou em
// aberto, nunca liquidado por chute; o que o dinheiro prova, liquida.
function sinteticos(falhas, fmt, bilhetes) {
  const ganha = bilhetes.find((x) => x.id === "JLV7SD36");
  const devol = bilhetes.find((x) => x.id === "CB5U6FB2");
  const perdida = bilhetes.find((x) => x.id === "W7AMMB5Z");
  if (!ganha || !devol || !perdida) { falhas.push("sintéticos: bilhete-base ausente"); return 0; }
  let n = 0;
  const st = (b) => linha(fmt(b), "Status:");
  const ok = (cond, msg) => { n++; if (!cond) falhas.push(msg); };

  ok(CONF.test(st({ ...ganha, status: "cashout" })), `status desconhecido com retorno virou "${st({ ...ganha, status: "cashout" })}"`);
  ok(CONF.test(st({ ...ganha, status: "suspensa", retorno: null })), "status desconhecido sem retorno virou liquidado");
  // Rede do dinheiro: liquidada com retorno = stake é V, com qualquer rótulo.
  ok(/^Devolvida \(retorno = stake, status "void"\) → V$/.test(st({ ...ganha, status: "void", retorno: 150 })),
     `retorno = stake não virou V: "${st({ ...ganha, status: "void", retorno: 150 })}"`);
  ok(/→ V$/.test(st({ ...ganha, status: "zzz", retorno: 150 })), "rótulo desconhecido com retorno = stake não virou V");
  ok(CONF.test(st({ ...ganha, retorno: 1400 })), "won com retorno que não fecha virou W");
  ok(CONF.test(st({ ...perdida, retorno: 300 })), "lost com dinheiro virou liquidado");
  ok(CONF.test(st({ ...perdida, status: "won", retorno: 0 })), "won com retorno zero virou liquidado");
  ok(CONF.test(st({ ...ganha, freebet: true })), "freebet sem amostra virou liquidado");
  ok(CONF.test(st({ ...ganha, stakeBonus: 10 })), "bônus de stake sem amostra virou liquidado");
  ok(CONF.test(st({ ...ganha, sistema: true })), "sistema (combos) sem amostra virou liquidado");
  ok(AB.test(st({ ...perdida, status: "pending", retorno: null })), "pending não ficou em aberto");

  // Armadilha 3: ganha com perna devolvida fecha pelo fator (a devolvida paga 1).
  // 150 × 2,4 × 2,675 = 963,00 (a `total_odds` 14,124 incluía o 2,2 da devolvida).
  const ganhaDev = { ...devol, status: "won", retorno: 963,
                     sels: devol.sels.map((s, i) => (i === 0 ? s : { ...s, status: "won" })) };
  ok(WP("963,00").test(st(ganhaDev)), `ganha com perna devolvida: "${st(ganhaDev)}"`);
  ok(linha(fmt(ganhaDev), "Odd:") === "6,42", `ganha com perna devolvida: odd "${linha(fmt(ganhaDev), "Odd:")}" (= 963 ÷ 150)`);
  // 150 × 2,2 × 2,4 × 2,675 sem o fator 1 da devolvida daria 2.118,60 e fecharia pela odd da
  // casa (o dinheiro manda); 1.000 não fecha conta nenhuma e sobe a conferir.
  ok(CONF.test(st({ ...ganhaDev, retorno: 1000 })), "ganha com devolvida e retorno que não fecha virou W");
  // Meia vitória dentro da múltipla: fator (odd + 1) ÷ 2. 150 × 2,35 × 1,95 × (2,22 + 1) / 2.
  const ganhaMeia = { ...ganha, retorno: 150 * 2.35 * 1.95 * 1.61,
                      sels: ganha.sels.map((s, i) => (i === 2 ? { ...s, status: "half_won" } : s)) };
  ok(/^Ganhou → W .*múltipla com perna devolvida ou meia/.test(st(ganhaMeia)), `ganha com perna meia: "${st(ganhaMeia)}"`);
  ok(CONF.test(st({ ...ganha, sels: ganha.sels.map((s, i) => (i === 2 ? { ...s, status: "lost" } : s)) })),
     "won com perna perdida e retorno cheio virou W");
  // Simples (sem amostra nesta casa): meia pelas DUAS provas.
  const simples = { ...ganha, tipo: "single", odd: 1.9, retorno: 150 / 2 * 1.9 + 75,
                    sels: [{ ...ganha.sels[0], odd: 1.9, status: "half_won" }] };
  ok(/^Meia vitória → HW/.test(st(simples)), `simples meia vitória: "${st(simples)}"`);
  ok(linha(fmt(simples), "Tipo:") === "Simples", "simples com tipo errado");
  ok(CONF.test(st({ ...simples, sels: [{ ...simples.sels[0], status: "won" }] })), "simples meia sem a perna half_won virou liquidada");
  const hl = { ...simples, status: "lost", retorno: 75, sels: [{ ...simples.sels[0], status: "half_lost" }] };
  ok(/^Meia derrota → HL/.test(st(hl)), `simples meia derrota: "${st(hl)}"`);
  // Super odd: a ganha que fecha pela odd da casa liquida; a informação sobe no Status (API).
  const boost = { ...ganha, superOdd: true, oddNormal: 9.5, odd: 11, retorno: 1650 };
  ok(W("1650,00").test(st(boost)), `super odd que fecha pela odd da casa: "${st(boost)}"`);
  ok(/super odd \(odd normal 9,5\)/.test(linha(fmt(boost), "Status (API):")), "super odd não aparece no Status (API)");
  return n;
}

// Armadilha 5: a tela não pediu a lista. O inject NÃO chuta caminho: não pede nada, avisa
// `semUrl` e não sinaliza `fim` (o robô espera o operador abrir "Minhas apostas").
async function semUrl(falhas, fxA, fxR) {
  const pedidas = [];
  const { ultima, urls } = await rodarInject({
    inject: "ot_inject.js", href: HREF, semRequisicaoInicial: true, pedido: "__sharpenupOTReq",
    responder: responderPadrao(fxA, fxR, pedidas),
  });
  if (!ultima || ultima.semUrl !== true) falhas.push("semUrl: o inject não avisou que não aprendeu a lista");
  if (urls.length) falhas.push(`semUrl: o inject pediu ${JSON.stringify(urls)} sem ter aprendido o caminho (chute)`);
  if (ultima && ultima.fim) falhas.push("semUrl: `fim` sem ter buscado nada (o robô desistiria calado)");
  return 1;
}

// Pedido ANTES da tela: quando a tela finalmente pede a lista, o replay arranca sozinho.
async function esperaATela(falhas, fxA, fxR) {
  const { ultima } = await rodarInject({
    inject: "ot_inject.js", href: HREF, semRequisicaoInicial: true, pedido: "__sharpenupOTReq",
    responder: responderPadrao(fxA, fxR, null),
    janelaExtra: { __aoMontar: (j) => setTimeout(() => j.fetch(URL_ABERTO), 60) },
  });
  const n = ultima ? (ultima.bilhetes || []).length : 0;
  if (!ultima || !ultima.fim || n !== fxA.bilhetes.length + fxR.bilhetes.length) {
    falhas.push(`esperaATela: o pedido feito antes da tela não virou replay (${n} bilhetes, fim=${ultima && ultima.fim})`);
  }
  return 1;
}

// Armadilha 6: `temMais:true` na página 1 → pede a 2, que diz `temMais:false`.
async function paginacao(falhas, fxA, fxR) {
  const p1 = { bilhetes: fxR.bilhetes.slice(0, 2), pagina: 1, temMais: true };
  const p2 = { bilhetes: fxR.bilhetes.slice(2), pagina: 2, temMais: false };
  const pedidas = [];
  const { ultima } = await rodarInject({
    inject: "ot_inject.js", href: HREF, urlInicial: URL_ABERTO, pedido: "__sharpenupOTReq",
    responder: (url) => {
      if (!url.startsWith(BASE + "?")) return null;
      pedidas.push(url);
      if (aba(url) === "aberto") return JSON.stringify(fxA);
      return JSON.stringify(pagina(url) === "2" ? p2 : p1);
    },
  });
  const n = ultima ? (ultima.bilhetes || []).length : 0;
  if (n !== fxA.bilhetes.length + fxR.bilhetes.length) falhas.push(`paginação: ${n} bilhetes (a página 2 não veio?)`);
  if (!pedidas.some((u) => aba(u) === "resolvidas" && pagina(u) === "2")) falhas.push("paginação: a página 2 nunca foi pedida");
  if (pedidas.some((u) => pagina(u) === "3")) falhas.push("paginação: pediu a página 3 depois de `temMais:false`");
  return 1;
}

// A casa diz `temMais:true` para sempre e repete a mesma página: o anti-loop encerra.
async function paginaRepetida(falhas, fxA, fxR) {
  let n = 0;
  const { ultima } = await rodarInject({
    inject: "ot_inject.js", href: HREF, urlInicial: URL_ABERTO, pedido: "__sharpenupOTReq",
    responder: (url) => {
      if (!url.startsWith(BASE + "?")) return null;
      if (aba(url) === "aberto") return JSON.stringify(fxA);
      n++;
      return JSON.stringify({ ...fxR, pagina: Number(pagina(url)), temMais: true });
    },
  });
  if (n > 2) falhas.push(`paginaRepetida: ${n} páginas pedidas com a mesma lista (loop)`);
  if (!ultima || !ultima.fim) falhas.push("paginaRepetida: sem `fim` depois da página repetida");
  return 1;
}

// Respostas que NÃO são a lista: outro host, outro método, outro caminho.
async function semLixo(falhas, fxA) {
  const { ultima } = await rodarInject({
    inject: "ot_inject.js", href: HREF, semRequisicaoInicial: true,
    urlsExtra: [
      "https://outra.com/api/conta/apostas?aba=aberto",
      { url: URL_ABERTO, opts: { method: "POST", body: "{}" } },
      "https://oddsturbo.com/api/conta/giros",
    ],
    responder: () => JSON.stringify(fxA),
  });
  const n = ultima ? (ultima.bilhetes || []).length : 0;
  if (n) falhas.push(`semLixo: ${n} bilhete(s) de resposta que não é a lista`);
  if (ultima && ultima.respostas) falhas.push(`semLixo: respostas = ${ultima.respostas}`);
  return 1;
}

// Sessão caída: a resposta é objeto sem `bilhetes`. Não conta, e o caminho não é aprendido.
async function deslogado(falhas) {
  const { ultima } = await rodarInject({
    inject: "ot_inject.js", href: HREF, urlInicial: URL_ABERTO, pedido: "__sharpenupOTReq",
    responder: (url) => (url.startsWith(BASE) ? JSON.stringify({ error: "unauthorized" }) : null),
  });
  if (!ultima) { falhas.push("deslogado: nenhuma mensagem"); return 1; }
  if (ultima.respostas !== 0) falhas.push(`deslogado: respostas = ${ultima.respostas} (o erro contou como lista)`);
  if (ultima.semUrl !== true) falhas.push("deslogado: aprendeu o caminho de uma resposta de erro");
  return 1;
}

// Pedido novo é rodada NOVA: o acumulado zera e as abas são pedidas de novo (lição da s393).
async function novaRodada(falhas, fxA, fxR) {
  let rodadas = 0;
  const { ultima } = await rodarInject({
    inject: "ot_inject.js", href: HREF, urlInicial: URL_ABERTO, pedido: "__sharpenupOTReq",
    pedidoTardio: { __sharpenupOTReq: true },
    responder: (url) => {
      if (!url.startsWith(BASE + "?")) return null;
      if (aba(url) === "aberto") return JSON.stringify(fxA);
      rodadas++;
      return JSON.stringify(rodadas === 1 ? fxR : { ...fxR, bilhetes: fxR.bilhetes.slice(0, 1) });
    },
  });
  const n = ultima ? (ultima.bilhetes || []).length : 0;
  if (rodadas !== 2) falhas.push(`novaRodada: a 2ª rodada não pediu as Resolvidas de novo (${rodadas})`);
  if (n !== fxA.bilhetes.length + 1) falhas.push(`novaRodada: a 2ª rodada carregou o acumulado velho (${n} bilhetes)`);
  return 1;
}
