"""Pruebas automáticas. Ejecutar con:  python -m unittest -v"""
 
import tempfile
import unittest
from pathlib import Path
 
from gestor_credito import (
    Decision, Solicitante, TipoEmpleo, calcular_cuota, calcular_monto_maximo,
    evaluar_solicitud, guardar_en_historial, leer_historial,
)
 
 
def crear_solicitante(**cambios) -> Solicitante:
    """Perfil base aprobable; cada prueba modifica solo lo que necesita."""
    datos = dict(
        nombre="Prueba", edad=35, ingreso_mensual=35_000, deuda_mensual=3_000,
        antiguedad_laboral_meses=60, score_buro=780, tipo_empleo=TipoEmpleo.FORMAL,
        tiene_morosidad_activa=False, monto_solicitado=80_000, plazo_meses=24,
    )
    datos.update(cambios)
    return Solicitante(**datos)
 
 
class TestFinanzas(unittest.TestCase):
    def test_cuota_conocida(self):
        # 100,000 al 12% anual a 12 meses -> cuota aprox. 8,884.88
        self.assertAlmostEqual(calcular_cuota(100_000, 0.12, 12), 8_884.88, places=2)
 
    def test_monto_maximo_es_inverso_de_la_cuota(self):
        cuota = calcular_cuota(50_000, 0.24, 24)
        self.assertAlmostEqual(calcular_monto_maximo(cuota, 0.24, 24), 50_000, places=2)
 
 
class TestDecisiones(unittest.TestCase):
    def test_perfil_solido_se_aprueba(self):
        r = evaluar_solicitud(crear_solicitante())
        self.assertEqual(r.decision, Decision.APROBADO)
        self.assertEqual(r.monto_aprobado, 80_000)
 
    def test_morosidad_rechaza(self):
        r = evaluar_solicitud(crear_solicitante(tiene_morosidad_activa=True))
        self.assertEqual(r.decision, Decision.RECHAZADO)
 
    def test_score_bajo_rechaza(self):
        r = evaluar_solicitud(crear_solicitante(score_buro=450))
        self.assertEqual(r.decision, Decision.RECHAZADO)
 
    def test_desempleado_rechaza(self):
        r = evaluar_solicitud(crear_solicitante(tipo_empleo=TipoEmpleo.DESEMPLEADO))
        self.assertEqual(r.decision, Decision.RECHAZADO)
 
    def test_sobreendeudamiento_rechaza_y_sugiere_monto(self):
        r = evaluar_solicitud(crear_solicitante(monto_solicitado=300_000, plazo_meses=12))
        self.assertEqual(r.decision, Decision.RECHAZADO)
        self.assertGreater(r.monto_sugerido, 0)
        self.assertLess(r.monto_sugerido, 300_000)
 
    def test_zona_gris_va_a_revision(self):
        r = evaluar_solicitud(crear_solicitante(
            edad=29, ingreso_mensual=18_000, deuda_mensual=3_500,
            antiguedad_laboral_meses=14, score_buro=640,
            tipo_empleo=TipoEmpleo.INDEPENDIENTE, monto_solicitado=60_000, plazo_meses=36))
        self.assertEqual(r.decision, Decision.REVISION_MANUAL)
 
    def test_edad_al_vencimiento(self):
        r = evaluar_solicitud(crear_solicitante(edad=74, plazo_meses=36))
        self.assertEqual(r.decision, Decision.RECHAZADO)
 
    def test_se_acumulan_varios_motivos(self):
        r = evaluar_solicitud(crear_solicitante(score_buro=400, tiene_morosidad_activa=True))
        self.assertGreaterEqual(len(r.motivos), 2)
 
 
class TestValidacion(unittest.TestCase):
    def test_ingreso_cero_lanza_error(self):
        with self.assertRaises(ValueError):
            evaluar_solicitud(crear_solicitante(ingreso_mensual=0))
 
    def test_score_fuera_de_rango_lanza_error(self):
        with self.assertRaises(ValueError):
            evaluar_solicitud(crear_solicitante(score_buro=900))
 
 
class TestHistorial(unittest.TestCase):
    def test_guardar_y_leer(self):
        with tempfile.TemporaryDirectory() as tmp:
            archivo = Path(tmp) / "historial.jsonl"
            s = crear_solicitante()
            guardar_en_historial(s, evaluar_solicitud(s), archivo)
            registros = leer_historial(archivo)
            self.assertEqual(len(registros), 1)
            self.assertEqual(registros[0]["resultado"]["decision"], "APROBADO")
 
 
if __name__ == "__main__":
    unittest.main()
 
