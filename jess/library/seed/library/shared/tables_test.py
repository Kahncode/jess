import pytest

from library.shared.tables import read_table, write_table


@pytest.mark.parametrize("separator", [",", ";", "\t", "|"])
def test_reads_rows_by_their_column_whatever_separates_them(separator: str) -> None:
    lines = [["\ufeffName", " Total "], ["Ada", "3"], ["", ""], ["Bo"]]
    text = "\r\n".join(separator.join(line) for line in lines)
    assert read_table(text) == [{"Name": "Ada", "Total": "3"}, {"Name": "Bo", "Total": ""}]


def test_keeps_a_separator_and_a_line_break_inside_quotes() -> None:
    assert read_table('Name;Note\n"Ada; Bo";"one\ntwo"\n') == [{"Name": "Ada; Bo", "Note": "one\ntwo"}]


def test_an_empty_text_has_no_rows() -> None:
    assert read_table(" \n") == []


@pytest.mark.parametrize("text", ["a,a\n1,2", "a,b\n1,2,3"])
def test_refuses_a_table_whose_cells_have_no_column_of_their_own(text: str) -> None:
    with pytest.raises(ValueError, match="column"):
        read_table(text)


def test_reads_back_what_it_writes() -> None:
    text = write_table([{"a": 1, "b": "x, y"}, {"a": 2, "c": ""}])
    assert read_table(text) == [{"a": "1", "b": "x, y", "c": ""}, {"a": "2", "b": "", "c": ""}]
