"""Aggregates, annotations and expressions (Django tests: aggregation, annotations,
expressions, expressions_case, db_functions)."""

from __future__ import annotations

import datetime
import decimal

import pytest
from django.db import DataError
from django.db.models import (
    Avg,
    Case,
    Count,
    DecimalField,
    ExpressionWrapper,
    F,
    FloatField,
    IntegerField,
    Max,
    Min,
    Q,
    StdDev,
    Sum,
    Value,
    Variance,
    When,
    aggregates,
)
from django.db.models.functions import (
    Abs,
    Cast,
    Coalesce,
    Concat,
    ExtractYear,
    Greatest,
    Left,
    Length,
    Lower,
    LPad,
    Mod,
    NullIf,
    Power,
    Replace,
    Round,
    StrIndex,
    Substr,
    Trim,
    TruncMonth,
    Upper,
)
from django.utils import timezone

from tests.testapp.models import Book, Publisher, Store, Writer

pytestmark = pytest.mark.django_db(databases=["markdown"])


@pytest.fixture
def library() -> dict[str, object]:
    """A subset of the fixture of Django's tests/aggregation/tests.py."""
    a1 = Writer.objects.create(name="Adrian Holovaty", age=34)
    a2 = Writer.objects.create(name="Jacob Kaplan-Moss", age=35)
    a3 = Writer.objects.create(name="Brad Dayley", age=45)
    a4 = Writer.objects.create(name="James Bennett", age=29)
    a1.friends.add(a2, a4)
    p1 = Publisher.objects.create(name="Apress", num_awards=3, duration=datetime.timedelta(days=1))
    p2 = Publisher.objects.create(name="Sams", num_awards=1, duration=datetime.timedelta(days=2))
    p3 = Publisher.objects.create(name="Prentice Hall", num_awards=7)
    Publisher.objects.create(name="Jonno's House of Books", num_awards=0)
    b1 = Book.objects.create(
        isbn="159059725",
        name="The Definitive Guide to Django",
        pages=447,
        rating=4.5,
        price=decimal.Decimal("30.00"),
        contact=a1,
        publisher=p1,
        pubdate=datetime.date(2007, 12, 6),
    )
    b2 = Book.objects.create(
        isbn="067232959",
        name="Sams Teach Yourself Django in 24 Hours",
        pages=528,
        rating=3.0,
        price=decimal.Decimal("23.09"),
        contact=a3,
        publisher=p2,
        pubdate=datetime.date(2008, 3, 3),
    )
    b3 = Book.objects.create(
        isbn="159059996",
        name="Practical Django Projects",
        pages=300,
        rating=4.0,
        price=decimal.Decimal("29.69"),
        contact=a4,
        publisher=p1,
        pubdate=datetime.date(2008, 6, 23),
    )
    b4 = Book.objects.create(
        isbn="013235613",
        name="Python Web Development with Django",
        pages=350,
        rating=4.0,
        price=decimal.Decimal("29.69"),
        contact=a2,
        publisher=p3,
        pubdate=datetime.date(2008, 11, 3),
    )
    b1.authors.add(a1, a2)
    b2.authors.add(a3)
    b3.authors.add(a4)
    b4.authors.add(a2, a3)
    s1 = Store.objects.create(
        name="Amazon.com",
        original_opening=timezone.make_aware(datetime.datetime(1994, 4, 23, 9, 17, 42)),
        friday_night_closing=datetime.time(23, 59, 59),
    )
    s2 = Store.objects.create(
        name="Books.com",
        original_opening=timezone.make_aware(datetime.datetime(2001, 3, 15, 11, 23, 37)),
        friday_night_closing=datetime.time(23, 59, 59),
    )
    s1.books.add(b1, b2, b3, b4)
    s2.books.add(b1, b3)
    return {"a1": a1, "p1": p1, "b1": b1}


def test_empty_aggregate() -> None:
    assert Writer.objects.aggregate() == {}
    assert Writer.objects.aggregate(n=Count("pk"), avg=Avg("age"), m=Max("age")) == {
        "n": 0,
        "avg": None,
        "m": None,
    }
    assert Writer.objects.aggregate(total=Sum("age", default=0)) == {"total": 0}


def test_single_aggregates(library: dict[str, object]) -> None:
    assert Writer.objects.aggregate(Avg("age")) == {"age__avg": pytest.approx(35.75)}
    assert Book.objects.aggregate(Sum("pages")) == {"pages__sum": 1625}
    assert Book.objects.aggregate(Max("price"), Min("price")) == {
        "price__max": decimal.Decimal("30.00"),
        "price__min": decimal.Decimal("23.09"),
    }
    assert Book.objects.aggregate(n=Count("rating", distinct=True)) == {"n": 3}
    # Over the book-author join: (34 + 35 + 45 + 29 + 35 + 45) / 6
    assert Book.objects.aggregate(avg=Avg("authors__age")) == {"avg": pytest.approx(223 / 6)}
    assert Store.objects.aggregate(latest=Max("original_opening"))["latest"] == timezone.make_aware(
        datetime.datetime(2001, 3, 15, 11, 23, 37)
    )


def test_statistical_aggregates(library: dict[str, object]) -> None:
    result = Writer.objects.aggregate(
        sd=StdDev("age"), var=Variance("age"), sds=StdDev("age", sample=True)
    )
    assert result["var"] == pytest.approx(33.6875)
    assert result["sd"] == pytest.approx(5.8040, rel=1e-4)
    assert result["sds"] == pytest.approx(6.7020, rel=1e-4)


def test_aggregate_with_filter(library: dict[str, object]) -> None:
    result = Book.objects.aggregate(
        cheap=Count("pk", filter=Q(price__lt=29)), rated=Sum("pages", filter=Q(rating__gte=4))
    )
    assert result == {"cheap": 1, "rated": 1097}


def test_annotate_counts(library: dict[str, object]) -> None:
    books = Book.objects.annotate(n=Count("authors")).order_by("pk")
    assert [b.n for b in books] == [2, 1, 1, 2]
    publishers = Publisher.objects.annotate(n=Count("books")).order_by("-n", "name")
    assert [(p.name, p.n) for p in publishers] == [
        ("Apress", 2),
        ("Prentice Hall", 1),
        ("Sams", 1),
        ("Jonno's House of Books", 0),
    ]
    assert list(
        Publisher.objects.annotate(n=Count("books")).filter(n=0).values_list("name", flat=True)
    ) == ["Jonno's House of Books"]


def test_annotate_aggregate_over_annotation(library: dict[str, object]) -> None:
    result = Book.objects.annotate(n=Count("authors")).aggregate(Max("n"), Avg("n"))
    assert result == {"n__max": 2, "n__avg": 1.5}


def test_group_by_values(library: dict[str, object]) -> None:
    rows = list(
        Book.objects.values("rating").annotate(n=Count("pk"), pages=Sum("pages")).order_by("rating")
    )
    assert rows == [
        {"rating": 3.0, "n": 1, "pages": 528},
        {"rating": 4.0, "n": 2, "pages": 650},
        {"rating": 4.5, "n": 1, "pages": 447},
    ]
    having = Book.objects.values("publisher__name").annotate(n=Count("pk")).filter(n__gt=1)
    assert list(having) == [{"publisher__name": "Apress", "n": 2}]


def test_annotate_expressions(library: dict[str, object]) -> None:
    book = Book.objects.annotate(
        per_page=ExpressionWrapper(F("price") / F("pages"), output_field=DecimalField()),
        double=F("pages") * 2,
        label=Concat("isbn", Value(":"), "name"),
    ).get(isbn="159059725")
    assert book.double == 894
    assert book.label == "159059725:The Definitive Guide to Django"
    assert round(float(book.per_page), 4) == pytest.approx(0.0671, abs=1e-4)


def test_case_when(library: dict[str, object]) -> None:
    rows = Book.objects.annotate(
        size=Case(
            When(pages__gte=500, then=Value("long")),
            When(pages__gte=350, then=Value("medium")),
            default=Value("short"),
        )
    ).order_by("pages")
    assert [b.size for b in rows] == ["short", "medium", "medium", "long"]
    updated = Book.objects.update(
        rating=Case(
            When(pages__gt=400, then=Value(5.0)), default=F("rating"), output_field=FloatField()
        )
    )
    assert updated == 4
    assert sorted(Book.objects.values_list("rating", flat=True)) == [4.0, 4.0, 5.0, 5.0]


def test_conditional_aggregation(library: dict[str, object]) -> None:
    result = Book.objects.aggregate(
        apress=Sum(
            Case(When(publisher__name="Apress", then=1), default=0, output_field=IntegerField())
        )
    )
    assert result == {"apress": 2}


def test_text_functions(library: dict[str, object]) -> None:
    writer = Writer.objects.annotate(
        lower=Lower("name"),
        upper=Upper("name"),
        length=Length("name"),
        left=Left("name", 4),
        sub=Substr("name", 2, 3),
        padded=LPad("age", 5, Value("0")),
        replaced=Replace("name", Value("Adrian"), Value("A.")),
        position=StrIndex("name", Value("Holo")),
        trimmed=Trim(Value("  x  ")),
    ).get(age=34)
    assert writer.lower == "adrian holovaty"
    assert writer.upper == "ADRIAN HOLOVATY"
    assert writer.length == 15
    assert writer.left == "Adri"
    assert writer.sub == "dri"
    assert writer.padded == "00034"
    assert writer.replaced == "A. Holovaty"
    assert writer.position == 8
    assert writer.trimmed == "x"


def test_math_and_null_functions(library: dict[str, object]) -> None:
    writer = Writer.objects.annotate(
        absolute=Abs(F("age") - 40),
        modulo=Mod("age", 5),
        power=Power("age", 2),
        rounded=Round(F("age") / 3.0, 2),
        greatest=Greatest("age", Value(40)),
        nullif=NullIf("age", Value(34)),
        coalesced=Coalesce(NullIf("age", Value(34)), Value(0)),
        as_text=Cast("age", output_field=DecimalField(max_digits=5, decimal_places=1)),
    ).get(age=34)
    assert writer.absolute == 6
    assert writer.modulo == 4
    assert writer.power == 1156
    assert writer.rounded == pytest.approx(11.33)
    assert writer.greatest == 40
    assert writer.nullif is None
    assert writer.coalesced == 0
    assert writer.as_text == decimal.Decimal("34.0")


def test_integer_division_and_division_by_zero(library: dict[str, object]) -> None:
    writer = Writer.objects.annotate(half=F("age") / 4).get(age=34)
    assert writer.half == 8
    with pytest.raises(DataError):
        list(Writer.objects.annotate(bad=F("age") / 0))


def test_date_functions(library: dict[str, object]) -> None:
    years = list(
        Book.objects.annotate(y=ExtractYear("pubdate")).values_list("y", flat=True).order_by("y")
    )
    assert years == [2007, 2008, 2008, 2008]
    months = Book.objects.annotate(m=TruncMonth("pubdate")).filter(m=datetime.date(2008, 3, 1))
    assert [b.isbn for b in months] == ["067232959"]
    stores = Store.objects.filter(original_opening__year__lt=2000)
    assert [s.name for s in stores] == ["Amazon.com"]
    later = Publisher.objects.filter(duration__gt=datetime.timedelta(days=1))
    assert [p.name for p in later] == ["Sams"]


def test_f_expression_updates(library: dict[str, object]) -> None:
    Book.objects.filter(publisher__name="Apress").update(pages=F("pages") + 1)
    assert sorted(Book.objects.values_list("pages", flat=True)) == [301, 350, 448, 528]
    Writer.objects.update(age=F("age") * 2 - 10)
    assert Writer.objects.get(name="James Bennett").age == 48


@pytest.mark.skipif(not hasattr(aggregates, "StringAgg"), reason="StringAgg is Django 6.0+")
def test_string_agg_and_any_value(library: dict[str, object]) -> None:
    result = Writer.objects.filter(age__lt=40).aggregate(
        names=aggregates.StringAgg("name", Value(", "), order_by="age"),
        some=aggregates.AnyValue("age"),
    )
    assert result["names"] == "James Bennett, Adrian Holovaty, Jacob Kaplan-Moss"
    assert result["some"] in {29, 34, 35}


@pytest.mark.skipif(not hasattr(aggregates, "BitAnd"), reason="Bit aggregates are Django 6.1+")
def test_bit_aggregates(library: dict[str, object]) -> None:
    # Ages 34, 35, 45 and 29.
    result = Writer.objects.aggregate(
        all=aggregates.BitAnd("age"), any=aggregates.BitOr("age"), odd=aggregates.BitXor("age")
    )
    assert result == {"all": 34 & 35 & 45 & 29, "any": 34 | 35 | 45 | 29, "odd": 34 ^ 35 ^ 45 ^ 29}
