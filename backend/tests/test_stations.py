from uuid import uuid4

from podium.db.postgres import EventJudgeLink
from podium.stations import route_order, route_units, spread_starts, widest_gap_start


def test_route_loops_round_from_the_start():
    assert route_order([1, 2, 3, 4, 5], 4) == [4, 5, 1, 2, 3]
    assert route_order([1, 2, 3, 4, 5], 2, reverse=True) == [2, 1, 5, 4, 3]


def test_route_without_a_start_begins_at_the_end_it_walks_from():
    assert route_order([3, 1, 2], None) == [1, 2, 3]
    assert route_order([3, 1, 2], None, reverse=True) == [3, 2, 1]


def test_route_survives_its_start_disappearing():
    assert route_order([1, 2, 4, 5], 3) == [4, 5, 1, 2]
    assert route_order([1, 2, 4, 5], 3, reverse=True) == [2, 1, 5, 4]
    assert route_order([1, 2], 9) == [1, 2]


def test_every_route_visits_every_station_once():
    stations = [1, 2, 5, 9, 12]
    for start in range(14):
        for reverse in (False, True):
            assert sorted(route_order(stations, start, reverse)) == stations


def test_starts_are_spread_evenly():
    assert spread_starts(range(1, 21), 4) == [1, 6, 11, 16]
    # More judges than tables: share rather than run out
    assert spread_starts([1, 2], 4) == [1, 1, 2, 2]
    assert spread_starts([], 3) == []
    assert spread_starts([1, 2], 0) == []


def test_late_judge_starts_furthest_from_everyone():
    assert widest_gap_start(range(1, 11), [1]) == 6
    assert widest_gap_start(range(1, 11), [1, 6]) in {3, 4, 8, 9}
    assert widest_gap_start([4, 5], []) == 4
    assert widest_gap_start([], [1]) is None


def test_group_counts_as_one_unit():
    event = uuid4()
    links = [
        EventJudgeLink(event_id=event, user_id=uuid4(), route_group=g)
        for g in ("A", None, "A", None, "B")
    ]
    assert [len(unit) for unit in route_units(links)] == [2, 1, 1, 1]
