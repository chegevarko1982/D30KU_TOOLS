# Tu154M — текущее состояние

**MOTOR-04 · 15.12.2026 · QUICK PASS · LIVE OPEN** — Выбрано +5 дБ снаружи на полном газу и плавное затухание B/C. All — Wwise03-MOTOR04 и DEV, PCK 668edc894121, XML 9bf6fe9c8076. На 21:31 МСК Packages и VFS ещё MOTOR02. FULL FAIL только на XML и PCK в Packages, остальные проверки прошли отдельно. Логи .astra/motor04/commit-{full,remaining}.log. Нужны Build and Mount, перезапуск VFS Projector, FULL, LIVE и прослушивание. Откат — `python -B astra.py rollback MOTOR03`.

**MOTOR-03 · 15.12.2026 · QUICK PASS · LIVE OPEN** — По решению пользователя удалён наружный скрежет eng1_fan_rattle. All — Wwise03-MOTOR03 и DEV. PCK 96398fe7824b, XML 9bf6fe9c8076. На 21:12 МСК Packages и VFS ещё MOTOR02. После Build and Mount и перезапуска VFS Projector — FULL, LIVE и прослушивание запуска №1 снаружи. Откат — `python -B astra.py rollback MOTOR02`.

**MOTOR-02 B/C · 15.12.2026 · QUICK PASS · LIVE OPEN** — Пользователь выбрал B для руления и C для взлёта. All — Wwise03-MOTOR02 и DEV. PCK 1c893d9976dd, XML 4a8ba58f7f90. На 20:54 МСК Packages и VFS ещё APU03. После Build and Mount и перезапуска VFS Projector проверить FULL, LIVE и звук снаружи. Откат — `python -B astra.py rollback APU03`.

**APU −3 дБ · 15.12.2026 · QUICK/FULL/LIVE PASS** — All — Wwise03-APU03 и DEV, PCK 848d58db6de8, XML 4a8ba58f7f90. Stage = DEV = Packages = VFS, LIVE 20:11:31 МСК, FULL PASS. Видео 201055 — наружный пуск №1, с 13,83 с слышен повтор eng1_fan_rattle каждые 1,332 с. Устранено в MOTOR-03 на диске. Откат к MOTOR-01 C через `python -B astra.py rollback MOTOR01`.

**MOTOR-01 C · 15.12.2026 · VERIFIED ON DISK · LIVE OPEN** — All — Wwise03-MOTOR01 и DEV. PCK f9c6428ac9a9, XML 834c894eba6f. Резерв .astra/extstart/before-C. Откат `python -B astra.py rollback START20`. По решению пользователя все звуки Д-30КУ вести через Wwise. 200/200 медиа, 66 событий, 27 параметров. QUICK PASS, FULL не прошёл из-за прежнего профиля START20 в Packages и VFS. В кабине START-20 C одобрен пользователем. Наружный запуск C и работа на МГ требуют проверки в симе.

**START-20 C · 15.12.2026 · QUICK/FULL/LIVE PASS · прослушивание OPEN** — All — Wwise03-START20 и DEV. PCK e469226a2171, XML 77654f8c9f18. Сохранены CABIN-02 B и WINDOW-02 D. Резерв .astra/start20/before-C, откат `python -B astra.py rollback CABIN02`. Stage = DEV = Packages = VFS, LIVE 19:16:07 MSK. С места КВС проверить обычный, задержанный, прерванный и повторный пуски.

**CABIN-02 B · 15.12.2026 · VERIFIED ON DISK · LIVE OPEN** — All — Wwise03-CABIN02 и DEV. PCK 1abf49ed87e4, XML acdaf0780418. Одобрен B, в офлайн-рендере ошибка 0 PCM16, КВС без изменений при обеих позициях двери. Включает WINDOW-02 D. Резерв .astra/cabin02/before-B, откат `python -B astra.py rollback WINDOW02`. FULL остановлен на старом AIR02 в Packages. После Build and Mount повторить FULL и LIVE.

**WINDOW-02 D · 15.12.2026 · VERIFIED ON DISK · прослушивание OPEN** — All — Wwise03-WINDOW02 и DEV. PCK ef2f5759c596, XML acdaf0780418. Обе форточки, TAS до 3 узлов без ветра, 3–8 плавное нарастание, с 8 узлов −30 дБ относительно AIR02. Откат — `python -B astra.py rollback AIR02`. Резерв .astra/window02/before-D. QUICK PASS. FULL остановлен на старом PCK AIR02 в Packages. Оставшиеся проверки форточек, AIR02, двери, EXT и MECH прошли отдельно. После Build and Mount повторить FULL и LIVE.

**AIR-02 B · 15.12.2026 18:27 MSK · VERIFIED ON DISK · NOT TESTED IN SIM** — Принят B. All — Wwise03-AIR02/Stage и DEV. PCK 1f5baf7edb00, XML acdaf0780418, 181/200 медиа, 42 события, 23 параметра. QUICK/FULL PASS. Резерв .astra/air02/before-B. LIVE PASS 18:28:43 MSK, DEV = Packages = VFS. Звук ожидает проверки.

**AIR-01 C · одобрено по сэмплу · 15.12.2026 18:12 MSK · VERIFIED ON DISK · NOT TESTED IN SIM** — Wwise03-MECH03/AIR-01-C/Stage (AIR01). XML 7440dfd5f2e3, WAV 4987f06be3db, PCK 2e38a10e462f без изменений. QUICK/FULL PASS. .astra/previews/AIR-01/AIR-01-C-DEV.wav. Резерв .astra/air01/before-C, см. §13.

**Реестр ZIP · 15.12.2026** — `python -B astra.py banks ветер --unique`, файлы .astra/banks/files.csv и index.json. 528 файлов, 522 WAV, 429 уникальных по SHA-256. Без слуховых ремарок. Оптимизация Wwise 178 → 170 проверена отдельно, не применена.

**MECH-03 · 15.12.2026 17:06 MSK · VERIFIED ON DISK · NOT TESTED IN SIM** — принят тембр MECH-02 clear снаружи. Wwise03-MECH03/Stage (профиль MECH), XML a9a378320268, PCK 2e38a10e462f, 178/200 медиа, 41 событие, 23 параметра. QUICK/FULL PASS. .astra/previews/MECH-03/MECH-03-positions.wav. Проверить синхронность, пороги и баланс по §13. Резерв .astra/mech01/before-MECH03.

**EXT-02 D · 15.12 16:39 MSK · VERIFIED ON DISK · NOT TESTED IN SIM** — принят D 74c5159a6706. Профиль EXT — Wwise03-PANEL01/EXT-02-D/Stage, XML 8e743b683785, PCK f3d08b798214, 29 наружных циклов + 3 WAV выхлопа. QUICK/FULL PASS, .astra/ext01/approved-D/EXT-02-D-DEV.wav. Проверить углы и проход в MSFS по §13. Резерв .astra/ext01/before-D.

**15.12.2026 16:18 MSK · PANEL-01 VERIFIED ON DISK · NOT TESTED IN SIM**. Профиль PANEL — Wwise03-PANEL01, PCK f3d08b798214, XML 24e703e46a0b, 164/200 медиа, 27 событий, 22 параметра. QUICK и FULL PASS. Активны SWITCH-02 C на clk_metal (6 профилей × 2, без повтора последних 3 профилей) и B2 на clk_rot (4 варианта). Привязка профиля к конкретному тумблеру не подтверждена, общий сигнал. Последний коммит f307844. Без публикации до проверки прав.

**CAP-07 C принят**. 4 звука в банке. В DEV сохранён старый clk_cap до полной карты и защиты от дублей. 27 из 36 входов имеют raw/swanim, есть дополнительные электрические пути. См. .astra/switch01/signals.md и cap-pilot.xml (только проба для 4 крышек). Проверить ход в MSFS. Эталоны и исходники переключателей локально в .astra/previews и .astra/switch01. Форточки отложены.

**VERIFIED IN SIM** — GPU V4 от 14.12.2026. ACCEL-02, SPACE-02, DOOR-01, WINDOW-01, PANEL-01, EXT-02, MECH-03 и AIR-02 в MSFS ещё не проверены.

**Следующий шаг** — если Ту уже загружен, на стоянке сменить самолёт и вернуться к Ту, затем проверить щелчки с места БИ, быстрые шаги галетника, отсутствие дублей и master cut, затем разгон, перемещение по салону, дверь у БИ и в переднем салоне. Проверить ход обеих форточек по LVAR, каждую сторону и совместное открытие, РАП, ВСУ, малый газ, ветер на рулении и возврат к закрытой кабине.

**ASTRA** — `python -B astra.py status`, затем `check QUICK` для итераций. `preview` сохраняет A/B в `.astra/previews/`, `analyze` кэширует статические сводки. 15.12 QUICK и FULL прошли, включая пересборку Wwise и PCM. LIVE PASS для AIR-02 B. `report` показывает историю. Перед коммитом принятого варианта выполнить `check FULL`.

**Откат DEV** — `python -B astra.py rollback FILTER` возвращает принятую дверь без форточек. `PATH` выбирает path без усиленного фильтра, `WINDOW` возвращает WINDOW-01 A, `PANEL` — PANEL-01, `EXT` — EXT-02 D, `MECH` — MECH-03, `AIR01` — AIR-01 C, `All` — AIR-02 B. После переключения повторить SDK-сборку.

Подробности в §13 `RUNBOOK-Tu154M-v0.5.5-2026-12-13.md` и начале `TEST-FLIGHT-Tu154M.md`. Полная предыдущая хроника доступна через `git show f307844:ASTRA-STATE.md`.
