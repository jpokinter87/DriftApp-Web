"""Caméras Tapo du dashboard : une image JPEG capturée à la demande (v6.34).

Le navigateur ne lit pas le RTSP : Django ouvre le flux de la caméra (PyAV,
RTSP sur TCP), décode la première image-clé, l'encode en JPEG et referme.
Une image est resservie tant qu'elle a moins de ``refresh_s`` : deux
navigateurs (kiosque + remote) ne doublent pas les connexions à la caméra.

Flux Tapo : ``/stream2`` (≈ 640×360) pour la vignette, ``/stream1`` (HD)
pour le plein écran. Identifiants : le « compte caméra » de l'appli Tapo.
"""

import logging
import threading
import time
from fractions import Fraction
from urllib.parse import quote

from core.config.config_loader import CamerasConfig

logger = logging.getLogger(__name__)

CAMERAS = {"ciel": "Ciel", "cimier": "Cimier", "acces": "Accès"}


class CameraError(Exception):
    """Image indisponible ; le message est affichable et ne contient aucun identifiant."""


def rtsp_url(cfg: CamerasConfig, cam_id: str, hd: bool) -> str:
    host = getattr(cfg, f"{cam_id}_host")
    cred = f"{quote(cfg.user, safe='')}:{quote(cfg.password, safe='')}"
    return f"rtsp://{cred}@{host}:{cfg.rtsp_port}/{'stream1' if hd else 'stream2'}"


def _encode_jpeg(frame) -> bytes:
    import av

    enc = av.CodecContext.create("mjpeg", "w")
    enc.width, enc.height = frame.width, frame.height
    enc.pix_fmt = "yuvj420p"
    enc.time_base = Fraction(1, 1)
    packets = enc.encode(frame.reformat(format="yuvj420p"))
    return bytes(packets[0])


def capture_rtsp(url: str, timeout_s: float) -> bytes:
    """Première image-clé du flux, en JPEG. CameraError en cas d'échec."""
    try:
        import av

        deadline = time.monotonic() + timeout_s
        with av.open(
            url, options={"rtsp_transport": "tcp"}, timeout=(timeout_s, timeout_s)
        ) as container:
            stream = container.streams.video[0]
            stream.codec_context.skip_frame = "NONKEY"
            for packet in container.demux(stream):
                if time.monotonic() > deadline:
                    raise CameraError("délai dépassé")
                for frame in packet.decode():
                    return _encode_jpeg(frame)
    except CameraError:
        raise
    except Exception as exc:
        # Les erreurs PyAV recopient l'URL, identifiants compris : on ne garde que la cause.
        cause = getattr(exc, "strerror", None) or type(exc).__name__
        raise CameraError(f"injoignable ({cause})") from None
    raise CameraError("aucune image dans le flux")


def simulated_jpeg(cam_id: str, now: float) -> bytes:
    """Image de dev (pas de caméra) : ciel étoilé, cimier ou porte, barre des secondes en bas."""
    import av
    import numpy as np

    h, w = 360, 640
    if cam_id == "ciel":
        img = np.zeros((h, w, 3), np.uint8)
        img[:] = (8, 12, 32)
        rng = np.random.default_rng(42)
        ys, xs = rng.integers(0, h - 12, 120), rng.integers(0, w, 120)
        img[ys, xs] = 230
    elif cam_id == "cimier":
        img = np.full((h, w, 3), 45, np.uint8)
        img[90:270, 200:440] = (150, 150, 140)  # ouverture du cimier
    else:
        img = np.full((h, w, 3), 60, np.uint8)
        img[60:330, 260:380] = (110, 80, 50)  # porte d'entrée
    img[h - 8 :, : int(w * (now % 60) / 60)] = (0, 210, 106)

    return _encode_jpeg(av.VideoFrame.from_ndarray(img, format="rgb24"))


class CameraSnapshots:
    """Cache des images par (caméra, flux), un verrou chacun."""

    def __init__(self, capture=capture_rtsp, clock=time.monotonic):
        self._capture = capture
        self._clock = clock
        self._lock = threading.Lock()
        self._locks: dict[tuple, threading.Lock] = {}
        self._cache: dict[tuple, tuple[float, bytes | CameraError]] = {}

    def get(self, cfg: CamerasConfig, cam_id: str, hd: bool, simulated: bool) -> bytes:
        label = CAMERAS[cam_id]  # KeyError : caméra inconnue
        key = (cam_id, hd)
        with self._lock:
            lock = self._locks.setdefault(key, threading.Lock())
        with lock:
            cached = self._cache.get(key)
            if cached and self._clock() - cached[0] < cfg.refresh_s:
                result = cached[1]
            else:
                result = self._produce(cfg, cam_id, label, hd, simulated)
                self._cache[key] = (self._clock(), result)
        if isinstance(result, CameraError):
            raise result
        return result

    def _produce(self, cfg, cam_id, label, hd, simulated):
        if simulated:
            return simulated_jpeg(cam_id, time.time())
        if not cfg.enabled:
            return CameraError("Caméras désactivées (cameras.enabled, page Configuration)")
        if not getattr(cfg, f"{cam_id}_host"):
            return CameraError(f"{label} : pas d'adresse (cameras.{cam_id}_host)")
        if not cfg.user:
            return CameraError(f"{label} : compte caméra non saisi (cameras.user)")
        try:
            return self._capture(rtsp_url(cfg, cam_id, hd), cfg.timeout_s)
        except CameraError as exc:
            logger.warning("camera_snapshot %s : %s", cam_id, exc)
            return CameraError(f"{label} {exc}")
