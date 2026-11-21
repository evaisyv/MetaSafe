#!/usr/bin/env python3
"""Tests du correctif : python3 -m unittest -v test_metabolites_score_clairs.py"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from installer_metabolites_score_clairs import (
    METAB_MARK, SCORE_MARK, VersionIncompatible,
    install, patch_metabolites, patch_score,
)

REFERENCE = Path(__file__).resolve().parents[1] / 'metasafe_debug_metab'
METAB = REFERENCE / 'principaux_extracted/public/metabolites_principaux_ui.js'
SCORE = REFERENCE / 'auto_rcp_extracted/mise_a_jour_score_rcp/score_clinique_ui.js'


class InterpretationTests(unittest.TestCase):
    def require_sources(self):
        if not METAB.is_file() or not SCORE.is_file():
            self.skipTest('Sources historiques absentes ; vérifier les fichiers installés dans le projet.')
        return METAB.read_text(encoding='utf-8'), SCORE.read_text(encoding='utf-8')

    def test_metabolite_texte_et_dedoublement(self):
        met, _ = self.require_sources()
        modified = patch_metabolites(met)
        self.assertIn(METAB_MARK,modified)
        self.assertIn('Mutagénicité (test Ames)',modified)
        self.assertIn('Toxicité réellement démontrée chez l’humain',modified)
        self.assertIn('indice de classement SyGMa',modified)
        self.assertNotIn('target.innerHTML=ep.length?',modified)
        self.assertEqual(modified,patch_metabolites(modified))

    def test_score_raisons_de_blocage_et_idempotence(self):
        _, score = self.require_sources()
        modified = patch_score(score)
        self.assertIn(SCORE_MARK,modified)
        self.assertIn('Couverture clinique',modified)
        self.assertIn('Effet indésirable clinique qualifié',modified)
        self.assertIn('raisons_non_evaluees',modified)
        self.assertEqual(modified,patch_score(modified))

    def test_source_incompatible_echoue_sans_ecriture(self):
        with self.assertRaises(VersionIncompatible):
            patch_metabolites('window.MetaSafeMetabolitesPrincipaux={mount,refresh};')
        with self.assertRaises(VersionIncompatible):
            patch_score('function scoreBox(score){}')

    def test_installation_backup_et_no_backend(self):
        met, score = self.require_sources()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'public').mkdir()
            (root/'public'/'metabolites_principaux_ui.js').write_text(met,encoding='utf-8')
            (root/'public'/'score_clinique_ui.js').write_text(score,encoding='utf-8')
            backend=root/'app.py'
            backend.write_text('# backend ne pas modifier\n',encoding='utf-8')
            result=install(root)
            self.assertIn('Interpretation installee',result)
            self.assertEqual(backend.read_text(encoding='utf-8'),'# backend ne pas modifier\n')
            self.assertEqual(len(list(root.glob('sauvegarde_avant_interpretation_metabolites_score_*'))),1)
            self.assertIn('déjà installé',install(root))

    @unittest.skipUnless(shutil.which('node'),'Node.js requis pour tests de rendu')
    def test_exemple_sygma_admet_et_score_couverture(self):
        met, score = self.require_sources()
        met=patch_metabolites(met).replace(
            'window.MetaSafeMetabolitesPrincipaux={mount,refresh};',
            'window.MetaSafeMetabolitesPrincipaux={mount,refresh,interpretToxicity};')
        score=patch_score(score).replace(
            'window.MetaSafeScoreCliniqueUI={render};',
            'window.MetaSafeScoreCliniqueUI={render,scoreBlockers};')
        with tempfile.TemporaryDirectory() as tmp:
            m=Path(tmp)/'met.js'; s=Path(tmp)/'score.js'
            m.write_text(met,encoding='utf-8')
            s.write_text(score,encoding='utf-8')
            runner=r"""
const assert=require('node:assert/strict');
global.window={};global.document={addEventListener(){}};
require(process.argv[1]);
require(process.argv[2]);
const html=window.MetaSafeMetabolitesPrincipaux.interpretToxicity({
 endpoints_bruts:{AMES:0.3427,Carcinogens_Lagunin:0.0605,ClinTox:0.1621,DILI:0.3631,hERG:0.4212}
});
assert.match(html,/Aucun signal positif à 0,50, mais 1 résultat/);
assert.match(html,/Proche du seuil indicatif/);
assert.match(html,/non déterminée par ces prédictions/);
assert.doesNotMatch(html,/Métabolite sûr/);
const blocked=window.MetaSafeScoreCliniqueUI.scoreBlockers({
 score_securite_100:null,couverture_pct:20,scenario:'A',
 composantes:[
 {critere:'interactions_cliniques',poids:20,etat:'evalue'},
 {critere:'evenements_cliniques',poids:35,etat:'absent'}
 ]});
assert.match(blocked,/20 \/ 70 points requis/);
assert.match(blocked,/20 \/ 55 points requis/);
assert.match(blocked,/qualifié : <strong>non/);
assert.equal(window.MetaSafeScoreCliniqueUI.scoreBlockers({score_securite_100:75}), '');
"""
            test=subprocess.run(['node','-e',runner,str(m),str(s)],
                                capture_output=True,text=True,check=False)
            self.assertEqual(test.returncode,0,test.stderr)


if __name__=='__main__':
    unittest.main()
