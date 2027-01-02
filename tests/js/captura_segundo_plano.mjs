// s490 (Feca, 02/01/2027: "ao escanear uma casa, já passo pra outra"). Trocar de conta com a
// captura recebida não pode cancelar o processamento dela: o lote segue em segundo plano.
//
// RECORTA do `index.html` de produção o trecho do `let extAck` até a `desconectarExtensao` e a
// `_enviarLote`, e roda os dois num `vm` com relógio, fetch e DOM dublados. Confere:
//   1. captura no formulário + troca → processa na conta QUE SAIU, e o formulário fica vazio;
//   2. troca antes de a tela buscar a captura na fila → busca, processa e confirma (ack);
//   3. formulário mexido → nada segue, e a ponte não é tomada;
//   4. leitura anterior da conta rodando → espera acabar;
//   5. a ponte só fecha no fim, e captura que chega logo depois do envio também é processada;
//   6. nada capturado → fecha a ponte sem processar;
//   7. o pedido ao /extrair leva casa e conta do lote, não da tela.
//   8. prints: espera de 5 s, e o que passa do limite vai no lote seguinte.
// E, no texto do arquivo: as duas saídas da conta chamam `_extPassarAdiante` ANTES de trocar.
//
// NÃO cobre: o `runExtractionCard`, a aparência do aviso e a aba fechada no meio.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import vm from 'node:vm';

const AQUI = dirname(fileURLToPath(import.meta.url));
const ALVO = process.env.ALVO_INDEX || join(AQUI, '..', '..', 'app', 'static', 'index.html');
const HTML = readFileSync(ALVO, 'utf8').split('\r\n').join('\n');
const recorte = (a, b) => {
  const i = HTML.indexOf(a), f = HTML.indexOf(b, i);
  if (i < 0 || f < 0) { console.error('FAIL: sumiu do index.html: ' + a); process.exit(1); }
  return HTML.slice(i, f);
};
const PONTE = recorte('let extAck = [];', 'function desconectarExtensao(');
const ENVIO = recorte('async function _enviarLote(', '// ── Grade ──');

let falhas = 0;
const ok = (c, m) => { if (!c) { falhas++; console.error('FAIL: ' + m); } else console.log('ok: ' + m); };

function montar({ texto = '', lote = true } = {}) {
  const els = { texto: { value: texto }, 'data-ref': { value: '2027-01-02' } };
  const m = { agora: 1000, timers: [], fila: [], urls: [], enviados: [], encerrada: 0, els };
  class Relogio extends Date { constructor() { super(m.agora); } static now() { return m.agora; } }
  const ctx = {
    console, Date: Relogio, encodeURIComponent,
    document: { getElementById: (id) => els[id] },
    fetch: async (u) => {
      if (u.endsWith('/encerrar')) { m.encerrada++; return { ok: true }; }
      m.urls.push(u);
      return { status: 200, ok: true, json: async () => ({ conectado: true, capturas: m.fila.slice() }) };
    },
    setTimeout: (fn, ms) => { m.timers.push({ fn, em: m.agora + ms }); return m.timers.length; },
    clearTimeout() {}, clearInterval() {}, extStatus() {}, setStatus() {},
    b64ParaFile: () => ({ img: 1 }), adicionarArquivos() {}, IMG_MAX: 15,
    arquivos: [], csvFiles: [], xlsFiles: [], pdfFiles: [],
    parceiroSelecionado: { id: 7, casa: 'Jogano', nome: 'Feca [Eu]' },
    extSessao: { sessao_id: 's1', parceiro_id: 7 },
    extCapturaParceiro: 7, extConectadoAviso: true, _procPorConta: new Map(),
    limparExtrator: () => { els.texto.value = ''; },
    _arquivadaConfirmada: new Set(), hojeISO: () => '2027-01-02', URL: { createObjectURL: () => 'u' },
    FormData: class { constructor() { this.c = {}; } append(k, v) { this.c[k] = v; } },
    createExtractionCard: () => ({}),
    runExtractionCard: (form, card, parceiro, l) => m.enviados.push({ form: form.c, parceiro, lote: l, em: m.agora }),
  };
  vm.createContext(ctx);
  vm.runInContext(PONTE + ENVIO + '\n;globalThis.__sai = _extPassarAdiante;'
    + '\n;globalThis.__lote = (l) => { _extLote = l; };\n;globalThis.__fundo = () => _extFundo.size;', ctx);
  if (lote && texto) ctx.__lote({ parceiro_id: 7, texto, n_arquivos: 0 });
  m.ctx = ctx;
  m.trocar = () => { const r = ctx.__sai(); ctx.parceiroSelecionado = { id: 9, casa: 'Weiss', nome: 'Outra' }; return r; };
  m.andar = async (ms) => {
    const fim = m.agora + ms;
    for (;;) {
      await new Promise(r => setImmediate(r));
      const t = m.timers.filter(x => x.em <= fim).sort((a, b) => a.em - b.em)[0];
      if (!t) break;
      m.timers.splice(m.timers.indexOf(t), 1); m.agora = t.em; t.fn();
    }
    m.agora = fim;
  };
  return m;
}

{ // 1 e 7
  const m = montar({ texto: '[Código: 1] Stake: 10' });
  ok(m.trocar() === true, '1: a troca diz que algo seguiu');
  ok(m.els.texto.value === '' && m.ctx.extSessao === null, '1: o lote saiu do formulário e a ponte é do job');
  ok(m.ctx.__fundo() === 1, '1: há trabalho em segundo plano');
  await m.andar(4000);
  ok(m.enviados.length === 1, '1: processou uma vez (' + m.enviados.length + ')');
  const e = m.enviados[0] || { form: {}, parceiro: {} };
  ok(e.parceiro.id === 7 && e.form.casa === 'Jogano' && e.form.parceiro === 'Feca [Eu]', '7: na conta que saiu da tela');
  ok(e.form.texto === '[Código: 1] Stake: 10' && e.form.data_referencia === '02/01/2027', '7: com o texto e a data do lote');
  ok(m.encerrada === 0, '5: a ponte segue aberta logo depois do envio');
  m.fila = [{ id: 'z', tipo: 'texto', data: 'chegou depois' }];
  await m.andar(20000);
  ok(m.enviados.length === 2 && m.enviados[1].form.texto === 'chegou depois', '5: captura logo depois do envio também entra');
  await m.andar(30000);
  ok(m.encerrada === 1 && m.ctx.__fundo() === 0 && m.enviados.length === 2, '5: no fim fecha a ponte, uma vez, sem repetir');
}
{ // 2
  const m = montar();
  m.fila = [{ id: 'a', tipo: 'texto', data: '[Código: 2]' }];
  m.trocar();
  await m.andar(1300);
  ok(m.enviados.length === 0, '2: espera a fila calar');
  await m.andar(4000);
  ok(m.enviados.length === 1 && m.enviados[0].form.texto === '[Código: 2]', '2: captura ainda na fila é buscada e processada');
  ok(m.urls.some(u => u.endsWith('ack=a')), '2: e confirmada');
}
{ // 3
  const m = montar({ texto: 'colado à mão', lote: false });
  ok(m.trocar() === false && m.ctx.extSessao !== null && m.els.texto.value === 'colado à mão', '3: lote mexido fica como está');
  await m.andar(20000);
  ok(m.enviados.length === 0, '3: e não é processado sozinho');
}
{ // 4
  const m = montar({ texto: 'T' });
  m.ctx._procPorConta.set(7, { fim: null });
  m.trocar();
  await m.andar(10000);
  ok(m.enviados.length === 0, '4: espera a leitura anterior da conta');
  m.ctx._procPorConta.get(7).fim = {};
  await m.andar(2000);
  ok(m.enviados.length === 1, '4: e processa quando ela acaba');
}
{ // 6
  const m = montar();
  m.trocar();
  await m.andar(5000);
  ok(m.enviados.length === 0 && m.encerrada === 1 && m.ctx.__fundo() === 0, '6: nada capturado: só fecha a ponte');
}
{ // 8: prints
  const m = montar();
  const todas = Array.from({ length: 17 }, (_, i) => ({ id: 'i' + i, tipo: 'imagem', data: 'x' }));
  m.ctx.fetch = async (u) => {   // fila de verdade: sai só o que foi confirmado
    if (u.endsWith('/encerrar')) { m.encerrada++; return { ok: true }; }
    const ack = decodeURIComponent(u.split('ack=')[1]).split(',');
    for (const a of ack) { const k = todas.findIndex(c => c.id === a); if (k >= 0) todas.splice(k, 1); }
    return { status: 200, ok: true, json: async () => ({ capturas: todas.slice() }) };
  };
  m.trocar();
  await m.andar(60000);
  ok(m.enviados.map(e => e.lote.arquivos.length).join() === '15,2', '8: 17 prints viram dois lotes, nenhum perdido');
  const p = montar();
  p.fila = [{ id: 'p', tipo: 'imagem', data: 'x' }];
  p.trocar();
  await p.andar(5000);
  ok(p.enviados.length === 0, '8: com print a espera é a de 5 s');
  await p.andar(2500);
  ok(p.enviados.length === 1, '8: e depois dela processa');
}
{ // ligação
  const sel = recorte('function selecionarParceiro(p) {', 'parceiroSelecionado = p;');
  ok(sel.indexOf('_extPassarAdiante()') > 0 && sel.indexOf('_extPassarAdiante()') < sel.indexOf('desconectarExtensao('), 'troca de conta passa a captura antes de desconectar');
  const ges = recorte("if (v === 'contas') {", 'parceiroSelecionado = null;');
  ok(ges.includes('_extPassarAdiante()'), 'ir para Gestão de Contas também');
  ok(/_activeStreams\.size \|\| _extFundo\.size/.test(HTML), 'a página não se recarrega com captura em segundo plano');
}
if (falhas) { console.error(`${falhas} falha(s)`); process.exit(1); }
