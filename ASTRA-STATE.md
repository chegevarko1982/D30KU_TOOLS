# Tu154M · Двигатели · 13.12.2026 MSK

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
