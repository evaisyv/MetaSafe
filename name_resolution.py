"""Orthographes françaises : variantes explicites puis diacritiques.

Aucune structure moléculaire n'est inventée : PubChem/ChEMBL doit résoudre
la variante choisie. En cas d'homonymie, CID affiché dans le rapport.
"""
import unicodedata

# Un dictionnaire court est un repli, et non une base de molécules limitée.
# Toutes les autres molécules continuent d'être résolues en direct dans PubChem.
ALIASES = {
    'ibuprofene': 'ibuprofen',
    'aspirine': 'aspirin',
    'metformine': 'metformin',
    'amoxicilline': 'amoxicillin',
    'atorvastatine': 'atorvastatin',
    'simvastatine': 'simvastatin',
    'paracetamol': 'acetaminophen',
    'acide acetylsalicylique': 'aspirin',
    'acide valproique': 'valproic acid',
    'clopidogrel': 'clopidogrel',
}

def remove_accents(name: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD', name) if not unicodedata.combining(c))


def search_variants(name: str) -> list[str]:
    cleaned = ' '.join(name.split())
    unaccented = remove_accents(cleaned)
    options = [cleaned, unaccented]
    alias = ALIASES.get(unaccented.casefold())
    if alias:
        options.append(alias)
    # On n'utilise pas de transformations de suffixe arbitraires.
    return list(dict.fromkeys(options))
