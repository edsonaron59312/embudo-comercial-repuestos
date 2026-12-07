import py_compile

# 1. Corregir sesgo de lcs_code_ratio en enmascarado y habilitar match quimico de igual volumen
p_eng = "app_embudo/domains/equivalencias_ml/engine.py"
txt = open(p_eng, encoding="utf-8").read()

old_mask = """    if mask_code:
        root_eq = 0.0
        part_sig = 0.0
        lcs_r = 0.0
        cos_char_eff = min(cos_char, 0.25)"""

new_mask = """    if mask_code:
        root_eq = 0.0
        part_sig = 0.0
        lcs_r = min(_lcs_ratio_rapido(p1["sku_root"], p2["sku_root"]), 0.22)
        cos_char_eff = min(cos_char, 0.15)"""
assert old_mask in txt, "No se encontro bloque mask_code"
txt = txt.replace(old_mask, new_mask, 1)

old_rule = """                umbral_prob = 0.78 if mismo_fluido_envase else 0.84
                if mismo_comp and sin_conflicto_parte and prob_ml >= umbral_prob and cw >= 0.74 and cs >= 0.78:
                    aceptar = True"""

new_rule = """                umbral_prob = 0.78 if mismo_fluido_envase else 0.84
                if mismo_comp and sin_conflicto_parte and (
                    (prob_ml >= umbral_prob and cw >= 0.74 and cs >= 0.78)
                    or (mismo_fluido_envase and cw >= 0.82 and cs >= 0.75)
                ):
                    aceptar = True"""
assert old_rule in txt, "No se encontro bloque umbral_prob"
txt = txt.replace(old_rule, new_rule, 1)

open(p_eng, "w", encoding="utf-8").write(txt)
py_compile.compile(p_eng, doraise=True)

# 2. Alinear controles del buscador en 1 sola fila horizontal sin depender de clases purgadas
p_html = "app_embudo/templates/views/_equivalencias_ml.html"
h_txt = open(p_html, encoding="utf-8").read()
old_bar = '<div class="flex flex-col lg:flex-row items-stretch lg:items-center gap-2.5 w-full">'
new_bar = '<div class="flex flex-wrap items-center gap-2.5 w-full">'
h_txt = h_txt.replace(old_bar, new_bar, 1)
h_txt = h_txt.replace(
    'class="flex-1 w-full min-w-[280px] border border-slate-300 text-xs rounded-lg px-3.5 py-2.5 bg-white font-medium"',
    'style="flex: 1 1 340px;" class="border border-slate-300 text-xs rounded-lg px-3.5 py-2 bg-white font-medium"',
    1,
)
open(p_html, "w", encoding="utf-8").write(h_txt)
print("[OK] Barra horizontal y motor v2.2 actualizados")

from app_embudo.domains.equivalencias_ml.engine import (
    buscar_equivalencias_hibrido,
    entrenar_y_construir_indice_equivalencias,
)

res = entrenar_y_construir_indice_equivalencias(forzar_erp=False)
print(f"ROC-AUC: {res['roc_auc']} | PR-AUC: {res['pr_auc']} | Familias: {res['total_grupos']:,}")
for q_code in ("URBAL20", "URCIL208", "PRDEFGLN"):
    r_q = buscar_equivalencias_hibrido(q_code, top_k=3)
    it = r_q["resultados"][0]
    herm = ", ".join(f"{h['sku']} [{h['presentacion']} | Disp:{h['stock_disp']}]" for h in it["hermanos"]) or "Sin hermanos"
    print(f"  {it['sku']:<12} ({it['presentacion']}) [{r_q['ms']} ms] -> {herm}")
