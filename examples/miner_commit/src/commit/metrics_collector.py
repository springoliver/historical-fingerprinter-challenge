import logging
import re
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)

Extractor = Callable[[dict[str, Any], dict[str, Any]], None]

_GPU_NOISE = re.compile(r"[^a-z0-9]+")


def _as_dict(node: Any) -> dict[str, Any]:
    return node if isinstance(node, dict) else {}


def _as_list(node: Any) -> list:
    return node if isinstance(node, list) else []


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip().lower()
    return text or None


def _clean_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _clean_hash(value: Any, limit: int = 64) -> str | None:
    text = _clean_text(value)
    return text[:limit] if text else None


def _normalize_gpu(value: Any) -> str | None:
    text = _clean_text(value)
    if not text:
        return None
    compact = _GPU_NOISE.sub("", text)
    return compact[:48] if compact else None


def _bucket_screen(w: int | None, h: int | None) -> str | None:
    if w is None or h is None:
        return None
    bw = int(round(w / 40.0) * 40)
    bh = int(round(h / 40.0) * 40)
    return f"{bw}x{bh}"


def _flag_active(value: Any, expected: str) -> int | None:
    if value is None or value == "":
        return None
    return int(str(value).strip().lower() == expected)


def _pull_hash_block(
    source: dict[str, Any], block_name: str, dest_key: str, out: dict[str, Any]
) -> None:
    block = _as_dict(source.get(block_name))
    digest = _clean_hash(block.get("$hash"))
    if digest:
        out[dest_key] = digest


def _extract_navigator(raw: dict[str, Any], out: dict[str, Any]) -> None:
    nav = _as_dict(raw.get("navigator"))
    if not nav:
        return

    for src_key, dst_key, caster in (
        ("platform", "platform", _clean_text),
        ("vendor", "vendor", _clean_text),
        ("oscpu", "os_cpu", _clean_text),
        ("language", "languages", _clean_text),
    ):
        val = caster(nav.get(src_key))
        if val is not None:
            out[dst_key] = val

    touch = _clean_int(nav.get("maxTouchPoints"))
    if touch is not None:
        out["max_touch_points"] = touch

    memory = _clean_int(nav.get("deviceMemory"))
    if memory is not None:
        out["device_memory"] = memory

    plugin_list = _as_list(nav.get("plugins"))
    out["plugins_count"] = len(plugin_list) if plugin_list else 0


def _extract_worker(raw: dict[str, Any], out: dict[str, Any]) -> None:
    worker = _as_dict(raw.get("workerScope"))
    nav = _as_dict(raw.get("navigator"))
    cores = _clean_int(worker.get("hardwareConcurrency"))
    if cores is None:
        cores = _clean_int(nav.get("hardwareConcurrency"))
    if cores is not None:
        out["hardware_concurrency"] = cores


def _extract_screen(raw: dict[str, Any], out: dict[str, Any]) -> None:
    screen = _as_dict(raw.get("screen"))
    if not screen:
        return

    w, h = _clean_int(screen.get("width")), _clean_int(screen.get("height"))
    bucketed = _bucket_screen(w, h)
    if bucketed:
        out["screen_res"] = bucketed

    depth = _clean_int(screen.get("colorDepth"))
    if depth is not None:
        out["color_depth"] = depth


def _extract_signal_hashes(raw: dict[str, Any], out: dict[str, Any]) -> None:
    mapping = (
        ("maths", "math_sig"),
        ("features", "feature_sig"),
        ("clientRects", "screen_frame_sig"),
        ("svg", "vendor_flavors_sig"),
        ("offlineAudioContext", "audio_sig"),
    )
    for src, dst in mapping:
        _pull_hash_block(raw, src, dst, out)

    resistance = _as_dict(raw.get("resistance"))
    engine = _clean_text(resistance.get("engine"))
    if engine:
        out["resistance_engine"] = engine

    fonts = _as_dict(raw.get("fonts"))
    font_hash = _clean_hash(fonts.get("$hash"))
    if font_hash:
        out["fonts_sig"] = font_hash
    psum = fonts.get("pixelSizeSystemSum")
    if psum is not None:
        out["font_preferences"] = str(psum).strip()


def _extract_css(raw: dict[str, Any], out: dict[str, Any]) -> None:
    css_root = _as_dict(raw.get("cssMedia"))
    css = css_root.get("matchMediaCSS")
    if not isinstance(css, dict):
        return

    gamut = _clean_text(css.get("color-gamut"))
    if gamut:
        out["color_gamut"] = gamut

    for css_key, out_key, truth in (
        ("forced-colors", "forced_colors", "active"),
        ("prefers-reduced-motion", "reduced_motion", "reduce"),
        ("inverted-colors", "inverted_colors", "inverted"),
    ):
        flag = _flag_active(css.get(css_key), truth)
        if flag is not None:
            out[out_key] = flag

    mono = _clean_int(css.get("monochrome"))
    if mono is not None:
        out["monochrome"] = mono


def _extract_webgl(raw: dict[str, Any], out: dict[str, Any]) -> None:
    params = _as_dict(_as_dict(raw.get("canvasWebgl")).get("parameters"))
    if not params:
        return

    renderer = _normalize_gpu(params.get("UNMASKED_RENDERER_WEBGL"))
    if renderer:
        out["gpu_sig"] = renderer

    gl_vendor = _clean_text(params.get("UNMASKED_VENDOR_WEBGL"))
    if gl_vendor:
        out["gpu_vendor"] = gl_vendor


def _extract_canvas(raw: dict[str, Any], out: dict[str, Any]) -> None:
    canv = _as_dict(raw.get("canvas2d"))
    if not canv:
        return

    geom = _clean_hash(canv.get("$hash"), 100)
    if geom:
        out["canvas_geometry"] = geom

    emojis = _as_list(canv.get("emojiSet"))
    if emojis:
        out["canvas_text"] = f"emojis:{len(emojis)}"


def _extract_timezone(raw: dict[str, Any], out: dict[str, Any]) -> None:
    tz = _as_dict(raw.get("timezone"))
    if not tz:
        return
    zone = _clean_text(tz.get("zone")) or _clean_text(tz.get("location"))
    if zone:
        out["timezone"] = zone


def _extract_arch(raw: dict[str, Any], out: dict[str, Any]) -> None:
    arch = _clean_text(raw.get("architecture"))
    if arch:
        out["architecture"] = arch


_EXTRACTORS: tuple[Extractor, ...] = (
    _extract_navigator,
    _extract_worker,
    _extract_screen,
    _extract_signal_hashes,
    _extract_css,
    _extract_webgl,
    _extract_canvas,
    _extract_timezone,
    _extract_arch,
)


def preprocess_metrics(raw_metrics: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw_metrics, dict):
        return {}

    collected: dict[str, Any] = {}
    for step in _EXTRACTORS:
        try:
            step(raw_metrics, collected)
        except Exception as err:
            logger.debug("extractor %s failed: %s", step.__name__, err)

    return {k: v for k, v in collected.items() if v is not None and v != ""}


__all__ = ["preprocess_metrics"]
