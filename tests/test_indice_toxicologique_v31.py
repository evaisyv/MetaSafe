"""Tests du seul indicateur in silico, sans affirmation de toxicité réelle."""
import unittest

from indice_toxicologique_v31 import ENDPOINTS, evaluer_signaux_admet, comparaison_admissible


class IndiceQSARV31Tests(unittest.TestCase):
    def test_poids(self):
        self.assertEqual(sum(weight for _, weight in ENDPOINTS.values()), 100)

    def test_sans_rcp_experimental_toutes_predictions(self):
        vals = {'DILI': 0.2, 'hERG': 0.3, 'AMES': 0.1,
                'ClinTox': 0.2, 'Carcinogens_Lagunin': 0.2}
        r = evaluer_signaux_admet(vals)
        self.assertEqual(r['couverture_ponderee_sur_100'], 100)
        self.assertEqual(r['indice_favorabilite_in_silico_100'], 79.5)
        self.assertFalse(r['rcp_requis'])
        self.assertEqual(r['bonus_rcp_sur_indice'], 0)

    def test_structure_inconnue_sans_pred_is_not_safe(self):
        r = evaluer_signaux_admet(None)
        self.assertIsNone(r['indice_favorabilite_in_silico_100'])
        self.assertEqual(r['couverture_ponderee_sur_100'], 0)
        self.assertEqual(r['statut'], 'donnees_absentes')

    def test_zero_predictions_is_valid_but_not_qualified(self):
        r = evaluer_signaux_admet({k: 0 for k in ENDPOINTS})
        self.assertEqual(r['indice_favorabilite_in_silico_100'], 100)
        self.assertEqual(r['niveau_preuve'], 'modelisation_uniquement')
        self.assertEqual(r['domaine_applicabilite'], 'non_verifie_pour_cette_structure')

    def test_one_endpoint_coverage_not_imputed(self):
        r = evaluer_signaux_admet({'DILI': 0.8})
        self.assertEqual(r['indice_favorabilite_in_silico_100'], 20)
        self.assertEqual(r['couverture_ponderee_sur_100'], 25)
        self.assertEqual(len(r['endpoints_manquants']), 4)

    def test_invalid_values_ignored(self):
        r = evaluer_signaux_admet({'DILI': -0.2, 'hERG': False,
                                   'AMES': float('nan'), 'ClinTox': 3,
                                   'Carcinogens_Lagunin': '0.2'})
        self.assertIsNone(r['indice_favorabilite_in_silico_100'])

    def test_high_signal_does_not_disappear_in_mean(self):
        r = evaluer_signaux_admet({'DILI': 0.95, 'hERG': 0.01,
                                   'AMES': 0.01, 'ClinTox': 0.01,
                                   'Carcinogens_Lagunin': 0.01})
        self.assertEqual(len(r['signaux_modeles_eleves']), 1)
        self.assertEqual(r['signaux_modeles_eleves'][0]['endpoint'], 'DILI')

    def test_different_coverage_not_comparable(self):
        a = evaluer_signaux_admet({'DILI': 0.2})
        b = evaluer_signaux_admet({'DILI': 0.2, 'AMES': 0.2})
        self.assertFalse(comparaison_admissible(a, b)[0])

    def test_same_coverage_only_model_comparison(self):
        a = evaluer_signaux_admet({'DILI': 0.2})
        b = evaluer_signaux_admet({'DILI': 0.8})
        ok, note = comparaison_admissible(a, b)
        self.assertTrue(ok)
        self.assertIn('modèles', note)

    def test_metabolites_non_confirmes_signales_sans_penaliser_score(self):
        admet = {'DILI': 0.2}
        base = evaluer_signaux_admet(admet)
        with_metabolite = evaluer_signaux_admet(admet, [
            {'nom': 'M1', 'smiles': 'CCO', 'alertes_structurales': [
                {'label': 'Époxyde', 'severity': 3}]},
            {'nom': 'M2', 'smiles': 'CCN', 'alertes_structurales': []},
        ])
        self.assertEqual(base['indice_favorabilite_in_silico_100'],
                         with_metabolite['indice_favorabilite_in_silico_100'])
        self.assertEqual(len(with_metabolite['candidats_metaboliques_avec_motif']), 1)
        self.assertEqual(with_metabolite['candidats_metaboliques_avec_motif'][0]['motif'], 'Époxyde')


if __name__ == '__main__':
    unittest.main()
