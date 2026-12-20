import queue
import threading

import pytest
from sqlalchemy import event

from product.backend.config import Settings
from product.backend.database import make_engine, migrate, sessions
from product.backend.models import InferenceResult, Measurement, OdorSample, User
from product.backend.services.ai import AIService
from product.backend.services.result_led import (
    Display, ResultLed, ResultLedConfig, create_result_led, result_pattern,
)


class MockDriver:
    def __init__(self, on_write=None):
        self.writes = queue.Queue()
        self.released = threading.Event()
        self.on_write = on_write

    def write(self, state):
        self.writes.put(state)
        if self.on_write:
            self.on_write(state)

    def close(self):
        self.released.set()


class Clock:
    now = 0

    def __call__(self):
        return self.now

    def advance_to(self, led, now):
        with led.condition:
            self.now = now
            led.condition.notify()


def test_five_seconds_monotonic():
    solid = Display(10, 5, None)
    blink = Display(10, 5, .25)
    for half_cycle in range(20):
        moment = 10 + half_cycle / 4
        assert solid.at(moment) == (True, 15)
        assert blink.at(moment) == (half_cycle % 2 == 0, moment + .25)
    assert solid.at(14.999) == (True, 15)
    assert solid.at(15) == blink.at(15) == blink.at(99) == (False, None)


def test_driver_transitions_follow_fake_clock():
    clock = Clock()
    driver = MockDriver()
    led = ResultLed(ResultLedConfig(), lambda: driver, clock)
    try:
        assert driver.writes.get(timeout=2) is False
        led.begin('one', hardware=True, task='IDENTIFICATION')
        led.bind('one', 'job-one')
        led.finish('one', 'job-one', 'solid')
        assert driver.writes.get(timeout=2) is True
        clock.advance_to(led, 5)
        assert driver.writes.get(timeout=2) is False
        led.begin('two', hardware=True, task='IDENTIFICATION')
        led.bind('two', 'job-two')
        led.finish('two', 'job-two', 'blink')
        assert driver.writes.get(timeout=2) is True
        for half_cycle in range(1, 20):
            clock.advance_to(led, 5 + half_cycle / 4)
            assert driver.writes.get(timeout=2) is (half_cycle % 2 == 0)
        clock.advance_to(led, 10)
        assert led.display.at(clock()) == (False, None)
        assert driver.writes.empty()
    finally:
        led.close()
    assert driver.released.is_set()
    assert driver.writes.get(timeout=2) is False


def test_scope_latest_duplicate_and_clear():
    driver = MockDriver()
    clock = Clock()
    led = ResultLed(ResultLedConfig(), lambda: driver, clock)
    try:
        assert driver.writes.get(timeout=2) is False
        for hardware, task in ((False, 'IDENTIFICATION'), (True, 'ENROLLMENT'), (False, 'COFFEE')):
            led.begin('excluded', hardware=hardware, task=task)
            led.bind('excluded', 'ignored')
            led.finish('excluded', 'ignored', 'solid')
            assert led.capture_for('ignored') is None
        led.begin('one', hardware=True, task='IDENTIFICATION')
        led.bind('one', 'job-one')
        led.finish('one', 'manual-job', 'solid')
        assert led.display is None
        led.finish('one', 'job-one', 'solid')
        assert driver.writes.get(timeout=2) is True
        original = led.display
        clock.advance_to(led, 1)
        led.bind('one', 'retry')
        led.finish('one', 'job-one', 'blink')
        assert led.display is original
        led.begin('two', hardware=True, task='IDENTIFICATION')
        assert driver.writes.get(timeout=2) is False
        led.finish('one', 'job-one', 'solid')
        led.bind('two', 'job-two')
        led.finish('two', 'job-two', None)
        assert led.display is None and led.capture_for('job-two') is None
        led.begin('three', hardware=True, task='IDENTIFICATION')
        led.bind('three', 'job-three')
        led.clear()
        led.finish('three', 'job-three', 'solid')
        assert led.display is None
    finally:
        led.close()
    fresh = ResultLed(ResultLedConfig(), MockDriver, clock)
    try:
        fresh.finish('one', 'job-one', 'solid')
        assert fresh.display is None
    finally:
        fresh.close()


def test_only_explicit_verdicts():
    winner = {'winner_person_id': 'winner', 'reference_snapshot': [{'person_id': 'winner'}]}
    assert result_pattern('SUCCEEDED', {'decision': 'MATCHED', **winner}, False) == 'solid'
    assert result_pattern('SUCCEEDED', {'decision': 'UNKNOWN'}, False) == 'blink'
    assert result_pattern('SUCCEEDED', {'decision': 'MATCHED', **winner, 'experimental': True}, False) == 'solid'
    assert result_pattern('SUCCEEDED', {'decision': 'MATCHED'}, False) is None
    for decision in ('RANKED_ONLY', 'UNCERTAIN', None):
        assert result_pattern('SUCCEEDED', {'decision': decision, **winner}, False) is None
    assert result_pattern('SUCCEEDED', {'trace': {'research_decision': 'UNKNOWN'}}, False) is None
    assert result_pattern('UNAVAILABLE', {'decision': 'UNKNOWN'}, False) is None
    assert result_pattern('SUCCEEDED', {'decision': 'UNKNOWN'}, True) is None


def test_saved_coffee_ignores_superseded_jobs():
    led = ResultLed(ResultLedConfig(), MockDriver)
    try:
        led.begin_saved_coffee('sample-capture', 'first')
        led.begin_saved_coffee('sample-capture', 'second')
        led.finish('sample-capture', 'first', 'solid')
        assert led.display is None
        assert led.capture_for('second') == ('sample-capture', True)

        led.begin('new-capture', hardware=True, task='COFFEE')
        led.finish('sample-capture', 'second', 'blink')
        assert led.display is None
        led.bind('new-capture', 'third')
        assert led.capture_for('third') == ('new-capture', False)
    finally:
        led.close()


def test_config_and_simulation_never_load_gpio(monkeypatch):
    class Unavailable:
        def __init__(self, config):
            pytest.fail('GPIO driver must not be created in simulation or when disabled')
    monkeypatch.setattr('product.backend.services.gpio_led.GpioLed', Unavailable)
    assert create_result_led(Settings(result_led=ResultLedConfig(enabled=True))) is None
    assert create_result_led(Settings(mode='hardware', hardware_enabled=True, serial_port='/tmp/never-opened')) is None
    for changes in ({'bcm_pin': 1}, {'enabled': 1}, {'active_high': None}, {'display_seconds': float('nan')},
                    {'blink_hz': 0}, {'coffee_display_seconds': float('nan')}):
        with pytest.raises(ValueError):
            ResultLedConfig(**changes)


@pytest.mark.parametrize('failure', ['commit', 'driver', None])
@pytest.mark.parametrize(('task', 'decision', 'saved', 'as_admin'), [
    ('IDENTIFICATION', 'UNKNOWN', False, False),
    ('COFFEE', 'DETECTED', False, False),
    ('COFFEE', 'NOT_DETECTED', False, False),
    ('COFFEE', 'DETECTED', True, False),
    ('COFFEE', 'NOT_DETECTED', True, False),
    ('COFFEE', 'DETECTED', True, True),
])
def test_ai_emits_only_after_commit(tmp_path, monkeypatch, failure, task, decision, saved, as_admin):
    settings = Settings(mode='hardware', hardware_enabled=True, serial_port='/tmp/never-opened',
                        database_path=tmp_path/'product.sqlite3', data_root=tmp_path/'data')
    migrate(settings.database_path)
    engine = make_engine(settings.database_path)
    session = sessions(engine)
    with session() as db:
        owner = User(username='led-test',display_name='LED Test',password_hash='unused')
        db.add(owner)
        db.flush()
        test_owner = owner.id
        requester_id = test_owner
        if as_admin:
            admin = User(username='led-admin', display_name='LED Admin', password_hash='unused', role='ADMIN')
            db.add(admin)
            db.flush()
            requester_id = admin.id
        measurement = Measurement(owner_id=owner.id, idempotency_key='capture',
                                  purpose='ENROLLMENT' if saved else task,
                                  status='COMPLETED')
        db.add(measurement)
        db.flush()
        capture_id = measurement.id
        sample = OdorSample(owner_id=owner.id, measurement_id=capture_id, display_name='Query', mode='HARDWARE',
                           folder='fixture', raw_sha256='0'*64, process_status='COMPLETE', finalized=True,
                           reference_status='QUERY')
        db.add(sample)
        db.flush()
        sample_id = sample.id
        db.commit()

    def fail_result_commit(db):
        if any(isinstance(row, InferenceResult) and row.status=='SUCCEEDED' for row in db.dirty):
            raise RuntimeError('injected commit failure')

    if failure=='commit':
        event.listen(session, 'before_commit', fail_result_commit)

    checked = threading.Event()
    def check_output(on):
        if on:
            with session() as db:
                row = db.get(InferenceResult, job_id[0])
                assert row.status=='SUCCEEDED' and row.payload['decision']==decision
            checked.set()
            if failure=='driver':
                raise OSError('injected LED driver error')

    driver = MockDriver(check_output)
    led = ResultLed(ResultLedConfig(), lambda: driver)
    job_id = []
    # Install the observer before queueing. It is signalled before the AI worker computes.
    allow_compute = threading.Event()
    def compute(self, identifier):
        assert allow_compute.wait(2)
        return 'SUCCEEDED', {'decision':decision}, False
    monkeypatch.setattr(AIService, '_compute', compute)
    service = AIService(settings, session, led)
    try:
        assert driver.writes.get(timeout=2) is False
        if not saved:
            led.begin(capture_id, hardware=True, task=task)
        if task == 'IDENTIFICATION' and failure!='commit':
            with session() as db:
                owner, sample = db.get(User,test_owner), db.get(OdorSample,sample_id)
                row = service.submit(owner,sample,task,None,'manual')
                job_id[:] = [row.id]
            allow_compute.set()
            service.queue.join()
            assert not checked.is_set()
            allow_compute.clear()
        with session() as db:
            owner, sample = db.get(User,requester_id), db.get(OdorSample,sample_id)
            key = 'saved-result' if saved else 'auto:'+capture_id+':'+task
            row = service.submit(owner, sample, task, None, key, capture_id=None if saved else capture_id)
            job_id[:] = [row.id]
        allow_compute.set()
        service.queue.join()
        if failure=='commit':
            with session() as db:
                assert db.get(InferenceResult,job_id[0]).status=='RUNNING'
            assert led.capture_for(job_id[0]) == (capture_id, saved)
            assert driver.writes.empty() and led.display is None
        else:
            assert checked.wait(2)
            assert driver.writes.get(timeout=2) is True
            if failure=='driver':
                assert driver.released.wait(2)
                assert driver.writes.get(timeout=2) is False
            if saved:
                display = led.display
                with session() as db:
                    owner, sample = db.get(User, requester_id), db.get(OdorSample, sample_id)
                    retry = service.submit(owner, sample, task, None, key)
                    assert retry.id == job_id[0]
                assert led.display is display
            assert not service.stalled
    finally:
        allow_compute.set()
        service.close()
        led.close()
        engine.dispose()


@pytest.mark.parametrize(('decision','pattern'), [('DETECTED','solid'), ('NOT_DETECTED','blink')])
def test_coffee_three_seconds_and_no_cross_task_verdict(decision, pattern):
    clock = Clock()
    driver = MockDriver()
    led = ResultLed(ResultLedConfig(), lambda: driver, clock)
    try:
        assert driver.writes.get(timeout=2) is False
        _ = result_pattern('SUCCEEDED', {'decision': decision}, False, task='COFFEE')
        assert _ == pattern
        assert result_pattern('SUCCEEDED', {'decision': decision}, False, task='IDENTIFICATION') is None
        for verdict in ('UNCERTAIN', 'UNKNOWN', 'MATCHED', None):
            assert result_pattern('SUCCEEDED', {'decision': verdict}, False, task='COFFEE') is None
        assert result_pattern('FAILED', {'decision': decision}, False, task='COFFEE') is None
        assert result_pattern('SUCCEEDED', {'decision': decision}, True, task='COFFEE') is None

        led.begin('coffee', hardware=True, task='COFFEE')
        led.bind('coffee', 'job')
        led.finish('coffee', 'job', pattern)
        assert driver.writes.get(timeout=2) is True
        assert led.display.duration == 3
        if pattern == 'blink':
            for cycle in range(1, 12):
                clock.advance_to(led, cycle / 4)
                assert driver.writes.get(timeout=2) is (cycle % 2 == 0)
        else:
            assert led.display.at(2.999) == (True, 3)
        clock.advance_to(led, 3)
        assert led.display.at(clock()) == (False, None)
        if pattern == 'solid':
            assert driver.writes.get(timeout=2) is False
        original = led.display
        led.finish('coffee', 'job', pattern)
        assert led.display is original
    finally:
        led.close()
