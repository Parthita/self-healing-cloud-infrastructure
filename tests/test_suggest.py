import pytest

from selfheal import suggest
from selfheal.suggest import CodeFix, checked

CODE = 'PRICING: dict = {}\n\ndef work(value):\n    return value * PRICING["INR"]\n'


def fix(original, replacement):
    return CodeFix(problem="p", explanation="e", original=original, replacement=replacement)


def test_matching_edit_becomes_a_diff():
    result = checked(CODE, fix("PRICING: dict = {}", 'PRICING: dict = {"INR": 1.0}'))
    assert '+PRICING: dict = {"INR": 1.0}' in result["diff"]


@pytest.mark.parametrize(
    ("original", "replacement"),
    [("not in the file", "x = 1"), ("PRICING: dict = {}", "def ("), ("", "x = 1")],
)
def test_invented_or_broken_edits_are_not_shown(original, replacement):
    assert checked(CODE, fix(original, replacement))["diff"] is None


def test_credential_lines_are_withheld_from_the_provider():
    assert "abc123" not in suggest.SECRET.sub("# [line withheld]", 'API_KEY = "abc123"\n')


@pytest.mark.parametrize("image", ["selfheal-demo:0.1", "selfheal-demo:../../etc"])
def test_only_uploaded_releases_have_readable_source(image):
    assert suggest.source_of(image) is None
