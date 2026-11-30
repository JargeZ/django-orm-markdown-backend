# 12. Пометка моделей и роутер

Покрываемые требования: ROUTE-001 … ROUTE-009. Тестовый проект сам использует пометку и
роутер: модели `tests/testapp` и демо-приложений унаследованы от `MarkdownModelMixin` без
алиаса, `DATABASE_ROUTERS` — `MarkdownRouter`. Поэтому весь тестовый набор проверяет
маршрутизацию. Сценарии ниже проверяют правила по отдельности. Модели с ошибками
конфигурации объявляются во временном реестре (`isolate_apps`).

```gherkin
Сценарий: Пометка не меняет миграции
  Покрывает: ROUTE-001
  Дано модели тестового проекта и демо-проекта помечены MarkdownModelMixin
  Когда выполняется makemigrations --check --dry-run
  Тогда изменений нет
  Тест: tests/backend/test_routing.py::test_marking_needs_no_migrations

Сценарий: База по умолчанию — единственная markdown-база
  Покрывает: ROUTE-002, ROUTE-003
  Дано в DATABASES одна markdown-база "markdown"
  Тогда get_markdown_database(Author) равно "markdown"
  И для Restaurant (multi-table), ActiveAuthor (proxy) и промежуточной модели Article.tags — тоже "markdown"
  И для auth.User — None
  Тест: tests/backend/test_routing.py::test_default_database_is_the_only_markdown_database

Сценарий: Явный алиас и алиас абстрактной базы
  Покрывает: ROUTE-002
  Дано абстрактная база приложения с markdown_database = "config" и её наследник
  Тогда база наследника — "config"
  И переопределённый get_markdown_database() возвращает свой алиас
  Тест: tests/backend/test_routing.py::test_explicit_alias_is_inherited

Сценарий: Без алиаса и при нескольких markdown-базах база не определяется
  Покрывает: ROUTE-002, ROUTE-009
  Дано модель без markdown_database
  Когда в DATABASES две markdown-базы
  Тогда get_markdown_database() бросает ImproperlyConfigured с алиасами обеих баз
  И проверка модели сообщает django_markdown_backend.E001
  Тест: tests/backend/test_routing.py::test_default_database_must_be_unambiguous

Сценарий: Исторические модели и модели вне реестра
  Покрывает: ROUTE-003, ROUTE-004
  Дано исторические модели из состояния миграций testapp
  Тогда историческая Author и её промежуточные M2M относятся к "markdown"
  И модель "testapp.Pony", которой нет в реестре, относится к базе приложения testapp
  И модель неустановленного приложения и модель приложения auth — None
  Тест: tests/backend/test_routing.py::test_historical_and_unknown_models

Сценарий: Чтение и запись markdown-модели
  Покрывает: ROUTE-005, ROUTE-006
  Тогда db_for_read и db_for_write для Author возвращают "markdown"
  И для auth.User без подсказок возвращают None
  И для Author с подсказкой instance из копии базы ("copy") возвращают "copy"
  Тест: tests/backend/test_routing.py::test_db_for_read_and_write

Сценарий: Объект основной базы по ссылке из markdown-модели читается из основной базы
  Покрывает: ROUTE-006, FMT-016
  Дано пользователь в "default" и статья с owner_id этого пользователя
  Когда читается article.owner
  Тогда это тот же пользователь, прочитанный из "default"
  Тест: tests/backend/test_routing.py::test_related_object_of_another_database

Сценарий: Связи между базами запрещены
  Покрывает: ROUTE-007
  Дано статья и автор в "markdown", пользователь в "default"
  Тогда article.author = author и article.tags.add(tag) работают
  И article.owner = user бросает ValueError
  И article.owner_id = user.pk работает
  И allow_relation для двух markdown-объектов разных баз — False
  И allow_relation для двух объектов основной базы — None
  Тест: tests/backend/test_routing.py::test_relations_across_databases_are_refused

Сценарий: В markdown-базу мигрируют только её модели
  Покрывает: ROUTE-008
  Тогда allow_migrate("markdown", "testapp", "author") — True
  И allow_migrate("default", "testapp", "author") — False
  И allow_migrate("markdown", "auth", "user") — False, а allow_migrate("default", "auth", "user") — None
  И для промежуточной модели M2M и исторической модели — как для её владельца
  И RunPython без подсказок в testapp разрешён только в "markdown"
  И подсказка target_db разрешает операцию только в указанной базе
  И для markdown-базы "copy", которой модели не принадлежат, — False
  Тест: tests/backend/test_routing.py::test_allow_migrate

Сценарий: Таблицы тестовых баз разделены по пометке
  Покрывает: ROUTE-008
  Дано тестовые базы созданы миграциями
  Тогда в "markdown" есть таблицы markdown-моделей (с M2M) и нет таблиц auth и contenttypes
  И в "default" нет таблиц markdown-моделей
  Тест: tests/backend/test_routing.py::test_tables_follow_the_marking

Сценарий: Проверки конфигурации
  Покрывает: ROUTE-009
  Тогда manage.py check тестового проекта не сообщает ошибок django_markdown_backend
  И модель с markdown_database, которого нет в DATABASES, получает E002
  И модель с markdown_database = "default" получает E003
  И без MarkdownRouter в DATABASE_ROUTERS модели получают E004
  Тест: tests/backend/test_routing.py::test_checks
```
