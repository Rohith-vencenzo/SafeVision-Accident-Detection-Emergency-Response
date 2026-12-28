"""Offline paired inference on identical frames. Never publishes reports or alerts."""
import argparse
import json
from dataclasses import replace
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np

from traffic_accident.config import load_config
from traffic_accident.decision import TemporalDecisionEngine
from traffic_accident.detector import UltralyticsDetector
from traffic_accident.video import VideoReader


def transform(image, condition):
    if condition == "dark":
        return cv2.convertScaleAbs(image, alpha=0.25)
    if condition == "haze":
        return cv2.convertScaleAbs(image, alpha=0.45, beta=125)
    if condition == "blur":
        return cv2.filter2D(image, -1, np.ones((1, 19), np.float32) / 19)
    if condition == "small":
        return cv2.resize(image, (320, 180), interpolation=cv2.INTER_AREA)
    if condition == "mirror":
        return cv2.flip(image, 1)
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("videos", nargs="+", type=Path)
    parser.add_argument("--stride", type=int, default=5)
    parser.add_argument("--normalize-contrast", action="store_true")
    parser.add_argument("--conditions", nargs="+", default=["clean", "dark", "haze", "blur", "small", "mirror"],
                        choices=["clean", "dark", "haze", "blur", "small", "mirror"])
    args = parser.parse_args()
    config = load_config()
    det = UltralyticsDetector(config.weights, config.accident_classes, logs=config.logs,
                               options=replace(config.inference, frame_stride=args.stride, normalize_contrast=args.normalize_contrast))
    labels = {k: det.info.class_names[k] for k in det.info.accident_class_ids}
    print(json.dumps({"model": det.info.sha256, "stride": args.stride, "normalize_contrast": args.normalize_contrast}), flush=True)
    for path in args.videos:
        for condition in args.conditions:
            engines = {name: TemporalDecisionEngine(labels, replace(config.decision, spatial_consistency=enabled))
                       for name, enabled in (("baseline", False), ("spatial", True))}
            start = perf_counter()
            with VideoReader(path, fallback_fps=config.video.fallback_fps) as reader:
                while (frame := reader.read_next()) is not None:
                    t = frame.timestamp_seconds
                    if frame.index % args.stride:
                        for engine in engines.values():
                            engine.advance(t)
                        continue
                    detections = det.detect(transform(frame.image, condition))
                    for engine in engines.values():
                        engine.observe(frame.index, t, detections, timestamp_source=frame.timestamp_source)
                if not reader.decoded_count or (reader.info.metadata_frame_count or 0) > reader.decoded_count:
                    raise RuntimeError(f"Incomplete video: {path}")
            row = {"video": path.name, "condition": condition, "wall_s": round(perf_counter() - start, 2)}
            for name, engine in engines.items():
                row[name] = [round(event["confirmed_at_seconds"], 3)
                             for event in engine.finish(t, complete=True)["incidents"]]
            print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
