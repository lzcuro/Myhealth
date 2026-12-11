# 메뉴 추천 1위가 영양소와 열량이 맞지 않는 레시피였음

날짜: 2026-12-08
상태: 해결 (엔진에서 거름, 에뮬레이터 확인)

## 증상

- 에뮬레이터에서 메뉴 추천(아침)을 처음 돌렸더니 1위가 "두부달걀덮밥 669.4kcal · 탄수화물 19.35g · 단백질 3.91g · 지방 6.2g · 나트륨 311.6mg"이었다.
- 열량은 한 끼 참조 열량(약 636kcal)에 가까워 열량 점수가 높았지만, 탄수화물·단백질·지방으로 환산하면 약 149kcal(4×19.35 + 4×3.91 + 9×6.2)라 값끼리 맞지 않는다.

## 환경

- 식약처 식품안전나라 Open API `COOKRCP01`(조리식품의 레시피 DB), 공개 시험 키 `sample`
- user flavor, 에뮬레이터(Medium_Phone API 36), 예시 기록

## 원인

- DB 행 안에서 `INFO_ENG`(열량)와 `INFO_CAR`·`INFO_PRO`·`INFO_FAT`가 서로 맞지 않는 행이 있다(입력 단위나 기준량이 다른 것으로 보인다).
- 엔진 `rank_menus`는 열량에 가중치 40을 줘서, 열량만 맞으면 다른 값이 어긋나도 위로 올라왔다.

## 재현

```sh
curl "http://openapi.foodsafetykorea.go.kr/api/sample/COOKRCP01/json/1/5/RCP_NM=달걀"
# 두부달걀덮밥: INFO_ENG 669.4, INFO_CAR 19.35, INFO_PRO 3.91, INFO_FAT 6.2
```

## 해결

- `src/baymax/skills/menu/recommend.py` `rank_menus`: 열량과 4·4·9 환산이 `energy_consistency_tolerance`(0.4, `config/menu_recommend.yaml`) 넘게 어긋나면 후보에서 버리고 `dropped.inconsistent`로 센다. 세 영양소 중 하나라도 없으면 검사하지 않는다.
- 테스트: `test_rank_drops_rows_whose_energy_disagrees_with_macros`(실제 DB 값 그대로). 같은 이유로 기존 테스트의 가짜 후보 값도 4·4·9에 맞게 고쳤다.

## 확인

- 다시 실행: 1위가 "삼색샌드위치 356.4kcal(환산 360kcal)"로 바뀌었고 두부달걀덮밥은 빠졌다. 14개 후보 중 3개를 골랐다.

## 남은 위험

- 허용 폭 0.4는 제품 규칙이다. 식이섬유·당알코올이 많은 메뉴는 환산이 실제보다 높게 나와 정상 행이 빠질 수 있다. 버려지는 비율을 실기기 검색에서 다시 본다.
