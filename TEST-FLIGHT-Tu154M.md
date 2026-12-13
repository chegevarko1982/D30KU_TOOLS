# Tu154M · журнал испытаний DEV-01

13.12.2026, MSK. MSFS 1.9.36.0, SDK 1.8.2 (2634044), tu154m-fs-native 0.10.0, DEV 0.5.5. Точные SHA256 и способ возврата к baseline — в [ASTRA-STATE.md](ASTRA-STATE.md).

| Этап | Наблюдение | Статус |
|---|---|---|
| DEV-01a | check прошёл по 1073 ссылкам WAV. Исходный и собранный XML совпали. Резервная копия совпала с релизом 0.5.4. | VERIFIED ON DISK |
| DEV-01b | 12:04 MSK. На снимке MountPoints только tu154m-fs-native и zzz-tu154m-aeroflot-ra-85760. DEV и release не видны. Повторный check прошёл. Источник XML в VFS неизвестен. | OPEN |
| DEV-01b | 12:07 MSK. Console DEV, 20.44 с, 2 skipped / 0 done / 0 failed. Reloading assets. После операции check PASS, XML mute сохранён. MountPoints после операции ещё не проверены. | OPEN |
| DEV-01b mount | 12:09 MSK. На снимке MountPoints с фильтром tu154 видны ливрея, tu154m-fs-native и zz-tu154m-d30ku-sound-dev. Release отсутствует. Источник XML ещё не установлен. | VERIFIED IN SIM |
| DEV-01c | 11:57:20 SimConnect 30/30, GPU present/work/loop 0/0/0, камера 32, N2 28.0629 ×3, ВСУ 0. Условия для A/B не подтверждены. | OPEN |
| DEV-01b XML | 12:11 MSK. VFSProjection дважды вернул SHA256 штатного XML 0AA88E03… вместо DEV CB4BE016… . GPU 09 Output 100 вместо 0. Все 94 дополнительных WAV совпали с DEV по SHA256. | OPEN |
| DEV-01c | 12:11 MSK. Проба mute не представлена в проекции, A/B отложена. | BLOCKED |
| DEV-01b | 12:14 MSK. Reorder Tool, DEV −325 THIRDPARTY, самолёт −320 COMMUNITY, ливрея −315 COMMUNITY. | VERIFIED IN SIM |
| DEV-01a | 12:14 MSK. DEV definition переведён на CUSTOM_SIMOBJECTS_PATCH. TEST_DEV прошёл. check выявил прежнюю категорию в собранном manifest. Требуется Build and Mount. | BLOCKED |
| DEV-01a | 12:17:10 MSK. CUSTOM_SIMOBJECTS_PATCH в manifest, check PASS 1073 ссылки WAV, backup без изменений. | VERIFIED ON DISK |
| DEV-01b | 12:17:10 MSK. VFSProjection XML = DEV output = source по SHA256 CB4BE016… . Все три GPU VolumeCurve обнулены. | VERIFIED IN SIM |
| DEV-01c | 12:17:20 MSK. SimConnect 30/30, GPU 0/0/0, camera 32, N2 28.0629 ×3, combustion 0 ×3, APU custom 0. Ожидается подключение GPU. | OPEN |
| DEV-01d | Минимальная перезагрузка после успешной сборки не установлена. | NOT TESTED |
| DEV-01c A | 12:21:08–11 MSK. Пользователь не слышит GPU. Проекция CB4BE016… . Три отсчёта GPU 1/1/1, master_cut 0, external available/on 1/0, камера 2, ВСУ 0, N2 <0.001%. Отдельные оценки видов и уровни микшера неизвестны. | VERIFIED IN SIM |
| DEV-01c B | 12:21:20 MSK. restore после сверки diff. SHA256 исходника совпал с Baseline/sound.xml 365ECEDA… . Сборка и прослушивание B ожидаются. | OPEN |
| DEV-01c B | 12:23:25–27 MSK. После Build and Mount тишина, GPU 1/1/1 ×3, master_cut 0, камера 2, ВСУ 0, N2 ≈0. check FAIL, output и VFS с mute, layout 869264 вместо 853452. Невалидная проба B. | BLOCKED |
| DEV-01a/b B | 12:42 MSK после перезапуска MSFS. check PASS 1073, SHA256 source = output = VFS = baseline 365ECEDA… . GPU 09 привязан к present, Output 25, FadeOutTime 1.5. | VERIFIED IN SIM |
| DEV-01c/d, GPU-01 | 12:42:35–51 MSK. По сообщению пользователя звук остаётся после отключения. Пять отсчётов present/work/loop 0/1/1, external available/on 1/0, master_cut 0, камера 2, ВСУ 0, N2 ≈0. Сам переход не записан. Загруженный аудиодвижком XML неизвестен. | OPEN |
| DEV-01c B | 12:46:36–39 MSK. После перезагрузки самолёта пользователь подтвердил включение и выключение звука. Процесс MSFS с 12:32:57. SHA baseline совпал в VFS и сборке. GPU 1/1/1 ×3, камера 2, master_cut 0, ВСУ 0, N2 <0.01%. Само выключение не попало в замер. | VERIFIED IN SIM |
| DEV-01c A2 | 12:46:48 MSK. Повторный mute только в source. SHA исходника и backup совпали с первой пробой. Ожидается сборка без смены самолёта. | OPEN |
| DEV-01c A2 | 12:47:45–48 MSK. Звук есть, GPU 1/1/1 ×3, камера 2. VFS и output 365ECEDA…, source CB4BE016…, check FAIL. Метка source новее SDK Copy, layout предшествует пробе. Применение mute не проверено. | BLOCKED |
| DEV-01c/d A2 | 12:49:44–46 MSK. После полной пересборки check PASS 1073, SHA VFS = output = source CB4BE016… . GPU 09/10/11 Output 0/0, по одной ссылке на WAV, WAV совпали с DEV. GPU 1/1/1 ×3, master_cut 0, камера 2, ВСУ 0. Пользователь по-прежнему слышит звук. | OPEN |
| DEV-01d A2 | 12:50:08–12:51:14 MSK. DEV01-A2-20261213-125007.csv, 67 отсчётов. Present 1→0→1, 22 отсчёта 0 с 12:50:32 по 12:50:53. Work и loop всё время 1, камера 2. Пользователь подтвердил выключение и возврат звука, VFS CB4BE016… . Повторное подключение GPU не обеспечило тишину. | OPEN |
| DEV-01c/d A2 | 12:53:22–24 MSK. Тишина по сообщению пользователя после смены самолёта без рестарта MSFS. Три отсчёта GPU 1/1/1, master_cut 0, камера 2, ВСУ 0, N2 0.143→0.117%. check PASS 1073, SHA mute совпадает в source, output и VFS. | VERIFIED IN SIM |
| DEV-01c B2 | 12:53:34 MSK. Финальный restore, source = baseline 365ECEDA…, время обновлено. Сборка и звук ожидают проверки. | OPEN |
| DEV-01c B2 | 12:56:34–37 MSK. После обратной сборки и смены самолёта пользователь подтвердил штатную работу. GPU 1/1/1 ×3, master_cut 0, камера 2, ВСУ 0, N2 0.312→0.255%. Источник, сборка, VFS и baseline совпали по SHA256 365ECEDA… . check PASS 1073. | VERIFIED IN SIM |

## Итог DEV-01

Цикл A/B/A2/B2 завершён. Оценку слышимости дал пользователь. В процессе MSFS с 12:32:57 смена самолёта применила mute A2, переподключение GPU без смены самолёта не помогло. Финальный restore проверен. Уровни микшера и относительная громкость по видам не измерялись. Последний замер зафиксировал включённый GPU, сам переход B2 в телеметрии не записан.
