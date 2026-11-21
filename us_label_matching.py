"""Conservative US openFDA active-ingredient identity matching.

Accept only a single named active with a limited salt suffix; reject compound
labels, e.g., acetaminophen and tramadol hydrochloride.
"""
from ddi_engine_v3 import clean

SALTS=('hydrochloride','hcl','sulfate','sulphate','maleate','fumarate',
       'succinate','citrate','sodium','potassium','calcium','hydrate','hemihydrate')

def same_single_us_active(raw,query):
    label=clean(raw);name=clean(query)
    if not label or not name or name in {'and','the'}:
        return False
    # An explicitly compound product cannot be silently assigned to one active.
    if any(tok in f' {label} ' for tok in (' and ',' with ',' plus ',' / ')):
        return False
    if label==name:return True
    if not label.startswith(name+' '):return False
    suffix=label[len(name)+1:].split()
    return bool(suffix and all(x in SALTS for x in suffix))
