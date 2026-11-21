#!/usr/bin/env python3
"""Installe le module additif sans écraser la version courante de MetaSafe."""
from __future__ import annotations
from datetime import datetime
from pathlib import Path
import shutil, sys
ROOT=Path(__file__).resolve().parent


def patch_app(s: str) -> str:
    call = 'from metabolites_principaux import router as metabolites_principaux_router\napp.include_router(metabolites_principaux_router)\n'
    if 'app.include_router(metabolites_principaux_router)' in s:return s
    anchor="app.mount('/', StaticFiles("
    if anchor not in s:raise RuntimeError('Montage statique app.py introuvable. Aucun fichier modifié.')
    return s.replace(anchor,call+'\n'+anchor,1)


def patch_html(s: str) -> str:
    if 'src="/metabolites_principaux_ui.js"' not in s:
        if '</head>' not in s: raise RuntimeError('Balise </head> manquante.')
        s=s.replace('</head>','<script defer src="/metabolites_principaux_ui.js"></script>\n</head>',1)
    mount='if(window.MetaSafeMetabolitesPrincipaux)window.MetaSafeMetabolitesPrincipaux.mount(d);'
    if mount not in s:
        anchors=["if(window.MetaSafePharmaSafety)window.MetaSafePharmaSafety.mount(d);",
                 "$('#btWebRetry').addEventListener('click',()=>{if(last)startBioTransformerWeb(last.identite.smiles,analysisEpoch);});"]
        anchor=next((v for v in anchors if v in s),None)
        if not anchor:raise RuntimeError('Fin de render(d) introuvable. Aucun fichier modifié.')
        s=s.replace(anchor,anchor+'\n '+mount,1)
    refresh='if(window.MetaSafeMetabolitesPrincipaux)window.MetaSafeMetabolitesPrincipaux.refresh(last,data.cards||[]);'
    if refresh not in s:
        # Cette ancre suit la réponse API de fusion des 3 modèles ; ne marche pas
        # sur les anciennes versions 2 modèles, et doit alors échouer sans écrire.
        anchor="const bt=$('#btResult');if(bt)bt.hidden=false;"
        if '/api/fusion-v3/metabolites' not in s or anchor not in s:
            raise RuntimeError('Interface de fusion 3 modèles non reconnue. Aucun fichier modifié.')
        s=s.replace(anchor,refresh+'\n  '+anchor,1)
    return s


def main():
    app=ROOT/'app.py';html=ROOT/'public'/'index.html'
    expected=[app,html,ROOT/'metabolites_principaux.py',ROOT/'public'/'metabolites_principaux_ui.js']
    missing=[str(p.relative_to(ROOT)) for p in expected if not p.exists()]
    if missing:raise RuntimeError('Fichiers manquants : '+', '.join(missing))
    original_a=app.read_text(encoding='utf-8');original_h=html.read_text(encoding='utf-8')
    a=patch_app(original_a);h=patch_html(original_h)
    compile(a,str(app),'exec')
    if original_a==a and original_h==h:
        print('Module déjà installé. Aucune modification.');return
    backup=ROOT/('sauvegarde_avant_metabolites_principaux_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    (backup/'public').mkdir(parents=True)
    shutil.copy2(app,backup/'app.py');shutil.copy2(html,backup/'public'/'index.html')
    try:
        app.write_text(a,encoding='utf-8');html.write_text(h,encoding='utf-8')
    except Exception:
        shutil.copy2(backup/'app.py',app);shutil.copy2(backup/'public'/'index.html',html)
        raise
    print('Installé. Sauvegarde :', backup.name)
    print('Relancer Uvicorn si nécessaire, puis Cmd + Shift + R dans le navigateur.')

if __name__=='__main__':
    try:main()
    except (RuntimeError,OSError,SyntaxError) as exc:sys.exit('INSTALLATION ARRÊTÉE : '+str(exc))
