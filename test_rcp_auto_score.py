import unittest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from pharma_safety_auto_rcp import (
    ScoreRequest, _first_party_match, _adverse, _sections, extract_rcp_evidence,
    compute, find_rcp, RCPUnavailable
)

CIS='63456789'
DOC={'cis':CIS,'type':'rcp','titre':'FLUOXÉTINE TEST 20 mg, comprimé','miseAJour':'2026-11-01',
     'source':'ANSM - Base de données publique des médicaments','sections':[
     {'id':'4.3','titre':'Contre-indications','contenu':'<p>Hypersensibilité à la fluoxétine.</p>'},
     {'id':'4.4','titre':'Mises en garde','contenu':'<p>Risque de syndrome sérotoninergique.</p>'},
     {'id':'4.5','titre':'Interactions','contenu':'<p>Associations contre-indiquées : inhibiteurs de la MAO.</p>'},
     {'id':'4.8','titre':'Effets indésirables','contenu':'<p>Fréquent</p><ul><li>Naussées, tremblements</li></ul><p>Rare</p><li>Syndrome sérotoninergique, convulsions</li>'},
 ]}
ROW={'cis':CIS,'elementPharmaceutique':'FLUOXÉTINE TEST 20 mg, comprimé',
     'composition':[{'substance':'CHLORHYDRATE DE FLUOXÉTINE','dosage':'20 mg'}],
     'etatComercialisation':'Commercialisée','statusAutorisation':'Autorisation active'}

def http_ok(url,params=None,**kwargs):
    class Response:
        status_code=200
        def raise_for_status(self):pass
        def json(self):return [ROW] if url.endswith('/v1/medicaments') else DOC
    return Response()

def no_direct_yes_analogue(url,params=None,**kwargs):
    if url.endswith('/v1/medicaments') and params.get('search')!='fluoxetine':
        return http_ok(url,params,**kwargs)
    class Response:
        status_code=200
        def raise_for_status(self):pass
        def json(self):return []
    return Response()

def no_match(url,params=None,**kwargs):
    class Response:
        status_code=200
        def raise_for_status(self):pass
        def json(self):return []
    return Response()

class Tests(unittest.TestCase):
    def test_structured_sections(self):
        x=_sections(DOC)
        self.assertEqual(set(x),{'4.3','4.4','4.5','4.8'})
    def test_disallow_combo_drug(self):
        row={**ROW,'composition':[{'substance':'FLUOXETINE'}, {'substance':'OLANZAPINE'}]}
        self.assertFalse(_first_party_match(row,'fluoxetine'))
    def test_disallow_false_prefix(self):
        row={**ROW,'elementPharmaceutique':'FLUOXETINEPRODRUG 20 mg','composition':[]}
        self.assertFalse(_first_party_match(row,'fluoxetine'))
    def test_composition_salt_matches(self):
        self.assertTrue(_first_party_match(ROW,'fluoxetine'))
    def test_reject_no_match(self):
        with self.assertRaises(RCPUnavailable):find_rcp('fluoxetine',getter=no_match)
    def test_find_rcp(self):
        self.assertEqual(find_rcp('fluoxetine',getter=http_ok)['document']['cis'],CIS)
    def test_ev_rubric_only(self):
        self.assertEqual(_adverse(''),[])
        self.assertIn('convulsions',[x['terme'] for x in _adverse(_sections(DOC)['4.8'])])
    def test_direct_rcp_upgrades_prior_analogy(self):
        # Previously a ChEMBL scenario B; direct BDPM match should win.
        x=compute(ScoreRequest(name='fluoxetine',scenario='B',reference_name='OTHER',
                               reference_id='CHEMBL111',similarity_pct=75),getter=http_ok)
        self.assertEqual(x['scenario_clinique'],'A')
        self.assertIsNotNone(x['score_securite_100'])
        self.assertGreaterEqual(x['couverture_pct'],70)
        self.assertEqual(x['rcp']['cis'],CIS)
    def test_source_missing_is_not_zero(self):
        x=compute(ScoreRequest(name='fluoxetine',scenario='A'),getter=no_match)
        self.assertIsNone(x['score_securite_100']);self.assertEqual(x['statut'],'source_indisponible')
    def test_rcp_without_events_abstains(self):
        d={**DOC,'sections':[{'id':v['id'],'contenu':'<p>Texte sans description d’événement.</p>' if v['id']=='4.8' else v['contenu']} for v in DOC['sections']]}
        pack={'sections':_sections(d),'document':d,'specialite':ROW,'url':'https://base-donnees-publique.medicaments.gouv.fr/medicament/'+CIS+'/extrait'}
        ev,_=extract_rcp_evidence(pack)
        self.assertNotIn('evenements_cliniques',ev)
    def test_control_char_name_rejected(self):
        with self.assertRaises(RCPUnavailable):find_rcp('fluoxetine/evil',getter=http_ok)
    def test_missing_rcp_never_auto_scores(self):
        x=compute(ScoreRequest(name='fluoxetine',scenario='C'),getter=no_match)
        self.assertIsNone(x['score_securite_100'])

if __name__=='__main__':unittest.main()
