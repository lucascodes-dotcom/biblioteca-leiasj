import Capa from "../../components/Capa";
import React, { useEffect, useState, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import { Bell, User, AlertTriangle, Clock } from "lucide-react";
import "./Usuario.css";
import {
  fetchBooks,
  fetchSession,
  logout,
  solicitarEmprestimo,
  fetchEmprestimosDoAluno,
} from "../../services/api";

function normalizar(texto) {
  return (texto || "").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();
}

export default function Usuario({ visitante = false }) {
  const [busca, setBusca] = useState("");
  const [disponiveis, setDisponiveis] = useState(false);
  const [livros, setLivros] = useState([]);
  const [usuario, setUsuario] = useState(null);
  const [meusEmprestimos, setMeusEmprestimos] = useState([]);
  const [notificacoes, setNotificacoes] = useState([]);
  const [mostrarNotificacoes, setMostrarNotificacoes] = useState(false);
  const [solicitando, setSolicitando] = useState(null);
  const navigate = useNavigate();

  const [erro, setErro] = useState("");
  const [carregando, setCarregando] = useState(true);
  const [tentativa, setTentativa] = useState(0);

  useEffect(() => {
    let ativa = true;
    setCarregando(true);
    setErro("");
    async function carregar() {
      try {
        const leitor = visitante ? null : await fetchSession();
        if (!ativa) return;
        if (leitor?.tipo === "bibliotecario") return navigate("/bibliotecario", { replace: true });
        setUsuario(leitor);
        const dados = await fetchBooks();
        if (ativa) setLivros(dados);
      } catch (error) {
        if (!ativa) return;
        if (error.status === 401) return navigate("/login", { replace: true });
        setErro(error.message);
      } finally {
        if (ativa) setCarregando(false);
      }
    }
    carregar();
    return () => { ativa = false; };
  }, [navigate, tentativa, visitante]);

  // === Carrega meus empréstimos reais do backend ===
  const carregarMeusEmprestimos = useCallback(async () => {
    if (!usuario?.id) return;
    try {
      const dados = await fetchEmprestimosDoAluno(usuario.id);
      setMeusEmprestimos(dados);

      const agora = new Date();
      const hoje = Date.UTC(agora.getFullYear(), agora.getMonth(), agora.getDate());
      const avisos = [];
      dados.forEach((e) => {
        if (e.status === "Emprestado" && e.prazo) {
          const diff = Math.ceil(
            (Date.parse(e.prazo.slice(0, 10)) - hoje) / (1000 * 60 * 60 * 24)
          );
          if (diff <= 3) {
            avisos.push({ id: e.id, livro: e.livroTitulo, dias: diff });
          }
        }
      });
      setNotificacoes(avisos);
    } catch (error) {
      if (error.status === 403) navigate("/login", { replace: true });
    }
  }, [usuario, navigate]);

  useEffect(() => {
    if (!usuario) return;
    carregarMeusEmprestimos();
    const interval = setInterval(carregarMeusEmprestimos, 15000);
    return () => clearInterval(interval);
  }, [usuario, carregarMeusEmprestimos]);

  // === Solicitação de empréstimo (agora salva no banco de dados real) ===
  const handleSolicitar = async (livro) => {
    if (!usuario) return navigate("/login");
    if (Number(livro.quantidade) <= 0) {
      alert(`O livro "${livro.titulo}" não está disponível no momento.`);
      return;
    }

    setSolicitando(livro.id);
    try {
      await solicitarEmprestimo(livro.id, usuario.id);
      alert("Solicitação enviada para o bibliotecário!");
      carregarMeusEmprestimos();
    } catch (error) {
      alert(error.message || "Não foi possível enviar a solicitação.");
    } finally {
      setSolicitando(null);
    }
  };

  // === Status do empréstimo de um livro para o aluno atual ===
  const statusDoLivro = (livroId) => {
    const emp = meusEmprestimos.find(
      (e) =>
        e.livroId === livroId && (e.status === "Pendente" || e.status === "Emprestado")
    );
    return emp ? emp.status : null;
  };

  // === Logout ===
  const handleLogout = async () => {
    if (window.confirm("Tem certeza que deseja sair?")) {
      try { await logout(); } catch (error) { return alert(error.message); }
      navigate("/login");
    }
  };

  const termo = normalizar(busca);
  const resultados = livros.filter(livro =>
    (!disponiveis || Number(livro.quantidade) > 0) &&
    [livro.titulo, livro.autor, livro.genero].some(campo => normalizar(campo).includes(termo))
  );

  return (
    <div className="usuario-page">
      <header className="usuario-header">
        <h2>Catálogo de Livros</h2>
        {visitante && <button className="btn-sair" onClick={() => navigate("/login")}>Entrar</button>}
        {usuario && (
          <div className="usuario-info">
            <div className="user-icon">
              <User size={18} />
              <span>{usuario.nomeCompleto}</span>
            </div>

            {/* 🔔 Sino de notificação */}
            <div className="notif-wrapper">
              <button
                className={`btn-bell ${notificacoes.length > 0 ? "ativo" : ""}`}
                onClick={() => setMostrarNotificacoes((v) => !v)}
                aria-label="Notificações"
              >
                <Bell size={22} />
                {notificacoes.length > 0 && (
                  <span className="badge-dot">{notificacoes.length}</span>
                )}
              </button>

              {mostrarNotificacoes && (
                <div className="notif-panel">
                  <div className="notif-head">
                    <strong>Notificações</strong>
                    <button
                      className="btn-mini"
                      onClick={() => setNotificacoes([])}
                    >
                      Limpar
                    </button>
                  </div>
                  <ul>
                    {notificacoes.length === 0 ? (
                      <li className="n-info">Nenhum alerta no momento.</li>
                    ) : (
                      notificacoes.map((n) => (
                        <li key={n.id} className="n-warning">
                          <AlertTriangle
                            size={16}
                            color="#ffdd55"
                            style={{ marginRight: "6px" }}
                          />
                          <span className="n-text">
                            O prazo de <b>{n.livro}</b> termina em{" "}
                            <b>{n.dias}</b> dia{n.dias > 1 ? "s" : ""}.
                          </span>
                        </li>
                      ))
                    )}
                  </ul>
                </div>
              )}
            </div>

            <button className="btn-sair" onClick={handleLogout}>
              Sair
            </button>
          </div>
        )}
      </header>

      {meusEmprestimos.some((e) => e.status === "Emprestado") && (
        <div className="card" style={{ margin: "0 24px 16px" }}>
          <h4 style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Clock size={18} /> Meus empréstimos ativos
          </h4>
          <ul style={{ margin: 0, paddingLeft: 18 }}>
            {meusEmprestimos
              .filter((e) => e.status === "Emprestado")
              .map((e) => (
                <li key={e.id}>
                  <b>{e.livroTitulo}</b> — devolver até{" "}
                  {e.prazo
                    ? e.prazo.slice(0, 10).split("-").reverse().join("/")
                    : "—"}
                </li>
              ))}
          </ul>
        </div>
      )}

      {!carregando && !erro && (
        <div className="filtros-acervo">
          <input type="search" aria-label="Buscar no catálogo" placeholder="Título, autor ou gênero"
            value={busca} onChange={e => setBusca(e.target.value)} />
          <label><input type="checkbox" checked={disponiveis}
            onChange={e => setDisponiveis(e.target.checked)} /> Somente disponíveis</label>
          <span role="status">{resultados.length} de {livros.length} livros</span>
        </div>
      )}
      {carregando ? <p role="status">Carregando catálogo…</p> : erro ? (
        <div role="alert">{erro} <button onClick={() => setTentativa(t => t + 1)}>Tentar novamente</button></div>
      ) : resultados.length === 0 ? (
        <p className="texto-vazio">Nenhum livro encontrado. Tente outra busca ou remova o filtro.</p>
      ) : (
        <div className="livros-grid">
          {resultados.map((livro) => {
            const indisponivel = Number(livro.quantidade) <= 0;
            const status = statusDoLivro(livro.id);
            return (
              <div key={livro.id} className="livro-card">
                <Capa key={livro.capa} url={livro.capa} />
                <h4 title={livro.titulo}>{livro.titulo}</h4>
                <p className="autor">{livro.autor}</p>
                <p>
                  <strong>Gênero:</strong> {livro.genero}
                </p>
                <p>
                  <strong>Ano:</strong> {livro.ano ?? "Não informado"}
                </p>
                <p className="qtd">
                  <strong>Disponíveis:</strong> {livro.quantidade}
                </p>

                {indisponivel && !status && (
                  <div className="badge-indisponivel">
                    Não disponível no momento
                  </div>
                )}

                <button
                  className="btn btn-warning btn-sm mt-2"
                  onClick={() => handleSolicitar(livro)}
                  disabled={indisponivel || !!status || solicitando === livro.id}
                >
                  {status === "Pendente"
                    ? "Aguardando aprovação"
                    : status === "Emprestado"
                    ? "Já emprestado a você"
                    : solicitando === livro.id
                    ? "Enviando..."
                    : indisponivel
                    ? "Indisponível"
                    : visitante ? "Entrar para solicitar" : "Solicitar Empréstimo"}
                </button>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
