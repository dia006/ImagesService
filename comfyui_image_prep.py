#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
ComfyUI Image Prep - Windows directory-watching service.
Requires: Pillow and (for Windows Service mode) pywin32.
"""
from __future__ import annotations

import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
import math
import os
from pathlib import Path
import sys
import threading
import time
from typing import Any

try:
    from PIL import Image, ImageOps
except ImportError:
    print("Pillow non è installato. Esegui: py -m pip install Pillow")
    raise

APP_NAME = "ComfyUIImagePrep"
BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
LOG_PATH = BASE_DIR / "comfyui_image_prep.log"
SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".avif"}


def load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        raise FileNotFoundError(
            f"Configurazione non trovata: {CONFIG_PATH}\n"
            "Crea config.json nella stessa directory dello script."
        )
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        cfg = json.load(f)

    for key in ("input_dir", "output_dir", "target_aspect_ratios"):
        if key not in cfg:
            raise ValueError(f"Chiave obbligatoria mancante in config.json: {key}")

    cfg["input_dir"] = Path(os.path.expandvars(cfg["input_dir"])).expanduser()
    cfg["output_dir"] = Path(os.path.expandvars(cfg["output_dir"])).expanduser()
    cfg.setdefault("recursive", True)
    cfg.setdefault("scan_interval_seconds", 5)
    cfg.setdefault("stable_file_seconds", 2)
    cfg.setdefault("include_hidden_files", False)

    ratios = []
    for item in cfg["target_aspect_ratios"]:
        if isinstance(item, str):
            parts = item.split(":")
            if len(parts) != 2:
                raise ValueError(f"Aspect ratio non valido: {item}")
            w, h = float(parts[0]), float(parts[1])
            label = f"{int(w)}_{int(h)}" if w.is_integer() and h.is_integer() else f"{w:g}_{h:g}"
        elif isinstance(item, dict):
            w, h = float(item["width"]), float(item["height"])
            label = str(item.get("prefix") or f"{w:g}_{h:g}").replace(":", "_")
        else:
            raise ValueError(f"Formato aspect ratio non valido: {item!r}")
        if w <= 0 or h <= 0:
            raise ValueError(f"Aspect ratio deve essere positivo: {item!r}")
        ratios.append((w / h, label))
    if not ratios:
        raise ValueError("È necessario configurare almeno un aspect ratio.")
    cfg["ratios"] = ratios

    if cfg["scan_interval_seconds"] < 1:
        raise ValueError("scan_interval_seconds deve essere almeno 1.")
    return cfg


def setup_logging() -> logging.Logger:
    logger = logging.getLogger(APP_NAME)

    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = RotatingFileHandler(
            LOG_PATH, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)s] %(message)s"
        ))
        logger.addHandler(handler)
    return logger


def closest_ratio(width: int, height: int, ratios: list[tuple[float, str]]):
    source_ratio = width / height
    # Distanza simmetrica: tratta allo stesso modo, ad esempio, 1.5 vs 1.0
    # e 1.0 vs 1.5 usando la differenza dei logaritmi.
    return min(ratios, key=lambda item: abs(math.log(source_ratio / item[0])))


def make_canvas(image: Image.Image, target_ratio: float) -> Image.Image:
    """Espande la tela senza ridimensionare l'immagine originale."""
    width, height = image.size
    source_ratio = width / height

    if math.isclose(source_ratio, target_ratio, rel_tol=1e-10, abs_tol=1e-10):
        return image.convert("RGBA")

    if target_ratio > source_ratio:
        canvas_width = math.ceil(height * target_ratio)
        canvas_height = height
    else:
        canvas_width = width
        canvas_height = math.ceil(width / target_ratio)

    rgba = image.convert("RGBA")
    canvas = Image.new("RGBA", (canvas_width, canvas_height), (0, 0, 0, 0))
    x = (canvas_width - width) // 2
    y = (canvas_height - height) // 2
    canvas.alpha_composite(rgba, (x, y))
    return canvas


def wait_until_stable(path: Path, stable_seconds: float, timeout: float = 120.0) -> bool:
    """Attende che un file copiato nella cartella smetta di cambiare dimensione."""
    deadline = time.time() + timeout
    previous = None
    stable_since = None
    while time.time() < deadline:
        try:
            stat = path.stat()
            current = (stat.st_size, stat.st_mtime_ns)
        except OSError:
            return False
        if current == previous:
            if stable_since is None:
                stable_since = time.time()
            elif time.time() - stable_since >= stable_seconds:
                return True
        else:
            previous = current
            stable_since = None
        time.sleep(0.5)
    return False


def output_path_for(source: Path, input_root: Path, output_root: Path, prefix: str) -> Path:
    try:
        relative_parent = source.parent.relative_to(input_root)
    except ValueError:
        relative_parent = Path()
    destination_dir = output_root / relative_parent
    return destination_dir / f"{prefix}_{source.stem}.png"


def process_one(source: Path, cfg: dict[str, Any], logger: logging.Logger) -> bool:
    try:
        with Image.open(source) as opened:
            # Corregge l'orientamento EXIF prima di calcolare il rapporto.
            image = ImageOps.exif_transpose(opened)
            image.load()  # forza la lettura completa prima di chiudere il file
            ratio, prefix = closest_ratio(image.width, image.height, cfg["ratios"])
            result = make_canvas(image, ratio)

        destination = output_path_for(
            source, cfg["input_dir"], cfg["output_dir"], prefix
        )

        # Se esiste già, aggiunge un suffisso numerico progressivo
        if destination.exists():
            original_destination = destination
            counter = 1

            while destination.exists():
                destination = original_destination.with_name(
                    f"{original_destination.stem}_{counter}{original_destination.suffix}"
                )
                counter += 1
                
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(destination.stem + ".tmp.png")
        result.save(temporary, format="PNG", optimize=True)
        os.replace(temporary, destination)

        logger.info(
            "OK: %s -> %s | originale=%sx%s | output=%sx%s | ratio=%s",
            source, destination, image.width, image.height,
            result.width, result.height, prefix.replace("_", ":")
        )
        
        source.unlink()

        return True
    except Exception:
        logger.exception("Errore durante l'elaborazione di %s", source)
        return False


def discover_images(cfg: dict[str, Any]):
    root: Path = cfg["input_dir"]
    iterator = root.rglob("*") if cfg["recursive"] else root.glob("*")
    for path in iterator:
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        if not cfg["include_hidden_files"] and any(part.startswith(".") for part in path.parts):
            continue
        yield path


def scan_once(cfg: dict[str, Any], logger: logging.Logger) -> int:
    cfg["input_dir"].mkdir(parents=True, exist_ok=True)
    cfg["output_dir"].mkdir(parents=True, exist_ok=True)
    processed = 0
    for source in discover_images(cfg):
        # Se l'output esiste già, non lo rigenera. Eliminalo per forzare
        # una nuova elaborazione dell'immagine sorgente.
        # logger.info("Found: %s", source)
        try:
            with Image.open(source) as probe:
                _, prefix = closest_ratio(probe.width, probe.height, cfg["ratios"])
            destination = output_path_for(
                source, cfg["input_dir"], cfg["output_dir"], prefix
            )
        except Exception:
            logger.exception("Immagine non leggibile o non valida: %s", source)
            continue

        if not wait_until_stable(source, float(cfg["stable_file_seconds"])):
            logger.warning("File non stabile o non accessibile, salto: %s", source)
            continue
        if process_one(source, cfg, logger):
            processed += 1
    return processed


def run_worker(stop_event: threading.Event):
    logger = setup_logging()
    try:
        cfg = load_config()
        logger.info("Servizio avviato. Input=%s Output=%s", cfg["input_dir"], cfg["output_dir"])
        while not stop_event.is_set():
            try:
                count = scan_once(cfg, logger)
                if count:
                    logger.info("Ciclo completato: %d immagini elaborate.", count)
            except Exception:
                logger.exception("Errore nel ciclo di scansione")
            stop_event.wait(float(cfg["scan_interval_seconds"]))
    except Exception:
        logger.exception("Impossibile avviare il servizio")
        raise
    finally:
        logger.info("Servizio arrestato.")


def run_console():
    stop_event = threading.Event()
    logger = setup_logging()
    logger.info("Avvio in modalità console. CTRL+C per uscire.")
    try:
        cfg = load_config()
        while True:
            count = scan_once(cfg, logger)
            if count:
                print(f"Elaborate {count} immagini.")
            time.sleep(float(cfg["scan_interval_seconds"]))
    except KeyboardInterrupt:
        print("\nArresto richiesto.")
    except Exception:
        logger.exception("Errore in modalità console")
        raise


# La classe viene definita solo quando pywin32 è disponibile.
def service_commands():
    try:
        import win32serviceutil
        import win32service
        import servicemanager

        class ComfyUIImagePrepService(win32serviceutil.ServiceFramework):

            _svc_name_ = APP_NAME
            _svc_display_name_ = "ComfyUI Image Preparation Service"
            _svc_description_ = (
                "Prepara automaticamente immagini con canvas "
                "trasparente per ComfyUI."
            )

            def __init__(self, args):
                super().__init__(args)
                self.stop_event = threading.Event()

            def SvcStop(self):
                self.ReportServiceStatus(
                    win32service.SERVICE_STOP_PENDING
                )
                self.stop_event.set()

            def SvcDoRun(self):
                servicemanager.LogInfoMsg(
                    f"{self._svc_name_} avviato"
                )
                run_worker(self.stop_event)

    except ImportError:
        win32serviceutil = None
        ComfyUIImagePrepService = None


def main():
    parser = argparse.ArgumentParser(description="ComfyUI Image Prep - servizio Windows")
    parser.add_argument(
        "command", nargs="?", default="console",
        choices=["console", "install", "remove", "start", "stop", "restart", "debug"]
    )
    args = parser.parse_args()

    if args.command == "console":
        run_console()
        return

    win32serviceutil, service_class = service_commands()
    # pywin32 individua la classe del servizio tramite questo riferimento.
    globals()["ComfyUIImagePrepService"] = service_class
    win32serviceutil.HandleCommandLine(service_class)


if __name__ == "__main__":
    main()
