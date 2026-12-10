// Mundo MAIN (na DeuSorte, `deusorte.bet`). BUSCA a lista de apostas com o token da sessão e
// repassa ao content script. Plataforma PRÓPRIA (Nuxt, multi-tenant: os assets moram em
// `imagekit.io/…/tenants/deusorte_bet_db/`). A 4ª plataforma nova que chegou pelo ENSINO: o Gabriel
// gravou a página com o New Bookies [Sharpenup] em 10/12/2026 (pacote #6). O que está abaixo foi
// MEDIDO na gravação (9 apostas, todas em aberto) e no JS público do site (`/_nuxt/BK3BCEVF.js`):
//
//   GET /api/sportsbook/my-bets                 ← a lista INTEIRA (todos os status)
//   GET /api/sportsbook/my-bets?status=pending&cashout=1   ← o que a tela repete para as abertas
//   header Authorization: Bearer <token>        ← SEM ele a casa não reconhece ninguém
//   → { bets: [ {id (768), reference ("sb_4gjayra47j3wgp80mr8c", o "ID da aposta" do card),
//        mode ("single" | "multi" | "builder"), stake, total_odds, potential_return,
//        payout (o que pagou; null na aberta), status (pending · won · lost · void · cashout ·
//        refunded, o de-para `Xl` da tela), placed_at, settled_at (ISO -03:00),
//        cashout {value, available, reason},
//        selections: [{match, home, away, league, sport, market ("tn_ssa", código), selection
//          ("no", "2", "home"…, código), line, odds, commence (o INÍCIO do evento), live,
//          result (pending · won · lost · void), parcial (half_won · half_lost), pa (pagamento
//          antecipado: 2 = pago), super (boost), ev_status, placar_final, ext}] } ] }
//
// O TOKEN: a tela o lê de `sessionStorage.token_entrar_como` (modo "entrar como", do admin) ou de
// `localStorage.token`, e manda `Authorization: Bearer <token>` em toda chamada. O inject aprende o
// header da própria chamada da tela e, a frio, monta o mesmo a partir do storage. Sem token
// nenhum ele NÃO pede nada e avisa `semLogin`.
//
// PAGINAÇÃO: NÃO HÁ parâmetro conhecido. A tela pede a lista sem parâmetro e trata 50 itens como
// lista cortada (`e.length>=50 ? Math.min(...ids)`, no bundle): a casa devolve no máximo as 50 mais
// recentes. Se voltarem 50, o inject tenta UMA vez `?limit=1000&per_page=1000` (nomes não medidos)
// e fica com a resposta MAIOR; se a casa ignorar, a lista é a dos 50 e a mensagem leva `cheio`.
//
// O inject NÃO decide nada: normaliza (ISO → epoch) e sobe status, resultado e códigos crus. Quem
// traduz é o `formatTicketDS` (pelo dinheiro) e a CASA_DEUSORTE.md.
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

  const CAMINHO = "/api/sportsbook/my-bets";
  const TELA = 50;                             // o corte que a tela reconhece (medido no bundle)
  const byId = new Map();                      // reference → bilhete normalizado
  let respostas = 0;                           // respostas VÁLIDAS do endpoint (autodiagnóstico)
  let authTela = "";                           // o Authorization que a TELA mandou (preferido)
  let loopAtivo = false, fimBusca = false, repetir = false, semLogin = false, cheio = false;
  const LOG = (...a) => { try { console.log("[SharpenUp ds_inject]", ...a); } catch (e) {} };

  const of = window.fetch;
  const oo = XMLHttpRequest.prototype.open, os = XMLHttpRequest.prototype.send;
  const osh = XMLHttpRequest.prototype.setRequestHeader;

  function _url(u) {
    try { return new URL(String(u), location.href); } catch (e) { return null; }
  }
  const _mesmoHost = (x) => { try { return !!x && x.host === new URL(location.href).host; } catch (e) { return false; } };
  function _lista(u) {
    const x = _url(u);
    return _mesmoHost(x) && x.pathname === CAMINHO;
  }
  // Só chamada à API da PRÓPRIA casa ensina o header (nunca terceiros na mesma aba).
  function _daApi(u) {
    const x = _url(u);
    return _mesmoHost(x) && x.pathname.indexOf("/api/") === 0;
  }

  // O header vem como objeto, `Headers` ou lista de pares.
  function _authDe(h) {
    try {
      if (!h) return "";
      if (typeof h.get === "function") return String(h.get("authorization") || "");
      if (Array.isArray(h)) {
        for (const p of h) if (p && String(p[0]).toLowerCase() === "authorization") return String(p[1] || "");
        return "";
      }
      for (const k in h) if (String(k).toLowerCase() === "authorization") return String(h[k] || "");
    } catch (e) {}
    return "";
  }
  function aprender(url, headers) {
    if (!_daApi(url)) return;
    const a = _authDe(headers);
    if (/^Bearer\s+\S/i.test(a) && a !== authTela) { authTela = a; LOG("Authorization aprendido da tela"); }
  }

  // A frio: o mesmo token que a tela usaria (`token_entrar_como` vence, como no bundle).
  function _ler(st, k) {
    try {
      let v = st && st.getItem(k);
      if (!v) return "";
      v = String(v).trim();
      if (v.charAt(0) === "\"") { try { v = String(JSON.parse(v)); } catch (e) {} }
      return v;
    } catch (e) { return ""; }
  }
  function authorization() {
    if (authTela) return authTela;
    const t = _ler(window.sessionStorage, "token_entrar_como") || _ler(window.localStorage, "token");
    return t ? "Bearer " + t : "";
  }

  // ── normalização ─────────────────────────────────────────────────────────────────────
  // Dinheiro e odd vêm como NÚMERO, em reais (400, 2.5 → potential_return 1000, medido nas 9).
  const _n = (v) => {
    if (v == null || v === "" || typeof v === "boolean") return null;
    const x = Number(v);
    return isFinite(x) ? x : null;
  };
  // ISO com fuso (`2026-12-10T14:20:30-03:00`) → epoch em segundos.
  const _epoch = (s) => {
    const t = Date.parse(String(s || ""));
    return isFinite(t) ? t / 1000 : null;
  };
  const _s = (v) => (v == null ? "" : String(v));

  function parseSel(s) {
    s = s || {};
    return {
      status: _s(s.result),                      // pending · won · lost · void (cru)
      parcial: _s(s.parcial),                    // half_won · half_lost (cru)
      antecipado: s.pa == null ? 0 : Number(s.pa) || 0,   // 2 = pago antecipado, 1 = elegível
      odd: _n(s.odds),
      jogo: _s(s.match),                         // "Carel Aubriel Ngounoue x Noah Zamora"
      casa: _s(s.home),
      fora: _s(s.away),
      liga: _s(s.league),
      esporte: _s(s.sport),                      // "tennis" (código da casa)
      mercado: _s(s.market),                     // "tn_ssa" (código; o nome sai da tabela)
      selecao: _s(s.selection),                  // "no" (código)
      linha: s.line == null ? "" : String(s.line),
      inicio: _epoch(s.commence),                // o INÍCIO do evento
      aoVivo: !!s.live,
      superOdd: !!(s.super && typeof s.super === "object"),
      placar: _s(s.placar_final),
      evStatus: _s(s.ev_status),
    };
  }

  function parseBet(t) {
    if (!t || !t.reference) return null;
    const co = (t.cashout && typeof t.cashout === "object") ? t.cashout : {};
    return {
      id: String(t.reference),                   // "sb_…" — o "ID da aposta" do card
      numero: t.id == null ? "" : String(t.id),  // 768 — interno
      modo: _s(t.mode),                          // single · multi · builder (cru)
      status: _s(t.status),                      // pending · won · lost · void · cashout · refunded
      stake: _n(t.stake),
      odd: _n(t.total_odds),
      potencial: _n(t.potential_return),         // o da colocação
      retorno: _n(t.payout),                     // o que pagou (null na aberta)
      cashoutOferta: _n(co.value),               // oferta de cashout da ABERTA (não é dinheiro)
      ts: _epoch(t.placed_at),                   // colocação
      liquidada: _epoch(t.settled_at),
      sels: (Array.isArray(t.selections) ? t.selections : []).map(parseSel),
    };
  }

  // Heartbeat: SEMPRE hook:true + respostas, mesmo com 0 bilhetes.
  function enviar() {
    try {
      const lista = Array.from(byId.values());
      window.postMessage({
        __sharpenupDSData: true, hook: true,
        bilhetes: lista, respostas: respostas, fim: fimBusca, semLogin: semLogin, cheio: cheio,
        cru: _crus(lista),
      }, "*");
    } catch (e) {}
  }

  // A versão LIQUIDADA vence a aberta (o dinheiro só é final depois de liquidado).
  const _aberta = (b) => b.status === "pending";
  function guardar(b) {
    const ex = byId.get(b.id);
    if (!ex || _aberta(ex) || !_aberta(b)) byId.set(b.id, b);
  }

  // Processa uma resposta; devolve {n} para a busca, ou null.
  function forward(url, text) {
    if (!_lista(url) || typeof text !== "string") return null;
    let j;
    try { j = JSON.parse(text); } catch (e) { return null; }
    if (!j || typeof j !== "object" || !Array.isArray(j.bets)) return null;      // erro / login
    respostas++;
    for (const raw of j.bets) {
      const b = parseBet(raw);
      if (!b) continue;
      _marcarCru(b, raw);
      guardar(b);
    }
    LOG("bilhetes na resposta:", j.bets.length, "· total:", byId.size);
    enviar();
    return { n: j.bets.length };
  }

  // ── busca ────────────────────────────────────────────────────────────────────────────
  function urlLista(alto) {
    try {
      const u = new URL(CAMINHO, location.href);
      if (alto) { u.searchParams.set("limit", "1000"); u.searchParams.set("per_page", "1000"); }
      return u.href;
    } catch (e) { return null; }
  }

  // GET pelo `fetch` ORIGINAL (não passa pelo gancho, que processaria duas vezes).
  async function pedir(url, auth) {
    try {
      const r = await of.call(window, url, {
        method: "GET", credentials: "include",
        headers: { Accept: "application/json", Authorization: auth },
      });
      return { ok: !!r.ok, status: r.status, text: await r.text() };
    } catch (e) { return { ok: false, status: 0, text: "" }; }
  }

  async function varrer() {
    const auth = authorization();
    if (!auth) { semLogin = true; LOG("sem token: faça login"); return; }

    const r = await pedir(urlLista(false), auth);
    if (r.status === 401 || r.status === 403) { semLogin = true; LOG("sem login · HTTP", r.status); return; }
    if (!r.ok) { LOG("busca parou · HTTP", r.status); return; }
    const res = forward(urlLista(false), r.text);
    if (!res) { semLogin = true; return; }                       // sessão caiu / formato mudou
    if (res.n < TELA) return;                                    // menos que o corte: é tudo

    // CHEIA: pode haver mais. Resposta inválida, menor ou erro não apaga nada.
    const r2 = await pedir(urlLista(true), auth);
    const res2 = r2.ok ? forward(urlLista(true), r2.text) : null;
    if (!res2 || res2.n <= res.n) { cheio = true; LOG("o pedido alto não trouxe mais · HTTP", r2.status); }
  }

  async function arrancar() {
    if (loopAtivo) return;
    loopAtivo = true;
    semLogin = false;
    cheio = false;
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
    if (!d || !d.__sharpenupDSReq) return;
    // Pedido novo é rodada NOVA (lição da s393, DEX Sport): o acumulado velho não é reenviado,
    // porque o content formata cada bilhete na 1ª vez que o vê. Pedido com a busca em curso
    // fica marcado e roda ao fim.
    if (loopAtivo) { repetir = true; return; }
    fimBusca = false;
    byId.clear();
    enviar();
    arrancar();
  });
  LOG("hook instalado em", location.href);

  // ── fetch: a página chamando a API (aprende o header; a lista entra no lote) ──
  if (of && !of.__suDSW) {
    const w = function (...a) {
      const req = a[0], opts = a[1] || {};
      const url = (req && req.url) || req;
      const metodo = String(opts.method || (req && req.method) || "GET").toUpperCase();
      try { aprender(url, opts.headers || (req && req.headers)); } catch (e) {}
      return of.apply(this, a).then((r) => {
        try {
          if (metodo === "GET" && _lista(url)) {
            r.clone().text().then((t) => forward(url, t), (e) => LOG("clone falhou", String(e)));
          }
        } catch (e) {}
        return r;
      });
    };
    w.__suDSW = true;
    window.fetch = w;
  }

  // ── XMLHttpRequest (rede de segurança: a gravação viu fetch) ──
  if (!os.__suDSW) {
    XMLHttpRequest.prototype.open = function (m, u) {
      this.__suDSU = u; this.__suDSM = m;
      return oo.apply(this, arguments);
    };
    XMLHttpRequest.prototype.setRequestHeader = function (k, v) {
      try { if (String(k).toLowerCase() === "authorization") aprender(this.__suDSU, { authorization: v }); } catch (e) {}
      return osh.apply(this, arguments);
    };
    const s = function () {
      try {
        if (String(this.__suDSM || "GET").toUpperCase() === "GET" && _lista(this.__suDSU)) {
          this.addEventListener("load", () => { try { forward(this.__suDSU, this.responseText); } catch (e) {} });
        }
      } catch (e) {}
      return os.apply(this, arguments);
    };
    s.__suDSW = true;
    XMLHttpRequest.prototype.send = s;
  }
})();
