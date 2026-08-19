from corpusdelta.services.extraction import ExtractedSection, append_pages, provenance_payload


class Provenance:
    def __init__(self, page_no: int) -> None:
        self.page_no = page_no

    def model_dump(self, *, mode: str) -> dict[str, int]:
        assert mode == "json"
        return {"page_no": self.page_no}


class Item:
    prov = [Provenance(3), Provenance(1), Provenance(3)]


def test_provenance_preserves_payload_and_page_range() -> None:
    payload, start, end = provenance_payload(Item())
    assert payload == [{"page_no": 3}, {"page_no": 1}, {"page_no": 3}]
    assert (start, end) == (1, 3)


def test_append_pages_expands_section_range() -> None:
    section = ExtractedSection(id=__import__("uuid").uuid4(), ordinal=0, title="Root", level=0)
    append_pages(section, Item())
    assert section.page_start == 1
    assert section.page_end == 3
