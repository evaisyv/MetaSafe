import unittest
from unittest.mock import patch
from metabolites_principaux import prioritiser, canonical, CARBAMAZEPINE, CARBAMAZEPINE_EPOXIDE, MAX_METABOLITES

class TestPrioritaires(unittest.TestCase):
 def test_parent_invalid(self):
  with self.assertRaises(ValueError):prioritiser('not-a-smiles', [])
 def test_parent_not_metabolite(self):
  out=prioritiser('CCO',[{'canonical_smiles':'OCC','sources':['SyGMa']}])
  self.assertEqual(out['principaux'],[])
 def test_important_metabolite_even_without_prediction(self):
  out=prioritiser(CARBAMAZEPINE,[])
  self.assertEqual(len(out['principaux']),1)
  self.assertEqual(out['principaux'][0]['nom'],'Carbamazépine-10,11-époxyde')
  self.assertEqual(out['principaux'][0]['sources_modeles'],[])
 def test_deduplicate_predicted_and_documented(self):
  out=prioritiser(CARBAMAZEPINE,[{'smiles':CARBAMAZEPINE_EPOXIDE,'sources':['GLORYx','SyGMa']}])
  self.assertEqual(len(out['principaux']),1)
  self.assertEqual(out['principaux'][0]['nb_sources'],2)
 def test_limit_four(self):
  inputs=[{'smiles':s,'sources':['SyGMa']} for s in ('CCO','CCN','CCC','COC','CCCO','CCCN','CCCl')]
  self.assertEqual(len(prioritiser('c1ccccc1',inputs)['principaux']),MAX_METABOLITES)
 def test_alert_priority_not_formation(self):
  out=prioritiser('c1ccccc1',[{'smiles':'CCO','sources':['SyGMa']}])
  self.assertIn('aucune fréquence',out['principaux'][0]['explication_priorite'])
 def test_other_parent_not_inherits_carbamazepine(self):
  self.assertEqual(prioritiser('CCO',[])['nombre_documentes'],0)
 def test_invalid_structure_ignored(self):
  self.assertEqual(prioritiser('CCO',[{'smiles':'bad['}])['candidats_ecartes'],1)
 def test_stereoisomers_not_merged(self):
  rows=[{'smiles':'N[C@@H](C)C(=O)O'},{'smiles':'N[C@H](C)C(=O)O'}]
  self.assertEqual(prioritiser('CCO',rows)['total_candidats_uniques'],2)
 def test_stable_sources(self):
  out=prioritiser('CCO',[{'smiles':'CCN','sources':['SyGMa','GLORYx','Fake'],
                     'evidence':[{'source':'GLORYx','score':.3,'reaction':'x'}]}])
  self.assertEqual(len(out['principaux'][0]['sources_modeles']),2)
  self.assertEqual(out['principaux'][0]['details_modeles'][0]['score'],.3)


class TestEndpoint(unittest.TestCase):
 def test_toxicity_uses_real_function_and_does_not_invent_clinical_risk(self):
  import sys, types
  from metabolites_principaux import toxicite_api, ToxicityInput
  fake=types.ModuleType('app')
  fake.admet_ai=lambda s:{'DILI':0.4,'AMES':0.2,'Solubility':5.0}
  with patch.dict(sys.modules,{'app':fake}):
   ans=toxicite_api(ToxicityInput(metabolite_smiles='CCN'))
  self.assertEqual(ans['statut'],'ok')
  self.assertEqual(ans['endpoints_bruts'],{'DILI':0.4,'AMES':0.2})
  self.assertNotIn('score_securite',ans)
 def test_empty_toxicity_is_unknown(self):
  import sys, types
  from metabolites_principaux import toxicite_api, ToxicityInput
  fake=types.ModuleType('app');fake.admet_ai=lambda s:{}
  with patch.dict(sys.modules,{'app':fake}):
   ans=toxicite_api(ToxicityInput(metabolite_smiles='CCN'))
  self.assertEqual(ans['statut'],'indisponible')
 def test_install_patch_is_idempotent(self):
  from installer_metabolites_principaux import patch_html,patch_app
  s="app.mount('/', StaticFiles(directory=ROOT,html=True))"
  t='''</head>\nfunction fusionMergeMetabolites(){fetch('/api/fusion-v3/metabolites');const bt=$('#btResult');if(bt)bt.hidden=false;}\n$('#btWebRetry').addEventListener('click',()=>{if(last)startBioTransformerWeb(last.identite.smiles,analysisEpoch);});'''
  self.assertEqual(patch_app(patch_app(s)),patch_app(s))
  self.assertEqual(patch_html(patch_html(t)),patch_html(t))

if __name__=='__main__':unittest.main()
