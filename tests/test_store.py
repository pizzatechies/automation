import time

from boma.store import Store


def add(store, ttl=60):
    return store.add_approval("device", "Unlock Front door", ["Unlock Front door"], {"a": 1}, ttl)


def test_an_approval_can_be_used_only_once_even_from_two_connections(tmp_path):
    one, two = Store(tmp_path / "boma.db"), Store(tmp_path / "boma.db")
    approval = add(one)
    assert [a.id for a in two.waiting()] == [approval.id]
    assert one.claim(approval.id).payload == {"a": 1}
    assert two.claim(approval.id) is None
    assert two.waiting() == []


def test_expired_approvals_cannot_be_used(tmp_path):
    store = Store(tmp_path / "boma.db")
    approval = add(store, ttl=-1)
    assert store.waiting() == []
    assert store.claim(approval.id) is None
    assert [a.id for a in store.expire()] == [approval.id]
    assert store.expire() == []


def test_everything_survives_a_restart(tmp_path):
    store = Store(tmp_path / "boma.db")
    store.log("You", "Turn on Hall light", "Done")
    store.say("you", "hello")
    store.set("ai_enabled", False)
    half_done, waiting = add(store), add(store)
    store.claim(half_done.id)
    store.close()

    again = Store(tmp_path / "boma.db")
    again.recover()
    assert again.entries()[0]["what"] == "Turn on Hall light"
    assert again.transcript()[0]["text"] == "hello"
    assert again.get("ai_enabled", True) is False
    assert [a.id for a in again.waiting()] == [waiting.id]
    assert again.approval(half_done.id).status == "failed"
    assert "restarted" in again.approval(half_done.id).result


def test_the_log_is_newest_first_and_does_not_grow_forever(tmp_path):
    store = Store(tmp_path / "boma.db", keep=50)
    for n in range(140):
        store.log("You", f"thing {n}", "Done")
    assert [e["what"] for e in store.entries(2)] == ["thing 139", "thing 138"]
    assert len(store.entries(1000)) <= 60
    assert store.entries()[0]["at"] <= time.time()
