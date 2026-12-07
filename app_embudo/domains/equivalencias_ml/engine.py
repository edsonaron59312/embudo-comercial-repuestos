import json
import math
import os
import re
import sqlite3
import time
from collections import defaultdict
from datetime import datetime
from typing import Dict, List, Optional, Set, Tuple

import joblib
import numpy as np
from scipy.sparse import hstack
from sklearn.decomposition import TruncatedSVD
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import normalize

from app_embudo.config import DB_CACHE

MODEL_DIR = os.path.join(os.path.dirname(os.path.abspath(DB_CACHE)), "models")
MODEL_PATH = os.path.join(MODEL_DIR, "equivalencias_sklearn_v2.joblib")

_RUNTIME_ARTIFACT = None
_RUNTIME_MTIME = 0.0

SINONIMOS_REEMPLAZO = [
    (re.compile(r"\b(TURBOCOMPRESOR|TURBOALIMENTADOR)\b"), "TURBO"),
    (re.compile(r"\b(RODAMIENTO|RODAMIENTOS|COJINETE)\b"), "RODAJE"),
    (re.compile(r"\b(EMPAQUETADURA|EMPAQUETADURAS|JUNTA|GASKET)\b"), "EMPAQUE"),
    (re.compile(r"\b(OIL\s+SEAL|SELLO\s+DE\s+ACEITE|RETENES)\b"), "RETEN"),
    (re.compile(r"\b(MOTOR\s+DE\s+ARRANQUE|STARTER)\b"), "ARRANCADOR"),
    (re.compile(r"\b(PASTILLAS)\b"), "PASTILLA"),
    (re.compile(r"\b(ZAPATAS)\b"), "ZAPATA"),
    (re.compile(r"\b(AMORTIGUADORES|SHOCK\s+ABSORBER)\b"), "AMORTIGUADOR"),
    (re.compile(r"\b(FILTROS|FILTER)\b"), "FILTRO"),
    (re.compile(r"\b(SENSORES)\b"), "SENSOR"),
    (re.compile(r"\b(INYECTOR|INYECTORES|INJECTOR)\b"), "INYECTOR"),
    (re.compile(r"\b(IZQUIERDO|IZQUIERDA|LEFT)\b"), "LH"),
    (re.compile(r"\b(DERECHO|DERECHA|RIGHT)\b"), "RH"),
    (re.compile(r"\b(DELANTERO|DELANTERA|FRONT)\b"), "DEL"),
    (re.compile(r"\b(POSTERIOR|TRASERO|TRASERA|REAR)\b"), "POST"),
    (re.compile(r"\b(SUPERIOR|UPPER)\b"), "SUP"),
    (re.compile(r"\b(INFERIOR|LOWER)\b"), "INF"),
]

STOPWORDS_DESC = {
    "DE", "DEL_", "LA", "EL", "LOS", "LAS", "PARA", "CON", "SIN", "POR", "UND",
    "THE", "FOR", "AND", "WITH", "ASSY", "COMPLETO", "COMPLETA", "TIPO", "USO",
}

VALORES_GENERICOS_PARTE = {
    "", "-", ".", "0", "00", "000", "0000", "S/N", "SN", "N/A", "NA", "SIN",
    "NONE", "NULL", "UND", "PZA", "KIT", "JGO", "VARIOS", "LOCAL",
}

SUFIJOS_COMERCIALES = (
    "CH", "EX", "SOB", "IMP", "LOC", "ORI", "OEM", "ALT", "NAC", "GEN",
)

MOTORES_PATRONES = [
    ("ISF2.8", re.compile(r"\bISF\s*2\.?8\b")),
    ("ISF3.8", re.compile(r"\bISF\s*3\.?8\b")),
    ("ISG11", re.compile(r"\bISG\s*11\b")),
    ("ISG12", re.compile(r"\bISG\s*12\b")),
    ("ISM11", re.compile(r"\bISM\s*11\b")),
    ("ISX15", re.compile(r"\b(ISX\s*15|ISX)\b")),
    ("X13", re.compile(r"\bX\s*13\b")),
    ("L9", re.compile(r"\b(ISL|L9|6LTAA)\b")),
    ("6BT", re.compile(r"\b(6BT|6BTA|ISB\s*5\.?9)\b")),
    ("6CT", re.compile(r"\b(6CT|6CTA|ISC\s*8\.?3)\b")),
    ("BJ493", re.compile(r"\b(BJ\s*493|493ZLQ)\b")),
    ("4J28TC", re.compile(r"\b4J28(TC)?\b")),
    ("DAM15", re.compile(r"\b(DAM15R?|4A15)\b")),
    ("DAM16", re.compile(r"\bDAM16R?\b")),
    ("WP10", re.compile(r"\bWP\s*10\b")),
    ("WP12", re.compile(r"\bWP\s*12\b")),
    ("WP13", re.compile(r"\bWP\s*13\b")),
    ("WP7", re.compile(r"\bWP\s*7\b")),
]

SUBTIPOS_ESTRICTO = {
    "FILTRO": ("ACEITE", "AIRE", "COMBUSTIBLE", "SEPARADOR", "CABINA", "HIDRAULICO", "UREA", "AGUA", "GAS", "CAJA"),
    "BOMBA": ("AGUA", "ACEITE", "COMBUSTIBLE", "DIRECCION", "FRENO", "EMBRAGUE", "UREA", "INYECCION", "HIDRAULICA"),
    "SENSOR": ("PRESION", "TEMPERATURA", "VELOCIDAD", "POSICION", "OXIGENO", "NOX", "NIVEL", "ABS", "CIGUENAL", "LEVAS"),
    "VALVULA": ("ADMISION", "ESCAPE", "RELE", "PEDAL", "DESCARGA", "EGR", "RETENCION", "SOLENOIDE", "PROTECCION"),
}

REGEX_FLUIDO_QUIMICO = re.compile(
    r"\b(UREA|AUS32|BLUE\s*DEF|ADBLUE|ACEITE|LUBRICANTE|GRASA|REFRIGERANTE|COOLANT|"
    r"ANTICONGELANTE|LIQUIDO|ADITIVO|SILICONA|SELLADOR|LOCTITE|TRABADOR|LIMPIADOR|"
    r"LIMPIA|AFLOJATODO|DESENGRASANTE|SHAMPOO|FLUIDO|HIDROLINA|ATF|AGUA\s+DESTILADA|"
    r"ELECTROLITO|SOLUCION|PASTA|SPRAY|AEROSOL|FRASCO|FCO|GALONERA|GRANEL)\b"
)

REGEX_CILINDRADA_MOTOR = re.compile(
    r"\b(?:ISF|ISG|ISM|ISX|ISB|ISC|ISL|WP|CUMMINS|WEICHAI|MOTOR)\s*\d+(?:\.\d+)?\s*L\b"
)

REGEX_VOL_ML = re.compile(r"(?<![A-Z0-9])(\d+(?:\.\d+)?)\s*(ML|CC|CM3)\b")
REGEX_VOL_LT = re.compile(r"(?<![A-Z0-9])(\d+(?:\.\d+)?)\s*(LT|LTS|LTR|LITRO|LITROS)\b")
REGEX_VOL_L_SOLO = re.compile(r"(?<![A-Z0-9\.])(\d{1,3}(?:\.\d)?)\s*L\b")
REGEX_VOL_GLN = re.compile(r"(?<![A-Z0-9])(\d+(?:\.\d+)?)\s*(GLN|GLNS|GAL|GALON|GALONES)\b")
REGEX_VOL_FRAC_GLN = re.compile(r"\b(1/4|1/8)\s*(GLN|GAL|GALON)\b")
REGEX_VOL_QT = re.compile(r"(?<![A-Z0-9])(\d+(?:\.\d+)?)\s*(QT|QTS|CUARTO|CUARTOS)\b")
REGEX_VOL_OZ = re.compile(r"(?<![A-Z0-9])(\d+(?:\.\d+)?)\s*(OZ|ONZ|ONZA|ONZAS|FL\.?\s*OZ)\b")
REGEX_VOL_1GLN_SOLO = re.compile(r"\b(GLN|GALONERA|UN\s+GALON)\b")
REGEX_VOL_1QT_SOLO = re.compile(r"\b(CUARTO\s+DE\s+GALON|UN\s+CUARTO)\b")

REGEX_MASA_GR = re.compile(r"(?<![A-Z0-9])(\d+(?:\.\d+)?)\s*(GR|GRS|GRAMO|GRAMOS)\b")
REGEX_MASA_KG = re.compile(r"(?<![A-Z0-9])(\d+(?:\.\d+)?)\s*(KG|KGS|KILO|KILOS|KILOGRAMOS)\b")
REGEX_MASA_LB = re.compile(r"(?<![A-Z0-9])(\d+(?:\.\d+)?)\s*(LB|LBS|LIBRA|LIBRAS)\b")

REGEX_MULTIPACK = re.compile(r"\b(?:CAJA|PACK|DISPLAY|PAQUETE|BLISTER)\s*(?:DE\s*|X\s*)(\d{2,4})\b")
REGEX_SAE_VISC = re.compile(r"\b(\d{1,2}W\-?\d{2,3}|SAE\s*\d{2,3})\b")
REGEX_DOT_SPEC = re.compile(r"\bDOT\s*([345](?:\.1)?)\b")
REGEX_API_GL = re.compile(r"\bGL\-?([45])\b")

REGEX_MEDIDA_DIM = re.compile(r"\b\d{2,4}(?:\.\d+)?X\d{2,4}(?:\.\d+)?(?:X\d{1,4}(?:\.\d+)?)?\b")
REGEX_LLANTA = re.compile(r"\b\d{2,3}(?:/\d{2})?R\d{2}(?:\.\d)?\b")
REGEX_RATIO = re.compile(r"\b(?:RATIO\s*)?(\d\.\d{2,3})\b")
REGEX_DIENTES = re.compile(r"\b(?:Z\s*=\s*|Z)(\d{2,3})\b|\b(\d{2,3})\s*DIENTES\b")
REGEX_MARCHA = re.compile(r"\b(1RA|2DA|3RA|4TA|5TA|6TA|REVERSA|RETROCESO)\b")
REGEX_SOBREMEDIDA = re.compile(r"\b(STD|0\.25|0\.50|0\.75|1\.00|\+0\.25|\+0\.50)\b")
REGEX_PIEZA_SOBREMEDIDA = re.compile(r"\b(PISTON|ANILLO|ANILLOS|METAL|METALES|BANCADA|BIELA|AXIAL|CAMISA)\b")
REGEX_NORMA_Q_GB = re.compile(r"^(Q150|Q151|Q184|Q214|Q340|Q341|Q401|Q403|GB\d{2,4})([A-Z0-9]*)$")
REGEX_FOTON_3DIG = re.compile(r"^(?:[A-Z]{1,3}\d{0,4})?(10[0-5]|11\d|12\d|13\d|16\d|17\d|22\d|24\d|30\d|310|35\d)\d{4,}")

FOTON_3DIG_NOMBRES = {
    "10": "Motor / Bloque / Culata (100-105)",
    "11": "Inyeccion y Combustible (110-119)",
    "12": "Admision / Escape / Turbo (120-129)",
    "13": "Refrigeracion / Radiador (130-139)",
    "16": "Conjunto Embrague (160-169)",
    "17": "Transmision Mecanica (170-179)",
    "22": "Cardan y Crucetas (220-229)",
    "24": "Diferencial y Corona (240-249)",
    "30": "Eje Delantero y Direccion (300-310)",
    "31": "Eje Delantero y Direccion (300-310)",
    "35": "Sistema de Frenos (350-359)",
}

FEATURE_NAMES = [
    "cos_svd_hibrido",
    "cos_tfidf_desc",
    "cos_char_codigos",
    "head_noun_exact",
    "code_root_exact",
    "part_num_signal",
    "lcs_code_ratio",
    "jaccard_desc_tokens",
    "jaccard_app_tokens",
    "shared_oem_tokens",
    "engine_compat",
    "pack_compat_signal",
    "same_pack_clase",
    "same_foton_3dig",
    "same_linea_erp",
    "same_unidad_med",
    "cost_diff_log",
]


def _asegurar_tabla_feedback(con: sqlite3.Connection):
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS ml_equivalencias_feedback (
            sku_a TEXT,
            sku_b TEXT,
            decision TEXT,
            usuario TEXT,
            motivo TEXT,
            creado_en TEXT,
            PRIMARY KEY (sku_a, sku_b)
        )
        """
    )


def _limpiar_texto_basico(txt: str) -> str:
    s = str(txt or "").upper().strip()
    s = (
        s.replace("Á", "A").replace("É", "E").replace("Í", "I")
        .replace("Ó", "O").replace("Ú", "U").replace("Ñ", "N")
    )
    for pat, rep in SINONIMOS_REEMPLAZO:
        s = pat.sub(rep, s)
    s = re.sub(r"[^A-Z0-9\./\-\+ ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _normalizar_raiz_codigo(raw: str) -> Tuple[str, str]:
    c = str(raw or "").strip().upper()
    if not c or c in VALORES_GENERICOS_PARTE:
        return "", ""
    c = re.sub(r"^\([A-Z0-9]{1,3}\)", "", c).strip()
    alnum = re.sub(r"[^A-Z0-9]", "", c)
    if len(alnum) < 4 or alnum in VALORES_GENERICOS_PARTE:
        return "", ""

    raiz = alnum
    for suf in SUFIJOS_COMERCIALES:
        if raiz.endswith(suf) and len(raiz) - len(suf) >= 5:
            cand = raiz[: -len(suf)]
            if sum(ch.isdigit() for ch in cand) >= 3:
                raiz = cand
                break

    sin_ceros = raiz.lstrip("0")
    if len(sin_ceros) < 5:
        sin_ceros = raiz
    return alnum, sin_ceros


def _decodificar_norma_estandar(sku_alnum: str) -> str:
    m = REGEX_NORMA_Q_GB.match(sku_alnum)
    if not m:
        return ""
    pref, rest = m.group(1), m.group(2)
    nums = re.findall(r"\d+", rest)
    spec = nums[0] if nums else rest
    if pref in ("Q150", "Q151"):
        if len(spec) in (4, 5):
            return f"Perno Hexagonal Est. M{int(spec[:2])}x{int(spec[2:])}mm ({pref})"
        return f"Perno Estandar Serie {pref}-{rest}"
    if pref in ("Q340", "Q341"):
        return f"Tuerca Hexagonal Est. M{spec} ({pref})"
    if pref == "Q401":
        return f"Arandela Plana Est. M{spec} (Q401)"
    if pref == "Q403":
        return f"Arandela Presion Grower M{spec} (Q403)"
    if pref.startswith("GB"):
        return f"Pieza Estandar Norma China {pref}{rest}"
    return ""


def _extraer_presentacion_envase(full_norm: str, unidad_cod: str, linea_cod: str) -> dict:
    es_fluido = bool(linea_cod == "ACH" or REGEX_FLUIDO_QUIMICO.search(full_norm))
    txt_sin_motor = REGEX_CILINDRADA_MOTOR.sub(" ", full_norm)

    es_granel = bool(re.search(r"\bGRANEL\b", txt_sin_motor))
    pack_mult = 1
    m_mp = REGEX_MULTIPACK.search(txt_sin_motor)
    if m_mp:
        pack_mult = max(1, int(m_mp.group(1)))

    vol_ml = 0.0
    vol_lbl = ""

    m_ml = REGEX_VOL_ML.search(txt_sin_motor)
    m_lt = REGEX_VOL_LT.search(txt_sin_motor)
    m_gln = REGEX_VOL_GLN.search(txt_sin_motor)
    m_fgln = REGEX_VOL_FRAC_GLN.search(txt_sin_motor)
    m_qt = REGEX_VOL_QT.search(txt_sin_motor)
    m_oz = REGEX_VOL_OZ.search(txt_sin_motor)

    if m_gln:
        v = float(m_gln.group(1))
        vol_ml = round(v * 3785.41, 1)
        v_txt = int(v) if v.is_integer() else v
        vol_lbl = f"{v_txt} GLN"
    elif m_fgln:
        frac = m_fgln.group(1)
        vol_ml = 946.4 if frac == "1/4" else 473.2
        vol_lbl = f"{frac} GLN"
    elif m_lt:
        v = float(m_lt.group(1))
        vol_ml = round(v * 1000.0, 1)
        v_txt = int(v) if v.is_integer() else v
        vol_lbl = f"{v_txt} LT"
    elif m_ml:
        v = float(m_ml.group(1))
        vol_ml = round(v, 1)
        v_txt = int(v) if v.is_integer() else v
        vol_lbl = f"{v_txt} ML"
    elif m_qt:
        v = float(m_qt.group(1))
        vol_ml = round(v * 946.35, 1)
        v_txt = int(v) if v.is_integer() else v
        vol_lbl = f"{v_txt} QT"
    elif m_oz:
        v = float(m_oz.group(1))
        vol_ml = round(v * 29.57, 1)
        v_txt = int(v) if v.is_integer() else v
        vol_lbl = f"{v_txt} OZ ({int(round(vol_ml))} ML)"
    else:
        # Buscar '20L' o '175L' cuando no es cilindrada de motor
        m_l = REGEX_VOL_L_SOLO.search(txt_sin_motor)
        if m_l and (es_fluido or any(k in txt_sin_motor for k in ("TANQUE", "ESTANQUE", "BALDE", "CILINDRO", "BIDON"))):
            v = float(m_l.group(1))
            if v not in (2.8, 3.8, 4.5, 5.9, 6.7, 8.3, 8.9, 10.8, 11.8):
                vol_ml = round(v * 1000.0, 1)
                v_txt = int(v) if v.is_integer() else v
                vol_lbl = f"{v_txt} LT"
        elif REGEX_VOL_1GLN_SOLO.search(txt_sin_motor) or unidad_cod in ("GLN", "GAL"):
            vol_ml = 3785.4
            vol_lbl = "1 GLN"
        elif REGEX_VOL_1QT_SOLO.search(txt_sin_motor):
            vol_ml = 946.4
            vol_lbl = "1 QT"

    mass_g = 0.0
    mass_lbl = ""
    if vol_ml <= 0:
        m_kg = REGEX_MASA_KG.search(txt_sin_motor)
        m_gr = REGEX_MASA_GR.search(txt_sin_motor)
        m_lb = REGEX_MASA_LB.search(txt_sin_motor)
        if m_kg and (es_fluido or "GRASA" in txt_sin_motor or "SOLDAD" in txt_sin_motor or "PASTA" in txt_sin_motor):
            v = float(m_kg.group(1))
            mass_g = round(v * 1000.0, 1)
            v_txt = int(v) if v.is_integer() else v
            mass_lbl = f"{v_txt} KG"
        elif m_gr:
            v = float(m_gr.group(1))
            mass_g = round(v, 1)
            v_txt = int(v) if v.is_integer() else v
            mass_lbl = f"{v_txt} GR"
        elif m_lb and (es_fluido or "GRASA" in txt_sin_motor):
            v = float(m_lb.group(1))
            mass_g = round(v * 453.59, 1)
            v_txt = int(v) if v.is_integer() else v
            mass_lbl = f"{v_txt} LB"

    # Clasificar tipo de contenedor / formato comercial
    envase_tipo = ""
    if es_granel:
        envase_tipo = "GRANEL"
    elif re.search(r"\b(SPRAY|AEROSOL)\b", txt_sin_motor):
        envase_tipo = "SPRAY"
    elif re.search(r"\b(FRASCO|FRASCOS|FCO|BOTELLA|POTE|POMO)\b", txt_sin_motor) and not re.search(r"\bBOTELLA\s+(DE\s+)?(DIRECCION|HIDRAULICA|SUSPENSION)\b", txt_sin_motor):
        envase_tipo = "FRASCO"
    elif es_fluido and re.search(r"\b(TUBO|CARTUCHO|JERINGA|SACHET)\b", txt_sin_motor):
        envase_tipo = "TUBO"
    elif es_fluido and re.search(r"\b(CILINDRO|TAMBOR|DRUM|TONEL)\b", txt_sin_motor):
        envase_tipo = "CILINDRO"
        if vol_ml <= 0 and mass_g <= 0:
            vol_ml = 208197.6
            vol_lbl = "55 GLN"
    elif es_fluido and re.search(r"\b(BALDE|BIDON|CANECA)\b", txt_sin_motor):
        envase_tipo = "BALDE"
    elif vol_ml > 0:
        if vol_ml <= 1200:
            envase_tipo = "ENVASE_CHICO"
        elif vol_ml <= 6000:
            envase_tipo = "GALONERA"
        elif vol_ml <= 30000:
            envase_tipo = "BALDE"
        elif vol_ml >= 180000:
            envase_tipo = "CILINDRO"
        else:
            envase_tipo = "CONTENEDOR_MED"
    elif mass_g > 0:
        if mass_g <= 1200:
            envase_tipo = "ENVASE_CHICO"
        elif mass_g <= 25000:
            envase_tipo = "BALDE"
        else:
            envase_tipo = "CILINDRO"

    # Categoria macro de filtro para la interfaz
    if es_granel:
        pack_clase = "GRANEL"
    elif envase_tipo in ("FRASCO", "SPRAY", "TUBO", "ENVASE_CHICO"):
        pack_clase = "FRASCO_SPRAY_CHICO"
    elif envase_tipo == "GALONERA":
        pack_clase = "GALONERA_CUARTO"
    elif envase_tipo == "BALDE":
        pack_clase = "BALDE_20L"
    elif envase_tipo == "CILINDRO":
        pack_clase = "CILINDRO_55GLN"
    else:
        pack_clase = "PIEZA_ESTANDAR"

    partes_lbl = []
    if envase_tipo in ("GRANEL", "FRASCO", "SPRAY", "TUBO", "BALDE", "CILINDRO"):
        partes_lbl.append(envase_tipo)
    if vol_lbl:
        partes_lbl.append(vol_lbl)
    elif mass_lbl:
        partes_lbl.append(mass_lbl)
    if pack_mult > 1:
        partes_lbl.append(f"PACK X{pack_mult}")

    presentacion_str = " ".join(partes_lbl).strip()
    return {
        "es_fluido": es_fluido,
        "es_granel": es_granel,
        "vol_ml": vol_ml,
        "mass_g": mass_g,
        "pack_mult": pack_mult,
        "envase_tipo": envase_tipo,
        "pack_clase": pack_clase,
        "presentacion_str": presentacion_str,
    }


def _compatibilidad_presentacion(pk1: dict, pk2: dict) -> int:
    """Retorna -1 si hay incompatibilidad dura de envase/volumen/peso, +1 si coinciden exactamente en envase/volumen, 0 neutro."""
    if pk1["es_granel"] != pk2["es_granel"]:
        return -1
    if pk1["pack_mult"] != pk2["pack_mult"]:
        return -1

    # Ambos tienen volumen fisico medido en ml (tolerancia +-3.5%: une 55 GLN = 208.2L con 208 LT, separa 1 GLN = 3.785L de 4 LT y 20 LT)
    if pk1["vol_ml"] > 0 and pk2["vol_ml"] > 0:
        hi = max(pk1["vol_ml"], pk2["vol_ml"])
        lo = min(pk1["vol_ml"], pk2["vol_ml"])
        if (hi - lo) / lo > 0.035:
            return -1
        return 1

    # Si es fluido/quimico y solo uno declara volumen grande (balde/cilindro/galonera) mientras el otro no declara o tiene otro envase
    if pk1["es_fluido"] or pk2["es_fluido"]:
        if (pk1["vol_ml"] > 0) != (pk2["vol_ml"] > 0):
            return -1
        if (pk1["mass_g"] > 0) != (pk2["mass_g"] > 0):
            return -1
        if pk1["envase_tipo"] and pk2["envase_tipo"] and pk1["envase_tipo"] != pk2["envase_tipo"]:
            # Permitir BALDE <-> CONTENEDOR_MED solo si ya pasaron volumen igual
            return -1

    if pk1["mass_g"] > 0 and pk2["mass_g"] > 0:
        hi = max(pk1["mass_g"], pk2["mass_g"])
        lo = min(pk1["mass_g"], pk2["mass_g"])
        if (hi - lo) / lo > 0.035:
            return -1
        return 1

    if pk1["es_granel"] and pk2["es_granel"]:
        return 1
    if pk1["envase_tipo"] and pk1["envase_tipo"] == pk2["envase_tipo"]:
        return 1
    return 0


def _extraer_perfil_sku(
    sku: str,
    desc_local: str,
    desc_comp: str,
    desc_ing: str,
    num_parte: str,
    cod_interno: str,
    modelo: str,
    unidad_cod: str,
    linea_cod: str,
    item_precio_cod: str,
    cod_barras2: str,
) -> dict:
    base_txt = desc_comp if len(str(desc_comp or "").strip()) >= len(str(desc_local or "").strip()) else desc_local
    if "//" in str(base_txt or ""):
        partes_slash = str(base_txt).split("//", 1)
        raw_desc, raw_app = partes_slash[0], partes_slash[1]
    else:
        raw_desc, raw_app = str(base_txt or ""), ""

    desc_norm = _limpiar_texto_basico(raw_desc)
    app_norm = _limpiar_texto_basico(f"{raw_app} {modelo}")
    ing_norm = _limpiar_texto_basico(desc_ing)
    full_norm = f"{desc_norm} {app_norm}".strip()

    palabras_desc = [
        w for w in re.split(r"[\s/\-]+", desc_norm)
        if len(w) >= 3 and w not in STOPWORDS_DESC and not w.isdigit()
    ]
    noun_1 = palabras_desc[0] if palabras_desc else "GENERICO"
    head_noun = noun_1
    if noun_1 in SUBTIPOS_ESTRICTO:
        for sub in SUBTIPOS_ESTRICTO[noun_1]:
            if re.search(rf"\b{sub}\b", desc_norm):
                head_noun = f"{noun_1}_{sub}"
                break
    elif len(palabras_desc) >= 2 and noun_1 in ("KIT", "JGO", "JUEGO", "CONJUNTO", "TAPA", "SOPORTE", "EJE", "CILINDRO", "PLATO", "DISCO"):
        head_noun = f"{noun_1}_{palabras_desc[1]}"

    has_lh = bool(re.search(r"\bLH\b", full_norm))
    has_rh = bool(re.search(r"\bRH\b", full_norm))
    side_lr = "BOTH" if (has_lh and has_rh) else ("LH" if has_lh else ("RH" if has_rh else ""))

    has_del = bool(re.search(r"\bDEL\b", desc_norm))
    has_post = bool(re.search(r"\bPOST\b", desc_norm))
    side_fb = "BOTH" if (has_del and has_post) else ("DEL" if has_del else ("POST" if has_post else ""))

    has_sup = bool(re.search(r"\bSUP\b", desc_norm))
    has_inf = bool(re.search(r"\bINF\b", desc_norm))
    side_ud = "BOTH" if (has_sup and has_inf) else ("SUP" if has_sup else ("INF" if has_inf else ""))

    volt = "24V" if re.search(r"\b24\s*V\b", full_norm) else ("12V" if re.search(r"\b12\s*V\b", full_norm) else "")

    oversize = ""
    if REGEX_PIEZA_SOBREMEDIDA.search(desc_norm):
        m_ov = REGEX_SOBREMEDIDA.search(full_norm)
        if m_ov:
            oversize = m_ov.group(1).replace("+", "")

    strict_specs = set()
    for dm in REGEX_MEDIDA_DIM.findall(full_norm):
        strict_specs.add(f"DIM:{dm}")
    for ll in REGEX_LLANTA.findall(full_norm):
        strict_specs.add(f"TIRE:{ll}")
    if any(k in desc_norm for k in ("CORONA", "PINON", "DIFERENCIAL", "RATIO", "RELACION")):
        for rt in REGEX_RATIO.findall(full_norm):
            strict_specs.add(f"RATIO:{rt}")
    for dt1, dt2 in REGEX_DIENTES.findall(full_norm):
        strict_specs.add(f"Z:{dt1 or dt2}")
    if any(k in full_norm for k in ("CAJA", "SINCRONIZADOR", "ENGRANAJE", "PINON", "T18R", "T25R")):
        for mc in REGEX_MARCHA.findall(full_norm):
            strict_specs.add(f"GEAR:{'REV' if mc in ('REVERSA', 'RETROCESO') else mc}")
        if "T18R" in full_norm:
            strict_specs.add("BOX:T18R")
        if "T25R" in full_norm:
            strict_specs.add("BOX:T25R")

    # Candados de viscosidad SAE, norma DOT y API GL para fluidos/lubricantes
    for visc in REGEX_SAE_VISC.findall(full_norm):
        strict_specs.add(f"SAE:{visc.replace('-', '').replace(' ', '')}")
    for dot_m in REGEX_DOT_SPEC.findall(full_norm):
        strict_specs.add(f"DOT:{dot_m}")
    for gl_m in REGEX_API_GL.findall(full_norm):
        strict_specs.add(f"APIGL:{gl_m}")

    pack_info = _extraer_presentacion_envase(full_norm, str(unidad_cod or "").upper(), str(linea_cod or "").upper())

    sku_clean, sku_root = _normalizar_raiz_codigo(sku)
    m_qgb = REGEX_NORMA_Q_GB.match(sku_clean)
    norma_qgb_spec = f"{m_qgb.group(1)}:{m_qgb.group(2)}" if m_qgb else ""
    norma_qgb_label = _decodificar_norma_estandar(sku_clean) if m_qgb else ""

    engines = frozenset(ename for ename, epat in MOTORES_PATRONES if epat.search(full_norm))

    roots = set()
    part_clean, part_root = _normalizar_raiz_codigo(num_parte)
    cint_clean, cint_root = _normalizar_raiz_codigo(cod_interno)
    iprec_clean, _ = _normalizar_raiz_codigo(item_precio_cod)
    cb2_clean, cb2_root = _normalizar_raiz_codigo(cod_barras2)

    for cand in (sku_clean, sku_root, part_clean, part_root, cint_clean, cint_root, cb2_clean, cb2_root):
        if cand and len(cand) >= 5:
            roots.add(cand)

    oem_tokens = set()
    for tok in re.findall(r"[A-Z0-9]{6,18}", full_norm):
        n_dig = sum(ch.isdigit() for ch in tok)
        if n_dig >= 4 and tok not in VALORES_GENERICOS_PARTE:
            oem_tokens.add(tok)

    foton_grp = ""
    for code_chk in (sku_clean, part_clean):
        mf = REGEX_FOTON_3DIG.match(code_chk)
        if mf:
            foton_grp = mf.group(1)
            break

    toks_desc_set = frozenset(palabras_desc)
    toks_app_set = frozenset(
        w for w in re.split(r"[\s/\-]+", app_norm) if len(w) >= 3 and w not in STOPWORDS_DESC
    )

    pack_tok = f"PACK_{pack_info['pack_clase']}" if pack_info["pack_clase"] != "PIEZA_ESTANDAR" else ""
    txt_word = f"{desc_norm} {desc_norm} {pack_tok} {ing_norm} {app_norm}".strip()
    txt_char = " ".join(sorted(roots | oem_tokens)) or sku_clean

    return {
        "desc_norm": desc_norm,
        "app_norm": app_norm,
        "head_noun": head_noun,
        "noun_1": noun_1,
        "side_lr": side_lr,
        "side_fb": side_fb,
        "side_ud": side_ud,
        "volt": volt,
        "oversize": oversize,
        "strict_specs": frozenset(strict_specs),
        "pack_info": pack_info,
        "norma_qgb_spec": norma_qgb_spec,
        "norma_qgb_label": norma_qgb_label,
        "engines": engines,
        "foton_grp": foton_grp,
        "sku_root": sku_root or sku_clean,
        "part_root": part_root or part_clean,
        "iprec_clean": iprec_clean,
        "roots": frozenset(roots),
        "oem_tokens": frozenset(oem_tokens),
        "toks_desc": toks_desc_set,
        "toks_app": toks_app_set,
        "txt_word": txt_word,
        "txt_char": txt_char,
    }


def _tiene_veto_mecanico(p1: dict, p2: dict, costo1: float = 0.0, costo2: float = 0.0) -> bool:
    # 1. Candado fisico de presentacion, volumen, peso, envase y granel
    if _compatibilidad_presentacion(p1["pack_info"], p2["pack_info"]) < 0:
        return True

    # 2. Candado de coherencia economica (evita fusionar galon con cilindro o kit overhaul con junta suelta)
    if costo1 > 1.0 and costo2 > 1.0:
        ratio_c = max(costo1, costo2) / min(costo1, costo2)
        max_ratio = 2.4 if (p1["pack_info"]["es_fluido"] or p2["pack_info"]["es_fluido"]) else 6.5
        if ratio_c > max_ratio:
            return True

    # 3. Piezas estandar Q/GB
    if p1["norma_qgb_spec"] or p2["norma_qgb_spec"]:
        if p1["norma_qgb_spec"] != p2["norma_qgb_spec"]:
            return True

    # 4. Posicion / Mano / Voltaje / Sobremedida
    if p1["side_lr"] and p2["side_lr"] and p1["side_lr"] != p2["side_lr"]:
        return True
    if p1["side_fb"] and p2["side_fb"] and p1["side_fb"] != p2["side_fb"]:
        return True
    if p1["side_ud"] and p2["side_ud"] and p1["side_ud"] != p2["side_ud"]:
        return True
    if p1["volt"] and p2["volt"] and p1["volt"] != p2["volt"]:
        return True
    if p1["oversize"] and p2["oversize"] and p1["oversize"] != p2["oversize"]:
        return True

    # 5. Subtipo critico incompatible
    if p1["noun_1"] == p2["noun_1"] and p1["noun_1"] in SUBTIPOS_ESTRICTO:
        if "_" in p1["head_noun"] and "_" in p2["head_noun"] and p1["head_noun"] != p2["head_noun"]:
            return True

    # 6. Especificaciones estrictas (medidas, llantas, ratios, dientes, marchas, viscosidad SAE, DOT, GL)
    if p1["strict_specs"] and p2["strict_specs"]:
        por_pref1 = defaultdict(set)
        por_pref2 = defaultdict(set)
        for s in p1["strict_specs"]:
            k, v = s.split(":", 1)
            por_pref1[k].add(v)
        for s in p2["strict_specs"]:
            k, v = s.split(":", 1)
            por_pref2[k].add(v)
        for k_com in (por_pref1.keys() & por_pref2.keys()):
            if not (por_pref1[k_com] & por_pref2[k_com]):
                return True

    # 7. Motores declarados mutuamente excluyentes
    if p1["engines"] and p2["engines"] and not (p1["engines"] & p2["engines"]):
        return True

    return False


def _lcs_ratio_rapido(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return min(len(a), len(b)) / max(1, max(len(a), len(b)))
    la, lb = len(a), len(b)
    best = 0
    for i in range(la):
        if la - i <= best:
            break
        for j in range(lb):
            k = 0
            while i + k < la and j + k < lb and a[i + k] == b[j + k]:
                k += 1
            if k > best:
                best = k
    return best / max(1, min(la, lb))


def _calcular_features_par(
    p1: dict,
    p2: dict,
    lin1: str,
    lin2: str,
    und1: str,
    und2: str,
    costo1: float,
    costo2: float,
    cos_svd: float,
    cos_word: float,
    cos_char: float,
    mask_code: bool = False,
) -> List[float]:
    head_eq = 1.0 if p1["head_noun"] == p2["head_noun"] else (0.5 if p1["noun_1"] == p2["noun_1"] else 0.0)

    if mask_code:
        root_eq = 0.0
        part_sig = 0.0
        lcs_r = min(_lcs_ratio_rapido(p1["sku_root"], p2["sku_root"]), 0.22)
        cos_char_eff = min(cos_char, 0.15)
    else:
        root_eq = 1.0 if (p1["roots"] & p2["roots"]) else 0.0
        es_mismo_envase_fluido = (
            (p1["pack_info"]["es_fluido"] or p2["pack_info"]["es_fluido"])
            and _compatibilidad_presentacion(p1["pack_info"], p2["pack_info"]) == 1
        )
        if p1["part_root"] and p2["part_root"]:
            if p1["part_root"] == p2["part_root"] or p1["part_root"] in p2["roots"] or p2["part_root"] in p1["roots"]:
                part_sig = 1.0
            elif es_mismo_envase_fluido:
                part_sig = 0.0
            else:
                part_sig = -1.0
        else:
            part_sig = 0.0
        lcs_r = _lcs_ratio_rapido(p1["sku_root"], p2["sku_root"])
        cos_char_eff = cos_char

    u_desc = len(p1["toks_desc"] | p2["toks_desc"])
    jac_desc = len(p1["toks_desc"] & p2["toks_desc"]) / u_desc if u_desc > 0 else 0.0

    u_app = len(p1["toks_app"] | p2["toks_app"])
    jac_app = len(p1["toks_app"] & p2["toks_app"]) / u_app if u_app > 0 else 0.0

    shared_oem = min(3.0, float(len(p1["oem_tokens"] & p2["oem_tokens"]))) / 3.0

    if p1["engines"] and p2["engines"]:
        eng_sig = 1.0 if (p1["engines"] & p2["engines"]) else -1.0
    else:
        eng_sig = 0.0

    pack_sig = float(_compatibilidad_presentacion(p1["pack_info"], p2["pack_info"]))
    same_pack_cls = 1.0 if p1["pack_info"]["pack_clase"] == p2["pack_info"]["pack_clase"] else -1.0

    same_3d = 1.0 if (p1["foton_grp"] and p1["foton_grp"] == p2["foton_grp"]) else 0.0
    same_lin = 1.0 if (lin1 and lin1 == lin2) else 0.0

    es_kit1 = und1 in ("KIT", "JGO", "SET") or p1["noun_1"] in ("KIT", "JGO", "JUEGO")
    es_kit2 = und2 in ("KIT", "JGO", "SET") or p2["noun_1"] in ("KIT", "JGO", "JUEGO")
    same_und = 1.0 if es_kit1 == es_kit2 else -1.0

    if costo1 > 0 and costo2 > 0:
        cost_diff = min(4.0, abs(math.log((costo1 + 0.5) / (costo2 + 0.5))))
    else:
        cost_diff = 0.5

    return [
        float(cos_svd),
        float(cos_word),
        float(cos_char_eff),
        head_eq,
        root_eq,
        part_sig,
        float(lcs_r),
        float(jac_desc),
        float(jac_app),
        shared_oem,
        eng_sig,
        pack_sig,
        same_pack_cls,
        same_3d,
        same_lin,
        same_und,
        float(cost_diff),
    ]


def _extraer_datos_spring_equivalencias(con: sqlite3.Connection, forzar_erp: bool = False) -> dict:
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS cache_equivalencias_erp_items (
            sku TEXT PRIMARY KEY,
            descripcion_local TEXT,
            descripcion_completa TEXT,
            descripcion_ingles TEXT,
            linea_cod TEXT,
            linea_desc TEXT,
            familia_desc TEXT,
            marca_cod TEXT,
            numero_parte TEXT,
            codigo_interno TEXT,
            modelo TEXT,
            unidad_cod TEXT,
            item_precio_cod TEXT,
            codigo_barras2 TEXT,
            costo_kardex_usd REAL,
            estado TEXT,
            actualizado_en TEXT
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS cache_equivalencias_erp_links (
            sku_a TEXT,
            sku_b TEXT,
            fuente TEXT,
            PRIMARY KEY (sku_a, sku_b, fuente)
        )
        """
    )

    cnt_items = int(con.execute("SELECT COUNT(*) FROM cache_equivalencias_erp_items").fetchone()[0])
    cnt_links = int(con.execute("SELECT COUNT(*) FROM cache_equivalencias_erp_links").fetchone()[0])
    if cnt_items > 5000 and not forzar_erp:
        ult = con.execute("SELECT MAX(actualizado_en) FROM cache_equivalencias_erp_items").fetchone()[0]
        return {"origen": "cache_sqlite", "items": cnt_items, "links_erp": cnt_links, "actualizado_en": ult}

    skus_relevantes = set()
    for (s,) in con.execute("SELECT DISTINCT UPPER(TRIM(Codigo_Repuesto)) FROM stock_actual WHERE Stock_Actual > 0"):
        if s:
            skus_relevantes.add(str(s))
    for (s,) in con.execute("SELECT DISTINCT UPPER(TRIM(codigo_repuesto)) FROM velocimetro_oficial_detalle WHERE TRIM(COALESCE(codigo_repuesto,'')) <> ''"):
        if s:
            skus_relevantes.add(str(s))
    if con.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='ml_catalogo_skus'").fetchone()[0]:
        for (s,) in con.execute("SELECT DISTINCT UPPER(TRIM(Codigo_Repuesto)) FROM ml_catalogo_skus"):
            if s:
                skus_relevantes.add(str(s))

    try:
        from app_embudo.integrations.spring_erp import open_spring_connection
        from app_embudo.domains.ml_pricing.router import _es_item_vehiculo, _motivo_exclusion_no_repuesto

        conn_sp = open_spring_connection()
        cur = conn_sp.cursor()

        mapa_lin = {}
        try:
            cur.execute("SELECT LTRIM(RTRIM(Linea)), LTRIM(RTRIM(DescripcionLocal)) FROM WH_ClaseLinea WITH (NOLOCK)")
            for r in cur.fetchall():
                if r[0]:
                    mapa_lin[str(r[0]).strip().upper()] = str(r[1] or r[0]).strip().upper()
        except Exception:
            pass

        mapa_fam = {}
        try:
            cur.execute("SELECT LTRIM(RTRIM(Linea)), LTRIM(RTRIM(Familia)), LTRIM(RTRIM(DescripcionLocal)) FROM WH_ClaseFamilia WITH (NOLOCK)")
            for r in cur.fetchall():
                if r[1]:
                    mapa_fam[(str(r[0] or "").strip().upper(), str(r[1]).strip().upper())] = str(r[2] or r[1]).strip().upper()
        except Exception:
            pass

        links_raw = []
        skus_en_links = set()

        cur.execute(
            """
            SELECT LTRIM(RTRIM(Item)), LTRIM(RTRIM(ItemAlternativo))
            FROM WH_ItemAlternativo WITH (NOLOCK)
            WHERE ISNULL(Estado, 'A') = 'A'
            """
        )
        for a, b in cur.fetchall():
            sa, sb = str(a or "").strip().upper(), str(b or "").strip().upper()
            if sa and sb and sa != sb:
                u, v = (sa, sb) if sa < sb else (sb, sa)
                links_raw.append((u, v, "ERP_ALTERNATIVO"))
                skus_en_links.add(sa)
                skus_en_links.add(sb)

        try:
            cur.execute("SELECT LTRIM(RTRIM(ITEMCODE)), LTRIM(RTRIM(RELACODE)) FROM JC_TbCodigoRelacional WITH (NOLOCK)")
            for a, b in cur.fetchall():
                sa, sb = str(a or "").strip().upper(), str(b or "").strip().upper()
                if sa and sb and sa != sb:
                    u, v = (sa, sb) if sa < sb else (sb, sa)
                    links_raw.append((u, v, "ERP_RELACIONAL"))
                    skus_en_links.add(sa)
                    skus_en_links.add(sb)
        except Exception:
            pass

        universo_base = skus_relevantes | skus_en_links

        cur.execute(
            """
            SELECT
                LTRIM(RTRIM(m.Item)),
                LTRIM(RTRIM(ISNULL(m.DescripcionLocal, ''))),
                LTRIM(RTRIM(ISNULL(m.DescripcionCompleta, ''))),
                LTRIM(RTRIM(ISNULL(m.DescripcionIngles, ''))),
                LTRIM(RTRIM(ISNULL(m.Linea, ''))),
                LTRIM(RTRIM(ISNULL(m.Familia, ''))),
                LTRIM(RTRIM(ISNULL(m.MarcaCodigo, ''))),
                LTRIM(RTRIM(ISNULL(m.NumeroDeParte, ''))),
                LTRIM(RTRIM(ISNULL(m.CodigoInterno, ''))),
                LTRIM(RTRIM(ISNULL(m.Modelo, ''))),
                LTRIM(RTRIM(ISNULL(m.UnidadCodigo, ''))),
                LTRIM(RTRIM(ISNULL(m.ItemPrecioCodigo, ''))),
                LTRIM(RTRIM(ISNULL(m.CodigoBarras2, ''))),
                CAST(ISNULL(m.PrecioUnitarioDolares, 0) AS FLOAT),
                LTRIM(RTRIM(ISNULL(m.Estado, ''))),
                LTRIM(RTRIM(ISNULL(m.ActivoFijoFlag, '')))
            FROM WH_ItemMast m WITH (NOLOCK)
            WHERE ISNULL(m.ActivoFijoFlag, 'N') <> 'S'
            """
        )
        ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        lote_items = []
        extra_con_parte = []

        for row in cur.fetchall():
            sku = str(row[0] or "").strip().upper()
            if not sku:
                continue
            d_loc = str(row[1] or "").strip()
            d_com = str(row[2] or "").strip()
            d_ing = str(row[3] or "").strip()
            lcod = str(row[4] or "").strip().upper()
            fcod = str(row[5] or "").strip().upper()
            marca = str(row[6] or "").strip().upper()
            nparte = str(row[7] or "").strip().upper()
            cint = str(row[8] or "").strip().upper()
            modelo = str(row[9] or "").strip().upper()
            und = str(row[10] or "UND").strip().upper()
            iprec = str(row[11] or "").strip().upper()
            cb2 = str(row[12] or "").strip().upper()
            costo = float(row[13] or 0.0)
            est = str(row[14] or "A").strip().upper()

            ldesc = mapa_lin.get(lcod, lcod or "SIN LINEA")
            fdesc = mapa_fam.get((lcod, fcod), fcod or ldesc)

            if _es_item_vehiculo(lcod, ldesc, fdesc):
                continue
            if ldesc in ("CAMIONES", "AUTOS", "BUSES", "VEHICULOS") or fdesc in ("AUTOS", "CAMIONES"):
                continue
            if _motivo_exclusion_no_repuesto(lcod, ldesc, fdesc, d_com or d_loc, incluir_lub_neu=True):
                continue

            tupla = (
                sku, d_loc, d_com, d_ing, lcod, ldesc, fdesc,
                marca, nparte, cint, modelo, und, iprec, cb2, costo, est, ahora
            )
            if sku in universo_base:
                lote_items.append(tupla)
            elif est == "A" and nparte and nparte not in VALORES_GENERICOS_PARTE and len(nparte) >= 5:
                extra_con_parte.append(tupla)

        conn_sp.close()

        cupo_extra = max(0, 62000 - len(lote_items))
        if cupo_extra > 0 and extra_con_parte:
            lote_items.extend(extra_con_parte[: min(18000, cupo_extra)])

        skus_validos = {t[0] for t in lote_items}
        links_filtrados = list({(u, v, f) for (u, v, f) in links_raw if u in skus_validos and v in skus_validos})

        con.execute("DELETE FROM cache_equivalencias_erp_items")
        con.executemany(
            "INSERT OR REPLACE INTO cache_equivalencias_erp_items VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            lote_items,
        )
        con.execute("DELETE FROM cache_equivalencias_erp_links")
        if links_filtrados:
            con.executemany("INSERT OR IGNORE INTO cache_equivalencias_erp_links VALUES (?, ?, ?)", links_filtrados)
        con.commit()
        return {
            "origen": "spring_erp_live",
            "items": len(lote_items),
            "links_erp": len(links_filtrados),
            "actualizado_en": ahora,
        }
    except Exception as exc:
        return {
            "origen": "fallback_sqlite",
            "items": cnt_items,
            "links_erp": cnt_links,
            "error": str(exc)[:180],
        }


def entrenar_y_construir_indice_equivalencias(forzar_erp: bool = False) -> dict:
    global _RUNTIME_ARTIFACT, _RUNTIME_MTIME
    t0 = time.time()
    os.makedirs(MODEL_DIR, exist_ok=True)

    with sqlite3.connect(DB_CACHE) as con:
        con.row_factory = sqlite3.Row
        _asegurar_tabla_feedback(con)
        sync_info = _extraer_datos_spring_equivalencias(con, forzar_erp=forzar_erp)

        stock_sku = defaultdict(lambda: [0.0, 0.0, 0.0, {}])
        from app_embudo.domains.ml_pricing.router import _es_almacen_no_repuesto
        for r in con.execute(
            "SELECT UPPER(TRIM(Codigo_Repuesto)), UPPER(TRIM(Almacen)), COALESCE(Stock_Actual,0), COALESCE(Stock_Comprometido,0), COALESCE(Stock_Disponible,0) FROM stock_actual WHERE Stock_Actual > 0"
        ):
            sku_s, alm_s = str(r[0]), str(r[1])
            if _es_almacen_no_repuesto(alm_s):
                continue
            sa, sc, sd = float(r[2] or 0.0), float(r[3] or 0.0), float(r[4] or 0.0)
            b = stock_sku[sku_s]
            b[0] += sa
            b[1] += max(0.0, sc)
            b[2] += sd
            b[3][alm_s] = b[3].get(alm_s, 0.0) + sa

        precios_map = {}
        if con.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='cache_precios_globales_erp'").fetchone()[0]:
            for r in con.execute("SELECT codigo, moneda_orig, precio_global_usd FROM cache_precios_globales_erp"):
                precios_map[str(r[0]).strip().upper()] = (str(r[1] or "EX"), float(r[2] or 0.0))

        ml_cat = {}
        if con.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='ml_catalogo_skus'").fetchone()[0]:
            for r in con.execute("SELECT UPPER(TRIM(Codigo_Repuesto)), COALESCE(Precio_Lista_Ref,0), COALESCE(Costo_Kardex_Ref,0), COALESCE(cots_hist,0), COALESCE(WinRate_Hist_Pct,0) FROM ml_catalogo_skus"):
                ml_cat[str(r[0])] = (float(r[1] or 0), float(r[2] or 0), int(r[3] or 0), float(r[4] or 0))

        vel_cat = {}
        for r in con.execute(
            "SELECT UPPER(TRIM(codigo_repuesto)), SUM(CASE WHEN anno=2026 THEN COALESCE(cantidad,0) ELSE 0 END), SUM(CASE WHEN anno=2026 THEN COALESCE(venta_neta_usd,0) ELSE 0 END) FROM velocimetro_oficial_detalle WHERE TRIM(COALESCE(codigo_repuesto,'')) <> '' GROUP BY 1"
        ):
            vel_cat[str(r[0])] = (float(r[1] or 0.0), float(r[2] or 0.0))

        erp_rows = con.execute("SELECT * FROM cache_equivalencias_erp_items ORDER BY sku").fetchall()
        erp_links_rows = con.execute("SELECT sku_a, sku_b, fuente FROM cache_equivalencias_erp_links").fetchall()
        feedback_rows = con.execute("SELECT sku_a, sku_b, decision FROM ml_equivalencias_feedback").fetchall()

    N = len(erp_rows)
    if N < 10:
        raise RuntimeError("Catalogo insuficiente para entrenar el motor de equivalencias.")

    skus = []
    sku_to_idx = {}
    perfiles = []
    meta_items = []
    txt_words = []
    txt_chars = []

    for idx, r in enumerate(erp_rows):
        sku = str(r["sku"])
        skus.append(sku)
        sku_to_idx[sku] = idx

        p = _extraer_perfil_sku(
            sku=sku,
            desc_local=r["descripcion_local"],
            desc_comp=r["descripcion_completa"],
            desc_ing=r["descripcion_ingles"],
            num_parte=r["numero_parte"],
            cod_interno=r["codigo_interno"],
            modelo=r["modelo"],
            unidad_cod=r["unidad_cod"],
            linea_cod=r["linea_cod"],
            item_precio_cod=r["item_precio_cod"],
            cod_barras2=r["codigo_barras2"],
        )
        perfiles.append(p)
        txt_words.append(p["txt_word"] or sku)
        txt_chars.append(p["txt_char"] or sku)

        st_info = stock_sku.get(sku, [0.0, 0.0, 0.0, {}])
        ml_i = ml_cat.get(sku, (0.0, 0.0, 0, 0.0))
        pr_i = precios_map.get(sku)
        vel_i = vel_cat.get(sku, (0.0, 0.0))

        costo_u = float(r["costo_kardex_usd"] or 0.0) or ml_i[1]
        precio_u = (pr_i[1] if pr_i and pr_i[1] > 0 else 0.0) or ml_i[0]
        mon_u = pr_i[0] if pr_i else "EX"

        alm_str = " | ".join(
            f"{ak}: {int(qv) if float(qv).is_integer() else round(qv, 1)}"
            for ak, qv in sorted(st_info[3].items(), key=lambda kv: -kv[1])
        )
        grp_3d = p["foton_grp"][:2] if p["foton_grp"] else ""
        tax_foton = FOTON_3DIG_NOMBRES.get(grp_3d, "")
        pk_info = p["pack_info"]

        meta_items.append({
            "sku": sku,
            "descripcion": (str(r["descripcion_completa"] or r["descripcion_local"] or "")).strip()[:110],
            "linea_cod": str(r["linea_cod"] or ""),
            "linea_desc": str(r["linea_desc"] or "SIN LINEA"),
            "familia_desc": str(r["familia_desc"] or ""),
            "numero_parte": str(r["numero_parte"] or ""),
            "codigo_interno": str(r["codigo_interno"] or ""),
            "unidad_cod": str(r["unidad_cod"] or "UND"),
            "costo_usd": round(costo_u, 2),
            "precio_global_usd": round(precio_u, 2),
            "moneda_erp": mon_u,
            "stock_actual": round(st_info[0], 1),
            "stock_comp": round(st_info[1], 1),
            "stock_disp": round(st_info[2], 1),
            "almacenes_detalle": alm_str,
            "cots_hist": ml_i[2],
            "win_rate_pct": round(ml_i[3], 1),
            "und_2026": round(vel_i[0], 1),
            "venta_2026_usd": round(vel_i[1], 2),
            "taxonomia_foton": tax_foton,
            "norma_estandar": p["norma_qgb_label"],
            "presentacion": pk_info["presentacion_str"],
            "pack_clase": pk_info["pack_clase"],
        })

    # Vectorizacion TF-IDF + SVD + NearestNeighbors
    vec_word = TfidfVectorizer(
        ngram_range=(1, 2),
        max_features=22000,
        min_df=2,
        sublinear_tf=True,
        dtype=np.float32,
    )
    vec_char = TfidfVectorizer(
        analyzer="char",
        ngram_range=(3, 5),
        max_features=18000,
        min_df=2,
        sublinear_tf=True,
        dtype=np.float32,
    )
    X_word = vec_word.fit_transform(txt_words)
    X_char = vec_char.fit_transform(txt_chars)
    X_comb = hstack([X_word * 1.25, X_char * 0.80]).tocsr()

    n_comp = max(8, min(72, X_comb.shape[1] - 1, N - 1))
    svd = TruncatedSVD(n_components=n_comp, n_iter=4, random_state=42)
    X_svd = normalize(np.ascontiguousarray(svd.fit_transform(X_comb), dtype=np.float32), norm="l2")

    k_vecinos = min(9, N)
    nn_model = NearestNeighbors(n_neighbors=k_vecinos, metric="euclidean", n_jobs=-1)
    nn_model.fit(X_svd)

    # Feedback humano (Active Learning)
    fb_confirm_keys: Set[int] = set()
    fb_separate_keys: Set[int] = set()
    cand_fuente: Dict[int, str] = {}

    for r_fb in feedback_rows:
        sa, sb, dec = str(r_fb["sku_a"]).upper(), str(r_fb["sku_b"]).upper(), str(r_fb["decision"]).upper()
        ia, ib = sku_to_idx.get(sa), sku_to_idx.get(sb)
        if ia is None or ib is None or ia == ib:
            continue
        u, v = (ia, ib) if ia < ib else (ib, ia)
        pk = (u << 32) | v
        if dec == "CONFIRMAR":
            fb_confirm_keys.add(pk)
            cand_fuente[pk] = "VALIDADO_HUMANO"
        elif dec == "SEPARAR":
            fb_separate_keys.add(pk)
            cand_fuente[pk] = "VETADO_HUMANO"

    # Canal A: Links ERP
    erp_degree = defaultdict(int)
    erp_raw_pairs = []
    for r_lk in erp_links_rows:
        sa, sb, fte = str(r_lk["sku_a"]), str(r_lk["sku_b"]), str(r_lk["fuente"])
        ia, ib = sku_to_idx.get(sa), sku_to_idx.get(sb)
        if ia is None or ib is None or ia == ib:
            continue
        erp_degree[ia] += 1
        erp_degree[ib] += 1
        erp_raw_pairs.append((min(ia, ib), max(ia, ib), fte))

    erp_positive_keys: Set[int] = set()
    for u, v, fte in erp_raw_pairs:
        if erp_degree[u] <= 18 and erp_degree[v] <= 18:
            pk = (u << 32) | v
            if pk not in cand_fuente:
                cand_fuente[pk] = fte
            if pk not in fb_separate_keys:
                erp_positive_keys.add(pk)

    # Canal B: Raiz OEM / NumeroDeParte / ItemPrecioCodigo
    root_buckets = defaultdict(list)
    iprec_buckets = defaultdict(list)
    for idx, p in enumerate(perfiles):
        for rt in p["roots"]:
            if len(rt) >= 5:
                root_buckets[rt].append(idx)
        if p["iprec_clean"] and len(p["iprec_clean"]) >= 5:
            iprec_buckets[p["iprec_clean"]].append(idx)

    oem_root_positive_keys: Set[int] = set()
    for rt, idxs in root_buckets.items():
        if 2 <= len(idxs) <= 14:
            for i_pos in range(len(idxs)):
                for j_pos in range(i_pos + 1, len(idxs)):
                    u, v = (idxs[i_pos], idxs[j_pos]) if idxs[i_pos] < idxs[j_pos] else (idxs[j_pos], idxs[i_pos])
                    pk = (u << 32) | v
                    es_parte = (perfiles[u]["part_root"] == rt or perfiles[v]["part_root"] == rt)
                    if pk not in cand_fuente:
                        cand_fuente[pk] = "NUMERO_PARTE" if es_parte else "RAIZ_OEM"
                    if (
                        pk not in fb_separate_keys
                        and not _tiene_veto_mecanico(perfiles[u], perfiles[v], meta_items[u]["costo_usd"], meta_items[v]["costo_usd"])
                        and perfiles[u]["noun_1"] == perfiles[v]["noun_1"]
                    ):
                        oem_root_positive_keys.add(pk)

    for ip_k, idxs in iprec_buckets.items():
        if 2 <= len(idxs) <= 12:
            for i_pos in range(len(idxs)):
                for j_pos in range(i_pos + 1, len(idxs)):
                    u, v = (idxs[i_pos], idxs[j_pos]) if idxs[i_pos] < idxs[j_pos] else (idxs[j_pos], idxs[i_pos])
                    pk = (u << 32) | v
                    if pk not in cand_fuente:
                        cand_fuente[pk] = "CODIGO_PRECIO_ERP"

    # Canal C: Vecinos SVD
    hard_neg_keys: Set[int] = set()
    batch_sz = 8000
    for start in range(0, N, batch_sz):
        end = min(N, start + batch_sz)
        dists, nbrs = nn_model.kneighbors(X_svd[start:end])
        cos_mat = 1.0 - 0.5 * (dists ** 2)
        for row_local in range(end - start):
            u_orig = start + row_local
            for col_k in range(1, k_vecinos):
                v_orig = int(nbrs[row_local, col_k])
                if u_orig == v_orig:
                    continue
                cs = float(cos_mat[row_local, col_k])
                u, v = (u_orig, v_orig) if u_orig < v_orig else (v_orig, u_orig)
                pk = (u << 32) | v
                if cs >= 0.72:
                    if pk not in cand_fuente:
                        cand_fuente[pk] = "IA_SKLEARN"
                elif 0.42 <= cs < 0.68 and len(hard_neg_keys) < 12000:
                    if pk not in cand_fuente:
                        hard_neg_keys.add(pk)

    # Construccion de features y entrenamiento supervisado con sample_weight
    all_eval_keys = list(cand_fuente.keys())
    M_eval = len(all_eval_keys)
    u_eval = np.fromiter((k >> 32 for k in all_eval_keys), dtype=np.int32, count=M_eval)
    v_eval = np.fromiter((k & 0xFFFFFFFF for k in all_eval_keys), dtype=np.int32, count=M_eval)

    cos_svd_vec = np.sum(X_svd[u_eval] * X_svd[v_eval], axis=1)
    cos_word_vec = np.asarray(X_word[u_eval].multiply(X_word[v_eval]).sum(axis=1)).ravel()
    cos_char_vec = np.asarray(X_char[u_eval].multiply(X_char[v_eval]).sum(axis=1)).ravel()

    X_eval = np.zeros((M_eval, len(FEATURE_NAMES)), dtype=np.float32)
    veto_eval = np.zeros(M_eval, dtype=bool)

    X_train_rows = []
    y_train_rows = []
    w_train_rows = []
    rng = np.random.default_rng(42)

    for idx_p in range(M_eval):
        u, v = int(u_eval[idx_p]), int(v_eval[idx_p])
        pk = all_eval_keys[idx_p]
        p1, p2 = perfiles[u], perfiles[v]
        m1, m2 = meta_items[u], meta_items[v]

        es_veto = _tiene_veto_mecanico(p1, p2, m1["costo_usd"], m2["costo_usd"])
        if pk in fb_separate_keys:
            es_veto = True
        veto_eval[idx_p] = es_veto

        feats = _calcular_features_par(
            p1, p2,
            m1["linea_cod"], m2["linea_cod"],
            m1["unidad_cod"], m2["unidad_cod"],
            m1["costo_usd"], m2["costo_usd"],
            float(cos_svd_vec[idx_p]),
            float(cos_word_vec[idx_p]),
            float(cos_char_vec[idx_p]),
            mask_code=False,
        )
        X_eval[idx_p] = feats

        if pk in fb_confirm_keys:
            X_train_rows.append(feats)
            y_train_rows.append(1)
            w_train_rows.append(12.0)
        elif pk in fb_separate_keys:
            X_train_rows.append(feats)
            y_train_rows.append(0)
            w_train_rows.append(12.0)
        elif (pk in erp_positive_keys or pk in oem_root_positive_keys) and not es_veto:
            X_train_rows.append(feats)
            y_train_rows.append(1)
            w_train_rows.append(1.0)
            if rng.random() < 0.40 and float(cos_word_vec[idx_p]) >= 0.45:
                feats_masked = _calcular_features_par(
                    p1, p2,
                    m1["linea_cod"], m2["linea_cod"],
                    m1["unidad_cod"], m2["unidad_cod"],
                    m1["costo_usd"], m2["costo_usd"],
                    float(cos_svd_vec[idx_p]),
                    float(cos_word_vec[idx_p]),
                    float(cos_char_vec[idx_p]),
                    mask_code=True,
                )
                X_train_rows.append(feats_masked)
                y_train_rows.append(1)
                w_train_rows.append(1.0)
        elif es_veto and rng.random() < 0.25:
            X_train_rows.append(feats)
            y_train_rows.append(0)
            w_train_rows.append(1.0)
        elif (
            pk not in erp_positive_keys
            and pk not in oem_root_positive_keys
            and p1["part_root"]
            and p2["part_root"]
            and p1["part_root"] != p2["part_root"]
            and float(cos_word_vec[idx_p]) < 0.72
        ):
            X_train_rows.append(feats)
            y_train_rows.append(0)
            w_train_rows.append(1.0)

    n_pos_actual = sum(y_train_rows)
    if n_pos_actual < 40:
        for idx_p in range(min(M_eval, 200)):
            if not veto_eval[idx_p] and cos_word_vec[idx_p] >= 0.85:
                X_train_rows.append(X_eval[idx_p].tolist())
                y_train_rows.append(1)
                w_train_rows.append(1.0)
        n_pos_actual = max(1, sum(y_train_rows))

    target_neg = min(24000, max(800, n_pos_actual * 2))
    n_neg_actual = len(y_train_rows) - n_pos_actual

    if hard_neg_keys and n_neg_actual < target_neg:
        hn_list = list(hard_neg_keys)[: (target_neg - n_neg_actual)]
        uh = np.fromiter((k >> 32 for k in hn_list), dtype=np.int32, count=len(hn_list))
        vh = np.fromiter((k & 0xFFFFFFFF for k in hn_list), dtype=np.int32, count=len(hn_list))
        cs_svd_h = np.sum(X_svd[uh] * X_svd[vh], axis=1)
        cs_w_h = np.asarray(X_word[uh].multiply(X_word[vh]).sum(axis=1)).ravel()
        cs_c_h = np.asarray(X_char[uh].multiply(X_char[vh]).sum(axis=1)).ravel()
        for idx_h in range(len(hn_list)):
            u, v = int(uh[idx_h]), int(vh[idx_h])
            X_train_rows.append(
                _calcular_features_par(
                    perfiles[u], perfiles[v],
                    meta_items[u]["linea_cod"], meta_items[v]["linea_cod"],
                    meta_items[u]["unidad_cod"], meta_items[v]["unidad_cod"],
                    meta_items[u]["costo_usd"], meta_items[v]["costo_usd"],
                    float(cs_svd_h[idx_h]), float(cs_w_h[idx_h]), float(cs_c_h[idx_h]),
                )
            )
            y_train_rows.append(0)
            w_train_rows.append(1.0)

    n_neg_actual = len(y_train_rows) - n_pos_actual
    if n_neg_actual < target_neg:
        faltan = target_neg - n_neg_actual
        ru = rng.integers(0, N, size=faltan)
        rv = rng.integers(0, N, size=faltan)
        for u_r, v_r in zip(ru.tolist(), rv.tolist()):
            if u_r == v_r:
                continue
            u, v = (u_r, v_r) if u_r < v_r else (v_r, u_r)
            pk = (u << 32) | v
            if pk in erp_positive_keys or pk in oem_root_positive_keys or pk in fb_confirm_keys:
                continue
            cs_s = float(np.dot(X_svd[u], X_svd[v]))
            X_train_rows.append(
                _calcular_features_par(
                    perfiles[u], perfiles[v],
                    meta_items[u]["linea_cod"], meta_items[v]["linea_cod"],
                    meta_items[u]["unidad_cod"], meta_items[v]["unidad_cod"],
                    meta_items[u]["costo_usd"], meta_items[v]["costo_usd"],
                    cs_s, max(0.0, cs_s * 0.7), 0.0,
                )
            )
            y_train_rows.append(0)
            w_train_rows.append(1.0)

    X_tr_all = np.asarray(X_train_rows, dtype=np.float32)
    y_tr_all = np.asarray(y_train_rows, dtype=np.int32)
    w_tr_all = np.asarray(w_train_rows, dtype=np.float32)

    X_tr, X_val, y_tr, y_val, w_tr, _ = train_test_split(
        X_tr_all, y_tr_all, w_tr_all, test_size=0.20, random_state=42, stratify=y_tr_all
    )

    clf_val = HistGradientBoostingClassifier(
        max_iter=170,
        learning_rate=0.07,
        max_depth=6,
        min_samples_leaf=20,
        l2_regularization=1.2,
        random_state=42,
    )
    clf_val.fit(X_tr, y_tr, sample_weight=w_tr)
    val_probs = clf_val.predict_proba(X_val)[:, 1]
    roc_auc = round(float(roc_auc_score(y_val, val_probs)), 4)
    pr_auc = round(float(average_precision_score(y_val, val_probs)), 4)
    f1_val = round(float(f1_score(y_val, (val_probs >= 0.5).astype(int))), 4)

    clf_final = HistGradientBoostingClassifier(
        max_iter=180,
        learning_rate=0.07,
        max_depth=6,
        min_samples_leaf=20,
        l2_regularization=1.2,
        random_state=42,
    )
    clf_final.fit(X_tr_all, y_tr_all, sample_weight=w_tr_all)

    probs_eval = clf_final.predict_proba(X_eval)[:, 1]
    imp_list = []
    std_p = float(np.std(probs_eval)) or 1.0
    for f_i, fname in enumerate(FEATURE_NAMES):
        col = X_eval[:, f_i]
        std_c = float(np.std(col))
        corr = abs(float(np.corrcoef(col, probs_eval)[0, 1])) if std_c > 1e-6 and std_p > 1e-6 else 0.0
        imp_list.append({"feature": fname, "importancia": round(corr, 4)})
    imp_list.sort(key=lambda x: -x["importancia"])

    # Seleccion de aristas con respeto absoluto a vetos de envase/volumen y feedback humano
    aristas_aceptadas = []
    prioridad_fte = {
        "VALIDADO_HUMANO": 5,
        "ERP_ALTERNATIVO": 4,
        "ERP_RELACIONAL": 4,
        "NUMERO_PARTE": 3,
        "RAIZ_OEM": 3,
        "CODIGO_PRECIO_ERP": 2,
        "IA_SKLEARN": 1,
    }

    for idx_p in range(M_eval):
        u, v = int(u_eval[idx_p]), int(v_eval[idx_p])
        pk = all_eval_keys[idx_p]
        if pk in fb_separate_keys:
            continue
        fte = cand_fuente[pk]
        es_veto = bool(veto_eval[idx_p])
        prob_ml = float(probs_eval[idx_p])
        cw = float(cos_word_vec[idx_p])
        cs = float(cos_svd_vec[idx_p])
        p1, p2 = perfiles[u], perfiles[v]

        aceptar = False
        conf_pct = round(prob_ml * 100.0, 1)

        if pk in fb_confirm_keys:
            aceptar = True
            fte = "VALIDADO_HUMANO"
            conf_pct = 100.0
        elif not es_veto:
            if fte in ("ERP_ALTERNATIVO", "ERP_RELACIONAL"):
                aceptar = True
                conf_pct = 100.0
            elif fte in ("NUMERO_PARTE", "RAIZ_OEM"):
                if p1["noun_1"] == p2["noun_1"] or cw >= 0.42 or prob_ml >= 0.72:
                    aceptar = True
                    conf_pct = max(92.0, conf_pct)
            elif fte == "CODIGO_PRECIO_ERP":
                if p1["head_noun"] == p2["head_noun"] and (cw >= 0.60 or prob_ml >= 0.80):
                    aceptar = True
                    conf_pct = max(88.0, conf_pct)
            else:
                mismo_comp = (p1["head_noun"] == p2["head_noun"])
                mismo_fluido_envase = (
                    (p1["pack_info"]["es_fluido"] or p2["pack_info"]["es_fluido"])
                    and _compatibilidad_presentacion(p1["pack_info"], p2["pack_info"]) == 1
                )
                sin_conflicto_parte = mismo_fluido_envase or not (
                    p1["part_root"] and p2["part_root"]
                    and p1["part_root"] != p2["part_root"]
                    and len(p1["part_root"]) >= 6 and len(p2["part_root"]) >= 6
                    and cw < 0.88
                )
                umbral_prob = 0.78 if mismo_fluido_envase else 0.84
                if mismo_comp and sin_conflicto_parte and (
                    (prob_ml >= umbral_prob and cw >= 0.74 and cs >= 0.78)
                    or (mismo_fluido_envase and cw >= 0.82 and cs >= 0.75)
                ):
                    aceptar = True

        if aceptar:
            aristas_aceptadas.append((prioridad_fte.get(fte, 1), conf_pct, u, v, fte, round(cw, 3)))

    aristas_aceptadas.sort(key=lambda x: (-x[0], -x[1]))

    parent = list(range(N))
    members = [[i] for i in range(N)]

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    pares_finales = []
    for prio, conf_pct, u, v, fte, cw in aristas_aceptadas:
        ru, rv = _find(u), _find(v)
        if ru == rv:
            pares_finales.append((u, v, fte, conf_pct, cw))
            continue
        if len(members[ru]) + len(members[rv]) > 12:
            continue

        compatible_grupo = True
        for a_m in members[ru]:
            for b_m in members[rv]:
                pk_ab = (min(a_m, b_m) << 32) | max(a_m, b_m)
                if pk_ab in fb_separate_keys:
                    compatible_grupo = False
                    break
                if prio < 5 and _tiene_veto_mecanico(perfiles[a_m], perfiles[b_m], meta_items[a_m]["costo_usd"], meta_items[b_m]["costo_usd"]):
                    compatible_grupo = False
                    break
                if prio < 4 and float(np.dot(X_svd[a_m], X_svd[b_m])) < 0.54:
                    compatible_grupo = False
                    break
            if not compatible_grupo:
                break

        if compatible_grupo:
            if len(members[ru]) < len(members[rv]):
                ru, rv = rv, ru
            parent[rv] = ru
            members[ru].extend(members[rv])
            members[rv] = []
            pares_finales.append((u, v, fte, conf_pct, cw))

    # Construccion de tablas de familias unificadas
    sku_grupo_map: Dict[int, str] = {}
    grupos_rows = []
    miembros_rows = []
    rescate_rows = []

    grupos_activos = [m for m in members if len(m) >= 2]
    grupos_activos.sort(
        key=lambda ms: -(
            sum(meta_items[i]["stock_actual"] * meta_items[i]["costo_usd"] for i in ms)
            + sum(meta_items[i]["venta_2026_usd"] for i in ms)
        )
    )

    pares_por_nodo = defaultdict(list)
    for u, v, fte, conf_pct, cw in pares_finales:
        pares_por_nodo[u].append((v, fte, conf_pct))
        pares_por_nodo[v].append((u, fte, conf_pct))

    cnt_links_erp_uso = 0
    cnt_links_ia_puro = 0
    cnt_links_oem = 0
    cnt_links_humanos = 0
    for _, _, fte, _, _ in pares_finales:
        if fte == "VALIDADO_HUMANO":
            cnt_links_humanos += 1
        elif fte in ("ERP_ALTERNATIVO", "ERP_RELACIONAL"):
            cnt_links_erp_uso += 1
        elif fte == "IA_SKLEARN":
            cnt_links_ia_puro += 1
        else:
            cnt_links_oem += 1

    for g_num, ms in enumerate(grupos_activos, 1):
        gid = f"EQ-{g_num:05d}"
        ms_sorted = sorted(
            ms,
            key=lambda i: (
                -(1 if meta_items[i]["stock_disp"] > 0 else 0),
                -meta_items[i]["venta_2026_usd"],
                -(meta_items[i]["stock_actual"] * meta_items[i]["costo_usd"]),
                -(1 if meta_items[i]["precio_global_usd"] > 0 else 0),
            ),
        )
        lider_idx = ms_sorted[0]
        lider_m = meta_items[lider_idx]

        fuentes_g = set()
        max_conf_g = 0.0
        for i in ms_sorted:
            sku_grupo_map[i] = gid
            for nb, fte, cp in pares_por_nodo[i]:
                if nb in ms:
                    fuentes_g.add(fte)
                    if cp > max_conf_g:
                        max_conf_g = cp

        if "VALIDADO_HUMANO" in fuentes_g:
            tipo_origen_g = "VALIDADO_HUMANO"
        elif "ERP_ALTERNATIVO" in fuentes_g or "ERP_RELACIONAL" in fuentes_g:
            tipo_origen_g = "HIBRIDO_ERP_IA" if ("IA_SKLEARN" in fuentes_g or "RAIZ_OEM" in fuentes_g) else "ERP_OFICIAL"
        elif "NUMERO_PARTE" in fuentes_g or "RAIZ_OEM" in fuentes_g:
            tipo_origen_g = "RAIZ_OEM"
        else:
            tipo_origen_g = "IA_SKLEARN"

        st_tot = sum(meta_items[i]["stock_actual"] for i in ms_sorted)
        st_disp_tot = sum(meta_items[i]["stock_disp"] for i in ms_sorted)
        val_tot = round(sum(meta_items[i]["stock_actual"] * meta_items[i]["costo_usd"] for i in ms_sorted), 2)
        vta_tot = round(sum(meta_items[i]["venta_2026_usd"] for i in ms_sorted), 2)

        skus_con_st = [i for i in ms_sorted if meta_items[i]["stock_disp"] > 0]
        skus_sin_st = [i for i in ms_sorted if meta_items[i]["stock_disp"] <= 0]

        costos_pos = [meta_items[i]["costo_usd"] for i in ms_sorted if meta_items[i]["costo_usd"] > 0]
        precios_pos = [meta_items[i]["precio_global_usd"] for i in ms_sorted if meta_items[i]["precio_global_usd"] > 0]

        c_min = min(costos_pos) if costos_pos else 0.0
        c_max = max(costos_pos) if costos_pos else 0.0
        spread_c = round(((c_max / c_min) - 1.0) * 100.0, 1) if c_min > 0 and len(costos_pos) >= 2 else 0.0

        p_min = min(precios_pos) if precios_pos else 0.0
        p_max = max(precios_pos) if precios_pos else 0.0
        spread_p = round(((p_max / p_min) - 1.0) * 100.0, 1) if p_min > 0 and len(precios_pos) >= 2 else 0.0

        tiene_rescate = 0
        caja_rescate = 0.0
        if skus_con_st and skus_sin_st:
            mejor_disp = meta_items[skus_con_st[0]]
            precio_ref_disp = mejor_disp["precio_global_usd"] or p_max or (mejor_disp["costo_usd"] * 1.45)
            for idx_ag in skus_sin_st:
                mag = meta_items[idx_ag]
                if mag["cots_hist"] > 0 or mag["und_2026"] > 0:
                    tiene_rescate = 1
                    und_dem = max(1.0, min(mejor_disp["stock_disp"], max(mag["und_2026"] * 0.35, min(6.0, float(mag["cots_hist"])))))
                    est_usd = round(und_dem * precio_ref_disp, 2)
                    caja_rescate += est_usd
                    rescate_rows.append((
                        gid,
                        mag["sku"],
                        mag["descripcion"],
                        mag["presentacion"],
                        mag["pack_clase"],
                        mag["linea_desc"],
                        mag["cots_hist"],
                        mag["und_2026"],
                        mejor_disp["sku"],
                        mejor_disp["descripcion"],
                        mejor_disp["stock_disp"],
                        mejor_disp["almacenes_detalle"],
                        mejor_disp["costo_usd"],
                        round(precio_ref_disp, 2),
                        tipo_origen_g,
                        round(max_conf_g, 1),
                        est_usd,
                    ))

        tiene_arbitraje = 1 if (spread_p >= 25.0 or spread_c >= 35.0) else 0
        tiene_heredable = 1 if (precios_pos and any(meta_items[i]["precio_global_usd"] <= 0 for i in skus_con_st)) else 0
        tiene_canib = 1 if (len(skus_con_st) >= 2 and val_tot >= 300.0) else 0

        skus_resumen_txt = " | ".join(
            f"{meta_items[i]['sku']} ({int(meta_items[i]['stock_disp']) if float(meta_items[i]['stock_disp']).is_integer() else meta_items[i]['stock_disp']})"
            for i in ms_sorted
        )

        grupos_rows.append((
            gid,
            lider_m["sku"],
            lider_m["descripcion"],
            lider_m["presentacion"],
            lider_m["pack_clase"],
            lider_m["linea_desc"],
            tipo_origen_g,
            round(max_conf_g, 1),
            len(ms_sorted),
            len(skus_con_st),
            round(st_tot, 1),
            round(st_disp_tot, 1),
            val_tot,
            vta_tot,
            round(c_min, 2),
            round(c_max, 2),
            spread_c,
            round(p_min, 2),
            round(p_max, 2),
            spread_p,
            tiene_rescate,
            round(caja_rescate, 2),
            tiene_arbitraje,
            tiene_heredable,
            tiene_canib,
            skus_resumen_txt,
        ))

        for i in ms_sorted:
            m = meta_items[i]
            mej_fte, mej_cp = "LIDER", 100.0
            if i != lider_idx:
                vincs = [(fte, cp) for nb, fte, cp in pares_por_nodo[i] if nb in ms]
                if vincs:
                    vincs.sort(key=lambda x: -x[1])
                    mej_fte, mej_cp = vincs[0]
            miembros_rows.append((
                gid,
                m["sku"],
                1 if i == lider_idx else 0,
                mej_fte,
                round(mej_cp, 1),
                m["descripcion"],
                m["presentacion"],
                m["pack_clase"],
                m["linea_desc"],
                m["numero_parte"],
                m["unidad_cod"],
                m["stock_actual"],
                m["stock_disp"],
                m["almacenes_detalle"],
                m["costo_usd"],
                m["precio_global_usd"],
                m["moneda_erp"],
                m["cots_hist"],
                m["und_2026"],
                m["venta_2026_usd"],
                m["taxonomia_foton"],
                m["norma_estandar"],
            ))

    rescate_rows.sort(key=lambda r: -r[16])
    duracion_seg = round(time.time() - t0, 2)
    ahora_fin = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    resumen_modelo = {
        "version": "v2_envases_active_learning",
        "entrenado_en": ahora_fin,
        "duracion_seg": duracion_seg,
        "sync_erp": sync_info,
        "algoritmo": "Tfidf(Word+Char) + SVD(72d) + HistGradientBoosting v2 (Candados Envase/SAE/Costo + Active Learning)",
        "skus_indexados": N,
        "muestras_entrenamiento": int(len(y_tr_all)),
        "positivos_entrenamiento": int(sum(y_tr_all)),
        "pares_candidatos_evaluados": M_eval,
        "aristas_equivalencia_activas": len(pares_finales),
        "links_erp_oficial": cnt_links_erp_uso,
        "links_raiz_oem": cnt_links_oem,
        "links_descubiertos_ia": cnt_links_ia_puro,
        "links_validados_humanos": cnt_links_humanos,
        "reglas_feedback_humano": len(feedback_rows),
        "roc_auc": roc_auc,
        "pr_auc": pr_auc,
        "f1_score": f1_val,
        "top_features": imp_list[:8],
        "total_grupos": len(grupos_rows),
        "skus_unificados": len(miembros_rows),
        "grupos_rescate": sum(1 for g in grupos_rows if g[20] == 1),
        "casos_rescate_skus": len(rescate_rows),
        "caja_rescatable_total_usd": round(sum(r[16] for r in rescate_rows), 2),
        "grupos_arbitraje": sum(1 for g in grupos_rows if g[22] == 1),
        "grupos_precio_heredable": sum(1 for g in grupos_rows if g[23] == 1),
        "grupos_canibalizacion": sum(1 for g in grupos_rows if g[24] == 1),
    }

    with sqlite3.connect(DB_CACHE) as con:
        con.execute("DROP TABLE IF EXISTS ml_equivalencias_grupos")
        con.execute(
            """
            CREATE TABLE ml_equivalencias_grupos (
                grupo_id TEXT PRIMARY KEY,
                sku_lider TEXT,
                descripcion_lider TEXT,
                presentacion_grupo TEXT,
                pack_clase TEXT,
                linea_lider TEXT,
                tipo_origen TEXT,
                confianza_pct REAL,
                n_skus INTEGER,
                skus_con_stock INTEGER,
                stock_total REAL,
                stock_disp_total REAL,
                valor_stock_usd REAL,
                venta_2026_usd REAL,
                costo_min_usd REAL,
                costo_max_usd REAL,
                spread_costo_pct REAL,
                precio_min_usd REAL,
                precio_max_usd REAL,
                spread_precio_pct REAL,
                tiene_rescate INTEGER,
                caja_rescate_usd REAL,
                tiene_arbitraje INTEGER,
                tiene_heredable INTEGER,
                tiene_canibalizacion INTEGER,
                skus_resumen TEXT
            )
            """
        )
        con.executemany(
            "INSERT INTO ml_equivalencias_grupos VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            grupos_rows,
        )

        con.execute("DROP TABLE IF EXISTS ml_equivalencias_miembros")
        con.execute(
            """
            CREATE TABLE ml_equivalencias_miembros (
                grupo_id TEXT,
                sku TEXT,
                es_lider INTEGER,
                fuente_vinculo TEXT,
                confianza_pct REAL,
                descripcion TEXT,
                presentacion TEXT,
                pack_clase TEXT,
                linea_desc TEXT,
                numero_parte TEXT,
                unidad_cod TEXT,
                stock_actual REAL,
                stock_disp REAL,
                almacenes_detalle TEXT,
                costo_usd REAL,
                precio_global_usd REAL,
                moneda_erp TEXT,
                cots_hist INTEGER,
                und_2026 REAL,
                venta_2026_usd REAL,
                taxonomia_foton TEXT,
                norma_estandar TEXT
            )
            """
        )
        con.execute("CREATE INDEX idx_eq_miembros_gid ON ml_equivalencias_miembros(grupo_id)")
        con.execute("CREATE INDEX idx_eq_miembros_sku ON ml_equivalencias_miembros(sku)")
        con.executemany(
            "INSERT INTO ml_equivalencias_miembros VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            miembros_rows,
        )

        con.execute("DROP TABLE IF EXISTS ml_equivalencias_rescate")
        con.execute(
            """
            CREATE TABLE ml_equivalencias_rescate (
                grupo_id TEXT,
                sku_agotado TEXT,
                desc_agotado TEXT,
                presentacion TEXT,
                pack_clase TEXT,
                linea_desc TEXT,
                cots_hist INTEGER,
                und_2026 REAL,
                sku_disponible TEXT,
                desc_disponible TEXT,
                stock_disp_hermano REAL,
                almacenes_hermano TEXT,
                costo_hermano_usd REAL,
                precio_hermano_usd REAL,
                tipo_origen TEXT,
                confianza_pct REAL,
                caja_rescatable_usd REAL
            )
            """
        )
        con.executemany(
            "INSERT INTO ml_equivalencias_rescate VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            rescate_rows,
        )

        con.execute("DROP TABLE IF EXISTS ml_equivalencias_pares")
        con.execute(
            """
            CREATE TABLE ml_equivalencias_pares (
                grupo_id TEXT,
                sku_a TEXT,
                sku_b TEXT,
                fuente TEXT,
                confianza_pct REAL,
                cos_desc REAL
            )
            """
        )
        pares_db = [
            (sku_grupo_map.get(u, ""), skus[u], skus[v], fte, cp, cw)
            for u, v, fte, cp, cw in pares_finales
            if sku_grupo_map.get(u)
        ]
        con.executemany("INSERT INTO ml_equivalencias_pares VALUES (?,?,?,?,?,?)", pares_db)

        con.execute("CREATE TABLE IF NOT EXISTS ml_equivalencias_meta (clave TEXT PRIMARY KEY, valor TEXT)")
        con.execute(
            "INSERT OR REPLACE INTO ml_equivalencias_meta VALUES ('resumen_modelo', ?)",
            (json.dumps(resumen_modelo, ensure_ascii=False),),
        )
        con.commit()

    artifact = {
        "vec_word": vec_word,
        "vec_char": vec_char,
        "svd": svd,
        "nn_model": nn_model,
        "X_svd": X_svd,
        "clf": clf_final,
        "skus": skus,
        "sku_to_idx": sku_to_idx,
        "sku_grupo_map": {skus[i]: gid for i, gid in sku_grupo_map.items()},
        "meta_items": meta_items,
        "resumen": resumen_modelo,
    }
    joblib.dump(artifact, MODEL_PATH, compress=3)
    _RUNTIME_ARTIFACT = artifact
    _RUNTIME_MTIME = os.path.getmtime(MODEL_PATH)
    return resumen_modelo


def cargar_artefacto_en_memoria() -> dict:
    global _RUNTIME_ARTIFACT, _RUNTIME_MTIME
    if not os.path.exists(MODEL_PATH):
        entrenar_y_construir_indice_equivalencias(forzar_erp=False)
    mtime = os.path.getmtime(MODEL_PATH)
    if _RUNTIME_ARTIFACT is None or mtime > _RUNTIME_MTIME:
        _RUNTIME_ARTIFACT = joblib.load(MODEL_PATH)
        _RUNTIME_MTIME = mtime
    return _RUNTIME_ARTIFACT


def registrar_feedback_equivalencia(sku_1: str, sku_2: str, decision: str, usuario: str = "ADMIN", motivo: str = "") -> dict:
    global _RUNTIME_ARTIFACT
    s1 = str(sku_1 or "").strip().upper()
    s2 = str(sku_2 or "").strip().upper()
    dec = str(decision or "").strip().upper()
    if not s1 or not s2 or s1 == s2:
        raise ValueError("Debes indicar dos SKUs distintos.")
    if dec not in ("CONFIRMAR", "SEPARAR", "ELIMINAR"):
        raise ValueError("Decision invalida. Usa CONFIRMAR, SEPARAR o ELIMINAR.")

    u_sku, v_sku = (s1, s2) if s1 < s2 else (s2, s1)
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with sqlite3.connect(DB_CACHE) as con:
        con.row_factory = sqlite3.Row
        _asegurar_tabla_feedback(con)

        if dec == "ELIMINAR":
            con.execute("DELETE FROM ml_equivalencias_feedback WHERE sku_a = ? AND sku_b = ?", (u_sku, v_sku))
            con.commit()
            return {"ok": True, "accion": "ELIMINADO", "sku_a": u_sku, "sku_b": v_sku}

        con.execute(
            "INSERT OR REPLACE INTO ml_equivalencias_feedback VALUES (?, ?, ?, ?, ?, ?)",
            (u_sku, v_sku, dec, usuario, motivo[:120], ahora),
        )

        # Actualizacion en caliente sobre SQLite para respuesta inmediata (<50ms)
        if dec == "SEPARAR":
            row_g = con.execute(
                "SELECT grupo_id FROM ml_equivalencias_miembros WHERE sku = ?", (s2,)
            ).fetchone()
            con.execute(
                "DELETE FROM ml_equivalencias_pares WHERE (sku_a = ? AND sku_b = ?) OR (sku_a = ? AND sku_b = ?)",
                (u_sku, v_sku, v_sku, u_sku),
            )
            if row_g:
                gid = str(row_g["grupo_id"])
                # Si el nodo s2 ya no tiene aristas dentro del grupo, retirarlo en caliente
                cnt_rest = con.execute(
                    "SELECT COUNT(*) FROM ml_equivalencias_pares WHERE grupo_id = ? AND (sku_a = ? OR sku_b = ?)",
                    (gid, s2),
                ).fetchone()[0]
                if cnt_rest == 0:
                    con.execute("DELETE FROM ml_equivalencias_miembros WHERE grupo_id = ? AND sku = ?", (gid, s2))
                    con.execute("DELETE FROM ml_equivalencias_rescate WHERE grupo_id = ? AND (sku_agotado = ? OR sku_disponible = ?)", (gid, s2, s2))
                    rem = con.execute("SELECT sku, stock_disp FROM ml_equivalencias_miembros WHERE grupo_id = ? ORDER BY es_lider DESC, stock_disp DESC", (gid,)).fetchall()
                    if len(rem) < 2:
                        con.execute("DELETE FROM ml_equivalencias_miembros WHERE grupo_id = ?", (gid,))
                        con.execute("DELETE FROM ml_equivalencias_grupos WHERE grupo_id = ?", (gid,))
                        con.execute("DELETE FROM ml_equivalencias_rescate WHERE grupo_id = ?", (gid,))
                        if _RUNTIME_ARTIFACT:
                            for r_m in rem:
                                _RUNTIME_ARTIFACT["sku_grupo_map"].pop(str(r_m["sku"]), None)
                    else:
                        res_txt = " | ".join(f"{r_m['sku']} ({r_m['stock_disp']})" for r_m in rem)
                        con.execute(
                            "UPDATE ml_equivalencias_grupos SET n_skus = ?, skus_resumen = ? WHERE grupo_id = ?",
                            (len(rem), res_txt, gid),
                        )
                    if _RUNTIME_ARTIFACT:
                        _RUNTIME_ARTIFACT["sku_grupo_map"].pop(s2, None)
        elif dec == "CONFIRMAR":
            # Si alguno ya tiene grupo, anexar o actualizar etiqueta a VALIDADO_HUMANO
            g1 = con.execute("SELECT grupo_id FROM ml_equivalencias_miembros WHERE sku = ?", (s1,)).fetchone()
            g2 = con.execute("SELECT grupo_id FROM ml_equivalencias_miembros WHERE sku = ?", (s2,)).fetchone()
            gid_dest = str(g1["grupo_id"]) if g1 else (str(g2["grupo_id"]) if g2 else "")
            if gid_dest:
                con.execute(
                    "UPDATE ml_equivalencias_pares SET fuente = 'VALIDADO_HUMANO', confianza_pct = 100.0 WHERE grupo_id = ? AND ((sku_a = ? AND sku_b = ?) OR (sku_a = ? AND sku_b = ?))",
                    (gid_dest, u_sku, v_sku, v_sku, u_sku),
                )
                con.execute(
                    "UPDATE ml_equivalencias_miembros SET fuente_vinculo = 'VALIDADO_HUMANO', confianza_pct = 100.0 WHERE grupo_id = ? AND sku IN (?, ?) AND es_lider = 0",
                    (gid_dest, s1, s2),
                )
                con.execute("UPDATE ml_equivalencias_grupos SET tipo_origen = 'VALIDADO_HUMANO', confianza_pct = 100.0 WHERE grupo_id = ?", (gid_dest,))

        con.commit()

    return {"ok": True, "accion": dec, "sku_a": u_sku, "sku_b": v_sku, "creado_en": ahora}


def buscar_equivalencias_hibrido(
    query: str,
    solo_con_stock_grupo: bool = False,
    pack_clase: str = "",
    top_k: int = 25,
) -> dict:
    t0 = time.time()
    q_raw = str(query or "").strip().upper()
    if not q_raw:
        return {"ok": True, "ms": 0.0, "query": "", "resultados": []}

    art = cargar_artefacto_en_memoria()
    skus = art["skus"]
    meta_items = art["meta_items"]
    sku_grupo_map = art["sku_grupo_map"]
    vec_word = art["vec_word"]
    vec_char = art["vec_char"]
    svd = art["svd"]
    nn_model = art["nn_model"]

    q_clean = _limpiar_texto_basico(q_raw)
    _, q_root = _normalizar_raiz_codigo(q_raw)
    q_pack = _extraer_presentacion_envase(q_clean, "", "")
    pack_f = str(pack_clase or "").strip().upper()

    scores_idx: Dict[int, Tuple[float, str]] = {}
    tiene_match_exacto_codigo = False

    # 1. Coincidencia exacta o raiz en SKU / NumeroDeParte
    for idx, m in enumerate(meta_items):
        s_cod = m["sku"]
        np_cod = m["numero_parte"]
        if s_cod == q_raw or (np_cod and np_cod == q_raw):
            scores_idx[idx] = (1.0, "EXACTO_SKU_PARTE")
            tiene_match_exacto_codigo = True
        elif q_root and len(q_root) >= 5 and (q_root in s_cod or (np_cod and q_root in np_cod)):
            scores_idx[idx] = (0.94, "RAIZ_CODIGO")
            tiene_match_exacto_codigo = True
        elif len(q_raw) >= 4 and " " not in q_raw and (s_cod.startswith(q_raw) or (np_cod and np_cod.startswith(q_raw))):
            if idx not in scores_idx:
                scores_idx[idx] = (0.89, "PREFIJO_CODIGO")

    # 2. Busqueda vectorial semantica con supresion de cola de ruido cuando ya hubo match de codigo
    es_consulta_descriptiva = (" " in q_clean) or (not tiene_match_exacto_codigo)
    if es_consulta_descriptiva:
        qw = vec_word.transform([q_clean])
        tiene_palabras_conocidas = (qw.nnz > 0)
        qc = vec_char.transform([q_root or q_clean])
        q_comb = hstack([qw * 1.35, qc * (0.40 if tiene_palabras_conocidas else 0.85)]).tocsr()
        q_svd = normalize(np.ascontiguousarray(svd.transform(q_comb), dtype=np.float32), norm="l2")

        n_k = min(40, len(skus))
        dists, nbrs = nn_model.kneighbors(q_svd, n_neighbors=n_k)
        cos_vals = 1.0 - 0.5 * (dists[0] ** 2)

        min_umbral = 0.86 if tiene_match_exacto_codigo else (0.48 if tiene_palabras_conocidas else 0.76)
        for idx_n, cs_v in zip(nbrs[0].tolist(), cos_vals.tolist()):
            sc = round(max(0.0, float(cs_v)), 4)
            if sc < min_umbral:
                continue
            # Si el usuario especifico un volumen en la consulta (ej. 'UREA 20 LT'), priorizar esa presentacion
            if q_pack["vol_ml"] > 0 and meta_items[idx_n]["presentacion"]:
                p_cand = _extraer_presentacion_envase(meta_items[idx_n]["presentacion"], "", "")
                if p_cand["vol_ml"] > 0 and abs(p_cand["vol_ml"] - q_pack["vol_ml"]) / q_pack["vol_ml"] <= 0.04:
                    sc = min(0.99, sc + 0.08)
                elif p_cand["vol_ml"] > 0:
                    sc = sc - 0.18
            if sc < min_umbral:
                continue
            prev = scores_idx.get(idx_n)
            if prev is None or sc > prev[0]:
                scores_idx[idx_n] = (sc, "SEMANTICO_SKLEARN")

    ordenados = sorted(scores_idx.items(), key=lambda kv: (-kv[1][0], -meta_items[kv[0]]["stock_disp"]))[: top_k * 2]
    grupos_vistos = []
    grupos_set = set()
    for idx_m, _ in ordenados:
        gid = sku_grupo_map.get(skus[idx_m])
        if gid and gid not in grupos_set:
            grupos_set.add(gid)
            grupos_vistos.append(gid)

    grupos_detalle = {}
    if grupos_vistos:
        placeholders = ",".join(["?"] * len(grupos_vistos))
        with sqlite3.connect(DB_CACHE) as con:
            con.row_factory = sqlite3.Row
            for gr in con.execute(f"SELECT * FROM ml_equivalencias_grupos WHERE grupo_id IN ({placeholders})", grupos_vistos):
                gd = dict(gr)
                gd["miembros"] = []
                grupos_detalle[gd["grupo_id"]] = gd
            for mb in con.execute(
                f"SELECT * FROM ml_equivalencias_miembros WHERE grupo_id IN ({placeholders}) ORDER BY stock_disp DESC, venta_2026_usd DESC",
                grupos_vistos,
            ):
                grupos_detalle[mb["grupo_id"]]["miembros"].append(dict(mb))

    resultados = []
    for idx_m, (sim_sc, modo_match) in ordenados:
        m = meta_items[idx_m]
        if pack_f and m.get("pack_clase") != pack_f:
            continue

        gid = sku_grupo_map.get(m["sku"], "")
        g_obj = grupos_detalle.get(gid)
        st_grupo = float(g_obj["stock_disp_total"]) if g_obj else float(m["stock_disp"])
        if solo_con_stock_grupo and st_grupo <= 0:
            continue

        mg_pct = (
            round(((m["precio_global_usd"] - m["costo_usd"]) / m["precio_global_usd"]) * 100.0, 1)
            if m["precio_global_usd"] > 0 and m["costo_usd"] > 0
            else None
        )

        hermanos_disp = []
        if g_obj:
            for h in g_obj["miembros"]:
                if h["sku"] != m["sku"]:
                    hermanos_disp.append({
                        "sku": h["sku"],
                        "descripcion": h["descripcion"],
                        "presentacion": h.get("presentacion", ""),
                        "stock_disp": h["stock_disp"],
                        "almacenes": h["almacenes_detalle"],
                        "costo_usd": h["costo_usd"],
                        "precio_usd": h["precio_global_usd"],
                        "fuente": h["fuente_vinculo"],
                        "confianza_pct": h["confianza_pct"],
                    })

        resultados.append({
            "sku": m["sku"],
            "descripcion": m["descripcion"],
            "presentacion": m.get("presentacion", ""),
            "pack_clase": m.get("pack_clase", "PIEZA_ESTANDAR"),
            "linea_desc": m["linea_desc"],
            "numero_parte": m["numero_parte"],
            "modo_match": modo_match,
            "score_busqueda_pct": round(min(100.0, sim_sc * 100.0), 1),
            "stock_disp": m["stock_disp"],
            "stock_actual": m["stock_actual"],
            "almacenes_detalle": m["almacenes_detalle"],
            "costo_usd": m["costo_usd"],
            "precio_global_usd": m["precio_global_usd"],
            "mg_lista_pct": mg_pct,
            "taxonomia_foton": m["taxonomia_foton"],
            "norma_estandar": m["norma_estandar"],
            "grupo_id": gid,
            "n_hermanos": len(hermanos_disp),
            "stock_disp_grupo": round(st_grupo, 1),
            "tipo_origen_grupo": g_obj["tipo_origen"] if g_obj else "",
            "hermanos": hermanos_disp,
        })
        if len(resultados) >= top_k:
            break

    ms_elapsed = round((time.time() - t0) * 1000.0, 1)
    return {
        "ok": True,
        "ms": ms_elapsed,
        "query": q_raw,
        "resultados": resultados,
    }
