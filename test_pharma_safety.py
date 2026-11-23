"""Tests sans réseau : vrais calculs RDKit, données ChEMBL simulées."""
import unittest
from pathlib import Path
from unittest.mock import patch

import pharma_safety as s
import installer_pharma_safety as ins


class FakeChEMBL:
    def __init__(self, scenario): self.scenario=scenario;self.calls=[]
    def exact(self, smiles, name=''):
        if self.scenario=='down':raise s.SourceUnavailable('ChEMBL indisponible')
        return molecule('CHEMBL123','DOCUMENTED','CCO',4) if self.scenario=='A' else None
    def similar(self, smiles, cutoff):
        self.calls.append(('similar',cutoff))
        if self.scenario=='B':
            return [dict(molecule('CHEMBL124','REFERENCE','CCN',4),similarity='76.2'),
                    dict(molecule('CHEMBL126','TOO_FAR','CCCCCC',0),similarity='68.2')]
        return []
    def mechanisms(self, cid):
        self.calls.append(('mechanisms',cid))
        if cid in ('CHEMBL123','CHEMBL124'):
            return [{'molecule_chembl_id':cid,'target_chembl_id':'CHEMBL231',
                     'action_type':'ANTAGONIST','mechanism_of_action':'Histamine receptor antagonist',
                     'mechanism_refs':[{'ref_url':'https://pubmed.ncbi.nlm.nih.gov/123/'}]}]
        return []
    def target(self,cid):return {'target_chembl_id':cid,'pref_name':'Histamine H1 receptor','organism':'Homo sapiens'}
    def search_target(self,label):
        return [self.target('CHEMBL231')] if label == 'Histamine H1 receptor' else []
    def target_drugs(self,tid,action=''):
        self.calls.append(('target_drugs',tid,action))
        return [{'target_chembl_id':tid,'molecule_chembl_id':'CHEMBL125',
                 'mechanism_of_action':'Histamine receptor antagonist','action_type':'ANTAGONIST'}]
    def molecule(self,cid):return molecule('CHEMBL125','COMPARATOR','CCC',4)
    def warnings(self,cid):
        if cid=='CHEMBL125':
            return [{'warning_type':'Black Box Warning','warning_class':'Cardiac',
                     'warning_description':'Officially labeled warning (test fixture only).',
                     'warning_country':'US'}]
        return []
    def activities(self,cid):return []


def molecule(cid,name,smiles,phase):
    return {'molecule_chembl_id':cid,'pref_name':name,'max_phase':phase,
            'molecule_structures':{'canonical_smiles':smiles}}


class TestSafety(unittest.TestCase):
    def test_threshold_is_70(self):
        self.assertEqual(s.SIMILARITY_MIN,70)
        self.assertEqual(s.Chembl.similar.__defaults__,(70,))

    def test_canonical_structure_stereochemistry(self):
        a=s.canonical_smiles('N[C@@H](C)C(=O)O')
        b=s.canonical_smiles('N[C@H](C)C(=O)O')
        self.assertNotEqual(a,b)

    def test_a_direct_known_mechanism(self):
        c=FakeChEMBL('A')
        d=s.analyze(s.SafetyInput(smiles='CCO',name='Documented'),c)
        self.assertEqual(d['scenario'],'A')
        self.assertEqual(d['mécanismes'][0]['cible_id'],'CHEMBL231')
        self.assertTrue(d['comparateurs'])
        self.assertIsNone(d['score']['valeur'])
        self.assertNotIn(('similar',70),c.calls)

    def test_b_analog_extrapolation_only(self):
        c=FakeChEMBL('B')
        d=s.analyze(s.SafetyInput(smiles='CCO',name='Unpublished'),c)
        self.assertEqual(d['scenario'],'B')
        self.assertEqual(d['analogue_reference']['id'],'CHEMBL124')
        self.assertEqual(len(d['analogues']),1)
        self.assertEqual(d['analogues'][0]['similarite_pct'],76.2)
        self.assertIn('extrapolée', d['niveau_preuve'])
        self.assertEqual(d['score']['statut'], 'revue_requise')
        self.assertIn(('similar',70),c.calls)

    def test_c_without_target(self):
        d=s.analyze(s.SafetyInput(smiles='CCO'),FakeChEMBL('C'))
        self.assertEqual(d['scenario'],'C')
        self.assertEqual(d['comparateurs'],[])
        self.assertIsNone(d['score']['valeur'])

    def test_c_with_exact_target(self):
        d=s.analyze(s.SafetyInput(smiles='CCO', target='Histamine H1 receptor',action='ANTAGONIST'),FakeChEMBL('C'))
        self.assertEqual(d['scenario'],'C')
        self.assertEqual(d['mécanismes'][0]['origine'],'Saisie utilisateur')
        self.assertEqual(d['comparateurs'][0]['id'],'CHEMBL125')

    def test_c_ambiguous_target_not_assumed(self):
        d=s.analyze(s.SafetyInput(smiles='CCO',target='EGFR'),FakeChEMBL('C'))
        self.assertEqual(d['scenario'],'C')
        self.assertEqual(d['mécanismes'],[])

    def test_exact_known_but_mechanism_unavailable_is_partial(self):
        class MechanismsUnavailable(FakeChEMBL):
            def mechanisms(self, cid):
                raise s.SourceUnavailable('ChEMBL/mechanism.json : HTTP 500.')

        client = MechanismsUnavailable('A')
        result = s.analyze(s.SafetyInput(smiles='CCO', name='Documented'), client)
        self.assertEqual(result['scenario'], 'partiel')
        self.assertTrue(result['molécule_exacte'])
        self.assertFalse(result['mécanismes'])
        self.assertNotIn(('similar', 70), client.calls)

    def test_mechanism_retry_on_temporary_500(self):
        transient = s.SourceUnavailable('ChEMBL/mechanism.json : HTTP 500.')
        expected = {'mechanisms': [{'mechanism_of_action': 'test'}]}
        with patch.object(s, '_chembl_get', side_effect=[transient, expected]) as request:
            with patch.object(s.time, 'sleep'):
                result = s.Chembl().get('mechanism.json', molecule_chembl_id='CHEMBL123')
        self.assertEqual(result, expected)
        self.assertEqual(request.call_count, 2)

    def test_unavailable_not_misclassified_unknown(self):
        d=s.analyze(s.SafetyInput(smiles='CCO'),FakeChEMBL('down'))
        self.assertEqual(d['scenario'],'indisponible')
        self.assertIsNone(d['score']['valeur'])

    def test_no_false_safety_from_absent_warnings(self):
        x=s._scoring(comparison=[{'alertes':[],'interactions':{'etat':'non_documente'}}],scenario='B')
        self.assertEqual(x['statut'],'revue_requise')
        self.assertIsNone(x['valeur'])

    def test_installer_preserves_unrelated_code_and_idempotent(self):
        app="x = 1\napp.mount('/', StaticFiles(directory='public'),html=True)\n"
        a=ins.patch_app(app)
        self.assertIn('x = 1',a)
        self.assertEqual(ins.patch_app(a),a)
        html='''<html><head></head><body><script>
function render(d){
$('#btWebRetry').addEventListener('click',()=>{if(last)startBioTransformerWeb(last.identite.smiles,analysisEpoch);});
}
</script></body></html>'''
        h=ins.patch_html(html)
        self.assertIn('pharma_safety_ui.js',h)
        self.assertIn('mount(d)',h)
        self.assertEqual(ins.patch_html(h),h)

    def test_invalid_smiles_rejected(self):
        with self.assertRaises(ValueError):s.canonical_smiles('not_a_smiles!')


if __name__=='__main__':unittest.main()
