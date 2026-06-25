from job_search.geo import haversine_km, location_score


def test_haversine_freiburg_to_waldkirch_is_small():
    freiburg = (47.9990, 7.8421)
    waldkirch = (48.0967, 7.9658)
    km = haversine_km(freiburg, waldkirch)
    assert 10 < km < 20


def test_remote_listing_scores_full_when_remote_ok():
    score, explanation = location_score(
        location_text="Remote", remote_flag=True, home_location="Waldkirch, Germany",
        max_commute_minutes=45, remote_ok=True,
    )
    assert score == 1.0
    assert explanation == "remote"


def test_nearby_static_town_within_commute_scores_full():
    score, _ = location_score(
        location_text="Freiburg im Breisgau", remote_flag=False, home_location="Waldkirch, Germany",
        max_commute_minutes=45, remote_ok=True,
    )
    assert score == 1.0


def test_distant_static_town_scores_low():
    score, _ = location_score(
        location_text="Basel", remote_flag=False, home_location="Waldkirch, Germany",
        max_commute_minutes=20, remote_ok=True,
    )
    assert score < 0.5
