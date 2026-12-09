// Mundo MAIN (na Super Beteiros, `superbeteiros.com`). BUSCA a lista de apostas só com o cookie
// e repassa ao content script. Plataforma OddsIQ (`oddsiq.com.br`, que hospeda os logos e serve
// vários sites pelo mesmo caminho, um "portal" por marca). A 3ª casa de plataforma nova que
// chegou pelo ENSINO: o Gabriel gravou a página com o New Bookies [Sharpenup] em 09/12/2026
// (pacote #4). O que está abaixo foi MEDIDO na gravação e no JS público do site
// (`chunks/0qirxk_s5wyi-.js`, schema zod da lista):
//
//   GET /bets/c/_api/<portal>/v2/apostas?limite=50
//   → { apostas: [ {id (UUID), ref ("OQ-RFGR-DE32"), odd, valor, retorno (potencial),
//        pago (o que pagou; nullable), status ("settled" | outro = aberta), resultado ("won" |
//        "void" | outro = perdida), em (ISO, a COLOCAÇÃO), origem ("v1"|"v2"),
//        pernas:[{sel, mercado, evento, odd, jogo, tipo, vivo, pa, sub[], regra, cru, status}],
//        legs: {"v2:<jogo>#<índice>": {outcome, outcome_label, score_ft, ...}} | null,
//        turbo, vale} ] }
//
// O <portal> é o id da marca na OddsIQ (`tUuW9kA9YkC-` na Super Beteiros). Ele está no caminho da
// página (`/bets/c/<portal>/apostas`) e em toda chamada que a tela faz (`/bets/c/_api/<portal>/…`).
// O inject o aprende de um dos dois; sem ele não pede nada (`semUrl` na mensagem).
//
// PAGINAÇÃO: NÃO HÁ. A tela pede `limite=50` uma vez só (`let $=50`) e pagina na própria tela,
// 10 por vez. Não há cursor nem total. O inject pede os 50 da tela; se voltarem 50 (cheio),
// pede de novo com `limite` alto e fica com a resposta MAIOR. Se a casa recusar o limite alto, a
// lista é a dos 50 e a mensagem leva `cheio: true` (pode haver mais, e o autodiagnóstico diz).
//
// ⚠ A perna da aposta LIQUIDADA continua `status: "open"` (medido). O resultado da perna mora em
// `legs["v2:<jogo>#<índice>"].outcome` (won · lost · void · half_won · half_lost, do bundle).
//
// O inject NÃO decide nada: normaliza (ISO → epoch) e sobe status e resultado crus. Quem traduz é
// o `formatTicketOQ` (pelo dinheiro) e a CASA_SUPERBETEIROS.md.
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

  const RX_API = /^\/bets\/c\/_api\/([A-Za-z0-9_-]+)\//;      // chamada da tela
  const RX_PAGINA = /^\/bets\/c\/([A-Za-z0-9_-]+)(?:\/|$)/;    // caminho da página
  const LIMITE_TELA = 50;                      // o que a tela pede (medido no bundle)
  const LIMITE_ALTO = 1000;                    // pedido só quando a lista da tela volta CHEIA
  const byId = new Map();                      // ref → bilhete normalizado
  let respostas = 0;                           // respostas VÁLIDAS do endpoint (autodiagnóstico)
  let portal = null;
  let loopAtivo = false, fimBusca = false, repetir = false, semLogin = false, cheio = false;
  const LOG = (...a) => { try { console.log("[SharpenUp oq_inject]", ...a); } catch (e) {} };

  const of = window.fetch;
  const oo = XMLHttpRequest.prototype.open, os = XMLHttpRequest.prototype.send;

  function _url(u) {
    try { return new URL(String(u), location.href); } catch (e) { return null; }
  }
  const _mesmoHost = (x) => { try { return !!x && x.host === new URL(location.href).host; } catch (e) { return false; } };

  // O portal sai do caminho da página ou de qualquer chamada da tela à API da OddsIQ.
  function aprender(u) {
    if (portal) return;
    const x = _url(u);
    if (!_mesmoHost(x)) return;
    const m = RX_API.exec(x.pathname);
    if (m) { portal = m[1]; LOG("portal aprendido da chamada:", portal); }
  }
  (function daPagina() {
    const x = _url(location.href);
    const m = x && RX_PAGINA.exec(x.pathname);
    if (m && m[1] !== "_api") { portal = m[1]; LOG("portal aprendido da página:", portal); }
  })();
  LOG("hook instalado em", location.href, "· portal", portal);

  // Só a LISTA (o `/encerrar`, o detalhe e o resto têm outro caminho).
  function _lista(u) {
    const x = _url(u);
    if (!_mesmoHost(x)) return false;
    const m = RX_API.exec(x.pathname);
    return !!m && x.pathname === "/bets/c/_api/" + m[1] + "/v2/apostas";
  }

  // ── normalização ─────────────────────────────────────────────────────────────────────
  // Dinheiro e odd vêm como NÚMERO (400, 1932, 4.83: 400 × 4,83 = 1932, medido). A unidade é
  // assumida REAL (a carteira da casa usa o sufixo `_cent` quando é centavo: `sacavel_cent`).
  const _n = (v) => {
    if (v == null || v === "" || typeof v === "boolean") return null;
    const x = Number(v);
    return isFinite(x) ? x : null;
  };
  // ISO com fuso (`2026-12-08T11:30:24.350383+00:00`) → epoch em segundos.
  const _epoch = (s) => {
    const t = Date.parse(String(s || ""));
    return isFinite(t) ? t / 1000 : null;
  };
  const _s = (v) => (v == null ? "" : String(v));

  function parsePernas(t) {
    const legs = (t.legs && typeof t.legs === "object" && !Array.isArray(t.legs)) ? t.legs : {};
    return (Array.isArray(t.pernas) ? t.pernas : []).map((p, i) => {
      p = p || {};
      // A mesma chave que a tela usa (`v2:${jogo??"?"}#${i}`, no bundle).
      const lg = legs["v2:" + (p.jogo == null ? "?" : p.jogo) + "#" + i] || null;
      return {
        status: _s(lg && lg.outcome != null ? lg.outcome : ""),   // won · lost · void · half_* · "" (cru)
        rotulo: _s(lg && lg.outcome_label),        // "GANHOU" (cru)
        statusPerna: _s(p.status),                 // "open" até na liquidada (medido)
        placar: _s(lg && lg.score_ft),
        odd: _n(p.odd),
        jogo: _s(p.evento),                        // "Minnesota Wild x Edmonton Oilers"
        mercado: _s(p.mercado),                    // "Assistências do Jogador (inclui prorrogação)"
        label: _s(p.sel),                          // "Evan Bouchard Menos de 0.5"
        tipo: _s(p.tipo),                          // "simples" · "criar" (criar aposta)
        subs: (Array.isArray(p.sub) ? p.sub : []).map((x) => ({ mercado: _s(x && x.mercado), label: _s(x && x.sel) })),
        aoVivo: !!p.vivo,
        antecipado: !!p.pa,
      };
    });
  }

  function parseBet(t) {
    if (!t || (!t.ref && !t.id)) return null;
    return {
      id: String(t.ref || t.id),                   // "OQ-RFGR-DE32" — o `ref` (o UUID só sem ref)
      numero: t.id == null ? "" : String(t.id),    // UUID interno
      status: _s(t.status),                        // settled · (outro = aberta) — cru
      resultado: _s(t.resultado),                  // won · void · (outro = perdida) — cru
      origem: _s(t.origem),                        // v2 (o único medido)
      stake: _n(t.valor),
      odd: _n(t.odd),
      potencial: _n(t.retorno),                    // o retorno da colocação (1932 na ganha)
      retorno: _n(t.pago),                         // o que pagou (null quando não pagou)
      ts: _epoch(t.em),                            // colocação (a casa não publica o evento)
      turbo: t.turbo != null,
      vale: t.vale != null,
      sels: parsePernas(t),
    };
  }

  // Heartbeat: SEMPRE hook:true + respostas, mesmo com 0 bilhetes.
  function enviar() {
    try {
      const lista = Array.from(byId.values());
      window.postMessage({
        __sharpenupOQData: true, hook: true,
        bilhetes: lista, respostas: respostas, fim: fimBusca, semLogin: semLogin,
        semUrl: !portal, cheio: cheio,
        cru: _crus(lista),
      }, "*");
    } catch (e) {}
  }

  // A versão LIQUIDADA vence a aberta (o dinheiro só é final depois de liquidado).
  const _aberta = (b) => b.status !== "settled";
  function guardar(b) {
    const ex = byId.get(b.id);
    if (!ex || _aberta(ex) || !_aberta(b)) byId.set(b.id, b);
  }

  // Processa uma resposta; devolve {n} para a busca, ou null.
  function forward(url, text) {
    if (!_lista(url) || typeof text !== "string") return null;
    aprender(url);
    let j;
    try { j = JSON.parse(text); } catch (e) { return null; }
    if (!j || typeof j !== "object" || !Array.isArray(j.apostas)) return null;   // erro / login
    respostas++;
    for (const raw of j.apostas) {
      const b = parseBet(raw);
      if (!b) continue;
      _marcarCru(b, raw);
      guardar(b);
    }
    LOG("bilhetes na resposta:", j.apostas.length, "· total:", byId.size);
    enviar();
    return { n: j.apostas.length };
  }

  // ── busca ────────────────────────────────────────────────────────────────────────────
  function urlLista(limite) {
    try {
      const u = new URL("/bets/c/_api/" + portal + "/v2/apostas", location.href);
      u.searchParams.set("limite", String(limite));
      return u.href;
    } catch (e) { return null; }
  }

  // GET pelo `fetch` ORIGINAL (não passa pelo gancho, que processaria duas vezes).
  async function pedir(url) {
    try {
      const r = await of.call(window, url, {
        method: "GET", credentials: "include", headers: { Accept: "application/json, text/plain, */*" },
      });
      return { ok: !!r.ok, status: r.status, text: await r.text() };
    } catch (e) { return { ok: false, status: 0, text: "" }; }
  }

  const _espera = (ms) => new Promise((r) => setTimeout(r, ms));

  async function varrer() {
    // A página raiz não traz o portal no caminho: espera a tela chamar a API (até ~3 s).
    for (let i = 0; !portal && i < 12; i++) await _espera(250);
    if (!portal) { LOG("portal desconhecido: abra Minhas apostas"); return; }

    const r = await pedir(urlLista(LIMITE_TELA));
    if (r.status === 401 || r.status === 403) { semLogin = true; LOG("sem login · HTTP", r.status); return; }
    if (!r.ok) { LOG("busca parou · HTTP", r.status); return; }
    const res = forward(urlLista(LIMITE_TELA), r.text);
    if (!res) { semLogin = true; return; }                       // sessão caiu / formato mudou
    if (res.n < LIMITE_TELA) return;                             // voltou menos que o pedido: é tudo

    // CHEIO: pode haver mais. Pede o limite alto; resposta inválida, menor ou erro não apaga nada.
    const r2 = await pedir(urlLista(LIMITE_ALTO));
    const res2 = r2.ok ? forward(urlLista(LIMITE_ALTO), r2.text) : null;
    if (!res2 || res2.n <= res.n) { cheio = true; LOG("limite alto não trouxe mais · HTTP", r2.status); return; }
    if (res2.n >= LIMITE_ALTO) { cheio = true; LOG("limite alto também voltou cheio"); }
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
    if (!d || !d.__sharpenupOQReq) return;
    // Pedido novo é rodada NOVA (lição da s393, DEX Sport): o acumulado velho não é reenviado,
    // porque o content formata cada bilhete na 1ª vez que o vê. Pedido com a busca em curso
    // fica marcado e roda ao fim.
    if (loopAtivo) { repetir = true; return; }
    fimBusca = false;
    byId.clear();
    enviar();
    arrancar();
  });

  // ── fetch: a página chamando a API (aprende o portal; a lista entra no lote) ──
  if (of && !of.__suOQW) {
    const w = function (...a) {
      const req = a[0], opts = a[1] || {};
      const url = (req && req.url) || req;
      const metodo = String(opts.method || (req && req.method) || "GET").toUpperCase();
      try { aprender(url); } catch (e) {}
      return of.apply(this, a).then((r) => {
        try {
          if (metodo === "GET" && _lista(url)) {
            r.clone().text().then((t) => forward(url, t), (e) => LOG("clone falhou", String(e)));
          }
        } catch (e) {}
        return r;
      });
    };
    w.__suOQW = true;
    window.fetch = w;
  }

  // ── XMLHttpRequest (rede de segurança: a gravação viu fetch) ──
  if (!os.__suOQW) {
    XMLHttpRequest.prototype.open = function (m, u) {
      this.__suOQU = u; this.__suOQM = m;
      try { aprender(u); } catch (e) {}
      return oo.apply(this, arguments);
    };
    const s = function () {
      try {
        if (String(this.__suOQM || "GET").toUpperCase() === "GET" && _lista(this.__suOQU)) {
          this.addEventListener("load", () => { try { forward(this.__suOQU, this.responseText); } catch (e) {} });
        }
      } catch (e) {}
      return os.apply(this, arguments);
    };
    s.__suOQW = true;
    XMLHttpRequest.prototype.send = s;
  }
})();
