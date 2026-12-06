let _timerSesionesAdmin = null;

function _fmtHaceTiempo(seg) {
  const s = Number(seg || 0);
  if (s < 60) return `hace ${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `hace ${m} min`;
  const h = Math.floor(m / 60);
  return `hace ${h}h ${m % 60}m`;
}

async function cargarSesionesActivas() {
  const tbody = document.getElementById('tbody-admin-sesiones');
  if (!tbody) return;
  try {
    const res = await fetch('/api/auth/sesiones-activas');
    if (res.status === 403) {
      tbody.innerHTML = '<tr><td colspan="7" class="p-4 text-center text-xs text-slate-400">Acceso restringido a administradores.</td></tr>';
      return;
    }
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Error consultando sesiones');

    const elOn = document.getElementById('ses-kpi-online');
    const elTot = document.getElementById('ses-kpi-total');
    const elIps = document.getElementById('ses-kpi-ips');
    if (elOn) elOn.textContent = data.total_online ?? 0;
    if (elTot) elTot.textContent = data.total_sesiones ?? 0;
    if (elIps) elIps.textContent = data.ips_online ?? 0;

    const filas = data.sesiones || [];
    if (!filas.length) {
      tbody.innerHTML = '<tr><td colspan="7" class="p-4 text-center text-xs text-slate-400">Sin sesiones registradas aun.</td></tr>';
      return;
    }

    tbody.innerHTML = filas.map(s => {
      const badgeEst = s.en_linea
        ? '<span class="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800"><span class="w-1.5 h-1.5 rounded-full bg-emerald-500"></span>EN LINEA</span>'
        : '<span class="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-bold bg-slate-100 text-slate-600"><span class="w-1.5 h-1.5 rounded-full bg-slate-400"></span>INACTIVO</span>';
      const badgeOrigen = s.origen === 'Cloudflare'
        ? '<span class="ml-1 px-1.5 py-0.5 rounded text-[9px] font-semibold bg-sky-100 text-sky-800">Cloudflare</span>'
        : `<span class="ml-1 px-1.5 py-0.5 rounded text-[9px] font-semibold bg-slate-100 text-slate-600">${escHtml(s.origen || 'LAN')}</span>`;

      return `
        <tr class="hover:bg-slate-50">
          <td class="px-2.5 py-2 whitespace-nowrap">${badgeEst}</td>
          <td class="px-2.5 py-2">
            <div class="font-semibold text-slate-800">${escHtml(s.nombre)}</div>
            <div class="text-[10px] font-mono text-slate-500">${escHtml(s.username)}</div>
          </td>
          <td class="px-2.5 py-2 whitespace-nowrap">
            <span class="px-2 py-0.5 rounded text-[10px] font-bold bg-slate-100 text-slate-700">${escHtml(s.rol)}</span>
          </td>
          <td class="px-2.5 py-2 font-mono text-xs text-slate-800 whitespace-nowrap">${escHtml(s.ip)}${badgeOrigen}</td>
          <td class="px-2.5 py-2 text-xs text-slate-600 whitespace-nowrap">${escHtml(s.dispositivo)}</td>
          <td class="px-2.5 py-2 text-xs text-slate-700 whitespace-nowrap">${escHtml(s.ultimo_modulo)}</td>
          <td class="px-2.5 py-2 text-right whitespace-nowrap">
            <div class="text-xs font-semibold text-slate-800">${escHtml(s.ultima_actividad)}</div>
            <div class="text-[10px] text-slate-400">${_fmtHaceTiempo(s.hace_segundos)} (${s.hits} req)</div>
          </td>
        </tr>
      `;
    }).join('');
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="7" class="p-4 text-center text-xs text-rose-600">${escHtml(err.message || 'Error')}</td></tr>`;
  }
}

document.addEventListener('DOMContentLoaded', () => {
  if (_timerSesionesAdmin) clearInterval(_timerSesionesAdmin);
  _timerSesionesAdmin = setInterval(() => {
    const vAdmin = document.getElementById('vista-admin');
    if (vAdmin && !vAdmin.classList.contains('hidden') && !document.hidden) {
      cargarSesionesActivas();
    }
  }, 15000);
});
