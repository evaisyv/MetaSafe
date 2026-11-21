"""Tests sur données fictives UNIQUEMENT; aucune validation médicale."""
import unittest
from copy import deepcopy
from scoring_securite_clinique import (evaluer_securite_clinique as score, POIDS,
                                       SIMILARITE_MIN, PreuveInexploitable)


def jeu():
    return {
        'evenements_cliniques': {'source':'RCP FICTIF 4.8','preuve':'directe','evenements':[
            {'terme':'Événement fictif A','gravite':'grave','frequence':'rare'},
            {'terme':'Événement fictif B','gravite':'modere','frequence':'frequent'}]},
        'contre_indications_precautions': {'source':'RCP FICTIF 4.3/4.4','preuve':'directe',
                                         'signaux':['surveillance_clinique_renforcee']},
        'interactions_cliniques': {'source':'RCP FICTIF 4.5','preuve':'directe',
                                 'referentiel':'RCP','niveaux':['precaution_emploi']},
        'risque_cible_classe': {'source':'Etude FICTIVE','preuve':'classe_meme_mecanisme',
                              'meme_cible_et_action':True,'niveau':'modere_documente'},
        'selectivite': {'source':'Essais FICTIFS','preuve':'directe','essais_comparables':True,
                       'protéines_humaines':True,'nb_autres_cibles_testees':5,'ratio_selectivite':50},
        'toxicite_predite': {'source':'Modèles SIMULES','preuve':'modele','endpoints':[
            {'nom':'hERG','score':.7,'probabilite_evenement_adverse_verifiee':True},
            {'nom':'Ames','score':.1,'probabilite_evenement_adverse_verifiee':True}]},
    }

class TestScoreClinique(unittest.TestCase):
    def test_weights(self):
        self.assertEqual(sum(POIDS.values()),100)
        self.assertEqual(sum(POIDS[k] for k in ('evenements_cliniques', 'contre_indications_precautions','interactions_cliniques')),75)
        self.assertEqual(SIMILARITE_MIN,.7)
    def test_A_score(self):
        r=score('A',jeu())
        self.assertEqual(r['statut'],'direct_documente')
        self.assertEqual(r['couverture_pct'],100)
        self.assertIsInstance(r['score_securite_100'],float)
        self.assertGreaterEqual(r['score_securite_100'],0)
        self.assertLessEqual(r['score_securite_100'],100)
    def test_event_rare_grave_not_trivial(self):
        r=score('A',jeu())
        e=next(c for c in r['composantes'] if c['critere']=='evenements_cliniques')
        self.assertGreater(e['risque'],.60)
    def test_missing_clinical_prevents_score(self):
        d=jeu(); d.pop('evenements_cliniques')
        self.assertIsNone(score('A',d)['score_securite_100'])
    def test_missing_nonclinical_can_be_partial_score(self):
        d=jeu(); d.pop('toxicite_predite'); d.pop('selectivite')
        r=score('A',d)
        self.assertIsNotNone(r['score_securite_100'])
        self.assertEqual(r['couverture_pct'],85)
        self.assertTrue(any('PARTIEL' in s for s in r['avertissements']))
    def test_no_document_no_safe_zero(self):
        d=jeu(); d['evenements_cliniques']['evenements']=[]
        self.assertIn('evenements_cliniques',score('A',d)['erreurs_par_critere'])
    def test_fully_reviewed_empty_event_scope_zero(self):
        d=jeu(); d['evenements_cliniques'].update(evenements=[],revue_rcp_complete=True,identite_confirmee=True)
        r=score('A',d)
        self.assertEqual(r['composantes'][0]['risque'],0)
    def test_no_warning_without_review_unknown(self):
        d=jeu();d['contre_indications_precautions']['signaux']=[]
        self.assertIn('contre_indications_precautions',score('A',d)['erreurs_par_critere'])
    def test_explicitly_reviewed_no_warnings(self):
        d=jeu();d['contre_indications_precautions'].update(signaux=[],revue_rcp_complete=True,identite_confirmee=True)
        self.assertEqual(score('A',d)['composantes'][1]['risque'],0)
    def test_no_implicit_no_interactions(self):
        d=jeu();d['interactions_cliniques']['niveaux']=[]
        self.assertIn('interactions_cliniques',score('A',d)['erreurs_par_critere'])
    def test_explicit_reviewed_no_interactions(self):
        d=jeu();d['interactions_cliniques'].update(niveaux=[],revue_pertinente_complete=True,liste_traitements_verifiee=True)
        r=score('A',d)
        self.assertEqual(r['composantes'][2]['risque'],0)
    def test_ddinter_major_not_french_ci(self):
        d=jeu();d['interactions_cliniques'].update(niveaux=['Major'],referentiel='DDInter')
        self.assertEqual(score('A',d)['composantes'][2]['risque'],.85)
    def test_patient_ci_veto(self):
        r=score('A',jeu(),contre_indications_applicables=['CI FICTIVE selon RCP'])
        self.assertIsNone(r['score_securite_100'])
        self.assertEqual(r['statut'],'contre_indication_ou_interaction_applicable')
    def test_patient_interaction_veto(self):
        r=score('A',jeu(),interactions_contre_indiquees_patient=['DDI FICTIVE selon RCP'])
        self.assertEqual(r['statut'],'contre_indication_ou_interaction_applicable')
    def test_scenario_B_70(self):
        r=score('B',jeu(),similarite_analogue=.70,identifiant_analogue='FICTIF')
        self.assertEqual(r['statut'],'extrapole_analogue')
        self.assertLessEqual(r['qualite_preuves_pct'],60)
        self.assertIn('EXTRAPOLATION', ' '.join(r['avertissements']))
    def test_B_69_rejected(self):
        with self.assertRaises(PreuveInexploitable):
            score('B',jeu(),similarite_analogue=.69,identifiant_analogue='FICTIF')
    def test_C_no_molecule_score(self):
        self.assertIsNone(score('C',jeu())['score_securite_100'])
    def test_retrait_veto(self):
        d=jeu();d['contre_indications_precautions']['signaux']=['retrait_pour_securite']
        self.assertEqual(score('A',d)['statut'],'alerte_reglementaire_critique')
    def test_admet_orientation_required(self):
        d=jeu();d['toxicite_predite']['endpoints'][0]['probabilite_evenement_adverse_verifiee']=False
        self.assertIn('toxicite_predite',score('A',d)['erreurs_par_critere'])
    def test_no_nan_scores(self):
        d=jeu();d['toxicite_predite']['endpoints'][0]['score']=float('nan')
        self.assertIn('toxicite_predite',score('A',d)['erreurs_par_critere'])
    def test_target_mechanism_must_match(self):
        d=jeu();d['risque_cible_classe']['meme_cible_et_action']=False
        self.assertIn('risque_cible_classe',score('A',d)['erreurs_par_critere'])

if __name__=='__main__': unittest.main()
