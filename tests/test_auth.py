import pytest

from app.auth import PasswordGate


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def test_accepts_correct_password_and_resets_failures():
    gate = PasswordGate(("s3cret",))
    gate.check(1, "wrong")

    assert gate.check(1, "s3cret") is True
    assert gate.is_locked(1) is False


def test_rejects_wrong_and_empty_passwords():
    gate = PasswordGate(("s3cret",))

    assert gate.check(1, "wrong") is False
    assert gate.check(1, "") is False
    assert gate.check(1, None) is False


def test_locks_after_five_failures_even_for_correct_password():
    clock = FakeClock()
    gate = PasswordGate(("s3cret",), clock=clock)

    for _ in range(5):
        assert gate.check(7, "wrong") is False

    assert gate.is_locked(7) is True
    assert gate.check(7, "s3cret") is False


def test_lock_expires():
    clock = FakeClock()
    gate = PasswordGate(("s3cret",), clock=clock)
    for _ in range(5):
        gate.check(7, "wrong")

    clock.advance(901)

    assert gate.is_locked(7) is False
    assert gate.check(7, "s3cret") is True


def test_failure_window_resets():
    clock = FakeClock()
    gate = PasswordGate(("s3cret",), clock=clock)
    for _ in range(4):
        gate.check(7, "wrong")

    clock.advance(601)
    assert gate.check(7, "wrong") is False
    assert gate.is_locked(7) is False


def test_users_are_independent():
    gate = PasswordGate(("s3cret",))
    for _ in range(5):
        gate.check(1, "wrong")

    assert gate.is_locked(1) is True
    assert gate.check(2, "s3cret") is True


def test_multiple_passwords_are_accepted():
    gate = PasswordGate(("one", "two"))

    assert gate.check(1, "one") is True
    assert gate.check(2, "two") is True


def test_empty_password_list_is_rejected():
    with pytest.raises(ValueError):
        PasswordGate(())
