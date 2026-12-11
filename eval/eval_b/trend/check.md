# 3주 합성 시나리오 검사

`scripts/build_trend_scenarios.py`가 만든다. 기대 판정(`compositions.jsonl`)과 엔진 판정(`trend.json`) 비교.

| id | 이름 | 주 | 비교 가능 | highlights | 결과 |
| --- | --- | --- | --- | --- | --- |
| trend_001 | sodium_improve_noodle | sodium_noodle_week → sodium_one_slight | True | sodium_days_above, diet_score | OK |
| trend_002 | sodium_improve_3w | real_ramen_solo → sodium_noodle_week → sodium_all_under | True | diet_score, sodium_days_above | OK |
| trend_003 | sodium_worsen | sodium_all_under → sodium_company_dinners | True | sodium_days_above, diet_score | OK |
| trend_004 | sodium_worsen_3w | sodium_one_slight → sodium_company_dinners → real_soup_lunch | True | sodium_days_above, diet_score | OK |
| trend_005 | sodium_days_same_avg_down | sodium_company_dinners → sodium_spread_three | True | sodium_avg | OK |
| trend_006 | sodium_one_day_less | caffeine_energy_can_daily → sodium_company_dinners | True | sodium_avg | OK |
| trend_007 | sodium_ratio_short_week | sodium_company_dinners → record_trip_short | True | sodium_avg, diet_score, eligible_days | OK |
| trend_008 | sodium_ratio_worse | sodium_spread_three → record_stop_monday | True | sodium_days_above, eligible_days | OK |
| trend_009 | sodium_family_to_lunchbox | real_family_homecook → real_lunchbox_worker | True | diet_score, sodium_days_above | OK |
| trend_010 | sodium_rebound | sodium_all_under → real_gimbap_regular → sodium_delivery_one_day | True | sodium_days_above, diet_score | OK |
| trend_011 | caffeine_improve | caffeine_three_consecutive → caffeine_high_but_under | True | sodium_avg, diet_score | OK |
| trend_012 | caffeine_worsen | caffeine_just_under → caffeine_two_days_apart | True | caffeine_over_days, diet_score | OK |
| trend_013 | caffeine_no_items_now | real_dev_crunch → real_grad_no_coffee | True | sodium_avg, diet_score | OK |
| trend_014 | caffeine_3w_improve | score_very_poor → caffeine_three_consecutive → caffeine_just_over | True | caffeine_over_days, sodium_avg | OK |
| trend_015 | caffeine_same_one_day | caffeine_just_over → caffeine_starbucks_sizes | True | - | OK |
| trend_016 | caffeine_no_items_before | caffeine_none_barley_tea → caffeine_booster_megaricano | True | sodium_days_above, diet_score | OK |
| trend_017 | caffeine_exam_to_night_duty | real_exam_student → real_night_duty | True | caffeine_over_days, diet_score | OK |
| trend_018 | protein_into_reference | ratio_protein_only_low → quiet_cafeteria_home | True | diet_score, protein_g | OK |
| trend_019 | protein_drop_below | real_gym_beginner → real_budget_student | True | sodium_days_above, protein_g | OK |
| trend_020 | protein_below_but_up | ratio_three_below → real_ramen_solo | True | protein_g, carbohydrate_share, sodium_days_above, saturated_fat_share | OK |
| trend_021 | protein_maintained | real_bulking → quiet_bulk_homecook | True | sodium_days_above | OK |
| trend_022 | protein_below_flat | real_budget_student → ratio_three_below | True | sodium_days_above, potassium_mg, protein_g | OK |
| trend_023 | fiber_into_reference | ratio_fiber_only_low → sodium_ok_potassium_low | True | diet_score, sodium_avg | OK |
| trend_024 | fiber_potassium_below_up | ratio_three_below → ratio_low_fat | True | sodium_days_above, fiber_g, fat_share, carbohydrate_share | OK |
| trend_025 | fat_into_range | real_delivery_solo → real_lunchbox_worker | True | diet_score, sodium_days_above | OK |
| trend_026 | fat_out_of_range | quiet_salad_poke → real_meat_dinners | True | sodium_days_above, carbohydrate_share | OK |
| trend_027 | carb_cross_sides | combo_caffeine_sodium_lowcarb → ratio_high_carb | True | sodium_avg, diet_score, protein_g, carbohydrate_share | OK |
| trend_028 | sugar_into_range | real_dessert_lover → ratio_satfat_9_9 | True | sodium_days_above, diet_score | OK |
| trend_029 | sugar_out_of_range | quiet_weekend_brunch → ratio_sugar_only | True | sugar_share | OK |
| trend_030 | fat_above_flat | real_office_convenience → real_rookie_saturday_bbq | True | carbohydrate_share | OK |
| trend_031 | fat_above_down | real_meat_dinners → real_dev_crunch | True | carbohydrate_share, fat_share, caffeine_over_days, sodium_days_above | OK |
| trend_032 | mixed_3w_doc_example | combo_poor_caffeine_sodium → combo_real_like_extra_caffeine → ratio_protein_only_low | True | diet_score, sodium_days_above, protein_g, carbohydrate_share | OK |
| trend_033 | score_3w_decline | sodium_all_under → sodium_company_dinners → real_overtime_dev | True | caffeine_over_days, sodium_days_above | OK |
| trend_034 | score_3w_improve | score_very_poor → real_overtime_dev → real_office_mix_coffee | True | sodium_days_above, diet_score | OK |
| trend_035 | delivery_to_poke | real_delivery_solo → real_sales_dinners → real_poke_lunchbox | True | carbohydrate_share, fat_share | OK |
| trend_036 | lunchbox_to_crunch | real_lunchbox_worker → real_dev_crunch | True | caffeine_over_days, sodium_days_above | OK |
| trend_037 | lowcarb_to_ramen | real_low_carb_diet → real_ramen_solo | True | saturated_fat_share, carbohydrate_share, sodium_days_above, protein_g | OK |
| trend_038 | stable_quiet | quiet_cafeteria_home → real_lunchbox_worker | True | - | OK |
| trend_039 | stable_quiet_3w | quiet_convenience_careful → quiet_salad_poke → real_lunchbox_worker | True | sodium_avg | OK |
| trend_040 | caffeine_stable_ok_3w | caffeine_high_but_under → caffeine_just_under → caffeine_mega_menu | True | - | OK |
| trend_041 | sodium_high_stable | real_soup_lunch → real_banchan_homecook | True | sodium_avg, diet_score | OK |
| trend_042 | w0_low_records | sodium_noodle_week → record_eligible_three | False | eligible_days | OK |
| trend_043 | w0_weekend_only | real_gimbap_regular → record_weekend_only | False | eligible_days | OK |
| trend_044 | w0_breakfast_only | quiet_salad_poke → record_breakfast_only | False | eligible_days | OK |
| trend_045 | w1_low_records | sodium_noodle_week → real_batch_logger → sodium_one_slight | False | eligible_days | OK |
| trend_046 | w2_low_records | real_shift_worker → sodium_company_dinners → sodium_all_under | True | diet_score, sodium_days_above | OK |
| trend_047 | records_recover | record_every_other_day → quiet_cafeteria_home | True | sodium_days_above, eligible_days | OK |
| trend_048 | single_week | sodium_noodle_week | False | eligible_days | OK |
| trend_049 | satfat_edge_out | ratio_satfat_9_9 → ratio_satfat_10_0 | True | saturated_fat_share, fiber_g | OK |
| trend_050 | carb_edge_in | real_poke_lunchbox → ratio_carb_edge | True | carbohydrate_share, fat_share | OK |

50/50 일치
