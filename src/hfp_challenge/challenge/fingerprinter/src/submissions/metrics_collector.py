import logging
from typing import Any

logger = logging.getLogger(__name__)


def _extract_navigator(nav: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if not isinstance(nav, dict):
        return result
    if nav.get("platform"):
        result["platform"] = str(nav["platform"]).lower().strip()
    if nav.get("vendor"):
        result["vendor"] = str(nav["vendor"]).lower().strip()
    if nav.get("maxTouchPoints") is not None:
        result["max_touch_points"] = nav["maxTouchPoints"]
    if nav.get("deviceMemory") is not None:
        result["device_memory"] = nav["deviceMemory"]
    plugins = nav.get("plugins")
    if isinstance(plugins, list):
        result["plugins_count"] = len(plugins)
    if nav.get("oscpu"):
        result["os_cpu"] = str(nav["oscpu"]).lower().strip()
    lang = nav.get("language")
    if lang:
        result["languages"] = str(lang).lower().strip()
    return result


def _extract_screen(screen: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if not isinstance(screen, dict):
        return result
    w = screen.get("width")
    h = screen.get("height")
    if w is not None and h is not None:
        result["screen_resolution"] = f"{w}x{h}"
    cd = screen.get("colorDepth")
    if cd is not None:
        result["color_depth"] = cd
    return result


def _extract_css_media(css_media: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if not isinstance(css_media, dict):
        return result
    cg = css_media.get("color-gamut")
    if cg:
        result["color_gamut"] = str(cg).lower().strip()
    fc = css_media.get("forced-colors")
    if fc is not None:
        result["forced_colors"] = int(str(fc).lower() == "active")
    rm = css_media.get("prefers-reduced-motion")
    if rm is not None:
        result["reduced_motion"] = int(str(rm).lower() == "reduce")
    ic = css_media.get("inverted-colors")
    if ic is not None:
        result["inverted_colors"] = int(str(ic).lower() == "inverted")
    mono = css_media.get("monochrome")
    if mono not in (None, ""):
        try:
            result["monochrome"] = int(mono)
        except (TypeError, ValueError):
            pass
    return result


def _extract_hashes(raw: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    maths = raw.get("maths") or {}
    if isinstance(maths, dict) and maths.get("$hash"):
        result["math_signature"] = str(maths["$hash"]).lower().strip()
    features = raw.get("features") or {}
    if isinstance(features, dict) and features.get("$hash"):
        result["features_hash"] = str(features["$hash"]).lower().strip()
    resistance = raw.get("resistance") or {}
    if isinstance(resistance, dict) and resistance.get("engine"):
        result["resistance_engine"] = str(resistance["engine"]).lower().strip()
    fonts_data = raw.get("fonts") or {}
    if isinstance(fonts_data, dict):
        fh = fonts_data.get("$hash")
        if fh:
            result["fonts"] = str(fh).lower().strip()
        psum = fonts_data.get("pixelSizeSystemSum")
        if psum is not None:
            result["font_preferences"] = str(psum).strip()
    client_rects = raw.get("clientRects") or {}
    if isinstance(client_rects, dict) and client_rects.get("$hash"):
        result["screen_frame"] = str(client_rects["$hash"]).lower().strip()
    svg = raw.get("svg") or {}
    if isinstance(svg, dict) and svg.get("$hash"):
        result["vendor_flavors"] = str(svg["$hash"]).lower().strip()
    audio = raw.get("offlineAudioContext") or {}
    if isinstance(audio, dict) and audio.get("$hash"):
        result["audio_hash"] = str(audio["$hash"]).lower().strip()
    return result


def _extract_gpu(webgl: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if not isinstance(webgl, dict):
        return result
    params = webgl.get("parameters") or {}
    if not isinstance(params, dict):
        return result
    r = params.get("UNMASKED_RENDERER_WEBGL")
    if r:
        result["gpu_renderer"] = str(r).lower().strip()
    v = params.get("UNMASKED_VENDOR_WEBGL")
    if v:
        result["gpu_vendor"] = str(v).lower().strip()
    return result


def _extract_canvas(canvas2d: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if not isinstance(canvas2d, dict):
        return result
    ch = canvas2d.get("$hash")
    if ch:
        result["canvas_geometry"] = str(ch).lower()[:100]
    emoji_set = canvas2d.get("emojiSet") or []
    if emoji_set and isinstance(emoji_set, list):
        result["canvas_text"] = f"emojis:{len(emoji_set)}"
    return result


def preprocess_metrics(raw_metrics: dict[str, Any]) -> dict[str, Any]:
    payload: dict[str, Any] = {}

    payload.update(_extract_navigator(raw_metrics.get("navigator") or {}))

    worker = raw_metrics.get("workerScope") or {}
    if isinstance(worker, dict) and worker.get("hardwareConcurrency") is not None:
        payload["hardware_concurrency"] = worker["hardwareConcurrency"]
    elif payload.get("hardware_concurrency") is None:
        nav = raw_metrics.get("navigator") or {}
        if isinstance(nav, dict) and nav.get("hardwareConcurrency") is not None:
            payload["hardware_concurrency"] = nav["hardwareConcurrency"]

    payload.update(_extract_screen(raw_metrics.get("screen") or {}))
    payload.update(_extract_hashes(raw_metrics))
    css_media = (raw_metrics.get("cssMedia") or {}).get("matchMediaCSS") or {}
    payload.update(_extract_css_media(css_media))
    payload.update(_extract_gpu(raw_metrics.get("canvasWebgl") or {}))
    payload.update(_extract_canvas(raw_metrics.get("canvas2d") or {}))

    tz = raw_metrics.get("timezone") or {}
    if isinstance(tz, dict):
        zone = tz.get("zone") or tz.get("location")
        if zone:
            payload["timezone"] = str(zone).lower().strip()

    arch = raw_metrics.get("architecture")
    if arch:
        payload["architecture"] = str(arch)

    payload = {k: v for k, v in payload.items() if v is not None and v != ""}
    return payload


__all__ = ["preprocess_metrics"]
