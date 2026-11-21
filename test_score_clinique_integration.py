"""Tests hors réseau : preuves fictives; ne valident pas le risque clinique réel."""
import unittest
from fastapi import HTTPException
from pharma_safety_score_bridge import (ReviewInput, reviewed_score, summarize_auto,
                                       auto_evidence, _chembl_warning_evidence)
from installer_score_clinique import patched_backend, patched_html, patched_ui

class BridgeTests(unittest.TestCase):
    def test_auto_no_data_no_safe_score(self):
        s=summarize_auto([{'interactions':{'etat':'non_documente'},'alertes':[]}],'A')
        self.assertIsNone(s['valeur'])
        self.assertEqual(s['couverture_pct'],0)

    def test_auto_ddinter_mapped(self):
        e=auto_evidence('A',{'interactions':{'etat':'paires_documentees','niveaux':{'Major':2,'Moderate':0,'Minor':0}}})
        self.assertEqual(e['interactions_cliniques']['niveaux'],['Major'])
        s=summarize_auto([{'interactions':{'etat':'paires_documentees','niveaux':{'Major':2}}}],'A')
        self.assertEqual(s['couverture_pct'],20)
        self.assertIsNone(s['valeur'])

    def test_warning_precise_only(self):
        self.assertIsNone(_chembl_warning_evidence([{'type':'Other','description':'Very harmful'}],scenario='A'))
        w=_chembl_warning_evidence([{'type':'Boxed warning'}],scenario='A')
        self.assertEqual(w['signaux'],['mise_en_garde_grave'])

    def test_manual_a_full_minimum(self):
        payload=ReviewInput(scenario='A',reference_name='drug',source_url='https://base-donnees-publique.medicaments.gouv.fr/',
            evenement_terme='Événement test',evenement_gravite='grave',evenement_frequence='rare',
            precaution='surveillance_clinique_renforcee',interaction_rcp='precaution_emploi')
        r=reviewed_score(payload)
        self.assertEqual(r['couverture_pct'],75)
        self.assertIsInstance(r['valeur'],float)
        self.assertEqual(r['statut'],'direct_documente')
        self.assertTrue(r['revue_utilisateur_non_verifiee'])

    def test_ddi_auto_closes_coverage(self):
        payload=ReviewInput(scenario='A',reference_name='drug',source_url='https://example.org/rcp',
            evenement_terme='EI test',evenement_gravite='modere',evenement_frequence='frequent',
            precaution='precaution_simple')
        dd=lambda name:{'etat':'paires_documentees','niveaux':{'Major':1,'Moderate':5,'Minor':2}}
        r=reviewed_score(payload,ddi_lookup=dd)
        self.assertEqual(r['couverture_pct'],75)
        self.assertIsNotNone(r['valeur'])

    def test_missing_ei_no_number(self):
        payload=ReviewInput(scenario='A',source_url='https://example.org/rcp',
            precaution='precaution_simple',interaction_rcp='precaution_emploi')
        r=reviewed_score(payload)
        self.assertIsNone(r['valeur'])

    def test_scenario_b_70_and_analogue_label(self):
        payload=ReviewInput(scenario='B',reference_id='CHEMBL1',reference_name='analogue',similarity_pct=70,
            source_url='https://example.org/rcp',evenement_terme='EI',evenement_gravite='grave',
            evenement_frequence='rare',precaution='mise_en_garde_grave',interaction_rcp='contre_indication')
        r=reviewed_score(payload)
        self.assertEqual(r['statut'],'extrapole_analogue')
        self.assertIsNotNone(r['valeur'])
        self.assertIn('EXTRAPOLÉ',r['perimetre'])

    def test_scenario_b_69_rejected(self):
        with self.assertRaises(HTTPException):
            reviewed_score(ReviewInput(scenario='B',reference_id='CHEMBL1',similarity_pct=69))

    def test_c_no_score(self):
        self.assertIsNone(reviewed_score(ReviewInput(scenario='C'))['valeur'])

    def test_bad_source_rejected(self):
        with self.assertRaises(HTTPException):
            reviewed_score(ReviewInput(scenario='A',source_url='http://example.com/rcp',
                evenement_terme='EI',evenement_gravite='grave',evenement_frequence='rare'))

    def test_blank_severity_rejected(self):
        with self.assertRaises(HTTPException):
            reviewed_score(ReviewInput(scenario='A',source_url='https://example.org/rcp',
                evenement_terme='EI',evenement_gravite='',evenement_frequence='rare'))

    def test_patcher_idempotency(self):
        s="""def _scoring(*, comparison: list[dict], scenario: str) -> dict:\n  return {}\n@router.post('/analyze')\ndef api():pass\n"""
        a=patched_backend(s)
        self.assertEqual(a,patched_backend(a))
        ui='function renderResult(d){\n    const scoreView=`<section>stub</section>`;\n}'
        b=patched_ui(ui)
        self.assertEqual(b,patched_ui(b))
        self.assertIn('MetaSafeScoreCliniqueUI.render',b)
        self.assertNotIn('\\\'',b)
        html='<html><head><script src="/pharma_safety_ui.js"></script></head></html>'
        c=patched_html(html)
        self.assertEqual(c,patched_html(c))

if __name__=='__main__': unittest.main()
