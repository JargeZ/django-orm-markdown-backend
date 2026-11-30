# Роутеры баз данных Django и пометка моделей

Как Django выбирает базу для модели, проверяет связи и фильтрует миграции, если баз несколько,
и как сторонний бэкенд помечает «свои» модели. Исходники: Django `6.1.3`, коммит
[`f16e25d`](https://github.com/django/django/tree/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a);
django-mongodb-backend, коммит
[`d7b8fba`](https://github.com/mongodb/django-mongodb-backend/tree/d7b8fbac220421a227731be3de8b11a72e70cb88).
Документация — [Multiple databases](https://docs.djangoproject.com/en/6.1/topics/db/multi-db/)
(Django 6.1).

## Суть

Markdown-бэкенд — вспомогательная база рядом с основной SQL-базой. Сейчас каждый проект пишет
свой роутер по `app_label` (так устроены `tests/routers.py` и `demo/project/routers.py`).
Чтобы подключение было проще, библиотека даёт пометку модели (её база — markdown-алиас) и
готовый роутер. Здесь собрано, на какие механизмы Django эта пара опирается и где у них
подводные камни.

## Ключевые принципы

- **Своих опций `Meta` у модели нет.** Неизвестный атрибут `class Meta` — `TypeError`
  (`options.py`). Пометку несёт базовый класс модели и его атрибут класса. Мы не правим
  `django.db.models.options.DEFAULT_NAMES`, хотя так иногда делают: это monkey-patch
  внутренностей Django.
- **Абстрактная модель-пометка не попадает в миграции.** `ModelState.from_model` заменяет
  абстрактные базы их собственными базами, поэтому в `CreateModel(bases=...)` пометка не
  записывается. Если добавить её к существующей модели, новой миграции не будет. Обычный
  Python-миксин (не модель) остаётся в `bases` и привязывает миграции к пути импорта
  библиотеки, поэтому его не берём.
- **В миграциях модели «исторические».** В `allow_migrate` (`hints["model"]`) и в `RunPython`
  (`apps.get_model(...)`) приходят классы, собранные из состояния миграций. У них есть `_meta`,
  но нет атрибутов класса и пользовательских баз. Узнать пометку можно только по текущему
  классу из реестра приложений: `apps.get_registered_model(app_label, model_name)`. Так делает
  `MongoRouter`. Модели, которую удалили из кода, в реестре нет.
- **Промежуточная модель M2M создаётся автоматически** и пометку не наследует. Её
  `_meta.auto_created` — класс модели, которой принадлежит поле M2M. Таблицы M2M создаются и
  очищаются вместе с этой моделью: `create_model` сам создаёт промежуточную таблицу, а `flush`
  и сброс тестовой БД собирают таблицы через `router.get_migratable_models`.
- **Если все роутеры вернули `None`, `db_for_read`/`db_for_write` берут
  `instance._state.db` из подсказки `instance`.** Иначе — `default`. Связанные объекты читаются
  через `db_manager(hints={"instance": instance})`. Поэтому для модели основной базы, на которую
  ссылается markdown-модель (FK без `db_constraint`), молчащий роутер отправит запрос в
  markdown-базу. Роутер должен ответить сам, а не возвращать `None`.
- **Связи между базами Django не поддерживает.** Если все роутеры вернули `None`,
  `allow_relation` разрешает связь только при равных `_state.db`. `False` — отказ, и
  присваивание FK или `add()` для M2M бросает `ValueError`. Присваивание `*_id` роутер не
  проверяет.
- **`allow_migrate` вызывается для каждой операции миграции, а также из `flush`, `loaddata`,
  `dumpdata`, сериализации тестовой БД и сигналов `post_migrate` (`contenttypes`, `auth`).**
  `False` молча пропускает операцию. У `RunPython`/`RunSQL` `model_name` есть, только если его
  передали в `hints`. Django предлагает соглашение `hints={"target_db": ...}`.
- **`Options.can_migrate` отсекает proxy-модели, неуправляемые (`managed = False`) и
  подменённые (swapped) модели раньше роутера.** Своё `required_db_vendor`
  (`connection.vendor`) пометкой не годится: оно хранит вендора, а не алиас, и теряется, если
  у дочерней модели своя `class Meta` без наследования.

## Выдержки из документации

### Порядок роутеров и запасной вариант

[Using routers](https://docs.djangoproject.com/en/6.1/topics/db/multi-db/#using-routers):

> The base router tries each router class in turn until one returns a database suggestion. If
> no routers return a suggestion, the base router tries the current `instance._state.db` of the
> hint instance. If no hint instance was provided, or `instance._state.db` is `None`, the base
> router will allocate the `default` database.

[Hints](https://docs.djangoproject.com/en/6.1/topics/db/multi-db/#hints):

> If an `instance` hint is present, the database from which it was fetched is recorded on its
> `instance._state.db`. Routers will need to first consult that attribute before falling back
> to any fixed alias to match Django's default behavior of fetching related instances from the
> same database.

### `allow_relation`

[`allow_relation`](https://docs.djangoproject.com/en/6.1/topics/db/multi-db/#allow_relation):

> Return `True` if a relation between `obj1` and `obj2` should be allowed, `False` if the
> relation should be prevented, or `None` if the router has no opinion. [...]
> If no router has an opinion (i.e. all routers return `None`), only relations within the same
> database are allowed.

[Cross-database relations](https://docs.djangoproject.com/en/6.1/topics/db/multi-db/#cross-database-relations):

> Django doesn't currently provide any support for foreign key or many-to-many relationships
> spanning multiple databases. If you have used a router to partition models to different
> databases, any foreign key and many-to-many relationships defined by those models must be
> internal to a single database.

### `allow_migrate` и исторические модели

[`allow_migrate`](https://docs.djangoproject.com/en/6.1/topics/db/multi-db/#allow_migrate):

> `model_name` is set by most migration operations to the value of `model._meta.model_name`
> [...]. Its value is `None` for the `RunPython` and `RunSQL` operations unless they provide it
> using hints. [...]
> When `model_name` is set, `hints` normally contains the model class under the key `'model'`.
> Note that it may be a historical model, and thus not have any custom attributes, methods, or
> managers. You should only rely on `_meta`. [...]
> Changing the behavior of `allow_migrate()` for models that already have migrations may result
> in broken foreign keys, extra tables, or missing tables.

[Data migrations and multiple databases](https://docs.djangoproject.com/en/6.1/howto/writing-migrations/#data-migrations-and-multiple-databases):

```python
class MyRouter:
    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if "target_db" in hints:
            return db == hints["target_db"]
        return True
```

> If your `RunPython` or `RunSQL` operation only affects one model, it's good practice to pass
> `model_name` as a hint to make it as transparent as possible to the router.

[`RunPython`](https://docs.djangoproject.com/en/6.1/ref/migration-operations/#runpython):

> `RunPython` does not magically alter the connection of the models for you; any model methods
> you call will go to the default database unless you give them the current database alias
> (available from `schema_editor.connection.alias` [...]).

Здесь «default database» — то, что вернут роутеры: историческая модель тоже маршрутизируется.

### Пример роутера из документации

[An example](https://docs.djangoproject.com/en/6.1/topics/db/multi-db/#an-example). Роутер
по `app_label` возвращает `None` для «чужих» моделей. Так он сочетается с другими роутерами
в `DATABASE_ROUTERS`:

```python
class AuthRouter:
    route_app_labels = {"auth", "contenttypes"}

    def db_for_read(self, model, **hints):
        if model._meta.app_label in self.route_app_labels:
            return "auth_db"
        return None

    def allow_relation(self, obj1, obj2, **hints):
        if (
            obj1._meta.app_label in self.route_app_labels
            or obj2._meta.app_label in self.route_app_labels
        ):
            return True
        return None

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if app_label in self.route_app_labels:
            return db == "auth_db"
        return None
```

### django-mongodb-backend: абстрактная модель-пометка и роутер

[`routers.py#L1-L18`](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/routers.py#L1-L18):
пометка — абстрактная модель `EmbeddedModel`. Роутер ищет текущий класс в реестре, потому что
исторический класс пометки не несёт:

```python
class MongoRouter:
    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if not model_name:
            return None
        try:
            model = apps.get_model(app_label, model_name)
        except LookupError:
            return None
        return False if issubclass(model, EmbeddedModel) else None
```

[`models.py#L7-L15`](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/models.py#L7-L15):
`EmbeddedModel(models.Model)` с `Meta: abstract = True`. Свои проверки модели делает
`@classmethod check()`. Django вызывает его для каждой конкретной модели в `manage.py check`.

## Что берём

- Пометка — абстрактная модель-миксин с атрибутом класса «алиас markdown-базы». Её можно
  добавить к существующим моделям без миграций и задать один раз на абстрактной базе
  приложения. Проверки конфигурации делает `@classmethod check()`, как в `EmbeddedModel`.
- Модель распознаётся по текущему классу из реестра (`get_registered_model`), а не по классу
  из подсказки. Промежуточная модель M2M — по модели-владельцу (`_meta.auto_created`).
  Модель, которой нет в реестре (её удалили из кода, или это временная модель теста миграций),
  и операцию без модели (`RunPython` без подсказок) относим к базе приложения, если все его
  текущие модели лежат в одной markdown-базе.
- Для markdown-моделей роутер отвечает сам. Для остальных моделей молчит (`None`), чтобы
  работали другие роутеры. Исключение — подсказка `instance` из markdown-базы: тогда маршрут
  повторяется без неё, чтобы модель основной базы не ушла в markdown-базу.
- Связь markdown-модели с моделью другой базы запрещается явно (`False`). Ссылка на другую базу
  остаётся значением `*_id` ([FMT-016](../../spec/04-format.md#fmt-016)).
- В markdown-базу мигрируют только её markdown-модели. Markdown-модели не мигрируют в другие
  базы. Подсказка `target_db` из документации Django уважается.

## Ссылки на исходный код

Django 6.1.3 (`f16e25d`):

- `ConnectionRouter`: запасной вариант `instance._state.db` —
  [`db/utils.py#L220-L239`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/db/utils.py#L220-L239);
  `allow_relation` по умолчанию сравнивает `_state.db` —
  [`#L244-L255`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/db/utils.py#L244-L255);
  `allow_migrate` по умолчанию `True` —
  [`#L257-L269`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/db/utils.py#L257-L269);
  `allow_migrate_model` передаёт `model_name` и `model` —
  [`#L271-L282`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/db/utils.py#L271-L282).
- Чтение связанного объекта с подсказкой `instance` —
  [`db/models/fields/related_descriptors.py#L169-L172`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/db/models/fields/related_descriptors.py#L169-L172);
  присваивание FK: `_state.db` несохранённого объекта и `allow_relation` —
  [`#L317-L330`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/db/models/fields/related_descriptors.py#L317-L330);
  `add()` для M2M —
  [`#L1506-L1513`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/db/models/fields/related_descriptors.py#L1506-L1513).
- Промежуточная модель M2M: `auto_created` — модель-владелец —
  [`db/models/fields/related.py#L1417-L1424`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/db/models/fields/related.py#L1417-L1424).
- Неизвестные атрибуты `Meta` —
  [`db/models/options.py#L232-L236`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/db/models/options.py#L232-L236);
  `can_migrate` (proxy, `managed`, swapped, `required_db_vendor`) —
  [`#L395-L411`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/db/models/options.py#L395-L411).
- Абстрактные базы вычищаются из `bases` исторической модели —
  [`db/migrations/state.py#L868-L895`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/db/migrations/state.py#L868-L895);
  опции — только из `original_attrs` `Meta` —
  [`#L836-L855`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/db/migrations/state.py#L836-L855).
- Операции миграций проверяют `can_migrate` и роутер —
  [`db/migrations/operations/base.py#L148-L158`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/db/migrations/operations/base.py#L148-L158);
  `RunSQL`/`RunPython` передают только `hints` —
  [`operations/special.py#L108-L112`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/db/migrations/operations/special.py#L108-L112),
  [`#L191-L197`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/db/migrations/operations/special.py#L191-L197).
- `flush` и сброс тестовой БД собирают таблицы через роутер —
  [`db/backends/base/introspection.py#L92-L100`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/db/backends/base/introspection.py#L92-L100).
- `get_registered_model` можно вызывать, пока реестр заполняется —
  [`apps/registry.py#L270-L281`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/apps/registry.py#L270-L281).
- `post_migrate` `contenttypes` и `auth` спрашивают роутер —
  [`contrib/contenttypes/management/__init__.py#L120`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/contrib/contenttypes/management/__init__.py#L120),
  [`contrib/auth/management/__init__.py#L56`](https://github.com/django/django/blob/f16e25dcb9fe55734ba4ea2b00ac34405b7df74a/django/contrib/auth/management/__init__.py#L56).

django-mongodb-backend (`d7b8fba`):

- [`django_mongodb_backend/routers.py#L1-L18`](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/routers.py#L1-L18)
- [`django_mongodb_backend/models.py#L7-L15`](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/models.py#L7-L15)
