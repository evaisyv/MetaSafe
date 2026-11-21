"""Conservative, explainable candidate generation. NOT validated metabolism prediction."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from functools import lru_cache
from rdkit import Chem
from rdkit.Chem import AllChem, Descriptors, rdMolDescriptors, Draw
from rdkit import RDLogger

RDLogger.DisableLog('rdApp.warning')

@dataclass(frozen=True)
class Rule:
    key: str
    label: str
    phase: str
    family: str
    smarts: str
    caveat: str

# Small transparent subset of *hypothetical* biotransformations, not GLORYx/FAME 3 code.
# NAPQI is only accessible as an EXPLICIT reference_example=True demo, never generated in a normal report.
RULES = (
    Rule('o_dealkylation', 'O-désalkylation aromatique', 'I', 'Oxydation (CYP possible)',
         '[c:1][O:2][C;H2,H3:3]>>[c:1][O:2]',
         'Règle de faisabilité structurale ; ni isoenzyme ni rendement déterminés.'),
    Rule('o_deacylation', 'Hydrolyse d’ester arylé', 'I', 'Hydrolase/estérase possible',
         '[c:1][O:2][C:3](=[O:4])[#6:5]>>[c:1][O:2]',
         'Hydrolyse possible ; seule la partie phénolique est rapportée, co-produit non énuméré.'),
    Rule('n_demethylation', 'N-déméthylation d’amine tertiaire', 'I', 'Oxydation (CYP possible)',
         '[N;H0;X3;+0;!$(N-C=O);!$(N-C=N):1][CH3:2]>>[N:1]',
         'N-déméthylation possible, pas de prédiction d’isoenzyme.'),
    Rule('aliphatic_hydroxylation', 'Hydroxylation aliphatique', 'I', 'Oxydation (CYP possible)',
         '[C;H1,H2,H3;X4;!$([C]-[O,N,S,F,Cl,Br,I]);!$([C]-[C](=O)):1]>>[C:1]O',
         'Multiples régioisomères possibles ; aucun classement de site.'),
    Rule('aromatic_hydroxylation', 'Hydroxylation aromatique', 'I', 'Oxydation (CYP possible)',
         '[cH:1]>>[c:1]O',
         'Régiosélectivité non déterminée ; transformations aromatiques simplifiées.'),
    Rule('s_oxidation', 'S-oxydation du sulfure', 'I', 'Oxydation',
         '[S;X2;!$(S=O):1]>>[S:1]=O',
         'La stéréochimie au soufre et les étapes ultérieures ne sont pas prédites.'),
    Rule('n_oxide', 'N-oxyde d’amine tertiaire', 'I', 'Oxydation',
         '[N;H0;X3;+0;!$(N-C=O);!$(N-C=N):1]>>[N+:1][O-]',
         'Produit possible uniquement ; fréquence de formation inconnue.'),
    Rule('sulfation', 'Sulfoconjugaison d’un hydroxyle', 'II', 'SULT (hypothèse)',
         '[O;H1;!$(O-C=O):1]>>[O:1]S(=O)(=O)O',
         'Représentation protonée simplifiée ; substrat réel SULT non confirmé.'),
    Rule('glucuronidation', 'O-glucuronidation (connectivité)', 'II', 'UGT (hypothèse)',
         '[O;H1;!$(O-C=O):1]>>[O:1]C1OC(C(=O)O)C(O)C(O)C1O',
         'Stéréochimie du glucuronide non encodée : ce n’est pas une structure définitive.'),
    Rule('n_acetylation', 'N-acétylation d’arylamine primaire', 'II', 'NAT (hypothèse)',
         '[N;H2;$(N-c):1]>>[N:1]C(C)=O',
         'La compatibilité enzymatique, le rendement et le devenir ne sont pas connus.'),
)

SITE_MAP_NUMBER={'o_dealkylation':2,'o_deacylation':2}

EXAMPLE_PARENT = 'CC(=O)Nc1ccc(O)cc1'
EXAMPLE_NAPQI = 'CC(=O)N=C1C=CC(=O)C=C1'

@lru_cache(maxsize=None)
def compiled(rule_smarts):
    rxn = AllChem.ReactionFromSmarts(rule_smarts)
    if rxn is None: raise ValueError('Règle non compilable: ' + rule_smarts)
    rxn.Initialize()
    return rxn


def molecule(smiles):
    if not isinstance(smiles, str) or not smiles.strip():
        raise ValueError('Un SMILES non vide est requis.')
    if len(smiles) > 1500: raise ValueError('SMILES trop long (limite 1 500 caractères).')
    mol = Chem.MolFromSmiles(smiles.strip())
    if mol is None: raise ValueError('Structure SMILES invalide.')
    if mol.GetNumHeavyAtoms() > 150: raise ValueError('Limite de 150 atomes lourds pour ce prototype.')
    if len(Chem.GetMolFrags(mol)) != 1:
        raise ValueError('Saisir un composé neutre ou une seule entité ; sels et mélanges non gérés.')
    return mol


def canonical(smiles):
    return Chem.MolToSmiles(molecule(smiles), isomericSmiles=True)


def profile(smiles):
    mol = molecule(smiles)
    return {'smiles': Chem.MolToSmiles(mol, isomericSmiles=True),
            'formula': rdMolDescriptors.CalcMolFormula(mol),
            'mass_da': round(Descriptors.ExactMolWt(mol), 3),
            'logp': round(Descriptors.MolLogP(mol), 2),
            'tpsa_a2': round(Descriptors.TPSA(mol), 1),
            'hbd': rdMolDescriptors.CalcNumHBD(mol), 'hba': rdMolDescriptors.CalcNumHBA(mol)}


def atom_sites(smiles):
    """Substructure-derived reactivity flags, not a trained SoM likelihood."""
    mol = molecule(smiles)
    hits = {}
    for rule in RULES:
        template = compiled(rule.smarts).GetReactantTemplate(0)
        center_map=SITE_MAP_NUMBER.get(rule.key,1)
        mapped_indices=[j for j,atom in enumerate(template.GetAtoms()) if atom.GetAtomMapNum()==center_map]
        for match in mol.GetSubstructMatches(template, uniquify=True):
            for j in mapped_indices:
                if j<len(match):hits.setdefault(match[j], set()).add(rule.key)
    return [{'atom_index': idx, 'element': mol.GetAtomWithIdx(idx).GetSymbol(),
             'possible_rules': sorted(names)} for idx, names in sorted(hits.items())]


def generate(smiles, generations=1, max_products=36, reference_example=False):
    """Enumerate possible constitutional products; no enzyme/dose/formation ranking."""
    if generations not in (1, 2): raise ValueError('La profondeur doit valoir 1 ou 2.')
    if not 1 <= max_products <= 120: raise ValueError('max_products hors limites.')
    parent = canonical(smiles)
    known = {parent}; frontier = [(parent, 0)]
    results = []; truncated = False
    for depth in range(1, generations+1):
        next_frontier = []
        for current, _ in frontier:
            mol = molecule(current)
            for rule in RULES:
                if depth > 1 and rule.phase == 'II' and len(results) >= max_products:
                    continue
                try:
                    generated = compiled(rule.smarts).RunReactants((mol,), maxProducts=100)
                except Exception:
                    continue
                for products in generated:
                    try:
                        product = Chem.Mol(products[0]); Chem.SanitizeMol(product)
                        ps = Chem.MolToSmiles(product, isomericSmiles=True)
                        if '.' in ps or not molecule(ps).GetNumAtoms(): continue
                    except Exception:
                        continue
                    if ps in known: continue
                    known.add(ps)
                    # Locate the exact reactant atom which participated in the candidate product.
                    # RDKit reaction product retains 'react_atom_idx' and 'old_mapno'.
                    center_map=SITE_MAP_NUMBER.get(rule.key,1)
                    reactive_idx=sorted({a.GetIntProp('react_atom_idx')
                         for a in products[0].GetAtoms()
                         if a.HasProp('old_mapno') and a.GetIntProp('old_mapno')==center_map
                         and a.HasProp('react_atom_idx')})
                    results.append({'id': len(results)+1, 'smiles': ps, 'parent_smiles': current,
                                    'site_atom_indices':reactive_idx,
                                    'generation': depth, 'phase': rule.phase,
                                    'reaction': rule.label, 'family': rule.family,
                                    'rule': rule.key, 'method': 'règle exploratoire',
                                    'warning': rule.caveat})
                    next_frontier.append((ps, depth))
                    if len(results) >= max_products:
                        truncated = True
                        break
                if truncated: break
            if truncated: break
        frontier = next_frontier
        if truncated or not frontier: break
    if reference_example and parent == canonical(EXAMPLE_PARENT):
        np = canonical(EXAMPLE_NAPQI)
        if np not in known:
            results.append({'id': len(results)+1, 'smiles': np, 'parent_smiles': parent,
                            'site_atom_indices':[], 'generation': 1, 'phase': 'I', 'reaction': 'Formation de NAPQI',
                            'family': 'Oxydation connue du paracétamol (exemple bibliographique)',
                            'rule': 'reference_napqi', 'method': 'référence spécifique connue',
                            'warning': 'Cas du paracétamol, non extrapolable à de nouvelles structures.'})
    return {'parent': parent, 'products': results, 'truncated': truncated,
            'settings': {'generations': generations, 'max_products': max_products,
                         'reference_example': reference_example}}


def png_bytes(smiles, highlight_atoms=None):
    import io
    mol=molecule(smiles)
    image=Draw.MolToImage(mol, size=(500,300), highlightAtoms=highlight_atoms or [])
    bio=io.BytesIO(); image.save(bio,format='PNG'); return bio.getvalue()
