Tu154M Immersive Sound Overhaul — v0.5.5 Full

Полный комплект разработки. Никаких предыдущих звуковых архивов или hotfix не требуется.
Нужны установленный оригинальный самолёт tu154m-fs-native, Python 3.11+ (64-bit для диагностики) и MSFS 2024. SDK нужен для DEV/SimConnect, но не обычной сборки звуков.

1. Распакуйте весь архив в F:\D30KU_TOOLS, НЕ в MSFS2024_ADDONS или Community.
2. Закройте MSFS и Addons Linker. PowerShell:
cd "F:\D30KU_TOOLS\Tu154M-v0.5.5-Full"
.\SETUP.cmd --package "F:\MSFS2024_ADDONS\tu154m-fs-native"
3. SETUP собирает релиз 0.5.4 в F:\MSFS2024_ADDONS\zz-tu154m-d30ku-sound-overhaul (94 активных новых WAV), затем SDK-проект 0.5.5 в SDK-Dev\SDKProject. Исходный самолёт не изменяется. Если рабочая копия существует, SETUP не перезаписывает её. Для новой копии передайте --workspace с новым путём.
4. Для DEV отключите только стабильный звуковой пакет в Addons Linker, оставьте самолёт активным. Запустите MSFS, включите Developer Mode, откройте Project Editor и файл SDK-Dev\SDKProject\Tu154M-Audio-Dev.xml. Build All In Project / Build and Mount. Проверить SIMOBJECTS_PATCH и зависимость tu154m-fs-native. Не активировать одновременно DEV и релиз.
5. Для теста горячего обновления из корня: python .\SDK-Dev\dev_project.py mute; Build and Mount; python .\SDK-Dev\dev_project.py restore; Build and Mount. Проверка: python .\SDK-Dev\dev_project.py check. Если звук не обновился, сменить самолёт через Aircraft Selector и вернуть Ту-154М. Не гарантируется без рестарта.
6. Для обычной установки без SDK: .\INSTALL.cmd --package "F:\MSFS2024_ADDONS\tu154m-fs-native" (только при закрытом MSFS и Addons Linker); активировать стабильный мод, не открывать DEV.
7. Диагностика: .\Diagnostics\DIAG.cmd --mode mod --dll "путь к SimConnect.dll" (при необходимости). В DEV режиме регистратор сохраняет релизный XML с диска, не активный DEV XML; приложить также SDK-Dev\SDKProject\Packages\zz-tu154m-d30ku-sound-dev\SimObjects\Airplanes\TU154M_NATIVE\common\sound\sound.xml и информацию VFS. SimConnect.dll не включена.

RUNBOOK.md — актуальный план, история, дефекты. SDK-Dev\README_RU.md и Diagnostics\README_RU.md — инструкции отдельных компонентов.
Звуковая конфигурация 0.5.4 не изменена. Wwise и электрический фон 400 Гц отложены. Горячее обновление и звук в симуляторе не проверены. Только личное использование сторонних аудиозаписей.
