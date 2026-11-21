import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import ddinter_local

class LocalDDInterTests(unittest.TestCase):
    def test_direction_french_alias_and_nonmatch(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / 'ddinter.sqlite'
            with sqlite3.connect(db) as c:
                c.execute('CREATE TABLE ddinter_pairs (id_a TEXT, drug_a TEXT, id_b TEXT, drug_b TEXT, level TEXT, levels_observed TEXT, sources TEXT, conflicting_levels INTEGER)')
                c.executemany('INSERT INTO ddinter_pairs VALUES (?,?,?,?,?,?,?,?)', [
                    ('DDInter1','Atorvastatin','DDInter2','Clarithromycin','Major','Major','test.csv',0),
                    ('DDInter3','Goserelin','DDInter4','Montelukast','Minor','Minor','test.csv',0)
                ])
            with patch.object(ddinter_local, 'DATABASE', db):
                rows = ddinter_local.lookup_pair(['atorvastatine'], ['clarithromycine'])
                self.assertEqual(len(rows),1)
                self.assertEqual(rows[0]['niveau_ddinter'],'Major')
                self.assertEqual(len(ddinter_local.lookup_pair(['clarithromycine'], ['atorvastatine'])),1)
                self.assertEqual(ddinter_local.lookup_pair(['atorvastatine'], ['montelukast']),[])
                self.assertTrue(ddinter_local.database_status()['disponible'])
    def test_missing_database(self):
        with patch.object(ddinter_local, 'DATABASE', Path('/not-found/ddinter.sqlite')):
            self.assertEqual(ddinter_local.lookup_pair(['a'], ['b']), [])
            self.assertFalse(ddinter_local.database_status()['disponible'])

if __name__ == '__main__': unittest.main()
