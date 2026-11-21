#!/usr/bin/env python3
"""Correction additive de l'extraction RCP 4.5 et du contexte du score.

Le barème mathématique et toutes les autres rubriques RCP restent inchangés.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
BACKEND_MARK = "# MetaSafe : extraction documentee des interactions RCP 4.5 v1"
FRONTEND_MARK = "/* MetaSafe : lecture contextuelle de l'indice clinique v1 */"

RCP_45_CODE = '''
    # Interactions du RCP : catégories explicites prioritaires, puis mentions
    # narratives vérifiables. Jamais de "risque nul" si la rubrique est muette.
    from rcp_interactions_documentees import qualifier_rcp_45
    interaction_45 = qualifier_rcp_45(sec.get('4.5',''))
    if interaction_45:
        evidence['interactions_cliniques'] = {
            'source':source,'preuve':proof,'referentiel':'RCP',
            'niveaux':[interaction_45['niveau']],
        }
        excerpts.extend(
            {'rubrique':'4.5',
             'element':'Interaction documentée · '+interaction_45['mode'],
             'extrait':fragment}
            for fragment in interaction_45['passages'][:2]
        )
'''

CONTEXT_NOTE = (
    ' Ce barème porte sur les signaux documentaires les plus préoccupants '
    'du RCP; certains ne concernent que des doses, des durées, des '
    'associations ou des populations particulières. Il ne modélise '
    'ni la probabilité de toxicité à dose usuelle ni le bénéfice-risque '
    'pour une personne donnée. Une donnée manquante reste non évaluée.'
)

UI_NOTE = (
    '  <div class="border-l-4 border-slate-400 bg-slate-50 p-3 text-xs text-slate-700">'
    '<b>Comment lire ce score :</b> il synthétise les risques les plus '
    'préoccupants identifiés dans le RCP. Ce n’est ni un pourcentage de '
    'tolérance à dose thérapeutique ni une note de sécurité pour un patient '
    'particulier. Les risques de surdosage, de durée d’exposition et '
    'd’interactions dépendent du contexte clinique.</div>\n'
)


class IncompatibleSource(RuntimeError):
    pass


def patch_backend(text: str) -> str:
    if BACKEND_MARK in text:
        return text
    start = "    ddi=_norm(sec.get('4.5',''))"
    finish = "    metadata={'cis':cis,"
    if text.count(start) != 1 or text.count(finish) != 1:
        raise IncompatibleSource('Structure de la fonction extract_rcp_evidence incompatible.')
    a = text.index(start)
    b = text.index(finish, a)
    if 'evidence[\'interactions_cliniques\']' not in text[a:b]:
        raise IncompatibleSource('Bloc des interactions RCP inattendu : arrêt sans écriture.')
    text = text[:a] + RCP_45_CODE + text[b:]
    key = "'limites':'Extraction automatique par règles ;"
    if text.count(key) != 1:
        raise IncompatibleSource('Message de limites du RCP introuvable.')
    # Préserve le texte de limite existant et ajoute la mise en contexte.
    limit_end = "données d’une spécialité donnée et non de toutes les présentations.'}"
    if text.count(limit_end) != 1:
        raise IncompatibleSource('Limites RCP incompatibles.')
    text = text.replace(
        limit_end,
        "données d’une spécialité donnée et non de toutes les présentations."
        + CONTEXT_NOTE
        + "', 'interaction_rcp_45': interaction_45}",
        1,
    )
    compile(text, '<pharma_safety_auto_rcp>', 'exec')
    return text + '\n' + BACKEND_MARK + '\n'


def patch_frontend(text: str) -> str:
    if FRONTEND_MARK in text:
        return text
    anchor = '  ${scoreBox(res)}'
    # Ne remplacer que le panel de score AUTOMATIQUE, pas le barème lui-même.
    if text.count(anchor) != 1:
        raise IncompatibleSource('Point de lecture du score automatique introuvable.')
    text = text.replace(anchor, UI_NOTE + anchor, 1)
    return text + '\n' + FRONTEND_MARK + '\n'


def install(root: Path) -> str:
    paths = {
        root / 'pharma_safety_auto_rcp.py':patch_backend,
        root / 'public' / 'score_clinique_ui.js':patch_frontend,
    }
    module_src = ROOT / 'rcp_interactions_documentees.py'
    module_dest = root / module_src.name
    if not module_src.is_file():
        raise FileNotFoundError('Module RCP 4.5 absent dans le ZIP.')
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        raise FileNotFoundError('Fichiers MetaSafe manquants : '+', '.join(missing))
    original = {p:p.read_text(encoding='utf-8') for p in paths}
    modified = {p:fn(original[p]) for p,fn in paths.items()}
    if modified == original and module_dest.is_file() and module_dest.read_bytes() == module_src.read_bytes():
        return 'Correctif déjà installé : aucun doublon.'
    if shutil.which('node'):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'score_clinique_ui.js'
            f.write_text(modified[root/'public'/'score_clinique_ui.js'],encoding='utf-8')
            check=subprocess.run(['node','--check',str(f)],capture_output=True,text=True,check=False)
            if check.returncode:
                raise IncompatibleSource('JavaScript incompatible : '+check.stderr[:300])

    stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    backup=root/('sauvegarde_avant_rcp_interactions_'+stamp)
    for p in paths:
        dest=backup/p.relative_to(root)
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(p,dest)
    if module_dest.is_file():
        shutil.copy2(module_dest,backup/module_dest.name)

    changed=[]
    try:
        shutil.copy2(module_src,module_dest)
        for p,content in modified.items():
            if content!=original[p]:
                p.write_text(content,encoding='utf-8')
                changed.append(p)
    except OSError:
        for p in changed:
            shutil.copy2(backup/p.relative_to(root),p)
        if (backup/module_dest.name).is_file():
            shutil.copy2(backup/module_dest.name,module_dest)
        else:
            module_dest.unlink(missing_ok=True)
        raise
    return (
        'Correctif RCP interactions installé. Sauvegarde : '+backup.name+
        '\nRelancer le serveur MetaSafe puis actualiser avec Cmd + Maj + R.'
    )


def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    args=parser.parse_args()
    try:
        print(install(args.root.resolve()))
    except (IncompatibleSource,FileNotFoundError,OSError) as exc:
        parser.exit(1,'Installation interrompue sans modification : '+str(exc)+'\n')


if __name__=='__main__':
    main()
