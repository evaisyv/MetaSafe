"""Fiches de métabolites pour VIDAL : représentation RDKit, dédoublonnage structural.

Aucune inférence pharmacologique : seules les sorties des moteurs sont rapprochées.
Les stéréoisomères et tautomères ne sont jamais fusionnés arbitrairement.
"""
from __future__ import annotations

import base64
import logging
from collections import defaultdict
from typing import Any

LOG = logging.getLogger(__name__)


def _svg_data(mol) -> str | None:
    """Dessin local d'une molécule, aucun appel réseau."""
    try:
        from rdkit.Chem.Draw import rdMolDraw2D
        drawer = rdMolDraw2D.MolDraw2DSVG(380, 245)
        drawer.drawOptions().addStereoAnnotation = True
        rdMolDraw2D.PrepareAndDrawMolecule(drawer, mol)
        drawer.FinishDrawing()
        svg = drawer.GetDrawingText()
        return 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode('utf-8')).decode('ascii')
    except Exception:
        LOG.exception('Dessiner métabolite : échec RDKit')
        return None


def _clean_label(value: Any) -> str:
    return str(value or '').strip()[:180]


def _label_source(value: Any) -> str:
    name = _clean_label(value)
    if name == 'GLORYx':
        return 'GLORYx'
    return name or 'Source non précisée'


def build_metabolite_cards(metabolites: list[dict], limit: int = 100) -> list[dict]:
    """Créer une fiche par structure canonique stéréospécifique.

    Fusion : même SMILES RDKit canonique *isomérique*. Ceci rassemble les graphies
    SMILES alternatives d'une même structure, mais ne fusionne ni stéréoisomères,
    ni tautomères, ni structures au même poids/formule. Les lignes sans structure
    restent distinctes : aucun rapprochement non démontré.
    """
    from rdkit import Chem
    from rdkit.Chem import rdMolDescriptors

    cards: list[dict] = []
    by_key: dict[str, dict] = {}
    displayed_input_count = 0
    for index, entry in enumerate(metabolites or []):
        if not isinstance(entry, dict):
            continue
        if displayed_input_count >= max(1, min(int(limit), 150)):
            break
        displayed_input_count += 1
        smiles = str(entry.get('smiles') or '').strip()
        molecule = None
        exact_key = ''
        nonisomeric = ''
        formula = _clean_label(entry.get('formula'))
        # Ne pas permettre à un SMILES fourni par un service distant d'épuiser les
        # ressources de dessin : les sorties non interprétables restent signalées.
        if 0 < len(smiles) <= 1400:
            try:
                molecule = Chem.MolFromSmiles(smiles)
                if molecule is not None and molecule.GetNumAtoms() <= 180:
                    exact_key = Chem.MolToSmiles(molecule, canonical=True, isomericSmiles=True)
                    nonisomeric = Chem.MolToSmiles(molecule, canonical=True, isomericSmiles=False)
                    formula = rdMolDescriptors.CalcMolFormula(molecule)
                else:
                    molecule = None
            except Exception:
                molecule = None
        # Sans structure décodable : une fiche distincte, pas de fusion textuelle.
        key = 'mol:' + exact_key if exact_key else f'inconnu:{index}'
        if key not in by_key:
            card = {
                'id': f'metabolite-{len(cards)+1}',
                'name': _clean_label(entry.get('name')) or 'Métabolite prédit',
                'canonical_smiles': exact_key or None,
                'nonisomeric_smiles': nonisomeric or None,
                'formula': formula or None,
                'image': _svg_data(molecule) if molecule is not None else None,
                'sources': [],
                'evidence': [],
                'differences': [],
                'related_variants': [],
                'structures_identical': False,
            }
            by_key[key] = card
            cards.append(card)
        else:
            card = by_key[key]
        source = _label_source(entry.get('source'))
        source_result = {
            'source': source,
            'name': _clean_label(entry.get('name')) or 'Métabolite prédit',
            'reaction': _clean_label(entry.get('reaction') or entry.get('reaction_type')) or 'Non précisée',
            'score': entry.get('score') if isinstance(entry.get('score'), (int, float)) and not isinstance(entry.get('score'), bool) else None,
            'rank': entry.get('rank') if isinstance(entry.get('rank'), int) and not isinstance(entry.get('rank'), bool) else None,
            'smiles': smiles or None,
        }
        # Conserver toutes les propositions non redondantes de chaque moteur :
        # une même structure peut être obtenue par plusieurs voies.
        if source_result not in card['evidence']:
            card['evidence'].append(source_result)
        if source not in card['sources']:
            card['sources'].append(source)

    # Différences de métadonnées entre modèles, même structure.
    for card in cards:
        card['structures_identical'] = len(set(card['sources'])) > 1
        if card['structures_identical']:
            reactions = {r['reaction'].casefold() for r in card['evidence'] if r['reaction'] != 'Non précisée'}
            names = {r['name'].casefold() for r in card['evidence'] if r['name'] != 'Métabolite prédit'}
            if len(reactions) > 1:
                card['differences'].append('Les moteurs proposent des transformations différentes pour cette même structure.')
            if len(names) > 1:
                card['differences'].append('Les moteurs emploient des noms différents pour cette même structure.')
            if not card['differences']:
                card['differences'].append('Structure identique prédite par les deux moteurs ; les scores et rangs restent propres à chacun.')

    # Signaler structures distinctes (dont stéréoisomères) : aucune fusion.
    for i, left in enumerate(cards):
        for right in cards[i + 1:]:
            if not left['canonical_smiles'] or not right['canonical_smiles']:
                continue
            # Ne signaler le rapprochement qu'entre sources différentes,
            # afin d'éviter les centaines de faux rapprochements intra-modèle.
            if set(left['sources']) == set(right['sources']) and len(left['sources']) == 1:
                continue
            if left['nonisomeric_smiles'] == right['nonisomeric_smiles']:
                description = 'Même connectivité mais stéréochimie différente : structures séparées.'
            elif left['formula'] and left['formula'] == right['formula']:
                description = 'Même formule brute mais structure différente : isomères possibles, non fusionnés.'
            else:
                continue
            left['related_variants'].append({'id': right['id'], 'note': description})
            right['related_variants'].append({'id': left['id'], 'note': description})
    return cards
