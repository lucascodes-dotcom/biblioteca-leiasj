import test from "node:test";
import assert from "node:assert/strict";
import { escolherCapa, urlCapa } from "../src/services/covers.js";

const volume = (title, author) => ({
  volumeInfo: { title, authors: [author], imageLinks: { thumbnail: "http://example.org/capa" } }
});

test("recusa título ou autor divergente", () => {
  assert.equal(escolherCapa([volume("Iracema", "Outro Autor"),
    volume("Senhora", "José de Alencar")], "Iracema", "José de Alencar"), "");
});

test("normaliza acentos e prioriza HTTPS", () => {
  assert.equal(escolherCapa([volume("O Cortico", "Aluísio Azevedo")],
    "O Cortiço", "Aluísio Azevedo"), "https://example.org/capa");
});

test("descarta placeholders antigos e mantém imagem colada", () => {
  assert.equal(urlCapa("https://via.placeholder.com/120"), "");
  assert.equal(urlCapa("data:image/png;base64,abc"), "data:image/png;base64,abc");
});
