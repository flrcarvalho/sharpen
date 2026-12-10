// Prova por EXECUÇÃO do "Todos" que marca tudo (s474, pedido do Gabriel).
//
// O sintoma que este teste existe para impedir: com "Todos" ativo, nenhuma caixinha
// aparecia marcada, e clicar numa casa para TIRÁ-LA selecionava SÓ ela. Não havia como
// pedir "todas menos uma" sem marcar as outras 28 à mão.
//
// A regra: seleção vazia continua sendo "Todos" (sem filtro) para o resto do sistema; na
// tela ela aparece com tudo marcado, e desmarcar um item a partir dela deixa a seleção com
// todas as opções menos aquele. Seleção que volta a cobrir tudo é normalizada para vazia.
//
// Tudo aqui é RECORTADO do `filters.js` de produção (`MSS`, `msToggle`, `_msOpcoes`,
// `toggleMS`). Teste que reimplementa o código sob teste não detecta a mutação (s286).
//
// O que este teste NÃO cobre: o `refreshMS` (rótulo do botão; aqui é dublê vazio), o
// markup do `_msCorpo` e o clique real no navegador. O DOM é dublado: ele só guarda
// `dataset.val`, classe `sel` e o texto do `.ms-chk`.
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const CR = String.fromCharCode(13), LF = String.fromCharCode(10);
const RAIZ = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const FILTERS = fs.readFileSync(process.env.ALVO_FILTERS
  || path.join(RAIZ, 'app/static/dash/assets/js/filters.js'), 'utf8').split(CR + LF).join(LF);

let falhas = 0;
const ok = (cond, msg) => { if (!cond) { console.error('FALHOU: ' + msg); falhas++; } };
const recorte = (ini, fim, nome) => {
  const a = FILTERS.indexOf(ini); if (a < 0) throw new Error('nao achei o inicio de ' + nome);
  const b = FILTERS.indexOf(fim, a); if (b < 0) throw new Error('nao achei o fim de ' + nome);
  return FILTERS.slice(a, b + fim.length);
};
const linha = (ini, nome) => {
  const a = FILTERS.indexOf(ini); if (a < 0) throw new Error('nao achei a linha de ' + nome);
  return FILTERS.slice(a, FILTERS.indexOf(LF, a));
};

// ── DOM dublado: "Todos" (sem data-val) + uma opção por casa ───────────────
const CASAS = ['Bet365', 'Betano', 'KTO', 'Pinnacle'];
const opt = val => {
  const cls = new Set(), chk = { textContent: '' };
  return {
    dataset: val === undefined ? {} : { val },
    classList: { add: c => cls.add(c), remove: c => cls.delete(c), toggle: (c, on) => on ? cls.add(c) : cls.delete(c) },
    querySelector: () => chk, marcada: () => cls.has('sel') && chk.textContent === '✓',
  };
};
const OPTS = [opt(undefined), ...CASAS.map(opt)];
const wrap = {
  querySelectorAll: sel => sel === '.ms-opt[data-val]' ? OPTS.slice(1) : OPTS,
  querySelector: () => OPTS[0],
};
const document = { getElementById: id => id === 'ms-opts-ca_x' ? wrap : null };

const fonte = [
  'let _filterCache={};',
  linha('const MSS={};', 'MSS'),
  linha('function msToggle(', 'msToggle'),
  recorte('function _msOpcoes(id){', LF + '}', '_msOpcoes'),
  recorte('function toggleMS(id,val,page,cb){', LF + '}', 'toggleMS'),
].join(LF + LF) + LF + 'return {toggleMS,sel:()=>[...(MSS["ca_x"]||[])].sort()};';
const F = new Function('document', 'refreshMS', fonte)(document, () => {});

const marcadas = () => OPTS.slice(1).filter(o => o.marcada()).map(o => o.dataset.val);
const todosMarcado = () => OPTS[0].marcada();

// ── 1. Desmarcar uma a partir de "Todos" = todas menos ela ─────────────────
F.toggleMS('ca_x', 'KTO', 'overview', '');
ok(F.sel().join() === 'Bet365,Betano,Pinnacle',
  'DESMARCAR A PARTIR DE "TODOS" SELECIONOU SÓ A CASA CLICADA: veio [' + F.sel().join() + '] '
  + '— é o defeito que o Gabriel reportou');
ok(marcadas().join() === 'Bet365,Betano,Pinnacle', 'a tela não mostra as 3 restantes marcadas: ' + marcadas().join());
ok(!todosMarcado(), '"Todos" seguiu marcado com uma casa de fora');

// ── 2. Desmarcar mais uma tira só ela ─────────────────────────────────────
F.toggleMS('ca_x', 'Betano', 'overview', '');
ok(F.sel().join() === 'Bet365,Pinnacle', 'a segunda desmarcação não tirou só a Betano: ' + F.sel().join());

// ── 3. Remarcar tudo volta a ser "Todos" (seleção vazia, sem filtro) ──────
F.toggleMS('ca_x', 'Betano', 'overview', '');
F.toggleMS('ca_x', 'KTO', 'overview', '');
ok(F.sel().length === 0,
  'remarcar todas deixou uma seleção de ' + F.sel().length + ' itens no lugar de "Todos" — '
  + 'o botão fica aceso com um filtro que não filtra nada, e casa nova entraria desmarcada');
ok(todosMarcado() && marcadas().length === CASAS.length, 'voltando a "Todos", a tela não marcou tudo');

// ── 4. Clicar em "Todos" com seleção parcial volta a tudo marcado ─────────
F.toggleMS('ca_x', 'Pinnacle', 'overview', '');
F.toggleMS('ca_x', '__all__', 'overview', '');
ok(F.sel().length === 0, '"Todos" não limpou a seleção');
ok(todosMarcado() && marcadas().length === CASAS.length,
  'clicar "Todos" desmarcou as opções — a tela volta a parecer "nenhuma selecionada"');

if (falhas) { console.error(LF + falhas + ' falha(s).'); process.exit(1); }
console.log('multiselect_todos_marcados: OK');
