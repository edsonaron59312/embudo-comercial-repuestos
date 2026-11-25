(function () {
  let metasCache = [];

  function _periodoActualAdm() {
    const inp = document.getElementById('adm-meta-periodo');
    if (inp && inp.value.trim()) return inp.value.trim().replace('_', '-');
    const fPer = document.getElementById('f-periodo');
    return (fPer && fPer.value ? fPer.value : '2026-11').replace('_', '-');
  }

  function _siguientePeriodo(per) {
    const [yStr, mStr] = String(per || '2026-11').split('-');
    let y = parseInt(yStr, 10) || 2026;
    let m = (parseInt(mStr, 10) || 11) + 1;
    if (m > 12) { m = 1; y += 1; }
    return `${y}-${String(m).padStart(2, '0')}`;
  }

  function mountSeccionMetas() {
    const vista = document.getElementById('vista-admin');
    if (!vista || document.getElementById('sec-admin-metas')) return;

    const sec = document.createElement('div');
    sec.id = 'sec-admin-metas';
    sec.className = 'bg-white rounded-xl shadow-sm border border-slate-200 p-5 mt-5';
    sec.innerHTML = `
      <div class="flex flex-wrap items-start justify-between gap-3 mb-4">
        <div>
          <h2 class="text-sm font-bold text-slate-900">3. Metas Mensuales y Vigencias de Asesores por Periodo</h2>
          <p class="text-xs text-slate-500 mt-0.5">Se guardan en config_negocio.db y actualizan en tiempo real Tablero General, Velocimetros y Rentabilidad.</p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <label class="text-xs font-semibold text-slate-600">Periodo:</label>
          <input id="adm-meta-periodo" type="text" value="2026-11" placeholder="YYYY-MM" class="w-24 border border-slate-300 rounded-md px-2.5 py-1.5 text-xs font-mono font-bold text-slate-900 bg-slate-50">
          <button type="button" id="adm-btn-cargar-metas" class="px-3 py-1.5 rounded-md bg-brand-dark text-white text-xs font-semibold hover:opacity-95">Cargar</button>
          <button type="button" id="adm-btn-clonar-metas" class="px-3 py-1.5 rounded-md bg-slate-100 hover:bg-slate-200 border border-slate-300 text-slate-700 text-xs font-semibold">Clonar a mes siguiente</button>
        </div>
      </div>

      <div id="adm-metas-kpis" class="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4"></div>

      <form id="adm-form-meta" class="grid grid-cols-2 md:grid-cols-8 gap-2 p-3 rounded-lg bg-slate-50 border border-slate-200 mb-4">
        <input id="adm-m-cod" type="text" placeholder="Cod (ej. 575)" required class="border border-slate-300 rounded-md px-2.5 py-1.5 text-xs bg-white font-mono">
        <input id="adm-m-asesor" type="text" placeholder="Nombre Asesor" required class="md:col-span-2 border border-slate-300 rounded-md px-2.5 py-1.5 text-xs bg-white">
        <input id="adm-m-zona" type="text" placeholder="Sede (ej. Ate)" required class="border border-slate-300 rounded-md px-2.5 py-1.5 text-xs bg-white">
        <select id="adm-m-ubi" class="border border-slate-300 rounded-md px-2 py-1.5 text-xs bg-white">
          <option value="CENTRO">CENTRO</option>
          <option value="NORTE">NORTE</option>
          <option value="SUR">SUR</option>
        </select>
        <input id="adm-m-venta" type="number" step="0.01" placeholder="Meta Venta USD" required class="border border-slate-300 rounded-md px-2.5 py-1.5 text-xs bg-white">
        <input id="adm-m-mg" type="number" step="0.01" placeholder="Meta Mg %" required class="border border-slate-300 rounded-md px-2.5 py-1.5 text-xs bg-white">
        <select id="adm-m-estado" class="border border-slate-300 rounded-md px-2 py-1.5 text-xs bg-white">
          <option value="ACTIVO">ACTIVO</option>
          <option value="INACTIVO">INACTIVO</option>
        </select>
        <input id="adm-m-obs" type="text" placeholder="Observacion (opcional)" class="col-span-2 md:col-span-6 border border-slate-300 rounded-md px-2.5 py-1.5 text-xs bg-white">
        <button type="submit" class="col-span-2 md:col-span-2 px-3 py-1.5 rounded-md bg-brand-teal text-white text-xs font-semibold hover:opacity-95">Guardar / Actualizar Meta</button>
      </form>

      <div class="overflow-x-auto border border-slate-200 rounded-lg">
        <table class="w-full text-left border-collapse text-xs">
          <thead>
            <tr class="bg-brand-dark text-white font-semibold">
              <th class="px-3 py-2">Cod</th>
              <th class="px-3 py-2">Asesor Comercial</th>
              <th class="px-3 py-2 text-center">Sede</th>
              <th class="px-3 py-2 text-center">Zona</th>
              <th class="px-3 py-2 text-right">Meta Venta USD</th>
              <th class="px-3 py-2 text-right">Meta Mg %</th>
              <th class="px-3 py-2 text-right">Meta Mg USD</th>
              <th class="px-3 py-2 text-center">Estado</th>
              <th class="px-3 py-2 text-right">Acciones</th>
            </tr>
          </thead>
          <tbody id="tbody-admin-metas"></tbody>
        </table>
      </div>
    `;

    vista.appendChild(sec);

    const fPer = document.getElementById('f-periodo');
    const inpPer = document.getElementById('adm-meta-periodo');
    if (fPer && fPer.value && inpPer) {
      inpPer.value = fPer.value.replace('_', '-');
    }

    document.getElementById('adm-btn-cargar-metas').onclick = cargarMetasAdmin;
    document.getElementById('adm-btn-clonar-metas').onclick = clonarMesSiguiente;
    document.getElementById('adm-form-meta').onsubmit = async (e) => {
      e.preventDefault();
      await guardarMetaForm();
    };
  }

  async function cargarMetasAdmin() {
    const per = _periodoActualAdm();
    const tbody = document.getElementById('tbody-admin-metas');
    const kpis = document.getElementById('adm-metas-kpis');
    if (!tbody) return;

    tbody.innerHTML = '<tr><td colspan="9" class="px-3 py-4 text-center text-slate-400">Cargando metas...</td></tr>';
    try {
      const res = await fetch('/api/admin/metas?periodo=' + encodeURIComponent(per));
      const data = await res.json();
      if (!data.ok) {
        tbody.innerHTML = '<tr><td colspan="9" class="px-3 py-4 text-center text-rose-600">Error al cargar metas.</td></tr>';
        return;
      }
      metasCache = data.items || [];
      const t = data.totales || {};

      if (kpis) {
        kpis.innerHTML = `
          <div class="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
            <p class="text-[10px] font-bold uppercase text-slate-500">Asesores Activos (${escHtml(per)})</p>
            <p class="text-base font-bold text-slate-900">${t.activos || 0}</p>
          </div>
          <div class="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
            <p class="text-[10px] font-bold uppercase text-slate-500">Meta Venta Total</p>
            <p class="text-base font-bold text-emerald-700">${fmtUSD0(t.meta_venta_usd || 0)}</p>
          </div>
          <div class="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
            <p class="text-[10px] font-bold uppercase text-slate-500">Meta Margen Total (USD)</p>
            <p class="text-base font-bold text-brand-dark">${fmtUSD0(t.meta_mg_usd || 0)}</p>
          </div>
          <div class="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
            <p class="text-[10px] font-bold uppercase text-slate-500">% Margen Objetivo Pond.</p>
            <p class="text-base font-bold text-brand-teal">${Number(t.meta_mg_pct_pond || 0).toFixed(2)}%</p>
          </div>
        `;
      }

      if (!metasCache.length) {
        tbody.innerHTML = `<tr><td colspan="9" class="px-3 py-6 text-center text-slate-500">No hay metas registradas para <strong>${escHtml(per)}</strong>. Puedes crear registros arriba o clonar desde otro periodo.</td></tr>`;
        return;
      }

      tbody.innerHTML = metasCache.map(r => {
        const mgUsd = (Number(r.meta_venta_usd || 0) * Number(r.meta_mg_pct || 0)) / 100.0;
        const activo = String(r.estado || '').toUpperCase() === 'ACTIVO';
        return `
          <tr class="border-b border-slate-100 hover:bg-slate-50">
            <td class="px-3 py-2 font-mono text-slate-600">${escHtml(r.cod_asesor)}</td>
            <td class="px-3 py-2 font-bold text-slate-900">
              ${escHtml(r.asesor)}
              ${r.observacion ? `<span class="block text-[10px] font-normal text-slate-400">${escHtml(r.observacion)}</span>` : ''}
            </td>
            <td class="px-3 py-2 text-center">${escHtml(r.zona)}</td>
            <td class="px-3 py-2 text-center"><span class="px-2 py-0.5 rounded bg-sky-50 text-sky-900 font-semibold text-[10px]">${escHtml(r.ubi)}</span></td>
            <td class="px-3 py-2 text-right font-semibold text-slate-800">${fmtUSD0(r.meta_venta_usd)}</td>
            <td class="px-3 py-2 text-right font-semibold text-brand-teal">${Number(r.meta_mg_pct || 0).toFixed(2)}%</td>
            <td class="px-3 py-2 text-right font-bold text-brand-dark">${fmtUSD0(mgUsd)}</td>
            <td class="px-3 py-2 text-center">
              <button type="button" data-id="${r.id}" class="adm-btn-toggle px-2 py-0.5 rounded text-[10px] font-bold ${activo ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-200 text-slate-600'}">
                ${activo ? 'ACTIVO' : 'INACTIVO'}
              </button>
            </td>
            <td class="px-3 py-2 text-right whitespace-nowrap space-x-2">
              <button type="button" data-id="${r.id}" class="adm-btn-edit text-brand-teal hover:underline font-semibold">Editar</button>
              <button type="button" data-id="${r.id}" class="adm-btn-del text-rose-600 hover:underline font-semibold">Eliminar</button>
            </td>
          </tr>
        `;
      }).join('');

      tbody.querySelectorAll('.adm-btn-edit').forEach(b => {
        b.onclick = () => {
          const item = metasCache.find(x => String(x.id) === b.dataset.id);
          if (!item) return;
          document.getElementById('adm-m-cod').value = item.cod_asesor;
          document.getElementById('adm-m-asesor').value = item.asesor;
          document.getElementById('adm-m-zona').value = item.zona;
          document.getElementById('adm-m-ubi').value = item.ubi;
          document.getElementById('adm-m-venta').value = item.meta_venta_usd;
          document.getElementById('adm-m-mg').value = item.meta_mg_pct;
          document.getElementById('adm-m-estado').value = item.estado;
          document.getElementById('adm-m-obs').value = item.observacion || '';
          document.getElementById('adm-m-asesor').focus();
        };
      });

      tbody.querySelectorAll('.adm-btn-toggle').forEach(b => {
        b.onclick = async () => {
          const item = metasCache.find(x => String(x.id) === b.dataset.id);
          if (!item) return;
          const nuevoEst = String(item.estado || '').toUpperCase() === 'ACTIVO' ? 'INACTIVO' : 'ACTIVO';
          await _postMeta(Object.assign({}, item, { estado: nuevoEst }));
        };
      });

      tbody.querySelectorAll('.adm-btn-del').forEach(b => {
        b.onclick = async () => {
          if (!confirm('Eliminar esta meta del periodo?')) return;
          const res = await fetch('/api/admin/metas/' + b.dataset.id, { method: 'DELETE' });
          const d = await res.json();
          if (d.ok) {
            if (typeof mostrarToast === 'function') mostrarToast('Meta eliminada.', 'ok');
            await cargarMetasAdmin();
            if (typeof cargarDashboard === 'function') cargarDashboard();
          }
        };
      });
    } catch (e) {
      tbody.innerHTML = '<tr><td colspan="9" class="px-3 py-4 text-center text-rose-600">Error de conexion con API de metas.</td></tr>';
    }
  }

  async function _postMeta(payload) {
    const res = await fetch('/api/admin/metas', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const d = await res.json();
    if (d.ok) {
      if (typeof mostrarToast === 'function') mostrarToast(d.mensaje || 'Meta actualizada.', 'ok');
      await cargarMetasAdmin();
      if (typeof cargarDashboard === 'function') cargarDashboard();
    } else {
      if (typeof mostrarToast === 'function') mostrarToast(d.error || 'No se pudo guardar.', 'err');
    }
  }

  async function guardarMetaForm() {
    const payload = {
      periodo: _periodoActualAdm(),
      cod_asesor: document.getElementById('adm-m-cod').value.trim(),
      asesor: document.getElementById('adm-m-asesor').value.trim(),
      zona: document.getElementById('adm-m-zona').value.trim(),
      ubi: document.getElementById('adm-m-ubi').value,
      meta_venta_usd: Number(document.getElementById('adm-m-venta').value || 0),
      meta_mg_pct: Number(document.getElementById('adm-m-mg').value || 40),
      estado: document.getElementById('adm-m-estado').value,
      observacion: document.getElementById('adm-m-obs').value.trim()
    };
    await _postMeta(payload);
    document.getElementById('adm-form-meta').reset();
  }

  async function clonarMesSiguiente() {
    const origen = _periodoActualAdm();
    const destino = prompt(`Clonar metas de ${origen} hacia que periodo destino (YYYY-MM)?`, _siguientePeriodo(origen));
    if (!destino) return;
    const res = await fetch('/api/admin/metas/clonar', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ periodo_origen: origen, periodo_destino: destino.trim() })
    });
    const d = await res.json();
    if (d.ok) {
      if (typeof mostrarToast === 'function') mostrarToast(d.mensaje, 'ok');
      document.getElementById('adm-meta-periodo').value = destino.trim().replace('_', '-');
      await cargarMetasAdmin();
    } else {
      if (typeof mostrarToast === 'function') mostrarToast(d.error || 'Error al clonar.', 'err');
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    mountSeccionMetas();
    const navAdm = document.getElementById('nav-admin');
    if (navAdm) {
      navAdm.addEventListener('click', () => setTimeout(cargarMetasAdmin, 120));
    }
    setTimeout(cargarMetasAdmin, 700);
  });
})();
