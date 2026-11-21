import json
import unittest
from unittest.mock import patch, MagicMock
from fastapi import HTTPException
import sygma_connector

class SygmaConnectorTests(unittest.TestCase):
    def test_status_local(self):
        result = sygma_connector.status()
        self.assertIn('installe', result)
        self.assertIn('aucun transfert', result['methode'])

    @patch('sygma_connector.subprocess.run')
    @patch('sygma_connector.importlib.util.find_spec', return_value=object())
    def test_parse_results(self, _, run):
        run.return_value = MagicMock(returncode=0, stdout=json.dumps({'metabolites':[{'smiles':'CO','score_regles':0.32}], 'total_uniques':1}))
        data = sygma_connector.predict(sygma_connector.Request(smiles='CCO'))
        self.assertEqual(data['total_uniques'], 1)
        self.assertEqual(data['metabolites'][0]['smiles'], 'CO')
        self.assertIn('exploratoire', data['utilisation'])

    @patch('sygma_connector.importlib.util.find_spec', return_value=None)
    def test_without_installed_package(self, _):
        with self.assertRaises(HTTPException) as ex:
            sygma_connector.predict(sygma_connector.Request(smiles='CCO'))
        self.assertEqual(ex.exception.status_code,503)

    @patch('sygma_connector.subprocess.run')
    @patch('sygma_connector.importlib.util.find_spec', return_value=object())
    def test_timeout(self, _, run):
        import subprocess
        run.side_effect = subprocess.TimeoutExpired('sygma_worker', 35)
        with self.assertRaises(HTTPException) as ex:
            sygma_connector.predict(sygma_connector.Request(smiles='CCO'))
        self.assertEqual(ex.exception.status_code,504)


class SygmaWorkerTests(unittest.TestCase):
    def test_dedup_and_remove_parent(self):
        import sys
        from types import SimpleNamespace
        from rdkit import Chem
        import sygma_worker
        class Tree:
            def calc_scores(self): pass
            def to_list(self, filter_small_fragments=True):
                return [
                    {'SyGMa_metabolite':Chem.MolFromSmiles('CCO'), 'SyGMa_score':1},
                    {'SyGMa_metabolite':Chem.MolFromSmiles('CO'), 'SyGMa_score':0.3,'SyGMa_pathway':'test'},
                    {'SyGMa_metabolite':Chem.MolFromSmiles('CO'), 'SyGMa_score':0.3},
                ]
        class Scenario:
            def __init__(self, spec): pass
            def run(self, mol): return Tree()
        fake=SimpleNamespace(Scenario=Scenario, ruleset={'phase1':'p1','phase2':'p2'})
        with patch.dict(sys.modules, {'sygma':fake}):
            result=sygma_worker.compute('CCO')
        self.assertEqual(result['total_uniques'],1)
        self.assertEqual(result['metabolites'][0]['smiles'],'CO')
        self.assertEqual(result['metabolites'][0]['voie'],'test')

if __name__=='__main__':unittest.main()
