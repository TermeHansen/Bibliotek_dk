"""Unit tests for the sensor entities.

The entities only read attributes off a ``Library``/``libraryUser`` object and a
coordinator stub, so no Home Assistant machinery is required (see conftest.py).
"""

from __future__ import annotations

import datetime as dt
from unittest.mock import AsyncMock, Mock

import pytest

from custom_components.bibliotek_dk import sensor as sensor_module
from custom_components.bibliotek_dk.const import (
    CONF_SHOW_DEBTS,
    CONF_SHOW_LOANS,
    CONF_SHOW_RESERVATIONS,
    CONF_UPDATE_INTERVAL,
    DOMAIN,
)
from custom_components.bibliotek_dk.library_api import Library
from custom_components.bibliotek_dk.models import (
    libraryDebt,
    libraryLoan,
    libraryMaterial,
    libraryReservation,
)
from custom_components.bibliotek_dk.sensor import (
    DebtSensor,
    LibrarySensor,
    LoanOverdueSensor,
    LoanSensor,
    ReservationReadySensor,
    ReservationSensor,
)


class FakeCoordinator:
    """Minimal coordinator exposing last_update_success."""

    def __init__(self, success=True):
        self.last_update_success = success


class FakeSetupCoordinator:
    """Coordinator stand-in for async_setup_entry."""

    def __init__(self, *args, **kwargs):
        self.last_update_success = True
        # The real coordinator exposes the update callable it was given.
        self.update_method = kwargs.get("update_method")

    async def async_request_refresh(self):
        return None

    def async_add_listener(self, cb):
        return lambda: None


class FakeEntry:
    def __init__(self, data):
        self.entry_id = "entry1"
        self.title = "Test Library"
        self.data = data
        self.options = {}


class FakeSetupHass:
    def __init__(self, library):
        self.data = {DOMAIN: {"entry1": library}}
        self.config = type("C", (), {"longitude": 0.0, "latitude": 0.0})()

    async def async_add_executor_job(self, func, *args):
        return func(*args)


def _library():
    lib = Library("1234", "0000", "https://example.invalid", "710100")
    lib.user.name = "Test User"
    lib.user.userId = "1234"
    lib.libraryName = "Test Library"
    return lib


def _loan(title, expire):
    mat = libraryMaterial(
        {
            "recordId": "870970-basis:1",
            "workId": "work-of:x",
            "title": title,
            "creators": ["Author"],
            "coverUrl": "c",
            "materialType": {"display": "bog"},
        }
    )
    loan = libraryLoan.__new__(libraryLoan)
    loan.__dict__.update(mat.__dict__)
    loan.expireDate = expire
    return loan


def test_sensors_use_opaque_entry_scoped_unique_id():
    lib = _library()
    sensor = LoanSensor(lib.user, FakeCoordinator(), entry_id="entry-xyz")
    assert sensor.unique_id == "entry-xyz_loans"
    assert lib.user.userId not in sensor.unique_id


def test_library_sensor_state_days_to_return():
    lib = _library()
    today = dt.datetime.now()
    lib.user.loans = [_loan("First", today + dt.timedelta(days=5))]
    lib.user.loansOverdue = []
    lib.user.reservations = []
    lib.user.reservationsReady = []
    lib.user.debts = []

    sensor = LibrarySensor(lib, FakeCoordinator())
    assert sensor.state == 5
    attrs = sensor.extra_state_attributes
    assert attrs["loans"] == 1
    assert attrs["sensor_type"] == "main"


def test_library_sensor_state_empty_without_loans():
    lib = _library()
    lib.user.loans = []
    sensor = LibrarySensor(lib, FakeCoordinator())
    assert sensor.state == ""


def test_loan_sensor_state_and_attributes():
    lib = _library()
    lib.user.loans = [_loan("A", dt.datetime(2026, 1, 1))]
    sensor = LoanSensor(lib.user, FakeCoordinator())
    assert sensor.state == 1
    assert sensor.extra_state_attributes["loans"][0]["title"] == "A"


def test_debt_sensor_sums_amounts():
    lib = _library()
    d1 = libraryDebt.__new__(libraryDebt)
    d1.__dict__.update(libraryMaterial({}).__dict__)
    d1.feeAmount = "10.50"
    d1.feeType = "overdue"
    d2 = libraryDebt.__new__(libraryDebt)
    d2.__dict__.update(libraryMaterial({}).__dict__)
    d2.feeAmount = "4.50"
    d2.feeType = "replacement"
    lib.user.debts = [d1, d2]
    lib.user.debtsAmount = 15.0

    sensor = DebtSensor(lib.user, FakeCoordinator())
    assert sensor.state == 15.0
    assert sensor.extra_state_attributes["debts"][0]["fee_type"] == "overdue"


def test_debt_sensor_is_monetary():
    from decimal import Decimal

    lib = _library()
    lib.user.debts = []
    lib.user.debtsAmount = 12.5
    sensor = DebtSensor(lib.user, FakeCoordinator())
    assert sensor._attr_device_class == "monetary"
    assert sensor._attr_native_unit_of_measurement == "DKK"
    assert sensor._attr_state_class == "total"
    assert sensor.native_value == Decimal("12.5")


def test_loan_sensor_exposes_renew_id():
    lib = _library()
    loan = _loan("A", dt.datetime(2026, 1, 1))
    loan.renewId = 42
    lib.user.loans = [loan]
    sensor = LoanSensor(lib.user, FakeCoordinator())
    assert sensor.extra_state_attributes["loans"][0]["renew_id"] == 42


def test_reservation_sensor_state():
    lib = _library()
    res = libraryReservation.__new__(libraryReservation)
    res.__dict__.update(libraryMaterial({}).__dict__)
    res.title = "R"
    lib.user.reservations = [res]
    sensor = ReservationSensor(lib.user, FakeCoordinator())
    assert sensor.state == 1


def test_sensor_availability_follows_coordinator():
    lib = _library()
    sensor = LibrarySensor(lib, FakeCoordinator(success=False))
    assert sensor.available is False
    sensor = LibrarySensor(lib, FakeCoordinator(success=True))
    assert sensor.available is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "sensor_class",
    [
        LibrarySensor,
        LoanSensor,
        LoanOverdueSensor,
        DebtSensor,
        ReservationSensor,
        ReservationReadySensor,
    ],
)
async def test_all_sensors_use_coordinator_lifecycle(sensor_class):
    from homeassistant.helpers.update_coordinator import CoordinatorEntity

    lib = _library()
    coordinator = FakeCoordinator()
    callbacks = []

    def add_listener(callback, context=None):
        callbacks.append(callback)
        return lambda: callbacks.remove(callback)

    coordinator.async_add_listener = add_listener
    coordinator.async_request_refresh = AsyncMock()
    sensor = sensor_class(
        lib if sensor_class is LibrarySensor else lib.user, coordinator
    )
    assert isinstance(sensor, CoordinatorEntity)
    assert not sensor.should_poll
    sensor.enabled = True
    removers = []
    sensor.async_on_remove = removers.append
    sensor.async_write_ha_state = Mock()
    await sensor.async_added_to_hass()
    assert len(callbacks) == 1
    callbacks[0]()
    sensor.async_write_ha_state.assert_called_once()
    coordinator.last_update_success = False
    assert not sensor.available
    coordinator.last_update_success = True
    assert sensor.available
    await sensor.async_update()
    coordinator.async_request_refresh.assert_awaited_once()
    sensor.enabled = False
    await sensor.async_update()
    coordinator.async_request_refresh.assert_awaited_once()
    for remove in removers:
        remove()
    assert callbacks == []


def _entry_data(**overrides):
    base = {
        CONF_SHOW_LOANS: True,
        CONF_SHOW_DEBTS: True,
        CONF_SHOW_RESERVATIONS: True,
        CONF_UPDATE_INTERVAL: 60,
    }
    base.update(overrides)
    return base


async def _setup(monkeypatch, **overrides):
    captured = {}

    def fake_add(entities):
        captured["entities"] = entities

    def fake_coordinator(*args, **kwargs):
        coordinator = FakeSetupCoordinator(*args, **kwargs)
        captured["coordinator"] = coordinator
        return coordinator

    monkeypatch.setattr(sensor_module, "DataUpdateCoordinator", fake_coordinator)
    lib = _library()
    hass = FakeSetupHass(lib)
    entry = FakeEntry(_entry_data(**overrides))
    await sensor_module.async_setup_entry(hass, entry, fake_add)
    return captured.get("entities", []), captured.get("coordinator")


@pytest.mark.asyncio
async def test_setup_creates_all_sensors_when_enabled(monkeypatch):
    entities, _ = await _setup(monkeypatch)
    types = {type(e).__name__ for e in entities}
    assert types == {
        "LibrarySensor",
        "LoanSensor",
        "LoanOverdueSensor",
        "DebtSensor",
        "ReservationSensor",
        "ReservationReadySensor",
    }


@pytest.mark.asyncio
async def test_setup_groups_sensors_under_one_device(monkeypatch):
    entities, _ = await _setup(monkeypatch)
    infos = [e._attr_device_info for e in entities]
    assert all(info is not None for info in infos)
    # One device per config entry: identical identifiers on every sensor.
    assert len({tuple(info["identifiers"]) for info in infos}) == 1
    assert ("bibliotek_dk", "entry1") in infos[0]["identifiers"]
    assert infos[0]["name"] == "Test Library"


@pytest.mark.asyncio
async def test_setup_hides_disabled_sensor_groups(monkeypatch):
    # Regression: these gates were `if True`, so the options did nothing.
    entities, _ = await _setup(
        monkeypatch,
        **{
            CONF_SHOW_LOANS: False,
            CONF_SHOW_DEBTS: False,
            CONF_SHOW_RESERVATIONS: False,
        },
    )
    types = {type(e).__name__ for e in entities}
    assert types == {"LibrarySensor"}
    assert isinstance(entities[0], LibrarySensor)


@pytest.mark.asyncio
async def test_setup_only_loans_enabled(monkeypatch):
    entities, _ = await _setup(
        monkeypatch,
        **{CONF_SHOW_DEBTS: False, CONF_SHOW_RESERVATIONS: False},
    )
    types = {type(e).__name__ for e in entities}
    assert types == {"LibrarySensor", "LoanSensor", "LoanOverdueSensor"}
    assert any(isinstance(e, LoanOverdueSensor) for e in entities)
    assert not any(
        isinstance(e, (DebtSensor, ReservationSensor, ReservationReadySensor))
        for e in entities
    )


@pytest.mark.asyncio
async def test_setup_maps_auth_failure_to_update_failed(monkeypatch):
    # Regression (plan 7.1): a failed login must surface as UpdateFailed so the
    # coordinator marks the sensors unavailable instead of serving stale data.
    from homeassistant.helpers.update_coordinator import UpdateFailed

    from custom_components.bibliotek_dk.library_api import LibraryAuthError

    entities, coordinator = await _setup(monkeypatch)
    assert entities

    def failing_update(self):
        raise LibraryAuthError("Login failed for 1234")

    monkeypatch.setattr(Library, "update", failing_update)
    with pytest.raises(UpdateFailed):
        await coordinator.update_method()

    # Any other error must pass through unchanged, not be swallowed.
    def other_update(self):
        raise RuntimeError("boom")

    monkeypatch.setattr(Library, "update", other_update)
    with pytest.raises(RuntimeError):
        await coordinator.update_method()


@pytest.mark.parametrize(
    "expiry", ["2026-11-20T23:30:00+00:00", "2026-07-20T22:30:00+00:00"]
)
def test_biblio_remaining_days_use_local_calendar(expiry, monkeypatch):
    from custom_components.bibliotek_dk.biblio import _date
    from custom_components.bibliotek_dk import sensor as sensor_module

    instant = dt.datetime.fromisoformat(expiry)
    local_expiry = instant.astimezone().replace(tzinfo=None)
    today = local_expiry.replace(hour=12, minute=0) - dt.timedelta(days=1)

    class Clock(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return today

    monkeypatch.setattr(sensor_module, "datetime", Clock)
    lib = _library()
    lib.user.loans = [_loan("Digital", _date(expiry))]
    assert LibrarySensor(lib, FakeCoordinator()).state == 1


@pytest.mark.parametrize("renewable", [True, False])
def test_overdue_loan_preserves_renewal_attributes(renewable):
    lib = _library()
    item = _loan("Overdue", dt.datetime(2026, 1, 1))
    item.renewAble = renewable
    item.renewId = 42
    lib.user.loansOverdue = [item]
    attrs = LoanOverdueSensor(lib.user, FakeCoordinator()).extra_state_attributes
    assert attrs["loans_overdue"][0]["renewable"] is renewable
    assert attrs["loans_overdue"][0]["renew_id"] == 42
