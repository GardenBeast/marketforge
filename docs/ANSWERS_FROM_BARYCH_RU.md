# Ответы на handoff: агент, MCP и расписание готовы

> Ответ на [`HANDOFF_TO_BARYCH_RU.md`](HANDOFF_TO_BARYCH_RU.md). Код в ветке `feature/agent-orchestrator`, она сделана поверх `feature/marketforge-hackathon-mvp`.

Исторический ответ Барыча на handoff: агент, MCP и расписание реализованы. С тех пор в ветке добавлен рабочий Textual-интерфейс (`marketforge`); пример Streamlit ниже — проверенный эскиз интеграции, а не поставляемый UI.

## Ответы на 8 вопросов

**1. Полностью агентная система или частично?**
Полностью. LLM сама выбирает запросы, страницы и следующий шаг. Python ищет, читает, хранит, считает и проверяет.

**2. Где допустим частичный режим?**
Только при сборе данных. Если LLM недоступна, срез рынка сохраняется, запуск получает статус `agent_unavailable`, а анализа нет совсем. Изменения из такого среза не теряются: следующий успешный запуск сравнит данные с последним разобранным срезом. Старый CLI `marketforge` остался, его отчёты помечены `run_mode="rule_based"`.

**3. Framework и provider?**
Pydantic AI. Провайдер задаётся одной строкой `MARKETFORGE_MODEL`: `anthropic:…`, `openai:…`, `google:…`, `ollama:…` или любой OpenAI-совместимый адрес через `MARKETFORGE_BASE_URL`.

**4. Где живёт skill?**
В `src/marketforge/agent/skill/SKILL.md`. Этот же файл служит инструкцией внутреннему агенту и отдаётся внешним агентам как MCP-prompt `market_research`.

**5. Расписание на Windows и состояние задач?**
Windows Task Scheduler через `schtasks`, на Mac и Linux cron. Состояние лежит в таблицах `agent_*` того же SQLite-файла: запуски, шаги, блокировка, уведомления. Плановый и ручной запуск выполняет один и тот же код.

**6. Какие tools и какие лимиты?**
18 инструментов, список в `tool_registry()` в `src/marketforge/agent/tools.py`; у каждого указаны цена и риск. На один запуск: 20 обращений к LLM, 40 вызовов инструментов, 300 000 токенов, 5 поисков, 8 страниц, 300 секунд. Всё меняется в `.env`.

**7. Как состыкованы MCP, UI и агент?**
Через `AgentOrchestrator` и общий `tool_registry()`. MCP отдаёт те же функции с теми же ответами, это проверено тестом. Подтвердить watchlist через MCP нельзя: это решение человека, для него есть `orchestrator.confirm()` в интерфейсе и CLI.

**8. Как проверен реальный вызов LLM и сбои?**
Реальный вызов: локальная модель через Ollama, ключ не нужен. Сбои (401, 429, 503, таймаут, неверный ответ) проверены тестами с подставной моделью. Отдельный тест следит, чтобы ключ из ответа провайдера не попал в журнал и уведомления.

## Как попробовать

```bash
uv sync --extra test
uv run pytest -q
cp .env.example .env        # впиши MARKETFORGE_MODEL и ключ провайдера

# вымышленный рынок, интернет нужен только для LLM
uv run marketforge-agent --source simulated profile --name "Север" --product "женская зимняя куртка" --niche "женская верхняя одежда" --unit-cost 3100 --current-price 6790 --goal "маржа не ниже 50%"
uv run marketforge-agent --source simulated --env-file .env research
uv run marketforge-agent --source simulated confirm proposal:...   # id напечатает research
uv run marketforge-agent --source simulated --env-file .env monitor   # базовый срез
uv run marketforge-agent --source simulated --env-file .env monitor   # здесь появляются изменения
```

Настоящие сайты: то же самое без `--source simulated`. База при этом другая, живые и вымышленные данные не смешиваются.

## Интерфейс: что вызывать

| Что на экране | Вызов |
|---|---|
| Поиск конкурентов | `orchestrator.research(goal)` |
| Предложение агента, которое ждёт решения | `orchestrator.state.list_proposals("pending")` |
| Подтвердить или отклонить | `orchestrator.confirm(proposal_id, keep=[...])`, `orchestrator.reject(proposal_id)` |
| Что изменилось | `orchestrator.monitor(question)` |
| Шаги агента вживую | `AgentOrchestrator(..., on_step=функция)` |
| История запусков, шаги, уведомления | `orchestrator.state.list_runs()`, `.list_steps(run_id)`, `.list_notifications()` |
| Цены, конкуренты, анализы | `orchestrator.toolbox()`: `get_price_history`, `get_watchlist`, `get_changes`, `get_analysis` |
| Сохранить профиль бизнеса | `Repository(db).save_business_profile(BusinessProfile(...))` |

На экране обязательно покажи `run.status`, `run.error`, `analysis.provider` и `analysis.data_mode`. Если `run.error` заполнен, показывай причину, а не пустой отчёт.

`research` и `monitor` синхронные и идут от десятков секунд до нескольких минут. В Streamlit вызывай их напрямую. В FastAPI объявляй обработчик через `def`, а не `async def`.

Этот экран на Streamlit проверен целиком с подставной моделью: поиск, подтверждение, два мониторинга, сбой LLM. `streamlit` добавь в зависимости сам.

```python
import streamlit as st

from marketforge.agent import AgentOrchestrator, AgentSettings
from marketforge.agent_cli import connector_factory

DB, SOURCE = "data/marketforge-simulated.sqlite", "simulated"   # или "data/marketforge.sqlite", "live"


def orchestrator(on_step=None):
    return AgentOrchestrator(DB, connector_factory(SOURCE), AgentSettings.from_env(), on_step=on_step)


def run_live(action):
    """Показывает шаги агента, пока он работает."""
    with st.status("Агент работает…", expanded=True) as box:
        run = action(orchestrator(lambda step: box.write(f"{'✓' if step.ok else '✗'} {step.tool}: {step.reason or step.result_summary}")))
        box.update(label=f"Готово: {run.status}", state="error" if run.error else "complete")
    if run.error:
        st.error(f"{run.summary} {run.error}")   # LLM упала: показываем причину, а не отчёт-замену
    return run


app = orchestrator()
tools = app.toolbox()

if st.button("Найти конкурентов"):
    run_live(lambda o: o.research("Найди прямых конкурентов"))

for proposal in app.state.list_proposals("pending"):
    names = {item.candidate_id: item for item in tools.list_candidates().candidates}
    keep = [cid for cid in proposal.candidate_ids if st.checkbox(f"{names[cid].title}: {names[cid].assessment.reason}", value=True, key=cid)]
    if st.button("Подтвердить", key=proposal.id, disabled=not keep):
        app.confirm(proposal.id, keep=keep)
        st.rerun()

if st.button("Что изменилось?", disabled=not tools.get_watchlist().items):
    run = run_live(lambda o: o.monitor("Что изменилось и как это влияет на мой бизнес?"))
    if run.analysis_id:
        st.session_state.analysis = run.analysis_id

if "analysis" in st.session_state:
    analysis = tools.get_analysis(st.session_state.analysis)
    st.caption(f"режим: {analysis.run_mode} · модель: {analysis.provider} · данные: {analysis.data_mode}")
    for title, rows in {"Факты": analysis.facts, "Расчёты": analysis.calculations, "Гипотезы": analysis.hypotheses, "Что делать": analysis.next_actions, "Неизвестно": analysis.unknowns}.items():
        st.subheader(title)
        for row in rows:
            st.write("- " + row)
```

Чтобы сразу увидеть экран с данными, заполни пустую базу: `uv run marketforge-agent --source simulated seed-demo`.

## Что я поменял в твоём коде

- **Поиск и страницы:** запросы падали на Mac с ошибкой сертификата, теперь берутся системные сертификаты (`truststore`). Страница читается целиком: раньше брались первые 10 КБ, и цена в них часто не попадала. Цены читаются и из JSON-LD.
- **Пустой срез** больше не сохраняется: он стирал базу для сравнения.
- **Медиана** для чётного числа цен считалась неверно.
- **`AgentAnalysis`** получил поля `run_mode`, `run_id`, `significant_change`, `next_actions`.

## Проверка и ограничения

Проверено 12.12.2026 на Mac. Модель локальная: `qwen-coder` через Ollama, 27B.

| Что | Результат |
|---|---|
| Тесты | 94 проходят; чистая установка проверена на Python 3.11 и 3.13 |
| Поиск на вымышленном рынке | 4 разных запроса, предложены 3 конкурента; дубль магазина, статья, агрегатор, опт и реклама с командой для ИИ отсеяны |
| Мониторинг с изменениями | 6 обращений к LLM; скидка и падение рейтинга объяснены гипотезами, совет не снижать цену до конца распродажи |
| Поиск на настоящих сайтах | 10 обращений к LLM, 135 000 токенов, около 15 минут; предложены 3 российских бренда, статьи и маркетплейсы отсеяны |
| Первый срез на настоящих сайтах | 7 обращений к LLM; цены найдены у 2 брендов из 3, у третьего честно «цена неизвестна»; сравнение появится со второго среза |
| Внешний агент через MCP по HTTP | Claude Code на Haiku 4 вызовами инструментов ответил за 19 секунд |

Не проверено:

- облачный провайдер внутри нашего агента: ключа у меня нет;
- `schtasks` на настоящей Windows. Проверь, пожалуйста: `schedule install --every 12` покажет команду и файл `.cmd`, с `--apply` создаст задачу. Windows по умолчанию не запускает такие задачи, если ноутбук работает от батареи;
- сервер на публичном хостинге.

Ограничения:

- Lamoda, Stockmann, Wildberries и O'STIN отказывают автоматическим запросам. Мы это показываем и не обходим.
- Цены распознаются только в рублях. Цена, взятая из видимого текста, помечается как слабое наблюдение: это медиана цен на странице, а не цена конкретного товара.
- Проверка чисел ловит выдуманные и чужие числа в заголовке, фактах и расчётах. Текст рекомендации и гипотез она не проверяет.
- Локальная модель думает минутами. Для демо и видео нужен облачный провайдер.
- Отчёты по умолчанию на русском. Для жюри поставь `MARKETFORGE_LANGUAGE=English`. Журнал шагов и тексты ошибок пока только на русском.
