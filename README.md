![Python](https://img.shields.io/badge/Python-3.12-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-async-success)
![Dockerized](https://img.shields.io/badge/Docker-ready-blue)
![Tests](https://img.shields.io/badge/tests-passing-brightgreen)
![Lint](https://img.shields.io/badge/lint-ruff-purple)

# LOTTY A/B Platform 🐢

#### - Backend-платформа для быстрого и удобного тестирования любых ваших гипотез!

Проект создан для аналитиков, любопытных аналитиков, любящих качественную статистику и отчеты. 🧮

Ключевой поток:
experiment → decide → events → guardrails → report → library

### 🔧 Основные инженерные решения:
- DSL для таргет-правил
- Решение конфликтов экспериментов при помози приоритетов и hash-tiebreaker
- Детерминированный runtime-decide
- Контроль приходящих событий и их дедупликация
- Рассчет метрик при помощи SQL-агрегации и вычислениями формул через AST-движок
- Умный поиск похожих экспериментов
- Guardrails контроль


### 📁 Структура проекта
```text
dasha.582007/
│
├── docker-compose.yml
├── Dockerfile
│
├── docs/                  <- документация
│
└──  src/
    ├── api/               <- http методы
    │    ├── schemas/      <- pydantic схемы
    ├── core/              <- инфраструктура
    ├── domain/            <- бизнес-логика и вспомогательные утилиты
    ├── migrations/        <- миграции alembic
    ├── models/            <- ORM
    │
    ├── main.py            <- основной файл проекта
    ├── alembic.ini
    ├── pyproject.toml
    └── requirements.txt
```

### Структура docker-compose 🐳
```aiignore
docker-compose.yml
└── services
    ├── app (container_name: backend_app)
    │   ├── ports: 80:80
    │   ├── volumes: ./src -> /app
    │   └── depends_on:
    │       ├── db (service_healthy)
    │       ├── redis (service_started)
    │       └── migrate (service_completed_successfully)
    │
    ├── db (container_name: backend_db)
    │   ├── image: postgres:16-alpine
    │   ├── volumes: pgdata -> /var/lib/postgresql/data
    │   └── healthcheck: pg_isready
    │
    ├── redis (container_name: backend_redis)
    │   └── image: redis:7-alpine
    │
    └── migrate (container_name: backend_migrate)
        ├── depends_on: db (service_healthy)
        └── command: cd src && alembic upgrade head

volumes
└── pgdata
```

### Дополнительные компоненты проекта
- Linter ruff (включено в pre-commit)

    Примеры команд:
```aiignore
ruff check .
ruff check . --fix
ruff format .
```
- Logger (подключен)


### Архитектурные принципы 🚩

- Stateless runtime-слой
- Детерминированное принятие решений (hash-based)
- Чёткое разделение api / domain / infra
- Агрегации выполняются на стороне БД
- Все вычисления воспроизводимы

### Безопасность 🔒

- Нет динамического eval
- AST-движок для формул и DSL
- Детерминированный hashing вместо random
- Валидация входных данных через Pydantic
- Проверка прав доступа

## 1. Все необходимое для запуска

- Проект запускается на http://0.0.0.0:80
- Swagger (OpenAPI), интерактивная спецификация: http://0.0.0.0/docs
- Health-check: http://0.0.0.0/health
- Readiness-check: http://0.0.0.0/ready
- После старта убедитесь, что `/ready` возвращает `200 OK`.

Подробную инструкцию и зависимости для запуска можете найти в файле `docs/runbook.md`

### 1.1 Happy-path

> Настоятельно рекомендую проводить тестирование через интерактивную документацию.
> (Не зря же я ее готовила! 😡)

Для вас были приготовлены seed-данные, среди них:
- Admin (email: "admin123@mail.ru"; password: "SrtongPass")
- Experimenter (email: "user@example.com"; password: "123321123")
- Approver1 (email: "app1@example.com"; password: "TheHardestWorker2026")
- Approver2 (email: "app2@example.com"; password: "notTheHardestWorker2026")
- Feature flag 1 (id: 1; flag key: "NewColorButton")
- Feature flag 2 (id: 2; flag key: "NewPreview")
- Metric1 (key: "conversion")
- Metric2 (key: "error")
- Event EXPOSURE (key: "EXPOSURE")
- Event BUY (key: "BUY")
- Event ERROR (key: "ERROR")
- Experiment 1 (id: 1; flag key: "NewColorButton") Уже одобрен
- Experiment 2 (id: 2; flag key: "NewPreview")  Уже одобрен

##### Не торопитесь их использовать, они пригодятся для демонстрации дополнительных критериев.
Благодаря им тестирование пойдет быстрее!

> Подробную инструкцию по happy-path стоит искать в `docs/happy_path.md`

### 1.2 Демонстрация доп критериев
Проследуйте инструкциям в файле `docs/add_criteries.md`


## Подробнее о решениях проекта 🤓

### 2.1 Диаграммы и схемы
Все необходимые диаграммы и схемы лежат в папке `docs/diagrams`

### 2.2 Target DSL 📣
В платформе реализован собственный детерминированный DSL (Domain Specific Language) для задания правил таргетинга экспериментов.
Пример правила:
```aiignore
country == "Russia" AND age >= 18
```
Решение построено в 4 слоя:
- Field Registry — единая точка расширения. Все допустимые поля и их типы описаны в этом реестре. Такой подход обеспечивает централизованную валидацию и легкое добавление новых полей.
```aiignore
FIELD_REGISTRY = {
    "country": FieldSpec("string", ...),
    "age": FieldSpec("int", ...),
    "appVersion": FieldSpec("semver", ...),
    ...
}
```
- Tokenizer (лексический анализ). Строка правила преобразуется в список токенов (IDENT, OP, STRING, AND, NUMBER ...)

    Поддерживаются: == != > >= < <=; IN / NOT IN; AND / OR / NOT; списки [ ... ]; даты YYYY-MM-DD ; semver
- Parser → AST. Далее токены преобразуются в AST (Abstract Syntax Tree). Типы нод: Cmp ; And; Or; Not

    Это позволяет: корректно учитывать приоритеты (NOT > AND > OR), безопасно валидировать структуру , избежать выполнения произвольного кода. 
Парсинг выполняется через рекурсивный descent parser.

- Семантическая валидация + выполнение

  После построения AST происходит:
  - Проверка типов (validate_rule_semantics)
  - Приведение типов через FieldSpec.coerce 
  - Детерминированное вычисление eval_ast(...)

  Правило:
  >Если поле отсутствует или невалидно → результат False.

### 2.3 Блок /decide ✨
Метод POST /api/v1/decide реализует runtime-принятие решений для набора feature-флагов.
Решения принимаются детерминированно, с учётом таргетинга, traffic и stickiness.
Основная реализация находится в `src/api/decisions.py`
##### Схема алгоритма decide
```aiignore
POST /api/v1/decide
        │
        ▼
[1] Загрузка активных FeatureFlag по flagKeys
        └─ если какого-то флага нет → 404
        ▼
[2] Загрузка RUNNING-экспериментов для этих флагов (+ options)
        ▼
[3] Инициализация ответа:
    для каждого флага → status=DEFAULT, value=defaultValue
        ▼
[4] Загрузка состояния пользователя:
    - последние решения (sticky)
    - активные эксперименты и занятые слоты
        ▼
ЦИКЛ по каждому флагу:
   │
   ├─ Нет эксперимента → остаётся DEFAULT
   │
   ├─ Есть предыдущее решение?
   │      ├─ Да → создаём exposure, status=STICKY
   │      └─ Нет → продолжаем
   │
   ├─ Есть targetRule?
   │      ├─ Ошибка DSL → TARGET_ERROR
   │      ├─ Пользователь не подходит → TARGET_MISS
   │      └─ Подходит → продолжаем
   │
   ├─ Проверка traffic (детерминированный hashing)
   │      ├─ Не попал → TRAFFIC_MISS
   │      └─ Попал → выбираем вариант (взвешенный hashing)
   │
   └─ Добавляем эксперимент в список новых кандидатов
        ▼
[5] Сначала применяются sticky-решения
        ▼
[6] 🔹 Разрешение конфликтов доменов
    - группировка кандидатов по доменам
    - выбор одного победителя в домене
    - учёт лимита активных экспериментов
    - проигравшие получают соответствующий статус
        ▼
[7] Создание новых Decision (APPLIED)
        ▼
[8] Commit в БД и возврат ответа в исходном порядке flagKeys
```

### 2.4 Domain-conflict ⚔
#### Что такое domain conflict и где он решается
Конфликт доменов возникает, когда у пользователя одновременно несколько “новых” кандидатов (экспериментов),
но они относятся к одному и тому же domain — тогда платформа должна применить только один эксперимент на домен. Это 
делается после того, как кандидаты прошли таргет + traffic (то есть попали в new_candidates)

#### Приоритеты: кто “побеждает” в домене ⚖
##### 1. Формирование кандидатов
Кандидат создаётся с полем priority, где:
> priority = int(exp.priority or 100)
то есть если приоритет не задан — дефолт 100.

##### 2. Выбор победителя в домене
Дальше для каждого домена кандидаты сортируются так:
> ключ сортировки: (priority ASC, tie_hash ASC)

Победитель — это первый элемент списка. 
Это означает: меньшее значение priority = выше приоритет
Eсли приоритеты равны → решает tiebreaker (ниже tie_hash выигрывает)
Проигравшим в этом домене ставится:
```aiignore
status="DOMAIN_CONFLICT_LOST"
```

##### 3. Global limit: если доменов-победителей больше, чем свободных слотов
После того как мы получили по одному победителю на домен (domain_winners), может оказаться, что:
победителей больше, чем free_slots (лимит активных экспериментов на пользователя)
Тогда запускается второй отбор — уже между доменами:
> сортируем domain_winners по (priority ASC, tie_hash ASC)
и берём первые free_slots. 

Те победители доменов, которые не попали в итоговый chosen, получают:
```aiignore
status="LIMIT_LOST"
```

##### 4. Domain lock: что это и зачем
Domain lock — это механизм, который говорит:
> если пользователь уже находится в активном эксперименте в домене X, то новые эксперименты в этом домене ему не выдаём (пока старый активен).

Он вычисляется из БД по решениям пользователя:
- берём DecisionsModel пользователя
- join с ExperimentModel
- учитываем только эксперименты isActive=True и со статусом RUNNING/PAUSED
- строим domain -> (expId, version)

Где применяется domain lock в runtime
- Сразу при обработке флага, ещё до таргета/traffic: Если домен залочен на другой (expId, version) → статус DOMAIN_LOCKED, возвращаем default.
- ещё раз перед группировкой кандидатов, чтобы отсеять залоченных кандидатов при финальном выборе.

Таким образом:
> домен может быть занят уже активным экспериментом
новый эксперимент туда не попадёт, даже если прошёл таргет+traffic

##### 5. Tiebreaker: как работает tie_hash
Tiebreaker нужен, чтобы детерминированно выбирать победителя, когда приоритеты одинаковые (или когда нужен устойчивый порядок).
tie_hash(user_id, domain, exp_id, version) строится так:
- берём строку вида
"{salt}|tie|u:{user}|d:{domain}|e:{exp_id}|v:{version}"
- считаем sha256 
- переводим hex → int

Свойства:
- детерминированный: один и тот же пользователь при тех же параметрах всегда получит один и тот же tie-break 
- равномерный: sha256 даёт хорошее распределение 
- стабильный: не зависит от порядка кандидатов в списке и от времени

##### 6. Итоговая мини схема алгоритма 🎇
```aiignore
NEW_CANDIDATES
      │
      ▼
[1] Проверка DOMAIN_LOCK
      └─ занятый домен → DOMAIN_LOCKED
      ▼
[2] Группировка по domain
      ▼
[3] В каждом domain:
      сортировка (priority ↑, tie_hash ↑)
      ├─ первый → winner
      └─ остальные → DOMAIN_CONFLICT_LOST
      ▼
[4] Проверка лимита free_slots
      сортировка winners (priority ↑, tie_hash ↑)
      ├─ top N → APPLIED
      └─ остальные → LIMIT_LOST
```

### 2.5 Метрики: хранение и подсчет 🧾
#### 1. Формат хранения 📎
Каждая метрика содержит:
- key — уникальный идентификатор 
- aggregation — JSON-описание формулы

Структура aggregation:
```aiignore
{
  inputs: { var_name : { agg, eventKey, valueField } },
  expr: "формула"
}
```

#### 2. Из чего состоит метрика 🧱
> Метрика = входные агрегаты + формула

1. inputs — SQL-агрегации по событиям: COUNT, SUM, AVG , MIN / MAX , P95 / P99 , COUNT_DISTINCT_SUBJECT
2. expr — арифметическое выражение, объединяющее входы (например: orders / clicks)

#### 3. Как считается метрика ⚙
1. SQL-агрегация: Для каждого input выполняется SQL-запрос к EventsModel
2. После получения всех входных значений: Формула вычисляется через безопасный AST-парсер
(без использования eval).

> деление на 0 → результат None
> 
> один из входов None → итог None

### 2.6 Search и Similar в библиотеке экспериментов 🔍
#### Search (/library/search) 🧶
Реализован полнотекстовый поиск по библиотеке архивированных экспериментов.
Как работает:
- Используется PostgreSQL tsvector + plainto_tsquery. 
- Поиск выполняется по searchVector. 
- Результаты сортируются по ts_rank (релевантность). 
- Дополнительно поддерживаются фильтры: flag_key, outcome, creator_id, target_metric_id, диапазон дат, пагинация через offset/limit.

Итог:
> Full-text search + фильтры + ранжирование по релевантности

#### Similar (/library/similar/{exp_id}) 🤝🏻
Поиск похожих экспериментов на основе скоринга.
Алгоритм:
```aiignore
GET /library/similar/{exp_id}
            │
            ▼
[1] Загрузка текущего эксперимента
    - flag
    - domain
    - targetRule
    - структура вариантов (weights)
    - метрики
    - target metric
            │
            ▼
[2] Формирование пула кандидатов (library)
    WHERE isActive = true
    И (flag совпадает
       ИЛИ domain совпадает
       ИЛИ target metric совпадает)
    LIMIT = pool
            │
            ▼
[3] Скоринг каждого кандидата
    score_exp_to_lib(...)
        ├─ совпадение flag
        ├─ совпадение domain
        ├─ близость targetRule
        ├─ схожесть структуры вариантов
        ├─ пересечение метрик
        └─ совпадение target metric
            │
            ▼
[4] Фильтрация score > 0
            │
            ▼
[5] Сортировка по score ↓
            │
            ▼
[6] Возврат top-N (limit)
```

#### ✅ Итог:
| Search | Similar |
|--------|----------|
| Поиск по словам | Поиск по смысловой близости |
| Использует PostgreSQL tsvector | Использует скоринговую модель |
| Релевантность по тексту (ts_rank) | Релевантность по структуре эксперимента |
| Работает по `q` (query) | Работает по `exp_id` |
| Поддерживает фильтры и пагинацию | Возвращает top-N по score |


## Тестирование 💻
Тесты лежат в папке `/tests`

Запуск:
```bash
pytest -q
```

Посмотреть покрытие:
```bash
pytest --cov=src --cov-report=term-missing
```



## Ограничения и допущения ⏳

- `/decide`: лимит активных экспериментов на пользователя — **2** (MAX_ACTIVE_EXPERIMENTS_PER_USER).
- `/decide`: при ошибке в target DSL эксперимент не применяется (возвращается default, статус `TARGET_ERROR`).
- `/report/timeline`: максимальное число временных сегментов — **300** (MAX_SEGMENTS), иначе возвращается ошибка с рекомендацией увеличить `segmentMinutes`.
- `/report/timeline`: `segmentMinutes` ограничен диапазоном **1..10080**.
- Метрики: формулы поддерживают только арифметику `+ - * /` и переменные из `inputs`.
- Метрики: деление на 0 и “неопределённые” входы приводят к результату `null`.
- Similar: скоринг выполняется не по всей библиотеке — используется ограниченный пул кандидатов (`pool`) и выдаётся top-N (`limit`).
- Упрощены выводы по результатам экспериментов.


## Использование ИИ 🧠🦾
Невозможно четко выделить части кода написанные ИИ, так как я пользовалась им как вспомогательным инструментом.
Отмечу ключевые аспекты, где он использовался:
1. Обсуждение ТЗ и архитектуры.
2. Вопросы по новым методам и алгоритмам, разъяснение нового материала
3. Помощь в написании сложных алгоритмов.
4. Помощь в написании и дебаге тяжелых SQL-запросов.
5. Помощь в дебаге платформы.
6. Улучшение структуры и качества оформления документации, подбор лучших формулировок.
7. Оптимизация рутинной работы
8. Помощь в написании тестов
