// Acerta Gol (`acertagol.vip`) — ESPELHO da Oddsturbo (s481), plataforma Solutiplay, vinda do
// ENSINO (pacote #11, Gabriel, 16/12/2026). O caso inteiro, com procedência e o que NÃO cobre,
// está no `craquevip.mjs` (pacote #10, a mesma gravação na outra casa); aqui só mudam o host,
// as fixtures e os valores.
//
// FIXTURES: as duas respostas REAIS, verbatim (`acertagol.aberto.json` e
// `acertagol.resolvidas.json`): 7 múltiplas de R$ 300, 4 abertas e 3 perdidas.
//
// O print do mesmo dia gravou `7LSHWHKG` para o bilhete que a API chama `7LSWWHKG` (OCR, o
// `codigo_ocr` da linha). O esperado aqui é o da API; a Migração B' adota a linha do print
// quando a 1ª captura trouxer o código verdadeiro.
import { rodarEspelhoOT } from "./craquevip.mjs";

export const casa = "acertagol";

export async function rodar() {
  return rodarEspelhoOT({
    host: "acertagol.vip",
    prefixoFx: "acertagol",
    esperado: {
      // perdidas: retorno "0.00", odd = total_odds
      "37W6C3RX": { odd: "48,75",  coloc: "16/12/2026 14:48", evento: "16/12/2026 17:00:00" },
      "L3N45624": { odd: "11,34",  coloc: "16/12/2026 10:29", evento: "16/12/2026 22:00:00" },
      "WW54FGRN": { odd: "12,372", coloc: "16/12/2026 10:25", evento: "16/12/2026 17:00:00" },
      // abertas: sem retorno, potencial = stake × total_odds
      "6XP65WDQ": { aberta: true, odd: "23,522", potencial: "R$ 7056,60", coloc: "16/12/2026 11:48", evento: "16/12/2026 21:30:00" },
      "7LSWWHKG": { aberta: true, odd: "7,837",  potencial: "R$ 2351,10", coloc: "16/12/2026 11:27", evento: "16/12/2026 16:30:00" },
      "ASGBMGEG": { aberta: true, odd: "9,875",  potencial: "R$ 2962,50", coloc: "16/12/2026 11:24", evento: "16/12/2026 22:00:00" },
      "KH6DN93S": { aberta: true, odd: "9,68",   potencial: "R$ 2904,00", coloc: "16/12/2026 10:26", evento: "16/12/2026 23:30:00" },
    },
    // 37W6C3RX com as 3 pernas ganhas: 300 × 48,75 (3,75 × 5 × 2,6, produto exato) = 14.625,00
    sintetica: { codigo: "37W6C3RX", retorno: 14625, odd: "48,75", st: /^Ganhou → W \(retorno R\$ 14625,00\)$/ },
  });
}
