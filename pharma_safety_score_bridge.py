"""Passerelle entre les résultats ChEMBL/DDInter de MetaSafe et le barème V2.

Seules les données positives dont le sens est connu sont mappées automatiquement.
La revue clinique du RCP est saisie et sourcée par un utilisateur; cette saisie
n'est jamais présentée comme automatiquement vérifiée par l'application.
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

from fastapi import HTTPException
from pydantic import BaseModel, Field
from scoring_securite_clinique import evaluer_securite_clinique, PreuveInexploitable


LABELS = {
    'evenements_cliniques': 'Effets indésirables cliniques (35 pts)',
    'contre_indications_precautions': 'Contre-indications / précautions (20 pts)',
    'interactions_cliniques': 'Interactions (20 pts)',
    'risque_cible_classe': 'Risque de la cible / classe (10 pts)',
    'selectivite': 'Sélectivité mesurée (10 pts)',
    'toxicite_predite': 'Toxicité prédite (5 pts)',
}
SEVERITIES = {'leger', 'modere', 'grave', 'potentiellement_fatal'}
FREQUENCIES = {'tres_frequent','frequent','peu_frequent','rare','tres_rare','indeterminee'}
PRECAUTIONS = {'precaution_simple','surveillance_clinique_renforcee','mise_en_garde_grave',
               'contre_indication_population','retrait_pour_securite'}
INTERACTIONS = {'a_prendre_en_compte','precaution_emploi','association_deconseillee','contre_indication'}


def _ddi_evidence(interactions: dict | None, *, scenario: str) -> dict | None:
    """DDInter atteste des paires, pas d'une CI française ni d'une DDI pour un patient."""
    if not isinstance(interactions, dict) or interactions.get('etat') != 'paires_documentees':
        return None
    counts = interactions.get('niveaux') or {}
    grades = [level for level in ('Major', 'Moderate', 'Minor')
              if isinstance(counts.get(level), int) and counts[level] > 0]
    if not grades:
        return None
    return {'source': 'DDInter local — paires recensées, non revue RCP',
            'preuve': 'analogue' if scenario == 'B' else 'directe',
            'referentiel': 'DDInter', 'niveaux': grades}


def _chembl_warning_evidence(warnings: list | None, *, scenario: str) -> dict | None:
    """Ne classer que les types explicites. Ne jamais analyser librement la description."""
    if not isinstance(warnings, list):
        return None
    flags=[]
    for w in warnings:
        if not isinstance(w, dict):
            continue
        typ = re.sub(r'\s+', ' ', str(w.get('type') or '').casefold().strip())
        # Si ChEMBL décrit formellement un retrait pour sécurité ou une boxed warning.
        # Ne pas convertir un simple signal/avis non qualifié en CI.
        if ('withdraw' in typ and 'safety' in typ) or typ in ('safety withdrawal', 'withdrawn for safety'):
            flags.append('retrait_pour_securite')
        elif typ in ('boxed warning', 'black box warning'):
            flags.append('mise_en_garde_grave')
    if not flags:
        return None
    return {'source':'ChEMBL drug_warning — catégorie explicitement annotée',
            'preuve':'analogue' if scenario == 'B' else 'directe',
            'signaux':flags}


def auto_evidence(scenario: str, record: dict | None) -> dict:
    """Ne préremplit jamais les effets indésirables cliniques à partir des alertes."""
    if not isinstance(record, dict):
        return {}
    result={}
    ddi = _ddi_evidence(record.get('interactions'),scenario=scenario)
    warning = _chembl_warning_evidence(record.get('alertes'),scenario=scenario)
    if ddi: result['interactions_cliniques']=ddi
    if warning: result['contre_indications_precautions']=warning
    return result


def _null_score(scenario='A'):
    try:
        return evaluer_securite_clinique(scenario, {})
    except PreuveInexploitable:
        return evaluer_securite_clinique('A', {})


def summarize_auto(comparison: list[dict], scenario: str) -> dict:
    """Renvoyé à l'écran sans inventer d'EI/absence de risque.

    Scenario B : la similarité ne figure pas dans l'argument de l'ancien stub ;
    on ne crée donc pas de score B en devinant sa valeur.
    """
    if scenario not in ('A','B','C'):
        return {'valeur': None, 'statut':'indisponible', 'couverture_pct':0,
                'composantes': [], 'message':'Recherche incomplète, impossible de calculer un indice.'}
    record = next((x for x in comparison if isinstance(x,dict)), None)
    e=auto_evidence(scenario,record)
    if scenario == 'B':
        # B requiert un analogue ChEMBL identifié et sa similarité réelle.
        return {'valeur':None,'statut':'revue_requise','couverture_pct':
                sum({'interactions_cliniques':20,'contre_indications_precautions':20}.get(k,0) for k in e),
                'composantes':[], 'message': 'Analogie ≥70 % : revue clinique sourcée nécessaire pour le score.'}
    result=evaluer_securite_clinique(scenario,e)
    return public_score(result)


def public_score(r: dict) -> dict:
    """Conserver l'API de score V2 et une compatibilité avec l'ancien affichage."""
    rows=[]
    for c in r['composantes']:
        rows.append({**c,'libelle':LABELS.get(c['critere'],c['critere'])})
    return {
        **r,
        'composantes':rows,
        'valeur':r['score_securite_100'],
        'sur':100,
        'message': ('Indice académique calculé sur des critères documentés et/ou déclarés, non validé cliniquement.'
                    if r['score_securite_100'] is not None
                    else 'Données cliniques insuffisantes pour un score global ; compléter et sourcer la revue RCP ci-dessous.'),
        'note_ddinter':'Une paire DDInter recensée ne constitue pas une interaction chez un patient particulier.',
    }


class ReviewInput(BaseModel):
    scenario: str = Field(max_length=12)
    reference_name: str = Field(default='',max_length=160)
    reference_id: str = Field(default='',max_length=50)
    similarity_pct: float | None = Field(default=None,ge=0,le=100)
    source_url: str = Field(default='',max_length=450)
    evenement_terme: str = Field(default='',max_length=180)
    evenement_gravite: str = Field(default='',max_length=40)
    evenement_frequence: str = Field(default='',max_length=40)
    precaution: str = Field(default='',max_length=65)
    interaction_rcp: str = Field(default='',max_length=55)


def _review_source(url: str) -> str:
    if not url:
        return ''
    p=urlparse(url)
    if p.scheme != 'https' or not p.hostname or p.username or p.password:
        raise HTTPException(422,'URL de source : lien HTTPS public requis')
    return f'Source RCP déclarée par utilisateur (NON vérifiée automatiquement) : {url}'


def reviewed_score(data: ReviewInput, ddi_lookup=None) -> dict:
    if data.scenario not in ('A','B','C'):
        raise HTTPException(422,'Scénario invalide')
    if data.scenario == 'C':
        r=evaluer_securite_clinique('C',{})
        return public_score(r)
    if data.scenario=='B' and (not data.reference_id or data.similarity_pct is None or data.similarity_pct < 70):
        raise HTTPException(422,'Analogue documenté et similarité ≥70 % requis pour B')
    has_manual=any((data.evenement_terme,data.evenement_gravite,data.evenement_frequence,
                    data.precaution,data.interaction_rcp))
    source=_review_source(data.source_url)
    if has_manual and not source:
        raise HTTPException(422,'Ajoute le lien HTTPS du RCP utilisé pour les données cliniques')
    e={}
    proof='analogue' if data.scenario=='B' else 'directe'
    if data.evenement_terme or data.evenement_gravite or data.evenement_frequence:
        if not (data.evenement_terme and data.evenement_gravite in SEVERITIES and data.evenement_frequence in FREQUENCIES):
            raise HTTPException(422,'Préciser le nom, la gravité et la fréquence de l’effet indésirable')
        e['evenements_cliniques']={'source':source,'preuve':proof,
            'evenements':[{'terme':data.evenement_terme,'gravite':data.evenement_gravite,
                           'frequence':data.evenement_frequence}]}
    if data.precaution:
        if data.precaution not in PRECAUTIONS:
            raise HTTPException(422,'Catégorie de précaution inconnue')
        e['contre_indications_precautions']={'source':source,'preuve':proof,'signaux':[data.precaution]}
    if data.interaction_rcp:
        if data.interaction_rcp not in INTERACTIONS:
            raise HTTPException(422,'Catégorie d’interaction inconnue')
        e['interactions_cliniques']={'source':source,'preuve':proof,'referentiel':'RCP',
                                    'niveaux':[data.interaction_rcp]}
    if 'interactions_cliniques' not in e and ddi_lookup is not None and data.reference_name:
        d = ddi_lookup(data.reference_name)
        ddi = _ddi_evidence(d,scenario=data.scenario)
        if ddi:e['interactions_cliniques']=ddi
    try:
        r=evaluer_securite_clinique(data.scenario,e,
            similarite_analogue=(data.similarity_pct/100 if data.scenario=='B' else None),
            identifiant_analogue=(data.reference_id if data.scenario=='B' else None))
    except PreuveInexploitable as exc:
        raise HTTPException(422,str(exc)) from exc
    out=public_score(r)
    out['revue_utilisateur_non_verifiee']=bool(has_manual)
    out['reference_score']=data.reference_name or data.reference_id
    out['perimetre']='Score de la molécule exacte' if data.scenario=='A' else 'Score EXTRAPOLÉ depuis l’analogue, non validé pour la molécule étudiée'
    out['note_metabolites']='Métabolites non inclus faute de données quantitatives cliniques sourcées, même si un métabolite a des signaux ADMET.'
    return out


def attach(router, ddi_lookup):
    from fastapi import HTTPException
    @router.post('/evaluer-score-clinique')
    def score_clinique_api(data:ReviewInput):
        return reviewed_score(data,ddi_lookup=ddi_lookup)
