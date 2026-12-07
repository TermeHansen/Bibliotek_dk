"""Render the shipped cards with synthetic HA state functions, not patron data."""

from pathlib import Path
from types import SimpleNamespace

from jinja2 import StrictUndefined
from jinja2.nativetypes import NativeEnvironment
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def cards():
    dashboard = yaml.safe_load((ROOT / "dashboard.yaml").read_text())
    return {
        card["card"]["title"]: card
        for card in dashboard["views"][0]["cards"]
        if card["type"] == "custom:auto-entities"
    }


def sensor(kind, items, *, state="1", entry="account-a"):
    return SimpleNamespace(
        entity_id=f"sensor.{kind}_{entry}",
        state=state,
        entry=entry,
        attributes={kind: items, "user": entry},
    )


def render(template, sensors):
    env = NativeEnvironment(undefined=StrictUndefined)
    by_id = {item.entity_id: item for item in sensors}
    env.globals.update(
        integration_entities=lambda domain: list(by_id),
        expand=lambda ids: [by_id[key] for key in ids],
        has_value=lambda key: by_id[key].state not in ("unknown", "unavailable"),
        config_entry_id=lambda key: by_id[key].entry,
        as_datetime=lambda value, default=None: value if value else default,
        time_since=lambda value: "2 days",
        time_until=lambda value: "3 days",
    )
    return env.from_string(template).render()


def loan():
    return {
        "title": "Synthetic title",
        "type": "bog",
        "creators": None,
        "expire_date": None,
        "renewable": False,
        "renew_id": None,
        "cover": None,
    }


@pytest.mark.parametrize("source", ["dashboard", "standalone"])
@pytest.mark.parametrize("overdue", [False, True])
def test_bulk_button_uses_current_or_overdue_loans_not_cached_renewability(
    source, overdue
):
    card = (
        cards()["Bibliotekslån"]
        if source == "dashboard"
        else yaml.safe_load((ROOT / "loans_card_renewal.yaml").read_text())
    )
    states = [
        sensor("loans", [] if overdue else [loan()]),
        sensor("loans_overdue", [loan()] if overdue else []),
    ]
    result = render(card["filter"]["template"], states)
    buttons = [row for row in result if row["type"] == "button"]
    assert len(buttons) == 1
    action = buttons[0]["tap_action"]
    assert action["perform_action"] == "bibliotek_dk.renew_all_loans"
    assert action["data"] == {"config_entry_id": "account-a"}
    assert action["confirmation"]["text"]


def test_empty_account_and_unrelated_overdue_account_do_not_create_bulk_control():
    template = cards()["Bibliotekslån"]["filter"]["template"]
    assert render(template, [sensor("loans", []), sensor("loans_overdue", [])]) == []
    assert (
        render(
            template,
            [sensor("loans", []), sensor("loans_overdue", [loan()], entry="account-b")],
        )
        == []
    )
    assert (
        render(
            template,
            [
                sensor("loans", []),
                sensor("loans_overdue", [loan()], state="unavailable"),
            ],
        )
        == []
    )


@pytest.mark.parametrize(
    "title,kind,datefield",
    [
        ("Bibliotekslån overskredet", "loans_overdue", "expire_date"),
        ("Biblioteksreserveringer til afhentning", "reservations_ready", "pickup_date"),
    ],
)
@pytest.mark.parametrize("missing", [False, True])
def test_missing_title_type_date_or_pickup_library_keeps_the_row(
    title, kind, datefield, missing
):
    book = (
        {}
        if missing
        else {
            "title": None,
            "type": None,
            "creators": None,
            datefield: None,
            "pickup_library": None,
            "cover": None,
        }
    )
    result = render(cards()[title]["filter"]["template"], [sensor(kind, [book])])
    assert len(result) == 2
    assert result[1]["name"] == "📖 Titel ukendt"
    assert result[1]["secondary"] == ""
    assert "ukendt" in result[1]["state"]


@pytest.mark.parametrize(
    "title,kind",
    [
        ("Bibliotekslån overskredet", "loans_overdue"),
        ("Biblioteksreserveringer til afhentning", "reservations_ready"),
    ],
)
@pytest.mark.parametrize("state", ["unavailable", "unknown"])
@pytest.mark.parametrize("items", [[], [{"title": "Retained stale data"}]])
def test_unavailable_sources_emit_no_rows_and_show_unavailable_fallback(
    title, kind, state, items
):
    card = cards()[title]
    states = [sensor(kind, items, state=state)]
    assert render(card["filter"]["template"], states) == []
    assert "midlertidigt utilgængelige" in render(card["else"]["content"], states)


@pytest.mark.parametrize(
    "title,kind",
    [
        ("Bibliotekslån overskredet", "loans_overdue"),
        ("Biblioteksreserveringer til afhentning", "reservations_ready"),
    ],
)
def test_available_empty_sources_emit_no_account_section_and_show_empty_message(
    title, kind
):
    card = cards()[title]
    states = [sensor(kind, [], state="0")]
    assert render(card["filter"]["template"], states) == []
    assert "Ingen " in render(card["else"]["content"], states)
    assert "midlertidigt" not in render(card["else"]["content"], states)


def test_unavailable_account_does_not_hide_available_account_rows():
    card = cards()["Bibliotekslån overskredet"]
    states = [
        sensor("loans_overdue", [{"title": "Stale"}], state="unavailable"),
        sensor("loans_overdue", [loan()], entry="account-b"),
    ]
    result = render(card["filter"]["template"], states)
    assert len(result) == 2
    assert result[0]["label"] == "account-b"
    assert result[1]["name"] == "📖 Synthetic title"


def test_individual_confirmation_keeps_title_fallback_and_correct_id():
    book = {**loan(), "title": None, "renewable": True, "renew_id": 42}
    result = render(
        cards()["Bibliotekslån"]["filter"]["template"], [sensor("loans", [book])]
    )
    row = next(row for row in result if row["type"] == "custom:multiple-entity-row")
    action = row["entities"][0]["tap_action"]
    assert action["service_data"]["loan_ids"] == [42]
    assert action["confirmation"]["text"] == "Forny Titel ukendt?"


@pytest.mark.parametrize("source", ["dashboard", "standalone"])
@pytest.mark.parametrize("expose_contact", [False, True])
def test_main_sensor_without_personal_info_is_not_treated_as_loan_list(
    source, expose_contact
):
    card = (
        cards()["Bibliotekslån"]
        if source == "dashboard"
        else yaml.safe_load((ROOT / "loans_card_renewal.yaml").read_text())
    )
    main = sensor("loans", 1)
    main.entity_id = "sensor.main_account_a"
    main.attributes.update(
        sensor_type="main",
        loans_overdue=0,
        reservations=0,
        reservations_ready=0,
        debts=0,
    )
    if expose_contact:
        main.attributes["address"] = "Synthetic address"
    result = render(card["filter"]["template"], [main, sensor("loans", [loan()])])
    assert len([row for row in result if row["type"] == "button"]) == 1
    assert (
        len([row for row in result if row["type"] == "custom:template-entity-row"]) == 1
    )


@pytest.mark.parametrize(
    "title,kind",
    [
        ("Bibliotekslån overskredet", "loans_overdue"),
        ("Biblioteksreserveringer til afhentning", "reservations_ready"),
        ("Biblioteksreserveringer", "reservations"),
    ],
)
def test_main_sensor_counts_do_not_leak_into_material_lists(title, kind):
    main = sensor(kind, 1)
    main.entity_id = "sensor.main_account_a"
    main.attributes["sensor_type"] = "main"
    assert render(cards()[title]["filter"]["template"], [main]) == []


@pytest.mark.parametrize("eligible", [True, False, None])
def test_overdue_individual_renewal_requires_explicit_eligibility(eligible):
    item = loan()
    if eligible is None:
        item.pop("renewable")
        item.pop("renew_id")
    else:
        item.update(renewable=eligible, renew_id=42)
    rows = render(
        cards()["Bibliotekslån overskredet"]["filter"]["template"],
        [sensor("loans_overdue", [item])],
    )
    row = rows[-1]
    assert len(rows) == 2  # One account heading and one book, no duplicate row.
    if eligible is True:
        assert row["type"] == "custom:multiple-entity-row"
        action = row["entities"][0]["tap_action"]
        assert action["action"] == "call-service"
        assert action["service"] == "bibliotek_dk.renew_loans"
        assert action["service_data"] == {
            "config_entry_id": "account-a",
            "loan_ids": [42],
        }
        assert action["confirmation"]["text"]
    else:
        assert row.get("entities", []) == []
        assert row["tap_action"] == {"action": "none"}


@pytest.mark.parametrize("source", ["dashboard", "standalone"])
def test_individual_renewal_has_inline_icon_without_duplicate_row(source):
    card = (
        cards()["Bibliotekslån"]
        if source == "dashboard"
        else yaml.safe_load((ROOT / "loans_card_renewal.yaml").read_text())
    )
    item = loan()
    item.update(
        renewable=True,
        renew_id=42,
        cover="https://example.invalid/cover.jpg",
        creators="Author",
    )
    rows = render(card["filter"]["template"], [sensor("loans", [item])])
    assert len(rows) == 3  # Account heading, bulk button and one book.
    row = rows[-1]
    assert row["type"] == "custom:multiple-entity-row"
    assert row["show_state"] is False
    assert row["image"] == item["cover"]
    assert "Author" in row["secondary_info"]
    assert "Afleveringsdato ukendt" in row["secondary_info"]
    assert row["tap_action"] == {"action": "none"}
    icon = row["entities"][0]
    assert icon["icon"] == "mdi:refresh"
    assert icon["tap_action"]["service"] == "bibliotek_dk.renew_loans"
    assert icon["tap_action"]["service_data"]["loan_ids"] == [42]
    assert icon["tap_action"]["confirmation"]["text"]
