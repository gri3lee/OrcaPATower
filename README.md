# Cylindrical PA Tower — плагін OrcaSlicer

Script-плагін для OrcaSlicer 2.5, що генерує G-код циліндричної вежі для калібрування Pressure Advance:
одна смуга на кожне значення PA, шви йдуть по спіралі, значення надруковані на скірті навпроти шва.

*English summary below.*

| Типи ліній | Pressure Advance по поясах |
|---|---|
| ![Вежа в перегляді OrcaSlicer: типи ліній](docs/preview_line_types.webp) | ![Вежа в перегляді OrcaSlicer: значення PA по поясах](docs/preview_pressure_advance.webp) |

Згенерований G-код у перегляді OrcaSlicer: значення PA надруковані на основі навпроти швів (білі позначки), кожен пояс друкується зі своїм PA (0,040–0,060).

## Мови
Інтерфейс плагіна доступний десятьма мовами: Українська, English, Deutsch, Español, Français, Italiano, Português, Polski, 日本語, 한국어.
Спершу плагін бере мову OrcaSlicer, а якщо її немає в списку — англійську. Мову можна змінити у верхньому
правому куті діалогу, і плагін запам'ятає вибір (`Documents\OrcaPA\pa_tower_settings.json`).

## Встановлення
1. Завантажте `pa_tower_cyl.py` з останнього [релізу](https://github.com/gri3lee/OrcaPATower/releases/latest).
2. В OrcaSlicer: **Файл → Плагіни**, стрілка поруч із **Browse plugins** → **Install local plugin**, виберіть `.py`-файл.
3. Увімкніть плагін галочкою в колонці **Activate** і дозвольте доступ, який він запитає.

Офіційна інструкція OrcaSlicer щодо встановлення користувацьких плагінів:
<https://www.orcaslicer.com/wiki/plugins/plugins_local>

OrcaSlicer зберігає встановлену копію окремо (`%APPDATA%\OrcaSlicer\orca_plugins\pa_tower_cyl.py\`), тому після
змін у вихідному файлі плагін треба встановити заново. Готовий G-код плагін записує в `Documents\OrcaPA`.

## Як оцінити результат
Вежу перевіряють на дотик. Проведіть нігтем уздовж стінки впоперек поясів, біля шва. Якщо ніготь чіпляється
за горбки чи напливи, значення PA цього пояса не підходить. Ідучи від нижчих значень до вищих, перший пояс,
на якому ніготь перестає чіплятися, і є робочим значенням PA.

## Бірка: трійка для adaptive PA
Перед основою надруковано бірку з параметрами, з якими друкувалася зовнішня стінка вежі:

![Бірка перед основою: P___,F<витрата>,A<прискорення> і S<швидкість>](docs/tab_legend.png)

- `P___` — місце, куди маркером дописують PA найкращого пояса;
- `F` — Flow, об'ємна витрата зовнішньої стінки, мм³/с;
- `A` — прискорення зовнішньої стінки, мм/с²;
- `S` — швидкість зовнішньої стінки, мм/с (з неї й виходить витрата).

Перший рядок збігається з форматом поля **Adaptive pressure advance measurements** у профілі філаменту
OrcaSlicer (`PA,Flow,Acceleration`): допишіть PA, і рядок, наприклад `0.04,12.07,2500`, можна вносити в профіль.
Для adaptive PA Orca радить надрукувати вежі на кількох швидкостях для кожного прискорення.

## Серія веж для adaptive PA
Галочка **Серія веж** у діалозі друкує за один файл 4 вежі — сітку 2 × 2: **мінімальна** і **максимальна** витрата
× **найменше** і **найбільше** прискорення ролей профілю процесу (зовнішня і внутрішня стінки, верхня поверхня,
заповнення). Мінімальна витрата за замовчуванням 2 мм³/с, максимальна `0` — максимальна об'ємна витрата філаменту
(обмежена ще й максимальною швидкістю принтера).

Чому сітка: adaptive PA в Orca групує точки за прискоренням і враховує прискорення, лише якщо для нього є
щонайменше 2 витрати; прискорення з однією точкою відкидається без повідомлення. Сітка 2 × 2 — найменша таблиця,
яку Orca справді використовує; між точками він інтерполює, за межами бере крайнє значення. Точки з інших серій
(інша мінімальна витрата, прискорення іншого профілю друку) можна дописувати в той самий філамент.

- Ширина лінії — зовнішньої стінки; швидкість кожної вежі = витрата / переріз лінії. Поля швидкості й прискорення
  в діалозі заблоковані, значення кожної вежі видно під полями. Біля полів витрати є довідка `?` з
  рекомендованими значеннями для вибраних пресетів.
- **Діаметр** — спільний мінімум для всіх веж: `0` — авто (найменший, на якому принтер тримає швидкість, від Ø30),
  або, наприклад, `50`, щоб вежі серії були як звичайна вежа. Вежа, якій для її швидкості треба більше, буде більшою.
  Малий діаметр може зсувати результат: шар на Ø30 друкується майже вдвічі швидше, ніж на Ø50, і менше охолоняє.
- Порядок друку: спершу **основи всіх веж пошарово** (юбка, бірка, цифри — перші 2–3 шари, нижче 1 мм), потім
  **вежі по об'єктах**, одна за одною. Поки друкується вежа, сопло ходить лише по її стінці, а низькі основи
  головці не заважають, тому відстань між стінками веж має бути не меншою за радіус огляду головки
  (`extruder_clearance_radius`, на K1C — 65 мм).
- Вежі ставляться в кути поля друку з профілю принтера; плагін перебирає, яку вежу в який кут поставити, щоб
  зазор між стінками був найбільшим. Якщо вибрані вежі не вміщаються, діалог попереджає ще до OK.
- Усі вежі, крім останньої, проходять під напрямною, тому вони не вищі за `extruder_clearance_height_to_rod`
  (на K1C — 45 мм). Якщо діапазон PA не вміщається, діалог сам збільшує крок PA.
- На бірці кожної вежі — її власні `F`, `A` і `S`, тож після друку маєте готові рядки для adaptive PA.
- У версіях 0.8.x серія будувалася по ролях профілю, у 0.9.x — по витраті з різними прискореннями; такі точки
  Orca не враховував (одна витрата на прискорення), тому з 0.10.0 серія — сітка 2 × 2.

## Структура
| Шлях | Що це |
|---|---|
| `orca_plugin/pa_tower_cyl.py` | вихідний код плагіна (версія в заголовку `# version`) |
| `orca_plugin/Тест Pressure Advance.3mf` | проєкт OrcaSlicer із вбудованим тестом «Вежа PA» для порівняння |
| `PA_Tower.SLDPRT` | модель вежі в SolidWorks (для наочності) |
| `builtin_log/` | розбір вбудованого тесту Orca: знімки налаштувань, G-код, `BUILTIN_PA_TOWER_LOG.md` |
| `printer_cfg/` | конфіги Klipper принтера Creality K1C |
| `docs/` | скріншоти для README |
| `test/` | `dialog.html` — перегляд діалогу в браузері, `dialog.js`, `gcode_png.py`, `tab_figure.py` (малюнок бірки) |

## Тест без OrcaSlicer
```
python orca_plugin/pa_tower_cyl.py --test out.gcode [параметр=значення ...] [lang=en]
python orca_plugin/pa_tower_cyl.py --dialog test/dialog.html [lang=de]
```
`--test` пише G-код і поруч SVG-превʼю; `--dialog` зберігає діалог для перегляду в браузері.

---

## English summary
An OrcaSlicer 2.5 script plugin that generates G-code for a cylindrical pressure advance tower: one band per
PA value, the seams climb in a spiral, and each value is printed on the base disk below its seam.

**Languages:** Ukrainian, English, German, Spanish, French, Italian, Portuguese, Polish, Japanese, Korean. The plugin follows OrcaSlicer's
language (English if it is not one of these) and the choice can be changed in the dialog.

![The tower in OrcaSlicer's preview, coloured by Pressure Advance](docs/preview_pressure_advance.webp)

**Install:** download `pa_tower_cyl.py` from the [latest release](https://github.com/gri3lee/OrcaPATower/releases/latest), then in OrcaSlicer open **File → Plugins**, click the arrow
next to **Browse plugins** → **Install local plugin**, pick the file and tick **Activate**. Official guide:
<https://www.orcaslicer.com/wiki/plugins/plugins_local>

**Reading the result:** check the tower by touch. Run a fingernail along the wall across the bands, next to the
seam. Where the nail catches on bumps or blobs, that band's PA value is wrong. Going from the lowest value up, the
first band where the nail no longer catches is your working PA value.

**The tab** in front of the base reads `P___,F<flow>,A<accel>` and `S<speed>`: the outer wall's volumetric flow
(mm³/s), acceleration and speed. Write the PA of the best band into `P___` and the first line is a ready entry for
OrcaSlicer's **Adaptive pressure advance measurements** (`PA,Flow,Acceleration`, e.g. `0.04,12.07,2500`).

**Tower series:** tick **Tower series** to print 4 towers in one file, a 2 × 2 grid: the min and the max flow
(2 mm³/s by default; 0 = the filament max volumetric speed, also capped by the printer max speed) × the lowest and
the highest acceleration of the process roles, at the outer wall line width. OrcaSlicer's adaptive PA groups the
rows by acceleration and keeps an acceleration only when it has at least 2 flows, so this grid is the smallest table
it actually uses; it interpolates in between. Rows of other series can be appended to the same filament. The diameter field is a common minimum (0 = auto, from D30; e.g. 50 to match a single tower). The bases of all towers (disk, tab, digits: the first 2-3 layers) are printed first,
layer by layer, then the towers one after another, so only the tower walls must be an extruder clearance radius
apart. The towers take the corners of the printable area that leave the most clearance, and stay
below the clearance height to rod (the dialog raises the PA step if needed). Each tab carries its own flow,
acceleration and speed: ready lines for adaptive PA.

## Ліцензія / License
Код плагіна та документація — [MIT із забороною використання](LICENSE): плагін заборонено використовувати
державам, що вчиняють агресію проти України або сприяють агресору, їхнім органам і особам у них (перелік — у
[LICENSE](LICENSE)). Версії до 0.8.4 включно випущені під звичайною MIT.

Plugin code and documentation: [MIT with a use prohibition](LICENSE). The plugin must not be used by or in states
that commit aggression against Ukraine or assist the aggressor (the list is in [LICENSE](LICENSE)). Versions up to
0.8.4 were released under the plain MIT License.

Довідкові матеріали третіх сторін мають власні ліцензії і не підпадають під цю ліцензію:
- `builtin_log/` — знімки вбудованого тесту OrcaSlicer (модель і проєкт OrcaSlicer, AGPL-3.0);
- `printer_cfg/` — конфіги Klipper / Moonraker / Cartographer принтера Creality K1C (ліцензії відповідних проєктів, GPL-3.0).
