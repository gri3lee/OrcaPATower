# Cylindrical PA Tower — плагін OrcaSlicer

Script-плагін для OrcaSlicer 2.5, що генерує G-код циліндричної вежі для калібрування Pressure Advance:
одна смуга на кожне значення PA, шви йдуть по спіралі, значення надруковані на скірті навпроти шва.

## Структура
| Шлях | Що це |
|---|---|
| `orca_plugin/pa_tower_cyl.py` | вихідний код плагіна (версія в заголовку `# version`) |
| `orca_plugin/Тест Pressure Advance.3mf` | проєкт OrcaSlicer із вбудованим тестом «Вежа PA» для порівняння |
| `PA_Tower.SLDPRT` | модель вежі в SolidWorks (для наочності) |
| `builtin_log/` | розбір вбудованого тесту Orca: знімки налаштувань, G-код, `BUILTIN_PA_TOWER_LOG.md` |
| `printer_cfg/` | конфіги Klipper принтера Creality K1C |
| `test/` | `dialog.html` / `dialog.js` — макет діалогу плагіна (сервер `pa-test-files` у `.claude/launch.json`) |

## Встановлення в OrcaSlicer
Встановлена копія: `%APPDATA%\OrcaSlicer\orca_plugins\pa_tower_cyl.py\pa_tower_cyl.py`.
Це копія, а не посилання: після змін у `orca_plugin/pa_tower_cyl.py` встановіть плагін знову (з локального файлу) або скопіюйте файл туди.
Результат плагін пише в `Documents\OrcaPA`.

## Тест без OrcaSlicer
```
python orca_plugin/pa_tower_cyl.py --test out.gcode out.svg
```

## Ліцензія
Код плагіна та документація — [MIT](LICENSE).

Довідкові матеріали третіх сторін мають власні ліцензії і не підпадають під MIT:
- `builtin_log/` — знімки вбудованого тесту OrcaSlicer (модель і проєкт OrcaSlicer, AGPL-3.0);
- `printer_cfg/` — конфіги Klipper / Moonraker / Cartographer принтера Creality K1C (ліцензії відповідних проєктів, GPL-3.0).
