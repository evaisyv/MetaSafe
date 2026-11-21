#!/usr/bin/env python3
"""Tests : python3 -m unittest -v test_score_sur_couverture.py"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from installer_score_sur_couverture import (
    ENGINE_MARK, UI_MARK, SourceIncompatible, install, patch_engine, patch_ui,
)

HERE = Path(__file__).resolve().parent
HISTORY = HERE.parent / "metasafe_debug_metab"
ENGINE_CANDIDATES = (
    HERE / "scoring_securite_clinique.py",
    HISTORY / "score_extracted/fichiers_score/scoring_securite_clinique.py",
)
UI_CANDIDATES = (
    HERE / "public/score_clinique_ui.js",
    HISTORY / "auto_rcp_extracted/mise_a_jour_score_rcp/score_clinique_ui.js",
)


def first(candidates: tuple[Path, ...]) -> str:
    for path in candidates:
        if path.is_file():
            return path.read_text(encoding="utf-8")
    raise FileNotFoundError("Ajouter ce test dans le dossier MetaSafe contenant le code source.")


def evaluate_engine():
    namespace = {"__name__": "score_clinique_test"}
    src = patch_engine(first(ENGINE_CANDIDATES))
    exec(compile(src, "<score_test>", "exec"), namespace)
    return namespace["evaluer_securite_clinique"]


def example_data() -> dict:
    return {
        "evenements_cliniques": {
            "source": "RCP officiel, §4.8", "preuve": "directe",
            "evenements": [{"terme": "Effet grave", "gravite": "potentiellement_fatal",
                            "frequence": "tres_rare"}],
        },
        "contre_indications_precautions": {
            "source": "RCP officiel, §4.3 et §4.4", "preuve": "directe",
            "signaux": ["contre_indication_population"],
        },
        "toxicite_predite": {
            "source": "ADMET-AI, modèle exploratoire", "preuve": "modele",
            "endpoints": [
                {"nom": "dili", "score": .4408, "probabilite_evenement_adverse_verifiee": True},
                {"nom": "herg", "score": .4408, "probabilite_evenement_adverse_verifiee": True},
            ],
        },
    }


class ScoreCoverageTests(unittest.TestCase):
    def test_paracetamol_like_60_coverage(self):
        result = evaluate_engine()("A", example_data())
        self.assertEqual(result["statut"], "direct_documente")
        self.assertEqual(result["couverture_pct"], 60)
        self.assertEqual(result["score_sur_couverture_points"], 12.55)
        self.assertEqual(result["score_sur_couverture_max"], 60)
        self.assertEqual(result["score_normalise_indicatif_pct"], 20.9)
        self.assertEqual(result["score_securite_100"], 20.9)  # Champ legacy.
        self.assertEqual(result["qualite_preuves_pct"], 57)
        self.assertEqual(len([r for r in result["composantes"] if r["etat"] == "evalue"]), 3)

    def test_sans_donnees_cliniques_score_non_calcule(self):
        value = evaluate_engine()
        only_model = {"toxicite_predite": example_data()["toxicite_predite"]}
        result = value("A", only_model)
        self.assertEqual(result["couverture_pct"], 5)
        self.assertEqual(result["statut"], "non_calculable")
        self.assertIsNone(result["score_sur_couverture_points"])
        self.assertIsNone(result["score_securite_100"])

    def test_sans_effet_indesirable_score_non_calcule(self):
        value = evaluate_engine()
        data = example_data()
        data.pop("evenements_cliniques")
        result = value("A", data)
        self.assertEqual(result["statut"], "non_calculable")
        self.assertIsNone(result["score_sur_couverture_max"])

    def test_alerte_patient_et_retrait_prioritaires(self):
        value = evaluate_engine()
        result = value("A", example_data(), contre_indications_applicables=["CI dans ce profil"])
        self.assertEqual(result["statut"], "contre_indication_ou_interaction_applicable")
        self.assertIsNone(result["score_sur_couverture_points"])
        data = example_data()
        data["contre_indications_precautions"]["signaux"] = ["retrait_pour_securite"]
        result = value("A", data)
        self.assertEqual(result["statut"], "alerte_reglementaire_critique")
        self.assertIsNone(result["score_sur_couverture_points"])

    def test_analogue_b_extrapolation_et_c_cible_sans_score(self):
        value = evaluate_engine()
        result = value("B", example_data(), similarite_analogue=.70, identifiant_analogue="CHEMBL1")
        self.assertEqual(result["statut"], "extrapole_analogue")
        self.assertEqual(result["score_sur_couverture_max"], 60)
        self.assertTrue(any("EXTRAPOLATION" in x for x in result["avertissements"]))
        target = value("C", example_data())
        self.assertEqual(target["statut"], "profil_cible_sans_score")
        self.assertIsNone(target["score_sur_couverture_points"])

    def test_idempotence_and_refusal(self):
        engine = patch_engine(first(ENGINE_CANDIDATES))
        ui = patch_ui(first(UI_CANDIDATES))
        self.assertIn(ENGINE_MARK, engine)
        self.assertIn(UI_MARK, ui)
        self.assertEqual(patch_engine(engine), engine)
        self.assertEqual(patch_ui(ui), ui)
        with self.assertRaises(SourceIncompatible):
            patch_engine("# unrelated application")
        with self.assertRaises(SourceIncompatible):
            patch_ui("function scoreBox(score){}")

    def test_installer_backup_and_idempotence(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "public").mkdir()
            (root / "scoring_securite_clinique.py").write_text(first(ENGINE_CANDIDATES), encoding="utf-8")
            (root / "public/score_clinique_ui.js").write_text(first(UI_CANDIDATES), encoding="utf-8")
            other = root / "app.py"
            other.write_text("# non modifié\n", encoding="utf-8")
            self.assertIn("installé", install(root))
            self.assertIn("déjà installé", install(root))
            self.assertEqual(other.read_text(encoding="utf-8"), "# non modifié\n")
            backups = list(root.glob("sauvegarde_avant_score_couverture_*"))
            self.assertEqual(len(backups), 1)
            self.assertTrue((backups[0] / "scoring_securite_clinique.py").is_file())
            self.assertTrue((backups[0] / "public/score_clinique_ui.js").is_file())

    @unittest.skipUnless(shutil.which("node"), "Node.js requis")
    def test_lecture_ui_sur_60_et_diagnostic_sans_70(self):
        src = first(UI_CANDIDATES)
        current = HERE.parent / "metasafe_metabolites_clairs"
        sys.path.insert(0, str(current))
        try:
            from installer_metabolites_score_clairs import patch_score
        finally:
            sys.path.remove(str(current))
        ui = patch_ui(patch_score(src))
        self.assertNotIn("'Couverture totale',coverage,70", ui)
        self.assertIn("Pourquoi aucun indice partiel", ui)
        ui = ui.replace("window.MetaSafeScoreCliniqueUI={render};",
                        "window.MetaSafeScoreCliniqueUI={render,scoreBox,scoreBlockers};")
        example = evaluate_engine()("A", example_data())
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "ui.js"
            path.write_text(ui, encoding="utf-8")
            code = r"""
const assert=require('node:assert/strict');
global.window={};
require(process.argv[1]);
const data=JSON.parse(process.argv[2]);
const html=window.MetaSafeScoreCliniqueUI.scoreBox(data);
assert.match(html,/12,55 \/ 60 points évalués/);
assert.match(html,/40 points non documentés/);
assert.match(html,/risques de surdosage/);
assert.doesNotMatch(html,/Score global non déterminable/);
assert.doesNotMatch(html,/20,9 \/ 100/);
assert.equal(window.MetaSafeScoreCliniqueUI.scoreBlockers(data),'');
const blocked=window.MetaSafeScoreCliniqueUI.scoreBlockers({
 score_securite_100:null,couverture_pct:5,scenario:'A',
 composantes:[{critere:'evenements_cliniques',poids:35,etat:'absent'}]
});
assert.match(blocked,/5?0? \/ 55 points requis|0 \/ 55 points requis/);
assert.doesNotMatch(blocked,/70 points requis/);
"""
            process = subprocess.run(["node", "-e", code, str(path), json.dumps(example)],
                                     capture_output=True, text=True, check=False)
            self.assertEqual(process.returncode, 0, process.stderr)


if __name__ == "__main__":
    unittest.main()
