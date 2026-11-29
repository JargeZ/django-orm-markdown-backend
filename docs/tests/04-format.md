# 04. Формат хранения

Покрываемые требования: FMT-001 … FMT-016.

```gherkin
Сценарий: Строка — файл с именем первичного ключа
  Покрывает: FMT-001, FMT-002, FMT-003
  Когда создаются Author и Tag(slug="news")
  Тогда появляются testapp_author/1.md и testapp_tag/news.md, а pk нет во фронтматтере
  Тест: tests/backend/test_format.py::test_row_is_a_file_named_after_the_primary_key

Сценарий: Скалярные столбцы во фронтматтере
  Покрывает: FMT-004, FMT-005
  Тогда bool, int, float, Decimal-строка, дата, datetime в UTC с +00:00 лежат во фронтматтере
  Тест: tests/backend/test_format.py::test_frontmatter_columns_and_types
  Тест: tests/backend/test_format.py::test_time_duration_uuid_encoding

Сценарий: Неоднозначные для YAML строки
  Покрывает: FMT-006
  Дано строки "yes", "null", "1e3", "0o17", "2026-01-01", "12:30", "- x", "a: b", ...
  Тогда они читаются обратно строками и PyYAML, и iwe
  Тест: tests/backend/test_format.py::test_yaml_ambiguous_strings_round_trip
  Тест: tests/backend/test_format.py::test_multiline_and_unicode_strings

Сценарий: Секции тела для всех видов полей
  Покрывает: FMT-011, FMT-013, FMT-014, FMT-015, FMT-016
  Когда создаётся Record с текстом, Markdown, JSON, YAML, binary и двумя связями
  Тогда тело — секции "# Field <имя>": текст абзацем, блоки json/yaml/base64, вики-ссылки [[таблица/pk]]
  И NULL — отсутствие секции
  Тест: tests/backend/test_format.py::test_body_sections_for_every_kind

Сценарий: TextField хранится без потерь
  Покрывает: FMT-013
  Дано значения с разметкой, пробелами по краям, тройными обратными кавычками, пустое
  Тогда они читаются байт в байт; простой текст лежит абзацами, остальное — в блоке text
  Тест: tests/backend/test_format.py::test_text_field_is_stored_losslessly
  Тест: tests/backend/test_document.py::test_plain_text_detection

Сценарий: MarkdownField в канонической форме iwe
  Покрывает: FMT-007, IWE-006
  Тест: tests/backend/test_format.py::test_markdown_field_is_normalized_by_iwe
  Тест: tests/backend/test_format.py::test_markdown_heading_levels_are_canonical

Сценарий: Заголовки Markdown хранятся на уровень ниже
  Покрывает: FMT-007, FMT-012
  Дано значение с "# Title", "## Sub" и "# ..." внутри блока кода
  Тогда в файле "## Title", "### Sub", блок кода не тронут, а прочитанное значение совпадает
  И "# Field summary" внутри значения остаётся содержимым
  Тест: tests/backend/test_format.py::test_markdown_headings_are_stored_one_level_down
  Тест: tests/backend/test_format.py::test_field_heading_text_inside_markdown_is_content

Сценарий: Разбор секций
  Покрывает: FMT-011, FMT-012
  Тест: tests/backend/test_document.py::test_parse_sections_and_preamble
  Тест: tests/backend/test_document.py::test_heading_inside_code_block_is_content
  Тест: tests/backend/test_document.py::test_repeated_section_is_an_error
  Тест: tests/backend/test_document.py::test_render_and_put_keep_order
  Тест: tests/backend/test_document.py::test_code_blocks

Сценарий: Связь с моделью другой базы — голый id
  Покрывает: FMT-004, FMT-016
  Тест: tests/backend/test_format.py::test_relation_to_another_database_is_a_plain_id
  Тест: tests/backend/test_format.py::test_m2m_through_rows_link_both_sides

Сценарий: Правки человека переживают обновление
  Покрывает: FMT-008, FMT-012
  Дано в файл добавлены ключ aliases, преамбула и секция "# Field legacy"
  Когда запись обновляется через ORM
  Тогда всё добавленное на месте, порядок ключей сохранён
  Тест: tests/backend/test_format.py::test_foreign_frontmatter_keys_preamble_and_sections_survive_updates

Сценарий: Формы связей, написанные человеком
  Покрывает: FMT-016
  Дано секция связи "[[k|текст]]", "[текст](../таблица/pk.md)", голый ключ, голый pk
  Тогда все читаются как один и тот же pk; ссылка на другую таблицу — DataError
  Тест: tests/backend/test_format.py::test_human_written_relation_forms
  Тест: tests/backend/test_format.py::test_link_to_another_table_is_a_data_error

Сценарий: Неполные и неверные документы
  Покрывает: FMT-003, FMT-009, FMT-010, FMT-001
  Тогда отсутствующий столбец — NULL; "amount: many" и файл "007.md" — DataError; подкаталоги не строки
  Тест: tests/backend/test_format.py::test_missing_column_reads_as_null_and_bad_values_fail
  Тест: tests/backend/test_format.py::test_non_canonical_file_name_is_a_data_error
  Тест: tests/backend/test_format.py::test_documents_in_subdirectories_are_not_rows

Сценарий: Допустимые и недопустимые первичные ключи
  Покрывает: FMT-002
  Тест: tests/backend/test_format.py::test_invalid_primary_keys_are_rejected
  Тест: tests/backend/test_format.py::test_unicode_primary_key
  Тест: tests/backend/test_format.py::test_uuid_primary_key_file_name
```
