# Tu154M · DEV-01 закрыт · 13.12.2026 12:56 MSK

F:\D30KU_TOOLS, Tu154M-v0.5.5-Full, MSFS 1.9.36.0, SDK 1.8.2, самолёт 0.10.0. bb proj_wspded3k8i / env_5ukkht4vtb. Координатор thr_f3cu2rzjve. Для повторного использования Hydrogen thr_vkdb9h7ca8 и Neon Medium thr_s6g5rcq5fr. Связь READY/ACK подтверждена.

- DEV-01a VERIFIED ON DISK. check PASS, 1073 ссылки WAV. SDK-Dev/dev_project.py, TEST_DEV.py и DEV PackageDefinitions обновлены. CUSTOM_SIMOBJECTS_PATCH вместо SIMOBJECTS_PATCH. restore обновляет mtime.
- DEV-01b VERIFIED IN SIM. Финальный SHA256 source = output = VFS = Baseline/sound.xml 365ECEDABC83E23DB54CFC3F7BF9DB416637111B620928C4FEDB6D09074E7F29. Проба снята. Временная before_gpu_probe.xml использована при restore. Повторный restore не нужен.
- DEV-01c VERIFIED IN SIM. По сообщению пользователя A тишина → B звук → A2 тишина → B2 работает. SHA256 mute CB4BE01649423D815A02D873D0FBFFC28A2AABFF02FE919BF3A630352F1D929A. Подробности и ограничения в TEST-FLIGHT-Tu154M.md.
- DEV-01d VERIFIED IN SIM. Для A2 смена самолёта и возврат при смонтированном DEV сработали в одном процессе. Одного Build and Mount и цикла EFB не хватило. См. MASTER RUNBOOK §4. Стабильный мод не изменён и не проверен с новой категорией. Не совмещать с DEV, не трогать оригинал, Packages и layout, не повторять SETUP.
- Откат эксперимента завершён. Старый код SDK-Dev и определение доступны в 1b7fdf3, где у DEV был неверный приоритет, а XML содержал mute. Не восстанавливать весь снимок.
- Далее LIVE-01. Проверить управление одним событием через отдельную LVAR без записи в штатные переменные, сохранив master_cut и gate присутствия. Никакого Wwise/PCK/native/WASM. Баланс GPU и штатная электрическая логика не закрыты.
