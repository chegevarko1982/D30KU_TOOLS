# LIVE-01 на другом компьютере

Полный комплект доступен в [приватном релизе LIVE-01](https://github.com/chegevarko1982/D30KU_TOOLS/releases/tag/live01-portable-20261218). Войдите в GitHub с доступом к репозиторию. В разделе Assets выберите **D30KU-LIVE01-full-20261218.zip**. Автоматический Source code не содержит локальных медиа. Для проверки архива сравните Get-FileHash с SHA-256 в релизе.

## Быстрый старт

1. Распакуйте весь ZIP в отдельную короткую папку, например D:\TU154. Сохраните структуру каталогов. Не распаковывайте поверх старого рабочего проекта.
2. Для проверки из корня запустите `python -B tools/portable.py` до внесения своих изменений. Нужен Python 3.11 или новее. Проверяются SHA-256, комплектность исходников и совпадение готового пакета с ведомостью.
3. Для редактирования откройте `DevMode/Tu154M-LIVE.xml` в MSFS 2024 Project Editor. Оставьте базовый самолёт подключённым и отключите другие версии звукового мода. Выполните Build and Mount.
4. Для обычного полёта можно подключить через Addons Linker готовую папку `DevMode/Packages/zz-tu154m-d30ku-sound-dev`. Не подключайте одновременно эту копию и проект в DevMode.

## Если нужен Git

Для работы с историей клонируйте ветку из PowerShell. Старые ZIP из Git LFS не требуются для активного проекта.

```powershell
$env:GIT_LFS_SKIP_SMUDGE='1'
git clone --branch refactor/unified-project --single-branch https://github.com/chegevarko1982/D30KU_TOOLS.git D:\TU154
Remove-Item Env:GIT_LFS_SKIP_SMUDGE
Set-Location D:\TU154
git switch --detach live01-portable-20261218
git switch -c work/live01-local
```

Распакуйте комплект в этот свежий клон на указанном теге, сохранив папку .git. Проверьте `python -B tools/portable.py` и `git status --short`. Приватные файлы и ведомость PORTABLE.sha256.json исключены из индекса. В полном архиве есть актуальный проект и исходники, история коммитов доступна через Git.

## Разработка

Для запуска готового пакета не нужны компиляторы и лицензия Wwise. Для разработки установите Windows, MSFS 2024 и совместимый базовый самолёт tu154m-fs-native отдельно. Проверенная база — 0.10.0, RC-40. Для пересборки нужны MSFS 2024 SDK, Wwise 2022.1.13.8454 с личной лицензией, Python и Node.js для тестов. Переменные окружения на новом компьютере задаются локально. Пример для PowerShell с условными путями:

```powershell
$env:MSFS2024_SDK='C:\MSFS 2024 SDK'
$env:WWISEROOT='C:\Audiokinetic\Wwise2022.1.13.8454'
$env:D30KU_LICENSE_PROJECT='D:\Private\Licensed.wproj'
python -B astra.py check QUICK
python -B tools/build_bank.py --verify
python -B tools/build_bridge.py
python -B tools/build_panel.py
python -B dev_project.py build
python -B astra.py check FULL
```

Сборка панели пишет отдельный кандидат NativeProject/tu154_native.wasm. В пакете остаётся проверенный модуль LIVE-01. Авторская сессия Wwise открывается через WwiseProject/FlightSim.wproj. Не сохраняйте ключ в отслеживаемом проекте. Оригиналы в комплекте — обычные файлы. Никаких ссылок на диск исходного ПК не требуется. Опциональный вариант подвижных часов создаётся командой `python -B tools/prepare_clock.py` на основе вложенных файлов интерьера.

В комплект не входят сам симулятор, установленный самолёт, SDK, лицензии, исторические рабочие каталоги, кэши и частные записи вне активного проекта. Архив предназначен только для закрытого репозитория. [Подробнее о сборке и откате](UNIFIED.md).
