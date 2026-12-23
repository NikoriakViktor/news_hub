window.sessionTraces = {
  "commit": [
    {
      "action": "Story(...)",
      "status": "transient",
      "sql": [],
      "note": "Є об’єкт у пам’яті. База ще не отримала запиту."
    },
    {
      "action": "session.add(story)",
      "status": "pending",
      "sql": [],
      "note": "Сесія запланувала вставку."
    },
    {
      "action": "await session.flush()",
      "status": "persistent",
      "sql": [
        "INSERT INTO stories (url, title, summary, source_id) VALUES (?, ?, ?, ?)"
      ],
      "note": "Отримали id = 1. Транзакцію ще можна скасувати."
    },
    {
      "action": "await session.get(Story, story.id)",
      "status": "persistent",
      "sql": [],
      "note": "Сесія знайшла цей самий об’єкт за первинним ключем."
    },
    {
      "action": "await session.commit()",
      "status": "persistent",
      "sql": [],
      "note": "Зміни зафіксовано. Об’єкт і далі належить сесії."
    },
    {
      "action": "select(Source).options(selectinload(Source.stories))",
      "status": "detached",
      "sql": [
        "SELECT sources.id, sources.name FROM sources",
        "SELECT stories.source_id, stories.id, stories.url, stories.title, stories.summary FROM stories WHERE stories.source_id IN (?)"
      ],
      "note": "Нова сесія. Кількість новин — 1. Відстежуємо стан початкового об’єкта."
    }
  ],
  "rollback": [
    {
      "action": "Story(...)",
      "status": "transient",
      "sql": [],
      "note": "Є об’єкт у пам’яті. База ще не отримала запиту."
    },
    {
      "action": "session.add(story)",
      "status": "pending",
      "sql": [],
      "note": "Сесія запланувала вставку."
    },
    {
      "action": "await session.flush()",
      "status": "persistent",
      "sql": [
        "INSERT INTO stories (url, title, summary, source_id) VALUES (?, ?, ?, ?)"
      ],
      "note": "Отримали id = 1. Транзакцію ще можна скасувати."
    },
    {
      "action": "await session.get(Story, story.id)",
      "status": "persistent",
      "sql": [],
      "note": "Сесія знайшла цей самий об’єкт за первинним ключем."
    },
    {
      "action": "await session.rollback()",
      "status": "transient",
      "sql": [],
      "note": "Нова історія знову поза сесією. Значення id в Python не доводить, що рядок існує."
    },
    {
      "action": "select(Source).options(selectinload(Source.stories))",
      "status": "transient",
      "sql": [
        "SELECT sources.id, sources.name FROM sources",
        "SELECT stories.source_id, stories.id, stories.url, stories.title, stories.summary FROM stories WHERE stories.source_id IN (?)"
      ],
      "note": "Нова сесія. Кількість новин — 0. Відстежуємо стан початкового об’єкта."
    }
  ],
  "duplicate": [
    {
      "action": "Story(...)",
      "status": "transient",
      "sql": [],
      "note": "Є об’єкт у пам’яті. База ще не отримала запиту."
    },
    {
      "action": "session.add(story)",
      "status": "pending",
      "sql": [],
      "note": "Сесія запланувала вставку."
    },
    {
      "action": "await session.flush()",
      "status": "persistent",
      "sql": [
        "INSERT INTO stories (url, title, summary, source_id) VALUES (?, ?, ?, ?)"
      ],
      "note": "Отримали id = 1. Транзакцію ще можна скасувати."
    },
    {
      "action": "await session.get(Story, story.id)",
      "status": "persistent",
      "sql": [],
      "note": "Сесія знайшла цей самий об’єкт за первинним ключем."
    },
    {
      "action": "IntegrityError",
      "status": "transient",
      "sql": [
        "INSERT INTO stories (url, title, summary, source_id) VALUES (?, ?, ?, ?)"
      ],
      "note": "Другий INSERT порушив UNIQUE. Обидві вставки відкочено. Сесію треба відновити."
    },
    {
      "action": "await session.rollback()",
      "status": "transient",
      "sql": [],
      "note": "Нова історія знову поза сесією. Значення id в Python не доводить, що рядок існує."
    },
    {
      "action": "select(Source).options(selectinload(Source.stories))",
      "status": "transient",
      "sql": [
        "SELECT sources.id, sources.name FROM sources",
        "SELECT stories.source_id, stories.id, stories.url, stories.title, stories.summary FROM stories WHERE stories.source_id IN (?)"
      ],
      "note": "Нова сесія. Кількість новин — 0. Відстежуємо стан початкового об’єкта."
    }
  ]
}
