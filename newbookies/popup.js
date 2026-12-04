// New Bookies [Sharpenup]: ensinar casa nova ao Sharpen (F1, docs/PROPOSTA_ENSINAR_CASA.md).
//
// Extensão À PARTE do SharpenUp, só para contas liberadas no /admin ("Liberar ensino"). Ela não
// captura nada: não tem robô de casa nem content script. Por isso convive com o SharpenUp no
// mesmo Chrome (duas cópias do SharpenUp misturam inject; esta não tem inject para misturar).
//
// Conta: o LOGIN do sharpen.bet neste Chrome. O fetch vai com `credentials: "include"` e a
// permissão de host no www.sharpen.bet faz o Chrome mandar o cookie de sessão. Sem pareamento.
//
// Gravador: `recon_casa.js` (de `tools/`, copiado pelo `tools/build_newbookies.py`), injetado na
// aba no mundo MAIN pelo `chrome.scripting`, com a permissão `activeTab` que o clique no ícone
// dá. O estado vive NA PÁGINA (`window.SharpenUpRecon`); recarregar a página mata a gravação, e
// o popup diz isso antes de começar.
"use strict";

const API = "https://www.sharpen.bet";
const $ = (id) => document.getElementById(id);
const VERSAO = chrome.runtime.getManifest().version;

let consentiu = false;

function tela(estado, texto) {
  $("texto").textContent = texto;
  $("btn-site").hidden = estado !== "sem-login";
  $("btn-ligar").hidden = estado !== "parado" && estado !== "consentir";
  $("btn-ligar").textContent = estado === "consentir" ? "Entendi, começar a gravar" : "Ensinar esta casa";
  $("gravando").hidden = estado !== "gravando";
}

function guia(msg, tom) {
  const p = $("guia");
  p.textContent = msg || "";
  p.className = "resolver-msg" + (tom ? " " + tom : "");
  p.hidden = !msg;
}

function conta(dono) {
  $("status-pill").className = "status " + (dono ? "on" : "off");
  $("status-txt").textContent = dono || "sem login";
}

async function chamar(caminho, corpo) {
  const opts = { credentials: "include" };
  if (corpo) {
    opts.method = "POST";
    opts.headers = { "content-type": "application/json" };
    opts.body = JSON.stringify(corpo);
  }
  const r = await fetch(API + caminho, opts);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || "O Sharpen recusou (" + r.status + ").");
  return d;
}

async function aba() {
  const [t] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!t || !/^https?:/.test(t.url || "")) return null;
  if (new URL(t.url).hostname.endsWith("sharpen.bet")) return null;
  return t;
}

async function naPagina(tab, func) {
  const [r] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, world: "MAIN", func });
  return r ? r.result : null;
}

async function atualizar() {
  let st;
  try {
    st = await chamar("/ensino/status");
  } catch (e) {
    conta("");
    return tela("erro", "Não consegui falar com o Sharpen. Confira a internet e abra de novo.");
  }
  conta(st.liberado ? st.dono : "");
  if (!st.logado) return tela("sem-login", st.motivo);
  if (!st.liberado) return tela("bloqueado", st.motivo);

  const tab = await aba();
  if (!tab) return tela("sem-casa", "Abra a casa que você quer ensinar, já logado nela, e clique aqui de novo.");
  const host = new URL(tab.url).host;
  let c = null;
  try {
    c = await naPagina(tab, () => (window.SharpenUpRecon && window.SharpenUpRecon.contagem)
      ? window.SharpenUpRecon.contagem() : null);
  } catch (_) { c = null; }
  if (c && c.ativo) {
    return tela("gravando", "Gravando " + host + ": " + c.capturas + " respostas, " + c.aposta
      + " com cara de aposta. Passe pelas abas de apostas e role até o fim.");
  }
  if (consentiu) {
    return tela("consentir", "O arquivo leva o seu histórico de apostas de " + host + ". Não leva "
      + "senha nem login. E-mail, CPF e nome são apagados pelo nome do campo, o que pode falhar "
      + "se a casa chamar o campo de outro jeito. Não recarregue a página enquanto grava: "
      + "recarregar apaga a gravação.");
  }
  return tela("parado", host + " ainda não está no Sharpen? Grave a página de apostas e a gente "
    + "aprende a ler.");
}

$("btn-site").addEventListener("click", () => chrome.tabs.create({ url: API + "/" }));

$("btn-ligar").addEventListener("click", async () => {
  guia("");
  if (!consentiu) { consentiu = true; return atualizar(); }
  try {
    const tab = await aba();
    if (!tab) return atualizar();
    await chrome.scripting.executeScript({ target: { tabId: tab.id }, world: "MAIN",
                                           files: ["recon_casa.js"] });
    consentiu = false;
    await atualizar();
    guia("Abra \"Minhas apostas\", passe pelas abas (abertas e encerradas) e role cada lista "
      + "até o fim. Depois clique no New Bookies de novo.");
  } catch (e) {
    guia(e.message || "Não deu para começar a gravação.", "erro");
  }
});

$("btn-guia").addEventListener("click", async () => {
  guia("Perguntando…");
  try {
    const tab = await aba();
    const esboco = await naPagina(tab, () => window.SharpenUpRecon.esboco());
    const r = await chamar("/ensino/guia", { host: new URL(tab.url).host, esboco });
    const cob = r.cobertura || {};
    const marca = (k, n) => n + (cob[k] ? " ✓" : " —");
    guia(r.mensagem + "  [" + [marca("aberta", "Aberta"), marca("ganha", "Ganha"),
      marca("perdida", "Perdida"), marca("multipla", "Múltipla")].join(" · ") + "]",
      r.pronto ? "ok" : "");
  } catch (e) {
    guia(e.message || "Não deu para perguntar agora.", "erro");
  }
});

$("btn-enviar").addEventListener("click", async () => {
  guia("Enviando…");
  $("btn-enviar").disabled = true;
  try {
    const tab = await aba();
    const pacote = await naPagina(tab, () => window.SharpenUpRecon.exportar());
    const r = await chamar("/ensino/enviar", { host: new URL(tab.url).host,
                                               versao: "newbookies-" + VERSAO, pacote });
    await naPagina(tab, () => window.SharpenUpRecon.parar());
    await atualizar();
    guia("Enviado (pacote #" + r.id + "). O Sharpen foi avisado e vai preparar a casa.", "ok");
  } catch (e) {
    guia(e.message || "O envio falhou. A gravação continua na página; tente de novo.", "erro");
  } finally {
    $("btn-enviar").disabled = false;
  }
});

$("ver").textContent = "v" + VERSAO;
atualizar();
