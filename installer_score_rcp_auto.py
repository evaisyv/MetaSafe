#!/usr/bin/env python3
"""Installer idempotent et non destructif du score clinique RCP automatique."""
from __future__ import annotations
from pathlib import Path
from datetime import datetime
import shutil, sys

ROOT=Path(__file__).resolve().parent
PAYLOAD=ROOT/'mise_a_jour_score_rcp'
MARKER='# --- METASAFE RCP AUTOMATIQUE V1 ---'

def patched(src):
    if MARKER in src:return src
    if 'router = APIRouter(' not in src and 'router=APIRouter(' not in src:
        raise RuntimeError('Router pharma_safety.py non reconnu : aucun changement.')
    if "@router.post('/analyze')" not in src:
        raise RuntimeError('Route /analyze manquante : vérifie ta version de pharma_safety.py.')
    return src+'''\n\n'''+MARKER+'''\nfrom pharma_safety_auto_rcp import attach as _attach_auto_rcp\n_attach_auto_rcp(router, _ddinter_indications)\n'''

def main():
    backend=ROOT/'pharma_safety.py'; ui=ROOT/'public'/'score_clinique_ui.js'
    module=ROOT/'pharma_safety_auto_rcp.py'
    source_module=PAYLOAD/'pharma_safety_auto_rcp.py'
    source_ui=PAYLOAD/'score_clinique_ui.js'
    for p in (backend,ui,ROOT/'scoring_securite_clinique.py',source_module,source_ui):
        if not p.is_file(): raise RuntimeError('Fichier nécessaire introuvable : '+str(p))
    original=backend.read_text(encoding='utf-8')
    modified=patched(original)
    compile(modified,str(backend),'exec')
    compile(source_module.read_text(encoding='utf-8'),str(module),'exec')
    import subprocess
    if shutil.which('node'):
        check=subprocess.run(['node','--check',str(source_ui)],capture_output=True,text=True)
        if check.returncode:raise RuntimeError('Erreur JS : '+check.stderr[:300])
    backup=ROOT/('sauvegarde_rcp_automatique_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    for p in (backend,ui,module):
        if p.exists():
            dest=backup/p.relative_to(ROOT);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dest)
    modified_files=[]
    try:
        if original!=modified:
            backend.write_text(modified,encoding='utf-8');modified_files.append(backend)
        shutil.copy2(source_module,module);modified_files.append(module)
        shutil.copy2(source_ui,ui);modified_files.append(ui)
    except Exception:
        for p in modified_files:
            copy=backup/p.relative_to(ROOT)
            if copy.exists():shutil.copy2(copy,p)
            elif p.exists():p.unlink()
        raise
    print('INSTALLATION OK : RCP automatique + extraction clinique + score académique.')
    print('Sauvegarde :',backup)
    print('Ne modifie pas ADMET, Deep-PK, DDInter, ni les moteurs de métabolites.')
    print('Redémarrer Uvicorn si nécessaire, puis Cmd + Shift + R.')

if __name__=='__main__':
    try:main()
    except (RuntimeError,OSError,SyntaxError) as exc:sys.exit('INSTALLATION ARRÊTÉE : '+str(exc))
