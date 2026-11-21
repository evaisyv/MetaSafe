"""MetaSafe V3.1 : indice de *signaux* ADMET-AI, pour le criblage de structures.

Ce module volontairement léger est indépendant du RCP, de ChEMBL et d'une DCI.
Les valeurs de classification ADMET-AI sont des sorties de tâches différentes,
non des probabilités de toxicité humaine. Leur combinaison est une convention
du projet pour le TRI exploratoire et non un score de sécurité clinique.

Le moteur de preuves qualifiées V3.1 séparé pourra être connecté après
validation d'une méthode d'applicabilité et de conversion par endpoint.
"""
from __future__ import annotations

from collections.abc import Mapping
from math import isfinite

VERSION = 'metasafe-indice-signaux-v3.1.0'

# Poids internes PROVISOIRES de criblage. Pas des poids cliniques/réglementaires.
# Endpoints CLASSIFICATION uniquement, dans le sens "classe positive adverse".
ENDPOINTS = {
    'DILI': ('Signal hépatique DILI', 25),
    'hERG': ('Blocage du canal hERG', 25),
    'AMES': ('Mutagénicité bactérienne AMES', 20),
    'ClinTox': ('Signal du classifieur ClinTox', 20),
    'Carcinogens_Lagunin': ('Signal cancérogénicité (jeu Lagunin)', 10),
}

# Seuil de *mise en avant* des sorties élevées du modèle ; ce seuil ne valide
# pas l'existence d'un effet toxique, l'exposition humaine ni la calibration.
SEUIL_SIGNAL_ELEVE = 0.70


def _candidats_metaboliques_vigilance(candidats) -> list[dict]:
    """À titre d'orientation uniquement, jamais d'imputation de dose ou toxicité."""
    if not isinstance(candidats, list):
        return []
    alerts = []
    vus = set()
    for item in candidats[:60]:
        if not isinstance(item, Mapping):
            continue
        smiles = str(item.get('smiles') or '')
        if not smiles or smiles in vus:
            continue
        vus.add(smiles)
        findings = item.get('alertes_structurales') or []
        if not isinstance(findings, list):
            continue
        qualifiees = [f for f in findings if isinstance(f, Mapping) and
                     type(f.get('severity')) is int and 1 <= f['severity'] <= 3]
        if not qualifiees:
            continue
        prominent = max(qualifiees, key=lambda f: f['severity'])
        alerts.append({'nom': str(item.get('nom') or 'Candidat')[:90],
                       'motif': str(prominent.get('label') or 'Motif structural')[:160],
                       'severite_regle': prominent['severity'],
                       'preuve': 'alerte_de_structure_sur_metabolite_non_confirme'})
    alerts.sort(key=lambda x: -x['severite_regle'])
    return alerts[:3]


def evaluer_signaux_admet(admet_endpoints: Mapping | None, metabolites=None) -> dict:
    """Crible les prédictions présentes ; ne requiert ni RCP ni statut AMM.

    Aucun seuil arbitraire de couverture n'interdit le calcul ; une couverture
    minime est signalée comme telle, et deux profils de couverture différente
    ne sont pas directement comparables.
    """
    donnees = admet_endpoints if isinstance(admet_endpoints, Mapping) else {}
    lignes = []
    total_pondere = 0.0
    couverture = 0
    signalements = []
    for endpoint, (libelle, poids) in ENDPOINTS.items():
        brute = donnees.get(endpoint)
        valide = type(brute) in (int, float) and isfinite(brute) and 0 <= brute <= 1
        if not valide:
            lignes.append({'endpoint': endpoint, 'libelle': libelle, 'poids': poids,
                           'etat': 'inexploitable' if brute is not None else 'absent',
                           'sortie_modele': None})
            continue
        score = float(brute)
        couverture += poids
        total_pondere += poids * score
        lignes.append({'endpoint': endpoint, 'libelle': libelle, 'poids': poids,
                       'etat': 'predit', 'sortie_modele': round(score, 4)})
        if score >= SEUIL_SIGNAL_ELEVE:
            signalements.append({'endpoint': endpoint,
                                 'message': f'{libelle} : sortie du modèle élevée',
                                 'valeur': round(score, 4),
                                 'preuve': 'prediction_in_silico_non_validee_cliniquement'})
    vigilance = round(100 * total_pondere / couverture, 1) if couverture else None
    favorabilite = round(100 - vigilance, 1) if vigilance is not None else None
    manquants = [r['endpoint'] for r in lignes if r['etat'] != 'predit']
    return {
        'version': VERSION,
        'statut': 'criblage_in_silico_non_calibre' if couverture else 'donnees_absentes',
        'indice_favorabilite_in_silico_100': favorabilite,
        'indice_vigilance_signaux_100': vigilance,
        'couverture_ponderee_sur_100': couverture,
        'endpoints_disponibles': len(ENDPOINTS) - len(manquants),
        'endpoints_possibles': len(ENDPOINTS),
        'endpoints_manquants': manquants,
        'details': lignes,
        'signaux_modeles_eleves': signalements,
        'candidats_metaboliques_avec_motif': _candidats_metaboliques_vigilance(metabolites),
        'rcp_requis': False,
        'bonus_rcp_sur_indice': 0,
        'niveau_preuve': 'modelisation_uniquement',
        'domaine_applicabilite': 'non_verifie_pour_cette_structure',
        'source': 'ADMET-AI — classifications AMES, DILI, hERG, ClinTox, Carcinogens_Lagunin',
        'methodologie': 'Moyenne pondérée de sorties positives ADMET-AI sur tâches disponibles. '
                         'Indice de favorabilité = 100 - indice de signaux. Poids hypothétiques '
                         'du projet : DILI 25, hERG 25, AMES 20, ClinTox 20, carcinogénicité 10.',
        'limites': [
            'Indice de tri de signaux de modèles, NON un score clinique de sécurité, '
            'ni une probabilité d absence de toxicité, ni un risque de surdosage.',
            'Domaine d applicabilité des modèles pour cette structure non vérifié ; '
            'les scores de tâches hétérogènes ne sont pas calibrés sur une même échelle clinique.',
            'Les composantes manquantes sont exclues ; une couverture faible ou différente '
            'interdit une comparaison directe des scores.',
            'Métabolites, doses, exposition, populations, alertes réglementaires et '
            'preuve clinique ne sont pas inclus dans cet indice numérique.',
            'Une sortie faible ne démontre pas l absence de toxicité ; les signalements '
            'élevés ne démontrent pas non plus la toxicité humaine.',
        ],
    }


def comparaison_admissible(a: Mapping, b: Mapping) -> tuple[bool, str]:
    """Interdit la comparaison de résultats calculés sur des tâches distinctes."""
    if a.get('version') != VERSION or b.get('version') != VERSION:
        return False, 'Versions de méthode différentes.'
    if a.get('indice_favorabilite_in_silico_100') is None or b.get('indice_favorabilite_in_silico_100') is None:
        return False, 'Aucun indice pour une des molécules.'
    ea = {r['endpoint'] for r in a.get('details', []) if r.get('etat') == 'predit'}
    eb = {r['endpoint'] for r in b.get('details', []) if r.get('etat') == 'predit'}
    if ea != eb:
        return False, 'Couvertures différentes : ensembles de tâches ADMET-AI différents.'
    return True, ('Comparaison DES SORTIES de modèles possible sous réserve de domaine '
                  'd application et validation externe ; pas une comparaison de sécurité clinique.')
