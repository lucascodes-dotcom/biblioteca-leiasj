const JSON_CONTENT = "application/json";

const API_BASE = (import.meta.env.VITE_API_URL || '').trim().replace(/\/+$/, '').replace(/\/api$/, '');

function resolvePath(path) {
  if (!API_BASE) {
    return path;
  }

  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  return `${API_BASE}${normalizedPath}`;
}

async function request(path, { method = 'GET', body, headers = {} } = {}) {
  const options = {
    method,
    credentials: 'include',
    headers: { ...headers },
  };

  if (body !== undefined) {
    options.body = typeof body === 'string' ? body : JSON.stringify(body);
    options.headers['Content-Type'] = JSON_CONTENT;
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 90000);
  let response, payload;
  try {
    response = await fetch(resolvePath(path), { ...options, signal: controller.signal });
    if (response.headers.get('content-type')?.includes(JSON_CONTENT)) {
      payload = await response.json();
    }
  } catch {
    throw new Error("Sem resposta da biblioteca. Verifique a conexão e tente novamente.");
  } finally {
    clearTimeout(timer);
  }
  if (!response.ok || payload == null) {
    const error = new Error(payload?.erro || payload?.mensagem ||
      "A API da biblioteca está indisponível. Tente novamente em instantes.");
    error.status = response.status;
    throw error;
  }
  return payload;
}

export async function loginBibliotecario(nomeCompleto, codigo, senha) {
  return request('/api/bibliotecario/login', {
    method: 'POST',
    body: { nomeCompleto, codigo, senha },
  });
}

export const fetchSession = () => request('/api/sessao');

export async function logout() {
  return request('/api/logout', { method: 'POST' });
}

export async function fetchBooks(busca = '') {
  const query = busca ? `?busca=${encodeURIComponent(busca)}` : '';
  return request(`/api/livros${query}`);
}

export async function createBook(dados) {
  return request('/api/livros', {
    method: 'POST',
    body: dados,
  });
}

export async function updateBook(id, dados) {
  return request(`/api/livros/${id}`, {
    method: 'PUT',
    body: dados,
  });
}

export async function deleteBook(id) {
  return request(`/api/livros/${id}`, {
    method: 'DELETE',
  });
}

export async function registerStudent({ nomeCompleto, serie, sala, senha, funcao }) {
  return request('/api/alunos', {
    method: 'POST',
    body: { nomeCompleto, serie, sala, senha, funcao },
  });
}

export async function loginStudent(nomeCompleto, senha, tipo, serie, sala) {
  return request('/api/alunos/login', {
    method: 'POST',
    body: { nomeCompleto, senha, tipo, serie, sala },
  });
}

export async function fetchStudents(busca = '') {
  const query = busca ? `?busca=${encodeURIComponent(busca)}` : '';
  return request(`/api/alunos${query}`);
}

export async function updateStudent(id, dados) {
  return request(`/api/alunos/${id}`, {
    method: 'PUT',
    body: dados,
  });
}

export async function deleteStudent(id) {
  return request(`/api/alunos/${id}`, {
    method: 'DELETE',
  });
}

export async function fetchLibrarians(busca = '') {
  const query = busca ? `?busca=${encodeURIComponent(busca)}` : '';
  return request(`/api/bibliotecarios${query}`);
}

export async function createLibrarian(dados) {
  return request('/api/bibliotecarios', {
    method: 'POST',
    body: dados,
  });
}

export async function updateLibrarian(id, dados) {
  return request(`/api/bibliotecarios/${id}`, {
    method: 'PUT',
    body: dados,
  });
}

export async function deleteLibrarian(id) {
  return request(`/api/bibliotecarios/${id}`, {
    method: 'DELETE',
  });
}

export async function fetchEmprestimos(status = '') {
  const query = status ? `?status=${encodeURIComponent(status)}` : '';
  return request(`/api/emprestimos${query}`);
}

export async function fetchEmprestimosDoAluno(alunoId) {
  return request(`/api/alunos/${alunoId}/emprestimos`);
}

export async function solicitarEmprestimo(livroId, alunoId) {
  return request('/api/emprestimos', {
    method: 'POST',
    body: { livroId, alunoId },
  });
}

export async function aprovarEmprestimo(id) {
  return request(`/api/emprestimos/${id}/aprovar`, { method: 'PUT' });
}

export async function rejeitarEmprestimo(id) {
  return request(`/api/emprestimos/${id}/rejeitar`, { method: 'PUT' });
}

export async function devolverEmprestimo(id) {
  return request(`/api/emprestimos/${id}/devolver`, { method: 'PUT' });
}

export async function excluirEmprestimo(id) {
  return request(`/api/emprestimos/${id}`, { method: 'DELETE' });
}

export const consultarDemo = () => request('/api/demo');
export const iniciarDemo = () => request('/api/demo', { method: 'POST', body: {} });
