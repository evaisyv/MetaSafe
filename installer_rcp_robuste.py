#!/usr/bin/env python3
"""Installer du correctif de recherche RCP: sauvegardes + validation avant écriture."""
from pathlib import Path
from datetime import datetime
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
NEW = ROOT / 'mise_a_jour_rcp_robuste' / 'pharma_safety_auto_rcp.py'
OLD = ROOT / 'pharma_safety_auto_rcp.py'
JS = ROOT / 'public' / 'score_clinique_ui.js'


def main():
    if not NEW.is_file():
        raise RuntimeError('Module du correctif introuvable dans le ZIP.')
    if not OLD.is_file():
        raise RuntimeError('Module RCP automatique déjà installé introuvable. Ne rien remplacer.')
    original = OLD.read_text(encoding='utf-8')
    required = ('class ScoreRequest(', 'def find_rcp(', 'def compute(', 'def attach(', 'def extract_rcp_evidence(')
    if not all(x in original for x in required):
        raise RuntimeError('Ta version du connecteur n’a pas la structure attendue. Aucune modification faite.')
    candidate = NEW.read_text(encoding='utf-8')
    compile(candidate, str(OLD), 'exec')
    old_js = JS.read_text(encoding='utf-8') if JS.is_file() else None
    # The RCP fallback may need longer than the old 60s request deadline.
    new_js = (old_js.replace('controller.abort(),60000', 'controller.abort(),110000')
              if old_js is not None else None)
    if old_js is not None and new_js!=old_js and shutil.which('node'):
        temp = ROOT / '_metasafe_rcp_js_check_tmp.js'
        try:
            temp.write_text(new_js, encoding='utf-8')
            check = subprocess.run(['node','--check',str(temp)],capture_output=True,text=True)
            if check.returncode:
                raise RuntimeError('JS invalide : ' + check.stderr[:220])
        finally:
            temp.unlink(missing_ok=True)
    backup = ROOT / ('sauvegarde_avant_rcp_robuste_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    for file in [OLD, JS] if JS.is_file() else [OLD]:
        dest=backup/file.relative_to(ROOT)
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(file,dest)
    try:
        OLD.write_text(candidate,encoding='utf-8')
        if new_js is not None and new_js!=old_js:
            JS.write_text(new_js,encoding='utf-8')
    except Exception:
        shutil.copy2(backup/OLD.relative_to(ROOT), OLD)
        if JS.is_file() and (backup/JS.relative_to(ROOT)).exists():
            shutil.copy2(backup/JS.relative_to(ROOT), JS)
        raise
    print('CORRECTIF RCP INSTALLÉ : recherche par DCI, sels, génériques, marques et repli BDPM officiel.')
    print('SAUVEGARDE :', backup)
    print('Aucun changement dans les moteurs ADMET/Deep-PK/métabolites.')
    print('Pour actualiser : redémarrer Uvicorn si nécessaire, puis Cmd+Shift+R.')

if __name__=='__main__':
    try:
        main()
    except (RuntimeError,OSError,SyntaxError) as exc:
        sys.exit('INSTALLATION ANNULÉE : '+str(exc))
