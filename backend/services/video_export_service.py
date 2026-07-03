"""Build a bundled-FFmpeg command from the editor project state."""

import os
from dataclasses import dataclass
from typing import List

from backend.config import APP_ROOT
from backend.services.subtitle_service import generate_styled_ass
from backend.services.video_project_state import VideoProjectState


@dataclass
class ExportCommand:
    program: str
    arguments: List[str]
    output_path: str
    expected_duration: float


def ffmpeg_path() -> str:
    bundled = os.path.join(APP_ROOT, "ffmpeg", "bin", "ffmpeg.exe")
    return bundled if os.path.isfile(bundled) else "ffmpeg"


def build_export_command(state: VideoProjectState, output_path: str) -> ExportCommand:
    if not state.has_video() or not state.video_path or not state.metadata:
        raise ValueError("Hãy chọn video trước khi xuất.")

    metadata = state.metadata
    args = ["-hide_banner", "-y", "-i", state.video_path]
    music = state.audio_tracks[0] if state.audio_tracks and state.audio_tracks[0].path else None
    music_index = None
    logo_index = None

    if music:
        if music.loop:
            args.extend(["-stream_loop", "-1"])
        music_index = 1
        args.extend(["-i", music.path])

    if state.logo and state.logo.path:
        logo_index = 1 + (1 if music else 0)
        args.extend(["-loop", "1", "-framerate", "1", "-i", state.logo.path])

    graph: List[str] = []
    video_label = "0:v"
    video_label = _filter(graph, video_label, "setpts=PTS-STARTPTS", "v0")

    if state.remove_segments:
        remove_expr = "+".join(
            f"between(t\\,{segment.start:.3f}\\,{segment.end:.3f})"
            for segment in state.remove_segments
        )
        video_label = _filter(
            graph,
            video_label,
            f"select='not({remove_expr})',setpts=N/FRAME_RATE/TB",
            "vcut",
        )

    if state.zoom > 1.001:
        zoom = state.zoom
        video_label = _filter(
            graph,
            video_label,
            (
                f"crop=iw/{zoom:.4f}:ih/{zoom:.4f}:"
                f"(iw-iw/{zoom:.4f})/2:(ih-ih/{zoom:.4f})/2,"
                f"scale={metadata.width}:{metadata.height}"
            ),
            "vzoom",
        )
    if state.flip_horizontal:
        video_label = _filter(graph, video_label, "hflip", "vflip")
    if state.rotation == 90:
        video_label = _filter(graph, video_label, "transpose=1", "vrotate")
    elif state.rotation == 180:
        video_label = _filter(graph, video_label, "hflip,vflip", "vrotate")
    elif state.rotation == 270:
        video_label = _filter(graph, video_label, "transpose=2", "vrotate")

    for index, region in enumerate(state.blur_regions):
        main_label = f"vblurmain{index}"
        crop_source = f"vblursource{index}"
        cropped = f"vblurcrop{index}"
        output = f"vblur{index}"
        graph.append(f"[{video_label}]split=2[{main_label}][{crop_source}]")
        radius = max(1, min(region.strength, 50))
        blur_filter = (
            f"crop={region.width}:{region.height}:{region.x}:{region.y},"
            f"boxblur={radius}:2"
        )
        if abs(region.rotation) > 0.01:
            blur_filter += (
                f",format=rgba,rotate={region.rotation:.4f}*PI/180:"
                "c=none:ow=rotw(iw):oh=roth(ih)"
            )
        graph.append(f"[{crop_source}]{blur_filter}[{cropped}]")
        overlay_x = (
            f"{region.x}+({region.width}-overlay_w)/2"
            if abs(region.rotation) > 0.01
            else str(region.x)
        )
        overlay_y = (
            f"{region.y}+({region.height}-overlay_h)/2"
            if abs(region.rotation) > 0.01
            else str(region.y)
        )
        graph.append(
            f"[{main_label}][{cropped}]overlay={overlay_x}:{overlay_y}:"
            f"enable='{_enable_expr(region.start_time, region.duration)}'[{output}]"
        )
        video_label = output

    if state.srt_path:
        subtitle_path = _escape_filter_path(generate_styled_ass(state))
        video_label = _filter(
            graph, video_label, f"subtitles='{subtitle_path}'", "vsub"
        )

    for index, overlay in enumerate(state.text_overlays):
        if not overlay.text:
            continue
        enable = _enable_expr(overlay.start_time, overlay.duration)
        text = _escape_drawtext(overlay.text)
        font = _escape_drawtext(overlay.font)
        font_size = max(1, round(overlay.size * overlay.scale))
        decoration = _drawtext_decoration(overlay)
        transformed = (
            abs(overlay.rotation) > 0.01
            or abs(overlay.scale_x - 1.0) > 0.001
            or abs(overlay.scale_y - 1.0) > 0.001
        )
        if not transformed:
            draw = (
                f"drawtext=font='{font}':text='{text}':fontsize={font_size}:"
                f"fontcolor={overlay.color}:x={overlay.x}:y={overlay.y}-text_h:"
                f"{decoration}"
                f"enable='{enable}'"
            )
            video_label = _filter(graph, video_label, draw, f"vtext{index}")
        else:
            canvas_width = _even(max(64, round(len(overlay.text) * font_size * 0.8 + 24)))
            canvas_height = _even(max(32, round(font_size * 1.8 + 20)))
            graph.append(
                f"color=c=black@0.0:s={canvas_width}x{canvas_height}:"
                f"r={metadata.fps or 30:.3f}:d={metadata.duration:.3f},"
                f"format=rgba[textbase{index}]"
            )
            graph.append(
                f"[textbase{index}]drawtext=font='{font}':text='{text}':"
                f"fontsize={font_size}:fontcolor={overlay.color}:"
                f"{decoration}x=(w-text_w)/2:y=(h-text_h)/2[textdraw{index}]"
            )
            transformed_label = f"textdraw{index}"
            if (
                abs(overlay.scale_x - 1.0) > 0.001
                or abs(overlay.scale_y - 1.0) > 0.001
            ):
                graph.append(
                    f"[{transformed_label}]scale="
                    f"iw*{overlay.scale_x:.4f}:ih*{overlay.scale_y:.4f}"
                    f"[textscale{index}]"
                )
                transformed_label = f"textscale{index}"
            graph.append(
                f"[{transformed_label}]rotate={overlay.rotation:.4f}*PI/180:"
                f"c=none:ow=rotw(iw):oh=roth(ih)[textrot{index}]"
            )
            graph.append(
                f"[{video_label}][textrot{index}]overlay="
                f"{overlay.x}+({canvas_width}-overlay_w)/2:"
                f"{overlay.y}-{canvas_height}/2-overlay_h/2:"
                f"enable='{enable}'[vtext{index}]"
            )
            video_label = f"vtext{index}"

    if state.watermark_text:
        text = _escape_drawtext(state.watermark_text)
        draw = (
            f"drawtext=font='Segoe UI':text='{text}':fontsize=22:"
            "fontcolor=white@0.65:x=w-text_w-20:y=h-text_h-20"
        )
        video_label = _filter(graph, video_label, draw, "vwatermark")

    if logo_index is not None and state.logo:
        logo_height = state.logo.height or max(
            1,
            round(state.logo.width / max(state.logo.aspect_ratio, 0.01)),
        )
        graph.append(
            f"[{logo_index}:v]scale={state.logo.width}:{logo_height},"
            "format=rgba[logoscaled]"
        )
        logo_label = "logoscaled"
        if abs(state.logo.rotation) > 0.01:
            graph.append(
                f"[logoscaled]rotate={state.logo.rotation:.4f}*PI/180:"
                "c=none:ow=rotw(iw):oh=roth(ih)[logorot]"
            )
            logo_label = "logorot"
        logo_x = (
            f"{state.logo.x}+({state.logo.width}-overlay_w)/2"
            if logo_label == "logorot"
            else str(state.logo.x)
        )
        logo_y = (
            f"{state.logo.y}+({logo_height}-overlay_h)/2"
            if logo_label == "logorot"
            else str(state.logo.y)
        )
        graph.append(
            f"[{video_label}][{logo_label}]overlay={logo_x}:{logo_y}:"
            f"enable='{_enable_expr(state.logo.start_time, state.logo.duration)}':"
            "shortest=1[vlogo]"
        )
        video_label = "vlogo"

    if abs(state.speed - 1.0) > 0.001:
        video_label = _filter(
            graph, video_label, f"setpts=PTS/{state.speed:.4f}", "vspeed"
        )
    if state.output_fps > 0:
        video_label = _filter(
            graph, video_label, f"fps={state.output_fps:g}", "vfps"
        )

    output_width, output_height = state.output_dimensions()
    portrait = output_height > output_width
    sizes = {
        "1080p": (1080, 1920) if portrait else (1920, 1080),
        "720p": (720, 1280) if portrait else (1280, 720),
    }
    target_size = sizes.get(state.resolution)
    if target_size:
        video_label = _filter(
            graph,
            video_label,
            f"scale={target_size[0]}:{target_size[1]}:force_original_aspect_ratio=decrease,"
            f"pad={target_size[0]}:{target_size[1]}:(ow-iw)/2:(oh-ih)/2",
            "vscale",
        )
    video_label = _filter(graph, video_label, "format=yuv420p", "videoout")

    audio_label = None
    if metadata.audio_codec and not state.mute:
        audio_label = "0:a"
        if state.remove_segments:
            remove_expr = "+".join(
                f"between(t\\,{segment.start:.3f}\\,{segment.end:.3f})"
                for segment in state.remove_segments
            )
            audio_label = _filter(
                graph,
                audio_label,
                f"aselect='not({remove_expr})',asetpts=N/SR/TB",
                "acut",
            )
        audio_label = _filter(
            graph, audio_label, f"volume={state.volume:.3f}", "avolume"
        )
        if abs(state.speed - 1.0) > 0.001:
            audio_label = _filter(
                graph, audio_label, _atempo_chain(state.speed), "aspeed"
            )

    if music and music_index is not None:
        music_filters = [f"volume={music.volume:.3f}"]
        if music.duration > 0:
            music_filters.append(f"atrim=duration={music.duration:.3f}")
        if music.delay > 0:
            delay_ms = round(music.delay * 1000)
            music_filters.append(f"adelay={delay_ms}:all=1")
        music_filters.append("asetpts=PTS-STARTPTS")
        music_label = _filter(
            graph, f"{music_index}:a", ",".join(music_filters), "music"
        )
        if audio_label:
            graph.append(
                f"[{audio_label}][{music_label}]amix=inputs=2:duration=first:"
                "dropout_transition=2[audioout]"
            )
            audio_label = "audioout"
        else:
            audio_label = music_label

    args.extend(["-filter_complex", ";".join(graph), "-map", f"[{video_label}]"])
    if audio_label:
        audio_bitrate = "256k" if state.quality in ("source", "high") else "192k"
        args.extend(
            ["-map", f"[{audio_label}]", "-c:a", "aac", "-b:a", audio_bitrate]
        )
    else:
        args.append("-an")

    presets = {
        "fast": ("veryfast", "24"),
        "balanced": ("medium", "21"),
        "high": ("slow", "18"),
        "source": ("slow", "16"),
    }
    preset, crf = presets.get(state.quality, presets["source"])
    args.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-crf",
            crf,
            "-movflags",
            "+faststart",
            "-map_metadata",
            "0",
            "-shortest",
            output_path,
        ]
    )

    removed = sum(max(0, item.end - item.start) for item in state.remove_segments)
    expected_duration = max(0.1, (metadata.duration - removed) / max(state.speed, 0.01))
    return ExportCommand(ffmpeg_path(), args, output_path, expected_duration)


def _filter(graph: List[str], source: str, expression: str, target: str) -> str:
    graph.append(f"[{source}]{expression}[{target}]")
    return target


def _even(value: int) -> int:
    return value if value % 2 == 0 else value + 1


def _enable_expr(start: float, duration: float) -> str:
    if duration <= 0:
        return f"gte(t\\,{start:.3f})"
    return f"between(t\\,{start:.3f}\\,{start + duration:.3f})"


def _escape_filter_path(path: str) -> str:
    return (
        os.path.abspath(path)
        .replace("\\", "/")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("[", "\\[")
        .replace("]", "\\]")
    )


def _escape_drawtext(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace("'", "\\'")
        .replace(":", "\\:")
        .replace("%", "\\%")
        .replace("[", "\\[")
        .replace("]", "\\]")
    )


def _drawtext_decoration(overlay) -> str:
    parts = []
    if overlay.background_enabled:
        opacity = max(0, min(overlay.background_opacity, 100)) / 100
        parts.extend(
            [
                "box=1",
                f"boxcolor={overlay.background_color}@{opacity:.2f}",
                "boxborderw=8",
            ]
        )
    if overlay.style in ("outline", "bold"):
        parts.extend(["borderw=2", "bordercolor=black@0.85"])
    elif overlay.style == "shadow":
        parts.extend(["shadowx=3", "shadowy=3", "shadowcolor=black@0.8"])
    return ":".join(parts) + (":" if parts else "")


def _atempo_chain(speed: float) -> str:
    factors = []
    remaining = speed
    while remaining > 2:
        factors.append(2.0)
        remaining /= 2
    while remaining < 0.5:
        factors.append(0.5)
        remaining /= 0.5
    factors.append(remaining)
    return ",".join(f"atempo={factor:.5f}" for factor in factors)
