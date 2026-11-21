"""Fusion structurale locale de GLORYx et SyGMa.

Modèle exploratoire : une convergence structurale n'est PAS une validation biologique.
RDKit garde les isomères stéréochimiques distincts ; pas de standardisation
agressive (sels, tautomères, neutralisations) pouvant fusionner à tort.
Aucun calcul de score combiné ou de probabilité de formation.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from rdkit import Chem, rdBase
from rdkit.Chem import rdMolDescriptors

router = APIRouter(prefix='/api/fusion-v3', tags=['Fusion des métabolites — 2 sources'])
SOURCES = ('GLORYx', 'SyGMa')


class FusionRequest(BaseModel):
    parent_smiles: str = Field(min_length=1, max_length=1500)
    gloryx: list[dict[str, Any]] = Field(default_factory=list, max_length=150)
    sygma: list[dict[str, Any]] = Field(default_factory=list, max_length=150)


def chemistry(smiles: str) -> tuple[str, str] | None:
    if not isinstance(smiles, str) or not 1 <= len(smiles) <= 1500:
        return None
    try:
        with rdBase.BlockLogs():
            mol = Chem.MolFromSmiles(smiles)
        if mol is None:
            return None
        return (Chem.MolToSmiles(mol, canonical=True, isomericSmiles=True),
                rdMolDescriptors.CalcMolFormula(mol))
    except Exception:
        return None


def brief(value: Any, size: int = 250) -> str:
    return str(value or '').strip()[:size]


def score_from(row: dict[str, Any], src: str) -> float | None:
    key = 'score_regles' if src == 'SyGMa' else ('score' if src == 'GLORYx' else None)
    if key is None or row.get(key) is None:
        return None
    try:
        value = float(row[key])
        return value if 0 <= value <= 1 else None
    except (ValueError, TypeError):
        return None


def evidences(row: dict[str, Any], src: str) -> list[dict[str, Any]]:
    if src == 'GLORYx':
        return [{'source':src, 'reaction':brief(row.get('reaction') or row.get('reaction_type') or 'Non précisée'),
                 'score':score_from(row,src), 'score_type':'Score de priorité GLORYx',
                 'enzymes':'', 'voie':brief(row.get('rank'), 30) if row.get('rank') is not None else ''}]
    return [{'source':src, 'reaction':brief(row.get('voie') or 'Transformation non précisée', 700),
             'score':score_from(row,src), 'score_type':'Score empirique des règles SyGMa',
             'enzymes':'', 'voie':'Phase I puis phase II (scénario SyGMa)'}]


def fuse_models(parent_smiles: str, gloryx: list, sygma: list) -> dict:
    parent = chemistry(parent_smiles)
    if not parent:
        raise ValueError('SMILES parental non valide ; aucune fusion réalisée.')
    all_groups = (('GLORYx',gloryx),('SyGMa',sygma))
    by_smiles: dict[str, dict] = {}
    rejects = Counter()
    input_counts = {}
    for src, items in all_groups:
        input_counts[src] = len(items)
        for row in items:
            if not isinstance(row, dict):
                rejects['ligne_invalide'] += 1
                continue
            candidate = chemistry(str(row.get('smiles') or row.get('metabolite_smiles') or ''))
            if candidate is None:
                rejects['structure_invalide_ou_absente'] += 1
                continue
            key, formula = candidate
            if key == parent[0]:
                rejects['molecule_parent'] += 1
                continue
            item = by_smiles.setdefault(key, {'canonical_smiles':key,'formula':formula,
                          'name':'Métabolite prédit','sources':[], 'evidence':[], 'differences':[]})
            if src not in item['sources']:
                item['sources'].append(src)
            name = brief(row.get('nom') or row.get('name'), 100)
            if name and item['name'] == 'Métabolite prédit':
                item['name'] = name
            for evidence in evidences(row, src):
                fingerprint = (evidence['source'],evidence['reaction'], evidence['score'],evidence['enzymes'],evidence['voie'])
                if not any((e['source'],e['reaction'],e['score'],e['enzymes'],e['voie']) == fingerprint for e in item['evidence']):
                    item['evidence'].append(evidence)
    cards = list(by_smiles.values())
    for card in cards:
        card['sources'] = [src for src in SOURCES if src in card['sources']]
        if len(card['sources']) > 1:
            card['differences'].append('Structure proposée par plusieurs modèles indépendants sur le plan logiciel, non preuve de formation biologique.')
    cards.sort(key=lambda c:(-len(c['sources']), c['canonical_smiles']))
    return {'version':'3.0','count':len(cards), 'cards':cards,
            'input_counts':input_counts, 'rejets':dict(rejects),
            'plusieurs_modeles':sum(len(c['sources'])>=2 for c in cards),
            'note':('Déduplication par SMILES canonique RDKit avec stéréochimie. '
                    'Les sels, protonations et tautomères distincts ne sont pas fusionnés. '
                    'Les scores sont propres à chaque modèle ; aucun score global ni probabilité in vivo.'),
            'statut':'exploratoire_non_clinique'}


@router.post('/metabolites')
def fusion_metabolites(body: FusionRequest):
    try:
        return fuse_models(body.parent_smiles, body.gloryx, body.sygma)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
