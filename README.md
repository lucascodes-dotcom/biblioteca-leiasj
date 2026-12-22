# LeiaSJ

[Testar como bibliotecário](https://leiasj-demo.onrender.com/login) · [Portfólio de Lucas](https://lucas-marques-dev.onrender.com/) · [Explorar o catálogo sem cadastro](https://leiasj-demo.onrender.com/catalogo) · [Abrir a página inicial](https://leiasj-demo.onrender.com/)

O serviço gratuito pode levar cerca de um minuto para abrir após um período de inatividade. Os dados são temporários. Use apenas informações fictícias. A demonstração pública permite solicitar empréstimos e não oferece conta administrativa compartilhada.
Com `DEMO_VISITANTES=true`, abra [Login](https://leiasj-demo.onrender.com/login) e escolha **Testar como bibliotecário**. Cada sessão usa uma base fictícia separada em memória por até 20 minutos. Use um único worker. Há limite de 32 sessões de teste simultâneas.


Biblioteca escolar de demonstração em React, Flask e SQLite. A rota `/catalogo` permite pesquisar dez obras de exemplo por título, autor ou gênero sem criar conta. Experimente buscar **capitaes** e filtrar por disponibilidade.

## Como experimentar

1. Entre como visitante ou crie um aluno com nome fictício, série, sala e uma senha exclusiva para o teste. O cadastro de funcionário usa a função e também dá acesso de leitor.
2. Faça login e solicite um livro. O pedido fica pendente até a aprovação. Recarregue a página para conferir a sessão.
3. Com um bibliotecário configurado, abra **Empréstimos**, aprove o pedido e registre a devolução. O estoque diminui na aprovação e volta na devolução.

O navegador utiliza o cookie de sessão do Flask. Os cadastros antigos que existiam apenas no navegador precisam ser refeitos. A aplicação remove as antigas cópias locais de credenciais.

## Execução local

Use Python 3.12, Node.js 22 e um ambiente virtual. Na raiz do projeto, em um shell POSIX, execute

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
npm ci --include=dev
npm run build
export FLASK_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
python -m flask --app wsgi run
```

Abra http://127.0.0.1:5000. Para editar React com recarga automática, rode também `npm run dev`. O Vite encaminha `/api` ao Flask na porta 5000. Mantenha `VITE_API_URL` vazio para usar a mesma origem.

O banco local padrão é `biblioteca.db`. Para escolher outro caminho, defina `DATABASE_PATH` antes de iniciar. Para criar o primeiro bibliotecário em um banco sem administradores, configure no ambiente privado `ADMIN_NOME`, `ADMIN_CODIGO` e `ADMIN_SENHA` (mínimo de 12 caracteres). Remova essas variáveis após a criação se o banco for persistente. Nunca coloque credenciais no código ou em variáveis VITE.

## Demonstração no Render

O Blueprint `render.yaml` configura um único serviço web Free. O Gunicorn entrega a interface compilada e a API no mesmo domínio. O script `sh start-demo.sh` renova a chave de sessão a cada inicialização. Não há senha de administrador padrão. Sem as variáveis de administrador, visitantes podem consultar, criar leitores e enviar pedidos, mas não aprová-los.

**Use somente dados fictícios.** O arquivo SQLite em `/tmp/leiasj` é temporário. Contas, empréstimos e alterações podem sumir com a suspensão, reinicialização ou publicação. O primeiro acesso após inatividade pode demorar. Consulte os [limites do Render Free](https://render.com/docs/free).

A Vercel é opcional e hospeda apenas a interface nesta configuração. Para separar os serviços, defina `VITE_API_URL` no build da interface, `FRONTEND_ORIGIN` com a origem HTTPS exata no Flask e habilite `ENABLE_CROSS_SITE_COOKIES` e `SESSION_COOKIE_SECURE`. Restrições de cookies entre sites podem impedir o login. Prefira a origem única.

## Verificações

```sh
python -m unittest discover -s tests -v
npm run lint
npm run build
```

Os testes usam bancos temporários. Consulte `GET /api/health` para verificar a leitura do banco, `GET /api/livros` para o catálogo e `GET /api/sessao` para o perfil autenticado. A saída usa `POST /api/logout`.

## Demonstração independente na Vercel

Outra opção é publicar a interface compilada junto com a função Flask. Após o build sem VITE_API_URL, execute `python scripts/preparar_vercel.py ../leiasj-demo` com um caminho novo e publique essa pasta usando o preset Flask. Cada processo da função tem um SQLite temporário e sua própria chave de sessão. Ao mudar de instância ou reiniciar, o acesso e os cadastros podem ser perdidos. Para demonstrar operações entre usuários, prefira o serviço único ou a execução local.

## Capas

O catálogo preserva imagens cadastradas e tenta localizar as dez obras iniciais por ISBN ou identificador de capa na [Open Library](https://openlibrary.org/dev/docs/api/covers). Se a capa estiver ausente ou falhar, o navegador consulta o Google Books por título e autor. Sem uma imagem válida, aparece uma composição local com título e autoria. Teste a seleção com `node --test tests/capas.test.js`.
