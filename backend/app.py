import secrets
from threading import Lock
from time import monotonic
import importlib.util
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path

def _ensure_flask_installed() -> None:
    """Garante que o Flask esteja disponível antes de iniciar a aplicação."""

    if importlib.util.find_spec('flask') is None:
        mensagem = (
            'Flask não está instalado. Execute `pip install -r backend/requirements.txt` '
            'ou `pip install -r requirements.txt` antes de iniciar o servidor.'
        )
        raise SystemExit(mensagem)


_ensure_flask_installed()

from flask import Flask, g, has_request_context, jsonify, request, session
from flask_cors import CORS
from werkzeug.security import check_password_hash, generate_password_hash

try:  # Permite executar como pacote (backend.app) ou script direto.
    from .init_db import criar_banco
except ImportError:  # pragma: no cover - fallback quando executado diretamente
    from init_db import criar_banco

app = Flask(__name__, static_folder=str(Path(__file__).resolve().parents[1] / 'dist'), static_url_path='')
app.secret_key = os.getenv('FLASK_SECRET_KEY')
if not app.secret_key:
    raise RuntimeError('Defina FLASK_SECRET_KEY antes de iniciar o servidor.')
app.config['MAX_CONTENT_LENGTH'] = 3 * 1024 * 1024

PRAZO_EMPRESTIMO_DIAS = 14


def _truthy(value, default=False):
    if value is None:
        return default
    return value.strip().lower() in {'1', 'true', 'on', 'yes'}


def _parse_origins(raw_value):
    if not raw_value:
        return []
    return [origin.strip().rstrip('/') for origin in raw_value.split(',') if origin.strip()]


default_origins = ['http://localhost:5173']
configured_origins = _parse_origins(os.environ.get('FRONTEND_ORIGIN'))
frontend_origins = configured_origins or default_origins

CORS(
    app,
    origins=frontend_origins,
    supports_credentials=True,
    allow_headers=['Content-Type'],
)

enable_cross_site_cookies = _truthy(
    os.environ.get('ENABLE_CROSS_SITE_COOKIES'),
    default=any(origin.startswith('https://') for origin in frontend_origins),
)

if enable_cross_site_cookies:
    app.config['SESSION_COOKIE_SAMESITE'] = os.environ.get(
        'SESSION_COOKIE_SAMESITE',
        'None',
    )
    app.config['SESSION_COOKIE_SECURE'] = _truthy(
        os.environ.get('SESSION_COOKIE_SECURE'),
        default=True,
    )
else:
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
    app.config['SESSION_COOKIE_SECURE'] = _truthy(os.getenv('SESSION_COOKIE_SECURE'))

DB = os.environ.get('DATABASE_PATH', 'biblioteca.db')
if Path(DB).parent != Path('.'):
    Path(DB).parent.mkdir(parents=True, exist_ok=True)


def _ensure_schema():
    try:
        criar_banco(DB)
    except Exception as exc:  # pragma: no cover - log and continue
        raise SystemExit(f'Falha ao preparar o banco de dados: {exc}')


_ensure_schema()


# Cada visita usa uma base SQLite em memória, separada do acervo principal.
# O serviço de demonstração usa um worker com threads (start-demo.sh).
_demos = {}
_demo_lock = Lock()


def _remover_demo(chave):
    item = _demos.pop(chave, None)
    if item:
        item[0].close()


def _uri_demo(chave):
    return f'file:leiasj-{chave}?mode=memory&cache=shared'


@app.before_request
def selecionar_acervo():
    chave = session.get('demo')
    if not chave or not request.path.startswith('/api/'):
        return
    with _demo_lock:
        if request.path in ('/api/logout', '/api/bibliotecario/login', '/api/alunos/login'):
            _remover_demo(chave)
            session.clear()
            return
        item = _demos.get(chave)
        if not item or item[1] <= monotonic() or not _truthy(os.getenv('DEMO_VISITANTES')):
            _remover_demo(chave)
            session.clear()
            return jsonify(erro='Teste encerrado. Inicie uma nova demonstração.'), 401
        # Mantém o banco vivo até o fim desta requisição mesmo se outra aba sair.
        g.demo = sqlite3.connect(_uri_demo(chave), uri=True)


@app.teardown_request
def fechar_demo(_erro):
    if 'demo' in g:
        g.demo.close()


@app.get('/api/demo')
def disponibilidade_demo():
    return jsonify(disponivel=_truthy(os.getenv('DEMO_VISITANTES')))


@app.post('/api/demo')
def iniciar_demo():
    if not _truthy(os.getenv('DEMO_VISITANTES')):
        return jsonify(erro='Demonstração indisponível.'), 404
    if not request.is_json:
        return jsonify(erro='Envie JSON.'), 415
    with _demo_lock:
        agora = monotonic()
        for chave, (_, limite) in list(_demos.items()):
            if limite <= agora or chave == session.get('demo'):
                _remover_demo(chave)
        if len(_demos) >= 32:
            return jsonify(erro='Muitos testes em andamento. Tente mais tarde.'), 429
        chave = secrets.token_hex(24)
        banco = sqlite3.connect(_uri_demo(chave), uri=True, check_same_thread=False)
        banco.execute('PRAGMA max_page_count=1024')
        criar_banco(conexao_demo=banco)
        with banco:
            banco.execute("INSERT INTO bibliotecarios (nome_completo,codigo,senha) VALUES ('Visitante','DEMO','!')")
            banco.execute("INSERT INTO alunos (nome_completo,serie,sala,senha) VALUES ('Ana Exemplo','7º','B','!')")
            banco.execute("INSERT INTO emprestimos (aluno_id,livro_id,status,data_solicitacao) VALUES (1,1,'Pendente',date('now'))")
        _demos[chave] = (banco, agora + 1200)
    session.clear()
    session.update(demo=chave, bibliotecario_id=1, bibliotecario_nome='Visitante')
    return jsonify(tipo='bibliotecario', demonstracao=True)


def conectar():
    if has_request_context() and session.get('demo'):
        if 'demo' not in g:
            raise RuntimeError('Sessão de demonstração expirada')
        conn = sqlite3.connect(_uri_demo(session['demo']), uri=True)
    else:
        conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


def login_obrigatorio(func):
    """Decorator que bloqueia o acesso a rotas administrativas sem sessão ativa."""

    @wraps(func)
    def wrapper(*args, **kwargs):
        if 'bibliotecario_id' not in session:
            return jsonify({'erro': 'Não autorizado'}), 403
        return func(*args, **kwargs)

    return wrapper


# Identifica a edição de referência sem alterar registros existentes.
ISBN_ACERVO = {
    ('Dom Casmurro', 'Machado de Assis'): '9788580700688',
    ('O Alquimista', 'Paulo Coelho'): '9788584390670',
    ('Capitães da Areia', 'Jorge Amado'): '9788535911695',
    ('Vidas Secas', 'Graciliano Ramos'): '9786556125404',
    ('Memórias Póstumas de Brás Cubas', 'Machado de Assis'): '9788534923224',
    ('A Hora da Estrela', 'Clarice Lispector'): '9788532530660',
    ('Grande Sertão: Veredas', 'Guimarães Rosa'): '9788535931983',
    ('O Cortiço', 'Aluísio Azevedo'): '9788534919678',
    ('Iracema', 'José de Alencar'): '9788534923682',
    ('A Moreninha', 'Joaquim Manuel de Macedo'): '9788577992447',
}


# Algumas edições não têm imagem vinculada ao ISBN na Open Library.
CAPAS_POR_ISBN = {
    '9788580700688': 647501,
    '9786556125404': 12369687,
    '9788534923224': 123152,
    '9788534919678': 13938346,
    '9788534923682': 2664651,
    '9788577992447': 15203760,
}


def row_to_livro(row):
    isbn = ISBN_ACERVO.get((row['titulo'], row['autor']))
    capa = row['capa'] or ''
    if not capa and isbn:
        identificador = CAPAS_POR_ISBN.get(isbn)
        chave = f'id/{identificador}' if identificador else f'isbn/{isbn}'
        capa = f'https://covers.openlibrary.org/b/{chave}-M.jpg?default=false'
    return {
        'id': row['id'],
        'titulo': row['titulo'],
        'autor': row['autor'] or '',
        'genero': row['genero'] or '',
        'quantidade': row['quantidade'] if row['quantidade'] is not None else 0,
        'capa': capa,
        'ano': row['ano'],
    }


def row_to_aluno(row):
    # A senha NUNCA é incluída na resposta — fica apenas armazenada (com hash) no banco.
    return {
        'id': row['id'],
        'nomeCompleto': row['nome_completo'],
        'serie': row['serie'],
        'funcao': row['funcao'] or '',
        'tipo': 'funcionario' if row['funcao'] else 'aluno',
        'sala': row['sala'],
    }


def row_to_bibliotecario(row):
    return {
        'id': row['id'],
        'nomeCompleto': row['nome_completo'],
        'codigo': row['codigo'],
        'turno': (row['turno'] if 'turno' in row.keys() else None) or '',
    }


def row_to_emprestimo(row):
    return {
        'id': row['id'],
        'livroId': row['livro_id'],
        'alunoId': row['aluno_id'],
        'status': row['status'],
        'dataSolicitacao': row['data_solicitacao'],
        'dataEmprestimo': row['data_emprestimo'],
        'prazo': row['prazo'],
        'dataDevolucao': row['data_devolucao'],
        'livroTitulo': row['titulo'] if 'titulo' in row.keys() else None,
        'livroCapa': row['capa'] if 'capa' in row.keys() else None,
        'alunoNome': row['nome_completo'] if 'nome_completo' in row.keys() else None,
        'alunoSerie': row['serie'] if 'serie' in row.keys() else None,
        'alunoSala': row['sala'] if 'sala' in row.keys() else None,
    }


@app.get('/api/health')
def health():
    try:
        with sqlite3.connect(f'{Path(DB).resolve().as_uri()}?mode=ro', uri=True) as conn:
            conn.execute('SELECT 1 FROM livros LIMIT 1')
    except sqlite3.Error:
        return jsonify(status='unavailable'), 503
    return jsonify(status='ok')


@app.get('/api/sessao')
def sessao():
    with conectar() as conn:
        if 'bibliotecario_id' in session:
            row = conn.execute('SELECT * FROM bibliotecarios WHERE id = ?',
                               (session['bibliotecario_id'],)).fetchone()
            if row:
                return jsonify(tipo='bibliotecario', demonstracao=bool(session.get('demo')), **row_to_bibliotecario(row))
        elif 'aluno_id' in session:
            row = conn.execute('SELECT * FROM alunos WHERE id = ?',
                               (session['aluno_id'],)).fetchone()
            if row:
                return jsonify(row_to_aluno(row))
    session.clear()
    return jsonify(erro='Entre novamente para continuar.'), 401


@app.get("/catalogo")
@app.get('/login')
@app.get('/usuario')
@app.get('/bibliotecario')
@app.route('/')
def index():
    if app.static_folder:
        index_path = os.path.join(app.static_folder, 'index.html')
        if os.path.exists(index_path):
            return app.send_static_file('index.html')

    mensagem = (
        'Frontend não encontrado. Execute `npm run dev` para desenvolvimento '
        'ou `npm run build` para gerar os arquivos estáticos.'
    )
    return mensagem, 503, {'Content-Type': 'text/plain; charset=utf-8'}


@app.route('/api/bibliotecario/login', methods=['POST'])
def login_bibliotecario():
    data = request.get_json() or {}
    nome = (data.get('nomeCompleto') or '').strip()
    codigo = (data.get('codigo') or '').strip()
    senha = data.get('senha') or ''

    if not nome or not codigo or not senha:
        return jsonify({'erro': 'Nome completo, código e senha são obrigatórios.'}), 400

    conn = conectar()
    cur = conn.cursor()
    cur.execute(
        '''
        SELECT id, nome_completo, codigo, senha
        FROM bibliotecarios
        WHERE lower(nome_completo) = lower(?)
          AND codigo = ?
        ''',
        (nome, codigo),
    )
    row = cur.fetchone()
    conn.close()

    if not row or not check_password_hash(row['senha'], senha):
        return jsonify({'erro': 'Bibliotecário não encontrado ou dados inválidos.'}), 401

    session.clear()
    session['bibliotecario_id'] = row['id']
    session['bibliotecario_nome'] = row['nome_completo']

    return jsonify(
        {
            'mensagem': 'Login realizado com sucesso!',
            'bibliotecario': {
                'id': row['id'],
                'nomeCompleto': row['nome_completo'],
                'codigo': row['codigo'],
            },
        }
    )


@login_obrigatorio
def _listar_alunos():
    busca = (request.args.get('busca') or '').strip().lower()

    conn = conectar()
    cur = conn.cursor()

    if busca:
        like_term = f'%{busca}%'
        cur.execute(
            '''
            SELECT id, nome_completo, serie, sala, funcao
            FROM alunos
            WHERE lower(nome_completo) LIKE ?
            ORDER BY nome_completo COLLATE NOCASE
            ''',
            (like_term,),
        )
    else:
        cur.execute(
            '''
            SELECT id, nome_completo, serie, sala, funcao
            FROM alunos
            ORDER BY nome_completo COLLATE NOCASE
            '''
        )

    alunos = [row_to_aluno(row) for row in cur.fetchall()]
    conn.close()
    return jsonify(alunos)


def _cadastrar_aluno():
    data = request.get_json() or {}
    nome = (data.get('nomeCompleto') or '').strip()
    serie = (data.get('serie') or '').strip()
    sala = (data.get('sala') or '').strip()
    senha = data.get('senha') or ''

    funcao = (data.get('funcao') or '').strip() or None
    if funcao:
        serie = sala = ''
    if not nome or not senha or (not funcao and (not serie or not sala)):
        return jsonify({'erro': 'Nome, série, sala e senha são obrigatórios.'}), 400
    if len(senha) < 4:
        return jsonify({'erro': 'A senha deve ter pelo menos 4 caracteres.'}), 400

    conn = conectar()
    conn.execute('BEGIN IMMEDIATE')
    cur = conn.cursor()
    cur.execute(
        '''
        SELECT id
        FROM alunos
        WHERE lower(nome_completo) = lower(?)
          AND serie = ?
          AND sala = ?
        ''',
        (nome, serie, sala),
    )
    if cur.fetchone():
        conn.close()
        return jsonify({'erro': 'Aluno já cadastrado para esta turma.'}), 409

    cur.execute(
        '''
        INSERT INTO alunos (nome_completo, serie, sala, senha, funcao)
        VALUES (?, ?, ?, ?, ?)
        ''',
        (nome, serie, sala, generate_password_hash(senha), funcao),
    )
    aluno_id = cur.lastrowid
    conn.commit()

    cur.execute(
        'SELECT id, nome_completo, serie, sala, funcao FROM alunos WHERE id = ?',
        (aluno_id,),
    )
    aluno = cur.fetchone()
    conn.close()

    return (
        jsonify(
            {
                'mensagem': 'Aluno cadastrado com sucesso!',
                'aluno': row_to_aluno(aluno),
            }
        ),
        201,
    )


@app.route('/api/alunos', methods=['GET', 'POST'])
def gerenciar_alunos():
    if request.method == 'POST':
        return _cadastrar_aluno()
    return _listar_alunos()


@app.route('/api/alunos/<int:aluno_id>', methods=['PUT'])
@login_obrigatorio
def atualizar_aluno(aluno_id):
    data = request.get_json() or {}
    campos = {}

    if 'nomeCompleto' in data:
        nome = (data.get('nomeCompleto') or '').strip()
        if not nome:
            return jsonify({'erro': 'Nome completo é obrigatório.'}), 400
        campos['nome_completo'] = nome

    if 'serie' in data:
        serie = (data.get('serie') or '').strip()
        if not serie:
            return jsonify({'erro': 'Série é obrigatória.'}), 400
        campos['serie'] = serie

    if 'sala' in data:
        sala = (data.get('sala') or '').strip()
        if not sala:
            return jsonify({'erro': 'Sala é obrigatória.'}), 400
        campos['sala'] = sala

    if 'senha' in data:
        senha = data.get('senha') or ''
        if len(senha) < 4:
            return jsonify({'erro': 'A senha deve ter pelo menos 4 caracteres.'}), 400
        campos['senha'] = generate_password_hash(senha)

    if not campos:
        return jsonify({'erro': 'Nenhum dado para atualizar.'}), 400

    conn = conectar()
    cur = conn.cursor()

    cur.execute('SELECT id FROM alunos WHERE id = ?', (aluno_id,))
    if cur.fetchone() is None:
        conn.close()
        return jsonify({'erro': 'Aluno não encontrado.'}), 404

    updates = ', '.join(f"{col} = ?" for col in campos)
    cur.execute(
        f'UPDATE alunos SET {updates} WHERE id = ?',
        (*campos.values(), aluno_id),
    )
    conn.commit()

    cur.execute(
        'SELECT id, nome_completo, serie, sala, funcao FROM alunos WHERE id = ?',
        (aluno_id,),
    )
    aluno = cur.fetchone()
    conn.close()

    if aluno is None:
        return jsonify({'erro': 'Aluno não encontrado.'}), 404

    return jsonify({'mensagem': 'Aluno atualizado com sucesso!', 'aluno': row_to_aluno(aluno)})


@app.route('/api/alunos/<int:aluno_id>', methods=['DELETE'])
@login_obrigatorio
def excluir_aluno(aluno_id):
    conn = conectar()
    cur = conn.cursor()
    cur.execute('DELETE FROM alunos WHERE id = ?', (aluno_id,))

    if cur.rowcount == 0:
        conn.close()
        return jsonify({'erro': 'Aluno não encontrado.'}), 404

    conn.commit()
    conn.close()
    return jsonify({'mensagem': 'Aluno removido com sucesso!'})


@app.route('/api/alunos/login', methods=['POST'])
def login_aluno():
    data = request.get_json() or {}
    nome = (data.get('nomeCompleto') or '').strip()
    senha = data.get('senha') or ''

    if not nome or not senha:
        return jsonify({'erro': 'Nome completo e senha são obrigatórios.'}), 400

    funcionario = data.get('tipo') == 'funcionario'
    params = [nome, funcionario]
    sql = """SELECT * FROM alunos WHERE lower(nome_completo) = lower(?)
             AND (funcao IS NOT NULL) = ?"""
    for campo in ('serie', 'sala'):
        if not funcionario and data.get(campo):
            sql += f' AND {campo} = ?'
            params.append(data[campo])
    with conectar() as conn:
        candidatos = conn.execute(sql + ' LIMIT 2', params).fetchall()
    if len(candidatos) > 1:
        return jsonify(erro='Informe a série e a sala para identificar sua turma.'), 409
    if not candidatos or not check_password_hash(candidatos[0]['senha'], senha):
        return jsonify(erro='Nome, turma ou senha incorretos.'), 401

    aluno = candidatos[0]
    session.clear()
    session['aluno_id'] = aluno['id']
    return jsonify(row_to_aluno(aluno))


@login_obrigatorio
def _listar_bibliotecarios():
    busca = (request.args.get('busca') or '').strip().lower()

    conn = conectar()
    cur = conn.cursor()

    if busca:
        like_term = f'%{busca}%'
        cur.execute(
            '''
            SELECT id, nome_completo, codigo, turno
            FROM bibliotecarios
            WHERE lower(nome_completo) LIKE ? OR lower(codigo) LIKE ?
            ORDER BY nome_completo COLLATE NOCASE
            ''',
            (like_term, like_term),
        )
    else:
        cur.execute(
            '''
            SELECT id, nome_completo, codigo, turno
            FROM bibliotecarios
            ORDER BY nome_completo COLLATE NOCASE
            '''
        )

    bibliotecarios = [row_to_bibliotecario(row) for row in cur.fetchall()]
    conn.close()
    return jsonify(bibliotecarios)


@login_obrigatorio
def _cadastrar_bibliotecario():
    data = request.get_json() or {}
    nome = (data.get('nomeCompleto') or '').strip()
    codigo = (data.get('codigo') or '').strip()
    senha = (data.get('senha') or '').strip()
    turno = (data.get('turno') or '').strip() or None

    if not nome or not codigo or not senha:
        return jsonify({'erro': 'Nome completo, código e senha são obrigatórios.'}), 400
    if len(senha) < 4:
        return jsonify({'erro': 'A senha deve ter pelo menos 4 caracteres.'}), 400

    conn = conectar()
    cur = conn.cursor()

    cur.execute(
        'SELECT id FROM bibliotecarios WHERE codigo = ?',
        (codigo,),
    )
    if cur.fetchone():
        conn.close()
        return jsonify({'erro': 'Já existe um bibliotecário cadastrado com esse código.'}), 409

    cur.execute(
        '''
        INSERT INTO bibliotecarios (nome_completo, codigo, senha, turno)
        VALUES (?, ?, ?, ?)
        ''',
        (nome, codigo, generate_password_hash(senha), turno),
    )
    bibliotecario_id = cur.lastrowid
    conn.commit()

    cur.execute(
        'SELECT id, nome_completo, codigo, turno FROM bibliotecarios WHERE id = ?',
        (bibliotecario_id,),
    )
    row = cur.fetchone()
    conn.close()

    return (
        jsonify(
            {
                'mensagem': 'Bibliotecário cadastrado com sucesso!',
                'bibliotecario': row_to_bibliotecario(row),
            }
        ),
        201,
    )


@login_obrigatorio
def _atualizar_bibliotecario(bibliotecario_id):
    data = request.get_json() or {}
    campos = {}

    if 'nomeCompleto' in data:
        nome = (data.get('nomeCompleto') or '').strip()
        if not nome:
            return jsonify({'erro': 'Nome completo é obrigatório.'}), 400
        campos['nome_completo'] = nome

    if 'codigo' in data:
        codigo = (data.get('codigo') or '').strip()
        if not codigo:
            return jsonify({'erro': 'Código é obrigatório.'}), 400
        campos['codigo'] = codigo

    if 'senha' in data:
        senha = (data.get('senha') or '').strip()
        if len(senha) < 4:
            return jsonify({'erro': 'A senha deve ter pelo menos 4 caracteres.'}), 400
        campos['senha'] = generate_password_hash(senha)

    if 'turno' in data:
        turno = (data.get('turno') or '').strip()
        campos['turno'] = turno or None

    if not campos:
        return jsonify({'erro': 'Nenhum dado para atualizar.'}), 400

    conn = conectar()
    cur = conn.cursor()

    cur.execute('SELECT id FROM bibliotecarios WHERE id = ?', (bibliotecario_id,))
    if cur.fetchone() is None:
        conn.close()
        return jsonify({'erro': 'Bibliotecário não encontrado.'}), 404

    if 'codigo' in campos:
        cur.execute(
            'SELECT id FROM bibliotecarios WHERE codigo = ? AND id != ?',
            (campos['codigo'], bibliotecario_id),
        )
        if cur.fetchone() is not None:
            conn.close()
            return jsonify({'erro': 'Já existe um bibliotecário cadastrado com esse código.'}), 409

    updates = ', '.join(f"{col} = ?" for col in campos)
    cur.execute(
        f'UPDATE bibliotecarios SET {updates} WHERE id = ?',
        (*campos.values(), bibliotecario_id),
    )
    conn.commit()

    cur.execute(
        'SELECT id, nome_completo, codigo, turno FROM bibliotecarios WHERE id = ?',
        (bibliotecario_id,),
    )
    row = cur.fetchone()
    conn.close()

    if row is None:
        return jsonify({'erro': 'Bibliotecário não encontrado.'}), 404

    return jsonify(
        {
            'mensagem': 'Bibliotecário atualizado com sucesso!',
            'bibliotecario': row_to_bibliotecario(row),
        }
    )


@login_obrigatorio
def _excluir_bibliotecario(bibliotecario_id):
    conn = conectar()
    cur = conn.cursor()
    cur.execute('DELETE FROM bibliotecarios WHERE id = ?', (bibliotecario_id,))

    if cur.rowcount == 0:
        conn.close()
        return jsonify({'erro': 'Bibliotecário não encontrado.'}), 404

    conn.commit()
    conn.close()
    return jsonify({'mensagem': 'Bibliotecário removido com sucesso!'})


@app.route('/api/bibliotecarios', methods=['GET', 'POST'])
def gerenciar_bibliotecarios():
    if request.method == 'POST':
        return _cadastrar_bibliotecario()
    return _listar_bibliotecarios()


@app.route('/api/bibliotecarios/<int:bibliotecario_id>', methods=['PUT', 'DELETE'])
def modificar_bibliotecario(bibliotecario_id):
    if request.method == 'PUT':
        return _atualizar_bibliotecario(bibliotecario_id)
    return _excluir_bibliotecario(bibliotecario_id)


@app.post('/api/logout')
@app.route('/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({'mensagem': 'Logout realizado'})


@app.route('/api/livros', methods=['GET'])
def listar_livros():
    busca = request.args.get('busca', '').strip()
    conn = conectar()
    cur = conn.cursor()

    if busca:
        like_term = f'%{busca}%'
        cur.execute(
            """
            SELECT id, titulo, autor, genero, quantidade, capa, ano
            FROM livros
            WHERE titulo LIKE ? OR autor LIKE ?
            ORDER BY titulo COLLATE NOCASE
            """,
            (like_term, like_term),
        )
    else:
        cur.execute(
            """
            SELECT id, titulo, autor, genero, quantidade, capa, ano
            FROM livros
            ORDER BY titulo COLLATE NOCASE
            """
        )

    livros = [row_to_livro(row) for row in cur.fetchall()]
    conn.close()
    return jsonify(livros)


@app.route('/api/livros', methods=['POST'])
@login_obrigatorio
def adicionar_livro():
    data = request.get_json() or {}
    titulo = (data.get('titulo') or '').strip()
    if not titulo:
        return jsonify({'erro': 'Título é obrigatório'}), 400

    autor = (data.get('autor') or '').strip()
    genero = (data.get('genero') or '').strip()
    capa = (data.get('capa') or '').strip()
    ano = data.get('ano')
    ano_int = None
    if ano not in (None, ''):
        try:
            ano_int = int(ano)
        except (TypeError, ValueError):
            return jsonify({'erro': 'Ano inválido'}), 400

    quantidade = data.get('quantidade', 0)
    try:
        quantidade_int = int(quantidade)
    except (TypeError, ValueError):
        return jsonify({'erro': 'Quantidade inválida'}), 400

    conn = conectar()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO livros (titulo, autor, genero, quantidade, capa, ano)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (titulo, autor, genero, quantidade_int, capa, ano_int),
    )
    novo_id = cur.lastrowid
    conn.commit()

    cur.execute(
        "SELECT id, titulo, autor, genero, quantidade, capa, ano FROM livros WHERE id = ?",
        (novo_id,),
    )
    livro = cur.fetchone()
    conn.close()

    return (
        jsonify({'mensagem': 'Livro adicionado com sucesso!', 'livro': row_to_livro(livro)}),
        201,
    )


@app.route('/api/livros/<int:livro_id>', methods=['PUT'])
@login_obrigatorio
def atualizar_livro(livro_id):
    data = request.get_json() or {}
    campos_validos = {
        'titulo': lambda v: (v or '').strip(),
        'autor': lambda v: (v or '').strip(),
        'genero': lambda v: (v or '').strip(),
        'capa': lambda v: (v or '').strip(),
        'ano': lambda v: v,
        'quantidade': lambda v: v,
    }

    updates = []
    valores = []

    for campo, normalizer in campos_validos.items():
        if campo not in data:
            continue
        valor = normalizer(data.get(campo))
        if campo == 'ano':
            if valor in (None, ''):
                valor = None
            else:
                try:
                    valor = int(valor)
                except (TypeError, ValueError):
                    return jsonify({'erro': 'Ano inválido'}), 400
        if campo == 'quantidade':
            try:
                valor = int(valor)
            except (TypeError, ValueError):
                return jsonify({'erro': 'Quantidade inválida'}), 400
        updates.append(f"{campo} = ?")
        valores.append(valor)

    if not updates:
        return jsonify({'erro': 'Nenhum dado para atualizar'}), 400

    conn = conectar()
    cur = conn.cursor()
    cur.execute(
        f"UPDATE livros SET {', '.join(updates)} WHERE id = ?",
        (*valores, livro_id),
    )

    if cur.rowcount == 0:
        conn.close()
        return jsonify({'erro': 'Livro não encontrado'}), 404

    conn.commit()
    cur.execute(
        "SELECT id, titulo, autor, genero, quantidade, capa, ano FROM livros WHERE id = ?",
        (livro_id,),
    )
    livro = cur.fetchone()
    conn.close()

    return jsonify({'mensagem': 'Livro atualizado com sucesso!', 'livro': row_to_livro(livro)})


@app.route('/api/livros/<int:livro_id>', methods=['DELETE'])
@login_obrigatorio
def excluir_livro(livro_id):
    conn = conectar()
    cur = conn.cursor()
    cur.execute("DELETE FROM livros WHERE id = ?", (livro_id,))
    if cur.rowcount == 0:
        conn.close()
        return jsonify({'erro': 'Livro não encontrado'}), 404

    conn.commit()
    conn.close()
    return jsonify({'mensagem': 'Livro removido com sucesso!'})


# ===================== EMPRÉSTIMOS =====================

EMPRESTIMO_SELECT = """
    SELECT e.id, e.livro_id, e.aluno_id, e.status, e.data_solicitacao,
           e.data_emprestimo, e.prazo, e.data_devolucao,
           l.titulo, l.capa,
           a.nome_completo, a.serie, a.sala
    FROM emprestimos e
    JOIN livros l ON l.id = e.livro_id
    JOIN alunos a ON a.id = e.aluno_id
"""


@app.route('/api/emprestimos', methods=['GET'])
@login_obrigatorio
def listar_emprestimos():
    """Lista todos os empréstimos. Use ?status=Pendente para filtrar."""
    status = (request.args.get('status') or '').strip()

    conn = conectar()
    cur = conn.cursor()
    if status:
        cur.execute(
            EMPRESTIMO_SELECT + ' WHERE e.status = ? ORDER BY e.data_solicitacao DESC',
            (status,),
        )
    else:
        cur.execute(EMPRESTIMO_SELECT + ' ORDER BY e.data_solicitacao DESC')

    emprestimos = [row_to_emprestimo(row) for row in cur.fetchall()]
    conn.close()
    return jsonify(emprestimos)


@app.route('/api/alunos/<int:aluno_id>/emprestimos', methods=['GET'])
def listar_emprestimos_do_aluno(aluno_id):
    if session.get('aluno_id') != aluno_id and 'bibliotecario_id' not in session:
        return jsonify(erro='Acesso negado.'), 403
    """Rota usada pelo próprio aluno para ver seus pedidos/empréstimos."""
    conn = conectar()
    cur = conn.cursor()
    cur.execute(
        EMPRESTIMO_SELECT + ' WHERE e.aluno_id = ? ORDER BY e.data_solicitacao DESC',
        (aluno_id,),
    )
    emprestimos = [row_to_emprestimo(row) for row in cur.fetchall()]
    conn.close()
    return jsonify(emprestimos)


@app.route('/api/emprestimos', methods=['POST'])
def solicitar_emprestimo():
    """O aluno solicita o empréstimo de um livro disponível."""
    data = request.get_json() or {}
    livro_id = data.get('livroId')
    aluno_id = session.get('aluno_id')
    if not aluno_id or data.get('alunoId', aluno_id) != aluno_id:
        return jsonify(erro='Entre como leitor para solicitar um livro.'), 403

    if not livro_id or not aluno_id:
        return jsonify({'erro': 'livroId e alunoId são obrigatórios.'}), 400

    conn = conectar()
    conn.execute('BEGIN IMMEDIATE')
    cur = conn.cursor()

    cur.execute('SELECT id, quantidade FROM livros WHERE id = ?', (livro_id,))
    livro = cur.fetchone()
    if not livro:
        conn.close()
        return jsonify({'erro': 'Livro não encontrado.'}), 404
    if (livro['quantidade'] or 0) <= 0:
        conn.close()
        return jsonify({'erro': 'Livro indisponível no momento.'}), 409

    cur.execute('SELECT id FROM alunos WHERE id = ?', (aluno_id,))
    if not cur.fetchone():
        conn.close()
        return jsonify({'erro': 'Aluno não encontrado.'}), 404

    cur.execute(
        '''
        SELECT id FROM emprestimos
        WHERE livro_id = ? AND aluno_id = ? AND status IN ('Pendente', 'Emprestado')
        ''',
        (livro_id, aluno_id),
    )
    if cur.fetchone():
        conn.close()
        return jsonify({'erro': 'Você já tem uma solicitação em andamento para este livro.'}), 409

    agora = datetime.now(timezone.utc).isoformat(timespec='seconds')
    cur.execute(
        '''
        INSERT INTO emprestimos (livro_id, aluno_id, status, data_solicitacao)
        VALUES (?, ?, 'Pendente', ?)
        ''',
        (livro_id, aluno_id, agora),
    )
    emprestimo_id = cur.lastrowid
    conn.commit()

    cur.execute(EMPRESTIMO_SELECT + ' WHERE e.id = ?', (emprestimo_id,))
    emprestimo = cur.fetchone()
    conn.close()

    return (
        jsonify({'mensagem': 'Solicitação enviada!', 'emprestimo': row_to_emprestimo(emprestimo)}),
        201,
    )


@app.route('/api/emprestimos/<int:emprestimo_id>/aprovar', methods=['PUT'])
@login_obrigatorio
def aprovar_emprestimo(emprestimo_id):
    conn = conectar()
    conn.execute('BEGIN IMMEDIATE')
    cur = conn.cursor()

    cur.execute('SELECT * FROM emprestimos WHERE id = ?', (emprestimo_id,))
    emprestimo = cur.fetchone()
    if not emprestimo:
        conn.close()
        return jsonify({'erro': 'Empréstimo não encontrado.'}), 404
    if emprestimo['status'] != 'Pendente':
        conn.close()
        return jsonify({'erro': 'Apenas solicitações pendentes podem ser aprovadas.'}), 409

    cur.execute('SELECT quantidade FROM livros WHERE id = ?', (emprestimo['livro_id'],))
    livro = cur.fetchone()
    if not livro or (livro['quantidade'] or 0) <= 0:
        conn.close()
        return jsonify({'erro': 'Livro indisponível no momento.'}), 409

    hoje = datetime.now(timezone.utc)
    prazo = (hoje + timedelta(days=PRAZO_EMPRESTIMO_DIAS)).date().isoformat()

    cur.execute(
        '''
        UPDATE emprestimos
        SET status = 'Emprestado', data_emprestimo = ?, prazo = ?
        WHERE id = ?
        ''',
        (hoje.date().isoformat(), prazo, emprestimo_id),
    )
    cur.execute(
        'UPDATE livros SET quantidade = quantidade - 1 WHERE id = ?',
        (emprestimo['livro_id'],),
    )
    conn.commit()

    cur.execute(EMPRESTIMO_SELECT + ' WHERE e.id = ?', (emprestimo_id,))
    row = cur.fetchone()
    conn.close()
    return jsonify({'mensagem': 'Empréstimo aprovado!', 'emprestimo': row_to_emprestimo(row)})


@app.route('/api/emprestimos/<int:emprestimo_id>/rejeitar', methods=['PUT'])
@login_obrigatorio
def rejeitar_emprestimo(emprestimo_id):
    conn = conectar()
    conn.execute('BEGIN IMMEDIATE')
    cur = conn.cursor()
    cur.execute('SELECT status FROM emprestimos WHERE id = ?', (emprestimo_id,))
    emprestimo = cur.fetchone()
    if not emprestimo:
        conn.close()
        return jsonify({'erro': 'Empréstimo não encontrado.'}), 404
    if emprestimo['status'] != 'Pendente':
        conn.close()
        return jsonify({'erro': 'Apenas solicitações pendentes podem ser rejeitadas.'}), 409

    cur.execute("UPDATE emprestimos SET status = 'Rejeitado' WHERE id = ?", (emprestimo_id,))
    conn.commit()

    cur.execute(EMPRESTIMO_SELECT + ' WHERE e.id = ?', (emprestimo_id,))
    row = cur.fetchone()
    conn.close()
    return jsonify({'mensagem': 'Solicitação rejeitada.', 'emprestimo': row_to_emprestimo(row)})


@app.route('/api/emprestimos/<int:emprestimo_id>/devolver', methods=['PUT'])
@login_obrigatorio
def devolver_emprestimo(emprestimo_id):
    conn = conectar()
    conn.execute('BEGIN IMMEDIATE')
    cur = conn.cursor()
    cur.execute('SELECT * FROM emprestimos WHERE id = ?', (emprestimo_id,))
    emprestimo = cur.fetchone()
    if not emprestimo:
        conn.close()
        return jsonify({'erro': 'Empréstimo não encontrado.'}), 404
    if emprestimo['status'] != 'Emprestado':
        conn.close()
        return jsonify({'erro': 'Apenas empréstimos ativos podem ser devolvidos.'}), 409

    hoje = datetime.now(timezone.utc).date().isoformat()
    cur.execute(
        "UPDATE emprestimos SET status = 'Devolvido', data_devolucao = ? WHERE id = ?",
        (hoje, emprestimo_id),
    )
    cur.execute(
        'UPDATE livros SET quantidade = quantidade + 1 WHERE id = ?',
        (emprestimo['livro_id'],),
    )
    conn.commit()

    cur.execute(EMPRESTIMO_SELECT + ' WHERE e.id = ?', (emprestimo_id,))
    row = cur.fetchone()
    conn.close()
    return jsonify({'mensagem': 'Devolução registrada!', 'emprestimo': row_to_emprestimo(row)})


@app.route('/api/emprestimos/<int:emprestimo_id>', methods=['DELETE'])
@login_obrigatorio
def excluir_emprestimo(emprestimo_id):
    conn = conectar()
    cur = conn.cursor()
    cur.execute("DELETE FROM emprestimos WHERE id = ? AND status IN ('Pendente', 'Rejeitado', 'Devolvido')", (emprestimo_id,))
    if cur.rowcount == 0:
        conn.close()
        return jsonify({'erro': 'Empréstimo não encontrado ou não pode ser removido.'}), 404
    conn.commit()
    conn.close()
    return jsonify({'mensagem': 'Registro removido.'})


if __name__ == '__main__':
    app.run(port=int(os.getenv('PORT', '5000')))
