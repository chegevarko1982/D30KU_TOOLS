# Tu154M · журнал испытаний DEV-01

13.12.2026, MSK. MSFS 1.9.36.0, SDK 1.8.2 (2634044), tu154m-fs-native 0.10.0, DEV 0.5.5. Точные SHA256 и способ возврата к baseline — в [ASTRA-STATE.md](ASTRA-STATE.md).

| Этап | Наблюдение | Статус |
|---|---|---|
| DEV-01a | check прошёл по 1073 ссылкам WAV. Исходный и собранный XML совпали. Резервная копия совпала с релизом 0.5.4. | VERIFIED ON DISK |
| DEV-01b | 12:04 MSK. На снимке MountPoints только tu154m-fs-native и zzz-tu154m-aeroflot-ra-85760. DEV и release не видны. Повторный check прошёл. Источник XML в VFS неизвестен. | OPEN |
| DEV-01b | 12:07 MSK. Console DEV, 20.44 с, 2 skipped / 0 done / 0 failed. Reloading assets. После операции check PASS, XML mute сохранён. MountPoints после операции ещё не проверены. | OPEN |
| DEV-01c | 11:57:20 SimConnect 30/30, GPU present/work/loop 0/0/0, камера 32, N2 28.0629 ×3, ВСУ 0. Условия для A/B не подтверждены. | OPEN |
| DEV-01d | Минимальная перезагрузка после успешной сборки не установлена. | NOT TESTED |

Уровни микшера, исходное состояние EFB и слышимость после пересборки неизвестны. Проба mute сохранена. Возврат к baseline не выполнялся.
