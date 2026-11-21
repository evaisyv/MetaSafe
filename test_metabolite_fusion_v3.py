import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from metabolite_fusion_v3 import fuse_models, router


class FusionTests(unittest.TestCase):
    def test_two_sources_same_structure_and_scores(self):
        result=fuse_models('CCO',
            [{'smiles':'OC(C)=O','reaction':'Oxydation','score':0.7,'rank':2}],
            [{'smiles':'CC(=O)O','voie':'phase I oxydation','score_regles':0.42}])
        self.assertEqual(result['count'],1)
        self.assertEqual(result['plusieurs_modeles'],1)
        card=result['cards'][0]
        self.assertEqual(card['sources'],['GLORYx','SyGMa'])
        self.assertEqual(len(card['evidence']),2)
        self.assertEqual({x['source']:x['score'] for x in card['evidence']},
                         {'GLORYx':0.7,'SyGMa':0.42})

    def test_parent_and_invalid_ignored(self):
        result=fuse_models('CCO',[{'smiles':'OCC'},{'smiles':'not::a::smiles'},
                                  {'smiles':'CC=O'}],[])
        self.assertEqual(result['count'],1)
        self.assertEqual(result['rejets']['molecule_parent'],1)
        self.assertEqual(result['rejets']['structure_invalide_ou_absente'],1)

    def test_stereoisomers_stay_distinct(self):
        result=fuse_models('CCO',[{'smiles':'F[C@H](Cl)Br'}],
                                [{'smiles':'F[C@@H](Cl)Br'}])
        self.assertEqual(result['count'],2)
        self.assertEqual(result['plusieurs_modeles'],0)

    def test_bad_parent_rejected(self):
        with self.assertRaises(ValueError):
            fuse_models('not_smiles',[],[])

    def test_route(self):
        app=FastAPI();app.include_router(router)
        client=TestClient(app)
        r=client.post('/api/fusion-v3/metabolites',json={
            'parent_smiles':'CCO','sygma':[{'smiles':'CC=O','score_regles':0.7}]})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['cards'][0]['sources'],['SyGMa'])

    def test_no_parent_route(self):
        app=FastAPI();app.include_router(router)
        r=TestClient(app).post('/api/fusion-v3/metabolites',json={'parent_smiles':'invalid'})
        self.assertEqual(r.status_code,422)


if __name__=='__main__':unittest.main()
