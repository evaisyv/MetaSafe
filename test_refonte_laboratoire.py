#!/usr/bin/env python3
"""Tests autonomes du correctif d'interface : python3 -m unittest -v ..."""
import shutil
import subprocess
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

from installer_refonte_laboratoire import (
    CSS_NAME, IncompatibleVersion, MARKER, install, transform,
)


FIXTURE = """<!DOCTYPE html>
<html lang="fr"><head><title>MetaSafe × VIDAL V6 — ADME et profils patients</title></head>
<body>
<header class="bg-gradient-to-br from-teal-800 to-sky-800 text-white">
<h1 class="text-2xl md:text-3xl font-bold">MetaSafe <span>× VIDAL ADMET</span></h1>
</header>
<div class="bg-amber-50 border border-amber-300 rounded-xl p-4 text-sm text-amber-950">
<strong>Prototype de recherche, non clinique.</strong> Aucune absence de risque ne doit être déduite.
</div>
<script>
const alertCard=card('2','Alertes',alerts);
const tabs=[
['toxicite','Toxicité','Toxicité'],['pv','Pharmacovigilance','Pharmacovigilance'],
];
 const tabNav='navigation';
function render(){
 $('#out').innerHTML=[drugID,intro,dpNote,tabNav,
 pane('toxicite',fusionRegulatorySafetyCard()+comparePanel('toxicite')+toxicityPredictions+toxicityCard),
 pane('pv',alertCard+card('PV','Signalements et notices : limites',warning('incomplet'))),
 pane('profils',patient)
 ].join('');
 document.querySelectorAll('[data-fusion-tab]').forEach(b=>b.addEventListener('click',()=>fusionSelectTab(b.dataset.fusionTab)));
}
function fusionSelectTab(key){}
</script></body></html>"""


class InlineScriptCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        if tag == "script" and not dict(attrs).get("src"):
            self.current = []

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.current is not None:
            self.scripts.append("".join(self.current))
            self.current = None


class LaboratoireRefonteTests(unittest.TestCase):
    def test_onglet_supprime_mais_alertes_conservees(self):
        updated = transform(FIXTURE)
        self.assertNotIn("['pv','Pharmacovigilance'", updated)
        self.assertNotIn("pane('pv',", updated)
        self.assertIn("pane('toxicite',fusionRegulatorySafetyCard()+alertCard+", updated)
        self.assertIn("Aucune absence de risque", updated)

    def test_synthese_sans_score_invente(self):
        updated = transform(FIXTURE)
        self.assertIn('id="fusion-summary"', updated)
        self.assertIn("Ces nombres décrivent la couverture", updated)
        self.assertIn("String((d.metabolites||[]).length)", updated)
        self.assertIn("Premiers points de vigilance documentaires", updated)
        self.assertIn("escapeHtml(a.titre", updated)
        self.assertIn("fusionSelectTab(key);", updated)
        self.assertNotIn("score /100 arbitraire", updated)

    def test_nom_et_identite_visuelle(self):
        updated = transform(FIXTURE)
        self.assertIn("<title>MetaSafe — Évaluation pharmacologique intégrée</title>", updated)
        self.assertNotIn("MetaSafe × VIDAL", updated)
        self.assertIn(CSS_NAME, updated)
        self.assertIn("metasafe-lab-header", updated)

    def test_idempotence(self):
        once = transform(FIXTURE)
        self.assertEqual(transform(once), once)
        self.assertEqual(once.count(MARKER), 1)

    def test_echec_sans_mutation(self):
        with self.assertRaises(IncompatibleVersion):
            transform(FIXTURE.replace("const alertCard=card(", "const autreCard=card("))

    def test_installation_et_sauvegarde(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "public").mkdir()
            index = root / "public" / "index.html"
            index.write_text(FIXTURE, encoding="utf-8")
            message = install(root)
            self.assertIn("Refonte installee", message)
            self.assertIn(MARKER, index.read_text(encoding="utf-8"))
            self.assertTrue((root / "public" / CSS_NAME).exists())
            backups = list(root.glob("sauvegarde_avant_refonte_laboratoire_*"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(
                (backups[0] / "public" / "index.html").read_text(encoding="utf-8"),
                FIXTURE,
            )
            self.assertIn("Deja installe", install(root))
            self.assertEqual(len(list(root.glob("sauvegarde_avant_refonte_laboratoire_*"))), 1)

    def test_source_reel_si_disponible(self):
        source = Path(__file__).resolve().parents[1] / "metasafe_source" / "index(2).html"
        if not source.is_file():
            self.skipTest("Copie historique absente ; tests autonomes effectues.")
        updated = transform(source.read_text(encoding="utf-8"))
        self.assertIn(MARKER, updated)
        self.assertNotIn("pane('pv',", updated)
        parser = InlineScriptCollector()
        parser.feed(updated)
        if not shutil.which("node"):
            self.skipTest("Node.js absent ; validation JavaScript non disponible.")
        with tempfile.TemporaryDirectory() as tmp:
            for index, script in enumerate(parser.scripts):
                js = Path(tmp) / f"script_{index}.js"
                js.write_text(script, encoding="utf-8")
                check = subprocess.run(
                    ["node", "--check", str(js)],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(check.returncode, 0, check.stderr)


if __name__ == "__main__":
    unittest.main()
