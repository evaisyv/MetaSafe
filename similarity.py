"""Morgan fingerprint analog search. Similarity is NOT homology or metabolism probability.

Uses PubChem PUG REST to retrieve candidates then recomputes RDKit Morgan-Tanimoto
so local/online comparisons are based on the same fingerprint.
"""
from __future__ import annotations
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from rdkit import Chem
from rdkit.Chem import rdFingerprintGenerator, DataStructs, rdFMCS
from chemistry import canonical, molecule
from chemistry_standardization import tautomer_identity, tautomer_key

GEN=rdFingerprintGenerator.GetMorganGenerator(radius=2,fpSize=2048)
# Illustrative reference structures (NOT annotated metabolites or curated CYP labels).
LOCAL=[
 ('paracétamol','CC(=O)Nc1ccc(O)cc1'),
 ('phénacétine','CCOc1ccc(NC(C)=O)cc1'),
 ('acétanilide','CC(=O)Nc1ccccc1'),
 ('aspirine','CC(=O)Oc1ccccc1C(=O)O'),
 ('acide salicylique','O=C(O)c1ccccc1O'),
 ('ibuprofène','CC(C)Cc1ccc(C(C)C(=O)O)cc1'),
 ('naproxène','COc1ccc2cc(C(C)C(=O)O)ccc2c1'),
 ('diclofénac','O=C(O)Cc1ccccc1Nc1c(Cl)cccc1Cl'),
 ('kétoprofène','CC(C(=O)O)c1cccc(C(=O)c2ccccc2)c1'),
 ('caféine','Cn1c(=O)c2c(ncn2C)n(C)c1=O'),
 ('théophylline','Cn1c(=O)c2[nH]cnc2n(C)c1=O'),
 ('théobromine','Cn1cnc2c1c(=O)[nH]c(=O)n2C'),
 ('lidocaïne','CCN(CC)CC(=O)Nc1c(C)cccc1C'),
 ('procaïne','CCN(CC)CCOC(=O)c1ccc(N)cc1'),
 ('diazépam','CN1C(=O)CN=C(c2ccccc2)c2cc(Cl)ccc21'),
 ('lorazépam','O=C1NC(O)C(c2ccccc2Cl)=Nc2cc(Cl)ccc21'),
 ('fluoxétine','CNCCC(Oc1ccc(C(F)(F)F)cc1)c1ccccc1'),
 ('sertraline','CNC1CCC(c2ccc(Cl)c(Cl)c2)c2ccccc21'),
 ('oméprazole','COc1ccc2[nH]c(S(=O)Cc3ncc(C)c(OC)c3C)nc2c1'),
 ('voriconazole','CC(C)(O)CC'), # avoid incorrect structure: removed below
 ('warfarine','CC(=O)CC(c1ccccc1)C1=C(O)Oc2ccccc2C1=O'),
 ('bupropion','CC(NC(C)(C)C)C(=O)c1cccc(Cl)c1'),
 ('dextrométhorphane','COc1ccc2c(c1)[C@@]13CCCC[C@@H]1C[C@H](N(C)CC3)C2'),
 ('midazolam','Cc1ncc2n1-c1ccc(Cl)cc1C(c1ccccc1F)=NC2'),
 ('quinidine','COc1ccc2c(c1)cc(C(O)C1CC2CCN1C=C)c1ccncc1'), # structure approximate: removed below
 ('atorvastatine','CC(C)c1n(CC[C@@H](O)C[C@@H](O)CC(=O)O)c(-c2ccccc2)c(-c2ccc(F)cc2)c1C(=O)Nc1ccccc1'),
 ('métoprolol','COCCc1ccc(OCC(O)CNC(C)C)cc1'),
 ('propranolol','CC(C)NCC(O)COc1cccc2ccccc12'),
 ('amoxicilline','CC1(C)S[C@@H]2[C@H](NC(=O)[C@@H](N)c3ccc(O)cc3)C(=O)N2[C@H]1C(=O)O'),
 ('sulfaméthoxazole','Cc1noc(NS(=O)(=O)c2ccc(N)cc2)c1'),
]
# Eliminate any illustrative entries that were only placeholders or not verified.
LOCAL=[pair for pair in LOCAL if pair[0] not in {'voriconazole','quinidine'}]

def fingerprint(smiles):return GEN.GetFingerprint(molecule(smiles))

def tanimoto(a,b):return round(float(DataStructs.TanimotoSimilarity(fingerprint(a),fingerprint(b))),4)

def compare_tautomers(a,b):
    """Present both original-representation and standardized Tanimoto scores."""
    raw=tanimoto(a,b)
    tc=tanimoto(tautomer_key(a),tautomer_key(b))
    exact=(tautomer_key(a)==tautomer_key(b))
    return {'tanimoto_brut':raw,'tanimoto_tautomeres':tc,
            'tautomerie_compatible':exact,
            'mise_en_garde': 'Tautomères normalisés pour la comparaison. La forme majoritaire dépend du pH, du solvant et des conditions.'}


def metabolism_transfer_explanation(ref_similarity, close_tautomer=False):
    if close_tautomer:
        return 'Même représentation après normalisation des tautomères : éviter de traiter ces écritures comme deux analogues indépendants ; ne garantit pas l’identité de la réactivité enzymatique aux conditions biologiques.'
    if ref_similarity>=0.85:
        return 'Voisin structural proche : examiner les sites de réaction communs ET les fragments modifiés. Les transformations connues de cet analogue (si elles sont documentées) sont des hypothèses, non des prédictions transférables directement.'
    if ref_similarity>=0.65:
        return 'Voisin modérément proche : utile pour comparer certains motifs ; le métabolisme, les CYP et les rendements peuvent diverger.'
    return 'Voisin peu similaire : analogie métabolique faible ; aucune extrapolation enzyme/métabolite justifiée.'


def _batch_properties(cids,timeout=8):
    if not cids:return []
    url='https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/'+','.join(map(str,cids))+'/property/SMILES,IUPACName/JSON'
    try:
        r=requests.get(url,timeout=timeout,headers={'User-Agent':'MetaSafeV5/1.0'})
        r.raise_for_status()
        return (r.json().get('PropertyTable') or {}).get('Properties',[])
    except (requests.RequestException,ValueError,KeyError):return []

def pubchem_candidates(smiles,threshold=75,max_records=20,timeout=10):
    if not 50<=threshold<=100:raise ValueError('Seuil hors limites (50..100).')
    url='https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/fastsimilarity_2d/smiles/cids/JSON'
    try:
        r=requests.post(url,data={'smiles':smiles},params={'Threshold':threshold,'MaxRecords':max_records},
                        timeout=timeout,headers={'User-Agent':'MetaSafeV5/1.0'})
        r.raise_for_status()
        cids=(r.json().get('IdentifierList') or {}).get('CID',[])[:max_records]
    except (requests.RequestException,ValueError,KeyError):return [],'Recherche PubChem indisponible (réseau, limite API ou aucun résultat).'
    return _batch_properties(cids),None

def _entry(smiles,other,name,origin,cid=None):
    try:
        query=canonical(smiles);ref=canonical(other)
        if query==ref:return None
        sim=tanimoto(query,ref)
        normalized=compare_tautomers(query,ref)
        return {'nom':name or 'Composé PubChem','smiles':ref,'similarite':sim,'similarite_pct':round(sim*100,1),
                'source':origin,'cid':cid,'tanimoto_tautomeres_pct':round(normalized['tanimoto_tautomeres']*100,1),
                'meme_tautomere_standardise':normalized['tautomerie_compatible'],
                'hypothese_metabolisme':metabolism_transfer_explanation(normalized['tanimoto_tautomeres'],normalized['tautomerie_compatible']),'url':f'https://pubchem.ncbi.nlm.nih.gov/compound/{cid}' if cid else None,
                'interpretation':'similarité Morgan (rayon 2, 2048 bits) ; pas une probabilité de métabolisme',
                'metabolisme_documente':False}
    except ValueError:return None

def analogs(smiles,*,online=True,threshold=75,limit=8):
    target=canonical(smiles)
    rows=[_entry(target,sm,n,'références locales (structures illustratives)') for n,sm in LOCAL]
    warning=None
    if online:
        hits,warning=pubchem_candidates(target,threshold=threshold)
        for p in hits:
            sm=p.get('SMILES') or p.get('ConnectivitySMILES')
            if sm:
                rows.append(_entry(target,sm,p.get('Title') or p.get('IUPACName'), 'PubChem · recherche similarité 2D',p.get('CID')))
    else:warning='PubChem désactivé : comparaison sur la bibliothèque locale uniquement.'
    rows=[r for r in rows if r]
    best={}
    for r in rows:
        old=best.get(r['smiles'])
        if old is None or (old['cid'] is None and r['cid'] is not None):best[r['smiles']]=r
    return {'resultats':sorted(best.values(),key=lambda x:x['similarite'],reverse=True)[:limit],
            'methode':'Tanimoto sur empreintes Morgan RDKit r=2 / 2048 bits, recalculé pour toutes les molécules',
            'avertissement':warning,
            'note':'La similarité ne donne pas la probabilité de métabolisation, ni une enzyme, un métabolite ou une toxicité.',
            'comparaison': 'Les références locales servent uniquement de voisins structuraux, sans étiquettes enzymatiques.',
            'tautomerie':tautomer_identity(target),
            'interprétation_metabolisme':'Tanimoto mesure la proximité des fragments, pas la fréquence de formation, la contribution CYP ni le site de métabolisation. Les analogues peuvent guider le choix des transformations à tester, jamais en donner la probabilité.'}
