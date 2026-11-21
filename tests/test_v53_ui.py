"""Regression checks for MetaSafe v5.3 unified search screen."""
from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / 'public' / 'index.html')

def test_one_unified_search_upload():
    s=HTML.read_text()
    search=s.split('<form id="f"',1)[1].split('</form>',1)[0]
    assert 'id="q"' in search and 'id="chemicalImage"' in search
    assert 'id="chooseChemicalImage"' in search
    assert 'id="ocrForm"' not in s and 'id="imagebox"' not in s


def test_new_molecule_resets_old_preview():
    s=HTML.read_text()
    assert 'function clearOcrUI()' in s
    assert 'if(!fromOcr && (!ocrActiveSmiles || String(q).trim()!==ocrActiveSmiles))clearOcrUI();' in s
    assert "$('#q').addEventListener('input'" in s
    assert "$('#clearOcr').addEventListener('click',clearOcrUI)" in s


def test_old_ocr_cannot_overwrite_recent_query():
    s=HTML.read_text()
    assert 'if(epoch!==ocrEpoch)return null' in s
    assert 'if(epoch!==ocrEpoch||!x)return' in s
    assert 'await analyze(x.smiles,{fromOcr:true})' in s
    assert "$('#q').value=x.smiles" in s
