// Reorganiza os posts aprovados que ainda não saíram, a partir de uma data:
//   12:15 -> notícia (modelo "noticia"/"agenda")   |   19:00 -> questão do dia
// As questões vão para as 19:00, uma por dia, na ordem em que já estavam.
// As notícias ficam no seu dia, às 12:15. Atualiza fila.json E modelo/conteudo.json
// (senão o atualizar_fila.py desfaria a mudança).
// Uso: node modelo/reorganizar_horarios.mjs 2026-12-15
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const RAIZ = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const desde = process.argv[2];
if (!/^\d{4}-\d{2}-\d{2}$/.test(desde || "")) { console.error("Uso: node modelo/reorganizar_horarios.mjs AAAA-MM-DD"); process.exit(1); }

const ler = f => { const t = fs.readFileSync(f, "utf8"); return { t, j: JSON.parse(t.replace(/^\uFEFF/, "")) }; };
const gravar = (f, j, modelo) => {               // mantém recuo e quebra de linha do arquivo original
  const recuo = (modelo.match(/\n( +)\S/) || [, "  "])[1].length;
  const nl = modelo.includes("\r\n") ? "\r\n" : "\n";
  fs.writeFileSync(f, JSON.stringify(j, null, recuo).replace(/\n/g, nl) + nl, "utf8");
};
const FILA = path.join(RAIZ, "fila.json"), CONT = path.join(RAIZ, "modelo", "conteudo.json");
const fila = ler(FILA), cont = ler(CONT);
const porIdCont = Object.fromEntries(cont.j.map(n => [n.id, n]));

const pend = fila.j.posts.filter(p => !p.publicado_em && p.status === "aprovado" && p.data >= desde);
const chave = p => `${p.data} ${p.hora}`;
const ehQuestao = p => (porIdCont[p.id]?.modelo === "questao") || /quest/i.test(p.tipo || "");
const questoes = pend.filter(ehQuestao).sort((a, b) => chave(a).localeCompare(chave(b)));
const noticias = pend.filter(p => !ehQuestao(p));

const somaDia = (d, n) => { const x = new Date(d + "T12:00:00Z"); x.setUTCDate(x.getUTCDate() + n); return x.toISOString().slice(0, 10); };
const muda = (p, data, hora) => {
  if (p.data === data && p.hora === hora) return;
  console.log(`${p.id.padEnd(4)} ${p.data} ${p.hora} -> ${data} ${hora}  ${p.titulo}`);
  p.data = data; p.hora = hora;
  if (porIdCont[p.id]) { porIdCont[p.id].data = data; porIdCont[p.id].hora = hora; }
};
noticias.forEach(p => muda(p, p.data, "12:15"));
questoes.forEach((p, i) => muda(p, somaDia(desde, i), "19:00"));

gravar(FILA, fila.j, fila.t);
gravar(CONT, cont.j, cont.t);
console.log(`\n${noticias.length} notícia(s) às 12:15 e ${questoes.length} questão(ões) às 19:00 (de ${desde} a ${somaDia(desde, questoes.length - 1)}).`);
