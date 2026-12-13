# Tu154M · DEV-01 (P0) · 2026-12-13 12:07 MSK

Корень F:\D30KU_TOOLS, комплект Tu154M-v0.5.5-Full. MASTER RUNBOOK §I.5, AGENT-PROMPT и TEST-FLIGHT прочитаны из Tu154M-Agent-Handoff-2026-12-13.zip.
bb proj_wspded3k8i / env_5ukkht4vtb. Координатор thr_f3cu2rzjve (bb показывает gpt-6.3-astra medium default вместо указанной 6.2, настройки сохранены). Инженер thr_vkdb9h7ca8 acp-antigravity gemini-4-hydrogen default, idle. READY/ACK и оба auto-уведомления получены. Снимок инженера проверен локально. Повторно использовать поток.

## Журнал DEV-01

- a VERIFIED ON DISK. python -B SDK-Dev/dev_project.py check из Full прошёл, 1073 ссылки WAV. DEV 0.5.5 SIMOBJECTS_PATCH зависит от tu154m-fs-native 0.1.0, установлен самолёт 0.10.0. SDK 1.8.2 (2634044), C:\MSFS 2024 SDK. MSFS 1.9.36.0, DevMode=true по RunningSession.
- SHA256 PackageSources/Audio/sound.xml = output CB4BE01649423D815A02D873D0FBFFC28A2AABFF02FE919BF3A630352F1D929A. Активный mute на диске. Только GPU 09/10/11 Output 25→0 и форматирование.
- SHA256 Baseline/before_gpu_probe.xml = Baseline/sound.xml = release 0.5.4 365ECEDABC83E23DB54CFC3F7BF9DB416637111B620928C4FEDB6D09074E7F29. Stock 0AA88E039DDA5340917009ECD56134DB1742B4343AF5861A85118466508468FC.
- b OPEN. 12:04 MSK на снимке MountPoints только tu154m-fs-native и zzz-tu154m-aeroflot-ra-85760. DEV и release не показаны. Повторный check прошёл, SHA исходника и backup прежние. Следующий шаг — Build and Mount DEV, повторный контроль списка и источника SimObjects/Airplanes/TU154M_NATIVE/common/sound/sound.xml. PrjFlt работает.
- c OPEN. 11:57:20 MSK SimConnect read-only 30/30, GPU present/work/loop 0/0/0, camera 32, N2 28.0629 ×3, combustion 0 ×3, APU custom 0. Нули LVAR не доказывают состояние. Микшер, spawn и слышимость неизвестны. d NOT TESTED после успешной пересборки.

12:07 MSK. Console DEV, 2 skipped / 0 done / 0 failed, 20.44 с, Reloading assets. Повторный check PASS, SHA mute прежний. Ожидается новый снимок MountPoints, повторная сборка пока не нужна. Архивы Исходники/46383* и 56076* хранятся отдельно от SDK через Git LFS.

## Продолжение и откат

Пользователь управляет GUI. Проверить MountPoints с фильтром tu154m, исключить release, при отсутствии DEV открыть SDK-Dev/SDKProject/Tu154M-Audio-Dev.xml и Build and Mount. Повторить check, сверить VFSProjection с output. Затем Cold & Dark, GPU present=1, постоянные камера и микшер, mute → restore → mute → restore с проверкой каждой сборки и минимального reload.

Обновлены ASTRA-STATE.md и TEST-FLIGHT-Tu154M.md. Откат пробы после замера и повторной сверки SHA/diff — python -B SDK-Dev/dev_project.py restore из Full заменяет весь исходный XML, расходует before_gpu_probe.xml. Затем пересборка, mount, check, SHA baseline и VFS. Не повторять SETUP, не править Packages/layout, оригинал и релиз. Не совмещать DEV и релиз. LIVE-01 и акустика отложены.
