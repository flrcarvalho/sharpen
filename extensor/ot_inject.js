// Mundo MAIN (casas Solutiplay: Oddsturbo `oddsturbo.com` e, desde a s481, os espelhos Craque VIP
// `craque.vip` e Acerta Gol `acertagol.vip`, onde o caminho real `/api/conta/apostas` foi VISTO
// na gravação de ensino #10/#11; e a Jogano `jogano.net`, s484, #12): ESCUTA a lista de apostas que a própria página
// pede, aprende a URL e repagina, repassando ao content script. Plataforma PRÓPRIA (s473,
// recon de 02/12/2026 por um usuário com conta, Copy response do DevTools; nós NÃO temos conta):
//
//   GET …/apostas?aba=aberto                                   (aba "Em aberto")
//   GET …/apostas?aba=resolvidas&status=resolvidas&page=1      (aba "Resolvidas")
//   → { bilhetes: [ {id, code, slip_type, status, total_stake, total_odds, potential_payout,
//                    actual_payout, placed_at, settled_at, combos, super_odd, freebet,
//                    stake_bonus, pernas:[…]} ], pagina, temMais }
//
// Site Next.js próprio (rodapé "solutiplay", provável white-label), sem Altenar, BetBy,
// BetConstruct nem Kambi. A API mora no MESMO domínio, sob `/api/` (sem login: `/api/esportes`,
// `/api/auth/session`, `/api/conta/giros`).
//
// ⚠ O CAMINHO ANTES DE `apostas` NÃO FOI VISTO (o DevTools mostra só o nome). O provável é
// `/api/conta/apostas`, mas nada aqui o crava: o hook casa QUALQUER URL do mesmo host cujo
// caminho termine em `apostas` com `aba=` na query, e o replay usa o caminho APRENDIDO da
// requisição real. Sem requisição aprendida o inject não pede nada (`semUrl` na mensagem) e o
// robô manda abrir "Minhas apostas". Sem busca a frio por caminho chutado (s473): se a 1ª
// captura real mostrar que a tela NÃO pede a lista (como CopaWin e GiroCerto), reabrir isto.
//
// PAGINAÇÃO: `pagina` + `temMais` (sem total). O fim AUTORITATIVO é `temMais:false`. Rede de
// segurança: teto de páginas, página que volta com outro número e página sem código novo.
//
// O inject NÃO decide nada: normaliza (texto "150.00" → número, ISO → epoch) e sobe o `status`
// cru. Quem traduz é o `formatTicketOT` (pelo dinheiro) e a CASA_ODDSTURBO.md.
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

  // Caminho terminado em `apostas` + `aba=` na query. O detalhe de um bilhete (se existir) tem
  // outro caminho e não casa.
  const RX = /\/apostas\?(?:[^#]*&)?aba=/i;
  const byId = new Map();                      // code → bilhete normalizado
  let respostas = 0;                           // respostas VÁLIDAS do endpoint (autodiagnóstico)
  let loopAtivo = false, fimBusca = false, repetir = false, esperando = false;
  let caminho = null;                          // pathname aprendido da requisição real
  // A TELA dos espelhos (s481, Craque VIP e Acerta Gol) pede a aba aberta como
  // `aba=aberto&status=aberto&page=1`; a da Oddsturbo, em 02/12, só `aba=aberto`. O replay
  // repete a forma que a tela usou: só liga quando a tela mandar `status=aberto`.
  let abertoComStatus = false;
  let cabecalhos = {};                         // os da requisição real (o cookie vai sozinho)
  const LOG = (...a) => { try { console.log("[SharpenUp ot_inject]", ...a); } catch (e) {} };
  LOG("hook instalado em", location.href);

  const of = window.fetch;
  const oo = XMLHttpRequest.prototype.open, os = XMLHttpRequest.prototype.send;
  const osh = XMLHttpRequest.prototype.setRequestHeader;

  // Só o MESMO host da aba: outra origem nunca é a lista da casa.
  function _url(u) {
    try { return new URL(String(u), location.href); } catch (e) { return null; }
  }
  function _casa(u) {
    const x = _url(u);
    return !!x && x.host === new URL(location.href).host && RX.test(x.pathname + x.search);
  }

  // ── normalização ─────────────────────────────────────────────────────────────────────
  // Dinheiro e odd do bilhete vêm como TEXTO com ponto ("150.00", "10.173"); a odd da perna,
  // como número (2.35).
  const _n = (v) => {
    if (v == null || v === "" || typeof v === "boolean") return null;
    const x = Number(v);
    return isFinite(x) ? x : null;
  };
  // ISO com fuso (`2026-12-01T17:09:11.483Z`, `2026-12-01T19:45:00+00:00`) → epoch em segundos.
  const _epoch = (s) => {
    const t = Date.parse(String(s || ""));
    return isFinite(t) ? t / 1000 : null;
  };
  // O esporte só vem como `sportId` numérico (6046 futebol, 48242 basquete, medidos); o caminho
  // do escudo diz o nome (`/api/escudos/football/teams/…`). Os dois sobem crus.
  const _esporteEscudo = (l) => {
    try {
      const src = (l.escudos && ((l.escudos.casa && l.escudos.casa.src) || (l.escudos.fora && l.escudos.fora.src))) || "";
      const m = /\/escudos\/([a-z0-9_-]+)\//i.exec(String(src));
      return m ? m[1] : "";
    } catch (e) { return ""; }
  };

  function parsePerna(l) {
    if (!l) return null;
    return {
      status: String(l.status == null ? "" : l.status),  // pending · won · lost · half_won · refunded … (cru)
      odd: _n(l.odd),                                     // odd da seleção na colocação
      inicio: _epoch(l.inicio),                           // início do evento (UTC)
      jogo: String(l.jogo || ""),                         // "Antequera x Levante"
      liga: String(l.liga || ""),
      sportId: l.sportId == null ? "" : String(l.sportId),
      esporte: _esporteEscudo(l),                         // "football", "basketball" (cru)
      mercado: String(l.mercado || ""),                   // "Handicap Asiático"
      label: String(l.opcao || ""),                       // "Antequera 0.0,+0.5"
      placar: l.placar == null ? "" : String(l.placar),
      antecipado: !!l.pagamentoAntecipado,                // "pagamento antecipado" (sem amostra)
      resolvidoPor: l.resolvidoPor == null ? "" : String(l.resolvidoPor),
    };
  }

  function parseBet(t) {
    if (!t || !t.code) return null;
    return {
      id: String(t.code),                          // "JLV7SD36" — o código de 8 caracteres
      uuid: String(t.id || ""),
      status: String(t.status == null ? "" : t.status),  // pending · won · lost (medidos; cru)
      tipo: String(t.slip_type || ""),             // multiple (o único medido)
      stake: _n(t.total_stake),
      odd: _n(t.total_odds),                       // ⚠ 3 casas: o produto ARREDONDADO das pernas
      potencial: _n(t.potential_payout),           // ⚠ não muda com perna meia/devolvida
      retorno: _n(t.actual_payout),                // null na aberta, 0 na perdida
      ts: _epoch(t.placed_at),                     // colocação
      liquidacao: _epoch(t.settled_at),
      aoVivo: !!t.ao_vivo,
      sistema: t.combos != null,                   // `combos` preenchido = sistema (sem amostra)
      superOdd: !!t.super_odd || t.boost_id != null || t.super_odd_id != null,
      oddNormal: _n(t.odd_normal),
      freebet: !!t.freebet,
      stakeBonus: _n(t.stake_bonus),
      sels: (Array.isArray(t.pernas) ? t.pernas : []).map(parsePerna).filter(Boolean),
    };
  }

  // Heartbeat: SEMPRE hook:true + respostas, mesmo com 0 bilhetes.
  function enviar() {
    try {
      const lista = Array.from(byId.values());
      window.postMessage({
        __sharpenupOTData: true, hook: true,
        bilhetes: lista, respostas: respostas, fim: fimBusca, semUrl: !caminho,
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

  function aprender(u, hdrs) {
    const x = _url(u);
    if (!x) return;
    if (!caminho) LOG("lista aprendida em", x.pathname);
    caminho = x.pathname;
    if (hdrs !== null && x.searchParams.get("aba") === "aberto" && x.searchParams.get("status") === "aberto") {
      abertoComStatus = true;                   // requisição da TELA (o replay passa hdrs null)
    }
    if (hdrs && typeof hdrs === "object") {
      const h = {};
      for (const k of Object.keys(hdrs)) {
        const l = k.toLowerCase();
        if (l === "content-length" || l === "cookie" || l === "host") continue;
        h[k] = String(hdrs[k]);
      }
      cabecalhos = h;
    }
  }

  // Processa uma resposta; devolve {n, novos, pagina, temMais} para o replay, ou null.
  function forward(url, text, hdrs) {
    if (!_casa(url) || typeof text !== "string") return null;
    let j;
    try { j = JSON.parse(text); } catch (e) { return null; }
    if (!j || typeof j !== "object" || !Array.isArray(j.bilhetes)) return null;   // erro / login
    respostas++;
    aprender(url, hdrs);
    let novos = 0;
    for (const raw of j.bilhetes) {
      const b = parseBet(raw);
      if (!b) continue;
      if (!byId.has(b.id)) novos++;
      _marcarCru(b, raw);
      guardar(b);
    }
    LOG("bilhetes na resposta:", j.bilhetes.length, "· total:", byId.size, "· página", j.pagina, "· temMais", j.temMais);
    enviar();
    if (esperando && !loopAtivo) { esperando = false; arrancar(); }
    return { n: j.bilhetes.length, novos: novos, pagina: Number(j.pagina), temMais: j.temMais === true };
  }

  // ── replay ───────────────────────────────────────────────────────────────────────────
  // As duas abas como a tela as pede. Na "Em aberto" a 1ª página vai sem `page` (como a tela).
  function urlPagina(aba, pg) {
    try {
      const u = new URL(caminho, location.href);
      u.searchParams.set("aba", aba);
      if (aba === "resolvidas") u.searchParams.set("status", "resolvidas");
      if (aba === "aberto" && abertoComStatus) u.searchParams.set("status", "aberto");
      if (aba === "resolvidas" || pg > 1 || (aba === "aberto" && abertoComStatus)) u.searchParams.set("page", String(pg));
      return u.href;
    } catch (e) { return null; }
  }

  // GET pelo `fetch` ORIGINAL (não passa pelo gancho, que processaria duas vezes).
  async function pedirPagina(url) {
    try {
      const r = await of.call(window, url, {
        method: "GET", credentials: "include",
        headers: Object.assign({ Accept: "application/json" }, cabecalhos),
      });
      return { ok: !!r.ok, status: r.status, text: await r.text() };
    } catch (e) { return { ok: false, status: 0, text: "" }; }
  }

  const TETO_PAGINAS = 200;

  async function varrerAba(aba) {
    for (let pg = 1; pg <= TETO_PAGINAS; pg++) {
      const url = urlPagina(aba, pg);
      if (!url) return;
      const r = await pedirPagina(url);
      if (!r.ok) { LOG("replay parou · HTTP", r.status, "·", aba, "página", pg); return; }
      const res = forward(url, r.text, null);
      if (!res) return;                                           // sessão caiu / formato mudou
      if (!res.temMais) return;                                   // fim AUTORITATIVO
      if (isFinite(res.pagina) && res.pagina !== pg) return;      // a casa devolveu OUTRA página
      if (!res.n || !res.novos) return;                           // anti-loop: nada novo
    }
    LOG("teto de páginas atingido ·", aba);
  }

  async function arrancar() {
    if (loopAtivo) return;
    if (!caminho) { esperando = true; enviar(); return; }       // espera a página pedir a lista
    loopAtivo = true;
    try {
      await varrerAba("aberto");
      await varrerAba("resolvidas");
    } finally {
      loopAtivo = false;
      fimBusca = true;
      enviar();
      if (repetir) { repetir = false; fimBusca = false; byId.clear(); arrancar(); }
    }
  }

  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (!d || !d.__sharpenupOTReq) return;
    // Pedido novo é rodada NOVA (lição da s393, DEX Sport): o acumulado velho não é reenviado,
    // porque o content formata cada bilhete na 1ª vez que o vê. Pedido com a busca em curso
    // fica marcado e roda ao fim.
    if (loopAtivo) { repetir = true; return; }
    fimBusca = false;
    byId.clear();
    enviar();
    arrancar();
  });

  function _hdrsToObj(h) {
    const o = {};
    try {
      if (!h) return o;
      if (typeof h.forEach === "function" && !Array.isArray(h)) { h.forEach((v, k) => { o[k] = v; }); return o; }
      if (Array.isArray(h)) { for (const [k, v] of h) o[k] = v; return o; }
      for (const k of Object.keys(h)) o[k] = h[k];
    } catch (e) {}
    return o;
  }

  // ── fetch: a página pedindo a lista (ao abrir a aba ou trocar de página) ──
  // Só GET: resposta de outro método na mesma URL nunca é lida.
  if (of && !of.__suOTW) {
    const w = function (...a) {
      const req = a[0], opts = a[1] || {};
      const url = (req && req.url) || req;
      const metodo = String(opts.method || (req && req.method) || "GET").toUpperCase();
      return of.apply(this, a).then((r) => {
        try {
          if (metodo === "GET" && _casa(url)) {
            const h = _hdrsToObj(opts.headers || (req && req.headers));
            r.clone().text().then((t) => forward(url, t, h), (e) => LOG("clone falhou", String(e)));
          }
        } catch (e) {}
        return r;
      });
    };
    w.__suOTW = true;
    window.fetch = w;
  }

  // ── XMLHttpRequest (rede de segurança: o recon viu fetch) ──
  if (!os.__suOTW) {
    XMLHttpRequest.prototype.open = function (m, u) { this.__suOTU = u; this.__suOTM = m; this.__suOTH = {}; return oo.apply(this, arguments); };
    if (osh) {
      XMLHttpRequest.prototype.setRequestHeader = function (k, v) {
        try { (this.__suOTH = this.__suOTH || {})[k] = v; } catch (e) {}
        return osh.apply(this, arguments);
      };
    }
    const s = function () {
      try {
        if (String(this.__suOTM || "GET").toUpperCase() === "GET" && _casa(this.__suOTU)) {
          this.addEventListener("load", () => { try { forward(this.__suOTU, this.responseText, this.__suOTH); } catch (e) {} });
        }
      } catch (e) {}
      return os.apply(this, arguments);
    };
    s.__suOTW = true;
    XMLHttpRequest.prototype.send = s;
  }
})();
