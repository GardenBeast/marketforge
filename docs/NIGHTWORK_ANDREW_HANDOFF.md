# Ночная работа Андрея — handoff на ревью

- Ветка: `nightwork-andrew`
- База изменений: checkpoint `e56af87` (`checkpoint/marketforge-ui-2026-12-13`)
- Изменения **не закоммичены и не отправлены**. Этот документ — чеклист для ревью перед коммитом.

## Что сделано

### Launcher и терминальный интерфейс

- Установленная команда `marketforge` теперь указывает на `marketforge.terminal:main` — обычный scrolling workspace вместо fullscreen Textual entrypoint.
- Textual-приложение остаётся доступным в исходниках; его тест переименован, чтобы отражать, что это альтернативный inline интерфейс.
- Launcher реально запускался через editable uv tool install и интерактивную Windows ConPTY PTY-сессию. Проверены startup/status, `/help`, интерактивный `/profile` (ввод и сохранение), `/quit`; процесс завершился с кодом 0.
- Это smoke test PTY, не визуальная проверка в физическом терминале Андрея и не проверка реального provider request.

### Job-cycle и расписание

- Уже существующий scheduler повторно не реализовывал: проверено, что `job run` вызывает общий `AgentOrchestrator.monitor` path, а scheduler использует этот путь; lock/timeout/retry/journal покрыты текущими integration-тестами.
- Прогнан `job run --dry-run` на изолированной synthetic базе с указанным model identifier. Команда сообщила «Готово к запуску»; это проверка конфигурационной готовности, не проверка доступности LLM.
- Проверена Windows Task Scheduler команда `/SC HOURLY /MO 6` и короткий `.cmd` launcher. Команда оставалась в режиме preview: `--apply` не запускался, системные задачи не создавались.

### Reproducible synthetic demo

- `demo/run_demo.py` теперь требует отдельный флаг `--confirm-demo-watchlist`, прежде чем подтверждать demo-кандидатов и выполнять baseline. Следующий запуск демонстрирует scripted изменение Nordline −13.36%.
- Демо маркируется как synthetic, указывает историю snapshot, evidence refs и ограничения. Это детерминированный rule-based отчёт, не LLM-анализ и не реальные рыночные данные.
- Runner отказывается работать с неполной/смешанной базой, профилем, отличающимся от фиксированного demo-профиля, live/fallback snapshot, не-demo кандидатом или записью, которая лишь подделывает ID demo-кандидата. Проверяется совпадение candidate name, URL, source и snippet с точной fixture. Регрессионные тесты проверяют, что такие данные не изменяются даже с `--confirm-demo-watchlist`.
- `demo/README.md` содержит пошаговый сценарий, команды, ожидаемые этапы и правила изоляции БД.

### Документация

- Синхронизированы корневой README и implementation log с фактическим launcher, demo и поведением scheduler.
- Полный перечень изменений и тестов — в этом handoff.

## Logo idea для следующего шага

Андрей предложил ASCII-арт `assets/marketforge-logo-m.txt` как возможный вариант логотипа. Файл добавлен как asset; текущий startup использует компактную 5-строчную M в `src/marketforge/terminal.py::render_startup`. Идея для обсуждения с Барычем: оценить 26-строчный арт и, если он подходит, заменить текущую M на адаптивный вариант (сохранять как есть на широких терминалах и показывать компактную M на узких), с корректным UTF-8/ANSI отображением. Claude Code вызвать не удалось: авторизация OAuth просрочена. Прямого канала связи с Барычем у Jarvis сейчас нет; текст для ручной передачи:

> Барыч, Андрей прислал `assets/marketforge-logo-m.txt` — вариант ASCII M для MarketForge. Как тебе? Стоит ли сделать её startup-логотипом вместо текущей компактной M в `terminal.py`? Файл в репо, пока UI не менял — давай сначала согласуем, ок ли 26 строк и что делать на узком терминале.

## Проверки

Последний полный прогон после всех изменений:

- `uv run pytest -q` — **122 passed**.
- `uv lock --check` — прошёл, 94 packages resolved.
- `uv run python -m compileall -q src/marketforge demo` — прошёл.
- `git diff --check` — прошёл; остались только Git warnings об автоматической нормализации LF→CRLF.
- Offline demo запускался на отдельной базе в последовательности: discovery → явный demo-confirm → baseline + rule-based evidence analysis → второй snapshot с −13.36% изменением.
- `marketforge --help` от установленной команды показывает новый terminal workspace parser.

## Перед коммитом

1. Просмотреть весь diff и этот handoff; проверить, что нет лишних изменений.
2. При желании повторить UI smoke test в пользовательском Windows Terminal: `marketforge --source simulated`.
3. Добавить именно файлы этой работы и локально закоммитить, например:

   ```bash
   git add README.md demo/README.md demo/run_demo.py docs/IMPLEMENTATION_LOG.md docs/NIGHTWORK_ANDREW_HANDOFF.md pyproject.toml tests/integration/test_demo_runner.py tests/integration/test_tui.py
   git diff --cached --check
   git commit -m "feat: switch terminal launcher and harden offline demo"
   ```

4. После review отдельно решить, нужно ли пушить ветку. Ничего не мержить в checkpoint/main автоматически.

## Не сделано / ограничения

- Windows Task Scheduler реально не устанавливался; этот внешний системный эффект оставлен Андрею.
- Не проверен настоящий LLM endpoint/ключ и не выполнялся реальный cloud/local LLM-запрос. Ollama на `127.0.0.1:11434` при проверке не слушал.
- UI не оценивался скриншотом в физическом пользовательском терминале; PTY-smoke не доказывает все keybindings/resizing на его setup.
- Изменения ветки Барыча не включены и не интегрированы; эта ветка остаётся отдельной работой от общего checkpoint.
- Изменения оставлены незакоммиченными и не запушены по просьбе Андрея.
