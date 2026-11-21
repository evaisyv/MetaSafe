#!/usr/bin/env python3
"""Import local DDInter CSV exports into SQLite. No network access."""
import argparse
import csv
import sqlite3
from collections import Counter
from pathlib import Path

FIELDS = {'DDInterID_A', 'Drug_A', 'DDInterID_B', 'Drug_B', 'Level'}
SEVERITIES = {'Minor': 1, 'Moderate': 2, 'Major': 3}


def main():
    parser = argparse.ArgumentParser(description='Importer les CSV DDInter dans SQLite')
    parser.add_argument('--dossier', default='data/ddinter')
    parser.add_argument('--sortie', default='data/ddinter/ddinter.sqlite')
    args = parser.parse_args()
    folder = Path(args.dossier)
    files = sorted(folder.glob('ddinter_downloads_code_*.csv'))
    if not files:
        parser.error(f'Aucun fichier DDInter dans {folder}')

    pairs = {}
    stats = Counter()
    for path in files:
        with path.open('r', encoding='utf-8-sig', newline='') as fh:
            reader = csv.DictReader(fh)
            if not FIELDS.issubset(reader.fieldnames or []):
                parser.error(f'Colonnes incompatibles : {path}')
            for line_number, row in enumerate(reader, 2):
                stats['lignes'] += 1
                a, b = row['DDInterID_A'].strip(), row['DDInterID_B'].strip()
                name_a, name_b = row['Drug_A'].strip(), row['Drug_B'].strip()
                level = row['Level'].strip().title()
                if not all((a, b, name_a, name_b)) or level not in SEVERITIES or a == b:
                    stats['ignorees'] += 1
                    continue
                if a > b:
                    a, b, name_a, name_b = b, a, name_b, name_a
                key = (a, b)
                if key not in pairs:
                    pairs[key] = {'names': (name_a, name_b), 'levels': set(), 'files': set()}
                entry = pairs[key]
                entry['levels'].add(level)
                entry['files'].add(path.name)
    output = Path(args.sortie)
    output.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(output) as con:
        con.executescript('''
            DROP TABLE IF EXISTS ddinter_pairs;
            CREATE TABLE ddinter_pairs (
                id_a TEXT NOT NULL,
                drug_a TEXT NOT NULL,
                id_b TEXT NOT NULL,
                drug_b TEXT NOT NULL,
                level TEXT NOT NULL,
                levels_observed TEXT NOT NULL,
                sources TEXT NOT NULL,
                conflicting_levels INTEGER NOT NULL,
                PRIMARY KEY (id_a, id_b)
            );
            CREATE INDEX idx_ddinter_drug_a ON ddinter_pairs(drug_a COLLATE NOCASE);
            CREATE INDEX idx_ddinter_drug_b ON ddinter_pairs(drug_b COLLATE NOCASE);
        ''')
        rows = []
        for (a, b), e in pairs.items():
            observed = sorted(e['levels'], key=lambda v: SEVERITIES[v])
            rows.append((a, e['names'][0], b, e['names'][1], observed[-1],
                         '|'.join(observed), '|'.join(sorted(e['files'])), int(len(observed) > 1)))
        con.executemany('INSERT INTO ddinter_pairs VALUES (?,?,?,?,?,?,?,?)', rows)
        con.commit()
    print(f'Fichiers : {len(files)} | Lignes lues : {stats["lignes"]:,} | Ignorées : {stats["ignorees"]:,}')
    print(f'Paires uniques : {len(pairs):,} | Gravités contradictoires : {sum(len(p["levels"]) > 1 for p in pairs.values()):,}')
    print(f'Base créée : {output.resolve()}')
    print('NOTE : import terminé, mais MetaSafe ne lit pas encore cette base.')


if __name__ == '__main__':
    main()
