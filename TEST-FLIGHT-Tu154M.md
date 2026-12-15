# Tu154M · журнал испытаний DEV-01, LIVE-01, ВСУ и двигателей

## DOOR-01 · 15.12.2026 13:01 MSK · двусторонний барьер двери кабины пилотов (`D30KU_COCKPIT_DOOR`) · VERIFIED ON DISK, NOT TESTED IN SIM

- **Продвижение после одобрения пользователем:** стратегия A (Dual-Path Bulkhead Crossfade, `door01_build.py` `51aa0f62…`) перенесена в активный `Wwise03-R1B-Long2x` и DEV `PackageSources/Audio` (`DEV source All`). `TU154M_2024_ext.xml` (`af3caacd…`), `Packages/` и все 76 WAV в `Originals/SFX` не тронуты.
- **Архив отката SPACE-02:** `Long2x-Rollback/Wwise03-R1B-Long2x-SPACE02` (`sound.xml` `6ba99512…`, PCK `a9ea2bfc…`). Откат: `python -B wwise_current.py SPACE02` (также доступны `ACCEL02`, `GPUV4`).
- **Хеши активного проекта и DEV source (`DEV source All`):**
  - `sound.xml`: `421d8fad1f6238e79a0a9ea12b4639d8b57c94b26ac69886a982e737de5875d7` (821254 Б; ровно +16 `<WwiseRTPC LocalVar="T154_anim_cockpit_door" RTPCName="D30KU_COCKPIT_DOOR" />` на внутренних событиях)
  - `D30KU_Tu154M.PC.PCK`: `58ec28ebc16eddc981a71a0d1537d3df56206ca2f035175f2bc2e6bd00b83db2` (13421710 Б; **76/200 медиа**, 19 Events [`16` внутри `MaxAttenuation="45"`, `3` наружных GPU `100`], 18 GameParameters; пересборка на месте и `wwise_current.py rebuild-test` совпали побайтно)
  - `GeneratedSoundBanks/Windows/D30KU_Tu154M.xml`: `0ead059e2fcec1f0b1dc41d02c0bab4eb51f0528ee8e56f76a28c341abe8d80b` (25988 Б)
  - `Attenuations/D30KU_Tu154M.wwu`: `9e25fb02…` (10 ShareSet 45 м), `Game Parameters/D30KU_Tu154M.wwu`: `2e03a474…` (`D30KU_COCKPIT_DOOR` `RTPCRamping=2` `0.18/0.18 с`), `Actor-Mixer`: `0ce28f51…` (Virtual Voice `BelowThresholdBehavior=2` / `Play from elapsed time`).
- **Офлайн-демо (`door01_demo.py` `53de16bf…`, 48 кГц стерео PCM16, −22 LUFS, без клиппинга):**
  - [DOOR-01-cockpit-FE.wav](EngineAcousticV2/DOOR-01-cockpit-FE.wav) (`5ef54406…`, 33 с, пик −8.82 dBFS): место БИ (закрыта Δ=`0.000 дБ` к SPACE-02; мёртвая зона ручки `−0.80..+0.10` `max|diff|=0.000000`; открытие `+0.10..+1.00`: ВСУ `+5.49 дБ`, 3 двигателя `+2.22 дБ` [HF/LF `+2.85 дБ`], РАП `0.00 дБ`).
  - [DOOR-01-cabin-check.wav](EngineAcousticV2/DOOR-01-cabin-check.wav) (`39528d00…`, 27 с, пик −9.81 dBFS): передний салон (`Z=+15 м`) РАП `+4.31 дБ` при открытии, ВСУ/двигатели `0.00 дБ`; хвост (`Z=−11.5 м`) ВСУ/двигатели `0.000 дБ` (`max|diff|=0.000000`, кроссфейд `cos²/sin²` без всплеска на полуоткрытии).
  - [DOOR-01-walk-through-door.wav](EngineAcousticV2/DOOR-01-walk-through-door.wav) (`92e23613…`, 29 с, пик −10.18 dBFS) и [DOOR-01-graph.png](EngineAcousticV2/DOOR-01-graph.png) (`0a4c07e1…`): проверены, проход через перегородку `Z=+17.59 м`.
- **Проверки:** `wwise03_check.py --self-test` PASS (13/13), `wwise03_check.py` PASS на `GPUV4`/`ACCEL02`/`SPACE02`/`All`, `wwise_current.py test` PASS (`All↔SPACE02↔ACCEL02↔GPUV4…`), `wwise_current.py rebuild-test` PASS (`58ec28eb…`), `door01_check.py` PASS.

## SPACE-02 · 15.12.2026 07:18 MSK · пространственность кабина→салон→хвост (E1/E2/E3, ВСУ, РАП) · VERIFIED ON DISK, NOT TESTED IN SIM

- **Причина и решение:** устранена плоская 3 м кривая `aircraft_player_inside_3m_spread60` (0 дБ, без LPF). В `Wwise03-R1B-Long2x/Attenuations/D30KU_Tu154M.wwu` (`3d4680b2…`) созданы 4 ShareSet затухания 45 м (`d30ku_inside_eng_air_45m`, `d30ku_inside_eng_body_45m`, `d30ku_inside_apu_45m`, `d30ku_inside_gpu_45m`) с кривыми `VolumeDry`, `LowPassFilter` и `Spread`; все 76 WAV в `Originals/SFX` остались побайтно неизменными.
- **Калибровка места БИ `(0, 0.76, +18.19 м)` (`Δ = 0.000 дБ` к ACCEL-02 / GPU V4):** E1/E3 (`d=31.93 м`: air `+8.5` / body `+4.5 дБ`), E2 (`d=36.39 м`: air `+9.5` / body `+5.0 дБ`), ВСУ (`d=37.70 м`: `+10.0 дБ`), РАП (`d=4.24 м`: плато `0.0 дБ` до 5 м, LPF 0% → 35% в хвосте, спад до −13 дБ в хвосте). Координаты в `sound.xml`: `e2_inside_continuous` `Z=-18.2`, `apu_inside_rpm` `Z=-19.5`, `gpu_v4_*_inside` `(1.72, -2.98, 19.22)`.
- **Хеши активного проекта и DEV source (`DEV source All`):**
  - `sound.xml`: `6ba99512c20f8468735aea8f734382bbce4a7d10cdafb8f48eb26e6bef5cc9d4` (819894 Б)
  - `D30KU_Tu154M.PC.PCK`: `a9ea2bfc8b93aafec99280ae27475a4565a875b97663d5b270becf6b80271969` (13313606 Б; 76/200 медиа, 19 Events, 17 RTPC; все 16 внутренних событий `MaxAttenuation="45"`, 3 наружных GPU `MaxAttenuation="100"`)
  - `GeneratedSoundBanks/Windows/D30KU_Tu154M.xml`: `09d4e8126de8667cc06cdaf9345a6b733e4a67c0ce071382ca8b29fbc308d39a` (25879 Б)
  - `TU154M_2024_ext.xml` (`af3caacd…`) и `Packages/` не тронуты.
- **Архив отката ACCEL-02:** `Long2x-Rollback/Wwise03-R1B-Long2x-ACCEL02` (`sound.xml` `a899f2d4…`, PCK `d5e40fb9…`). Откат: `python -B wwise_current.py ACCEL02` (или `GPUV4`).
- **Проверки:** `space02_build.py --promote` (двойная детерминированная пересборка PASS), `wwise03_check.py --self-test` PASS (11/11), `wwise_current.py test` PASS (`All↔ACCEL02↔GPUV4…`), `wwise_current.py rebuild-test` PASS (`a9ea2bfc…`). Офлайн-демо SPACE-02 и проверка в симе ожидаются.

## ACCEL-02 · 15.12.2026 06:59 MSK · продвижение в `Wwise03-R1B-Long2x` и DEV `PackageSources/Audio` · VERIFIED ON DISK, NOT TESTED IN SIM

- **Продвижение после одобрения пользователем:** проверенный кандидат ACCEL-02 перенесён в активный `Wwise03-R1B-Long2x` и переключён в DEV `PackageSources/Audio` (`wwise_current.py All`). `TU154M_2024_ext.xml` (GPU V4 RPN) и `Packages/` не изменялись.
- **Архив отката GPU V4 (`3e3b200`):** создан `Long2x-Rollback/Wwise03-R1B-Long2x-GPUV4` (`Stage/sound.xml` `a878738e…`, `Stage/D30KU_Tu154M.PC.PCK` `2c3a1b89…`, `Stage.json`). Откат: `python -B wwise_current.py GPUV4`.
- **Хеши активного проекта и DEV source (`DEV source All`):**
  - `sound.xml`: `a899f2d475c98659893492064e85bc39c8db263ed6c053f4fa93ac4df4e90ccc` (819736 Б)
  - `D30KU_Tu154M.PC.PCK`: `d5e40fb93949f1a9a0e0e84e1f8cfdb3e5c1c44d8d2f85e047428f039d4fdda2` (13312493 Б; 76/200 медиа, 19 Events, 17 RTPC; пересборка на месте и `wwise_current.py rebuild-test` совпали побайтно)
  - `GeneratedSoundBanks/Windows/D30KU_Tu154M.xml`: `6aa501ed35e4fe8a06c088523e3180d4f587ae7666a09e8dc794d7a131069e32` (25806 Б)
- **Проверки:** `wwise03_check.py --self-test` PASS (11/11), `wwise03_check.py` PASS на `GPUV4` и `All` (1855 инвариантов W2), `wwise_current.py test` PASS (полный цикл переключений с `GPUV4`), `wwise_current.py rebuild-test` PASS.
- **Чек-лист приёмки в симе:** Build and Mount → Projector Stop → Start → `dev_project.py check` → смена самолёта → проверить с места БИ: (1) запуск Long2x и МГ без изменений; (2) плавный переход 60.6→68% N2 без провала; (3) асинхронное триммирование 3 двигателей и инерция свиста (`FilterTimeUp=0.25 / FilterTimeDown=0.42 с`); (4) мягкий S-канал №2; (5) запас шины на взлётном (N1=N2=100%, `int_G=1.0`) и плавный возврат к МГ.

## ACCEL-02 · 15.12.2026 06:46 MSK · независимый разгон 3 двигателей (кандидат Wwise) · VERIFIED ON DISK

- **Кандидат (`C:\Users\chege\.bb\thread-storage\thr_kiad35ezth\ACCEL-02-candidate`, сборка `accel02_build.py` `5d7765f9…`):** построен поверх неизменённого `Wwise03-R1B-Long2x` (`3e3b200`). Активный DEV (`PackageSources/Audio`) не тронут (`wwise_current.py status` → `DEV source All`, `dev_project.py check` PASS 1022 WAV).
- **Банк и инварианты (`accel02_check.py` `055a5ab1…` PASS, 0 ошибок / 0 предупреждений):**
  - `Stage/sound.xml` (`a899f2d475c98659893492064e85bc39c8db263ed6c053f4fa93ac4df4e90ccc`, 819736 Б): ровно +3 добавления `<WwiseRTPC SimVar="TURB ENG N1" Units="PERCENT" Index="{1,2,3}" RTPCName="SIMVAR_TURB_ENG_N1_{1,2,3}" />` внутри `e{1,2,3}_inside_continuous`; остальные `<Sound>` канонически идентичны V4.
  - `Stage/D30KU_Tu154M.PC.PCK` (`d5e40fb93949f1a9a0e0e84e1f8cfdb3e5c1c44d8d2f85e047428f039d4fdda2`, 13312493 Б): валидный `AKPK`/`BKHD` v145, без `Master Audio Bus`, **76/200 медиа** (31 V4 + 45 ACCEL-02; удалены 33 legacy high-power Sound / 30 WAV; 0 коллизий ID), 19 Events, 17 GameParameters (`SIMVAR_TURB_ENG_N1_{1,2,3}`: `RTPCRamping=2`, `FilterTimeUp=0.25 с`, `FilterTimeDown=0.42 с`; `N2_{1,2,3}` без сглаживания).
  - Детерминированная пересборка во временный каталог дала побайтно идентичные `sound.xml`, `D30KU_Tu154M.PC.PCK`, `ACCEL-02.json`, `.wwu` и `FlightSim.mediaid`. Все 45 новых WAV: 48 кГц моно PCM16, max peak `−2.62 dBFS`, max wrap `2.42× step_std`.
- **Офлайн-демо (`accel02_demo.py` `d3a327c2…`, 48 кГц стерео PCM16, −22 LUFS, без клиппинга):**
  - [ACCEL-02-sweep-AB.wav](EngineAcousticV2/ACCEL-02-sweep-AB.wav) (`ab8c792d…`, 37 с, peak `−7.43 dBFS`): разгон N2 59.9→100% / N1 23.6→100%, V4 (00:00) vs ACCEL-02 (после 1 с паузы).
  - [ACCEL-02-async-3eng.wav](EngineAcousticV2/ACCEL-02-async-3eng.wav) (`047873c5…`, 26 с, peak `−8.62 dBFS`): асинхронный разгон и триммирование №3 с биениями и инерцией N1 (`+1.3% N1` пиковое запаздывание).
  - [ACCEL-02-engines-E1-E2-E3.wav](EngineAcousticV2/ACCEL-02-engines-E1-E2-E3.wav) (`9feb7e63…`, 38 с, peak `−6.87 dBFS`): сольный разгон E1, E2 (S-канал), E3.
  - [ACCEL-02-graph.png](EngineAcousticV2/ACCEL-02-graph.png) (`02fa103a…`): проверен визуально (3 панели, без наложений).
- **Объективные метрики симуляции Wwise (`int_G=0.76`, `master_cut=0`):**
  - Совпадение МГ @ N2=60.0%, N1=23.6%: E1 `−16.453`, E2 `−15.948`, E3 `−15.543`, sum3 `−11.252 dBFS`, расхождение с V4 `0.000 дБ` по всем каналам.
  - Минимальный спад ниже МГ на `N2 ∈ [60.6, 100]%`: `0.00 дБ` (устранён спад V4: E1 `−21.71`, E2 `−59.98`, E3 `−20.58`, sum3 `−22.73 дБ`). Рост МГ → взлётный: E1 `+8.62`, E2 `+8.74`, E3 `+7.97`, sum3 `+8.29 дБ`.
  - S-канал №2 на взлётном vs mean(E1, E3): `−2.86 дБ` @ 2.3 кГц, `−4.48 дБ` (2.5–5 кГц), `−4.84 дБ` (5–10 кГц), `+0.49 дБ` (20–250 Гц).
  - Независимость двигателей (разгон E3): `max|diff| = 0.000000` на E1 и E2.
  - Внутренний 32-bit float уровень 3 двигателей на взлётном до глобальной шины MSFS (`int_G=0.76`): stereo RMS `−5.88 dBFS` / peak `+6.16 dBFS` (для сравнения, МГ V4: `−14.29 dBFS` RMS / `−1.95 dBFS` peak); проверить запас шины в симе на взлётном при `int_G=1.0`.
- **Статус:** прослушивание демо и решение о переносе в DEV OPEN.

## ACCEL-01 · 15.12.2026 06:17 MSK · разгон в салоне · VERIFIED ON DISK

- По уточнению пользователя запись fd06535a… сделана в салоне напротив правого двигателя. Прежняя классификация REF-EXT (2) ошибочна. Фрагмент 18–50 с содержит переход 859 → 1575 → 1333 → 2315 Гц. Между 34 и 37 с линии перекрываются, однозначной идентификации двигателей нет.
- Стерео 48 кГц, PCM16. В локальном ACCEL-01-AB.wav запись 00:00–00:32 и синтез 00:33–01:05 выровнены до −22,0 LUFS, истинные пики −13,2 и −9,4 дБ. В окне 44–50 с у записи 2316/4638 Гц, у модели 2318/4634 Гц. В окне 34–36 с наиболее сильная линия в полосе 4,2–4,9 кГц отличается (4262 и 4604 Гц). См. [измерения](EngineAcousticV2/ACCEL-01-metrics.csv).
- Прямой разгон 20 с, пик −6,3 дБ, максимальное падение среднего уровня между соседними окнами 0,5 с около 1,14 дБ. Все 30 циклов по 8 с проверены на стыках. Отношение сигнала к ошибке повторного рендера из PCM16 после выравнивания уровня 78,4 дБ.
- Текущий E3 Inside в Long2x при фиксированных int_G=0,76, master_cut=0 даёт расчётный спад 20,6 дБ между 60 и 66% N2 по сумме мощностей WAV с учётом Volume RTPC. Это оценка до обработки в симуляторе. Новый звук в Wwise не загружен. Слуховая оценка двух демо OPEN.

14.12.2026 23:10 MSK. Пользователь принял GPU V4 («Все работает») — VERIFIED IN SIM. `dev_project.py check` PASS (1022 WAV); SHA256 `sound.xml` (`a878738e…`, 819436 Б), `D30KU_Tu154M.PC.PCK` (`2c3a1b89d61d1a1fc311e01dc88b194b08881ed0af0f7b1e2129e9e797e1238f`, 11504585 Б) и `TU154M_2024_ext.xml` (`af3caacd…`, 146044 Б) совпали в DEV source, `Packages` и `VFSProjection`. Нативный ModelBehavior RPN `ASOBO_GT_Update` (20 Гц, `L:D30KU_GPU_HEARTBEAT` подтверждён в SimConnect ~28 Гц) ведёт конечный автомат `OFF→IDLE↔RAMP_UP→RUN↔RAMP_DOWN→IDLE→OFF` без автоотключения на спавне и оценивает нагрузку по реальным потребителям Ту-154М (`vu6`, `inverters`, `po`, `pts`, `air_cond`, `lights`, `boosters`, распределение при включённых генераторах ВСУ/двигателей). 10 WAV GPU (4 stereo Cockpit V3 + 4 mono Exterior + 2 слоя нагрузки 45–180/400 Гц, источник Freesound #615556 CC BY 4.0) в Wwise (61/200 медиа, 19 Events, 14 RTPC; все 51 WAV и 54 объекта двигателей/ВСУ без изменений). Калибровка: Cockpit IDLE `−30.59` / RUN light `−27.96` / med `−24.89` / heavy `−20.94 dBFS` (Peak `−9.35 dBFS`), Exterior (2 м) IDLE `−25.01` / RUN light `−20.21` / heavy `−13.77 dBFS` (Peak `−1.13 dBFS`), бесшовный линейный наклон в дБ на 4 рампах. Проверки `wwise03_check.py`, `wwise_current.py test`, `rebuild-test` и `test_gpu_v4_rpn.py` PASS. Демо: `EngineAcousticV2/GPU-V4-preview.wav`, `GPU-V4-graph.png`.

14.12.2026 22:08 MSK. Пользователь принял правки Long2x All (−2.0 дБ пик свиста компрессора на N2=50.5%, +4.0 дБ воспламенение и `engine_body_idle` для E1/E2/E3) — VERIFIED IN SIM. `dev_project.py check` PASS (1025 WAV); SHA256 `sound.xml` (`15649045…`, 817512 Б) и `D30KU_Tu154M.PC.PCK` (`3c7eaf888e40bdbc394c60631c63142e61878dcacaf447f949e1e67c8473cbc7`, 8551140 Б) совпали в DEV source, `Packages` и `VFSProjection`. DATA-чанк банка (8522119 Б) побайтно идентичен `81c86b9` (51 WAV без изменений), изменены ровно 12 объектов Sound в `D30KU_Tu154M.wwu`. Офлайн-сравнение по `ENG01-133417.csv`: пик 3.2–4.8 кГц снижен на E1 −1.89 / E2 −1.84 / E3 −1.90 дБ, полоса 60–400 Гц на воспламенении (E1) +4.00 дБ и на МГ (N2 ≥ 59.5%) E1 +3.95 / E2 +4.00 / E3 +3.94 дБ (`EngineAcousticV2/Long2x-m2dB-AB.wav`, `Long2x-m2dB-E1-E2-E3.wav`, `Long2x-m2dB-graph.png`). Откат `All → Long2xOrig → All → E1 → All → R1B → All` на копии и чистая пересборка `wwise_current.py rebuild-test` PASS.

14.12.2026 20:57 MSK. Пользователь принял Long2x All. Чистая пересборка из индекса Git без предыдущих проектов и кэшей совпала с eb85c2bef874e4212e9d946803be397e6ed89675131850155c2e1b9bc03b44a3. Проверка отката All → E1 → All → R1B → All на копии PASS. На последней сверке Packages/VFS ещё E1. Применение All в симе не подтверждено.

14.12.2026 20:51 MSK. Long2x распространён на №2 и №3. От одобренной E1 отличаются только четыре RTPC Volume в Actor-Mixer. У всех свой N2, DATA банка неизменны, 51 медиа, 13 событий и 9 RTPC. engine_long_preview.py, ENG01, одинаковое усиление. В Long2x-E1-E2-E3.wav старты отрывков 0/26/52 с. Время в пределах 3 дБ от максимума полосы 3.2–4.8 кГц 3.33/3.18/2.96 с. Пик №2 на 4.8 дБ ниже №1, кривые одинаковые. Откат на копии PASS. На слух в MSFS ещё не проверено.

14.12.2026 20:48 MSK. Long2x №1 одобрен пользователем по демо. В Packages и VFS пока R1B, прослушивание Long2x в MSFS предстоит.

14.12.2026 20:47 MSK. E1 Long2x. `python -B engine_idle7_preview.py --wide` по ENG01. EngineAcousticV2/E1-long-AB.wav, Sharp с 0 с, Long2x с 26 с. Длительность в пределах 3 дБ от пика по полосе 3.2–4.8 кГц, скользящее окно RMS 500 мс с шагом 10 мс — 1.67 → 3.33 с. Новый пик 31.05–34.38 с, изменение максимума +0.017 дБ. МГ совпадает, DATA банка неизменны. В симе ещё не проверено.

14.12.2026 20:43 MSK. E1 Sharp. Офлайн E1-sharp-AB.wav (Pass с 0 с, Sharp с 26 с) и E1-sharp-graph.png получены скриптами engine_idle7_preview.py и engine_idle7_graph.py с --sharp. На ENG01 пик полосы 3.2–4.8 кГц при N2 ~50.6%, спад к МГ 14.8 дБ вместо 11.3. Общий коэффициент обоих отрывков, пик файла 0.42. С 59.5% N2 уровни в этом пуске совпадают. DATA банка совпадает с R1B, WwiseConsole и тест отката на копии PASS. На слух в MSFS не подтверждено.

14.12.2026 20:40 MSK. E1 Pass. Проверены банк, совпадение DATA с R1B, 13 событий и 9 RTPC. engine_idle7_preview.py и engine_idle7_graph.py используют ENG01-133417.csv из BB_THREAD_STORAGE. EngineAcousticV2/E1-pass-AB.wav — R1B с 0 с и новая кривая №1 с 26 с. Полоса 3.2–4.8 кГц, RMS за 0.5 с с общим усилением. Пик смеси в окне 4–4.5 с около 48.1% N2, максимум огибающей Wwise 50.5%. Контраст с МГ 11.3 против 7.2 дБ. Офлайн без ВСУ, проверка в симе ожидается.

14.12.2026 20:27 MSK. R1B, dev_project.py check PASS (1025 WAV). SHA256 XML 15649045… и PCK c6df24d0… в исходниках, сборке и VFSProjection совпали с Wwise03-R1B/Stage.json. Звучание в кабине ещё не проверено.

## R1B · 14.12.2026 20:24 MSK

Одобрены B и 00:22 E2-duct. В отдельной копии D1 обработаны 50 внутренних WAV двигателей для места БИ. Первые отражения с относительной компенсацией V2b и хвост B, S-канал только у стартера и компрессора №2. У циклов круговая свёртка при опорной скорости, время отражений на других оборотах меняется вместе с Pitch. Внешний выхлоп, задержки распространения и динамическая смена мест из модели отдельно не добавлены. В проекте сохранены XML, Actor-Mixer, WAV ВСУ. 51 медиа, 13 событий и 9 RTPC, откат на копии PASS. На МГ изменение мощности свиста 4459 ±50 Гц по WAV №1/2/3 относительно D1 +0.20/−4.96/−0.05 дБ. В EngineAcousticV2/R1B-preview.wav по WAV и кривым пуск с 0 с и МГ трёх с 17 с, −23 LUFS. Расхождение с B по относительной энергии пяти широких полос до 0.74 дБ. Ожидается проверка в симе.

## ENGINE V2 и R1 · 14.12.2026 20:18 MSK

Только офлайн, 48 кГц моно, каждый фрагмент −23 LUFS. Без ВСУ и систем. Места экипажа и границы приближённого объёма из GPU V3. Координаты в системе glTF (+X влево). Использованы центры габаритов заглушек входов и сопел с учётом родительских смещений, точки тяги engines.cfg для корпуса. До БИ вход/корпус/сопло в метрах 26.42/31.96/32.50, 26.10/36.38/37.41, 26.42/31.96/32.52. [Компоновка](https://pilot-online.ru/tu-154m-2024/). Канал №2 моделируется добавочной задержкой по разнице расстояний между отверстиями и пробным ослаблением до 6 дБ на ВЧ. Геометрия тракта внутри и его передача не измерены.

EngineAcousticV2/paths.json, transfer.csv и relative.csv содержат 9 сочетаний. По 4096 выборок отражения от земли. Направленность, опорные 10 м наружных WAV, связь с конструкцией, скорость 2500 м/с, поглощение условны. V2a дополнительно затемняет уже обработанные Inside, V2b использует поправки относительно №1 у БИ. В comparison.csv для всех двигателей доля 2–6 кГц у D1 −15.06, V2a −22.35, V2b −16.72 дБ. Референс −4.54 дБ включает фон и другие источники, точного спектрального совпадения нет.

BI-D1-V2b.wav — пары D1/V2b, пуск №1 с 0/17 с, МГ трёх с 34/45 с. E2-duct.wav с 0/11/22 с — D1, V2b без дополнительной фильтрации канала, с ней (задержка одинакова у обоих V2b). Seats.wav с 0/11/22 с — КВС, второй пилот, БИ. BI-cabin-R1.wav — V2b с ранними отражениями, плюс короткий хвост, плюс хвост на 6 дБ сильнее. Пуск 0/17/34 с и МГ 51/62/73 с. BI-decay-test.wav — те же три варианта с 0/5/10 с. R1 использует шесть первых отражений V2b и синтетический диффузный хвост от 18.77 мс. По T20 импульса оценка RT60 от 0.373 с на 125 Гц до 0.115 с на 4 кГц. Это расчёт для условного объёма, не измерение салона. На слух не подтверждено.

## D1 · 14.12.2026 20:10 MSK

Пользователь слышит почти тишину при воспламенении и спад около 200 °C. Фактическая телеметрия этого пуска отсутствует. По старому ENG02C на первом подъёме 200 °C через 4.35 с, N2 24.37%. Реконструкция START-C1b-D1.wav, по 16 с с общим усилением, пауза 1 с, без ВСУ и шин MSFS. D1 добавляет в начало ignition фрагмент стартера с затуханием за 2.4 с, продлевает горение с 7 до 11 с с перекрытием и поднимает engine_body_idle при 21–40% N2. Три двигателя Inside. МГ C1b сохранён.

Расчётный RMS за 250 мс при +0.25 с −28.8 → −15.8, при +4.35 с −19.8 → −18.3, при +7 с −38.0 → −18.5 dBFS. С ENG02B отдельно проверены 25 с после устойчивого воспламенения без повторного запуска стартера в модели, пик 0.553. Первоначально рендер обрывался на 13 с из-за фиксированной длины огибающей демонстрации, исправлено. WwiseConsole PASS, 51 медиа, 13 событий, 9 RTPC. Успешная сверка проекта с демо, перенос в DEV source. Работа в симуляторе не проверена.

14.12.2026 20:01 MSK. C1b. dev_project.py check PASS (1025 WAV). SHA256 XML 15649045… и PCK cd65a358… совпали с Wwise03-C1b/Stage.json в source, Packages и VFSProjection. Воспроизведение ещё не подтверждено.

14.12.2026 19:55 MSK. Пользователь выбрал C1b и подтвердил позицию БИ. Wwise03-C1b на дисковой B2, отдельные 3 циклических WAV, фильтр пересчитан в частоты WAV для +450 центов. Вход 50–56%, полностью C1b 56–62%, возврат 62–65%. Исправлена интерполяция у концов перехода. Проверка суммы коэффициентов с шагом 0.05% PASS. На 60% офлайн по новым WAV и кривым отношения полос совпали с демо до 0.01 дБ. WwiseConsole PASS, 51 медиа, 13 событий и 9 RTPC. DEV source переключён. Влияние виртуализации и фаз на переходы в MSFS ещё не проверено.

## ENGINE C1 · 14.12.2026 19:51 MSK

ENGINE-C1.wav (SHA256 78dc77fb954b2d84304f4009a240a5db0607d66b9a8b4c601fa7bafc88d8bead). Моно, 48 кГц, PCM16. Офлайн приближение с места БИ, N2 60%, int_G 0.76, ВСУ выкл., без шин MSFS. Стартовые фазы двигателей условные. №1 с 0/11/22 с, все три с 33/44/55 с. В каждом блоке B2, C1a, C1b по 10 с. После чтения WAV все шесть −23 LUFS, без клиппинга. Сравнение тембра, абсолютные уровни между режимами не сохраняются.

Только startup_idle после штатного Pitch. C1a — относительная поправка к 32 м, усреднённое отражение от земли и 35% наклона структурной кривой V2 выше 1 кГц. C1b дополнительно −18 дБ около 2230 Гц. Это гипотезы для внутренних WAV. Отношение мощности 4459/2230 Гц (±50 Гц) для трёх двигателей −0.87 / −3.13 / +14.38 дБ, референс 100–124 с +14.77 дБ. В C1b 6689/4459 −11.01 против −12.73 дБ. Совпадение одного отношения не подтверждает модель. Проверка на слух и в симе открыта.

14.12.2026 19:35 MSK. PSY-01 B2. SDK check PASS (1025 WAV). SHA256 XML 15649045… и PCK 256f1bee… совпали с Wwise03-PSY-Idle/Stage.json в DEV source, сборке и VFS. Осталось проверить звук в кабине после смены самолёта.

14.12.2026 19:32 MSK. На B пользователь отметил пронзительный звук МГ внутри. B2 ослабляет только свист трёх двигателей на 4 dB при 56–62% N2. Сравнение кривых при 59,9% PASS, медиа DATA одинаковы, 13 событий и 9 RTPC проверены. Откат на копии PASS. На слух B2 ещё не проверен.

## PSY-01 B · 14.12.2026 18:55 MSK

SDK check PASS, 1025 WAV. SHA256 XML и PCK совпали с Wwise03-PSY/Stage.json в DEV source, сборке и VFS. GeneratedPCK также совпал. Загрузка аудиодвижком и прослушивание ещё не подтверждены.

## PSY-01 · 13.12.2026 23:13 MSK · выбран B для испытаний

По офлайн-сравнению пользователю интереснее второй вариант. Проверки обоих банков и переключения прошли. В DEV source выбран B, SHA256 PCK c3ea14d391b4c2e3c14a5b26bf995b2acbb860186abe07e11ffa92693416ef9e. Проверка в MSFS ожидается.

## PSY-01 · 13.12.2026 21:50 MSK · офлайн

Оба PCK прошли проверку 13 событий и 9 RTPC. Сравнение DATA по DIDX подтвердило, что изменились только шесть медиа стартеров и воспламенения. Переключение A → B → B → A и отказ при неизвестном PCK проверены во временной копии. В DEV source A. В PSY-01-AB.wav расчётная моносумма до выравнивания A −20,9 LUFS, B −21,1 LUFS, после −22,0 LUFS обе. Это оценка фрагмента пуска, не запись и не приёмка MSFS.

## WWISE-03 · 13.12.2026 21:42 MSK · DEV source

После прослушивания W2 пользователь одобрил перенос на №2, №3 и ВСУ. Применён банк 8 046 142 Б (233f99da…), XML 15649045…. Проверки 9/9, 48 медиа, 13 событий, 9 RTPC, 1858 записей без изменений относительно W2. Проверен возврат к W2 на копии. Ожидаются пересборка и тест из кабины. Методика, нормализация и откат в мастер-ранбуке WWISE-03.

## WWISE-02 · 13.12.2026 21:32 MSK · сборка и VFS проверены

dev_project.py check PASS (1057 WAV). wwise02_check.py PASS, 4 события и 4 RTPC, 1886 остальных записей без изменений. Хеши sound.xml b72f3081…, D30KU_Tu154M.PC.PCK a7619084… и t154_s_inverters.wav 1477d672… совпадают в исходниках, сборке и VFS. Загрузка нового банка аудиодвижком и звучание ещё не подтверждены.

## WWISE-02 · 13.12.2026 21:21 MSK · нормализация 16 WAV и пересборка банка (VERIFIED ON DISK, NOT TESTED IN SIM)

- **Метод:** постоянный скалярный гейн (48 кГц моно PCM16, без компрессии/EQ и правки длины) **только в копиях** `WwiseProject\Originals\SFX\`; все 16 оригиналов в `PackageSources\Audio\` проверены по SHA256 против `WWISE-01-E1.json` и остались неизменны.
  - 13 циклов (`loop_rms`): интегральный RMS → `−18.00 dBFS`, потолок пика `≤ −2.0 dBFS` (факт `≤ −2.15 dBFS`, ни один файл не упёрся в лимит).
  - 3 переходных (`active_p90`, 90-й перцентиль 1-с окна с шагом `0.25 с`): `starter` `+9.32 dB` (`−29.06 → −19.73` / active `−18.00`, пик `−4.59`), `ignition` `+9.01 dB` (`−29.82 → −20.80` / active `−18.00`, пик `−8.59`), `shutdown` `+6.10 dB` (`−27.18 → −21.09` / active `−18.00`, пик `−5.51`).
- **Компенсация Wwise `Voice Volume` (`round(pre_norm - gain, 1)`):** `starter` `+2.7 dB` (сохраняет `+12 dB` до нормализации), `ignition` `+1.0 dB`, `shutdown` `−2.1 dB`, `e1_in_compressor_whine_startup_idle` `−4.0 dB`, `e1_in_engine_body_idle` `+1.7 dB`, `e1_in_low_frequency_bed` `−4.4 dB`, все остальные слои в `[−7.1 … +6.6 dB]`. Полная таблица в `WWISE-02-NORM.json` (`18 189 B`, SHA256 `7e18826e7830eb38d27ad3e45bc1236d5dc4980fa057b4a8bef0e9f4a8dcaa1f`), методика зафиксирована в `RUNBOOK-Tu154M-v0.5.5-2026-12-13.md`.
- **Новый пакет и проверки:**
  - Принудительная переконвертация в `.cache_norm` (`--no-wwise-dat`) → новый `D30KU_Tu154M.PC.PCK` (`2 722 438 B`, SHA256 `a7619084906db39a591b3871e780e4761bd7ad95916e80b752e2ec7dfd25ba1b`).
  - DEV `sound.xml`: `852 103 B`, SHA256 `b72f3081f42b78933ac2272973d6678bd03fb8a2b0cf2b60cbfbcb3b66b6f14b`.
  - `wwise02_check.py --self-test` PASS (`7/7`), `wwise02_check.py --test-dir PackageSources\Audio` PASS (`0` legacy E1 Inside, `1886` неизменных `<Sound>`), `validate_sound` = `1057`, бэкап `before_wwise01_e0e4cbaf.xml` цел (`e0e4cbaf…`).
  - Откат: `python -B F:\D30KU_TOOLS\wwise01_apply.py restore`.

## WWISE-02 · 13.12.2026 19:55 MSK · полный комплект E1 Inside в DEV source (VERIFIED ON DISK, NOT TESTED IN SIM)

- **Предшествующая живая проверка (VERIFIED IN SIM):** в Wwise `Profile and Edit` пользователь поднял `Voice Volume` у `d30_e1_left_inside_starter` с `-5` до `+12 dB` и подтвердил уверенную слышимость стартера №1 в кабине.
- **Собранный банк и пакет (`wwise02_build.py`):**
  - `D30KU_Tu154M.PC.PCK` (`2 698 142 B`, `SoundBankVersion=145`, SHA256 `eff391b7ffea1574e000fde3c6fef6977acb75ded93bc2a38153e46634658df0`).
  - **16 медиа-файлов WAV** E1 Inside (SHA256 сверены с `WWISE-01-E1.json`, без коллизий с `mediaIDs.txt`).
  - **4 события Wwise:**
    1. `Play_D30KU_Tu154M_eng1_starter_inside` (`Id=2094787533`, шина `jetwhine_inside_generic`, `+12 dB`, `D30KU_T154SND_ENG_MIX`).
    2. `Play_D30KU_Tu154M_eng1_combustion_start_inside` (`Id=2112141180`, шина `combustion_inside_generic`, `+10 dB`, `D30KU_T154SND_MASTER_CUT`).
    3. `Play_D30KU_Tu154M_eng1_shutdown_inside` (`Id=340781386`, шина `combustion_inside_generic`, `+4 dB`, `D30KU_T154SND_MASTER_CUT`).
    4. `Play_D30KU_Tu154M_e1_inside_continuous` (`Id=671944570`, `BlendContainer d30_e1_inside_continuous`, общие гейты `D30KU_T154SND_E1_INT_G` + `D30KU_T154SND_MASTER_CUT`): 14 зацикленных слоёв — 13 штатных слоёв `E1 Inside` + новый слой нарастающего свиста компрессора на пуске/МГ `e1_in_compressor_whine_startup_idle` (`N2 18→65%`, питч `−1200→+650` центов).
  - Позиционирование для всех слоёв: `aircraft_player_inside_3m_spread60` (`Focus=0`, без провала канала в `−∞`); дочерние шины: `jetwhine_inside_generic` (`3840590584`) и `combustion_inside_generic`.
- **Проверки DEV source (`PackageSources\Audio`):**
  - `wwise02_check.py --self-test` PASS (`7/7`), `wwise02_check.py --test-dir PackageSources\Audio` PASS (`0` legacy E1 Inside, `1886` прочих `<Sound>` идентичны baseline).
  - `validate_sound` = `1057` legacy-ссылок WAV (`1073 − 16`).
  - DEV `sound.xml`: `852 103 B`, SHA256 `b72f3081f42b78933ac2272973d6678bd03fb8a2b0cf2b60cbfbcb3b66b6f14b`.
  - Иммутабельный бэкап `SDKProject\Baseline\before_wwise01_e0e4cbaf.xml`: `853 682 B`, SHA256 `e0e4cbaf7d8a05e26bb3b88d59ebe71e6a656d50dd05ff0c5624eab2b0d7a6f4`.
  - Откат к APU20: `python -B F:\D30KU_TOOLS\wwise01_apply.py restore` (затем Clean All → Build and Mount, VFS Projector Stop → Start).
- **Следующие действия:** закрыть открытый Wwise **без сохранения**, в MSFS DevMode выполнить Clean All → Build and Mount и VFS Projector Stop → Start, затем подтвердить для проверки `dev_project.py check` и VFS перед сменой самолёта и живой настройкой в Wwise (`Profile and Edit`).

## WWISE-01 · 13.12.2026 19:38 MSK · VERIFIED IN SIM (Profiler PASS, акустический дефицит подтверждён)

- **Сборка и VFS:** `dev_project.py check` PASS (`1072` legacy-ссылок WAV); `sound.xml` (`869 522 B`, SHA256 `22eeecdb3f7876b96fbf09b9d8f483c692625ce8c9863fd98ebabf63602f8756`) и `D30KU_Tu154M.PC.PCK` (`304 409 B`, SHA256 `960af1e2e38ad70e15ac0aa2dd3a1e1274e2af1fce647c2b99090143c091a009`) полностью совпали в source / output / VFSProjection и присутствуют в `layout.json`.
- **Wwise Profiler (`2022.1.13.8454`, подключение `Profile Only` к `DESKTOP-EMOTLR5`):**
  - **SoundBanks:** `D30KU_Tu154M` загружен по имени (`296.8 KB`, `Wwise Objects=5`, `Media Files=1`, `Explicit Load=✓`). Гибридный режим (`WwiseData="true"` + legacy `aircraft_audioinput_player` / `audioinput_engine`) работает штатно.
  - **Capture Log (фильтр `D30`):** `Play_D30KU_Tu154M_eng1_starter_inside` / `d30_e1_left_inside_starter` (Game Object `10466`): `2:56:08.853` Play/Playing → `2:56:08.896` Fade Completed (`+43 мс`) → `2:56:28.842` Fade Started (`+19.99 с`) → `2:56:29.258` Fade Aborted / End Reached (`+20.405 с`, без ошибок и без зацикливания).
  - **Voices (`2:56:08.896`):** физический голос (`Virtual` пусто), Listener `6`, Bus `engine_inside` (через дочернюю `jetwhine_inside_generic`), `Voice Volume = -5.1 dB`, `Total Volume = -5.2 dB` (подтверждает работу `D30KU_T154SND_ENG_MIX = 1.0`), `Voice LPF = 0`, `Voice HPF = 0`, `Priority = 50`, `Panning Volumes = -∞ 0.0`.
- **Диагностика низкой слышимости пуска №1 в кабине (VERIFIED ON DISK + Profiler):**
  1. Исходный `d30_e1_left_inside_starter.wav` имеет `RMS = -29.06 dBFS` (`Peak = -13.91 dBFS`, 0–2 с `-42.61 dBFS`), что с базовым ослаблением `−5 dB` (`Output=56`) даёт `−34.1 dBFS` — на **~6.5 дБ тише** принятого фона преобразователей `t154_s_inverters.wav` (`RMS = -27.56 dBFS`, `Output=100`); `d30_apu_run_inside_rpm.wav` имеет `RMS = -23.00 dBFS` (при `Output=17` ≈ `-38.4 dBFS`).
  2. `aircraft_player_inside_3m_spread50_focus70` задаёт `Focus = 70` (в отличие от `Focus = 0` у `aircraft_player_inside_3m_spread60` в `_Template_Airliner.wwu`), из-за чего `Panning Volumes` при задне-левом эмиттере схлопывается в один канал (`-∞ / 0.0`).
  3. Остальные слои пуска/раскрутки E1 (`d30_e1_left_inside_ignition.wav` с `RMS = -29.82 dBFS` при legacy `Output=35` ≈ `-38.9 dBFS`, `engine_body_idle`, `compressor_harmonics`) всё ещё находятся в legacy XML и также проседают по уровню и спектру относительно референса.
- **Следующий шаг (предлагаемый WWISE-02):** перевести все 16 слоёв `E1 Inside` в Wwise, сменить Attenuation на `aircraft_player_inside_3m_spread60` (`Focus=0`) и выполнить ремастеринг WAV пуска/воспламенения/свиста компрессора под целевой баланс кабины. (Для быстрой живой проверки громкости одного стартера допустимо также переключить подключение на `Profile and Edit`.)

## WWISE-01 · 13.12.2026 19:14 MSK · пилот E1 Inside Starter в DEV source (VERIFIED ON DISK, NOT TESTED IN SIM)

Установлены Wwise 2022.1.13 Build 8454 (`C:\Audiokinetic\Wwise2022.1.13.8454`) и MSFS 2024 SDK Samples (`C:\MSFS 2024 SDK\Samples\WWise\WwiseSampleProject_MFS2024`). Из шаблона создан проект `F:\D30KU_TOOLS\WwiseProject` (`wwise01_setup.py`), сгенерированы `D30KU_Tu154M.bnk` (304 329 B, `SoundBankVersion=145`) и `D30KU_Tu154M.PC.PCK` (304 409 B, SHA256 `960af1e2e38ad70e15ac0aa2dd3a1e1274e2af1fce647c2b99090143c091a009`). Ошибки `MissingPlugin` (`Wwise Convolution Reverb`) при генерации относятся только к шаблонному банку `Init` (MSFS использует свой `Init.bnk`); при открытии `FlightSim.wproj` в Wwise Authoring для Profiler предупреждение по `Wwise Convolution Reverb` можно проигнорировать.

Параметры пилота:
- SoundBank `D30KU_Tu154M` (`Id=3291513147`), Media `975552134` (`d30_e1_left_inside_starter.wav`, SHA256 `b4caf4a1…`, Vorbis Q9 `303 885 B`), Event `Play_D30KU_Tu154M_eng1_starter_inside` (`Id=2094787533`).
- Шина: `jetwhine_inside_generic` (`Id=3840590584`); затухание: `aircraft_player_inside_3m_spread50_focus70` (плоская кривая 0 dB dry).
- RTPC: `D30KU_T154SND_ENG_MIX` (`Id=1461956238`, 0 → −200 dB, 1 → 0 dB) и `SIMVAR_TURB_ENG_N2_1` (`Id=90321687`, 0..120% → 0 dB диагностически).

Применение и проверки:
- `dev_project.py` (`check()`) дополнен расширением `.pck`; `TEST_DEV.py` PASS.
- `wwise01_apply.py self-test` PASS; `wwise01_apply.py stage` → `wwise_check.py` PASS; `wwise01_apply.py apply` → `wwise_check.py` PASS (`1901` прочих `<Sound>` идентичны baseline).
- DEV source `sound.xml`: 869 522 B, SHA256 `22eeecdb3f7876b96fbf09b9d8f483c692625ce8c9863fd98ebabf63602f8756`.
- Бэкап: `SDKProject\Baseline\before_wwise01_e0e4cbaf.xml` (853 682 B, SHA256 `e0e4cbaf7d8a05e26bb3b88d59ebe71e6a656d50dd05ff0c5624eab2b0d7a6f4`).
- Откат из любого каталога: `python -B F:\D30KU_TOOLS\wwise01_apply.py restore`, затем Clean All → Build and Mount, VFS Projector Stop → Start, проверка `dev_project.py check` и возврата `e0e4cbaf…`.

Ожидаемые шаги пользователя: DevMode `Tu154M-Audio-Dev` → Clean All → Build and Mount, VFS Projector Stop → Start, затем подтверждение для `dev_project.py check` и сверки VFS перед сменой самолёта и подключением Wwise Profiler (`F:\D30KU_TOOLS\WwiseProject\FlightSim.wproj`, `Ctrl+Shift+R`).

## WWISE-01 · 13.12.2026 18:44 MSK · подготовка

Внутри пуск почти не слышен, снаружи слышен. После пуска eng_mix=1, master_cut=0, e1/e2/e3_int_G около 0,76. Это не доказывает срабатывание Starter. Перед переходом SHA локального HEAD и GitHub main совпали на bdf4e3f2b550a98fe76bbc7676d47230ec1af736. В WWISE-01-E1.json сохранены кривые, параметры событий и SHA256 16 моно WAV 48 кГц PCM16, идентичных samples. Проверка A/B планируется на том же WAV стартера. DEV и стабильный пакет не менялись.

Образец получить через DevMode → Help → Samples согласно https://docs.flightsimulator.com/msfs2024/retail/sound/using-wwise/ . Версия для Profiler указана в https://docs.flightsimulator.com/msfs2024/retail/sound/audio-migration-and-updating/ . При запросе страницы загрузки Audiokinetic из консоли получен HTTP 403. Установка и лицензия не проверены.

## APU20 · 13.12.2026 18:29 MSK · сборка и VFS проверены

SDK check PASS, 1073 ссылки. SHA256 XML и WAV ELEC-02 совпали в source/output/VFS. В проекции 0 ссылок D30KU_DEV_MX_, на 98–120% оборотов Output 17 внутри и 85 снаружи. Процесс live_mixer не запущен. Звучание при пуске пока не проверено.

Пропал звук пуска ВСУ при закрытом микшере. Фактическое значение переменной в момент пуска неизвестно. В SDK-Dev выполнено `python -B live_xml.py apu20` из режима mixer. Все 33 события снова используют нативные кривые, только ВСУ Inside масштабирована до 20% от SPACE-01 (85 → 17). XML e0e4cbaf7d8a05e26bb3b88d59ebe71e6a656d50dd05ff0c5624eab2b0d7a6f4. TEST_MIXER и TEST_LIVE прошли 12/12, включая точный откат. Для возврата к панели выполнить `python -B live_xml.py apu20-restore` и пересобрать по §4 RUNBOOK. В обоих режимах проверить проекцию и сменить самолёт.

## ELEC-02 · 13.12.2026 18:25 MSK · звучание принято

Пользователь подтвердил, что фон устраивает. Проверка SDK прошла по 1073 ссылкам. SHA256 WAV 1477d672… и XML c9a18c38… совпадают в исходниках, сборке и VFS. Исчезновение фона при снятии питания отдельно не подтверждено.

### Подготовка · 18:18 MSK

Выбран фрагмент с 21,15 с. В DEV source применён B с низким фоном и гармониками, без записи голоса или ВСУ. Новый t154_s_inverters.wav 1477d672e9e596daaf815e0c1819fd72448c3f30edbca1697dbbb4021dd2ae61, моно 44,1 кГц PCM16, 8 с, RMS −27,56 dBFS, пик −14,99. Стык 0,00491 при 95-м процентиле обычного шага 0,01187. Проверены гармоники, 1073 ссылки, блокировка повторной записи и точный откат в копии. Громкость в симе пока неизвестна. Из SDK-Dev откат — `python -B elec02.py restore "$env:BB_THREAD_STORAGE/ELEC02-before-B.wav"`, затем сборка и проверка B 173f0b1c… по §4. Для повторного применения вместо restore использовать apply.

Уточнение к термину «основной преобразователь». В upstream tcplanes/Tu154M-fs [bus27_logic.cpp](https://github.com/tcplanes/Tu154M-fs/blob/f5a765c0862ea47ddb6ca7b404c9b972605a68a4/native/src/sys/electric/bus27_logic.cpp#L61-L67) и строках 286–301 inv_gain следует за работой ВУ. [panel_clicks.cpp](https://github.com/tcplanes/Tu154M-fs/blob/f5a765c0862ea47ddb6ca7b404c9b972605a68a4/native/src/sys/sounds/panel_clicks.cpp#L112-L142) использует общий звук для ВУ-1 и ВУ-2. Время выхода от нуля около секунды. Проверить на установленной версии поочерёдно ВУ и T154SND_inverters_LP, затем ПТС отдельно. Связь реального фона с конкретными агрегатами по MP3 не установлена.

## ELEC-02 · 13.12.2026 18:13 MSK · фон после первого слова «Запуск»

Вариант B не дал требуемого фона по оценке пользователя. Пауза 0,90–3,05 с в референсе содержит низкий гул 130–330 Гц и тона 788,5 / 1577 / 2365,5 / 3154 Гц. В основном WAV преобразователя преобладают 1590,5 и 2385,5 Гц. Источник низкого гула по записи не определён. Видео 174806 снято до B.

BB_THREAD_STORAGE/ELEC-02-background.wav — 0 с пауза референса, 3,15 с прежняя демонстрация B, 12,15 с B с синтезированным низким фоном, 21,15 с дополнительно гармоники. Общий RMS выровнен, пик ниже 0 dBFS. Фрагмент референса только для сравнения. Рабочие WAV и XML не менялись.

## ELEC-01 B · 13.12.2026 18:02 MSK · сборка и VFS проверены

18:04 MSK. dev_project.py check PASS, 1073 ссылки WAV. SHA256 основного WAV 173f0b1c… и XML микшера c9a18c38… совпали в source/output/VFS. Прослушивание после смены самолёта ожидается.

Пользователь предпочёл B. В PackageSources/Audio/t154_s_inverters.wav усилен только основной преобразователь на 6,02 дБ. Все 83 855 отсчётов PCM16 моно 44,1 кГц точно удвоены, пик −28,54 dBFS, RMS −40,08 dBFS. SHA256 173f0b1c6db16dbc78b8cea9f726a6991329acf5415e46f7d999700e014494de. В демонстрации был добавочный слой, поэтому громкость замены проверить на слух при включении и отключении преобразователя и при ВСУ 20%. XML и резервный канал без изменений.

Откат из SDK-Dev в этом потоке — `python -B "$env:BB_THREAD_STORAGE/ELEC01.py" restore`. Сохранена копия ELEC01-original-ae57b7a2.wav. После отката пересобрать, обновить VFS, проверить SHA ae57b7a2… и сменить самолёт.

## ELEC-01 · 13.12.2026 17:59 MSK · предварительное сравнение

Пользователь слышит слишком слабый гул преобразователей. В отдельном снимке SimConnect inverters_LP=1, inverters_res_LP=0, pts_run_LP=0, master_cut=0, apu_int_LP=1. Это состояние текущей сессии, не синхронный лог записи. В XML оба инвертора Inside уже имеют Output 100 при master_cut=0. RMS WAV основного −46,1 dBFS, резервного −52,1. Основной имеет пики 794,5 / 1590,5 / 2385,5 Гц, самый сильный на 1590,5.

Welch, стерео, окно 2 с. В референсе 20–38 с пик 788 Гц выше медианы соседних ±30 Гц на 20,6 дБ, в MP4 125–133 с пик 790 Гц на 7,4 дБ. Источник каждого тона отдельно не установлен. Повторная проверка кадра 04:51 подтверждает остановленный №3.

BB_THREAD_STORAGE/ELEC-01-ABC.wav — запись 125–133 с, затем та же запись с наложенным основным WAV ×2, затем с равным по RMS обработанным слоем с акцентом 795 Гц. Все фрагменты выровнены по общему RMS. Это демонстрация тембра, в симе исходный слой потребуется заменить с сохранением штатных условий. XML, исходники и микшер не менялись.

## REF-START · 13.12.2026 17:56 MSK · запись из кабины

Recording 2026-12-13 174806.mp4 (8b4cb6cd…, 315,6 с, AAC 48 кГц стерео), референс с места бортинженера 882211eb…. Синхронного CSV нет. На 03:34 работает №1, на 04:51 №1 и №2, №3 остановлен. В начале раскручивается ВСУ. Фактические положения ползунков из аудио не определялись.

| Событие | №1 | №2 |
|---|---:|---:|
| Начало стартера по сходству с WAV | 02:17,14 | 03:57,85 |
| Начало короткого всплеска | 02:37,20 | 04:17,85 |
| Яркая часть всплеска, оценка окнами 10 мс | 60 мс | 50 мс |

Neon и независимая проверка координатора обнаружили inside_ignition в правом канале обоих пусков. Нормированная корреляция в 80–950 Гц с поиском локальной задержки ±50 мс для секунд 1–6 после всплеска дала 0,30–0,45 и 0,22–0,37. Файл различим несколько секунд. Последняя секунда слаба, точное окончание неизвестно. В самом WAV максимум RMS 100 мс на 3,2 с, около 95% энергии ниже 250 Гц. Происхождение короткого чирпа не доказано. В ENG-02 B он сохранялся при выключенном ignition.

FFmpeg ebur128, стерео. В симе 125–133 с −26,1 LUFS, 185–195 с −25,2, 280–296 с −24,4. На референсе 0–35 с −14,8, 100–124 с −10,2 LUFS. Прирост при одном двигателе в симе +0,9 LU против +4,6 LU между окнами референса. Welch моносуммы, 1 с, 2–4 кГц в симе −43,16 → −43,23 дБ, на референсе −35,51 → −26,40 дБ. В симе 25–250 Гц −47,75 → −35,02 дБ. Изменения камеры, посторонние звуки, обработка и неизвестные режимы исключают прямой расчёт усиления. В BB_THREAD_STORAGE сохранены sim174806.wav, ref174806.wav, D30KU-174806.png, chirp-1.wav и chirp-2.wav.

Следующая проба — выделить нарастающий тон раскрутки в кабине до МГ, не усиливая весь низ. Отдельно локализовать чирп. Исходные WAV и XML при анализе не менялись.

## LIVE MIXER · 13.12.2026 17:08 MSK · регулировка ВСУ проверена в MSFS

17:31 MSK. Пользователь выбрал ВСУ 20% для кабины, что соответствует Output 17 на установившемся режиме. В постоянный XML пока не перенесено. Ползунки действуют только внутри, согласно ViewPoint. При воспламенении слышен лишь короткий чирп, отдельный звук неразличим. Все три inside_ignition WAV по 7 с, 48 кГц, моно PCM16, RMS −29,8 dBFS, максимум RMS окна 100 мс на 3,2 с. Воспроизведение события Start → On в симуляторе не подтверждено. В пробе B чирп сохранялся при нулевом Output воспламенения №1. Следующий шаг — сопоставить запись запуска из кабины с референсом и телеметрией.

17:14 MSK. Пользователь слышит изменение громкости ВСУ при перемещении ползунка. Разовое чтение 39 значений без ошибок. ВСУ 99,78%, Output 8,5 из базовых 85 (10%), N2 всех двигателей около 0,05%. Стартеры 56, воспламенение 35. Это наблюдение, окончательный баланс не выбран. Каналы двигателей на слух ещё не проверены.

17:11 MSK. Проверка 1073 ссылок WAV пройдена, хеш c9a18c38… одинаков в source/output/VFS. Окно LIVE MIXER отвечает. Независимый клиент прочитал 6 входов и 33 выхода без ошибок при ВСУ 0 и N2 ≈ 0. Стартеры 56 × 3, воспламенение 35 × 3, остальные 27 уровней 0. Значения соответствуют пресету 100%. Динамическая регулировка и звук ещё не подтверждены.

Вместо фиксированной пробы MIX-01 выполнены mix-restore и mixer из SDK-Dev/live_xml.py. Проверены 33 внутренние VolumeCurve, совпадение остальных XML-узлов с SPACE-01, обратимость, пороги и интерполяция, ограничение, раздельные N2 и тестовый обмен без MSFS. TEST_LIVE + TEST_MIXER 12/12, TEST_DEV PASS. Скрытый Tk прошёл шесть пар Выкл/Вернуть, общий mute, пресет ВСУ 50%, сброс, JSON, выход. На симуляторе проверить обратную связь, 100/50/0/100 на ВСУ, сохранение высоты и плавность при пуске, различимость стартера, гула и «цика». Профиль сохранить отдельно. Запись CSV выключена.

## MIX-01 · 13.12.2026 17:03 MSK · ожидает сборки

По согласованию с пользователем оценить баланс до продолжения диагностики «цика». В SDK-Dev выполнено `python -B live_xml.py idle-restore` до 50820261…, затем `python -B live_xml.py mix-apu`. SHA256 исходника 441e40cf5a32a2635f4b3d7e1ac50688840a447811d4536ce0c4c9a7eb603f87. Только d30_apu_run_inside_rpm, семь ненулевых Output ×0,5 (85 → 42,5 на режиме). Пробный коэффициент, точное изменение воспринимаемой громкости неизвестно. TEST_LIVE 7/7 и TEST_DEV PASS. Откат `python -B live_xml.py mix-restore` и сборка по §4 с проверкой SHA 50820261… и сменой самолёта.

С места бортинженера при постоянных настройках сравнить ВСУ до пуска, различимость стартера №1, нарастание двигателя и МГ с включённой ВСУ, затем МГ без ВСУ. Отдельно отметить «цик» при EGT. Не считать исчезновение под более громким звуком доказательством устранения причины.

## ENG-02 C · 13.12.2026 16:56 MSK · сборка проверена

17:01 MSK. ENG02C-165937.csv, 12 сигналов, запись завершена. Горение №1 в 17:00:29.587 при N2 20,02%, рост EGT и int_1 через 41 мс. По N2 вход engine_body_idle с +2,481 до +3,483 с. Горение прекратилось на +14,076 с, предшествующее значение N2 около 34%. Причина остановки неизвестна. Аудио не записывалось, ждём оценку пользователя.

16:57 MSK. Сборка C проверена, check PASS (1073 ссылки WAV), SHA256 source/output/VFS совпадает с 16b90408…. Прослушивание ожидается.

Из SDK-Dev выполнено `python -B live_xml.py idle-ramp` поверх SPACE-01 50820261… (резерв ENG02-before-50820261.xml). Внутренний ignition №1 снова 35. Только d30_e1_left_inside_engine_body_idle получил две точки N2 22,5% → 0 и 23,5% → 6,096578. SHA256 source 16b9040806d4299ad3ecb425238364777bd02c58613c89392d540c7a2bf97646. TEST_LIVE 6/6, TEST_DEV PASS, diff +2 строки. Собранный пакет и VFS на 16:56 ещё B.

В ENG02B по отсчётам N2 пороги через 1,33 и 2,32 с после устойчивого горения. Neon подтвердил интервал около 1 с. При пуске №1 из кабины с прежним миксом и ВСУ отметить исчезновение, сохранение у начала движения EGT или сдвиг цика на 1–2 с. При воспламенении выше 23,5% тест не изолирует вход слоя. Откат `python -B live_xml.py idle-restore`, пересобрать по §4 MASTER RUNBOOK, сверить 50820261… и сменить самолёт.

## REF-EXT · 13.12.2026 · наружный взлёт

> Исправление от 15.12.2026. Только (1) относится к наружному пролёту. Файл (2) — запись из салона у двигателя №3, см. ACCEL-01. Не использовать (2) для вывода о внешней направленности или доплеровском сдвиге.

Hydrogen сверил архивы и карту слоёв, Neon Medium оценил спектр и стерео. Координатор проверил ключевые замеры. Вложения совпали с MP3 (1) и (2) в Исходники/Референсы (SHA256 6c3df12f… и fd06535a…). График BB_THREAD_STORAGE/REF-EXT.png. FFmpeg float32, 24 кГц, RMS стерео по 1 с, Welch моносуммы с окном 1 с.

- (1) 29–32 с пик около 2,67 кГц. На 35–38 с около 24,5% декодированных отсчётов выходят за ±1. На 42–47 с преобладает низ до 250 Гц. Не копировать перегруз или панораму, правый канал сильнее и до, и после пика.
- (2) 44–60 с тона 2317/4639 Гц, 90–110 с 2301/4603, 128–144 с 2232/4460. Дистанция, режим, обработка микрофона неизвестны. Время максимального RMS не определяет точку пролёта.
- В layers.json и FILE_MAP.csv семейство X*24 соответствует compressor_whine_takeoff, X*14 — exhaust_roar_high, X*2T — turbulent_rasp и broadband_bed (последний у №1 и №3). Контроль №1 в двух ZIP показал байтовое совпадение трёх исходников. В WAV свиста №1 тона 2314/4628 Гц, высоту оставить. Полоса 9745–9755 Гц в roar_high примерно на 95 дБ ниже общей мощности, оснований для фильтра нет.
- В исходных XBAN2T/XBBN2T/XBCN2T из 56076 есть DC около −0,004 и отсчёты на пределе PCM. В пяти готовых WAV rasp/bed предел не достигнут, абсолютная величина DC ≤0,00002. Это не исключает остаточных искажений. Оригиналы не заменять.
- Предложение после ENG-02 — сравнить в DEV наружный звук сбоку и за самолётом на одном режиме и расстоянии. Если сзади преобладает среднечастотный хрип, изолировать вклад rasp изменением только его уровня. Доля энергии полос отдельного слоя не равна доле в миксе. WAV и XML для REF-EXT не менялись.

## Баланс ВСУ и двигателей · 13.12.2026 16:36 MSK

Пользователь слышит в кабине преобладание ВСУ над двигателями. Референс с места бортинженера, SHA256 882211eb062f0c0b81f3acb3a3c1cbf77d1296b5d5805d73beaefe259683ed82. FFmpeg ebur128, стерео 48 кГц, отдельное интегральное измерение каждого окна. 0–35 с −14,8 LUFS, затишье 35–39 с −18,9, 55–65 с −9,1, 85–120 и 100–124 с −10,2. Поздний участок на 4,6 LU громче начального. В полосе 2–4 кГц с 0–35 до 100–124 с рост ≈9,1 дБ (моно 24 кГц, Welch 1 с). С 45 с видны восходящие тона, поэтому 40–58 с не считать чистым фоном. График в BB_THREAD_STORAGE/D30KU-reference.png.

Нет изолированного канала ВСУ или отметок N2. Разность общего микса не задаёт индивидуальный gain. В DEV при 99% ВСУ Output 85 без FullScaleDistance, у каждого engine_body_idle при N2 59,9% Output 10,36 и FullScaleDistance 8. Сами WAV имеют RMS −23,0 и −20,3 dBFS соответственно. После ENG-02 сравнить общий микс из одной точки при одинаковой громкости, сначала с ВСУ, затем с работающим двигателем. Первой отдельной пробой оценить снижение только внутренней ВСУ. Настройки не изменены.

## ENG-02 B · 13.12.2026 13:48 MSK

Уточнение пользователя для ENG-02 B — длительность «цика» на слух 0,3–0,5 с. При разборе учитывать весь переход, включая затухание NonCombustion и вход рабочих слоёв. FadeOutTime 0,25 с у обоих типов событий не определяет длительность артефакта. Для измерения нужен аудиофрагмент.

16:48:19–16:50:00 MSK. Пользователь слышал «цик» в кабине при начале рывка стрелки температуры и пояснил задержку пуска поздним открытием крана. В B с нулевой кривой внутреннего ignition №1 симптом сохранился. Время звука и EGT не записывались. Камера 2, master_cut 0, eng_mix 1, GPU отсутствовал, ВСУ работала. BB_THREAD_STORAGE/ENG02B-164819.csv, 3400 отсчётов на сигнал. Запись остановлена по команде пользователя.

В 16:49:11 краткий импульс горения при N2 ~25,45% и сброс N2. В 16:49:32,255 устойчивое горение при N2 ~21,2%, в следующей группе данных int_1 вырос с 0 до 0,523. starter_cutout_int был нулевым во всех отсчётах. Hydrogen независимо проверил последовательность. Временные метки относятся к приёму данных. Не установлено, при каком из двух переходов был «цик».

16:50:27 MSK. ignition-restore вернул исходник SPACE-01 50820261…, diff с b1c6e5d пуст, 1073 ссылки проверены. Сборка и VFS остаются B до пересборки. В модели стрелка EGT №1 использует L:T154X_sim_custom_gauges_eng_egt_1_new, прямой привязки в sound.xml нет. Для следующей пробы подготовлен ENG02C_rec.py с чтением этой переменной, проверен только синтаксис. Предложение C — проверить отдельно плавное включение engine_body_idle №1 на фоне восстановленного ignition.

16:44 MSK. В новой сессии проверены VFS SHA256 fbb417d8… и обе точки Output=0 внутри №1. Повторный check PASS 1073. При проверке перед пуском двигатели и ВСУ выключены, GPU present=1. Прослушивание B ожидается.

16:37 MSK. Пользователь уточнил исходный симптом при воспламенении. Короткий «цик» слышен в кабине, на внешней камере отсутствует. Это наблюдение до контрольного пуска B. Проекция VFS пока недоступна, применение B в симуляторе не подтверждено.

Резервная копия BB_THREAD_STORAGE/ENG02-before-50820261.xml совпала с SPACE-01. В DEV source применён live_xml.py ignition-mute. Только d30_e1_left_inside_ignition, Output 35 → 0 при master_cut=0. SHA256 fbb417d8368de169f555582a3f5ab079884217ee9d26b998202eb6cb8306f133. Проверены 1073 ссылки WAV, TEST_DEV и 5 тестов TEST_LIVE, включая побайтовый откат на копии. Сборка и прослушивание OPEN. Откат через ignition-restore и повторную сборку.

16:30:47 MSK. Исходник и собранный XML совпали по SHA256 fbb417d8…, check PASS 1073. MSFS был закрыт, VFS проверить не удалось. Hydrogen подтвердил единственное изменение относительно b1c6e5d. Новый процесс MSFS запущен в 16:32:10. В BB_THREAD_STORAGE подготовлен ENG02B_rec.py для покадровой телеметрии SimConnect, проверен синтаксис. Время получения данных клиентом не измеряет акустическую задержку.

16:33 MSK. Neon Medium и координатор независимо проверили начало WAV №1. За первые 5 мс пик ignition равен 0, engine_body_idle ≈ 0,299 полной шкалы, low_frequency_bed ≈ 0,182. При N2 20,96% расчётные Output двух рабочих слоёв 4,27 и 0,70. Возможный резкий вход рабочего гула требует отдельной пробы, эти измерения не подтверждают слышимый артефакт в MSFS.

## ENG-01 / ENG-02 · 13.12.2026 13:34–13:46 MSK

DEV 0.5.5 SPACE-01, MSFS 1.9.36.0, SDK 1.8.2, Ту-154М 0.10.0. Перед тестом source/output/VFS 50820261…, check PASS 1073. SimConnect только чтение, 39 полей, 698 отсчётов примерно раз в секунду. BB_THREAD_STORAGE/ENG01-133417.csv, SHA256 2e73ac1c5a452c67cb3428af6dbe3b4fd0bff16c18d7fa45e17744f4ffaeb64d. ВСУ работала, GPU present=0 на старте, микшер неизвестен.

| Двигатель | Первое горение и ненулевой внутренний уровень | N2 | Прослушивание |
|---|---|---|---|
| 1 | 13:38:50 | 20,96% | Громкий короткий призвук на долю секунды при воспламенении |
| 2 | 13:44:10 | 22,08% | Сходный «цик». Ранее в 13:43:48 N2 с 25,56% упал до 0,08% при активном стартере |
| 3 | 13:45:11 | 21,12% | Пользователь указал внутренний вид. CAMERA STATE изменился с 2 на 5 в 13:45:08. Расхождение не объяснено. Наличие призвука не подтверждено |

Две ранние раскрутки №3 до ~26% прошли без зарегистрированного горения. На 13:46:06 N2 59,87 / 59,87 / 59,95%. Пользователь предварительно удовлетворён локализацией. ВСУ преобладает над стартером, учесть при сведении. Позиции не меняли.

ENG-02 открыт. Внутренние ignition WAV трёх двигателей идентичны, начало плавное. В момент появления горения одновременно открывается рабочий гул при уже ненулевой кривой громкости. 38 внутренних слоёв имеют общую точку (0, 0.73, 17.9), стартер и воспламенение используют EngineIndex. Причина призвука не доказана. Следующая предлагаемая проба — отключить только внутренний ignition №1 в DEV и повторить при тех же условиях, затем восстановить и сравнить. Звук в CSV не записывался.

## ВСУ · 13.12.2026 13:18–13:22 MSK

DEV 0.5.5 LIVE-01, MSFS 1.9.36.0, SDK 1.8.2, Ту-154М 0.10.0. check PASS 1073, source/output/VFS SHA256 825b9aeb… . Оба рабочих WAV в VFS совпали с samples. Лог BB_THREAD_STORAGE/APU01-131803.csv, интервал около 1 с.

Обороты ВСУ по custom RPM 0 → 99,37 → 0,0077%. Камеры 2 → 5 → 2 переключали int/ext на установившемся режиме. С 13:21:19 снижение оборотов, в 13:22:24 оба канала выключены. master_cut 0, N2 практически нулевые. GPU present перешёл 1 → 0 при разгоне. Уровни микшера неизвестны. Разгон и останов снаружи отдельно не проверялись.

Пользователь не отметил претензий к пуску, работе или остановке в этом цикле. SPACE-01 открыт. В обоих видах ВСУ слышна из центра самолёта. В обоих событиях отсутствуют PositionX/Y/Z и FullScaleDistance. Кандидат для проверки положения — зона створок ВСУ в модели x0_TU154M_2024_ext.gltf, узлы 107 и 109 анимации XP_tu154b2_custom_anim_apu_doors. Это ориентир, точка акустического излучения ещё не проверена. XML и WAV не менялись.

## SPACE-01 · 13.12.2026 13:27 MSK

DEV source 50820261… . У двух событий ВСУ добавлены только PositionX/Y/Z = 0/0/-13.65. Продольные координаты узлов 107 и 109 с учётом родителей 157 и 529 равны −13,479 и −13,819 м. Взята середина по Z, X и Y обнулены для пробы. Резервная копия BB_THREAD_STORAGE/SPACE01-before-825b9aeb.xml совпадает с LIVE-01. TEST_DEV и 4 теста TEST_LIVE прошли, включая обратимость на копии. Проверено 1073 ссылки WAV в источнике. Сборка, VFS и оценка направления из кабины и снаружи OPEN.

13:29:26 MSK. После Build and Mount без Clean All исходник и сборка совпали (50820261…), check PASS 1073. Проекция VFS пока показывает прежний XML 825b9aeb… . Следующий шаг — обновить проекцию и сверить SHA до смены самолёта.

13:30:04 MSK. После Stop → Start VFS Projector все три SHA256 совпали (50820261…). В проекции оба события ВСУ имеют PositionZ=-13.65. check PASS 1073. Остались смена самолёта и проверка направления на слух.

13:33 MSK. VERIFIED IN SIM для направления ВСУ. Пользователь подтвердил, что в кабине и снаружи звук локализован в хвостовой части. Громкость и затухание по расстоянию в этом тесте не оценивались.

## LIVE-01 · 13.12.2026 MSK

13:00–13:01. На baseline, GPU present/loop 1/1, master_cut 0. SimConnect подтвердил 100→50→0→100% уровня и сброс. Время обратного чтения 32.7–47.0 мс, задержка звука неизвестна. Отдельный процесс прочитал 50% после отключения клиента, затем reset подтверждён на 100%.

13:02. TEST_LIVE и TEST_DEV прошли. В DEV source применён прототип GPU 09, 1073 ссылки WAV проверены. Сборка, VFS и акустика прототипа OPEN.

13:05:27. check PASS 1073, SHA256 VFS = output = source 825b9aeb… . Уровень 100→0% при present/loop 1/1, master_cut 0. Обратное чтение 32.9 мс, новый клиент подтвердил 0%. Пользователь подтвердил исчезновение звука без пересборки.

13:05:56. Уровень 0→50%, обратное чтение 27.2 мс, новый клиент подтвердил 50%. GPU present/loop 1/1, master_cut 0. Пользователь подтвердил возврат звука.

13:06:31. Профиль 50% сохранён. reset 50→100%, обратное чтение 30.0 мс, новый клиент подтвердил 100%. VFS без изменений, present/loop 1/1, master_cut 0. Различимость уровней на слух OPEN.

13:07:26–13:08:12 MSK. VERIFIED IN SIM для рабочего цикла GPU 09. Три цикла 0→50→100%, по 5 с, без пересборки. Пользователь различил все три уровня. Обратное чтение 27.2–38.3 мс, акустическая задержка не измерялась. Present/loop 1/1, master_cut 0. Новый клиент подтвердил 100%. Лог BB_THREAD_STORAGE/LIVE01-cycle-20261213-130726.jsonl.

13:09:07–13:10:06 MSK. LIVE01-camera-1309.csv в BB_THREAD_STORAGE, 59 отсчётов. Загруженный профиль 50% сохранялся при камере 2→5→2. Пять отсчётов present=0 с 13:09:44 по 13:09:48, затем 1. Во всём логе loop=1 и master_cut=0. Пользователь слышал гул в кабине и снаружи, подтвердил отключение и включение. Сброс 100% подтверждён.

13:11 MSK. Первое программное перемещение скрытого ползунка не сработало. После привязки к изменению значения повторный тест Tk с реальным SimConnect прошёл. Ползунок 100→50, сохранение JSON, сброс 100, загрузка 50, сброс 100. Отдельный клиент подтвердил 100. Панель запущена. Полный рестарт MSFS и master_cut=1 не проверялись.

13:13 MSK. Пользователь вручную проверил ползунок панели и подтвердил работу в симуляторе. Контрольное чтение SimConnect после проверки — уровень 100%, present/loop 1/1, master_cut 0. VERIFIED IN SIM для рабочего гула GPU 09.

## DEV-01

13.12.2026, MSK. MSFS 1.9.36.0, SDK 1.8.2 (2634044), tu154m-fs-native 0.10.0, DEV 0.5.5. Точные SHA256 и способ возврата к baseline — в [ASTRA-STATE.md](ASTRA-STATE.md).

| Этап | Наблюдение | Статус |
|---|---|---|
| DEV-01a | check прошёл по 1073 ссылкам WAV. Исходный и собранный XML совпали. Резервная копия совпала с релизом 0.5.4. | VERIFIED ON DISK |
| DEV-01b | 12:04 MSK. На снимке MountPoints только tu154m-fs-native и zzz-tu154m-aeroflot-ra-85760. DEV и release не видны. Повторный check прошёл. Источник XML в VFS неизвестен. | OPEN |
| DEV-01b | 12:07 MSK. Console DEV, 20.44 с, 2 skipped / 0 done / 0 failed. Reloading assets. После операции check PASS, XML mute сохранён. MountPoints после операции ещё не проверены. | OPEN |
| DEV-01b mount | 12:09 MSK. На снимке MountPoints с фильтром tu154 видны ливрея, tu154m-fs-native и zz-tu154m-d30ku-sound-dev. Release отсутствует. Источник XML ещё не установлен. | VERIFIED IN SIM |
| DEV-01c | 11:57:20 SimConnect 30/30, GPU present/work/loop 0/0/0, камера 32, N2 28.0629 ×3, ВСУ 0. Условия для A/B не подтверждены. | OPEN |
| DEV-01b XML | 12:11 MSK. VFSProjection дважды вернул SHA256 штатного XML 0AA88E03… вместо DEV CB4BE016… . GPU 09 Output 100 вместо 0. Все 94 дополнительных WAV совпали с DEV по SHA256. | OPEN |
| DEV-01c | 12:11 MSK. Проба mute не представлена в проекции, A/B отложена. | BLOCKED |
| DEV-01b | 12:14 MSK. Reorder Tool, DEV −325 THIRDPARTY, самолёт −320 COMMUNITY, ливрея −315 COMMUNITY. | VERIFIED IN SIM |
| DEV-01a | 12:14 MSK. DEV definition переведён на CUSTOM_SIMOBJECTS_PATCH. TEST_DEV прошёл. check выявил прежнюю категорию в собранном manifest. Требуется Build and Mount. | BLOCKED |
| DEV-01a | 12:17:10 MSK. CUSTOM_SIMOBJECTS_PATCH в manifest, check PASS 1073 ссылки WAV, backup без изменений. | VERIFIED ON DISK |
| DEV-01b | 12:17:10 MSK. VFSProjection XML = DEV output = source по SHA256 CB4BE016… . Все три GPU VolumeCurve обнулены. | VERIFIED IN SIM |
| DEV-01c | 12:17:20 MSK. SimConnect 30/30, GPU 0/0/0, camera 32, N2 28.0629 ×3, combustion 0 ×3, APU custom 0. Ожидается подключение GPU. | OPEN |
| DEV-01d | Минимальная перезагрузка после успешной сборки не установлена. | NOT TESTED |
| DEV-01c A | 12:21:08–11 MSK. Пользователь не слышит GPU. Проекция CB4BE016… . Три отсчёта GPU 1/1/1, master_cut 0, external available/on 1/0, камера 2, ВСУ 0, N2 <0.001%. Отдельные оценки видов и уровни микшера неизвестны. | VERIFIED IN SIM |
| DEV-01c B | 12:21:20 MSK. restore после сверки diff. SHA256 исходника совпал с Baseline/sound.xml 365ECEDA… . Сборка и прослушивание B ожидаются. | OPEN |
| DEV-01c B | 12:23:25–27 MSK. После Build and Mount тишина, GPU 1/1/1 ×3, master_cut 0, камера 2, ВСУ 0, N2 ≈0. check FAIL, output и VFS с mute, layout 869264 вместо 853452. Невалидная проба B. | BLOCKED |
| DEV-01a/b B | 12:42 MSK после перезапуска MSFS. check PASS 1073, SHA256 source = output = VFS = baseline 365ECEDA… . GPU 09 привязан к present, Output 25, FadeOutTime 1.5. | VERIFIED IN SIM |
| DEV-01c/d, GPU-01 | 12:42:35–51 MSK. По сообщению пользователя звук остаётся после отключения. Пять отсчётов present/work/loop 0/1/1, external available/on 1/0, master_cut 0, камера 2, ВСУ 0, N2 ≈0. Сам переход не записан. Загруженный аудиодвижком XML неизвестен. | OPEN |
| DEV-01c B | 12:46:36–39 MSK. После перезагрузки самолёта пользователь подтвердил включение и выключение звука. Процесс MSFS с 12:32:57. SHA baseline совпал в VFS и сборке. GPU 1/1/1 ×3, камера 2, master_cut 0, ВСУ 0, N2 <0.01%. Само выключение не попало в замер. | VERIFIED IN SIM |
| DEV-01c A2 | 12:46:48 MSK. Повторный mute только в source. SHA исходника и backup совпали с первой пробой. Ожидается сборка без смены самолёта. | OPEN |
| DEV-01c A2 | 12:47:45–48 MSK. Звук есть, GPU 1/1/1 ×3, камера 2. VFS и output 365ECEDA…, source CB4BE016…, check FAIL. Метка source новее SDK Copy, layout предшествует пробе. Применение mute не проверено. | BLOCKED |
| DEV-01c/d A2 | 12:49:44–46 MSK. После полной пересборки check PASS 1073, SHA VFS = output = source CB4BE016… . GPU 09/10/11 Output 0/0, по одной ссылке на WAV, WAV совпали с DEV. GPU 1/1/1 ×3, master_cut 0, камера 2, ВСУ 0. Пользователь по-прежнему слышит звук. | OPEN |
| DEV-01d A2 | 12:50:08–12:51:14 MSK. DEV01-A2-20261213-125007.csv, 67 отсчётов. Present 1→0→1, 22 отсчёта 0 с 12:50:32 по 12:50:53. Work и loop всё время 1, камера 2. Пользователь подтвердил выключение и возврат звука, VFS CB4BE016… . Повторное подключение GPU не обеспечило тишину. | OPEN |
| DEV-01c/d A2 | 12:53:22–24 MSK. Тишина по сообщению пользователя после смены самолёта без рестарта MSFS. Три отсчёта GPU 1/1/1, master_cut 0, камера 2, ВСУ 0, N2 0.143→0.117%. check PASS 1073, SHA mute совпадает в source, output и VFS. | VERIFIED IN SIM |
| DEV-01c B2 | 12:53:34 MSK. Финальный restore, source = baseline 365ECEDA…, время обновлено. Сборка и звук ожидают проверки. | OPEN |
| DEV-01c B2 | 12:56:34–37 MSK. После обратной сборки и смены самолёта пользователь подтвердил штатную работу. GPU 1/1/1 ×3, master_cut 0, камера 2, ВСУ 0, N2 0.312→0.255%. Источник, сборка, VFS и baseline совпали по SHA256 365ECEDA… . check PASS 1073. | VERIFIED IN SIM |

## Итог DEV-01

Цикл A/B/A2/B2 завершён. Оценку слышимости дал пользователь. В процессе MSFS с 12:32:57 смена самолёта применила mute A2, переподключение GPU без смены самолёта не помогло. Финальный restore проверен. Уровни микшера и относительная громкость по видам не измерялись. Последний замер зафиксировал включённый GPU, сам переход B2 в телеметрии не записан.
