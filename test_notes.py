import pytest

from notes import load_notes, save_notes


def test_no_notes_yet(tmp_path):
    assert load_notes(tmp_path / "notes.json") == ("", None)


def test_notes_are_saved_and_read_back(tmp_path):
    path = tmp_path / "private" / "notes.json"
    text = "Idées :\n- demander un échantillon\n- bandes en TPE ?"
    saved_at = save_notes(text, path)
    assert load_notes(path) == (text, saved_at)
    assert list(path.parent.iterdir()) == [path]  # no draft left behind


def test_saving_replaces_the_previous_text(tmp_path):
    path = tmp_path / "notes.json"
    save_notes("first", path)
    save_notes("second", path)
    assert load_notes(path)[0] == "second"


@pytest.mark.parametrize("content", ["not json", "[1, 2]", '{"other": 1}'])
def test_damaged_file_is_reported_not_overwritten(tmp_path, content):
    path = tmp_path / "notes.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError):
        load_notes(path)
