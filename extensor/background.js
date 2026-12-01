// Service worker: recebe a região da moldura (content.js), tira o print da aba
// visível, recorta e envia para a ponte (/captura/enviar) autenticado pelo token.
// Ao fim avisa o content.js (CAPTURA_FIM {ok}) pra a moldura reaparecer e o
// contador subir só em envio real.
importScripts("config.js", "cru.js");   // cru.js: o cru da casa para o servidor (s409)

// s459 (auditoria de 17/11, EXTENSÃO A2): atualizar a extensão NÃO descarrega o inject que já
// está rodando nas abas abertas (ele vive no mundo da página). O inject velho continua com o
// gancho no `fetch`, e o novo nem instala o dele: medido, o conserto da Thunderpick entregou
// 0 de 18 bilhetes na aba aberta antes da atualização, e 18 de 18 depois do F5. Guardar o
// instante da atualização deixa o popup saber se a aba é anterior a ela (`capturar`).
chrome.runtime.onInstalled.addListener((d) => {
  if (d && (d.reason === "install" || d.reason === "update")) {
    try { chrome.storage.local.set({ atualizadaEm: Date.now() }); } catch (_) {}
  }
});

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg && msg.type === "CAPTURAR_REGIAO") {
    capturarRegiao(msg, sender.tab)
      .then((ok) => { sendResponse({ ok }); avisarFim(sender.tab.id, ok); })
      .catch((e) => { sendResponse({ ok: false, erro: String(e && e.message || e) }); avisarFim(sender.tab.id, false); });
    return true; // resposta assíncrona
  }
  // CRU (s409): responde NA HORA e envia por trás. Nunca afeta o texto nem a sessão.
  if (msg && msg.type === "ENVIAR_CRU") {
    try { sendResponse({ ok: true }); } catch (e) {}
    try { enviarCru(msg.familia, msg.itens, sender.tab).catch(() => {}); } catch (e) {}
    return false;
  }
  if (msg && msg.type === "ENVIAR_TEXTO") {
    // s471: responde o OBJETO de `enviarTexto` ({ok, motivo, tipo}), não só o booleano. Quem
    // pediu (content e popup) precisa distinguir "a rede caiu" de "o servidor recusou": com
    // só o {ok}, os dois diziam "a conexão caiu" para uma recusa de conta errada (Jonathan).
    enviarTexto(msg.texto, sender.tab, msg.parcial).then((r) => sendResponse(r))
      .catch((e) => sendResponse({ ok: false, tipo: "rede", motivo: String((e && e.message) || e) }));
    return true;
  }
  // ── "Resolver apostas abertas" (bet365) ────────────────────────────────────
  // Passa por aqui, e não direto do content, por um motivo só: **o token da sessão vive
  // neste service worker**. O content roda na página da casa e nunca vê o token — é o mesmo
  // desenho do envio de captura.
  if (msg && msg.type === "RESOLVER_ABERTAS") {
    resolverAbertas(msg).then(sendResponse).catch((e) =>
      sendResponse({ ok: false, erro: String((e && e.message) || e) }));
    return true;
  }
});

// ── Retomada do robô depois do recarregamento automático (s410) ─────────────────────────
// O popup recarregou a aba de um espelho da 1xBet em domínio novo para o `x1_inject` entrar
// cedo (ver `x1RecarregarSeAtrasado` no popup.js) e fechou. Quem dispara o robô é este
// ouvinte, UMA vez: a pendência sai do storage antes do envio, vale 90 s e só na mesma aba
// e no mesmo host (o operador pode ter navegado para outro site enquanto isso).
chrome.tabs.onUpdated.addListener((tabId, info, tab) => {
  if (info.status !== "complete") return;
  retomarRobo(tabId, tab).catch(() => {});
});

async function retomarRobo(tabId, tab) {
  const { roboPendente: p } = await chrome.storage.local.get("roboPendente");
  if (!p || p.tabId !== tabId) return false;
  await chrome.storage.local.remove("roboPendente");
  if (Date.now() > p.ate) return false;
  let host = "";
  try { host = new URL((tab && tab.url) || "").hostname; } catch (_) {}
  if (host !== p.host) return false;
  // O content.js entra em `document_idle`; no `complete` ele quase sempre já ouve, mas não é
  // garantido. Tenta por até 5 s.
  for (let i = 0; i < 10; i++) {
    try { await chrome.tabs.sendMessage(tabId, { type: "START_ROBOT" }); return true; } catch (_) {}
    await new Promise((ok) => setTimeout(ok, 500));
  }
  return false;
}

/** Ponte do "Resolver apostas abertas": busca os alvos, ou aplica o que a casa devolveu. */
async function resolverAbertas(msg) {
  const { token } = await chrome.storage.local.get("token");
  if (!token) return { ok: false, erro: "Não conectado. Cole o código no popup da extensão." };
  const base = await getApiBase();
  const q = "token=" + encodeURIComponent(token);
  try {
    if (msg.fase === "alvos") {
      const r = await fetch(`${base}/captura/abertas?${q}`);
      if (r.status === 401) return { ok: false, erro: "Sessão expirou — reconecte no popup." };
      if (!r.ok) return { ok: false, erro: "Erro ao buscar as abertas (" + r.status + ")." };
      return { ok: true, dados: await r.json() };
    }
    // Fase "aplicar". `aplicar:false` é ENSAIO — o padrão, e o que o 1º clique manda.
    const r = await fetch(`${base}/captura/resolver-abertas?${q}`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ encontrados: msg.encontrados || [], aplicar: !!msg.aplicar }),
    });
    if (r.status === 401) return { ok: false, erro: "Sessão expirou — reconecte no popup." };
    if (!r.ok) return { ok: false, erro: "Erro ao aplicar (" + r.status + ")." };
    return { ok: true, dados: await r.json() };
  } catch (e) {
    return { ok: false, erro: "Falha de rede: " + String((e && e.message) || e) };
  }
}

function avisarFim(tabId, ok) {
  try { chrome.tabs.sendMessage(tabId, { type: "CAPTURA_FIM", ok: !!ok }); } catch (_) {}
}

// Domínio da aba de onde veio a captura → o backend amarra casa↔site (recusa gravar a
// captura de um site no slot de outra casa). Vazio se a URL não parsear.
function hostDaAba(tab) {
  try { return new URL(tab.url).hostname; } catch (e) { return ""; }
}

async function capturarRegiao(msg, tab) {
  const { rect, dpr, vw, vh } = msg;
  // Print da viewport visível (já sem a moldura, que se escondeu antes de mandar).
  const dataUrl = await chrome.tabs.captureVisibleTab(tab.windowId, { format: "png" });
  const bmp = await createImageBitmap(await (await fetch(dataUrl)).blob());

  // Escala REAL da foto: largura/altura da imagem ÷ viewport (innerWidth/Height).
  // A região vem em px CSS → multiplica pela escala real. Isso é exato mesmo se o
  // dpr do navegador ≠ escala do print (zoom / escala do Windows) — o que antes
  // cortava a direita/baixo. Fallback no dpr se a viewport não veio.
  const scaleX = vw ? bmp.width / vw : (dpr || 1);
  const scaleY = vh ? bmp.height / vh : (dpr || 1);
  const sx = Math.max(0, Math.round(rect.x * scaleX));
  const sy = Math.max(0, Math.round(rect.y * scaleY));
  const sw = Math.min(bmp.width - sx, Math.round(rect.width * scaleX));
  const sh = Math.min(bmp.height - sy, Math.round(rect.height * scaleY));
  if (sw < 4 || sh < 4) throw new Error("Região muito pequena.");

  const canvas = new OffscreenCanvas(sw, sh);
  const ctx = canvas.getContext("2d");
  ctx.drawImage(bmp, sx, sy, sw, sh, 0, 0, sw, sh);
  const blob = await canvas.convertToBlob({ type: "image/png" });

  return await enviarCaptura(blob, tab);   // true só se enviou de fato
}

async function enviarCaptura(blob, tab) {
  const { token } = await chrome.storage.local.get("token");
  if (!token) {
    await sinalizar(tab, false, "Não conectado. Cole o código no popup da extensão.");
    return false;
  }
  const base = await getApiBase();
  const fd = new FormData();
  fd.append("token", token);
  fd.append("tipo", "imagem");
  fd.append("versao", chrome.runtime.getManifest().version);
  fd.append("imagem", blob, "captura.png");
  const origem = hostDaAba(tab);
  if (origem) fd.append("origem", origem);

  let r;
  try {
    r = await fetch(`${base}/captura/enviar`, { method: "POST", body: fd });
  } catch (e) {
    await sinalizar(tab, false, "Falha de rede ao enviar. Tente de novo.");
    return false;
  }

  if (r.status === 401) {
    // Sessão/token caiu — limpa e pede reconexão.
    await chrome.storage.local.remove(["token", "casa", "parceiro", "modo", "dono", "codigo"]);
    await chrome.storage.local.set({ lastError: "Sessão expirou. Gere um novo código no dashboard e reconecte." });
    await sinalizar(tab, false, "Sessão expirou — reconecte no popup.");
    return false;
  }
  if (!r.ok) {
    await sinalizar(tab, false, await motivoDoServidor(r, "Erro ao enviar (" + r.status + ")."));
    return false;
  }
  await sinalizar(tab, true, "Enviado ✓");
  return true;
}

// Envia o texto colhido pelo robô (modo Betano) → /captura/enviar tipo=texto.
// `parcial` (6.5, s460): o motivo, quando a rodada coletou bilhetes mas o inject reportou erro
// no meio. Vai ao servidor só para o log da captura; o texto não muda.
// Devolve { ok, tipo, motivo } (s471). `tipo`: "rede" (o fetch nem chegou), "sessao" (401 ou
// sem token: reconectar resolve) ou "recusa" (o servidor respondeu e disse NÃO, com o motivo
// dele: conta errada, casa errada, fila cheia). Só "rede" é "a conexão caiu".
async function enviarTexto(texto, tab, parcial) {
  const { token } = await chrome.storage.local.get("token");
  if (!token) {
    const motivo = "Não conectado. Cole o código no popup.";
    await sinalizar(tab, false, motivo);
    return { ok: false, tipo: "sessao", motivo };
  }
  if (!texto || !texto.trim()) {
    await sinalizar(tab, false, "Nada para enviar.");
    return { ok: false, tipo: "recusa", motivo: "Nada para enviar." };
  }
  const base = await getApiBase();
  const fd = new FormData();
  fd.append("token", token);
  fd.append("tipo", "texto");
  fd.append("versao", chrome.runtime.getManifest().version);
  fd.append("texto", texto);
  const origem = hostDaAba(tab);
  if (origem) fd.append("origem", origem);
  if (parcial) fd.append("parcial", String(parcial).slice(0, 300));
  let r;
  try {
    r = await fetch(`${base}/captura/enviar`, { method: "POST", body: fd });
  } catch (e) {
    await sinalizar(tab, false, "Falha de rede ao enviar. Tente de novo.");
    return { ok: false, tipo: "rede", motivo: "Falha de rede ao enviar." };
  }
  if (r.status === 401) {
    await chrome.storage.local.remove(["token", "casa", "parceiro", "modo", "dono", "codigo"]);
    await chrome.storage.local.set({ lastError: "Sessão expirou. Gere um novo código no dashboard e reconecte." });
    await sinalizar(tab, false, "Sessão expirou — reconecte no popup.");
    return { ok: false, tipo: "sessao", motivo: "Sessão expirou. Reconecte no popup." };
  }
  if (!r.ok) {
    const motivo = await motivoDoServidor(r, "Erro ao enviar (" + r.status + ").");
    await chrome.storage.local.set({ lastError: motivo });
    await sinalizar(tab, false, motivo);
    // 5xx sem explicação é o servidor caído, não uma decisão dele: conta como rede.
    const tipo = (r.status >= 500 && motivo.startsWith("Erro ao enviar (")) ? "rede" : "recusa";
    return { ok: false, tipo, motivo, status: r.status };
  }
  await sinalizar(tab, true, "Bilhetes enviados ✓");
  return { ok: true };
}

// s459 (auditoria de 17/11, TRAVAS A2): o servidor explica cada recusa ("Conta incompatível:
// 9 de 10 bilhetes já são da conta X…", "Fila cheia…", "Captura grande demais…"), e a extensão
// trocava tudo por texto fixo — todo 409 virava "Casa incompatível", inclusive o de conta
// errada, e a trava com saída virava trava sem saída. Agora a mensagem do servidor chega.
async function motivoDoServidor(r, padrao) {
  try {
    const j = await r.clone().json();
    const d = j && j.detail;
    if (typeof d === "string" && d.trim()) return d.trim().slice(0, 400);
  } catch (_) {}
  return padrao;
}

// Feedback na própria página (badge + toast), já que o popup costuma estar fechado.
async function sinalizar(tab, ok, texto) {
  try {
    chrome.action.setBadgeBackgroundColor({ color: ok ? "#2BC07E" : "#E5484D" });
    chrome.action.setBadgeText({ text: ok ? "✓" : "!", tabId: tab.id });
    setTimeout(() => chrome.action.setBadgeText({ text: "", tabId: tab.id }), 4000);
  } catch (_) {}
  try {
    await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: mostrarToast,
      args: [texto, ok],
    });
  } catch (_) {}
}

// Injetada na página: um toast discreto no rodapé.
function mostrarToast(texto, ok) {
  const t = document.createElement("div");
  t.textContent = texto;
  const s = t.style;
  s.setProperty("position", "fixed");
  s.setProperty("bottom", "22px");
  s.setProperty("left", "50%");
  s.setProperty("transform", "translateX(-50%)");
  s.setProperty("z-index", "2147483647");
  s.setProperty("font", "13px/1.4 system-ui, -apple-system, sans-serif");
  s.setProperty("color", "#fff");
  s.setProperty("background", ok ? "#1B7F4E" : "#B3363B");
  s.setProperty("padding", "10px 16px");
  s.setProperty("border-radius", "10px");
  s.setProperty("box-shadow", "0 8px 24px rgba(0,0,0,.35)");
  s.setProperty("opacity", "0");
  s.setProperty("transition", "opacity .18s ease");
  document.body.appendChild(t);
  requestAnimationFrame(() => (t.style.opacity = "1"));
  setTimeout(() => {
    t.style.opacity = "0";
    setTimeout(() => t.remove(), 250);
  }, 2200);
}
