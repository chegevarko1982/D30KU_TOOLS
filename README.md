# Tu154M Immersive Sound Overhaul

**[Полный проект с медиа для другого ПК](docs/PORTABLE.md)** · [Скачать приватный комплект LIVE-01](https://github.com/chegevarko1982/D30KU_TOOLS/releases/download/live01-portable-20261218/D30KU-LIVE01-full-20261218.zip)

Рабочая версия LIVE-01 для MSFS 2024 объединяет звуковой банк MOTOR-11, EFB, ГСШ, ELEC-07, PANEL-08 и автономный модуль D30KU. Активный проект находится в `DevMode/`. Исходники Wwise находятся в `WwiseProject/`.

Для локальной проверки выполните `python -B astra.py check QUICK`. Сборка требует локальных WAV, EFB, исходного модуля панели и лицензии Wwise. Один клон Git не содержит этих файлов.

- [Текущий статус](ASTRA-STATE.md)
- [Подготовка, сборка, обновление самолёта и откат](docs/UNIFIED.md)
- [История изменений](CHANGELOG.md)
- [Журнал испытаний](docs/TEST-FLIGHT-Tu154M.md)

[Инструменты для агентов](docs/AUDIO-TOOLS.md) · Wwise WAAPI, GWwise MCP, запись SimConnect и WASAPI, сравнение запусков и границы облачного прослушивания.

## AudioMCP · `tu154_audio`

[Локальный MCP-сервер](AudioMCP/README.md) предоставляет [20 инструментов](AudioMCP/docs/TOOLS.md) для анализа, обработки, создания петель и акустического моделирования. На новом ПК с Python 3.13 запустите из корня `AudioMCP\INSTALL.cmd`, затем `AudioMCP\DIAG.cmd`. Установщик зарегистрирует сервер в OpenCode 2 для этого проекта.

Для проверки попросите агента BB вызвать `tu154_audio.audio_info` для `AudioMCP/fixtures/440 Гц.wav`. Локальные измерения работают без ключей API. [Инструкции для агентов](AGENTS.md) · [Результаты испытаний](AudioMCP/docs/TEST_REPORT.md).

## Интерактивный 360° стенд конусов, ВСУ и РУД (`Cone Studio`)

Локальный WebAudio-стенд для прослушивания и подбора конусов направленности 3 двигателей Д-30КУ-154 и ВСУ ТА-6А в реальном времени поверх реальных WAV, геометрии `e1/e2/e3` и `lpf_map.json` (read-only, не меняет `WwiseProject/` и `DevMode/`):

- Запуск: `Open ENG CAL\cone_studio\start_cone_studio.bat` или `python -B "Open ENG CAL\cone_studio\server.py" --port 8765` → открыть `http://127.0.0.1:8765`
- Подробности: [Open ENG CAL/cone_studio/README.md](Open%20ENG%20CAL/cone_studio/README.md) · экспорт пресета: `Open ENG CAL\out\cone_studio_export.json`

Установка в Community не выполняется автоматически.
