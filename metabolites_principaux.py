"""MetaSafe — sélection courte des métabolites à examiner (prototype académique).

Priorité aux métabolites cliniquement documentés. Si aucune donnée humaine
quantitative n'existe, les résultats des moteurs sont de simples *candidats*
prioritaires, jamais des métabolites majeurs au sens d'une exposition mesurée.

Les prédictions de toxicité ADMET-AI sont séparées des données cliniques.
"""
from __future__ import annotations

import re
from typing import Any
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from rdkit import Chem, rdBase

router = APIRouter(prefix='/api/metabolites-principaux', tags=['Métabolites prioritaires'])
MAX_METABOLITES = 4
MAX_CANDIDATES = 150
TOX_ENDPOINT_PATTERN = re.compile(r'herg|ames|dili|clintox|carcinogen|mutagen|toxicity', re.I)


def canonical(smiles: str) -> str | None:
    if not isinstance(smiles, str) or not 1 <= len(smiles) <= 1500 or any(ord(c) < 32 for c in smiles):
        return None
    try:
        with rdBase.BlockLogs():
            mol = Chem.MolFromSmiles(smiles)
        if mol is None or not 1 <= mol.GetNumHeavyAtoms() <= 180:
            return None
        return Chem.MolToSmiles(mol, canonical=True, isomericSmiles=True)
    except Exception:
        return None


# Référentiel intentionnellement très restreint : n'y ajouter que des couples
# parent → métabolite vérifiés, avec une preuve de pertinence clinique explicite.
# Source FDA de la voie principale (pas de taux de formation quantifié).
CARBAMAZEPINE = 'C1=CC=C2C(=C1)C=CC3=CC=CC=C3N2C(=O)N'
CARBAMAZEPINE_EPOXIDE = 'C1=CC=C2C(=C1)C3C(O3)C4=CC=CC=C4N2C(=O)N'
REGISTRY = {
    canonical(CARBAMAZEPINE): [
        {
            'smiles': CARBAMAZEPINE_EPOXIDE,
            'name': 'Carbamazépine-10,11-époxyde',
            'statut_documentaire': 'métabolite actif documenté, voie importante',
            'importance': 'Métabolite actif; exposition potentiellement augmentée par inhibition de l’époxyde hydrolase (notamment valproate). Contribution possible aux effets indésirables : à examiner.',
            'lien_cible': 'Métabolite actif documenté; aucun ratio de puissance relatif automatiquement déduit.',
            'sources_documentaires': [
                {'nom':'FDA · Carbatrol, rubrique métabolisme et interactions',
                 'url':'https://www.accessdata.fda.gov/drugsatfda_docs/label/2023/020712s038lbl.pdf'},
                {'nom':'PubChem · CID 2555, identité chimique du métabolite',
                 'url':'https://pubchem.ncbi.nlm.nih.gov/compound/2555'},
            ],
            'exposition_humaine_pct': None,
        }
    ]
}


class Input(BaseModel):
    parent_smiles: str = Field(min_length=1, max_length=1500)
    parent_name: str = Field(default='', max_length=180)
    candidats: list[dict[str, Any]] = Field(default_factory=list, max_length=MAX_CANDIDATES)


class ToxicityInput(BaseModel):
    metabolite_smiles: str = Field(min_length=1, max_length=1500)


def _alert_count(smiles: str) -> tuple[int, list[str]]:
    try:
        from alerts import detect
        raw = detect(smiles)
        if not isinstance(raw, list):
            return 0, []
        labels = []
        for item in raw[:10]:
            if isinstance(item, dict):
                label = str(item.get('label') or item.get('key') or 'Motif à examiner')[:100]
                if label not in labels: labels.append(label)
        return len(labels), labels
    except (ImportError, ValueError, RuntimeError, TypeError):
        return 0, []


def prioritiser(parent_smiles: str, candidats: list[dict], max_results: int = MAX_METABOLITES) -> dict:
    parent = canonical(parent_smiles)
    if parent is None:
        raise ValueError('Structure mère invalide.')
    if not isinstance(candidats, list):
        raise ValueError('Liste de candidats attendue.')
    max_results = min(MAX_METABOLITES, max(1, int(max_results)))
    by_structure: dict[str, dict] = {}
    rejected = 0
    for card in candidats[:MAX_CANDIDATES]:
        if not isinstance(card, dict):
            rejected += 1; continue
        key = canonical(card.get('canonical_smiles') or card.get('smiles') or '')
        if key is None or key == parent:
            rejected += 1; continue
        row = by_structure.setdefault(key, {
            'smiles':key, 'nom':'Métabolite prédit', 'sources_modeles':[],
            'details_modeles':[], 'statut_documentaire':None,
            'importance':None, 'sources_documentaires':[],
            'exposition_humaine_pct':None,
        })
        name = str(card.get('name') or card.get('nom') or '')[:110]
        if name and row['nom']=='Métabolite prédit':row['nom']=name
        for source in card.get('sources') or []:
            s = str(source)[:45]
            if s in ('GLORYx','SyGMa') and s not in row['sources_modeles']:
                row['sources_modeles'].append(s)
        for evidence in (card.get('evidence') or [])[:32]:
            if isinstance(evidence, dict):
                # Données spécifiques à chaque modèle ; jamais comparées comme probabilités.
                entry = {k:evidence.get(k) for k in ('source','reaction','score','score_type','enzymes','voie') if k in evidence}
                if entry not in row['details_modeles']:
                    row['details_modeles'].append(entry)
    # Un métabolite DOCUMENTÉ peut être absent des trois prédicteurs : il est
    # tout de même présenté pour ne pas manquer un signal pharmacologique connu.
    for known in REGISTRY.get(parent, []):
        key = canonical(known['smiles'])
        if not key or key == parent:continue
        row = by_structure.setdefault(key, {
            'smiles':key,'nom':known['name'],'sources_modeles':[],
            'details_modeles':[],'statut_documentaire':None,'importance':None,
            'sources_documentaires':[], 'exposition_humaine_pct':None,
        })
        row.update(nom=known['name'],statut_documentaire=known['statut_documentaire'],
                   importance=known['importance'], sources_documentaires=known['sources_documentaires'],
                   exposition_humaine_pct=known.get('exposition_humaine_pct'))
    for row in by_structure.values():
        n, labels = _alert_count(row['smiles'])
        row['alertes_structurales'] = labels
        row['nb_sources'] = len(row['sources_modeles'])
        row['categorie'] = ('documenté_cliniquement' if row['statut_documentaire'] else
                            'candidat_prédit_prioritaire')
        row['explication_priorite'] = ('Pertinence clinique documentée dans une source identifiée.' if row['statut_documentaire'] else
                                      'Priorité exploratoire fondée sur les alertes structurales et la concordance des prédicteurs ; aucune fréquence de formation démontrée.')
        row['_sort'] = (int(bool(row['statut_documentaire'])), int(n>0), row['nb_sources'], n)
    selected = sorted(by_structure.values(), key=lambda x:(tuple(-v for v in x['_sort']), x['smiles']))[:max_results]
    for row in selected:row.pop('_sort',None)
    return {'statut':'ok', 'max_affiches':max_results, 'total_candidats_uniques':len(by_structure),
            'candidats_ecartes':rejected,'principaux':selected,
            'nombre_documentes':sum(x['categorie']=='documenté_cliniquement' for x in selected),
            'note':('Sélection de pertinence clinique et de criblage, PAS classement de la quantité formée. '
                    'Sans exposition humaine mesurée, une prédiction n’est jamais qualifiée de « métabolite majeur ». '
                    'Les alertes structurales ne sont pas des effets toxiques démontrés.')}


@router.post('/prioriser')
def prioriser_api(data: Input):
    try:
        return prioritiser(data.parent_smiles,data.candidats)
    except ValueError as exc:
        raise HTTPException(status_code=422,detail=str(exc)) from exc


@router.post('/toxicite')
def toxicite_api(data: ToxicityInput):
    """Calcul explicite sur UNE structure choisie, jamais toutes les prédictions."""
    smiles = canonical(data.metabolite_smiles)
    if smiles is None:
        raise HTTPException(status_code=422,detail='Métabolite invalide')
    from app import admet_ai
    raw = admet_ai(smiles)
    endpoints = {str(k):v for k,v in (raw or {}).items()
                 if TOX_ENDPOINT_PATTERN.search(str(k)) and isinstance(v,(int,float))}
    return {'statut':'ok' if endpoints else 'indisponible',
            'modele':'ADMET-AI', 'metabolite_smiles':smiles,
            'endpoints_bruts':endpoints,
            'note':('Valeurs brutes de modèles ADMET-AI, à interpréter avec la définition et '
                    'l’orientation de chaque endpoint. Non validées comme risque clinique. '
                    'Aucune concentration, quantité ou probabilité de formation déduite.')}
