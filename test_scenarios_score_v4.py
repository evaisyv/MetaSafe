import unittest
from unittest.mock import patch
from types import SimpleNamespace
import sys
from pathlib import Path

import pharma_safety_score_enrich as en
import pharma_safety_auto_rcp as rcp


class TestScoreV4(unittest.TestCase):
    def setUp(self):
        en._CONTEXT.clear()

    def test_context_same_structure_and_name(self):
        en.remember('CCO','Ethanol',{'scenario':'A'})
        self.assertEqual(en.context('OCC','ETHANOL'), {'scenario':'A'})

    def test_context_not_other_name(self):
        en.remember('CCO','Ethanol',{'scenario':'A'})
        self.assertIsNone(en.context('CCO','Methanol'))

    def test_rcp_contains_51_json(self):
        doc={'sections':[{'id':'5.1','contenu':'<p>Inhibiteur de la recapture de sérotonine. Effet pharmaceutique.</p>'},
                         {'id':'4.8','contenu':'<p>Nausées et céphalées.</p>'}]}
        self.assertIn('Inhibiteur',rcp._sections(doc)['5.1'])

    def test_rcp_contains_51_html(self):
        html='<html><body><h2>Résumé des caractéristiques du produit</h2>' \
             '<h3>4.3. Contre-indications</h3><p>Hypersensibilité aux substances. Revoir la liste.</p>' \
             '<h3>4.4. Mises en garde</h3><p>Les ISRS peuvent provoquer un risque hémorragique chez les patients, avec mesures de surveillance.</p>' \
             '<h3>4.8. Effets indésirables</h3><p>Nausées et céphalées fréquentes dans les essais et le suivi, avec une fréquence variable dans les populations concernées.</p>' \
             '<h3>5.1. Propriétés pharmacodynamiques</h3><p>Inhibiteur sélectif de la recapture de la sérotonine (ISRS), famille pharmacologique reconnue.</p>' \
             '<div>'+'B'*500+'</div></body></html>'
        sections=rcp._official_sections(html)
        self.assertIn('5.1', sections)
        self.assertIn('4.8',sections)

    def test_classe_explicit_and_moa(self):
        ev,reason=en._class_signal({'5.1':'Inhibiteur sélectif de recapture de sérotonine',
            '4.4':'Les ISRS augmentent le risque de syndrome sérotoninergique grave.'},'source RCP')
        self.assertIsNone(reason)
        self.assertEqual(ev['niveau'],'eleve_documente')

    def test_no_class_inferred_from_target_only(self):
        ev,reason=en._class_signal({'5.1':'Inhibiteur de kinase EGFR',
            '4.4':'La molécule peut provoquer des nausées.'},'source RCP')
        self.assertIsNone(ev)
        self.assertTrue(reason)

    def test_selectivity_requires_three_same_assay(self):
        record={'selectivite':{
            'sur_cible':[{'essai':'CHEMBL90','type':'IC50','valeur_nm':10,'cible_id':'A'}],
            'autres_cibles':[{'essai':'CHEMBL90','type':'IC50','valeur_nm':200,'cible_id':'B'},
                             {'essai':'CHEMBL90','type':'IC50','valeur_nm':300,'cible_id':'C'},
                             {'essai':'CHEMBL90','type':'IC50','valeur_nm':400,'cible_id':'D'}]}}
        ev, reason=en._selectivity_evidence(record)
        self.assertEqual(ev['nb_autres_cibles_testees'],3)
        self.assertEqual(ev['ratio_selectivite'],20)

    def test_selectivity_does_not_mix_assays(self):
        record={'selectivite':{'sur_cible':[{'essai':'CHEMBL10','type':'IC50','valeur_nm':10,'cible_id':'A'}],
            'autres_cibles':[{'essai':'CHEMBL11','type':'IC50','valeur_nm':100,'cible_id':str(n)} for n in range(7)]}}
        ev, reason=en._selectivity_evidence(record)
        self.assertIsNone(ev)
        self.assertIn('comparables',reason)

    def test_admet_from_server_cache_has_two_endpoints(self):
        with patch.object(en,'_cached_admet',return_value={'hERG':0.3,'AMES':0.9,'LogP':4.3}):
            ev,reason=en._admet_evidence('CCO','ethanol')
        self.assertEqual(len(ev['endpoints']),2)
        self.assertNotIn('LogP', [x['nom'] for x in ev['endpoints']])
        self.assertIsNone(reason)

    def test_no_admet_not_zero_risk(self):
        with patch.object(en,'_cached_admet',return_value={}):
            ev,reason=en._admet_evidence('CCO','ethanol')
        self.assertIsNone(ev)

    def test_auto_score_scenario_a_even_if_chembl_classified_b(self):
        source='https://base-donnees-publique.medicaments.gouv.fr/medicament/60683198/extrait'
        package={'sections':{'4.3':'Ce médicament est contre-indiqué en cas de hypersensibilité.',
                             '4.4':'Les ISRS peuvent entraîner un risque hémorragique grave.',
                             '4.5':'Associations contre-indiquées avec certaines classes.',
                             '4.8':'Fréquent : nausées, rare : convulsions.',
                             '5.1':'Inhibiteur sélectif de la recapture de la sérotonine.'},
                 'specialite':{'cis':'60683198','elementPharmaceutique':'Sertraline 50 mg',
                               'etatComercialisation':'Commercialisée'},
                 'document':{'miseAJour':'2026-01-01'},'url':source}
        with patch.object(rcp,'find_rcp',return_value=package),\
             patch.object(en,'_cached_admet',return_value={'hERG':0.3,'AMES':0.2}):
            result=rcp.compute(rcp.ScoreRequest(name='sertraline',smiles='CCO',scenario='B',
                    reference_name='SERTRALINE HYDROCHLORIDE',reference_id='CHEMBL123',similarity_pct=82))
        self.assertEqual(result['scenario_clinique'],'A')
        self.assertEqual(result['scenarios_precedents'],'B')
        self.assertTrue(result['rcp']['extrait_51'])
        self.assertEqual(result['scenario'],'A')
        comp={x['critere']:x for x in result['composantes']}
        self.assertEqual(comp['toxicite_predite']['etat'],'evalue')
        self.assertEqual(comp['risque_cible_classe']['etat'],'evalue')
        self.assertIn(result['statut'],('direct_documente','non_calculable'))

    def test_source_unavailable_remains_unavailable(self):
        with patch.object(rcp,'find_rcp',side_effect=rcp.RCPUnavailable('test 404')):
            result=rcp.compute(rcp.ScoreRequest(name='sertraline',smiles='CCO',scenario='C'))
        self.assertEqual(result['statut'],'source_indisponible')
        self.assertIsNone(result['score_securite_100'])


if __name__=='__main__':unittest.main()
