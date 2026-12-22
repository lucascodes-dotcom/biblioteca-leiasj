import { useEffect, useRef, useState } from "react";
import { buscarCapa, urlCapa } from "../services/covers";

export default function Capa({ livro }) {
  const { titulo, autor, capa } = livro;
  const caixa = useRef(null);
  const [imagem, setImagem] = useState("");
  const cor = [...titulo].reduce((n, c) => n + c.codePointAt(0), 0) % 360;

  useEffect(() => {
    let ativo = true;
    const teste = new Image();
    teste.referrerPolicy = "no-referrer";
    const inicial = urlCapa(capa);
    let tentouBusca = false;
    let timer;
    async function proxima() {
      clearTimeout(timer);
      if (!ativo || tentouBusca) return;
      tentouBusca = true;
      const alternativa = await buscarCapa(titulo, autor);
      if (ativo && alternativa && alternativa !== inicial) teste.src = alternativa;
    }
    teste.onload = () => {
      clearTimeout(timer);
      if (teste.naturalWidth < 20 || teste.naturalHeight < 20) return proxima();
      if (ativo) setImagem(teste.src);
    };
    teste.onerror = proxima;
    function iniciar() {
      if (!inicial) return proxima();
      timer = setTimeout(proxima, 5000);
      teste.src = inicial;
    }
    const observer = new IntersectionObserver(entries => {
      if (ativo && entries.some(entry => entry.isIntersecting)) {
        observer.disconnect();
        iniciar();
      }
    }, { rootMargin: "250px" });
    observer.observe(caixa.current);
    return () => {
      ativo = false;
      observer.disconnect();
      clearTimeout(timer);
      teste.onload = teste.onerror = null;
    };
  }, [titulo, autor, capa]);

  return (
    <div ref={caixa} className="capa-padrao" aria-hidden="true" style={{ "--matiz": cor }}>
      <small>LEIA SJ</small>
      <strong>{titulo}</strong>
      <span>{autor}</span>
      {imagem && <img src={imagem} alt="" referrerPolicy="no-referrer" onError={() => setImagem("")} />}
    </div>
  );
}
