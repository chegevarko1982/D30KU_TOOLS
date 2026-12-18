# Tu-154М · LIVE-01

[Перенос на другой компьютер](docs/PORTABLE.md). Ветка для GitHub не содержит новых WAV и PCK. Оригинальные локальные коммиты сохранены в archive/live01-before-publish.

18.12.2026 МСК · `refactor/unified-project` от `cal-02` (`5301983`). Подтверждено на диске. Пользователь подтвердил работу сборки в MSFS и изменение `L:D30KU_GPU_HEARTBEAT` при изменении нагрузки.

- Авторский проект `WwiseProject/FlightSim.wproj`, банк `bdd5ab7ad032`. Лицензия и WAV только локально.
- Активный SDK-проект `DevMode/Tu154M-LIVE.xml`, ведомость `DevMode/unified.sha256.json`. Автономный модуль `9f7aef23b7b1`. Семь программ, адаптер `wasm/aircraft_vars.json`.
- Сборка из корня по порядку — `python -B tools/build_bank.py`, `python -B tools/build_bridge.py`, `python -B dev_project.py build`.
- Проверки — `python -B astra.py check QUICK`, `python -B astra.py check FULL`, `python -B dev_project.py check`.
- Откат — скопировать проверенный каталог `.astra/live01/saved/DevMode` в отдельную папку, открыть там прежний проект. Тег `archive/before-cleanup` относится только к main.
- Открыто — сверить VFS, `L:D30KU_GPU_LOAD`, переходы состояний GPU и внешнюю громкость. CLOCK-01 с пространственным позиционированием доступен отдельным вариантом RC-40. Не подключать оба пакета одновременно.

[Сборка, синхронизация и откат](docs/UNIFIED.md) · [История](CHANGELOG.md) · [Журнал полётов](docs/TEST-FLIGHT-Tu154M.md)
