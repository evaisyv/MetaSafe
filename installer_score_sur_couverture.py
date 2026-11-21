#!/usr/bin/env python3
"""MetaSafe : afficher les points favorables sur la couverture évaluée.

Conserve les calculs de risque, les poids et les protections patient. Supprime
uniquement le seuil arbitraire de 70 points de couverture TOTALE ; la revue
clinique minimale (55 points dont les EI) reste exigée pour une note clinique.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
ENGINE_MARK = "# MetaSafe : indice sur points evalues v1"
UI_MARK = "/* MetaSafe : affichage points favorables sur couverture v1 */"


class SourceIncompatible(RuntimeError):
    pass


def _replace_once(source: str, old: str, new: str, label: str) -> str:
    if source.count(old) != 1:
        raise SourceIncompatible(f"{label} : version locale incompatible, aucune modification.")
    return source.replace(old, new, 1)


def patch_engine(source: str) -> str:
    if ENGINE_MARK in source:
        return source
    source = _replace_once(
        source,
        'VERSION = "metasafe-securite-clinique-2.0-exploratoire"',
        'VERSION = "metasafe-securite-clinique-2.1-sur-couverture"',
        "Version du calcul",
    )
    source = _replace_once(
        source,
        '    numeric = round(sum(x["points_favorables"] for x in evaluated) / covered * 100, 1) if covered else None',
        '    points_favorables_total = round(sum(x["points_favorables"] for x in evaluated), 2)\n'
        '    numeric = round(points_favorables_total / covered * 100, 1) if covered else None',
        "Total des points favorables",
    )
    source = _replace_once(
        source,
        '    enough = covered>=70 and covered_clinical>=55 and has_clinical_events',
        '    # Pas de seuil minimal de couverture TOTALE : afficher sur les points\n'
        '    # réellement évalués. Maintenir les garde-fous cliniques existants.\n'
        '    enough = covered_clinical>=55 and has_clinical_events',
        "Suppression du seuil total 70",
    )
    source = _replace_once(
        source,
        '    if covered < 95 and status in ("direct_documente","extrapole_analogue"):',
        '    if covered < 100 and status in ("direct_documente","extrapole_analogue"):',
        "Caractère partiel",
    )
    source = _replace_once(
        source,
        '    return {"version":VERSION,"scenario":scenario,"statut":status,"score_securite_100":numeric,',
        '    # Le champ historique score_securite_100 garde son ratio normalisé\n'
        '    # pour compatibilité API ; l’interface affiche le numérateur réel\n'
        '    # et le dénominateur évalué, jamais ce ratio comme score global /100.\n'
        '    points_partiels = points_favorables_total if numeric is not None else None\n'
        '    max_partiel = covered if numeric is not None else None\n'
        '    return {"version":VERSION,"scenario":scenario,"statut":status,"score_securite_100":numeric,\n'
        '            "score_sur_couverture_points":points_partiels,\n'
        '            "score_sur_couverture_max":max_partiel,\n'
        '            "score_normalise_indicatif_pct":numeric,',
        "Sortie API sur couverture",
    )
    source = _replace_once(
        source,
        '"Comparer uniquement à scénario, indication et couverture similaires."]',
        '"Comparer uniquement à scénario, indication et couverture similaires.",\n'
        '             "Les points absents du dénominateur ne sont pas réputés sans risque ; une fraction partielle n’est pas une probabilité clinique."]',
        "Précautions d’interprétation",
    )
    compile(source, "<scoring_securite_clinique>", "exec")
    return source + "\n" + ENGINE_MARK + "\n"


def patch_ui(source: str) -> str:
    if UI_MARK in source:
        return source
    source = _replace_once(
        source,
        'function scoreBox(score){\n const numeric=score?.score_securite_100??score?.valeur;',
        'function scoreBox(score){\n const numeric=score?.score_securite_100??score?.valeur;\n'
        ' const favorable=score?.score_sur_couverture_points;\n'
        ' const evaluatedMax=score?.score_sur_couverture_max;\n'
        ' const hasPartial=favorable!=null&&evaluatedMax!=null&&Number(evaluatedMax)>0&&\n'
        '   ["direct_documente","extrapole_analogue"].includes(score?.statut);\n'
        ' const fmt=n=>Number(n).toLocaleString("fr-FR",{maximumFractionDigits:2});\n'
        ' const headline=hasPartial?`${fmt(favorable)} / ${fmt(evaluatedMax)} points évalués`:\n'
        '   (numeric==null?"Indice non déterminable":`${fmt(numeric)} / 100`);',
        "Calcul du titre",
    )
    source = _replace_once(
        source,
        '<div class="text-2xl font-bold">${numeric==null?\'Score global non déterminable\':Number(numeric).toLocaleString(\'fr-FR\',{maximumFractionDigits:1})+\' / 100\'}</div>',
        '<div class="text-2xl font-bold">${headline}</div>\n'
        '  ${hasPartial?`<p class="text-xs text-amber-900">Indice partiel documentaire : '+
        'le dénominateur correspond seulement aux critères évalués. '+
        'Les ${fmt(100-Number(evaluatedMax))} points non documentés ne valent pas zéro et ne sont pas classés comme sûrs. '+
        'Ce résultat n’est pas comparable à une fraction de couverture différente. '
        'Le barème peut retenir des risques de surdosage ou propres à certaines populations : '
        'cette fraction ne décrit pas la sécurité à dose thérapeutique.</p>`:""}',
        "Affichage score sur couverture",
    )
    source = _replace_once(
        source,
        '<h3 class="font-bold">MetaSafe Safety Score · barème clinique universitaire</h3>',
        '<h3 class="font-bold">Indice de sécurité documentaire · barème universitaire</h3>',
        "Titre scientifique",
    )
    # Diagnostic optionnel ajouté dans une précédente mise à jour de l’interface.
    if "function scoreBlockers(score){" in source:
        source = _replace_once(
            source,
            "  ['Couverture totale',coverage,70],\n  ['Couverture clinique',clinical,55]",
            "  ['Couverture clinique',clinical,55]",
            "Retrait de l’ancien seuil dans le diagnostic",
        )
        source = _replace_once(
            source,
            "Pourquoi le score global /100 ne s’affiche pas",
            "Pourquoi aucun indice partiel ne s’affiche",
            "Titre du diagnostic",
        )
        source = _replace_once(
            source,
            "Un score global n’est pas forcé lorsque les preuves ne satisfont pas les règles du barème.",
            "L’indice reste masqué si les preuves cliniques minimales manquent ou si une alerte prioritaire s’applique.",
            "Explication du diagnostic",
        )
    return source + "\n" + UI_MARK + "\n"


def install(root: Path) -> str:
    root = root.resolve()
    patches = {
        root / "scoring_securite_clinique.py": patch_engine,
        root / "public" / "score_clinique_ui.js": patch_ui,
    }
    missing = [str(path) for path in patches if not path.is_file()]
    if missing:
        raise FileNotFoundError("Fichiers introuvables : " + ", ".join(missing))
    before = {path: path.read_text(encoding="utf-8") for path in patches}
    after = {path: patch(before[path]) for path, patch in patches.items()}
    if all(before[path] == after[path] for path in patches):
        return "Indice sur couverture déjà installé : aucune modification."

    if shutil.which("node"):
        with tempfile.TemporaryDirectory() as temp:
            check_file = Path(temp) / "score_clinique_ui.js"
            check_file.write_text(after[root / "public" / "score_clinique_ui.js"], encoding="utf-8")
            check = subprocess.run(["node", "--check", str(check_file)],
                                   capture_output=True, text=True, check=False)
            if check.returncode != 0:
                raise SourceIncompatible("JavaScript invalide : " + check.stderr[:400])

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup = root / ("sauvegarde_avant_score_couverture_" + timestamp)
    for path in patches:
        dest = backup / path.relative_to(root)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)

    changed = []
    try:
        for path, new_source in after.items():
            if new_source != before[path]:
                path.write_text(new_source, encoding="utf-8")
                changed.append(path)
    except OSError:
        for path in changed:
            shutil.copy2(backup / path.relative_to(root), path)
        raise
    return ("Indice sur couverture installé. Sauvegarde : " + backup.name +
            "\nRedémarrer MetaSafe puis actualiser avec Cmd + Maj + R.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    try:
        print(install(args.root))
    except (FileNotFoundError, SourceIncompatible, OSError, SyntaxError) as exc:
        parser.exit(1, "Installation interrompue sans modification : " + str(exc) + "\n")


if __name__ == "__main__":
    main()
