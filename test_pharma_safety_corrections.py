"""Tests reproductibles du correctif ChEMBL, sans appel réseau."""
import unittest
from unittest.mock import patch

import pharma_safety as s

GLICLAZIDE='CC1=CC=C(C=C1)S(=O)(=O)NC(=O)NN2CC3CCCC3C2'
OSIMERTINIB='CN1C=C(C2=CC=CC=C21)C3=NC(=NC=C3)NC4=C(C=C(C(=C4)NC(=O)C=C)N(C)CCN(C)C)OC'


def item(cid, name, smiles):
    return {'molecule_chembl_id':cid, 'pref_name':name, 'max_phase':4,
            'molecule_structures':{'canonical_smiles':smiles}}


class FakeClient(s.Chembl):
    def __init__(self, results):
        self.responses=results
        self.calls=[]
    def get(self,path,**params):
        self.calls.append((path,params))
        value=self.responses.get(path)
        if value is None and path=='molecule/search.json':
            value=self.responses.get('name')
        if value is None and path=='molecule.json':
            key='flex' if 'molecule_structures__canonical_smiles__flexmatch' in params else 'exact'
            value=self.responses.get(key)
        if isinstance(value,Exception):raise value
        if value is None: raise s.SourceUnavailable('ChEMBL/test : HTTP 503.')
        return value

class Tests(unittest.TestCase):
    def test_gliclazide_from_verified_name_avoids_flexmatch(self):
        client=FakeClient({'name':{'molecules':[item('CHEMBL427216','GLICLAZIDE',GLICLAZIDE)]}})
        result=client.exact(s.canonical_smiles(GLICLAZIDE),'gliclazide')
        self.assertEqual(result['molecule_chembl_id'],'CHEMBL427216')
        self.assertEqual(len(client.calls),1)
    def test_osimertinib_from_verified_name(self):
        client=FakeClient({'name':{'molecules':[item('CHEMBL3353410','OSIMERTINIB',OSIMERTINIB)]}})
        result=client.exact(s.canonical_smiles(OSIMERTINIB),'osimertinib')
        self.assertEqual(result['molecule_chembl_id'],'CHEMBL3353410')
        self.assertEqual(len(client.calls),1)
    def test_name_lookup_timeout_then_inchikey_succeeds(self):
        from rdkit import Chem
        from rdkit.Chem import inchi
        sm=s.canonical_smiles(GLICLAZIDE)
        key=inchi.MolToInchiKey(Chem.MolFromSmiles(sm))
        client=FakeClient({'name':s.SourceUnavailable('ChEMBL/search : délai dépassé.'),
                           'molecule/'+key+'.json':item('CHEMBL427216','GLICLAZIDE',GLICLAZIDE)})
        result=client.exact(sm,'gliclazide')
        self.assertEqual(result['molecule_chembl_id'],'CHEMBL427216')
        self.assertEqual(len(client.calls),2)
    def test_wrong_name_not_accepted_without_matching_structure(self):
        c=FakeClient({'name':{'molecules':[item('CHEMBL3353410','OSIMERTINIB','CCO')]},
                      'exact':{'molecules':[]},'flex':{'molecules':[]}})
        self.assertIsNone(c.exact(s.canonical_smiles(OSIMERTINIB),'osimertinib'))
    def test_total_outage_reports_error(self):
        c=FakeClient({})
        with self.assertRaises(s.SourceUnavailable) as caught:
            c.exact(s.canonical_smiles(GLICLAZIDE),'gliclazide')
        self.assertIn('plusieurs méthodes',str(caught.exception))
    def test_one_valid_no_match_is_not_outage(self):
        c=FakeClient({'name':{'molecules':[]}, 'exact':{'molecules':[]},'flex':{'molecules':[]}})
        self.assertIsNone(c.exact('CCO','something'))
    def test_partial_identification_preserved_if_similarity_down(self):
        class Partial:
            def exact(self,*a):return item('CHEMBL427216','GLICLAZIDE',GLICLAZIDE)
            def mechanisms(self,*a): raise s.SourceUnavailable('mechanism timeout')
            def similar(self,*a): raise s.SourceUnavailable('similarity timeout')
            def warnings(self,*a):return []
            def activities(self,*a):return []
        result=s.analyze(s.SafetyInput(smiles=GLICLAZIDE,name='gliclazide'),Partial())
        self.assertEqual(result['scenario'],'partiel')
        self.assertEqual(result['molecule_etudiee']['id'],'CHEMBL427216')
        self.assertIsNone(result['score']['valeur'])

if __name__=='__main__': unittest.main()
