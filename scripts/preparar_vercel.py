"""Prepara uma pasta nova para publicar a demonstração Flask sem enviar .env ou bancos."""
from pathlib import Path
import shutil
import sys

raiz = Path(__file__).resolve().parents[1]
destino = Path(sys.argv[1]).resolve()
if not (raiz / "dist/index.html").is_file():
    sys.exit("Execute npm run build antes de preparar a demonstração.")
destino.mkdir(parents=True, exist_ok=False)
(destino / "backend").mkdir()
for nome in ("backend/__init__.py", "backend/app.py", "backend/init_db.py",
             "requirements.txt", "vercel.json"):
    shutil.copyfile(raiz / nome, destino / nome)
shutil.copytree(raiz / "dist/assets", destino / "public/assets")
shutil.copyfile(raiz / "dist/index.html", destino / "public/index.html")
# O Flask também responde à raiz quando a requisição chega diretamente à função.
(destino / "dist").mkdir()
shutil.copyfile(raiz / "dist/index.html", destino / "dist/index.html")
(destino / "app.py").write_text('''"""Ambiente isolado por processo para demonstrações temporárias."""
import os
import secrets
import tempfile

os.environ["DATABASE_PATH"] = tempfile.mkdtemp(prefix="leiasj-") + "/demo.db"
os.environ["FLASK_SECRET_KEY"] = secrets.token_hex(32)
os.environ["SESSION_COOKIE_SECURE"] = "true"

from backend.app import app
''', encoding="utf-8")
