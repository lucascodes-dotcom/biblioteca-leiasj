"""Testes de integração com SQLite descartável e clientes HTTP independentes."""
import os
import secrets
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

TEMP = tempfile.TemporaryDirectory()
ADMIN = dict(nomeCompleto='Equipe Teste', codigo='TESTE', senha=secrets.token_urlsafe())
CONFIG = dict(FLASK_SECRET_KEY=secrets.token_urlsafe(), ADMIN_NOME=ADMIN['nomeCompleto'],
              ADMIN_CODIGO=ADMIN['codigo'], ADMIN_SENHA=ADMIN['senha'],
              DATABASE_PATH=str(Path(TEMP.name) / 'init.db'))
with patch.dict(os.environ, CONFIG):
    from backend import app as api


class Biblioteca(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        banco = str(Path(pasta.name) / 'db.sqlite')
        db = patch.object(api, 'DB', banco)
        db.start()
        self.addCleanup(db.stop)
        with patch.dict(os.environ, CONFIG):
            api.criar_banco(banco)
        self.client = api.app.test_client()
        self.staff = api.app.test_client()
        self.assertEqual(self.staff.post('/api/bibliotecario/login', json=ADMIN).status_code, 200)
        self.leitor = dict(nomeCompleto='Pessoa Teste', serie='6º', sala='A', senha='teste123')

    def entrar(self, cliente, **extra):
        dados = {**self.leitor, **extra}
        self.assertEqual(cliente.post('/api/alunos', json=dados).status_code, 201)
        res = cliente.post('/api/alunos/login', json=dados)
        self.assertEqual(res.status_code, 200)
        self.assertNotIn('senha', res.json)
        return res.json['id']

    def test_capas_do_acervo_e_prioridade_da_capa_manual(self):
        livros = self.client.get('/api/livros').json
        self.assertEqual(len(livros), 10)
        for livro in livros:
            self.assertRegex(livro['capa'], r'^https://covers.openlibrary.org/b/(?:isbn/\d{13}|id/\d+)-M\.jpg\?default=false$')
        with sqlite3.connect(api.DB) as db:
            db.execute("UPDATE livros SET capa = 'manual' WHERE titulo = 'Dom Casmurro'")
        self.assertEqual(self.client.get('/api/livros?busca=Casmurro').json[0]['capa'], 'manual')

    def test_inicializacao_preserva_dados(self):
        with sqlite3.connect(api.DB) as con:
            con.execute('CREATE TABLE usuarios (nome TEXT)')
            con.execute("INSERT INTO usuarios VALUES ('legado')")
        api.criar_banco(api.DB)
        with sqlite3.connect(api.DB) as con:
            self.assertEqual(con.execute('SELECT nome FROM usuarios').fetchone()[0], 'legado')
            self.assertEqual(con.execute('SELECT count(*) FROM bibliotecarios').fetchone()[0], 1)
        self.assertEqual(self.client.get('/api/health').json, {'status':'ok'})
        self.assertEqual(len(self.client.get('/api/livros?busca=Dom%20Casmurro').json), 1)

    def test_perfis_e_logout(self):
        self.entrar(self.client, tipo='funcionario', funcao='Professor')
        self.assertEqual(self.client.get('/api/sessao').json['tipo'], 'funcionario')
        self.assertEqual(self.client.get('/api/alunos').status_code, 403)
        self.assertEqual(self.staff.get('/api/alunos').json[0]['funcao'], 'Professor')
        for cliente in [self.client, self.staff]:
            self.assertEqual(cliente.post('/api/logout').status_code, 200)
            self.assertEqual(cliente.get('/api/sessao').status_code, 401)

    def test_homonimos(self):
        self.entrar(self.client)
        self.entrar(self.client, sala='B')
        dados = {**self.leitor, 'sala':''}
        self.assertEqual(self.client.post('/api/alunos/login', json=dados).status_code, 409)

    def test_emprestimos_privados(self):
        leitor = self.entrar(self.client)
        outro = api.app.test_client()
        self.entrar(outro, nomeCompleto='Outra Pessoa')
        for c in [outro, api.app.test_client()]:
            self.assertEqual(c.get(f'/api/alunos/{leitor}/emprestimos').status_code, 403)
            self.assertEqual(c.post('/api/emprestimos',json={'livroId':1,'alunoId':leitor}).status_code,403)

    def test_ciclo_e_estoque(self):
        self.entrar(self.client)
        def solicitar(_):
            return self.client.post('/api/emprestimos', json={'livroId':1})
        with ThreadPoolExecutor(2) as pool:
            respostas = list(pool.map(solicitar, range(2)))
        self.assertEqual(sorted(r.status_code for r in respostas), [201,409])
        pedido = next(r.json['emprestimo']['id'] for r in respostas if r.status_code == 201)
        def estoque():
            return next(l['quantidade'] for l in self.client.get('/api/livros').json if l['id']==1)
        inicial = estoque()
        for acao, esperado in [('aprovar', inicial-1), ('devolver', inicial)]:
            rota = f'/api/emprestimos/{pedido}/{acao}'
            self.assertEqual(self.staff.put(rota).status_code,200)
            self.assertEqual(self.staff.put(rota).status_code,409)
            self.assertEqual(estoque(),esperado)

    def test_demo_desligada_por_padrao(self):
        with patch.dict(os.environ, {'DEMO_VISITANTES': 'false'}):
            self.assertEqual(self.client.post('/api/demo', json={}).status_code, 404)

    @patch.dict(os.environ, {'DEMO_VISITANTES': 'true'})
    def test_demo_isolada(self):
        outro = api.app.test_client()
        for cliente in (self.client, outro):
            self.assertEqual(cliente.post('/api/demo', json={}).status_code, 200)
            self.assertTrue(cliente.get('/api/sessao').json['demonstracao'])
        self.assertEqual(self.client.put('/api/emprestimos/1/aprovar').status_code, 200)
        self.assertEqual(outro.get('/api/emprestimos').json[0]['status'], 'Pendente')
        self.assertEqual(self.staff.get('/api/emprestimos').json, [])
        self.assertEqual(self.client.post('/api/logout').status_code, 200)
        self.assertEqual(self.client.get('/api/sessao').status_code, 401)
        with patch.object(api, 'monotonic', return_value=1e15):
            self.assertEqual(outro.get('/api/emprestimos').status_code, 401)
