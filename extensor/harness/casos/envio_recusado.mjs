// O AVISO de envio que falhou (s471). Não é uma casa: é o gate de que a extensão diz a causa
// certa quando o texto colhido não sobe.
//
// O caso: o Jonathan capturou a GiroCerto logado na Talita R#05 com a extensão pareada na
// #03 Rafael. O servidor recusou com 409 ("Conta incompatível: 37 de 49 bilhetes…"), o
// background repassou o motivo, e o toast fixo do content.js COBRIU esse aviso com "a conexão
// caiu no envio". O popup repetia "confira a conexão". O tester reinstalou a extensão.
//
//   (a) `enviarTexto` (background.js) devolve {ok, tipo, motivo}: 409 com detail → "recusa"
//       com o texto do servidor; fetch que lança → "rede"; 401 → "sessao"; 5xx sem detail →
//       "rede"; 200 → ok. E o ouvinte ENVIAR_TEXTO repassa o OBJETO, não só o booleano;
//   (b) `_avisoEnvioFalhou` (content.js) só diz "a conexão caiu" para rede/sem resposta, e na
//       recusa mostra o motivo do servidor;
//   (c) `_pendAnotar` grava a causa na rodada guardada (é dela que o banner do popup lê).
//
// O que NÃO cobre: o popup.js (`_restoGuardado` e o banner; o popup não carrega no sandbox) e
// o navegador de verdade (fetch, chrome.* e FormData são dublês ou os do Node).
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { EXT, carregarContent } from "../sandbox.mjs";

export const casa = "ENVIO (aviso de falha)";

const MOTIVO_409 = "Conta incompatível: 37 de 49 bilhetes desta captura já são da conta " +
  "Talita R#05 [Richard], não da #03 Rafael [Richard]. Confira qual conta está logada na GiroCerto.";

function carregarBackground(resposta) {
  const storage = { token: "tok" };
  const ouvintes = [];
  const noop = () => {};
  const ctx = {
    console, JSON, Math, Date, Array, Object, String, Number, Set, Map, Promise, URL, FormData,
    setTimeout, clearTimeout,
    importScripts: noop,
    getApiBase: async () => "https://sharpen.test",
    chrome: {
      runtime: { onInstalled: { addListener: noop }, onMessage: { addListener: (f) => ouvintes.push(f) },
                 getManifest: () => ({ version: "9.9.9" }) },
      tabs: { onUpdated: { addListener: noop }, sendMessage: noop },
      action: { setBadgeBackgroundColor: noop, setBadgeText: noop },
      scripting: { executeScript: async () => {} },
      storage: { local: {
        get: async (k) => (Array.isArray(k) ? k : [k]).reduce((o, x) => { if (x in storage) o[x] = storage[x]; return o; }, {}),
        set: async (o) => { Object.assign(storage, o); },
        remove: async (k) => { for (const x of (Array.isArray(k) ? k : [k])) delete storage[x]; },
      } },
    },
    fetch: async () => {
      if (resposta === "rede") throw new TypeError("Failed to fetch");
      const { status, corpo } = resposta;
      const r = { ok: status >= 200 && status < 300, status,
                  json: async () => { if (corpo === undefined) throw new Error("sem json"); return corpo; } };
      r.clone = () => r;
      return r;
    },
  };
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(path.join(EXT, "background.js"), "utf8") +
    "\nglobalThis.__bg = { enviarTexto };", ctx, { filename: "background.js" });
  return { enviarTexto: ctx.__bg.enviarTexto, ouvintes, storage };
}

export async function rodar() {
  const falhas = [];
  let testes = 0;
  const ok = (cond, msg) => { testes++; if (!cond) falhas.push(msg); };
  const aba = { id: 1, url: "https://girocerto.bet.br/" };

  // ── (a) a causa sai do background ─────────────────────────────────────────────────────
  {
    const b = carregarBackground({ status: 409, corpo: { detail: MOTIVO_409 } });
    const r = await b.enviarTexto("[Código: 1]\nbilhete", aba, "");
    ok(r && r.ok === false && r.tipo === "recusa", "409: devia ser recusa, veio " + JSON.stringify(r));
    ok(r && r.motivo === MOTIVO_409, "409: o motivo devia ser o do servidor, veio " + JSON.stringify(r && r.motivo));
  }
  {
    const r = await carregarBackground("rede").enviarTexto("x", aba, "");
    ok(r && r.ok === false && r.tipo === "rede", "fetch que lança: devia ser rede, veio " + JSON.stringify(r));
  }
  {
    const b = carregarBackground({ status: 401, corpo: { detail: "Token inválido" } });
    const r = await b.enviarTexto("x", aba, "");
    ok(r && r.tipo === "sessao", "401: devia ser sessao, veio " + JSON.stringify(r));
    ok(!("token" in b.storage), "401: devia limpar o token");
  }
  {
    const r = await carregarBackground({ status: 502 }).enviarTexto("x", aba, "");
    ok(r && r.tipo === "rede", "502 sem detail: servidor caído conta como rede, veio " + JSON.stringify(r));
  }
  {
    const r = await carregarBackground({ status: 200, corpo: {} }).enviarTexto("x", aba, "");
    ok(r && r.ok === true, "200: devia ser ok, veio " + JSON.stringify(r));
  }
  // O ouvinte repassa o objeto: era aqui que o motivo morria (`sendResponse({ ok })`).
  {
    const b = carregarBackground({ status: 409, corpo: { detail: MOTIVO_409 } });
    const resp = await new Promise((res) => {
      const assinc = b.ouvintes[0]({ type: "ENVIAR_TEXTO", texto: "x", parcial: "" }, { tab: aba }, res);
      ok(assinc === true, "ouvinte ENVIAR_TEXTO devia responder assíncrono (return true)");
    });
    ok(resp && resp.tipo === "recusa" && resp.motivo === MOTIVO_409,
       "ouvinte: devia repassar {tipo, motivo}, veio " + JSON.stringify(resp));
  }

  // ── (b) o texto do aviso na página ─────────────────────────────────────────────────────
  const { pegar, storage } = carregarContent();
  const aviso = pegar("_avisoEnvioFalhou");
  {
    const t = aviso(49, { ok: false, tipo: "recusa", motivo: MOTIVO_409 });
    ok(t.includes(MOTIVO_409), "recusa: o aviso devia trazer o motivo do servidor, veio " + t);
    ok(!/conex[ãa]o caiu/i.test(t), "recusa: o aviso NÃO pode dizer 'a conexão caiu', veio " + t);
    ok(t.startsWith("49 "), "recusa: o aviso devia contar os 49 guardados, veio " + t);
  }
  ok(/conex[ãa]o caiu/i.test(aviso(49, { ok: false, tipo: "rede", motivo: "Falha de rede ao enviar." })),
     "rede: o aviso devia dizer que a conexão caiu");
  ok(/conex[ãa]o caiu/i.test(aviso(49, null)), "sem resposta: o aviso devia dizer que a conexão caiu");
  ok(/sess[ãa]o expirou/i.test(aviso(49, { ok: false, tipo: "sessao", motivo: "x" })),
     "sessao: o aviso devia dizer que a sessão expirou");

  // ── (d) a cadeia INTEIRA: `_enviarRodada` do content → ouvinte do background → 409 ─────
  // O `sendMessage` do content é ligado ao ouvinte REAL do background (o `chrome.runtime`
  // de verdade só serializa o objeto). Cada toast criado na página é anotado, com o tempo.
  async function rodada(resposta) {
    const bg = carregarBackground(resposta);
    const ct = carregarContent();
    const toasts = [];
    ct.pegar("chrome").runtime.sendMessage = (msg) =>
      new Promise((res) => bg.ouvintes[0](JSON.parse(JSON.stringify(msg)), { tab: aba }, (r) => res(JSON.parse(JSON.stringify(r)))));
    ct.pegar("document").createElement = () => {
      const el = { style: { setProperty: () => {} }, remove: () => {}, textContent: "" };
      toasts.push(el);
      return el;
    };
    const tempos = [];
    ct.pegar("globalThis.setTimeout = (f, ms) => { globalThis.__tempos = (globalThis.__tempos || []).concat([ms]); return 0; }");
    const resp = await ct.pegar("_enviarRodada")("[Código: 1]\nbilhete", 49,
      { casa: "GiroCerto", parceiro: "#03 Rafael [Richard]", dono: "Jonathan" }, "");
    tempos.push(...(ct.pegar("globalThis.__tempos") || []));
    return { resp, textos: toasts.map((t) => t.textContent), tempos, fila: ct.storage.enviosPendentes || [] };
  }
  {
    const r = await rodada({ status: 409, corpo: { detail: MOTIVO_409 } });
    const ultimo = r.textos[r.textos.length - 1] || "";
    ok(ultimo.includes(MOTIVO_409) && !/conex[ãa]o caiu/i.test(ultimo),
       "cadeia 409: o último toast devia trazer o motivo e não 'a conexão caiu', veio " + JSON.stringify(r.textos));
    ok(r.tempos.includes(12000), "cadeia 409: o toast da recusa devia ficar 12 s, tempos " + JSON.stringify(r.tempos));
    ok(r.fila.length === 1 && r.fila[0].falhaTipo === "recusa" && r.fila[0].falhaMotivo === MOTIVO_409,
       "cadeia 409: a rodada devia seguir guardada com a causa, fila " + JSON.stringify(r.fila.map((p) => [p.falhaTipo, p.n])));
  }
  {
    const r = await rodada("rede");
    const ultimo = r.textos[r.textos.length - 1] || "";
    ok(/conex[ãa]o caiu/i.test(ultimo), "cadeia rede: o último toast devia dizer que a conexão caiu, veio " + ultimo);
    ok(r.fila.length === 1, "cadeia rede: a rodada devia seguir guardada");
  }
  {
    const r = await rodada({ status: 200, corpo: {} });
    ok(r.resp && r.resp.ok && r.fila.length === 0, "cadeia 200: a rodada devia sair da fila, fila " + r.fila.length);
    ok(!r.textos.some((t) => /NÃO enviados|conex[ãa]o caiu|recusou/i.test(t)),
       "cadeia 200: nenhum aviso de falha, veio " + JSON.stringify(r.textos));
  }

  // ── (c) a causa fica anotada na rodada guardada ────────────────────────────────────────
  {
    storage.enviosPendentes = [{ id: "a", n: 49 }, { id: "b", n: 3 }];
    await pegar("_pendAnotar")("a", "recusa", MOTIVO_409);
    const [a, b] = storage.enviosPendentes;
    ok(a.falhaTipo === "recusa" && a.falhaMotivo === MOTIVO_409 && a.n === 49,
       "anotar: a rodada 'a' devia guardar tipo e motivo, veio " + JSON.stringify(a));
    ok(!("falhaTipo" in b), "anotar: a rodada 'b' não devia ser tocada");
  }
  return { falhas, testes };
}
