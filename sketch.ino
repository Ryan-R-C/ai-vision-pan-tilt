/*
 * AI Vision Pan/Tilt - ESP32 Firmware
 * ====================================
 * Recebe coordenadas normalizadas via HTTP/JSON e controla
 * dois servos (pan/tilt) com suavização e limites.
 * 
 * Hardware: ESP32 + 2x Servo (SG90/MG996R) + SSD1306 OLED + 3x LEDs
 * Simulação: Wokwi (diagram.json)
 * 
 * Pinos:
 *   GPIO 18 - Servo Pan (horizontal)
 *   GPIO 19 - Servo Tilt (vertical)
 *   GPIO 21 - OLED SDA
 *   GPIO 22 - OLED SCL
 *   GPIO 25 - LED Verde (tracking OK)
 *   GPIO 26 - LED Amarelo (buscando/baixa confiança)
 *   GPIO 27 - LED Vermelho (erro/sem alvo)
 */

#include <Arduino.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <ESP32Servo.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include "pid_controller.h"
#include "target_loss.h"
#include "calibration.h"

// ==================== CONFIGURAÇÃO ====================

// Modo de demonstração (1 = posições sintéticas, 0 = HTTP real)
#define DEMO_MODE 1

// WiFi (apenas para modo real - Wokwi Private IoT Gateway)
const char* WIFI_SSID = "Wokwi-GUEST";
const char* WIFI_PASS = "";

// Endpoint do servidor Python
const char* STATE_URL = "http://host.wokwi.internal:8000/state";

// Pinos
#define PIN_SERVO_PAN   18
#define PIN_SERVO_TILT  19
#define PIN_OLED_SDA    21
#define PIN_OLED_SCL    22
#define PIN_LED_GREEN   25
#define PIN_LED_YELLOW  26
#define PIN_LED_RED     27

// OLED
#define SCREEN_WIDTH 128
#define SCREEN_HEIGHT 64
#define OLED_ADDR 0x3C

// Limites dos servos (graus)
#define PAN_MIN  20
#define PAN_MAX  160
#define TILT_MIN 30
#define TILT_MAX 150

// Posição central (neutro)
#define PAN_CENTER  90
#define TILT_CENTER 90

// Suavização (fator de interpolação 0.0-1.0, menor = mais suave)
#define SMOOTHING_FACTOR 0.15

// Deadzone (ignora movimentos muito pequenos)
#define DEADZONE 0.5

// PID servo control (see docs/pid-control.md). 1 = PID, 0 = smoothServos().
#define USE_PID 1
// The PID output is a servo speed in deg/s, integrated into the angle.
#define PID_KP 8.0          // (deg/s) per deg of error
#define PID_KI 1.5          // (deg/s) per (deg * s) of accumulated error
#define PID_KD 0.1          // (deg/s) per (deg/s) of angle change
#define PID_MAX_SPEED 120.0 // deg/s, output limit (+/-)
#define PID_MAX_DT 0.1      // s, longest time step fed to the PID

// Target loss and recovery (see target_loss.h and docs/architecture.md).
// After the last sample with a target: track for LOST_AFTER_MS, then hold the
// last angle for LOST_HOLD_MS, then return to center at RETURN_SPEED.
#define LOST_AFTER_MS 2000  // ms without a target before it counts as lost
#define LOST_HOLD_MS 3000   // ms to hold the last angle once lost
#define RETURN_SPEED 30.0   // deg/s, speed of the return to center
// Demo mode: hide the synthetic target for DEMO_LOSS_MS at the end of every
// DEMO_CYCLE_MS, so the loss phases can be watched in Wokwi.
#define DEMO_SIMULATE_LOSS 1  // 1 = simulate target loss in demo mode, 0 = never
#define DEMO_CYCLE_MS 20000   // ms, length of one visible + lost demo cycle
#define DEMO_LOSS_MS 9000     // ms, how long the demo target is missing per cycle

// Servo calibration sweep (see calibration.h and docs/calibration.md). With
// CALIBRATION_MODE 1 the firmware does no tracking: it loops through center,
// pan min/max, tilt min/max, holding each pose CAL_HOLD_MS. PAN_CENTER and
// TILT_CENTER above are the center trims; PAN/TILT_MIN/MAX are the limits.
#define CALIBRATION_MODE 0  // 1 = servo sweep on boot, no tracking
#define CAL_HOLD_MS 8000    // ms per pose, including the move
#define CAL_SPEED 30.0      // deg/s ramp between poses

// Timeout HTTP (ms)
#define HTTP_TIMEOUT 500

// Intervalo de polling (ms)
#define POLL_INTERVAL 100

// ==================== OBJETOS GLOBAIS ====================

Servo servoPan;
Servo servoTilt;
Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, -1);

// Estado atual dos servos (suavizado)
float currentPan = PAN_CENTER;
float currentTilt = TILT_CENTER;

// Alvo calculado (bruto, antes de suavizar)
float targetPan = PAN_CENTER;
float targetTilt = TILT_CENTER;

// PID controllers: setpoint = target angle, measurement = commanded angle,
// output = servo speed (deg/s).
PidController pidPan(PID_KP, PID_KI, PID_KD, -PID_MAX_SPEED, PID_MAX_SPEED);
PidController pidTilt(PID_KP, PID_KI, PID_KD, -PID_MAX_SPEED, PID_MAX_SPEED);
unsigned long lastMicros = 0;  // time of the previous loop(), for dt
bool wasPresent = false;       // tracking.present in the previous loop()

// Target loss and recovery: when a target was last seen, and the phase.
TargetLossTracker lossTracker(LOST_AFTER_MS, LOST_HOLD_MS);
TargetPhase trackPhase = PHASE_RETURNING;

// Estado do tracking
struct TrackingState {
  bool present = false;
  String label = "none";
  String kind = "none";
  float confidence = 0.0;
  int trackId = -1;
  float cx = 0.5;
  float cy = 0.5;
  unsigned long lastUpdate = 0;
  bool demoMode = DEMO_MODE;
} tracking;

// Demo mode: alvo sintético que se move
float demoPhase = 0.0;
unsigned long lastDemoUpdate = 0;
int demoTrackId = 0;  // incremented on each (simulated) reacquire

// Calibration sweep: millis() when it started (end of setup()).
unsigned long calStartMs = 0;

// Estatísticas
unsigned long loopCount = 0;
unsigned long httpErrors = 0;
unsigned long lastPoll = 0;

// ==================== FUNÇÕES AUXILIARES ====================

float clamp(float val, float minv, float maxv) {
  return max(minv, min(maxv, val));
}

// Not named lerp: with recent ESP32 Arduino cores (C++20, seen with 4.0.0) the
// standard library also declares lerp(), and a global one fails to compile.
float lerpFloat(float a, float b, float t) {
  return a + (b - a) * t;
}

const char* phaseName(TargetPhase p) {
  switch (p) {
    case PHASE_TRACKING: return "TRACKING";
    case PHASE_HOLDING: return "HOLDING";
    default: return "RETURNING";
  }
}

void setLEDs(bool green, bool yellow, bool red) {
  digitalWrite(PIN_LED_GREEN, green ? HIGH : LOW);
  digitalWrite(PIN_LED_YELLOW, yellow ? HIGH : LOW);
  digitalWrite(PIN_LED_RED, red ? HIGH : LOW);
}

void updateDisplay() {
  display.clearDisplay();
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);
  display.setCursor(0, 0);
  
  // Header
  display.println("AI Vision Pan/Tilt");
  display.drawFastHLine(0, 10, SCREEN_WIDTH, SSD1306_WHITE);
  
  // Modo
  display.setCursor(0, 14);
  display.print("Mode: ");
  display.println(tracking.demoMode ? "DEMO" : "LIVE");
  
  // Tracking status
  display.setCursor(0, 26);
  if (tracking.present) {
    display.print("TRACKING: ");
    display.println(tracking.label);
    display.setCursor(0, 36);
    display.print("ID: ");
    display.print(tracking.trackId);
    display.print("  Conf: ");
    display.print(tracking.confidence, 2);
  } else {
    display.println("TRACKING: LOST");
    display.setCursor(0, 36);
    if (trackPhase == PHASE_HOLDING) {
      // Seconds left before the return to center starts (rounded up).
      unsigned long age = millis() - lossTracker.lastSeenMs();
      unsigned long holdEnd = LOST_AFTER_MS + LOST_HOLD_MS;
      unsigned long left = age < holdEnd ? (holdEnd - age + 999) / 1000 : 0;
      display.print("Hold ");
      display.print(left);
      display.println("s");
    } else if (abs(currentPan - PAN_CENTER) <= 1.0 && abs(currentTilt - TILT_CENTER) <= 1.0) {
      display.println("Centered");
    } else {
      display.println("Returning");
    }
  }
  
  // Servo angles
  display.setCursor(0, 48);
  display.print("Pan:  ");
  display.print(currentPan, 1);
  display.print((char)247); // grau
  display.setCursor(0, 56);
  display.print("Tilt: ");
  display.print(currentTilt, 1);
  display.print((char)247);
  
  // Stats
  display.setCursor(80, 48);
  display.print("Err: ");
  display.print(httpErrors);
  display.setCursor(80, 56);
  display.print("Loops: ");
  display.print(loopCount);
  
  display.display();
}

// Converte coordenadas normalizadas (0-1) para ângulos de servo
void calculateServoAngles(float cx, float cy, float& pan, float& tilt) {
  // Campo de visão efetivo da câmera (ajustar conforme calibração)
  const float PAN_FOV = 110.0;  // graus horizontais
  const float TILT_FOV = 80.0;  // graus verticais
  
  // Centro da imagem = 0.5, 0.5 -> 90, 90
  // cx > 0.5 (direita) -> pan > 90
  // cy < 0.5 (cima na imagem) -> tilt > 90 (câmera aponta para cima)
  pan = PAN_CENTER + (cx - 0.5) * PAN_FOV;
  tilt = TILT_CENTER + (0.5 - cy) * TILT_FOV;
  
  // Aplica limites
  pan = clamp(pan, PAN_MIN, PAN_MAX);
  tilt = clamp(tilt, TILT_MIN, TILT_MAX);
}

// Suaviza movimento dos servos
void smoothServos() {
  // Deadzone: não move se diferença muito pequena
  float panDiff = abs(targetPan - currentPan);
  float tiltDiff = abs(targetTilt - currentTilt);
  
  if (panDiff > DEADZONE) {
    currentPan = lerpFloat(currentPan, targetPan, SMOOTHING_FACTOR);
  }
  if (tiltDiff > DEADZONE) {
    currentTilt = lerpFloat(currentTilt, targetTilt, SMOOTHING_FACTOR);
  }
  
  // Escreve nos servos
  servoPan.write(currentPan);
  servoTilt.write(currentTilt);
}

// Moves the servos with the PID controllers. dt in seconds.
void pidServos(float dt) {
  // The PID gives a speed (deg/s); integrate it into the commanded angle.
  currentPan += pidPan.update(targetPan, currentPan, dt) * dt;
  currentTilt += pidTilt.update(targetTilt, currentTilt, dt) * dt;

  currentPan = clamp(currentPan, PAN_MIN, PAN_MAX);
  currentTilt = clamp(currentTilt, TILT_MIN, TILT_MAX);

  servoPan.write(currentPan);
  servoTilt.write(currentTilt);
}

// ==================== MODO DEMO ====================

void updateDemoTarget() {
  // Alvo sintético que faz figura de 8
  demoPhase += 0.02;
  if (demoPhase > 2 * PI) demoPhase -= 2 * PI;

  // Simulated loss: the figure-8 keeps moving, but no sample is produced
  // while the target is "out of view". Each reacquire gets a new track id,
  // as ByteTrack would give.
  static bool demoVisible = false;
  unsigned long now = millis();
  if (DEMO_SIMULATE_LOSS && !demoTargetVisible(now, DEMO_CYCLE_MS, DEMO_LOSS_MS)) {
    demoVisible = false;
    return;
  }
  if (!demoVisible) {
    demoVisible = true;
    demoTrackId++;
  }
  
  float cx = 0.5 + 0.3 * sin(demoPhase);
  float cy = 0.5 + 0.2 * sin(2 * demoPhase);
  
  // Clamp para 0-1
  cx = clamp(cx, 0.0, 1.0);
  cy = clamp(cy, 0.0, 1.0);
  
  tracking.present = true;
  tracking.label = "person";
  tracking.kind = "person";
  tracking.confidence = 0.85 + 0.1 * sin(demoPhase * 3);
  tracking.trackId = demoTrackId;
  tracking.cx = cx;
  tracking.cy = cy;
  tracking.lastUpdate = now;
  lossTracker.targetSeen(now);
  
  calculateServoAngles(cx, cy, targetPan, targetTilt);
}

// ==================== CALIBRATION MODE ====================

void updateCalibrationDisplay(const CalibrationPose& pose, int index) {
  display.clearDisplay();
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);
  display.setCursor(0, 0);
  display.println("CALIBRATION");
  display.drawFastHLine(0, 10, SCREEN_WIDTH, SSD1306_WHITE);

  display.setCursor(0, 14);
  display.print("Pose ");
  display.print(index + 1);
  display.print("/");
  display.print(CAL_POSE_COUNT);
  display.print(": ");
  display.println(pose.name);

  display.setCursor(0, 26);
  display.print("Goal ");
  display.print(pose.pan, 1);
  display.print(" / ");
  display.print(pose.tilt, 1);

  display.setCursor(0, 48);
  display.print("Pan:  ");
  display.print(currentPan, 1);
  display.print((char)247); // degree sign
  display.setCursor(0, 56);
  display.print("Tilt: ");
  display.print(currentTilt, 1);
  display.print((char)247);

  display.display();
}

// One loop() step of the calibration sweep (CALIBRATION_MODE 1): ramp both
// servos toward the scheduled pose at CAL_SPEED. No tracking, no PID.
void calibrationStep(float dt) {
  int index = calibrationPoseIndex((uint32_t)(millis() - calStartMs), CAL_HOLD_MS);
  CalibrationPose pose = calibrationPose(index, PAN_MIN, PAN_MAX, PAN_CENTER,
                                         TILT_MIN, TILT_MAX, TILT_CENTER);

  currentPan = stepToward(currentPan, pose.pan, CAL_SPEED * dt);
  currentTilt = stepToward(currentTilt, pose.tilt, CAL_SPEED * dt);
  servoPan.write(currentPan);
  servoTilt.write(currentTilt);

  static int lastIndex = -1;
  if (index != lastIndex) {
    lastIndex = index;
    Serial.printf("[CAL] pose %d/%d %s: pan %.1f tilt %.1f\n",
                  index + 1, CAL_POSE_COUNT, pose.name, pose.pan, pose.tilt);
  }
  setLEDs(false, true, false);  // Yellow: calibration sweep

  static unsigned long lastDisplay = 0;
  unsigned long now = millis();
  if (now - lastDisplay >= 200) {
    lastDisplay = now;
    updateCalibrationDisplay(pose, index);
  }
}

// ==================== MODO REAL (HTTP) ====================

bool fetchState() {
  if (WiFi.status() != WL_CONNECTED) {
    return false;
  }
  
  HTTPClient http;
  // setTimeout() bounds reads only; the TCP connect has its own timeout
  // (5 s by default), so bound both. The DNS lookup is covered by neither.
  http.setConnectTimeout(HTTP_TIMEOUT);
  http.setTimeout(HTTP_TIMEOUT);
  http.begin(STATE_URL);
  
  int httpCode = http.GET();
  bool success = false;
  
  if (httpCode == HTTP_CODE_OK) {
    String payload = http.getString();
    
    // Parse JSON
    JsonDocument doc;
    DeserializationError err = deserializeJson(doc, payload);
    
    if (!err) {
      // Verifica se há primary_target
      JsonObject target = doc["primary_target"];
      if (!target.isNull()) {
        // A target reported as gone (present: false) carries no usable
        // position: keep the last target's fields and let target_loss.h run
        // the grace, hold and return, as for a failed poll.
        bool present = target["present"] | false;
        if (present) {
          tracking.label = target["label"] | "unknown";
          tracking.kind = target["kind"] | "object";
          tracking.confidence = target["confidence"] | 0.0;
          tracking.trackId = target["track_id"] | -1;
          tracking.cx = target["cx"] | 0.5;
          tracking.cy = target["cy"] | 0.5;
          tracking.lastUpdate = millis();
          calculateServoAngles(tracking.cx, tracking.cy, targetPan, targetTilt);
          lossTracker.targetSeen(tracking.lastUpdate);
        }
        success = true;
      }
    }
  } else {
    httpErrors++;
  }
  
  http.end();
  return success;
}

void connectWiFi() {
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  
  display.clearDisplay();
  display.setCursor(0, 0);
  display.println("Conectando WiFi...");
  display.display();
  
  int attempts = 0;
  while (WiFi.status() != WL_CONNECTED && attempts < 20) {
    delay(500);
    display.print(".");
    display.display();
    attempts++;
  }
  
  display.clearDisplay();
  display.setCursor(0, 0);
  if (WiFi.status() == WL_CONNECTED) {
    display.println("WiFi OK");
    display.print("IP: ");
    display.println(WiFi.localIP());
  } else {
    display.println("WiFi FALHOU");
    display.println("Modo DEMO forçado");
    tracking.demoMode = true;
  }
  display.display();
  delay(1000);
}

// ==================== SETUP ====================

void setup() {
  Serial.begin(115200);
  delay(100);
  
  Serial.println("\n=== AI Vision Pan/Tilt ESP32 ===");
  Serial.printf("DEMO_MODE: %d\n", DEMO_MODE);
  
  // Pinos LEDs
  pinMode(PIN_LED_GREEN, OUTPUT);
  pinMode(PIN_LED_YELLOW, OUTPUT);
  pinMode(PIN_LED_RED, OUTPUT);
  setLEDs(false, false, false);
  
  // Servos
  ESP32PWM::allocateTimer(0);
  ESP32PWM::allocateTimer(1);
  servoPan.setPeriodHertz(50);
  servoTilt.setPeriodHertz(50);
  servoPan.attach(PIN_SERVO_PAN, 500, 2500);
  servoTilt.attach(PIN_SERVO_TILT, 500, 2500);
  
  // Posição inicial
  servoPan.write(PAN_CENTER);
  servoTilt.write(TILT_CENTER);
  currentPan = PAN_CENTER;
  currentTilt = TILT_CENTER;
  targetPan = PAN_CENTER;
  targetTilt = TILT_CENTER;
  
  // OLED
  Wire.begin(PIN_OLED_SDA, PIN_OLED_SCL);
  if (!display.begin(SSD1306_SWITCHCAPVCC, OLED_ADDR)) {
    Serial.println("[ERRO] Falha ao iniciar OLED");
  } else {
    display.clearDisplay();
    display.setTextSize(1);
    display.setTextColor(SSD1306_WHITE);
    display.setCursor(0, 0);
    display.println("AI Vision Pan/Tilt");
    display.println("Iniciando...");
    display.display();
  }
  
  // WiFi (apenas modo real)
  if (CALIBRATION_MODE) {
    Serial.printf("[CAL] Calibration sweep: %d poses, %d ms each, %.1f deg/s; no tracking\n",
                  CAL_POSE_COUNT, CAL_HOLD_MS, CAL_SPEED);
  } else if (!DEMO_MODE) {
    connectWiFi();
  } else {
    tracking.demoMode = true;
    Serial.println("[INFO] Modo DEMO ativo - posições sintéticas");
  }
  
  // Nothing seen yet: RETURNING (already at the center) until the first sample.
  lossTracker.reset();
  trackPhase = lossTracker.phase(millis());
  tracking.present = TargetLossTracker::targetPresent(trackPhase);

  // PID: start from rest at the center position
  pidPan.reset();
  pidTilt.reset();
  wasPresent = tracking.present;

  Serial.println("[INFO] Setup completo. Loop principal iniciado.");
  lastPoll = millis();
  lastMicros = micros();
  calStartMs = millis();
}

// ==================== LOOP PRINCIPAL ====================

void loop() {
  unsigned long now = millis();
  loopCount++;

  // Time since the previous loop() for the PID, in seconds. Clamped so a slow
  // HTTP request does not become one huge step (connect and read are each
  // bounded by HTTP_TIMEOUT, so a dead bridge costs up to about
  // 2 x HTTP_TIMEOUT per poll; the DNS lookup is not bounded by either).
  unsigned long nowMicros = micros();
  float dt = (nowMicros - lastMicros) / 1000000.0f;
  lastMicros = nowMicros;
  if (dt > PID_MAX_DT) dt = PID_MAX_DT;

  // Calibration sweep: no polling, no tracking (see calibrationStep()).
  if (CALIBRATION_MODE) {
    calibrationStep(dt);
    delay(10);
    return;
  }
  
  // Polling do estado (demo ou HTTP)
  if (now - lastPoll >= POLL_INTERVAL) {
    lastPoll = now;
    
    if (tracking.demoMode || DEMO_MODE) {
      updateDemoTarget();
    } else {
      // A failed poll (error, 503, timeout, no primary_target) or a sample
      // without a target does not call lossTracker.targetSeen(), so the
      // target ages into HOLDING and then RETURNING below.
      fetchState();
    }
  }

  // Target loss and recovery: the phase follows from the age of the last
  // sample with a target (see target_loss.h). Read millis() again: the poll
  // above stamps its sample with millis(), which can be later than `now`
  // (an HTTP request can take about 2 x HTTP_TIMEOUT: connect and read are
  // each bounded by it, the DNS lookup by neither), and a sample "from the
  // future" would wrap around to a huge age.
  unsigned long phaseNow = millis();
  TargetPhase phase = lossTracker.phase(phaseNow);
  if (phase != trackPhase) {
    Serial.printf("[LOSS] %lu ms: %s -> %s\n", phaseNow, phaseName(trackPhase), phaseName(phase));
    trackPhase = phase;
    // Forget the old sample once returning: its 32-bit age would otherwise
    // wrap back to "fresh" after about 49.7 days without a target.
    if (phase == PHASE_RETURNING) lossTracker.reset();
  }
  tracking.present = TargetLossTracker::targetPresent(trackPhase);
  if (trackPhase == PHASE_RETURNING) {
    // Ramp the target angles back to center. When an axis's ramp arrives,
    // reset its PID: the integral built up while following the ramp would
    // otherwise push the servo past the center and let it creep back slowly.
    // Compare as float: stepToward returns its (float) goal exactly, and a
    // non-integer center would never equal the double literal.
    float pan = stepToward(targetPan, (float)PAN_CENTER, RETURN_SPEED * dt);
    float tilt = stepToward(targetTilt, (float)TILT_CENTER, RETURN_SPEED * dt);
    if (pan == (float)PAN_CENTER && targetPan != (float)PAN_CENTER) pidPan.reset();
    if (tilt == (float)TILT_CENTER && targetTilt != (float)TILT_CENTER) pidTilt.reset();
    targetPan = pan;
    targetTilt = tilt;
  }

  // A target appeared or was lost: start the PID afresh (no stale integral
  // or derivative history).
  if (tracking.present != wasPresent) {
    pidPan.reset();
    pidTilt.reset();
    wasPresent = tracking.present;
  }

  // Suaviza e move servos
#if USE_PID
  pidServos(dt);
#else
  smoothServos();
#endif
  
  // LEDs indicadores
  if (trackPhase == PHASE_TRACKING && tracking.confidence > 0.6) {
    setLEDs(true, false, false);  // Verde: tracking sólido
  } else if (trackPhase == PHASE_TRACKING) {
    setLEDs(false, true, false);  // Amarelo: tracking fraco
  } else if (trackPhase == PHASE_HOLDING) {
    setLEDs(false, false, true);  // Red: lost, holding the last angle
  } else {
    setLEDs(false, true, true);   // Red + yellow: returning to / at center
  }
  
  // Atualiza display a cada ~200ms
  static unsigned long lastDisplay = 0;
  if (now - lastDisplay >= 200) {
    lastDisplay = now;
    updateDisplay();
  }
  
  // Log serial periódico
  static unsigned long lastLog = 0;
  if (now - lastLog >= 2000) {
    lastLog = now;
    Serial.printf("[%lu] Pan: %.1f Tilt: %.1f | Target: %s (ID:%d, Conf:%.2f) | Phase: %s | Mode: %s\n",
      now, currentPan, currentTilt,
      tracking.present ? tracking.label.c_str() : "NONE",
      tracking.trackId, tracking.confidence, phaseName(trackPhase),
      tracking.demoMode ? "DEMO" : "LIVE");
  }
  
  delay(10); // ~100Hz loop
}