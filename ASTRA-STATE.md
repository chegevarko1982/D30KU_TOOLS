# Tu154M · Двигатели · 13.12.2026 MSK

15.12.2026 14:44 MSK. Принят и перенесён в Wwise и DEV source All [фильтр закрытой двери](EngineAcousticV2/DOOR-filter-closed.wav) поверх DOOR-01 path. PCK `ac6b634e…`, XML прежний `421d8fad…`, 76 медиа. При закрытии у БИ фильтруются свист и ВСУ, в салоне РАП. Гул и открытая ветка без изменений. `python -B door_filter_preview.py --verify` подтвердил точное совпадение PCM двух записей. Откат DEV к path через `python -B wwise_current.py PATH`. В Packages ещё GPU V4. Требуются Build and Mount, обновление VFS и проверка в MSFS. См. §13 RUNBOOK.

15.12.2026 13:51 MSK. Пользователь выбрал **DOOR-01 path**, +3 дБ только к звуку через открытую дверь ([эталон](EngineAcousticV2/DOOR-01-plus3dB-path.wav)). В Wwise и DEV source All PCK `98030a0b…`, XML прежний `421d8fad…`, 76 медиа. Архив предыдущего DOOR-01 `58ec28eb…`, откат DEV через `python -B wwise_current.py DOOR01`. Проверены пересборка и сэмплы. Packages остаётся GPU V4, проекция недоступна, MSFS не проверен. Вклад LPF и расчёт сплошной двери см. TEST-FLIGHT. Фильтры не менялись.

15.12.2026 13:01 MSK. Пользователь одобрил **DOOR-01** (двусторонний акустический барьер двери кабины пилотов, стратегия A — Dual-Path Bulkhead Crossfade) — продвинут в `Wwise03-R1B-Long2x` и DEV `PackageSources/Audio` — VERIFIED ON DISK, NOT TESTED IN SIM. Прежний SPACE-02 заархивирован в `Long2x-Rollback/Wwise03-R1B-Long2x-SPACE02` (`sound.xml` `6ba99512…`, PCK `a9ea2bfc…`); откат: `python -B wwise_current.py SPACE02` (или `ACCEL02` / `GPUV4`). 0 изменений WAV и 0 новых слотов медиа (**76/200 медиа**, дедупликация 60 Open-клонов через `FlightSim.mediaid`, Virtual Voice `BelowThresholdBehavior=2` / `Play from elapsed time`). 19 Events (`16` внутри `MaxAttenuation="45"`, `3` наружных GPU `100`), 18 RTPC (+`D30KU_COCKPIT_DOOR` от `L:T154_anim_cockpit_door`, `RTPCRamping=2`, `0.18/0.18 с`, мёртвая зона ручки `−0.8..+0.10`, плавное открытие `+0.10..+1.00`, 10 ShareSet перегородки на `Z=+17.59 м`). Активный DEV (`DEV source All`): `sound.xml` `421d8fad…` (821254 Б, ровно +16 строк `D30KU_COCKPIT_DOOR`), `D30KU_Tu154M.PC.PCK` `58ec28eb…` (13421710 Б). Демо: `EngineAcousticV2/DOOR-01-cockpit-FE.wav`, `DOOR-01-cabin-check.wav`, `DOOR-01-walk-through-door.wav`, `DOOR-01-graph.png` (БИ закрыта Δ=0.000 дБ к SPACE-02, открытие БИ: ВСУ +5.49 / свист +5.0 / гул +2.0 / РАП 0.00 дБ; салон у двери: РАП +4.31 / двиг.+ВСУ 0.00 дБ; хвост: 0.000 дБ инвариант). `TU154M_2024_ext.xml` (`af3caacd…`) и `Packages/` не тронуты. `wwise_current.py test`, `rebuild-test` (`58ec28eb…`) и `wwise03_check.py --self-test` (13/13) PASS. См. §13.

15.12.2026 07:18 MSK. Реализована и продвинута пространственная модель кабины→салона→хвоста **SPACE-02** для двигателей (E1/E2/E3), ВСУ и РАП (GPU) в `Wwise03-R1B-Long2x` и DEV `PackageSources/Audio` — VERIFIED ON DISK, NOT TESTED IN SIM. Прежний ACCEL-02 заархивирован в `Long2x-Rollback/Wwise03-R1B-Long2x-ACCEL02` (`sound.xml` `a899f2d4…`, PCK `d5e40fb9…`; откат: `python -B wwise_current.py ACCEL02` или `GPUV4`). 0 изменений WAV (все 76/200 медиа побайтно идентичны ACCEL-02). Добавлены 4 ShareSet затухания 45 м в `Attenuations/D30KU_Tu154M.wwu` (`d30ku_inside_eng_air_45m`, `d30ku_inside_eng_body_45m`, `d30ku_inside_apu_45m`, `d30ku_inside_gpu_45m`: `VolumeDry` + `LowPassFilter` + `Spread`), все 16 внутренних событий получили `MaxAttenuation="45"` (наружный GPU 100 м не тронут), место БИ `(0, 0.76, +18.19 м)` скомпенсировано до `0.00 дБ` к ACCEL-02/GPU V4; обновлены координаты `sound.xml` (`e2` Z=−18.2, `apu` Z=−19.5, `gpu_v4_*_inside` `1.72, −2.98, +19.22`). Активный DEV (`DEV source All`): `sound.xml` `6ba99512…` (819894 Б), `D30KU_Tu154M.PC.PCK` `a9ea2bfc…` (13313606 Б). `TU154M_2024_ext.xml` (`af3caacd…`) и `Packages/` не тронуты. `wwise_current.py test` (`All↔ACCEL02↔GPUV4…`), `rebuild-test` (`a9ea2bfc…`) и `wwise03_check.py --self-test` (11/11) PASS. См. §13.

15.12.2026 06:59 MSK. Пользователь одобрил ACCEL-02 — продвинут в рабочий проект `Wwise03-R1B-Long2x` и DEV `PackageSources/Audio` — VERIFIED ON DISK, NOT TESTED IN SIM. Прежний Long2x + GPU V4 (`3e3b200`) заархивирован в `Long2x-Rollback/Wwise03-R1B-Long2x-GPUV4` (`sound.xml` `a878738e…`, PCK `2c3a1b89…`); откат: `python -B wwise_current.py GPUV4`. В `Wwise03-R1B-Long2x` обновлены `Originals/SFX` (76 WAV: 31 V4 + 45 ACCEL-02, удалены 30 legacy high-power WAV), `.wwu`, `FlightSim.mediaid` (76 SFX), `ACCEL-02.json` и `Stage` (`sound.xml` `a899f2d4…`, 819736 Б; `D30KU_Tu154M.PC.PCK` `d5e40fb9…`, 13312493 Б; 19 Events, 17 RTPC). `TU154M_2024_ext.xml` (GPU V4 RPN) и `Packages/` не тронуты. `wwise_current.py status` → `DEV source All`, `wwise_current.py test` (вкл. `All↔GPUV4`), `wwise_current.py rebuild-test` (76 медиа, `d5e40fb9…`) и `wwise03_check.py --self-test` (11/11) PASS. Следующий шаг — Build and Mount, Projector Stop → Start, `dev_project.py check`, смена самолёта и проверка разгона в симе. См. §13.

15.12.2026 06:46 MSK. ACCEL-02 · VERIFIED ON DISK (кандидат в `BB_THREAD_STORAGE\ACCEL-02-candidate`), прослушивание и перенос в DEV OPEN. Собрана независимая 3-двигательная акустика разгона (МГ → взлётный) в `accel02_build.py` поверх `Wwise03-R1B-Long2x`: 76/200 медиа (31 сохранённое V4 + 45 новых моно 48 кГц PCM16, max peak −2.62 dBFS; удалены 33 устаревших high-power слоя / 30 WAV), 19 Events, 17 RTPC (`SIMVAR_TURB_ENG_N1_{1,2,3}` с `RTPCRamping=2`, `FilterTimeUp=0.25 с`, `FilterTimeDown=0.42 с`; `N2_{1,2,3}` без сглаживания; запуск и МГ ≤60.6% сохранены побайтно). Кандидат: `Stage/sound.xml` (`a899f2d4…`, +3 строки `TURB ENG N1` vs V4), `Stage/D30KU_Tu154M.PC.PCK` (`d5e40fb9…`, 13312493 Б). Офлайн-демо (`accel02_demo.py`): `EngineAcousticV2/ACCEL-02-sweep-AB.wav`, `ACCEL-02-async-3eng.wav`, `ACCEL-02-engines-E1-E2-E3.wav`, `ACCEL-02-graph.png` — МГ Δ=0.000 дБ к V4, спад 0.00 дБ (устранён провал −21.7/−60.0/−20.6 дБ), плавный рост +8.3 дБ, S-канал №2 −2.9…−4.8 дБ, независимость двигателей 0.000000. `accel02_check.py --check-audition --rebuild-test` PASS (0 ошибок, детерминированная пересборка совпала побайтно). Активный Long2x + GPU V4 (`3e3b200`) и DEV `PackageSources/Audio` не тронуты (`DEV source All`, `dev_project.py check` PASS 1022 WAV). См. §13.

15.12.2026 06:17 MSK. ACCEL-01 · VERIFIED ON DISK, прослушивание OPEN. MP3 fd06535a… — пассажир правого борта напротив №3 (поправка REF-EXT №2). В `engine_accel.py` подготовлены 15 пар циклов гула и свиста, демо в `EngineAcousticV2/ACCEL-01-*.wav`. Сравнение в BB_THREAD_STORAGE/ACCEL-01-AB.wav, запись 00:00 и синтез 00:33. Только офлайн, частоты в Гц, привязка к N1/N2 и перенос в Wwise ещё не проверены. Активен Long2x + GPU V4 из 3e3b200, DEV source All, check PASS. См. §13.

14.12.2026 23:10 MSK. Пользователь принял GPU V4 («Все работает») — VERIFIED IN SIM. `dev_project.py check` PASS (1022 WAV); SHA256 `sound.xml` (`a878738e…`, 819436 Б), `D30KU_Tu154M.PC.PCK` (`2c3a1b89…`, 11504585 Б) и `TU154M_2024_ext.xml` (`af3caacd…`, 146044 Б) совпали в DEV source, `Packages` и `VFSProjection`. Нативный ModelBehavior RPN `ASOBO_GT_Update` запускает GPU в IDLE по умолчанию, плавно переводит IDLE↔RAMP↔RUN при включении/выключении РАП и реагирует на нагрузку потребителей Ту-154М. Рабочий проект `Wwise03-R1B-Long2x` (61/200 медиа, 19 Events, 14 RTPC; 51 WAV и 54 объекта двигателей/ВСУ без изменений). Откат к `2ae2d9c`: `python -B wwise_current.py Long2xM2dB`. См. §13.

14.12.2026 23:04 MSK. GPU V4 откалиброван для слышимого холостого хода на спавне и бесшовных переходов IDLE↔RAMP↔RUN, логика перенесена на нативный ModelBehavior RPN `<Update>` в `PackageSources/Model/TU154M_2024_ext.xml` (`af3caacd…`, `Tu154MModelCopy`, без HTML/JS `VCockpit` и без автоотключения; подтверждена работа RPN в MSFS `HEARTBEAT` ~28 Гц). 51 WAV и 54 объекта двигателей/ВСУ не тронуты. Калибровка GPU: Inside base `−7.5 дБ` + `idle_loop +6.5 дБ` (IDLE `−30.59`, RUN light `−27.96`, med `−24.89`, heavy `−20.94 dBFS`, Peak `−9.35 dBFS`); Outside base `−5.5 дБ` + `idle_loop +9.5 дБ` (IDLE `−25.01`, RUN light `−20.21`, heavy `−13.77 dBFS`, Peak `−1.13 dBFS`); 4 ramp WAV пересобраны с линейным наклоном в дБ (`+6.5↔0` / `+9.5↔0 дБ`, на `out_ramp_up` применена компенсация `−2.81 / +2.81 дБ` для запаса пика `−1.55 dBFS`). Новый PCK в DEV source и `Wwise03-R1B-Long2x/Stage`: `2c3a1b89…` (11504585 Б), XML `a878738e…` без изменений. `wwise03_check.py`, `wwise_current.py test`, `rebuild-test`, `test_gpu_v4_rpn.py` PASS. Демо обновлены: `EngineAcousticV2/GPU-V4-preview.wav`, `GPU-V4-graph.png`. Следующий шаг — Build and Mount, Projector Stop → Start и проверка IDLE→RAP→нагрузка в симе. См. §13.

14.12.2026 22:34 MSK. Реализован GPU V4 (на базе принятой модели GPU Acoustic V3 из `90dd72d`) в `Wwise03-R1B-Long2x` + in-sim HTML/JS прибор `D30KU_GPU_Logic` (автоотключение GPU при спавне + конечный автомат `OFF→IDLE↔RAMP_UP→RUN↔RAMP_DOWN→IDLE→OFF` + оценка электрической нагрузки и кратковременная просадка оборотов дизеля). 51 WAV двигателей/ВСУ без изменений; добавлены 10 WAV GPU (61/200 слотов Wwise Trial, 19 Events, 14 RTPC). В `sound.xml` 3 legacy-записи GPU заменены на 6 Wwise-событий (Inside 2D stereo V3 −9 дБ, Outside 3D 100 м −6 дБ); добавлены `Panel/panel.cfg` и `HtmlUI/D30KU_GPU_Logic/` в `zz-tu154m-d30ku-sound-dev.xml`. DEV source и `Wwise03-R1B-Long2x/Stage`: PCK `b8472d56…` (11514143 Б), XML `a878738e…`. `wwise03_check.py` PASS, `wwise_current.py test` и `rebuild-test` PASS, `node test_gpu_v4_logic.js` PASS. Откат к Long2xM2dB (`3c7eaf88…`): `python -B wwise_current.py Long2xM2dB`. Демо: `EngineAcousticV2/GPU-V4-preview.wav`, `GPU-V4-graph.png`. Следующий шаг — Build and Mount, Projector Stop → Start, `dev_project.py check` и проверка в симе. См. §13.

14.12.2026 22:08 MSK. Пользователь принял правки Long2x (−2.0 дБ пик свиста на N2=50.5% + +4.0 дБ воспламенение и гул МГ для E1/E2/E3) — VERIFIED IN SIM. `dev_project.py check` PASS (1025 WAV), SHA256 `sound.xml` (`15649045…`, 817512 Б) и `D30KU_Tu154M.PC.PCK` (`3c7eaf88…`, 8551140 Б) совпали в DEV source, Packages и VFSProjection. Рабочий проект `Wwise03-R1B-Long2x`, откат к прежнему Long2x (`eb85c2be…`) через `python -B wwise_current.py Long2xOrig`. См. §13.

14.12.2026 21:12 MSK. Long2x обновлён для всех трёх двигателей (E1/E2/E3): пик режущего свиста компрессора на N2=50.5% снижен на −2.0 дБ (с +7.3 до +5.3 дБ, плавное масштабирование положительного горба; N2 ≤ 46% и ≥ 59.5% без изменений), базовый Volume воспламенения (`d30_e{1,2,3}_*_inside_ignition`: 1→5 дБ) и гула МГ (`e{1,2,3}_in_engine_body_idle`: 1.7→5.7 дБ) поднят на +4.0 дБ. В `D30KU_Tu154M.wwu` изменены ровно 12 объектов Sound; DATA-чанк банка побайтно идентичен `81c86b9` (51 WAV не тронут). Новый PCK в DEV source и `Wwise03-R1B-Long2x/Stage`: `3c7eaf88…` (8551140 Б), XML `15649045…`, `wwise03_check.py` PASS, `wwise_current.py test` и `rebuild-test` PASS. Прежний Long2x (`eb85c2be…`) сохранён в `Long2x-Rollback/Wwise03-R1B-Long2x-Orig` (откат: `python -B wwise_current.py Long2xOrig`). Офлайн-демо: `EngineAcousticV2/Long2x-m2dB-AB.wav`, `Long2x-m2dB-E1-E2-E3.wav`, `Long2x-m2dB-graph.png`. Следующий шаг — Build and Mount, Projector Stop → Start, сверка и прослушивание в симе. См. §13.

14.12.2026 20:57 MSK. Пользователь принял Long2x для всех трёх двигателей. В работе только Wwise03-R1B-Long2x. Проверки через wwise_current.py. Source All eb85c2be…, последняя проверка VFS показала E1 dd7178d9…. См. §13.

14.12.2026 20:51 MSK. Long2x E1/E2/E3 в DEV source eb85c2be…, проект Wwise03-R1B-Long2x. Следующий шаг — Build and Mount, Projector Stop → Start, сверка и прослушивание. См. §13.

14.12.2026 20:48 MSK. Пользователь одобрил офлайн Long2x для №1. В source Long2x, в Packages и VFS пока R1B. Ожидается Build and Mount и перезапуск Projector.

14.12.2026 20:47 MSK. E1 Long2x в DEV source dd7178d9…, пик 3.33 с против 1.67 с в демо. Нужна проверка SDK/VFS и на слух. См. §13.

14.12.2026 20:43 MSK. E1 Sharp выбран в DEV source (8296fca5…), ждём пересборку и проверку в симе. См. §13.

14.12.2026 20:40 MSK. E1 Pass в DEV source 092c1e1b…, профиль свиста только №1. SDK/VFS ожидаются. График EngineAcousticV2/E1-pass-graph.png, см. §13.

14.12.2026 20:27 MSK. R1B подтверждён в SDK и VFS. Следующий шаг — смена самолёта и прослушивание с места БИ.

14.12.2026 20:24 MSK. Выбраны B и S-канал №2 с 00:22. В DEV source R1B c6df24d0…, Wwise03-R1B. Ждём SDK/VFS, затем прослушивание с места БИ. См. §13.

14.12.2026 20:18 MSK. D1 без изменений. Офлайн ENGINE V2b и R1 для БИ, отдельные пробы S-канала №2 и затухания в EngineAcousticV2. Ждём оценки на слух. См. §13 и TEST-FLIGHT.

14.12.2026 20:10 MSK. D1 в DEV source 335e4c09…, демо START-C1b-D1.wav, прослушивание и сборка SDK ожидаются. См. §13.

14.12.2026 20:01 MSK. C1b в SDK и VFS подтверждён по SHA256. Следующий шаг — смена самолёта и прослушивание с места БИ.

14.12.2026 19:55 MSK. Пользователь выбрал C1b, слушает с места БИ. DEV source cd65a358…, Wwise03-C1b. Нужны Build and Mount, Projector Stop → Start, сверка и прослушивание. См. §13.

14.12.2026 19:51 MSK. ENGINE-C1.wav готов для сравнения B2/C1a/C1b, см. §13 и TEST-FLIGHT. DEV source B2 без изменений.

14.12.2026 19:35 MSK. PSY-01 B2. SDK check PASS (1025 WAV). SHA256 XML 15649045… и PCK 256f1bee… совпали с Wwise03-PSY-Idle/Stage.json в DEV source, сборке и VFS. Осталось проверить звук в кабине после смены самолёта.

14.12.2026 19:32 MSK. В DEV source проба B2 256f1bee… для смягчения свиста МГ в кабине. Сборка DEV и прослушивание ожидаются. См. §13 ранбука.

14.12.2026 18:55 MSK. PSY-01 B собран, check PASS 1025. XML 15649045… и PCK c3ea14d3… совпали в source/output/VFS. Осталось проверить воспроизведение.

23:13 MSK. Пользователь предпочёл B по офлайн-демо. В DEV source выбран B (c3ea14d3…), A сохранён. Нужны Build and Mount, Projector Stop → Start, проверка и прослушивание.

21:50 MSK. PSY-01. Два Wwise-проекта, A Wwise03 (233f99da…) оставлен в DEV source, B Wwise03-PSY (c3ea14d3…) готов. Один XML 15649045…. См. мастер-ранбук §11 PSY-01. Сравнение на диске PASS. В симе ещё не проверены.

21:42 MSK. WWISE-03 применён в DEV source, XML 15649045…, PCK 233f99da…, 1025 legacy WAV. 48 WAV нормализованы. Ожидается Build and Mount, Projector Stop → Start, проверка SHA и прослушивание. Проект Wwise03\FlightSim.wproj. См. мастер-ранбук WWISE-03.

21:32 MSK. WWISE-02 после нормализации собран и виден в VFS. XML b72f3081…, PCK a7619084…, ELEC-02 1477d672… совпадают в трёх местах. Wwise открыт. Следующий шаг — отключить live-правки, сменить самолёт и прослушать №1 из кабины.

21:21 MSK. WWISE-02 нормализован и пересобран — VERIFIED ON DISK, NOT TESTED IN SIM. Все 16 копий WAV в WwiseProject\Originals\SFX приведены чистым скалярным усилением (48 kHz mono PCM16, без клиппинга/EQ/компрессии) к −18.0 dBFS (Peak ≤ −2.15 dBFS): 13 циклов по RMS, 3 one-shot по active90 (starter +9.32 dB, ignition +9.01 dB, shutdown +6.10 dB). Все 17 Voice Volume в Wwise скомпенсированы вокруг 0 dB (starter +2.7 dB, итоговый уровень = +12 dB до нормализации). Оригиналы в samples/ и PackageSources\Audio\ не тронуты (16/16 SHA256 совпадают с WWISE-01-E1.json). Переконвертация через .cache_norm → новый D30KU_Tu154M.PC.PCK (2722438 B, SHA a7619084…), DEV sound.xml прежний (b72f3081…, 852103 B). Provenance: WWISE-02-NORM.json; регламент записан в RUNBOOK-Tu154M-v0.5.5-2026-12-13.md. wwise02_check.py (self-test 7/7 + DEV 1886 invariant) PASS, validate_sound=1057, бэкап before_wwise01_e0e4cbaf.xml цел. Ждём закрытия Wwise без сохранения, Build and Mount и VFS Projector Stop → Start.

19:55 MSK. Живая настройка стартера №1 в Profile and Edit на +12 dB подтверждена пользователем на слух (VERIFIED IN SIM). Собран и применён в DEV source полный комплект E1 Inside WWISE-02 — VERIFIED ON DISK, NOT TESTED IN SIM. В D30KU_Tu154M.PC.PCK (2698142 B, SHA eff391b7…) перенесены все 16 WAV E1 Inside (4 события: Starter +12 dB, eng1_combustion_start_inside +10 dB, eng1_shutdown_inside +4 dB и BlendContainer e1_inside_continuous с 14 циклами включая новый нарастающий свист компрессора на пуске/МГ N2 18→65%). Везде aircraft_player_inside_3m_spread60 (Focus=0) и дочерние шины jetwhine_inside_generic / combustion_inside_generic. DEV sound.xml SHA b72f3081… (852103 B), 1057 legacy WAV, 1886 прочих <Sound> без изменений; wwise02_check.py PASS (и self-test 7/7 PASS). Бэкап before_wwise01_e0e4cbaf.xml не тронут (e0e4cbaf…), откат: `python -B F:\D30KU_TOOLS\wwise01_apply.py restore`. Ждём закрытия Wwise без сохранения, Clean All → Build and Mount и VFS Projector Stop → Start.

19:38 MSK. WWISE-01 (E1 Inside Starter) — VERIFIED IN SIM (MSFS 2024 + Wwise 2022.1.13.8454 Profiler Profile Only, DESKTOP-EMOTLR5). VFS: dev_project.py check PASS (1072 legacy WAV), sound.xml (22eeecdb…) и D30KU_Tu154M.PC.PCK (960af1e2…, 304409 B) совпали source/output/VFS и layout.json. Profiler: SoundBanks загрузил D30KU_Tu154M по имени (296.8 KB, 1 media, 5 objects, Explicit Load ✓) гибридно с legacy aircraft_audioinput_player; Capture Log зафиксировал Play_D30KU_Tu154M_eng1_starter_inside (GO 10466) 2:56:08.853 → Fade Completed 2:56:08.896 (+43 ms) → Fade Started 2:56:28.842 (+19.99 s) → End Reached 2:56:29.258 (+20.405 s), 0 ошибок; Voices на 2:56:08.896: физический голос (не Virtual), Bus=engine_inside, Voice Volume=-5.1 dB, Total Volume=-5.2 dB (подтверждает D30KU_T154SND_ENG_MIX=1.0), LPF=0, HPF=0, Panning Volumes=-∞ / 0.0 (сдвиг в один канал из-за Focus=70 у aircraft_player_inside_3m_spread50_focus70). На слух пуск двигателя №1 в кабине почти не слышен: WAV стартера RMS −29.06 dBFS + база −5 dB (= −34.1 dBFS, на ~6.5 dB тише ELEC-02 −27.56 dBFS), Focus=70 убирает канал до −∞, а остальные слои (ignition −29.82 dBFS на legacy Output=35 ≈ −38.9 dBFS, engine_body_idle, compressor_harmonics) ещё на legacy XML. Предложен переход к WWISE-02 (все 16 слоёв E1 Inside в Wwise, aircraft_player_inside_3m_spread60 без Focus=70, ремастеринг WAV пуска/компрессора по референсу).

19:14 MSK. WWISE-01 пилот (E1 Inside Starter) применён ТОЛЬКО в DEV source — VERIFIED ON DISK, NOT TESTED IN SIM. Установлены Wwise 2022.1.13 Build 8454 и MSFS 2024 SDK WwiseSampleProject_MFS2024; в F:\D30KU_TOOLS\WwiseProject собран D30KU_Tu154M.PC.PCK (304409 B, SHA 960af1e2…, SoundBankVersion 145, Bank ID 3291513147). Событие Play_D30KU_Tu154M_eng1_starter_inside (ID 2094787533), шина jetwhine_inside_generic (ID 3840590584), затухание aircraft_player_inside_3m_spread50_focus70 (0 dB flat dry curve), RTPC D30KU_T154SND_ENG_MIX (1461956238) и SIMVAR_TURB_ENG_N2_1 (90321687), Media 975552134 (303885 B Vorbis Q9). DEV sound.xml SHA 22eeecdb… (869522 B), бэкап Baseline/before_wwise01_e0e4cbaf.xml SHA e0e4cbaf… (853682 B). wwise_check.py PASS (1901 прочих <Sound> без изменений), TEST_DEV.py PASS (обновлён допуск .pck в dev_project.py), wwise01_apply.py self-test PASS. Откат: `python -B F:\D30KU_TOOLS\wwise01_apply.py restore`. Ждём Clean All → Build and Mount и VFS Projector Stop → Start в DevMode.

18:44 MSK. WWISE-01 согласован. GitHub private main bdf4e3f подтверждён как точка возврата APU20 + ELEC-02. Пользователь сообщает о почти неслышном пуске изнутри. DEV не переключён. SDK Core 1.8.2 без Wwise Sample. Нужны образец из Help → Samples и Wwise Authoring. 16 WAV проверены в WWISE-01-E1.json. Neon ведёт схему E1 и отдельный валидатор.

18:29 MSK. APU20 собран. check PASS 1073, XML e0e4cbaf… и ELEC-02 1477d672… совпадают в source/output/VFS. Микшер закрыт. Остались смена самолёта и проверка пуска ВСУ на слух.

18:25 MSK. ELEC-02 принят на слух. WAV 1477d672… и XML c9a18c38… совпадают в source/output/VFS, check PASS 1073. Отдельная проверка снятия питания не подтверждена. Перед пусками открыть LIVE MIXER и выставить ВСУ 20%.

18:18 MSK. ELEC-02 выбран последний фрагмент, в DEV source t154_s_inverters.wav 1477d672…, пакет до пересборки B. Нужны Build and Mount, Stop → Start Projector, check и SHA WAV, затем смена самолёта. Уточнение по upstream — канал inverters связан с ВУ-1/2, ПТС отдельно. См. TEST-FLIGHT-Tu154M.md.

18:04 MSK. ELEC-01 B собран, check PASS. Хеши WAV 173f0b1c… и XML c9a18c38… совпадают в source/output/VFS. LIVE MIXER открыт. Дальше смена самолёта и прослушивание без ВСУ и с ВСУ 20%.

18:02 MSK. ELEC-01 B выбран пользователем. DEV source t154_s_inverters.wav ×2, SHA 173f0b1c…, XML микшера c9a18c38… сохранён. Ждём Build and Mount, перезапуск Projector, check и сравнение WAV source/output/VFS. Откат в журнале.

17:56 MSK. REF-START — видео 174806, два пуска №1 и №2. Воспламенение найдено в миксе обоих, источник чирпа не установлен. Дефицит нарастающего свиста при пуске. Измерения в TEST-FLIGHT-Tu154M.md. Профиль и XML без изменений.

17:31 MSK. Для кабины выбран уровень ВСУ 20%. Воспламенение неразличимо, слышен чирп. Нужна запись пуска для сравнения с референсом. Микшер регулирует только Inside. XML без изменений.

17:14 MSK. LIVE MIXER — пользователь подтвердил изменение звука ВСУ. При оборотах 99,78% Output 8,5 соответствует 10% базовой кривой. Следующий тест — пуск №1 в кабине и баланс на МГ.

17:11 MSK. LIVE MIXER запущен (PID 27500), source/output/VFS c9a18c38…, check PASS. Независимое чтение SimConnect при остановленных двигателях и ВСУ совпало с расчётом. Нужна проверка на слух после смены самолёта.

17:08 MSK. LIVE MIXER DEV в исходнике c9a18c38…, MIX-01 снята без сборки. Ждём Build and Mount и Stop → Start Projector, затем check, SHA, смена самолёта и запуск MIXER.cmd. Hydrogen — UI, Neon — анализ, оба завершили. Откат mixer-restore, см. §11.

17:03 MSK. MIX-01 в DEV source 441e40cf…, ENG-02 C снята в исходнике. Ждём Build and Mount, Stop → Start VFS Projector, check и SHA до смены самолёта. Телеметрия выключена.

17:01 MSK. ENG-02 C, пуск №1 записан, телеметрия остановлена. Ждём слуховую оценку. C остаётся активной.

16:57 MSK. ENG-02 C подтверждена в source/output/VFS 16b90408…, check PASS. Ожидается смена самолёта и готовность к записи перед пуском №1.

16:56 MSK. ENG-02 C в DEV source 16b90408…, output/VFS пока B fbb417d8…. Ждём Build and Mount, Stop → Start VFS Projector, check и SHA, затем смену самолёта. Телеметрия выключена.

16:50 MSK. ENG-02 B — «цик» остался при начале движения стрелки EGT по сообщению пользователя. Запись остановлена. Исходник восстановлен до 50820261…, output/VFS пока B fbb417d8… . См. TEST-FLIGHT-Tu154M.md. Подготовлен BB_THREAD_STORAGE/ENG02C_rec.py, не запущен. Проба C пока не применена.

16:47 MSK. ENG-02 B в VFS fbb417d8… подтверждена. Ожидается контрольный пуск №1 с покадровой телеметрией. REF-EXT завершён обоими агентами, выводы в TEST-FLIGHT-Tu154M.md. Не менять WAV до отдельной оценки наружного микса.

16:33 MSK. ENG-02 B на диске собрана, source/output fbb417d8…, check PASS 1073. Новая сессия MSFS. Проверить VFS после mount, затем запись перед первым пуском №1. Hydrogen проверил diff, Neon Medium завершил анализ WAV. Если «цик» сохранится, отдельно проверить включение engine_body_idle №1.

13:48 MSK. ENG-02 B активна только в DEV source (fbb417d8…). Приглушено до нуля только воспламенение №1 Inside. Ждём Build and Mount, Stop → Start VFS Projector, сверку SHA, смену самолёта и пуск №1 с записью. После пробы из SDK-Dev выполнить `python -B live_xml.py ignition-restore`, пересобрать и проверить возврат 50820261… в source/output/VFS.

13:46 MSK. Три двигателя на малом газе, ENG-01 предварительно удовлетворительно со слов пользователя. ENG-02 открыт — короткий «цик» при воспламенении №1 и №2. Для №3 пользователь указал внутренний вид при CAMERA STATE=5, не считать проверкой снаружи. ВСУ громче стартера, учесть при сведении. См. TEST-FLIGHT-Tu154M.md и BB_THREAD_STORAGE/ENG01-133417.csv. Конфигурация b1c6e5d не менялась. Предлагается A/B только внутреннего ignition №1.

13:33 MSK. SPACE-01 — базовая локализация ВСУ VERIFIED IN SIM. Пользователь подтвердил направление из хвостовой части внутри и снаружи. Текущий DEV 50820261… . Громкость и затухание по расстоянию оставлены до финального сведения.

13:18–13:22. Цикл ВСУ на LIVE-01 записан, см. TEST-FLIGHT-Tu154M.md и BB_THREAD_STORAGE/APU01-131803.csv. Единственное замечание пользователя — источник в центре самолёта в обоих видах. SPACE-01 открыт. Следующий предложенный тест — положение ВСУ без изменения кривых RPM. Аудиоконфигурация не менялась, откат не требуется.

13:27 MSK. SPACE-01 применён только в DEV source, SHA256 508202611b8f1e917651e3c6a01ee0dc71e97273a00e6f3e57ecff73e61b0786. Два события ВСУ, Z=-13.65. Ожидается Clean All → Build and Mount, перезапуск VFS Projector, check и SHA, смена самолёта и прослушивание. Порядок отката в MASTER RUNBOOK §11.

13:30 MSK. SPACE-01 source = output = VFS (50820261…), check PASS 1073. Хватило Build and Mount без Clean All и Stop → Start VFS Projector. Следующий шаг — смена самолёта и проверка направления ВСУ внутри и снаружи.

## LIVE-01

GPU 09 VERIFIED IN SIM для DEV. Source/output/VFS 825b9aebb80f3996dd30f3d4654f5975ffd0c6e6f363dafba872b1f9255f5294. Только рабочий гул, события старта и остановки без изменений. Цикл 0/50/100 на слух подтверждён. Профиль 50% сохранился при смене камеры и снятии/возврате GPU. Последний контрольный уровень 100%.

Панель SDK-Dev/LIVE.cmd (live_panel.py), клиент live_gpu.py, патч live_xml.py и TEST_LIVE.py. Проверены ползунок, сохранение, загрузка, сброс, повторное подключение. Держать VFS Projector включённым. При закрытии панели уровень сохраняется в сессии. Откат — MASTER RUNBOOK §11, baseline из 3bc24f0. Не накладывать DEV-01 mute на LIVE. Консультация Neon завершена.

Открыто — фактический master_cut=1 и дробные значения, поведение после полного рестарта MSFS, акустическая задержка и калибровка. Не переносить выводы на двигатели и ВСУ без отдельной пробы.

## Контрольная точка DEV-01

F:\D30KU_TOOLS, Tu154M-v0.5.5-Full, MSFS 1.9.36.0, SDK 1.8.2, самолёт 0.10.0. bb proj_wspded3k8i / env_5ukkht4vtb. Координатор thr_f3cu2rzjve. Для повторного использования Hydrogen thr_vkdb9h7ca8 и Neon Medium thr_s6g5rcq5fr. Связь READY/ACK подтверждена.

- DEV-01a VERIFIED ON DISK. check PASS, 1073 ссылки WAV. SDK-Dev/dev_project.py, TEST_DEV.py и DEV PackageDefinitions обновлены. CUSTOM_SIMOBJECTS_PATCH вместо SIMOBJECTS_PATCH. restore обновляет mtime.
- DEV-01b VERIFIED IN SIM. Финальный SHA256 source = output = VFS = Baseline/sound.xml 365ECEDABC83E23DB54CFC3F7BF9DB416637111B620928C4FEDB6D09074E7F29. Проба снята. Временная before_gpu_probe.xml использована при restore. Повторный restore не нужен.
- DEV-01c VERIFIED IN SIM. По сообщению пользователя A тишина → B звук → A2 тишина → B2 работает. SHA256 mute CB4BE01649423D815A02D873D0FBFFC28A2AABFF02FE919BF3A630352F1D929A. Подробности и ограничения в TEST-FLIGHT-Tu154M.md.
- DEV-01d VERIFIED IN SIM. Для A2 смена самолёта и возврат при смонтированном DEV сработали в одном процессе. Одного Build and Mount и цикла EFB не хватило. См. MASTER RUNBOOK §4. Стабильный мод не изменён и не проверен с новой категорией. Не совмещать с DEV, не трогать оригинал, Packages и layout, не повторять SETUP.
- Откат эксперимента завершён. Старый код SDK-Dev и определение доступны в 1b7fdf3, где у DEV был неверный приоритет, а XML содержал mute. Не восстанавливать весь снимок.
- Никакого Wwise/PCK/native/WASM. Баланс GPU и штатная электрическая логика не закрыты.
