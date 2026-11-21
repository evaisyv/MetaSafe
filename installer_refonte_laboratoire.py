#!/usr/bin/env python3
"""Refonte visuelle additive de MetaSafe, sans changement du moteur clinique."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shutil
import tempfile
from datetime import datetime

ROOT = Path(__file__).resolve().parent
MARKER = "<!-- metasafe-laboratoire-v1 -->"
CSS_NAME = "metasafe_laboratoire.css"

SUMMARY_JS = r"""
 const fusionResearchSummary=[
   '<section id="fusion-summary" aria-label="Synthèse de l’analyse">',
   '<div class="metasafe-summary-head"><div><div class="metasafe-summary-label">Vue générale</div>',
   '<h2>Synthèse des données disponibles</h2></div>',
   '<span class="metasafe-summary-label">Analyse exploratoire</span></div>',
   '<div class="metasafe-summary-grid">',
   '<div class="metasafe-summary-metric"><strong class="metasafe-summary-value">'+String((d.alertes||[]).length)+'</strong><div class="metasafe-summary-caption">Alertes documentaires retournées</div></div>',
   '<div class="metasafe-summary-metric"><strong class="metasafe-summary-value">'+String((d.toxicite||[]).length)+'</strong><div class="metasafe-summary-caption">Sorties de toxicité prédites</div></div>',
   '<div class="metasafe-summary-metric"><strong class="metasafe-summary-value">'+String((d.metabolites||[]).length)+'</strong><div class="metasafe-summary-caption">Produits candidats RDKit (non confirmés)</div></div>',
   '<div class="metasafe-summary-metric"><strong class="metasafe-summary-value">'+String((d.interactions_importantes_documentees||[]).length)+'</strong><div class="metasafe-summary-caption">Interactions documentées retournées</div></div>',
   '</div>',
   '<div class="metasafe-summary-concerns"><h3>Premiers points de vigilance documentaires</h3>',
   (d.alertes||[]).length
     ?'<ul>'+(d.alertes||[]).slice(0,3).map(a=>'<li><span>'+escapeHtml(a.titre||'Alerte documentaire')+'</span><small>'+escapeHtml(a.source||'Source non précisée')+'</small></li>').join('')+'</ul>'
     :'<p>Aucune alerte documentaire retournée dans ce rapport. Les sources peuvent être incomplètes ou indisponibles : aucune absence de risque ne peut être conclue.</p>',
   '</div>',
   '<p class="metasafe-summary-foot">Ces nombres décrivent la couverture des résultats reçus, et non le risque clinique. Zéro résultat ne signifie jamais « sans danger ». Le score de sécurité, s’il est disponible, relève de son module et de ses preuves.</p>',
   '<div class="metasafe-summary-actions">',
   '<button type="button" data-metasafe-summary-tab="toxicite">Consulter les données de toxicité</button>',
   '<button type="button" data-metasafe-summary-tab="metabolisme">Examiner les métabolites</button>',
   '<button type="button" data-metasafe-summary-tab="profils">Lire les données cliniques</button>',
   '</div></section>'
 ].join('');
"""

SUMMARY_EVENTS = r"""
 document.querySelectorAll('[data-metasafe-summary-tab]').forEach(button=>{
  button.addEventListener('click',()=>{
   const key=button.dataset.metasafeSummaryTab;
   const tab=document.getElementById('fusion-tab-'+key);
   if(!tab)return;
   fusionSelectTab(key);
   tab.focus({preventScroll:true});
   tab.scrollIntoView({behavior:'smooth',block:'start'});
  });
 });
"""


class IncompatibleVersion(RuntimeError):
    """La version de l'interface ne correspond pas aux points de raccordement."""


def _replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise IncompatibleVersion(
            f"{label} : {count} correspondance(s), une attendue. "
            "Aucun fichier n'a ete modifie."
        )
    return source.replace(old, new, 1)


def transform(html: str) -> str:
    """Renvoie la nouvelle interface. Le changement est tout-ou-rien."""
    if MARKER in html:
        return html

    if "<html" not in html or "</head>" not in html:
        raise IncompatibleVersion("Fichier index.html non reconnu.")
    if "function fusionSelectTab(key)" not in html:
        raise IncompatibleVersion("Navigation par onglets non reconnue.")
    if "const alertCard=card(" not in html:
        raise IncompatibleVersion("Impossible d'identifier les alertes cliniques.")

    # D'abord conserver les alertes de l'ancien onglet dans Toxicite.
    html = _replace_once(
        html,
        "pane('toxicite',fusionRegulatorySafetyCard()+",
        "pane('toxicite',fusionRegulatorySafetyCard()+alertCard+",
        "Raccordement des alertes a Toxicite",
    )

    # Retirer uniquement la rubrique PV, sans toucher aux fonctions RCP.
    nav_pattern = r",\s*\['pv'\s*,\s*'Pharmacovigilance'\s*,\s*'Pharmacovigilance'\]"
    html, nav_count = re.subn(nav_pattern, "", html, count=1)
    if nav_count != 1:
        raise IncompatibleVersion("Onglet Pharmacovigilance non trouve.")

    pv_pattern = r"(?m)^[ \t]*pane\('pv',.*\),[ \t]*\n"
    html, pane_count = re.subn(pv_pattern, "", html, count=1)
    if pane_count != 1:
        raise IncompatibleVersion("Panneau Pharmacovigilance non trouve.")

    # Synthese basee seulement sur les tableaux effectivement fournis par l'API.
    html = _replace_once(
        html,
        " const tabNav=",
        SUMMARY_JS + " const tabNav=",
        "Point d'insertion de la synthese",
    )
    html = _replace_once(
        html,
        "$('#out').innerHTML=[drugID,intro,dpNote,tabNav,",
        "$('#out').innerHTML=[drugID,fusionResearchSummary,dpNote,tabNav,",
        "Insertion de la synthese dans le rapport",
    )
    html = _replace_once(
        html,
        " document.querySelectorAll('[data-fusion-tab]').forEach(b=>b.addEventListener('click',()=>fusionSelectTab(b.dataset.fusionTab)));",
        " document.querySelectorAll('[data-fusion-tab]').forEach(b=>b.addEventListener('click',()=>fusionSelectTab(b.dataset.fusionTab)));\n"
        + SUMMARY_EVENTS,
        "Navigation de la synthese",
    )

    # Identite scientifique independante de tout nom de marque commerciale.
    html = re.sub(
        r"<title>MetaSafe\s*×\s*VIDAL[^<]*</title>",
        "<title>MetaSafe — Évaluation pharmacologique intégrée</title>",
        html,
        count=1,
    )
    html = re.sub(
        r'<h1 class="text-2xl md:text-3xl font-bold">MetaSafe .*?</h1>',
        '<h1 class="text-2xl md:text-3xl font-bold">MetaSafe'
        '<span class="metasafe-subbrand">Évaluation pharmacologique intégrée</span>'
        '<span class="metasafe-version">Prototype universitaire</span></h1>',
        html,
        count=1,
        flags=re.S,
    )
    html = html.replace(
        '<header class="bg-gradient-to-br from-teal-800 to-sky-800 text-white">',
        '<header class="metasafe-lab-header">',
        1,
    )
    html = re.sub(
        r'<div class="h-11 w-11 bg-white/15 rounded-xl grid place-content-center text-2xl">[^<]*</div>',
        '<div class="metasafe-mark">MS</div>',
        html,
        count=1,
    )
    html = re.sub(
        r'<p class="text-sm text-sky-100">Parcours ADME[^<]*</p>',
        '<p class="text-sm metasafe-header-description">ADMET · Métabolisme · '
        'Interactions médicamenteuses · Sécurité clinique et comparée</p>',
        html,
        count=1,
    )
    html = html.replace(
        '<div class="text-xs mt-3 flex flex-wrap gap-x-4 gap-y-2 text-sky-100">Exemples :',
        '<div class="metasafe-examples text-xs mt-3 flex flex-wrap gap-x-4 gap-y-2">Exemples :',
        1,
    )
    html = re.sub(
        r'Parcours ADME issu de l’interface VIDAL, avec les outils avancés MetaSafe conservés\.',
        'Les données documentaires et les prédictions de modèles sont présentées séparément.',
        html,
        count=1,
    )
    html = html.replace(
        "Outil de recherche pédagogique indépendant · aucune affiliation au VIDAL officiel",
        "Projet universitaire indépendant · évaluation pharmacologique exploratoire",
        1,
    )

    # Les limites ne disparaissent pas : elles restent accessibles sous un
    # volet de methode, avec la mention non clinique toujours visible.
    note_regex = (
        r'(?s)<div class="bg-amber-50 border border-amber-300 '
        r'rounded-xl p-4 text-sm text-amber-950">\s*'
        r'(?P<note><strong>Prototype de recherche, non clinique\.</strong>.*?)'
        r'\s*</div>'
    )
    def fold_note(match: re.Match[str]) -> str:
        return (
            '<details class="metasafe-method-note">'
            '<summary>Prototype de recherche — méthode et limites (non clinique)</summary>'
            '<div>' + match.group('note').strip() + '</div></details>'
        )
    html = re.sub(note_regex, fold_note, html, count=1)

    html = html.replace(
        "</head>",
        MARKER + '\n<link rel="stylesheet" href="/' + CSS_NAME + '?v=1">\n</head>',
        1,
    )
    return html


def install(root: Path) -> str:
    index = root / "public" / "index.html"
    src_css = ROOT / CSS_NAME
    target_css = root / "public" / CSS_NAME
    if not index.is_file():
        raise FileNotFoundError(f"Interface introuvable : {index}")
    if not src_css.is_file():
        raise FileNotFoundError(f"Feuille de style absente : {src_css}")

    original = index.read_text(encoding="utf-8")
    updated = transform(original)  # Aucune mutation avant validation complete.
    if updated == original:
        if not target_css.is_file() or target_css.read_bytes() != src_css.read_bytes():
            shutil.copy2(src_css, target_css)
        return "Deja installe. Aucun doublon ajoute."

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup_dir = root / ("sauvegarde_avant_refonte_laboratoire_" + stamp)
    backup_dir.mkdir(parents=True, exist_ok=False)
    (backup_dir / "public").mkdir()
    shutil.copy2(index, backup_dir / "public" / "index.html")
    if target_css.exists():
        shutil.copy2(target_css, backup_dir / "public" / CSS_NAME)

    handle, tmp_name = tempfile.mkstemp(
        prefix=".index_refonte_", suffix=".html", dir=index.parent
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(updated)
            out.flush()
            os.fsync(out.fileno())
        shutil.copy2(src_css, target_css)
        os.replace(tmp_name, index)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
    return (
        "Refonte installee.\n"
        f"Interface : {index}\n"
        f"Sauvegarde : {backup_dir}\n"
        "Redemarrer MetaSafe si besoin, puis actualiser le navigateur."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=ROOT,
        help="Dossier de MetaSafe (par defaut : dossier de cet installateur)",
    )
    args = parser.parse_args()
    try:
        print(install(args.root.resolve()))
    except (IncompatibleVersion, FileNotFoundError, OSError) as error:
        parser.exit(1, f"Installation interrompue : {error}\n")


if __name__ == "__main__":
    main()
