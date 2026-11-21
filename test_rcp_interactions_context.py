#!/usr/bin/env python3
"""Tests hors réseau du correctif documentaire RCP 4.5."""
from __future__ import annotations

import ast
import importlib.util
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from installer_rcp_interactions_context import (
    BACKEND_MARK, FRONTEND_MARK, IncompatibleSource,
    install, patch_backend, patch_frontend,
)
from rcp_interactions_documentees import qualifier_rcp_45, _norm


REF=Path(__file__).resolve().parents[1]/'metasafe_debug_metab'
BACKEND=REF/'sertraline_extracted/mise_a_jour_rcp_robuste/pharma_safety_auto_rcp.py'
FRONTEND=REF/'auto_rcp_extracted/mise_a_jour_score_rcp/score_clinique_ui.js'
SCORER=REF/'score_extracted/fichiers_score/scoring_securite_clinique.py'


class TestRcpInterContext(unittest.TestCase):
    def test_paracetamol_passage_narratif_qualifie(self):
        section=(
            'Interactions pharmacodynamiques. '
            'Des études ont montré que l’effet de la warfarine pouvait être renforcé '
            'lors d’un traitement au paracétamol. '
            'Des doses uniques normales ne sont pas réputées avoir d’effet. '
            'Le probénécide entraîne une diminution de moitié de la clairance du paracétamol.'
        )
        data=qualifier_rcp_45(section)
        self.assertEqual(data['niveau'],'a_prendre_en_compte')
        self.assertIn('non réglementaire',data['mode'])
        self.assertTrue(any('warfarine' in x for x in data['passages']))

    def test_categories_explicitement_qualifiees(self):
        self.assertEqual(qualifier_rcp_45(
            'Associations contre-indiquées : IMAO ; usage concomitant interdit.' 
        )['niveau'],'contre_indication')
        self.assertEqual(qualifier_rcp_45(
            'Associations faisant l’objet de précautions d’emploi : anticoagulants.'
        )['niveau'],'precaution_emploi')

    def test_absence_de_donnees_ne_devient_pas_securite(self):
        self.assertIsNone(qualifier_rcp_45('Aucune interaction clinique significative n’a été identifiée.'))
        self.assertIsNone(qualifier_rcp_45('Interactions pharmacodynamiques. Les études sont limitées.'))
        self.assertIsNone(qualifier_rcp_45(''))

    def test_un_medoc_cite_sans_effet_ne_genere_pas_signal(self):
        self.assertIsNone(qualifier_rcp_45(
            'Les traitements par warfarine ont été étudiés. Aucune variation clinique '
            'n’a été observée dans les études disponibles.'
        ))

    def _reference(self):
        if not BACKEND.is_file() or not FRONTEND.is_file():
            self.skipTest('Références historiques indisponibles.')
        return BACKEND.read_text(encoding='utf-8'), FRONTEND.read_text(encoding='utf-8')

    def test_patch_idempotent_et_pas_de_regression(self):
        a,b=self._reference()
        updated_a=patch_backend(a)
        updated_b=patch_frontend(b)
        self.assertIn(BACKEND_MARK,updated_a)
        self.assertIn(FRONTEND_MARK,updated_b)
        self.assertEqual(updated_a,patch_backend(updated_a))
        self.assertEqual(updated_b,patch_frontend(updated_b))
        self.assertIn('evaluer_securite_clinique',updated_a)
        self.assertIn('scoreBox(res)',updated_b)

    def test_panneau_compatible_v4(self):
        a,b=self._reference()
        updated_a=patch_backend(a)
        updated_b=patch_frontend(b)
        self.assertIsNotNone(ast.parse(updated_a))
        if shutil.which('node'):
            with tempfile.TemporaryDirectory() as tmp:
                js=Path(tmp)/'score.js'
                js.write_text(updated_b,encoding='utf-8')
                check=subprocess.run(['node','--check',str(js)],
                                     capture_output=True,text=True,check=False)
                self.assertEqual(check.returncode,0,check.stderr)

    def test_calcul_80_points_si_interaction_rcp_45_documentee(self):
        if not SCORER.is_file():
            self.skipTest('Barème historique indisponible.')
        a,_=self._reference()
        tree=ast.parse(patch_backend(a))
        f=next(x for x in tree.body if isinstance(x,ast.FunctionDef)
               and x.name=='extract_rcp_evidence')
        isolated=ast.Module(body=[f],type_ignores=[])
        scope={
            '_norm':_norm,
            '_adverse':lambda s:[{'terme':'Effet fictif','gravite':'modere',
                                   'frequence':'frequent','extrait':'Exemple de test'}],
        }
        exec(compile(isolated,'<rcp_test>','exec'),scope)
        pack={
            'sections':{
                '4.3':'Hypersensibilité connue à la substance.',
                '4.4':'Surveillance clinique recommandée.',
                '4.5':'L’effet de la warfarine pouvait être renforcé lors du traitement.',
                '4.8':'Événements documentés dans le RCP.',
            },
            'specialite':{'cis':'67017786','elementPharmaceutique':'FICTIF'},
            'document':{'source':'BDPM officielle · page HTML','miseAJour':'TEST'},
            'url':'https://base-donnees-publique.medicaments.gouv.fr/medicament/67017786/extrait',
        }
        evidence,meta=scope['extract_rcp_evidence'](pack)
        self.assertEqual(evidence['interactions_cliniques']['niveaux'],['a_prendre_en_compte'])
        self.assertEqual(meta['interaction_rcp_45']['rubrique'],'4.5')

        spec=importlib.util.spec_from_file_location('score_ancien',SCORER)
        module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        evidence['toxicite_predite']={
            'source':'Modèle fictif','preuve':'modele',
            'endpoints':[
                {'nom':'AMES','score':0.3,'probabilite_evenement_adverse_verifiee':True},
                {'nom':'DILI','score':0.4,'probabilite_evenement_adverse_verifiee':True},
            ],
        }
        score=module.evaluer_securite_clinique('A',evidence)
        self.assertEqual(score['couverture_pct'],80)
        self.assertIsNotNone(score['score_securite_100'])

    def test_sauvegarde_et_installation(self):
        a,b=self._reference()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'public').mkdir()
            (root/'pharma_safety_auto_rcp.py').write_text(a,encoding='utf-8')
            (root/'public'/'score_clinique_ui.js').write_text(b,encoding='utf-8')
            result=install(root)
            self.assertIn('installé',result)
            self.assertTrue((root/'rcp_interactions_documentees.py').is_file())
            self.assertEqual(len(list(root.glob('sauvegarde_avant_rcp_interactions_*'))),1)
            self.assertIn('déjà installé',install(root))

    def test_source_non_reconnue_arret(self):
        with self.assertRaises(IncompatibleSource):
            patch_backend('def extract_rcp_evidence(): return {}')


if __name__=='__main__':
    unittest.main()
