// DeuSorte (`deusorte.bet`) — plataforma PRÓPRIA (s475), a 4ª plataforma nova que chegou pelo
// ENSINO: o Gabriel gravou a página de apostas com o New Bookies [Sharpenup] em 10/12/2026 (pacote
// de ensino #6, BACKLOG 3.28).
//
// FIXTURE: a resposta REAL de `GET /api/sportsbook/my-bets?status=pending&cashout=1` da gravação,
// verbatim (`deusorte.my-bets.json`): 9 apostas, TODAS em aberto (7 simples, 2 múltiplas de tênis).
// Não há dado pessoal: só jogos, mercados, valores e o `reference` do bilhete.
//
// ⚠ NINGUÉM LEU O CARD. O valor esperado sai do DINHEIRO do JSON (`potential_return` = `stake` ×
// `total_odds` nas 9) e do JS público do site (`/_nuxt/BK3BCEVF.js`): o "ID da aposta" do card é
// o `reference`, os status da liquidada (won · lost · void · cashout · refunded), o `Bearer` do
// `localStorage.token` e a tabela de mercados (`f1`/`Zs`). Os testes da liquidada usam clones da
// aberta com o campo trocado.
//
// O que se trava, em ordem:
//   1. busca a frio com o token do `localStorage`: UM pedido sem parâmetro, com `Bearer`;
//   2. o header que a TELA mandou vence o storage;
//   3. `token_entrar_como` (sessionStorage, o modo do admin) vence o `localStorage`, como na tela;
//   4. sem token nenhum o inject não pede nada e avisa `semLogin`;
//   5. 401: para e avisa;
//   6. lista CHEIA (50): tenta o pedido alto e fica com a maior; se a casa ignorar, avisa `cheio`;
//   7. formatador: código = `reference`, data = início do evento (o mais recente), colocação,
//      stake, odd, potencial SÓ na aberta, mercado pela tabela da casa, seleção genérica traduzida
//      e a não genérica crua;
//   8. liquidada pelo dinheiro: W que fecha, L com perna perdida, V pela rede; o que não tem
//      amostra sobe "a conferir" (cashout, builder, perna meia, pagamento antecipado, super odd,
//      "Retorno parcial", ganha que não fecha, perdida sem perna perdida);
//   9. a tabela do `content.js` é IGUAL à do adaptador (`app/adaptadores/ds_mercados.json`).
//
// O QUE ESTE CASO **NÃO** COBRE: a leitura do card (a 1ª captura real do Gabriel confere); o
// nome real do parâmetro de paginação (`limit`/`per_page` são palpites, e a lista pode nunca passar
// de 50); reais × centavos (assumido reais pela conta da potencial); qualquer liquidada REAL.
//
// Mutação (10/12/2026): 17 aplicadas, 17 detectadas. No `ds_inject.js` (8): sem Bearer, storage
// vence a tela, localStorage vence o entrar_como, pedir sem token, 401 sem aviso, sem o pedido
// alto, `cheio` sem conferir, código = `id` em vez de `reference`. No `formatTicketDS` (9): data =
// colocação, potencial na liquidada, perdida sem perna perdida, sem a rede do V, cashout aceito,
// perna meia aceita, ganha sem conferir o dinheiro, sem tradução do "no", tabela divergente. O
// cashout escapou na 1ª bateria (o único teste tinha retorno ≠ stake) e virou o caso
// "cashout = stake". O adaptador tem bateria própria (`tests/test_adaptador_ds.py`).
import { rodarInject, carregarContent, fixture, linha } from "../sandbox.mjs";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

export const casa = "deusorte";

const HOST = "https://deusorte.bet";
const API = "/api/sportsbook/my-bets";
const CONF = /a conferir/;
const FIX = JSON.parse(fixture("deusorte.my-bets.json"));
const UMA = FIX.bets.find((b) => b.id === 768);          // simples, tênis, 400 @ 2,5
const TRIPLA = FIX.bets.find((b) => b.id === 721);       // múltipla de 3

function lista(n) {
  const out = [];
  for (let i = 0; i < n; i++) out.push(Object.assign(JSON.parse(JSON.stringify(UMA)), { id: 9000 + i, reference: "sb_teste" + String(i).padStart(4, "0") }));
  return JSON.stringify({ bets: out });
}

const storage = (kv) => ({ getItem: (k) => (k in kv ? kv[k] : null) });

function casaDublada(pedidos, { status401 = false, cheia = 0, alto = null } = {}) {
  return (url, opts) => {
    const u = new URL(url);
    if (u.pathname !== API) return null;
    const h = (opts && opts.headers) || {};
    pedidos.push({ q: u.search, auth: h.Authorization || h.authorization || "" });
    if (status401) return { __status: 401, corpo: '{"message":"Unauthenticated."}' };
    if (!cheia) return fixture("deusorte.my-bets.json");
    if (!u.searchParams.get("limit")) return lista(Math.min(cheia, 50));
    return alto == null ? lista(cheia) : alto;
  };
}

async function frio(opcoes = {}, { local = { token: "tok-local" }, sessao = {}, tela = null, relogio } = {}) {
  const pedidos = [];
  const { ultima } = await rodarInject({
    inject: "ds_inject.js",
    href: HOST + "/esportes?aba=apostas",
    semRequisicaoInicial: !tela,
    urlInicial: tela ? HOST + "/api/user" : undefined,
    optsInicial: tela ? { method: "GET", headers: { Authorization: tela } } : undefined,
    janelaExtra: { localStorage: storage(local), sessionStorage: storage(sessao) },
    pedido: "__sharpenupDSReq",
    responder: casaDublada(pedidos, opcoes),
    relogio,
    ms: 900,
  });
  return { ultima, pedidos };
}

export async function rodar() {
  const falhas = [];
  let testes = 0;

  // ── 1. busca a frio com o token do localStorage ──
  const { ultima, pedidos } = await frio();
  testes++;
  if (!ultima) return { falhas: ["o inject não emitiu nenhuma mensagem"], testes };
  if (!ultima.hook) falhas.push("o inject não emitiu `hook:true` (autodiagnóstico cego)");
  if (!ultima.fim) falhas.push("não sinalizou `fim` — o robô ficaria esperando o teto");
  if (ultima.semLogin) falhas.push("token no localStorage e mesmo assim `semLogin`");
  if (ultima.cheio) falhas.push("9 apostas e o inject disse `cheio`");
  const bilhetes = ultima.bilhetes || [];
  if (bilhetes.length !== 9) falhas.push(`esperava 9 bilhetes, vieram ${bilhetes.length}`);
  if (JSON.stringify(pedidos) !== JSON.stringify([{ q: "", auth: "Bearer tok-local" }]))
    falhas.push(`pedidos da busca: ${JSON.stringify(pedidos)} (esperado um, sem parâmetro, Bearer tok-local)`);
  if ((ultima.cru || []).length !== 9 || !((ultima.cru || [])[0] || {}).cru || !ultima.cru[0].cru.selections)
    falhas.push("cru sem o bilhete VERBATIM (selections ausente)");
  if (!(ultima.cru || []).some((c) => c.codigo === "sb_4gjayra47j3wgp80mr8c")) falhas.push("cru sem o código `reference`");

  // ── 2. o header da TELA vence o storage ──
  {
    testes++;
    const { pedidos: p2 } = await frio({}, { tela: "Bearer tok-tela" });
    if (p2.length !== 1 || p2[0].auth !== "Bearer tok-tela") falhas.push(`header da tela ignorado: ${JSON.stringify(p2)}`);
  }

  // ── 3. o entrar_como do admin vence o localStorage ──
  {
    testes++;
    const { pedidos: p3 } = await frio({}, { sessao: { token_entrar_como: "tok-admin" } });
    if (p3.length !== 1 || p3[0].auth !== "Bearer tok-admin") falhas.push(`token_entrar_como ignorado: ${JSON.stringify(p3)}`);
  }

  // ── 4. sem token: não pede nada e avisa ──
  {
    testes++;
    const { ultima: u4, pedidos: p4 } = await frio({}, { local: {}, relogio: "turbo" });
    if (!u4 || !u4.semLogin) falhas.push("sem token: o inject não avisou `semLogin`");
    if (!u4 || !u4.fim) falhas.push("sem token: não sinalizou `fim`");
    if (p4.length) falhas.push(`sem token: pediu ${p4.length} vez(es)`);
  }

  // ── 5. sem login ──
  {
    testes++;
    const { ultima: u5, pedidos: p5 } = await frio({ status401: true });
    if (!u5 || !u5.semLogin) falhas.push("401: o inject não avisou `semLogin`");
    if (!u5 || !u5.fim) falhas.push("401: não sinalizou `fim`");
    if (p5.length !== 1) falhas.push(`401: insistiu (${p5.length} pedidos)`);
  }

  // ── 6. lista cheia ──
  {
    testes++;
    const { ultima: u6, pedidos: p6 } = await frio({ cheia: 73 });
    const n6 = ((u6 && u6.bilhetes) || []).length;
    if (n6 !== 73) falhas.push(`cheia: esperava 73 pelo pedido alto, vieram ${n6}`);
    if (JSON.stringify(p6.map((p) => p.q)) !== JSON.stringify(["", "?limit=1000&per_page=1000"])) falhas.push(`cheia: pedidos ${JSON.stringify(p6)}`);
    if (p6.some((p) => p.auth !== "Bearer tok-local")) falhas.push("cheia: o pedido alto foi sem o Bearer");
    if (u6 && u6.cheio) falhas.push("cheia: o pedido alto trouxe tudo e mesmo assim `cheio`");

    testes++;
    const { ultima: u7 } = await frio({ cheia: 73, alto: lista(50) });
    if (((u7 && u7.bilhetes) || []).length !== 50 || !(u7 && u7.cheio)) falhas.push("casa ignorou o pedido alto: não manteve os 50 com `cheio`");

    testes++;
    const { ultima: u8 } = await frio({ cheia: 73, alto: { __status: 422, corpo: "{}" } });
    if (((u8 && u8.bilhetes) || []).length !== 50 || !(u8 && u8.cheio)) falhas.push("pedido alto RECUSADO (422): não manteve os 50 com `cheio`");
  }

  // ── 7. formatador ──
  const ct = carregarContent();
  const fmt = ct.pegar("formatTicketDS");
  const b = bilhetes.find((x) => x.id === "sb_4gjayra47j3wgp80mr8c") || {};
  {
    testes++;
    const txt = fmt(b);
    if (!txt.startsWith("[Código: sb_4gjayra47j3wgp80mr8c]")) falhas.push(`marcador [Código:] ausente/errado:\n${txt}`);
    if (linha(txt, "Data (evento mais recente):") !== "10/12/2026 15:00:00") falhas.push(`data do evento "${linha(txt, "Data (evento mais recente):")}"`);
    if (linha(txt, "Data (colocação):") !== "10/12/2026 14:20:30") falhas.push(`colocação "${linha(txt, "Data (colocação):")}"`);
    if (linha(txt, "Stake:") !== "400,00") falhas.push(`stake "${linha(txt, "Stake:")}"`);
    if (linha(txt, "Odd:") !== "2,5") falhas.push(`odd "${linha(txt, "Odd:")}"`);
    if (!/^em aberto \(aguardando resultado/.test(linha(txt, "Status:"))) falhas.push(`status "${linha(txt, "Status:")}"`);
    if (linha(txt, "Retorno potencial:") !== "R$ 1000,00") falhas.push(`potencial "${linha(txt, "Retorno potencial:")}"`);
    if (linha(txt, "Tipo:") !== "Simples") falhas.push(`tipo "${linha(txt, "Tipo:")}"`);
    if (!linha(txt, "Status (API):").includes("id interno 768")) falhas.push("falta o id interno no bloco");
    for (const p of ["- Fora Vence Sem Perder Set: Não [perna em aberto]",
                     "    Jogo: Carel Aubriel Ngounoue x Noah Zamora · mandante Carel Aubriel Ngounoue · visitante Noah Zamora · Liga: M15 San Diego",
                     "    Código da casa: mercado tn_ssa · seleção no"]) {
      if (!txt.includes(p)) falhas.push(`seleção mal escrita (falta "${p}"):\n${txt}`);
    }
  }
  {
    testes++;
    const tri = bilhetes.find((x) => x.id === TRIPLA.reference);
    const txt = tri ? fmt(tri) : "";
    if (linha(txt, "Tipo:") !== "Múltipla (3 seleções)") falhas.push(`tripla: tipo "${linha(txt, "Tipo:")}"`);
    const max = Math.max(...TRIPLA.selections.map((s) => Date.parse(s.commence)));
    const esperado = new Intl.DateTimeFormat("pt-BR", { timeZone: "America/Sao_Paulo", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" }).format(new Date(max)).replace(",", "");
    if (linha(txt, "Data (evento mais recente):") !== esperado) falhas.push(`tripla: data "${linha(txt, "Data (evento mais recente):")}" (esperado ${esperado}, o início mais tarde)`);
    if ((txt.match(/    Odd da seleção: /g) || []).length !== 3) falhas.push("tripla: falta a odd de cada seleção");
    // `set_total` "2": a seleção não genérica sobe CRUA, com o código.
    const dupla = bilhetes.find((x) => x.numero === "728");
    if (!dupla || !fmt(dupla).includes("- Total de Sets: seleção \"2\" [perna em aberto]")) falhas.push(`seleção não genérica não subiu crua:\n${dupla ? fmt(dupla) : "(sem a 728)"}`);
  }

  // ── 8. liquidada pelo dinheiro; o que não tem amostra sobe "a conferir" ──
  {
    const varia = (mud, pernas) => {
      const c = Object.assign(JSON.parse(JSON.stringify(b)), mud);
      if (pernas) c.sels = c.sels.map((s, i) => Object.assign(s, pernas[i] || {}));
      return fmt(c);
    };
    const casos = [
      ["ganha", { status: "won", retorno: 1000 }, [{ status: "won" }], /^Ganhou → W \(retorno R\$ 1000,00\)$/],
      ["perdida", { status: "lost", retorno: 0 }, [{ status: "lost" }], /^Perdeu → L$/],
      ["perdida com payout nulo", { status: "lost", retorno: null }, [{ status: "lost" }], /^Perdeu → L$/],
      ["perdida sem perna perdida", { status: "lost", retorno: 0 }, [{ status: "pending" }], CONF],
      ["retorno parcial", { status: "lost", retorno: 120 }, [{ status: "lost" }], CONF],
      ["anulada", { status: "void", retorno: 400 }, [{ status: "void" }], /→ V$/],
      ["reembolsada", { status: "refunded", retorno: 400 }, null, /→ V$/],
      ["ganha que não fecha", { status: "won", retorno: 990 }, [{ status: "won" }], CONF],
      ["cashout", { status: "cashout", retorno: 360 }, null, CONF],
      // Cashout de valor igual à stake: sem amostra, não vira V pela rede (a mutação que tirava o
      // cashout da lista "sem amostra" escapou na 1ª bateria e virou este caso).
      ["cashout = stake", { status: "cashout", retorno: 400 }, null, CONF],
      ["builder", { status: "won", retorno: 1000, modo: "builder" }, [{ status: "won" }], CONF],
      ["perna meia", { status: "won", retorno: 1000 }, [{ status: "won", parcial: "half_won" }], CONF],
      ["pagamento antecipado", { status: "won", retorno: 1000 }, [{ status: "won", antecipado: 2 }], CONF],
      ["super odd", { status: "won", retorno: 1000 }, [{ status: "won", superOdd: true }], CONF],
    ];
    for (const [rot, mud, pernas, rx] of casos) {
      testes++;
      const st = linha(varia(mud, pernas), "Status:");
      if (!rx.test(st)) falhas.push(`${rot}: status "${st}"`);
    }
    testes++;
    const g = varia({ status: "won", retorno: 1000 }, [{ status: "won" }]);
    if (linha(g, "Retorno potencial:")) falhas.push("\"Retorno potencial\" num bilhete liquidado");
    if (!g.includes("[perna ganha]")) falhas.push(`ganha: perna mal escrita:\n${g}`);
  }

  // ── 9. a tabela do content é a do adaptador ──
  {
    testes++;
    const raiz = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "..");
    const json = JSON.parse(readFileSync(path.join(raiz, "app", "adaptadores", "ds_mercados.json"), "utf8")).mercados;
    const doContent = ct.pegar("_MERCADOS_DS");
    if (JSON.stringify(Object.entries(doContent).sort()) !== JSON.stringify(Object.entries(json).sort()))
      falhas.push("`_MERCADOS_DS` (content.js) diverge de app/adaptadores/ds_mercados.json");
  }

  return { falhas, testes };
}
