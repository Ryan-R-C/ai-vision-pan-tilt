#!/usr/bin/env python3
"""
AI Vision Pan/Tilt Bridge
=========================
Servidor HTTP local que roda YOLO + Pose Estimation + ByteTrack
e expõe coordenadas normalizadas via JSON na porta 8000.

Uso:
    python vision_bridge.py --source 0          # Webcam padrão
    python vision_bridge.py --source video.mp4  # Arquivo de vídeo
    python vision_bridge.py --source rtsp://... # Stream RTSP
"""

import argparse
import json
import time
import signal
import sys
from threading import Thread, Lock
from dataclasses import dataclass, asdict
from typing import Optional, List, Dict, Any
from flask import Flask, jsonify, Response
import cv2
import numpy as np
from ultralytics import YOLO


@dataclass
class Detection:
    """Detecção única com tracking e pose."""
    present: bool
    label: str
    kind: str  # 'person', 'object', 'animal'
    confidence: float
    track_id: int
    cx: float  # 0.0 - 1.0 (normalizado pela largura da imagem)
    cy: float  # 0.0 - 1.0 (normalizado pela altura da imagem)
    keypoints: Optional[List[List[float]]] = None  # 17 pontos [x, y, conf]
    bbox: Optional[List[float]] = None  # [x1, y1, x2, y2] normalizado


@dataclass
class FrameState:
    """Estado completo do frame processado."""
    timestamp: float
    frame_width: int
    frame_height: int
    detections: List[Detection]
    primary_target: Optional[Detection] = None  # Alvo selecionado para rastreamento
    fps: float = 0.0


class VisionBridge:
    """Ponte principal: captura -> YOLO -> Tracking -> HTTP."""
    
    def __init__(
        self,
        source: str = 0,
        model_det: str = "yolo11n.pt",
        model_pose: str = "yolo11n-pose.pt",
        conf_threshold: float = 0.5,
        iou_threshold: float = 0.45,
        device: str = "auto",
        host: str = "0.0.0.0",
        port: int = 8000,
    ):
        self.source = source
        self.model_det_path = model_det
        self.model_pose_path = model_pose
        self.conf_threshold = conf_threshold
        self.iou_threshold = iou_threshold
        self.device = device
        self.host = host
        self.port = port
        
        # Modelos
        self.model_det: Optional[YOLO] = None
        self.model_pose: Optional[YOLO] = None
        
        # Captura de vídeo
        self.cap: Optional[cv2.VideoCapture] = None
        self.frame_width = 640
        self.frame_height = 480
        
        # Estado compartilhado
        self._state_lock = Lock()
        self._current_state: Optional[FrameState] = None
        self._running = False
        self._target_track_id: Optional[int] = None  # Lock-on manual
        
        # FPS
        self._fps_counter = 0
        self._fps_start = time.time()
        self._current_fps = 0.0
        
        # Flask app
        self.app = Flask(__name__)
        self._setup_routes()
    
    def _setup_routes(self):
        @self.app.route("/state")
        def get_state():
            with self._state_lock:
                if self._current_state is None:
                    return jsonify({"error": "No frame processed yet"}), 503
                return jsonify(self._state_to_dict(self._current_state))
        
        @self.app.route("/target/<int:track_id>", methods=["POST"])
        def lock_target(track_id):
            with self._state_lock:
                self._target_track_id = track_id
                return jsonify({"locked": True, "track_id": track_id})
        
        @self.app.route("/target", methods=["DELETE"])
        def unlock_target():
            with self._state_lock:
                self._target_track_id = None
                return jsonify({"locked": False})
        
        @self.app.route("/health")
        def health():
            return jsonify({"status": "ok", "running": self._running})
        
        @self.app.route("/")
        def index():
            return jsonify({
                "name": "AI Vision Pan/Tilt Bridge",
                "version": "1.0.0",
                "endpoints": {
                    "state": "GET /state",
                    "lock_target": "POST /target/<track_id>",
                    "unlock_target": "DELETE /target",
                    "health": "GET /health",
                }
            })
    
    def _state_to_dict(self, state: FrameState) -> Dict[str, Any]:
        return {
            "timestamp": state.timestamp,
            "frame_width": state.frame_width,
            "frame_height": state.frame_height,
            "fps": round(state.fps, 1),
            "detections": [asdict(d) for d in state.detections],
            "primary_target": asdict(state.primary_target) if state.primary_target else None,
        }
    
    def load_models(self):
        """Carrega modelos YOLO (download automático no primeiro uso)."""
        print(f"[INFO] Carregando modelo de detecção: {self.model_det_path}")
        self.model_det = YOLO(self.model_det_path)
        self.model_det.to(self.device)
        
        print(f"[INFO] Carregando modelo de pose: {self.model_pose_path}")
        self.model_pose = YOLO(self.model_pose_path)
        self.model_pose.to(self.device)
        
        # Warm-up
        dummy = np.zeros((self.frame_height, self.frame_width, 3), dtype=np.uint8)
        _ = self.model_det(dummy, verbose=False)
        _ = self.model_pose(dummy, verbose=False)
        print("[INFO] Modelos carregados e aquecidos.")
    
    def open_source(self):
        """Abre fonte de vídeo (webcam, arquivo, RTSP)."""
        if isinstance(self.source, str) and self.source.isdigit():
            src = int(self.source)
        else:
            src = self.source
        
        self.cap = cv2.VideoCapture(src)
        if not self.cap.isOpened():
            raise RuntimeError(f"Não foi possível abrir fonte de vídeo: {self.source}")
        
        # Tenta definir resolução
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.frame_width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.frame_height)
        
        # Lê resolução real
        self.frame_width = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.frame_height = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        print(f"[INFO] Fonte aberta: {self.frame_width}x{self.frame_height}")
    
    def _classify_kind(self, class_id: int, class_name: str) -> str:
        """Classifica tipo de objeto para o firmware."""
        person_classes = {"person"}
        animal_classes = {"bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe"}
        
        if class_name in person_classes:
            return "person"
        elif class_name in animal_classes:
            return "animal"
        return "object"
    
    def _select_primary_target(self, detections: List[Detection]) -> Optional[Detection]:
        """Seleciona alvo principal: lock-on manual > maior pessoa > maior confiança."""
        if not detections:
            return None
        
        # 1. Lock-on manual ativo
        if self._target_track_id is not None:
            for d in detections:
                if d.track_id == self._target_track_id:
                    return d
            # Alvo perdido - mantém lock mas retorna None
            return None
        
        # 2. Prioriza pessoas
        persons = [d for d in detections if d.kind == "person"]
        if persons:
            return max(persons, key=lambda d: d.confidence)
        
        # 3. Fallback: maior confiança geral
        return max(detections, key=lambda d: d.confidence)
    
    def process_frame(self, frame: np.ndarray) -> FrameState:
        """Processa um frame: detecção + pose + tracking."""
        timestamp = time.time()
        
        # Detecção + Tracking (ByteTrack built-in)
        det_results = self.model_det.track(
            frame,
            conf=self.conf_threshold,
            iou=self.iou_threshold,
            persist=True,
            verbose=False,
            device=self.device,
        )[0]
        
        # Pose estimation
        pose_results = self.model_pose(
            frame,
            conf=self.conf_threshold,
            verbose=False,
            device=self.device,
        )[0]
        
        detections = []
        
        if det_results.boxes is not None and det_results.boxes.id is not None:
            boxes = det_results.boxes.xywhn.cpu().numpy()  # normalized cx, cy, w, h
            confidences = det_results.boxes.conf.cpu().numpy()
            class_ids = det_results.boxes.cls.cpu().numpy().astype(int)
            track_ids = det_results.boxes.id.cpu().numpy().astype(int)
            class_names = det_results.names
            
            # Mapeia keypoints por track_id (pose roda em frame inteiro)
            keypoints_by_track = {}
            if pose_results.keypoints is not None and pose_results.boxes is not None:
                pose_boxes = pose_results.boxes.xywhn.cpu().numpy()
                pose_kpts = pose_results.keypoints.xyn.cpu().numpy()  # normalized [17, 2]
                pose_conf = pose_results.keypoints.conf.cpu().numpy()  # [17]
                pose_track_ids = pose_results.boxes.id.cpu().numpy().astype(int) if pose_results.boxes.id is not None else None
                
                if pose_track_ids is not None:
                    for i, tid in enumerate(pose_track_ids):
                        kpts = []
                        for j in range(17):
                            kpts.append([float(pose_kpts[i, j, 0]), float(pose_kpts[i, j, 1]), float(pose_conf[i, j])])
                        keypoints_by_track[tid] = kpts
            
            for i in range(len(boxes)):
                cx, cy, w, h = boxes[i]
                track_id = track_ids[i]
                conf = float(confidences[i])
                class_id = class_ids[i]
                label = class_names[class_id]
                kind = self._classify_kind(class_id, label)
                
                # Bbox normalizado [x1, y1, x2, y2]
                x1 = max(0.0, cx - w/2)
                y1 = max(0.0, cy - h/2)
                x2 = min(1.0, cx + w/2)
                y2 = min(1.0, cy + h/2)
                
                kpts = keypoints_by_track.get(track_id)
                
                det = Detection(
                    present=True,
                    label=label,
                    kind=kind,
                    confidence=conf,
                    track_id=int(track_id),
                    cx=float(cx),
                    cy=float(cy),
                    keypoints=kpts,
                    bbox=[float(x1), float(y1), float(x2), float(y2)],
                )
                detections.append(det)
        
        # Se não há detecções, retorna estado vazio
        if not detections:
            return FrameState(
                timestamp=timestamp,
                frame_width=self.frame_width,
                frame_height=self.frame_height,
                detections=[],
                primary_target=None,
                fps=self._current_fps,
            )
        
        primary = self._select_primary_target(detections)
        
        return FrameState(
            timestamp=timestamp,
            frame_width=self.frame_width,
            frame_height=self.frame_height,
            detections=detections,
            primary_target=primary,
            fps=self._current_fps,
        )
    
    def _update_fps(self):
        self._fps_counter += 1
        elapsed = time.time() - self._fps_start
        if elapsed >= 1.0:
            self._current_fps = self._fps_counter / elapsed
            self._fps_counter = 0
            self._fps_start = time.time()
    
    def run_loop(self):
        """Loop principal de captura e processamento."""
        self._running = True
        print(f"[INFO] Iniciando loop de processamento na {self.host}:{self.port}")
        
        while self._running:
            ret, frame = self.cap.read()
            if not ret:
                print("[WARN] Fim do stream ou erro de leitura")
                if isinstance(self.source, str) and not self.source.isdigit():
                    # Arquivo de vídeo - reinicia
                    self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue
                break
            
            self._update_fps()
            state = self.process_frame(frame)
            
            with self._state_lock:
                self._current_state = state
            
            # Pequeno sleep para não saturar CPU
            time.sleep(0.001)
        
        self._running = False
        print("[INFO] Loop de processamento finalizado.")
    
    def start(self):
        """Inicia bridge: carrega modelos, abre fonte, inicia threads."""
        self.load_models()
        self.open_source()
        
        # Thread de processamento
        proc_thread = Thread(target=self.run_loop, daemon=True)
        proc_thread.start()
        
        # Thread Flask (blocking)
        try:
            self.app.run(host=self.host, port=self.port, threaded=True, use_reloader=False)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()
    
    def stop(self):
        """Para tudo graciosamente."""
        self._running = False
        if self.cap:
            self.cap.release()
        print("[INFO] Bridge parado.")


def parse_args():
    parser = argparse.ArgumentParser(description="AI Vision Pan/Tilt Bridge")
    parser.add_argument("--source", default="0", help="Fonte de vídeo: 0 (webcam), arquivo, ou RTSP")
    parser.add_argument("--model-det", default="yolo11n.pt", help="Modelo YOLO detecção")
    parser.add_argument("--model-pose", default="yolo11n-pose.pt", help="Modelo YOLO pose")
    parser.add_argument("--conf", type=float, default=0.5, help="Threshold de confiança")
    parser.add_argument("--iou", type=float, default=0.45, help="Threshold IoU para NMS")
    parser.add_argument("--device", default="auto", help="Device: auto, cpu, cuda, mps")
    parser.add_argument("--host", default="0.0.0.0", help="Host do servidor HTTP")
    parser.add_argument("--port", type=int, default=8000, help="Porta do servidor HTTP")
    return parser.parse_args()


def main():
    args = parse_args()
    
    # Trata source numérico
    source = args.source
    if source.isdigit():
        source = int(source)
    
    bridge = VisionBridge(
        source=source,
        model_det=args.model_det,
        model_pose=args.model_pose,
        conf_threshold=args.conf,
        iou_threshold=args.iou,
        device=args.device,
        host=args.host,
        port=args.port,
    )
    
    # Signal handling
    def signal_handler(sig, frame):
        print("\n[INFO] Sinal de interrupção recebido.")
        bridge.stop()
        sys.exit(0)
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    try:
        bridge.start()
    except Exception as e:
        print(f"[ERRO] {e}")
        bridge.stop()
        sys.exit(1)


if __name__ == "__main__":
    main()