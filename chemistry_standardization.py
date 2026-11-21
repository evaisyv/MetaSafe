"""Tautomer-aware comparison without rewriting the submitted structure.

Canonical tautomer is a deterministic identifier, NOT the dominant solution microstate.
Salt, charge, stereochemistry and protonation are NOT collapsed into a claim of equivalence.
"""
from rdkit import Chem
from rdkit.Chem.MolStandardize import rdMolStandardize


def tautomer_identity(smiles: str) -> dict:
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise ValueError('SMILES invalide')
    original = Chem.MolToSmiles(mol, isomericSmiles=True)
    enum = rdMolStandardize.TautomerEnumerator()
    canon = Chem.MolToSmiles(enum.Canonicalize(mol), isomericSmiles=True)
    return {'smiles_original': original, 'tautomere_canonique': canon,
            'representation_modifiee': original != canon,
            'message':'Le tautomère canonique RDKit sert à la comparaison structurale ; il ne représente ni une forme majoritaire à pH physiologique ni une équivalence pharmacologique démontrée.',
            'stereochimie':'SMILES isomérique conservé dans l’entrée initiale ; la standardisation peut modifier les indications stéréochimiques de certaines liaisons.'}


def tautomer_key(smiles: str) -> str:
    return tautomer_identity(smiles)['tautomere_canonique']
