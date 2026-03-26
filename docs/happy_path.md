# Привет-привет!
### Это путеводитель для демонстрации happy-path Начнем.

### Важно! Некоторые части решения конфликтов (а именно алерты) были продемонстрированы в edge-cases в файле `docs/happy_path.md` Поэтому настоятельно рекомендую пройти сначала тот сценарий

В проекте уже есть данные, иногда мы будем обращаться к ним в целях экономии времени. Эти данные будут с пометкой seed.
> Также настоятельно рекомендую пользоваться интерактивной документацией для тестирования (http://0.0.0.0/docs). Она и приятная, и удобная!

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

#### 2. Create Feature Flag
POST /api/v1/feature_flags
```bash
{
  "key": "Sale",
  "isActive": true,
  "defaultValue": 30,
  "type": "number",
  "description": "New sale",
  "meta": {
    "additionalProp1": {}
  }
}
```
Ожидаемый ответ
```bash
{
  "id": 5,
  "isActive": true,
  "key": "Sale",
  "defaultValue": 30,
  "type": "number",
  "description": "New sale",
  "meta": {
    "additionalProp1": {}
  },
  "creatorId": 2,
  "createdAt": "..."
}
```

#### 2.1 Create the same Feature Flag (edge-case)
POST /api/v1/feature_flags
```bash
{
  "key": "Sale",
  "isActive": true,
  "defaultValue": 30,
  "type": "number",
  "description": "New sale",
  "meta": {
    "additionalProp1": {}
  }
}
```
Ожидаемый ответ
```bash
409 CONFLICT
{
  "traceId": "0b44d99ab4394172a85c257eb58ef54b",
  "timestamp": "2026-02-24T00:47:30.871210+00:00",
  "path": "/api/v1/feature_flags",
  "error": {
    "code": "UNIQUE_VIOLATION",
    "message": "Resource already exists"
  }
}
```

#### 3. Create Metric
POST /api/v1/metrics_catalogue
```bash
{
  "key": "total conversion",
  "aggregation": {
    "inputs": {
      "conversion": {
        "agg": "COUNT",
        "eventKey": "BUY"
      }
    },
    "expr": "conversion"
  }
}
```
Ожидаемый ответ
```bash
{
  "id": 3,
  "key": "total conversion",
  "aggregation": {
    "inputs": {
      "conversion": {
        "agg": "COUNT",
        "eventKey": "BUY",
        "valueField": null
      }
    },
    "expr": "conversion"
  },
  "isActive": true
}
```

#### 4. Create Experiment
POST /api/v1/experiments (есть seed)
```bash
{
  "name": "Higher sale",
  "hypothesis": "Higher sale will improve our conversion",
  "flagId": 5,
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
    "id": 5,
    "name": "Higher sale",
    "hypothesis": "Higher sale will improve our conversion",
    "startAt": null,
    "endAt": null,
    "creatorId": 2,
    "flagId": 5,
    "status": "DRAFT",
    "approverComment": null,
    ...
  },
  "warnings": []
}
```

#### 4.1 Create Experiment with the same domain (pre-edge-case) Далее нам пригодится этот экспермент
POST /api/v1/experiments (seed)
```bash
{
  "name": "Higher sale num 2",
  "hypothesis": "Higher sale will improve our conversion",
  "flagId": 5,
  "traffic": 0.7,
  "targetRule": "country == 'russia'",
  "domain": "prod",
  "priority": 4,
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
    "id": 6,
    "name": "Higher sale num 2",
    "hypothesis": "Higher sale will improve our conversion",
    "startAt": null,
    "endAt": null,
    "creatorId": 2,
    "flagId": 5,
    "status": "DRAFT",
    "approverComment": null,
    ...
  },
  "warnings": []
}
```

! Для этого экспериментера уже закреплена approve группа

#### 5. Send to review
POST /api/v1/experiments/{id}/send_to_review
```bash
Требуется только id = 5
```
Ожидаемый ответ
```bash
{
  "status": "OK",
  "warnings": [] # если не создавали доменов prod
}
```

#### 5.1 Send to review (edge-case + демо доп фичи с конфликтами)
POST /api/v1/experiments/{id}/send_to_review
```bash
Требуется только id(6) # Второго созданного эксперимента
```
Ожидаемый ответ
```bash
{
  "status": "OK",
  "warnings": [
    {
      "code": "DOMAIN_CONFLICT",
      "message": "Found 1 active experiments with same domain",
      "details": {
        "domain": "prod",
        "experimentIds": [
          5
        ]
      }
    }
  ]
}
```

#### 6. login как approver (seed)
POST /api/v1/auth/login
```bash
{
  "email": "app1@example.com",
  "password": "TheHardestWorker2026"
}
```
Ожидаемый ответ
```bash
{
  "accessToken": "...",
  "expiresIn": 3600,
  "user": {
    "id": 3,
    "email": "app1@example.com",
    "login": "BOB",
    "role": "APPROVER",
    "isActive": true,
    "createdAt": "...",
    "updatedAt": "..."
  }
}
```
Отсюда тоже забираем токен


#### 7. Approve experiment
POST /api/v1/approvers/action
```bash
{
  "expId": 5,
  "status": "APPROVED"
}
```
Ожидаемый ответ
```bash
{
  "status": "success"
}
```

#### 7.1 Approve experiment (pre-edge-case)
POST /api/v1/approvers/action
```bash
{
  "expId": 6,
  "status": "APPROVED"
}
```
Ожидаемый ответ
```bash
{
  "status": "success"
}
```

Возращаем в заголовки access token экспериментера. Далее будем действовать от его лица.

#### 8. Start experiment
POST /api/v1/experiments/{id}/start
```bash
Требуется только id 5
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
        "domain": "prod",
        "experimentIds": [
          6
        ]
      }
    }
  ]
}
```

#### 8.1 Start experiment (edge-case)
POST /api/v1/experiments/{id}/start
```bash
Требуется только id 6
```
Ожидаемый ответ
```bash
409 CONFLICT # Так как на один флаг можно запустить только один эксперимент
{
  "traceId": "74932af499c3400c8bb81a055c593d89",
  "timestamp": "2026-02-24T00:58:50.492003+00:00",
  "path": "/api/v1/experiments/4/start",
  "error": {
    "code": "CONFLICT",
    "message": "Another experiment with this flag id is already started"
  }
}
```

#### 9. Decision
POST /api/v1/decide
```bash
{
  "flagKeys": [
    "Sale"
  ],
  "attrs": {
    "id": "1",
    "country": "russia"
  }
}
```
Ожидаемый ответ ЕСЛИ ЭКСПЕРИМЕНТ ПРИМЕНИЛСЯ. Следует повторять операцию, меняя id у юзера пока не применится эксперимент
```bash
{
  "items": [
    {
      "decisionId": 1,
      "flagKey": "Sale",
      "value": ...,
      "experimentApplied": true,
      "status": "APPLIED"
    }
  ]
}
```
Иные варианты, в зависимости от поданных данных
Случай 1
```bash
{
  "items": [
    {
      "decisionId": null,
      "flagKey": "Sale",
      "value": 30,
      "experimentApplied": false,
      "status": "TRAFFIC_MISS"
    }
  ]
}
```
Случай 2
```bash
{
  "items": [
    {
      "decisionId": null,
      "flagKey": "Sale",
      "value": 30,
      "experimentApplied": false,
      "status": "TARGET_MISS"
    }
  ]
}
```

#### 9.1 Decision (повторный запрос по тому же id)
POST /api/v1/decide
```bash
{
  "flagKeys": [
    "Sale"
  ],
  "attrs": {
    "id": "1",
    "country": "russia"
  }
}
```
Ожидаемый ответ
```bash
{
  "items": [
    {
      "decisionId": 2,
      "flagKey": "Sale",
      "value": ...,
      "experimentApplied": true,
      "status": "STICKY"
    }
  ]
}
```
#### 10. Event
POST /api/v1/events
```bash
{
  "items": [
    {
      "eventId": "1",
      "decisionId": decisionId,
      "eventKey": "EXPOSURE",
      "props": {
        "additionalProp1": {}
      },
      "occurredAt": "2026-02-24T00:34:28.176Z"  # следует поменять на текущее время
    },
{
      "eventId": "2",
      "decisionId": decisionId,
      "eventKey": "BUY",
      "props": {
        "additionalProp1": {}
      },
      "occurredAt": "2026-02-24T00:35:28.176Z"  # следует поменять на текущее время
    }
  ]
}
```
Ожидаемый ответ
```bash
{
  "accepted": 2,
  "duplicates": 0,
  "rejected": 0,
  "errors": []
}
```

#### 10.1 Event (повторный запрос тех же events)
POST /api/v1/events
```bash
{
  "items": [
    {
      "eventId": "1",
      "decisionId": decisionId,
      "eventKey": "EXPOSURE",
      "props": {
        "additionalProp1": {}
      },
      "occurredAt": "2026-02-24T00:34:28.176Z"  # следует поменять на текущее время
    },
{
      "eventId": "2",
      "decisionId": decisionId,
      "eventKey": "BUY",
      "props": {
        "additionalProp1": {}
      },
      "occurredAt": "2026-02-24T00:35:28.176Z"  # следует поменять на текущее время
    }
  ]
}
```
Ожидаемый ответ
```bash
{
  "accepted": 0,
  "duplicates": 2,
  "rejected": 0,
  "errors": []
}
```

#### 11. Finish experiment
POST /api/v1/experiments/{id}/finish
```bash
Требуется только id
```
Ожидаемый ответ
```bash
{
  "status": "OK",
  "outcome": "ROLLOUT"/"NO EFFECT", # тут зависит от варианта, который вам выпал
  "winnerOptionId": ..., # (id победившей опции)
  "guardRailTriggered": false
}
```

#### 11.1 Finish experiment (Завершим уже завершенный эксперимент)
POST /api/v1/experiments/{id}/finish
```bash
Требуется только id
```
Ожидаемый ответ
```bash
409 CONFLICT
{
  "traceId": "281a22c8403f4d0ca713a7ea3217c5ac",
  "timestamp": ...",
  "path": "/api/v1/experiments/5/finish",
  "error": {
    "code": "CONFLICT",
    "message": "You cannot deactivate not running or paused experiment"
  }
}
```

#### 12. Get report
GET /api/v1/experiments/{id}
```bash
Требуется только id
```
Ожидаемый ответ
```bash
{
  "id": ...(3),
  "name": "Higher sale",
  "hypothesis": "Higher sale will improve our conversion",
  "startAt": ...,
  "endAt": ...,
  "creatorId": 2,
  "flagId": 3,
  "status": "COMPLETED",
  "approverComment": null,
  "version": 1,
  "traffic": 0.7,
  "targetRule": "country == 'russia'",
  "priority": 3,
  "domain": "prod",
  "outcome": "ROLLOUT",
  "results": {
    "window": {
      "to": ...,
      "from": ...
    },
    "winner": {
      "value": 1,
      "liftAbs": 1,
      "liftRel": null,
      "optionId": 6,
      "controlValue": 0,
      "controlOptionId": 5
    },
    "options": [
      {
        "metrics": {
          "total conversion": 0
        },
        "optionId": 5,
        "isControl": true,
        "optionKey": "default sale"       # тут отчет метрик по опциям
      },
      {
        "metrics": {
          "total conversion": 1
        },
        "optionId": 6,
        "isControl": false,
        "optionKey": "new sale"
      }
    ],
    "outcome": "ROLLOUT"/"NO EFFECT",   # наш вывод
    "computedAt": ...,
    "guardrails": {
      "items": [
        {
          "action": "PAUSE",
          "breached": false,
          "metricId": 2,
          "windowTo": "...",
          "metricKey": "error",
          "threshold": 0.4,
          "comparison": ">",
          "windowFrom": "...",
          "actualValue": null,
          "guardRailId": 3,
          "windowMinutes": 1
        }
      ],
      "triggered": false,
      "triggeredMetrics": []
    },
    "targetMetric": {
      "key": "total conversion",  
      "value": 1,                # тут обязательно 1, тк это значение и соответствует агрегации нашей метрики
      "metricId": 3
    }
  },
  "options": [
    {
      "id": 5,
      "key": "default sale", 
      "weight": 0.2,
      "value": 30,
      "isControl": true
    },
    {
      "id": 6,
      "key": "new sale",
      "weight": 0.5,
      "value": 50,
      "isControl": false
    }
  ],
  "metrics": [
    {
      "metricId": 3,
      "metricName": "total conversion",
      "role": "TARGET"
    }
  ],
  "guardRails": [
    {
      "metricId": 2,
      "metricName": "error",
      "threshold": 0.4,
      "comparison": ">",
      "windowMinutes": 1,
      "action": "PAUSE"
    }
  ]
}
```

#### 13. Archive experiment
GET /api/v1/library/{id}/archive
```bash
id первого эксперимента (3)
{
  "summary": "sales",
  "tags": [
    "sale", "higher", "cats"
  ],
  "reason": "good report"
}
```
Ожидаемый ответ
```bash
{
  "id": ...,
  "isActive": true,
  "expId": (3),
  ...
  "tags": [
    "sale",
    "higher",
    "cats"
  ],
  "platforms": null,
  "countries": null,
  ...
}
```