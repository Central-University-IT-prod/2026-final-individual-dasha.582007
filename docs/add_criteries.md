# Добро пожаловать
### Это путеводитель по сценариям для демонстрации доп критериев Начнем.

### Важно! Некоторые части решения конфликтов (а именно алерты) были продемонстрированы в edge-cases в файле `docs/happy_path.md` Поэтому настоятельно рекомендую пройти сначала тот сценарий

В проекте уже есть данные, иногда мы будем обращаться к ним в целях экономии времени. Эти данные будут с пометкой seed.
> Также настоятельно рекомендую пользоваться интерактивной документацией для тестирования (http://0.0.0.0/docs). Она и приятная, и удобная!

### C9. Learnings Library — база знаний и поиск похожих экспериментов
#### 1. login (experimenter (seed))
POST /api/v1/auth/login
```bash
{
  "email": "user@example.com",
  "password": "123321123"
}
```
Ожидаемый ответ
```bash
{
  "accessToken": "...",
  "expiresIn": 3600,
  "user": {
    "id": 2,
    "email": "user@example.com",
    "login": "experimenter",
    "role": "EXPERIMENTER",
    "isActive": true,
    "createdAt": "...",
    "updatedAt": "..."
  }
}
```

Отсюда необходимо забрать accessToken и далее отправлять его в заголовках запроса

#### 2. Создаем эксперимент похожий на тот, что архивировали в happy-path
POST /api/v1/experiments
```bash
{
  "name": "Higher sale num 3",
  "hypothesis": "Higher sale will improve our conversion",
  "flagId": 3,
  "traffic": 0.7,
  "targetRule": "country == 'russia'",
  "domain": "prod",
  "priority": 3,
  "options": [
    {
      "key": "default sale",
      "weight": 0.2,
      "value": 30,
      "isControl": true
    },
{
      "key": "new sale",
      "weight": 0.5,
      "value": 50,
      "isControl": false
    }
  ],
  "metrics": [
    {
      "metricId": 3,
      "role": "TARGET"
    }
  ],
  "guardRails": [
    {
      "metricId": 2,
      "threshold": 0.4,
      "comparison": ">",
      "windowMinutes": 1,
      "action": "PAUSE"
    }
  ]
}
```
Ожидаемый ответ
```bash
{
  "item": {
    "id": ...(далее exp_id),
    "name": "Higher sale",
    ...
  },
  "warnings": []
}
```

#### 3. Поиск похожих в библиотеке
POST /api/v1/library/similar/{exp_id}
```bash
Нам потребуется только exp_id
```
Ожидаемый ответ
```bash
{
  "items": [
    {
      "id": 1,
      "expId": ...(3),
      "version": 1,
      "name": "Higher sale",
      "summary": "string",
      "flagKey": "Sale",
      "domain": "prod",
      "outcome": "ROLLOUT",
      "targetMetricId": 3,
      "targetMetricValue": 1,
      "guardRailTriggered": false,
      "triggeredMetrics": [],
      "completedAt": "2026-02-24T00:38:37.686708+00:00",
      "score": 100  # важный параметр для проверки качества скоринга
    }
  ]
}
```

#### 4. Поиск по словам в библиотеке
POST /api/v1/library/search
```bash
В параметр q: "higher"
```
Ожидаемый ответ
```bash
{
  "items": [
    {
      "id": 1,
      "isActive": true,
      "expId": ...(3),
      "version": 1,
      "name": "Higher sale",
      "hypothesis": "Higher sale will improve our conversion",
      ...
    }
  ],
  "page": 0,
  "size": 20,
  "total": 1
}
```

#### 5. Поиск по фильтрам
POST /api/v1/library/filter
```bash
В параметр domain: "prod"
```
Ожидаемый ответ
```bash
{
  "items": [
    {
      "id": 1,
      "expId": (3),
      "version": 1,
      "name": "Higher sale",
      "summary": "string",
      "flagKey": "Sale",
      "domain": "prod",
      ...
    }
  ],
  "page": 0,
  "size": 20,
  "total": 2
}
```

### C11. Разруливание конфликтующих экспериментов
Оповещения также демонстрировались в happy-path
Воспользуемся заранее созданными и одобренными экспериментами.

#### 1. Запуск экспериментов
POST /api/v1/experiments/{id}/start
```bash
id = 1
```
Ожидаемый ответ
```bash
{
  "status": "Running",
  "warnings": [
    {
      "code": "DOMAIN_CONFLICT",
      "message": "Found 1 active experiments with same domain",
      "details": {
        "domain": "screen",
        "experimentIds": [
          2
        ]
      }
    }
  ]
}
```
Повторяем операцию со вторым экспериментом
POST /api/v1/experiments/{id}/start
```bash
id = 2
```
Ожидаемый ответ
```bash
{
  "status": "Running",
  "warnings": [
    {
      "code": "DOMAIN_CONFLICT",
      "message": "Found 1 active experiments with same domain",
      "details": {
        "domain": "screen",
        "experimentIds": [
          1
        ]
      }
    }
  ]
}
```

#### 2. Разруливание конфликтов в decisions
POST /api/v1/decide
Ниже приведены различные исходы запросов, чтобы продемонстрировать поведение платформы
Случай 1
```bash
{
  "flagKeys": [
    "NewColorButton", "NewPreview"
  ],
  "attrs": {
    "id": "12",
    "age": "18"
  }
}
```
Ожидаемый ответ. В один эксперимент трафик не попал
```bash
{
  "items": [
    {
      "decisionId": null,
      "flagKey": "NewColorButton",
      "value": "blue",
      "experimentApplied": false,
      "status": "TRAFFIC_MISS"
    },
    {
      "decisionId": 1,
      "flagKey": "NewPreview",
      "value": "pink",
      "experimentApplied": true,
      "status": "APPLIED"
    }
  ]
}
```

Случай 2
```bash
{
  "flagKeys": [
    "NewColorButton", "NewPreview"
  ],
  "attrs": {
    "id": "13",
    "age": "18"
  }
}
```
Ожидаемый ответ. Проигрыш в конфликте доменов. Подробнее можно изучить в документации.
```bash
{
  "items": [
    {
      "decisionId": 2,
      "flagKey": "NewColorButton",
      "value": "blue",
      "experimentApplied": true,
      "status": "APPLIED"
    },
    {
      "decisionId": null,
      "flagKey": "NewPreview",
      "value": "old",
      "experimentApplied": false,
      "status": "DOMAIN_CONFLICT_LOST"
    }
  ]
}
```

#### 3. У пользователя превышен лимит экспериментов
Запускаем еще 2 эксперимента
POST /api/v1/experiments/{id}/start
```bash
id = 3, 4
```
Ожидаемый ответ
```bash
{
  "status": "Running",
  "warnings": []
}
```

POST /api/v1/decide
```bash
{
  "flagKeys": [
    "NewColorButton", "NewPreview", "NewLife", "New"
  ],
  "attrs": {
    "id": "13",
    "age": "18"
  }
}
```
Ожидаемый ответ
```bash
{
  "items": [
    {
      "decisionId": null,
      "flagKey": "NewColorButton",
      "value": "blue",
      "experimentApplied": false,
      "status": "LIMIT_LOST"     # Превышен лимит 2 активных экспериментов на 1 пользователя
    },
    {
      "decisionId": null,
      "flagKey": "NewPreview",
      "value": "old",
      "experimentApplied": false,
      "status": "DOMAIN_CONFLICT_LOST"
    },
    {
      "decisionId": 1,
      "flagKey": "NewLife",
      "value": "blue",
      "experimentApplied": true,
      "status": "APPLIED"
    },
    {
      "decisionId": 2,
      "flagKey": "New",
      "value": "pink",
      "experimentApplied": true,
      "status": "APPLIED"
    }
  ]
}
```

