MetaSafe — CYPstrate connector (exploratory)

1. Place cypstrate_connector.py, installer_cypstrate.py and test_cypstrate_connector.py
   in the MetaSafe project root (next to app.py).
2. Activate the project virtual environment.
3. Run: python -m unittest -v test_cypstrate_connector.py
4. Run: python installer_cypstrate.py
5. Restart: python -m uvicorn app:app --reload
6. In http://127.0.0.1:8000/docs, use POST /api/cypstrate/jobs
   Body: {"smiles":"CN1C=NC2=C1C(=O)N(C(=O)N2C)C"}
7. Copy job_id, then GET /api/cypstrate/jobs/{job_id}

This is a separate API endpoint, not yet integrated in the existing UI.
The SMILES is sent to the remote University of Vienna server only by explicit POST request.
Predictions are exploratory and not validated clinical interaction classifications.
