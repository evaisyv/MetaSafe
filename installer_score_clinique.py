#!/usr/bin/env python3
"""Ajout non destructif du score V2 au module de sécurité existant.

Ne remplace pas app.py, ni les connecteurs, ni l'index HTML complet.
Exige des ancres précises, sauvegarde AVANT écriture et est idempotent.
"""
from __future__ import annotations
import re
from datetime import datetime
from pathlib import Path
import shutil
import sys

ROOT=Path(__file__).resolve().parent
MARKER='# --- METASAFE SCORE CLINIQUE V3 : ADDON ---'


def patched_backend(src:str)->str:
    if MARKER in src:return src
    if 'def _scoring(*, comparison: list[dict], scenario: str)' not in src or "@router.post('/analyze')" not in src:
        raise RuntimeError('Version de pharma_safety.py non reconnue : aucun remplacement effectué.')
    addon='''\n\n'''+MARKER+'''\nfrom pharma_safety_score_bridge import attach as _meta_attach_score, summarize_auto as _meta_summarize_auto\n_meta_attach_score(router, _ddinter_indications)\n\ndef _scoring(*, comparison: list[dict], scenario: str) -> dict:\n    # Remplace le stub `non_calibré` par le moteur réel à couverture explicite.\n    return _meta_summarize_auto(comparison, scenario)\n'''
    src=src.replace("'score':'non calibré : aucun score clinique inventé'",
        "'score':'barème clinique V2 activé — indice académique non validé'")
    return src+addon


def patched_ui(src:str)->str:
    if 'window.MetaSafeScoreCliniqueUI.render(d)' in src:return src
    pat=r'(?m)^([ \t]*)const scoreView=.*?;[ \t]*$'
    result,n=re.subn(pat,r"\1const scoreView=window.MetaSafeScoreCliniqueUI?window.MetaSafeScoreCliniqueUI.render(d):'<section>Module de score absent</section>';",src,count=1)
    if n!=1 or 'function renderResult(d)' not in src:
        raise RuntimeError('Affichage du score non reconnu dans pharma_safety_ui.js.')
    return result


def patched_html(src:str)->str:
    if 'src="/score_clinique_ui.js"' in src:return src
    if '</head>' not in src or 'pharma_safety_ui.js' not in src:
        raise RuntimeError('Interface HTML incompatible, abandon sans modification.')
    return src.replace('</head>','<script defer src="/score_clinique_ui.js"></script>\n</head>',1)


def main():
    targets={
        ROOT/'pharma_safety.py':patched_backend,
        ROOT/'public'/'pharma_safety_ui.js':patched_ui,
        ROOT/'public'/'index.html':patched_html,
    }
    required=[*targets,ROOT/'pharma_safety_score_bridge.py',ROOT/'public'/'score_clinique_ui.js']
    missing=[str(x.relative_to(ROOT)) for x in required if not x.is_file()]
    if missing:raise RuntimeError('Fichiers manquants : '+', '.join(missing))
    scoring=ROOT/'scoring_securite_clinique.py'
    bundled=ROOT/'fichiers_score'/'scoring_securite_clinique.py'
    if not scoring.exists() and not bundled.is_file():
        raise RuntimeError('Le moteur clinique V2 est absent. Reprendre le ZIP complet.')
    if scoring.exists() and 'def evaluer_securite_clinique(' not in scoring.read_text(encoding='utf-8'):
        raise RuntimeError('Moteur clinique incompatible. Aucun fichier modifié.')
    old={path:path.read_text(encoding='utf-8') for path in targets}
    updates={path:transform(old[path]) for path,transform in targets.items()}
    # Validation avant toute écriture
    compile(updates[ROOT/'pharma_safety.py'],str(ROOT/'pharma_safety.py'),'exec')
    compile((ROOT/'pharma_safety_score_bridge.py').read_text(encoding='utf-8'),'pharma_safety_score_bridge.py','exec')
    if all(updates[path]==old[path] for path in targets) and scoring.exists():
        print('Score clinique déjà installé, aucune modification.');return
    backup=ROOT/('sauvegarde_avant_score_clinique_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    for p in targets:
        dest=backup/p.relative_to(ROOT)
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(p,dest)
    touched=[]
    try:
        for path,text in updates.items():
            if text!=old[path]:
                path.write_text(text,encoding='utf-8');touched.append(path)
        if not scoring.exists():
            shutil.copy2(bundled,scoring)
    except Exception:
        for p in touched:
            shutil.copy2(backup/p.relative_to(ROOT),p)
        raise
    print('INSTALLATION OK. Sauvegarde :',backup.name)
    print('Redémarrer Uvicorn si --reload absent, puis Cmd + Shift + R.')
    print('Score direct : automatique sur les données qualifiées; compléter une revue de RCP pour le score global.')

if __name__=='__main__':
    try:main()
    except (RuntimeError,OSError,SyntaxError) as exc:sys.exit('INSTALLATION ARRÊTÉE : '+str(exc))
