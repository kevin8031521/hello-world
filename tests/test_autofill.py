from job_search.autofill import _best_match, map_profile_to_fields

PROFILE = {
    "name": "Jane Doe",
    "email": "jane.doe@example.com",
    "phone": "+49 151 00000000",
    "address": "Musterstraße 1, 79183 Waldkirch",
}


def test_map_profile_to_fields_covers_core_fields():
    guesses = map_profile_to_fields(PROFILE)
    values = {g.value for g in guesses}
    assert "Jane Doe" in values
    assert "Jane" in values   # first name
    assert "Doe" in values    # last name
    assert "jane.doe@example.com" in values


def test_best_match_matches_email_field_by_name():
    guesses = map_profile_to_fields(PROFILE)
    match = _best_match("your e-mail address", guesses)
    assert match is not None
    assert match.value == "jane.doe@example.com"


def test_best_match_matches_german_label():
    guesses = map_profile_to_fields(PROFILE)
    match = _best_match("vorname", guesses)
    assert match is not None
    assert match.value == "Jane"


def test_best_match_returns_none_for_unknown_field():
    guesses = map_profile_to_fields(PROFILE)
    assert _best_match("how did you hear about us", guesses) is None
