# 05. Интеграция с iwe (IWE)

## Назначение

Как бэкенд вызывает бинарник iwe и как превращает его ответы и ошибки в поведение Django.

## Требования

- <a id="iwe-001"></a>**IWE-001.** Используемые команды:

  | Операция | Команда |
  |---|---|
  | чтение строк таблицы | `iwe find -f json -l 0 --filter F --project P` |
  | вставка | `iwe create KEY --content -` |
  | перезапись | `iwe update -k KEY -c -` |
  | проверка записанного оператором | `iwe schema validate -f json --filter '$key: {$in: [...]}'` |
  | смена pk, перенос таблицы | `iwe rename OLD NEW -f keys` |
  | удаление | `iwe delete --filter F -f keys` |
  | проверка хранилища | `iwe schema validate -f json` |

  Фильтр `F` всегда содержит `$key` (префикс таблицы или список ключей) и может содержать
  транслированные условия запроса ([QRY-010](06-queries.md#qry-010)).
- <a id="iwe-002"></a>**IWE-002.** iwe запускается без shell, с `cwd` = корень рабочего дерева,
  содержимое документа передаётся через stdin, аргументы — списком. Перед вызовом гарантируется
  наличие `.iwe/config.toml` ([IWE-004](#iwe-004)), чтобы iwe не нашёл чужой проект выше по
  дереву каталогов.
- <a id="iwe-003"></a>**IWE-003.** Ошибки iwe отображаются так:

  | Ситуация | Исключение |
  |---|---|
  | нарушения схемы в отчёте `schema validate` | `DataError` со строками `<key> › <путь>: <сообщение>` |
  | документ уже существует / не найден | `IntegrityError` / `DatabaseError` |
  | иной ненулевой код, невалидный JSON | `DatabaseError` с командой (без секретов) и stderr |
  | бинарник не найден, таймаут `TIMEOUT` | `ImproperlyConfigured` / `OperationalError` |

- <a id="iwe-004"></a>**IWE-004.** Если в репозитории нет `.iwe/config.toml`, бэкенд создаёт его
  при первой записи (он попадает в тот же коммит) с настройками:
  `version = 3`; `[markdown] refs_extension = ".md"`;
  `[markdown.formatting] preserve_newlines = true, preserve_line_breaks = true,
  line_break_style = "spaces", rule_token_count = 3`. Действий `extract`/`inline` в конфиге
  нет ([референс](../references/git-and-filesystem/iwe.md)). Существующий конфиг правится
  с сохранением пользовательских настроек и комментариев (`tomlkit`); бэкенд владеет только
  секциями `[schemas.<имя>]` своих таблиц ([SCH-001](09-schemas.md#sch-001)).
- <a id="iwe-005"></a>**IWE-005.** Поддерживаемая версия — `0.36.x`. Скрипт
  `scripts/install-iwe.sh` (`task iwe:install`) скачивает закреплённую версию с GitHub Releases
  в `.tools/`, сверяя sha256.
- <a id="iwe-006"></a>**IWE-006.** Тело документа, записанное iwe, нормализуется
  ([референс](../references/git-and-filesystem/iwe-programmatic.md#фронтматтер-и-тело)); это
  каноническая форма значения `MarkdownField`.
- <a id="iwe-007"></a>**IWE-007.** Проверка записи: после записи бэкенд перечитывает записанные
  документы через `iwe find` и сравнивает декодированные столбцы с записанными значениями
  (кроме `MarkdownField`, у которого каноническая форма — нормализованный текст). Текстовая
  секция, изменённая нормализацией, переписывается блоком `text`
  ([FMT-013](04-format.md#fmt-013)); иное расхождение — `DataError`, оператор откатывается.

## Ссылки

- Референсы: [`git-and-filesystem/iwe-programmatic.md`](../references/git-and-filesystem/iwe-programmatic.md),
  [`git-and-filesystem/iwe.md`](../references/git-and-filesystem/iwe.md).
- Тесты: [`../tests/05-iwe.md`](../tests/05-iwe.md).
