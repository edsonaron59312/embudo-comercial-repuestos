function _adminHeaders() {
  const h = { 'Content-Type': 'application/json' };
  const pin = (document.getElementById('admin-pin-input')?.value || '').trim();
  if (pin) h['X-Admin-Pin'] = pin;
  return h;
}

async function cargarAdminReglas() {
  const res = await fetch('/api/admin/reglas');
  const data = await res.json();
  document.getElementById('admin-pin-bar').classList.toggle('hidden', !data.requiere_pin);

  const selA = document.getElementById('rc-asesor');
  if (selA.options.length <= 1 && data.asesores) {
    selA.innerHTML = '<option value="">Todos los asesores</option>' + data.asesores.map(a => `<option value="${escHtml(a.cod)}">${escHtml(a.cod)} - ${escHtml(a.nombre)} (${escHtml(a.zona)})</option>`).join('');
  }

  document.getElementById('tbody-admin-clientes').innerHTML = (data.clientes || []).map(r => `<tr class="hover:bg-slate-50">
    <td class="px-2.5 py-2 font-mono font-bold text-slate-900">${escHtml(r.patron_cliente)}</td>
    <td class="px-2.5 py-2 text-slate-600">${escHtml(r.tipo_match)}</td>
    <td class="px-2.5 py-2 font-mono">${escHtml(r.cod_asesor_scope || 'TODOS')}</td>
    <td class="px-2.5 py-2 font-mono text-slate-600">${escHtml((r.periodo_desde || '*') + ' a ' + (r.periodo_hasta || '*'))}</td>
    <td class="px-2.5 py-2 text-slate-600">${escHtml(r.motivo || '-')}</td>
    <td class="px-2.5 py-2 text-center"><button onclick="toggleReglaCliente(${r.id})" class="px-2.5 py-0.5 rounded text-[11px] font-bold ${r.activo ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-200 text-slate-600'}">${r.activo ? 'ACTIVA' : 'INACTIVA'}</button></td>
    <td class="px-2.5 py-2 text-center"><button onclick="eliminarReglaCliente(${r.id})" class="text-rose-700 hover:underline font-semibold text-[11px]">Eliminar</button></td></tr>`).join('') || '<tr><td colspan="7" class="p-4 text-center text-slate-500">No hay reglas de clientes configuradas.</td></tr>';

  document.getElementById('tbody-admin-productos').innerHTML = (data.productos || []).map(r => `<tr class="hover:bg-slate-50">
    <td class="px-2.5 py-2 font-mono font-bold text-slate-900">${escHtml(r.patron_producto)}</td>
    <td class="px-2.5 py-2 text-slate-600">${escHtml(r.tipo_match)}</td>
    <td class="px-2.5 py-2"><span class="px-2 py-0.5 rounded bg-sky-100 text-sky-900 text-[10px] font-bold">${escHtml(r.etiqueta_campana)}</span></td>
    <td class="px-2.5 py-2 text-slate-600">${escHtml(r.motivo || '-')}</td>
    <td class="px-2.5 py-2 text-center"><button onclick="toggleFlagProducto(${r.id}, 'excluir_de_embudo', ${r.excluir_de_embudo ? 0 : 1})" class="px-2 py-0.5 rounded text-[11px] font-bold ${r.excluir_de_embudo ? 'bg-amber-100 text-amber-800' : 'bg-slate-200 text-slate-600'}">${r.excluir_de_embudo ? 'SI (Excluido)' : 'NO'}</button></td>
    <td class="px-2.5 py-2 text-center"><button onclick="toggleFlagProducto(${r.id}, 'rastrear_en_promos', ${r.rastrear_en_promos ? 0 : 1})" class="px-2 py-0.5 rounded text-[11px] font-bold ${r.rastrear_en_promos ? 'bg-sky-100 text-sky-800' : 'bg-slate-200 text-slate-600'}">${r.rastrear_en_promos ? 'SI' : 'NO'}</button></td>
    <td class="px-2.5 py-2 text-center"><button onclick="toggleFlagProducto(${r.id}, 'activo', ${r.activo ? 0 : 1})" class="px-2 py-0.5 rounded text-[11px] font-bold ${r.activo ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-200 text-slate-600'}">${r.activo ? 'ACTIVA' : 'INACTIVA'}</button></td>
    <td class="px-2.5 py-2 text-center"><button onclick="eliminarReglaProducto(${r.id})" class="text-rose-700 hover:underline font-semibold text-[11px]">Eliminar</button></td></tr>`).join('') || '<tr><td colspan="8" class="p-4 text-center text-slate-500">No hay reglas de productos configuradas.</td></tr>';
}

async function crearReglaCliente(ev) {
  ev.preventDefault();
  const body = {
    patron_cliente: document.getElementById('rc-patron').value,
    tipo_match: document.getElementById('rc-tipo').value,
    cod_asesor_scope: document.getElementById('rc-asesor').value,
    periodo_desde: document.getElementById('rc-desde').value,
    periodo_hasta: document.getElementById('rc-hasta').value,
    motivo: document.getElementById('rc-motivo').value,
    activo: 1
  };
  const res = await fetch('/api/admin/clientes', { method: 'POST', headers: _adminHeaders(), body: JSON.stringify(body) });
  const out = await res.json();
  if (!res.ok) { mostrarAlerta(out.detail || 'Error al guardar regla', true); return; }
  ev.target.reset();
  mostrarAlerta('Regla de cliente guardada y aplicada.');
  lastHistorico = null;
  await cargarAdminReglas();
  await cargarDashboard();
}

async function toggleReglaCliente(id) {
  const res = await fetch(`/api/admin/clientes/${id}/toggle`, { method: 'PATCH', headers: _adminHeaders() });
  if (!res.ok) { const o = await res.json(); mostrarAlerta(o.detail || 'Error', true); return; }
  lastHistorico = null;
  await cargarAdminReglas();
  await cargarDashboard();
}

async function eliminarReglaCliente(id) {
  if (!confirm('Eliminar esta regla de exclusion de cliente?')) return;
  const res = await fetch(`/api/admin/clientes/${id}`, { method: 'DELETE', headers: _adminHeaders() });
  if (!res.ok) { const o = await res.json(); mostrarAlerta(o.detail || 'Error', true); return; }
  lastHistorico = null;
  await cargarAdminReglas();
  await cargarDashboard();
}

async function crearReglaProducto(ev) {
  ev.preventDefault();
  const body = {
    patron_producto: document.getElementById('rp-patron').value,
    tipo_match: document.getElementById('rp-tipo').value,
    etiqueta_campana: document.getElementById('rp-campana').value || 'PROMOCION',
    excluir_de_embudo: document.getElementById('rp-excluir').checked ? 1 : 0,
    rastrear_en_promos: document.getElementById('rp-rastrear').checked ? 1 : 0,
    motivo: document.getElementById('rp-motivo').value,
    activo: 1
  };
  const res = await fetch('/api/admin/productos', { method: 'POST', headers: _adminHeaders(), body: JSON.stringify(body) });
  const out = await res.json();
  if (!res.ok) { mostrarAlerta(out.detail || 'Error al guardar producto', true); return; }
  ev.target.reset();
  document.getElementById('rp-excluir').checked = true;
  document.getElementById('rp-rastrear').checked = true;
  mostrarAlerta('Regla de producto/promocion guardada y aplicada.');
  lastHistorico = null;
  await cargarAdminReglas();
  await cargarDashboard();
}

async function toggleFlagProducto(id, campo, valor) {
  const res = await fetch(`/api/admin/productos/${id}`, { method: 'PATCH', headers: _adminHeaders(), body: JSON.stringify({ campo, valor }) });
  if (!res.ok) { const o = await res.json(); mostrarAlerta(o.detail || 'Error', true); return; }
  lastHistorico = null;
  await cargarAdminReglas();
  await cargarDashboard();
}

async function eliminarReglaProducto(id) {
  if (!confirm('Eliminar esta regla de producto?')) return;
  const res = await fetch(`/api/admin/productos/${id}`, { method: 'DELETE', headers: _adminHeaders() });
  if (!res.ok) { const o = await res.json(); mostrarAlerta(o.detail || 'Error', true); return; }
  lastHistorico = null;
  await cargarAdminReglas();
  await cargarDashboard();
}
