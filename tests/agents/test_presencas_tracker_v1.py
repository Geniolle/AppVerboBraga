from datetime import datetime, timedelta, timezone

import numpy as np

from agents.presencas.tracker import FaceObs, OpenFaceEvent, PresenceEvent, PresenceTracker

T0 = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)
rng = np.random.default_rng(1)


def person(i: int, dim: int = 16) -> np.ndarray:
    v = np.zeros(dim)
    v[i] = 1.0
    return v


def obs(base: np.ndarray, quality: float = 0.5, crop: bytes = b"c") -> FaceObs:
    v = base + rng.normal(0, 0.02, base.shape)
    return FaceObs((v / np.linalg.norm(v)).tolist(), crop, quality)


def at(n: int) -> datetime:
    return T0 + timedelta(seconds=n)


def gallery():
    return [(1, person(0).tolist()), (2, person(1).tolist())]


def test_presence_needs_three_consecutive_frames():
    t = PresenceTracker(gallery())
    out = []
    out += t.feed([obs(person(0))], at(0))
    out += t.feed([obs(person(0))], at(1))
    out += t.feed([], at(2))
    out += t.feed([obs(person(0))], at(3))
    out += t.feed([obs(person(0))], at(4))
    assert out == []
    ev = t.feed([obs(person(0))], at(5))
    assert len(ev) == 1 and isinstance(ev[0], PresenceEvent)
    assert ev[0].member_id == 1 and ev[0].detected_at == at(5)


def test_presence_emitted_once_per_member():
    t = PresenceTracker(gallery())
    events = []
    for i in range(10):
        events += t.feed([obs(person(0)), obs(person(1))], at(i))
    assert sorted(e.member_id for e in events) == [1, 2]


def test_unknown_frames_cluster_into_one_open_face():
    t = PresenceTracker(gallery(), unknown_timeout_s=10)
    for i in range(20):
        assert t.feed([obs(person(5), quality=i / 100, crop=b"q%d" % i)], at(i)) == []
    ev = t.feed([], at(19 + 10))
    assert len(ev) == 1 and isinstance(ev[0], OpenFaceEvent)
    assert ev[0].capture_count == 1  # frames seguidas = uma visita
    assert ev[0].crop_jpeg == b"q19"
    assert ev[0].first_seen_at == at(0) and ev[0].last_seen_at == at(19)
    assert abs(np.linalg.norm(ev[0].vector) - 1) < 1e-6


def test_unknown_visits_counted_by_gap():
    t = PresenceTracker(gallery(), unknown_timeout_s=30, visit_gap_s=5)
    for i in (0, 1, 2, 10, 11):  # pausa de 8 s entre 2 e 10: segunda visita
        t.feed([obs(person(5))], at(i))
    ev = t.feed([], at(11 + 30))
    assert len(ev) == 1 and ev[0].capture_count == 2


def test_two_unknown_people_two_open_faces():
    t = PresenceTracker(gallery())
    for i in range(5):
        t.feed([obs(person(5)), obs(person(6))], at(i))
    assert len(t.flush(at(5))) == 2


def test_reset_forgets_unknowns_between_occurrences():
    t = PresenceTracker(gallery())
    for i in range(3):
        t.feed([obs(person(5)), obs(person(0))], at(i))
    t.reset()
    assert t.flush(at(10)) == []
    # presença volta a ser possível na nova ocorrência
    ev = []
    for i in range(3):
        ev += t.feed([obs(person(0))], at(20 + i))
    assert [e.member_id for e in ev] == [1]


def test_streak_resets_when_frame_lacks_member():
    t = PresenceTracker(gallery())
    out = []
    for i, faces in enumerate([[obs(person(0))], [obs(person(0))], [obs(person(1))], [obs(person(0))], [obs(person(0))]]):
        out += t.feed(faces, at(i))
    assert out == []


def test_empty_gallery_everyone_unknown():
    t = PresenceTracker([])
    for i in range(3):
        assert t.feed([obs(person(3))], at(i)) == []
    assert len(t.flush(at(3))) == 1


def test_bad_vectors_do_not_crash():
    t = PresenceTracker(gallery())
    bad = [FaceObs([0.0] * 16, b"", 1.0), FaceObs([1.0, 2.0, 3.0], b"", 1.0), FaceObs([], b"", 1.0)]
    assert t.feed(bad, at(0)) == []
    assert t.flush(at(1)) == []


def test_unknown_cluster_matching_gallery_is_discarded():
    # dois rostos a 60.5 graus do membro (cos 0.4924 < 0.5, desconhecidos) mas a 30 graus de azimute
    # entre si: juntam-se e a média (cos 0.505) passa a casar com o membro
    def at_angle(azimuth_deg: float) -> FaceObs:
        p, a = np.radians(60.5), np.radians(azimuth_deg)
        return FaceObs([np.sin(p) * np.cos(a), np.sin(p) * np.sin(a), np.cos(p)], b"x", 0.1)

    t = PresenceTracker([(9, [0.0, 0.0, 1.0])], threshold=0.5)
    t.feed([at_angle(0)], at(0))
    t.feed([at_angle(30)], at(1))
    assert t.flush(at(2)) == []


def test_unknown_timeout_boundary():
    t = PresenceTracker(gallery(), unknown_timeout_s=10)
    t.feed([obs(person(5))], at(0))
    assert t.feed([], at(9)) == []
    assert len(t.feed([], at(10))) == 1


def test_invalid_params_rejected():
    import pytest

    with pytest.raises(ValueError):
        PresenceTracker([], threshold=0)
    with pytest.raises(ValueError):
        PresenceTracker([], confirm_frames=0)


def test_member_removed_mid_streak_never_confirms():
    t = PresenceTracker(gallery(), confirm_frames=3)
    t.feed([obs(person(0))], at(0))
    t.feed([obs(person(0))], at(1))
    t.set_gallery([(2, person(1).tolist())])  # membro 1 revogou
    events = [e for n in range(2, 8) for e in t.feed([obs(person(0))], at(n))]
    assert not [e for e in events if isinstance(e, PresenceEvent)]
