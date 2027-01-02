// SharpenUp — content script (todas as casas). Dois modos, conforme o pareamento:
//   • modo PRINT (Superbet & cia): FAB → desenha a região 1x → moldura FIXA com
//     botão Snap; cada Snap tira o print da região e envia. Interior clicável.
//   • modo TEXTO (Betano): FAB (ou popup) → ROBÔ rola a página do topo ao fim,
//     colhe o texto dos bilhetes a cada passo e deduplica (a lista é virtualizada,
//     re-renderiza os mesmos ao rolar) → manda tudo como texto pro dashboard.
// Estado do pareamento em chrome.storage; a moldura persiste (sobrevive à navegação).
// Estilos via setProperty('...','important') pra não apanhar do CSS da casa.
(() => {
  if (window.__sharpenupCS) return;
  window.__sharpenupCS = true;

  const AZUL = "#2E8BFF", VERDE = "#2BC07E", Z = "2147483646";
  let fab = null, fabModo = "print", frame = null, box = null, toolbar = null, handle = null,
      drawRoot = null, capturando = false, safety = null, rectAtual = null, roboRodando = false;

  const S = (el, m) => { for (const k in m) el.style.setProperty(k, m[k], "important"); };
  // ⚠️ TODA chave que o `sync` lê tem de estar NESTA lista. `chrome.storage.local.get`
  // devolve só o que se pede, e chave ausente chega como `undefined` — sem erro, sem
  // aviso. Foi assim que o botão "Resolver apostas abertas" nasceu invisível: o `sync`
  // testava `st.casa` e `casa` não estava aqui, então a condição era sempre falsa.
  const get = () => chrome.storage.local.get(
    ["token", "modo", "casa", "frameAtivo", "frameRect", "frameCount"]);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  // ── CRU para o servidor (s409, Projeto Ficha Sharpen) ───────────────────────────────
  // Todo inject manda, no campo NOVO `cru`, o objeto da CASA de cada bilhete. Aqui ele só é
  // GUARDADO (o último de cada código); quem o manda embora é o `_enviarCruDaRodada`, no fim
  // da varredura, por FORA do envio do texto e sem esperar resposta. Nada daqui toca no que
  // vira texto, e nada daqui lança: sem cru, a captura de hoje segue igual.
  // Família = as letras do marcador da mensagem (`__sharpenupDXData` → "dx").
  const _cruPorFamilia = new Map();   // familia → Map(codigo → cru)
  window.addEventListener("message", (ev) => {
    try {
      const d = ev && ev.data;
      if (!d || typeof d !== "object" || !Array.isArray(d.cru)) return;
      const k = Object.keys(d).find((x) => /^__sharpenup[A-Z0-9]+Data$/.test(x) && d[x] === true);
      if (!k) return;
      const familia = k.slice(11, -4).toLowerCase();
      let m = _cruPorFamilia.get(familia);
      if (!m) { m = new Map(); _cruPorFamilia.set(familia, m); }
      for (const it of d.cru) {
        if (it && it.codigo != null && it.codigo !== "" && it.cru) m.set(String(it.codigo), it.cru);
      }
    } catch (e) {}
  });
  function _enviarCruDaRodada() {
    try {
      // Diagnóstico (s409): o que esta aba juntou de cru, no console da página.
      try { console.info("[SharpenUp] cru da rodada:", Array.from(_cruPorFamilia, ([f, m]) => f + "=" + m.size).join(" ") || "nenhum"); } catch (e) {}
      for (const [familia, m] of _cruPorFamilia) {
        const itens = Array.from(m, ([codigo, cru]) => ({ codigo: codigo, cru: cru }));
        if (!itens.length) continue;
        // Sem `await`: o envio do cru não segura nada da captura de hoje.
        Promise.resolve(chrome.runtime.sendMessage({ type: "ENVIAR_CRU", familia: familia, itens: itens }))
          .catch(() => {});
      }
    } catch (e) {}
  }

  // Tickets da Superbet capturados pelo sb_inject.js (mundo MAIN) — as RESPOSTAS
  // JSON que a própria página recebe da API. O robô só rola a lista p/ a página
  // paginar; a extensão lê o dado exato do site, sem clicar e sem requisição nova.
  // Duas abas: Liquidada (`status=finished`) e Em aberto (`status=active` → `__aberta:true`,
  // sem resultado). `sbById` guarda 1 ticket por ticketId — a versão LIQUIDADA vence a
  // ABERTA (quando o bilhete fecha na mesma sessão, a verdade da liquidação substitui).
  const sbById = new Map();          // ticketId → ticket (liquidada > aberta)
  let sbHookVivo = false, sbRespostas = 0;   // autodiagnóstico (espelha o da Betfair)
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupSBData) {
      if (d.hook) sbHookVivo = true;
      if (typeof d.respostas === "number") sbRespostas = d.respostas;
      if (Array.isArray(d.tickets)) {
        for (const t of d.tickets) {
          const c = t && t.ticketId;
          if (!c) continue;
          const ex = sbById.get(c);
          if (!ex || (ex.__aberta && !t.__aberta)) sbById.set(c, t);   // liquidada vence aberta
        }
      }
    }
  });

  // Itens da BETesporte capturados pelo be_inject.js (mundo MAIN) — as RESPOSTAS JSON de
  // POST /api/bet/RequestUserTickets. Mesmo modelo passivo da Superbet: o robô só rola a
  // lista p/ a página buscar mais; a extensão lê o dado exato do site (id, odd, value,
  // status, date), sem clicar em "Ver Cupom".
  const beTickets = [];
  const beTicketSeen = new Set();
  let beHookVivo = false, beRespostas = 0;   // autodiagnóstico (espelha o da Betfair)
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupBEData) {
      if (d.hook) beHookVivo = true;
      if (typeof d.respostas === "number") beRespostas = d.respostas;
      if (Array.isArray(d.items)) {
        for (const t of d.items) {
          const c = t && t.id;
          if (c != null && !beTicketSeen.has(c)) { beTicketSeen.add(c); beTickets.push(t); }
        }
      }
    }
  });

  // Bilhetes da Betano capturados pelo bn_inject.js (mundo MAIN) — as RESPOSTAS JSON de
  // GET /api/ma/bet/bet-history-v3?settled=true|false&page=N. Mesmo modelo passivo: o robô
  // só rola a lista p/ a página paginar (levas de 10, cursor lastId); a extensão lê o dado
  // exato (BetId, Stake, DecimalOdds, Status, PlacedAt, Legs/Selections), sem OCR.
  // Duas abas: Liquidada (resolvidas) e Em aberto (`__aberta:true`, sem resultado).
  // `bnById` guarda 1 bilhete por BetId — a versão LIQUIDADA vence a ABERTA (quando o
  // bilhete fecha na mesma sessão, a verdade da liquidação substitui a aberta). Fim
  // autoritativo é POR LISTA (`bnFimOpen`/`bnFimSettled`): a aba ativa decide qual usar.
  const bnById = new Map();          // BetId(string) → ticket (liquidada > aberta)
  let bnFimOpen = false, bnFimSettled = false;
  let bnHookVivo = false, bnRespostas = 0;   // autodiagnóstico (espelha o da Betfair)
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupBNData) {
      if (d.hook) bnHookVivo = true;
      if (typeof d.respostas === "number") bnRespostas = d.respostas;
      if (Array.isArray(d.bets)) {
        for (const t of d.bets) {
          const c = t && t.BetId;
          if (c == null) continue;
          const key = String(c);
          const ex = bnById.get(key);
          // Entra se ainda não há nada; ou se o novo é LIQUIDADO e o guardado era ABERTO.
          if (!ex || (ex.__aberta && !t.__aberta)) bnById.set(key, t);
        }
      }
      if (d.fimOpen) bnFimOpen = true;
      if (d.fimSettled) bnFimSettled = true;
    }
  });

  // Bilhetes da BETFAIR capturados pelo bf_inject.js (mundo MAIN) — as RESPOSTAS JSON de
  // POST /activity/sportsbook. Mesmo modelo passivo: o robô só rola a lista p/ a página
  // paginar (levas de 10, cursor nextPageIndex); a extensão lê o dado exato (betId O/…,
  // settledDate, status WON/LOST/VOID, stake, odd, seleções), sem OCR nem extrato CSV.
  // `bfFimReal` = a página trouxe `moreAvailable:false` → fim autoritativo.
  const bfTickets = [];
  const bfTicketSeen = new Set();
  // Lista ABERTA (aba "Aberta"), balde separado: a mesma varredura sobe encerradas +
  // abertas num clique só (s197). Um bilhete que fechar entre duas capturas aparece nas
  // DUAS listas em capturas diferentes — o UPSERT por código resolve (a resolvida vence).
  const bfAbertas = [];
  const bfAbertaSeen = new Set();
  let bfFimReal = false;
  let bfPaginando = false;   // o inject está buscando páginas → não desistir por inatividade
  let bfHookVivo = false;   // o bf_inject respondeu → hook ativo na página (autodiagnóstico)
  let bfRespostas = 0;      // respostas de /activity/sportsbook que o hook viu
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupBFData) {
      if (d.hook) bfHookVivo = true;
      if (typeof d.respostas === "number") bfRespostas = d.respostas;
      if (Array.isArray(d.bets)) {
        for (const t of d.bets) {
          const c = t && t.betId;
          if (c && !bfTicketSeen.has(c)) { bfTicketSeen.add(c); bfTickets.push(t); }
        }
      }
      if (Array.isArray(d.abertas)) {
        for (const t of d.abertas) {
          const c = t && t.betId;
          // Se o bilhete já veio na lista RESOLVIDA nesta mesma varredura, ele liquidou —
          // a versão resolvida vence e a aberta é descartada (nunca o contrário).
          if (c && !bfAbertaSeen.has(c) && !bfTicketSeen.has(c)) { bfAbertaSeen.add(c); bfAbertas.push(t); }
        }
      }
      if (typeof d.paginando === "boolean") bfPaginando = d.paginando;
      if (d.fim) bfFimReal = true;
    }
  });

  // Bilhetes da PINNACLE capturados pelo pn_inject.js (mundo MAIN) — as RESPOSTAS JSON de
  // POST /member-service/v2/wager-filter, já convertidas de array posicional p/ objeto
  // nomeado pelo inject. Mesmo modelo passivo + REPLAY ATIVO: o inject re-emite a busca das
  // duas abas (Decidido/Não decidido) e devolve tudo. `pnById` guarda 1 bilhete por id — a
  // versão SETTLED (resolvida) vence a ABERTA quando o bilhete fecha na mesma sessão.
  // `pnFimReal` = o inject terminou de re-emitir as duas abas → fim autoritativo.
  const pnById = new Map();          // id(string) → bilhete (resolvida > aberta)
  let pnFimReal = false;
  let pnHookVivo = false, pnRespostas = 0;   // autodiagnóstico (espelha o da Betfair)
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupPNData) {
      if (d.hook) pnHookVivo = true;
      if (typeof d.respostas === "number") pnRespostas = d.respostas;
      if (Array.isArray(d.bets)) {
        for (const t of d.bets) {
          const c = t && t.id;
          if (c == null) continue;
          const key = String(c);
          const ex = pnById.get(key);
          // Entra se ainda não há nada; ou se o novo é RESOLVIDO e o guardado era ABERTO.
          if (!ex || (ex.aberta && !t.aberta)) pnById.set(key, t);
        }
      }
      if (d.fim) pnFimReal = true;
    }
  });

  // Cupons da KTO capturados pelo kto_inject.js (mundo MAIN) — as RESPOSTAS de
  // /coupon/history.json (Kambi), já normalizadas pelo inject. Mesmo modelo passivo + REPLAY
  // ATIVO: o inject repagina cada aba por `range_start` até `range.more === false`, então o
  // operador NÃO precisa clicar "Mostrar mais". `ktoById` guarda 1 cupom por couponRef (a
  // versão resolvida vence a aberta). `ktoFimReal` = o inject terminou → fim autoritativo.
  const ktoById = new Map();         // couponRef(string) → cupom
  let ktoFimReal = false;
  let ktoHookVivo = false, ktoRespostas = 0;   // autodiagnóstico (espelha Pinnacle/Betfair)
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupKTOData) {
      if (d.hook) ktoHookVivo = true;
      if (typeof d.respostas === "number") ktoRespostas = d.respostas;
      if (Array.isArray(d.cupons)) {
        const aberto = (c) => (c.bets || []).some((b) => !b.status || b.status === "OPEN");
        for (const c of d.cupons) {
          if (!c || !c.ref) continue;
          const ex = ktoById.get(c.ref);
          if (!ex || (aberto(ex) && !aberto(c))) ktoById.set(c.ref, c);
        }
      }
      if (d.fim) ktoFimReal = true;
    }
  });

  // BOLSA DE APOSTA — DUAS plataformas, dois injects, uma casa só na planilha (s299).
  // O Exchange (`bda_inject`, LayBack/FulltBet) e o Sportsbook (`bds_inject`, msjxk) não têm
  // parentesco nenhum: JSON kebab-case × PascalCase, status texto × enum numérico. Os dois
  // rodam DENTRO de iframes e emitem no topo — a casca Angular não faz uma única requisição
  // de bilhete, então não há nada para escutar aqui no frame de cima.
  const bdaById = new Map();         // id(string) → oferta do Exchange
  let bdaFimReal = false;
  let bdaHookVivo = false, bdaRespostas = 0, bdaNaoCasadas = 0, bdaErro = "";
  const bdsById = new Map();         // TicketId(string) → bilhete do Sportsbook
  let bdsFimReal = false;
  let bdsHookVivo = false, bdsRespostas = 0, bdsErro = "";
  // Aberta do Exchange: a oferta ainda não resolveu. `push`/`win`/`lose` são finais;
  // `failed` nunca chega aqui (o inject descarta e conta). Status desconhecido conta como
  // ABERTO de propósito — a janela de dias nunca pode cortar o que não sabemos ler.
  const _abertaBDA = (b) => !/^(win|lose|push|push_win|push_lose)$/i.test(String(b.status || ""));
  const _abertaBDS = (b) => !String(b.status || "") || String(b.status) === "0";
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupBDAData) {
      if (d.hook) bdaHookVivo = true;
      if (typeof d.respostas === "number") bdaRespostas = d.respostas;
      if (typeof d.naoCasadas === "number") bdaNaoCasadas = d.naoCasadas;
      if (d.erro) bdaErro = String(d.erro);
      if (Array.isArray(d.bilhetes)) {
        for (const b of d.bilhetes) {
          if (!b || !b.ref) continue;
          const ex = bdaById.get(b.ref);
          if (!ex || (_abertaBDA(ex) && !_abertaBDA(b))) bdaById.set(b.ref, b);
        }
      }
      if (d.fim) bdaFimReal = true;
    }
    if (d && d.__sharpenupBDSData) {
      if (d.hook) bdsHookVivo = true;
      if (typeof d.respostas === "number") bdsRespostas = d.respostas;
      if (d.erro) bdsErro = String(d.erro);
      if (Array.isArray(d.bilhetes)) {
        for (const b of d.bilhetes) {
          if (!b || !b.ref) continue;
          const ex = bdsById.get(b.ref);
          if (!ex || (_abertaBDS(ex) && !_abertaBDS(b))) bdsById.set(b.ref, b);
        }
      }
      if (d.fim) bdsFimReal = true;
    }
  });

  // Bilhetes da STAKE capturados pelo stk_inject.js (mundo MAIN) — as RESPOSTAS de
  // `POST /restapi/v1/betslip/history|active`, já normalizadas pelo inject. Mesmo modelo
  // passivo + REPLAY ATIVO: o inject repagina por `range_start` até `next_page_exists:false`,
  // então o operador NÃO precisa clicar "Próxima". `stkById` guarda 1 bilhete por
  // `internal_bet_id` — que é o ID que o CARD estampa, não o `ticket_id` (s257). A versão
  // LIQUIDADA vence a ABERTA. `stkFimReal` = o inject terminou → fim autoritativo.
  const stkById = new Map();         // internal_bet_id(string) → bilhete
  let stkFimReal = false;
  let stkHookVivo = false, stkRespostas = 0;   // autodiagnóstico (espelha KTO/Pinnacle)
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupSTKData) {
      if (d.hook) stkHookVivo = true;
      if (typeof d.respostas === "number") stkRespostas = d.respostas;
      if (Array.isArray(d.bilhetes)) {
        const aberto = (b) => b.ticketStatus === 1;
        for (const b of d.bilhetes) {
          if (!b || !b.ref) continue;
          const ex = stkById.get(b.ref);
          if (!ex || (aberto(ex) && !aberto(b))) stkById.set(b.ref, b);
        }
      }
      if (d.fim) stkFimReal = true;
    }
  });

  // Bilhetes da NOVIBET capturados pelo nv_inject.js (mundo MAIN) — o `POST
  // /spt/api/historytickets/search` que o INJECT refaz, já normalizado. Plataforma PRÓPRIA
  // (gateway BlueBrown), sem parentesco com Altenar/BetBy/Kambi/BetConstruct.
  //
  // ⚠ Replay PURO: a página aborta o próprio request e a resposta dela é inalcançável (o
  // `clone()` rejeita com "The user aborted a request."). Some-se a isso que a tela pede um
  // dia só e apenas as fechadas — o replay alarga para os 12 meses que a casa serve e usa
  // `result:null`, que traz abertas + fechadas de uma vez.
  //
  // Por isso `nvRespostas` conta as respostas do REPLAY, não as da página.
  //
  // `nvById` guarda 1 bilhete por `ticketId` — o mesmo código que o card estampa com `#`. A
  // versão LIQUIDADA vence a ABERTA: `settlement` (e portanto `pagou`) só existe depois de
  // liquidar. `nvFimReal` = o inject terminou → fim autoritativo.
  const nvById = new Map();          // ticketId(string) → bilhete
  let nvFimReal = false;
  let nvHookVivo = false, nvRespostas = 0;   // autodiagnóstico (espelha KTO/Pinnacle)
  let nvTruncado = false, nvErro = "";       // a casa só serve 12 meses; e o erro do replay
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupNVData) {
      if (d.hook) nvHookVivo = true;
      if (typeof d.respostas === "number") nvRespostas = d.respostas;
      if (d.truncado) nvTruncado = true;
      if (d.erro) nvErro = String(d.erro);
      if (Array.isArray(d.bilhetes)) {
        for (const b of d.bilhetes) {
          if (!b || !b.ref) continue;
          const ex = nvById.get(b.ref);
          if (!ex || (ex.pagou == null && b.pagou != null)) nvById.set(b.ref, b);
        }
      }
      if (d.fim) nvFimReal = true;
    }
  });

  // Bilhetes do motor **Rogue** capturados pelo rg_inject.js (mundo MAIN) — o
  // `GET /api/sportsbook/rogue/v1/betsreporting/purchases`, já normalizado. TRÊS casas
  // espelho compartilham este estado: Betão, R7 e 7Games (s335). Só uma delas está aberta
  // por vez, então um mapa serve às três — como Tivo/Betfast/Faz1bet e a família Altenar.
  //
  // Plataforma própria servida do domínio da casa, como a Novibet: não é Altenar/BIA, não é
  // BetBy, não é Kambi, não é BetConstruct.
  //
  // Passivo + replay: aqui o `clone()` resolve (ao contrário de Novibet/Pitaco), mas a TELA
  // É ESTREITA — abre em "Últ. 24 horas" com `take=10`. Quem garante cobertura é o replay,
  // alargando a janela para 36 meses e pedindo `status=all`.
  //
  // `rgById` guarda 1 bilhete por `PurchaseTicketId` — o mesmo código que o card estampa em
  // "ID:". A versão RESOLVIDA vence a ABERTA (`statusBilhete === 0` é o "ainda aberta").
  const rgById = new Map();          // PurchaseTicketId(string) → bilhete
  let rgFimReal = false;
  let rgHookVivo = false, rgRespostas = 0;   // autodiagnóstico (espelha KTO/Novibet)
  let rgSemReq = false, rgErro = "";         // sem requisição aprendida; e o erro do replay
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupRGData) {
      if (d.hook) rgHookVivo = true;
      if (typeof d.respostas === "number") rgRespostas = d.respostas;
      rgSemReq = !!d.semReq;
      if (d.erro) rgErro = String(d.erro);
      if (Array.isArray(d.bilhetes)) {
        for (const b of d.bilhetes) {
          if (!b || !b.ref) continue;
          const ex = rgById.get(b.ref);
          if (!ex || (ex.statusBilhete === 0 && b.statusBilhete !== 0)) rgById.set(b.ref, b);
        }
      }
      if (d.fim) rgFimReal = true;
    }
  });

  // Bilhetes da 1xBET capturados pelo x1_inject.js (mundo MAIN) — o `POST
  // /service/bethistory/GetBetInfoHistoryWithSummaryByDates`, já normalizado. Plataforma
  // PRÓPRIA (app Vue, API em `/service/`), sem parentesco com Altenar/BetBy/Kambi/
  // BetConstruct/BlueBrown.
  //
  // Aqui o PASSIVO FUNCIONA (o `clone()` da resposta resolve, ao contrário de Pitaco e
  // Novibet), então `x1Respostas` conta a da página E as do replay. O replay existe porque a
  // TELA É ESTREITA: ela pede uma janela fixa de ~5,2 dias e reconsulta a mesma janela a cada
  // ~5 s, para sempre — quem alarga para 12 meses é o inject.
  //
  // `x1ById` guarda 1 bilhete por `BetId` (o número que o card estampa). A versão RESOLVIDA
  // vence a ABERTA: `liquidada` (`BetSettlingDate`) só existe depois de liquidar.
  const x1ById = new Map();          // BetId(string) → bilhete
  let x1FimReal = false;
  let x1HookVivo = false, x1Respostas = 0;   // autodiagnóstico
  let x1Total = 0, x1Erro = "";              // `BetsSummaryInfo.Count` e o erro do replay
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupX1Data) {
      if (d.hook) x1HookVivo = true;
      if (typeof d.respostas === "number") x1Respostas = d.respostas;
      if (typeof d.total === "number") x1Total = d.total;
      if (d.erro) x1Erro = String(d.erro);
      if (Array.isArray(d.bilhetes)) {
        for (const b of d.bilhetes) {
          if (!b || !b.ref) continue;
          const ex = x1ById.get(b.ref);
          if (!ex || (ex.liquidada == null && b.liquidada != null)) x1ById.set(b.ref, b);
        }
      }
      if (d.fim) x1FimReal = true;
    }
  });

  // Bilhetes da JONBET capturados pelo jb_inject.js (mundo MAIN) — as RESPOSTAS de
  // `my_bets/list` (BetBy / sptpub), já normalizadas pelo inject. Mesmo modelo passivo +
  // REPLAY ATIVO: o inject repagina por `skip` até `skip >= count`, então o operador NÃO
  // precisa rolar a lista. `jbById` guarda 1 bilhete por id (a versão resolvida vence a
  // aberta). `jbFimReal` = o inject terminou → fim autoritativo.
  const jbById = new Map();          // id(string) → bilhete
  let jbFimReal = false;
  let jbHookVivo = false, jbRespostas = 0;   // autodiagnóstico (espelha KTO/Pinnacle)
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupJBData) {
      if (d.hook) jbHookVivo = true;
      if (typeof d.respostas === "number") jbRespostas = d.respostas;
      if (Array.isArray(d.bilhetes)) {
        const aberto = (b) => !b.status || b.status === "open";
        for (const b of d.bilhetes) {
          if (!b || !b.id) continue;
          const ex = jbById.get(b.id);
          if (!ex || (aberto(ex) && !aberto(b))) jbById.set(b.id, b);
        }
      }
      if (d.fim) jbFimReal = true;
    }
  });

  // Bilhetes da DEXSPORT capturados pelo dx_inject.js (mundo MAIN) — as RESPOSTAS do
  // histórico do SDK de esportes (`/api/sportsbook/history/tickets`), já normalizadas. O
  // inject repagina `placed` e `finished` por `page` até `meta.totalPages`. `dxById` guarda 1
  // bilhete por UUID; a versão CONCLUÍDA (`status` 3) vence a aberta.
  const dxById = new Map();          // id(UUID) → bilhete
  let dxFimReal = false;
  let dxHookVivo = false, dxRespostas = 0;
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupDXData) {
      if (d.hook) dxHookVivo = true;
      if (typeof d.respostas === "number") dxRespostas = d.respostas;
      if (Array.isArray(d.bilhetes)) {
        for (const b of d.bilhetes) {
          if (!b || !b.id) continue;
          const ex = dxById.get(b.id);
          if (!ex || (ex.status !== 3 && b.status === 3)) dxById.set(b.id, b);
        }
      }
      if (d.fim) dxFimReal = true;
    }
  });

  // Bilhetes da COPAWIN capturados pelo cw_inject.js (mundo MAIN) — `GET /api/bet/my-bets`,
  // plataforma PRÓPRIA (s451). A 1ª página vem no HTML, então o inject BUSCA a lista só com o
  // cookie, página a página até `pagination.total_pages`. `cwById` guarda 1 bilhete por id; a
  // versão LIQUIDADA vence a aberta.
  const cwById = new Map();          // id(string) → bilhete
  let cwFimReal = false;
  let cwHookVivo = false, cwRespostas = 0;
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupCWData) {
      if (d.hook) cwHookVivo = true;
      if (typeof d.respostas === "number") cwRespostas = d.respostas;
      if (Array.isArray(d.bilhetes)) {
        const aberta = (b) => b.status === "pending" || b.status === "active";
        for (const b of d.bilhetes) {
          if (!b || !b.id) continue;
          const ex = cwById.get(b.id);
          if (!ex || aberta(ex) || !aberta(b)) cwById.set(b.id, b);
        }
      }
      if (d.fim) cwFimReal = true;
    }
  });

  // Bilhetes da GIROCERTO capturados pelo gc_inject.js (mundo MAIN) — `GET /api/esportes/bets`,
  // plataforma PRÓPRIA (s455). A tela vem no HTML (Next.js), então o inject BUSCA a lista só com
  // o cookie; a casa devolve os 50 mais recentes, sem paginação. `gcById` guarda 1 bilhete por
  // `code`; a versão LIQUIDADA vence a aberta.
  const gcById = new Map();          // code → bilhete
  let gcFimReal = false;
  let gcHookVivo = false, gcRespostas = 0;
  const _ABERTA_GC = new Set(["accepted", "pending", "placing", "cashing", "voiding"]);
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupGCData) {
      if (d.hook) gcHookVivo = true;
      if (typeof d.respostas === "number") gcRespostas = d.respostas;
      if (Array.isArray(d.bilhetes)) {
        const aberta = (b) => _ABERTA_GC.has(b.status);
        for (const b of d.bilhetes) {
          if (!b || !b.id) continue;
          const ex = gcById.get(b.id);
          if (!ex || aberta(ex) || !aberta(b)) gcById.set(b.id, b);
        }
      }
      if (d.fim) gcFimReal = true;
    }
  });

  // Bilhetes da ODDSTURBO capturados pelo ot_inject.js (mundo MAIN) — `GET …/apostas?aba=…`,
  // plataforma PRÓPRIA (s473). O inject escuta a lista que a TELA pede, aprende o caminho e
  // repagina as duas abas até `temMais:false`. Sem requisição aprendida ele não pede nada e
  // manda `semUrl`. `otById` guarda 1 bilhete por `code`; a versão LIQUIDADA vence a aberta.
  const otById = new Map();          // code → bilhete
  let otFimReal = false;
  let otHookVivo = false, otRespostas = 0, otSemUrl = false;
  const _ABERTA_OT = new Set(["pending"]);
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupOTData) {
      if (d.hook) otHookVivo = true;
      if (typeof d.respostas === "number") otRespostas = d.respostas;
      otSemUrl = !!d.semUrl;
      if (Array.isArray(d.bilhetes)) {
        const aberta = (b) => _ABERTA_OT.has(b.status);
        for (const b of d.bilhetes) {
          if (!b || !b.id) continue;
          const ex = otById.get(b.id);
          if (!ex || aberta(ex) || !aberta(b)) otById.set(b.id, b);
        }
      }
      if (d.fim) otFimReal = true;
    }
  });

  // Bilhetes da CHUTE DA SORTE capturados pelo cds_inject.js (mundo MAIN) — `GET /api/my-slips`,
  // plataforma PRÓPRIA (s473, a 2ª casa que veio pelo ensino). O inject busca a frio, só com o
  // cookie, a lista `filtro=todos` até `next: null`. `cdsById` guarda 1 bilhete por `code`; a
  // versão LIQUIDADA vence a aberta.
  const cdsById = new Map();         // code → bilhete
  let cdsFimReal = false;
  let cdsHookVivo = false, cdsRespostas = 0, cdsSemLogin = false;
  const _ABERTA_CDS = new Set(["open"]);
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupCDSData) {
      if (d.hook) cdsHookVivo = true;
      if (typeof d.respostas === "number") cdsRespostas = d.respostas;
      cdsSemLogin = !!d.semLogin;
      if (Array.isArray(d.bilhetes)) {
        const aberta = (b) => _ABERTA_CDS.has(b.status);
        for (const b of d.bilhetes) {
          if (!b || !b.id) continue;
          const ex = cdsById.get(b.id);
          if (!ex || aberta(ex) || !aberta(b)) cdsById.set(b.id, b);
        }
      }
      if (d.fim) cdsFimReal = true;
    }
  });

  // Bilhetes da SUPER BETEIROS (plataforma OddsIQ) capturados pelo oq_inject.js (mundo MAIN) —
  // `GET /bets/c/_api/<portal>/v2/apostas?limite=…` (s474, a 3ª plataforma nova que veio pelo
  // ensino). O inject busca a frio, só com o cookie: a lista NÃO pagina no servidor (50 da tela;
  // cheia, pede o limite alto). `oqById` guarda 1 bilhete por `ref`; a LIQUIDADA vence a aberta.
  const oqById = new Map();          // ref → bilhete
  let oqFimReal = false;
  let oqHookVivo = false, oqRespostas = 0, oqSemLogin = false, oqSemUrl = false, oqCheio = false;
  const _abertaOQ = (b) => b.status !== "settled";
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupOQData) {
      if (d.hook) oqHookVivo = true;
      if (typeof d.respostas === "number") oqRespostas = d.respostas;
      oqSemLogin = !!d.semLogin;
      oqSemUrl = !!d.semUrl;
      oqCheio = !!d.cheio;
      if (Array.isArray(d.bilhetes)) {
        for (const b of d.bilhetes) {
          if (!b || !b.id) continue;
          const ex = oqById.get(b.id);
          if (!ex || _abertaOQ(ex) || !_abertaOQ(b)) oqById.set(b.id, b);
        }
      }
      if (d.fim) oqFimReal = true;
    }
  });

  // Bilhetes da DEUSORTE capturados pelo ds_inject.js (mundo MAIN) — `GET /api/sportsbook/my-bets`
  // (s475, a 4ª plataforma nova que veio pelo ensino). O inject busca a frio com o Bearer da
  // sessão (o da tela ou o do storage): a lista NÃO pagina no servidor (50; cheia, tenta o pedido
  // alto e avisa `cheio`). `dsById` guarda 1 bilhete por `reference`; a LIQUIDADA vence a aberta.
  const dsById = new Map();          // reference → bilhete
  let dsFimReal = false;
  let dsHookVivo = false, dsRespostas = 0, dsSemLogin = false, dsCheio = false;
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupDSData) {
      if (d.hook) dsHookVivo = true;
      if (typeof d.respostas === "number") dsRespostas = d.respostas;
      dsSemLogin = !!d.semLogin;
      dsCheio = !!d.cheio;
      if (Array.isArray(d.bilhetes)) {
        const aberta = (b) => b.status === "pending";
        for (const b of d.bilhetes) {
          if (!b || !b.id) continue;
          const ex = dsById.get(b.id);
          if (!ex || aberta(ex) || !aberta(b)) dsById.set(b.id, b);
        }
      }
      if (d.fim) dsFimReal = true;
    }
  });

  // Bilhetes da EPICBET capturados pelo eb_inject.js (mundo MAIN) — API tRPC
  // `ticket.listWithMatchInfo`, plataforma PRÓPRIA (s462). O painel pede 3 por página; o inject
  // pede `pending` e `settled` de 25 em 25 só com o cookie, até o `count`. `ebById` guarda 1
  // bilhete por `sequence` (o "ID" do card); a versão LIQUIDADA vence a aberta.
  const ebById = new Map();          // sequence → bilhete
  let ebFimReal = false;
  let ebHookVivo = false, ebRespostas = 0;
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupEBData) {
      if (d.hook) ebHookVivo = true;
      if (typeof d.respostas === "number") ebRespostas = d.respostas;
      if (Array.isArray(d.bilhetes)) {
        const aberta = (b) => b.status === "pending";
        for (const b of d.bilhetes) {
          if (!b || !b.id) continue;
          const ex = ebById.get(b.id);
          if (!ex || aberta(ex) || !aberta(b)) ebById.set(b.id, b);
        }
      }
      if (d.fim) ebFimReal = true;
    }
  });

  // Bilhetes da VEM COM SORTE capturados pelo vcs_inject.js (mundo MAIN) — `POST
  // /api/bettor/bet:history`, plataforma PRÓPRIA (s467). O painel pede 90 dias, 20 por vez, e
  // só quando abre; o inject pede 120 dias, 100 por vez, A FRIO (`localStorage.authToken`),
  // pelo `token` até `hasMore:false`. `vcsById` guarda 1 bilhete por `id`; a versão LIQUIDADA
  // vence a aberta.
  const vcsById = new Map();         // id → bilhete
  let vcsFimReal = false;
  let vcsHookVivo = false, vcsRespostas = 0, vcsSemToken = false, vcsErro = "";
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupVCSData) {
      if (d.hook) vcsHookVivo = true;
      if (typeof d.respostas === "number") vcsRespostas = d.respostas;
      vcsSemToken = !!d.semToken;
      vcsErro = d.erro ? String(d.erro) : "";
      if (Array.isArray(d.bilhetes)) {
        const aberta = (b) => b.status === "UNSETTLED";
        for (const b of d.bilhetes) {
          if (!b || !b.id) continue;
          const ex = vcsById.get(b.id);
          if (!ex || aberta(ex) || !aberta(b)) vcsById.set(b.id, b);
        }
      }
      if (d.fim) vcsFimReal = true;
    }
  });

  // Bilhetes da SHUFFLE capturados pelo shf_inject.js (mundo MAIN) — o GraphQL `GetSportsBets`
  // (`sportsBetsV3`), já normalizado. Plataforma PRÓPRIA (s401), a 1ª casa GraphQL. O inject
  // aprende o `authorization` de qualquer chamada GraphQL autenticada da página e pede a lista
  // SEM filtro de status (abertas + liquidadas), andando pelo cursor até `nextCursor: null`.
  // `shfById` guarda 1 bilhete por id (nanoid de 21); a versão LIQUIDADA vence a aberta.
  const shfById = new Map();         // id(string) → bilhete
  let shfFimReal = false;
  let shfHookVivo = false, shfRespostas = 0;
  let shfSemToken = false, shfErro = "";
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupSHFData) {
      if (d.hook) shfHookVivo = true;
      if (typeof d.respostas === "number") shfRespostas = d.respostas;
      shfSemToken = !!d.semToken;
      shfErro = d.erro ? String(d.erro) : "";
      if (Array.isArray(d.bilhetes)) {
        for (const b of d.bilhetes) {
          if (!b || !b.id) continue;
          const ex = shfById.get(b.id);
          if (!ex || (ex.pagou == null && b.pagou != null)) shfById.set(b.id, b);
        }
      }
      if (d.fim) shfFimReal = true;
    }
  });

  // Bilhetes da 1WIN capturados pelo tp_inject.js (mundo MAIN) — `bets/history/get-many` do
  // gateway `top-parser` (s413). `tpById` guarda 1 bilhete por id; a versão LIQUIDADA
  // (status ≠ 0) vence a aberta.
  const tpById = new Map();          // id(string) → bilhete
  let tpFimReal = false;
  let tpHookVivo = false, tpRespostas = 0;
  let tpSemToken = false, tpErro = "";
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupTPData) {
      if (d.hook) tpHookVivo = true;
      if (typeof d.respostas === "number") tpRespostas = d.respostas;
      tpSemToken = !!d.semToken;
      tpErro = d.erro ? String(d.erro) : "";
      if (Array.isArray(d.bilhetes)) {
        for (const b of d.bilhetes) {
          if (!b || !b.id) continue;
          const ex = tpById.get(b.id);
          if (!ex || ex.status === 0 || b.status !== 0) tpById.set(b.id, b);
        }
      }
      if (d.fim) tpFimReal = true;
    }
  });

  // Bilhetes da VAVE capturados pelo vv_inject.js (mundo MAIN) — `api/v2/bet/history` da
  // plataforma própria `softlabs`, em `platform.<host>` (s425). `vvById` guarda 1 bilhete por
  // id; a versão LIQUIDADA (status ≠ 0) vence a aberta.
  const vvById = new Map();          // id(string) → bilhete
  let vvFimReal = false;
  let vvHookVivo = false, vvRespostas = 0;
  let vvSemToken = false, vvSemDicionario = false, vvErro = "";
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupVVData) {
      if (d.hook) vvHookVivo = true;
      if (typeof d.respostas === "number") vvRespostas = d.respostas;
      vvSemToken = !!d.semToken;
      vvSemDicionario = !!d.semDicionario;
      vvErro = d.erro ? String(d.erro) : "";
      if (Array.isArray(d.bilhetes)) {
        for (const b of d.bilhetes) {
          if (!b || !b.id) continue;
          const ex = vvById.get(b.id);
          if (!ex || ex.status === 0 || b.status !== 0) vvById.set(b.id, b);
        }
      }
      if (d.fim) vvFimReal = true;
    }
  });

  // Bilhetes da SPORTSBET.IO capturados pelo sbi_inject.js (mundo MAIN) — `/graphql`
  // (`myBettingHistory` + `myActiveTickets`) da plataforma própria (s428). `sbiById` guarda 1
  // bilhete por código (o ObjectId do card); a versão LIQUIDADA vence a aberta.
  const sbiById = new Map();         // código(string) → bilhete
  let sbiFimReal = false;
  let sbiHookVivo = false, sbiRespostas = 0;
  let sbiSemToken = false, sbiErro = "";
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupSBIData) {
      if (d.hook) sbiHookVivo = true;
      if (typeof d.respostas === "number") sbiRespostas = d.respostas;
      sbiSemToken = !!d.semToken;
      sbiErro = d.erro ? String(d.erro) : "";
      if (Array.isArray(d.bilhetes)) {
        for (const b of d.bilhetes) {
          if (!b || !b.id) continue;
          const ex = sbiById.get(b.id);
          if (!ex || ex.status === "ACTIVE" || b.status !== "ACTIVE") sbiById.set(b.id, b);
        }
      }
      if (d.fim) sbiFimReal = true;
    }
  });

  // Bilhetes da STAKE.COM capturados pelo stc_inject.js (mundo MAIN) — `/_api/v1/graphql`
  // (`sportBetList` + as quatro listas de abertas) da Stake internacional (s428). `stcById`
  // guarda 1 bilhete por código (o número do `iid`); a versão LIQUIDADA vence a aberta.
  const stcById = new Map();         // código(string) → bilhete
  const stcPorUid = new Map();       // bet.id (UUID) → código guardado
  // A aberta de props/XMulti vem com o UUID (`bet.id`) como código e a liquidada com o número
  // do `iid` (s445): a mesma aposta, dois códigos. O `uid` liga as duas e a liquidada vence
  // também aqui, porque este mapa ACUMULA entre mensagens (a aberta da 1ª chamada da página
  // chega antes do replay trazer a liquidada).
  function _guardarSTC(b) {
    if (!b || !b.id) return;
    const outro = b.uid ? stcPorUid.get(b.uid) : "";
    if (outro && outro !== b.id) {
      const ex2 = stcById.get(outro);
      if (ex2 && !ex2.ativa && b.ativa) return;
      if (ex2 && ex2.ativa && !b.ativa) stcById.delete(outro);
    }
    const ex = stcById.get(b.id);
    if (!ex || ex.ativa || !b.ativa) {
      stcById.set(b.id, b);
      if (b.uid) stcPorUid.set(b.uid, b.id);
    }
  }
  let stcFimReal = false;
  let stcHookVivo = false, stcRespostas = 0;
  let stcSemToken = false, stcErro = "";
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupSTCData) {
      if (d.hook) stcHookVivo = true;
      if (typeof d.respostas === "number") stcRespostas = d.respostas;
      stcSemToken = !!d.semToken;
      stcErro = d.erro ? String(d.erro) : "";
      if (Array.isArray(d.bilhetes)) for (const b of d.bilhetes) _guardarSTC(b);
      if (d.fim) stcFimReal = true;
    }
  });

  // Bilhetes da THUNDERPICK capturados pelo thp_inject.js (mundo MAIN) — `/api/wagers/v2/
  // resolved` + `/pending` da plataforma própria, no mesmo domínio (s426). `thpById` guarda 1
  // bilhete por código (`C…`/`S…`); a versão LIQUIDADA vence a aberta.
  const thpById = new Map();         // código(string) → bilhete
  let thpFimReal = false;
  let thpHookVivo = false, thpRespostas = 0;
  let thpSemToken = false, thpErro = "";
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupTHPData) {
      if (d.hook) thpHookVivo = true;
      if (typeof d.respostas === "number") thpRespostas = d.respostas;
      thpSemToken = !!d.semToken;
      thpErro = d.erro ? String(d.erro) : "";
      if (Array.isArray(d.bilhetes)) {
        for (const b of d.bilhetes) {
          if (!b || !b.id) continue;
          const ex = thpById.get(b.id);
          if (!ex || ex.estado === "open" || b.estado !== "open") thpById.set(b.id, b);
        }
      }
      if (d.fim) thpFimReal = true;
    }
  });

  // Bilhetes da 3ET capturados pelo et_inject.js (mundo MAIN) — `betsByDate` (liquidadas) e
  // `reports/bets/current/normal` (abertas) da plataforma própria, no mesmo domínio (s441). Só
  // o sportsbook. `etById` guarda 1 bilhete por `betId`; a versão LIQUIDADA vence a aberta.
  const etById = new Map();          // betId(string) → bilhete
  let etFimReal = false;
  let etHookVivo = false, etRespostas = 0, etErro = "";
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupETData) {
      if (d.hook) etHookVivo = true;
      if (typeof d.respostas === "number") etRespostas = d.respostas;
      etErro = d.erro ? String(d.erro) : "";
      if (Array.isArray(d.bilhetes)) {
        for (const b of d.bilhetes) {
          if (!b || !b.id) continue;
          const ex = etById.get(b.id);
          if (!ex || ex.aberta || !b.aberta) etById.set(b.id, b);
        }
      }
      if (d.fim) etFimReal = true;
    }
  });

  // Bilhetes da CLOUDBET capturados pelo cb_inject.js (mundo MAIN) — lista de posições +
  // detalhe de cada uma + evento de cada perna, plataforma própria no mesmo domínio (s442).
  // `cbById` guarda 1 bilhete por `uuid` (o "ID:" do card); a versão LIQUIDADA vence a aberta.
  const cbById = new Map();          // uuid → bilhete
  let cbFimReal = false;
  let cbHookVivo = false, cbRespostas = 0, cbSemToken = false, cbErro = "";
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupCBData) {
      if (d.hook) cbHookVivo = true;
      if (typeof d.respostas === "number") cbRespostas = d.respostas;
      cbSemToken = !!d.semToken;
      cbErro = d.erro ? String(d.erro) : "";
      if (Array.isArray(d.bilhetes)) {
        for (const b of d.bilhetes) {
          if (!b || !b.id) continue;
          const ex = cbById.get(b.id);
          if (!ex || ex.aberta || !b.aberta) cbById.set(b.id, b);
        }
      }
      if (d.fim) cbFimReal = true;
    }
  });

  // Bilhetes da TIVO capturados pelo tv_inject.js (mundo MAIN) — as RESPOSTAS do proxy
  // /api/game/p/messagetosport com {name:"gethistory"}, já normalizadas pelo inject. A Tivo
  // NÃO pagina: uma única chamada devolve a conta inteira e a própria casa carimba `Count`,
  // então `tvFimReal` chega junto com a primeira lista completa (fim autoritativo, não teto de
  // tempo). `tvById` guarda 1 bilhete por ID — a versão RESOLVIDA vence a ABERTA, porque o
  // mesmo bilhete volta liquidado numa consulta posterior.
  const tvById = new Map();          // ID(string) → bilhete
  let tvFimReal = false;
  let tvHookVivo = false, tvRespostas = 0;   // autodiagnóstico
  // Teto da consulta: a lista da casa para num limite (50 na Betfast) e não tem "mostrar
  // mais". `tvTetoSuspeito` = tocou o teto · `tvTetoResolvido` = a varredura retroativa foi
  // até o fim e não havia mais nada · `tvAlemDoTeto` = ela trouxe histórico que a tela esconde.
  let tvTetoSuspeito = false, tvTetoResolvido = false, tvAlemDoTeto = false;
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupTVData) {
      if (d.hook) tvHookVivo = true;
      if (d.tetoSuspeito) tvTetoSuspeito = true;
      if (d.tetoResolvido) tvTetoResolvido = true;
      if (d.alemDoTeto) tvAlemDoTeto = true;
      if (typeof d.respostas === "number") tvRespostas = d.respostas;
      if (Array.isArray(d.tickets)) {
        const aberto = (t) => t.status === 5 || t.resultado === 0;
        // Espelha o `guardar` do tv_inject: CONTEÚDO vence esqueleto (bilhete que veio só com
        // o identificador). Sem isto o esqueleto ganhava por chegar primeiro — ele não parece
        // "aberto", então a regra resolvida-vence-aberta não o substituía (s198).
        const vazio = (t) => t.status == null && t.resultado == null && !(t.itens || []).length;
        for (const t of d.tickets) {
          if (!t || !t.id) continue;
          const ex = tvById.get(t.id);
          if (!ex) { tvById.set(t.id, t); continue; }
          if (vazio(t)) continue;
          if (vazio(ex) || (aberto(ex) && !aberto(t))) tvById.set(t.id, t);
        }
      }
      if (d.fim) tvFimReal = true;
    }
  });

  // Bilhetes da VAIDEBET capturados pelo vb_inject.js (mundo MAIN) — as respostas de
  // `POST …/WidgetReports/widgetExpandedBetHistory` (Altenar/BIA), já paginadas nas duas
  // abas pelo inject. O inject sobe o bilhete CRU (o JSON é nomeado e estável); quem
  // traduz status/esporte é o formatador abaixo + `casas/CASA_VAIDEBET.md`.
  const vbById = new Map();          // id(string) → bilhete cru
  let vbFimReal = false;
  let vbHookVivo = false, vbRespostas = 0;   // autodiagnóstico
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupVBData) {
      if (d.hook) vbHookVivo = true;
      if (typeof d.respostas === "number") vbRespostas = d.respostas;
      if (Array.isArray(d.bets)) {
        // Resolvida vence aberta (o inject já aplica; aqui é a mesma regra do lado do
        // content, porque as mensagens chegam intercaladas e a última não é a mais completa).
        for (const b of d.bets) {
          if (!b || b.id == null) continue;
          const k = String(b.id);
          const ex = vbById.get(k);
          if (ex && ex.status !== 0 && b.status === 0) continue;
          vbById.set(k, b);
        }
      }
      if (d.fim) vbFimReal = true;
    }
  });

  // Bilhetes da SPORTINGBET capturados pelo spb_inject.js (mundo MAIN) — as respostas de
  // `POST /pt-br/sports/api/mybets/betslips` (motor bwin/Entain), já paginadas nas duas abas
  // pelo inject. O inject sobe o bilhete CRU; quem traduz estado/esporte é o formatador
  // abaixo + `casas/CASA_SPORTINGBET.md`.
  const spbById = new Map();         // betSlipNumber(string) → bilhete cru
  let spbFimReal = false;
  let spbHookVivo = false, spbRespostas = 0;   // autodiagnóstico
  // Leituras passivas que o `AbortSignal` da casa matou. Nesta casa isso é o NORMAL (a SPA
  // aborta o fetch assim que consome a resposta), não defeito — quem traz o lote é o replay.
  // O número existe para o log não sugerir falha onde não há (s305).
  let spbAbortos = 0;
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupSPBData) {
      if (d.hook) spbHookVivo = true;
      if (typeof d.respostas === "number") spbRespostas = d.respostas;
      if (typeof d.abortos === "number") spbAbortos = d.abortos;
      if (Array.isArray(d.bets)) {
        // Resolvida vence aberta (o inject já aplica; aqui é a mesma regra do lado do
        // content, porque as mensagens chegam intercaladas e a última não é a mais completa).
        for (const b of d.bets) {
          if (!b || b.betSlipNumber == null) continue;
          const k = String(b.betSlipNumber);
          const ex = spbById.get(k);
          if (ex && ex.state !== "Open" && b.state === "Open") continue;
          spbById.set(k, b);
        }
      }
      if (d.fim) spbFimReal = true;
    }
  });

  // Bilhetes da LOTTU capturados pelo lt_inject.js (mundo MAIN) — motor NGBras. O inject
  // já ANEXA o detalhe (`events`) a cada bilhete, porque a lista da casa não traz seleção
  // nenhuma. Quem traduz estado/descrição é o formatador abaixo + `casas/CASA_LOTTU.md`.
  const ltByCode = new Map();        // code(string) → bilhete cru (+ events)
  let ltFimReal = false;
  let ltHookVivo = false, ltRespostas = 0;   // autodiagnóstico
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupLTData) {
      if (d.hook) ltHookVivo = true;
      if (typeof d.respostas === "number") ltRespostas = d.respostas;
      if (Array.isArray(d.bets)) {
        for (const b of d.bets) {
          if (!b || b.code == null) continue;
          const k = String(b.code);
          const ex = ltByCode.get(k);
          // Resolvida vence aberta E detalhe vence lista — perder o `events` já obtido
          // custaria outra chamada por item, que nesta casa é o recurso caro.
          if (ex) {
            if (ex.status !== "OPEN" && b.status === "OPEN") continue;
            if (Array.isArray(ex.events) && !Array.isArray(b.events)) {
              ltByCode.set(k, Object.assign({}, b, { events: ex.events }));
              continue;
            }
          }
          ltByCode.set(k, b);
        }
      }
      if (d.fim) ltFimReal = true;
    }
  });

  // Bilhetes da BETNACIONAL capturados pelo bnc_inject.js (mundo MAIN) — as RESPOSTAS de
  // GET /api/v2/all-bets (BFF prod-betnacional-bets.bet6.com.br), já AGRUPADAS por
  // ticket_id pelo inject (a API devolve PERNAS soltas: múltipla de 4 = 4 objetos com o
  // mesmo ticket_id). Mesmo modelo passivo + REPLAY ATIVO: o inject varre janelas de datas
  // para trás até secar — a casa não expôs um `more:false`, então o fim é "N janelas sem
  // bilhete novo". `bncById` guarda 1 bilhete por ticket_id — a versão RESOLVIDA
  // (statusId !== 0) vence a ABERTA (Pendente), porque o bilhete volta liquidado depois.
  const bncById = new Map();         // ticket_id → bilhete agrupado
  let bncFimReal = false;
  let bncHookVivo = false, bncRespostas = 0;   // autodiagnóstico (espelha KTO/Pinnacle)
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupBNCData) {
      if (d.hook) bncHookVivo = true;
      if (typeof d.respostas === "number") bncRespostas = d.respostas;
      if (Array.isArray(d.tickets)) {
        for (const t of d.tickets) {
          if (!t || !t.codigo) continue;
          const ex = bncById.get(t.codigo);
          if (ex && ex.statusId !== 0 && t.statusId === 0) continue;   // resolvida vence aberta
          bncById.set(t.codigo, t);
        }
      }
      if (d.fim) bncFimReal = true;
    }
  });

  // Bilhetes da PITACO capturados pelo pt_inject.js (mundo MAIN). Plataforma PRÓPRIA, falando
  // **gRPC-Web com protobuf binário** (`UiMyBetsService/GetUiMyBetsTabContent`) — o inject
  // decodifica os bytes e entrega objeto limpo. Modelo REPLAY PURO, e aqui isso não é escolha
  // de estilo: a página cancela o stream da própria resposta (`AbortController`), então o
  // `clone().arrayBuffer()` do hook morre com "The user aborted a request" em 100% das vezes.
  // O inject aprende url+headers e busca o dado ele mesmo, pedindo a lista INTEIRA num
  // `pageSize` grande — paginar por página perde bilhete nesta casa (ver o cabeçalho do
  // inject). `ptcById` guarda 1 bilhete por código; a versão RESOLVIDA vence a ABERTA.
  const ptcById = new Map();         // código(string) → bilhete
  let ptcFimReal = false;
  let ptcHookVivo = false, ptcRespostas = 0;   // autodiagnóstico (espelha KTO/Pinnacle)
  let ptcErro = "";                            // último erro do replay (401, teto, formato)
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupPTCData) {
      if (d.hook) ptcHookVivo = true;
      if (typeof d.respostas === "number") ptcRespostas = d.respostas;
      if (typeof d.erro === "string") ptcErro = d.erro;
      if (Array.isArray(d.bilhetes)) {
        const aberto = (b) => b.status === 1 || b.status === 2;
        for (const b of d.bilhetes) {
          if (!b || !b.ref) continue;
          const ex = ptcById.get(b.ref);
          if (!ex || (aberto(ex) && !aberto(b))) ptcById.set(b.ref, b);
        }
      }
      if (d.fim) ptcFimReal = true;
    }
  });

  // Bilhetes da BET365 capturados pelo b3_inject.js (mundo MAIN) — as RESPOSTAS de
  // /sportshistoryapi/summary + /confirmation (formato F|…), já parseadas pelo inject. Mesmo
  // modelo passivo + REPLAY ATIVO: o inject varre as duas listas (settled=1 resolvidas · settled=0
  // abertas) e busca o DETALHE de cada bilhete (jogo/mercado + código estável BR). `b3ById` guarda
  // 1 bilhete por bsid (chave da visão); o dedup final no backend é pelo código BR no texto.
  // `b3FimReal` = o inject terminou de varrer as listas e os detalhes → fim autoritativo.
  const b3ById = new Map();          // bsid(string) → bilhete mesclado (summary + confirmation)
  let b3FimReal = false;
  let b3Expandindo = false;          // o `b3_expand` está clicando "Mostrar Mais" AGORA (s279).
                                     // Sem isto o robô encerra no meio da expansão — ver o
                                     // reset dos dois no início de `roboBet365Passive`.
  let b3HookVivo = false;
  let b3Driver = null;               // {feitos,pulados,falhas} do driver de UI (autodiagnóstico)
  let b3MsgTick = 0;                 // carimbo da última mensagem do inject → progresso do driver
  let b3Retidos = 0;                 // bilhetes vistos SEM o `confirmation` → retidos, não sobem
                                     // (ver `b3Emissivel`; o aviso ao operador sai no `iniciarRobo`)
  // Um inject POR FRAME responde (a área de membros da Bet365 é outra origem, em iframe).
  // Guardar por `href` em vez de uma variável única: com 2 frames, o último a falar
  // sobrescreveria o contador do outro — o top diria 0 e apagaria as respostas do iframe.
  const b3PorFrame = new Map();      // href → { respostas, history, topo }
  const b3Soma = (campo) => { let n = 0; for (const f of b3PorFrame.values()) n += (f[campo] || 0); return n; };
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.__sharpenupB3Data) {
      b3MsgTick = Date.now();        // qualquer sinal do inject conta como "vivo" p/ o timeout
      if (d.hook) b3HookVivo = true;
      b3PorFrame.set(String(d.href || "?"), {
        respostas: typeof d.respostas === "number" ? d.respostas : 0,
        history: typeof d.history === "number" ? d.history : 0,
        topo: !!d.topo,
      });
      if (Array.isArray(d.bets)) {
        for (const t of d.bets) { if (t && t.bsid) b3ById.set(String(t.bsid), t); }
      }
      if (d.fim) b3FimReal = true;
      // `expandindo` é ESTADO, não contador: chega true a cada ping da expansão e false quando
      // ela acaba. Por isso o teste é `in`, e não a verdade do valor — `if (d.driver.expandindo)`
      // nunca conseguiria desligar a flag.
      if (d.driver && "expandindo" in d.driver) b3Expandindo = !!d.driver.expandindo;
      if (d.driver) b3Driver = d.driver;
    }
  });
  // Pede o acumulado + arranca o replay. Posta na própria window E em cada frame filho —
  // quem enxerga as chamadas da API é o inject dentro do iframe de `members.bet365.bet.br`,
  // e o postMessage do content só alcança a própria window. Cada inject repassa adiante.
  // `acao:"detalhar"` manda o inject abrir "Detalhes da Aposta" bilhete a bilhete — é o único
  // jeito de obter o código BR (só a página consegue chamar o /confirmation: o token
  // x-net-sync-term é exigido e rotaciona; provado na s178). `jaTem` = bsids já detalhados em
  // rodadas anteriores, p/ o driver pular e não pagar o clique de novo.
  function b3Pedir(dias, acao, jaTem) {
    const msg = { __sharpenupB3Req: true, dias: dias, acao: acao || "", jaTem: jaTem || [], saltos: 0 };
    try { window.postMessage(msg, "*"); } catch (e) {}
    for (let i = 0; i < window.frames.length && i < 24; i++) {
      try { window.frames[i].postMessage(msg, "*"); } catch (e) {}
    }
  }
  // ── "Resolver apostas abertas" (bet365, s382) ────────────────────────────────
  // Três saltos, e cada um existe por um motivo: o SERVIDOR sabe quais apostas estão
  // abertas (o content não tem sessão), o INJECT sabe falar com a casa (o content não
  // alcança a API), e o BACKGROUND tem o token da ponte (o content nunca vê o token).
  //
  // Nada aqui decide resultado. O content transporta.
  const B3_RESOLVER_TIMEOUT = 120000;   // teto de espera pelo inject (até 15 apostas × folga)

  function b3PedirResolver(alvos, controle) {
    return new Promise((resolve) => {
      let pronto = false;
      const fim = (v) => { if (!pronto) { pronto = true; window.removeEventListener("message", ouvir); resolve(v); } };
      // ⚠️ TODOS os frames respondem, e o que NÃO pode buscar responde primeiro (falha
      // na hora). Por isso a primeira resposta não serve: espera-se a do frame APTO — o
      // do `members`, único que enxerga a lista. A inapta fica guardada e só é usada se
      // nenhuma apta aparecer, senão o operador ficaria olhando um botão parado.
      let inapta = null, curto = null;
      const ouvir = (ev) => {
        const d = ev && ev.data;
        if (!d || !d.__sharpenupB3Resolver) return;
        if (d.apto === false) {
          inapta = d;
          if (!curto) curto = setTimeout(() => fim(inapta), 6000);
          return;
        }
        if (curto) clearTimeout(curto);
        fim(d);
      };
      window.addEventListener("message", ouvir);
      setTimeout(() => fim({ erro: "o robô não respondeu a tempo", encontrados: [] }), B3_RESOLVER_TIMEOUT);
      const msg = { __sharpenupB3Req: true, acao: "resolver",
                    pedido: { alvos: alvos, controle: controle }, saltos: 0 };
      try { window.postMessage(msg, "*"); } catch (e) {}
      for (let i = 0; i < window.frames.length && i < 24; i++) {
        try { window.frames[i].postMessage(msg, "*"); } catch (e) {}
      }
    });
  }

  /** `aplicar:false` = ENSAIO (o padrão). Devolve o relatório do servidor, ou `{erro}`. */
  // ⚠️ `chrome.runtime.sendMessage` LANÇA quando a extensão foi atualizada com a aba
  // aberta ("Extension context invalidated"): o código desta página ficou órfão do
  // service worker. Sem tratar, a promise rejeita, ninguém pega, e o botão fica parado no
  // último texto — foi o "Procurando na casa…" de 10 minutos que o tester viu.
  async function _aoFundo(msg) {
    try {
      return await chrome.runtime.sendMessage(msg);
    } catch (e) {
      const txt = String((e && e.message) || e);
      if (/context invalidated|receiving end does not exist/i.test(txt)) {
        return { ok: false, erro: "A extensão foi atualizada. Recarregue esta página (F5)." };
      }
      return { ok: false, erro: "Não consegui falar com a extensão: " + txt };
    }
  }

  async function b3ResolverAbertas(aplicar) {
    const r1 = await _aoFundo({ type: "RESOLVER_ABERTAS", fase: "alvos" });
    if (!r1 || !r1.ok) return { erro: (r1 && r1.erro) || "não consegui falar com a extensão" };
    const todas = (r1.dados && r1.dados.abertas) || [];
    // Aposta anterior ao carimbo não tem como ser procurada: ela NÃO some do relatório,
    // sai contada, para o operador saber por que ficou de fora.
    const alvos = todas.filter((a) => a.aposta_em);
    if (!alvos.length) {
      return { nada: true, abertas: todas.length, semCarimbo: todas.length,
               conta: r1.dados && r1.dados.conta };
    }
    const resp = await b3PedirResolver(alvos.map((a) => a.aposta_em), r1.dados.controle);
    if (resp.erro && !(resp.encontrados || []).length) return { erro: resp.erro };
    // ⚠️ `confiavel:false` NÃO é detalhe: significa que "não achei" pode ser a casa ter
    // parado de responder, e não a aposta seguir aberta. Vai adiante para o relatório e
    // quem escreve na tela é obrigado a dizer isso.
    const r2 = await _aoFundo({
      type: "RESOLVER_ABERTAS", fase: "aplicar",
      encontrados: resp.encontrados || [], aplicar: !!aplicar,
    });
    if (!r2 || !r2.ok) return { erro: (r2 && r2.erro) || "não consegui aplicar" };
    return Object.assign({}, r2.dados, {
      confiavel: !!resp.confiavel, mecanismo: resp.mecanismo || "",
      chamadas: resp.chamadas, msCasa: resp.ms, janelaCega: !!resp.janelaCega,
      semCarimbo: todas.length - alvos.length,
    });
  }

  // Memória do DETALHE já obtido, por bsid: { code, da, legs }. Guarda o CONTEÚDO, não só a
  // marca de "já visto" — pular o clique sem ter o código faria o bilhete sair com
  // `[Código: ]` vazio e sem mercado/liga na 2ª rodada, e o UPSERT trocaria dado bom por pior.
  // Só entra quem foi capturado RESOLVIDO: bilhete detalhado enquanto aberto pode virar
  // cashout, e o bloco "Encerrar Aposta" só aparece no confirmation depois que ele resolve.
  const B3_MEM = "b3Detalhes";
  const B3_MEM_MAX = 3000;
  async function b3Lembrados() {
    try {
      const c = await chrome.storage.local.get([B3_MEM]);
      return (c[B3_MEM] && typeof c[B3_MEM] === "object") ? c[B3_MEM] : {};
    } catch (e) { return {}; }
  }
  async function b3Lembrar(novos) {
    try {
      const mapa = await b3Lembrados();
      for (const k in novos) mapa[k] = novos[k];
      const chaves = Object.keys(mapa);
      if (chaves.length > B3_MEM_MAX) {                       // poda os mais antigos
        for (const k of chaves.slice(0, chaves.length - B3_MEM_MAX)) delete mapa[k];
      }
      await chrome.storage.local.set({ [B3_MEM]: mapa });
    } catch (e) {}
  }

  function bladeSVG(w, h) {
    return '<svg viewBox="40 10 40 100" width="' + w + '" height="' + h + '" style="pointer-events:none">' +
      '<defs><linearGradient id="sharpenupBladeGrad" x1="60" y1="16" x2="60" y2="104" gradientUnits="userSpaceOnUse">' +
      '<stop offset="0" stop-color="#5BA9FF"></stop><stop offset="1" stop-color="#1E7CF0"></stop></linearGradient></defs>' +
      '<path d="M60 16 L60 90 L42 104 Z" fill="url(#sharpenupBladeGrad)"></path>' +
      '<path d="M60 16 L78 104 L60 90 Z" fill="#333B45"></path></svg>';
  }

  // ── FAB ─────────────────────────────────────────────────────────────────────
  function ensureFab(modo) {
    fabModo = modo;
    if (fab) { fab.title = modo === "texto" ? "SharpenUp — copiar bilhetes (robô)" : "SharpenUp — capturar"; return; }
    fab = document.createElement("div");
    fab.title = modo === "texto" ? "SharpenUp — copiar bilhetes (robô)" : "SharpenUp — capturar";
    S(fab, {
      position: "fixed", right: "22px", bottom: "22px", width: "52px", height: "52px",
      "border-radius": "50%", background: "linear-gradient(160deg,#161C24,#0B0E13)",
      border: "1px solid rgba(255,255,255,0.10)", display: "grid", "place-items": "center",
      cursor: "grab", "box-shadow": "0 8px 22px rgba(0,0,0,.5)", "z-index": Z,
      opacity: "0.62", transition: "opacity .18s, transform .18s, box-shadow .18s, border-color .18s",
      "touch-action": "none", "user-select": "none",
    });
    fab.innerHTML = bladeSVG(13, 29) +
      '<span style="position:absolute;right:-4px;top:-4px;width:16px;height:16px;border-radius:50%;' +
      'background:' + AZUL + ';border:2px solid #0B0E13;box-shadow:0 0 8px rgba(46,139,255,.7);' +
      'display:grid;place-items:center;pointer-events:none">' +
      '<svg viewBox="0 0 24 24" width="9" height="9" fill="none" stroke="#04101F" stroke-width="3.4" ' +
      'stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V5M6 11l6-6 6 6"></path></svg></span>';

    let arr = false, mv = false, sx = 0, sy = 0, ox = 0, oy = 0;
    fab.addEventListener("pointerenter", () => { if (!arr) fabHover(true); });
    fab.addEventListener("pointerleave", () => { if (!arr) fabHover(false); });
    fab.addEventListener("pointerdown", (e) => {
      arr = true; mv = false; S(fab, { cursor: "grabbing" });
      const r = fab.getBoundingClientRect(); ox = r.left; oy = r.top; sx = e.clientX; sy = e.clientY;
      try { fab.setPointerCapture(e.pointerId); } catch (_) {}
    });
    fab.addEventListener("pointermove", (e) => {
      if (!arr) return;
      const dx = e.clientX - sx, dy = e.clientY - sy;
      if (Math.abs(dx) > 2 || Math.abs(dy) > 2) mv = true;
      const w = fab.offsetWidth, h = fab.offsetHeight;
      const x = Math.max(6, Math.min(ox + dx, innerWidth - w - 6));
      const y = Math.max(6, Math.min(oy + dy, innerHeight - h - 6));
      S(fab, { left: x + "px", top: y + "px", right: "auto", bottom: "auto" });
    });
    fab.addEventListener("pointerup", () => {
      if (!arr) return; arr = false; S(fab, { cursor: "grab" });
      if (mv) return;
      if (fabModo === "texto") iniciarRobo();
      else chrome.storage.local.set({ frameAtivo: true, frameCount: 0 });
    });
    document.documentElement.appendChild(fab);
  }
  function fabHover(on) {
    if (!fab) return;
    S(fab, {
      opacity: on ? "1" : "0.62", transform: on ? "scale(1.08)" : "none",
      "border-color": on ? "rgba(46,139,255,0.55)" : "rgba(255,255,255,0.10)",
      "box-shadow": on ? "0 10px 30px rgba(0,0,0,.55),0 0 0 4px rgba(46,139,255,.14)" : "0 8px 22px rgba(0,0,0,.5)",
    });
  }
  function removeFab() { if (fab) { fab.remove(); fab = null; } }

  // ── Desenho da região (1ª vez, modo print) ──────────────────────────────────
  function ensureDraw() {
    if (drawRoot) return;
    let dsx = 0, dsy = 0, drawing = false;
    drawRoot = document.createElement("div");
    S(drawRoot, { position: "fixed", inset: "0", "z-index": Z, cursor: "crosshair",
      background: "rgba(10,15,25,0.28)", "user-select": "none" });
    const db = document.createElement("div");
    S(db, { position: "fixed", border: "2px solid " + AZUL, "border-radius": "3px",
      "box-shadow": "0 0 0 9999px rgba(10,15,25,0.45)", display: "none", "pointer-events": "none" });
    drawRoot.appendChild(db);
    const dica = document.createElement("div");
    dica.textContent = "Arraste para enquadrar o bilhete · Esc cancela";
    S(dica, { position: "fixed", top: "16px", left: "50%", transform: "translateX(-50%)",
      background: "#0E1524", color: "#E6ECF5", font: "13px/1.4 system-ui,sans-serif",
      padding: "8px 14px", "border-radius": "8px", border: "1px solid rgba(46,139,255,0.55)",
      "pointer-events": "none", "z-index": Z });
    drawRoot.appendChild(dica);

    const pos = (x, y, w, h) => S(db, { left: x + "px", top: y + "px", width: w + "px", height: h + "px" });
    drawRoot.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return; drawing = true; dsx = e.clientX; dsy = e.clientY;
      pos(dsx, dsy, 0, 0); S(db, { display: "block" }); e.preventDefault();
    });
    drawRoot.addEventListener("pointermove", (e) => {
      if (!drawing) return;
      pos(Math.min(dsx, e.clientX), Math.min(dsy, e.clientY), Math.abs(e.clientX - dsx), Math.abs(e.clientY - dsy));
    });
    drawRoot.addEventListener("pointerup", () => {
      if (!drawing) return; drawing = false;
      const r = db.getBoundingClientRect();
      if (r.width < 12 || r.height < 12) { S(db, { display: "none" }); return; }
      chrome.storage.local.set({ frameRect: { left: r.left, top: r.top, width: r.width, height: r.height } });
    });
    const onKey = (e) => { if (e.key === "Escape") chrome.storage.local.set({ frameAtivo: false }); };
    document.addEventListener("keydown", onKey, true);
    drawRoot._cleanup = () => document.removeEventListener("keydown", onKey, true);
    document.documentElement.appendChild(drawRoot);
  }
  function removeDraw() { if (drawRoot) { if (drawRoot._cleanup) drawRoot._cleanup(); drawRoot.remove(); drawRoot = null; } }

  // ── Moldura fixa (modo print) ────────────────────────────────────────────────
  function ensureFrame(rect, count) {
    rectAtual = { left: rect.left, top: rect.top, width: rect.width, height: rect.height };
    if (frame) { atualizarContador(count); reposicionar(); return; }

    frame = document.createElement("div");
    S(frame, { position: "fixed", inset: "0", "pointer-events": "none", "z-index": Z });
    box = document.createElement("div");
    S(box, { position: "fixed", border: "2px solid " + AZUL, "border-radius": "3px",
      "box-shadow": "0 0 0 1px rgba(0,0,0,.35)", "pointer-events": "none",
      transition: "border-color .15s", "box-sizing": "border-box" });
    frame.appendChild(box);

    toolbar = document.createElement("div");
    S(toolbar, { position: "fixed", display: "inline-flex", "align-items": "center", gap: "4px",
      background: "#0E1524", border: "1px solid rgba(46,139,255,0.5)", "border-radius": "10px",
      padding: "4px 4px 4px 8px", "box-shadow": "0 8px 22px rgba(0,0,0,.5)", "pointer-events": "auto",
      cursor: "grab", "z-index": Z, font: "12px/1 system-ui,sans-serif", color: "#E6ECF5",
      "user-select": "none", "white-space": "nowrap" });
    const snap = botao(
      '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#04101F" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"></path><circle cx="12" cy="13" r="4"></circle></svg><b style="margin-left:5px">Snap</b>',
      { background: AZUL, color: "#04101F", padding: "7px 12px", "font-weight": "700" });
    const cnt = document.createElement("span");
    cnt.id = "su-cnt";
    S(cnt, { "font-family": "ui-monospace,monospace", "font-size": "11px", color: "#7FB2FF", padding: "0 6px" });
    const redraw = botao(
      '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 1 0 3-6.7L3 8"></path><path d="M3 3v5h5"></path></svg>',
      { background: "transparent", color: "#9AA6B6", padding: "7px 8px" }, "Redesenhar");
    const fechar = botao(
      '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6L6 18M6 6l12 12"></path></svg>',
      { background: "transparent", color: "#9AA6B6", padding: "7px 8px" }, "Fechar");
    toolbar.appendChild(snap); toolbar.appendChild(cnt); toolbar.appendChild(redraw); toolbar.appendChild(fechar);
    frame.appendChild(toolbar);

    handle = document.createElement("div");
    S(handle, { position: "fixed", width: "16px", height: "16px", background: AZUL,
      border: "2px solid #0B0E13", "border-radius": "4px", "pointer-events": "auto",
      cursor: "nwse-resize", "z-index": Z });
    frame.appendChild(handle);

    snap.addEventListener("click", dispararSnap);
    redraw.addEventListener("click", () => chrome.storage.local.remove("frameRect"));
    fechar.addEventListener("click", () => chrome.storage.local.set({ frameAtivo: false }));
    [snap, redraw, fechar].forEach((b) => b.addEventListener("pointerdown", (e) => e.stopPropagation()));

    arrastarBarra(); redimensionar();
    document.documentElement.appendChild(frame);
    atualizarContador(count); reposicionar();
  }

  function botao(html, estilos, titulo) {
    const b = document.createElement("button");
    b.innerHTML = html; if (titulo) b.title = titulo;
    S(b, Object.assign({ border: "none", "border-radius": "7px", cursor: "pointer",
      display: "inline-flex", "align-items": "center", "font-family": "inherit", "font-size": "12px" }, estilos));
    return b;
  }
  function reposicionar() {
    if (!box) return;
    const r = rectAtual;
    S(box, { left: r.left + "px", top: r.top + "px", width: r.width + "px", height: r.height + "px" });
    let ty = r.top - 44; if (ty < 6) ty = r.top + 6;
    S(toolbar, { left: Math.max(6, r.left) + "px", top: ty + "px" });
    S(handle, { left: (r.left + r.width - 8) + "px", top: (r.top + r.height - 8) + "px" });
  }
  function atualizarContador(count) {
    const el = document.getElementById("su-cnt");
    if (el) el.textContent = (count || 0) + " enviado" + ((count || 0) === 1 ? "" : "s");
  }
  function arrastarBarra() {
    let a = false, sx = 0, sy = 0, ol = 0, ot = 0;
    toolbar.addEventListener("pointerdown", (e) => {
      if (e.target.closest("button")) return;
      a = true; sx = e.clientX; sy = e.clientY; ol = rectAtual.left; ot = rectAtual.top;
      S(toolbar, { cursor: "grabbing" }); try { toolbar.setPointerCapture(e.pointerId); } catch (_) {} e.preventDefault();
    });
    toolbar.addEventListener("pointermove", (e) => {
      if (!a) return;
      rectAtual.left = Math.max(0, Math.min(ol + (e.clientX - sx), innerWidth - rectAtual.width));
      rectAtual.top = Math.max(0, Math.min(ot + (e.clientY - sy), innerHeight - rectAtual.height));
      reposicionar();
    });
    toolbar.addEventListener("pointerup", () => { if (!a) return; a = false; S(toolbar, { cursor: "grab" }); salvarRect(); });
  }
  function redimensionar() {
    let a = false;
    handle.addEventListener("pointerdown", (e) => { a = true; try { handle.setPointerCapture(e.pointerId); } catch (_) {} e.preventDefault(); e.stopPropagation(); });
    handle.addEventListener("pointermove", (e) => {
      if (!a) return;
      rectAtual.width = Math.max(40, Math.min(e.clientX - rectAtual.left, innerWidth - rectAtual.left));
      rectAtual.height = Math.max(40, Math.min(e.clientY - rectAtual.top, innerHeight - rectAtual.top));
      reposicionar();
    });
    handle.addEventListener("pointerup", () => { if (!a) return; a = false; salvarRect(); });
  }
  function salvarRect() {
    chrome.storage.local.set({ frameRect: { left: rectAtual.left, top: rectAtual.top, width: rectAtual.width, height: rectAtual.height } });
  }
  function dispararSnap() {
    if (capturando || !rectAtual) return;
    capturando = true;
    S(frame, { visibility: "hidden" });
    requestAnimationFrame(() => requestAnimationFrame(() => {
      chrome.runtime.sendMessage({ type: "CAPTURAR_REGIAO",
        rect: { x: rectAtual.left, y: rectAtual.top, width: rectAtual.width, height: rectAtual.height },
        vw: innerWidth, vh: innerHeight });
    }));
    clearTimeout(safety);
    safety = setTimeout(() => fimCaptura(false), 6000);
  }
  function fimCaptura(ok) {
    clearTimeout(safety); capturando = false;
    if (frame) S(frame, { visibility: "visible" });
    if (ok) {
      chrome.storage.local.get("frameCount").then(({ frameCount }) => chrome.storage.local.set({ frameCount: (frameCount || 0) + 1 }));
      if (box) { S(box, { "border-color": VERDE }); setTimeout(() => box && S(box, { "border-color": AZUL }), 350); }
    }
  }
  function removeFrame() {
    if (frame) { frame.remove(); frame = box = toolbar = handle = null; }
    capturando = false; clearTimeout(safety);
  }

  // ── Robô de texto (modo Betano) ──────────────────────────────────────────────
  const esDoc = (el) => el === document.scrollingElement || el === document.documentElement || el === document.body;
  const sTop = (el) => esDoc(el) ? (window.scrollY || document.documentElement.scrollTop) : el.scrollTop;
  const sMax = (el) => esDoc(el) ? (document.documentElement.scrollHeight - innerHeight) : (el.scrollHeight - el.clientHeight);
  const sClient = (el) => esDoc(el) ? innerHeight : el.clientHeight;
  const sTo = (el, y) => { if (esDoc(el)) scrollTo(0, y); else el.scrollTop = y; };

  function acharScroll() {
    let best = document.scrollingElement || document.documentElement;
    let score = best.scrollHeight - best.clientHeight;
    document.querySelectorAll("*").forEach((el) => {
      const ov = getComputedStyle(el).overflowY;
      if (ov !== "auto" && ov !== "scroll") return;
      const diff = el.scrollHeight - el.clientHeight;
      if (diff > score && el.clientHeight > 200) { best = el; score = diff; }
    });
    return best;
  }
  // Acha o maior grupo de elementos "irmãos parecidos" com texto médio = os cartões.
  function acharCards(root) {
    const scope = esDoc(root) ? document.body : root;
    const grupos = new Map();
    scope.querySelectorAll("*").forEach((el) => {
      const t = (el.innerText || "").trim();
      if (t.length < 40 || t.length > 3000) return;
      const cls = (typeof el.className === "string" ? el.className.trim().split(/\s+/)[0] : "") || "";
      const sig = el.tagName + "." + cls;
      if (!grupos.has(sig)) grupos.set(sig, []);
      grupos.get(sig).push(el);
    });
    let best = null, n = 0;
    grupos.forEach((arr) => { if (arr.length >= 3 && arr.length > n) { best = arr; n = arr.length; } });
    return best;
  }

  // Datas em pt-BR: "28/06/2026", "28/06/26", "28 de jun. de 2026", "28 de junho de 2026".
  const _MESES = { jan: 0, fev: 1, mar: 2, abr: 3, mai: 4, jun: 5, jul: 6, ago: 7, set: 8, out: 9, nov: 10, dez: 11 };
  function parseDatas(txt) {
    const out = [];
    let m;
    const re1 = /(\d{1,2})\/(\d{1,2})\/(\d{2,4})/g;
    while ((m = re1.exec(txt))) {
      let y = +m[3]; if (y < 100) y += 2000;
      const ts = Date.UTC(y, +m[2] - 1, +m[1]);
      if (!isNaN(ts)) out.push(ts);
    }
    const re2 = /(\d{1,2})\s+de\s+([a-zç]{3,})\.?\s+de\s+(\d{4})/g;
    while ((m = re2.exec(txt))) {
      const mes = _MESES[m[2].slice(0, 3)];
      if (mes !== undefined) out.push(Date.UTC(+m[3], mes, +m[1]));
    }
    return out;
  }

  async function iniciarRobo() {
    if (roboRodando) return;
    roboRodando = true;
    const painel = criarPainelRobo();
    let parar = false;
    painel.btnParar.onclick = () => { parar = true; };

    // Parada do robô: janela de N dias (look-back) OU até o ID do último bilhete
    // já extraído (copiar dele pra cima). Defensivo: sem data reconhecida, a janela
    // não corta → rola até o fim. Custo: o backend dedupa por ID antes da IA.
    const cfg = await chrome.storage.local.get(["lookbackDias", "casa", "stopId", "bfQtd", "bfDias", "bfFull",
                                                "parceiro", "dono", "horizonteServidor"]);
    // 7.6 (s460): a janela é a MAIOR entre a do usuário e a que o servidor calcula para esta
    // conta (dias desde a última leitura gravada, `horizonte_dias` do /captura/validar). Quem
    // volta depois de 3 meses capturava 30 dias e perdia os do meio. Só vale o número da MESMA
    // casa e conta pareadas, e lido há menos de 12 h (o popup o grava ao validar a sessão).
    const hz = cfg.horizonteServidor;
    const hzDias = (hz && hz.casa === cfg.casa && hz.parceiro === cfg.parceiro &&
                    Date.now() - (hz.ts || 0) < 12 * 3600000) ? Number(hz.dias) || 0 : 0;
    const N = Math.max(1, Number(cfg.lookbackDias) || 30, hzDias);
    const cutoff = Date.now() - N * 86400000;
    const pisoSanidade = cutoff - 730 * 86400000;
    // ⚠ `cfg.casa` é o NOME DE EXIBIÇÃO que o backend devolveu no pareamento ("Jogo de Ouro"),
    // não a chave do `_CASA_DISPLAY` ("JOGODEOURO"). Os ramos abaixo comparam com a chave em
    // minúsculas, então o espaço TEM de sair aqui — senão a casa de nome composto não casa
    // ramo nenhum e cai no `roboScroll` genérico **em silêncio**: na s256 a Jogo de Ouro
    // raspou o RODAPÉ INSTITUCIONAL do site (9 blocos de texto separados por linha em branco)
    // e mandou para a IA como se fossem bilhetes. Até então toda casa de robô tinha nome de
    // uma palavra só e o `.toLowerCase()` sozinho bastava — a mesma classe de defeito que
    // deixou o botão "Conectar" morto no `index.html`.
    // Sem espaço E sem ponto: `Sportsbet.io` (s428) é a 1ª casa com ponto no nome, e as chaves
    // do sistema são alfanuméricas (`SPORTSBETIO`). O ramo e o diagnóstico usam `sportsbetio`.
    const casa = (cfg.casa || "").toLowerCase().replace(/[\s.]+/g, "");
    const ctx = {
      cutoff, pisoSanidade,
      stopId: (cfg.stopId || "").trim().toUpperCase(),
      parar: () => parar,
      painel,
      // Nome de EXIBIÇÃO da casa, para log e toast do operador. Existe por causa das casas
      // espelho: quem compartilha inject e formatador compartilhava a mensagem também, e o
      // operador na Betboo lia "a SportingBet devolveu estado…" (s372). O `diag` já
      // resolvia isso com a chave `nome`; aqui é o mesmo cuidado, fora do diag.
      nomeCasa: cfg.casa || "",
    };
    // Betfair: histórico ILIMITADO (não corta como a Betano) → freio por QUANTIDADE
    // (padrão 100) + dias opcional + "varrer conta inteira". A lista é por POSTAGEM
    // (a resolução fica fora de ordem), então quantidade é o freio previsível.
    if (casa === "betfair") {
      ctx.varrerTudo = !!cfg.bfFull;
      ctx.qtdMax = ctx.varrerTudo ? 0 : Math.max(1, Number(cfg.bfQtd) || 100);   // 0 = sem limite
      const dias = Number(cfg.bfDias);
      ctx.bfCutoff = (!ctx.varrerTudo && cfg.bfDias && dias > 0) ? (Date.now() - dias * 86400000) : -Infinity;
    }

    let blocos;
    if (casa === "superbet") {
      // Modo passivo (rola + lê o JSON que a página recebe). Se nada foi capturado
      // (sb_inject inativo), cai no modo clique/DOM.
      blocos = await roboSuperbetPassive(ctx);
      if (!blocos.length) { console.log("[SharpenUp] nada capturado da API → modo clique"); blocos = await roboSuperbet(ctx); }
    } else if (casa === "bet365") {
      // Passivo + detalhe por rota (b3_inject): dado exato via /sportshistoryapi (código BR
      // estável, resultado, data de encerramento, jogo/mercado). A API é a ÚNICA fonte — sem
      // fallback de DOM (raspava .myb-SettledBetItem sem código nem data; removido s182). Vazia =
      // aba do Histórico não aberta ou hook não injetado (recarregue a página com Ctrl+Shift+R).
      blocos = await roboBet365Passive(ctx);
    } else if (casa === "betesporte") {
      blocos = await roboBetesportePassive(ctx);
    } else if (casa === "betano") {
      blocos = await roboBetanoPassive(ctx);
      // Rede de segurança: se a API não trouxe NADA (aba aberta antes da extensão →
      // 1ª página perdida), cai no robô de texto atual — nunca fica pior que hoje.
      if (!blocos.length && !bnById.size) {
        console.log("[SharpenUp] Betano: API vazia → fallback texto");
        blocos = await roboScroll(ctx);
      }
    } else if (casa === "betfair") {
      // Passivo puro (bf_inject): dado exato com betId + settledDate. SEM fallback de
      // scrape DOM — a lista HTML da Betfair não tem data nem ID, scrape seria pior que
      // não enviar. API vazia (aba aberta antes da extensão) → o iniciarRobo avisa "nada
      // coletado"; basta recarregar a página da Betfair e rodar de novo.
      blocos = await roboBetfairPassive(ctx);
    } else if (casa === "pinnacle") {
      // Passivo + replay ativo (pn_inject): dado exato com id, das duas abas de uma vez
      // (Decidido na janela de dias + Não decidido inteira). SEM fallback de scrape DOM — a
      // tabela é a mesma resposta JSON que já lemos; scrape só perderia precisão. API vazia
      // (nenhum /wager-filter disparou) → o autodiagnóstico avisa; basta abrir a tela
      // "Minhas Apostas" e rodar de novo.
      blocos = await roboPinnaclePassive(ctx);
    } else if (casa === "kto") {
      // Passivo puro (kto_inject, API Kambi). SEM fallback de texto: o roboScroll genérico
      // NÃO serve para a KTO — a lista não tem linha em branco entre cupons, então o
      // innerText virava um bloco só (menu + rodapé + ~140 bilhetes) e a IA perdia o resto.
      blocos = await roboKTOPassive(ctx);
    } else if (casa === "stake") {
      // Passivo + replay paginado (stk_inject). A Stake roda a MESMA Kambi da KTO, mas atrás
      // de um REST próprio (`POST /restapi/v1/betslip/history`) — vocabulário de mercado
      // igual, embalagem diferente. Por isso ela NÃO é casa espelho da KTO na captura: ganha
      // inject e formatador próprios (ao contrário de Betfast/Tivo e Betboom/Jonbet, que
      // compartilham o motor inteiro).
      //
      // A lista vem de 10 em 10 por botão "Próxima"; o inject repagina por `range_start` até
      // `next_page_exists:false`. SEM fallback de texto: os cards ficam num grid de 3 colunas,
      // sem linha em branco entre bilhetes, então o roboScroll genérico viraria um bloco só e
      // a IA perderia o resto em silêncio (lição da KTO, s192).
      blocos = await roboSTKPassive(ctx);
    } else if (casa === "bolsadeaposta" || casa === "betbra") {
      // DUAS CASAS, UMA PLATAFORMA (s343). A Betbra é a Bolsa de Aposta com outra marca:
      // as ROTAS DA CASCA são as mesmas (`/b/exchange` · `/fbook`), os dois injects derivam
      // o endereço de `location` e os formatadores são os mesmos. Por isso ela entra aqui em
      // vez de ganhar inject próprio — duplicar criaria dois lugares para corrigir a mesma
      // armadilha, e a do `MappedSelections` já mostrou que uma delas ficaria para trás.
      // Diferenças medidas, todas absorvidas sem código condicional: o Exchange responde em
      // `mexchange.` SEM número (a Bolsa é `mexchange2.`) e as séries de código são por
      // casa, não por plataforma (7–8 dígitos aqui, 9 na Bolsa).
      //
      // DOIS AMBIENTES NUMA CASA SÓ. O Exchange e o Sportsbook são plataformas diferentes,
      // em iframes de origens diferentes, e **só um deles está no DOM por vez** — o iframe
      // que existe é o da tela em que o operador está. Sem tratar isso, "capturar tudo"
      // viraria "visite as duas telas e clique duas vezes", que é o tipo de passo que se
      // esquece e faz metade do histórico sumir sem ninguém notar.
      //
      // Por isso o robô MONTA o ambiente que falta num iframe oculto — apontando para a ROTA
      // DA CASCA (`/b/exchange` · `/fbook`), não para o host do ambiente. Quem sabe montar
      // cada um, com a sessão que ele exige, é a casca; os hosts internos são versionados
      // (`mexchange2.` · `prod20454-176166000.msjxk.com`) e não são nossos para adivinhar.
      //
      // O HORIZONTE deixou de ser 3 anos fixos (s351) — ver `_bolsaHorizonte`. E os dois
      // ambientes passaram a rodar em PARALELO: são iframes independentes, com endpoints
      // independentes, e esperar um para começar o outro somava duas esperas de desistência
      // (20 s cada) que podiam acontecer ao mesmo tempo.
      const horiz = await _bolsaHorizonte(casa, N);
      _bolsaEstado(ctx, "preparando os 2 ambientes…");
      const montados = await _bolsaMontarFaltantes();
      try {
        _bolsaEstado(ctx, "varrendo " + horiz.rotulo + "…");
        const [ex, sb] = await Promise.all([roboBDAPassive(ctx, horiz), roboBDSPassive(ctx, horiz)]);
        blocos = ex.concat(sb);
        await _bolsaCarimbar(casa, ctx);
      } finally {
        for (const f of montados) { try { f.remove(); } catch (e) {} }
      }
    } else if (casa === "novibet") {
      // REPLAY PURO (nv_inject) — o passivo é impossível, como na Pitaco. Plataforma própria
      // da casa (gateway BlueBrown), sem parentesco com Altenar/BetBy/Kambi/BetConstruct.
      //
      // Três razões independentes, todas medidas ao vivo:
      // (1) A página é Angular e ABORTA o próprio request ao desinscrever — o
      //     `clone().text()` da resposta morre com "The user aborted a request.". Não há
      //     resposta para ler passivamente; o inject aprende url+headers e busca ele mesmo.
      // (2) A tela pede ~24h (`dateFrom`/`dateTo` do filtro do painel).
      // (3) A tela pede só as FECHADAS (`result:2`).
      // Sem o replay a captura pegaria 11 bilhetes de 42 — e nenhuma aposta em aberto. Ele
      // pede os 12 meses que a casa serve, com `result:null`, que devolve tudo numa chamada.
      //
      // SEM fallback de texto: os cards ficam colados no painel lateral, sem linha em
      // branco entre bilhetes, então o roboScroll genérico viraria um bloco só e a IA
      // perderia o resto em silêncio (lição da KTO, s192).
      blocos = await roboNVPassive(ctx);
    } else if (casa === "betão" || casa === "betao" || casa === "r7" || casa === "7games") {
      // PASSIVO + REPLAY (rg_inject) — motor **Rogue**, TRÊS casas espelho num inject só
      // (s335). Plataforma própria servida do domínio da casa, como a Novibet: não é
      // Altenar/BIA, não é BetBy, não é Kambi, não é BetConstruct.
      //
      // ⚠ `"betão"` E `"betao"` estão os dois aqui de propósito. O `casa` acima é o NOME DE
      // EXIBIÇÃO em minúsculas, e o display desta casa tem til (`Betão`); a chave do
      // `_CASA_DISPLAY` não tem (`BETAO`). Aceitar só uma das formas é exatamente o defeito
      // silencioso da Jogo de Ouro (s256): a casa não casa ramo nenhum, cai no `roboScroll`
      // genérico e raspa o rodapé institucional do site como se fossem bilhetes.
      //
      // Aqui o passivo FUNCIONA (o `clone().text()` resolve, ao contrário de Novibet/Pitaco/
      // SportingBet), mas sozinho ele quase não entrega: A TELA ABRE EM "ÚLT. 24 HORAS" com
      // `take=10`. No recon, o filtro de 30 dias do Betão devolvia `PurchasesCount: 0` numa
      // conta com 9 bilhetes. O replay alarga para 36 meses e pede `status=all`, que traz
      // abertas e liquidadas de uma vez.
      //
      // SEM fallback de texto: os cards ficam colados na lista, sem linha em branco garantida
      // entre bilhetes, então o roboScroll genérico viraria um bloco só e a IA perderia o
      // resto em silêncio (lição da KTO, s192).
      blocos = await roboRGPassive(ctx);
    } else if (casa === "1xbet" || casa === "sapphirebet" || casa === "paripesa" || casa === "megapari" || casa === "1xbit" || casa === "melbet") {
      // As espelho (s391; 1xBit na s399; MelBet na s420) caem aqui: MESMO endpoint e MESMO JSON da 1xBet, só o
      // caminho muda (`/bethistory-api/Web/`), e o `RX` do x1_inject casa os dois.
      // PASSIVO + REPLAY (x1_inject). Plataforma própria da casa (app Vue, API em
      // `/service/`), sem parentesco com Altenar/BetBy/Kambi/BetConstruct/BlueBrown.
      //
      // Aqui o passivo FUNCIONA — o `clone().text()` resolve limpo (34 de 34 no recon), ao
      // contrário de Pitaco e Novibet. Ainda assim o replay é obrigatório, por um motivo só,
      // medido: A TELA PEDE UMA JANELA FIXA DE ~5,2 DIAS e reconsulta essa MESMA janela a
      // cada ~5 segundos, para sempre. Um passivo perfeito pegaria 91 bilhetes de 95 e
      // pareceria completo — o replay alarga para 12 meses.
      //
      // Não há paginação nesta casa (sem `skip`/`page`/cursor): o replay escala o `Count` até
      // o lote alcançar o `BetsSummaryInfo.Count`, que é fim autoritativo DE VERDADE — não
      // muda com o tamanho pedido (medido: `Count:10` devolve 10 e segue dizendo 95).
      //
      // SEM fallback de texto: os cards da lista ficam colados, sem linha em branco entre
      // bilhetes, e o roboScroll genérico viraria um bloco só (lição da KTO, s192).
      blocos = await robo1XPassive(ctx);
    } else if (casa === "pitaco") {
      // Replay puro (pt_inject) sobre gRPC-Web/protobuf binário — plataforma própria da casa,
      // sem parentesco com Altenar/BetBy/Kambi/BetConstruct. Duas particularidades desta casa:
      //
      // (1) O passivo é IMPOSSÍVEL aqui: a página cancela o stream da própria resposta, e o
      //     `clone().arrayBuffer()` do hook morre com "The user aborted a request" (5 de 5 na
      //     medição). Quem busca o dado é o replay, sempre.
      // (2) O robô NÃO pagina: pede a lista inteira num `pageSize` grande. Paginar por página
      //     perde bilhete — a página 3 repete a 1 e a varredura vê 31 códigos onde há 49.
      //
      // SEM fallback de texto: os cards ficam colados, sem linha em branco entre bilhetes, e o
      // roboScroll genérico viraria um bloco só (lição da KTO, s192).
      //
      // A casa é a antiga "Rei do Pitaco"; a grafia foi unificada no banco na s270, então só
      // `Pitaco` chega aqui — o backend não devolve mais o nome velho no pareamento.
      blocos = await roboPTCPassive(ctx);
    } else if (casa === "betnacional") {
      // Passivo + replay por janelas de datas (bnc_inject). A lista da página só cobre a
      // janela exibida (~8 dias); o inject varre janelas para trás até secar. SEM fallback
      // de texto: os cards da BetNacional não têm linha em branco garantida entre bilhetes,
      // então o roboScroll genérico viraria um bloco só e a IA perderia o resto em silêncio
      // (lição da KTO, s192).
      blocos = await roboBNCPassive(ctx);
    } else if (casa === "tivo" || casa === "betfast" || casa === "faz1bet" || casa === "mystake" || casa === "jack" || casa === "goldenbet" || casa === "locasbet" || casa === "donbet") {
      // Passivo + replay de UMA chamada (tv_inject). O histórico não tem paginação: a casa
      // devolve a conta inteira com `Count`. SEM fallback de texto — a lista da Tivo é uma
      // tabela sem linha em branco entre bilhetes, então o roboScroll genérico viraria um
      // bloco só e a IA perderia o resto em silêncio.
      //
      // A BETFAST cai aqui de propósito (s211): é espelho da Tivo — mesmo motor
      // BetConstruct, mesmo `POST /api/game/p/messagetosport`, mesmos nomes de campo. Um
      // ramo, um inject, um formatador. O harness roda a mesma fixture pelos dois domínios
      // e compara os blocos byte a byte (`casos/betfast.mjs`).
      //
      // A FAZ1BET (s284) é a 3ª casa do mesmo motor e entra pelo mesmo caminho. O motor foi
      // provado antes: 401 no `messagetosport` contra 404 numa rota falsa do mesmo prefixo,
      // `sbloader.js` 200, e os 118 campos do payload real são subconjunto exato dos das
      // outras duas — zero campo novo. `casos/faz1bet.mjs` roda a fixture dela pelos TRÊS
      // hosts e exige bloco idêntico; amarrar o domínio deixa o caso vermelho.
      blocos = await roboTVPassive(ctx);
    } else if (casa === "vaidebet" || casa === "esportiva" || casa === "jogodeouro" ||
               casa === "betpix365" || casa === "estrelabet" || casa === "betrebels" ||
               casa === "betmartini" || casa === "vavada" ||
               casa === "kikobet" || casa === "tornadobet" || casa === "sportaza" ||
               casa === "99play" || casa === "velvetspin" ||
               casa === "betbluff" || casa === "betarobet" || casa === "weiss") {
      // Passivo + replay paginado (vb_inject). A lista NÃO carrega sozinha (a tela tem
      // "Mostrar mais apostas") e vem de 10 em 10 — o inject pagina por `pageNumber` nas duas
      // abas até `isLastPage`. SEM fallback de texto: os cards da VaideBet ficam colados num
      // grid, sem linha em branco entre bilhetes, então o roboScroll genérico viraria um
      // bloco só e a IA perderia o resto em silêncio (lição da KTO, s192).
      //
      // A Esportiva (s254) e a Jogo de Ouro (s256) são ESPELHOS da VaideBet: mesmo motor
      // Altenar/BIA, MESMO host de gateway e mesmo endpoint — muda só o `integration` do
      // corpo. Um ramo, um inject, um formatador. O harness roda a fixture de CADA UMA e
      // compara os blocos com os do host da VaideBet byte a byte.
      //
      // ⚠ A Jogo de Ouro serve DOIS widgets: o painel lateral "Minhas apostas" chama
      // `widgetBetHistory` (compacto) e só a TELA CHEIA do histórico chama o
      // `widgetExpandedBetHistory` que o `RX` do inject casa. Se o operador capturar sem
      // abrir a tela cheia, o inject nunca aprende a requisição e o lote volta vazio —
      // por isso o autodiagnóstico dela diz onde clicar (ver CASA_JOGODEOURO §2.1).
      //
      // ⚠ A Betpix365 (s258) é o caso inverso e não custa nada ao operador: ela serve SÓ o
      // compacto, em "Minhas Apostas". O inject aprende url+headers dele (`RX_APRENDE`) e
      // reescreve o path para o expandido no replay — o compacto entra como molde, nunca
      // como dado, porque medimos que ele não traz `selections`.
      //
      // ⚠ A Estrela Bet (s303) é a 5ª e a mais LISA das cinco: "Ver minhas apostas" abre a
      // tela cheia, que dispara o `widgetExpandedBetHistory` direto e na window de TOPO (não
      // em iframe), e o clone passivo resolve. O que ela tem de próprio não está na tela e
      // sim no CORS do gateway — `credentials:"include"` é recusado para o tenant dela e
      // zeraria o replay inteiro; quem trata é o `pedirPagina` do `vb_inject.js`.
      //
      // A Betrebels (s395) é a 6ª, grega: SDK na própria página `betrebels.gr/sports`,
      // `integration=betrebels`, mesmo cluster `altenar2`. A moeda é da CONTA (real ou USDT).
      //
      // A BetMartini (s402) é a 7ª: SDK na própria página `betmartini.com/en-gb/sports`,
      // `integration=betmartini`, mesmo cluster. Site internacional, abre em inglês.
      //
      // A Vavada (s403) é a 8ª: SDK na própria página `vavada.com/pt-br/sports`,
      // `integration=vavada`, mesmo cluster. Cassino cripto, abre em pt-BR.
      //
      // A Kikobet (s404) é a 9ª: SDK na própria página `/en-gb/sportsbook`, `integration=kikobet`,
      // mesmo cluster. Mora em espelho NUMERADO (`kikobet23.com`); `kikobet.com` redireciona.
      //
      // A Tornadobet (s428) é a 10ª, espelho da BetMartini: SDK na própria página `/sportsbook`,
      // `integration=tornadobet`, mesmo cluster, `en-GB`. Também em espelho NUMERADO.
      //
      // A Sportaza (s434) é a 11ª, espelho da Vavada: SDK na própria página `/pt/sports`,
      // `integration=sportaza`, `pt-PT`, conta em USD. A tela "Minhas apostas"
      // (`?page=betHistory`) chama só o COMPACTO, como a Betpix365; o inject aprende dele.
      // Espelho NUMERADO (`sportaza-5178.com`).
      //
      // A 99play (s472) é a 12ª: SDK na própria página `99play.io/sports`, `integration=24games1`
      // (da plataforma, não da marca). Entrou SEM conta: não se sabe se a tela dispara o
      // expandido ou só o compacto; o inject cobre os dois (`casos/99play.mjs`).
      //
      // A Velvetspin (s473) é a 13ª e a 1ª que veio pelo ENSINO (New Bookies, pacote #1):
      // `integration=apuesterapido4`, e a tela dela dispara o EXPANDIDO (`casos/velvetspin.mjs`).
      //
      // A Betbluff (s474) é a 14ª e a 2ª do ENSINO (pacote #5): `integration=betbluff.io`, espelho
      // NUMERADO (`betbluff10.io`), conta em USD, mercados em inglês (`culture=en-AU`).
      //
      // A Betaro Bet (s480) é a 15ª e a 3ª Altenar do ENSINO (pacote #9): `integration=apuesterapido4`,
      // o mesmo da Velvetspin (é da plataforma), host `betarobet.com`, conta em BRL.
      //
      // A Weiss (s486) é a 16ª, veio pelo ENSINO (pacote #13): `integration=weiss`. Como a Betpix365,
      // a tela dispara SÓ o compacto e o inject busca o expandido. A casa manda `currency: "UST"` (USDT).
      blocos = await roboVBPassive(ctx);
    } else if (casa === "sportingbet" || casa === "betboo") {
      // Passivo + replay paginado (spb_inject, motor bwin/Entain — o primeiro deste motor
      // no Sharpen). A tela pede 6 bilhetes por vez e só busca mais na rolagem; o inject
      // pagina por `index` nas duas abas com `maxItems` alto.
      //
      // ⚠ A Betboo (s372) é ESPELHO e entra sem uma linha de inject própria: o `spb_inject`
      // casa por PATH (`/mybets/betslips`) e monta a URL de `location.origin`. Medido na
      // casa: mesmo corpo, mesmo topo de resposta, `index` é página, fim por lista vazia, e
      // **sem os cabeçalhos do motor ela devolve 200 com o HTML da SPA** igual à gêmea. O
      // caso `harness/casos/betboo.mjs` prova o contrato contra a fixture DELA, e tem
      // asserção específica para pegar se alguém cravar o host da SportingBet aqui.
      //
      // SEM fallback de texto, e isso foi MEDIDO, não suposto: o `innerText` da lista tem
      // 6 bilhetes e ZERO linha em branco, então o roboScroll genérico juntaria tudo num
      // bloco só e a IA perderia o resto em silêncio (lição da KTO, s192). O card
      // colapsado ainda por cima não mostra o ID nem as pernas.
      //
      // ⚠ Fim autoritativo aqui é LISTA VAZIA — esta casa não manda `isLastPage`/`more`.
      blocos = await roboSPBPassive(ctx);
    } else if (casa === "lottu") {
      // Passivo + replay (lt_inject, motor NGBras — o 2º motor novo em dois dias). Três
      // consultas de FORMAS diferentes: resolvidas por FAIXA de datas (uma chamada resolve
      // o período inteiro), abertas por `page`, e o DETALHE um por bilhete — a lista da
      // casa não traz seleção nenhuma, então sem o detalhe não há coluna Data nem descrição.
      //
      // ⚠ É a casa mais LENTA da base por desenho: o detalhe é sequencial. A janela de dias
      // é o freio que impede isso virar 152 chamadas toda vez.
      blocos = await roboLTPassive(ctx);
    } else if (casa === "jonbet" || casa === "betboom" || casa === "blaze" || casa === "betpanda" ||
               casa === "betfury" || casa === "duel" || casa === "betcoin" ||
               casa === "roobet") {
      // Passivo + replay paginado (jb_inject, API BetBy/sptpub). A lista vem de 15 em 15 e o
      // scroll não traz tudo — o inject repagina por `skip` até `skip >= count`. SEM fallback
      // de texto: os cards da Jonbet ficam num grid de 3 colunas, sem linha em branco entre
      // bilhetes, então o roboScroll genérico viraria um bloco só e a IA perderia o resto em
      // silêncio (lição da KTO, s192).
      //
      // A BETBOOM cai aqui de propósito (s250): é espelho da Jonbet — as duas rodam **BetBy**
      // (`sptpub.com`), mesmo `GET /api/v1/my_bets/list`, mesmos nomes de campo, mesmo enum de
      // status. Só muda o cluster do host (`api-32-…` × `api-31-…`), que o inject nunca
      // hardcoda: o `RX` casa por PATH. Um ramo, um inject, um formatador — como Tivo/Betfast.
      //
      // A BLAZE é a 3ª da família (s336) e cai aqui pelo mesmo motivo, com um detalhe a
      // mais: ela roda no MESMO cluster e no MESMO hash de operador da Jonbet
      // (`api-31-sp-c7818b61-…`). Aqui o BetBy vive dentro de um SHADOW ROOT, o que não
      // atrapalha o inject (ele engancha `window.fetch` no mundo MAIN, antes do DOM) mas
      // mataria qualquer leitura por `innerText` — mais um motivo para não haver fallback
      // de texto neste ramo.
      //
      // A BET PANDA é a 4ª (s391): mesmo hash de operador (`api-a-c7818b61-600`), renderer em
      // `betpanda.sptpub.com` na própria página. A novidade é a MOEDA: a casa mede em dólar
      // (`currency: "$"`), e o formatador rotula o dinheiro na moeda do bilhete (`_dinJB`).
      //
      // BETFURY e DUEL são a 5ª e a 6ª (s393), espelhos sem linha nova: mesmo hash de operador,
      // renderer na própria página (`sports.betfury.ai` · `duel.sptpub.com`), API em
      // `api-g-c7818b61-607` e `api-a-c7818b61-600`. Casas cripto: a moeda vem do bilhete.
      //
      // ROOBET é a 8ª (s470): renderer `roobet.sptpub.com` na própria página, API no MESMO
      // host da Betfury (`api-g-c7818b61-607`), lista em `/pt/sports?bt-path=%2Fbets`.
      //
      // BETCOIN é a 7ª (s395), mesma receita: renderer `betcoin.sptpub.com` na própria página
      // (sportsbook em `/sportbook/`, sem o "s"), API em `api-i-c7818b61-624`.
      blocos = await roboJBPassive(ctx);
    } else if (casa === "dexsport") {
      // Passivo + replay (dx_inject, plataforma PRÓPRIA — s391). O SDK de esportes roda em
      // shadow DOM e pede a lista por XHR; o inject aprende o `Authorization` da chamada real e
      // repagina `placed` e `finished` até `meta.totalPages`. SEM fallback de texto: o shadow
      // DOM esconde os cards do `innerText`, e o robô genérico mandaria a casca para a IA.
      blocos = await roboDXPassive(ctx);
    } else if (casa === "copawin") {
      // Busca ativa (cw_inject, plataforma PRÓPRIA — s451). A 1ª página de "Minhas Apostas" vem
      // no HTML, sem chamada de API: o inject pede `/api/bet/my-bets` só com o cookie, até
      // `pagination.total_pages`. SEM fallback de texto: o card mostra o retorno POTENCIAL até
      // na perdida, e a IA leria derrota como ganho.
      blocos = await roboCWPassive(ctx);
    } else if (casa === "girocerto" || casa === "betako") {
      // A Betako (`betako.space`, s492, ensino #16) é ESPELHO: mesma rota e mesmas chaves do bilhete.
      // Busca ativa (gc_inject, plataforma PRÓPRIA — s455). "Minhas apostas" vem no HTML
      // (Next.js), sem chamada de API: o inject pede `/api/esportes/bets` só com o cookie, e a
      // casa devolve os 50 mais recentes de uma vez. SEM fallback de texto: o card da perdida
      // estampa o "Ganho potencial" e o da meia derrota diz só "PERDEU".
      blocos = await roboGCPassive(ctx);
    } else if (casa === "oddsturbo" || casa === "craquevip" || casa === "acertagol" || casa === "jogano") {
      // Passivo + replay (ot_inject, plataforma PRÓPRIA — s473). O inject aprende o caminho da
      // lista quando a TELA pede `apostas?aba=…` e repagina as duas abas até `temMais:false`.
      // SEM fallback de texto: o card da aberta estampa um potencial que não muda com perna
      // meia ou devolvida, e a IA leria o potencial como dinheiro.
      // Craque VIP (`craque.vip`) e Acerta Gol (`acertagol.vip`) são ESPELHOS (s481, Solutiplay,
      // ensino #10 e #11), e a Jogano (`jogano.net`, s484, ensino #12) também: mesma API `/api/conta/apostas?aba=`, mesmas 19 chaves do bilhete. O
      // inject só aceita o host da aba, então não há nada da casa a trocar aqui.
      blocos = await roboOTPassive(ctx);
    } else if (casa === "chutedasorte" || casa === "superscore") {
      // Busca ativa (cds_inject, plataforma PRÓPRIA — s473, veio pelo ensino). O inject pede
      // `GET /api/my-slips?filtro=todos` só com o cookie e anda pelo cursor `antes=` até
      // `next: null`. SEM fallback de texto: a casa entrou sem leitura de card.
      // A Superscore (s474, `superscore.pro`, ensino #3) é ESPELHO: mesma API, mesmas chaves;
      // o inject só aceita o host da aba, então não há nada da casa a trocar aqui.
      blocos = await roboCDSPassive(ctx);
    } else if (casa === "superbeteiros") {
      // Busca ativa (oq_inject, plataforma OddsIQ — s474, veio pelo ensino). O inject pede
      // `GET /bets/c/_api/<portal>/v2/apostas` só com o cookie (sem paginação no servidor). SEM
      // fallback de texto: a casa entrou sem leitura de card.
      blocos = await roboOQPassive(ctx);
    } else if (casa === "deusorte") {
      // Busca ativa (ds_inject, plataforma PRÓPRIA — s475, veio pelo ensino). O inject pede
      // `GET /api/sportsbook/my-bets` com o Bearer da sessão (sem paginação no servidor). SEM
      // fallback de texto: a casa entrou sem leitura de card.
      blocos = await roboDSPassive(ctx);
    } else if (casa === "epicbet") {
      // Busca ativa (eb_inject, plataforma PRÓPRIA, tRPC — s462). O painel "My Bets" pede 3 por
      // página e anda por botões: o inject pede `pending` e `settled` de 25 em 25 só com o
      // cookie, até o `count`. SEM fallback de texto: a casa não publica retorno, e o "Payout"
      // do card é stake × odds até na aberta.
      blocos = await roboEBPassive(ctx);
    } else if (casa === "vemcomsorte") {
      // Replay A FRIO (vcs_inject, plataforma PRÓPRIA — s467). O token sai do
      // `localStorage.authToken` (ou da chamada da página, se ela fizer); o inject pede 120 dias
      // (o teto da casa é ~123), 100 por vez, pelo `token` até `hasMore:false`. SEM fallback de
      // texto: o card não tem data, e a odd dele vem truncada em 2 casas.
      blocos = await roboVCSPassive(ctx);
    } else if (casa === "shuffle") {
      // Passivo + replay (shf_inject, plataforma PRÓPRIA — s401), a 1ª casa GraphQL. A TELA É
      // ESTREITA: pede `first: 9` com o filtro de uma aba. O replay pede a lista SEM filtro e
      // anda pelo cursor até `nextCursor: null`. SEM fallback de texto: os cards ficam colados
      // na lista, sem linha em branco entre bilhetes (lição da KTO, s192).
      blocos = await roboSHFPassive(ctx);
    } else if (casa === "1win") {
      // Passivo + replay (tp_inject, plataforma PRÓPRIA `top-parser` — s413). O token vai no
      // header `token` de qualquer chamada autenticada de Esportes; o replay pede a lista sem
      // filtro, `sportType: "all"`, por `offset` até `meta.total`. SEM fallback de texto: não
      // há prova de linha em branco entre os cards (lição da KTO, s192).
      blocos = await roboTPPassive(ctx);
    } else if (casa === "vave" || casa === "20bet" || casa === "ivibet") {
      // Passivo + replay (vv_inject, plataforma PRÓPRIA `softlabs` — s425). A 20bet (s428) é
      // ESPELHO: mesmo app, mesma API em `platform.<host>`, 167 chaves e zero nova contra a Vave. O Bearer sai de
      // qualquer chamada autenticada de `platform.<host>` ou, a frio, do `localStorage`; o
      // replay pede a lista sem filtro, 100 por página, até `page >= total`. SEM fallback de
      // texto: o card esconde as pernas num carrossel e não há linha em branco entre bilhetes.
      blocos = await roboVVPassive(ctx);
    } else if (casa === "sportsbetio") {
      // Passivo + replay (sbi_inject, plataforma PRÓPRIA GraphQL — s428). O Bearer é o cookie
      // `token` (JWT) ou o header de qualquer chamada `/graphql`; o replay pede histórico e
      // abertas 100 por vez, pelo cursor, até `hasNextPage: false`. SEM fallback de texto: os
      // cards fecham as pernas atrás de um clique e não há linha em branco entre bilhetes.
      blocos = await roboSBIPassive(ctx);
    } else if (casa === "stakecom") {
      // Passivo + replay (stc_inject, a Stake INTERNACIONAL, GraphQL — s428). ⚠ Não é a
      // `stake` (stake.bet.br) logo acima no ramo do `stk_inject`. O token é o cookie `session`
      // ou o header de `/_api/v1/graphql`; o replay pede histórico (20 por vez) e as quatro
      // listas de abertas (50 por vez) até a página voltar menor. SEM fallback de texto.
      blocos = await roboSTCPassive(ctx);
    } else if (casa === "thunderpick") {
      // Passivo + replay (thp_inject, plataforma PRÓPRIA — s426). O `thunderpick-token` sai de
      // qualquer chamada de `/api/` da página ou, a frio, do `localStorage`; o replay pede as
      // liquidadas 100 por vez até o total da 1ª página, e depois as abertas. SEM fallback de
      // texto: não há prova de linha em branco entre os cards (lição da KTO, s192).
      blocos = await roboTHPPassive(ctx);
    } else if (casa === "3et") {
      // Passivo + replay (et_inject, plataforma PRÓPRIA — s441). Só o COOKIE da sessão: o
      // replay arranca a frio e pede liquidadas (`after=0`) e abertas, 200 por página, até
      // `last:true`. Só o sportsbook (a exchange fica para depois). SEM fallback de texto.
      blocos = await roboETPassive(ctx);
    } else if (casa === "cloudbet") {
      // Replay (cb_inject, plataforma PRÓPRIA — s442). O cookie não basta: os cabeçalhos de
      // auth saem de qualquer chamada de `/sports-api/` ou `/sports-betting/` da página. O
      // replay pede abertas e liquidadas (janelas de 360 dias até a janela de dias), o detalhe
      // de cada posição e o evento de cada perna. SEM fallback de texto.
      blocos = await roboCBPassive(ctx);
    } else {
      blocos = await roboScroll(ctx);   // genéricos
    }

    painel.remove();
    roboRodando = false;
    const _diagRodada = () => {
      // Autodiagnóstico diferencial das casas-robô passivas (antes só a Betfair tinha; achado
      // #13). Distingue "hook NÃO carregou" (inject não injetou) de "endpoint mudou" (hook vivo,
      // 0 respostas) de "formato mudou / conta vazia" (respostas>0, 0 vistos). Antes tudo isso
      // caía num "Nada coletado" genérico → falha silenciosa quando a casa troca o DOM/endpoint.
      // Casas sem inject (genéricos) seguem no aviso genérico.
      // Dica das três casas Rogue. Separa os dois modos de falha em vez de mandar o operador
      // "recarregar" quando o problema é outro: sem requisição aprendida não há Bearer, e
      // sem Bearer a casa responde 403 mesmo com a sessão viva.
      const _extraRG = () => {
        if (rgErro) return " · " + rgErro;
        if (rgSemReq) return " · abra Perfil › Histórico de Esportes e clique num filtro de " +
                             "período (ex.: Últ. 30 dias); é essa busca que o robô aprende";
        if (rgRespostas === 0) return " · recarregue a página (Ctrl+Shift+R); se persistir, refaça o login";
        return "";
      };
      return {
        betfair:    { nome: "Betfair",    hook: bfHookVivo, resp: bfRespostas, vistos: bfTickets.length + bfAbertas.length },
        superbet:   { nome: "Superbet",   hook: sbHookVivo, resp: sbRespostas, vistos: sbById.size },
        betesporte: { nome: "BETesporte", hook: beHookVivo, resp: beRespostas, vistos: beTickets.length },
        betano:     { nome: "Betano",     hook: bnHookVivo, resp: bnRespostas, vistos: bnById.size },
        pinnacle:   { nome: "Pinnacle",   hook: pnHookVivo, resp: pnRespostas, vistos: pnById.size },
        kto:        { nome: "KTO",        hook: ktoHookVivo, resp: ktoRespostas, vistos: ktoById.size },
        stake:      { nome: "Stake",      hook: stkHookVivo, resp: stkRespostas, vistos: stkById.size },
        // Bolsa de Aposta: DUAS plataformas, e o diagnóstico precisa dizer QUAL falhou —
        // "nada coletado" com um dos dois vivo mandaria o operador procurar no lugar errado.
        // `hook` só é verdade se os DOIS injects deram sinal; o `extra` nomeia o que faltou.
        bolsadeaposta: {
          nome: "Bolsa de Aposta",
          hook: bdaHookVivo && bdsHookVivo,
          resp: bdaRespostas + bdsRespostas,
          vistos: bdaById.size + bdsById.size,
          extra: (bdaErro || bdsErro ? " · " + [bdaErro, bdsErro].filter(Boolean).join(" · ") : "") +
                 (!bdaHookVivo ? " · Exchange não respondeu (abra Minhas Apostas no Exchange uma vez e rode de novo)" : "") +
                 (!bdsHookVivo ? " · Sportsbook não respondeu (abra o Sportsbook uma vez e rode de novo)" : "") +
                 (bdaNaoCasadas ? " · " + bdaNaoCasadas + " oferta(s) do Exchange não chegaram a casar e ficaram de fora" : ""),
        },
        // Betbra: MESMA plataforma, mesmos dois injects, mesmos contadores — o diagnóstico
        // é o mesmo objeto com outro nome. Duas entradas em vez de uma chave dupla porque a
        // busca aqui é pelo slug da casa (`cfg.casa` normalizado), e as duas casas coexistem
        // no mesmo dashboard: um operador pode ter conta nas duas.
        betbra: {
          nome: "Betbra",
          hook: bdaHookVivo && bdsHookVivo,
          resp: bdaRespostas + bdsRespostas,
          vistos: bdaById.size + bdsById.size,
          extra: (bdaErro || bdsErro ? " · " + [bdaErro, bdsErro].filter(Boolean).join(" · ") : "") +
                 (!bdaHookVivo ? " · Exchange não respondeu (abra Minhas Apostas no Exchange uma vez e rode de novo)" : "") +
                 (!bdsHookVivo ? " · Sportsbook não respondeu (abra o Sportsbook uma vez e rode de novo)" : "") +
                 (bdaNaoCasadas ? " · " + bdaNaoCasadas + " oferta(s) do Exchange não chegaram a casar e ficaram de fora" : ""),
        },
        // Novibet: `respostas` conta a da página + as do replay. Hook ATIVO com 0 respostas
        // significa que o inject nunca viu a requisição — quase sempre a tela de apostas não
        // foi aberta (é ela que dispara o `historytickets/search`), e sem uma requisição real
        // o replay não tem os headers `x-gw-*` para aprender.
        novibet:    { nome: "Novibet",    hook: nvHookVivo, resp: nvRespostas, vistos: nvById.size,
                      extra: nvErro ? " · " + nvErro
                           : (nvRespostas === 0 ? " · abra o painel Apostas (o ícone no rodapé) e rode de novo" : "") },
        // Pitaco: `respostas` conta as do REPLAY (o passivo não existe nesta casa). Hook ATIVO
        // com 0 respostas é sempre falha do replay — sessão expirada (a auth é por header) ou
        // endpoint mudado —, nunca "tela errada". Quando o inject sabe o motivo, ele diz.
        pitaco:     { nome: "Pitaco",     hook: ptcHookVivo, resp: ptcRespostas, vistos: ptcById.size,
                      extra: ptcErro ? " · " + ptcErro
                           : (ptcRespostas === 0 ? " · abra Minhas Apostas e recarregue a página (Ctrl+Shift+R); se persistir, refaça o login" : "") },
        // 1xBet: `respostas` conta a da PÁGINA e as do replay (o passivo funciona aqui). Hook
        // ATIVO com 0 respostas significa que o inject nunca viu a requisição — quase sempre
        // a página de histórico não foi aberta, e sem uma requisição real o replay não tem o
        // corpo para aprender (`PartnerId`, `Whence`, `BonusUserId` são da conta).
        sapphirebet: { nome: "SapphireBet", hook: x1HookVivo, resp: x1Respostas, vistos: x1ById.size },
        paripesa:   { nome: "PariPesa",   hook: x1HookVivo, resp: x1Respostas, vistos: x1ById.size },
        megapari:   { nome: "Megapari",   hook: x1HookVivo, resp: x1Respostas, vistos: x1ById.size },
        // 1xBit (s399): `erro` aparece aqui também — é onde um teto de `Count` que o inject não
        // contornou se mostraria, em vez de faltar bilhete calado.
        "1xbit":    { nome: "1xBit",      hook: x1HookVivo, resp: x1Respostas, vistos: x1ById.size,
                      extra: x1Erro ? " · " + x1Erro : "" },
        // MelBet (s420): ligada SEM recon de conta. Com 0 respostas o motivo mais provável é a
        // página de histórico não ter sido aberta; o `erro` diz o resto (teto de `Count`, auth).
        melbet:     { nome: "MelBet",     hook: x1HookVivo, resp: x1Respostas, vistos: x1ById.size,
                      extra: x1Erro ? " · " + x1Erro
                           : (x1Respostas === 0 ? " · abra o Histórico de apostas e rode de novo" : "") },
        "1xbet":    { nome: "1xBet",      hook: x1HookVivo, resp: x1Respostas, vistos: x1ById.size,
                      extra: x1Erro ? " · " + x1Erro
                           : (x1Respostas === 0 ? " · abra Minhas apostas (Histórico de apostas) e rode de novo" : "") },
        // Motor Rogue — três casas espelho, mesmo inject e mesmos contadores. Só o nome muda,
        // para o operador não ler "Betão: 0 bilhetes" estando na R7.
        //
        // `respostas` conta a da PÁGINA e as do replay (o passivo funciona aqui). O que
        // distingue os dois modos de falha é o `rgSemReq`: sem uma requisição REAL o inject
        // não tem o `authorization: Bearer` da sessão, e a mesma URL só com cookie responde
        // 403 (medido). Por isso a dica muda conforme o caso, em vez de mandar o operador
        // "recarregar" quando o problema é outro.
        // ⚠ A chave deste mapa é o valor de RUNTIME (`cfg.casa.toLowerCase()`), e o display
        // tem til: é `"betão"`, não `"betao"`. As DUAS entram — a com til é a que o runtime
        // alcança hoje, a sem til é a rede para o caso de o pareamento devolver a chave do
        // `_CASA_DISPLAY` em vez do display. Mesma dupla que o ramo do `iniciarRobo` aceita.
        "betão":    { nome: "Betão",      hook: rgHookVivo, resp: rgRespostas, vistos: rgById.size,
                      extra: _extraRG() },
        betao:      { nome: "Betão",      hook: rgHookVivo, resp: rgRespostas, vistos: rgById.size,
                      extra: _extraRG() },
        r7:         { nome: "R7",         hook: rgHookVivo, resp: rgRespostas, vistos: rgById.size,
                      extra: _extraRG() },
        "7games":   { nome: "7Games",     hook: rgHookVivo, resp: rgRespostas, vistos: rgById.size,
                      extra: _extraRG() },
        betnacional: { nome: "BetNacional", hook: bncHookVivo, resp: bncRespostas, vistos: bncById.size },
        tivo:       { nome: "Tivo",       hook: tvHookVivo, resp: tvRespostas, vistos: tvById.size },
        // Espelho da Tivo: mesmo inject, mesmos contadores. Só o nome muda, para o
        // operador não ler "Tivo: 0 bilhetes" estando na Betfast.
        betfast:    { nome: "Betfast",    hook: tvHookVivo, resp: tvRespostas, vistos: tvById.size },
        // 3ª casa do mesmo motor (s284). Mesma razão da linha acima: o nome no toast é o da
        // casa em que o operador está, não o da primeira que usou o inject.
        faz1bet:    { nome: "Faz1bet",    hook: tvHookVivo, resp: tvRespostas, vistos: tvById.size },
        mystake:    { nome: "MyStake",    hook: tvHookVivo, resp: tvRespostas, vistos: tvById.size },
        // 5ª casa do mesmo motor (s424), espelho da MyStake: o toast diz a casa em que o
        // operador está.
        jack:       { nome: "Jack",       hook: tvHookVivo, resp: tvRespostas, vistos: tvById.size },
        goldenbet:  { nome: "GoldenBet",  hook: tvHookVivo, resp: tvRespostas, vistos: tvById.size },
        locasbet:   { nome: "Locasbet",   hook: tvHookVivo, resp: tvRespostas, vistos: tvById.size },
        donbet:     { nome: "DonBet",     hook: tvHookVivo, resp: tvRespostas, vistos: tvById.size },
        vaidebet:   { nome: "VaideBet",   hook: vbHookVivo, resp: vbRespostas, vistos: vbById.size },
        // Espelho da VaideBet: mesmo inject, mesmos contadores. Só o nome muda, para o
        // operador não ler "VaideBet: 0 bilhetes" estando na Esportiva.
        esportiva:  { nome: "Esportiva",  hook: vbHookVivo, resp: vbRespostas, vistos: vbById.size },
        // SportingBet (bwin/Entain): desde a s305 o replay ARRANCA A FRIO — não depende mais
        // de ver a página fazer requisição (carga direta de Minhas Apostas vem renderizada
        // pelo servidor e não faz chamada nenhuma; era isso que travava os testers). Então
        // "troque de aba" deixou de ser a instrução: `respostas: 0` aqui só sobra para sessão
        // caída ou endpoint mudado. E "respondeu" ≠ "trouxe bilhete" continua valendo — sem
        // os headers do motor o endpoint devolve **200 com o HTML da SPA**, e o `forward`
        // descarta (exige `betslips` como array).
        lottu:      { nome: "Lottu",      hook: ltHookVivo, resp: ltRespostas, vistos: ltByCode.size,
                      extra: ltRespostas === 0
                        ? "Abra Minhas Apostas e clique em Aplicar no filtro de datas — é a busca que a casa exige."
                        : "" },
        sportingbet: { nome: "SportingBet", hook: spbHookVivo, resp: spbRespostas, vistos: spbById.size,
                       extra: spbRespostas === 0
                         ? " · a casa recusou a consulta: recarregue a página (Ctrl+Shift+R) e, se persistir, refaça o login"
                         : "" },
        // Espelho da SportingBet: mesmo inject, mesmos contadores. Só o nome muda, para o
        // operador não ler "SportingBet: 0 bilhetes" estando na Betboo — é o mesmo cuidado
        // que a Esportiva tem em relação à VaideBet.
        betboo:     { nome: "Betboo",      hook: spbHookVivo, resp: spbRespostas, vistos: spbById.size,
                      extra: spbRespostas === 0
                        ? " · a casa recusou a consulta: recarregue a página (Ctrl+Shift+R) e, se persistir, refaça o login"
                        : "" },
        // Jogo de Ouro: mesmo inject/contadores das irmãs Altenar, mas com um extra que só
        // ela precisa. Esta casa tem DOIS widgets de histórico e o inject só casa o da tela
        // cheia; capturar a partir do painel lateral dá `respostas: 0` com o hook ATIVO —
        // que é indistinguível de "endpoint mudou" para quem lê o toast. A dica diz onde clicar.
        jogodeouro: { nome: "Jogo de Ouro", hook: vbHookVivo, resp: vbRespostas, vistos: vbById.size,
                      extra: vbRespostas === 0
                        ? " · abra o histórico COMPLETO (Minhas apostas › Mostrar mais apostas) e capture com ele na tela"
                        : "" },
        // Betpix365: 4ª casa Altenar, mesmo inject/contadores. Aqui a página só dispara o
        // widget compacto e quem busca o expandido é o replay — então `respostas: 0` com o
        // hook ATIVO não é "abra outra tela" (como na Jogo de Ouro), é sinal de que o
        // aprendizado do molde falhou: sessão expirada (Bearer inválido) ou path mudado.
        betpix365:  { nome: "Betpix365",  hook: vbHookVivo, resp: vbRespostas, vistos: vbById.size,
                      extra: vbRespostas === 0
                        ? " · abra Minhas Apostas e recarregue a página (Ctrl+Shift+R); se persistir, refaça o login"
                        : "" },
        // Estrela Bet: 5ª casa Altenar, mesmo inject/contadores. A tela dela dispara o
        // expandido sozinha, então `respostas: 0` com hook ATIVO aqui NÃO é "abra outra tela"
        // (Jogo de Ouro) nem molde que falhou (Betpix365): é a tela do histórico nunca ter
        // sido aberta nesta aba, ou sessão vencida.
        estrelabet: { nome: "Estrela Bet", hook: vbHookVivo, resp: vbRespostas, vistos: vbById.size,
                      extra: vbRespostas === 0
                        ? " · clique em \"Ver minhas apostas\" e capture com o histórico na tela; se persistir, refaça o login"
                        : "" },
        // Betrebels: 6ª casa Altenar (s395), mesmo inject/contadores.
        betrebels:  { nome: "Betrebels",  hook: vbHookVivo, resp: vbRespostas, vistos: vbById.size,
                      extra: vbRespostas === 0
                        ? " · abra o histórico de apostas na tela e capture de novo; se persistir, refaça o login"
                        : "" },
        // BetMartini: 7ª casa Altenar (s402), mesmo inject/contadores.
        betmartini: { nome: "BetMartini", hook: vbHookVivo, resp: vbRespostas, vistos: vbById.size,
                      extra: vbRespostas === 0
                        ? " · abra o histórico de apostas na tela e capture de novo; se persistir, refaça o login"
                        : "" },
        // Vavada: 8ª casa Altenar (s403), mesmo inject/contadores.
        vavada:     { nome: "Vavada",     hook: vbHookVivo, resp: vbRespostas, vistos: vbById.size,
                      extra: vbRespostas === 0
                        ? " · abra o histórico de apostas na tela e capture de novo; se persistir, refaça o login"
                        : "" },
        // Kikobet: 9ª casa Altenar (s404), mesmo inject/contadores.
        kikobet:    { nome: "Kikobet",    hook: vbHookVivo, resp: vbRespostas, vistos: vbById.size,
                      extra: vbRespostas === 0
                        ? " · abra o histórico de apostas na tela e capture de novo; se persistir, refaça o login"
                        : "" },
        // Tornadobet: 10ª casa Altenar (s428), mesmo inject/contadores.
        tornadobet: { nome: "Tornadobet", hook: vbHookVivo, resp: vbRespostas, vistos: vbById.size,
                      extra: vbRespostas === 0
                        ? " · abra o histórico de apostas na tela e capture de novo; se persistir, refaça o login"
                        : "" },
        // Sportaza: 11ª casa Altenar (s434), mesmo inject/contadores.
        sportaza:   { nome: "Sportaza",   hook: vbHookVivo, resp: vbRespostas, vistos: vbById.size,
                      extra: vbRespostas === 0
                        ? " · abra Minhas apostas na tela e capture de novo; se persistir, refaça o login"
                        : "" },
        // Weiss: 16ª casa Altenar (s486), mesmo inject/contadores. Só dispara o compacto, então
        // "nenhuma resposta" aqui é a tela do histórico que não foi aberta.
        "weiss": { nome: "Weiss", hook: vbHookVivo, resp: vbRespostas, vistos: vbById.size,
                      extra: vbRespostas === 0
                        ? " · abra o histórico de apostas na tela e capture de novo; se persistir, refaça o login"
                        : "" },
        // Betaro Bet: 15ª casa Altenar (s480), mesmo inject/contadores.
        "betarobet": { nome: "Betaro Bet", hook: vbHookVivo, resp: vbRespostas, vistos: vbById.size,
                      extra: vbRespostas === 0
                        ? " · abra Minhas apostas na tela e capture de novo; se persistir, refaça o login"
                        : "" },
        // Betbluff: 14ª casa Altenar (s474), mesmo inject/contadores.
        "betbluff": { nome: "Betbluff", hook: vbHookVivo, resp: vbRespostas, vistos: vbById.size,
                      extra: vbRespostas === 0
                        ? " · abra My bets na tela e capture de novo; se persistir, refaça o login"
                        : "" },
        // Velvetspin: 13ª casa Altenar (s473), mesmo inject/contadores.
        "velvetspin": { nome: "Velvetspin", hook: vbHookVivo, resp: vbRespostas, vistos: vbById.size,
                      extra: vbRespostas === 0
                        ? " · abra Minhas apostas na tela e capture de novo; se persistir, refaça o login"
                        : "" },
        // 99play: 12ª casa Altenar (s472), mesmo inject/contadores.
        "99play":   { nome: "99play",     hook: vbHookVivo, resp: vbRespostas, vistos: vbById.size,
                      extra: vbRespostas === 0
                        ? " · abra o histórico de apostas na tela e capture de novo; se persistir, refaça o login"
                        : "" },
        jonbet:     { nome: "Jonbet",     hook: jbHookVivo, resp: jbRespostas, vistos: jbById.size },
        // Espelho da Jonbet: mesmo inject, mesmos contadores. Só o nome muda, para o
        // operador não ler "Jonbet: 0 bilhetes" estando na Betboom.
        betboom:    { nome: "Betboom",    hook: jbHookVivo, resp: jbRespostas, vistos: jbById.size },
        // 3ª casa BetBy (s336) — mesma razão da Betboom: contadores compartilhados, nome
        // próprio, para o operador não ler "Jonbet: 0 bilhetes" estando na Blaze.
        blaze:      { nome: "Blaze",      hook: jbHookVivo, resp: jbRespostas, vistos: jbById.size },
        betpanda:   { nome: "Betpanda",   hook: jbHookVivo, resp: jbRespostas, vistos: jbById.size },
        betfury:    { nome: "Betfury",    hook: jbHookVivo, resp: jbRespostas, vistos: jbById.size },
        duel:       { nome: "Duel",       hook: jbHookVivo, resp: jbRespostas, vistos: jbById.size },
        betcoin:    { nome: "Betcoin",    hook: jbHookVivo, resp: jbRespostas, vistos: jbById.size },
        roobet:     { nome: "Roobet",     hook: jbHookVivo, resp: jbRespostas, vistos: jbById.size },
        dexsport:   { nome: "DEX Sport",  hook: dxHookVivo, resp: dxRespostas, vistos: dxById.size,
                      extra: dxRespostas === 0 ? " · abra Esportes → Minhas apostas e rode de novo" : "" },
        // CopaWin (s451): só o cookie. Zero respostas = sessão caída (a API devolve erro).
        copawin:    { nome: "CopaWin",    hook: cwHookVivo, resp: cwRespostas, vistos: cwById.size,
                      extra: cwRespostas === 0 ? " · faça login em wncopa.com, abra Minhas Apostas e rode de novo" : "" },
        // GiroCerto (s455): só o cookie. Zero respostas = sessão caída (a API não devolve lista).
        girocerto:  { nome: "GiroCerto",  hook: gcHookVivo, resp: gcRespostas, vistos: gcById.size,
                      extra: gcRespostas === 0 ? " · faça login em girocerto.fun, abra Minhas apostas e rode de novo" : "" },
        // Betako (s492): espelho da GiroCerto, o mesmo `gc_inject`.
        betako:     { nome: "Betako",     hook: gcHookVivo, resp: gcRespostas, vistos: gcById.size,
                      extra: gcRespostas === 0 ? " · faça login em betako.space, abra Minhas apostas e rode de novo" : "" },
        // Oddsturbo (s473): o inject só pede a lista depois de VER a tela pedi-la (`semUrl`
        // até lá). Zero respostas com a URL aprendida = sessão caída.
        chutedasorte: { nome: "Chute da Sorte", hook: cdsHookVivo, resp: cdsRespostas, vistos: cdsById.size,
                      extra: cdsSemLogin ? " · faça login em br-chutedasorte.com e rode de novo"
                           : (cdsRespostas === 0 ? " · abra br-chutedasorte.com logado e rode de novo" : "") },
        // Superscore (s474): espelho da Chute da Sorte, mesmo inject/contadores.
        superscore: { nome: "Superscore", hook: cdsHookVivo, resp: cdsRespostas, vistos: cdsById.size,
                      extra: cdsSemLogin ? " · faça login em superscore.pro e rode de novo"
                           : (cdsRespostas === 0 ? " · abra superscore.pro logado e rode de novo" : "") },
        // Super Beteiros (s474): sem portal o inject não pede nada; lista CHEIA = parcial.
        superbeteiros: { nome: "Superbeteiros", hook: oqHookVivo, resp: oqRespostas, vistos: oqById.size,
                         extra: oqSemLogin ? " · faça login em superbeteiros.com e rode de novo"
                              : oqSemUrl ? " · abra Minhas apostas em superbeteiros.com e rode de novo"
                              : oqCheio ? " · a casa só devolveu as últimas " + oqById.size + " apostas; as mais antigas ficaram de fora"
                              : (oqRespostas === 0 ? " · abra superbeteiros.com logado e rode de novo" : "") },
        // DeuSorte (s475): sem token o inject não pede nada (`semLogin`); lista CHEIA = parcial.
        deusorte:   { nome: "Deu Sorte", hook: dsHookVivo, resp: dsRespostas, vistos: dsById.size,
                      extra: dsSemLogin ? " · faça login em deusorte.bet e rode de novo"
                           : dsCheio ? " · a casa só devolveu as últimas " + dsById.size + " apostas; as mais antigas ficaram de fora"
                           : (dsRespostas === 0 ? " · abra deusorte.bet logado e rode de novo" : "") },
        oddsturbo:  { nome: "Oddsturbo",  hook: otHookVivo, resp: otRespostas, vistos: otById.size,
                      extra: otSemUrl ? " · abra Minhas apostas (Em aberto ou Resolvidas) em oddsturbo.com e rode de novo"
                           : (otRespostas === 0 ? " · faça login em oddsturbo.com, abra Minhas apostas e rode de novo" : "") },
        // Craque VIP e Acerta Gol (s481): espelhos da Oddsturbo, mesmo inject/contadores.
        craquevip:  { nome: "Craque VIP", hook: otHookVivo, resp: otRespostas, vistos: otById.size,
                      extra: otSemUrl ? " · abra Minhas apostas (Em aberto ou Resolvidas) em craque.vip e rode de novo"
                           : (otRespostas === 0 ? " · faça login em craque.vip, abra Minhas apostas e rode de novo" : "") },
        acertagol:  { nome: "Acerta Gol", hook: otHookVivo, resp: otRespostas, vistos: otById.size,
                      extra: otSemUrl ? " · abra Minhas apostas (Em aberto ou Resolvidas) em acertagol.vip e rode de novo"
                           : (otRespostas === 0 ? " · faça login em acertagol.vip, abra Minhas apostas e rode de novo" : "") },
        jogano:     { nome: "Jogano", hook: otHookVivo, resp: otRespostas, vistos: otById.size,
                      extra: otSemUrl ? " · abra Minhas apostas (Em aberto ou Resolvidas) em jogano.net e rode de novo"
                           : (otRespostas === 0 ? " · faça login em jogano.net, abra Minhas apostas e rode de novo" : "") },
        // EpicBet (s462): só o cookie. Zero respostas = sessão caída (a API devolve erro tRPC).
        epicbet:    { nome: "Epicbet",    hook: ebHookVivo, resp: ebRespostas, vistos: ebById.size,
                      extra: ebRespostas === 0 ? " · faça login em epicbet.com, abra My Bets e rode de novo" : "" },
        // Vem com Sorte (s467): o token mora no `localStorage.authToken`. Sem ele (`semToken`)
        // a aba não está logada; 401 no replay = sessão caída.
        vemcomsorte: { nome: "Vem com Sorte", hook: vcsHookVivo, resp: vcsRespostas, vistos: vcsById.size,
                      extra: vcsErro ? " · " + vcsErro
                           : (vcsSemToken ? " · faça login em vemcomsorte.com e rode de novo" : "") },
        // Shuffle (s401): o token sai de qualquer chamada GraphQL autenticada da página. Sem
        // ele (`semToken`) a sessão não está logada ou a página não carregou os esportes.
        shuffle:    { nome: "Shuffle",    hook: shfHookVivo, resp: shfRespostas, vistos: shfById.size,
                      extra: shfErro ? " · " + shfErro
                           : (shfSemToken ? " · faça login e abra Esportes → Minhas Apostas; rode de novo" : "") },
        // 1win (s413): o token sai de qualquer chamada autenticada do gateway `top-parser`. Sem
        // ele (`semToken`) a sessão não está logada ou a tela de Esportes não carregou.
        "1win":     { nome: "1win",       hook: tpHookVivo, resp: tpRespostas, vistos: tpById.size,
                      extra: tpErro ? " · " + tpErro
                           : (tpSemToken ? " · faça login e abra Esportes → Histórico de apostas; rode de novo" : "") },
        // Vave (s425): o Bearer sai de qualquer chamada de `platform.<host>` ou do
        // `localStorage.customer`. Sem ele (`semToken`) a sessão não está logada.
        vave:       { nome: "Vave",       hook: vvHookVivo, resp: vvRespostas, vistos: vvById.size,
                      extra: vvErro ? " · " + vvErro
                           : (vvSemToken ? " · faça login e abra Perfil → Histórico de apostas; rode de novo" : "") },
        // 20bet (s428): espelho da Vave, o mesmo `vv_inject`.
        "20bet":    { nome: "20bet",      hook: vvHookVivo, resp: vvRespostas, vistos: vvById.size,
                      extra: vvErro ? " · " + vvErro
                           : (vvSemToken ? " · faça login e abra My Bets → Betting history; rode de novo" : "") },
        // Ivibet (s487): espelho da Vave, o mesmo `vv_inject`.
        ivibet:     { nome: "Ivibet",     hook: vvHookVivo, resp: vvRespostas, vistos: vvById.size,
                      extra: vvErro ? " · " + vvErro
                           : (vvSemToken ? " · faça login e abra Perfil → Histórico de apostas; rode de novo" : "") },
        // Sportsbet.io (s428): o Bearer é o cookie `token` ou o header de `/graphql`. Sem ele
        // (`semToken`) a sessão não está logada.
        sportsbetio: { nome: "Sportsbet.io", hook: sbiHookVivo, resp: sbiRespostas, vistos: sbiById.size,
                      extra: sbiErro ? " · " + sbiErro
                           : (sbiSemToken ? " · faça login e abra Minhas Apostas; rode de novo" : "") },
        // Stake.com (s428): o token é o cookie `session` ou o header de `/_api/v1/graphql`.
        stakecom:   { nome: "Stake.com",  hook: stcHookVivo, resp: stcRespostas, vistos: stcById.size,
                      extra: stcErro ? " · " + stcErro
                           : (stcSemToken ? " · faça login e abra Minhas Apostas → Esportes; rode de novo" : "") },
        // Thunderpick (s426): o token sai de qualquer chamada de `/api/` ou do `localStorage`
        // (`thp.sessionData`). Sem ele (`semToken`) a sessão não está logada.
        thunderpick: { nome: "Thunderpick", hook: thpHookVivo, resp: thpRespostas, vistos: thpById.size,
                      extra: thpErro ? " · " + thpErro
                           : (thpSemToken ? " · faça login e abra My Bets; rode de novo" : "") },
        // 3et (s441): a sessão é só o cookie. HTTP 401/403 no replay = deslogado.
        "3et":      { nome: "3et",        hook: etHookVivo, resp: etRespostas, vistos: etById.size,
                      extra: etErro ? " · " + etErro : "" },
        // Cloudbet (s442): os cabeçalhos de auth saem de qualquer chamada de `/sports-api/` da
        // página, que as faz sozinha ao carregar. Sem eles (`semToken`), não está logada.
        cloudbet:   { nome: "Cloudbet",   hook: cbHookVivo, resp: cbRespostas, vistos: cbById.size,
                      extra: cbErro ? " · " + cbErro
                           : (cbSemToken ? " · faça login, espere a página carregar e rode de novo" : "") },
        bet365:     { nome: "Bet365",     hook: b3HookVivo, resp: b3Soma("respostas"), vistos: b3ById.size,
                      // Extras só da Bet365: em quantos frames o inject respondeu (a área de
                      // membros é outra origem, em iframe) e quantas URLs com "history" passaram
                      // sem casar o padrão — separa "não alcancei o frame certo" de "endpoint mudou".
                      // `retidos` separa "não vi nada" de "vi N e todos vieram sem confirmação" —
                      // sem isto o operador lê "0 bilhetes / vistos: 139" e não entende o que houve.
                      extra: " · frames: " + b3PorFrame.size + " · outras URLs de histórico: " + b3Soma("history") +
                             (b3Retidos ? " · RETIDOS por falta de confirmação: " + b3Retidos : "") },
      }[casa];
    };
    const diag = _diagRodada();
    if (!blocos.length) {
      if (diag) {
        const msg = diag.nome + ": 0 bilhetes. Hook: " + (diag.hook ? "ATIVO" : "NÃO carregou") +
                    " · respostas da API: " + diag.resp + " · bilhetes vistos: " + diag.vistos +
                    (diag.extra || "");
        toastLocal(msg, false);
        // Escala ao popup (persistente) SÓ na falha inequívoca: inject não carregou OU o endpoint
        // não respondeu nenhuma vez. "respostas>0 & 0 vistos" fica só no toast — pode ser conta
        // genuinamente vazia, e um alerta persistente viraria falso positivo.
        if (!diag.hook || diag.resp === 0) {
          try { chrome.storage.local.set({ lastError: msg + " — a extensão pode precisar de atualização; avise o suporte." }); } catch (e) {}
        }
      } else {
        toastLocal("Nada coletado — rolagem/estrutura não reconhecida.", false);
      }
      return;
    }
    // 6.5 (s460, auditoria EXT A5): rodada que trouxe bilhetes E teve erro do inject no meio
    // (paginação que caiu, HTTP de erro) era tratada como completa: o erro ia ao console e esta
    // linha apagava o diagnóstico. Agora ela é PARCIAL, com o motivo, na página, no popup e no
    // log do servidor. Dica de login/recarga não é erro de rodada (só existe com 0 bilhetes), e a
    // Bet365 tem aviso próprio (retidos). NÃO cobre: o corte por "30 s parado" e o teto de
    // páginas, que ainda não sobem do inject.
    const parcial = (diag && casa !== "bet365" && diag.extra &&
                     !/fa[çc]a login|recarregue|abra |espere a p[áa]gina/i.test(diag.extra))
      ? diag.nome + ": " + diag.extra.replace(/^\s*·\s*/, "") : "";
    if (!parcial) {
      try { chrome.storage.local.remove("lastError"); } catch (e) {}   // rodada OK → limpa diagnóstico antigo
    } else {
      try { chrome.storage.local.set({ lastError: "Captura PARCIAL — " + parcial + ". " + blocos.length +
        " bilhete(s) foram enviados, mas a casa pode ter mais. Rode de novo para completar." }); } catch (e) {}
    }
    // BANCA antes de enviar. O envio é ÚNICO (tudo de uma vez, no fim da varredura). Se a
    // sessão morreu no meio da raspagem — restart do servidor (as sessões vivem em memória)
    // OU queda de rede — o POST volta 401/erro e, até aqui, os minutos de serviço raspado eram
    // DESCARTADOS sem recuperação (o `sendMessage` era fire-and-forget, ninguém via a falha).
    // Agora: guarda em `envioPendente`, ESPERA o {ok} do background e só limpa o banco se
    // enviou de fato. Falhou → mantém guardado e o popup mostra "Reenviar" (sem re-raspar nada).
    const texto = blocos.join("\n\n");
    // 7.2 (s460, auditoria EXT A7): `envioPendente` era UM slot (a 2ª rodada apagava a 1ª),
    // sem destino (o Reenviar mandava para qualquer conta pareada depois) e a gravação que
    // falhava era engolida com "nada foi perdido". Agora é uma FILA com casa, conta e dono, e
    // o aviso só promete o que de fato ficou guardado.
    await _enviarRodada(texto, blocos.length, cfg, parcial);
    // Bet365: bilhete visto mas sem `confirmation` foi RETIDO (ver `b3Emissivel`). O aviso vai
    // para a TELA e para o popup porque o log do console JÁ EXISTIA e passou despercebido — foram
    // 139 linhas erradas numa captura só (s244). Sobe 64px para não empilhar no toast do envio.
    if (casa === "bet365" && b3Retidos > 0) {
      const av = "Bet365: " + b3Retidos + " bilhete(s) NÃO foram enviados — a página não devolveu a " +
                 "confirmação deles, então estão sem código e sem data. Rode de novo: os que " +
                 "faltaram são tentados outra vez. Se insistir, estreite a janela na tela da casa " +
                 "('Últimas 24 horas' / 'Últimas 48 horas') e rode de novo.";
      toastLocal(av, false, 64);
      try { chrome.storage.local.set({ lastError: av }); } catch (e) {}
    }
  }

  // ── Fila de envios pendentes (7.2, s460) ────────────────────────────────────────────────
  // Lista em `enviosPendentes`, mesma chave que o popup lê. Teto de 10 rodadas: acima disso a
  // mais antiga sai, e o popup DIZ que saiu (nunca poda muda). Devolve true se gravou.
  const PEND_TETO = 10;
  async function _pendGuardar(item) {
    try {
      const st = await chrome.storage.local.get(["enviosPendentes", "envioPendente", "pendDescartados"]);
      const fila = Array.isArray(st.enviosPendentes) ? st.enviosPendentes.slice() : [];
      if (st.envioPendente && st.envioPendente.texto) {   // slot antigo (até 0.7.88) entra na fila
        fila.push(Object.assign({ id: "legado", parceiro: "", dono: "" }, st.envioPendente));
      }
      fila.push(item);
      let descartados = 0;
      while (fila.length > PEND_TETO) { fila.shift(); descartados++; }
      const novo = { enviosPendentes: fila };
      if (descartados) novo.pendDescartados = (Number(st.pendDescartados) || 0) + descartados;   // soma até o popup avisar
      await chrome.storage.local.set(novo);
      await chrome.storage.local.remove("envioPendente");
      return true;
    } catch (e) {
      return false;
    }
  }
  // O envio de uma rodada: guarda na fila, pede ao background, tira da fila só no {ok}.
  // s471: saiu de dentro do `iniciarRobo` para o harness exercer o fluxo de verdade (o
  // caso `envio_recusado`), sem montar a página inteira. Comportamento idêntico ao de antes,
  // tirando o aviso de falha, que agora diz a causa.
  async function _enviarRodada(texto, n, cfg, parcial) {
    const pendId = Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
    const guardou = await _pendGuardar({ id: pendId, texto: texto, n: n, casa: cfg.casa || "",
                                         parceiro: cfg.parceiro || "", dono: cfg.dono || "",
                                         ts: Date.now(), parcial: parcial });
    toastLocal(n + " bilhete(s) coletado(s), enviando…", true);
    let resp = null;
    try { resp = await chrome.runtime.sendMessage({ type: "ENVIAR_TEXTO", texto: texto, parcial: parcial }); } catch (e) {}
    _enviarCruDaRodada();   // s409: o cru vai DEPOIS do texto, separado e sem espera
    if (resp && resp.ok) {
      await _pendRemover(pendId);
      if (parcial) toastLocal("Captura PARCIAL — " + parcial + ". Rode de novo para completar.", false, 64);
    } else if (guardou) {
      // O texto ficou na fila. s471: o aviso diz a causa que o background devolveu. Antes era
      // sempre "a conexão caiu", e esse toast fixo COBRIA o do background com o motivo real
      // (409 de conta errada): o tester reinstalou a extensão achando que estava corrompida.
      const recusa = !!(resp && resp.tipo === "recusa");
      if (resp && resp.motivo) await _pendAnotar(pendId, resp.tipo || "", resp.motivo);
      toastLocal(_avisoEnvioFalhou(n, resp), false, 0, recusa ? 12000 : 0);
    } else {
      toastLocal(n + " bilhete(s) NÃO foram enviados e não couberam na memória da extensão. Rode a captura de novo depois de reconectar.", false);
    }
    return resp;
  }

  // s471: o texto do aviso de envio que falhou, pela causa que o background devolveu
  // (`enviarTexto` → {tipo, motivo}). Só "rede" (ou resposta nenhuma) é "a conexão caiu".
  function _avisoEnvioFalhou(n, resp) {
    const tipo = resp && resp.tipo;
    if (tipo === "recusa" && resp.motivo) {
      return n + " bilhete(s) guardados e NÃO enviados. O Sharpen recusou: " + resp.motivo;
    }
    if (tipo === "sessao") {
      return n + " bilhete(s) guardados: a sessão expirou. Reconecte no popup e clique Reenviar (nada foi perdido).";
    }
    return n + " bilhete(s) guardados: a conexão caiu no envio. Reconecte no popup e clique Reenviar (nada foi perdido).";
  }
  // Grava na rodada guardada por que ela não subiu, para o popup dizer o mesmo no banner.
  async function _pendAnotar(id, tipo, motivo) {
    try {
      const st = await chrome.storage.local.get("enviosPendentes");
      const fila = (Array.isArray(st.enviosPendentes) ? st.enviosPendentes : [])
        .map((p) => (p.id === id ? Object.assign({}, p, { falhaTipo: tipo, falhaMotivo: String(motivo).slice(0, 400) }) : p));
      await chrome.storage.local.set({ enviosPendentes: fila });
    } catch (e) {}
  }
  async function _pendRemover(id) {
    try {
      const st = await chrome.storage.local.get("enviosPendentes");
      const fila = (Array.isArray(st.enviosPendentes) ? st.enviosPendentes : []).filter((p) => p.id !== id);
      await chrome.storage.local.set({ enviosPendentes: fila });
    } catch (e) {}
  }

  // Estratégia genérica (Betano & cia): rola e colhe blocos de texto, dedup por
  // conteúdo. Retorna os blocos coletados.
  async function roboScroll(ctx) {
    const cont = acharScroll();
    const vistos = new Set(), blocos = [];
    let passou = false;
    const push = (t) => {
      t = (t || "").trim();
      const k = t.replace(/\s+/g, " ").toLowerCase();
      if (k.length >= 20 && !vistos.has(k)) {
        vistos.add(k); blocos.push(t);
        for (const ts of parseDatas(k)) { if (ts < ctx.cutoff && ts > ctx.pisoSanidade) passou = true; }
      }
    };
    const coletar = () => {
      const raiz = esDoc(cont) ? document.body : cont;
      let partes = (raiz.innerText || "").split(/\n\s*\n+/);
      if (partes.length <= 2) {
        const cards = acharCards(cont);
        if (cards && cards.length) partes = cards.map((el) => el.innerText);
      }
      partes.forEach(push);
      ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
    };
    sTo(cont, 0); await sleep(450);
    let estavel = 0, voltas = 0;
    while (!ctx.parar() && voltas < 400) {
      voltas++;
      coletar();
      if (passou && voltas >= 2) break;
      const top = sTop(cont), max = sMax(cont);
      if (top >= max - 2) { coletar(); break; }
      sTo(cont, top + sClient(cont) * 0.8);
      await sleep(380);
      if (Math.abs(sTop(cont) - top) < 2) { if (++estavel > 3) break; } else estavel = 0;
    }
    coletar();
    return blocos;
  }

  // ── Superbet modo API (sem clique) ───────────────────────────────────────────
  // Chama a MESMA API que a página usa (GET /tickets?status=finished, header
  // sessionId, paginação por lastId = o cursor de código). Dado estruturado e exato:
  // ticketId, coefficient (odd), payment.stake, status, dateReceived, events[].
  // Data → fuso America/São_Paulo (a API vem em UTC; sem conversão a data pula 1 dia).
  const _dbr = (iso) => {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d)) return "";
    const p = new Intl.DateTimeFormat("pt-BR", { timeZone: "America/Sao_Paulo", day: "2-digit", month: "2-digit", year: "numeric" }).formatToParts(d);
    const g = (t) => (p.find((x) => x.type === t) || {}).value || "";
    return g("day") + "/" + g("month") + "/" + g("year");
  };
  const _brl = (x) => (typeof x === "number") ? x.toFixed(2).replace(".", ",") : (x != null ? String(x) : "");
  // MOEDA que a casa informa no bilhete (s391). O inject sempre a leu e o formatador a
  // jogava fora: o servidor nunca soube em que moeda a casa falou. A linha sai SÓ quando
  // NÃO é real (`BRL`, `R$` e vazio não escrevem nada), e isso é load-bearing: o texto das
  // casas em real fica byte a byte igual, o hash do `bloco_visto` não muda e a barreira de
  // recaptura não manda reler a base inteira. Quem decide se a moeda contradiz a CONTA é o
  // servidor (`cambio.moedas_do_texto` + `/salvar`); aqui só se transporta o que a casa disse.
  const _moedaNaoReal = (m) => {
    const t = String(m == null ? "" : m).trim();
    return (!t || /^(brl|r\$)$/i.test(t)) ? "" : t;
  };
  const _linhaMoeda = (L, m) => { const t = _moedaNaoReal(m); if (t) L.push("Moeda: " + t); };
  // CARIMBO DE COLOCAÇÃO (s391), `AAAAMMDDhhmmss` em São Paulo — a mesma linha que a Bet365
  // manda e que o servidor lê do texto cru (`carimbos_do_texto`). Em conta de outra moeda ele
  // decide o DIA DA COTAÇÃO: sem ele, o `/salvar` usava a data do EVENTO, e aberta com jogo
  // amanhã ficava sem cotação (DEX Sport, 10 de 12). Só sai quando a moeda NÃO é real, pelo
  // mesmo motivo da linha `Moeda:`: casa em real fica byte a byte igual.
  const _linhaCarimbo = (L, epochS, m) => {
    if (!_moedaNaoReal(m) || epochS == null || !isFinite(epochS)) return;
    const p = new Intl.DateTimeFormat("en-CA", {
      timeZone: "America/Sao_Paulo", year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
    }).formatToParts(new Date(epochS * 1000));
    const g = (t) => (p.find((x) => x.type === t) || {}).value || "";
    const hh = g("hour") === "24" ? "00" : g("hour");
    L.push("Carimbo de colocação: " + g("year") + g("month") + g("day") + hh + g("minute") + g("second"));
  };
  // Odd SEMPRE completa (regra primordial: nunca encurtar). Só tira ruído de float
  // (ex.: 2.2700000000000002 → 2,27), mantendo toda a precisão real.
  const _odd = (x) => (x == null) ? "" : (Math.round(x * 1e8) / 1e8).toString().replace(".", ",");
  // Betano: Stake/Return vêm como string BRL pt-BR ("R$1.914,56" = ponto milhar, vírgula
  // decimal) → número. Odd vem como string com PONTO decimal ("2.02", "33.32") → número.
  // São gramáticas diferentes: nunca usar o parser de dinheiro numa odd (comeria o ponto).
  const _brlNum = (s) => {
    if (typeof s === "number") return s;
    const n = parseFloat(String(s || "").replace(/[^\d,.-]/g, "").replace(/\./g, "").replace(",", "."));
    return isNaN(n) ? null : n;
  };
  const _oddNum = (x) => {
    if (typeof x === "number") return x;
    const n = parseFloat(String(x || "").replace(",", "."));
    return isNaN(n) ? null : n;
  };
  // BETesporte: `date` vem SEM timezone ("2026-07-02T10:55:18") = já local (America/São
  // Paulo). Só recorta AAAA-MM-DD → DD/MM/AAAA. NÃO usar `_dbr` (converte de UTC → pula 1 dia).
  const _dbrBE = (s) => {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(s || ""));
    return m ? (m[3] + "/" + m[2] + "/" + m[1]) : "";
  };
  // Betfair: `settledDate`/`placedDate` vêm como "12-jul-26 17:33:53" — mês PT abreviado,
  // JÁ em horário local (o mesmo do extrato). Só converte DD-mmm-YY → DD/MM/AAAA. NÃO usar
  // `_dbr` (é p/ ISO UTC → pularia 1 dia). Espelha o `_betfair_data` do backend.
  //
  // O PONTO da abreviação é OPCIONAL (`\.?`). Em 25/07/2026 a Betfair passou a emitir
  // "18-jul.-26 12:12:42" (abreviação pt-BR correta, com ponto) no lugar de "18-jul-26".
  // O regex antigo casava "jul", esperava "-" e encontrava "." → NÃO casava → data vazia em
  // 100% dos bilhetes. Como Data é a 1ª coluna do TSV, a linha inteira saía deslocada e era
  // rejeitada no /salvar: 5 dias de bilhetes liquidados não entraram (sessão 191). Aceitar o
  // ponto é estritamente permissivo — o formato sem ponto segue casando igual.
  const _MESES_BF = { jan: "01", fev: "02", mar: "03", abr: "04", mai: "05", jun: "06",
                      jul: "07", ago: "08", set: "09", out: "10", nov: "11", dez: "12" };
  const _dbrBF = (s) => {
    const m = /^\s*(\d{1,2})-([a-zç]{3})\.?-(\d{2})/.exec(String(s || "").toLowerCase());
    if (!m) return "";
    const mes = _MESES_BF[m[2]];
    return mes ? (m[1].padStart(2, "0") + "/" + mes + "/20" + m[3]) : "";
  };

  function formatTicket(t) {
    const pay = t.payment || {};
    const win = t.win || {};
    const stake = pay.stake != null ? pay.stake : pay.total;
    const evs = t.events || [];
    // Bilhete da aba "Em aberto" (URL status=active): ainda não liquidou. Sobe SEM
    // resultado (a IA deixa a coluna Resultado vazia → o backend grava 'aberta'); a odd
    // vai a estrutural (coefficient). Quando fechar, a re-extração (mesmo ticketId) faz
    // UPSERT e atualiza resultado/odd. Nunca liquidar um aberto pelo status.
    const aberta = !!t.__aberta;
    const cashout = !aberta && !!win.isCashedOut;
    const L = [];
    L.push("[Código: " + (t.ticketId || "") + "]");
    // Data = a do EVENTO mais recente (quando o bilhete resolve), não a de criação.
    const datasEv = evs.map((e) => (e.date ? Date.parse(e.date) : NaN)).filter((x) => !isNaN(x));
    const dataJogo = datasEv.length ? new Date(Math.max.apply(null, datasEv)).toISOString() : t.dateReceived;
    L.push("Data: " + _dbr(dataJogo));
    L.push("Apostado em: " + _dbr(t.dateReceived));
    L.push("Stake: " + _brl(stake));
    if (pay.bonusAmount) L.push("Freebet incluído: " + _brl(pay.bonusAmount) + " (dinheiro real = stake − freebet)");
    // Odd COMPLETA p/ cálculo: em VITÓRIA com boost (SUPERTURBO) a coefficient é
    // PRÉ-boost → a odd efetiva (que reconstrói o retorno) = retorno ÷ stake. Aberta =
    // coefficient estrutural (sem retorno realizado ainda).
    const efetiva = (!aberta && t.status === "win" && !cashout && win.payoff > 0 && stake > 0)
      ? (win.payoff / stake) : t.coefficient;
    L.push("Odd total: " + _odd(efetiva));
    // Resultado bruto: a IA/CASA_SUPERBET aplica a regra (win→W, lost→L, cashout→V/W).
    let st = aberta ? "em aberto (aguardando resultado — NÃO liquidar; sem resultado)"
                    : (cashout ? "cashout" : (t.status || ""));
    // Em aberto, `win.payoff` é ganho POTENCIAL (não realizado) → rotula como tal.
    L.push("Status: " + st + (win.payoff != null ? ((aberta ? " · ganho potencial " : " · retorno ") + _brl(win.payoff)) : ""));
    L.push("Seleções (" + evs.length + "):");
    for (const e of evs) {
      const nome = Array.isArray(e.name) ? e.name.join(" — ") : (e.name || "");
      const mkt = (e.market && e.market.name) || "";
      let sel = (e.odd && e.odd.name) || "";
      if (sel && sel === mkt) sel = "";   // evita duplicação (mercado == seleção)
      let desc = [mkt, sel].filter(Boolean).join(" — ");
      // Criar Aposta / bet-builder: mercado/odd vazios no topo → as sub-seleções ficam
      // em eventComponents (cada uma: market.name + oddComponent.name).
      const comps = Array.isArray(e.eventComponents) ? e.eventComponents : [];
      if (!desc && comps.length) {
        desc = comps.map((c) => {
          const cm = (c.market && c.market.name) || "";
          const cs = (c.oddComponent && c.oddComponent.name) || "";
          return [cm, cs].filter(Boolean).join(": ");
        }).filter(Boolean).join(" + ");
      }
      const oc = e.odd && e.odd.coefficient;
      const dt = _dbr(e.date);
      L.push("  • " + (dt ? dt + " · " : "") + nome + (desc ? " · " + desc : "") +
             (oc != null ? " @ " + _odd(oc) : ""));
    }
    return L.join("\n");
  }

  // Modo passivo: rola a lista p/ a página paginar (lazy-load) e vai consumindo os
  // tickets que o sb_inject captura das RESPOSTAS da API (JSON exato do site). Sem
  // clique. Para no stopId (copiar dele pra cima) ou na janela de dias.
  // Scroller da lista: `.sb-my-bets__items` se ele mesmo rolar; senão o maior
  // scroller da página (geralmente o document).
  function acharScrollSuperbet() {
    const c = document.querySelector(".sb-my-bets__items");
    if (c && c.scrollHeight > c.clientHeight + 20) return c;
    return acharScroll();
  }

  async function roboSuperbetPassive(ctx) {
    const cont = acharScrollSuperbet();
    const blocos = [], usados = new Set();
    let travado = false;
    // Aba "Em aberto" (/minhas-apostas/abertos): abertas são recentes → a janela de dias
    // NÃO corta (senão uma liquidada velha ainda em memória interromperia antes das abertas).
    const naAbaAberta = /abertos/i.test(location.pathname);

    const processar = () => {
      for (const t of sbById.values()) {
        const cod = (t.ticketId || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }   // último já extraído
        usados.add(cod);
        const dt = t.dateReceived ? Date.parse(t.dateReceived) : NaN;
        // Janela de dias corta só LIQUIDADAS e só fora da aba Em aberto.
        const passou = !naAbaAberta && !t.__aberta && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicket(t));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }   // passou da janela → para
      }
    };

    // Pede ao sb_inject o que ele já capturou (a 1ª página vem no load da página,
    // antes deste content script estar pronto pra ouvir).
    try { window.postMessage({ __sharpenupSBReq: true }, "*"); } catch (e) {}
    await sleep(250);
    processar();                 // o que já veio no load da página

    // Rola JANELA + container até o fim, repetidamente, até a página parar de trazer
    // bilhetes novos (dispara o lazy-load independe de qual elemento rola de fato).
    let semNovo = 0, ultTotal = -1, voltas = 0;
    while (!ctx.parar() && !travado && voltas < 500) {
      voltas++;
      try { window.scrollTo(0, document.documentElement.scrollHeight); } catch (e) {}
      try { if (cont && cont !== document.scrollingElement && cont !== document.documentElement) cont.scrollTop = cont.scrollHeight; } catch (e) {}
      await sleep(700);
      processar();
      if (travado) break;
      if (sbById.size > ultTotal) { ultTotal = sbById.size; semNovo = 0; }
      else if (++semNovo >= 5) break;   // 5 rolagens sem nada novo → fim da lista
    }
    processar();
    console.log("[SharpenUp] passivo: " + blocos.length + " bilhete(s) · sbById=" + sbById.size +
                " · aba=" + (naAbaAberta ? "abertas" : "liquidadas"));
    return blocos;
  }

  // ── BETesporte modo API (sem clique) ─────────────────────────────────────────
  // Formata 1 item da /api/bet/RequestUserTickets no bloco de texto que a IA lê
  // (mesmo marcador "[Código: …]" da Superbet → o backend split/dedupa por ele).
  // Status: 1=Perdido(L), 2=Ganho(W) — os únicos observados. Perna ABERTA (openBetsCount>0)
  // → sobe SEM resultado ('aberta'; UPSERT por código atualiza quando fechar). Devolvido/
  // Encerrado/Cancelado ainda sem amostra → "a conferir" (regra da casa: nunca chutar resultado).
  function formatTicketBE(t) {
    const L = [];
    L.push("[Código: " + (t.id != null ? t.id : "") + "]");
    L.push("Data: " + _dbrBE(t.date));
    L.push("Stake: " + _brl(t.value));
    L.push("Odd: " + _odd(t.odd));
    // "possibleReturn" = value × odd = retorno POTENCIAL (não o realizado). Rotulado
    // como tal p/ a IA nunca confundir o potencial de um bilhete PERDIDO com vitória —
    // quem decide W/L é o Status. Em W, potencial = realizado (cross-check: ÷ stake = odd).
    if (t.possibleReturn != null) L.push("Retorno potencial: " + _brl(t.possibleReturn));
    if (t.cashoutValue && t.cashoutValue > 0) L.push("Cashout: " + _brl(t.cashoutValue));
    let st;
    // Aberta (perna ainda não liquidada): sobe SEM resultado → o backend grava 'aberta'
    // e faz UPSERT por código quando o bilhete fechar (atualiza, não duplica). Sinal
    // explícito (igual à Betano) p/ a IA deixar a coluna Resultado vazia, nunca chutar.
    if (t.openBetsCount && t.openBetsCount > 0) st = "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    else if (t.status === 1) st = "1 (Perdido → L)";
    else if (t.status === 2) st = "2 (Ganho → W)";
    else st = t.status + " (a conferir — não liquidar automaticamente)";
    L.push("Status: " + st);
    const mercado = (t.betNome || "").trim();
    const titulo = (t.partidaNome || t.homeTeamName || "").trim();
    if (mercado) L.push("Mercado: " + mercado);
    if (titulo && titulo !== mercado) L.push("Título: " + titulo);
    if (t.optionNome) L.push("Seleção: " + t.optionNome);
    return L.join("\n");
  }

  // ── Betano modo API (sem clique) ─────────────────────────────────────────────
  // Formata 1 bilhete da /api/ma/bet/bet-history-v3 no bloco de texto que a IA lê (mesmo
  // marcador "[Código: …]" das outras casas → o backend split/dedupa por ele). Datas em
  // UTC ("…Z") → America/São_Paulo (_dbr). Fiel ao CASA_BETANO §4/§5/§11:
  //   • Data = PlacedAt (colocação; proxy do evento p/ mesmo-dia — a casa não expõe a do jogo).
  //   • Status do bilhete: 2=Ganho→W · 3=Perdido→L · 0=Devolvido/Anulado→V. `Return` cruza
  //     (Ganhos=0→L, =Stake→V, >Stake→W) — quem decide W/L/V é o pipeline, não a extensão.
  //   • Odd: W = Retorno÷Stake com precisão total (respeita boost, §11) · L/V = odd combinada
  //     estrutural (DecimalOdds; já é o produto das seleções nas múltiplas).
  //   • RETORNO = `Return` + `BonusOffer.Winnings`. O boost `Criar Aposta Turbinada +N%`
  //     (§6) é pago POR FORA do `Return` e vale N% do LUCRO — ver `_bonusBN`.
  const _TIPO_BN = { Single: "Simples", Double: "Dupla", Triple: "Tripla" };

  // Dinheiro do boost `Criar Aposta Turbinada +N%` (`CASA_BETANO §6`), em `BonusOffer`:
  //
  //   { WinningPercentage: 25, Winnings: 149.175, IsMax: false, MaxValue: 25000, ... }
  //
  // Ele fica FORA do `Return` (bilhete 20712642016: 306 × 2,95 = `Return` 902,70, e o
  // turbo 149,175 = 25% do lucro de 596,70, pago à parte). A casa mostra os dois valores
  // separados no card, e o "Ganhos" do card é o `Return` PRÉ-boost — foi essa leitura que
  // gravou o bilhete 21048480456 com odd 2,32 em vez de 2,65 (R$165 a menos de P/L).
  //
  // Fail-closed de propósito: só NÚMERO vira dinheiro aqui. `Winnings` como string entraria
  // na ambiguidade BR×EN que o `_brlNum` resolve para dinheiro e que destruiria um decimal
  // com ponto ("149.175" viraria 149175) — sem amostra dessa forma, não se adivinha.
  // Valor CRU, sem arredondar: (902,70 + 149,175) ÷ 306 = 3,4375 exato, que é a odd limpa
  // do boost (1 + 1,95 × 1,25). Arredondar antes trocaria isso por uma dízima.
  function _bonusBN(t) {
    const bo = t && t.BonusOffer;
    if (!bo) return null;
    const num = (x) => (typeof x === "number" && isFinite(x) && x > 0) ? x : null;
    return num(bo.Winnings) || num(bo.WinningsWithCurrency && bo.WinningsWithCurrency.Amount);
  }
  function formatTicketBN(t) {
    const L = [];
    // Bilhete da aba "Em aberto": ainda não liquidou. Sobe SEM resultado (a IA deixa a
    // coluna Resultado vazia → o backend grava 'aberta'). A odd vai a estrutural
    // (DecimalOdds); quando o bilhete fechar, a re-extração (mesmo BetId) faz UPSERT e
    // atualiza resultado/odd. Nunca liquidar um bilhete aberto pelo Status numérico.
    const aberta = !!t.__aberta;
    const stake = _brlNum(t.Stake);
    const ret = _brlNum(t.Return);                     // o que o `Return` da API diz (PRÉ-boost)
    // Turbo pago por fora (§6). Em ABERTA o `Winnings` é potencial e NÃO entra em conta
    // nenhuma: bilhete sem resultado não recebe número de retorno (regra travada no caso
    // do harness). `retTot` é o retorno REALIZADO, e é ele que manda na odd e no Status.
    const bonus = aberta ? null : _bonusBN(t);
    const retTot = (ret != null && bonus) ? (ret + bonus) : ret;
    const legs = Array.isArray(t.Legs) ? t.Legs : [];
    const legItems = [];
    for (const lg of legs) for (const li of (lg.LegItems || [])) legItems.push(li);
    const criarAposta = legItems.some((li) => li.ComboLegType === 1);

    L.push("[Código: " + (t.BetId != null ? t.BetId : "") + "]");
    L.push("Data: " + _dbr(t.PlacedAt));
    let tipo = _TIPO_BN[t.Type];
    if (!tipo) {
      const acc = t.Accumulator || "";
      // "3-fold" etc. serve; o placeholder cru "{number}-fold" da API não → usa a contagem de pernas.
      if (acc && acc !== "Single" && acc.indexOf("{") < 0) tipo = acc;
      else if (legItems.length > 1) tipo = legItems.length + "-seleções";
      else tipo = t.Type || "";
    }
    if (criarAposta) tipo = (tipo ? tipo + " " : "") + "(Criar Aposta)";
    if (tipo) L.push("Tipo: " + tipo);
    L.push("Stake: " + _brl(stake));

    // Resultado bruto — a IA/CASA_BETANO aplica a regra final. Status do bilhete:
    //   2=Ganho→W · 3=Perdido→L · 0=Devolvido/Anulado→V · 6=Cash Out (regra financeira §7).
    // Cashout (Status 6, confirmado): sacado = stake → V (odd exibida) · ≠ stake → W
    // (Odd = Cashout÷Stake; cobre o parcial: retorno<stake vira W com odd<1, preserva o recuperado).
    const cashout = !aberta && ((t.Status === 6) || !!t.IsCreditCashout);
    const cashoutEqStake = cashout && ret != null && stake != null && Math.abs(ret - stake) < 0.005;
    let stTxt;
    if (aberta) stTxt = "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    else if (cashoutEqStake) stTxt = "Cash Out (sacado = stake) → V";
    else if (cashout) stTxt = "Cash Out (sacado ≠ stake) → W";
    else if (t.Status === 2) stTxt = "Ganho → W";
    else if (t.Status === 3) stTxt = "Perdido → L";
    else if (t.Status === 0) stTxt = "Devolvido/Anulado → V";
    else stTxt = t.Status + " (a conferir — não liquidar automaticamente)";
    // Em aberto: `Return` é potencial (não realizado) → rotula como tal p/ a IA nunca
    // confundir com vitória. Liquidado: `Return` + o turbo = o retorno real.
    //
    // ⚠️ É ESTA LINHA que o gate determinístico do backend lê (`_financeiro_do_texto` só
    // procura o retorno DENTRO do `Status:`). Se o turbo não entrasse aqui, o gate
    // reescreveria de volta para a odd pré-boost toda vez que a IA acertasse a turbinada.
    const retTxt = (bonus && retTot != null)
      ? ("R$" + _brl(retTot) + " (pago " + t.Return + " + turbo R$" + _brl(bonus) + ")")
      : t.Return;
    L.push("Status: " + stTxt + (t.Return != null ? ((aberta ? " · Retorno potencial " : " · Retorno ") + retTxt) : ""));
    if (cashout && t.Return != null) L.push("Cash Out: " + t.Return);   // sinal explícito p/ o pipeline
    // Rastro do boost em linha própria: a composição do dinheiro, para a IA e para quem
    // confere o bloco contra o card. Em ABERTA sai SEM valor — o `+N%` é informação do
    // bilhete, o dinheiro ainda não existe.
    const boPct = (t.BonusOffer && typeof t.BonusOffer.WinningPercentage === "number")
      ? " +" + t.BonusOffer.WinningPercentage + "%" : "";
    if (bonus && retTot != null) {
      L.push("Boost: Criar Aposta Turbinada" + boPct + " · pago pela casa R$" + _brl(ret) +
             " + turbo R$" + _brl(bonus) + " = retorno R$" + _brl(retTot) +
             (t.BonusOffer && t.BonusOffer.IsMax ? " (teto da campanha)" : ""));
    } else if (aberta && boPct) {
      L.push("Boost: Criar Aposta Turbinada" + boPct +
             " (pago por fora da odd se ganhar — valor ainda não realizado)");
    }

    // Odd total: W (Ganho OU cashout≠stake) = Retorno÷Stake (retorno JÁ com o turbo, §6/§11);
    // L/V/cashout=stake e ABERTA = odd combinada estrutural (DecimalOdds; já é o produto das
    // pernas nas múltiplas). Em L o `Return` é 0 e o turbo não existe: a odd segue a exibida.
    const oddW = !aberta && retTot != null && stake > 0 && (t.Status === 2 || (cashout && !cashoutEqStake));
    const oddTot = oddW ? (retTot / stake)
                 : (typeof t.DecimalOdds === "number" ? t.DecimalOdds : _oddNum(t.Odds));
    L.push("Odd total: " + _odd(oddTot) + (oddW ? " (= Retorno ÷ Stake)" : ""));

    L.push("Seleções:");
    for (const li of legItems) {
      const legOdd = (typeof li.DecimalOdds === "number") ? li.DecimalOdds : _oddNum(li.Odds);
      const sels = Array.isArray(li.Selections) ? li.Selections : [];
      if (li.ComboLegType === 1 && sels.length > 1) {
        // Criar Aposta: sub-seleções combinadas numa perna, odd única (não repetir por sub).
        const game = (sels[0] && sels[0].Game) || "";
        L.push("  • [Criar Aposta @ " + _odd(legOdd) + "]" + (game ? " " + game : "") + ":");
        for (const s of sels) L.push("      - " + (s.Title || "") + (s.Market ? " · " + s.Market : ""));
      } else {
        for (const s of sels) {
          const so = _oddNum(s.Odd);
          const boost = (s.OddsBeforeEnhancement && s.OddsBeforeEnhancement !== s.Odd)
            ? " (sem boost " + String(s.OddsBeforeEnhancement).replace(".", ",") + ")" : "";
          const partes = [s.Sport, s.Game, s.Market, s.Title].filter(Boolean).join(" · ");
          L.push("  • " + partes + " @ " + _odd(so != null ? so : legOdd) + boost);
        }
      }
    }
    return L.join("\n");
  }

  // ── Betfair modo API (sem clique) ─────────────────────────────────────────────
  // Formata 1 bilhete do POST /activity/sportsbook no bloco de texto que a IA lê (mesmo
  // marcador "[Código: O/…]" das outras casas passivas → o backend split/dedupa por ele).
  // Datas: settledDate/placedDate vêm "DD-mmm-YY HH:MM:SS" JÁ em horário local (_dbrBF).
  // Fiel ao CASA_BETFAIR §4/§5/§11:
  //   • Data = settledDate (RESOLUÇÃO — existe até nas perdas, ao contrário do extrato CSV).
  //   • Status: WON→W · LOST→L · VOID→V · cashout (fullCashout/isPartialCashOut) → regra §7.
  //   • Odd: W = rawPotentialReturn÷rawStake (precisão total, respeita boost/ODDSBOOST) ·
  //     L/V = odd exibida (originalOdds.decimal, nunca 0/1) · múltipla = combinedOdds.
  const _TIPO_BF = { SGL: "Simples" };
  function formatTicketBF(t) {
    const L = [];
    const stake = (typeof t.rawStake === "number") ? t.rawStake : _brlNum(t.stake);
    const ret = (typeof t.rawPotentialReturn === "number") ? t.rawPotentialReturn : _brlNum(t.potentialReturn);
    const oddDec = _oddNum((t.originalOdds && t.originalOdds.decimal) || t.combinedOdds);
    const combined = _oddNum(t.combinedOdds);
    const parts = Array.isArray(t.parts) ? t.parts : null;
    const st = String(t.status || t.result || "").toUpperCase();
    const isMult = (t.betType && t.betType !== "SGL") || (parts && parts.length > 1) || combined != null;

    L.push("[Código: " + (t.betId || "") + "]");
    L.push("Data: " + _dbrBF(t.settledDate));   // resolução (col Data); nunca a colocação
    if (t.placedDate) L.push("Apostado em: " + _dbrBF(t.placedDate));
    if (t.sportName) L.push("Esporte (casa): " + t.sportName + (t.competitionName ? " · " + t.competitionName : ""));

    L.push("Tipo: " + (_TIPO_BF[t.betType] || (isMult ? "Múltipla" : "Simples")));
    L.push("Stake: " + _brl(stake));
    // Freebet faz PARTE do stake (dinheiro real = stake − freebet) → não pode ser MAIOR
    // que o stake. Valor absurdo (visto num Each Way de outright: 10000 num stake de 200)
    // = leitura errada do campo → não exibe, senão gera "dinheiro real" negativo.
    if (t.stakeBonus) {
      const fb = _brlNum(t.stakeBonus);
      if (fb != null && fb > 0 && fb <= stake)
        L.push("Freebet incluído: " + _brl(fb) + " (dinheiro real = stake − freebet)");
    }

    // Status/resultado bruto — a IA/CASA_BETFAIR aplica a regra final (nunca copiar o
    // código visual V/P/N da tela; aqui já vem o status textual limpo do JSON).
    const cashout = !!t.fullCashout || !!t.isPartialCashOut;

    // `status` fora de WON/LOST/VOID num bilhete JÁ LIQUIDADO → quem decide é a conferência
    // financeira do CASA_BETFAIR §5 (`Ganhos = 0` → L · `= Valor Apostado` → V · `>` → W).
    // Caso real: Each Way com `status:"PLACED"` (= "colocou", não "em aberto") e
    // `result:"SETTLED"` + `settledDate` — o código lia o status cru, dizia "a conferir", a
    // IA deixava a coluna Resultado vazia e o bilhete virava `aberta` para sempre; um W de
    // R$530 sobre R$200 ficou fora do P/L desde 20/07 (s195). Só age em bilhete liquidado:
    // aposta genuinamente em aberto NÃO tem `settledDate` nem `result` de liquidação, então
    // segue caindo no "a conferir" e sobe sem resultado, como deve.
    const _RES_LIQ = ["SETTLED", "WON", "LOST", "VOID", "CASHED_OUT"];
    const liquidado = !!t.settledDate || _RES_LIQ.indexOf(String(t.result || "").toUpperCase()) >= 0;
    let stFin = "";   // código deduzido pelo DINHEIRO quando o rótulo não resolve
    if (!cashout && liquidado && ret != null && stake > 0 &&
        st !== "WON" && st !== "LOST" && st !== "VOID") {
      if (ret === 0) stFin = "L";
      else if (Math.abs(ret - stake) < 0.005) stFin = "V";
      else if (ret > stake) stFin = "W";
      // 0 < Retorno < Stake não é coberto pelo §5 → fica "a conferir" (nunca chutar).
    }

    // ABERTA (aba "Aberta", `status:"OPEN"`): sem `settledDate` e sem `result` de liquidação.
    // Sobe SEM resultado — MASTER_RESULTADO §1.1: nunca chutar o resultado de uma aposta
    // aberta. A Data fica VAZIA de propósito (a coluna Data É a data de resolução, §4.A, e
    // ela ainda não existe); quando o bilhete liquidar, o UPSERT por código preenche.
    const aberta = !liquidado && (st === "OPEN" || !!t.__aberta);

    // CASH OUT: o rótulo `status` é INÚTIL aqui — o mesmo desfecho aparece como "LOST"
    // (bilhete O/…0001821) e como "WON" (O/…0001807). Quem decide é o dinheiro, como manda
    // o MASTER_RESULTADO §5.1.2 / §5.6: Cash Out == Stake → V (desistiu, saiu no zero) ·
    // Cash Out != Stake → W com odd = Cash Out ÷ Stake. Antes o código mandava "regra §7"
    // com "Odd total: 1", e a IA gravava W/odd 1 num bilhete que era V.
    const coIgualStake = cashout && ret != null && stake > 0 && Math.abs(ret - stake) < 0.005;

    let stTxt;
    if (aberta) stTxt = "em aberto (aguardando resultado — NÃO liquidar; deixe Resultado VAZIO)";
    else if (cashout) {
      stTxt = "Cash Out (" + (t.isPartialCashOut ? "parcial" : "total") + ") → " +
              (coIgualStake ? "V — Cash Out = Stake (§5.1.2), use a odd exibida"
                            : "W — odd = Cash Out ÷ Stake (§5.6)");
    }
    else if (st === "WON") stTxt = "WON → W";
    else if (st === "LOST") stTxt = "LOST → L";
    else if (st === "VOID") stTxt = "VOID → V";
    else if (stFin) stTxt = st + " (liquidado) → " + stFin + " — §5 conferência financeira (Retorno vs Stake)";
    else stTxt = st + " (a conferir — não liquidar automaticamente)";
    // Em aposta aberta o retorno é POTENCIAL (= Stake × Odd) e NUNCA decide W (§1.1) —
    // rotular é obrigatório, senão a IA lê um retorno > 0 e conclui vitória.
    const rotRet = aberta ? " · Retorno POTENCIAL (ainda não realizado) " : " · Retorno ";
    L.push("Status: " + stTxt + (t.potentialReturn != null ? (rotRet + t.potentialReturn) : ""));
    if (cashout && t.potentialReturn != null) L.push("Cash Out: " + t.potentialReturn);

    // Odd total: W (WON, W deduzido pelo §5, ou cashout com retorno) = Retorno÷Stake
    // (precisão total, respeita boost/ODDSBOOST); L/V = odd exibida; múltipla sem win =
    // combinedOdds estrutural.
    // Aberta NUNCA usa Retorno÷Stake (o retorno é potencial, §1.1) → cai na odd exibida.
    // Cash Out igual à stake é V → também usa a odd exibida, não 1.
    // Em CASHOUT o `status` não vale (1765 e 1807 vêm "WON" e são V): o ramo do cashout
    // decide sozinho, e o rótulo WON não pode reativar Retorno÷Stake por fora.
    const oddW = !aberta && ret != null && stake > 0 &&
                 (cashout ? (ret > 0 && !coIgualStake) : (st === "WON" || stFin === "W"));
    let oddTot = oddW ? (ret / stake) : (isMult && combined != null ? combined : oddDec);
    // Múltipla perdida às vezes vem SEM combinedOdds nem originalOdds.decimal → reconstrói
    // a odd combinada pelo PRODUTO das pernas (cada `part` traz a sua odd). Só quando TODAS
    // as pernas têm odd válida (senão deixa vazio, honesto — nunca inventa odd parcial).
    if (oddTot == null && isMult && parts && parts.length) {
      let prod = 1, ok = true;
      for (const p of parts) {
        const po = _oddNum((p.originalOdds && p.originalOdds.decimal) || p.odds || p.decimalOdds);
        if (po != null && po > 0) prod *= po; else { ok = false; break; }
      }
      if (ok) oddTot = prod;
    }
    L.push("Odd total: " + _odd(oddTot) + (oddW ? " (= Retorno ÷ Stake)" : ""));

    L.push("Seleções:");
    if (isMult && parts && parts.length) {
      for (const p of parts) {
        const po = _oddNum((p.originalOdds && p.originalOdds.decimal) || p.odds || p.decimalOdds);
        const desc = [p.eventDescription, p.marketName, p.selection].filter(Boolean).join(" · ");
        L.push("  • " + desc + (po != null ? " @ " + _odd(po) : ""));
      }
    } else {
      const mt = t.marketType ? " [" + t.marketType + "]" : "";
      const hcp = (t.handicap != null && t.handicap !== "") ? " (handicap " + t.handicap + ")" : "";
      const desc = [t.eventDescription, (t.marketName || t.eventMarketDescription || "") + mt, t.selection].filter(Boolean).join(" · ");
      L.push("  • " + desc + hcp + (oddDec != null ? " @ " + _odd(oddDec) : ""));
    }
    return L.join("\n");
  }

  // ── Pinnacle modo API (sem clique) ────────────────────────────────────────────
  // Formata 1 bilhete do POST /wager-filter (já convertido de array posicional p/ objeto
  // pelo pn_inject) no bloco de texto que a IA lê (mesmo marcador "[Código: …]" das outras
  // casas passivas → o backend split/dedupa por ele). Fiel à CASA_PINNACLE:
  //   • Data = data do EVENTO (§4: evento ≈ liquidação; a colocação NUNCA é usada).
  //   • Decimal exibido com PONTO → vírgula (§1). Odd preservada na precisão original (§11).
  //   • Sem boost e sem cashout (§6/§7) — mas isso NÃO torna a exibida autoritativa: em W a
  //     odd é Retorno÷Stake, e o Retorno sai do P/L (Stake + P/L). O P/L não é cross-check,
  //     é o insumo. A exibida vale só em L/V/HW/HL e nas abertas. Ver CASA_PINNACLE §11.
  //   • Resultado: WON→W · LOST→L · PUSHED/Void→V · quarto de handicap pode dar HW/HL (§5);
  //     a IA decide o código final — a extensão só entrega o rótulo cru + o P/L p/ conferir.
  //   • Aberta (status ≠ SETTLED): sobe SEM resultado → o backend grava 'aberta' e faz UPSERT
  //     por id quando o bilhete fechar (atualiza, não duplica).
  // Datas "YYYY-MM-DD" (evento) já são locais (America/São Paulo) → só recorta DD/MM/AAAA
  // (NÃO usar _dbr, que converte de UTC e pularia 1 dia).
  const _dbrPN = (s) => {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(s || ""));
    return m ? (m[3] + "/" + m[2] + "/" + m[1]) : "";
  };
  // Odd Pinnacle: string com PONTO ("1.636", "18.060") → vírgula, precisão intacta.
  const _oddPN = (s) => {
    const str = String(s == null ? "" : s).trim();
    return str ? str.replace(".", ",") : "";
  };
  // Linha (handicap/total): número → texto pt-BR. NÃO força "+": em Over/Under a linha é um
  // total (ex.: 20,5, sem sinal) e um "+" seria enganoso; em handicap positivo a IA deduz o
  // sinal pelo contexto (seleção = time + linha), como a CASA_PINNACLE ensina. O "-" natural
  // do handicap negativo é preservado.
  const _linhaPN = (n) => (n == null || n === 0) ? "" : String(n).replace(".", ",");

  function formatTicketPN(t) {
    const L = [];
    L.push("[Código: " + (t.id != null ? t.id : "") + "]");
    L.push("Data: " + _dbrPN(t.dataEvento));                 // data do evento (a que vale)
    if (t.dataColoc) L.push("Apostado em: " + _dbrPN(t.dataColoc));
    L.push("Stake: " + _brl(t.stake));

    // Resultado bruto — a IA/CASA_PINNACLE aplica a regra final. Aberta = sem resultado.
    let stTxt;
    if (t.aberta) {
      stTxt = "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    } else {
      const rot = String(t.resultLabel || t.resultRaw || "").toUpperCase();
      // P/L líquido EXATAMENTE 0 numa aposta resolvida prova V sozinho: P/L 0 ⇒ retorno =
      // stake, a 2ª das cinco fórmulas lidas ao contrário (`repository._veredito_do_retorno`).
      const plZero = !t.aberta && t.plNet != null && Number(t.plNet) === 0;
      if (rot === "WON" || rot === "WIN") stTxt = "Ganho (WON) → W";
      else if (rot === "LOST" || rot === "LOSE") stTxt = "Perdeu (LOST) → L";
      // "REFUNDED"/"CANCELLED" vêm da aposta ANULADA (campo 18 = CANCELLED, motivo no 43) —
      // provados no id 3088982702, s262. "DRAW" é o PUSH: handicap/total que bate EXATO na
      // linha (0.0, 2.0…) devolve a stake — a tela mostra "REEMBOLSADO", mas o rótulo cru vem
      // "DRAW" (id 3117191609, s328: Aguila 0.0 no 1º tempo, 1:1). Sem ele o bloco saía
      // "a conferir — não liquidar automaticamente", a IA obedecia à instrução (e ainda
      // explicava o porquê no RAIO-X) e a linha ficava aberta para sempre.
      // "PUSHED"/"VOID"/"REFUND"/"TIE" seguem sem amostra real.
      else if (rot === "DRAW" || rot === "TIE" || rot === "PUSHED" || rot === "PUSH" ||
               rot === "VOID" || rot === "REFUND" || rot === "REFUNDED" ||
               rot === "CANCELLED") stTxt = rot + " → V";
      // Rede POR BAIXO do de-para: rótulo que ninguém conhece, mas o dinheiro já decidiu.
      // Fecha a família inteira — o próximo nome que a casa inventar para push não vira mais
      // um pendente eterno. O rótulo cru sobe junto para a IA conferir.
      else if (plZero) stTxt = (rot || "sem rótulo") + " → V (P/L 0 ⇒ retorno = stake)";
      else stTxt = (rot || "?") + " (a conferir — não liquidar automaticamente)";
    }
    // P/L líquido (Vitória/derrota) — cross-check p/ a IA distinguir HW/HL de W/L cheio.
    // Nunca é cashout (Pinnacle não tem): é o P/L de liquidação normal.
    const plTxt = (t.plNet != null && !t.aberta) ? " · P/L " + _brl(t.plNet) : "";
    L.push("Status: " + stTxt + plTxt);
    L.push("Odd total: " + _oddPN(t.odd));

    // Múltipla (Mix Parlay): sinaliza o tipo p/ a IA classificar (MASTER_ESPORTES: mistura de
    // esportes OU 3+ jogos diferentes → Múltiplos). Simples: esporte genérico (§13: nunca
    // promover p/ a liga). Localização (Tennis→Tênis…) fica com a IA/CASA_PINNACLE.
    if (t.pernas && t.pernas.length) {
      L.push("Tipo: Múltipla (" + t.pernas.length + " seleções)");
    } else if (t.esporte) {
      L.push("Esporte (casa): " + t.esporte + (t.liga ? " · " + t.liga : ""));
    }

    L.push("Seleções:");
    if (t.pernas && t.pernas.length) {
      // Múltipla (Mix Parlay): cada perna com seu confronto, seleção, linha, odd e data.
      for (const p of t.pernas) {
        const lin = _linhaPN(p.linha);
        const sel = (p.selecao + (lin ? " " + lin : "")).trim();
        const partes = [p.esporte, p.liga, sel, _confrontoPN(p.confronto)].filter(Boolean).join(" · ");
        const un = p.unidade ? " (" + p.unidade + ")" : "";
        L.push("  • " + partes + un +
               (p.odd ? " @ " + _oddPN(p.odd) : "") +
               (p.dataEvento ? " · " + _dbrPN(p.dataEvento) : ""));
      }
    } else {
      // Simples: seleção (ou lado "Mais de/Menos de" + prop) + linha, depois o confronto.
      const conf = _confrontoPN(t.confronto);
      const pick = t.selecao || [t.ladoSel, t.titulo].filter(Boolean).join(" ");
      const lin = _linhaPN(t.linha);
      const un = t.unidade ? " (" + t.unidade + ")" : "";
      const cat = t.categoria ? " [" + t.categoria + "]" : "";
      L.push("  • " + [(pick + (lin ? " " + lin : "")).trim(), conf].filter(Boolean).join(" · ") + un + cat);
    }
    return L.join("\n");
  }
  // Confronto: a Pinnacle usa "A -vs- B"; a descrição global usa "A v B". Normaliza aqui
  // (a IA também sabe, mas entregar já limpo evita ruído). Remove placar ao vivo "[0-0]".
  function _confrontoPN(s) {
    return String(s || "").replace(/\s*\[[0-9]+-[0-9]+\]\s*/g, " ")
      .replace(/\s*-vs-\s*/gi, " v ").replace(/\s+/g, " ").trim();
  }

  // Acha o elemento clicável VISÍVEL cujo rótulo contém a frase (menor texto = o mais
  // específico). Botões/links primeiro; se não achar, um elemento com o texto exato e
  // sobe pro ancestral clicável. Usado p/ "CARREGAR MAIS…" e "FILTRAR".
  const _normBtn = (s) => (s || "").replace(/\s+/g, " ").trim().toLowerCase();
  const _acharBotao = (frase) => {
    let best = null, bestLen = Infinity;
    for (const b of document.querySelectorAll("button, a, [role=button], .btn, input[type=button], input[type=submit]")) {
      if (b.offsetParent === null) continue;
      const t = _normBtn(b.textContent || b.value);
      if (t.includes(frase) && t.length < bestLen) { best = b; bestLen = t.length; }
    }
    if (best) return best;
    for (const el of document.querySelectorAll("div, span, p, li")) {
      if (el.offsetParent === null) continue;
      const t = _normBtn(el.textContent);
      if (t === frase || t.replace(/[.\s…]+$/, "") === frase) return el.closest("button, a, [role=button], .btn") || el;
    }
    return null;
  };
  // Clique robusto: Angular não checa isTrusted, mas alguns handlers querem a sequência
  // pointer/mouse completa. Dispara tudo + o .click() nativo.
  function _clicarForte(el) {
    try { el.scrollIntoView({ block: "center" }); } catch (e) {}
    const o = { bubbles: true, cancelable: true, view: window };
    for (const tipo of ["pointerdown", "mousedown", "pointerup", "mouseup"]) {
      try { el.dispatchEvent(new MouseEvent(tipo, o)); } catch (e) {}
    }
    try { el.click(); } catch (e) {}   // click nativo (sem duplicar com um dispatch de "click")
  }

  // Modo passivo (dado vem do be_inject: exato, com id). A BETesporte pagina por BOTÃO
  // "CARREGAR MAIS…" (não scroll infinito) → o robô CLICA o botão até ele sumir, e vai
  // consumindo o que a API entrega a cada página. Se a aba já estava aberta antes da
  // extensão, o be_inject pode ter perdido a 1ª página → o robô força um refetch clicando
  // "FILTRAR". Para no stopId (copiar dele pra cima) ou na janela de dias.
  async function roboBetesportePassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      for (const t of beTickets) {
        const cod = (t.id != null ? String(t.id) : "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }   // último já extraído
        usados.add(cod);
        const dt = t.date ? Date.parse(t.date) : NaN;
        const passou = !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketBE(t));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }   // passou da janela → para
      }
    };

    // Pede ao be_inject o que ele já capturou (a 1ª página vem no load da página).
    try { window.postMessage({ __sharpenupBEReq: true }, "*"); } catch (e) {}
    await sleep(350);
    processar();

    // be_inject perdeu a 1ª página (aba aberta antes da extensão)? Força um refetch
    // clicando "FILTRAR" (recarrega a lista com o filtro atual → a API dispara de novo).
    if (!blocos.length && beTickets.length === 0) {
      const filtrar = _acharBotao("filtrar");
      if (filtrar) { try { filtrar.click(); } catch (e) {} await sleep(1500); processar(); }
    }

    // Pagina clicando "CARREGAR MAIS…". ENCERRA sozinho após 5s sem bilhete novo —
    // INDEPENDENTE do botão continuar na tela (a BETesporte o mantém no fim). Usa RELÓGIO
    // (não contagem de voltas) → robusto a variação de tempo de rede. Ao sair do while, o
    // iniciarRobo envia automaticamente (sem precisar clicar Parar).
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && voltas < 400) {
      voltas++;
      processar();
      if (travado) break;
      const mais = _acharBotao("carregar mais");
      if (mais) { _clicarForte(mais); await sleep(1000); }
      else { try { window.scrollTo(0, document.documentElement.scrollHeight); } catch (e) {} await sleep(600); }
      processar();
      if (beTickets.length > ultTotal) { ultTotal = beTickets.length; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 5000) break;   // 5s sem bilhete novo → encerra e envia
    }
    processar();
    console.log("[SharpenUp] BETesporte: " + blocos.length + " bilhete(s) · beTickets capturados=" + beTickets.length);
    return blocos;
  }

  // Modo passivo (dado vem do bn_inject: exato, com BetId). A Betano pagina por SCROLL
  // infinito (levas de 10, cursor lastId) → o robô ROLA até o fundo repetidamente p/ a
  // página buscar mais, e vai consumindo o JSON. A ROLAGEM é idêntica à que já funciona
  // hoje (gruda no fundo); só a LEITURA muda (JSON exato, não scraping). Serve às DUAS
  // abas: liquidadas (com resultado) e Em aberto (sem resultado → o backend grava 'aberta') —
  // UMA POR RODADA: exporta só a lista da aba que está na tela (ver a guarda em `processar`).
  // Para no stopId (copiar dele pra cima), na janela de dias (só liquidadas), OU — sinal
  // autoritativo — quando a LISTA ATIVA chega à página FINAL sem LastId (fimAtivo). NUNCA
  // para no 1º obstáculo: só desiste por teto após MUITOS segundos parado sem sinal de fim.
  async function roboBetanoPassive(ctx) {
    const cont = acharScroll();
    const blocos = [], usados = new Set();
    let travado = false;
    // Aba "Em aberto" (/bethistory/open): abertas são sempre recentes → a janela de dias
    // NÃO corta (senão uma liquidada velha ainda em memória interromperia antes das abertas).
    const naAbaAberta = /\/open(\b|$|\/)/i.test(location.pathname);

    const processar = () => {
      for (const t of bnById.values()) {
        // SÓ a lista da aba ATIVA. `bnById` é acumulador da SESSÃO DA PÁGINA (a Betano é SPA:
        // trocar de aba não recarrega, então o hook nunca esquece o que já viu). Sem esta
        // guarda, rodar em "Em aberto" depois de ter passado pela "Liquidada" exportava as duas
        // listas juntas (s209: 25 bilhetes = 5 abertas + 20 liquidadas em memória) — token à toa
        // e, pior, com `stopId` de bilhete LIQUIDADO o `travado` disparava ANTES das abertas e
        // elas não saíam, sem erro na tela. Uma aba por rodada; para pegar tudo, rode nas duas.
        if (!!t.__aberta !== naAbaAberta) continue;
        const cod = (t.BetId != null ? String(t.BetId) : "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }   // último já extraído
        usados.add(cod);
        const dt = t.PlacedAt ? Date.parse(t.PlacedAt) : NaN;
        // Janela de dias corta só LIQUIDADAS e só fora da aba Em aberto.
        const passou = !naAbaAberta && !t.__aberta && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketBN(t));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }   // passou da janela de dias → para
      }
    };
    // Fim autoritativo da paginação = o da LISTA que está aberta na tela.
    const fimAtivo = () => (naAbaAberta ? bnFimOpen : bnFimSettled);

    // Pede ao bn_inject o que já capturou (a 1ª página vem no load da página).
    try { window.postMessage({ __sharpenupBNReq: true }, "*"); } catch (e) {}
    await sleep(300);
    processar();

    // Rola do topo p/ garantir que nada da 1ª leva foi pulado, depois gruda no fundo.
    sTo(cont, 0); await sleep(400);
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !fimAtivo() && voltas < 3000) {
      voltas++;
      // Gruda no fundo p/ disparar o lazy-load da próxima leva (comportamento que já funciona).
      try { window.scrollTo(0, document.documentElement.scrollHeight); } catch (e) {}
      try { if (cont && cont !== document.scrollingElement && cont !== document.documentElement) cont.scrollTop = cont.scrollHeight; } catch (e) {}
      await sleep(700);
      processar();
      if (travado) break;
      if (bnById.size > ultTotal) { ultTotal = bnById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 12000) break;   // 12s parado, sem fim real → desiste (nunca no 1º obstáculo)
    }
    await sleep(400);
    processar();   // consome a última leva (inclusive a página final sem LastId)
    console.log("[SharpenUp] Betano: " + blocos.length + " bilhete(s) · bnById=" + bnById.size +
                " · aba=" + (naAbaAberta ? "abertas" : "liquidadas") + " · fimOpen=" + bnFimOpen + " · fimSettled=" + bnFimSettled);
    return blocos;
  }

  // Modo passivo (dado vem do bf_inject: exato, com betId O/…). A Betfair pagina por SCROLL
  // (levas de 10, cursor nextPageIndex) → o robô ROLA até o fundo repetidamente p/ a página
  // buscar mais, e vai consumindo o JSON. Para no stopId (copiar dele pra cima), na janela de
  // dias (por settledDate), OU — sinal autoritativo — quando a página traz `moreAvailable:false`
  // (bfFimReal). NUNCA para no primeiro obstáculo: só desiste por teto após MUITOS segundos
  // totalmente parado sem sinal de fim. Espelho do roboBetanoPassive.
  async function roboBetfairPassive(ctx) {
    const cont = acharScroll();
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      for (const t of bfTickets) {
        const cod = (t.betId || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }   // último já extraído
        usados.add(cod);
        // Freio da Betfair (histórico ilimitado): QUANTIDADE (padrão 100) é o principal;
        // dias é opcional (janela pela settledDate); "varrer tudo" ignora ambos.
        const dbr = _dbrBF(t.settledDate);
        let dt = NaN;
        if (dbr) { const pp = dbr.split("/"); dt = Date.UTC(+pp[2], +pp[1] - 1, +pp[0]); }
        const passouDias = ctx.bfCutoff > -Infinity && !isNaN(dt) && dt < ctx.bfCutoff;
        blocos.push(formatTicketBF(t));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passouDias) { travado = true; return; }                                  // passou da janela de dias
        if (ctx.qtdMax && blocos.length >= ctx.qtdMax) { travado = true; return; }   // atingiu a quantidade
      }
    };

    // Pede ao bf_inject o estado + ARRANCA a paginação ativa até o teto (o bf_inject
    // pagina sozinho pela API — não depende do scroll da página). Varrer tudo → limite 0.
    try { window.postMessage({ __sharpenupBFReq: true, limite: (ctx.varrerTudo ? 0 : (ctx.qtdMax || 0)) }, "*"); } catch (e) {}
    await sleep(300);
    processar();

    // Rola do topo p/ garantir que nada da 1ª leva foi pulado, depois gruda no fundo.
    sTo(cont, 0); await sleep(400);
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !bfFimReal && voltas < 3000) {
      voltas++;
      try { window.scrollTo(0, document.documentElement.scrollHeight); } catch (e) {}
      try { if (cont && cont !== document.scrollingElement && cont !== document.documentElement) cont.scrollTop = cont.scrollHeight; } catch (e) {}
      await sleep(700);
      processar();
      if (travado) break;
      // `bfPaginando` conta como sinal de vida: o inject busca as páginas pela API e pode
      // levar mais de 12s entre levas. Sem isto o robô desistia no meio da paginação e o
      // lote saía curto — a mesma queixa de "não completa o número pedido".
      if (bfTickets.length > ultTotal || bfPaginando) { ultTotal = bfTickets.length; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 12000) break;   // 12s parado, sem fim real → desiste
    }
    await sleep(400);
    processar();   // consome a última leva (inclusive a página final com moreAvailable:false)

    // ABERTAS no MESMO clique (s197). Vão INTEIRAS, sem os freios de quantidade/dias das
    // encerradas: são poucas por definição, são as mais recentes e o freio existe para não
    // varrer histórico ilimitado — o que não se aplica aqui. Entram DEPOIS das encerradas
    // na ordem do lote; o backend faz UPSERT por código quando cada uma liquidar.
    let nAb = 0;
    for (const t of bfAbertas) {
      const cod = (t.betId || "").toUpperCase();
      if (!cod || usados.has(cod)) continue;
      usados.add(cod);
      blocos.push(formatTicketBF(t));
      nAb++;
      ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
    }

    console.log("[SharpenUp] Betfair: " + blocos.length + " bilhete(s) · bfTickets=" + bfTickets.length +
                " · abertas=" + nAb + "/" + bfAbertas.length +
                " · hook=" + bfHookVivo + " · respostas=" + bfRespostas + " · fimReal=" + bfFimReal);
    return blocos;
  }

  // Modo passivo + REPLAY ATIVO (dado vem do pn_inject: exato, com id). A Pinnacle NÃO rola
  // uma lista infinita: cada busca /wager-filter devolve o resultado inteiro de UMA aba. Então
  // o robô não precisa rolar — ele pede ao pn_inject que RE-EMITA as duas abas (Decidido, na
  // janela de dias, + Não decidido, todas) e espera o fim (`pnFimReal`). Depois formata tudo.
  // A janela de dias corta só as ENCERRADAS antigas (as abertas não filtram por data e são
  // sempre atuais). Dedup/estado é por id → janela folgada é segura (o backend faz UPSERT).
  async function roboPinnaclePassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;
    const N = Math.max(1, Math.round((Date.now() - ctx.cutoff) / 86400000));   // janela de dias do popup

    // DUAS PASSADAS, e a separação é o conserto — não é organização. `pnById` é percorrido na
    // ORDEM DE INSERÇÃO, e o replay emite SETTLED antes de OPEN (`pn_inject`: `_emitir(true)`
    // → `_emitir(false)`), então as ABERTAS ficam no FIM do mapa. Numa passada só, qualquer
    // freio das liquidadas — janela de dias ou stopId — abortava o laço ANTES de chegar nelas
    // e elas sumiam sem erro na tela. Mesmo estrago da Betano na s209 (ver `roboBetanoPassive`).
    //
    // E o disparo não era raro, era ESTRUTURAL (medido ao vivo na s262): o replay pede as
    // liquidadas a partir de `hoje − N dias 00:00:00`, o dia INTEIRO, enquanto o corte aqui é
    // `ctx.cutoff`, hora exata. Some-se que `dataEvento` é data-só ("2026-07-12") e `Date.parse`
    // lê como UTC — no fuso BR recua mais 3h. O dia mais antigo da janela cai fora SEMPRE: a
    // casa devolveu 4 liquidadas de 12/07 nos índices 88-91 de 92, e as abertas morriam ali.
    //
    // Cada lista tem seu próprio freio: travar nas liquidadas não pode calar as abertas, nem
    // o contrário. O laço de espera só desiste quando as DUAS travaram (senão o fim autoritativo
    // `pnFimReal` manda, como antes).
    let travouAbertas = false, travouLiquidadas = false;

    // "pula" (já saiu) · "trava" (freio desta lista) · "ok". O stopId trava ANTES de emitir
    // (copiar dele pra cima); a janela trava DEPOIS (o bilhete da borda ainda sai).
    const emitir = (t) => {
      const cod = (t.id != null ? String(t.id) : "").toUpperCase();
      if (!cod || usados.has(cod)) return "pula";
      if (ctx.stopId && cod === ctx.stopId) return "trava";   // último já extraído
      usados.add(cod);
      blocos.push(formatTicketPN(t));
      ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
      // Janela de dias corta só ENCERRADAS (pela data do evento). Abertas nunca cortam:
      // aposta em aberto é sempre atual, então "passou da janela" não se aplica a ela.
      const dt = t.dataEvento ? Date.parse(t.dataEvento) : NaN;
      if (!t.aberta && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade) return "trava";
      return "ok";
    };

    const passada = (querAberta) => {
      for (const t of pnById.values()) {
        if (!!t.aberta !== querAberta) continue;
        if (emitir(t) === "trava") return true;
      }
      return false;
    };

    const processar = () => {
      if (!travouAbertas) travouAbertas = passada(true);
      if (!travouLiquidadas) travouLiquidadas = passada(false);
      travado = travouAbertas && travouLiquidadas;
    };

    // Pede ao pn_inject o acumulado + arranca o replay das duas abas (com a janela de dias).
    try { window.postMessage({ __sharpenupPNReq: true, dias: N }, "*"); } catch (e) {}
    await sleep(400);
    processar();

    // Espera o replay terminar as duas abas (pnFimReal), consumindo o que for chegando.
    // NUNCA para no 1º obstáculo: só desiste por teto após muitos segundos parado sem fim.
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !pnFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (pnById.size > ultTotal) { ultTotal = pnById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;   // 15s parado, sem fim real → desiste
    }
    await sleep(400);
    processar();   // consome o que chegou por último
    console.log("[SharpenUp] Pinnacle: " + blocos.length + " bilhete(s) · pnById=" + pnById.size +
                " · hook=" + pnHookVivo + " · respostas=" + pnRespostas + " · fimReal=" + pnFimReal);
    return blocos;
  }

  // ── KTO modo API (passivo puro, Kambi) ────────────────────────────────────────
  // Formata 1 cupom lido do /coupon/history.json (parseado pelo kto_inject) no bloco de texto
  // que a IA lê — com o marcador "[Código: …]" das outras casas passivas, para o backend
  // fatiar/paralelizar e pré-dedupar por ID antes de gastar IA.
  //
  // Mapeamentos VALIDADOS cruzando o JSON com o texto renderizado pela própria página:
  //   • stake/odd/line vêm em MILÉSIMOS (stake 600000 = R$600,00 · line 8500 = 8.5) — o
  //     inject já dividiu por 1000.
  //   • `betOdds` é 0 em toda PERDIDA → a odd nunca sai dele sozinho.
  //   • ODDÃO+ tem duas naturezas: ODDS_BOOST (odd sobe: 1,34 → 2,00) e PROFIT_BOOST (lucro
  //     sobe X%: 2,15 → 2,3226). Nas duas, `payout ÷ stake` devolve a odd efetiva — que é
  //     exatamente a regra global "W → Retorno ÷ Stake". Nada de decidir boost aqui.
  //   • Aberta: `potentialPayout ÷ stake` é MAIS preciso que betOdds (que a Kambi trunca em
  //     3 casas): cupom 12939510404 → 2,0435 vs 2,043. Regra da odd sem truncar.
  //
  // O que NÃO é decidido aqui: o status final. O bloco leva o status CRU da API e uma leitura
  // derivada do dinheiro (objetiva). Status novo/desconhecido nunca vira W ou L por chute —
  // a CASA_KTO.md faz o de-para.

  // sport (Kambi) → rótulo pt-BR de apoio. A localização final é da CASA_KTO/MASTER_ESPORTES;
  // o bloco leva SEMPRE o enum cru + os eventGroups (que já vêm em português) por cima.
  const _SPORT_KTO = {
    FOOTBALL: "Futebol", TENNIS: "Tênis", BASKETBALL: "Basquete", VOLLEYBALL: "Vôlei",
    DARTS: "Dardos", BOXING: "Boxe", MARTIAL_ARTS: "UFC/MMA", MMA: "UFC/MMA",
    TABLE_TENNIS: "Tênis de Mesa", BADMINTON: "Badminton", HANDBALL: "Handebol",
    ICE_HOCKEY: "Hóquei no Gelo", AMERICAN_FOOTBALL: "Futebol Americano", BASEBALL: "Beisebol",
    SNOOKER: "Sinuca", CRICKET: "Críquete", RUGBY: "Rugby", GOLF: "Golfe", CYCLING: "Ciclismo",
    ATHLETICS: "Atletismo", MOTOR_SPORTS: "F1", FORMULA_ONE: "F1", ESPORTS: "eSports",
    SPECIAL_BETS: "(mercado especial — esporte pelo jogo/liga)",
  };

  const _somaKTO = (bets, campo) => (bets || []).reduce((a, b) => a + (typeof b[campo] === "number" ? b[campo] : 0), 0);
  const _abertaKTO = (c) => (c.bets || []).some((b) => !b.status || b.status === "OPEN");
  // Odd sem truncar (só tira ruído de float), decimal com vírgula — igual às outras casas.
  const _oddTxtKTO = (x) => (x == null || !isFinite(x)) ? "" : String(Math.round(x * 1e8) / 1e8).replace(".", ",");

  // UTC (ISO da Kambi) → horário de Brasília. `_dbr` já faz a data; aqui sai data + hora,
  // porque a KTO tem cupons repetidos no mesmo dia que só a hora separa.
  function _dhKTO(iso) {
    const d = iso ? new Date(iso) : null;
    if (!d || isNaN(d)) return "";
    const p = new Intl.DateTimeFormat("pt-BR", {
      timeZone: "America/Sao_Paulo", day: "2-digit", month: "2-digit", year: "numeric",
      hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
    }).formatToParts(d);
    const g = (t) => (p.find((x) => x.type === t) || {}).value || "";
    return g("day") + "/" + g("month") + "/" + g("year") + " " + g("hour") + ":" + g("minute") + ":" + g("second");
  }

  // Odd DECLARADA pela casa (a exibida no card). Só existe quando o cupom tem uma entrada só.
  // NUNCA sai de `oddBase` sozinha — ela é 0 nas perdidas.
  function _oddDeclKTO(c) {
    if ((c.bets || []).length !== 1) return null;
    const b = c.bets[0];
    return b.oddBoost != null ? b.oddBoost : b.odd;
  }

  // Concilia odd × dinheiro. As duas fontes têm erro conhecido e em direções opostas:
  //   • o RETORNO é arredondado ao centavo pela casa (cupom 12886595322: odd 2,15 × R$123,29 =
  //     R$265,0735, pago R$265,07 → retorno÷stake dá 2,14997161, que não é a odd de ninguém);
  //   • a ODD DECLARADA é truncada em 3 casas pela Kambi (cupom 12886593360: boost real
  //     2,3226 vem como 2,322; o cupom aberto 12939510404 é 2,0435 e vem como 2,043).
  // Critério: se a odd declarada explica o retorno **até o centavo**, ela é a verdadeira (quem
  // arredondou foi o dinheiro). Se não explica, o dinheiro manda (é lá que o boost/cashout
  // aparece inteiro). Nunca trunca nada — só escolhe a fonte exata.
  function _conciliaKTO(retorno, stake, declarada) {
    if (declarada != null && stake > 0 && Math.abs(retorno - declarada * stake) <= 0.01) return declarada;
    return retorno / stake;
  }

  // Odd efetiva. Ordem: retorno real (W, já com boost) → retorno potencial (aberta) → odd
  // exibida (perdida/devolvida, onde a odd não move P/L). Cupom com mais de uma entrada em
  // `bets` (sistema / stake dividida) não tem odd única: devolve null e a IA lê o detalhe.
  function _oddKTO(c) {
    const st = _somaKTO(c.bets, "stake");
    const pay = _somaKTO(c.bets, "payout");
    const decl = _oddDeclKTO(c);
    if (st > 0 && pay > 0 && Math.abs(pay - st) >= 0.005) return _conciliaKTO(pay, st, decl);   // ganho (inclui boost)
    if (_abertaKTO(c) && st > 0) {
      const pot = (c.bets || []).reduce((a, b) => a + (b.potencialBoost != null ? b.potencialBoost : (b.potencial || 0)), 0);
      if (pot > 0) return _conciliaKTO(pot, st, decl);
    }
    return decl;
  }

  // Leitura derivada do DINHEIRO (objetiva, não depende de conhecer todo enum de status).
  function _resultadoKTO(c) {
    if (_abertaKTO(c)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    const st = _somaKTO(c.bets, "stake"), pay = _somaKTO(c.bets, "payout");
    if (pay === 0) return "Perdeu → L";
    if (Math.abs(pay - st) < 0.005) return "Devolvida/void (retorno = stake) → V";
    if (pay > st) return "Ganho → W (retorno R$ " + _brl(pay) + ")";
    return "Retorno parcial (R$ " + _brl(pay) + " · conferir HW/HL ou cashout)";
  }

  function _tipoKTO(c) {
    const rows = c.rows || [];
    if (c.sistema > 0) return "Sistema (" + c.sistema + " combinação(ões) · " + rows.length + " seleções)";
    if (rows.length >= 2) return "Múltipla (" + rows.length + " seleções)";
    if (rows.length === 1) {
      const r = rows[0];
      if (r.tipo === "BET_BUILDER") return "Bet Builder (mesmo jogo · " + (r.sels || []).length + " seleções)";
      return "Simples";
    }
    return "";
  }

  function formatTicketKTO(c) {
    const L = [];
    L.push("[Código: " + c.ref + "]");
    const dh = _dhKTO(c.colocada);
    if (dh) L.push("Data (colocação): " + dh);
    L.push("Stake: " + _brl(_somaKTO(c.bets, "stake")));
    _linhaMoeda(L, c.moeda);
    L.push("Status: " + _resultadoKTO(c));
    // Status CRU da API — é ele que a CASA_KTO.md traduz. Sem isso, um enum novo (cashout,
    // recusado, meio-ganho) viraria chute a partir do dinheiro.
    const brutos = Array.from(new Set((c.bets || []).map((b) => b.status).filter(Boolean)));
    if (brutos.length) L.push("Status (API): " + brutos.join(" + "));
    const odd = _oddKTO(c);
    if (odd != null) L.push("Odd: " + _oddTxtKTO(odd));
    const tipo = _tipoKTO(c);
    if (tipo) L.push("Tipo: " + tipo);

    // ODDÃO+ — o rótulo que a KTO estampa no card. Mostra a odd base e a turbinada para a IA
    // conferir contra a CASA_KTO §6 (boost), sem precisar recalcular.
    if (c.boostTipo) {
      const b = (c.bets || [])[0] || {};
      const partes = ["ODDÃO+ (" + c.boostTipo + (c.boostPct != null ? " " + c.boostPct + "%" : "") + ")"];
      // A odd de chegada é a MESMA da linha "Odd:" (efetiva), não a `betOddsBoosted` truncada —
      // duas grandezas parecidas no mesmo bloco só confundiriam a leitura.
      if (b.oddBase && b.oddBoost) partes.push("odd base " + _oddTxtKTO(b.oddBase) + " → " + _oddTxtKTO(odd != null ? odd : b.oddBoost));
      if (c.bonus) partes.push("bônus R$ " + _brl(c.bonus));
      L.push("Boost: " + partes.join(" · "));
    }
    // Stake dividida / aposta de sistema: o card mostra as duas entradas ("R$176.97R$61.52").
    if ((c.bets || []).length > 1) {
      L.push("Entradas (" + c.bets.length + "): " + c.bets.map((b) =>
        "stake R$ " + _brl(b.stake) + " → retorno R$ " + _brl(b.payout) + " [" + (b.status || "?") + "]").join(" · "));
    }
    for (const t of (c.tags || [])) L.push("Marcação da casa: " + t);

    L.push("Seleções:");
    for (const r of (c.rows || [])) {
      const sels = r.sels || [];
      const cab = sels.length > 1 ? "  · " : "- ";     // bet builder: pernas indentadas sob o jogo
      if (sels.length > 1 && sels[0] && sels[0].jogo) {
        L.push("- " + sels[0].jogo + " (Bet Builder — mesmo jogo, " + sels.length + " seleções)");
      }
      for (const s of sels) {
        const bits = [];
        if (s.mercado) bits.push(s.mercado + ":");
        bits.push(s.label || "");
        if (s.linha != null) bits.push("(linha " + String(s.linha).replace(".", ",") + ")");
        if (s.status) bits.push("[" + s.status + (s.antecipada ? " · liquidação antecipada" : "") + "]");
        L.push(cab + bits.join(" ").trim());
        const ctx2 = [];
        if (s.jogo && sels.length === 1) ctx2.push("Jogo: " + s.jogo);
        if (s.esporte) ctx2.push("Esporte: " + s.esporte + (_SPORT_KTO[s.esporte] ? " (" + _SPORT_KTO[s.esporte] + ")" : ""));
        if (s.grupos && s.grupos.length) ctx2.push("Liga: " + s.grupos.join(" / "));
        if (s.inicio) ctx2.push("Início: " + _dhKTO(s.inicio));
        if (ctx2.length) L.push("    " + ctx2.join(" · "));
        if (s.nota) L.push("    Obs. da casa: " + s.nota);
      }
      if (r.odd != null && sels.length > 1) L.push("    Odd da seleção: " + _oddTxtKTO(r.oddBoost != null ? r.oddBoost : r.odd));
      else if (r.odd != null && (c.rows || []).length > 1) L.push("    Odd da perna: " + _oddTxtKTO(r.oddBoost != null ? r.oddBoost : r.odd));
    }
    return L.join("\n");
  }

  async function roboKTOPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      // Ordem estável: mais recente primeiro (a lista da KTO é assim), para o corte da janela
      // de dias cair no lugar certo.
      const todos = Array.from(ktoById.values()).sort((a, b) =>
        (Date.parse(b.colocada) || 0) - (Date.parse(a.colocada) || 0));
      for (const c of todos) {
        const cod = String(c.ref || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }   // último já extraído
        usados.add(cod);
        // Janela de dias corta só as RESOLVIDAS (pela data de colocação, que é a que o card
        // mostra). Aberta nunca corta — senão uma resolvida velha interromperia antes delas.
        const dt = c.colocada ? Date.parse(c.colocada) : NaN;
        const passou = !_abertaKTO(c) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketKTO(c));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }   // passou da janela → para
      }
    };

    // Pede ao kto_inject o acumulado + arranca o replay (repagina cada aba até `more:false`).
    try { window.postMessage({ __sharpenupKTOReq: true }, "*"); } catch (e) {}
    await sleep(400);
    processar();

    // Espera o replay terminar (ktoFimReal), consumindo o que for chegando. Não para no 1º
    // obstáculo: só desiste por teto depois de muitos segundos sem crescer.
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !ktoFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (ktoById.size > ultTotal) { ultTotal = ktoById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;   // 15s parado, sem fim real → desiste
    }
    await sleep(400);
    processar();   // consome o que chegou por último
    console.log("[SharpenUp] KTO: " + blocos.length + " bilhete(s) · ktoById=" + ktoById.size +
                " · hook=" + ktoHookVivo + " · respostas=" + ktoRespostas + " · fimReal=" + ktoFimReal);
    return blocos;
  }

  // ── Bolsa de Aposta · EXCHANGE (bda_inject) ───────────────────────────────────
  // O de-para de status vive AQUI e está documentado em `casas/CASA_BOLSADEAPOSTA.md §5`.
  // O inject sobe o status CRU; quem traduz é este bloco, e só ele.
  function _resultadoBDA(b) {
    const s = String(b.status || "").toLowerCase();
    if (s === "win") return "Ganho → W";
    if (s === "lose") return "Perdeu → L";
    // `push` = anulada. Vem SEM `profit-and-loss` (campo ausente) e com a stake devolvida.
    if (s === "push") return "Anulada → V";
    if (/^(matched|unmatched|open|edited|delayed|created)$/.test(s)) {
      return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    }
    // `push_win`/`push_lose` (meia-vitória/meia-derrota) existem no código da casa mas nunca
    // apareceram numa amostra real. Caem aqui de propósito: chutar HW/HL sem ter visto um
    // bilhete de verdade é o erro que a regra de tradução existe para impedir.
    return (b.status || "?") + " (a conferir — não liquidar automaticamente)";
  }

  // Odd do Exchange. Em W manda o dinheiro (`retorno ÷ stake`, que é a regra global e
  // absorve qualquer promoção); nos demais, a odd estrutural que casou.
  // ⚠ `profit-and-loss` é LUCRO, não retorno: o retorno é `stake + pl`.
  function _oddBDA(b) {
    const s = String(b.status || "").toLowerCase();
    if (s === "win" && typeof b.pl === "number" && typeof b.stake === "number" && b.stake > 0) {
      return { odd: (b.stake + b.pl) / b.stake, porDinheiro: true };
    }
    return { odd: (typeof b.odd === "number" ? b.odd : b.oddPedida), porDinheiro: false };
  }

  function formatTicketBDA(b) {
    const L = [];
    L.push("[Código: " + b.ref + "]");
    // Data do EVENTO é a autoridade da coluna Data (CASA_BOLSADEAPOSTA §4). UTC com `Z`.
    const dEv = _dhKTO(b.inicio);
    if (dEv) L.push("Data (evento): " + dEv);
    const dCol = _dhKTO(b.colocada);
    if (dCol) L.push("Data (colocação): " + dCol);
    // ⚠ `stake-matched`, nunca `stake`: só o que CASOU esteve em risco.
    if (typeof b.stake === "number") L.push("Stake: " + _brl(b.stake));
    _linhaMoeda(L, b.moeda);
    L.push("Status: " + _resultadoBDA(b));
    L.push("Status (API): " + (b.status || ""));
    const o = _oddBDA(b);
    if (o.odd != null) L.push("Odd: " + _oddTxtKTO(o.odd) + (o.porDinheiro ? " (= Retorno ÷ Stake)" : ""));
    // Exchange: `back` = a favor, `lay` = contra. Em `lay` o L/P se inverte, e não há amostra
    // — por isso o lado sobe explícito, para a leitura não assumir "a favor" por omissão.
    if (b.lado) L.push("Lado: " + (b.lado === "back" ? "A favor (Back)" : b.lado === "lay" ? "CONTRA (Lay) — o L/P se inverte" : b.lado));
    if (typeof b.pl === "number") {
      L.push("L/P: " + (b.pl > 0 ? "+" : "") + _brl(b.pl));
      if (typeof b.stake === "number") L.push("Retorno: " + _brl(b.stake + b.pl));
    } else if (String(b.status || "").toLowerCase() === "push" && typeof b.stake === "number") {
      L.push("L/P: a casa não informou (anulada — stake devolvida)");
      L.push("Retorno: " + _brl(b.stake));
    }
    if (typeof b.restante === "number" && b.restante > 0) {
      L.push("Não casado (ainda no mercado): " + _brl(b.restante));
    }
    if (b.evento) L.push("Evento: " + b.evento);
    if (b.mercado) L.push("Mercado: " + b.mercado);
    // ⚠ "Sim"/"Não" decidem o SENTIDO da aposta: `Não` em "Arsenal over 3.5 gols" é apostar
    // que NÃO passa de 3,5. Sobe rotulado para a leitura não confundir o mercado com a aposta.
    //
    // As duas anotações são DIFERENTES de propósito. Até a s299 as duas caíam no mesmo texto
    // ("…\"Não\" NEGA o mercado"), então um bilhete de `Sim` carregava uma frase sobre negar
    // o mercado — ruído exatamente no campo que decide o sentido, e ruído que a IA lê. Só
    // apareceu quando a captura trouxe 21 bilhetes; a fixture tinha um de cada e o harness
    // não olhava esta linha (agora olha).
    if (b.selecao) {
      const sel = String(b.selecao).trim().toLowerCase();
      const nota = (sel === "não" || sel === "nao")
        ? " (resposta ao mercado — NEGA o mercado acima: a aposta é que ele NÃO acontece)"
        : sel === "sim"
        ? " (resposta ao mercado — CONFIRMA o mercado acima)"
        : "";
      L.push("Seleção: " + b.selecao + nota);
    }
    if (b.esporte) L.push("Esporte: " + b.esporte);
    if (b.tipoMercado === "custom") L.push("Obs. da casa: mercado do Criador de Eventos (custom).");
    if (b.aoVivo) L.push("Marcação da casa: aceita ao vivo (keep in play)");
    return L.join("\n");
  }

  // ── Bolsa de Aposta · SPORTSBOOK (bds_inject) ─────────────────────────────────
  // De-para conferido contra os badges da tela (CASA_BOLSADEAPOSTA §5). `BetStatus` é enum
  // NUMÉRICO; qualquer valor fora dos três medidos sobe cru e vai para conferência humana.
  function _resultadoBDS(b) {
    const s = String(b.status || "");
    if (s === "2") return "Ganho → W";
    if (s === "1") return "Perdeu → L";
    if (s === "4") return "Anulada → V";
    if (!s || s === "0") return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    return s + " (a conferir — não liquidar automaticamente)";
  }

  // ⚠ AQUI MORA A ARMADILHA DA CASA. `potencial` (`GainDecimal`) é o retorno POTENCIAL
  // SEMPRE — inclusive em bilhete perdido, onde ele vale stake × odd e o card diz 0,00.
  // O realizado é `retorno` (`CurrentBetBalanceDecimal`). Em W a odd sai do dinheiro; em V
  // NÃO pode sair (a stake devolvida daria odd 1,00, que é justamente a odd proibida em V).
  function _oddBDS(b) {
    const s = String(b.status || "");
    if (s === "2" && typeof b.retorno === "number" && typeof b.stake === "number" && b.stake > 0) {
      return { odd: b.retorno / b.stake, porDinheiro: true };
    }
    return { odd: (typeof b.odd === "number" ? b.odd : null), porDinheiro: false };
  }

  function formatTicketBDS(b) {
    const L = [];
    L.push("[Código: " + b.ref + "]");
    // O card da casa estampa OUTRO número (a compra, `TicketId − 1`). Sobe rotulado para o
    // operador conseguir cruzar com a tela — e para a diferença ficar registrada em vez de
    // virar mistério na primeira conferência. A chave de dedup é a de cima; o porquê está
    // no `bds_inject.js`.
    if (b.refCard && b.refCard !== b.ref) L.push("ID no card da casa: " + b.refCard);
    const sels = b.sels || [];
    // Múltipla: a data é a do evento MAIS RECENTE (regra global do MASTER_OUTPUT).
    let maisTarde = 0;
    for (const s of sels) { const t = Date.parse(s.inicio || ""); if (!isNaN(t) && t > maisTarde) maisTarde = t; }
    const dEv = maisTarde ? _dhKTO(new Date(maisTarde).toISOString()) : "";
    if (dEv) L.push("Data (evento): " + dEv);
    const dCol = _dhKTO(b.criado);
    if (dCol) L.push("Data (colocação): " + dCol);
    if (typeof b.stake === "number") L.push("Stake: " + _brl(b.stake));
    L.push("Status: " + _resultadoBDS(b));
    L.push("Status (API): " + (b.status || ""));
    const o = _oddBDS(b);
    if (o.odd != null) L.push("Odd: " + _oddTxtKTO(o.odd) + (o.porDinheiro ? " (= Retorno ÷ Stake)" : ""));
    const aberta = !String(b.status || "") || String(b.status) === "0";
    if (aberta) {
      // Só em ABERTA o potencial pode aparecer — e sempre rotulado como potencial, nunca
      // como retorno. Em bilhete resolvido ele fica FORA do bloco: escrever "720" num
      // bilhete perdido é convite para a leitura marcá-lo como ganho.
      if (typeof b.potencial === "number") L.push("Retorno potencial (ainda não liquidado): " + _brl(b.potencial));
    } else if (typeof b.retorno === "number") {
      L.push("Retorno: " + _brl(b.retorno));
      if (typeof b.stake === "number") {
        const pl = b.retorno - b.stake;
        L.push("L/P: " + (pl > 0 ? "+" : "") + _brl(pl));
      }
    }
    if (b.cashoutParcial) L.push("Marcação da casa: cashout parcial (Retirada) — conferir contra o card");
    if (b.freebet) L.push("Marcação da casa: aposta grátis (freebet)");
    if (b.aoVivo) L.push("Marcação da casa: ao vivo");
    // ⚠ CUPOM DE MESMO JOGO ≠ MÚLTIPLA. No Criador de Apostas (bet builder) as N seleções
    // são do MESMO jogo e a casa precifica só o conjunto — há uma odd, não um produto de
    // odds. Rotular como "Múltipla" mente em três frentes de uma vez: sugere jogos
    // diferentes, sugere odd composta, e (antes da correção do `MappedSelections`) contava a
    // própria entrada agregada como se fosse mais uma perna. `b.tipo` continua ao lado
    // porque é o rótulo CRU da casa ("single bet"), que aqui é o que ela chama a compra.
    const cupom = !!b.cupomMesmoJogo;
    const multipla = sels.length > 1 || (typeof b.combo === "number" && b.combo > 0);
    L.push("Tipo: " + (cupom
             ? "Criador de Apostas (bet builder — " + sels.length + " seleções do MESMO jogo, odd única do cupom)"
             : multipla ? "Múltipla (" + sels.length + " seleções)" : "Simples") +
           (b.tipo ? " · " + b.tipo : ""));
    L.push("Seleções:");
    for (const s of sels) {
      const bits = [];
      if (s.mercado) bits.push(s.mercado + ":");
      bits.push(s.selecao || "");
      if (s.linha != null) bits.push("(linha " + String(s.linha).replace(".", ",") + ")");
      L.push("- " + bits.join(" ").trim());
      const ctx2 = [];
      if (s.evento) ctx2.push("Jogo: " + s.evento);
      if (s.esporte) ctx2.push("Esporte: " + s.esporte);
      if (s.liga) ctx2.push("Liga: " + s.liga);
      if (s.inicio) ctx2.push("Início: " + _dhKTO(s.inicio));
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (s.odd != null && sels.length > 1) L.push("    Odd da perna: " + _oddTxtKTO(s.odd));
      if (s.placar) L.push("    Placar final segundo a casa: " + s.placar);
    }
    return L.join("\n");
  }

  // Montamos a ROTA DA PRÓPRIA CASCA, nunca o endereço do ambiente. É mesma origem
  // (`location.origin`), a casca aceita ser iframada por ela mesma, e é ELA quem monta o
  // ambiente lá dentro — com a sessão que ele exige.
  //
  // Isso não é preferência de estilo, é a única forma que funciona para os dois. A sessão
  // viaja diferente em cada um (medido em 26/08/2026):
  //   Exchange   → `mexchange2.<dominio>/exchange`, SEM parâmetro nenhum: vai por cookie.
  //   Sportsbook → `prod…msjxk.com/br-pt/spbk?…&operatorToken=<86 chars>`: vai na URL.
  // Guardar o endereço do Sportsbook sem a query é guardar a porta sem a chave — o frame
  // sobe deslogado e a API responde `{data:[]}`, sem erro nenhum (foi o que deu 820 em vez
  // de 837). E guardar a query seria gravar credencial em disco, que ainda por cima vence.
  // Pedindo à casca, o token nasce novo a cada montagem e nunca passa por aqui.
  const BOLSA_ROTA_EX = "/b/exchange";
  const BOLSA_ROTA_SB = "/fbook";

  // ── HORIZONTE DA VARREDURA (s351) ────────────────────────────────────────────
  //
  // Até aqui o robô varria 3 ANOS FIXOS a cada clique (`DIAS_HISTORICO = 1095`), e o
  // resultado eram 26 requisições sequenciais no Exchange (13 fatias de 90 dias × 2 status)
  // para reencontrar, toda vez, o mesmo histórico que já estava no banco. Na 1ª captura da Bolsa isso trouxe 477 bilhetes de 2025 que o dono
  // nem queria — US$ 4,86 de IA numa extração só. O corte do backend
  // (`main._CORTE_HISTORICO`) resolveu o custo, mas não o tempo: o bloco cortado viaja
  // inteiro até lá para ser jogado fora.
  //
  // A régua nova tem duas metades, e a segunda só é segura por causa de uma medição:
  //
  //   1ª captura desta casa neste navegador → 1 ANO. Casa nenhuma varre mais que isso por
  //   conta própria. O que for mais antigo entra por pedido explícito no painel.
  //
  //   Recapturas → 15 dias de LIQUIDADAS + 90 de ABERTAS, esticados até cobrir o tempo
  //   parado (mais 3 dias de margem) quando o operador fica sem capturar.
  //
  // ⚠️ **POR QUE 15 DIAS NÃO PERDE A APOSTA ANTIGA QUE LIQUIDOU HOJE.** Medido na tela da
  // casa em 13/09/2026: no Exchange o `after-day`/`before-day` recorta pela data que
  // CORRESPONDE AO STATUS PEDIDO. Com o status das liquidadas, a data é a da LIQUIDAÇÃO.
  // O bilhete `47658074` (colocado 31/12/2025, evento 03/01/2026, liquidado 04/01/2026)
  // aparece na janela de 04/01 e **não** aparece na de 30–31/12, onde ele foi colocado.
  // Então uma janela curta de liquidadas pega o que liquidou nela, não importa quando a
  // aposta foi feita. No bundle da casa a função de relatório aceita só `after-day`,
  // `before-day` e `status` — não há um terceiro parâmetro de data escondido.
  //
  // As ABERTAS são o oposto: não têm data de liquidação, então ali o recorte é pela
  // colocação. Por isso elas têm janela própria e maior. Custa o mesmo: com fatias de 90
  // dias, qualquer janela de 1 a 90 dias é UMA requisição.
  const BOLSA_TETO_DIAS    = 365;   // teto de sanidade: nunca mais que 1 ano sem pedido
  const BOLSA_DIAS_LIQ     = 15;    // recaptura, liquidadas (recorte pela liquidação)
  const BOLSA_DIAS_ABERTAS = 90;    // recaptura, abertas (recorte pela colocação)
  const BOLSA_MARGEM_DIAS  = 3;     // folga sobre o tempo parado
  const _bolsaChaveCap = (casa) => "capUltima:" + casa;

  // Escreve o estado no painel. Sem isto a tela fica em "0 bilhetes" durante a montagem
  // dos ambientes e a varredura — que foi como o operador leu "travou" (s299 e de novo aqui).
  function _bolsaEstado(ctx, txt) {
    try { ctx.painel.contador.textContent = txt; } catch (e) {}
  }

  // Quanto varrer. `diasPainel` é o look-back do popup e só MANDA quando pede MAIS que a
  // régua — é a válvula para "quero o histórico inteiro de novo", e é ela que substitui o
  // horizonte fixo sem tirar o controle de quem opera.
  async function _bolsaHorizonte(casa, diasPainel) {
    let carimbo = 0;
    try {
      const g = await chrome.storage.local.get([_bolsaChaveCap(casa)]);
      carimbo = Number(g[_bolsaChaveCap(casa)]) || 0;
    } catch (e) {}
    // Carimbo no futuro = relógio mexido. Trata como se não houvesse: varre o ano.
    const primeira = !carimbo || carimbo > Date.now();
    const parado = primeira ? BOLSA_TETO_DIAS
                 : Math.ceil((Date.now() - carimbo) / 86400000) + BOLSA_MARGEM_DIAS;
    const teto = (n) => Math.min(BOLSA_TETO_DIAS, Math.max(1, n));
    let dias        = primeira ? BOLSA_TETO_DIAS : teto(Math.max(BOLSA_DIAS_LIQ, parado));
    let diasAbertas = primeira ? BOLSA_TETO_DIAS : teto(Math.max(BOLSA_DIAS_ABERTAS, parado));
    const n = Math.max(0, Number(diasPainel) || 0);
    if (n > dias) dias = teto(n);
    if (n > diasAbertas) diasAbertas = teto(n);
    return { dias, diasAbertas, primeira,
             rotulo: primeira ? "o histórico (1 ano)" : "os últimos " + dias + " dias" };
  }

  // Carimba a varredura COMPLETA. Só isso autoriza a próxima a ser curta: parada pelo
  // operador, erro do replay ou ambiente que não deu o `fim` real significam que a
  // varredura pode ter faltado pedaço, e aí a seguinte tem de voltar a ser longa.
  async function _bolsaCarimbar(casa, ctx) {
    if (ctx.parar() || bdaErro || bdsErro || !bdaFimReal || !bdsFimReal) {
      console.log("[SharpenUp] Bolsa: varredura incompleta — o horizonte NÃO foi carimbado " +
                  "(parar=" + ctx.parar() + " · erro=" + (bdaErro || bdsErro || "-") +
                  " · fim=" + bdaFimReal + "/" + bdsFimReal + ")");
      return;
    }
    try { await chrome.storage.local.set({ [_bolsaChaveCap(casa)]: Date.now() }); } catch (e) {}
  }

  // Monta, oculto, o ambiente cujo inject ainda não deu sinal de vida. Devolve os elementos
  // criados para o chamador removê-los no fim — iframe esquecido no DOM da casa é lixo que
  // fica rodando na página do operador.
  async function _bolsaMontarFaltantes() {
    const criados = [];
    const montar = (rota) => {
      try {
        const f = document.createElement("iframe");
        f.src = location.origin + rota;
        f.setAttribute("aria-hidden", "true");
        f.style.cssText = "position:fixed;left:-10000px;top:0;width:1200px;height:900px;border:0;opacity:0;pointer-events:none";
        document.body.appendChild(f);
        criados.push(f);
      } catch (e) {}
    };
    if (!bdaHookVivo) montar(BOLSA_ROTA_EX);
    if (!bdsHookVivo) montar(BOLSA_ROTA_SB);
    if (!criados.length) return criados;
    // Espera o inject do frame recém-montado dar o heartbeat. Agora são DUAS cargas até ele
    // (casca + ambiente), então o teto é mais longo que o de um iframe direto.
    for (let i = 0; i < 80 && (!bdaHookVivo || !bdsHookVivo); i++) await sleep(250);
    return criados;
  }

  // Pede o acumulado aos dois injects. Vai para a própria janela E para os iframes: os
  // injects vivem DENTRO deles (um é de outra origem), e `postMessage` do topo não desce.
  //
  // Desce DOIS níveis. Quando o ambiente é montado pela casca, o inject fica no NETO — o
  // filho é a casca e o pedido morreria nela. `frames`/`length`/`postMessage` são as três
  // coisas legíveis entre origens, então a descida funciona sem acesso ao documento. A volta
  // não depende disso: o `enviar()` do inject responde direto ao `window.top`.
  function _bdaPedir(chave, dias, diasAbertas) {
    const msg = { [chave]: true, dias: dias, diasAbertas: diasAbertas };
    const entregar = (alvo, nivel) => {
      try { alvo.postMessage(msg, "*"); } catch (e) {}
      if (nivel >= 2) return;
      let n = 0;
      try { n = alvo.length; } catch (e) { return; }
      for (let i = 0; i < n && i < 24; i++) {
        let filho = null;
        try { filho = alvo.frames[i]; } catch (e) { continue; }
        if (filho) entregar(filho, nivel + 1);
      }
    };
    entregar(window, 0);
  }

  // Robô genérico dos dois ambientes: a mecânica é idêntica (pedir → esperar o `fim` real →
  // consumir o que chegou), só mudam o mapa, o formatador e o teste de "aberta".
  async function _roboBolsa(ctx, cfg, horiz) {
    const blocos = [], usados = new Set();
    let travado = false;
    // O horizonte vem do `_bolsaHorizonte`, não mais do `cutoff` do painel: aqui a régua é
    // "o que pode ter mudado desde a última varredura completa", e não "os últimos N dias"
    // que o operador escolheu para as casas que se raspam por scroll.
    const dias = horiz.dias, diasAbertas = horiz.diasAbertas;

    const processar = () => {
      const todos = Array.from(cfg.mapa.values()).sort((a, b) =>
        (Date.parse(cfg.quando(b)) || 0) - (Date.parse(cfg.quando(a)) || 0));
      for (const b of todos) {
        const cod = String(b.ref || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }
        usados.add(cod);
        // ⚠ A JANELA DE DIAS **NÃO CORTA** NESTA CASA — e isso é decisão, não esquecimento.
        // O `lookbackDias` existe para casas onde raspar é caro; aqui a API entrega o
        // histórico inteiro em ~5 s e a recaptura não paga IA de novo (a Bolsa está no
        // pré-dedup por código do backend). Na 1ª captura ao vivo (s299) o corte padrão de
        // 30 dias trouxe 21 de 418 bilhetes e parou na borda exata do cutoff — o operador
        // leu como "travou na primeira página". O freio incremental continua sendo o
        // `stopId` acima, que é preciso; janela de tempo aqui só escondia bilhete.
        blocos.push(cfg.fmt(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
      }
    };

    _bdaPedir(cfg.pedido, dias, diasAbertas);
    await sleep(400);
    processar();

    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !cfg.fim() && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (cfg.mapa.size > ultTotal) { ultTotal = cfg.mapa.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 20000) break;   // 20s parado, sem fim real → desiste
    }
    await sleep(400);
    processar();
    return blocos;
  }

  async function roboBDAPassive(ctx, horiz) {
    // A coluna Data da planilha continua saindo do EVENTO, no formatador — o `quando` daqui
    // só ordena a lista, e o recorte de verdade quem faz é a casa (ver `_bolsaHorizonte`).
    const blocos = await _roboBolsa(ctx, {
      mapa: bdaById, fmt: formatTicketBDA, aberta: _abertaBDA,
      quando: (b) => b.colocada || b.inicio, pedido: "__sharpenupBDAReq",
      fim: () => bdaFimReal,
    }, horiz);
    console.log("[SharpenUp] Bolsa/Exchange: " + blocos.length + " bilhete(s) · bdaById=" + bdaById.size +
                " · hook=" + bdaHookVivo + " · respostas=" + bdaRespostas +
                " · não casadas=" + bdaNaoCasadas + " · fimReal=" + bdaFimReal);
    return blocos;
  }

  async function roboBDSPassive(ctx, horiz) {
    const blocos = await _roboBolsa(ctx, {
      mapa: bdsById, fmt: formatTicketBDS, aberta: _abertaBDS,
      quando: (b) => b.criado, pedido: "__sharpenupBDSReq",
      fim: () => bdsFimReal,
    }, horiz);
    console.log("[SharpenUp] Bolsa/Sportsbook: " + blocos.length + " bilhete(s) · bdsById=" + bdsById.size +
                " · hook=" + bdsHookVivo + " · respostas=" + bdsRespostas + " · fimReal=" + bdsFimReal);
    return blocos;
  }

  // ── Stake modo API (passivo + replay paginado por `range_start`) ──────────────
  // A Stake roda KAMBI (mesmo motor da KTO) atrás de um REST próprio. Por isso o vocabulário
  // de mercado é o MESMO da KTO — `Total de Escanteio por <time>`, `Resultado Final`, esporte
  // em caixa alta — e a `CASA_STAKE.md §9` copia o mapa da KTO. O que muda é a embalagem:
  // dinheiro em REAIS (não milésimos) e status em INTEIRO (não string).
  //
  // De-para do `bet_status`, medido contra o rótulo do card (recon s257). O canônico vive na
  // `CASA_STAKE.md §5`; aqui é só a leitura. Enum FORA deste mapa sobe cru e não é liquidado.
  const _ST_STK = { 1: "aberta", 2: "ganha", 3: "perdida", 4: "anulada" };

  // Stake efetivo. `bet_total_stake` vem **0 em toda ANULADA** — o valor real (o "Valor Total"
  // do card) está em `bet_request_stake`. Ler o campo óbvio grava R$0,00 em 100% delas.
  const _stakeSTK = (b) => (typeof b.stake === "number" && b.stake > 0) ? b.stake
                         : (typeof b.stakePedida === "number" ? b.stakePedida : 0);

  // Odd EXATA = produto das odds das pernas. `bet_total_odds` é arredondada a 2 casas pela
  // casa (3.7 onde o real é 3,702056) e na PERDIDA não há dinheiro nenhum para derivar
  // (`bet_payout` e `bet_potential_payout` são os dois 0).
  function _oddProdSTK(b) {
    const sels = b.sels || [];
    if (!sels.length) return null;
    let p = 1;
    for (const s of sels) {
      const o = (typeof s.oddBoost === "number" && s.oddBoost > 0) ? s.oddBoost : s.odd;
      if (typeof o !== "number" || !(o > 0)) return null;
      p *= o;
    }
    return p;
  }

  // Concilia odd × dinheiro, como o `_conciliaKTO` — com uma diferença: aqui a "declarada" é
  // o PRODUTO das pernas, não um campo (o campo já vem arredondado). Se o produto explica o
  // dinheiro até o centavo, ele é a odd verdadeira (quem arredondou foi o pagamento:
  // 3,702056 × 150 = 555,3084 → pago 555,31). Se NÃO explica — boost, cashout, liquidação
  // antecipada — o dinheiro manda, que é a regra global do W. Nunca trunca: só escolhe a fonte.
  function _conciliaSTK(dinheiro, stake, prod) {
    if (prod != null && stake > 0 && Math.abs(dinheiro - prod * stake) <= 0.01) return prod;
    return dinheiro / stake;
  }

  // Ordem: retorno real (W, já com boost/cashout) → retorno potencial (aberta/anulada) →
  // produto das pernas (perdida, onde a odd não move P/L mas a planilha precisa dela).
  function _oddSTK(b) {
    const st = _stakeSTK(b), prod = _oddProdSTK(b);
    const pot = (typeof b.potencialBoost === "number" && b.potencialBoost > 0) ? b.potencialBoost : b.potencial;
    if (st > 0 && typeof b.payout === "number" && b.payout > 0) return _conciliaSTK(b.payout, st, prod);
    if (st > 0 && typeof pot === "number" && pot > 0) return _conciliaSTK(pot, st, prod);
    if (prod != null) return prod;
    return (typeof b.oddBoost === "number" && b.oddBoost > 0) ? b.oddBoost : b.odd;
  }

  // Leitura pelo ENUM, **não** pelo dinheiro. Na Stake `bet_payout` é 0 na ANULADA *e* na
  // PERDIDA: o dinheiro não distingue as duas. A KTO pode derivar do dinheiro (`_resultadoKTO`);
  // aqui a mesma heurística marcaria toda anulada como L.
  function _resultadoSTK(b) {
    const k = _ST_STK[b.status];
    if (k === "aberta") return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    if (k === "ganha") return "Ganho → W (retorno R$ " + _brl(b.payout || 0) + ")";
    if (k === "perdida") return "Perdeu → L";
    if (k === "anulada") return "Anulada pela casa (stake devolvido; P/L zero) → V";
    return "bet_status=" + String(b.status) + " (a conferir — não liquidar automaticamente)";
  }

  function _tipoSTK(b) {
    const sels = b.sels || [];
    if (sels.length >= 2) {
      const jogos = new Set(sels.map((s) => s.eventoId).filter(Boolean));
      if (jogos.size === 1) return "Bet Builder (mesmo jogo · " + sels.length + " seleções)";
      return "Múltipla (" + sels.length + " seleções)";
    }
    if (sels.length === 1) return "Simples";
    return "";
  }

  function formatTicketSTK(b) {
    const L = [];
    L.push("[Código: " + b.ref + "]");
    // `_dhKTO` é reusado de propósito: é exatamente a mesma conversão (ISO UTC → America/
    // Sao_Paulo, data + hora). Duplicar a função só criaria duas verdades para o mesmo fuso.
    const dh = _dhKTO(b.colocada);
    if (dh) L.push("Data (colocação): " + dh);
    L.push("Stake: " + _brl(_stakeSTK(b)));
    _linhaMoeda(L, b.moeda);
    L.push("Status: " + _resultadoSTK(b));
    // Status CRU da API — é ele que a CASA_STAKE.md traduz. Sem isso, um enum novo (cashout,
    // meio-ganho, recusado) viraria chute a partir do dinheiro.
    L.push("Status (API): bet_status=" + String(b.status) + " · ticket_status=" + String(b.ticketStatus));
    const odd = _oddSTK(b);
    if (odd != null) L.push("Odd: " + _oddTxtKTO(odd));
    const tipo = _tipoSTK(b);
    if (tipo) L.push("Tipo: " + tipo);

    // Retorno de bilhete ABERTO é POTENCIAL, nunca "retorno" — senão a IA liquida uma aposta
    // que ainda está correndo.
    if (_ST_STK[b.status] === "aberta" && typeof b.potencial === "number" && b.potencial > 0) {
      L.push("Retorno potencial: R$ " + _brl(b.potencial));
    }
    if (_ST_STK[b.status] === "anulada") {
      // Na anulada o card mostra "Valor Total" (= bet_request_stake) e "Pagamento R$0,00".
      // Deixa explícito para a IA não ler o pagamento zero como derrota.
      L.push("Obs. da casa: aposta anulada — `bet_total_stake` veio 0 e o valor exibido é o " +
             "solicitado (R$ " + _brl(b.stakePedida || 0) + "). Não é perda: P/L zero.");
    }
    if (typeof b.cashout === "number" && b.cashout > 0) {
      L.push("Cashout disponível: R$ " + _brl(b.cashout) + (b.cashoutStatus ? " [" + b.cashoutStatus + "]" : ""));
    }
    if (b.oddBoost != null || b.potencialBoost != null) {
      const partes = [];
      if (b.oddBoost != null) partes.push("odd turbinada " + _oddTxtKTO(b.oddBoost));
      if (b.potencialBoost != null) partes.push("retorno turbinado R$ " + _brl(b.potencialBoost));
      L.push("Boost: " + partes.join(" · "));
    }
    if (b.bonusTipo != null) L.push("Tipo de bônus (API): " + String(b.bonusTipo));
    if (b.ticket) L.push("Ticket da casa: " + b.ticket);

    L.push("Seleções:");
    for (const s of (b.sels || [])) {
      const bits = [];
      if (s.mercado) bits.push(s.mercado + ":");
      bits.push(s.label || "");
      if (s.status != null) bits.push("[sel_status=" + String(s.status) + (s.antecipada ? " · liquidação antecipada" : "") + "]");
      L.push("- " + bits.join(" ").trim());
      const ctx2 = [];
      if (s.jogo) ctx2.push("Jogo: " + s.jogo);
      if (s.esporte) ctx2.push("Esporte: " + s.esporte + (_SPORT_KTO[s.esporte] ? " (" + _SPORT_KTO[s.esporte] + ")" : ""));
      if (s.inicio) ctx2.push("Início: " + _dhKTO(s.inicio));
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (s.resultado && s.resultado !== "N/A") L.push("    Resultado do mercado (casa): " + s.resultado);
      const oS = (typeof s.oddBoost === "number" && s.oddBoost > 0) ? s.oddBoost : s.odd;
      if (oS != null) L.push("    Odd da perna: " + _oddTxtKTO(oS));
    }
    return L.join("\n");
  }

  async function roboSTKPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      // Ordem estável: mais recente primeiro (a lista da Stake é assim), para o corte da
      // janela de dias cair no lugar certo.
      const todos = Array.from(stkById.values()).sort((a, b) =>
        (Date.parse(b.colocada) || 0) - (Date.parse(a.colocada) || 0));
      for (const b of todos) {
        const cod = String(b.ref || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }   // último já extraído
        usados.add(cod);
        // Janela de dias corta só as RESOLVIDAS (pela data de colocação, que é a que o card
        // mostra). Aberta nunca corta — senão uma resolvida velha interromperia antes delas.
        const dt = b.colocada ? Date.parse(b.colocada) : NaN;
        const aberta = _ST_STK[b.status] === "aberta";
        const passou = !aberta && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketSTK(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }   // passou da janela → para
      }
    };

    // Pede ao stk_inject o acumulado + arranca o replay (repagina cada variante até
    // `next_page_exists:false`).
    try { window.postMessage({ __sharpenupSTKReq: true }, "*"); } catch (e) {}
    await sleep(400);
    processar();

    // Espera o replay terminar (stkFimReal), consumindo o que for chegando. Não para no 1º
    // obstáculo: só desiste por teto depois de muitos segundos sem crescer.
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !stkFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (stkById.size > ultTotal) { ultTotal = stkById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;   // 15s parado, sem fim real → desiste
    }
    await sleep(400);
    processar();   // consome o que chegou por último
    console.log("[SharpenUp] Stake: " + blocos.length + " bilhete(s) · stkById=" + stkById.size +
                " · hook=" + stkHookVivo + " · respostas=" + stkRespostas + " · fimReal=" + stkFimReal);
    return blocos;
  }

  // ── Novibet modo API (passivo + replay que ALARGA a janela) ──────────────────
  // De-para do resultado do BILHETE. A casa manda string legível, não enum numérico — e
  // mesmo assim ela sobe CRUA na linha `Status (API):`, para que um valor novo (cashout,
  // anulada, meia-liquidação) seja reconhecível em vez de chutado. O canônico vive na
  // `CASA_NOVIBET.md §5`; aqui é só a leitura.
  const _ST_NV = { Won: "ganha", Lost: "perdida", Pending: "aberta" };
  const _abertaNV = (b) => _ST_NV[b.resultado] === "aberta";

  // Esporte: a casa escreve em pt-PT (`Ténis`, `Voleibol`) e o MASTER_ESPORTES é pt-BR.
  // A tradução canônica é da CASA_NOVIBET.md §3; esta dica só evita que a IA tenha de
  // adivinhar. Sysname fora do mapa sobe cru — nunca vira chute.
  const _SPORT_NV = {
    SOCCER: "Futebol", TENNIS_SINGLES: "Tênis", TENNIS_DOUBLES: "Tênis",
    BASKETBALL: "Basquete", VOLLEYBALL: "Vôlei", ICE_HOCKEY: "Hóquei no Gelo",
    HANDBALL: "Handebol", TABLE_TENNIS: "Tênis de Mesa", BASEBALL: "Beisebol",
    AMERICAN_FOOTBALL: "Futebol Americano", MMA: "UFC/MMA", BOXING: "Boxe",
    ESPORTS: "eSports", DARTS: "Dardos", SNOOKER: "Sinuca", RUGBY: "Rugby",
    CRICKET: "Críquete", GOLF: "Golfe", FUTSAL: "Futsal", BADMINTON: "Badminton",
  };

  // Rótulo em português do sistema, derivado do PRÓPRIO nome do tipo (`Fold2` → duplas).
  // Derivar do número é o que mantém a casa funcionando quando aparecer `Fold3`/`Fold4`
  // sem ninguém tocar no código; tipo que não casar o padrão sobe cru.
  const _SIS_NV = { 2: "Duplas", 3: "Triplas", 4: "Quádruplas", 5: "Quíntuplas", 6: "Sêxtuplas" };
  function _foldNV(tipo) {
    const m = /^Fold(\d+)$/i.exec(String(tipo || ""));
    if (!m) return null;
    const k = parseInt(m[1], 10);
    return (k >= 2) ? { k: k, rotulo: _SIS_NV[k] || ("Múltiplas de " + k) } : null;
  }

  // A odd que vai ao TSV.
  //   • GANHO → Retorno ÷ Stake, com precisão total (regra global do W). Cobre de graça o
  //     boost multiplicativo da casa (`factor` 1.05) e o sistema, onde só parte das linhas
  //     ganha e nenhuma odd declarada explica o pagamento.
  //   • ABERTA / PERDIDA → a odd ESTRUTURAL. Em múltipla comum é `placedPrice` (que já vem
  //     pós-boost e bate com o produto das pernas em 23 de 23). Em SISTEMA o `placedPrice`
  //     NÃO é odd: é a SOMA dos produtos das C(n,k) linhas (19 de 19), então a odd
  //     estrutural é essa soma ÷ nº de linhas = a MÉDIA do MASTER_RESULTADO §7.3.
  // A odd ESTRUTURAL, sem olhar o dinheiro: múltipla comum = `placedPrice`; sistema = a
  // soma das linhas ÷ nº de linhas (a média do §7.3). É a odd de bilhete aberto/perdido, e
  // segue valendo como referência estrutural mesmo quando o bilhete ganhou.
  function _oddEstruturalNV(b) {
    const v = b.odd && b.odd.valor;
    if (v == null) return null;
    const linhas = b.linhas || 1;
    return linhas > 1 ? (v / linhas) : v;
  }

  // W paga pelo dinheiro (regra global): Retorno ÷ Stake, com precisão total.
  const _oddPorDinheiroNV = (b) =>
    !_abertaNV(b) && b.pagou != null && b.pagou > 0 && b.stake > 0;

  function _oddNV(b) {
    if (_oddPorDinheiroNV(b)) return b.pagou / b.stake;
    return _oddEstruturalNV(b);
  }

  function _statusNV(b) {
    const s = _ST_NV[b.resultado];
    if (s === "aberta") return "Em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    if (s === "ganha") return "Ganhou → W";
    if (s === "perdida") return "Perdeu → L";
    // Valor novo (anulada, cashout, meia-liquidação): sobe cru e NÃO vira W/L por chute.
    return (b.resultado || "(sem resultado)") + " (a conferir — não liquidar automaticamente)";
  }

  function formatTicketNV(b) {
    const L = [];
    L.push("[Código: " + b.ref + "]");
    // `_dhKTO` é reusado de propósito: é exatamente a mesma conversão (ISO UTC → America/
    // Sao_Paulo, data + hora). Duplicar só criaria duas verdades para o mesmo fuso.
    // Conferido ao segundo contra o card: 2026-08-16T15:01:27Z ⇄ "16/8/2026, 12:01:27".
    const dh = _dhKTO(b.colocada);
    if (dh) L.push("Data (colocação): " + dh);
    L.push("Stake: " + _brl(b.stake));
    L.push("Status: " + _statusNV(b));
    // Resultado CRU da API — é ele que a CASA_NOVIBET.md traduz.
    L.push("Status (API): result=" + String(b.resultado) + " · ticketType=" + String(b.tipo) +
           " · multiplier=" + String(b.linhas));

    const fold = _foldNV(b.tipo);
    const n = (b.sels || []).length;
    if (fold && (b.linhas || 0) > 1) {
      // Formato lido pelo backend (`sistemas_do_texto`) para montar a 12ª coluna `Sistema`:
      // `Tipo: SISTEMA <rótulo> — <N> apostas de <k> seleção(ões)`. Sem isto, um `3 x Duplas`
      // e a TRIPLA das mesmas seleções ficariam indistinguíveis no banco.
      L.push("Tipo: SISTEMA " + fold.rotulo + " — " + b.linhas + " apostas de " + fold.k +
             " seleção(ões), sobre " + n + " seleções · aposta unitária R$ " + _brl(b.stakeLinha) +
             " · total R$ " + _brl(b.stake) + " (a Stake acima é o TOTAL — é ela que vale)");
      // A conferência independente: C(n,k) tem de dar exatamente as N linhas do bilhete.
      // Quando não fecha (Trixie/Yankee, que misturam tamanhos), entregamos o dado e a
      // regra, nunca um número chutado — mesma política da bet365.
      const media = _oddEstruturalNV(b);
      if (_cnkB3(n, fold.k) === b.linhas && media != null) {
        L.push("Odd (estrutural do sistema): " + _oddTxtKTO(media) +
               "  ← JÁ CALCULADA (média das " + b.linhas + " linhas). NÃO multiplique as " +
               "odds das seleções — o produto é a odd da múltipla cheia, que este bilhete " +
               "NÃO é. Em bilhete ganho vale Retorno ÷ Aposta (MASTER_RESULTADO §7.1).");
      } else {
        L.push("Odd (estrutural do sistema): calcule pela MASTER_RESULTADO §7 — média das " +
               b.linhas + " linhas. NUNCA o produto simples das odds.");
      }
      // `placedPrice` do sistema é a SOMA das linhas, não uma odd. Dito explicitamente para
      // a IA não copiar o número que o card estampa.
      if (b.odd && b.odd.texto) {
        L.push("Obs. da casa: o card mostra @ " + b.odd.texto + " — esse número é a SOMA dos " +
               "multiplicadores das " + b.linhas + " linhas, NÃO a odd do bilhete.");
      }
    } else if (n === 1) {
      L.push("Tipo: Simples");
    } else if (n > 1) {
      L.push("Tipo: Múltipla (" + n + " seleções)");
    }

    const odd = _oddNV(b);
    if (odd != null) {
      L.push("Odd: " + _oddTxtKTO(odd) + (_oddPorDinheiroNV(b) ? " (= Retorno ÷ Stake)" : ""));
    }

    // Retorno de bilhete ABERTO é POTENCIAL, nunca "retorno" — senão a IA liquida uma aposta
    // que ainda está correndo. `finalFinancials.payout` é potencial SEMPRE nesta casa: ele
    // continua estampando o prêmio cheio mesmo em bilhete perdido.
    if (_abertaNV(b)) {
      if (typeof b.potencial === "number" && b.potencial > 0) {
        L.push("Retorno potencial: R$ " + _brl(b.potencial) + " (POTENCIAL — a aposta não liquidou)");
      }
    } else if (b.pagou != null) {
      L.push("Retorno: R$ " + _brl(b.pagou));
    }

    if (typeof b.imposto === "number" && b.imposto > 0) {
      L.push("Imposto retido na fonte: R$ " + _brl(b.imposto) +
             " (o Retorno acima é o valor pago pela casa)");
    }
    // Boost desta casa é MULTIPLICATIVO e pago por fora da odd (`payout = stake × odd ×
    // factor`; factor 1,05 medido). A odd do W já o absorve por vir do dinheiro.
    if (b.boost && (b.boost.amount || (b.boost.factor && b.boost.factor !== 1))) {
      L.push("Boost: fator " + String(b.boost.factor).replace(".", ",") +
             " · valor extra R$ " + _brl(b.boost.amount) +
             (b.boost.isMax ? " (máximo)" : ""));
    }
    // Odd riscada: uma perna anulada/meio-anulada muda o multiplicador do bilhete.
    if (b.oddFinal && b.oddFinal.valor != null && b.odd && b.odd.valor != null &&
        b.oddFinal.valor !== b.odd.valor) {
      L.push("Odd revisada pela casa: " + _oddTxtKTO(b.odd.valor) + " → " +
             _oddTxtKTO(b.oddFinal.valor) + " (alguma seleção foi anulada — ver as pernas)");
    }
    if (b.cashout || b.cashoutPreco) {
      L.push("Cashout (dado cru da casa): " + JSON.stringify(b.cashout || b.cashoutPreco));
    }
    if (b.liquidada) L.push("Liquidado em: " + _dhKTO(b.liquidada));

    L.push("Seleções:");
    for (const s of (b.sels || [])) {
      const bits = [];
      if (s.mercado) bits.push(s.mercado + ":");
      bits.push(s.selecao || "");
      if (s.resultado) bits.push("[" + s.resultado + "]");
      L.push("- " + bits.join(" ").trim());
      const ctx2 = [];
      if (s.jogo) ctx2.push("Jogo: " + s.jogo);
      if (s.esporte) {
        const can = _SPORT_NV[s.esporteSys];
        ctx2.push("Esporte: " + s.esporte + (can && can !== s.esporte ? " (" + can + ")" : ""));
      }
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (s.odd && s.odd.valor != null) L.push("    Odd da perna: " + _oddTxtKTO(s.odd.valor));
      const marcas = [];
      if (s.aoVivo) marcas.push("ao vivo");
      if (s.turbinada) marcas.push("odd turbinada pela casa");
      if (s.banker) marcas.push("banker (perna fixa do sistema)");
      if (s.sobrescrito) marcas.push("resultado sobrescrito: " + s.sobrescrito);
      if (s.tag) marcas.push("tag: " + s.tag);
      if (marcas.length) L.push("    " + marcas.join(" · "));
    }
    return L.join("\n");
  }

  async function roboNVPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      // Ordem estável: mais recente primeiro (a lista da casa é Descending por colocação),
      // para o corte da janela de dias cair no lugar certo.
      const todos = Array.from(nvById.values()).sort((a, b) =>
        (Date.parse(b.colocada) || 0) - (Date.parse(a.colocada) || 0));
      for (const b of todos) {
        const cod = String(b.ref || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }   // último já extraído
        usados.add(cod);
        // Janela de dias corta só as RESOLVIDAS (pela data de colocação, que é a que o card
        // mostra). Aberta nunca corta — senão uma resolvida velha interromperia antes delas.
        const dt = b.colocada ? Date.parse(b.colocada) : NaN;
        const passou = !_abertaNV(b) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketNV(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }   // passou da janela → para
      }
    };

    // Pede ao nv_inject o acumulado + arranca o replay (alarga a janela para 12 meses e
    // varre com `result:null`, que traz abertas e fechadas juntas).
    try { window.postMessage({ __sharpenupNVReq: true }, "*"); } catch (e) {}
    await sleep(400);
    processar();

    // Espera o replay terminar (nvFimReal), consumindo o que for chegando. Não para no 1º
    // obstáculo: só desiste por teto depois de muitos segundos sem crescer.
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !nvFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (nvById.size > ultTotal) { ultTotal = nvById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;   // 15s parado, sem fim real → desiste
    }
    await sleep(400);
    processar();   // consome o que chegou por último
    console.log("[SharpenUp] Novibet: " + blocos.length + " bilhete(s) · nvById=" + nvById.size +
                " · hook=" + nvHookVivo + " · respostas=" + nvRespostas + " · fimReal=" + nvFimReal +
                (nvTruncado ? " · janela truncada em 12 meses pela casa" : ""));
    return blocos;
  }

  // ── Motor Rogue: Betão · R7 · 7Games (passivo + replay que ALARGA a janela) ──
  //
  // De-para do `BetStatusId`, PROVADO PELO DINHEIRO em 27 de 27 bilhetes das três contas
  // (recon s335) — não pelo rótulo, que aqui nem existe: a API manda enum numérico puro.
  //
  //     0 → CurrentBetBalance 0  e SEM `Result`      → aberta
  //     1 → CurrentBetBalance 0                      → perdida
  //     2 → CurrentBetBalance = stake × odd          → ganha
  //     4 → CurrentBetBalance = stake exato          → anulada (Result: "")
  //
  // O canônico vive nas `casas/CASA_BETAO.md` · `CASA_R7.md` · `CASA_7GAMES.md §5`; aqui é
  // só a leitura. Enum fora deste mapa sobe CRU e NÃO é liquidado — a casa tem `/v1/cashout/*`
  // no bundle e nenhum cashout apareceu na amostra, então o valor novo vai aparecer um dia.
  const _ST_RG = { 0: "aberta", 1: "perdida", 2: "ganha", 4: "anulada" };
  const _abertaRG = (b) => _ST_RG[b.statusBilhete] === "aberta";

  // A odd que vai ao TSV.
  //
  //   • GANHO → `Retorno ÷ Stake`, com precisão total (regra global do W, MASTER_RESULTADO
  //     §2). Nesta casa a divisão reproduz a odd declarada ao centavo — 1004,64 ÷ 598 =
  //     1,68 exato —, mas a regra é global e não se negocia por casa; e é ela que absorve
  //     de graça qualquer boost ou cashout que apareça no futuro.
  //
  //   • ABERTA / PERDIDA / ANULADA → a odd DECLARADA (`BetClientOdds`). Aqui isso não é
  //     preferência, é a diferença entre gravar a odd certa e gravar lixo: em L o retorno é
  //     0 e a divisão daria **odd 0** — o zero que faz um bilhete ganho virar −1u (CLAUDE.md,
  //     "Zero não é ausência"); em V o retorno é a própria stake e a divisão daria 1,00,
  //     apagando a odd real do bilhete (MASTER_RESULTADO §5.1.2 manda usar a odd exibida).
  const _oddPorDinheiroRG = (b) =>
    b.statusBilhete === 2 && typeof b.retorno === "number" && b.retorno > 0 &&
    typeof b.stake === "number" && b.stake > 0;

  function _oddRG(b) {
    if (_oddPorDinheiroRG(b)) return b.retorno / b.stake;
    // `oddTexto` preserva a precisão que a casa escreveu ("2.50"); o numérico é a rede.
    const t = Number(b.oddTexto);
    if (isFinite(t) && t > 0) return t;
    return (typeof b.odd === "number" && b.odd > 0) ? b.odd : null;
  }

  function _statusRG(b) {
    const s = _ST_RG[b.statusBilhete];
    if (s === "aberta") return "Em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    if (s === "ganha") return "Ganhou → W";
    if (s === "perdida") return "Perdeu → L";
    if (s === "anulada") return "Anulada → V";
    // Enum novo (cashout, meia-liquidação): sobe cru e NÃO vira W/L por chute.
    //
    // A rede por baixo, feita do DINHEIRO (CLAUDE.md, "o rótulo não é a prova — o número
    // é"): resolvido + enum desconhecido + retorno IGUAL à stake ⇒ devolução ⇒ V. Isso
    // fecha a família inteira em vez de um enum de cada vez. Com retorno diferente da
    // stake o desconhecido continua subindo como "a conferir": inferir W/L de um enum que
    // não se conhece é chute.
    if (typeof b.retorno === "number" && typeof b.stake === "number" && b.stake > 0 &&
        Math.abs(b.retorno - b.stake) <= 0.005) {
      return "Anulada → V (enum " + String(b.statusBilhete) + " desconhecido; o retorno é " +
             "igual à stake, então houve devolução)";
    }
    return "BetStatusId " + String(b.statusBilhete) +
           " (a conferir — não liquidar automaticamente)";
  }

  // Data do EVENTO: a mais recente entre as seleções (MASTER_OUTPUT §4, "em apostas
  // múltiplas: usar a data da perna mais recente"). Em aposta AO VIVO ela pode ser ANTERIOR
  // à colocação — medido no vôlei da R7 (evento 19:58, colocada 20:23) —, então nada aqui
  // pode assumir que evento vem depois.
  function _dtEventoRG(b) {
    let melhor = 0;
    for (const s of (b.sels || [])) {
      const t = s.inicio ? Date.parse(s.inicio) : NaN;
      if (!isNaN(t) && t > melhor) melhor = t;
    }
    return melhor ? new Date(melhor).toISOString() : "";
  }

  // Outright/futuro (`EventTypeId: 8`, medido na F1 do Betão). Importa porque nesse tipo
  // `Team1name`/`Team2name` NÃO são adversários — montar "A vs B" com eles inventaria um
  // confronto que não existe — e o `Result` vem como FRASE, não como placar.
  const _outrightRG = (s) => s && s.tipoEvento === 8;

  function formatTicketRG(b) {
    const L = [];
    L.push("[Código: " + b.ref + "]");
    // `_dhKTO` é reusado de propósito: é exatamente a mesma conversão (ISO UTC → America/
    // Sao_Paulo). Duplicar criaria duas verdades para o mesmo fuso.
    const dev = _dhKTO(_dtEventoRG(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dco = _dhKTO(b.colocada);
    if (dco) L.push("Data (colocação): " + dco);
    L.push("Stake: " + _brl(b.stake));
    _linhaMoeda(L, b.moeda);
    L.push("Status: " + _statusRG(b));
    // Enums CRUS — é o que as CASA_*.md traduzem, e o que permite reconhecer um status novo
    // em vez de chutá-lo. `PurchaseStatusId` acompanhou `BetStatusId` em 27/27, mas os dois
    // sobem: o dia em que divergirem é exatamente o dia em que isto vai importar.
    L.push("Status (API): BetStatusId=" + String(b.statusBilhete) +
           " · PurchaseStatusId=" + String(b.statusCompra) +
           " · BetName=" + String(b.tipo));

    const n = (b.sels || []).length;
    if ((b.linhas || 1) > 1) {
      // SISTEMA — nunca visto na amostra (`NumberOfLines` é 1 em 27/27). Se aparecer, a odd
      // é a MÉDIA das linhas (MASTER_RESULTADO §7.3) e NÃO o produto das seleções. Aqui a
      // gente entrega o dado e a regra em vez de um número chutado, como na bet365.
      L.push("Tipo: SISTEMA — " + b.linhas + " linhas sobre " + n + " seleções · aposta " +
             "unitária R$ " + _brl(b.stakeLinha) + " · total R$ " + _brl(b.stake) +
             " (a Stake acima é o TOTAL — é ela que vale). Odd: calcule pela " +
             "MASTER_RESULTADO §7 (média das linhas). NUNCA o produto simples das odds.");
    } else if (n === 1) {
      L.push("Tipo: Simples");
    } else if (n > 1) {
      L.push("Tipo: Múltipla (" + n + " seleções)");
    }

    const odd = _oddRG(b);
    if (odd != null) {
      L.push("Odd: " + _oddTxtKTO(odd) + (_oddPorDinheiroRG(b) ? " (= Retorno ÷ Stake)" : ""));
    }
    // A casa revisou a odd depois da colocação (perna anulada dentro de múltipla, p.ex.).
    if (typeof b.oddOriginal === "number" && typeof b.odd === "number" &&
        b.oddOriginal > 0 && Math.abs(b.oddOriginal - b.odd) > 0.0001) {
      L.push("Odd revisada pela casa: " + _oddTxtKTO(b.oddOriginal) + " → " + _oddTxtKTO(b.odd) +
             " (alguma seleção foi anulada — ver as pernas)");
    }

    // ⚠ AQUI MORA A ARMADILHA DA CASA. `Gain` é o retorno POTENCIAL e vale `stake × odd` em
    // 27 de 27 — inclusive em PERDIDA e em ABERTA. O realizado é `CurrentBetBalance`. Emitir
    // o primeiro como "Retorno" marcaria toda perda como ganho: é a vitória fantasma do
    // `totalWin` da VaideBet (s210) e do `finalFinancials.payout` da Novibet (s271).
    if (_abertaRG(b)) {
      if (typeof b.potencial === "number" && b.potencial > 0) {
        L.push("Retorno potencial: R$ " + _brl(b.potencial) + " (POTENCIAL — a aposta não liquidou)");
      }
    } else if (typeof b.retorno === "number") {
      L.push("Retorno: R$ " + _brl(b.retorno));
    }
    if (!_abertaRG(b) && b.atualizada) L.push("Liquidado em: " + _dhKTO(b.atualizada));

    L.push("Seleções:");
    for (const s of (b.sels || [])) {
      const bits = [];
      if (s.mercado) bits.push(s.mercado + ":");
      bits.push(s.selecao || "");
      // `resultado` é AUSENTE em aberta, VAZIO em anulada, placar em resolvida e FRASE em
      // outright. Só entra entre colchetes quando tem conteúdo — vazio viraria "[]" e a IA
      // leria um resultado que não existe.
      if (s.resultado) bits.push("[" + s.resultado + "]");
      L.push("- " + bits.join(" ").trim());
      const ctx2 = [];
      // Em OUTRIGHT os dois "times" não são adversários: o jogo é a prova inteira.
      if (s.jogo) ctx2.push((_outrightRG(s) ? "Evento (futuro/outright): " : "Jogo: ") + s.jogo);
      if (s.esporte) ctx2.push("Esporte: " + s.esporte);
      if (s.liga) ctx2.push("Liga: " + s.liga);
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (typeof s.odd === "number" && s.odd > 0) L.push("    Odd da perna: " + _oddTxtKTO(s.odd));
      // Linha de handicap/total. `0` é linha LEGÍTIMA (handicap zero), por isso o teste é
      // contra null e nunca truthy.
      if (s.pontos != null) L.push("    Linha (handicap/total): " + String(s.pontos).replace(".", ","));
      const marcas = [];
      if (s.aoVivo) marcas.push("ao vivo");
      if (_outrightRG(s)) marcas.push("outright (não é confronto entre dois times)");
      // Placar NO MOMENTO da aposta — só faz sentido ao vivo, e NÃO é o resultado.
      if (s.aoVivo && (s.placar1 || s.placar2)) {
        marcas.push("placar na hora da aposta: " + String(s.placar1) + " x " + String(s.placar2));
      }
      if (s.mercadoEn && s.mercadoEn !== s.mercado) marcas.push("mercado (en): " + s.mercadoEn);
      if (marcas.length) L.push("    " + marcas.join(" · "));
    }
    return L.join("\n");
  }

  async function roboRGPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      // Ordem estável: mais recente primeiro (a casa devolve Descending por colocação), para
      // o corte da janela de dias cair no lugar certo.
      const todos = Array.from(rgById.values()).sort((a, b) =>
        (Date.parse(b.colocada) || 0) - (Date.parse(a.colocada) || 0));
      for (const b of todos) {
        const cod = String(b.ref || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }   // último já extraído
        usados.add(cod);
        // A janela de dias corta só as RESOLVIDAS (pela colocação, que é a que o card mostra).
        // Aberta nunca corta — senão uma resolvida velha interromperia antes delas.
        const dt = b.colocada ? Date.parse(b.colocada) : NaN;
        const passou = !_abertaRG(b) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketRG(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }   // passou da janela → para
      }
    };

    // Pede ao rg_inject o acumulado + arranca o replay (alarga para 36 meses e pede
    // `status=all`, que traz abertas e liquidadas juntas).
    try { window.postMessage({ __sharpenupRGReq: true }, "*"); } catch (e) {}
    await sleep(400);
    processar();

    // Espera o replay terminar (rgFimReal), consumindo o que for chegando. Não para no 1º
    // obstáculo: só desiste por teto depois de muitos segundos sem crescer.
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !rgFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (rgById.size > ultTotal) { ultTotal = rgById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;   // 15s parado, sem fim real → desiste
    }
    await sleep(400);
    processar();   // consome o que chegou por último
    console.log("[SharpenUp] Rogue: " + blocos.length + " bilhete(s) · rgById=" + rgById.size +
                " · hook=" + rgHookVivo + " · respostas=" + rgRespostas + " · fimReal=" + rgFimReal +
                (rgSemReq ? " · nenhuma requisição aprendida (abra o histórico uma vez)" : ""));
    return blocos;
  }

  // ── 1xBet modo API (passivo + replay que ALARGA a janela) ────────────────────
  // De-para do status do BILHETE, medido em 95 bilhetes de 12 meses: `BetStatus` só assume
  // 1, 2 e 4. O canônico vive na `CASA_1XBET.md §5`; aqui é só a leitura. Enum fora deste
  // mapa sobe CRU e não é liquidado.
  const _ST_X1 = { 1: "aberta", 2: "perdida", 4: "ganha" };
  const _abertaX1 = (b) => _ST_X1[b.status] === "aberta";

  // ⚠ A ANULADA NÃO TEM STATUS PRÓPRIO NESTA CASA. Ela vem como `BetStatus: 4` (ganha), com o
  // stake devolvido inteiro (`WinSum == BetSum`) e `Coef == 1` — o bilhete 16001193: apostou
  // R$ 10, recebeu R$ 10. Quem lê o enum cru marca V como VITÓRIA e infla o P/L em toda
  // anulação. É o inverso exato da lição da Stake (s257): lá o dinheiro não separava V de L e
  // o enum tinha de mandar; aqui o ENUM não separa V de W e o DINHEIRO manda.
  //
  // O critério é o dinheiro, não a odd: `Coef == 1` sozinho aconteceria numa múltipla em que
  // todas as pernas fossem anuladas, e aí o retorno também seria o stake — os dois concordam.
  function _anuladaX1(b) {
    return b.status === 4 && typeof b.pagou === "number" && typeof b.stake === "number" &&
           b.stake > 0 && Math.abs(b.pagou - b.stake) <= 0.005;
  }

  // Odd ESTRUTURAL (a que vale em L, V e aberta).
  //
  // ⚠ O `Coef` do bilhete MENTE NA PERDIDA. Quando uma perna é anulada, a casa recalcula o
  // `Coef` se o bilhete GANHOU (7 de 7 medidos: `Coef` == produto das pernas, e `stake × Coef`
  // == `WinSum` ao centavo) e NÃO recalcula se PERDEU (9 de 9 ficam com o valor PRÉ-anulação:
  // o 16101007 declara 8,607956 onde a estrutura real é 2,11 × 1 × 2,17 = 4,5787).
  //
  // O GATILHO É A PERNA ANULADA, NUNCA A DIVERGÊNCIA SOZINHA — e isso é deliberado. Num
  // bilhete perdido, "Coef inflado por anulação" e "Coef turbinado por boost" são
  // INDISTINGUÍVEIS: nos dois o `Coef` fica acima do produto e não há dinheiro para arbitrar.
  // Corrigir por divergência pura destruiria uma odd de boost legítima. Nesta casa não se
  // observou boost em 95 bilhetes; se aparecer, este gatilho já evita o falso positivo.
  //
  // A tolerância de 1% é folga de ponto flutuante, não de negócio: os 9 casos reais divergem
  // entre 47% e 311%, enquanto o produto em float erra na 7ª casa (o 16094935 dá 7,509859
  // contra 7,50986 declarado, e NÃO deve ser "corrigido").
  function _oddEstruturalX1(b) {
    const decl = (typeof b.odd === "number" && b.odd > 0) ? b.odd : null;
    const prod = (typeof b.oddProduto === "number" && b.oddProduto > 0) ? b.oddProduto : null;
    // Sistema sem `Coef` declarado (s391): o produto das pernas NÃO é a odd de um sistema.
    // Sem número da casa, a odd fica AUSENTE — zero ou produto seriam conta inventada.
    if (decl == null && b.tipoId === 2) return null;
    if (decl == null) return prod;
    if (prod == null || !b.temAnulada) return decl;
    return (Math.abs(decl - prod) / prod > 0.01) ? prod : decl;
  }

  // Odd efetiva. Em W é SEMPRE `Retorno ÷ Stake` (`MASTER_RESULTADO §2`) — o `Coef` declarado
  // explica o retorno ao centavo em 15 de 15, mas diverge na 5ª casa (4,14164 × 4,14166667) e
  // regra global não se negocia por casa. Em L, V e aberta vale a estrutural.
  function _oddX1(b) {
    if (b.status === 4 && !_anuladaX1(b) && typeof b.pagou === "number" &&
        typeof b.stake === "number" && b.stake > 0) {
      return b.pagou / b.stake;
    }
    return _oddEstruturalX1(b);
  }

  function _statusX1(b) {
    if (_anuladaX1(b)) return "Anulada → V";
    const s = _ST_X1[b.status];
    if (s === "aberta") return "Em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    if (s === "perdida") return "Perdeu → L";
    if (s === "ganha") return "Ganhou → W";
    return String(b.status) + " (a conferir — não liquidar automaticamente)";
  }

  // ⚠ A 1xBet MISTURA HOMÓGLIFOS CIRÍLICOS no próprio dicionário. Medido na amostra real:
  // `Handiсap 1 (-2.5) Sets` usa `с` (U+0441 CYRILLIC SMALL LETTER ES) no lugar do `c` latino,
  // e o mesmo acontece em `Superсopa - Alemanha` e no clube francês `АС Lorient` (as DUAS
  // letras cirílicas). São visualmente idênticos ao latino e são strings DIFERENTES: nenhum
  // mapa do `§9`, nenhum grep e nenhuma comparação de descrição casaria com eles, e o defeito
  // é invisível na tela. É a mesma família da grafia de casa (`Bet365` × `BET365`), só que
  // dentro do texto do mercado.
  //
  // A troca só acontece quando a string é PREDOMINANTEMENTE LATINA. Isso protege um nome
  // legitimamente cirílico (um clube russo escrito em russo) de ser mutilado: ali não há
  // letra latina para comparar, e o texto sobe verbatim — a mesma política de nunca
  // title-casear nome de casa.
  const _HOMOGLIFOS_X1 = {
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y",
    "х": "x", "і": "i", "ј": "j", "ѕ": "s",
    "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H",
    "О": "O", "Р": "P", "С": "C", "Т": "T", "У": "Y", "Х": "X",
    "І": "I", "Ј": "J", "Ѕ": "S",
  };
  function _latinX1(s) {
    const t = String(s || "");
    const cir = (t.match(/[Ѐ-ӿ]/g) || []).length;
    if (!cir) return t;
    const lat = (t.match(/[A-Za-z]/g) || []).length;
    if (lat <= cir) return t;                        // texto de fato cirílico → verbatim
    return t.replace(/[Ѐ-ӿ]/g, (c) => (_HOMOGLIFOS_X1[c] != null ? _HOMOGLIFOS_X1[c] : c));
  }

  // O esporte vem em pt-BR, mas SUJO: medido na amostra real, `"Badminton "` sai com espaço
  // no fim e `"Tenis de Mesa"` sem acento (enquanto o individual é `"Tênis"`, com). Normalizar
  // aqui é só limpar espaço e homóglifo — a tradução canônica é da `CASA_1XBET.md §9`, nunca
  // do código.
  const _espX1 = (s) => _latinX1(String(s || "").replace(/\s+/g, " ").trim());

  function formatTicket1X(b) {
    const L = [];
    L.push("[Código: " + b.ref + "]");
    // `_dhJB` é reusado de propósito: epoch em SEGUNDOS → America/Sao_Paulo, exatamente a
    // mesma conversão da Jonbet. Duplicar criaria duas verdades para o mesmo fuso.
    const dev = _dhJB(b.evento);
    // `UnixGameStartDate` == o MAIOR `StartDate` das pernas em 91 de 91 — a casa já entrega o
    // "evento mais recente", que é a convenção da coluna Data.
    if (dev) L.push("Data (evento): " + dev);
    const dcol = _dhJB(b.colocada);
    if (dcol) L.push("Colocada: " + dcol);
    L.push("Stake: " + _brl(b.stake));
    _linhaMoeda(L, b.moeda);
    _linhaCarimbo(L, b.colocada, b.moeda);

    const n = (b.sels || []).length;
    // SISTEMA (`BetTypeId` 2, s391 — SapphireBet): não é múltipla. O `Coef` dele não é o
    // produto das pernas, e a casa pode nem mandá-lo (o sistema perdido vem sem `Coef`).
    if (b.tipoId === 2) L.push("Tipo: Sistema (" + n + " seleções · " + String(b.tipoNome || "") + " · BetSystemType " + String(b.sistema) + ")");
    else if (n === 1) L.push("Tipo: Simples");
    else if (n > 1) L.push("Tipo: Múltipla (" + n + " seleções)");

    const odd = _oddX1(b);
    if (odd != null) {
      const porDinheiro = b.status === 4 && !_anuladaX1(b);
      L.push("Odd: " + _oddTxtKTO(odd) + (porDinheiro ? " (= Retorno ÷ Stake)" : ""));
    }
    else if (b.tipoId === 2) {
      // Ausência viaja como ausência (CLAUDE.md, "Zero não é ausência"): o bloco DIZ que a
      // casa não mandou a cotação, senão a IA preenche com o produto das pernas.
      L.push("Odd: (a casa não informa a cotação deste sistema — deixe a odd VAZIA; não use o produto das pernas nem zero)");
    }
    L.push("Status: " + _statusX1(b));
    // Status CRU da API — é ele que a CASA_1XBET.md traduz, e é o que permite reconhecer um
    // valor novo (cashout, meia-liquidação) em vez de chutá-lo.
    L.push("Status (API): BetStatus=" + String(b.status) +
           " · BetTypeName=" + String(b.tipoNome || "") +
           " · BetSystemType=" + String(b.sistema));

    // Retorno de bilhete ABERTO é POTENCIAL, nunca "retorno". Nesta casa os dois campos
    // NUNCA coexistem (`PossibleWinSum` só em aberta, `WinSum` só em resolvida — medido em
    // 10/15/66 sem interseção), então não há a vitória fantasma da VaideBet. Ainda assim o
    // rótulo é explícito: o guarda custa nada e a casa pode mudar.
    if (_abertaX1(b)) {
      if (typeof b.potencial === "number" && b.potencial > 0) {
        L.push("Retorno potencial: " + _dinJB(b, b.potencial) + " (POTENCIAL — a aposta não liquidou)");
      }
    } else if (typeof b.pagou === "number") {
      L.push("Retorno: " + _dinJB(b, b.pagou));
    }

    if (_anuladaX1(b)) {
      L.push("Obs. da casa: a API marca este bilhete como BetStatus=4 (ganho), mas o retorno " +
             "é IGUAL ao stake — é ANULAÇÃO/devolução, não vitória. Esta casa não tem código " +
             "próprio para anulada (MASTER_RESULTADO §5.1.2 → V).");
    }

    // Quando o `Coef` declarado foi descartado por estar velho, o bloco DIZ isso — a IA não
    // pode ficar em dúvida entre dois números, e o operador precisa poder conferir no card.
    const decl = (typeof b.odd === "number") ? b.odd : null;
    if (b.temAnulada && decl != null && odd != null && Math.abs(decl - odd) / (odd || 1) > 0.01) {
      L.push("Obs. da casa: o card mostra a cotação " + _oddTxtKTO(decl) + ", que é a de ANTES " +
             "da anulação de perna — a casa só a recalcula quando o bilhete ganha. A odd " +
             "estrutural real é " + _oddTxtKTO(odd) + " (produto das pernas, com a anulada valendo 1).");
    }

    if (n) {
      L.push("Seleções:");
      (b.sels || []).forEach((s, i) => {
        const partes = [];
        const jogo = _latinX1(s.jogo || [s.opp1, s.opp2].filter(Boolean).join(" x "));
        if (jogo) partes.push(jogo);
        if (s.mercado) partes.push(_latinX1(s.mercado));
        let ln = "  " + (i + 1) + ". " + partes.join(" // ");
        if (s.odd != null) ln += " @ " + _oddTxtKTO(s.odd);
        const meta = [];
        if (s.esporte) meta.push(_espX1(s.esporte));
        if (s.camp) meta.push(_latinX1(s.camp));
        if (s.aoVivo) meta.push("ao vivo");
        if (meta.length) ln += " [" + meta.join(" · ") + "]";
        if (s.anulada) {
          ln += " (PERNA ANULADA — devolvida, vale 1" +
                (s.razao ? ": " + s.razao : "") + ")";
        }
        if (s.placar) ln += " · placar " + s.placar;
        L.push(ln);
      });
    }
    return L.join("\n");
  }

  async function robo1XPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      // Ordem estável: mais recente primeiro, pela data do EVENTO (que é a coluna Data desta
      // casa), para o corte da janela de dias cair no lugar certo.
      const todos = Array.from(x1ById.values()).sort((a, b) => (b.evento || 0) - (a.evento || 0));
      for (const b of todos) {
        const cod = String(b.ref || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }   // último já extraído
        usados.add(cod);
        // A janela de dias corta só as RESOLVIDAS. Aberta nunca corta — senão uma resolvida
        // velha interromperia a varredura antes de chegar nelas.
        const dt = (b.evento || 0) * 1000;
        const passou = !_abertaX1(b) && dt && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicket1X(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    // Pede ao x1_inject o acumulado + arranca o replay (alarga a janela de ~5 dias para 12
    // meses e escala o `Count` até o lote alcançar o `BetsSummaryInfo.Count`).
    try { window.postMessage({ __sharpenupX1Req: true }, "*"); } catch (e) {}
    await sleep(400);
    processar();

    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !x1FimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (x1ById.size > ultTotal) { ultTotal = x1ById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;   // 15s parado, sem fim real → desiste
    }
    await sleep(400);
    processar();
    console.log("[SharpenUp] 1xBet: " + blocos.length + " bilhete(s) · x1ById=" + x1ById.size +
                " · hook=" + x1HookVivo + " · respostas=" + x1Respostas + " · fimReal=" + x1FimReal +
                " · total da casa=" + x1Total + (x1Erro ? " · " + x1Erro : ""));
    return blocos;
  }

  // ── Pitaco modo API (replay puro, gRPC-Web/protobuf) ─────────────────────────
  // De-para do status do BILHETE, medido **por contagem contra o filtro da tela** (recon s270),
  // não deduzido: `3` bateu com os 10 cards de "Ganhas" e `8` com o único de "Reembolsadas".
  // O canônico vive na `CASA_PITACO.md §5`; aqui é só a leitura. Enum fora deste mapa sobe cru
  // e NÃO é liquidado.
  const _ST_PTC = { 1: "aberta", 2: "aberta", 3: "ganha", 4: "perdida", 8: "anulada" };
  const _abertaPTC = (b) => _ST_PTC[b.status] === "aberta";

  // Odd EXATA = produto das odds das pernas. A odd do bilhete (`.1.3`) é ARREDONDADA a 2 casas
  // pela casa e **não explica o retorno**: no bilhete 80010000038606210 ela diz 3.67x, mas o
  // pagamento foi R$ 371,62 sobre R$ 101,00 (= 3,6795, que é o produto). Usar a exibida erraria
  // R$ 0,95 num bilhete só. O produto bateu com a odd total em 49 de 49 na amostra real.
  function _oddProdPTC(b) {
    const sels = b.sels || [];
    if (!sels.length) return null;
    let p = 1;
    for (const s of sels) {
      if (typeof s.odd !== "number" || !(s.odd > 0)) return null;
      p *= s.odd;
    }
    return p;
  }

  // Mesmo critério do `_conciliaKTO`/`_conciliaSTK`: se o produto das pernas explica o dinheiro
  // até o centavo, ele é a odd verdadeira (quem arredondou foi o pagamento). Se não explica —
  // boost, cashout, liquidação antecipada — o dinheiro manda, que é a regra global do W.
  // Nunca trunca: só escolhe a fonte.
  function _conciliaPTC(dinheiro, stake, prod) {
    if (prod != null && stake > 0 && Math.abs(dinheiro - prod * stake) <= 0.01) return prod;
    return dinheiro / stake;
  }

  // Ordem: ganha → retorno real; aberta/perdida → retorno POTENCIAL (o `.5.5` existe nas duas
  // e carrega a odd contratada); anulada → a odd VIGENTE (1.00x), com a original saindo numa
  // linha própria, porque nela o potencial ainda guarda a odd de antes da anulação (5,94) e
  // devolvê-la como "a odd" contradiria o card, que estampa 1.00x.
  function _oddPTC(b) {
    const st = b.stake, prod = _oddProdPTC(b);
    if (_ST_PTC[b.status] === "ganha" && st > 0 && typeof b.retorno === "number" && b.retorno > 0) {
      return _conciliaPTC(b.retorno, st, prod);
    }
    if (_ST_PTC[b.status] === "anulada") return b.oddExibida != null ? b.oddExibida : prod;
    if (st > 0 && typeof b.potencial === "number" && b.potencial > 0) return _conciliaPTC(b.potencial, st, prod);
    if (prod != null) return prod;
    return b.oddExibida;
  }

  // Leitura pelo ENUM, nunca pelo dinheiro: na anulada o retorno é o próprio stake (R$ 101,00
  // devolvidos), e uma heurística financeira leria isso como ganho de odd 1,00.
  function _resultadoPTC(b) {
    const k = _ST_PTC[b.status];
    if (k === "aberta") return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    if (k === "ganha") return "Ganho → W (retorno R$ " + _brl(b.retorno || 0) + ")";
    if (k === "perdida") return "Perdeu → L";
    if (k === "anulada") return "Anulada pela casa (stake devolvido; P/L zero) → V";
    return "status=" + String(b.status) + " (a conferir — não liquidar automaticamente)";
  }

  function _tipoPTC(b) {
    const sels = b.sels || [];
    if (sels.length >= 2) {
      const jogos = new Set(sels.map((s) => s.eventoId).filter(Boolean));
      if (jogos.size === 1) return "Bet Builder (mesmo jogo · " + sels.length + " seleções)";
      return "Múltipla (" + sels.length + " seleções)";
    }
    if (sels.length === 1) return "Simples";
    return "";
  }

  // Data do evento de UMA perna, em ms. A Pitaco entrega isso de três formas e a forma muda
  // com o estado do evento (medido: em bilhete FINALIZADO são 112 de 112 pernas na forma de
  // texto `"15/08"`, **sem ano**). Quando só há o texto, o ano vem da colocação — e a janela
  // de ±180 dias resolve a virada de ano (evento em janeiro, aposta em dezembro).
  function _msEventoPTC(s, colocadaMs) {
    if (typeof s.inicio === "number" && s.inicio > 0) return s.inicio * 1000;
    const m = /^(\d{2})\/(\d{2})$/.exec(String(s.dataTxt || "").trim());
    if (!m || !colocadaMs) return NaN;
    const ano = new Date(colocadaMs).getFullYear();
    let t = Date.parse(ano + "-" + m[2] + "-" + m[1] + "T12:00:00-03:00");
    if (isNaN(t)) return NaN;
    const DIA = 86400000;
    if (t - colocadaMs < -180 * DIA) t = Date.parse((ano + 1) + "-" + m[2] + "-" + m[1] + "T12:00:00-03:00");
    else if (t - colocadaMs > 180 * DIA) t = Date.parse((ano - 1) + "-" + m[2] + "-" + m[1] + "T12:00:00-03:00");
    return t;
  }

  // A coluna Data é a do EVENTO (regra da casa), e numa múltipla é o evento MAIS RECENTE —
  // mesmo critério de Tivo/VaideBet/Jonbet. Não é a colocação: elas divergem em 46 das 112
  // pernas resolvidas da amostra (41%).
  function _msEventoBilhetePTC(b) {
    const col = (typeof b.colocada === "number" && b.colocada > 0) ? b.colocada * 1000 : 0;
    let melhor = NaN;
    for (const s of (b.sels || [])) {
      const t = _msEventoPTC(s, col);
      if (!isNaN(t) && (isNaN(melhor) || t > melhor)) melhor = t;
    }
    return melhor;
  }

  // Só a data (a hora do evento sai por perna, em "Início:").
  function _dPTC(ms) {
    if (!ms || isNaN(ms)) return "";
    const p = new Intl.DateTimeFormat("pt-BR", {
      timeZone: "America/Sao_Paulo", day: "2-digit", month: "2-digit", year: "numeric",
    }).formatToParts(new Date(ms));
    const g = (t) => (p.find((x) => x.type === t) || {}).value || "";
    return g("day") + "/" + g("month") + "/" + g("year");
  }
  const _dhPTC = (unix) => (typeof unix === "number" && unix > 0) ? _dhKTO(new Date(unix * 1000).toISOString()) : "";

  function formatTicketPTC(b) {
    const L = [];
    L.push("[Código: " + b.ref + "]");
    // A Data que vai para o TSV é a do EVENTO. A de colocação vai junto, rotulada, porque a
    // casa não dá o ano do evento e é dela que o ano foi derivado.
    const dEv = _dPTC(_msEventoBilhetePTC(b));
    if (dEv) L.push("Data (evento): " + dEv);
    const dh = _dhPTC(b.colocada);
    if (dh) L.push("Data (colocação): " + dh);
    L.push("Stake: " + _brl(b.stake));
    L.push("Status: " + _resultadoPTC(b));
    // Status CRU da API — é ele que a CASA_PITACO.md traduz. Sem isso, um enum novo (cashout
    // executado, meio-ganho, recusado) viraria chute a partir do dinheiro.
    L.push("Status (API): status=" + String(b.status));
    const odd = _oddPTC(b);
    if (odd != null) L.push("Odd: " + _oddTxtKTO(odd));
    const tipo = _tipoPTC(b);
    if (tipo) L.push("Tipo: " + tipo);
    if (b.tipo) L.push("Rótulo da casa: " + b.tipo);

    // A odd riscada do card. Aparece quando uma perna foi anulada (o resto do bilhete segue
    // valendo) ou quando a casa mudou a odd — os dois casos existem na amostra.
    if (b.oddOriginal != null && b.oddExibida != null && b.oddOriginal !== b.oddExibida) {
      L.push("Odd original (riscada pela casa): " + _oddTxtKTO(b.oddOriginal) +
             " → vigente " + _oddTxtKTO(b.oddExibida));
    }
    // Retorno de bilhete ABERTO é POTENCIAL, nunca "retorno" — e nesta casa o campo de retorno
    // realizado vem IGUAL ao potencial enquanto a aposta corre (a vitória fantasma da VaideBet).
    if (_abertaPTC(b) && typeof b.potencial === "number" && b.potencial > 0) {
      L.push("Retorno potencial: R$ " + _brl(b.potencial));
    }
    if (_ST_PTC[b.status] === "anulada") {
      L.push("Obs. da casa: aposta anulada/reembolsada — o retorno é o próprio stake devolvido " +
             "(R$ " + _brl(b.retorno || 0) + "). Não é ganho: P/L zero.");
    }
    if (typeof b.cashout === "number" && b.cashout > 0) {
      L.push("Cashout disponível (não executado): R$ " + _brl(b.cashout));
    }

    L.push("Seleções:");
    for (const s of (b.sels || [])) {
      const bits = [];
      if (s.mercado) bits.push(s.mercado + ":");
      bits.push(s.label || "");
      if (s.status != null) bits.push("[sel_status=" + String(s.status) + "]");
      L.push("- " + bits.join(" ").trim());
      const ctx2 = [];
      if (s.casa || s.fora) ctx2.push("Jogo: " + s.casa + " x " + s.fora);
      // Não existe campo de ESPORTE no payload desta casa (medido: nenhuma ocorrência de
      // futebol/tênis/basquete no payload inteiro). O esporte sai do confronto e do mercado,
      // como no modo cego — por isso o jogo é sempre emitido.
      const tEv = _msEventoPTC(s, (b.colocada || 0) * 1000);
      if (s.inicio) ctx2.push("Início: " + _dhPTC(s.inicio));
      else if (!isNaN(tEv)) ctx2.push("Data do evento (casa): " + String(s.dataTxt || "") + " → " + _dPTC(tEv));
      if (s.periodo) ctx2.push("AO VIVO (" + s.periodo + ")");
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (s.odd != null) L.push("    Odd da perna: " + _oddTxtKTO(s.odd) +
        (s.oddOriginal != null && s.oddOriginal !== s.odd ? " (original " + _oddTxtKTO(s.oddOriginal) + ")" : ""));
    }
    return L.join("\n");
  }

  async function roboPTCPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      // Ordem estável: mais recente primeiro (pela colocação, que é o único carimbo com hora),
      // para o corte da janela de dias cair no lugar certo.
      const todos = Array.from(ptcById.values()).sort((a, b) => (b.colocada || 0) - (a.colocada || 0));
      for (const b of todos) {
        const cod = String(b.ref || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }   // último já extraído
        usados.add(cod);
        // Janela de dias corta só as RESOLVIDAS. Aberta nunca corta — senão uma resolvida velha
        // interromperia antes delas. O corte usa a COLOCAÇÃO de propósito: é o carimbo que
        // existe em todo bilhete (a data do evento pode vir sem ano).
        const dt = (b.colocada || 0) * 1000;
        const passou = !_abertaPTC(b) && dt > 0 && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketPTC(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }   // passou da janela → para
      }
    };

    // Pede ao pt_inject o acumulado + arranca o replay (as duas abas, lista inteira por aba).
    try { window.postMessage({ __sharpenupPTCReq: true }, "*"); } catch (e) {}
    await sleep(400);
    processar();

    // Espera o replay terminar (ptcFimReal), consumindo o que for chegando. Não para no 1º
    // obstáculo: só desiste por teto depois de muitos segundos sem crescer.
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !ptcFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (ptcById.size > ultTotal) { ultTotal = ptcById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;   // 15s parado, sem fim real → desiste
    }
    await sleep(400);
    processar();   // consome o que chegou por último
    console.log("[SharpenUp] Pitaco: " + blocos.length + " bilhete(s) · ptcById=" + ptcById.size +
                " · hook=" + ptcHookVivo + " · respostas=" + ptcRespostas + " · fimReal=" + ptcFimReal +
                (ptcErro ? " · erro=" + ptcErro : ""));
    return blocos;
  }

  // ── Jonbet modo API (passivo + replay paginado por `skip`) ────────────────────
  // Formata 1 bilhete lido de `my_bets/list` (BetBy/sptpub) no bloco de texto que a IA lê.
  //
  // Mapeamentos VALIDADOS cruzando o JSON com o card renderizado (recon s248, 10 bilhetes):
  //   • dinheiro e odds em STRING com PONTO decimal, em reais ("333.16", "1.87") — o inject
  //     já converteu para número. NUNCA usar o parser de dinheiro BR aqui.
  //   • stake é `sum`, não `stake`.
  //   • `timestamp` é epoch em SEGUNDOS (float), não em ms — `×1000` antes de virar Date, e
  //     formatado em America/Sao_Paulo como todas as outras casas.
  //   • `potential_win` de bilhete ABERTO é retorno POTENCIAL → aqui vira "Retorno potencial:",
  //     nunca ganho (a lição da VaideBet, cujo `totalWin` de aberta virava vitória fantasma).
  //
  // ⚠ A ARMADILHA DA CASA: `total_k` vem 0 em TODA perdida (6 de 6 na base real), com `k`
  // guardando a odd que o card mostra. `_oddDeclJB` é quem resolve — é literalmente a regra do
  // app da própria casa (`0 === parseFloat(total_k) ? k : total_k`). Ler `total_k` cru grava
  // odd zero em 100% das perdas, exatamente como o `betOdds` da KTO fazia.

  const _abertaJB = (b) => !b.status || b.status === "open";

  // epoch em SEGUNDOS → horário de Brasília, com hora (a Jonbet tem vários bilhetes no mesmo
  // dia que só a hora separa). Confere com o card até o minuto; os segundos o card não mostra.
  function _dhJB(ts) {
    const d = (ts != null && isFinite(ts)) ? new Date(ts * 1000) : null;
    if (!d || isNaN(d)) return "";
    const p = new Intl.DateTimeFormat("pt-BR", {
      timeZone: "America/Sao_Paulo", day: "2-digit", month: "2-digit", year: "numeric",
      hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
    }).formatToParts(d);
    const g = (t) => (p.find((x) => x.type === t) || {}).value || "";
    return g("day") + "/" + g("month") + "/" + g("year") + " " + g("hour") + ":" + g("minute") + ":" + g("second");
  }

  // Odd DECLARADA pela casa (a exibida no card). `oddTotal` é a do bilhete inteiro, mas zera
  // na perdida — aí a verdadeira está em `oddBilhete`. NUNCA usar `oddTotal` sozinha.
  //
  // ⚠ TERCEIRO DEGRAU (Blaze, s336): os DOIS campos do topo podem vir zerados ao mesmo
  // tempo — 4 das 86 perdidas da conta do recon. Aí a odd existe apenas dentro da seleção,
  // e **o card deixa a linha "Total de odds" VAZIA**: a casa também não tem o número e não
  // escreve zero nenhum. Parar no `oddBilhete` gravaria `0` numa coluna Odd, que é a família
  // do "zero não é ausência" (CLAUDE.md) — passa em toda checagem de forma porque tem cara
  // de conta feita, e num bilhete GANHO faria `stake × (0 − 1)` virar −1u.
  //
  // O degrau só pode disparar com os dois zerados, e é isso que o separa do `refund`/
  // `canceled`: lá a casa achata `k`/`total_k` para **1** e o card estampa 1 — o produto das
  // seleções (2,5 · 1,5 na fixture da Blaze) seria invenção nossa por cima da tela.
  //
  // Sem odd em NENHUM lugar, devolve `null` — nunca 0. Ausência viaja como ausência.
  function _oddDeclJB(b) {
    if (b.oddTotal != null && b.oddTotal !== 0) return b.oddTotal;
    if (b.oddBilhete != null && b.oddBilhete !== 0) return b.oddBilhete;
    return _oddPorSelecoesJB(b);
  }

  // Odd do bilhete reconstruída pelas pernas: produto das odds das seleções. Só vale se
  // TODAS trouxerem odd > 0 — uma perna sem número tornaria o produto uma conta parcial,
  // que não é derivável de lugar nenhum (é a mesma regra da odd de conjunto do bet builder).
  function _oddPorSelecoesJB(b) {
    const sels = b.sels || [];
    if (!sels.length) return null;
    let p = 1;
    for (const s of sels) {
      if (s.odd == null || !isFinite(s.odd) || s.odd <= 0) return null;
      p *= s.odd;
    }
    return p;
  }

  // Retorno EFETIVO do bilhete resolvido. A ordem é a do próprio app da casa:
  // imposto aplicado (`taxes.final_payout`) → liquidado (`result_sum`). Hoje a Jonbet não
  // aplica imposto (`payout_tax: 0` e `taxes` ausente); se um dia vier, o líquido manda —
  // é o valor que o jogador de fato recebe, e é o que o card estampa.
  function _retornoJB(b) {
    if (b.payoutFinal != null) return b.payoutFinal;
    if (b.retorno != null) return b.retorno;
    return null;
  }

  // Concilia odd × dinheiro, igual à KTO: a odd declarada vence SE explicar o retorno até o
  // centavo (quem arredondou foi o dinheiro); senão o dinheiro manda — é lá que boost e
  // cashout aparecem inteiros. Nunca trunca nada, só escolhe a fonte exata.
  function _conciliaJB(retorno, stake, declarada) {
    if (declarada != null && stake > 0 && Math.abs(retorno - declarada * stake) <= 0.01) return declarada;
    return retorno / stake;
  }

  function _oddJB(b) {
    const st = b.stake, decl = _oddDeclJB(b), pay = _retornoJB(b);
    // Ganho (inclui cashout, cuja odd é `cashout ÷ stake` por regra do MASTER_RESULTADO §5.6).
    if (st > 0 && pay != null && pay > 0 && Math.abs(pay - st) >= 0.005) return _conciliaJB(pay, st, decl);
    // Aberta: a odd sai do retorno potencial, mais preciso que a declarada quando ela arredonda.
    if (_abertaJB(b) && st > 0 && b.potencial > 0) return _conciliaJB(b.potencial, st, decl);
    return decl;   // perdida / devolvida — a odd não move o P/L, vale a exibida
  }

  // Leitura derivada do DINHEIRO (objetiva). O status CRU sobe junto, sempre: é ele que a
  // CASA_JONBET.md traduz. Ponto fino: retorno zero só vira "L" quando o status cru CONCORDA
  // (`lost`). Um enum novo — `canceled`, `refund`, `rejected`, `useless` — que devolva zero
  // jamais pode virar derrota por chute; vai para conferência.
  // Dinheiro rotulado na moeda que a CASA informou no bilhete (s391). Real (`R$`, `BRL` ou
  // vazio) sai EXATAMENTE como sempre ("R$ 126,00") — é o que mantém o texto da Jonbet, da
  // Betboom e da Blaze byte a byte igual e o hash do `bloco_visto` intacto. Outra moeda sai
  // com o código depois do número ("126,00 $"), como o card da Bet Panda estampa: "R$" numa
  // conta em dólar seria rótulo errado na frente da IA. Quem converte é o servidor.
  function _dinJB(b, v) {
    const m = _moedaNaoReal(b && b.moeda);
    return m ? _brl(v) + " " + m : "R$ " + _brl(v);
  }

  function _resultadoJB(b) {
    if (_abertaJB(b)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    const st = b.stake, pay = _retornoJB(b);
    if (pay == null) return "status \"" + b.status + "\" sem valor de retorno (a conferir — não liquidar automaticamente)";
    if (pay === 0) {
      return b.status === "lost" ? "Perdeu → L"
        : "retorno zero com status \"" + b.status + "\" (a conferir — não liquidar automaticamente)";
    }
    if (Math.abs(pay - st) < 0.005) return "Devolvida/void (retorno = stake) → V";
    if (pay > st) return "Ganho → W (retorno " + _dinJB(b, pay) + ")";
    return "Retorno parcial (" + _dinJB(b, pay) + " · conferir HW/HL ou cashout)";
  }

  function _tipoJB(b) {
    const sels = b.sels || [], n = sels.length;
    if (b.combinacoes > 0) return "Sistema (" + b.combinacoes + " combinação(ões) · " + n + " seleções)";
    if (b.betBuilder || sels.some((s) => s.betBuilder)) return "Bet Builder (mesmo jogo · " + n + " seleções)";
    if (n >= 2) return "Múltipla (" + n + " seleções)";
    if (n === 1) return "Simples";
    return "";
  }

  // Data do EVENTO mais recente entre as pernas — é a que vai para a coluna Data do TSV
  // (`MASTER_OUTPUT §4`: "em apostas múltiplas: usar a data da perna mais recente") e é a que
  // o card estampa no topo do bloco ("Hoje, 01:05"). NÃO é a colocação: na base real 7 dos 10
  // bilhetes foram colocados num dia para jogo do dia seguinte (05/08 18:00 → 06/08 01:05).
  // Emitir só a colocação gravaria a maioria dos bilhetes no dia errado — foi o defeito que a
  // VaideBet levou para produção na s210.
  function _dataEventoJB(b) {
    let max = null;
    for (const s of (b.sels || [])) {
      if (s.inicio != null && isFinite(s.inicio) && (max == null || s.inicio > max)) max = s.inicio;
    }
    return max;
  }

  function formatTicketJB(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");
    const dev = _dhJB(_dataEventoJB(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dh = _dhJB(b.ts);
    if (dh) L.push("Data (colocação): " + dh);
    L.push("Stake: " + _brl(b.stake));
    _linhaMoeda(L, b.moeda);
    _linhaCarimbo(L, b.ts, b.moeda);
    L.push("Status: " + _resultadoJB(b));
    L.push("Status (API): " + (b.status || "(vazio)"));
    const odd = _oddJB(b);
    if (odd != null) L.push("Odd: " + _odd(odd));
    const tipo = _tipoJB(b);
    if (tipo) L.push("Tipo: " + tipo + (b.tipo && b.tipo !== "1/1" ? " · combinação da casa: " + b.tipo : ""));
    if (_abertaJB(b) && b.potencial > 0) L.push("Retorno potencial: " + _dinJB(b, b.potencial));
    // Cashout só aparece quando FOI EXECUTADO. Numa aberta, `cashout_amount` é a oferta de
    // venda antecipada — mostrar isso ao lado do bilhete seria pedir uma vitória fantasma.
    if (!_abertaJB(b) && b.cashout != null && b.cashout > 0) {
      L.push("Cashout executado: " + _dinJB(b, b.cashoutLiq != null ? b.cashoutLiq : b.cashout) +
             (b.imposto ? " (imposto retido " + _dinJB(b, b.imposto) + ")" : ""));
    }
    if (b.freebet) L.push("Freebet: " + (typeof b.freebet === "string" ? b.freebet : "sim") + " (conferir regra de stake devolvida)");
    if (b.bonus) L.push("Bônus aplicado: " + (typeof b.bonus === "object" ? JSON.stringify(b.bonus) : String(b.bonus)));

    L.push("Seleções:");
    const sels = b.sels || [];
    const mesmoJogo = sels.length > 1 && sels.every((s) => s.jogo && s.jogo === sels[0].jogo);
    if (mesmoJogo) L.push("- " + sels[0].jogo + " (Bet Builder — mesmo jogo, " + sels.length + " seleções)");
    for (const s of sels) {
      const bits = [];
      if (s.mercado) bits.push(s.mercado + ":");
      bits.push(s.label || "");
      if (s.linha) bits.push("(" + s.linha + ")");
      if (s.status) bits.push("[" + s.status + "]");
      L.push((mesmoJogo ? "  · " : "- ") + bits.join(" ").trim());
      const ctx2 = [];
      if (s.jogo && !mesmoJogo) ctx2.push("Jogo: " + s.jogo);
      if (s.esporte) ctx2.push("Esporte: " + s.esporte);
      if (s.ligas && s.ligas.length) ctx2.push("Liga: " + s.ligas.join(" / "));
      if (s.aoVivo) ctx2.push("AO VIVO");
      if (s.inicio) ctx2.push("Início: " + _dhJB(s.inicio));
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (s.odd != null && sels.length > 1) L.push("    Odd da seleção: " + _odd(s.odd));
    }
    return L.join("\n");
  }

  async function roboJBPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      // Ordem estável: mais recente primeiro (é a ordem que a própria API devolve, decrescente
      // por data), para o corte da janela de dias cair no lugar certo.
      const todos = Array.from(jbById.values()).sort((a, b) => (b.ts || 0) - (a.ts || 0));
      for (const b of todos) {
        const cod = String(b.id || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }   // último já extraído
        usados.add(cod);
        // Janela de dias corta só as RESOLVIDAS (pela data de colocação, a que o card mostra).
        // Aberta nunca corta — senão uma resolvida velha interromperia antes delas.
        const dt = (b.ts != null && isFinite(b.ts)) ? b.ts * 1000 : NaN;
        const passou = !_abertaJB(b) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketJB(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }   // passou da janela → para
      }
    };

    // Pede ao jb_inject o acumulado + arranca o replay (repagina por `skip` até `count`).
    try { window.postMessage({ __sharpenupJBReq: true }, "*"); } catch (e) {}
    await sleep(400);
    processar();

    // Espera o replay terminar (jbFimReal), consumindo o que for chegando. Não para no 1º
    // obstáculo: só desiste por teto depois de muitos segundos sem crescer.
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !jbFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (jbById.size > ultTotal) { ultTotal = jbById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;   // 15s parado, sem fim real → desiste
    }
    await sleep(400);
    processar();   // consome o que chegou por último
    console.log("[SharpenUp] BetBy (Jonbet/Betboom/Blaze/Betpanda/Betfury/Duel/Betcoin/Roobet):" + blocos.length + " bilhete(s) · jbById=" + jbById.size +
                " · hook=" + jbHookVivo + " · respostas=" + jbRespostas + " · fimReal=" + jbFimReal);
    return blocos;
  }

  // ── Dexsport (plataforma própria, s391) ───────────────────────────────────────
  // Formata 1 bilhete do histórico do SDK (`/api/sportsbook/history/tickets`, normalizado pelo
  // dx_inject) no bloco que a IA lê. Mapeamentos VALIDADOS contra o card (recon de 03/10/2026):
  //   • dinheiro e odd em NÚMERO, na moeda da casa (`usdt`); o rótulo vem do `_dinJB`.
  //   • `coefficient` é a odd da COLOCAÇÃO e `payoutCoefficient` a LIQUIDADA. Com perna anulada
  //     elas divergem (12,56 × 3,75 no `b4836669`, card 3.75 / +93.75): no W manda o dinheiro.
  //   • `payout` vem 0 na perdida E na aberta; quem separa as duas é `status`/`result`.
  //   • `placedAt` em epoch (o card mostra São Paulo); `eventDate` em ISO UTC, que o inject já
  //     transformou em epoch — aqui sai em São Paulo pelo `_dhJB`, a régua da BetBy.
  // O que NÃO se decide aqui: enum desconhecido sobe cru, "a conferir". O de-para vive na
  // CASA_DEXSPORT.md.
  const _abertaDX = (b) => b.status !== 3;
  const _PERNA_DX = { 0: "não decidida", 1: "ganha", 2: "perdida", 6: "anulada" };

  function _dataEventoDX(b) {
    let max = null;
    for (const s of (b.sels || [])) {
      if (s.inicio != null && isFinite(s.inicio) && (max == null || s.inicio > max)) max = s.inicio;
    }
    return max;
  }

  // Odd: W → retorno ÷ stake, conciliado com a LIQUIDADA (`oddPaga`); aberta → potencial ÷
  // stake conciliado com a da colocação; perdida → a da colocação, que é a do card.
  function _oddDX(b) {
    const st = b.stake, pay = b.retorno;
    if (!_abertaDX(b) && st > 0 && pay > 0 && Math.abs(pay - st) >= 0.005) {
      return _conciliaJB(pay, st, b.oddPaga > 0 ? b.oddPaga : b.odd);
    }
    if (_abertaDX(b) && st > 0 && b.potencial > 0) return _conciliaJB(b.potencial, st, b.odd);
    return b.odd > 0 ? b.odd : null;
  }

  // Leitura pelo DINHEIRO + o enum cru. Retorno zero só vira L com `result` 2 (a aberta também
  // vem com `payout` 0); ganho só com `result` 1.
  function _resultadoDX(b) {
    const cru = "status " + b.status + " · result " + b.resultado;
    if (b.status === 2 && b.resultado === 0) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    if (b.status !== 3) return cru + " (a conferir — não liquidar automaticamente)";
    const st = b.stake, pay = b.retorno;
    if (pay == null) return cru + " sem valor de retorno (a conferir — não liquidar automaticamente)";
    if (pay === 0) {
      return b.resultado === 2 ? "Perdeu → L" : "retorno zero com " + cru + " (a conferir — não liquidar automaticamente)";
    }
    if (Math.abs(pay - st) < 0.005) return "Devolvida/void (retorno = stake) → V";
    if (pay > st && b.resultado === 1) return "Ganhou → W (retorno " + _dinJB(b, pay) + ")";
    return "Retorno " + _dinJB(b, pay) + " com " + cru + " (a conferir — HW/HL ou cashout; não liquidar automaticamente)";
  }

  function _tipoDX(b) {
    const sels = b.sels || [], n = sels.length;
    if (sels.some((s) => s.betBuilder)) return "Bet Builder (mesmo jogo · " + n + " seleções)";
    if (n >= 2) return "Múltipla (" + n + " seleções)";
    if (n === 1) return "Simples";
    return "";
  }

  function formatTicketDX(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");
    const dev = _dhJB(_dataEventoDX(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dh = _dhJB(b.ts);
    if (dh) L.push("Data (colocação): " + dh);
    L.push("Stake: " + _brl(b.stake));
    _linhaMoeda(L, b.moeda);
    _linhaCarimbo(L, b.ts, b.moeda);
    L.push("Status: " + _resultadoDX(b));
    L.push("Status (API): result " + b.resultado + " · status " + b.status + " · settlementStatus " + b.liquidacao);
    const odd = _oddDX(b);
    if (odd != null) L.push("Odd: " + _odd(odd));
    const tipo = _tipoDX(b);
    if (tipo) L.push("Tipo: " + tipo);
    if (_abertaDX(b) && b.potencial > 0) L.push("Retorno potencial: " + _dinJB(b, b.potencial));
    if (b.boost != null && b.boost !== 1) L.push("Boost: ×" + _odd(b.boost) + " (conferir regra da odd)");
    if (b.bonus) L.push("Bônus: tipo " + b.bonus + " (conferir regra de stake)");
    L.push("Seleções:");
    const sels = b.sels || [];
    for (const s of sels) {
      const bits = [];
      if (s.mercado) bits.push(s.mercado + ":");
      bits.push(s.label || "");
      const st = _PERNA_DX[s.status];
      bits.push("[perna " + (st || "status " + s.status) + (s.status === 6 ? " — odd paga 1" : "") + "]");
      L.push("- " + bits.join(" ").trim());
      const ctx2 = [];
      if (s.jogo) ctx2.push("Jogo: " + s.jogo);
      if (s.esporte) ctx2.push("Esporte: " + s.esporte);
      if (s.inicio) ctx2.push("Início: " + _dhJB(s.inicio));
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (s.odd != null && sels.length > 1) L.push("    Odd da seleção: " + _odd(s.odd));
    }
    return L.join("\n");
  }

  async function roboDXPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      const todos = Array.from(dxById.values()).sort((a, b) => (b.ts || 0) - (a.ts || 0));
      for (const b of todos) {
        const cod = String(b.id || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }
        usados.add(cod);
        // Janela de dias corta só as CONCLUÍDAS (pela colocação); aberta nunca corta.
        const dt = (b.ts != null && isFinite(b.ts)) ? b.ts * 1000 : NaN;
        const passou = !_abertaDX(b) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketDX(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    // Rodada nova começa do zero (s393). Sem isto, `dxFimReal` ficava `true` desde a 1ª rodada
    // na aba e a 2ª devolvia o mapa velho sem esperar a casa: aposta já liquidada subia como
    // "em aberto". O inject zera o lado dele no mesmo pedido (`dx_inject.js`).
    dxById.clear();
    dxFimReal = false;
    try { window.postMessage({ __sharpenupDXReq: true }, "*"); } catch (e) {}
    await sleep(400);
    processar();

    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !dxFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (dxById.size > ultTotal) { ultTotal = dxById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;
    }
    await sleep(400);
    processar();
    console.log("[SharpenUp] Dexsport: " + blocos.length + " bilhete(s) · dxById=" + dxById.size +
                " · hook=" + dxHookVivo + " · respostas=" + dxRespostas + " · fimReal=" + dxFimReal);
    return blocos;
  }

  // ── CopaWin (plataforma própria, `wncopa.com` — s451) ──────────────────────────
  // Formata 1 bilhete de `GET /api/bet/my-bets` (normalizado pelo cw_inject) no bloco que a IA
  // lê. Leituras VALIDADAS contra o card (recon de 12/11/2026, 15 liquidados):
  //   • dinheiro em REAL (a casa só opera em R$ e a API não manda moeda).
  //   • `actual_return` é o dinheiro que voltou; `potential_return` é o que o CARD estampa como
  //     "RETORNO" até na PERDIDA (Náutico 660703: card R$ 2.247,00, voltou 0). Nunca decidir
  //     pelo potencial.
  //   • `total_odds` vem cheio em todo status (sem a armadilha da KTO).
  //   • `created_at` em Brasília (o card mostra igual); o evento em UTC, que o inject já fez
  //     epoch — aqui sai em São Paulo pelo `_dhJB`.
  //   • ODD TURBINADA: 4 seleções de 4 jogos vendidas como `single` de UM item
  //     (`market_key: "combined"`), sem odd por seleção, com `leg_statuses` por seleção.
  // O que NÃO se decide aqui: status desconhecido sobe cru, "a conferir". O de-para vive na
  // CASA_COPAWIN.md. `player_note`/`live_description` (recado interno da casa) nunca entram.
  const _abertaCW = (b) => b.status === "pending" || b.status === "active";
  const _PERNA_CW = { won: "ganha", lost: "perdida", void: "anulada", pending: "em aberto", active: "em aberto" };
  const _comboCW = (s) => s && s.mercadoKey === "combined" && Array.isArray(s.pernasCombo) && s.pernasCombo.length > 0;

  // Evento mais recente: no combo, `last_event_at` é o último jogo do pacote.
  function _dataEventoCW(b) {
    let max = null;
    for (const s of (b.sels || [])) {
      for (const t of [s.inicio, s.ultimo]) {
        if (t != null && isFinite(t) && (max == null || t > max)) max = t;
      }
    }
    return max;
  }

  // Cashout PROVADO (s454, 3 reais do Feca em 13/11/2026): status `cashout` + `cashout_used` +
  // `actual_return` = `cashout_value`. Faltando qualquer uma das três, não é prova.
  const _cashoutCW = (b) => b.status === "cashout" && !!(b.cashout && b.cashout.usado) &&
    b.stake > 0 && b.retorno != null && b.cashout.valor != null && Math.abs(b.retorno - b.cashout.valor) < 0.005;

  // Meia vitória/derrota (s453, Jonathan, 7 reais de 14/11/2026): a casa não tem status próprio e
  // devolve `won` até na meia derrota (a perna vem `lost`, o bilhete `won`). Só se decide com as
  // DUAS provas: simples cuja seleção tem linha asiática PARTIDA (.25/.75: "Alcorcon (-1.25)",
  // "Menos 2.75") e retorno que fecha a fórmula no centavo (`calcular_pl` ao contrário, CLAUDE.md):
  // HW = stake ÷ 2 × odd + stake ÷ 2 (só com `won`); HL = stake ÷ 2. Sem linha partida, metade da
  // stake pode ser cashout de metade, e continua a conferir. A odd é a da casa (é ela que a fórmula usa).
  const _LINHA_PARTIDA_CW = /(?:^|[\s(])([+-]?\d+\.(?:25|75))(?=$|[\s)])/;
  function _meiaCW(b) {
    const sels = b.sels || [];
    if (sels.length !== 1 || _comboCW(sels[0]) || !(b.stake > 0) || b.retorno == null || !(b.odd > 1)) return null;
    const m = _LINHA_PARTIDA_CW.exec(sels[0].label || "");
    if (!m) return null;
    const st = b.stake, pay = b.retorno;
    if (b.status === "won" && Math.abs(pay - (st / 2 * b.odd + st / 2)) <= 0.01) return { r: "HW", linha: m[1] };
    if ((b.status === "won" || b.status === "lost") && Math.abs(pay - st / 2) <= 0.01) return { r: "HL", linha: m[1] };
    return null;
  }

  // Odd: W → retorno ÷ stake conciliado com a da casa; cashout ≠ stake → retorno ÷ stake
  // (MASTER_RESULTADO §5.6); meia vitória/derrota → a da casa; o resto → a da casa.
  function _oddCW(b) {
    const st = b.stake, pay = b.retorno;
    if (_cashoutCW(b) && Math.abs(pay - st) >= 0.005) return Math.round((pay / st) * 1e8) / 1e8;
    if (_meiaCW(b)) return b.odd;
    if (b.status === "won" && st > 0 && pay > 0 && Math.abs(pay - st) >= 0.005) return _conciliaJB(pay, st, b.odd);
    return b.odd > 0 ? b.odd : null;
  }

  // Leitura pelo DINHEIRO + o status cru. Retorno zero só é derrota com `lost`; ganho só com
  // `won` E retorno = stake × odd no centavo (meia vitória e boost não fecham e sobem a conferir:
  // não há amostra). Cashout só com as três provas do `_cashoutCW`; a perna fica com o `result`
  // que a casa der depois (`pending`, `won`), e quem manda é o dinheiro.
  function _resultadoCW(b) {
    const cru = "status \"" + b.status + "\"";
    if (_abertaCW(b)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    const st = b.stake, pay = b.retorno;
    if (_cashoutCW(b)) {
      if (Math.abs(pay - st) < 0.005) return "Cashout = stake (R$ " + _brl(st) + ") → V";
      return "Cashout de R$ " + _brl(pay) + " → W (odd = cashout ÷ stake = " + _odd(Math.round((pay / st) * 1e8) / 1e8) + ")";
    }
    if (b.status === "cashout" || (b.cashout && b.cashout.usado)) return "Cash Out com retorno " + (pay == null ? "ausente" : "R$ " + _brl(pay)) + " sem as três provas (status cashout, cashout_used, retorno = cashout_value); a conferir — não liquidar automaticamente";
    if (pay == null || !(st > 0)) return cru + " sem stake ou retorno (a conferir — não liquidar automaticamente)";
    const meia = _meiaCW(b);
    if (meia && meia.r === "HW") return "Meia vitória → HW (retorno R$ " + _brl(pay) + " = stake ÷ 2 × odd + stake ÷ 2; linha asiática partida " + meia.linha + ")";
    if (meia) return "Meia derrota → HL (retorno R$ " + _brl(pay) + " = stake ÷ 2; linha asiática partida " + meia.linha + ")";
    if (pay === 0) return b.status === "lost" ? "Perdeu → L" : "retorno zero com " + cru + " (a conferir — não liquidar automaticamente)";
    if (Math.abs(pay - st) < 0.005) {
      return b.status === "void" ? "Devolvida/void (retorno = stake) → V"
        : "retorno = stake com " + cru + " (a conferir — não liquidar automaticamente)";
    }
    if (b.status === "won" && b.odd > 0 && Math.abs(pay - st * b.odd) <= 0.01) return "Ganhou → W (retorno R$ " + _brl(pay) + ")";
    // s453 (CopaWin do Gabriel, 14/11/2026): `won` que não fechava no centavo ficava "a conferir"
    // e a IA o gravava ABERTO. Dois casos reais, ambos ganhos pelo dinheiro:
    //   • 713707: `total_odds` vem com 2 casas (10.74) e a odd é 10,742; 300 × 10,74 = 3.222,00
    //     e voltaram 3.222,60. Cabe no arredondamento: stake × 0,005 (meia unidade da 2ª casa).
    //     A meia vitória erra por metade do LUCRO, muito além disso, e continua a conferir.
    //   • 713692: múltipla com perna anulada (`has_void_leg`); a odd cai de 16,98 para 8,71 e
    //     voltaram 2.613,00. Múltipla não tem meia vitória no bilhete: perna anulada ou meia
    //     mexe na ODD, e quem prova é o dinheiro (W @ retorno ÷ stake, como o cashout §5.6).
    if (b.status === "won" && pay > st) {
      if (b.odd > 0 && Math.abs(pay - st * b.odd) <= st * 0.005 + 0.01) {
        return "Ganhou → W (retorno R$ " + _brl(pay) + "; a odd da casa vem com 2 casas, odd = retorno ÷ stake)";
      }
      if (b.tipo === "multiple" && (b.sels || []).length >= 2) {
        return "Ganhou → W (retorno R$ " + _brl(pay) + "; múltipla" + (b.pernaAnulada ? " com perna anulada" : "") +
          ", odd = retorno ÷ stake)";
      }
    }
    return "Retorno R$ " + _brl(pay) + " com " + cru + " (não fecha stake × odd: HW/HL, boost ou cashout; a conferir — não liquidar automaticamente)";
  }

  function _tipoCW(b) {
    const sels = b.sels || [], n = sels.length;
    if (n === 1 && _comboCW(sels[0])) {
      return "Odd Turbinada (combo da casa · " + sels[0].pernasCombo.length + " seleções · odd do conjunto, sem odd por seleção)";
    }
    if (b.tipo === "multiple" || n >= 2) return "Múltipla (" + n + " seleções)";
    if (n === 1) return "Simples";
    return b.tipo ? "tipo \"" + b.tipo + "\"" : "";
  }

  function formatTicketCW(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");
    const dev = _dhJB(_dataEventoCW(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dh = _dhJB(b.ts);
    if (dh) L.push("Data (colocação): " + dh);
    L.push("Stake: " + _brl(b.stake));
    L.push("Status: " + _resultadoCW(b));
    L.push("Status (API): status " + b.status + " · type " + (b.tipo || "?"));
    const odd = _oddCW(b);
    if (odd != null) L.push("Odd: " + _odd(odd));
    const tipo = _tipoCW(b);
    if (tipo) L.push("Tipo: " + tipo);
    if (_abertaCW(b) && b.potencial > 0) L.push("Retorno potencial: R$ " + _brl(b.potencial));
    L.push("Seleções:");
    const sels = b.sels || [];
    for (const s of sels) {
      if (_comboCW(s)) {
        // Uma linha por seleção do pacote, com o jogo e o resultado que a casa deu a ela.
        const labels = String(s.label || "").split("||").map((x) => x.trim());
        const jogos = (s.jogosCombo && s.jogosCombo.length) ? s.jogosCombo : String(s.jogo || "").split("||").map((x) => x.trim());
        L.push("- " + (s.mercado || "Combo") + " [conjunto " + (_PERNA_CW[s.status] || "status " + s.status) + "]");
        s.pernasCombo.forEach((st, i) => {
          L.push("    • " + (labels[i] || "?") + " [perna " + (_PERNA_CW[st] || "status " + st) + "]" + (jogos[i] ? " · Jogo: " + jogos[i] : ""));
        });
        const ctx2 = [];
        if (s.esporte) ctx2.push("Esporte: " + s.esporte);
        if (s.inicio) ctx2.push("Início: " + _dhJB(s.inicio));
        if (ctx2.length) L.push("    " + ctx2.join(" · "));
        continue;
      }
      const bits = [];
      if (s.mercado) bits.push(s.mercado + ":");
      bits.push(s.label || "");
      bits.push("[perna " + (_PERNA_CW[s.status] || "status " + s.status) + "]");
      L.push("- " + bits.join(" ").trim());
      const ctx2 = [];
      if (s.jogo) ctx2.push("Jogo: " + s.jogo);
      if (s.esporte) ctx2.push("Esporte: " + s.esporte);
      if (s.inicio) ctx2.push("Início: " + _dhJB(s.inicio));
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (s.odd != null && sels.length > 1) L.push("    Odd da seleção: " + _odd(s.odd));
    }
    return L.join("\n");
  }

  async function roboCWPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      const todos = Array.from(cwById.values()).sort((a, b) => (b.ts || 0) - (a.ts || 0));
      for (const b of todos) {
        const cod = String(b.id || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }
        usados.add(cod);
        // Janela de dias corta só as LIQUIDADAS (pela colocação, a data do card); aberta nunca.
        const dt = (b.ts != null && isFinite(b.ts)) ? b.ts * 1000 : NaN;
        const passou = !_abertaCW(b) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketCW(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    // Rodada nova começa do zero (lição da s393, DEX Sport): o inject zera o lado dele no
    // mesmo pedido e busca a lista de novo.
    cwById.clear();
    cwFimReal = false;
    try { window.postMessage({ __sharpenupCWReq: true }, "*"); } catch (e) {}
    await sleep(400);
    processar();

    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !cwFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (cwById.size > ultTotal) { ultTotal = cwById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;
    }
    await sleep(400);
    processar();
    console.log("[SharpenUp] CopaWin: " + blocos.length + " bilhete(s) · cwById=" + cwById.size +
                " · hook=" + cwHookVivo + " · respostas=" + cwRespostas + " · fimReal=" + cwFimReal);
    return blocos;
  }

  // ── GiroCerto (plataforma própria, `girocerto.fun` — s455) ──────────────────────
  // Formata 1 bilhete de `GET /api/esportes/bets` (normalizado pelo gc_inject) no bloco que a
  // IA lê. Leituras VALIDADAS contra o card (recon de 15/11/2026, 50 simples liquidadas):
  //   • dinheiro em REAL, vindo em centavos (o inject já dividiu). `retorno` (creditedCents) é
  //     o dinheiro que voltou; `potencial` (payoutCents) é o que o card da PERDIDA estampa
  //     como "Ganho potencial". Nunca decidir pelo potencial.
  //   • a odd da aposta é `originalOdds` (o inject a põe em `odd`): a `odds` é REESCRITA ao
  //     liquidar (anulada e meia derrota viram 1; meia vitória vira a efetiva).
  //   • o pagamento ARREDONDA PARA BAIXO no centavo (336,08 × 3,45 → 1.159,47): a odd da casa
  //     fecha o retorno dentro de 1 centavo, e o `_conciliaJB` a escolhe.
  //   • meia vitória e meia derrota não têm status próprio no bilhete (`won`/`lost`); a PERNA
  //     diz `half_won`/`half_lost`, e o card da meia derrota diz só "PERDEU".
  //   • datas em ISO UTC; aqui saem em São Paulo pelo `_dhJB`.
  // O que NÃO se decide aqui: status desconhecido sobe cru, "a conferir". O de-para vive na
  // CASA_GIROCERTO.md. Sem amostra (a conferir): cashout, freebet, múltipla que não fecha.
  const _abertaGC = (b) => _ABERTA_GC.has(b.status);
  const _rejeitadaGC = (b) => !!b && b.status === "rejected";
  const _PERNA_GC = { open: "em aberto", won: "ganha", lost: "perdida", void: "anulada",
                      half_won: "meia vitória", half_lost: "meia derrota" };

  function _dataEventoGC(b) {
    let max = null;
    for (const s of (b.sels || [])) {
      if (s.inicio != null && isFinite(s.inicio) && (max == null || s.inicio > max)) max = s.inicio;
    }
    return max;
  }

  // Meia vitória/derrota: só com as DUAS provas — a perna que a casa marcou (`half_won` /
  // `half_lost`, numa simples) E o retorno que fecha a fórmula do `calcular_pl` ao contrário
  // (CLAUDE.md): HW = stake ÷ 2 × odd + stake ÷ 2 (com `won`); HL = stake ÷ 2 (com `lost`).
  // Tolerância de 1 centavo pelo arredondamento para baixo da casa.
  function _meiaGC(b) {
    const sels = b.sels || [];
    if (sels.length !== 1 || !(b.stake > 0) || b.retorno == null || !(b.odd > 1)) return null;
    const st = b.stake, pay = b.retorno, perna = sels[0].status;
    if (perna === "half_won" && b.status === "won" && Math.abs(pay - (st / 2 * b.odd + st / 2)) <= 0.01) return "HW";
    if (perna === "half_lost" && b.status === "lost" && Math.abs(pay - st / 2) <= 0.01) return "HL";
    return null;
  }

  // Múltipla GANHA com perna anulada (s461, Gabriel, Q6GEKXMSRV de 17/11/2026): a perna `void`
  // paga 1, e o crédito é stake × o produto das pernas que VALERAM (300 × 2,5 = 750, odd cheia
  // 14,795). Só com as duas provas: ao menos uma perna `void` e o crédito fechando esse produto
  // no centavo. Perna meia (half_*) numa múltipla fica a conferir: sem amostra. Devolve quantas
  // pernas foram anuladas, ou 0.
  function _multiplaAnuladaGC(b) {
    const sels = b.sels || [];
    if (b.status !== "won" || sels.length < 2 || !(b.stake > 0) || !(b.retorno > b.stake)) return 0;
    if (sels.some((s) => s.status !== "won" && s.status !== "void")) return 0;
    const anuladas = sels.filter((s) => s.status === "void").length;
    if (!anuladas) return 0;
    let prod = 1;
    for (const s of sels) if (s.status === "won") { if (!(s.odd > 1)) return 0; prod *= s.odd; }
    return Math.abs(b.retorno - b.stake * prod) <= 0.01 ? anuladas : 0;
  }

  // Odd: W → retorno ÷ stake conciliado com a da casa (a da casa vence se fecha no centavo);
  // o resto (L, V, HW, HL, aberta) → a da casa na COLOCAÇÃO.
  function _oddGC(b) {
    const st = b.stake, pay = b.retorno;
    if (!_meiaGC(b) && b.status === "won" && st > 0 && pay > st) return _conciliaJB(pay, st, b.odd);
    return b.odd > 0 ? b.odd : null;
  }

  function _resultadoGC(b) {
    const cru = "status \"" + b.status + "\"";
    if (_abertaGC(b)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    if (_rejeitadaGC(b)) return "Recusada pela casa (rejected: a aposta não foi aceita e o dinheiro não saiu) — NÃO lançar; a conferir — não liquidar automaticamente";
    const st = b.stake, pay = b.retorno;
    if (b.status === "cashed_out" || b.cashout > 0) {
      return "Cash Out com retorno " + (pay == null ? "ausente" : "R$ " + _brl(pay)) + " sem amostra medida desta casa; a conferir — não liquidar automaticamente";
    }
    if (b.freebet) return cru + " com freebet, sem amostra medida desta casa (a conferir — não liquidar automaticamente)";
    if (pay == null || !(st > 0)) return cru + " sem stake ou retorno (a conferir — não liquidar automaticamente)";
    const meia = _meiaGC(b);
    if (meia === "HW") return "Meia vitória → HW (retorno R$ " + _brl(pay) + " = stake ÷ 2 × odd + stake ÷ 2; perna half_won)";
    if (meia === "HL") return "Meia derrota → HL (retorno R$ " + _brl(pay) + " = stake ÷ 2; perna half_lost)";
    if (pay === 0) return b.status === "lost" ? "Perdeu → L" : "retorno zero com " + cru + " (a conferir — não liquidar automaticamente)";
    if (Math.abs(pay - st) < 0.005) {
      return b.status === "void" ? "Devolvida/void (retorno = stake) → V"
        : "retorno = stake com " + cru + " (a conferir — não liquidar automaticamente)";
    }
    if (b.status === "won" && b.odd > 0 && Math.abs(pay - st * b.odd) <= 0.01) return "Ganhou → W (retorno R$ " + _brl(pay) + ")";
    const anul = _multiplaAnuladaGC(b);
    if (anul) return "Ganhou → W (retorno R$ " + _brl(pay) + "; múltipla com " + anul + " perna(s) anulada(s), odd = retorno ÷ stake)";
    return "Retorno R$ " + _brl(pay) + " com " + cru + " (não fecha stake × odd: meia sem a perna, boost, perna anulada ou cashout; a conferir — não liquidar automaticamente)";
  }

  function _tipoGC(b) {
    const n = (b.sels || []).length;
    if (b.tipo === "single" && n === 1) return "Simples";
    if (n >= 2) return "Múltipla (" + n + " seleções)";
    return b.tipo ? "tipo \"" + b.tipo + "\"" : "";
  }

  function formatTicketGC(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");
    const dev = _dhJB(_dataEventoGC(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dh = _dhJB(b.ts);
    if (dh) L.push("Data (colocação): " + dh);
    L.push("Stake: " + _brl(b.stake));
    L.push("Status: " + _resultadoGC(b));
    L.push("Status (API): status " + b.status + " · kind " + (b.tipo || "?") + (b.freebet ? " · freebet" : ""));
    const odd = _oddGC(b);
    if (odd != null) L.push("Odd: " + _odd(odd));
    const tipo = _tipoGC(b);
    if (tipo) L.push("Tipo: " + tipo);
    if (_abertaGC(b) && b.potencial > 0) L.push("Retorno potencial: R$ " + _brl(b.potencial));
    L.push("Seleções:");
    const sels = b.sels || [];
    for (const s of sels) {
      const bits = [];
      if (s.mercado) bits.push(s.mercado + ":");
      bits.push(s.label || "");
      bits.push("[perna " + (_PERNA_GC[s.status] || "status " + s.status) + "]");
      L.push("- " + bits.join(" ").trim());
      const ctx2 = [];
      if (s.jogo) ctx2.push("Jogo: " + s.jogo);
      if (s.esporte) ctx2.push("Esporte: " + s.esporte);
      if (s.inicio) ctx2.push("Início: " + _dhJB(s.inicio));
      if (s.aoVivo) ctx2.push("ao vivo");
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (s.odd != null && sels.length > 1) L.push("    Odd da seleção: " + _odd(s.odd));
    }
    return L.join("\n");
  }

  async function roboGCPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false, recusadas = 0;

    const processar = () => {
      const todos = Array.from(gcById.values()).sort((a, b) => (b.ts || 0) - (a.ts || 0));
      for (const b of todos) {
        const cod = String(b.id || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }
        usados.add(cod);
        // `rejected` não é aposta: a casa recusou e o dinheiro não saiu. Não sobe para a IA.
        if (_rejeitadaGC(b)) { recusadas++; continue; }
        // Janela de dias corta só as LIQUIDADAS (pela colocação, a data do card); aberta nunca.
        const dt = (b.ts != null && isFinite(b.ts)) ? b.ts * 1000 : NaN;
        const passou = !_abertaGC(b) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketGC(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    // Rodada nova começa do zero (lição da s393, DEX Sport): o inject zera o lado dele no
    // mesmo pedido e busca a lista de novo.
    gcById.clear();
    gcFimReal = false;
    try { window.postMessage({ __sharpenupGCReq: true }, "*"); } catch (e) {}
    await sleep(400);
    processar();

    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !gcFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (gcById.size > ultTotal) { ultTotal = gcById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;
    }
    await sleep(400);
    processar();
    console.log("[SharpenUp] GiroCerto/Betako: " + blocos.length + " bilhete(s) · gcById=" + gcById.size +
                " · recusadas=" + recusadas + " · hook=" + gcHookVivo + " · respostas=" + gcRespostas +
                " · fimReal=" + gcFimReal);
    return blocos;
  }

  // ── Oddsturbo (plataforma própria, `oddsturbo.com` — s473) ──────────────────────
  // Formata 1 bilhete de `GET …/apostas?aba=…` (normalizado pelo ot_inject) no bloco que a IA
  // lê. Leituras do recon de 02/12/2026 (Copy response de um usuário; 5 múltiplas: 1 aberta,
  // 1 ganha, 3 perdidas). NÃO HÁ leitura de card: o valor esperado sai do dinheiro.
  //   • dinheiro em REAL, texto com ponto (o inject já converteu). `retorno` (actual_payout) é o
  //     dinheiro que voltou (0 na perdida, null na aberta); `potencial` é o da colocação e NÃO
  //     muda com perna meia ou devolvida (TF2R67GZ: half_won e potencial ainda 150 × 6,435).
  //   • `odd` (total_odds) é o produto das pernas ARREDONDADO a 3 casas (2,35 × 1,95 × 2,22 =
  //     10,17315 → "10.173"), e o pagamento usa o produto CHEIO (1.525,97, não 1.525,95). Por
  //     isso a ganha confere stake × produto antes de stake × odd da casa.
  //   • `total_odds` NÃO é refeita com perna devolvida (CB5U6FB2: 14,124 inclui o 2,2 da perna
  //     `refunded`). Múltipla ganha com perna devolvida ou meia fecha pelo fator de cada perna
  //     (devolvida 1, meia vitória (odd+1)/2, meia derrota 0,5) e vira W @ retorno ÷ stake.
  //   • datas em ISO UTC; aqui saem em São Paulo pelo `_dhJB`.
  // O que NÃO se decide aqui: status desconhecido sobe cru, "a conferir", com a rede do dinheiro
  // (retorno = stake ⇒ V). O de-para vive na CASA_ODDSTURBO.md. Sem amostra (a conferir):
  // simples, sistema (`combos`), freebet, bônus de stake, cashout e pagamento antecipado.
  const _abertaOT = (b) => _ABERTA_OT.has(b.status);
  const _PERNA_OT = { pending: "em aberto", won: "ganha", lost: "perdida", half_won: "meia vitória",
                      half_lost: "meia derrota", refunded: "devolvida" };

  function _dataEventoOT(b) {
    let max = null;
    for (const s of (b.sels || [])) {
      if (s.inicio != null && isFinite(s.inicio) && (max == null || s.inicio > max)) max = s.inicio;
    }
    return max;
  }

  // Quanto cada perna multiplica o retorno, pelo status que a casa deu. null = não se sabe.
  function _fatorPernaOT(s) {
    const o = s.odd;
    if (s.status === "won") return o > 1 ? o : null;
    if (s.status === "refunded") return 1;
    if (s.status === "half_won") return o > 1 ? (o + 1) / 2 : null;
    if (s.status === "half_lost") return 0.5;
    if (s.status === "lost") return 0;
    return null;
  }
  function _produtoOT(sels, f) {
    if (!sels.length) return null;
    let p = 1;
    for (const s of sels) { const x = f(s); if (x == null) return null; p *= x; }
    return p;
  }

  // Meia vitória/derrota numa SIMPLES: as DUAS provas, a perna (`half_won`/`half_lost`) e o
  // retorno fechando a fórmula do `calcular_pl` ao contrário, no centavo. Sem amostra de
  // simples nesta casa: vale a regra da GiroCerto, que foi medida.
  function _meiaOT(b) {
    const sels = b.sels || [];
    if (sels.length !== 1 || !(b.stake > 0) || b.retorno == null || !(b.odd > 1)) return null;
    const st = b.stake, pay = b.retorno, perna = sels[0].status;
    if (perna === "half_won" && b.status === "won" && Math.abs(pay - (st / 2 * b.odd + st / 2)) <= 0.01) return "HW";
    if (perna === "half_lost" && b.status === "lost" && Math.abs(pay - st / 2) <= 0.01) return "HL";
    return null;
  }

  // Ganha, e por qual conta o retorno fecha (1 centavo). null = não fecha ou não é `won`.
  //   "produto": todas as pernas ganhas e stake × produto CHEIO (o que a casa paga);
  //   "casa":    stake × total_odds (boost ou arredondamento que coincide);
  //   "pernas":  múltipla com perna devolvida ou meia, stake × produto dos fatores.
  function _ganhaOT(b) {
    const st = b.stake, pay = b.retorno, sels = b.sels || [];
    if (b.status !== "won" || !(st > 0) || !(pay > 0) || Math.abs(pay - st) < 0.005) return null;
    const fecha = (o) => o != null && Math.abs(pay - st * o) <= 0.01;
    const todasGanhas = sels.length > 0 && sels.every((s) => s.status === "won");
    if (todasGanhas && fecha(_produtoOT(sels, (s) => (s.odd > 1 ? s.odd : null)))) return "produto";
    if (b.odd > 0 && fecha(b.odd)) return "casa";
    if (sels.length >= 2 && !todasGanhas && fecha(_produtoOT(sels, _fatorPernaOT))) return "pernas";
    return null;
  }

  // Odd da GANHA: a que fecha o retorno, na MESMA ordem e na mesma régua de meio centavo do
  // `ficha._odd` (casa, produto das pernas, retorno ÷ stake), para a Ficha e o texto gravarem a
  // mesma odd (JLV7SD36: 10,17315, o produto; a da casa, 10,173, erra 2 centavos). O resto
  // (L, V, HW, HL, aberta) → a da casa na COLOCAÇÃO.
  function _oddOT(b) {
    const g = _meiaOT(b) ? null : _ganhaOT(b);
    if (!g) return b.odd > 0 ? b.odd : null;
    const fecha = (o) => o != null && Math.abs(b.retorno - b.stake * o) <= 0.005;
    if (fecha(b.odd)) return b.odd;
    const p = _produtoOT(b.sels, (s) => (s.odd > 1 ? s.odd : null));
    if (fecha(p)) return p;
    return b.retorno / b.stake;
  }

  function _resultadoOT(b) {
    const cru = "status \"" + b.status + "\"";
    if (_abertaOT(b)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    const st = b.stake, pay = b.retorno;
    if (b.freebet || b.stakeBonus > 0) return cru + " com freebet ou bônus de stake, sem amostra medida desta casa (a conferir — não liquidar automaticamente)";
    if (b.sistema) return cru + " de SISTEMA (combos), sem amostra medida desta casa (a conferir — não liquidar automaticamente)";
    if (pay == null || !(st > 0)) return cru + " sem stake ou retorno (a conferir — não liquidar automaticamente)";
    const meia = _meiaOT(b);
    if (meia === "HW") return "Meia vitória → HW (retorno R$ " + _brl(pay) + " = stake ÷ 2 × odd + stake ÷ 2; perna half_won)";
    if (meia === "HL") return "Meia derrota → HL (retorno R$ " + _brl(pay) + " = stake ÷ 2; perna half_lost)";
    if (pay === 0) return b.status === "lost" ? "Perdeu → L" : "retorno zero com " + cru + " (a conferir — não liquidar automaticamente)";
    // Rede do dinheiro (CLAUDE.md): liquidada com retorno = stake é V, qualquer que seja o rótulo.
    if (Math.abs(pay - st) < 0.005) return "Devolvida (retorno = stake, " + cru + ") → V";
    const g = _ganhaOT(b);
    if (g === "produto" || g === "casa") return "Ganhou → W (retorno R$ " + _brl(pay) + ")";
    if (g === "pernas") return "Ganhou → W (retorno R$ " + _brl(pay) + "; múltipla com perna devolvida ou meia, odd = retorno ÷ stake)";
    return "Retorno R$ " + _brl(pay) + " com " + cru + " (não fecha stake × odd: boost, cashout ou status não medido; a conferir — não liquidar automaticamente)";
  }

  function _tipoOT(b) {
    const n = (b.sels || []).length;
    if (b.tipo === "single" && n === 1) return "Simples";
    if (n >= 2) return "Múltipla (" + n + " seleções)";
    return b.tipo ? "tipo \"" + b.tipo + "\"" : "";
  }

  function formatTicketOT(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");
    const dev = _dhJB(_dataEventoOT(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dh = _dhJB(b.ts);
    if (dh) L.push("Data (colocação): " + dh);
    L.push("Stake: " + _brl(b.stake));
    L.push("Status: " + _resultadoOT(b));
    const extra = [];
    if (b.freebet) extra.push("freebet");
    if (b.stakeBonus > 0) extra.push("bônus de stake " + _brl(b.stakeBonus));
    if (b.superOdd) extra.push("super odd" + (b.oddNormal > 0 ? " (odd normal " + _odd(b.oddNormal) + ")" : ""));
    if (b.aoVivo) extra.push("ao vivo");
    L.push("Status (API): status " + b.status + " · slip_type " + (b.tipo || "?") + (extra.length ? " · " + extra.join(" · ") : ""));
    const odd = _oddOT(b);
    if (odd != null) L.push("Odd: " + _odd(odd));
    const tipo = _tipoOT(b);
    if (tipo) L.push("Tipo: " + tipo);
    if (_abertaOT(b) && b.potencial > 0) L.push("Retorno potencial: R$ " + _brl(b.potencial));
    L.push("Seleções:");
    const sels = b.sels || [];
    for (const s of sels) {
      const bits = [];
      if (s.mercado) bits.push(s.mercado + ":");
      bits.push(s.label || "");
      bits.push("[perna " + (_PERNA_OT[s.status] || "status " + s.status) + "]");
      L.push("- " + bits.join(" ").trim());
      const ctx2 = [];
      if (s.jogo) ctx2.push("Jogo: " + s.jogo);
      if (s.liga) ctx2.push("Liga: " + s.liga);
      if (s.esporte) ctx2.push("Esporte: " + s.esporte);
      if (s.inicio) ctx2.push("Início: " + _dhJB(s.inicio));
      if (s.placar) ctx2.push("Placar: " + s.placar);
      if (s.antecipado) ctx2.push("pagamento antecipado");
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (s.odd != null && sels.length > 1) L.push("    Odd da seleção: " + _odd(s.odd));
    }
    return L.join("\n");
  }

  async function roboOTPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      const todos = Array.from(otById.values()).sort((a, b) => (b.ts || 0) - (a.ts || 0));
      for (const b of todos) {
        const cod = String(b.id || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }
        usados.add(cod);
        // Janela de dias corta só as LIQUIDADAS (pela colocação); aberta nunca.
        const dt = (b.ts != null && isFinite(b.ts)) ? b.ts * 1000 : NaN;
        const passou = !_abertaOT(b) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketOT(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    // Rodada nova começa do zero (lição da s393, DEX Sport): o inject zera o lado dele no
    // mesmo pedido e repagina de novo.
    otById.clear();
    otFimReal = false;
    try { window.postMessage({ __sharpenupOTReq: true }, "*"); } catch (e) {}
    await sleep(400);
    processar();

    // Sem URL aprendida o inject espera a TELA pedir a lista: dá 60 s para o operador abrir
    // "Minhas apostas", e o contador diz isso. Com a URL, o teto é o de inatividade (15 s).
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !otFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (otSemUrl && !blocos.length) ctx.painel.contador.textContent = "abra Minhas apostas na casa…";
      if (otById.size > ultTotal) { ultTotal = otById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > (otSemUrl ? 60000 : 15000)) break;
    }
    await sleep(400);
    processar();
    console.log("[SharpenUp] Oddsturbo: " + blocos.length + " bilhete(s) · otById=" + otById.size +
                " · hook=" + otHookVivo + " · respostas=" + otRespostas + " · semUrl=" + otSemUrl +
                " · fimReal=" + otFimReal);
    return blocos;
  }

  // ── Chute da Sorte (plataforma própria, `br-chutedasorte.com` — s473) ─────────────
  // Formata 1 bilhete de `GET /api/my-slips` (normalizado pelo cds_inject) no bloco que a IA lê.
  // Leituras da gravação de ensino #2 (04/12/2026, conta do Gabriel: 12 SIMPLES de futebol,
  // 2 abertas, 5 ganhas, 5 perdidas). NÃO HÁ leitura de card: o valor esperado sai do dinheiro.
  //   • dinheiro em REAL, número com decimal: `stake`, `payout` (o que voltou: 0 na perdida,
  //     null na aberta) e `payoutPotential` (o da colocação). Nas 5 ganhas `payout` = stake ×
  //     `priceFinal` no centavo (310 × 2,81 = 871,10).
  //   • `priceFinal` = `pricePre` em todas; a odd gravada é a `priceFinal`.
  //   • datas em ISO UTC; aqui saem em São Paulo pelo `_dhJB`. O evento é `groups[].startsAt`.
  // O que NÃO se decide aqui: status desconhecido sobe cru, "a conferir", com a rede do dinheiro
  // (retorno = stake ⇒ V). Sem amostra (a conferir): múltipla, turbo, freebet, bônus de stake,
  // cashout, encerrada, boost e pagamento antecipado.
  const _abertaCDS = (b) => _ABERTA_CDS.has(b.status);
  const _PERNA_CDS = { won: "ganha", lost: "perdida", open: "em aberto", "": "sem resultado" };

  function _dataEventoCDS(b) {
    let max = null;
    for (const s of (b.sels || [])) {
      if (s.inicio != null && isFinite(s.inicio) && (max == null || s.inicio > max)) max = s.inicio;
    }
    return max;
  }

  function _semAmostraCDS(b) {
    const out = [];
    if ((b.sels || []).length !== 1) out.push("múltipla");
    if (b.turbo) out.push("turbo");
    if (b.freebet) out.push("freebet");
    if (b.stakeBonus > 0) out.push("bônus de stake");
    if (b.cashout > 0) out.push("cashout");
    if (b.encerrada) out.push("encerrada (" + b.encerrada + ")");
    if ((b.sels || []).some((s) => s.boost)) out.push("boost");
    if ((b.sels || []).some((s) => s.antecipado)) out.push("pagamento antecipado");
    return out;
  }

  function _resultadoCDS(b) {
    const cru = "result \"" + b.status + "\"";
    if (_abertaCDS(b)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    const st = b.stake, pay = b.retorno;
    const sem = _semAmostraCDS(b);
    if (sem.length) return cru + " com " + sem.join(", ") + ", sem amostra medida desta casa (a conferir — não liquidar automaticamente)";
    if (pay == null || !(st > 0)) return cru + " sem stake ou retorno (a conferir — não liquidar automaticamente)";
    if (pay === 0) return b.status === "lost" ? "Perdeu → L" : "retorno zero com " + cru + " (a conferir — não liquidar automaticamente)";
    // Rede do dinheiro (CLAUDE.md): liquidada com retorno = stake é V, qualquer que seja o rótulo.
    if (Math.abs(pay - st) < 0.005) return "Devolvida (retorno = stake, " + cru + ") → V";
    if (b.status === "won" && b.odd > 1 && Math.abs(pay - st * b.odd) <= 0.01) return "Ganhou → W (retorno R$ " + _brl(pay) + ")";
    return "Retorno R$ " + _brl(pay) + " com " + cru + " (não fecha stake × odd: cashout, boost ou status não medido; a conferir — não liquidar automaticamente)";
  }

  function formatTicketCDS(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");
    const dev = _dhJB(_dataEventoCDS(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dh = _dhJB(b.ts);
    if (dh) L.push("Data (colocação): " + dh);
    L.push("Stake: " + _brl(b.stake));
    L.push("Status: " + _resultadoCDS(b));
    L.push("Status (API): result " + (b.status || "?") + " · status " + (b.situacao || "?") + " · kind " + (b.tipo || "?") +
           (b.numero ? " · id interno " + b.numero : ""));
    if (b.odd != null) L.push("Odd: " + _odd(b.odd));
    const n = (b.sels || []).length;
    L.push("Tipo: " + (n === 1 ? "Simples" : n >= 2 ? "Múltipla (" + n + " seleções)" : "kind \"" + b.tipo + "\""));
    if (_abertaCDS(b) && b.potencial > 0) L.push("Retorno potencial: R$ " + _brl(b.potencial));
    L.push("Seleções:");
    for (const s of (b.sels || [])) {
      const bits = [];
      if (s.mercado) bits.push(s.mercado + ":");
      bits.push(s.label || "");
      bits.push("[perna " + (_PERNA_CDS[s.status] || "status " + s.status) + "]");
      L.push("- " + bits.join(" ").trim());
      const ctx2 = [];
      if (s.jogo) ctx2.push("Jogo: " + s.jogo);
      if (s.esporte) ctx2.push("Esporte: " + s.esporte);
      if (s.inicio) ctx2.push("Início: " + _dhJB(s.inicio));
      if (s.aoVivo) ctx2.push("ao vivo");
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (s.odd != null && n > 1) L.push("    Odd da seleção: " + _odd(s.odd));
    }
    return L.join("\n");
  }

  async function roboCDSPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      const todos = Array.from(cdsById.values()).sort((a, b) => (b.ts || 0) - (a.ts || 0));
      for (const b of todos) {
        const cod = String(b.id || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }
        usados.add(cod);
        // Janela de dias corta só as LIQUIDADAS (pela colocação); aberta nunca.
        const dt = (b.ts != null && isFinite(b.ts)) ? b.ts * 1000 : NaN;
        const passou = !_abertaCDS(b) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketCDS(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    // Rodada nova começa do zero (lição da s393, DEX Sport): o inject zera o lado dele no
    // mesmo pedido e busca de novo.
    cdsById.clear();
    cdsFimReal = false;
    try { window.postMessage({ __sharpenupCDSReq: true }, "*"); } catch (e) {}
    await sleep(400);
    processar();

    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !cdsFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (cdsById.size > ultTotal) { ultTotal = cdsById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;
    }
    await sleep(400);
    processar();
    console.log("[SharpenUp] Chute da Sorte: " + blocos.length + " bilhete(s) · cdsById=" + cdsById.size +
                " · hook=" + cdsHookVivo + " · respostas=" + cdsRespostas + " · semLogin=" + cdsSemLogin +
                " · fimReal=" + cdsFimReal);
    return blocos;
  }

  // ── Super Beteiros (plataforma OddsIQ, `superbeteiros.com` — s474) ───────────────
  // Formata 1 bilhete de `GET /bets/c/_api/<portal>/v2/apostas` (normalizado pelo oq_inject) no
  // bloco que a IA lê. Gravação de ensino #4 (09/12/2026, conta do Gabriel: UMA dupla ganha,
  // 400 @ 4,83, pagou 1932); o resto do vocabulário saiu do JS público do site. NÃO HÁ leitura de
  // card: o valor esperado sai do dinheiro (CASA_SUPERBETEIROS.md).
  //   • dinheiro em número (assumido REAL): `valor` (stake), `pago` (o que pagou; nullable),
  //     `retorno` (o potencial, só na aberta).
  //   • a perna da LIQUIDADA continua `status: open`: o resultado da perna vem do `legs`.
  //   • a casa não publica o início do evento: a data do bloco é a COLOCAÇÃO (como a 3et).
  // O que NÃO se decide aqui: status desconhecido sobe cru, "a conferir", com a rede do dinheiro
  // (pago = stake ⇒ V). Sem amostra (a conferir): turbo, vale, criar aposta, pagamento
  // antecipado, perna meia e origem v1.
  const _PERNA_OQ = { won: "ganha", lost: "perdida", void: "anulada", half_won: "meio ganha",
                      half_lost: "meio perdida", "": "em aberto" };

  function _semAmostraOQ(b) {
    const out = [];
    const sels = b.sels || [];
    if (b.origem && b.origem !== "v2") out.push("origem " + b.origem);
    if (b.turbo) out.push("turbo");
    if (b.vale) out.push("vale");
    if (sels.some((s) => s.tipo === "criar" || (s.subs || []).length)) out.push("criar aposta");
    if (sels.some((s) => s.antecipado)) out.push("pagamento antecipado");
    if (sels.some((s) => /^half_/.test(s.status))) out.push("perna meia");
    return out;
  }

  function _resultadoOQ(b) {
    const cru = "status \"" + b.status + "\" · resultado \"" + b.resultado + "\"";
    if (_abertaOQ(b)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    const st = b.stake, pay = b.retorno;
    const sem = _semAmostraOQ(b);
    if (sem.length) return cru + " com " + sem.join(", ") + ", sem amostra medida desta casa (a conferir — não liquidar automaticamente)";
    if (!(st > 0)) return cru + " sem stake (a conferir — não liquidar automaticamente)";
    // Rede do dinheiro (CLAUDE.md): liquidada com pago = stake é V, qualquer que seja o rótulo.
    if (pay != null && Math.abs(pay - st) < 0.005) return "Devolvida (pago = stake, " + cru + ") → V";
    if (b.resultado === "won" && pay != null && b.odd > 1 && Math.abs(pay - st * b.odd) <= 0.01)
      return "Ganhou → W (retorno R$ " + _brl(pay) + ")";
    // Perdida: o rótulo não foi medido (a tela chama de perdida todo resultado que não é won/void);
    // exige o dinheiro zerado E uma perna perdida no `legs`.
    if (b.resultado !== "won" && b.resultado !== "void" && !pay && (b.sels || []).some((s) => s.status === "lost"))
      return "Perdeu → L";
    return "Pago " + (pay == null ? "(nulo)" : "R$ " + _brl(pay)) + " com " + cru +
           " (não fecha stake × odd: cashout, perna meia ou status não medido; a conferir — não liquidar automaticamente)";
  }

  function formatTicketOQ(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");
    // A casa não publica o início do evento: a data da linha é a colocação (CASA_SUPERBETEIROS §4).
    const dh = _dhJB(b.ts);
    if (dh) L.push("Data (colocação): " + dh);
    L.push("Stake: " + _brl(b.stake));
    L.push("Status: " + _resultadoOQ(b));
    L.push("Status (API): status " + (b.status || "?") + " · resultado " + (b.resultado || "?") +
           " · origem " + (b.origem || "?") + (b.numero ? " · id interno " + b.numero : ""));
    if (b.odd != null) L.push("Odd: " + _odd(b.odd));
    const n = (b.sels || []).length;
    L.push("Tipo: " + (n === 1 ? "Simples" : n >= 2 ? "Múltipla (" + n + " seleções)" : "sem pernas"));
    if (_abertaOQ(b) && b.potencial > 0) L.push("Retorno potencial: R$ " + _brl(b.potencial));
    L.push("Seleções:");
    for (const s of (b.sels || [])) {
      const bits = [];
      if (s.mercado) bits.push(s.mercado + ":");
      bits.push(s.label || "");
      bits.push("[perna " + (_PERNA_OQ[s.status] || "status " + s.status) + "]");
      L.push("- " + bits.join(" ").trim());
      const ctx2 = [];
      if (s.jogo) ctx2.push("Jogo: " + s.jogo);
      if (s.placar) ctx2.push("placar final " + s.placar);
      if (s.aoVivo) ctx2.push("ao vivo");
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      for (const x of (s.subs || [])) L.push("    Seleção do criar aposta: " + [x.mercado, x.label].filter(Boolean).join(": "));
      if (s.odd != null && n > 1) L.push("    Odd da seleção: " + _odd(s.odd));
    }
    return L.join("\n");
  }

  async function roboOQPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      const todos = Array.from(oqById.values()).sort((a, b) => (b.ts || 0) - (a.ts || 0));
      for (const b of todos) {
        const cod = String(b.id || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }
        usados.add(cod);
        // Janela de dias corta só as LIQUIDADAS (pela colocação); aberta nunca.
        const dt = (b.ts != null && isFinite(b.ts)) ? b.ts * 1000 : NaN;
        const passou = !_abertaOQ(b) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketOQ(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    // Rodada nova começa do zero (lição da s393, DEX Sport): o inject zera o lado dele no
    // mesmo pedido e busca de novo.
    oqById.clear();
    oqFimReal = false;
    try { window.postMessage({ __sharpenupOQReq: true }, "*"); } catch (e) {}
    await sleep(400);
    processar();

    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !oqFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (oqById.size > ultTotal) { ultTotal = oqById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;
    }
    await sleep(400);
    processar();
    console.log("[SharpenUp] Super Beteiros: " + blocos.length + " bilhete(s) · oqById=" + oqById.size +
                " · hook=" + oqHookVivo + " · respostas=" + oqRespostas + " · semLogin=" + oqSemLogin +
                " · semUrl=" + oqSemUrl + " · cheio=" + oqCheio + " · fimReal=" + oqFimReal);
    return blocos;
  }

  // ── DeuSorte (plataforma própria, `deusorte.bet` — s475) ─────────────────────────
  // Formata 1 bilhete de `GET /api/sportsbook/my-bets` (normalizado pelo ds_inject) no bloco que a
  // IA lê. Gravação de ensino #6 (10/12/2026, conta do Gabriel: 9 apostas, TODAS em aberto, 7
  // simples e 2 múltiplas de tênis); o vocabulário da liquidada saiu do JS público do site
  // (`/_nuxt/BK3BCEVF.js`). NÃO HÁ leitura de card: o valor esperado sai do dinheiro
  // (CASA_DEUSORTE.md).
  //   • dinheiro em número, em REAL: `stake`, `payout` (o que pagou; null na aberta),
  //     `potential_return` (= stake × total_odds nas 9, só na aberta).
  //   • mercado e seleção chegam em CÓDIGO (`tn_ssa`, `no`). O nome do mercado sai da tabela da
  //     própria casa (`_MERCADOS_DS`, cópia de `app/adaptadores/ds_mercados.json`; o harness trava
  //     as duas iguais). A seleção só se traduz nos tokens genéricos (lado, mais/menos, sim/não);
  //     o resto sobe cru, com o mandante, o visitante e a linha ao lado.
  //   • a data do bloco é o INÍCIO do evento (`commence` mais recente das pernas).
  // O que NÃO se decide aqui: status desconhecido sobe cru, "a conferir", com a rede do dinheiro
  // (pago = stake ⇒ V). Sem amostra (a conferir): cashout, criar aposta (`builder`), perna meia
  // (`parcial`), pagamento antecipado (`pa` 2), super odd, perdida com retorno (a tela diz
  // "Retorno parcial") e todo modo fora de single/multi.
  const _MERCADOS_DS = {
    "ml": "Vencedor",
    "1x2": "Resultado Final",
    "trophy": "Campeão — Levanta o Troféu",
    "bkv_ml_q4ot": "Vencedor — 4º Quarto + Prorrogação (empate devolve)",
    "bkv_ah_q4ot": "Handicap — 4º Quarto + Prorrogação",
    "bkv_tot_q4ot": "Total de Pontos — 4º Quarto + Prorrogação",
    "bkv_tth_q4ot": "Total de Pontos — Casa — 4º Quarto + Prorrogação",
    "bkv_tta_q4ot": "Total de Pontos — Fora — 4º Quarto + Prorrogação",
    "bkv_ahalt_q4ot": "Handicap Alternativo — 4º Quarto + Prorrogação",
    "bkv_totalt_q4ot": "Total de Pontos Alternativo — 4º Quarto + Prorrogação",
    "bkv_ml_h2ot": "Vencedor — 2º Tempo + Prorrogação (empate devolve)",
    "bkv_ah_h2ot": "Handicap — 2º Tempo + Prorrogação",
    "bkv_tot_h2ot": "Total de Pontos — 2º Tempo + Prorrogação",
    "bkv_tth_h2ot": "Total de Pontos — Casa — 2º Tempo + Prorrogação",
    "bkv_tta_h2ot": "Total de Pontos — Fora — 2º Tempo + Prorrogação",
    "bkv_ahalt_h2ot": "Handicap Alternativo — 2º Tempo + Prorrogação",
    "bkv_totalt_h2ot": "Total de Pontos Alternativo — 2º Tempo + Prorrogação",
    "bkv_tth_q2": "Total de Pontos — Casa — 2º Quarto",
    "bkv_tta_q2": "Total de Pontos — Fora — 2º Quarto",
    "bkv_ahalt_q2": "Handicap Alternativo — 2º Quarto",
    "bkv_totalt_q2": "Total de Pontos Alternativo — 2º Quarto",
    "bkv_wm_q2": "Margem de Vitória — 2º Quarto",
    "bkv_tth_q3": "Total de Pontos — Casa — 3º Quarto",
    "bkv_tta_q3": "Total de Pontos — Fora — 3º Quarto",
    "bkv_ahalt_q3": "Handicap Alternativo — 3º Quarto",
    "bkv_totalt_q3": "Total de Pontos Alternativo — 3º Quarto",
    "bkv_wm_q3": "Margem de Vitória — 3º Quarto",
    "bkv_wm14_ft": "Margem de Vitória — 14 Opções",
    "bkv_tthalt_ft": "Total de Pontos Alternativo — Casa",
    "bkv_ttaalt_ft": "Total de Pontos Alternativo — Fora",
    "set_betting": "Resultado em Sets",
    "set_total": "Total de Sets",
    "set1_winner": "Vencedor do 1º Set",
    "winning_margin": "Margem de Vitória",
    "ml_total": "Vencedor + Total",
    "ah_total": "Handicap + Total",
    "team_oddeven": "Par/Ímpar por Time",
    "set1_score": "Placar do 1º Set",
    "result_games": "Vencedor + Total de Games",
    "set1_wt": "Vencedor + Total — 1º Set",
    "ht_btts": "Ambas Marcam — 1º Tempo",
    "ht_cs": "Placar Exato — 1º Tempo",
    "ht_dc": "Chance Dupla — 1º Tempo",
    "result_total": "Resultado + Total de Gols",
    "total_btts": "Total + Ambas Marcam",
    "btrc": "Ambas Recebem Cartão",
    "games_handicap": "Handicap de Games",
    "set1_total": "Total de Games — 1º Set",
    "set1_handicap": "Handicap — 1º Set",
    "ht_ah": "Handicap Asiático — 1º Tempo",
    "pml_ht": "Vencedor — 1º Tempo",
    "ptot_ht": "Total — 1º Tempo",
    "pah_ht": "Handicap — 1º Tempo",
    "pml_q1": "Vencedor — 1º Quarto",
    "ptot_q1": "Total — 1º Quarto",
    "pah_q1": "Handicap — 1º Quarto",
    "clean_sheet": "Não Sofre Gol",
    "win_to_nil": "Vence Sem Sofrer Gol",
    "total_oddeven": "Par ou Ímpar",
    "ht_oddeven": "Par ou Ímpar — 1º Tempo",
    "ht_ft": "Intervalo / Final",
    "sh_result": "Resultado 2º Tempo",
    "highest_half": "Metade com Mais Gols",
    "handicap_result": "Handicap",
    "ht_handicap_result": "Handicap — 1º Tempo",
    "team_exact_home": "Gols Exatos — Casa",
    "team_exact_away": "Gols Exatos — Fora",
    "ht_exact_goals": "Gols Exatos — 1º Tempo",
    "sh_exact_goals": "Gols Exatos — 2º Tempo",
    "sh_totals": "Total de Gols — 2º Tempo",
    "win_both_halves": "Vence os Dois Tempos",
    "highest_half_home": "Metade com Mais Gols — Casa",
    "highest_half_away": "Metade com Mais Gols — Fora",
    "goals_range": "Quantidade de Gols",
    "ht_result_total": "Resultado + Total — 1º Tempo",
    "corners_3way": "Escanteios — Mais, Menos ou Exatamente",
    "corners_handicap": "Escanteios — Handicap",
    "corners_eu_handicap": "Escanteios — Handicap Europeu",
    "corners_range": "Escanteios — Faixa",
    "corners_home_total": "Escanteios — Casa",
    "corners_away_total": "Escanteios — Fora",
    "cards_handicap": "Cartões — Handicap",
    "team_score_first": "Quem Marca Primeiro",
    "team_score_last": "Quem Marca Por Último",
    "next_goal": "Próximo Gol",
    "team_scores_2h_home": "Casa Marca no 2º Tempo",
    "team_scores_2h_away": "Fora Marca no 2º Tempo",
    "asian_totals": "Total de Gols — Asiático",
    "ht_asian_totals": "Total de Gols Asiático — 1º Tempo",
    "ht_team_scores_home": "Casa Marca no 1º Tempo",
    "ht_team_scores_away": "Fora Marca no 1º Tempo",
    "win_either_half": "Vence Pelo Menos um Tempo",
    "score_both_halves": "Marca nos Dois Tempos",
    "win_from_behind": "Vence de Virada",
    "teams_to_score": "Quem Marca",
    "btts_halves": "Ambas Marcam — 1º Tempo / 2º Tempo",
    "ht_result_btts": "Resultado + Ambas Marcam — 1º Tempo",
    "sh_oddeven": "Par ou Ímpar — 2º Tempo",
    "corners_ht_total": "Escanteios — 1º Tempo",
    "corners_ht_3way": "Escanteios 1º Tempo — Mais, Menos ou Exatamente",
    "corners_most": "Mais Escanteios",
    "cards_home_total": "Cartões — Casa",
    "cards_away_total": "Cartões — Fora",
    "cards_eu_handicap": "Cartões — Handicap com Empate",
    "cards_most": "Mais Cartões",
    "shots_on_target_total": "Total de Chutes no Gol",
    "shots_on_target_home_total": "Chutes no Gol — Casa",
    "shots_on_target_away_total": "Chutes no Gol — Fora",
    "offsides_total": "Total de Impedimentos",
    "offsides_home_total": "Impedimentos — Casa",
    "offsides_away_total": "Impedimentos — Fora",
    "red_card": "Cartão Vermelho no Jogo",
    "first_card": "Primeiro Cartão",
    "first_card_before": "Cartão Antes do Minuto",
    "ten_min_result": "Resultado aos 10 Minutos",
    "ten_min_goals": "Gols nos 10 Primeiros Minutos",
    "early_goal": "Gol Antes do Minuto",
    "late_goal": "Gol Depois do Minuto",
    "first_goal_time": "Minuto do 1º Gol",
    "team_goal_before_home": "Casa Marca Antes do Minuto",
    "team_goal_before_away": "Fora Marca Antes do Minuto",
    "bk_ml_h1": "Vencedor — 1º Tempo (empate devolve)",
    "bk_ml_q1": "Vencedor — 1º Quarto (empate devolve)",
    "bk_ml_q2": "Vencedor — 2º Quarto (empate devolve)",
    "bk_ml_q3": "Vencedor — 3º Quarto (empate devolve)",
    "bk_ml_q4": "Vencedor — 4º Quarto (empate devolve)",
    "bk_3w_h1": "Resultado — 1º Tempo",
    "bk_3w_q1": "Resultado — 1º Quarto",
    "bk_3w_q2": "Resultado — 2º Quarto",
    "bk_3w_q3": "Resultado — 3º Quarto",
    "bk_3w_q4": "Resultado — 4º Quarto",
    "bk_ah_h1": "Handicap — 1º Tempo",
    "bk_ah_q1": "Handicap — 1º Quarto",
    "bk_ah_q2": "Handicap — 2º Quarto",
    "bk_ah_q3": "Handicap — 3º Quarto",
    "bk_ah_q4": "Handicap — 4º Quarto",
    "bk_tot_h1": "Total de Pontos — 1º Tempo",
    "bk_tot_q1": "Total de Pontos — 1º Quarto",
    "bk_tot_q2": "Total de Pontos — 2º Quarto",
    "bk_tot_q3": "Total de Pontos — 3º Quarto",
    "bk_tot_q4": "Total de Pontos — 4º Quarto",
    "bk_tth_h1": "Total de Pontos — Casa — 1º Tempo",
    "bk_tta_h1": "Total de Pontos — Fora — 1º Tempo",
    "bk_tth_q1": "Total de Pontos — Casa — 1º Quarto",
    "bk_tta_q1": "Total de Pontos — Fora — 1º Quarto",
    "bk_ahalt_ft": "Handicap Alternativo",
    "bk_totalt_ft": "Total de Pontos Alternativo",
    "bk_ahalt_h1": "Handicap Alternativo — 1º Tempo",
    "bk_totalt_h1": "Total de Pontos Alternativo — 1º Tempo",
    "bk_ahalt_q1": "Handicap Alternativo — 1º Quarto",
    "bk_totalt_q1": "Total de Pontos Alternativo — 1º Quarto",
    "bk_dr_ft": "Intervalo / Final",
    "bk_reg_ft": "Empate no Tempo Normal (Vai para a Prorrogação)",
    "bk_hsh_ft": "Tempo com Mais Pontos",
    "bk_hsq_ft": "Quarto com Mais Pontos",
    "bk_thq_ft": "Time com o Quarto de Mais Pontos",
    "bk_qcs_ft": "Quartos Vencidos",
    "bk_oe_ft": "Total de Pontos Par ou Ímpar",
    "bk_oe_h1": "Total de Pontos Par ou Ímpar — 1º Tempo",
    "bk_oe_q1": "Total de Pontos Par ou Ímpar — 1º Quarto",
    "bk_oe_q2": "Total de Pontos Par ou Ímpar — 2º Quarto",
    "bk_oe_q3": "Total de Pontos Par ou Ímpar — 3º Quarto",
    "bk_oe_q4": "Total de Pontos Par ou Ímpar — 4º Quarto",
    "bk_wm3_ft": "Margem de Vitória — 3 Opções",
    "bk_wm7_ft": "Margem de Vitória — Qualquer Time",
    "bk_wm12_ft": "Margem de Vitória — 12 Opções",
    "bk_wm_h1": "Margem de Vitória — 1º Tempo",
    "bk_wm_q1": "Margem de Vitória — 1º Quarto",
    "bk_mv_q1": "Margem de Vitória — 1º Quarto — 3 Opções",
    "bk_mv_q2": "Margem de Vitória — 2º Quarto — 3 Opções",
    "bk_mv_q3": "Margem de Vitória — 3º Quarto — 3 Opções",
    "bk_mv_q4": "Margem de Vitória — 4º Quarto — 3 Opções",
    "bk_dc_h1": "Chance Dupla — 1º Tempo",
    "bk_dc_q1": "Chance Dupla — 1º Quarto",
    "bk_rt_h1": "Resultado + Total — 1º Tempo",
    "bk_rt_q1": "Resultado + Total — 1º Quarto",
    "bk_ht_h1": "Handicap + Total — 1º Tempo",
    "bk_ht_q1": "Handicap + Total — 1º Quarto",
    "bk_btx_h1": "Os Dois Times Fazem Pelo Menos X Pontos — 1º Tempo",
    "bk_btx_q1": "Os Dois Times Fazem Pelo Menos X Pontos — 1º Quarto",
    "bk_btx_ft": "Os Dois Times Fazem Pelo Menos X Pontos",
    "bk_rbx_ft": "Vencedor + Os Dois Times Fazem X Pontos",
    "tn_s1any": "Placar do 1º Set (qualquer jogador)",
    "tn_s1grp": "Placar do 1º Set — Faixas",
    "tn_dr": "Resultado Duplo — 1º Set e Jogo",
    "tn_tb": "Total de Tie-breaks no Jogo",
    "tn_pgh": "Games Ganhos — Casa",
    "tn_pga": "Games Ganhos — Fora",
    "tn_oe": "Total de Games — Par ou Ímpar",
    "tn_ssh": "Casa Vence Sem Perder Set",
    "tn_ssa": "Fora Vence Sem Perder Set",
    "tn_wfbh": "Casa Vence de Virada",
    "tn_wfba": "Fora Vence de Virada",
    "tn_wash": "Casa Ganha Pelo Menos um Set",
    "tn_wasa": "Fora Ganha Pelo Menos um Set",
    "tm_g1cs": "Placar Exato — 1º Set",
    "tm_g1mg": "Margem de Vitória — 1º Set",
    "tm_g1race": "Quem Chega Primeiro — 1º Set",
    "tm_g1lead": "Quem Está na Frente — 1º Set",
    "tm_g1pth": "Pontos da Casa — 1º Set",
    "tm_g1pta": "Pontos do Visitante — 1º Set",
    "tm_g1ex": "1º Set Chega a 10 a 10",
    "tm_g1oe": "Total de Pontos — 1º Set — Par ou Ímpar",
    "tm_cs": "Placar em Sets",
    "tm_cs2": "Placar Depois de 2 Sets",
    "tm_cs3": "Placar Depois de 3 Sets",
    "tm_dr": "Resultado Duplo — 1º Set e Jogo",
    "tm_ahp": "Handicap de Pontos",
    "tm_pth": "Total de Pontos — Casa",
    "tm_pta": "Total de Pontos — Fora",
    "tm_oe": "Total de Pontos — Par ou Ímpar",
    "tm_rt": "Vencedor + Total de Pontos",
    "vb_s1ml": "Vencedor do 1º Set",
    "vb_s1ah": "Handicap de Pontos — 1º Set",
    "vb_s1tot": "Total de Pontos — 1º Set",
    "vb_s1mg": "Margem de Vitória — 1º Set",
    "vb_s1cs": "Placar Exato — 1º Set",
    "vb_s1ex": "1º Set Chega a 24 a 24",
    "vb_s1oe": "Total de Pontos — 1º Set — Par ou Ímpar",
    "vb_s2": "Placar Depois de 2 Sets",
    "vb_s3": "Placar Depois de 3 Sets",
    "vb_dr": "Resultado Duplo — 1º Set e Jogo",
    "vb_tth": "Total de Pontos — Casa",
    "vb_tta": "Total de Pontos — Fora",
    "vb_ahp": "Handicap de Pontos",
    "vb_oe": "Total de Pontos — Par ou Ímpar",
    "double_chance": "Chance Dupla",
    "dnb": "Empate Anula",
    "totals": "Total de Gols",
    "btts": "Ambas Equipes Marcam",
    "goalscorer": "Marca a Qualquer Momento",
    "correct_score": "Placar Exato",
    "corners_total": "Total de Escanteios",
    "cards_total": "Total de Cartões",
    "asian_handicap": "Handicap Asiático",
    "team_totals_home": "Total de Gols",
    "team_totals_away": "Total de Gols",
    "exact_goals": "Total Exato de Gols",
    "ht_result": "Resultado 1º Tempo",
    "ht_totals": "Total 1º Tempo",
    "result_btts": "Resultado + Ambas Marcam",
    "btts_2h": "Ambas Marcam — 2º Tempo",
  };
  const _abertaDS = (b) => b.status === "pending";
  const _PERNA_DS = { won: "ganha", lost: "perdida", void: "anulada", pending: "em aberto", "": "sem resultado" };

  // A tradução que vale para qualquer mercado (os ramos genéricos do `Ba` da tela). Fora disto,
  // a seleção sobe crua: chutar o rótulo de um mercado específico é inventar.
  function _selecaoDS(s) {
    const v = s.selecao, ln = s.linha;
    if (v === "home") return s.casa || "mandante";
    if (v === "away") return s.fora || "visitante";
    if (v === "draw") return "Empate";
    if (v === "over" && ln) return "Mais de " + ln;
    if (v === "under" && ln) return "Menos de " + ln;
    if (v === "yes") return "Sim";
    if (v === "no") return "Não";
    return null;
  }

  function _dataEventoDS(b) {
    let max = null;
    for (const s of (b.sels || [])) {
      if (s.inicio != null && isFinite(s.inicio) && (max == null || s.inicio > max)) max = s.inicio;
    }
    return max;
  }

  function _semAmostraDS(b) {
    const out = [];
    const sels = b.sels || [];
    if (b.modo !== "single" && b.modo !== "multi") out.push("modo " + (b.modo || "?"));
    if (b.status === "cashout") out.push("cashout");
    if (sels.some((s) => s.parcial)) out.push("perna meia");
    if (sels.some((s) => s.antecipado === 2)) out.push("pagamento antecipado");
    if (sels.some((s) => s.superOdd)) out.push("super odd");
    return out;
  }

  function _resultadoDS(b) {
    const cru = "status \"" + b.status + "\"";
    if (_abertaDS(b)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    const st = b.stake, pay = b.retorno;
    const sem = _semAmostraDS(b);
    if (sem.length) return cru + " com " + sem.join(", ") + ", sem amostra medida desta casa (a conferir — não liquidar automaticamente)";
    if (!(st > 0)) return cru + " sem stake (a conferir — não liquidar automaticamente)";
    // Rede do dinheiro (CLAUDE.md): liquidada com pago = stake é V, qualquer que seja o rótulo.
    if (pay != null && Math.abs(pay - st) < 0.005) return "Devolvida (pago = stake, " + cru + ") → V";
    if (b.status === "won" && pay != null && b.odd > 1 && Math.abs(pay - st * b.odd) <= 0.01)
      return "Ganhou → W (retorno R$ " + _brl(pay) + ")";
    // Perdida: dinheiro zerado E uma perna perdida. `lost` com retorno é o "Retorno parcial" da tela.
    if (b.status === "lost" && !pay && (b.sels || []).some((s) => s.status === "lost")) return "Perdeu → L";
    return "Pago " + (pay == null ? "(nulo)" : "R$ " + _brl(pay)) + " com " + cru +
           " (não fecha stake × odd: retorno parcial, cashout ou status não medido; a conferir — não liquidar automaticamente)";
  }

  function formatTicketDS(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");
    const dev = _dhJB(_dataEventoDS(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dh = _dhJB(b.ts);
    if (dh) L.push("Data (colocação): " + dh);
    L.push("Stake: " + _brl(b.stake));
    L.push("Status: " + _resultadoDS(b));
    L.push("Status (API): status " + (b.status || "?") + " · mode " + (b.modo || "?") +
           (b.numero ? " · id interno " + b.numero : ""));
    if (b.odd != null) L.push("Odd: " + _odd(b.odd));
    const n = (b.sels || []).length;
    L.push("Tipo: " + (n === 1 ? "Simples" : n >= 2 ? "Múltipla (" + n + " seleções)" : "sem pernas"));
    if (_abertaDS(b) && b.potencial > 0) L.push("Retorno potencial: R$ " + _brl(b.potencial));
    L.push("Seleções:");
    for (const s of (b.sels || [])) {
      const nome = Object.prototype.hasOwnProperty.call(_MERCADOS_DS, s.mercado) ? _MERCADOS_DS[s.mercado] : "";
      const sel = _selecaoDS(s);
      const bits = [];
      bits.push((nome || "mercado \"" + s.mercado + "\"") + ":");
      bits.push(sel != null ? sel : "seleção \"" + s.selecao + "\"" + (s.linha ? " linha " + s.linha : ""));
      const st = s.parcial ? "status " + s.parcial : (_PERNA_DS[s.status] || "status " + s.status);
      bits.push("[perna " + st + "]");
      L.push("- " + bits.join(" "));
      const ctx2 = [];
      if (s.jogo) ctx2.push("Jogo: " + s.jogo);
      if (s.casa || s.fora) ctx2.push("mandante " + (s.casa || "?") + " · visitante " + (s.fora || "?"));
      if (s.liga) ctx2.push("Liga: " + s.liga);
      if (s.esporte) ctx2.push("Esporte (código): " + s.esporte);
      if (s.inicio) ctx2.push("Início: " + _dhJB(s.inicio));
      if (s.placar) ctx2.push("placar final " + s.placar);
      if (s.aoVivo) ctx2.push("ao vivo");
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      L.push("    Código da casa: mercado " + s.mercado + " · seleção " + s.selecao + (s.linha ? " · linha " + s.linha : ""));
      if (s.odd != null && n > 1) L.push("    Odd da seleção: " + _odd(s.odd));
    }
    return L.join("\n");
  }

  async function roboDSPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      const todos = Array.from(dsById.values()).sort((a, b) => (b.ts || 0) - (a.ts || 0));
      for (const b of todos) {
        const cod = String(b.id || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }
        usados.add(cod);
        // Janela de dias corta só as LIQUIDADAS (pela colocação); aberta nunca.
        const dt = (b.ts != null && isFinite(b.ts)) ? b.ts * 1000 : NaN;
        const passou = !_abertaDS(b) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketDS(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    // Rodada nova começa do zero (lição da s393, DEX Sport): o inject zera o lado dele no
    // mesmo pedido e busca de novo.
    dsById.clear();
    dsFimReal = false;
    try { window.postMessage({ __sharpenupDSReq: true }, "*"); } catch (e) {}
    await sleep(400);
    processar();

    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !dsFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (dsById.size > ultTotal) { ultTotal = dsById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;
    }
    await sleep(400);
    processar();
    console.log("[SharpenUp] DeuSorte: " + blocos.length + " bilhete(s) · dsById=" + dsById.size +
                " · hook=" + dsHookVivo + " · respostas=" + dsRespostas + " · semLogin=" + dsSemLogin +
                " · cheio=" + dsCheio + " · fimReal=" + dsFimReal);
    return blocos;
  }

  // ── EpicBet (plataforma própria, `epicbet.com`, tRPC — s462) ─────────────────────
  // Formata 1 bilhete de `ticket.listWithMatchInfo` (normalizado pelo eb_inject) no bloco que a
  // IA lê. Leituras VALIDADAS contra o card (recon de 21/11/2026, 13 múltiplas em USDT):
  //   • NÃO HÁ CAMPO DE RETORNO. O "Payout" do card é `stake × odds` (40 × 7,14 = 285,6; 0 na
  //     perdida; o potencial na aberta). O W sai daí, e só com as provas: status `won`, TODA
  //     perna `won`, sem cashout e sem boost. O resto que tenha dinheiro diferente fica a conferir.
  //   • `odd` (bet.odds) já é a EFETIVA, a do card: perna pushed e half_won entram recalculadas
  //     pela casa (ID 12: card 6.14, produto 12,10; ID 7: card 5.87, produto 8,42).
  //   • o código é o `sequence` (o "ID" do card); o `bet.id` sobe como "ID interno".
  //   • datas em ISO UTC; aqui saem em São Paulo pelo `_dhJB` (o card mostra Brasília).
  // O que NÃO se decide aqui: status desconhecido sobe cru, "a conferir". O de-para vive na
  // CASA_EPICBET.md. Sem amostra (a conferir): cashout, boost, anulada, ganha com perna
  // pushed/half_won, `partially_won`, `cashed out`, `campaign settled`.
  const _abertaEB = (b) => b.status === "pending";
  const _PERNA_EB = { pending: "em aberto", won: "ganha", lost: "perdida", pushed: "anulada (pushed)",
                      half_won: "meia vitória", half_lost: "meia derrota" };

  function _dataEventoEB(b) {
    let max = null;
    for (const s of (b.sels || [])) {
      if (s.inicio != null && isFinite(s.inicio) && (max == null || s.inicio > max)) max = s.inicio;
    }
    return max;
  }

  function _resultadoEB(b) {
    const cru = "status \"" + b.status + "\"";
    if (_abertaEB(b)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    const sels = b.sels || [];
    if ((b.cashouts || []).length) return cru + " com Cash Out, sem amostra medida desta casa (a conferir — não liquidar automaticamente)";
    if (b.boost != null) return cru + " com boost de odd, sem amostra medida desta casa (a conferir — não liquidar automaticamente)";
    if (!(b.stake > 0) || !(b.odd > 1)) return cru + " sem stake ou odd (a conferir — não liquidar automaticamente)";
    if (b.status === "won") {
      if (sels.length && sels.every((s) => s.status === "won")) {
        return "Ganhou → W (retorno " + _dinJB(b, b.stake * b.odd) + " = stake × odd; a casa não publica o retorno, o Payout do card é stake × odds)";
      }
      return cru + " com perna " + sels.filter((s) => s.status !== "won").map((s) => s.status).join("/") +
        " (odd já recalculada pela casa; sem amostra liquidada; a conferir — não liquidar automaticamente)";
    }
    if (b.status === "lost") {
      if (sels.some((s) => s.status === "lost" || s.status === "half_lost")) return "Perdeu → L";
      return cru + " sem perna perdida (a conferir — não liquidar automaticamente)";
    }
    return cru + " (a conferir — não liquidar automaticamente)";
  }

  function _tipoEB(b) {
    const sels = b.sels || [], n = sels.length;
    if (sels.some((s) => s.betBuilder)) return "Bet Builder (mesmo jogo · " + n + " seleções)";
    if (n >= 2) return "Múltipla (" + n + " seleções)";
    if (n === 1) return "Simples";
    return b.tipo ? "tipo \"" + b.tipo + "\"" : "";
  }

  function formatTicketEB(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");
    if (b.betId) L.push("ID interno (bet.id): " + b.betId);
    const dev = _dhJB(_dataEventoEB(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dh = _dhJB(b.ts);
    if (dh) L.push("Data (colocação): " + dh);
    L.push("Stake: " + _brl(b.stake));
    _linhaMoeda(L, b.moeda);
    _linhaCarimbo(L, b.ts, b.moeda);
    L.push("Status: " + _resultadoEB(b));
    L.push("Status (API): status " + b.status + " · type " + (b.tipo || "?"));
    if (b.odd != null && b.odd > 0) L.push("Odd: " + _odd(b.odd));
    const tipo = _tipoEB(b);
    if (tipo) L.push("Tipo: " + tipo);
    if (_abertaEB(b) && b.stake > 0 && b.odd > 0) L.push("Retorno potencial: " + _dinJB(b, b.stake * b.odd));
    if (b.boost != null) L.push("Boost: " + JSON.stringify(b.boost) + " (conferir regra da odd)");
    L.push("Seleções:");
    const sels = b.sels || [];
    for (const s of sels) {
      const sel = [s.selecao, s.linhaSelecao].filter(Boolean).join(" ");
      const mer = [s.mercado, s.linhaMercado].filter(Boolean).join(" ");
      L.push("- " + ((mer ? mer + ": " : "") + sel + " [perna " + (_PERNA_EB[s.status] || "status " + s.status) + "]").trim());
      const ctx2 = [];
      if (s.jogo) ctx2.push("Jogo: " + s.jogo);
      if (s.liga) ctx2.push("Liga: " + s.liga);
      if (s.esporte) ctx2.push("Esporte: " + s.esporte);
      if (s.inicio) ctx2.push("Início: " + _dhJB(s.inicio));
      if (s.aoVivo) ctx2.push("ao vivo");
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (s.odd != null && sels.length > 1) L.push("    Odd da seleção: " + _odd(s.odd));
    }
    return L.join("\n");
  }

  async function roboEBPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    // Abertas primeiro e todas (a janela nunca corta aberta); depois as liquidadas, da mais nova
    // para a mais velha, até o stopId ou a 1ª fora da janela (que ainda sobe, como na GiroCerto).
    const processar = () => {
      const todos = Array.from(ebById.values()).sort((a, b) =>
        (_abertaEB(b) - _abertaEB(a)) || ((b.ts || 0) - (a.ts || 0)));
      for (const b of todos) {
        const cod = String(b.id || "");
        if (!cod || usados.has(cod)) continue;
        if (!_abertaEB(b) && ctx.stopId && cod === ctx.stopId) { travado = true; return; }
        usados.add(cod);
        // Janela de dias corta só as LIQUIDADAS (pela colocação); aberta nunca.
        const dt = (b.ts != null && isFinite(b.ts)) ? b.ts * 1000 : NaN;
        const passou = !_abertaEB(b) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketEB(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    // Rodada nova começa do zero (lição da s393, DEX Sport): o inject zera o lado dele no
    // mesmo pedido e busca as duas listas de novo.
    ebById.clear();
    ebFimReal = false;
    try { window.postMessage({ __sharpenupEBReq: true }, "*"); } catch (e) {}
    await sleep(400);

    // As abertas chegam primeiro e as liquidadas depois: processar antes do `fim` poria uma
    // liquidada antiga na frente do corte. Espera o fim (ou estagnação) e ordena uma vez só.
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !ebFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      ctx.painel.contador.textContent = ebById.size + " bilhete" + (ebById.size === 1 ? "" : "s");
      if (ebById.size > ultTotal) { ultTotal = ebById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 20000) break;
    }
    await sleep(300);
    processar();
    console.log("[SharpenUp] Epicbet: " + blocos.length + " bilhete(s) · ebById=" + ebById.size +
                " · hook=" + ebHookVivo + " · respostas=" + ebRespostas + " · fimReal=" + ebFimReal +
                (travado ? " · parou no corte" : ""));
    return blocos;
  }

  // ── Vem com Sorte (plataforma própria, `vemcomsorte.com` — s467) ─────────────────
  // Formata 1 bilhete de `bet:history` (normalizado pelo vcs_inject) no bloco que a IA lê.
  // Leituras VALIDADAS contra o card do painel "Minhas Apostas" (recon de 26/11/2026, 7
  // múltiplas de 3 pernas em BRL, `extensor/harness/casos/vemcomsorte.mjs`):
  //   • dinheiro em CENTAVOS, dividido no inject pelo `multiplier` da casa (25000 → 250,00);
  //   • o "Saque" do card é `payout` (o retorno, 0 na perdida) e o "Ganho possível" da aberta é
  //     `possiblePayout`, já com o Combo Boost;
  //   • o card TRUNCA a odd ("Odds totais 6.59"); a completa é `initialOdds`. Na GANHA a odd é
  //     retorno ÷ stake (1648,95 ÷ 250 = 6,5958): o boost entra como lucro DENTRO do retorno.
  //     Na perdida e na aberta, a `initialOdds`, que é a do card (com o boost, mesmo quando a
  //     perda o desliga do `possiblePayout`). Nunca o produto das pernas;
  //   • o card não mostra data: colocação (`createTime`) e evento (`event.startTime`) vêm em
  //     epoch ms e saem em Brasília pelo `_dhJB`.
  // O que NÃO se decide aqui: status e tipo sobem crus; sem amostra, "a conferir". O de-para
  // vive na CASA_VEMCOMSORTE.md §5. Sem amostra: simples real, VOID, CASHOUT, HALF_WIN,
  // HALF_LOSE, SYSTEM/FLEXIBLE/ONE_CUT.
  const _abertaVCS = (b) => b.status === "UNSETTLED";
  const _PERNA_VCS = { UNSETTLED: "em aberto", WIN: "ganha", LOSE: "perdida", VOID: "anulada",
                       HALF_WIN: "meia vitória", HALF_LOSE: "meia derrota", CASHOUT: "cashout" };
  const _quaseVCS = (a, b, tol) => typeof a === "number" && typeof b === "number" && isFinite(a) && isFinite(b) && Math.abs(a - b) <= tol;

  function _dataEventoVCS(b) {
    let max = null;
    for (const s of (b.sels || [])) {
      if (s.inicio != null && isFinite(s.inicio) && (max == null || s.inicio > max)) max = s.inicio;
    }
    return max;
  }

  // W só com as provas todas: WIN, tipo simples/múltipla, toda perna WIN e o retorno fechando
  // stake × odd até o centavo. Devolve a odd do W ou null. A odd é a mesma régua da Ficha
  // (`ficha._odd`): a da CASA quando ela fecha o retorno no meio centavo (250 × 6,595784 =
  // 1648,946 → 1648,95); senão retorno ÷ stake. Assim texto e Ficha não divergem.
  function _oddWVCS(b) {
    const sels = b.sels || [];
    if (b.status !== "WIN" || (b.tipo !== "SINGLE" && b.tipo !== "MULTIPLE")) return null;
    if (!sels.length || !sels.every((s) => s.status === "WIN")) return null;
    if (!(b.stake > 0) || !(b.odd > 1) || !(b.retorno > b.stake)) return null;
    if (!_quaseVCS(b.retorno, b.stake * b.odd, 0.01 + 1e-9)) return null;
    if (_quaseVCS(b.retorno, b.stake * b.odd, 0.005 + 1e-9)) return b.odd;
    return Math.round((b.retorno / b.stake) * 1e8) / 1e8;
  }

  function _resultadoVCS(b) {
    const cru = "status " + (b.status || "(vazio)") + " · type " + (b.tipo || "(vazio)");
    const conferir = (extra) => cru + (extra ? " · " + extra : "") + " (a conferir — não liquidar automaticamente)";
    if (_abertaVCS(b)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    if (!(b.stake > 0)) return conferir("sem stake");
    if (typeof b.retorno !== "number") return conferir("sem retorno");
    // Retorno = stake: P/L zero, V qualquer que seja o rótulo (rede do dinheiro).
    if (_quaseVCS(b.retorno, b.stake, 0.005)) return "Retorno = stake (" + _dinJB(b, b.stake) + ", " + cru + ") → V";
    if (b.status === "WIN") {
      return _oddWVCS(b) != null ? "Ganhou → W (retorno " + _dinJB(b, b.retorno) + ")"
                                 : conferir("retorno " + _dinJB(b, b.retorno) + ", pernas " + (b.sels || []).map((s) => s.status).join("/"));
    }
    if (b.status === "LOSE") {
      if (_quaseVCS(b.retorno, 0, 0.005) && (b.sels || []).some((s) => s.status === "LOSE" || s.status === "HALF_LOSE")) return "Perdeu → L";
      return conferir("retorno " + _dinJB(b, b.retorno) + ", pernas " + (b.sels || []).map((s) => s.status).join("/"));
    }
    return conferir("retorno " + _dinJB(b, b.retorno));
  }

  function _tipoVCS(b) {
    const n = (b.sels || []).length;
    if (b.tipo === "SINGLE") return "Simples";
    if (b.tipo === "MULTIPLE") return "Múltipla (" + n + " seleções)";
    return "tipo " + (b.tipo || "(vazio)") + " (" + n + " seleções; sem amostra desta casa)";
  }

  function formatTicketVCS(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");
    const dev = _dhJB(_dataEventoVCS(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dh = _dhJB(b.ts);
    if (dh) L.push("Data (colocação): " + dh);
    L.push("Stake: " + _brl(b.stake));
    _linhaMoeda(L, b.moeda);
    _linhaCarimbo(L, b.ts, b.moeda);
    L.push("Status: " + _resultadoVCS(b));
    L.push("Status (API): status " + (b.status || "(vazio)") + " · type " + (b.tipo || "(vazio)") + " · id " + b.id);
    const oddW = _oddWVCS(b);
    const odd = oddW != null ? oddW : (b.odd > 0 ? b.odd : null);
    if (odd != null) L.push("Odd: " + _odd(odd));
    L.push("Tipo: " + _tipoVCS(b));
    if (_abertaVCS(b)) {
      if (b.potencial > 0) L.push("Retorno potencial: " + _dinJB(b, b.potencial));
    } else if (typeof b.retorno === "number") {
      L.push("Retorno: " + _dinJB(b, b.retorno));
    }
    for (const x of (b.boosts || [])) {
      if (x && x.pct != null) {
        L.push("Boost: " + (x.nome || "(sem nome)") + " +" + String(x.pct).replace(".", ",") + "%" +
               (b.bonus > 0 ? " · bônus no retorno " + _dinJB(b, b.bonus) : ""));
      }
    }
    L.push("Seleções:");
    const sels = b.sels || [];
    for (const s of sels) {
      const sel = [s.selecao, s.parametro].filter((x) => x != null && x !== "").join(" ");
      L.push("- " + (s.mercado ? s.mercado + ": " : "") + (sel || "(seleção sem nome)") +
             " [perna " + (_PERNA_VCS[s.status] || "status " + (s.status || "(vazio)")) + "]");
      const ctx2 = [];
      if (s.jogo) ctx2.push("Jogo: " + s.jogo);
      if (s.liga) ctx2.push("Liga: " + s.liga + (s.regiao ? " (" + s.regiao + ")" : ""));
      if (s.esporte) ctx2.push("Esporte: " + s.esporte);
      if (s.inicio) ctx2.push("Início: " + _dhJB(s.inicio));
      if (s.aoVivo) ctx2.push("ao vivo");
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (s.odd != null && sels.length > 1) L.push("    Odd da seleção: " + _odd(s.odd));
    }
    return L.join("\n");
  }

  async function roboVCSPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    // Abertas primeiro e todas (a janela nunca corta aberta); depois as liquidadas, da mais nova
    // para a mais velha, até o stopId ou a 1ª fora da janela (que ainda sobe).
    const processar = () => {
      const todos = Array.from(vcsById.values()).sort((a, b) =>
        (_abertaVCS(b) - _abertaVCS(a)) || ((b.ts || 0) - (a.ts || 0)));
      for (const b of todos) {
        const cod = String(b.id || "");
        if (!cod || usados.has(cod)) continue;
        if (!_abertaVCS(b) && ctx.stopId && cod === ctx.stopId) { travado = true; return; }
        usados.add(cod);
        // Janela de dias corta só as LIQUIDADAS (pela colocação); aberta nunca.
        const dt = (b.ts != null && isFinite(b.ts)) ? b.ts * 1000 : NaN;
        const passou = !_abertaVCS(b) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketVCS(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    // Rodada nova começa do zero (lição da s393, DEX Sport): o inject zera o lado dele no
    // mesmo pedido e busca a lista de novo.
    vcsById.clear();
    vcsFimReal = false;
    try { window.postMessage({ __sharpenupVCSReq: true }, "*"); } catch (e) {}
    await sleep(400);

    // A lista vem em páginas sem ordem garantida entre abertas e liquidadas: espera o `fim`
    // (ou estagnação) e ordena uma vez só, para o corte cair no lugar certo.
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !vcsFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      ctx.painel.contador.textContent = vcsById.size + " bilhete" + (vcsById.size === 1 ? "" : "s");
      if (vcsById.size > ultTotal) { ultTotal = vcsById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 20000) break;
    }
    await sleep(300);
    processar();
    console.log("[SharpenUp] Vem com Sorte: " + blocos.length + " bilhete(s) · vcsById=" + vcsById.size +
                " · hook=" + vcsHookVivo + " · respostas=" + vcsRespostas + " · fimReal=" + vcsFimReal +
                (vcsErro ? " · erro=" + vcsErro : "") + (travado ? " · parou no corte" : ""));
    return blocos;
  }

  // ── Shuffle (plataforma própria, GraphQL — s401) ─────────────────────────────
  // Formata 1 bilhete do `sportsBetsV3` (normalizado pelo shf_inject) no bloco que a IA lê.
  // Leituras VALIDADAS contra o card (recon s401, 31 bilhetes):
  //   • a odd da COLOCAÇÃO (`oddColocacao`) não muda com perna anulada: múltipla com perna
  //     PUSHED, card "11,52" e "Você ganhou US$ 51,19" sobre 10. No W manda o dinheiro.
  //   • SISTEMA: a odd da colocação já é a MÉDIA das linhas, e a stake é o TOTAL.
  //   • `WON` não diz se houve lucro: sistema "VITÓRIA" pagou 54,996 sobre 60.
  //   • o retorno tem casas de cripto (54,996): sai com TODAS, senão o gate do retorno lê outro
  //     número e reescreve a odd. A stake idem (conta em BTC teria 0,00123).
  // O que NÃO se decide aqui: enum desconhecido sobe cru, "a conferir". O de-para vive na
  // CASA_SHUFFLE.md §5.
  const _PERNA_SHF = { WON: "ganha", LOST: "perdida", PUSHED: "anulada (push — odd paga 1)", PENDING: "em aberto" };
  // Só os enums VISTOS na amostra. Enum novo sobe cru; a tradução é da CASA_SHUFFLE §1.2.
  const _SPORT_SHF = {
    SOCCER: "Futebol", TENNIS: "Tênis", BASKETBALL: "Basquete", BASEBALL: "Baseball",
    BADMINTON: "Badminton", F1: "F1",
  };
  // `systemBetType` → tamanho de cada linha. Só o que foi visto; tipo novo vai cru.
  const _SIS_SHF = { DOUBLES: { k: 2, rotulo: "Duplas" } };
  const _abertaSHF = (b) => b.status === "PENDING";

  // Dinheiro na moeda da conta, SEM perder casa: até 2 casas sai com 2 ("35,00", como o card);
  // com mais, sai com todas ("54,996"). Nunca arredonda dinheiro de cripto.
  function _dinSHF(v) {
    if (typeof v !== "number" || !isFinite(v)) return "";
    const r = Math.round(v * 1e8) / 1e8;
    return Math.abs(r * 100 - Math.round(r * 100)) < 1e-6 ? r.toFixed(2).replace(".", ",")
                                                          : String(r).replace(".", ",");
  }

  function _dataEventoSHF(b) {
    let max = null;
    for (const p of (b.pernas || [])) for (const s of (p.sels || [])) {
      const t = Date.parse(s.inicio || "");
      if (isFinite(t) && (max == null || t > max)) max = t;
    }
    return max == null ? "" : new Date(max).toISOString();
  }

  // Leitura pelo DINHEIRO, com o enum cru ao lado. Só se decide onde o número prova.
  function _resultadoSHF(b) {
    const st = b.stake, pay = b.pagou, moeda = b.moeda || "";
    const cru = "status " + (b.status || "(vazio)");
    if (_abertaSHF(b)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    if (pay == null || !(st > 0)) return cru + " sem valor de retorno (a conferir — não liquidar automaticamente)";
    const ret = "retorno " + _dinSHF(pay) + " " + moeda;
    const igual = Math.abs(pay - st) < 1e-9;
    if (b.status === "LOST") {
      return pay === 0 ? "Perdeu → L" : cru + " com " + ret + " (a conferir — não liquidar automaticamente)";
    }
    if (b.status === "WON") {
      if (igual) return "Ganhou com retorno = stake (" + ret + ") → V";
      if (pay > 0) {
        return "Ganhou → W (" + ret + (pay < st
          ? " — MENOR que a stake: só parte das linhas pagou; o P/L negativo é o certo)"
          : ")");
      }
      return cru + " com retorno zero (a conferir — não liquidar automaticamente)";
    }
    if (b.status === "VOIDED" || b.status === "CANCELLED") {
      return igual ? "Anulada (" + ret + " = stake) → V" : cru + " com " + ret + " (a conferir — não liquidar automaticamente)";
    }
    if (b.status === "CASHED_OUT") {
      // Regra global do cashout (MASTER_RESULTADO §5.1.2 e §5.6): = stake → V; ≠ stake → W.
      return igual ? "Cashout com retorno = stake (" + ret + ") → V"
                   : "Cashout → W (" + ret + "; odd = retorno ÷ stake)";
    }
    // PARTIAL e qualquer enum novo: o dinheiro está aqui, mas o significado não foi medido.
    return cru + " com " + ret + " (a conferir — não liquidar automaticamente)";
  }

  // W e cashout pagam pelo DINHEIRO (retorno ÷ stake, precisão total); o resto usa a odd da
  // colocação, que em sistema já é a média das linhas.
  function _oddSHF(b) {
    const r = _resultadoSHF(b);
    if (/→ W\b/.test(r) && b.stake > 0 && b.pagou > 0) return { odd: b.pagou / b.stake, porDinheiro: true };
    return { odd: b.oddColocacao > 0 ? b.oddColocacao : null, porDinheiro: false };
  }

  function formatTicketSHF(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");
    const dev = _dhKTO(_dataEventoSHF(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dcol = _dhKTO(b.colocada);
    if (dcol) L.push("Data (colocação): " + dcol);
    L.push("Stake: " + _dinSHF(b.stake));
    _linhaMoeda(L, b.moeda);
    const tsCol = Date.parse(b.colocada || "");
    _linhaCarimbo(L, isFinite(tsCol) ? tsCol / 1000 : null, b.moeda);
    L.push("Status: " + _resultadoSHF(b));
    L.push("Status (API): status=" + String(b.status) + " · type=" + String(b.tipo) +
           " · systemBetType=" + String(b.sistema || "null"));

    const pernas = b.pernas || [];
    const n = pernas.length;
    if (b.tipo === "SYSTEM_BET") {
      const sis = _SIS_SHF[b.sistema];
      const linhas = sis ? _cnkB3(n, sis.k) : 0;
      if (sis && linhas > 1) {
        // Formato lido pelo backend (`sistemas_do_texto`) para a 12ª coluna `Sistema`.
        L.push("Tipo: SISTEMA " + sis.rotulo + " — " + linhas + " apostas de " + sis.k +
               " seleção(ões), sobre " + n + " seleções · aposta unitária " + _dinSHF(b.stake / linhas) +
               " " + (b.moeda || "") + " · total " + _dinSHF(b.stake) + " " + (b.moeda || "") +
               " (a Stake acima é o TOTAL — é ela que vale)");
      } else {
        L.push("Tipo: Sistema (" + n + " seleções · systemBetType " + String(b.sistema) +
               ") — calcule pela MASTER_RESULTADO §7; NUNCA o produto simples das odds");
      }
    } else if (n === 1 && (pernas[0].sels || []).length <= 1) {
      L.push("Tipo: Simples");
    } else if (n >= 1) {
      L.push("Tipo: Múltipla (" + n + " seleções)");
    }

    const o = _oddSHF(b);
    if (o.odd != null) {
      L.push("Odd: " + _oddTxtKTO(o.odd) + (o.porDinheiro ? " (= Retorno ÷ Stake)" : ""));
    } else {
      L.push("Odd: (a casa não informou — deixe a odd VAZIA; não use o produto das pernas nem zero)");
    }
    if (b.tipo === "SYSTEM_BET" && !o.porDinheiro && o.odd != null) {
      L.push("Obs.: em sistema a odd acima JÁ É a média das linhas (MASTER_RESULTADO §7.3) — " +
             "não multiplique as odds das seleções.");
    }
    if (o.porDinheiro && b.oddColocacao != null && Math.abs(b.oddColocacao - o.odd) > 1e-6 &&
        b.tipo !== "SYSTEM_BET") {
      L.push("Obs.: a odd da colocação era " + _oddTxtKTO(b.oddColocacao) + " (é a que o card mostra); " +
             "a casa pagou menos porque alguma perna foi anulada — ver as pernas.");
    }
    if (b.stakeOriginal != null && b.stakeOriginal !== b.stake) {
      L.push("Stake original (dado cru da casa): " + _dinSHF(b.stakeOriginal));
    }
    if (b.liquidada) L.push("Liquidado em: " + _dhKTO(b.liquidada));

    L.push("Seleções:");
    for (const p of pernas) {
      const sels = p.sels || [];
      const stP = _PERNA_SHF[p.status] || ("status " + p.status);
      if (sels.length > 1) {
        // Perna com várias seleções = aposta de mesmo jogo: a casa precifica o CONJUNTO, e
        // as seleções não têm odd própria (CLAUDE.md: zero não é ausência).
        L.push("- Criar aposta (mesmo jogo, " + sels.length + " seleções) [perna " + stP + "]");
      }
      for (const s of sels) {
        const bits = [];
        if (s.mercado) bits.push(s.mercado + ":");
        bits.push(s.selecao || "");
        if (sels.length <= 1) bits.push("[perna " + stP + "]");
        L.push((sels.length > 1 ? "    · " : "- ") + bits.join(" ").trim());
        const ctx2 = [];
        if (s.jogo) ctx2.push("Jogo: " + s.jogo);
        if (s.liga) ctx2.push("Liga: " + s.liga);
        if (s.esporte) {
          const can = _SPORT_SHF[s.esporte];
          ctx2.push("Esporte: " + s.esporte + (can ? " (" + can + ")" : ""));
        }
        if (s.inicio) ctx2.push("Início: " + _dhKTO(s.inicio));
        if (ctx2.length) L.push("    " + ctx2.join(" · "));
        const marcas = [];
        if (s.aoVivo) marcas.push("ao vivo");
        if (s.oddSemBoost != null) marcas.push("odd turbinada pela casa (sem boost: " + _oddTxtKTO(s.oddSemBoost) + ")");
        if (marcas.length) L.push("    " + marcas.join(" · "));
      }
      if (p.odd != null && (n > 1 || sels.length > 1)) L.push("    Odd da perna: " + _oddTxtKTO(p.odd));
    }
    return L.join("\n");
  }

  async function roboSHFPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      // Mais recente primeiro (a lista da casa é por `createdAt` decrescente), para o corte
      // da janela de dias cair no lugar certo.
      const todos = Array.from(shfById.values()).sort((a, b) =>
        (Date.parse(b.colocada) || 0) - (Date.parse(a.colocada) || 0));
      for (const b of todos) {
        const cod = String(b.id || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }
        usados.add(cod);
        // Janela de dias corta só as LIQUIDADAS (pela colocação); aberta nunca corta.
        const dt = b.colocada ? Date.parse(b.colocada) : NaN;
        const passou = !_abertaSHF(b) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketSHF(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    // Rodada nova começa do zero (lição da s393, DEX Sport): o inject zera o lado dele no
    // mesmo pedido, e o mapa velho daqui não pode responder antes da casa.
    shfById.clear();
    shfFimReal = false;
    try { window.postMessage({ __sharpenupSHFReq: true }, "*"); } catch (e) {}
    await sleep(400);
    processar();

    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !shfFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (shfById.size > ultTotal) { ultTotal = shfById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;   // 15s parado, sem fim real → desiste
    }
    await sleep(400);
    processar();
    console.log("[SharpenUp] Shuffle: " + blocos.length + " bilhete(s) · shfById=" + shfById.size +
                " · hook=" + shfHookVivo + " · respostas=" + shfRespostas + " · fimReal=" + shfFimReal +
                (shfErro ? " · erro=" + shfErro : ""));
    return blocos;
  }

  // ── 1win (plataforma própria `top-parser` — s413) ─────────────────────────────
  // Formata 1 bilhete do `bets/history/get-many` (normalizado pelo tp_inject) no bloco que a
  // IA lê. Leituras VALIDADAS contra o card (recon s413, 5 bilhetes):
  //   • `profitAmount` é o RETORNO, não o lucro (aberta 25 × 5,73 = 143,25; perdida 0).
  //   • a odd do bilhete (`cf`) é CORTADA em 2 casas e é ela que paga: pernas 1,79 × 2,75 =
  //     4,9225, card e retorno em 4,92. Nunca o produto das pernas.
  //   • a perdida pode ter perna ainda pendente: a casa liquida pela perna que perdeu.
  // Só o DINHEIRO decide os status 2, 3 e 4 (retorno = stake → V; = stake × odd → W; status 2 com
  // perna anulada = stake × produto das pernas ganhas → W, s419); o resto sobe cru, "a
  // conferir". O de-para vive na CASA_1WIN.md §5.
  // Perna 2 = ganha e 3 = anulada medidos na s419 (344388133 e 344381942, conta do Feca).
  // Status 4 = CASHOUT (s431, 5 bilhetes do Feca): bilhete e toda perna em 4, até perna já
  // finalizada; `profitAmount` é o valor recebido.
  const _PERNA_TP = { 0: "em aberto", 1: "perdida", 2: "ganha", 3: "anulada (não entra no retorno)",
                      4: "encerrada pelo cashout" };
  const _abertaTP = (b) => b.status === 0;
  // Cashout só no formato medido: bilhete e TODA perna em 4, com dinheiro recebido. Mesma régua
  // do `app/adaptadores/tp.py`.
  const _cashoutTP = (b) => b.status === 4 && b.retorno > 0 && (b.pernas || []).length > 0 &&
    b.pernas.every((p) => p.status === 4);

  // Múltipla ganha com perna ANULADA (s419): a casa paga pelo produto das pernas GANHAS (25 ×
  // 1,54 = 38,50 com o tênis abandonado), não pela `cf` da colocação. Só com toda perna ganha
  // ou anulada, pelo menos uma de cada, e o retorno fechando ao centavo com o produto exato ou
  // cortado em 2 casas. Mesma régua do `app/adaptadores/tp.py`.
  function _pagaSemAnuladasTP(b) {
    const ps = b.pernas || [], st = b.stake, ret = b.retorno;
    if (!ps.length || !(st > 0) || !(ret > 0)) return false;
    if (ps.some((p) => p.status !== 2 && p.status !== 3)) return false;
    if (!ps.some((p) => p.status === 2) || !ps.some((p) => p.status === 3)) return false;
    let prod = 1;
    for (const p of ps) {
      if (p.status !== 2) continue;
      if (!(p.odd > 1)) return false;
      prod *= p.odd;
    }
    const cortado = Math.floor(prod * 100 + 1e-9) / 100;
    return [prod, cortado].some((o) => Math.abs(ret - st * o) < 0.005);
  }

  function _dataEventoTP(b) {
    let max = null;
    for (const p of (b.pernas || [])) if (typeof p.inicio === "number" && (max == null || p.inicio > max)) max = p.inicio;
    return max == null ? "" : new Date(max * 1000).toISOString();
  }

  // Leitura pelo DINHEIRO, com o status cru ao lado. Só se decide onde o número prova.
  function _resultadoTP(b) {
    const st = b.stake, ret = b.retorno, moeda = b.moeda || "";
    const cru = "status " + (b.status == null ? "(vazio)" : b.status);
    if (_abertaTP(b)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    if (ret == null || !(st > 0)) return cru + " sem valor de retorno (a conferir — não liquidar automaticamente)";
    const txt = "retorno " + _dinSHF(ret) + " " + moeda;
    if (b.status === 1) {
      return ret === 0 ? "Perdeu → L" : cru + " com " + txt + " (a conferir — não liquidar automaticamente)";
    }
    // Retorno = stake: P/L zero, V qualquer que seja o rótulo (rede do dinheiro).
    if (Math.abs(ret - st) < 1e-9) return "Retorno = stake (" + txt + ", " + cru + ") → V";
    // Status 2 com retorno = stake × odd ao centavo: ganhou cheio. Qualquer outro número (perna
    // anulada, cashout, ou `profitAmount` que fosse lucro) não está provado.
    if (b.status === 2 && b.odd > 0 && Math.abs(ret - st * b.odd) < 0.005) return "Ganhou → W (" + txt + ")";
    if (b.status === 2 && _pagaSemAnuladasTP(b)) {
      return "Ganhou → W (" + txt + "; perna anulada: a casa pagou pelas pernas ganhas, odd = retorno ÷ stake)";
    }
    // Cashout ≠ stake → W, odd = retorno ÷ stake (MASTER_RESULTADO §5.6). = stake já saiu acima.
    if (_cashoutTP(b)) return "Cashout com " + txt + " ≠ stake → W (odd = retorno ÷ stake, MASTER_RESULTADO §5.6)";
    return cru + " com " + txt + " (a conferir — não liquidar automaticamente)";
  }

  function formatTicketTP(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");
    const dev = _dhKTO(_dataEventoTP(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dcol = _dhKTO(b.colocada);
    if (dcol) L.push("Data (colocação): " + dcol);
    L.push("Stake: " + _dinSHF(b.stake));
    _linhaMoeda(L, b.moeda);
    const tsCol = Date.parse(b.colocada || "");
    _linhaCarimbo(L, isFinite(tsCol) ? tsCol / 1000 : null, b.moeda);
    L.push("Status: " + _resultadoTP(b));
    L.push("Status (API): status=" + String(b.status) + " · betType=" + String(b.tipo || "(vazio)"));

    const pernas = b.pernas || [];
    const n = pernas.length;
    if (/system/i.test(b.tipo || "")) {
      L.push("Tipo: Sistema (" + n + " seleções · betType " + String(b.tipo) +
             ") — calcule pela MASTER_RESULTADO §7; NUNCA o produto simples das odds");
    } else if (n === 1) {
      L.push("Tipo: Simples");
    } else if (n > 1) {
      L.push("Tipo: Múltipla (" + n + " seleções)");
    }

    if (b.status === 2 && _pagaSemAnuladasTP(b) && !(b.odd > 0 && Math.abs(b.retorno - b.stake * b.odd) < 0.005)) {
      // Perna anulada: a `cf` da colocação não pagou; a odd é a do dinheiro (MASTER_RESULTADO).
      L.push("Odd: " + _oddTxtKTO(b.retorno / b.stake) + " (= Retorno ÷ Stake; perna anulada, a odd da colocação era " +
             (b.odd > 0 ? _oddTxtKTO(b.odd) : "?") + ")");
    } else if (_cashoutTP(b) && Math.abs(b.retorno - b.stake) >= 1e-9) {
      // Cashout: a `cf` da colocação não pagou; a odd é a do dinheiro (MASTER_RESULTADO §5.6).
      L.push("Odd: " + _oddTxtKTO(b.retorno / b.stake) + " (= Retorno ÷ Stake; cashout, a odd da colocação era " +
             (b.odd > 0 ? _oddTxtKTO(b.odd) : "?") + ")");
    } else if (b.odd > 0) {
      L.push("Odd: " + _oddTxtKTO(b.odd) + (n > 1 ? " (a da casa, cortada em 2 casas — é a que paga)" : ""));
    } else {
      L.push("Odd: (a casa não informou — deixe a odd VAZIA; não use o produto das pernas nem zero)");
    }
    if (_abertaTP(b) && b.potencial > 0) L.push("Retorno potencial (se ganhar): " + _dinSHF(b.potencial) + " " + (b.moeda || ""));
    if (b.bonus > 0) L.push("Bônus da casa: " + _dinSHF(b.bonus) + " " + (b.moeda || "") + (b.bonusPct > 0 ? " (" + b.bonusPct + "%)" : ""));
    // Rótulo lido pelo servidor (`repository.freebets_do_texto`, MASTER_RESULTADO §5.8): a
    // grafia é load-bearing, outra palavra e a freebet some do P/L sem erro.
    if (b.freebet > 0) L.push("Freebet incluído: " + _dinSHF(b.freebet) + " " + (b.moeda || ""));
    if (b.carteira && b.carteira !== "real") L.push("Carteira (dado cru da casa): " + b.carteira);
    if (!_abertaTP(b) && b.liquidada) L.push("Liquidado em: " + _dhKTO(b.liquidada));

    L.push("Seleções:");
    for (const p of pernas) {
      const stP = _PERNA_TP[p.status] || ("status " + p.status);
      const bits = [];
      if (p.mercado) bits.push(p.mercado + ":");
      bits.push(p.selecao || "");
      bits.push("[perna " + stP + (p.meia ? ", meio retorno" : "") + "]");
      L.push("- " + bits.join(" ").trim());
      const ctx2 = [];
      if (p.jogo) ctx2.push("Jogo: " + p.jogo);
      const liga = [p.pais, p.liga].filter(Boolean).join(" · ");
      if (liga) ctx2.push("Liga: " + liga);
      if (p.esporte) ctx2.push("Esporte: " + p.esporte + (p.esports ? " (eSports)" : ""));
      if (typeof p.inicio === "number") ctx2.push("Início: " + _dhKTO(new Date(p.inicio * 1000).toISOString()));
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (p.odd != null && n > 1) L.push("    Odd da perna: " + _oddTxtKTO(p.odd));
    }
    return L.join("\n");
  }

  async function roboTPPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      // Mais recente primeiro (a lista da casa é por `createdAt` decrescente), para o corte
      // da janela de dias cair no lugar certo.
      const todos = Array.from(tpById.values()).sort((a, b) =>
        (Date.parse(b.colocada) || 0) - (Date.parse(a.colocada) || 0));
      for (const b of todos) {
        const cod = String(b.id || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }
        usados.add(cod);
        // Janela de dias corta só as LIQUIDADAS (pela colocação); aberta nunca corta.
        const dt = b.colocada ? Date.parse(b.colocada) : NaN;
        const passou = !_abertaTP(b) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketTP(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    // Rodada nova começa do zero (lição da s393, DEX Sport): o inject zera o lado dele no
    // mesmo pedido, e o mapa velho daqui não pode responder antes da casa.
    tpById.clear();
    tpFimReal = false;
    try { window.postMessage({ __sharpenupTPReq: true }, "*"); } catch (e) {}
    await sleep(400);
    processar();

    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !tpFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (tpById.size > ultTotal) { ultTotal = tpById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;   // 15s parado, sem fim real → desiste
    }
    await sleep(400);
    processar();
    console.log("[SharpenUp] 1win: " + blocos.length + " bilhete(s) · tpById=" + tpById.size +
                " · hook=" + tpHookVivo + " · respostas=" + tpRespostas + " · fimReal=" + tpFimReal +
                (tpErro ? " · erro=" + tpErro : ""));
    return blocos;
  }

  // ── Vave (plataforma própria `softlabs` — s425) ──────────────────────────────
  // Formata 1 bilhete do `api/v2/bet/history` (normalizado pelo vv_inject) no bloco que a IA
  // lê. Leituras VALIDADAS contra o card (recon s425, 11 bilhetes, todos perdidos):
  //   • o "#5435097" do card é o `id`; a data do card é o `ts` (colocação) em São Paulo;
  //   • a odd do card é `value`, que já é o produto das pernas (3,29 × 2,13 × 2,24 = 15,7);
  //   • o "Valor de aposta" é `amount`, na moeda da conta (USDT);
  //   • a cor de cada perna é `details[].status`: 1 vermelha (perdida), 2 verde (ganha).
  // NÃO MEDIDO (a conta não tinha): ganha, aberta, devolvida, cashout, freebet, bet builder e
  // sistema. A 20bet (s428, espelho) mediu no card a perna `0` "Pending" e `3` "Returned", e o
  // Bet Builder: UMA perna só (mercado "BetBuilder" no dicionário) com as seleções do cupom em
  // `betBetBuilderLegs`, texto pronto da casa. Por isso só o DINHEIRO decide: `winFull` = stake × odd (retorno) ou `win` =
  // stake × (odd − 1) (lucro) provam W; retorno = stake prova V; o resto sobe cru, "a
  // conferir". O de-para vive na CASA_VAVE.md §5.
  // Status 8 = CASHOUT (s487, Ivibet, 1 bilhete real): bilhete e TODA perna em 8, e o valor sacado
  // repetido em `win`, `winFull` e `betCashoutAmount`. Só esse formato decide; o resto sobe cru.
  // Mesma régua do `app/adaptadores/vv.py`.
  const _PERNA_VV = { 0: "aberta", 1: "perdida", 2: "ganha", 3: "devolvida", 8: "encerrada pelo cashout" };
  const _cashoutVV = (b) => b.status === 8 && b.cashout > 0 && _quaseVV(b.ganho, b.cashout) &&
    _quaseVV(b.ganhoTotal, b.cashout) && (b.pernas || []).length > 0 &&
    b.pernas.every((p) => p.status === 8);
  const _abertaVV = (b) => b.status === 0;
  const _quaseVV = (a, b) => typeof a === "number" && typeof b === "number" && Math.abs(a - b) < 0.005;

  function _dataEventoVV(b) {
    let max = null;
    for (const p of (b.pernas || [])) if (typeof p.inicio === "number" && (max == null || p.inicio > max)) max = p.inicio;
    return max == null ? "" : new Date(max * 1000).toISOString();
  }

  // Retorno PROVADO pelo dinheiro, ou null. Nenhum campo de retorno foi medido em ganha, então
  // aceita as duas leituras que fecham com stake × odd ao centavo — e só elas.
  function _retornoVV(b) {
    const st = b.stake, odd = b.odd;
    if (!(st > 0) || !(odd > 0)) return null;
    if (_quaseVV(b.ganhoTotal, st * odd)) return b.ganhoTotal;
    if (_quaseVV(b.ganho, st * (odd - 1))) return st + b.ganho;
    return null;
  }

  // Leitura pelo DINHEIRO, com o status cru ao lado. Só se decide onde o número prova.
  function _resultadoVV(b) {
    const st = b.stake, moeda = b.moeda || "";
    const cru = "status " + (b.status == null ? "(vazio)" : b.status);
    const vals = "win " + _dinSHF(b.ganho) + " · winFull " + _dinSHF(b.ganhoTotal) +
                 (b.cashout != null ? " · cashout " + _dinSHF(b.cashout) : "") + " " + moeda;
    if (_abertaVV(b)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    if (!(st > 0)) return cru + " sem stake (a conferir — não liquidar automaticamente)";
    if (b.status === 1) {
      return (b.ganho === 0 && b.ganhoTotal === 0) ? "Perdeu → L"
           : cru + " com " + vals.trim() + " (a conferir — não liquidar automaticamente)";
    }
    // Retorno = stake: P/L zero, V qualquer que seja o rótulo (rede do dinheiro).
    if (_quaseVV(b.ganhoTotal, st) || (b.status === 8 && _quaseVV(b.cashout, st))) {
      return "Retorno = stake (" + _dinSHF(st) + " " + moeda + ", " + cru + ") → V";
    }
    // Cashout ≠ stake → W, odd = retorno ÷ stake (MASTER_RESULTADO §5.6). = stake já saiu acima.
    if (_cashoutVV(b)) return "Cashout com retorno " + _dinSHF(b.cashout) + " " + moeda + " ≠ stake → W (odd = retorno ÷ stake, MASTER_RESULTADO §5.6)";
    const ret = _retornoVV(b);
    if (b.status === 2 && ret != null) return "Ganhou → W (retorno " + _dinSHF(ret) + " " + moeda + ")";
    return cru + " com " + vals.trim() + " (a conferir — não liquidar automaticamente)";
  }

  function formatTicketVV(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");
    const dev = _dhKTO(_dataEventoVV(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dcol = typeof b.colocada === "number" ? _dhKTO(new Date(b.colocada * 1000).toISOString()) : "";
    if (dcol) L.push("Data (colocação): " + dcol);
    _linhaCarimbo(L, b.colocada, b.moeda);
    L.push("Stake: " + _dinSHF(b.stake));
    _linhaMoeda(L, b.moeda);
    L.push("Status: " + _resultadoVV(b));
    L.push("Status (API): status=" + String(b.status) + " · tipo=" + String(b.tipo || "(vazio)") +
           " · system=" + String(b.sistema));

    const pernas = b.pernas || [];
    const n = pernas.length;
    if (b.sistema) {
      L.push("Tipo: Sistema (" + n + " seleções · system " + String(b.sistema) +
             ") — calcule pela MASTER_RESULTADO §7; NUNCA o produto simples das odds");
    } else if (b.betBuilder) {
      L.push("Tipo: Criar Aposta / mesmo jogo (" + n + " seleções; a odd é a do conjunto)");
    } else if (n === 1) {
      L.push("Tipo: Simples");
    } else if (n > 1) {
      L.push("Tipo: Múltipla (" + n + " seleções)");
    }

    if (b.odd > 0) L.push("Odd: " + _oddTxtKTO(b.odd));
    else L.push("Odd: (a casa não informou — deixe a odd VAZIA; não use o produto das pernas nem zero)");
    if (_abertaVV(b) && b.potencial > 0) L.push("Retorno potencial (se ganhar): " + _dinSHF(b.potencial) + " " + (b.moeda || ""));
    if (b.bonus > 0) L.push("Bônus da casa: " + _dinSHF(b.bonus) + " " + (b.moeda || ""));
    // Rótulo lido pelo servidor (`repository.freebets_do_texto`, MASTER_RESULTADO §5.8): a
    // grafia é load-bearing, outra palavra e a freebet some do P/L sem erro.
    if (b.freebet > 0) L.push("Freebet incluído: " + _dinSHF(b.freebet) + " " + (b.moeda || ""));
    // `finishedAt` (liquidação) fica FORA: o fuso dele não foi provado (o do evento foi, pelo
    // `ts`), e uma data errada no bloco é pior que nenhuma.

    L.push("Seleções:");
    for (const p of pernas) {
      const stP = _PERNA_VV[p.status] || ("status " + p.status);
      const bits = [];
      if (p.mercado) bits.push(p.mercado + ":");
      else bits.push("(mercado id " + String(p.mercadoId) + ", sem nome):");
      bits.push(p.selecao || ("seleção id " + String(p.selecaoId)));
      bits.push("[perna " + stP + "]");
      L.push("- " + bits.join(" ").trim());
      const ctx2 = [];
      if (p.jogo) ctx2.push("Jogo: " + p.jogo);
      const liga = [p.pais, p.liga].filter(Boolean).join(" · ");
      if (liga) ctx2.push("Liga: " + liga);
      if (p.esporte) ctx2.push("Esporte: " + p.esporte);
      if (typeof p.inicio === "number") ctx2.push("Início: " + _dhKTO(new Date(p.inicio * 1000).toISOString()));
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      // O template da casa foi resolvido no inject; o cru vai junto para a IA conferir a linha.
      if (p.especificadores) L.push("    Especificadores (cru da casa): " + p.especificadores);
      if (p.odd != null && n > 1) L.push("    Odd da perna: " + _oddTxtKTO(p.odd));
    }
    // Bet Builder: o dicionário só diz "BetBuilder"; as seleções do cupom vêm prontas da casa.
    const bb = Array.isArray(b.legsBB) ? b.legsBB.filter(Boolean) : [];
    if (bb.length) {
      L.push("Seleções do Criar Aposta (texto da casa):");
      for (const x of bb) L.push("    · " + x);
    }
    return L.join("\n");
  }

  async function roboVVPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      // Mais recente primeiro (a lista da casa é por colocação decrescente), para o corte da
      // janela de dias cair no lugar certo.
      const todos = Array.from(vvById.values()).sort((a, b) => (b.colocada || 0) - (a.colocada || 0));
      for (const b of todos) {
        const cod = String(b.id || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }
        usados.add(cod);
        // Janela de dias corta só as LIQUIDADAS (pela colocação); aberta nunca corta.
        const dt = typeof b.colocada === "number" ? b.colocada * 1000 : NaN;
        const passou = !_abertaVV(b) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketVV(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    // Rodada nova começa do zero (lição da s393, DEX Sport).
    vvById.clear();
    vvFimReal = false;
    try { window.postMessage({ __sharpenupVVReq: true }, "*"); } catch (e) {}
    await sleep(400);

    // O replay só termina depois de baixar os dicionários (1,5 MB): o lote completo chega de
    // uma vez, no `fim`. Processar antes mandaria perna sem nome de mercado.
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !vvFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      if (vvById.size > ultTotal) { ultTotal = vvById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 30000) break;   // 30s parado, sem fim real → desiste
    }
    await sleep(400);
    processar();
    console.log("[SharpenUp] Vave: " + blocos.length + " bilhete(s) · vvById=" + vvById.size +
                " · hook=" + vvHookVivo + " · respostas=" + vvRespostas + " · fimReal=" + vvFimReal +
                (vvSemDicionario ? " · sem dicionário de mercados" : "") +
                (vvErro ? " · erro=" + vvErro : ""));
    return blocos;
  }

  // ── Sportsbet.io (plataforma própria GraphQL — s428) ─────────────────────────
  // Formata 1 bilhete do `/graphql` (normalizado pelo sbi_inject) no bloco que a IA lê.
  // Leituras VALIDADAS contra o card (recon s428, 17 liquidadas + 14 abertas, USDT):
  //   • o código é o ObjectId que o botão "ID" do card copia (`6addf2d1bf9e9d0001d7fda3`);
  //   • dinheiro em 1e8, já dividido pelo inject (2500000000 → 25,00 USDT);
  //   • a odd do card é `boostedOdds` do bilhete (5,83 no TURBINADO, onde `odds` = 5,71);
  //   • `wonAmount` é o RETORNO (60,01 × 1,77 = 106,2177 → "+ 106,21" no card) e é null na
  //     perdida; `maxWin` é o potencial;
  //   • perna: `status` 1 verde (ganha), 2 vermelha (perdida), 0 pendente; `voidFactor` 1 é
  //     CINZA (anulada), qualquer que seja o `status` (medido: status 2 + voidFactor 1 = cinza).
  //   • Bet Builder ("INVENTOR" no card): uma perna com mercado `Bet Builder` e as seleções do
  //     cupom juntas por ";" no nome.
  // NÃO MEDIDO: anulada inteira, cashout, freebet, sistema. Só o DINHEIRO decide; o resto sobe
  // "a conferir". O de-para vive na CASA_SPORTSBETIO.md §5.
  const _quaseSBI = (a, b) => typeof a === "number" && typeof b === "number" && Math.abs(a - b) < 0.005;
  const _pernaSBI = (p) => (p.anulada === 1 ? "anulada" : ({ 0: "aberta", 1: "ganha", 2: "perdida" })[p.status] || ("status " + p.status));
  const _bbSBI = (p) => /^bet builder$/i.test(p.mercado || "");

  function _dataEventoSBI(b) {
    let max = null;
    for (const p of (b.pernas || [])) if (typeof p.inicio === "number" && (max == null || p.inicio > max)) max = p.inicio;
    return max == null ? "" : new Date(max * 1000).toISOString();
  }

  // Leitura pelo DINHEIRO, com o status cru ao lado. Só se decide onde o número prova.
  function _resultadoSBI(b) {
    const st = b.stake, moeda = b.moeda || "", ret = b.retorno;
    const cru = "status " + (b.status || "(vazio)") + " · retorno " + (ret == null ? "(vazio)" : _dinSHF(ret)) + " " + moeda;
    const conferir = (m) => cru.trim() + (m ? " · " + m : "") + " (a conferir — não liquidar automaticamente)";
    if (b.status === "ACTIVE") return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    if (!(st > 0)) return conferir("sem stake");
    if (b.freebet) return conferir("aposta marcada como freebet");
    if ((b.cashouts || []).length) return conferir("cashout " + b.cashouts.map((c) => c.valor + "/" + c.pago).join(", ") + " (cru, sem escala medida)");
    if (_quaseSBI(ret, st)) return "Retorno = stake (" + _dinSHF(st) + " " + moeda + ") → V";
    const pernas = b.pernas || [];
    const perdida = pernas.some((p) => p.status === 2 && p.anulada !== 1);
    if (ret == null || ret === 0) return perdida ? "Perdeu → L" : conferir("sem retorno e sem perna perdida");
    if (_quaseSBI(ret, st * b.odd)) return "Ganhou → W (retorno " + _dinSHF(ret) + " " + moeda + ")";
    // Múltipla ganha com perna anulada: o retorno fecha com o produto das pernas que valeram.
    const valeram = pernas.filter((p) => p.anulada !== 1);
    const tudoVerde = pernas.length > 1 && !perdida && valeram.every((p) => p.status === 1) && valeram.length < pernas.length;
    if (tudoVerde) {
      const prod = valeram.reduce((a, p) => a * (p.oddTurbo || p.odd || NaN), 1);
      if (_quaseSBI(ret, st * prod)) return "Ganhou → W (retorno " + _dinSHF(ret) + " " + moeda + "; perna anulada fora da odd)";
    }
    return conferir("");
  }

  function formatTicketSBI(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");
    const dev = _dhKTO(_dataEventoSBI(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dcol = typeof b.colocada === "number" ? _dhKTO(new Date(b.colocada * 1000).toISOString()) : "";
    if (dcol) L.push("Data (colocação): " + dcol);
    _linhaCarimbo(L, b.colocada, b.moeda);
    L.push("Stake: " + _dinSHF(b.stake));
    _linhaMoeda(L, b.moeda);
    L.push("Status: " + _resultadoSBI(b));
    L.push("Status (API): status=" + String(b.status || "(vazio)") + " · betType=" + String(b.tipoAposta || "(vazio)") +
           (b.turbinado ? " · TURBINADO" : ""));

    const pernas = b.pernas || [];
    const n = pernas.length;
    if (b.apostas > 1) {
      L.push("Tipo: Sistema (" + n + " seleções · " + b.apostas + " apostas) — calcule pela MASTER_RESULTADO §7; NUNCA o produto simples das odds");
    } else if (n === 1 && _bbSBI(pernas[0])) {
      L.push("Tipo: Criar Aposta / mesmo jogo (" + pernas[0].selecao.split(";").filter(Boolean).length + " seleções; a odd é a do conjunto)");
    } else if (n === 1) {
      L.push("Tipo: Simples");
    } else if (n > 1) {
      const nbb = pernas.filter(_bbSBI).length;
      L.push("Tipo: Múltipla (" + n + " seleções" + (nbb ? "; " + nbb + " delas são Criar Aposta, cada uma com a odd do conjunto" : "") + ")");
    }

    if (b.odd > 0) L.push("Odd: " + _oddTxtKTO(b.odd));
    else L.push("Odd: (a casa não informou — deixe a odd VAZIA; não use o produto das pernas nem zero)");
    if (b.turbinado && b.oddSemTurbo > 0 && b.oddSemTurbo !== b.odd) {
      L.push("Odd sem o turbo: " + _oddTxtKTO(b.oddSemTurbo) + " (o card mostra a turbinada, acima)");
    }
    if (b.status === "ACTIVE" && b.potencial > 0) L.push("Retorno potencial (se ganhar): " + _dinSHF(b.potencial) + " " + (b.moeda || ""));

    L.push("Seleções:");
    for (const p of pernas) {
      const subs = _bbSBI(p) ? p.selecao.split(";").map((x) => x.trim()).filter(Boolean) : [];
      if (subs.length) {
        L.push("- Criar Aposta: " + subs.length + " seleções [perna " + _pernaSBI(p) + "]");
        for (const x of subs) L.push("    · " + x);
      } else {
        L.push("- " + (p.mercado ? p.mercado + ": " : "") + (p.selecao || "(sem seleção)") + " [perna " + _pernaSBI(p) + "]");
      }
      const ctx2 = [];
      if (p.jogo) ctx2.push("Jogo: " + p.jogo);
      if (p.esporte) ctx2.push("Esporte: " + p.esporte);
      if (typeof p.inicio === "number") ctx2.push("Início: " + _dhKTO(new Date(p.inicio * 1000).toISOString()));
      if (p.placar) ctx2.push("Placar: " + p.placar);
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (p.odd != null && n > 1) L.push("    Odd da perna: " + _oddTxtKTO(p.oddTurbo || p.odd) + (p.oddTurbo ? " (turbinada; sem turbo " + _oddTxtKTO(p.odd) + ")" : ""));
    }
    return L.join("\n");
  }

  async function roboSBIPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      // Mais recente primeiro, para o corte da janela de dias cair no lugar certo.
      const todos = Array.from(sbiById.values()).sort((a, b) => (b.colocada || 0) - (a.colocada || 0));
      for (const b of todos) {
        const cod = String(b.id || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === String(ctx.stopId).toUpperCase()) { travado = true; return; }
        usados.add(cod);
        // Janela de dias corta só as LIQUIDADAS (pela colocação); aberta nunca corta.
        const dt = typeof b.colocada === "number" ? b.colocada * 1000 : NaN;
        const passou = b.status !== "ACTIVE" && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketSBI(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    // Rodada nova começa do zero (lição da s393, DEX Sport).
    sbiById.clear();
    sbiFimReal = false;
    try { window.postMessage({ __sharpenupSBIReq: true }, "*"); } catch (e) {}
    await sleep(400);

    // As duas listas chegam inteiras no `fim`: processar antes cortaria a janela pela metade.
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !sbiFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      if (sbiById.size > ultTotal) { ultTotal = sbiById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 30000) break;   // 30s parado, sem fim real → desiste
    }
    await sleep(400);
    processar();
    console.log("[SharpenUp] Sportsbet.io: " + blocos.length + " bilhete(s) · sbiById=" + sbiById.size +
                " · hook=" + sbiHookVivo + " · respostas=" + sbiRespostas + " · fimReal=" + sbiFimReal +
                (sbiErro ? " · erro=" + sbiErro : ""));
    return blocos;
  }

  // ── Stake.com (a Stake INTERNACIONAL, plataforma própria GraphQL — s428) ─────
  // Formata 1 bilhete do `/_api/v1/graphql` (normalizado pelo stc_inject) no bloco que a IA lê.
  // ⚠ NÃO é a `Stake` (stake.bet.br, `formatTicketSTK`): outro motor, outro id, conta em cripto.
  // Leituras VALIDADAS contra o card (recon s428, 15 liquidadas + 3 abertas, USDT):
  //   • o código é o número do `bet.iid` ("sport:676297455" → o "ID da Aposta: 676.297.455");
  //   • `payout` é o RETORNO (30 × 1,4981273 = 44,943819); `createdAt` é a colocação (GMT);
  //   • a odd do card é a do bilhete arredondada a 2 casas (2,2716947 → "2,27"); o bloco leva toda;
  //   • "Retirado" no card = status `cashout`; o medido devolveu a stake (60,01 → V).
  //   • SwishBet = props de jogador (jogador, estatística, linha, over/under); a perna não diz se
  //     ganhou ou perdeu, só `cancel`.
  //   • XMulti (`SportsbookXMultiBet`, s445, 29 da conta do Gabriel): múltipla que mistura props
  //     de jogador e aposta comum. Status em `_betStatus` (settled/confirmed), retorno em
  //     `payout`, odd em `_potentialMultiplier`; perda = payout 0, ganha = payout = stake × odd.
  //     A perna comum diz won/lost/pending; a de props não diz nada.
  // NÃO MEDIDO: SportBet liquidada, cashout ≠ stake, cancelada, corrida, boost/promoção.
  // Só o DINHEIRO decide; o resto sobe "a conferir". De-para na CASA_STAKECOM.md §5.
  const _quaseSTC = (a, b) => typeof a === "number" && typeof b === "number" && Math.abs(a - b) < 0.005;
  const _PERNA_STC = { pending: "aberta", won: "ganha", lost: "perdida", void: "anulada", cancelled: "anulada" };
  const _abertaSTC = (b) => b.ativa || b.status === "confirmed" || b.status === "pending";
  const _TIPOS_STC = new Set(["SportBet", "SwishBet", "SportsbookXMultiBet"]);

  function _dataEventoSTC(b) {
    let max = null;
    for (const p of (b.pernas || [])) if (typeof p.inicio === "number" && (max == null || p.inicio > max)) max = p.inicio;
    return max == null ? "" : new Date(max * 1000).toISOString();
  }

  function _resultadoSTC(b) {
    const st = b.stake, ret = b.retorno, moeda = b.moeda || "";
    const cru = "status " + (b.status || "(vazio)") + " · retorno " + (ret == null ? "(vazio)" : _dinSHF(ret)) + " " + moeda;
    const conferir = (m) => cru.trim() + (m ? " · " + m : "") + " (a conferir — não liquidar automaticamente)";
    if (_abertaSTC(b)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    if (!(st > 0)) return conferir("sem stake");
    if (!_TIPOS_STC.has(b.tipo)) return conferir("tipo " + (b.tipo || "(vazio)") + " sem amostra");
    if (b.promocao) return conferir("promoção/boost/ajuste sem amostra");
    if (b.cashoutParcial) return conferir("cashout parcial sem amostra");
    if (_quaseSTC(ret, st) || b.status === "cancelled" || b.status === "cancelPending") {
      return "Retorno = stake (" + _dinSHF(st) + " " + moeda + ", status " + b.status + ") → V";
    }
    if (b.status === "cashout" || b.status === "cashoutPending") {
      return ret > 0 ? "Cashout com retorno " + _dinSHF(ret) + " " + moeda + " ≠ stake → W (odd = retorno ÷ stake, MASTER_RESULTADO §5.6)"
                     : conferir("cashout sem retorno");
    }
    if (/^settled/.test(b.status || "")) {
      if (ret === 0) return "Perdeu → L";
      if (_quaseSTC(ret, st * b.odd)) return "Ganhou → W (retorno " + _dinSHF(ret) + " " + moeda + ")";
      // Múltipla com perna anulada: a casa paga stake × `payoutMultiplier`, menor que a odd cheia.
      // O número da casa prova a vitória; a odd é a do dinheiro (MASTER_RESULTADO, W). Vale para
      // a XMulti e para a múltipla de props (`SwishBet` com 2+ pernas, s451: 690343621 do Gabriel,
      // 70 × 3,92089831 = 274,46 com a odd cheia 6,57). A props NÃO diz qual perna caiu (`cancel`
      // false nas três): o bloco não marca nenhuma. Na simples o multiplicador é a própria odd.
      // s453 (Gabriel, 691299159, 14/11/2026): a `SportBet` múltipla também paga assim (1 perna
      // `voided` + 2 `won`, 70 × 4,482 = 313,74 com a odd cheia 7,26) e ficava fora da lista de
      // tipos; a aposta ficou aberta e a Caixa 313,74 USDT abaixo da casa. Quem prova é o
      // DINHEIRO da casa (retorno = stake × `payoutMultiplier`), não o tipo: vale para toda
      // múltipla. Na SIMPLES o multiplicador é a própria odd, e fora dela segue a conferir.
      if ((b.pernas || []).length > 1 && ret > 0 && b.multPago > 0 && _quaseSTC(ret, st * b.multPago)) {
        return "Ganhou → W (retorno " + _dinSHF(ret) + " " + moeda + " = stake × multiplicador pago da casa, " +
               "perna anulada; odd = retorno ÷ stake)";
      }
      return conferir("retorno não fecha com stake × odd");
    }
    return conferir("");
  }

  function formatTicketSTC(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");
    const dev = _dhKTO(_dataEventoSTC(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dcol = typeof b.colocada === "number" ? _dhKTO(new Date(b.colocada * 1000).toISOString()) : "";
    if (dcol) L.push("Data (colocação): " + dcol);
    _linhaCarimbo(L, b.colocada, b.moeda);
    L.push("Stake: " + _dinSHF(b.stake));
    _linhaMoeda(L, b.moeda);
    const res = _resultadoSTC(b);
    L.push("Status: " + res);
    L.push("Status (API): tipo=" + String(b.tipo || "(vazio)") + " · status=" + String(b.status || "(vazio)") +
           (b.anulacao ? " · voidReason=" + b.anulacao : ""));

    const pernas = b.pernas || [];
    const n = pernas.length;
    const jogos = new Set(pernas.map((p) => p.jogo).filter(Boolean));
    if (!_TIPOS_STC.has(b.tipo)) {
      L.push("Tipo: " + (b.tipo || "(vazio)") + " (sem amostra — a conferir)");
    } else if (b.tipo === "SportsbookXMultiBet" && n > 1) {
      // A XMulti é a múltipla da casa: a odd é a do bilhete (`_potentialMultiplier`).
      L.push("Tipo: Múltipla (" + n + " seleções em " + jogos.size + " jogos; a odd é a do bilhete)");
    } else if (n > 1 && jogos.size === 1) {
      L.push("Tipo: Criar Aposta / mesmo jogo (" + n + " seleções; a odd é a do conjunto)");
    } else if (n === 1) {
      L.push("Tipo: Simples" + (b.tipo === "SwishBet" ? " (props de jogador)" : ""));
    } else if (n > 1) {
      // `customBet` vem true também em múltipla de 2 jogos com mesmo-jogo dentro (674778558):
      // a odd do bilhete é a da casa, nunca o produto das pernas.
      L.push("Tipo: Múltipla (" + n + " seleções em " + jogos.size + " jogos" +
             (b.criarAposta ? "; com Criar Aposta dentro, a odd é a do bilhete" : "") + ")");
    }

    if (b.odd > 0) L.push("Odd: " + _oddTxtKTO(b.odd));
    else L.push("Odd: (a casa não informou — deixe a odd VAZIA; não use o produto das pernas nem zero)");
    if (_abertaSTC(b) && b.stake > 0 && b.odd > 0) L.push("Retorno potencial (se ganhar): " + _dinSHF(Math.round(b.stake * b.odd * 1e8) / 1e8) + " " + (b.moeda || ""));

    // Props de jogador: a perna não diz se ganhou. Na simples o bilhete diz por ela.
    const umaSoSwish = b.tipo === "SwishBet" && n === 1;
    L.push("Seleções:");
    for (const p of pernas) {
      let est = "";
      if (p.anulada === 1) est = "anulada";
      else if (b.tipo === "SportBet" || b.tipo === "SportsbookXMultiBet") est = _PERNA_STC[p.status] || (p.status ? "status " + p.status : "");
      else if (umaSoSwish) est = /^Perdeu/.test(res) ? "perdida" : /^Ganhou/.test(res) ? "ganha" : _abertaSTC(b) ? "aberta" : "";
      const marca = est ? " [perna " + est + "]" : "";
      if (b.tipo === "SwishBet" || p.props) {
        L.push("- Props de jogador: " + (p.jogador || "(sem jogador)") + " · " + (p.estatistica || "(sem estatística)") +
               " · " + (p.lado || "") + " " + (p.linha != null ? String(p.linha) : "") + marca);
      } else {
        L.push("- " + (p.mercado ? p.mercado + ": " : "") + (p.selecao || "(sem seleção)") + marca);
      }
      const ctx2 = [];
      if (p.jogo) ctx2.push("Jogo: " + p.jogo);
      if (p.liga) ctx2.push("Liga: " + p.liga);
      if (p.esporte) ctx2.push("Esporte: " + p.esporte);
      if (typeof p.inicio === "number") ctx2.push("Início: " + _dhKTO(new Date(p.inicio * 1000).toISOString()));
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (p.odd != null && n > 1) L.push("    Odd da perna: " + _oddTxtKTO(p.odd));
    }
    return L.join("\n");
  }

  async function roboSTCPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;
    const processar = () => {
      const todos = Array.from(stcById.values()).sort((a, b) => (b.colocada || 0) - (a.colocada || 0));
      for (const b of todos) {
        const cod = String(b.id || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === String(ctx.stopId).toUpperCase()) { travado = true; return; }
        usados.add(cod);
        const dt = typeof b.colocada === "number" ? b.colocada * 1000 : NaN;
        const passou = !_abertaSTC(b) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketSTC(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };
    stcById.clear();
    stcPorUid.clear();
    stcFimReal = false;
    try { window.postMessage({ __sharpenupSTCReq: true }, "*"); } catch (e) {}
    await sleep(400);
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !stcFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      if (stcById.size > ultTotal) { ultTotal = stcById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 30000) break;
    }
    await sleep(400);
    processar();
    console.log("[SharpenUp] Stake.com: " + blocos.length + " bilhete(s) · stcById=" + stcById.size +
                " · hook=" + stcHookVivo + " · respostas=" + stcRespostas + " · fimReal=" + stcFimReal +
                (stcErro ? " · erro=" + stcErro : ""));
    return blocos;
  }

  // ── Thunderpick (plataforma própria — s426) ──────────────────────────────────
  // Formata 1 bilhete de `/api/wagers/v2/resolved|pending` (normalizado pelo thp_inject) no
  // bloco que a IA lê. Leituras VALIDADAS contra o card em EUR (recon 22/10/2026, 42 bilhetes):
  //   • stake e retorno vêm em CENTAVOS DE EURO e o inject já divide (4383 → 43,83 EUR);
  //   • a odd do card é `odds` (8,41 na múltipla, já o produto das pernas);
  //   • o retorno é arredondado ao centavo SEM regra fixa (18720,66 → 18720; 3952,8 → 3953),
  //     então "fecha com stake × odd" tem tolerância de 1 centavo e a odd do bloco é a do card;
  //   • a perna da múltipla diz o próprio estado (`subWagerUIState` won/lost/open), e perna já
  //     ganha numa múltipla aberta não liquida nada;
  //   • o esporte só vem como `gameId` (mapa abaixo, medido pela liga de cada bilhete).
  // NÃO MEDIDO (a conta não tinha): devolvida/cancelada, cashout, freebet e boost. Só o
  // DINHEIRO decide: retorno = stake prova V; o resto sobe cru, "a conferir". O de-para vive
  // na CASA_THUNDERPICK.md §5.
  // 43 = badminton (s426, 23/10: BWF World Tour). 23 e 31 só vieram em múltipla, sem prova.
  const _ESPORTE_THP = { 6: "E-Sports (CS2)", 10: "Futebol", 11: "Basquete", 14: "Hóquei", 15: "Tênis", 43: "Badminton" };
  const _PERNA_THP = { won: "ganha", lost: "perdida" };
  const _abertaTHP = (b) => b.estado === "open";
  const _quaseTHP = (a, b, tol) => typeof a === "number" && typeof b === "number" && Math.abs(a - b) < tol;

  function _dataEventoTHP(b) {
    let max = null;
    for (const p of (b.pernas || [])) if (typeof p.inicio === "number" && (max == null || p.inicio > max)) max = p.inicio;
    if (max == null && typeof b.inicio === "number") max = b.inicio;
    return max == null ? "" : new Date(max * 1000).toISOString();
  }

  // Leitura pelo DINHEIRO, com o estado cru ao lado. Só se decide onde o número prova.
  function _resultadoTHP(b) {
    const st = b.stake, moeda = b.moeda || "";
    const cru = "wagerUIState " + (b.estado || "(vazio)");
    const conferir = (extra) => cru + (extra ? " · " + extra : "") + " (a conferir — não liquidar automaticamente)";
    const ret = "retorno " + (b.retorno == null ? "(vazio)" : _dinSHF(b.retorno) + " " + moeda);
    if (_abertaTHP(b)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    if (!(st > 0)) return conferir("sem stake");
    if (b.freebetCru && b.freebet == null) return conferir("freebet em formato desconhecido");
    // Retorno = stake: P/L zero, V qualquer que seja o rótulo (rede do dinheiro).
    if (_quaseTHP(b.retorno, st, 0.005)) return "Retorno = stake (" + _dinSHF(st) + " " + moeda + ", " + cru + ") → V";
    if (b.cashoutOdd != null) return conferir("cashout " + _dinSHF(b.retorno) + " " + moeda + " @ " + _oddTxtKTO(b.cashoutOdd));
    if (b.cancelamento) return conferir("cancelReason \"" + b.cancelamento + "\" · " + ret);
    if (b.estado === "lost") return b.retorno === 0 ? "Perdeu → L" : conferir(ret);
    if (b.estado === "won" && b.odd > 0 && _quaseTHP(b.retorno, st * b.odd, 0.01 + 1e-9)) {
      return "Ganhou → W (retorno " + _dinSHF(b.retorno) + " " + moeda + ")";
    }
    return conferir(ret);
  }

  function formatTicketTHP(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");
    const dev = _dhKTO(_dataEventoTHP(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dcol = typeof b.colocada === "number" ? _dhKTO(new Date(b.colocada * 1000).toISOString()) : "";
    if (dcol) L.push("Data (colocação): " + dcol);
    _linhaCarimbo(L, b.colocada, b.moeda);
    L.push("Stake: " + _dinSHF(b.stake));
    _linhaMoeda(L, b.moeda);
    L.push("Status: " + _resultadoTHP(b));
    L.push("Status (API): wagerUIState=" + String(b.estado || "(vazio)") + " · state=" + String(b.estadoApi || "(vazio)") +
           " · wagerType=" + String(b.tipoApi || "(vazio)") + " · wagerId=" + String(b.wagerId || "(vazio)"));

    const pernas = b.pernas || [];
    const n = pernas.length;
    if (n === 1) L.push("Tipo: Simples");
    else if (n > 1) L.push("Tipo: Múltipla (" + n + " seleções)");

    if (b.odd > 0) L.push("Odd: " + _oddTxtKTO(b.odd));
    else L.push("Odd: (a casa não informou — deixe a odd VAZIA; não use o produto das pernas nem zero)");
    if (_abertaTHP(b) && b.stake > 0 && b.odd > 0) {
      L.push("Retorno potencial (se ganhar): " + _dinSHF(Math.round(b.stake * b.odd * 100) / 100) + " " + (b.moeda || ""));
    }
    // Rótulo lido pelo servidor (`repository.freebets_do_texto`, MASTER_RESULTADO §5.8): a
    // grafia é load-bearing, outra palavra e a freebet some do P/L sem erro.
    if (b.freebet > 0) L.push("Freebet incluído: " + _dinSHF(b.freebet) + " " + (b.moeda || ""));
    if (b.freebetCru && b.freebet == null) L.push("Freebet (cru da casa): " + b.freebetCru);
    if (b.cancelamento) L.push("Motivo de cancelamento (casa): " + b.cancelamento);
    if (b.cashoutOdd != null) L.push("Odd de cashout (casa): " + _oddTxtKTO(b.cashoutOdd));
    // `finishTime` (liquidação) fica FORA: a data da linha é a do evento (CLAUDE.md, "Data
    // derivada por ESTIMATIVA") e a colocação já vai no carimbo.

    L.push("Seleções:");
    for (const p of pernas) {
      // Na simples, o estado da perna é o do bilhete; na múltipla, cada perna diz o seu.
      const est = n > 1 ? p.estado : b.estado;
      const bits = [(p.mercado || "(mercado sem nome)") + ":"];
      bits.push(((p.selecao || "(seleção sem nome)") + (p.linha ? " " + p.linha : "")).trim());
      if (est && est !== "open") bits.push("[perna " + (_PERNA_THP[est] || est) + "]");
      L.push("- " + bits.join(" "));
      const ctx2 = [];
      if (p.jogo) ctx2.push("Jogo: " + p.jogo);
      if (p.liga) ctx2.push("Liga: " + p.liga);
      ctx2.push("Esporte: " + (_ESPORTE_THP[p.esporteId] ||
                ("(gameId " + String(p.esporteId) + ", sem nome no mapa da casa — deduza pela liga)")));
      if (typeof p.inicio === "number") ctx2.push("Início: " + _dhKTO(new Date(p.inicio * 1000).toISOString()));
      L.push("    " + ctx2.join(" · "));
      if (p.vencedora && est && est !== "open") L.push("    Seleção vencedora (casa): " + p.vencedora);
      if (p.cancelamento) L.push("    Perna cancelada (casa): " + p.cancelamento);
      if (p.odd != null && n > 1) L.push("    Odd da perna: " + _oddTxtKTO(p.odd));
    }
    return L.join("\n");
  }

  async function roboTHPPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      // Mais recente primeiro (pela colocação), para o corte da janela de dias cair no lugar certo.
      const todos = Array.from(thpById.values()).sort((a, b) => (b.colocada || 0) - (a.colocada || 0));
      for (const b of todos) {
        const cod = String(b.id || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }
        usados.add(cod);
        // Janela de dias corta só as LIQUIDADAS (pela colocação); aberta nunca corta.
        const dt = typeof b.colocada === "number" ? b.colocada * 1000 : NaN;
        const passou = !_abertaTHP(b) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketTHP(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    // Rodada nova começa do zero (lição da s393, DEX Sport).
    thpById.clear();
    thpFimReal = false;
    try { window.postMessage({ __sharpenupTHPReq: true }, "*"); } catch (e) {}
    await sleep(400);

    // O lote completo chega no `fim` (liquidadas + abertas). Processar antes cortaria a janela
    // de dias com as abertas ainda faltando.
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !thpFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      if (thpById.size > ultTotal) { ultTotal = thpById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 30000) break;   // 30s parado, sem fim real → desiste
    }
    await sleep(400);
    processar();
    console.log("[SharpenUp] Thunderpick: " + blocos.length + " bilhete(s) · thpById=" + thpById.size +
                " · hook=" + thpHookVivo + " · respostas=" + thpRespostas + " · fimReal=" + thpFimReal +
                (thpErro ? " · erro=" + thpErro : ""));
    return blocos;
  }

  // ── 3et (plataforma própria, só sportsbook — s441) ───────────────────────────
  // Formata 1 bilhete de `betsByDate` / `reports/bets/current/normal` (normalizado pelo
  // et_inject) no bloco que a IA lê. Leituras VALIDADAS contra o card em USD (recon 07-08/11/2026,
  // 17 bilhetes, todos duplas):
  //   • a odd do card é `odds` (9,175; 6,814); na ganha ela fecha o retorno, o produto das
  //     pernas não (6,815: a casa trunca a odd do conjunto);
  //   • ⚠ `profit`/`payout` (e o "Est. Return" da tela) são o LUCRO. O retorno é stake + lucro:
  //     22 + 127,908 = 149,908. Dinheiro em dólar com 3 casas sai com as 3;
  //   • a perna liquidada diz o próprio resultado (`status.result` Win/Lose); a perna da
  //     aberta diz só o andamento (`finished`/`graded`), que NÃO é ganha nem perdida;
  //   • a API não publica o início do evento: a data do bloco é a COLOCAÇÃO (CASA_3ET §4).
  // NÃO MEDIDO (a conta não tinha): simples, anulada, meia, cashout, freebet, boost. Só o
  // DINHEIRO decide: retorno = stake prova V; o resto sobe cru, "a conferir". O de-para vive
  // na CASA_3ET.md §5.
  // Push: perna anulada numa múltipla (52019175, DNB empatado, s443). O bilhete segue decidido
  // pelo dinheiro em `_resultadoET`; isto só nomeia a perna.
  const _PERNA_ET = { Win: "ganha", Lose: "perdida", Push: "anulada (push)" };
  const _quaseET = (a, b, tol) => typeof a === "number" && typeof b === "number" && Math.abs(a - b) < tol;
  const _retornoET = (b) => (typeof b.stake === "number" && typeof b.lucro === "number")
    ? Math.round((b.stake + b.lucro) * 1e8) / 1e8 : null;

  // Leitura pelo DINHEIRO, com o estado cru ao lado. Só se decide onde o número prova.
  function _resultadoET(b) {
    const st = b.stake, m = b.moeda ? " " + b.moeda : "";
    const cru = "result " + (b.estado || "(vazio)");
    const conferir = (extra) => cru + (extra ? " · " + extra : "") + " (a conferir — não liquidar automaticamente)";
    if (b.aberta) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    if (!(st > 0)) return conferir("sem stake");
    if (b.freebet > 0) return conferir("freeBetStake " + _dinSHF(b.freebet) + m + ", sem amostra");
    if (typeof b.stakeReal === "number" && !_quaseET(b.stakeReal, st, 0.005)) return conferir("trueStake " + _dinSHF(b.stakeReal) + " ≠ stake " + _dinSHF(st));
    const ret = _retornoET(b);
    if (ret == null) return conferir("sem profit");
    // Retorno = stake: P/L zero, V qualquer que seja o rótulo (rede do dinheiro).
    if (_quaseET(ret, st, 0.005)) return "Retorno = stake (" + _dinSHF(st) + m + ", " + cru + ") → V";
    if (b.estado === "Lose") return Math.abs(ret) < 0.005 ? "Perdeu → L" : conferir("retorno " + _dinSHF(ret) + m);
    if (b.estado === "Win" && b.odd > 0 && _quaseET(ret, st * b.odd, 0.01 + 1e-9)) {
      return "Ganhou → W (retorno " + _dinSHF(ret) + m + ")";
    }
    return conferir("retorno " + _dinSHF(ret) + m);
  }

  function formatTicketET(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");
    // A casa não publica o início do evento: a data da linha é a colocação (CASA_3ET §4).
    const dcol = typeof b.colocada === "number" ? _dhKTO(new Date(b.colocada * 1000).toISOString()) : "";
    if (dcol) L.push("Data (colocação): " + dcol);
    _linhaCarimbo(L, b.colocada, b.moeda);
    L.push("Stake: " + _dinSHF(b.stake));
    _linhaMoeda(L, b.moeda);
    L.push("Status: " + _resultadoET(b));
    L.push("Status (API): result=" + String(b.estado || "(vazio)") + " · betStatus=" + String(b.estadoPagamento || "(vazio)") +
           " · betType=" + String(b.tipoApi || "(vazio)") + (b.multiplicador ? " (" + b.multiplicador + ")" : "") +
           " · betId=" + String(b.id));

    const pernas = b.pernas || [];
    const n = pernas.length;
    if (n === 1) L.push("Tipo: Simples");
    else if (n > 1) L.push("Tipo: Múltipla (" + n + " seleções)");

    if (b.odd > 0) L.push("Odd: " + _oddTxtKTO(b.odd));
    else L.push("Odd: (a casa não informou — deixe a odd VAZIA; não use o produto das pernas nem zero)");
    if (b.aberta && b.stake > 0 && b.odd > 0) {
      L.push("Retorno potencial (se ganhar): " + _dinSHF(Math.round(b.stake * b.odd * 100) / 100) + (b.moeda ? " " + b.moeda : ""));
    }
    if (b.freebet > 0) L.push("Freebet (cru da casa): freeBetStake " + _dinSHF(b.freebet));
    if (typeof b.stakeReal === "number" && !_quaseET(b.stakeReal, b.stake, 0.005)) L.push("Stake real (casa): trueStake " + _dinSHF(b.stakeReal));

    L.push("Seleções:");
    for (const p of pernas) {
      // Na simples, o resultado da perna é o do bilhete; na múltipla, cada perna diz o seu.
      const res = b.aberta ? "" : (n > 1 ? p.resultado : b.estado);
      const bits = [(p.mercado || "(mercado sem nome)") + ":", p.selecao || "(seleção sem nome)"];
      if (res) bits.push("[perna " + (_PERNA_ET[res] || res) + "]");
      L.push("- " + bits.join(" "));
      const ctx2 = [];
      if (p.jogo) ctx2.push("Jogo: " + p.jogo);
      if (p.liga) ctx2.push("Liga: " + p.liga);
      ctx2.push("Esporte: " + (p.esporte || "(a casa não informou — deduza pela liga)"));
      if (p.periodo) ctx2.push("Período: " + p.periodo);
      if (p.placar) ctx2.push("Placar: " + p.placar);
      L.push("    " + ctx2.join(" · "));
      if (b.aberta && p.andamento) L.push("    Estado da perna (casa): " + p.andamento);
      if (p.odd != null && n > 1) L.push("    Odd da perna: " + _oddTxtKTO(p.odd));
    }
    return L.join("\n");
  }

  async function roboETPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      // Mais recente primeiro (pela colocação), para o corte da janela de dias cair no lugar certo.
      const todos = Array.from(etById.values()).sort((a, b) => (b.colocada || 0) - (a.colocada || 0));
      for (const b of todos) {
        const cod = String(b.id || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }
        usados.add(cod);
        // Janela de dias corta só as LIQUIDADAS (pela colocação); aberta nunca corta.
        const dt = typeof b.colocada === "number" ? b.colocada * 1000 : NaN;
        const passou = !b.aberta && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketET(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    // Rodada nova começa do zero (lição da s393, DEX Sport).
    etById.clear();
    etFimReal = false;
    try { window.postMessage({ __sharpenupETReq: true }, "*"); } catch (e) {}
    await sleep(400);

    // O lote completo chega no `fim` (liquidadas + abertas). Processar antes cortaria a janela
    // de dias com as abertas ainda faltando.
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !etFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      if (etById.size > ultTotal) { ultTotal = etById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 30000) break;   // 30s parado, sem fim real → desiste
    }
    await sleep(400);
    processar();
    console.log("[SharpenUp] 3et: " + blocos.length + " bilhete(s) · etById=" + etById.size +
                " · hook=" + etHookVivo + " · respostas=" + etRespostas + " · fimReal=" + etFimReal +
                (etErro ? " · erro=" + etErro : ""));
    return blocos;
  }

  // ── Cloudbet (plataforma própria, só sportsbook — s442) ──────────────────────
  // Formata 1 aposta do DETALHE da posição (normalizada pelo cb_inject, com os nomes da lista e
  // o evento de cada perna) no bloco que a IA lê. Leituras VALIDADAS contra o card (recon
  // 10/11/2026, conta em USDT, 19 apostas, todas múltiplas de 3: 9 Bet Builder e 10 parlays):
  //   • o código é o `uuid` da aposta, o "ID:" que o card expandido mostra;
  //   • a odd do card é `price` (o "@ 6.93"); a da lista (`aggregate.odds`) é 0 na perdida;
  //   • ⚠ `returnAmount` é o LUCRO (−30 na perdida de 30). O retorno é stake + returnAmount;
  //   • no Bet Builder (`SAME_GAME_PARLAY`) a perna repete a odd do conjunto: não é odd própria;
  //   • a data do bloco é a do evento (`cutoffTime`), a mais recente das pernas; a colocação
  //     vai ao lado. Os dois chegam em UTC e saem em São Paulo.
  //   • CASHOUT (s453, medido 13/11/2026): a casa cria uma aposta LAY de cashout na mesma
  //     sub-posição; o inject não a deixa virar bilhete e soma o dinheiro dela na original.
  // NÃO MEDIDO (a conta não tinha): freebet, boost, cashout parcial. Só o DINHEIRO
  // decide: retorno = stake prova V; o resto sobe cru, "a conferir". O de-para vive na
  // CASA_CLOUDBET.md §5.
  const _PERNA_CB = { WIN: "ganha", LOSS: "perdida", PUSH: "anulada (push)", PENDING: "não decidida" };
  const _quaseCB = (a, b, tol) => typeof a === "number" && typeof b === "number" && Math.abs(a - b) < tol;
  const _retornoCB = (b) => (typeof b.stake === "number" && typeof b.lucro === "number")
    ? Math.round((b.stake + b.lucro) * 1e8) / 1e8 : null;
  const _bbCB = (b) => b.tipoApi === "SAME_GAME_PARLAY";

  function _dataEventoCB(b) {
    let max = null;
    for (const p of (b.pernas || [])) if (typeof p.inicio === "number" && (max == null || p.inicio > max)) max = p.inicio;
    return max == null ? "" : new Date(max * 1000).toISOString();
  }

  // Leitura pelo DINHEIRO, com o estado cru ao lado. Só se decide onde o número prova.
  function _resultadoCB(b) {
    if (Array.isArray(b.apostas) && b.apostas.length > 1 && !b.aberta) return _resultadoGrupoCB(b);
    const st = b.stake, m = b.moeda ? " " + b.moeda : "";
    const cru = "result " + (b.resultado || "(vazio)");
    const conferir = (extra) => cru + (extra ? " · " + extra : "") + " (a conferir — não liquidar automaticamente)";
    if (b.aberta) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    if (!(st > 0)) return conferir("sem stake");
    if (b.cashout) return conferir("isCashoutBet, sem amostra");
    // Cashout (s453): só com a contra-aposta da casa somada e conferida no `portfolio` (cb_inject
    // `_cashout`). Sem ela o lucro é só o da original (−stake) e não prova nada.
    if (b.resultado === "CASHED_OUT" && !(b.cashoutContra > 0)) return conferir("cashout sem a aposta de cashout da casa");
    const ret = _retornoCB(b);
    if (ret == null) return conferir("sem returnAmount");
    // Retorno = stake: P/L zero, V qualquer que seja o rótulo (rede do dinheiro).
    if (_quaseCB(ret, st, 0.005)) return "Retorno = stake (" + _dinSHF(st) + m + ", " + cru + ") → V";
    // MASTER_RESULTADO §5.6: cashout diferente da stake, maior OU menor, é W com odd = cashout ÷ stake.
    if (b.resultado === "CASHED_OUT" && ret >= 0) {
      return "Cashout de " + _dinSHF(ret) + m + " → W (odd = cashout ÷ stake = " +
             _oddTxtKTO(Math.round((ret / st) * 1e8) / 1e8) + ")";
    }
    if (b.resultado === "LOSS") return Math.abs(ret) < 0.005 ? "Perdeu → L" : conferir("retorno " + _dinSHF(ret) + m);
    // PARTIAL (medido em 11/11/2026, s445): parlay ganho com perna PUSH, 30 × 2,85 × 1,87 =
    // 159,885 e a casa pagou 159,87. Só entra pelo ramo da perna anulada, que o dinheiro decide.
    if ((b.resultado === "WIN" || b.resultado === "PARTIAL") && ret > st) {
      if (b.resultado === "WIN" && b.odd > 0 && _quaseCB(ret, st * b.odd, 0.01 + 1e-9)) return "Ganhou → W (retorno " + _dinSHF(ret) + m + ")";
      // Perna anulada: a casa refaz a odd sem ela (6,934 ÷ 1,97 = 3,52 no card). O dinheiro manda.
      if ((b.pernas || []).some((p) => p.resultado === "PUSH")) {
        return "Ganhou com perna anulada → W (retorno " + _dinSHF(ret) + m + "; odd = retorno ÷ stake = " +
               _oddTxtKTO(Math.round((ret / st) * 1e8) / 1e8) + ")";
      }
    }
    return conferir("retorno " + _dinSHF(ret) + m);
  }

  // Sub-posição com N apostas juntadas (s445): a regra de cima roda em CADA aposta, e o bilhete só
  // ganha resultado quando todas dizem o mesmo. O dinheiro é a soma; nenhuma conta nova decide.
  function _resultadoGrupoCB(b) {
    const m = b.moeda ? " " + b.moeda : "";
    const vs = b.apostas.map((a) => _resultadoCB(Object.assign({}, b, a, {
      apostas: null,
      pernas: (b.pernas || []).map((p, i) => Object.assign({}, p, { resultado: (a.pernas && a.pernas[i] || {}).resultado })),
    })));
    const r = vs.map((v) => (/→ ([WLV])\b/.exec(v) || [])[1] || "?");
    const n = b.apostas.length;
    const ret = _retornoCB(b);
    if (new Set(r).size === 1 && r[0] !== "?" && ret != null) {
      if (r[0] === "L") return "Perdeu → L";
      if (r[0] === "V") return "Retorno = stake (" + _dinSHF(b.stake) + m + ", as " + n + " apostas anuladas) → V";
      return "Ganhou → W (retorno " + _dinSHF(ret) + m + ", soma das " + n + " apostas; odd = retorno ÷ stake = " +
             _oddTxtKTO(Math.round((ret / b.stake) * 1e4) / 1e4) + ")";
    }
    const ver = Array.from(new Set(vs)).slice(0, 3).join(" | ");
    return "result " + (b.resultado || "(vazio)") + " · as " + n + " apostas não fecham o mesmo resultado (" + ver +
           ") (a conferir — não liquidar automaticamente)";
  }

  function formatTicketCB(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");
    const dev = _dhKTO(_dataEventoCB(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dcol = typeof b.colocada === "number" ? _dhKTO(new Date(b.colocada * 1000).toISOString()) : "";
    if (dcol) L.push("Data (colocação): " + dcol);
    _linhaCarimbo(L, b.colocada, b.moeda);
    L.push("Stake: " + _dinSHF(b.stake));
    _linhaMoeda(L, b.moeda);
    L.push("Status: " + _resultadoCB(b));
    L.push("Status (API): state=" + String(b.estado || "(vazio)") + " · result=" + String(b.resultado || "(vazio)") +
           " · type=" + String(b.tipoApi || "(vazio)") + " · posição=" + String(b.posicao || "(vazia)"));
    if (b.consolidadas > 1) {
      L.push("Apostas juntadas: " + b.consolidadas + " (a casa mostra num card só: mesmas seleções, stake e retorno somados," +
             " odd = média ponderada pela stake)");
    } else if (b.apostasNaPosicao > 1) L.push("Apostas na posição (casa): " + b.apostasNaPosicao + " (sem amostra — a conferir)");

    const pernas = b.pernas || [];
    const n = pernas.length;
    // Grupos por JOGO. No `SAME_GAME_PARLAY` cada perna leva a odd do SEU grupo (o Criar Aposta
    // daquele jogo), e a odd do bilhete é o produto dos grupos: 3,52 × 1,97 = 6,934 (medido).
    const grupos = _gruposCB(b);
    const nbb = grupos.filter((g) => g.length > 1).length;
    if (_bbCB(b) && grupos.length === 1 && n > 1) L.push("Tipo: Criar Aposta / mesmo jogo (" + n + " seleções; a odd é a do conjunto)");
    else if (n === 1) L.push("Tipo: Simples");
    else if (n > 1) {
      L.push("Tipo: Múltipla (" + n + " seleções em " + grupos.length + " jogos" +
             (_bbCB(b) && nbb ? "; " + nbb + " deles em Criar Aposta, com a odd do conjunto do jogo" : "") + ")");
    }

    const juntou = b.consolidadas > 1;
    if (b.odd > 0) {
      L.push("Odd: " + _oddTxtKTO(juntou ? Math.round(b.odd * 1e4) / 1e4 : b.odd));
      if (juntou && b.oddMax > b.oddMin) {
        L.push("Odd de cada aposta (casa): de " + _oddTxtKTO(b.oddMin) + " a " + _oddTxtKTO(b.oddMax) + " (a do bilhete é a média ponderada)");
      }
    } else L.push("Odd: (a casa não informou — deixe a odd VAZIA; não use o produto das pernas nem zero)");
    if (b.aberta && b.stake > 0 && b.odd > 0) {
      // Juntadas: a soma do que cada aposta paga, não stake × odd arredondada.
      const pot = juntou && b.retornoPotencial > 0 ? b.retornoPotencial : Math.round(b.stake * b.odd * 100) / 100;
      L.push("Retorno potencial (se ganhar): " + _dinSHF(pot) + (b.moeda ? " " + b.moeda : ""));
    }

    L.push("Seleções:");
    for (const p of pernas) {
      const bits = [(p.mercado || "(mercado sem nome)") + ":", p.selecao || "(seleção sem nome)"];
      // Na aberta a casa já marca perna decidida (WIN com o jogo encerrado), mas o bilhete não
      // está: o estado da perna vai em linha própria, nunca no colchete que a IA lê como resultado.
      if (!b.aberta && p.resultado) bits.push("[perna " + (_PERNA_CB[p.resultado] || p.resultado) + "]");
      L.push("- " + bits.join(" "));
      const ctx2 = [];
      ctx2.push("Jogo: " + (p.jogo || "(a casa não informou)"));
      if (p.liga) ctx2.push("Liga: " + p.liga + (p.pais ? " (" + p.pais + ")" : ""));
      ctx2.push("Esporte: " + (p.esporte || p.esporteChave || "(a casa não informou — deduza pela liga)"));
      const ini = typeof p.inicio === "number" ? _dhKTO(new Date(p.inicio * 1000).toISOString()) : "";
      if (ini) ctx2.push("Início: " + ini);
      L.push("    " + ctx2.join(" · "));
      if (b.aberta && p.resultado) L.push("    Estado da perna (casa): " + p.resultado);
      if (n > 1 && p.odd != null) {
        const g = grupos.find((x) => x.indexOf(p) >= 0) || [p];
        if (_bbCB(b) && g.length > 1) {
          // Só quando a múltipla tem OUTROS jogos: no Criar Aposta puro a odd já é a do bilhete.
          if (grupos.length > 1) L.push("    Odd do Criar Aposta deste jogo (não é da perna): " + _oddTxtKTO(p.odd));
        } else L.push("    Odd da perna: " + _oddTxtKTO(p.odd));
      }
    }
    return L.join("\n");
  }

  // Pernas agrupadas por jogo (`eventoId`), na ordem da casa.
  function _gruposCB(b) {
    const m = new Map();
    for (const p of (b.pernas || [])) {
      const k = p.eventoId || ("?" + m.size);
      if (!m.has(k)) m.set(k, []);
      m.get(k).push(p);
    }
    return Array.from(m.values());
  }

  async function roboCBPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;
    // A janela de dias corta pela LIQUIDAÇÃO (é por ela que a casa filtra a lista); aberta nunca.
    const quando = (b) => (typeof b.liquidada === "number" ? b.liquidada : b.colocada) || 0;

    const processar = () => {
      const todos = Array.from(cbById.values()).sort((a, b) => quando(b) - quando(a));
      for (const b of todos) {
        const cod = String(b.id || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }
        usados.add(cod);
        const dt = quando(b) * 1000;
        const passou = !b.aberta && dt > 0 && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        if (passou) { travado = true; return; }
        blocos.push(formatTicketCB(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
      }
    };

    // Rodada nova começa do zero (lição da s393, DEX Sport). `desde` = a janela de dias: o
    // inject não pede detalhe de posição que liquidou antes dela (uma chamada por posição).
    cbById.clear();
    cbFimReal = false;
    try { window.postMessage({ __sharpenupCBReq: true, desde: ctx.cutoff }, "*"); } catch (e) {}
    await sleep(400);

    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !cbFimReal && voltas < 1200) {
      voltas++;
      await sleep(500);
      // Os bilhetes só chegam no fim (detalhe + evento de todos): a atividade é medida pelas
      // RESPOSTAS, que o inject reporta a cada página e a cada lote de detalhes.
      const atividade = cbById.size + cbRespostas;
      if (atividade > ultTotal) { ultTotal = atividade; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 60000) break;   // 60 s parado, sem fim real → desiste
    }
    await sleep(400);
    processar();
    console.log("[SharpenUp] Cloudbet: " + blocos.length + " bilhete(s) · cbById=" + cbById.size +
                " · hook=" + cbHookVivo + " · respostas=" + cbRespostas + " · fimReal=" + cbFimReal +
                " · semToken=" + cbSemToken + (cbErro ? " · erro=" + cbErro : ""));
    return blocos;
  }

  // ── BetNacional modo API (passivo + replay por janelas de datas) ──────────────
  // Formata 1 bilhete lido do /api/v2/all-bets (agrupado por ticket_id pelo bnc_inject) no
  // bloco de texto que a IA lê — com o marcador "[Código: …]" das outras casas passivas.
  //
  // Mapeamentos VALIDADOS cruzando o JSON com o card renderizado (recon s227):
  //   • dinheiro em STRING com ponto decimal, em reais ("150.00") — o inject já converteu.
  //   • `header_return` de bilhete PENDENTE é retorno POTENCIAL (card "Retorno R$ 135,00"
  //     com o jogo por começar) → aqui vira "Retorno potencial:", nunca ganho (VaideBet).
  //   • `total_odd` vem ARREDONDADA em 3 casas (4.144; real 4.14375): no W a odd sai de
  //     retorno ÷ stake quando a declarada não explica o retorno até o centavo.
  //   • `created_at`/`event_date` JÁ vêm em horário local (sem Z) — card "01/08/2026, às
  //     15h40" = "2026-08-01 15:40:08". Converter de UTC aqui deslocaria a hora.
  //
  // O que NÃO é decidido aqui: o status final. O bloco leva o enum CRU (`bet_status_name` +
  // `header_result`) e uma leitura derivada do dinheiro (objetiva). Status novo nunca vira
  // W/L por chute — a CASA_BETNACIONAL.md faz o de-para; perna sobe `return_type_id` cru.

  const _abertaBNC = (t) => t.statusId === 0;
  // Odd sem truncar (só tira ruído de float), decimal com vírgula — igual às outras casas.
  const _oddTxtBNC = (x) => (x == null || !isFinite(x)) ? "" : String(Math.round(x * 1e8) / 1e8).replace(".", ",");

  // Datas da casa JÁ vêm locais ("2026-08-01 15:40:08" / "2026-08-01T17:30:00") →
  // reformata por regex, sem Date/fuso (converter de UTC pularia a hora).
  function _dhBNC(s) {
    const m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?/.exec(String(s || ""));
    if (!m) return "";
    return m[3] + "/" + m[2] + "/" + m[1] + " " + m[4] + ":" + m[5] + ":" + (m[6] || "00");
  }

  // Concilia odd × dinheiro (mesma régua da KTO). As duas fontes erram em direções opostas:
  //   • `total_odd` é arredondada em 3 casas pela casa (4.144 × R$200 = 828,80 ≠ pago 828,75);
  //   • o retorno é arredondado ao centavo (1.857 × R$300 = 557,10 exato → declarada vence).
  // Critério: a declarada vence SE explicar o retorno até o centavo; senão o dinheiro manda.
  function _conciliaBNC(retorno, stake, declarada) {
    if (declarada != null && stake > 0 && Math.abs(retorno - declarada * stake) <= 0.01) return declarada;
    return retorno / stake;
  }

  // Odd efetiva. W → retorno ÷ stake (conciliado); aberta/perdida/void → odd estrutural
  // declarada (`total_odd`) — nelas a odd não move P/L e o retorno de aberta é potencial.
  function _oddBNC(t) {
    const st = t.stake || 0, ret = t.retorno || 0;
    if (!_abertaBNC(t) && st > 0 && ret > 0 && Math.abs(ret - st) >= 0.005) return _conciliaBNC(ret, st, t.oddTotal);
    return t.oddTotal;
  }

  // Leitura derivada do DINHEIRO + `header_result` (objetiva). Enum desconhecido sobe cru.
  function _resultadoBNC(t) {
    if (_abertaBNC(t)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    if (t.statusId === 1) {
      const st = t.stake || 0, ret = t.retorno || 0;
      if (t.resultado === 1 || ret > st) return "Ganhou → W (retorno R$ " + _brl(ret) + ")";
      if (ret === 0) return "Perdeu → L";
      if (Math.abs(ret - st) < 0.005) return "Devolvida/void (retorno = stake) → V";
      return "Retorno parcial (R$ " + _brl(ret) + " · conferir HW/HL ou cashout)";
    }
    // "Cancelado" confirmado ao vivo (s228): mercado anulado pela casa devolve a stake
    // integral (card "Cancelada" · Aposta R$25 = Ganho R$25) → void. Decide pelo NOME +
    // dinheiro; cancelado SEM devolução integral segue caindo no "a conferir" abaixo.
    if (/^cancelad/i.test(t.statusNome || "")) {
      const st = t.stake || 0, ret = t.retorno || 0;
      if (st > 0 && Math.abs(ret - st) < 0.005) return "Cancelada/void (retorno = stake) → V";
    }
    return (t.statusNome || ("status " + t.statusId)) + " (a conferir — não liquidar automaticamente)";
  }

  function _tipoBNC(t) {
    const n = (t.pernas || []).length;
    return n >= 2 ? "Múltipla (" + n + " seleções)" : "Simples";
  }

  function formatTicketBNC(t) {
    const L = [];
    L.push("[Código: " + t.codigo + "]");
    const dh = _dhBNC(t.colocada);
    if (dh) L.push("Data (colocação): " + dh);
    L.push("Stake: " + _brl(t.stake));
    L.push("Status: " + _resultadoBNC(t));
    // Status CRU da API — é ele que a CASA_BETNACIONAL.md traduz. Sem isso, um enum novo
    // (cashout, cancelada) viraria chute a partir do dinheiro.
    L.push("Status (API): " + (t.statusNome || "?") + (t.resultado != null ? " · header_result=" + t.resultado : ""));
    // ABERTA: o header_return é POTENCIAL — rotulado como tal, nunca "Retorno:" seco.
    if (_abertaBNC(t) && t.retorno > 0) L.push("Retorno potencial: R$ " + _brl(t.retorno));
    const odd = _oddBNC(t);
    if (odd != null) L.push("Odd: " + _oddTxtBNC(odd));
    L.push("Tipo: " + _tipoBNC(t));
    // Super Odds — o produto de boost da casa (mercado especial com odd turbinada). No W a
    // regra global já cobre (retorno ÷ stake); o rótulo existe p/ a IA conferir na CASA §6.
    if (t.superOdds) L.push("Boost: Super Odds (odd turbinada pela casa)");
    if (t.outright) L.push("Marcação da casa: outright (vencedor de competição)");
    if (t.pagaEm) L.push("Liquidada em: " + _dhBNC(t.pagaEm));
    L.push("Seleções:");
    for (const p of (t.pernas || [])) {
      const bits = [];
      if (p.mercado) bits.push(p.mercado + ":");
      bits.push(p.selecao || "");
      if (p.specifier) bits.push("(" + p.specifier + ")");
      // Resultado da PERNA cru (return_type_id: 1/0/2/null) — de-para na CASA_BETNACIONAL §5.
      if (p.resultadoPerna != null) bits.push("[perna (API): return_type_id=" + p.resultadoPerna + "]");
      L.push("- " + bits.join(" ").trim());
      const ctx2 = [];
      if (p.casa || p.fora) ctx2.push("Jogo: " + p.casa + " x " + p.fora);
      if (p.esporte) ctx2.push("Esporte: " + p.esporte);
      if (p.liga) ctx2.push("Liga: " + p.liga);
      if (p.inicio) ctx2.push("Início: " + _dhBNC(p.inicio));
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (p.odd != null && (t.pernas || []).length > 1) L.push("    Odd da perna: " + _oddTxtBNC(p.odd));
    }
    return L.join("\n");
  }

  async function roboBNCPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      // Ordem estável: mais recente primeiro. "YYYY-MM-DD HH:MM:SS" ordena por string —
      // sem Date/fuso, pelo mesmo motivo do _dhBNC.
      const todos = Array.from(bncById.values()).sort((a, b) =>
        String(b.colocada || "").localeCompare(String(a.colocada || "")));
      for (const t of todos) {
        const cod = String(t.codigo || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }   // último já extraído
        usados.add(cod);
        // Janela de dias corta só as RESOLVIDAS (pela data de colocação, a que o card
        // mostra). Aberta nunca corta — senão uma resolvida velha interromperia antes delas.
        const dt = t.colocada ? Date.parse(String(t.colocada).replace(" ", "T")) : NaN;
        const passou = !_abertaBNC(t) && !isNaN(dt) && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketBNC(t));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }   // passou da janela → para
      }
    };

    // Pede ao bnc_inject o acumulado + arranca o replay (varre janelas de datas p/ trás).
    try { window.postMessage({ __sharpenupBNCReq: true }, "*"); } catch (e) {}
    await sleep(400);
    processar();

    // Espera o replay terminar (bncFimReal), consumindo o que for chegando. Não para no 1º
    // obstáculo: só desiste por teto depois de muitos segundos sem crescer.
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !bncFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (bncById.size > ultTotal) { ultTotal = bncById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;   // 15s parado, sem fim real → desiste
    }
    await sleep(400);
    processar();   // consome o que chegou por último
    console.log("[SharpenUp] BetNacional: " + blocos.length + " bilhete(s) · bncById=" + bncById.size +
                " · hook=" + bncHookVivo + " · respostas=" + bncRespostas + " · fimReal=" + bncFimReal);
    return blocos;
  }

  // ── Tivo modo API (passivo + replay de uma chamada) ───────────────────────────
  // Formata 1 bilhete lido do `gethistory` (normalizado pelo tv_inject) no bloco de texto que a
  // IA lê. Fiel ao que a Tivo entrega — as regras de tradução vivem em `casas/CASA_TIVO.md`:
  //   • Código = `ID` do bilhete (o "# 298710215" do card) → é o marcador de chunk e de dedup.
  //   • Data = `ActionTime` (COLOCAÇÃO — a coluna "Data" do card), epoch ms UTC → Brasília.
  //   • Odd = `Koef`, precisão COMPLETA. A tela trunca em 2 casas (208.4854 vira "208.48"),
  //     então o card não serve de fonte. No W, o dinheiro confirma: Koef × stake == retorno.
  //   • Aberta: `PossibleWin` é retorno POTENCIAL, nunca "retorno"; `WinKoef` vem null e
  //     `WinAmount` vem 0 — nenhum dos dois pode virar odd.
  //   • `Result` fora de {0,2,3} sobe CRU, marcado para conferência — nunca vira W/L por chute.

  const _abertaTV = (t) => t.status === 5 || t.resultado === 0;
  // Odd sem truncar (só tira ruído de float), decimal com vírgula.
  const _oddTxtTV = (x) => (x == null || !isFinite(x)) ? "" : String(Math.round(x * 1e8) / 1e8).replace(".", ",");
  const _numTxtTV = (x) => (x == null || !isFinite(x)) ? "" : String(x).replace(".", ",");

  // epoch ms UTC → data + hora de Brasília. Sem a conversão o bilhete pula de dia: o
  // 298710215 é 17:00:06Z, que é 14:00 em Brasília — e "14:00" é o que o card mostra.
  function _dhTV(ms) {
    const d = (typeof ms === "number" && isFinite(ms)) ? new Date(ms) : null;
    if (!d || isNaN(d)) return "";
    const p = new Intl.DateTimeFormat("pt-BR", {
      timeZone: "America/Sao_Paulo", day: "2-digit", month: "2-digit", year: "numeric",
      hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
    }).formatToParts(d);
    const g = (t) => (p.find((x) => x.type === t) || {}).value || "";
    return g("day") + "/" + g("month") + "/" + g("year") + " " + g("hour") + ":" + g("minute") + ":" + g("second");
  }

  // Data do EVENTO mais recente entre as pernas — é ela que vai para a 1ª coluna do TSV
  // (`MASTER_OUTPUT §4`: "em apostas múltiplas: usar a data da perna mais recente"). A coluna
  // "Data" do card da Tivo mostra a COLOCAÇÃO, que é outra coisa: na amostra real, 2 dos 24
  // bilhetes caem em dia diferente (o outright de F1 é colocado 22/07 para um evento em 25/07;
  // o de tênis é colocado 17/05 para 18/05). Usar a colocação gravaria os dois no dia errado.
  function _dataEventoTV(t) {
    let max = null;
    for (const i of (t.itens || [])) {
      // A oferta (`ItemType 6`) guarda o início do jogo no `OfferedOddObject`, não em
      // `Game` — que vem null. Sem esta terceira fonte, os 4 bilhetes de odd oferecida da
      // Betfast saíam SEM data de evento nenhuma, e Data é a 1ª coluna do TSV.
      const ini = i.jogo ? i.jogo.inicio
                : (i.outright ? i.outright.inicio
                : (i.oferta ? i.oferta.inicio : null));
      if (typeof ini === "number" && isFinite(ini) && (max === null || ini > max)) max = ini;
    }
    return max;
  }

  // Bônus de odd (`RiskBonusPercent`, s422, MyStake): "+5%" ao lado da Quantia no card. A casa
  // paga o percentual sobre o LUCRO PAGO da ganha e o `WinAmount` vem sem ele. Provado pelo
  // dinheiro (conta Ellen [Eu]): 4 ganhas somam R$ 248,04 fora da API, e com a ativação de
  // bônus a Caixa fecha os R$ 297,75 ao centavo. Arredonda ao centavo com a metade para cima
  // (1.149,50 × 5% = 57,475 → 57,48: só assim a soma fecha). Lucro PAGO, nunca o do Koef: com
  // perna anulada (307310722) os 3% saem de 310,40. Perdida, void e cashout: zero (sem amostra).
  function _bonusOddTV(t) {
    const st = t.stake || 0, ret = t.retorno || 0, p = t.bonusOdd || 0;
    if (_abertaTV(t) || t.cashout || t.resultado !== 2 || !(p > 0) || ret - st < 0.005) return 0;
    return Math.round((ret - st) * p * 100 + 1e-6) / 100;
  }
  const _retornoTV = (t) => Math.round(((t.retorno || 0) + _bonusOddTV(t)) * 100) / 100;

  // Odd efetiva. O `Koef` é a fonte; o dinheiro só entra se o Koef NÃO explicar o retorno até
  // o centavo (é onde um boost apareceria inteiro — e é por aqui que o bônus de odd entra).
  // Nunca trunca — só escolhe a fonte.
  function _oddTV(t) {
    const st = t.stake || 0, ret = _retornoTV(t);
    if (!_abertaTV(t) && st > 0 && ret > 0 && Math.abs(ret - st) >= 0.005) {
      if (t.koef != null && Math.abs(ret - t.koef * st) <= 0.01) return t.koef;
      return ret / st;
    }
    return t.koef;
  }

  // De-para do `Result` da Tivo. Enum desconhecido NÃO vira resultado: sobe cru para conferência.
  function _resultadoTV(t) {
    if (_abertaTV(t)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    if (t.resultado !== 2 && t.resultado !== 3) {
      return "Result " + t.resultado + " (a conferir — não liquidar automaticamente)";
    }
    const st = t.stake || 0, ret = _retornoTV(t);
    const pre = t.cashout ? "Cash Out · " : "";
    if (t.resultado === 3 || ret === 0) return pre + "Perdeu → L";
    if (Math.abs(ret - st) < 0.005) return pre + "Devolvida/void (retorno = stake) → V";
    if (ret > st) return pre + "Ganho → W (retorno " + _dinTV(t, ret) + ")";
    return pre + "Retorno parcial (" + _dinTV(t, ret) + " · conferir HW/HL ou cashout)";
  }

  function _tipoTV(t) {
    const itens = t.itens || [];
    const n = itens.length;
    // Odd oferecida: a casa conta UMA perna (`Items.length === 1`) e o card diz "Simples",
    // mas por dentro são N seleções do MESMO evento — é bet builder. Sem este rótulo a IA
    // classificaria como aposta simples e perderia as outras seleções da descrição
    // (`MASTER_ESPORTES` / regra dos múltiplos: bet builder fica com o esporte do jogo).
    const of = itens.find((i) => i.oferta && (i.oferta.selecoes || []).length);
    if (of) return "Aposta turbinada da casa (bet builder — " + of.oferta.selecoes.length +
                   " seleções do mesmo evento)";
    if (t.sistema) return "Sistema (" + n + " seleções)";
    if (n >= 2) return "Múltipla (" + n + " seleções)";
    if (n === 1) return "Simples";
    return "";
  }

  // O nome do mercado pode vir com placeholder do motor: "{p1_r} quarto - Total de pontos" +
  // FinalPosition.p1 = 3 → "3º quarto - Total de pontos". Sem isso vaza template cru para a IA.
  // Placeholder que não soubermos preencher fica como está (não inventamos rótulo).
  function _mercadoTV(i) {
    let m = String(i.mercado || "");
    if (i.p1 != null) m = m.replace(/\{p1_r\}/g, i.p1 + "º");
    return m.replace(/\s+/g, " ").trim();
  }

  // `Result` por perna. O `1` = ANULADA/DEVOLVIDA (void), confirmado pelo DINHEIRO na conta
  // da Betfast (s211), não por dedução — a `CASA_TIVO §5` carregava esse enum como "natureza
  // não confirmada" desde a s196. Prova, no bilhete 295698756:
  //     perna 1.95 (Result 1) + perna 2.67 (Result 2) → Koef 5,2065 (as duas)
  //     mas WinKoef = 2,67 (só a que valeu) e WinAmount = 151 × 2,67 = 403,17 AO CENTAVO.
  // A casa recalculou o bilhete sem a perna void. A odd efetiva sai da régua global
  // (`retorno ÷ stake`), que o `_oddTV` já aplica quando o Koef não explica o retorno.
  // `6` = MEIA DERROTA (s392, MyStake): duas pernas de handicap asiático partido conferidas
  // contra o placar (−0,25 no empate · +0,75 perdendo por 1). A tela pinta de vermelho, igual
  // à derrota cheia; só a API distingue. O P/L vem do bilhete, isto é só a descrição da perna.
  const _RESULT_PERNA_TV = { 0: "pendente", 1: "anulada/devolvida", 2: "ganhou", 3: "perdeu", 6: "meia derrota" };

  // Dinheiro na moeda que o BILHETE informa (`CurrencySTR`), a convenção do `_dinJB` (s391).
  // A GoldenBet (s435) é a 1ª casa da família com conta em dólar: "R$" fixo punha rótulo
  // errado na frente da IA. Real (`BRL`, `R$` ou vazio) sai exatamente como sempre — é o que
  // mantém byte a byte o bloco da Tivo, Betfast, Faz1bet e MyStake e o hash do `bloco_visto`.
  function _dinTV(t, v) {
    const m = _moedaNaoReal(t && t.moeda);
    return m ? _brl(v) + " " + m : "R$ " + _brl(v);
  }

  function formatTicketTV(t) {
    const L = [];
    L.push("[Código: " + t.id + "]");
    // Esqueleto: a casa devolveu só o identificador. Sai NOMEADO em vez de virar um bloco
    // mudo ("Status: Result undefined" + "Seleções:" vazio) que a IA tentava adivinhar. O
    // marcador acima fica de propósito: é por ele que a conferência de cobertura cobra o
    // bilhete de volta e manda reprocessar, em vez de o bilhete sumir da contagem (s198).
    if (t.status == null && t.resultado == null && !(t.itens || []).length) {
      L.push("SEM DETALHE — a casa devolveu só o identificador deste bilhete.");
      L.push("NÃO extraia esta aposta: recapture. Não invente stake, odd, data nem resultado.");
      return L.join("\n");
    }
    // Primeiro a data que vale para o TSV (evento mais recente), depois a colocação — que é a
    // que o card mostra e serve de contexto/ordem, nunca de coluna Data.
    const dev = _dhTV(_dataEventoTV(t));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dh = _dhTV(t.colocada);
    if (dh) L.push("Data (colocação): " + dh);
    if (t.stake != null) L.push("Stake: " + _dinTV(t, t.stake));
    _linhaMoeda(L, t.moeda);
    // Em conta de outra moeda, o carimbo decide o DIA DA COTAÇÃO no servidor (s391); em real
    // não escreve nada. `colocada` é epoch em ms (`ActionTime`), o carimbo pede segundos.
    _linhaCarimbo(L, typeof t.colocada === "number" ? t.colocada / 1000 : null, t.moeda);
    L.push("Status: " + _resultadoTV(t));
    // Enum CRU da API — é ele que a CASA_TIVO.md traduz. Sem isso, um estado novo (cashout,
    // recusado, meio-ganho) viraria chute a partir do dinheiro.
    L.push("Status (API): Status=" + t.status + " · Result=" + t.resultado);
    const odd = _oddTV(t);
    if (odd != null) L.push("Odd: " + _oddTxtTV(odd));
    const tipo = _tipoTV(t);
    if (tipo) L.push("Tipo: " + tipo);
    if (_abertaTV(t) && t.potencial != null) L.push("Retorno potencial: " + _dinTV(t, t.potencial));
    if (t.bonus) L.push("Marcação da casa: aposta com bônus (IsBonus)");
    const bo = _bonusOddTV(t);
    if (bo > 0) {
      L.push("Bônus de odd da casa: +" + _numTxtTV(Math.round(t.bonusOdd * 10000) / 100) + "% sobre o lucro = " +
             _dinTV(t, bo) + " (já somado ao retorno do Status; a odd é retorno ÷ stake)");
    }
    // FREEBET (`TicketType 3`, s392): a aposta INTEIRA foi com dinheiro da casa. O rótulo é o
    // mesmo que a Superbet já emite para freebet parcial, para a regra global de freebet ler
    // UM rótulo só. O `Stake:` acima continua cheio — quem desconta é a regra, nunca a IA.
    if (t.tipoBilhete === 3 && t.stake != null) {
      L.push("Freebet incluído: " + _brl(t.stake) + " (dinheiro real = stake − freebet)");
    }
    if (t.cashout) L.push("Marcação da casa: cashout (CashOut) — conferir valor no card");

    // Sinal para a IA classificar Múltipla × Bet Builder pelo MASTER_ESPORTES, sem que o
    // rótulo "Tipo" (que é o da casa) minta.
    const itens = t.itens || [];
    if (itens.length >= 2) {
      const jogos = new Set(itens.map((i) => i.jogo ? (i.jogo.casa + "|" + i.jogo.fora) : ("outright:" + i.id)));
      if (jogos.size === 1) L.push("Mesmo jogo: as " + itens.length + " seleções são do mesmo evento");
    }

    L.push("Seleções:");
    for (const i of itens) {
      // ── Odd oferecida (`ItemType 6`): bet builder promocional da casa ──────────
      // A perna vem com Game/Market/Position/Sport todos null; tudo que a IA precisa está
      // no OfferedOddObject. Sem este ramo o bloco saía "- [perdeu]" e nada mais — 4 dos
      // 50 bilhetes da Betfast (8%), e a IA teria de inventar esporte e descrição.
      // Os rótulos vêm em INGLÊS porque o `language: 33` do pedido não alcança este objeto;
      // avisamos explicitamente para a IA não tratá-los como mercado desconhecido.
      if (i.oferta) {
        const o = i.oferta;
        const cab = ["Aposta turbinada da casa (odd oferecida)"];
        if (o.jogo) cab.push("— " + o.jogo);
        L.push("- " + cab.join(" ") + " [" + (_RESULT_PERNA_TV[i.resultado] || ("Result " + i.resultado + " — a conferir")) + "]");
        L.push("    ⚠ Rótulos desta oferta vêm em inglês (a casa não traduz este bloco).");
        const ctxO = [];
        if (o.esporte) ctxO.push("Esporte: " + o.esporte);
        const ligaO = [o.regiao, o.campeonato].filter(Boolean).join(" / ");
        if (ligaO) ctxO.push("Liga: " + ligaO);
        if (o.inicio) ctxO.push("Início: " + _dhTV(o.inicio));
        if (ctxO.length) L.push("    " + ctxO.join(" · "));
        for (const s of (o.selecoes || [])) {
          const p = [];
          if (s.mercado) p.push(s.mercado + ":");
          p.push(s.selecao || "");
          if (s.odd != null) p.push("@ " + _oddTxtTV(s.odd));
          L.push("    • " + p.join(" ").replace(/\s+/g, " ").trim());
        }
        // A odd do bilhete é o `Koef` (já emitido acima). O produto das sub-seleções NÃO
        // bate com ele (6,4237 contra 9,51): a oferta tem preço negociado pela casa, e os
        // campos internos `RealPrice`/`CalcPrice` divergem entre si. Não emitimos nenhum
        // deles para não dar à IA uma segunda odd concorrente.
        continue;
      }
      const bits = [];
      if (i.outright) {
        // Outright: `Game` é null e o Market.Name é lixo interno do motor.
        if (i.outright.nome) bits.push(i.outright.nome + ":");
        bits.push(i.outright.selecao || i.selecao || "");
      } else {
        const m = _mercadoTV(i);
        if (m) bits.push(m + ":");
        bits.push(i.selecao || "");
        // `hisminus: true` INVERTE o sinal da linha (s392, BACKLOG 4.0b). Provado na tela da
        // MyStake — `h: -0.75, hisminus: true` aparece como `Escolher: 2 (0.75)` e
        // `h: -0.75, hisminus: false` como `1 (-0.75)` — e pelo resultado que a casa deu em
        // três pernas que só a leitura invertida explica (meia derrota em −0,25 no 2:2;
        // meia derrota em +0,75 perdendo por 1; vitória em +3,5 com 7×8 faltas). Sem isto a
        // descrição gravava o handicap de sinal trocado, sem erro nenhum.
        // (Linha 0 com `hisminus` vira −0, e `String(-0)` já é "0": não precisa de guarda.)
        if (i.linha != null) {
          const ln = i.hisminus ? -i.linha : i.linha;
          bits.push("(linha " + _numTxtTV(ln) + ")");
        }
      }
      const rp = _RESULT_PERNA_TV[i.resultado];
      bits.push("[" + (rp || ("Result " + i.resultado + " — a conferir")) + "]");
      L.push("- " + bits.join(" ").replace(/\s+/g, " ").trim());

      const ctx2 = [];
      if (i.jogo && (i.jogo.casa || i.jogo.fora)) ctx2.push("Jogo: " + i.jogo.casa + " - " + i.jogo.fora);
      if (i.esporte) ctx2.push("Esporte: " + i.esporte);
      const liga = [i.regiao, i.campeonato].filter(Boolean).join(" / ");
      if (liga) ctx2.push("Liga: " + liga);
      const ini = i.jogo ? i.jogo.inicio : (i.outright ? i.outright.inicio : null);
      if (ini) ctx2.push("Início: " + _dhTV(ini));
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      // Placar do jogo. NÃO emitimos Team1Score/Team2Score: eles são a estatística do mercado
      // (escanteios, cartões), e sairiam no bloco parecendo placar.
      if (i.placar) L.push("    Placar: " + i.placar);
      if (i.odd != null && itens.length > 1) L.push("    Odd da perna: " + _oddTxtTV(i.odd));
    }
    return L.join("\n");
  }

  async function roboTVPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      // Mais recente primeiro (é a ordem do card), para o corte da janela cair no lugar certo.
      const todos = Array.from(tvById.values()).sort((a, b) => (b.colocada || 0) - (a.colocada || 0));
      for (const t of todos) {
        const cod = String(t.id || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }   // último já extraído
        usados.add(cod);
        // A janela de dias corta só as RESOLVIDAS (pela colocação, que é a data do card).
        // Aberta nunca corta — senão uma resolvida velha interromperia antes delas.
        const dt = t.colocada;
        const passou = !_abertaTV(t) && typeof dt === "number" && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketTV(t));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    // Pede o acumulado + arranca o replay. NÃO mandamos `dias`: o filtro `from`/`to` é do
    // servidor e cortaria também as ABERTAS antigas (aposta colocada há 60 dias com jogo
    // amanhã). Como a conta inteira vem numa chamada só, é mais barato e mais seguro trazer
    // tudo e deixar a janela para o corte acima, que sabe preservar aberta.
    // Vai para o topo E para os iframes: o inject que interessa está no frame do sportsbook v4
    // (mesma origem), e postMessage do topo não desce sozinho para os filhos.
    const pedir = () => {
      const msg = { __sharpenupTVReq: true };
      try { window.postMessage(msg, "*"); } catch (e) {}
      for (let i = 0; i < window.frames.length && i < 24; i++) {
        try { window.frames[i].postMessage(msg, "*"); } catch (e) {}
      }
    };
    pedir();
    await sleep(400);
    processar();

    // Espera o fim autoritativo, consumindo o que chegar. Não para no 1º obstáculo: só desiste
    // por teto depois de muitos segundos sem crescer.
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !tvFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (tvById.size > ultTotal) { ultTotal = tvById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;
    }
    await sleep(400);
    processar();
    // A consulta tem teto e a lista da casa não tem "mostrar mais": `len == Count` significa
    // "encheu", não "acabou". O inject varre para trás por `to` e resolve sozinho — o toast
    // aqui é só para os dois desfechos que o operador precisa saber.
    // Nada é dito quando houve outro freio (janela de dias / stopId): aí o corte é nosso.
    if (tvTetoSuspeito && !travado) {
      if (tvAlemDoTeto) {
        toastLocal("A lista da casa para no teto, mas a captura foi além dele pela API: " +
                   tvById.size + " bilhetes no total — mais do que a tela mostra.", true);
      } else if (!tvTetoResolvido) {
        // A varredura não concluiu (rede caiu, teto de janelas). Não afirmar cobertura.
        toastLocal("Atenção: a casa devolveu " + tvById.size + " bilhetes, no limite da consulta, " +
                   "e não deu para conferir se há histórico mais antigo. Rode de novo antes de " +
                   "considerar o período fechado.", false);
      }
    }
    console.log("[SharpenUp] Tivo/Betfast: " + blocos.length + " bilhete(s) · tvById=" + tvById.size +
                " · hook=" + tvHookVivo + " · respostas=" + tvRespostas + " · fimReal=" + tvFimReal +
                " · teto=" + tvTetoSuspeito + " · resolvido=" + tvTetoResolvido + " · alemDoTeto=" + tvAlemDoTeto);
    return blocos;
  }

  // ── VaideBet + Esportiva (Altenar/BIA) ────────────────────────────────────────
  // Formata 1 bilhete lido de `/WidgetReports/widgetExpandedBetHistory` (parseado pelo
  // vb_inject) no bloco de texto que a IA lê. Serve as DUAS casas do motor: elas dividem
  // gateway, endpoint, enum e formato de campo — só o `integration` do corpo difere
  // (`vaidebet` × `esportiva`). Fiel ao que o card renderiza:
  //   • Código = `id` (o "ID:" do rodapé do card) — chave de dedup e do `[Código:]`.
  //   • Data do TSV = `eventDate` mais recente (UTC→Brasília). A colocação (`createdDate`)
  //     vai junto, como contexto: nas abertas do reconhecimento os dois campos caem em DIAS
  //     diferentes (colocada 26/07 para jogo em 27/07), e usar a colocação gravaria errado.
  //   • Odd = `totalOdds`, JÁ boostada (o riscado do card é `preBoostedPrice`, truncado na
  //     tela). No W vale a regra global (retorno ÷ stake); as duas concordam nesta casa.
  //   • ABERTA (`status:0`): `totalWin` é retorno POTENCIAL e vem preenchido — lê-lo como
  //     realizado transformaria toda aposta em aberto em vitória fantasma.
  //   • `status` fora de {0,1,2} sobe CRU, marcado para conferência — nunca vira W/L.

  const _abertaVB = (b) => b && b.status === 0;
  const _oddTxtVB = (x) => (x == null || !isFinite(x)) ? "" : String(Math.round(x * 1e8) / 1e8).replace(".", ",");

  // O payload não traz o NOME do esporte, só o id. Mapa ancorado no que foi confirmado
  // contra a tela; id fora do mapa sobe cru (a IA + o `casas/CASA_*.md` da casa finalizam
  // pelo evento).
  //
  // ⚠️ O rótulo TEM de ser o valor oficial do `MASTER_ESPORTES_2026` — a IA copia o que
  // está escrito aqui. No 1º lote real eu tinha escrito "Beisebol" (sinônimo, não o valor
  // oficial) e o banco saiu com as duas grafias: 3 linhas "Beisebol" + 1 "Baseball", que o
  // sistema conta como esportes DIFERENTES. O oficial é `Baseball` (`MASTER_ESPORTES §Baseball`,
  // onde BEISEBOL aparece como sinônimo de entrada, nunca como saída).
  //
  // O `12` entrou na s303, provado por DOIS eixos independentes na Estrela Bet, nenhum deles
  // dedução a partir do nome do time: (a) toda seleção com `sportTypeId:12` traz `sportId:67`,
  // e a própria API da casa nomeia esse id — `GetHighlights` devolve `{"id":67,"name":"Basquete"}`
  // (assim como 66=Futebol e 76=Beisebol, que batem com os `sportTypeId` 1 e 13 já mapeados);
  // (b) as 8 seleções da amostra são basquete real (WNBA, LNBP, CIBACOPA, FIBA Asia), com
  // mercados de basquete (`1º tempo - total Mais de 83.5`, `Handicap (+11.5)`).
  //
  // ⚠ `Basquete` ≠ `eBasket` (`MASTER_ESPORTES §Regra Crítica — Basquete vs eBasket`). O risco
  // seria a casa enfiar basquete VIRTUAL no mesmo id; ela não o faz — `E-Basquete` é sport
  // próprio no menu dela, ao lado de `Basquete`. Sem amostra de eBasket, isso fica declarado
  // como limite no `CASA_ESTRELABET §9`, não escondido.
  //
  // s310 — o mapa deixou de crescer de bilhete em bilhete: a PRÓPRIA casa publica a ponte,
  // sem login. `GET /api/widget/GetAllSports` (o mesmo host/query do resto do motor) devolve
  // os 25 esportes com os TRÊS campos no mesmo objeto — `{typeId, id, name}`, ex.
  // `{"typeId":4,"id":68,"name":"Tênis"}`. Não é dedução por nome de time nem por mercado: é
  // a casa dizendo como ela mesma chama o id. `GetSportMenu` e `GetClickableSportMenu`
  // devolvem a mesma lista, e ela bate com o menu que o operador vê na tela.
  //
  // Só entram aqui os ids cujo nome na casa casa **1:1 com valor oficial do
  // `MASTER_ESPORTES_2026`**. Os outros 9 que a casa oferece (`6` Sinuca · `7` Automobilismo ·
  // `11` Boxe · `18` Floorball · `23` Futsal · `31` Cricket · `34` Tênis de mesa · `43` Biatlo ·
  // `82` Rugby League) seguem CRUS de propósito: nenhum deles tem valor oficial no MASTER, e
  // batizá-los aqui seria criar taxonomia por conta própria — decisão de MASTER, não de casa.
  // O `7` é o caso que mais engana: "Automobilismo" NÃO é `F1` (o oficial cobre só a F1).
  //
  // ⚠️ Dois ids em que a casa usa SINÔNIMO e o mapa traduz para o oficial — é a diferença
  // entre uma coluna e duas: `13` a casa chama de "Beisebol" e o oficial é `Baseball`;
  // `318` ela chama de "E-Footbal" (eFootball/FIFA) e o oficial é `eSoccer`. O `317` vem
  // com TAB literal no nome (`"E-sports +\t\t"`) — mais uma da família da s303; mapeado,
  // o TAB nunca chega ao bloco.
  const _ESPORTE_VB = {
    1: "Futebol", 4: "Tênis", 5: "Rugby", 9: "Dardos", 12: "Basquete", 13: "Baseball",
    14: "Ciclismo", 15: "Golf", 16: "Hóquei", 17: "Handebol", 19: "Vôlei",
    20: "Futebol Americano", 35: "Badminton", 40: "MMA", 317: "E-Sports", 318: "eSoccer",
  };

  // `sportTypeId 300` NÃO é esporte — é a gaveta de **aposta especial** da casa, e mapeá-la
  // para qualquer esporte estaria errado em metade dos bilhetes. Medido nas 16 seleções que a
  // conta tem (s310): todas em `sportId 115` / `champId 61714` / `catId 1365` (uma gaveta só),
  // `marketName === eventName` em 100% (o evento É a campanha), e o conteúdo mistura CS2
  // (`BLAST Open Fall 2026`, `Keyd Stars vs Fluxo | FURIA vs LOUD`) com futebol (`Libertadores
  // Hoje 🔥`, `Copa do Brasil - Sábado (01/08)`) — uma delas se chama literalmente
  // `Especiais Copa do Brasil | 05/08`. O `115` não aparece em nenhum dos menus de esporte.
  // Por isso ele sai NOMEADO como especial (não como "id não mapeado"): o esporte real está
  // no evento, e é a IA que o resolve de lá.
  const _ESPECIAL_VB = 300;

  const _RESULT_PERNA_VB = { 0: "pendente", 1: "ganhou", 2: "perdeu" };

  // Nome vindo do dicionário da casa, higienizado para o BLOCO. Não é cosmética: o dicionário
  // deste motor entrega TAB literal dentro do nome do time — medido na Estrela Bet (s303),
  // `"Real Sociedad vs. RCD Espanyol\t\t"` e `"RCD Espanyol\t\t"`, e o próprio menu dela traz
  // `"E-sports +\t\t"`. O TAB é o SEPARADOR DE COLUNA do TSV (`MASTER_OUTPUT`): a IA copia
  // nome próprio verbatim (é isso que o gate de fidelidade da s302 assume), então um TAB
  // copiado para a coluna Descrição empurra Stake/Odd/Resultado uma casa à direita e o
  // `parse_tsv` lê o código do bilhete no lugar do resultado — a família do bug da s193.
  //
  // A linha "- " das seleções já colapsava espaço por outro motivo (juntar rótulo + nome);
  // isto estende a mesma higiene aos campos que saíam crus. Colapsa QUALQUER corrida de
  // espaço em branco em um espaço só e apara as pontas — as irmãs têm nome com espaço final
  // (`"Náutico vs. Ceará "`) e passam a sair aparadas, que é o certo.
  const _limpoVB = (s) => String(s == null ? "" : s).replace(/\s+/g, " ").trim();

  // ISO UTC ("2026-07-26T17:34:39.79Z") → epoch ms. Data inválida vira null (nunca 0, que
  // viraria 01/01/1970 no bloco).
  function _msVB(iso) {
    if (!iso) return null;
    const t = Date.parse(String(iso));
    return isFinite(t) ? t : null;
  }

  // epoch ms UTC → data + hora de Brasília. Sem converter, o bilhete pula de dia: o
  // 5232943733 é 01:55Z do dia 26, que é 22:55 do dia 25 em Brasília — e é isso que o card mostra.
  function _dhVB(ms) {
    const d = (typeof ms === "number" && isFinite(ms)) ? new Date(ms) : null;
    if (!d || isNaN(d)) return "";
    const p = new Intl.DateTimeFormat("pt-BR", {
      timeZone: "America/Sao_Paulo", day: "2-digit", month: "2-digit", year: "numeric",
      hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
    }).formatToParts(d);
    const g = (t) => (p.find((x) => x.type === t) || {}).value || "";
    return g("day") + "/" + g("month") + "/" + g("year") + " " + g("hour") + ":" + g("minute") + ":" + g("second");
  }

  // Data do EVENTO mais recente entre as seleções (`MASTER_OUTPUT §4`).
  function _dataEventoVB(b) {
    let max = null;
    for (const s of (b.selections || [])) {
      const t = _msVB(s && s.eventDate);
      if (t != null && (max === null || t > max)) max = t;
    }
    return max;
  }

  // Odd efetiva. `totalOdds` é a fonte (já contém o boost); o dinheiro só entra se a odd
  // declarada NÃO explicar o retorno até o centavo. Nunca trunca — só escolhe a fonte.
  function _oddVB(b) {
    const dec = (typeof b.totalOdds === "number" && isFinite(b.totalOdds)) ? b.totalOdds : null;
    if (_abertaVB(b)) return dec;
    const st = b.totalStake || 0, ret = b.totalWin || 0;
    // Cashout que NÃO devolveu a stake é W, e no W a odd é o dinheiro (`MASTER_RESULTADO §5.6`:
    // odd = cashout ÷ stake). Manter a `totalOdds` aqui gravaria a odd que a aposta TERIA se
    // tivesse ido até o fim — no `5339889186`, 1,5 no lugar de 0,8498: um P/L de +R$1,67 onde
    // o real é −R$0,50. Quando o cashout devolve a stake exata o desfecho é V, e aí a odd
    // exibida é que vale — por isso este ramo exige a diferença.
    if (_CASHOUT_VB.has(b.status) && st > 0) {
      const co = _valorCashoutVB(b);
      if (co > 0 && Math.abs(co - st) >= 0.005) return co / st;
      return dec;
    }
    if (b.status === 1 && st > 0 && ret > 0) {
      if (dec != null && Math.abs(ret - dec * st) <= 0.01) return dec;
      return ret / st;
    }
    return dec;
  }

  // ANULADA. Enum próprio da casa, provado na s285 contra os cards da Esportiva: os 4 bilhetes
  // com `status: 8` da conta trazem `totalWin == totalStake` (30/30 · 100/100 · 124/124 · 1/1),
  // a SELEÇÃO também vem em 8, e a faixa do card diz ANULADA. Detalhe que engana: a tela lista
  // esses bilhetes dentro do filtro **Ganho** (`statuses:[1,8]`), não num filtro de anuladas.
  const _VOID_VB = new Set([8]);

  // CASHOUT. Provado ao vivo na s310, na conta, por três eixos que se fecham:
  //   (a) o filtro **Cashout** da própria tela manda `statuses:[4,18]` e devolve EXATAMENTE
  //       estes três bilhetes, nenhum a mais — `5341163017`/18 · `5339901091`/18 ·
  //       `5339889186`/4 (a mesma medição que já estava no `CASA_ESPORTIVA §5.2` como lista
  //       de filtros; faltava a amostra);
  //   (b) cada um dos três cards estampa a faixa azul **CASHOUT**;
  //   (c) o dinheiro só fecha assim: o `5339889186` GANHOU a perna a odd 1,5 (pagaria 5,00)
  //       e recebeu R$ 2,83 — menos que a própria stake. Nenhum outro desfecho faz isso.
  //
  // ⚠️ A ARMADILHA: `cashOutValue` e `partialCashOut` vêm **ZERO** nos três. O valor
  // encerrado mora em `totalWin`. Quem procurar cashout por aqueles dois campos conclui que a
  // casa não tem cashout — e era exatamente por isso que o ramo do `pre` ("Cash Out · ") nunca
  // disparava e o `4` subia sem resultado.
  //
  // O que NÃO está provado: a diferença entre o `4` e o `18`. A conta inteira de 2026 tem
  // três cashouts (um `4`, dois `18`), e nessa amostra todo `18` veio com `totalWin` igual à
  // stake e o `4` com valor menor — o que é pouco para batizar. Não precisa: quem decide o
  // desfecho é a régua financeira do `MASTER_RESULTADO §5.1.2/§5.6`, que olha o VALOR, não o
  // enum. O enum cru continua saindo no bloco para o dia em que houver amostra.
  const _CASHOUT_VB = new Set([4, 18]);

  // Valor efetivamente encerrado no cashout. `cashOutValue`/`partialCashOut` só entram se um
  // dia vierem preenchidos; hoje a fonte é o `totalWin` (ver a armadilha acima).
  const _valorCashoutVB = (b) =>
    (b.cashOutValue > 0) ? b.cashOutValue
      : (b.partialCashOut > 0) ? b.partialCashOut
        : (b.totalWin || 0);

  // Família ABERTA — o array que a própria tela envia na aba "Aberto". Aqui o `totalWin` é
  // retorno POTENCIAL, e lê-lo como realizado é a vitória fantasma que esta casa quase
  // produziu (`CASA_VAIDEBET §5`).
  //
  // ⚠️ Na s310 a rede de segurança logo abaixo trocou de lado, e a troca não é cosmética.
  // Ela testava a lista de PROCESSADOS (`[1,8,2,4,18]`); ao batizar o `4` e o `18` como
  // cashout, os cinco passaram a ser interceptados antes — e a rede virou **código morto**,
  // sem nenhum teste ficar vermelho por isso (foi o harness da s310 que a pegou, por
  // tabela). Testando a família ABERTA em vez da processada, ela volta a cobrir o que
  // sempre quis cobrir: um enum **novo**, que a casa ainda não usava e que por definição
  // não está em lista nenhuma. O `17` segue sem liquidar, que é o limite que importa.
  const _ST_ABERTA_VB = new Set([0, 10, 3, 20, 17]);

  function _resultadoVB(b) {
    if (_abertaVB(b)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    const st = b.totalStake || 0, ret = b.totalWin || 0;
    // Cashout: a conta do reconhecimento não tinha nenhum, então o campo nunca foi visto
    // preenchido. Se vier, o desfecho é marcado e o valor sai na linha própria — quem aplica
    // a regra (cashout = stake → V · ≠ stake → W com odd = cashout ÷ stake) é a IA com o MASTER.
    const pre = (b.cashOutValue > 0 || b.partialCashOut > 0) ? "Cash Out · " : "";

    // Cashout ANTES do ramo genérico: a régua é o valor encerrado, não o enum (`MASTER_RESULTADO
    // §5.1.2` cashout = stake → V · `§5.6` cashout ≠ stake → W com odd = cashout ÷ stake).
    // Sai com o desfecho já resolvido porque a conta é global e determinística — deixá-la para
    // a IA era o que mantinha o `5339889186` sem resultado, em `aguardando` para sempre.
    if (_CASHOUT_VB.has(b.status)) {
      const co = _valorCashoutVB(b);
      if (st > 0 && Math.abs(co - st) < 0.005) {
        return "Cash Out pelo valor da stake (status " + b.status + ") → V · odd = a exibida";
      }
      if (st > 0 && co > 0) {
        return "Cash Out (status " + b.status + ") · encerrada por R$ " + _brl(co) +
               " → W · Odd = cashout ÷ stake = " + _oddTxtVB(co / st);
      }
      return "Cash Out (status " + b.status + ") sem valor encerrado legível " +
             "(a conferir — não liquidar automaticamente)";
    }

    if (_VOID_VB.has(b.status)) {
      if (st > 0 && Math.abs(ret - st) < 0.005) return pre + "Anulada/void (stake devolvido) → V";
      // Enum de anulada com dinheiro que NÃO fecha: nunca visto. Some do automático em vez de
      // inventar meia-liquidação — o enum sozinho não manda no P/L.
      return pre + "status " + b.status + " (anulada pelo enum, mas retorno R$ " + _brl(ret) +
             " ≠ stake R$ " + _brl(st) + " — a conferir, não liquidar automaticamente)";
    }

    if (b.status !== 1 && b.status !== 2) {
      // Rede de segurança para o PRÓXIMO enum. Retorno igual à stake num bilhete já processado
      // é devolução, venha o enum que vier — é a mesma régua financeira do `MASTER_RESULTADO
      // §5.1.2`, e `V` não move P/L, então errar aqui custa uma linha neutra. Deliberadamente
      // NÃO existe atalho equivalente para W/L: retorno zero com perna ganha existe nesta casa
      // (o `status 7` do 5310191599) e viraria "perdeu" por dedução.
      if (!_ST_ABERTA_VB.has(b.status) && st > 0 && Math.abs(ret - st) < 0.005) {
        return pre + "Devolvida/void (retorno = stake · status " + b.status +
               " ainda não batizado) → V";
      }
      return "status " + b.status + " (a conferir — não liquidar automaticamente)";
    }
    if (b.status === 2) return pre + "Perdeu → L";
    if (ret === 0) return pre + "status 1 (ganha) com retorno ZERO — a conferir, não liquidar automaticamente";
    if (Math.abs(ret - st) < 0.005) return pre + "Devolvida/void (retorno = stake) → V";
    if (ret > st) return pre + "Ganho → W";
    return pre + "Retorno parcial (R$ " + _brl(ret) + " · conferir HW/HL ou cashout)";
  }

  function _tipoVB(b) {
    const sels = b.selections || [];
    if (sels.length >= 2) return "Múltipla (" + sels.length + " seleções)";
    const s = sels[0];
    if (s && s.isBetBuilder) {
      const n = (s.bbOdds || []).length;
      return "Bet Builder (mesmo jogo · " + (n || 1) + " seleções)";
    }
    return sels.length === 1 ? "Simples" : "";
  }

  function _esporteVB(b) {
    const s = (b.selections || [])[0];
    const id = s ? s.sportTypeId : null;
    if (id == null) return "";
    if (id === _ESPECIAL_VB) {
      return "aposta ESPECIAL da casa (sportTypeId 300 — não é esporte; o esporte real está " +
             "no nome do evento/mercado)";
    }
    const nome = _ESPORTE_VB[id];
    return nome ? nome + " (sportTypeId " + id + ")"
                : "sportTypeId " + id + " (a conferir — id não mapeado no arquivo da casa)";
  }

  function formatTicketVB(b) {
    const L = [];
    L.push("[Código: " + b.id + "]");

    const dev = _dhVB(_dataEventoVB(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    const dco = _dhVB(_msVB(b.createdDate));
    if (dco) L.push("Data (colocação): " + dco);

    if (b.totalStake != null) L.push("Stake: R$ " + _brl(b.totalStake));
    L.push("Status: " + _resultadoVB(b));
    // Enum CRU da casa — é ele que a CASA_VAIDEBET.md traduz. Sem isso, um estado novo
    // (cashout, anulado, meio-ganho) viraria chute a partir do dinheiro.
    L.push("Status (API): status=" + b.status);

    const odd = _oddVB(b);
    if (odd != null) L.push("Odd: " + _oddTxtVB(odd));
    const tipo = _tipoVB(b);
    if (tipo) L.push("Tipo: " + tipo);
    const esp = _esporteVB(b);
    if (esp) L.push("Esporte: " + esp);

    // Dinheiro: o de uma ABERTA é POTENCIAL e sai com esse rótulo, nunca como "Retorno".
    if (_abertaVB(b)) {
      const pot = (b.remainingTotalWin != null) ? b.remainingTotalWin : b.totalWin;
      if (pot != null) L.push("Retorno potencial: R$ " + _brl(pot));
    } else if (_CASHOUT_VB.has(b.status)) {
      // No cashout o "Ganho total" do card é o valor ENCERRADO, não o prêmio da aposta. Com o
      // rótulo "Retorno:" a IA aplicaria a régua do W normal sobre a odd exibida; o rótulo
      // próprio impede isso e diz de onde veio o número.
      const co = _valorCashoutVB(b);
      if (co) L.push("Valor do Cash Out: R$ " + _brl(co) + " (encerrada pelo apostador — " +
                     "não é o retorno cheio da aposta)");
    } else if (_VOID_VB.has(b.status) && b.totalWin) {
      // Na ANULADA o "Ganho total" do card é a DEVOLUÇÃO do stake, não prêmio. Chamá-lo de
      // "Retorno" faria a IA aplicar a régua do W (retorno ÷ stake) e gravar odd 1,00 no lugar
      // da odd exibida, que é a que o `MASTER_RESULTADO §5.1.2` manda manter no V.
      L.push("Devolução do stake: R$ " + _brl(b.totalWin) + " (aposta anulada — não é ganho)");
    } else if (b.totalWin) {
      L.push("Retorno: R$ " + _brl(b.totalWin));
    }
    if (b.cashOutValue > 0) L.push("Cash Out: R$ " + _brl(b.cashOutValue) + " — aplicar a regra de cashout (não é o retorno normal)");
    if (b.partialCashOut > 0) L.push("Cash Out parcial: R$ " + _brl(b.partialCashOut));
    if (b.bonus) L.push("Marcação da casa: aposta com bônus (R$ " + _brl(b.bonus) + ")");

    // Boost: o card mostra "2.33 » 3.00" (o riscado é a odd ANTES do boost, truncada na
    // tela). Sai como marcação para a IA não confundir com a odd válida, que é a de cima.
    //
    // O "valendo" é a odd CONTRATADA (`totalOdds`), nunca a que o bloco imprime em "Odd:".
    // As duas divergem sempre que o desfecho manda o dinheiro decidir — e no cashout a
    // diferença fica absurda: o `5339889186` saía "odd antes do boost 1,3847 · valendo
    // 0,84984985", como se a casa tivesse turbinado a odd para BAIXO. O boost é um par de
    // odds contratadas (`preBoostedPrice` → `totalOdds`); a odd efetiva é outra conta.
    const s0 = (b.selections || [])[0];
    const pre = s0 && s0.boostedSelection ? s0.boostedSelection.preBoostedPrice : null;
    const contratada = (typeof b.totalOdds === "number" && isFinite(b.totalOdds)) ? b.totalOdds : odd;
    if (pre != null && contratada != null && Math.abs(pre - contratada) > 0.0001) {
      L.push("Marcação da casa: odd turbinada — odd antes do boost " + _oddTxtVB(pre) + " · valendo " + _oddTxtVB(contratada));
    }

    const sels = b.selections || [];
    if (sels.length >= 2) {
      // `_limpoVB` aqui não é enfeite: sem ele, `"Mirassol  vs. Palmeiras"` e
      // `"Mirassol vs. Palmeiras"` contariam como jogos DIFERENTES e o aviso de mesmo jogo
      // sumiria — o dicionário desta plataforma tem espaço duplo de verdade (s303).
      const jogos = new Set(sels.map((s) => _limpoVB(s.eventName) || String(s.eventId || "")));
      if (jogos.size === 1) L.push("Mesmo jogo: as " + sels.length + " seleções são do mesmo evento");
    }

    L.push("Seleções:");
    for (const s of sels) {
      const pernas = (s.bbOdds || []);
      if (pernas.length) {
        // Bet builder: `name` já traz as pernas concatenadas por " | ", mas só `bbOdds` tem o
        // status de cada uma. Emitimos perna a perna (o separador canônico do projeto é " // ",
        // e é a IA que monta a descrição — aqui a lista fica explícita, uma por linha).
        for (const p of pernas) {
          const rp = _RESULT_PERNA_VB[p.status];
          L.push("- " + [p.marketName ? p.marketName + ":" : "", p.oddName || "",
                         "[" + (rp || ("status " + p.status + " — a conferir")) + "]"]
                        .join(" ").replace(/\s+/g, " ").trim());
        }
      } else {
        const rp = _RESULT_PERNA_VB[s.status];
        L.push("- " + [s.marketName ? s.marketName + ":" : "", s.name || "",
                       "[" + (rp || ("status " + s.status + " — a conferir")) + "]"]
                      .join(" ").replace(/\s+/g, " ").trim());
      }
      const ctx2 = [];
      const jogo = _limpoVB(s.eventName);
      if (jogo) ctx2.push("Jogo: " + jogo);
      const ini = _dhVB(_msVB(s.eventDate));
      if (ini) ctx2.push("Início: " + ini);
      if (s.isLive) ctx2.push("Ao vivo");
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (s.eventScore) L.push("    Placar: " + _limpoVB(s.eventScore));
      if (s.price != null && sels.length > 1) L.push("    Odd da seleção: " + _oddTxtVB(s.price));
    }
    return L.join("\n");
  }

  async function roboVBPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      // Mais recente primeiro (é a ordem do card), para o corte da janela cair no lugar certo.
      const todos = Array.from(vbById.values())
        .sort((a, b) => (_msVB(b.createdDate) || 0) - (_msVB(a.createdDate) || 0));
      for (const b of todos) {
        const cod = String(b.id || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }   // último já extraído
        usados.add(cod);
        // A janela de dias corta só as RESOLVIDAS (pela colocação, que é o que o card mostra).
        // Aberta nunca corta — senão uma resolvida velha interromperia antes delas.
        const dt = _msVB(b.createdDate);
        const passou = !_abertaVB(b) && typeof dt === "number" && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketVB(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    // Pede o acumulado + arranca o replay das duas abas. `dias` vai junto: é ele que vira o
    // `dateFrom` das RESOLVIDAS no servidor (as abertas o inject busca com janela larga de
    // propósito — aposta antiga com jogo amanhã não pode ser cortada pelo filtro).
    const dias = Math.max(1, Math.round((Date.now() - ctx.cutoff) / 86400000));
    const pedir = () => {
      const msg = { __sharpenupVBReq: true, dias: dias };
      try { window.postMessage(msg, "*"); } catch (e) {}
      for (let i = 0; i < window.frames.length && i < 24; i++) {
        try { window.frames[i].postMessage(msg, "*"); } catch (e) {}
      }
    };
    pedir();
    await sleep(400);
    processar();

    // Espera o fim autoritativo (`isLastPage` nas duas abas), consumindo o que chegar. Não
    // para no 1º obstáculo: só desiste por teto depois de muitos segundos sem crescer.
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !vbFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (vbById.size > ultTotal) { ultTotal = vbById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;
    }
    await sleep(400);
    processar();
    console.log("[SharpenUp] VaideBet/Esportiva: " + blocos.length + " bilhete(s) · vbById=" + vbById.size +
                " · hook=" + vbHookVivo + " · respostas=" + vbRespostas + " · fimReal=" + vbFimReal);
    avisarEnumNaoMapeadoVB();
    return blocos;
  }

  // Estado que o lote trouxe e o formatador NÃO sabe traduzir. Sem este aviso o bilhete sobe
  // marcado "a conferir", a IA devolve resultado vazio, a linha nasce "aguardando" e nunca
  // resolve — foi assim que 4 anuladas (`status 8`) ficaram meses paradas até a s285.
  //
  // O aviso APONTA a linha: contar sem dizer QUAL bilhete transforma a checagem numa caça
  // manual em centenas de cards. IDs completos vão para o console (o toast vive 2,6s).
  function avisarEnumNaoMapeadoVB() {
    const porStatus = new Map();
    for (const b of vbById.values()) {
      const s = b && b.status;
      if (s === 0 || s === 1 || s === 2 || _VOID_VB.has(s) || _CASHOUT_VB.has(s)) continue;
      if (!porStatus.has(s)) porStatus.set(s, []);
      porStatus.get(s).push(String(b.id));
    }
    if (!porStatus.size) return;
    const partes = Array.from(porStatus.entries()).map(
      ([s, ids]) => "status=" + s + " em " + ids.length + " bilhete(s): " + ids.join(", "));
    console.warn("[SharpenUp] VaideBet/Esportiva · estado(s) não traduzido(s) — " + partes.join(" · "));
    const resumo = Array.from(porStatus.entries())
      .map(([s, ids]) => "status=" + s + " (" + ids.slice(0, 3).join(", ") + (ids.length > 3 ? "…" : "") + ")")
      .join(" · ");
    try {
      toastLocal("Atenção: esta casa devolveu estado que o SharpenUp ainda não traduz — " + resumo +
                 ". Esses bilhetes sobem sem resultado. IDs completos no console (F12).", false, 56);
    } catch (e) {}
  }

  // ── SportingBet (bwin / Entain) ───────────────────────────────────────────────
  // Formata 1 bilhete lido de `POST /pt-br/sports/api/mybets/betslips` (parseado pelo
  // spb_inject) no bloco de texto que a IA lê. Fiel ao que o card renderiza:
  //   • Código = `betSlipNumber` (alfanumérico de 10, sempre presente) — chave de dedup.
  //   • Data do TSV = `fixture.date` mais recente (UTC→Brasília).
  //   • Odd = `totalOdds.european`, JÁ boostada (o riscado do card é `originalOdds`).
  //   • ABERTA (`state:"Open"`): `payout` é 0 e o potencial mora em `maxPayout` /
  //     `grossPossibleWinnings` — campos SEPARADOS, ao contrário da VaideBet.
  //   • `state` fora de {Open,Won,Lost,Canceled} sobe CRU, marcado para conferência.
  const _valSPB = (o) => (o && isFinite(o.value) ? Number(o.value) : 0);
  const _abertaSPB = (b) => b && b.state === "Open";

  // ⚠️ O rótulo do esporte sai do **id**, nunca de `sport.name`. A casa escreve
  // "Beisebol" (id 23), que é SINÔNIMO DE ENTRADA do `MASTER_ESPORTES`; o valor oficial é
  // `Baseball`. A IA copia o rótulo verbatim — foi assim que a VaideBet gravou duas
  // grafias do mesmo esporte no banco (s210). Id fora do mapa sobe cru, marcado.
  //
  // Os ids 7 e 56 entraram com a Betboo (s372), que é espelho desta casa e trouxe esporte
  // que a SportingBet nunca trouxe: 4 dos 8 bilhetes da amostra caíam em "id não mapeado".
  // As duas grafias foram MEDIDAS no banco, não escolhidas pela marca (a lição da s289):
  // `Basquete` tem 17.979 bilhetes / 17 donos e `Tênis de Mesa` tem 43 / 5 donos / 3 casas,
  // as duas sem gêmea. ⚠ A casa escreve "Tênis de mesa", com `m` minúsculo.
  //
  // ✅ s375: `Tênis de Mesa` ganhou seção na `MASTER_ESPORTES_2026 §7`, então este
  // de-para grava valor CANÔNICO (a `taxonomia.py` lê os H2 da §7 como o universo do
  // que existe). A propagação mediu de quebra: os 43 bilhetes que já carregam o rótulo
  // são badminton mal classificado pela IA — este de-para, que é determinístico por
  // sportId, é a única fonte confiável dele hoje.
  const _ESPORTE_SPB = { 4: "Futebol", 7: "Basquete", 23: "Baseball", 56: "Tênis de Mesa" };

  // ⚠️ Nomes de PROMOÇÃO que a casa põe no lugar do mercado. "BIG ODD" e "Múltiplas
  // Aumentadas" chegam em `market.name`, mas não são mercado: o mercado real vive em
  // `option.name` ("Kevin Viveros tem 2 ou mais chutes no gol"). Copiar `market.name`
  // jogaria todo bilhete turbinado em `Outros` — e turbinada aqui é o padrão, não a exceção.
  const _PROMO_SPB = new Set(["BIG ODD", "Múltiplas Aumentadas", "Odds Turbinadas", "Super Odds"]);

  const _RESULT_PERNA_SPB = { Open: "pendente", Won: "ganhou", Lost: "perdeu", Canceled: "anulada" };

  // ⚠️ AccaBoost — o boost de MÚLTIPLA, que vive em `promoTokens`, no nível do BILHETE.
  // NÃO confundir com o `priceBoostData` tratado mais abaixo, que é boost de odd por
  // SELEÇÃO. São dois mecanismos diferentes e podem coexistir.
  //
  // Amostra veio da Betboo (s372), espelho desta casa; a SportingBet não tinha nenhuma.
  // Está em 3 dos 8 bilhetes da conta, e o card estampa "Promoção usada ⚡ +5% Múltipla+".
  //
  // ⚠️ E o card NÃO mostra os dois números como equivalentes: com o boost ele TROCA o
  // rótulo de "Possíveis ganhos" para **"Ganhos melhorados"** e **RISCA** o valor sem
  // boost. Medido no 20RTRWRSKY: `R$ 2.595,92` riscado ao lado de `R$ 2.715,67`, e a conta
  // fecha exata (`maxPayout 2595,92 + WinningsBoost 119,75 = BoostedWinnings 2715,67`).
  // Logo o potencial que VALE é o com boost, e o `maxPayout` é o riscado — a mesma leitura
  // que a odd pré-boost já recebe. Emitir o riscado como valor subestimaria o potencial.
  //
  // Em bilhete perdido a casa manda `BoostedWinnings: 0` e nem cria `WinningsBoost`: o
  // token continua lá (a promoção foi usada) e só não há dinheiro para declarar.
  //
  // NÃO DECIDE dinheiro de bilhete GANHO: não há amostra de W com AccaBoost, então a odd
  // segue saindo da régua global (`retorno ÷ stake` em `_oddSPB`), que fecha certo tanto
  // se o boost vier somado no `payout` quanto se for creditado à parte.
  function _accaBoostSPB(b) {
    for (const t of (b.promoTokens || [])) {
      if (String(t && t.tokenType) !== "AccaBoost") continue;
      const itens = {};
      const lista = (t.additionalInformation && t.additionalInformation.informationItems) || [];
      for (const i of lista) { if (i && i.key != null) itens[i.key] = i.value; }
      const ratio = Number(itens.AccaBoostRatio);
      const ganhos = Number(itens.BoostedWinnings);
      const acrescimo = Number(itens.WinningsBoost);
      return {
        // `0.0500` → `5`. Arredonda porque 0.05 × 10000 dá 500.00000000000006 em float.
        pct: isFinite(ratio) ? Math.round(ratio * 10000) / 100 : null,
        ganhos: isFinite(ganhos) && ganhos > 0 ? ganhos : null,
        acrescimo: isFinite(acrescimo) && acrescimo > 0 ? acrescimo : null,
      };
    }
    return null;
  }

  // Data do EVENTO mais recente entre as seleções (`MASTER_OUTPUT §4`). `_msVB`/`_dhVB`
  // são reusados de propósito: converter ISO-UTC para America/Sao_Paulo é regra GLOBAL,
  // não localização de casa (`CLAUDE.md`: cálculo é global, localização é da casa).
  function _dataEventoSPB(b) {
    let max = null;
    for (const s of (b.bets || [])) {
      const t = _msVB(s && s.fixture && s.fixture.date);
      if (t != null && (max === null || t > max)) max = t;
    }
    return max;
  }

  // Odd efetiva. `totalOdds.european` é a fonte (já contém o boost); o dinheiro só entra se
  // a odd declarada NÃO explicar o retorno até o centavo. Nunca trunca — só escolhe a fonte.
  function _oddSPB(b) {
    const dec = (b.totalOdds && isFinite(b.totalOdds.european)) ? Number(b.totalOdds.european) : null;
    if (_abertaSPB(b)) return dec;
    const st = _valSPB(b.stake), ret = _valSPB(b.payout);
    if (b.state === "Won" && st > 0 && ret > 0) {
      if (dec != null && Math.abs(ret - dec * st) <= 0.01) return dec;
      return ret / st;
    }
    return dec;
  }

  function _resultadoSPB(b) {
    if (_abertaSPB(b)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    const st = _valSPB(b.stake), ret = _valSPB(b.payout);
    const pre = (b.isEarlyPayout || (b.earlyPayoutInformation && b.earlyPayoutInformation.autoCashoutTriggered))
      ? "Cash Out · " : "";
    // Anulada: a casa tem estado próprio (`Canceled`, com `cancellationReason`). Registrado
    // desde o 1º dia por causa da Esportiva (s285), onde o enum de anulada existia havia
    // meses e, por não estar traduzido, deixava a linha presa em "aguardando" para sempre.
    if (b.state === "Canceled") return pre + "Anulada/void (stake devolvido) → V";
    if (b.state === "Lost") return pre + "Perdeu → L";
    if (b.state === "Won") {
      if (ret === 0) return pre + "state Won com retorno ZERO — a conferir, não liquidar automaticamente";
      if (Math.abs(ret - st) < 0.005) return pre + "Devolvida/void (retorno = stake) → V";
      if (ret > st) return pre + "Ganho → W";
      return pre + "Retorno parcial (R$ " + _brl(ret) + " · conferir HW/HL ou cashout)";
    }
    return "state " + b.state + " (a conferir — não liquidar automaticamente)";
  }

  function _tipoSPB(b) {
    const n = (b.bets || []).length;
    if (b.slipType === "Combo" || n >= 2) return "Múltipla (" + n + " seleções)";
    return n === 1 ? "Simples" : "";
  }

  function _esporteSPB(b) {
    const s = (b.bets || [])[0];
    const id = s && s.sport ? s.sport.id : null;
    if (id == null) return "";
    const nome = _ESPORTE_SPB[id];
    return nome ? nome + " (sportId " + id + ")"
                : "sportId " + id + " · a casa chama de «" + ((s.sport && s.sport.name) || "") +
                  "» (a conferir — id não mapeado no arquivo da casa)";
  }

  function formatTicketSPB(b) {
    const L = [];
    L.push("[Código: " + b.betSlipNumber + "]");

    const dev = _dhVB(_dataEventoSPB(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    // ⚠️ `conclusionDateUtc` MENTE: é a data em que a aposta foi COLOCADA, não a conclusão.
    // Prova medida na conta: o bilhete 20PSJ4C9B6 tem "conclusão" 24/08 18:28 e o jogo é
    // 24/08 20:00 — uma conclusão não pode ser anterior ao evento.
    const dco = _dhVB(_msVB(b.conclusionDateUtc));
    if (dco) L.push("Data (colocação): " + dco);

    if (b.stake) L.push("Stake: R$ " + _brl(_valSPB(b.stake)));
    L.push("Status: " + _resultadoSPB(b));
    // Enum CRU da casa — é ele que a CASA_SPORTINGBET.md traduz. Sem isso, um estado novo
    // viraria chute a partir do dinheiro.
    L.push("Status (API): state=" + b.state);

    const odd = _oddSPB(b);
    if (odd != null) L.push("Odd: " + _oddTxtVB(odd));
    const tipo = _tipoSPB(b);
    if (tipo) L.push("Tipo: " + tipo);
    const esp = _esporteSPB(b);
    if (esp) L.push("Esporte: " + esp);

    const sels = b.bets || [];
    const s0 = sels[0];
    const mkt = (s0 && s0.market && s0.market.name) || "";
    if (mkt && _PROMO_SPB.has(mkt)) {
      // Promoção não é mercado: sai como marcação, e a linha "Mercado:" NÃO é emitida —
      // a categoria tem de ser derivada da descrição da seleção.
      L.push("Marcação da casa: promoção «" + mkt + "» — este NÃO é o mercado; o mercado " +
             "real está na descrição da seleção");
    } else if (mkt && sels.length === 1) {
      L.push("Mercado: " + mkt);
    }

    // Dinheiro: o de uma ABERTA é POTENCIAL e sai com esse rótulo, nunca como "Retorno".
    //
    // ⚠️ Com AccaBoost o `maxPayout` é o número RISCADO no card, não o que vale — ver o
    // bloco do `_accaBoostSPB`. O potencial declarado só perde para o boost quando o boost
    // é MAIOR: assim um token sem dinheiro (bilhete perdido manda `BoostedWinnings: 0`)
    // nunca rebaixa o valor que a casa exibe.
    const acca = _accaBoostSPB(b);
    let potRiscado = null;
    if (_abertaSPB(b)) {
      const declarado = _valSPB(b.maxPayout) || _valSPB(b.grossPossibleWinnings);
      let pot = declarado;
      if (acca && acca.ganhos != null && acca.ganhos > declarado) { pot = acca.ganhos; potRiscado = declarado; }
      if (pot) L.push("Retorno potencial: R$ " + _brl(pot));
    } else if (_valSPB(b.payout)) {
      L.push("Retorno: R$ " + _brl(_valSPB(b.payout)));
    }

    if (b.isFreeBet) L.push("Marcação da casa: aposta grátis (freebet) — o stake não saiu do saldo");
    if (b.isEditBet) L.push("Marcação da casa: aposta editada (Edit Bet)");

    // AccaBoost: a promoção existe, então ela é dita — a Cota declarada não a inclui, e sem
    // esta linha a IA não tem como saber que o retorno não sai de `stake × odd`.
    if (acca) {
      const p = [];
      p.push("Marcação da casa: promoção de múltipla (AccaBoost" +
             (acca.pct != null ? " +" + String(acca.pct).replace(".", ",") + "%" : "") + ")");
      if (potRiscado != null) p.push("o card RISCA o potencial sem boost (R$ " + _brl(potRiscado) + ")");
      else if (acca.ganhos != null) p.push("ganhos com boost R$ " + _brl(acca.ganhos));
      if (acca.acrescimo != null) p.push("acréscimo R$ " + _brl(acca.acrescimo));
      p.push("a Cota declarada NÃO inclui o boost");
      L.push(p.join(" — ").replace(" — a Cota", " · a Cota"));
    }

    // Boost: o card mostra "1.98 » 2.50" (o riscado é a odd ANTES do boost). Sai como
    // marcação para a IA não confundir com a odd válida, que é a de cima.
    const od = s0 && s0.optionBetDetails;
    const preOdd = (od && od.isPriceBoost && od.priceBoostData && od.priceBoostData.originalOdds)
      ? od.priceBoostData.originalOdds.european : null;
    if (preOdd != null && odd != null && Math.abs(preOdd - odd) > 0.0001) {
      L.push("Marcação da casa: odd turbinada — odd antes do boost " + _oddTxtVB(preOdd) +
             " · valendo " + _oddTxtVB(odd));
    }

    if (sels.length >= 2) {
      const jogos = new Set(sels.map((s) => String((s.fixture && s.fixture.name) || "")));
      if (jogos.size === 1) L.push("Mesmo jogo: as " + sels.length + " seleções são do mesmo evento");
    }

    L.push("Seleções:");
    for (const s of sels) {
      const rp = _RESULT_PERNA_SPB[s.state];
      const mk = (s.market && s.market.name) || "";
      const op = (s.option && s.option.name) || "";
      // Na perna, o rótulo de promoção também é ruído: a descrição útil é a da opção.
      const rotulo = (mk && !_PROMO_SPB.has(mk)) ? mk + ": " + op : op;
      L.push("- " + (rotulo + " [" + (rp || ("state " + s.state + " — a conferir")) + "]").replace(/\s+/g, " ").trim());
      const ctx2 = [];
      if (s.fixture && s.fixture.name) ctx2.push("Jogo: " + s.fixture.name);
      const ini = _dhVB(_msVB(s.fixture && s.fixture.date));
      if (ini) ctx2.push("Início: " + ini);
      if (s.competition && s.competition.name) ctx2.push("Competição: " + s.competition.name);
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (s.cancellationReason) L.push("    Anulada pela casa: " + s.cancellationReason);
      if (s.odds && isFinite(s.odds.european) && sels.length > 1) L.push("    Odd da seleção: " + _oddTxtVB(s.odds.european));
    }
    return L.join("\n");
  }

  async function roboSPBPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      // Mais recente primeiro (é a ordem do card), para o corte da janela cair no lugar certo.
      const todos = Array.from(spbById.values())
        .sort((a, b) => (_msVB(b.conclusionDateUtc) || 0) - (_msVB(a.conclusionDateUtc) || 0));
      for (const b of todos) {
        const cod = String(b.betSlipNumber || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }   // último já extraído
        usados.add(cod);
        // A janela de dias corta só as RESOLVIDAS (pela colocação, que é o que o card
        // mostra). Aberta nunca corta — senão uma resolvida velha interromperia antes delas.
        // Aqui o corte é obrigatoriamente do content: o corpo desta casa não tem filtro de data.
        const dt = _msVB(b.conclusionDateUtc);
        const passou = !_abertaSPB(b) && typeof dt === "number" && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketSPB(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    const pedir = () => {
      const msg = { __sharpenupSPBReq: true };
      try { window.postMessage(msg, "*"); } catch (e) {}
      for (let i = 0; i < window.frames.length && i < 24; i++) {
        try { window.frames[i].postMessage(msg, "*"); } catch (e) {}
      }
    };
    pedir();
    await sleep(400);
    processar();

    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !spbFimReal && voltas < 600) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (spbById.size > ultTotal) { ultTotal = spbById.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 15000) break;
    }
    await sleep(400);
    processar();
    const _nomeSPB = ctx.nomeCasa || "SportingBet";
    console.log("[SharpenUp] " + _nomeSPB + ": " + blocos.length + " bilhete(s) · spbById=" + spbById.size +
                " · hook=" + spbHookVivo + " · respostas=" + spbRespostas + " · abortos=" + spbAbortos +
                " · fimReal=" + spbFimReal);
    avisarEstadoNaoMapeadoSPB(_nomeSPB);
    return blocos;
  }

  // ── Lottu (NGBras) ────────────────────────────────────────────────────────────
  // Formata 1 bilhete lido de `GET /bet` + `GET /bet/{_id}` (o inject já anexou `events`).
  //
  // ⚠️ A ARMADILHA DESTA CASA, e ela é pior que a da VaideBet: `return_value` e
  // `gross_return_value` são o retorno **POTENCIAL**, em TODA linha — inclusive nas
  // perdidas. Medido nos 152 bilhetes da conta (s290): 114 de 114 perdidas trazem o campo
  // preenchido, e em 114 de 114 ele é exatamente `stake × odd`. O card repete isso
  // ("Retorno R$ 125,00" numa aposta que perdeu). Lê-lo como dinheiro recebido viraria
  // lucro em 3 de cada 4 linhas. **Nesta casa só o `status` decide W/L; dinheiro não é régua.**
  //
  // ⚠️ A SEGUNDA ARMADILHA, medida na s371: o BOOST é pago POR FORA dos dois campos de
  // retorno. `return_value` e `gross_return_value` trazem `stake × odd` NUA; o extra vive
  // sozinho em `promotions.odds_boost.value`, e o card soma os dois ("Aposta R$ 100,00 ·
  // Bônus R$ 184,50 · Retorno R$ 922,50" para odd 7,38 com +25%). Ler só `return_value`
  // faz o bilhete GANHO pagar menos do que pagou — e o erro é invisível, porque a linha
  // fica internamente coerente (`stake × odd` bate exato). Medido na conta do Feca:
  // 6 ganhos com boost, R$ 1.170,93 que nunca chegaram ao P/L, e a Caixa acusou
  // R$ 1.124,58 de divergência contra o saldo real da casa.
  const _valLT = (x) => (isFinite(x) ? Number(x) : 0);
  const _abertaLT = (b) => b && b.status === "OPEN";

  // O boost, quando existe. `percentage` e `value` medidos: 25% e 50% nesta conta.
  function _boostLT(b) {
    const bo = b && b.promotions && b.promotions.odds_boost;
    if (!bo) return null;
    const pct = _valLT(bo.percentage), val = _valLT(bo.value);
    if (pct <= 0 && val <= 0) return null;
    return { pct: pct, val: val };
  }

  // O retorno de verdade. ⚠️ `odds_boost.value` é POTENCIAL como todo dinheiro desta casa:
  // vem preenchido na PERDIDA também (medido, 2 de 2). Só entra no dinheiro em `WON` —
  // somá-lo fora dali repetiria, com o bônus, o erro que o topo deste bloco evita com o
  // `return_value`.
  function _retornoLT(b) {
    const base = _valLT(b && b.return_value);
    const bst = (b && b.status === "WON") ? _boostLT(b) : null;
    return base + (bst ? bst.val : 0);
  }

  const _RESULT_PERNA_LT = { OPEN: "pendente", WON: "ganhou", LOST: "perdeu",
                             CANCELED: "anulada", VOID: "anulada", REFUNDED: "devolvida" };

  // Data do EVENTO mais recente entre as seleções. Só existe no detalhe — bilhete sem
  // `events` não tem coluna Data, e é isso que o bloco precisa dizer em voz alta.
  function _dataEventoLT(b) {
    let max = null;
    for (const e of (b.events || [])) {
      const t = _msVB(e && (e.event_date || (e.event && e.event.date)));
      if (t != null && (max === null || t > max)) max = t;
    }
    return max;
  }

  function _resultadoLT(b) {
    if (_abertaLT(b)) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    const st = _valLT(b.value), ret = _retornoLT(b);
    const pre = (_valLT(b.cashout_value) > 0) ? "Cash Out · " : "";
    if (b.status === "LOST") return pre + "Perdeu → L";
    if (b.status === "CANCELED" || b.status === "VOID" || b.status === "REFUNDED")
      return pre + "Anulada/void (stake devolvido) → V";
    if (b.status === "WON") {
      if (Math.abs(ret - st) < 0.005) return pre + "Devolvida/void (retorno = stake) → V";
      if (ret > st) return pre + "Ganho → W";
      return pre + "status WON com retorno " + _brl(ret) + " ≤ stake — a conferir, não liquidar automaticamente";
    }
    return "status " + b.status + " (a conferir — não liquidar automaticamente)";
  }

  // ⚠️ `events_qty` NÃO basta para decidir o tipo nesta casa, e a regra é anterior à
  // captura — está em `CASA_LOTTU §2.2` desde a s41, escrita a partir do print: a Lottu
  // vende **Desafios**, que são condições COMBINADAS sobre o mesmo jogo, empacotadas como
  // "Simples de X". O `&` na resposta é o que as denuncia ("PALMEIRAS PARA GANHAR UM DOS
  // TEMPOS & MAIS DE 2.5 GOLS" = duas condições). Pelo `MASTER_APOSTAS`, isso é Bet
  // Builder → Múltipla. Olhar só a estrutura da API classificaria tudo como Simples.
  // ⚠️ O CRIADOR DE APOSTAS (`is_custom_bet`) é uma SEGUNDA forma de bilhete, que o
  // formatador do Desafio não conhecia — apareceu na conta em 13/09/2026 e derrubou três
  // coisas de uma vez, porque a perna dele NÃO tem `answer`:
  //   • a descrição saía VAZIA (`e.answer || ""`) — medido: 11 de 11 custom bets nasceram
  //     no banco com `Mercado Especial - REVISAR`, 100%;
  //   • o JOGO sumia junto: o evento é esportivo de verdade (`__t: "Soccer"`) e traz
  //     `home_team`/`away_team`, NÃO o `question` do Desafio;
  //   • a odd da perna é a do CONJUNTO repetida em cada seleção (7,3779 nas três do
  //     `8410665`), e imprimi-la por perna convida a IA a multiplicar — é o
  //     "odd de conjunto ≠ odd de perna" do CLAUDE.md.
  // O mercado vem em CAMPOS SEPARADOS (`type`, `time`, `header`, `name`, `team`). Subimos
  // os campos CRUS: quem traduz rótulo é a IA com o `MASTER_APOSTAS`, e inventar um de-para
  // aqui criaria um segundo dicionário fora do MASTER.
  function _pernaCustomLT(e) {
    const p = [];
    if (e.type) p.push(String(e.type));
    if (e.header) p.push(String(e.header));
    if (e.name != null && String(e.name) !== "") p.push(String(e.name));
    if (e.team && e.team !== "NONE") p.push("time: " + String(e.team));
    if (e.time) p.push(String(e.time));
    return p.join(" · ");
  }

  function _descPernaLT(e) {
    if (e && e.answer) return String(e.answer);
    const cru = _pernaCustomLT(e || {});
    if (!cru) return "";
    return cru + " (campos CRUS do Criador de Apostas — traduzir pelo MASTER_APOSTAS; " +
           "a casa não manda a frase pronta neste formato)";
  }

  const _jogoLT = (ev) => (ev && ev.question) ||
    ((ev && ev.home_team) ? (ev.home_team + " x " + (ev.away_team || "")) : "");

  // Todas as pernas no MESMO evento? É o que separa Criador de Apostas (mesmo jogo) de
  // múltipla de jogos diferentes — e o `MASTER_APOSTAS` trata os dois de formas distintas.
  function _mesmoJogoLT(evs) {
    const ids = new Set((evs || []).map((e) => String((e.event && e.event._id) || "")));
    return ids.size === 1 && !ids.has("");
  }

  function _tipoLT(b) {
    const evs = b.events || [];
    const n = evs.length || _valLT(b.events_qty);
    if (n >= 2) {
      if (b.is_custom_bet && _mesmoJogoLT(evs))
        return "Múltipla (Criador de Apostas · " + n + " seleções no MESMO jogo)";
      return "Múltipla (" + n + " seleções)";
    }
    const cond = evs.reduce((acc, e) => acc + String((e && e.answer) || "").split("&").length - 1, 0);
    if (n === 1 && cond > 0) return "Múltipla (Desafio · " + (cond + 1) + " condições no mesmo jogo)";
    return n === 1 ? "Simples" : "";
  }

  function formatTicketLT(b) {
    const L = [];
    L.push("[Código: " + b.code + "]");

    const dev = _dhVB(_dataEventoLT(b));
    if (dev) L.push("Data (evento mais recente): " + dev);
    else L.push("Data (evento mais recente): NÃO DISPONÍVEL — o detalhe deste bilhete não " +
                "chegou (a lista da casa não traz seleção); usar a colocação e conferir na casa");
    const dco = _dhVB(_msVB(b.created_at));
    if (dco) L.push("Data (colocação): " + dco);

    if (b.value != null) L.push("Stake: R$ " + _brl(_valLT(b.value)));
    L.push("Status: " + _resultadoLT(b));
    L.push("Status (API): status=" + b.status);

    const bst = _boostLT(b);
    const stake = _valLT(b.value);
    const odd = (b.extracted_odd != null && isFinite(b.extracted_odd)) ? Number(b.extracted_odd) : null;
    if (odd != null) L.push("Odd: " + _oddTxtVB(odd) + (bst ? " (odd BASE da casa, SEM o boost)" : ""));
    // Com boost, a odd que vale na planilha é a turbinada. No GANHO ela sai do DINHEIRO
    // (`Retorno ÷ Stake`, a regra do `MASTER_RESULTADO §7.1`), nunca de `odd × (1+pct)`:
    // `return_value` é calculado sobre a odd ARREDONDADA do card e só o dinheiro fecha
    // exato. Fora do ganho ela é potencial, como todo o resto nesta casa.
    if (bst && odd != null) {
      if (b.status === "WON" && stake > 0) {
        L.push("Odd efetiva (COM o boost de " + bst.pct + "%): " + _oddTxtVB(_retornoLT(b) / stake) +
               " — é ESTA que vale na planilha (Retorno ÷ Stake)");
      } else {
        L.push("Odd efetiva potencial (COM o boost de " + bst.pct + "%): " +
               _oddTxtVB(odd * (1 + bst.pct / 100)) + " (POTENCIAL — a aposta não ganhou)");
      }
    }
    const tipo = _tipoLT(b);
    if (tipo) L.push("Tipo: " + tipo);

    // ⚠️ No DESAFIO a casa não tem campo de esporte — só `championship` e `country`, e o
    // `__t` vale "Challenge". Declarar isso é obrigatório: sem a declaração a IA preenche a
    // coluna Esporte por conta própria, em silêncio, e ninguém descobre. No Criador de
    // Apostas o evento é esportivo de verdade e o `__t` DIZ o esporte — usar o que a casa
    // informa é sempre melhor que deduzir.
    const tipos = [...new Set((b.events || []).map((e) => (e.event && e.event.__t) || "")
                                               .filter((t) => t && t !== "Challenge"))];
    if (tipos.length) L.push("Esporte (campo __t da casa): " + tipos.join(", ") +
                             " — informado pela casa, não deduzir");
    else L.push("Esporte: não informado pela casa — deduzir do campeonato/evento abaixo");

    // Dinheiro: NUNCA "Retorno:" fora do W (ver a armadilha no topo deste bloco), e SEMPRE
    // com o boost somado dentro do W (ver a segunda armadilha).
    const ret = _retornoLT(b);
    const base = _valLT(b.return_value);
    const decomp = bst ? " (R$ " + _brl(base) + " da odd + R$ " + _brl(bst.val) +
                         " de bônus da promoção, somados pela casa no card)" : "";
    if (b.status === "WON" && ret) L.push("Retorno: R$ " + _brl(ret) + decomp);
    else if (ret) L.push("Retorno potencial: R$ " + _brl(ret) +
                         " (valor POTENCIAL — a casa preenche mesmo em aposta perdida; não é ganho)" +
                         (bst ? " — o bônus de R$ " + _brl(bst.val) + " TAMBÉM é potencial e não foi somado aqui" : ""));
    if (_valLT(b.cashout_value) > 0) L.push("Cash Out: R$ " + _brl(_valLT(b.cashout_value)) +
                                            " — aplicar a regra de cashout (não é o retorno normal)");
    if (b.using_bonus) L.push("Marcação da casa: aposta com bônus");
    if (b.is_custom_bet) L.push("Marcação da casa: aposta personalizada (Criador de Apostas / custom bet)");

    if (bst) L.push("Marcação da casa: odd turbinada (odds_boost " + bst.pct + "% · bônus R$ " +
                    _brl(bst.val) + ") — o bônus é pago POR FORA da odd, e a linha 'Retorno' acima já o inclui");

    const evs = b.events || [];
    if (!evs.length) {
      L.push("Seleções: NÃO DISPONÍVEIS neste bilhete (detalhe não carregado)");
      return L.join("\n");
    }
    // Odd de CONJUNTO: no Criador de Apostas a casa repete a odd do bilhete em cada perna.
    // Imprimi-la como "Odd da seleção" seria convite a multiplicar 7,3779 três vezes.
    const oddDeConjunto = b.is_custom_bet && evs.length > 1 &&
      evs.every((e) => e.odd != null && odd != null && Math.abs(_valLT(e.odd) - odd) < 0.02);
    if (oddDeConjunto)
      L.push("⚠️ As seleções abaixo NÃO têm odd própria: a casa repete a odd do CUPOM em " +
             "cada uma. Nunca multiplicar as pernas — a odd do bilhete é a que está em 'Odd' acima.");
    L.push("Seleções:");
    for (const e of evs) {
      const ev = e.event || {};
      const rp = _RESULT_PERNA_LT[e.status];
      // No Desafio, `answer` já vem como frase pronta ("PARA AMBOS OS TIMES MARCAREM & MAIS
      // DE 9.5 ESCANTEIOS"). No Criador de Apostas ela NÃO existe, e a perna vira campos
      // crus (ver `_descPernaLT`) — antes disso, a linha saía vazia.
      const desc = _descPernaLT(e);
      L.push("- " + (desc || "SEM DESCRIÇÃO na resposta da casa — conferir o bilhete na Lottu") +
             " [" + (rp || ("status " + e.status + " — a conferir")) + "]");
      const ctx2 = [];
      const jogo = _jogoLT(ev);
      if (jogo) ctx2.push("Jogo: " + jogo);
      const ini = _dhVB(_msVB(e.event_date || ev.date));
      if (ini) ctx2.push("Início: " + ini);
      if (ev.championship) ctx2.push("Competição: " + ev.championship);
      if (ev.country) ctx2.push("País: " + ev.country);
      // `__t` é o único campo de esporte que esta casa tem, e só existe no evento
      // esportivo de verdade — no Desafio ele vale "Challenge", que não é esporte nenhum.
      if (ev.__t && ev.__t !== "Challenge") ctx2.push("Esporte (campo __t da casa): " + ev.__t);
      if (e.is_live) ctx2.push("Ao vivo");
      if (e.is_sgp) ctx2.push("Mesmo jogo (SGP)");
      if (ctx2.length) L.push("    " + ctx2.join(" · "));
      if (e.odd != null && evs.length > 1 && !oddDeConjunto) L.push("    Odd da seleção: " + _oddTxtVB(e.odd));
      if (e.original_odd != null && e.odd != null && Math.abs(e.original_odd - e.odd) > 0.0001)
        L.push("    Marcação da casa: odd alterada — original " + _oddTxtVB(e.original_odd) +
               " · valendo " + _oddTxtVB(e.odd));
    }
    return L.join("\n");
  }

  async function roboLTPassive(ctx) {
    const blocos = [], usados = new Set();
    let travado = false;

    const processar = () => {
      const todos = Array.from(ltByCode.values())
        .sort((a, b) => (_msVB(b.created_at) || 0) - (_msVB(a.created_at) || 0));
      for (const b of todos) {
        const cod = String(b.code || "").toUpperCase();
        if (!cod || usados.has(cod)) continue;
        if (ctx.stopId && cod === ctx.stopId) { travado = true; return; }
        // Bilhete sem detalhe ainda pode chegar (o inject busca um por vez): esperar em vez
        // de emitir um bloco sem data de evento nem descrição.
        if (!Array.isArray(b.events) && !ltFimReal) continue;
        usados.add(cod);
        const dt = _msVB(b.created_at);
        const passou = !_abertaLT(b) && typeof dt === "number" && dt < ctx.cutoff && dt > ctx.pisoSanidade;
        blocos.push(formatTicketLT(b));
        ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");
        if (passou) { travado = true; return; }
      }
    };

    const dias = Math.max(1, Math.round((Date.now() - ctx.cutoff) / 86400000));
    const pedir = () => {
      const msg = { __sharpenupLTReq: true, dias: dias };
      try { window.postMessage(msg, "*"); } catch (e) {}
      for (let i = 0; i < window.frames.length && i < 24; i++) {
        try { window.frames[i].postMessage(msg, "*"); } catch (e) {}
      }
    };
    pedir();
    await sleep(400);
    processar();

    // Espera mais longa que nas outras casas de propósito: o detalhe é UMA chamada POR
    // BILHETE, sequencial. 150 bilhetes novos levam minutos, e cortar antes do `fim`
    // entregaria bilhete sem descrição.
    let voltas = 0, ultTotal = -1, ultCresceu = Date.now();
    while (!ctx.parar() && !travado && !ltFimReal && voltas < 1200) {
      voltas++;
      await sleep(500);
      processar();
      if (travado) break;
      if (ltByCode.size > ultTotal) { ultTotal = ltByCode.size; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 30000) break;
    }
    await sleep(400);
    processar();
    console.log("[SharpenUp] Lottu: " + blocos.length + " bilhete(s) · ltByCode=" + ltByCode.size +
                " · hook=" + ltHookVivo + " · respostas=" + ltRespostas + " · fimReal=" + ltFimReal);
    const semDetalhe = Array.from(ltByCode.values()).filter((b) => !Array.isArray(b.events));
    if (semDetalhe.length) {
      const ids = semDetalhe.map((b) => String(b.code));
      console.warn("[SharpenUp] Lottu · " + ids.length + " bilhete(s) sem detalhe: " + ids.join(", "));
      try {
        toastLocal("Atenção: " + ids.length + " bilhete(s) da Lottu subiram SEM as seleções " +
                   "(o detalhe não carregou) — eles vão sem data de evento nem descrição. " +
                   "Códigos no console (F12).", false, 56);
      } catch (e) {}
    }
    return blocos;
  }

  // Mesmo aviso que a família Altenar ganhou na s285, pelo mesmo motivo: estado que o
  // formatador não traduz sobe "a conferir", a IA devolve resultado vazio e a linha nasce
  // "aguardando" — sem aviso, ela fica assim para sempre. O aviso APONTA os IDs.
  function avisarEstadoNaoMapeadoSPB(nomeCasa) {
    const nome = nomeCasa || "SportingBet";
    const conhecidos = new Set(["Open", "Won", "Lost", "Canceled"]);
    const porEstado = new Map();
    for (const b of spbById.values()) {
      if (!b || conhecidos.has(b.state)) continue;
      if (!porEstado.has(b.state)) porEstado.set(b.state, []);
      porEstado.get(b.state).push(String(b.betSlipNumber));
    }
    if (!porEstado.size) return;
    const partes = Array.from(porEstado.entries()).map(([s, ids]) => "state=" + s + " em " + ids.length + " bilhete(s): " + ids.join(", "));
    console.warn("[SharpenUp] " + nome + " · estado(s) não traduzido(s) — " + partes.join(" · "));
    const resumo = Array.from(porEstado.entries())
      .map(([s, ids]) => "state=" + s + " (" + ids.slice(0, 3).join(", ") + (ids.length > 3 ? "…" : "") + ")").join(" · ");
    try {
      toastLocal("Atenção: a " + nome + " devolveu estado que o SharpenUp ainda não traduz — " + resumo +
                 ". Esses bilhetes sobem sem resultado. IDs completos no console (F12).", false, 56);
    } catch (e) {}
  }

  // ── Bet365 modo API (passivo + detalhe por rota) ──────────────────────────────
  // Formata 1 bilhete lido do /sportshistoryapi (parseado pelo b3_inject) no bloco de texto que a
  // IA lê (marcador "[Código: BR…]" das outras casas passivas → o backend split/dedupa por ele).
  // Fiel à CASA_BET365 + docs/PLANO_BET365_CAPTURA_API.md:
  //   • Código = BR (comprovante; ESTÁVEL aberta→resolvida). Sem detalhe (BR não veio) → vazio.
  //   • Data = ENCERRAMENTO: maior kickoff das pernas + folga do esporte, convertido UK→Brasília.
  //   • Resultado: RT do summary vs stake → W/L/V (cashout ≠ retorno cheio → W). Aberta = sem.
  //   • Odd fracionária ("21/20") → decimal com precisão completa (21/20 = 2,05).
  //   • Múltiplo (3+ jogos diferentes) → sinaliza o tipo p/ a IA classificar (MASTER_ESPORTES).

  // CL → esporte (âncora; a IA/CASA_BET365 finaliza a localização). eSoccer vem com CL=1 → o
  // handle "(gamer)" entre parênteses é o sinal e a IA emite o esporte próprio `eSoccer`
  // (MASTER_ESPORTES, Regra Crítica — Futebol vs eSoccer). CL=15=Dardos (liga DARTS-MODUS,
  // "Vencedor da Partida") e CL=91=Vôlei (liga VB-*, "Handicap (Pontos)") — mapeados dos payloads
  // reais da conta marloncezar01 (s180/s188). CL=10=F1/Automobilismo (liga MOTORRACING, "GP …
  // · Treino/Carro Vencedor" — F1 é esporte oficial no MASTER_ESPORTES). CL=151 ainda desconhecido.
  // CL da casa → nome canônico do `MASTER_ESPORTES §4`. Só entra CL com nome JÁ canônico: se o
  // esporte não existir no MASTER, mapear aqui abriria a regra de propagação (3 MASTERs) sem
  // decisão humana. CL desconhecido sai como `CL=<n>` e a IA classifica pela liga/participantes.
  //
  // NÃO MAPEADOS DE PROPÓSITO (s279, vistos na captura de 129 bilhetes do Feca):
  //   • CL=107 → é squash (liga `SQ-PSAW3M`, o PSA World Tour), mas **Squash não existe no
  //     MASTER_ESPORTES** → criar esporte é decisão humana + propagação, não conserto de bug.
  //   • CL=16  → UMA amostra (`Esteli @ Dantos`, liga `B-NICCNBSM`, basquete nicaraguense) e o
  //     CL=18 JÁ é Basquete. Dois CLs para o mesmo esporte a partir de um bilhete é dedução —
  //     esperar mais amostra. Ver a saga da s279 sobre o custo de deduzir em vez de medir.
  const _CL_B3 = { "1": "Futebol", "8": "Rugby", "10": "F1", "13": "Tênis", "15": "Dardos",
                   "18": "Basquete", "91": "Vôlei", "94": "Badminton", "151": "E-Sports",
                   "162": "MMA" };
  // ⚠️ A FOLGA kickoff→liquidação FOI REMOVIDA na s339. Ficou aqui como comentário porque a
  // ideia volta sozinha à cabeça de quem lê o código, e ela custou um mês de P/L com o sinal
  // trocado. Era um mapa de horas por esporte (`{"1": 2.5, "13": 3, "18": 2.5, …}`) somado ao
  // kickoff para estimar o INSTANTE DA LIQUIDAÇÃO, com a intenção de acertar o dia de evento
  // que atravessa a meia-noite.
  //
  // Três coisas estavam erradas nela, e a terceira é a que não tem conserto por ajuste fino:
  //
  //   1. A folga só MUDA a data perto da meia-noite, mas ela muda TODO DIA — cria uma janela
  //      diária de ~21h→00h em que o bilhete nasce datado de amanhã. Medido na s339: 188
  //      linhas da Bet365 com `data = dia da captura + 1` (73 Múltiplos · 54 Futebol · 37
  //      Badminton · 8 Basquete · 8 eBasket · 5 Tênis · 2 Dardos · 1 E-Sports), e isso é PISO:
  //      quem foi capturado no lote da manhã seguinte carrega o mesmo deslocamento e não
  //      aparece na conta, porque o banco não guarda o kickoff para conferir.
  //   2. O eBasket provou que a duração não é derivável do CL. eBasket chega como `CL=18`
  //      (Basquete, a casa não os separa; quem separa é o `_e_ebasket` do `app/tradutor.py`,
  //      pelo handle do gamer nos DOIS lados) e levava a folga do basquete real: 2,5 h num
  //      jogo que dura ~4 minutos. Um jogo às 22:35 virava 01:05 do dia seguinte.
  //   3. E o principal: a folga estimava a hora de um evento que não existe no dado. Duração
  //      típica não é duração — prorrogação, tie-break, atraso e intervalo longo não cabem numa
  //      constante por esporte, e o erro só aparece no dia em que a soma cruza a meia-noite.
  //
  // A regra vigente é `Data = KICKOFF`, decisão do Feca na s339: é o que a tela da própria
  // bet365 mostra, é o que as outras casas gravam, e é a única data que o payload realmente
  // tem. Um jogo que começa 22:00 do dia 09 e termina 00:30 do dia 10 é do dia 09.
  // → o caso: docs/CASOS.md#o-mês-que-fechou-negativo-porque-a-folga-datou-8-vitórias-amanhã--s339

  // Odd Bet365: fracionária "num/den" → decimal (num/den + 1), precisão completa, vírgula.
  // `_oddNumB3` devolve o NÚMERO (NaN se ilegível) — quem precisa calcular usa esta; `_oddB3` é
  // a mesma conta formatada para o texto que a IA lê.
  const _oddNumB3 = (frac) => {
    const s = String(frac || ""); const i = s.indexOf("/");
    if (i < 0) return NaN;
    const a = parseFloat(s.slice(0, i)), b = parseFloat(s.slice(i + 1));
    if (!isFinite(a) || !isFinite(b) || b === 0) return NaN;
    return a / b + 1;
  };
  const _oddB3 = (frac) => { const v = _oddNumB3(frac); return isFinite(v) ? String(v).replace(".", ",") : ""; };
  const _numB3 = (s) => parseFloat(String(s == null ? "" : s).replace(",", ".")) || 0;

  // ── SISTEMA (N × Duplas/Triplas/…): a odd é a MÉDIA das linhas, NUNCA o produto ───────────
  // A bet365 empacota um sistema em UM bilhete (1 código BR → 1 linha nossa, como o exemplo #7 da
  // CASA_BET365). A estrutura vem em `BC` (nº de apostas) e `BT` (seleções por aposta).
  //
  // POR QUE ISTO EXISTE (s265): `3 x Duplas` e a TRIPLA das mesmas 3 seleções produziam blocos
  // idênticos para a IA — mesmas odds, mesma contagem de pernas —, e ela multiplicava as odds nos
  // dois casos. O bilhete de duplas ficava com a odd da tripla: odds 1,42 · 2,10 · 1,95 viravam
  // 5,81 em vez de 3,282, e o retorno potencial de R$ 303 inflava de R$ 994 para R$ 1.762 (+77%).
  // Em bilhete GANHO o `Retorno ÷ Aposta` conserta sozinho; em ABERTA e em PERDIDA (RT=0) não há
  // retorno que conserte — é aqui, e só aqui.
  //
  // Σ dos produtos de todas as combinações C(n,k) das odds (MASTER_RESULTADO §7.3).
  function _combSomaB3(odds, k) {
    let soma = 0;
    const rec = (i, resta, prod) => {
      if (resta === 0) { soma += prod; return; }
      for (let j = i; j <= odds.length - resta; j++) rec(j + 1, resta - 1, prod * odds[j]);
    };
    rec(0, k, 1);
    return soma;
  }
  function _cnkB3(n, k) {   // C(n,k) — inteiro; k fora de [0,n] → 0
    if (k < 0 || k > n) return 0;
    let r = 1;
    for (let i = 1; i <= k; i++) r = r * (n - k + i) / i;
    return Math.round(r);
  }

  // Linhas de estrutura do bilhete de sistema — `[]` quando o bilhete NÃO é sistema (BC ≤ 1),
  // e aí nada muda no bloco (múltipla comum continua sendo o produto das odds).
  // `fonte` = as seleções COM odd (preferir as do summary: em bet builder as pernas do
  // confirmation vêm com OD=0/1 e envenenariam a média).
  function _linhasSistemaB3(t, fonte) {
    const bc = parseInt(t.bc, 10) || 0;
    if (bc <= 1) return [];
    const bt = parseInt(t.bt, 10) || 0;
    const n = fonte.length;
    const uni = _numB3(t.stake), tot = _numB3(t.ts != null ? t.ts : t.stake);
    const L = ["Tipo: SISTEMA " + (t.tipo || "?") + " — " + bc + " apostas de " + (bt || "?") +
               " seleção(ões), sobre " + n + " seleções · aposta unitária R$ " + _brl(uni) +
               " · total R$ " + _brl(tot) + " (a Stake acima é o TOTAL — é ela que vale)"];
    const odds = fonte.map((s) => _oddNumB3(s.oddFrac || s.od)).filter((x) => isFinite(x) && x > 1);
    // Só calcula quando a estrutura FECHA: C(n,bt) tem de dar exatamente as BC linhas do bilhete
    // e toda seleção tem de ter odd legível. Trixie/Yankee/Lucky (que MISTURAM tamanhos de linha)
    // não fecham — e aí entregamos o dado + a regra, nunca um número chutado.
    if (bt >= 1 && odds.length === n && _cnkB3(n, bt) === bc) {
      const media = _combSomaB3(odds, bt) / bc;
      L.push("Odd (estrutural do sistema): " + String(media).replace(".", ",") +
             "  ← JÁ CALCULADA (média das " + bc + " linhas). Use esta odd; NÃO multiplique as " +
             "odds das seleções — o produto é a odd da múltipla cheia, que este bilhete NÃO é. " +
             "Em bilhete ganho vale Retorno ÷ Aposta (MASTER_RESULTADO §7.1).");
    } else {
      L.push("Odd (estrutural do sistema): calcule pela MASTER_RESULTADO §7 — média das " + bc +
             " linhas do sistema. NUNCA o produto simples das odds.");
    }
    return L;
  }

  // Reino Unido (Europe/London) → Brasília (UTC-3, sem horário de verão). BST (fim mar→fim out) =
  // UTC+1 → BR = UK-4; GMT = UTC+0 → BR = UK-3. Retorna a DATA de Brasília do KICKOFF.
  //
  // ⚠️ A conversão de fuso CONTINUA sendo obrigatória e não tem nada a ver com a folga que saiu
  // na s339: o payload traz hora de PAREDE de Londres, e um jogo às 02:00 UK é 22:00/23:00 do
  // dia ANTERIOR em Brasília. Tirar isto junto reintroduziria o mesmo defeito pela outra ponta.
  function _ehBST(y, mo, d) {
    if (mo < 3 || mo > 10) return false;
    if (mo > 3 && mo < 10) return true;
    const ultimoDom = (yy, mm) => { const x = new Date(Date.UTC(yy, mm, 0)); return x.getUTCDate() - x.getUTCDay(); };
    return mo === 3 ? d >= ultimoDom(y, 3) : d < ultimoDom(y, 10);
  }
  function _dataKickoffB3(kickoffTS) {
    const m = /^(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})/.exec(String(kickoffTS || ""));
    if (!m) return "";
    const y = +m[1], mo = +m[2], d = +m[3], h = +m[4], mi = +m[5];
    // Bet builder de mesmo jogo vem com TP=00010101000000 (sem kickoff). Sem esta guarda o
    // bilhete ganhava "Data: 01/01/0001" — data falsa é pior que data ausente.
    if (y < 2000) return "";
    const uk = Date.UTC(y, mo - 1, d, h, mi);                       // hora de parede UK como pseudo-UTC
    const ukToBr = _ehBST(y, mo, d) ? 4 : 3;
    const br = new Date(uk - ukToBr * 3600000);
    const p = (n) => String(n).padStart(2, "0");
    return p(br.getUTCDate()) + "/" + p(br.getUTCMonth() + 1) + "/" + br.getUTCFullYear();
  }

  // Resultado bruto p/ a IA (RT do summary vs stake). Cashout ≠ retorno cheio → W (regra do MASTER).
  // Linha asiática PARTIDA (`3.0,3.5` · `2,5/3,0` · `4.0-4.5`) ou quarter (`+0.25`). É o único
  // lugar onde meia vitória/derrota existe — a mesma regex do gate do backend
  // (`scripts/corrigir_resultado_odd_s321.py`), de propósito: as duas pontas têm de concordar
  // sobre o que é linha partida, senão uma rotula HL e a outra desfaz.
  const _PARTIDA_B3 = /\d+[.,]\d+\s*[,/\-]\s*[-+]?\d+[.,]\d+|[-+]?\d+[.,](?:25|75)\b/;

  function _resultadoB3(t, oddBilhete) {
    if (t.aberta || t.rt == null) return "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
    const st = _numB3(t.ts != null ? t.ts : t.stake), rt = _numB3(t.rt);
    const brl = (n) => n.toFixed(2).replace(".", ",");
    // A MESMA tolerância do `_veredito_do_retorno` (R$ 0,10 ou 0,5%, o que for maior): absoluta
    // sozinha reprova odd de muitas casas decimais, relativa sozinha é frouxa em valor baixo.
    const bate = (a, b) => Math.abs(a - b) <= Math.max(0.10, Math.abs(b) * 0.005);
    const odd = (typeof oddBilhete === "number" && isFinite(oddBilhete) && oddBilhete > 0)
      ? oddBilhete : 0;
    if (rt === 0) return "Perdeu → L";
    if (Math.abs(rt - st) < 0.005) return "Devolvida/void (retorno = stake) → V";
    // ── A ORDEM É A DO MASTER, e cada troca dela já produziu estrago medido ────────────────
    // `V` antes de `W` porque cashout igual à stake é V, ainda que `stake × 1,00` dê o mesmo
    // número. `W` antes de `HW` porque as duas fórmulas coincidem em odd 1,00 — foi assim que
    // um void da Betboom virou meia vitória num script (s356). `HL` por último e SÓ com linha
    // partida: sem ela, metade da stake de volta é cashout de metade, não meia derrota.
    if (odd && bate(rt, st * odd)) return "Ganho → W (retorno R$ " + brl(rt) + ")";
    // ── MEIA VITÓRIA NA ORIGEM (s382) ─────────────────────────────────────────────────────
    // Até aqui esta função só comparava retorno com stake, e meia vitória PAGA MAIS QUE A
    // STAKE — então caía em `Ganho → W`. O rótulo é uma ORDEM, não um recado: a IA obedecia e
    // fechava a conta pela regra de cashout (`odd = retorno ÷ stake`, `MASTER_RESULTADO §5.6`),
    // gravando um W internamente consistente com uma odd que a casa nunca imprimiu.
    // Foram 65 bilhetes assim na bet365, corrigidos na s382 depois de a s356 já ter corrigido
    // 39. O servidor pega (`_veredito_do_retorno` testa a odd do BLOCO primeiro), mas era uma
    // camada remendando a outra: aqui a conta é feita com a odd que a própria casa mandou.
    if (odd && bate(rt, (st / 2) * odd + st / 2)) return "Meia vitória → HW (retorno R$ " + brl(rt) + ")";
    // A linha partida mora no nome da SELEÇÃO, e ela chega com nome diferente conforme a
    // fonte: `sel` no confirmation, `na` no summary. Juntar as duas (mais o `jogo`) é o que
    // faz o teste valer para bilhete detalhado e para bilhete que só tem o resumo.
    const texto = [...(t.legs || []), ...(t.sels || [])]
      .map((l) => (l && [l.sel, l.na, l.jogo].filter(Boolean).join(" ")) || "").join(" · ");
    if (bate(rt, st / 2) && _PARTIDA_B3.test(texto)) return "Meia derrota → HL (retorno R$ " + brl(rt) + ")";
    // Nenhuma fórmula fecha: é cashout. Acima da stake continua `W` (o MASTER manda W com
    // `odd = Retorno ÷ Stake`); abaixo, o rótulo NÃO decide — a IA recebe o número e o aviso.
    if (rt > st) return "Ganho → W (retorno R$ " + brl(rt) + ")";
    return "Ganho/perda parcial (retorno R$ " + brl(rt) + " · a conferir HW/HL)";
  }

  // ── O bilhete só sobe se o `confirmation` chegou (s244) ───────────────────────
  // O `summary` sozinho NÃO tem: código BR (a identidade), kickoff (a data) nem jogo/mercado/liga.
  // Um bilhete assim não é "incompleto", é ERRADO em três eixos ao mesmo tempo:
  //   • sem código → a assinatura vira conteúdo → a próxima captura não reconhece → INSERT duplicado;
  //   • sem linha "Data (evento)" → o backend cai na DATA DE REFERÊNCIA (= hoje, `main.py`
  //     `_INSTRUCAO`/`data_referencia`) → aposta de julho entra datada de hoje, no P/L de hoje;
  //   • sem `legs` → a descrição sai decapitada ("HNK Gorica" em vez de "… [A v B]").
  // Medido na s244, conta `marloncezar01`: lote de 206 → 139 sem confirmation · os MESMOS 139 com
  // data de hoje · 84 com par exato (stake+odd+resultado+seleção) num bilhete que já existia com
  // código. Reter é estritamente melhor que emitir: o bilhete volta INTEIRO na próxima rodada
  // (o `jaTentados` do inject é por ciclo e a memória `b3Detalhes` só guarda quem tem código).
  const b3Emissivel = (t) => !!(t && t.code && t.legs && t.legs.length);

  function formatTicketB3(t) {
    const L = [];
    L.push("[Código: " + (t.code || "") + "]");
    const legs = (t.legs && t.legs.length) ? t.legs : [];
    // Sem detalhe (o "Detalhes da Aposta" ainda não foi aberto) o esporte e a contagem de
    // jogos saem do summary — antes vinham só das pernas e o bilhete ficava sem esporte.
    const base = legs.length ? legs : (t.sels || []);
    const cls = Array.from(new Set(base.map((l) => l.cl).filter(Boolean)));
    const jogos = new Set(base.map((l) => l.jogo || l.na).filter(Boolean));
    // `multiplo` responde "a CATEGORIA é Múltipla?" (a regra dos 3+ jogos do MASTER_APOSTAS).
    // `nSel` responde "quantas seleções o bilhete tem?". São perguntas DIFERENTES, e usar a
    // primeira para as duas foi o bug da s279: uma dupla do mesmo esporte (2 jogos, 1 CL) não
    // é `multiplo`, então o bloco imprimia `Odd:` com `t.oddFrac` — que o `parseSummary` enche
    // com a odd da PRIMEIRA seleção. Medido na captura de 129 bilhetes: `QA8502058091I` saiu
    // com `Odd: 4,25` sendo 25,5 (= 1173/46 = 4,25 × 6). Em `W` a IA se salva pelo
    // `Retorno ÷ Aposta`; em `L` (`PA9555804861I`, 3,25 onde o certo era 11,7) não há nada
    // para mascarar e o número errado vai direto para o banco.
    const nSel = base.length;
    const multiplo = jogos.size >= 3 || cls.length > 1;
    // Data = o KICKOFF da perna mais recente (`MASTER_OUTPUT §4`: "em apostas múltiplas, usar a
    // data da perna mais recente"). Sem folga desde a s339 — ver o bloco do `_OFF_B3` acima.
    // O rótulo mudou junto (`(encerramento)` → `(evento)`): quem lê o bloco é a IA, e o rótulo
    // antigo mandava ela datar o fim de um evento que o payload não tem. O tradutor casa a
    // chave por PREFIXO (`app/tradutor.py`, `k.startswith("Data")`), então os dois entram.
    let dataEv = "", maxMs = -Infinity;
    for (const l of legs) {
      const dd = _dataKickoffB3(l.kickoff);
      if (dd) { const p = dd.split("/"); const ms = Date.UTC(+p[2], +p[1] - 1, +p[0]); if (ms > maxMs) { maxMs = ms; dataEv = dd; } }
    }
    if (dataEv) L.push("Data (evento): " + dataEv);
    // ── Criar Aposta / bet builder de MESMO JOGO: sem kickoff em endpoint nenhum ──
    // A bet365 manda a perna desses bilhetes com `TP=00010101000000`. Até a s373 o bloco
    // saía SEM linha de data e o backend datava com a DATA DE REFERÊNCIA (= hoje), o que
    // só acerta quem captura no mesmo dia: num lote de HISTÓRICO, 13 de 16 bilhetes
    // nasceram com a data errada — jogos de 12, 13 e 17/09 datados de 18/09 (medido na
    // s373, conta `Woshington [Eu]`; os 3 certos eram apostas simples, com kickoff).
    //
    // A COLOCAÇÃO é o instante que a casa PUBLICA: `DA` no cabeçalho do confirmation
    // (`20260722233620`) e `TP` no `01` do summary (`20260722233620000`) — o mesmo
    // instante, provado na fixture. Não é estimativa (`CLAUDE.md`: data derivada por
    // estimativa é dado inventado), é outro campo real da fonte, e o RÓTULO diz qual é:
    // quem lê o bloco é a IA, e mandá-la de `Data (evento):` seria mentir a procedência.
    // O `CASA_BET365 §4` manda usar a linha quando ela vier.
    //
    // ⚠️ O que a colocação NÃO é: o kickoff. Ela erra o dia quando a aposta foi feita na
    // véspera do jogo — contra os 6 dias de erro que "hoje" produzia no lote medido. E
    // nunca substitui o kickoff: só entra quando ele não existe.
    //
    // ⚠️ Fuso ASSUMIDO, não medido: `DA`/`TP` saem da mesma API e no mesmo formato de 14
    // dígitos do kickoff, então recebem a mesma conversão UK→Brasília. Se a casa gravar a
    // colocação em outro fuso, o dia só muda para aposta feita entre 00:00 e 04:00 UK.
    else {
      const dataCol = _dataKickoffB3(t.da || t.tp);
      if (dataCol) L.push("Data (colocação): " + dataCol);
    }
    // ── CARIMBO DE COLOCAÇÃO — a única identidade ESTÁVEL que esta casa dá ────────
    // Sai em TODO bilhete, não só onde falta kickoff: aqui ele não é data, é CHAVE.
    //
    // POR QUE: o `ID` do summary é da VISÃO, não da aposta (24h vem no namespace `D1`,
    // 48h e Intervalo de Datas vêm no `D0`), e muda de novo quando o bilhete resolve. O
    // `TP` é o mesmo nas duas visões — 6 de 6 pares conferidos pelo código de comprovante
    // (`docs/casos/CASOS_BET365.md`). É com ele que se reencontra, na LISTA de resolvidas,
    // uma aposta que já está no banco como aberta, sem abrir o detalhe de ninguém.
    //
    // ⚠️ VERBATIM, em 14 dígitos, sem conversão de fuso. O `_dataKickoffB3` converte
    // UK→Brasília por um fuso ASSUMIDO (ver o bloco acima); uma chave convertida obrigaria
    // os dois lados do casamento a repetir a mesma suposição, e o dia erraria junto. Como
    // chave, o fuso é irrelevante: o que importa é os dois lados lerem a MESMA string.
    // `TP` vem com 17 dígitos (`…620000`) e `DA`, do confirmation, com 14 (`…620`) — o
    // mesmo instante, provado na fixture. Cortar em 14 faz as duas fontes casarem.
    //
    // ⚠️ O RÓTULO DIZ "NÃO É DATA" de propósito: quem lê o bloco é a IA, e um carimbo de
    // 14 dígitos ao lado de uma linha de data é convite para ela datar o bilhete por aqui.
    // Quem consome isto é o servidor, lendo o TEXTO CRU (`_carimbos_do_texto`), nunca o
    // TSV — o mesmo caminho determinístico do `codigos_do_texto` e do `Stake:`.
    const _carimbo = String(t.tp || t.da || "").slice(0, 14);
    if (/^\d{14}$/.test(_carimbo) && +_carimbo.slice(0, 4) >= 2000) {
      L.push("Carimbo (colocação · uso interno — NÃO usar como data): " + _carimbo);
    }
    L.push("Stake: " + _brl(_numB3(t.ts != null ? t.ts : t.stake)));
    // Sistema (BC > 1): as odds saem do SUMMARY quando houver — em bet builder as pernas do
    // confirmation vêm com OD=0/1 e a odd real da perna só existe no `03` do summary.
    //
    // ⚠️ ESTA LINHA SUBIU (s382) porque o Status passou a precisar da odd do bilhete para
    // separar meia vitória de vitória cheia. A odd só vale onde ela descreve a LINHA: uma
    // seleção e fora de sistema — a mesma condição que decide se `Odd:` é impresso abaixo, e
    // a mesma exceção que o `_veredito_do_retorno` faz com `odd_bloco_manda=False`. Em
    // sistema a odd é a MÉDIA das apostas, e testar a fórmula de HW com ela rotularia errado.
    const sistema = _linhasSistemaB3(t, (t.sels && t.sels.length) ? t.sels : legs);
    const oddBilhete = (nSel === 1 && !sistema.length && t.oddFrac) ? _oddNumB3(t.oddFrac) : NaN;
    L.push("Status: " + _resultadoB3(t, oddBilhete));
    // `Odd:` (a do bilhete) só faz sentido em aposta de linha única. Num sistema ela é a odd de
    // UMA seleção e mandaria a IA para o número errado.
    // `Odd:` é a odd do BILHETE e só coincide com a da seleção quando há UMA seleção. Bet
    // builder de mesmo jogo continua entrando aqui (1 perna com `subs`), que é o certo: a odd
    // é do bilhete, não das pernas.
    if (nSel === 1 && !sistema.length && t.oddFrac) L.push("Odd: " + _oddB3(t.oddFrac));
    if (sistema.length) for (const s of sistema) L.push(s);
    else if (multiplo) L.push("Tipo: Múltipla (" + legs.length + " seleções)");
    else if (nSel > 1) L.push("Tipo: " + nSel + " seleções — a odd do bilhete é o PRODUTO das " +
                              "odds abaixo (a casa não entrega a odd combinada). Em bilhete " +
                              "ganho vale Retorno ÷ Aposta (MASTER_RESULTADO §7.1).");
    if (!multiplo && cls.length) L.push("Esporte (casa): CL=" + cls[0] + (_CL_B3[cls[0]] ? " (" + _CL_B3[cls[0]] + ")" : ""));

    L.push("Seleções:");
    // BET BUILDER (mesmo jogo): a perna traz `subs` — o cabeçalho é o JOGO e cada sub é uma
    // seleção com seu mercado. Sem isto o bilhete saía com 1 linha só (bug da s178).
    // O separador entre seleções continua sendo ' // ' no texto final (regra #19); aqui as
    // linhas são cruas, para a IA montar a descrição.
    if (legs.length) {
      for (const l of legs) {
        if (l.subs && l.subs.length) {
          const jogo = l.jogo || l.sel;
          // A perna de bet builder vem com OD=0/1 (odd 1,00): a odd é do BILHETE, já impressa
          // acima. Imprimir "@ 1" aqui daria à IA uma odd falsa por seleção.
          const od = _oddB3(l.oddFrac);
          L.push("  • " + jogo + (od && od !== "1" ? " @ " + od : "") + (l.liga ? " · " + l.liga : ""));
          for (const s of l.subs) L.push("      – " + [s.mercado, s.na].filter(Boolean).join(" · "));
        } else {
          const partes = [l.jogo, l.mercado, l.sel].filter(Boolean).join(" · ");
          L.push("  • " + partes + (l.oddFrac ? " @ " + _oddB3(l.oddFrac) : "") + (l.liga ? " · " + l.liga : ""));
        }
      }
    } else if (t.sels && t.sels.length) {
      for (const s of t.sels) {                                  // só summary (detalhe não veio)
        L.push("  • " + s.na + (s.od ? " @ " + _oddB3(s.od) : ""));
        if (s.subs && s.subs.length) {
          for (const sb of s.subs) L.push("      – " + [sb.mercado, sb.na].filter(Boolean).join(" · "));
        }
      }
    }
    return L.join("\n");
  }

  // Modo passivo + DRIVER DE UI. O `b3_inject` (que roda DENTRO do iframe de membros, onde a
  // lista existe) escuta as respostas que a página baixa e, a pedido, abre "Detalhes da Aposta"
  // de cada bilhete — é o clique que faz a página pedir o `/confirmation`, de onde vêm o código
  // BR, jogo, mercado, liga e kickoff. Não dá para chamar a API direto: o token
  // `x-net-sync-term` é exigido e rotaciona por requisição (provado ao vivo na s178).
  // O robô aqui só coordena: pede, acompanha o contador e formata o estado final.
  //
  // "MOSTRAR MAIS" É AUTOMÁTICO desde a s279 (`expandirLista`, no inject). Até a v0.6.47 o
  // operador tinha de clicar o botão até o fim da lista à mão — sem isso a página só baixava o
  // 1º lote de `/summary` e o robô capturava só ~20 bilhetes, **sem erro nenhum**, como se
  // aquilo fosse a lista inteira. Agora o inject expande primeiro e só então detalha por rota.
  // JANELA: a da tela da casa continua mandando (24/48h/Período) — o robô lê o que ela mostrar.
  async function roboBet365Passive(ctx) {
    let travado = false;
    const N = Math.max(1, Math.round((Date.now() - ctx.cutoff) / 86400000));
    // ⚠️ ESTADO DE RODADA NÃO PODE VAZAR PARA A SEGUINTE. `b3FimReal` é variável de módulo e
    // ficava `true` desde a captura anterior (a página não recarrega entre rodadas). Com a
    // memória cheia — `resta === 0`, todos os bsids já conhecidos — a condição de fim disparava
    // na PRIMEIRA volta do laço, 500ms depois de começar. Antes da s279 isso passava, porque
    // nada acontecia antes do detalhamento; agora decapita a expansão inteira: o robô encerra
    // enquanto o `b3_expand` ainda está clicando, e o que a lista carregou depois se perde.
    // Sintoma no console: `driver={"expandindo":true}` no log final e as linhas `[b3_expand] #N`
    // continuando DEPOIS do `Bet365 API: N bilhete(s)`.
    b3FimReal = false;
    b3Expandindo = false;

    // Memória de rodadas passadas ({ bsid: {code,da,legs} }) — carregada ANTES de tudo porque o
    // "acabou?" e o painel dependem dela (ver `pronto`).
    const lembrados = await b3Lembrados();
    // "pronto" = já tem código NESTA rodada OU está na memória (será re-hidratado no fim, não
    // precisa ser re-buscado). Sem tratar a memória como pronta, o driver detalhava só os NOVOS
    // e o laço ficava girando em vazio achando que faltavam os já-conhecidos → TRAVA em lote
    // grande com memória cheia (114 vistos, só 2 novos detalhados, painel preso em "114").
    const pronto = (t) => !!(t.code || lembrados[String(t.bsid)]);

    // Colhe o que ainda não está na memória. Só bilhete RESOLVIDO com código entra: aberto
    // fica de fora de propósito, porque se resolver por cashout o bloco "Encerrar Aposta" só
    // aparece no confirmation depois, e pular o detalhe dele na rodada seguinte perderia a
    // data exata do encerramento.
    //
    // Marca em `lembrados` na hora de colher, para o lote seguinte não recolher o mesmo.
    const b3Colher = () => {
      const novos = {};
      let n = 0;
      for (const t of b3ById.values()) {
        if (!t.code || t.aberta !== false) continue;
        const k = String(t.bsid);
        if (lembrados[k]) continue;
        novos[k] = { code: t.code, da: t.da, legs: t.legs || [] };
        lembrados[k] = novos[k];
        n++;
      }
      return n ? novos : null;
    };

    const contar = () => {
      let n = 0, c = 0;
      for (const t of b3ById.values()) {
        if (ctx.stopId && t.code && String(t.code).toUpperCase() === ctx.stopId) { travado = true; break; }
        n++;
        if (pronto(t)) c++;
      }
      // Fase 1 (recolhendo a lista): só o total sobe. Fase 2 (detalhando): o total fica parado e
      // sobe o "prontos" — mostrar os dois mata o "parece que travou" no lote grande.
      ctx.painel.contador.textContent = (c < n)
        ? c + " de " + n + " prontos"
        : n + " bilhete" + (n === 1 ? "" : "s");
    };
    // Progresso p/ o timeout de inatividade: vistos + com código. Enquanto o driver abre os
    // detalhes a QUANTIDADE não cresce (só o conteúdo) — medir só o tamanho mataria o robô no
    // meio da varredura.
    const progresso = () => {
      let n = 0;
      for (const t of b3ById.values()) if (t.code) n++;
      return b3ById.size + n;
    };

    b3Pedir(N);                                   // 1º: recolhe o que o inject já viu
    await sleep(600);
    contar();
    b3Pedir(N, "detalhar", Object.keys(lembrados)); // 2º: manda abrir os detalhes que faltam

    // Sobra = bilhete visto que ainda NÃO está pronto (sem código E fora da memória). Um `fim` de
    // UMA passada NÃO encerra enquanto sobrar: em lista grande (período) os bilhetes chegam em
    // LOTES e a 1ª passada fecha só o que estava na mão; o resto precisa de mais passadas. 24h/48h
    // fecham tudo na 1ª → sobra 0 → encerra na hora. **Memória cheia → os já-conhecidos contam
    // como prontos → sobra 0 deles → não trava mais** (era o bug: contava-os como pendentes).
    const semCodigo = () => { let n = 0; for (const t of b3ById.values()) if (!pronto(t)) n++; return n; };
    let voltas = 0, ultProg = -1, ultCresceu = Date.now(), ultMsg = b3MsgTick;
    while (!ctx.parar() && !travado && voltas < 6000) {
      voltas++;
      await sleep(500);
      const resta = semCodigo();
      // Fim de verdade: a expansão acabou, o inject anunciou fim e não sobrou bilhete sem código.
      if (b3FimReal && resta === 0 && !b3Expandindo) break;
      // Enquanto sobrar sem código, re-pede "detalhar" e REABRE a janela de `fim` (a próxima
      // passada precisa poder anunciar o seu próprio fim). Pega os bilhetes que chegaram depois.
      if (resta > 0 && voltas % 12 === 0) { b3FimReal = false; b3Pedir(N, "detalhar", Object.keys(lembrados)); }
      // ⚠️ GRAVA EM LOTES, não só no fim. A gravação final só roda se o laço CHEGAR ao fim, e
      // quem recarrega a página no meio (o gesto natural quando a captura parece travada) mata
      // a rodada antes disso. Medido em 2026-09-20: **435 bilhetes detalhados, ~15 minutos de
      // `confirmation` paga, tudo perdido** — a rodada seguinte recomeçou do zero. A cada ~10 s
      // o que já foi aprendido está salvo, e travar passa a custar o último lote, não o dia.
      if (voltas % 20 === 0) { const lote = b3Colher(); if (lote) await b3Lembrar(lote); }
      contar();
      if (travado) break;
      // Progresso = bilhetes/códigos crescendo OU qualquer sinal do inject (o driver manda um
      // ping a cada "Mostrar Mais"/detalhe → não morre durante a expansão, quando a contagem
      // não cresce mas o trabalho continua).
      const p = progresso();
      if (p > ultProg || b3MsgTick > ultMsg) { ultProg = p; ultMsg = b3MsgTick; ultCresceu = Date.now(); }
      else if (Date.now() - ultCresceu > 45000) break;   // 45s realmente parado → desiste
    }
    await sleep(400);

    // Re-hidrata o que o driver pulou: o detalhe não voltou nesta rodada, mas está guardado.
    // Sem isto o bilhete pulado sairia sem código e sem mercado/liga.
    for (const t of b3ById.values()) {
      if (t.code) continue;
      const m = lembrados[String(t.bsid)];
      if (m) { t.code = m.code; t.da = m.da; t.legs = m.legs; }
    }

    // Último lote. Os anteriores já foram salvos durante o laço (ver `b3Colher`), então aqui
    // sobra só o que entrou depois da última volta múltipla de 20.
    const ultimoLote = b3Colher();
    if (ultimoLote) await b3Lembrar(ultimoLote);

    // Monta os blocos do ESTADO FINAL (os detalhes que chegaram por último já entraram).
    // Bilhete sem `confirmation` é RETIDO aqui, não emitido — ver `b3Emissivel`.
    const blocos = [];
    b3Retidos = 0;
    for (const t of b3ById.values()) {
      if (ctx.stopId && t.code && String(t.code).toUpperCase() === ctx.stopId) break;   // até o já-exportado
      if (!b3Emissivel(t)) { b3Retidos++; continue; }
      blocos.push(formatTicketB3(t));
    }
    let comCodigo = 0;
    for (const t of b3ById.values()) if (t.code) comCodigo++;
    console.log("[SharpenUp] Bet365 API: " + blocos.length + " bilhete(s) · com código=" + comCodigo +
                "/" + b3ById.size + " · retidos=" + b3Retidos + " · hook=" + b3HookVivo +
                " · frames=" + b3PorFrame.size +
                " · respostas=" + b3Soma("respostas") + " · fimReal=" + b3FimReal +
                " · driver=" + (b3Driver ? JSON.stringify(b3Driver) : "não rodou"));
    if (b3Retidos) {
      console.log("[SharpenUp] Bet365: " + b3Retidos + " bilhete(s) RETIDOS (sem confirmation: sem " +
                  "código BR, sem data e sem jogo/mercado). CAUSA MEDIDA (2026-09-20): não é a casa. " +
                  "Ela responde 200 em ~350ms o tempo todo — 473 confirmations numa sessão, nenhuma " +
                  "recusa. O que trava é o MURO DE HISTÓRICO: cada detalhe navegava por " +
                  "`location.hash =`, que empilha uma entrada, e passadas ~420 navegações (medido: " +
                  "435 e 417 em sessões diferentes) a página da casa para de trocar de rota e passa a " +
                  "devolver sempre o mesmo bilhete. Reconectar NÃO cura; só recarregar a página. " +
                  "A navegação virou `location.replace` justamente para não empilhar. Se ainda houver " +
                  "retidos, o número de navegações desta rodada é o primeiro lugar a olhar. " +
                  "Até a s244 estes bilhetes SUBIAM, datados de hoje e duplicados.");
    }
    for (const [href, f] of b3PorFrame) {
      console.log("[SharpenUp] Bet365 frame " + (f.topo ? "TOPO" : "iframe") +
                  " · respostas=" + f.respostas + " · history=" + f.history + " · " + href.slice(0, 120));
    }
    return blocos;
  }

  // Estratégia Superbet (fallback): cada card da lista (.bet-list-item__container) tem
  // o CÓDIGO no atributo `id` (exato, sem OCR). Simples já vêm inteiros; múltiplas
  // colapsam as pernas ("+N mais seleções") → o robô CLICA pra carregar o detalhe
  // completo e lê o texto mais rico (card expandido, selecionado ou painel da
  // direita — auto-descoberto). Para no stopId (copiar dele pra cima) ou na janela.
  async function roboSuperbet(ctx) {
    const cont = document.querySelector(".sb-my-bets__items") || acharScroll();
    const vistos = new Set(), blocos = [];
    let travado = false;
    const atualiza = () => ctx.painel.contador.textContent = blocos.length + " bilhete" + (blocos.length === 1 ? "" : "s");

    const proximoCard = () =>
      [...document.querySelectorAll(".bet-list-item__container")]
        .find((c) => c.id && !vistos.has(c.id.trim().toUpperCase()));

    const processarVisiveis = async () => {
      // Re-consulta o DOM a cada card: clicar/rolar troca a lista virtualizada.
      while (!ctx.parar() && !travado) {
        const card = proximoCard();
        if (!card) return;
        const codigo = card.id.trim().toUpperCase();
        if (ctx.stopId && codigo === ctx.stopId) { travado = true; return; }   // chegou no último já extraído
        vistos.add(codigo);

        // Data da janela: do cabeçalho do card (a Superbet ordena por ela).
        const baseText = card.innerText || "";
        const passou = parseDatas(baseText.toLowerCase())
          .some((ts) => ts < ctx.cutoff && ts > ctx.pisoSanidade);

        // SEMPRE clica p/ ler o DETALHE da direita — só ele traz TODAS as pernas, a
        // data por seleção, ODDS TOTAIS, STATUS/SACADO e o freebet. A lista da esquerda
        // é resumo (colapsa múltiplas e não tem data por perna). Fallback = card.
        let texto = baseText;
        try {
          (card.querySelector(".bet-list-item") || card).click();
          const rico = await esperarDetalhe(codigo);
          if (rico && rico.length > texto.length) texto = rico;
        } catch (_) {}

        texto = texto.trim();
        if (texto.length >= 10) { blocos.push("[Código: " + codigo + "]\n" + texto); atualiza(); }
        if (passou) { travado = true; return; }   // passou da janela de dias → para
      }
    };

    sTo(cont, 0); await sleep(500);
    // A Superbet carrega mais bilhetes (lazy-load) ao chegar no fim. NÃO paramos no
    // primeiro "fundo": ao encostar, grudamos no fim p/ disparar o loader e esperamos;
    // só desistimos após várias esperas SEM novidade (nem card novo, nem a página
    // crescer). Isso resolve o "pegou 10, depois 18" — a lista ainda estava crescendo.
    let voltas = 0, semNovidade = 0, ultTotal = 0, ultMax = -1;
    while (!ctx.parar() && !travado && voltas < 2000) {
      voltas++;
      await processarVisiveis();
      if (travado) break;
      const top = sTop(cont), max = sMax(cont);
      const cresceu = blocos.length > ultTotal || max > ultMax + 4;
      ultTotal = blocos.length; ultMax = max;
      if (top >= max - 4) {                 // no fundo atual → espera o lazy-load
        sTo(cont, max);                     // gruda no fim p/ disparar o carregamento
        if (cresceu) semNovidade = 0;
        else if (++semNovidade >= 4) { await processarVisiveis(); break; }
        await sleep(650);
      } else {
        semNovidade = 0;
        sTo(cont, top + sClient(cont) * 0.85);
        await sleep(420);
      }
    }
    return blocos;
  }

  // Após clicar um bilhete, espera o painel de DETALHE carregar e devolve seu texto.
  // O detalhe é a MENOR div que contém, juntos: o código + "ODDS TOTAIS" + um marcador
  // de resultado (STATUS/PRÊMIO/SACADO/Ganhou/Perdido/Reembolso) — isso isola o painel
  // da direita (com todas as pernas E a data por seleção), sem pegar a página toda.
  // Também considera o card selecionado como candidato. Rejeita "+N mais seleções" e
  // devolve o texto mais rico (o que tem as datas por perna costuma ser o maior).
  // Rodapé do painel = código + ODDS TOTAIS + resultado (financeiro).
  const _MARC = /(status|pr[êe]mio|sacado|ganhou|perdido|reembols|devolvid)/i;
  // Pernas/seleções (só no painel de detalhe, não no rodapé): data por seleção (dia
  // da semana) OU nome de mercado. É o sinal p/ saber que subimos até incluir as pernas.
  const _PERNA = /(seg|ter|qua|qui|sex|s[áa]b|dom)[a-z]*\.?\s*\d{1,2}|total de|menos de|mais de|resultado final|handicap|jogador\b|1[ºo]? tempo|2[ºo]? tempo|ambas|escanteios|cart[õo]es|impedimento|finaliza|chutes|gols|faltas|desarme/i;
  function limparPainel(txt) {
    return txt.split("\n").filter((l) => {
      const s = l.trim();
      if (!s) return false;
      if (/interaja com a comunidade|inspire outros jogadores|entrar no supersocial/i.test(s)) return false;
      if (/^mozilla\/5\.0/i.test(s)) return false;
      if (/^[a-f0-9]{8}-[a-f0-9]{4}-/i.test(s)) return false;   // hash tipo uuid
      if (/^[a-f0-9]{24,}$/i.test(s)) return false;             // hash longo
      return true;
    }).join("\n").trim();
  }
  async function esperarDetalhe(codigo) {
    for (let i = 0; i < 14; i++) {
      await sleep(150);
      // Rodapé: MENOR div com código + ODDS TOTAIS + resultado (isola o painel certo).
      const foot = [...document.querySelectorAll("div")].filter((d) => {
        const t = d.textContent || "";
        return t.includes(codigo) && /odds totais/i.test(t) && _MARC.test(t);
      }).sort((a, b) => (a.textContent || "").length - (b.textContent || "").length)[0];
      if (!foot) continue;
      // Sobe do rodapé até o container que TAMBÉM tem as pernas (o painel completo).
      let el = foot, alvo = foot;
      for (let k = 0; k < 10 && el.parentElement; k++) {
        el = el.parentElement;
        if (_PERNA.test(el.textContent || "")) { alvo = el; break; }
      }
      const txt = limparPainel(alvo.innerText || "");
      if (txt && !/mais sele/i.test(txt) && txt.includes(codigo)) return txt;
    }
    return null;
  }

  function criarPainelRobo() {
    const p = document.createElement("div");
    S(p, { position: "fixed", bottom: "24px", left: "50%", transform: "translateX(-50%)",
      "z-index": "2147483647", display: "inline-flex", "align-items": "center", gap: "12px",
      background: "#0E1524", border: "1px solid rgba(46,139,255,0.5)", "border-radius": "12px",
      padding: "10px 12px 10px 14px", color: "#E6ECF5", font: "13px/1 system-ui,sans-serif",
      "box-shadow": "0 12px 40px rgba(0,0,0,.55)", "user-select": "none" });
    p.innerHTML = bladeSVG(9, 20) +
      '<span style="margin-left:2px">Coletando bilhetes… <b id="su-robo-n" style="font-family:ui-monospace,monospace;color:#7FB2FF">0 bilhetes</b></span>';
    const btn = document.createElement("button");
    btn.textContent = "Parar";
    S(btn, { background: "transparent", color: "#9AA6B6", border: "1px solid rgba(255,255,255,.12)",
      "border-radius": "7px", padding: "6px 12px", cursor: "pointer", font: "inherit", "font-weight": "600" });
    p.appendChild(btn);
    document.documentElement.appendChild(p);
    return { remove: () => p.remove(), contador: p.querySelector("#su-robo-n"), btnParar: btn };
  }

  // `alturaExtra` (px) sobe o toast para ele não empilhar em cima de outro já na tela — dois
  // toasts no mesmo `bottom` ficam sobrepostos e o de baixo vira ruído ilegível.
  // `ms` (s471): quanto o toast fica. O padrão de 2,6 s não dá para ler um motivo do servidor.
  function toastLocal(texto, ok, alturaExtra, ms) {
    const t = document.createElement("div");
    t.textContent = texto;
    S(t, { position: "fixed", bottom: (24 + (Number(alturaExtra) || 0)) + "px", left: "50%", transform: "translateX(-50%)",
      "z-index": "2147483647", font: "13px/1.4 system-ui,sans-serif", color: "#fff",
      background: ok ? "#1B7F4E" : "#B3363B", padding: "10px 16px", "border-radius": "10px",
      "box-shadow": "0 8px 24px rgba(0,0,0,.35)" });
    document.documentElement.appendChild(t);
    setTimeout(() => t.remove(), Number(ms) > 0 ? Number(ms) : 2600);
  }

  // ── Orquestração ────────────────────────────────────────────────────────────
  // ── "Resolver apostas abertas": o BOTÃO mora no POPUP, não nesta barra ───────
  //
  // ⚠️ Ele já morou aqui, flutuando na página da casa, e saiu por dois defeitos que o
  // Feca viu em uso (s387):
  //
  // 1. **Aparecia em casa nenhuma e em casa qualquer.** O guard era
  //    `/bet365/i.test(st.casa)`, e `st.casa` é a casa da SESSÃO DE CAPTURA, não a da
  //    página aberta. Com a sessão pareada na Bet365, o botão nascia em cima de qualquer
  //    site que o operador visitasse. A pergunta certa é sobre o HOST da aba, e quem já
  //    sabia respondê-la era o popup (`hostBate`, com o mapa `CASA_HOSTS`) — a mesma
  //    régua que impede capturar a Betfair com um código da Superbet.
  // 2. **Era interface do Sharpen desenhada por cima da casa.** A barra de captura existe
  //    ali porque precisa (a moldura, o estado do robô); um botão de AÇÃO sobre o banco do
  //    dono, não. Interface nossa mora na nossa superfície.
  //
  // O que fica aqui é só a MÁQUINA (`b3ResolverAbertas` e o estado dos dois cliques), que
  // precisa rodar na aba da casa para alcançar o inject. O popup pede e mostra.
  //
  // O ESTADO DOS DOIS CLIQUES VIVE NESTA PÁGINA, de propósito: o popup do Chrome fecha ao
  // clicar fora, e um ensaio guardado nele se perderia no caminho até o 2º clique. Aqui
  // ele sobrevive, e o popup pergunta o que existe quando abre.
  let resolverOcupado = false, resolverPronto = null, resolverUltimo = "";

  function _resolverEstado() {
    return { ocupado: resolverOcupado, texto: resolverUltimo,
             prontas: (resolverPronto && resolverPronto.resolvidos || []).length };
  }

  /** Roda o ensaio (ou a gravação, quando já há ensaio pronto) e devolve o que MOSTRAR. */
  async function resolverRodar() {
    if (resolverOcupado) return _resolverEstado();
    resolverOcupado = true;
    // O 2º clique GRAVA, e só depois de um ensaio que achou alguma coisa.
    const aplicar = !!(resolverPronto && resolverPronto.resolvidos && resolverPronto.resolvidos.length);
    try {
      const r = await b3ResolverAbertas(aplicar);
      if (r.erro) { resolverPronto = null; return _fim(r.erro, "erro"); }
      if (r.nada) {
        resolverPronto = null;
        return _fim(r.semCarimbo ? "Nenhuma aposta aberta com hora registrada"
                                 : "Nenhuma aposta aberta nesta conta", "");
      }
      const n = (r.resolvidos || []).length;
      // ⚠️ `confiavel:false` vem de "a casa devolveu vazio E a aposta de controle também
      // não voltou". Aí NÃO se pode dizer que as outras seguem abertas — é a diferença
      // entre não achar e não conseguir perguntar, e ela tem de aparecer para quem clicou.
      if (!r.confiavel && n === 0) {
        resolverPronto = null;
        return _fim("Não consegui confirmar: " +
                    (r.mecanismo || "recarregue a página e tente de novo"), "erro");
      }
      console.log("[SharpenUp] Resolver abertas:", r);
      if (aplicar) {
        resolverPronto = null;
        toastLocal(n + (n === 1 ? " aposta resolvida" : " apostas resolvidas"), true, 60);
        return _fim(n + (n === 1 ? " aposta gravada" : " apostas gravadas"), "ok");
      }
      if (n === 0) {
        resolverPronto = null;
        return _fim("Nenhuma resolveu ainda" + (r.confiavel ? "" : " (sem confirmação)"), "");
      }
      resolverPronto = r;
      return _fim(n + (n === 1 ? " pronta para gravar" : " prontas para gravar") +
                  " · clique de novo", "aviso");
    } catch (e) {
      // Qualquer coisa inesperada vira TEXTO. Um botão parado num "Procurando…" que nunca
      // termina é pior que um erro feio: quem clicou fica sem saber se espera.
      resolverPronto = null;
      return _fim("Falhou: " + String((e && e.message) || e).slice(0, 90), "erro");
    } finally {
      resolverOcupado = false;
    }
  }

  function _fim(texto, tipo) {
    resolverUltimo = texto;
    return { ocupado: false, texto: texto, tipo: tipo || "",
             prontas: (resolverPronto && resolverPronto.resolvidos || []).length };
  }

  async function sync() {
    let st; try { st = await get(); } catch (_) { return; }
    if (!st.token) { removeFab(); removeFrame(); removeDraw(); return; }
    if (st.modo === "texto") { removeFrame(); removeDraw(); ensureFab("texto"); return; }
    // modo print
    if (st.frameAtivo) {
      removeFab();
      if (st.frameRect) { removeDraw(); ensureFrame(st.frameRect, st.frameCount || 0); }
      else { removeFrame(); ensureDraw(); }
    } else { removeFrame(); removeDraw(); ensureFab("print"); }
  }

  chrome.storage.onChanged.addListener((ch, area) => {
    if (area !== "local") return;
    if ("frameCount" in ch && frame && !("frameAtivo" in ch) && !("frameRect" in ch)) { atualizarContador(ch.frameCount.newValue); return; }
    if ("token" in ch || "modo" in ch || "casa" in ch || "frameAtivo" in ch || "frameRect" in ch) sync();
  });
  chrome.runtime.onMessage.addListener((msg) => {
    if (!msg) return;
    if (msg.type === "CAPTURA_FIM") fimCaptura(!!msg.ok);
    else if (msg.type === "START_ROBOT") iniciarRobo();
  });

  // ── O POPUP PERGUNTA, ESTA PÁGINA RESPONDE ("Resolver apostas abertas") ──────
  // Listener PRÓPRIO, com `return true`: o de cima não responde nada e devolver uma
  // promise dali fecharia o canal antes da hora. `ESTADO` é o que o popup pinta ao abrir
  // (o ensaio guardado sobrevive ao popup fechar); `RODAR` faz o trabalho.
  chrome.runtime.onMessage.addListener((msg, _sender, responder) => {
    if (!msg) return;
    if (msg.type === "RESOLVER_ESTADO") { responder(_resolverEstado()); return true; }
    if (msg.type === "RESOLVER_RODAR") {
      resolverRodar().then(responder).catch((e) =>
        responder({ ocupado: false, tipo: "erro",
                    texto: "Falhou: " + String((e && e.message) || e).slice(0, 90), prontas: 0 }));
      return true;
    }
  });

  sync();
})();
