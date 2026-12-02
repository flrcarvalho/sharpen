// SharpenUp de ENSINO: a seção "Ensinar esta casa" do popup (F1, docs/PROPOSTA_ENSINAR_CASA.md).
//
// SÓ EXISTE NO BUILD ESPECIAL. `tools/build_ensino.py` copia o `extensor/`, põe este arquivo
// como `ensino.js` e o `tools/recon_casa.js` ao lado, e acrescenta o <script> no popup.html.
// O SharpenUp de todo mundo (o zip do `/extensao/download`) não tem nenhuma linha disto.
//
// Como funciona: o gravador é o `recon_casa.js`, injetado na aba no mundo MAIN pelo
// `chrome.scripting` (o manifest já tem `scripting` e `*://*/*`). O estado vive NA PÁGINA
// (`window.SharpenUpRecon`), e o popup lê de volta pelo resultado do `executeScript`. Recarregar
// a página mata a gravação, como no recon de console; o popup diz isso.
//
// Componentes: só classes que o popup já tem (`.resolver`, `.btn`, `.resolver-msg`). Nenhum
// estilo novo.
(function () {
  "use strict";

  const casca = document.getElementById("tela-conectado");
  if (!casca) return;

  const sec = document.createElement("section");
  sec.className = "resolver";
  sec.id = "ensino-wrap";
  const texto = document.createElement("p");
  texto.className = "resolver-msg";
  texto.style.marginTop = "0";
  const btnLigar = botao("Ensinar esta casa ao Sharpen", "btn btn--ghost btn--block btn--sm");
  const btnGuia = botao("O que falta gravar?", "btn btn--ghost btn--block btn--sm");
  const btnEnviar = botao("Enviar ao Sharpen", "btn btn--primary btn--block btn--sm");
  const guia = document.createElement("p");
  guia.className = "resolver-msg";
  sec.append(texto, btnLigar, btnGuia, btnEnviar, guia);
  casca.appendChild(sec);

  function botao(rotulo, cls) {
    const b = document.createElement("button");
    b.className = cls;
    b.textContent = rotulo;
    b.style.marginTop = "9px";
    return b;
  }

  function mostrar(estado) {
    btnLigar.hidden = estado !== "parado" && estado !== "consentir";
    btnGuia.hidden = estado !== "gravando";
    btnEnviar.hidden = estado !== "gravando";
  }

  let consentiu = false;

  async function aba() {
    const [t] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!t || !/^https?:/.test(t.url || "")) return null;
    return t;
  }

  async function naPagina(tab, func) {
    const [r] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, world: "MAIN", func });
    return r ? r.result : null;
  }

  async function chamar(caminho, corpo) {
    const base = await getApiBase();
    const { token } = await chrome.storage.local.get("token");
    const opts = corpo
      ? { method: "POST", headers: { "content-type": "application/json" },
          body: JSON.stringify({ token, ...corpo }) }
      : {};
    const url = base + caminho + (corpo ? "" : (caminho.includes("?") ? "&" : "?") + "token=" + encodeURIComponent(token || ""));
    const r = await fetch(url, opts);
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.detail || "O Sharpen recusou (" + r.status + ").");
    return d;
  }

  async function atualizar() {
    guia.textContent = "";
    const tab = await aba();
    if (!tab) { sec.hidden = true; return; }
    sec.hidden = false;
    let c = null;
    try {
      c = await naPagina(tab, () => (window.SharpenUpRecon && window.SharpenUpRecon.contagem)
        ? window.SharpenUpRecon.contagem() : null);
    } catch (_) { c = null; }
    if (c && c.ativo) {
      texto.textContent = "Gravando " + new URL(tab.url).host + ": " + c.capturas
        + " respostas, " + c.aposta + " com cara de aposta. Navegue pelas abas de apostas.";
      mostrar("gravando");
    } else if (consentiu) {
      texto.textContent = "O arquivo leva o seu histórico de apostas desta casa. Não leva "
        + "senha nem login. E-mail, CPF e nome são apagados pelo nome do campo, o que pode "
        + "falhar se a casa chamar o campo de outro jeito.";
      btnLigar.textContent = "Entendi, começar a gravar";
      mostrar("consentir");
    } else {
      texto.textContent = "A casa ainda não está no Sharpen? Grave a página de apostas e a "
        + "gente aprende a ler.";
      btnLigar.textContent = "Ensinar esta casa ao Sharpen";
      mostrar("parado");
    }
  }

  btnLigar.addEventListener("click", async () => {
    guia.textContent = "";
    try {
      const st = await chamar("/ensino/status");
      if (!st.liberado) { guia.textContent = st.motivo || "Conta não liberada."; return; }
      if (!consentiu) { consentiu = true; return atualizar(); }
      const tab = await aba();
      if (!tab) return;
      await chrome.scripting.executeScript({ target: { tabId: tab.id }, world: "MAIN",
                                             files: ["recon_casa.js"] });
      guia.textContent = "Gravando. Abra \"Minhas apostas\", passe pelas abas (abertas e "
        + "encerradas) e role a lista até o fim. Depois volte aqui.";
      atualizar();
    } catch (e) {
      guia.textContent = e.message || "Não deu para começar a gravação.";
    }
  });

  btnGuia.addEventListener("click", async () => {
    guia.textContent = "Perguntando...";
    try {
      const tab = await aba();
      const esboco = await naPagina(tab, () => window.SharpenUpRecon.esboco());
      const r = await chamar("/ensino/guia", { host: new URL(tab.url).host, esboco });
      const cob = r.cobertura || {};
      const marca = (k, n) => n + (cob[k] ? " ✓" : " —");
      guia.textContent = r.mensagem + "  [" + [marca("aberta", "Aberta"), marca("ganha", "Ganha"),
        marca("perdida", "Perdida"), marca("multipla", "Múltipla")].join(" · ") + "]";
    } catch (e) {
      guia.textContent = e.message || "Não deu para perguntar agora.";
    }
  });

  btnEnviar.addEventListener("click", async () => {
    guia.textContent = "Enviando...";
    btnEnviar.disabled = true;
    try {
      const tab = await aba();
      const pacote = await naPagina(tab, () => window.SharpenUpRecon.exportar());
      const r = await chamar("/ensino/enviar", {
        host: new URL(tab.url).host,
        versao: chrome.runtime.getManifest().version + "-ensino",
        pacote,
      });
      await naPagina(tab, () => window.SharpenUpRecon.parar());
      consentiu = false;
      await atualizar();
      guia.textContent = "Enviado (pacote #" + r.id + "). O Sharpen foi avisado e vai preparar a casa.";
    } catch (e) {
      guia.textContent = e.message || "O envio falhou. A gravação continua na página; tente de novo.";
    } finally {
      btnEnviar.disabled = false;
    }
  });

  atualizar();
})();
