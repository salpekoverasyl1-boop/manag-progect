# .claude: инструкции для Claude Code

Папка нужна только при разработке с помощью ИИ. Сайт её не использует и работает без неё.

В `skills/` лежат 22 готовые инструкции (скиллы) по дизайну интерфейсов из открытого набора [emilkowalski/skills](https://github.com/emilkowalski/skills). Каждая папка это одна тема, её описание находится в файле `SKILL.md`. Claude Code читает их, когда работает над интерфейсом.

| Тема | Скиллы |
|---|---|
| Анимация | `animate`, `animate-expo`, `choreograph`, `gestures`, `interrupt-ui`, `animation-performance`, `animation-vocabulary` |
| Проверка анимации | `review-animations`, `improve-animations`, `find-animation-opportunities`, `remove-animations` |
| Качество интерфейса | `emil-design-eng`, `apple-design`, `break-ui`, `fix-layout-shift`, `mobile-native` |
| Инструменты | `ask-emil`, `ask-sonner`, `learn-taste`, `pick-ui-library`, `prototype`, `write-swift` |

Их версии записаны в `skills-lock.json` в корне проекта. Файлы скиллов написаны автором набора, поэтому вручную их лучше не менять.
