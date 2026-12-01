"""
Gestor de decisión para la concesión de créditos
=================================================

Programa que evalúa una solicitud de crédito personal y decide si se
APRUEBA, se envía a REVISIÓN MANUAL o se RECHAZA.

Funcionamiento general (3 etapas):
    1. Validación de datos de entrada (que los datos tengan sentido).
    2. Reglas de rechazo automático (políticas que no admiten excepción).
    3. Modelo de puntaje (0-100) que determina la decisión final y la tasa.

NOTA: Es un proyecto educativo. Las políticas y los pesos son ejemplos y
deben ajustarse a las reglas reales de cada institución financiera.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path

# ---------------------------------------------------------------------------
# 1. POLÍTICAS DE CRÉDITO (configuración centralizada)
# ---------------------------------------------------------------------------
# Se usa un dataclass "frozen" para que los valores no se modifiquen por
# accidente mientras corre el programa. Si quieres cambiar una política,
# solo editas este bloque y no tienes que tocar la lógica.


@dataclass(frozen=True)
class Politicas:
    edad_minima: int = 18
    edad_maxima_al_vencimiento: int = 75   # edad del cliente al terminar de pagar
    ingreso_minimo: float = 8_000.0        # ingreso mensual mínimo
    score_minimo: int = 500                # score de buró mínimo (rango 300-850)
    monto_minimo: float = 5_000.0
    monto_maximo: float = 500_000.0
    plazo_minimo_meses: int = 6
    plazo_maximo_meses: int = 60
    dti_maximo: float = 0.45               # tope absoluto de endeudamiento
    dti_objetivo: float = 0.35             # endeudamiento "sano" recomendado
    puntaje_aprobacion: int = 70           # >= 70  -> aprobado
    puntaje_revision: int = 50             # 50-69  -> revisión manual


POLITICAS = Politicas()

# Archivo donde se guarda el historial (un registro JSON por línea).
ARCHIVO_HISTORIAL = Path("historial_decisiones.jsonl")


# ---------------------------------------------------------------------------
# 2. MODELOS DE DATOS
# ---------------------------------------------------------------------------


class TipoEmpleo(Enum):
    """Tipo de empleo del solicitante (influye en la estabilidad del ingreso)."""
    FORMAL = "formal"                  # nómina, contrato indefinido
    INDEPENDIENTE = "independiente"    # freelance, negocio propio
    INFORMAL = "informal"              # sin comprobantes
    DESEMPLEADO = "desempleado"


class Decision(Enum):
    APROBADO = "APROBADO"
    REVISION_MANUAL = "REVISIÓN MANUAL"
    RECHAZADO = "RECHAZADO"


@dataclass
class Solicitante:
    """Datos de la persona que solicita el crédito."""
    nombre: str
    edad: int
    ingreso_mensual: float
    deuda_mensual: float               # pagos mensuales actuales de otras deudas
    antiguedad_laboral_meses: int
    score_buro: int                    # 300 (muy malo) - 850 (excelente)
    tipo_empleo: TipoEmpleo
    tiene_morosidad_activa: bool       # ¿tiene pagos vencidos actualmente?
    monto_solicitado: float
    plazo_meses: int


@dataclass
class Resultado:
    """Resultado completo de la evaluación."""
    decision: Decision
    puntaje: float
    tasa_anual: float
    cuota_mensual: float
    dti: float                         # relación deuda/ingreso incluyendo la nueva cuota
    monto_aprobado: float
    monto_sugerido: float              # contraoferta si el monto pedido es muy alto
    motivos: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# 3. FUNCIONES FINANCIERAS
# ---------------------------------------------------------------------------


def calcular_cuota(monto: float, tasa_anual: float, plazo_meses: int) -> float:
    """
    Cuota mensual fija con la fórmula de amortización francesa:

        cuota = P * r / (1 - (1 + r)^-n)

    donde P = monto, r = tasa mensual y n = número de meses.
    (En un sistema real se recomienda usar `decimal.Decimal` para evitar
    errores de redondeo con dinero; aquí se usa float por simplicidad.)
    """
    tasa_mensual = tasa_anual / 12
    return monto * tasa_mensual / (1 - (1 + tasa_mensual) ** -plazo_meses)


def calcular_monto_maximo(capacidad_pago: float, tasa_anual: float, plazo_meses: int) -> float:
    """Operación inversa: ¿qué monto se puede pagar con cierta cuota mensual?"""
    tasa_mensual = tasa_anual / 12
    return capacidad_pago * (1 - (1 + tasa_mensual) ** -plazo_meses) / tasa_mensual


# ---------------------------------------------------------------------------
# 4. VALIDACIÓN
# ---------------------------------------------------------------------------


def validar_solicitud(s: Solicitante, pol: Politicas = POLITICAS) -> None:
    """Lanza ValueError si los datos son inválidos (no confundir con rechazo)."""
    if not s.nombre.strip():
        raise ValueError("El nombre no puede estar vacío.")
    if s.edad <= 0:
        raise ValueError("La edad debe ser mayor a 0.")
    if s.ingreso_mensual <= 0:
        raise ValueError("El ingreso mensual debe ser mayor a 0.")  # evita dividir entre 0 en el DTI
    if s.deuda_mensual < 0:
        raise ValueError("La deuda mensual no puede ser negativa.")
    if s.antiguedad_laboral_meses < 0:
        raise ValueError("La antigüedad laboral no puede ser negativa.")
    if not 300 <= s.score_buro <= 850:
        raise ValueError("El score de buró debe estar entre 300 y 850.")
    if s.monto_solicitado <= 0:
        raise ValueError("El monto solicitado debe ser mayor a 0.")
    if s.plazo_meses <= 0:
        raise ValueError("El plazo debe ser mayor a 0 meses.")


# ---------------------------------------------------------------------------
# 5. MODELO DE PUNTAJE (0 a 100)
# ---------------------------------------------------------------------------


def calcular_puntaje(s: Solicitante, dti: float, pol: Politicas = POLITICAS) -> float:
    """
    Suma puntos según 5 factores. Peso máximo de cada uno:
        - Score de buró ........ 40
        - Endeudamiento (DTI) .. 25
        - Antigüedad laboral ... 15
        - Tipo de empleo ....... 10
        - Monto vs ingreso anual 10
    """
    # Score de buró: escala lineal. 300 -> 0 puntos, 850 -> 40 puntos.
    pts_score = (s.score_buro - 300) / (850 - 300) * 40

    # DTI: entre menos endeudado, más puntos (tabla escalonada).
    if dti <= 0.20:
        pts_dti = 25
    elif dti <= 0.30:
        pts_dti = 20
    elif dti <= 0.40:
        pts_dti = 12
    elif dti <= pol.dti_maximo:
        pts_dti = 5
    else:
        pts_dti = 0

    # Antigüedad laboral: más tiempo = más estabilidad.
    if s.antiguedad_laboral_meses >= 36:
        pts_antiguedad = 15
    elif s.antiguedad_laboral_meses >= 12:
        pts_antiguedad = 10
    elif s.antiguedad_laboral_meses >= 6:
        pts_antiguedad = 5
    else:
        pts_antiguedad = 0

    # Tipo de empleo: diccionario de puntos por categoría.
    pts_empleo = {
        TipoEmpleo.FORMAL: 10,
        TipoEmpleo.INDEPENDIENTE: 6,
        TipoEmpleo.INFORMAL: 3,
        TipoEmpleo.DESEMPLEADO: 0,
    }[s.tipo_empleo]

    # Relación entre lo que pide y lo que gana en un año.
    ratio_monto = s.monto_solicitado / (s.ingreso_mensual * 12)
    if ratio_monto <= 0.25:
        pts_monto = 10
    elif ratio_monto <= 0.50:
        pts_monto = 6
    elif ratio_monto <= 1.00:
        pts_monto = 3
    else:
        pts_monto = 0

    return round(pts_score + pts_dti + pts_antiguedad + pts_empleo + pts_monto, 1)


def asignar_tasa(puntaje: float) -> float:
    """Tasa anual según el riesgo: a mayor puntaje, menor tasa."""
    if puntaje >= 85:
        return 0.18
    if puntaje >= 70:
        return 0.24
    return 0.32


# ---------------------------------------------------------------------------
# 6. MOTOR DE DECISIÓN
# ---------------------------------------------------------------------------


def evaluar_solicitud(s: Solicitante, pol: Politicas = POLITICAS) -> Resultado:
    """Función principal: recibe un Solicitante y devuelve un Resultado."""
    validar_solicitud(s, pol)

    # --- Paso 1: cálculos base -------------------------------------------
    # Primero estimamos con la tasa más alta para obtener un DTI conservador,
    # luego recalculamos con la tasa que realmente le corresponde.
    cuota_prelim = calcular_cuota(s.monto_solicitado, 0.32, s.plazo_meses)
    dti_prelim = (s.deuda_mensual + cuota_prelim) / s.ingreso_mensual
    puntaje = calcular_puntaje(s, dti_prelim, pol)
    tasa = asignar_tasa(puntaje)

    cuota = calcular_cuota(s.monto_solicitado, tasa, s.plazo_meses)
    dti = (s.deuda_mensual + cuota) / s.ingreso_mensual

    # --- Paso 2: reglas de rechazo automático ----------------------------
    # Cada regla que falla agrega un motivo; así el cliente sabe TODO lo
    # que debe corregir, no solo el primer problema.
    rechazos: list[str] = []

    if s.edad < pol.edad_minima:
        rechazos.append(f"Debe ser mayor de {pol.edad_minima} años.")
    if s.edad + s.plazo_meses / 12 > pol.edad_maxima_al_vencimiento:
        rechazos.append(f"La edad al vencimiento supera los {pol.edad_maxima_al_vencimiento} años.")
    if s.ingreso_mensual < pol.ingreso_minimo:
        rechazos.append(f"Ingreso mensual menor al mínimo (${pol.ingreso_minimo:,.0f}).")
    if s.score_buro < pol.score_minimo:
        rechazos.append(f"Score de buró menor al mínimo ({pol.score_minimo}).")
    if s.tiene_morosidad_activa:
        rechazos.append("Cuenta con pagos vencidos actualmente.")
    if s.tipo_empleo == TipoEmpleo.DESEMPLEADO:
        rechazos.append("No cuenta con una fuente de ingreso activa.")
    if not pol.monto_minimo <= s.monto_solicitado <= pol.monto_maximo:
        rechazos.append(f"El monto debe estar entre ${pol.monto_minimo:,.0f} y ${pol.monto_maximo:,.0f}.")
    if not pol.plazo_minimo_meses <= s.plazo_meses <= pol.plazo_maximo_meses:
        rechazos.append(f"El plazo debe estar entre {pol.plazo_minimo_meses} y {pol.plazo_maximo_meses} meses.")
    if dti > pol.dti_maximo:
        rechazos.append(f"Endeudamiento de {dti:.0%} supera el máximo permitido ({pol.dti_maximo:.0%}).")

    # --- Paso 3: contraoferta --------------------------------------------
    # ¿Cuánto SÍ podría pagar sin pasar del DTI objetivo? Útil para ofrecer
    # una alternativa en lugar de un "no" a secas.
    capacidad = s.ingreso_mensual * pol.dti_objetivo - s.deuda_mensual
    monto_sugerido = 0.0
    if capacidad > 0:
        monto_sugerido = min(calcular_monto_maximo(capacidad, tasa, s.plazo_meses), pol.monto_maximo)
        monto_sugerido = round(monto_sugerido, -2)  # redondea a centenas
        if monto_sugerido < pol.monto_minimo or monto_sugerido >= s.monto_solicitado:
            monto_sugerido = 0.0  # no tiene sentido sugerir algo menor al mínimo o mayor a lo pedido

    # --- Paso 4: decisión final ------------------------------------------
    if rechazos:
        decision, motivos, monto_aprobado = Decision.RECHAZADO, rechazos, 0.0
    elif puntaje >= pol.puntaje_aprobacion and dti <= pol.dti_objetivo:
        decision, monto_aprobado = Decision.APROBADO, s.monto_solicitado
        motivos = [f"Puntaje de {puntaje} cumple con el mínimo de aprobación."]
    elif puntaje >= pol.puntaje_revision:
        # Zona gris: lo decide una persona (puntaje medio o DTI por encima del objetivo).
        decision, monto_aprobado = Decision.REVISION_MANUAL, 0.0
        motivos = [f"Puntaje de {puntaje} requiere análisis adicional."]
        if dti > pol.dti_objetivo:
            motivos.append(f"Endeudamiento de {dti:.0%} supera el nivel recomendado ({pol.dti_objetivo:.0%}).")
    else:
        decision, monto_aprobado = Decision.RECHAZADO, 0.0
        motivos = [f"Puntaje de {puntaje} es inferior al mínimo de revisión ({pol.puntaje_revision})."]

    return Resultado(
        decision=decision,
        puntaje=puntaje,
        tasa_anual=tasa,
        cuota_mensual=round(cuota, 2),
        dti=round(dti, 4),
        monto_aprobado=monto_aprobado,
        monto_sugerido=monto_sugerido,
        motivos=motivos,
    )


# ---------------------------------------------------------------------------
# 7. HISTORIAL (persistencia sencilla en archivo JSON Lines)
# ---------------------------------------------------------------------------


def guardar_en_historial(s: Solicitante, r: Resultado, archivo: Path = ARCHIVO_HISTORIAL) -> None:
    """Agrega la decisión al historial. Cada línea del archivo es un JSON."""
    registro = {
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "solicitante": {**asdict(s), "tipo_empleo": s.tipo_empleo.value},
        "resultado": {**asdict(r), "decision": r.decision.value},
    }
    # modo "a" = append; ensure_ascii=False conserva acentos y ñ.
    with archivo.open("a", encoding="utf-8") as f:
        f.write(json.dumps(registro, ensure_ascii=False) + "\n")


def leer_historial(archivo: Path = ARCHIVO_HISTORIAL) -> list[dict]:
    """Devuelve todos los registros guardados (lista vacía si no existe el archivo)."""
    if not archivo.exists():
        return []
    with archivo.open(encoding="utf-8") as f:
        return [json.loads(linea) for linea in f if linea.strip()]


# ---------------------------------------------------------------------------
# 8. INTERFAZ DE CONSOLA
# ---------------------------------------------------------------------------


def pedir_numero(mensaje: str, tipo=float, minimo: float = 0):
    """Pide un número y repite la pregunta hasta que el usuario escriba uno válido."""
    while True:
        try:
            valor = tipo(input(mensaje).replace(",", "").strip())
            if valor < minimo:
                print(f"  ⚠ El valor debe ser al menos {minimo}.")
                continue
            return valor
        except ValueError:
            print("  ⚠ Escribe un número válido.")


def pedir_si_no(mensaje: str) -> bool:
    while True:
        resp = input(mensaje + " (s/n): ").strip().lower()
        if resp in ("s", "si", "sí"):
            return True
        if resp in ("n", "no"):
            return False
        print("  ⚠ Responde 's' o 'n'.")


def pedir_tipo_empleo() -> TipoEmpleo:
    opciones = list(TipoEmpleo)
    print("Tipo de empleo:")
    for i, op in enumerate(opciones, start=1):
        print(f"  {i}. {op.value.capitalize()}")
    while True:
        n = pedir_numero("Elige una opción: ", int, 1)
        if n <= len(opciones):
            return opciones[n - 1]
        print("  ⚠ Opción fuera de rango.")


def capturar_solicitante() -> Solicitante:
    print("\n--- Datos de la solicitud ---")
    return Solicitante(
        nombre=input("Nombre completo: ").strip(),
        edad=pedir_numero("Edad: ", int, 1),
        ingreso_mensual=pedir_numero("Ingreso mensual ($): ", float, 1),
        deuda_mensual=pedir_numero("Pagos mensuales de otras deudas ($): ", float, 0),
        antiguedad_laboral_meses=pedir_numero("Antigüedad laboral (meses): ", int, 0),
        score_buro=pedir_numero("Score de buró (300-850): ", int, 300),
        tipo_empleo=pedir_tipo_empleo(),
        tiene_morosidad_activa=pedir_si_no("¿Tiene pagos vencidos actualmente?"),
        monto_solicitado=pedir_numero("Monto solicitado ($): ", float, 1),
        plazo_meses=pedir_numero("Plazo (meses): ", int, 1),
    )


def mostrar_resultado(s: Solicitante, r: Resultado) -> None:
    iconos = {Decision.APROBADO: "✅", Decision.REVISION_MANUAL: "🕐", Decision.RECHAZADO: "❌"}
    print("\n" + "=" * 50)
    print(f"  {iconos[r.decision]} DECISIÓN: {r.decision.value}  —  {s.nombre}")
    print("=" * 50)
    print(f"  Puntaje:        {r.puntaje}/100")
    print(f"  Tasa anual:     {r.tasa_anual:.0%}")
    print(f"  Cuota mensual:  ${r.cuota_mensual:,.2f}")
    print(f"  Endeudamiento:  {r.dti:.1%}")
    if r.monto_aprobado:
        print(f"  Monto aprobado: ${r.monto_aprobado:,.2f}")
    print("  Motivos:")
    for m in r.motivos:
        print(f"    • {m}")
    if r.monto_sugerido:
        print(f"  💡 Contraoferta: podrías calificar por ${r.monto_sugerido:,.0f}")
    print("=" * 50)


def mostrar_historial() -> None:
    registros = leer_historial()
    if not registros:
        print("\nAún no hay decisiones guardadas.")
        return
    print(f"\n--- Historial ({len(registros)} registros) ---")
    for reg in registros:
        print(f"{reg['fecha']} | {reg['solicitante']['nombre']:<20} | "
              f"${reg['solicitante']['monto_solicitado']:>10,.0f} | {reg['resultado']['decision']}")


def ejecutar_ejemplos() -> None:
    """Tres casos de demostración, uno por cada posible decisión."""
    ejemplos = [
        Solicitante("Ana (perfil sólido)", 35, 35_000, 3_000, 60, 780,
                    TipoEmpleo.FORMAL, False, 80_000, 24),
        Solicitante("Luis (zona gris)", 29, 18_000, 3_500, 14, 640,
                    TipoEmpleo.INDEPENDIENTE, False, 60_000, 36),
        Solicitante("Carlos (alto riesgo)", 41, 12_000, 4_000, 4, 480,
                    TipoEmpleo.INFORMAL, True, 90_000, 24),
    ]
    for ej in ejemplos:
        mostrar_resultado(ej, evaluar_solicitud(ej))


def menu() -> None:
    while True:
        print("\n===== GESTOR DE CRÉDITO =====")
        print("1. Evaluar nueva solicitud")
        print("2. Ver historial de decisiones")
        print("3. Ejecutar casos de ejemplo")
        print("0. Salir")
        opcion = input("Opción: ").strip()

        if opcion == "1":
            try:
                solicitante = capturar_solicitante()
                resultado = evaluar_solicitud(solicitante)
                mostrar_resultado(solicitante, resultado)
                guardar_en_historial(solicitante, resultado)
            except ValueError as e:
                print(f"\n⚠ Datos inválidos: {e}")
        elif opcion == "2":
            mostrar_historial()
        elif opcion == "3":
            ejecutar_ejemplos()
        elif opcion == "0":
            print("¡Hasta luego!")
            break
        else:
            print("Opción no válida.")


# Este bloque solo se ejecuta si corres el archivo directamente
# (no cuando lo importas desde otro archivo, como en los tests).
if __name__ == "__main__":
    menu()
