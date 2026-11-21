"""Worker isolé pour SyGMa (logiciel tiers sous GPL-3.0).
Un seul SMILES sur stdin; un seul objet JSON sur stdout.
Ce processus est tué par le connecteur si son délai est dépassé.
"""
from __future__ import annotations
import contextlib
import io
import json
import sys


def compute(smiles: str, limit: int = 40) -> dict:
    from rdkit import Chem
    import sygma
    parent = Chem.MolFromSmiles(smiles)
    if parent is None:
        raise ValueError("Structure SMILES invalide pour RDKit")
    canonical_parent = Chem.MolToSmiles(parent, canonical=True, isomericSmiles=True)
    scenario = sygma.Scenario([
        [sygma.ruleset['phase1'], 1],
        [sygma.ruleset['phase2'], 1],
    ])
    tree = scenario.run(parent)
    tree.calc_scores()
    rows = tree.to_list(filter_small_fragments=True)
    seen = set()
    metabolites = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        mol = row.get('SyGMa_metabolite')
        if mol is None:
            continue
        try:
            sm = Chem.MolToSmiles(mol, canonical=True, isomericSmiles=True)
        except Exception:
            continue
        if not sm or sm == canonical_parent or sm in seen:
            continue
        seen.add(sm)
        score = row.get('SyGMa_score')
        try:
            score = round(float(score), 5) if score is not None else None
        except (ValueError, TypeError):
            score = None
        metabolites.append({
            'smiles': sm,
            'score_regles': score,
            'voie': str(row.get('SyGMa_pathway') or '').strip()[:1000],
            'origine': 'SyGMa 1.1.0',
        })
    # SyGMa calcule le score empirique de ses règles, pas une formation in vivo.
    metabolites.sort(key=lambda m: (m['score_regles'] is None, -(m['score_regles'] or 0)))
    return {
        'parent_smiles': canonical_parent,
        'metabolites': metabolites[:limit],
        'total_uniques': len(metabolites),
        'tronque': len(metabolites) > limit,
        'scenario': '1 cycle phase I, puis 1 cycle phase II',
        'note': 'SyGMa prédit des structures candidates. Score empirique de règles ≠ probabilité de formation ni rendement expérimental.',
    }


def main() -> int:
    smiles = sys.stdin.readline(2000).strip()
    try:
        # Certaines versions anciennes écrivent directement sur stdout.
        with contextlib.redirect_stdout(io.StringIO()):
            result = compute(smiles)
    except Exception as exc:
        print(json.dumps({'error': type(exc).__name__, 'message': str(exc)[:350]}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
