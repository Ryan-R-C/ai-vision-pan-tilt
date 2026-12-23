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
    display.println("Searching...");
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
  
  float cx = 0.5 + 0.3 * sin(demoPhase);
  float cy = 0.5 + 0.2 * sin(2 * demoPhase);
  
  // Clamp para 0-1
  cx = clamp(cx, 0.0, 1.0);
  cy = clamp(cy, 0.0, 1.0);
  
  tracking.present = true;
  tracking.label = "person";
  tracking.kind = "person";
  tracking.confidence = 0.85 + 0.1 * sin(demoPhase * 3);
  tracking.trackId = 1;
  tracking.cx = cx;
  tracking.cy = cy;
  tracking.lastUpdate = millis();
  
  calculateServoAngles(cx, cy, targetPan, targetTilt);
}

// ==================== MODO REAL (HTTP) ====================

bool fetchState() {
  if (WiFi.status() != WL_CONNECTED) {
    return false;
  }
  
  HTTPClient http;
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
        tracking.present = target["present"] | false;
        tracking.label = target["label"] | "unknown";
        tracking.kind = target["kind"] | "object";
        tracking.confidence = target["confidence"] | 0.0;
        tracking.trackId = target["track_id"] | -1;
        tracking.cx = target["cx"] | 0.5;
        tracking.cy = target["cy"] | 0.5;
        tracking.lastUpdate = millis();
        
        if (tracking.present) {
          calculateServoAngles(tracking.cx, tracking.cy, targetPan, targetTilt);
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
  if (!DEMO_MODE) {
    connectWiFi();
  } else {
    tracking.demoMode = true;
    Serial.println("[INFO] Modo DEMO ativo - posições sintéticas");
  }
  
  // PID: start from rest at the center position
  pidPan.reset();
  pidTilt.reset();
  wasPresent = tracking.present;

  Serial.println("[INFO] Setup completo. Loop principal iniciado.");
  lastPoll = millis();
  lastMicros = micros();
}

// ==================== LOOP PRINCIPAL ====================

void loop() {
  unsigned long now = millis();
  loopCount++;

  // Time since the previous loop() for the PID, in seconds. Clamped so a slow
  // HTTP request (up to HTTP_TIMEOUT) does not become one huge step.
  unsigned long nowMicros = micros();
  float dt = (nowMicros - lastMicros) / 1000000.0f;
  lastMicros = nowMicros;
  if (dt > PID_MAX_DT) dt = PID_MAX_DT;
  
  // Polling do estado (demo ou HTTP)
  if (now - lastPoll >= POLL_INTERVAL) {
    lastPoll = now;
    
    if (tracking.demoMode || DEMO_MODE) {
      updateDemoTarget();
    } else {
      bool ok = fetchState();
      if (!ok) {
        // Timeout ou erro - mantém último alvo conhecido por 2s
        if (now - tracking.lastUpdate > 2000) {
          tracking.present = false;
        }
      }
    }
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
  (void)dt;  // only the PID uses dt
  smoothServos();
#endif
  
  // LEDs indicadores
  if (tracking.present && tracking.confidence > 0.6) {
    setLEDs(true, false, false);  // Verde: tracking sólido
  } else if (tracking.present) {
    setLEDs(false, true, false);  // Amarelo: tracking fraco
  } else {
    setLEDs(false, false, true);  // Vermelho: sem alvo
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
    Serial.printf("[%lu] Pan: %.1f Tilt: %.1f | Target: %s (ID:%d, Conf:%.2f) | Mode: %s\n",
      now, currentPan, currentTilt,
      tracking.present ? tracking.label.c_str() : "NONE",
      tracking.trackId, tracking.confidence,
      tracking.demoMode ? "DEMO" : "LIVE");
  }
  
  delay(10); // ~100Hz loop
}