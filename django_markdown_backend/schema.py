"""Schema editor: migrations without DDL (docs/spec/10-migrations.md).

Table changes become changes of the iwe document schemas (docs/spec/09-schemas.md) and
rewrites of the table's documents. Everything happens inside the migration's transaction,
so a migration is one git commit (MIG-003).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from django.db import DataError, IntegrityError
from django.db.backends.base.schema import BaseDatabaseSchemaEditor
from django.db.models import Field, Model
from django.db.utils import NotSupportedError

from django_markdown_backend.schemas import model_schema
from django_markdown_backend.storage.codec import (
    TEXT,
    ModelCodec,
    Slot,
    decode_section,
    decode_value,
    encode_section,
    encode_value,
    slot_for,
)
from django_markdown_backend.storage.document import Body, parse_body
from django_markdown_backend.storage.iwe import key_filter, prefix_filter
from django_markdown_backend.storage.workspace import Workspace
from django_markdown_backend.storage.yaml_codec import render_document

if TYPE_CHECKING:
    from django_markdown_backend.base import DatabaseWrapper

Frontmatter = dict[str, Any]
# A change edits a document in place and returns the new value of the changed column.
Change = Callable[[Frontmatter, Body], Any]


def _auto_through(field: Field[Any, Any]) -> type[Model] | None:
    remote = getattr(field, "remote_field", None)
    through = getattr(remote, "through", None) if field.many_to_many else None
    if through is not None and through._meta.auto_created:
        return through  # type: ignore[no-any-return]
    return None


class DatabaseSchemaEditor(BaseDatabaseSchemaEditor):
    connection: DatabaseWrapper

    # ------------------------------------------------------------------ plumbing
    def execute(self, sql: Any, params: Any = ()) -> None:
        raise NotSupportedError(
            "SQL statements (RunSQL) are not supported by the markdown backend."
        )

    def quote_value(self, value: Any) -> str:
        return repr(value)

    def _describe(self, text: str) -> bool:
        """Record an operation; with ``collect_sql`` (sqlmigrate) only describe it."""
        if self.collect_sql:
            self.collected_sql.append(f"-- {text}")
            return False
        self.connection.session.record(f"schema: {text}")
        return True

    @property
    def _workspace(self) -> Workspace:
        return Workspace(self.connection.session.repository.path)

    def _write_schema(self, model: type[Model], table: str | None = None, **kwargs: Any) -> None:
        schema = model_schema(model, self.connection, **kwargs)
        self._workspace.write_schema(table or model._meta.db_table, schema)

    def _slot(self, field: Field[Any, Any]) -> Slot:
        return slot_for(field, self.connection.alias)

    def _order(self, model: type[Model]) -> list[str]:
        return ModelCodec(model, self.connection.alias).section_order

    def _rewrite(self, table: str, change: Change) -> dict[str, Any]:
        """Apply ``change`` to every document of ``table``.

        Return the new column value of every rewritten document, by key.
        """
        iwe = self.connection.session.iwe
        prefix = f"{table}/"
        rewritten: dict[str, Any] = {}
        for document in iwe.find(prefix_filter(prefix), with_body=True):
            if "/" in document.key[len(prefix) :]:
                continue
            old_body = (document.body or "").rstrip("\n")
            frontmatter = dict(document.frontmatter)
            body = parse_body(old_body)
            value = change(frontmatter, body)
            new_body = body.render()
            if frontmatter == document.frontmatter and new_body == old_body:
                continue
            iwe.update(document.key, render_document(frontmatter, new_body))
            rewritten[document.key] = value
        return rewritten

    def _store(
        self,
        frontmatter: Frontmatter,
        body: Body,
        slot: Slot,
        value: Any,
        order: list[str],
        fence: bool = False,
    ) -> None:
        if slot.in_body:
            body.put(slot.name, encode_section(slot, value, fence_text=fence), order)
        else:
            frontmatter[slot.column] = encode_value(slot.field, value)

    def _check_text(self, slot: Slot, values: dict[str, Any], order: list[str]) -> None:
        """Re-write text sections that iwe normalized as ``text`` blocks (FMT-013)."""
        if slot.kind != TEXT or not values:
            return
        iwe = self.connection.session.iwe
        for document in iwe.find(key_filter(list(values)), with_body=True):
            body = parse_body(document.body)
            wanted = values.get(document.key)
            if decode_section(slot, body.get(slot.name)) == wanted:
                continue
            body.put(slot.name, encode_section(slot, wanted, fence_text=True), order)
            iwe.update(document.key, render_document(dict(document.frontmatter), body.render()))

    def _default_for(self, field: Field[Any, Any]) -> Any:
        if field.has_db_default():
            from django_markdown_backend.engine.constant import evaluate_constant

            return evaluate_constant(field.db_default, field, self.connection)
        return self.effective_default(field)

    # ------------------------------------------------------------------ models
    def create_model(self, model: type[Model]) -> None:
        if self._describe(f"create table {model._meta.db_table}"):
            self._workspace.ensure_config()
            self._write_schema(model)
        for field in model._meta.local_many_to_many:
            through = _auto_through(field)
            if through is not None:
                self.create_model(through)

    def delete_model(self, model: type[Model]) -> None:
        table = model._meta.db_table
        if self._describe(f"delete table {table}"):
            self.connection.tables().delete_tables([table])
            self._workspace.remove_schema(table)
        for field in model._meta.local_many_to_many:
            through = _auto_through(field)
            if through is not None:
                self.delete_model(through)

    def alter_db_table(self, model: type[Model], old_db_table: str, new_db_table: str) -> None:
        if old_db_table == new_db_table:
            return
        if not self._describe(f"rename table {old_db_table} to {new_db_table}"):
            return
        iwe = self.connection.session.iwe
        old_prefix = f"{old_db_table}/"
        keys = [k for k in iwe.keys(prefix_filter(old_prefix)) if "/" not in k[len(old_prefix) :]]
        self._workspace.remove_schema(old_db_table)
        self._write_schema(model, table=new_db_table)
        for key in keys:
            iwe.rename(key, f"{new_db_table}/{key[len(old_prefix) :]}")

    # ------------------------------------------------------------------ fields
    def add_field(self, model: type[Model], field: Field[Any, Any]) -> None:
        through = _auto_through(field)
        if through is not None:
            self.create_model(through)
            return
        if field.column is None or field.generated:
            return
        table = model._meta.db_table
        if not self._describe(f"add column {table}.{field.column}"):
            return
        new_model = field.model or model
        self._write_schema(new_model)
        default = self._default_for(field)
        slot = self._slot(field)
        order = self._order(new_model)

        def change(frontmatter: Frontmatter, body: Body) -> Any:
            if slot.in_body:
                if body.get(slot.name) is None:
                    self._store(frontmatter, body, slot, default, order)
            else:
                frontmatter.setdefault(slot.column, encode_value(field, default))
            return default

        self._check_text(slot, self._rewrite(table, change), order)

    def remove_field(self, model: type[Model], field: Field[Any, Any]) -> None:
        through = _auto_through(field)
        if through is not None:
            self.delete_model(through)
            return
        if field.column is None or field.generated:
            return
        table = model._meta.db_table
        if not self._describe(f"remove column {table}.{field.column}"):
            return
        self._write_schema(model, exclude=(field,))
        slot = self._slot(field)

        def change(frontmatter: Frontmatter, body: Body) -> Any:
            if slot.in_body:
                body.remove(slot.name)
            else:
                frontmatter.pop(slot.column, None)
            return None

        self._rewrite(table, change)

    def _field_should_be_altered(self, old_field: Any, new_field: Any, ignore: Any = None) -> bool:
        # Sections are named after the field, so a rename matters even with a fixed column.
        if old_field.name != new_field.name and (
            self._slot(old_field).in_body or self._slot(new_field).in_body
        ):
            return True
        return bool(super()._field_should_be_altered(old_field, new_field, ignore))  # type: ignore[misc]

    def _alter_field(
        self,
        model: type[Model],
        old_field: Field[Any, Any],
        new_field: Field[Any, Any],
        old_type: Any,
        new_type: Any,
        old_db_params: Any,
        new_db_params: Any,
        strict: bool = False,
    ) -> None:
        table = model._meta.db_table
        if not self._describe(f"alter column {table}.{old_field.column}"):
            return
        new_model = new_field.model or model
        self._write_schema(new_model)
        if old_field.primary_key or new_field.primary_key:
            return  # the primary key lives in the file name (FMT-003)
        old_slot, new_slot = self._slot(old_field), self._slot(new_field)
        order = self._order(new_model)
        fill = None
        if old_field.null and not new_field.null:
            fill = self._default_for(new_field)
        same_type = type(old_field) is type(new_field) and old_slot.kind == new_slot.kind

        def convert(value: Any) -> Any:
            if value is None and fill is not None:
                value = fill
            elif value is not None and not same_type:
                try:
                    value = new_field.get_db_prep_save(
                        new_field.to_python(value), connection=self.connection
                    )
                except Exception as exc:
                    raise DataError(
                        f"{table}.{new_field.column}: cannot convert {value!r}: {exc}"
                    ) from exc
            if value is None and not new_field.null:
                raise IntegrityError(f"NOT NULL constraint failed: {table}.{new_field.column}")
            return value

        def change(frontmatter: Frontmatter, body: Body) -> Any:
            if old_slot.in_body:
                value = decode_section(old_slot, body.get(old_slot.name))
                body.remove(old_slot.name)
            else:
                value = decode_value(old_field, frontmatter.pop(old_slot.column, None))
            value = convert(value)
            self._store(frontmatter, body, new_slot, value, order)
            return value

        self._check_text(new_slot, self._rewrite(table, change), order)

    # ------------------------------------------------------------------ indexes etc.
    # Indexes have no meaning for files; constraints are enforced on write (WRT-004).
    def add_index(self, model: type[Model], index: Any) -> None:
        pass

    def remove_index(self, model: type[Model], index: Any) -> None:
        pass

    def rename_index(self, model: type[Model], old_index: Any, new_index: Any) -> None:
        pass

    def add_constraint(self, model: type[Model], constraint: Any) -> None:
        pass

    def remove_constraint(self, model: type[Model], constraint: Any) -> None:
        pass

    def alter_unique_together(self, model: type[Model], old: Any, new: Any) -> None:
        pass

    def alter_index_together(self, model: type[Model], old: Any, new: Any) -> None:
        pass

    def alter_db_table_comment(self, model: type[Model], old: Any, new: Any) -> None:
        pass

    def alter_db_tablespace(self, model: type[Model], old: Any, new: Any) -> None:
        pass
