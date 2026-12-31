"""CLI точка входа SofaDrums: run, calibrate, generate-samples, replay."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import List, Optional

from sofa_drums.audio.engine import AudioEngine, SampleBank
from sofa_drums.audio.midi_out import MidiOutput
from sofa_drums.audio.sample_generator import generate_synthetic_kit
from sofa_drums.audio.transient import MicrophoneMonitor, TransientDetector
from sofa_drums.config import AppConfig
from sofa_drums.fusion.detector import HitFusionDetector
from sofa_drums.models import ALL_ZONES_ORDERED, EffectorKind, HitEvent
from sofa_drums.recording.session import SessionRecorder
from sofa_drums.replay.mock_runner import build_demo_sequence, run_replay
from sofa_drums.ui.hud import HudRenderer
from sofa_drums.vision.calibration import CalibrationWizard
from sofa_drums.vision.tracker import CameraStream, ColorMarkerTracker, ZoneMotionDetector
from sofa_drums.vision.zones import ZoneMap


def _cmd_generate_samples(args: argparse.Namespace, cfg: AppConfig) -> int:
    out_dir = Path(args.out) if args.out else cfg.samples_dir
    manifest = generate_synthetic_kit(
        output_dir=out_dir,
        sample_rate=cfg.sample_rate,
        overwrite=args.overwrite,
    )
    print(f"Сгенерированы синтетические WAV-заглушки: {manifest['files_count']} файлов в {out_dir}")
    print(f"Дисклеймер: {manifest['disclaimer']}")
    return 0


def _cmd_calibrate(args: argparse.Namespace, cfg: AppConfig) -> int:
    zones_path = Path(args.out) if args.out else cfg.zones_path
    zone_map = ZoneMap.default(zones_path)
    wizard = CalibrationWizard(zone_map)
    saved = wizard.run_interactive(
        camera_index=args.camera if args.camera is not None else cfg.camera_index,
        width=cfg.frame_width,
        height=cfg.frame_height,
        output_path=zones_path,
    )
    if saved:
        print(f"Калибровка 9 зон сохранена в {zones_path}")
        return 0
    print("Калибровка отменена пользователем.")
    return 1


def _cmd_replay(args: argparse.Namespace, cfg: AppConfig) -> int:
    zones_path = Path(args.zones) if args.zones else cfg.zones_path
    samples_dir = Path(args.samples_dir) if args.samples_dir else cfg.samples_dir
    export_dir = Path(args.export_dir) if args.export_dir else None

    zone_map = ZoneMap.default(zones_path)
    frames = build_demo_sequence(zone_map)
    result = run_replay(
        zone_map=zone_map,
        frames=frames,
        samples_dir=samples_dir,
        export_dir=export_dir,
        preset_name=cfg.preset_name,
        take_name="DEMO REPLAY",
        fusion_mode=args.mode or cfg.fusion_mode,
    )
    print(result.hud_ascii)
    print(f"Итого ударов: {result.summary['total_hits']} | Средний velocity: {result.summary['avg_velocity']}")
    if result.json_path and result.midi_path:
        print(f"Экспорт: {result.json_path} и {result.midi_path}")
    return 0


def _cmd_run(args: argparse.Namespace, cfg: AppConfig) -> int:
    try:
        import cv2  # type: ignore
    except ImportError:
        print(
            "Ошибка: для live-режима установите зависимости: pip install -r requirements.txt",
            file=sys.stderr,
        )
        return 2

    zones_path = Path(args.zones) if args.zones else cfg.zones_path
    samples_dir = Path(args.samples_dir) if args.samples_dir else cfg.samples_dir
    fusion_mode = args.mode or cfg.fusion_mode

    zone_map = ZoneMap.default(zones_path)
    bank = SampleBank(samples_dir=samples_dir, sample_rate=cfg.sample_rate, auto_generate=True)
    midi_enabled = cfg.midi_enabled or args.midi or args.midi_only
    audio = AudioEngine(
        sample_bank=bank,
        sample_rate=cfg.sample_rate,
        blocksize=cfg.audio_blocksize,
        output_device=cfg.audio_output_device,
        headless=args.midi_only,
    )
    midi = MidiOutput(
        enabled=midi_enabled,
        port_name=cfg.midi_port,
        channel=cfg.midi_channel,
    )
    mic = MicrophoneMonitor(
        detector=TransientDetector(threshold=cfg.transient_threshold),
        sample_rate=cfg.sample_rate,
        blocksize=cfg.audio_blocksize,
        input_device=cfg.audio_input_device,
    )
    detector = HitFusionDetector(
        zone_map=zone_map,
        mode=fusion_mode,
        cv_min_velocity=cfg.cv_min_velocity,
        transient_window_ms=cfg.transient_window_ms,
        default_cooldown_ms=cfg.cooldown_ms,
    )
    tracker = ColorMarkerTracker()
    zone_motion = ZoneMotionDetector(zone_map=zone_map)
    hud = HudRenderer(zone_map=zone_map)
    recorder = SessionRecorder(
        preset_name=args.preset or cfg.preset_name,
        take_name=args.take or cfg.take_name,
    )
    camera = CameraStream(
        index=args.camera if args.camera is not None else cfg.camera_index,
        width=cfg.frame_width,
        height=cfg.frame_height,
        fps=cfg.target_fps,
    )

    start_ts = time.perf_counter()
    audio.start()
    midi_connected = midi.open()
    if args.midi_only and not midi_connected:
        print(
            "Предупреждение: не удалось открыть виртуальный MIDI-порт. "
            "Проверьте установку mido и python-rtmidi."
        )
    mic_active = mic.start(start_time=start_ts) if fusion_mode == "hybrid" else False
    if fusion_mode == "hybrid" and not mic_active:
        print(
            "Предупреждение: микрофон недоступен — переключаюсь на режим cv_only "
            "(проверьте доступ к микрофону в Системных настройках macOS)."
        )
        fusion_mode = "cv_only"
        detector = HitFusionDetector(
            zone_map=zone_map,
            mode="cv_only",
            cv_min_velocity=cfg.cv_min_velocity,
            transient_window_ms=cfg.transient_window_ms,
            default_cooldown_ms=cfg.cooldown_ms,
        )
    camera.open()

    if not args.midi_only and not audio.is_hardware_active:
        print(
            f"Предупреждение: аудиовыход не открылся ({audio.last_error or 'нет устройства'}). "
            "Проверьте громкость/устройство вывода macOS."
        )

    print(
        f"SofaDrums запущен | mode={fusion_mode} | mic={'ON' if mic_active else 'OFF'} | "
        f"midi={'ON (' + cfg.midi_port + ')' if midi_connected else 'OFF'} | "
        f"audio={'MUTED (MIDI-only)' if args.midi_only else ('ON buf≈' + str(audio.estimated_buffer_latency_ms()) + 'ms' if audio.is_hardware_active else 'OFF')}"
    )
    print(
        "Горячие клавиши: [1-9] тест барабанов | [Tab/M] режим HUD | "
        "[H] cv_only/hybrid | [E] экспорт JSON+MIDI | [Q/Esc] выход"
    )

    window_name = "SOFA DRUMS"
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)

    try:
        while True:
            ok, frame = camera.read()
            if not ok or frame is None:
                continue

            now_s = time.perf_counter() - start_ts
            transients = mic.drain()
            for tr in transients:
                detector.feed_transient(tr)

            zone_motion.update_motion(frame)
            observations = tracker.process_frame(frame, now_s)
            hits = detector.process_observations(observations, now_s)

            # Без игры по воздуху: если микрофон зафиксировал физический стук,
            # определяем активную зону по локальному движению в момент контакта
            if not hits and transients:
                peak_tr = max(transients, key=lambda t: t.amplitude)
                audio_hit = zone_motion.match_audio_hit(peak_tr.amplitude, now_s)
                if audio_hit is not None:
                    hits.append(audio_hit)

            key = cv2.waitKey(1) & 0xFF
            if ord("1") <= key <= ord("9"):
                z_id = ALL_ZONES_ORDERED[key - ord("1")]
                z_poly = zone_map.get(z_id)
                hits.append(
                    HitEvent(
                        timestamp_s=now_s,
                        zone_id=z_id,
                        effector=EffectorKind.RIGHT_FOOT if z_id.is_foot_zone else EffectorKind.RIGHT_STICK,
                        velocity=108,
                        midi_note=z_poly.midi_note,
                        source="keyboard_test",
                    )
                )

            for hit in hits:
                audio.trigger(hit.zone_id, hit.velocity)
                midi.send_hit(hit)
                recorder.record_hit(hit)

            recorder.update_elapsed(now_s)
            hud.record_frame_state(observations, hits)
            rendered = hud.render(frame, recorder.metrics, now_s)
            cv2.imshow(window_name, rendered)

            if key in (ord("q"), 27):
                break
            if key in (9, ord("m")):
                hud.toggle_mode()
            if key == ord("h"):
                fusion_mode = "hybrid" if fusion_mode == "cv_only" else "cv_only"
                detector = HitFusionDetector(
                    zone_map=zone_map,
                    mode=fusion_mode,
                    cv_min_velocity=cfg.cv_min_velocity,
                    transient_window_ms=cfg.transient_window_ms,
                    default_cooldown_ms=cfg.cooldown_ms,
                )
                print(f"Режим переключён на: {fusion_mode}")
            if key == ord("e"):
                stamp = int(time.time())
                j_path = recorder.export_json(cfg.recordings_dir / f"session_{stamp}.json")
                m_path = recorder.export_midi(cfg.recordings_dir / f"session_{stamp}.mid")
                print(f"Сессия сохранена: {j_path}, {m_path}")
    finally:
        camera.close()
        mic.stop()
        audio.stop()
        midi.close()
        cv2.destroyAllWindows()

    if args.export:
        stamp = int(time.time())
        j_path = recorder.export_json(cfg.recordings_dir / f"session_{stamp}.json")
        m_path = recorder.export_midi(cfg.recordings_dir / f"session_{stamp}.mid")
        print(f"Итоговый экспорт: {j_path}, {m_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sofa-drums",
        description="SofaDrums — виртуальная барабанная установка на 9 зон (CV + Audio/DSP)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_gen = sub.add_parser("generate-samples", help="Сгенерировать синтетические WAV-заглушки")
    p_gen.add_argument("--out", type=str, default=None, help="Директория сохранения сэмплов")
    p_gen.add_argument("--overwrite", action="store_true", help="Перезаписать существующие файлы")

    p_cal = sub.add_parser("calibrate", help="Запустить мастер калибровки 9 зон")
    p_cal.add_argument("--camera", type=int, default=None, help="Индекс камеры")
    p_cal.add_argument("--out", type=str, default=None, help="Путь к JSON-файлу зон")

    p_rep = sub.add_parser("replay", help="Запустить mock/replay без камеры и аудиожелеза")
    p_rep.add_argument("--demo", action="store_true", help="Прогнать демо-паттерн по 9 зонам")
    p_rep.add_argument("--zones", type=str, default=None, help="Путь к JSON-файлу зон")
    p_rep.add_argument("--samples-dir", type=str, default=None, help="Путь к папке сэмплов")
    p_rep.add_argument("--export-dir", type=str, default=None, help="Папка экспорта JSON/MIDI")
    p_rep.add_argument("--mode", choices=["hybrid", "cv_only"], default=None, help="Режим fusion")

    p_run = sub.add_parser("run", help="Запустить живую барабанную установку")
    p_run.add_argument("--camera", type=int, default=None, help="Индекс камеры")
    p_run.add_argument("--zones", type=str, default=None, help="Путь к JSON-файлу зон")
    p_run.add_argument("--samples-dir", type=str, default=None, help="Путь к папке сэмплов")
    p_run.add_argument("--mode", choices=["hybrid", "cv_only"], default=None, help="Режим fusion")
    p_run.add_argument("--preset", type=str, default=None, help="Имя пресета в HUD")
    p_run.add_argument("--take", type=str, default=None, help="Имя тейка в HUD")
    p_run.add_argument("--midi", action="store_true", help="Включить виртуальный MIDI-выход")
    p_run.add_argument(
        "--midi-only",
        action="store_true",
        help="Только MIDI-выход (например, для GarageBand / Logic) без встроенных сэмплов",
    )
    p_run.add_argument("--export", action="store_true", help="Сохранить JSON и MIDI при выходе")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    cfg = AppConfig.from_env()
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "generate-samples":
        return _cmd_generate_samples(args, cfg)
    if args.command == "calibrate":
        return _cmd_calibrate(args, cfg)
    if args.command == "replay":
        return _cmd_replay(args, cfg)
    if args.command == "run":
        return _cmd_run(args, cfg)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
