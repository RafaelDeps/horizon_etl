from src.core.logic.lattes_generators import LattesListGenerator


def test_lattes_list_generator(tmp_path):
    list_path = tmp_path / "test.list"
    researchers = [
        {"name": "Alice", "lattes_id": "123"},
        {"name": "Bob", "lattes_id": "456"},
    ]

    gen = LattesListGenerator()
    gen.generate_from_db(str(list_path), researchers)

    assert list_path.exists()
    content = list_path.read_text()
    assert "123,Alice" in content
    assert "456,Bob" in content
