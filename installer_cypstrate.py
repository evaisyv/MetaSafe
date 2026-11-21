"""Install or repair CYPstrate routing BEFORE the catch-all / static mount.

Idempotent; backs up app.py if it changes. Use from MetaSafe project root.
"""
from pathlib import Path
import ast
import re
import shutil
from datetime import datetime

root = Path.cwd()
app = root / 'app.py'
connector = root / 'cypstrate_connector.py'
if not app.is_file() or not connector.is_file():
    raise SystemExit('ERREUR : exécuter depuis MetaSafe, avec app.py et cypstrate_connector.py présents.')

original = app.read_text(encoding='utf-8')
# Idempotence : if exactly one route is already placed before the catch-all mount,
# don't touch app.py again (even if this installer is rerun).
existing_route = original.find('app.include_router(cypstrate_router)')
existing_mount = original.find("app.mount('/'")
if existing_mount < 0:
    existing_mount = original.find('app.mount("/"')
if existing_route >= 0 and existing_mount >= 0 and existing_route < existing_mount \
        and original.count('app.include_router(cypstrate_router)') == 1:
    print('Route CYPstrate déjà installée au bon endroit. Aucun changement.')
    raise SystemExit(0)
# Only remove the exact two CYPstrate lines inserted by the older installer.
old_lines = re.compile(r'^\s*(?:from cypstrate_connector import router as cypstrate_router|app\.include_router\(cypstrate_router\))\s*\n', re.MULTILINE)
cleaned = old_lines.sub('', original)
line = "from cypstrate_connector import router as cypstrate_router\napp.include_router(cypstrate_router)\n\n"
# Include the route BEFORE StaticFiles mounted at '/' or it becomes unreachable.
mount = re.search(r'^\s*app\.mount\(\s*[\'\"]/[\'\"]', cleaned, re.MULTILINE)
if not mount:
    raise SystemExit("ERREUR : app.mount('/') introuvable ; aucune modification effectuée.")
updated = cleaned[:mount.start()] + '\n# CYPstrate : route API placée avant la route catch-all statique\n' + line + cleaned[mount.start():]
try:
    ast.parse(updated)
except SyntaxError as exc:
    raise SystemExit(f'ERREUR : modification non valide : {exc}. Rien ne change.')
if original == updated:
    print('Route CYPstrate déjà installée au bon endroit. Aucun changement.')
else:
    backup = root / f'app_avant_cypstrate_ui_{datetime.now():%Y%m%d_%H%M%S}.py'
    shutil.copy2(app, backup)
    app.write_text(updated, encoding='utf-8')
    print('CYPstrate activé AVANT le serveur statique. Sauvegarde :',backup)
    print('Redémarre le serveur Uvicorn pour activer les routes.')
