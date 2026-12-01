# 💳 Gestor de decisión de crédito

Programa en Python que evalúa solicitudes de crédito personal y decide si se
**aprueba**, se envía a **revisión manual** o se **rechaza**, explicando los motivos.

> Proyecto educativo: las políticas y pesos son ejemplos, no reglas reales de una institución.

## ¿Cómo decide?

1. **Validación**: revisa que los datos tengan sentido (ingreso > 0, score entre 300 y 850, etc.).
2. **Reglas de rechazo automático**: edad, ingreso mínimo, score mínimo, morosidad activa,
   desempleo, monto/plazo permitidos y endeudamiento máximo (DTI 45 %).
3. **Puntaje de 0 a 100**:

| Factor                    | Puntos máx. |
|---------------------------|:-----------:|
| Score de buró             | 40 |
| Endeudamiento (DTI)       | 25 |
| Antigüedad laboral        | 15 |
| Tipo de empleo            | 10 |
| Monto vs. ingreso anual   | 10 |

| Puntaje   | Decisión |
|-----------|----------|
| ≥ 70 (y DTI ≤ 35 %) | ✅ Aprobado |
| 50 – 69   | 🕐 Revisión manual |
| < 50      | ❌ Rechazado |

La **tasa anual** depende del puntaje (18 %, 24 % o 32 %) y la cuota se calcula con
amortización francesa. Si el monto pedido es muy alto, el sistema ofrece una **contraoferta**.

## Uso

```bash
python gestor_credito.py        # menú interactivo
python -m unittest -v           # pruebas automáticas
```

Requiere Python 3.9+ y no usa librerías externas. Las decisiones se guardan en
`historial_decisiones.jsonl`.

## Estructura

```
gestor_credito.py        # programa principal
test_gestor_credito.py   # pruebas unitarias
README.md
```

## Ideas para mejorarlo

- Usar `decimal.Decimal` para cálculos monetarios
- Leer solicitudes desde un CSV o una API
- Interfaz web con Flask o Streamlit
- Reemplazar el puntaje por un modelo de machine learning
