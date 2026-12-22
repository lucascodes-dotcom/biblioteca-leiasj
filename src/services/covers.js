// Reutiliza a mesma consulta quando o leitor filtra o catálogo ou troca de tela.
const consultas = new Map();

export function urlCapa(valor) {
  if (!valor || /via\.placeholder\.com/i.test(valor)) return "";
  if (/^data:image\/(png|jpeg|webp|gif);base64,/i.test(valor)) return valor;
  return /^https?:\/\//i.test(valor) ? valor.replace(/^http:/i, "https:") : "";
}

function normalizar(valor) {
  return (valor || "").normalize("NFD").replace(/\p{M}/gu, "")
    .toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
}

export function escolherCapa(items, titulo, autor) {
  const sobrenome = normalizar(autor.split(",")[0]).split(" ").pop();
  if (!sobrenome) return "";
  for (const { volumeInfo: info } of items) {
    if (normalizar(info?.title) !== normalizar(titulo)) continue;
    if (!info.authors?.some(a => normalizar(a).split(" ").includes(sobrenome))) continue;
    const url = urlCapa(info.imageLinks?.thumbnail || info.imageLinks?.smallThumbnail);
    if (url) return url;
  }
  return "";
}

export function buscarCapa(titulo, autor) {
  if (!titulo || !autor) return Promise.resolve("");
  const q = 'intitle:"' + titulo + '" inauthor:"' + autor + '"';
  if (!consultas.has(q)) {
    const busca = fetch("https://www.googleapis.com/books/v1/volumes?maxResults=5&q=" +
      encodeURIComponent(q), { signal: AbortSignal.timeout(6000) })
      .then(res => res.ok ? res.json() : {})
      .then(data => escolherCapa(data.items || [], titulo, autor))
      .catch(() => "");
    consultas.set(q, busca);
  }
  return consultas.get(q);
}
