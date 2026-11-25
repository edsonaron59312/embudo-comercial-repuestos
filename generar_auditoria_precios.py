import re
import time
from collections import defaultdict
import numpy as np
import pandas as pd
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.formatting.rule import CellIsRule
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.chart import BarChart, Reference

SRC_FILE = "COSTOS Y PRECIOS.xlsx"
OUT_FILE = "Auditoria_Precios_Foton_Shacman.xlsx"

SPANISH_NA_ENDINGS = (
    "PLANA", "CADENA", "BOCINA", "CABINA", "CORONA", "CAMPANA", "COLUMNA",
    "MEMBRANA", "VENTANA", "PESTANA", "ANTENA", "BOBINA", "TURBINA", "LATINA",
    "INTERNA", "EXTERNA", "CHINA", "FINA", "LONA", "ZONA", "GOMA", "TINA",
    "MINA", "LUNA", "CUNA", "VAINA"
)

CH_FALSE_ENDINGS = (
    "INCH", "SWITCH", "CLUTCH", "BOSCH", "LATCH", "PATCH", "MARCH",
    "TORCH", "ARCH", "TECH", "MECH", "BENCH", "PINCH", "PUNCH"
)

EX_FALSE_ENDINGS = (
    "FLEX", "APEX", "INDEX", "VERTEX", "DUPLEX", "TRIPLEX", "VORTEX",
    "LATEX", "PYREX", "REFLEX", "COMPLEX", "ISX"
)

ALT_FALSE_ENDINGS = ("COBALT", "ASPHALT", "HALT", "SALT")

RH_RE = re.compile(
    r'(?:(?<![A-Z0-9])R\.?\s*H\.?(?![A-Z0-9])|(?<![A-Z0-9])R/H(?![A-Z0-9])|'
    r'\bDERECH[OA]S?\b|\bDERCH[OA]?\b|\bDER\.?(?![A-Z])|\bRIGHT\b|\(\s*D\s*\)|"R"|\bLADO\s+D\b)'
)
LH_RE = re.compile(
    r'(?:(?<![A-Z0-9])L\.?\s*H\.?(?![A-Z0-9])|(?<![A-Z0-9])L/H(?![A-Z0-9])|'
    r'\bIZQUIERD[OA]S?\b|\bIZQ\.?(?![A-Z])|\bLEFT\b|\(\s*I\s*\)|"L"|\bLADO\s+I\b)'
)

STOP_WORDS = {
    "DE", "LA", "EL", "DEL", "LOS", "LAS", "PARA", "CON",
    "EN", "Y", "A", "UN", "UNA", "LADO", "TIPO", "VER"
}

MINOR_WORDS = {
    "PIN", "PERNO", "TUERCA", "TORNILLO", "ARANDELA", "SEGURO",
    "GRAPA", "CLIP", "EMPAQUE", "RETEN", "ORING", "SELLO", "RESORTE", "PASADOR"
}

MAJOR_WORDS = {
    "PUERTA", "CAJA", "ESPEJO", "FARO", "MUELLE", "ESTRIBO", "CABINA",
    "MULTIPLE", "MOTOR", "EJE", "SEMIEJE", "TRAPECIO", "BOCAMAZA",
    "AMORTIGUADOR", "GUARDAFANGO", "GUARDABARRO", "PARACHOQUE", "CAMARA",
    "PANEL", "CAPOT"
}


def parse_suffix(code, item_set):
    found_sufs = []
    cur = code
    ordered_sufs = ["ALT", "NAC", "SOB", "GAR", "PRO", "NA", "CH", "EX", "X"]
    for _ in range(2):
        stripped = False
        for suf in ordered_sufs:
            if cur.endswith(suf) and len(cur) > len(suf) + 3:
                cand = cur[:-len(suf)]
                if cand in item_set:
                    found_sufs.insert(0, suf)
                    cur = cand
                    stripped = True
                    break
                if suf in ("NA", "NAC", "CH", "ALT", "SOB", "EX", "GAR", "PRO"):
                    if suf == "NA" and any(cur.endswith(w) for w in SPANISH_NA_ENDINGS):
                        continue
                    if suf == "CH" and any(cur.endswith(w) for w in CH_FALSE_ENDINGS):
                        continue
                    if suf == "EX" and any(cur.endswith(w) for w in EX_FALSE_ENDINGS):
                        continue
                    if suf == "ALT" and any(cur.endswith(w) for w in ALT_FALSE_ENDINGS):
                        continue
                    if suf == "PRO" and not any(c.isdigit() for c in cand):
                        continue
                    if any(c.isdigit() for c in cand) and len(cand) >= 5:
                        if suf in ("NA", "CH", "EX") and re.search(r"[AEIOU][A-Z]$", cand):
                            if not re.search(r"\d$", cand) and not re.search(r"[A-Z]\d[A-Z]$", cand):
                                continue
                        found_sufs.insert(0, suf)
                        cur = cand
                        stripped = True
                        break
        if not stripped and cur.endswith("N") and len(cur) >= 15 and cur[:-1] in item_set:
            found_sufs.insert(0, "NA")
            cur = cur[:-1]
            stripped = True
        if not stripped:
            break
    suf_label = "+".join(found_sufs) if found_sufs else "BASE"
    return cur, suf_label


def classify_origen(suf):
    if suf == "BASE":
        return "IMPORTACION (BASE)"
    if suf in ("NA", "NAC"):
        return "COMPRA LOCAL (NA)"
    if suf == "CH":
        return "ALTERNATIVO (CH)"
    if suf == "X":
        return "ALTERNATIVO (X)"
    if suf == "ALT":
        return "ALTERNATIVO (ALT)"
    if "NA" in suf:
        return f"COMPRA LOCAL ({suf})"
    if "ALT" in suf:
        return f"ALTERNATIVO ({suf})"
    return f"OTRO ({suf})"


def detect_row_brand(row):
    nl = str(row["Nlinea"]).upper()
    desc = row["Desc_str"]
    code = row["Codigo_Raiz"]
    if "FOTON" in nl:
        return "FOTON"
    if "SHACMAN" in nl:
        return "SHACMAN"
    if re.search(r"\b(FOTON|AUMARK|AUMAN|OLLIN|TUNLAND|EST-A|GALAXY|TM3|TM1|BJ[1-6]\d{3})\b", desc) or re.match(
        r"^(H4|H0|H5|L0|L1|M4|P1|1B2|1B1|K1|E049)", code
    ):
        return "FOTON"
    if re.search(r"\b(SHACMAN|X3000|X5000|X6000|F3000|H3000|L3000|M3000|SX[1-6]\d{3})\b", desc) or re.match(
        r"^(DZ9|DZ1|FDZ|81\d{9}|190003|199000)", code
    ):
        return "SHACMAN"
    return "OTRAS_LINEAS"


def detect_side(desc):
    has_r = bool(RH_RE.search(desc))
    has_l = bool(LH_RE.search(desc))
    if has_r and has_l:
        return "AMBOS"
    if has_r:
        return "RH"
    if has_l:
        return "LH"
    return "SIN_LADO"


def normalize_text(s):
    s = RH_RE.sub(" ", s)
    s = LH_RE.sub(" ", s)
    for a, b in [("Á", "A"), ("É", "E"), ("Í", "I"), ("Ó", "O"), ("Ú", "U"), ("Ñ", "N")]:
        s = s.replace(a, b)
    s = re.sub(r"[^A-Z0-9]+", " ", s).strip()
    return re.sub(r"\s+", " ", s)


def split_part_and_model(desc):
    parts = re.split(r"//|\s/\s", desc, maxsplit=1)
    part_txt = normalize_text(parts[0])
    model_txt = normalize_text(parts[1]) if len(parts) > 1 else ""
    return part_txt, model_txt


def jaccard(a, b):
    sa, sb = set(a.split()) - STOP_WORDS, set(b.split()) - STOP_WORDS
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def first_word_compatible(p1, p2):
    t1, t2 = p1.split()[:2], p2.split()[:2]
    if not t1 or not t2:
        return True
    w1, w2 = t1[0], t2[0]
    if (w1 in MINOR_WORDS and w2 in MAJOR_WORDS) or (w2 in MINOR_WORDS and w1 in MAJOR_WORDS):
        return False
    if (w1 in MINOR_WORDS and w2 == "CONJUNTO") or (w2 in MINOR_WORDS and w1 == "CONJUNTO"):
        return False
    return True


def model_conflict(m1, m2):
    if not m1 or not m2:
        return False
    pat = r"\b(?:BJ\d{4}|SX\d{4}|X\d{4}|F\d{4}|H\d{4}|L\d{4}|WP\d{2}|ISG|ISF|ISM|XML\d{4})\b"
    c1 = set(re.findall(pat, m1))
    c2 = set(re.findall(pat, m2))
    if c1 and c2 and not (c1 & c2):
        p1, p2 = {x[:4] for x in c1}, {x[:4] for x in c2}
        if not (p1 & p2):
            return True
    return False


def code_pair_score(c1, c2):
    if len(c1) != len(c2) or len(c1) < 5:
        return False, 0.0, ""
    diffs = [(i, c1[i], c2[i]) for i in range(len(c1)) if c1[i] != c2[i]]
    if len(diffs) == 1:
        idx, a, b = diffs[0]
        if idx < 2:
            return False, 0.0, ""
        if {a, b} in ({"L", "R"}, {"D", "I"}):
            return True, 1.0, "L_R_SWAP"
        if a.isdigit() and b.isdigit():
            d = abs(int(a) - int(b))
            if d == 1:
                return True, 0.96, "DIGIT_DIFF_1"
            if d == 2:
                return True, 0.84, "DIGIT_DIFF_2"
            if d <= 4 and idx >= len(c1) - 3:
                return True, 0.72, "DIGIT_DIFF_NEAR"
    elif len(diffs) == 2:
        (i1, a1, b1), (i2, a2, b2) = diffs
        if i1 < 2:
            return False, 0.0, ""
        if i2 == i1 + 1 and a1.isdigit() and b1.isdigit() and a2.isdigit() and b2.isdigit():
            if abs(int(a1 + a2) - int(b1 + b2)) in (1, 2):
                return True, 0.93, "TWO_DIGIT_CARRY"
        if {a2, b2} in ({"L", "R"}, {"D", "I"}) and a1.isdigit() and b1.isdigit() and abs(int(a1) - int(b1)) <= 2:
            return True, 0.95, "DIGIT_PLUS_LR"
        if {a1, b1} in ({"L", "R"}, {"D", "I"}) and a2.isdigit() and b2.isdigit() and abs(int(a2) - int(b2)) <= 2:
            return True, 0.95, "DIGIT_PLUS_LR"
    return False, 0.0, ""


def set_col_widths(ws, widths_dict):
    for col_letter, w in widths_dict.items():
        ws.column_dimensions[col_letter].width = w


def main():
    t0 = time.time()
    print(f"Leyendo {SRC_FILE}...")
    df = pd.read_excel(SRC_FILE, sheet_name="Hoja1")
    df["Item_str"] = df["Item"].astype(str).str.strip().str.upper()
    df["Desc_str"] = df["Desciprcion"].astype(str).str.strip().str.upper()
    df["Valor_Venta"] = df["Valor venta"].astype(float)
    item_set = set(df["Item_str"])

    parsed = df["Item_str"].apply(lambda c: parse_suffix(c, item_set))
    df["Codigo_Raiz"] = [p[0] for p in parsed]
    df["Sufijo"] = [p[1] for p in parsed]
    df["Tipo_Origen"] = df["Sufijo"].apply(classify_origen)

    df["Marca_Row"] = df.apply(detect_row_brand, axis=1)
    root_brand = df.groupby("Codigo_Raiz")["Marca_Row"].apply(
        lambda s: "FOTON" if "FOTON" in set(s) else ("SHACMAN" if "SHACMAN" in set(s) else "OTRAS_LINEAS")
    ).to_dict()
    df["Marca"] = df["Codigo_Raiz"].map(root_brand)

    df["Lado_Row"] = df["Desc_str"].apply(detect_side)
    root_side_map = df.groupby("Codigo_Raiz")["Lado_Row"].apply(
        lambda s: "RH" if ("RH" in set(s) and "LH" not in set(s)) else (
            "LH" if ("LH" in set(s) and "RH" not in set(s)) else (
                "AMBOS" if ({"RH", "LH", "AMBOS"} & set(s)) else "SIN_LADO"
            )
        )
    ).to_dict()
    df["Lado"] = df["Codigo_Raiz"].map(root_side_map)

    pm = df["Desc_str"].apply(split_part_and_model)
    df["Desc_Pieza"] = [x[0] for x in pm]
    df["Desc_Modelo"] = [x[1] for x in pm]
    df["Desc_Norm"] = df["Desc_str"].apply(normalize_text)

    df["is_base_sort"] = np.where(df["Sufijo"] == "BASE", 0, 1)
    df_sorted = df.sort_values(["Codigo_Raiz", "is_base_sort"])
    root_agg = df_sorted.groupby("Codigo_Raiz", as_index=False).agg(
        Lado=("Lado", "first"),
        Marca=("Marca", "first"),
        Nlinea=("Nlinea", "first"),
        Desc_Norm=("Desc_Norm", "first"),
        Desc_Pieza=("Desc_Pieza", "first"),
        Desc_Modelo=("Desc_Modelo", "first"),
        Desc_Raw=("Desciprcion", "first"),
        Count=("Item_str", "count")
    )

    rh_roots = root_agg[root_agg["Lado"] == "RH"].copy()
    lh_roots = root_agg[root_agg["Lado"] == "LH"].copy()

    lh_by_len_pref = defaultdict(list)
    lh_by_desc = defaultdict(list)
    for _, row in lh_roots.iterrows():
        c = row["Codigo_Raiz"]
        if len(c) >= 5:
            lh_by_len_pref[(len(c), c[:2])].append(row)
        if len(row["Desc_Norm"]) >= 10:
            lh_by_desc[row["Desc_Norm"]].append(row)

    candidates = []
    for _, rrow in rh_roots.iterrows():
        rc, rdesc, rpieza, rmod = (
            rrow["Codigo_Raiz"], rrow["Desc_Norm"], rrow["Desc_Pieza"], rrow["Desc_Modelo"]
        )
        seen_lc = set()
        if len(rc) >= 5:
            for lrow in lh_by_len_pref.get((len(rc), rc[:2]), []):
                lc = lrow["Codigo_Raiz"]
                ok, cscore, ptype = code_pair_score(rc, lc)
                if not ok or not first_word_compatible(rpieza, lrow["Desc_Pieza"]):
                    continue
                jp = jaccard(rpieza, lrow["Desc_Pieza"])
                jf = jaccard(rdesc, lrow["Desc_Norm"])
                mconf = model_conflict(rmod, lrow["Desc_Modelo"])
                if ptype in ("L_R_SWAP", "DIGIT_PLUS_LR", "DIGIT_DIFF_1", "TWO_DIGIT_CARRY"):
                    if jp < 0.35 or (mconf and jp < 0.70):
                        continue
                elif ptype == "DIGIT_DIFF_2":
                    if jp < 0.50 or mconf:
                        continue
                elif ptype == "DIGIT_DIFF_NEAR":
                    if jp < 0.75 or mconf:
                        continue
                total_score = cscore * 0.55 + jp * 0.35 + jf * 0.10 - (0.08 if mconf else 0.0)
                conf = "ALTA" if (jp >= 0.55 and not mconf) else "MEDIA"
                candidates.append((total_score, rc, lc, ptype, round(jp, 3), conf))
                seen_lc.add(lc)
        if len(rdesc) >= 10:
            for lrow in lh_by_desc.get(rdesc, []):
                lc = lrow["Codigo_Raiz"]
                if lc in seen_lc:
                    continue
                if rrow["Marca"] == lrow["Marca"] and ((len(rmod) >= 3) or (len(rdesc.split()) >= 4)):
                    candidates.append((0.90, rc, lc, "EXACT_DESC", 1.0, "ALTA"))

    candidates.sort(key=lambda x: -x[0])
    used_rh, used_lh = set(), set()
    mirror_map = {}
    pair_meta = {}
    for score, rc, lc, ptype, jp, conf in candidates:
        if rc not in used_rh and lc not in used_lh:
            used_rh.add(rc)
            used_lh.add(lc)
            mirror_map[rc] = lc
            mirror_map[lc] = rc
            pkey = f"{min(rc, lc)} / {max(rc, lc)}"
            pair_meta[rc] = (pkey, ptype, conf)
            pair_meta[lc] = (pkey, ptype, conf)

    df["Grupo_Key"] = df["Codigo_Raiz"].map(
        lambda r: ("ESP-" + min(r, mirror_map[r])) if r in pair_meta else ("UNI-" + r)
    )
    df["Es_Espejo"] = np.where(df["Codigo_Raiz"].isin(mirror_map), "SI", "NO")
    df["Confianza_Espejo"] = df["Codigo_Raiz"].map(
        lambda r: pair_meta[r][2] if r in pair_meta else "EXACTA (CODIGO)"
    )

    grp_counts = df["Grupo_Key"].value_counts()
    multi_keys = set(grp_counts[grp_counts >= 2].index)
    fam_df = df[df["Grupo_Key"].isin(multi_keys)].copy()

    def pick_slot(sub_df):
        if len(sub_df) == 0:
            return None, None, None
        r = sub_df.iloc[0]
        cost_v = None if pd.isna(r["Costo_Promedio"]) else float(r["Costo_Promedio"])
        return r["Item_str"], cost_v, float(r["Valor_Venta"])

    matrix_rows = []
    tipo_fam_map = {}
    for gk, g in fam_df.groupby("Grupo_Key"):
        marca = "FOTON" if "FOTON" in set(g["Marca"]) else ("SHACMAN" if "SHACMAN" in set(g["Marca"]) else "OTRAS_LINEAS")
        nlinea = str(g["Nlinea"].mode().iloc[0])
        es_espejo = g["Es_Espejo"].iloc[0]
        conf = g["Confianza_Espejo"].iloc[0]
        tiene_var = any(s != "BASE" for s in set(g["Sufijo"]))
        if es_espejo == "SI" and tiene_var:
            tipo_fam = "ESPEJO + VARIANTES"
        elif es_espejo == "SI":
            tipo_fam = "SOLO ESPEJO (RH/LH)"
        else:
            tipo_fam = "SOLO VARIANTES"
        tipo_fam_map[gk] = tipo_fam

        g_base = g[g["Sufijo"] == "BASE"]
        desc_ref = str(g_base["Desciprcion"].iloc[0] if len(g_base) > 0 else g["Desciprcion"].iloc[0])

        if es_espejo == "SI":
            c_b1, cost_b1, pv_b1 = pick_slot(g[(g["Sufijo"] == "BASE") & (g["Lado"] == "LH")])
            c_b2, cost_b2, pv_b2 = pick_slot(g[(g["Sufijo"] == "BASE") & (g["Lado"] == "RH")])
            c_n1, _, pv_n1 = pick_slot(g[(g["Sufijo"].isin(["NA", "NAC"])) & (g["Lado"] == "LH")])
            c_n2, _, pv_n2 = pick_slot(g[(g["Sufijo"].isin(["NA", "NAC"])) & (g["Lado"] == "RH")])
        else:
            c_b1, cost_b1, pv_b1 = pick_slot(g[g["Sufijo"] == "BASE"])
            c_b2, cost_b2, pv_b2 = None, None, None
            c_n1, _, pv_n1 = pick_slot(g[g["Sufijo"].isin(["NA", "NAC"])])
            c_n2, _, pv_n2 = None, None, None

        g_ch = g[g["Sufijo"] == "CH"]
        g_x = g[g["Sufijo"] == "X"]
        g_alt = g[g["Sufijo"].str.contains("ALT")]
        g_otros = g[~g["Sufijo"].isin(["BASE", "NA", "NAC", "CH", "X"]) & ~g["Sufijo"].str.contains("ALT")]

        pv_ch = float(g_ch["Valor_Venta"].mean()) if len(g_ch) > 0 else None
        pv_x = float(g_x["Valor_Venta"].mean()) if len(g_x) > 0 else None
        pv_alt = float(g_alt["Valor_Venta"].mean()) if len(g_alt) > 0 else None
        otros_str = ", ".join(sorted(set(g_otros["Sufijo"]))) if len(g_otros) > 0 else ""

        diff_b = abs(pv_b1 - pv_b2) if (pv_b1 is not None and pv_b2 is not None) else 0.0
        diff_n = abs(pv_n1 - pv_n2) if (pv_n1 is not None and pv_n2 is not None) else 0.0
        base_pvs = [x for x in (pv_b1, pv_b2) if x is not None]
        na_pvs = [x for x in (pv_n1, pv_n2) if x is not None]

        flag_eb = diff_b > 0.01
        flag_en = diff_n > 0.01
        flag_na_lt = bool(base_pvs and na_pvs and (min(na_pvs) < max(base_pvs) - 0.01))
        flag_na_gt35 = bool(base_pvs and na_pvs and (max(na_pvs) > max(base_pvs) * 1.35))
        flag_alt_caro = bool(base_pvs and any(v is not None and v > max(base_pvs) + 0.01 for v in (pv_ch, pv_x, pv_alt)))

        if flag_eb or flag_en or flag_na_lt:
            prio_rank, estado_init = 1, "Pendiente"
        elif flag_na_gt35 or flag_alt_caro:
            prio_rank, estado_init = 2, "Pendiente"
        else:
            prio_rank, estado_init = 3, "Sin Cambios"

        matrix_rows.append({
            "Grupo_ID": gk,
            "Marca": marca,
            "Nlinea": nlinea,
            "Tipo_Familia": tipo_fam,
            "Confianza": conf,
            "Descripcion_Ref": desc_ref,
            "Total_SKUs": int(len(g)),
            "Stock_Total": float(g["StockActual"].sum()),
            "Valor_Stock_PV": float((g["StockActual"] * g["Valor_Venta"]).sum()),
            "Cod_Base_LH": c_b1, "Costo_Base_LH": cost_b1, "PV_Base_LH": pv_b1,
            "Cod_Base_RH": c_b2, "Costo_Base_RH": cost_b2, "PV_Base_RH": pv_b2,
            "Cod_NA_LH": c_n1, "PV_NA_LH": pv_n1,
            "Cod_NA_RH": c_n2, "PV_NA_RH": pv_n2,
            "PV_CH": pv_ch, "PV_X": pv_x, "PV_ALT": pv_alt,
            "Otros_Sufijos": otros_str,
            "Estado_Init": estado_init,
            "_marca_rank": {"FOTON": 1, "SHACMAN": 2, "OTRAS_LINEAS": 3}[marca],
            "_prio_rank": prio_rank,
        })

    mat = pd.DataFrame(matrix_rows).sort_values(
        ["_marca_rank", "_prio_rank", "Valor_Stock_PV"],
        ascending=[True, True, False]
    ).reset_index(drop=True)

    grp_order = {gk: idx for idx, gk in enumerate(mat["Grupo_ID"])}
    suf_order = {"BASE": 1, "NA": 2, "NAC": 3, "CH": 4, "X": 5, "ALT": 6}
    lado_order = {"LH": 1, "RH": 2, "AMBOS": 3, "SIN_LADO": 4}

    fam_df["Tipo_Familia"] = fam_df["Grupo_Key"].map(tipo_fam_map)
    fam_df["_gord"] = fam_df["Grupo_Key"].map(grp_order)
    fam_df["_sord"] = fam_df["Sufijo"].map(lambda s: suf_order.get(s, 9))
    fam_df["_lord"] = fam_df["Lado"].map(lambda l: lado_order.get(l, 5))
    det_df = fam_df.sort_values(["_gord", "_sord", "_lord", "Item_str"]).reset_index(drop=True)

    anom_neg = df[df["Utilidad"] < 0].copy()
    anom_neg["Tipo_Anomalia"] = "BAJO COSTO (MG < 0)"
    anom_neg["_arank"] = 1
    anom_neg["_impact_sort"] = anom_neg["StockActual"] * anom_neg["Utilidad"]

    anom_nocost = df[df["Costo_Promedio"].isna()].copy()
    anom_nocost["Tipo_Anomalia"] = "SIN COSTO PROMEDIO"
    anom_nocost["_arank"] = 2
    anom_nocost["_impact_sort"] = -(anom_nocost["StockActual"] * anom_nocost["Valor_Venta"])

    anom_df = pd.concat([anom_neg, anom_nocost], ignore_index=True)
    anom_df["_mrank"] = anom_df["Marca"].map({"FOTON": 1, "SHACMAN": 2, "OTRAS_LINEAS": 3})
    anom_df = anom_df.sort_values(["_arank", "_mrank", "_impact_sort"]).reset_index(drop=True)

    brand_catalog_stats = {}
    for m in ["FOTON", "SHACMAN", "OTRAS_LINEAS"]:
        sub = df[df["Marca"] == m]
        brand_catalog_stats[m] = {
            "skus": int(len(sub)),
            "stock": float(sub["StockActual"].sum()),
            "val_costo": float((sub["StockActual"] * sub["Costo_Promedio"].fillna(0)).sum()),
            "val_venta": float((sub["StockActual"] * sub["Valor_Venta"]).sum()),
        }

    # Cargar libro original para conservar Hoja1 intacta
    wb = openpyxl.load_workbook(SRC_FILE)
    ws_orig = wb["Hoja1"]
    hoja1_last_row = ws_orig.max_row

    ws_dash = wb.create_sheet("Dashboard_Resumen", 0)
    ws_mat = wb.create_sheet("Matriz_SuperFamilias", 1)
    ws_det = wb.create_sheet("Detalle_Codigos_Familia", 2)
    ws_anom = wb.create_sheet("Auditoria_BajoCosto_SinCosto", 3)

    # Estilos corporativos
    font_name = "Calibri"
    f_title = Font(name=font_name, size=15, bold=True, color="FFFFFF")
    f_subtitle = Font(name=font_name, size=10, italic=True, color="CBD5E1")
    f_sec = Font(name=font_name, size=11, bold=True, color="1E293B")
    f_hdr = Font(name=font_name, size=10, bold=True, color="FFFFFF")
    f_body = Font(name=font_name, size=10, color="0F172A")
    f_body_bold = Font(name=font_name, size=10, bold=True, color="0F172A")
    f_input = Font(name=font_name, size=10, bold=True, color="1D4ED8")
    f_kpi_lbl = Font(name=font_name, size=9, bold=True, color="475569")
    f_kpi_val = Font(name=font_name, size=14, bold=True, color="0F172A")
    f_kpi_red = Font(name=font_name, size=14, bold=True, color="B91C1C")
    f_kpi_grn = Font(name=font_name, size=14, bold=True, color="15803D")

    fill_navy = PatternFill("solid", fgColor="1E293B")
    fill_slate = PatternFill("solid", fgColor="334155")
    fill_sec = PatternFill("solid", fgColor="E2E8F0")
    fill_zebra = PatternFill("solid", fgColor="F8FAFC")
    fill_white = PatternFill("solid", fgColor="FFFFFF")
    fill_total = PatternFill("solid", fgColor="E2E8F0")
    fill_input = PatternFill("solid", fgColor="DBEAFE")
    fill_card = PatternFill("solid", fgColor="F1F5F9")

    fill_red = PatternFill("solid", fgColor="FEE2E2")
    font_red = Font(name=font_name, size=10, bold=True, color="991B1B")
    fill_amber = PatternFill("solid", fgColor="FEF3C7")
    font_amber = Font(name=font_name, size=10, bold=True, color="92400E")
    fill_green = PatternFill("solid", fgColor="DCFCE7")
    font_green = Font(name=font_name, size=10, bold=True, color="166534")

    thin_side = Side(style="thin", color="CBD5E1")
    med_navy = Side(style="medium", color="1E293B")
    b_thin = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
    b_total = Border(left=thin_side, right=thin_side, top=med_navy, bottom=med_navy)

    al_left = Alignment(horizontal="left", vertical="center")
    al_center = Alignment(horizontal="center", vertical="center")
    al_right = Alignment(horizontal="right", vertical="center")
    al_hdr = Alignment(horizontal="center", vertical="center", wrap_text=True)

    fmt_usd = '$#,##0.00;($#,##0.00);"-"'
    fmt_usd0 = '$#,##0;($#,##0);"-"'
    fmt_int = "#,##0"
    fmt_pct = "0.0%"

    # --- PESTANA 2: Matriz_SuperFamilias ---
    mat_headers = [
        "Grupo_ID", "Marca", "Nlinea", "Tipo_Familia", "Confianza_Match",
        "Descripcion_Ref", "Total_SKUs", "Stock_Total", "Valor_Stock_PV",
        "Cod_Base_LH_Unico", "Costo_Base_LH", "PV_Base_LH",
        "Cod_Base_RH", "Costo_Base_RH", "PV_Base_RH",
        "Diff_Espejo_Base", "Alerta_Espejo_Base",
        "Cod_NA_LH_Unico", "PV_NA_LH", "Cod_NA_RH", "PV_NA_RH",
        "Diff_Espejo_NA", "Alerta_Espejo_NA", "Alerta_Regla_NA",
        "PV_CH", "PV_X", "PV_ALT", "Otros_Sufijos", "Alerta_Alt_Caro",
        "PV_Sugerido_Base", "PV_Sugerido_NA", "Prioridad", "Estado_Revision"
    ]
    ws_mat.row_dimensions[1].height = 30
    for ci, h in enumerate(mat_headers, 1):
        c = ws_mat.cell(1, ci, h)
        c.font, c.fill, c.alignment, c.border = f_hdr, fill_navy, al_hdr, b_thin

    mat_last_row = len(mat) + 1
    for i, r in enumerate(mat.itertuples(index=False), start=2):
        row_vals = [
            r.Grupo_ID, r.Marca, r.Nlinea, r.Tipo_Familia, r.Confianza,
            r.Descripcion_Ref, r.Total_SKUs, r.Stock_Total, r.Valor_Stock_PV,
            r.Cod_Base_LH, r.Costo_Base_LH, r.PV_Base_LH,
            r.Cod_Base_RH, r.Costo_Base_RH, r.PV_Base_RH,
            f"=IF(AND(ISNUMBER(L{i}),ISNUMBER(O{i})),ABS(L{i}-O{i}),0)",
            f'=IF(P{i}>Dashboard_Resumen!$C$9,"DESIGUAL","OK")',
            r.Cod_NA_LH, r.PV_NA_LH, r.Cod_NA_RH, r.PV_NA_RH,
            f"=IF(AND(ISNUMBER(S{i}),ISNUMBER(U{i})),ABS(S{i}-U{i}),0)",
            f'=IF(V{i}>Dashboard_Resumen!$C$9,"DESIGUAL","OK")',
            f'=IF(AND(COUNT(L{i},O{i})>0,COUNT(S{i},U{i})>0),IF(MIN(S{i},U{i})<MAX(L{i},O{i})-Dashboard_Resumen!$C$9,"NA < BASE",IF(MAX(S{i},U{i})>MAX(L{i},O{i})*(1+Dashboard_Resumen!$C$7),"BRECHA > MAX","OK")),"N/A")',
            r.PV_CH, r.PV_X, r.PV_ALT, r.Otros_Sufijos,
            f'=IF(AND(COUNT(L{i},O{i})>0,COUNT(Y{i},Z{i},AA{i})>0),IF(MAX(Y{i},Z{i},AA{i})>MAX(L{i},O{i})+Dashboard_Resumen!$C$9,"ALT > BASE","OK"),"N/A")',
            f'=IF(COUNT(L{i},O{i})=0,"",ROUND(IF(Dashboard_Resumen!$C$5="MAX",MAX(L{i},O{i}),AVERAGE(L{i},O{i})),2))',
            f'=IF(COUNT(S{i},U{i})=0,"",IF(ISNUMBER(AD{i}),ROUND(IF(MIN(S{i},U{i})<AD{i}-Dashboard_Resumen!$C$9,AD{i}*(1+Dashboard_Resumen!$C$6),IF(MAX(S{i},U{i})>AD{i}*(1+Dashboard_Resumen!$C$7),AD{i}*(1+Dashboard_Resumen!$C$7),MAX(S{i},U{i}))),2),MAX(S{i},U{i})))',
            f'=IF(OR(Q{i}="DESIGUAL",W{i}="DESIGUAL",X{i}="NA < BASE"),"CRITICO",IF(OR(X{i}="BRECHA > MAX",AC{i}="ALT > BASE"),"REVISAR","OK"))',
            r.Estado_Init
        ]
        zfill = fill_zebra if (i % 2 == 1) else fill_white
        for ci, val in enumerate(row_vals, 1):
            clean_val = None if (isinstance(val, float) and np.isnan(val)) else val
            cell = ws_mat.cell(i, ci, clean_val)
            cell.font = f_input if ci == 33 else f_body
            cell.fill = fill_input if ci == 33 else zfill
            cell.border = b_thin
            if ci in (7, 8):
                cell.number_format, cell.alignment = fmt_int, al_right
            elif ci in (9, 11, 12, 14, 15, 16, 19, 21, 22, 25, 26, 27, 30, 31):
                cell.number_format, cell.alignment = fmt_usd, al_right
            elif ci in (2, 4, 5, 17, 23, 24, 28, 29, 32, 33):
                cell.alignment = al_center
            else:
                cell.alignment = al_left

    ws_mat.freeze_panes = "C2"
    ws_mat.auto_filter.ref = f"A1:AG{mat_last_row}"
    dv_mat = DataValidation(
        type="list",
        formula1='"Pendiente,Igualar Espejos,Ajustar NA,Revisar Alternativo,Aprobado,Sin Cambios"',
        allow_blank=True
    )
    ws_mat.add_data_validation(dv_mat)
    dv_mat.add(f"AG2:AG{mat_last_row}")

    ws_mat.conditional_formatting.add(f"Q2:Q{mat_last_row}", CellIsRule(operator="equal", formula=['"DESIGUAL"'], fill=fill_red, font=font_red))
    ws_mat.conditional_formatting.add(f"W2:W{mat_last_row}", CellIsRule(operator="equal", formula=['"DESIGUAL"'], fill=fill_red, font=font_red))
    ws_mat.conditional_formatting.add(f"X2:X{mat_last_row}", CellIsRule(operator="equal", formula=['"NA < BASE"'], fill=fill_red, font=font_red))
    ws_mat.conditional_formatting.add(f"X2:X{mat_last_row}", CellIsRule(operator="equal", formula=['"BRECHA > MAX"'], fill=fill_amber, font=font_amber))
    ws_mat.conditional_formatting.add(f"AC2:AC{mat_last_row}", CellIsRule(operator="equal", formula=['"ALT > BASE"'], fill=fill_amber, font=font_amber))
    ws_mat.conditional_formatting.add(f"AF2:AF{mat_last_row}", CellIsRule(operator="equal", formula=['"CRITICO"'], fill=fill_red, font=font_red))
    ws_mat.conditional_formatting.add(f"AF2:AF{mat_last_row}", CellIsRule(operator="equal", formula=['"REVISAR"'], fill=fill_amber, font=font_amber))
    ws_mat.conditional_formatting.add(f"AF2:AF{mat_last_row}", CellIsRule(operator="equal", formula=['"OK"'], fill=fill_green, font=font_green))

    set_col_widths(ws_mat, {
        "A": 21, "B": 13, "C": 23, "D": 21, "E": 15, "F": 38, "G": 10, "H": 11, "I": 15,
        "J": 19, "K": 12, "L": 12, "M": 19, "N": 12, "O": 12, "P": 13, "Q": 14,
        "R": 19, "S": 12, "T": 19, "U": 12, "V": 13, "W": 14, "X": 15,
        "Y": 11, "Z": 11, "AA": 11, "AB": 13, "AC": 14, "AD": 15, "AE": 15, "AF": 12, "AG": 18
    })

    # --- PESTANA 3: Detalle_Codigos_Familia ---
    det_headers = [
        "Grupo_ID", "Marca", "Tipo_Familia", "Item", "Codigo_Raiz", "Sufijo",
        "Tipo_Origen", "Lado", "Desciprcion", "Nlinea", "StockActual",
        "Costo_Promedio", "PV_Actual", "Utilidad_Actual", "MG_Actual_Pct",
        "Prioridad_Familia", "PV_Sugerido_Auto", "PV_Final_Analista",
        "PV_Aplicado", "Variacion_PV_USD", "Variacion_PV_Pct",
        "Nuevo_MG_Pct", "Impacto_Valor_Stock_USD"
    ]
    ws_det.row_dimensions[1].height = 30
    for ci, h in enumerate(det_headers, 1):
        c = ws_det.cell(1, ci, h)
        c.font, c.fill, c.alignment, c.border = f_hdr, fill_navy, al_hdr, b_thin

    det_last_row = len(det_df) + 1
    mat_row_map = {gk: idx + 2 for idx, gk in enumerate(mat["Grupo_ID"])}
    idx_rng_a = f"Matriz_SuperFamilias!$A$2:$A${mat_last_row}"
    idx_rng_ad = f"Matriz_SuperFamilias!$AD$2:$AD${mat_last_row}"
    idx_rng_ae = f"Matriz_SuperFamilias!$AE$2:$AE${mat_last_row}"
    idx_rng_af = f"Matriz_SuperFamilias!$AF$2:$AF${mat_last_row}"

    for i, r in enumerate(det_df.itertuples(index=False), start=2):
        cost_val = None if pd.isna(r.Costo_Promedio) else float(r.Costo_Promedio)
        pv_val = float(r.Valor_Venta)
        m_match = f"MATCH(A{i},{idx_rng_a},0)"
        f_prio = f"=INDEX({idx_rng_af},{m_match})"
        f_sug = (
            f'=IF(F{i}="BASE",INDEX({idx_rng_ad},{m_match}),'
            f'IF(OR(F{i}="NA",F{i}="NAC"),INDEX({idx_rng_ae},{m_match}),M{i}))'
        )
        row_vals = [
            r.Grupo_Key, r.Marca, r.Tipo_Familia, r.Item_str, r.Codigo_Raiz, r.Sufijo,
            r.Tipo_Origen, r.Lado, str(r.Desciprcion), str(r.Nlinea), float(r.StockActual),
            cost_val, pv_val,
            f"=IF(ISNUMBER(L{i}),M{i}-L{i},M{i})",
            f"=IF(M{i}>0,N{i}/M{i},0)",
            f_prio, f_sug, None,
            f"=IF(ISNUMBER(R{i}),R{i},IF(ISNUMBER(Q{i}),Q{i},M{i}))",
            f"=S{i}-M{i}",
            f"=IF(M{i}>0,(S{i}-M{i})/M{i},0)",
            f"=IF(AND(S{i}>0,ISNUMBER(L{i})),(S{i}-L{i})/S{i},IF(S{i}>0,1,0))",
            f"=K{i}*(S{i}-M{i})"
        ]
        zfill = fill_zebra if (mat_row_map[r.Grupo_Key] % 2 == 1) else fill_white
        for ci, val in enumerate(row_vals, 1):
            cell = ws_det.cell(i, ci, val)
            cell.font = f_input if ci == 18 else f_body
            cell.fill = fill_input if ci == 18 else zfill
            cell.border = b_thin
            if ci == 11:
                cell.number_format, cell.alignment = fmt_int, al_right
            elif ci in (12, 13, 14, 17, 18, 19, 20, 23):
                cell.number_format, cell.alignment = fmt_usd, al_right
            elif ci in (15, 21, 22):
                cell.number_format, cell.alignment = fmt_pct, al_right
            elif ci in (2, 3, 6, 8, 16):
                cell.alignment = al_center
            else:
                cell.alignment = al_left

    ws_det.freeze_panes = "E2"
    ws_det.auto_filter.ref = f"A1:W{det_last_row}"
    ws_det.conditional_formatting.add(f"P2:P{det_last_row}", CellIsRule(operator="equal", formula=['"CRITICO"'], fill=fill_red, font=font_red))
    ws_det.conditional_formatting.add(f"P2:P{det_last_row}", CellIsRule(operator="equal", formula=['"REVISAR"'], fill=fill_amber, font=font_amber))
    ws_det.conditional_formatting.add(f"P2:P{det_last_row}", CellIsRule(operator="equal", formula=['"OK"'], fill=fill_green, font=font_green))
    ws_det.conditional_formatting.add(f"O2:O{det_last_row}", CellIsRule(operator="lessThan", formula=["0"], fill=fill_red, font=font_red))
    ws_det.conditional_formatting.add(f"V2:V{det_last_row}", CellIsRule(operator="lessThan", formula=["0"], fill=fill_red, font=font_red))

    set_col_widths(ws_det, {
        "A": 21, "B": 13, "C": 21, "D": 20, "E": 18, "F": 9, "G": 20, "H": 10,
        "I": 40, "J": 23, "K": 11, "L": 13, "M": 12, "N": 13, "O": 12, "P": 14,
        "Q": 15, "R": 16, "S": 13, "T": 14, "U": 13, "V": 12, "W": 17
    })

    # --- PESTANA 4: Auditoria_BajoCosto_SinCosto ---
    anom_headers = [
        "Tipo_Anomalia", "Marca", "Item", "Codigo_Raiz", "Sufijo", "Desciprcion",
        "Nlinea", "StockActual", "Costo_Promedio", "PV_Actual",
        "Utilidad_Unitaria", "MG_Actual_Pct", "Valor_Stock_PV",
        "Perdida_Latente_Stock", "PV_Minimo_Objetivo", "Lift_Ajuste_Objetivo",
        "Estado_Accion"
    ]
    ws_anom.row_dimensions[1].height = 30
    for ci, h in enumerate(anom_headers, 1):
        c = ws_anom.cell(1, ci, h)
        c.font, c.fill, c.alignment, c.border = f_hdr, fill_navy, al_hdr, b_thin

    anom_last_row = len(anom_df) + 1
    for i, r in enumerate(anom_df.itertuples(index=False), start=2):
        cost_val = None if pd.isna(r.Costo_Promedio) else float(r.Costo_Promedio)
        pv_val = float(r.Valor_Venta)
        row_vals = [
            r.Tipo_Anomalia, r.Marca, r.Item_str, r.Codigo_Raiz, r.Sufijo,
            str(r.Desciprcion), str(r.Nlinea), float(r.StockActual), cost_val, pv_val,
            f"=IF(ISNUMBER(I{i}),J{i}-I{i},J{i})",
            f"=IF(J{i}>0,K{i}/J{i},0)",
            f"=H{i}*J{i}",
            f"=IF(AND(ISNUMBER(I{i}),K{i}<0),H{i}*K{i},0)",
            f'=IF(ISNUMBER(I{i}),ROUND(I{i}/(1-Dashboard_Resumen!$C$8),2),"Cargar Costo")',
            f"=IF(ISNUMBER(O{i}),MAX(0,O{i}-J{i})*H{i},0)",
            "Pendiente"
        ]
        zfill = fill_zebra if (i % 2 == 1) else fill_white
        for ci, val in enumerate(row_vals, 1):
            cell = ws_anom.cell(i, ci, val)
            cell.font = f_input if ci == 17 else f_body
            cell.fill = fill_input if ci == 17 else zfill
            cell.border = b_thin
            if ci == 8:
                cell.number_format, cell.alignment = fmt_int, al_right
            elif ci in (9, 10, 11, 13, 14, 15, 16):
                cell.number_format, cell.alignment = fmt_usd, al_right
            elif ci == 12:
                cell.number_format, cell.alignment = fmt_pct, al_right
            elif ci in (1, 2, 5, 17):
                cell.alignment = al_center
            else:
                cell.alignment = al_left

    ws_anom.freeze_panes = "D2"
    ws_anom.auto_filter.ref = f"A1:Q{anom_last_row}"
    dv_anom = DataValidation(
        type="list",
        formula1='"Pendiente,Corregir Precio,Cargar Costo ERP,Liquidacion Autorizada,Resuelto"',
        allow_blank=True
    )
    ws_anom.add_data_validation(dv_anom)
    dv_anom.add(f"Q2:Q{anom_last_row}")

    ws_anom.conditional_formatting.add(f"A2:A{anom_last_row}", CellIsRule(operator="equal", formula=['"BAJO COSTO (MG < 0)"'], fill=fill_red, font=font_red))
    ws_anom.conditional_formatting.add(f"A2:A{anom_last_row}", CellIsRule(operator="equal", formula=['"SIN COSTO PROMEDIO"'], fill=fill_amber, font=font_amber))
    ws_anom.conditional_formatting.add(f"N2:N{anom_last_row}", CellIsRule(operator="lessThan", formula=["0"], fill=fill_red, font=font_red))

    set_col_widths(ws_anom, {
        "A": 22, "B": 13, "C": 20, "D": 18, "E": 9, "F": 40, "G": 24, "H": 11,
        "I": 14, "J": 13, "K": 14, "L": 12, "M": 16, "N": 17, "O": 16, "P": 17, "Q": 20
    })

    # --- PESTANA 1: Dashboard_Resumen ---
    ws_dash.views.sheetView[0].showGridLines = False
    ws_dash.merge_cells("B2:M2")
    ws_dash["B2"] = "AUDITORIA INTEGRAL DE PRICING - REPUESTOS FOTON Y SHACMAN"
    ws_dash["B2"].font, ws_dash["B2"].fill = f_title, fill_navy
    ws_dash["B2"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws_dash.row_dimensions[2].height = 30

    ws_dash.merge_cells("B3:M3")
    ws_dash["B3"] = "Control de Pares Espejo (RH/LH), Regla Importacion vs Compra Local (NA/NAC), Alternativos (CH/X/ALT) y Anomalias de Costo"
    ws_dash["B3"].font, ws_dash["B3"].fill = f_subtitle, fill_slate
    ws_dash["B3"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws_dash.row_dimensions[3].height = 20

    ws_dash.merge_cells("B4:D4")
    ws_dash["B4"] = "PARAMETROS DE REGLAS DE PRICING (EDITABLES)"
    ws_dash["B4"].font, ws_dash["B4"].fill, ws_dash["B4"].alignment = f_sec, fill_sec, al_left
    ws_dash.row_dimensions[4].height = 22

    params = [
        ("Regla Homologacion Espejos (RH/LH)", "MAX", "MAX o PROMEDIO", "@"),
        ("Prima Compra Local NA sobre BASE", 0.10, "Ej. 10% sobre PV BASE", fmt_pct),
        ("Brecha Maxima NA sobre BASE", 0.35, "Tope sugerido alerta", fmt_pct),
        ("Margen Objetivo Minimo (Bajo Costo)", 0.25, "Para PV minimo", fmt_pct),
        ("Tolerancia Diferencia Espejos (USD)", 0.01, "Umbral de igualdad", fmt_usd),
    ]
    for idx, (lbl, val, note, num_fmt) in enumerate(params, start=5):
        ws_dash.row_dimensions[idx].height = 20
        c1 = ws_dash.cell(idx, 2, lbl)
        c1.font, c1.fill, c1.border, c1.alignment = f_body_bold, fill_white, b_thin, al_left
        c2 = ws_dash.cell(idx, 3, val)
        c2.font, c2.fill, c2.border, c2.alignment, c2.number_format = f_input, fill_input, b_thin, al_center, num_fmt
        c3 = ws_dash.cell(idx, 4, note)
        c3.font = Font(name=font_name, size=9, italic=True, color="64748B")
        c3.fill, c3.border, c3.alignment = fill_white, b_thin, al_left

    dv_regla = DataValidation(type="list", formula1='"MAX,PROMEDIO"', allow_blank=False)
    ws_dash.add_data_validation(dv_regla)
    dv_regla.add("C5")

    ws_dash.merge_cells("F4:M4")
    ws_dash["F4"] = "INDICADORES CLAVE DEL CATALOGO (FORMULAS EN VIVO)"
    ws_dash["F4"].font, ws_dash["F4"].fill, ws_dash["F4"].alignment = f_sec, fill_sec, al_left

    kpi_cards = [
        (5, 6, 7, "TOTAL SKUs EN CATALOGO (Hoja1)", f"=COUNTA(Hoja1!A2:A{hoja1_last_row})", fmt_int, f_kpi_val),
        (5, 8, 9, "FAMILIAS AUDITADAS (2+ SKUs)", f"=COUNTA(Matriz_SuperFamilias!A2:A{mat_last_row})", fmt_int, f_kpi_val),
        (5, 10, 11, "FAMILIAS EN ALERTA CRITICA", f'=COUNTIF(Matriz_SuperFamilias!AF2:AF{mat_last_row},"CRITICO")', fmt_int, f_kpi_red),
        (5, 12, 13, "SKUs VENDIENDO BAJO COSTO", f'=COUNTIF(Auditoria_BajoCosto_SinCosto!A2:A{anom_last_row},"BAJO COSTO (MG < 0)")', fmt_int, f_kpi_red),
        (8, 6, 7, "LIFT POSITIVO EN STOCK (ESPEJOS + NA)", f'=SUMIF(Detalle_Codigos_Familia!W2:W{det_last_row},">0")', fmt_usd0, f_kpi_grn),
        (8, 8, 9, "AJUSTE POR TOPE BRECHA NA > MAX", f'=SUMIF(Detalle_Codigos_Familia!W2:W{det_last_row},"<0")', fmt_usd0, f_kpi_val),
        (8, 10, 11, "PERDIDA LATENTE BAJO COSTO (STOCK)", f"=SUM(Auditoria_BajoCosto_SinCosto!N2:N{anom_last_row})", fmt_usd0, f_kpi_red),
        (8, 12, 13, "SKUs SIN COSTO PROMEDIO", f'=COUNTIF(Auditoria_BajoCosto_SinCosto!A2:A{anom_last_row},"SIN COSTO PROMEDIO")', fmt_int, f_kpi_val),
    ]
    ws_dash.row_dimensions[7].height = 8
    for r0, c1, c2, title, formula, fmt, vfont in kpi_cards:
        ws_dash.merge_cells(start_row=r0, start_column=c1, end_row=r0, end_column=c2)
        ws_dash.merge_cells(start_row=r0 + 1, start_column=c1, end_row=r0 + 1, end_column=c2)
        ct = ws_dash.cell(r0, c1, title)
        ct.font, ct.alignment = f_kpi_lbl, al_center
        cv = ws_dash.cell(r0 + 1, c1, formula)
        cv.font, cv.alignment, cv.number_format = vfont, al_center, fmt
        for rr in (r0, r0 + 1):
            for cc in range(c1, c2 + 1):
                ws_dash.cell(rr, cc).border = b_thin
                ws_dash.cell(rr, cc).fill = fill_card

    # Tabla 1: Resumen de Inventario e Impacto por Marca
    ws_dash.merge_cells("B12:M12")
    ws_dash["B12"] = "1. RESUMEN DE CATALOGO E IMPACTO ECONOMICO POR MARCA"
    ws_dash["B12"].font, ws_dash["B12"].fill = f_sec, fill_sec
    ws_dash.row_dimensions[12].height = 22

    t1_headers = [
        "Marca", "Total SKUs", "Stock (Unds.)", "Valor Costo (USD)", "Valor Venta (USD)",
        "Familias (2+ SKUs)", "Familias CRITICO", "SKUs Bajo Costo",
        "Perdida Latente Stock", "SKUs Sin Costo", "Lift Positivo Stock", "Impacto Neto Stock"
    ]
    ws_dash.row_dimensions[13].height = 28
    for idx, h in enumerate(t1_headers, start=2):
        c = ws_dash.cell(13, idx, h)
        c.font, c.fill, c.alignment, c.border = f_hdr, fill_navy, al_hdr, b_thin

    marcas_list = ["FOTON", "SHACMAN", "OTRAS_LINEAS"]
    for off, m in enumerate(marcas_list):
        rr = 14 + off
        ws_dash.row_dimensions[rr].height = 21
        st = brand_catalog_stats[m]
        vals = [
            m, st["skus"], st["stock"], st["val_costo"], st["val_venta"],
            f'=COUNTIF(Matriz_SuperFamilias!$B$2:$B${mat_last_row},B{rr})',
            f'=COUNTIFS(Matriz_SuperFamilias!$B$2:$B${mat_last_row},B{rr},Matriz_SuperFamilias!$AF$2:$AF${mat_last_row},"CRITICO")',
            f'=COUNTIFS(Auditoria_BajoCosto_SinCosto!$B$2:$B${anom_last_row},B{rr},Auditoria_BajoCosto_SinCosto!$A$2:$A${anom_last_row},"BAJO COSTO (MG < 0)")',
            f'=SUMIFS(Auditoria_BajoCosto_SinCosto!$N$2:$N${anom_last_row},Auditoria_BajoCosto_SinCosto!$B$2:$B${anom_last_row},B{rr})',
            f'=COUNTIFS(Auditoria_BajoCosto_SinCosto!$B$2:$B${anom_last_row},B{rr},Auditoria_BajoCosto_SinCosto!$A$2:$A${anom_last_row},"SIN COSTO PROMEDIO")',
            f'=SUMIFS(Detalle_Codigos_Familia!$W$2:$W${det_last_row},Detalle_Codigos_Familia!$B$2:$B${det_last_row},B{rr},Detalle_Codigos_Familia!$W$2:$W${det_last_row},">0")',
            f'=SUMIFS(Detalle_Codigos_Familia!$W$2:$W${det_last_row},Detalle_Codigos_Familia!$B$2:$B${det_last_row},B{rr})'
        ]
        zfill = fill_zebra if off % 2 == 1 else fill_white
        for ci, v in enumerate(vals, start=2):
            c = ws_dash.cell(rr, ci, v)
            c.font = f_body_bold if ci == 2 else f_body
            c.fill, c.border = zfill, b_thin
            c.alignment = al_left if ci == 2 else al_right
            if ci in (3, 4, 7, 8, 9, 11):
                c.number_format = fmt_int
            elif ci > 2:
                c.number_format = fmt_usd0

    ws_dash.row_dimensions[17].height = 22
    ws_dash.cell(17, 2, "TOTAL CATALOGO").font = f_body_bold
    ws_dash.cell(17, 2).fill, ws_dash.cell(17, 2).border, ws_dash.cell(17, 2).alignment = fill_total, b_total, al_left
    for ci in range(3, 14):
        col_l = get_column_letter(ci)
        c = ws_dash.cell(17, ci, f"=SUM({col_l}14:{col_l}16)")
        c.font, c.fill, c.border, c.alignment = f_body_bold, fill_total, b_total, al_right
        c.number_format = fmt_int if ci in (3, 4, 7, 8, 9, 11) else fmt_usd0

    # Tabla 2: Desglose de Alertas de Reglas por Marca
    ws_dash.merge_cells("B19:M19")
    ws_dash["B19"] = "2. DESGLOSE DE REGLAS DE PRICING Y ALERTAS POR MARCA (DESDE Matriz_SuperFamilias)"
    ws_dash["B19"].font, ws_dash["B19"].fill = f_sec, fill_sec
    ws_dash.row_dimensions[19].height = 22

    t2_headers = [
        "Marca", "Espejo + Variantes", "Solo Espejo (RH/LH)", "Solo Variantes",
        "Espejo RH!=LH (BASE)", "Espejo RH!=LH (NA)", "NA < BASE (Violacion)",
        "Brecha NA > Max", "Alt (CH/X/ALT) > BASE", "CRITICO", "REVISAR", "OK"
    ]
    ws_dash.row_dimensions[20].height = 28
    for idx, h in enumerate(t2_headers, start=2):
        c = ws_dash.cell(20, idx, h)
        c.font, c.fill, c.alignment, c.border = f_hdr, fill_slate, al_hdr, b_thin

    mr = f"Matriz_SuperFamilias!$B$2:$B${mat_last_row}"
    for off, m in enumerate(marcas_list):
        rr = 21 + off
        ws_dash.row_dimensions[rr].height = 21
        vals = [
            m,
            f'=COUNTIFS({mr},B{rr},Matriz_SuperFamilias!$D$2:$D${mat_last_row},"ESPEJO + VARIANTES")',
            f'=COUNTIFS({mr},B{rr},Matriz_SuperFamilias!$D$2:$D${mat_last_row},"SOLO ESPEJO (RH/LH)")',
            f'=COUNTIFS({mr},B{rr},Matriz_SuperFamilias!$D$2:$D${mat_last_row},"SOLO VARIANTES")',
            f'=COUNTIFS({mr},B{rr},Matriz_SuperFamilias!$Q$2:$Q${mat_last_row},"DESIGUAL")',
            f'=COUNTIFS({mr},B{rr},Matriz_SuperFamilias!$W$2:$W${mat_last_row},"DESIGUAL")',
            f'=COUNTIFS({mr},B{rr},Matriz_SuperFamilias!$X$2:$X${mat_last_row},"NA < BASE")',
            f'=COUNTIFS({mr},B{rr},Matriz_SuperFamilias!$X$2:$X${mat_last_row},"BRECHA > MAX")',
            f'=COUNTIFS({mr},B{rr},Matriz_SuperFamilias!$AC$2:$AC${mat_last_row},"ALT > BASE")',
            f'=COUNTIFS({mr},B{rr},Matriz_SuperFamilias!$AF$2:$AF${mat_last_row},"CRITICO")',
            f'=COUNTIFS({mr},B{rr},Matriz_SuperFamilias!$AF$2:$AF${mat_last_row},"REVISAR")',
            f'=COUNTIFS({mr},B{rr},Matriz_SuperFamilias!$AF$2:$AF${mat_last_row},"OK")',
        ]
        zfill = fill_zebra if off % 2 == 1 else fill_white
        for ci, v in enumerate(vals, start=2):
            c = ws_dash.cell(rr, ci, v)
            c.font = f_body_bold if ci == 2 else f_body
            c.fill, c.border = zfill, b_thin
            c.alignment = al_left if ci == 2 else al_right
            if ci > 2:
                c.number_format = fmt_int

    ws_dash.row_dimensions[24].height = 22
    ws_dash.cell(24, 2, "TOTAL FAMILIAS").font = f_body_bold
    ws_dash.cell(24, 2).fill, ws_dash.cell(24, 2).border, ws_dash.cell(24, 2).alignment = fill_total, b_total, al_left
    for ci in range(3, 14):
        col_l = get_column_letter(ci)
        c = ws_dash.cell(24, ci, f"=SUM({col_l}21:{col_l}23)")
        c.font, c.fill, c.border, c.alignment, c.number_format = f_body_bold, fill_total, b_total, al_right, fmt_int

    # Graficos nativos en Dashboard_Resumen
    cats = Reference(ws_dash, min_col=2, min_row=21, max_row=23)

    chart1 = BarChart()
    chart1.type = "col"
    chart1.grouping = "clustered"
    chart1.style = 10
    chart1.title = "Alertas de Reglas de Pricing por Marca"
    chart1.y_axis.title = "Familias"
    chart1.x_axis.title = "Marca"
    for col_idx, color_hex in [(6, "B91C1C"), (8, "EA580C"), (9, "D97706"), (10, "475569")]:
        data_ref = Reference(ws_dash, min_col=col_idx, min_row=20, max_row=23)
        chart1.add_data(data_ref, titles_from_data=True)
        chart1.series[-1].graphicalProperties.solidFill = color_hex
    chart1.set_categories(cats)
    chart1.width = 18.5
    chart1.height = 9.5
    ws_dash.add_chart(chart1, "B26")

    chart2 = BarChart()
    chart2.type = "col"
    chart2.grouping = "clustered"
    chart2.style = 10
    chart2.title = "Estado de Prioridad de Familias por Marca"
    chart2.y_axis.title = "Familias"
    chart2.x_axis.title = "Marca"
    for col_idx, color_hex in [(11, "DC2626"), (12, "F59E0B"), (13, "16A34A")]:
        data_ref = Reference(ws_dash, min_col=col_idx, min_row=20, max_row=23)
        chart2.add_data(data_ref, titles_from_data=True)
        chart2.series[-1].graphicalProperties.solidFill = color_hex
    chart2.set_categories(cats)
    chart2.width = 16.5
    chart2.height = 9.5
    ws_dash.add_chart(chart2, "I26")

    ws_dash.merge_cells("B45:M45")
    ws_dash["B45"] = (
        "GUIA DE USO: 1) Ajuste parametros en C5:C9 (celdas azules). "
        "2) Filtre CRITICO en Matriz_SuperFamilias para revisar 1 fila por familia. "
        "3) En Detalle_Codigos_Familia ingrese su precio final en PV_Final_Analista para recalcular margen e impacto en stock."
    )
    ws_dash["B45"].font = Font(name=font_name, size=9, italic=True, color="334155")
    ws_dash["B45"].fill, ws_dash["B45"].alignment = fill_card, al_left
    ws_dash.row_dimensions[45].height = 22

    set_col_widths(ws_dash, {
        "A": 3, "B": 34, "C": 14, "D": 22, "E": 3,
        "F": 15, "G": 15, "H": 16, "I": 16, "J": 16, "K": 15, "L": 15, "M": 15
    })

    wb.save(OUT_FILE)
    print(f"Archivo generado: {OUT_FILE} en {time.time() - t0:.2f}s")
    print(f"Pestanas: {wb.sheetnames}")
    print(f"Familias: {len(mat)} | Detalle SKUs: {len(det_df)} | Anomalias: {len(anom_df)} | Hoja1 intacta: {hoja1_last_row - 1} filas")


if __name__ == "__main__":
    main()