# 05. Интеграция с iwe

Покрываемые требования: IWE-001 … IWE-007, ARCH-003.

```gherkin
Сценарий: Команды iwe для операций хранения
  Покрывает: IWE-001, ARCH-003
  Тест: tests/backend/test_iwe.py::test_create_find_update_delete

Сценарий: Ошибки iwe отображаются в исключения Django
  Покрывает: IWE-003
  Тогда повторный create — IntegrityError, update несуществующего — DatabaseError
  Тест: tests/backend/test_iwe.py::test_errors_are_mapped
  Тест: tests/backend/test_iwe.py::test_schema_violations_are_data_errors

Сценарий: iwe не находит чужой проект выше по дереву
  Покрывает: IWE-002
  Тест: tests/backend/test_iwe.py::test_iwe_runs_in_the_workspace_even_inside_another_project

Сценарий: Конфиг .iwe/config.toml
  Покрывает: IWE-004
  Тогда конфиг по умолчанию создаётся; комментарии и настройки пользователя переживают перезапись привязок
  Тест: tests/backend/test_iwe.py::test_default_config_is_created_and_user_settings_kept
  Тест: tests/backend/test_iwe.py::test_default_config_contents

Сценарий: Проверка записи перечитыванием
  Покрывает: IWE-007
  Тест: tests/backend/test_iwe.py::test_written_values_are_read_back
  Тест: tests/backend/test_format.py::test_text_field_is_stored_losslessly
```
