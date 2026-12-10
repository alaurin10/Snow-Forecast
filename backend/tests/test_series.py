from snowwatch.analysis.series import one_point

POINT = {"timezone": "UTC", "hourly": {"time": ["2026-12-01T00:00"], "snowfall": [1.5]}}


def test_one_point_reads_a_dict_or_the_first_point_of_a_list() -> None:
    for resp in (POINT, [POINT], [POINT, {"timezone": "UTC"}]):
        got = one_point(resp)
        assert got is not None and list(got.hourly["snowfall"].values()) == [1.5]


def test_one_point_is_none_for_anything_else() -> None:
    for resp in ([], None, "error", [None], [["nested"]]):
        assert one_point(resp) is None
