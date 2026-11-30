# 12. Пометка моделей и роутер (ROUTE)

## Назначение

Библиотека даёт готовую пометку «модель хранится в markdown-базе» и роутер Django. Роутер по
этой пометке выбирает базу для чтения и записи, запрещает связи между базами и пропускает в
markdown-базу только её модели. Проекту не нужно писать свой роутер по `app_label`.

## Требования

### Пометка модели

- <a id="route-001"></a>**ROUTE-001.** `django_markdown_backend.models.MarkdownModelMixin` —
  абстрактная модель без полей. Markdown-модель — модель, унаследованная от неё напрямую, через
  абстрактную базу, через multi-table наследование или как proxy. Пометка не попадает в
  миграции: если добавить миксин к существующей модели или убрать его, `makemigrations` не
  найдёт изменений
  ([референс](../references/orm-backends/django-multi-db-routing.md#ключевые-принципы)).
- <a id="route-002"></a>**ROUTE-002.** База модели задаётся атрибутом класса
  `markdown_database` (алиас из `DATABASES`). Атрибут наследуется, поэтому его можно задать один
  раз на абстрактной базе приложения. Значение по умолчанию `None`: тогда база модели —
  единственный алиас `DATABASES`, у которого бэкенд markdown (`connection.vendor ==
  "markdown"`). Если таких алиасов нет или их несколько, выбор базы бросает
  `ImproperlyConfigured`, а `manage.py check` сообщает ошибку
  [ROUTE-009](#route-009). Базу возвращает classmethod `get_markdown_database()`; его можно
  переопределить, например, чтобы взять алиас из настроек.
- <a id="route-003"></a>**ROUTE-003.** `django_markdown_backend.models.get_markdown_database(model)`
  возвращает алиас markdown-базы модели или `None`, если модель не markdown. Функция понимает
  и классы, у которых пометки нет:
  - промежуточная модель M2M, созданная автоматически, относится к базе модели, которой
    принадлежит поле M2M (`_meta.auto_created`);
  - историческая модель миграций (`hints["model"]`, `apps.get_model()` в `RunPython`)
    относится к базе текущего класса с теми же `app_label` и `model_name` из реестра
    приложений;
  - модель, которой нет в реестре (её удалили из кода, или это временная модель теста
    миграций), относится к базе приложения ([ROUTE-004](#route-004)).
- <a id="route-004"></a>**ROUTE-004.** База приложения
  (`django_markdown_backend.models.get_app_markdown_database(app_label)`) определена, только
  если все текущие модели приложения — markdown-модели одной базы. В остальных случаях — `None`:
  в приложении есть модели другой базы, модели разных markdown-баз, моделей нет вовсе или
  приложение не установлено.

### Роутер

- <a id="route-005"></a>**ROUTE-005.** `django_markdown_backend.routers.MarkdownRouter`
  подключается через `DATABASE_ROUTERS`. Для моделей других баз и для связей без
  markdown-моделей он возвращает `None` (кроме случая из [ROUTE-006](#route-006)). Поэтому он
  работает вместе с другими роутерами, в любом месте списка.
- <a id="route-006"></a>**ROUTE-006.** `db_for_read` и `db_for_write`:
  - для markdown-модели роутер возвращает её базу ([ROUTE-002](#route-002)). Исключение:
    подсказка `instance` — markdown-модель той же базы, но прочитанная через `using()` из
    другой базы. Тогда роутер возвращает `instance._state.db`, чтобы связанные объекты
    читались оттуда же, как в Django по умолчанию;
  - для модели другой базы роутер возвращает `None`. Исключение: подсказка `instance` лежит в
    markdown-базе. Тогда роутер выбирает базу заново через `django.db.router`, но без
    подсказки `instance`. Иначе Django отправил бы модель основной базы в markdown-базу.
    Пример — `article.owner`, где `owner` — FK на `auth.User` со значением `owner_id`
    ([FMT-016](04-format.md#fmt-016)).
- <a id="route-007"></a>**ROUTE-007.** `allow_relation(obj1, obj2)`:
  - ни один объект не markdown-модель — `None`;
  - markdown-модель только один объект — `False`. Связь между базами запрещена: присваивание
    FK и `add()` для M2M бросают `ValueError`. Ссылка на модель другой базы задаётся значением
    `*_id` ([FMT-016](04-format.md#fmt-016));
  - оба объекта — markdown-модели: `True`, если они в одной базе, иначе `False`. База объекта —
    `_state.db`, а у несохранённого объекта — его markdown-база.
- <a id="route-008"></a>**ROUTE-008.** `allow_migrate(db, app_label, model_name=None, **hints)`:
  - если есть подсказка `target_db` (соглашение документации Django), операция разрешена
    только при `db == target_db`;
  - иначе роутер определяет базу операции. Если модель известна (`hints["model"]` или модель
    реестра по `model_name`), это её база ([ROUTE-003](#route-003)). Если модели нет
    (`RunPython`/`RunSQL` без подсказок) или её нет в реестре, это база приложения
    ([ROUTE-004](#route-004));
  - `db` — markdown-база: `True`, если база операции — `db`, иначе `False`. В markdown-базу
    не попадают модели основной базы, `contenttypes`, `auth` и markdown-модели другой
    markdown-базы;
  - `db` — не markdown-база: `False` для операции markdown-модели, иначе `None`.

  Следствия. `migrate --database <markdown-алиас>` создаёт таблицы только markdown-моделей
  этой базы, а `migrate` основной базы их не создаёт. `flush`, `loaddata`, `dumpdata` и
  сериализация тестовой БД работают по тем же правилам. Ограничение для приложения, где есть
  модели обеих баз: операции моделей, удалённых из кода, и `RunPython` без подсказок
  относятся к основной базе. Markdown-модели лучше держать в отдельном приложении или передавать
  `model_name`/`target_db` в `hints`.

### Проверки

- <a id="route-009"></a>**ROUTE-009.** `manage.py check` проверяет каждую markdown-модель
  (`@classmethod check()` миксина):

  | Код | Условие |
  |---|---|
  | `django_markdown_backend.E001` | база не определяется: `markdown_database` не задан, а markdown-баз в `DATABASES` нет или их несколько |
  | `django_markdown_backend.E002` | алиаса `markdown_database` нет в `DATABASES` |
  | `django_markdown_backend.E003` | у алиаса не markdown-бэкенд |
  | `django_markdown_backend.E004` | роутеры (`db_for_read`/`db_for_write` без подсказок) направляют модель не в её базу; подсказка — добавить `MarkdownRouter` в `DATABASE_ROUTERS` |

## Интерфейсы

```python
# settings.py
DATABASES = {
    "default": {"ENGINE": "django.db.backends.postgresql", ...},
    "content": {"ENGINE": "django_markdown_backend", "NAME": "git@github.com:org/content.git"},
}
DATABASE_ROUTERS = ["django_markdown_backend.routers.MarkdownRouter"]

# content/models.py
from django.db import models

from django_markdown_backend.models import MarkdownModelMixin


class Prompt(MarkdownModelMixin, models.Model):  # the only markdown database: "content"
    slug = models.SlugField(primary_key=True)
    owner = models.ForeignKey(  # another database: a plain id, assign owner_id
        "auth.User", models.DO_NOTHING, db_constraint=False, related_name="+"
    )


# Several markdown databases: the alias on an abstract base of the app.
class ConfigModel(MarkdownModelMixin):
    markdown_database = "config"

    class Meta:
        abstract = True


class FeatureFlag(ConfigModel):
    key = models.SlugField(primary_key=True)
```

## Ссылки

- Референсы: [`orm-backends/django-multi-db-routing.md`](../references/orm-backends/django-multi-db-routing.md),
  [`orm-backends/django-mongodb-backend.md`](../references/orm-backends/django-mongodb-backend.md)
  (`EmbeddedModel` и `MongoRouter`).
- Тесты: [`../tests/12-routing.md`](../tests/12-routing.md).
