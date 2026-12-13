# Tu154M · ВСУ · 13.12.2026 MSK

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
