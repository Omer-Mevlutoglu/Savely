"""The form in which a user's wording and their saved values are compared (SAV-49).

Two area spellings are the same value when they differ only in case (full
Unicode case folding), white space or Unicode composition, in any script.
Dotted and dotless i (Turkish and Azerbaijani) are case variants of one
letter. Marks that change a letter, such as ö or a Devanagari vowel sign,
still count; the decision model handles spellings that differ in more than
case.
"""

import pytest

from app.agent.search.normalization import spelling_form


@pytest.mark.parametrize(
    ("first", "second"),
    [
        pytest.param("Kadıköy", "kadıköy", id="turkish-lower-case"),
        pytest.param("Kadıköy", "KADIKÖY", id="turkish-dotless-i-upper-case"),
        pytest.param("İstanbul", "istanbul", id="turkish-dotted-capital-i"),
        pytest.param("İstanbul", "Istanbul", id="dotted-and-dotless-capital-i"),
        pytest.param("BEŞİKTAŞ", "Beşiktaş", id="turkish-upper-case"),
        pytest.param("ıstanbul", "Istanbul", id="dotless-small-i"),
        pytest.param("Straße", "STRASSE", id="german-sharp-s"),
        pytest.param("Straße", "STRA\u1e9eE", id="german-capital-sharp-s"),
        pytest.param("STRA\u1e9eE", "strasse", id="capital-sharp-s-folds-to-ss"),
        pytest.param("ΡΌΔΟΣ", "Ρόδος", id="greek-final-sigma"),
        pytest.param("Kadıköy", "Kadıköy", id="decomposed-and-composed"),
        pytest.param("  Moda\u00a0 ", "moda", id="white-space"),
        pytest.param("\uff34\uff2f\uff2b\uff39\uff2f", "Tokyo", id="full-width-latin"),
        pytest.param("ｼﾌﾞﾔ", "シブヤ", id="half-width-katakana"),
    ],
)
def test_case_variants_have_the_same_form(first: str, second: str) -> None:
    assert spelling_form(first) == spelling_form(second)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        pytest.param("Kadıköy", "Kadikoy", id="letters-with-marks"),
        pytest.param("Kadıköy", "Karaköy", id="different-letters"),
        pytest.param("कुल", "कल", id="devanagari-vowel-sign"),
        pytest.param("Moda Kadıköy", "Moda, Kadıköy", id="punctuation"),
    ],
)
def test_different_spellings_keep_different_forms(first: str, second: str) -> None:
    assert spelling_form(first) != spelling_form(second)
