# Base de Estudos - AI Vision Pan/Tilt

## Projeto Criado

Estrutura de arquivos gerada para estudo e desenvolvimento do projeto AI Vision Pan/Tilt:

```
ai-vision-pan-tilt/
├── vision_bridge.py      # Servidor Python principal
├── sketch.ino            # Firmware ESP32 (Arduino C++)
├── diagram.json          # Circuito Wokwi (JSON)
├── libraries.txt         # Bibliotecas Arduino necessárias
├── requirements.txt      # Dependências Python
├── test_validation.py    # Testes de validação rápidos
├── README.md             # Guia rápido de início
└── docs/
    ├── architecture.md   # Arquitetura detalhada
    ├── api.md            # Referência da API HTTP
    ├── calibration.md    # Guia de calibração
    ├── pid-control.md    # Implementação PID
    └── study-guide.py    # Guia de estudo modular
```

## Como Começar

### 1. Instalar dependências Python
```bash
cd ai-vision-pan-tilt
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Executar testes de validação
```bash
python test_validation.py
# Resultado esperado: All tests passed! ✓
```

### 3. Executar em modo demonstração (sem câmera)
No ESP32 (Wokwi ou hardware real), defina:
```cpp
#define DEMO_MODE 1
```

Isso faz o sistema gerar alvos sintéticos em forma de "8" - útil para teste inicial.

### 4. Executar com câmera real
```bash
python vision_bridge.py --source 0
```

Ponto em que a webcam captura. Acesse `http://localhost:8000/state` para ver o JSON.

## Guia de Estudo Modular

O arquivo `docs/study-guide.py` contém 6 módulos organizacionais:

| Módulo | Foco | Tempo Estimado |
|--------|------|----------------|
| 1 | Visão Computacional (OpenCV, YOLO) | 45 min |
| 2 | Tracking (ByteTrack) | 30 min |
| 3 | HTTP + JSON (Flask) | 45 min |
| 4 | Controle de Servos | 30 min |
| 5 | Integração ESP32 | 60 min |
| 6 | Tópicos Avançados (PID) | 45 min |

Execute o guia:
```bash
python docs/study-guide.py
```

## Endpoints HTTP

| Endpoint | Método | Descrição |
|----------|--------|-----------|
| `/state` | GET | Estado atual com detecções |
| `/target/<id>` | POST | Travar em alvo específico |
| `/target` | DELETE | Soltar travamento |
| `/health` | GET | Verificação de saúde |

## Exemplo de Uso

### Enviar comando manual de travamento
```bash
curl -X POST http://localhost:8000/target/1
```

### Limpar JSON para inspeção
```bash
curl http://localhost:8000/state | python -m json.tool
```

## Próximos Desenvolvimentos Recomendados

1. **Seleção de múltiplos alvos** - UI para escolher entre detecções
2. **Lock-on manual** - Seguir alvo específico permanentemente
3. **Controle PID** - Ver `docs/pid-control.md`
4. **Calibração prática** - Ver `docs/calibration.md`
5. **Dashboard em tempo real** - WebSocket + Vue.js

## Licença

MIT - livre para uso e modificação.