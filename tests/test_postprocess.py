from ocr.postprocess import OutputOptions, format_text


def test_preserves_line_breaks_by_default():
    assert format_text("one\ntwo\n\nthree\n", OutputOptions()) == "one\ntwo\n\nthree"


def test_strips_trailing_spaces_and_form_feed():
    assert format_text("a   \nb\t\n\f", OutputOptions()) == "a\nb"


def test_join_lines_into_paragraphs():
    text = "This is a wrapped\nparagraph of text.\n\nSecond one\nhere."
    out = format_text(text, OutputOptions(join_lines=True))
    assert out == "This is a wrapped paragraph of text.\n\nSecond one here."


def test_join_lines_repairs_hyphenation():
    assert format_text("an inter-\nnational deal", OutputOptions(join_lines=True)) == "an international deal"
    assert format_text("well-\nKnown name", OutputOptions(join_lines=True)) == "well- Known name"


def test_collapse_blank_lines():
    assert format_text("a\n\n\n\n\nb", OutputOptions(collapse_blank_lines=True)) == "a\n\nb"


def test_windows_newlines_normalised():
    assert format_text("a\r\nb\rc", OutputOptions()) == "a\nb\nc"
