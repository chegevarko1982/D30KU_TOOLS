# Tu154M — журнал испытания (шаблон)

Дата / время / ID сессии:
MSFS build / SDK version / aircraft version / commit:
Комплект / версия релизного или DEV-пакета:
Тип теста: stock / release / DEV
MountPoints / package order / источник VFS:
Хеш source XML / output XML / projected XML (если доступен):
Состояние probe / backup:
Уровни микшера MSFS и EFB:
Положение камеры / расстояние / режим:
Логи Console / SimConnect / аудио:

| Время | ID дефекта | Действие | GPU present/work/loop, RPM/N2, камера | Ожидается | Фактически | Reload: none/aircraft/restart | Статус | Артефакт |
|---|---|---|---|---|---|---|---|---|
| | DEV-01a | check | | output matches source | | | NOT TESTED | |
| | DEV-01b | VFS effective source | | DEV sound.xml | | | NOT TESTED | |
| | DEV-01c | mute (GPU present=1) | | GPU тише/тишина | | | NOT TESTED | |
| | DEV-01c | restore | | GPU возвращается | | | NOT TESTED | |
| | DEV-01d | повтор A/B | | повторяемость / измерение reload | | | NOT TESTED | |
| | GPU-01 | удалить GPU | | тишина после fade | | | NOT TESTED | |
| | COLD-01 | Cold & Dark | | нет паразитного фона | | | NOT TESTED | |
| | APU-01..04 | запуск/работа/останов, I/O | | слышимость и фазы | | | NOT TESTED | |
| | ENG-01/02 | пуск одного двигателя | | позиционирование, нет артефакта | | | NOT TESTED | |

## Заключение
Подтверждённые результаты:
Гипотезы, не доказанные опытом:
Изменённые файлы и SHA/diff:
Возврат к baseline выполнен:
Незакрытые дефекты:
Следующий минимальный эксперимент:

Статусы: VERIFIED ON DISK / VERIFIED IN SIM / OPEN / NOT TESTED / BLOCKED. Не проставлять PASS без доказательства. Этот шаблон не является результатом теста.
