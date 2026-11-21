"""Ajoute SyGMa au backend et à l'interface de MetaSafe sans écraser le reste.
Écrit des sauvegardes des fichiers modifiés et vérifie la syntaxe Python.
"""
from pathlib import Path
import ast
from datetime import datetime
import re
import shutil

root=Path.cwd()
app=root/'app.py'
index=root/'public'/'index.html'
required=[app,index,root/'sygma_connector.py',root/'sygma_worker.py',root/'public'/'sygma_ui.js']
missing=[str(f) for f in required if not f.is_file()]
if missing:
    raise SystemExit('Fichiers absents : '+', '.join(missing)+'\nLancer cette commande depuis le projet MetaSafe, après extraction du ZIP.')
original_app=app.read_text(encoding='utf-8')
original_html=index.read_text(encoding='utf-8')

# Idempotence : si le bloc est déjà installé une fois, avant StaticFiles, on ne touche plus app.py.
route='from sygma_connector import router as sygma_router\napp.include_router(sygma_router)\n'
route_index=original_app.find('app.include_router(sygma_router)')
mount_original=re.search(r'^\s*app\.mount\(\s*[\'\"]/[\'\"]',original_app,flags=re.MULTILINE)
if not mount_original:
    raise SystemExit("app.mount('/') introuvable. Rien n'a été modifié.")
if (route_index >= 0 and route_index < mount_original.start()
        and original_app.count('app.include_router(sygma_router)') == 1
        and original_app.count('from sygma_connector import router as sygma_router') == 1):
    app_new=original_app
else:
    # Ne retirer que les anciennes lignes de notre connecteur, même si elles sont sous StaticFiles.
    clean=re.sub(r'^[ \t]*(?:from sygma_connector import router as sygma_router|app\.include_router\(sygma_router\))[ \t]*\n','',original_app,flags=re.MULTILINE)
    clean=re.sub(r'^# SyGMa : enregistrer avant le service statique\n','',clean,flags=re.MULTILINE)
    mount=re.search(r'^\s*app\.mount\(\s*[\'\"]/[\'\"]',clean,flags=re.MULTILINE)
    app_new=clean[:mount.start()]+'\n# SyGMa : enregistrer avant le service statique\n'+route+clean[mount.start():]
try:
    ast.parse(app_new)
except SyntaxError as exc:
    raise SystemExit('Le patch Python est invalide : '+str(exc))
if 'id="sygmaHost"' in original_html:
    html_new=original_html
else:
    anchor='<div id="fusionMetaboliteActions"'
    if original_html.count(anchor)!=1:
        raise SystemExit('Impossible de localiser la carte Métabolisme (fusionMetaboliteActions). Aucun fichier modifié.')
    placeholder='<div id="sygmaHost" data-smiles="${encodeURIComponent(identity.smiles||\'\')}" class="mt-3"></div>\n  '
    html_new=original_html.replace(anchor,placeholder+anchor,1)
script='<script src="/sygma_ui.js"></script>'
if script not in html_new:
    if '</body>' not in html_new:
        raise SystemExit('Balise </body> absente du site. Aucun fichier modifié.')
    html_new=html_new.replace('</body>',script+'</body>',1)

# Validation minimale : le nouveau fragment doit être dans une interpolation JS de la carte Métabolisme.
if html_new.count('id="sygmaHost"')!=1:
    raise SystemExit('Erreur : plusieurs encarts SyGMa détectés. Aucun fichier modifié.')

changed=[]
timestamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f')
for original,new_content in [(app,app_new),(index,html_new)]:
    if original.read_text(encoding='utf-8')!=new_content:
        backup=original.with_name(original.stem+f'_avant_sygma_{timestamp}'+original.suffix)
        shutil.copy2(original,backup)
        original.write_text(new_content,encoding='utf-8')
        changed.append((original,backup))
if changed:
    for source,saved in changed:
        print('Modifié :',source.relative_to(root),'— sauvegarde :',saved.relative_to(root))
else:
    print('SyGMa est déjà intégré. Aucun changement nécessaire.')
print('Vérification : python -m unittest -v test_sygma_connector.py')
print('Puis redémarrer MetaSafe et ouvrir Métabolisme → SyGMa.')
