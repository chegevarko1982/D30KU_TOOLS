# v0.5.5 — SDK Development Workspace

Это комплект разработки, НЕ Community-аддон. Импортирует уже собранный пакет v0.5.4 без изменения его звуков. Не требуется повторная загрузка WAV. Wwise отложен.

## Один раз
1. Установить v0.5.4 обычным сборщиком при закрытом MSFS/Addons Linker, если ещё не установлен. Закрыть симулятор, отключить **только звуковой** `zz-tu154m-d30ku-sound-overhaul` в Addons Linker; самолёт `tu154m-fs-native` оставить активным. Не удалять стабильную папку: она нужна для импорта и отката.
2. Распаковать комплект в `F:\D30KU_TOOLS\Tu154M-v0.5.5-SDK-Dev`. В PowerShell из этой папки выполнить ` .\INIT.cmd ` (автопуть F:\MSFS2024_ADDONS). Для иного пути: ` .\INIT.cmd --mod "D:\Addons\zz-tu154m-d30ku-sound-overhaul" `. Импорт создаёт SDKProject рядом со скриптом, проверяет layout, все ссылки на WAV и идентичность скопированных файлов. Повторный init не перезаписывает правки. Для новой копии использовать `--workspace` вне библиотеки аддонов.
3. Запустить MSFS 2024, Developer Mode, загрузить Ту-154М. Tools → Project Editor → Project → Open Project, открыть `SDKProject\Tu154M-Audio-Dev.xml`.
4. Выбрать `zz-tu154m-d30ku-sound-dev`, в Inspector проверить Package Order Hint = Custom sim object patch (SIMOBJECTS_PATCH), dependency = tu154m-fs-native. Build All In Project или правый клик по пакету → Build and Mount. Выход SDKProject\Packages\zz-tu154m-d30ku-sound-dev. Не активировать его через Addons Linker. Если редактор требует обновить формат проекта, сохранить через него. Если компиляция не проходит, прислать сообщения Console, не править исходный самолёт.
5. В PowerShell `python .\dev_project.py check` проверяет наличие собранных файлов, layout, SHA256, hint и зависимость. Проверка не доказывает выбор ресурса в VFS.

## Быстрый цикл
- Редактировать только `SDKProject\PackageSources\Audio\sound.xml` или WAV в этой же папке. Не редактировать Packages, Community или исходный самолёт. Не запускать старый INSTALL.cmd при работающем симуляторе.
- Build and Mount в редакторе; если изменения не слышны, Aircraft Selector → другой самолёт → обратно Ту-154М (потеря состояния систем ожидаема). При необходимости проверить VFS Projector/Virtual File System Information, путь SimObjects/Airplanes/TU154M_NATIVE/common/sound/sound.xml и источник ресурса. Если после этого изменения не вступают в силу, полный рестарт всё ещё может понадобиться. Не считать hot reload гарантированным.
- Новый пакет SDK имеет отдельное имя от релизного. Нельзя одновременно активировать стабильный мод и DEV. Откат: закрыть MSFS, включить стабильный мод через Addons Linker, не открывать DEV-проект.

## Контрольное испытание горячего применения
1. На запущенном самолёте убедиться, что звук GPU слышен при наличии агрегата. Не менять громкость микшера. Зафиксировать состояние GPU и камеры.
2. `python .\dev_project.py mute` сохраняет точную копию текущего XML и устанавливает нулевую громкость только трёх событий GPU. Сразу после этого Build and Mount. Проверить, исчез ли GPU при неизменных условиях. Если нет, проверить после смены самолёта и повторного подключения GPU. Другие источники звука не изменены.
3. `python .\dev_project.py restore` возвращает сохранённый XML побайтно (все правки до теста сохраняются; во время mute не редактировать XML). Снова Build and Mount; GPU должен вернуться при тех же условиях. Если GPU не слышен изначально, этот тест неинформативен; сперва воспроизвести его.
4. `python .\dev_project.py check` после каждой сборки. Записать, потребовалась ли смена самолёта. Если проба не сработала, прислать сообщения Console и результат check. Временно активированный mute не переносить в релизный пакет.

Ссылки SDK:
- https://docs.flightsimulator.com/msfs2024/flighting/devmode/editors/project-editor/the-project-editor/
- https://docs.flightsimulator.com/msfs2024/retail/devmode/editors/project-editor/asset-types/
- https://docs.flightsimulator.com/msfs2024/flighting/sdk-tools/package-tool/package-tool-xml-properties/
- https://docs.flightsimulator.com/msfs2024/retail/sound/aircraft-audio/additional-wwise-tools/

Проверены программная генерация и тесты на макете. Сам SDK Project Editor/Windows/VFS недоступны в среде разработки; первая компиляция и тест горячего применения обязательны. Live Tuning ещё не реализован.
