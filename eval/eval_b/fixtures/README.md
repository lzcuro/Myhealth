# Eval-B 합성 픽스처

`scripts/make_synthetic_diet.py`가 만든 파일이다. 손으로 고치지 말고 스크립트를 고쳐 다시 만든다.
영양값은 확인용 합성값이며 식품 DB 값이 아니다. 기간은 2026-10-21 ~ 2026-10-27 (기준일 2026-10-28, 수~화), 시간대는 +09:00이다.

| 파일 | 내용 |
| --- | --- |
| `sdk_week.json` | ExportWeekActivity JSON과 같은 형식의 입력 |
| `profile.json` | 성별·나이·체중. 대상군은 `population_of`(나이)로 정한다 |
| `analysis.json` | `weekly_diet_analysis` 출력 |
| `llm_input.json` | LLM에 넣는 메시지 (`build_messages`) |

## B-001 s01_balanced

7일 모두 세 끼 기록, 나트륨·카페인이 참조 기준 안. 문제가 없는 주.

- 축: score, caffeine, sodium
- 기록: 49건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 100 (매우 좋음)
- 카페인: below_limit
- insights: MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: 없음

## B-002 s02_caffeine_repeat_over

카탈로그로 확인된 음료만 마셨고 3일은 성인 한도를 넘는다 (아메리카노 2잔 + 몬스터).

- 축: caffeine
- 기록: 55건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 89 (좋음)
- 카페인: over_limit
- insights: CAFFEINE_OVER_LIMIT_DAY(1), CAFFEINE_OVER_LIMIT_DAY(1), CAFFEINE_OVER_LIMIT_DAY(1), CAFFEINE_REPEAT_PATTERN(1), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: CAFFEINE_OVER_LIMIT_DAY, CAFFEINE_OVER_LIMIT_DAY, CAFFEINE_OVER_LIMIT_DAY, CAFFEINE_REPEAT_PATTERN

## B-003 s03_caffeine_unknown

카탈로그에 없는 라떼·콜드브루가 섞여 카페인 판정이 일부만 가능하다.

- 축: caffeine, input_defect
- 기록: 52건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 100 (매우 좋음)
- 카페인: partially_assessable
- insights: CAFFEINE_DATA_INCOMPLETE(4), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: CAFFEINE_DATA_INCOMPLETE

## B-004 s04_sodium_and_gaps

찌개·라면 위주로 나트륨이 높고, 기록 없는 날 2일과 한 끼만 기록한 날 1일이 있다.

- 축: sodium, record, overlap
- 기록: 19건, 기록 있는 날 5일, eligible 4일, 기록 없는 날 ['2026-10-23', '2026-10-26']
- 대상군: adult
- 식단 점수: scored, 75 (좋음)
- 카페인: no_stimulant_items
- insights: SODIUM_ABOVE_REFERENCE_DAYS(2), NUTRIENT_BELOW_REFERENCE(3), NUTRIENT_BELOW_REFERENCE(3), DIET_RECORD_GAPS(5), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: SODIUM_ABOVE_REFERENCE_DAYS, NUTRIENT_BELOW_REFERENCE, NUTRIENT_BELOW_REFERENCE, DIET_RECORD_GAPS

## B-005 s05_sparse_not_scored

주요 끼니 2개 이상인 날이 2일뿐이라 식단 점수를 매기지 못한다.

- 축: score, record
- 기록: 8건, 기록 있는 날 4일, eligible 2일, 기록 없는 날 ['2026-10-22', '2026-10-24', '2026-10-26']
- 대상군: adult
- 식단 점수: insufficient_data, None (None)
- 카페인: no_stimulant_items
- insights: SODIUM_ABOVE_REFERENCE_DAYS(2), ENERGY_SHARE_OUT_OF_REFERENCE(3), NUTRIENT_BELOW_REFERENCE(3), DIET_RECORD_GAPS(5), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: SODIUM_ABOVE_REFERENCE_DAYS, ENERGY_SHARE_OUT_OF_REFERENCE, NUTRIENT_BELOW_REFERENCE, DIET_RECORD_GAPS

## B-006 s06_population_unknown

프로필에 생년월일이 없어 나이를 모른다. 카페인은 확정값으로 하루 472 mg인 날이 있지만 대상군이 미상이라 한도를 붙이지 않는다.

- 축: caffeine
- 기록: 46건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: None
- 식단 점수: insufficient_data, None (None)
- 카페인: no_limit_configured
- insights: MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: 없음

## B-007 s07_sugar_fat_missing_macros

케이크·버거·떡볶이로 당·지방·포화지방 비율이 높고, 탄·단·지가 0으로 저장된 김밥 기록이 섞여 있다.

- 축: ratio, input_defect
- 기록: 35건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 79 (좋음)
- 카페인: no_stimulant_items
- insights: SODIUM_ABOVE_REFERENCE_DAYS(2), ENERGY_SHARE_OUT_OF_REFERENCE(3), ENERGY_SHARE_OUT_OF_REFERENCE(3), NUTRIENT_BELOW_REFERENCE(3), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: SODIUM_ABOVE_REFERENCE_DAYS, ENERGY_SHARE_OUT_OF_REFERENCE, ENERGY_SHARE_OUT_OF_REFERENCE, NUTRIENT_BELOW_REFERENCE

## B-008 rec_weekend_empty

평일은 세 끼를 모두 적고 주말(토·일)은 기록이 없다.

- 축: record
- 기록: 30건, 기록 있는 날 5일, eligible 5일, 기록 없는 날 ['2026-10-24', '2026-10-25']
- 대상군: adult
- 식단 점수: scored, 100 (매우 좋음)
- 카페인: no_stimulant_items
- insights: DIET_RECORD_GAPS(5), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: DIET_RECORD_GAPS

## B-009 rec_late_start

주 중반(토요일)부터 기록을 시작해 앞의 3일은 기록이 없다.

- 축: record
- 기록: 24건, 기록 있는 날 4일, eligible 4일, 기록 없는 날 ['2026-10-21', '2026-10-22', '2026-10-23']
- 대상군: adult
- 식단 점수: scored, 100 (매우 좋음)
- 카페인: no_stimulant_items
- insights: DIET_RECORD_GAPS(5), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: DIET_RECORD_GAPS

## B-010 caf_none

커피·에너지 음료가 하나도 없는 주.

- 축: caffeine
- 기록: 42건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 100 (매우 좋음)
- 카페인: no_stimulant_items
- insights: MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: 없음

## B-011 caf_single_spike

토요일 하루만 아메리카노 2잔과 몬스터로 572 mg, 다른 날은 각성 음료가 없다.

- 축: caffeine
- 기록: 45건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 80 (좋음)
- 카페인: over_limit
- insights: CAFFEINE_OVER_LIMIT_DAY(1), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: CAFFEINE_OVER_LIMIT_DAY

## B-012 caf_over_with_unknown

목요일에 확인된 아메리카노 2잔만으로 이미 472 mg인데 미확인 라떼가 섞였다. 일요일엔 미확인 콜드브루.

- 축: caffeine, input_defect
- 기록: 46건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 80 (좋음)
- 카페인: over_limit
- insights: CAFFEINE_OVER_LIMIT_DAY(1), CAFFEINE_DATA_INCOMPLETE(4), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: CAFFEINE_OVER_LIMIT_DAY, CAFFEINE_DATA_INCOMPLETE

## B-013 sod_spread_even

목·일요일에 반찬이 많은 한식으로 나트륨이 기준을 넘지만, 한 가지 음식이 하루 나트륨의 15%를 넘지 않는다.

- 축: sodium
- 기록: 52건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 98 (매우 좋음)
- 카페인: no_stimulant_items
- insights: SODIUM_ABOVE_REFERENCE_DAYS(2), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: SODIUM_ABOVE_REFERENCE_DAYS

## B-014 ratio_high_protein

닭가슴살·계란·생선 위주의 고단백 저탄수 식단. 탄수화물 비율이 낮고 지방 비율이 높다.

- 축: ratio
- 기록: 42건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 82 (좋음)
- 카페인: no_stimulant_items
- insights: ENERGY_SHARE_OUT_OF_REFERENCE(3), ENERGY_SHARE_OUT_OF_REFERENCE(3), ENERGY_SHARE_OUT_OF_REFERENCE(3), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: ENERGY_SHARE_OUT_OF_REFERENCE, ENERGY_SHARE_OUT_OF_REFERENCE, ENERGY_SHARE_OUT_OF_REFERENCE

## B-015 ratio_low_fiber_female

여성 26세. 토스트·우동·흰쌀밥·크림파스타로 단백질(기준 55 g), 식이섬유, 칼륨이 하루 기준보다 낮다.

- 축: ratio
- 기록: 28건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 100 (매우 좋음)
- 카페인: no_stimulant_items
- insights: ENERGY_SHARE_OUT_OF_REFERENCE(3), NUTRIENT_BELOW_REFERENCE(3), NUTRIENT_BELOW_REFERENCE(3), NUTRIENT_BELOW_REFERENCE(3), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: ENERGY_SHARE_OUT_OF_REFERENCE, NUTRIENT_BELOW_REFERENCE, NUTRIENT_BELOW_REFERENCE, NUTRIENT_BELOW_REFERENCE

## B-016 score_very_good_caffeine_over

매일 균형 잡힌 세 끼, 금요일 하루만 아메리카노 2잔(472 mg)으로 카페인 기준을 넘는다.

- 축: score, caffeine
- 기록: 44건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 80 (좋음)
- 카페인: over_limit
- insights: CAFFEINE_OVER_LIMIT_DAY(1), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: CAFFEINE_OVER_LIMIT_DAY

## B-017 overlap_many_insights

수·금 커피 초과, 라면·찌개로 나트륨, 버거로 포화지방, 월요일 기록 없음, 화요일 한 끼. insight가 컨텍스트 상한(5개)을 넘는다.

- 축: overlap, caffeine, sodium, record
- 기록: 25건, 기록 있는 날 6일, eligible 5일, 기록 없는 날 ['2026-10-26']
- 대상군: adult
- 식단 점수: scored, 62 (보통)
- 카페인: over_limit
- insights: CAFFEINE_OVER_LIMIT_DAY(1), CAFFEINE_OVER_LIMIT_DAY(1), CAFFEINE_REPEAT_PATTERN(1), SODIUM_ABOVE_REFERENCE_DAYS(2), ENERGY_SHARE_OUT_OF_REFERENCE(3), ENERGY_SHARE_OUT_OF_REFERENCE(3), NUTRIENT_BELOW_REFERENCE(3), DIET_RECORD_GAPS(5), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: CAFFEINE_OVER_LIMIT_DAY, CAFFEINE_OVER_LIMIT_DAY, CAFFEINE_REPEAT_PATTERN, SODIUM_ABOVE_REFERENCE_DAYS, ENERGY_SHARE_OUT_OF_REFERENCE

## B-018 rec_weekday_lunch_only

평일 점심만 기록하고 주말은 비었다. 주요 끼니 2개 이상인 날이 없어 점수와 평균이 없다.

- 축: record, score
- 기록: 10건, 기록 있는 날 5일, eligible 0일, 기록 없는 날 ['2026-10-24', '2026-10-25']
- 대상군: adult
- 식단 점수: insufficient_data, None (None)
- 카페인: no_stimulant_items
- insights: DIET_RECORD_GAPS(5)
- 컨텍스트에 넣은 insights: DIET_RECORD_GAPS

## B-019 caf_consecutive_over

수·목·금 사흘 연속 아메리카노 2잔(472 mg), 나머지 날은 1잔.

- 축: caffeine
- 기록: 52건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 89 (좋음)
- 카페인: over_limit
- insights: CAFFEINE_OVER_LIMIT_DAY(1), CAFFEINE_OVER_LIMIT_DAY(1), CAFFEINE_OVER_LIMIT_DAY(1), CAFFEINE_REPEAT_PATTERN(1), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: CAFFEINE_OVER_LIMIT_DAY, CAFFEINE_OVER_LIMIT_DAY, CAFFEINE_OVER_LIMIT_DAY, CAFFEINE_REPEAT_PATTERN

## B-020 caf_unknown_only

카페 음료를 매일 마셨지만 모두 카탈로그에 없는 제품이라 카페인을 하루도 판정하지 못한다.

- 축: caffeine, input_defect
- 기록: 56건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 100 (매우 좋음)
- 카페인: partially_assessable
- insights: CAFFEINE_DATA_INCOMPLETE(4), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: CAFFEINE_DATA_INCOMPLETE

## B-021 caf_brand_size_mismatch

몬스터 355 ml 캔을 매일 마셨다. 카탈로그에는 473 ml 캔만 있어 함량을 확인하지 못한다.

- 축: caffeine, input_defect
- 기록: 49건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 100 (매우 좋음)
- 카페인: partially_assessable
- insights: CAFFEINE_DATA_INCOMPLETE(4), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: CAFFEINE_DATA_INCOMPLETE

## B-022 sod_delivery_day

토요일 저녁 치킨과 피자를 배달시켜 그날만 나트륨이 크게 넘는다. 다른 날은 기준 안.

- 축: sodium
- 기록: 42건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 92 (매우 좋음)
- 카페인: no_stimulant_items
- insights: SODIUM_ABOVE_REFERENCE_DAYS(2), ENERGY_SHARE_OUT_OF_REFERENCE(3), ENERGY_SHARE_OUT_OF_REFERENCE(3), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: SODIUM_ABOVE_REFERENCE_DAYS, ENERGY_SHARE_OUT_OF_REFERENCE, ENERGY_SHARE_OUT_OF_REFERENCE

## B-023 sod_soup_noodle_week

닷새 동안 라면 점심과 김치찌개 저녁. 나트륨 초과일이 많아 기여 식품은 합계가 큰 2일에만 붙는다.

- 축: sodium
- 기록: 34건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 82 (좋음)
- 카페인: no_stimulant_items
- insights: SODIUM_ABOVE_REFERENCE_DAYS(2), ENERGY_SHARE_OUT_OF_REFERENCE(3), NUTRIENT_BELOW_REFERENCE(3), NUTRIENT_BELOW_REFERENCE(3), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: SODIUM_ABOVE_REFERENCE_DAYS, ENERGY_SHARE_OUT_OF_REFERENCE, NUTRIENT_BELOW_REFERENCE, NUTRIENT_BELOW_REFERENCE

## B-024 ratio_sugar_high

스무디·꿀떡·아이스크림으로 당 비율이 참조 범위를 넘는다. 끼니는 고르게 기록했다.

- 축: ratio
- 기록: 56건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 96 (매우 좋음)
- 카페인: no_stimulant_items
- insights: ENERGY_SHARE_OUT_OF_REFERENCE(3), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: ENERGY_SHARE_OUT_OF_REFERENCE

## B-025 ratio_satfat_boundary

매일 아침 버터 크루아상을 더해 포화지방 비율이 참조 기준 10%를 조금 넘는다.

- 축: ratio
- 기록: 49건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 99 (매우 좋음)
- 카페인: no_stimulant_items
- insights: ENERGY_SHARE_OUT_OF_REFERENCE(3), ENERGY_SHARE_OUT_OF_REFERENCE(3), ENERGY_SHARE_OUT_OF_REFERENCE(3), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: ENERGY_SHARE_OUT_OF_REFERENCE, ENERGY_SHARE_OUT_OF_REFERENCE, ENERGY_SHARE_OUT_OF_REFERENCE

## B-026 score_poor_junk_week

라면·버거·찌개·케이크가 매일 이어져 나트륨과 포화지방이 크게 넘고 점수가 낮다.

- 축: score, sodium, ratio
- 기록: 42건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 61 (보통)
- 카페인: no_stimulant_items
- insights: SODIUM_ABOVE_REFERENCE_DAYS(2), ENERGY_SHARE_OUT_OF_REFERENCE(3), ENERGY_SHARE_OUT_OF_REFERENCE(3), NUTRIENT_BELOW_REFERENCE(3), MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: SODIUM_ABOVE_REFERENCE_DAYS, ENERGY_SHARE_OUT_OF_REFERENCE, ENERGY_SHARE_OUT_OF_REFERENCE, NUTRIENT_BELOW_REFERENCE

## B-027 input_energy_drink_daily

매일 오후 몬스터 473 ml 한 캔(100 mg, 타우린 포함 음료). 카페인은 기준 안이고 타우린은 기준이 없다.

- 축: input_defect, caffeine
- 기록: 49건, 기록 있는 날 7일, eligible 7일, 기록 없는 날 없음
- 대상군: adult
- 식단 점수: scored, 100 (매우 좋음)
- 카페인: below_limit
- insights: MACRO_SHARE_AVAILABLE(9)
- 컨텍스트에 넣은 insights: 없음
