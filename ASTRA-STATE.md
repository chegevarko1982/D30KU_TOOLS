# Tu154M — текущее состояние

**MECH-03 · 15.12.2026 17:06 MSK · VERIFIED ON DISK · NOT TESTED IN SIM** — принят тембр MECH-02 clear снаружи. Wwise03-MECH03/Stage и DEV All, XML a9a378320268, PCK 2e38a10e462f, 178/200 медиа, 41 событие, 23 параметра. QUICK/FULL PASS. .astra/previews/MECH-03/MECH-03-positions.wav. Проверить синхронность, пороги и баланс по §13. Резерв .astra/mech01/before-MECH03.

**EXT-02 D · 15.12 16:39 MSK · VERIFIED ON DISK · NOT TESTED IN SIM** — принят D 74c5159a6706. Профиль EXT — Wwise03-PANEL01/EXT-02-D/Stage, XML 8e743b683785, PCK f3d08b798214, 29 наружных циклов + 3 WAV выхлопа. QUICK/FULL PASS, .astra/ext01/approved-D/EXT-02-D-DEV.wav. Проверить углы и проход в MSFS по §13. Резерв .astra/ext01/before-D.

**15.12.2026 16:18 MSK · PANEL-01 VERIFIED ON DISK · NOT TESTED IN SIM**. Профиль PANEL — Wwise03-PANEL01, PCK f3d08b798214, XML 24e703e46a0b, 164/200 медиа, 27 событий, 22 параметра. QUICK и FULL PASS. Активны SWITCH-02 C на clk_metal (6 профилей × 2, без повтора последних 3 профилей) и B2 на clk_rot (4 варианта). Привязка профиля к конкретному тумблеру не подтверждена, общий сигнал. Последний коммит f307844. Без публикации до проверки прав.

**CAP-07 C принят**. 4 звука в банке. В DEV сохранён старый clk_cap до полной карты и защиты от дублей. 27 из 36 входов имеют raw/swanim, есть дополнительные электрические пути. См. .astra/switch01/signals.md и cap-pilot.xml (только проба для 4 крышек). Проверить ход в MSFS. Эталоны и исходники переключателей локально в .astra/previews и .astra/switch01. Форточки отложены.

**VERIFIED IN SIM** — GPU V4 от 14.12.2026. В Packages остался GPU V4, VFS недоступна. ACCEL-02, SPACE-02, DOOR-01, WINDOW-01, PANEL-01, EXT-02 и MECH-03 в MSFS ещё не проверены.

**Следующий шаг** — при доступе к MSFS выполнить Build and Mount → VFS Projector Stop → Start → `python -B astra.py check LIVE`. После PASS сменить самолёт, проверить щелчки с места БИ, быстрые шаги галетника, отсутствие дублей и master cut, затем разгон, перемещение по салону, дверь у БИ и в переднем салоне. Проверить ход обеих форточек по LVAR, каждую сторону и совместное открытие, РАП, ВСУ, малый газ, ветер на рулении и возврат к закрытой кабине.

**ASTRA** — `python -B astra.py status`, затем `check QUICK` для итераций. `preview` сохраняет A/B в `.astra/previews/`, `analyze` кэширует статические сводки. 15.12 QUICK и FULL прошли, включая пересборку Wwise и PCM. LIVE не прошёл из-за старой сборки и отсутствия VFS, MSFS закрыт. `report` показывает историю. Перед коммитом принятого варианта выполнить `check FULL`.

**Откат DEV** — `python -B astra.py rollback FILTER` возвращает принятую дверь без форточек. `PATH` выбирает path без усиленного фильтра, `WINDOW` возвращает WINDOW-01 A, `PANEL` — PANEL-01, `EXT` — EXT-02 D, `All` — MECH-03. После переключения повторить SDK-сборку.

Подробности в §13 `RUNBOOK-Tu154M-v0.5.5-2026-12-13.md` и начале `TEST-FLIGHT-Tu154M.md`. Полная предыдущая хроника доступна через `git show f307844:ASTRA-STATE.md`.
