"""Tests unitaires du correctif CYPstrate, sans appel réseau."""
import unittest
from unittest.mock import patch
from cypstrate_connector import _interpret, get_job

JOB = '39304f14-d115-44e5-b593-90fc1c0c27de'

class TestCypstrateCorrectif(unittest.TestCase):
    @patch('cypstrate_connector._fetch')
    def test_nerdd_data_serializing(self, fetch):
        fetch.side_effect = [
            {'status':'serializing','num_entries_processed':1},
            {'data': [{'input_smiles':'CN1C=NC2=C1C(=O)N(C)C(=O)N2C',
                       'prediction_1a2':'Substrate',
                       'prediction_2c19':'Non-substrate',
                       'prediction_2b6':'No prediction'}],
             'job': {'status':'serializing'},
             'pagination': {'is_incomplete': False}}
        ]
        result = get_job(JOB)
        self.assertTrue(result['resultats_disponibles'])
        self.assertEqual(result['statut_serveur'], 'serializing')
        self.assertEqual(len(result['resultats']),1)
        predictions = result['resultats'][0]['predictions']
        self.assertEqual(len(predictions),9)
        self.assertEqual(predictions[0]['interpretation'],'substrat prédit')
        self.assertEqual(fetch.call_count,2)

    @patch('cypstrate_connector._fetch')
    def test_data_empty_does_not_fabricate_results(self, fetch):
        fetch.side_effect = [{'status':'queued'},{'data':[],'pagination':{'is_incomplete': True}}]
        self.assertFalse(get_job(JOB)['resultats_disponibles'])

    @patch('cypstrate_connector._fetch')
    def test_legacy_results_envelope(self, fetch):
        fetch.side_effect = [{'status':'completed'},{'results':[{'prediction_3a4':'Substrate'}]}]
        self.assertTrue(get_job(JOB)['resultats_disponibles'])

if __name__ == '__main__':
    unittest.main()
