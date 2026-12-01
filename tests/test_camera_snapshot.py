"""Caméras Tapo : capture RTSP → JPEG, cache, image simulée (v6.34)."""

from fractions import Fraction

import av
import numpy as np
import pytest

from core.config.config_loader import CamerasConfig
from core.hardware import camera_snapshot as cs

JPEG = b"\xff\xd8\xff"


def _cfg(**kw):
    base = dict(
        enabled=True,
        user="serge",
        password="s3cr/t@",
        ciel_host="10.0.0.53",
        cimier_host="10.0.0.54",
        acces_host="10.0.0.58",
        refresh_s=3.0,
    )
    base.update(kw)
    return CamerasConfig(**base)


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_rtsp_url_echappe_les_identifiants_et_choisit_le_flux():
    cfg = _cfg()
    assert cs.rtsp_url(cfg, "ciel", hd=False) == ("rtsp://serge:s3cr%2Ft%40@10.0.0.53:554/stream2")
    assert cs.rtsp_url(cfg, "cimier", hd=True).endswith("@10.0.0.54:554/stream1")
    assert cs.rtsp_url(cfg, "acces", hd=False).endswith("@10.0.0.58:554/stream2")


def test_cache_resert_l_image_sous_refresh_s():
    clock = FakeClock()
    calls = []

    def capture(url, timeout_s):
        calls.append(url)
        return JPEG + bytes([len(calls)])

    cams = cs.CameraSnapshots(capture=capture, clock=clock)
    first = cams.get(_cfg(), "ciel", hd=False, simulated=False)
    clock.t += 2.9
    assert cams.get(_cfg(), "ciel", hd=False, simulated=False) == first
    assert len(calls) == 1
    clock.t += 0.2
    assert cams.get(_cfg(), "ciel", hd=False, simulated=False) != first
    assert len(calls) == 2


def test_cache_separe_camera_et_flux():
    calls = []
    cams = cs.CameraSnapshots(capture=lambda url, t: calls.append(url) or JPEG, clock=FakeClock())
    cams.get(_cfg(), "ciel", hd=False, simulated=False)
    cams.get(_cfg(), "ciel", hd=True, simulated=False)
    cams.get(_cfg(), "cimier", hd=False, simulated=False)
    assert len(calls) == 3


def test_echec_mis_en_cache_aussi():
    clock = FakeClock()
    calls = []

    def capture(url, timeout_s):
        calls.append(url)
        raise cs.CameraError("Ciel injoignable")

    cams = cs.CameraSnapshots(capture=capture, clock=clock)
    for _ in range(2):
        with pytest.raises(cs.CameraError):
            cams.get(_cfg(), "ciel", hd=False, simulated=False)
    assert len(calls) == 1


def test_camera_inconnue():
    with pytest.raises(KeyError):
        cs.CameraSnapshots().get(_cfg(), "garage", hd=False, simulated=False)


@pytest.mark.parametrize(
    "kw, msg",
    [
        ({"enabled": False}, "désactivées"),
        ({"ciel_host": ""}, "adresse"),
        ({"user": ""}, "compte caméra"),
    ],
)
def test_camera_non_configuree(kw, msg):
    with pytest.raises(cs.CameraError, match=msg):
        cs.CameraSnapshots().get(_cfg(**kw), "ciel", hd=False, simulated=False)


def test_simulation_ignore_la_config_et_rend_un_jpeg():
    cams = cs.CameraSnapshots(capture=lambda *a: pytest.fail("pas de RTSP en simulation"))
    for cam in ("ciel", "cimier", "acces"):
        img = cams.get(CamerasConfig(), cam, hd=False, simulated=True)
        assert img.startswith(JPEG)


def test_capture_rtsp_decode_une_vraie_video(tmp_path):
    """La capture réelle (PyAV) appliquée à un petit MP4 H.264 produit un JPEG."""
    path = tmp_path / "clip.mp4"
    with av.open(str(path), "w") as out:
        stream = out.add_stream("libx264", rate=10)
        stream.width, stream.height, stream.pix_fmt = 320, 180, "yuv420p"
        for i in range(10):
            arr = np.full((180, 320, 3), i * 20, np.uint8)
            frame = av.VideoFrame.from_ndarray(arr, format="rgb24")
            frame.pts, frame.time_base = i, Fraction(1, 10)
            for pkt in stream.encode(frame):
                out.mux(pkt)
        for pkt in stream.encode():
            out.mux(pkt)
    assert cs.capture_rtsp(str(path), timeout_s=5).startswith(JPEG)


def test_erreur_rtsp_ne_divulgue_pas_le_mot_de_passe():
    url = "rtsp://serge:topsecret@127.0.0.1:1/stream2"
    with pytest.raises(cs.CameraError) as exc:
        cs.capture_rtsp(url, timeout_s=2)
    assert "topsecret" not in str(exc.value)
    assert "serge" not in str(exc.value)
