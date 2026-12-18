# Tu-154М · LIVE-01

[Перенос на другой компьютер](docs/PORTABLE.md). Ветка для GitHub не содержит новых WAV и PCK. Оригинальные локальные коммиты сохранены в archive/live01-before-publish.

18.12.2026 МСК · `refactor/unified-project` от `cal-02` (`5301983`). Подтверждено на диске. Пользователь подтвердил работу сборки в MSFS и изменение `L:D30KU_GPU_HEARTBEAT` при изменении нагрузки.

- Авторский проект `WwiseProject/FlightSim.wproj`, банк `af399d4561b2`. Лицензия и WAV только локально.
- Активный SDK-проект `DevMode/Tu154M-LIVE.xml`, ведомость `DevMode/unified.sha256.json`. Автономный модуль в PackageSources `52251cb5d11e`. Семь программ, адаптер `wasm/aircraft_vars.json`.
- Сборка из корня по порядку — `python -B tools/build_bank.py`, `python -B tools/build_bridge.py`, `python -B dev_project.py build`.
- Проверки — `python -B astra.py check QUICK`, `python -B astra.py check FULL`, `python -B dev_project.py check`.
- Откат — скопировать проверенный каталог `.astra/live01/saved/DevMode` в отдельную папку, открыть там прежний проект. Тег `archive/before-cleanup` относится только к main.
- До PANEL-09 VFS совпадала с main (e9d87f9), проверено 2 042 файла. Открыто — проверить `L:D30KU_GPU_LOAD`, переходы состояний GPU и внешнюю громкость. CLOCK-01 с пространственным позиционированием доступен отдельным вариантом RC-40. Не подключать оба пакета одновременно.

- PANEL-09 · 18.12.2026 · Панорама B верхнего ряда и ТРА-67 подтверждены владельцем в MSFS. Банк D без изменений. Предыдущий WASM `550e4401e471` дал 53 события на 53 переключения оверхеда без P08_UNMATCHED. Насосы и ПП/ЗП требуют прослушивания.
- ОБОГРЕВ ГА · OPEN. Вариант B пропустил первое нажатие в симе, VFS показывала старый XML. Выбран и собран C (18.12.2026), XML `97917aa6ea03`, WASM `52251cb5d11e`, QUICK и FULL PASS. LIVE PASS. Вариант C не устранил пропуск. После перезагрузки 2 → 3 беззвучно, 3 → 4 слышно. Оба перехода записаны в SimConnect. В изолированном Wwise первый запуск 119 прошёл 3/3. 19.12.2026, MSFS и Wwise одновременно. При 2 → 3 щелчок не слышен, но playingId 73 физический и дошёл до End Reached. Следующие 74–76 слышны. Логи в `.astra/panel09/ww-probe`. Резерв B в `.astra/panel09/tra-ga/C/before`.

[Сборка, синхронизация и откат](docs/UNIFIED.md) · [История](CHANGELOG.md) · [Журнал полётов](docs/TEST-FLIGHT-Tu154M.md)
