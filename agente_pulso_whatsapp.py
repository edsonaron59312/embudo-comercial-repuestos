import argparse
import calendar
import json
import os
import sqlite3
import time
from datetime import datetime
from urllib.parse import quote_plus

import requests

from app_embudo.config import ASESORES_REPUESTOS
from app_embudo.integrations.spring_erp import open_spring_connection
from app_embudo.pdf_factura import _resolver_vendedor


def _cargar_env_local(path=".env"):
    if not os.path.exists(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, v = s.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and k not in os.environ:
                    os.environ[k] = v
    except Exception:
        pass


_cargar_env_local()

# ==============================================================================
# CONFIGURACION (configura en .env o variables de entorno)
# ==============================================================================
# Telegram Bot API (recomendado: gratis, instantaneo y sin bloqueos)
TELEGRAM_BOT_TOKEN = os.getenv("PULSO_TG_TOKEN", "")            # token entregado por @BotFather
TELEGRAM_CHAT_ID = os.getenv("PULSO_TG_CHAT_ID", "")            # tu chat_id (numero o grupo)

# WhatsApp destino compartido (formato internacional sin +, ej. 51961827971)
WHATSAPP_TELEFONO = os.getenv("PULSO_WA_PHONE", "51961827971")

# Opcion WA 1: Meta WhatsApp Cloud API (oficial)
WA_CLOUD_TOKEN = os.getenv("PULSO_WA_CLOUD_TOKEN", "")          # token de acceso Meta Graph API
WA_CLOUD_PHONE_ID = os.getenv("PULSO_WA_PHONE_ID", "")          # Phone Number ID en Meta Developers
WA_CLOUD_API_VER = os.getenv("PULSO_WA_CLOUD_VER", "v21.0")

# Opcion WA 2: Evolution API (self-hosted con QR)
EVO_URL = os.getenv("PULSO_EVO_URL", "").rstrip("/")            # ej. http://127.0.0.1:8080
EVO_APIKEY = os.getenv("PULSO_EVO_KEY", "")                     # apikey de Evolution API
EVO_INSTANCE = os.getenv("PULSO_EVO_INSTANCE", "")              # nombre de instancia conectada

# Opcion WA 3: CallMeBot (legacy, suele estar saturado)
CALLMEBOT_APIKEY = os.getenv("PULSO_WA_APIKEY", "")

CONFIG_DB_PATH = os.getenv("CONFIG_DB_PATH", "config_negocio.db")
ARCHIVO_ESTADO = "estado_agente_pulso.json"
ARCHIVO_LOG = os.path.join("logs", "pulso_alertas.log")
ORDEN_ZONAS = ("CENTRO", "NORTE", "SUR")


def _registrar_log(nivel, texto):
    try:
        os.makedirs(os.path.dirname(ARCHIVO_LOG), exist_ok=True)
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(ARCHIVO_LOG, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] [{nivel}] {texto}\n")
    except Exception:
        pass


def _norm_cod(val):
    s = str(val or "").strip()
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return s.zfill(3) if s.isdigit() else s


def _barra_progreso(pct, ancho=10):
    p = max(0.0, min(100.0, float(pct or 0.0)))
    llenos = int(round((p / 100.0) * ancho))
    return "█" * llenos + "░" * (ancho - llenos)


def _cargar_metas_mes(periodo_ym):
    metas_por_zona = {z: 0.0 for z in ORDEN_ZONAS}
    total_meta = 0.0
    if not os.path.exists(CONFIG_DB_PATH):
        return total_meta, metas_por_zona
    conn = sqlite3.connect(CONFIG_DB_PATH)
    try:
        rows = conn.execute(
            """
            SELECT UPPER(TRIM(COALESCE(ubi, ''))), SUM(COALESCE(meta_venta_usd, 0))
            FROM metas_asesores_periodo
            WHERE periodo = ?
            GROUP BY UPPER(TRIM(COALESCE(ubi, '')))
            """,
            (periodo_ym,),
        ).fetchall()
        for ubi, m_usd in rows:
            val = float(m_usd or 0.0)
            total_meta += val
            if ubi:
                metas_por_zona[ubi] = metas_por_zona.get(ubi, 0.0) + val
    except Exception:
        pass
    finally:
        conn.close()
    return round(total_meta, 2), {k: round(v, 2) for k, v in metas_por_zona.items()}


def _resolver_zona_vendedor(cod_vendedor):
    ck = _norm_cod(cod_vendedor)
    info = ASESORES_REPUESTOS.get(ck)
    if info and info.get("ubi"):
        return str(info["ubi"]).strip().upper()
    return "OTROS"


def cargar_estado_previo(fecha_hoy):
    if not os.path.exists(ARCHIVO_ESTADO):
        return None
    try:
        with open(ARCHIVO_ESTADO, "r", encoding="utf-8") as f:
            data = json.load(f)
        if data.get("fecha") == fecha_hoy:
            return data
    except Exception:
        pass
    return None


def guardar_estado(estado):
    with open(ARCHIVO_ESTADO, "w", encoding="utf-8") as f:
        json.dump(estado, f, ensure_ascii=False, indent=2)


def consultar_pulso_en_vivo(fecha_hoy):
    dt_hoy = datetime.strptime(fecha_hoy, "%Y-%m-%d")
    periodo_ym = dt_hoy.strftime("%Y-%m")
    primer_dia_mes = dt_hoy.strftime("%Y-%m-01")
    dias_mes = calendar.monthrange(dt_hoy.year, dt_hoy.month)[1]
    avance_esperado_pct = round((dt_hoy.day / dias_mes) * 100.0, 1)

    total_meta_mes, metas_por_zona = _cargar_metas_mes(periodo_ym)
    cods_repuestos = sorted({_norm_cod(c) for c in ASESORES_REPUESTOS.keys() if str(c).strip() and _norm_cod(c) != "001"})
    ph_vends = ",".join(["?"] * len(cods_repuestos))
    vends_variantes = list(cods_repuestos)
    # Incluir filtro exacto sobre Vendedor normalizado (3 digitos, sin oficina 001)
    sql_vend_filter = f"RIGHT('000' + LTRIM(RTRIM(ISNULL(Vendedor, ''))), 3) IN ({ph_vends})"

    conn = open_spring_connection()
    try:
        cur = conn.cursor()

        # 1. Comprobantes del dia - SOLO Asesores de Repuestos (excluye anulados, oficina 001 y series de unidades)
        cur.execute(
            f"""
            SELECT
                LTRIM(RTRIM(ISNULL(TipoComprobante, ''))) AS TipoComp,
                LTRIM(RTRIM(ISNULL(Vendedor, ''))) AS Vendedor,
                COUNT(*) AS Docs,
                CAST(SUM(
                    CASE
                        WHEN LTRIM(RTRIM(ISNULL(TipoComprobante, ''))) = 'NC' THEN -1.0
                        ELSE 1.0
                    END * (
                        CASE
                            WHEN ISNULL(MontoAfectoExt, 0) + ISNULL(MontoNoAfectoExt, 0) <> 0
                                THEN ISNULL(MontoAfectoExt, 0) + ISNULL(MontoNoAfectoExt, 0)
                            WHEN ISNULL(TipoCambio, 0) > 0
                                THEN (ISNULL(MontoAfectoLoc, 0) + ISNULL(MontoNoAfectoLoc, 0)) / TipoCambio
                            ELSE 0
                        END
                    )
                ) AS DECIMAL(18, 2)) AS NetoUSD
            FROM IN_Comprobante WITH (NOLOCK)
            WHERE CONVERT(DATE, FechaEmision) = ?
              AND LTRIM(RTRIM(ISNULL(Estado, ''))) <> 'AN'
              AND LTRIM(RTRIM(ISNULL(SerieDocumento, ''))) NOT IN ('FT01', 'FG01')
              AND LTRIM(RTRIM(ISNULL(TipoComprobante, ''))) IN ('FA', 'BV', 'NC')
              AND {sql_vend_filter}
            GROUP BY
                LTRIM(RTRIM(ISNULL(TipoComprobante, ''))),
                LTRIM(RTRIM(ISNULL(Vendedor, '')))
            """,
            (fecha_hoy, *vends_variantes),
        )
        rows_hoy = cur.fetchall()

        total_bruto_ventas = 0.0
        total_nc_usd = 0.0
        docs_venta = 0
        docs_nc = 0
        por_vendedor = {}
        zonas_hoy = {z: {"neto_usd": 0.0, "docs": 0, "nc": 0} for z in ORDEN_ZONAS}

        for tipo, vend, docs, neto in rows_hoy:
            monto = float(neto or 0.0)
            n_docs = int(docs or 0)
            vend_norm = _norm_cod(vend)
            zona = _resolver_zona_vendedor(vend_norm)
            zonas_hoy.setdefault(zona, {"neto_usd": 0.0, "docs": 0, "nc": 0})
            zonas_hoy[zona]["neto_usd"] += monto
            por_vendedor[vend_norm] = por_vendedor.get(vend_norm, 0.0) + monto
            if tipo == "NC":
                total_nc_usd += abs(monto)
                docs_nc += n_docs
                zonas_hoy[zona]["nc"] += n_docs
            else:
                total_bruto_ventas += monto
                docs_venta += n_docs
                zonas_hoy[zona]["docs"] += n_docs

        neto_post_nc = round(total_bruto_ventas - total_nc_usd, 2)

        # 2. Acumulado del mes hasta hoy SOLO Repuestos (para avance real vs meta)
        cur.execute(
            f"""
            SELECT
                LTRIM(RTRIM(ISNULL(Vendedor, ''))) AS Vendedor,
                CAST(SUM(
                    CASE
                        WHEN LTRIM(RTRIM(ISNULL(TipoComprobante, ''))) = 'NC' THEN -1.0
                        ELSE 1.0
                    END * (
                        CASE
                            WHEN ISNULL(MontoAfectoExt, 0) + ISNULL(MontoNoAfectoExt, 0) <> 0
                                THEN ISNULL(MontoAfectoExt, 0) + ISNULL(MontoNoAfectoExt, 0)
                            WHEN ISNULL(TipoCambio, 0) > 0
                                THEN (ISNULL(MontoAfectoLoc, 0) + ISNULL(MontoNoAfectoLoc, 0)) / TipoCambio
                            ELSE 0
                        END
                    )
                ) AS DECIMAL(18, 2)) AS NetoUSD
            FROM IN_Comprobante WITH (NOLOCK)
            WHERE CONVERT(DATE, FechaEmision) >= ?
              AND CONVERT(DATE, FechaEmision) <= ?
              AND LTRIM(RTRIM(ISNULL(Estado, ''))) <> 'AN'
              AND LTRIM(RTRIM(ISNULL(SerieDocumento, ''))) NOT IN ('FT01', 'FG01')
              AND LTRIM(RTRIM(ISNULL(TipoComprobante, ''))) IN ('FA', 'BV', 'NC')
              AND {sql_vend_filter}
            GROUP BY LTRIM(RTRIM(ISNULL(Vendedor, '')))
            """,
            (primer_dia_mes, fecha_hoy, *vends_variantes),
        )
        rows_mes = cur.fetchall()
        zonas_mes = {z: 0.0 for z in ORDEN_ZONAS}
        total_mes_usd = 0.0
        for vend, neto in rows_mes:
            monto = float(neto or 0.0)
            total_mes_usd += monto
            zona = _resolver_zona_vendedor(vend)
            zonas_mes[zona] = zonas_mes.get(zona, 0.0) + monto

        total_mes_usd = round(total_mes_usd, 2)
        avance_mes_pct = round((total_mes_usd * 100.0 / total_meta_mes), 1) if total_meta_mes > 0 else 0.0

        # Resolver nombres del Top 3 del dia (cache ASESORES_REPUESTOS primero)
        top_codigos = sorted(por_vendedor.items(), key=lambda x: x[1], reverse=True)[:3]
        top_asesores = []
        for cod, monto in top_codigos:
            info = ASESORES_REPUESTOS.get(cod)
            if info and info.get("nombre"):
                nom = info["nombre"]
            else:
                try:
                    nom = _resolver_vendedor(cur, cod) or cod
                except Exception:
                    nom = cod
            top_asesores.append((cod, str(nom).strip(), round(monto, 2)))

        # 3. Pedidos aprobados del dia pendientes de facturar
        cur.execute(
            """
            SELECT COUNT(*)
            FROM CM_Pedido WITH (NOLOCK)
            WHERE CONVERT(DATE, FechaEmision) = ?
              AND LTRIM(RTRIM(ISNULL(TipoPedidoCotizacion, ''))) = 'PE'
              AND LTRIM(RTRIM(ISNULL(Estado, ''))) IN ('AP', 'PE', 'PR')
              AND LTRIM(RTRIM(ISNULL(Vendedor, ''))) NOT IN ('', '001')
            """,
            (fecha_hoy,),
        )
        pedidos_pend = int(cur.fetchone()[0] or 0)

        return {
            "fecha": fecha_hoy,
            "periodo": periodo_ym,
            "hora": datetime.now().strftime("%H:%M"),
            "neto_post_nc": neto_post_nc,
            "docs_venta": docs_venta,
            "total_nc_usd": round(total_nc_usd, 2),
            "docs_nc": docs_nc,
            "pedidos_pendientes": pedidos_pend,
            "zonas_hoy": {k: {"neto_usd": round(v["neto_usd"], 2), "docs": v["docs"], "nc": v["nc"]} for k, v in zonas_hoy.items()},
            "total_mes_usd": total_mes_usd,
            "total_meta_mes": total_meta_mes,
            "avance_mes_pct": avance_mes_pct,
            "avance_esperado_pct": avance_esperado_pct,
            "zonas_mes": {k: round(v, 2) for k, v in zonas_mes.items()},
            "metas_por_zona": metas_por_zona,
            "top_asesores": top_asesores,
        }
    finally:
        conn.close()


def construir_mensaje(actual, previo):
    lineas = [
        f"*TRACTO PULSO — Corte {actual['fecha']} {actual['hora']}*",
        "",
        f"💵 *Hoy (Post-NC):* ${actual['neto_post_nc']:,.2f} ({actual['docs_venta']} fac.)",
    ]

    if previo:
        delta = actual["neto_post_nc"] - float(previo.get("neto_post_nc", 0.0))
        delta_docs = actual["docs_venta"] - int(previo.get("docs_venta", 0))
        signo = "+" if delta >= 0 else "-"
        lineas.append(
            f"⏱️ Desde {previo['hora']}: *{signo}${abs(delta):,.2f}* ({delta_docs:+d} fac.)"
        )
        nuevas_nc = actual["docs_nc"] - int(previo.get("docs_nc", 0))
        if nuevas_nc > 0:
            lineas.append(f"⚠️ ALERTA: {nuevas_nc} nueva(s) NC en la última hora.")

    lineas.append(
        f"↩️ Notas de Crédito hoy: -${actual['total_nc_usd']:,.2f} ({actual['docs_nc']} NC)"
    )
    lineas.append(f"📦 Pedidos pendientes hoy: {actual['pedidos_pendientes']}")

    # Desglose de ventas HOY por zona
    lineas.append("")
    lineas.append("*Ventas de HOY por Zona:*")
    base_hoy = max(actual["neto_post_nc"], 0.01)
    for z in list(ORDEN_ZONAS) + sorted(k for k in actual["zonas_hoy"] if k not in ORDEN_ZONAS):
        zd = actual["zonas_hoy"].get(z, {"neto_usd": 0.0, "docs": 0, "nc": 0})
        if z not in ORDEN_ZONAS and zd["neto_usd"] == 0 and zd["docs"] == 0:
            continue
        pct_z = max(0.0, zd["neto_usd"]) * 100.0 / base_hoy if actual["neto_post_nc"] > 0 else 0.0
        lineas.append(f"• {z}: ${zd['neto_usd']:,.2f} ({pct_z:.0f}%) · {zd['docs']} fac. / {zd['nc']} NC")

    # Avance acumulado del mes vs Meta
    if actual.get("total_meta_mes", 0) > 0:
        barra = _barra_progreso(actual["avance_mes_pct"])
        lineas.append("")
        lineas.append(f"*Avance del Mes ({actual['periodo']}):*")
        lineas.append(
            f"{barra} *{actual['avance_mes_pct']:.1f}%* (${actual['total_mes_usd']:,.0f} / ${actual['total_meta_mes']:,.0f})"
        )
        lineas.append(f"Ritmo calendario esperado: {actual['avance_esperado_pct']:.1f}%")
        for z in ORDEN_ZONAS:
            m_z = float(actual["metas_por_zona"].get(z, 0.0))
            v_z = float(actual["zonas_mes"].get(z, 0.0))
            p_z = (v_z * 100.0 / m_z) if m_z > 0 else 0.0
            lineas.append(f"• {z}: ${v_z:,.0f} / ${m_z:,.0f} ({p_z:.1f}%)")

    # Top 3 asesores del dia
    if actual["top_asesores"]:
        lineas.append("")
        lineas.append("*Top 3 Asesores hoy:*")
        for idx, (_, nom, mto) in enumerate(actual["top_asesores"], start=1):
            lineas.append(f"{idx}. {nom}: ${mto:,.2f}")

    return "\n".join(lineas)


def enviar_whatsapp_cloud_api(token, phone_id, destino, mensaje, api_ver="v21.0"):
    if not token or not phone_id or not destino:
        raise ValueError("Faltan PULSO_WA_CLOUD_TOKEN, PULSO_WA_PHONE_ID o PULSO_WA_PHONE en .env.")
    numero = "".join(ch for ch in str(destino) if ch.isdigit())
    url = f"https://graph.facebook.com/{api_ver}/{phone_id}/messages"
    resp = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        json={
            "messaging_product": "whatsapp",
            "to": numero,
            "type": "text",
            "text": {"preview_url": False, "body": mensaje},
        },
        timeout=20,
    )
    resp.raise_for_status()
    return resp.json()


def enviar_whatsapp_evolution(base_url, apikey, instance, destino, mensaje):
    if not base_url or not apikey or not instance or not destino:
        raise ValueError("Faltan PULSO_EVO_URL, PULSO_EVO_KEY, PULSO_EVO_INSTANCE o PULSO_WA_PHONE en .env.")
    numero = "".join(ch for ch in str(destino) if ch.isdigit())
    url = f"{base_url}/message/sendText/{quote_plus(instance)}"
    resp = requests.post(
        url,
        headers={
            "apikey": apikey,
            "Content-Type": "application/json",
        },
        json={
            "number": numero,
            "text": mensaje,
        },
        timeout=20,
    )
    resp.raise_for_status()
    return resp.json()


def enviar_whatsapp_callmebot(telefono, apikey, mensaje):
    if not apikey:
        raise ValueError("Falta configurar PULSO_WA_APIKEY en .env.")
    url = (
        f"https://api.callmebot.com/whatsapp.php"
        f"?phone={quote_plus(telefono)}"
        f"&text={quote_plus(mensaje)}"
        f"&apikey={quote_plus(apikey)}"
    )
    resp = requests.get(url, timeout=20)
    resp.raise_for_status()
    return resp.text.strip()


def enviar_telegram(token, chat_id, mensaje):
    if not token or not chat_id:
        raise ValueError("Faltan PULSO_TG_TOKEN y/o PULSO_TG_CHAT_ID en .env.")
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    resp = requests.post(
        url,
        json={
            "chat_id": chat_id,
            "text": mensaje,
            "parse_mode": "Markdown",
            "disable_web_page_preview": True,
        },
        timeout=20,
    )
    resp.raise_for_status()
    return resp.json()


def ejecutar_ciclo(canal="auto", prueba=False):
    fecha_hoy = datetime.now().strftime("%Y-%m-%d")
    previo = cargar_estado_previo(fecha_hoy)
    actual = consultar_pulso_en_vivo(fecha_hoy)
    mensaje = construir_mensaje(actual, previo)

    print("=== MENSAJE GENERADO ===")
    print(mensaje)
    print("========================")

    if prueba:
        print("[MODO PRUEBA] No se envio ni se sobrescribio el estado.")
        return

    enviados = []
    errores = []
    tg_ok = bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID)
    wa_cloud_ok = bool(WA_CLOUD_TOKEN and WA_CLOUD_PHONE_ID and WHATSAPP_TELEFONO)
    wa_evo_ok = bool(EVO_URL and EVO_APIKEY and EVO_INSTANCE and WHATSAPP_TELEFONO)
    wa_cmb_ok = bool(CALLMEBOT_APIKEY and WHATSAPP_TELEFONO)

    enviar_tg = canal in ("telegram", "ambos") or (canal == "auto" and tg_ok)
    quiere_wa = canal in ("whatsapp", "ambos", "meta", "evolution", "callmebot") or (
        canal == "auto" and (wa_cloud_ok or wa_evo_ok or wa_cmb_ok)
    )

    if not enviar_tg and not quiere_wa:
        msg_err = (
            "No hay canal configurado. Define en .env: Telegram (PULSO_TG_TOKEN + PULSO_TG_CHAT_ID) "
            "y/o WhatsApp Meta Cloud API (PULSO_WA_CLOUD_TOKEN + PULSO_WA_PHONE_ID), "
            "Evolution API (PULSO_EVO_URL + PULSO_EVO_KEY + PULSO_EVO_INSTANCE) o CallMeBot."
        )
        _registrar_log("ERROR", msg_err)
        raise ValueError(msg_err)

    if enviar_tg:
        try:
            enviar_telegram(TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, mensaje)
            enviados.append("Telegram")
            print("[OK] Telegram enviado.")
            _registrar_log("INFO", f"Telegram OK | hoy=${actual['neto_post_nc']:,.2f} | mes=${actual['total_mes_usd']:,.2f}")
        except Exception as exc:
            errores.append(f"Telegram: {exc}")
            print(f"[ERROR] Telegram fallo: {exc}")
            _registrar_log("ERROR", f"Telegram fallo: {exc}")

    if quiere_wa:
        # Prioridad: Meta Cloud API (oficial) -> Evolution API (QR) -> CallMeBot
        modo_wa = None
        if canal == "meta" or (canal in ("auto", "whatsapp", "ambos") and wa_cloud_ok):
            modo_wa = "meta"
        elif canal == "evolution" or (canal in ("auto", "whatsapp", "ambos") and wa_evo_ok):
            modo_wa = "evolution"
        elif canal == "callmebot" or (canal in ("auto", "whatsapp", "ambos") and wa_cmb_ok):
            modo_wa = "callmebot"

        if modo_wa == "meta":
            try:
                enviar_whatsapp_cloud_api(WA_CLOUD_TOKEN, WA_CLOUD_PHONE_ID, WHATSAPP_TELEFONO, mensaje, WA_CLOUD_API_VER)
                enviados.append("WhatsApp-Meta")
                print("[OK] WhatsApp (Meta Cloud API) enviado.")
                _registrar_log("INFO", f"WhatsApp-Meta OK | hoy=${actual['neto_post_nc']:,.2f} | mes=${actual['total_mes_usd']:,.2f}")
            except Exception as exc:
                errores.append(f"WhatsApp-Meta: {exc}")
                print(f"[ERROR] WhatsApp Meta fallo: {exc}")
                _registrar_log("ERROR", f"WhatsApp-Meta fallo: {exc}")
        elif modo_wa == "evolution":
            try:
                enviar_whatsapp_evolution(EVO_URL, EVO_APIKEY, EVO_INSTANCE, WHATSAPP_TELEFONO, mensaje)
                enviados.append("WhatsApp-Evolution")
                print("[OK] WhatsApp (Evolution API) enviado.")
                _registrar_log("INFO", f"WhatsApp-Evolution OK | hoy=${actual['neto_post_nc']:,.2f} | mes=${actual['total_mes_usd']:,.2f}")
            except Exception as exc:
                errores.append(f"WhatsApp-Evolution: {exc}")
                print(f"[ERROR] WhatsApp Evolution fallo: {exc}")
                _registrar_log("ERROR", f"WhatsApp-Evolution fallo: {exc}")
        elif modo_wa == "callmebot":
            try:
                resp = enviar_whatsapp_callmebot(WHATSAPP_TELEFONO, CALLMEBOT_APIKEY, mensaje)
                enviados.append("WhatsApp-CallMeBot")
                print(f"[OK] WhatsApp (CallMeBot) enviado. Respuesta API: {resp}")
                _registrar_log("INFO", f"WhatsApp-CallMeBot OK | hoy=${actual['neto_post_nc']:,.2f} | mes=${actual['total_mes_usd']:,.2f}")
            except Exception as exc:
                errores.append(f"WhatsApp-CallMeBot: {exc}")
                print(f"[ERROR] WhatsApp CallMeBot fallo: {exc}")
                _registrar_log("ERROR", f"WhatsApp-CallMeBot fallo: {exc}")
        else:
            msg_wa = "WhatsApp solicitado pero no hay proveedor configurado (Meta Cloud API, Evolution API o CallMeBot)."
            errores.append(msg_wa)
            print(f"[ERROR] {msg_wa}")
            _registrar_log("ERROR", msg_wa)

    if enviados:
        guardar_estado(actual)
        print(f"[OK] Estado guardado ({', '.join(enviados)}).")
    if errores and not enviados:
        raise RuntimeError(" | ".join(errores))


def main():
    parser = argparse.ArgumentParser(description="Agente horario de ventas por Telegram y/o WhatsApp.")
    parser.add_argument("--prueba", action="store_true", help="Solo muestra el mensaje en consola.")
    parser.add_argument(
        "--canal",
        choices=["auto", "telegram", "whatsapp", "meta", "evolution", "callmebot", "ambos"],
        default="auto",
    )
    parser.add_argument("--loop", action="store_true", help="Ejecuta continuamente cada --intervalo segundos.")
    parser.add_argument("--intervalo", type=int, default=3600, help="Segundos entre envios en modo --loop (default 3600 = 1h).")
    parser.add_argument("--hora-inicio", type=int, default=8, help="Hora inicio de envio diario (0-23).")
    parser.add_argument("--hora-fin", type=int, default=20, help="Hora fin de envio diario (0-23).")
    args = parser.parse_args()

    if not args.loop:
        ejecutar_ciclo(canal=args.canal, prueba=args.prueba)
        return

    print(
        f"[AGENTE] Modo horario activo: canal={args.canal}, cada {args.intervalo}s, "
        f"horario {args.hora_inicio:02d}:00-{args.hora_fin:02d}:00."
    )
    while True:
        hora_actual = datetime.now().hour
        if args.hora_inicio <= hora_actual <= args.hora_fin:
            try:
                ejecutar_ciclo(canal=args.canal, prueba=args.prueba)
            except Exception as exc:
                print(f"[ERROR] {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}: {exc}")
        else:
            print(f"[PAUSA] Fuera de horario ({hora_actual:02d}:xx). Esperando proximo ciclo.")
        time.sleep(max(60, args.intervalo))


if __name__ == "__main__":
    main()
