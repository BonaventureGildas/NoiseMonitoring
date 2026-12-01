import queue
import threading
import time
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from src.application.services.voice_note_service import MAX_NOTES_PER_MINUTE, VoiceNoteService
from src.capture import transcriber as tr
from src.capture.audio_hub import AudioHub
from src.capture.microphone import MicrophoneError
from src.capture.voice_activity import VoiceDetector
from src.domain.entities.noise_measurement import SensorInfo
from src.domain.entities.voice_note import VoiceNote
from src.domain.interfaces.noise_repository import RepositoryError
from src.infrastructure.database.cassandra_voice_note_repository import CassandraVoiceNoteRepository
from src.infrastructure.http_noise_repository import ApiAuthError
from src.infrastructure.http_voice_note_repository import HttpVoiceNoteRepository
from tests.fake_api import FakeApi

RATE = 16000
SENSOR = SensorInfo(sensor_id="pc-test", hostname="PC-TEST", ip_address="192.168.1.2", os_name="Windows")
NOW = datetime(2026, 11, 29, 12, 0, 0, tzinfo=timezone.utc)


def tone(seconds, amp):
    t = np.arange(int(RATE * seconds)) / RATE
    return (amp * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def quiet(seconds):
    return np.full(int(RATE * seconds), 0.0005, dtype=np.float32)  # ~ -66 dBFS


class FakeRepo:
    def __init__(self):
        self.notes = []
        self.fail = None

    def save_voice_note(self, note):
        if self.fail:
            raise self.fail
        self.notes.append(note)
        return note


class FakeTranscriber:
    def __init__(self, text="bonjour tout le monde", fail=False):
        self.text, self.fail, self.calls = text, fail, []

    def transcribe(self, audio, rate):
        self.calls.append(audio.size)
        if self.fail:
            raise RuntimeError("moteur en panne")
        return tr.Transcription(self.text, 0.9)


def make_service(repo=None, transcriber=None, **kw):
    notes, errors = [], []
    service = VoiceNoteService(repo or FakeRepo(), transcriber or FakeTranscriber(), SENSOR, RATE,
                               clock=lambda: NOW, on_note=notes.append, on_error=errors.append, **kw)
    return service, notes, errors


# ---- entité ---------------------------------------------------------------
def test_voice_note_validation():
    ok = VoiceNote("s", "h", NOW, 1500, "bonjour")
    assert ok.language == "fr" and ok.note_id
    for kwargs in ({"text": "  "}, {"duration_ms": 0}, {"text": "x" * 501}, {"confidence": 1.5},
                   {"measured_at": datetime(2026, 1, 1)}, {"sensor_id": " "}):
        base = dict(sensor_id="s", hostname="h", measured_at=NOW, duration_ms=1000, text="ok")
        with pytest.raises(ValueError):
            VoiceNote(**{**base, **kwargs})


# ---- détecteur ------------------------------------------------------------
def feed_all(detector, audio):
    blocks = []
    size = int(RATE * detector.block_ms / 1000)
    for i in range(0, audio.size - size + 1, size):
        out = detector.feed(audio[i:i + size])
        if out is not None:
            blocks.append(out)
    return blocks


def test_detector_extracts_one_utterance_with_preroll():
    detector = VoiceDetector()
    audio = np.concatenate([quiet(2), tone(1.5, 0.05), quiet(2)])
    found = feed_all(detector, audio)
    assert len(found) == 1
    assert 1.5 <= found[0].size / RATE <= 3.0  # parole + un peu de contexte


def test_detector_ignores_steady_quiet_noise_and_tiny_clicks():
    detector = VoiceDetector()
    clicks = np.concatenate([quiet(2), tone(0.1, 0.05), quiet(3)])  # 1 bloc fort < start_blocks
    assert feed_all(detector, clicks) == []
    assert feed_all(VoiceDetector(), quiet(5)) == []


def test_detector_caps_very_long_speech():
    detector = VoiceDetector(max_blocks=50)
    found = feed_all(detector, np.concatenate([quiet(2), tone(12, 0.05)]))
    assert found and all(a.size / RATE <= 5.5 for a in found)


# ---- service --------------------------------------------------------------
def test_service_sends_note_text_only():
    repo, transcriber = FakeRepo(), FakeTranscriber("bonjour tout le monde")
    service, notes, errors = make_service(repo, transcriber)
    service.feed_samples(np.concatenate([quiet(2), tone(1.5, 0.05), quiet(2)]))
    assert errors == [] and service.sent == 1 and len(repo.notes) == 1
    note = repo.notes[0]
    assert note.text == "bonjour tout le monde" and note.sensor_id == "pc-test" and note.confidence == 0.9
    assert note.measured_at < NOW and notes == repo.notes
    assert note.audio_wav is None and not any(hasattr(note, a) for a in ("audio", "samples", "pcm"))


def test_service_handles_arbitrary_chunk_sizes():
    service, _, _ = make_service()
    audio = np.concatenate([quiet(2), tone(1.5, 0.05), quiet(2)])
    for i in range(0, audio.size, 777):
        service.feed_samples(audio[i:i + 777])
    assert service.sent == 1


def test_service_drops_empty_transcriptions():
    service, notes, errors = make_service(transcriber=FakeTranscriber("  "))
    service.feed_samples(np.concatenate([quiet(2), tone(1.5, 0.05), quiet(2)]))
    assert service.sent == 0 and notes == [] and errors == []


def test_service_survives_transcriber_and_repository_failures():
    service, _, errors = make_service(transcriber=FakeTranscriber(fail=True))
    service.feed_samples(np.concatenate([quiet(2), tone(1.5, 0.05), quiet(2)]))
    assert service.sent == 0 and len(errors) == 1
    repo = FakeRepo()
    repo.fail = RepositoryError("réseau")
    service, _, errors = make_service(repo)
    service.feed_samples(np.concatenate([quiet(2), tone(1.5, 0.05), quiet(2)]))
    assert service.sent == 0 and isinstance(errors[0], RepositoryError)


def test_service_rate_limit():
    clock = {"t": 0.0}
    service, _, _ = make_service(monotonic=lambda: clock["t"])
    burst = np.concatenate([np.concatenate([tone(1.0, 0.05), quiet(1.2)]) for _ in range(MAX_NOTES_PER_MINUTE + 5)])
    service.feed_samples(np.concatenate([quiet(2), burst]))
    assert service.sent == MAX_NOTES_PER_MINUTE


def test_service_run_loop_stops():
    service, _, _ = make_service()
    source, stop = queue.Queue(), threading.Event()
    thread = threading.Thread(target=service.run, args=(source, stop))
    thread.start()
    source.put(np.concatenate([quiet(2), tone(1.5, 0.05), quiet(2)]))
    deadline = time.monotonic() + 5
    while service.sent == 0 and time.monotonic() < deadline:
        time.sleep(0.05)
    stop.set()
    thread.join(2)
    assert service.sent == 1 and not thread.is_alive()


# ---- hub audio ------------------------------------------------------------
class FakeStream:
    def __init__(self, callback):
        self.callback, self.started, self.closed = callback, False, False

    def start(self):
        self.started = True

    def stop(self):
        pass

    def close(self):
        self.closed = True


def test_hub_capture_returns_latest_window_and_feeds_subscribers():
    holder = {}
    hub = AudioHub(None, 1000, stream_factory=lambda cb: holder.setdefault("s", FakeStream(cb)))
    source = hub.subscribe()
    hub.start()
    cb = holder["s"].callback
    for value in (0.1, 0.2, 0.3):
        cb(np.full((500, 1), value, dtype=np.float32))
    window = hub.capture(1000, 1000)
    assert window.size == 1000 and window[-1] == pytest.approx(0.3) and window[0] == pytest.approx(0.2)
    assert source.qsize() == 3
    hub.close()
    assert holder["s"].closed


def test_hub_capture_times_out_without_audio():
    hub = AudioHub(None, 1000, stream_factory=lambda cb: FakeStream(cb))
    hub.start()
    started = time.monotonic()
    with pytest.raises(MicrophoneError):
        hub._cond.wait_for = lambda predicate, timeout: False  # évite d'attendre 4 s
        hub.capture(1000, 1000)
    assert time.monotonic() - started < 2


def test_hub_start_failure_is_a_microphone_error():
    def broken(cb):
        raise OSError("périphérique occupé")

    with pytest.raises(MicrophoneError):
        AudioHub(None, 1000, stream_factory=broken).start()


# ---- transcripteur : rééchantillonnage, téléchargement du modèle ---------------
def test_resample_and_pcm():
    audio = tone(1.0, 0.5)
    out = tr.resample(np.repeat(audio, 3), 48000)
    assert abs(out.size - RATE) <= 1
    pcm = tr.to_pcm16(np.array([0.0, 1.0, -1.0, 2.0], dtype=np.float32))
    assert np.frombuffer(pcm, dtype="<i2").tolist() == [0, 32767, -32767, 32767]


def build_model_zip(path: Path, bad_member=None, padding=11 * 1024 * 1024):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr(f"{tr.MODEL_NAME}/am/final.mdl", b"0" * padding)
        archive.writestr(f"{tr.MODEL_NAME}/conf/model.conf", b"x")
        if bad_member:
            archive.writestr(bad_member, b"evil")


def opener_for(zip_path):
    def opener(request, timeout=0):
        return open(zip_path, "rb")
    return opener


def test_ensure_model_downloads_once(tmp_path):
    archive = tmp_path / "model.zip"
    build_model_zip(archive)
    models = tmp_path / "models"
    messages = []
    target = tr.ensure_model(models, messages.append, opener=opener_for(archive))
    assert tr.model_is_installed(target) and any("Téléchargement" in m for m in messages)
    messages.clear()
    assert tr.ensure_model(models, messages.append, opener=lambda *a, **k: pytest.fail("pas de 2e téléchargement")) == target
    assert messages == []


def test_ensure_model_rejects_bad_downloads(tmp_path):
    small = tmp_path / "small.zip"
    build_model_zip(small, padding=10)
    with pytest.raises(tr.VoiceUnavailable):
        tr.ensure_model(tmp_path / "m1", lambda m: None, opener=opener_for(small))
    evil = tmp_path / "evil.zip"
    build_model_zip(evil, bad_member="../../evil.txt")
    with pytest.raises(tr.VoiceUnavailable):
        tr.ensure_model(tmp_path / "m2", lambda m: None, opener=opener_for(evil))
    assert not (tmp_path / "evil.txt").exists()

    def offline(*a, **k):
        raise OSError("réseau coupé")

    with pytest.raises(tr.VoiceUnavailable):
        tr.ensure_model(tmp_path / "m3", lambda m: None, opener=offline)


# ---- dépôts ----------------------------------------------------------------
class FakeSession:
    def __init__(self, rows=()):
        self.prepared, self.executed, self.rows, self.fail = [], [], rows, False

    def prepare(self, cql):
        self.prepared.append(cql)
        return cql

    def execute(self, statement, params=()):
        if self.fail:
            raise RuntimeError("timeout")
        self.executed.append((statement, params))
        return self.rows


def test_cassandra_repo_writes_by_partition_key():
    session = FakeSession()
    repo = CassandraVoiceNoteRepository(session, clock=lambda: NOW)
    saved = repo.save_voice_note(VoiceNote("pc-1", "PC", NOW, 1200, "bonjour"))
    assert saved.received_at == NOW
    statement, params = session.executed[0]
    assert "voice_notes_by_sensor_day" in statement and params[0] == "pc-1" and params[1] == date(2026, 11, 29)
    assert "ALLOW FILTERING" not in " ".join(session.prepared)
    session.fail = True
    with pytest.raises(RepositoryError):
        repo.save_voice_note(VoiceNote("pc-1", "PC", NOW, 1200, "bonjour"))


def test_cassandra_repo_reads_back_notes():
    row = SimpleNamespace(sensor_id="pc-1", measured_at=datetime(2026, 11, 29, 12, 0), hostname="PC",
                          note_id=VoiceNote("a", "b", NOW, 1, "x").note_id, transcript="salut", duration_ms=900,
                          language="fr", confidence=0.8, received_at=datetime(2026, 11, 29, 12, 0, 1))
    repo = CassandraVoiceNoteRepository(FakeSession(rows=[row]))
    notes = repo.get_sensor_day_notes("pc-1", date(2026, 11, 29))
    assert notes[0].text == "salut" and notes[0].measured_at.tzinfo is not None


def test_http_repo_roundtrip_and_auth_error():
    with FakeApi() as api:
        api_notes = []
        original = api._server.RequestHandlerClass.do_POST

        def do_post(self):
            if self.path == "/api/v1/voice-notes":
                import json
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length))
                if self.headers.get("x-api-key") != api.valid_key:
                    return self._send(401, {"detail": "no"})
                api_notes.append(payload)
                return self._send(200, {"status": "success", "note_id": payload["note_id"],
                                        "received_at": NOW.isoformat()})
            return original(self)

        api._server.RequestHandlerClass.do_POST = do_post
        saved = HttpVoiceNoteRepository(api.url, "cle-test").save_voice_note(VoiceNote("pc", "PC", NOW, 900, "salut"))
        assert saved.received_at == NOW and api_notes[0]["text"] == "salut" and "audio" not in api_notes[0]
        with pytest.raises(ApiAuthError):
            HttpVoiceNoteRepository(api.url, "fausse").save_voice_note(VoiceNote("pc", "PC", NOW, 900, "salut"))


# ---- route FastAPI -----------------------------------------------------------
def make_client(session, keys="k1,k2"):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi import FastAPI, Header, HTTPException
    from fastapi.testclient import TestClient

    from src.presentation.voice_notes_api import build_voice_router

    def verify(x_api_key: str = Header(default="")):
        if x_api_key not in keys.split(","):
            raise HTTPException(status_code=401, detail="Clé d'accès invalide.")

    app = FastAPI()
    app.include_router(build_voice_router(lambda: session, verify))
    return TestClient(app)


PAYLOAD = {"sensor_id": "pc-1", "hostname": "PC", "measured_at": "2026-11-29T12:00:00+00:00",
           "note_id": "11111111-1111-1111-1111-111111111111", "text": "bonjour", "duration_ms": 900}


def test_api_route_requires_key_and_validates():
    session = FakeSession()
    client = make_client(session)
    assert client.post("/api/v1/voice-notes", json=PAYLOAD).status_code == 401
    assert client.post("/api/v1/voice-notes", json=PAYLOAD, headers={"x-api-key": "zz"}).status_code == 401
    assert session.executed == []
    ok = client.post("/api/v1/voice-notes", json=PAYLOAD, headers={"x-api-key": "k2"})
    assert ok.status_code == 200 and ok.json()["status"] == "success" and len(session.executed) == 1
    for bad in ({"text": ""}, {"text": "x" * 501}, {"duration_ms": 0}, {"confidence": 3}):
        assert client.post("/api/v1/voice-notes", json={**PAYLOAD, **bad}, headers={"x-api-key": "k1"}).status_code == 422


def test_api_route_unavailable_database_and_failures():
    assert make_client(None).post("/api/v1/voice-notes", json=PAYLOAD, headers={"x-api-key": "k1"}).status_code == 503
    session = FakeSession()
    session.fail = True
    response = make_client(session).post("/api/v1/voice-notes", json=PAYLOAD, headers={"x-api-key": "k1"})
    assert response.status_code == 500 and "timeout" not in response.text


# ---- extrait audio (--voice-audio) ------------------------------------------------
import base64
import io
import wave


def wav_of(seconds=1.0):
    from src.application.services.voice_note_service import to_wav
    return to_wav(tone(seconds, 0.1), RATE)


def test_to_wav_is_a_valid_small_wav():
    data = wav_of(2.0)
    with wave.open(io.BytesIO(data)) as wav:
        assert wav.getnchannels() == 1 and wav.getsampwidth() == 2 and wav.getframerate() == 16000
        assert abs(wav.getnframes() - 32000) <= 1
    assert len(data) < 70_000


def test_voice_note_audio_validation():
    base = dict(sensor_id="s", hostname="h", measured_at=NOW, duration_ms=1000, text="ok")
    assert VoiceNote(**base, audio_wav=wav_of()).audio_wav.startswith(b"RIFF")
    with pytest.raises(ValueError):
        VoiceNote(**base, audio_wav=b"pas un wav")
    with pytest.raises(ValueError):
        VoiceNote(**base, audio_wav=b"RIFF0000WAVE" + b"0" * 500_000)
    assert "RIFF" not in repr(VoiceNote(**base, audio_wav=wav_of()))


def test_service_with_audio_sends_a_bounded_wav():
    repo = FakeRepo()
    service, notes, _ = make_service(repo, store_audio=True)
    service.feed_samples(np.concatenate([quiet(2), tone(1.5, 0.05), quiet(2)]))
    assert service.sent == 1 and repo.notes[0].audio_wav
    # une longue parole est découpée : jamais plus de ~12 s d'audio (fichier <= 450 Ko)
    repo2 = FakeRepo()
    service2, _, errors = make_service(repo2, store_audio=True)
    service2.feed_samples(np.concatenate([quiet(2), tone(30, 0.05), quiet(2)]))
    assert errors == [] and repo2.notes and all(len(n.audio_wav) <= 450_000 for n in repo2.notes)


def test_cassandra_repo_writes_audio_first_in_its_own_partition():
    session = FakeSession()
    repo = CassandraVoiceNoteRepository(session, clock=lambda: NOW)
    note = VoiceNote("pc-1", "PC", NOW, 1200, "bonjour", audio_wav=wav_of())
    repo.save_voice_note(note)
    assert [("voice_audio_by_note" in str(st)) for st, _ in session.executed] == [True, False]
    assert session.executed[0][1][0] == note.note_id and session.executed[0][1][-1] == note.audio_wav
    session.rows = [SimpleNamespace(audio=bytearray(b"RIFFxxxxWAVE"))]
    assert repo.get_audio(note.note_id) == b"RIFFxxxxWAVE"
    session.rows = []
    assert repo.get_audio(note.note_id) is None


def test_http_repo_sends_audio_as_base64():
    with FakeApi() as api:
        seen = []
        original = api._server.RequestHandlerClass.do_POST

        def do_post(self):
            if self.path == "/api/v1/voice-notes":
                import json
                payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                seen.append(payload)
                return self._send(200, {"status": "success", "note_id": payload["note_id"], "received_at": NOW.isoformat()})
            return original(self)

        api._server.RequestHandlerClass.do_POST = do_post
        HttpVoiceNoteRepository(api.url, "cle-test").save_voice_note(
            VoiceNote("pc", "PC", NOW, 900, "salut", audio_wav=wav_of()))
    assert base64.b64decode(seen[0]["audio_b64"]).startswith(b"RIFF") and seen[0]["audio_format"] == "wav"


def test_api_route_stores_audio_and_rejects_bad_audio():
    session = FakeSession()
    client = make_client(session)
    good = {**PAYLOAD, "audio_b64": base64.b64encode(wav_of()).decode()}
    ok = client.post("/api/v1/voice-notes", json=good, headers={"x-api-key": "k1"})
    assert ok.status_code == 200 and ok.json()["audio_stored"] is True
    assert len(session.executed) == 2 and "voice_audio_by_note" in session.executed[0][0]  # audio d'abord
    for bad in ({"audio_b64": "%%%pas-du-base64"}, {"audio_b64": base64.b64encode(b"MZ binaire").decode()},
                {"audio_b64": base64.b64encode(b"RIFF0000WAVE" + b"0" * 460_000).decode()},
                {"audio_format": "exe"}):
        session2 = FakeSession()
        response = make_client(session2).post("/api/v1/voice-notes", json={**PAYLOAD, **bad}, headers={"x-api-key": "k1"})
        assert response.status_code == 422 and session2.executed == []
    assert make_client(FakeSession()).post("/api/v1/voice-notes", json=PAYLOAD, headers={"x-api-key": "k1"}).json()["audio_stored"] is False


def test_bridge_serves_audio_and_rejects_bad_ids():
    from src.presentation.grafana_bridge import find_voice_audio

    note_id = VoiceNote("a", "b", NOW, 1, "x").note_id

    class Voice:
        def get_audio(self, nid):
            return b"RIFFxxxxWAVE" if nid == note_id else None

    assert find_voice_audio(Voice(), str(note_id)) == b"RIFFxxxxWAVE"
    assert find_voice_audio(Voice(), "11111111-1111-1111-1111-111111111111") is None
    assert find_voice_audio(None, str(note_id)) is None
    with pytest.raises(ValueError):
        find_voice_audio(Voice(), "../../etc/passwd")


def test_debug_messages_explain_what_happens():
    messages = []
    service, notes, _ = make_service(transcriber=FakeTranscriber("  "), on_debug=messages.append)
    service.feed_samples(np.concatenate([quiet(2), tone(1.5, 0.05), quiet(2)]))
    assert any("parole détectée" in m for m in messages) and any("aucun mot reconnu" in m for m in messages)
    assert notes == []
    silent, _, _ = make_service()  # sans on_debug : aucun effet
    silent.feed_samples(np.concatenate([quiet(2), tone(1.5, 0.05), quiet(2)]))
    assert silent.sent == 1


def test_normalize_amplifies_quiet_voice_but_never_attenuates():
    import numpy as np
    from src.capture.transcriber import normalize
    quiet = np.array([0.0, 0.01, -0.01, 0.005])
    assert abs(np.max(np.abs(normalize(quiet))) - 0.5) < 1e-9
    loud = np.array([0.0, 0.9, -0.9])
    assert np.array_equal(normalize(loud), loud)
    silence = np.zeros(4)
    assert np.array_equal(normalize(silence), silence)
    assert np.max(np.abs(normalize(np.array([1e-4, -1e-4])))) <= 1e-4 * 60 + 1e-12
