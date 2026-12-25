# Формулы и их источники

Каждая формула в коде привязана к источнику в docstring функции или класса. Здесь — сводная карта: какой модуль что считает и откуда взята методика. Подробности и допущения — в docstring'ах соответствующих файлов; замеры и сверки — в `.kimi/reference/` (не в git).

## Геометрия

| Расчёт | Модуль | Источник |
|---|---|---|
| Угол места, азимут, дальность (ECEF → ENU, эллипсоид WGS84) | `app/calculations/geometry.py` | WGS84; сверено с независимым расчётом через PROJ/pyproj (точность ≤ 1e-6) |

## Распространение (ITU-R, через библиотеку `itur`)

| Расчёт | Модуль | Источник |
|---|---|---|
| Затухание в газах | `app/domain/propagation.py` | ITU-R P.676 |
| Дождевое затухание | `app/domain/propagation.py` | ITU-R P.618 (карты P.837, коэффициенты P.838, высота дождя P.839) |
| Облака | `app/domain/propagation.py` | ITU-R P.840 |
| Сцинтилляции | `app/domain/propagation.py` | ITU-R P.618 |
| Суммарное атмосферное затухание | `app/domain/propagation.py` | ITU-R P.618 §2.5: `A_T = A_G + √((A_R + A_C)² + A_S²)` |
| Высота станции над уровнем моря | `app/domain/propagation.py` | карта ITU-R P.1511 |
| Средняя излучающая температура дождя | `app/domain/propagation.py`, `app/schemas/budget.py` | приземная температура ITU-R P.1510; калибровка 131.2 + 0.536·T по отчётам SatMaster Pro |
| Кросс-поляризация в дожде (XPD) | `app/domain/propagation.py` | ITU-R P.618 (4–55 ГГц, углы места до 60°) |
| Худший месяц | `app/domain/carrier_budget.py` | ITU-R P.841 |
| Шум неба в дождь | `app/domain/carrier_budget.py` | `T_a = T_clear/L + T_mr·(1 − 1/L)` |

Область применимости: доступность 95–99.999 % (простой участка 0.001–5 %).

## Антенны

| Расчёт | Модуль | Источник |
|---|---|---|
| Усиление параболы | `app/calculations/antenna.py` | `20·log D + 20·log f + 10·log η + 20.4066` (20·log(π·10⁹/c)) |
| Диаграмма направленности, огибающая | `app/calculations/antenna_patterns.py` | ITU-R S.580-6 (по умолчанию), S.465-6; формулы из PDF рекомендаций (`.kimi/reference/itu_antenna_patterns.md`) |
| Кросс-поляризационная диаграмма | `app/calculations/antenna_patterns.py` | ITU-R S.731-1 |
| Главный лепесток | `app/calculations/antenna_patterns.py` | ITU-R S.1428-1 |
| Потери наведения | `app/calculations/pointing.py` | `12·(θ/θ₃dB)²`, до 0.7·θ₃dB |
| Потери поляризации, XPI | `app/calculations/polarization.py` | `−20·log cos θ` |
| Шумовая температура антенны | `app/calculations/antenna_reference.py` | небо по ITU-R P.676 + земля/перелив 90·(1 − η) (модель AUTO SatMaster Pro) |

## Трасса и шум

| Расчёт | Модуль | Источник |
|---|---|---|
| FSPL | `app/calculations/fspl.py` | `92.4478 + 20·log f + 20·log d` |
| C/N участка, суммарный C/N | `app/calculations/cn.py` | `C/N = EIRP − L + G/T + 228.6 − 10·log B`; сквозной `(C/N)⁻¹ = Σ (C/N)ᵢ⁻¹` |
| Шумовая температура приёмника (Фрисс) | `app/calculations/noise.py` | `T = 290·(10^(NF/10) − 1)` |

## Модуляция и кодирование

| Расчёт | Модуль | Источник |
|---|---|---|
| Таблица DVB-S2 (28 ModCod) | `app/calculations/dvbs2.py` | ETSI EN 302 307-1 V1.4.1, Table 13 (нормальный кадр, PER=1e-7); сверка — `.kimi/reference/modcod_verification.md` |
| Таблица DVB-S2X (39 ModCod) | `app/calculations/dvbs2x.py` | ETSI EN 302 307-2 V1.4.1, Table 20a |
| Eb/N0 из Es/N0 | `app/calculations/modulation.py` | `Eb/N0 = Es/N0 − 10·log η` (EN 302 307-1, примечание к Table 13) |
| КПД кадра (PLHEADER, пилоты) | `app/calculations/modulation.py` | EN 302 307-1: PLHEADER 90 симв., пилоты 36 симв. / 16 слотов |

## Усилители и транспондер

| Расчёт | Модуль | Источник |
|---|---|---|
| IBO по ModCod (одна несущая) | `app/calculations/single_carrier.py` | замеры EBU Technical Review 2007 (TWTA/LTWTA) |
| Кривая IBO ↔ OBO | `app/calculations/transmitter.py`, `app/calculations/single_carrier.py` | одна несущая — EBU 2007; несколько — satsig.net (TWTA), точка SatMaster (LTWTA) |
| C/IM транспондера | `app/calculations/transponder.py` | закон по типу усилителя, числу несущих и диапазону (калиброван на 84 отчётах SatMaster Pro, `.kimi/reference/satmaster_report_analysis.md`) |
| Рабочая точка транспондера | `app/application/calculate_carrier_budget.py` | `.kimi/reference/transponder_operating_point.md` |

## Помехи

| Расчёт | Модуль | Источник |
|---|---|---|
| Помеха с полосой и смещением | `app/calculations/interference.py` | в полосу несущей попадает перекрывающаяся часть (плоская спектральная плотность) |
| Соседние спутники (downlink) | `app/domain/adjacent_satellite.py` | угол на WGS84 → G(θ) по диаграмме → C/I с разницей FSPL и полос |
| Повторное использование частот | `app/domain/carrier_budget.py` | `1/XPD = 1/XPD_station + 1/XPD_satellite + 1/XPD_rain` |

## Эталонная проверка

- Примеры ITU-R P.618-13 — `tests/validation/`.
- ETSI TR 102 376-1 (рис. 33), Newtec Ka (DVB A171-2) — `tests/validation/`, разбор в `.kimi/reference/operator_budget_validation.md`.
- Бюджеты оператора SES (FCC SAT-RPL-20100120-00014) — `tests/validation/test_ses_typical_link_budgets.py`, наибольшее отклонение 0.06 дБ.
- Отчёты SatMaster Pro — `POST /api/v1/satmaster/compare`, разбор в `.kimi/reference/satmaster_report_analysis.md`.
