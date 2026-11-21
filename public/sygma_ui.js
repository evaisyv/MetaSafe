/* SyGMa dans MetaSafe : vue séparée, prédictions locales et structures 2D. */
(() => {
  'use strict';
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let serial = 0;
  function refresh() {
    const host = document.getElementById('sygmaHost');
    if (!host || host.dataset.initialized === 'yes') return;
    host.dataset.initialized = 'yes';
    const smiles = decodeURIComponent(host.dataset.smiles || '');
    host.innerHTML = `<div class="rounded-xl bg-violet-50 border border-violet-200 p-4 mb-3">
      <div class="flex flex-wrap gap-2 items-center justify-between">
        <div><h3 class="font-bold text-violet-950">🔬 SyGMa · métabolites potentiels (calcul local)</h3>
          <p class="text-xs text-slate-600 mt-1">1 cycle de phase I puis 1 cycle de phase II · indépendant de GLORYx</p></div>
        <button type="button" id="sygmaRun" class="rounded-lg bg-violet-800 text-white text-sm font-semibold px-3 py-2 hover:bg-violet-900">Lancer SyGMa</button>
      </div>
      <p class="text-xs mt-2 text-slate-600">Aucune structure n'est envoyée à un service tiers. Les scores de règles ne sont pas des probabilités de formation in vivo.</p>
      <div id="sygmaOutput" class="text-sm mt-3" role="status" aria-live="polite">Prédiction non lancée.</div>
    </div>`;
    const btn = host.querySelector('#sygmaRun');
    const pane = host.querySelector('#sygmaOutput');
    if (!smiles) {btn.disabled=true; pane.textContent='Structure non résolue : SyGMa indisponible.';return;}
    fetch('/api/sygma/status').then(async r => {
      if (!r.ok) return;
      const data = await r.json();
      if (host.isConnected && !data.installe) {
        pane.textContent = 'SyGMa doit être installé dans .venv : python -m pip install SyGMa==1.1.0';
      }
    }).catch(() => {});
    btn.addEventListener('click', async () => {
      const token = ++serial;
      btn.disabled = true;
      pane.textContent = 'SyGMa calcule les transformations localement…';
      try {
        const response = await fetch('/api/sygma/predict', {
          method:'POST', headers:{'Content-Type':'application/json'},
          body:JSON.stringify({smiles})
        });
        const data = await response.json();
        if (!host.isConnected || token !== serial) return;
        if (!response.ok) throw new Error(typeof data.detail==='string' ? data.detail : 'Erreur SyGMa');
        const rows = Array.isArray(data.metabolites) ? data.metabolites : [];
        const result = rows.map((m,i) => `<article class="bg-white rounded-xl border p-3 min-w-0">
           <div class="text-sm font-semibold">Métabolite SyGMa ${i+1}</div>
           <img class="object-contain rounded-lg bg-white border mt-2 w-full max-h-40" alt="Structure 2D du candidat SyGMa" loading="lazy" src="/api/structure?smiles=${encodeURIComponent(m.smiles||'')}" />
           <p class="text-xs mt-2 break-all"><b>SMILES :</b> ${esc(m.smiles)}</p>
           <p class="text-xs mt-2"><b>Transformation :</b> ${esc(m.voie||'Non précisée')}</p>
           <p class="text-xs mt-1"><b>Score empirique de règles :</b> ${m.score_regles == null ? 'Non calculé' : esc(m.score_regles)} (pas une probabilité clinique)</p>
           </article>`).join('');
        pane.innerHTML = `<div class="bg-white rounded-lg p-3 border mb-3 text-sm">
           <b>${Number(data.total_uniques)||0} métabolite(s) unique(s) calculé(s) par SyGMa</b>
           ${data.tronque ? '<span class="text-amber-900"> · Liste affichée tronquée à 40</span>' : ''}
           <p class="text-xs text-slate-600 mt-1">${esc(data.scenario||'')} · ${esc(data.note||'')}</p>
           </div>` + (rows.length ? `<div class="grid sm:grid-cols-2 xl:grid-cols-3 gap-3">${result}</div>` : `<p class="text-slate-600 text-sm">Aucun produit candidat généré. Cela ne signifie pas absence de métabolisme.</p>`);
      } catch(e) {
        if (host.isConnected && token === serial) pane.textContent = 'SyGMa indisponible : ' + e.message;
      } finally {
        if (host.isConnected && token === serial) btn.disabled = false;
      }
    });
  }
  function start() {
    const out = document.getElementById('out');
    if (!out) return;
    new MutationObserver(refresh).observe(out, {childList:true});
    refresh();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded',start);
  else start();
})();
