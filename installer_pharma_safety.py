#!/usr/bin/env python3
"""Patch minimal, vérifié et idempotent, de la version installée de MetaSafe.
Ne remplace jamais app.py ni public/index.html en bloc.
"""
from __future__ import annotations
from datetime import datetime
from pathlib import Path
import shutil
import sys

ROOT=Path(__file__).resolve().parent


def patch_app(text: str) -> str:
    inc='from pharma_safety import router as pharma_safety_router\napp.include_router(pharma_safety_router)\n'
    if 'app.include_router(pharma_safety_router)' in text:
        return text
    static="app.mount('/', StaticFiles("
    if static not in text:
        raise RuntimeError('Point de montage statique introuvable dans app.py : modification annulée.')
    return text.replace(static,inc+'\n'+static,1)


def patch_html(text: str) -> str:
    if 'src="/pharma_safety_ui.js"' not in text:
        token='</head>'
        if token not in text:
            raise RuntimeError('Balise </head> introuvable : modification annulée.')
        text=text.replace(token,'<script defer src="/pharma_safety_ui.js"></script>\n'+token,1)
    call='if(window.MetaSafePharmaSafety)window.MetaSafePharmaSafety.mount(d);'
    if call not in text:
        # Ancre présente dans les dernières versions de l'interface sans toucher aux blocs ADMET.
        anchors=["$('#btWebRetry').addEventListener('click',()=>{if(last)startBioTransformerWeb(last.identite.smiles,analysisEpoch);});",
                 "$('#fusionGloryxBtn').addEventListener('click',fusionFetchGloryx);"]
        anchor=next((a for a in anchors if a in text),None)
        if anchor is None:
            raise RuntimeError('Impossible de repérer la fin de render(d) : modification annulée.')
        text=text.replace(anchor,anchor+'\n '+call,1)
    return text


def main():
    app=ROOT/'app.py'
    html=ROOT/'public'/'index.html'
    frontend=ROOT/'public'/'pharma_safety_ui.js'
    backend=ROOT/'pharma_safety.py'
    if not all(x.exists() for x in (app,html,frontend,backend)):
        raise SystemExit('Fichiers manquants : placer le ZIP extrait à la racine du projet MetaSafe.')
    original_a=app.read_text(encoding='utf-8')
    original_h=html.read_text(encoding='utf-8')
    new_a=patch_app(original_a)
    new_h=patch_html(original_h)
    # Vérifier AVANT toute écriture.
    compile(new_a,str(app),'exec')
    if 'window.MetaSafePharmaSafety.mount(d)' not in new_h:
        raise RuntimeError('Appel à l’interface manquant')
    if original_a==new_a and original_h==new_h:
        print('Module déjà installé : aucune modification nécessaire.');return
    date=datetime.now().strftime('%Y%m%d_%H%M%S')
    bdir=ROOT/('sauvegarde_securite_analogues_'+date)
    bdir.mkdir(parents=True,exist_ok=False)
    (bdir/'public').mkdir()
    shutil.copy2(app,bdir/'app.py')
    shutil.copy2(html,bdir/'public'/'index.html')
    # Remplacement atomique pour éviter un fichier tronqué lors d'une interruption.
    pa=app.with_suffix('.pharmasafety.tmp')
    ph=html.with_suffix('.pharmasafety.tmp')
    try:
        pa.write_text(new_a,encoding='utf-8')
        ph.write_text(new_h,encoding='utf-8')
        pa.replace(app)
        ph.replace(html)
    except Exception:
        shutil.copy2(bdir/'app.py',app)
        shutil.copy2(bdir/'public'/'index.html',html)
        raise
    finally:
        pa.unlink(missing_ok=True)
        ph.unlink(missing_ok=True)
    print('Module intégré dans app.py et public/index.html')
    print('Sauvegarde :',bdir.name)
    print('Redémarrer Uvicorn et actualiser le navigateur (Cmd + Shift + R).')

if __name__=='__main__':
    try:main()
    except (RuntimeError,OSError,SyntaxError) as exc:
        sys.exit('ERREUR, ancien code préservé : '+str(exc))
