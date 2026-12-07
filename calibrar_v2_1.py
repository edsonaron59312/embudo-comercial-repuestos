import py_compile

p_eng = "app_embudo/domains/equivalencias_ml/engine.py"
txt = open(p_eng, encoding="utf-8").read()

# 1. Mantener tope estricto 2.4x en fluidos/envases y ampliar a 6.5x en piezas OEM vs Alternativo CH
old_1 = 'max_ratio = 2.4 if (p1["pack_info"]["es_fluido"] or p2["pack_info"]["es_fluido"]) else 3.2'
new_1 = 'max_ratio = 2.4 if (p1["pack_info"]["es_fluido"] or p2["pack_info"]["es_fluido"]) else 6.5'
assert old_1 in txt, "No se encontro bloque 1"
txt = txt.replace(old_1, new_1, 1)

# 2. No penalizar distinto codigo de marca cuando ambos son el mismo fluido en igual presentacion
old_2 = """        if p1["part_root"] and p2["part_root"]:
            if p1["part_root"] == p2["part_root"] or p1["part_root"] in p2["roots"] or p2["part_root"] in p1["roots"]:
                part_sig = 1.0
            else:
                part_sig = -1.0
        else:
            part_sig = 0.0"""

new_2 = """        es_mismo_envase_fluido = (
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
            part_sig = 0.0"""
assert old_2 in txt, "No se encontro bloque 2"
txt = txt.replace(old_2, new_2, 1)

# 3. Balancear peso de hard negatives vetados para no comprimir las probabilidades de HistGradientBoosting
old_3 = """        elif es_veto:
            # Incluir todos los casos vetados por envase/volumen/costo/lado como hard negatives reales
            X_train_rows.append(feats)
            y_train_rows.append(0)
            w_train_rows.append(2.0)"""

new_3 = """        elif es_veto and rng.random() < 0.25:
            X_train_rows.append(feats)
            y_train_rows.append(0)
            w_train_rows.append(1.0)"""
assert old_3 in txt, "No se encontro bloque 3"
txt = txt.replace(old_3, new_3, 1)

# 4. Habilitar union IA para fluidos con igual volumen medido y alta similitud quimica
old_4 = """            else:
                mismo_comp = (p1["head_noun"] == p2["head_noun"])
                sin_conflicto_parte = not (
                    p1["part_root"] and p2["part_root"]
                    and p1["part_root"] != p2["part_root"]
                    and len(p1["part_root"]) >= 6 and len(p2["part_root"]) >= 6
                    and cw < 0.90
                )
                if mismo_comp and sin_conflicto_parte and prob_ml >= 0.86 and cw >= 0.74 and cs >= 0.78:
                    aceptar = True"""

new_4 = """            else:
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
                if mismo_comp and sin_conflicto_parte and prob_ml >= umbral_prob and cw >= 0.74 and cs >= 0.78:
                    aceptar = True"""
assert old_4 in txt, "No se encontro bloque 4"
txt = txt.replace(old_4, new_4, 1)

open(p_eng, "w", encoding="utf-8").write(txt)
py_compile.compile(p_eng, doraise=True)
print("[OK] Calibracion v2.1 compilada correctamente")

from app_embudo.domains.equivalencias_ml.engine import (
    buscar_equivalencias_hibrido,
    entrenar_y_construir_indice_equivalencias,
)

res = entrenar_y_construir_indice_equivalencias(forzar_erp=False)
print(f"ROC-AUC: {res['roc_auc']} | PR-AUC: {res['pr_auc']} | F1: {res['f1_score']}")
print(f"Familias Unificadas: {res['total_grupos']:,} ({res['skus_unificados']:,} SKUs) | Caja Rescatable: ${res['caja_rescatable_total_usd']:,.2f}")

print("\n--- VERIFICACION DE PAREJAS POR PRESENTACION EXACTA ---")
for q_code in ("URBAL20", "URCIL208", "PRDEFGLN"):
    r_q = buscar_equivalencias_hibrido(q_code, top_k=3)
    for item in r_q["resultados"][:1]:
        herm_str = ", ".join(f"{h['sku']} ({h['presentacion']} | Disp:{h['stock_disp']})" for h in item["hermanos"]) or "Sin hermanos"
        print(f"  {item['sku']:<12} [{item['presentacion']}] -> Equivalentes: {herm_str}")
