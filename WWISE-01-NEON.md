# WWISE-01 · Технический план пилота E1 Inside Starter (MSFS 2024)

**Область:** перевести **только один** элемент — `E1 Inside Starter` (`d30_e1_left_inside_starter`) — на `WwiseData="true"`, сохранив в режиме `WwiseData="false"` все остальные ~1900 legacy-слоёв текущего `sound.xml` (включая E1 Outside Starter, E2/E3 Starter, ignition, рабочие лупы и ВСУ).  
**Базовая среда:** MSFS 2024 SDK `1.8.2` (`C:\MSFS 2024 SDK\version.txt`), DEV-пакет `zz-tu154m-d30ku-sound-dev`.

---

## 1. Анализ текущего `sound.xml` и пакета

В [sound.xml](file:///F:/D30KU_TOOLS/Tu154M-v0.5.5-Full/SDK-Dev/SDKProject/PackageSources/Audio/sound.xml):
- `<SoundInfo Version="1.0">` сейчас **не содержит** секции `<WwisePackages>`.
- Целевой блок в `<EngineSoundPresets>`:
  ```xml
  <Sound WwiseData="false" WwiseEvent="Starter" FileName="d30_e1_left_inside_starter"
         EngineIndex="1" Continuous="false" ViewPoint="Inside"
         FadeOutType="2" FadeOutTime="0.7" FullScaleDistance="10"
         CustomSuffix="d30_e1_left_inside_starter">
    <VolumeCurve LocalVar="T154SND_eng_mix">
      <Point SimValue="0" Output="0" />
      <Point SimValue="1" Output="56" />
    </VolumeCurve>
  </Sound>
  ```
- В [zz-tu154m-d30ku-sound-dev.xml](file:///F:/D30KU_TOOLS/Tu154M-v0.5.5-Full/SDK-Dev/SDKProject/PackageDefinitions/zz-tu154m-d30ku-sound-dev.xml) группа `Tu154MAudioCopy` (`Type="Copy"`) копирует всё из `PackageSources\Audio\` в `SimObjects\Airplanes\TU154M_NATIVE\common\sound\`. Значит, сгенерированный `.PC.PCK` достаточно положить в `PackageSources\Audio\` — он автоматически попадёт в `common/sound/` и `layout.json` при сборке DEV-пакета.

---

## 2. Имена пакета, банка и событий Wwise

По правилам MSFS 2024 SDK (`<YourCompanyName>_<YourAircraftName>`):

| Сущность | Значение для пилота WWISE-01 | Примечание SDK |
|---|---|---|
| `<MainPackage Name="..."/>` | `D30KU_Tu154M` | Формат `<Company>_<Aircraft>`, без пробелов и спецсимволов |
| Имя SoundBank в Wwise | `D30KU_Tu154M` | Должно совпадать с `MainPackage Name` |
| Выходной файл пакета | `D30KU_Tu154M.PC.PCK` | Собирается через FilePackager и кладётся в `PackageSources\Audio\` |
| `WwiseEvent` в XML | `Starter` | Стандартный пресет `<EngineSoundPresets>` → базовый шаблон `eng{EngineIndex}_starter` |
| `EngineIndex` / `ViewPoint` | `EngineIndex="1"` / `ViewPoint="Inside"` | Только левый двигатель №1, только кабина |
| `CustomSuffix` в XML | `inside` | Разводит Inside/Outside и устраняет коллизии имён событий |
| Итоговое событие в Wwise | `Play_D30KU_Tu154M_eng1_starter_inside` | Формула SDK: `Play_<MainPackage>_eng<Index>_starter_<CustomSuffix>` |

> **Почему `CustomSuffix="inside"` вместо `d30_e1_left_inside_starter`:** короче, читаемее в Profiler и явно соответствует схеме `Play_<MainPackage>_eng1_starter_<CustomSuffix>`. Важно: событие в Wwise Authoring должно быть названо **символ-в-символ** `Play_D30KU_Tu154M_eng1_starter_inside` (action `Play` на Sound SFX с импортированным `d30_e1_left_inside_starter.wav`, `Loop = false` для соответствия `Continuous="false"`).

---

## 3. Шина (Master-Mixer Hierarchy) и позиционирование

- **Обязательная база проекта:** создавать Wwise-проект **не с нуля**, а строго на базе официального `WwiseSampleProject` из MSFS 2024 SDK Samples (в текущем `C:\MSFS 2024 SDK` папка `Samples` не установлена — потребуется скачать SDK Samples перед сборкой банка).
- **Запрет SDK:** **никогда** не маршрутизировать звук напрямую в родительские шины (`Master Audio Bus`, `game`, `game_sfx`, `aircraft_wwisedata`, `aircraft_wwisedata_player`, `inside`, `engine_inside`) и **не редактировать** структуру `Master-Mixer Hierarchy` (пользовательские шины симулятор не распознаёт).
- **Целевая шина для E1 Inside Starter:** дочерняя шина под `...\aircraft_wwisedata_player\inside\engine_inside\...` — использовать профильную дочернюю шину из `WwiseSampleProject` (ориентир SDK: `combustion_inside` либо выделенная дочерняя шина стартера под `engine_inside`, если она присутствует в шаблоне MSFS 2024 — зафиксировать точное имя при открытии `WwiseSampleProject`). Это гарантирует работу игрового микшера Engines и внутрикабинной реверберации/динамики.
- **Позиционирование и затухание:** 3D Position (`Listener Relative Routing`), внутренний ShareSet затухания из шаблона (ориентир SDK: `aircraft_player_inside_3m_spread50_focus70` или аналог для `Inside`), `Volume` откалибровать на эквивалент legacy `Output="56"` (≈ `−5 dB` относительно `Output="100"` в линейной шкале FSX/Wave Data).

---

## 4. RTPC (Game Parameters)

При `WwiseData="true"` блок `<VolumeCurve>` **не используется** (он относится к Wave Data pipeline); вместо него используются `<WwiseRTPC>`:

1. **Обязательный RTPC (гейт/микшер модели):**
   - `LocalVar="T154SND_eng_mix"` → `RTPCName="D30KU_T154SND_ENG_MIX"` (без `Units` и `Index`, как требует SDK для `LocalVar`).
   - В Wwise на Sound SFX повесить RTPC `Voice Volume`: `0.0 → −96 dB` (или `−200 dB`, тишина), `1.0 → 0 dB` (номинал, эквивалент legacy `Output=56`).
2. **Опциональный диагностический RTPC (для контроля в Profiler и будущей настройки):**
   - `SimVar="TURB ENG N2"` `Units="PERCENT"` `Index="1"` → `RTPCName="SIMVAR_TURB_ENG_N2_1"`.
   - На этапе пилота можно оставить без кривой (только мониторинг в Profiler) либо завести мягкий фильтр/фейд позже.
3. **Опциональный mod-owned RTPC для живого тюнинга (без пересборки банка):**
   - `LocalVar="D30KU_WWISE_E1_STARTER_GAIN"` → `RTPCName="D30KU_E1_STARTER_GAIN"` (при неинициализированной LVAR `0.0 → 0 dB`, `−12..+6` дБ или `0..1` аттенюация — безопасный дефолт на `0.0`).

---

## 5. Фрагменты XML для пилота (только E1 Inside Starter)

### 5.1. `sound.xml` — добавление `<WwisePackages>` в `<SoundInfo>`
```xml
<?xml version='1.0' encoding='utf-8'?>
<SoundInfo Version="1.0">
  <WwisePackages>
    <MainPackage Name="D30KU_Tu154M" />
  </WwisePackages>
  <EngineSoundPresets>
```
*(Все остальные секции и ~1900 элементов `WwiseData="false"` остаются без изменений.)*

### 5.2. `sound.xml` — замена ТОЛЬКО блока `E1 Inside Starter` в `<EngineSoundPresets>`
```xml
    <Sound WwiseData="true"
           WwiseEvent="Starter"
           EngineIndex="1"
           ViewPoint="Inside"
           Continuous="false"
           FadeOutType="2"
           FadeOutTime="0.7"
           CustomSuffix="inside">
      <WwiseRTPC LocalVar="T154SND_eng_mix" RTPCName="D30KU_T154SND_ENG_MIX" />
      <WwiseRTPC SimVar="TURB ENG N2" Units="PERCENT" Index="1" RTPCName="SIMVAR_TURB_ENG_N2_1" />
    </Sound>
```
*(Атрибуты `FileName`, `FullScaleDistance` и `<VolumeCurve>` удаляются у этого одного `<Sound>`, т.к. за них отвечает Wwise; `E1 Outside Starter` и `E2/E3 Starter` остаются `WwiseData="false"`.)*

### 5.3. `PackageDefinitions\zz-tu154m-d30ku-sound-dev.xml`
Изменений **не требуется**: существующий `<AssetGroup Name="Tu154MAudioCopy">` (`Type="Copy"`) автоматически скопирует `PackageSources\Audio\D30KU_Tu154M.PC.PCK` и обновлённый `sound.xml` в `SimObjects\Airplanes\TU154M_NATIVE\common\sound\`.

---

## 6. Пошаговый план пилота WWISE-01

1. **Подготовка инструментария:** установить Wwise `2022.1.x` (точный билд сверить со страницей *Setting Up Wwise* для MSFS 2024 SDK 1.8.2) и MSFS 2024 SDK Samples (`WwiseSampleProject`).
2. **Сборка минимального банка:** скопировать `WwiseSampleProject`, переименовать пакет/банк в `D30KU_Tu154M`, импортировать `d30_e1_left_inside_starter.wav` (48 kHz mono), направить в дочернюю шину под `engine_inside`, создать событие `Play_D30KU_Tu154M_eng1_starter_inside`, привязать RTPC `D30KU_T154SND_ENG_MIX`, сгенерировать SoundBank + упаковать `D30KU_Tu154M.PC.PCK`.
3. **Правка DEV-источника (с бэкапом):** положить `D30KU_Tu154M.PC.PCK` в `PackageSources\Audio\`, внести 2 фрагмента из §5 в `sound.xml`, собрать DEV-пакет (`Build and Mount`), перепроверить SHA256 `sound.xml` и наличие `.PC.PCK` в VFS Projection.
4. **Проверка в симе + Wwise Profiler:** загрузить Ту-154М, подключить Wwise Remote, выполнить пуск двигателя №1 из кабины, затем проверить E1 снаружи и E2/E3 внутри (регрессия legacy).
5. **Откат:** удаление `D30KU_Tu154M.PC.PCK` и возврат `sound.xml` из бэкапа полностью восстанавливают исходное состояние.

---

## 7. Риски и меры контроля

1. **Несовпадение минорной версии Wwise:** MSFS 2024 требует строгой совместимости версии SoundBank (семейство `2022.1.x`); банк из другой мажорной версии (например, `2023.1`/`2024.1` или `2019.2`) не загрузится — проверять в `Profiler → Soundbanks` и `Capture Log`.
2. **Гибридный режим (`WwiseData="true"` + `"false"` в одном `sound.xml`):** атрибут задаётся на каждом `<Sound>`, но возможна специфика `<SoundInfo Version="1.0">` vs `0.1` или конфликт с базовым `tu154m-fs-native` при наличии в нём другого `.PC.PCK` — проверить VFS `common/sound/` на отсутствие чужого `<MainPackage>` и сверить загрузку обоих пайплайнов (E1 Inside Wwise + E2/E3 legacy).
3. **Несовпадение имени события:** малейшая ошибка в `Play_D30KU_Tu154M_eng1_starter_inside` (регистр, лишний `_`, неверный `CustomSuffix`) даст тишину и ошибку `Event ID not found` в `Capture Log`.
4. **Остановка one-shot стартера (`Continuous="false"`):** при отключении стартера сим шлёт Stop с `FadeOutTime="0.7"`; если в Wwise контейнере случайно включён `Loop`, звук может не остановиться корректно — проверять `Voice Active → Stopped` в `Voices Graph`.
5. **Дефолт `T154SND_eng_mix` и калибровка громкости:** если `T154SND_eng_mix = 0` до инициализации модели, RTPC должен глушить звук (`−96 dB`); при `1` уровень должен соответствовать legacy `Output=56`, иначе возможен перегруз или провал на фоне ВСУ.
6. **Отсутствие `WwiseSampleProject` локально:** в `C:\MSFS 2024 SDK` сейчас нет `Samples`; попытка собрать проект без шаблона сломает `Master-Mixer Hierarchy` и глобальный микшер сима.

---

## 8. Критерии приёмки в Wwise Profiler (PASS / FAIL)

Подключение: запустить MSFS 2024 в DevMode → в Wwise Authoring нажать **Remote Connections (`Ctrl+Shift+R`)** → подключиться к процессу симулятора.

- **[PASS 1 — SoundBank загружен]:** во вкладке **Advanced Profiler → Soundbanks** (при необходимости включить в `Project → Profiler Settings`) присутствует `D30KU_Tu154M` (именованный, не `Unknown`).
- **[PASS 2 — Событие без ошибок]:** при запуске стартера №1 в кабине в **Capture Log** фиксируется `PostEvent` для `Play_D30KU_Tu154M_eng1_starter_inside` и **отсутствуют** ошибки `Event ID not found`, `Bank not found`, `Failed posting event`.
- **[PASS 3 — Голос и шина]:** в **Voices Graph** появляется активный голос `d30_e1_left_inside_starter`, проходящий через дочернюю шину под `engine_inside` (не напрямую в `engine_inside` / `inside` / `Master Audio Bus`).
- **[PASS 4 — Живые RTPC]:** в **Game Syncs / RTPC** (или **Capture Log** с фильтром SetRTPC) отображаются реальные значения `D30KU_T154SND_ENG_MIX` (`1.0` при активном миксе) и `SIMVAR_TURB_ENG_N2_1` (плавный рост `0 → ~25%` на раскрутке).
- **[PASS 5 — Корректный Stop и отсутствие регрессии]:** при выключении стартера голос плавно завершается (`~0.7 с`) и исчезает из **Voices Graph**; при переключении вида наружу (`E1 Outside Starter`) и пуске №2/№3 внутри legacy-звуки (`WwiseData="false"`) продолжают работать штатно.

---

## 9. Источники

1. MSFS 2024 SDK Documentation (`docs.flightsimulator.com/msfs2024`): *Using Wwise*, *Setting Up Wwise*, *Additional Wwise Tools (Wwise Profiler)*, *Sound Definitions (`sound.xml`, `<WwisePackages>`, `<MainPackage>`, `<EngineSoundPresets>`, `CustomSuffix`, `<WwiseRTPC>`, `WwiseData`)*, *Master-Mixer Hierarchy & Audio Busses*.
2. Audiokinetic Wwise Documentation (`audiokinetic.com`): совместимость версии Wwise `2022.1.x` с MSFS.
3. Локальные файлы проекта: [sound.xml](file:///F:/D30KU_TOOLS/Tu154M-v0.5.5-Full/SDK-Dev/SDKProject/PackageSources/Audio/sound.xml), [zz-tu154m-d30ku-sound-dev.xml](file:///F:/D30KU_TOOLS/Tu154M-v0.5.5-Full/SDK-Dev/SDKProject/PackageDefinitions/zz-tu154m-d30ku-sound-dev.xml), `C:\MSFS 2024 SDK\version.txt` (`1.8.2`).
