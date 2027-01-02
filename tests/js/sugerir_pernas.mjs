// Tipster definido por PERNAS (s489), lado da tela. Recorta `_sugPernas` e `_sugBatePernas` reais
// do index.html e responde, para os casos recebidos em argv[2], o que a tela decide. Quem compara
// com o Python é tests/test_sugerir_pernas.py: as duas réguas têm de dar o MESMO número.
import { readFileSync } from 'node:fs';
const HTML = readFileSync(process.env.ALVO_INDEX, 'utf8').split('\r\n').join('\n');
const corte = a => { const i = HTML.indexOf(a); if (i < 0) throw new Error('sumiu ' + a); return HTML.slice(i, HTML.indexOf('\n}', i) + 2); };
const f = new Function(`const _sugNorm = s => (s || '').toString().trim().toLowerCase();
${corte('function _sugPernas(')}
${corte('function _sugBatePernas(')}
return { _sugPernas, _sugBatePernas };`)();
const casos = JSON.parse(process.argv[2]);
console.log(JSON.stringify(casos.map(([d, a]) => {
  const n = f._sugPernas(d, a);
  return [n, ...['', '1', '2', '3+'].map(r => f._sugBatePernas(r, n))];
})));
