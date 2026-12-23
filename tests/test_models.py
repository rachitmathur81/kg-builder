from dataclasses import FrozenInstanceError

import pytest

from kg_builder.models import Entity, Evidence, Location, Relationship, Segment

PAGE_3 = Location(source="report.pdf", unit="page", number=3)
ADA = Entity(name="Ada Lovelace", type="Person")
CHARLES = Entity(name="Charles Babbage", type="Person")
QUOTE = Evidence(quote="Ada worked with Charles.", location=PAGE_3)


def test_location_reads_clearly():
    assert str(PAGE_3) == "report.pdf, page 3"


def test_location_needs_a_source():
    with pytest.raises(ValueError, match="source"):
        Location(source="", unit="page", number=1)


def test_location_numbers_start_at_one():
    with pytest.raises(ValueError, match="number"):
        Location(source="report.pdf", unit="page", number=0)


def test_relationship_keeps_its_evidence():
    relationship = Relationship(ADA, "WORKED_WITH", CHARLES, evidence=(QUOTE,))

    assert relationship.evidence[0].quote == "Ada worked with Charles."
    assert relationship.evidence[0].location == PAGE_3


def test_relationship_without_evidence_is_rejected():
    with pytest.raises(ValueError, match="evidence"):
        Relationship(ADA, "WORKED_WITH", CHARLES, evidence=())


@pytest.mark.parametrize("blank", ["", "   ", "\n"])
def test_blank_text_is_rejected(blank):
    with pytest.raises(ValueError, match="quote"):
        Evidence(quote=blank, location=PAGE_3)
    with pytest.raises(ValueError, match="text"):
        Segment(text=blank, location=PAGE_3)
    with pytest.raises(ValueError, match="name"):
        Entity(name=blank, type="Person")


def test_models_cannot_be_changed():
    with pytest.raises(FrozenInstanceError):
        ADA.name = "Someone else"
