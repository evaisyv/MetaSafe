"""Resolve user name/INN-ish labels and SMILES through PubChem when available.

PubChem synonyms are NOT an authoritative WHO International Nonproprietary Names registry.
Offline examples are local lookup aids and are marked as such.
"""
from __future__ import annotations
from urllib.parse import quote
import requests
from rdkit import Chem
from rdkit.Chem import Descriptors, rdMolDescriptors
from chemistry import molecule, canonical
from name_resolution import search_variants

PUG = 'https://pubchem.ncbi.nlm.nih.gov/rest/pug'
PROPS = 'MolecularFormula,MolecularWeight,XLogP,TPSA,HBondDonorCount,HBondAcceptorCount,RotatableBondCount,SMILES,IUPACName'

# Examples only; the mappings are not a WHO-verified list of official DCIs.
KNOWN = {
 'métronidazole': ('métronidazole','CC1=NC=C(N1CCO)[N+](=O)[O-]'),
 'metronidazole': ('métronidazole','CC1=NC=C(N1CCO)[N+](=O)[O-]'),
 'flagyl': ('métronidazole','CC1=NC=C(N1CCO)[N+](=O)[O-]'),
 'éthanol': ('éthanol','CCO'),
 'ethanol': ('éthanol','CCO'),
 'alcool': ('éthanol','CCO'),
 'paracétamol': ('paracétamol','CC(=O)Nc1ccc(O)cc1'),
 'paracetamol': ('paracétamol','CC(=O)Nc1ccc(O)cc1'),
 'acetaminophen': ('paracétamol','CC(=O)Nc1ccc(O)cc1'),
 'ibuprofène': ('ibuprofène','CC(C)Cc1ccc(cc1)C(C)C(=O)O'),
 'ibuprofen': ('ibuprofène','CC(C)Cc1ccc(cc1)C(C)C(=O)O'),
 'aspirine': ('acide acétylsalicylique','CC(=O)Oc1ccccc1C(=O)O'),
 'aspirin': ('acide acétylsalicylique','CC(=O)Oc1ccccc1C(=O)O'),
 'acide acétylsalicylique': ('acide acétylsalicylique','CC(=O)Oc1ccccc1C(=O)O'),
 'finastéride': ('finastéride','C[C@]12CC[C@H]3[C@H]([C@@H]1CC[C@@H]2C(=O)NC(C)(C)C)CC[C@@H]4[C@@]3(C=CC(=O)N4)C'),
 'finasteride': ('finastéride','C[C@]12CC[C@H]3[C@H]([C@@H]1CC[C@@H]2C(=O)NC(C)(C)C)CC[C@@H]4[C@@]3(C=CC(=O)N4)C'),
 'caféine': ('caféine','Cn1c(=O)c2c(ncn2C)n(C)c1=O'),
 'caffeine': ('caféine','Cn1c(=O)c2c(ncn2C)n(C)c1=O'),
}

def fetch_json(url, *, data=None, timeout=6):
    try:
        resp = requests.post(url, data=data, timeout=timeout) if data is not None else requests.get(url, timeout=timeout)
        resp.raise_for_status()
        return resp.json()
    except (requests.RequestException, ValueError):
        return None


def _props_from_cid(cid):
    j=fetch_json(f'{PUG}/compound/cid/{int(cid)}/property/{PROPS}/JSON')
    return ((j or {}).get('PropertyTable') or {}).get('Properties', [{}])[0]


def _properties(smiles):
    mol = molecule(smiles)
    return {'MolecularFormula':rdMolDescriptors.CalcMolFormula(mol),
            'MolecularWeight':round(Descriptors.MolWt(mol),3),
            'XLogP':round(Descriptors.MolLogP(mol),2),
            'TPSA':round(Descriptors.TPSA(mol),2),
            'HBondDonorCount':rdMolDescriptors.CalcNumHBD(mol),
            'HBondAcceptorCount':rdMolDescriptors.CalcNumHBA(mol),
            'RotatableBondCount':rdMolDescriptors.CalcNumRotatableBonds(mol),
            'SMILES':canonical(smiles)}


def is_smiles(query):
    # Detect valid chemical structure independently of whether it appears in PubChem.
    from rdkit import rdBase
    with rdBase.BlockLogs():
        mol=Chem.MolFromSmiles(query)
    return mol is not None and mol.GetNumHeavyAtoms() > 0


def identify(query, online=True):
    query=query.strip()
    if not query or len(query)>1500:raise ValueError('Entrée vide ou trop longue.')
    structure_input=is_smiles(query)
    if structure_input:
        sm=canonical(query); named=None; source='structure fournie'; cid=None; pc=None
        # Identity search is exact stereo/isotope match; never silently assign a near match.
        if online:
            j=fetch_json(f'{PUG}/compound/fastidentity/smiles/cids/JSON',data={'smiles':sm,'identity_type':'same_stereo_isotope'})
            found=((j or {}).get('IdentifierList') or {}).get('CID') or []
            if found:
                candidate=_props_from_cid(found[0])
                ret=candidate.get('SMILES')
                if ret and canonical(ret)==sm:
                    cid=int(found[0]);pc=candidate;source='PubChem · identité exacte'
                    named=(candidate.get('Title') or candidate.get('IUPACName'))
        for label,value in KNOWN.values():
            if canonical(value)==sm:
                named=label
                if not cid:source='lexique local (nom non certifié DCI)'
                break
    else:
        val=KNOWN.get(query.casefold())
        sm=canonical(val[1]) if val else None
        named=val[0] if val else query
        cid=None;pc=None;source='lexique local (nom non certifié DCI)' if val else 'introuvable'
        if online:
            # Try accent-insensitive French/English variants via the genuine API.
            # No arbitrary chemical transformations or fabricated structures.
            for variant in search_variants(query)[:5]:
                j=fetch_json(f'{PUG}/compound/name/{quote(variant,safe="")}/property/{PROPS}/JSON')
                props=((j or {}).get('PropertyTable') or {}).get('Properties') or []
                if props and props[0].get('SMILES'):
                    try:
                        candidate_smiles=canonical(props[0]['SMILES'])
                        if sm is not None and candidate_smiles!=sm:
                            # Do not replace the curated known structure with an
                            # unrelated stereoisomer or a different salt form.
                            continue
                        sm=candidate_smiles;cid=props[0].get('CID');pc=props[0]
                        source='PubChem · recherche par nom' if variant==query else 'PubChem · nom traduit/vérifié'
                        break
                    except ValueError:pass
            if not pc and val:
                # PubChem recognizes many English names but not necessarily French spelling.
                alternative=next((key for key,(label,_) in KNOWN.items() if label==val[0] and key.isascii()),None)
                if alternative and alternative != query.casefold():
                    j=fetch_json(f'{PUG}/compound/name/{quote(alternative,safe="")}/property/{PROPS}/JSON')
                    props=((j or {}).get('PropertyTable') or {}).get('Properties') or []
                    if props and props[0].get('SMILES'):
                        try:
                            # Do not replace a curated entry with a different salt/stereoisomer.
                            if canonical(props[0]['SMILES'])==sm:
                                cid=props[0].get('CID');pc=props[0];source='PubChem · nom traduit (identité vérifiée)'
                        except ValueError:pass
        if sm is None:
            raise ValueError('Nom inconnu hors ligne et aucune structure identifiée par PubChem. Fournir le SMILES.')
    props=_properties(sm)
    # PubChem values of this exact structure, when available, may enrich local descriptors.
    if pc:
        for key in list(props):
            if key in pc and pc[key] is not None and key != 'SMILES':props[key]=pc[key]
    return {'input':query,'input_type':'SMILES' if structure_input else 'nom',
            'name':named or 'Nouvelle molécule (nom non documenté)',
            'dci_status':'non vérifiée auprès du registre OMS',
            'smiles':sm,'cid':cid,'source':source,'properties':props,
            'pubchem_url':f'https://pubchem.ncbi.nlm.nih.gov/compound/{cid}' if cid else None}
