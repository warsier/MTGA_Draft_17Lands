import pytest
from unittest.mock import MagicMock
from src.log_scanner import ArenaScanner
from src.constants import LIMITED_TYPE_DRAFT_PREMIER_V2


@pytest.fixture
def scanner():
    s = ArenaScanner("mock.log", MagicMock(), retrieve_unknown=False)
    s.draft_type = LIMITED_TYPE_DRAFT_PREMIER_V2
    return s


def test_stale_pool_wipe_different_draft_id(scanner):
    """If Arena logs a completely new Transaction ID, wipe everything immediately."""
    scanner.current_draft_id = "draft_A"
    scanner.taken_cards = ["1", "2", "3"]
    scanner.current_pack = 1
    scanner.current_pick = 3

    # Provide new draft ID
    scanner._check_and_wipe_stale_pool(
        pack=1, pick=1, current_cards=["4", "5"], draft_id="draft_B"
    )

    assert len(scanner.taken_cards) == 0
    assert scanner.current_pack == 0
    assert scanner.current_draft_id == "draft_B"


def test_stale_pool_wipe_time_travel_backwards(scanner):
    """If we see an older pack/pick than our current state, and the cards don't match our history, it's a stale restart."""
    scanner.current_draft_id = ""  # No ID provided by log
    scanner.current_pack = 2
    scanner.current_pick = 5
    scanner.taken_cards = ["1"] * 20

    # Force the scanner into the time-travel logic block by providing a new draft ID
    # but mocking _load_state to simulate a successful load (so wipe starts False)
    scanner._load_state = MagicMock(return_value=True)

    # We suddenly see Pack 1 Pick 1, but we already have 20 cards. WIPE!
    scanner._check_and_wipe_stale_pool(
        pack=1, pick=1, current_cards=["99", "100"], draft_id="draft_B"
    )

    assert len(scanner.taken_cards) == 0
    assert scanner.current_pack == 0


def test_load_state_normalizes_legacy_string_draft_type(tmp_path):
    """States saved before v4.19 could persist an event-name string (e.g.
    "ContenderDraft") as draft_type, which matches no parser dispatch branch.
    Loading must coerce it to the int type code."""
    import json
    from src import constants

    state_file = tmp_path / "active_draft_state.json"
    state_file.write_text(
        json.dumps(
            {
                "draft_type": "ContenderDraft",
                "current_draft_id": "draft_A",
                "event_string": "ContenderDraft_MSH_20260707",
            }
        )
    )

    s = ArenaScanner("mock.log", MagicMock(), retrieve_unknown=False)
    s.state_file = str(state_file)
    assert s._load_state() is True
    assert s.draft_type == constants.LIMITED_TYPE_DRAFT_CONTENDER


def test_stale_pool_no_wipe_historical_replay(scanner):
    """If we time-travel backwards but the cards MATCH our history exactly, DO NOT WIPE. We are just re-parsing the log."""
    scanner.current_draft_id = ""
    scanner.current_pack = 2
    scanner.current_pick = 5
    scanner.taken_cards = ["1"] * 20

    # Build a matching history
    scanner.draft_history = [{"Pack": 1, "Pick": 2, "Cards": ["A", "B", "C"]}]

    # We see P1P2 again, and the cards match our history.
    scanner._check_and_wipe_stale_pool(
        pack=1, pick=2, current_cards=["B"], draft_id=None
    )

    # Pool should NOT be wiped
    assert len(scanner.taken_cards) == 20


def test_idless_new_pack_resets_old_pool_even_with_shared_card(scanner):
    scanner.current_draft_id = ""
    scanner.current_pack = scanner.previous_scanned_pack = 3
    scanner.current_pick = 10
    scanner.taken_cards = ["old"] * 35
    scanner.draft_history = [{"Pack": 1, "Pick": 1, "Cards": ["shared", "old"]}]
    assert scanner._process_pack_data(1, 1, ["shared", "new"])
    assert scanner.taken_cards == []
    assert (scanner.current_pack, scanner.current_pick) == (1, 1)


def test_idless_p1p1_replay_preserves_completed_pool(scanner):
    scanner.current_draft_id = ""
    scanner.current_pack = scanner.previous_scanned_pack = 3
    scanner.current_pick = 10
    scanner.taken_cards = ["old"] * 35
    scanner.draft_history = [{"Pack": 1, "Pick": 1, "Cards": ["a", "b"]}]
    assert not scanner._process_pack_data(1, 1, ["a", "b"])
    assert len(scanner.taken_cards) == 35


def test_idless_first_pick_not_erased_by_repeated_first_pack(scanner):
    scanner.current_draft_id = ""
    scanner.current_pack = scanner.previous_scanned_pack = 1
    scanner.current_pick = 1
    scanner.taken_cards = ["a"]
    scanner.draft_history = [{"Pack": 1, "Pick": 1, "Cards": ["a", "b"]}]
    scanner._process_pack_data(1, 1, ["a", "b"])
    assert scanner.taken_cards == ["a"]


def test_idless_full_scan_keeps_picks_processed_before_pack_history(scanner):
    scanner.clear_draft(False)
    assert scanner._process_pick_data(1, 1, ["a"])
    assert scanner._process_pick_data(1, 2, ["b"])
    scanner._process_pack_data(1, 1, ["a", "other"])
    scanner._process_pack_data(1, 2, ["b", "new"])
    assert scanner.taken_cards == ["a", "b"]
    assert (scanner.current_pack, scanner.current_pick) == (1, 2)


def _truncated_khm_reconnect_log():
    courses_payload = {
        "Courses": [
            {
                "CourseId": "0fcfbf3f-3f8b-4184-9834-48943dcf4c35",
                "InternalEventName": "Alchemy_Ladder",
                "CurrentModule": "CreateMatch",
                "ModulePayload": "",
                "CardPool": [],
            },
            {
                "CourseId": "98e74854-7210-4b5c-b7e9-477a872c2cb3",
                "InternalEventName": "PremierDraft_TRK_20261110",
                "CurrentModule": "CreateMatch",
                "ModulePayload": "",
                "CardPool": [106668, 106755],
            },
            {
                "CourseId": "2cd68d04-e83b-4af4-89dd-75a51548a634",
                "InternalEventName": "PremierDraft_KHM_20261201",
                "CurrentModule": "PlayerDraft",
                "ModulePayload": "",
                "CardPool": [],
            },
        ]
    }
    import json

    return "\n".join(
        [
            "[UnityCrossThreadLogger]12/3/2026 12:05:50 AM",
            json.dumps(courses_payload),
            r'[UnityCrossThreadLogger]==> EventPlayerDraftMakePick {"id":"462d77bc-18f2-4e36-88bc-8f503309f6e2","request":"{\"DraftId\":\"bf2b40c6-a4f4-4453-86f0-3a535a8bc384\",\"GrpIds\":[75108],\"Pack\":1,\"Pick\":11}"}',
            r'[UnityCrossThreadLogger]Draft.Notify {"draftId":"bf2b40c6-a4f4-4453-86f0-3a535a8bc384","SelfPick":12,"SelfPack":1,"PackCards":"75183,75179,75117,75126"}',
            "",
        ]
    )


def test_mtga_restart_log_truncation_preserves_active_draft_and_dataset(tmp_path):
    """When MTGA freezes, closes, and truncates Player.log on restart mid-draft,
    active state and loaded dataset must be preserved and subsequent picks/packs appended."""
    from tests.test_log_scanner_data import TEST_SETS

    log_file = tmp_path / "Player.log"
    state_file = tmp_path / "active_draft_state.json"

    # Initial log larger than post-restart truncated log
    initial_lines = [
        "[UnityCrossThreadLogger]12/3/2026 12:00:00 AM",
        r'[UnityCrossThreadLogger]==> EventJoin {"id":"e1","request":"{\"EventName\":\"PremierDraft_KHM_20261201\",\"EntryCurrencyType\":\"Gold\",\"EntryCurrencyPaid\":10000}"}',
        r'[UnityCrossThreadLogger]Draft.Notify {"draftId":"bf2b40c6-a4f4-4453-86f0-3a535a8bc384","SelfPick":1,"SelfPack":1,"PackCards":"75100,75101,75102"}',
        r'[UnityCrossThreadLogger]==> EventPlayerDraftMakePick {"id":"p1","request":"{\"DraftId\":\"bf2b40c6-a4f4-4453-86f0-3a535a8bc384\",\"GrpIds\":[75100],\"Pack\":1,\"Pick\":1}"}',
        "# " + ("padding " * 1000),
        "",
    ]
    log_file.write_text("\n".join(initial_lines), encoding="utf-8")

    s = ArenaScanner(
        str(log_file), TEST_SETS, retrieve_unknown=False, state_file=str(state_file)
    )
    assert s.draft_start_search() is True
    assert s.draft_data_search() is True
    assert s.taken_cards == ["75100"]

    # Simulate loaded dataset before MTGA restarts
    sentinel_dataset = {"meta": {"game_count": 1000}, "card_ratings": {}}
    s.set_data._dataset = sentinel_dataset

    # Truncate Player.log as MTGA does on restart
    log_file.write_text(_truncated_khm_reconnect_log(), encoding="utf-8")

    assert s.draft_start_search() is False
    assert s.draft_data_search() is True
    assert s.draft_sets == ["KHM"]
    assert s.draft_label == "PremierDraft"
    assert s.event_string == "PremierDraft_KHM_20261201"
    assert s.set_data._dataset is sentinel_dataset
    assert s.taken_cards == ["75100", "75108"]
    assert (s.current_pack, s.current_pick) == (1, 12)


def test_reload_or_restart_recovers_active_course_from_event_get_courses(tmp_path):
    """If the user clicks Reload or restarts the tool after MTGA restarted mid-draft,
    EventGetCoursesV2 must select the active PlayerDraft course (ignoring older CreateMatch drafts)."""
    from tests.test_log_scanner_data import TEST_SETS

    log_file = tmp_path / "Player.log"
    state_file = tmp_path / "active_draft_state.json"
    log_file.write_text(_truncated_khm_reconnect_log(), encoding="utf-8")

    s = ArenaScanner(
        str(log_file), TEST_SETS, retrieve_unknown=False, state_file=str(state_file)
    )
    s.clear_draft(True)

    assert s.draft_start_search() is True
    assert s.draft_data_search() is True
    assert s.draft_sets == ["KHM"]
    assert s.draft_label == "PremierDraft"
    assert s.event_string == "PremierDraft_KHM_20261201"
    assert (s.current_pack, s.current_pick) == (1, 12)
    assert s.taken_cards == ["75108"]


def test_pure_recovery_mode_sets_label_and_infers_set_from_card_metadata(tmp_path):
    """Without EventJoin, EventGetCoursesV2, or saved state, recovery mode must
    still populate draft_label and infer draft_sets from active card metadata."""
    from tests.test_log_scanner_data import TEST_SETS

    log_file = tmp_path / "Player.log"
    state_file = tmp_path / "active_draft_state.json"
    log_file.write_text(
        r'[UnityCrossThreadLogger]Draft.Notify {"draftId":"bf2b40c6-a4f4-4453-86f0-3a535a8bc384","SelfPick":12,"SelfPack":1,"PackCards":"75183,75179"}'
        + "\n",
        encoding="utf-8",
    )

    s = ArenaScanner(
        str(log_file), TEST_SETS, retrieve_unknown=False, state_file=str(state_file)
    )
    s.set_data._fallback_ratings["75183"] = {"name": "Undersea Invader", "set": "KHM"}

    assert s.draft_data_search() is True
    assert s.draft_label == "PremierDraft"
    assert s.draft_sets == ["KHM"]


def test_save_state_retries_on_permission_error_and_cleans_up_temp_file(tmp_path):
    """_save_state retries transient PermissionErrors and removes any leftover temp file on failure."""
    import glob
    import os
    from unittest.mock import patch

    state_file = tmp_path / "active_draft_state.json"
    s = ArenaScanner(
        "mock.log", MagicMock(), retrieve_unknown=False, state_file=str(state_file)
    )
    s.draft_sets = ["KHM"]

    # Case 1: Succeeds on 2nd attempt after transient PermissionError
    real_replace = os.replace
    attempts = {"n": 0}

    def flaky_replace(src, dst):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise PermissionError("locked")
        return real_replace(src, dst)

    with patch("src.log_scanner.os.replace", side_effect=flaky_replace), patch(
        "src.log_scanner.time.sleep"
    ):
        s._save_state()

    assert attempts["n"] == 2
    assert state_file.exists()
    assert [p for p in glob.glob(str(tmp_path / "tmp*"))] == []

    # Case 2: Persistent PermissionError cleans up temp file
    with patch(
        "src.log_scanner.os.replace", side_effect=PermissionError("still locked")
    ), patch("src.log_scanner.time.sleep"):
        s._save_state()

    assert [p for p in glob.glob(str(tmp_path / "tmp*"))] == []
