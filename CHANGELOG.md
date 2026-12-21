# История проекта Tu-154М

## 21.12.2026 · 21:14 +0300 · Проверка запуска №1 и инструментов Wwise

[Практическое руководство для агентов](docs/AUDIO-TOOLS.md) и [проверка чтения GWwise](tools/gwwise_probe.py). Подтверждены Wwise 2022.1.13.8454, WAAPI HTTP 8090, WAMP 8080 и сторонний GWwise 1.4.0, 45 объявленных инструментов. MCP на 8099 не ответил при работающем редакторе. У GWwise проверены чтение 12 Sound и 15 кривых, отказ проверки при неверном пути, пробная запись на отдельной копии и явное восстановление. Большие ответы обрезаются. В WwiseConsole отмена группы не восстановила значение Volume. В рабочем проекте использовались точечные правки WWU и контрольные чтения с копий. Постоянная регистрация MCP не менялась.

### Локальные варианты звука

Ниже приведены результаты локальной сборки. Публикация журнала и проверки не включает незавершённое дерево авторского проекта, аудио или банки. SHA-256 указаны префиксами. Время в измерениях отсчитано от начала записи, если не оговорено иное.

| Вариант | PCK | Что проверено |
|---|---|---|
| A | `9897494c7c81` | Исходный банк воспроизведён сборщиком. Запуск №1, 97,33 с, горение с 39,68 с. |
| B | `29f90a62f242` | 12 кривых Volume по N2, без изменения медиа. QUICK, исходники 2043, SDK 2043, VFS 2042 совпали с актуальной ведомостью. Владелец подтвердил на слух уменьшение провала. Повторный запуск №1 записан, 94,01 с, 2644 кадра SimConnect, горение с 36,37 с. |
| C | `3cce96abdeeb` | Дополнительно изменены 6 кривых свиста, WAAPI и QUICK прошли. Собран в PackageSources. На момент проверки в Packages и VFS оставался B. В симуляторе C не измерен. |

Для B у всех трёх двигателей в кабине сглажены пик стартера (до −6 дБ при 15,5–16% N2), пик поджига (до −11,5 дБ при 25%) и переход к непрерывному гулу (до +7 дБ при 30–31%). Поправки одинаковые для обеих ветвей двери, базовая асимметрия сохранена. От 50% N2 кривые совпадают с A. События, шины, Pitch, sound.xml, ВСУ, панель и наружные звуки не менялись в этой итерации.

- Один запуск №1 на вариант, камера в кабине, дверь открыта, ГСШ выключена, ВСУ работала, один аудиовыход. В B кондиционирование отключилось до стартера. Точная поза камеры независимо не подтверждена. Стерео 48 кГц float, пропусков пакетов и клиппинга не выявлено. Хеши WAV A и B — `bffdbb3b62eb` и `e87597ea24a7`.
- Максимальный спад по методике из руководства снизился с **20,08 до 5,97 дБ**. A — окна с 44,15 и 50,15 с, −11,62 и −31,70 dBFS. B — с 40,80 и 46,80 с, −20,08 и −26,05 dBFS. Их центры приходятся примерно на 25 и 31% N2. За последние 10 с на малом газе −26,81 и −26,94 dBFS. Это проверка двух записей, двигатели №2 и №3 отдельно не проверены.
- В REF01 на отрезке роста тонов 45–80 с максимум 1,73 дБ. Неизвестны синхронизация, номер двигателя и регулировка уровня. Влияние речи и тракта записи исключить нельзя.
- Gemini Helium High при слепом сравнении предпочёл P (B) варианту Q (A) и отметил в Q наплыв гула с 9 до 13 с при начале горения на 6 с. Оба звучат темнее R (REF01). Измерения подтверждают ослабление низкочастотного пика, модель недооценивает глубину спада.
- Для C сглажен вход слоя compressor_whine_startup_idle с исходным тоном около 1719 Гц. Новые узлы N2→дБ — 20,5→−46, 22→−28, 23,5→−16, 25→−11, 32→−6,4 и 40→−2,5. От 46% N2 кривая прежняя. В обоих банках сохранены 391 событие, 48 параметров и 298 медиа. Секции DATA и DIDX идентичны исходным.
- Штатная команда dev_project.py source остановилась при сравнении с исторической LIVE-01.sha256.json. Все десять отличающихся WAV уже были в исходном A и соответствуют его unified.sha256.json. Сверка B выполнялась отдельно по актуальной ведомости. Старую ведомость не правили.
- Локальные материалы находятся в `_audit/Tu154M/` в каталогах `20261221-194556`, `20261221-201539-T1`, `20261221-2050-start-overlap` и `20261221-2112-whine`. Резервы A и B лежат в `.wwise-backups/20261221-2050-start-overlap/` и `.wwise-backups/20261221-2112-whine/`. Для отката сначала сверить hashes.csv, сохранить последующие изменения, восстановить соответствующий согласованный комплект, проверить XML, пересборку, QUICK, Build and Mount и VFS. Тестовые копии Wwise из аудита не использовать для сборки.

## 21.12.2026 · 19:38 +0300 · AudioMCP 1.0.0

Добавлены [локальный сервер](AudioMCP/README.md), 20 инструментов, установщик и инструкции для агентов. Проверены вызовы в OpenCode 2 через BB, 48 тестов и четыре стереопетли GPU V3. [Отчёт и ограничения](AudioMCP/docs/TEST_REPORT.md). Регистрация создаётся локально, откат — `AudioMCP\UNREGISTER.cmd`.

## 18.12.2026 · LIVE-01 · перенос на другой ПК

Подготовлены проверка архива по SHA-256 и отдельная сборка модуля панели. История для GitHub исключает новые WAV и PCK. Оригиналы остались в локальной ветке archive/live01-before-publish. Инструкции в [PORTABLE.md](docs/PORTABLE.md).

## 18.12.2026 · 20:36 +0300 · LIVE-01 · проверка в MSFS

Пользователь подтвердил работу сборки и изменение счётчика GPU. Подробности в [журнале испытаний](docs/TEST-FLIGHT-Tu154M.md). Устаревший SDKProject PCK оставлен на диске вне индекса вместе с WAV. Исходная история и резерв LIVE-01 сохранены локально.

## 18.12.2026 · 20:00 МСК · LIVE-01, автономный звуковой мост

Основа cal-02 5301983. Ветка refactor/unified-project. История до рефакторинга сохранена ниже. В Git добавлены метаданные WwiseProject без лицензии, исходники семи программ и проверки. WAV и старые каталоги Wwise остались на диске вне индекса. Переназначены 156 маршрутов, ещё 30 получили явную шину. У трёх NonCombustion задан Inside. В DevMode копирование модели заменено на modules. Вариант CLOCK-01 подготовлен отдельно для RC-40. Вместо базы мода v0.5.4 в SDKProject/Baseline/sound.xml записана копия XML установленного самолёта 0.10.0. Старая база сохранена рядом под именем sound-v0.5.4.xml. QUICK, FULL, сравнение WASM и SDK прошли. Проверка звука в MSFS открыта. Резерв, ограничения и откат описаны в [инструкции](docs/UNIFIED.md).

## Состояние до переноса

# Tu154M — текущее состояние

### LIVE-01 · 18.12.2026 07:32 МСК · SDK PASS · LIVE OPEN

Текущая версия DevMode — [LIVE-01](LIVE-01.md). Включены MOTOR-11, EFB-03 + EFB-04, ELEC-07, PANEL-08, CLOCK-01, ГСШ, DOOR-02 и VOICE-01 RU03. Проект DevMode/Tu154M-LIVE.xml. Все 2046 файлов совпали с SDK. Полная ведомость DevMode/LIVE-01.sha256.json (3ef36ba2b568). В следующих итерациях брать эту версию, записывать состав, дельту, проверку и резерв. Обычный DEV в Linker остался MOTOR-11, перед сеансом DevMode отключить. Резерв исходников .astra/live01/saved/DevMode. Установка и LIVE не выполнялись.

### Tu154M-LIVE · 18.12.2026 07:24 МСК · SDK PASS · LIVE OPEN

Для следующих итераций DevMode использовать [Tu154M-LIVE.xml](DevMode/Tu154M-LIVE.xml) и DevMode/PackageSources. Отдельная копия MOTOR-11 + EFB-03, без EFB-04, ELEC-07, PANEL-08 и CLOCK-01. Обычный DEV подключён через Linker, перед запуском с проектом оставить только базовый самолёт и отключить звуковые пакеты в Linker. Переключение обратно — после закрытия MSFS. Проверены SDK и 2043 SHA, [инструкция](DevMode/README-RU.md). Исторический SDKProject с panel.cfg и GshMode не использовать для текущего DEV. Сценарий devmode.py, SHA проекта 6acefb51a7f7.

### CLOCK-01 · 18.12.2026 07:18 МСК · OFFLINE PASS · LIVE OPEN

По просьбе владельца громкость часов фиксирована. Подготовлен отдельный вариант на MOTOR-11 + EFB-03 с одной петлёй АЧС-1 и переходом направления между тремя приборами. WAV, уровень 250, микшер и логика питания сохранены. [Стереопроба](.astra/clock01/CLOCK01-AB.wav) и [проверки](.astra/clock01/checks.json). Тестовый WASM 19db2100d7d9. Исходники и порядок проверки в §13 RUNBOOK. DEV без изменений, для отката достаточно исключить CLOCK-01. Требуется проверка позиционирования и уровня в MSFS.

### PANEL-08 · 18.12.2026 07:00 МСК · SOURCE ONLY · LIVE OPEN

Подготовлен отдельный вариант пространственных щелчков на MOTOR-11 + EFB-03 / ELEC-06. Не объединён с ELEC-07. 243 входа, 87 дополнительных событий, 23 теста PASS. [Локальная стереопроба](.astra/panel08/PANEL08-AB.wav). Банк и мод не собраны. Установленный DEV сверён с исходной сборкой.

### Первый щелчок тумблера · 18.12.2026 06:51 МСК · ГИПОТЕЗА · ПРОВЕРКА ОТЛОЖЕНА

По просьбе пользователя отложена проверка связи пропусков первого щелчка с рандомизацией Wwise. [План A/B в журнале испытаний](TEST-FLIGHT-Tu154M.md) предполагает сравнение `panel_toggle` с фиксированным сэмплом на ELEC-06 без ELEC-07. Причина не подтверждена.

### EFB-04 + ELEC-07 · 18.12.2026 06:46 МСК · OFFLINE PASS · LIVE OPEN

Подготовлены исходники и два XML для 118 тумблеров, скомпилирован отдельный WASM с 40 ресурсами RC-40. Проверены 2043 входа, изменены только tu154_native.wasm, TU154M_2024_ext.xml и sound.xml. Установленный DEV по-прежнему MOTOR-11 + EFB-03. Сборка мода и установка требуют команды пользователя.

### MOTOR-11 + EFB-03 · 17.12.2026 22:55 МСК · VERIFIED ON DISK · LIVE OPEN

Установлен DEV MOTOR-11 + EFB-03 в F:/MSFS2024_ADDONS/zz-tu154m-d30ku-sound-dev. База следующей калибровки .astra/efb03-motor11/release. PCK ab3c89828242 и 1065 ресурсов MOTOR-11 сохранены. Добавлены 978 файлов RC-40. Проверены Community2024, повторная сборка без флага и отклонение отсутствующего и повреждённого icons.png. Отображение проверить в MSFS.

### [MOTOR-11 · 17.12.2026 22:55 МСК · INSTALLED · VERIFIED ON DISK · LIVE OPEN](MOTOR-11.md)

DEV с MOTOR-11 установлен в F:/MSFS2024_ADDONS/zz-tu154m-d30ku-sound-dev. В рабочей сборке с EFB-03 через Community2024 проверены 2043 ресурса и два файла метаданных. PCK ab3c89828242. Резерв MOTOR-10 в .astra/motor11/before-native-DEV. Воспроизведение и приоритет VFS открыты.

### [MOTOR-11 · 17.12.2026 22:48 МСК · VERIFIED ON DISK · LIVE OPEN](MOTOR-11.md)

Кандидат MOTOR-11 собран дважды, PCK ab3c89828242. На 500 м сбоку при 100 % расчётный перевес Ту-154М над A32NX около 2 дБ с K-взвешиванием. Установлен MOTOR-10 d9901b0b502f. Старая сборка SDK Packages заменена штатной сборкой All, FULL прошёл. Воспроизведение MOTOR-11 в MSFS не проверено.

### [MOTOR-10 · 17.12.2026 22:26 МСК · VERIFIED ON DISK · LIVE OPEN](.astra/motor10/report.md)

Установлен DEV в F:/MSFS2024_ADDONS/zz-tu154m-d30ku-sound-dev. Только PCK d9901b0b502f заменён относительно MOTOR-09. Через Community2024 сверены 1065 ресурсов. У 73 наружных источников снята дополнительная обработка шин generic. EFB-03 остаётся отдельно, для него поверх MOTOR-10 предусмотрена совместная сборка с флагами --motor10 --efb03.

### EFB-03 · 17.12.2026 22:13 МСК · BUILD ONLY · LIVE OPEN

В журнале WASM DEV отсутствовали 17 графических ресурсов, включая Inter.ttf, icons.png и glyphs.png. Сборка EFB-03 сохраняет 1065 ресурсов MOTOR-09, добавляет 978 штатных файлов html_ui/TU154N из местного RC-40, включая все 17 путей. Только локально. Установка ожидает закрытия MSFS.

### [MOTOR-09 C · дальняя струя · 17.12.2026 21:10 МСК · VERIFIED ON DISK · LIVE OPEN](.astra/motor09/installed.md)

Установлен F:/MSFS2024_ADDONS/zz-tu154m-d30ku-sound-dev поверх ELEC-06. Через Community2024 сверены 1065 ресурсов. Изменён только PCK ee207285c6a5. Сохранены 118 привязок ELEC-06, RC-40 EFB, ГСШ, дверь, голоса, Доплер и 35 каналов отражений MOTOR-08. Резерв .astra/motor09/before-native-DEV.

### [ELEC-06 · 17.12.2026 21:06 МСК · VERIFIED ON DISK · LIVE OPEN](.astra/elec06/report-fe.md)

DEV установлен в F:/MSFS2024_ADDONS/zz-tu154m-d30ku-sound-dev. Community2024 и все файлы проверены. Изменены sound.xml и TU154M_2024_ext.xml относительно MOTOR-08. Проверить первое включение на оверхеде и панелях БИ в MSFS.

### [ELEC-06 · БИ и оверхед · 17.12.2026 21:03 МСК · SOURCE ONLY · LIVE OPEN](.astra/elec06/report-fe.md)

БИ, 110 переключателей. 60 прямых привязок, 42 с очередью физических переходов, 8 со специальной логикой и инициализацией. С оверхедом 118 прямых привязок. 22 теста, QUICK и проверка 1065 входов PASS. DEV не изменён.

### [ELEC-06 · 17.12.2026 20:55 МСК · SOURCE ONLY · LIVE OPEN](.astra/elec06/report.md)

Повторные пропуски первого включения на оверхеде RC-40 при MOTOR-08. В elec06.py для 58 маршрутов sound.xml (c00dd7ec158a) выбран прямой сигнал положения, без промежуточного счётчика. 17 тестов и QUICK PASS. Установленный DEV не менялся.

### [MOTOR-09 · 17.12.2026 20:58 МСК · OFFLINE · DEV остаётся MOTOR-08](.astra/motor09/report.md)

[Сравнение A/B](.astra/motor09/index.html) прямого звука. По записи 205310 на удалении страдает выразительность двигателей. В демо B на N2 55 % при удалении назад и вправо разница 1–4 кГц до +5,1 дБ, 30–200 Гц в пределах 0,1 дБ по секундным окнам. Изменены конусы и дистанционные кривые шести профилей. Банк и DEV не менялись.

### [MOTOR-08 · 17.12.2026 20:36 МСК · VERIFIED ON DISK · LIVE OPEN](.astra/motor08/report.md)

DEV в F:/MSFS2024_ADDONS/zz-tu154m-d30ku-sound-dev обновлён через замену папки. Community2024 и 1065 ресурсов PASS. От MOTOR-07 B отличается только PCK 57247d02099f. Резерв .astra/motor08/before-native-DEV.

### [MOTOR-07 B · 17.12.2026 20:27 МСК · INSTALLED · LIVE OPEN](.astra/motor07/report.md)

DEV установлен в F:/MSFS2024_ADDONS/zz-tu154m-d30ku-sound-dev. Через Community2024 проверены 1065 ресурсов. PCK a49a6fd213eb, layout 17242d44dd4b. Изменены 9 наружных профилей для 46 звуков. Резерв DOOR-02 в .astra/motor07/before-native-DEV.

### [DOOR-02 + ГСШ-02 RC-40 · 17.12.2026 19:38 МСК · INSTALLED · LIVE OPEN](.astra/door02/report.md)

DEV установлен в F:/MSFS2024_ADDONS/zz-tu154m-d30ku-sound-dev. Community2024 и 1065 ресурсов проверены. PCK be95595c07cf, WASM 5f7c9c92010a, layout e76a54a2cfa3. Закрытая дверь −10 дБ на малом газе. Настройки → Звук → ГСШ в штатном EFB, HTML убран. Базовый RC-40 проверен через Community2024, штатный WASM 89c7c37d5a92.

### PANEL-07 · 17.12.2026 19:15 МСК · INSTALLED · LIVE OPEN

DEV в F:/MSFS2024_ADDONS/zz-tu154m-d30ku-sound-dev. CAL-03 B, ELEC-05, PANEL-07, RU03 + ВП C, TABLET-01, ГСШ. Две сборки PCK a1dcf96b8301, XML a131b19206a5, модель c477d41ca982, layout d15b4bd9c5cf. VERIFIED ON DISK через Community2024. Резерв RU03 в .astra/panel07/before-install-RU03. Запрошен перенос ГСШ в Звук физического EFB, текущий HTML поверх экрана временный.

### [PANEL-07 · 17.12.2026 18:58 МСК · SOURCE ONLY · LIVE OPEN](.astra/panel07/report.md)

190 событий панели с радиусом 4 м. Сохранены 167 координат, локализованы 7 общих маршрутов и 16 WAV. Закрылки −4 дБ, (0, 0.969, 19.994), узлы 405/406. XML a131b19206a5, AM dc8cb13f67e1. 16 тестов и QUICK PASS. Wwise verify без новых диагностик. RU03 без изменений. Следующая сборка через panel07-first, см. §13. Откат .astra/panel07/before.

**[CAL-03](.astra/cal03/report.md) · 16.12.2026 22:47 МСК · SOURCE ONLY** — эталон фон кабины, двигатели −16 дБ в кабине, оба положения двери. ATT 2df6d6cabc89, B одобрен пользователем, повтор, Wwise verify и QUICK PASS. Откат .astra/cal03/before. Сборка по команде через ELEC-05. LIVE OPEN.

**[ELEC-05 · кабина](.astra/elec05/report.md) · 16.12.2026 22:36 МСК · SOURCE ONLY** — 234 переключателя, модель c477d41ca982. 13 тестов, Wwise verify и QUICK PASS. Резерв .astra/elec05/before-cabin. Установленный RU03 без этих изменений, LIVE OPEN.

**[ELEC-05](.astra/elec05/report.md) · 16.12.2026 22:29 МСК · SOURCE ONLY** — АКБ 1–4, оверхед. .astra/elec05/author, XML dd18251469d7, модель 0bd4d8b7911c. Wwise verify, 9 тестов, QUICK PASS. Сборка только по команде, новые теги elec05-first и elec05-repeat по §13. Откат .astra/elec05/before. LIVE OPEN.

**TABLET-01 · 16.12.2026 22:15 МСК · SOURCE ONLY** — Wwise03-GSH01/Stage/sound.xml 128fcb93bb25. Шесть кривых EFB, 45 маршрутов ГСШ, QUICK PASS. Резерв .astra/tablet01/volume. Установленный RU03 ещё без исправления. Сборка и LIVE OPEN.

**RU03 + ВП C · 16.12.2026 21:08 МСК · VERIFIED ON DISK** — 271/271 RU, ГСШ. Установлено в F:/MSFS2024_ADDONS/zz-tu154m-d30ku-sound-dev, Community2024 PASS. layout 0bd7d0c084a1. QUICK PASS, LIVE OPEN. voice01_ru03.py installed, откат .astra/voice01/ru03/integration/before-install. Предыдущая сборка 3181177b19a6 перенесена в previous-release.

**[Community ГСШ + ВП C](.astra/gsh01/release/zz-tu154m-d30ku-sound-dev) · 16.12.2026 · VERIFIED ON DISK** — Wwise03-GSH01 на CAL-02, PCK ca9b39965374, layout 3181177b19a6, 1083 ресурса. gsh01_package.py verify PASS. FULL FAIL на старых SDK Packages, остальные проверки PASS. Не подключён. LIVE OPEN. Для отката оставить прежний мод.

**[VOICE-01 · Второй пилот](.astra/voice01/fo_new/report.md) · 16.12.2026 · VERIFIED ON DISK** — утверждён C, локальный Piper Dmitri, 44/44 RU. selected/plan.json e091c4323afe, ABC.wav ad8652aefe1a, verified.json fd3b84d4c155. Повтор мастеринга и миксов PASS. В DEV PackageSources/Audio заменены 44 WAV, 88 маршрутов и QUICK PASS. Откат dev.py restore, резерв before-dev/audio.json c343eb1b97fe. Без сборки, LIVE NOT TESTED.

**[ГСШ-01](.astra/gsh01/integration/report.md) · 16.12.2026 · VERIFIED ON DISK** — Wwise03-GSH01 и исходники SDK EFB, один флаг D30KU_GSH_MODE. Stage f12a8d93de9e, AM bb86f5e25e03, панель c5b83aba92a6, отчёт 12681ca6688e. WwiseConsole без новых предупреждений, Node и QUICK PASS. DEV Audio All не переключён, банк и сборка не разрешены, LIVE OPEN. Откат — CAL-02 и .astra/gsh01/integration/before. RU03 отдельно.

**VOICE-01 RU03 · 16.12.2026 · OFFLINE** — [отчёт](.astra/voice01/ru03/report.md), Flight-B 8e2dd514b2e1, plan 79a9015cfed9. 271 RU, 62 из 46383. Сверка карт и 116 реплик, повтор PASS. Только RU. [ГСШ](.astra/gsh01/design/README.md) в песочнице, Actors 2367c3bba9a5. OPEN — 32 реплики отдельного ВП, отрисовка EFB, проверка EQ и LIVE. До разрешения без интеграции и сборок. Откат — B2, резерв ru03/before-state.md.

**VOICE-01 B2 · 16.12.2026 · OFFLINE** — [отчёт](.astra/voice01/fo46383/refine/report.md), Flight-B2 a7080a80f823, план 778c1c914d49. Исправлены ID 7 и 235 в refine/delta, остальные 269 из final. Проверены повторный рендер, ASR чисел, 826 SHA и 1652 маршрута. 12 из 44 реплик ВП из 46383. OPEN — 32 реплики, ENG, [проба одного переключателя ГСШ](.astra/gsh01/overlay/README.md), Wwise и LIVE. Без интеграции и сборок. Откат — оставить final, резерв refine/before-state.md.

**ГСШ-01 · 16.12.2026 · OFFLINE** — [переключаемый профиль ГСШ-А-18](.astra/gsh01/report.md) a98ccea355e8, Takeoff-AB 1b8e71cea01b. Запрошена опция EFB. По умолчанию выкл, СПУ отдельно. WAV и тест JS на имитации PASS. OPEN — исходник или точка расширения tu154_efb в tu154_native.wasm, Wwise и LIVE. Не интегрировано. Откат памяти .astra/gsh01/before-state.md.

**VOICE-01 / local B · 16.12.2026 · VERIFIED ON DISK** — [отчёт](.astra/voice01/fo46383/final/review.md) 94d383fd55f9, [демо](.astra/voice01/fo46383/final/Flight-B.wav) fe6cf8e75480, plan.json ae9f875dab00. 271 RU, из них 62 из 46383. Контроль 826 SHA и 1652 маршрутов, повторный рендер и QC PASS. OPEN — знак ID 7, ENG, тайминг ID 235, прослушивание и LIVE. До разрешения оставить активный комплект без изменений. ГСШ позже. Сборки и публикация запрещены. Резерв памяти в final/before-state.md.

**CAL-02 · 16.12.2026 14:53 MSK · Wwise03-CAL02 · VERIFIED ON DISK** — отдельный кандидат Wwise + Stage, cal02_author.py и cal02_media.py. AM f6df049bebb3, Stage 892d79247b4d. Проверка python -B cal02_author.py verify и QUICK PASS. 621 исходный SHA совпал. Журнал TEST-FLIGHT и §13. Откат — оставить DOOR02. DEV без изменений. OPEN — банк, проверка уровней предупреждений, отражений и РЭО в MSFS, Ryzen 5 5600. Резерв .astra/cal02/integration/before-doc/.

**CAL-02F · 16.12.2026 14:34 MSK · OFFLINE · баланс предупреждений принят** — пользователь слышит все пять сигналов и одобрил их громкость относительно двигателей во второй записи [КВС](.astra/cal02/dynamics/CAL-02F-WARNINGS-KVS.mp3) 8a74a91da5cb, WAV 5e471b8b0ba7. Эталон КАВ, маркер, РВ-5, короткая сирена и TAWS RUS. В check_warnings.py двигатели −8 дБ, фон −30 LUFS, цель каждого сигнала −20 LUFS с ограничением пика −5 dBFS, общий WAV −22 LUFS. SOLO только для диагностики. Первоначальный ALERTS не принят. Перенос в игру, LIVE и профиль Ryzen 5 5600 OPEN. Резерв .astra/cal02/dynamics/before-accept-KVS/.

**CAL-02F · 16.12.2026 14:30 MSK · OFFLINE · прослушивание OPEN** — [Отчёт](.astra/cal02/dynamics/report.md) f9094fd0ad33. CRUISE 3ee189c32e81 и ALERTS fdc7835a4853 по −24,0 LUFS, TP −10,5/−13,0 dBTP. Проверить КАВ и маркер на слух, РВ-5 в сумме до выходной коррекции +1,6 dBTP. Не переносить усиления демо на мастер. Лимиты и пороги сохранены, LIVE и профиль Ryzen 5 5600 OPEN. 621 SHA совпали. Без интеграции и сборки. Резерв .astra/cal02/dynamics/before-doc/.

**CAL-02E · 16.12.2026 14:24 MSK · OFFLINE · принят C на 30 и 150 м · 16.12.2026 14:26 MSK · LIVE OPEN** — Эталон C (20–30 с) — Доплер и отражение от земли. MIX D, [30 м](.astra/cal02/flyby/CAL-02E-30m.wav) 590e82127d35 и [150 м](.astra/cal02/flyby/CAL-02E-150m.wav) b7b258f540d1. Высота центрального двигателя, 80 м/с слева направо, N2 90 %, 60 м сбоку, ухо 1,7 м, c=343 м/с. Три пролёта по 10 с. A контроль с фиксированной задержкой, B время излучения из длины прямого пути, C дополнительно зеркальный путь −10 дБ с ФНЧ 4 кГц (гипотеза). На траверзе задержки 4,43 и 9,20 мс. Dry D один раз на путь. Общий gain, −19,3/−26,8 LUFS, TP −3,0/−14,3 dBTP. Проверены направление, совпадение исходных фаз на траверзе до фильтров, тон 1 кГц, 621 SHA. Локальная шина reflections при AGL от 3,035 м −200 дБ, посылка AM не подтверждена. Не дублировать эффекты без LIVE. cal02e.py (PYTHONPATH=.), levels.csv и checks.json рядом. Без переноса и сборки. Резерв .astra/cal02/flyby/before-accept/.

**CAL-02D · 16.12.2026 14:19 MSK · OFFLINE · B2 принят пользователем 16.12.2026 14:21 MSK** — [B2](.astra/cal02/mix/B2/CAL-02D-B2.wav) 3d2b02a93e63, [B/B2](.astra/cal02/mix/B2/CAL-02D-B-B2.wav) 32b84af90271. Только салонные воздуховоды и сопла BLEED-01 −3 дБ. КВС и БИ побитно совпали с B. РЭО, AIR-03, двигатели −8 дБ без изменений. Δ A-суммы нос/крыло/корма −0,53/−0,21/−0,12 дБ. cal02d_b2.py (PYTHONPATH=.) и checks.json рядом. 621 SHA совпали. LIVE OPEN. Без переноса и сборки. Резерв .astra/cal02/mix/B2/before-accept/.

**CAL-02D · 16.12.2026 14:17 MSK · OFFLINE · выбран B как основа B2** — [BALANCE](.astra/cal02/mix/CAL-02D-BALANCE.wav) ec2dbaf836f0 и [TIMBRE](.astra/cal02/mix/CAL-02D-TIMBRE.wav) 00735ac941a5. КВС, БИ, нос, крыло, корма по 12 с, A/B/C по 4 с. A = CAL-02B B (форма сигнала после поправки общего gain сверена в 5 точках), B заменяет штатную СКВ на BLEED-01 с обдувом РЭО, C добавляет к B +24 дБ только AIR-03. 440 KTAS, закрыто, двигатели −8 дБ, ВУ и АГР без изменений. У КВС C−B по A-сумме +0,41 дБ, 31,5 Гц +8,28 дБ. Проверить гул. TP −3,0/−12,5 dBTP. cal02d.py (PYTHONPATH=.), levels.csv и checks.json рядом. 621 SHA совпали. Без переноса и сборки. LIVE OPEN. Резерв .astra/cal02/mix/before-doc/.

**CAL-02C · 16.12.2026 14:12 MSK · OFFLINE · WALK и WINDOW приняты пользователем 16.12.2026 14:14 MSK** — [WALK](.astra/cal02/transitions/CAL-02C-WALK.wav) d75875c2ff76, 36 с, 440 KTAS, CAL-02B −8 дБ. КВС → БИ, дверь 5–7 с, салон до Z −9,5 м и обратно, закрытие 31–33 с. У БИ на одинаковых 4 с двигатели +5,45 дБ RMS при открытии. [WINDOW](.astra/cal02/transitions/CAL-02C-WINDOW.wav) dd324135ac19, 22 с, КВС, руление 12 узлов без крейсерской поправки. Открытие Л/П 2/7 с, закрытие Л/П 12/17 с. Приближённый HPF. Отдельный постоянный gain на файл, TP −3 dBTP. cal02c.py (PYTHONPATH=.), levels.csv, checks.json и door-check.json рядом. 621 SHA совпали. Без переноса и сборки. LIVE OPEN. Резерв .astra/cal02/transitions/before-accept/.

**CAL-02B · 16.12.2026 14:06 MSK · OFFLINE · выбран B в 14:08 MSK · двигатели −8 дБ в крейсерском режиме внутри самолёта** — [BALANCE](.astra/cal02/balance/CAL-02B-BALANCE.wav) 51efa3f23939 и [TIMBRE](.astra/cal02/balance/CAL-02B-TIMBRE.wav) daccbbf522f3. КВС, БИ, нос, крыло, корма, по 12 с. Внутри каждой точки A/B/C по 4 с, только двигатели 0/−8/−14 дБ. Штатная СКВ, AIR-03, электрика, 440 KTAS, N1 78 %, N2 90 %, int_G 0,90, закрыто. BALANCE общий gain, TIMBRE ≈−24 LUFS по фрагментам. TP −3,0/−13,6 dBTP. База CAL-01 A совпала по 4 общим точкам, 621 SHA без изменений. Генератор cal02b.py (PYTHONPATH=.), levels.csv и checks.json рядом. LIVE OPEN. Без переноса и сборки. Резерв .astra/cal02/balance/before-choice-B/.

**CAL-02A · 16.12.2026 14:02 MSK · OFFLINE · выбран C в 14:04 MSK** — только КВС, [B](.astra/cal02/CAL-02A-KVS-B.wav) a63d4225fd67 и [C](.astra/cal02/CAL-02A-KVS-C.wav) fffe6b389062. Изолированный реверс №1 → оба → №3. B общая позиция, C разнесение по двигателям и −3,01 дБ при совместной работе. Один внутренний WAV со сдвигом 1,37 с. Общий gain. Подробности .astra/cal02/KVS-BC.json, cal02a_kvs.py рядом. Хеши 621/621. Без переноса и сборки. Резерв .astra/cal02/before-choice-C/.

**CAL-02 · 16.12.2026 13:58 MSK · OPEN** — ветка cal-02 от WWISE-01 84a5ceb. MIX D сохранён. [Исходная проверка реверса](.astra/cal02/reverse-baseline.md). LIVE и прослушивание открыты. Без сборки. Резерв памяти .astra/cal02/before-entry.md.

**WWISE-01 · 16.12.2026 13:53 MSK · VERIFIED ON DISK · LIVE OPEN** — MIX D f17c5420f874 сохранён. 263/263 Stage, 358 Sound, 333 3D, 196 ссылок. [Аудит и LIVE](.astra/wwise01/report.md) SHA-256 b6cf9835f893. Лимит 16 и −70 дБ не применять без профиля Ryzen 5 5600. Проверить реверс №3 внутри. CAL-02 не начат. Сборка отдельно по разрешению.

**16.12.2026 · Удалённая работа.** MSFS пока недоступен. Мод собирать только по явной команде пользователя. До неё — локальные сэмплы, анализ и проверки без сборки.

**Оркестрация · 16.12.2026** — постоянный приоритет Antigravity (Hydrogen High / Neon High), затем GPT. Astra координирует и проверяет. Разовый режим AIR-03 заменён правилом AGENTS.md §3. Условия передачи данных сохранены.
**Лимиты Antigravity** — при исчерпании обязательно сразу уведомить пользователя в чате до переключения модели (AGENTS.md §4).

**Постоянный критерий приёмки · 16.12.2026** — единая физически правдоподобная звуковая картина самолёта с реакцией на среду, состояние систем и положение слушателя. Проверять психоакустику в общей смеси, маскировку, тембр, локализацию и непрерывность переходов. Расчёт дополнять сравнением на слух при одинаковом микшере и отдельным тестом тембра при равной громкости. Подробности в §13 CAL-01 MIX.

**Производительность · WWISE-01 и далее** — минимальный целевой процессор AMD Ryzen 5 5600. Лимиты голосов и бюджет DSP определять по профилированию на этом уровне производительности. Методика в PROMPT-WWISE-01.md, пункт E. Проверка на целевом CPU открыта.

**Очередь · 16.12.2026 13:16 MSK** — CAL-01 MIX D одобрен и перенесён в исходники. LIVE OPEN. Крейсер B/C и направленность JET A/B отдельные, не переносились. MOTOR-07 после испытаний двигателей. Сборка только по прямой команде.

**CAL-01 MIX D · VERIFIED ON DISK** — Wwise03-DOOR02/Attenuations/D30KU_Tu154M.wwu f17c5420f874. Только VolumeDry профилей 5–11, 18 слоёв впуска и 14 выхлопа. cal01_d.py verify, SPACE-04 и QUICK PASS. WAV 6ea11e79921e и 54bde267a3d6 совпали побитно. Резерв .astra/cal01/D/before/, откат в §13. DEV и банк без изменений.

**CAL-01 ATT · OFFLINE** — cal01_audit.py, cal01_curves.py, cal01_library.py. Исторические варианты B/C и резервные профили не переносились. cal01_library.py привязан к исходнику до D. Актуальный аудит в .astra/cal01/D/audit/.

**CAL-01 JET** — cal01_jet.py → .astra/cal01/jet/CAL-01-JET-AB.wav (cad08f1a5d74), CAL-01-JET.png, field.csv, spectrum.csv. Модель по ориентирам пользователя, без подтверждения абсолютного SPL. При привязке к 27,5 м/45° на 100 м B тише A на 14,3 дБ. Внутренние уровни не пересчитаны. Откат и допущения в §13, Wwise и DEV без изменений.

**CAL-01** — cal01.py, cal01_flight.py → .astra/cal01/CAL-01-BC.html и CAL-01-BC.wav (f49eebc46576). B — с BLEED-01, C — пробное ослабление двигателей на 16 дБ с общим выравниванием по КВС. В заднем проходе +10,9 / +6,6 дБ к КВС. Исходный баланс и таблицы A/B сохранены. Данные относительные, без MSFS и выходного микшера. Коррекция не применена. Условия и откат в §13.

**BLEED-01 · OFFLINE · принято с условием близкой дистанции** — bleed01_preview.py → .astra/bleed01/BLEED-01.wav (92 с, 2eae4eb65918), BLEED-01-distance.wav (20 с, 0259941e8381). Прежний уровень ТХ и продувки только вплотную к выходу под крылом. Внутренние сцены побитно сохранены. Проверки и откат в §13, ограничения в .astra/bleed01/signals.md. Телеметрия и интеграция открыты. Wwise и DEV без изменений.

**HYDRO-01 · OFFLINE** — hydro01_preview.py → .astra/hydro01/HYDRO-01.wav (84 с, f7bb62a42fa3), HYDRO-01-distance.wav (52 с, 0bb068700e59). Пользователь одобрил звучание с условием максимума НС только вплотную к отсеку. Условие учтено в демо, внутренние сцены побитно сохранены. Сигналы и откат в .astra/hydro01/signals.md и §13. Работа и нагрузка НС требуют телеметрии. Wwise и DEV без изменений.

**SPACE-04 / ELEC-04 · 16.12.2026 11:58 MSK · VERIFIED ON DISK · LIVE OPEN**

Wwise03-DOOR02, 22 пространственных маршрута, 16 новых WAV. ВУ по бортам и структурный фон, реле двух ВУ и резерва, АКБ, ПТС, ПО, АГР и три вентилятора. AM c3440a203f75, Events 6f2c65d33baf, ATT b20544ebaabb, GP 9a93ff825b63, mediaid a086816ec202, Stage/sound.xml 126aeb66668e, TU154M_2024_ext.xml cfe797b929a7. QUICK и 29 тестов PASS. Без сборки, DEV PANEL-02 / MOTOR06. Демо .astra/space04/SPACE04-ELEC04.wav 860adac1db82, офлайн-демо принято пользователем 16.12.2026 12:01 MSK. Откат .astra/space04/before/ по §13. Следующий этап — HYDRO-01.

**PANEL-06 C · 16.12.2026 11:34 MSK · VERIFIED ON DISK · LIVE OPEN**

Принят C, −3,99 дБ на 2 м. Wwise03-DOOR02, 164 позиционные связи для 156 LVar и три общих маршрута. AM 0ea0d7c15c00, Events a721d61ec8e4, ATT 148770cdd0c7, Stage/sound.xml 987ba8a9d6dc, TU154M_2024_ext.xml 1754a4cf1a18. QUICK и 19 тестов PASS. DEV PANEL-02 / MOTOR06, без сборки. Откат .astra/panel06/before-C/ по §13. Следующий этап — ELEC-04, реле и контакторы.

**SPACE-03 C · 16.12.2026 11:14 MSK · VERIFIED ON DISK · LIVE OPEN**

Wwise03-DOOR02, Actor-Mixer D30KU_Tu154M.wwu a63edcafd424, Attenuations D30KU_Tu154M.wwu 1baf490a8c61. У задних иллюминаторов ближний канал +2,63…3,10 дБ в офлайн-проверке. Эталон .astra/space03/SPACE03-C.wav 3daf2e3f757a. Банк и мод не собирались, DEV PANEL-02. Откат .astra/space03/before-C, см. §13.

**PANEL-05 B · 16.12.2026 11:07 MSK · VERIFIED ON DISK · LIVE OPEN**

Wwise03-DOOR02, только вариативность трёх текущих WAV rot_big, metal2 и plastic. По 8 вариантов, исключены два последних. AM eeb84ecf7734, Stage/sound.xml 36d846ab464f. Замены C/D не применялись. Банк и мод не собирались, DEV PANEL-02. Откат .astra/panel05/before-B, см. §13.

**PANEL-04 C · 16.12.2026 10:55 MSK · VERIFIED ON DISK · LIVE OPEN**

Wwise03-DOOR02, 6 белых насадок из .astra/panel03/accepted-G/sleeves.csv. D −9 дБ, 4 варианта из профилей 2 и 4. Модель f9992e1f533b, Stage/sound.xml e127e8f622fc. Один импульс clk_metal → один маршрут. Окно 35 мс от изменения raw до импульса. DEV PANEL-02, без сборки. Откат .astra/panel04/before-C, см. §13.

**PANEL-03 G · 16.12.2026 10:50 MSK · VERIFIED ON DISK · LIVE OPEN**

Wwise03-DOOR02, btn_small → panel_small_g, 4 нажатия G, исключены два последних. AM acdb4e1a5443, Events 744518fc4cc9, Stage/sound.xml 8a9702259246, FlightSim.mediaid 4b5c10db1fb4. Без сборки и изменений DEV. Демо D .astra/panel03/accepted-G/sleeves-ABC.wav 4554a06f904d. Карта sleeves.csv.  См. §13.

**AIR-03 B · Neon High · 16.12.2026 10:28 MSK · VERIFIED ON DISK · LIVE OPEN**

Wwise03-DOOR02, Actor-Mixer D30KU_Tu154M.wwu 24308c61d9c9. Три кривые Volume от D30KU_WINDOW_TAS для air02_low/mid/high. Эталон .astra/air03/AIR03-B.wav f7231ad6bf2f. Банк и мод не собирались, DEV PANEL-02 / MOTOR06. Резерв .astra/air03/before-B/. См. §13.

**ELEC-03 B2 · 16.12.2026 10:01 MSK · VERIFIED ON DISK · LIVE OPEN**

Wwise03-DOOR02, 7 дорожек АКБ/ПО/ПТС/преобразователей. Вход 2,8 с от T154SND_inverters_LP, 57 точек sin³, без повтора при зацикливании. Модель 2d418f8f474b, Stage/sound.xml 583b82b4e108. Эталон .astra/elec03/smooth/ELEC03-B2.wav 62039a2d79f0. Банк и мод не собирались, DEV PANEL-02 / MOTOR06. Откат .astra/elec03/before-B2/. См. §13.

**GPU-06 B · 16.12.2026 09:47 MSK · VERIFIED ON DISK · LIVE OPEN**

Wwise03-DOOR02 включает GPU-06 B, выбранный по одобрению полного цикла. Снятие нагрузки возвращает IDLE. При удалении РАП после работы — выбег 8,19 с. Модель ebb188aa6a29, Stage/sound.xml bf08ef34fc37. Резерв .astra/gpu06/before-B/. Банк и мод не собирались, DEV остаётся PANEL-02 / MOTOR06.

**GPU-05 B · 16.12.2026 09:35 MSK · принят · VERIFIED ON DISK · LIVE OPEN**

Wwise03-DOOR02 включает GPU-05 B. Начало пуска +7 дБ с возвратом к исходному уровню к 3,55 с. Нагрузка по тумблеру и лампе new2, с защитой от проверки ламп. Модель 69e4935ff26b, Stage/sound.xml f85865b83e7a. Резерв .astra/gpu05/before-B/. Банк не генерировался. DEV пока PANEL-02 / MOTOR06. Далее по команде проверить лицензию, собрать банк и синхронно перенести PCK и оба XML.

**Wwise · 16.12.2026 09:13 MSK · очистка архивов**

11 старых проектов выведены из работы. В архивных Originals одинаковые WAV связаны жёсткими ссылками. Не редактировать их на месте. Сохранить .astra/wwise-retired-20261216 и .astra/retire_wwise.py. QUICK и wwise_current.py test на копии прошли. Подробности в §13.

**DOOR-02 C · 16.12.2026 09:05 MSK · принят · WWU VERIFIED ON DISK · LIVE OPEN**

Wwise03-DOOR02/Attenuations/D30KU_Tu154M.wwu c76e432497df. При открытой двери уровень растёт от БИ до хвоста во всех 141 точках для каждого из трёх режимов. Демо C совпадают побитово. DEV остаётся PANEL-02 с PCK MOTOR06. Далее по команде подготовить банк из DOOR02 и проверить в MSFS. Откат к неизменённому MOTOR06.

**PANEL-02 · 16.12.2026 08:55 MSK · DEV VERIFIED ON DISK · LIVE OPEN** — 49 пар CAP-07 C. Модель c26f120d6fdb, sound.xml ba71bc80760e, PCK MOTOR06 12de99cd0281. QUICK PASS. Откат через astra.py rollback MOTOR06. Packages MOTOR02. В MSFS проверить ход и дубли. См. §13.

## MOTOR-06 C2 и цикл ВСУ · 16.12.2026 · VERIFIED ON DISK

Утверждён C2 с мягким началом и низкочастотным слоем до малого газа. Три комплекта starter/burn/body, C2-E1..3.wav, .astra/motor06/pcm/verification.json. ВСУ — 46383-367 VSU_Strt (6,6–33,6 с) и 46383-366 VSU_Shut (11 с), раздельные события внутри и снаружи, установившийся гул APU06. Логика в TU154M_2024_ext.xml использует RPM модели, начало после 10 отсчётов ≤1%, рост до 2%, спад ниже 95%, защита от горячей загрузки. На быстром разгоне стартовая запись уходит при 95% либо по таймеру 27 с. Проверить смену камеры и прерванный пуск в MSFS.
Wwise03-MOTOR06 и DEV PackageSources, 210 media, 69 событий, 30 RTPC. PCK 12de99cd0281, sound.xml 7c2393a8ce54, модель 61817677b476. motor06_build.py, motor06_pcm.py, motor06_check.py, apu_cycle.py, test_apu_cycle.py. QUICK, повторная сборка, 6 тестов ВСУ, проверка GPU и временный откат PASS. SDK Packages пока MOTOR02, VFS недоступна, FULL и LIVE новой версии не выполнены.
Личный ZIP .astra/releases/MOTOR06-0.5.9/Tu154M-MOTOR06-0.5.9-Community.zip (8a8481f81b2438f20ec299dd855d3f744e4374211a8fdccfb48a857bc9a654ad), проверены 977 записей и хеши. Держать активным один звуковой патч. Откат Community — вернуть 0.5.8. DEV — python -B astra.py rollback MOTOR05, модель до изменений хранить в .astra/motor06/TU154M_2024_ext.xml. После переключения DEV собрать и смонтировать проект.

**Решение 16.12.2026** — Для новых банков не применять лимит Trial в 200 медиафайлов. 199 — состав MOTOR‑05. Использовать доступные функции Wwise в рамках Academic Non-Commercial и совместимости MSFS 2024.

**Wwise Academic Windows · 15.12.2026** — MOTOR05, срок до 01.06.2027. На временной копии WwiseConsole 2022.1.13.8454 сгенерировал 201 уникальный Media ID, XML и DIDX совпали. Exit 1, Init MissingPlugin Convolution Reverb, предупреждения кривых и кэша. В рабочем банке 199. Внимание, локальные FlightSim.wproj MOTOR05 и R1B-Long2x содержат ключ, второй отслеживается Git. Исключить из коммитов и публикации. Не выводить diff с ключом.

## MOTOR-05 D · 15.12.2026 · VERIFIED ON DISK

Согласован вариант D. Внешний свист takeoff + 46383-424, сохранены кривые N2, 199 media, заменён только 129000094. Конусы 5/6 для 18 голосов, 300°/330°/−96 дБ. От оси каждого двигателя сзади ±15° подавление, от 15° до 30° переход. Вблизи границы секторов расходятся. Кабина, выхлоп, пуск и ВСУ без изменений относительно APU06. Слабый внешний пуск OPEN.
Wwise03-MOTOR05 и DEV All, PCK 0610d83e989a, XML 77b4e295d9a3. motor05_build.py, motor05_check.py, motor05_preview.py. Проверены бинарные отличия и повторная сборка. FULL FAIL только на XML/PCK в SDK Packages (MOTOR02), оставшиеся тесты PASS отдельно. Логи .astra/motor05/{full,remaining}.log. Для DEV нужен Build and Mount, затем VFS, FULL и LIVE. Сравнение .astra/motor05/APU06-MOTOR05.wav моделирует проход через корму на 45 м, 95% N2, линейная интерполяция амплитуды. Проверка воспроизведения в MSFS OPEN.
Локальный .astra/releases/MOTOR05-0.5.8/Tu154M-MOTOR05-0.5.8-Community.zip, SHA-256 5b934eeae14ec4710e8ca1aabd1e250f1a5ecfc723e9d9a1aa1c2b4a45b19fd1. Проверены 977 записей layout и содержимое ZIP. Для теста включить только этот патч и базовый самолёт. Откат Community — вернуть 0.5.7, DEV — python -B astra.py rollback APU06.

## APU-06 · 15.12.2026 · VERIFIED ON DISK

ВСУ ещё −3 дБ относительно MOTOR04, суммарно −6 дБ. Wwise03-APU06 и DEV All, PCK 56108710fb2c, XML 77b4e295d9a3. QUICK PASS, 199 исходных медиа без изменений, PCM кабины и обеих форточек −3 дБ, проверена внешняя кривая. Локальный Community ZIP .astra/releases/APU06-0.5.7/Tu154M-APU06-0.5.7-Community.zip (9dc2f8929220), 977 записей, хеши проверены. Включать только один патч. Откат DEV — python -B astra.py rollback MOTOR04, Community — вернуть 0.5.6. MSFS OPEN. Слабый внешний запуск по отзыву пользователя, B/C только демо start_ext_preview.py в .astra/apu06, выбор ожидается.

**Community MOTOR-04 · 15.12.2026 · VERIFIED ON DISK** — Личная сборка 0.5.6 из PackageSources e8ae7de. `.astra/releases/MOTOR04-e8ae7de/Tu154M-MOTOR04-0.5.6-Community.zip` (SHA-256 f9e1491d8991). Проверен ZIP, установка и прослушивание OPEN. Не совмещать с DEV или 0.5.4. [Приватный предварительный релиз v0.5.6](https://github.com/chegevarko1982/D30KU_TOOLS/releases/tag/v0.5.6) — 4 файла, тег e8ae7de и SHA-256 ZIP сверены.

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
