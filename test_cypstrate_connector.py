import unittest
from unittest.mock import patch
from cypstrate_connector import _interpret, get_job


class TestCypstrate(unittest.TestCase):
    def test_example_caffeine(self):
        sample = {"input_smiles":"CN1C=NC2=C1C(=O)N(C)C(=O)N2C",
                  "prediction_1a2":"Substrate", "prediction_2b6":"No prediction",
                  "prediction_2c19":"Non-substrate", "neighbor_1a2":1}
        rows = _interpret(sample)["predictions"]
        self.assertEqual(len(rows), 9)
        by = {row['enzyme']: row for row in rows}
        self.assertEqual(by['CYP1A2']['interpretation'], 'substrat prédit')
        self.assertEqual(by['CYP2B6']['interpretation'], 'aucune prédiction')
        self.assertEqual(by['CYP2C19']['interpretation'], 'non-substrat prédit')
        self.assertEqual(by['CYP1A2']['neighbor'], 1)

    @patch('cypstrate_connector._fetch')
    def test_serializing_can_have_results(self, fetch):
        fetch.side_effect = [
            {'status': 'serializing'},
            {'results': [{'input_smiles': 'C', 'prediction_1a2': 'Substrate'}]}
        ]
        result = get_job('39304f14-d115-44e5-b593-90fc1c0c27de')
        self.assertEqual(result['statut_serveur'], 'serializing')
        self.assertTrue(result['resultats_disponibles'])
        self.assertEqual(result['resultats'][0]['predictions'][0]['enzyme'], 'CYP1A2')
        self.assertEqual(fetch.call_count, 2)


if __name__ == '__main__':
    unittest.main()
