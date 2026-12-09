// Mundo MAIN (na Chute da Sorte, `br-chutedasorte.com`, e no espelho Superscore, `superscore.pro`,
// s474, ensino #3: mesma API, nenhuma chave nova). BUSCA a lista de apostas só com o
// cookie e repassa ao content script. Plataforma PRÓPRIA (s473). A 2ª casa que chegou pelo
// ENSINO: o Gabriel gravou a página com o New Bookies [Sharpenup] em 04/12/2026 (pacote #2),
// e tudo abaixo foi MEDIDO nessa gravação (conta dele, logado):
//
//   GET /api/my-slips?filtro=todos                      (1ª página, 10 bilhetes)
//   GET /api/my-slips?filtro=todos&antes=<next>         (as seguintes)
//   → { next: <id do último> | null, items: [ {id, code, kind, result, status, stake, payout,
//        payoutPotential, pricePre, priceFinal, createdAt, settledAt, turbo, freeBet,
//        bonusStake, cashoutValue, closedReason, groups:[{home, away, sport, startsAt, live,
//        result, boost, legs:[{market, label, result, pricePre, priceFinal, earlyPayout}]}]} ] }
//
// A tela também pede `filtro=abertos|ganhou|perdeu|cashout|cancelado|devolvido`; `todos` traz
// as abertas junto (medido: 2 abertas na 1ª página). A requisição da tela não leva cabeçalho
// nenhum além do cookie, e a API mora no MESMO domínio: por isso a busca é a FRIO, sem esperar a
// tela pedir. A tela pedindo é ouvida também (o hook), e o que ela trouxer entra no lote.
//
// PAGINAÇÃO: cursor. `next` é o `id` do último bilhete da página, e vai em `antes=`. O fim
// AUTORITATIVO é `next: null`. Rede de segurança: teto de páginas, cursor repetido e página sem
// código novo.
//
// O inject NÃO decide nada: normaliza (ISO → epoch) e sobe o `result` cru. Quem traduz é o
// `formatTicketCDS` (pelo dinheiro) e a CASA_CHUTEDASORTE.md.
(function () {
  // ── CRU para o servidor (s409, Projeto Ficha Sharpen) ───────────────────────────────
  // O bilhete da casa, VERBATIM, ao lado do normalizado (campo `cru` da mensagem). Erro aqui
  // nunca sobe: sem cru, a captura de hoje segue igual. `codigo` = o `[Código: …]` do texto.
  const _cruDe = new WeakMap();
  function _marcarCru(b, cru) { try { _cruDe.set(b, cru); } catch (e) {} }
  function _crus(lista) {
    const out = [];
    try {
      for (const b of lista || []) {
        const c = _cruDe.get(b);
        if (!c || !b.id) continue;
        out.push({ codigo: String(b.id), cru: c });
      }
    } catch (e) {}
    return out;
  }

  const CAMINHO = "/api/my-slips";
  const byId = new Map();                      // code → bilhete normalizado
  let respostas = 0;                           // respostas VÁLIDAS do endpoint (autodiagnóstico)
  let loopAtivo = false, fimBusca = false, repetir = false, semLogin = false;
  const LOG = (...a) => { try { console.log("[SharpenUp cds_inject]", ...a); } catch (e) {} };
  LOG("hook instalado em", location.href);

  const of = window.fetch;
  const oo = XMLHttpRequest.prototype.open, os = XMLHttpRequest.prototype.send;

  // Só o MESMO host da aba, e só a lista (o detalhe e o encerrar têm outro caminho).
  function _casa(u) {
    try {
      const x = new URL(String(u), location.href);
      return x.host === new URL(location.href).host && x.pathname === CAMINHO;
    } catch (e) { return false; }
  }

  // ── normalização ─────────────────────────────────────────────────────────────────────
  // Dinheiro e odd vêm como NÚMERO em reais (310, 871.1, 2.81: 310 × 2,81 = 871,10, medido).
  const _n = (v) => {
    if (v == null || v === "" || typeof v === "boolean") return null;
    const x = Number(v);
    return isFinite(x) ? x : null;
  };
  // ISO UTC (`2026-12-04T12:47:30.688Z`) → epoch em segundos.
  const _epoch = (s) => {
    const t = Date.parse(String(s || ""));
    return isFinite(t) ? t / 1000 : null;
  };

  function parsePernas(g) {
    if (!g) return [];
    const jogo = [g.home, g.away].filter(Boolean).join(" x ");
    return (Array.isArray(g.legs) ? g.legs : []).map((l) => ({
      // A perna da simples medida não tem resultado PRÓPRIO quando o grupo tem: sobe o que vier.
      status: String(l.result == null ? (g.result == null ? "" : g.result) : l.result),   // won · lost · null (cru)
      odd: _n(l.priceFinal),
      oddPre: _n(l.pricePre),
      inicio: _epoch(g.startsAt),                // início do evento (UTC)
      jogo: jogo,                                // "Kelantan Red Warrior FC x Negeri Sembilan FC"
      esporte: String(g.sport || ""),            // "soccer" (cru)
      mercado: String(l.market || ""),           // "Resultado Final"
      label: String(l.label || ""),              // "Negeri Sembilan FC"
      aoVivo: !!g.live,
      boost: g.boost != null || g.boostPercent != null,
      antecipado: l.earlyPayout != null,
    }));
  }

  function parseBet(t) {
    if (!t || !t.code) return null;
    const grupos = Array.isArray(t.groups) ? t.groups : [];
    return {
      id: String(t.code),                          // "UPKRKXQQ" — o código de 8 caracteres
      numero: t.id == null ? "" : String(t.id),    // 20518200 — o id interno (vai no `antes=`)
      status: String(t.result == null ? "" : t.result),   // open · won · lost (medidos; cru)
      situacao: String(t.status == null ? "" : t.status), // validated (o único medido)
      tipo: String(t.kind || ""),                  // simples (o único medido)
      stake: _n(t.stake),
      odd: _n(t.priceFinal),
      oddPre: _n(t.pricePre),
      potencial: _n(t.payoutPotential),
      retorno: _n(t.payout),                       // null na aberta, 0 na perdida
      ts: _epoch(t.createdAt),                     // colocação
      liquidacao: _epoch(t.settledAt),
      turbo: t.turbo != null,
      freebet: t.freeBet != null && t.freeBet !== false,
      stakeBonus: _n(t.bonusStake),
      cashout: _n(t.cashoutValue),
      encerrada: t.closedReason == null ? "" : String(t.closedReason),
      politicaOdd: String(t.oddsPolicy || ""),
      sels: grupos.flatMap(parsePernas),
    };
  }

  // Heartbeat: SEMPRE hook:true + respostas, mesmo com 0 bilhetes.
  function enviar() {
    try {
      const lista = Array.from(byId.values());
      window.postMessage({
        __sharpenupCDSData: true, hook: true,
        bilhetes: lista, respostas: respostas, fim: fimBusca, semLogin: semLogin,
        cru: _crus(lista),
      }, "*");
    } catch (e) {}
  }

  // A versão LIQUIDADA vence a aberta (o dinheiro só é final depois de liquidado).
  const _aberta = (b) => b.status === "open";
  function guardar(b) {
    const ex = byId.get(b.id);
    if (!ex || _aberta(ex) || !_aberta(b)) byId.set(b.id, b);
  }

  // Processa uma resposta; devolve {n, novos, next} para o replay, ou null.
  function forward(url, text) {
    if (!_casa(url) || typeof text !== "string") return null;
    let j;
    try { j = JSON.parse(text); } catch (e) { return null; }
    if (!j || typeof j !== "object" || !Array.isArray(j.items)) return null;   // erro / login
    respostas++;
    let novos = 0;
    for (const raw of j.items) {
      const b = parseBet(raw);
      if (!b) continue;
      if (!byId.has(b.id)) novos++;
      _marcarCru(b, raw);
      guardar(b);
    }
    LOG("bilhetes na resposta:", j.items.length, "· total:", byId.size, "· next", j.next);
    enviar();
    return { n: j.items.length, novos: novos, next: j.next == null ? null : String(j.next) };
  }

  // ── busca ────────────────────────────────────────────────────────────────────────────
  function urlPagina(antes) {
    try {
      const u = new URL(CAMINHO, location.href);
      u.searchParams.set("filtro", "todos");
      if (antes) u.searchParams.set("antes", antes);
      return u.href;
    } catch (e) { return null; }
  }

  // GET pelo `fetch` ORIGINAL (não passa pelo gancho, que processaria duas vezes).
  async function pedirPagina(url) {
    try {
      const r = await of.call(window, url, {
        method: "GET", credentials: "include", headers: { Accept: "application/json" },
      });
      return { ok: !!r.ok, status: r.status, text: await r.text() };
    } catch (e) { return { ok: false, status: 0, text: "" }; }
  }

  const TETO_PAGINAS = 300;

  async function varrer() {
    let antes = null;
    const vistos = new Set();
    for (let pg = 1; pg <= TETO_PAGINAS; pg++) {
      const url = urlPagina(antes);
      if (!url) return;
      const r = await pedirPagina(url);
      if (r.status === 401 || r.status === 403) { semLogin = true; LOG("sem login · HTTP", r.status); return; }
      if (!r.ok) { LOG("busca parou · HTTP", r.status, "· página", pg); return; }
      const res = forward(url, r.text);
      if (!res) { semLogin = pg === 1; return; }                  // sessão caiu / formato mudou
      if (res.next == null) return;                               // fim AUTORITATIVO
      if (vistos.has(res.next)) return;                           // cursor repetido
      if (!res.n || !res.novos) return;                           // anti-loop: nada novo
      vistos.add(res.next);
      antes = res.next;
    }
    LOG("teto de páginas atingido");
  }

  async function arrancar() {
    if (loopAtivo) return;
    loopAtivo = true;
    semLogin = false;
    try {
      await varrer();
    } finally {
      loopAtivo = false;
      fimBusca = true;
      enviar();
      if (repetir) { repetir = false; fimBusca = false; byId.clear(); arrancar(); }
    }
  }

  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (!d || !d.__sharpenupCDSReq) return;
    // Pedido novo é rodada NOVA (lição da s393, DEX Sport): o acumulado velho não é reenviado,
    // porque o content formata cada bilhete na 1ª vez que o vê. Pedido com a busca em curso
    // fica marcado e roda ao fim.
    if (loopAtivo) { repetir = true; return; }
    fimBusca = false;
    byId.clear();
    enviar();
    arrancar();
  });

  // ── fetch: a página pedindo a lista (ao abrir "Minhas apostas" ou trocar de filtro) ──
  if (of && !of.__suCDSW) {
    const w = function (...a) {
      const req = a[0], opts = a[1] || {};
      const url = (req && req.url) || req;
      const metodo = String(opts.method || (req && req.method) || "GET").toUpperCase();
      return of.apply(this, a).then((r) => {
        try {
          if (metodo === "GET" && _casa(url)) {
            r.clone().text().then((t) => forward(url, t), (e) => LOG("clone falhou", String(e)));
          }
        } catch (e) {}
        return r;
      });
    };
    w.__suCDSW = true;
    window.fetch = w;
  }

  // ── XMLHttpRequest (rede de segurança: a gravação viu fetch) ──
  if (!os.__suCDSW) {
    XMLHttpRequest.prototype.open = function (m, u) { this.__suCDSU = u; this.__suCDSM = m; return oo.apply(this, arguments); };
    const s = function () {
      try {
        if (String(this.__suCDSM || "GET").toUpperCase() === "GET" && _casa(this.__suCDSU)) {
          this.addEventListener("load", () => { try { forward(this.__suCDSU, this.responseText); } catch (e) {} });
        }
      } catch (e) {}
      return os.apply(this, arguments);
    };
    s.__suCDSW = true;
    XMLHttpRequest.prototype.send = s;
  }
})();
