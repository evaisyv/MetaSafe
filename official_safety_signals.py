"""Courte liste de signaux réglementaires vérifiés et attribués, utilisable hors réseau.

Ce module n'est PAS un moteur exhaustif de pharmacovigilance. Chaque fiche doit
être créée/revue à partir d'un avis officiel daté. La sélection par nom est
conservatrice; la forme et l'indication sont indiquées dans la fiche.
"""
from __future__ import annotations
import re
import unicodedata


def _normalize(value: str) -> str:
    value = unicodedata.normalize('NFKD', str(value or '').casefold())
    value = ''.join(c for c in value if not unicodedata.combining(c))
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9]+', ' ', value)).strip()

# Chaque signal conserve un lien officiel vérifiable et le périmètre de l'avis.
_VERIFIED_SIGNALS = {
    'finasteride': [{
        'id': 'ema-prac-2025-finasteride-ideation-suicidaire',
        'titre': 'Idées suicidaires et troubles de l’humeur — effet indésirable confirmé',
        'niveau': 'vigilance_majeure',
        'categorie': 'effet_indesirable_grave_documente',
        'perimetre': 'Comprimés de finastéride 1 mg et 5 mg (voie orale). Ne pas extrapoler aux sprays cutanés.',
        'detail': ('L’EMA a confirmé en 2025 les idées suicidaires comme effet indésirable des comprimés '
                   'de finastéride 1 et 5 mg. Fréquence indéterminée ; la plupart des signalements '
                   'concernaient le 1 mg utilisé contre l’alopécie. Ce risque n’est pas, à lui seul, '
                   'une contre-indication formelle.'),
        'conduite': ('En cas de changements d’humeur : demander rapidement un avis médical. '
                    'Pour le finastéride oral 1 mg, arrêter le traitement et consulter ; '
                    'pour le 5 mg, consulter rapidement pour décider de la conduite à tenir.'),
        'sources': [
            {'nom': 'EMA · mesures sur les pensées suicidaires (2025)',
             'date': '2025-05-08',
             'url': 'https://www.ema.europa.eu/en/news/measures-minimise-risk-suicidal-thoughts-finasteride-dutasteride-medicines'},
            {'nom': 'ANSM · dossier Finastéride 1 mg',
             'date': '2023-01-20',
             'url': 'https://ansm.sante.fr/dossiers-thematiques/finasteride-1-mg-et-chute-de-cheveux'},
        ],
    }]
}


def find_official_signals(drug_name: str) -> list[dict]:
    """Retourne les signaux correspondants. Ne prétend jamais à une couverture complète."""
    name = _normalize(drug_name)
    terms = set(name.split())
    # Marques de finastéride oral dont l'identité est documentée, sans extrapoler
    # à toutes les spécialités qui auraient une sous-chaîne semblable.
    known = bool(terms & {'finasteride', 'propecia', 'proscar'})
    if not known:
        return []
    # Pas d'attribution du signal oral à une forme topique explicitement recherchée.
    if terms & {'spray', 'topique', 'cutane', 'cutanee', 'solution', 'pulverisation'}:
        return []
    return [{**item, 'substance': 'finastéride', 'statut': 'avis officiel daté'}
            for item in _VERIFIED_SIGNALS['finasteride']]
