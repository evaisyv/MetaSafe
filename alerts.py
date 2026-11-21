"""Structural alerts are possible chemical hazards, NOT evidence of observed toxicity."""
from rdkit import Chem
from chemistry import molecule

ALERTS = (
    ('nitro_aromatique', 'Nitro sur cycle aromatique', '[a]-[N+](=O)[O-]', 2,
     'Fonction NO2 aromatique : réduction/bioactivation possibles selon l’enzyme et l’environnement ; aucune toxicité ni vitesse de formation ne peut être déduite du motif seul.'),
    ('nitro_aliphatique', 'Nitro sur carbone non aromatique', '[C;!a]-[N+](=O)[O-]', 2,
     'Fonction NO2 non aromatique : investiguer les voies de réduction ; ne pas confondre avec les esters nitrés.'),
    ('nitroso', 'Fonction nitroso', '[N;!$(N=[O])]=[O]', 2,
     'Possibilité de réactivité chimique et d’intermédiaires redox ; contexte enzymatique requis.'),
    ('epoxyde', 'Époxyde', '[O;r3]1[C;r3][C;r3]1', 3,
     'Fonction électrophile potentiellement réactive ; risque dépend du contexte.'),
    ('quinone', 'Quinone / quinone-imine', '[#6;R]1=[#6;R][#6;R]=[#6;R][#6;R](=[O])[#6;R]1', 3,
     'La réactivité quinonoïde peut être associée à des mécanismes redox/électrophiles.'),
    ('aldehyde', 'Aldéhyde', '[CX3H1](=O)[#6]', 2,
     'Fonction pouvant réagir avec des biomolécules ; sévérité contextuelle.'),
    ('michael', 'Accepteur de Michael', '[C;H1,H2]=[C;H0,H1]-[C](=[O])', 3,
     'Insaturation conjuguée potentiellement électrophile.'),
    ('hydrazine', 'Hydrazine / hydrazide', '[NX3]-[NX3]', 2,
     'Motif nécessitant une investigation toxicologique dédiée.'),
    ('aniline', 'Amine aromatique', '[N;H1,H2;!$(N-C=O)]-[c]', 1,
     'Alerte large, non spécifique ; pas de conclusion toxicologique isolée.'),
)
NAPQI_SMILES = 'CC(=O)N=C1C=CC(=O)C=C1'

def detect(smiles):
    mol=molecule(smiles)
    found=[]
    for key, label, smarts, severity, note in ALERTS:
        pattern=Chem.MolFromSmarts(smarts)
        if pattern is None: continue
        atoms=mol.GetSubstructMatch(pattern)
        if atoms:
            found.append({'key':key,'label':label,'severity':severity,
                          'atom_indices':list(atoms),'note':note, 'kind':'alerte structurale'})
    if Chem.MolToSmiles(mol, isomericSmiles=True)==Chem.MolToSmiles(molecule(NAPQI_SMILES),isomericSmiles=True):
        found.append({'key':'napqi_reference','label':'NAPQI : réactivité documentée',
                      'severity':3,'atom_indices':[],
                      'note':'Alerte de référence pour le paracétamol uniquement.',
                      'kind':'identification spécifique'})
    return found
