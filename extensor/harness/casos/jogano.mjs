// Jogano (`jogano.net`) — ESPELHO da Oddsturbo (s484), plataforma Solutiplay, vinda do ENSINO
// (pacote #12, Feca, 26/12/2026). O caso inteiro da família está no `craquevip.mjs`; aqui só
// mudam o host, as fixtures, a stake (R$ 200) e os valores.
//
// FIXTURES: as duas respostas REAIS, verbatim (`jogano.aberto.json` e `jogano.resolvidas.json`):
// 8 múltiplas de 3 pernas, TODAS abertas; a aba Resolvidas veio vazia (`bilhetes: []`). Sem
// dado pessoal: o JSON da lista não tem campo de usuário.
//
// PROCEDÊNCIA DOS VALORES: o dinheiro do próprio JSON (`potential_payout`, `total_odds`) e as
// datas convertidas para Brasília. Ninguém leu o card.
//
// O QUE ESTE CASO **NÃO** COBRE: nenhuma resolvida REAL desta casa. A ganha e a perdida são
// SINTÉTICAS (declaradas), porque o contrato de liquidação cobra W e L de toda casa. A 1ª
// captura com resolvidas é que prova (`CASA_JOGANO §14`).
import { rodarEspelhoOT } from "./craquevip.mjs";

export const casa = "jogano";

export async function rodar() {
  return rodarEspelhoOT({
    host: "jogano.net",
    prefixoFx: "jogano",
    stake: "200,00",
    esperado: {
      "RCMY7YE3": { aberta: true, odd: "6,613",  potencial: "R$ 1322,60", coloc: "26/12/2026 09:40", evento: "27/12/2026 08:30:00" },
      "6H2AKRRQ": { aberta: true, odd: "9,653",  potencial: "R$ 1930,60", coloc: "26/12/2026 09:39", evento: "26/12/2026 17:00:00" },
      "UBGZVWMP": { aberta: true, odd: "43,725", potencial: "R$ 8745,00", coloc: "26/12/2026 09:36", evento: "26/12/2026 22:00:00" },
      "CF4VNKBC": { aberta: true, odd: "7,317",  potencial: "R$ 1463,40", coloc: "26/12/2026 09:31", evento: "26/12/2026 12:00:00" },
      "A62GLRSX": { aberta: true, odd: "11,66",  potencial: "R$ 2332,00", coloc: "26/12/2026 09:29", evento: "26/12/2026 12:00:00" },
      "JUEHLZSD": { aberta: true, odd: "10,2",   potencial: "R$ 2040,00", coloc: "26/12/2026 09:28", evento: "26/12/2026 12:00:00" },
      "HCUGS5CP": { aberta: true, odd: "7,4",    potencial: "R$ 1480,00", coloc: "26/12/2026 09:26", evento: "26/12/2026 12:00:00" },
      "9C2GWRXZ": { aberta: true, odd: "46,018", potencial: "R$ 9203,60", coloc: "26/12/2026 09:24", evento: "26/12/2026 18:30:00" },
    },
    // JUEHLZSD com as 3 pernas ganhas: 200 × 10,2 (produto exato) = 2.040,00
    sintetica: { codigo: "JUEHLZSD", retorno: 2040, odd: "10,2", st: /^Ganhou → W \(retorno R\$ 2040,00\)$/ },
    perdidaSintetica: { codigo: "HCUGS5CP", odd: "7,4" },
  });
}
