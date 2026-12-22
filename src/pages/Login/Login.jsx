import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import "bootstrap/dist/css/bootstrap.min.css";
import "./Login.css";
import {
  loginBibliotecario,
  consultarDemo, iniciarDemo,
  registerStudent,
  loginStudent,
} from "../../services/api";

export default function Login() {
  const [modo, setModo] = useState("login");
  const [tipo, setTipo] = useState("aluno");
  const [nome, setNome] = useState("");
  const [serie, setSerie] = useState("");
  const [sala, setSala] = useState("");
  const [funcao, setFuncao] = useState("");
  const [senha, setSenha] = useState("");
  const [codigo, setCodigo] = useState("");
  const [aguarde, setAguarde] = useState(false);
  const navigate = useNavigate();

  const [demo, setDemo] = useState(false);
  useEffect(() => {
    consultarDemo().then(r => setDemo(r.disponivel)).catch(() => setDemo(false));
  }, []);

  async function testarPainel() {
    setAguarde(true);
    try {
      await iniciarDemo();
      localStorage.removeItem("leiasj_notifications_v1");
      navigate("/bibliotecario");
    } catch (error) {
      alert(error.message);
    } finally {
      setAguarde(false);
    }
  }

  const funcoes = [
    "Professor",
    "Diretoria",
    "Coordenação",
    "Secretaria",
    "Auxiliar",
  ];
  const series = ["6º", "7º", "8º", "9º", "1º", "2º", "3º", "EJA"];
  const salas = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J"];

  useEffect(() => {
    if (tipo !== "aluno") {
      setSerie("");
      setSala("");
    }
    if (tipo !== "funcionario") {
      setFuncao("");
    }
    if (tipo !== "bibliotecario") {
      setCodigo("");
    } else {
      setModo("login");
    }
  }, [tipo]);

  function validarNomeCompleto(nomeAtual, tipoAtual = tipo) {
    if (tipoAtual === "bibliotecario") {
      return nomeAtual.trim().length > 0;
    }
    return nomeAtual.trim().split(" ").length >= 2;
  }

  async function handleSubmit(e) {
    e.preventDefault();
    if (!validarNomeCompleto(nome, tipo))
      return alert("Digite o nome completo.");
    if (!senha || senha.length < 4)
      return alert("A senha deve ter pelo menos 4 caracteres.");

    const nomeFormatado = nome.trim();
    if (aguarde) return;
    setAguarde(true);
    try {
      if (tipo === "bibliotecario") {
        await loginBibliotecario(nomeFormatado, codigo.trim(), senha);
        navigate("/bibliotecario");
      } else if (modo === "cadastro") {
        await registerStudent({ nomeCompleto: nomeFormatado, serie, sala, senha, funcao });
        setSenha("");
        setModo("login");
        alert("Cadastro realizado. Entre com sua senha.");
      } else {
        await loginStudent(nomeFormatado, senha, tipo, serie, sala);
        navigate("/usuario");
      }
    } catch (error) {
      alert(error.message);
    } finally {
      setAguarde(false);
    }
  }

  return (
    <div className="login-page d-flex align-items-center justify-content-center">
      <div className="card p-4 shadow-lg login-box">
        <div className="text-center mb-3">
          <h2 className="fw-bold text-primary">LeiaSJ</h2>
        </div>

        {/* Botões Entrar / Cadastrar */}
        <div className="btn-group w-100 mb-3" role="group">
          <button
            type="button"
            className={`btn ${modo === "login" ? "ativo" : "btn-outline-warning"}`}
            onClick={() => setModo("login")}
          >
            {tipo === "bibliotecario" ? "Acesso do bibliotecário" : "Entrar"}
          </button>
          {tipo !== "bibliotecario" && (
            <button
              type="button"
              className={`btn ${
                modo === "cadastro" ? "ativo" : "btn-outline-warning"
              }`}
              onClick={() => setModo("cadastro")}
            >
              Cadastrar
            </button>
          )}
        </div>

        <p className="small text-secondary">Demonstração com dados temporários. Use nome fictício e uma senha exclusiva para o teste.</p>
        <form onSubmit={handleSubmit}>
          {/* Tipo de usuário */}
          <div className="mb-3 tipo-user">
            <label>
              <input
                type="radio"
                value="aluno"
                checked={tipo === "aluno"}
                onChange={() => setTipo("aluno")}
              />{" "}
              Aluno
            </label>
            <label>
              <input
                type="radio"
                value="funcionario"
                checked={tipo === "funcionario"}
                onChange={() => setTipo("funcionario")}
              />{" "}
              Funcionário
            </label>
            <label>
              <input
                type="radio"
                value="bibliotecario"
                checked={tipo === "bibliotecario"}
                onChange={() => setTipo("bibliotecario")}
              />{" "}
              Bibliotecário
            </label>
          </div>

          <input
            type="text"
            placeholder="Nome completo"
            className="form-control mb-3"
            value={nome}
            onChange={(e) => setNome(e.target.value)}
            required
          />

          {/* Campos específicos */}
          {tipo === "aluno" && (
            <div className="mb-3 d-flex justify-content-between gap-2">
              <select
                className="form-select"
                value={serie}
                onChange={(e) => setSerie(e.target.value)}
                required={modo === "cadastro"}
              >
                <option value="">Série</option>
                {series.map((opcao) => (
                  <option key={opcao} value={opcao}>
                    {opcao}
                  </option>
                ))}
              </select>

              <select
                className="form-select"
                value={sala}
                onChange={(e) => setSala(e.target.value)}
                required={modo === "cadastro"}
              >
                <option value="">Sala</option>
                {salas.map((letra) => (
                  <option key={letra} value={letra}>
                    {letra}
                  </option>
                ))}
              </select>
            </div>
          )}

          {tipo === "funcionario" && (
            <select
              className="form-select mb-3"
              value={funcao}
              onChange={(e) => setFuncao(e.target.value)}
              required={modo === "cadastro"}
            >
              <option value="">Selecione a função</option>
              {funcoes.map((f) => (
                <option key={f} value={f}>
                  {f}
                </option>
              ))}
            </select>
          )}

          {tipo === "bibliotecario" && (
            <input
              type="text"
              placeholder="Código do bibliotecário"
              className="form-control mb-3"
              value={codigo}
              onChange={(e) => setCodigo(e.target.value)}
              required
            />
          )}

          <input
            type="password"
            placeholder="Senha"
            className="form-control mb-3"
            value={senha}
            onChange={(e) => setSenha(e.target.value)}
            required
          />

          <button disabled={aguarde} type="submit" className="btn btn-warning w-100 fw-semibold">
            {aguarde ? "Conectando à biblioteca…" : modo === "login" ? "Entrar" : "Cadastrar"}
          </button>
        </form>
        {demo && <div className="mt-3 border-top pt-3 text-center">
          <button type="button" disabled={aguarde} className="btn btn-outline-primary w-100" onClick={testarPainel}>
            Testar como bibliotecário
          </button>
          <small className="text-secondary">Sem senha · Dados fictícios por 20 minutos</small>
        </div>}
      </div>
    </div>
  );
}
